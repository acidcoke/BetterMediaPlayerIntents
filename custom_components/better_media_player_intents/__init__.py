"""Better Media Player Intents: extra Assist intents for media players."""

from __future__ import annotations

import logging
from pathlib import Path
import shutil

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import SENTENCES_FILE_NAME
from .intent import async_remove_intents, async_setup_intents
from .intent_listener import async_install, async_uninstall

_LOGGER = logging.getLogger(__name__)

SENTENCES_DIR = Path(__file__).parent / "sentences"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the intents, install the sentences, report handled intents."""
    await async_setup_intents(hass)
    async_install()
    languages = await hass.async_add_executor_job(_install_sentences, hass)
    await _async_reload_conversation(hass, languages)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unregister the intents and remove the sentences that call them."""
    async_uninstall()
    async_remove_intents(hass)
    languages = await hass.async_add_executor_job(_uninstall_sentences, hass)
    await _async_reload_conversation(hass, languages)
    return True


def _install_sentences(hass: HomeAssistant) -> list[str]:
    """Copy bundled sentences to <config>/custom_sentences.

    Return the languages whose files changed.
    """
    changed: list[str] = []
    for source in SENTENCES_DIR.glob("*/*.yaml"):
        target = Path(
            hass.config.path("custom_sentences", source.parent.name, SENTENCES_FILE_NAME)
        )
        content = source.read_bytes()
        if target.exists() and target.read_bytes() == content:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        _LOGGER.info("Installed sentences at %s", target)
        changed.append(source.parent.name)
    return changed


def _uninstall_sentences(hass: HomeAssistant) -> list[str]:
    changed: list[str] = []
    for target in Path(hass.config.path("custom_sentences")).glob(
        f"*/{SENTENCES_FILE_NAME}"
    ):
        target.unlink()
        changed.append(target.parent.name)
    return changed


async def _async_reload_conversation(hass: HomeAssistant, languages: list[str]) -> None:
    """Make the built-in agent pick up the changed sentences."""
    if not hass.services.has_service("conversation", "reload"):
        return
    for language in languages:
        await hass.services.async_call(
            "conversation", "reload", {"language": language}, blocking=True
        )
