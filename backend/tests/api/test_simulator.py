from datetime import UTC, datetime, timedelta

import pytest

from claims.api.simulator import NoData, Simulator
from claims.data import ClaimStore, Dataset, Simulation
from claims.models import Claim, ClaimStatus, Role, Stage, Team, TimelineKind, User, WaitingOn

START = datetime(2026, 12, 9, 15, tzinfo=UTC)  # a Wednesday
CLAIM_ID = "CLM-2026-00001"


def make_claim(number: int = 1, **changes) -> Claim:
    defaults = {
        "claim_id": f"CLM-2026-{number:05}",
        "team_id": "t1",
        "policyholder_name": "Sam Lee",
        "handler_id": "u1",
        "stage": Stage.COVERAGE,  # 3 business days: stale on Monday 14, escalated on Wednesday 16
        "stage_entered_at": START,
        "clock_started_at": START,
    }
    return Claim(**{**defaults, **changes})


@pytest.fixture
def store(tmp_path):
    store = ClaimStore(tmp_path / "claims.db")
    yield store
    store.close()


def load(store: ClaimStore, *claims: Claim) -> Simulator:
    handler = User(user_id="u1", team_id="t1", name="Priya Shah", email="p@example.com", role=Role.HANDLER)
    store.replace_all(
        Dataset(
            teams=(Team(team_id="t1", name="Auto", manager_id="m1"),),
            users=(handler,),
            claims=claims,
            simulation=Simulation(now=START),
        )
    )
    return Simulator(store, "t1")


def alerts(store: ClaimStore) -> list[tuple[str, int]]:
    """Each alert's target and the day of the month it was recorded."""
    events = store.get_claim(CLAIM_ID).timeline
    return [(e.data["action"], e.occurred_at.day) for e in events if e.kind == TimelineKind.ALERT]


def test_empty_database_is_reported(store):
    with pytest.raises(NoData):
        Simulator(store, "t1")


def test_one_long_jump_records_each_change_on_its_own_day(store):
    changes = load(store, make_claim()).advance(14)
    assert [(c.status, c.occurred_at.day) for c in changes] == [
        (ClaimStatus.DUE_SOON, 12),
        (ClaimStatus.STALE, 14),
        (ClaimStatus.ESCALATED, 16),
    ]
    assert alerts(store) == [("alert_handler", 14), ("alert_manager", 16)]


def test_single_days_give_the_same_alerts_as_one_jump(store):
    load(store, make_claim())
    for _ in range(14):
        Simulator(store, "t1").advance(1)
    assert alerts(store) == [("alert_handler", 14), ("alert_manager", 16)]


def test_time_survives_a_restart(store):
    load(store, make_claim()).advance(3)
    assert Simulator(store, "t1").now == START + timedelta(days=3)


def test_claim_waiting_on_claimant_is_stale_but_alerts_nobody(store):
    """The agent sends that follow-up, which arrives in a later step."""
    changes = load(store, make_claim(waiting_on=WaitingOn.CLAIMANT)).advance(14)
    assert changes[-1].status == ClaimStatus.STALE
    assert alerts(store) == []


def test_closed_claims_are_left_alone(store):
    assert load(store, make_claim(closed_at=START)).advance(14) == []


def test_lower_limit_flags_claims_at_once_and_is_saved(store):
    simulator = load(store, make_claim(clock_started_at=START - timedelta(days=2)))
    limits = simulator.limits
    limits.stage_limits_business_days[Stage.COVERAGE] = 1
    changes = simulator.change_limits(limits)
    assert [c.status for c in changes] == [ClaimStatus.STALE]
    assert alerts(store) == [("alert_handler", 9)]
    assert Simulator(store, "t1").limits.stage_limits_business_days[Stage.COVERAGE] == 1
