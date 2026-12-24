"""Pure calculations shared by the coordinator, replay and tests."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import DAILY, MARKETS, MODEL_VERSION, OPEN
from .model import Bar, change, direction, legacy_score, nowcast, premarket
from .provider import Prices, StaleData, through, timely
from .sessions import FINAL_DELAY, LIVE, PRE, Window, window

ASIA = {"^N225": "JPX", "^AXJO": "ASX"}


@dataclass(slots=True)
class Result:
    data: dict
    completed: tuple[Bar, ...] = ()


def inactive(key, period, message, reason=None):
    """Never carry a directional signal through a closure or data failure."""
    market = MARKETS[key]
    return {
        "symbol": market.symbol,
        "market_name": market.name,
        "currency": market.currency,
        "market_status": period.status,
        "data_status": message,
        "prediction": message,
        "cfd_signal": message,
        "direction": None,
        "confidence": None,
        "expected_return_pct": None,
        "stale": bool(reason),
        "error": reason,
        "next_open": period.following.start.isoformat(),
        "model_version": MODEL_VERSION,
    }


def context_ready(name, day, now):
    """Only use a foreign close after it has occurred, never a partial candle."""
    previous = window(name, now).previous
    if previous.day == day and now >= previous.end + timedelta(minutes=10):
        return previous
    return None


def confirmed_context(prices, session, now):
    quote = prices.quote
    if not quote or not session.end - timedelta(minutes=15) <= quote.stamp <= now:
        raise StaleData("Foreign close unconfirmed")
    return through(prices, session.day)


def completed(prices, period, now):
    """Allow time for the final print before reconciling a live prediction."""
    if now < period.previous.end + FINAL_DELAY:
        return tuple(b for b in prices.bars if b.day < period.previous.day)
    return through(prices, period.previous.day)


def analyse(
    key: str,
    period: Window,
    now: datetime,
    prices: Prices,
    contexts: dict,
    target: str,
    threshold: int,
    *,
    proxy=False,
) -> Result:
    """The requested exchange sets the calendar even if its ETF is used."""
    market = MARKETS[key]
    if not period.active:
        return Result(
            inactive(key, period, period.status), completed(prices, period, now)
        )

    session = period.session
    if proxy:
        if not market.proxy or period.status != PRE:
            raise StaleData("Proxy cannot substitute during trading")
        source = window("NYSE", now)
        if source.previous.day < period.previous.day:
            raise StaleData("Proxy is behind the target exchange")
        bars = through(prices, source.previous.day)
        if bars[-1].day >= session.day:
            raise StaleData("Overlapping proxy session")
        contexts = {}
    else:
        source = period
        bars = through(prices, period.previous.day)

    prior = bars[-1]
    opening = None
    price, stamp = prior.close, source.previous.end
    granularity = "daily"
    title = "Pre-market"
    if period.status == LIVE:
        if not timely(prices.quote, session, now):
            raise StaleData("No recent quote in active session")
        price, stamp, granularity = (
            prices.quote.price,
            prices.quote.stamp,
            prices.quote.source,
        )
        # Daily labels refer to the session, including the next day for some futures.
        if prices.bars[-1].day == session.day:
            opening = prices.bars[-1].open
        estimates = nowcast(
            bars, price, opening, (session.end - stamp) / (session.end - session.start)
        )
        title = "Intraday"
        # After the opening print, its direction is an outcome, never a forecast.
        if target == OPEN:
            target = DAILY
        if target not in estimates:
            raise StaleData("Session open missing")
    else:
        estimates = premarket(bars, session.day, tuple(contexts.values()))

    primary = estimates[target]
    side = primary["direction"]
    strength = primary["strength"]
    signal = "neutral"
    if not proxy and strength >= threshold:
        signal = {"UP": "long", "DOWN": "short"}.get(side, "neutral")

    old = legacy_score(bars)
    data = {
        "market_name": market.name,
        "symbol": market.proxy if proxy else market.symbol,
        "currency": "USD" if proxy else market.currency,
        "proxy": proxy,
        "market_status": period.status,
        "data_status": "Proxy" if proxy else "Current",
        "analysis_type": title,
        "session": session.day.isoformat(),
        "market_open": session.start.isoformat(),
        "market_close": session.end.isoformat(),
        "prediction_horizon": target,
        "prediction": f"{side} ({market.proxy} proxy)" if proxy else side,
        "direction": side,
        "confidence": strength,
        "strength": strength,
        "expected_return_pct": primary["expected_return_pct"],
        "cfd_signal": signal,
        "estimates": estimates,
        "context_symbols": list(contexts) if title == "Pre-market" else [],
        "latest_close": round(price, 4),
        "prev_close": round(prior.close, 4),
        "previous_session": prior.day.isoformat(),
        "open": opening,
        "opening_direction": direction(opening - prior.close) if opening else None,
        "day_change_pct": round(change(price, prior.close), 3)
        if period.status == LIVE
        else None,
        "high": prior.high,
        "low": prior.low,
        "volume": prior.volume,
        "price_timestamp": stamp.isoformat(),
        "data_granularity": granularity,
        "data_age_hours": round((now - stamp).total_seconds() / 3600, 2),
        "stale": False,
        "model_version": MODEL_VERSION,
        "legacy_score": round(old, 3),
        "legacy_direction": direction(old) if abs(old) > 0.2 else "FLAT",
        "error": None,
    }
    return Result(data, () if proxy else bars)
