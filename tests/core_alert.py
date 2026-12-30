"""Exercise the in-place update in a real offline HA with a local-only notification collector."""

import asyncio
import logging
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pandas_market_calendars as calendars
import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.components.homeassistant.triggers import time as trigger_time
from homeassistant.const import __version__
from homeassistant.helpers import condition, script
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples"

CONFIG = yaml.safe_load((HERE / "market-alert.yaml").read_text("utf-8"))
BELL = "sensor.market_prediction_system_london_close"
LSE = {
    d.date().isoformat(): end.to_pydatetime()
    for d, end in calendars.get_calendar("LSE")
    .schedule("2025-12-01", "2028-01-31")["market_close"]
    .items()
}
DAYS = list(LSE)
UK = ZoneInfo("Europe/London")
STEMS = ("ftse_100", "s_p_500", "gold_futures")
KEYS = ("ftse100", "sp500", "gold")
MONDAY = "2026-12-28"


def local(day, time):
    return datetime.fromisoformat(day + "T" + time).replace(tzinfo=UK)


def sample(close, day):
    prepared = close - timedelta(minutes=4, seconds=40)
    rows = {}
    for j, key in enumerate(KEYS):
        price = (10938.0, 7418.97, 3620.60)[j]
        move = (0.1551, -0.1294, 0.4876)[j]
        rows[key] = {
            "session": day,
            "direction": ("UP", "DOWN", "MIXED")[j],
            "reference_price": price,
            "expected_return_pct": move,
            "estimated_close": round(price * (1 + move / 100), 2),
            "quote_at": (prepared - timedelta(minutes=15)).isoformat(),
        }
    return dict(
        for_close=close.isoformat(),
        prepared_at=prepared.isoformat(),
        markets=rows,
        provisional=True,
        device_class="timestamp",
    )


async def validate(root):
    assert __version__ == "2026.12.2"
    morning = {
        "trigger": "time",
        "at": "07:55:00",
        "weekday": ["mon", "tue", "wed", "thu", "fri"],
        "id": "morning",
    }
    assert CONFIG["triggers"] == [morning, dict(morning, at=BELL, id="closing")]
    assert CONFIG["mode"] == "single"
    assert [a.get("action") for a in CONFIG["actions"] if "action" in a] == [
        "notify.mobile_app_your_phone"
    ]
    h = core.HomeAssistant(root)
    h.config.skip_pip = True
    loader.async_setup(h)
    h.config_entries = config_entries.ConfigEntries(h, {})
    sent = []
    checked = 0

    async def collect(call):
        sent.append(dict(call.data))

    try:
        await h.config.async_set_time_zone("Europe/London")
        assert await bootstrap.async_load_base_functionality(h)
        h.services.async_register("notify", "mobile_app_your_phone", collect)
        cfg = await async_validate_config_item(h, "automation", deepcopy(CONFIG))
        guard = await condition.async_conditions_from_config(
            h, cfg["conditions"], logging.getLogger("market_prediction"), "briefing"
        )
        seq = script.Script(h, cfg["actions"], "briefing", "automation")

        async def case(
            slot="morning",
            day="2026-12-29",
            when=None,
            expect=True,
            manual=False,
            edits=None,
            edit=None,
            omit=False,
            prior=True,
            forced=False,
        ):
            nonlocal checked
            close = LSE.get(day)
            n = (
                local(day, when)
                if when
                else close.astimezone(UK)
                if close and slot == "closing"
                else local(day, "07:55" if slot == "morning" else "16:30")
            )
            then = next(d for d in DAYS if d > day)
            prev = max(d for d in DAYS if d < day)
            is_am = slot == "morning"
            info = sample(
                LSE[prev] if is_am else close or LSE[prev], day if is_am else then
            )
            if edit:
                edit(info)
            if not prior:
                info = {"device_class": "timestamp"}
            if omit:
                h.states.async_remove(BELL)
            else:
                h.states.async_set(
                    BELL, close.isoformat() if close else "unknown", info
                )
            sent.clear()
            for j, k in enumerate(STEMS):
                name = f"sensor.{k}_prediction"
                target = (
                    f"sensor.market_prediction_system_{k}_prediction_expected_return"
                )
                trading = bool(close) or j > 0
                available = trading and (is_am or j > 0)
                status = (
                    ("Pre-market" if j < 2 else "Market open")
                    if available
                    else "Market closed"
                )
                d = {
                    "market_status": status,
                    "session": day if available else None,
                    "data_status": "Current" if available else status,
                    "stale": False,
                    "generated_at": local(day, "07:45:44").astimezone(UTC).isoformat(),
                    "prediction_horizon": "close_vs_previous_close",
                    "prev_close": (10938.0, 7418.97, 3603.1001)[j],
                    "forecast": ("DOWN", "DOWN", "UP")[j] if available else status,
                    "pct": ("-0.15", "-0.30", "0.4876")[j],
                }
                d.update((edits or {}).get(j, {}))
                value, move = d.pop("forecast"), d.pop("pct")
                paired = d.pop("paired", d.get("generated_at"))
                if value is None:
                    h.states.async_remove(name)
                else:
                    h.states.async_set(name, value, d)
                h.states.async_set(target, move, {"generated_at": paired})
            args = (
                {}
                if manual
                else {"trigger": {"id": slot, "platform": "time", "now": n}}
            )
            with (
                patch.object(dt_util, "now", return_value=n),
                patch.object(
                    dt_util,
                    "start_of_local_day",
                    return_value=n.replace(hour=0, minute=0, second=0),
                ),
                patch.object(dt_util, "utcnow", return_value=n.astimezone(UTC)),
            ):
                if forced or guard.async_check(variables=args):
                    await seq.async_run(args, core.Context())
                await h.async_block_till_done()
            assert len(sent) == int(expect), (slot, day, n, edits, len(sent), sent)
            checked += 1
            if expect:
                assert "FTSE 100" in sent[0]["message"]
                return sent[0]["title"] + "\n" + sent[0]["message"]
            return ""

        e = await case("closing")
        print("CLOSE (synthetic)\n" + e, flush=True)
        assert "Tomorrow" in e and "Wed 30 Dec" in e and "Provisional" in e
        assert "16:10" in e and "10,938.00 → 10,954.96" in e and "Gold MIXED" in e
        m = await case()
        print("MORNING (synthetic)\n" + m, flush=True)
        assert (
            "FTSE 100 DOWN (was UP)" in m
            and "S&P 500 DOWN (same)" in m
            and "Gold UP (was MIXED)" in m
        )
        assert "10,938.00 → 10,921.59" in m
        assert "Next session" in await case("closing", day="2026-12-18")
        short = await case(
            "closing",
            day="2026-12-24",
            edit=lambda d: d["markets"]["gold"].update(session="2026-12-28"),
        )
        assert "Tue 29 Dec" in short and "12:10" in short and "Gold 28 Dec" in short
        assert "Mon 04 Jan" in await case("closing", day="2026-12-31")
        assert "16:10" in await case("closing", day="2026-07-14")
        await case(day="2026-07-14")
        for slot in ("morning", "closing"):
            for t in ("07:40", "09:00", "12:30", "16:32", "18:40"):
                await case(slot, when=t, expect=False)
            await case(slot, manual=True, forced=True, expect=False)
            for holiday in ("2026-12-25", "2026-12-26", "2026-12-27", MONDAY):
                await case(slot, day=holiday, expect=False, forced=True)
        for item in (
            {"forecast": None},
            {"forecast": "unknown"},
            {"forecast": "unavailable"},
            {"data_status": "Data error"},
            {"market_status": "Market closed"},
            {"market_status": "Market holiday"},
            {"stale": True},
            {"generated_at": None},
            {"generated_at": "bad"},
            {"session": "2026-12-24"},
            {"stale": None},
            {"generated_at": "2026-12-29T07:44:59+00:00"},
            {"generated_at": "2026-12-29T07:55:01+00:00"},
        ):
            await case(edits={0: item}, expect=False)
        assert "10,938" not in await case(edits={0: {"paired": "old"}})
        assert "10,938" not in await case(edits={0: {"pct": "unknown"}})
        assert "10,938" not in await case(
            edits={0: {"forecast": "UP (EWU proxy)", "data_status": "Proxy"}}
        )
        assert "S&P 500" not in await case(
            edits={1: {"market_status": "Market holiday"}}
        )
        assert "Gold" not in await case(edits={2: {"forecast": "unavailable"}})
        assert "(was" not in await case(omit=True)
        assert "(same)" not in await case(prior=False)
        assert "S&P 500" not in await case(
            "closing", edit=lambda d: d["markets"].pop("sp500")
        )
        assert "Gold" not in await case(
            "closing", edit=lambda d: d["markets"]["gold"].update(quote_at="bad")
        )
        for edit in (
            lambda d: d.update(provisional=False),
            lambda d: d.update(for_close="2026-12-24T12:30:00+00:00"),
            lambda d: d.update(prepared_at="2026-12-29T16:24:59+00:00"),
            lambda d: d.update(prepared_at="2026-12-29T16:30:00+00:00"),
            lambda d: d["markets"].pop("ftse100"),
            lambda d: d["markets"]["ftse100"].update(direction="unknown"),
            lambda d: d["markets"]["ftse100"].update(
                quote_at="2026-12-29T15:59:59+00:00"
            ),
            lambda d: d["markets"]["ftse100"].update(
                quote_at="2026-12-29T16:26:00+00:00"
            ),
            lambda d: d["markets"]["ftse100"].update(reference_price=None),
            lambda d: d["markets"]["ftse100"].update(session="2026-12-29"),
        ):
            await case("closing", expect=False, edit=edit)
        await case("closing", expect=False, omit=True)
        await case("closing", expect=False, prior=False)
        await case("closing", when="16:30", day="2026-12-24", expect=False)
        closed = 0
        for j in range(730):
            d = (datetime(2026, 1, 1) + timedelta(days=j)).date()
            if d.weekday() < 5 and d.isoformat() not in LSE:
                for slot in ("morning", "closing"):
                    await case(slot, day=str(d), expect=False)
                closed += 1
        print(
            f"PASS {checked} script checks, {closed} UK weekday holidays, no phone connection",
            flush=True,
        )

        # Capture the Core time trigger's own scheduled callback, including a date change.
        scheduled = {}

        def keep(hass, cb, at):
            scheduled[at] = cb
            return lambda: scheduled.pop(at, None)

        actual = []

        async def fire(variables, context=None):
            actual.append(variables["trigger"]["id"])

        t = LSE["2026-12-29"]
        h.states.async_set(BELL, t.isoformat(), {"device_class": "timestamp"})
        with (
            patch.object(trigger_time, "async_track_point_in_time", keep),
            patch.object(dt_util, "utcnow", return_value=t - timedelta(minutes=5)),
        ):
            remove = await trigger_time.async_attach_trigger(
                h,
                cfg["triggers"][1],
                fire,
                {"trigger_data": {"id": "closing"}, "variables": {}},
            )
            assert list(scheduled) == [t]
            h.states.async_set(BELL, t.isoformat(), sample(t, "2026-12-30"))
            await h.async_block_till_done()
            assert list(scheduled) == [t]
            scheduled[t](t)
            await h.async_block_till_done()
            assert actual == ["closing"]
            h.states.async_set(BELL, "unknown", {"device_class": "timestamp"})
            await h.async_block_till_done()
            assert not scheduled
            early = LSE["2026-12-31"]
            h.states.async_set(BELL, early.isoformat(), {"device_class": "timestamp"})
            await h.async_block_till_done()
            assert list(scheduled) == [early] and early.hour == 12
            remove()
            assert not scheduled
        print(
            "PASS Core timestamp trigger scheduled exactly once, no holiday listener, early close rearmed",
            flush=True,
        )
    finally:
        await h.async_stop(force=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with TemporaryDirectory(prefix="market-alert-") as folder:
        asyncio.run(validate(folder))
