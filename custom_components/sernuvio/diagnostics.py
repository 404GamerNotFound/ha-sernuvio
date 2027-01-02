"""Diagnostics without anything that names a server, a website or a person."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import SernuvioConfigEntry

TO_REDACT = {
    "address",
    "aliases",
    "container",
    "databases",
    "detail",
    "domain",
    "domains",
    "email",
    "error",
    "hosting_server",
    # Containers of others go by their name
    "id",
    # May name a private registry
    "image",
    "ips",
    # Alerts about a mailbox carry its address
    "key",
    "last_error",
    "log",
    "website_id",
    "reason",
    "target",
    "ignore",
    "ignore_base",
    "forward_to",
    "destination",
    "vacation_subject",
    "vacation_text",
    "name",
    # The user ID of a customer; "id" matches only the exact key
    "owner_id",
    "path",
    "problems",
    "public_ip",
    "title",
    "url",
    "your_ip",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SernuvioConfigEntry
) -> dict[str, Any]:
    """Return what the panel sent. The keys of the servers are addresses."""
    coordinator = entry.runtime_data
    return {
        "pinned_certificate": "fingerprint" in entry.data,
        "last_update_success": coordinator.last_update_success,
        "data": {
            kind: None if items is None else async_redact_data(list(items.values()), TO_REDACT)
            for kind, items in coordinator.data.items()
        },
    }
