"""What a claim needs from a person to leave its stage. Plain code, no LLM."""

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import AwareDatetime

from claims.agent.stage_work import claimant, documents_complete, latest_suggestion
from claims.agent.workflow import PENDING_DRAFTS
from claims.data import ClaimDetail, ClaimStore, ClaimSummary
from claims.models import (
    AppealOutcome,
    Claim,
    ClaimId,
    DraftStatus,
    Model,
    MoveProposal,
    Role,
    Stage,
    User,
)
from claims.rules import ALLOWED_MOVES, RulesConfig, appeal_filing_due, letter_due, letter_needs, review_move
from claims.rules.interfaces import Clock

type StepKind = Literal[
    "assign", "details", "acknowledgement", "coverage", "documents", "liability", "damage", "amount", "decision",
    "letter_facts", "letter", "appeal_wait", "appeal", "appeal_decision", "move", "close",
]
CAN_GO_BACK = frozenset({Stage.INVESTIGATION, Stage.DAMAGE, Stage.EVALUATION})


class StepContext(Protocol):
    store: ClaimStore
    clock: Clock
    config: RulesConfig


class Recommendation(Model):
    """How the handler thinks an appeal should end."""

    key: str
    outcome: AppealOutcome
    amount: float | None  # only when overturned
    reason: str
    recommended_by: str
    recommended_at: AwareDatetime


class ClaimStep(Model):
    claim_id: ClaimId
    policyholder_name: str
    stage: Stage
    kind: StepKind
    owner: Role
    owner_id: str | None  # None when any handler may do it
    ready: bool  # False when there is nothing to do but wait
    since: AwareDatetime
    waiting_for: str | None = None  # why it isn't ready
    to_stage: Stage | None = None  # where confirming it moves the claim
    needs: tuple[str, ...] = ()  # claim fields still to fill in, for `details` and `letter_facts`
    suggestion: dict[str, Any] | None = None  # from the agent
    suggested_handler_id: str | None = None
    recommendation: Recommendation | None = None
    manager_note: str | None = None  # why the manager turned down the last recommendation
    can_request_documents: bool = False


def next_step(context: StepContext, detail: ClaimDetail) -> ClaimStep | None:
    """The one thing that stands between this claim and its next stage. None once it is closed."""
    claim = detail.claim
    if claim.closed_at:
        return None
    now = context.clock.now()

    def step(kind: StepKind, owner: Role = Role.HANDLER, **more) -> ClaimStep:
        team = context.store.get_team(claim.team_id)
        return ClaimStep(**{
            "claim_id": claim.claim_id, "policyholder_name": claim.policyholder_name, "stage": claim.stage, "kind": kind,
            "owner": owner, "owner_id": claim.handler_id if owner is Role.HANDLER else team.manager_id, "ready": True,
            "since": claim.stage_entered_at, "can_request_documents": claim.stage in CAN_GO_BACK,
        } | more)

    def move() -> ClaimStep | None:
        """The stage's needs are met, so a person can confirm it."""
        for stage in Stage:
            if stage in ALLOWED_MOVES[claim.stage] and not (stage is Stage.DOCUMENTS and claim.stage in CAN_GO_BACK):
                if not problems_with(context, detail, stage, now):
                    return step("move", to_stage=stage)
        return None

    if not claim.handler_id:
        return step("assign", Role.MANAGER, suggested_handler_id=least_busy(context.store, claim.team_id))

    match claim.stage:
        case Stage.SUBMITTED:
            needs = [name for name in ("policy_number", "loss_date") if getattr(claim, name) is None]
            return step("details", needs=needs) if needs else move()
        case Stage.ACKNOWLEDGED if not claim.acknowledged_at:
            return step("acknowledgement", **_progress(context, claim, "acknowledgement"))
        case Stage.COVERAGE:
            return move() or step("coverage", suggestion=latest_suggestion(detail))
        case Stage.DOCUMENTS if not documents_complete(claim, detail.documents):
            return step("documents", ready=False, waiting_for="Every required document must be received and verified.")
        case Stage.INVESTIGATION:
            return move() or step("liability", suggestion=latest_suggestion(detail))
        case Stage.DAMAGE:
            found = move()
            if found:
                return found.evolve(kind="damage")
            return step("damage", ready=False, waiting_for="An estimate or appraisal must be received.")
        case Stage.EVALUATION:
            return move() or step("amount", suggestion=latest_suggestion(detail))
        case Stage.DECISION | Stage.FINAL if letter_due(claim):
            if needs := letter_needs(claim):
                return step("letter_facts", needs=needs)
            return step("letter", **_progress(context, claim, "letter"))
        case Stage.DECISION if not claim.decision:
            return step("decision")
        case Stage.APPEAL_FILING:
            if found := move():
                return found
            last_day = appeal_filing_due(claim, context.config)
            until = f"until {last_day:%B} {last_day.day}, {last_day.year}" if last_day else "once they have the letter"
            return step("appeal_wait", ready=False, waiting_for=f"The claimant can appeal {until}.")
        case Stage.APPEAL_RESOLUTION if not claim.appeal_outcome:
            if found := open_recommendation(detail):
                return step("appeal_decision", Role.MANAGER, recommendation=found)
            return step("appeal", manager_note=_last_refusal(detail))
        case Stage.FINAL:
            return step("close")
    return move()


def problems_with(context: StepContext, detail: ClaimDetail, stage: Stage, now: datetime) -> tuple[str, ...]:
    certain = MoveProposal(to_stage=stage, evidence="", confidence=1)
    return review_move(detail.claim, certain, detail.documents, now, context.config).problems


def least_busy(store: ClaimStore, team_id: str) -> str | None:
    """The handler with the fewest open claims."""
    claims: list[ClaimSummary] = store.list_claims(team_id)

    def load(handler: User) -> tuple[int, str]:
        return sum(s.claim.handler_id == handler.user_id and not s.claim.closed_at for s in claims), handler.name

    handlers = store.list_handlers(team_id)
    return min(handlers, key=load).user_id if handlers else None


def open_recommendation(detail: ClaimDetail) -> Recommendation | None:
    """The handler's latest recommendation on an appeal, unless the manager has answered it."""
    answered = {e.data.get("recommendation_key") for e in detail.timeline}
    event = next((e for e in reversed(detail.timeline) if "appeal" in e.data), None)
    if event is None or event.key in answered:
        return None
    return Recommendation(**event.data["appeal"], key=event.key, recommended_by=event.actor, recommended_at=event.occurred_at)


def _last_refusal(detail: ClaimDetail) -> str | None:
    event = next((e for e in reversed(detail.timeline) if "recommendation_key" in e.data), None)
    return event.data.get("note") if event else None


def _progress(context: StepContext, claim: Claim, name: Literal["acknowledgement", "letter"]) -> dict[str, Any]:
    """How far the email this step needs has got."""
    contact = claimant(claim)
    found = {
        d.status for d in context.store.list_drafts(claim.claim_id)
        if (d.is_letter if name == "letter" else contact and d.to_address == contact.email)
    }
    if found & PENDING_DRAFTS:
        return {"ready": False, "waiting_for": f"The {name} is written and waiting for approval."}
    if DraftStatus.APPROVED in found:
        return {"waiting_for": f"The {name} is approved, but sending it didn't finish."}
    return {}
