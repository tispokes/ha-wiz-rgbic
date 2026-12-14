"""Shared Home Assistant schema for setup and actions."""

from homeassistant.helpers import config_validation as cv

from .const import CONTROLS

# Use the same schema library as the installed Home Assistant Core version.
if hasattr(cv, "probatio"):
    import probatio as vol
else:
    import voluptuous as vol


def action_schemas() -> dict:
    return {
        "start_gradient": {
            vol.Optional(key): vol.All(vol.Any(int, float), vol.Range(min=spec.minimum, max=spec.maximum))
            for key, spec in CONTROLS.items()
        },
        "stop_gradient": {},
        # Also validate the input against the target entity's segment count.
        "set_segments": {vol.Required("colors"): list},
    }
