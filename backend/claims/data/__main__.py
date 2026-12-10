"""Commands: load the synthetic dataset, or recreate its JSON documents."""

import argparse
from collections import Counter
from pathlib import Path

from claims.data.documents import create_documents, write_documents
from claims.data.replay import load_dataset
from claims.data.scenarios import read_claims, read_new_emails
from claims.data.store import DEFAULT_PATH
from claims.rules import assess, load_config


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m claims.data", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("load", help="replace the database with the original dataset")
    load.add_argument("--path", type=Path, default=DEFAULT_PATH, help="database file")
    commands.add_parser("documents", help="recreate data/documents after editing a claim or new email")
    args = parser.parse_args()

    if args.command == "documents":
        documents = create_documents(read_claims(), read_new_emails())
        write_documents(documents)
        print(f"Wrote {len(documents)} documents.")
        return

    dataset = load_dataset(args.path)
    statuses = Counter(assess(c, dataset.simulation.now, load_config()).status.value for c in dataset.claims)
    print(f"Loaded {len(dataset.claims)} claims, {len(dataset.documents)} documents, {len(dataset.emails)} emails "
          f"and {len(dataset.new_emails)} new emails into {args.path}")
    print(", ".join(f"{status}: {count}" for status, count in sorted(statuses.items())))


if __name__ == "__main__":
    main()
