"""Calendar-day deadlines. They are separate from the stale clock, which never moves them."""

from datetime import date, datetime, timedelta

from claims.models import Claim, Deadline, DeadlineKind, Stage
from claims.rules.calendar import local_date
from claims.rules.config import RulesConfig

APPEAL_STAGES = frozenset({Stage.APPEAL_FILING, Stage.APPEAL_RESOLUTION})


def appeal_filing_due(claim: Claim, config: RulesConfig) -> date | None:
    """The last day to appeal. None until the decision letter is sent, because the window hasn't started."""
    if claim.decision_letter_sent_at is None:
        return None
    return local_date(claim.decision_letter_sent_at, config) + timedelta(days=config.appeal_filing_days)


def appealed_on_time(claim: Claim, config: RulesConfig) -> bool:
    if claim.appeal_filed_at is None:
        return False
    due = appeal_filing_due(claim, config)
    return due is None or local_date(claim.appeal_filed_at, config) <= due


def find_deadlines(claim: Claim, now: datetime, config: RulesConfig) -> tuple[Deadline, ...]:
    """Every deadline that is still open, including missed ones."""
    if claim.closed_at:
        return ()
    due: dict[DeadlineKind, date] = {}

    if claim.stage in APPEAL_STAGES:
        if appealed_on_time(claim, config):
            if claim.appeal_outcome is None:
                filed = local_date(claim.appeal_filed_at, config)
                due[DeadlineKind.APPEAL_RESOLUTION] = filed + timedelta(days=config.appeal_resolution_days)
        elif claim.stage is Stage.APPEAL_FILING and (last_day := appeal_filing_due(claim, config)):
            due[DeadlineKind.APPEAL_FILING] = last_day

    proof = claim.proof_of_loss_completed_at
    if proof and not (claim.decision_letter_sent_at or claim.final_letter_sent_at):
        notice = claim.delay_notice_sent_at
        if notice and notice >= proof:
            last_day = local_date(notice, config) + timedelta(days=config.delay_notice_repeat_days)
        else:
            last_day = local_date(proof, config) + timedelta(days=config.decision_notice_days)
        due[DeadlineKind.DECISION_NOTICE] = last_day

    today = local_date(now, config)
    return tuple(Deadline(kind=kind, due_on=day, days_left=(day - today).days) for kind, day in due.items())
