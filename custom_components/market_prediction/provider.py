"""Validate provider data in a worker thread. No HA I/O here."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from math import isfinite

from .model import Bar
from .sessions import MAX_DELAY, Session


class StaleData(ValueError):
    """The expected session or a trustworthy live timestamp is missing."""


@dataclass(frozen=True, slots=True)
class Quote:
    price: float
    stamp: datetime
    source: str


@dataclass(frozen=True, slots=True)
class Prices:
    bars: tuple[Bar, ...]
    quote: Quote | None


def _positive(value):
    return isfinite(value) and value > 0


def daily_bars(frame) -> tuple[Bar, ...]:
    """Keep exchange-local date labels, validating after dropping missing prices."""
    if frame is None or frame.empty:
        raise ValueError("No history")
    frame = frame.sort_index()
    rows = []
    for row in frame.itertuples():
        day = row.Index.date()
        if rows and day <= rows[-1].day:
            raise ValueError("Duplicate or unordered session")
        prices = tuple(float(getattr(row, k)) for k in ("Open", "Close", "High", "Low"))
        if not all(_positive(v) for v in prices):
            continue
        volume = float(getattr(row, "Volume", 0))
        rows.append(Bar(day, *prices, volume if isfinite(volume) and volume > 0 else 0))
    if not rows:
        raise ValueError("No valid daily prices")
    return tuple(rows)


def _quote(price, stamp, source):
    if isinstance(stamp, (int, float)):
        stamp = datetime.fromtimestamp(stamp, UTC)
    if hasattr(stamp, "to_pydatetime"):
        stamp = stamp.to_pydatetime()
    if not isinstance(stamp, datetime) or stamp.tzinfo is None:
        return None
    if price is None or not _positive(float(price)):
        return None
    return Quote(float(price), stamp.astimezone(UTC), source)


def timely(quote, session, now):
    return bool(
        quote
        and session.start <= quote.stamp <= now < session.end
        and now - quote.stamp <= MAX_DELAY
    )


def download(symbol: str, live: Session | None, now: datetime) -> Prices:
    """Prefer a timestamped quote. A daily date label is never a live price time."""
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    frame = ticker.history(period="5y", interval="1d", auto_adjust=False, timeout=10)
    bars = daily_bars(frame)
    meta = ticker.history_metadata or {}
    quote = _quote(
        meta.get("regularMarketPrice"), meta.get("regularMarketTime"), "quote"
    )
    if live and not timely(quote, live, now):
        intraday = ticker.history(
            period="5d", interval="5m", auto_adjust=False, timeout=10
        )
        if intraday is not None and not intraday.empty:
            intraday = intraday.dropna(subset=["Close"]).sort_index()
            # Yahoo stamps the start. Do not consume the still-forming candle.
            for stamp, value in reversed(list(intraday["Close"].tail(10).items())):
                alt = _quote(value, stamp, "5m")
                if timely(alt, live, now) and alt.stamp + timedelta(minutes=5) <= now:
                    quote = alt
                    break
    return Prices(bars, quote)


def through(prices: Prices, day: date) -> tuple[Bar, ...]:
    bars = tuple(b for b in prices.bars if b.day <= day)
    if not bars or bars[-1].day != day:
        raise StaleData("Missing completed session")
    return bars
