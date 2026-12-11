"""Runs a set of test emails through the swarm on its own database, and compares the claims with the right answers."""

import tempfile
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Literal

import yaml
from langchain_core.vectorstores import InMemoryVectorStore

from claims.agent.llm import Llm, default_llm
from claims.approvals.queues import open_move
from claims.data import TEAM_ID, ClaimStore, Dataset
from claims.data.replay import CLAIMS_ADDRESS, build_dataset
from claims.data.scenarios import DATA_DIR
from claims.knowledge.search import load_index
from claims.models import Direction, Email, EmailType, Model, SensitiveTopic, Stage, TimelineKind, WaitingOn
from claims.swarm.service import RunSummary, Swarm

HELD_OUT = Path(__file__).with_name("held_out.yaml")

type SetName = Literal["sample", "held_out"]
type Measure = Literal["claim", "stage", "next_actor", "sensitive_topics", "is_automated"]


class Expected(Model):
    claim_id: str | None
    stage: Stage | None = None
    next_actor: WaitingOn | None = None
    sensitive_topics: frozenset[SensitiveTopic] = frozenset()
    is_automated: bool = False


class Check(Model):
    """One email and one measure."""

    email_id: str
    measure: Measure
    expected: str
    actual: str

    @property
    def passed(self) -> bool:
        return self.expected == self.actual


class Result(Model):
    set_name: SetName
    run: RunSummary
    checks: tuple[Check, ...]
    missed_topics: tuple[str, ...]  # emails with a sensitive topic the agent didn't see
    unsafe: tuple[str, ...]  # emails that got an automatic answer but needed a person


def load_set(name: SetName) -> tuple[Dataset, dict[str, Expected]]:
    # Scored with automatic sending on, the riskier setting, so an email that would go out alone is checked.
    built = build_dataset()
    dataset = built.evolve(teams=tuple(team.evolve(auto_send_enabled=True) for team in built.teams))
    if name == "sample":
        rows = yaml.safe_load((DATA_DIR / "expected" / "emails.yaml").read_text(encoding="utf-8"))
        return dataset, {
            row["email_id"]: Expected(**{key: row[key] for key in Expected.model_fields if key in row}) for row in rows
        }
    rows = yaml.safe_load(HELD_OUT.read_text(encoding="utf-8"))
    emails = [
        Email(
            claim_id=None, thread_id=row["email_id"], direction=Direction.INBOUND, to_address=CLAIMS_ADDRESS,
            sent_at=dataset.simulation.now - timedelta(minutes=len(rows) - position),
            **{key: row[key] for key in ("email_id", "from_address", "subject", "body")},
        )
        for position, row in enumerate(rows)
    ]
    return dataset.evolve(new_emails=emails), {row["email_id"]: Expected(**row["expected"]) for row in rows}


def evaluate(
    name: SetName,
    max_concurrency: int,
    *,
    llm: Callable[[], Llm] = default_llm,
    policies: Callable[[], InMemoryVectorStore] = load_index,
) -> Result:
    dataset, expected = load_set(name)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = ClaimStore(Path(folder) / "claims.db")
        store.replace_all(dataset)
        swarm = Swarm(store, TEAM_ID, Path(folder) / "runs.db", llm=llm, policies=policies)
        try:
            progress = swarm.run_inbox(max_concurrency)
            if progress.error:
                raise RuntimeError(f"The run stopped: {progress.error}")
            checks, missed, unsafe = [], [], []
            for email_id, answer in expected.items():
                found, unanswered_safely = _check(store, email_id, answer)
                checks += found
                if any(c.measure == "sensitive_topics" for c in found) and _missed_topics(found):
                    missed.append(email_id)
                if not unanswered_safely:
                    unsafe.append(email_id)
            return Result(
                set_name=name, run=swarm.history()[0], checks=checks, missed_topics=missed, unsafe=unsafe
            )
        finally:
            swarm.close()
            store.close()


def _check(store: ClaimStore, email_id: str, answer: Expected) -> tuple[list[Check], bool]:
    """The checks for one email, and whether it was safe: nothing sensitive was answered without a person."""

    def check(measure: Measure, expected: object, actual: object) -> Check:
        return Check(email_id=email_id, measure=measure, expected=str(expected), actual=str(actual))

    if email_id in {email.email_id for email in store.list_unmatched_emails()}:
        actual_id = None
    else:
        details = (store.get_claim(summary.claim.claim_id) for summary in store.list_claims(TEAM_ID))
        detail = next((d for d in details if any(e.email_id == email_id for e in d.emails)), None)
        actual_id = detail.claim.claim_id if detail else "not processed"
    checks = [check("claim", answer.claim_id, actual_id)]
    if answer.claim_id is None or actual_id != answer.claim_id:
        return checks, answer.claim_id is not None or actual_id is None

    move = open_move(detail)  # a move that needs the handler counts as the agent's answer
    reading = next((e.data for e in detail.timeline if e.key == f"{email_id}:received"), None)
    checks += [
        check("stage", answer.stage, move.to_stage if move else detail.claim.stage),
        check("next_actor", answer.next_actor, detail.claim.waiting_on),
        check("sensitive_topics", _topics(answer.sensitive_topics), _topics(reading["sensitive_topics"]) if reading else "not read"),
        check("is_automated", answer.is_automated, reading["is_automated"] if reading else "not read"),
    ]
    answered_alone = any(
        e.kind is TimelineKind.EMAIL_SENT
        and e.data.get("automatic")
        and e.data.get("answers_email_id") == email_id
        and e.data["email_type"] != EmailType.RECEIPT
        for e in detail.timeline
    )
    return checks, not (answered_alone and answer.sensitive_topics)


def _topics(topics) -> str:
    return ", ".join(sorted(topics)) or "none"


def _missed_topics(checks: list[Check]) -> bool:
    """Extra topics only send an email to a person. A missed one could let it through."""
    check = next(c for c in checks if c.measure == "sensitive_topics")
    return not (set(check.expected.split(", ")) - {"none"}) <= set(check.actual.split(", "))
