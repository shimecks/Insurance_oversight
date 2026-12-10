"""Parts that are swapped between the demo and the pilot."""

from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from typing import Protocol

from claims.models import Job


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class SimulatedClock:
    """A clock that moves only when told to, and never backwards."""

    def __init__(self, start: datetime):
        if start.tzinfo is None:
            raise ValueError("The start time needs a time zone")
        self._now = start.astimezone(UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, by: timedelta) -> datetime:
        if by < timedelta():
            raise ValueError("The clock can't go backwards")
        self._now += by
        return self._now


class JobQueue(Protocol):
    """Claims waiting for an agent. The demo runs in one program, and the pilot needs a durable queue."""

    def add(self, job: Job) -> bool:
        """Queue a job. Return False if its key was ever queued before."""

    def take(self, limit: int) -> list[Job]:
        """Hand out up to `limit` jobs, urgent first, then oldest. No job is handed out twice at once."""

    def finish(self, key: str) -> None:
        """Mark a job as done."""

    def fail(self, key: str, error: str) -> None:
        """Give up on a job after its retries, so it goes to human review."""


class ClaimLock(Protocol):
    """Makes sure only one agent works on a claim at a time, even across overlapping runs."""

    def hold(self, claim_id: str) -> AbstractContextManager[bool]:
        """Try to lock a claim without waiting. Gives True if locked, or False if another agent has it.

        with lock.hold(claim_id) as locked:
            if locked: ...
        """
