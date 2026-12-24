"""Walk-forward daily forecasting. All training rows precede the target session."""

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import pairwise
from math import sqrt
from statistics import fmean, pstdev

from .const import DAILY, INTRADAY, OPEN, TARGETS

LOOKBACK = 450
WARMUP = 21
MIN_TRAIN = 90
MIN_REPORT = 30


@dataclass(frozen=True, slots=True)
class Bar:
    day: date
    open: float
    close: float
    high: float
    low: float
    volume: float = 0


def change(price: float, start: float) -> float:
    return (price / start - 1) * 100


def returns(previous: Bar, actual: Bar) -> dict[str, float]:
    return {
        OPEN: change(actual.open, previous.close),
        DAILY: change(actual.close, previous.close),
        INTRADAY: change(actual.close, actual.open),
    }


def direction(value: float) -> str:
    if abs(value) < 1e-9:
        return "FLAT"
    return "UP" if value > 0 else "DOWN"


def _features(bars, end, day, contexts):
    """Known by forecast time. No current target-market candle is used."""
    last = bars[end - 1]
    features = [
        1.0,
        change(last.close, bars[end - 2].close),
        change(last.close, bars[end - 6].close),
        change(last.open, bars[end - 2].close),
        change(last.close, bars[end - 21].close),
    ]
    for series in contexts:
        features.extend(series.get(day, (0.0, 0.0)))
    return [_clip(x, 4) for x in features]


def _clip(value, limit):
    return min(limit, max(-limit, value))


def legacy_score(bars) -> float:
    """v3.0.0 comparator on completed candles, including its volatility penalty."""
    closes = [b.close for b in bars[-21:]]
    moves = [change(y, x) for x, y in pairwise(closes)]
    differences = [y - x for x, y in pairwise(closes)][-14:]
    gains = sum(max(x, 0) for x in differences)
    losses = sum(max(-x, 0) for x in differences)
    rsi = 100 * gains / (gains + losses) if gains + losses else 50
    bias = change(fmean(closes[-5:]), fmean(closes[-10:]))
    momentum = change(closes[-1], closes[-6])
    avg_volume = fmean(b.volume for b in bars[-6:-1])
    volume = bars[-1].volume / avg_volume if avg_volume else 1
    return _clip(
        (0.4 if rsi < 30 else -0.4 if rsi > 70 else 0)
        + 0.35 * _clip(momentum, 3)
        + 0.25 * _clip(bias, 2)
        + 0.20 * _clip(moves[-1], 2.5)
        + 0.20 * _clip(volume - 1, 0.5)
        - 0.08 * min(pstdev(moves), 4),
        4,
    )


def _legacy_direction(bars):
    score = legacy_score(bars)
    return direction(score) if abs(score) > 0.2 else "FLAT"


def _estimate(chance, expected, count):
    # A five percentage-point directional edge maps to 50 strength.
    # This 0..100 threshold is not a probability or backtested accuracy.
    return {
        "direction": direction(chance - 0.5),
        "strength": min(100, round(abs(chance - 0.5) * 1000)),
        "expected_return_pct": round(expected, 4),
        "training_sessions": count,
    }


def pct(hits, total):
    return round(100 * hits / total, 1) if total else None


def _metrics(rows):
    """Report paired results. A FLAT prediction counts as a miss on a moving day."""
    metrics = {}
    for period in (30, 90, 250):
        sample = rows[-period:]
        if len(sample) < period:
            continue
        moving = [row for row in sample if row[1] != "FLAT"]
        n = len(moving)
        if n < MIN_REPORT:
            continue
        up = [(p, a) for p, a, _ in moving if p == "UP"]
        down = [(p, a) for p, a, _ in moving if p == "DOWN"]
        metrics[str(period)] = {
            "up_calls": len(up),
            "down_calls": len(down),
            "up_accuracy": pct(sum(p == a for p, a in up), len(up)),
            "down_accuracy": pct(sum(p == a for p, a in down), len(down)),
            "scored": n,
            "accuracy": pct(sum(p == actual for p, actual, _ in moving), n),
            "always_up": pct(sum(actual == "UP" for _, actual, _ in moving), n),
            "legacy": pct(sum(old == actual for _, actual, old in moving), n),
            "coverage": pct(sum(p != "FLAT" for p, _, _ in moving), n),
        }
    return metrics


@lru_cache(maxsize=16)
def premarket(bars: tuple[Bar, ...], day: date, context=()):
    """Fit ridge models for direction and return, separately for each target.

    The replay at row i fits to rows [i-LOOKBACK, i) only. A context series is
    eligible only if it normally finishes before this market opens and its
    latest bar has been confirmed complete by the caller. A holiday contributes
    zero moves. All three targets share the same design matrix.
    """
    import numpy as np

    if len(bars) < WARMUP + MIN_TRAIN or bars[-1].day >= day:
        raise ValueError("Insufficient or overlapping history")
    contexts = [
        {
            b.day: (change(b.close, b.open), change(b.open, a.close))
            for a, b in pairwise(series)
        }
        for series in context
    ]
    start = max(WARMUP, len(bars) - LOOKBACK - 250)
    x = np.array(
        [_features(bars, i, bars[i].day, contexts) for i in range(start, len(bars))]
        + [_features(bars, len(bars), day, contexts)]
    )
    outcomes = (returns(a, b) for a, b in pairwise(bars[start - 1 :]))
    moves = np.array([[row[t] for t in TARGETS] for row in outcomes])
    # Fit sign separately from magnitude. Bound large moves such as contract rolls.
    y = np.column_stack((np.sign(moves), np.clip(moves, -4, 4)))
    penalty = np.diag([1] + [70] * (x.shape[1] - 1))

    def fit(i):
        left = max(0, i - LOOKBACK)
        train = x[left:i]
        weights = np.linalg.solve(train.T @ train + penalty, train.T @ y[left:i])
        return x[i] @ weights

    results = {target: [] for target in TARGETS}
    for i in range(max(MIN_TRAIN, len(y) - 250), len(y)):
        forecast = fit(i)
        old = _legacy_direction(bars[start + i - 21 : start + i])
        for j, target in enumerate(TARGETS):
            results[target].append(
                (direction(forecast[j]), direction(moves[i, j]), old)
            )

    final = fit(len(y))
    return {
        target: {
            **_estimate(
                float(1 + _clip(final[j], 1)) / 2,
                float(final[j + len(TARGETS)]),
                min(len(y), LOOKBACK),
            ),
            "backtest": _metrics(results[target]),
        }
        for j, target in enumerate(TARGETS)
    }


def nowcast(bars, price, opening, remaining):
    """Conditional close scenarios, never retroactively a prediction of the open."""
    remaining = max(0, min(1, remaining))
    sample = bars[-LOOKBACK:]
    moves = [_clip(change(b.close, b.open), 10) for b in sample]
    avg = fmean(moves)
    # A simple square-root-of-time residual model. Do not attach pre-open hit rates.
    scenarios = [
        price * (1 + (avg * remaining + (x - avg) * sqrt(remaining)) / 100)
        for x in moves
    ]
    estimates = {}
    for target, anchor in ((DAILY, bars[-1].close), (INTRADAY, opening)):
        if anchor is None:
            continue
        chance = fmean(
            1 if x > anchor else 0.5 if x == anchor else 0 for x in scenarios
        )
        estimates[target] = _estimate(
            chance, change(fmean(scenarios), anchor), len(sample)
        )
    return estimates
