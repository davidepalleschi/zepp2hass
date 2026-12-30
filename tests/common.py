"""Shared test data and helpers."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

try:
    from pytest_homeassistant_custom_component.common import MockConfigEntry
except ImportError:  # Home Assistant development branch
    from pytest_homeassistant.common import MockConfigEntry

__all__ = ["DOMAIN", "MockConfigEntry", "WEBHOOK_ID", "get_state", "make_payload"]

DOMAIN = "zepp2hass"
WEBHOOK_ID = "secret-webhook-id"

_PAYLOAD: dict[str, Any] = {
    "record_time": "2026-10-10 08:00:00",
    "battery": {"current": 80},
    "screen": {"status": 1, "aod_mode": True, "light": 50},
    "body_temperature": {"current": {"value": 3650}},
    "stress": {"current": {"value": 30}, "last_week": [30, 31]},
    "distance": {"current": 1200},
    "heart_rate": {
        "last": 72,
        "resting": 58,
        "summary": {"maximum": {"hr_value": 140}},
    },
    "steps": {"current": 5000, "target": 10000},
    "calorie": {"current": 300, "target": 500},
    "fat_burning": {"current": 10, "target": 30},
    "stands": {"current": 5, "target": 12},
    "is_wearing": 1,
    "pai": {"week": 90, "day": 10, "last_week": [1, 2]},
    "blood_oxygen": {"few_hours": [{"spo2": 96}, {"spo2": 97}]},
    "sleep": {
        "status": 0,
        "info": {
            "score": 85,
            "startTime": 1400,
            "endTime": 420,
            "deepTime": 90,
            "totalTime": 460,
        },
        "stg_list": {
            "WAKE_STAGE": 7,
            "REM_STAGE": 8,
            "LIGHT_STAGE": 4,
            "DEEP_STAGE": 5,
        },
        "stage": [
            {"model": 4, "start": 1400, "stop": 1430},
            {"model": 5, "start": 1430, "stop": 80},
            {"model": 4, "start": 80, "stop": 420},
        ],
        "nap": [{"start": 800, "stop": 830}],
    },
    "workout": {
        "status": {"trainingLoad": 50, "vo2Max": 45, "fullRecoveryTime": 12},
        "history": [
            {"sportType": 1, "startTime": 1790000000000, "duration": 1800000},
            {"sportType": 3, "startTime": 1791000000000, "duration": 3600000},
        ],
    },
    "workout_session": {
        "speed": {"parsed": {"name": "speed", "value": "10.5"}},
        "duration": {"parsed": {"name": "duration", "value": "12:34"}},
        "vertical_speed": {"parsed": {"name": "vertical_speed", "value": "300"}},
    },
    "device": {
        "deviceName": "Amazfit Balance",
        "width": 480,
        "uuid": "device-uuid",
        "bleAddr": "ble-address",
        "btAddr": "bt-address",
        "wifiAddr": "wifi-address",
        "hasNFC": True,
    },
    "user": {
        "nickName": "private-name",
        "age": 40,
        "gender": 1,
        "birth": {"year": 1986, "month": 7, "day": 23},
        "uuid": "user-uuid",
    },
}


def make_payload() -> dict[str, Any]:
    """Return a fresh copy of a complete payload."""
    return deepcopy(_PAYLOAD)


def get_state(hass: HomeAssistant, platform: str, entry_id: str, key: str) -> State:
    """Return the state of the entity with the given key."""
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{DOMAIN}_{entry_id}_{key}"
    )
    assert entity_id, f"no {platform} entity for {key}"
    state = hass.states.get(entity_id)
    assert state
    return state
