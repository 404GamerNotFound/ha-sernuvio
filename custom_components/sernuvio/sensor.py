"""Sensors: load, traffic, certificates, backups."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
import re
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
    UnitOfDataRate,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import CONTAINER, CRON, GAME, MAIL, PANEL, SERVER, VM, WEBSITE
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


def _field(item: Item, part: str, field: str) -> Any:
    """Get an optional field, keeping zero and false distinct from missing."""
    return (item.get(part) or {}).get(field)


def _backup_bytes(site: Item) -> int | None:
    """Convert the panel's rounded binary sizes (German formatting) to approximate bytes."""
    total = 0
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    for backup in _field(site, "backups", "backups") or []:
        if backup.get("exists") is False:
            continue
        match = re.fullmatch(r"([0-9.]+(?:,[0-9]+)?) (B|KB|MB|GB|TB|PB)", backup.get("size", ""))
        if match is None:
            return None
        number, unit = match.groups()
        # The API uses a comma decimal separator and a dot thousands separator.
        total += round(float(number.replace(".", "").replace(",", ".")) * 1024 ** units.index(unit))
    return total


def _unix_time(value: int | None) -> datetime | None:
    """Parse Unix timestamps reported by the panel."""
    return datetime.fromtimestamp(value, UTC) if value else None


def _wordpress_high(site: Item) -> int | None:
    checks = _field(site, "wordpress", "checks")
    if checks == []:
        return 0
    return sum(level == "high" for level in checks.values()) if isinstance(checks, dict) else None


def _audit_state(panel: Item) -> str | None:
    counts = panel.get("security_counts") or {}
    if not all(key in counts for key in ("high", "medium")):
        return None
    return "red" if counts["high"] else "yellow" if counts["medium"] else "green"


def _metric(kind: str, key: str, part: str, field: str, **kwargs: Any) -> SernuvioSensorDescription:
    """Create a sensor for a possibly unsupported nested API field."""
    return SernuvioSensorDescription(
        kind=kind,
        key=key,
        translation_key=key,
        exists_fn=lambda item: _field(item, part, field) is not None,
        value_fn=lambda item, zone: _field(item, part, field),
        **kwargs,
    )


SECURITY_STATES = ["green", "yellow", "red"]
CERTIFICATE_STATES = ["none", "valid", "expiring", "expired"]
CRON_STATES = ["never", "ok", "failed", "timeout", "running"]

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
    _metric(PANEL, "panel_version", "me", "version", entity_category=EntityCategory.DIAGNOSTIC),
    SernuvioSensorDescription(
        kind=PANEL,
        key="security_status",
        translation_key="security_status",
        device_class=SensorDeviceClass.ENUM,
        options=SECURITY_STATES,
        exists_fn=lambda panel: _audit_state(panel) is not None,
        value_fn=lambda panel, zone: _audit_state(panel),
    ),
    _metric(
        PANEL, "security_high", "security_counts", "high", state_class=SensorStateClass.MEASUREMENT
    ),
    _metric(
        PANEL,
        "security_medium",
        "security_counts",
        "medium",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    _metric(
        PANEL, "security_low", "security_counts", "low", state_class=SensorStateClass.MEASUREMENT
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="server_version",
        translation_key="server_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        exists_fn=lambda server: bool(server.get("version")),
        value_fn=lambda server, zone: server["version"],
    ),
    *(
        _metric(
            SERVER,
            key,
            "network",
            field,
            device_class=SensorDeviceClass.DATA_RATE,
            native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
            state_class=SensorStateClass.MEASUREMENT,
        )
        for key, field in (("network_receive", "net_rx"), ("network_send", "net_tx"))
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="blocked_ips",
        translation_key="blocked_ips",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda server: _field(server, "protection", "ips") is not None,
        value_fn=lambda server, zone: len(server["protection"]["ips"]),
        attributes_fn=lambda server: {"ips": server["protection"]["ips"]},
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="running_services",
        translation_key="running_services",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda server: server.get("state") == "current" and bool(server.get("services")),
        value_fn=lambda server, zone: sum(service["running"] for service in server["services"]),
        attributes_fn=lambda server: {
            "running": [service["name"] for service in server["services"] if service["running"]],
            "stopped": [
                service["name"] for service in server["services"] if not service["running"]
            ],
        },
    ),
    SernuvioSensorDescription(
        kind=SERVER,
        key="updates_checked",
        translation_key="updates_checked",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda server: bool(_field(server, "updates", "checked_at")),
        value_fn=lambda server, zone: _time(server["updates"]["checked_at"], zone),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="security_status",
        translation_key="security_status",
        device_class=SensorDeviceClass.ENUM,
        options=SECURITY_STATES,
        exists_fn=lambda site: site.get("security_light") is not None,
        value_fn=lambda site, zone: _one_of(site["security_light"], SECURITY_STATES),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="certificate_status",
        translation_key="certificate_status",
        device_class=SensorDeviceClass.ENUM,
        options=CERTIFICATE_STATES,
        exists_fn=lambda site: _field(site, "certificate", "state") is not None,
        value_fn=lambda site, zone: _one_of(site["certificate"]["state"], CERTIFICATE_STATES),
    ),
    _metric(
        WEBSITE,
        "certificate_days",
        "certificate",
        "days_left",
        native_unit_of_measurement=UnitOfTime.DAYS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="backup_count",
        translation_key="backup_count",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: _field(site, "backups", "backups") is not None,
        value_fn=lambda site, zone: len(site["backups"]["backups"]),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="backup_size",
        translation_key="backup_size",
        exists_fn=lambda site: _field(site, "backups", "backups") is not None,
        value_fn=lambda site, zone: _backup_bytes(site),
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="malware_findings",
        translation_key="malware_findings",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: (
            bool(_field(site, "malware", "scanned_at"))
            and _field(site, "malware", "findings") is not None
        ),
        value_fn=lambda site, zone: site["malware"]["findings"],
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="malware_scanned",
        translation_key="malware_scanned",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda site: bool(_field(site, "malware", "scanned_at")),
        value_fn=lambda site, zone: _unix_time(site["malware"]["scanned_at"]),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="wordpress_high",
        translation_key="wordpress_high",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: _wordpress_high(site) is not None,
        value_fn=lambda site, zone: _wordpress_high(site),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="wordpress_scanned",
        translation_key="wordpress_scanned",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda site: bool(_field(site, "wordpress", "scanned_at")),
        value_fn=lambda site, zone: _unix_time(site["wordpress"]["scanned_at"]),
    ),
    _metric(WEBSITE, "git_behind", "git", "behind", state_class=SensorStateClass.MEASUREMENT),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="git_deployed",
        translation_key="git_deployed",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda site: bool(_field(site, "git", "deployed_at")),
        value_fn=lambda site, zone: _time(site["git"]["deployed_at"], zone),
    ),
    SernuvioSensorDescription(
        kind=WEBSITE,
        key="cron_count",
        translation_key="cron_count",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda site: site.get("cron") is not None,
        value_fn=lambda site, zone: len(site["cron"]),
    ),
    SernuvioSensorDescription(
        kind=CRON,
        key="cron_status",
        translation_key="cron_status",
        device_class=SensorDeviceClass.ENUM,
        options=CRON_STATES,
        exists_fn=lambda task: task.get("last_status") is not None,
        value_fn=lambda task, zone: _one_of(task["last_status"] or "never", CRON_STATES),
    ),
    SernuvioSensorDescription(
        kind=CRON,
        key="cron_last_run",
        translation_key="cron_last_run",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda task: bool(task.get("last_run_at")),
        value_fn=lambda task, zone: _time(task["last_run_at"], zone),
    ),
    SernuvioSensorDescription(
        kind=MAIL,
        key="mailbox_count",
        translation_key="mailbox_count",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda domain: domain.get("mailboxes") is not None,
        value_fn=lambda domain, zone: domain["mailboxes"],
    ),
    SernuvioSensorDescription(
        kind=MAIL,
        key="mail_used",
        translation_key="mail_used",
        exists_fn=lambda domain: domain.get("used_bytes") is not None,
        value_fn=lambda domain, zone: domain["used_bytes"],
        **_gigabytes(),
    ),
    SernuvioSensorDescription(
        kind=CONTAINER,
        key="memory_limit",
        translation_key="memory_limit",
        exists_fn=lambda container: container.get("memory_limit") is not None,
        value_fn=lambda container, zone: container["memory_limit"],
        **_gigabytes(suggested_unit_of_measurement=UnitOfInformation.MEBIBYTES),
    ),
    SernuvioSensorDescription(
        kind=CONTAINER,
        key="memory_percent",
        translation_key="memory_percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda container: (
            container.get("memory_used") is not None and container.get("memory_limit")
        ),
        value_fn=lambda container, zone: _percent(
            container["memory_used"], container["memory_limit"]
        ),
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="game_progress",
        translation_key="game_progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda game: is_busy(game) and _field(game, "job", "percent") is not None,
        value_fn=lambda game, zone: game["job"]["percent"],
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="game_restarts",
        translation_key="game_restarts",
        state_class=SensorStateClass.MEASUREMENT,
        exists_fn=lambda game: game.get("status") != "unknown" and game.get("restarts") is not None,
        value_fn=lambda game, zone: game["restarts"],
    ),
    SernuvioSensorDescription(
        kind=GAME,
        key="game_updated",
        translation_key="game_updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        exists_fn=lambda game: bool(game.get("updated")),
        value_fn=lambda game, zone: _time(game["updated"], zone),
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
