"""Claims worked in parallel, with scripted or stand-in LLM answers."""

from threading import Barrier, Lock
from time import monotonic, sleep

import pytest

from claims.agent import tracing
from claims.agent.llm import _add_usage
from claims.data import TEAM_ID, ClaimStore
from claims.models import DraftStatus, TimelineKind
from claims.swarm.jobs import email_jobs, follow_up_jobs
from claims.swarm.queue import InProcessJobQueue
from claims.swarm.service import Swarm
from claims.swarm.stand_in import StandInLlm, copy_claims, stand_in_policies

QUESTION = {"other_questions": ["Is there any update?"]}


def wait_until(done, seconds=20):
    give_up_at = monotonic() + seconds
    while not done():
        assert monotonic() < give_up_at, "It took too long"
        sleep(0.02)


def received(store, claim_id):
    return [e for e in store.get_claim(claim_id).timeline if e.kind is TimelineKind.EMAIL_RECEIVED]


@pytest.fixture
def many(tmp_path, monkeypatch):
    """Copies of the demo's claims, each with one new email."""
    monkeypatch.setattr(tracing, "tracing_is_on", lambda: False)
    opened = []

    def make(count, llm):
        store = ClaimStore(tmp_path / "many.db")
        store.replace_all(copy_claims(count))
        opened.append(Swarm(store, TEAM_ID, tmp_path / "many-runs.db", llm=lambda: llm, policies=stand_in_policies))
        opened.append(store)
        return store, opened[0]

    yield make
    for thing in opened:
        thing.close()


def test_25_claims_run_at_once_and_each_is_updated_once(many):
    class AllTogether(StandInLlm):
        """Every first call waits for the other 24, so this passes only if 25 agents really run at once."""

        def __init__(self):
            super().__init__()
            self.barrier, self.guard, self.seen = Barrier(25, timeout=30), Lock(), 0

        def ask(self, schema, instructions, facts):
            with self.guard:
                self.seen += 1
                first = self.seen <= 25
            if first:
                self.barrier.wait()
            return super().ask(schema, instructions, facts)

    store, swarm = many(25, AllTogether())
    progress = swarm.run_inbox(25)
    assert {job.state for job in progress.jobs} <= {"done", "waiting"}
    assert len(progress.jobs) == 25
    assert all(len(received(store, job.claim_id)) == 1 for job in progress.jobs)
    assert store.list_new_emails() == []


def test_the_limit_on_agents_holds(many):
    class Counting(StandInLlm):
        def __init__(self):
            super().__init__()
            self.guard, self.now, self.most = Lock(), 0, 0

        def ask(self, schema, instructions, facts):
            with self.guard:
                self.now += 1
                self.most = max(self.most, self.now)
            sleep(0.02)
            with self.guard:
                self.now -= 1
            return super().ask(schema, instructions, facts)

    llm = Counting()
    many(12, llm)[1].run_inbox(3)
    assert llm.most <= 3


def test_a_draft_waiting_for_a_person_does_not_hold_up_the_run(swarm, context):
    context.llm.readings["Any update?"] = QUESTION
    progress = swarm.run_inbox(2)
    states = [job.state for job in progress.jobs]
    assert "waiting" in states and "done" in states
    assert not progress.running and context.store.list_new_emails() == []
    assert progress.unmatched_emails == 1
    assert [e.email_id for e in context.store.list_unmatched_emails()] == ["EML-90002"]


def test_one_failure_does_not_stop_the_others(swarm, context, monkeypatch):
    ask = context.llm.ask

    def fail_on_one(schema, instructions, facts):
        if facts["claim"]["claim_id"] == "CLM-2026-00031":
            raise TimeoutError("The email said something private")
        return ask(schema, instructions, facts)

    monkeypatch.setattr(context.llm, "ask", fail_on_one)
    progress = swarm.run_inbox(5)
    failed = [job for job in progress.jobs if job.state == "failed"]
    assert [(job.claim_id, job.error) for job in failed] == [("CLM-2026-00031", "TimeoutError")]
    assert [e.email_id for e in context.store.list_new_emails()] == ["EML-90012"]  # ready for the next run
    alert = context.store.get_claim("CLM-2026-00031").timeline[-1]
    assert alert.kind is TimelineKind.ALERT and "private" not in str(alert)
    assert swarm.history()[0].failed == 1

    monkeypatch.setattr(context.llm, "ask", ask)
    [job] = swarm.run_inbox(5).jobs
    assert job.state in {"done", "waiting"}


def test_two_emails_on_one_claim_go_to_one_agent_in_order(context):
    jobs, _ = email_jobs(context, TEAM_ID)
    [job] = [job for job in jobs if job.claim_id == "CLM-2026-00012"]
    assert job.email_ids == ("EML-90005", "EML-90015")
    assert len({job.claim_id for job in jobs}) == len(jobs)


def test_urgent_claims_go_first_and_the_same_job_is_queued_once(context):
    jobs, _ = email_jobs(context, TEAM_ID)
    queue = InProcessJobQueue()
    assert all(queue.add(job) for job in jobs)
    assert not queue.add(jobs[0])
    urgent = [job.urgent for job in queue.take(len(jobs))]
    assert any(urgent) and urgent == sorted(urgent, reverse=True)


def test_a_run_can_take_only_some_claims_and_leaves_the_rest(swarm, context):
    jobs, _ = email_jobs(context, TEAM_ID)
    urgent = {job.claim_id for job in jobs if job.urgent}
    count = len(urgent) + 1
    assert swarm.count_waiting_claims() == len(jobs) > count
    first = {job.claim_id for job in swarm.run_inbox(5, count).jobs}
    assert len(first) == count and urgent < first
    assert swarm.count_waiting_claims() == len(jobs) - count
    assert swarm.history()[0].claims == count
    second = {job.claim_id for job in swarm.run_inbox(5).jobs}
    assert first | second == {job.claim_id for job in jobs} and not first & second


def test_follow_ups_are_sent_once_a_day(swarm, context):
    jobs = follow_up_jobs(context, TEAM_ID)
    results = swarm.send_follow_ups()
    assert jobs and {r.claim_id for r in results} == {job.claim_id for job in jobs}
    assert {r.outcome for r in results} == {"done"}
    assert swarm.send_follow_ups() == []
    assert context.llm.asked == []


def test_waking_one_claim_leaves_the_rest_of_the_inbox(swarm, context):
    before = {e.email_id for e in context.store.list_new_emails()}
    swarm.wake_claim("CLM-2026-00012")
    assert swarm.claim_work("CLM-2026-00012").state == "working" or not swarm.is_busy()
    wait_until(lambda: not swarm.is_busy())
    assert swarm.claim_work("CLM-2026-00012").state == "idle"
    assert before - {e.email_id for e in context.store.list_new_emails()} == {"EML-90005", "EML-90015"}


def test_waking_a_claim_waits_for_whoever_has_it(swarm, context, monkeypatch):
    monkeypatch.setattr("claims.swarm.service.BUSY_RETRY_SECONDS", 0.02)
    with swarm._lock.hold("CLM-2026-00012"):
        swarm.wake_claim("CLM-2026-00012")
        sleep(0.2)
        assert swarm.claim_work("CLM-2026-00012").state == "working"
        assert received_new(context) == {"EML-90005", "EML-90015"}
    wait_until(lambda: not swarm.is_busy())
    assert received_new(context) == set()


def received_new(context):
    return {e.email_id for e in context.store.get_new_emails(["EML-90005", "EML-90015"])}


def test_a_failed_wake_up_is_reported_and_can_be_tried_again(swarm, context):
    context.llm.readings["Any update?"] = QUESTION
    context.llm.failures = 3  # the step's three attempts
    swarm.wake_claim("CLM-2026-00012")
    wait_until(lambda: not swarm.is_busy())
    assert swarm.claim_work("CLM-2026-00012").error == "TimeoutError"
    swarm.wake_claim("CLM-2026-00012")
    wait_until(lambda: not swarm.is_busy())
    assert swarm.claim_work("CLM-2026-00012").state == "idle"
    drafts = context.store.list_drafts("CLM-2026-00012")
    assert sum(d.status is DraftStatus.AWAITING_HANDLER for d in drafts) == 1


def test_each_agent_counts_only_its_own_cost(many):
    class Message:
        usage_metadata = {"total_tokens": 10}
        response_metadata = {"token_usage": {"cost": 0.5}}

    class Paid(StandInLlm):
        def ask(self, schema, instructions, facts):
            _add_usage(Message)
            return super().ask(schema, instructions, facts)

    progress = many(6, Paid())[1].run_inbox(6)
    assert all(job.tokens >= 10 and job.cost_usd == job.tokens / 20 for job in progress.jobs)
    assert all(job.tokens <= 30 for job in progress.jobs)
