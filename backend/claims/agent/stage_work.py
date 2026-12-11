"""The agent's work when a claim reaches a stage: acknowledge it, ask for documents, suggest a finding, write a letter.

Each job does one thing once. It records an event with its own key in `data["run"]`, which is how `next_job` knows
that the work was done.
"""

from decimal import Decimal

from langchain_core.runnables import RunnableLambda
from langgraph.graph import StateGraph

from claims.agent import templates
from claims.agent.memory import item_facts
from claims.agent.notes import split_notes
from claims.agent.steps import SUGGESTIONS, email_facts, suggest_finding, write_letter, write_requested_email
from claims.agent.workflow import (
    AGENT,
    LLM_RETRY,
    PENDING_DRAFTS,
    AgentContext,
    AgentRuntime,
    RunState,
    _document_facts,
    _gather,
    _load,
    _written_type,
    drafted_key,
    make_draft,
    record,
    save_draft,
)
from claims.data import ClaimDetail
from claims.knowledge.checklist import check_documents
from claims.knowledge.search import search
from claims.models import (
    Claim,
    Contact,
    Direction,
    Document,
    DraftStatus,
    EmailDraft,
    EmailType,
    Job,
    JobReason,
    MoveProposal,
    Stage,
    TimelineEvent,
    TimelineKind,
    WaitingOn,
)
from claims.rules import letter_due, letter_needs, move_claim

ACKNOWLEDGEMENT_TEMPLATE = "acknowledgement"
NEEDS_LLM = frozenset({JobReason.NEW_EMAIL, JobReason.SUGGESTION, JobReason.LETTER, JobReason.REQUESTED_DRAFT})
FINDING = {
    Stage.COVERAGE: lambda claim: claim.coverage_confirmed if claim.policy_active_on_loss_date is not False else False,
    Stage.INVESTIGATION: lambda claim: claim.liability_finding,
    Stage.EVALUATION: lambda claim: claim.recommended_amount,
}


def next_job(context: AgentContext, claim_id: str, *, again: bool = False) -> Job | None:
    """What the agent should do on this claim now, apart from reading email. None if it has done it.

    `again` repeats work a person wasn't happy with.
    """
    detail = context.store.get_claim(claim_id)
    claim = detail.claim
    if claim.closed_at or (reason := _work_for(detail)) is None:
        return None
    base = _key_base(detail, reason)
    tries = len({run for e in detail.timeline if (run := str(e.data.get("run", ""))).startswith(base)})
    if tries and not again:
        return None
    return Job(
        key=f"{base}{tries + 1}", claim_id=claim_id, team_id=claim.team_id, reason=reason,
        created_at=context.clock.now(),
    )


def _key_base(detail: ClaimDetail, reason: JobReason) -> str:
    """The same until the claim changes stage, or for a letter, until what it must say changes."""
    # Counts, not times, because the demo's clock stands still while several things happen.
    moves = sum(e.kind is TimelineKind.STAGE_MOVED for e in detail.timeline)
    decisions = sum("letter_facts" in e.data for e in detail.timeline) if reason is JobReason.LETTER else 0
    return f"{detail.claim.claim_id}:{reason}:{detail.claim.stage}:{moves}.{decisions}:"


def is_current_letter(detail: ClaimDetail, draft: EmailDraft) -> bool:
    """False once the decision, the amount, the reason or the stage has changed since this letter was written."""
    run = next((e.data["run"] for e in detail.timeline if e.key == drafted_key(draft.draft_id)), "")
    return draft.type is letter_due(detail.claim) and run.startswith(_key_base(detail, JobReason.LETTER))


def _work_for(detail: ClaimDetail) -> JobReason | None:
    claim = detail.claim
    if claim.stage is Stage.ACKNOWLEDGED and claim.handler_id and not claim.acknowledged_at:
        return JobReason.ACKNOWLEDGEMENT
    if claim.stage is Stage.DOCUMENTS and _came_from_coverage(detail) and not _wrote_since_entry(detail):
        return JobReason.DOCUMENT_REQUEST
    if claim.stage in FINDING and FINDING[claim.stage](claim) is None:
        return JobReason.SUGGESTION
    if letter_due(claim) and not letter_needs(claim):
        return JobReason.LETTER
    return None


# Steps


def acknowledge(state: RunState, runtime: AgentRuntime) -> dict:
    context = runtime.context
    detail = _load(state, context)
    contact = claimant(detail.claim)
    if not contact or not detail.handler:
        return {"draft_ids": []}
    subject, body = templates.acknowledgement(contact, detail.claim.claim_id, detail.handler.name)
    draft = make_draft(
        context, detail.claim, state["job"].key, EmailType.OTHER, contact.email, subject, body,
        template_id=ACKNOWLEDGEMENT_TEMPLATE, reply_to=None, reading=None,
    )
    save_draft(context, detail.claim, draft, state["job"], [])
    return {"draft_ids": [draft.draft_id]}


def request_documents(state: RunState, runtime: AgentRuntime) -> dict:
    """Ask for what is missing. If everything is already here and verified, the stage is finished."""
    context, job = runtime.context, state["job"]
    detail = _load(state, context)
    claim, now = detail.claim, context.clock.now()
    if documents_complete(claim, detail.documents):
        proposal = MoveProposal(
            to_stage=Stage.INVESTIGATION, evidence="Every required document is already verified.", confidence=1
        )
        record(
            context, claim, f"{job.key}:stage", now, TimelineKind.STAGE_MOVED, AGENT,
            f"Moved to {Stage.INVESTIGATION.label}",
            changed=move_claim(claim, proposal, detail.documents, now, context.config),
            data={"run": job.key, "from": claim.stage.value, "to": proposal.to_stage.value, "evidence": proposal.evidence},
        )
        return {"draft_ids": []}
    contact = claimant(claim)
    facts = _gather(context, detail, "documents still needed")
    draft = contact and (facts["send"] or facts["resend"]) and make_draft(
        context, claim, job.key, EmailType.DOCUMENT_REMINDER, contact.email,
        *templates.document_reminder(contact, facts, is_reply=False),
        template_id=templates.TEMPLATE_IDS[EmailType.DOCUMENT_REMINDER], reply_to=None, reading=None,
    )
    if not draft:
        return {"draft_ids": []}
    save_draft(context, claim, draft, job, [])
    return {"draft_ids": [draft.draft_id]}


def suggest(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step. Records an answer for the handler to accept or change. It changes nothing on the claim."""
    context, job = runtime.context, state["job"]
    detail = _load(state, context)
    claim = detail.claim
    if claim.stage not in SUGGESTIONS:
        return {"draft_ids": []}
    question = f"{SUGGESTIONS[claim.stage][1]} {', '.join(sorted(claim.circumstances)).replace('_', ' ')}"
    found = suggest_finding(
        context.llm, claim=claim, brief=detail.brief.text if detail.brief else "",
        open_items=item_facts(context.store.list_items(claim.claim_id)), documents=_document_facts(detail),
        passages=_find_passages(context, question),
    )
    record(
        context, claim, f"{job.key}:suggested", context.clock.now(), TimelineKind.NOTE, AGENT,
        f"Suggested a finding for {claim.stage.label.lower()}",
        data={"run": job.key, "suggestion": found.model_dump(mode="json")},
    )
    return {"draft_ids": []}


def write_official_letter(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step. Code decides the outcome, the amount and who approves. The LLM only words it."""
    context, job = runtime.context, state["job"]
    detail = _load(state, context)
    claim, contact = detail.claim, claimant(detail.claim)
    kind = letter_due(claim)
    if kind is None or letter_needs(claim) or contact is None:
        return {"draft_ids": []}
    amount = None if kind is EmailType.DENIAL else format_amount(claim.approved_amount)
    passages = _find_passages(context, f"{kind.replace('_', ' ')} decision, payment and how to appeal")
    letter = write_letter(
        context.llm, claim=claim, kind=kind, amount=amount, recipient=contact.name,
        handler=detail.handler.name if detail.handler else None, passages=passages,
    )
    body, left_in = split_notes(letter.body)
    notes = [*letter.notes_for_handler, *left_in]
    if amount and amount not in body:
        notes.append(f"The letter doesn't give the approved amount, {amount}.")
    subject = "Final letter for your claim" if claim.stage is Stage.FINAL else "Decision on your claim"
    draft = make_draft(
        context, claim, job.key, kind, contact.email, subject, body, template_id=None, reply_to=None, reading=None,
        notes=notes, is_letter=True,
    )
    replace_letters(context, claim, keep=draft.draft_id)
    save_draft(context, claim, draft, job, [], passages)
    return {"draft_ids": [draft.draft_id]}


def write_requested(state: RunState, runtime: AgentRuntime) -> dict:
    """LLM step. A person asked for an email: search the policies, then draft it for them to edit and send."""
    context, job = runtime.context, state["job"]
    detail = _load(state, context)
    claim = detail.claim
    request = next((e for e in detail.timeline if e.key == requested_key(job.key)), None)
    if request is None or claim.closed_at:
        return {"draft_ids": []}
    to_address, instruction = request.data["to_address"], request.data.get("instruction") or ""
    contact = next((c for c in claim.contacts if c.email.casefold() == to_address.casefold()), None)
    if contact is None:
        return {"draft_ids": []}
    latest = next(
        (e for e in reversed(detail.emails)
         if e.direction is Direction.INBOUND and e.from_address.casefold() == to_address.casefold()),
        None,
    )
    question = instruction or f"What happens next for a claim at the {claim.stage.label.lower()} stage?"
    # As a named step, the passages it finds show up in the trace.
    gather = RunnableLambda(lambda text: _gather(context, detail, text), name="policy search")
    facts = gather.invoke(question)
    reply = write_requested_email(
        context.llm, claim=claim, brief=detail.brief.text if detail.brief else "",
        open_items=item_facts(context.store.list_items(claim.claim_id)),
        latest_email=email_facts(latest) if latest else None, request=instruction, recipient=contact.name,
        handler=detail.handler.name if detail.handler else None, facts=facts,
    )
    body, left_in = split_notes(reply.body)
    subject = request.data.get("subject") or "Your claim"
    draft = make_draft(
        context, claim, job.key, _written_type(reply.type), contact.email, subject, body, template_id=None,
        reply_to=None, reading=None, notes=[*reply.notes_for_handler, *left_in],
    )
    if draft is None:
        return {"draft_ids": []}
    # Asking again replaces the last requested draft that nobody has sent.
    for old in context.store.list_drafts(claim.claim_id):
        if old.status in PENDING_DRAFTS and old.draft_id.startswith(f"DRF:{claim.claim_id}:{JobReason.REQUESTED_DRAFT}:"):
            context.store.save_draft(old.evolve(status=DraftStatus.OUTDATED))
    save_draft(context, claim, draft, job, [], facts["passages"])
    return {"draft_ids": [draft.draft_id]}


def requested_key(job_key: str) -> str:
    """The timeline event that holds what a person asked the agent to write."""
    return f"{job_key}:requested"


def add_stage_work(graph: StateGraph, then: str) -> dict[JobReason, str]:
    """Add these steps to a graph. Returns the first step for each kind of job."""
    for step, retry in (
        (acknowledge, None), (request_documents, None), (suggest, LLM_RETRY), (write_official_letter, LLM_RETRY),
        (write_requested, LLM_RETRY),
    ):
        graph.add_node(step.__name__, step, retry_policy=retry)
        graph.add_edge(step.__name__, then)
    return {
        JobReason.ACKNOWLEDGEMENT: "acknowledge",
        JobReason.DOCUMENT_REQUEST: "request_documents",
        JobReason.SUGGESTION: "suggest",
        JobReason.LETTER: "write_official_letter",
        JobReason.HANDLER_EMAIL: then,
        JobReason.REQUESTED_DRAFT: "write_requested",
    }


# Helpers


def claimant(claim: Claim) -> Contact | None:
    return next((c for c in claim.contacts if c.party is WaitingOn.CLAIMANT), None)


def documents_complete(claim: Claim, documents: tuple[Document, ...]) -> bool:
    status = check_documents(claim.circumstances, [{"type": d.type, "verification": d.verification} for d in documents])
    return not (status["missing"] or status["pending"] or status["rejected"])


def format_amount(amount: Decimal) -> str:
    return f"${amount:,.0f}" if amount == amount.to_integral_value() else f"${amount:,.2f}"


def pending_letters(context: AgentContext, claim: Claim) -> list[EmailDraft]:
    return [d for d in context.store.list_drafts(claim.claim_id) if d.is_letter and d.status in PENDING_DRAFTS]


def replace_letters(context: AgentContext, claim: Claim, keep: str | None = None) -> None:
    """A changed decision must not leave the old letter waiting for approval."""
    for draft in pending_letters(context, claim):
        if draft.draft_id != keep:
            context.store.save_draft(draft.evolve(status=DraftStatus.OUTDATED))


def latest_suggestion(detail: ClaimDetail) -> dict | None:
    """The agent's answer for the claim's current stage."""
    found = [e.data["suggestion"] for e in since_last_move(detail) if "suggestion" in e.data]
    return found[-1] if found else None


def since_last_move(detail: ClaimDetail) -> list[TimelineEvent]:
    """What happened in the current stage, oldest first."""
    moves = [place for place, e in enumerate(detail.timeline) if e.kind is TimelineKind.STAGE_MOVED]
    return list(detail.timeline[moves[-1] + 1 if moves else 0:])


def _find_passages(context: AgentContext, question: str) -> list[dict]:
    # As a named step, the passages it finds show up in the trace.
    found = RunnableLambda(lambda text: {"passages": search(context.policies, text)}, name="policy search")
    return found.invoke(question)["passages"]


def _came_from_coverage(detail: ClaimDetail) -> bool:
    """Not when a later stage sent the claim back, because then the handler asks for what they need."""
    moves = [e for e in detail.timeline if e.kind is TimelineKind.STAGE_MOVED]
    return bool(moves) and moves[-1].data.get("from") == Stage.COVERAGE


def _wrote_since_entry(detail: ClaimDetail) -> bool:
    return any(
        e.kind is TimelineKind.EMAIL_SENT and e.data.get("email_type") != EmailType.RECEIPT
        for e in since_last_move(detail)
    )
