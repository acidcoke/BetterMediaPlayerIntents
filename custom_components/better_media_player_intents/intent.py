"""Intent handlers for Better Media Player Intents."""

from __future__ import annotations

from collections.abc import Iterable
import difflib
import re
import unicodedata

import voluptuous as vol

from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_INPUT_SOURCE_LIST,
    DOMAIN as MEDIA_PLAYER_DOMAIN,
    SERVICE_SELECT_SOURCE,
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature,
)
from homeassistant.components.media_player.const import INTENT_SET_VOLUME
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    intent,
)

from .const import ATTR_SOURCE, INTENT_SELECT_SOURCE

_NUMBER_WORDS = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "first": "1",
    "second": "2",
    "third": "3",
    "fourth": "4",
    # German (after accents are stripped: fünf -> funf)
    "null": "0",
    "eins": "1",
    "zwei": "2",
    "zwo": "2",
    "drei": "3",
    "vier": "4",
    "funf": "5",
    "sechs": "6",
    "sieben": "7",
    "acht": "8",
    "neun": "9",
    "zehn": "10",
}

# Words people add around a source name that are not part of it
# ("the HDMI 1 input", "source TV").
_FILLER_WORDS = {
    "the", "input", "source", "channel", "port",
    "der", "die", "das", "den", "dem", "eingang", "quelle", "kanal", "anschluss", "um",
    # Trailing verbs of verbless German sentences ("Anlage auf PC umschalten")
    "umschalten", "schalten", "stellen", "setzen", "wechseln", "andern",
}  # fmt: skip

_MESSAGES = {
    "en": {
        "no_sources": "{player} does not report any input sources right now.",
        "no_source": "{player} has no source called {source}. It has: {sources}.",
        "current": " It is on {current}.",
        "none_has_source": "None of the matching media players has a source called {source}.",
        "ambiguous": "More than one media player has that source ({players}). "
        "Say which one to switch.",
        "volume_set": "Volume set",
    },
    "de": {
        "no_sources": "{player} meldet gerade keine Eingangsquellen.",
        "no_source": "{player} hat keine Quelle namens {source}. Verfügbar sind: {sources}.",
        "current": " Aktuell ist {current} gewählt.",
        "none_has_source": "Keiner der passenden Mediaplayer hat eine Quelle namens {source}.",
        "ambiguous": "Mehrere Mediaplayer haben diese Quelle ({players}). "
        "Sag bitte, welcher umgeschaltet werden soll.",
        "volume_set": "Lautstärke festgelegt",
    },
}


def _message(language: str | None, key: str, **kwargs: str) -> str:
    lang = (language or "en").split("-")[0].split("_")[0].lower()
    return _MESSAGES.get(lang, _MESSAGES["en"])[key].format(**kwargs)

_FUZZY_CUTOFF = 0.75


def _normalize(text: str) -> str:
    """Lower-case, strip accents and punctuation, spell numbers as digits."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    # Split letters from digits so "hdmi1" and "hdmi 1" compare equal.
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    words = re.findall(r"[a-z0-9]+", text)
    return " ".join(_NUMBER_WORDS.get(word, word) for word in words)


def _strip_fillers(text: str) -> str:
    return " ".join(w for w in text.split() if w not in _FILLER_WORDS)


def match_source(requested: str, source_list: Iterable[str]) -> str | None:
    """Return the entry of source_list that best matches what was said."""
    sources = [s for s in source_list if isinstance(s, str) and s]
    if not sources:
        return None

    wanted = _normalize(requested)
    wanted_bare = _strip_fillers(wanted) or wanted
    normalized = {source: _normalize(source) for source in sources}

    # 1. Exact match after normalization, with and without filler words.
    for candidate in (wanted, wanted_bare):
        for source, norm in normalized.items():
            if norm == candidate:
                return source
    for source, norm in normalized.items():
        if (_strip_fillers(norm) or norm) == wanted_bare:
            return source

    # 2. Same text ignoring spaces ("play station" vs "PlayStation").
    squashed = wanted_bare.replace(" ", "")
    for source, norm in normalized.items():
        if norm.replace(" ", "") == squashed:
            return source

    # 3. Whole-word containment, if it is unambiguous.
    contained = [
        source
        for source, norm in normalized.items()
        if re.search(rf"\b{re.escape(wanted_bare)}\b", norm)
        or re.search(rf"\b{re.escape(norm)}\b", wanted_bare)
    ]
    if len(contained) == 1:
        return contained[0]

    # 4. Fuzzy match for speech-to-text slips.
    by_norm = {norm.replace(" ", ""): source for source, norm in normalized.items()}
    close = difflib.get_close_matches(squashed, list(by_norm), n=1, cutoff=_FUZZY_CUTOFF)
    if close:
        return by_norm[close[0]]

    return None


# Volume words, after _normalize(). German matches Home Assistant's own
# volume_mapping list ("maximal", "höchste", ...).
_VOLUME_WORDS = {
    "max": 100, "maximum": 100, "maximal": 100, "maximale": 100, "hochste": 100,
    "volle": 100, "full": 100,
    "min": 1, "minimum": 1, "minimal": 1, "minimale": 1, "niedrigste": 1,
}  # fmt: skip
_VOLUME_FILLERS = {
    "lautstarke", "stufe", "volume", "prozent", "percent", "auf", "die", "das",
    "stellen", "setzen", "einstellen", "machen", "schalten", "umschalten",
}  # fmt: skip


# Number words up to 100, after _normalize() (umlauts stripped, ß -> ss).
# Single digits are already digits: _normalize() turns "fünf"/"five" into "5".
_UNITS_DE = {
    "ein": 1, "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5,
    "sechs": 6, "sieben": 7, "acht": 8, "neun": 9,
}  # fmt: skip
_TENS_DE = {
    "zwanzig": 20, "dreissig": 30, "vierzig": 40, "funfzig": 50,
    "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90,
}  # fmt: skip
_TENS_EN = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
_SIMPLE_NUMBERS = {
    **_UNITS_DE, **_TENS_DE, **_TENS_EN,
    "zehn": 10, "elf": 11, "zwolf": 12, "dreizehn": 13, "vierzehn": 14,
    "funfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18,
    "neunzehn": 19, "hundert": 100, "einhundert": 100,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "hundred": 100, "ahundred": 100, "1hundred": 100,
}  # fmt: skip
_UNIT_PATTERN = "|".join([*_UNITS_DE, "[1-9]"])
_GERMAN_COMPOUND = re.compile(rf"^({_UNIT_PATTERN})und({'|'.join(_TENS_DE)})$")
_ENGLISH_COMPOUND = re.compile(rf"^({'|'.join(_TENS_EN)})([1-9])$")


def parse_number(text: str) -> int | None:
    """Parse "45", "fünfundvierzig", "fünf und vierzig" or "forty five"."""
    joined = _normalize(text).replace(" ", "")
    if joined.isdigit():
        return int(joined)
    if joined in _SIMPLE_NUMBERS:
        return _SIMPLE_NUMBERS[joined]
    if match := _GERMAN_COMPOUND.match(joined):
        unit = match.group(1)
        return _TENS_DE[match.group(2)] + (
            int(unit) if unit.isdigit() else _UNITS_DE[unit]
        )
    if match := _ENGLISH_COMPOUND.match(joined):
        return _TENS_EN[match.group(1)] + int(match.group(2))
    return None


def volume_level(text: str) -> int | None:
    """Return a volume percentage if text is one ("50", "30 Prozent", "maximum")."""
    words = [w for w in _normalize(text).split() if w not in _VOLUME_FILLERS]
    if not words:
        return None
    if len(words) == 1 and words[0] in _VOLUME_WORDS:
        return _VOLUME_WORDS[words[0]]
    number = parse_number(" ".join(words))
    if number is not None and 0 <= number <= 100:
        return number
    return None


def _restore_cut_word(value: str, text_input: str | None) -> str:
    """Undo the sentence matcher cutting a word ending into a following keyword.

    German sentences end in an optional "um" ("schalte ... auf HDMI 2 um"),
    and the matcher can split "Maximum" or "Medium" into "Maxim"/"Medi" + "um".
    """
    if not text_input:
        return value
    match = re.search(
        rf"(?<!\w){re.escape(value.strip())}(\w+)", text_input, re.IGNORECASE
    )
    if match:
        return value.strip() + match.group(1)
    return value


async def _async_set_volume(
    intent_obj: intent.Intent, level: int
) -> intent.IntentResponse:
    """Hand a volume request over to Home Assistant's own volume intent."""
    slots = {
        key: {"value": intent_obj.slots[key]["value"]}
        for key in ("name", "area", "floor", "preferred_area_id", "preferred_floor_id")
        if key in intent_obj.slots
    }
    slots[ATTR_MEDIA_VOLUME_LEVEL] = {"value": level}
    response = await intent.async_handle(
        intent_obj.hass,
        intent_obj.platform,
        INTENT_SET_VOLUME,
        slots,
        intent_obj.text_input,
        intent_obj.context,
        intent_obj.language,
        assistant=intent_obj.assistant,
        device_id=intent_obj.device_id,
        satellite_id=intent_obj.satellite_id,
        conversation_agent_id=intent_obj.conversation_agent_id,
    )
    # Our sentences' response template talks about sources, so say it here.
    if not response.speech and response.response_type != intent.IntentResponseType.ERROR:
        response.async_set_speech(_message(intent_obj.language, "volume_set"))
    return response


def _entity_area_id(hass: HomeAssistant, entity_id: str) -> str | None:
    """Return the area of an entity, falling back to its device's area."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (device := dr.async_get(hass).async_get(entry.device_id)):
        return device.area_id
    return None


class SelectSourceIntentHandler(intent.ServiceIntentHandler):
    """Select the input source of a media player."""

    def __init__(self) -> None:
        """Create the handler."""
        super().__init__(
            INTENT_SELECT_SOURCE,
            MEDIA_PLAYER_DOMAIN,
            SERVICE_SELECT_SOURCE,
            required_domains={MEDIA_PLAYER_DOMAIN},
            required_features=MediaPlayerEntityFeature.SELECT_SOURCE,
            required_slots={
                ATTR_SOURCE: intent.IntentSlotInfo(
                    description=(
                        "Name of the input source to switch to, "
                        "for example HDMI 1, TV, Bluetooth or Spotify"
                    ),
                    value_schema=vol.All(cv.string, vol.Length(min=1)),
                )
            },
            description=(
                "Selects the input source of a media player, such as a TV, "
                "receiver or speaker"
            ),
            platforms={MEDIA_PLAYER_DOMAIN},
            device_classes={MediaPlayerDeviceClass},
        )

    async def async_handle_states(
        self,
        intent_obj: intent.Intent,
        match_result: intent.MatchTargetsResult,
        match_constraints: intent.MatchTargetsConstraints,
        match_preferences: intent.MatchTargetsPreferences | None = None,
    ) -> intent.IntentResponse:
        """Narrow the matched players down, then select the source."""
        hass = intent_obj.hass
        requested = _restore_cut_word(
            intent_obj.slots[ATTR_SOURCE]["value"], intent_obj.text_input
        )
        intent_obj.slots[ATTR_SOURCE]["value"] = requested

        resolved: dict[str, str] = {}
        for state in match_result.states:
            source = match_source(
                requested, state.attributes.get(ATTR_INPUT_SOURCE_LIST) or []
            )
            if source is not None:
                resolved[state.entity_id] = source

        if not resolved and (level := volume_level(requested)) is not None:
            # "stelle den Fernseher auf 50" / "... auf maximum" is a volume.
            return await _async_set_volume(intent_obj, level)

        if not resolved:
            return _error_response(
                intent_obj,
                _no_source_message(
                    intent_obj.language, requested, match_result.states
                ),
            )

        candidates = [s for s in match_result.states if s.entity_id in resolved]

        targeted = (
            match_constraints.name
            or match_constraints.area_name
            or match_constraints.floor_name
        )
        if not targeted and len(candidates) > 1:
            candidates = _pick_untargeted(hass, candidates, match_preferences)
            if len(candidates) > 1:
                names = ", ".join(sorted(s.name for s in candidates))
                return _error_response(
                    intent_obj,
                    _message(intent_obj.language, "ambiguous", players=names),
                )

        # The base class reports and acts on match_result.states.
        match_result.states[:] = candidates

        response = await super().async_handle_states(
            intent_obj, match_result, match_constraints, match_preferences
        )
        response.async_set_speech_slots(
            {ATTR_SOURCE: resolved[candidates[0].entity_id]}
        )
        return response

    async def async_call_service(
        self, domain: str, service: str, intent_obj: intent.Intent, state: State
    ) -> None:
        """Call select_source with the source name the player knows."""
        source = match_source(
            intent_obj.slots[ATTR_SOURCE]["value"],
            state.attributes.get(ATTR_INPUT_SOURCE_LIST) or [],
        )
        await self._run_then_background(
            intent_obj.hass.async_create_task_internal(
                intent_obj.hass.services.async_call(
                    domain,
                    service,
                    {"entity_id": state.entity_id, ATTR_INPUT_SOURCE: source},
                    context=intent_obj.context,
                    blocking=True,
                ),
                f"intent_call_service_{domain}_{service}",
            )
        )


def _pick_untargeted(
    hass: HomeAssistant,
    candidates: list[State],
    preferences: intent.MatchTargetsPreferences | None,
) -> list[State]:
    """Narrow the players when the user named none ("switch input to HDMI 1")."""
    if preferences and preferences.area_id:
        in_area = [
            s
            for s in candidates
            if _entity_area_id(hass, s.entity_id) == preferences.area_id
        ]
        if in_area:
            candidates = in_area

    if len(candidates) > 1:
        active = [
            s
            for s in candidates
            if s.state not in (STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN)
        ]
        if active:
            candidates = active

    return candidates


def _error_response(intent_obj: intent.Intent, message: str) -> intent.IntentResponse:
    """Return an error the user hears as-is.

    A raised IntentHandleError would be replaced by a generic message in Assist.
    """
    response = intent_obj.create_response()
    response.async_set_error(intent.IntentResponseErrorCode.FAILED_TO_HANDLE, message)
    return response


def _no_source_message(language: str | None, requested: str, states: list[State]) -> str:
    if len(states) != 1:
        return _message(language, "none_has_source", source=requested)
    state = states[0]
    sources = state.attributes.get(ATTR_INPUT_SOURCE_LIST) or []
    if not sources:
        return _message(language, "no_sources", player=state.name)
    text = _message(
        language,
        "no_source",
        player=state.name,
        source=requested,
        sources=", ".join(sources),
    )
    if current := state.attributes.get(ATTR_INPUT_SOURCE):
        text += _message(language, "current", current=current)
    return text


async def async_setup_intents(hass: HomeAssistant) -> None:
    """Register the intents."""
    intent.async_register(hass, SelectSourceIntentHandler())


def async_remove_intents(hass: HomeAssistant) -> None:
    """Unregister the intents."""
    intent.async_remove(hass, INTENT_SELECT_SOURCE)
