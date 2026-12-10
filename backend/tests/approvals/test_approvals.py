"""Sending and approvals on the sample inbox, with scripted LLM answers and a simulated mailer."""

import pytest

from claims.agent import email_job, find_claim_id
from claims.agent.stage_work import next_job
from claims.agent.workflow import record
from claims.approvals import (
    ClaimBusy,
    ClaimDesk,
    DeskContext,
    NotAllowed,
    SimulatedMailer,
    next_step,
    open_checkpointer,
    read_queue,
)
from claims.approvals.queues import open_move
from claims.approvals.send import send_draft
from claims.data import TEAM_ID
from claims.models import (
    Decision,
    Direction,
    DraftStatus,
    EmailRoute,
    EmailType,
    Job,
    JobReason,
    Stage,
    TimelineKind,
    WaitingOn,
)
from claims.rules import MoveNotAllowed
from claims.swarm.locks import InProcessClaimLock

APPEAL = {"appeals_decision": True, "sensitive_topics": ["coverage"]}
QUESTION = {"other_questions": ["Is there any update?"]}


@pytest.fixture
def make_desk(context, tmp_path):
    """Each call opens the saved runs again, as a restarted program would."""
    opened = []

    def make():
        saver = open_checkpointer(tmp_path / "runs.db")
        opened.append(saver)
        full = DeskContext(**{n: getattr(context, n) for n in ("store", "llm", "policies", "clock", "config")},
                           mailer=SimulatedMailer(context.store))
        return ClaimDesk(full, saver, InProcessClaimLock())

    yield make
    for saver in opened:
        saver.conn.close()


@pytest.fixture
def desk(make_desk):
    return make_desk()


@pytest.fixture
def manager(context):
    return context.store.get_team(TEAM_ID).manager_id


def run(desk, *ids, **reading):
    """Run the agent on a claim's emails. Returns the claim ID and its drafts by type."""
    store = desk.context.store
    emails = [e for e in store.list_new_emails() if e.email_id in ids]
    for email in emails:
        desk.context.llm.readings[email.body] = reading
    claim_id = find_claim_id(emails[0])
    result = desk.run(email_job(store.get_claim(claim_id).claim, emails, desk.context.clock.now()))
    return claim_id, {d.type: d for d in map(store.get_draft, result["draft_ids"])}


def sent(desk, claim_id):
    return [e for e in desk.context.store.get_claim(claim_id).emails if e.email_id.startswith("SENT:")]


def handler_of(desk, claim_id):
    return desk.context.store.get_claim(claim_id).claim.handler_id


def test_a_routine_answer_sends_alone(desk):
    claim_id, drafts = run(desk, "EML-90004", asks_what_is_needed=True)
    [email] = sent(desk, claim_id)
    assert email.is_automated and email.direction is Direction.OUTBOUND
    assert drafts[EmailType.DOCUMENT_REMINDER].status is DraftStatus.SENT
    detail = desk.context.store.get_claim(claim_id)
    assert detail.claim.waiting_on is WaitingOn.CLAIMANT
    assert detail.timeline[-1].data["answers_email_id"] == "EML-90004"


def test_a_receipt_sends_alone_while_the_reply_waits(desk):
    claim_id, drafts = run(desk, "EML-90005", **QUESTION)
    assert drafts[EmailType.RECEIPT].status is DraftStatus.SENT
    assert drafts[EmailType.OTHER].status is DraftStatus.AWAITING_HANDLER
    assert len(sent(desk, claim_id)) == 1
    assert desk.context.store.get_claim(claim_id).claim.last_receipt_at == desk.context.clock.now()


def test_only_one_receipt_a_day(desk):
    claim_id, _ = run(desk, "EML-90005", **QUESTION)
    _, second = run(desk, "EML-90015", **QUESTION)
    assert EmailType.RECEIPT not in second
    assert len(sent(desk, claim_id)) == 1


def test_a_waiting_draft_survives_a_restart(desk, make_desk):
    claim_id, drafts = run(desk, "EML-90012", sensitive_topics=["complaint"])
    draft, handler = drafts[EmailType.OTHER], handler_of(desk, claim_id)
    restarted = make_desk()
    asked = len(desk.context.llm.asked)
    done = restarted.decide(draft.draft_id, handler, approved=True, body="Dear Lucia, I am sorry.")
    assert done.status is DraftStatus.SENT and done.handler_approved_by == handler
    email = sent(desk, claim_id)[-1]
    assert email.body == "Dear Lucia, I am sorry." and not email.is_automated
    assert len(desk.context.llm.asked) == asked  # waking up again costs nothing
    detail = desk.context.store.get_claim(claim_id)
    assert detail.claim.clock_started_at == desk.context.clock.now()


def test_an_appeal_reply_needs_both_approvals(desk, manager):
    claim_id, drafts = run(desk, "EML-90001", **APPEAL)
    draft, handler = drafts[EmailType.APPEAL], handler_of(desk, claim_id)
    with pytest.raises(NotAllowed):
        desk.decide(draft.draft_id, manager, approved=True)  # the handler goes first
    assert desk.decide(draft.draft_id, handler, approved=True).status is DraftStatus.AWAITING_MANAGER
    assert sent(desk, claim_id) == []
    with pytest.raises(NotAllowed):
        desk.decide(draft.draft_id, handler, approved=True)  # and can't give both approvals
    done = desk.decide(draft.draft_id, manager, approved=True)
    assert done.status is DraftStatus.SENT
    assert (done.handler_approved_by, done.manager_approved_by) == (handler, manager)
    assert len(sent(desk, claim_id)) == 1


def test_a_denial_needs_both_approvals_and_then_starts_the_appeal_window(desk, manager):
    store, claim_id = desk.context.store, "CLM-2026-00010"
    handler = handler_of(desk, claim_id)
    desk.record_decision(claim_id, handler, decision=Decision.DENIED, reason="The damage is older than the policy.")
    [draft_id] = desk.run(next_job(desk.context, claim_id))["draft_ids"]
    draft = store.get_draft(draft_id)
    assert (draft.type, draft.is_letter, draft.route) == (EmailType.DENIAL, True, EmailRoute.HANDLER_THEN_MANAGER)
    desk.decide(draft_id, handler, approved=True)
    assert sent(desk, claim_id) == []
    assert store.get_claim(claim_id).claim.decision_letter_sent_at is None
    desk.decide(draft_id, manager, approved=True)
    assert len(sent(desk, claim_id)) == 1
    claim = store.get_claim(claim_id).claim
    assert claim.decision_letter_sent_at == desk.context.clock.now()
    assert (claim.stage, claim.waiting_on) == (Stage.APPEAL_FILING, WaitingOn.CLAIMANT)


def test_a_reply_that_mentions_the_denial_is_not_the_official_letter(desk, manager):
    desk.context.llm.reply = {"type": "denial", "body": "We can't pay this claim."}
    claim_id = "CLM-2026-00010"
    handler = handler_of(desk, claim_id)
    desk.record_decision(claim_id, handler, decision=Decision.DENIED, reason="The damage is older than the policy.")
    _, drafts = run(desk, "EML-90011", sensitive_topics=["amount"])
    draft_id = drafts[EmailType.DENIAL].draft_id
    desk.decide(draft_id, handler, approved=True)
    assert desk.decide(draft_id, manager, approved=True).status is DraftStatus.SENT
    claim = desk.context.store.get_claim(claim_id).claim
    assert (claim.decision_letter_sent_at, claim.stage) == (None, Stage.DECISION)


def test_the_manager_can_send_a_draft_back_but_not_edit_it(desk, manager):
    claim_id, drafts = run(desk, "EML-90001", **APPEAL)
    draft_id, handler = drafts[EmailType.APPEAL].draft_id, handler_of(desk, claim_id)
    desk.decide(draft_id, handler, approved=True)
    with pytest.raises(NotAllowed):
        desk.decide(draft_id, manager, approved=True, body="My own words")
    back = desk.decide(draft_id, manager, approved=False, note="Mention the deadline")
    assert (back.status, back.handler_approved_by) == (DraftStatus.AWAITING_HANDLER, None)
    users = {u.user_id: u for u in desk.context.store.list_users(TEAM_ID)}
    [waiting] = read_queue(desk.context, users[handler]).drafts
    assert waiting.notes == ("Mention the deadline",) and waiting.answers[0].email_id == "EML-90001"
    desk.decide(draft_id, handler, approved=True, body="Better text")
    assert [d.draft.body for d in read_queue(desk.context, users[manager]).drafts] == ["Better text"]
    assert desk.decide(draft_id, manager, approved=True).status is DraftStatus.SENT


def test_another_handler_cannot_approve(desk, context):
    claim_id, drafts = run(desk, "EML-90005", **QUESTION)
    other = next(u for u in context.store.list_handlers(TEAM_ID) if u.user_id != handler_of(desk, claim_id))
    with pytest.raises(NotAllowed):
        desk.decide(drafts[EmailType.OTHER].draft_id, other.user_id, approved=True)


def test_a_rejected_or_outdated_draft_can_never_be_sent(desk):
    claim_id, first = run(desk, "EML-90005", **QUESTION)
    handler = handler_of(desk, claim_id)
    _, second = run(desk, "EML-90015", **QUESTION)
    with pytest.raises(NotAllowed):
        desk.decide(first[EmailType.OTHER].draft_id, handler, approved=True)
    desk.decide(second[EmailType.OTHER].draft_id, handler, approved=False)
    with pytest.raises(NotAllowed):
        desk.decide(second[EmailType.OTHER].draft_id, handler, approved=True)
    assert all(e.email_id.endswith("receipt") for e in sent(desk, claim_id))


def test_one_reply_marks_every_email_it_answers(desk):
    run(desk, "EML-90005", **QUESTION)
    claim_id, drafts = run(desk, "EML-90015", **QUESTION)
    desk.decide(drafts[EmailType.OTHER].draft_id, handler_of(desk, claim_id), approved=True)
    answered = {r.email_id: r.answered_at for r in desk.context.store.list_response_times(TEAM_ID)}
    assert answered["EML-90005"] and answered["EML-90015"]


def test_a_claim_that_became_sensitive_needs_the_manager_too(desk, manager):
    """The rules run again just before sending."""
    claim_id, drafts = run(desk, "EML-90005", **QUESTION)
    store, draft_id = desk.context.store, drafts[EmailType.OTHER].draft_id
    detail = store.get_claim(claim_id)
    store.append_event(detail.timeline[-1].evolve(key="moved"), claim=detail.claim.evolve(stage="appeal_resolution"))
    assert desk.decide(draft_id, detail.claim.handler_id, approved=True).status is DraftStatus.AWAITING_MANAGER
    assert len(sent(desk, claim_id)) == 1  # the receipt only
    assert desk.decide(draft_id, manager, approved=True).status is DraftStatus.SENT


def test_the_handler_confirms_a_proposed_move(desk, context):
    context.llm.stage = {"to_stage": "appeal_resolution", "evidence": "They appealed.", "confidence": 0.97}
    claim_id, _ = run(desk, "EML-90001", **APPEAL)
    users = {u.user_id: u for u in context.store.list_users(TEAM_ID)}
    handler = handler_of(desk, claim_id)
    [move] = read_queue(context, users[handler]).moves
    claim = desk.decide_move(claim_id, move.proposal_key, handler, approved=True)
    assert claim.stage == "appeal_resolution"
    assert read_queue(context, users[handler]).moves == ()
    with pytest.raises(NotAllowed):
        desk.decide_move(claim_id, move.proposal_key, handler, approved=True)


def test_verifying_the_last_document_moves_the_claim_on(desk, context):
    claim_id, _ = run(desk, "EML-90009")
    handler = handler_of(desk, claim_id)
    waiting = [d for d in context.store.get_claim(claim_id).documents if d.verification == "pending"]
    assert waiting
    for document in waiting:
        assert context.store.get_claim(claim_id).claim.stage == "documents"
        desk.decide_document(claim_id, document.document_id, handler, verified=True)
    claim = context.store.get_claim(claim_id).claim
    assert claim.stage == "investigation" and claim.proof_of_loss_completed_at == context.clock.now()


def test_rejecting_a_document_needs_a_reason(desk, context):
    claim_id, _ = run(desk, "EML-90009")
    document = next(d for d in context.store.get_claim(claim_id).documents if d.verification == "pending")
    with pytest.raises(NotAllowed):
        desk.decide_document(claim_id, document.document_id, handler_of(desk, claim_id), verified=False)
    rejected = desk.decide_document(
        claim_id, document.document_id, handler_of(desk, claim_id), verified=False, reason="Too dark"
    )
    assert rejected.verification == "rejected"


def test_a_crash_while_sending_never_sends_twice(desk, monkeypatch):
    real, calls = SimulatedMailer.send, []

    def crash_after_sending(self, email):
        real(self, email)
        calls.append(email.email_id)
        if len(calls) == 1:
            raise ConnectionError("lost the connection after sending")

    monkeypatch.setattr(SimulatedMailer, "send", crash_after_sending)
    with pytest.raises(ConnectionError):
        run(desk, "EML-90014", policy_number="PA-701480")
    again = Job(
        key="CLM-2026-00040:EML-90014", claim_id="CLM-2026-00040", team_id=TEAM_ID, reason=JobReason.NEW_EMAIL,
        email_ids=("EML-90014",), created_at=desk.context.clock.now(),
    )
    desk.run(again)
    desk.run(again)
    assert len(sent(desk, "CLM-2026-00040")) == 1
    events = [e for e in desk.context.store.get_claim("CLM-2026-00040").timeline if e.kind is TimelineKind.EMAIL_SENT]
    assert sum("receipt_for" in e.data and e.data["draft_id"].startswith("DRF:EML-90014") for e in events) == 1


def test_a_busy_claim_is_left_alone(desk):
    with desk._lock.hold("CLM-2026-00012"):
        with pytest.raises(ClaimBusy):
            run(desk, "EML-90005", **QUESTION)


def test_a_move_the_rules_forbid_cannot_be_confirmed(desk, context):
    context.llm.stage = {"to_stage": "evaluation", "evidence": "New estimate.", "confidence": 0.5}
    claim_id, _ = run(desk, "EML-90010")
    detail = context.store.get_claim(claim_id)
    move = open_move(detail)
    for document in detail.documents:
        if document.type in ("repair_estimate", "appraisal"):
            context.store.save_document(document.evolve(verification="rejected", verification_set_by="x"))
    with pytest.raises(MoveNotAllowed):
        desk.decide_move(claim_id, move.proposal_key, detail.claim.handler_id, approved=True)


# The official letter must match the decision


@pytest.fixture
def stuck_letter(desk, manager, monkeypatch):
    """A fully approved letter for $700 that the mailer failed to send."""
    claim_id = "CLM-2026-00010"
    handler = handler_of(desk, claim_id)

    def start(decision=Decision.APPROVED, reason=None, amount=700):
        desk.record_decision(claim_id, handler, decision=decision, reason=reason, amount=amount)
        [draft_id] = desk.run(next_job(desk.context, claim_id))["draft_ids"]
        with monkeypatch.context() as broken:
            broken.setattr(SimulatedMailer, "send", lambda self, email: (_ for _ in ()).throw(ConnectionError("down")))
            with pytest.raises(ConnectionError):
                desk.decide(draft_id, handler, approved=True)
                desk.decide(draft_id, manager, approved=True)
        assert desk.context.store.get_draft(draft_id).status is DraftStatus.APPROVED
        return claim_id, handler, draft_id

    return start


def test_a_decision_cant_change_while_its_letter_may_be_on_its_way(desk, stuck_letter):
    claim_id, handler, draft_id = stuck_letter()
    with pytest.raises(NotAllowed, match="already approved"):
        desk.record_decision(claim_id, handler, decision=Decision.APPROVED, amount=500)
    step = next_step(desk.context, desk.context.store.get_claim(claim_id))
    assert (step.kind, step.ready) == ("letter", True) and "didn't finish" in step.waiting_for

    letters = len(desk.context.store.list_drafts(claim_id))
    desk.run(next_job(desk.context, claim_id, again=True))
    claim = desk.context.store.get_claim(claim_id).claim
    assert (claim.approved_amount, claim.stage) == (700, Stage.FINAL) and claim.decision_letter_sent_at
    assert [e.email_id for e in sent(desk, claim_id)] == [f"SENT:{draft_id}"]
    assert len(desk.context.store.list_drafts(claim_id)) == letters  # the final letter is a job of its own


@pytest.mark.parametrize(("first", "then"), [
    ({}, {"approved_amount": 500}),
    ({"decision": Decision.DENIED, "reason": "Older damage.", "amount": None},
     {"decision": Decision.APPROVED, "approved_amount": 500}),
])
def test_an_old_letter_is_never_sent_after_the_decision_changed(desk, stuck_letter, first, then):
    """Even if the claim changed some other way than through the desk."""
    claim_id, handler, draft_id = stuck_letter(**first)
    claim = desk.context.store.get_claim(claim_id).claim.evolve(**then)
    record(
        desk.context, claim, f"{claim_id}:changed", desk.context.clock.now(), TimelineKind.APPROVAL, handler, "Changed",
        changed=claim, data={"letter_facts": True},
    )
    desk.run(next_job(desk.context, claim_id))
    assert sent(desk, claim_id) == []
    assert desk.context.store.get_draft(draft_id).status is DraftStatus.OUTDATED
    claim = desk.context.store.get_claim(claim_id).claim
    assert (claim.stage, claim.decision_letter_sent_at) == (Stage.DECISION, None)


def test_a_claim_cant_leave_stage_8_without_its_letter(desk):
    claim_id = "CLM-2026-00010"
    handler = handler_of(desk, claim_id)
    desk.record_decision(claim_id, handler, decision=Decision.DENIED, reason="Older damage.")
    with pytest.raises(NotAllowed, match="Send the decision letter first"):
        desk.move(claim_id, handler, to_stage=Stage.APPEAL_FILING)


# Text in square brackets


def test_notes_in_the_subject_are_refused_too(desk):
    desk.context.llm.reply = {"type": "other", "body": "Hello."}
    claim_id, drafts = run(desk, "EML-90011", **QUESTION)
    handler, draft = handler_of(desk, claim_id), drafts[EmailType.OTHER]
    with pytest.raises(NotAllowed, match="square brackets"):
        desk.decide(draft.draft_id, handler, approved=True, subject="Your claim [Handler: check")
    to = desk.context.store.get_claim(claim_id).claim.contacts[0].email
    with pytest.raises(NotAllowed, match="square brackets"):
        desk.write_email(claim_id, handler, to_address=to, subject="[add a subject]", body="Hello.")

    desk.context.store.save_draft(draft.evolve(  # the last guard, just before sending
        subject="Your claim [Handler: check", status=DraftStatus.APPROVED, handler_approved_by=handler,
    ))
    assert send_draft(desk.context, desk.context.mailer, draft.draft_id).status is DraftStatus.AWAITING_HANDLER


def test_brackets_in_the_claimants_subject_are_left_out_of_the_reply(desk):
    store = desk.context.store
    email = next(e for e in store.list_new_emails() if e.email_id == "EML-90011")
    claim_id = find_claim_id(email)
    changed = email.evolve(email_id="EML-X1", subject=f"[External] Any news? [{claim_id}]")
    store.add_email(changed, is_new=True)
    desk.context.llm.reply = {"type": "other", "body": "Hello."}
    _, drafts = run(desk, "EML-X1", **QUESTION)
    draft = drafts[EmailType.OTHER]
    assert draft.subject == f"Re: Any news? [{claim_id}]"
    assert desk.decide(draft.draft_id, handler_of(desk, claim_id), approved=True).status is DraftStatus.SENT
