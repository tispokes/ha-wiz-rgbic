"""Expose an additional light entity with a local color loop."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
from typing import Any

from homeassistant.components.light import ColorMode, LightEntity, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .connection import DeviceError
from .const import EFFECT_LOOP, EFFECT_NONE, IDLE_POLL_SECONDS, SLOT
from .controller import Controller
from .device import device_info
from .frames import FrameError

PARALLEL_UPDATES = 0
SCAN_INTERVAL = timedelta(seconds=IDLE_POLL_SECONDS)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([SegmentsLight(entry.runtime_data)])


class SegmentsLight(LightEntity):
    """Control power and effects without pretending to read segment colors back."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:string-lights"
    _attr_should_poll = True
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = [EFFECT_LOOP, EFFECT_NONE]

    def __init__(self, controller: Controller) -> None:
        self._controller = controller
        device = controller.link
        self._attr_unique_id = f"{device.mac}_segments"
        self._attr_device_info = device_info(controller)
        self._attr_extra_state_attributes = {
            "segment_count": device.count,
            "slot": SLOT,
            "pywizlight_profile": device.lib.label,
            "pywizlight_commit": device.lib.sha,
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._unlisten = self._controller.listen(self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        self._unlisten()
        await self._controller.stop()
        await super().async_will_remove_from_hass()

    @property
    def available(self) -> bool:
        return self._controller.available

    @property
    def is_on(self) -> bool:
        return self._controller.on

    @property
    def effect(self) -> str:
        return EFFECT_LOOP if self._controller.running else EFFECT_NONE

    async def async_update(self) -> None:
        await self._controller.refresh()

    @staticmethod
    async def _run(command: Awaitable[None]) -> None:
        try:
            await command
        except (DeviceError, FrameError) as err:
            raise HomeAssistantError(str(err)) from err
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect = kwargs.get("effect")
        if effect == EFFECT_NONE:
            await self.async_stop_gradient()
        elif effect is None or effect == EFFECT_LOOP:
            await self.async_start_gradient()
        else:
            raise ServiceValidationError("Nur colorloop und off sind verfügbar.")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._run(self._controller.turn_off())

    async def async_start_gradient(self, **changes: float) -> None:
        await self._run(self._controller.start(**changes))

    async def async_stop_gradient(self) -> None:
        await self._run(self._controller.stop())

    async def async_set_segments(self, colors: list) -> None:
        await self._run(self._controller.set_segments(colors))
