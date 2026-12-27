"""CLI main() dispatch and command coverage tests for scripts/test_client.py."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock


def test_cli_main_dispatch_commands(monkeypatch, tmp_path) -> None:
    """Exercise main() argument parsing and dispatch for core CLI subcommands."""
    scripts_dir = str(Path(__file__).resolve().parent.parent / "scripts")
    monkeypatch.syspath_prepend(scripts_dir)
    import test_client

    monkeypatch.setattr(
        test_client,
        "load_credentials_file",
        lambda *_a, **_kw: {"ip_address": "192.168.1.50", "mac_address": "aa:bb:cc:dd:ee:ff"},
    )

    called: list[str] = []
    monkeypatch.setattr(test_client, "do_ping", lambda *_a, **_kw: called.append("ping"))
    monkeypatch.setattr(test_client, "do_wake", lambda *_a, **_kw: called.append("wake"))
    monkeypatch.setattr(test_client, "do_upnp", lambda *_a, **_kw: called.append("upnp"))
    monkeypatch.setattr(test_client, "do_probe_udp", lambda *_a, **_kw: called.append("probe-udp"))
    monkeypatch.setattr(test_client, "do_send_key", lambda *_a, **_kw: called.append("send-key"))
    monkeypatch.setattr(test_client, "do_publish", AsyncMock(side_effect=lambda *_a, **_kw: called.append("publish")))
    monkeypatch.setattr(test_client, "do_state", lambda *_a, **_kw: called.append("state"))

    for argv in (
        ["test_client.py", "ping", "--ip", "192.168.1.50"],
        ["test_client.py", "wake", "--ip", "192.168.1.50", "--mac", "aa:bb:cc:dd:ee:ff"],
        ["test_client.py", "upnp", "--ip", "192.168.1.50"],
        ["test_client.py", "probe-udp", "--ip", "192.168.1.50"],
        ["test_client.py", "send-key", "--ip", "192.168.1.50", "KEY_HOME"],
        ["test_client.py", "publish", "--ip", "192.168.1.50", "--path", "actions/test", "--payload", "{}"],
        ["test_client.py", "state", "--ip", "192.168.1.50"],
    ):
        monkeypatch.setattr(sys, "argv", argv)
        test_client.main()

    assert called == ["ping", "wake", "upnp", "probe-udp", "send-key", "publish", "state"]


def test_cli_do_state_direct(monkeypatch) -> None:
    """Exercise do_state directly with a mocked async client."""
    scripts_dir = str(Path(__file__).resolve().parent.parent / "scripts")
    monkeypatch.syspath_prepend(scripts_dir)
    import test_client

    mock_client = MagicMock()
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.async_disconnect = AsyncMock()
    mock_client.async_query_initial_state = AsyncMock()
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.current_source = "HDMI 1"
    mock_client.current_app = None
    mock_client.sources = []
    mock_client.apps = []
    monkeypatch.setattr(test_client, "create_client_from_creds", lambda *_a, **_kw: mock_client)
    test_client.do_state({"ip_address": "192.168.1.50"}, None, None)
    mock_client.async_connect_and_run.assert_awaited_once()
    mock_client.async_disconnect.assert_awaited_once()
