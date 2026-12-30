"""Build bounded, read-only diagnostics from the TV's cached app catalog."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

MAX_APP_ENTRIES = 512
_MAX_TEXT_LENGTH = 256
_MAX_URL_LENGTH = 2048
_REDACTED = "[redacted]"
_ID_FIELDS = ("appId", "app_id")
_NAME_FIELDS = ("name", "appName")
_URL_FIELDS = ("url", "appUrl")
_TYPE_FIELDS = ("urlType", "storeType", "appType")
_NATIVE_URL = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,63}")
_HOST = re.compile(r"[A-Za-z0-9.:-]+")


def _safe_text(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and (not value or value.isprintable())


def _redact_url(value: str) -> str:
    """Preserve native app identifiers and web origins, never URL secrets."""
    if value == "":
        return ""
    if _NATIVE_URL.fullmatch(value):
        return value

    # Reject ambiguous URL syntax rather than accidentally exposing credentials.
    if "\\" in value or any(char.isspace() for char in value):
        return _REDACTED
    try:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https"):
            return f"{parts.scheme}:{_REDACTED}" if parts.scheme else _REDACTED
        host = parts.hostname
        if not host or not _HOST.fullmatch(host):
            return _REDACTED
        authority = f"[{host}]" if ":" in host else host
        if parts.port is not None:
            authority += f":{parts.port}"
    except ValueError:
        return _REDACTED

    # Credentials may be in path segments as well as query values or fragments.
    # This is diagnostic metadata, not a launchable URL.
    return urlunsplit((
        parts.scheme,
        authority,
        f"/{_REDACTED}" if parts.path not in ("", "/") else parts.path,
        _REDACTED if "?" in value.split("#", 1)[0] else "",
        _REDACTED if "#" in value else "",
    ))


def _app_metadata(app: Any) -> dict[str, str | int]:
    """Select only scalar app fields; retain aliases and actual zero values."""
    if not isinstance(app, dict):
        return {}

    result: dict[str, str | int] = {}
    for key in (*_ID_FIELDS, *_NAME_FIELDS):
        value = app.get(key)
        if _safe_text(value, _MAX_TEXT_LENGTH) or (
            key in _ID_FIELDS and type(value) is int and 0 <= value <= 2**63 - 1
        ):
            result[key] = value

    for key in _URL_FIELDS:
        value = app.get(key)
        if _safe_text(value, _MAX_URL_LENGTH):
            result[key] = _redact_url(value)

    for key in _TYPE_FIELDS:
        value = app.get(key)
        # Preserve numeric strings rather than guessing a protocol type.
        if (type(value) is int and 0 <= value <= 2**31 - 1) or (
            isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value)
        ):
            result[key] = value

    return result if any(key in result for key in (*_ID_FIELDS, *_NAME_FIELDS, *_URL_FIELDS)) else {}


def cached_app_catalog(client: Any) -> dict[str, Any]:
    """Return one TV's cached metadata without querying or modifying the TV."""
    raw_apps = getattr(client, "apps", None)
    if not isinstance(raw_apps, list):
        raw_apps = []
    apps = []
    for app in raw_apps[:MAX_APP_ENTRIES]:
        if metadata := _app_metadata(app):
            apps.append(metadata)

    result: dict[str, Any] = {
        "ip": getattr(client, "ip", "unknown"),
        "connected": getattr(client, "connected", False) is True,
        "source": "cache",
        "status": "ok" if apps else "empty",
        "count": len(apps),
        "truncated": len(raw_apps) > MAX_APP_ENTRIES,
        "apps": apps,
    }
    if not apps:
        result["message"] = "No cached app metadata. Turn on the TV normally and wait for its app list."
    return result
