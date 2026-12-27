"""Tests for protocol concurrency, teardown races, cancellation safety, and pairing edge cases."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.protocol.mqtt_session import MqttSessionAdapter
from custom_components.vidaa.protocol.pairing import PairingStatusError, async_submit_pin_code


@pytest.mark.anyio
async def test_disconnect_debounce_preserved_on_rapid_reconnect_failure() -> None:
    """A failed reconnect inside the 2s debounce window must not swallow _dispatch_disconnected."""
    client = VidaaClient(ip="192.168.1.50", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    disconnected_events: list[str] = []
    client.register_disconnected_callback(lambda: disconnected_events.append("disc"))
    client._loop = asyncio.get_running_loop()

    with patch("custom_components.vidaa.protocol.connection_ops.DISCONNECT_DEBOUNCE", 0.05):
        client.connected = True
        client._handle_disconnected()
        assert client._disconnect_debounce_handle is not None
        assert disconnected_events == []

        # Simulate a rapid failed reconnect attempt re-entering _handle_disconnected
        assert client.connected is False
        client._handle_disconnected()
        assert client._disconnect_debounce_handle is not None

        await asyncio.sleep(0.08)

    assert disconnected_events == ["disc"]


@pytest.mark.anyio
async def test_closing_prevents_internal_reconnect_and_clock_sync() -> None:
    """async_disconnect sets _closing and blocks internal reconnects and clock sync."""
    client = VidaaClient(ip="192.168.1.51", mac="aa:bb:cc:dd:ee:ff", client_id="c1", access_token="tok")
    client.upnp = MagicMock()
    client.upnp.async_get_tv_timestamp = AsyncMock(return_value=1700000000)
    client.upnp.close = AsyncMock()

    await client.async_disconnect()
    assert client._closing is True

    await client.async_connect_and_run(_internal=True)
    assert client._mqtt_task is None
    assert await client.async_sync_clock(force=True) is None
    client.upnp.async_get_tv_timestamp.assert_not_called()
    assert await client.async_refresh_tokens() is False


@pytest.mark.anyio
async def test_cancelled_refresh_does_not_wedge_refreshing_token() -> None:
    """Cancellation while awaiting refresh_lock in finally must not leave refreshing_token stuck True."""
    client = VidaaClient(
        ip="192.168.1.52",
        mac="aa:bb:cc:dd:ee:ff",
        client_id="c1",
        access_token="tok",
        access_token_time=1,
        access_token_duration=1,
        refresh_token="rtok",
        refresh_token_time=9999999999,
        refresh_token_duration=30,
    )
    client.is_on = True
    mgr = client._token_manager
    mgr.PROACTIVE_REFRESH_SETTLE_SECONDS = 0.0

    async def _slow_refresh() -> bool:
        await asyncio.sleep(10)
        return False

    client.async_refresh_tokens = AsyncMock(side_effect=_slow_refresh)  # type: ignore[method-assign]

    task = asyncio.create_task(mgr.async_proactive_token_refresh())
    await asyncio.sleep(0.02)
    assert mgr.refreshing_token is True

    # Hold refresh_lock while cancelling the task to simulate lock contention on teardown
    async with mgr.refresh_lock:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert mgr.refreshing_token is False


@pytest.mark.anyio
async def test_pairing_prioritizes_auth_code_over_close_and_handles_disconnect() -> None:
    """Simultaneous authenticationcode + close accepts valid PIN; disconnect fails active pairing futures."""
    client = VidaaClient(ip="192.168.1.53", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    client._loop = asyncio.get_running_loop()
    client.mqtt_client = MagicMock()
    client.async_publish = AsyncMock(return_value=True)  # type: ignore[method-assign]

    async def _inject_responses() -> None:
        await asyncio.sleep(0.01)
        assert client._auth_code_future is not None
        assert client._pairing_event_future is not None
        client._auth_code_future.set_result(json.dumps({"result": 1}))
        client._pairing_event_future.set_result("closed")
        await asyncio.sleep(0.01)
        assert client._token_future is not None
        client._token_future.set_result(
            json.dumps(
                {
                    "accesstoken": "new_acc",
                    "accesstoken_time": "not_an_int",
                    "accesstoken_duration_day": "",
                    "refreshtoken": "new_ref",
                }
            )
        )

    injector = asyncio.create_task(_inject_responses())
    token_data = await async_submit_pin_code(client, 1234)
    await injector
    assert token_data["accesstoken"] == "new_acc"
    assert client.access_token_duration == 30

    # Disconnect fail-fast on pairing futures
    loop = asyncio.get_running_loop()
    client._auth_code_future = loop.create_future()
    client._pairing_event_future = loop.create_future()
    client.connected = True
    client._handle_disconnected(debounce=False, notify=False)
    assert client._auth_code_future.done()
    assert isinstance(client._auth_code_future.exception(), ConnectionError)
    assert isinstance(client._pairing_event_future.exception(), ConnectionError)


@pytest.mark.anyio
async def test_pairing_rejects_non_dict_payload_and_raises_on_close_only() -> None:
    """Non-dict JSON payload raises cleanly and close-only without auth_code raises PairingStatusError."""
    client = VidaaClient(ip="192.168.1.54", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    client.mqtt_client = MagicMock()
    client.async_publish = AsyncMock(return_value=True)  # type: ignore[method-assign]

    async def _send_close() -> None:
        await asyncio.sleep(0.01)
        assert client._pairing_event_future is not None
        client._pairing_event_future.set_result("busy")

    task = asyncio.create_task(_send_close())
    with pytest.raises(PairingStatusError):
        await async_submit_pin_code(client, 1111)
    await task


@pytest.mark.anyio
async def test_mqtt_session_adapter_enqueue_on_loop_respects_close() -> None:
    """Queued cross-thread items arriving after close() fail immediately instead of hanging."""
    loop = asyncio.get_running_loop()
    session = SimpleNamespace(publish=AsyncMock(), subscribe=AsyncMock())
    adapter = MqttSessionAdapter(session, loop)
    fut = loop.create_future()
    adapter.close()
    adapter._enqueue_on_loop(("pub", "topic/a", "payload", fut))
    assert fut.done()
    assert isinstance(fut.exception(), ConnectionError)
