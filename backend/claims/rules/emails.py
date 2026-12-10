"""Who must approve an outgoing email. Code decides this, not the LLM."""

from datetime import datetime

from claims.models import Claim, Decision, EmailReading, EmailRoute, EmailRuling, EmailType, Stage, Team
from claims.rules.calendar import local_date
from claims.rules.config import AUTOMATIC_TYPES, RulesConfig
from claims.rules.deadlines import APPEAL_STAGES
from claims.rules.stale import APPROVAL_STAGES

# A reply to a late appeal is an appeal email too, even after the claim has closed.
MANAGER_TYPES = frozenset({EmailType.DENIAL, EmailType.PARTIAL_APPROVAL, EmailType.APPEAL})


def route_email(
    *,
    email_type: EmailType,
    to_address: str,
    template_id: str | None,
    claim: Claim,
    team: Team,
    reply_to: EmailReading | None,
    now: datetime,
    config: RulesConfig,
) -> EmailRuling:
    """Decide what must happen before an email is sent. Call it again just before sending.

    `reply_to` is the reading of the email being answered, or None if this isn't a reply.
    """
    if team.team_id != claim.team_id:
        raise ValueError(f"{claim.claim_id} belongs to another team")

    if reply_to and reply_to.is_automated:
        return _ruling(EmailRoute.DO_NOT_SEND, "We don't reply to automated emails")
    if email_type is EmailType.RECEIPT and claim.last_receipt_at:
        if local_date(claim.last_receipt_at, config) == local_date(now, config):
            return _ruling(EmailRoute.DO_NOT_SEND, "This claim already had a receipt today")

    if reasons := _manager_reasons(email_type, claim):
        return _ruling(EmailRoute.HANDLER_THEN_MANAGER, *reasons)
    if reasons := _handler_reasons(email_type, to_address, template_id, claim, team, reply_to, config):
        return _ruling(EmailRoute.HANDLER, *reasons)
    return _ruling(EmailRoute.SEND, "Routine email from an approved template")


def _ruling(route: EmailRoute, *reasons: str) -> EmailRuling:
    return EmailRuling(route=route, reasons=reasons)


def _manager_reasons(email_type: EmailType, claim: Claim) -> list[str]:
    reasons = []
    if email_type in MANAGER_TYPES:
        reasons.append(f"The manager approves every {email_type.replace('_', ' ')} email")
    if claim.stage in APPEAL_STAGES:
        reasons.append("The claim is in the appeal stage")
    # An LLM picks the type, so a denial letter could arrive labelled as something else.
    if (
        claim.stage in {Stage.DECISION, Stage.FINAL}
        and claim.decision in {Decision.DENIED, Decision.PARTIALLY_APPROVED}
        and email_type not in AUTOMATIC_TYPES
    ):
        reasons.append("The claim was denied or partially approved, so this email may say so")
    return reasons


def _handler_reasons(
    email_type: EmailType,
    to_address: str,
    template_id: str | None,
    claim: Claim,
    team: Team,
    reply_to: EmailReading | None,
    config: RulesConfig,
) -> list[str]:
    if email_type not in AUTOMATIC_TYPES:
        return ["This type of email always needs the handler"]

    reasons = []
    if template_id not in config.automatic_templates.get(email_type, ()):
        reasons.append("It does not use an approved template")
    if claim.stage in APPROVAL_STAGES:
        reasons.append("Every email in stages 8, 9 and 10 needs approval")
    if not any(c.verified and c.email.casefold() == to_address.strip().casefold() for c in claim.contacts):
        reasons.append("The recipient is not a verified contact on the claim")
    if not team.auto_send_enabled:
        reasons.append("Automatic sending is off for this team")
    if email_type is EmailType.FOLLOW_UP and claim.unanswered_follow_ups >= config.max_automatic_follow_ups:
        reasons.append(f"{claim.unanswered_follow_ups} automatic follow-ups already went unanswered")

    if email_type is EmailType.RECEIPT:
        # A plain receipt can answer a sensitive email, but we must know it isn't an automated one.
        if reply_to is None:
            reasons.append("There is no reading of the email this receipt is for")
    elif reply_to:
        if reply_to.sensitive_topics:
            reasons.append(f"The incoming email mentions: {', '.join(sorted(reply_to.sensitive_topics))}")
        if reply_to.unsure:
            reasons.append("The system is unsure what the incoming email means")
    return reasons
