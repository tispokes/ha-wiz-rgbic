"""Maintain one cancellable color loop per configuration entry."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, replace
import logging
import math
from typing import Any

from .appearance import DEFAULT_APPEARANCE, RGB, Appearance
from .connection import Connection, DeviceError, State, WriteTimeout, WrongDevice
from .const import CONTROLS, SLOT
from .frames import FrameError, check_colors, rainbow

_LOGGER = logging.getLogger(__name__)
Spawn = Callable[[Coroutine[Any, Any, None]], asyncio.Task[None]]


# Only repeated failures need backoff. A retry always starts with a fresh read.
_RETRY_STEPS = (1.0, 2.0, 4.0, 8.0)
_REPORT_AFTER = 3
_CONFIRM_AFTER = 0.25


def _retry_delay(failures: int, interval: float) -> float:
    """A zero result means use the next regular frame deadline, not a busy loop."""
    if failures < _REPORT_AFTER:
        return 0.0
    index = min(failures - _REPORT_AFTER, len(_RETRY_STEPS) - 1)
    return max(interval, _RETRY_STEPS[index])


@dataclass(slots=True)
class _SceneGuard:
    """Learn whether this light reports slot 256 or only a zero placeholder."""

    slot_confirmed: bool
    zero_fallback: bool = False

    def stop_signal(self, state: State, *, recheck: bool) -> str | None:
        """Classify a status report without writing to the light."""
        if not state.on:
            return "external_off"
        if state.scene == SLOT:
            self.slot_confirmed = True
        # Accept a permanent zero only if seen during normal operation before
        # any reliable slot report. Do not learn a new fallback after an outage.
        if state.scene == 0 and not self.slot_confirmed:
            if not recheck:
                self.zero_fallback = True
            if self.zero_fallback:
                return None
        if state.scene not in (None, SLOT):
            return "external_scene"
        return None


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

    def __init__(
        self, link: Connection, state: State, spawn: Spawn, *,
        appearance: Appearance = DEFAULT_APPEARANCE,
        save_appearance: Callable[[Appearance], None] | None = None,
    ):
        self.link = link
        self.on = state.on
        self.available = True
        self.values = {key: spec.default for key, spec in CONTROLS.items()}
        self.appearance = appearance
        self._save_appearance = save_appearance
        # Keep the last acknowledged base frame before fixed colors and dimming.
        # Never infer it from getPilot or replay it after a restart.
        self._last_pattern: tuple[RGB, ...] | None = None
        # Solo mode changes the current frame, not the stored group brightness.
        self._solo = False
        self._spawn = spawn
        self._task: asyncio.Task[None] | None = None
        # A stable retry or stop reason; never publish a per-frame counter.
        self.loop_reason: str | None = None
        self._commands = asyncio.Lock()
        self._timing_changed = asyncio.Event()
        self._closed = False
        self._listeners: set[Callable[[], None]] = set()

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def loop_status(self) -> str:
        """Keep the run request active while waiting for the light to recover."""
        if not self.running:
            return "idle"
        return "retrying" if self.loop_reason is not None else "running"

    @property
    def first_is_on(self) -> bool | None:
        """The string's power state alone cannot tell us whether segment 1 is on."""
        if not self.on:
            return False
        if self._last_pattern is None:
            return None
        return self.appearance.first_brightness > 0

    @property
    def first_rgb_sample(self) -> RGB | None:
        """Return a local color sample without emitting an HA state change for every frame."""
        if self._last_pattern is None:
            return None
        if self.appearance.include_first:
            return self._last_pattern[0]
        return self.appearance.fixed_rgb

    @property
    def solo(self) -> bool:
        return self._solo

    def _levels(self, appearance: Appearance) -> tuple[int, int]:
        first, rest = appearance.levels
        return first, 0 if self._solo else rest

    @property
    def effective_levels(self) -> tuple[int, int]:
        return self._levels(self.appearance)

    def _forget_pattern(self) -> None:
        self._last_pattern = None
        self._solo = False

    def listen(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(callback)
        return lambda: self._listeners.discard(callback)

    def _publish(self) -> None:
        # Publish only state and control changes, not individual animation ticks.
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

    def _accept(self, appearance: Appearance, *, save: bool = True) -> None:
        if appearance == self.appearance:
            return
        self.appearance = appearance
        if save and self._save_appearance is not None:
            self._save_appearance(appearance)

    def _observe(self, state: State) -> None:
        self.on = state.on
        self.available = True
        if not state.on or state.scene not in (None, SLOT):
            self._forget_pattern()

    def _lost(self) -> None:
        self._forget_pattern()
        self.available = False

    def _background(self, phase: int, spacing: int) -> tuple[RGB, ...]:
        # Anchor the phase at segment 2. Keep the pattern moving behind the fixed
        # first color so switching modes never shifts the other segments.
        return tuple(rainbow(phase - spacing, self.link.count, spacing, include_first=True))

    async def _paint(
        self, pattern: tuple[RGB, ...], appearance: Appearance, *, activate: bool,
        solo: bool = False,
    ) -> None:
        visible = pattern if appearance.include_first else pattern[1:]
        output = replace(appearance, rest_brightness=0) if solo else appearance
        await self.link.write_colors(visible, activate=activate, appearance=output)
        self._last_pattern = pattern
        self._solo = solo

    async def _apply_locked(self, appearance: Appearance, *, save: bool) -> None:
        if self.appearance == appearance:
            return
        old = self.appearance
        self._accept(appearance, save=save)
        try:
            # Editing an inactive color only saves the selection.
            if (old.fixed_rgb, old.whites, self._levels(old)) == (
                appearance.fixed_rgb, appearance.whites, self._levels(appearance)
            ):
                return
            # Apply changes on the next animation frame or redraw a static frame once.
            # A slider must not override an external scene or wake a light that is off.
            if not self.running and self.on and self.available and self._last_pattern is not None:
                self._observe(await self.link.read(verify=True))
                if self._last_pattern is not None:
                    await self._paint(self._last_pattern, appearance, activate=False, solo=self._solo)
        except DeviceError:
            self._lost()
            raise
        finally:
            self._publish()

    async def set_appearance(self, **changes: Any) -> None:
        """Change one or more settings together without starting the color loop."""
        async with self._commands:
            self._check_open()
            await self._apply_locked(self.appearance.updated(changes), save=True)

    async def set_white_channel(self, key: str, value: float) -> None:
        """Read the other white channel only after acquiring the lock."""
        async with self._commands:
            self._check_open()
            await self._apply_locked(self.appearance.with_white_channel(key, value), save=True)

    async def turn_on_first(self, **settings: Any) -> None:
        """Turn on the first segment or change only its brightness or color."""
        async with self._commands:
            self._check_open()
            appearance = self.appearance.first_light_on(**settings)
            if self.running:
                # Reuse the worker without changing the phase or next frame time.
                await self._apply_locked(appearance, save=True)
                return
            was_on = self.on
            try:
                self._observe(await self.link.read(verify=True))
                if self.on:
                    if self._last_pattern is None:
                        raise ValueError(
                            "Die Farben der übrigen Segmente sind unbekannt. "
                            "Bitte am Hauptlicht zuerst den Verlauf starten oder ein Standbild setzen."
                        )
                    # Reapply even an unchanged color: the loop may have paused before
                    # its next frame. Never send another power-on command for the string.
                    await self._paint(self._last_pattern, appearance, activate=False, solo=self._solo)
                elif was_on:
                    # A stale color control must not wake a light switched off elsewhere.
                    raise ValueError(
                        "Die Kette wurde zwischenzeitlich ausgeschaltet. "
                        "Zum Einschalten von Segment 1 bitte erneut tippen."
                    )
                else:
                    # Explicit start from off: no previous frame to overwrite and no animation.
                    # Send black at zero brightness for the remaining segments. In gradient
                    # mode the first segment shows the initial color, red.
                    pattern = ((255, 0, 0),) + ((0, 0, 0),) * (self.link.count - 1)
                    await self._paint(pattern, appearance, activate=True, solo=True)
                    self.on = True
                self._accept(appearance)
            except DeviceError:
                self._lost()
                raise
            finally:
                self._publish()

    async def turn_off_first(self) -> None:
        """Darken only segment 1 without stopping the loop or powering off the string."""
        async with self._commands:
            self._check_open()
            if self.running or self.first_is_on is True:
                dark = self.appearance.updated({"first_brightness": 0})
                await self._apply_locked(dark, save=True)

    async def sync_options(self, read_current: Callable[[], Appearance]) -> None:
        """Read the latest HA options after acquiring the lock. Do not write them back."""
        async with self._commands:
            if not self._closed:
                await self._apply_locked(read_current(), save=False)

    async def refresh(self) -> None:
        """Poll only when idle. The animation worker checks the state while running."""
        if self._closed or self.running or self._commands.locked():
            return
        async with self._commands:
            if self._closed or self.running:
                return
            previous = (self.available, self.on, self.first_is_on)
            try:
                self._observe(await self.link.read(verify=True))
            except DeviceError as err:
                if self.available:
                    _LOGGER.warning("WiZ nicht erreichbar: %s", err)
                self._lost()
            if previous != (self.available, self.on, self.first_is_on):
                self._publish()

    async def start(self, **changes: Any) -> None:
        updates = normalized({k: v for k, v in changes.items() if k in CONTROLS})
        style = {k: v for k, v in changes.items() if k not in CONTROLS}
        async with self._commands:
            self._check_open()
            appearance = self.appearance.updated(style)
            if self.running:
                if appearance != self.appearance or any(self.values[k] != v for k, v in updates.items()):
                    self.values.update(updates)
                    if "interval" in updates:
                        self._timing_changed.set()
                    self._accept(appearance)
                    self._publish()
                return
            await self._cancel()
            spacing = int(updates.get("spacing", self.values["spacing"]))
            # Red starts at segment 1 for a full gradient, or at 2 if segment 1 is fixed.
            phase = spacing if appearance.include_first else 0
            slot_confirmed = False
            try:
                await self.link.read(verify=True)
                start = asyncio.get_running_loop().time()
                try:
                    await self._paint(self._background(phase, spacing), appearance, activate=True)
                except WriteTimeout:
                    # The initial frame may have arrived even though its ACK did not.
                    # Never repeat the power-on command or infer segment colors.
                    self._forget_pattern()
                    state = await self.link.read(verify=True)
                    self.on = state.on
                    if not state.on or state.scene != SLOT:
                        raise
                    slot_confirmed = True
                    _LOGGER.info("Initial WiZ ACK lost; the device confirmed power and slot %s", SLOT)
            except DeviceError as err:
                self.loop_reason = "wrong_device" if isinstance(err, WrongDevice) else "start_failed"
                self._lost()
                self._publish()
                raise
            self.values.update(updates)
            self._accept(appearance)
            self.available = self.on = True
            self.loop_reason = None
            self._task = self._spawn(self._animate(start, phase, slot_confirmed=slot_confirmed))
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

    def _frame_failed(self, failures: int, state: State | None, err: Exception) -> float:
        """Record a single outage transition and choose a delay, never a retry count limit."""
        if state is None:
            reason = "read_failed"
        elif isinstance(err, WriteTimeout):
            reason = "write_timeout"
        else:
            reason = "write_failed"
        if failures == _REPORT_AFTER:
            self.loop_reason = reason
            self._lost()
            self._publish()
            _LOGGER.warning("WiZ color loop: %s; retrying automatically (%s)", reason, err)
        elif failures < _REPORT_AFTER:
            _LOGGER.debug("WiZ color loop skipped a frame: %s (%s)", reason, err)
        # Some devices accept frames but occasionally omit acknowledgments.
        # A fresh read confirming the active slot lets the loop keep its cadence.
        if state is not None and state.scene == SLOT and isinstance(err, WriteTimeout):
            return 0.0
        return _retry_delay(failures, self.values["interval"])

    async def _animate(self, last: float, phase: int, *, slot_confirmed: bool = False) -> None:
        """Run until explicitly stopped, superseded, or no longer safe to send."""
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        assert task is not None
        failures = 0
        backoff = 0.0
        pending_stop: str | None = None
        guard = _SceneGuard(slot_confirmed)

        def active() -> bool:
            # Some library versions suppress cancellation during UDP cleanup.
            return task is self._task and not self._closed and not task.cancelling()

        try:
            await asyncio.sleep(0)  # Allow eager task factories to assign self._task.
            while active():
                if pending_stop is not None:
                    await asyncio.sleep(_CONFIRM_AFTER)
                elif backoff:
                    await asyncio.sleep(backoff)
                else:
                    await self._wait_next(last)
                if not active():
                    return

                last = loop.time()
                state: State | None = None
                try:
                    # A lost routine poll should cost a frame, not several seconds.
                    # Recovery uses the full read timeout and verifies the identity.
                    recheck = bool(failures or pending_stop)
                    budget = min(0.70, max(0.25, self.values["interval"] * 0.8))
                    state = await self.link.read(verify=recheck, timeout=None if recheck else budget)
                    if not active():
                        return

                    reason = guard.stop_signal(state, recheck=recheck)
                    if reason is not None:
                        # Stop sending immediately. Confirm with a second read only;
                        # a single stale UDP response must not kill an entire run.
                        if pending_stop != reason:
                            pending_stop = reason
                            continue
                        self.on = state.on
                        self.available = True
                        self._forget_pattern()
                        self.loop_reason = reason
                        _LOGGER.info("WiZ color loop stopped: %s (scene %s)", reason, state.scene)
                        return
                    pending_stop = None

                    phase = (phase - int(self.values["speed"])) % 360
                    pattern = self._background(phase, int(self.values["spacing"]))
                    had_pattern = self._last_pattern is not None
                    await self._paint(pattern, self.appearance, activate=False)
                except WrongDevice:
                    # A new occupant of the address must never receive this loop.
                    raise
                except (DeviceError, OSError) as err:
                    if not active():
                        return
                    pending_stop = None
                    failures += 1
                    backoff = self._frame_failed(failures, state, err)
                    continue

                if not active():
                    return
                if self.loop_reason is not None:
                    _LOGGER.info("WiZ color loop recovered after %s failed frames", failures)
                failures = 0
                backoff = 0.0
                self.available = self.on = True
                self.loop_reason = None
                if not had_pattern:
                    self._publish()  # Recovery or first confirmed frame after a lost start ACK.
                if loop.time() - last >= self.values["interval"]:
                    last = loop.time()  # Never send bursts of catch-up frames.
        except asyncio.CancelledError:
            raise
        except WrongDevice as err:
            self._lost()
            self.loop_reason = "wrong_device"
            _LOGGER.error("WiZ color loop stopped: %s", err)
        except FrameError as err:
            self._forget_pattern()
            self.loop_reason = "invalid_frame"
            _LOGGER.error("WiZ color loop stopped: invalid frame (%s)", err)
        except Exception:
            self._forget_pattern()
            self.loop_reason = "unexpected_error"
            _LOGGER.exception("Unexpected error: WiZ color loop stopped")
        finally:
            if self._task is task:
                self._task = None
                self._publish()

    async def _cancel(self, reason: str = "paused") -> None:
        """Call only while holding _commands. Wait for the UDP retry task as well."""
        task, self._task = self._task, None
        if task is not None:
            self.loop_reason = reason
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def stop(self) -> None:
        """Freeze the loop without sending a packet or changing the colors."""
        async with self._commands:
            await self._cancel()
            self._publish()

    async def set_segments(self, colors: list, **changes: Any) -> None:
        async with self._commands:
            self._check_open()
            # A malformed color list must not stop a running loop.
            appearance = self.appearance.updated(changes)
            checked = check_colors(colors, self.link.count, include_first=appearance.include_first)
            # If the static list omitted the first color, use its neighbor's color
            # when the user removes the fixed override from segment 1.
            pattern = checked if appearance.include_first else (checked[0], *checked)
            await self._replace_locked(pattern, appearance)

    async def turn_off(self) -> None:
        async with self._commands:
            self._check_open()
            await self._replace_locked(None, self.appearance)

    async def _replace_locked(
        self, pattern: tuple[RGB, ...] | None, appearance: Appearance,
    ) -> None:
        await self._cancel("turned_off" if pattern is None else "static")
        try:
            await self.link.read(verify=True)
            if pattern is None:
                await self.link.off()
                self._forget_pattern()
            else:
                await self._paint(pattern, appearance, activate=True)
                self._accept(appearance)
            self.on = pattern is not None
            self.available = True
        except DeviceError:
            self._lost()
            raise
        finally:
            self._publish()

    async def close(self) -> None:
        """Unload without changing the light's power state."""
        async with self._commands:
            if self._closed:
                return
            self._closed = True
            await self._cancel("closed")
            self._forget_pattern()
            self._listeners.clear()
            await self.link.close()
