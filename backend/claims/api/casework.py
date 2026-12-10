"""Turns a request about one claim into the desk's action."""

from claims.api import schemas as s
from claims.approvals import ClaimDesk
from claims.models import DraftStatus


def do_action(desk: ClaimDesk, claim_id: str, user_id: str, action: s.ClaimAction) -> DraftStatus | None:
    """Returns the email's status when the action was to write one."""
    given = action.model_dump(exclude={"action"})
    match action:
        case s.WriteEmail():
            return desk.write_email(claim_id, user_id, **given).status
        case s.Assign():
            desk.assign(claim_id, user_id, **given)
        case s.RecordDetails():
            desk.record_details(claim_id, user_id, **given)
        case s.RecordCoverage():
            desk.record_coverage(claim_id, user_id, **given)
        case s.RecordLiability():
            desk.record_liability(claim_id, user_id, **given)
        case s.RecordAmount():
            desk.record_amount(claim_id, user_id, **given)
        case s.RecordDecision():
            desk.record_decision(claim_id, user_id, **given)
        case s.RecordLetterFacts():
            desk.record_letter_facts(claim_id, user_id, **given)
        case s.RecommendAppeal():
            desk.recommend_appeal(claim_id, user_id, **given)
        case s.DecideAppeal():
            desk.decide_appeal(claim_id, user_id, **given)
        case s.MoveStage():
            desk.move(claim_id, user_id, **given)
        case s.CloseClaim():
            desk.close(claim_id, user_id)
        case s.LogNote():
            desk.log_note(claim_id, user_id, **given)
    return None
