"""Starts one claim agent for each claim that needs work, many at once. No LLM.

It only starts agents and never waits for approvals: an agent whose draft needs a person saves its run and stops.
"""

import logging
import operator
from contextvars import Context
from dataclasses import dataclass
from time import perf_counter
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from claims.agent.llm import Usage, count_usage
from claims.agent.workflow import record
from claims.approvals import ClaimBusy, ClaimDesk
from claims.models import DraftStatus, Job, Model, TimelineKind
from claims.rules.interfaces import JobQueue

log = logging.getLogger(__name__)
DEFAULT_CONCURRENCY = 5
MAX_CONCURRENCY = 25
WAITING = frozenset({DraftStatus.AWAITING_HANDLER, DraftStatus.AWAITING_MANAGER})

type Outcome = Literal["done", "waiting", "busy", "failed"]


class JobResult(Model):
    claim_id: str
    reason: str
    outcome: Outcome  # waiting: a draft needs a person. busy: another agent or person has the claim.
    seconds: float
    error: str | None = None
    tokens: int = 0
    cost_usd: float = 0


class Watcher:
    """Told about each job as it happens. The default does nothing."""

    def started(self, job: Job) -> None: ...

    def finished(self, job: Job, result: JobResult) -> None: ...


class SwarmState(TypedDict, total=False):
    jobs: list[Job]
    results: Annotated[list[JobResult], operator.add]


class WorkerState(TypedDict):
    job: Job


@dataclass(frozen=True)
class Dispatcher:
    desk: ClaimDesk
    queue: JobQueue
    watcher: Watcher = Watcher()

    def run(self, jobs: list[Job], max_concurrency: int = DEFAULT_CONCURRENCY) -> list[JobResult]:
        """Work through the jobs, urgent first. One failure never stops the others."""
        if max_concurrency < 1:
            raise ValueError("At least one agent must run")
        for job in jobs:
            self.queue.add(job)
        taken = self.queue.take(len(jobs))
        if not taken:
            return []
        # The graph has no callbacks, so each claim's trace stays its own.
        return self._graph().invoke({"jobs": taken}, {"max_concurrency": max_concurrency})["results"]

    def _graph(self):
        graph = StateGraph(SwarmState)
        graph.add_node("claim_agent", self._work, input_schema=WorkerState)
        graph.add_conditional_edges(START, _one_agent_per_claim, ["claim_agent"])
        graph.add_edge("claim_agent", END)
        return graph.compile()

    def _work(self, state: WorkerState) -> SwarmState:
        job = state["job"]
        self.watcher.started(job)
        started = perf_counter()
        usage = Usage()
        outcome, error = self._try(job, usage)
        result = JobResult(
            claim_id=job.claim_id, reason=job.reason.value, outcome=outcome, error=error,
            seconds=round(perf_counter() - started, 3), tokens=usage.tokens, cost_usd=round(usage.cost_usd, 6),
        )
        self.watcher.finished(job, result)
        return {"results": [result]}

    def _try(self, job: Job, usage: Usage) -> tuple[Outcome, str | None]:
        try:
            # A clean context, or LangGraph would save the claim's run as part of this one and it could never resume.
            clean = Context()
            clean.run(count_usage, usage)
            result = clean.run(self.desk.run, job)
            drafts = map(self.desk.context.store.get_draft, result["draft_ids"])
            outcome = "waiting" if any(draft.status in WAITING for draft in drafts) else "done"
        except ClaimBusy:
            self.queue.finish(job.key)
            return "busy", None
        except Exception as error:
            log.exception("The agent failed on %s", job.claim_id)
            # The message could quote an email, so only the kind of error is shown.
            self.queue.fail(job.key, type(error).__name__)
            self._alert(job, type(error).__name__)
            return "failed", type(error).__name__
        self.queue.finish(job.key)
        return outcome, None

    def _alert(self, job: Job, error: str) -> None:
        """Put the failure in front of a person. The emails stay in the inbox, so the next run tries again."""
        try:
            context = self.desk.context
            claim = context.store.get_claim(job.claim_id).claim
            record(
                context, claim, f"{job.key}:failed", context.clock.now(), TimelineKind.ALERT, "system",
                "The agent could not finish its work on this claim. Please look at it yourself.",
                data={"needs": "human_review", "error": error, "email_ids": list(job.email_ids)},
            )
        except Exception:
            log.exception("The failure on %s could not be recorded", job.claim_id)


def _one_agent_per_claim(state: SwarmState) -> list[Send]:
    return [Send("claim_agent", {"job": job}) for job in state["jobs"]]
