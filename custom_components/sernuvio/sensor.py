"""Sensors: load, traffic, certificates, backups."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import CONTAINER, GAME, PANEL, SERVER, VM, WEBSITE
from .coordinator import Item, SernuvioConfigEntry
from .entity import SernuvioDescription, SernuvioEntity, async_add_described, is_busy

PARALLEL_UPDATES = 0

CONTAINER_STATES = [
    "created",
    "dead",
    "exited",
    "loading",
    "paused",
    "removing",
    "restarting",
    "running",
]
VM_STATES = ["error", "frozen", "missing", "running", "stopped"]
GAME_STATES = ["busy", "failed", "running", "starting", "stopped", "stopping"]


@dataclass(frozen=True, kw_only=True)
class SernuvioSensorDescription(SensorEntityDescription, SernuvioDescription):
    """Describes a sensor."""

    # Times without a zone are local to the server
    value_fn: Callable[[Item, tzinfo], StateType | datetime]
    attributes_fn: Callable[[Item], dict[str, Any]] | None = None


def _percent(used: float | None, total: float | None) -> float | None:
    return round(used / total * 100, 1) if used is not None and total else None


def _time(value: str | None, zone: tzinfo) -> datetime | None:
    parsed = dt_util.parse_datetime(value or "")
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)


def _game_state(game: Item) -> str | None:
    """Return the state, with a running installation or update first."""
    return "busy" if is_busy(game) else _one_of(game["status"], GAME_STATES)


def _one_of(value: str, options: list[str]) -> str | None:
    return value if value in options else None


def _uptime(site: Item) -> Item | None:
    uptime = (site["stats"] or {}).get("uptime")
    return uptime if uptime and uptime.get("enabled") else None


def _today(site: Item) -> Item | None:
    days = (site["stats"] or {}).get("traffic_days")
    return days[-1] if days else None


def _last_backup(site: Item, zone: tzinfo) -> datetime | None:
    times = [_time(backup["created_at"], zone) for backup in site["backups"]["backups"]]
    return max((time for time in times if time), default=None)


def _gigabytes(**extra: Any) -> dict[str, Any]:
    return {
        "device_class": SensorDeviceClass.DATA_SIZE,
        "native_unit_of_measurement": UnitOfInformation.BYTES,
        "suggested_unit_of_measurement": UnitOfInformation.GIBIBYTES,
        "suggested_display_precision": 1,
        "state_class": SensorStateClass.MEASUREMENT,
        **extra,
    }


DESCRIPTIONS = (
    SernuvioSensorDescription(
        kind=PANEL,
        key="alerts",
        translation_key="alerts",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda panel: panel["alerts"] is not None,
        value_fn=lambda panel, zone: len(panel["alerts"]),
        attributes_fn=lambda panel: {
            "messages": [
                {"title": alert["title"], "level": alert["level"]} for alert in panel["alerts"][:20]
            ]
        },
    ),
    SernuvioSensorDescription(
        kind=PANEL,
        key="websites",
        translation_key="websites",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda panel, zone: panel["websites"],
    ),
    SernuvioSensorDescription(
        kind=PANEL,
        key="token_expires",
        translation_key="token_expires",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        exists_fn=lambda panel: panel["me"]["token"]["expires_at"],
        value_fn=lambda panel, zone: _time(panel["me"]["token"]["expires_at"], zone),
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="cpu",
        translation_key="cpu",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        exists_fn=lambda server: server["cpu"] is not None,
        value_fn=lambda server, zone: server["cpu"],
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="memory",
        translation_key="memory",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        exists_fn=lambda server: server["mem_total"],
        value_fn=lambda server, zone: _percent(server["mem_used"], server["mem_total"]),
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="disk",
        translation_key="disk",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        exists_fn=lambda server: server["disk_total"],
        value_fn=lambda server, zone: _percent(server["disk_used"], server["disk_total"]),
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="disk_free",
        translation_key="disk_free",
        entity_registry_enabled_default=False,
        exists_fn=lambda server: server["disk_total"],
        value_fn=lambda server, zone: server["disk_total"] - (server["disk_used"] or 0),
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="load",
        translation_key="load",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_registry_enabled_default=False,
        exists_fn=lambda server: server["load1"] is not None,
        value_fn=lambda server, zone: server["load1"],
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="uptime",
        translation_key="uptime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        exists_fn=lambda server: server["uptime"] is not None,
        value_fn=lambda server, zone: server["uptime"],
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="updates",
        translation_key="updates",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda server: server["updates"],
        value_fn=lambda server, zone: len(server["updates"]["pending"]),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="response_time",
        translation_key="response_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: (uptime := _uptime(site)) and uptime["state"] == "up",
        value_fn=lambda site, zone: site["stats"]["uptime"]["last_ms"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="uptime_30d",
        translation_key="uptime_30d",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        exists_fn=lambda site: (uptime := _uptime(site)) and uptime.get("month") is not None,
        value_fn=lambda site, zone: site["stats"]["uptime"]["month"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="requests_today",
        translation_key="requests_today",
        state_class=SensorStateClass.TOTAL_INCREASING,
        exists_fn=_today,
        value_fn=lambda site, zone: _today(site)["requests"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="errors_today",
        translation_key="errors_today",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        exists_fn=_today,
        value_fn=lambda site, zone: _today(site)["errors"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="traffic_month",
        translation_key="traffic_month",
        exists_fn=lambda site: site["stats"],
        value_fn=lambda site, zone: site["stats"]["month"]["bytes"],
        **_gigabytes(suggested_display_precision=2, state_class=SensorStateClass.TOTAL_INCREASING),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="certificate_expires",
        translation_key="certificate_expires",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda site: (site["certificate"] or {}).get("expires_at"),
        value_fn=lambda site, zone: _time(site["certificate"]["expires_at"], UTC),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="last_backup",
        translation_key="last_backup",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda site: site["backups"],
        value_fn=_last_backup,
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="status",
        translation_key="website_status",
        device_class=SensorDeviceClass.ENUM,
        options=["active", "suspended"],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda site, zone: _one_of(site["status"], ["active", "suspended"]),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="php_version",
        translation_key="php_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        exists_fn=lambda site: site["php_version"],
        value_fn=lambda site, zone: site["php_version"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="wordpress_updates",
        translation_key="wordpress_updates",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: site["wordpress"],
        value_fn=lambda site, zone: site["wordpress"]["updates"],
        attributes_fn=lambda site: {"version": site["wordpress"]["version"]},
    ),
    SernuvioSensorDescription(
        kind=CONTAINER,
        key="state",
        translation_key="container_state",
        device_class=SensorDeviceClass.ENUM,
        options=CONTAINER_STATES,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda container, zone: _one_of(container["state"], CONTAINER_STATES),
    ),
    SernuvioSensorDescription(
        kind=CONTAINER,
        key="cpu",
        translation_key="cpu",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        exists_fn=lambda container: container["cpu_percent"] is not None,
        value_fn=lambda container, zone: container["cpu_percent"],
    ),
    SernuvioSensorDescription(
        kind=CONTAINER,
        key="memory_used",
        translation_key="memory",
        exists_fn=lambda container: container["memory_used"] is not None,
        value_fn=lambda container, zone: container["memory_used"],
        **_gigabytes(
            suggested_unit_of_measurement=UnitOfInformation.MEBIBYTES,
            suggested_display_precision=0,
        ),
    ),
    SernuvioSensorDescription(
        kind=VM,
        key="state",
        translation_key="vm_state",
        device_class=SensorDeviceClass.ENUM,
        options=VM_STATES,
        entity_category=EntityCategory.DIAGNOSTIC,
        exists_fn=lambda vm: vm["status"] != "unknown",
        value_fn=lambda vm, zone: _one_of(vm["status"], VM_STATES),
    ),
    SernuvioSensorDescription(
        kind=VM,
        key="memory_used",
        translation_key="memory",
        exists_fn=lambda vm: vm.get("memory_used") is not None,
        value_fn=lambda vm, zone: vm["memory_used"],
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=VM,
        key="disk_used",
        translation_key="disk",
        exists_fn=lambda vm: vm.get("disk_used"),
        value_fn=lambda vm, zone: vm["disk_used"],
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="state",
        translation_key="game_state",
        device_class=SensorDeviceClass.ENUM,
        options=GAME_STATES,
        exists_fn=lambda game: game["status"] != "unknown",
        value_fn=lambda game, zone: _game_state(game),
        attributes_fn=lambda game: {
            "percent": (game["job"] or {}).get("percent") if is_busy(game) else None
        },
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="memory_used",
        translation_key="memory",
        exists_fn=lambda game: game["status"] != "unknown",
        value_fn=lambda game, zone: game["memory_used"] or 0,
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="disk_used",
        translation_key="disk",
        exists_fn=lambda game: game["disk_used"],
        value_fn=lambda game, zone: game["disk_used"],
        **_gigabytes(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SernuvioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_described(entry.runtime_data, async_add_entities, DESCRIPTIONS, SernuvioSensor)


class SernuvioSensor(SernuvioEntity, SensorEntity):
    """A sensor."""

    entity_description: SernuvioSensorDescription

    @property
    def native_value(self) -> StateType | datetime:
        """Return the value."""
        if not self.available:
            return None
        return self.entity_description.value_fn(self.item, self.coordinator.timezone)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details."""
        if not self.available or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.item)
