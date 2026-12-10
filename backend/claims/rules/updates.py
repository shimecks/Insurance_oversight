"""The only events that restart a claim's stale clock, apart from a stage move (see `stages.py`).

Everything else leaves the clock alone, so a neglected claim can't look healthy. That includes
automatic receipts, document reminders, and emails that arrive while we are waiting on the handler.
"""

from datetime import datetime

from claims.models import Claim, WaitingOn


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
