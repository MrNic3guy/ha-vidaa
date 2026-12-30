"""Resolve trusted catalog metadata for outgoing VIDAA app launch payloads."""

from __future__ import annotations

import re
from typing import Any

DEFAULT_URL_TYPE = 37
_MAX_TYPE_VALUE = 2**31 - 1
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def catalog_app_id(app: dict[str, Any]) -> str:
    """Read known ID aliases without dropping a numeric zero."""
    for key in ("appId", "app_id", "id", "appid"):
        value = app.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if type(value) is int and value >= 0:
            return str(value)
    return ""


def is_explicit_app_url(value: str) -> bool:
    """Recognize URL/deep-link syntax, not an unknown human-readable name."""
    return bool(_URL_SCHEME.match(value.strip()))


def _type_value(value: Any) -> int | None:
    """Accept only bounded non-negative integers or ASCII decimal strings."""
    if type(value) is int:
        number = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value):
        number = int(value)
    else:
        return None
    return number if 0 <= number <= _MAX_TYPE_VALUE else None


def _catalog_match(apps: Any, app_id: str, app_name: str, url: str) -> dict[str, Any] | None:
    """Find one unambiguous entry without borrowing metadata for a URL override."""
    if not isinstance(apps, list):
        return None

    matches = []
    for app in apps:
        if not isinstance(app, dict):
            continue
        catalog_url = app.get("url") or app.get("appUrl") or ""
        catalog_name = app.get("name") or app.get("appName") or ""
        if url and url != catalog_url:
            continue
        if app_id:
            if catalog_app_id(app).casefold() != app_id.casefold():
                continue
        elif not (
            url and app_name and isinstance(catalog_name, str)
            and catalog_name.strip().casefold() == app_name.strip().casefold()
        ):
            continue
        matches.append(app)
        if len(matches) > 1:
            return None

    return matches[0] if matches else None


def build_app_launch_payload(
    apps: Any, app_id: str, app_name: str, url: str,
) -> dict[str, str | int]:
    """Build the existing wire format plus validated, device-reported types."""
    payload: dict[str, str | int] = {
        "appId": app_id,
        "name": app_name,
        "url": url,
        "urlType": DEFAULT_URL_TYPE,
        "appName": app_name,
        "appUrl": url,
    }
    app = _catalog_match(apps, app_id, app_name, url)
    if app is not None:
        for field in ("urlType", "storeType"):
            value = _type_value(app.get(field))
            if value is not None:
                payload[field] = value
    return payload
