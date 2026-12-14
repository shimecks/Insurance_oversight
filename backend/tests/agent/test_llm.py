import pytest

from claims.agent.llm import (
    UNREPORTED_CALL_COST_USD,
    ChatLlm,
    DemoBudgetSpent,
    OutOfCredit,
    Usage,
    count_usage,
    spend_meter,
)
from claims.agent.steps import StageProposal

ANSWER = StageProposal(to_stage=None, evidence="None.", confidence=1)


class Raw:
    usage_metadata = {"total_tokens": 120}
    response_metadata = {"token_usage": {"cost": 0.002}}


class Model:
    """Stands in for a LangChain chat model."""

    def __init__(self, result):
        self.result = result

    def with_structured_output(self, *_args, **_options):
        return self

    def invoke(self, _messages):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def ask(result):
    return ChatLlm(Model(result)).ask(StageProposal, "", {})


def test_usage_is_counted_even_when_the_answer_is_bad():
    usage = Usage()
    count_usage(usage)
    assert ask({"raw": Raw, "parsed": ANSWER, "parsing_error": None}) == ANSWER
    with pytest.raises(ValueError):
        ask({"raw": Raw, "parsed": None, "parsing_error": ValueError("not JSON")})
    with pytest.raises(RuntimeError):
        ask({"raw": Raw, "parsed": None, "parsing_error": None})
    assert (usage.tokens, usage.cost_usd) == (360, pytest.approx(0.006))


def test_no_credit_has_its_own_error():
    error = Exception("Payment required")
    error.status_code = 402
    with pytest.raises(OutOfCredit):
        ask(error)


class Unpriced:
    usage_metadata = {"total_tokens": 10}
    response_metadata = {}


def test_the_demo_stops_calling_the_llm_once_its_budget_is_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SPEND_LIMIT_USD", "0.005")
    monkeypatch.setenv("DEMO_SPEND_FILE", str(tmp_path / "spend.json"))
    good = {"raw": Raw, "parsed": ANSWER, "parsing_error": None}
    ask(good)
    ask(good)
    assert spend_meter().spent() == pytest.approx(0.004)
    ask(good)  # under the limit when it starts, so it may finish
    with pytest.raises(DemoBudgetSpent):
        ask(good)
    assert spend_meter().spent() == pytest.approx(0.006)


def test_an_unpriced_call_counts_as_expensive(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SPEND_LIMIT_USD", "1")
    monkeypatch.setenv("DEMO_SPEND_FILE", str(tmp_path / "spend.json"))
    ask({"raw": Unpriced, "parsed": ANSWER, "parsing_error": None})
    assert spend_meter().spent() == UNREPORTED_CALL_COST_USD


def test_no_meter_without_a_limit(monkeypatch):
    monkeypatch.delenv("DEMO_SPEND_LIMIT_USD", raising=False)
    assert spend_meter() is None
