"""The stale engine: what state is this claim in, and what does it need now?

Plain code with no LLM and no side effects, so every flag can be explained and tested.
"""

from datetime import UTC, datetime

from claims.models import (
    ActionKind,
    Assessment,
    Claim,
    ClaimAction,
    ClaimStatus,
    Deadline,
    DeadlineKind,
    Stage,
    WaitingOn,
)
from claims.rules.calendar import add_business_days, business_days_between
from claims.rules.config import RulesConfig
from claims.rules.deadlines import APPEAL_STAGES, find_deadlines

# Every email in these stages needs approval, and the handler confirms every move into them.
APPROVAL_STAGES = APPEAL_STAGES | {Stage.DECISION, Stage.FINAL}

_SEVERITY = list(ClaimStatus)
_WAITING_LABEL = {
    WaitingOn.HANDLER: "the handler",
    WaitingOn.CLAIMANT: "the claimant",
    WaitingOn.THIRD_PARTY: "a third party",
}
_DEADLINE_LABEL = {
    DeadlineKind.APPEAL_FILING: "Appeal filing window",
    DeadlineKind.APPEAL_RESOLUTION: "Appeal resolution deadline",
    DeadlineKind.DECISION_NOTICE: "Deadline to decide or explain the delay",
}


def assess(claim: Claim, now: datetime, config: RulesConfig, *, auto_send_enabled: bool = True) -> Assessment:
    """Check one claim. Pass the team's `auto_send_enabled`, because when it is off the handler owns follow-ups."""
    if claim.closed_at:
        return Assessment(claim_id=claim.claim_id, checked_at=now, status=ClaimStatus.ON_TRACK, reasons=("Closed",))

    found = _Findings(claim)
    clock = {}
    if claim.stage is not Stage.APPEAL_FILING:
        clock = _check_clock(claim, now, config, auto_send_enabled, found)
    deadlines = find_deadlines(claim, now, config)
    for deadline in deadlines:
        _check_deadline(claim, deadline, config, found)

    return Assessment(
        claim_id=claim.claim_id,
        checked_at=now,
        status=found.status,
        reasons=tuple(found.reasons) or ("On track",),
        deadlines=deadlines,
        actions=tuple(found.actions),
        **clock,
    )


class _Findings:
    def __init__(self, claim: Claim):
        self.claim = claim
        self.status = ClaimStatus.ON_TRACK
        self.reasons: list[str] = []
        self.actions: list[ClaimAction] = []

    def add(self, status: ClaimStatus, reason: str) -> None:
        self.status = max(self.status, status, key=_SEVERITY.index)
        self.reasons.append(reason)

    def act(self, kind: ActionKind, cause: str, reason: str) -> None:
        key = f"{self.claim.claim_id}:{kind}:{cause}"
        self.actions.append(ClaimAction(key=key, claim_id=self.claim.claim_id, kind=kind, reason=reason))


def _check_clock(claim: Claim, now: datetime, config: RulesConfig, auto_send_enabled: bool, found: _Findings) -> dict:
    limit = config.stage_limits_business_days[claim.stage]
    start = claim.clock_started_at
    used = business_days_between(start, now, config)
    due_soon_at = add_business_days(start, limit * config.due_soon_fraction, config)
    stale_at = add_business_days(start, limit, config)

    follow_ups_used_up = claim.unanswered_follow_ups >= config.max_automatic_follow_ups
    agent_follows_up = (
        claim.waiting_on is not WaitingOn.HANDLER
        and claim.stage not in APPROVAL_STAGES
        and auto_send_enabled
        and not follow_ups_used_up
    )
    # The handler's task is due when the limit passes. The manager hears about it 2 business days later.
    escalates_at = None
    if not agent_follows_up and claim.stage not in APPEAL_STAGES:
        escalates_at = add_business_days(stale_at, config.manager_alert_business_days, config)

    waiting = f"Waiting on {_WAITING_LABEL[claim.waiting_on]} for {used:.1f} business days (limit {limit})"
    cause = f"stale:{start.astimezone(UTC).isoformat()}"
    if now >= stale_at:
        if agent_follows_up:
            found.add(ClaimStatus.STALE, waiting)
            found.act(ActionKind.SEND_FOLLOW_UP, cause, waiting)
        else:
            if claim.waiting_on is not WaitingOn.HANDLER and follow_ups_used_up:
                waiting += f". {claim.unanswered_follow_ups} follow-ups went unanswered, so try a call"
            found.add(ClaimStatus.STALE, waiting)
            found.act(ActionKind.ALERT_HANDLER, cause, waiting)
            if escalates_at and now >= escalates_at:
                late = f"The handler's task is {config.manager_alert_business_days} or more business days overdue"
                found.add(ClaimStatus.ESCALATED, late)
                found.act(ActionKind.ALERT_MANAGER, cause, f"{late}. {waiting}")
    elif now >= due_soon_at:
        found.add(ClaimStatus.DUE_SOON, waiting)

    return {
        "limit_business_days": limit,
        "business_days_used": used,
        "due_soon_at": due_soon_at,
        "stale_at": stale_at,
        "escalates_at": escalates_at,
    }


def _check_deadline(claim: Claim, deadline: Deadline, config: RulesConfig, found: _Findings) -> None:
    label = _DEADLINE_LABEL[deadline.kind]
    cause = f"{deadline.kind}:{deadline.due_on}"

    if deadline.kind is DeadlineKind.APPEAL_FILING:
        # We never chase an appeal. Once the window closes, the handler confirms the move to stage 10.
        if deadline.days_left < 0:
            reason = f"{label} closed on {deadline.due_on} with no appeal on time. Confirm the move to stage 10"
            if claim.appeal_filed_at:
                reason += " and reply to the late appeal"
            found.add(ClaimStatus.STALE, reason)
            found.act(ActionKind.ALERT_HANDLER, f"{cause}:closed", reason)
        return

    if deadline.days_left < 0:
        reason = f"{label} was missed on {deadline.due_on}"
        # In stage 9 the manager hears only about a missed resolution deadline.
        tell_manager = deadline.kind is DeadlineKind.APPEAL_RESOLUTION or claim.stage not in APPEAL_STAGES
        found.add(ClaimStatus.ESCALATED if tell_manager else ClaimStatus.STALE, reason)
        found.act(ActionKind.ALERT_HANDLER, f"{cause}:missed", reason)
        if tell_manager:
            found.act(ActionKind.ALERT_MANAGER, f"{cause}:missed", reason)
        return

    warnings = (
        config.appeal_warning_days
        if deadline.kind is DeadlineKind.APPEAL_RESOLUTION
        else config.decision_notice_warning_days
    )
    if reached := [days for days in warnings if deadline.days_left <= days]:
        # Only the closest warning, so a clock that jumps ahead doesn't send both.
        reason = f"{label} is {deadline.due_on}, {deadline.days_left} days away"
        found.add(ClaimStatus.DUE_SOON, reason)
        found.act(ActionKind.ALERT_HANDLER, f"{cause}:warning-{min(reached)}", reason)
