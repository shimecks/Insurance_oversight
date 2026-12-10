from datetime import UTC, date, datetime, timedelta

import pytest
from rules_helpers import at
from pydantic import ValidationError

from claims.models import Stage
from claims.rules import (
    RulesConfig,
    SimulatedClock,
    SystemClock,
    add_business_days,
    business_days_between,
    is_business_day,
    local_date,
)


@pytest.mark.parametrize(
    ("start", "days", "end"),
    [
        ("2026-03-02 09:00", 3, "2026-03-05 09:00"),  # Monday to Thursday
        ("2026-03-06 14:00", 1, "2026-03-09 14:00"),  # over a weekend and a clock change
        ("2026-03-07 10:00", 1, "2026-03-10 00:00"),  # Saturday: time starts on Monday
        ("2026-11-25 09:00", 1, "2026-11-27 09:00"),  # over Thanksgiving
        ("2026-12-24 09:00", 2, "2026-12-29 09:00"),  # over Christmas on a Friday, then the weekend
        ("2026-03-02 09:00", 2.25, "2026-03-04 15:00"),  # part of a day
    ],
)
def test_business_days_skip_weekends_and_holidays(config, start, days, end):
    assert add_business_days(at(start), days, config) == at(end)
    assert business_days_between(at(start), at(end), config) == pytest.approx(days)


def test_no_business_time_passes_on_a_weekend(config):
    assert business_days_between(at("2026-03-07 00:00"), at("2026-03-09 00:00"), config) == 0


def test_holidays_come_from_config(config):
    assert is_business_day(date(2026, 3, 3), config)
    extra = config.evolve(holidays=config.holidays | {date(2026, 3, 3)})
    assert not is_business_day(date(2026, 3, 3), extra)
    assert add_business_days(at("2026-03-02 09:00"), 1, extra) == at("2026-03-04 09:00")


def test_every_holiday_is_on_a_weekday(config):
    assert all(day.weekday() < 5 for day in config.holidays)


def test_days_follow_the_configured_time_zone(config):
    assert local_date(datetime(2026, 3, 3, 2, tzinfo=UTC), config) == date(2026, 3, 2)


def test_limits_match_the_plan(config):
    assert config.stage_limits_business_days == {
        Stage.SUBMITTED: 3,
        Stage.ACKNOWLEDGED: 3,
        Stage.COVERAGE: 3,
        Stage.DOCUMENTS: 5,
        Stage.INVESTIGATION: 7,
        Stage.DAMAGE: 10,
        Stage.EVALUATION: 10,
        Stage.DECISION: 14,
        Stage.APPEAL_RESOLUTION: 14,
        Stage.FINAL: 14,
    }


def test_config_survives_json(config):
    assert RulesConfig.model_validate_json(config.model_dump_json()) == config


@pytest.mark.parametrize(
    "change",
    [
        {"stage_limits_business_days": {"submitted": 3}},
        {"automatic_templates": {"denial": ["denial"]}},
        {"timezone": "America/Nowhere"},
        {"due_soon_fraction": 1.5},
        {"manager_alert_business_days": 0},
    ],
)
def test_bad_config_is_rejected(config, change):
    with pytest.raises(ValidationError):
        config.evolve(**change)


def test_simulated_clock_moves_only_forward_and_only_when_told():
    clock = SimulatedClock(at("2026-12-09 09:00"))
    assert clock.now() == at("2026-12-09 09:00")
    clock.advance(timedelta(days=2))
    assert clock.now() == at("2026-12-11 09:00")
    with pytest.raises(ValueError, match="backwards"):
        clock.advance(timedelta(days=-1))
    with pytest.raises(ValueError, match="time zone"):
        SimulatedClock(datetime(2026, 12, 9))


def test_system_clock_has_a_time_zone():
    assert SystemClock().now().tzinfo is not None
