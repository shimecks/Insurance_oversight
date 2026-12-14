"""Reads and writes claims. Other code calls this and writes no SQL of its own."""

import os
from collections.abc import Iterable
from datetime import UTC
from pathlib import Path

from sqlalchemy import Connection, Table, create_engine, delete, event, select, update
from sqlalchemy.dialects.sqlite import insert  # Postgres has the same function in its own dialect

from claims.data import tables as t
from claims.data.views import ClaimDetail, ClaimSummary, Dataset, ResponseTime, Simulation
from claims.models import Claim, ClaimBrief, Direction, Document, Email, EmailDraft, Model, OpenItem, Role, Team, TimelineEvent, User

# `CLAIMS_DB` moves it, as the hosted demo does onto its volume. `runs.db` always sits beside it.
DEFAULT_PATH = Path(os.environ.get("CLAIMS_DB") or Path(__file__).parents[3] / "data" / "claims.db")


def _row(model: Model, **columns) -> dict:
    return {**columns, "data": model.model_dump(mode="json")}


def _claim_row(claim: Claim) -> dict:
    return _row(claim, claim_id=claim.claim_id, team_id=claim.team_id, handler_id=claim.handler_id)


def _item_row(item: OpenItem) -> dict:
    return _row(item, item_id=item.item_id, claim_id=item.claim_id, opened_at=item.opened_at.astimezone(UTC))


def _document_row(document: Document) -> dict:
    return _row(
        document,
        document_id=document.document_id,
        claim_id=document.claim_id,
        received_at=document.received_at.astimezone(UTC),
    )


def _email_row(email: Email, is_new: bool) -> dict:
    return _row(
        email,
        email_id=email.email_id,
        claim_id=email.claim_id,
        sent_at=email.sent_at.astimezone(UTC),
        is_new=is_new,
    )


def _draft_row(draft: EmailDraft) -> dict:
    return _row(
        draft, draft_id=draft.draft_id, claim_id=draft.claim_id, created_at=draft.created_at.astimezone(UTC)
    )


def _event_row(entry: TimelineEvent) -> dict:
    return _row(entry, key=entry.key, claim_id=entry.claim_id, occurred_at=entry.occurred_at.astimezone(UTC))


def _upsert(connection: Connection, table: Table, row: dict) -> None:
    statement = insert(table).values(row)
    connection.execute(statement.on_conflict_do_update(index_elements=list(table.primary_key), set_=row))


class ClaimStore:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Wait up to 30 seconds for another writer, because claim agents run in parallel.
        self._engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 30})

        @event.listens_for(self._engine, "connect")
        def allow_reads_during_writes(connection, _record):
            connection.execute("PRAGMA journal_mode=WAL")

        t.metadata.create_all(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    # People

    def get_team(self, team_id: str) -> Team | None:
        with self._engine.connect() as connection:
            data = connection.scalar(select(t.teams.c.data).where(t.teams.c.team_id == team_id))
        return Team.model_validate(data) if data else None

    def save_team(self, team: Team) -> None:
        with self._engine.begin() as connection:
            _upsert(connection, t.teams, _row(team, team_id=team.team_id))

    def list_users(self, team_id: str) -> list[User]:
        query = select(t.users.c.data).where(t.users.c.team_id == team_id).order_by(t.users.c.user_id)
        with self._engine.connect() as connection:
            return [User.model_validate(data) for data in connection.scalars(query)]

    def list_handlers(self, team_id: str) -> list[User]:
        return [user for user in self.list_users(team_id) if user.role == Role.HANDLER]

    # Claims

    def list_claims(self, team_id: str) -> list[ClaimSummary]:
        query = (
            select(t.claims.c.data, t.users.c.data)
            .outerjoin(t.users, t.users.c.user_id == t.claims.c.handler_id)
            .where(t.claims.c.team_id == team_id)
            .order_by(t.claims.c.claim_id)
        )
        with self._engine.connect() as connection:
            return [ClaimSummary(claim=claim, handler=handler) for claim, handler in connection.execute(query)]

    def get_claim(self, claim_id: str) -> ClaimDetail | None:
        with self._engine.connect() as connection:
            found = connection.execute(
                select(t.claims.c.data, t.users.c.data)
                .outerjoin(t.users, t.users.c.user_id == t.claims.c.handler_id)
                .where(t.claims.c.claim_id == claim_id)
            ).first()
            if found is None:
                return None

            def rows(table: Table, *order) -> list[dict]:
                query = select(table.c.data).where(table.c.claim_id == claim_id).order_by(*order)
                return list(connection.scalars(query))

            claim, handler = found
            return ClaimDetail(
                claim=claim,
                handler=handler,
                brief=next(iter(rows(t.briefs)), None),
                documents=rows(t.documents, t.documents.c.received_at, t.documents.c.document_id),
                emails=rows(t.emails, t.emails.c.sent_at, t.emails.c.email_id),
                timeline=rows(t.timeline, t.timeline.c.occurred_at, t.timeline.c.position),
            )

    def append_event(
        self, entry: TimelineEvent, claim: Claim | None = None, draft: EmailDraft | None = None
    ) -> bool:
        """Record an event once. Returns False, and changes nothing, if its key was already recorded.

        Pass the updated claim or draft to save them together, so a retry can't apply the same change twice.
        """
        for changed in (claim, draft):
            if changed and changed.claim_id != entry.claim_id:
                raise ValueError(f"An event for {entry.claim_id} can't update {changed.claim_id}")
        statement = (
            insert(t.timeline)
            .values(_event_row(entry))
            .on_conflict_do_nothing(index_elements=["key"])
            .returning(t.timeline.c.position)
        )
        with self._engine.begin() as connection:
            if connection.scalar(statement) is None:
                return False
            if claim:
                _upsert(connection, t.claims, _claim_row(claim))
            if draft:
                _upsert(connection, t.drafts, _draft_row(draft))
            return True

    def list_events_since(self, claim_id: str, key: str | None) -> list[TimelineEvent]:
        """Events recorded after the one with this key, in the order they were recorded. All of them if None."""
        query = select(t.timeline.c.data).where(t.timeline.c.claim_id == claim_id).order_by(t.timeline.c.position)
        with self._engine.connect() as connection:
            if key is not None:
                position = connection.scalar(
                    select(t.timeline.c.position).where(t.timeline.c.key == key, t.timeline.c.claim_id == claim_id)
                )
                if position is None:
                    raise KeyError(f"{claim_id} has no event {key}")
                query = query.where(t.timeline.c.position > position)
            return [TimelineEvent.model_validate(data) for data in connection.scalars(query)]

    def save_brief(self, brief: ClaimBrief, items: Iterable[OpenItem] = ()) -> None:
        """Save the brief and any changed open items together."""
        items = list(items)
        if any(item.claim_id != brief.claim_id for item in items):
            raise ValueError(f"Some items don't belong to {brief.claim_id}")
        with self._engine.begin() as connection:
            _upsert(connection, t.briefs, _row(brief, claim_id=brief.claim_id))
            for item in items:
                _upsert(connection, t.open_items, _item_row(item))

    def list_items(self, claim_id: str) -> list[OpenItem]:
        """Promises and questions, oldest first, including settled ones."""
        query = (
            select(t.open_items.c.data)
            .where(t.open_items.c.claim_id == claim_id)
            .order_by(t.open_items.c.opened_at, t.open_items.c.item_id)
        )
        with self._engine.connect() as connection:
            return [OpenItem.model_validate(data) for data in connection.scalars(query)]

    def save_document(self, document: Document) -> None:
        with self._engine.begin() as connection:
            _upsert(connection, t.documents, _document_row(document))

    # Emails

    def list_new_emails(self) -> list[Email]:
        """Emails no agent has processed yet, oldest first. Includes those with no claim ID."""
        return self._find_emails(t.emails.c.is_new)

    def get_new_emails(self, email_ids: Iterable[str]) -> list[Email]:
        """Those of the given emails that are still unprocessed, oldest first."""
        return self._find_emails(t.emails.c.is_new, t.emails.c.email_id.in_(list(email_ids)))

    def list_unmatched_emails(self) -> list[Email]:
        """Processed emails that matched no claim, oldest first. A person has to pick the claim."""
        return self._find_emails(~t.emails.c.is_new, t.emails.c.claim_id.is_(None))

    def _find_emails(self, *conditions) -> list[Email]:
        query = select(t.emails.c.data).where(*conditions).order_by(t.emails.c.sent_at, t.emails.c.email_id)
        with self._engine.connect() as connection:
            return [Email.model_validate(data) for data in connection.scalars(query)]

    def add_email(self, email: Email, *, is_new: bool) -> bool:
        """Save an email once. Returns False if its ID was already saved."""
        statement = (
            insert(t.emails)
            .values(_email_row(email, is_new))
            .on_conflict_do_nothing(index_elements=["email_id"])
            .returning(t.emails.c.email_id)
        )
        with self._engine.begin() as connection:
            return connection.scalar(statement) is not None

    def mark_email_processed(self, email_id: str, claim_id: str | None = None) -> None:
        """Take an email out of the inbox and file it under its claim, or under none if it had no match."""
        with self._engine.begin() as connection:
            data = connection.scalar(select(t.emails.c.data).where(t.emails.c.email_id == email_id))
            if data is None:
                raise KeyError(f"Unknown email: {email_id}")
            email = Email.model_validate(data).evolve(claim_id=claim_id)
            connection.execute(
                update(t.emails).where(t.emails.c.email_id == email_id).values(_email_row(email, is_new=False))
            )

    def return_to_inbox(self, email_id: str, claim_id: str) -> None:
        """File an unmatched email under the claim a person picked, and mark it as new for that claim's agent."""
        with self._engine.begin() as connection:
            data = connection.scalar(select(t.emails.c.data).where(t.emails.c.email_id == email_id))
            if data is None:
                raise KeyError(f"Unknown email: {email_id}")
            if connection.scalar(select(t.claims.c.claim_id).where(t.claims.c.claim_id == claim_id)) is None:
                raise KeyError(f"Unknown claim: {claim_id}")
            email = Email.model_validate(data).evolve(claim_id=claim_id)
            # The condition is part of the update, so two people can't file the same email twice.
            changed = connection.execute(
                update(t.emails)
                .where(t.emails.c.email_id == email_id, t.emails.c.claim_id.is_(None))
                .values(_email_row(email, is_new=True))
            )
            if changed.rowcount == 0:
                raise ValueError(f"{email_id} already has a claim")

    def list_response_times(self, team_id: str) -> list[ResponseTime]:
        """Pair each incoming email with the first answer from a person on the team.

        An event that answers an email names it in `data["answers_email_id"]`. Emails the agent answered
        alone are left out, as are machine-sent emails, because they never needed the handler.
        """
        email_query = (
            select(t.emails.c.data, t.claims.c.handler_id)
            .join(t.claims, t.claims.c.claim_id == t.emails.c.claim_id)
            .where(t.claims.c.team_id == team_id, t.claims.c.handler_id.is_not(None))
            .order_by(t.emails.c.sent_at, t.emails.c.email_id)
        )
        answer_query = (
            select(t.timeline.c.data)
            .join(t.claims, t.claims.c.claim_id == t.timeline.c.claim_id)
            .where(
                t.claims.c.team_id == team_id,
                t.timeline.c.data[("data", "answers_email_id")].as_string().is_not(None),
            )
            .order_by(t.timeline.c.occurred_at, t.timeline.c.position)
        )
        with self._engine.connect() as connection:
            emails = [(Email.model_validate(data), handler_id) for data, handler_id in connection.execute(email_query)]
            answers = [TimelineEvent.model_validate(data) for data in connection.scalars(answer_query)]

        team = {user.user_id for user in self.list_users(team_id)}
        answered_at = {}
        answered_by_agent = set()
        for answer in answers:
            email_id = answer.data["answers_email_id"]
            if answer.actor in team:
                answered_at.setdefault(email_id, answer.occurred_at)
            else:
                answered_by_agent.add(email_id)

        return [
            ResponseTime(
                claim_id=email.claim_id,
                handler_id=handler_id,
                email_id=email.email_id,
                received_at=email.sent_at,
                answered_at=answered_at.get(email.email_id),
            )
            for email, handler_id in emails
            if email.direction == Direction.INBOUND
            and not email.is_automated
            and (email.email_id in answered_at or email.email_id not in answered_by_agent)
        ]

    # Drafts

    def save_draft(self, draft: EmailDraft) -> None:
        with self._engine.begin() as connection:
            _upsert(connection, t.drafts, _draft_row(draft))

    def get_draft(self, draft_id: str) -> EmailDraft | None:
        with self._engine.connect() as connection:
            data = connection.scalar(select(t.drafts.c.data).where(t.drafts.c.draft_id == draft_id))
        return EmailDraft.model_validate(data) if data else None

    def list_drafts(self, claim_id: str | None = None, team_id: str | None = None) -> list[EmailDraft]:
        """Drafts, oldest first. Filters by claim, team or both."""
        query = select(t.drafts.c.data).order_by(t.drafts.c.created_at, t.drafts.c.draft_id)
        if claim_id:
            query = query.where(t.drafts.c.claim_id == claim_id)
        if team_id:
            query = query.join(t.claims, t.claims.c.claim_id == t.drafts.c.claim_id).where(t.claims.c.team_id == team_id)
        with self._engine.connect() as connection:
            return [EmailDraft.model_validate(data) for data in connection.scalars(query)]

    # Simulator

    def get_simulation(self) -> Simulation | None:
        with self._engine.connect() as connection:
            data = connection.scalar(select(t.simulation.c.data))
        return Simulation.model_validate(data) if data else None

    def save_simulation(self, simulation: Simulation) -> None:
        with self._engine.begin() as connection:
            _upsert(connection, t.simulation, _row(simulation, id=1))

    # Reset

    def replace_all(self, dataset: Dataset) -> None:
        """Replace the whole database in one transaction, so a failure leaves the old data in place."""
        rows = {
            t.teams: [_row(team, team_id=team.team_id) for team in dataset.teams],
            t.users: [_row(user, user_id=user.user_id, team_id=user.team_id) for user in dataset.users],
            t.claims: [_claim_row(claim) for claim in dataset.claims],
            t.briefs: [_row(brief, claim_id=brief.claim_id) for brief in dataset.briefs],
            t.open_items: [_item_row(item) for item in dataset.open_items],
            t.documents: [_document_row(document) for document in dataset.documents],
            t.emails: [
                *(_email_row(email, is_new=False) for email in dataset.emails),
                *(_email_row(email, is_new=True) for email in dataset.new_emails),
            ],
            t.drafts: [_draft_row(draft) for draft in dataset.drafts],
            t.timeline: [_event_row(entry) for entry in dataset.events],
            t.simulation: [_row(dataset.simulation, id=1)],
        }
        with self._engine.begin() as connection:
            for table, values in rows.items():
                connection.execute(delete(table))
                if values:
                    connection.execute(table.insert(), values)
