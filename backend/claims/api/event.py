"""What is behind one event on a claim's timeline: the real email and draft, and what the agent read and answered.

The emails and drafts come from the claims database. The agent's side comes from Langfuse, which can be slow or off, so
it has its own function. Nothing is guessed: an event with no trace ID has no trace.
"""

import json
from collections.abc import Iterable, Iterator
from typing import Any

from langfuse import get_client

from claims.agent.activity import STEPS, TIMEOUT_SECONDS, ActivityUnavailable, _as_dict, _error, _order, _seconds, read_run
from claims.agent.tracing import tracing_is_on
from claims.agent.workflow import AGENT, drafted_key
from claims.api.schemas import Attachment, EventDraft, EventEmail, EventRecord, EventTrace, LlmCall, TracedRun
from claims.data import ClaimDetail
from claims.models import Direction, Email, EmailDraft, TimelineEvent, TimelineKind

PAGE_SIZE = 500


def event_record(detail: ClaimDetail, event: TimelineEvent, drafts: Iterable[EmailDraft]) -> EventRecord:
    """From our own records only, so it works when Langfuse is off."""
    named = {event.data.get("email_id"), event.data.get("answers_email_id")}
    if document_id := event.data.get("document_id"):
        named |= {e.email_id for e in detail.emails if document_id in e.document_ids}
    draft = next((d for d in drafts if d.draft_id == event.data.get("draft_id")), None)
    return EventRecord(
        key=event.key,
        emails=[_email(detail, email) for email in detail.emails if email.email_id in named],
        draft=_draft(detail, draft) if draft else None,
        has_trace=bool(linked_traces(detail, event)),
    )


def linked_traces(detail: ClaimDetail, event: TimelineEvent) -> list[str]:
    """The traces behind this event, in the order they were recorded.

    An approval resumes a run in a new trace, so a sent email can have one for the writing and one for the sending.
    """
    found = [event]
    if draft_id := event.data.get("draft_id"):
        found += [e for e in detail.timeline if e.data.get("draft_id") == draft_id]
    if event.kind is TimelineKind.EMAIL_RECEIVED and (email_id := event.data.get("email_id")):
        # A run that failed and started over recorded the email in one trace and its answer in another.
        found += [e for e in detail.timeline if email_id in e.data.get("answers", ()) and e.actor == AGENT]
    places = {e.key: place for place, e in enumerate(detail.timeline)}
    found.sort(key=lambda e: places[e.key])
    return list(dict.fromkeys(e.data["trace_id"] for e in found if "trace_id" in e.data))


def read_traces(trace_ids: list[str]) -> EventTrace:
    """Raises ActivityUnavailable if Langfuse is off or can't be reached."""
    if not tracing_is_on():
        raise ActivityUnavailable("Langfuse has no keys in .env")
    try:
        client = get_client()
        runs = [
            run for trace_id in trace_ids
            if (run := _traced_run(list(_observations(client, trace_id)), client.get_trace_url(trace_id=trace_id)))
        ]
    except Exception as error:
        raise ActivityUnavailable("Langfuse could not be read") from error
    return EventTrace(runs=runs, missing=len(trace_ids) - len(runs))


def _email(detail: ClaimDetail, email: Email) -> EventEmail:
    return EventEmail(
        **email.model_dump(include={"email_id", "direction", "from_address", "to_address", "subject", "body", "sent_at"}),
        sent_automatically=email.direction is Direction.OUTBOUND and email.is_automated,
        attachments=[
            Attachment(type=d.type, source_file=d.source_file, status=d.verification)
            for d in detail.documents if d.document_id in email.document_ids
        ],
    )


def _draft(detail: ClaimDetail, draft: EmailDraft) -> EventDraft:
    written = next((e for e in detail.timeline if e.key == drafted_key(draft.draft_id)), None)
    by_agent = written is not None and written.actor == AGENT
    # Older events don't hold the text, so it's unknown whether someone changed it.
    original = (written.data["subject"], written.data["body"]) if by_agent and "body" in written.data else None
    return EventDraft(
        status=draft.status,
        to_address=draft.to_address,
        subject=draft.subject,
        body=draft.body,
        written_by_agent=by_agent,
        from_template=draft.template_id is not None,
        original_subject=original[0] if original else None,
        original_body=original[1] if original else None,
        edited=original != (draft.subject, draft.body) if original else None,
        handler_notes=list(draft.handler_notes),
    )


def _observations(client: Any, trace_id: str) -> Iterator[dict[str, Any]]:
    cursor = None
    while True:
        page = client.api.observations.get_many(
            trace_id=trace_id, fields="core,basic,io,usage,model,metadata", limit=PAGE_SIZE, cursor=cursor,
            request_options={"timeout_in_seconds": TIMEOUT_SECONDS},
        )
        yield from (row if isinstance(row, dict) else row.dict() for row in page.data)
        if not (cursor := getattr(page.meta, "cursor", None)):
            return


def _traced_run(rows: list[dict[str, Any]], url: str | None) -> TracedRun | None:
    """None if the trace isn't there yet, was deleted, or isn't finished."""
    run = read_run(rows, url)
    if run is None:
        return None
    by_id = {row["id"]: row for row in rows}

    def step(row: dict[str, Any] | None) -> str:
        while row is not None and row["name"] not in STEPS:
            row = by_id.get(row.get("parentObservationId"))
        return STEPS[row["name"]] if row else "Asked the AI model"

    calls = [row for row in rows if row["type"] == "GENERATION"]
    calls.sort(key=lambda row: (row["startTime"], _order(row)))
    return TracedRun(
        **run.model_dump(include={"trace_id", "reason", "started_at", "seconds", "failed", "error", "url"}),
        calls=[_call(row, step(row)) for row in calls],
    )


def _call(row: dict[str, Any], step: str) -> LlmCall:
    messages = _parsed(row.get("input"))
    messages = messages if isinstance(messages, list) else []
    said = {m["role"]: m.get("content") for m in messages if isinstance(m, dict) and "role" in m}
    output = _as_dict(row.get("output"))
    return LlmCall(
        step=step, model=row.get("model"), seconds=_seconds(row), tokens=int(row.get("totalUsage") or 0),
        cost_usd=float(row.get("totalCost") or 0), error=_error(row),
        instructions=said.get("system") if isinstance(said.get("system"), str) else None,
        facts=_parsed(said.get("user")) if said else _parsed(row.get("input")),
        answer=_parsed(output.get("content", row.get("output"))),
    )


def _parsed(value: Any) -> Any:
    """Langfuse returns what it stored as text."""
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except ValueError:
        return value
