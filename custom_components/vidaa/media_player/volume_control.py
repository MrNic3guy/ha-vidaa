"""Feedback-driven absolute volume control for legacy VIDAA TVs."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)

DIRECT_WAIT = 0.8
FEEDBACK_WAIT = 1.2
STEP_INTERVAL = 0.08
MAX_STEPS = 30
MAX_DURATION = 12.0


def _volume_value(data: Any) -> int | None:
    """Accept only actual volume reports, not mute events or malformed values."""
    if not isinstance(data, dict):
        return None
    if data.get("volume_type", data.get("vol_type")) not in (0, "0", 1, "1", None):
        return None
    value = data.get("volume_value", data.get("volume"))
    if isinstance(value, str) and len(value) <= 3 and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is int and 0 <= value <= 100:
        return value
    return None


class VolumeController:
    """Serialize slider requests and stop older requests before another key press."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._generation = 0

    def cancel(self) -> None:
        """Supersede any running or queued slider request."""
        self._generation += 1

    async def async_set(self, client: Any, target: int) -> bool:
        """Try absolute volume, then use bounded key presses if feedback permits."""
        self.cancel()
        generation = self._generation
        target = max(0, min(100, target))
        async with self._lock:
            if generation != self._generation:
                return True
            try:
                async with asyncio.timeout(MAX_DURATION):
                    return await self._async_set(client, target, generation)
            except TimeoutError:
                _LOGGER.debug("Volume adjustment exceeded its time limit")
                return generation != self._generation

    async def _async_set(self, client: Any, target: int, generation: int) -> bool:
        session = getattr(client, "mqtt_client", None)
        if session is None:
            return False

        def ready() -> bool:
            return (
                generation == self._generation
                and client.mqtt_client is session
                and client.connected is True
                and client.is_on is True
                and client.auth_failed is not True
            )

        if not ready():
            return False

        event = asyncio.Event()
        latest: int | None = None

        def on_volume(data: Any) -> None:
            nonlocal latest
            if (value := _volume_value(data)) is not None:
                latest = value
                event.set()

        async def wait_for_volume(previous: int | None, timeout: float) -> int | None:
            """Wait for a fresh report (or a change from the previous value)."""
            try:
                async with asyncio.timeout(timeout):
                    while True:
                        if latest is not None and latest != previous:
                            return latest
                        event.clear()
                        await event.wait()
            except TimeoutError:
                return None

        client.register_volume_callback(on_volume)
        try:
            if await client.async_set_volume(target) is False:
                return False
            # Give models that support absolute volume time to report the target.
            try:
                async with asyncio.timeout(DIRECT_WAIT):
                    while latest != target:
                        event.clear()
                        await event.wait()
            except TimeoutError:
                pass
            if generation != self._generation:
                return True
            if not ready():
                return False
            if latest == target:
                return True

            # Never start a key sequence from a cached or default volume.
            # The normal getvolume request uses the existing MQTT subscription.
            latest = None
            event.clear()
            if await client.async_publish(f"{client.topics.platform}actions/getvolume", "") is False:
                return False
            current = await wait_for_volume(None, FEEDBACK_WAIT)
            if generation != self._generation:
                return True
            if not ready():
                return False
            if current is None:
                _LOGGER.debug("No fresh volume report; skipping relative volume fallback")
                # Preserve the direct command's delivery result for silent models.
                return True
            if current == target:
                return True

            direction = 1 if target > current else -1
            key = "KEY_VOLUMEUP" if direction == 1 else "KEY_VOLUMEDOWN"
            for _ in range(MAX_STEPS):
                if generation != self._generation:
                    return True
                if not ready():
                    return False
                # Stop if another controller has changed the volume between steps.
                if latest != current:
                    return latest == target
                latest = None
                event.clear()
                if await client.async_send_key(key) is False:
                    return False
                updated = await wait_for_volume(current, FEEDBACK_WAIT)
                if generation != self._generation:
                    return True
                if not ready():
                    return False
                if updated == target:
                    return True
                # No feedback, wrong direction or overshoot: never keep pressing.
                if updated is None or (updated - current) * direction <= 0 or (target - updated) * direction < 0:
                    return False
                current = updated
                await asyncio.sleep(STEP_INTERVAL)
            _LOGGER.debug("Relative volume adjustment reached its key press limit")
            return False
        finally:
            client.unregister_volume_callback(on_volume)
