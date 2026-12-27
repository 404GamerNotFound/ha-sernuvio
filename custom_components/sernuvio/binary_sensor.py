"""Binary sensors: what runs and what needs attention."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONTAINER, GAME, SERVER, VM, WEBSITE
from .coordinator import Item, SernuvioConfigEntry
from .entity import SernuvioDescription, SernuvioEntity, async_add_described, game_address

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SernuvioBinarySensorDescription(BinarySensorEntityDescription, SernuvioDescription):
    """Describes a binary sensor."""

    is_on_fn: Callable[[Item], bool]
    attributes_fn: Callable[[Item], dict[str, Any]] | None = None


def _stopped_services(server: Item) -> list[str]:
    return [service["name"] for service in server["services"] if not service["running"]]


DESCRIPTIONS = (
    SernuvioBinarySensorDescription(
        kind=SERVER,
        key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        # "stale" is a server that stopped answering
        is_on_fn=lambda server: server["state"] == "current",
        attributes_fn=lambda server: {"problems": server["problems"]},
    ),
    SernuvioBinarySensorDescription(
        kind=SERVER,
        key="services",
        translation_key="services",
        device_class=BinarySensorDeviceClass.PROBLEM,
        exists_fn=lambda server: server["services"],
        is_on_fn=lambda server: bool(_stopped_services(server)),
        attributes_fn=lambda server: {"stopped": _stopped_services(server)},
    ),
    SernuvioBinarySensorDescription(
        kind=SERVER,
        key="reboot_required",
        translation_key="reboot_required",
        entity_category=EntityCategory.DIAGNOSTIC,
        exists_fn=lambda server: server["updates"],
        is_on_fn=lambda server: server["updates"]["reboot_required"],
    ),
    SernuvioBinarySensorDescription(
        kind=WEBSITE,
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        exists_fn=lambda site: (
            (uptime := (site["stats"] or {}).get("uptime"))
            and uptime.get("enabled")
            and uptime["state"] in ("up", "down")
        ),
        is_on_fn=lambda site: site["stats"]["uptime"]["state"] == "up",
        attributes_fn=lambda site: {
            "status_code": site["stats"]["uptime"]["last_status"] or None,
            "error": site["stats"]["uptime"]["last_error"] or None,
        },
    ),
    SernuvioBinarySensorDescription(
        kind=WEBSITE,
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        exists_fn=lambda site: site["alerts"] is not None,
        is_on_fn=lambda site: bool(site["alerts"]),
        attributes_fn=lambda site: {"messages": [alert["title"] for alert in site["alerts"]]},
    ),
    SernuvioBinarySensorDescription(
        kind=WEBSITE,
        key="backup_running",
        translation_key="backup_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        exists_fn=lambda site: site["backups"],
        is_on_fn=lambda site: site["backups"]["busy"],
    ),
    SernuvioBinarySensorDescription(
        kind=CONTAINER,
        key="running",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda container: container["state"] == "running",
    ),
    SernuvioBinarySensorDescription(
        kind=VM,
        key="running",
        device_class=BinarySensorDeviceClass.RUNNING,
        exists_fn=lambda vm: vm["status"] != "unknown",
        is_on_fn=lambda vm: vm["status"] == "running",
    ),
    SernuvioBinarySensorDescription(
        kind=GAME,
        key="running",
        device_class=BinarySensorDeviceClass.RUNNING,
        exists_fn=lambda game: game["status"] != "unknown",
        is_on_fn=lambda game: game["status"] == "running",
        attributes_fn=lambda game: {"address": game_address(game)},
    ),
    SernuvioBinarySensorDescription(
        kind=GAME,
        key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        exists_fn=lambda game: game["status"] != "unknown",
        # "failed" is a game that crashed several times in a row
        is_on_fn=lambda game: (
            game["status"] == "failed" or (game["job"] or {}).get("state") == "failed"
        ),
        attributes_fn=lambda game: {"error": (game["job"] or {}).get("error") or None},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SernuvioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    async_add_described(entry.runtime_data, async_add_entities, DESCRIPTIONS, SernuvioBinarySensor)


class SernuvioBinarySensor(SernuvioEntity, BinarySensorEntity):
    """A binary sensor."""

    entity_description: SernuvioBinarySensorDescription

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.is_on_fn(self.item) if self.available else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details."""
        if not self.available or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.item)
