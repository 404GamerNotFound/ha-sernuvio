"""What all entities have in common."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import Item, SernuvioCoordinator
from .devices import identifier


@dataclass(frozen=True, kw_only=True)
class SernuvioDescription(EntityDescription):
    """Describes an entity of one kind of device."""

    kind: str
    # Not every panel, account and website offers everything
    exists_fn: Callable[[Item], Any] = lambda item: True


def is_busy(item: Item) -> bool:
    """Return whether the panel is installing or updating it."""
    return (item["job"] or {}).get("state") == "running"


def game_address(game: Item) -> str | None:
    """Return what players enter to join."""
    return f"{game['address']}:{game['port']}" if game["address"] and game["port"] else None


class SernuvioEntity(CoordinatorEntity[SernuvioCoordinator]):
    """An entity of a device of the panel."""

    _attr_has_entity_name = True
    entity_description: SernuvioDescription

    def __init__(
        self, coordinator: SernuvioCoordinator, key: str, description: SernuvioDescription
    ) -> None:
        """Set up the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self.key = key
        device = identifier(coordinator, description.kind, key)
        self._attr_unique_id = f"{device[1]}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={device})

    @property
    def item(self) -> Item | None:
        """Return what the panel last said about the device."""
        return (self.coordinator.data[self.entity_description.kind] or {}).get(self.key)

    @property
    def available(self) -> bool:
        """Return whether the panel told something about it."""
        return (
            super().available
            and (item := self.item) is not None
            and bool(self.entity_description.exists_fn(item))
        )


@callback
def async_add_described[D: SernuvioDescription](
    coordinator: SernuvioCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    descriptions: Iterable[D],
    entity: Callable[[SernuvioCoordinator, str, D], SernuvioEntity],
) -> None:
    """Add the entities now and whenever the panel lists something new."""
    known: set[tuple[str, str, str]] = set()

    @callback
    def add() -> None:
        # What was removed may come back
        known.intersection_update(
            {
                entry
                for entry in known
                if (items := coordinator.data[entry[0]]) is None or entry[1] in items
            }
        )
        new = []
        for description in descriptions:
            for key, item in (coordinator.data[description.kind] or {}).items():
                mark = (description.kind, key, description.key)
                if mark not in known and description.exists_fn(item):
                    known.add(mark)
                    new.append(entity(coordinator, key, description))
        if new:
            async_add_entities(new)

    add()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(add))
