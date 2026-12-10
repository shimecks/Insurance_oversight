"""Database tables. Each row keeps the whole shared model as JSON in `data`.

The other columns exist only for searching and sorting, so a new model field needs no table change.
"""

from sqlalchemy import JSON, Boolean, Column, DateTime, Index, Integer, MetaData, String, Table

metadata = MetaData()


def _data() -> Column:
    return Column("data", JSON, nullable=False)


teams = Table("teams", metadata, Column("team_id", String, primary_key=True), _data())

users = Table(
    "users", metadata,
    Column("user_id", String, primary_key=True),
    Column("team_id", String, nullable=False, index=True),
    _data(),
)

claims = Table(
    "claims", metadata,
    Column("claim_id", String, primary_key=True),
    Column("team_id", String, nullable=False, index=True),
    Column("handler_id", String, index=True),
    _data(),
)

briefs = Table("briefs", metadata, Column("claim_id", String, primary_key=True), _data())

open_items = Table(
    "open_items", metadata,
    Column("item_id", String, primary_key=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    _data(),
)

documents = Table(
    "documents", metadata,
    Column("document_id", String, primary_key=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
    _data(),
)

emails = Table(
    "emails", metadata,
    Column("email_id", String, primary_key=True),
    Column("claim_id", String, index=True),
    Column("sent_at", DateTime(timezone=True), nullable=False),
    Column("is_new", Boolean, nullable=False, index=True),
    _data(),
)

drafts = Table(
    "drafts", metadata,
    Column("draft_id", String, primary_key=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    _data(),
)

timeline = Table(
    "timeline", metadata,
    Column("position", Integer, primary_key=True, autoincrement=True),  # orders events at the same moment
    Column("key", String, nullable=False, unique=True),
    Column("claim_id", String, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    _data(),
    Index("timeline_by_claim", "claim_id", "occurred_at"),
)

simulation = Table("simulation", metadata, Column("id", Integer, primary_key=True), _data())
