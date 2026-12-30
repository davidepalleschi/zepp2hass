"""Constants for the Zepp2Hass integration."""
from typing import Final

# Integration domain (must match manifest.json)
DOMAIN: Final[str] = "zepp2hass"



# Sensor platforms supported by this integration
PLATFORMS: Final[tuple[str, ...]] = ("sensor", "binary_sensor")

# Device information defaults
DEFAULT_MANUFACTURER: Final[str] = "Zepp"
DEFAULT_MODEL: Final[str] = "Zepp Smartwatch"
DEFAULT_DEVICE_NAME: Final[str] = "zepp_device"

# Configuration keys
CONF_BASE_URL: Final[str] = "base_url"

# Shown on the dashboard when no usable URL is known
URL_NOT_CONFIGURED: Final[str] = "CONFIGURE_URL_IN_HA_NETWORK_SETTINGS"

# Webhook rate limit per device
RATE_LIMIT_REQUESTS: Final[int] = 30
RATE_LIMIT_WINDOW: Final[int] = 60  # seconds

# Data section keys (JSON payload structure)
class DataSection:
    """Keys for top-level sections in the webhook payload."""

    DEVICE: Final[str] = "device"
    USER: Final[str] = "user"
    WORKOUT: Final[str] = "workout"
    SLEEP: Final[str] = "sleep"
    BLOOD_OXYGEN: Final[str] = "blood_oxygen"
    PAI: Final[str] = "pai"
    HEART_RATE: Final[str] = "heart_rate"
    BATTERY: Final[str] = "battery"
    STEPS: Final[str] = "steps"
    CALORIE: Final[str] = "calorie"
