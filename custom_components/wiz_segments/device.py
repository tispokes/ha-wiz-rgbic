"""Keep this device separate from the official WiZ integration's device."""

from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN
from .controller import Controller


def device_info(controller: Controller) -> DeviceInfo:
    device = controller.link
    return DeviceInfo(
        identifiers={(DOMAIN, device.mac)},
        name=f"WiZ RGBIC {device.mac[-6:].upper()}",
        manufacturer="WiZ",
        model=device.model,
        sw_version=device.firmware,
    )
