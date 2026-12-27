"""Remote command execution helpers for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_KEY_DELAY,
    CONF_KEY_REPEAT,
    DEFAULT_KEY_DELAY,
    DEFAULT_KEY_REPEAT,
    DOMAIN,
    POWER_KEYS,
)
from .helpers import check_client_command_readiness

if TYPE_CHECKING:
    from .client import VidaaClient

# Home Assistant's remote.send_command schema *always* supplies num_repeats
# (default 1), so a plain kwargs.get() would permanently shadow the key_repeat
# option. Treat the service default as "caller left it unset".
SERVICE_DEFAULT_NUM_REPEATS = 1


async def async_execute_remote_commands(
    client: VidaaClient,
    options: Mapping[str, Any],
    command: Iterable[str],
    **kwargs: Any,
) -> None:
    """Execute one or more remote commands with repeat, delay, and hold-emulation support."""
    commands = list(command)
    has_power_key = any(str(c).strip().lower() in POWER_KEYS for c in commands)
    check_client_command_readiness(client, require_on=not has_power_key)

    try:
        default_delay = float(options.get(CONF_KEY_DELAY, DEFAULT_KEY_DELAY))
    except (ValueError, TypeError):
        default_delay = DEFAULT_KEY_DELAY

    try:
        default_repeats = int(options.get(CONF_KEY_REPEAT, DEFAULT_KEY_REPEAT))
    except (ValueError, TypeError):
        default_repeats = DEFAULT_KEY_REPEAT

    raw_repeats = kwargs.get("num_repeats", default_repeats)
    try:
        num_repeats = int(raw_repeats)
    except (ValueError, TypeError):
        num_repeats = default_repeats

    if num_repeats == SERVICE_DEFAULT_NUM_REPEATS:
        num_repeats = default_repeats

    try:
        delay_secs = float(kwargs.get("delay_secs", default_delay))
    except (ValueError, TypeError):
        delay_secs = default_delay

    try:
        hold_secs = float(kwargs.get("hold_secs", 0.0))
    except (ValueError, TypeError):
        hold_secs = 0.0

    for repeat_idx in range(num_repeats):
        for cmd_idx, single_cmd in enumerate(commands):
            if hold_secs and hold_secs > 0:
                cmd_lower = single_cmd.strip().lower()
                if cmd_lower in ("ok", "enter", "select", "key_ok"):
                    res = await client.async_send_key("KEY_OK_LONG_PRESS")
                elif cmd_lower in ("mute", "key_mute"):
                    res = await client.async_send_key("KEY_MUTE_LONG_PRESS")
                else:
                    # Emulate key hold by rapid repetition over hold_secs
                    steps = max(1, round(hold_secs / 0.1))
                    res = True
                    for _ in range(steps):
                        step_res = await client.async_send_command(single_cmd)
                        if step_res is False:
                            res = False
                            break
                        await asyncio.sleep(0.1)
            else:
                res = await client.async_send_command(single_cmd)

            if res is False:
                raise HomeAssistantError(
                    f"Failed to send remote command {single_cmd}: command delivery failed",
                    translation_domain=DOMAIN,
                    translation_key="send_key_failed",
                    translation_placeholders={"key": str(single_cmd), "error": "command delivery failed"},
                )

            if delay_secs > 0 and not (repeat_idx == num_repeats - 1 and cmd_idx == len(commands) - 1):
                await asyncio.sleep(delay_secs)
