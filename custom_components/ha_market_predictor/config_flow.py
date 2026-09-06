"""Config flow for Market Prediction System."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from .const import DOMAIN,CONF_UPDATE_INTERVAL,CONF_WEEKEND_ANALYSIS,CONF_CONFIDENCE_THRESHOLD,DEFAULT_UPDATE_INTERVAL,DEFAULT_WEEKEND_ANALYSIS,DEFAULT_CONFIDENCE_THRESHOLD
class MarketPredictionConfigFlow(config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1
    async def async_step_user(self,user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Market Prediction System",data={})
    @staticmethod
    @callback
    def async_get_options_flow(config_entry): return MarketPredictionOptionsFlow(config_entry)
class MarketPredictionOptionsFlow(config_entries.OptionsFlow):
    def __init__(self,config_entry): self._entry=config_entry
    async def async_step_init(self,user_input=None):
        if user_input is not None: return self.async_create_entry(title="",data=user_input)
        options=self._entry.options
        schema=vol.Schema({
            vol.Required(CONF_UPDATE_INTERVAL,default=options.get(CONF_UPDATE_INTERVAL,DEFAULT_UPDATE_INTERVAL)):vol.All(vol.Coerce(int),vol.Range(min=1,max=24)),
            vol.Required(CONF_WEEKEND_ANALYSIS,default=options.get(CONF_WEEKEND_ANALYSIS,DEFAULT_WEEKEND_ANALYSIS)):bool,
            vol.Required(CONF_CONFIDENCE_THRESHOLD,default=options.get(CONF_CONFIDENCE_THRESHOLD,DEFAULT_CONFIDENCE_THRESHOLD)):vol.All(vol.Coerce(int),vol.Range(min=10,max=95)),
        })
        return self.async_show_form(step_id="init",data_schema=schema)
