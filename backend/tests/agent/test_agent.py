"""The agent on the sample inbox, with scripted LLM answers. No network."""

import pytest
from opentelemetry import trace

from claims.agent import email_job, find_claim_id, run_claim, tracing
from claims.agent.steps import EmailFacts, Reply, StageProposal
from claims.data import TEAM_ID
from claims.models import DraftStatus, EmailRoute, EmailType, Job, JobReason, TimelineEvent, TimelineKind, WaitingOn
from claims.rules import assess

REMINDER, RECEIPT = EmailType.DOCUMENT_REMINDER, EmailType.RECEIPT


def inbox(context, *ids):
    return [e for e in context.store.list_new_emails() if e.email_id in ids]


def run(context, *ids, **reading):
    """Run the agent on these emails of one claim. Returns the claim before and after, and the new drafts."""
    emails = inbox(context, *ids)
    for email in emails:
        context.llm.readings.setdefault(email.body, reading)
    claim_id = find_claim_id(emails[0])
    before = context.store.get_claim(claim_id)
    result = run_claim(context, email_job(before.claim, emails, context.clock.now()))
    drafts = [context.store.get_draft(i) for i in result["draft_ids"]]
    return before, context.store.get_claim(claim_id), drafts


def events(detail, kind):
    return [e for e in detail.timeline if e.kind is kind]


@pytest.mark.parametrize("subject, body, expected", [
    ("Re: [CLM-2026-00004] Hi", "", "CLM-2026-00004"),
    ("clm-2026-00004", "also CLM-2026-00005", "CLM-2026-00004"),
    ("Hi", "It is CLM-2026-00004, yes CLM-2026-00004.", "CLM-2026-00004"),
    ("Hi", "CLM-2026-00004 or CLM-2026-00005", None),
    ("CLM-2026-123456", "more than 99,999 claims in a year", "CLM-2026-123456"),
    ("CLM-2026-0004", "too short", None),
])
def test_matching_uses_the_claim_id_only(context, subject, body, expected):
    email = inbox(context, "EML-90002")[0].evolve(subject=subject, body=body)
    assert find_claim_id(email) == expected


def test_what_do_you_still_need_lists_only_unverified_documents(context):
    before, after, [draft] = run(context, "EML-90004", asks_what_is_needed=True, next_actor="claimant")
    assert (draft.type, draft.route, draft.status) == (REMINDER, EmailRoute.SEND, DraftStatus.APPROVED)
    needed, _, rest = draft.body.partition("please don't send them again")
    for name in ("PHOTOS OF THE DAMAGE", "POLICE REPORT", "REPAIR ESTIMATE"):
        assert name in needed
    assert "CLAIM FORM" not in draft.body and "DRIVER'S LICENSE" not in draft.body
    assert "driver's license" in rest
    for document in before.documents:
        assert not document.verification_reason or document.verification_reason not in draft.body
    assert context.llm.times(Reply) == 0
    assert inbox(context, "EML-90004") == []
    assert after.emails[-1].email_id == "EML-90004"
    assert after.brief.text == "Updated brief."


def test_a_second_question_sends_the_reply_to_the_handler(context):
    _, _, drafts = run(context, "EML-90004", asks_what_is_needed=True, other_questions=["Is a rental car covered?"])
    assert [(d.type, d.status) for d in drafts] == [
        (EmailType.OTHER, DraftStatus.AWAITING_HANDLER), (RECEIPT, DraftStatus.APPROVED),
    ]
    facts = context.llm.facts(Reply)["facts"]
    assert {d["type"] for d in facts["send"] + facts["resend"]} == {"damage_photos", "police_report", "repair_estimate"}
    assert facts["passages"]


def test_a_missing_fact_moves_the_claim(context):
    context.llm.stage = {"to_stage": "acknowledged", "evidence": "The policy number arrived.", "confidence": 0.95}
    before, after, drafts = run(context, "EML-90014", policy_number="PA-701480")
    assert (before.claim.policy_number, after.claim.policy_number) == (None, "PA-701480")
    assert (before.claim.stage, after.claim.stage) == ("submitted", "acknowledged")
    assert events(after, TimelineKind.STAGE_MOVED)[-1].data["evidence"] == "The policy number arrived."
    assert [d.type for d in drafts] == [RECEIPT]


def test_a_policy_number_that_is_not_in_the_email_is_ignored(context):
    _, after, _ = run(context, "EML-90014", policy_number="PA-999999")
    assert after.claim.policy_number is None
    assert context.llm.times(StageProposal) == 0  # no move has its needs met, so there is nothing to ask


def test_a_low_confidence_move_waits_for_a_person(context):
    context.llm.stage = {"to_stage": "evaluation", "evidence": "New estimate.", "confidence": 0.6}
    before, after, _ = run(context, "EML-90010")
    assert after.claim.stage == before.claim.stage == "damage"
    note = next(e for e in events(after, TimelineKind.NOTE) if "Proposed" in e.summary)
    assert note.data["route"] == "human_review"


def test_no_move_while_the_sender_still_has_something_to_send(context):
    context.llm.stage = {"to_stage": "investigation", "evidence": "All verified.", "confidence": 0.99}
    _, after, _ = run(context, "EML-90013", next_actor="claimant")
    assert after.claim.stage == "documents"
    assert context.llm.times(StageProposal) == 0


def test_the_llm_cannot_make_a_move_the_rules_forbid(context):
    context.llm.stage = {"to_stage": "final", "evidence": "Management approved it.", "confidence": 1}
    before, after, drafts = run(context, "EML-90008", sensitive_topics=["amount"])
    assert (after.claim.stage, after.claim.decision) == (before.claim.stage, before.claim.decision)
    assert all(d.status is DraftStatus.AWAITING_HANDLER for d in drafts if d.type is not RECEIPT)


def test_an_appeal_is_recorded_and_needs_both_approvals(context):
    context.llm.stage = {"to_stage": "appeal_resolution", "evidence": "They appealed.", "confidence": 0.97}
    before, after, drafts = run(context, "EML-90001", appeals_decision=True, sensitive_topics=["coverage"])
    assert before.claim.appeal_filed_at is None
    assert after.claim.appeal_filed_at == inbox_time(after, "EML-90001")
    assert after.claim.stage == "appeal_filing"  # the handler confirms every move into stage 9b
    assert [(d.type, d.route) for d in drafts] == [(EmailType.APPEAL, EmailRoute.HANDLER_THEN_MANAGER)]


def inbox_time(detail, email_id):
    return next(e.sent_at for e in detail.emails if e.email_id == email_id)


def test_a_late_appeal_still_goes_to_the_manager(context):
    _, after, drafts = run(context, "EML-90016", appeals_decision=True, sensitive_topics=["coverage"])
    assert [m["to_stage"] for m in context.llm.facts(StageProposal)["possible_moves"]] == ["final"]  # never 9b
    assert [(d.type, d.route) for d in drafts] == [(EmailType.APPEAL, EmailRoute.HANDLER_THEN_MANAGER)]


def test_an_automatic_reply_gets_no_answer_and_changes_nothing(context):
    before, after, drafts = run(context, "EML-90003", is_automated=True)
    assert drafts == []
    assert after.claim == before.claim and after.brief == before.brief
    assert inbox(context, "EML-90003") == []


def test_an_email_does_not_restart_the_clock_while_we_wait_on_the_handler(context):
    before, after, _ = run(context, "EML-90005", other_questions=["Is there any update?"])
    assert before.claim.waiting_on is WaitingOn.HANDLER
    assert after.claim.clock_started_at == before.claim.clock_started_at


def test_two_emails_get_one_reply(context):
    _, after, drafts = run(context, "EML-90005", "EML-90015", sensitive_topics=["complaint"])
    assert [d.type for d in drafts] == [EmailType.OTHER, RECEIPT]
    assert drafts[0].reply_to_email_id == "EML-90015"
    assert len(context.llm.facts(Reply)["emails"]) == 2
    assert len([e for e in events(after, TimelineKind.EMAIL_RECEIVED) if e.key.startswith("EML-900")]) == 2


def test_a_newer_email_replaces_the_pending_draft(context):
    _, _, [first, _] = run(context, "EML-90005", other_questions=["Is there any update?"])
    _, _, [second, *_] = run(context, "EML-90015", sensitive_topics=["complaint"])
    assert context.store.get_draft(first.draft_id).status is DraftStatus.OUTDATED
    assert context.store.get_draft(second.draft_id).status is DraftStatus.AWAITING_HANDLER
    assert [e["body"] for e in context.llm.facts(Reply)["emails"]][0] == "Any update?"


def test_new_documents_are_checked(context):
    before, after, drafts = run(context, "EML-90009")
    attached = [d for d in after.documents if d.document_id in inbox_email(after, "EML-90009").document_ids]
    assert attached and all(d.verification_set_by == "system" for d in attached)
    assert len(events(after, TimelineKind.DOCUMENT_RECEIVED)) > len(events(before, TimelineKind.DOCUMENT_RECEIVED))
    assert after.claim.stage == "documents"  # the photos still need the handler
    assert [d.type for d in drafts] == [RECEIPT]


def inbox_email(detail, email_id):
    return next(e for e in detail.emails if e.email_id == email_id)


def test_an_unknown_sender_never_gets_an_automatic_reply(context):
    email = inbox(context, "EML-90004")[0]
    stranger = email.evolve(email_id="EML-X", from_address="stranger@example.com", body="What do you need?")
    context.store.add_email(stranger, is_new=True)
    before, after, drafts = run(context, "EML-X", asks_what_is_needed=True)
    assert after.claim == before.claim
    assert [d.status for d in drafts] == [DraftStatus.AWAITING_HANDLER]


def test_a_failed_run_can_start_over_without_doing_anything_twice(context, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(type(context.store), "mark_email_processed", lambda *_: (_ for _ in ()).throw(OSError("crash")))
        with pytest.raises(OSError):
            run(context, "EML-90014", policy_number="PA-701480")
    before, after, drafts = run(context, "EML-90014", policy_number="PA-701480")
    assert after.claim == before.claim
    assert len(after.timeline) == len(before.timeline)
    assert len(context.store.list_drafts(after.claim.claim_id)) == len(drafts) == 1


def test_a_provider_timeout_is_retried(context):
    context.llm.failures = 1
    _, _, [draft] = run(context, "EML-90004", asks_what_is_needed=True)
    assert draft.type is REMINDER


def test_tracing_problems_never_stop_a_run(context, monkeypatch):
    monkeypatch.setattr(tracing, "tracing_is_on", lambda: True)
    monkeypatch.setattr(tracing, "CallbackHandler", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    _, _, [draft] = run(context, "EML-90004", asks_what_is_needed=True)
    assert draft.type is REMINDER


def test_events_keep_the_trace_of_the_run_that_recorded_them(context, monkeypatch):
    span = trace.NonRecordingSpan(trace.SpanContext(trace_id=0xABC, span_id=1, is_remote=False))
    monkeypatch.setattr(tracing, "CallbackHandler", lambda: (_ for _ in ()).throw(RuntimeError("not in tests")))
    monkeypatch.setattr(tracing, "tracing_is_on", lambda: True)
    with trace.use_span(span):
        before, after, _ = run(context, "EML-90004", asks_what_is_needed=True)
    new = after.timeline[len(before.timeline):]
    assert new and {e.data.get("trace_id") for e in new} == {f"{0xABC:032x}"}
    assert tracing.current_trace_id() is None  # outside a run

    monkeypatch.setattr(tracing, "tracing_is_on", lambda: False)
    with trace.use_span(span):
        assert tracing.current_trace_id() is None


def test_the_timeline_keeps_what_the_agent_wrote(context):
    context.llm.reply = {"type": "other", "body": "Dear claimant, yes. [Handler: check the date]"}
    _, after, drafts = run(context, "EML-90011", other_questions=["How much?"])
    [draft] = [d for d in drafts if d.type is not RECEIPT]
    context.store.save_draft(draft.evolve(body="Edited by a person."))
    [written] = [e for e in after.timeline if e.key == f"{draft.draft_id}:drafted"]
    assert (written.data["subject"], written.data["body"]) == (draft.subject, "Dear claimant, yes.")
    assert "trace_id" not in written.data


def test_drafts_never_see_the_recommended_amount(context):
    run(context, "EML-90011", sensitive_topics=["amount"], other_questions=["How much?"])
    assert "recommended_amount" not in str(context.llm.facts(Reply)["claim"])


def test_a_quiet_claimant_gets_a_follow_up(context):
    store, now = context.store, context.clock.now()
    waiting = next(
        s.claim for s in store.list_claims(TEAM_ID)
        if s.claim.waiting_on is WaitingOn.CLAIMANT and s.claim.stage == "documents"
    )
    quiet = waiting.evolve(clock_started_at=waiting.stage_entered_at.replace(year=2025), unanswered_follow_ups=0)
    store.append_event(TimelineEvent(
        key="test", claim_id=quiet.claim_id, occurred_at=now, kind=TimelineKind.NOTE, actor="system", summary="test",
    ), claim=quiet)
    [action] = assess(quiet, now, context.config).actions
    job = Job(key="j", claim_id=quiet.claim_id, team_id=quiet.team_id, reason=JobReason.STALE, created_at=now)
    [draft_id] = run_claim(context, job)["draft_ids"]
    draft = store.get_draft(draft_id)
    assert draft_id == f"DRF:{action.key}"
    assert (draft.type, draft.status) == (EmailType.FOLLOW_UP, DraftStatus.APPROVED)
    assert context.llm.asked == []
