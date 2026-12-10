"""Which stage moves are allowed, what each one needs, and who has to confirm it."""

from collections.abc import Iterable
from datetime import datetime

from claims.knowledge.checklist import check_documents
from claims.models import (
    Claim,
    Decision,
    Document,
    MoveProposal,
    MoveReview,
    MoveRoute,
    Stage,
    Verification,
    WaitingOn,
)
from claims.rules.calendar import local_date
from claims.rules.config import RulesConfig
from claims.rules.deadlines import appeal_filing_due, appealed_on_time
from claims.rules.stale import APPROVAL_STAGES
from claims.rules.updates import restart_clock

ALLOWED_MOVES: dict[Stage, frozenset[Stage]] = {
    Stage.SUBMITTED: frozenset({Stage.ACKNOWLEDGED}),
    Stage.ACKNOWLEDGED: frozenset({Stage.COVERAGE}),
    Stage.COVERAGE: frozenset({Stage.DOCUMENTS, Stage.DECISION}),  # to 8 only when there is no coverage
    Stage.DOCUMENTS: frozenset({Stage.INVESTIGATION}),
    Stage.INVESTIGATION: frozenset({Stage.DAMAGE, Stage.DOCUMENTS}),
    Stage.DAMAGE: frozenset({Stage.EVALUATION, Stage.DOCUMENTS}),
    Stage.EVALUATION: frozenset({Stage.DECISION, Stage.DOCUMENTS}),
    Stage.DECISION: frozenset({Stage.APPEAL_FILING, Stage.FINAL}),
    Stage.APPEAL_FILING: frozenset({Stage.APPEAL_RESOLUTION, Stage.FINAL}),
    Stage.APPEAL_RESOLUTION: frozenset({Stage.FINAL}),
    Stage.FINAL: frozenset(),
}
DAMAGE_DOCUMENTS = frozenset({"repair_estimate", "appraisal"})


class MoveNotAllowed(ValueError):
    pass


def review_move(
    claim: Claim, proposal: MoveProposal, documents: Iterable[Document], now: datetime, config: RulesConfig
) -> MoveReview:
    """Decide whether a proposed move is automatic, needs the handler, or goes to human review."""
    problems = tuple(_find_problems(claim, proposal.to_stage, list(documents), now, config))
    low_confidence = proposal.confidence < config.minimum_move_confidence
    if problems:
        route = MoveRoute.HUMAN_REVIEW
    elif proposal.to_stage in APPROVAL_STAGES:
        route = MoveRoute.HANDLER_CONFIRMS
    else:
        route = MoveRoute.HUMAN_REVIEW if low_confidence else MoveRoute.AUTOMATIC
    return MoveReview(route=route, problems=problems, low_confidence=low_confidence)


def move_claim(
    claim: Claim,
    proposal: MoveProposal,
    documents: Iterable[Document],
    at: datetime,
    config: RulesConfig,
    *,
    confirmed_by: str | None = None,
    waiting_on: WaitingOn = WaitingOn.HANDLER,
) -> Claim:
    """Apply a move and restart the clock. This is the only way to change a claim's stage.

    The move is checked again here. A person can confirm a low-confidence move, but nobody can skip a problem.
    """
    review = review_move(claim, proposal, documents, at, config)
    if review.problems:
        raise MoveNotAllowed("; ".join(review.problems))
    if review.route is not MoveRoute.AUTOMATIC and not confirmed_by:
        raise MoveNotAllowed(f"A person must confirm the move to {proposal.to_stage.label}")
    return claim.evolve(
        stage=proposal.to_stage,
        stage_entered_at=at,
        clock_started_at=restart_clock(claim, at),
        waiting_on=waiting_on,
        unanswered_follow_ups=0,
    )


def close_claim(claim: Claim, at: datetime) -> Claim:
    if claim.closed_at:
        raise MoveNotAllowed("The claim is already closed")
    if claim.stage is not Stage.FINAL or not claim.final_letter_sent_at:
        raise MoveNotAllowed("A claim closes from stage 10, after the final letter is sent")
    return claim.evolve(closed_at=at)


def _has_no_coverage(claim: Claim) -> bool:
    """Coverage was checked and failed. None means it has not been checked yet."""
    return claim.policy_active_on_loss_date is False or claim.coverage_confirmed is False


def _find_problems(
    claim: Claim, to: Stage, documents: list[Document], now: datetime, config: RulesConfig
) -> list[str]:
    if claim.closed_at:
        return ["The claim is closed"]
    if to not in ALLOWED_MOVES[claim.stage]:
        return [f"A claim can't move from {claim.stage.label} to {to.label}"]
    if any(d.claim_id != claim.claim_id for d in documents):
        raise ValueError(f"Some documents don't belong to {claim.claim_id}")
    if to is Stage.DOCUMENTS and claim.stage is not Stage.COVERAGE:
        return []  # going back for more documents needs nothing

    match claim.stage:
        case Stage.SUBMITTED:
            needs = {"Policy number is missing": claim.policy_number, "Loss date is missing": claim.loss_date}
        case Stage.ACKNOWLEDGED:
            needs = {
                "No handler is assigned": claim.handler_id,
                "The acknowledgement has not been sent": claim.acknowledged_at,
            }
        case Stage.COVERAGE if to is Stage.DECISION:
            needs = {"Only a claim with no coverage can skip to a decision": _has_no_coverage(claim)}
        case Stage.COVERAGE:
            needs = {
                "The policy is not confirmed as active on the loss date": claim.policy_active_on_loss_date,
                "Coverage is not confirmed": claim.coverage_confirmed,
            }
        case Stage.DOCUMENTS:
            status = check_documents(
                claim.circumstances, [{"type": d.type, "verification": d.verification} for d in documents]
            )
            labels = {"missing": "missing", "rejected": "rejected", "pending": "still being checked"}
            needs = {f"Required document is {labels[s]}: {kind}": False for s in labels for kind in status[s]}
        case Stage.INVESTIGATION:
            needs = {"No liability finding is recorded": claim.liability_finding}
        case Stage.DAMAGE:
            received = any(
                d.type in DAMAGE_DOCUMENTS and d.verification is not Verification.REJECTED for d in documents
            )
            needs = {"No estimate or appraisal has been received": received}
        case Stage.EVALUATION:
            needs = {"No recommended amount is recorded": claim.recommended_amount is not None}
        case Stage.DECISION:
            needs = {
                "No decision is recorded": claim.decision,
                "The handler has not confirmed the decision": claim.decision_confirmed_by,
            }
            if claim.decision:
                next_stage = Stage.FINAL if claim.decision is Decision.APPROVED else Stage.APPEAL_FILING
                decision = claim.decision.replace("_", " ")
                needs[f"A claim that is {decision} goes to {next_stage.label}"] = to is next_stage
                needs["A claim with no coverage can only be denied"] = (
                    claim.decision is Decision.DENIED or not _has_no_coverage(claim)
                )
        case Stage.APPEAL_FILING:
            on_time = appealed_on_time(claim, config)
            if to is Stage.APPEAL_RESOLUTION:
                needs = {"No appeal was filed within the window": on_time}
            else:
                last_day = appeal_filing_due(claim, config)
                expired = last_day is not None and local_date(now, config) > last_day
                needs = {"An appeal was filed on time": not on_time, "The appeal window is still open": expired}
        case Stage.APPEAL_RESOLUTION:
            needs = {"No appeal outcome is recorded": claim.appeal_outcome}
    return [problem for problem, met in needs.items() if not met]
