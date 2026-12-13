"""Tests for selecting a media player's input source."""

from pathlib import Path

import pytest

from homeassistant.components import conversation
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    entity_registry as er,
    intent,
)
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.better_media_player_intents.const import (
    DOMAIN,
    INTENT_SELECT_SOURCE,
    SENTENCES_FILE_NAME,
)
from custom_components.better_media_player_intents.intent import match_source

TV_SOURCES = ["TV", "HDMI 1", "HDMI 2", "PlayStation 5", "Apple TV", "Netflix", "Medium"]
AVR_SOURCES = ["Tuner", "CD", "Bluetooth", "HDMI 1", "Phono", "PC"]
FEATURES = (
    MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.VOLUME_SET
)


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("HDMI 1", "HDMI 1"),
        ("hdmi one", "HDMI 1"),
        ("hdmi1", "HDMI 1"),
        ("the hdmi 2 input", "HDMI 2"),
        ("playstation 5", "PlayStation 5"),
        ("play station five", "PlayStation 5"),
        ("netflix", "Netflix"),
        ("net flicks", "Netflix"),
        ("apple tv", "Apple TV"),
        ("tv", "TV"),
        ("xbox", None),
        ("hdmi eins", "HDMI 1"),
        ("den eingang hdmi zwei", "HDMI 2"),
        ("playstation fünf", "PlayStation 5"),
    ],
)
def test_match_source(said: str, expected: str | None) -> None:
    """Spoken names resolve to the player's own source names."""
    assert match_source(said, TV_SOURCES) == expected


NAMES = {
    "en": ("Living Room", "Bedroom", "Living Room TV", "Bedroom TV", "Receiver"),
    "de": ("Wohnzimmer", "Schlafzimmer", "Wohnzimmer Fernseher", "Schlafzimmer Fernseher", "Receiver"),
}  # fmt: skip


async def _setup(hass: HomeAssistant, language: str) -> dict:
    """Two TVs in two areas, one receiver, and the integration loaded."""
    area_registry = ar.async_get(hass)
    entity_registry = er.async_get(hass)
    living_name, bedroom_name, living_tv, bedroom_tv, receiver = NAMES[language]

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    assert await async_setup_component(hass, "intent", {})

    living = area_registry.async_create(living_name)
    bedroom = area_registry.async_create(bedroom_name)

    def add(object_id: str, name: str, area_id: str, sources, state="on"):
        entry = entity_registry.async_get_or_create(
            "media_player", "test", object_id, suggested_object_id=object_id
        )
        entity_registry.async_update_entity(entry.entity_id, area_id=area_id)
        hass.states.async_set(
            entry.entity_id,
            state,
            {
                "friendly_name": name,
                "supported_features": FEATURES,
                "source_list": sources,
                "source": sources[0],
            },
        )
        return entry.entity_id

    entities = {
        "living_tv": add("living_room_tv", living_tv, living.id, TV_SOURCES),
        "bedroom_tv": add("bedroom_tv", bedroom_tv, bedroom.id, TV_SOURCES, "off"),
        "receiver": add("receiver", receiver, living.id, AVR_SOURCES),
    }

    if language == "de":
        entity_registry.async_update_entity(entities["receiver"], aliases={"Anlage"})

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    calls = async_mock_service(hass, "media_player", "select_source")
    return {"entry": entry, "calls": calls, "areas": (living, bedroom), **entities}


@pytest.fixture
async def setup(hass: HomeAssistant) -> dict:
    """English setup."""
    return await _setup(hass, "en")


@pytest.fixture
async def setup_de(hass: HomeAssistant) -> dict:
    """German setup."""
    return await _setup(hass, "de")


async def _say(
    hass: HomeAssistant, text: str, language: str = "en", device_id: str | None = None
):
    result = await conversation.async_converse(
        hass, text, None, Context(), language, device_id=device_id
    )
    return result.response


@pytest.mark.parametrize(
    ("sentence", "entity", "source"),
    [
        ("switch the living room tv to hdmi 2", "living_tv", "HDMI 2"),
        ("change the input of the bedroom tv to netflix", "bedroom_tv", "Netflix"),
        ("set receiver source to bluetooth", "receiver", "Bluetooth"),
        ("switch to playstation 5 on living room tv", "living_tv", "PlayStation 5"),
        ("use phono on the receiver", "receiver", "Phono"),
        ("switch the tv in the bedroom to hdmi one", "bedroom_tv", "HDMI 1"),
        ("change to apple tv in the living room", "living_tv", "Apple TV"),
        ("switch the receiver in the living room to cd", "receiver", "CD"),
    ],
)
async def test_sentences(hass: HomeAssistant, setup, sentence, entity, source) -> None:
    """Sentences reach the intent and call select_source on the right player."""
    response = await _say(hass, sentence)

    assert response.response_type == intent.IntentResponseType.ACTION_DONE, (
        response.speech
    )
    assert response.speech["plain"]["speech"] == f"Switched to {source}"
    calls = setup["calls"]
    assert len(calls) == 1
    assert calls[0].data == {"entity_id": setup[entity], "source": source}


async def test_unknown_source_lists_options(hass: HomeAssistant, setup) -> None:
    """Asking for a source the player lacks says which ones it has."""
    response = await _say(hass, "switch the receiver to xbox")

    assert response.response_type == intent.IntentResponseType.ERROR
    speech = response.speech["plain"]["speech"]
    assert "Receiver has no source called xbox" in speech
    assert "Bluetooth" in speech
    assert not setup["calls"]


async def test_no_target_uses_only_player_with_source(
    hass: HomeAssistant, setup
) -> None:
    """Only one player has the source, so no name is needed."""
    response = await _say(hass, "switch input to bluetooth")

    assert response.response_type == intent.IntentResponseType.ACTION_DONE
    assert setup["calls"][0].data["entity_id"] == setup["receiver"]


async def test_no_target_prefers_the_player_that_is_on(
    hass: HomeAssistant, setup
) -> None:
    """Both TVs have Netflix but only the living room one is on."""
    response = await _say(hass, "switch the tv to netflix")

    assert response.response_type == intent.IntentResponseType.ACTION_DONE
    assert setup["calls"][0].data["entity_id"] == setup["living_tv"]


async def test_no_target_ambiguous(hass: HomeAssistant, setup) -> None:
    """All three players have HDMI 1 and two are on: ask which."""
    response = await _say(hass, "switch input to hdmi 1")

    assert response.response_type == intent.IntentResponseType.ERROR
    assert "Say which one" in response.speech["plain"]["speech"]
    assert not setup["calls"]


async def test_llm_style_intent_call(hass: HomeAssistant, setup) -> None:
    """LLM agents call the intent with slots directly."""
    response = await intent.async_handle(
        hass,
        "test",
        INTENT_SELECT_SOURCE,
        {"name": {"value": "Bedroom TV"}, "source": {"value": "hdmi two"}},
        assistant=conversation.DOMAIN,
    )
    assert response.response_type == intent.IntentResponseType.ACTION_DONE
    assert setup["calls"][0].data == {
        "entity_id": setup["bedroom_tv"],
        "source": "HDMI 2",
    }


async def test_intent_exposed_to_llm(hass: HomeAssistant, setup) -> None:
    """The intent is offered as a tool by the Assist LLM API."""
    from homeassistant.helpers import llm

    api = await llm.async_get_api(
        hass,
        llm.LLM_API_ASSIST,
        llm.LLMContext(
            platform="test",
            context=Context(),
            language="en",
            assistant=conversation.DOMAIN,
            device_id=None,
        ),
    )
    assert INTENT_SELECT_SOURCE in [tool.name for tool in api.tools]


async def test_sentences_installed_and_removed(hass: HomeAssistant, setup) -> None:
    """The sentence file is copied on setup and removed on unload."""
    target = Path(hass.config.path("custom_sentences", "en", SENTENCES_FILE_NAME))
    assert target.exists()

    assert await hass.config_entries.async_unload(setup["entry"].entry_id)
    await hass.async_block_till_done()
    assert not target.exists()
    assert INTENT_SELECT_SOURCE not in {h.intent_type for h in intent.async_get(hass)}



@pytest.mark.parametrize(
    "sentence",
    [
        "set the living room tv volume to 50",
        "turn off the living room tv",
        "switch on the receiver",
        "turn the receiver off",
    ],
)
async def test_builtin_sentences_unaffected(
    hass: HomeAssistant, setup, sentence
) -> None:
    """Our sentences do not capture the built-in media player commands."""
    response = await _say(hass, sentence)

    assert not setup["calls"]
    assert not response.speech["plain"]["speech"].startswith("Switched to")


@pytest.mark.parametrize(
    ("sentence", "entity", "source"),
    [
        ("schalte den wohnzimmer fernseher auf hdmi 2", "living_tv", "HDMI 2"),
        ("schalte den wohnzimmer fernseher auf hdmi zwei um", "living_tv", "HDMI 2"),
        ("stelle den wohnzimmer fernseher auf netflix um", "living_tv", "Netflix"),
        ("stelle den wohnzimmer fernseher auf netflix", "living_tv", "Netflix"),
        ("setze den receiver auf bluetooth", "receiver", "Bluetooth"),
        ("schalte den wohnzimmer fernseher auf medium um", "living_tv", "Medium"),
        ("stelle den wohnzimmer fernseher auf medium", "living_tv", "Medium"),
        ("stelle den fernseher im schlafzimmer auf hdmi 1", "bedroom_tv", "HDMI 1"),
        ("wechsle den eingang vom receiver auf bluetooth", "receiver", "Bluetooth"),
        ("stelle die quelle beim receiver auf phono", "receiver", "Phono"),
        ("ändere die quelle vom schlafzimmer fernseher auf apple tv", "bedroom_tv", "Apple TV"),
        ("wechsle zu playstation 5 auf dem wohnzimmer fernseher", "living_tv", "PlayStation 5"),
        ("wähle cd beim receiver", "receiver", "CD"),
        ("receiver eingang tuner", "receiver", "Tuner"),
        ("schalte den fernseher im schlafzimmer auf hdmi eins", "bedroom_tv", "HDMI 1"),
        ("schalte den receiver im wohnzimmer auf cd um", "receiver", "CD"),
        ("wechsle im wohnzimmer auf apple tv", "living_tv", "Apple TV"),
        ("schalte den eingang im schlafzimmer auf netflix", "bedroom_tv", "Netflix"),
        ("wechsle zu bluetooth", "receiver", "Bluetooth"),
        ("schalte den fernseher auf netflix", "living_tv", "Netflix"),
        ("stelle den fernseher auf netflix um", "living_tv", "Netflix"),
        ("stelle den fernseher auf netflix", "living_tv", "Netflix"),
        ("eingang auf phono", "receiver", "Phono"),
        ("schalte auf den eingang bluetooth um", "receiver", "Bluetooth"),
        # Ohne Verb
        ("anlage auf pc", "receiver", "PC"),
        ("die anlage auf pc umschalten", "receiver", "PC"),
        ("anlage auf den pc stellen", "receiver", "PC"),
        ("receiver auf cd", "receiver", "CD"),
        ("wohnzimmer fernseher auf hdmi 2", "living_tv", "HDMI 2"),
        ("wohnzimmer fernseher auf hdmi zwei schalten", "living_tv", "HDMI 2"),
        ("fernseher im schlafzimmer auf netflix", "bedroom_tv", "Netflix"),
        ("der fernseher im schlafzimmer auf apple tv umschalten", "bedroom_tv", "Apple TV"),
        ("wohnzimmer receiver auf phono", "receiver", "Phono"),
        ("stereoanlage auf bluetooth", "receiver", "Bluetooth"),
        ("die musikanlage auf tuner umschalten", "receiver", "Tuner"),
        ("fernseher auf netflix", "living_tv", "Netflix"),
    ],
)
async def test_sentences_de(
    hass: HomeAssistant, setup_de, sentence, entity, source
) -> None:
    """German sentences reach the intent and call select_source."""
    response = await _say(hass, sentence, "de")

    assert response.response_type == intent.IntentResponseType.ACTION_DONE, (
        response.speech
    )
    assert response.speech["plain"]["speech"] == f"Auf {source} umgeschaltet"
    calls = setup_de["calls"]
    assert len(calls) == 1
    assert calls[0].data == {"entity_id": setup_de[entity], "source": source}


async def test_errors_de(hass: HomeAssistant, setup_de) -> None:
    """Errors are spoken in German."""
    response = await _say(hass, "schalte den receiver auf xbox", "de")
    assert response.response_type == intent.IntentResponseType.ERROR
    assert response.speech["plain"]["speech"].startswith(
        "Receiver hat keine Quelle namens xbox. Verfügbar sind: Tuner"
    )

    response = await _say(hass, "wechsle den eingang auf hdmi 1", "de")
    assert response.response_type == intent.IntentResponseType.ERROR
    assert "welcher umgeschaltet werden soll" in response.speech["plain"]["speech"]
    assert not setup_de["calls"]


@pytest.mark.parametrize(
    "sentence",
    [
        "stelle den wohnzimmer fernseher auf 50",
        "stelle den wohnzimmer fernseher auf 30 prozent",
        "setze die lautstärke vom receiver auf 20",
        "wohnzimmer fernseher auf 40",
        "schalte den wohnzimmer fernseher aus",
        "schalte den receiver ein",
        "schalte den fernseher im schlafzimmer an",
        "anlage stumm",
        "anlage pausieren",
        "anlage weiter",
        "schalte die anlage aus",
        "wohnzimmer auf 21 grad",
    ],
)
async def test_builtin_sentences_unaffected_de(
    hass: HomeAssistant, setup_de, sentence
) -> None:
    """Volume and on/off commands still go to the built-in intents."""
    response = await _say(hass, sentence, "de")

    assert not setup_de["calls"]
    assert not response.speech["plain"]["speech"].startswith("Auf ")



@pytest.mark.parametrize(
    ("sentence", "entity", "level"),
    [
        ("stelle den wohnzimmer fernseher auf 50", "living_tv", 0.5),
        ("stelle den wohnzimmer fernseher auf 30 prozent", "living_tv", 0.3),
        ("setze den receiver auf 20", "receiver", 0.2),
        ("stelle den wohnzimmer fernseher auf maximum", "living_tv", 1.0),
        ("stelle den wohnzimmer fernseher auf minimum", "living_tv", 0.01),
        ("stelle den wohnzimmer fernseher auf höchste stufe", "living_tv", 1.0),
        ("wohnzimmer fernseher auf 40", "living_tv", 0.4),
        ("anlage auf 40", "receiver", 0.4),
        ("anlage auf 30 prozent stellen", "receiver", 0.3),
        ("anlage auf maximum stellen", "receiver", 1.0),
        ("die anlage auf minimum", "receiver", 0.01),
        ("anlage auf fünfundvierzig", "receiver", 0.45),
        ("anlage auf fünf und vierzig stellen", "receiver", 0.45),
        ("stelle den wohnzimmer fernseher auf zweiundzwanzig prozent", "living_tv", 0.22),
        ("anlage auf dreißig", "receiver", 0.3),
        ("anlage auf hundert", "receiver", 1.0),
        ("anlage auf zwölf", "receiver", 0.12),
        ("stelle den fernseher im schlafzimmer auf 25", "bedroom_tv", 0.25),
    ],
)
async def test_volume_still_works_de(
    hass: HomeAssistant, setup_de, sentence, entity, level
) -> None:
    """A volume where a source would be goes to the volume intent."""
    volume = async_mock_service(hass, "media_player", "volume_set")
    response = await _say(hass, sentence, "de")

    assert response.response_type == intent.IntentResponseType.ACTION_DONE, (
        response.speech
    )
    assert response.speech["plain"]["speech"] == "Lautstärke festgelegt"
    assert not setup_de["calls"]
    assert [c.data for c in volume] == [
        {"entity_id": setup_de[entity], "volume_level": level}
    ]


async def test_volume_still_works_en(hass: HomeAssistant, setup) -> None:
    """Same in English: "set the receiver to 30" sets the volume."""
    volume = async_mock_service(hass, "media_player", "volume_set")
    response = await _say(hass, "set the receiver to 30")

    assert response.speech["plain"]["speech"] == "Volume set"
    assert [c.data for c in volume] == [
        {"entity_id": setup["receiver"], "volume_level": 0.3}
    ]
    assert not setup["calls"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("fünfundvierzig", 45),
        ("fünf und vierzig", 45),
        ("einundzwanzig Prozent", 21),
        ("dreißig", 30),
        ("hundert", 100),
        ("zwölf", 12),
        ("forty five", 45),
        ("forty-five", 45),
        ("maximum", 100),
        ("HDMI 2", None),
        ("PC", None),
        ("hundertzwei", None),
    ],
)
def test_volume_level(text: str, expected: int | None) -> None:
    """Spoken volumes, including German compound number words."""
    from custom_components.better_media_player_intents.intent import volume_level

    assert volume_level(text) == expected


async def test_volume_number_words_en(hass: HomeAssistant, setup) -> None:
    """English number words are passed on as a volume too."""
    volume = async_mock_service(hass, "media_player", "volume_set")
    response = await _say(hass, "set the receiver to forty five")

    assert response.speech["plain"]["speech"] == "Volume set"
    assert [c.data for c in volume] == [
        {"entity_id": setup["receiver"], "volume_level": 0.45}
    ]
