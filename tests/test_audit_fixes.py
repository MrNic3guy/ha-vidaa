"""Regression tests for audit fixes (probe, channels, state, callbacks, auth, artwork)."""

from __future__ import annotations

import asyncio
import json
import ssl
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.vidaa.artwork import ArtworkReachabilityTracker, _is_valid_image_response
from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.lifecycle_hooks import register_device_info_enrichment
from custom_components.vidaa.media_player.state_handler import MediaPlayerStateHandlerMixin
from custom_components.vidaa.mqtt.command_handlers import handle_channel as mqtt_handle_channel
from custom_components.vidaa.mqtt.commands import async_execute_mqtt_json_commands
from custom_components.vidaa.protocol.cert_profiles import resolve_certificates
from custom_components.vidaa.protocol.ping import async_ping_tv
from custom_components.vidaa.services.handlers_media import handle_change_channel
from custom_components.vidaa.tv.actions_media import async_request_app_icon, async_stop_dlna
from custom_components.vidaa.tv.media_actions import async_execute_play_media
from custom_components.vidaa.tv.media_broadcast import parse_volume_broadcast
from custom_components.vidaa.tv.probe import async_probe_tv_features
from custom_components.vidaa.tv.probe_report import generate_markdown_report
from custom_components.vidaa.tv.settings import SettingMenuItem
from custom_components.vidaa.tv.state import apply_state_update


def test_probe_converts_sound_settings_dict_and_unregisters_callbacks() -> None:
    """async_probe_tv_features converts dict sound_settings to list and unregisters callbacks."""
    client = VidaaClient("192.168.1.50", mac="AA:BB:CC:DD:EE:FF")
    client.connected = True
    client.sound_settings = {
        1: SettingMenuItem(menu_id=1, name="Sound Mode", value="Standard", options=["Standard", "Theatre"]),
    }
    client.async_query_initial_state = AsyncMock()  # type: ignore[method-assign]
    client.async_get_sound_settings = AsyncMock()  # type: ignore[method-assign]
    client.async_get_platform_capability = AsyncMock()  # type: ignore[method-assign]

    with patch("custom_components.vidaa.protocol.discovery.probe_udp_port", return_value=None):
        result = asyncio.run(async_probe_tv_features(client, wait_time=0.0))

    assert isinstance(result.sound_settings, list)
    assert len(result.sound_settings) == 1
    assert result.sound_settings[0].name == "Sound Mode"
    report = generate_markdown_report("192.168.1.50", {"tcp_port_open": True, "tls_handshake": True}, result)
    assert "Sound Mode" in report
    for event in ("state", "volume", "sourcelist", "applist", "sound"):
        assert client._callbacks[event] == []


def test_live_tv_observation_preserves_channel_param() -> None:
    """Observing a Live TV channel preserves channel_param and existing TV-fetched channels."""
    client = VidaaClient("192.168.1.50", mac="AA:BB:CC:DD:EE:FF")
    client.channels = [
        {"channel_num": "7", "channel_name": "Seven", "num": "7", "name": "Seven", "channel_param": "p_7"},
        {"channel_num": "9", "channel_name": "Nine", "num": "9", "name": "Nine", "channel_param": "p_9"},
    ]
    apply_state_update(client, {"statetype": "livetv", "channel_num": "10", "channel_name": "Ten"})

    by_num = {ch["channel_num"]: ch for ch in client.channels}
    assert by_num["7"]["channel_param"] == "p_7"
    assert by_num["9"]["channel_param"] == "p_9"
    assert by_num["10"]["channel_name"] == "Ten"

    class _DummyMediaPlayer(MediaPlayerStateHandlerMixin):
        def __init__(self, c: VidaaClient) -> None:
            self._client = c
            self._state = "on"
            self._source = "TV"
            self._app_id = None
            self._connected_device = None
            self._channel_name = None
            self._channel_num = None
            self._paused = False
            self._source_dict = {"TV": {}}
            self._app_dict = {}
            self._channel_infos: dict[str, Any] = {}
            self._preset_channel_numbers: set[str] = set()
            self.hass = None

    mp = _DummyMediaPlayer(client)
    mp._apply_state_payload(
        {
            "statetype": "livetv",
            "is_on": True,
            "source": "TV",
            "connected_device": None,
            "channel_name": "SBS",
            "channel_num": "3",
        }
    )
    mp_by_num = {ch["channel_num"]: ch for ch in client.channels}
    assert mp_by_num["7"]["channel_param"] == "p_7"
    assert mp_by_num["3"]["channel_name"] == "SBS"


def test_callbacks_use_spawn_when_available() -> None:
    """_dispatch_channellist_info_update and _schedule_list_refresh route tasks via _spawn."""
    client = VidaaClient("192.168.1.50", mac="AA:BB:CC:DD:EE:FF")
    spawned: list[Any] = []

    def _fake_spawn(coro: Any) -> None:
        spawned.append(coro)
        coro.close()

    client._spawn = _fake_spawn  # type: ignore[method-assign]
    client._dispatch_channellist_info_update([{"list_para": "dvb", "list_name": "DTV"}])
    client._schedule_list_refresh("applist")
    assert len(spawned) == 2


def test_parse_volume_broadcast_string_booleans() -> None:
    """parse_volume_broadcast parses '0', 'false', 'true', 'on' consistently."""
    assert parse_volume_broadcast({"volume_type": 2, "volume_value": "0"}, 10, 0, True) == (10, 0, False)
    assert parse_volume_broadcast({"muted": "false"}, 10, 0, True) == (10, 0, False)
    assert parse_volume_broadcast({"muted": "true"}, 10, 0, False) == (10, 0, True)
    assert parse_volume_broadcast({"is_mute": "on"}, 10, 0, False) == (10, 0, True)


def test_channel_tuning_supports_names_subchannels_and_rejects_empty() -> None:
    """Service, MQTT bridge, and play_media handle channel_param, subchannels, and invalid names."""
    client = SimpleNamespace(
        ip="192.168.1.50",
        connected=True,
        is_on=True,
        auth_failed=False,
        channels=[{"channel_num": "2", "channel_name": "ABC", "channel_param": "param_abc"}],
        async_change_channel_param=AsyncMock(return_value=True),
        async_send_command=AsyncMock(return_value=True),
        async_send_key=AsyncMock(return_value=True),
    )

    with patch("custom_components.vidaa.services.handlers_media._resolve_service_targets", return_value=[client]):
        res = asyncio.run(handle_change_channel(MagicMock(), SimpleNamespace(data={"channel": "ABC", "delay": 0})))
        assert res["count"] == 1
        client.async_change_channel_param.assert_awaited_once_with("param_abc")

        res_sub = asyncio.run(handle_change_channel(MagicMock(), SimpleNamespace(data={"channel": "7.1", "delay": 0})))
        assert res_sub["count"] == 1
        assert [c.args[0] for c in client.async_send_command.call_args_list] == [
            "KEY_7",
            "KEY_CHANNELDOT",
            "KEY_1",
            "KEY_OK",
        ]

        with pytest.raises(ServiceValidationError):
            asyncio.run(handle_change_channel(MagicMock(), SimpleNamespace(data={"channel": "Unknown", "delay": 0})))

    client.async_change_channel_param.reset_mock()
    client.async_send_command.reset_mock()
    assert asyncio.run(mqtt_handle_channel(client, "ABC")) is True
    client.async_change_channel_param.assert_awaited_once_with("param_abc")

    assert asyncio.run(mqtt_handle_channel(client, "7-1")) is True
    assert [c.args[0] for c in client.async_send_command.call_args_list] == [
        "KEY_7",
        "KEY_CHANNELDOT",
        "KEY_1",
        "KEY_OK",
    ]
    assert asyncio.run(async_execute_play_media(client, {}, "channel", "NonExistent")) is False  # type: ignore[arg-type]


def test_ping_skips_tls_when_use_ssl_false() -> None:
    """async_ping_tv skips TLS handshake and forwards use_ssl=False when use_ssl is False."""
    writer = MagicMock()
    writer.wait_closed = AsyncMock()
    with (
        patch("asyncio.open_connection", AsyncMock(return_value=(MagicMock(), writer))),
        patch("custom_components.vidaa.protocol.ping.async_test_tv_ssl_connection", AsyncMock()) as mock_tls,
        patch(
            "custom_components.vidaa.protocol.ping.async_probe_tv_auth_methods",
            AsyncMock(return_value={"legacy_static": {"supported": True}}),
        ) as mock_probe,
    ):
        res = asyncio.run(async_ping_tv("192.168.1.50", use_ssl=False))

    mock_tls.assert_not_awaited()
    assert mock_probe.await_args is not None
    assert mock_probe.await_args.kwargs["use_ssl"] is False
    assert res["tcp_port_open"] is True
    assert res["tls_handshake"] is False


def test_device_info_enrichment_normalizes_mac_before_secondary_check() -> None:
    """Uppercase/hyphenated primary MAC does not get duplicated into secondary_mac_address."""
    client = VidaaClient("192.168.1.50", mac="AA-BB-CC-DD-EE-FF")
    client.mac_wifi = "aa:bb:cc:dd:ee:ff"
    entry = SimpleNamespace(
        entry_id="e1",
        data={"mac_address": "AA-BB-CC-DD-EE-FF"},
        options={},
        async_on_unload=lambda fn: None,
    )
    device = SimpleNamespace(id="d1", model=None, manufacturer=None, sw_version=None, connections=set())
    dev_reg = SimpleNamespace(
        async_get_device_by_identifier=lambda *_a: device,
        async_update_device=MagicMock(),
    )
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=MagicMock()))

    with patch("custom_components.vidaa.lifecycle_hooks._active_dr") as mock_dr:
        mock_dr.return_value = SimpleNamespace(
            CONNECTION_NETWORK_MAC="mac",
            format_mac=lambda m: str(m).replace("-", ":").lower(),
            async_get=lambda _h: dev_reg,
        )
        register_device_info_enrichment(hass, entry, client)  # type: ignore[arg-type]
        client._dispatch_device_info_update({})

    hass.config_entries.async_update_entry.assert_not_called()


def test_mqtt_batch_aborts_after_failed_power_wake() -> None:
    """Batch JSON commands stop if power=on wake fails."""
    client = SimpleNamespace(ip="192.168.1.50", is_on=False, connected=False, auth_failed=False)
    with (
        patch(
            "custom_components.vidaa.mqtt.commands.async_ensure_tv_on",
            AsyncMock(side_effect=RuntimeError("wake failed")),
        ),
        patch("custom_components.vidaa.mqtt.commands.async_execute_mqtt_command", AsyncMock()) as mock_exec,
    ):
        results = asyncio.run(
            async_execute_mqtt_json_commands(MagicMock(), None, client, '{"power": "on", "source": "HDMI1"}')
        )
    assert results == [("power", False, "wake failed")]
    mock_exec.assert_not_awaited()


def test_artwork_is_valid_image_response_rejects_3xx_and_actions_media() -> None:
    """_is_valid_image_response rejects 3xx; async_stop_dlna and async_request_app_icon publish valid JSON."""
    assert _is_valid_image_response(SimpleNamespace(status=200, headers={"Content-Type": "image/png"})) is True
    assert _is_valid_image_response(SimpleNamespace(status=302, headers={"Content-Type": "image/png"})) is False

    tracker = ArtworkReachabilityTracker(enabled=True)
    assert tracker.allow_artwork is True

    client = VidaaClient("192.168.1.50", mac="AA:BB:CC:DD:EE:FF")
    client.connected = True
    client.mqtt_client = MagicMock()
    client.async_publish = AsyncMock(return_value=True)  # type: ignore[method-assign]
    assert asyncio.run(async_stop_dlna(client)) is True
    assert asyncio.run(async_request_app_icon(client, 'bad"id')) is True
    sent_payload = client.async_publish.call_args_list[-1].args[1]
    assert json.loads(sent_payload) == {"appId": 'bad"id'}


def test_resolve_certificates_ignores_directories(tmp_path: Path) -> None:
    """resolve_certificates only matches regular files, not directories."""
    (tmp_path / "hisense.crt").mkdir()
    (tmp_path / "hisense.key").mkdir()
    cert, key = resolve_certificates("auto", search_dirs=[str(tmp_path)], config_dir=str(tmp_path))
    assert cert != str(tmp_path / "hisense.crt")
    assert key != str(tmp_path / "hisense.key")


def test_reauth_ssl_error_routes_to_upload() -> None:
    """Reauth flow routes ssl.SSLError during async_start_auth to async_step_upload."""
    from custom_components.vidaa.flow.reauth import ReauthFlowMixin

    class _DummyReauth(ReauthFlowMixin):
        def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
            self.hass = SimpleNamespace(loop=loop)
            self.ip_address, self.mac_address = "192.168.1.50", "aa:bb:cc:dd:ee:ff"
            self.auth_profile, self.use_ssl, self.brand = "modern", True, "his"
            self.certfile, self.keyfile, self.client = "/tmp/c.pem", "/tmp/k.pem", None
            self._reauth_entry = self._upload_error = None
            self.async_step_upload = AsyncMock(return_value={"type": "form", "step_id": "upload"})

        async def _async_disconnect_existing_client(self) -> None:
            return None

        async def _async_wake_tv_for_pairing(self) -> bool:
            return True

    async def _run() -> dict[str, Any]:
        flow = _DummyReauth(asyncio.get_running_loop())
        fake_client = SimpleNamespace(
            async_start_auth=AsyncMock(side_effect=ssl.SSLError("bad cert")),
            async_disconnect=AsyncMock(),
            brand="his",
        )
        with (
            patch("custom_components.vidaa.flow.reauth.VidaaClient", return_value=fake_client),
            patch("custom_components.vidaa.flow.reauth.async_get_clientsession", return_value=None),
        ):
            res: dict[str, Any] = await flow.async_step_reauth_confirm({})
        assert flow._upload_error == "invalid_ssl_cert" and flow.certfile is None
        return res

    assert asyncio.run(_run())["step_id"] == "upload"
