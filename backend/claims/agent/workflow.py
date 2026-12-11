"""One claim agent run: read new emails, update the claim, propose a stage and draft a reply.

The database is the source of truth, so each step reads the claim again. Every change is saved with a unique
key, so a retried step or a run that starts over can't apply anything twice.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict

from langchain_core.runnables import RunnableLambda
from langchain_core.vectorstores import InMemoryVectorStore
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy

from claims.agent import templates
from claims.agent.llm import Llm
from claims.agent.memory import events_to_tell, item_facts, update_items
from claims.agent.notes import split_notes
from claims.agent.steps import (
    EmailFacts,
    Reply,
    StageProposal,
    email_facts,
    propose_stage,
    understand_email,
    write_reply,
)
from claims.agent.tracing import current_trace_id, trace_run
from claims.data import ClaimDetail, ClaimStore
from claims.knowledge.answer import gather_facts
from claims.knowledge.checklist import check_documents
from claims.knowledge.context import document_context
from claims.knowledge.verify import check_document
from claims.models import (
    ActionKind,
    Claim,
    ClaimBrief,
    Contact,
    Decision,
    Document,
    DraftStatus,
    Email,
    EmailDraft,
    EmailReading,
    EmailRoute,
    EmailType,
    Job,
    JobReason,
    MoveProposal,
    MoveRoute,
    OpenItem,
    Stage,
    TimelineEvent,
    TimelineKind,
    Verification,
    WaitingOn,
)
from claims.rules import RulesConfig, assess, move_claim, response_received, review_move, route_email
from claims.rules.interfaces import Clock
from claims.rules.stages import ALLOWED_MOVES

AGENT = "agent"
PENDING_DRAFTS = frozenset({DraftStatus.AWAITING_HANDLER, DraftStatus.AWAITING_MANAGER})
FIRST_STATUS = {
    EmailRoute.SEND: DraftStatus.APPROVED,
    EmailRoute.HANDLER: DraftStatus.AWAITING_HANDLER,
    EmailRoute.HANDLER_THEN_MANAGER: DraftStatus.AWAITING_HANDLER,
}


@dataclass(frozen=True)
class AgentContext:
    """What a run needs from outside. Tests pass in stand-ins."""

    store: ClaimStore
    llm: Llm
    policies: InMemoryVectorStore
    clock: Clock
    config: RulesConfig


class RunState(TypedDict, total=False):
    job: Job
    emails: list[Email]  # new ones, oldest first
    readings: list[EmailFacts]  # one for each email
    items: list[OpenItem]  # promises and questions after these emails
    covers_event: str | None  # the last event the new brief includes
    proposal: StageProposal | None
    reply: Reply | None  # written by the LLM, so it always needs a person
    passages: list[dict[str, Any]]  # the policy passages the reply was written from
    draft_ids: list[str]


type AgentRuntime = Runtime[AgentContext]


# Steps


def load_emails(state: RunState, runtime: AgentRuntime) -> dict:
    return {"emails": runtime.context.store.get_new_emails(state["job"].email_ids), "draft_ids": []}


def check_attachments(state: RunState, runtime: AgentRuntime) -> dict:
    """Verify each new document, or leave it pending for the handler."""
    context = runtime.context
    detail = _load(state, context)
    attached = {document_id: email for email in state["emails"] for document_id in email.document_ids}
    for document in detail.documents:
        if not (email := attached.get(document.document_id)):
            continue
        checked = check_document(detail.claim, document, context.config.minimum_extraction_confidence)
        context.store.save_document(checked)
        record(
            context, detail.claim, f"{document.document_id}:received", email.sent_at, TimelineKind.DOCUMENT_RECEIVED,
            email.from_address, f"{_label(document.type)} received",
            data={"document_id": document.document_id, "verification": checked.verification.value},
        )
    return {}


def understand(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step 1. Reads the brief and only what is new since it was written."""
    context = runtime.context
    detail = _load(state, context)
    covered = detail.brief.covers_event if detail.brief else None
    recorded = context.store.list_events_since(detail.claim.claim_id, covered)
    events = events_to_tell(detail, recorded)
    items = context.store.list_items(detail.claim.claim_id)
    readings: list[EmailFacts] = []
    for email in state["emails"]:
        contact = find_contact(detail.claim, email.from_address)
        reading = understand_email(
            context.llm,
            claim=detail.claim,
            brief=readings[-1].brief if readings else _brief(detail),
            new_events=[] if readings else events,
            open_items=item_facts(items),
            email=email,
            sender=contact.party.value if contact else "not a contact on this claim",
            attached=_document_facts(detail, email.document_ids),
        )
        if not (email.is_automated or reading.is_automated):
            items = update_items(
                items, reading.new_items, reading.settled_items, email=email, sender=contact,
                events=[] if readings else events, claim_id=detail.claim.claim_id,
            )
        readings.append(reading)
    return {"readings": readings, "items": items, "covers_event": recorded[-1].key if recorded else covered}


def update_claim(state: RunState, runtime: AgentRuntime) -> dict:
    """Record each email, and change only the facts and clock that code can justify."""
    context = runtime.context
    for email, reading in zip(state["emails"], state["readings"], strict=True):
        detail = _load(state, context)
        claim, contact = detail.claim, find_contact(detail.claim, email.from_address)
        automated = email.is_automated or reading.is_automated
        if contact and not automated:
            claim = _add_facts(claim, contact, email, reading)
        if contact:
            claim = response_received(claim, contact.party, email.sent_at, is_automated=automated)
        if not claim.proof_of_loss_completed_at and _all_verified(claim, detail.documents):
            claim = claim.evolve(proof_of_loss_completed_at=email.sent_at)
        record(
            context, claim, f"{email.email_id}:received", email.sent_at, TimelineKind.EMAIL_RECEIVED,
            email.from_address, reading.summary, changed=claim,
            data={
                "email_id": email.email_id,
                "sensitive_topics": sorted(reading.sensitive_topics),
                "next_actor": reading.next_actor.value,
                "is_automated": automated,
                "unsure": reading.unsure,
            },
        )
    return {}


def propose(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step 2. Skipped when no move has its needs met, because code would refuse every answer.

    Also skipped when the sender still has something to send, because the stage isn't finished.
    """
    context = runtime.context
    new = _human_emails(state)
    detail = _load(state, context)
    claim, now = detail.claim, context.clock.now()

    def is_possible(stage: Stage) -> bool:
        certain = MoveProposal(to_stage=stage, evidence="", confidence=1)
        return not review_move(claim, certain, detail.documents, now, context.config).problems

    possible = [stage for stage in Stage if stage in ALLOWED_MOVES[claim.stage] and is_possible(stage)]
    if not new or not possible or new[-1][1].next_actor is not WaitingOn.HANDLER:
        return {"proposal": None}
    proposal = propose_stage(
        context.llm,
        claim=claim,
        brief=state["readings"][-1].brief,
        open_items=item_facts(state["items"]),
        emails=[email_facts(email) for email, _ in new],
        documents=_document_facts(detail),
        possible_moves=possible,
    )
    return {"proposal": proposal}


def apply_stage(state: RunState, runtime: AgentRuntime) -> dict:
    """Make the move if the rules allow it without a person. Otherwise record it for the handler."""
    context, proposal = runtime.context, state["proposal"]
    if proposal is None or proposal.to_stage is None:
        return {}
    detail = _load(state, context)
    claim, now = detail.claim, context.clock.now()
    key = f"{state['emails'][-1].email_id}:stage"
    move = MoveProposal(
        to_stage=proposal.to_stage, evidence=proposal.evidence, confidence=min(max(proposal.confidence, 0), 1)
    )
    if claim.stage is move.to_stage:
        return {}  # an earlier attempt at this step already moved it
    review = review_move(claim, move, detail.documents, now, context.config)
    data = {"from": claim.stage.value, "to": move.to_stage.value, "evidence": move.evidence, "confidence": move.confidence}
    if review.route is MoveRoute.AUTOMATIC:
        moved = move_claim(claim, move, detail.documents, now, context.config)
        record(
            context, claim, key, now, TimelineKind.STAGE_MOVED, AGENT, f"Moved to {move.to_stage.label}",
            changed=moved, data=data,
        )
    else:
        record(
            context, claim, key, now, TimelineKind.NOTE, AGENT, f"Proposed a move to {move.to_stage.label}",
            data=data | {"route": review.route.value, "problems": list(review.problems)},
        )
    return {}


def choose_reply(state: RunState, runtime: AgentRuntime) -> Literal["write", "save_drafts"]:
    return "write" if _reply_kind(state, runtime.context) == "written" else "save_drafts"


def write(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step 3. Only for replies a person will approve. Also covers earlier emails still waiting for an answer."""
    context = runtime.context
    detail = _load(state, context)
    new = _human_emails(state)
    email, _ = new[-1]
    waiting = {d.reply_to_email_id for d in _pending_replies(context, detail.claim)}
    earlier = [e for e in detail.emails if e.email_id in waiting]
    questions = [q for _, reading in new for q in reading.other_questions] or [reading.summary for _, reading in new]
    contact = find_contact(detail.claim, email.from_address)

    # As a named step, the passages it finds show up in the trace.
    gather = RunnableLambda(lambda question: _gather(context, detail, question), name="policy search")
    facts = gather.invoke("\n".join(questions))
    reply = write_reply(
        context.llm,
        claim=detail.claim,
        brief=state["readings"][-1].brief,
        open_items=item_facts(state["items"]),
        emails=[email_facts(e) for e in [*earlier, *(e for e, _ in new)]],
        recipient=contact.name if contact else email.from_address,
        handler=detail.handler.name if detail.handler else None,
        facts=facts,
    )
    return {"reply": reply, "passages": facts["passages"]}


def save_drafts(state: RunState, runtime: AgentRuntime) -> dict:
    """Let the rules decide who approves each draft, then save it."""
    context = runtime.context
    detail = _load(state, context)
    new = _human_emails(state)
    if not new:
        return {}
    email, _ = new[-1]
    reading = _combined_reading(detail.claim, new)
    draft_ids = []

    def save(
        email_type: EmailType, name: str, subject: str, body: str, template_id: str | None, notes: Sequence[str] = (),
    ) -> EmailRoute:
        draft = make_draft(
            context, detail.claim, f"{email.email_id}:{name}", email_type, email.from_address, subject, body,
            template_id=template_id, reply_to=email, reading=reading, notes=notes,
        )
        # A receipt that needs approval is dropped, because the handler answers the email anyway.
        if draft and (draft.route is EmailRoute.SEND or email_type is not EmailType.RECEIPT):
            save_draft(
                context, detail.claim, draft, state["job"], covered if name == "reply" else [],
                state.get("passages", []) if name == "reply" else [],
            )
            draft_ids.append(draft.draft_id)
            return draft.route
        return EmailRoute.DO_NOT_SEND

    kind, route = _reply_kind(state, context), None
    covered = [e.email_id for e, _ in new]
    if kind == "none":
        for email_id in covered:
            record(
                context, detail.claim, f"{email_id}:no-reply", context.clock.now(), TimelineKind.NOTE, AGENT,
                "This email needs no reply", data={"answers_email_id": email_id},
            )
    contact = find_contact(detail.claim, email.from_address)
    if kind == "reminder":
        subject, body = templates.document_reminder(contact, _gather(context, detail, "documents still needed"))
        email_type = EmailType.DOCUMENT_REMINDER
        route = save(email_type, "reply", subject, body, templates.TEMPLATE_IDS[email_type])
    elif kind == "written":
        pending = _pending_replies(context, detail.claim)
        covered = [*(old.reply_to_email_id for old in pending if old.reply_to_email_id not in covered), *covered]
        reply = state["reply"]
        appeal = any(r.appeals_decision for _, r in new) and detail.claim.decision is not None
        email_type = EmailType.APPEAL if appeal else _written_type(reply.type)
        # An email with bracketed text can't be sent, so the claimant's own, such as [External], is left out.
        subject = split_notes(email.subject)[0] or "Your email"
        subject = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        body, left_in = split_notes(reply.body)
        route = save(email_type, "reply", subject, body, None, [*reply.notes_for_handler, *left_in])
        for old in pending:
            if old.draft_id not in draft_ids:
                context.store.save_draft(old.evolve(status=DraftStatus.OUTDATED))

    # The reply itself shows we got the email, so a receipt is only for when the reply has to wait.
    if route is not EmailRoute.SEND and contact:
        subject, body = templates.receipt(contact)
        save(EmailType.RECEIPT, "receipt", subject, body, templates.TEMPLATE_IDS[EmailType.RECEIPT])
    return {"draft_ids": draft_ids}


def finish(state: RunState, runtime: AgentRuntime) -> dict:
    """Save the brief and take the emails out of the inbox. Until then, a failed run can start over."""
    context, claim_id = runtime.context, state["job"].claim_id
    if state["emails"] and _human_emails(state):
        context.store.save_brief(
            ClaimBrief(
                claim_id=claim_id, text=state["readings"][-1].brief, updated_at=context.clock.now(),
                covers_event=state["covers_event"],
            ),
            state["items"],
        )
    for email in state["emails"]:
        context.store.mark_email_processed(email.email_id, claim_id)
    return {}


def write_follow_up(state: RunState, runtime: AgentRuntime) -> dict:
    """The claimant or a third party went quiet. Needs no LLM, because the text is an approved template."""
    context = runtime.context
    claim = _load(state, context).claim
    team = context.store.get_team(claim.team_id)
    now = context.clock.now()
    draft_ids = []
    for action in assess(claim, now, context.config, auto_send_enabled=team.auto_send_enabled).actions:
        contact = next((c for c in claim.contacts if c.party is claim.waiting_on and c.verified), None)
        if action.kind is not ActionKind.SEND_FOLLOW_UP or not contact:
            continue
        subject, body = templates.follow_up(contact)
        draft = make_draft(
            context, claim, action.key, EmailType.FOLLOW_UP, contact.email, subject, body,
            template_id=templates.TEMPLATE_IDS[EmailType.FOLLOW_UP], reply_to=None, reading=None,
        )
        if draft:
            save_draft(context, claim, draft, state["job"], [])
            draft_ids.append(draft.draft_id)
    return {"draft_ids": draft_ids}


# Decisions the steps share


def _reply_kind(state: RunState, context: AgentContext) -> Literal["none", "reminder", "written"]:
    """Use the approved template only when documents are all there is to say."""
    new = _human_emails(state)
    if not new:
        return "none"
    claim = _load(state, context).claim
    reading = _combined_reading(claim, new)
    if reading.sensitive_topics or reading.unsure or any(r.other_questions or r.appeals_decision for _, r in new):
        return "written"

    asked = any(r.asks_what_is_needed for _, r in new)
    contact = find_contact(claim, new[-1][0].from_address)
    if contact.party is not WaitingOn.CLAIMANT:
        return "written" if asked else "none"
    if not asked:
        sending = any(e.document_ids or r.next_actor is WaitingOn.CLAIMANT for e, r in new)
        status = _document_status(claim, _load(state, context).documents)
        if claim.stage is not Stage.DOCUMENTS or not sending or not (status["missing"] or status["rejected"]):
            return "none"
    # A pending reply holds questions that a reminder would leave unanswered.
    return "written" if _pending_replies(context, claim) else "reminder"


def _combined_reading(claim: Claim, new: list[tuple[Email, EmailFacts]]) -> EmailReading:
    """One reading for the whole reply: as sensitive and as unsure as the worst email in it."""
    return EmailReading(
        sensitive_topics=frozenset(topic for _, r in new for topic in r.sensitive_topics),
        is_automated=False,
        unsure=any(r.unsure or not find_contact(claim, e.from_address) for e, r in new),
    )


def _add_facts(claim: Claim, contact: Contact, email: Email, reading: EmailFacts) -> Claim:
    """Only from the claimant, and only facts the claim lacks."""
    if contact.party is not WaitingOn.CLAIMANT or not contact.verified:
        return claim
    number = (reading.policy_number or "").strip()
    # The LLM must have copied the number, not worked it out.
    if number and not claim.policy_number and number in f"{email.subject}\n{email.body}":
        claim = claim.evolve(policy_number=number)
    can_appeal = claim.decision in {Decision.DENIED, Decision.PARTIALLY_APPROVED} and claim.decision_letter_sent_at
    if reading.appeals_decision and can_appeal and not claim.appeal_filed_at:
        claim = claim.evolve(appeal_filed_at=email.sent_at)
    return claim


def _written_type(proposed: EmailType) -> EmailType:
    """An LLM can't label its own text as one of the types that send automatically."""
    return EmailType.OTHER if proposed in templates.TEMPLATE_IDS else proposed


# Helpers


def _load(state: RunState, context: AgentContext) -> ClaimDetail:
    claim_id = state["job"].claim_id
    if detail := context.store.get_claim(claim_id):
        return detail
    raise KeyError(f"Unknown claim: {claim_id}")


def _human_emails(state: RunState) -> list[tuple[Email, EmailFacts]]:
    pairs = zip(state["emails"], state["readings"], strict=True)
    return [(email, reading) for email, reading in pairs if not (email.is_automated or reading.is_automated)]


def find_contact(claim: Claim, address: str) -> Contact | None:
    return next((c for c in claim.contacts if c.email.casefold() == address.strip().casefold()), None)


def _brief(detail: ClaimDetail) -> str:
    return detail.brief.text if detail.brief else ""


def _label(kind: str) -> str:
    return kind.replace("_", " ").capitalize()


def _document_status(claim: Claim, documents: Sequence[Document]) -> dict[str, list[str]]:
    return check_documents(claim.circumstances, [{"type": d.type, "verification": d.verification} for d in documents])


def _all_verified(claim: Claim, documents: Sequence[Document]) -> bool:
    status = _document_status(claim, documents)
    return bool(status["verified"]) and not (status["missing"] or status["pending"] or status["rejected"])


def _document_facts(detail: ClaimDetail, only: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Values for verified documents. For the rest, only the type and status."""
    documents = document_context(detail.claim, detail.documents)
    return [
        d.model_dump(mode="json")
        for d in (*documents.verified, *documents.unverified)
        if only is None or d.document_id in only
    ]


def _gather(context: AgentContext, detail: ClaimDetail, question: str) -> dict[str, Any]:
    return gather_facts(context.policies, question, detail.claim, detail.documents)


def _pending_replies(context: AgentContext, claim: Claim) -> list[EmailDraft]:
    return [d for d in context.store.list_drafts(claim.claim_id) if d.status in PENDING_DRAFTS and d.reply_to_email_id]


def make_draft(
    context: AgentContext,
    claim: Claim,
    key: str,
    email_type: EmailType,
    to_address: str,
    subject: str,
    body: str,
    *,
    template_id: str | None,
    reply_to: Email | None,
    reading: EmailReading | None,
    notes: Sequence[str] = (),
    is_letter: bool = False,
) -> EmailDraft | None:
    """None if the rules say not to send it."""
    now = context.clock.now()
    ruling = route_email(
        email_type=email_type, to_address=to_address, template_id=template_id, claim=claim,
        team=context.store.get_team(claim.team_id), reply_to=reading, now=now, config=context.config,
    )
    if ruling.route is EmailRoute.DO_NOT_SEND:
        return None
    return EmailDraft(
        draft_id=f"DRF:{key}",
        claim_id=claim.claim_id,
        type=email_type,
        to_address=to_address,
        subject=subject if claim.claim_id in subject else f"[{claim.claim_id}] {subject}",
        body=body,
        handler_notes=notes,
        is_letter=is_letter,
        template_id=template_id,
        reply_to_email_id=reply_to.email_id if reply_to else None,
        route=ruling.route,
        route_reasons=ruling.reasons,
        status=FIRST_STATUS[ruling.route],
        created_at=now,
    )


def save_draft(
    context: AgentContext, claim: Claim, draft: EmailDraft, job: Job, answers: list[str],
    passages: Sequence[Mapping[str, Any]] = (),
) -> None:
    """Also records which run made the draft, which emails it answers and which policy passages it was written from."""
    approver = "no approval needed" if draft.route is EmailRoute.SEND else "the handler approves it"
    record(
        context, claim, drafted_key(draft.draft_id), draft.created_at, TimelineKind.NOTE, AGENT,
        f"Drafted an email ({draft.type.replace('_', ' ')}): {approver}", draft=draft,
        data={
            "draft_id": draft.draft_id, "route": draft.route.value, "run": job.key, "answers": answers,
            "subject": draft.subject, "body": draft.body,  # a person's edits replace the draft's own text
            "passages": [source_passage(p) for p in passages],
        },
    )


def source_passage(passage: Mapping[str, Any]) -> dict[str, Any]:
    """What a person needs to check a passage: where it comes from and what it says."""
    return {key: passage[key] for key in ("source", "section", "text", "score") if key in passage}


def drafted_key(draft_id: str) -> str:
    """The timeline event that says which run made a draft."""
    return f"{draft_id}:drafted"


def record(
    context: AgentContext,
    claim: Claim,
    key: str,
    at: datetime,
    kind: TimelineKind,
    actor: str,
    summary: str,
    *,
    changed: Claim | None = None,
    draft: EmailDraft | None = None,
    data: dict[str, Any],
) -> None:
    if trace_id := current_trace_id():
        data = data | {"trace_id": trace_id}
    entry = TimelineEvent(
        key=key, claim_id=claim.claim_id, occurred_at=at, kind=kind, actor=actor, summary=summary, data=data
    )
    context.store.append_event(entry, claim=changed, draft=draft)


# Running it


# LLM providers fail in many ways, and an answer that breaks the schema is worth asking for again.
LLM_RETRY = RetryPolicy(max_attempts=3, retry_on=Exception)
FIRST_STEPS = {JobReason.NEW_EMAIL: "load_emails", JobReason.STALE: "write_follow_up"}


def add_agent_steps(graph: StateGraph, then: str = END, more: Mapping[JobReason, str] = {}) -> None:
    """Add the agent's steps to a graph. `then` follows them, and `more` adds first steps for other kinds of job."""
    first = FIRST_STEPS | more
    for step in (load_emails, check_attachments, update_claim, apply_stage, save_drafts, finish, write_follow_up):
        graph.add_node(step.__name__, step)
    for step in (understand, propose, write):
        graph.add_node(step.__name__, step, retry_policy=LLM_RETRY)

    graph.add_conditional_edges(START, lambda state: first[state["job"].reason], sorted(set(first.values())))
    graph.add_conditional_edges(
        "load_emails", lambda state: "check_attachments" if state["emails"] else END, ["check_attachments", END]
    )
    graph.add_edge("check_attachments", "understand")
    graph.add_edge("understand", "update_claim")
    graph.add_edge("update_claim", "propose")
    graph.add_edge("propose", "apply_stage")
    graph.add_conditional_edges("apply_stage", choose_reply)
    graph.add_edge("write", "save_drafts")
    graph.add_edge("save_drafts", "finish")
    graph.add_edge("finish", then)
    graph.add_edge("write_follow_up", then)


def build_graph():
    """The agent alone: it drafts emails but sends nothing. `claims.approvals` adds sending."""
    graph = StateGraph(RunState, context_schema=AgentContext)
    add_agent_steps(graph)
    return graph.compile()


def email_job(claim: Claim, emails: Sequence[Email], now: datetime) -> Job:
    """All of one claim's new emails go to the same agent, oldest first."""
    ids = tuple(e.email_id for e in sorted(emails, key=lambda e: (e.sent_at, e.email_id)))
    return Job(
        key=f"{claim.claim_id}:{'+'.join(ids)}", claim_id=claim.claim_id, team_id=claim.team_id,
        reason=JobReason.NEW_EMAIL, email_ids=ids, created_at=now,
    )


def run_claim(context: AgentContext, job: Job) -> RunState:
    """Wake the agent for one claim, let it draft, and return what it did. Sends nothing."""
    with trace_run(job.claim_id, job.key, job.reason.value) as config:
        return build_graph().invoke({"job": job}, config, context=context)
