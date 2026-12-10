"""Turns shared models into API responses. No business rules: statuses come from the stale engine."""

from collections.abc import Iterable, Mapping

from claims.api.schemas import ClaimCard, ClaimDetail, DocumentLine, Findings, StageInfo, TimelineEntry
from claims.approvals import ClaimStep, DraftToApprove
from claims.knowledge.checklist import check_documents, load_requirements
from claims.models import (
    ActionKind,
    Assessment,
    Claim,
    ClaimBrief,
    Document,
    OpenItem,
    Stage,
    TimelineEvent,
    TimelineKind,
    User,
)
from claims.swarm.service import ClaimWork


def stage_info(stage: Stage) -> StageInfo:
    return StageInfo(key=stage, number=stage.number, label=stage.label)


def claim_card(claim: Claim, assessment: Assessment, users: Mapping[str, User]) -> ClaimCard:
    handler = users.get(claim.handler_id) if claim.handler_id else None
    return ClaimCard(
        claim_id=claim.claim_id,
        policyholder_name=claim.policyholder_name,
        handler_id=claim.handler_id,
        handler_name=handler.name if handler else None,
        stage=stage_info(claim.stage),
        waiting_on=claim.waiting_on,
        status=assessment.status,
        reasons=list(assessment.reasons),
        limit_business_days=assessment.limit_business_days,
        business_days_used=assessment.business_days_used,
        stale_at=assessment.stale_at,
        escalates_at=assessment.escalates_at,
        deadlines=sorted(assessment.deadlines, key=lambda deadline: deadline.due_on),
    )


def document_lines(claim: Claim, documents: Iterable[Document]) -> list[DocumentLine]:
    """Required documents first, then anything else that was received."""
    newest_first = sorted(documents, key=lambda document: document.received_at, reverse=True)
    known = load_requirements()["documents"]
    checked = check_documents(
        claim.circumstances, [{"type": d.type, "verification": d.verification.value} for d in newest_first]
    )
    required = {kind: status for status, kinds in checked.items() for kind in kinds}

    def line(kind: str, status: str, is_required: bool) -> DocumentLine:
        # The newest copy with this status explains it.
        copy = next((d for d in newest_first if d.type == kind and d.verification == status), None)
        return DocumentLine(
            type=kind,
            name=known[kind]["name"] if kind in known else kind.replace("_", " ").capitalize(),
            required=is_required,
            status=status,
            reason=copy.verification_reason if copy else None,
            received_at=copy.received_at if copy else None,
        )

    lines = [line(kind, required[kind], True) for kind in known if kind in required]
    extras: dict[str, str] = {}
    for document in newest_first:
        if document.type not in required:
            extras.setdefault(document.type, document.verification.value)
    return lines + [line(kind, status, False) for kind, status in extras.items()]


def _summary(event: TimelineEvent) -> str:
    """Say who was alerted, because the handler and manager can get the same alert."""
    alerted = {ActionKind.ALERT_HANDLER: "Handler alerted", ActionKind.ALERT_MANAGER: "Manager alerted"}
    who = alerted.get(event.data.get("action")) if event.kind is TimelineKind.ALERT else None
    return f"{who}: {event.summary}" if who else event.summary


def claim_detail(
    claim: Claim,
    assessment: Assessment,
    users: Mapping[str, User],
    documents: Iterable[Document],
    timeline: Iterable[TimelineEvent],
    brief: ClaimBrief | None,
    items: Iterable[OpenItem] = (),
    step: ClaimStep | None = None,
    pending: Iterable[DraftToApprove] = (),
    agent: ClaimWork = ClaimWork(),
) -> ClaimDetail:
    names = {contact.email: contact.name for contact in claim.contacts}
    names |= {user_id: user.name for user_id, user in users.items()}
    return ClaimDetail(
        card=claim_card(claim, assessment, users),
        closed_at=claim.closed_at,
        stage_entered_at=claim.stage_entered_at,
        clock_started_at=claim.clock_started_at,
        policy_number=claim.policy_number,
        loss_date=claim.loss_date,
        circumstances=sorted(claim.circumstances),
        contacts=list(claim.contacts),
        brief=brief.text if brief else None,
        open_items=[item for item in items if item.settled_at is None],
        documents=document_lines(claim, documents),
        timeline=[
            TimelineEntry(
                key=event.key,
                occurred_at=event.occurred_at,
                kind=event.kind,
                actor=names.get(event.actor, event.actor),
                summary=_summary(event),
            )
            for event in reversed(sorted(timeline, key=lambda event: event.occurred_at))
        ],
        findings=Findings(**{name: getattr(claim, name) for name in Findings.model_fields}),
        step=step,
        pending=list(pending),
        agent=agent.state,
        agent_error=agent.error,
    )
