"""Tests for settings parser and probe module."""

from __future__ import annotations

from unittest.mock import MagicMock


def test_apply_sound_update_incremental_broadcast():
    """Verify apply_sound_update preserves menu metadata during incremental broadcast."""
    from custom_components.vidaa.tv.state import apply_sound_update

    mock_client = MagicMock()
    mock_client.sound_settings = {}
    mock_client.sound_mode = None
    mock_client.bass = None

    sound_initial = {
        "action": "get_menu_info",
        "menu_info": [
            {
                "menu_id": 1,
                "menu_name": "Sound Mode",
                "menu_value": "Standard",
                "menu_opts": ["Standard", "Theatre", "Music"],
            },
            {
                "menu_id": 2,
                "menu_name": "Bass",
                "menu_value": 4,
                "min_value": -10,
                "max_value": 10,
            },
        ],
    }
    apply_sound_update(mock_client, sound_initial)
    assert mock_client.sound_mode == "Standard"
    assert mock_client.bass == 4
    assert mock_client.sound_settings[1].name == "Sound Mode"
    assert mock_client.sound_settings[2].min_value == -10
    assert mock_client.sound_settings[2].max_value == 10

    sound_broadcast = {
        "action": "notify_value_changed",
        "menu_id": 1,
        "menu_value": "Theatre",
    }
    apply_sound_update(mock_client, sound_broadcast)
    assert mock_client.sound_mode == "Theatre"
    assert mock_client.sound_settings[1].value == "Theatre"
    assert mock_client.sound_settings[1].name == "Sound Mode"
    assert mock_client.sound_settings[1].options == ["Standard", "Theatre", "Music"]
