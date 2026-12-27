"""The Sernuvio integration: websites, containers, virtual machines and game servers."""

from homeassistant.const import CONF_TOKEN, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SernuvioClient
from .const import CONF_FINGERPRINT
from .coordinator import SernuvioConfigEntry, SernuvioCoordinator
from .devices import async_update_devices, is_known

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: SernuvioConfigEntry) -> bool:
    """Set up a panel."""
    client = SernuvioClient(
        async_get_clientsession(hass),
        entry.data[CONF_URL],
        entry.data[CONF_TOKEN],
        entry.data.get(CONF_FINGERPRINT),
        hass.config.language,
    )
    coordinator = SernuvioCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Before the entities: new ones need their device
    async_update_devices(hass, coordinator)
    entry.async_on_unload(
        coordinator.async_add_listener(lambda: async_update_devices(hass, coordinator))
    )
    entry.async_on_unload(coordinator.async_cancel_later)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SernuvioConfigEntry) -> bool:
    """Unload a panel."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: SernuvioConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting devices that the panel no longer lists."""
    return not is_known(entry.runtime_data, device)
