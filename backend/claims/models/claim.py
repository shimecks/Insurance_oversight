from datetime import date
from decimal import Decimal
from typing import Self

from pydantic import AwareDatetime, Field, model_validator

from claims.models.base import ClaimId, Model
from claims.models.enums import AppealOutcome, Circumstance, Decision, ItemKind, Stage, WaitingOn
from claims.models.people import Contact


class Claim(Model):
    """The claim record and source of truth.

    Change the stage and the stale clock only through `claims.rules`, which applies the business rules.
    """

    claim_id: ClaimId
    team_id: str
    policyholder_name: str
    driver_name: str | None = None  # the policyholder if nobody was driving
    injured_name: str | None = None  # only for injury claims
    vin: str | None = None
    circumstances: frozenset[Circumstance] = frozenset()
    contacts: tuple[Contact, ...] = ()

    stage: Stage = Stage.SUBMITTED
    stage_entered_at: AwareDatetime
    closed_at: AwareDatetime | None = None

    # Stale clock
    waiting_on: WaitingOn = WaitingOn.HANDLER
    clock_started_at: AwareDatetime
    unanswered_follow_ups: int = Field(default=0, ge=0)  # automatic follow-ups only
    last_receipt_at: AwareDatetime | None = None

    # Facts needed to leave each stage, in stage order
    policy_number: str | None = None
    loss_date: date | None = None
    handler_id: str | None = None
    acknowledged_at: AwareDatetime | None = None
    policy_active_on_loss_date: bool | None = None  # None means not checked yet
    coverage_confirmed: bool | None = None
    liability_finding: str | None = None
    recommended_amount: Decimal | None = Field(default=None, ge=0)
    decision: Decision | None = None
    decision_confirmed_by: str | None = None  # user ID of the handler
    decision_reason: str | None = None  # the handler's words. The letter explains the decision from this.
    approved_amount: Decimal | None = Field(default=None, ge=0)  # what we tell the claimant, unlike `recommended_amount`
    appeal_filed_at: AwareDatetime | None = None  # when we received it, even if it was late
    appeal_outcome: AppealOutcome | None = None
    final_letter_sent_at: AwareDatetime | None = None

    # Start of the appeal window. Stays empty until the letter is really sent.
    decision_letter_sent_at: AwareDatetime | None = None
    # Decision notice deadline: 21 days from proof of loss, then 45 from each written reason for delay
    proof_of_loss_completed_at: AwareDatetime | None = None
    delay_notice_sent_at: AwareDatetime | None = None  # the latest one


class ClaimBrief(Model):
    """Short rolling summary of a claim. Can be rebuilt from the timeline."""

    claim_id: ClaimId
    text: str
    updated_at: AwareDatetime
    covers_event: str | None = None  # key of the last timeline event it includes. Later ones are new to the agent.


class OpenItem(Model):
    """A promise or question on a claim. Kept outside the brief, so rewriting the brief can't lose it."""

    item_id: str
    claim_id: ClaimId
    kind: ItemKind
    owed_by: WaitingOn
    text: str
    source_id: str  # the email ID or timeline key it comes from
    opened_at: AwareDatetime
    settled_at: AwareDatetime | None = None  # None while open
    settled_by: str | None = None  # the email ID or timeline key that settled it

    @model_validator(mode="after")
    def _settled_by_something(self) -> Self:
        if (self.settled_at is None) != (self.settled_by is None):
            raise ValueError("A settled item needs both when and by what")
        return self
