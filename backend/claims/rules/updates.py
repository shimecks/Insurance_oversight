"""Events that change a claim's stale clock or who we are waiting on, apart from a stage move (see `stages.py`).

Only `handler_acted`, `follow_up_sent` and `response_received` restart the clock. Everything else leaves
it alone, so a neglected claim can't look healthy. That includes automatic receipts, document reminders,
and emails that arrive while we are waiting on the handler.
"""

from collections.abc import Iterable
from datetime import datetime

from claims.knowledge.checklist import check_documents
from claims.models import Claim, Document, Stage, WaitingOn
from claims.rules.calendar import add_business_days
from claims.rules.config import RulesConfig


def restart_clock(claim: Claim, at: datetime) -> datetime:
    """The new clock start. An event that is processed late never moves the clock back."""
    return max(claim.clock_started_at, at)


def handler_acted(claim: Claim, at: datetime, waiting_on: WaitingOn | None = None) -> Claim:
    """The handler's approved email was sent, or they logged a substantive note.

    Pass `waiting_on` if someone else acts next. Unanswered follow-ups still count while we
    wait on the same party, so the agent doesn't start emailing a silent claimant again.
    """
    waiting_on = waiting_on or claim.waiting_on
    count = claim.unanswered_follow_ups if waiting_on is claim.waiting_on else 0
    return claim.evolve(
        clock_started_at=restart_clock(claim, at), waiting_on=waiting_on, unanswered_follow_ups=count
    )


def follow_up_sent(claim: Claim, at: datetime) -> Claim:
    """The agent sent an automatic follow-up after no response."""
    if claim.waiting_on is WaitingOn.HANDLER:
        return claim
    return claim.evolve(
        clock_started_at=restart_clock(claim, at), unanswered_follow_ups=claim.unanswered_follow_ups + 1
    )


def response_received(claim: Claim, sender: WaitingOn, at: datetime, *, is_automated: bool) -> Claim:
    """An email or document arrived. It counts only if it's a real response from the party we are waiting on."""
    if is_automated or claim.waiting_on is WaitingOn.HANDLER or sender is not claim.waiting_on:
        return claim
    return claim.evolve(
        clock_started_at=restart_clock(claim, at), waiting_on=WaitingOn.HANDLER, unanswered_follow_ups=0
    )


def document_reminder_sent(claim: Claim, documents: Iterable[Document], at: datetime, config: RulesConfig) -> Claim:
    """The agent automatically told the claimant what we still need, so the claimant acts next.

    The clock does not restart. The claim stays with the handler when the handler still has work to do:
    outside document collection, when nothing is left for the claimant to send, or when the handler
    is already overdue. Otherwise asking a question would clear the alert on a neglected claim.
    """
    if claim.waiting_on is not WaitingOn.HANDLER or claim.stage is not Stage.DOCUMENTS:
        return claim
    if at >= add_business_days(claim.clock_started_at, config.stage_limits_business_days[claim.stage], config):
        return claim
    status = check_documents(
        claim.circumstances, [{"type": d.type, "verification": d.verification} for d in documents]
    )
    if not (status["missing"] or status["rejected"]):
        return claim
    return claim.evolve(waiting_on=WaitingOn.CLAIMANT)
