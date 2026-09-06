from datetime import datetime
from homeassistant.components.sensor import SensorDeviceClass,SensorEntity,SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN,MARKETS
async def async_setup_entry(hass,entry,async_add_entities):
 c=hass.data[DOMAIN][entry.entry_id];e=[]
 for k,m in MARKETS.items():e += [Prediction(c,k,m),Signal(c,k,m),Expected(c,k,m),Confidence(c,k,m)]
 e += [Processing(c),Progress(c),Status(c),Source(c),ProcessingTime(c),LastUpdated(c)];async_add_entities(e)
class Base(CoordinatorEntity,SensorEntity):
 _attr_has_entity_name=True
 def __init__(self,c):super().__init__(c);self._attr_device_info=c.device_info
class Market(Base):
 def __init__(self,c,k,m):super().__init__(c);self.k=k;self.m=m
 @property
 def d(self):return self.coordinator.data.get(self.k,{}) if self.coordinator.data else {}
 @property
 def available(self):return bool(self.d) and not self.d.get("error")
 @property
 def extra_state_attributes(self):return {k:self.d[k] for k in ("symbol","market_name","latest_close","prev_close","day_change_pct","price_timestamp","data_granularity","stale","model_version","prediction_horizon","error") if self.d.get(k) is not None}
class Prediction(Market):
 def __init__(self,c,k,m):super().__init__(c,k,m);self._attr_name=m["prediction_name"];self._attr_unique_id=m["prediction_unique_id"]
 @property
 def native_value(self):return self.d.get("prediction") if self.available else None
class Signal(Market):
 def __init__(self,c,k,m):super().__init__(c,k,m);self._attr_name=m["cfd_name"];self._attr_unique_id=m["cfd_unique_id"];self._attr_icon="mdi:chart-line"
 @property
 def native_value(self):return self.d.get("cfd_signal") if self.available else None
class Expected(Market):
 _attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT
 def __init__(self,c,k,m):super().__init__(c,k,m);self._attr_name=f"{m['prediction_name']} Expected Return";self._attr_unique_id=f"market_prediction_{k}_expected_return"
 @property
 def native_value(self):return self.d.get("expected_return_pct") if self.available else None
class Confidence(Market):
 _attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT
 def __init__(self,c,k,m):super().__init__(c,k,m);self._attr_name=f"{m['prediction_name']} Confidence";self._attr_unique_id=f"market_prediction_{k}_confidence"
 @property
 def native_value(self):return self.d.get("confidence") if self.available else None
class Processing(Base):
 _attr_name="Market Prediction Processing";_attr_unique_id="market_prediction_processing"
 @property
 def native_value(self):return "processing" if self.coordinator.processing else "idle"
class Progress(Base):
 _attr_name="Market Prediction Progress";_attr_unique_id="market_prediction_progress";_attr_native_unit_of_measurement="%";_attr_state_class=SensorStateClass.MEASUREMENT
 @property
 def native_value(self):return self.coordinator.data.get("progress") if self.coordinator.data else None
class Status(Base):
 _attr_name="Market Prediction Status";_attr_unique_id="market_prediction_status"
 @property
 def native_value(self):return self.coordinator.data.get("status") if self.coordinator.data else "Waiting for first update"
class Source(Base):
 _attr_name="Market Prediction Current Source";_attr_unique_id="market_prediction_current_source"
 @property
 def native_value(self):return self.coordinator.data.get("current_source") if self.coordinator.data else "Waiting"
class ProcessingTime(Base):
 _attr_name="Market Prediction Processing Time";_attr_unique_id="market_prediction_processing_time";_attr_native_unit_of_measurement="min";_attr_device_class=SensorDeviceClass.DURATION;_attr_state_class=SensorStateClass.MEASUREMENT
 @property
 def native_value(self):return self.coordinator.data.get("processing_time") if self.coordinator.data else None
class LastUpdated(Base):
 _attr_name="Market Prediction Last Updated";_attr_unique_id="market_prediction_last_updated";_attr_device_class=SensorDeviceClass.TIMESTAMP
 @property
 def native_value(self):
  x=self.coordinator.data.get("last_updated") if self.coordinator.data else None
  try:return datetime.fromisoformat(x.replace("Z","+00:00")) if x else None
  except ValueError:return None
