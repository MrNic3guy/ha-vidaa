"""Standalone tests for dashboard shortcut discovery and button behavior."""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[2] / "custom_components" / "vidaa"
PACKAGE = "_vidaa_shortcut_test"


def _module(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


def _load(module_name, file_name):
    spec = importlib.util.spec_from_file_location(module_name, ROOT / file_name)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class FakeHAError(Exception):
    def __init__(self, message, **kwargs):
        super().__init__(message)
        self.translation_key = kwargs.get("translation_key")


class FakeEntity:
    def __init__(self, client, entry):
        self._client = client
        self._entry_id = entry.entry_id
        self.updates = 0

    @property
    def available(self):
        return True

    def _schedule_ha_update(self):
        self.updates += 1


class FakeButtonEntity:
    pass


def _check_readiness(client, *, require_on=False):
    if client.auth_failed or not client.connected or (require_on and not client.is_on):
        raise FakeHAError("Unavailable")


def _load_shortcut_modules():
    """Isolate Home Assistant boundaries without modifying installed modules."""
    fake_modules = {
        PACKAGE: _module(PACKAGE, __path__=[str(ROOT)]),
        f"{PACKAGE}.const": _module(f"{PACKAGE}.const", DOMAIN="vidaa"),
        f"{PACKAGE}.entity": _module(f"{PACKAGE}.entity", VidaaEntity=FakeEntity),
        f"{PACKAGE}.helpers": _module(f"{PACKAGE}.helpers", check_client_command_readiness=_check_readiness),
        f"{PACKAGE}.icons": _module(f"{PACKAGE}.icons", get_app_icon=lambda _name: "mdi:application"),
        "homeassistant": _module("homeassistant", __path__=[]),
        "homeassistant.components": _module("homeassistant.components", __path__=[]),
        "homeassistant.components.button": _module("homeassistant.components.button", ButtonEntity=FakeButtonEntity),
        "homeassistant.exceptions": _module("homeassistant.exceptions", HomeAssistantError=FakeHAError),
        "homeassistant.helpers": _module("homeassistant.helpers", __path__=[]),
        "homeassistant.helpers.entity_platform": _module(
            "homeassistant.helpers.entity_platform", AddEntitiesCallback=object
        ),
    }
    with patch.dict(sys.modules, fake_modules):
        shortcuts = _load(f"{PACKAGE}.dashboard_shortcuts", "dashboard_shortcuts.py")
        buttons = _load(f"{PACKAGE}.dashboard_buttons", "dashboard_buttons.py")
    return shortcuts, buttons


shortcuts, buttons = _load_shortcut_modules()


class FakeTV:
    def __init__(self):
        self.connected = True
        self.is_on = True
        self.auth_failed = False
        self.apps = []
        self.async_send_key = AsyncMock(return_value=True)
        self.async_launch_app = AsyncMock(return_value=True)
        self.callbacks = {}
        for event in ("connected", "disconnected", "state", "auth_failed", "applist"):
            self.callbacks[event] = []
            setattr(self, f"register_{event}_callback", self.callbacks[event].append)
            setattr(self, f"unregister_{event}_callback", self.callbacks[event].remove)

    def report_apps(self, apps):
        self.apps = apps
        for callback in list(self.callbacks["applist"]):
            callback(apps)


def _app(name="Netflix", app_id="42", url="netflix://app"):
    return {"name": name, "appId": app_id, "url": url}


class ShortcutDiscoveryTests(unittest.TestCase):
    def test_remote_keys_are_unique_and_bounded(self):
        self.assertEqual(len(shortcuts.REMOTE_SHORTCUTS), 18)
        self.assertEqual(len({item.key for item in shortcuts.REMOTE_SHORTCUTS}), 18)
        self.assertEqual(len({item.suffix for item in shortcuts.REMOTE_SHORTCUTS}), 18)
        self.assertNotIn("KEY_POWER", {item.key for item in shortcuts.REMOTE_SHORTCUTS})
        self.assertNotIn("KEY_AUDIO", {item.key for item in shortcuts.REMOTE_SHORTCUTS})

    def test_app_names_and_ids_from_device(self):
        apps = shortcuts.discover_app_shortcuts([
            _app(),
            {"appName": "Prime Video", "app_id": 0, "appUrl": "prime://app"},
        ])
        self.assertEqual({app.name: app.app_id for app in apps.values()}, {"Netflix": "42", "Prime Video": "0"})

    def test_duplicate_and_url_change_keep_stable_identifier(self):
        first = shortcuts.discover_app_shortcuts([_app(), _app()])
        second = shortcuts.discover_app_shortcuts([_app(url="netflix://new"), _app("YouTube", "99", "yt://app")])
        self.assertEqual(len(first), 1)
        key = next(iter(first))
        self.assertIn(key, second)
        self.assertEqual(second[key].url, "netflix://new")

    def test_apps_with_shared_id_do_not_collide(self):
        self.assertEqual(len(shortcuts.discover_app_shortcuts([_app("Netflix"), _app("Prime Video")])), 2)

    def test_bad_metadata_is_rejected(self):
        self.assertEqual(shortcuts.discover_app_shortcuts("not a list"), {})
        self.assertEqual(shortcuts.discover_app_shortcuts([
            None, {"name": "Missing metadata"}, _app("Bad\nname"),
            _app("X" * 101), _app({}, 1), _app("Big", 10**80, ""),
        ]), {})

    def test_app_cap(self):
        found = shortcuts.discover_app_shortcuts([_app(f"App {i}", str(i)) for i in range(500)])
        self.assertEqual(len(found), shortcuts.MAX_APP_SHORTCUTS)


class DashboardButtonTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tv = FakeTV()
        self.entry = types.SimpleNamespace(entry_id="living_room", async_on_unload=Mock())
        self.entities = []

    def add_buttons(self):
        buttons.add_dashboard_buttons(self.tv, self.entry, self.entities.extend)

    async def test_buttons_send_only_one_known_key(self):
        button = buttons.VidaaRemoteShortcutButton(self.tv, self.entry, shortcuts.REMOTE_SHORTCUTS[0])
        self.assertTrue(button.available)
        await button.async_press()
        self.tv.async_send_key.assert_awaited_once_with("KEY_HOME")
        self.tv.async_launch_app.assert_not_awaited()

    async def test_unavailable_tv_never_sends_command(self):
        button = buttons.VidaaRemoteShortcutButton(self.tv, self.entry, shortcuts.REMOTE_SHORTCUTS[0])
        for attr, value in (("connected", False), ("auth_failed", True), ("is_on", False)):
            old = getattr(self.tv, attr)
            setattr(self.tv, attr, value)
            self.assertFalse(button.available)
            with self.assertRaises(FakeHAError):
                await button.async_press()
            setattr(self.tv, attr, old)
        self.tv.async_send_key.assert_not_awaited()

    async def test_delivery_failure_surfaces(self):
        self.tv.async_send_key.return_value = False
        button = buttons.VidaaRemoteShortcutButton(self.tv, self.entry, shortcuts.REMOTE_SHORTCUTS[0])
        with self.assertRaises(FakeHAError) as error:
            await button.async_press()
        self.assertEqual(error.exception.translation_key, "send_key_failed")

    async def test_app_button_launches_reported_id_and_url_not_key(self):
        self.tv.apps = [_app()]
        self.add_buttons()
        app_button = self.entities[-1]
        await app_button.async_press()
        self.tv.async_launch_app.assert_awaited_once_with("42", "Netflix", "netflix://app")
        self.tv.async_send_key.assert_not_awaited()

    async def test_app_discovery_updates_metadata_and_marks_removed_unavailable(self):
        self.add_buttons()
        self.assertEqual(len(self.entities), 18)
        self.tv.report_apps([_app()])
        button = self.entities[-1]
        self.tv.report_apps([_app(url="netflix://updated")])
        self.assertEqual(len(self.entities), 19)
        await button.async_press()
        self.tv.async_launch_app.assert_awaited_once_with("42", "Netflix", "netflix://updated")
        self.tv.report_apps([])
        self.assertFalse(button.available)
        with self.assertRaises(FakeHAError):
            await button.async_press()
        self.tv.report_apps([_app()])
        self.assertTrue(button.available)
        self.assertEqual(len(self.entities), 19)

    async def test_app_delivery_failure_surfaces(self):
        self.tv.apps = [_app()]
        self.add_buttons()
        self.tv.async_launch_app.return_value = False
        with self.assertRaises(FakeHAError) as error:
            await self.entities[-1].async_press()
        self.assertEqual(error.exception.translation_key, "launch_app_failed")

    async def test_limit_applies_across_catalog_changes_and_unload(self):
        self.add_buttons()
        self.tv.report_apps([_app(f"App {i}", str(i)) for i in range(64)])
        self.tv.report_apps([_app("New", "1000")])
        self.assertEqual(len(self.entities), 18 + shortcuts.MAX_APP_SHORTCUTS)
        self.entry.async_on_unload.call_args.args[0]()
        self.assertEqual(self.tv.callbacks["applist"], [])
        self.tv.report_apps([_app("Another", "1001")])
        self.assertEqual(len(self.entities), 18 + shortcuts.MAX_APP_SHORTCUTS)

    async def test_callback_cleanup(self):
        button = buttons.VidaaRemoteShortcutButton(self.tv, self.entry, shortcuts.REMOTE_SHORTCUTS[0])
        await button.async_added_to_hass()
        self.assertEqual(len(self.tv.callbacks["connected"]), 1)
        self.tv.callbacks["state"][0]({})
        self.assertEqual(button.updates, 1)
        await button.async_will_remove_from_hass()
        self.assertTrue(all(not callbacks for callbacks in self.tv.callbacks.values()))


if __name__ == "__main__":
    unittest.main()
