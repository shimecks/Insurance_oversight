"""Which official letter a claim needs now."""

from claims.models import AppealOutcome, Claim, Decision, EmailType, Stage

LETTER_TYPES = {
    Decision.APPROVED: EmailType.APPROVAL,
    Decision.DENIED: EmailType.DENIAL,
    Decision.PARTIALLY_APPROVED: EmailType.PARTIAL_APPROVAL,
}


def final_outcome(claim: Claim) -> Decision | None:
    """How the claim ends. `decision` keeps the first answer, so a successful appeal changes it only here."""
    return Decision.APPROVED if claim.appeal_outcome is AppealOutcome.OVERTURNED else claim.decision


def letter_due(claim: Claim) -> EmailType | None:
    """The decision letter in stage 8, or the final letter in stage 10. None if it was sent or nothing is decided."""
    if claim.closed_at:
        return None
    if claim.stage is Stage.DECISION and claim.decision_confirmed_by and not claim.decision_letter_sent_at:
        return LETTER_TYPES.get(claim.decision)
    if claim.stage is Stage.FINAL and not claim.final_letter_sent_at:
        return LETTER_TYPES.get(final_outcome(claim))
    return None


def letter_needs(claim: Claim) -> tuple[str, ...]:
    """What a person must record before the letter that is due can be written. Never filled from `recommended_amount`."""
    due = letter_due(claim)
    missing = []
    if due in (EmailType.APPROVAL, EmailType.PARTIAL_APPROVAL) and claim.approved_amount is None:
        missing.append("approved_amount")
    if due in (EmailType.DENIAL, EmailType.PARTIAL_APPROVAL) and not claim.decision_reason:
        missing.append("decision_reason")
    return tuple(missing)
