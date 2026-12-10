"""Commands: build the index, ask it a question, or measure how well it finds answers."""

import argparse
from pathlib import Path

import yaml

from claims.knowledge.search import build_index, load_index, search


def evaluate(store) -> None:
    cases = yaml.safe_load((Path(__file__).parent / "questions.yaml").read_text(encoding="utf-8"))
    first = in_top_4 = 0
    for case in cases:
        results = search(store, case["question"])
        sections = [r["section"] for r in results]
        first += sections[0] == case["section"]
        in_top_4 += case["section"] in sections
        if sections[0] != case["section"]:
            print(f"- {case['question']}\n    expected {case['section']!r}, got {sections}")
    print(f"First result correct: {first}/{len(cases)}. In the top 4: {in_top_4}/{len(cases)}.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.knowledge", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="embed the policies")
    commands.add_parser("evaluate", help="run the test questions")
    commands.add_parser("ask", help="search the policies").add_argument("question")
    args = parser.parse_args()

    if args.command == "build":
        print(f"Embedded {len(build_index().store)} chunks.")
    elif args.command == "evaluate":
        evaluate(load_index())
    else:
        for result in search(load_index(), args.question):
            print(f"[{result['score']}] {result['source']} ({result['approval']})\n{result['text']}\n")


if __name__ == "__main__":
    main()
