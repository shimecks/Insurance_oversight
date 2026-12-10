from datetime import UTC, datetime

import pytest
import yaml
from langchain_core.embeddings import DeterministicFakeEmbedding

from claims.knowledge import search as search_module
from claims.knowledge.answer import gather_facts
from claims.knowledge.checklist import check_documents, load_requirements, required_documents
from claims.knowledge.chunks import POLICIES_DIR, load_chunks
from claims.knowledge.search import build_index, load_index, search
from claims.models import Claim, Document

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)


@pytest.fixture
def embeddings(tmp_path, monkeypatch):
    monkeypatch.setattr(search_module, "INDEX_DIR", tmp_path)
    return DeterministicFakeEmbedding(size=64)


def status(kind, verification="verified"):
    return {"type": kind, "verification": verification}


def doc(kind, verification="verified"):
    return Document(
        document_id=f"DOC-{kind}-{verification}", claim_id="CLM-2026-00041", type=kind, source_file="a.pdf",
        received_at=NOW, verification=verification, verification_set_by="system",
    )


def test_every_claim_needs_the_basics():
    assert required_documents([]) == ["claim_form", "drivers_license"]


def test_collision_documents():
    assert required_documents(["collision"]) == [
        "claim_form", "drivers_license", "damage_photos", "police_report", "repair_estimate",
    ]


def test_total_loss_does_not_need_a_repair_estimate():
    needed = required_documents(["collision", "total_loss"])
    assert "repair_estimate" not in needed
    assert {"vehicle_title", "vehicle_keys", "odometer_statement"} <= set(needed)


def test_lender_documents_replace_the_title_when_financed():
    needed = required_documents(["theft", "financed"])
    assert "vehicle_title" not in needed
    assert {"loan_details", "power_of_attorney"} <= set(needed)


def test_a_loan_adds_nothing_to_a_repairable_claim():
    assert required_documents(["collision", "financed"]) == required_documents(["collision"])


def test_documents_are_sorted_by_status():
    documents = [status("claim_form"), status("damage_photos", "pending"), status("repair_estimate", "rejected")]
    assert check_documents(["collision"], documents) == {
        "verified": ["claim_form"],
        "pending": ["damage_photos"],
        "rejected": ["repair_estimate"],
        "missing": ["drivers_license", "police_report"],
    }


@pytest.mark.parametrize("order", [("rejected", "verified"), ("verified", "rejected")])
def test_a_verified_copy_wins_over_a_rejected_one(order):
    assert "claim_form" in check_documents([], [status("claim_form", v) for v in order])["verified"]


def test_a_new_copy_being_checked_wins_over_a_rejected_one():
    documents = [status("claim_form", "rejected"), status("claim_form", "pending")]
    assert check_documents([], documents)["pending"] == ["claim_form"]


def test_unknown_values_are_errors():
    with pytest.raises(ValueError, match="circumstances"):
        required_documents(["colision"])
    with pytest.raises(ValueError, match="verification"):
        check_documents([], [status("claim_form", "ok")])


def test_checklist_and_policy_describe_the_same_documents():
    sections = {c.metadata["section"] for c in load_chunks() if c.metadata["source"] == "required-documents.md"}
    assert sections == {rule["name"] for rule in load_requirements()["documents"].values()}


def test_requirement_rules_use_known_circumstances():
    requirements = load_requirements()
    known = set(requirements["circumstances"])
    for rule in requirements["documents"].values():
        assert set(rule["needed_for"]) <= known | {"always"}
        assert set(rule.get("not_for", [])) <= known
        assert "only_with" not in rule or rule["only_with"] in known


def test_document_check_fields_are_consistent():
    requirements = load_requirements()
    facts = set(requirements["claim_facts"])
    for kind, rule in requirements["documents"].items():
        fields = rule["fields"]
        dates = rule.get("dates", {})
        assert len(fields) == len(set(fields)), kind
        assert set(dates) <= set(fields) - facts, kind
        assert set(dates.values()) <= set(requirements["date_rules"]), kind
        # Every date is checked, and code only verifies what it can match to the claim.
        assert {f for f in fields if f.endswith("_date")} - facts == {f for f in dates if f.endswith("_date")}, kind
        assert rule.get("handler_only") or facts & set(fields), kind


def test_every_policy_is_chunked_with_a_valid_approval_setting():
    chunks = load_chunks()
    assert {c.metadata["source"] for c in chunks} == {p.name for p in POLICIES_DIR.glob("*.md")}
    assert {c.metadata["approval"] for c in chunks} == {"automatic", "handler"}


def test_evaluation_questions_point_to_real_sections():
    cases = yaml.safe_load((POLICIES_DIR.parent / "questions.yaml").read_text(encoding="utf-8"))
    assert {c["section"] for c in cases} <= {c.metadata["section"] for c in load_chunks()}


def test_saved_index_finds_a_chunk_by_its_text(embeddings):
    build_index(embeddings)
    target = load_chunks()[5]
    result = search(load_index(embeddings), target.page_content)[0]
    assert result["text"] == target.page_content
    assert result["score"] == pytest.approx(1, abs=0.01)


def test_changed_policies_need_a_new_index(embeddings, monkeypatch):
    build_index(embeddings)
    monkeypatch.setattr(search_module, "load_chunks", lambda: load_chunks()[1:])
    with pytest.raises(FileNotFoundError, match="build"):
        load_index(embeddings)


def test_facts_ask_only_for_what_is_still_needed(embeddings):
    store = build_index(embeddings)
    documents = [doc("claim_form"), doc("drivers_license", "pending"), doc("police_report", "rejected")]
    claim = Claim(
        claim_id="CLM-2026-00041", team_id="team-1", policyholder_name="Sam Lee", circumstances={"collision"},
        stage_entered_at=NOW, clock_started_at=NOW,
    )
    facts = gather_facts(store, "Which forms do you still need?", claim, iter(documents))
    assert [d["type"] for d in facts["documents"]["verified"]] == ["claim_form"]
    assert [d["type"] for d in facts["send"]] == ["damage_photos", "repair_estimate"]
    assert [d["type"] for d in facts["resend"]] == ["police_report"]
    assert facts["being_checked"] == ["Driver's license"]
    assert facts["accepted"] == ["Claim form"]
    assert "itemized" in facts["send"][1]["instructions"]
    assert len(facts["passages"]) == 4
