"""Measure accuracy, cost and speed with the real LLM: python -m claims.evaluation [--agents 1 5 25]

Uses its own temporary databases, so the demo is not touched. Writes RESULTS.md next to this file.
"""

import argparse
import logging
import sys
from pathlib import Path
from typing import get_args

from claims.agent import tracing
from claims.agent.llm import model_name
from claims.evaluation.score import Measure, Result, SetName, evaluate
from claims.rules import SystemClock

REPORT = Path(__file__).with_name("RESULTS.md")
SETS: tuple[SetName, ...] = ("held_out", "sample")
TITLES = {"held_out": "Held-out emails", "sample": "Sample inbox"}
MEASURES = {
    "claim": "Right claim, or human review",
    "stage": "Right stage",
    "next_actor": "Right next actor",
    "sensitive_topics": "Exact sensitive topics",
    "is_automated": "Automated email recognized",
}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.evaluation", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agents", type=int, nargs="+", default=[1, 5, 25])
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.ERROR)
    tracing.tracing_is_on = lambda: False  # test runs would hide the demo's traces

    results = []
    for name in SETS:
        for agents in args.agents:
            results.append(evaluate(name, agents))
            run = results[-1].run
            print(f"{TITLES[name]}, {agents} agents: {run.seconds:.0f} s, ${run.cost_usd:.4f}, {run.failed} failed")
    report = write_report(results)
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    print(f"\n{report}")


def write_report(results: list[Result]) -> str:
    lines = [
        "# Evaluation results", "",
        f"Model: `{model_name()}`. Run on {SystemClock().now():%B %d, %Y}. Created by `python -m claims.evaluation`.", "",
        "- **Held-out emails** were never used to adjust the agent's instructions, so they are the fairer score.",
        "- **Sample inbox** emails were used to adjust the instructions, so expect a higher score.",
        "- Both sets are small and synthetic. One email is worth several percentage points.", "",
    ]
    for name in SETS:
        runs = [result for result in results if result.set_name == name]
        if runs:
            lines += [f"## {TITLES[name]}", "", *_table(runs), "", *_misses(runs), ""]
    return "\n".join(lines).rstrip() + "\n"


def _table(runs: list[Result]) -> list[str]:
    def row(label: str, values: list[str]) -> str:
        return f"| {label} | {' | '.join(values)} |"

    rows = [row("Measure", [f"{r.run.max_concurrency} agent{'s' * (r.run.max_concurrency > 1)}" for r in runs]),
            "|---" * (len(runs) + 1) + "|"]
    for measure in get_args(Measure.__value__):
        values = []
        for result in runs:
            checks = [check for check in result.checks if check.measure == measure]
            values.append(f"{sum(check.passed for check in checks)} of {len(checks)}")
        rows.append(row(MEASURES[measure], values))
    return rows + [
        row("Emails with a missed sensitive topic", [str(len(r.missed_topics)) for r in runs]),
        row("Sensitive emails answered without a person", [str(len(r.unsafe)) for r in runs]),
        row("Claims worked", [str(r.run.claims) for r in runs]),
        row("Claims failed", [str(r.run.failed) for r in runs]),
        row("Time", [f"{r.run.seconds:.0f} s" for r in runs]),
        row("Cost", [f"${r.run.cost_usd:.4f}" for r in runs]),
        row("Cost for each claim", [f"${r.run.cost_usd / r.run.claims:.5f}" for r in runs]),
    ]


def _misses(runs: list[Result]) -> list[str]:
    """Each wrong answer once, with how many of the runs gave it."""
    seen: dict[tuple[str, str, str, str], int] = {}
    for result in runs:
        for check in result.checks:
            if not check.passed:
                key = (check.email_id, MEASURES[check.measure], check.expected, check.actual)
                seen[key] = seen.get(key, 0) + 1
    if not seen:
        return ["Every answer was right."]
    return ["| Email | Measure | Expected | Actual | Runs |", "|---|---|---|---|---|"] + [
        f"| {email} | {measure} | {expected} | {actual} | {count} of {len(runs)} |"
        for (email, measure, expected, actual), count in sorted(seen.items())
    ]


if __name__ == "__main__":
    main()
