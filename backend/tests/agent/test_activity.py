from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from claims.agent import activity
from claims.agent.activity import ActivityUnavailable, get_activity

CLAIM = "CLM-2026-00023"
START = datetime(2026, 12, 9, 15, tzinfo=UTC)


def row(id, name, parent="root", trace="t1", seconds=1, **changes):
    defaults = {
        "id": id, "name": name, "traceId": trace, "parentObservationId": parent, "type": "CHAIN", "level": "DEFAULT",
        "startTime": START, "endTime": START + timedelta(seconds=seconds),
    }
    return defaults | changes


def run_rows(trace="t1", **root):
    return [
        row("root", "claim agent", None, trace, 30, input='{"job": {"reason": "new_email"}}', **root),
        row("a", "understand", trace=trace),
        row("b", "RunnableSequence", "a", trace),
        row("c", "ChatOpenAI", "b", trace, type="GENERATION", model="some-model", totalUsage=900, totalCost=0.002),
        row("d", "write", trace=trace, startTime=START + timedelta(seconds=2)),
        row("e", "policy search", "d", trace,
            output='{"passages": [{"source": "theft.md", "section": "Keys", "score": 0.5, "text": "..."}]}'),
        row("f", "RunnableCallable", trace=trace),
    ]


@pytest.fixture
def langfuse(monkeypatch):
    """Give it the rows Langfuse returns, or an error to raise."""
    def use(answer):
        def get_many(**_):
            if isinstance(answer, Exception):
                raise answer
            return SimpleNamespace(data=answer)
        client = SimpleNamespace(
            api=SimpleNamespace(observations=SimpleNamespace(get_many=get_many)),
            get_trace_url=lambda trace_id: f"https://langfuse/{trace_id}",
        )
        monkeypatch.setattr(activity, "tracing_is_on", lambda: True)
        monkeypatch.setattr(activity, "get_client", lambda: client)
    return use


def test_a_run_shows_its_steps_passages_and_cost(langfuse):
    langfuse(run_rows())
    [run] = get_activity(CLAIM).runs
    assert [(s.name, s.model, s.tokens, s.cost_usd) for s in run.steps] == [
        ("Read the email", "some-model", 900, 0.002), ("Wrote a reply", None, 0, 0),
    ]
    assert [(p.source, p.section) for p in run.passages] == [("theft.md", "Keys")]
    assert (run.reason, run.seconds, run.cost_usd, run.failed) == ("new_email", 30, 0.002, False)
    assert run.url == "https://langfuse/t1"


def test_a_failed_run_says_why(langfuse):
    langfuse(run_rows(level="ERROR", statusMessage="The provider timed out"))
    [run] = get_activity(CLAIM).runs
    assert run.failed and run.error == "The provider timed out"


def test_steps_that_start_together_keep_their_order(langfuse):
    steps = [
        row("b", "send_approved", metadata={"langgraph_step": 12}),
        row("a", "handler_review", metadata={"langgraph_step": 11}),
    ]
    langfuse([row("root", "claim agent", None, input='{"resume": {"approved": true}}'), *steps])
    [run] = get_activity(CLAIM).runs
    assert run.reason == "approval"
    assert [s.name for s in run.steps] == ["Asked the handler", "Sent what needed no more approval"]


def test_newest_run_first_and_unfinished_runs_left_out(langfuse):
    later = run_rows("t2", startTime=START + timedelta(hours=1), endTime=START + timedelta(hours=2))
    unfinished = run_rows("t3", endTime=None)
    langfuse(run_rows() + later + unfinished)
    assert [run.trace_id for run in get_activity(CLAIM).runs] == ["t2", "t1"]


def test_no_runs_is_not_the_same_as_unavailable(langfuse, monkeypatch):
    langfuse([])
    assert get_activity(CLAIM).runs == ()
    langfuse(ConnectionError())
    with pytest.raises(ActivityUnavailable):
        get_activity(CLAIM)
    monkeypatch.setattr(activity, "tracing_is_on", lambda: False)
    with pytest.raises(ActivityUnavailable):
        get_activity(CLAIM)
