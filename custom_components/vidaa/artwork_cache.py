"""Local disk caching and Home Assistant static hosting for VIDAA app artwork."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import inspect
import ipaddress
import logging
import os
import tempfile
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp

from .const import DOMAIN

try:
    from homeassistant.components.http import StaticPathConfig
except ImportError:
    StaticPathConfig = None  # type: ignore[misc,assignment]

_LOGGER = logging.getLogger(__name__)

ARTWORK_STATIC_URL_PATH = "/vidaa_artwork"
ARTWORK_STATIC_REGISTERED_KEY = f"{DOMAIN}_artwork_static_registered"
ARTWORK_MAX_BYTES = 512 * 1024
ARTWORK_DOWNLOAD_CONCURRENCY = 4
_ARTWORK_MAX_REDIRECTS = 3
_CANDIDATE_EXTENSIONS = (".png", ".jpg", ".webp", ".gif")
_CONTENT_TYPE_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}


def extract_http_icon_url(raw_icon: Any) -> str | None:
    """Extract a clean HTTP(S) URL from a raw VIDAA httpIcon string."""
    if not isinstance(raw_icon, str) or "http" not in raw_icon:
        return None
    cleaned = "http" + raw_icon.split("http", 1)[1].strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return None


def extract_sample_artwork_url(apps: Any) -> str | None:
    """Return the first valid artwork URL from a TV applist payload."""
    if not isinstance(apps, list):
        return None
    for app in apps:
        if isinstance(app, dict) and (url := extract_http_icon_url(app.get("httpIcon"))):
            return url
    return None


def extract_all_artwork_urls(apps: Any) -> list[str]:
    """Return deduplicated valid artwork URLs from a TV applist payload."""
    if not isinstance(apps, list):
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for app in apps:
        if isinstance(app, dict) and (url := extract_http_icon_url(app.get("httpIcon"))) and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def artwork_url_hash(url: str) -> str:
    """Return a stable short hash stem for an app artwork URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def artwork_cache_filename(url: str, content_type: str = "") -> str:
    """Return deterministic cache filename for an artwork URL and MIME type."""
    stem = artwork_url_hash(url)
    ext = _CONTENT_TYPE_TO_EXT.get(content_type.split(";", 1)[0].strip().lower())
    if not ext:
        path = url.split("?", 1)[0].lower()
        for candidate in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
            if path.endswith(candidate):
                ext = ".jpg" if candidate == ".jpeg" else candidate
                break
    return f"{stem}{ext or '.png'}"


def _is_safe_artwork_url(url: str) -> bool:
    """Return True if url is an HTTP(S) URL not targeting local/private/link-local hosts."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".localhost", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def _has_valid_image_magic(data: bytes) -> bool:
    """Return True if data begins with a supported raster image file signature."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data.startswith((b"GIF87a", b"GIF89a")):
        return True
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"


async def _read_bounded_body(resp: Any, max_bytes: int = ARTWORK_MAX_BYTES) -> bytes | None:
    """Read response body up to max_bytes, streaming chunks when supported."""
    headers = getattr(resp, "headers", None)
    if headers and hasattr(headers, "get"):
        raw_len = headers.get("Content-Length") or headers.get("content-length")
        if raw_len is not None:
            with contextlib.suppress(ValueError, TypeError):
                if int(raw_len) > max_bytes:
                    return None

    content = getattr(resp, "content", None)
    iter_fn = getattr(content, "iter_chunked", None)
    if callable(iter_fn):
        chunk_iter = iter_fn(16384)
        if isinstance(content, aiohttp.StreamReader) or inspect.isasyncgen(chunk_iter):
            buf = bytearray()
            async for chunk in chunk_iter:
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    return None
            return bytes(buf) if buf else None

    body = await resp.read()
    if not isinstance(body, (bytes, bytearray)) or not body or len(body) > max_bytes:
        return None
    return bytes(body)


def resolve_artwork_cache_dir(hass: Any) -> str | None:
    """Resolve the local artwork cache directory under Home Assistant config_dir."""
    config = getattr(hass, "config", None)
    if config is None:
        return None
    path_fn = getattr(config, "path", None)
    if callable(path_fn):
        with contextlib.suppress(Exception):
            resolved = path_fn(".cache", "vidaa_artwork")
            if isinstance(resolved, (str, os.PathLike)):
                return os.fspath(resolved)
    config_dir = getattr(config, "config_dir", None)
    if isinstance(config_dir, (str, os.PathLike)):
        return os.path.join(os.fspath(config_dir), ".cache", "vidaa_artwork")
    return None


def scan_cached_artwork(
    cache_dir: str,
    urls: list[str],
    url_prefix: str = ARTWORK_STATIC_URL_PATH,
) -> dict[str, str]:
    """Return {remote_url: local_static_url} for all URLs already cached on disk."""
    if not os.path.isdir(cache_dir):
        return {}
    found: dict[str, str] = {}
    for url in urls:
        stem = artwork_url_hash(url)
        for ext in _CANDIDATE_EXTENSIONS:
            filename = f"{stem}{ext}"
            full_path = os.path.join(cache_dir, filename)
            if os.path.isfile(full_path) and os.path.getsize(full_path) > 0:
                found[url] = f"{url_prefix}/{filename}"
                break
    return found


def write_cached_artwork(cache_dir: str, filename: str, data: bytes) -> str:
    """Atomically write artwork bytes to cache_dir and return the file path."""
    os.makedirs(cache_dir, exist_ok=True)
    target = os.path.join(cache_dir, filename)
    fd, tmp_path = tempfile.mkstemp(dir=cache_dir, prefix=f".{filename}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise
    return target


async def async_register_artwork_static_path(hass: Any, cache_dir: str) -> None:
    """Register the static HTTP path for cached artwork once per Home Assistant instance."""
    if hass is None or StaticPathConfig is None:
        return
    http = getattr(hass, "http", None)
    register_fn = getattr(http, "async_register_static_paths", None)
    if not callable(register_fn):
        return
    data = getattr(hass, "data", None)
    if not isinstance(data, dict) or data.get(ARTWORK_STATIC_REGISTERED_KEY):
        return
    with contextlib.suppress(Exception):
        await hass.async_add_executor_job(os.makedirs, cache_dir, 0o755, True)
        await register_fn([StaticPathConfig(ARTWORK_STATIC_URL_PATH, cache_dir, cache_headers=True)])
        data[ARTWORK_STATIC_REGISTERED_KEY] = True


async def async_cache_artwork_urls(
    hass: Any,
    session: Any,
    cache_dir: str,
    urls: list[str],
    tracker: Any,
    *,
    timeout_seconds: float = 5.0,
) -> None:
    """Scan existing disk cache and download missing app artwork in the background."""
    if not urls or hass is None or not cache_dir:
        return

    await async_register_artwork_static_path(hass, cache_dir)

    if hasattr(hass, "async_add_executor_job"):
        existing = await hass.async_add_executor_job(scan_cached_artwork, cache_dir, urls)
    else:
        existing = scan_cached_artwork(cache_dir, urls)
    if existing:
        tracker.record_cached_urls(existing)

    if not getattr(tracker, "reachable", True) or session is None:
        return

    missing = [url for url in dict.fromkeys(urls) if url not in existing and tracker.get_cached_url(url) is None]
    if not missing:
        return

    sem = asyncio.Semaphore(ARTWORK_DOWNLOAD_CONCURRENCY)
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _fetch_one(url: str) -> tuple[str, str] | None:
        async with sem:
            try:
                current_url = url
                for _ in range(_ARTWORK_MAX_REDIRECTS + 1):
                    if not _is_safe_artwork_url(current_url):
                        return None
                    async with session.get(current_url, timeout=timeout, allow_redirects=False) as resp:
                        status = getattr(resp, "status", 0)
                        headers = getattr(resp, "headers", None)
                        if status in (301, 302, 303, 307, 308) and headers and hasattr(headers, "get"):
                            location = headers.get("Location") or headers.get("location")
                            if not isinstance(location, str) or not location.strip():
                                return None
                            current_url = urljoin(current_url, location.strip())
                            continue
                        if not (200 <= status < 300):
                            return None
                        ct = ""
                        if headers and hasattr(headers, "get"):
                            ct = str(headers.get("Content-Type") or headers.get("content-type") or "")
                        ct_clean = ct.split(";", 1)[0].strip().lower()
                        if ct_clean and ct_clean not in _CONTENT_TYPE_TO_EXT:
                            return None
                        body = await _read_bounded_body(resp, ARTWORK_MAX_BYTES)
                        if not body or not _has_valid_image_magic(body):
                            return None
                        filename = artwork_cache_filename(url, ct_clean)
                        if hasattr(hass, "async_add_executor_job"):
                            await hass.async_add_executor_job(write_cached_artwork, cache_dir, filename, body)
                        else:
                            write_cached_artwork(cache_dir, filename, body)
                        return url, f"{ARTWORK_STATIC_URL_PATH}/{filename}"
                return None
            except Exception as err:
                _LOGGER.debug("Failed to cache artwork %s: %s", url, err)
                return None

    results = await asyncio.gather(*(_fetch_one(u) for u in missing), return_exceptions=True)
    newly_cached = {res[0]: res[1] for res in results if isinstance(res, tuple) and len(res) == 2}
    if newly_cached:
        tracker.record_cached_urls(newly_cached)
