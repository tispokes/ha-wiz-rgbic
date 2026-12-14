"""Control WiZ RGBIC lights locally with a private copy of pywizlight."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, service

from .connection import Connection, DeviceError, WrongDevice
from .const import CONF_COUNT, CONF_PROFILE, DOMAIN
from .controller import Controller
from .profiles import ProfileError, load_profile
from .schema import action_schemas

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (Platform.LIGHT, Platform.NUMBER)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Only allow light entities from this integration as action targets."""
    for name, schema in action_schemas().items():
        service.async_register_platform_entity_service(
            hass, DOMAIN, name,
            entity_domain=Platform.LIGHT, schema=schema, func=f"async_{name}",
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
        link = Connection(library, entry.data[CONF_HOST], entry.options[CONF_COUNT], entry.unique_id)
    except (KeyError, TypeError, ValueError, DeviceError) as err:
        raise ConfigEntryError(f"Ungültige WiZ-Konfiguration: {err}") from err

    def spawn(coroutine):
        return entry.async_create_background_task(
            hass, coroutine, f"{DOMAIN}: Colorloop {link.mac[-6:]}", eager_start=False
        )

    controller = None
    ready = False
    try:
        try:
            state = await link.initialize()
        except WrongDevice as err:
            raise ConfigEntryError(str(err)) from err
        except DeviceError as err:
            raise ConfigEntryNotReady(f"WiZ nicht erreichbar: {err}") from err
        controller = Controller(link, state, spawn)
        entry.runtime_data = controller
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

        async def shutdown(_event):
            await controller.close()

        entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown))
        ready = True
        return True
    finally:
        if not ready:
            if controller is not None:
                await controller.close()
            else:
                await link.close()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Wait for the last transmission to finish before unloading the entry."""
    controller: Controller = entry.runtime_data
    await controller.stop()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await controller.close()
    return True
