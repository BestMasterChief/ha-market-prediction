"""Keep the original registry IDs and add time-aware, read-only price guidance."""

from datetime import UTC, datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import MARKETS
from .outlook import review


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    entities = []
    for key, market in MARKETS.items():
        entities.extend(
            [
                MarketSensor(
                    coordinator,
                    key,
                    "prediction",
                    market.prediction_name,
                    market.prediction_id,
                ),
                MarketSensor(
                    coordinator,
                    key,
                    "cfd_signal",
                    f"{market.signal_name} CFD Signal",
                    f"market_cfd_signal_{key}",
                ),
                MarketSensor(
                    coordinator,
                    key,
                    "expected_return_pct",
                    f"{market.prediction_name} Expected Return",
                    f"market_prediction_{key}_expected_return",
                ),
                MarketSensor(
                    coordinator,
                    key,
                    "confidence",
                    f"{market.prediction_name} Confidence",
                    f"market_prediction_{key}_confidence",
                ),
            ]
        )
    for field, label in (
        ("processing", "Processing"),
        ("progress", "Progress"),
        ("status", "Status"),
        ("current_source", "Current Source"),
        ("processing_time", "Processing Time"),
        ("last_updated", "Last Updated"),
    ):
        entities.append(
            SystemSensor(
                coordinator,
                field,
                f"Market Prediction {label}",
                f"market_prediction_{field}",
            )
        )
    for key, market in MARKETS.items():
        for field, title in (
            ("price_guide", "Price Guide"),
            ("review_window", "Review Window"),
        ):
            entities.append(
                ReviewSensor(coordinator, key, field, f"{market.name} {title}")
            )
    entities.append(
        LondonClose(
            coordinator,
            "london_close",
            "London Close",
            "market_prediction_london_close",
        )
    )
    async_add_entities(entities)


class BaseSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, field, name, unique_id):
        super().__init__(coordinator)
        self.field = field
        self._attr_name = name
        self._attr_unique_id = unique_id
        self._attr_device_info = coordinator.device_info


class MarketSensor(BaseSensor):
    def __init__(self, coordinator, key, field, name, unique_id):
        super().__init__(coordinator, field, name, unique_id)
        self.key = key
        if field in ("expected_return_pct", "confidence"):
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        return self.coordinator.data[self.key].get(self.field)

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data[self.key]
        # Keep the full evaluation on just one entity per market.
        omitted = {"prediction", "cfd_signal", "expected_return_pct", "confidence"}
        if self.field != "prediction":
            omitted.update(
                (
                    "estimates",
                    "recorded_performance",
                    "comparison",
                    "morning_comparison",
                    "us_preopen_comparison",
                    "comparison_performance",
                    "baseline_estimate",
                )
            )
        return {k: v for k, v in data.items() if k not in omitted and v is not None}

    @property
    def icon(self):
        if self.field == "prediction":
            return {"UP": "mdi:trending-up", "DOWN": "mdi:trending-down"}.get(
                self.coordinator.data[self.key].get("direction"), "mdi:trending-neutral"
            )
        return {
            "cfd_signal": "mdi:chart-line",
            "confidence": "mdi:shield-check-outline",
            "expected_return_pct": "mdi:percent",
        }[self.field]


class SystemSensor(BaseSensor):
    def __init__(self, coordinator, field, name, unique_id):
        super().__init__(coordinator, field, name, unique_id)
        if field == "processing_time":
            self._attr_device_class = SensorDeviceClass.DURATION
            self._attr_native_unit_of_measurement = UnitOfTime.MINUTES
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif field == "progress":
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif field == "last_updated":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self):
        c = self.coordinator
        if self.field == "processing":
            return "processing" if c.processing else "idle"
        if c.processing:
            if self.field == "progress":
                return c.progress
            if self.field == "current_source":
                return c.source
            if self.field == "status":
                return "Processing"
        return c.data.get(self.field)

    @property
    def extra_state_attributes(self):
        if self.field == "status":
            return {"last_error": self.coordinator.data.get("last_error")}
        return {}


class ReviewSensor(BaseSensor):
    """Republish at expiry or the exchange boundary, even between feed polls."""

    def __init__(self, coordinator, key, field, name):
        super().__init__(coordinator, field, name, f"market_prediction_{key}_{field}")
        self.key = key
        self._cancel = None
        self._attr_icon = (
            "mdi:clock-outline" if field == "review_window" else "mdi:target"
        )

    @callback
    def _clear(self):
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._clear)
        self._read()

    @callback
    def _expire(self, when):
        self._cancel = None
        self._read()
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self):
        if not self.coordinator.processing:
            self._read()
            self.async_write_ha_state()

    @callback
    def _read(self):
        self._clear()
        batch = self.coordinator.data or {}
        now = datetime.now(UTC)
        label, window, attrs, until = review(
            self.key,
            batch.get(self.key, {}),
            batch.get("noise", {}).get(self.key),
            now,
            batch.get("next_check"),
        )
        if self.field == "review_window":
            self._attr_native_value = window
            self._attr_extra_state_attributes = {
                k: v
                for k, v in attrs.items()
                if k
                in (
                    "session",
                    "generated_at",
                    "quote_at",
                    "market_open",
                    "market_close",
                    "expires_at",
                    "next_check",
                    "next_open",
                )
            }
        else:
            self._attr_native_value = label
            self._attr_extra_state_attributes = {**attrs, "review_window": window}
        if until and until > now:
            self._cancel = async_track_point_in_utc_time(self.hass, self._expire, until)


class LondonClose(BaseSensor, RestoreEntity):
    """Use only today's scheduled LSE close for timing. Retain the previous preview."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if not self.coordinator.data.get("outlook"):
            state = await self.async_get_last_state()
            if state and state.attributes.get("provisional") is True:
                keys = ("for_close", "prepared_at", "provisional", "markets")
                data = {k: state.attributes.get(k) for k in keys}
                if isinstance(data["markets"], dict) and all(data.values()):
                    self.coordinator.data["outlook"] = data

    @property
    def native_value(self):
        return self.coordinator.data.get("london_close")

    @property
    def extra_state_attributes(self):
        return self.coordinator.data.get("outlook", {})
