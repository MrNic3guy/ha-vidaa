"""Targeted branch coverage tests for artwork_cache, auth_recovery, and diagnostics."""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.artwork_cache import (
    ARTWORK_MAX_BYTES,
    ARTWORK_STATIC_REGISTERED_KEY,
    ARTWORK_STATIC_URL_PATH,
    _has_valid_image_magic,
    _read_bounded_body,
    artwork_cache_filename,
    async_cache_artwork_urls,
    async_register_artwork_static_path,
    extract_all_artwork_urls,
    extract_sample_artwork_url,
    resolve_artwork_cache_dir,
    scan_cached_artwork,
    write_cached_artwork,
)
from custom_components.vidaa.auth_recovery import async_force_reconnect_client, clear_reauth_notices
from custom_components.vidaa.const import CONF_IP_ADDRESS
from custom_components.vidaa.diagnostics import async_get_config_entry_diagnostics


def test_artwork_url_and_magic_helpers(tmp_path) -> None:
    """Cover URL extraction, magic bytes, filename hashing, and cache dir resolution."""
    assert extract_sample_artwork_url("bad") is None
    assert extract_all_artwork_urls("bad") == []
    apps = [
        "skip",
        {"httpIcon": "no_url"},
        {"httpIcon": "https://cdn.example.com/a.jpeg?w=10"},
        {"httpIcon": "https://cdn.example.com/a.jpeg?w=10"},
    ]
    assert extract_sample_artwork_url(apps) == "https://cdn.example.com/a.jpeg?w=10"
    assert extract_all_artwork_urls(apps) == ["https://cdn.example.com/a.jpeg?w=10"]

    assert artwork_cache_filename("https://cdn.example.com/a.jpeg?w=10").endswith(".jpg")
    assert artwork_cache_filename("https://cdn.example.com/a", "image/webp; charset=utf-8").endswith(".webp")
    assert _has_valid_image_magic(b"\x89PNG\r\n\x1a\nxxxx") is True
    assert _has_valid_image_magic(b"\xff\xd8\xff\xe0") is True
    assert _has_valid_image_magic(b"GIF89a1234") is True
    assert _has_valid_image_magic(b"RIFF1234WEBP") is True
    assert _has_valid_image_magic(b"<svg/>") is False

    hass_cfg_dir = SimpleNamespace(config=SimpleNamespace(config_dir=str(tmp_path)))
    assert resolve_artwork_cache_dir(hass_cfg_dir) == os.path.join(str(tmp_path), ".cache", "vidaa_artwork")
    assert resolve_artwork_cache_dir(SimpleNamespace(config=None)) is None

    # Atomic write + scan
    cache_dir = str(tmp_path / "cache")
    assert scan_cached_artwork(cache_dir, ["https://cdn.example.com/a.png"]) == {}
    fname = artwork_cache_filename("https://cdn.example.com/a.png", "image/png")
    write_cached_artwork(cache_dir, fname, b"\x89PNG\r\n\x1a\n123")
    found = scan_cached_artwork(cache_dir, ["https://cdn.example.com/a.png"])
    assert found["https://cdn.example.com/a.png"] == f"{ARTWORK_STATIC_URL_PATH}/{fname}"


@pytest.mark.anyio
async def test_read_bounded_body_and_async_cache_artwork_urls(tmp_path) -> None:
    """Cover chunked size enforcement, redirect/status guards, and static path registration."""
    oversize_hdr = SimpleNamespace(headers={"Content-Length": str(ARTWORK_MAX_BYTES + 1)}, read=AsyncMock())
    assert await _read_bounded_body(oversize_hdr) is None

    async def _chunk_gen(_size):
        yield b"a" * (ARTWORK_MAX_BYTES + 1)

    oversize_stream = SimpleNamespace(
        headers={},
        content=SimpleNamespace(iter_chunked=_chunk_gen),
        read=AsyncMock(),
    )
    assert await _read_bounded_body(oversize_stream) is None

    hass = MagicMock()
    hass.data = {}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *a: fn(*a))
    hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())

    cache_dir = str(tmp_path / "art")
    with patch("custom_components.vidaa.artwork_cache.StaticPathConfig", lambda *a, **kw: (a, kw)):
        await async_register_artwork_static_path(hass, cache_dir)
        assert hass.data[ARTWORK_STATIC_REGISTERED_KEY] is True
        # Second call is a no-op
        await async_register_artwork_static_path(hass, cache_dir)
        hass.http.async_register_static_paths.assert_awaited_once()

    # Download with redirect + valid PNG
    png_bytes = b"\x89PNG\r\n\x1a\npayload"
    resp_redir = SimpleNamespace(status=302, headers={"Location": "https://cdn.example.com/final.png"})
    resp_ok = SimpleNamespace(
        status=200, headers={"Content-Type": "image/png"}, content=None, read=AsyncMock(return_value=png_bytes)
    )

    class _Ctx:
        def __init__(self, r):
            self._r = r

        async def __aenter__(self):
            return self._r

        async def __aexit__(self, *_a):
            return False

    session = MagicMock()
    session.get = MagicMock(side_effect=[_Ctx(resp_redir), _Ctx(resp_ok)])
    tracker = MagicMock(reachable=True)
    tracker.get_cached_url.return_value = None

    loop = asyncio.get_running_loop()
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=[(2, 1, 6, "", ("93.184.216.34", 0))])):
        await async_cache_artwork_urls(hass, session, cache_dir, ["https://cdn.example.com/start.png"], tracker)

    tracker.record_cached_urls.assert_called_once()


@pytest.mark.anyio
async def test_auth_recovery_force_reconnect_paths() -> None:
    """Cover auth_recovery rejection, timeout, and exception restoration paths."""
    clear_reauth_notices(None, "e1")

    client = MagicMock()
    client.ip = "192.168.1.90"
    client.connected = False
    client.auth_failed = True
    client.async_disconnect = AsyncMock()
    client.async_connect_and_run = AsyncMock()
    client._token_manager = SimpleNamespace(
        rejected_refresh_failures=1,
        broker_rejection_failures=1,
        last_refresh_attempt=1.0,
        last_refresh_connect_rc=5,
        handling_auth_rejection=False,
        refreshing_token=False,
        cancel_rejected_retry=MagicMock(),
    )

    # Broker rejects immediately during connect loop
    with (
        patch("custom_components.vidaa.auth_recovery.asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(HomeAssistantError),
    ):
        await async_force_reconnect_client(MagicMock(), "e1", client)
    assert client.auth_failed is True
    client._token_manager.cancel_rejected_retry.assert_called_once()

    # Unreachable timeout
    client.auth_failed = False
    client._token_manager.broker_rejection_failures = 0
    with (
        patch("custom_components.vidaa.auth_recovery.asyncio.sleep", new_callable=AsyncMock),
        pytest.raises(HomeAssistantError),
    ):
        await async_force_reconnect_client(MagicMock(), "e1", client)

    # Unexpected connect exception
    client.auth_failed = True
    client.async_connect_and_run = AsyncMock(side_effect=OSError("boom"))
    with pytest.raises(HomeAssistantError):
        await async_force_reconnect_client(MagicMock(), "e1", client)
    assert client.auth_failed is True


@pytest.mark.anyio
async def test_diagnostics_sync_fallback_and_error_handling() -> None:
    """Cover diagnostics fingerprint fallback and error resilience."""
    hass = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=RuntimeError("no upnp"))
    client = SimpleNamespace(
        ip="192.168.1.91",
        connected=False,
        is_on=False,
        brand="his",
        auth_profile="modern",
        use_ssl=True,
        mac="aa:bb:cc:dd:ee:ff",
        mac_wifi=None,
        mac_ethernet=None,
        client_id="cid",
        tv_timestamp=0,
        clock_offset=0,
        last_clock_sync=None,
        access_token_time=0,
        access_token_duration=0,
        refresh_token="rtok",
        refresh_token_time=0,
        refresh_token_duration=0,
        auth_failed=False,
        sources=[],
        apps=[],
        channels=[],
        current_source=None,
        current_app=None,
        _token_manager=None,
        get_device_fingerprint=MagicMock(return_value={"serialNumber": "SECRET"}),
    )
    entry = SimpleNamespace(
        entry_id="diag_1",
        title="TV",
        version=2,
        minor_version=3,
        data={CONF_IP_ADDRESS: "192.168.1.91"},
        options={},
        runtime_data=SimpleNamespace(client=client),
    )
    diag = await async_get_config_entry_diagnostics(hass, entry)  # type: ignore[arg-type]
    assert diag["entry"]["entry_id"] == "diag_1"
    assert diag["device_fingerprint"] is None
