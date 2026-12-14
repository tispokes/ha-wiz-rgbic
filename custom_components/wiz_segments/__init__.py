"""Control WiZ RGBIC lights locally with a private copy of pywizlight."""

from __future__ import annotations

import logging

from homeassistant.components.light import LightEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, service

from .appearance import Appearance
from .connection import Connection, DeviceError, WrongDevice
from .const import CONF_APPEARANCE, CONF_COUNT, CONF_PROFILE, DOMAIN
from .controller import Controller
from .profiles import ProfileError, load_profile
from .schema import action_schemas

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (Platform.LIGHT, Platform.NUMBER, Platform.SELECT)
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Only the main light supports effects. Run each action once even for device targets."""
    for name, schema in action_schemas().items():
        service.async_register_platform_entity_service(
            hass, DOMAIN, name,
            entity_domain=Platform.LIGHT, schema=schema, func=f"async_{name}",
            required_features=[LightEntityFeature.EFFECT],
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Read the light's state during setup without sending any commands that change it."""
    if not entry.unique_id:
        raise ConfigEntryError("Keine MAC-Adresse im Eintrag. Bitte die Lampe neu einrichten.")
    try:
        library = await hass.async_add_executor_job(load_profile, entry.options[CONF_PROFILE])
    except (KeyError, ProfileError) as err:
        raise ConfigEntryError(
            f"WiZ-Bibliotheksprofil nicht nutzbar. In den Optionen anderes Profil wählen: {err}"
        ) from err
    try:
        appearance = Appearance.from_options(entry.options.get(CONF_APPEARANCE))
        link = Connection(library, entry.data[CONF_HOST], entry.options[CONF_COUNT], entry.unique_id)
    except (KeyError, TypeError, ValueError, DeviceError) as err:
        raise ConfigEntryError(f"Ungültige WiZ-Konfiguration: {err}") from err

    def spawn(coroutine):
        return entry.async_create_background_task(
            hass, coroutine, f"{DOMAIN}: Colorloop {link.mac[-6:]}", eager_start=False
        )

    def save_appearance(value: Appearance) -> None:
        # Save settings per MAC address, never once per animation frame.
        options = {**entry.options, CONF_APPEARANCE: value.as_dict()}
        if options != entry.options:
            hass.config_entries.async_update_entry(entry, options=options)

    controller = None
    ready = False
    try:
        try:
            state = await link.initialize()
        except WrongDevice as err:
            raise ConfigEntryError(str(err)) from err
        except DeviceError as err:
            raise ConfigEntryNotReady(f"WiZ nicht erreichbar: {err}") from err
        controller = Controller(link, state, spawn, appearance=appearance,
                                save_appearance=save_appearance)
        entry.runtime_data = controller
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

        async def shutdown(_event):
            await controller.close()

        entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown))
        entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
        ready = True
        return True
    finally:
        if not ready:
            if controller is not None:
                await controller.close()
            else:
                await link.close()


async def _async_entry_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply color and brightness options without reloading the entry."""
    controller: Controller | None = getattr(entry, "runtime_data", None)
    if controller is None:
        return
    link = controller.link
    if (link.host != entry.data[CONF_HOST] or link.count != entry.options[CONF_COUNT]
            or link.lib.sha != entry.options[CONF_PROFILE]):
        await hass.config_entries.async_reload(entry.entry_id)
        return
    try:
        await controller.sync_options(lambda: Appearance.from_options(entry.options.get(CONF_APPEARANCE)))
    except (ValueError, DeviceError) as err:
        _LOGGER.warning("Darstellung gespeichert, aber nicht angezeigt: %s", err)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Wait for the last transmission to finish before unloading the entry."""
    controller: Controller = entry.runtime_data
    await controller.stop()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await controller.close()
    return True
