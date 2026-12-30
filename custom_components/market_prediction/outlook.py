"""Price context, expiring review windows and provisional next-session estimates."""

from datetime import datetime, timedelta
from math import ceil, floor, isfinite, sqrt
from statistics import median

from .const import DAILY, INTRADAY, MARKETS, OPEN
from .model import LOOKBACK, MIN_TRAIN, WARMUP, _features, change, direction
from .sessions import LIVE, PRE, london_time

REVIEW = timedelta(minutes=15)
MAX_AGE = timedelta(minutes=30)
LEAD = timedelta(minutes=5)
RETRY = timedelta(minutes=2)
QUOTES = {
    "ftse100": (0.01, 2, "pts"),
    "sp500": (0.01, 2, "pts"),
    "gold": (0.10, 2, "USD/oz"),
    "silver": (0.005, 3, "USD/oz"),
    "oil": (0.01, 2, "USD/bbl"),
}


def uk_close(period, now):
    """Keep today's closing instant stable through the closing refresh."""
    current = period.session or period.previous
    return current.end if current.day == london_time(now).date() else None


def next_check(normal, now, close, ready):
    if close and not ready:
        for lead in (LEAD, RETRY):
            if now < close - lead:
                return min(normal, close - lead)
    return normal


def _stamp(value):
    when = datetime.fromisoformat(value)
    if when.tzinfo is None:
        raise ValueError("Missing timezone")
    return when


def _positive(value):
    return isinstance(value, (int, float)) and isfinite(value) and value > 0


def _at(moment):
    return london_time(moment).strftime("%H:%M")


def _source(key, d):
    return (
        d.get("data_status") == "Current"
        and d.get("proxy") is False
        and d.get("stale") is False
        and d.get("symbol") == MARKETS[key].symbol
    )


def _next_session(key, period, result, now, close):
    """Fit on completed sessions only. The unfinished bar is a feature, never a label."""
    import numpy as np

    d = result.data
    bars = result.completed
    if (
        period.status != LIVE
        or not _source(key, d)
        or not bars
        or bars[-1].day != period.previous.day
        or d.get("session") != str(period.session.day)
        or period.following.day <= period.session.day
    ):
        return None
    price, opening = d.get("latest_close"), d.get("open")
    stamp = _stamp(d["price_timestamp"])
    if (
        not _positive(price)
        or not _positive(opening)
        or not period.session.start <= stamp <= now < period.session.end
        or close - stamp > MAX_AGE
    ):
        return None
    start = max(WARMUP, len(bars) - LOOKBACK)
    if len(bars) - start < MIN_TRAIN:
        return None
    # Same sign/return ridge regressions as the baseline, with no unknown Asian close.
    rows = range(start, len(bars))
    x = np.asarray([_features(bars, i, bars[i].day, ()) for i in rows])
    r = np.asarray([change(bars[i].close, bars[i - 1].close) for i in rows])
    y = np.column_stack((np.sign(r), np.clip(r, -4, 4)))
    penalty = np.diag([1] + [70] * (x.shape[1] - 1))
    fit = np.linalg.solve(x.T @ x + penalty, x.T @ y)
    features = [
        1.0,
        change(price, bars[-1].close),
        change(price, bars[-5].close),
        change(opening, bars[-1].close),
        change(price, bars[-20].close),
    ]
    score, move = np.clip(features, -4, 4) @ fit
    if not isfinite(score) or not isfinite(move) or move <= -100:
        return None
    side = direction(float(score))
    move = round(float(move), 4)
    return {
        "session": str(period.following.day),
        "direction": side if side == direction(move) else "MIXED",
        "direction_model": side,
        "reference_price": price,
        "quote_at": stamp.isoformat(),
        "expected_return_pct": move,
        "estimated_close": round(price * (1 + move / 100), QUOTES[key][1]),
        "training_sessions": len(rows),
    }


def prepare(periods, outcomes, now, close):
    """One batch, no additional provider calls and no writes to the accuracy journal."""
    estimates, noise = {}, {}
    for key, result in outcomes.items():
        bars = result.completed
        if len(bars) >= 60 and all(
            _positive(b.open) and _positive(b.close) for b in bars[-60:]
        ):
            noise[key] = median(abs(b.close / b.open - 1) for b in bars[-60:])
        if (
            key not in ("ftse100", "sp500", "gold")
            or not close
            or not close - LEAD <= now < close
        ):
            continue
        try:
            item = _next_session(key, periods[key], result, now, close)
        except (ArithmeticError, KeyError, IndexError, TypeError, ValueError):
            item = None
        if item:
            estimates[key] = item
    return noise, estimates


def publish(previous, estimates, close, generated):
    if (
        close
        and close - LEAD <= generated < close
        and "ftse100" in estimates
        and previous.get("for_close") != close.isoformat()
    ):
        return {
            "for_close": close.isoformat(),
            "prepared_at": generated.isoformat(),
            "provisional": True,
            "markets": estimates,
        }
    return previous


def _levels(key, d, noise, generated, stamp, start, end, ref, target, price, a):
    """Indicative pullback limit, with a margin for delayed prices and volatility."""
    tick, digits, _ = QUOTES[key]
    side = d.get("cfd_signal")
    sign = {"long": 1, "short": -1}.get(side)
    if not sign:
        return "Wait · neutral signal"
    if (
        d.get("direction") != ("UP" if sign == 1 else "DOWN")
        or sign * (target - ref) <= 0
    ):
        return "Wait · estimates disagree"
    if sign * (target - price) < tick - 1e-9:
        return "Wait · estimate reached"
    if sign * (price - ref) <= 0:
        return "Wait · direction unconfirmed"
    if not _positive(noise):
        return "Wait · limited history"
    # Scale a typical completed open-to-close move to quote delay plus review time.
    span = (generated - stamp + REVIEW) / (end - start)
    margin = max(2 * tick, price * noise * sqrt(span))
    limit = target - sign * margin
    ticks = floor(limit / tick) if sign == 1 else ceil(limit / tick)
    level = round(ticks * tick, digits)
    a["buffer"] = round(margin, digits + 1)
    if sign * (level - ref) <= tick + 1e-9:
        return "Wait · too little room"
    a.update(
        level=level,
        side="BUY" if sign == 1 else "SELL",
        comparison="below" if sign == 1 else "above",
        quote_in_band=sign * (level - price) > 0,
        lower_bound=min(ref, level),
        upper_bound=max(ref, level),
    )
    return f"Watch {a['side']} {a['comparison']} {level:,.{digits}f}"


def review(key, d, noise, now, next_at=None):
    """Return display text, compact numeric attributes and the next local expiry."""
    _, digits, unit = QUOTES[key]
    a = {
        "unit": unit,
        "precision": digits,
        "active": False,
        "symbol": d.get("symbol"),
        "session": d.get("session"),
    }
    status = d.get("market_status")
    unavailable = ("Wait · data unavailable", "Unavailable", a.copy(), None)
    if status in ("Weekend", "Market holiday", "Market closed"):
        a["next_open"] = d.get("next_open")
        return status, status, a, None
    if d.get("proxy"):
        return "Wait · proxy price", "Proxy", a, None
    if status not in (PRE, LIVE) or not _source(key, d):
        return unavailable
    try:
        generated = _stamp(d["generated_at"])
        stamp = _stamp(d["price_timestamp"])
        start, end = _stamp(d["market_open"]), _stamp(d["market_close"])
        horizon = d["prediction_horizon"]
        ref = d.get("open" if horizon == INTRADAY else "prev_close")
        move = d["expected_return_pct"]
        if (
            horizon not in (DAILY, INTRADAY, OPEN)
            or not _positive(ref)
            or not isfinite(move)
            or move <= -100
            or not start < end
            or not stamp <= generated <= now
            or not d.get("session")
            or generated >= end
            or d["session"] != str(end.date())
            or not d["previous_session"] < d["session"]
        ):
            return unavailable
        if now >= end:
            return "Market closed", "Market closed", a, None
        if status == PRE and now >= start:
            return "Wait · opening quote due", "Awaiting quote", a, end
        target = ref * (1 + move / 100)
        if not _positive(target):
            return unavailable
        a.update(
            basis="Session open" if horizon == INTRADAY else "Previous close",
            horizon="Open" if horizon == OPEN else "Close",
            reference_price=round(ref, digits),
            estimated_price=round(target, digits),
            previous_session=d.get("previous_session"),
            expected_return_pct=move,
            generated_at=generated.isoformat(),
            market_open=start.isoformat(),
            market_close=end.isoformat(),
            forecast=d.get("direction"),
            signal=d.get("cfd_signal"),
        )
        if next_at and next_at > now:
            a["next_check"] = next_at.isoformat()
        if status == PRE:
            if not stamp < generated < start or d.get("data_granularity") != "daily":
                return unavailable
            return "Wait · pre-market", "Opens " + _at(start), a, start
        price = d["latest_close"]
        if (
            not _positive(price)
            or not start <= stamp < end
            or horizon == OPEN
            or d.get("data_granularity") not in ("quote", "5m")
        ):
            return unavailable
        expiry = min(generated + REVIEW, stamp + MAX_AGE, end).replace(
            second=0, microsecond=0
        )
        a.update(
            quote=round(price, digits),
            quote_at=stamp.isoformat(),
            quote_type=d["data_granularity"],
            remaining=round(target - price, digits),
            remaining_pct=round(change(target, price), 4),
            expires_at=expiry.isoformat(),
        )
        if expiry <= generated:
            return "Wait · quote too old", "Stale quote", a, end
        label = _levels(
            key, d, noise, generated, stamp, start, end, ref, target, price, a
        )
        if now >= expiry:
            if "level" in a:
                a["expired_level"] = a.pop("level")
                for field in (
                    "lower_bound",
                    "upper_bound",
                    "side",
                    "comparison",
                    "quote_in_band",
                ):
                    a.pop(field)
            return "Wait · refresh due", "Expired " + _at(expiry), a, end
        a["active"] = "level" in a
        return label, f"Fresh {_at(generated)}–{_at(expiry)}", a, expiry
    except (ArithmeticError, KeyError, TypeError, ValueError):
        return unavailable
