"""Tests for the automation trigger that fires on handled intents."""

import json
from typing import Any

import pytest

from homeassistant.components import automation
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import intent
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.better_media_player_intents.const import DOMAIN

from .test_select_source import _say, _setup


@pytest.fixture
async def setup(hass: HomeAssistant) -> dict:
    """English setup."""
    return await _setup(hass, "en")


async def _automation(hass: HomeAssistant, **options: Any) -> list[ServiceCall]:
    """Add an automation with our trigger that records each run."""
    calls = async_mock_service(hass, "test", "automation")
    assert await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: {
                "triggers": {"trigger": DOMAIN, **options},
                "actions": {
                    "action": "test.automation",
                    "data": {"trigger": "{{ trigger | to_json }}"},
                },
            }
        },
    )
    await hass.async_block_till_done()
    return calls


def _triggers(calls: list[ServiceCall]) -> list[dict]:
    """The trigger variables of each run, parsed back from JSON."""
    return [json.loads(call.data["trigger"]) for call in calls]


async def test_fires_for_handled_intent(hass: HomeAssistant, setup) -> None:
    """Switching a source runs the automation with the intent's details."""
    calls = await _automation(hass)

    await _say(hass, "switch the living room tv to hdmi 2")
    await hass.async_block_till_done()

    assert len(calls) == 1
    trigger = _triggers(calls)[0]
    assert trigger["platform"] == DOMAIN
    assert trigger["intent_type"] == "BetterMediaPlayerSelectSource"
    assert trigger["slots"]["source"] == "hdmi 2"
    assert trigger["slots"]["name"] == "Living Room TV"
    assert trigger["sentence"] == "switch the living room tv to hdmi 2"
    assert trigger["language"] == "en"
    assert trigger["response_type"] == "action_done"
    assert trigger["entity_ids"] == [setup["living_tv"]]


async def test_only_the_final_intent_counts(hass: HomeAssistant, setup) -> None:
    """A volume handed on to HassSetVolume fires once, for HassSetVolume."""
    async_mock_service(hass, "media_player", "volume_set")
    calls = await _automation(hass)

    await _say(hass, "set the receiver to 30")
    await hass.async_block_till_done()

    assert [t["intent_type"] for t in _triggers(calls)] == ["HassSetVolume"]
    trigger = _triggers(calls)[0]
    assert trigger["slots"]["volume_level"] == 30
    assert trigger["entity_ids"] == [setup["receiver"]]


async def test_fires_for_built_in_intents(hass: HomeAssistant, setup) -> None:
    """Home Assistant's own intents fire the trigger too."""
    async_mock_service(hass, "media_player", "turn_on")
    calls = await _automation(hass)

    await _say(hass, "turn on the living room tv")
    await hass.async_block_till_done()

    assert [t["intent_type"] for t in _triggers(calls)] == ["HassTurnOn"]


async def test_fires_for_error_responses(hass: HomeAssistant, setup) -> None:
    """An intent that answers with an error still fires, marked as an error."""
    calls = await _automation(hass)

    await _say(hass, "switch input to hdmi 1")
    await hass.async_block_till_done()

    assert len(calls) == 1
    assert _triggers(calls)[0]["response_type"] == "error"
    assert _triggers(calls)[0]["error_code"] == "failed_to_handle"


async def test_intent_type_filter(hass: HomeAssistant, setup) -> None:
    """With intent_type set, other intents are ignored."""
    async_mock_service(hass, "media_player", "volume_set")
    calls = await _automation(hass, intent_type=["HassSetVolume"])

    await _say(hass, "switch the living room tv to hdmi 2")
    await _say(hass, "set the receiver to 30")
    await hass.async_block_till_done()

    assert [t["intent_type"] for t in _triggers(calls)] == ["HassSetVolume"]


async def test_direct_intent_call(hass: HomeAssistant, setup) -> None:
    """Intents handled without a sentence (LLM tools, scripts) fire as well."""
    calls = await _automation(hass)

    await intent.async_handle(
        hass,
        "test",
        "BetterMediaPlayerSelectSource",
        {"name": {"value": "Receiver"}, "source": {"value": "CD"}},
    )
    await hass.async_block_till_done()

    assert len(calls) == 1
    assert _triggers(calls)[0]["sentence"] is None
    assert _triggers(calls)[0]["intent_platform"] == "test"


async def test_stops_after_unload(hass: HomeAssistant, setup) -> None:
    """Once the integration is removed, nothing fires."""
    async_mock_service(hass, "media_player", "volume_set")
    calls = await _automation(hass)
    assert await hass.config_entries.async_unload(setup["entry"].entry_id)

    await intent.async_handle(
        hass, "test", "HassSetVolume",
        {"name": {"value": "Receiver"}, "volume_level": {"value": 30}},
    )  # fmt: skip
    await hass.async_block_till_done()

    assert not calls


async def test_trigger_is_described_for_the_ui(hass: HomeAssistant, setup) -> None:
    """The automation editor gets a description, so it offers the trigger."""
    from homeassistant.helpers.trigger import async_get_all_descriptions

    descriptions = await async_get_all_descriptions(hass)

    assert descriptions[DOMAIN] is not None
    assert "intent_type" in descriptions[DOMAIN]["fields"]


async def test_options_as_saved_by_the_ui(hass: HomeAssistant, setup) -> None:
    """The editor stores the fields under options; they are honored."""
    async_mock_service(hass, "media_player", "volume_set")
    calls = await _automation(hass, options={"intent_type": ["HassSetVolume"]})

    await _say(hass, "switch the living room tv to hdmi 2")
    await _say(hass, "set the receiver to 30")
    await hass.async_block_till_done()

    assert [t["intent_type"] for t in _triggers(calls)] == ["HassSetVolume"]
