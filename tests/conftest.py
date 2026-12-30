"""Unit-test boundary. tests/core_smoke.py separately runs the actual HA package."""

import asyncio
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Coordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, logger, *, config_entry, **kwargs):
        self.hass = hass
        self.config_entry = config_entry
        self.data = None
        self.async_update_listeners = Mock()
        self.config_entry.async_on_unload(self.async_shutdown)

    async def async_request_refresh(self):
        self.data = await self._async_update_data()

    async def async_shutdown(self):
        pass


class Entity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


def module(name, **attrs):
    mod = sys.modules[name] = ModuleType(name)
    vars(mod).update(attrs)
    if "." in name:
        parent, child = name.rsplit(".", 1)
        setattr(sys.modules[parent], child, mod)


class Flow:
    def __init_subclass__(cls, **kwargs):
        pass

    def async_show_form(self, **values):
        return values


module("homeassistant")
module("homeassistant.config_entries", ConfigFlow=Flow, OptionsFlow=Flow)
module("homeassistant.core", callback=lambda x: x)
module(
    "homeassistant.const",
    Platform=SimpleNamespace(SENSOR="sensor"),
    UnitOfTime=SimpleNamespace(MINUTES="min"),
)
module("homeassistant.helpers")
module("homeassistant.helpers.restore_state", RestoreEntity=type("Restore", (), {}))
module("homeassistant.helpers.device_registry", DeviceInfo=dict)
module("homeassistant.helpers.event", async_track_point_in_utc_time=Mock())
module("homeassistant.helpers.storage", Store=lambda *a, **k: AsyncMock())
module(
    "homeassistant.helpers.update_coordinator",
    CoordinatorEntity=Entity,
    DataUpdateCoordinator=Coordinator,
)
module("homeassistant.components")
module(
    "homeassistant.components.sensor",
    SensorEntity=object,
    SensorDeviceClass=SimpleNamespace(TIMESTAMP="timestamp", DURATION="duration"),
    SensorStateClass=SimpleNamespace(MEASUREMENT="measurement"),
)


@pytest.fixture
def entry():
    return SimpleNamespace(
        entry_id="test",
        data={},
        options={"scheduled_updates": False},
        pref_disable_polling=False,
        async_on_unload=Mock(),
        add_update_listener=Mock(),
    )


@pytest.fixture
def hass():
    return SimpleNamespace(
        async_add_executor_job=asyncio.to_thread, config_entries=AsyncMock()
    )


@pytest.fixture(autouse=True)
def offline_optional_inputs(monkeypatch):
    """Optional inputs are synthetic in all unit tests."""
    from custom_components.market_prediction import feeds

    monkeypatch.setattr(feeds, "fetch", lambda *args: None)
