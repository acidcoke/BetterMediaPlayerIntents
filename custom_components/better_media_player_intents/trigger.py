"""Automation trigger that fires when Assist handles an intent."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.const import CONF_PLATFORM
from homeassistant.core import CALLBACK_TYPE, Context, HassJob, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import CONF_INTENT_TYPE, DOMAIN
from .intent_listener import async_listen

TRIGGER_SCHEMA = cv.TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_PLATFORM): DOMAIN,
        vol.Optional(CONF_INTENT_TYPE): vol.All(cv.ensure_list, [cv.string]),
    }
)


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Run the action for every handled intent, or only the listed ones."""
    trigger_data = trigger_info["trigger_data"]
    intent_types = set(config.get(CONF_INTENT_TYPE, []))
    job = HassJob(action, f"{DOMAIN} intent trigger")

    @callback
    def handled(data: dict[str, Any], context: Context) -> None:
        if intent_types and data["intent_type"] not in intent_types:
            return
        hass.async_run_hass_job(
            job,
            {
                "trigger": {
                    **trigger_data,
                    "platform": DOMAIN,
                    "description": f"intent {data['intent_type']}",
                    **data,
                }
            },
            context,
        )

    return async_listen(hass, handled)
