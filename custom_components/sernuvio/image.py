"""The preview pictures of the websites."""

from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.image import ImageEntity, ImageEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import SernuvioError
from .const import WEBSITE
from .coordinator import SernuvioConfigEntry, SernuvioCoordinator
from .entity import SernuvioDescription, SernuvioEntity, async_add_described

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SernuvioImageDescription(ImageEntityDescription, SernuvioDescription):
    """Describes a picture."""


DESCRIPTIONS = (
    SernuvioImageDescription(
        kind=WEBSITE,
        key="preview",
        translation_key="preview",
        exists_fn=lambda site: site["screenshot"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SernuvioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the pictures."""
    async_add_described(entry.runtime_data, async_add_entities, DESCRIPTIONS, SernuvioImage)


class SernuvioImage(SernuvioEntity, ImageEntity):
    """The preview picture the panel took of a website."""

    _attr_content_type = "image/png"

    def __init__(
        self,
        coordinator: SernuvioCoordinator,
        key: str,
        description: SernuvioImageDescription,
    ) -> None:
        """Set up the picture."""
        SernuvioEntity.__init__(self, coordinator, key, description)
        ImageEntity.__init__(self, coordinator.hass)
        self._picture: tuple[datetime | None, bytes] | None = None
        self._attr_image_last_updated = self._taken()

    def _taken(self) -> datetime | None:
        taken = (self.item or {}).get("screenshot")
        return dt_util.utc_from_timestamp(taken) if taken else None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Take over when the picture was taken."""
        self._attr_image_last_updated = self._taken() or self._attr_image_last_updated
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        """Return the picture, fetched once per version."""
        taken = self._attr_image_last_updated
        if self._picture is None or self._picture[0] != taken:
            try:
                picture = await self.coordinator.client.image(f"/websites/{self.key}/screenshot")
            except SernuvioError:
                return None
            self._picture = (taken, picture)
        return self._picture[1]
