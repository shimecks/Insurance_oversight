"""Rebuild one claim's brief from its whole history, when a person sees it is wrong. Agents never do this.

python -m claims.agent.rebuild CLM-2026-00012 [--path claims.db]
"""

import argparse
import sys
from itertools import batched
from pathlib import Path

from pydantic import BaseModel, Field

from claims.agent.llm import Llm, default_llm
from claims.agent.steps import BRIEF, UNTRUSTED, claim_facts
from claims.data import ClaimStore
from claims.data.store import DEFAULT_PATH
from claims.models import ClaimBrief

BATCH = 25


class BriefText(BaseModel):
    brief: str = Field(description=BRIEF)


def rebuild_brief(store: ClaimStore, llm: Llm, claim_id: str) -> ClaimBrief:
    detail = store.get_claim(claim_id)
    if detail is None:
        raise KeyError(f"Unknown claim: {claim_id}")
    events = store.list_events_since(claim_id, None)
    if not events:
        raise ValueError(f"{claim_id} has no history")
    bodies = {email.email_id: email.body for email in detail.emails}
    text = ""
    for batch in batched(events, BATCH):
        facts = {
            "claim": claim_facts(detail.claim),
            "brief": text,
            "next_events": [
                {"at": e.occurred_at, "kind": e.kind, "by": e.actor, "summary": e.summary, "email": bodies.get(e.data.get("email_id"))}
                for e in batch
            ],
        }
        text = llm.ask(BriefText, f"{UNTRUSTED}\n\nUpdate the claim brief with these events, oldest first.", facts).brief
    brief = ClaimBrief(
        claim_id=claim_id, text=text, updated_at=store.get_simulation().now, covers_event=events[-1].key
    )
    store.save_brief(brief)
    return brief


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.agent.rebuild", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("claim_id")
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH, help="database file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(rebuild_brief(ClaimStore(args.path), default_llm(), args.claim_id).text)


if __name__ == "__main__":
    main()
