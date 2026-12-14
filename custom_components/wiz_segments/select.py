"""Let the first segment display white, a fixed RGB color, or the gradient."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .connection import DeviceError
from .const import FIRST_MODES
from .controller import Controller
from .device import device_info

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([FirstMode(entry.runtime_data)])


class FirstMode(SelectEntity):
    """Change the first segment without restarting the animation."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "first_mode"
    _attr_icon = "mdi:palette-outline"
    _attr_options = list(FIRST_MODES)

    def __init__(self, controller: Controller) -> None:
        self._controller = controller
        self._attr_unique_id = f"{controller.link.mac}_first_mode"
        self._attr_device_info = device_info(controller)
        self._attr_current_option = controller.appearance.first_mode

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._attr_current_option = self._controller.appearance.first_mode
        self.async_on_remove(self._controller.listen(self._sync))

    @callback
    def _sync(self) -> None:
        mode = self._controller.appearance.first_mode
        if self._attr_current_option != mode:
            self._attr_current_option = mode
            self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        try:
            await self._controller.set_appearance(first_mode=option)
        except DeviceError as err:
            raise HomeAssistantError(str(err)) from err
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
