"""Service call execution handlers for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..const import (
    ATTR_APP,
    ATTR_APP_ID,
    ATTR_APP_NAME,
    ATTR_DELAY,
    ATTR_KEY,
    ATTR_REPEAT,
    ATTR_SEQUENCE,
    ATTR_URL,
    DOMAIN,
    POWER_KEYS,
    SERVICE_LAUNCH_APP,
    SERVICE_SEND_KEY,
    SERVICE_SEND_KEY_SEQUENCE,
)
from ..helpers import async_ensure_tv_on, async_turn_on_entry, check_client_command_readiness
from ..tv.app_launch import build_app_launch_payload, catalog_app_id, is_explicit_app_url
from ..tv.navigation import match_app
from .app_catalog import cached_app_catalog
from .dispatch import async_dispatch_to_clients
from .handlers_media import (
    _with_failures,
    handle_change_channel,
    handle_send_text_input,
    handle_set_sound_setting,
)
from .target import _find_entry_for_client, _resolve_service_targets, parse_key_sequence

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "handle_change_channel",
    "handle_launch_app",
    "handle_list_apps",
    "handle_send_key",
    "handle_send_key_sequence",
    "handle_send_text_input",
    "handle_set_sound_setting",
]


async def handle_send_key(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle send_key service call."""
    key = call.data.get(ATTR_KEY)
    repeat = call.data.get(ATTR_REPEAT, 1)
    delay = call.data.get(ATTR_DELAY, 0.2)
    target_clients = _resolve_service_targets(hass, call)
    is_power_key = str(key).strip().lower() in POWER_KEYS

    async def _run(client: Any) -> str:
        if getattr(client, "auth_failed", False) is True:
            raise HomeAssistantError(
                "Authentication required: Re-pair TV in Settings > Integrations.",
                translation_domain=DOMAIN,
                translation_key="auth_required",
            )
        if getattr(client, "connected", True) is False:
            raise HomeAssistantError(
                f"Failed to send key {key}: TV is disconnected",
                translation_domain=DOMAIN,
                translation_key="send_key_failed",
                translation_placeholders={"key": str(key), "error": "TV is disconnected"},
            )
        if not is_power_key and getattr(client, "is_on", True) is False:
            raise HomeAssistantError(
                "Cannot perform action: TV is currently turned off.",
                translation_domain=DOMAIN,
                translation_key="device_off",
            )
        for i in range(repeat):
            if i > 0 and delay > 0:
                await asyncio.sleep(delay)
            try:
                res = await client.async_send_command(key)
                if res is False:
                    raise ConnectionError(f"Command execution failed for {key}")
            except Exception as err:
                raise HomeAssistantError(
                    f"Failed to send key {key}: {err}",
                    translation_domain=DOMAIN,
                    translation_key="send_key_failed",
                    translation_placeholders={"key": str(key), "error": str(err)},
                ) from err
        return getattr(client, "ip", "unknown")

    succeeded, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_SEND_KEY)
    return _with_failures(
        {"key": key, "repeat": repeat, "targets": succeeded, "count": len(succeeded)},
        failures,
    )


async def handle_send_key_sequence(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle send_key_sequence service call."""
    raw_sequence = call.data.get(ATTR_SEQUENCE)
    delay = float(call.data.get(ATTR_DELAY, 0.3))
    target_clients = _resolve_service_targets(hass, call)
    sequence = parse_key_sequence(raw_sequence)

    if not sequence:
        raise ServiceValidationError(
            "No valid keys provided in sequence.",
            translation_domain=DOMAIN,
            translation_key="empty_key_sequence",
        )

    async def _run(client: Any) -> str:
        check_client_command_readiness(client, require_on=True)
        for i, key in enumerate(sequence):
            if i > 0 and delay > 0:
                await asyncio.sleep(delay)
            try:
                res = await client.async_send_command(key)
                if res is False:
                    raise ConnectionError(f"Command execution failed for {key}")
            except Exception as err:
                raise HomeAssistantError(
                    f"Failed to execute key sequence at step {key}: {err}",
                    translation_domain=DOMAIN,
                    translation_key="send_key_sequence_failed",
                    translation_placeholders={"key": str(key), "error": str(err)},
                ) from err
        return getattr(client, "ip", "unknown")

    succeeded, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_SEND_KEY_SEQUENCE)
    return _with_failures(
        {"sequence": sequence, "delay": delay, "targets": succeeded, "count": len(succeeded)},
        failures,
    )


async def handle_launch_app(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle launch_app service call."""
    app = str(call.data.get(ATTR_APP) or "").strip()
    requested_app_id = str(call.data.get(ATTR_APP_ID) or "").strip()
    target_clients = _resolve_service_targets(hass, call, require_connected=False)

    async def _run(client: Any) -> dict[str, Any]:
        entry = _find_entry_for_client(hass, client)
        turn_on_coro = (
            (lambda c=client, e=entry: async_turn_on_entry(hass, e, c, context=getattr(call, "context", None)))
            if entry is not None
            else None
        )
        await async_ensure_tv_on(
            client,
            turn_on_coro=turn_on_coro,
            action_description=f"launching app '{app or requested_app_id}'",
        )

        apps_list = getattr(client, "apps", None)
        matched_app = None
        if isinstance(apps_list, list):
            if requested_app_id:
                # An explicit ID takes priority over a conflicting display name.
                matched_app = next(
                    (
                        item for item in apps_list
                        if isinstance(item, dict)
                        and catalog_app_id(item).casefold() == requested_app_id.casefold()
                    ),
                    None,
                )
            if matched_app is None and app:
                matched_app = match_app(apps_list, app)

        if matched_app:
            app_id = catalog_app_id(matched_app)
            app_name = str(matched_app.get("name") or matched_app.get("appName") or "")
            app_url = str(matched_app.get("url") or matched_app.get("appUrl") or "")
        else:
            if not (requested_app_id or call.data.get(ATTR_URL) or is_explicit_app_url(app)):
                raise ServiceValidationError(
                    "App not found in the TV catalog. Use vidaa.list_apps or provide an explicit URL or app ID.",
                    translation_domain=DOMAIN,
                    translation_key="app_not_found",
                )
            app_id = ""
            app_name = app or requested_app_id or str(call.data.get(ATTR_URL) or "")
            app_url = app if is_explicit_app_url(app) else ""

        app_id = requested_app_id or app_id
        app_name = str(call.data.get(ATTR_APP_NAME) or app_name)
        app_url = str(call.data.get(ATTR_URL) or app_url)

        payload = build_app_launch_payload(apps_list, app_id, app_name, app_url)
        try:
            res = await client.async_launch_app(app_id, app_name, app_url)
            if res is False:
                raise ConnectionError(f"App launch command failed for {app_name}")
        except Exception as err:
            raise HomeAssistantError(
                f"Failed to launch app {app_name}: {err}",
                translation_domain=DOMAIN,
                translation_key="launch_app_failed",
                translation_placeholders={"app_name": str(app_name), "error": str(err)},
            ) from err

        return {
            "ip": getattr(client, "ip", "unknown"),
            "app_name": app_name,
            "app_id": app_id,
            "app_url": app_url,
            "url_type": payload["urlType"],
            **({"store_type": payload["storeType"]} if "storeType" in payload else {}),
        }

    launched, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_LAUNCH_APP)
    return _with_failures(
        {"app": app or requested_app_id or call.data.get(ATTR_URL), "targets": launched, "count": len(launched)},
        failures,
    )


async def handle_list_apps(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Return cached metadata only for explicitly selected TVs."""
    selectors = (
        "entity_id",
        "device_id",
        "area_id",
        "floor_id",
        "label_id",
        "entry_id",
        "ip_address",
        "ip",
        "mac_address",
        "mac",
    )
    entity_ids = call.data.get("entity_id") or []
    if isinstance(entity_ids, str):
        entity_ids = [entity_ids]
    if not any(call.data.get(key) for key in selectors) or any(
        item.strip().lower() == "all" for item in entity_ids
    ):
        raise ServiceValidationError(
            "Select a specific VIDAA TV to list apps; 'all' is not supported.",
            translation_domain=DOMAIN,
            translation_key="list_apps_target_required",
        )

    clients = _resolve_service_targets(hass, call, require_connected=False)
    targets = [cached_app_catalog(client) for client in clients]
    return {"targets": targets, "count": len(targets)}
