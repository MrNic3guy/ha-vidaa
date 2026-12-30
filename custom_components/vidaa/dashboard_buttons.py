"""Optional native Home Assistant buttons for VIDAA dashboard controls."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .dashboard_shortcuts import (
    MAX_APP_SHORTCUTS,
    REMOTE_SHORTCUTS,
    AppShortcut,
    RemoteShortcut,
    discover_app_shortcuts,
)
from .entity import VidaaEntity
from .helpers import check_client_command_readiness
from .icons import get_app_icon

if TYPE_CHECKING:
    from . import VidaaConfigEntry
    from .client import VidaaClient


class VidaaDashboardButton(VidaaEntity, ButtonEntity):
    """A normal control entity, available only while the TV can accept commands."""

    @property
    def available(self) -> bool:
        return (
            super().available
            and self._client.connected is True
            and self._client.is_on is True
            and self._client.auth_failed is not True
        )

    async def async_added_to_hass(self) -> None:
        self._client.register_connected_callback(self._handle_update)
        self._client.register_disconnected_callback(self._handle_update)
        self._client.register_state_callback(self._handle_update)
        self._client.register_auth_failed_callback(self._handle_update)

    async def async_will_remove_from_hass(self) -> None:
        self._client.unregister_connected_callback(self._handle_update)
        self._client.unregister_disconnected_callback(self._handle_update)
        self._client.unregister_state_callback(self._handle_update)
        self._client.unregister_auth_failed_callback(self._handle_update)

    def _handle_update(self, *_args: Any) -> None:
        self._schedule_ha_update()


class VidaaRemoteShortcutButton(VidaaDashboardButton):
    """Send exactly one of the known remote control keys."""

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry, shortcut: RemoteShortcut) -> None:
        super().__init__(client, entry)
        self._shortcut = shortcut
        self._attr_unique_id = f"{self._entry_id}_remote_button_{shortcut.suffix}"
        self._attr_translation_key = f"remote_button_{shortcut.suffix}"
        self._attr_icon = shortcut.icon

    async def async_press(self) -> None:
        check_client_command_readiness(self._client, require_on=True)
        if not await self._client.async_send_key(self._shortcut.key):
            raise HomeAssistantError(
                f"Failed to send remote key {self._shortcut.key}",
                translation_domain=DOMAIN,
                translation_key="send_key_failed",
                translation_placeholders={"key": self._shortcut.key, "error": "command delivery failed"},
            )


class VidaaAppShortcutButton(VidaaDashboardButton):
    """Launch a reported app through the existing authenticated MQTT connection."""

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry, key: str, app: AppShortcut) -> None:
        super().__init__(client, entry)
        self._app: AppShortcut | None = app
        self._attr_unique_id = f"{self._entry_id}_app_button_{key}"
        self._attr_name = app.name
        self._attr_icon = get_app_icon(app.name)

    @property
    def available(self) -> bool:
        return super().available and self._app is not None

    def update_app(self, app: AppShortcut | None) -> None:
        """Refresh launch metadata or mark a removed app unavailable."""
        if self._app != app:
            self._app = app
            self._schedule_ha_update()

    async def async_press(self) -> None:
        check_client_command_readiness(self._client, require_on=True)
        app = self._app
        if app is None:
            raise HomeAssistantError(
                "App is no longer reported by the TV",
                translation_domain=DOMAIN,
                translation_key="launch_app_failed",
                translation_placeholders={"app_name": self._attr_name, "error": "app is no longer reported by the TV"},
            )
        # The URL is only passed as TV launch metadata, never fetched by HA.
        if not await self._client.async_launch_app(app.app_id, app.name, app.url):
            raise HomeAssistantError(
                f"Failed to launch {app.name}",
                translation_domain=DOMAIN,
                translation_key="launch_app_failed",
                translation_placeholders={"app_name": app.name, "error": "command delivery failed"},
            )


def add_dashboard_buttons(
    client: VidaaClient,
    entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Register controls and discover app buttons as app lists arrive."""
    async_add_entities([VidaaRemoteShortcutButton(client, entry, shortcut) for shortcut in REMOTE_SHORTCUTS])
    added: dict[str, VidaaAppShortcutButton] = {}
    active = True

    def on_applist(_data: Any) -> None:
        if not active:
            return
        apps = discover_app_shortcuts(client.apps)
        new_entities: list[ButtonEntity] = []
        for key, entity in added.items():
            entity.update_app(apps.get(key))
        for key, app in apps.items():
            if key in added:
                continue
            # Bound dynamic entities for the entire loaded config entry, not just
            # one list, even if the TV repeatedly changes its app catalog.
            if len(added) >= MAX_APP_SHORTCUTS:
                break
            entity = VidaaAppShortcutButton(client, entry, key, app)
            added[key] = entity
            new_entities.append(entity)
        if new_entities:
            async_add_entities(new_entities)

    def unsubscribe() -> None:
        nonlocal active
        active = False
        client.unregister_applist_callback(on_applist)

    client.register_applist_callback(on_applist)
    entry.async_on_unload(unsubscribe)
    on_applist(None)
