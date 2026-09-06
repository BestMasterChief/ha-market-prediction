from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from .const import DOMAIN,PLATFORMS
from .coordinator import MarketPredictionCoordinator
async def async_setup_entry(hass:HomeAssistant,entry:ConfigEntry)->bool:
 c=MarketPredictionCoordinator(hass,entry)
 try: await c.async_config_entry_first_refresh()
 except Exception as err: raise ConfigEntryNotReady(str(err)) from err
 hass.data.setdefault(DOMAIN,{})[entry.entry_id]=c
 await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
 return True
async def async_unload_entry(hass:HomeAssistant,entry:ConfigEntry)->bool:
 ok=await hass.config_entries.async_unload_platforms(entry,PLATFORMS)
 if ok:hass.data[DOMAIN].pop(entry.entry_id,None)
 return ok
