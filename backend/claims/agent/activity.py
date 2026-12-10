"""What the agent did on a claim, read from Langfuse for the claim's dashboard page.

This is debugging data. The audit trail is the claim's timeline. Times are real, not the simulator's.
"""

import json
from collections import defaultdict
from typing import Any

from langfuse import get_client
from pydantic import AwareDatetime

from claims.agent.tracing import RUN_NAME, tracing_is_on
from claims.models import ClaimId, Model

MAX_OBSERVATIONS = 1000  # about 40 runs
TIMEOUT_SECONDS = 10
STEPS = {
    "check_attachments": "Checked documents",
    "understand": "Read the email",
    "update_claim": "Updated the claim",
    "propose": "Considered the stage",
    "apply_stage": "Applied the stage rules",
    "write": "Wrote a reply",
    "save_drafts": "Checked who approves it",
    "write_follow_up": "Prepared a follow-up",
    "acknowledge": "Prepared the acknowledgement",
    "request_documents": "Asked for documents",
    "suggest": "Suggested a finding",
    "write_official_letter": "Wrote the letter",
    "send_approved": "Sent what needed no more approval",
    "handler_review": "Asked the handler",
    "manager_review": "Asked the manager",
}


class ActivityUnavailable(Exception):
    """Langfuse is off or can't be reached. Different from a claim that has no runs yet."""


class AgentStep(Model):
    name: str
    started_at: AwareDatetime
    seconds: float
    model: str | None = None  # None when the step made no LLM call
    tokens: int = 0
    cost_usd: float = 0
    error: str | None = None


class Passage(Model):
    source: str
    section: str
    score: float


class AgentRun(Model):
    trace_id: str
    reason: str  # new_email, stale, or approval when a decision woke a paused run
    started_at: AwareDatetime
    seconds: float
    failed: bool
    error: str | None
    cost_usd: float
    tokens: int
    steps: tuple[AgentStep, ...]  # in order. A retried step appears once for each attempt.
    passages: tuple[Passage, ...]
    url: str | None  # the full trace in Langfuse


class ClaimActivity(Model):
    claim_id: ClaimId
    runs: tuple[AgentRun, ...]  # newest first
    cost_usd: float


def get_activity(claim_id: str) -> ClaimActivity:
    """Raises ActivityUnavailable if Langfuse is off or can't be reached."""
    if not tracing_is_on():
        raise ActivityUnavailable("Langfuse has no keys in .env")
    try:
        client = get_client()
        found = client.api.observations.get_many(
            session_id=claim_id, fields="core,basic,io,usage,model,metadata", limit=MAX_OBSERVATIONS,
            request_options={"timeout_in_seconds": TIMEOUT_SECONDS},
        ).data
        traces = defaultdict(list)
        for row in found:
            row = row if isinstance(row, dict) else row.dict()  # gives the names used by the API
            traces[row["traceId"]].append(row)
        runs = [run for trace_id, rows in traces.items() if (run := read_run(rows, client.get_trace_url(trace_id=trace_id)))]
    except Exception as error:
        raise ActivityUnavailable("Langfuse could not be read") from error
    runs.sort(key=lambda run: run.started_at, reverse=True)
    return ClaimActivity(claim_id=claim_id, runs=runs, cost_usd=round(sum(run.cost_usd for run in runs), 6))


def read_run(rows: list[dict[str, Any]], url: str | None) -> AgentRun | None:
    """None if the trace isn't a finished agent run."""
    root = next((r for r in rows if r["name"] == RUN_NAME and not r.get("parentObservationId")), None)
    if root is None or not root.get("endTime"):
        return None
    children = defaultdict(list)
    for row in sorted(rows, key=_order):
        children[row.get("parentObservationId")].append(row)

    def calls(row: dict[str, Any]) -> list[dict[str, Any]]:
        inside = [call for child in children[row["id"]] for call in calls(child)]
        return [row, *inside] if row["type"] == "GENERATION" else inside

    steps = []
    for row in children[root["id"]]:
        if row["name"] not in STEPS:
            continue
        made = calls(row)
        steps.append(AgentStep(
            name=STEPS[row["name"]],
            started_at=row["startTime"],
            seconds=_seconds(row),
            model=next((c.get("model") for c in made), None),
            tokens=sum(int(c.get("totalUsage") or 0) for c in made),
            cost_usd=sum(float(c.get("totalCost") or 0) for c in made),
            error=_error(row),
        ))
    searches = [r for r in rows if r["name"] == "policy search"]
    # A retry searches again, so the same passage can appear twice.
    passages = {
        (p["source"], p["section"]): Passage(source=p["source"], section=p["section"], score=p["score"])
        for search in searches
        for p in _as_dict(search.get("output")).get("passages", [])
    }
    started_with = _as_dict(root.get("input"))
    reason = "approval" if started_with.get("resume") else started_with.get("job", {}).get("reason", "unknown")
    return AgentRun(
        trace_id=root["traceId"], reason=reason, started_at=root["startTime"],
        seconds=_seconds(root), failed=_error(root) is not None, error=_error(root),
        cost_usd=round(sum(s.cost_usd for s in steps), 6), tokens=sum(s.tokens for s in steps),
        steps=steps, passages=tuple(passages.values()), url=url,
    )


def _order(row: dict[str, Any]) -> tuple[int, Any]:
    """By LangGraph's step number, because short steps can share a start time."""
    return int((row.get("metadata") or {}).get("langgraph_step") or 0), row["startTime"]


def _seconds(row: dict[str, Any]) -> float:
    return round((row["endTime"] - row["startTime"]).total_seconds(), 3) if row.get("endTime") else 0


def _error(row: dict[str, Any]) -> str | None:
    if row.get("level") != "ERROR":
        return None
    return row.get("statusMessage") or "The step failed"


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}
