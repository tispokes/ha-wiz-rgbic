"""Load only local pywizlight profiles. Run file operations in the HA executor."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
import inspect
import json
import logging
from pathlib import Path
import re

from .appearance import Appearance
from .const import DEFAULT_SHA, SLOT
from .frames import make_frame, validate_write

_LOGGER = logging.getLogger(__name__)
_VENDOR = Path(__file__).parent / "_vendor"
_SHA = re.compile(r"[0-9a-f]{40}")
_DEFAULT_MANIFEST = "ffbb69528de73c66605e8234877140403a284dd88bc1f3106c9f82a616d08070"


class ProfileError(Exception):
    """The profile is missing, has changed, or exposes a different segment API."""


@dataclass(frozen=True, slots=True)
class Library:
    """Hold references to classes from a single private library revision."""

    sha: str
    label: str
    wizlight: type
    PilotBuilder: type
    PilotParser: type
    SegmentStep: type


def _metadata(sha: str) -> tuple[Path, dict]:
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise ProfileError("Ungültige Profil-ID.")
    directory = _VENDOR / f"pywizlight_{sha}"
    path = directory / "profile.json"
    if directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ProfileError(f"Profil {sha[:12]} fehlt oder ist kein lokales Profil.")
    raw = path.read_bytes()
    if sha == DEFAULT_SHA and sha256(raw).hexdigest() != _DEFAULT_MANIFEST:
        raise ProfileError("Der Prüfnachweis des mitgelieferten PR #220 wurde verändert.")
    info = json.loads(raw)
    if (
        not isinstance(info, dict) or info.get("format") != 1 or info.get("sha") != sha
        or info.get("slot") != SLOT or not isinstance(info.get("sha256"), dict)
        or not isinstance(info.get("repository"), str)
    ):
        raise ProfileError(f"Ungültiges Manifest für Profil {sha[:12]}.")
    return directory, info


def _label(info: dict) -> str:
    source = f"PR #{info['pr']}" if info.get("pr") else (info.get("ref") or "Commit")
    return f"{source} · {info['sha'][:12]} · {info['repository']}"


def list_profiles() -> dict[str, str]:
    """Read metadata only. Never import an unselected profile."""
    result = {}
    for directory in sorted(_VENDOR.glob("pywizlight_*")):
        sha = directory.name.removeprefix("pywizlight_")
        if not _SHA.fullmatch(sha):
            continue
        try:
            _, info = _metadata(sha)
            result[sha] = _label(info)
        except (ProfileError, OSError, ValueError) as err:
            _LOGGER.warning("Nicht lesbares Bibliotheksprofil: %s", err)
    return dict(sorted(result.items(), key=lambda item: (item[0] != DEFAULT_SHA, item[1])))


def _verify(directory: Path, info: dict) -> None:
    files = {f.name for f in directory.glob("*.py")} | {"LICENSE"}
    expected = info["sha256"]
    if not {"__init__.py", "segments.py", "bulb.py"} <= files or files != set(expected):
        raise ProfileError("Profil unvollständig oder fremde Module im Profilverzeichnis.")
    for name in files:
        path = directory / name
        if path.is_symlink() or not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected[name]:
            raise ProfileError(f"Profil-Prüfsumme passt nicht zu {name}.")


def load_profile(sha: str) -> Library:
    """Load the private package without importing global pywizlight or changing sys.path."""
    try:
        directory, info = _metadata(sha)
        _verify(directory, info)
        prefix = f"{__package__}._vendor.pywizlight_{sha}"
        package = import_module(prefix)
        segments = import_module(f"{prefix}.segments")
        lib = Library(sha, _label(info), package.wizlight, package.PilotBuilder,
                      package.PilotParser, segments.SegmentStep)
        for cls in (lib.wizlight, lib.PilotBuilder, lib.PilotParser, lib.SegmentStep):
            if not cls.__module__.startswith(prefix + "."):
                raise ProfileError("Die Bibliothek ist nicht unter ihrem privaten Namen geladen.")
        if not all(inspect.iscoroutinefunction(getattr(lib.wizlight, name))
                   for name in ("send", "async_close")):
            raise ProfileError("Asynchrone Methoden send oder async_close fehlen.")
        # The compatibility check builds messages without contacting a light.
        mac = "000000000000"
        inspect.signature(lib.wizlight).bind("127.0.0.1", port=38899)
        parser = lib.PilotParser({"state": True, "sceneId": SLOT})
        if parser.get_state() is not True or parser.get_scene_id() != SLOT:
            raise ProfileError("Der PilotParser kann den Lampenzustand nicht lesen.")
        probe = make_frame(lib, mac, [(255, 0, 0)] * 11, activate=True)
        if probe["params"].get("state") is not True:
            raise ProfileError("Das Profil kann das Licht nicht einschalten.")
        # Test dimming and a full RGB gradient offline when switching profiles.
        make_frame(lib, mac, [(20, 60, 100), (10, 45, 90)], activate=False,
                   appearance=Appearance(first_mode="gradient", first_brightness=0,
                                         rest_brightness=80, master_brightness=50))
        off = lib.PilotBuilder().set_pilot_message(state=False)
        off["params"]["mac"] = mac
        validate_write(off, mac, 12)
        return lib
    except ProfileError:
        raise
    except Exception as err:
        raise ProfileError(f"Profil nicht mit der Segment-API kompatibel: {err}") from err
