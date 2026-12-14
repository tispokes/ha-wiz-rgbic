"""Maintain one cancellable color loop per configuration entry."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
import logging
import math
from typing import Any

from .connection import Connection, DeviceError, State, WriteTimeout
from .const import CONTROLS, SLOT
from .frames import check_colors, rainbow

_LOGGER = logging.getLogger(__name__)
Spawn = Callable[[Coroutine[Any, Any, None]], asyncio.Task[None]]


def normalized(changes: dict[str, float]) -> dict[str, float]:
    """Validate all inputs before applying them together."""
    result = {}
    for key, value in changes.items():
        if key not in CONTROLS:
            raise ValueError(f"Unbekannter Regler: {key}.")
        spec = CONTROLS[key]
        if type(value) not in (int, float) or not spec.minimum <= value <= spec.maximum:
            raise ValueError(f"{key}: Wert zwischen {spec.minimum} und {spec.maximum} erforderlich.")
        ticks = (value - spec.minimum) / spec.step
        if not math.isclose(round(ticks), ticks, abs_tol=1e-7):
            raise ValueError(f"{key}: Schrittweite {spec.step} erforderlich.")
        result[key] = round(value) if spec.step == 1 else round(value, 2)
    return result


class Controller:
    """Serialize user commands and wait for the previous worker before replacing it."""

    def __init__(self, link: Connection, state: State, spawn: Spawn):
        self.link = link
        self.on = state.on
        self.available = True
        self.values = {key: spec.default for key, spec in CONTROLS.items()}
        self._spawn = spawn
        self._task: asyncio.Task[None] | None = None
        self._commands = asyncio.Lock()
        self._timing_changed = asyncio.Event()
        self._closed = False
        self._listeners: set[Callable[[], None]] = set()

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def listen(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(callback)
        return lambda: self._listeners.discard(callback)

    def _publish(self) -> None:
        # Keep frame colors and phase offsets out of the Home Assistant recorder.
        for callback in tuple(self._listeners):
            try:
                callback()
            except Exception:
                _LOGGER.exception("Fehler bei der Aktualisierung einer WiZ-Entität")

    def _check_open(self) -> None:
        if self._closed:
            raise DeviceError("Die WiZ-Integration ist entladen.")

    def change(self, **changes: float) -> None:
        """Update local controls without turning on the light."""
        self._check_open()
        updates = normalized(changes)
        if all(value == self.values[key] for key, value in updates.items()):
            return
        self.values.update(updates)
        if "interval" in updates:
            self._timing_changed.set()
        self._publish()

    async def refresh(self) -> None:
        """Poll only when idle. The animation worker checks the state while running."""
        if self._closed or self.running or self._commands.locked():
            return
        async with self._commands:
            if self._closed or self.running:
                return
            previous = (self.available, self.on)
            try:
                self.on = (await self.link.read(verify=True)).on
                self.available = True
            except DeviceError as err:
                if self.available:
                    _LOGGER.warning("WiZ nicht erreichbar: %s", err)
                self.available = False
            if previous != (self.available, self.on):
                self._publish()

    async def start(self, **changes: float) -> None:
        updates = normalized(changes)
        async with self._commands:
            self._check_open()
            if self.running:
                self.change(**updates)
                return
            # Repeated start requests must never create a second writer.
            await self._cancel()
            values = self.values | updates
            try:
                await self.link.read(verify=True)
                start = asyncio.get_running_loop().time()
                await self.link.write_colors(
                    rainbow(0, self.link.count, int(values["spacing"])), activate=True
                )
            except DeviceError:
                self.available = False
                self._publish()
                raise
            self.values.update(updates)
            self.available = self.on = True
            self._task = self._spawn(self._animate(start))
            self._publish()

    async def _wait_next(self, previous: float) -> None:
        """Measure the interval between frame starts without adding network latency."""
        loop = asyncio.get_running_loop()
        while True:
            remaining = previous + self.values["interval"] - loop.time()
            if remaining <= 0:
                await asyncio.sleep(0)
                return
            self._timing_changed.clear()
            try:
                async with asyncio.timeout(remaining):
                    await self._timing_changed.wait()
            except TimeoutError:
                return

    async def _animate(self, last: float) -> None:
        phase = 0
        slot_confirmed = False
        missed = 0
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        try:
            # Let the task reference be assigned even with an eager task factory.
            await asyncio.sleep(0)
            while task is self._task and not task.cancelling():
                await self._wait_next(last)
                last = loop.time()
                state = await self.link.read()
                # Some revisions suppress CancelledError during UDP cleanup.
                if task is not self._task or task.cancelling():
                    return
                self.on = state.on
                if not state.on:
                    return  # Switched off from the app, a remote, or the official integration.
                if slot_confirmed and state.scene not in (None, SLOT):
                    return  # Do not overwrite a mode selected by an external controller.
                slot_confirmed |= state.scene == SLOT
                phase = (phase - int(self.values["speed"])) % 360
                colors = rainbow(phase, self.link.count, int(self.values["spacing"]))
                try:
                    await self.link.write_colors(colors, activate=False)
                    missed = 0
                except WriteTimeout:
                    # Skip a lost frame and continue with the current state and colors.
                    # Stop if acknowledgments repeatedly fail to arrive.
                    missed += 1
                    if missed >= 3:
                        raise
                if loop.time() - last >= self.values["interval"]:
                    last = loop.time()  # Avoid bursts of catch-up frames after network delays.
        except asyncio.CancelledError:
            raise
        except DeviceError as err:
            self.available = False
            _LOGGER.warning("WiZ-Verlauf angehalten: %s", err)
        except Exception:
            _LOGGER.exception("Unerwarteter Fehler: WiZ-Verlauf angehalten")
        finally:
            if self._task is asyncio.current_task():
                self._task = None
                self._publish()

    async def _cancel(self) -> None:
        """Call only while holding _commands. Wait for the UDP retry task as well."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def stop(self) -> None:
        """Freeze the loop without sending a packet or changing the colors."""
        async with self._commands:
            await self._cancel()
            self._publish()

    async def set_segments(self, colors: list) -> None:
        # Invalid parameters must not interrupt a running loop.
        checked = check_colors(colors, self.link.count)
        await self._replace(checked)

    async def turn_off(self) -> None:
        await self._replace(None)

    async def _replace(self, colors: tuple | None) -> None:
        async with self._commands:
            self._check_open()
            await self._cancel()
            try:
                await self.link.read(verify=True)
                if colors is None:
                    await self.link.off()
                else:
                    await self.link.write_colors(colors, activate=True)
                self.on = colors is not None
                self.available = True
            except DeviceError:
                self.available = False
                raise
            finally:
                self._publish()

    async def close(self) -> None:
        """Unload without changing the light's power state."""
        async with self._commands:
            if self._closed:
                return
            self._closed = True
            await self._cancel()
            self._listeners.clear()
            await self.link.close()
