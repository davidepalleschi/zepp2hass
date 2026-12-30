"""Tests for the sensor values."""
from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from datetime import datetime
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
import pytest

from custom_components.zepp2hass.sensors.sleep import get_sleep_stage_duration

from .common import DOMAIN, get_state, make_payload

BAD_VALUES = [None, "--", "n/a", "", [], {}, [None], [[]], {"a": None}, True, -1]
BAD_VALUES += [float("nan"), float("inf"), 10**400, 1e300]


def _paths(node: Any, path: tuple = ()) -> Iterator[tuple]:
    """Yield the path of every value in a payload."""
    items = node.items() if isinstance(node, dict) else enumerate(node)
    for key, value in items:
        yield (*path, key)
        if isinstance(value, (dict, list)):
            yield from _paths(value, (*path, key))


def _states(hass: HomeAssistant) -> dict[str, str]:
    return {
        state.entity_id: state.state
        for state in hass.states.async_all(("sensor", "binary_sensor"))
    }


def _errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelname in ("ERROR", "CRITICAL")
        # Home Assistant itself turns text that is too long into unknown
        and "is longer than 255" not in record.getMessage()
    ]


async def test_values(hass: HomeAssistant, setup_entry, post) -> None:
    """Test the values of a normal payload."""
    entry = await setup_entry()
    await post(make_payload())

    def value(key: str) -> str:
        return get_state(hass, "sensor", entry.entry_id, key).state

    assert value("battery") == "80"
    assert value("body_temperature") == "36.5"
    assert value("blood_oxygen") == "97"
    assert value("pai") == "90"
    assert value("training_load") == "50"
    assert value("last_workout") == "Walking"
    assert value("workout_history") == "2"
    assert value("workout_duration") == "754"
    assert value("workout_speed") == "10.5"
    assert value("sleep_score") == "85"
    assert value("sleep_light") == "370"
    assert value("sleep_rem") == "0"
    steps = get_state(hass, "sensor", entry.entry_id, "steps")
    assert steps.state == "5000"
    assert steps.attributes["target"] == 10000


async def test_vertical_speed(
    hass: HomeAssistant, setup_entry, post, caplog: pytest.LogCaptureFixture
) -> None:
    """Test that vertical speed keeps its value and unit, without a warning."""
    entry = await setup_entry()
    await post(make_payload())
    state = get_state(hass, "sensor", entry.entry_id, "workout_vertical_speed")
    assert float(state.state) == 300
    assert state.attributes["unit_of_measurement"] == "m/h"
    assert "device_class" not in state.attributes
    assert "not a valid unit" not in caplog.text


async def test_charging_state(hass: HomeAssistant, setup_entry, post) -> None:
    """Test that charging is inferred from the battery level."""
    entry = await setup_entry()
    states = []
    for level in (50, 51, "--", 51, 50):
        await post({"battery": {"current": level}})
        states.append(
            get_state(hass, "binary_sensor", entry.entry_id, "is_charging_binary").state
        )
    assert states == ["off", "on", "unavailable", "on", "off"]


@pytest.mark.parametrize("bad", [None, "text", [], {"current": "n/a"}, {"current": None}])
async def test_bad_battery(hass: HomeAssistant, setup_entry, post, bad: Any) -> None:
    """Test that a bad battery section does not affect the rest."""
    entry = await setup_entry()
    await post({**make_payload(), "battery": bad})
    battery = get_state(hass, "sensor", entry.entry_id, "battery")
    assert battery.state in ("unknown", "unavailable")
    assert get_state(hass, "sensor", entry.entry_id, "heart_rate_last").state == "72"


async def test_bad_text_in_numeric_sensors(hass: HomeAssistant, setup_entry, post) -> None:
    """Test placeholders in numeric sensors."""
    entry = await setup_entry()
    payload = make_payload()
    payload["stress"]["current"]["value"] = "--"
    payload["heart_rate"]["last"] = "n/a"
    payload["heart_rate"]["resting"] = "58"
    await post(payload)
    assert get_state(hass, "sensor", entry.entry_id, "stress_value").state == "unknown"
    assert get_state(hass, "sensor", entry.entry_id, "heart_rate_last").state == "unknown"
    assert get_state(hass, "sensor", entry.entry_id, "heart_rate_resting").state == "58"


async def test_bad_workout_entries(hass: HomeAssistant, setup_entry, post) -> None:
    """Test that bad workouts do not hide the good ones."""
    entry = await setup_entry()
    payload = make_payload()
    payload["workout"]["history"] += [
        None,
        {"sportType": 2, "startTime": None, "duration": "long"},
    ]
    await post(payload)
    assert get_state(hass, "sensor", entry.entry_id, "last_workout").state == "Walking"
    history = get_state(hass, "sensor", entry.entry_id, "workout_history")
    assert history.state == "3"
    assert history.attributes["recent_workouts"][-1] == "Unknown - Treadmill (0 min)"


async def test_null_blood_oxygen_reading(hass: HomeAssistant, setup_entry, post) -> None:
    """Test that a null reading is skipped."""
    entry = await setup_entry()
    await post({"blood_oxygen": {"few_hours": [{"spo2": 95}, None]}})
    assert get_state(hass, "sensor", entry.entry_id, "blood_oxygen").state == "95"


@pytest.mark.parametrize("bad", BAD_VALUES, ids=lambda value: repr(value)[:12])
async def test_any_bad_value_stays_local(
    hass: HomeAssistant,
    setup_entry,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    bad: Any,
) -> None:
    """Replace each value of the payload in turn with a bad one.

    Nothing may raise, and entities of other sections must keep their state.
    """

    def full_payload() -> dict[str, Any]:
        # Explicit, because inferred charging depends on the previous update
        payload = make_payload()
        payload["battery"]["is_charging"] = False
        return payload

    freezer.move_to("2026-10-10 12:00:00+00:00")
    entry = await setup_entry()
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    coordinator.async_set_updated_data(full_payload())
    good = _states(hass)
    reads: dict[str, set[str]] = {}
    for section in full_payload():
        payload = full_payload()
        del payload[section]
        coordinator.async_set_updated_data(payload)
        now = _states(hass)
        reads[section] = {entity for entity in good if now[entity] != good[entity]}
    caplog.clear()

    for path in _paths(full_payload()):
        payload = full_payload()
        parent = payload
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = deepcopy(bad)

        coordinator.async_set_updated_data(payload)
        states = _states(hass)
        assert _errors(caplog) == [], path
        changed = {entity for entity in good if states[entity] != good[entity]}
        assert changed <= reads[path[0]], path


@pytest.mark.parametrize(
    "now",
    [
        "2026-10-10 07:05:00",
        "2026-10-10 12:00:00",
        "2026-10-10 22:45:00",
        "2026-10-10 23:00:00",
        "2026-10-10 23:59:00",
        "2026-10-11 00:30:00",
        "2026-10-11 06:00:00",
    ],
)
@pytest.mark.parametrize("past_midnight", [0, 1440])
async def test_sleep_times(
    hass: HomeAssistant,
    setup_entry,
    freezer: FrozenDateTimeFactory,
    now: str,
    past_midnight: int,
) -> None:
    """Test that a night from 23:20 to 07:00 does not depend on the current time."""
    await hass.config.async_set_time_zone("Europe/Rome")
    freezer.move_to(datetime.fromisoformat(f"{now}+02:00"))
    entry = await setup_entry()
    payload = make_payload()
    payload["sleep"]["info"]["endTime"] += past_midnight
    hass.data[DOMAIN][entry.entry_id]["coordinator"].async_set_updated_data(payload)

    start = get_state(hass, "sensor", entry.entry_id, "sleep_start").state
    end = get_state(hass, "sensor", entry.entry_id, "sleep_end").state
    assert start == "2026-10-09T21:20:00+00:00"
    assert end == "2026-10-10T05:00:00+00:00"

    score = get_state(hass, "sensor", entry.entry_id, "sleep_score")
    assert [(s["start"], s["stop"]) for s in score.attributes["stages"]] == [
        ("2026-10-09T23:20:00+02:00", "2026-10-09T23:50:00+02:00"),
        ("2026-10-09T23:50:00+02:00", "2026-10-10T01:20:00+02:00"),
        ("2026-10-10T01:20:00+02:00", "2026-10-10T07:00:00+02:00"),
    ]


def test_sleep_stage_duration() -> None:
    """Test the difference between missing data and an absent stage."""
    sleep = make_payload()["sleep"]
    assert get_sleep_stage_duration(sleep, "LIGHT_STAGE") == 370
    assert get_sleep_stage_duration(sleep, "REM_STAGE") == 0
    assert get_sleep_stage_duration({**sleep, "stage": []}, "REM_STAGE") is None
    assert get_sleep_stage_duration({**sleep, "stage": None}, "REM_STAGE") is None
    assert get_sleep_stage_duration({**sleep, "stage": [{"model": 8}]}, "REM_STAGE") is None
    assert get_sleep_stage_duration({**sleep, "stg_list": {}}, "REM_STAGE") is None
    assert get_sleep_stage_duration({}, "REM_STAGE") is None
    assert get_sleep_stage_duration({"info": {"remTime": 0}}, "REM_STAGE") == 0
