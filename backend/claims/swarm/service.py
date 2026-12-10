"""The running system: one place for the API to start the swarm, follow it, and reach the approval desk."""

import logging
from collections import Counter
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep
from typing import Literal

from langchain_core.vectorstores import InMemoryVectorStore
from pydantic import AwareDatetime

from claims.agent.llm import Llm, default_llm
from claims.agent.tracing import send_traces
from claims.approvals import ClaimDesk, DeskContext, SimulatedMailer, open_checkpointer
from claims.data import ClaimStore
from claims.knowledge.search import load_index
from claims.models import Job, Model
from claims.rules import SimulatedClock, SystemClock, load_config
from claims.swarm.dispatcher import DEFAULT_CONCURRENCY, Dispatcher, JobResult, Watcher
from claims.swarm.jobs import email_jobs, follow_up_jobs
from claims.swarm.locks import InProcessClaimLock
from claims.swarm.queue import InProcessJobQueue


log = logging.getLogger(__name__)


class JobProgress(Model):
    claim_id: str
    reason: str
    state: Literal["queued", "working", "done", "waiting", "busy", "failed"]
    started_after: float | None = None  # seconds from the start of the run
    seconds: float | None = None
    tokens: int = 0
    cost_usd: float = 0
    error: str | None = None


class SwarmProgress(Model):
    """The latest run. Times are real, not the simulator's."""

    running: bool = False
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None
    max_concurrency: int = DEFAULT_CONCURRENCY
    jobs: tuple[JobProgress, ...] = ()
    unmatched_emails: int = 0  # sent to human review
    error: str | None = None  # the run itself failed, such as a missing API key


class RunSummary(Model):
    """A finished run."""

    started_at: AwareDatetime
    seconds: float
    max_concurrency: int
    claims: int
    failed: int
    tokens: int
    cost_usd: float


class ClaimWork(Model):
    """What the agent is doing on one claim that was woken by itself."""

    state: Literal["idle", "working", "failed"] = "idle"
    error: str | None = None


BUSY_TIMEOUT_SECONDS = 300  # how long to wait for another agent or person to finish with a claim
BUSY_RETRY_SECONDS = 0.5


class Swarm:
    def __init__(
        self,
        store: ClaimStore,
        team_id: str,
        runs_path: Path | str,
        *,
        llm: Callable[[], Llm] = default_llm,
        policies: Callable[[], InMemoryVectorStore] = load_index,
    ):
        """The LLM and policies are opened on first use, so approvals work without any API key."""
        self._store, self._team_id = store, team_id
        self._open_llm, self._open_policies = llm, policies
        self._checkpointer = open_checkpointer(runs_path)
        self._lock = InProcessClaimLock()
        self._progress = SwarmProgress()
        self._jobs: dict[str, JobProgress] = {}  # by claim, because a run has one job for each
        self._history: list[RunSummary] = []
        self._woken: dict[str, ClaimWork] = {}
        self._waking: Counter[str] = Counter()  # threads still working on each claim
        self._guard = Lock()

    # Approvals

    @property
    def desk(self) -> ClaimDesk:
        """For people's decisions, at the simulator's current time and limits."""
        return self._desk(None, None)

    # The swarm

    def start_inbox(self, max_concurrency: int = DEFAULT_CONCURRENCY) -> bool:
        """Work through the new emails in the background. False if a run is already going."""
        if not self._begin(max_concurrency):
            return False
        Thread(target=self._work_inbox, args=(max_concurrency,), daemon=True).start()
        return True

    def run_inbox(self, max_concurrency: int = DEFAULT_CONCURRENCY) -> SwarmProgress:
        """The same, but wait until it's finished."""
        if not self._begin(max_concurrency):
            raise RuntimeError("A run is already going")
        self._work_inbox(max_concurrency)
        return self.progress()

    def progress(self) -> SwarmProgress:
        with self._guard:
            return self._progress.evolve(jobs=list(self._jobs.values()))

    def history(self) -> list[RunSummary]:
        """Finished runs since the program started, newest first."""
        with self._guard:
            return self._history[::-1]

    def is_busy(self) -> bool:
        with self._guard:
            return self._progress.running or self._waking.total() > 0

    def wake_claim(self, claim_id: str) -> None:
        """Work through one claim's new emails in the background, without touching the rest of the inbox."""
        with self._guard:
            self._waking[claim_id] += 1
            self._woken[claim_id] = ClaimWork(state="working")
        Thread(target=self._work_claim, args=(claim_id,), daemon=True).start()

    def claim_work(self, claim_id: str) -> ClaimWork:
        with self._guard:
            return self._woken.get(claim_id, ClaimWork())

    def forget_failures(self) -> None:
        """After a reset, earlier failures mean nothing."""
        with self._guard:
            self._woken.clear()

    def send_follow_ups(self) -> list[JobResult]:
        """The daily run. Quick, because follow-ups need no LLM. Call it once for each simulated day."""
        desk = self.desk
        return Dispatcher(desk, InProcessJobQueue()).run(follow_up_jobs(desk.context, self._team_id))

    def close(self) -> None:
        self._checkpointer.conn.close()

    # Helpers

    @cached_property
    def _llm(self) -> Llm:
        return self._open_llm()

    @cached_property
    def _policies(self) -> InMemoryVectorStore:
        return self._open_policies()

    def _desk(self, llm: Llm | None, policies: InMemoryVectorStore | None) -> ClaimDesk:
        simulation = self._store.get_simulation()
        if simulation is None:
            raise RuntimeError("The database is empty")
        context = DeskContext(
            store=self._store, llm=llm, policies=policies, clock=SimulatedClock(simulation.now),
            config=load_config().evolve(**simulation.limits), mailer=SimulatedMailer(self._store),
        )
        return ClaimDesk(context, self._checkpointer, self._lock)

    def _begin(self, max_concurrency: int) -> bool:
        with self._guard:
            if self._progress.running:
                return False
            self._jobs = {}
            self._progress = SwarmProgress(running=True, started_at=SystemClock().now(), max_concurrency=max_concurrency)
            return True

    def _work_claim(self, claim_id: str) -> None:
        error = None
        try:
            desk = self._desk(self._llm, self._policies)
            give_up_at = monotonic() + BUSY_TIMEOUT_SECONDS
            # Another agent may have taken the same email. Then there is no job left, and nothing to do.
            while job := next((j for j in email_jobs(desk.context, self._team_id)[0] if j.claim_id == claim_id), None):
                [result] = Dispatcher(desk, InProcessJobQueue()).run([job], 1)
                if result.outcome != "busy":
                    error = result.error
                    break
                if monotonic() > give_up_at:
                    error = "ClaimBusy"
                    break
                sleep(BUSY_RETRY_SECONDS)
        except Exception as problem:
            log.exception("The agent could not start on %s", claim_id)
            error = type(problem).__name__
        finally:
            with self._guard:
                self._waking[claim_id] -= 1
                if error:
                    self._woken[claim_id] = ClaimWork(state="failed", error=error)
                elif not self._waking[claim_id]:
                    self._woken[claim_id] = ClaimWork()
            send_traces()

    def _since_start(self) -> float:
        return round((SystemClock().now() - self._progress.started_at).total_seconds(), 3)

    def _change_job(self, claim_id: str, **changes) -> None:
        with self._guard:
            self._jobs[claim_id] = self._jobs[claim_id].evolve(**changes)

    def _finish(self) -> None:
        with self._guard:
            seconds, jobs = self._since_start(), self._jobs.values()
            self._progress = self._progress.evolve(running=False, finished_at=SystemClock().now())
            if jobs:
                self._history.append(RunSummary(
                    started_at=self._progress.started_at, seconds=seconds,
                    max_concurrency=self._progress.max_concurrency, claims=len(jobs),
                    failed=sum(job.state == "failed" for job in jobs), tokens=sum(job.tokens for job in jobs),
                    cost_usd=round(sum(job.cost_usd for job in jobs), 6),
                ))

    def _change(self, **changes) -> None:
        with self._guard:
            self._progress = self._progress.evolve(**changes)

    def _work_inbox(self, max_concurrency: int) -> None:
        try:
            desk = self._desk(self._llm, self._policies)
            jobs, unmatched = email_jobs(desk.context, self._team_id)
            for email in unmatched:
                self._store.mark_email_processed(email.email_id, None)
            self._change(unmatched_emails=len(unmatched))
            with self._guard:
                self._jobs = {
                    j.claim_id: JobProgress(claim_id=j.claim_id, reason=j.reason.value, state="queued") for j in jobs
                }
            Dispatcher(desk, InProcessJobQueue(), _ProgressWatcher(self)).run(jobs, max_concurrency)
        except Exception as error:
            log.exception("The swarm stopped")
            self._change(error=type(error).__name__)
        finally:
            self._finish()
            send_traces()


class _ProgressWatcher(Watcher):
    def __init__(self, swarm: Swarm):
        self._swarm = swarm

    def started(self, job: Job) -> None:
        self._swarm._change_job(job.claim_id, state="working", started_after=self._swarm._since_start())

    def finished(self, job: Job, result: JobResult) -> None:
        self._swarm._change_job(
            job.claim_id, state=result.outcome, seconds=result.seconds, error=result.error, tokens=result.tokens,
            cost_usd=result.cost_usd,
        )
