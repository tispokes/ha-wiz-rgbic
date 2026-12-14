"""Generate gradients and adapt only the fields required by WiZ Fairy Lights."""

from __future__ import annotations

import colorsys
from typing import TYPE_CHECKING, Any

from .const import FIXED_WHITE, MAX_COUNT, MIN_COUNT, SLOT

if TYPE_CHECKING:
    from .profiles import Library

RGB = tuple[int, int, int]


class FrameError(ValueError):
    """A library profile produced an unexpected packet that must not be sent."""


def check_count(count: int) -> int:
    if type(count) is not int or not MIN_COUNT <= count <= MAX_COUNT:
        raise ValueError(f"{MIN_COUNT} bis {MAX_COUNT} Segmente erforderlich.")
    return count


def check_colors(colors: Any, count: int) -> tuple[RGB, ...]:
    """Require one RGB triplet per segment from 2 through N. Never round silently."""
    check_count(count)
    if not isinstance(colors, (tuple, list)) or len(colors) != count - 1:
        raise ValueError(f"Genau {count - 1} RGB-Tripel für Segment 2 bis {count} angeben.")
    normalized = []
    for index, rgb in enumerate(colors, start=2):
        if (
            not isinstance(rgb, (list, tuple)) or len(rgb) != 3
            or any(type(c) is not int or not 0 <= c <= 255 for c in rgb)
        ):
            raise ValueError(f"Segment {index}: drei ganze Zahlen zwischen 0 und 255 angeben.")
        normalized.append(tuple(rgb))
    return tuple(normalized)


def rainbow(offset: int, count: int, spacing: int) -> list[RGB]:
    """Decrease the phase to move red toward the last segment, as in the reference loop."""
    colors: list[RGB] = []
    for index in range(check_count(count) - 1):
        hue = ((offset + index * spacing) % 360) / 360
        red, green, blue = colorsys.hsv_to_rgb(hue, 1, 1)
        colors.append((round(red * 255), round(green * 255), round(blue * 255)))
    return colors


def make_frame(
    lib: Library, mac: str, colors: list[RGB] | tuple[RGB, ...], *, activate: bool
) -> dict[str, Any]:
    """Use one SegmentStep per segment, even when adjacent colors match."""
    rgb = check_colors(colors, len(colors) + 1)
    steps = [lib.SegmentStep(rgb=(0, 0, 0), width=1, brightness=100)]
    steps.extend(lib.SegmentStep(rgb=color, width=1, brightness=100) for color in rgb)
    message = lib.PilotBuilder(segments=steps).set_pilot_message(state=True)
    try:
        params = message["params"]
        params["sceneId"] = SLOT
        params["mac"] = mac
        # The library's RGB API does not expose the two calibrated white channels.
        params["elm"]["steps"][0] = list(FIXED_WHITE)
        if not activate:
            # Subsequent frames must not switch the light back on.
            params.pop("state", None)
    except (IndexError, KeyError, TypeError, AttributeError) as exc:
        raise FrameError("Das Profil erzeugt keine kompatiblen Segmentdaten.") from exc
    validate_write(message, mac, len(steps))
    if [tuple(row[1:4]) for row in params["elm"]["steps"][1:]] != list(rgb):
        raise FrameError("Unpassende Reihenfolge der RGB-Kanäle.")
    return message


def validate_write(message: dict, mac: str, count: int) -> None:
    """Before sending, allow only a power-off command or the expected segment data."""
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
        or elm["modifier"] != 100 or elm["support"] != 17
        or not isinstance(elm["steps"], list) or len(elm["steps"]) != check_count(count)
    ):
        raise FrameError("Ungültiges elm-Format oder falsche Anzahl Schritte.")
    for index, row in enumerate(elm["steps"]):
        if (
            not isinstance(row, list) or len(row) != 13
            or any(type(v) is not int or not 0 <= v <= 255 for v in row)
            or (index == 0 and tuple(row) != FIXED_WHITE)
            or (index and (row[0] != 0 or row[4:] != [0, 0, 0, 100, 0, 0, 0, 0, 1]))
        ):
            raise FrameError(f"Ungültiger 13-Werte-Vektor für Segment {index + 1}.")
