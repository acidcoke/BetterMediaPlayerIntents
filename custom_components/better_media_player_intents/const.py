"""Constants for Better Media Player Intents."""

DOMAIN = "better_media_player_intents"

INTENT_SELECT_SOURCE = "BetterMediaPlayerSelectSource"

ATTR_SOURCE = "source"

# File name used when installing the bundled sentences into
# <config>/custom_sentences/<language>/.
SENTENCES_FILE_NAME = f"{DOMAIN}.yaml"

# Automation trigger option: only fire for these intents.
CONF_INTENT_TYPE = "intent_type"
