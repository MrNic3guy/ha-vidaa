"""Tests for VIDAA Smart TV number platform."""

import threading
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.const import (
    CONF_ENABLE_SOUND_CONTROLS,
    DOMAIN,
)
from custom_components.vidaa.number import (
    VidaaBassNumber,
    VidaaTrebleNumber,
    async_setup_entry as async_setup_number_entry,
)
from custom_components.vidaa.tv.settings import SettingMenuItem


@pytest.mark.anyio
async def test_sound_calibration_numbers(mock_client, mock_entry):
    """Test Sound calibration number slider entities (Bass, Treble)."""
    hass = MagicMock(spec=HomeAssistant)
    hass.loop_thread_id = threading.get_ident()
    hass.loop = MagicMock()
    hass.data = {}
    hass.states = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    bass = VidaaBassNumber(client=mock_client, entry=mock_entry)
    bass.hass = hass
    bass.entity_id = "number.bass"
    assert bass.unique_id == "test_entry_id_bass"
    assert bass.native_min_value == 0
    assert bass.native_max_value == 100
    await bass.async_set_native_value(60)
    mock_client.async_set_bass.assert_awaited_with(60)

    treble = VidaaTrebleNumber(client=mock_client, entry=mock_entry)
    treble.hass = hass
    treble.entity_id = "number.treble"
    assert treble.unique_id == "test_entry_id_treble"
    await treble.async_set_native_value(55)
    mock_client.async_set_treble.assert_awaited_with(55)


@pytest.mark.anyio
async def test_number_platform_lifecycle_and_pruning(mock_client, mock_entry, monkeypatch):
    """Test number platform creation, options gating, and retired picture entity pruning."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {DOMAIN: {mock_entry.entry_id: {"client": mock_client}}}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    mock_reg = MagicMock()
    mock_reg.async_get_entity_id.side_effect = lambda _dom, plat, uid: (
        f"number.{uid}" if plat == DOMAIN and uid.endswith("_backlight") else None
    )
    monkeypatch.setattr("homeassistant.helpers.entity_registry.async_get", lambda h: mock_reg)

    # 1. Default options: sound controls disabled, retired picture entities pruned
    mock_entry.options = {}
    default_number_entities = []
    await async_setup_number_entry(hass, mock_entry, lambda entities: default_number_entities.extend(entities))
    assert len(default_number_entities) == 0
    mock_reg.async_remove.assert_called_with("number.test_entry_id_backlight")

    # 2. Enabled options with probed sound menus
    mock_client.sound_settings = {
        2: SettingMenuItem(2, "Bass", 4),
        3: SettingMenuItem(3, "Treble", 2),
    }
    mock_entry.options = {CONF_ENABLE_SOUND_CONTROLS: True}
    number_entities = []
    await async_setup_number_entry(hass, mock_entry, lambda entities: number_entities.extend(entities))
    assert len(number_entities) == 2

    for num in number_entities:
        await num.async_added_to_hass()
        await num.async_will_remove_from_hass()


@pytest.mark.anyio
async def test_number_availability_and_callbacks(mock_client, mock_entry):
    """Test number availability during online/offline states and callback registration."""
    bass = VidaaBassNumber(mock_client, mock_entry)

    mock_client.connected = True
    assert bass.available is True

    mock_client.connected = False
    assert bass.available is False

    await bass.async_added_to_hass()
    mock_client.register_sound_callback.assert_called()
    mock_client.register_connected_callback.assert_called()
    mock_client.register_disconnected_callback.assert_called()


@pytest.mark.anyio
async def test_number_action_exceptions_and_no_optimistic_update(mock_client, mock_entry):
    """Verify number entities raise HomeAssistantError and do not desync state on failure."""
    hass = MagicMock(spec=HomeAssistant)
    hass.loop_thread_id = threading.get_ident()
    hass.loop = MagicMock()
    hass.data = {}
    hass.states = MagicMock()

    bass = VidaaBassNumber(client=mock_client, entry=mock_entry)
    bass.hass = hass
    bass.entity_id = "number.bass"
    mock_client.bass = None

    # 1. When disconnected, setting value raises not_connected without updating value
    mock_client.connected = False
    with pytest.raises(HomeAssistantError) as exc_info:
        await bass.async_set_native_value(30)
    assert exc_info.value.translation_key == "not_connected"
    assert bass.native_value == 50.0

    # 2. When connected but client publish returns False: raises error without updating cached state
    mock_client.connected = True
    mock_client.async_set_bass = AsyncMock(return_value=False)
    with pytest.raises(HomeAssistantError) as exc_info:
        await bass.async_set_native_value(30)
    assert exc_info.value.translation_key == "set_sound_setting_failed"
    assert bass.native_value == 50.0

    # 3. When auth_failed is True, setting value raises auth_required
    mock_client.auth_failed = True
    with pytest.raises(HomeAssistantError) as exc_info:
        await bass.async_set_native_value(30)
    assert exc_info.value.translation_key == "auth_required"

    # 4. When TV is off, setting value raises device_off
    mock_client.auth_failed = False
    mock_client.connected = True
    mock_client.is_on = False

    with pytest.raises(HomeAssistantError) as exc_info:
        await bass.async_set_native_value(30)
    assert exc_info.value.translation_key == "device_off"
