"""Set up a light by IP, switch profiles, or reconfigure it without writing to it."""

from __future__ import annotations

from ipaddress import IPv4Address
import logging

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    ColorRGBSelector, NumberSelector, NumberSelectorConfig, NumberSelectorMode,
    SelectSelector, SelectSelectorConfig, SelectSelectorMode,
)

from .appearance import APPEARANCE_KEYS, Appearance
from .connection import Connection, DeviceError, WrongDevice
from .const import (
    CONF_APPEARANCE, CONF_COUNT, CONF_PROFILE, DEFAULT_COUNT, DEFAULT_SHA, DOMAIN,
    DIMMERS, FIRST_MODES, MAX_COUNT, MIN_COUNT, WHITE_ORDERS,
)
from .frames import check_count
from .profiles import ProfileError, list_profiles, load_profile
from .schema import vol

_LOGGER = logging.getLogger(__name__)


def _host(value: str) -> str:
    address = IPv4Address(value.strip())
    if (address.is_multicast or address.is_unspecified or address.is_loopback
            or address.is_reserved or not address.is_private):
        raise ValueError("Lokale Unicast-Adresse erforderlich.")
    return str(address)


def _options(data: dict) -> dict:
    count = data[CONF_COUNT]
    if type(count) not in (int, float) or count != int(count):
        raise ValueError("Segmentzahl muss ganzzahlig sein.")
    return {CONF_COUNT: check_count(int(count)), CONF_PROFILE: data[CONF_PROFILE]}


def _fields(choices: dict, values: dict) -> dict:
    selection = values.get(CONF_PROFILE, DEFAULT_SHA)
    # If the selected profile is no longer installed, ask for a new one.
    profile = (vol.Required(CONF_PROFILE, default=selection) if selection in choices
               else vol.Required(CONF_PROFILE))
    return {
        vol.Required(CONF_COUNT, default=values.get(CONF_COUNT, DEFAULT_COUNT)):
            NumberSelector(NumberSelectorConfig(min=MIN_COUNT, max=MAX_COUNT, step=1,
                                                mode=NumberSelectorMode.BOX)),
        profile: vol.In(choices),
    }


def _appearance_fields(appearance: Appearance) -> dict:
    """Store the color picker value and white calibration separately."""
    fields = {
        vol.Required("first_mode", default=appearance.first_mode): SelectSelector(
            SelectSelectorConfig(options=list(FIRST_MODES), translation_key="first_mode",
                                 mode=SelectSelectorMode.DROPDOWN)
        ),
        vol.Required("first_rgb", default=list(appearance.first_rgb)): ColorRGBSelector(),
        vol.Required("white_order", default=appearance.white_order): SelectSelector(
            SelectSelectorConfig(options=list(WHITE_ORDERS), translation_key="white_order",
                                 mode=SelectSelectorMode.DROPDOWN)
        ),
    }
    for key, spec in DIMMERS.items():
        fields[vol.Required(key, default=getattr(appearance, key))] = NumberSelector(
            NumberSelectorConfig(min=spec.minimum, max=spec.maximum, step=1,
                                 mode=NumberSelectorMode.SLIDER, unit_of_measurement="%")
        )
    for key in ("white_1", "white_2"):
        fields[vol.Required(key, default=getattr(appearance, key))] = NumberSelector(
            NumberSelectorConfig(min=0, max=255, step=1, mode=NumberSelectorMode.BOX)
        )
    return fields


async def _probe(hass, host: str, settings: dict, expected_mac: str | None = None) -> str:
    library = await hass.async_add_executor_job(load_profile, settings[CONF_PROFILE])
    link = Connection(library, host, settings[CONF_COUNT], expected_mac)
    try:
        await link.initialize()
        return link.mac
    finally:
        await link.close()


class WizSegmentsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Query only the light at the address supplied by the user."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> WizSegmentsOptionsFlow:
        return WizSegmentsOptionsFlow()

    async def async_step_user(self, user_input=None):
        choices = await self.hass.async_add_executor_job(list_profiles)
        if not choices:
            return self.async_abort(reason="no_profiles")
        errors = {}
        values = user_input or {}
        if user_input is not None:
            try:
                host = _host(user_input[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            try:
                options = _options(user_input)
            except (ValueError, OverflowError):
                errors[CONF_COUNT] = "invalid_count"
            if not errors:
                try:
                    mac = await _probe(self.hass, host, options)
                except ProfileError as err:
                    _LOGGER.warning("WiZ-Profil: %s", err)
                    errors[CONF_PROFILE] = "bad_profile"
                except DeviceError as err:
                    _LOGGER.debug("WiZ-Einrichtung: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(mac)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"WiZ RGBIC {mac[-6:].upper()}",
                        data={CONF_HOST: host}, options=options,
                    )
        fields = {vol.Required(CONF_HOST): str, **_fields(choices, values)}
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), values),
        )

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            try:
                host = _host(user_input[CONF_HOST])
                mac = await _probe(self.hass, host, entry.options, entry.unique_id)
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            except ProfileError:
                errors["base"] = "bad_profile"
            except WrongDevice:
                errors["base"] = "wrong_device"
            except DeviceError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(mac)
                self._abort_if_unique_id_mismatch()
                if entry.update_listeners:
                    return self.async_update_and_abort(entry, data_updates={CONF_HOST: host})
                return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(
            step_id="reconfigure", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): str}), user_input or entry.data
            ),
        )


class WizSegmentsOptionsFlow(OptionsFlow):
    """Select a locally installed profile. Never download code from Home Assistant."""

    async def async_step_init(self, user_input=None):
        choices = await self.hass.async_add_executor_job(list_profiles)
        if not choices:
            return self.async_abort(reason="no_profiles")
        errors = {}
        current = self.config_entry.options
        try:
            appearance = Appearance.from_options(current.get(CONF_APPEARANCE))
        except ValueError:
            appearance = Appearance()  # Let the user repair invalid settings from older versions.
        if user_input is not None:
            try:
                options = _options(user_input)
            except (ValueError, OverflowError):
                errors[CONF_COUNT] = "invalid_count"
            try:
                submitted = {key: user_input[key] for key in APPEARANCE_KEYS if key in user_input}
                appearance = appearance.updated(submitted)
            except ValueError:
                errors["base"] = "invalid_appearance"
            if not errors:
                try:
                    await self.hass.async_add_executor_job(load_profile, options[CONF_PROFILE])
                except ProfileError as err:
                    _LOGGER.warning("WiZ-Profil: %s", err)
                    errors[CONF_PROFILE] = "bad_profile"
                else:
                    options[CONF_APPEARANCE] = appearance.as_dict()
                    return self.async_create_entry(title="", data=options)
        fields = _appearance_fields(appearance) | _fields(choices, user_input or current)
        return self.async_show_form(step_id="init", errors=errors, data_schema=vol.Schema(fields))
