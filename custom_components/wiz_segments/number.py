"""Restore control values in Home Assistant without restarting the effect."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .connection import DeviceError
from .const import CONTROLS, DIMMERS
from .controller import Controller
from .device import device_info

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([GradientControl(entry.runtime_data, key) for key in (*CONTROLS, *DIMMERS)])


class GradientControl(RestoreNumber):
    """Expose a value that can be changed by a slider or start_gradient."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_mode = NumberMode.SLIDER

    def __init__(self, controller: Controller, key: str) -> None:
        self._controller = controller
        self._key = key
        spec = (CONTROLS | DIMMERS)[key]
        self._attr_unique_id = f"{controller.link.mac}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device_info(controller)
        self._attr_native_min_value = spec.minimum
        self._attr_native_max_value = spec.maximum
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_icon = spec.icon
        self._attr_native_value = self._read()

    def _read(self) -> float:
        if self._key in DIMMERS:
            return getattr(self._controller.appearance, self._key)
        return self._controller.values[self._key]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Brightness is stored in entry options. Do not overwrite newer settings
        # with stale values from RestoreNumber.
        last = await self.async_get_last_number_data() if self._key in CONTROLS else None
        if last is not None and last.native_value is not None:
            try:
                self._controller.change(**{self._key: last.native_value})
            except ValueError:
                pass  # Ignore invalid restored values and keep the default.
        self._attr_native_value = self._read()
        self.async_on_remove(self._controller.listen(self._sync))

    @callback
    def _sync(self) -> None:
        current = self._read()
        if current != self._attr_native_value:
            self._attr_native_value = current
            self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        try:
            if self._key in DIMMERS:
                await self._controller.set_appearance(**{self._key: value})
            else:
                self._controller.change(**{self._key: value})
        except DeviceError as err:
            raise HomeAssistantError(str(err)) from err
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
