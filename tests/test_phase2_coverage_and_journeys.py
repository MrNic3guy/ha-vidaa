"""Additional Phase 2 branch coverage, UPnP/WoL, malformed payloads, and lifecycle journey tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa import async_remove_entry, async_setup_entry, async_unload_entry
from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import CONF_AUTH_PROFILE, CONF_BRAND, CONF_IP_ADDRESS, CONF_MAC_ADDRESS
from custom_components.vidaa.helpers import async_get_device_entry_by_device_id, resolve_wol_mac_targets
from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message
from custom_components.vidaa.protocol.upnp import VidaaUpnpClient
from custom_components.vidaa.protocol.wol import send_wake_on_lan
from custom_components.vidaa.tv.media_broadcast import parse_media_state_broadcast
from custom_components.vidaa.tv.settings_parse import parse_settings_payload


@pytest.mark.anyio
async def test_upnp_custom_port_non_2xx_and_oversize_xml() -> None:
    """Cover custom UPnP port, non-2xx SOAP status not caching _active_port, and >1MiB XML rejection."""
    client = VidaaUpnpClient("192.168.1.95", port=49152)
    assert client._candidate_ports()[0] == 49152

    class _RespCtx:
        def __init__(self, status: int, body: bytes):
            self.status = status
            self._body = body
            self.content = None

        async def read(self) -> bytes:
            return self._body

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

    session = MagicMock()
    session.closed = False
    session.post = MagicMock(return_value=_RespCtx(500, b"<err/>"))
    client._session = session

    status, text = await client.async_send_soap("/ctrl", "urn:svc", "Act")
    assert status == 500 and text == "<err/>"
    assert client._active_port is None

    oversize = _RespCtx(200, b"x" * (1024 * 1024 + 10))
    assert await client._read_bounded_xml(oversize) is None


def test_wol_invalid_ipv6_and_oserror_resilience() -> None:
    """Cover invalid MACs, IPv6 address skip, and socket OSError handling in send_wake_on_lan."""
    assert send_wake_on_lan("") is False
    assert send_wake_on_lan(["bad", "1234"]) is False
    with patch("custom_components.vidaa.protocol.wol.socket.socket") as mock_sock:
        mock_sock.return_value.__enter__.return_value.sendto.side_effect = OSError("net down")
        assert send_wake_on_lan("aa:bb:cc:dd:ee:ff", ip="fe80::1") is False


def test_malformed_wire_payloads_resilience() -> None:
    """Dispatcher, media_broadcast, and settings_parse tolerate malformed/non-dict payloads."""
    client = VidaaClient(ip="192.168.1.96", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    for bad in ("{not_json", "123", "null", "[]", "\x00\xff"):
        dispatch_incoming_mqtt_message(client, topic=f"{client.topics.broadcast}ui_service/state", payload=bad)
        dispatch_incoming_mqtt_message(client, topic=f"{client.topics.mobile}ui_service/data/sourcelist", payload=bad)
        dispatch_incoming_mqtt_message(
            client, topic=f"{client.topics.mobile}platform_service/data/picturesetting", payload=bad
        )

    parsed_state = parse_media_state_broadcast({"statetype": None, "name": 123, "volume_value": "bad"})
    assert isinstance(parsed_state, dict)
    assert parse_settings_payload(["not_a_dict", {"menu_id": None}]) == []


def test_helpers_domain_check_and_wol_mac_dedup() -> None:
    """async_get_device_entry_by_device_id rejects foreign devices; resolve_wol_mac_targets deduplicates."""
    hass = MagicMock()
    foreign = SimpleNamespace(id="dev_foreign", identifiers={("other_domain", "1")})
    with patch("custom_components.vidaa.helpers.dr.async_get") as mock_dr:
        mock_dr.return_value.async_get.return_value = foreign
        with pytest.raises(ValueError, match="not a valid vidaa device"):
            async_get_device_entry_by_device_id(hass, "dev_foreign")

    entry = SimpleNamespace(
        data={CONF_MAC_ADDRESS: "AA:BB:CC:DD:EE:FF", "secondary_mac_address": "aa-bb-cc-dd-ee-ff"},
        options={"enable_wol": True},
    )
    assert resolve_wol_mac_targets(entry) == ["AA:BB:CC:DD:EE:FF"]

    cleared_entry = SimpleNamespace(
        data={CONF_MAC_ADDRESS: "AA:BB:CC:DD:EE:FF", "secondary_mac_address": "11:22:33:44:55:66"},
        options={"enable_wol": True, "secondary_mac_address": ""},
    )
    assert resolve_wol_mac_targets(cleared_entry) == ["AA:BB:CC:DD:EE:FF"]


@pytest.mark.anyio
async def test_full_entry_setup_unload_remove_lifecycle() -> None:
    """Exercise async_setup_entry -> async_unload_entry -> async_remove_entry end-to-end."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    hass.config_entries.async_update_entry = MagicMock()
    hass.bus.async_listen_once = MagicMock(return_value=lambda: None)
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, _n: coro.close())

    entry = MagicMock()
    entry.entry_id = "e_full"
    entry.title = "Full Lifecycle TV"
    entry.version = 2
    entry.minor_version = 3
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.99",
        CONF_MAC_ADDRESS: "aa:bb:cc:dd:ee:99",
        CONF_BRAND: "his",
        CONF_AUTH_PROFILE: "modern",
        "access_token": "tok",
        "client_id": "cid",
        "username": "u",
    }
    entry.options = {}
    entry.runtime_data = None
    entry.async_on_unload = MagicMock()
    entry.add_update_listener = MagicMock(return_value=lambda: None)

    fake_client = MagicMock()
    fake_client.ip = "192.168.1.99"
    fake_client.access_token = "tok"
    fake_client.client_id = "cid"
    fake_client.username = "u"
    fake_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    fake_client.async_connect_and_run = AsyncMock()
    fake_client.async_disconnect = AsyncMock()

    with (
        patch("custom_components.vidaa._async_check_and_manage_legacy_repair", new_callable=AsyncMock),
        patch(
            "custom_components.vidaa.async_build_entry_client",
            AsyncMock(return_value=(fake_client, True, "modern")),
        ),
        patch("custom_components.vidaa.async_get_clientsession", return_value=MagicMock()),
        patch("custom_components.vidaa.async_sync_certificate_repair_issue"),
        patch("custom_components.vidaa.sync_hostname_repair_issue"),
        patch("custom_components.vidaa.register_clock_sync_hooks"),
        patch("custom_components.vidaa.register_device_info_enrichment"),
        patch("custom_components.vidaa.register_device_trigger_hooks"),
        patch("custom_components.vidaa.register_artwork_reachability_probe"),
        patch("custom_components.vidaa.prune_retired_entities"),
        patch("custom_components.vidaa.ir.async_delete_issue"),
        patch("custom_components.vidaa.persistent_notification.async_dismiss"),
    ):
        assert await async_setup_entry(hass, entry) is True
        assert entry.runtime_data is not None
        assert await async_unload_entry(hass, entry) is True
        entry.runtime_data = None
        await async_remove_entry(hass, entry)
        fake_client.async_disconnect.assert_awaited_once()
