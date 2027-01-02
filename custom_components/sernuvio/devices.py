"""The devices of a panel and how they hang together.

Panel
├── Server (this one and those of the cluster)
│   ├── Website
│   │   └── its container
│   ├── containers without a website, like those of game servers
│   ├── Virtual machine
│   └── Game server (SteamCMD)
"""

from typing import Any

from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import CONTAINER, CRON, DOMAIN, GAME, LOCAL_SERVER, MAIL, PANEL, SERVER, VM, WEBSITE
from .coordinator import Item, SernuvioCoordinator

MANUFACTURER = "Sernuvio"


def identifier(coordinator: SernuvioCoordinator, kind: str, key: str) -> tuple[str, str]:
    """Return the identifier of a device."""
    return (DOMAIN, f"{coordinator.config_entry.entry_id}_{kind}_{key}")


@callback
def async_update_devices(hass: HomeAssistant, coordinator: SernuvioCoordinator) -> None:
    """Create new devices, update names and remove what is gone."""
    if not coordinator.last_update_success:
        return
    registry = dr.async_get(hass)
    entry = coordinator.config_entry
    url = entry.data[CONF_URL]
    data = coordinator.data
    ids: dict[tuple[str, str], str] = {}

    def add(kind: str, key: str, parent: tuple[str, str] | None, **info: Any) -> None:
        ids[kind, key] = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={identifier(coordinator, kind, key)},
            manufacturer=MANUFACTURER,
            via_device_id=ids.get(parent) if parent else None,
            **info,
        ).id

    me = coordinator.me
    add(
        PANEL,
        PANEL,
        None,
        name=entry.title,
        model="Panel",
        sw_version=me.get("version") or None,
        configuration_url=url,
        entry_type=dr.DeviceEntryType.SERVICE,
    )
    panel = (PANEL, PANEL)
    servers = data[SERVER] or {}
    for key, server in servers.items():
        add(
            SERVER,
            key,
            panel,
            name=server["name"],
            model="Server",
            sw_version=server.get("version"),
            configuration_url=f"{url}/servers",
        )

    local = (SERVER, LOCAL_SERVER) if LOCAL_SERVER in servers else panel
    by_name = {server["name"]: (SERVER, key) for key, server in servers.items()}
    for key, site in (data[WEBSITE] or {}).items():
        host = site["hosting_server"]
        add(
            WEBSITE,
            key,
            local if host is None else by_name.get(host, panel),
            name=site["name"] or site["domain"],
            model="Website",
            model_id=site["domain"],
            configuration_url=f"{url}/websites/{key}",
        )
    for key, container in (data[CONTAINER] or {}).items():
        add(
            CONTAINER,
            key,
            _container_parent(container, ids, local),
            name=_container_name(container),
            model="Container",
            model_id=container["image"],
            configuration_url=(
                f"{url}/websites/{container['website_id']}/docker"
                if container["website_id"]
                else f"{url}/settings/system/docker"
            ),
        )
    for key, vm in (data[VM] or {}).items():
        add(
            VM,
            key,
            local,
            name=vm["name"],
            model="Container (Incus)" if vm["type"] == "container" else "Virtual machine",
            model_id=vm["image"],
            hw_version=f"{vm['cpu']} CPU, {vm['memory_mb']} MB, {vm['disk_gb']} GB",
            configuration_url=f"{url}/vms/{key}",
        )
    for key, game in (data[GAME] or {}).items():
        add(
            GAME,
            key,
            local,
            name=game["name"],
            model="Game server",
            model_id=game["game_name"],
            configuration_url=f"{url}/steam/{key}",
        )

    for key, task in (data[CRON] or {}).items():
        add(
            CRON,
            key,
            (WEBSITE, str(task["website_id"])),
            name=task["name"] or f"Cron {task['id']}",
            model="Cron",
            configuration_url=f"{url}/websites/{task['website_id']}",
        )
    for key, domain in (data[MAIL] or {}).items():
        add(MAIL, key, panel, name=domain["domain"], model="Mail", configuration_url=f"{url}/mail")

    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if not is_known(coordinator, device):
            registry.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


def is_known(coordinator: SernuvioCoordinator, device: dr.DeviceEntry) -> bool:
    """Return whether the panel lists the device, or cannot tell right now."""
    prefix = f"{coordinator.config_entry.entry_id}_"
    for domain, value in device.identifiers:
        if domain == DOMAIN and value.startswith(prefix):
            kind, _, key = value.removeprefix(prefix).partition("_")
            return coordinator.item_known(kind, key)
    return False


def _container_parent(
    container: Item, ids: dict[tuple[str, str], str], local: tuple[str, str]
) -> tuple[str, str]:
    """Return the website of a container, else the server."""
    website = (WEBSITE, str(container["website_id"]))
    return website if website in ids else local


def _container_name(container: Item) -> str:
    """Name the website too: many websites may run the same app."""
    if container["domain"]:
        return f"{container['name']} ({container['domain']})"
    return str(container["name"])
