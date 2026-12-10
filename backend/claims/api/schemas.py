"""What the dashboard API returns. The dashboard's `lib/api.ts` mirrors these."""

from datetime import date

from pydantic import AwareDatetime, BaseModel, Field, PositiveInt

from claims.models import Circumstance, ClaimStatus, Contact, Deadline, Stage, TimelineKind, WaitingOn


class StageInfo(BaseModel):
    key: Stage
    number: str
    label: str


class ClaimCard(BaseModel):
    """One claim on the pipeline."""

    claim_id: str
    policyholder_name: str
    handler_id: str | None
    handler_name: str | None
    stage: StageInfo
    waiting_on: WaitingOn
    status: ClaimStatus
    reasons: list[str]
    # None when the stage has no stale clock
    limit_business_days: int | None
    business_days_used: float | None
    stale_at: AwareDatetime | None
    escalates_at: AwareDatetime | None
    deadlines: list[Deadline]  # soonest first


class DocumentLine(BaseModel):
    """A required document, or an extra one that was received."""

    type: str
    name: str
    required: bool
    status: str  # verified, pending, rejected or missing
    reason: str | None = None
    received_at: AwareDatetime | None = None


class TimelineEntry(BaseModel):
    key: str
    occurred_at: AwareDatetime
    kind: TimelineKind
    actor: str  # a name where the person is known
    summary: str


class ClaimDetail(BaseModel):
    card: ClaimCard
    closed_at: AwareDatetime | None
    stage_entered_at: AwareDatetime
    clock_started_at: AwareDatetime
    policy_number: str | None
    loss_date: date | None
    circumstances: list[Circumstance]
    contacts: list[Contact]
    brief: str | None
    documents: list[DocumentLine]
    timeline: list[TimelineEntry]  # newest first


class Pipeline(BaseModel):
    stages: list[StageInfo]
    claims: list[ClaimCard]  # open claims only


class HandlerRow(BaseModel):
    user_id: str
    name: str
    open_claims: int
    by_status: dict[ClaimStatus, int]
    average_response_business_days: float | None  # None until the handler has answered an email
    unanswered_emails: int  # not in the average


class Limits(BaseModel):
    """The limits the simulator can change."""

    stage_limits_business_days: dict[Stage, PositiveInt]
    manager_alert_business_days: PositiveInt


class Change(BaseModel):
    """A claim whose status got worse."""

    claim_id: str
    policyholder_name: str
    handler_id: str | None
    status: ClaimStatus
    occurred_at: AwareDatetime
    reason: str


class SimulatorState(BaseModel):
    now: AwareDatetime
    limits: Limits


class SimulatorUpdate(SimulatorState):
    changes: list[Change]  # oldest first


class AdvanceRequest(BaseModel):
    days: int = Field(ge=1, le=90)


class InboxEmail(BaseModel):
    """An email no agent has processed yet."""

    email_id: str
    from_address: str
    subject: str
    body: str
    sent_at: AwareDatetime


class NewEmail(BaseModel):
    """An email to inject. It names its claim only in its text, as a real one would."""

    from_address: str = Field(pattern=r"^[^@\s]+@[^@\s]+$", max_length=254)
    subject: str = Field(max_length=200)
    body: str = Field(min_length=1, max_length=10_000)
