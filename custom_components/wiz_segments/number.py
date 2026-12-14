"""Restore control values in Home Assistant without restarting the effect."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from .const import CONTROLS
from .controller import Controller
from .device import device_info

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([GradientControl(entry.runtime_data, key) for key in CONTROLS])


class GradientControl(RestoreNumber):
    """Expose a value that can be changed by a slider or start_gradient."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_mode = NumberMode.SLIDER

    def __init__(self, controller: Controller, key: str) -> None:
        self._controller = controller
        self._key = key
        spec = CONTROLS[key]
        self._attr_unique_id = f"{controller.link.mac}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device_info(controller)
        self._attr_native_min_value = spec.minimum
        self._attr_native_max_value = spec.maximum
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_icon = spec.icon
        self._attr_native_value = controller.values[key]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            try:
                self._controller.change(**{self._key: last.native_value})
            except ValueError:
                pass  # Ignore invalid restored values and keep the default.
        self._attr_native_value = self._controller.values[self._key]
        self.async_on_remove(self._controller.listen(self._sync))

    @callback
    def _sync(self) -> None:
        current = self._controller.values[self._key]
        if current != self._attr_native_value:
            self._attr_native_value = current
            self.async_write_ha_state()

    async def async_set_native_value(self, value: float) -> None:
        try:
            self._controller.change(**{self._key: value})
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
