"""Buttons: restart and back up."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONTAINER, CRON, DOMAIN, GAME, SERVER, VM, WEBSITE
from .coordinator import Item, SernuvioConfigEntry
from .entity import SernuvioDescription, SernuvioEntity, async_add_described, is_busy

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SernuvioButtonDescription(ButtonEntityDescription, SernuvioDescription):
    """Describes a button."""

    path_fn: Callable[[Item], str]
    body_fn: Callable[[Item], dict[str, Any] | None] = lambda item: None


DESCRIPTIONS = (
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="backup",
        translation_key="backup",
        exists_fn=lambda site: site["backups"],
        path_fn=lambda site: f"/websites/{site['id']}/backups",
    ),
    SernuvioButtonDescription(
        kind=CONTAINER,
        key="restart",
        device_class=ButtonDeviceClass.RESTART,
        exists_fn=lambda container: container["website_id"],
        path_fn=lambda container: f"/websites/{container['website_id']}/docker/restart",
    ),
    SernuvioButtonDescription(
        kind=VM,
        key="restart",
        device_class=ButtonDeviceClass.RESTART,
        exists_fn=lambda vm: vm["status"] == "running",
        path_fn=lambda vm: f"/vms/{vm['id']}/restart",
    ),
    SernuvioButtonDescription(
        kind=GAME,
        key="restart",
        device_class=ButtonDeviceClass.RESTART,
        exists_fn=lambda game: game["status"] == "running" and not is_busy(game),
        path_fn=lambda game: f"/steam/{game['id']}/restart",
    ),
    SernuvioButtonDescription(
        kind=GAME,
        key="update",
        translation_key="update",
        device_class=ButtonDeviceClass.UPDATE,
        exists_fn=lambda game: game["status"] != "unknown" and not is_busy(game),
        path_fn=lambda game: f"/steam/{game['id']}/update",
    ),
    SernuvioButtonDescription(
        kind=SERVER,
        key="check_updates",
        translation_key="check_updates",
        exists_fn=lambda server: (
            (updates := server.get("updates") or {}).get("ready") and updates.get("busy") is False
        ),
        path_fn=lambda server: "/server/updates/check",
    ),
    SernuvioButtonDescription(
        kind=SERVER,
        key="install_updates",
        translation_key="install_updates",
        device_class=ButtonDeviceClass.UPDATE,
        entity_registry_enabled_default=False,
        exists_fn=lambda server: (
            (updates := server.get("updates") or {}).get("ready")
            and updates.get("busy") is False
            and bool(updates.get("pending"))
        ),
        path_fn=lambda server: "/server/updates/upgrade",
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="renew_certificate",
        translation_key="renew_certificate",
        exists_fn=lambda site: (
            (cert := site.get("certificate") or {}).get("state") in ("valid", "expiring", "expired")
            and cert.get("busy") is False
            and not cert.get("own", False)
        ),
        path_fn=lambda site: f"/websites/{site['id']}/certificate/renew",
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="scan_malware",
        translation_key="scan_malware",
        exists_fn=lambda site: (site.get("malware") or {}).get("running") is False,
        path_fn=lambda site: f"/websites/{site['id']}/malware",
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="wordpress_scan",
        translation_key="wordpress_scan",
        exists_fn=lambda site: (
            (wp := site.get("wordpress") or {})
            and "job" in wp
            and wp["job"] not in ("queued", "running")
        ),
        path_fn=lambda site: f"/websites/{site['id']}/wordpress",
        body_fn=lambda site: {"action": "wp-scan"},
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="wordpress_update",
        translation_key="wordpress_update",
        device_class=ButtonDeviceClass.UPDATE,
        exists_fn=lambda site: (
            (wp := site.get("wordpress") or {})
            and "job" in wp
            and wp["job"] not in ("queued", "running")
            and bool(wp.get("updates"))
        ),
        path_fn=lambda site: f"/websites/{site['id']}/wordpress",
        body_fn=lambda site: {
            "action": "wp-update",
            "parts": ["core", "plugins", "themes"],
            "smart": True,
        },
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="purge_cache",
        translation_key="purge_cache",
        exists_fn=lambda site: (site.get("cache") or {}).get("available"),
        path_fn=lambda site: f"/websites/{site['id']}/cache/purge",
    ),
    SernuvioButtonDescription(
        kind=WEBSITE,
        key="git_pull",
        translation_key="git_pull",
        exists_fn=lambda site: (
            (git := site.get("git") or {}).get("connected") and git.get("busy") is False
        ),
        path_fn=lambda site: f"/websites/{site['id']}/git/pull",
    ),
    SernuvioButtonDescription(
        kind=CONTAINER,
        key="container_update",
        translation_key="container_update",
        device_class=ButtonDeviceClass.UPDATE,
        exists_fn=lambda container: (
            container.get("admin")
            and container["id"].startswith("container-")
            and container["id"][10:].isdigit()
            and container.get("state") in ("running", "exited")
        ),
        path_fn=lambda container: f"/containers/{container['id'][10:]}/update",
    ),
    SernuvioButtonDescription(
        kind=CRON,
        key="cron_run",
        translation_key="cron_run",
        exists_fn=lambda task: task.get("last_status") != "running" and not task.get("problem"),
        path_fn=lambda task: f"/websites/{task['website_id']}/cron/{task['id']}/run",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SernuvioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buttons, unless the API key may only read."""
    if entry.runtime_data.writable:
        async_add_described(entry.runtime_data, async_add_entities, DESCRIPTIONS, SernuvioButton)


class SernuvioButton(SernuvioEntity, ButtonEntity):
    """A button."""

    entity_description: SernuvioButtonDescription

    async def async_press(self) -> None:
        """Do it."""
        item = self.item
        if not self.available or not self.coordinator.writable or item is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="action_unavailable"
            )
        kind = self.entity_description.kind
        website = self.key if kind == WEBSITE else str(item["website_id"]) if kind == CRON else None
        await self.coordinator.async_action(
            self.entity_description.path_fn(item), self.entity_description.body_fn(item), website
        )
