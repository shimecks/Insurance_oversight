import pytest
from rules_helpers import at

from claims.models import EmailReading, EmailRoute, EmailType, SensitiveTopic, Stage
from claims.rules import AUTOMATIC_TYPES, route_email

NOW = at("2026-03-04 09:00")
PLAIN = EmailReading(sensitive_topics=frozenset(), is_automated=False, unsure=False)
EARLY_STAGES = ["submitted", "acknowledged", "coverage", "documents", "investigation", "damage", "evaluation"]
LATE_STAGES = ["decision", "appeal_filing", "appeal_resolution", "final"]


@pytest.fixture
def route(config, team, make_claim):
    def run(email_type, *, claim=None, reply_to=PLAIN, to="sam@example.com", template="same", auto_send=True):
        return route_email(
            email_type=EmailType(email_type),
            to_address=to,
            template_id=email_type if template == "same" else template,
            claim=claim or make_claim(stage="documents"),
            team=team.evolve(auto_send_enabled=auto_send),
            reply_to=reply_to,
            now=NOW,
            config=config,
        )

    return run


def test_every_stage_is_covered():
    assert set(EARLY_STAGES + LATE_STAGES) == set(Stage)


@pytest.mark.parametrize("stage", EARLY_STAGES)
@pytest.mark.parametrize("email_type", sorted(AUTOMATIC_TYPES))
def test_routine_emails_send_alone(route, make_claim, email_type, stage):
    assert route(email_type, claim=make_claim(stage=stage)).route is EmailRoute.SEND


@pytest.mark.parametrize(("email_type", "expected"), [
    ("approval", EmailRoute.HANDLER),
    ("other", EmailRoute.HANDLER),
    ("denial", EmailRoute.HANDLER_THEN_MANAGER),
    ("partial_approval", EmailRoute.HANDLER_THEN_MANAGER),
    ("appeal", EmailRoute.HANDLER_THEN_MANAGER),
])
def test_sensitive_emails_need_approval(route, email_type, expected):
    assert route(email_type).route is expected


@pytest.mark.parametrize("stage", LATE_STAGES)
@pytest.mark.parametrize("email_type", sorted(AUTOMATIC_TYPES))
def test_nothing_sends_alone_in_stages_8_to_10(route, make_claim, email_type, stage):
    result = route(email_type, claim=make_claim(stage=stage)).route
    assert result is (EmailRoute.HANDLER_THEN_MANAGER if stage.startswith("appeal") else EmailRoute.HANDLER)


@pytest.mark.parametrize("stage", ["decision", "final"])
@pytest.mark.parametrize("decision", ["denied", "partially_approved"])
def test_a_mislabelled_denial_still_reaches_the_manager(route, make_claim, stage, decision):
    claim = make_claim(stage=stage, decision=decision)
    assert route("other", claim=claim).route is EmailRoute.HANDLER_THEN_MANAGER


@pytest.mark.parametrize("closed_at", [None, NOW])
def test_a_reply_to_a_late_appeal_needs_both_approvals(route, make_claim, closed_at):
    claim = make_claim(stage="final", decision="denied", appeal_filed_at=NOW, closed_at=closed_at)
    assert route("appeal", claim=claim).route is EmailRoute.HANDLER_THEN_MANAGER


def test_an_approval_needs_only_the_handler(route, make_claim):
    claim = make_claim(stage="final", decision="approved")
    assert route("approval", claim=claim).route is EmailRoute.HANDLER


def test_the_letter_after_a_successful_appeal_still_needs_both_approvals(route, make_claim):
    claim = make_claim(stage="final", decision="denied", appeal_outcome="overturned", approved_amount=900)
    assert route("approval", claim=claim).route is EmailRoute.HANDLER_THEN_MANAGER


@pytest.mark.parametrize("topic", list(SensitiveTopic))
def test_a_sensitive_email_gets_a_receipt_but_not_an_automatic_reply(route, topic):
    reading = PLAIN.evolve(sensitive_topics={topic})
    assert route("receipt", reply_to=reading).route is EmailRoute.SEND
    result = route("document_reminder", reply_to=reading)
    assert result.route is EmailRoute.HANDLER
    assert topic in result.reasons[0]


def test_an_unsure_reading_goes_to_the_handler(route):
    assert route("document_reminder", reply_to=PLAIN.evolve(unsure=True)).route is EmailRoute.HANDLER


@pytest.mark.parametrize("email_type", list(EmailType))
def test_automated_emails_get_no_reply(route, email_type):
    assert route(email_type, reply_to=PLAIN.evolve(is_automated=True)).route is EmailRoute.DO_NOT_SEND


@pytest.mark.parametrize("email_type", ["document_reminder", "follow_up"])
def test_an_email_that_is_not_a_reply_can_send_alone(route, email_type):
    assert route(email_type, reply_to=None).route is EmailRoute.SEND


def test_a_receipt_needs_a_reading_of_the_email(route):
    assert route("receipt", reply_to=None).route is EmailRoute.HANDLER


@pytest.mark.parametrize("email_type", sorted(AUTOMATIC_TYPES))
def test_each_condition_for_sending_alone(route, email_type):
    assert route(email_type, template=None).route is EmailRoute.HANDLER
    assert route(email_type, template="made_up").route is EmailRoute.HANDLER
    assert route(email_type, to="stranger@example.com").route is EmailRoute.HANDLER
    assert route(email_type, to="new@example.com").route is EmailRoute.HANDLER  # on the claim, not verified
    assert route(email_type, auto_send=False).route is EmailRoute.HANDLER


def test_email_addresses_ignore_case(route):
    assert route("receipt", to="Sam@Example.com").route is EmailRoute.SEND


@pytest.mark.parametrize(("last", "expected"), [
    ("2026-03-04 00:00", EmailRoute.DO_NOT_SEND),
    ("2026-03-03 23:59", EmailRoute.SEND),
])
def test_one_receipt_per_claim_per_day(route, make_claim, last, expected):
    claim = make_claim(last_receipt_at=at(last))
    assert route("receipt", claim=claim).route is expected
    assert route("document_reminder", claim=claim).route is EmailRoute.SEND


@pytest.mark.parametrize(("count", "expected"), [(2, EmailRoute.SEND), (3, EmailRoute.HANDLER)])
def test_the_fourth_follow_up_needs_the_handler(route, make_claim, count, expected):
    claim = make_claim(stage="documents", waiting_on="claimant", unanswered_follow_ups=count)
    assert route("follow_up", claim=claim, reply_to=None).route is expected


def test_the_wrong_team_is_an_error(route, make_claim):
    with pytest.raises(ValueError, match="another team"):
        route("receipt", claim=make_claim(team_id="team-2"))
