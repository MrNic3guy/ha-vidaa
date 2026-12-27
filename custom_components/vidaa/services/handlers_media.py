"""Channel, sound, and text-input service call handlers for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from ..const import (
    ATTR_ACTION,
    ATTR_CHANNEL,
    ATTR_CONFIRM,
    ATTR_DELAY,
    ATTR_MENU_ID,
    ATTR_MENU_VALUE,
    ATTR_TEXT,
    DOMAIN,
    SERVICE_CHANGE_CHANNEL,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SET_SOUND_SETTING,
)
from ..helpers import check_client_command_readiness
from .dispatch import async_dispatch_to_clients
from .target import _resolve_service_targets


def _with_failures(payload: dict[str, Any], failures: list[dict[str, str]]) -> dict[str, Any]:
    """Attach partial-failure details only when at least one multi-TV target failed."""
    if failures:
        payload["failed"] = failures
    return payload


async def handle_change_channel(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle change_channel service call by tuning by channel_param or numeric digits."""
    raw_channel = str(call.data.get(ATTR_CHANNEL, "")).strip()
    confirm = bool(call.data.get(ATTR_CONFIRM, True))
    delay = float(call.data.get(ATTR_DELAY, 0.25))
    target_clients = _resolve_service_targets(hass, call)

    digits = [ch for ch in raw_channel if ch.isdigit()]
    tokens = [ch for ch in raw_channel if ch.isdigit() or ch in (".", "-")]

    def _find_channel_match(client: Any) -> tuple[str | None, str]:
        for ch in getattr(client, "channels", []) or []:
            if not isinstance(ch, dict):
                continue
            ch_num = str(ch.get("channel_num") or ch.get("num") or ch.get("number") or "").strip()
            ch_name = str(ch.get("channel_name") or ch.get("name") or "").strip().lower()
            param = str(ch.get("channel_param") or "").strip()
            if ch_num == raw_channel or (ch_name and ch_name == raw_channel.lower()):
                return (param or None), ch_num
        return None, ""

    if not digits and not any(_find_channel_match(c)[0] or _find_channel_match(c)[1] for c in target_clients):
        raise ServiceValidationError(
            f"Channel {raw_channel} contains no valid digits.",
            translation_domain=DOMAIN,
            translation_key="invalid_channel_digits",
            translation_placeholders={"channel": raw_channel},
        )

    async def _run(client: Any) -> str:
        check_client_command_readiness(client, require_on=True)
        matched_param, matched_num = _find_channel_match(client)
        if (
            matched_param
            and hasattr(client, "async_change_channel_param")
            and await client.async_change_channel_param(matched_param)
        ):
            return getattr(client, "ip", "unknown")

        effective_tokens = (
            [ch for ch in matched_num if ch.isdigit() or ch in (".", "-")] if matched_num and not digits else tokens
        )
        if not effective_tokens:
            raise HomeAssistantError(
                f"Channel {raw_channel} is not available on TV at {getattr(client, 'ip', 'unknown')}.",
                translation_domain=DOMAIN,
                translation_key="invalid_channel_digits",
                translation_placeholders={"channel": raw_channel},
            )
        for i, token in enumerate(effective_tokens):
            if i > 0 and delay > 0:
                await asyncio.sleep(delay)
            key = "KEY_CHANNELDOT" if token in (".", "-") else f"KEY_{token}"
            try:
                res = await client.async_send_command(key)
                if res is False:
                    raise ConnectionError(f"Command execution failed for {key}")
            except Exception as err:
                raise HomeAssistantError(
                    f"Failed to send channel digit {token}: {err}",
                    translation_domain=DOMAIN,
                    translation_key="change_channel_digit_failed",
                    translation_placeholders={"digit": str(token), "error": str(err)},
                ) from err

        if confirm:
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                res = await client.async_send_command("KEY_OK")
                if res is False:
                    raise ConnectionError("Command execution failed for KEY_OK")
            except Exception as err:
                raise HomeAssistantError(
                    f"Failed to send channel confirm command: {err}",
                    translation_domain=DOMAIN,
                    translation_key="change_channel_confirm_failed",
                    translation_placeholders={"error": str(err)},
                ) from err
        return getattr(client, "ip", "unknown")

    succeeded, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_CHANGE_CHANNEL)
    return _with_failures(
        {"channel": raw_channel, "digits": digits, "confirmed": confirm, "targets": succeeded, "count": len(succeeded)},
        failures,
    )


async def handle_set_sound_setting(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle set_sound_setting service call."""
    menu_id = call.data.get(ATTR_MENU_ID)
    menu_val = call.data.get(ATTR_MENU_VALUE)
    target_clients = _resolve_service_targets(hass, call)

    async def _run(client: Any) -> str:
        check_client_command_readiness(client, require_on=True)
        try:
            res = await client.async_set_sound_setting(menu_id, menu_val)
            if res is False:
                raise ConnectionError(f"Sound setting update failed for menu_id {menu_id}")
        except Exception as err:
            raise HomeAssistantError(
                f"Failed to set sound setting (menu_id={menu_id}): {err}",
                translation_domain=DOMAIN,
                translation_key="set_sound_setting_failed",
                translation_placeholders={"menu_id": str(menu_id), "error": str(err)},
            ) from err
        return getattr(client, "ip", "unknown")

    succeeded, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_SET_SOUND_SETTING)
    return _with_failures(
        {"menu_id": menu_id, "menu_value": menu_val, "targets": succeeded, "count": len(succeeded)},
        failures,
    )


async def handle_send_text_input(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Handle send_text_input service call."""
    text = call.data.get(ATTR_TEXT, "")
    action = call.data.get(ATTR_ACTION, "insert")
    target_clients = _resolve_service_targets(hass, call)

    async def _run(client: Any) -> str:
        check_client_command_readiness(client, require_on=True)
        try:
            res = await client.async_send_text_input(text, action)
            if res is False:
                raise ConnectionError("Text input delivery failed")
        except Exception as err:
            raise HomeAssistantError(
                f"Failed to send text input: {err}",
                translation_domain=DOMAIN,
                translation_key="send_text_input_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        return getattr(client, "ip", "unknown")

    succeeded, failures = await async_dispatch_to_clients(target_clients, _run, SERVICE_SEND_TEXT_INPUT)
    return _with_failures(
        {"text": text, "action": action, "targets": succeeded, "count": len(succeeded)},
        failures,
    )
