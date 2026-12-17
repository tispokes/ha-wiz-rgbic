"""Expose the entire string as an effect light and segment 1 as an RGBWW light."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
from typing import Any

from homeassistant.components.light import ColorMode, LightEntity, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .appearance import RGB, RGBWW, brightness_pct
from .connection import DeviceError
from .const import EFFECT_LOOP, EFFECT_NONE, IDLE_POLL_SECONDS, MAX_KELVIN, MIN_KELVIN, SLOT
from .controller import Controller
from .device import device_info
from .frames import FrameError

PARALLEL_UPDATES = 0
SCAN_INTERVAL = timedelta(seconds=IDLE_POLL_SECONDS)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([SegmentsLight(entry.runtime_data), FirstSegmentLight(entry.runtime_data)])


async def _run(command: Awaitable[None]) -> None:
    try:
        await command
    except (DeviceError, FrameError) as err:
        raise HomeAssistantError(str(err)) from err
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err


class SegmentsLight(LightEntity):
    """Control power and effects without pretending to read segment colors back."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:string-lights"
    _attr_should_poll = True
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = [EFFECT_LOOP, EFFECT_NONE]

    def __init__(self, controller: Controller) -> None:
        self._controller = controller
        device = controller.link
        self._attr_unique_id = f"{device.mac}_segments"
        self._attr_device_info = device_info(controller)
        self._source_attributes = {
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
        # The local worker must remain stoppable even if the device is offline.
        return self._controller.available or self._controller.running

    @property
    def assumed_state(self) -> bool:
        return self._controller.loop_status == "retrying"

    @property
    def is_on(self) -> bool:
        return self._controller.on

    @property
    def brightness(self) -> int:
        """Return the master dimmer on HA's scale, not an individual segment's brightness."""
        return (self._controller.appearance.master_brightness * 255 + 50) // 100

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        appearance = self._controller.appearance
        first, rest = self._controller.effective_levels
        return {
            **self._source_attributes,
            **appearance.as_dict(),
            "segment_1_solo": self._controller.solo,
            "colorloop_status": self._controller.loop_status,
            "colorloop_reason": self._controller.loop_reason,
            "effective_first_pct": first,
            "effective_rest_pct": rest,
        }

    @property
    def effect(self) -> str:
        return EFFECT_LOOP if self._controller.running else EFFECT_NONE

    async def async_update(self) -> None:
        await self._controller.refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect = kwargs.get("effect")
        if effect not in (None, EFFECT_LOOP, EFFECT_NONE):
            raise ServiceValidationError("Nur colorloop und off sind verfügbar.")
        settings = {}
        if (brightness := kwargs.get("brightness")) is not None:
            if type(brightness) is int and brightness == 0:
                await self.async_turn_off()
                return
            if type(brightness) is not int or not 1 <= brightness <= 255:
                raise ServiceValidationError("HA-Helligkeit muss zwischen 0 und 255 liegen.")
            settings["master_brightness"] = brightness_pct(brightness)
        if effect == EFFECT_NONE:
            await self.async_stop_gradient()
            if settings:
                await self.async_set_appearance(**settings)
        elif effect is None and settings and self._controller.on:
            # Dimming a static or paused frame must not restart the loop.
            await self.async_set_appearance(**settings)
        else:
            await self.async_start_gradient(**settings)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await _run(self._controller.turn_off())

    async def async_start_gradient(self, **changes: Any) -> None:
        await _run(self._controller.start(**changes))

    async def async_stop_gradient(self) -> None:
        await _run(self._controller.stop())

    async def async_set_segments(self, colors: list, **changes: Any) -> None:
        await _run(self._controller.set_segments(colors, **changes))

    async def async_set_appearance(self, **changes: Any) -> None:
        await _run(self._controller.set_appearance(**changes))


class FirstSegmentLight(LightEntity):
    """Use the shared sender for native color control without starting another effect."""

    _attr_has_entity_name = True
    _attr_translation_key = "segment_1"
    _attr_icon = "mdi:lightbulb-outline"
    _attr_should_poll = False
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.RGBWW, ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN
    _attr_supported_features = LightEntityFeature(0)

    def __init__(self, controller: Controller) -> None:
        self._controller = controller
        self._attr_unique_id = f"{controller.link.mac}_segment_1"
        self._attr_device_info = device_info(controller)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._controller.listen(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self._controller.available

    @property
    def is_on(self) -> bool | None:
        return self._controller.first_is_on

    @property
    def brightness(self) -> int | None:
        if not self.is_on:
            return None
        return (self._controller.appearance.first_brightness * 255 + 50) // 100

    @property
    def color_mode(self) -> ColorMode | None:
        if not self.is_on:
            return None
        ap = self._controller.appearance
        if ap.first_mode == "white" and ap.color_temp_kelvin is not None:
            return ColorMode.COLOR_TEMP
        if ap.first_mode in ("white", "rgbww"):
            # Two white channels at zero have an exact RGBWW value but do not
            # define a color temperature.
            return ColorMode.RGBWW
        return ColorMode.RGB

    @property
    def rgb_color(self) -> RGB | None:
        if self.color_mode == ColorMode.RGB:
            return self._controller.first_rgb_sample
        return None

    @property
    def rgbww_color(self) -> RGBWW | None:
        """HA expects red, green, blue, cold white, then warm white, regardless of WiZ order."""
        if self.color_mode != ColorMode.RGBWW:
            return None
        ap = self._controller.appearance
        return (*(ap.fixed_rgb or (0, 0, 0)), *ap.ha_whites)

    @property
    def color_temp_kelvin(self) -> int | None:
        if self.color_mode == ColorMode.COLOR_TEMP:
            return self._controller.appearance.color_temp_kelvin
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "first_mode": self._controller.appearance.first_mode,
            "white_order": self._controller.appearance.white_order,
            "segment_1_solo": self._controller.solo,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        # HA converts the color wheel's hue and saturation to RGB before this call.
        brightness = kwargs.get("brightness")
        if type(brightness) is int and brightness == 0:
            await self.async_turn_off()
            return
        await _run(self._controller.turn_on_first(
            brightness=brightness,
            rgb_color=kwargs.get("rgb_color"),
            rgbww_color=kwargs.get("rgbww_color"),
            color_temp_kelvin=kwargs.get("color_temp_kelvin"),
        ))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await _run(self._controller.turn_off_first())
