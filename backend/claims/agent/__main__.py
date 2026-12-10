"""Work through the new emails, one claim at a time: python -m claims.agent [--email EML-90004] [--path claims.db]"""

import argparse
import sys
from pathlib import Path

from claims.agent.llm import default_llm
from claims.agent.matching import find_claim_id
from claims.agent.tracing import send_traces
from claims.agent.workflow import AgentContext, email_job, run_claim
from claims.data import ClaimStore
from claims.data.store import DEFAULT_PATH
from claims.knowledge.search import load_index
from claims.rules import SimulatedClock, load_config


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.agent", description=__doc__)
    parser.add_argument("--email", nargs="*", help="only these email IDs")
    parser.add_argument("--path", type=Path, default=DEFAULT_PATH, help="database file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows would fail on some characters in an email

    store = ClaimStore(args.path)
    simulation = store.get_simulation()
    if simulation is None:
        raise SystemExit("The database is empty. Run: python -m claims.data load")
    context = AgentContext(
        store=store, llm=default_llm(), policies=load_index(), clock=SimulatedClock(simulation.now),
        config=load_config().evolve(**simulation.limits),
    )

    by_claim: dict[str, list] = {}
    for email in store.list_new_emails():
        if args.email and email.email_id not in args.email:
            continue
        claim_id = find_claim_id(email)
        if claim_id and store.get_claim(claim_id):
            by_claim.setdefault(claim_id, []).append(email)
        else:
            store.mark_email_processed(email.email_id, None)
            print(f"{email.email_id}: no matching claim, so a person must look at it")

    for claim_id, emails in by_claim.items():
        before = store.get_claim(claim_id).claim
        result = run_claim(context, email_job(before, emails, context.clock.now()))
        after = store.get_claim(claim_id).claim
        print(f"\n=== {claim_id}: {', '.join(e.email_id for e in emails)}")
        for reading in result["readings"]:
            print(f"  read: {reading.model_dump(mode='json')}")
        print(f"  stage: {before.stage} -> {after.stage}, waiting on: {before.waiting_on} -> {after.waiting_on}")
        if result["proposal"]:
            print(f"  proposal: {result['proposal'].model_dump(mode='json')}")
        for draft in map(store.get_draft, result["draft_ids"]):
            print(f"  draft: {draft.type}, {draft.status}, {'; '.join(draft.route_reasons)}\n    {draft.subject}")
            print("    " + draft.body.replace("\n", "\n    "))
    send_traces()


if __name__ == "__main__":
    main()
