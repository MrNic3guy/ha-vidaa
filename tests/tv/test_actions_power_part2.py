"""Tests for Issue #92 connected-standby WoL fallback and non-inversion guards."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.tv.actions_power import async_turn_off_tv, async_turn_on_tv
from tests.tv.test_actions_power import DummyPowerClient


@pytest.mark.anyio
async def test_async_turn_on_tv_reconnect_suppresses_key_power_within_cooldown() -> None:
    """Reconnect loop skips KEY_POWER when within POWER_TOGGLE_COOLDOWN even if standby confirmed."""
    client = DummyPowerClient()
    client.connected = False
    client.is_on = False
    client.nudge_reconnect = MagicMock()
    client.async_ensure_connected = AsyncMock()
    client._last_power_toggle_time = time.monotonic()

    async def _reconnect_standby(_delay: float) -> None:
        client.connected = True
        now = time.monotonic()
        client._connected_time = now
        client._last_standby_time = now + 1

    with patch("asyncio.sleep", side_effect=_reconnect_standby):
        assert await async_turn_on_tv(client, mac_targets=["aa:bb:cc:dd:ee:ff"], timeout=0.5, settle_delay=0) is True

    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_not_awaited()
    assert client.is_on is True


@pytest.mark.anyio
async def test_async_turn_on_tv_falls_back_to_wol_when_standby_ignores_key_power() -> None:
    """Connected standby falls back to WoL when KEY_POWER fails to wake TV (Issue #92)."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False

    def _wake_via_wol(_targets, ip=None) -> bool:
        client.is_on = True
        return True

    client.send_wake_on_lan = MagicMock(side_effect=_wake_via_wol)
    with patch("asyncio.sleep", new_callable=AsyncMock):
        assert (
            await async_turn_on_tv(
                client,
                mac_targets=["aa:bb:cc:dd:ee:ff"],
                timeout=0.5,
                settle_delay=0,
                wake_confirm_timeout=0.05,
            )
            is True
        )

    client.async_send_key.assert_awaited_once_with("KEY_POWER")
    client.send_wake_on_lan.assert_called_once_with(["aa:bb:cc:dd:ee:ff"], ip="192.168.1.100")
    assert client.is_on is True


@pytest.mark.anyio
async def test_async_turn_on_tv_connected_wol_fallback_times_out_returns_false() -> None:
    """If both KEY_POWER and fallback WoL fail to wake a connected TV, return False."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False

    with patch("asyncio.sleep", new_callable=AsyncMock):
        assert (
            await async_turn_on_tv(
                client,
                mac_targets=["aa:bb:cc:dd:ee:ff"],
                timeout=0.05,
                settle_delay=0,
                wake_confirm_timeout=0.05,
            )
            is False
        )

    client.async_send_key.assert_awaited_once_with("KEY_POWER")
    client.send_wake_on_lan.assert_called_once_with(["aa:bb:cc:dd:ee:ff"], ip="192.168.1.100")
    assert client.is_on is False


@pytest.mark.anyio
async def test_async_turn_on_tv_wol_fallback_never_sends_second_key_power() -> None:
    """Even with confirmed standby and delayed wake after WoL, never send a second KEY_POWER."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False
    now = time.monotonic()
    client._connected_time = now
    client._last_standby_time = now + 1

    sleep_calls = 0

    async def _delayed_wake_after_wol(_delay: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if client.send_wake_on_lan.called and sleep_calls >= 3:
            client.is_on = True

    with patch("asyncio.sleep", side_effect=_delayed_wake_after_wol):
        assert (
            await async_turn_on_tv(
                client,
                mac_targets=["aa:bb:cc:dd:ee:ff"],
                timeout=2.0,
                settle_delay=0,
                wake_confirm_timeout=0.05,
            )
            is True
        )

    assert client.async_send_key.await_count == 1
    client.send_wake_on_lan.assert_called_once()
    assert client.is_on is True


@pytest.mark.anyio
async def test_async_turn_on_off_roundtrip_never_inverts_state() -> None:
    """Repeated turn_off / turn_on calls never invert power state or fire spurious WoL."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = True

    async def _toggle_key(_key: str) -> bool:
        client.is_on = not client.is_on
        return True

    client.async_send_key = AsyncMock(side_effect=_toggle_key)

    # 1. Turn off once -> sends KEY_POWER, no WoL; second turn_off is a no-op
    assert await async_turn_off_tv(client) is True
    assert await async_turn_off_tv(client) is True
    assert client.async_send_key.await_count == 1
    client.send_wake_on_lan.assert_not_called()
    assert client.is_on is False

    # 2. Immediate turn_on -> wakes via single KEY_POWER, no WoL; second turn_on is a no-op
    assert await async_turn_on_tv(client, settle_delay=0) is True
    assert await async_turn_on_tv(client, settle_delay=0) is True
    assert client.async_send_key.await_count == 2
    client.send_wake_on_lan.assert_not_called()
    assert client.is_on is True
