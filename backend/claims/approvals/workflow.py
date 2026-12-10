"""The agent's workflow, plus sending and the two approvals. A draft that needs a person pauses the run.

A paused run is saved to disk and costs nothing until someone decides. The draft's status in the database, not
the paused run, says what may be sent.
"""

from dataclasses import dataclass
from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from claims.agent.stage_work import add_stage_work
from claims.agent.workflow import AgentContext, AgentRuntime, RunState, add_agent_steps, record
from claims.approvals.send import Mailer, send_draft
from claims.models import DraftStatus, EmailDraft, EmailRoute, Model, TimelineKind, WaitingOn


@dataclass(frozen=True)
class DeskContext(AgentContext):
    mailer: Mailer


class Verdict(Model):
    """What a person decided about a draft."""

    user_id: str
    approved: bool
    note: str | None = None  # why it was rejected or sent back
    subject: str | None = None  # the handler's edits
    body: str | None = None
    waiting_on: WaitingOn | None = None  # who acts next, if the reply changes that


def send_approved(state: RunState, runtime: AgentRuntime) -> dict:
    for draft_id in state["draft_ids"]:
        send_draft(runtime.context, runtime.context.mailer, draft_id)
    return {}


def handler_review(state: RunState, runtime: AgentRuntime) -> dict:
    context = runtime.context
    draft = _find(state, context, DraftStatus.AWAITING_HANDLER)
    verdict = Verdict.model_validate(interrupt({"draft_id": draft.draft_id, "needs": "handler"}))
    if not verdict.approved:
        _decide(context, draft.evolve(status=DraftStatus.REJECTED), verdict, "Rejected")
        return {}
    edits = {name: text for name in ("subject", "body") if (text := getattr(verdict, name)) is not None}
    edited = any(getattr(draft, name) != text for name, text in edits.items())
    needs_manager = draft.route is EmailRoute.HANDLER_THEN_MANAGER
    approved = draft.evolve(
        **edits,
        handler_approved_by=verdict.user_id,
        manager_approved_by=None,
        status=DraftStatus.AWAITING_MANAGER if needs_manager else DraftStatus.APPROVED,
    )
    _decide(context, approved, verdict, "Edited and approved" if edited else "Approved")
    return {}


def manager_review(state: RunState, runtime: AgentRuntime) -> dict:
    """The manager approves the exact text, or sends it back to the handler."""
    context = runtime.context
    draft = _find(state, context, DraftStatus.AWAITING_MANAGER)
    verdict = Verdict.model_validate(interrupt({"draft_id": draft.draft_id, "needs": "manager"}))
    if verdict.approved:
        _decide(
            context, draft.evolve(status=DraftStatus.APPROVED, manager_approved_by=verdict.user_id), verdict, "Approved"
        )
    else:
        sent_back = draft.evolve(status=DraftStatus.AWAITING_HANDLER, handler_approved_by=None)
        _decide(context, sent_back, verdict, "Sent back to the handler")
    return {}


def next_step(state: RunState, runtime: AgentRuntime) -> Literal["send_approved", "handler_review", "manager_review", "__end__"]:
    statuses = {runtime.context.store.get_draft(draft_id).status for draft_id in state["draft_ids"]}
    if DraftStatus.APPROVED in statuses:
        return "send_approved"
    if DraftStatus.AWAITING_HANDLER in statuses:
        return "handler_review"
    return "manager_review" if DraftStatus.AWAITING_MANAGER in statuses else END


def build_desk_graph(checkpointer):
    graph = StateGraph(RunState, context_schema=DeskContext)
    add_agent_steps(graph, "send_approved", add_stage_work(graph, "send_approved"))
    for step in (send_approved, handler_review, manager_review):
        graph.add_node(step.__name__, step)
        graph.add_conditional_edges(step.__name__, next_step)
    return graph.compile(checkpointer=checkpointer)


def _find(state: RunState, context: AgentContext, status: DraftStatus) -> EmailDraft:
    drafts = map(context.store.get_draft, state["draft_ids"])
    return next(draft for draft in drafts if draft.status is status)


def _decide(context: AgentContext, draft: EmailDraft, verdict: Verdict, action: str) -> None:
    """Save the draft and the decision together."""
    claim = context.store.get_claim(draft.claim_id)
    rounds = sum(e.kind is TimelineKind.APPROVAL and e.data.get("draft_id") == draft.draft_id for e in claim.timeline)
    data = {"draft_id": draft.draft_id, "approved": verdict.approved, "note": verdict.note}
    if verdict.waiting_on:
        data["waiting_on"] = verdict.waiting_on.value
    record(
        context, claim.claim, f"{draft.draft_id}:decision:{rounds + 1}", context.clock.now(), TimelineKind.APPROVAL,
        verdict.user_id, f"{action}: {draft.subject}", draft=draft, data=data,
    )
