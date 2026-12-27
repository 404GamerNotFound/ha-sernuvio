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
    DETAIL_CONCURRENCY,
    DETAIL_INTERVALS,
    DETAIL_TIMEOUT,
    DOMAIN,
    GAME,
    LOCAL_SERVER,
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
            websites = {str(site["id"]): site for site in await self.client.get("/websites")}
        except (SernuvioAuthError, SernuvioCertificateError) as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SernuvioError as err:
            raise UpdateFailed(str(err)) from err

        await self._async_set_timezone(me.get("timezone"))
        admin = me["role"] in ("admin", "cluster_admin")
        features = me.get("features", {})
        alerts, servers, updates, containers, vms, games, wordpress, _ = await asyncio.gather(
            self._optional("/alerts"),
            self._optional("/servers", admin),
            self._optional("/server/updates", admin),
            self._optional("/containers"),
            self._optional("/vms", features.get("vms", False)),
            self._optional("/steam", features.get("steam", False)),
            self._optional("/wordpress"),
            self._async_update_details(websites),
        )

        blogs = {str(blog["website_id"]): blog for blog in (wordpress or {}).get("sites", [])}
        for key, site in websites.items():
            site["alerts"] = (
                None if alerts is None else [a for a in alerts if a["website_id"] == site["id"]]
            )
            site["wordpress"] = blogs.get(key)
            for part in DETAIL_INTERVALS:
                site[part] = self._details.get((key, part), (0, None))[1]

        return {
            PANEL: {PANEL: {"me": me, "alerts": alerts, "websites": len(websites)}},
            SERVER: _by_key(
                servers,
                _server_key,
                lambda server: {**server, "updates": updates if server["local"] else None},
            ),
            WEBSITE: websites,
            CONTAINER: _by_key(containers, lambda container: container["id"]),
            VM: _by_key(vms, lambda vm: str(vm["id"])),
            GAME: _by_key(games, lambda game: str(game["id"])),
        }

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
                    return
                except SernuvioError as err:
                    # Not part of the account's plan, or not possible for this website
                    _LOGGER.debug("Website %s, %s: %s", site, part, err)
                    value = None
                self._details[site, part] = (now, value)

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
            await self.client.post(path, body)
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
