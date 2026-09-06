"""Sensors for Market Prediction System."""
from datetime import datetime
from homeassistant.components.sensor import SensorDeviceClass,SensorEntity,SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN,MARKETS
async def async_setup_entry(hass,entry,async_add_entities):
    c=hass.data[DOMAIN][entry.entry_id]; entities=[]
    for key,meta in MARKETS.items(): entities += [PredictionSensor(c,key,meta),SignalSensor(c,key,meta),ExpectedSensor(c,key,meta),ConfidenceSensor(c,key,meta)]
    entities += [ProcessingSensor(c),ProgressSensor(c),StatusSensor(c),SourceSensor(c),ProcessingTimeSensor(c),LastUpdatedSensor(c)]
    async_add_entities(entities)
class Base(CoordinatorEntity,SensorEntity):
    _attr_has_entity_name=True
    def __init__(self,c): super().__init__(c);self._attr_device_info=c.device_info
class Market(Base):
    def __init__(self,c,key,meta):super().__init__(c);self.key=key;self.meta=meta
    @property
    def data(self):return self.coordinator.data.get(self.key,{}) if self.coordinator.data else {}
    @property
    def available(self):return bool(self.data) and not self.data.get("error")
    @property
    def extra_state_attributes(self):
        d=self.data;keys=("symbol","market_name","currency","latest_close","prev_close","day_change_pct","high","low","volume","data_granularity","price_timestamp","data_age_hours","stale","prediction_horizon","model_version","score","rsi_14","ma5","ma10","ma_bias_pct","momentum_5d_pct","volatility_pct","volume_ratio","error")
        return {k:d[k] for k in keys if d.get(k) is not None}
class PredictionSensor(Market):
    def __init__(self,c,key,meta):super().__init__(c,key,meta);self._attr_name=meta["prediction_name"];self._attr_unique_id=meta["prediction_unique_id"]
    @property
    def native_value(self):return self.data.get("prediction") if self.available else None
    @property
    def icon(self):return {"UP":"mdi:trending-up","DOWN":"mdi:trending-down"}.get(self.data.get("direction"),"mdi:trending-neutral")
class SignalSensor(Market):
    _attr_icon="mdi:chart-line"
    def __init__(self,c,key,meta):super().__init__(c,key,meta);self._attr_name=meta["cfd_name"];self._attr_unique_id=meta["cfd_unique_id"]
    @property
    def native_value(self):return self.data.get("cfd_signal") if self.available else None
class ExpectedSensor(Market):
    _attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT;_attr_icon="mdi:percent"
    def __init__(self,c,key,meta):super().__init__(c,key,meta);self._attr_name=f"{meta['prediction_name']} Expected Return";self._attr_unique_id=f"market_prediction_{key}_expected_return"
    @property
    def native_value(self):
        x=self.data.get("expected_return_pct");return float(x) if self.available and x is not None else None
class ConfidenceSensor(Market):
    _attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT;_attr_icon="mdi:shield-check-outline"
    def __init__(self,c,key,meta):super().__init__(c,key,meta);self._attr_name=f"{meta['prediction_name']} Confidence";self._attr_unique_id=f"market_prediction_{key}_confidence"
    @property
    def native_value(self):
        x=self.data.get("confidence");return int(x) if self.available and x is not None else None
class ProcessingSensor(Base):
    _attr_name="Market Prediction Processing";_attr_unique_id="market_prediction_processing";_attr_icon="mdi:sync"
    @property
    def native_value(self):return "processing" if self.coordinator.processing else "idle"
class ProgressSensor(Base):
    _attr_name="Market Prediction Progress";_attr_unique_id="market_prediction_progress";_attr_icon="mdi:progress-clock";_attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT
    @property
    def native_value(self):return self.coordinator.data.get("progress") if self.coordinator.data else None
class StatusSensor(Base):
    _attr_name="Market Prediction Status";_attr_unique_id="market_prediction_status";_attr_icon="mdi:information-outline"
    @property
    def native_value(self):return "Processing" if self.coordinator.processing else (self.coordinator.data.get("status") if self.coordinator.data else "Waiting for first update")
class SourceSensor(Base):
    _attr_name="Market Prediction Current Source";_attr_unique_id="market_prediction_current_source";_attr_icon="mdi:database-search-outline"
    @property
    def native_value(self):return self.coordinator.data.get("current_source","Waiting") if self.coordinator.data else "Waiting"
class ProcessingTimeSensor(Base):
    _attr_name="Market Prediction Processing Time";_attr_unique_id="market_prediction_processing_time";_attr_icon="mdi:timer-outline";_attr_native_unit_of_measurement="min";_attr_device_class=SensorDeviceClass.DURATION;_attr_state_class=SensorStateClass.MEASUREMENT
    @property
    def native_value(self):
        x=self.coordinator.data.get("processing_time") if self.coordinator.data else None;return round(float(x),2) if x is not None else None
class LastUpdatedSensor(Base):
    _attr_name="Market Prediction Last Updated";_attr_unique_id="market_prediction_last_updated";_attr_icon="mdi:clock-check-outline";_attr_device_class=SensorDeviceClass.TIMESTAMP
    @property
    def native_value(self):
        x=self.coordinator.data.get("last_updated") if self.coordinator.data else None
        if not x:return None
        try:return datetime.fromisoformat(x.replace("Z","+00:00"))
        except ValueError:return None
