"""Results produced by the rules, and the jobs that start claim agents."""

from datetime import date

from pydantic import AwareDatetime, Field

from claims.models.base import ClaimId, Model
from claims.models.enums import ActionKind, ClaimStatus, DeadlineKind, EmailRoute, JobReason, MoveRoute, Stage


class Deadline(Model):
    """A calendar-day deadline. The whole of `due_on` still counts as on time."""

    kind: DeadlineKind
    due_on: date
    days_left: int  # negative when missed


class ClaimAction(Model):
    """Something a claim needs now. It is returned on every check until the claim changes,
    so callers must skip keys they have already handled."""

    key: str
    claim_id: ClaimId
    kind: ActionKind
    reason: str


class Assessment(Model):
    """The stale engine's view of one claim at one moment."""

    claim_id: ClaimId
    checked_at: AwareDatetime
    status: ClaimStatus
    reasons: tuple[str, ...]
    # None when the stage has no stale clock. `escalates_at` is also None when the manager won't be alerted.
    limit_business_days: int | None = None
    business_days_used: float | None = None
    due_soon_at: AwareDatetime | None = None
    stale_at: AwareDatetime | None = None
    escalates_at: AwareDatetime | None = None
    deadlines: tuple[Deadline, ...] = ()
    actions: tuple[ClaimAction, ...] = ()


class MoveProposal(Model):
    to_stage: Stage
    evidence: str
    confidence: float = Field(ge=0, le=1)


class MoveReview(Model):
    route: MoveRoute
    problems: tuple[str, ...] = ()  # why the move can't be applied, even by a handler
    low_confidence: bool = False


class EmailRuling(Model):
    route: EmailRoute
    reasons: tuple[str, ...]


class Job(Model):
    """One claim that needs an agent."""

    key: str  # unique, so the same work can't be queued twice
    claim_id: ClaimId
    team_id: str
    reason: JobReason
    email_ids: tuple[str, ...] = ()  # oldest first
    urgent: bool = False
    created_at: AwareDatetime
