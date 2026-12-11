"""Runs claim agents and takes people's decisions. The API and the swarm call this."""

import sqlite3
from enum import EnumType
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from claims import models
from claims.agent.memory import NewItem, SettledItem
from claims.agent.notes import find_notes
from claims.agent.stage_work import documents_complete, requested_key
from claims.agent.steps import EmailFacts, Reply, StageProposal
from claims.agent.tracing import trace_run
from claims.agent.workflow import PENDING_DRAFTS, RunState, drafted_key, make_draft, record
from claims.approvals.base import ClaimBusy, NotAllowed
from claims.approvals.casework import Casework, unanswered_emails
from claims.approvals.queues import open_move
from claims.approvals.send import send_draft
from claims.approvals.workflow import DeskContext, Verdict, build_desk_graph
from claims.models import (
    Claim,
    Document,
    DraftStatus,
    Email,
    EmailDraft,
    EmailRoute,
    EmailType,
    Job,
    JobReason,
    MoveProposal,
    OpenItem,
    Role,
    Stage,
    TimelineKind,
    Verification,
    WaitingOn,
)
from claims.rules.interfaces import ClaimLock

STAGE_JOBS = {JobReason.ACKNOWLEDGEMENT, JobReason.DOCUMENT_REQUEST, JobReason.SUGGESTION, JobReason.LETTER}
SAVED_TYPES = [Job, Email, EmailFacts, NewItem, SettledItem, OpenItem, StageProposal, Reply]


def open_checkpointer(path: Path | str) -> SqliteSaver:
    """Saves paused runs to disk, so they survive a restart."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False, timeout=30)
    saver = SqliteSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=_saved_types()))
    saver.setup()
    return saver


class ClaimDesk(Casework):
    def __init__(self, context: DeskContext, checkpointer: SqliteSaver, lock: ClaimLock):
        super().__init__(context, lock)
        self._checkpointer = checkpointer
        self._graph = build_desk_graph(checkpointer)

    def run(self, job: Job) -> RunState:
        """Wake a claim's agent. Sends what it may, then finishes or pauses for approval. Safe to repeat."""
        with self._hold(job.claim_id):
            before = self._detail(job.claim_id).claim.stage
            self._send_unsent(job.claim_id)
            moved_on = job.reason in STAGE_JOBS and self._detail(job.claim_id).claim.stage is not before
            if moved_on or self._is_finished(job):  # starting over would erase a run that is waiting for approval
                return {"job": job, "draft_ids": []}
            self._checkpointer.delete_thread(job.key)  # left over from a failed attempt, or from before a reset
            return self._invoke({"job": job}, job.claim_id, job.key, job.reason.value)

    def decide(
        self,
        draft_id: str,
        user_id: str,
        *,
        approved: bool,
        note: str | None = None,
        subject: str | None = None,
        body: str | None = None,
        waiting_on: WaitingOn | None = None,
    ) -> EmailDraft:
        """Approve or reject a draft as its handler or manager. The last approval sends it."""
        found = self._store.get_draft(draft_id)
        if found is None:
            raise NotAllowed("There is no such draft")
        with self._hold(found.claim_id):
            draft = self._store.get_draft(draft_id)
            detail = self._store.get_claim(draft.claim_id)
            user = self._user(detail.claim.team_id, user_id)
            if draft.status is DraftStatus.AWAITING_HANDLER:
                self._check_handler(detail.claim, user)
            elif draft.status is DraftStatus.AWAITING_MANAGER:
                if user.role is not Role.MANAGER:
                    raise NotAllowed("Only the manager can give the second approval")
                if subject is not None or body is not None:
                    raise NotAllowed("The manager can't edit a draft. Send it back to the handler with a note")
            else:
                raise NotAllowed(f"This draft is already {draft.status}")
            if approved:
                self._check_text(draft.subject if subject is None else subject, draft.body if body is None else body)

            verdict = Verdict(
                user_id=user_id, approved=approved, note=note, subject=subject, body=body, waiting_on=waiting_on
            )
            run = next(e.data["run"] for e in detail.timeline if e.key == drafted_key(draft_id))
            self._invoke(Command(resume=verdict.model_dump(mode="json")), draft.claim_id, run, "approval")
            return self._store.get_draft(draft_id)

    def write_email(
        self, claim_id: str, user_id: str, *, to_address: str, subject: str, body: str, waiting_on: WaitingOn | None = None
    ) -> EmailDraft:
        """The handler's own email. It follows the same approval rules, so some still go to the manager."""
        with self._open(claim_id, user_id) as (detail, user):
            claim = detail.claim
            if not any(c.email.casefold() == to_address.strip().casefold() for c in claim.contacts):
                raise NotAllowed("Pick someone who is on the claim")
            self._check_text(subject, body)
            job = Job(
                key=f"{claim_id}:{JobReason.HANDLER_EMAIL}:{uuid4().hex[:12]}", claim_id=claim_id, team_id=claim.team_id,
                reason=JobReason.HANDLER_EMAIL, created_at=self._now,
            )
            draft = make_draft(
                self.context, claim, job.key, EmailType.OTHER, to_address.strip(), subject.strip() or "Your claim", body.strip(),
                template_id=None, reply_to=None, reading=None,
            )
            needs_manager = draft.route is EmailRoute.HANDLER_THEN_MANAGER
            draft = draft.evolve(
                handler_approved_by=user.user_id,
                status=DraftStatus.AWAITING_MANAGER if needs_manager else DraftStatus.APPROVED,
            )
            covered = {
                email_id
                for d in self._store.list_drafts(claim_id) if d.status in PENDING_DRAFTS
                for e in detail.timeline if e.key == drafted_key(d.draft_id)
                for email_id in e.data["answers"]
            }
            data = {
                "draft_id": draft.draft_id, "route": draft.route.value, "run": job.key,
                "answers": [e.email_id for e in unanswered_emails(detail, draft.to_address, covered)],
            }
            if waiting_on:
                data["waiting_on"] = waiting_on.value
            record(
                self.context, claim, drafted_key(draft.draft_id), self._now, TimelineKind.NOTE, user.user_id,
                f"Wrote an email: {draft.subject}", draft=draft, data=data,
            )
            self._invoke({"job": job, "draft_ids": [draft.draft_id]}, claim_id, job.key, job.reason.value)
            return self._store.get_draft(draft.draft_id)

    def request_draft(self, claim_id: str, user_id: str, *, to_address: str, instruction: str | None = None) -> Job:
        """Record what the handler wants the agent to write. Run the job it returns to search the policies and draft it.

        The draft then waits for the handler, like every email the agent writes.
        """
        with self._open(claim_id, user_id) as (detail, user):
            claim = detail.claim
            contact = next((c for c in claim.contacts if c.email.casefold() == to_address.strip().casefold()), None)
            if contact is None:
                raise NotAllowed("Pick someone who is on the claim")
            instruction = (instruction or "").strip()
            if find_notes(instruction):
                raise NotAllowed("Leave square brackets out of the request")
            job = Job(
                key=f"{claim_id}:{JobReason.REQUESTED_DRAFT}:{uuid4().hex[:12]}", claim_id=claim_id,
                team_id=claim.team_id, reason=JobReason.REQUESTED_DRAFT, created_at=self._now,
            )
            asked = f": {instruction}" if instruction else ""
            record(
                self.context, claim, requested_key(job.key), self._now, TimelineKind.NOTE, user.user_id,
                f"Asked the agent to draft an email to {contact.name}{asked}",
                data={"request": job.key, "to_address": contact.email, "instruction": instruction},
            )
            return job

    def decide_move(self, claim_id: str, proposal_key: str, user_id: str, *, approved: bool) -> Claim:
        """Confirm or decline a stage move the agent proposed. The rules are checked again, so this can fail."""
        with self._hold(claim_id):
            detail = self._detail(claim_id)
            self._check_handler(detail.claim, self._user(detail.claim.team_id, user_id))
            move = open_move(detail)
            if move is None or move.proposal_key != proposal_key:
                raise NotAllowed("This move is no longer waiting for a decision")
            now, data = self.context.clock.now(), {"proposal_key": proposal_key}
            if not approved:
                record(
                    self.context, detail.claim, f"{proposal_key}:decided", now, TimelineKind.APPROVAL, user_id,
                    f"Declined the move to {move.to_stage.label}", data=data,
                )
                return detail.claim
            self._check_letter_sent(detail.claim)
            proposal = MoveProposal(to_stage=move.to_stage, evidence=move.evidence, confidence=move.confidence)
            self._move(detail, proposal, user_id, f"{proposal_key}:decided", data)
            return self._detail(claim_id).claim

    def decide_document(
        self, claim_id: str, document_id: str, user_id: str, *, verified: bool, reason: str | None = None
    ) -> Document:
        """Verify or reject a document. Verifying the last one a claim needs moves it out of stage 4."""
        with self._hold(claim_id):
            detail = self._detail(claim_id)
            self._check_handler(detail.claim, self._user(detail.claim.team_id, user_id))
            document = next((d for d in detail.documents if d.document_id == document_id), None)
            if document is None:
                raise NotAllowed("There is no such document on this claim")
            if document.verification is not Verification.PENDING:
                raise NotAllowed(f"This document is already {document.verification}")
            if not verified and not (reason or "").strip():
                raise NotAllowed("Give a reason for rejecting the document")

            document = document.evolve(
                verification=Verification.VERIFIED if verified else Verification.REJECTED,
                verification_set_by=user_id,
                verification_reason=reason,
            )
            self._store.save_document(document)
            now, claim = self.context.clock.now(), detail.claim
            detail = self._detail(claim_id)
            complete = documents_complete(detail.claim, detail.documents)
            if complete and not claim.proof_of_loss_completed_at:
                claim = claim.evolve(proof_of_loss_completed_at=now)
            record(
                self.context, claim, f"{document_id}:decided", now, TimelineKind.APPROVAL, user_id,
                f"{'Verified' if verified else 'Rejected'} {document.type.replace('_', ' ')}", changed=claim,
                data={"document_id": document_id, "reason": reason},
            )
            if verified and complete and claim.stage is Stage.DOCUMENTS:
                proposal = MoveProposal(
                    to_stage=Stage.INVESTIGATION, evidence="Every required document is verified.", confidence=1
                )
                self._move(self._detail(claim_id), proposal, user_id, f"{document_id}:stage", {})
            return document

    # Helpers

    def _send_unsent(self, claim_id: str) -> None:
        """Send approved drafts that a crash left behind."""
        for draft in self._store.list_drafts(claim_id):
            if draft.status is DraftStatus.APPROVED:
                send_draft(self.context, self.context.mailer, draft.draft_id)

    def _is_finished(self, job: Job) -> bool:
        if job.reason is JobReason.NEW_EMAIL:
            return not self._store.get_new_emails(job.email_ids)
        drafts = {d.draft_id for d in self._store.list_drafts(job.claim_id)} | {None}  # some jobs write no email
        timeline = self._detail(job.claim_id).timeline
        return any(e.data.get("run") == job.key and e.data.get("draft_id") in drafts for e in timeline)

    @staticmethod
    def _check_text(subject: str, body: str) -> None:
        if not body.strip():
            raise NotAllowed("An email can't be empty")
        if notes := find_notes(f"{subject}\n{body}"):
            raise NotAllowed(f"Take out the text in square brackets first: {notes[0]}")

    def _invoke(self, value: dict | Command, claim_id: str, thread_id: str, reason: str) -> RunState:
        with trace_run(claim_id, thread_id, reason) as config:
            config |= {"configurable": {"thread_id": thread_id}}
            return self._graph.invoke(value, config, context=self.context)


def _saved_types() -> list[type]:
    """The only types a saved run may contain."""
    enums = [kind for kind in vars(models).values() if isinstance(kind, EnumType)]
    return [*SAVED_TYPES, *enums]
