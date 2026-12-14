"""The dashboard's API. Run it from `backend/` with `python -m uvicorn claims.api.app:app`."""

import logging
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
from statistics import mean
from threading import Lock
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from claims.agent.activity import ActivityUnavailable, ClaimActivity, get_activity
from claims.agent.llm import model_name
from claims.agent.matching import find_claim_id
from claims.agent.workflow import PENDING_DRAFTS
from claims.api.casework import do_action
from claims.api.demo import router as demo_router
from claims.api.event import event_record, linked_traces, read_traces
from claims.api.mailbox import conversation, mailbox_entry, next_subject
from claims.api.schemas import (
    ActionRequest,
    ActionResult,
    AdvanceRequest,
    AutoSend,
    ClaimDetail,
    Conversation,
    DocumentDecision,
    DraftDecision,
    DraftRequest,
    EventRecord,
    EventTrace,
    FileEmail,
    HandlerRow,
    InboxEmail,
    Limits,
    MailboxEntry,
    MoveDecision,
    NewClaimForm,
    NewClaimGuess,
    NewEmail,
    NewMessage,
    OpenedClaim,
    Person,
    Pipeline,
    ReviewItem,
    RunEmail,
    SentEmail,
    SimulatorState,
    SimulatorUpdate,
    StartSwarm,
    SwarmView,
    TeamInfo,
)
from claims.api.simulator import NoData, Simulator
from claims.approvals import ClaimBusy, NotAllowed, Queue, next_step, read_queue
from claims.approvals.queues import draft_to_approve
from claims.api.views import claim_card, claim_detail, stage_info
from claims.data import TEAM_ID, ClaimStore, load_dataset
from claims.data import ClaimDetail as StoredClaim
from claims.data.documents import demo_document
from claims.data.replay import CLAIMS_ADDRESS
from claims.data.store import DEFAULT_PATH
from claims.knowledge.checklist import load_requirements
from claims.models import (
    Claim,
    ClaimStatus,
    Direction,
    Document,
    DraftStatus,
    Email,
    EmailDraft,
    Stage,
    TimelineEvent,
    TimelineKind,
)
from claims.rules import MoveNotAllowed, business_days_between
from claims.swarm.service import Swarm

log = logging.getLogger(__name__)
app = FastAPI(title="Claims oversight")
_changing = Lock()  # two clock changes at once could skip or repeat a day
app.include_router(demo_router)


def get_path() -> Path:
    """Tests override this to use their own database."""
    return DEFAULT_PATH


DatabasePath = Annotated[Path, Depends(get_path)]
open_store = cache(ClaimStore)


def get_store(path: DatabasePath) -> ClaimStore:
    return open_store(path)


Store = Annotated[ClaimStore, Depends(get_store)]


def get_simulator(store: Store) -> Simulator:
    return Simulator(store, TEAM_ID)


CurrentSimulator = Annotated[Simulator, Depends(get_simulator)]


@cache
def open_swarm(path: Path) -> Swarm:
    """One for each database, because it holds the claim locks."""
    return Swarm(open_store(path), TEAM_ID, path.with_name("runs.db"))


def get_swarm(path: DatabasePath) -> Swarm:
    return open_swarm(path)


CurrentSwarm = Annotated[Swarm, Depends(get_swarm)]


@app.exception_handler(NotAllowed)
@app.exception_handler(ClaimBusy)
@app.exception_handler(MoveNotAllowed)
def refused(_request: Request, error: Exception) -> JSONResponse:
    """These messages are written for people."""
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(NoData)
def no_data(_request: Request, _error: NoData) -> JSONResponse:
    return JSONResponse({"detail": "No claims are loaded. Load the demo dataset first."}, status_code=503)


@app.get("/claims")
def read_pipeline(store: Store, simulator: CurrentSimulator) -> Pipeline:
    users = {user.user_id: user for user in store.list_users(TEAM_ID)}
    claims = [summary.claim for summary in store.list_claims(TEAM_ID)]
    return Pipeline(
        stages=[stage_info(stage) for stage in Stage],
        claims=[claim_card(c, simulator.assess(c), users) for c in claims if c.closed_at is None],
    )


@app.get("/claims/{claim_id}")
def read_claim(claim_id: str, store: Store, simulator: CurrentSimulator, swarm: CurrentSwarm) -> ClaimDetail:
    found = store.get_claim(claim_id)
    if found is None or found.claim.team_id != TEAM_ID:
        raise HTTPException(404, "No such claim")
    users = {user.user_id: user for user in store.list_users(TEAM_ID)}
    assessment = simulator.assess(found.claim)
    return claim_detail(
        found.claim, assessment, users, found.documents, found.timeline, found.brief, store.list_items(claim_id),
        next_step(swarm.desk.context, found),
        [draft_to_approve(found, d) for d in store.list_drafts(claim_id) if d.status in PENDING_DRAFTS],
        swarm.claim_work(claim_id),
    )


@app.post("/claims/{claim_id}/actions")
def act_on_claim(claim_id: str, request: ActionRequest, store: Store, swarm: CurrentSwarm) -> ActionResult:
    """Anything a person records on a claim. The agent then does what the new stage calls for, in the background."""
    email = do_action(swarm.desk, claim_id, request.user_id, request.do)
    swarm.continue_claim(claim_id)
    claim = store.get_claim(claim_id).claim
    return ActionResult(stage=stage_info(claim.stage), closed=claim.closed_at is not None, email=email)


@app.post("/claims/{claim_id}/agent", status_code=202)
def ask_agent(claim_id: str, store: Store, swarm: CurrentSwarm) -> None:
    """Do the stage's work again: a new suggestion, letter or acknowledgement."""
    _open_claim(store, claim_id)
    if not swarm.continue_claim(claim_id, again=True):
        raise HTTPException(409, "There is nothing for the agent to do on this claim now")


@app.post("/claims/{claim_id}/draft", status_code=202)
def ask_for_draft(claim_id: str, request: DraftRequest, store: Store, swarm: CurrentSwarm) -> None:
    """Have the agent search the policies and draft an email, in the background. Read the claim to see it."""
    _open_claim(store, claim_id)
    swarm.draft_email(claim_id, request.user_id, to_address=request.to_address, instruction=request.instruction)


@app.get("/claims/{claim_id}/activity")
def read_activity(claim_id: str, store: Store) -> ClaimActivity:
    """Separate from the claim itself, because Langfuse can take seconds to answer."""
    found = store.get_claim(claim_id)
    if found is None or found.claim.team_id != TEAM_ID:
        raise HTTPException(404, "No such claim")
    try:
        return get_activity(claim_id)
    except ActivityUnavailable as error:
        raise HTTPException(503, str(error)) from error


@app.get("/claims/{claim_id}/event")
def read_event(claim_id: str, key: str, store: Store) -> EventRecord:
    """The email and draft behind one event on the timeline."""
    detail, event = _find_event(store, claim_id, key)
    return event_record(detail, event, store.list_drafts(claim_id))


@app.get("/claims/{claim_id}/event/trace")
def read_event_trace(claim_id: str, key: str, store: Store) -> EventTrace:
    """What the agent read and answered. Separate, because Langfuse can take seconds to answer."""
    detail, event = _find_event(store, claim_id, key)
    try:
        return read_traces(linked_traces(detail, event))
    except ActivityUnavailable as error:
        raise HTTPException(503, str(error)) from error


def _find_event(store: ClaimStore, claim_id: str, key: str) -> tuple[StoredClaim, TimelineEvent]:
    found = store.get_claim(claim_id)
    if found is None or found.claim.team_id != TEAM_ID:
        raise HTTPException(404, "No such claim")
    event = next((e for e in found.timeline if e.key == key), None)
    if event is None:
        raise HTTPException(404, "No such event on this claim")
    return found, event


@app.get("/inbox")
def read_inbox(store: Store) -> list[InboxEmail]:
    """Newest first."""
    emails = reversed(store.list_new_emails())
    return [InboxEmail.model_validate(email, from_attributes=True) for email in emails]


@app.post("/inbox", status_code=201)
def inject_email(new: NewEmail, store: Store, simulator: CurrentSimulator) -> InboxEmail:
    """Add an email at the simulated time. Matching it to a claim is the agent's job."""
    email_id = f"EML-{uuid4().hex[:12]}"
    email = Email(
        email_id=email_id,
        claim_id=None,
        thread_id=email_id,
        direction=Direction.INBOUND,
        to_address=CLAIMS_ADDRESS,
        sent_at=simulator.now,
        **new.model_dump(),
    )
    store.add_email(email, is_new=True)
    return InboxEmail.model_validate(email, from_attributes=True)


@app.get("/handlers")
def read_handlers(store: Store, simulator: CurrentSimulator) -> list[HandlerRow]:
    statuses: defaultdict[str | None, Counter] = defaultdict(Counter)
    for summary in store.list_claims(TEAM_ID):
        if summary.claim.closed_at is None:
            statuses[summary.claim.handler_id][simulator.assess(summary.claim).status] += 1

    waits: defaultdict[str, list[float]] = defaultdict(list)
    unanswered = Counter()
    for email in store.list_response_times(TEAM_ID):
        if email.answered_at:
            days = business_days_between(email.received_at, email.answered_at, simulator.config)
            waits[email.handler_id].append(days)
        else:
            unanswered[email.handler_id] += 1

    return [
        HandlerRow(
            user_id=handler.user_id,
            name=handler.name,
            open_claims=statuses[handler.user_id].total(),
            by_status={status: statuses[handler.user_id][status] for status in ClaimStatus},
            average_response_business_days=mean(waits[handler.user_id]) if waits[handler.user_id] else None,
            unanswered_emails=unanswered[handler.user_id],
        )
        for handler in store.list_handlers(TEAM_ID)
    ]


@app.get("/simulator")
def read_simulator(simulator: CurrentSimulator) -> SimulatorState:
    return SimulatorState(now=simulator.now, limits=simulator.limits)


@app.post("/simulator/advance")
def advance_clock(request: AdvanceRequest, store: Store, swarm: CurrentSwarm) -> SimulatorUpdate:
    sent = 0

    def send_follow_ups() -> None:
        nonlocal sent
        sent += sum(result.outcome == "done" for result in swarm.send_follow_ups())

    with _changing:
        simulator = Simulator(store, TEAM_ID)
        changes = simulator.advance(request.days, send_follow_ups)
    return SimulatorUpdate(now=simulator.now, limits=simulator.limits, changes=changes, follow_ups_sent=sent)


@app.put("/simulator/limits")
def change_limits(limits: Limits, store: Store) -> SimulatorUpdate:
    if set(limits.stage_limits_business_days) != set(Stage) - {Stage.APPEAL_FILING}:
        raise HTTPException(422, "Give a limit for every stage except the appeal filing window")
    with _changing:
        simulator = Simulator(store, TEAM_ID)
        changes = simulator.change_limits(limits)
    return SimulatorUpdate(now=simulator.now, limits=simulator.limits, changes=changes)


@app.post("/simulator/reset")
def reset(store: Store, path: DatabasePath, swarm: CurrentSwarm) -> SimulatorState:
    """Put back the original claims, time and limits."""
    with _changing:
        if swarm.is_busy():
            raise HTTPException(409, "Agents are still working. Reset when they have finished.")
        load_dataset(path)
        swarm.forget_failures()
        simulator = Simulator(store, TEAM_ID)
    return SimulatorState(now=simulator.now, limits=simulator.limits)


# The team


@app.get("/team")
def read_team(store: Store) -> TeamInfo:
    team = store.get_team(TEAM_ID)
    if team is None:
        raise NoData
    people = {u.user_id: Person(user_id=u.user_id, name=u.name) for u in store.list_users(TEAM_ID)}
    return TeamInfo(
        name=team.name, auto_send_enabled=team.auto_send_enabled, manager=people[team.manager_id],
        handlers=[people[handler.user_id] for handler in store.list_handlers(TEAM_ID)],
    )


@app.put("/team/auto-send")
def switch_auto_send(request: AutoSend, store: Store) -> TeamInfo:
    """When off, every automatic email waits for the handler instead."""
    team = store.get_team(TEAM_ID)
    if team is None:
        raise NoData
    store.save_team(team.evolve(auto_send_enabled=request.enabled))
    return read_team(store)


# Approvals


@app.get("/queue")
def read_waiting(user_id: str, store: Store, swarm: CurrentSwarm) -> Queue:
    """Everything waiting for this handler or manager."""
    user = next((u for u in store.list_users(TEAM_ID) if u.user_id == user_id), None)
    if user is None:
        raise HTTPException(404, "No such person on the team")
    return read_queue(swarm.desk.context, user)


@app.post("/drafts/{draft_id}/decision")
def decide_draft(draft_id: str, decision: DraftDecision, swarm: CurrentSwarm) -> EmailDraft:
    draft = swarm.desk.decide(
        draft_id, decision.user_id, approved=decision.approved, note=decision.note, subject=decision.subject,
        body=decision.body, waiting_on=decision.waiting_on,
    )
    if draft.status is DraftStatus.SENT:  # sending it may have finished a stage
        swarm.continue_claim(draft.claim_id)
    return draft


@app.post("/claims/{claim_id}/move")
def decide_move(claim_id: str, decision: MoveDecision, swarm: CurrentSwarm) -> Claim:
    claim = swarm.desk.decide_move(claim_id, decision.proposal_key, decision.user_id, approved=decision.approved)
    swarm.continue_claim(claim_id)
    return claim


@app.post("/claims/{claim_id}/documents/{document_id}")
def decide_document(
    claim_id: str, document_id: str, decision: DocumentDecision, swarm: CurrentSwarm
) -> Document:
    document = swarm.desk.decide_document(
        claim_id, document_id, decision.user_id, verified=decision.verified, reason=decision.reason
    )
    swarm.continue_claim(claim_id)
    return document


@app.get("/unmatched")
def read_unmatched(store: Store) -> list[InboxEmail]:
    """Emails that match no claim, so a person has to pick one. Oldest first."""
    return [InboxEmail.model_validate(email, from_attributes=True) for email in store.list_unmatched_emails()]


@app.post("/unmatched/{email_id}/file", status_code=204)
def file_email(email_id: str, request: FileEmail, store: Store, swarm: CurrentSwarm) -> None:
    """File the email under a claim, and wake that claim's agent."""
    _open_claim(store, request.claim_id)
    try:
        store.return_to_inbox(email_id, request.claim_id)
    except KeyError as error:
        raise HTTPException(404, "No such email") from error
    except ValueError as error:
        raise HTTPException(409, "This email already has a claim") from error
    swarm.wake_claim(request.claim_id)


@app.post("/unmatched/{email_id}/read")
def read_unmatched_email(email_id: str, store: Store, swarm: CurrentSwarm) -> NewClaimGuess:
    """What the agent thinks a new claim from this email should say. Changes nothing."""
    email = next((e for e in store.list_unmatched_emails() if e.email_id == email_id), None)
    if email is None:
        raise HTTPException(404, "No such email")
    try:
        return NewClaimGuess(**swarm.read_new_claim(email).model_dump())
    except Exception as error:
        log.exception("The agent could not read %s", email_id)
        raise HTTPException(502, "The agent couldn't read this email. Fill in the details yourself") from error


@app.post("/unmatched/{email_id}/claim", status_code=201)
def open_claim(email_id: str, form: NewClaimForm, swarm: CurrentSwarm) -> OpenedClaim:
    """Open a claim from the email, and let its agent read it."""
    claim = swarm.desk.open_claim(email_id, team_id=TEAM_ID, **form.model_dump())
    swarm.wake_claim(claim.claim_id)
    return OpenedClaim(claim_id=claim.claim_id)


@app.get("/sent")
def read_sent(store: Store) -> list[SentEmail]:
    """Every email the agents sent alone, newest first."""
    found = []
    for summary in store.list_claims(TEAM_ID):
        detail = store.get_claim(summary.claim.claim_id)
        emails = {email.email_id: email for email in detail.emails}
        for event in detail.timeline:
            if event.kind is TimelineKind.EMAIL_SENT and event.data.get("automatic"):
                email = emails[event.data["email_id"]]
                found.append(SentEmail(
                    email_id=email.email_id, claim_id=detail.claim.claim_id,
                    policyholder_name=detail.claim.policyholder_name,
                    handler_name=detail.handler.name if detail.handler else None,
                    email_type=event.data["email_type"], to_address=email.to_address, subject=email.subject,
                    body=email.body, sent_at=email.sent_at,
                ))
    return sorted(found, key=lambda email: email.sent_at, reverse=True)


# Demo mailbox


@app.get("/mailbox")
def read_mailbox(store: Store, swarm: CurrentSwarm) -> list[MailboxEntry]:
    """Every claimant on an open claim, with the latest conversation first."""
    new = store.list_new_emails()
    entries = [
        entry
        for summary in store.list_claims(TEAM_ID)
        if summary.claim.closed_at is None
        and (entry := mailbox_entry(store, summary.claim.claim_id, new, swarm.claim_work(summary.claim.claim_id)))
    ]
    return sorted(entries, key=lambda e: (e.last_at is not None, e.last_at), reverse=True)


@app.post("/mailbox", status_code=201)
def write_as_someone_new(new: NewEmail, store: Store, simulator: CurrentSimulator) -> InboxEmail:
    """Send an email as a person who has no claim. It goes straight to the emails a person has to sort."""
    email_id = f"EML-{uuid4().hex[:12]}"
    email = Email(
        email_id=email_id, claim_id=None, thread_id=email_id, direction=Direction.INBOUND, from_address=new.from_address,
        to_address=CLAIMS_ADDRESS, subject=new.subject, body=new.body, sent_at=simulator.now,
    )
    if find_claim_id(email):
        raise HTTPException(409, "This email names a claim. Open that claimant's mailbox to write it")
    store.add_email(email, is_new=False)
    return InboxEmail.model_validate(email, from_attributes=True)


@app.get("/mailbox/{claim_id}")
def read_conversation(claim_id: str, store: Store, swarm: CurrentSwarm) -> Conversation:
    _open_claim(store, claim_id)
    found = conversation(store, claim_id, swarm.claim_work(claim_id))
    if found is None:
        raise HTTPException(404, "This claim has no claimant to write as")
    return found


@app.post("/mailbox/{claim_id}", status_code=202)
def send_as_claimant(
    claim_id: str, new: NewMessage, store: Store, simulator: CurrentSimulator, swarm: CurrentSwarm
) -> Conversation:
    """Send an email as the claimant and wake the claim's agent. Poll the conversation to see the answer."""
    _open_claim(store, claim_id)
    found = conversation(store, claim_id, swarm.claim_work(claim_id))
    if found is None:
        raise HTTPException(404, "This claim has no claimant to write as")
    email_id = f"EML-{uuid4().hex[:12]}"
    if unknown := set(new.documents) - set(load_requirements()["documents"]) - {"appraisal"}:
        raise HTTPException(422, f"Unknown document: {sorted(unknown)[0]}")
    detail = store.get_claim(claim_id)
    documents = [
        demo_document(detail.claim, kind, simulator.now, len(detail.documents) + number)
        for number, kind in enumerate(dict.fromkeys(new.documents), 1)
    ]
    for document in documents:
        store.save_document(document)
    store.add_email(
        Email(
            email_id=email_id, claim_id=None, thread_id=email_id, direction=Direction.INBOUND,
            from_address=found.contact.email, to_address=CLAIMS_ADDRESS, sent_at=simulator.now,
            subject=next_subject(claim_id, new.subject, found), body=new.body,
            document_ids=[document.document_id for document in documents],
        ),
        is_new=True,
    )
    swarm.wake_claim(claim_id)
    return conversation(store, claim_id, swarm.claim_work(claim_id))


@app.post("/mailbox/{claim_id}/retry", status_code=202)
def retry_claim(claim_id: str, store: Store, swarm: CurrentSwarm) -> Conversation:
    """Wake the agent again after it failed. The emails it didn't finish are still in the inbox."""
    _open_claim(store, claim_id)
    swarm.wake_claim(claim_id)
    return read_conversation(claim_id, store, swarm)


# Swarm


@app.get("/swarm")
def read_swarm(store: Store, swarm: CurrentSwarm) -> SwarmView:
    return SwarmView(
        model=model_name(), waiting_emails=len(store.list_new_emails()),
        waiting_claims=swarm.count_waiting_claims(), current=swarm.progress(), history=swarm.history(),
    )


@app.post("/swarm/run", status_code=202)
def run_swarm(request: StartSwarm, store: Store, swarm: CurrentSwarm) -> SwarmView:
    """Start one agent for each claim with new email. Poll `GET /swarm` to follow them."""
    if not store.list_new_emails():
        raise HTTPException(409, "The inbox is empty, so there is nothing to do")
    if not swarm.start_inbox(request.max_concurrency, request.max_claims):
        raise HTTPException(409, "A run is already going")
    return read_swarm(store, swarm)


@app.get("/swarm/review")
def review_run(store: Store, swarm: CurrentSwarm) -> list[ReviewItem]:
    """Every claim in the latest run, with what the agents sent and what still needs a person."""
    found = []
    for job in swarm.progress().jobs:
        detail = store.get_claim(job.claim_id)
        if detail is None or job.state in ("queued", "working"):
            continue
        drafts = store.list_drafts(job.claim_id)
        answers = {d.draft_id for d in drafts if d.reply_to_email_id in job.email_ids and d.status is DraftStatus.SENT}
        sent = {f"SENT:{draft_id}" for draft_id in answers}
        handler = detail.handler
        found.append(ReviewItem(
            claim_id=job.claim_id, policyholder_name=detail.claim.policyholder_name, stage=stage_info(detail.claim.stage),
            handler=Person(user_id=handler.user_id, name=handler.name) if handler else None, error=job.error,
            received=[_run_email(e) for e in detail.emails if e.email_id in job.email_ids],
            sent=[_run_email(e) for e in detail.emails if e.email_id in sent],
            pending=[draft_to_approve(detail, d) for d in drafts if d.status in PENDING_DRAFTS],
        ))
    return found


def _run_email(email: Email) -> RunEmail:
    return RunEmail.model_validate(email, from_attributes=True)


def _open_claim(store: ClaimStore, claim_id: str) -> None:
    found = store.get_claim(claim_id)
    if found is None or found.claim.team_id != TEAM_ID:
        raise HTTPException(404, "No such claim")
    if found.claim.closed_at:
        raise HTTPException(409, "This claim is closed")
