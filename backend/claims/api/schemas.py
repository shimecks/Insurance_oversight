"""What the dashboard API returns. The dashboard's `lib/api.ts` mirrors these."""

from datetime import date

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, PositiveInt

from claims.approvals.queues import DraftToApprove
from claims.approvals.steps import ClaimStep
from claims.models import (
    AppealOutcome,
    Circumstance,
    ClaimStatus,
    Contact,
    Deadline,
    Decision,
    Direction,
    DraftStatus,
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


# One event, opened from the timeline


class Attachment(BaseModel):
    type: str
    source_file: str
    status: str  # verified, pending or rejected


class EventEmail(BaseModel):
    """An email exactly as it was sent or received."""

    email_id: str
    direction: Direction
    from_address: str
    to_address: str
    subject: str
    body: str
    sent_at: AwareDatetime
    sent_automatically: bool
    attachments: list[Attachment]


class EventDraft(BaseModel):
    """The draft behind an event, as it is now and as the agent first wrote it."""

    status: DraftStatus
    to_address: str
    subject: str
    body: str
    written_by_agent: bool  # False for an email the handler wrote
    from_template: bool  # filled in by code, with no AI model
    original_subject: str | None  # None when the first text wasn't recorded
    original_body: str | None
    edited: bool | None
    handler_notes: list[str]  # the agent's notes. Never part of the email.


class EventRecord(BaseModel):
    """From our own records. Empty when the event has no email or draft."""

    key: str
    emails: list[EventEmail]  # oldest first
    draft: EventDraft | None
    has_trace: bool  # False when no agent run is linked to the event


class LlmCall(BaseModel):
    """One question to the AI model, as Langfuse recorded it."""

    step: str
    model: str | None
    seconds: float
    tokens: int
    cost_usd: float
    error: str | None
    instructions: str | None
    facts: Any  # what it was given to read
    answer: Any  # None when the call failed


class TracedRun(BaseModel):
    trace_id: str
    reason: str  # approval when a decision woke a paused run
    started_at: AwareDatetime  # real time, not the simulator's
    seconds: float
    failed: bool
    error: str | None
    url: str | None  # the full trace in Langfuse
    calls: list[LlmCall]  # in order. Empty when the run used only templates and rules.


class EventTrace(BaseModel):
    runs: list[TracedRun]  # in order
    missing: int  # linked traces that Langfuse doesn't have, or not yet


type AgentState = Literal["idle", "working", "failed"]


class Findings(BaseModel):
    """What people have recorded so far. None means not recorded yet."""

    policy_active_on_loss_date: bool | None
    coverage_confirmed: bool | None
    liability_finding: str | None
    recommended_amount: float | None  # internal
    decision: Decision | None
    decision_reason: str | None
    approved_amount: float | None
    appeal_outcome: AppealOutcome | None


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
    findings: Findings
    step: ClaimStep | None  # what the claim needs to leave its stage. None once it is closed.
    pending: list[DraftToApprove]  # emails waiting for approval
    agent: AgentState
    agent_error: str | None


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
    documents: list[str] = Field(default=[], max_length=20)  # types of sample document to attach


# Moving a claim on. Each action needs the right person, and the rules are checked again.


class NewClaimForm(BaseModel):
    user_id: str
    name: str = Field(min_length=1, max_length=200)
    policy_number: str | None = Field(default=None, max_length=50)
    vin: str | None = Field(default=None, max_length=50)
    loss_date: date | None = None
    circumstances: list[Circumstance] = []


class NewClaimGuess(BaseModel):
    """What the agent read in an email, to fill in the form."""

    name: str | None
    policy_number: str | None
    vin: str | None
    loss_date: date | None
    circumstances: list[Circumstance]


class OpenedClaim(BaseModel):
    claim_id: str


Reason = Annotated[str | None, Field(max_length=4000)]
Dollars = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class Assign(BaseModel):
    action: Literal["assign"]
    handler_id: str


class RecordDetails(BaseModel):
    action: Literal["details"]
    policy_number: str | None = Field(default=None, max_length=50)
    loss_date: date | None = None


class RecordCoverage(BaseModel):
    action: Literal["coverage"]
    policy_active: bool
    covered: bool
    reason: Reason = None


class RecordLiability(BaseModel):
    action: Literal["liability"]
    finding: str = Field(max_length=2000)


class RecordAmount(BaseModel):
    action: Literal["amount"]
    amount: Dollars


class RecordDecision(BaseModel):
    action: Literal["decision"]
    decision: Decision
    reason: Reason = None
    amount: Dollars | None = None


class RecordLetterFacts(BaseModel):
    action: Literal["letter_facts"]
    reason: Reason = None
    amount: Dollars | None = None


class RecommendAppeal(BaseModel):
    action: Literal["appeal"]
    outcome: AppealOutcome
    reason: str = Field(max_length=4000)
    amount: Dollars | None = None


class DecideAppeal(BaseModel):
    action: Literal["appeal_decision"]
    recommendation_key: str
    approved: bool
    note: Reason = None


class MoveStage(BaseModel):
    action: Literal["move"]
    to_stage: Stage
    reason: Reason = None


class CloseClaim(BaseModel):
    action: Literal["close"]


class LogNote(BaseModel):
    action: Literal["note"]
    text: str = Field(max_length=4000)
    is_call: bool = False
    waiting_on: WaitingOn | None = None


class WriteEmail(BaseModel):
    action: Literal["email"]
    to_address: str = Field(max_length=254)
    subject: str = Field(default="", max_length=300)
    body: str = Field(max_length=20_000)
    waiting_on: WaitingOn | None = None


type ClaimAction = Annotated[
    Assign | RecordDetails | RecordCoverage | RecordLiability | RecordAmount | RecordDecision | RecordLetterFacts
    | RecommendAppeal | DecideAppeal | MoveStage | CloseClaim | LogNote | WriteEmail,
    Field(discriminator="action"),
]


class ActionRequest(BaseModel):
    user_id: str
    do: ClaimAction


class DraftRequest(BaseModel):
    """Ask the agent to search the policies and draft an email. The draft waits for the handler to edit and send."""

    user_id: str
    to_address: str = Field(max_length=254)  # someone on the claim
    instruction: str | None = Field(default=None, max_length=2000)  # what it should say. Left out: where things stand


class ActionResult(BaseModel):
    """Where the claim stands after the action."""

    stage: StageInfo
    closed: bool
    email: DraftStatus | None = None  # for an email the handler wrote


# Swarm


class SwarmView(BaseModel):
    model: str  # the LLM in use
    waiting_emails: int
    waiting_claims: int
    current: SwarmProgress  # the latest run, even if it has finished
    history: list[RunSummary]  # newest first, so runs at 1, 5 and 25 agents can be compared


class StartSwarm(BaseModel):
    max_concurrency: int = Field(ge=1, le=MAX_CONCURRENCY)
    max_claims: int | None = Field(default=None, ge=1, description="Urgent claims first. All of them if left out.")


class RunEmail(BaseModel):
    """An email in a run's review, either way."""

    email_id: str
    subject: str
    body: str
    sent_at: AwareDatetime


class ReviewItem(BaseModel):
    """What the latest run did on one claim."""

    claim_id: str
    policyholder_name: str
    stage: StageInfo
    handler: Person | None
    error: str | None
    received: list[RunEmail]  # what the run read, oldest first
    sent: list[RunEmail]  # what answered it
    pending: list[DraftToApprove]
