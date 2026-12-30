"""Exercise time boundaries, level math, publication and independent next-day fits."""

from datetime import UTC, datetime, timedelta
from math import isclose

import pytest
from fixtures import bars

from custom_components.market_prediction import analysis, coordinator, outlook, sessions
from custom_components.market_prediction.const import DAILY, INTRADAY, MARKETS, OPEN
from custom_components.market_prediction.model import change

NOW = datetime(2026, 12, 29, 10, tzinfo=UTC)
CLOSE = NOW.replace(hour=16, minute=30)
LEAD = CLOSE - outlook.LEAD
BASE = {
    "symbol": "^FTSE",
    "direction": "UP",
    "cfd_signal": "long",
    "prev_close": 10938.0,
    "latest_close": 10950.25,
    "open": 10938.49,
    "expected_return_pct": 0.1551,
    "market_status": sessions.LIVE,
    "data_status": "Current",
    "stale": False,
    "proxy": False,
    "session": "2026-12-29",
    "previous_session": "2026-12-24",
    "prediction_horizon": DAILY,
    "market_open": NOW.replace(hour=8).isoformat(),
    "market_close": CLOSE.isoformat(),
    "generated_at": NOW.replace(microsecond=505865).isoformat(),
    "price_timestamp": NOW.replace(hour=9, minute=44, second=58).isoformat(),
    "data_granularity": "quote",
}


def run(at=NOW + timedelta(seconds=1), noise=0.004, key="ftse100", **kw):
    return outlook.review(key, BASE | kw, noise, at, NOW + timedelta(hours=2))


def test_delayed_ftse_quote_and_expiration():
    text, window, a, expiry = run()
    assert window == "Fresh 10:00–10:14" and expiry == NOW.replace(minute=14)
    assert a["active"] and a["forecast"] == "UP"
    assert a["quote"] == 10950.25 and a["reference_price"] == 10938
    assert a["estimated_price"] == 10954.96 and a["remaining"] == 4.71
    assert a["remaining_pct"] == round(change(10938 * 1.001551, 10950.25), 4)
    assert (
        a["level"] < a["estimated_price"] and a["level"] > 10938 and "BUY below" in text
    )
    assert abs((10938 * 1.001551 - a["level"]) - a["buffer"]) < 0.011
    assert a["quote_in_band"] is False
    expired, tag, b, until = run(at=expiry)
    assert "BUY" not in expired and tag == "Expired 10:14" and not b["active"]
    assert b["expired_level"] == a["level"] and "level" not in b and until == CLOSE
    closed, _, c, end = run(at=CLOSE)
    assert (
        closed == sessions.CLOSED
        and not c["active"]
        and "level" not in c
        and end is None
    )


def test_branches():
    short = run(
        direction="DOWN",
        cfd_signal="short",
        expected_return_pct=-1.0,
        latest_close=10920,
    )
    assert (
        "SELL above" in short[0]
        and 10828.62 < short[2]["level"] < 10920
        and short[2]["quote_in_band"]
    )
    assert (
        short[2]["upper_bound"] == 10938
        and short[2]["lower_bound"] == short[2]["level"]
    )
    daily = run(prev_close=100, latest_close=100.4, expected_return_pct=2, open=100.2)[
        2
    ]
    day = run(
        prev_close=100,
        latest_close=100.4,
        expected_return_pct=2,
        open=100.2,
        prediction_horizon=INTRADAY,
    )[2]
    assert daily["basis"] == "Previous close" and daily["estimated_price"] == 102
    assert day["basis"] == "Session open" and day["estimated_price"] == 102.2
    assert daily["quote_in_band"] and day["quote_in_band"]
    assert run(noise=0.002)[2]["level"] > run(noise=0.004)[2]["level"]
    assert run(price_timestamp=NOW.replace(minute=0).isoformat())[3] == NOW.replace(
        minute=15
    )
    assert run(market_close=NOW.replace(minute=4).isoformat())[3] == NOW.replace(
        minute=4
    )


@pytest.mark.parametrize(
    "key,price,base,move,unit",
    [
        ("gold", 3620.6, 3603.1001, 0.4876, "USD/oz"),
        ("silver", 42.82, 41.553, 3.0614, "USD/oz"),
        ("oil", 80.96, 79.89, 1.3159, "USD/bbl"),
        ("sp500", 7421, 7418.9702, 0.1294, "pts"),
    ],
)
def test_ticks_and_quote_past_target(key, price, base, move, unit):
    text, _, a, _ = run(
        key=key,
        latest_close=price,
        prev_close=base,
        expected_return_pct=move,
        symbol=MARKETS[key].symbol,
    )
    assert a["unit"] == unit
    if key in ("oil", "gold"):
        assert "reached" in text and "level" not in a
    if key == "oil":
        assert a["estimated_price"] == 80.94 and a["remaining"] == -0.02
    if "level" in a:
        tick = outlook.QUOTES[key][0]
        assert isclose(a["level"] / tick, round(a["level"] / tick))


@pytest.mark.parametrize(
    "patch,reason",
    [
        (dict(cfd_signal="neutral"), "neutral"),
        (dict(cfd_signal="short"), "disagree"),
        (dict(expected_return_pct=-1), "disagree"),
        (dict(expected_return_pct=0), "disagree"),
        (dict(latest_close=10937), "unconfirmed"),
        (dict(latest_close=10956), "reached"),
        (dict(latest_close=10938.01, expected_return_pct=0.01), "too little"),
        (dict(stale=True), "unavailable"),
        (dict(proxy=True, symbol="EWU"), "proxy"),
        (dict(data_status="Stale data"), "unavailable"),
        (dict(symbol="SPY"), "unavailable"),
        (dict(price_timestamp=None), "unavailable"),
        (dict(price_timestamp="invalid"), "unavailable"),
        (dict(price_timestamp=NOW.replace(hour=7).isoformat()), "unavailable"),
        (dict(price_timestamp=NOW.replace(hour=11).isoformat()), "unavailable"),
        (dict(price_timestamp=NOW.replace(hour=9, minute=29).isoformat()), "too old"),
        (dict(generated_at=NOW.replace(tzinfo=None).isoformat()), "unavailable"),
        (dict(generated_at=NOW.replace(minute=1).isoformat()), "unavailable"),
        (dict(market_close=None), "unavailable"),
        (dict(session="2026-12-30"), "unavailable"),
        (dict(previous_session="2026-12-29"), "unavailable"),
        (dict(prediction_horizon=OPEN), "unavailable"),
        (dict(prediction_horizon="invalid"), "unavailable"),
        (dict(data_granularity="daily"), "unavailable"),
        (dict(latest_close=None), "unavailable"),
        (dict(prev_close=0), "unavailable"),
        (dict(expected_return_pct=float("nan")), "unavailable"),
        (dict(expected_return_pct=None), "unavailable"),
        (dict(latest_close=float("inf")), "unavailable"),
        (dict(market_status=sessions.HOLIDAY), "holiday"),
        (dict(market_status=sessions.WEEKEND), "Weekend"),
        (dict(market_status=sessions.CLOSED), "closed"),
    ],
)
def test_no_watch(patch, reason):
    text, _, a, _ = run(**patch)
    assert reason in text and "level" not in a and not a["active"]
    assert "BUY" not in text and "SELL" not in text


def test_premarket_daily_and_late():
    prior = NOW.replace(day=24, hour=12, minute=30)
    issue = NOW.replace(hour=7, minute=45)
    kw = dict(
        generated_at=issue.isoformat(),
        price_timestamp=prior.isoformat(),
        market_status=sessions.PRE,
        data_granularity="daily",
        latest_close=10938.0,
    )
    text, window, a, expire = run(at=issue, **kw)
    assert not a["active"] and "quote" not in a and "level" not in a
    assert (
        window == "Opens 08:00"
        and expire.hour == 8
        and a["estimated_price"] == 10954.96
    )
    late = run(**kw)
    assert late[1] == "Awaiting quote" and "estimated_price" not in late[2]
    assert run(at=issue, prediction_horizon=OPEN, **kw)[2]["horizon"] == "Open"
    assert (
        "unavailable" in run(at=issue, prediction_horizon=INTRADAY, **kw, open=None)[0]
    )
    assert "history" in run(noise=None)[0]


@pytest.mark.parametrize(
    "t,uk,expected",
    [
        ("2026-12-24T10:00", "2026-12-24T12:30", "2026-12-29"),
        ("2026-12-31T11:00", "2026-12-31T12:30", "2027-01-04"),
        ("2026-12-29T10:00", "2026-12-29T16:30", "2026-12-30"),
        ("2026-12-18T09:00", "2026-12-18T16:30", "2026-12-21"),
        ("2026-07-14T06:00", "2026-07-14T15:30", "2026-07-15"),
        ("2026-12-25T11:00", None, None),
        ("2026-12-28T09:00", None, None),
        ("2026-12-27T12:00", None, None),
    ],
)
def test_calendar(t, uk, expected):
    now = datetime.fromisoformat(t).replace(tzinfo=UTC)
    c = outlook.uk_close(sessions.window("LSE", now), now)
    if not uk:
        assert c is None
        return
    assert c == datetime.fromisoformat(uk).replace(tzinfo=UTC)
    assert outlook.uk_close(sessions.window("LSE", c), c) == c
    assert outlook.next_check(c, now, c, False) == c - outlook.LEAD
    assert outlook.next_check(c, c - outlook.LEAD, c, False) == c - outlook.RETRY
    assert outlook.next_check(c, c - outlook.LEAD, c, True) == c
    assert str(sessions.window("LSE", c - outlook.LEAD).following.day) == expected


def evening(at=LEAD):
    periods, _ = coordinator._plan(at)
    results = {}
    for key, w in periods.items():
        prior = bars(w.previous.day)
        d = BASE | dict(
            session=str(w.session.day) if w.session else None,
            latest_close=116,
            open=115.5,
            symbol=MARKETS[key].symbol,
            price_timestamp=(at - timedelta(minutes=16)).isoformat(),
        )
        results[key] = analysis.Result(d, prior)
    return periods, results


def test_no_lookahead_or_journal_mutation():
    p, r = evening()
    noise, x = outlook.prepare(p, r, LEAD, CLOSE)
    assert set(x) == {"ftse100", "sp500", "gold"} and set(noise) == set(MARKETS)
    assert all(
        v["session"] == "2026-12-30" and v["training_sessions"] == 450
        for v in x.values()
    )
    assert all(v["reference_price"] == 116 for v in x.values())
    assert "outlook" not in r["ftse100"].data
    # The result ignores the current nowcast and never consumes the eventual close.
    r["ftse100"].data.update(direction="DOWN", expected_return_pct=57.0)
    assert outlook.prepare(p, r, LEAD, CLOSE)[1] == x
    r["ftse100"].data["latest_close"] = 110
    assert outlook.prepare(p, r, LEAD, CLOSE)[1]["ftse100"] != x["ftse100"]
    r["ftse100"].data["open"] = None
    r["gold"].data["price_timestamp"] = (CLOSE - timedelta(minutes=31)).isoformat()
    r["sp500"].data["proxy"] = True
    assert not outlook.prepare(p, r, LEAD, CLOSE)[1]
    assert not outlook.publish({}, x, CLOSE, CLOSE)
    assert not outlook.publish({}, dict(gold=x["gold"]), CLOSE, LEAD)
    assert not outlook.publish({}, x, CLOSE, LEAD - timedelta(seconds=1))
    first = outlook.publish({}, x, CLOSE, LEAD)
    assert first["prepared_at"] == LEAD.isoformat()
    assert (
        outlook.publish(first, {"ftse100": {}}, CLOSE, CLOSE - timedelta(seconds=2))
        is first
    )
    assert outlook.publish(first, {}, CLOSE, CLOSE) is first


def test_early_close_never_relabels_yesterdays_sp_as_today():
    early = LEAD.replace(day=24, hour=12)
    p, r = evening(early)
    assert p["sp500"].status == sessions.PRE
    m = outlook.prepare(p, r, early, early + outlook.LEAD)[1]
    assert set(m) == {"ftse100", "gold"}
    assert m["ftse100"]["session"] == "2026-12-29"
    assert m["gold"]["session"] == "2026-12-28"
    assert not outlook.prepare(
        p, r, early - timedelta(minutes=1), early + outlook.LEAD
    )[1]
