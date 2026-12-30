"""Run the real integration offline with synthetic price downloads and virtual timers."""

import asyncio
import logging
import shutil
import sys
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

import yaml
from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.helpers import condition, entity_component, entity_registry, script
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples"

DOMAIN = "market_prediction"
FIRST = datetime(2026, 12, 29, 10, tzinfo=UTC)
CLOSE = FIRST.replace(hour=16, minute=30)
PREFIX = "sensor.market_prediction_system_"
GUIDE = PREFIX + "ftse_100_price_guide"
WINDOW = PREFIX + "ftse_100_review_window"
BELL = PREFIX + "london_close"


class Clock(datetime):
    when = FIRST

    @classmethod
    def now(cls, tz=None):
        return cls.when


class Timers:
    def __init__(self):
        self.slots = {}

    def track(self, h, fn, at):
        key = object()
        self.slots[key] = (at, fn)
        return lambda: self.slots.pop(key, None)

    def to(self, when):
        Clock.when = when
        for k, (at, fn) in list(self.slots.items()):
            if at <= when and k in self.slots:
                self.slots.pop(k)
                fn(at)


async def verify_communication(h):
    alert = yaml.safe_load((HERE / "market-alert.yaml").read_text("utf-8"))
    dash = yaml.safe_load((HERE / "forecast-card.yaml").read_text("utf-8"))
    sent = []

    async def collect(call):
        sent.append(dict(call.data))

    h.services.async_register("notify", "mobile_app_your_phone", collect)
    cfg = await async_validate_config_item(h, "automation", deepcopy(alert))
    guard = await condition.async_conditions_from_config(
        h, cfg["conditions"], logging.getLogger("market_prediction"), "phone"
    )
    seq = script.Script(h, cfg["actions"], "phone", "automation")
    panels = [
        Template(c["content"], h) for c in dash["cards"] if c["type"] == "markdown"
    ]

    async def simulate(at, mode=None):
        now = at.astimezone(ZoneInfo("Europe/London"))
        with (
            patch.object(dt_util, "now", return_value=now),
            patch.object(
                dt_util,
                "start_of_local_day",
                return_value=now.replace(hour=0, minute=0, second=0),
            ),
        ):
            a, b = [p.async_render() for p in panels]
            assert "FTSE 100" in a and "S&P 500" in a and "Gold futures" in a
            assert "London schedule unavailable" not in b
            if mode is None:
                return a, b
            sent.clear()
            args = {"trigger": {"id": mode, "platform": "time", "now": now}}
            assert guard.async_check(variables=args)
            await seq.async_run(args, core.Context())
            await h.async_block_till_done()
            assert len(sent) == 1
            assert all(
                asset in sent[0]["message"] for asset in ("FTSE 100", "S&P 500", "Gold")
            )
            if mode == "closing":
                assert "provisional" in b and "Tomorrow" in sent[0]["title"]
                assert "Provisional" in sent[0]["message"]
            else:
                assert (
                    "Previous close" in sent[0]["message"]
                    and "update" in sent[0]["title"]
                )
                assert (
                    sent[0]["message"].count("(was ")
                    + sent[0]["message"].count("(same)")
                    == 3
                )
            return a, b

    return simulate


async def run(root):
    h = core.HomeAssistant(root)
    loader.async_setup(h)
    h.config.skip_pip = True
    h.config_entries = config_entries.ConfigEntries(h, {})
    sys.path.insert(0, root)
    try:
        await h.config.async_set_time_zone("Europe/London")
        await loader.async_get_custom_components(h)
        assert await bootstrap.async_load_base_functionality(h)
        from custom_components.market_prediction import (
            const,
            coordinator,
            feeds,
            sensor,
            sessions,
        )
        from custom_components.market_prediction.model import Bar
        from custom_components.market_prediction.provider import Prices, Quote

        by_symbol = {m.symbol: m.calendar for m in const.MARKETS.values()}
        by_symbol.update({"^N225": "JPX", "^AXJO": "ASX"})
        fetches = []

        def offline(symbol, session, now):
            fetches.append((symbol, now))
            w = sessions.window(by_symbol[symbol], now)
            prior = w.previous.day
            bars = tuple(
                Bar(prior - timedelta(days=i), 100.4, 100 + i * 0.001, 101, 98, 10)
                for i in reversed(range(610))
            )
            stamp = w.previous.end
            if session:
                bars += (Bar(session.day, 100, 101, 102, 99, 10),)
                stamp = now - timedelta(minutes=12)
            return Prices(bars, Quote(101, stamp, "quote"))

        def read(name):
            state = h.states.get(name)
            assert state is not None, name
            return state

        slots = Timers()
        checks = Timers()
        with (
            patch.object(feeds, "fetch", lambda *args: None),
            patch.object(coordinator, "download", offline),
            patch.object(coordinator, "datetime", Clock),
            patch.object(sensor, "datetime", Clock),
            patch.object(coordinator, "async_track_point_in_utc_time", checks.track),
            patch.object(sensor, "async_track_point_in_utc_time", slots.track),
        ):
            flow = await h.config_entries.flow.async_init(
                DOMAIN, context={"source": "user"}
            )
            created = await h.config_entries.flow.async_configure(flow["flow_id"], {})
            entry = created["result"]
            await h.async_block_till_done()
            assert entry.state is config_entries.ConfigEntryState.LOADED
            reg = entity_registry.async_get(h)
            rows = entity_registry.async_entries_for_config_entry(reg, entry.entry_id)
            ids = {item.unique_id: item.entity_id for item in rows}
            assert len(ids) == 37 and len({o.device_id for o in rows}) == 1
            # Exercise the example registry layout used by older installations.
            old = {
                "market_prediction_processing": "sensor.market_prediction_processing"
            }
            for key, stem, signal, suffix in (
                ("ftse100", "ftse_100", "ftse_100", "ftse_100_prediction"),
                ("sp500", "s_p_500", "s_p_500", "s_p_500_prediction"),
                ("gold", "gold_futures", "gold", "gold"),
                ("silver", "silver_futures", "silver", "silver"),
                ("oil", "crude_oil", "oil", "oil"),
            ):
                old["market_prediction_" + suffix] = f"sensor.{stem}_prediction"
                old["market_cfd_signal_" + key] = f"sensor.{signal}_cfd_signal"
                for field in ("confidence", "expected_return"):
                    old[f"market_prediction_{key}_{field}"] = (
                        f"{PREFIX}{stem}_prediction_{field}"
                    )
            for field in (
                "progress",
                "status",
                "current_source",
                "processing_time",
                "last_updated",
            ):
                old["market_prediction_" + field] = (
                    PREFIX + "market_prediction_" + field
                )
            assert len(old) == 26
            assert set(old).issubset(ids)
            for uid, correct in old.items():
                if ids[uid] != correct:
                    reg.async_update_entity(ids[uid], new_entity_id=correct)
            await h.async_block_till_done()
            assert all(h.states.get(n) is not None for n in old.values())
            simulate = await verify_communication(h)
            new = [
                n
                for uid, n in ids.items()
                if uid.endswith(("price_guide", "review_window", "london_close"))
            ]
            print("NEW", sorted(new), flush=True)
            assert len(new) == 11 and read(BELL).state == CLOSE.isoformat()
            assert read(BELL).attributes["device_class"] == "timestamp"
            assert "markets" not in read(BELL).attributes
            assert read(WINDOW).state == "Fresh 10:00–10:15", read(WINDOW)
            assert len(slots.slots) == 10
            assert len(checks.slots) == 1 and next(iter(checks.slots.values()))[
                0
            ] == FIRST.replace(hour=12)
            assert "Fresh 10:00" in (await simulate(FIRST))[0]
            n = len(fetches)
            slots.to(FIRST.replace(minute=15))
            assert (
                read(WINDOW).state == "Expired 10:15"
                and not read(GUIDE).attributes["active"]
            )
            assert len(fetches) == n
            print(
                "PASS independent expiry, no network, scheduled 12:00 check", flush=True
            )
            assert "Expired 10:15" in (await simulate(Clock.when))[0]
            Clock.when = FIRST.replace(minute=30)
            await entity_component.async_update_entity(h, "sensor.ftse_100_prediction")
            await h.async_block_till_done()
            assert set(s for s, at in fetches[n:] if at == Clock.when).issuperset(
                m.symbol for m in const.MARKETS.values()
            )
            assert read(WINDOW).state == "Fresh 10:30–10:45"
            print(
                "PASS all 26 prior IDs and manual refresh across five markets",
                flush=True,
            )
            co = entry.runtime_data
            Clock.when = FIRST.replace(hour=15, minute=1)
            await co.async_refresh()
            await h.async_block_till_done()
            assert next(iter(checks.slots.values()))[0] == CLOSE - timedelta(minutes=5)
            assert len(slots.slots) == 10
            Clock.when = CLOSE - timedelta(minutes=5)
            await co.async_refresh()
            await h.async_block_till_done()
            s = read(BELL)
            assert (
                s.attributes["for_close"] == CLOSE.isoformat()
                and s.attributes["prepared_at"] == Clock.when.isoformat()
            )
            snapshot = s.attributes["markets"]
            assert set(snapshot) == {"ftse100", "sp500", "gold"}, snapshot
            assert all(v["session"] == "2026-12-30" for v in snapshot.values())
            assert all(
                "2026-12-30" not in book for book in co._journal.records.values()
            )
            assert read(GUIDE).attributes["expires_at"] == CLOSE.isoformat()
            assert next(iter(checks.slots.values()))[0] == CLOSE
            slots.to(CLOSE)
            assert read(WINDOW).state == sessions.CLOSED
            await co.async_refresh()
            await h.async_block_till_done()
            assert (
                read(BELL).state == CLOSE.isoformat()
                and read(BELL).attributes["markets"] == snapshot
            )
            print(
                "PASS close-5 evaluation, timestamp, three separate next-session calls, unchanged through close, journal isolated",
                flush=True,
            )
            await simulate(CLOSE, "closing")
            Clock.when = FIRST.replace(day=30, hour=7, minute=45, second=30)
            await h.config_entries.async_reload(entry.entry_id)
            await h.async_block_till_done()
            assert read(BELL).state == CLOSE.replace(day=30).isoformat()
            assert read(BELL).attributes.get("markets") == snapshot, dict(
                read(BELL).attributes
            )
            assert read(GUIDE).state == "Wait · pre-market"
            assert read(WINDOW).state == "Opens 08:00"
            await simulate(Clock.when.replace(minute=55, second=0), "morning")
            print(
                "PASS coupled sensor, dashboard, next-session and revised 07:55 output with one collector call per slot",
                flush=True,
            )
            assert len(slots.slots) == 10 and len(checks.slots) == 1
            slots.to(Clock.when.replace(hour=8, minute=0, second=0))
            assert read(WINDOW).state == "Awaiting quote"
            assert "estimated_price" not in read(GUIDE).attributes
            assert await h.config_entries.async_unload(entry.entry_id)
            assert not slots.slots and not checks.slots
            print(
                "PASS reload restored outlook, rolled calendar, expired pre-market and cancelled all timers",
                flush=True,
            )
    finally:
        await h.async_stop(force=True)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="market-runtime-") as folder:
        shutil.copytree(
            ROOT / "custom_components" / DOMAIN,
            Path(folder) / "custom_components" / DOMAIN,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        asyncio.run(run(folder))
