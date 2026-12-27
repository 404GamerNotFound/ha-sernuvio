"""Client for the REST API of a Sernuvio panel."""

import asyncio
from collections.abc import Mapping
import hashlib
import ssl
from typing import Any

import aiohttp
from homeassistant.util.json import json_loads
from yarl import URL

from .const import DEFAULT_PORT

REQUEST_TIMEOUT = 30
# Starting a container answers only once it runs
ACTION_TIMEOUT = 130


class SernuvioError(Exception):
    """The panel refused a request or answered something unexpected."""

    def __init__(self, message: str, status: int = 0, code: str = "") -> None:
        """Keep the status and error code of the answer."""
        super().__init__(message)
        self.status = status
        self.code = code


class SernuvioAuthError(SernuvioError):
    """The API key is missing, wrong or expired."""


class SernuvioConnectionError(SernuvioError):
    """The panel cannot be reached."""


class SernuvioCertificateError(SernuvioConnectionError):
    """The certificate is not trusted, or not the one confirmed earlier."""


def normalize_url(value: str) -> str:
    """Turn what the user typed into the base address of the panel.

    A bare host name gets HTTPS and the default port of the panel. Paths are
    dropped, so an address copied from the browser works.
    """
    value = value.strip()
    if bare := "://" not in value:
        value = f"https://{value}"
    url = URL(value)
    if url.scheme not in ("http", "https") or not url.host or url.user or url.password:
        raise ValueError("Not the address of a panel")
    if bare and url.explicit_port is None:
        url = url.with_port(DEFAULT_PORT)
    return str(url.origin())


def format_fingerprint(fingerprint: str) -> str:
    """Write a fingerprint the way the panel shows it."""
    value = fingerprint.upper()
    return ":".join(value[i : i + 2] for i in range(0, len(value), 2))


async def async_fetch_fingerprint(url: str, context: ssl.SSLContext) -> str:
    """Read the SHA-256 fingerprint of the certificate the panel shows.

    Nothing but the TLS handshake is sent, so the API key stays private.
    """
    target = URL(url)
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT):
            _, writer = await asyncio.open_connection(
                target.host, target.port, ssl=context, server_hostname=target.host
            )
            try:
                certificate = writer.get_extra_info("ssl_object").getpeercert(True)
            finally:
                writer.close()
    except (OSError, TimeoutError) as err:
        raise SernuvioConnectionError(str(err)) from err
    return hashlib.sha256(certificate).hexdigest()


class SernuvioClient:
    """Speaks to one panel with one API key."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        token: str,
        fingerprint: str | None = None,
        language: str = "en",
    ) -> None:
        """Set up the client.

        With a fingerprint, exactly that certificate is accepted. Without one,
        the certificate has to be trusted like in a browser.
        """
        self.url = url
        self._session = session
        self._ssl: aiohttp.Fingerprint | bool = (
            aiohttp.Fingerprint(bytes.fromhex(fingerprint)) if fingerprint else True
        )
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept-Language": language,
        }

    async def _request(
        self, method: str, path: str, body: Mapping[str, Any] | None, seconds: int
    ) -> tuple[str, bytes]:
        """Send a request and return content type and body of a good answer."""
        try:
            async with self._session.request(
                method,
                f"{self.url}/api/v1{path}",
                json=body,
                headers=self._headers,
                ssl=self._ssl,
                # The key must never follow a redirect to another host
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=seconds),
            ) as response:
                raw = await response.read()
                if response.status == 200:
                    return response.content_type, raw
                try:
                    error = json_loads(raw)["error"]
                    code, message = str(error["code"]), str(error["message"])
                except ValueError, KeyError, TypeError:
                    code, message = "", f"HTTP {response.status}"
        except (
            aiohttp.ClientConnectorCertificateError,
            aiohttp.ServerFingerprintMismatch,
        ) as err:
            raise SernuvioCertificateError(str(err)) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SernuvioConnectionError(str(err) or type(err).__name__) from err

        if response.status == 401:
            raise SernuvioAuthError(message, 401, code)
        raise SernuvioError(message, response.status, code)

    async def _json(
        self, method: str, path: str, body: Mapping[str, Any] | None, seconds: int
    ) -> Any:
        """Send a request and return the data of the answer."""
        _, raw = await self._request(method, path, body, seconds)
        try:
            return json_loads(raw)["data"]
        except (ValueError, KeyError, TypeError) as err:
            raise SernuvioError("This is not the API of a Sernuvio panel") from err

    async def get(self, path: str) -> Any:
        """Read something."""
        return await self._json("GET", path, None, REQUEST_TIMEOUT)

    async def post(self, path: str, body: Mapping[str, Any] | None = None) -> Any:
        """Change something."""
        return await self._json("POST", path, body or {}, ACTION_TIMEOUT)

    async def image(self, path: str) -> bytes:
        """Read a picture."""
        content_type, raw = await self._request("GET", path, None, REQUEST_TIMEOUT)
        if content_type != "image/png":
            raise SernuvioError("The panel did not send a picture")
        return raw
