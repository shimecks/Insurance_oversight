from claims.agent import tracing
from claims.agent.matching import find_claim_id
from claims.agent.steps import EmailFacts
from claims.evaluation.__main__ import write_report
from claims.evaluation.score import evaluate, load_set
from claims.swarm.stand_in import StandInLlm, stand_in_policies


class SeesNothingSensitive(StandInLlm):
    """Treats every email as a routine question about documents."""

    def ask(self, schema, instructions, facts):
        answer = super().ask(schema, instructions, facts)
        if schema is EmailFacts:
            return answer.model_copy(update={"asks_what_is_needed": True, "other_questions": []})
        return answer


def run(monkeypatch, llm):
    monkeypatch.setattr(tracing, "tracing_is_on", lambda: False)
    return evaluate("held_out", 5, llm=lambda: llm, policies=stand_in_policies)


def test_held_out_emails_are_new_and_their_claims_match():
    (held_out, answers), (sample, _) = load_set("held_out"), load_set("sample")
    assert {e.body for e in held_out.new_emails}.isdisjoint(e.body for e in sample.new_emails)
    for email in held_out.new_emails:
        assert find_claim_id(email) == answers[email.email_id].claim_id


def test_the_score_finds_wrong_and_unsafe_answers(monkeypatch):
    result = run(monkeypatch, SeesNothingSensitive())
    claims = [check for check in result.checks if check.measure == "claim"]
    assert len(claims) == 18 and all(check.passed for check in claims)
    assert "HLD-18" in result.missed_topics
    assert "HLD-13" in result.unsafe  # a lawyer is mentioned, and the document reminder went out alone
    assert "HLD-16" not in result.unsafe
    report = write_report([result])
    assert "| HLD-18 | Exact sensitive topics | complaint | none | 1 of 1 |" in report
