"""Lists the claims that need an agent now. Plain code, no LLM."""

from collections import defaultdict

from claims.agent import email_job, find_claim_id
from claims.agent.workflow import AgentContext
from claims.models import ActionKind, Claim, ClaimStatus, Email, Job, JobReason
from claims.rules import assess, is_business_day, local_date

URGENT = frozenset({ClaimStatus.STALE, ClaimStatus.ESCALATED})


def email_jobs(context: AgentContext, team_id: str) -> tuple[list[Job], list[Email]]:
    """One job for each claim with new email, and the emails that match no claim on this team."""
    claims = {s.claim.claim_id: s.claim for s in context.store.list_claims(team_id)}
    by_claim: defaultdict[str, list[Email]] = defaultdict(list)
    unmatched = []
    for email in context.store.list_new_emails():
        # Set only when a person filed the email. Otherwise the claim ID in its text decides.
        claim_id = email.claim_id or find_claim_id(email)
        if claim_id in claims:
            by_claim[claim_id].append(email)
        else:
            unmatched.append(email)

    now = context.clock.now()
    auto_send = context.store.get_team(team_id).auto_send_enabled

    def is_urgent(claim: Claim) -> bool:
        return assess(claim, now, context.config, auto_send_enabled=auto_send).status in URGENT

    jobs = [
        email_job(claims[claim_id], emails, now).evolve(urgent=is_urgent(claims[claim_id]))
        for claim_id, emails in by_claim.items()
    ]
    return jobs, unmatched


def follow_up_jobs(context: AgentContext, team_id: str) -> list[Job]:
    """One job for each claim whose claimant or third party went quiet. None on weekends and holidays."""
    now = context.clock.now()
    if not is_business_day(local_date(now, context.config), context.config):
        return []
    auto_send = context.store.get_team(team_id).auto_send_enabled
    return [
        Job(
            key=f"{claim.claim_id}:{action.key}", claim_id=claim.claim_id, team_id=team_id, reason=JobReason.STALE,
            created_at=now,
        )
        for claim in (s.claim for s in context.store.list_claims(team_id))
        for action in assess(claim, now, context.config, auto_send_enabled=auto_send).actions
        if action.kind is ActionKind.SEND_FOLLOW_UP
    ]
