"""Shared constants for local WiZ segment control."""

from dataclasses import dataclass

DOMAIN = "wiz_segments"
DEFAULT_SHA = "e28c34b2e2ee9b625c1d6384d45030c124c5a1f1"
PORT = 38899
CONF_COUNT = "segment_count"
CONF_PROFILE = "profile"
DEFAULT_COUNT = 8
MIN_COUNT = 2
MAX_COUNT = 12
SLOT = 256
FIXED_WHITE = (0, 0, 0, 0, 255, 10, 0, 100, 0, 0, 0, 0, 1)
EFFECT_LOOP = "colorloop"
EFFECT_NONE = "off"
IDLE_POLL_SECONDS = 15


@dataclass(frozen=True, slots=True)
class Control:
    """Ranges for the live controls."""

    default: float
    minimum: float
    maximum: float
    step: float
    unit: str | None
    icon: str


CONTROLS = {
    "speed": Control(10, 1, 60, 1, "\u00b0", "mdi:rotate-right"),
    "spacing": Control(15, 1, 120, 1, "\u00b0", "mdi:palette"),
    "interval": Control(0.5, 0.25, 5, 0.05, "s", "mdi:timer-outline"),
}

CONF_APPEARANCE = "appearance"
FIRST_MODES = ("white", "rgb", "gradient", "rgbww")
# The physical order of WiZ indices 4 and 5 is unconfirmed and can be reversed.
WHITE_ORDERS = ("warm_cold", "cold_warm")
# These are slider endpoints, not measured LED color temperatures.
MIN_KELVIN = 2200
MAX_KELVIN = 6500
DIMMERS = {
    "first_brightness": Control(100, 0, 100, 1, "%", "mdi:numeric-1-circle-outline"),
    "rest_brightness": Control(100, 0, 100, 1, "%", "mdi:string-lights"),
    "master_brightness": Control(100, 1, 100, 1, "%", "mdi:brightness-6"),
}
WHITE_CHANNELS = {
    "warm_white": Control(FIXED_WHITE[4], 0, 255, 1, None, "mdi:weather-sunset"),
    "cold_white": Control(FIXED_WHITE[5], 0, 255, 1, None, "mdi:snowflake"),
}
