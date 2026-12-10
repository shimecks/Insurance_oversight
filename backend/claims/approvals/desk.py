"""Runs claim agents and takes people's decisions. The API and the swarm call this."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from enum import EnumType
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from claims import models
from claims.agent.memory import NewItem, SettledItem
from claims.agent.steps import EmailFacts, Reply, StageProposal
from claims.agent.tracing import trace_run
from claims.agent.workflow import RunState, drafted_key, record
from claims.approvals.queues import open_move
from claims.approvals.send import send_draft
from claims.approvals.workflow import DeskContext, Verdict, build_desk_graph
from claims.data import ClaimDetail
from claims.knowledge.checklist import check_documents
from claims.models import (
    Claim,
    Document,
    DraftStatus,
    Email,
    EmailDraft,
    Job,
    JobReason,
    MoveProposal,
    OpenItem,
    Role,
    Stage,
    TimelineKind,
    User,
    Verification,
    WaitingOn,
)
from claims.rules import move_claim
from claims.rules.interfaces import ClaimLock

SAVED_TYPES = [Job, Email, EmailFacts, NewItem, SettledItem, OpenItem, StageProposal, Reply]


class NotAllowed(Exception):
    """This person can't do this, or there is nothing left to decide. The message is safe to show."""


class ClaimBusy(Exception):
    """Another agent or person is changing the claim. Try again shortly."""


def open_checkpointer(path: Path | str) -> SqliteSaver:
    """Saves paused runs to disk, so they survive a restart."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, check_same_thread=False, timeout=30)
    saver = SqliteSaver(connection, serde=JsonPlusSerializer(allowed_msgpack_modules=_saved_types()))
    saver.setup()
    return saver


class ClaimDesk:
    def __init__(self, context: DeskContext, checkpointer: SqliteSaver, lock: ClaimLock):
        self.context = context
        self._store = context.store
        self._checkpointer = checkpointer
        self._graph = build_desk_graph(checkpointer)
        self._lock = lock

    def run(self, job: Job) -> RunState:
        """Wake a claim's agent. Sends what it may, then finishes or pauses for approval. Safe to repeat."""
        with self._hold(job.claim_id):
            self._send_unsent(job.claim_id)
            if self._is_finished(job):  # starting over would erase a run that is waiting for approval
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
            user = self._user(detail.claim, user_id)
            if draft.status is DraftStatus.AWAITING_HANDLER:
                self._check_handler(detail.claim, user)
            elif draft.status is DraftStatus.AWAITING_MANAGER:
                if user.role is not Role.MANAGER:
                    raise NotAllowed("Only the manager can give the second approval")
                if subject is not None or body is not None:
                    raise NotAllowed("The manager can't edit a draft. Send it back to the handler with a note")
            else:
                raise NotAllowed(f"This draft is already {draft.status}")
            if approved and not (draft.body if body is None else body).strip():
                raise NotAllowed("An email can't be empty")

            verdict = Verdict(
                user_id=user_id, approved=approved, note=note, subject=subject, body=body, waiting_on=waiting_on
            )
            run = next(e.data["run"] for e in detail.timeline if e.key == drafted_key(draft_id))
            self._invoke(Command(resume=verdict.model_dump(mode="json")), draft.claim_id, run, "approval")
            return self._store.get_draft(draft_id)

    def decide_move(self, claim_id: str, proposal_key: str, user_id: str, *, approved: bool) -> Claim:
        """Confirm or decline a stage move the agent proposed. The rules are checked again, so this can fail."""
        with self._hold(claim_id):
            detail = self._detail(claim_id)
            self._check_handler(detail.claim, self._user(detail.claim, user_id))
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
            proposal = MoveProposal(to_stage=move.to_stage, evidence=move.evidence, confidence=move.confidence)
            self._move(detail, proposal, user_id, f"{proposal_key}:decided", data)
            return self._detail(claim_id).claim

    def decide_document(
        self, claim_id: str, document_id: str, user_id: str, *, verified: bool, reason: str | None = None
    ) -> Document:
        """Verify or reject a document. Verifying the last one a claim needs moves it out of stage 4."""
        with self._hold(claim_id):
            detail = self._detail(claim_id)
            self._check_handler(detail.claim, self._user(detail.claim, user_id))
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
            complete = self._documents_complete(detail)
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
        drafts = {d.draft_id for d in self._store.list_drafts(job.claim_id)}
        timeline = self._detail(job.claim_id).timeline
        return any(e.data.get("run") == job.key and e.data["draft_id"] in drafts for e in timeline)

    def _invoke(self, value: dict | Command, claim_id: str, thread_id: str, reason: str) -> RunState:
        with trace_run(claim_id, thread_id, reason) as config:
            config |= {"configurable": {"thread_id": thread_id}}
            return self._graph.invoke(value, config, context=self.context)

    @contextmanager
    def _hold(self, claim_id: str) -> Iterator[None]:
        with self._lock.hold(claim_id) as locked:
            if not locked:
                raise ClaimBusy(f"{claim_id} is being worked on")
            yield

    def _detail(self, claim_id: str) -> ClaimDetail:
        if detail := self._store.get_claim(claim_id):
            return detail
        raise NotAllowed("There is no such claim")

    def _user(self, claim: Claim, user_id: str) -> User:
        user = next((u for u in self._store.list_users(claim.team_id) if u.user_id == user_id), None)
        if user is None:
            raise NotAllowed("This person is not on the claim's team")
        return user

    @staticmethod
    def _check_handler(claim: Claim, user: User) -> None:
        """Any handler on the team may act on a claim nobody has yet."""
        if user.role is not Role.HANDLER or claim.handler_id not in (user.user_id, None):
            raise NotAllowed("Only the claim's handler can decide this")

    @staticmethod
    def _documents_complete(detail: ClaimDetail) -> bool:
        status = check_documents(
            detail.claim.circumstances, [{"type": d.type, "verification": d.verification} for d in detail.documents]
        )
        return not (status["missing"] or status["pending"] or status["rejected"])

    def _move(self, detail: ClaimDetail, proposal: MoveProposal, user_id: str, key: str, data: dict) -> None:
        now = self.context.clock.now()
        moved = move_claim(
            detail.claim, proposal, detail.documents, now, self.context.config, confirmed_by=user_id
        )
        record(
            self.context, detail.claim, key, now, TimelineKind.STAGE_MOVED, user_id,
            f"Moved to {proposal.to_stage.label}", changed=moved,
            data=data | {"from": detail.claim.stage.value, "to": proposal.to_stage.value, "evidence": proposal.evidence},
        )


def _saved_types() -> list[type]:
    """The only types a saved run may contain."""
    enums = [kind for kind in vars(models).values() if isinstance(kind, EnumType)]
    return [*SAVED_TYPES, *enums]
