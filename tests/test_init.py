"""Tests for setup, devices, the webhook, options and diagnostics."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.network import NoURLAvailableError
import pytest

from custom_components.zepp2hass.diagnostics import async_get_config_entry_diagnostics
from custom_components.zepp2hass.helpers import normalize_base_url

from .common import DOMAIN, WEBHOOK_ID, get_state, make_payload

INTEGRATION = Path(__file__).parent.parent / "custom_components" / DOMAIN


def _devices(hass: HomeAssistant, entry_id: str) -> tuple:
    """Return the watch and the workout device."""
    devices = {
        identifier: device
        for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id)
        for _, identifier in device.identifiers
    }
    assert set(devices) == {entry_id, f"{entry_id}_workout"}
    return devices[entry_id], devices[f"{entry_id}_workout"]


async def test_devices_and_clean_log(
    hass: HomeAssistant, setup_entry, post, caplog: pytest.LogCaptureFixture
) -> None:
    """Test the device link, and that Home Assistant has nothing to complain about."""
    entry = await setup_entry()
    assert (await post(make_payload())).status == 200

    watch, workout = _devices(hass, entry.entry_id)
    assert workout.via_device_id == watch.id
    assert watch.configuration_url == f"http://192.168.1.5:8123/api/webhook/{WEBHOOK_ID}"

    problems = [
        record.getMessage()
        for record in caplog.records
        if record.levelname in ("WARNING", "ERROR", "CRITICAL")
        and DOMAIN in record.getMessage()
        # Logged for every custom integration
        and "has not been tested by Home Assistant" not in record.getMessage()
    ]
    assert problems == []
    assert "will stop working" not in caplog.text


async def test_unique_ids_are_stable(hass: HomeAssistant, setup_entry) -> None:
    """Test that existing users keep their entities."""
    entry = await setup_entry()
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    prefix = f"{DOMAIN}_{entry.entry_id}_"
    assert {
        f"{e.domain}.{e.unique_id.removeprefix(prefix)}": e.original_name
        for e in entities
    } == json.loads((Path(__file__).parent / "entities.json").read_text())


@pytest.mark.parametrize("url", ["http://localhost:8123", None])
async def test_setup_without_usable_url(
    hass: HomeAssistant, setup_entry, post, url: str | None
) -> None:
    """Test that setup works if the URL is unknown or localhost."""
    with patch(
        "custom_components.zepp2hass.get_url",
        side_effect=None if url else NoURLAvailableError,
        return_value=url,
    ):
        entry = await setup_entry()
    assert entry.state is ConfigEntryState.LOADED
    assert _devices(hass, entry.entry_id)[0].configuration_url is None
    assert (await post(make_payload())).status == 200
    assert get_state(hass, "sensor", entry.entry_id, "battery").state == "80"


async def test_stored_invalid_base_url(hass: HomeAssistant, setup_entry) -> None:
    """Test that a bad URL stored by an older version does not stop setup."""
    entry = await setup_entry(base_url="192.168.1.9:8123")
    assert entry.state is ConfigEntryState.LOADED
    url = _devices(hass, entry.entry_id)[0].configuration_url
    assert url == f"http://192.168.1.5:8123/api/webhook/{WEBHOOK_ID}"


async def test_options_flow(hass: HomeAssistant, setup_entry) -> None:
    """Test validation of the base URL."""
    entry = await setup_entry()
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"base_url": "192.168.1.5:8123"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base_url": "invalid_base_url"}

    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"base_url": " https://ha.example.com/ "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {"base_url": "https://ha.example.com"}
    url = _devices(hass, entry.entry_id)[0].configuration_url
    assert url == f"https://ha.example.com/api/webhook/{WEBHOOK_ID}"

    # An empty value goes back to the detected URL
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"base_url": ""}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "192.168.1.5" in _devices(hass, entry.entry_id)[0].configuration_url


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://192.168.1.5:8123", "http://192.168.1.5:8123"),
        ("https://example.com/ha/", "https://example.com/ha"),
        ("http://[fd00::1]:8123", "http://[fd00::1]:8123"),
        ("homeassistant.local:8123", None),
        ("ftp://example.com", None),
        ("http://", None),
        ("http://example.com:port", None),
        ("http://exam ple.com", None),
        ("http://example.com/?a=b", None),
    ],
)
def test_normalize_base_url(value: str, expected: str | None) -> None:
    """Test base URL validation."""
    assert normalize_base_url(value) == expected


def test_translations_match() -> None:
    """Test that all translation files have the same keys."""

    def keys(node: dict) -> dict:
        return {k: keys(v) if isinstance(v, dict) else None for k, v in node.items()}

    strings, en, it = (
        json.loads((INTEGRATION / name).read_text(encoding="utf-8"))
        for name in ("strings.json", "translations/en.json", "translations/it.json")
    )
    assert strings == en
    assert keys(en) == keys(it)
    assert "invalid_base_url" in en["options"]["error"]


async def test_rate_limit(hass: HomeAssistant, setup_entry, post) -> None:
    """Test that 30 requests per 60 seconds are accepted."""
    entry = await setup_entry()
    with patch("custom_components.zepp2hass.helpers.monotonic", return_value=1000.0) as now:
        assert [(await post({"battery": {"current": 50}})).status for _ in range(30)] == [
            200
        ] * 30
        now.return_value = 1059.5
        response = await post({"battery": {"current": 10}})
        assert response.status == 429
        assert response.headers["Retry-After"] == "1"
        assert get_state(hass, "sensor", entry.entry_id, "battery").state == "50"

        now.return_value = 1060.0
        assert (await post({"battery": {"current": 40}})).status == 200
        assert get_state(hass, "sensor", entry.entry_id, "battery").state == "40"


async def test_dashboard_is_not_rate_limited(
    hass: HomeAssistant, setup_entry, hass_client_no_auth
) -> None:
    """Test that the page with the URL can always be opened."""
    await setup_entry()
    client = await hass_client_no_auth()
    for _ in range(35):
        response = await client.get(f"/api/webhook/{WEBHOOK_ID}")
        assert response.status == 200
    assert f"http://192.168.1.5:8123/api/webhook/{WEBHOOK_ID}" in await response.text()


async def test_diagnostics(hass: HomeAssistant, setup_entry, post) -> None:
    """Test that diagnostics contain no private data."""
    entry = await setup_entry()
    await post(make_payload())
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(diagnostics)
    for secret in (
        WEBHOOK_ID,
        "192.168.1.5",
        "private-name",
        "device-uuid",
        "user-uuid",
        "ble-address",
        "bt-address",
        "wifi-address",
        "1986",
    ):
        assert secret not in text
    assert diagnostics["webhook"] == {"url": "**REDACTED**"}
    assert diagnostics["coordinator"]["data"]["battery"]["current"] == 80
    assert diagnostics["coordinator"]["data"]["device"]["deviceName"] == "Amazfit Balance"
