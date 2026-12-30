"""Standalone regression tests for bounded volume control."""

from __future__ import annotations

import asyncio
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[2] / "custom_components/vidaa/media_player/volume_control.py"
spec = importlib.util.spec_from_file_location("volume_control", MODULE_PATH)
assert spec is not None and spec.loader is not None
volume_control = importlib.util.module_from_spec(spec)
spec.loader.exec_module(volume_control)


class FakeTV:
    """Simulate a legacy or modern VIDAA TV with real callback timing."""

    def __init__(self) -> None:
        self.mqtt_client = object()
        self.connected = True
        self.is_on = True
        self.auth_failed = False
        self.topics = SimpleNamespace(platform="platform/")
        self.volume = 20
        self.callbacks = []
        self.keys = []
        self.targets = []
        self.queries = []
        self.direct_supported = False
        self.direct_delivery = True
        self.query_supported = True
        self.key_feedback = True
        self.step = 1
        self.on_key = None

    def register_volume_callback(self, callback):
        self.callbacks.append(callback)

    def unregister_volume_callback(self, callback):
        self.callbacks.remove(callback)

    def report(self, data=None):
        for callback in list(self.callbacks):
            callback(data if data is not None else {"volume_type": "0", "volume_value": str(self.volume)})

    async def async_set_volume(self, target):
        self.targets.append(target)
        if self.direct_supported and self.direct_delivery:
            self.volume = target
            self.report()
        return self.direct_delivery

    async def async_publish(self, topic, payload):
        self.queries.append((topic, payload))
        if self.query_supported:
            self.report()
        return True

    async def async_send_key(self, key):
        self.keys.append(key)
        self.volume += self.step if key == "KEY_VOLUMEUP" else -self.step
        if self.on_key:
            self.on_key()
        if self.key_feedback:
            self.report()
        return True


class VolumeFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tv = FakeTV()
        self.controller = volume_control.VolumeController()
        self.timing = patch.multiple(volume_control, DIRECT_WAIT=0.01, FEEDBACK_WAIT=0.05, STEP_INTERVAL=0)
        self.timing.start()
        self.addCleanup(self.timing.stop)

    def tearDown(self):
        self.assertEqual(self.tv.callbacks, [])

    async def test_native_absolute_volume_needs_no_keys(self):
        self.tv.direct_supported = True
        self.assertTrue(await self.controller.async_set(self.tv, 28))
        self.assertEqual(self.tv.targets, [28])
        self.assertEqual(self.tv.keys, [])
        self.assertEqual(self.tv.queries, [])

    async def test_relative_volume_up(self):
        self.assertTrue(await self.controller.async_set(self.tv, 25))
        self.assertEqual(self.tv.volume, 25)
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"] * 5)
        self.assertEqual(self.tv.queries, [("platform/actions/getvolume", "")])

    async def test_relative_volume_down(self):
        self.assertTrue(await self.controller.async_set(self.tv, 17))
        self.assertEqual(self.tv.volume, 17)
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEDOWN"] * 3)

    async def test_already_at_target(self):
        self.assertTrue(await self.controller.async_set(self.tv, 20))
        self.assertEqual(self.tv.keys, [])

    async def test_no_fresh_volume_never_sends_keys(self):
        self.tv.query_supported = False
        self.assertTrue(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, [])

    async def test_direct_delivery_failure_never_sends_keys(self):
        self.tv.direct_delivery = False
        self.assertFalse(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, [])

    async def test_no_key_feedback_stops_after_one(self):
        self.tv.key_feedback = False
        self.assertFalse(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"])

    async def test_mute_feedback_is_not_volume_confirmation(self):
        self.tv.key_feedback = False
        self.tv.on_key = lambda: self.tv.report({"volume_type": 2, "volume_value": 1})
        self.assertFalse(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"])

    async def test_overshoot_does_not_reverse_or_send_more_keys(self):
        self.tv.step = 3
        self.assertFalse(await self.controller.async_set(self.tv, 22))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"])

    async def test_wrong_direction_stops(self):
        self.tv.step = -1
        self.assertFalse(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"])

    async def test_key_limit(self):
        with patch.object(volume_control, "MAX_STEPS", 3):
            self.assertFalse(await self.controller.async_set(self.tv, 50))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"] * 3)

    async def test_session_change_stops(self):
        self.tv.on_key = lambda: setattr(self.tv, "mqtt_client", object())
        self.assertFalse(await self.controller.async_set(self.tv, 30))
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP"])

    async def test_new_request_supersedes_old_target(self):
        new_task = None

        def on_key():
            nonlocal new_task
            self.tv.on_key = None
            new_task = asyncio.create_task(self.controller.async_set(self.tv, 19))

        self.tv.on_key = on_key
        self.assertTrue(await self.controller.async_set(self.tv, 50))
        self.assertIsNotNone(new_task)
        self.assertTrue(await new_task)
        self.assertEqual(self.tv.keys, ["KEY_VOLUMEUP", "KEY_VOLUMEDOWN", "KEY_VOLUMEDOWN"])
        self.assertEqual(self.tv.volume, 19)

    async def test_time_limit_cleans_up(self):
        with patch.multiple(volume_control, MAX_DURATION=0.005, DIRECT_WAIT=0.1):
            self.assertFalse(await self.controller.async_set(self.tv, 50))
        self.assertEqual(self.tv.keys, [])


if __name__ == "__main__":
    unittest.main()
