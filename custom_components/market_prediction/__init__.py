"""Market Prediction System integration."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from .const import DOMAIN, PLATFORMS
from .coordinator import MarketPredictionCoordinator
async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator=MarketPredictionCoordinator(hass, entry)
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:
        raise ConfigEntryNotReady(f"Unable to fetch market data: {err}") from err
    hass.data.setdefault(DOMAIN,{})[entry.entry_id]=coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    return True
async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok=await hass.config_entries.async_unload_platforms(entry,PLATFORMS)
    if unload_ok: hass.data[DOMAIN].pop(entry.entry_id,None)
    return unload_ok
async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry)->None:
    await hass.config_entries.async_reload(entry.entry_id)
