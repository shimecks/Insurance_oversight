"""Turns each claim's written history into database records by replaying it through the real rules.

A history that breaks a rule can't load. The agent's receipts, follow-ups and alerts are not written by hand:
the daily run below produces them from the stale engine, as the finished system would.
"""

from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

from claims.data.documents import read_documents
from claims.data.scenarios import (
    DATA_DIR,
    START,
    ZONE,
    ClaimSpec,
    Step,
    TeamFile,
    read_claims,
    read_new_emails,
    read_team,
)
from claims.data.store import DEFAULT_PATH, ClaimStore
from claims.data.views import Dataset, Simulation
from claims.models import (
    ActionKind,
    Claim,
    ClaimAction,
    ClaimBrief,
    Contact,
    Direction,
    Document,
    Email,
    EmailType,
    ItemKind,
    MoveProposal,
    OpenItem,
    Stage,
    TimelineEvent,
    TimelineKind,
    WaitingOn,
)
from claims.rules import (
    RulesConfig,
    assess,
    close_claim,
    follow_up_sent,
    handler_acted,
    is_business_day,
    load_config,
    local_date,
    move_claim,
    response_received,
)
from claims.rules.stale import APPROVAL_STAGES

CLAIMS_ADDRESS = "claims@insurer.example"
DAILY_RUN = time(9)  # New York time, on business days
MANAGER_APPROVES = {EmailType.DENIAL, EmailType.PARTIAL_APPROVAL, EmailType.APPEAL}
LETTER_FIELDS = {
    "decision": "decision_letter_sent_at",
    "delay": "delay_notice_sent_at",
    "final": "final_letter_sent_at",
}


def load_dataset(path: Path | str = DEFAULT_PATH) -> Dataset:
    """Replace everything in the database with the original dataset. Safe to call while the API is running."""
    dataset = build_dataset()
    store = ClaimStore(path)
    try:
        store.replace_all(dataset)
    finally:
        store.close()
    return dataset


def build_dataset(folder: Path = DATA_DIR) -> Dataset:
    config = load_config()
    team = read_team(folder)
    documents = read_documents(folder)
    replays = []
    for spec in read_claims(folder):
        replay = Replay(spec, team, [d for d in documents if d.claim_id == spec.claim_id], config)
        replay.run()
        replays.append(replay)

    return Dataset(
        teams=[team.team],
        users=team.users,
        claims=[replay.claim for replay in replays],
        briefs=[
            ClaimBrief(
                claim_id=replay.claim.claim_id, text=replay.spec.brief, updated_at=replay.events[-1].occurred_at,
                covers_event=replay.events[-1].key,
            )
            for replay in replays
        ],
        # The written briefs are short labels, so the agent must be told separately about emails nobody answered.
        open_items=[
            OpenItem(
                item_id=f"{replay.claim.claim_id}:{email.email_id}", claim_id=replay.claim.claim_id,
                kind=ItemKind.QUESTION, owed_by=WaitingOn.HANDLER, text=f"They wrote: {email.body}",
                source_id=email.email_id, opened_at=email.sent_at,
            )
            for replay in replays
            for email in replay.waiting.values()
        ],
        documents=documents,
        emails=[email for replay in replays for email in replay.emails],
        new_emails=[
            Email(
                email_id=new.id,
                claim_id=None,  # matching it to a claim is the agent's job
                thread_id=new.id,
                direction=Direction.INBOUND,
                from_address=new.from_address,
                to_address=CLAIMS_ADDRESS,
                subject=new.subject,
                body=new.body,
                sent_at=new.at,
                document_ids=[
                    d.document_id for d in documents if d.verification_set_by is None and d.received_at == new.at
                ],
            )
            for new in read_new_emails(folder)
        ],
        events=[event for replay in replays for event in replay.events],
        simulation=Simulation(now=START),
    )


class Replay:
    def __init__(self, spec: ClaimSpec, team: TeamFile, documents: list[Document], config: RulesConfig):
        self.spec, self.config, self.all_documents = spec, config, documents
        self.manager_id = team.team.manager_id
        self.handler = next((user for user in team.users if user.user_id == spec.handler), None)
        self.emails: list[Email] = []
        self.events: list[TimelineEvent] = []
        self.unanswered: str | None = None  # the latest email that needs the handler
        self.waiting: dict[str, Email] = {}  # every email that still does
        self.keys: set[str] = set()

        self.claim = spec.new_claim()
        self.time = spec.intake.opened

    def run(self) -> None:
        for step in [*self._intake_steps(), *self.spec.steps]:
            if not self.time <= step.at < START:
                raise ValueError(f"{self.spec.claim_id}: the step at {step.at} is out of order")
            self._daily_runs(step.at)
            self.time = step.at
            try:
                self._apply(step)
            except ValueError as error:
                raise ValueError(f"{self.spec.claim_id} at {step.at}: {error}") from error
        self._daily_runs(START)

    # What people did

    def _intake_steps(self) -> list[Step]:
        intake, spec = self.spec.intake, self.spec
        first_name = spec.name.split()[0]
        steps = [Step(at=intake.opened, received=spec.report, subject="New auto claim", routine=True)]
        if intake.assigned:
            steps.append(Step(
                at=intake.assigned, move=Stage.ACKNOWLEDGED, why="Policy number and loss date are on the claim.",
                set={"handler_id": spec.handler},
            ))
        if intake.acknowledged:
            steps += [
                Step(
                    at=intake.acknowledged, subject="We received your claim", set={"acknowledged_at": "now"},
                    sent=f"Dear {first_name},\n\nWe have received your claim for the {spec.vehicle}. I am your claims "
                    f"handler. Please include {spec.claim_id} in every message.\n\n{self.handler.name}",
                ),
                Step(at=intake.acknowledged, move=Stage.COVERAGE, why="A handler is assigned and the acknowledgement was sent."),
            ]
        if intake.covered:
            steps.append(Step(
                at=intake.covered, move=Stage.DOCUMENTS, waiting_on=WaitingOn.CLAIMANT,
                why="The policy was active on the loss date and covers this type of loss.",
                set={"policy_active_on_loss_date": True, "coverage_confirmed": True},
            ))
            steps.append(Step(
                at=intake.covered, subject="Documents we need", waiting_on=WaitingOn.CLAIMANT,
                sent=f"Dear {first_name},\n\nYour policy was active on the date of the loss. Please reply with the "
                f"documents on the attached list as PDF files.\n\n{self.handler.name}",
            ))
        return steps

    def _apply(self, step: Step) -> None:
        changes = {name: step.at if value == "now" else value for name, value in step.set.items()}
        if step.letter:
            changes[LETTER_FIELDS[step.letter]] = step.at
        if "decision" in changes:
            changes["decision_confirmed_by"] = self.spec.handler
        self.claim = self.claim.evolve(**changes)

        if step.received is not None:
            self._receive(step)
        elif step.sent is not None:
            self._send(step)
        elif step.note is not None:
            self.claim = handler_acted(self.claim, step.at, step.waiting_on)
            self._record(step.at, TimelineKind.NOTE, self.spec.handler, step.note)
        elif step.move is not None:
            self._move(step)
        else:
            self.claim = close_claim(self.claim, step.at)
            self._record(step.at, TimelineKind.CLOSED, self.spec.handler, "Claim closed")

    def _receive(self, step: Step) -> None:
        documents = [d for d in self.all_documents if d.received_at == step.at and d.verification_set_by]
        contact = self._contact(step.sender)
        email = self._save_email(step, Direction.INBOUND, contact.email, CLAIMS_ADDRESS, step.received, documents)
        self._record(step.at, TimelineKind.EMAIL_RECEIVED, contact.email, email.subject, email_id=email.email_id)
        for document in documents:
            self._record(
                step.at, TimelineKind.DOCUMENT_RECEIVED, contact.email,
                f"{document.type.replace('_', ' ').capitalize()} received",
                document_id=document.document_id, verification=document.verification.value,
            )
            if document.type == "claim_form" and document.verification == "verified":
                self.claim = self.claim.evolve(proof_of_loss_completed_at=step.at)

        self.claim = response_received(self.claim, step.sender, step.at, is_automated=step.automated)
        if step.automated:
            return
        routine = bool(documents) if step.routine is None else step.routine
        if not routine:
            self.unanswered = email.email_id
            self.waiting[email.email_id] = email
        self._send_receipt(email, contact, answers=routine)

    def _send_receipt(self, email: Email, contact: Contact, *, answers: bool) -> None:
        """At most one a day, and never in stages where every email needs approval."""
        at = email.sent_at + timedelta(minutes=1)
        last = self.claim.last_receipt_at
        too_soon = last and local_date(last, self.config) == local_date(at, self.config)
        if self.claim.stage in APPROVAL_STAGES or too_soon:
            return
        self.claim = self.claim.evolve(last_receipt_at=at)
        data = {"answers_email_id": email.email_id} if answers else {"receipt_for": email.email_id}
        self._send_automatically(at, contact, EmailType.RECEIPT, "We received your email", (
            "We have received your email and added it to your claim. This is not a decision about your claim."
        ), **data)

    def _send(self, step: Step) -> None:
        handler_id = self.spec.handler
        contact = self._contact(step.waiting_on if step.waiting_on is WaitingOn.THIRD_PARTY else WaitingOn.CLAIMANT)
        email = self._save_email(step, Direction.OUTBOUND, self.handler.email, contact.email, step.sent)
        if step.type in MANAGER_APPROVES:
            for person in (handler_id, self.manager_id):
                self._record(step.at, TimelineKind.APPROVAL, person, f"Approved: {email.subject}", email_id=email.email_id)
        data = {"email_id": email.email_id, "email_type": step.type.value, "automatic": False}
        if self.unanswered and contact.party is WaitingOn.CLAIMANT:
            data["answers_email_id"] = self.unanswered
            del self.waiting[self.unanswered]
            self.unanswered = None
        self._record(step.at, TimelineKind.EMAIL_SENT, handler_id, email.subject, **data)
        self.claim = handler_acted(self.claim, step.at, step.waiting_on)

    def _move(self, step: Step) -> None:
        confirmed_by = self.spec.handler if step.move in APPROVAL_STAGES else None
        old = self.claim.stage
        self.claim = move_claim(
            self.claim,
            MoveProposal(to_stage=step.move, evidence=step.why, confidence=0.94),
            [d for d in self.all_documents if d.received_at <= step.at and d.verification_set_by],
            step.at,
            self.config,
            confirmed_by=confirmed_by,
            waiting_on=step.waiting_on or WaitingOn.HANDLER,
        )
        self._record(
            step.at, TimelineKind.STAGE_MOVED, confirmed_by or "agent", f"Moved to {step.move.label}",
            **{"from": old.value, "to": step.move.value, "evidence": step.why},
        )

    # What the system did

    def _daily_runs(self, until: datetime) -> None:
        """Run the stale engine each business morning before `until`."""
        day = local_date(self.time, self.config)
        while (at := datetime.combine(day, DAILY_RUN, ZONE).astimezone(UTC)) < until:
            if at > self.time and is_business_day(day, self.config):
                for action in assess(self.claim, at, self.config).actions:
                    if action.key not in self.keys:
                        self._act(action, at)
            day += timedelta(days=1)

    def _act(self, action: ClaimAction, at: datetime) -> None:
        if action.kind is ActionKind.SEND_FOLLOW_UP:
            contact = self._contact(self.claim.waiting_on)
            self._send_automatically(at, contact, EmailType.FOLLOW_UP, "Following up on your claim", (
                "We have not heard back from you. Please reply with the items we asked for, or tell us if you have "
                "already sent them."
            ), key=action.key)
            self.claim = follow_up_sent(self.claim, at)
        else:
            self._record(at, TimelineKind.ALERT, "system", action.reason, key=action.key, action=action.kind.value)

    def _send_automatically(
        self, at: datetime, contact: Contact, kind: EmailType, subject: str, body: str, *, key: str | None = None, **data
    ) -> None:
        step = Step(at=at, sent=f"Dear {contact.name.split()[0]},\n\n{body}\n\nClaims team", subject=subject)
        email = self._save_email(step, Direction.OUTBOUND, CLAIMS_ADDRESS, contact.email, step.sent, automated=True)
        self._record(
            at, TimelineKind.EMAIL_SENT, "agent", email.subject, key=key,
            email_id=email.email_id, email_type=kind.value, automatic=True, **data,
        )

    # Records

    def _contact(self, party: WaitingOn) -> Contact:
        return next(contact for contact in self.claim.contacts if contact.party is party)

    def _save_email(
        self, step: Step, direction: Direction, from_address: str, to_address: str, body: str,
        documents: list[Document] = [], *, automated: bool = False,
    ) -> Email:
        email = Email(
            email_id=f"EML-{self.spec.id:05}-{len(self.emails) + 1:02}",
            claim_id=self.claim.claim_id,
            thread_id=self.claim.claim_id,
            direction=direction,
            from_address=from_address,
            to_address=to_address,
            subject=f"[{self.claim.claim_id}] {step.subject or ('Documents' if documents else 'Your claim')}",
            body=body,
            sent_at=step.at,
            document_ids=[d.document_id for d in documents],
            is_automated=automated or step.automated,
        )
        self.emails.append(email)
        return email

    def _record(
        self, at: datetime, kind: TimelineKind, actor: str, summary: str, *, key: str | None = None, **data: Any
    ) -> None:
        key = key or f"{self.claim.claim_id}:history:{len(self.events) + 1:03}"
        self.keys.add(key)
        self.events.append(TimelineEvent(
            key=key, claim_id=self.claim.claim_id, occurred_at=at, kind=kind, actor=actor, summary=summary, data=data,
        ))
