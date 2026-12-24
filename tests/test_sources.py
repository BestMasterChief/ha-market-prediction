"""Deterministic boundary checks for the overnight development model."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest
from fixtures import bars

from custom_components.market_prediction import coordinator, feeds, signals
from custom_components.market_prediction.analysis import Result, analyse
from custom_components.market_prediction.const import (
    BASELINE,
    COMPARE,
    CONF_EXTENDED,
    CONF_MODE,
    DAILY,
    DEFAULTS,
    EARLY,
    ENHANCED,
    MODEL_VERSION,
    OPEN,
    TRIAL_VERSION,
)
from custom_components.market_prediction.feeds import Candle, Request, Tape
from custom_components.market_prediction.history import Journal
from custom_components.market_prediction.provider import Prices
from custom_components.market_prediction.sessions import window

NOW = datetime(2026, 12, 23, 7, 45, 30, tzinfo=UTC)
D = NOW.date()
PREV = date(2026, 12, 22)
END = NOW.replace(minute=30, second=0)
US = window("NYSE", NOW)
UK = window("LSE", NOW)
OPTIONS = {**DEFAULTS, CONF_MODE: ENHANCED}


def tape(price=102, anchor=100, now=NOW, period=US):
    end = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0) - timedelta(
        minutes=15
    )
    return Tape(
        feeds.contract(period.session.day),
        {period.previous.end: Candle(anchor, anchor), end: Candle(price, price)},
    )


def market(key="sp500", target=OPEN, period=US, now=NOW):
    return analyse(
        key, period, now, Prices(bars(period.previous.day), None), {}, target, 50
    )


def call(prices, mode=ENHANCED, now=NOW):
    result = market(now=now)
    prefs = {**DEFAULTS, CONF_MODE: mode}
    trials = signals.candidates("sp500", {"sp500": US}, now, prices, result, prefs)
    signals.attach(result.data, trials, prefs)
    result.data["generated_at"] = now.isoformat()
    return result


@pytest.mark.parametrize(
    ("day", "symbol"),
    [
        ("2026-03-13", "ESH26.CME"),
        ("2026-03-16", "ESM26.CME"),
        ("2026-06-15", "ESU26.CME"),
        ("2026-09-14", "ESZ26.CME"),
        ("2026-12-14", "ESH27.CME"),
        ("2027-02-01", "ESH27.CME"),
    ],
)
def test_quarterly_contract(day, symbol):
    assert feeds.contract(date.fromisoformat(day)) == symbol


def test_exact_nyse_anchor_early_close_and_dst():
    now = datetime(2026, 11, 30, 7, 45, tzinfo=UTC)
    period = window("NYSE", now)
    assert period.previous.end == datetime(2026, 11, 27, 18, tzinfo=UTC)
    es = tape(now=now, period=period)
    assert signals.future({"ES": es}, period, now)
    es.intraday[period.previous.end + timedelta(hours=3)] = es.intraday.pop(
        period.previous.end
    )
    assert signals.future({"ES": es}, period, now) is None
    assert feeds.us_slot(datetime(2026, 3, 16, 13, 15, tzinfo=UTC))
    assert not feeds.us_slot(datetime(2026, 3, 16, 13, 30, tzinfo=UTC))
    assert feeds.us_slot(datetime(2026, 12, 23, 14, 15, tzinfo=UTC))


def test_no_continuous_on_either_side_of_roll():
    t = tape()
    t.symbol = "ES=F"
    assert (
        signals.future({"continuous": t}, US, NOW) is None
    )  # prior day is December 22
    now = NOW + timedelta(days=1)
    w = window("NYSE", now)
    clean = tape(now=now, period=w)
    clean.symbol = "ES=F"
    assert signals.future({"continuous": clean}, w, now)[0].symbol == "ES=F"
    assert signals.future({"ES": clean}, w, now) is None
    dated = tape(now=now, period=w)
    assert signals.future({"continuous": clean, "ES": dated}, w, now)[0] is dated


def test_end_time_delay_staleness_duplicates_and_unknown_zone():
    index = pd.date_range("2026-12-23 07:20", freq="5min", periods=6, tz="UTC")
    frame = pd.DataFrame(
        {"Open": 100, "Close": [100.0, 101.0, 103.0, 104.0, 105.0, 106.0]}, index=index
    )
    req = Request("ES=F")
    result = feeds.decode(req, frame, {}, NOW)
    assert max(result.intraday) == END
    assert result.recent(NOW)[1].close == 101
    assert result.recent(NOW + timedelta(minutes=16)) is None
    with pytest.raises(ValueError):
        feeds.decode(req, frame.tz_localize(None), {}, NOW)
    with pytest.raises(ValueError):
        feeds.decode(req, pd.concat([frame, frame]), {}, NOW)
    frame.loc[index[:2], "Close"] = [float("inf"), -1]
    assert not feeds.decode(req, frame, {}, NOW).intraday


def test_daily_volatility_requires_previous_us_session():
    vix = Tape("^VIX", daily={D: Candle(100, 100), PREV: Candle(20, 20)})
    inputs = {"ES": tape(100.32), "^VIX": vix}
    r = call(inputs)
    chosen = r.data["comparison"][OPEN]
    assert chosen["filter"] == "^VIX" and chosen["selected"] is True
    assert chosen["filter_as_of"] == PREV.isoformat()
    assert chosen["threshold_pct"] == pytest.approx(0.31497, abs=1e-5)
    del vix.daily[PREV]
    assert call(inputs).data["comparison"][OPEN]["filter"] == "20-session realised"


def test_immutable_baseline_and_independent_direction():
    t = tape()
    base = market()
    if base.data["direction"] == "UP":
        t.intraday[END] = Candle(100, 98)
    trial = call({"ES": t}, COMPARE)
    for key in [
        "prediction",
        "strength",
        "cfd_signal",
        "expected_return_pct",
        "estimates",
    ]:
        assert trial.data[key] == base.data[key]
    changed = call({"ES": t})
    d = changed.data
    assert d["direction"] != base.data["direction"]
    assert d["cfd_signal"] == "neutral"
    assert d["baseline_estimate"] == base.data["estimates"][OPEN]
    assert d["estimates"][OPEN]["return_model"] == MODEL_VERSION
    assert d["model_version"] == TRIAL_VERSION
    assert "backtest" not in d["estimates"][OPEN]
    assert d["comparison"][OPEN]["reference_at"] == US.previous.end.isoformat()


@pytest.mark.parametrize(
    "kind", ["flat", "wrong", "no_anchor", "stale", "future", "missing"]
)
def test_ineligible_future_defers_to_baseline(kind):
    t = tape()
    if kind == "flat":
        t.intraday[END] = Candle(100, 100)
    if kind == "wrong":
        t.symbol = "ESZ26.CME"
    if kind == "no_anchor":
        del t.intraday[US.previous.end]
    if kind in ["stale", "future"]:
        t.intraday[END + timedelta(minutes=25 if kind == "future" else -25)] = (
            t.intraday.pop(END)
        )
    d = call({"ES": t} if kind != "missing" else {}).data
    assert d["comparison"][OPEN]["method"] == "fallback"
    assert d["direction"] == market().data["direction"]
    assert d["model_version"] == MODEL_VERSION


def test_timing_and_opt_out():
    periods, _ = coordinator._plan(NOW)
    assert feeds.plan(periods, NOW, {**DEFAULTS, CONF_MODE: BASELINE}, True) == {}
    core = feeds.plan(periods, NOW, {**DEFAULTS, CONF_EXTENDED: False})
    assert {"ES", "^VIX", "^VXSLV", "^GVZ", "^OVX"} <= core.keys()
    assert "F100.AX" not in core and "NQ=F" not in core
    morning = feeds.plan(periods, NOW, DEFAULTS)
    assert "F100.AX" in morning and "NQ=F" in morning and "^FTSE" not in morning
    assert len(morning) == len({r.symbol for r in morning.values()})
    later = NOW.replace(hour=14, minute=15)
    at_us = feeds.plan(coordinator._plan(later)[0], later, DEFAULTS, True)
    assert set(at_us) == {"ES", "^VIX", "^FTSE"}
    sunday = datetime(2026, 12, 27, 12, tzinfo=UTC)
    assert not feeds.plan(coordinator._plan(sunday)[0], sunday, DEFAULTS)


def test_uk_closes_need_verified_timestamp_and_prior_rebasing():
    history = bars(PREV)
    asx = window("ASX", NOW).previous
    fx = Tape(
        "AUDGBP=X", {signals.stamp(b.day, 7): Candle(0.5, 0.5) for b in history[-7:]}
    )
    fx.intraday[END] = Candle(0.5, 0.5)
    fund = Tape(
        "F100.AX",
        daily={b.day: Candle(2 * b.open, 2 * b.open, 100) for b in history[-7:]},
        confirmed=asx.end,
    )
    fund.daily[D] = Candle(200, 2 * history[-1].close * 1.01, 100)
    prices = {"F100.AX": fund, "AUDGBP=X": fx}
    assert signals.london_inputs(UK, NOW, prices, history, US)["F100"] == pytest.approx(
        1
    )
    fund.confirmed = NOW + timedelta(minutes=1)
    assert not signals.london_inputs(UK, NOW, prices, history, US)
    fund.confirmed = asx.end - timedelta(hours=2)
    assert not signals.london_inputs(UK, NOW, prices, history, US)


def uk_prices():
    return {
        "HKDGBP=X": Tape("HKDGBP=X", {END: Candle(0.1, 0.1)}),
        "0005.HK": Tape("0005.HK", {END: Candle(100, 101, 10)}),
        "2888.HK": Tape("2888.HK", {END: Candle(100, 101, 10)}),
        "HSBA.L": Tape("HSBA.L", daily={PREV: Candle(1000, 1000), D: Candle(900, 900)}),
        "STAN.L": Tape("STAN.L", daily={PREV: Candle(1000, 1000)}),
    }


def test_uk_forecast_and_separate_first_five_minutes():
    inputs = uk_prices()
    r = market("ftse100", OPEN, UK)
    before = r.data["direction"]
    choices = signals.candidates(
        "ftse100", {"ftse100": UK, "sp500": US}, NOW, inputs, r, OPTIONS
    )
    assert set(choices) == {DAILY, EARLY}
    assert choices[EARLY]["direction"] == "UP"
    signals.attach(r.data, choices, OPTIONS)
    assert r.data["direction"] == before and r.data["model_version"] == MODEL_VERSION
    r.data["generated_at"] = NOW.isoformat()
    book = Journal()
    book.observe("ftse100", r, NOW, OPEN)
    close = signals.stamp(D, 8, 5)
    f = Tape("^FTSE", {close: Candle(111, 125)})
    book.reconcile_early(r, f, close + timedelta(minutes=10))
    row = book.records["ftse100"][D.isoformat()]
    assert "early_actual" not in row
    book.reconcile_early(r, f, close + timedelta(minutes=15))
    assert row["early_actual"] == "UP" and "actual" not in row
    assert not list(book.pending_early(close + timedelta(hours=2)))
    done = Result({"symbol": "^FTSE"})
    book.observe("ftse100", done, close + timedelta(hours=2), DAILY)
    assert done.data["last_0805_result"] == "Correct"
    assert done.data["comparison_performance"]["morning"][EARLY]["count"] == 1


def test_regressions_reject_in_sample_inference_and_clip():
    assert signals.fitted("uk", {"HSBA": 1}, date(2025, 12, 31)) is None
    assert signals.fitted("uk", {"HSBA": 4}, D) == signals.fitted(
        "uk", {"HSBA": 100}, D
    )
    assert signals.fitted("uk", {"HSBA": float("nan")}, D)[1] == []
    assert signals._regression("uk", {"HSBA": 1}, D, 2, "test") is None


def test_recorded_morning_and_ny_forecasts_are_independent_and_restart_safe():
    m = call({"ES": tape()})
    book = Journal()
    book.observe("sp500", m, NOW, DAILY)
    book = Journal(json.loads(json.dumps(book.records)))
    for i, price in enumerate([97, 103]):
        now = NOW.replace(hour=14, minute=15 + i)
        r = call({"ES": tape(price=price, now=now)}, now=now)
        book.observe("sp500", r, now, DAILY)
    latest = book.records["sp500"][D.isoformat()]
    assert latest["morning"]["comparison"][OPEN]["direction"] == "UP"
    assert latest["us_preopen"]["comparison"][OPEN]["direction"] == "DOWN"
    assert latest["latest"]["comparison"][OPEN]["direction"] == "UP"
    assert "intraday" not in json.dumps(latest)
    assert len(json.dumps(r.data, allow_nan=False).encode()) < 16384


def test_paired_scores_and_selection_never_mix_slots_or_flat_days():
    from custom_components.market_prediction.history import _compare

    rows = []
    for i in range(65):
        row = {
            "actual": {OPEN: "UP" if i < 64 else "FLAT"},
            "morning": {
                "trial_model": TRIAL_VERSION,
                "comparison": {
                    OPEN: {
                        "direction": "UP" if i < 48 else "DOWN",
                        "baseline": "DOWN",
                        "method": "move" if i < 50 else "fallback",
                        "selected": i < 32,
                    }
                },
            },
        }
        rows.append(row)
    result = _compare(rows, "morning", OPEN)
    assert result["count"] == 64 and result["accuracy"] == 75
    assert result["up_accuracy"] == 100 and result["down_accuracy"] == 0
    assert result["baseline_accuracy"] == 0 and result["fallback_count"] == 14
    assert result["selected_coverage"] == 50 and result["selected"]["accuracy"] == 100
    assert _compare(rows, "us_preopen", OPEN)["count"] == 0
    rows[0]["morning"]["trial_model"] = "obsolete"
    assert _compare(rows, "morning", OPEN)["count"] == 63


def test_provider_error_never_blocks_core_market(entry, hass, monkeypatch):
    def missing(req, now):
        if req.symbol != "^VIX":
            raise ValueError("private diagnostic")
        return Tape(req.symbol)

    monkeypatch.setattr(feeds, "fetch", missing)
    service = coordinator.MarketPredictionCoordinator(hass, entry)
    result = asyncio.run(
        service._extra_prices(
            {"ES": Request("ESH27.CME"), "^VIX": Request("^VIX")}, NOW
        )
    )
    assert set(result) == {"^VIX"}
    merged = market()
    coordinator._compare({"sp500": merged}, {"sp500": US}, NOW, result, OPTIONS)
    assert merged.data["comparison"][OPEN]["method"] == "fallback"
    assert "private diagnostic" not in str(merged.data)
    broken = Mock(side_effect=ValueError("private diagnostic"))
    monkeypatch.setattr(signals, "candidates", broken)
    coordinator._compare({"sp500": merged}, {"sp500": US}, NOW, result, OPTIONS)
    assert merged.data["comparison_error"] == "Using 3.0.2"


def test_proxy_stale_and_inactive_never_create_trials():
    for state in (
        {"data_status": "Current", "proxy": True},
        {"data_status": "Stale data"},
        {},
    ):
        assert not signals.candidates("sp500", {}, NOW, {}, Result(state), OPTIONS)


def test_training_rejects_future_and_duplicate_labels():
    from tools.fit_signals import fit

    df = pd.DataFrame(
        {"ES": [-1.0, 1.0] * 60, "outcome": [-1.0, 1.0] * 60},
        index=pd.date_range("2025-01-01", periods=120),
    )
    cutoff = df.index[-1].date()
    n, beta, features = fit(df, cutoff)
    assert n == 120 and abs(beta) < 1e-8 and features["ES"][2] > 0
    with pytest.raises(ValueError):
        fit(df, cutoff - timedelta(days=1))
    with pytest.raises(ValueError):
        fit(pd.concat([df, df]), cutoff)
    with pytest.raises(ValueError):
        fit(df.iloc[:50], cutoff)


def test_daily_commodities_use_current_and_previous_sessions_only():
    from custom_components.market_prediction.provider import Quote

    periods, _ = coordinator._plan(NOW)
    levels = {
        "ES": 1.0,
        "GBPUSD=X": 0.01,
        "EURUSD=X": -0.5,
        "JPY=X": 0.2,
        "ZN=F": -0.1,
        "HG=F": 0.3,
        "GC=F": 1.1,
        "SI=F": 1.4,
        "CL=F": 1.7,
        "BZ=F": 1.3,
        "NG=F": 0.8,
        "HO=F": 1.1,
        "RB=F": 0.9,
    }
    prices = {
        symbol: Tape(
            symbol,
            {signals.stamp(D, 0): Candle(100, 100), END: Candle(100, 100 + delta)},
        )
        for symbol, delta in levels.items()
    }
    for key in ("gold", "silver", "oil"):
        w = periods[key]
        prior = bars(w.previous.day)
        q = Quote(prior[-1].close * 1.02, NOW - timedelta(minutes=5), "quote")
        item = analyse(key, w, NOW, Prices(prior, q), {}, DAILY, 50)
        before = item.data["direction"]
        prices[feeds.VOL[key]] = Tape(feeds.VOL[key], daily={PREV: Candle(22, 22)})
        trials = signals.candidates(key, periods, NOW, prices, item, OPTIONS)
        assert list(trials) == [DAILY]
        assert trials[DAILY]["method"] == ("move" if key == "gold" else key)
        assert trials[DAILY]["filter_as_of"] == PREV.isoformat()
        assert trials[DAILY]["sample_at"] == q.stamp.isoformat()
        signals.attach(item.data, trials, OPTIONS)
        assert item.data["comparison"][DAILY]["baseline"] == before
        assert (
            signals.candidates(
                key, periods, NOW + timedelta(hours=1), prices, item, OPTIONS
            )
            == {}
        )


def test_async_sources_are_bounded_and_cancelled(entry, hass):
    async def go():
        service = coordinator.MarketPredictionCoordinator(hass, entry)
        ready = asyncio.Event()
        active = 0

        async def slow(*_args):
            nonlocal active
            active += 1
            if active == 3:
                ready.set()
            try:
                await asyncio.Event().wait()
            finally:
                active -= 1

        hass.async_add_executor_job = slow
        task = asyncio.create_task(
            service._extra_prices({str(i): Request(str(i)) for i in range(15)}, NOW)
        )
        await asyncio.wait_for(ready.wait(), 2)
        assert active == 3
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert active == 0

    asyncio.run(go())


def test_blocking_rate_limit_stops_queued_optional_requests(entry, hass):
    class YFRateLimitError(Exception):
        pass

    attempts = []

    async def blocked(func, req, now):
        attempts.append(req)
        raise YFRateLimitError()

    hass.async_add_executor_job = blocked
    service = coordinator.MarketPredictionCoordinator(hass, entry)
    items = {str(i): Request(str(i)) for i in range(8)}
    assert asyncio.run(service._extra_prices(items, NOW)) == {}
    assert len(attempts) == 1


def test_optional_timeout_preserves_completed_data(entry, hass, monkeypatch):
    monkeypatch.setattr(coordinator, "OPTIONAL_DEADLINE", 0.1)

    async def blocking(func, req, now):
        if req.symbol == "ready":
            return Tape(req.symbol)
        await asyncio.Event().wait()

    hass.async_add_executor_job = blocking
    service = coordinator.MarketPredictionCoordinator(hass, entry)
    partial = asyncio.run(
        service._extra_prices({"ok": Request("ready"), "pending": Request("slow")}, NOW)
    )
    assert list(partial) == ["ok"]


def test_only_reconciles_an_exact_early_bar():
    book = Journal()
    r = market("ftse100", DAILY, UK)
    calls = signals.candidates(
        "ftse100", {"sp500": US, "ftse100": UK}, NOW, uk_prices(), r, OPTIONS
    )
    signals.attach(r.data, calls, OPTIONS)
    r.data["generated_at"] = NOW.isoformat()
    book.observe("ftse100", r, NOW, DAILY)
    close = signals.stamp(D, 8, 5)
    later = close + timedelta(hours=1)
    for name, bar in [("^FTSE", close + feeds.FIVE), ("EWU", close)]:
        book.reconcile_early(r, Tape(name, {bar: Candle(100, 101)}), later)
    assert list(book.pending_early(later))
    assert not list(book.pending_early(later + timedelta(days=7)))
    assert "early_actual" not in book.records["ftse100"][D.isoformat()]
