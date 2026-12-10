"""Moves the simulated clock and changes limits, recording the alerts the stale engine asks for."""

from collections.abc import Callable
from datetime import datetime, timedelta

from claims.api.schemas import Change, Limits
from claims.data import ClaimStore, Simulation
from claims.models import ActionKind, Assessment, Claim, ClaimStatus, TimelineEvent, TimelineKind
from claims.rules import assess, load_config

_SEVERITY = list(ClaimStatus)
# Automatic follow-ups are not here: the claim agents send those, through `each_day`.
_ALERTS = {ActionKind.ALERT_HANDLER, ActionKind.ALERT_MANAGER}


class NoData(Exception):
    """The database is empty."""


class Simulator:
    """One team's claims at the simulated time."""

    def __init__(self, store: ClaimStore, team_id: str):
        team, simulation = store.get_team(team_id), store.get_simulation()
        if team is None or simulation is None:
            raise NoData
        self._store = store
        self._team = team
        self._set(simulation)

    def _set(self, simulation: Simulation) -> None:
        self.config = load_config().evolve(**simulation.limits)
        self._simulation = simulation

    @property
    def now(self) -> datetime:
        return self._simulation.now

    @property
    def limits(self) -> Limits:
        return Limits(
            stage_limits_business_days=self.config.stage_limits_business_days,
            manager_alert_business_days=self.config.manager_alert_business_days,
        )

    def assess(self, claim: Claim) -> Assessment:
        return assess(claim, self.now, self.config, auto_send_enabled=self._team.auto_send_enabled)

    def advance(self, days: int, each_day: Callable[[], None] = lambda: None) -> list[Change]:
        """Move one day at a time, so each alert is recorded on the day it happened.

        `each_day` runs once the new day is saved. The agents use it to send that day's follow-ups.
        """
        changes = []
        for _ in range(days):
            changes += self._update(self._simulation.evolve(now=self.now + timedelta(days=1)))
            each_day()
        return changes

    def change_limits(self, limits: Limits) -> list[Change]:
        return self._update(self._simulation.evolve(limits=limits.model_dump(mode="json")))

    def _update(self, simulation: Simulation) -> list[Change]:
        claims = [s.claim for s in self._store.list_claims(self._team.team_id) if s.claim.closed_at is None]
        before = [self.assess(claim).status for claim in claims]
        self._set(simulation)

        changes = []
        for claim, old_status in zip(claims, before, strict=True):
            assessment = self.assess(claim)
            self._record_alerts(assessment)
            if _SEVERITY.index(assessment.status) > _SEVERITY.index(old_status):
                changes.append(
                    Change(
                        claim_id=claim.claim_id,
                        policyholder_name=claim.policyholder_name,
                        handler_id=claim.handler_id,
                        status=assessment.status,
                        occurred_at=self.now,
                        reason=". ".join(assessment.reasons),
                    )
                )
        # Saved last: if this is interrupted, the day runs again and recorded alerts are skipped.
        self._store.save_simulation(simulation)
        return changes

    def _record_alerts(self, assessment: Assessment) -> None:
        for action in assessment.actions:
            if action.kind in _ALERTS:
                self._store.append_event(
                    TimelineEvent(
                        key=action.key,
                        claim_id=action.claim_id,
                        occurred_at=self.now,
                        kind=TimelineKind.ALERT,
                        actor="system",
                        summary=action.reason,
                        data={"action": action.kind.value},
                    )
                )
