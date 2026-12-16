"""Tell automations about every intent Home Assistant handles.

Home Assistant has no event for handled intents, so this wraps
``homeassistant.helpers.intent.async_handle``, which the conversation agent,
the LLM API and the intent HTTP API all call. When an intent handler hands the
request on to another intent (our source intent passes volumes to
HassSetVolume), only the last intent in that chain is reported.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
import functools
import inspect
import logging
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.helpers import intent
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

IntentListener = Callable[[dict[str, Any], Context], None]

DATA_LISTENERS: HassKey[list[IntentListener]] = HassKey(
    "better_media_player_intents_listeners"
)


@dataclass(slots=True)
class _Call:
    """One intent being handled."""

    delegated: bool = False


# The intent currently being handled in this task, if any.
_current_call: ContextVar[_Call | None] = ContextVar(
    "better_media_player_intents_call", default=None
)

# The async_handle this module wraps, set by async_install().
_original_async_handle = intent.async_handle


@callback
def async_listen(hass: HomeAssistant, listener: IntentListener) -> CALLBACK_TYPE:
    """Call listener for every handled intent that did not delegate to another."""
    listeners = hass.data.setdefault(DATA_LISTENERS, [])
    listeners.append(listener)

    @callback
    def remove() -> None:
        listeners.remove(listener)

    return remove


@functools.wraps(intent.async_handle)
async def _async_handle(*args: Any, **kwargs: Any) -> intent.IntentResponse:
    """Handle an intent, then tell listeners if it was the final one."""
    bound = inspect.signature(_original_async_handle).bind(*args, **kwargs)
    bound.apply_defaults()
    if bound.arguments["context"] is None:
        # Create it here so the automation shares the intent's context.
        bound.arguments["context"] = Context()
    call_args = bound.arguments

    parent = _current_call.get()
    call = _Call()
    token = _current_call.set(call)
    try:
        response = await _original_async_handle(*bound.args, **bound.kwargs)
    finally:
        _current_call.reset(token)

    # The intent that called this one handed the request over: only this
    # one counts. A failed attempt does not count as handing it over.
    if parent is not None:
        parent.delegated = True

    hass: HomeAssistant = call_args["hass"]
    if not call.delegated and (listeners := hass.data.get(DATA_LISTENERS)):
        data = _trigger_data(call_args, response)
        for listener in list(listeners):
            try:
                listener(data, call_args["context"])
            except Exception:
                _LOGGER.exception(
                    "Error notifying about intent %s", call_args["intent_type"]
                )

    return response


def _trigger_data(
    call_args: dict[str, Any], response: intent.IntentResponse
) -> dict[str, Any]:
    """Describe a handled intent for an automation."""
    return {
        "intent_type": call_args["intent_type"],
        "slots": {
            name: slot.get("value") if isinstance(slot, dict) else slot
            for name, slot in (call_args.get("slots") or {}).items()
        },
        "sentence": call_args.get("text_input"),
        "language": response.language,
        "intent_platform": call_args.get("platform"),
        "assistant": call_args.get("assistant"),
        "device_id": call_args.get("device_id"),
        "satellite_id": call_args.get("satellite_id"),
        "conversation_agent_id": call_args.get("conversation_agent_id"),
        "response_type": response.response_type.value,
        "error_code": response.error_code.value if response.error_code else None,
        "entity_ids": [
            target.id
            for target in response.success_results
            if target.type == intent.IntentResponseTargetType.ENTITY and target.id
        ],
        "response": response.as_dict(),
    }


def async_install() -> None:
    """Start reporting handled intents."""
    global _original_async_handle  # noqa: PLW0603
    if intent.async_handle is not _async_handle:
        _original_async_handle = intent.async_handle
        intent.async_handle = _async_handle


def async_uninstall() -> None:
    """Stop reporting handled intents."""
    if intent.async_handle is _async_handle:
        intent.async_handle = _original_async_handle
