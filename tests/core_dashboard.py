"""Render the live dashboard card in isolated HA and check data references."""

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples"

sys.path.insert(0, str(ROOT))
from custom_components.market_prediction import outlook  # noqa: E402

NAMES = tuple(outlook.MARKETS)

CARD = yaml.safe_load((HERE / "forecast-card.yaml").read_text("utf-8"))
PREFIX = "sensor.market_prediction_system_"
BELL = PREFIX + "london_close"
BASE = datetime(2026, 12, 29, 10, tzinfo=UTC)
LIVE = {
    "ftse100": (
        "ftse_100",
        10938.0,
        10950.25,
        0.1551,
        "09:44:58",
        "2026-12-24",
        "08:00",
        "16:30",
    ),
    "sp500": (
        "s_p_500",
        7418.9702,
        7418.9702,
        0.1294,
        "21:00:00",
        "2026-12-28",
        "14:30",
        "21:00",
    ),
    "gold": (
        "gold_futures",
        3603.1001,
        3620.6,
        0.4876,
        "09:49:55",
        "2026-12-28",
        "23:00",
        "22:00",
    ),
    "oil": (
        "crude_oil",
        79.89,
        80.96,
        1.3159,
        "09:49:58",
        "2026-12-28",
        "23:00",
        "22:00",
    ),
    "silver": (
        "silver_futures",
        41.553,
        42.82,
        3.0614,
        "09:49:55",
        "2026-12-28",
        "23:00",
        "22:00",
    ),
}
NOISE = {"ftse100": 0.004, "sp500": 0.006, "gold": 0.005, "oil": 0.015, "silver": 0.02}


async def run(root):
    current = CARD["cards"][-1]["entities"]
    assert CARD["grid_options"] == {"columns": 12, "rows": "auto"}
    assert (
        len(
            [
                r
                for r in current
                if r.get("name") == "Expected return"
                or r.get("row", {}).get("name") == "Expected return"
            ]
        )
        == 5
    )
    assert len([r for r in current if r.get("entity", "").endswith("_prediction")]) == 5
    assert len([r for r in current if r.get("entity", "").endswith("_cfd_signal")]) == 5
    for tap in ("tap_action", "icon_tap_action"):
        a = CARD["cards"][0][tap]
        assert a == {
            "action": "perform-action",
            "perform_action": "homeassistant.update_entity",
            "target": {"entity_id": "sensor.ftse_100_prediction"},
        }
    h = core.HomeAssistant(root)
    h.config.skip_pip = True
    loader.async_setup(h)
    h.config_entries = config_entries.ConfigEntries(h, {})
    try:
        await h.config.async_set_time_zone("Europe/London")
        assert await bootstrap.async_load_base_functionality(h)
        cards = [
            Template(c["content"], h) for c in CARD["cards"] if c["type"] == "markdown"
        ]

        def render(at):
            with patch.object(dt_util, "now", return_value=at):
                return [t.async_render() for t in cards]

        def iso(t, day="2026-12-29"):
            return day + "T" + t + "+00:00"

        def set_market(k, at, patches=None):
            stem, ref, price, r, ts, prior, start, end = LIVE[k]
            raw = {
                "market_status": "Pre-market" if k == "sp500" else "Market open",
                "data_status": "Current",
                "stale": False,
                "proxy": False,
                "symbol": outlook.MARKETS[k].symbol,
                "session": "2026-12-29",
                "previous_session": prior,
                "generated_at": BASE.isoformat(),
                "market_open": iso(start, prior if start == "23:00" else "2026-12-29"),
                "market_close": iso(end),
                "price_timestamp": iso(ts, prior if k == "sp500" else "2026-12-29"),
                "prev_close": ref,
                "latest_close": price,
                "expected_return_pct": r,
                "prediction_horizon": "close_vs_previous_close",
                "data_granularity": "daily" if k == "sp500" else "quote",
                "cfd_signal": "long",
                "direction": "UP",
            }
            raw.update(patches or {})
            text, window, a, _ = outlook.review(
                k, raw, NOISE[k], at, BASE + timedelta(hours=2)
            )
            h.states.async_set(
                PREFIX + stem + "_price_guide", text, {**a, "review_window": window}
            )
            h.states.async_set(PREFIX + stem + "_review_window", window, {})

        assert "Unavailable" in render(BASE)[0]
        assert "schedule unavailable" in render(BASE)[1]
        h.states.async_set(BELL, iso("16:30"), {"device_class": "timestamp"})
        for k in NAMES:
            set_market(k, BASE)
        a, b = render(BASE)
        print(a, b, sep="\n", flush=True)
        for term in (
            "10,938.00",
            "10,954.96",
            "09:44",
            "10,950.25",
            "+4.71",
            "10:14",
            "10:00",
            "12:00",
            "14:30",
            "80.94",
            "-0.02",
            "USD/bbl",
            "USD/oz",
            "pts",
            "BUY below",
            "Wait · at or near estimate",
            "3.0614%",
        ):
            assert term in a, term
        assert "16:30" in b and "07:55" in b
        # A sub-tick move may be stored as -0.0. Show zero without either sign.
        for key, decimals in (("gold", 2), ("silver", 3)):
            ref = LIVE[key][1]
            for move in (-0.0001, 0.0, 0.0001):
                set_market(key, BASE, dict(latest_close=ref, expected_return_pct=move))
                result = render(BASE)[0]
                assert f"Gap **{0.0:.{decimals}f}**" in result, (key, move)
            set_market(key, BASE)
        set_market(
            "gold",
            BASE,
            dict(prev_close=3564.20, latest_close=3558.40, expected_return_pct=-0.1628),
        )
        assert "**3,558.40** · Gap **0.00**" in render(BASE)[0]
        set_market("gold", BASE)
        assert render(BASE)[0] == a
        assert "BUY" not in render(BASE + timedelta(minutes=22))[0]
        set_market(
            "ftse100",
            BASE,
            dict(
                expected_return_pct=-1,
                direction="DOWN",
                cfd_signal="short",
                latest_close=10904,
            ),
        )
        assert "SELL above" in render(BASE)[0]
        at = BASE + timedelta(minutes=22)
        for k in NAMES:
            set_market(k, at)
        expired = render(at)[0]
        assert "BUY" not in expired and "SELL" not in expired and "Expired" in expired
        for status in ("Weekend", "Market holiday", "Market closed"):
            for k in NAMES:
                set_market(
                    k,
                    at,
                    dict(market_status=status, next_open="2026-12-30T08:00:00+00:00"),
                )
            result = render(at)[0]
            assert status in result and "BUY" not in result and "Quote " not in result
        for k in NAMES:
            set_market(k, at, dict(proxy=True))
        result = render(at)[0]
        assert "proxy" in result and "BUY" not in result and "pts" not in result
        m = {
            "session": "2026-12-30",
            "direction": "MIXED",
            "reference_price": 10938.0,
            "estimated_close": 10932.51,
            "quote_at": iso("16:09"),
        }
        h.states.async_set(
            BELL, iso("16:30"), {"provisional": True, "markets": {"ftse100": m}}
        )
        assert "MIXED" in render(BASE)[1]
        assert "MIXED" not in render(BASE + timedelta(days=1))[1]
        print(
            "PASS all source rows, both refresh targets, live numbers on sample volatility, missing, expired, unavailable, proxy, holidays, short, preview and calendar rollover"
        )
    finally:
        await h.async_stop(force=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with TemporaryDirectory(prefix="market-dash-") as folder:
        asyncio.run(run(folder))
