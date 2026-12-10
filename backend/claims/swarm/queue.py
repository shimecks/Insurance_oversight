"""The demo's job queue. It lives in one program, so a restart empties it and the inbox fills it again."""

from threading import Lock

from claims.models import Job


class InProcessJobQueue:
    """The pilot needs a durable queue with many workers, behind the same interface."""

    def __init__(self):
        self._guard = Lock()
        self._keys: set[str] = set()
        self._waiting: list[Job] = []
        self._taken: dict[str, Job] = {}
        self.failed: dict[str, str] = {}  # job key to error

    def add(self, job: Job) -> bool:
        with self._guard:
            if job.key in self._keys:
                return False
            self._keys.add(job.key)
            self._waiting.append(job)
            return True

    def take(self, limit: int) -> list[Job]:
        with self._guard:
            self._waiting.sort(key=lambda job: (not job.urgent, job.created_at, job.key))
            jobs, self._waiting = self._waiting[:limit], self._waiting[limit:]
            self._taken |= {job.key: job for job in jobs}
            return jobs

    def finish(self, key: str) -> None:
        with self._guard:
            del self._taken[key]

    def fail(self, key: str, error: str) -> None:
        with self._guard:
            del self._taken[key]
            self.failed[key] = error
