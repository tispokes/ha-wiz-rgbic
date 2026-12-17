"""Use one local WiZ connection per entry. All packets go through pywizlight."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re

from .appearance import DEFAULT_APPEARANCE, RGB, Appearance
from .const import PORT
from .frames import check_count, make_frame, validate_write
from .profiles import Library

# Reads may use the library's retry logic. End writes before its first
# retry, which occurs after 0.75 seconds in the bundled revision.
READ_TIMEOUT = 3.0
WRITE_TIMEOUT = 0.70


class DeviceError(Exception):
    """The light is unreachable or returned an invalid response."""


class WriteTimeout(DeviceError):
    """The frame was sent, but no acknowledgment arrived in time."""


class WrongDevice(DeviceError):
    """The IP address no longer belongs to this light."""


@dataclass(frozen=True, slots=True)
class State:
    on: bool
    scene: int | None


def _mac(value: str) -> str:
    if not isinstance(value, str):
        raise DeviceError("Keine MAC-Adresse erhalten.")
    mac = value.lower().replace(":", "").replace("-", "")
    if not re.fullmatch(r"[0-9a-f]{12}", mac) or mac in {"000000000000", "ffffffffffff"}:
        raise DeviceError("Ungültige MAC-Adresse der Lampe.")
    return mac


class Connection:
    """Use direct unicast without discovery, a push listener, or global package imports."""

    def __init__(self, lib: Library, host: str, count: int, expected_mac: str | None = None):
        self.lib = lib
        self.host = host
        self.count = check_count(count)
        self.mac = _mac(expected_mac) if expected_mac else ""
        self.model: str | None = None
        self.firmware: str | None = None
        self._closed = False
        self._seen_mac = False
        self._bulb = lib.wizlight(host, port=PORT)

    async def _reset_transport(self) -> None:
        """Drop stale UDP state. Old callbacks must not complete a later request."""
        self._seen_mac = False
        await self._bulb.async_close()
        if not self._closed:
            self._bulb = self.lib.wizlight(self.host, port=PORT)

    async def _exchange(
        self, message: dict, appearance: Appearance = DEFAULT_APPEARANCE, *,
        timeout: float | None = None,
    ) -> dict:
        method = message["method"]
        write = method == "setPilot"
        if self._closed:
            raise DeviceError("Die Verbindung wurde bereits geschlossen.")
        if write:
            if not self._seen_mac:
                raise DeviceError("Geräteidentität noch nicht bestätigt.")
            validate_write(message, self.mac, self.count, appearance)
        elif method not in ("getPilot", "getSystemConfig"):
            raise DeviceError("Unzulässiger Befehl.")
        limit = WRITE_TIMEOUT if write else READ_TIMEOUT
        if timeout is not None:
            limit = min(limit, timeout)
        try:
            async with asyncio.timeout(limit):
                response = await self._bulb.send(message)
        except TimeoutError as err:
            await self._reset_transport()
            if write:
                raise WriteTimeout("Keine Bestätigung für setPilot.") from err
            raise DeviceError(f"Zeitüberschreitung bei {method}.") from err
        except asyncio.CancelledError:
            await self._reset_transport()
            raise
        except Exception as err:
            # Each private revision defines its own exception classes. Discard
            # failed sockets too, not just those that reported a timeout.
            await self._reset_transport()
            raise DeviceError(f"{method} fehlgeschlagen: {err}") from err
        if (
            not isinstance(response, dict) or response.get("method") != method
            or "error" in response or not isinstance(response.get("result"), dict)
        ):
            raise DeviceError(f"Unerwartete Antwort auf {method}.")
        result = response["result"]
        if write and "mac" in result:
            self._identity(result)
        if result.get("success") in (False, 0):
            raise DeviceError(f"Die Lampe hat {method} abgelehnt.")
        return result

    def _identity(self, result: dict) -> None:
        if "mac" not in result:
            return
        found = _mac(result["mac"])
        if self.mac and found != self.mac:
            self._seen_mac = False
            raise WrongDevice("Abweichende MAC-Adresse. Bitte die IP-Adresse prüfen.")
        self._seen_mac = True
        self.mac = found

    async def _system(self) -> None:
        data = await self._exchange({"method": "getSystemConfig", "params": {}})
        self._identity(data)
        self.model = str(data.get("moduleName") or "WiZ RGBIC")
        self.firmware = str(data["fwVersion"]) if data.get("fwVersion") else None

    async def initialize(self) -> State:
        """Read the device state. Always use the configured segment count."""
        await self._system()
        state = await self.read()
        if not self._seen_mac:
            raise DeviceError("Die Lampe hat keine eindeutige MAC-Adresse gemeldet.")
        return state

    async def read(self, *, verify: bool = False, timeout: float | None = None) -> State:
        data = await self._exchange({"method": "getPilot", "params": {}}, timeout=timeout)
        self._identity(data)
        if (verify or not self._seen_mac) and "mac" not in data:
            self._seen_mac = False
            await self._system()
            if not self._seen_mac:
                raise DeviceError("MAC-Adresse nicht prüfbar.")
        if type(data.get("state")) not in (int, bool) or data["state"] not in (0, 1):
            raise DeviceError("Kein gültiger Schaltzustand in getPilot.")
        parsed = self.lib.PilotParser(data)
        scene = parsed.get_scene_id()
        return State(bool(parsed.get_state()), scene if type(scene) is int else None)

    async def write_colors(
        self, colors: list[RGB] | tuple[RGB, ...], *, activate: bool,
        appearance: Appearance = DEFAULT_APPEARANCE,
    ) -> None:
        frame = make_frame(self.lib, self.mac, colors, activate=activate, appearance=appearance)
        await self._exchange(frame, appearance)

    async def off(self) -> None:
        message = self.lib.PilotBuilder().set_pilot_message(state=False)
        message["params"]["mac"] = self.mac
        await self._exchange(message)

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            await self._bulb.async_close()
