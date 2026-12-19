"""Generate gradients and adapt the library's messages for WiZ Fairy Lights."""

from __future__ import annotations

import colorsys
from typing import TYPE_CHECKING, Any

from .appearance import DEFAULT_APPEARANCE, RGB, Appearance
from .const import MAX_COUNT, MIN_COUNT, SLOT

if TYPE_CHECKING:
    from .profiles import Library

_BLACK: RGB = (0, 0, 0)


class FrameError(ValueError):
    """A library profile produced an unexpected packet that must not be sent."""


def check_count(count: int) -> int:
    if type(count) is not int or not MIN_COUNT <= count <= MAX_COUNT:
        raise ValueError(f"{MIN_COUNT} bis {MAX_COUNT} Segmente erforderlich.")
    return count


def check_colors(colors: Any, count: int, *, include_first: bool = False) -> tuple[RGB, ...]:
    """Require N-1 RGB triplets if segment 1 is fixed, otherwise N. Never round silently."""
    check_count(count)
    first = 1 if include_first else 2
    expected = count + 1 - first
    if not isinstance(colors, (tuple, list)) or len(colors) != expected:
        raise ValueError(f"Genau {expected} RGB-Tripel für Segment {first} bis {count} angeben.")
    normalized = []
    for index, rgb in enumerate(colors, start=first):
        if (
            not isinstance(rgb, (list, tuple)) or len(rgb) != 3
            or any(type(c) is not int or not 0 <= c <= 255 for c in rgb)
        ):
            raise ValueError(f"Segment {index}: drei ganze Zahlen zwischen 0 und 255 angeben.")
        normalized.append(tuple(rgb))
    return tuple(normalized)


def rainbow(offset: int, count: int, spacing: int, *, include_first: bool = False) -> list[RGB]:
    """Decrease the phase to move colors toward higher segment numbers."""
    colors: list[RGB] = []
    size = check_count(count) if include_first else check_count(count) - 1
    for index in range(size):
        hue = ((offset + index * spacing) % 360) / 360
        red, green, blue = colorsys.hsv_to_rgb(hue, 1, 1)
        colors.append((round(red * 255), round(green * 255), round(blue * 255)))
    return colors


def make_frame(
    lib: Library, mac: str, colors: list[RGB] | tuple[RGB, ...], *, activate: bool,
    appearance: Appearance = DEFAULT_APPEARANCE,
) -> dict[str, Any]:
    """Build a separate SegmentStep with brightness for every segment, even for matching colors."""
    count = len(colors) if appearance.include_first else len(colors) + 1
    rgb = check_colors(colors, count, include_first=appearance.include_first)
    fixed = appearance.fixed_rgb
    if fixed is not None:
        rgb = (fixed, *rgb)
    first, rest = appearance.levels
    # A zero output level must carry no residual color. Mask the wire copy only:
    # the controller still needs the original pattern and settings on restore.
    if first == 0:
        rgb = (_BLACK, *rgb[1:])
    if rest == 0:
        rgb = (rgb[0],) + (_BLACK,) * (count - 1)
    steps = [lib.SegmentStep(rgb=color, width=1, brightness=rest if index else first)
             for index, color in enumerate(rgb)]
    message = lib.PilotBuilder(segments=steps).set_pilot_message(state=True)
    try:
        params = message["params"]
        params["sceneId"] = SLOT
        params["mac"] = mac
        # The RGB API leaves out only the two white channels.
        if first > 0 and appearance.first_mode in ("white", "rgbww"):
            step = params["elm"]["steps"][0]
            step[4], step[5] = appearance.whites
        if not activate:
            params.pop("state", None)
    except (IndexError, KeyError, TypeError, AttributeError) as exc:
        raise FrameError("Das Profil erzeugt keine kompatiblen Segmentdaten.") from exc
    validate_write(message, mac, count, appearance)
    if tuple(tuple(row[1:4]) for row in params["elm"]["steps"]) != rgb:
        raise FrameError("Unpassende Reihenfolge der RGB-Kanäle.")
    return message


def validate_write(
    message: dict, mac: str, count: int, appearance: Appearance = DEFAULT_APPEARANCE,
) -> None:
    """Allow only a power-off command or verified segment data in slot 256 before sending."""
    if set(message) != {"method", "params"} or message["method"] != "setPilot":
        raise FrameError("Nur setPilot ist als Schreibbefehl zugelassen.")
    params = message["params"]
    if not isinstance(params, dict) or params.get("mac") != mac:
        raise FrameError("Falsches Ziel.")
    if set(params) == {"mac", "state"} and params["state"] is False:
        return
    if (
        set(params) not in ({"sceneId", "mac", "elm"}, {"sceneId", "mac", "elm", "state"})
        or params["sceneId"] != SLOT or type(params["sceneId"]) is not int
        or ("state" in params and params["state"] is not True)
    ):
        raise FrameError("Es ist nur der feste Segmentmodus in Slot 256 erlaubt.")
    elm = params["elm"]
    if (
        not isinstance(elm, dict) or set(elm) != {"modifier", "support", "steps"}
        or type(elm["modifier"]) is not int or elm["modifier"] != 100
        or type(elm["support"]) is not int or elm["support"] != 17
        or not isinstance(elm["steps"], list) or len(elm["steps"]) != check_count(count)
    ):
        raise FrameError("Ungültiges elm-Format oder falsche Anzahl Schritte.")
    first, rest = appearance.levels
    for index, row in enumerate(elm["steps"]):
        level = first if index == 0 else rest
        white = appearance.whites if index == 0 and level > 0 else (0, 0)
        expected_rgb = appearance.fixed_rgb if index == 0 else None
        if level == 0:
            expected_rgb = _BLACK
        if (
            not isinstance(row, list) or len(row) != 13
            or any(type(v) is not int or not 0 <= v <= 255 for v in row)
            or row[0] != 0 or row[4:] != [*white, 0, level, 0, 0, 0, 0, 1]
            or (expected_rgb is not None and tuple(row[1:4]) != expected_rgb)
        ):
            raise FrameError(f"Ungültiger 13-Werte-Vektor für Segment {index + 1}.")
