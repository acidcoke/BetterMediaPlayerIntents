# Better Media Player Intents

A Home Assistant integration that adds the Assist voice intents media players are missing.
It starts with one: **selecting the input source**.

> "Switch the living room TV to HDMI 2"
> "Change the input of the receiver to Bluetooth"
> "Switch to PlayStation 5" (from a voice satellite, no player named)
> "Schalte den Fernseher im Wohnzimmer auf HDMI 2"

## What it adds

### `BetterMediaPlayerSelectSource`

Calls `media_player.select_source` on media players that support selecting a source.

- **The spoken source is matched to the player's own `source_list`.** "hdmi one", "HDMI1" and
  "the hdmi 1 input" all become `HDMI 1`; "play station five" becomes `PlayStation 5`; small
  speech-to-text slips ("net flicks") are fuzzy-matched.
- **The player can be named, given by area, or left out.**
  - By name or alias: "switch the bedroom TV to Netflix".
  - By area: "switch the TV in the bedroom to HDMI 1".
  - Left out: only players that have the requested source are considered. If there is still more
    than one, it uses the voice satellite's area, then players that are on. If it still can't tell,
    it asks which one.
- **The errors are useful.** "Receiver has no source called xbox. It has: Tuner, CD, Bluetooth,
  HDMI 1, Phono."
- **LLM agents can use it too.** The intent is registered with Home Assistant, so the Assist API
  offers it as a tool to OpenAI, Anthropic, Ollama and other conversation agents.

Only media players exposed to Assist are matched.

### Automation trigger: an intent was handled

Every intent Assist handles can start an automation: this integration's own, Home Assistant's
built-in ones (`HassTurnOn`, `HassSetVolume`, …) and those of other integrations, whether they
came from a spoken sentence, an LLM conversation agent or a script.

In the automation editor, choose **Add trigger** and search for **Assist intent handled**
(listed under Better Media Player Intents). In YAML:

```yaml
triggers:
  - trigger: better_media_player_intents
    intent_type: HassSetVolume   # optional: one or a list; leave out for every intent
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.intent_type }} on {{ trigger.entity_ids | join(', ') }}"
```

**Only the final intent counts.** When an intent hands the request on to another intent, only the
last one fires the trigger. "Set the receiver to 30" is recognized as
`BetterMediaPlayerSelectSource`, which passes the volume to `HassSetVolume`: the trigger fires once,
for `HassSetVolume`.

The trigger fires when the intent returns an answer, including an error answer ("More than one
media player has that source"); check `trigger.response_type` to tell them apart. It does not fire
when Assist finds no matching device at all.

| Variable | Contents |
| --- | --- |
| `trigger.intent_type` | The intent, e.g. `BetterMediaPlayerSelectSource` |
| `trigger.slots` | Slot values as given to the intent, e.g. `{"name": "Receiver", "source": "cd"}` |
| `trigger.sentence` | What was said, or `None` if the intent was called directly |
| `trigger.language` | Language of the request |
| `trigger.response_type` | `action_done`, `query_answer` or `error` |
| `trigger.error_code` | The error code if `response_type` is `error` |
| `trigger.entity_ids` | Entities the intent acted on |
| `trigger.device_id`, `trigger.satellite_id` | The voice satellite that heard it, if any |
| `trigger.assistant`, `trigger.conversation_agent_id`, `trigger.intent_platform` | Where the request came from |
| `trigger.response` | The full intent response |

The trigger works while the integration is set up.

## Installation

### HACS

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/acidcoke/BetterMediaPlayerIntents` with the type **Integration**.
3. Install **Better Media Player Intents** and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and add **Better Media Player Intents**.

### Manually

Copy `custom_components/better_media_player_intents` into your `config/custom_components/` folder,
restart Home Assistant, then add the integration as in step 4.

## How the sentences are installed

Home Assistant's built-in conversation agent only reads custom sentences from
`config/custom_sentences/<language>/`. When the integration is set up it copies its sentence file
there as `better_media_player_intents.yaml` and reloads the agent; when it is removed, it deletes
that file again. Do not edit that copy: it is overwritten at every start. Put your own sentences
for the intent in a separate file in the same folder, for example:

```yaml
# config/custom_sentences/en/my_sources.yaml
language: en
intents:
  BetterMediaPlayerSelectSource:
    data:
      - sentences:
          - "game time on [the] {name}"
        slots:
          source: "PlayStation 5"
        requires_context:
          domain: media_player
```

## Supported sentences (English)

| Pattern | Example |
| --- | --- |
| (switch\|change\|set\|turn) *player* [input\|source] to *source* | switch the living room tv to hdmi 2 |
| (switch\|change\|set) the (input\|source) (of\|on\|for) *player* to *source* | change the input of the receiver to bluetooth |
| (switch\|change) to *source* on *player* | switch to apple tv on the bedroom tv |
| (select\|choose\|use) *source* (on\|for) *player* | use phono on the receiver |
| *player* (input\|source) *source* | living room tv input hdmi 1 |
| (switch\|change\|set\|turn) the *device* in *area* to *source* | switch the tv in the bedroom to netflix |
| (switch\|change) to *source* in *area* | change to apple tv in the living room |
| (switch\|change\|set) the [*device*] (input\|source) to *source* | switch the input to hdmi 1 |
| (switch\|change\|turn) the *device* to *source* | switch the tv to netflix |

*device* is one of: tv, television, telly, media player, player, receiver, av receiver, amp,
amplifier, speaker, soundbar, sound bar, projector.

## Unterstützte Sätze (Deutsch)

| Muster | Beispiel |
| --- | --- |
| (schalte\|wechsle) *Gerät* auf *Quelle* [um] | schalte den Wohnzimmer Fernseher auf HDMI 2 |
| (stelle\|setze) *Gerät* auf *Quelle* [um] | stelle den Wohnzimmer Fernseher auf Netflix |
| (schalte\|wechsle\|stelle\|setze\|ändere) den Eingang (vom\|beim\|am) *Gerät* auf *Quelle* | wechsle den Eingang vom Receiver auf Bluetooth |
| wechsle zu *Quelle* (auf dem\|beim) *Gerät* | wechsle zu PlayStation 5 auf dem Wohnzimmer Fernseher |
| (wähle\|nimm\|nutze) *Quelle* (beim\|für) *Gerät* | wähle CD beim Receiver |
| *Gerät* auf *Quelle* [umschalten\|stellen\|schalten] | Anlage auf PC |
| *Gerät* (Eingang\|Quelle) *Quelle* | Receiver Eingang Tuner |
| schalte den *Gerätetyp* *Bereich* auf *Quelle* [um] | schalte den Fernseher im Schlafzimmer auf HDMI eins |
| [der] *Gerätetyp* *Bereich* auf *Quelle* | Fernseher im Schlafzimmer auf Netflix |
| wechsle *Bereich* auf *Quelle* | wechsle im Wohnzimmer auf Apple TV |
| schalte den Eingang *Bereich* auf *Quelle* | schalte den Eingang im Schlafzimmer auf Netflix |
| wechsle zu *Quelle* | wechsle zu Bluetooth |
| schalte den *Gerätetyp* auf *Quelle* | schalte den Fernseher auf Netflix |
| [die] *Gerätetyp* auf *Quelle* | Stereoanlage auf Bluetooth |
| [den] Eingang auf *Quelle* | Eingang auf Phono |

*Gerätetyp*: Fernseher, Fernsehgerät, TV, Glotze, Mediaplayer, Player, Receiver, AV-Receiver,
Verstärker, Lautsprecher, Box, Soundbar, Beamer, Projektor, Anlage, Stereoanlage, Musikanlage,
HiFi-Anlage, Heimkino, Heimkinoanlage. Zahlwörter wie „HDMI eins“ werden
erkannt, und Fehlermeldungen kommen auf Deutsch.

Wenn statt einer Quelle eine Lautstärke gesagt wird („stelle den Fernseher auf 50“,
„… auf 30 Prozent“, „… auf maximum“), wird sie an die Lautstärke-Funktion von Home Assistant
weitergegeben. Das gilt auch auf Englisch („set the receiver to 30“).

## Other languages

English and German ship today. To add a language, add
`custom_components/better_media_player_intents/sentences/<language>/select_source.yaml` with the
same intent and slots; pull requests are welcome.

## Notes

- Many TVs ignore a source change while they are off. Turn the TV on first.
- If a player reports no `source_list` while it is off, it can't be matched until it is on.

## Development

```bash
pip install -r requirements_test.txt
pytest
```
