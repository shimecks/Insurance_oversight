"""What is waiting for a handler or the manager."""

from pydantic import AwareDatetime

from claims.agent.workflow import drafted_key
from claims.approvals.steps import ClaimStep, StepContext, next_step
from claims.data import ClaimDetail
from claims.models import (
    ClaimId,
    Document,
    DraftStatus,
    Email,
    EmailDraft,
    Model,
    MoveRoute,
    Role,
    Stage,
    TimelineEvent,
    TimelineKind,
    User,
    Verification,
)

PROPOSED = {MoveRoute.HANDLER_CONFIRMS.value, MoveRoute.HUMAN_REVIEW.value}


class PolicyPassage(Model):
    """A passage from the policy documents that the agent searched before writing a draft."""

    source: str  # the policy document's file name
    section: str
    text: str
    score: float | None = None  # higher is a closer match


class DraftToApprove(Model):
    draft: EmailDraft
    policyholder_name: str
    handler_name: str | None
    answers: tuple[Email, ...]  # the emails it replies to, oldest first
    notes: tuple[str, ...]  # why the manager sent it back, oldest first
    moved_since: bool = False  # the claim changed stage after this was written, so it may no longer fit
    passages: tuple[PolicyPassage, ...] = ()  # what the agent read in the policies before writing it, closest first


class MoveToConfirm(Model):
    """A stage move the agent proposed but may not make."""

    proposal_key: str
    claim_id: ClaimId
    policyholder_name: str
    from_stage: Stage
    to_stage: Stage
    evidence: str
    confidence: float
    proposed_at: AwareDatetime


class DocumentToCheck(Model):
    policyholder_name: str
    document: Document


class Queue(Model):
    drafts: tuple[DraftToApprove, ...]
    moves: tuple[MoveToConfirm, ...] = ()
    documents: tuple[DocumentToCheck, ...] = ()
    steps: tuple[ClaimStep, ...] = ()  # what only this person can do to move a claim on


def read_queue(context: StepContext, user: User) -> Queue:
    """The manager sees what needs them on any claim. A handler sees everything waiting on their claims."""
    store = context.store
    if user.role is Role.MANAGER:
        drafts = [d for d in store.list_drafts(team_id=user.team_id) if d.status is DraftStatus.AWAITING_MANAGER]
        claims = [store.get_claim(s.claim.claim_id) for s in store.list_claims(user.team_id) if not s.claim.closed_at]
        return Queue(
            drafts=[draft_to_approve(store.get_claim(draft.claim_id), draft) for draft in drafts],
            steps=_steps(context, claims, Role.MANAGER),
        )

    mine = [
        store.get_claim(summary.claim.claim_id)
        for summary in store.list_claims(user.team_id)
        if summary.claim.handler_id in (user.user_id, None) and summary.claim.closed_at is None
    ]
    by_claim = {detail.claim.claim_id: detail for detail in mine}
    waiting = [d for d in store.list_drafts(team_id=user.team_id) if d.status is DraftStatus.AWAITING_HANDLER]
    return Queue(
        drafts=[draft_to_approve(by_claim[d.claim_id], d) for d in waiting if d.claim_id in by_claim],
        moves=[move for detail in mine if (move := open_move(detail))],
        documents=[
            DocumentToCheck(policyholder_name=detail.claim.policyholder_name, document=document)
            for detail in mine
            for document in detail.documents
            if document.verification is Verification.PENDING
        ],
        steps=_steps(context, mine, Role.HANDLER),
    )


def _steps(context: StepContext, claims: list[ClaimDetail], owner: Role) -> list[ClaimStep]:
    """A move the agent already proposed is left out, because it has its own place in the queue."""
    found = [(detail, next_step(context, detail)) for detail in claims]
    return [
        step for detail, step in found
        if step and step.ready and step.owner is owner and not (step.kind == "move" and open_move(detail))
    ]


def open_move(detail: ClaimDetail) -> MoveToConfirm | None:
    """The latest proposal, unless someone decided on it or the claim has moved since."""
    decided = {e.data.get("proposal_key") for e in detail.timeline}
    for event in reversed(detail.timeline):
        if event.kind is TimelineKind.STAGE_MOVED:
            return None
        if event.data.get("route") in PROPOSED and "to" in event.data:
            return None if event.key in decided else _move(detail, event)
    return None


def _move(detail: ClaimDetail, event: TimelineEvent) -> MoveToConfirm:
    return MoveToConfirm(
        proposal_key=event.key, claim_id=event.claim_id, policyholder_name=detail.claim.policyholder_name,
        from_stage=event.data["from"], to_stage=event.data["to"], evidence=event.data["evidence"],
        confidence=event.data["confidence"], proposed_at=event.occurred_at,
    )


def draft_to_approve(detail: ClaimDetail, draft: EmailDraft) -> DraftToApprove:
    about = [e for e in detail.timeline if e.data.get("draft_id") == draft.draft_id]
    written = next((place for place, e in enumerate(detail.timeline) if e.key == drafted_key(draft.draft_id)), None)
    answers = detail.timeline[written].data["answers"] if written is not None else []
    return DraftToApprove(
        draft=draft,
        policyholder_name=detail.claim.policyholder_name,
        handler_name=detail.handler.name if detail.handler else None,
        answers=[email for email in detail.emails if email.email_id in answers],
        notes=[e.data["note"] for e in about if e.kind is TimelineKind.APPROVAL and e.data.get("note")],
        moved_since=written is not None
        and any(e.kind is TimelineKind.STAGE_MOVED for e in detail.timeline[written + 1:]),
        passages=detail.timeline[written].data.get("passages", []) if written is not None else [],
    )
