"""Adding a panel, its certificate, and what happens when either changes."""

from pathlib import Path

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sernuvio.api import format_fingerprint, normalize_url
from custom_components.sernuvio.const import CONF_FINGERPRINT, DOMAIN

from .conftest import TOKEN, FakePanel


@pytest.mark.parametrize(
    ("typed", "url"),
    [
        ("panel.example.com", "https://panel.example.com:8443"),
        ("panel.example.com:9000", "https://panel.example.com:9000"),
        (" https://panel.example.com/websites?x=1 ", "https://panel.example.com"),
        ("http://10.8.0.1:8080", "http://10.8.0.1:8080"),
        ("[2001:db8::1]", "https://[2001:db8::1]:8443"),
    ],
)
def test_normalize_url(typed: str, url: str) -> None:
    """Addresses from the browser and bare names work."""
    assert normalize_url(typed) == url


@pytest.mark.parametrize("typed", ["", "ftp://a", "https://", "https://me:pw@a", "a:b:c"])
def test_normalize_url_refuses(typed: str) -> None:
    """Everything else is refused."""
    with pytest.raises(ValueError):
        normalize_url(typed)


async def start(hass: HomeAssistant, url: str, token: str = TOKEN) -> dict:
    """Fill in the first form."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_URL: url, CONF_TOKEN: token}
    )


async def test_self_signed(hass: HomeAssistant, panel: FakePanel) -> None:
    """The fingerprint is shown before the key is sent."""
    result = await start(hass, panel.url)
    assert result["step_id"] == "certificate"
    assert result["description_placeholders"]["fingerprint"] == format_fingerprint(
        panel.fingerprint
    )
    assert panel.requests == []

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Sernuvio 127.0.0.1"
    assert result["data"] == {
        CONF_URL: panel.url,
        CONF_TOKEN: TOKEN,
        CONF_FINGERPRINT: panel.fingerprint,
    }

    result = await start(hass, panel.url)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["reason"] == "already_configured"


async def test_certificate_swapped(hass: HomeAssistant, panel: FakePanel) -> None:
    """Another certificate after confirming is not accepted."""
    result = await start(hass, panel.url)
    await panel.stop()
    await panel.start()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "certificate_changed"}
    assert panel.requests == []


async def test_errors(hass: HomeAssistant, panel: FakePanel) -> None:
    """Each problem gets its own message, and one can go on afterwards."""
    result = await start(hass, "ftp://nowhere")
    assert result["errors"] == {CONF_URL: "invalid_url"}
    await panel.stop()
    result = await start(hass, panel.url)
    assert result["errors"] == {"base": "cannot_connect"}
    await panel.start()

    result = await start(hass, panel.url, "wrong")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "invalid_auth"}
    panel.token = "wrong"
    panel.answers["/me"] = ["something else"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "not_sernuvio"}


async def test_reauth_token(hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry) -> None:
    """A revoked key asks for a new one."""
    panel.token = "new"
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_TOKEN: "new"})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert loaded.data[CONF_TOKEN] == "new"
    assert loaded.state is ConfigEntryState.LOADED


async def test_reauth_certificate(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry
) -> None:
    """A renewed certificate has to be confirmed; the key may stay."""
    old = panel.fingerprint
    await panel.stop()
    await panel.start()
    panel.requests.clear()
    await loaded.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert panel.requests == []
    [flow] = hass.config_entries.flow.async_progress()
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["step_id"] == "certificate"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert loaded.data[CONF_FINGERPRINT] == panel.fingerprint != old
    assert loaded.state is ConfigEntryState.LOADED


async def test_reconfigure(
    hass: HomeAssistant, panel: FakePanel, loaded: MockConfigEntry, tmp_path: Path
) -> None:
    """The address can change without losing anything."""
    other = FakePanel(tmp_path)
    await other.start()
    try:
        flow = await loaded.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {CONF_URL: other.url}
        )
        # The certificate confirmed for the old address does not count here
        assert result["step_id"] == "certificate"
        assert other.requests == []
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
        await hass.async_block_till_done()
        assert result["reason"] == "reconfigure_successful"
        assert loaded.data == {
            CONF_URL: other.url,
            CONF_TOKEN: TOKEN,
            CONF_FINGERPRINT: other.fingerprint,
        }
        assert loaded.state is ConfigEntryState.LOADED
    finally:
        await other.stop()
        other.end()
