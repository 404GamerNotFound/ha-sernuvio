"""Buttons: restart and back up."""

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONTAINER, GAME, VM, WEBSITE
from .coordinator import Item, SernuvioConfigEntry
from .entity import SernuvioDescription, SernuvioEntity, async_add_described, is_busy

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SernuvioButtonDescription(ButtonEntityDescription, SernuvioDescription):
    """Describes a button."""

    path_fn: Callable[[Item], str]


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
        website = self.key if self.entity_description.kind == WEBSITE else None
        await self.coordinator.async_action(
            self.entity_description.path_fn(self.item), None, website
        )
