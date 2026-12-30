"""Service-level tests with isolated HA boundaries and deterministic market clocks."""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from fixtures import bars

from custom_components import market_prediction as integration
from custom_components.market_prediction import config_flow, coordinator, sensor
from custom_components.market_prediction.const import (
    CONF_HISTORY,
    CONF_INTERVAL,
    CONF_PROXY,
    CONF_SCHEDULE,
    CONF_TARGET,
    CONF_THRESHOLD,
    CONF_WEEKEND,
    DEFAULTS,
    DOMAIN,
    MARKETS,
    OPEN,
    VERSION,
)
from custom_components.market_prediction.provider import Prices, Quote
from custom_components.market_prediction.sessions import UTC

MORNING = datetime(2026, 12, 24, 7, 45, tzinfo=UTC)


class Clock(datetime):
    now_at = MORNING

    @classmethod
    def now(cls, tz=None):
        return cls.now_at


def fake_prices(symbol, session, now):
    if symbol in ("^AXJO", "^N225"):
        return Prices(
            bars(now.date()), Quote(101, now - timedelta(minutes=10), "quote")
        )
    if session:
        return Prices(
            bars(session.day), Quote(117, now - timedelta(minutes=5), "quote")
        )
    return Prices(bars(), None)


@pytest.fixture
def service(entry, hass, monkeypatch):
    monkeypatch.setattr(coordinator, "download", fake_prices)
    monkeypatch.setattr(coordinator, "datetime", Clock)
    monkeypatch.setattr(Clock, "now_at", MORNING)
    c = coordinator.MarketPredictionCoordinator(hass, entry)
    entry.runtime_data = c
    c._store.async_load.return_value = None
    return c


def entities(hass, entry):
    result = []
    asyncio.run(sensor.async_setup_entry(hass, entry, result.extend))
    return result


def test_package():
    root = Path(integration.__file__).parent
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["domain"] == root.name == DOMAIN == "market_prediction"
    assert manifest["version"] == VERSION
    pins = (root.parents[1] / "requirements-test.txt").read_text().splitlines()
    assert "yfinance==1.7.0" in manifest["requirements"]
    for requirement in manifest["requirements"]:
        assert requirement in pins
    strings = json.loads((root / "strings.json").read_text())
    assert strings == json.loads((root / "translations/en.json").read_text())
    assert set(strings["options"]["step"]["init"]["data"]) == set(DEFAULTS)


def test_entry_setup_and_unload(hass, entry, monkeypatch):
    call = AsyncMock()
    monkeypatch.setattr(
        coordinator.MarketPredictionCoordinator,
        "async_config_entry_first_refresh",
        call,
        raising=False,
    )
    assert asyncio.run(integration.async_setup_entry(hass, entry))
    call.assert_awaited_once()
    entry.add_update_listener.assert_called_once_with(
        entry.runtime_data.async_apply_options
    )
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(
        entry, ("sensor",)
    )
    asyncio.run(integration.async_unload_entry(hass, entry))
    hass.config_entries.async_unload_platforms.assert_awaited_once_with(
        entry, ("sensor",)
    )


def test_all_registry_ids_names_and_units(service, hass, entry):
    items = entities(hass, entry)
    expected = {}
    for key, label, short, suffix in [
        ("sp500", "S&P 500", "S&P 500", "s_p_500_prediction"),
        ("ftse100", "FTSE 100", "FTSE 100", "ftse_100_prediction"),
        ("gold", "Gold Futures", "Gold", "gold"),
        ("silver", "Silver Futures", "Silver", "silver"),
        ("oil", "Crude Oil", "Oil", "oil"),
    ]:
        expected["market_prediction_" + suffix] = label + " Prediction"
        expected["market_cfd_signal_" + key] = short + " CFD Signal"
        expected[f"market_prediction_{key}_expected_return"] = (
            label + " Prediction Expected Return"
        )
        expected[f"market_prediction_{key}_confidence"] = (
            label + " Prediction Confidence"
        )
    for name in (
        "Processing",
        "Status",
        "Progress",
        "Processing Time",
        "Current Source",
        "Last Updated",
    ):
        expected["market_prediction_" + name.lower().replace(" ", "_")] = (
            "Market Prediction " + name
        )
    assert len(expected) == 26
    for key, market in MARKETS.items():
        for field, title in (
            ("review_window", "Review Window"),
            ("price_guide", "Price Guide"),
        ):
            expected[f"market_prediction_{key}_{field}"] = f"{market.name} {title}"
    expected["market_prediction_london_close"] = "London Close"
    assert len(items) == len(expected) == 37
    assert {item._attr_unique_id: item._attr_name for item in items} == expected
    assert all(
        item._attr_device_info["identifiers"] == {("market_prediction", "test")}
        for item in items
    )
    assert items[2]._attr_native_unit_of_measurement == "%"
    by_uid = {item._attr_unique_id: item for item in items}
    duration = by_uid["market_prediction_processing_time"]
    assert duration._attr_native_unit_of_measurement == "min"


def test_progress_and_consistent_publication(service, hass, entry):
    items = entities(hass, entry)
    service.data = {"ftse100": {"prediction": "old"}}
    progress = []

    def observe():
        progress.append(
            (items[20].native_value, items[21].native_value, items[4].native_value)
        )

    service.async_update_listeners.side_effect = observe
    asyncio.run(service.async_request_refresh())
    assert progress == [("processing", n, "old") for n in range(0, 101, 20)]
    assert items[20].native_value == "idle"
    assert items[22].native_value == "Complete"
    assert items[25].native_value.tzinfo
    assert items[4].extra_state_attributes["context_symbols"] == ["^N225", "^AXJO"]
    assert items[4].native_value in ("UP", "DOWN", "FLAT")
    assert (
        items[4].extra_state_attributes["morning_prediction"] == items[4].native_value
    )
    service._store.async_load.assert_not_awaited()
    service._store.async_save.assert_not_awaited()


def test_closed_weekend_no_io_and_numeric_safety(service, entry, hass, monkeypatch):
    entry.options[CONF_WEEKEND] = False
    Clock.now_at = datetime(2026, 12, 26, 12, tzinfo=UTC)
    fetch = Mock()
    monkeypatch.setattr(coordinator, "download", fetch)
    asyncio.run(service.async_request_refresh())
    fetch.assert_not_called()
    items = entities(hass, entry)
    assert [s.native_value for s in items[:4]] == ["Weekend", "Weekend", None, None]
    assert service.data["status"] == "Weekend"


def test_settings_without_reload(service, entry, hass):
    flow = config_flow.MarketOptions()
    flow.config_entry = entry
    schema = asyncio.run(flow.async_step_init())["data_schema"]
    values = schema(
        {CONF_INTERVAL: 2, CONF_TARGET: OPEN, CONF_THRESHOLD: 100, CONF_SCHEDULE: False}
    )
    entry.options = values
    asyncio.run(service.async_apply_options(hass, entry))
    assert service.update_interval == timedelta(hours=2)
    assert service.data["ftse100"]["prediction_horizon"] == OPEN
    hass.config_entries.async_reload.assert_not_called()


def test_scheduled_refresh_and_cleanup(service, entry, monkeypatch):
    unsubscribe = Mock()
    schedule = Mock(return_value=unsubscribe)
    monkeypatch.setattr(coordinator, "async_track_point_in_utc_time", schedule)
    entry.options[CONF_SCHEDULE] = True
    Clock.now_at = MORNING - timedelta(minutes=1)
    asyncio.run(service.async_request_refresh())
    assert (
        schedule.call_args.args[2].hour == 7 and schedule.call_args.args[2].minute == 45
    )
    asyncio.run(service.async_shutdown())
    unsubscribe.assert_called_once()


def test_failure_isolation_no_raw_exceptions_and_recovery(service, entry, monkeypatch):
    entry.options[CONF_PROXY] = False
    asyncio.run(service.async_request_refresh())
    primary = service.data["ftse100"]["prediction"]
    original = service._download

    async def failed(symbol, session, now):
        if symbol == "^FTSE":
            raise ValueError("private details")
        return fake_prices(symbol, session, now)

    monkeypatch.setattr(service, "_download", failed)
    asyncio.run(service.async_request_refresh())
    assert service.data["ftse100"]["last_prediction"] == primary
    assert service.data["ftse100"]["prediction"] == "Data error"
    assert service.data["gold"]["data_status"] == "Current"
    assert "private details" not in str(service.data)
    assert service.data["status"] == "Complete with warnings"
    monkeypatch.setattr(service, "_download", original)
    asyncio.run(service.async_request_refresh())
    assert service.data["status"] == "Complete"


def test_direct_failure_uses_labelled_fallback(service, monkeypatch):
    async def partial(symbol, session, now):
        if symbol in ("^FTSE", "^N225"):
            raise ValueError
        return fake_prices(symbol, session, now)

    monkeypatch.setattr(service, "_download", partial)
    asyncio.run(service.async_request_refresh())
    assert "EWU proxy" in service.data["ftse100"]["prediction"]
    assert not service._journal.records["ftse100"]
    assert service.data["sp500"]["context_symbols"] == ["^AXJO"]


def test_cancellation_resets_processing(service, monkeypatch):
    async def cancel():
        running = asyncio.Event()

        async def wait(*args):
            running.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(service, "_download", wait)
        task = asyncio.create_task(service.async_request_refresh())
        await running.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not service.processing
        assert len(asyncio.all_tasks()) == 1

    asyncio.run(cancel())


def test_persistence_opt_in_and_restore(service, entry, hass):
    entry.options[CONF_HISTORY] = True
    asyncio.run(service.async_request_refresh())
    service._store.async_save.assert_awaited_once()
    saved = json.loads(json.dumps(service._store.async_save.call_args.args[0]))
    assert set(saved) == set(MARKETS)
    assert "bars" not in str(saved)
    restart = coordinator.MarketPredictionCoordinator(hass, entry)
    restart._store.async_load.return_value = saved
    Clock.now_at = MORNING + timedelta(hours=2)
    asyncio.run(restart.async_request_refresh())
    assert (
        restart.data["ftse100"]["morning_prediction"]
        == service.data["ftse100"]["direction"]
    )
    assert restart.data["ftse100"]["analysis_type"] == "Intraday"
    assert restart.data["ftse100"]["morning_generated_at"] == MORNING.isoformat()
