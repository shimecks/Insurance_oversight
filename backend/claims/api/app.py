"""The dashboard's API. Run it from `backend/` with `python -m uvicorn claims.api.app:app`."""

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
from claims.api.schemas import (
    AdvanceRequest,
    ClaimDetail,
    HandlerRow,
    InboxEmail,
    Limits,
    NewEmail,
    Pipeline,
    SimulatorState,
    SimulatorUpdate,
)
from claims.api.simulator import NoData, Simulator
from claims.api.views import claim_card, claim_detail, stage_info
from claims.data import TEAM_ID, ClaimStore, load_dataset
from claims.data.replay import CLAIMS_ADDRESS
from claims.data.store import DEFAULT_PATH
from claims.models import ClaimStatus, Direction, Email, Stage
from claims.rules import business_days_between

app = FastAPI(title="Claims oversight")
_changing = Lock()  # two clock changes at once could skip or repeat a day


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
def read_claim(claim_id: str, store: Store, simulator: CurrentSimulator) -> ClaimDetail:
    found = store.get_claim(claim_id)
    if found is None or found.claim.team_id != TEAM_ID:
        raise HTTPException(404, "No such claim")
    users = {user.user_id: user for user in store.list_users(TEAM_ID)}
    assessment = simulator.assess(found.claim)
    return claim_detail(found.claim, assessment, users, found.documents, found.timeline, found.brief)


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
def advance_clock(request: AdvanceRequest, store: Store) -> SimulatorUpdate:
    with _changing:
        simulator = Simulator(store, TEAM_ID)
        changes = simulator.advance(request.days)
    return SimulatorUpdate(now=simulator.now, limits=simulator.limits, changes=changes)


@app.put("/simulator/limits")
def change_limits(limits: Limits, store: Store) -> SimulatorUpdate:
    if set(limits.stage_limits_business_days) != set(Stage) - {Stage.APPEAL_FILING}:
        raise HTTPException(422, "Give a limit for every stage except the appeal filing window")
    with _changing:
        simulator = Simulator(store, TEAM_ID)
        changes = simulator.change_limits(limits)
    return SimulatorUpdate(now=simulator.now, limits=simulator.limits, changes=changes)


@app.post("/simulator/reset")
def reset(store: Store, path: DatabasePath) -> SimulatorState:
    """Put back the original claims, time and limits."""
    with _changing:
        load_dataset(path)
        simulator = Simulator(store, TEAM_ID)
    return SimulatorState(now=simulator.now, limits=simulator.limits)
