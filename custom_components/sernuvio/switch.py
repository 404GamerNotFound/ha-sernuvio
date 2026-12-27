"""Switches: containers, virtual machines and maintenance mode."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONTAINER, GAME, VM, WEBSITE
from .coordinator import Item, SernuvioConfigEntry
from .entity import SernuvioDescription, SernuvioEntity, async_add_described, is_busy

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SernuvioSwitchDescription(SwitchEntityDescription, SernuvioDescription):
    """Describes a switch."""

    is_on_fn: Callable[[Item], bool]
    request_fn: Callable[[Item, bool], tuple[str, dict[str, Any] | None]]


DESCRIPTIONS = (
    SernuvioSwitchDescription(
        kind=WEBSITE,
        key="maintenance",
        translation_key="maintenance",
        exists_fn=lambda site: site["maintenance"],
        is_on_fn=lambda site: site["maintenance"]["enabled"],
        # Without a list, the panel keeps the addresses that may still pass
        request_fn=lambda site, on: (
            f"/websites/{site['id']}/maintenance",
            {"enabled": on},
        ),
    ),
    SernuvioSwitchDescription(
        kind=WEBSITE,
        key="uptime_monitoring",
        translation_key="uptime_monitoring",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
        exists_fn=lambda site: (site["stats"] or {}).get("uptime", {}).get("available"),
        is_on_fn=lambda site: site["stats"]["uptime"]["enabled"],
        request_fn=lambda site, on: (f"/websites/{site['id']}/uptime", {"enabled": on}),
    ),
    SernuvioSwitchDescription(
        kind=CONTAINER,
        key="power",
        translation_key="power",
        # Containers of others, like those of game servers, are only shown
        exists_fn=lambda container: container["website_id"],
        is_on_fn=lambda container: container["state"] in ("running", "loading", "restarting"),
        request_fn=lambda container, on: (
            f"/websites/{container['website_id']}/docker/{'start' if on else 'stop'}",
            None,
        ),
    ),
    SernuvioSwitchDescription(
        kind=VM,
        key="power",
        translation_key="power",
        exists_fn=lambda vm: vm["status"] in ("running", "stopped", "frozen"),
        is_on_fn=lambda vm: vm["status"] == "running",
        request_fn=lambda vm, on: (f"/vms/{vm['id']}/{'start' if on else 'stop'}", None),
    ),
    SernuvioSwitchDescription(
        kind=GAME,
        key="power",
        translation_key="power",
        # While the game is being updated, the panel takes no other orders
        exists_fn=lambda game: game["installed"] and not is_busy(game),
        is_on_fn=lambda game: game["status"] in ("running", "starting"),
        request_fn=lambda game, on: (f"/steam/{game['id']}/{'start' if on else 'stop'}", None),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SernuvioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches, unless the API key may only read."""
    if entry.runtime_data.writable:
        async_add_described(entry.runtime_data, async_add_entities, DESCRIPTIONS, SernuvioSwitch)


class SernuvioSwitch(SernuvioEntity, SwitchEntity):
    """A switch."""

    entity_description: SernuvioSwitchDescription

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.is_on_fn(self.item) if self.available else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._async_set(False)

    async def _async_set(self, on: bool) -> None:
        path, body = self.entity_description.request_fn(self.item, on)
        website = self.key if self.entity_description.kind == WEBSITE else None
        await self.coordinator.async_action(path, body, website)
