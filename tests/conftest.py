"""Fixtures for the Zepp2Hass tests."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

from aiohttp import ClientResponse
import habluetooth.util
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest

from .common import DOMAIN, WEBHOOK_ID, MockConfigEntry

# The test helpers patch this function, which newer habluetooth versions lack
if not hasattr(habluetooth.util, "recover_adapter"):
    habluetooth.util.recover_adapter = None

# The test helpers bring their own custom_components package, which would be
# found first. Register the one of this repository before it is imported.
_package = ModuleType("custom_components")
_package.__path__ = [str(Path(__file__).parent.parent / "custom_components")]
sys.modules["custom_components"] = _package

type SetupFn = Callable[..., Awaitable[MockConfigEntry]]
type PostFn = Callable[[Any], Awaitable[ClientResponse]]


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Allow Home Assistant to load the integration."""


@pytest.fixture
def setup_entry(hass: HomeAssistant) -> SetupFn:
    """Return a function that sets up a config entry."""

    async def _setup(
        internal_url: str | None = "http://192.168.1.5:8123", base_url: str = ""
    ) -> MockConfigEntry:
        assert await async_setup_component(hass, "http", {})
        hass.config.internal_url = internal_url
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Watch",
            data={"name": "Watch", "webhook_id": WEBHOOK_ID},
            options={"base_url": base_url},
        )
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _setup


@pytest.fixture
def post(hass: HomeAssistant, hass_client_no_auth: Any) -> PostFn:
    """Return a function that sends a payload to the webhook."""
    client = None

    async def _post(payload: Any) -> ClientResponse:
        nonlocal client
        client = client or await hass_client_no_auth()
        response = await client.post(f"/api/webhook/{WEBHOOK_ID}", json=payload)
        await hass.async_block_till_done()
        return response

    return _post
