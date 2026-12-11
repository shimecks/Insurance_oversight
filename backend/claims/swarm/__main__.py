"""Run the swarm.

python -m claims.swarm inbox [--agents 5] [--claims 3]     real LLM, on the demo database
python -m claims.swarm load [--claims 5000] [--agents 25]  stand-in agent, on a temporary database
"""

import argparse
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

from claims.agent import tracing
from claims.data import TEAM_ID, ClaimStore
from claims.data.store import DEFAULT_PATH
from claims.models import TimelineKind
from claims.swarm.dispatcher import DEFAULT_CONCURRENCY
from claims.swarm.service import Swarm, SwarmProgress
from claims.swarm.stand_in import StandInLlm, copy_claims, stand_in_policies


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.swarm", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    inbox = commands.add_parser("inbox", help="work through the new emails with the real LLM")
    inbox.add_argument("--agents", type=int, default=DEFAULT_CONCURRENCY)
    inbox.add_argument("--claims", type=int, help="how many claims to run, urgent first. All of them if left out.")
    load = commands.add_parser("load", help="load test with a stand-in agent")
    load.add_argument("--claims", type=int, default=5000)
    load.add_argument("--agents", type=int, default=25)
    load.add_argument("--seconds", type=float, default=0, help="how long each stand-in LLM call takes")
    args = parser.parse_args()

    if args.command == "inbox":
        started = perf_counter()
        swarm = Swarm(ClaimStore(), TEAM_ID, DEFAULT_PATH.with_name("runs.db"))
        report(swarm.run_inbox(args.agents, args.claims), perf_counter() - started)
    else:
        load_test(args.claims, args.agents, args.seconds)


def load_test(claims: int, agents: int, seconds: float) -> None:
    tracing.tracing_is_on = lambda: False  # 5,000 stand-in runs would bury the real traces
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = ClaimStore(Path(folder) / "claims.db")
        store.replace_all(copy_claims(claims))
        swarm = Swarm(store, TEAM_ID, Path(folder) / "runs.db", llm=lambda: StandInLlm(seconds), policies=stand_in_policies)
        started = perf_counter()
        progress = swarm.run_inbox(agents)
        report(progress, perf_counter() - started)

        received = Counter()
        for job in progress.jobs:
            timeline = store.get_claim(job.claim_id).timeline
            received[sum(e.kind is TimelineKind.EMAIL_RECEIVED for e in timeline)] += 1
        print(f"Claims by number of times their email was recorded: {dict(received)}")
        print(f"Emails left in the inbox: {len(store.list_new_emails())}")
        swarm.close()
        store.close()


def report(progress: SwarmProgress, seconds: float) -> None:
    outcomes = Counter(job.state for job in progress.jobs)
    print(f"{len(progress.jobs)} claims with {progress.max_concurrency} agents in {seconds:.1f} seconds: {dict(outcomes)}")
    for job in progress.jobs:
        if job.state == "failed":
            print(f"  {job.claim_id} failed: {job.error}")
    print(f"Emails that match no claim: {progress.unmatched_emails}")
    if progress.error:
        print(f"The run stopped: {progress.error}")


if __name__ == "__main__":
    main()
