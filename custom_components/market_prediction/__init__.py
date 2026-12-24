"""Market Prediction System setup and teardown."""

from homeassistant.const import Platform

from .coordinator import MarketPredictionCoordinator, history_store

PLATFORMS = (Platform.SENSOR,)


async def async_setup_entry(hass, entry):
    """Attach the coordinator to this entry and keep existing registry identities."""
    coordinator = MarketPredictionCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(coordinator.async_apply_options))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    """Core runs the coordinator shutdown hook after a successful unload."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    """Remove this entry's optional journal on explicit integration removal."""
    await history_store(hass, entry.entry_id).async_remove()
