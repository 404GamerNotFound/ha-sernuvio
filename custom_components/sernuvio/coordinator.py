"""Fetches everything the entities show, in one place."""

import asyncio
from collections.abc import Callable
from datetime import datetime, tzinfo
import logging
from typing import Any
from zoneinfo import ZoneInfoNotFoundError

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    SernuvioAuthError,
    SernuvioCertificateError,
    SernuvioClient,
    SernuvioConnectionError,
    SernuvioError,
)
from .const import (
    CONTAINER,
    CRON,
    DETAIL_CONCURRENCY,
    DETAIL_INTERVALS,
    DETAIL_TIMEOUT,
    DOMAIN,
    GAME,
    LOCAL_SERVER,
    MAIL,
    MAX_DETAILS_PER_POLL,
    PANEL,
    SERVER,
    UPDATE_INTERVAL,
    VM,
    WEBSITE,
)

_LOGGER = logging.getLogger(__name__)

type SernuvioConfigEntry = ConfigEntry[SernuvioCoordinator]
type Item = dict[str, Any]
# Kind of device, then its key. None instead of the items means that the panel
# could not tell right now, which is not the same as "there are none".
type SernuvioData = dict[str, dict[str, Item] | None]


class SernuvioCoordinator(DataUpdateCoordinator[SernuvioData]):
    """Polls one panel."""

    config_entry: SernuvioConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SernuvioConfigEntry, client: SernuvioClient
    ) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.timezone: tzinfo = dt_util.get_default_time_zone()
        # Per website and part: when it was fetched, and what came back
        self._details: dict[tuple[str, str], tuple[float, Any]] = {}
        self._audit: tuple[float, Any] = (float("-inf"), None)
        self._later: CALLBACK_TYPE | None = None

    @property
    def me(self) -> Item:
        """Return the account the API key belongs to."""
        return (self.data[PANEL] or {})[PANEL]["me"]

    @property
    def writable(self) -> bool:
        """Return whether the API key may change something."""
        return self.me["token"]["scope"] == "write"

    async def _async_update_data(self) -> SernuvioData:
        """Fetch the lists, then the details of the websites that are due."""
        try:
            me = await self.client.get("/me")
            listed = await self.client.get("/websites")
            if listed is None:
                raise UpdateFailed("Website list temporarily unavailable")
            websites = {str(site["id"]): site for site in listed}
        except (SernuvioAuthError, SernuvioCertificateError) as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SernuvioError as err:
            raise UpdateFailed(str(err)) from err

        await self._async_set_timezone(me.get("timezone"))
        admin = me["role"] in ("admin", "cluster_admin")
        features = me.get("features", {})
        (
            alerts,
            servers,
            updates,
            containers,
            vms,
            games,
            wordpress,
            audit,
            protection,
            history,
            mail,
            _,
        ) = await asyncio.gather(
            self._optional("/alerts"),
            self._optional("/servers", admin),
            self._optional("/server/updates", admin),
            self._optional("/containers"),
            self._optional("/vms", features.get("vms", False)),
            self._optional("/steam", features.get("steam", False)),
            self._optional("/wordpress"),
            self._async_audit(admin),
            self._optional("/server/protection", admin),
            self._optional("/server/history?hours=1", admin),
            self._optional("/mail/domains"),
            self._async_update_details(websites),
        )

        blogs = {str(blog["website_id"]): blog for blog in ((wordpress or {}).get("sites") or [])}
        security = {
            str(site["website_id"]): site["light"] for site in ((audit or {}).get("sites") or [])
        }
        for key, site in websites.items():
            site["alerts"] = (
                None if alerts is None else [a for a in alerts if a["website_id"] == site["id"]]
            )
            site["wordpress"] = blogs.get(key)
            site["security_light"] = security.get(key)
            for part in DETAIL_INTERVALS:
                site[part] = self._details.get((key, part), (0, None))[1]

        points = (history or {}).get("points") or []
        network = points[-1] if points else {}
        return {
            PANEL: {
                PANEL: {
                    "me": me,
                    "alerts": alerts,
                    "websites": len(websites),
                    "security_counts": (audit or {}).get("counts"),
                }
            },
            SERVER: _by_key(
                servers,
                _server_key,
                lambda server: {
                    **server,
                    "updates": updates if server["local"] else None,
                    "protection": _protection(protection) if server["local"] else None,
                    "network": network if server["local"] else None,
                },
            ),
            WEBSITE: websites,
            CONTAINER: _by_key(
                containers,
                lambda container: container["id"],
                lambda container: {**container, "admin": admin},
            ),
            VM: _by_key(vms, lambda vm: str(vm["id"])),
            GAME: _by_key(games, lambda game: str(game["id"])),
            MAIL: _by_key(mail, lambda domain: str(domain["id"]), _mail_summary),
            CRON: {
                f"{key}_{task['id']}": {**task, "website_id": site["id"]}
                for key, site in websites.items()
                for task in site["cron"] or []
            },
        }

    def item_known(self, kind: str, key: str) -> bool:
        """Keep devices and entities when their list is temporarily unavailable."""
        items = self.data.get(kind)
        if items is None or key in items:
            return True
        if kind == CRON:
            website = (self.data[WEBSITE] or {}).get(key.partition("_")[0])
            return website is not None and website["cron"] is None
        return False

    async def _async_audit(self, admin: bool) -> Any:
        """Cache the more expensive security audit for five minutes."""
        if not admin:
            self._audit = (float("-inf"), None)
            return None
        now = self.hass.loop.time()
        if now - self._audit[0] >= 300:
            self._audit = (now, await self._optional("/security-audit"))
        return self._audit[1]

    async def _optional(self, path: str, wanted: bool = True) -> Any:
        """Fetch something that the account or the panel may not offer."""
        if not wanted:
            return None
        try:
            return await self.client.get(path)
        except SernuvioError as err:
            _LOGGER.debug("%s: %s", path, err)
            return None

    async def _async_set_timezone(self, name: str | None) -> None:
        """Remember the time zone of the server; older panels do not tell."""
        if name and str(self.timezone) != name:
            try:
                zone = await dt_util.async_get_time_zone(name)
            except ZoneInfoNotFoundError, ValueError:
                zone = None
            self.timezone = zone or self.timezone

    async def _async_update_details(self, websites: dict[str, Item]) -> None:
        """Fetch what needs a request per website, the oldest first.

        Limited in number and time, so that many websites or a server that does
        not answer cannot hold up everything else. The rest follows in the next
        poll.
        """
        for gone in [key for key in self._details if key[0] not in websites]:
            del self._details[gone]

        now = self.hass.loop.time()
        due = sorted(
            (self._details.get((site, part), (float("-inf"), None))[0], site, part)
            for site in websites
            for part, interval in DETAIL_INTERVALS.items()
            if now - self._details.get((site, part), (float("-inf"), None))[0] >= interval
        )
        limit = asyncio.Semaphore(DETAIL_CONCURRENCY)

        async def fetch(site: str, part: str) -> None:
            async with limit:
                try:
                    value = await self.client.get(f"/websites/{site}/{part}")
                except SernuvioConnectionError as err:
                    _LOGGER.debug("Website %s, %s: %s", site, part, err)
                    value = None
                except SernuvioError as err:
                    # Not part of the account's plan, or not possible for this website
                    _LOGGER.debug("Website %s, %s: %s", site, part, err)
                    value = None
                self._details[site, part] = (now, _detail_summary(part, value))

        try:
            async with asyncio.timeout(DETAIL_TIMEOUT):
                await asyncio.gather(
                    *(fetch(site, part) for _, site, part in due[:MAX_DETAILS_PER_POLL])
                )
        except TimeoutError:
            _LOGGER.debug("Not all websites answered in time")

    async def async_action(
        self, path: str, body: dict[str, Any] | None = None, website: str | None = None
    ) -> None:
        """Change something, then show the result."""
        try:
            if not self.writable:
                raise SernuvioError("Read-only API key")
            result = await self.client.post(path, body)
            if isinstance(result, dict) and result.get("ok") is False:
                raise SernuvioError(str(result.get("message") or "Action failed"))
        except SernuvioError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="action_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        for part in DETAIL_INTERVALS if website else ():
            if stored := self._details.get((website, part)):
                self._details[website, part] = (float("-inf"), stored[1])
        await self.async_request_refresh()
        self._refresh_later()

    @callback
    def _refresh_later(self) -> None:
        """Look again: the panel does much of its work in the background."""

        async def refresh(_: datetime) -> None:
            self._later = None
            await self.async_request_refresh()

        self.async_cancel_later()
        self._later = async_call_later(self.hass, 15, refresh)

    @callback
    def async_cancel_later(self) -> None:
        """Forget the planned extra refresh."""
        if self._later:
            self._later()
            self._later = None


def _server_key(server: Item) -> str:
    """Return what stays the same for a server of the cluster."""
    return LOCAL_SERVER if server["local"] else str(server["address"] or server["name"])


def _by_key(
    items: list[Item] | None,
    key: Callable[[Item], str],
    change: Callable[[Item], Item] = lambda item: item,
) -> dict[str, Item] | None:
    """Index a list, keeping None."""
    return None if items is None else {key(item): change(item) for item in items}


def _detail_summary(part: str, value: Any) -> Any:
    """Keep only the fields needed by entities, not repository URLs or task commands."""
    if value is None:
        return None
    if part == "cron":
        return [
            {
                key: task[key]
                for key in ("id", "name", "enabled", "last_status", "last_run_at")
                if key in task
            }
            | {"problem": bool(task.get("problem"))}
            for task in value
        ]
    if part == "git":
        return {
            key: value[key]
            for key in ("connected", "busy", "behind", "deployed_at")
            if key in value
        }
    if part == "malware":
        return {key: value[key] for key in ("scanned_at", "running") if key in value} | {
            "findings": len(value["findings"]) if isinstance(value.get("findings"), list) else None
        }
    return value


def _mail_summary(domain: Item) -> Item:
    """Aggregate mailbox usage without retaining any mailbox addresses or messages."""
    accounts = domain.get("accounts")
    usage = [account.get("used_bytes") for account in accounts] if accounts is not None else None
    return {
        "domain": domain["domain"],
        "mailboxes": len(accounts) if accounts is not None else None,
        "used_bytes": sum(usage)
        if usage is not None and all(x is not None for x in usage)
        else None,
    }


def _protection(protection: Item | None) -> Item | None:
    """Keep blocked addresses, but not allowlists."""
    if protection is None:
        return None
    jails = protection.get("jails")
    ips = (
        sorted({ip for jail in jails for ip in jail["ips"]})
        if (
            protection.get("running") and jails is not None and all("ips" in jail for jail in jails)
        )
        else None
    )
    return {"running": protection.get("running"), "updates": protection.get("updates"), "ips": ips}
