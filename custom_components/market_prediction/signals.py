"""Direction-only experiments layered on the unchanged 3.0.2 calculation."""

from datetime import UTC, date, datetime, time, timedelta
from math import isfinite, sqrt
from statistics import median, stdev
from zoneinfo import ZoneInfo

from .coefficients import FITS, TRAINED_THROUGH
from .const import (
    CONF_EXTENDED,
    CONF_MODE,
    CONF_THRESHOLD,
    DAILY,
    EARLY,
    ENHANCED,
    MODEL_VERSION,
    OPEN,
    TRIAL_VERSION,
)
from .feeds import ENERGY, FIVE, HK, MACRO, UK, VOL, Candle, contract, roll_risk
from .model import change, direction
from .sessions import LIVE, PRE, morning_slot, window


def stamp(day, hour, minute=0, zone=UK):
    return datetime.combine(day, time(hour, minute), zone).astimezone(UTC)


def fitted(name, values, day):
    """Apply frozen sign weights. Missing secondary inputs take their training mean."""
    if day <= date.fromisoformat(TRAINED_THROUGH):
        return None
    _, score, weights = FITS[name]
    used = []
    for label, (mean, scale, beta) in weights.items():
        x = values.get(label)
        if x is None or not isfinite(x):
            continue
        z = (min(4, max(-4, x)) - mean) / scale
        score += min(4, max(-4, z)) * beta
        used.append(label)
    return score, used


def previous_volatility(key, day, feeds, prior, bars):
    """Require the last US trading day, never use an unfinished volatility index."""
    symbol = VOL[key]
    source = feeds.get(symbol)
    if source and prior < day and (day - prior).days <= 5 and prior in source.daily:
        value = source.daily[prior].close
        if 0 < value <= 500:
            return value / sqrt(252), symbol, prior.isoformat()
    if len(bars) >= 21:
        moves = [
            change(b.close, a.close)
            for a, b in zip(bars[-21:-1], bars[-20:], strict=True)
        ]
        value = stdev(moves)
        if value > 0:
            return value, "20-session realised", bars[-1].day.isoformat()
    return None, None, None


def selection(key, target, move, day, feeds, prior, bars):
    scale, source, as_of = previous_volatility(key, day, feeds, prior, bars)
    factor = 0.25 if target == OPEN else 0.50
    threshold = (
        factor * scale if scale is not None else 0.25 if target == OPEN else None
    )
    return {
        "filter": source or ("fixed 0.25%" if threshold else "unavailable"),
        "filter_as_of": as_of,
        "threshold_pct": round(threshold, 5) if threshold else None,
        "selected": abs(move) >= threshold if threshold else None,
        "move_pct": round(move, 5),
    }


def future(feeds, period, now):
    """Resolve both ES prices from one tape and one NYSE session pair."""
    day = period.session.day
    for label, symbol in [("ES", contract(day)), ("continuous", "ES=F")]:
        if label == "continuous" and (roll_risk(day) or roll_risk(period.previous.day)):
            continue
        tape = feeds.get(label)
        if not tape or tape.symbol != symbol:
            continue
        anchor = tape.intraday.get(period.previous.end)
        latest = tape.recent(now)
        if (
            not anchor
            or not latest
            or not period.previous.end < latest[0] < period.session.start
        ):
            continue
        move = change(latest[1].close, anchor.close)
        if abs(move) < 1e-9:
            continue
        return tape, latest[0], move
    return None


def moves(feeds, anchor, now, spec):
    result = {}
    for name, symbol in spec.items():
        tape = feeds.get(symbol)
        if (
            tape
            and (before := tape.intraday.get(anchor))
            and (after := tape.recent(now))
            and after[0] > anchor
        ):
            result[name] = change(after[1].close, before.close)
    return result


def _australian(local, prior_days, foreign, fx, day, now, asx):
    """Rebase an overseas listing with the preceding seven UK opening observations."""
    if not foreign or not fx or not local or not prior_days:
        return None
    if asx.day != day or now < asx.end + timedelta(minutes=10):
        return None
    if (
        not foreign.confirmed
        or not asx.end - timedelta(minutes=15) <= foreign.confirmed <= now
    ):
        return None
    today = foreign.daily.get(day)
    ref = local.get(prior_days[-1])
    spot = fx.recent(now)
    if not today or not ref or not spot or today.volume <= 0:
        return None
    ratios = []
    for previous in prior_days:
        overseas = foreign.daily.get(previous)
        uk = local.get(previous)
        gbp = fx.intraday.get(stamp(previous, 7))
        if overseas and overseas.volume > 0 and uk and gbp:
            ratios.append(overseas.close * gbp.close / uk.opening)
    if len(ratios) < 3:
        return None
    return change(today.close * spot[1].close / median(ratios), ref.close)


def london_inputs(period, now, feeds, bars, us):
    """ETF and cross-listing features, all in sterling at a common reference."""
    day = period.session.day
    dates = [b.day for b in bars[-7:]]
    features = {}
    asx = window("ASX", now).previous
    fx = feeds.get("AUDGBP=X")
    local = {b.day: Candle(b.open, b.close) for b in bars[-7:]}
    rio = feeds.get("RIO.L")
    for key, feed, series in [
        ("F100", "F100.AX", local),
        ("RIOAU", "RIO.AX", rio.daily if rio else {}),
    ]:
        value = _australian(series, dates, feeds.get(feed), fx, day, now, asx)
        if value is not None:
            features[key] = value
    sterling = feeds.get("HKDGBP=X")
    spot = sterling.recent(now) if sterling else None
    if spot:
        for code, symbol in HK.items():
            stock = feeds.get(symbol)
            uk = feeds.get(code + ".L")
            last = stock.recent(now) if stock else None
            before = uk.daily.get(period.previous.day) if uk else None
            if last and before and last[1].volume > 0:
                features[code] = change(
                    last[1].close * spot[1].close * 100, before.close
                )
    hs = feeds.get("^HSI")
    if hs and (last := hs.recent(now)):
        first = hs.intraday.get(stamp(day, 9, 30, ZoneInfo("Asia/Hong_Kong")) + FIVE)
        if first:
            features["HongKong"] = change(last[1].close, first.opening)
    ewu = feeds.get("EWU")
    dollar = feeds.get("GBPUSD=X")
    close = period.previous.end
    if (
        ewu
        and dollar
        and us.previous.day == period.previous.day
        and us.previous.end > close
    ):
        p0 = ewu.intraday.get(close)
        p1 = ewu.intraday.get(us.previous.end)
        start = dollar.intraday.get(close.replace(minute=0))
        end = dollar.recent(now)
        if p0 and p1 and start and end:
            features["EWU"] = change(p1.close * start.close, p0.close * end[1].close)
    return features


def _call(method, value, source, **attrs):
    return dict(
        method=method,
        direction=direction(value),
        source=source,
        strength=min(100, round(500 * abs(value))),
        **attrs,
    )


def _regression(name, inputs, day, minimum, sources):
    estimate = fitted(name, inputs, day)
    if not estimate or len(estimate[1]) < minimum:
        return None
    score, used = estimate
    if direction(score) == "FLAT":
        return None
    return _call(name, score, sources, features=used, trained_through=TRAINED_THROUGH)


def _direct(move, filters, source, **attrs):
    threshold = filters.get("threshold_pct")
    value = 0.1 * move / threshold if threshold else 0.1 * move
    return _call("move", value, source, **filters, **attrs)


def _us(period, now, feeds, bars, extended):
    info = future(feeds, period, now)
    if not info:
        return {OPEN: None, DAILY: None}
    tape, end, move = info
    day = period.session.day
    ref = period.previous.end
    times = {"sample_end": end.isoformat(), "reference_at": ref.isoformat()}

    def filters(target):
        return selection("sp500", target, move, day, feeds, period.previous.day, bars)

    gap = _direct(move, filters(OPEN), tape.symbol, **times)
    daily = _direct(move, filters(DAILY), tape.symbol, **times)
    if extended:
        values = moves(feeds, ref, now, MACRO)
        values["ES"] = move
        model = _regression(
            "sp", values, day, 6, tape.symbol + " and overnight markets"
        )
        if model:
            model.update(filters(DAILY), **times)
            if model["direction"] != direction(move):
                model["selected"] = False
            daily = model
    return {OPEN: gap, DAILY: daily}


def _uk(period, now, feeds, bars, us):
    day = period.session.day
    inputs = london_inputs(period, now, feeds, bars, us)
    close = _regression("uk", inputs, day, 2, "Asian listings and sterling")
    early = None
    if close:
        if "EWU" in inputs:
            early = _regression("uk_early", inputs, day, 3, "Asian listings and EWU")
        if not early:
            early = close.copy()
        times = []
        for symbol in ("HKDGBP=X", "AUDGBP=X", "^HSI", *HK.values()):
            tape = feeds.get(symbol)
            if tape and (observation := tape.recent(now)):
                times.append(observation[0])
        if times:
            close["sample_end"] = early["sample_end"] = min(times).isoformat()
        early["target_time"] = stamp(day, 8, 5).isoformat()
    return {DAILY: close, EARLY: early}


def _commodity(key, period, now, feeds, bars, us, data, extended):
    day = period.session.day
    # Use precisely the same timestamped quote and previous close as the baseline.
    move = data["day_change_pct"]
    if move is None or direction(move) == "FLAT":
        return {DAILY: None}
    filters = selection(key, DAILY, move, day, feeds, us.previous.day, bars)
    if key == "gold" or not extended:
        candidate = _direct(move, filters, data["symbol"])
    else:
        midnight = stamp(day, 0)
        spec = {**MACRO, "ES": "ES"}
        if key == "oil":
            spec.update(ENERGY)
        values = moves(feeds, midnight, now, spec)
        own = values.pop(key.title(), None)
        if own is None:
            return {DAILY: None}
        values.update(move=move, since_midnight=own)
        if key == "oil":
            scale, _, _ = previous_volatility(key, day, feeds, us.previous.day, bars)
            if scale:
                values.update(volatility=scale, standard=move / scale)
        candidate = _regression(
            key, values, day, 6, data["symbol"] + " and overnight markets"
        )
        if not candidate:
            return {DAILY: None}
        candidate.update(filters)
        if candidate["direction"] != direction(move):
            candidate["selected"] = False
    candidate["sample_at"] = data["price_timestamp"]
    return {DAILY: candidate}


def candidates(key, periods, now, feeds, outcome, options):
    data = outcome.data
    if data.get("data_status") != "Current" or data.get("proxy"):
        return {}
    period = periods[key]
    early = morning_slot(now)
    extended = early and options[CONF_EXTENDED]
    bars = outcome.completed
    if key == "sp500" and period.status == PRE:
        return _us(period, now, feeds, bars, extended)
    if key == "ftse100" and period.status == PRE and extended:
        return _uk(period, now, feeds, bars, periods["sp500"])
    if key in ("gold", "silver", "oil") and early and period.status == LIVE:
        return _commodity(
            key, period, now, feeds, bars, periods["sp500"], data, extended
        )
    return {}


def attach(data, choices, options):
    """Preserve the baseline and label every replacement or fallback."""
    if not choices:
        return
    mode = options[CONF_MODE]
    comparison = {}
    for target, trial in choices.items():
        base = data["estimates"].get(target)
        if not trial:
            trial = {
                "direction": base["direction"] if base else None,
                "method": "fallback" if base else "unavailable",
                "reason": "Insufficient verified inputs",
            }
        comparison[target] = {**trial, "baseline": base["direction"] if base else None}

    data.update(
        forecast_mode=mode, comparison=comparison, comparison_model=TRIAL_VERSION
    )
    if mode != ENHANCED:
        return
    target = data["prediction_horizon"]
    chosen = comparison.get(target)
    if not chosen or chosen["method"] in ("fallback", "unavailable"):
        return
    prior = data["estimates"][target]
    # 3.0.2's magnitude estimator remains independent. Never relabel its backtest.
    enhanced = {
        "direction": chosen["direction"],
        "strength": chosen["strength"],
        "expected_return_pct": prior["expected_return_pct"],
        "return_model": MODEL_VERSION,
        "method": chosen["method"],
    }
    data["estimates"] = {**data["estimates"], target: enhanced}
    data["baseline_estimate"] = prior
    data["model_version"] = TRIAL_VERSION
    data["direction"] = data["prediction"] = chosen["direction"]
    data["confidence"] = data["strength"] = chosen["strength"]
    # New evidence cannot create or invert a CFD label on its own.
    if (
        chosen["baseline"] != chosen["direction"]
        or chosen.get("selected") is False
        or chosen["strength"] < options[CONF_THRESHOLD]
    ):
        data["cfd_signal"] = "neutral"
