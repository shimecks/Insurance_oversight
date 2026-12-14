from fastapi.testclient import TestClient

from claims.api.app import app


def test_budget_is_hidden_outside_the_demo(monkeypatch):
    monkeypatch.delenv("DEMO_SPEND_LIMIT_USD", raising=False)
    assert TestClient(app).get("/demo").status_code == 404


def test_budget_shows_what_is_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_SPEND_LIMIT_USD", "0.9")
    monkeypatch.setenv("DEMO_SPEND_FILE", str(tmp_path / "spend.json"))
    (tmp_path / "spend.json").write_text('{"spent_usd": 0.25}')
    assert TestClient(app).get("/demo").json() == {"spent_usd": 0.25, "limit_usd": 0.9, "agent_on": True}
