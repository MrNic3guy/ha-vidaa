"""Unit tests for extra probed sound calibration number sliders."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.const import CONF_ENABLE_SOUND_CONTROLS
from custom_components.vidaa.number import (
    VidaaBassNumber,
    VidaaTrebleNumber,
    async_setup_entry,
)
from custom_components.vidaa.tv.settings import SettingMenuItem, async_set_bass
from custom_components.vidaa.tv.state_updates import apply_sound_update


def test_apply_sound_updates_for_extra_sliders(mock_client) -> None:
    """Sound menu updates populate bass and treble."""
    mock_client.sound_settings = {}

    apply_sound_update(
        mock_client,
        {
            "menu_info": [
                {"menu_id": 2, "menu_name": "Bass", "menu_value": 4, "min_value": -10, "max_value": 10},
                {"menu_id": 3, "menu_name": "Treble", "menu_value": -2, "min_value": -10, "max_value": 10},
            ]
        },
    )
    assert mock_client.bass == 4
    assert mock_client.treble == -2


@pytest.mark.anyio
async def test_settings_clamp_to_probed_bounds(mock_client) -> None:
    """async_set_bass clamps to probed min/max range."""
    mock_client.sound_settings = {2: SettingMenuItem(2, "Bass", 0, min_value=-10, max_value=10)}
    mock_client.async_set_sound_setting = AsyncMock(return_value=True)

    await async_set_bass(mock_client, -25)
    mock_client.async_set_sound_setting.assert_awaited_with(2, -10)


@pytest.mark.anyio
async def test_probed_number_entities_disabled_by_default_and_dynamic(mock_client, mock_entry, monkeypatch) -> None:
    """Probed Bass/Treble sliders are disabled by default and added dynamically."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    mock_reg = MagicMock()
    mock_reg.async_get_entity_id.return_value = None
    monkeypatch.setattr("homeassistant.helpers.entity_registry.async_get", lambda _h: mock_reg)

    callbacks: dict[str, list] = {}
    mock_client.register_sound_callback = lambda cb: callbacks.setdefault("snd", []).append(cb)
    mock_client.unregister_sound_callback = lambda cb: callbacks.get("snd", []).remove(cb)

    mock_client.sound_settings = {}
    mock_entry.options = {CONF_ENABLE_SOUND_CONTROLS: True}

    added: list = []
    await async_setup_entry(hass, mock_entry, added.extend)
    assert added == []

    # Simulate later probe discovering Bass and Treble
    mock_client.sound_settings[2] = SettingMenuItem(2, "Bass", 3, min_value=-10, max_value=10, step=2)
    mock_client.sound_settings[3] = SettingMenuItem(3, "Treble", 1, min_value=-10, max_value=10)
    callbacks["snd"][0]({})

    added_types = [type(e) for e in added]
    assert VidaaBassNumber in added_types
    assert VidaaTrebleNumber in added_types

    bass = next(e for e in added if isinstance(e, VidaaBassNumber))
    assert bass.entity_registry_enabled_default is False
    assert bass.native_min_value == -10.0
    assert bass.native_max_value == 10.0
    assert bass.native_step == 2.0
