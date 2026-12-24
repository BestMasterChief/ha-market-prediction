import json
from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest
from fixtures import bars, live_prices

from custom_components.market_prediction.analysis import (
    analyse,
    confirmed_context,
    context_ready,
    inactive,
)
from custom_components.market_prediction.const import DAILY, INTRADAY, OPEN, TARGETS
from custom_components.market_prediction.model import Bar, direction, premarket, returns
from custom_components.market_prediction.provider import (
    Prices,
    Quote,
    StaleData,
    daily_bars,
    download,
    through,
)
from custom_components.market_prediction.sessions import UTC, WEEKEND, window

MORNING = datetime(2026, 12, 24, 7, 45, tzinfo=UTC)
PERIOD = window("LSE", MORNING)
TRADING = MORNING + timedelta(hours=1)


def test_targets_are_different_questions():
    before = Bar(PERIOD.previous.day, 7990, 8000, 8010, 7990)
    after = Bar(PERIOD.session.day, 8050, 8020, 8070, 8000)
    assert {k: direction(v) for k, v in returns(before, after).items()} == {
        OPEN: "UP",
        DAILY: "UP",
        INTRADAY: "DOWN",
    }


def test_prediction_excludes_partial_candle_and_future_data():
    prior = bars()
    corrupt = Bar(MORNING.date(), 99, 100000, 100000, 99)
    results = [
        analyse("ftse100", PERIOD, MORNING, Prices(b, None), {}, DAILY, 50)
        for b in (prior, (*prior, corrupt))
    ]
    assert results[0].data == results[1].data
    data = results[0].data
    assert data["prev_close"] == round(prior[-1].close, 4)
    assert set(data["estimates"]) == set(TARGETS)
    assert len(json.dumps(data, allow_nan=False)) < 16384
    assert data["estimates"][DAILY]["backtest"]["250"]["scored"] == 250
    assert data["price_timestamp"] == PERIOD.previous.end.isoformat()


def test_foreign_context_ignores_future_rows():
    earlier = bars(MORNING.date())
    future = Bar(MORNING.date() + timedelta(days=1), 200, 5, 201, 3)
    a = premarket(bars(), MORNING.date(), (earlier,))
    b = premarket(bars(), MORNING.date(), ((*earlier, future),))
    assert a == b


def test_walk_forward_never_fits_the_target_or_future(monkeypatch):
    import numpy as np

    sample = bars(count=145)
    solved = []
    original = np.linalg.solve

    def capture(x, y):
        solved.append(y.copy())
        return original(x, y)

    monkeypatch.setattr(np.linalg, "solve", capture)
    premarket.cache_clear()
    premarket(sample, MORNING.date())
    first = list(solved)
    solved.clear()
    premarket((*sample[:-1], replace(sample[-1], close=30)), MORNING.date())
    assert len(first) > 2
    assert all(
        np.array_equal(a, b) for a, b in zip(first[:-1], solved[:-1], strict=True)
    )
    assert not np.array_equal(first[-1], solved[-1])


def test_short_sample_and_overlap_rejected():
    with pytest.raises(ValueError):
        premarket(bars(count=110), MORNING.date())
    with pytest.raises(ValueError):
        premarket(bars(), MORNING.date() - timedelta(days=1))
    enough = premarket(bars(count=115), MORNING.date())
    assert enough[DAILY]["backtest"] == {}


def test_monday_premarket_accepts_friday_close():
    monday = datetime(2026, 12, 21, 7, 45, tzinfo=UTC)
    w = window("LSE", monday)
    prices = Prices(bars(w.previous.day), None)
    data = analyse("ftse100", w, monday, prices, {}, DAILY, 50).data
    assert data["data_age_hours"] > 60
    assert not data["stale"]
    with pytest.raises(StaleData):
        through(Prices(prices.bars[:-1], None), w.previous.day)


def test_proxy_is_explicit_and_has_no_signal_or_direct_outcome():
    data = analyse(
        "ftse100", PERIOD, MORNING, Prices(bars(), None), {}, OPEN, 0, proxy=True
    )
    assert data.data["symbol"] == "EWU"
    assert "proxy" in data.data["prediction"]
    assert data.data["cfd_signal"] == "neutral"
    assert not data.completed
    with pytest.raises(StaleData):
        analyse(
            "ftse100",
            window("LSE", TRADING),
            TRADING,
            Prices(bars(), None),
            {},
            DAILY,
            0,
            proxy=True,
        )


def test_open_is_an_outcome_after_opening():
    w = window("LSE", TRADING)
    prices = live_prices(w, TRADING)
    data = analyse("ftse100", w, TRADING, prices, {}, OPEN, 10).data
    assert data["prediction_horizon"] == DAILY
    assert OPEN not in data["estimates"]
    assert data["opening_direction"] in ("UP", "DOWN", "FLAT")
    assert data["prev_close"] == round(prices.bars[-2].close, 4)
    assert "backtest" not in data["estimates"][DAILY]


def test_no_open_when_current_bar_unavailable():
    w = window("LSE", TRADING)
    prices = Prices(bars(), Quote(108, TRADING, "quote"))
    with pytest.raises(StaleData):
        analyse("ftse100", w, TRADING, prices, {}, INTRADAY, 50)
    assert analyse("ftse100", w, TRADING, prices, {}, DAILY, 50).data["open"] is None


@pytest.mark.parametrize("minutes", [36, 120, -1])
def test_reject_stale_previous_or_future_quotes(minutes):
    w = window("LSE", TRADING)
    quote = Quote(120, TRADING - timedelta(minutes=minutes), "quote")
    with pytest.raises(StaleData):
        analyse("ftse100", w, TRADING, Prices(bars(), quote), {}, DAILY, 50)


def test_context_needs_confirmation():
    assert (
        context_ready("JPX", MORNING.date(), MORNING.replace(hour=6, minute=31)) is None
    )
    session = context_ready("JPX", MORNING.date(), MORNING)
    series = Prices(bars(MORNING.date()), Quote(110, session.end, "quote"))
    assert confirmed_context(series, session, MORNING)[-1].day == MORNING.date()
    with pytest.raises(StaleData):
        confirmed_context(replace(series, quote=None), session, MORNING)


def test_weekend_never_maps_to_numeric_percentages():
    w = window("LSE", MORNING + timedelta(days=2))
    data = inactive("ftse100", w, WEEKEND)
    assert data["confidence"] is data["expected_return_pct"] is None
    assert data["prediction"] == data["cfd_signal"] == WEEKEND


def frame():
    values = [100.0, 104.0, 103.0, 102.0, 108.0]
    return pd.DataFrame(
        {k: values.copy() for k in ("Open", "Close", "High", "Low")},
        index=pd.date_range("2026-12-20", periods=5, tz="Europe/London"),
    )


def test_clean_prices_and_duplicate_detection():
    data = frame()
    data.loc[data.index[:3], "Close"] = [float("nan"), float("inf"), 0]
    data["Volume"] = float("nan")
    clean = daily_bars(data.iloc[::-1])
    assert len(clean) == 2 and clean[0].volume == 0
    with pytest.raises(ValueError):
        daily_bars(pd.concat([data, data]))


def test_metadata_preferred_over_old_bars(monkeypatch):
    import yfinance

    stub = Mock()
    stub.history.return_value = frame()
    stub.history_metadata = {
        "regularMarketTime": TRADING.timestamp(),
        "regularMarketPrice": 120,
    }
    monkeypatch.setattr(yfinance, "Ticker", lambda _: stub)
    p = download("^FTSE", window("LSE", TRADING).session, TRADING)
    assert p.quote == Quote(120, TRADING, "quote")
    stub.history.assert_called_once()


def test_fallback_uses_recent_valid_intraday_only(monkeypatch):
    import yfinance

    stub = Mock()
    intraday = pd.DataFrame(
        {"Close": [119, 123, 99]},
        index=[TRADING, TRADING - timedelta(minutes=5), TRADING + timedelta(minutes=5)],
    )
    stub.history.side_effect = [frame(), intraday]
    stub.history_metadata = {
        "regularMarketTime": TRADING.replace(tzinfo=None),
        "regularMarketPrice": 112,
    }
    monkeypatch.setattr(yfinance, "Ticker", lambda _: stub)
    p = download("^FTSE", window("LSE", TRADING).session, TRADING)
    assert p.quote == Quote(123, TRADING - timedelta(minutes=5), "5m")
