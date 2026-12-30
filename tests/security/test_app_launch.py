"""Standalone regression tests for shared app launch metadata and MQTT delivery."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2] / "custom_components" / "vidaa"
PACKAGE = "_vidaa_launch_test"


def _module(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


with patch.dict(sys.modules, {
    PACKAGE: _module(PACKAGE, __path__=[str(ROOT)]),
    f"{PACKAGE}.tv": _module(f"{PACKAGE}.tv", __path__=[str(ROOT / "tv")]),
    f"{PACKAGE}.protocol": _module(f"{PACKAGE}.protocol", __path__=[]),
    f"{PACKAGE}.protocol._types": _module(f"{PACKAGE}.protocol._types", _ClientAttrBase=object),
    f"{PACKAGE}.icons": _module(f"{PACKAGE}.icons", get_app_icon=lambda _: "", get_source_icon=lambda _: ""),
    f"{PACKAGE}.tv.aliases": _module(f"{PACKAGE}.tv.aliases", KEY_ALIASES={}),
}):
    launch = _load(f"{PACKAGE}.tv.app_launch", "tv/app_launch.py")
    navigation = _load(f"{PACKAGE}.tv.navigation", "tv/navigation.py")
    actions = _load(f"{PACKAGE}.tv.actions_input", "tv/actions_input.py")


class PayloadTests(unittest.TestCase):
    def test_device_reported_store_types_with_legacy_url_type(self):
        for app_id, name, url, store_type in (
            ("2", "Prime Video", "amazon", 98),
            ("325", "HD+ LIVE TV", "hdplus", 98),
            ("1", "Netflix", "netflix", 98),
            ("2139", "ARD Mediathek", "https://example.com/ard", 93),
        ):
            with self.subTest(name=name):
                apps = [{"appId": app_id, "name": name, "url": url, "storeType": store_type}]
                payload = launch.build_app_launch_payload(apps, app_id, name, url)
                self.assertEqual(payload, {
                    "appId": app_id, "name": name, "url": url, "urlType": 37,
                    "appName": name, "appUrl": url, "storeType": store_type,
                })

    def test_zero_and_numeric_strings(self):
        apps = [{"app_id": 0, "appName": "Example", "appUrl": "example", "urlType": "0", "storeType": 0}]
        self.assertEqual(navigation.match_app(apps, "0")["appId"], "0")
        self.assertEqual(navigation.match_app(apps, "exa-mple")["appId"], "0")
        result = launch.build_app_launch_payload(apps, "0", "Example", "example")
        self.assertEqual(result["urlType"], 0)
        self.assertEqual(result["storeType"], 0)

    def test_invalid_types_do_not_override_legacy_behavior(self):
        for value in (True, False, -1, 1.5, None, " 37", "abc", "١", "2147483648", 2**31, {}, []):
            with self.subTest(value=value):
                apps = [{"appId": "2", "url": "amazon", "urlType": value, "storeType": value}]
                result = launch.build_app_launch_payload(apps, "2", "Prime Video", "amazon")
                self.assertEqual(result["urlType"], 37)
                self.assertNotIn("storeType", result)

    def test_legacy_and_explicit_deep_link(self):
        apps = [{"appId": "3", "name": "YouTube", "url": "youtube", "storeType": 98, "urlType": 3}]
        for catalog, app_id, url in (
            ([], "3", "youtube"),
            (apps, "3", "https://example.com/video"),
            (apps, "999", "youtube"),
        ):
            result = launch.build_app_launch_payload(catalog, app_id, "YouTube", url)
            self.assertEqual(result["urlType"], 37)
            self.assertNotIn("storeType", result)
            self.assertEqual(result["url"], url)

    def test_no_id_requires_matching_name_and_url_and_no_duplicates(self):
        app = {"name": "Example", "url": "example", "storeType": 99}
        self.assertEqual(launch.build_app_launch_payload([app], "", "Example", "example")["storeType"], 99)
        for apps, name in (([app], "Different"), ([app, app], "Example")):
            self.assertNotIn("storeType", launch.build_app_launch_payload(apps, "", name, "example"))

    def test_unknown_names_are_not_deep_links(self):
        self.assertFalse(launch.is_explicit_app_url("ZDFmediathek"))
        self.assertTrue(launch.is_explicit_app_url("pkgapp:example"))
        self.assertTrue(launch.is_explicit_app_url("https://example.com"))


class PublishTests(unittest.IsolatedAsyncioTestCase):
    async def test_central_publish_and_fuzzy_name_share_builder(self):
        client = types.SimpleNamespace(
            connected=True, mqtt_client=object(), hotel_mode=False,
            apps=[{"appId": "325", "name": "HD+ LIVE TV", "url": "hdplus", "storeType": 98}],
            topics=types.SimpleNamespace(ui="/tv/ui/"), async_publish=AsyncMock(return_value=True),
        )

        async def run_launch(app_id, app_name, url):
            return await actions.async_launch_app(client, app_id, app_name, url)

        client.async_launch_app = run_launch
        self.assertTrue(await actions.async_launch_app_by_name(client, "hd live tv"))
        client.async_publish.assert_awaited_once()
        topic, raw = client.async_publish.await_args.args
        self.assertEqual(topic, "/tv/ui/actions/launchapp")
        self.assertEqual(json.loads(raw)["storeType"], 98)
        self.assertEqual(json.loads(raw)["urlType"], 37)

    async def test_disconnected_client_never_publishes(self):
        client = types.SimpleNamespace(connected=False, mqtt_client=None, async_publish=AsyncMock())
        self.assertFalse(await actions.async_launch_app(client, "2", "Prime Video", "amazon"))
        client.async_publish.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
