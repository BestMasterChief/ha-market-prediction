"""Exchange time handling. Calendar construction runs in the HA executor."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from .const import MARKETS

WEEKEND = "Weekend"
HOLIDAY = "Market holiday"
CLOSED = "Market closed"
PRE = "Pre-market"
LIVE = "Market open"
MAX_DELAY = timedelta(minutes=35)
FINAL_DELAY = timedelta(minutes=30)
UK_TIMES = ((6, 0), (7, 45), (10, 0), (12, 0), (15, 0))


@dataclass(frozen=True, slots=True)
class Session:
    day: date
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class Window:
    status: str
    session: Session | None
    previous: Session
    following: Session

    @property
    def active(self) -> bool:
        return self.status in (LIVE, PRE)


@lru_cache(maxsize=24)
def schedule(name: str, month: date) -> tuple[str, tuple[Session, ...]]:
    """Use product-specific trading hours including early closes and DST."""
    import pandas_market_calendars as calendars

    calendar = calendars.get_calendar(name)
    frame = calendar.schedule(month - timedelta(days=31), month + timedelta(days=65))
    sessions = tuple(
        Session(day.date(), start.to_pydatetime(), end.to_pydatetime())
        for day, start, end in frame[["market_open", "market_close"]].itertuples(
            name=None
        )
    )
    return str(calendar.tz), sessions


def window(name: str, now: datetime) -> Window:
    tz, sessions = schedule(name, now.date().replace(day=1))
    local = now.astimezone(ZoneInfo(tz)).date()
    # A futures session labelled Monday can open on Sunday evening.
    current = next((s for s in sessions if s.start <= now < s.end), None)
    following = next(s for s in sessions if s.start > now)
    previous = next(s for s in reversed(sessions) if s.end <= now)
    if current is not None:
        return Window(LIVE, current, previous, following)
    if following.day == local:
        return Window(PRE, following, previous, following)
    if local.weekday() >= 5:
        return Window(WEEKEND, None, previous, following)
    if previous.day != local:
        return Window(HOLIDAY, None, previous, following)
    return Window(CLOSED, None, previous, following)


def london_time(now: datetime) -> datetime:
    return now.astimezone(ZoneInfo("Europe/London"))


def morning_slot(now: datetime) -> bool:
    local = london_time(now)
    return local.weekday() < 5 and time(7, 45) <= local.time() < time(7, 55)


def next_update(now: datetime) -> datetime:
    """Earliest boundary, pre-notification run or reassessment, in UTC."""
    local = london_time(now)
    candidates = []
    # A short margin accommodates delayed Tokyo closing timestamps in UK summer.
    for offset in range(8):
        day = local.date() + timedelta(days=offset)
        times = ((0, 0),) + (UK_TIMES if day.weekday() < 5 else ())
        candidates.extend(
            datetime.combine(
                day, time(h, m, 30 if (h, m) == (7, 45) else 0), local.tzinfo
            ).astimezone(UTC)
            for h, m in times
        )
    for name in {market.calendar for market in MARKETS.values()}:
        tz, sessions = schedule(name, now.date().replace(day=1))
        zone = ZoneInfo(tz)
        tomorrow = now.astimezone(zone).date() + timedelta(days=1)
        candidates.append(datetime.combine(tomorrow, time.min, zone).astimezone(UTC))
        for session in sessions:
            if session.end + FINAL_DELAY <= now:
                continue
            candidates.extend(
                (
                    session.start + timedelta(minutes=20),
                    session.end,
                    session.end + FINAL_DELAY,
                )
            )
            if name == "NYSE":
                candidates.append(session.start - timedelta(minutes=15))
            if name.startswith("CME"):
                candidates.append(session.start + timedelta(seconds=30))
    return min(moment for moment in candidates if moment > now)
