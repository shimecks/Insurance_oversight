from datetime import date, timedelta

import pytest
from rules_helpers import at

from claims.models import ActionKind, ClaimStatus, DeadlineKind, Stage, WaitingOn
from claims.rules import (
    add_business_days,
    assess,
    document_reminder_sent,
    follow_up_sent,
    handler_acted,
    load_config,
    response_received,
)

START = at("2026-03-02 09:00")
MOMENT = timedelta(seconds=1)
LIMITS = load_config().stage_limits_business_days
APPEAL = {"decision": "denied", "decision_letter_sent_at": at("2026-01-05 12:00")}  # last day to appeal: March 6


def kinds(assessment):
    return [a.kind for a in assessment.actions]


# Stage limits


@pytest.mark.parametrize(("stage", "limit"), LIMITS.items())
def test_every_stage_limit(config, make_claim, stage, limit):
    claim = make_claim(stage=stage)
    due_soon = add_business_days(START, limit * 0.75, config)
    stale = add_business_days(START, limit, config)

    def status(now):
        return assess(claim, now, config).status

    assert status(due_soon - MOMENT) is ClaimStatus.ON_TRACK
    assert status(due_soon) is ClaimStatus.DUE_SOON
    assert status(stale - MOMENT) is ClaimStatus.DUE_SOON
    assert status(stale) is ClaimStatus.STALE


def test_due_soon_changes_only_the_color(config, make_claim):
    result = assess(make_claim(), at("2026-03-04 16:00"), config)
    assert result.status is ClaimStatus.DUE_SOON
    assert result.actions == ()


def test_an_assessment_explains_itself(config, make_claim):
    result = assess(make_claim(), at("2026-03-05 21:00"), config)
    assert result.reasons == ("Waiting on the handler for 3.5 business days (limit 3)",)
    assert result.limit_business_days == 3
    assert result.business_days_used == pytest.approx(3.5)
    assert result.stale_at == at("2026-03-05 09:00")
    assert result.escalates_at == at("2026-03-09 09:00")


def test_the_simulator_can_change_a_limit(config, make_claim):
    shorter = config.evolve(stage_limits_business_days=config.stage_limits_business_days | {Stage.SUBMITTED: 1})
    now = at("2026-03-03 10:00")
    assert assess(make_claim(), now, config).status is ClaimStatus.ON_TRACK
    assert assess(make_claim(), now, shorter).status is ClaimStatus.STALE


# Who gets told


def test_manager_is_alerted_two_business_days_after_the_handlers_task_is_due(config, make_claim):
    claim = make_claim()  # stale Thursday March 5, so the manager hears on Monday, not Saturday
    stale = assess(claim, at("2026-03-09 08:59"), config)
    assert stale.status is ClaimStatus.STALE
    assert kinds(stale) == [ActionKind.ALERT_HANDLER]
    escalated = assess(claim, at("2026-03-09 09:00"), config)
    assert escalated.status is ClaimStatus.ESCALATED
    assert kinds(escalated) == [ActionKind.ALERT_HANDLER, ActionKind.ALERT_MANAGER]


def test_the_manager_alert_waits_for_holidays(config, make_claim):
    claim = make_claim(start=at("2026-12-21 09:00"))  # stale on the 24th, and the 25th is a holiday
    assert assess(claim, at("2026-12-29 08:59"), config).status is ClaimStatus.STALE
    assert assess(claim, at("2026-12-29 09:00"), config).status is ClaimStatus.ESCALATED


@pytest.mark.parametrize("party", [WaitingOn.CLAIMANT, WaitingOn.THIRD_PARTY])
def test_the_agent_follows_up_with_other_parties(config, make_claim, party):
    claim = make_claim(stage="documents", waiting_on=party)
    result = assess(claim, at("2026-04-01 09:00"), config)
    assert result.status is ClaimStatus.STALE
    assert kinds(result) == [ActionKind.SEND_FOLLOW_UP]
    assert result.escalates_at is None


@pytest.mark.parametrize("stage", ["decision", "final"])
def test_the_handler_owns_follow_ups_that_need_approval(config, make_claim, stage):
    result = assess(make_claim(stage=stage, waiting_on="claimant"), at("2026-04-01 09:00"), config)
    assert kinds(result) == [ActionKind.ALERT_HANDLER, ActionKind.ALERT_MANAGER]


def test_the_handler_owns_follow_ups_when_automatic_sending_is_off(config, make_claim):
    claim = make_claim(stage="documents", waiting_on="claimant")
    result = assess(claim, at("2026-03-09 09:00"), config, auto_send_enabled=False)
    assert kinds(result) == [ActionKind.ALERT_HANDLER]


def test_a_silent_claimant_reaches_a_person_after_three_follow_ups(config, make_claim):
    claim = make_claim(stage="documents", waiting_on="claimant")
    for _ in range(3):
        result = assess(claim, assess(claim, START, config).stale_at, config)
        assert kinds(result) == [ActionKind.SEND_FOLLOW_UP]
        claim = follow_up_sent(claim, result.checked_at)

    waiting = assess(claim, claim.clock_started_at + timedelta(days=1), config)
    assert waiting.actions == ()
    task = assess(claim, waiting.stale_at, config)
    assert kinds(task) == [ActionKind.ALERT_HANDLER]
    assert "3 follow-ups went unanswered" in task.reasons[0]
    assert assess(claim, waiting.escalates_at, config).status is ClaimStatus.ESCALATED


def test_a_closed_claim_is_never_flagged(config, make_claim):
    claim = make_claim(stage="final", closed_at=START, proof_of_loss_completed_at=START)
    result = assess(claim, at("2026-12-01 09:00"), config)
    assert result.status is ClaimStatus.ON_TRACK
    assert result.actions == () and result.deadlines == ()


# Alert keys


def test_alert_keys_repeat_until_the_clock_restarts(config, make_claim):
    claim = make_claim()
    first = assess(claim, at("2026-03-05 10:00"), config).actions[0].key
    assert assess(claim, at("2026-03-06 10:00"), config).actions[0].key == first
    restarted = handler_acted(claim, at("2026-03-06 11:00"))
    assert assess(restarted, at("2026-03-20 10:00"), config).actions[0].key != first


def test_handler_and_manager_alerts_have_different_keys(config, make_claim):
    actions = assess(make_claim(), at("2026-03-20 09:00"), config).actions
    assert len({a.key for a in actions}) == len(actions) == 2


# What restarts the clock

LATER = at("2026-03-04 09:00")


def test_handler_action_restarts_the_clock(make_claim):
    claim = handler_acted(make_claim(), LATER, WaitingOn.CLAIMANT)
    assert claim.clock_started_at == LATER
    assert claim.waiting_on is WaitingOn.CLAIMANT


def test_a_response_restarts_the_clock_and_passes_the_claim_to_the_handler(make_claim):
    claim = make_claim(waiting_on="claimant", unanswered_follow_ups=2)
    claim = response_received(claim, WaitingOn.CLAIMANT, LATER, is_automated=False)
    assert claim.clock_started_at == LATER
    assert claim.waiting_on is WaitingOn.HANDLER
    assert claim.unanswered_follow_ups == 0


def test_an_any_update_email_does_not_make_a_neglected_claim_look_healthy(make_claim):
    claim = make_claim(waiting_on="handler")
    assert response_received(claim, WaitingOn.CLAIMANT, LATER, is_automated=False) == claim


def test_an_out_of_office_reply_is_not_a_response(make_claim):
    claim = make_claim(waiting_on="claimant")
    assert response_received(claim, WaitingOn.CLAIMANT, LATER, is_automated=True) == claim


def test_a_response_from_someone_else_does_not_count(make_claim):
    claim = make_claim(waiting_on="third_party")
    assert response_received(claim, WaitingOn.CLAIMANT, LATER, is_automated=False) == claim


def test_a_follow_up_does_nothing_while_waiting_on_the_handler(make_claim):
    claim = make_claim(waiting_on="handler")
    assert follow_up_sent(claim, LATER) == claim


def test_a_handler_note_does_not_restart_automatic_follow_ups(make_claim):
    claim = make_claim(waiting_on="claimant", unanswered_follow_ups=3)
    assert handler_acted(claim, LATER).unanswered_follow_ups == 3
    assert handler_acted(claim, LATER, WaitingOn.THIRD_PARTY).unanswered_follow_ups == 0


def test_an_event_processed_late_never_moves_the_clock_back(make_claim):
    claim = make_claim(waiting_on="claimant")
    earlier = at("2026-02-27 09:00")
    assert response_received(claim, WaitingOn.CLAIMANT, earlier, is_automated=False).clock_started_at == START


def test_telling_the_claimant_what_we_need_passes_the_claim_to_them(config, make_claim, make_document):
    claim = make_claim(stage="documents")
    updated = document_reminder_sent(claim, [make_document("claim_form")], LATER, config)
    assert updated.waiting_on is WaitingOn.CLAIMANT
    assert updated.clock_started_at == START  # not restarted


def test_the_claim_stays_with_the_handler_when_nothing_is_left_to_send(config, make_claim, make_document):
    claim = make_claim(stage="documents")
    documents = [make_document("claim_form", "pending"), make_document("drivers_license")]
    assert document_reminder_sent(claim, documents, LATER, config) == claim


def test_a_document_reminder_does_not_hide_other_work(config, make_claim):
    claim = make_claim(stage="coverage")
    assert document_reminder_sent(claim, [], LATER, config) == claim


def test_a_document_reminder_does_not_clear_an_overdue_handler(config, make_claim):
    claim = make_claim(stage="documents")
    stale_at = assess(claim, START, config).stale_at
    assert document_reminder_sent(claim, [], stale_at - MOMENT, config).waiting_on is WaitingOn.CLAIMANT
    assert document_reminder_sent(claim, [], stale_at, config) == claim


# Stage 9a: filing window


def test_the_filing_window_has_no_stale_clock(config, make_claim):
    claim = make_claim(stage="appeal_filing", waiting_on="claimant", start=at("2026-01-05 12:00"), **APPEAL)
    result = assess(claim, at("2026-03-06 23:59"), config)  # day 60
    assert result.status is ClaimStatus.ON_TRACK
    assert result.stale_at is None and result.actions == ()
    assert [(d.kind, d.due_on, d.days_left) for d in result.deadlines] == [
        (DeadlineKind.APPEAL_FILING, date(2026, 3, 6), 0)
    ]


def test_the_handler_is_told_when_the_filing_window_closes(config, make_claim):
    claim = make_claim(stage="appeal_filing", **APPEAL)
    result = assess(claim, at("2026-03-07 00:00"), config)  # day 61
    assert result.status is ClaimStatus.STALE
    assert kinds(result) == [ActionKind.ALERT_HANDLER]
    assert ActionKind.ALERT_MANAGER not in kinds(assess(claim, at("2026-06-01 09:00"), config))


def test_a_late_appeal_needs_a_reply(config, make_claim):
    claim = make_claim(stage="appeal_filing", appeal_filed_at=at("2026-03-07 09:00"), **APPEAL)
    result = assess(claim, at("2026-03-07 10:00"), config)
    assert kinds(result) == [ActionKind.ALERT_HANDLER]
    assert "reply to the late appeal" in result.reasons[0]


def test_the_filing_window_starts_when_the_letter_is_sent(config, make_claim):
    claim = make_claim(stage="appeal_filing", decision="denied")
    assert assess(claim, at("2026-12-01 09:00"), config).deadlines == ()


# Stage 9b: resolution


@pytest.fixture
def appeal(make_claim):
    """Filed March 2, so it must be resolved by May 1. The clock restarts often enough to stay quiet."""

    def make(clock="2026-03-02 09:00", **changes):
        return make_claim(stage="appeal_resolution", appeal_filed_at=START, start=at(clock), **APPEAL, **changes)

    return make


@pytest.mark.parametrize(
    ("now", "warning"),
    [
        ("2026-04-16 09:00", None),  # 15 days left
        ("2026-04-17 00:00", "warning-14"),
        ("2026-04-25 23:59", "warning-14"),  # 6 days left
        ("2026-04-26 00:00", "warning-5"),
        ("2026-05-01 23:59", "warning-5"),  # last day
    ],
)
def test_the_handler_is_warned_14_and_5_days_before(config, appeal, now, warning):
    result = assess(appeal(clock="2026-04-15 09:00"), at(now), config)
    assert kinds(result) == ([ActionKind.ALERT_HANDLER] if warning else [])
    assert all(a.key.endswith(warning) for a in result.actions)


def test_the_manager_is_alerted_only_when_the_resolution_deadline_is_missed(config, appeal):
    claim = appeal()  # the follow-up clock ran out weeks ago
    last_day = assess(claim, at("2026-05-01 23:59"), config)
    assert last_day.status is ClaimStatus.STALE
    assert last_day.escalates_at is None
    assert ActionKind.ALERT_MANAGER not in kinds(last_day)
    missed = assess(claim, at("2026-05-02 00:00"), config)
    assert missed.status is ClaimStatus.ESCALATED
    assert kinds(missed).count(ActionKind.ALERT_MANAGER) == 1


def test_restarting_the_clock_never_moves_an_appeal_deadline(config, appeal):
    claim, now = appeal(), at("2026-04-20 09:00")
    restarted = handler_acted(claim, at("2026-04-19 09:00"))
    assert assess(restarted, now, config).deadlines == assess(claim, now, config).deadlines
    warning = assess(restarted, now, config).actions[0].key
    assert warning in [a.key for a in assess(claim, now, config).actions]


# Decision notice: 21 days from proof of loss, then every 45


def test_the_handler_is_warned_before_the_decision_notice_is_due(config, make_claim):
    claim = make_claim(stage="evaluation", proof_of_loss_completed_at=START)  # due March 23
    claim = claim.evolve(clock_started_at=at("2026-03-17 09:00"))
    assert assess(claim, at("2026-03-17 12:00"), config).actions == ()
    warned = assess(claim, at("2026-03-18 09:00"), config)
    assert kinds(warned) == [ActionKind.ALERT_HANDLER]
    assert warned.deadlines[0].due_on == date(2026, 3, 23)


def test_a_missed_decision_notice_reaches_the_manager(config, make_claim):
    claim = make_claim(stage="evaluation", proof_of_loss_completed_at=START, start=at("2026-03-23 09:00"))
    assert ActionKind.ALERT_MANAGER not in kinds(assess(claim, at("2026-03-23 23:59"), config))
    missed = assess(claim, at("2026-03-24 00:00"), config)
    assert missed.status is ClaimStatus.ESCALATED
    assert kinds(missed) == [ActionKind.ALERT_HANDLER, ActionKind.ALERT_MANAGER]


def test_a_delay_notice_gives_45_more_days(config, make_claim):
    claim = make_claim(proof_of_loss_completed_at=START, delay_notice_sent_at=at("2026-03-20 09:00"))
    assert assess(claim, START, config).deadlines[0].due_on == date(2026, 5, 4)


def test_an_unsent_denial_letter_is_noticed_without_alerting_the_manager(config, make_claim):
    claim = make_claim(stage="appeal_filing", decision="denied", proof_of_loss_completed_at=START)
    result = assess(claim, at("2026-04-01 09:00"), config)
    assert result.status is ClaimStatus.STALE
    assert kinds(result) == [ActionKind.ALERT_HANDLER]


def test_a_sent_letter_ends_the_decision_notice_deadline(config, make_claim):
    claim = make_claim(stage="final", proof_of_loss_completed_at=START, final_letter_sent_at=START)
    assert assess(claim, START, config).deadlines == ()
