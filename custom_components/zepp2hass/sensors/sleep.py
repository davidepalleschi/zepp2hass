"""Sleep sensor for Zepp2Hass.

Provides the sleep score and detailed attributes like sleep stages and naps.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from .base import Zepp2HassSensor, ZeppSensorBase
from .definitions import SLEEP_START_SENSOR
from .formatters import format_sleep_time, to_number
from ..const import DataSection

if TYPE_CHECKING:
    from ..coordinator import ZeppDataUpdateCoordinator


def _get_info(section: dict[str, Any]) -> dict[str, Any]:
    """Return the sleep info dict, or an empty dict if missing or malformed."""
    info = section.get("info")
    return info if isinstance(info, dict) else {}


def _get_stages(section: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the sleep stage entries, skipping malformed ones."""
    stages = section.get("stage")
    if not isinstance(stages, list):
        return []
    return [stage for stage in stages if isinstance(stage, dict)]


def _get_stage_models(section: dict[str, Any]) -> dict[str, int | float]:
    """Return the mapping of stage name to model id, e.g. {"REM_STAGE": 8}."""
    stg_list = section.get("stg_list")
    if not isinstance(stg_list, dict):
        return {}
    return {
        name: model
        for name, value in stg_list.items()
        if (model := to_number(value)) is not None
    }


def _get_stage_minutes(stage: dict[str, Any]) -> int | float | None:
    """Return the length of a stage in minutes, or None if a time is invalid."""
    start = to_number(stage.get("start"))
    stop = to_number(stage.get("stop"))
    if start is None or stop is None:
        return None
    return stop - start if stop >= start else (1440 - start) + stop


class SleepStartSensor(Zepp2HassSensor):
    """Sleep start time, resolved to the last such time before sleep end."""

    def __init__(self, coordinator: ZeppDataUpdateCoordinator) -> None:
        """Initialize the sleep start sensor."""
        super().__init__(coordinator, SLEEP_START_SENSOR)

    @property
    def native_value(self) -> datetime | None:
        """Return the sleep start time."""
        info = _get_info(self._get_section(DataSection.SLEEP))
        return format_sleep_time(
            info.get("startTime"), before=format_sleep_time(info.get("endTime"))
        )


class SleepScoreSensor(ZeppSensorBase):
    """Sleep Score sensor with detailed stage attributes."""

    _SECTION = DataSection.SLEEP

    def __init__(self, coordinator: ZeppDataUpdateCoordinator) -> None:
        """Initialize the sleep score sensor."""
        super().__init__(
            coordinator=coordinator,
            key="sleep_score",
            name="Sleep Score",
            icon="mdi:sleep",
            unit="points",
        )
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        if not self._is_coordinator_ready():
            return False
        return "score" in _get_info(self._get_section(self._SECTION))

    @property
    def native_value(self) -> int | None:
        """Return the sleep score."""
        info = _get_info(self._get_section(self._SECTION))
        return self._valid_or_none(info.get("score"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes including formatted sleep stages."""
        section = self._get_section(self._SECTION)
        if not section:
            return {}
        
        attributes = {}
        
        stage_models = _get_stage_models(section)
        stages = _get_stages(section)
        naps = section.get("nap")

        if stages and stage_models:
            # Create reverse mapping: {7: "WAKE_STAGE", 8: "REM_STAGE", ...}
            model_to_name = {v: k for k, v in stage_models.items()}

            # Date the stages by the end of the sleep they belong to. The last
            # stage may stop slightly after the reported sleep end.
            sleep_end = format_sleep_time(_get_info(section).get("endTime"))
            if sleep_end is None:
                sleep_end = format_sleep_time(stages[-1].get("stop"))
            latest_stop = sleep_end + timedelta(hours=1) if sleep_end else None

            formatted_stages = []
            for stage in stages:
                model = stage.get("model")
                phase_name = model_to_name.get(
                    to_number(model), f"UNKNOWN ({model})"
                )

                stop_dt = format_sleep_time(stage.get("stop"), before=latest_stop)
                start_dt = format_sleep_time(
                    stage.get("start"), before=stop_dt or latest_stop
                )

                formatted_stages.append({
                    "phase": phase_name,
                    "start": start_dt.isoformat() if start_dt else None,
                    "stop": stop_dt.isoformat() if stop_dt else None,
                    "duration_min": _get_stage_minutes(stage),
                })

            attributes["stages"] = formatted_stages

        if naps:
            attributes["naps"] = naps
            
        return attributes


def get_sleep_stage_duration(
    section: dict[str, Any], target_stage_name: str
) -> int | float | None:
    """Calculate total minutes for a specific sleep stage name.

    Returns None if the payload does not say, and 0 if it has valid stage data
    in which the stage does not occur.
    """
    info = _get_info(section)
    key_map = {
        "REM_STAGE": ["remTime", "rem_time", "rem"],
        "LIGHT_STAGE": ["lightTime", "light_time", "light", "shallowTime"],
        "WAKE_STAGE": ["wakeTime", "wake_time", "wake", "awakeTime"],
        "DEEP_STAGE": ["deepTime", "deep_time", "deep"],
    }
    
    for key in key_map.get(target_stage_name, []):
        if (minutes := to_number(info.get(key))) is not None:
            return minutes

    # Calculate dynamically from sleep.stage and stg_list if not present in info
    target_model = _get_stage_models(section).get(target_stage_name)
    if target_model is None:
        return None

    # (is the target stage, minutes) for every stage with a known length
    durations = [
        (to_number(stage.get("model")) == target_model, minutes)
        for stage in _get_stages(section)
        if (minutes := _get_stage_minutes(stage)) is not None
    ]
    if not durations:
        return None
    return sum(minutes for is_target, minutes in durations if is_target)


class SleepStageDurationSensor(ZeppSensorBase):
    """Sensor for specific sleep stage duration (REM, Light, Wake, Deep)."""

    _SECTION = DataSection.SLEEP

    def __init__(
        self,
        coordinator: ZeppDataUpdateCoordinator,
        key: str,
        name: str,
        stage_name: str,
        icon: str,
    ) -> None:
        """Initialize sleep stage duration sensor."""
        super().__init__(
            coordinator=coordinator,
            key=key,
            name=name,
            icon=icon,
            unit="min",
        )
        self._stage_name = stage_name
        self._attr_device_class = SensorDeviceClass.DURATION
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def available(self) -> bool:
        """Return True if coordinator is ready and sleep section exists."""
        if not self._is_coordinator_ready():
            return False
        section = self._get_section(self._SECTION)
        return bool(section and ("info" in section or "stage" in section))

    @property
    def native_value(self) -> int | None:
        """Calculate and return duration in minutes."""
        section = self._get_section(self._SECTION)
        return get_sleep_stage_duration(section, self._stage_name)

