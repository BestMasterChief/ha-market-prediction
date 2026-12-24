"""Single instance configuration and live settings."""

try:
    import probatio as schema
except ImportError:  # Earlier Home Assistant versions
    import voluptuous as schema

from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    BASELINE,
    COMPARE,
    CONF_EXTENDED,
    CONF_HISTORY,
    CONF_INTERVAL,
    CONF_MODE,
    CONF_PROXY,
    CONF_SCHEDULE,
    CONF_TARGET,
    CONF_THRESHOLD,
    CONF_WEEKEND,
    DEFAULTS,
    DOMAIN,
    ENHANCED,
    NAME,
    TARGETS,
)


class MarketPredictionConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title=NAME, data={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MarketOptions()


class MarketOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}

        def field(name):
            return schema.Required(name, default=values[name])

        return self.async_show_form(
            step_id="init",
            data_schema=schema.Schema(
                {
                    field(CONF_MODE): schema.In([BASELINE, COMPARE, ENHANCED]),
                    field(CONF_EXTENDED): bool,
                    field(CONF_TARGET): schema.In(list(TARGETS)),
                    field(CONF_INTERVAL): schema.All(
                        schema.Coerce(int), schema.Range(min=1, max=24)
                    ),
                    field(CONF_THRESHOLD): schema.All(
                        schema.Coerce(int), schema.Range(min=0, max=100)
                    ),
                    field(CONF_SCHEDULE): bool,
                    field(CONF_WEEKEND): bool,
                    field(CONF_PROXY): bool,
                    field(CONF_HISTORY): bool,
                }
            ),
        )
