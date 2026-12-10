"""What a handler or the manager records to take a claim through its stages.

Recording a stage's finding also moves the claim on, if the rules allow it. The person's action is the confirmation.
Amounts and findings go in the event's data, not its summary, because the agent reads summaries.
"""

from collections.abc import Iterable
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

from claims.agent.stage_work import replace_letters
from claims.agent.workflow import PENDING_DRAFTS, record
from claims.approvals.base import DeskBase, NotAllowed
from claims.approvals.steps import open_recommendation, problems_with
from claims.data import ClaimDetail
from claims.models import (
    AppealOutcome,
    Circumstance,
    Claim,
    Contact,
    Decision,
    DraftStatus,
    Email,
    MoveProposal,
    Role,
    Stage,
    TimelineKind,
    User,
    WaitingOn,
)
from claims.rules import close_claim, handler_acted, letter_due, letter_needs, local_date

NEW_CLAIMS = "new claims"  # one lock for all of them, so two can't get the same number
OUTCOME_TEXT = {AppealOutcome.UPHELD: "our decision stands", AppealOutcome.OVERTURNED: "our decision was wrong"}


class Casework(DeskBase):
    # New claims

    def open_claim(
        self, email_id: str, user_id: str, team_id: str, *, name: str, policy_number: str | None = None,
        loss_date: date | None = None, circumstances: Iterable[Circumstance] = (), vin: str | None = None,
    ) -> Claim:
        """Open a claim from an email that matched none. The person confirmed who sent it, so the contact is verified."""
        user = self._user(team_id, user_id)
        with self._hold(NEW_CLAIMS):
            email = next((e for e in self._store.list_unmatched_emails() if e.email_id == email_id), None)
            if email is None:
                raise NotAllowed("This email already has a claim")
            self._check_loss_date(loss_date)
            claim = Claim(
                claim_id=self._next_claim_id(team_id), team_id=team_id, policyholder_name=_text(name, "Enter the claimant's name"),
                contacts=[Contact(name=name.strip(), email=email.from_address, party=WaitingOn.CLAIMANT, verified=True)],
                policy_number=_clean(policy_number), loss_date=loss_date, circumstances=frozenset(circumstances),
                vin=_clean(vin), stage_entered_at=email.sent_at, clock_started_at=email.sent_at,
            )
            record(
                self.context, claim, f"{claim.claim_id}:opened", self._now, TimelineKind.NOTE, user.user_id,
                "Opened the claim from an email", changed=claim, data={"email_id": email_id},
            )
            self._store.return_to_inbox(email_id, claim.claim_id)
            return claim

    def assign(self, claim_id: str, user_id: str, handler_id: str) -> None:
        """Only the manager. Also moves a claim that has its policy number and loss date out of stage 1."""
        with self._open(claim_id, user_id, Role.MANAGER) as (detail, user):
            handler = self._user(detail.claim.team_id, handler_id)
            if handler.role is not Role.HANDLER:
                raise NotAllowed("A claim can only go to a handler")
            if detail.claim.handler_id == handler_id:
                raise NotAllowed(f"{handler.name} already has this claim")
            claim = detail.claim.evolve(handler_id=handler_id)
            self._record(claim, user, f"Assigned to {handler.name}", TimelineKind.APPROVAL, {"handler_id": handler_id})
            if claim.stage is Stage.SUBMITTED:
                self._advance(claim_id, user, Stage.ACKNOWLEDGED, "A handler is assigned, with the policy number and loss date.")

    def record_details(
        self, claim_id: str, user_id: str, *, policy_number: str | None = None, loss_date: date | None = None
    ) -> None:
        with self._open(claim_id, user_id, stage=Stage.SUBMITTED) as (detail, user):
            self._check_loss_date(loss_date)
            found = {"policy_number": _clean(policy_number), "loss_date": loss_date}
            found = {name: value for name, value in found.items() if value}
            if not found:
                raise NotAllowed("Enter the policy number or the loss date")
            self._record(detail.claim.evolve(**found), user, f"Recorded the {' and '.join(found).replace('_', ' ')}")
            self._advance(claim_id, user, Stage.ACKNOWLEDGED, "The claim has its policy number and loss date.")

    # Findings

    def record_coverage(
        self, claim_id: str, user_id: str, *, policy_active: bool, covered: bool, reason: str | None = None
    ) -> None:
        """With no coverage, the claim goes straight to the decision, where it can only be denied."""
        with self._open(claim_id, user_id, stage=Stage.COVERAGE) as (detail, user):
            confirmed = policy_active and covered
            reason = _clean(reason) if confirmed else _text(reason, "Say why there is no coverage")
            claim = detail.claim.evolve(policy_active_on_loss_date=policy_active, coverage_confirmed=covered)
            self._record(
                claim, user, "Confirmed coverage" if confirmed else "Found no coverage", TimelineKind.APPROVAL,
                {"policy_active": policy_active, "covered": covered, "reason": reason},
            )
            if confirmed:
                self._advance(claim_id, user, Stage.DOCUMENTS, "The policy was active and covers this loss.")
            else:
                self._advance(claim_id, user, Stage.DECISION, reason)

    def record_liability(self, claim_id: str, user_id: str, *, finding: str) -> None:
        with self._open(claim_id, user_id, stage=Stage.INVESTIGATION) as (detail, user):
            finding = _text(finding, "Enter the liability finding")
            self._record(
                detail.claim.evolve(liability_finding=finding), user, "Recorded the liability finding",
                TimelineKind.APPROVAL, {"finding": finding},
            )
            self._advance(claim_id, user, Stage.DAMAGE, "The liability finding is recorded.")

    def record_amount(self, claim_id: str, user_id: str, *, amount: Decimal) -> None:
        """Internal. The claimant only ever hears the approved amount."""
        with self._open(claim_id, user_id, stage=Stage.EVALUATION) as (detail, user):
            self._record(
                detail.claim.evolve(recommended_amount=amount), user, "Recorded the recommended amount",
                TimelineKind.APPROVAL, {"amount": str(amount)},
            )
            self._advance(claim_id, user, Stage.DECISION, "The recommended amount is recorded.")

    # The decision, the letters and the appeal

    def record_decision(
        self, claim_id: str, user_id: str, *, decision: Decision, reason: str | None = None, amount: Decimal | None = None
    ) -> None:
        """The claim moves on when the letter is sent. Until then the handler can still change the decision."""
        with self._open(claim_id, user_id, stage=Stage.DECISION) as (detail, user):
            claim = detail.claim
            if claim.decision_letter_sent_at:
                raise NotAllowed("The decision letter was already sent")
            # A crash can happen just after sending, so the claimant may have this letter already.
            if any(d.is_letter and d.status is DraftStatus.APPROVED for d in self._store.list_drafts(claim_id)):
                raise NotAllowed("The letter is already approved and may have been sent. Finish sending it first")
            if decision is Decision.DENIED:
                amount = None
            elif not amount:
                raise NotAllowed("Enter the amount we approve")
            if decision is not Decision.APPROVED:
                reason = _text(reason, "Give the reason. The letter explains it to the claimant")
            claim = claim.evolve(
                decision=decision, decision_confirmed_by=user.user_id, decision_reason=_clean(reason), approved_amount=amount
            )
            to_stage = Stage.FINAL if decision is Decision.APPROVED else Stage.APPEAL_FILING
            if problems := problems_with(self.context, detail.evolve(claim=claim), to_stage, self._now):
                raise NotAllowed(". ".join(problems))
            replace_letters(self.context, claim)
            self._record(
                claim, user, f"Decided: {decision.replace('_', ' ')}", TimelineKind.APPROVAL,
                {"letter_facts": True, "amount": str(amount) if amount else None},
            )

    def record_letter_facts(
        self, claim_id: str, user_id: str, *, reason: str | None = None, amount: Decimal | None = None
    ) -> None:
        """Fill in what the next letter must say, on a claim decided before these facts were kept."""
        with self._open(claim_id, user_id) as (detail, user):
            needs = letter_needs(detail.claim)
            given = {"approved_amount": amount or None, "decision_reason": _clean(reason)}
            found = {name: given[name] for name in needs if given[name] is not None}
            if not needs or len(found) < len(needs):
                raise NotAllowed("Fill in everything the letter needs" if needs else "The letter has all it needs")
            self._record(
                detail.claim.evolve(**found), user, "Recorded what the letter must say", TimelineKind.APPROVAL,
                {"letter_facts": True},
            )

    def recommend_appeal(
        self, claim_id: str, user_id: str, *, outcome: AppealOutcome, reason: str, amount: Decimal | None = None
    ) -> None:
        """The handler recommends. The manager decides."""
        with self._open(claim_id, user_id, stage=Stage.APPEAL_RESOLUTION) as (detail, user):
            if open_recommendation(detail):
                raise NotAllowed("The manager is already looking at a recommendation")
            if outcome is AppealOutcome.UPHELD:
                amount = None
            elif not amount:
                raise NotAllowed("Enter the new amount we approve")
            self._record(
                handler_acted(detail.claim, self._now), user, f"Recommended to the manager that {OUTCOME_TEXT[outcome]}",
                TimelineKind.NOTE,
                {"appeal": {
                    "outcome": outcome.value, "reason": _text(reason, "Give the reason for your recommendation"),
                    "amount": float(amount) if amount else None,
                }},
            )

    def decide_appeal(
        self, claim_id: str, user_id: str, *, recommendation_key: str, approved: bool, note: str | None = None
    ) -> None:
        with self._open(claim_id, user_id, Role.MANAGER, Stage.APPEAL_RESOLUTION) as (detail, user):
            found = open_recommendation(detail)
            if found is None or found.key != recommendation_key:
                raise NotAllowed("This recommendation is no longer waiting for a decision")
            data = {"recommendation_key": found.key, "approved": approved}
            if not approved:
                data["note"] = _text(note, "Tell the handler what to change")
                self._record(detail.claim, user, "Sent the appeal back to the handler", TimelineKind.APPROVAL, data)
                return
            # The old amount must never be reused. `letter_needs` can't tell it from a new one, so it is replaced here.
            changes = {"appeal_outcome": found.outcome, "decision_reason": found.reason}
            if found.outcome is AppealOutcome.OVERTURNED:
                changes["approved_amount"] = Decimal(str(found.amount))
            self._record(
                detail.claim.evolve(**changes), user, f"Decided the appeal: {OUTCOME_TEXT[found.outcome]}",
                TimelineKind.APPROVAL, data | {"letter_facts": True},
            )
            self._advance(claim_id, user, Stage.FINAL, "The appeal was decided.")

    # Any stage

    def move(self, claim_id: str, user_id: str, *, to_stage: Stage, reason: str | None = None) -> None:
        """Confirm a move whose needs are met, or go back for more documents."""
        with self._open(claim_id, user_id) as (detail, user):
            self._check_letter_sent(detail.claim)
            if problems := problems_with(self.context, detail, to_stage, self._now):
                raise NotAllowed(". ".join(problems))
            back = to_stage is Stage.DOCUMENTS and detail.claim.stage is not Stage.COVERAGE
            why = _text(reason, "Say which documents you need") if back else _clean(reason) or "Confirmed by the handler."
            self._advance(claim_id, user, to_stage, why)

    def close(self, claim_id: str, user_id: str) -> None:
        with self._open(claim_id, user_id) as (detail, user):
            if any(d.status in PENDING_DRAFTS for d in self._store.list_drafts(claim_id)):
                raise NotAllowed("An email on this claim is still waiting for approval")
            record(
                self.context, detail.claim, f"{claim_id}:closed", self._now, TimelineKind.CLOSED, user.user_id, "Claim closed",
                changed=close_claim(detail.claim, self._now), data={},
            )

    def log_note(
        self, claim_id: str, user_id: str, *, text: str, is_call: bool = False, waiting_on: WaitingOn | None = None
    ) -> None:
        """Counts as work on the claim, so it restarts the stale clock."""
        with self._open(claim_id, user_id) as (detail, user):
            text = _text(text, "Write the note")
            self._record(handler_acted(detail.claim, self._now, waiting_on), user, f"Call: {text}" if is_call else text)

    # Helpers

    @property
    def _now(self) -> datetime:
        return self.context.clock.now()

    @contextmanager
    def _open(self, claim_id: str, user_id: str, role: Role = Role.HANDLER, stage: Stage | None = None):
        """The claim and the person, if this person may act on it now."""
        with self._hold(claim_id):
            detail = self._detail(claim_id)
            user = self._user(detail.claim.team_id, user_id)
            if role is Role.HANDLER:
                self._check_handler(detail.claim, user)
            elif user.role is not role:
                raise NotAllowed("Only the manager can decide this")
            if detail.claim.closed_at:
                raise NotAllowed("This claim is closed")
            if stage and detail.claim.stage is not stage:
                raise NotAllowed(f"This claim is now in {detail.claim.stage.label}")
            yield detail, user

    def _record(
        self, claim: Claim, user: User, summary: str, kind: TimelineKind = TimelineKind.NOTE, data: dict | None = None
    ) -> None:
        record(
            self.context, claim, f"{claim.claim_id}:by-{user.user_id}:{uuid4().hex[:12]}", self._now, kind, user.user_id,
            summary, changed=claim, data=data or {},
        )

    def _advance(self, claim_id: str, user: User, to_stage: Stage, why: str) -> None:
        """Move if the stage's needs are met. If not, the claim stays and its next step says what is missing."""
        detail: ClaimDetail = self._detail(claim_id)
        if not problems_with(self.context, detail, to_stage, self._now):
            self._move(
                detail, MoveProposal(to_stage=to_stage, evidence=why, confidence=1), user.user_id,
                f"{claim_id}:by-{user.user_id}:{uuid4().hex[:12]}", {},
            )

    @staticmethod
    def _check_letter_sent(claim: Claim) -> None:
        """Moving on without the letter would leave the claimant with no decision and no appeal window."""
        if claim.stage is Stage.DECISION and letter_due(claim):
            raise NotAllowed("Send the decision letter first. The claim then moves on by itself")

    def _check_loss_date(self, loss_date: date | None) -> None:
        if loss_date and loss_date > local_date(self._now, self.context.config):
            raise NotAllowed("The loss date can't be in the future")

    def _next_claim_id(self, team_id: str) -> str:
        year = local_date(self._now, self.context.config).year
        number = max((int(s.claim.claim_id.split("-")[2]) for s in self._store.list_claims(team_id)), default=0) + 1
        while self._store.get_claim(f"CLM-{year}-{number:05}"):  # another team may have it
            number += 1
        return f"CLM-{year}-{number:05}"


def unanswered_emails(detail: ClaimDetail, address: str, covered: set[str]) -> list[Email]:
    """Emails from this address that nobody has answered, apart from those a waiting draft covers. Oldest first."""
    answered = {e.data.get("answers_email_id") for e in detail.timeline} | covered
    automated = {e.data["email_id"] for e in detail.timeline if e.data.get("is_automated") and "email_id" in e.data}
    return [
        e for e in detail.emails
        if e.from_address.casefold() == address.casefold() and e.email_id not in answered | automated and not e.is_automated
    ]


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _text(text: str | None, problem: str) -> str:
    if found := _clean(text):
        return found
    raise NotAllowed(problem)
