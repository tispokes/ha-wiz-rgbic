"""Shared Home Assistant schemas for setup and actions."""

from homeassistant.helpers import config_validation as cv

from .const import CONTROLS, DIMMERS, FIRST_MODES

# Use the same schema library as the installed Home Assistant Core version.
if hasattr(cv, "probatio"):
    import probatio as vol
else:
    import voluptuous as vol


def _numbers(controls: dict) -> dict:
    return {
        vol.Optional(key): vol.All(vol.Any(int, float), vol.Range(min=spec.minimum, max=spec.maximum))
        for key, spec in controls.items()
    }


def _appearance() -> dict:
    return {
        vol.Optional("first_mode"): vol.In(list(FIRST_MODES)),
        vol.Optional("first_rgb"): list,
        **_numbers(DIMMERS),
    }


def action_schemas() -> dict:
    return {
        "start_gradient": {**_numbers(CONTROLS), **_appearance()},
        "stop_gradient": {},
        # The target knows N: expect N-1 triplets for a fixed first color, otherwise N.
        "set_segments": {vol.Required("colors"): list, **_appearance()},
        "set_appearance": {
            **_appearance(),
            vol.Optional("white_1"): vol.All(vol.Any(int, float), vol.Range(min=0, max=255)),
            vol.Optional("white_2"): vol.All(vol.Any(int, float), vol.Range(min=0, max=255)),
        },
    }
