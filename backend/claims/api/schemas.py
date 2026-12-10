"""What the dashboard API returns. The dashboard's `lib/api.ts` mirrors these."""

from datetime import date

from pydantic import AwareDatetime, BaseModel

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
