"""A pretended panel that answers over real, self-signed HTTPS."""

import asyncio
from collections.abc import AsyncIterator, Coroutine
import copy
import hashlib
from pathlib import Path
import ssl
import subprocess
import threading
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sernuvio.const import CONF_FINGERPRINT, DOMAIN

TOKEN = "svt_0123456789ab_secret"

UPTIME = {
    "available": True,
    "enabled": True,
    "state": "up",
    "last_check": "2026-12-27 10:00:00",
    "last_status": 200,
    "last_ms": 120,
    "last_error": "",
    "down_since": "",
    "url": "https://shop.example.com/",
    "day": 100.0,
    "avg_ms": 118,
    "week": 99.9,
    "month": 99.95,
}


def website(number: int, name: str, domain: str, **extra: Any) -> dict[str, Any]:
    """Return a website as the panel lists it."""
    return {
        "id": number,
        "name": name,
        "domain": domain,
        "aliases": [],
        "status": "active",
        "php_version": "8.4",
        "https": True,
        "owner_id": None,
        "hosting_server": None,
        "created_at": "2026-12-01 08:00:00",
        "screenshot": None,
        **extra,
    }


def server(name: str, local: bool, **extra: Any) -> dict[str, Any]:
    """Return a server as the panel lists it."""
    return {
        "id": 0 if local else 4,
        "name": name,
        "local": local,
        "role": "source",
        "role_label": "Main server",
        "address": "10.8.0.1" if local else "10.8.0.2",
        "public_ip": None,
        "state": "current",
        "taken_at": 1798365600,
        "cpu": 12.5,
        "load1": 0.42,
        "cores": 4,
        "mem_used": 2 * 1024**3,
        "mem_total": 8 * 1024**3,
        "disk_used": 25 * 1024**3,
        "disk_total": 100 * 1024**3,
        "uptime": 864000,
        "services": [
            {"id": "nginx", "name": "nginx", "running": True},
            {"id": "mariadb", "name": "mariadb", "running": True},
        ],
        "version": "0.28.0",
        "problems": [],
        **extra,
    }


ANSWERS: dict[str, Any] = {
    "/info": {"name": "Sernuvio", "api": 1, "app_login": True},
    "/me": {
        "id": 1,
        "name": "Ada",
        "email": "ada@example.com",
        "role": "admin",
        "token": {
            "name": "Home Assistant",
            "scope": "write",
            "kind": "manual",
            "expires_at": "2027-12-27 10:00:00",
        },
        "version": "0.28.0",
        "timezone": "Europe/Berlin",
        "features": {"vms": True, "steam": True},
    },
    "/websites": [
        website(3, "Shop", "shop.example.com", screenshot=1798365600),
        website(5, "Blog", "blog.example.com", hosting_server="node2"),
    ],
    "/alerts": [
        {
            "key": "down:5",
            "level": "high",
            "title": "blog.example.com is down",
            "detail": "",
            "website_id": 5,
            "path": "/websites/5",
        }
    ],
    "/servers": [server("main", True), server("node2", False, state="stale")],
    "/security-audit": {
        "counts": {"high": 1, "medium": 2, "low": 0, "red": 1, "yellow": 0, "green": 1},
        "server": [],
        "sites": [{"website_id": 3, "light": "green"}, {"website_id": 5, "light": "red"}],
    },
    "/server/protection": {
        "installed": True,
        "running": True,
        "updates": True,
        "jails": [
            {"name": "sshd", "ips": ["192.0.2.1"]},
            {"name": "nginx", "ips": ["192.0.2.1", "192.0.2.2"]},
        ],
        "ignore": ["192.0.2.3"],
    },
    "/server/history": {
        "hours": 1,
        "points": [
            {"at": "2026-12-27 10:00:00", "net_rx": 0, "net_tx": 512},
            {"at": "2026-12-27 10:01:00", "net_rx": 1024, "net_tx": 0},
        ],
    },
    "/mail/domains": [
        {
            "id": 8,
            "domain": "example.org",
            "accounts": [
                {
                    "id": 1,
                    "address": "private-mailbox@example.org",
                    "used_bytes": 1024**3,
                    "vacation_text": "private message",
                },
                {"id": 2, "address": "other@example.org", "used_bytes": 0},
            ],
        }
    ],
    "/server/updates": {
        "checked_at": "",
        "pending": [{"name": "nginx", "from": "1", "to": "2"}],
        "reboot_required": True,
        "last_upgrade_at": "",
        "last_upgrade_ok": None,
        "busy": False,
        "ready": True,
        "reason": "",
        "last_job": None,
    },
    "/containers": [
        {
            "id": "website-3",
            "name": "Memos",
            "container": "sernuvio-svs_a",
            "image": "neosmemo/memos:stable",
            "state": "running",
            "website_id": 3,
            "domain": "shop.example.com",
            "game_server": False,
            "cpu_percent": 1.5,
            "memory_used": 64 * 1024**2,
            "memory_limit": 256 * 1024**2,
        },
        {
            "id": "container-42",
            "name": "Managed container",
            "container": "svc-42",
            "image": "example/image:1",
            "state": "running",
            "website_id": None,
            "domain": None,
            "game_server": False,
            "cpu_percent": 0,
            "memory_used": 0,
            "memory_limit": 1024**3,
        },
        {
            "id": "minecraft",
            "name": "minecraft",
            "container": "minecraft",
            "image": "java:21",
            "state": "exited",
            "website_id": None,
            "domain": None,
            "game_server": True,
            "cpu_percent": None,
            "memory_used": None,
            "memory_limit": None,
        },
    ],
    "/vms": [
        {
            "id": 7,
            "name": "test-vm",
            "type": "vm",
            "image": "debian-13",
            "cpu": 2,
            "memory_mb": 2048,
            "disk_gb": 20,
            "status": "running",
            "job": None,
            "address": "",
            "memory_used": 1024**3,
            "disk_used": 5 * 1024**3,
            "ports": [],
            "snapshots": [],
            "created_at": "2026-12-26 10:00:00",
        }
    ],
    "/steam": [
        {
            "id": 2,
            "name": "Vikings",
            "game": "valheim",
            "game_name": "Valheim",
            "status": "running",
            "installed": True,
            "address": "203.0.113.5",
            "port": 2456,
            "ports": ["2456/udp", "2457/udp"],
            "job": None,
            "memory_mb": 4096,
            "cpu": 0,
            "memory_used": 2 * 1024**3,
            "disk_used": 3 * 1024**3,
            "since": "2026-12-27T09:00:00+00:00",
            "updated": "2026-12-27T09:00:00+00:00",
            "restarts": 0,
        }
    ],
    "/wordpress": {
        "sites": [
            {
                "website_id": 5,
                "domain": "blog.example.com",
                "version": "7.0",
                "scanned_at": 1,
                "plugins": 4,
                "themes": 1,
                "core": "",
                "updates": 2,
                "inactive": 0,
                "checks": {},
                "job": None,
            }
        ]
    },
}
for _site in (3, 5):
    ANSWERS |= {
        f"/websites/{_site}/stats": {
            "traffic_days": [
                {"day": "2026-12-26", "bytes": 5, "requests": 9, "errors": 0},
                {"day": "2026-12-27", "bytes": 10, "requests": 42, "errors": 1},
            ],
            "month": {"bytes": 3 * 1024**3, "requests": 51, "errors": 1},
            "uptime": {**UPTIME, "state": "up" if _site == 3 else "down"},
        },
        f"/websites/{_site}/certificate": {
            "state": "valid",
            "domains": ["example.com"],
            "expires_at": "2027-02-01T00:00:00+00:00",
            "days_left": 35,
            "covers": True,
            "https": True,
            "busy": False,
        },
        f"/websites/{_site}/backups": {
            "busy": False,
            "schedule": "daily",
            "keep": 7,
            "backups": [
                {"id": 1, "created_at": "2026-12-26 03:00:00", "size": "1,5 GB", "exists": True},
                {"id": 2, "created_at": "2026-12-27 03:00:00", "size": "512,0 MB", "exists": True},
            ],
        },
        f"/websites/{_site}/cache": {"available": True, "enabled": False, "minutes": 10},
        f"/websites/{_site}/git": {
            "connected": True,
            "busy": False,
            "behind": 0,
            "url": "https://private-repository.example.net/repo",
            "deployed_at": "2026-12-27 03:00:00",
        },
        f"/websites/{_site}/malware": {
            "scanned_at": 1798365600,
            "running": False,
            "files": 100,
            "clamav": True,
            "findings": [{"path": "/private/malicious.php"}] if _site == 3 else [],
        },
        f"/websites/{_site}/cron": [
            {
                "id": 4,
                "name": "Nightly task",
                "target": "private-task-command",
                "enabled": 1,
                "last_status": "ok",
                "last_run_at": "2026-12-27 03:00:00",
            },
        ],
        f"/websites/{_site}/maintenance": {"enabled": False, "ips": [], "your_ip": "10.0.0.9"},
    }


class FakePanel:
    """Answers like the REST API and remembers what was asked."""

    def __init__(self, directory: Path) -> None:
        """Set up the answers."""
        self.answers = copy.deepcopy(ANSWERS)
        # Path → status and code
        self.errors: dict[str, tuple[int, str]] = {}
        self.requests: list[tuple[str, str, Any]] = []
        self.keys: set[str | None] = set()
        self.token = TOKEN
        self.directory = directory
        self.fingerprint = ""
        self.server: TestServer | None = None
        self.port: int | None = None
        # In a thread of its own: a client that refuses the certificate leaves an
        # error on this side, which is not one of the integration
        self.loop = asyncio.new_event_loop()
        self.loop.set_exception_handler(lambda loop, context: None)
        self.thread = threading.Thread(target=self.loop.run_forever)
        self.thread.start()

    @property
    def url(self) -> str:
        """Return the address."""
        return f"https://127.0.0.1:{self.port}"

    def count(self, path: str) -> int:
        """Return how often something was read."""
        return sum(1 for method, asked, _ in self.requests if (method, asked) == ("GET", path))

    def posts(self) -> list[tuple[str, Any]]:
        """Return what was changed."""
        return [(path, body) for method, path, body in self.requests if method == "POST"]

    async def _run(self, work: Coroutine[Any, Any, None]) -> None:
        """Do something in the thread of the panel."""
        await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(work, self.loop))

    async def start(self) -> None:
        """Start with a new certificate, on the same port as before."""
        await self._run(self._start())

    async def stop(self) -> None:
        """Go away."""
        await self._run(self._stop())

    def end(self) -> None:
        """End the thread."""
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join()
        self.loop.close()

    async def _start(self) -> None:
        """Start with a new certificate, on the same port as before."""
        key, certificate = self.directory / "key.pem", self.directory / "cert.pem"
        subprocess.run(  # noqa: ASYNC221
            [
                *("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"),
                *("-subj", "/CN=panel", "-keyout", key, "-out", certificate),
            ],
            check=True,
            capture_output=True,
        )
        der = ssl.PEM_cert_to_DER_cert(certificate.read_text())
        self.fingerprint = hashlib.sha256(der).hexdigest()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self.handle)
        self.server = TestServer(app, port=self.port)
        await self.server.start_server(ssl=context)
        self.port = self.server.port

    async def _stop(self) -> None:
        """Go away."""
        if self.server:
            await self.server.close()
            self.server = None

    async def handle(self, request: web.Request) -> web.Response:
        """Answer a request."""
        path = request.path.removeprefix("/api/v1")
        body = await request.json() if request.method == "POST" else None
        self.requests.append((request.method, path, body))
        self.keys.add(request.headers.get("Authorization"))

        def error(status: int, code: str) -> web.Response:
            return web.json_response(
                {"error": {"code": code, "message": f"No: {code}"}}, status=status
            )

        if path != "/info" and request.headers.get("Authorization") != f"Bearer {self.token}":
            return error(401, "unauthorized")
        if path in self.errors:
            return error(*self.errors[path])
        if request.method == "POST":
            return web.json_response({"data": {"ok": True}})
        if path == "/websites/3/screenshot":
            return web.Response(body=b"\x89PNG", content_type="image/png")
        if path not in self.answers:
            return error(404, "not_found")
        return web.json_response({"data": self.answers[path]})


@pytest.fixture(autouse=True)
def _custom_integration(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration."""


@pytest.fixture
async def panel(socket_enabled: None, tmp_path: Path) -> AsyncIterator[FakePanel]:
    """Return a running panel."""
    fake = FakePanel(tmp_path)
    await fake.start()
    yield fake
    await fake.stop()
    fake.end()


@pytest.fixture
def entry(panel: FakePanel) -> MockConfigEntry:
    """Return a panel that is set up already."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Sernuvio",
        unique_id=f"127.0.0.1:{panel.port}_1",
        data={
            CONF_URL: panel.url,
            CONF_TOKEN: TOKEN,
            CONF_FINGERPRINT: panel.fingerprint,
        },
    )


@pytest.fixture
async def loaded(hass: HomeAssistant, panel: FakePanel, entry: MockConfigEntry) -> MockConfigEntry:
    """Return a loaded entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
