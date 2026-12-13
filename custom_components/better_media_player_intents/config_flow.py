"""Config flow for Better Media Player Intents."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class BetterMediaPlayerIntentsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow. There is nothing to configure."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the entry after the user confirms."""
        if user_input is not None:
            return self.async_create_entry(title="Better Media Player Intents", data={})
        return self.async_show_form(step_id="user")
