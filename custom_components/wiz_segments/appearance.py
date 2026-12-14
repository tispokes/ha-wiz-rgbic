"""Store one validated, immutable set of appearance settings per light, not per frame."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from typing import Any

from .const import DIMMERS, FIRST_MODES, FIXED_WHITE

RGB = tuple[int, int, int]


def _integer(value: Any, key: str, minimum: int, maximum: int) -> int:
    # Home Assistant's NumberSelector may return whole numbers as floats.
    if (type(value) not in (int, float) or not minimum <= value <= maximum
            or value != int(value)):
        raise ValueError(f"{key}: ganze Zahl von {minimum} bis {maximum} erforderlich.")
    return int(value)


@dataclass(frozen=True, slots=True)
class Appearance:
    """Keep two independent brightness levels and apply one non-destructive master scale."""

    first_mode: str = "white"
    first_rgb: RGB = (255, 255, 255)
    white_1: int = FIXED_WHITE[4]
    white_2: int = FIXED_WHITE[5]
    first_brightness: int = 100
    rest_brightness: int = 100
    master_brightness: int = 100

    def __post_init__(self) -> None:
        if self.first_mode not in FIRST_MODES:
            raise ValueError("Segment 1: white, rgb oder gradient angeben.")
        if (not isinstance(self.first_rgb, (list, tuple)) or len(self.first_rgb) != 3
                or any(type(v) is not int or not 0 <= v <= 255 for v in self.first_rgb)):
            raise ValueError("Segment 1 benötigt drei RGB-Ganzzahlen zwischen 0 und 255.")
        object.__setattr__(self, "first_rgb", tuple(self.first_rgb))
        for key in ("white_1", "white_2"):
            object.__setattr__(self, key, _integer(getattr(self, key), key, 0, 255))
        for key, limits in DIMMERS.items():
            value = _integer(getattr(self, key), key, int(limits.minimum), int(limits.maximum))
            object.__setattr__(self, key, value)

    @property
    def include_first(self) -> bool:
        return self.first_mode == "gradient"

    @property
    def fixed_rgb(self) -> RGB | None:
        if self.include_first:
            return None
        return self.first_rgb if self.first_mode == "rgb" else (0, 0, 0)

    @property
    def whites(self) -> tuple[int, int]:
        return (self.white_1, self.white_2) if self.first_mode == "white" else (0, 0)

    @property
    def levels(self) -> tuple[int, int]:
        """Round to whole percentages. Never scale an already dimmed frame again."""
        return ((self.first_brightness * self.master_brightness + 50) // 100,
                (self.rest_brightness * self.master_brightness + 50) // 100)

    def as_dict(self) -> dict[str, Any]:
        return {**{key: getattr(self, key) for key in APPEARANCE_KEYS},
                "first_rgb": list(self.first_rgb)}

    @classmethod
    def from_options(cls, values: Mapping | None) -> Appearance:
        """Version 1.0 entries have no appearance settings."""
        if values is None:
            return cls()
        if not isinstance(values, Mapping):
            raise ValueError("Ungültige Darstellungsoptionen.")
        return cls(**{k: values[k] for k in APPEARANCE_KEYS if k in values})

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


APPEARANCE_KEYS = tuple(field.name for field in fields(Appearance))
DEFAULT_APPEARANCE = Appearance()
