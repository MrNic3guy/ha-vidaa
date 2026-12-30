"""Artwork URL extraction, filename hashing, and SSRF validation helpers."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import urlsplit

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
    if not isinstance(raw_icon, str):
        return None
    if match := re.search(r"https?://\S+", raw_icon):
        return match.group(0).strip()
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


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _is_safe_artwork_url(url: str) -> bool:
    """Return True for HTTPS URLs targeting only public hosts and the standard HTTPS port."""
    if any(ord(char) < 32 or ord(char) == 127 for char in url):
        return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.port not in (None, 443):
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
    except ValueError:
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".localhost", ".internal")):
        return False
    try:
        return _is_public_ip(ipaddress.ip_address(host))
    except ValueError:
        return True


async def _is_safe_artwork_url_async(url: str) -> bool:
    """Validate URL syntax, port, and resolved DNS IP addresses against SSRF."""
    if not _is_safe_artwork_url(url):
        return False
    host = (urlsplit(url).hostname or "").strip().lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    resolved = [info[4][0] for info in infos if info[4]]
    if not resolved:
        return False
    for addr in resolved:
        try:
            if not _is_public_ip(ipaddress.ip_address(str(addr).split("%", 1)[0])):
                return False
        except ValueError:
            return False
    return True


def _has_valid_image_magic(data: bytes) -> bool:
    """Return True if data begins with a supported raster image file signature."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if data.startswith(b"\xff\xd8\xff"):
        return True
    if data.startswith((b"GIF87a", b"GIF89a")):
        return True
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
