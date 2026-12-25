"""Remote platform for VIDAA Smart TV integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.components.remote import RemoteEntity, RemoteEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VidaaClient
from .const import (
    CONF_ENABLE_CEC_NAMES,
    CONF_INCLUDE_APPS_IN_SOURCES,
    CONF_SOURCES,
    DEFAULT_ENABLE_CEC_NAMES,
    DEFAULT_INCLUDE_APPS_IN_SOURCES,
    DOMAIN,
)
from .entity import VidaaEntity
from .helpers import async_ensure_tv_on, async_turn_on_entry
from .remote_commands import async_execute_remote_commands
from .tv.media import async_execute_select_source, build_media_player_current_source, build_media_player_source_list

if TYPE_CHECKING:
    from . import VidaaConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


class VidaaRemote(VidaaEntity, RemoteEntity):
    """VIDAA Remote entity."""

    _attr_name = None
    _attr_translation_key = "remote"
    _attr_supported_features = RemoteEntityFeature.ACTIVITY

    def __init__(
        self,
        client: VidaaClient,
        entry: VidaaConfigEntry,
    ) -> None:
        super().__init__(client=client, entry=entry)
        self._attr_unique_id = f"{self._entry_id}_remote"

    async def async_added_to_hass(self) -> None:
        """Register callbacks and query initial state when entity is added to hass."""
        self._client.register_connected_callback(self._handle_connected)
        self._client.register_state_callback(self._handle_state_update)
        self._client.register_volume_callback(self._handle_update)
        self._client.register_sourcelist_callback(self._handle_update)
        self._client.register_applist_callback(self._handle_update)
        self._client.register_disconnected_callback(self._handle_disconnected)
        self._client.register_auth_failed_callback(self._handle_update)

    async def async_will_remove_from_hass(self) -> None:
        """Unregister callbacks when entity is removed."""
        self._client.unregister_connected_callback(self._handle_connected)
        self._client.unregister_state_callback(self._handle_state_update)
        self._client.unregister_volume_callback(self._handle_update)
        self._client.unregister_sourcelist_callback(self._handle_update)
        self._client.unregister_applist_callback(self._handle_update)
        self._client.unregister_disconnected_callback(self._handle_disconnected)
        self._client.unregister_auth_failed_callback(self._handle_update)

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return self._attr_unique_id

    @property
    def is_on(self) -> bool:
        """Return true if TV is on."""
        return bool(self._client and self._client.connected and self._client.is_on)

    @property
    def available(self) -> bool:
        """Return true if remote is available."""
        if getattr(self._client, "auth_failed", False) is True:
            return False
        return bool(self._entry_id and (self._client.access_token or self._mac))

    async def _async_exec(self, func: Any, *args: Any) -> Any:
        """Execute a client function."""
        res = func(*args)
        if asyncio.iscoroutine(res):
            return await res
        return res

    @property
    def supported_features(self) -> RemoteEntityFeature:
        """Flag remote features that are supported."""
        return RemoteEntityFeature.ACTIVITY

    @property
    def current_activity(self) -> str | None:
        """Return the current activity (active app or input source)."""
        if not self.is_on:
            return None
        current_app = getattr(self._client, "current_app", None)
        if isinstance(current_app, str) and current_app:
            return current_app
        enable_cec = self._options.get(CONF_ENABLE_CEC_NAMES, DEFAULT_ENABLE_CEC_NAMES)
        raw_source = getattr(self._client, "current_source", None)
        conn_dev = getattr(self._client, "connected_device", None)
        return build_media_player_current_source(raw_source, conn_dev, enable_cec)

    @property
    def activity_list(self) -> list[str] | None:
        """Return list of available activities (applications and input sources)."""
        enable_cec = self._options.get(CONF_ENABLE_CEC_NAMES, DEFAULT_ENABLE_CEC_NAMES)
        include_apps = self._options.get(CONF_INCLUDE_APPS_IN_SOURCES, DEFAULT_INCLUDE_APPS_IN_SOURCES)
        configured_sources = self._options.get(CONF_SOURCES)
        sources_dict = getattr(self._client, "source_dict", {}) or {}
        apps_dict = getattr(self._client, "app_dict", {}) or {}
        raw_source = getattr(self._client, "current_source", None)
        conn_dev = getattr(self._client, "connected_device", None)
        return build_media_player_source_list(
            source_dict=sources_dict,
            app_dict=apps_dict,
            current_source=raw_source,
            connected_device=conn_dev,
            enable_cec=enable_cec,
            include_apps=include_apps,
            configured_sources=configured_sources,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the TV on and optionally launch an activity."""
        await async_turn_on_entry(
            getattr(self, "hass", None),
            self._entry,
            self._client,
            fallback_mac=self._mac,
            context=getattr(self, "_context", None),
        )

        activity = kwargs.get("activity")
        if activity:
            await async_ensure_tv_on(
                self._client,
                turn_on_coro=lambda: None,
                action_description=f"selecting activity '{activity}'",
            )
            sources = getattr(self._client, "source_dict", {}) or {}
            apps = getattr(self._client, "app_dict", {}) or {}
            res = await async_execute_select_source(self._client, sources, apps, str(activity))
            if res is False:
                raise HomeAssistantError(
                    f"Failed to launch activity {activity}: command delivery failed",
                    translation_domain=DOMAIN,
                    translation_key="launch_app_failed",
                    translation_placeholders={"app_name": str(activity), "error": "command delivery failed"},
                )

        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the TV off."""
        if getattr(self._client, "auth_failed", False) is True:
            raise HomeAssistantError(
                "Authentication required: Re-pair TV in Settings > Integrations.",
                translation_domain=DOMAIN,
                translation_key="auth_required",
            )
        if getattr(self._client, "connected", True) is False and getattr(self._client, "is_on", True):
            raise HomeAssistantError(
                "TV offline: Device unreachable.",
                translation_domain=DOMAIN,
                translation_key="not_connected",
            )
        if not getattr(self._client, "is_on", True):
            return
        success = await self._client.async_turn_off()
        if success is False:
            raise HomeAssistantError(
                "Failed to send power off command to TV",
                translation_domain=DOMAIN,
                translation_key="send_key_failed",
                translation_placeholders={"key": "KEY_POWER", "error": "command delivery failed"},
            )
        self.async_write_ha_state()

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send a list of commands to the TV."""
        await async_execute_remote_commands(self._client, self._options, command, **kwargs)

    def _handle_update(self, *args: Any) -> None:
        """Handle state update from TV."""
        self._schedule_ha_update()

    _handle_connected = _handle_update
    _handle_disconnected = _handle_update

    def _handle_state_update(self, data: dict[str, Any]) -> None:
        if isinstance(data, dict) and self._client and "statetype" in data:
            statetype_l = str(data["statetype"]).lower()
            if "off" in statetype_l or statetype_l == "fake_sleep_0":
                self._client.is_on = False
                self._client._last_power_toggle_time = 0.0
            elif statetype_l in (
                "fake_sleep_1",
                "screensaver",
                "screen_saver",
                "app",
                "launcher",
                "remote_launcher",
                "sourceswitch",
                "livetv",
            ):
                self._client.is_on = True
        self._handle_update()


HisenseVidaaRemote = VidaaRemote


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the VIDAA remote entity."""
    client: VidaaClient = config_entry.runtime_data.client
    async_add_entities([VidaaRemote(client=client, entry=config_entry)])
