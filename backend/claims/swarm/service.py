"""The running system: one place for the API to start the swarm, follow it, and reach the approval desk."""

import logging
import os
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
from claims.agent.stage_work import NEEDS_LLM, next_job
from claims.agent.steps import NewClaimFacts, read_new_claim
from claims.agent.tracing import send_traces
from claims.approvals import ClaimDesk, DeskContext, SimulatedMailer, open_checkpointer
from claims.data import ClaimStore
from claims.knowledge.search import load_index
from claims.models import Email, Job, JobReason, Model, Stage
from claims.rules import SimulatedClock, SystemClock, load_config
from claims.swarm.dispatcher import DEFAULT_CONCURRENCY, Dispatcher, JobResult, Watcher
from claims.swarm.jobs import email_jobs, follow_up_jobs
from claims.swarm.locks import InProcessClaimLock
from claims.swarm.queue import InProcessJobQueue, priority


log = logging.getLogger(__name__)


class JobProgress(Model):
    claim_id: str
    reason: str
    email_ids: tuple[str, ...] = ()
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

    def start_inbox(self, max_concurrency: int = DEFAULT_CONCURRENCY, max_claims: int | None = None) -> bool:
        """Work through the new emails in the background. False if a run is already going.

        `max_claims` takes only that many claims, urgent first. The rest stay in the inbox for the next run.
        """
        if cap := int(os.environ.get("DEMO_MAX_CLAIMS") or 0):  # the public demo spends its budget slowly
            max_claims = min(max_claims or cap, cap)
        if not self._begin(max_concurrency):
            return False
        Thread(target=self._work_inbox, args=(max_concurrency, max_claims), daemon=True).start()
        return True

    def run_inbox(self, max_concurrency: int = DEFAULT_CONCURRENCY, max_claims: int | None = None) -> SwarmProgress:
        """The same, but wait until it's finished."""
        if not self._begin(max_concurrency):
            raise RuntimeError("A run is already going")
        self._work_inbox(max_concurrency, max_claims)
        return self.progress()

    def count_waiting_claims(self) -> int:
        """Claims with new email. Fewer than the emails, because a claim can have several and some match no claim."""
        return len(email_jobs(self.desk.context, self._team_id)[0])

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
        """Work through one claim's new emails in the background, without touching the rest of the inbox.

        Then do whatever its stage calls for, such as suggesting a finding.
        """
        self._start(claim_id, emails=True)

    def continue_claim(self, claim_id: str, *, again: bool = False) -> bool:
        """Do what the claim's stage calls for, in the background. False if there is nothing to do.

        Call it after a person acted on a claim. `again` repeats work they weren't happy with.
        """
        if next_job(self.desk.context, claim_id, again=again) is None:
            return False
        self._start(claim_id, again=again)
        return True

    def draft_email(self, claim_id: str, user_id: str, *, to_address: str, instruction: str | None = None) -> None:
        """Have the agent search the policies and draft an email, in the background. It waits for the handler.

        Raises `NotAllowed` at once if this person can't ask for one.
        """
        job = self.desk.request_draft(claim_id, user_id, to_address=to_address, instruction=instruction)
        self._start(claim_id, first=job)

    def read_new_claim(self, email: Email) -> NewClaimFacts:
        """What an unmatched email says about a loss, to fill in the form for a new claim."""
        return read_new_claim(self._llm, email)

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

    def _stage(self, claim_id: str) -> Stage:
        return self._store.get_claim(claim_id).claim.stage

    def _begin(self, max_concurrency: int) -> bool:
        with self._guard:
            if self._progress.running:
                return False
            self._jobs = {}
            self._progress = SwarmProgress(running=True, started_at=SystemClock().now(), max_concurrency=max_concurrency)
            return True

    def _start(self, claim_id: str, *, emails: bool = False, again: bool = False, first: Job | None = None) -> None:
        with self._guard:
            self._waking[claim_id] += 1
            self._woken[claim_id] = ClaimWork(state="working")
        Thread(target=self._work_claim, args=(claim_id, emails, again, first), daemon=True).start()

    def _work_claim(self, claim_id: str, emails: bool, again: bool, first: Job | None = None) -> None:
        error = None

        def next_one() -> Job | None:
            """The job a person asked for, then new emails, then what the claim's stage calls for."""
            nonlocal again, first
            if first:
                job, first = first, None
                return job
            context = self.desk.context
            # Another agent may have taken the same email. Then there is no job left, and nothing to do.
            found = next((j for j in email_jobs(context, self._team_id)[0] if j.claim_id == claim_id), None) if emails else None
            return found or next_job(context, claim_id, again=again)

        try:
            give_up_at = monotonic() + BUSY_TIMEOUT_SECONDS
            done = None
            while (job := next_one()) and job.key != done:  # a job that found nothing to do would come up again
                needs_llm = job.reason in NEEDS_LLM  # templates must still work without an API key
                desk = self._desk(self._llm if needs_llm else None, self._policies if needs_llm else None)
                [result] = Dispatcher(desk, InProcessJobQueue()).run([job], 1)
                if result.outcome == "failed":
                    error = result.error
                    break
                if result.outcome != "busy":
                    again, done = False, job.key
                    continue
                if monotonic() > give_up_at:
                    error = "ClaimBusy"
                    break
                if job.reason is JobReason.REQUESTED_DRAFT:
                    first = job  # nothing else would find it again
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

    def _work_inbox(self, max_concurrency: int, max_claims: int | None) -> None:
        try:
            desk = self._desk(self._llm, self._policies)
            jobs, unmatched = email_jobs(desk.context, self._team_id)
            jobs = sorted(jobs, key=priority)[:max_claims]
            for email in unmatched:
                self._store.mark_email_processed(email.email_id, None)
            self._change(unmatched_emails=len(unmatched))
            with self._guard:
                self._jobs = {
                    j.claim_id: JobProgress(claim_id=j.claim_id, reason=j.reason.value, email_ids=j.email_ids, state="queued")
                    for j in jobs
                }
            moves = {j.claim_id: self._stage(j.claim_id) for j in jobs}
            Dispatcher(desk, InProcessJobQueue(), _ProgressWatcher(self)).run(jobs, max_concurrency)
            # Outside the run, so its time and cost stay comparable.
            for claim_id, stage in moves.items():
                if self._stage(claim_id) is not stage:
                    self.continue_claim(claim_id)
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
