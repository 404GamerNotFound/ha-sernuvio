"""Set up a panel in the user interface."""

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util.ssl import get_default_no_verify_context
import voluptuous as vol
from yarl import URL

from .api import (
    SernuvioAuthError,
    SernuvioCertificateError,
    SernuvioClient,
    SernuvioConnectionError,
    SernuvioError,
    async_fetch_fingerprint,
    format_fingerprint,
    normalize_url,
)
from .const import CONF_FINGERPRINT, DOMAIN

_LOGGER = logging.getLogger(__name__)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
URL_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))


class SernuvioConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for address and API key, and let the user confirm the certificate."""

    VERSION = 1

    def __init__(self) -> None:
        """Set up the flow."""
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a panel."""
        return await self._async_form("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change address or API key."""
        return await self._async_form("reconfigure", user_input, self._get_reconfigure_entry().data)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start over when the API key or the certificate is no longer accepted."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new API key."""
        return await self._async_form("reauth_confirm", user_input, self._get_reauth_entry().data)

    async def _async_form(
        self,
        step: str,
        user_input: dict[str, Any] | None,
        current: Mapping[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Show the form of a step and check what was entered."""
        current = current or {}
        errors: dict[str, str] = {}
        if user_input is not None:
            # An empty field keeps the key that is stored
            token = user_input.get(CONF_TOKEN, "").strip() or current.get(CONF_TOKEN, "")
            try:
                url = normalize_url(user_input.get(CONF_URL) or current.get(CONF_URL, ""))
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                self._data = {CONF_URL: url, CONF_TOKEN: token}
                if url == current.get(CONF_URL) and CONF_FINGERPRINT in current:
                    self._data[CONF_FINGERPRINT] = current[CONF_FINGERPRINT]
                try:
                    return await self._async_check()
                except SernuvioCertificateError:
                    try:
                        return await self._async_offer_certificate()
                    except SernuvioConnectionError:
                        errors["base"] = "cannot_connect"
                except SernuvioError as err:
                    errors["base"] = _error(err)

        token_field = vol.Optional if current else vol.Required
        fields: dict[Any, Any] = {token_field(CONF_TOKEN): TOKEN_SELECTOR}
        if step != "reauth_confirm":
            default = (user_input or {}).get(CONF_URL) or current.get(CONF_URL)
            fields = {
                vol.Required(CONF_URL, description={"suggested_value": default}): URL_SELECTOR,
                **fields,
            }
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={
                "url": current.get(CONF_URL, ""),
                "example": "https://panel.example.com:8443",
            },
        )

    async def _async_offer_certificate(self) -> ConfigFlowResult:
        """Show the fingerprint of a certificate that is not trusted."""
        self._data[CONF_FINGERPRINT] = await async_fetch_fingerprint(
            self._data[CONF_URL], get_default_no_verify_context()
        )
        return await self.async_step_certificate()

    async def async_step_certificate(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user compare the fingerprint before the API key is sent."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                return await self._async_check()
            except SernuvioCertificateError:
                errors["base"] = "certificate_changed"
            except SernuvioError as err:
                errors["base"] = _error(err)
        return self.async_show_form(
            step_id="certificate",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={
                "fingerprint": format_fingerprint(self._data[CONF_FINGERPRINT]),
                "command": "sudo sernuvio-panel-cert --fingerprint",
            },
        )

    async def _async_check(self) -> ConfigFlowResult:
        """Ask the panel who the API key belongs to, then store everything."""
        session = async_get_clientsession(self.hass)
        if self._data[CONF_URL].startswith("http://"):
            # Refused by most panels. Find out before the API key is sent unencrypted
            await SernuvioClient(session, self._data[CONF_URL], "").get("/info")
        client = SernuvioClient(
            session,
            self._data[CONF_URL],
            self._data[CONF_TOKEN],
            self._data.get(CONF_FINGERPRINT),
            self.hass.config.language,
        )
        me = await client.get("/me")
        try:
            user = int(me["id"])
        except (KeyError, TypeError, ValueError) as err:
            raise SernuvioError("This is not the API of a Sernuvio panel") from err

        url = URL(self._data[CONF_URL])
        unique_id = f"{url.host}:{url.port}_{user}"
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=self._data)
        existing = await self.async_set_unique_id(unique_id)
        if self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            if existing and existing.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            return self.async_update_reload_and_abort(entry, unique_id=unique_id, data=self._data)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=f"Sernuvio {url.host}", data=self._data)


def _error(err: SernuvioError) -> str:
    """Return the text for an error."""
    if isinstance(err, SernuvioAuthError):
        return "invalid_auth"
    if isinstance(err, SernuvioConnectionError):
        return "cannot_connect"
    if err.code == "https_required":
        return "https_required"
    _LOGGER.debug("Unexpected answer: %s", err)
    return "not_sernuvio"
