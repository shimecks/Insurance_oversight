"""Business time and calendar days, both in the configured time zone.

Business time counts whole days from midnight to midnight and skips weekends and holidays.
One business day after Friday at 14:00 is Monday at 14:00.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from claims.rules.config import RulesConfig

ONE_DAY = timedelta(days=1)


def local_date(at: datetime, config: RulesConfig) -> date:
    return at.astimezone(ZoneInfo(config.timezone)).date()


def is_business_day(day: date, config: RulesConfig) -> bool:
    return day.weekday() < 5 and day not in config.holidays


def add_business_days(start: datetime, days: float, config: RulesConfig) -> datetime:
    zone = ZoneInfo(config.timezone)
    moment = start.astimezone(zone).replace(tzinfo=None)  # wall time, so clock changes don't matter
    remaining = timedelta(days=days)
    while True:
        midnight = _next_midnight(moment)
        if is_business_day(moment.date(), config):
            if remaining <= midnight - moment:
                return (moment + remaining).replace(tzinfo=zone).astimezone(UTC)
            remaining -= midnight - moment
        moment = midnight


def business_days_between(start: datetime, end: datetime, config: RulesConfig) -> float:
    zone = ZoneInfo(config.timezone)
    moment = start.astimezone(zone).replace(tzinfo=None)
    last = end.astimezone(zone).replace(tzinfo=None)
    total = timedelta()
    while moment < last:
        stop = min(_next_midnight(moment), last)
        if is_business_day(moment.date(), config):
            total += stop - moment
        moment = stop
    return total / ONE_DAY


def _next_midnight(moment: datetime) -> datetime:
    return datetime.combine(moment.date() + ONE_DAY, time.min)
