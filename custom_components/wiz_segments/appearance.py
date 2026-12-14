"""Store one validated, immutable set of appearance settings per light, not per frame."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any

from .const import (
    DIMMERS, FIRST_MODES, FIXED_WHITE, MAX_KELVIN, MIN_KELVIN, WHITE_CHANNELS, WHITE_ORDERS,
)

RGB = tuple[int, int, int]
RGBWW = tuple[int, int, int, int, int]


def _integer(value: Any, key: str, minimum: int, maximum: int) -> int:
    # Home Assistant's NumberSelector may return whole numbers as floats.
    if (type(value) not in (int, float) or not minimum <= value <= maximum
            or value != int(value)):
        raise ValueError(f"{key}: ganze Zahl von {minimum} bis {maximum} erforderlich.")
    return int(value)


def _check_channels(channels: Any, count: int) -> None:
    if (not isinstance(channels, (tuple, list)) or len(channels) != count
            or any(type(v) is not int or not 0 <= v <= 255 for v in channels)):
        raise ValueError(f"Segment 1: {count} ganze Farbwerte von 0 bis 255 erforderlich.")


def brightness_pct(value: int) -> int:
    """Convert HA brightness (1 to 255) to positive whole percentages. Zero means off."""
    if type(value) is not int or not 1 <= value <= 255:
        raise ValueError("HA-Helligkeit muss zwischen 1 und 255 liegen.")
    return max(1, (value * 100 + 127) // 255)


def _mix(kelvin: int) -> tuple[int, int]:
    """Estimate the mix in HA order (cold, warm). Keep brightness separate."""
    cold = round(255 * (kelvin - MIN_KELVIN) / (MAX_KELVIN - MIN_KELVIN))
    return cold, 255 - cold


@dataclass(frozen=True, slots=True)
class Appearance:
    """Store white values in WiZ order even when the channel mapping changes."""

    first_mode: str = "white"
    first_rgb: RGB = (255, 255, 255)
    white_1: int = FIXED_WHITE[4]
    white_2: int = FIXED_WHITE[5]
    first_brightness: int = 100
    rest_brightness: int = 100
    master_brightness: int = 100
    white_order: str = WHITE_ORDERS[0]
    # Older entries may lack both of these internal values.
    last_first_brightness: int = 100
    requested_kelvin: int | None = None

    def __post_init__(self) -> None:
        if self.first_mode not in FIRST_MODES:
            raise ValueError("Segment 1: white, rgb, gradient oder rgbww angeben.")
        if self.white_order not in WHITE_ORDERS:
            raise ValueError("Weißkanäle: warm_cold oder cold_warm angeben.")
        _check_channels(self.first_rgb, 3)
        object.__setattr__(self, "first_rgb", tuple(self.first_rgb))
        for key in ("white_1", "white_2"):
            object.__setattr__(self, key, _integer(getattr(self, key), key, 0, 255))
        for key, limits in DIMMERS.items():
            value = _integer(getattr(self, key), key, int(limits.minimum), int(limits.maximum))
            object.__setattr__(self, key, value)
        last = _integer(self.last_first_brightness, "last_first_brightness", 1, 100)
        object.__setattr__(self, "last_first_brightness", self.first_brightness or last)
        if self.requested_kelvin is not None:
            # Keep the exact slider position despite 8-bit rounding, but never
            # report a stale temperature after the channel order changes.
            k = _integer(self.requested_kelvin, "color_temp_kelvin", MIN_KELVIN, MAX_KELVIN)
            raw = self._reorder(*_mix(k))
            matching = raw == (self.white_1, self.white_2)
            object.__setattr__(self, "requested_kelvin", k if matching else None)

    @property
    def include_first(self) -> bool:
        return self.first_mode == "gradient"

    @property
    def fixed_rgb(self) -> RGB | None:
        if self.include_first:
            return None
        return self.first_rgb if self.first_mode in ("rgb", "rgbww") else (0, 0, 0)

    @property
    def whites(self) -> tuple[int, int]:
        """Return the active white channels in WiZ order before dimming."""
        if self.first_mode in ("white", "rgbww"):
            return self.white_1, self.white_2
        return 0, 0

    def _reorder(self, a: int, b: int) -> tuple[int, int]:
        """Map HA (cold, warm) to WiZ (indices 4, 5) and back with the same operation."""
        return (b, a) if self.white_order == "warm_cold" else (a, b)

    @property
    def ha_whites(self) -> tuple[int, int]:
        return self._reorder(*self.whites)

    @property
    def cold_white(self) -> int:
        return self.ha_whites[0]

    @property
    def warm_white(self) -> int:
        return self.ha_whites[1]

    @property
    def color_temp_kelvin(self) -> int | None:
        cold, warm = self.ha_whites
        if self.first_mode != "white" or cold + warm == 0:
            return None
        return self.requested_kelvin or (
            MIN_KELVIN + round((MAX_KELVIN - MIN_KELVIN) * cold / (cold + warm))
        )

    @property
    def levels(self) -> tuple[int, int]:
        """Round to whole percentages. Never scale an already dimmed frame again."""
        return ((self.first_brightness * self.master_brightness + 50) // 100,
                (self.rest_brightness * self.master_brightness + 50) // 100)

    def with_white_channel(self, key: str, value: float) -> Appearance:
        """Change one active channel without enabling previously hidden colors."""
        if key not in WHITE_CHANNELS:
            raise ValueError("Unbekannter Weißkanal.")
        level = _integer(value, key, 0, 255)
        if getattr(self, key) == level:
            return self
        cold, warm = self.ha_whites
        if key == "warm_white":
            warm = level
        else:
            cold = level
        first, second = self._reorder(cold, warm)
        # Mix white into an RGB color. From a gradient, switch directly to white.
        mode = "rgbww" if self.first_mode in ("rgb", "rgbww") else "white"
        return replace(self, first_mode=mode, white_1=first, white_2=second, requested_kelvin=None)

    def first_light_on(
        self, *, brightness: int | None = None, rgb_color: RGB | None = None,
        rgbww_color: RGBWW | None = None, color_temp_kelvin: int | None = None,
    ) -> Appearance:
        """Apply one atomic HA light command. Brightness alone does not change the mode."""
        if sum(x is not None for x in (rgb_color, rgbww_color, color_temp_kelvin)) > 1:
            raise ValueError("Nur eine Farbangabe je Lichtbefehl verwenden.")
        level = self.last_first_brightness if brightness is None else brightness_pct(brightness)
        updates: dict[str, Any] = {"first_brightness": level}
        if rgb_color is not None:
            updates.update(first_mode="rgb", first_rgb=rgb_color)
        elif rgbww_color is not None:
            _check_channels(rgbww_color, 5)
            first, second = self._reorder(rgbww_color[3], rgbww_color[4])
            updates.update(first_mode="rgbww", first_rgb=rgbww_color[:3],
                           white_1=first, white_2=second, requested_kelvin=None)
        elif color_temp_kelvin is not None:
            k = _integer(color_temp_kelvin, "color_temp_kelvin", MIN_KELVIN, MAX_KELVIN)
            first, second = self._reorder(*_mix(k))
            updates.update(first_mode="white", white_1=first, white_2=second, requested_kelvin=k)
        return replace(self, **updates)

    def as_dict(self) -> dict[str, Any]:
        return {**{key: getattr(self, key) for key in _STORED_KEYS},
                "first_rgb": list(self.first_rgb)}

    @classmethod
    def from_options(cls, values: Mapping | None) -> Appearance:
        """Use defaults for 1.0 entries and preserve raw channels and brightness from 1.1."""
        if values is None:
            return cls()
        if not isinstance(values, Mapping):
            raise ValueError("Ungültige Darstellungsoptionen.")
        return cls(**{k: values[k] for k in _STORED_KEYS if k in values})

    def updated(self, changes: Mapping[str, Any]) -> Appearance:
        if not changes:
            return self
        data = dict(changes)
        unknown = data.keys() - set(APPEARANCE_KEYS)
        if unknown:
            raise ValueError(f"Unbekannte Darstellungsoption: {', '.join(sorted(unknown))}.")
        if "first_mode" not in data:
            if "first_rgb" in data:
                data["first_mode"] = "rgb"
            elif "white_1" in data or "white_2" in data:
                data["first_mode"] = "white"
        return replace(self, **data)


_STORED_KEYS = tuple(field.name for field in fields(Appearance))
APPEARANCE_KEYS = tuple(k for k in _STORED_KEYS if k not in ("last_first_brightness", "requested_kelvin"))
DEFAULT_APPEARANCE = Appearance()
