"""Makes sure only one agent or person changes a claim at a time."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock


class InProcessClaimLock:
    """Works within one program. The pilot needs a lock in the database, behind the same interface."""

    def __init__(self):
        self._held: set[str] = set()
        self._guard = Lock()

    @contextmanager
    def hold(self, claim_id: str) -> Iterator[bool]:
        with self._guard:
            locked = claim_id not in self._held
            if locked:
                self._held.add(claim_id)
        try:
            yield locked
        finally:
            if locked:
                with self._guard:
                    self._held.discard(claim_id)
