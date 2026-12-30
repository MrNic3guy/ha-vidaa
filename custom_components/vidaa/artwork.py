"""App artwork reachability tracking, local cache resolution, and unified MDI fallback icons."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urljoin

import aiohttp

from .artwork_cache import (
    _ARTWORK_MAX_REDIRECTS,
    _is_public_ip,
    _is_safe_artwork_url_async,
    async_cache_artwork_urls,
    extract_all_artwork_urls,
    extract_http_icon_url,
    extract_sample_artwork_url,
    resolve_artwork_cache_dir,
)
from .const import CONF_ENABLE_APP_ICONS
from .icons import get_app_icon, get_media_player_icon, get_source_icon

_LOGGER = logging.getLogger(__name__)

ARTWORK_PROBE_TIMEOUT = 5.0
ARTWORK_PROBE_TTL = 3600.0
ARTWORK_PROBE_FAILURE_TTL = 300.0

__all__ = [
    "ARTWORK_PROBE_FAILURE_TTL",
    "ARTWORK_PROBE_TIMEOUT",
    "ARTWORK_PROBE_TTL",
    "ArtworkReachabilityTracker",
    "extract_all_artwork_urls",
    "extract_http_icon_url",
    "extract_sample_artwork_url",
    "get_app_icon",
    "get_media_player_icon",
    "get_source_icon",
    "register_artwork_reachability_probe",
    "resolve_artwork_url",
    "should_use_app_artwork",
]


class _PublicArtworkResolver(aiohttp.ThreadedResolver):
    """Validate the actual DNS results that aiohttp will use for connections."""

    async def resolve(self, host: str, port: int = 0, family: int = socket.AF_UNSPEC) -> Any:
        addresses = await super().resolve(host, port, family)
        if not addresses or any(
            not _is_public_ip(ipaddress.ip_address(address["host"].split("%", 1)[0]))
            for address in addresses
        ):
            raise OSError("Artwork DNS resolved to a non-public address")
        return addresses


def _response_content_type(resp: Any) -> str:
    """Extract lowercase MIME content-type from an aiohttp or mock response."""
    headers = getattr(resp, "headers", None)
    if headers and hasattr(headers, "get"):
        raw = headers.get("Content-Type") or headers.get("content-type") or ""
        if isinstance(raw, str) and raw:
            return raw.split(";", 1)[0].strip().lower()
    ct = getattr(resp, "content_type", "")
    return str(ct).split(";", 1)[0].strip().lower() if isinstance(ct, str) else ""


def _is_valid_image_response(resp: Any) -> bool:
    """Return True if response indicates a reachable image resource (rejects DNS sinkhole HTML)."""
    status = getattr(resp, "status", 0)
    if not (200 <= status < 300):
        return False
    content_type = _response_content_type(resp)
    return not content_type or content_type.startswith("image/")


def _follow_artwork_redirect(resp: Any, current_url: str) -> str | None:
    """Return resolved redirect target URL if resp is a 30x redirect with Location."""
    headers = getattr(resp, "headers", None)
    if getattr(resp, "status", 0) in (301, 302, 303, 307, 308) and headers and hasattr(headers, "get"):
        location = headers.get("Location") or headers.get("location")
        if isinstance(location, str) and location.strip():
            return urljoin(current_url, location.strip())
    return None


class ArtworkReachabilityTracker:
    """Tracks CDN reachability, local artwork cache mappings, and notifies entities on change."""

    def __init__(
        self,
        enabled: bool = True,
        ttl: float = ARTWORK_PROBE_TTL,
        timeout: float = ARTWORK_PROBE_TIMEOUT,
        failure_ttl: float = ARTWORK_PROBE_FAILURE_TTL,
    ) -> None:
        """Initialize the reachability tracker."""
        self.enabled = enabled
        self.reachable = True
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._timeout = timeout
        self._last_probe: float | None = None
        self._failure_count: int = 0
        self._probing = False
        self._probe_task: asyncio.Task[Any] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._cached_urls: dict[str, str] = {}

    @property
    def allow_artwork(self) -> bool:
        """Return True when remote app artwork is both enabled and reachable."""
        return self.enabled and self.reachable

    def get_cached_url(self, remote_url: str) -> str | None:
        """Return local cached static URL for remote_url if available."""
        return self._cached_urls.get(remote_url)

    def record_cached_urls(self, mapping: Mapping[str, str]) -> None:
        """Store newly cached {remote_url: local_url} mappings and notify listeners."""
        changed = False
        for remote_url, local_url in mapping.items():
            if self._cached_urls.get(remote_url) != local_url:
                self._cached_urls[remote_url] = local_url
                changed = True
        if changed:
            self._notify_listeners()

    def _notify_listeners(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception as err:
                _LOGGER.debug("Artwork reachability listener failed: %s", err)

    def register_listener(self, callback: Callable[[], None]) -> None:
        """Register a callback invoked when reachability or cache changes."""
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unregister_listener(self, callback: Callable[[], None]) -> None:
        """Unregister a reachability change callback."""
        if callback in self._listeners:
            self._listeners.remove(callback)

    def set_reachable(self, value: bool) -> None:
        """Update reachability state and notify listeners if changed."""
        if self.reachable == value:
            return
        self.reachable = value
        self._notify_listeners()

    def cancel(self) -> None:
        """Cancel any active background reachability probe task."""
        if self._probe_task is not None and not self._probe_task.done():
            self._probe_task.cancel()
        self._probe_task = None

    def effective_failure_ttl(self) -> float:
        """Return backed-off failure TTL (e.g. 5m -> 15m -> 60m capped at ttl)."""
        return float(min(self._ttl, self._failure_ttl * (3 ** max(0, self._failure_count - 1))))

    def is_fresh(self) -> bool:
        """Return True if a probe result is still valid within the TTL window."""
        if self._last_probe is None:
            return False
        ttl = self._ttl if self.reachable else self.effective_failure_ttl()
        return (time.monotonic() - self._last_probe) < ttl

    async def async_probe_url(self, session: Any, url: str, *, force: bool = False) -> bool:
        """Probe a single sample artwork URL with caching to detect CDN/DNS blocks."""
        if not self.enabled:
            return False
        if not force and self.is_fresh():
            return self.reachable
        if not force and self._probing:
            return self.reachable

        self._probing = True
        is_reachable = False
        timeout = aiohttp.ClientTimeout(total=self._timeout)
        try:
            current_url = url
            for _ in range(_ARTWORK_MAX_REDIRECTS + 1):
                if not await _is_safe_artwork_url_async(current_url):
                    is_reachable = False
                    break
                async with session.head(current_url, timeout=timeout, allow_redirects=False) as resp:
                    if redirect_url := _follow_artwork_redirect(resp, current_url):
                        current_url = redirect_url
                        continue
                    if getattr(resp, "status", 0) == 405:
                        async with session.get(
                            current_url,
                            headers={"Range": "bytes=0-0"},
                            timeout=timeout,
                            allow_redirects=False,
                        ) as get_resp:
                            if redirect_url := _follow_artwork_redirect(get_resp, current_url):
                                current_url = redirect_url
                                continue
                            is_reachable = _is_valid_image_response(get_resp)
                            break
                    is_reachable = _is_valid_image_response(resp)
                    break
            if not is_reachable and self.reachable:
                _LOGGER.info(
                    "App artwork CDN unreachable; falling back to Material Design Icons",
                )
            self._last_probe = time.monotonic()
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            is_reachable = False
            self._last_probe = time.monotonic()
            if self.reachable:
                _LOGGER.info(
                    "App artwork CDN unreachable (%s); falling back to Material Design Icons",
                    type(err).__name__,
                )
        finally:
            self._probing = False

        self._failure_count = 0 if is_reachable else self._failure_count + 1
        self.set_reachable(is_reachable)
        return is_reachable


def should_use_app_artwork(entry: Any) -> bool:
    """Return True if remote app artwork should be exposed for this config entry."""
    options = getattr(entry, "options", None)
    if not isinstance(options, Mapping) or options.get(CONF_ENABLE_APP_ICONS) is not True:
        return False
    rt_data = getattr(entry, "runtime_data", None)
    tracker = getattr(rt_data, "artwork_tracker", None)
    return tracker.allow_artwork if isinstance(tracker, ArtworkReachabilityTracker) else True


def resolve_artwork_url(entry: Any, remote_url: str | None) -> str | None:
    """Return only a locally cached icon; never forward remote URLs to browsers."""
    if not remote_url:
        return None
    options = getattr(entry, "options", None)
    if not isinstance(options, Mapping) or options.get(CONF_ENABLE_APP_ICONS) is not True:
        return None
    rt_data = getattr(entry, "runtime_data", None)
    tracker = getattr(rt_data, "artwork_tracker", None)
    if isinstance(tracker, ArtworkReachabilityTracker):
        if cached := tracker.get_cached_url(remote_url):
            return cached
    return None


def register_artwork_reachability_probe(
    hass: Any,
    entry: Any,
    client: Any,
    tracker: ArtworkReachabilityTracker,
) -> None:
    """Attach a cached CDN reachability probe and local artwork cache sync on applist arrival."""
    if not tracker.enabled:
        return

    def _schedule_probe(apps: Any) -> None:
        all_urls = extract_all_artwork_urls(apps)
        if not all_urls:
            return
        needs_cache = any(tracker.get_cached_url(u) is None for u in all_urls)
        is_fresh = tracker.is_fresh()
        if (is_fresh and not (tracker.reachable and needs_cache)) or (
            tracker._probe_task is not None and not tracker._probe_task.done()
        ):
            return
        if not hasattr(hass, "async_create_background_task"):
            return

        async def _run() -> None:
            # A dedicated session prevents DNS validation/connection races and
            # avoids reusing HA's cookies, proxy settings, or credentials.
            async with aiohttp.TCPConnector(resolver=_PublicArtworkResolver()) as connector:
                async with aiohttp.ClientSession(
                    connector=connector, trust_env=False, cookie_jar=aiohttp.DummyCookieJar()
                ) as session:
                    if not is_fresh:
                        await tracker.async_probe_url(session, all_urls[0])
                    if cache_dir := resolve_artwork_cache_dir(hass):
                        await async_cache_artwork_urls(
                            hass, session, cache_dir, all_urls, tracker, timeout_seconds=tracker._timeout
                        )

        tracker._probe_task = hass.async_create_background_task(
            _run(),
            f"vidaa_artwork_probe_{getattr(entry, 'entry_id', 'entry')}",
        )

    client.register_applist_callback(_schedule_probe)
    entry.async_on_unload(lambda: client.unregister_applist_callback(_schedule_probe))
    entry.async_on_unload(tracker.cancel)

    existing_apps = getattr(client, "apps", None)
    if isinstance(existing_apps, list) and existing_apps:
        _schedule_probe(existing_apps)
