"""Exercise a real, isolated Home Assistant Core with no live API or price requests.

Run as a standalone script on Linux with the dependencies from the CI workflow.
It uses an empty temporary config directory, never the user's installation.
"""

import asyncio
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from homeassistant import bootstrap, config_entries, core, loader
from homeassistant.helpers import entity_registry

DOMAIN = "market_prediction"
ROOT = Path(__file__).resolve().parents[1]


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 24, 7, 45, tzinfo=UTC)


async def run(directory):
    hass = core.HomeAssistant(directory)
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    try:
        await loader.async_get_custom_components(hass)
        assert await bootstrap.async_load_base_functionality(hass)

        from custom_components.market_prediction import coordinator, feeds
        from custom_components.market_prediction.model import Bar
        from custom_components.market_prediction.provider import Prices, Quote

        def fake(symbol, session, now):
            end = (
                now.date()
                if session or symbol in ("^N225", "^AXJO")
                else now.date() - timedelta(days=1)
            )
            daily = tuple(
                Bar(end - timedelta(days=j), 100, 100 + (-1) ** j, 103, 97, 100)
                for j in range(200, -1, -1)
            )
            return Prices(daily, Quote(101, now - timedelta(minutes=5), "quote"))

        def optional(req, now):
            if req.symbol == "ESH27.CME":
                return feeds.Tape(
                    req.symbol,
                    {
                        now.replace(day=23, hour=21, minute=0): feeds.Candle(100, 100),
                        now.replace(minute=30): feeds.Candle(101, 101),
                    },
                )
            if req.symbol == "^VIX":
                return feeds.Tape(
                    "^VIX", daily={now.date() - timedelta(days=1): feeds.Candle(20, 20)}
                )
            return None

        with (
            patch.object(feeds, "fetch", optional),
            patch.object(coordinator, "download", fake),
            patch.object(coordinator, "datetime", Clock),
            # The synthetic clock must never schedule a past deadline on the real loop.
            patch.object(
                coordinator.outlook, "next_check", side_effect=lambda moment, *_: moment
            ),
            # The forecast clock is fixed. HA timers must use a real future instant.
            patch.object(
                coordinator,
                "next_update",
                return_value=datetime.now(UTC) + timedelta(hours=1),
            ),
        ):
            flows = hass.config_entries.flow
            first = await flows.async_init(DOMAIN, context={"source": "user"})
            assert first["type"] == "form", first["type"]
            created = await flows.async_configure(first["flow_id"], {})
            assert created["type"] == "create_entry", created["type"]
            entry = created["result"]
            await hass.async_block_till_done()
            assert entry.state is config_entries.ConfigEntryState.LOADED, entry.state
            reg = entity_registry.async_get(hass)
            items = entity_registry.async_entries_for_config_entry(reg, entry.entry_id)
            assert len(items) == 37, len(items)
            ids = {item.unique_id: item.entity_id for item in items}
            ftse = ids["market_prediction_ftse_100_prediction"]
            state = hass.states.get(ftse)
            assert state.state in {"UP", "DOWN", "FLAT"}, state.state
            assert state.attributes["market_status"] == "Pre-market"
            sp = ids["market_prediction_s_p_500_prediction"]
            opening = "open_vs_previous_close"
            call = hass.states.get(sp).attributes["comparison"][opening]
            assert call["source"] == "ESH27.CME" and call["direction"] == "UP"
            assert call["selected"] and call["filter"] == "^VIX"
            assert hass.states.get(sp).attributes["forecast_mode"] == "compare"
            assert state.attributes["morning_prediction"] == state.state
            assert hass.states.get(ids["market_prediction_progress"]).state == "100"
            assert hass.states.get(ids["market_prediction_status"]).state == "Complete"

            coordinator_before = entry.runtime_data
            flow = hass.config_entries.options
            form = await flow.async_init(entry.entry_id)
            result = await flow.async_configure(
                form["flow_id"],
                {
                    "forecast_mode": "enhanced",
                    "extended_sources": False,
                    "update_interval": 2,
                    "headline_target": "close_vs_open",
                    "enable_weekend_analysis": False,
                    "scheduled_updates": False,
                    "allow_proxy_fallback": True,
                    "confidence_threshold": 60,
                    "save_forecast_history": True,
                },
            )
            assert result["type"] == "create_entry", result["type"]
            await hass.async_block_till_done()
            assert entry.runtime_data is coordinator_before
            assert entry.runtime_data.update_interval == timedelta(hours=2)
            assert (
                hass.states.get(ftse).attributes["prediction_horizon"]
                == "close_vs_open"
            )
            assert entry.runtime_data._timer is None
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert coordinator_before._closed
            assert hass.states.get(sp).attributes["forecast_mode"] == "enhanced"
            assert (
                hass.states.get(sp).attributes["morning_comparison"][opening][
                    "direction"
                ]
                == "UP"
            )
            assert hass.states.get(ftse).attributes["morning_prediction"] in (
                "UP",
                "DOWN",
                "FLAT",
            )
            assert ids == {
                item.unique_id: item.entity_id
                for item in entity_registry.async_entries_for_config_entry(
                    reg, entry.entry_id
                )
            }
            assert await hass.config_entries.async_unload(entry.entry_id)
            print(
                "Core passed: config flow, 37 entities, live options, history, reload and unload"
            )
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        shutil.copytree(
            ROOT / "custom_components" / DOMAIN,
            Path(tmp) / "custom_components" / DOMAIN,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        sys.path.insert(0, tmp)
        asyncio.run(run(tmp))
