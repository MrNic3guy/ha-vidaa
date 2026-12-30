"""Pure definitions and bounded app discovery for optional dashboard shortcuts."""

from __future__ import annotations

import hashlib
from typing import Any, NamedTuple

MAX_APP_SHORTCUTS = 64
MAX_APP_SCAN = 256


class RemoteShortcut(NamedTuple):
    suffix: str
    key: str
    icon: str


REMOTE_SHORTCUTS = (
    RemoteShortcut("home", "KEY_HOME", "mdi:home"),
    RemoteShortcut("menu", "KEY_MENU", "mdi:menu"),
    RemoteShortcut("back", "KEY_RETURNS", "mdi:arrow-u-left-top"),
    RemoteShortcut("up", "KEY_UP", "mdi:chevron-up"),
    RemoteShortcut("down", "KEY_DOWN", "mdi:chevron-down"),
    RemoteShortcut("left", "KEY_LEFT", "mdi:chevron-left"),
    RemoteShortcut("right", "KEY_RIGHT", "mdi:chevron-right"),
    RemoteShortcut("ok", "KEY_OK", "mdi:check"),
    RemoteShortcut("exit", "KEY_EXIT", "mdi:exit-to-app"),
    RemoteShortcut("info", "KEY_INFO", "mdi:information-outline"),
    RemoteShortcut("channel_up", "KEY_CHANNELUP", "mdi:chevron-double-up"),
    RemoteShortcut("channel_down", "KEY_CHANNELDOWN", "mdi:chevron-double-down"),
    RemoteShortcut("live_tv", "KEY_LIVETV", "mdi:television"),
    RemoteShortcut("play", "KEY_PLAY", "mdi:play"),
    RemoteShortcut("pause", "KEY_PAUSE", "mdi:pause"),
    RemoteShortcut("stop", "KEY_STOP", "mdi:stop"),
    RemoteShortcut("rewind", "KEY_BACK", "mdi:rewind"),
    RemoteShortcut("fast_forward", "KEY_FORWARDS", "mdi:fast-forward"),
)


class AppShortcut(NamedTuple):
    app_id: str
    name: str
    url: str


def _text(value: Any, limit: int) -> str:
    """Accept bounded printable metadata without coercing arbitrary objects."""
    if not isinstance(value, str) or len(value) > limit or not value.isprintable():
        return ""
    return value.strip()


def discover_app_shortcuts(apps: Any) -> dict[str, AppShortcut]:
    """Build stable, deduplicated shortcuts from the TV's reported app list."""
    result: dict[str, AppShortcut] = {}
    if not isinstance(apps, list):
        return result

    for item in apps[:MAX_APP_SCAN]:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name") or item.get("appName"), 100)
        app_id = ""
        for field in ("appId", "app_id", "appid", "id"):
            raw_id = item.get(field)
            if type(raw_id) is int and 0 <= raw_id < 2**64:
                raw_id = str(raw_id)
            if app_id := _text(raw_id, 256):
                break
        url = _text(item.get("url") or item.get("appUrl") or item.get("app_url"), 4096)
        if not name or not (app_id or url):
            continue

        # Do not expose app URLs in entity identifiers. Keep IDs stable across list
        # reordering and URL changes, including firmware that reuses app IDs.
        identity = f"{app_id.casefold()}\0{name.casefold()}"
        key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
        result.setdefault(key, AppShortcut(app_id, name, url))
        if len(result) >= MAX_APP_SHORTCUTS:
            break

    return result
