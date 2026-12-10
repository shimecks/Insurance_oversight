from datetime import datetime
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


def at(text: str) -> datetime:
    """A New York time, such as at("2026-03-02 09:00")."""
    return datetime.fromisoformat(text).replace(tzinfo=NEW_YORK)
