"""What the dashboard API returns. The dashboard's `lib/api.ts` mirrors these."""

from datetime import date

from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, PositiveInt

from claims.approvals.queues import DraftToApprove
from claims.models import (
    Circumstance,
    ClaimStatus,
    Contact,
    Deadline,
    Direction,
    EmailType,
    OpenItem,
    SensitiveTopic,
    Stage,
    TimelineKind,
    WaitingOn,
)
from claims.swarm.dispatcher import MAX_CONCURRENCY
from claims.swarm.service import RunSummary, SwarmProgress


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
    open_items: list[OpenItem]  # promises and questions nobody has settled, oldest first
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
    follow_ups_sent: int = 0  # by the agents, on the simulated days that passed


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


# People


class Person(BaseModel):
    user_id: str
    name: str


class TeamInfo(BaseModel):
    name: str
    auto_send_enabled: bool  # the off switch for automatic emails
    manager: Person
    handlers: list[Person]


class AutoSend(BaseModel):
    enabled: bool


# Approvals. `claims.approvals.queues.Queue` is returned as it is.


class DraftDecision(BaseModel):
    user_id: str
    approved: bool
    note: str | None = Field(default=None, max_length=2000)
    subject: str | None = Field(default=None, max_length=300)  # the handler's edits
    body: str | None = Field(default=None, max_length=20_000)
    waiting_on: WaitingOn | None = None  # who acts next, if the reply changes that


class MoveDecision(BaseModel):
    user_id: str
    proposal_key: str
    approved: bool


class DocumentDecision(BaseModel):
    user_id: str
    verified: bool
    reason: str | None = Field(default=None, max_length=1000)  # required to reject


class FileEmail(BaseModel):
    """The claim a person picked for an email that matched none."""

    claim_id: str


class SentEmail(BaseModel):
    """An email the agent sent with no approval."""

    email_id: str
    claim_id: str
    policyholder_name: str
    handler_name: str | None
    email_type: EmailType
    to_address: str
    subject: str
    body: str
    sent_at: AwareDatetime


# Demo mailbox: play the claimant, and see what the agent does


type AgentState = Literal["idle", "working", "failed"]


class MailboxEntry(BaseModel):
    """One claimant in the list."""

    claim_id: str
    name: str
    address: str
    stage: StageInfo
    last_subject: str | None
    last_text: str | None
    last_at: AwareDatetime | None
    unread_by_agent: int  # waiting in the inbox
    drafts_waiting: int  # replies that need a person
    agent: AgentState


class Reading(BaseModel):
    """What the agent understood from an email."""

    summary: str
    sensitive_topics: list[SensitiveTopic]
    next_actor: WaitingOn
    unsure: bool
    is_automated: bool


class MailboxMessage(BaseModel):
    email_id: str
    direction: Direction  # inbound is from the claimant
    from_name: str
    subject: str
    body: str
    sent_at: AwareDatetime
    sent_automatically: bool  # outbound with no approval
    processed: bool  # False while it waits for the agent
    reading: Reading | None = None  # only for emails the agent has read


class Conversation(BaseModel):
    claim_id: str
    contact: Contact
    stage: StageInfo
    handler: Person | None
    agent: AgentState
    agent_error: str | None
    messages: list[MailboxMessage]  # oldest first
    pending: list[DraftToApprove]  # replies the agent wrote that a person must approve


class NewMessage(BaseModel):
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=10_000)


# Swarm


class SwarmView(BaseModel):
    model: str  # the LLM in use
    waiting_emails: int
    current: SwarmProgress  # the latest run, even if it has finished
    history: list[RunSummary]  # newest first, so runs at 1, 5 and 25 agents can be compared


class StartSwarm(BaseModel):
    max_concurrency: int = Field(ge=1, le=MAX_CONCURRENCY)
