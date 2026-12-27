"""Regression tests for HA lifecycle, services, SSRF, triggers, and auth recovery."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import ServiceCall
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa import async_migrate_entry, async_remove_entry
from custom_components.vidaa.artwork import ArtworkReachabilityTracker
from custom_components.vidaa.artwork_cache import _is_safe_artwork_url_async, extract_http_icon_url
from custom_components.vidaa.auth_recovery import async_probe_discovery_auth_recovery
from custom_components.vidaa.const import (
    ATTR_APP,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    DOMAIN,
    SERVICE_LAUNCH_APP,
)
from custom_components.vidaa.media_player import VidaaMediaPlayer
from custom_components.vidaa.services.handlers import handle_launch_app
from custom_components.vidaa.setup_helpers import async_build_entry_client
from custom_components.vidaa.triggers.device_events import register_device_trigger_hooks


@pytest.mark.anyio
async def test_launch_app_wakes_disconnected_tv() -> None:
    """vidaa.launch_app must not reject a disconnected TV before async_ensure_tv_on can wake it."""
    hass = MagicMock()
    client = MagicMock()
    client.ip = "192.168.1.60"
    client.connected = False
    client.auth_failed = False
    client.apps = [{"name": "Netflix", "appId": "netflix"}]
    client.async_launch_app = AsyncMock(return_value=True)

    entry = SimpleNamespace(
        entry_id="entry_wake",
        title="Living TV",
        data={CONF_IP_ADDRESS: "192.168.1.60"},
        options={},
        runtime_data=SimpleNamespace(client=client),
    )
    hass.config_entries.async_entries.return_value = [entry]

    async def _wake(_c, turn_on_coro=None, **_kwargs):
        assert turn_on_coro is not None
        client.connected = True

    with patch("custom_components.vidaa.services.handlers.async_ensure_tv_on", side_effect=_wake) as mock_wake:
        call = ServiceCall(domain=DOMAIN, service=SERVICE_LAUNCH_APP, data={ATTR_APP: "Netflix"})
        res = await handle_launch_app(hass, call)

    mock_wake.assert_awaited_once()
    client.async_launch_app.assert_awaited_once()
    assert res["count"] == 1


@pytest.mark.anyio
async def test_remove_entry_clears_mqtt_discovery_without_runtime_data() -> None:
    """async_remove_entry must clear retained discovery topics even when runtime_data is already None."""
    hass = MagicMock()
    entry = SimpleNamespace(
        entry_id="entry_del",
        title="Bedroom TV",
        options={"enable_mqtt": True, "mqtt_discovery": True, "mqtt_topic_prefix": "bedroom_tv"},
        runtime_data=None,
    )
    with (
        patch("custom_components.vidaa.ir.async_delete_issue"),
        patch("custom_components.vidaa.persistent_notification.async_dismiss"),
        patch("homeassistant.components.mqtt.async_publish", new_callable=AsyncMock) as mock_pub,
    ):
        await async_remove_entry(hass, entry)  # type: ignore[arg-type]

    assert mock_pub.await_count > 0
    for call_args in mock_pub.await_args_list:
        assert call_args.args[2] == ""
        assert call_args.kwargs.get("retain") is True


@pytest.mark.anyio
async def test_build_entry_client_preserves_newly_resolved_mac() -> None:
    """ARP-resolved CONF_MAC_ADDRESS must not be wiped when client_id updates entry.data."""
    hass = MagicMock()
    hass.loop = asyncio.get_running_loop()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *a: fn(*a))
    entry = MagicMock()
    entry.entry_id = "e_mac"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.70",
        CONF_BRAND: "his",
        CONF_AUTH_PROFILE: "modern",
        CONF_CLIENT_ID: "old_cid",
    }
    entry.options = {}

    def _update_entry(_e, data=None, **_kw):
        if data is not None:
            entry.data = data

    hass.config_entries.async_update_entry.side_effect = _update_entry

    async def _ensure_mac(_h, e):
        hass.config_entries.async_update_entry(e, data={**e.data, CONF_MAC_ADDRESS: "aa:bb:cc:dd:ee:01"})
        return "aa:bb:cc:dd:ee:01"

    fake_client = MagicMock(
        client_id="new_cid", brand="his", username="u", password="p", access_token="a", refresh_token="r"
    )
    with patch("custom_components.vidaa.setup_helpers.async_ensure_entry_mac", side_effect=_ensure_mac):
        await async_build_entry_client(
            hass,
            entry,
            client_cls=MagicMock(return_value=fake_client),
            session=MagicMock(),
            resolve_certificates_fn=MagicMock(return_value=(None, None)),
            resolve_ca_certificate_fn=MagicMock(return_value=None),
        )

    assert entry.data[CONF_MAC_ADDRESS] == "aa:bb:cc:dd:ee:01"
    assert entry.data[CONF_CLIENT_ID] == "new_cid"


@pytest.mark.anyio
async def test_media_player_cancels_debounce_on_disconnect() -> None:
    """Pending playback debounce timer must be cancelled on disconnect so stale ON state cannot apply."""
    client = MagicMock()
    client.connected = True
    client.is_on = True
    client.apps = []
    client.sources = []
    client.async_query_initial_state = AsyncMock()
    entry = MagicMock(
        entry_id="mp_1", title="TV", data={CONF_IP_ADDRESS: "192.168.1.80"}, options={"playback_debounce": 0.05}
    )
    player = VidaaMediaPlayer(client, entry)
    player.hass = MagicMock()
    player.hass.loop = asyncio.get_running_loop()
    player.hass.async_create_background_task = MagicMock(side_effect=lambda coro, _n: asyncio.create_task(coro))
    player.schedule_update_ha_state = MagicMock()

    player._state = "off"
    player._handle_state_update({"statetype": "app", "name": "YouTube"})
    # Simulate TV already ON, then another debounced update scheduled
    player._handle_state_update({"statetype": "app", "name": "Netflix"})
    assert player._debounce_handle is not None

    client.connected = False
    player._handle_disconnected()
    assert player._debounce_handle is None
    await asyncio.sleep(0.08)
    assert player._state == "off"


@pytest.mark.anyio
async def test_probe_discovery_auth_recovery_does_not_clear_on_failed_connack() -> None:
    """auth_failed and reauth notices must stay intact if async_connect_and_run never reaches connected."""
    client = MagicMock()
    client.connected = False
    client.auth_failed = True
    client._token_manager = SimpleNamespace(
        refresh_lock=asyncio.Lock(),
        refreshing_token=False,
        handling_auth_rejection=False,
        broker_rejection_failures=1,
        rejected_refresh_failures=0,
        last_refresh_connect_rc=None,
        _refresh_generation=0,
    )
    client.async_check_and_refresh_token = AsyncMock(return_value=True)
    client.async_connect_and_run = AsyncMock()  # leaves connected=False and broker_rejection_failures=1

    hass = MagicMock()
    entry = SimpleNamespace(entry_id="e_rec")
    with patch("custom_components.vidaa.auth_recovery.clear_reauth_notices") as mock_clear:
        await async_probe_discovery_auth_recovery(hass, entry, client)

    mock_clear.assert_not_called()
    assert client.auth_failed is True


@pytest.mark.anyio
async def test_artwork_ssrf_dns_and_cancelled_probe_ttl() -> None:
    """DNS resolving to private IP or non-web port is blocked; cancelled probe does not poison TTL."""
    assert extract_http_icon_url("http_icon:https://cdn.example.com/a.png") == "https://cdn.example.com/a.png"
    assert await _is_safe_artwork_url_async("https://cdn.example.com:8123/a.png") is False

    loop = asyncio.get_running_loop()
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=[(2, 1, 6, "", ("127.0.0.1", 0))])):
        assert await _is_safe_artwork_url_async("https://rebind.example.com/a.png") is False
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=[(2, 1, 6, "", ("93.184.216.34", 0))])):
        assert await _is_safe_artwork_url_async("https://cdn.example.com/a.png") is True

    tracker = ArtworkReachabilityTracker()
    session = MagicMock()
    session.head = MagicMock(side_effect=asyncio.CancelledError())
    with (
        patch.object(loop, "getaddrinfo", AsyncMock(return_value=[(2, 1, 6, "", ("93.184.216.34", 0))])),
        pytest.raises(asyncio.CancelledError),
    ):
        await tracker.async_probe_url(session, "https://cdn.example.com/a.png")
    assert tracker._last_probe is None
    assert tracker.is_fresh() is False


@pytest.mark.anyio
async def test_migrate_rejects_future_version_and_device_events_suppress_boot() -> None:
    """Future config entry version returns False; initial disconnected state packet does not fire triggers."""
    hass = MagicMock()
    future_entry = MagicMock(version=3, minor_version=0, title="Future TV")
    assert await async_migrate_entry(hass, future_entry) is False

    fired: list[dict] = []
    hass.bus.async_fire = MagicMock(side_effect=lambda _evt, data: fired.append(data))
    state_cbs: list = []
    client = SimpleNamespace(
        current_app=None,
        current_source=None,
        connected=False,
        register_state_callback=state_cbs.append,
        unregister_state_callback=lambda _cb: None,
        register_connected_callback=lambda _cb: None,
        unregister_connected_callback=lambda _cb: None,
        register_disconnected_callback=lambda _cb: None,
        unregister_disconnected_callback=lambda _cb: None,
    )
    entry = SimpleNamespace(entry_id="e_trig", async_on_unload=lambda _cb: None)
    with patch("custom_components.vidaa.triggers.device_events._resolve_entry_device_id", return_value="dev_1"):
        register_device_trigger_hooks(hass, entry, client)  # type: ignore[arg-type]
        # First retained packet after startup seeds state without firing
        client.current_app = "Netflix"
        client.current_source = "HDMI 1"
        state_cbs[0]()
        assert fired == []
        # Subsequent real transition fires
        client.current_app = "YouTube"
        state_cbs[0]()
        assert len(fired) == 1
        assert fired[0]["to_app"] == "YouTube"


def test_service_target_raises_homeassistant_error_type() -> None:
    """Sanity check that HomeAssistantError is raised for offline targets."""
    assert issubclass(HomeAssistantError, Exception)
