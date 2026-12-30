"""Standalone regression tests for safe, read-only app catalog snapshots."""

from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

MODULE = Path(__file__).resolve().parents[2] / "custom_components" / "vidaa" / "services" / "app_catalog.py"
SPEC = importlib.util.spec_from_file_location("_vidaa_app_catalog_test", MODULE)
assert SPEC is not None and SPEC.loader is not None
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)


class AppCatalogTests(unittest.TestCase):
    def test_metadata_preserves_aliases_zero_and_native_urls(self):
        apps = [
            {"appId": 2, "name": "Prime Video", "url": "amazon", "urlType": 0, "storeType": 0},
            {"app_id": "325", "appName": "HD+ LIVE TV", "appUrl": "hdplus", "urlType": "37"},
            {"appId": "", "name": "ZDF", "url": ""},
        ]
        tv = SimpleNamespace(ip="192.0.2.1", connected=True, apps=apps)
        result = catalog.cached_app_catalog(tv)
        self.assertEqual(result["apps"], apps)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["source"], "cache")

    def test_url_credentials_path_query_fragment_and_unknown_fields_are_removed(self):
        secret = "PRIVATE_SECRET"
        apps = [{
            "appId": "2139",
            "name": "ARD Mediathek",
            "url": f"https://{secret}:password@tv.example.com/{secret}?token={secret}#key={secret}",
            "appUrl": f"custom://{secret}",
            "access_token": secret,
            "mac_address": secret,
            "icon": f"https://example.com/{secret}",
            "metadata": {"secret": secret},
        }]
        output = catalog.cached_app_catalog(SimpleNamespace(apps=apps))
        self.assertNotIn(secret, json.dumps(output))
        self.assertEqual(output["apps"], [{
            "appId": "2139", "name": "ARD Mediathek",
            "url": "https://tv.example.com/[redacted]?[redacted]#[redacted]",
            "appUrl": "custom:[redacted]",
        }])
        self.assertIn(secret, apps[0]["url"])

    def test_malformed_and_oversized_values_are_not_returned(self):
        apps = [
            None, "raw", {"password": "hidden"},
            {"appId": True, "name": {"password": "hidden"}, "urlType": 0},
            {"name": "Valid", "appId": 10**80, "urlType": False, "storeType": ["nested"]},
            {"name": "X" * 257, "url": "X" * 2049},
            {"name": "Bad\nname"},
            {"name": "Malformed URL", "url": "https://[broken"},
        ]
        output = catalog.cached_app_catalog(SimpleNamespace(apps=apps))
        self.assertEqual(output["apps"], [
            {"name": "Valid"}, {"name": "Malformed URL", "url": "[redacted]"},
        ])

    def test_empty_and_offline_cache_are_read_only(self):
        tv = SimpleNamespace(
            connected=False, apps=None, async_turn_on=Mock(), async_launch_app=Mock(),
            async_query_initial_state=Mock(),
        )
        output = catalog.cached_app_catalog(tv)
        self.assertEqual(output["status"], "empty")
        self.assertEqual(output["apps"], [])
        self.assertFalse(output["connected"])
        self.assertIn("message", output)
        tv.apps = [{"name": "ZDF"}]
        self.assertEqual(catalog.cached_app_catalog(tv)["apps"], [{"name": "ZDF"}])
        tv.async_turn_on.assert_not_called()
        tv.async_launch_app.assert_not_called()
        tv.async_query_initial_state.assert_not_called()

    def test_catalog_is_bounded_and_reports_truncation(self):
        tv = SimpleNamespace(apps=[{"name": "App"}] * (catalog.MAX_APP_ENTRIES + 1))
        output = catalog.cached_app_catalog(tv)
        self.assertEqual(output["count"], catalog.MAX_APP_ENTRIES)
        self.assertTrue(output["truncated"])


if __name__ == "__main__":
    unittest.main()
