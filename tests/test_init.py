"""Devices, entities and what the panel is asked for."""

import json
from pathlib import Path

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sernuvio import async_remove_config_entry_device
from custom_components.sernuvio.const import DOMAIN
import custom_components.sernuvio.coordinator as coordinator_module
from custom_components.sernuvio.diagnostics import async_get_config_entry_diagnostics

from .conftest import FakePanel, website


def device(hass: HomeAssistant, entry: MockConfigEntry, kind: str, key: str) -> dr.DeviceEntry:
    """Return a device."""
    found = [
        d
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
        if (DOMAIN, f"{entry.entry_id}_{kind}_{key}") in d.identifiers
    ]
    return found[0] if found else None


def entity(
    hass: HomeAssistant, entry: MockConfigEntry, platform: str, kind: str, key: str, name: str
) -> str | None:
    """Return the ID of an entity."""
    return er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{entry.entry_id}_{kind}_{key}_{name}"
    )


def state(hass: HomeAssistant, *args: str) -> str:
    """Return the state of an entity."""
    return hass.states.get(entity(hass, *args)).state


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Poll now."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_devices(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Every device hangs below the right one."""

    def parent(kind: str, key: str) -> str | None:
        return device(hass, loaded, kind, key).via_device_id

    panel, main, node = (
        device(hass, loaded, *k).id
        for k in (("panel", "panel"), ("server", "local"), ("server", "10.8.0.2"))
    )
    assert parent("panel", "panel") is None
    assert parent("server", "local") == parent("server", "10.8.0.2") == panel
    assert parent("website", "3") == main
    assert parent("website", "5") == node
    assert parent("container", "website-3") == device(hass, loaded, "website", "3").id
    assert parent("container", "minecraft") == main
    assert parent("vm", "7") == parent("game", "2") == main
    assert device(hass, loaded, "container", "website-3").name == "Memos (shop.example.com)"
    assert device(hass, loaded, "panel", "panel").sw_version == "0.28.0"


async def test_states(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The values are right, units and time zones included."""
    for expected, *where in (
        ("1", "sensor", "panel", "panel", "alerts"),
        ("2", "sensor", "panel", "panel", "websites"),
        ("12.5", "sensor", "server", "local", "cpu"),
        ("25.0", "sensor", "server", "local", "memory"),
        ("25.0", "sensor", "server", "local", "disk"),
        ("1", "sensor", "server", "local", "updates"),
        ("on", "binary_sensor", "server", "local", "connected"),
        ("off", "binary_sensor", "server", "local", "services"),
        ("on", "binary_sensor", "server", "local", "reboot_required"),
        ("off", "binary_sensor", "server", "10.8.0.2", "connected"),
        ("on", "binary_sensor", "website", "3", "online"),
        ("off", "binary_sensor", "website", "3", "problem"),
        ("off", "binary_sensor", "website", "5", "online"),
        ("on", "binary_sensor", "website", "5", "problem"),
        ("120", "sensor", "website", "3", "response_time"),
        ("99.95", "sensor", "website", "3", "uptime_30d"),
        ("42", "sensor", "website", "3", "requests_today"),
        ("3.0", "sensor", "website", "3", "traffic_month"),
        ("2027-02-01T00:00:00+00:00", "sensor", "website", "3", "certificate_expires"),
        # 3 o'clock in Berlin
        ("2026-12-27T02:00:00+00:00", "sensor", "website", "3", "last_backup"),
        ("active", "sensor", "website", "3", "status"),
        ("2", "sensor", "website", "5", "wordpress_updates"),
        ("off", "switch", "website", "3", "maintenance"),
        ("running", "sensor", "container", "website-3", "state"),
        ("64.0", "sensor", "container", "website-3", "memory_used"),
        ("on", "switch", "container", "website-3", "power"),
        ("off", "binary_sensor", "container", "minecraft", "running"),
        ("1.0", "sensor", "vm", "7", "memory_used"),
        ("on", "switch", "vm", "7", "power"),
        ("running", "sensor", "game", "2", "state"),
        ("2.0", "sensor", "game", "2", "memory_used"),
        ("off", "binary_sensor", "game", "2", "problem"),
        ("on", "switch", "game", "2", "power"),
    ):
        assert state(hass, loaded, *where) == expected, where
    # Not for this device
    assert entity(hass, loaded, "sensor", "server", "10.8.0.2", "updates") is None
    assert entity(hass, loaded, "sensor", "website", "3", "wordpress_updates") is None
    assert entity(hass, loaded, "switch", "container", "minecraft", "power") is None


async def test_names(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Every entity has a name of its own, none is just called like its device."""
    names: dict[str, set[str]] = {}
    for item in er.async_entries_for_config_entry(er.async_get(hass), loaded.entry_id):
        name = item.original_name
        assert name, item.entity_id
        key = f"{item.device_id}/{item.domain}"
        assert name not in names.setdefault(key, set()), item.entity_id
        names[key].add(name)


async def test_actions(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """Switches and buttons reach the right address."""

    async def call(domain: str, service: str, *where: str) -> None:
        await hass.services.async_call(
            domain,
            service,
            {"entity_id": entity(hass, loaded, domain, *where)},
            blocking=True,
        )

    await call("switch", "turn_on", "website", "3", "maintenance")
    await call("switch", "turn_off", "container", "website-3", "power")
    await call("switch", "turn_off", "vm", "7", "power")
    await call("button", "press", "vm", "7", "restart")
    await call("button", "press", "container", "website-3", "restart")
    await call("button", "press", "website", "5", "backup")
    await call("switch", "turn_off", "game", "2", "power")
    await call("button", "press", "game", "2", "update")
    assert panel.posts() == [
        ("/websites/3/maintenance", {"enabled": True}),
        ("/websites/3/docker/stop", {}),
        ("/vms/7/stop", {}),
        ("/vms/7/restart", {}),
        ("/websites/3/docker/restart", {}),
        ("/websites/5/backups", {}),
        ("/steam/2/stop", {}),
        ("/steam/2/update", {}),
    ]

    panel.errors["/vms/7/stop"] = (409, "rejected")
    with pytest.raises(HomeAssistantError, match="No: rejected"):
        await call("switch", "turn_off", "vm", "7", "power")


async def test_details_after_action(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry
) -> None:
    """Details are read rarely, but right after a change to that website."""
    await refresh(hass, loaded)
    assert panel.count("/websites") == 2
    assert panel.count("/websites/3/maintenance") == 1
    panel.answers["/websites/3/maintenance"]["enabled"] = True
    await loaded.runtime_data.async_action("/websites/3/maintenance", {"enabled": True}, "3")
    await refresh(hass, loaded)
    assert state(hass, loaded, "switch", "website", "3", "maintenance") == "on"
    assert panel.count("/websites/5/maintenance") == 1


async def test_read_only(hass: HomeAssistant, panel: FakePanel, entry: MockConfigEntry) -> None:
    """A key that may only read brings no switches and buttons."""
    panel.answers["/me"]["token"]["scope"] = "read"
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.async_entity_ids(("switch", "button")) == []
    assert state(hass, entry, "binary_sensor", "vm", "7", "running") == "on"


async def test_customer_on_old_panel(
    hass: HomeAssistant, panel: FakePanel, entry: MockConfigEntry
) -> None:
    """A customer without servers, VMs, backups, and a panel without containers."""
    panel.answers["/me"] |= {"role": "user", "features": {"vms": False}}
    del panel.answers["/me"]["timezone"]
    del panel.answers["/containers"]
    for path in list(panel.answers):
        if path.endswith(("/malware", "/git", "/cache", "/cron")) or path == "/mail/domains":
            del panel.answers[path]
    panel.errors["/websites/3/backups"] = (403, "forbidden")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not {
        "/servers",
        "/server/updates",
        "/vms",
        "/steam",
        "/security-audit",
        "/server/protection",
        "/server/history",
    } & {path for _, path, _ in panel.requests}
    assert (
        device(hass, entry, "website", "3").via_device_id
        == device(hass, entry, "panel", "panel").id
    )
    assert entity(hass, entry, "sensor", "website", "3", "last_backup") is None
    assert entity(hass, entry, "sensor", "website", "5", "last_backup")


async def test_come_and_go(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """New websites appear, deleted ones vanish, returning ones come back."""
    blog = panel.answers["/websites"].pop()
    panel.answers["/websites"].append(website(9, "New", "new.example.com"))
    await refresh(hass, loaded)
    assert device(hass, loaded, "website", "5") is None
    assert state(hass, loaded, "sensor", "website", "9", "status") == "active"
    assert not await async_remove_config_entry_device(
        hass, loaded, device(hass, loaded, "website", "9")
    )
    panel.answers["/websites"].append(blog)
    await refresh(hass, loaded)
    assert state(hass, loaded, "sensor", "website", "5", "status") == "active"


async def test_part_fails(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """What the panel cannot tell becomes unavailable, but is not removed."""
    panel.errors["/containers"] = (409, "rejected")
    panel.errors["/vms"] = (500, "internal_error")
    await refresh(hass, loaded)
    assert state(hass, loaded, "sensor", "container", "website-3", "state") == STATE_UNAVAILABLE
    assert state(hass, loaded, "switch", "vm", "7", "power") == STATE_UNAVAILABLE
    assert state(hass, loaded, "sensor", "website", "3", "status") == "active"
    panel.errors.clear()
    await refresh(hass, loaded)
    assert state(hass, loaded, "switch", "vm", "7", "power") == "on"

    await panel.stop()
    await refresh(hass, loaded)
    assert state(hass, loaded, "sensor", "website", "3", "status") == STATE_UNAVAILABLE
    assert device(hass, loaded, "website", "3")


async def test_game_server(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """An update locks the controls, a crash is a problem."""
    game = panel.answers["/steam"][0]
    game["job"] = {"action": "update", "state": "running", "error": "", "percent": 40, "at": 1}
    await refresh(hass, loaded)
    assert state(hass, loaded, "sensor", "game", "2", "state") == "busy"
    assert state(hass, loaded, "switch", "game", "2", "power") == STATE_UNAVAILABLE
    game |= {"job": None, "status": "failed", "memory_used": None}
    await refresh(hass, loaded)
    assert state(hass, loaded, "sensor", "game", "2", "state") == "failed"
    assert state(hass, loaded, "sensor", "game", "2", "memory_used") == "0.0"
    assert state(hass, loaded, "binary_sensor", "game", "2", "problem") == "on"
    assert state(hass, loaded, "switch", "game", "2", "power") == "off"


async def test_many_websites(
    hass: HomeAssistant,
    panel: FakePanel,
    entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The details of many websites are spread over several polls."""
    monkeypatch.setattr(coordinator_module, "MAX_DETAILS_PER_POLL", 3)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    def details() -> int:
        return sum(1 for _, path, _ in panel.requests if path.count("/") == 3)

    assert details() == 3
    for expected in (6, 9, 12, 15, 16, 16):
        await refresh(hass, entry)
        assert details() == expected


async def test_image(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry, hass_client
) -> None:
    """The preview is fetched once per version."""
    client = await hass_client()
    path = f"/api/image_proxy/{entity(hass, loaded, 'image', 'website', '3', 'preview')}"
    for _ in range(2):
        response = await client.get(path)
        assert (response.status, await response.read()) == (200, b"\x89PNG")
    assert panel.count("/websites/3/screenshot") == 1
    panel.answers["/websites"][0]["screenshot"] += 60
    await refresh(hass, loaded)
    await client.get(path)
    assert panel.count("/websites/3/screenshot") == 2
    assert entity(hass, loaded, "image", "website", "5", "preview") is None


async def test_unload(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Unloading leaves nothing running."""
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED


async def test_unreachable(hass: HomeAssistant, panel: FakePanel, entry: MockConfigEntry) -> None:
    """A panel that is down is tried again later."""
    await panel.stop()
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_diagnostics(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """Nothing in the diagnostics names anyone."""
    panel.answers["/websites"][0]["owner_id"] = 987654
    panel.answers["/alerts"][0]["key"] = "quota:mailbox.grace@example.org"
    panel.answers["/containers"][0]["image"] = "registry.example.net/private:1"
    panel.answers["/vms"][0]["job"] = {"action": "start", "state": "failed", "error": "No kvm-host"}
    panel.answers["/websites/3/backups"]["backups"][0]["databases"] = ["shop_orders"]
    loaded.runtime_data._details.clear()
    await refresh(hass, loaded)
    data = loaded.runtime_data.data
    assert data["website"]["3"]["owner_id"] == 987654
    assert data["website"]["3"]["backups"]["backups"][0]["databases"] == ["shop_orders"]

    text = json.dumps(await async_get_config_entry_diagnostics(hass, loaded))
    for secret in (
        "example.com",
        "svt_",
        "Ada",
        "10.8.0",
        "Shop",
        "node2",
        "minecraft",
        "Vikings",
        "203.0.113",
        "987654",
        "grace",
        "registry",
        "kvm-host",
        "shop_orders",
    ):
        assert secret not in text, secret
    assert "running" in text


def test_translations() -> None:
    """All languages have the same texts, and every entity key exists."""
    root = Path(coordinator_module.__file__).parent

    def keys(value: object, path: str = "") -> set[str]:
        if not isinstance(value, dict):
            assert value, path
            return {path}
        return {key for name, child in value.items() for key in keys(child, f"{path}.{name}")}

    texts = {f.stem: json.loads(f.read_text()) for f in (root / "translations").glob("*.json")}
    assert set(texts) == {"de", "en", "es", "fr"}
    for language, content in texts.items():
        assert keys(content) == keys(texts["en"]), language
    icons = json.loads((root / "icons.json").read_text())["entity"]
    for platform, entities in icons.items():
        assert set(entities) <= set(texts["en"]["entity"][platform]), platform


async def test_extended_states(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """The extended entities preserve zero, false and correct units."""
    for expected, *where in (
        ("red", "sensor", "panel", "panel", "security_status"),
        ("1", "sensor", "panel", "panel", "security_high"),
        ("2", "sensor", "server", "local", "blocked_ips"),
        ("on", "binary_sensor", "server", "local", "fail2ban"),
        ("on", "binary_sensor", "server", "local", "automatic_security_updates"),
        ("2", "sensor", "server", "local", "running_services"),
        ("0.28.0", "sensor", "server", "local", "server_version"),
        ("green", "sensor", "website", "3", "security_status"),
        ("35", "sensor", "website", "3", "certificate_days"),
        ("valid", "sensor", "website", "3", "certificate_status"),
        ("off", "binary_sensor", "website", "3", "certificate_problem"),
        ("2", "sensor", "website", "3", "backup_count"),
        ("2.0", "sensor", "website", "3", "backup_size"),
        ("off", "binary_sensor", "website", "3", "backup_missing"),
        ("1", "sensor", "website", "3", "malware_findings"),
        ("on", "binary_sensor", "website", "3", "malware_detected"),
        ("0", "sensor", "website", "5", "malware_findings"),
        ("off", "binary_sensor", "website", "5", "malware_detected"),
        ("off", "binary_sensor", "website", "3", "cache_enabled"),
        ("0", "sensor", "website", "3", "git_behind"),
        ("0", "sensor", "website", "5", "wordpress_high"),
        ("ok", "sensor", "cron", "3_4", "cron_status"),
        ("2026-12-27T02:00:00+00:00", "sensor", "cron", "3_4", "cron_last_run"),
        ("on", "binary_sensor", "cron", "3_4", "cron_enabled"),
        ("2", "sensor", "mail", "8", "mailbox_count"),
        ("1.0", "sensor", "mail", "8", "mail_used"),
        ("25.0", "sensor", "container", "website-3", "memory_percent"),
        ("on", "binary_sensor", "game", "2", "game_installed"),
    ):
        assert state(hass, loaded, *where) == expected, where
    network = loaded.runtime_data.data["server"]["local"]["network"]
    assert network["net_rx"] == 1024
    assert network["net_tx"] == 0
    assert entity(hass, loaded, "sensor", "server", "local", "network_send")
    assert entity(hass, loaded, "sensor", "server", "10.8.0.2", "network_send") is None
    assert (
        device(hass, loaded, "cron", "3_4").via_device_id == device(hass, loaded, "website", "3").id
    )


async def test_extended_actions(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry
) -> None:
    """Only supported write actions are offered, and the payloads match the panel API."""
    for kind, key, name in (
        ("server", "local", "check_updates"),
        ("website", "3", "renew_certificate"),
        ("website", "3", "scan_malware"),
        ("website", "5", "wordpress_scan"),
        ("website", "5", "wordpress_update"),
        ("website", "3", "purge_cache"),
        ("website", "3", "git_pull"),
        ("container", "container-42", "container_update"),
        ("cron", "3_4", "cron_run"),
    ):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": entity(hass, loaded, "button", kind, key, name)},
            blocking=True,
        )
    assert panel.posts() == [
        ("/server/updates/check", {}),
        ("/websites/3/certificate/renew", {}),
        ("/websites/3/malware", {}),
        ("/websites/5/wordpress", {"action": "wp-scan"}),
        (
            "/websites/5/wordpress",
            {"action": "wp-update", "parts": ["core", "plugins", "themes"], "smart": True},
        ),
        ("/websites/3/cache/purge", {}),
        ("/websites/3/git/pull", {}),
        ("/containers/42/update", {}),
        ("/websites/3/cron/4/run", {}),
    ]
    assert entity(hass, loaded, "button", "container", "website-3", "container_update") is None
    assert entity(hass, loaded, "button", "container", "minecraft", "container_update") is None


async def test_extended_unavailable(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry
) -> None:
    """One failed partial list does not remove devices; confirmed empty lists do."""
    cron_id = device(hass, loaded, "cron", "3_4").id
    mail_id = device(hass, loaded, "mail", "8").id
    panel.errors["/websites/3/cron"] = (409, "unavailable")
    panel.answers["/mail/domains"] = None
    loaded.runtime_data._details.clear()
    await refresh(hass, loaded)
    assert device(hass, loaded, "cron", "3_4").id == cron_id
    assert device(hass, loaded, "mail", "8").id == mail_id
    assert state(hass, loaded, "sensor", "cron", "3_4", "cron_status") == STATE_UNAVAILABLE
    assert state(hass, loaded, "sensor", "cron", "5_4", "cron_status") == "ok"
    assert state(hass, loaded, "sensor", "website", "3", "status") == "active"

    panel.errors.clear()
    panel.answers["/websites/3/cron"] = []
    panel.answers["/mail/domains"] = []
    loaded.runtime_data._details.clear()
    await refresh(hass, loaded)
    assert device(hass, loaded, "cron", "3_4") is None
    assert device(hass, loaded, "mail", "8") is None
    assert state(hass, loaded, "sensor", "website", "3", "cron_count") == "0"


async def test_extension_missing_fields(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry
) -> None:
    """No scan or mailbox usage must not be interpreted as clean or zero."""
    panel.answers["/websites/3/malware"]["scanned_at"] = None
    panel.answers["/mail/domains"][0]["accounts"][0]["used_bytes"] = None
    panel.answers["/websites/3/certificate"]["own"] = True
    panel.answers["/websites/3/git"]["busy"] = True
    panel.answers["/steam"][0]["job"] = {"state": "running", "percent": 0, "action": "install"}
    loaded.runtime_data._details.clear()
    await refresh(hass, loaded)
    for where in (
        ("sensor", "website", "3", "malware_findings"),
        ("sensor", "mail", "8", "mail_used"),
        ("button", "website", "3", "renew_certificate"),
        ("button", "website", "3", "git_pull"),
    ):
        assert state(hass, loaded, *where) == STATE_UNAVAILABLE
    assert state(hass, loaded, "sensor", "game", "2", "game_progress") == "0"
    assert state(hass, loaded, "sensor", "mail", "8", "mailbox_count") == "2"


async def test_extended_diagnostics(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """New responses do not leak addresses, commands, private URLs or paths."""
    data = json.dumps(await async_get_config_entry_diagnostics(hass, loaded))
    for value in (
        "192.0.2.",
        "private-mailbox",
        "private message",
        "private-repository",
        "private-task-command",
        "malicious.php",
        "Nightly task",
        "example.org",
    ):
        assert value not in data
