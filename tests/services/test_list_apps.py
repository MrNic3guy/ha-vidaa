"""Tests for list_apps registration and target resolution."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError

from custom_components.vidaa.const import DOMAIN, LEGACY_DOMAIN, SERVICE_LIST_APPS
from custom_components.vidaa.services import async_setup_services
from custom_components.vidaa.services.handlers import handle_list_apps


@pytest.fixture
def tvs():
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()
    hass.services = MagicMock()
    living = SimpleNamespace(
        ip="192.0.2.1", connected=False, apps=[{"name": "Prime Video", "urlType": 0}],
        async_turn_on=AsyncMock(), async_launch_app=AsyncMock(), async_query_initial_state=AsyncMock(),
    )
    kitchen = SimpleNamespace(ip="192.0.2.2", connected=True, apps=[{"name": "ZDF"}])
    hass.config_entries.async_loaded_entries.return_value = [
        SimpleNamespace(entry_id="living", runtime_data=SimpleNamespace(client=living)),
        SimpleNamespace(entry_id="kitchen", runtime_data=SimpleNamespace(client=kitchen)),
    ]
    return hass, living, kitchen


@pytest.mark.anyio
async def test_list_apps_registers_response_only(tvs):
    hass, _, _ = tvs
    hass.services.has_service.return_value = False
    await async_setup_services(hass)
    calls = hass.services.async_register.call_args_list
    matches = [call for call in calls if call.args[:2] == (DOMAIN, SERVICE_LIST_APPS)]
    assert len(matches) == 1
    assert matches[0].kwargs["supports_response"] == SupportsResponse.ONLY
    assert not any(call.args[:2] == (LEGACY_DOMAIN, SERVICE_LIST_APPS) for call in calls)


@pytest.mark.anyio
async def test_explicit_entity_target_is_read_only_even_when_offline(tvs, monkeypatch):
    hass, living, _ = tvs
    registry = MagicMock()
    registry.async_get.return_value = SimpleNamespace(config_entry_id="living")
    monkeypatch.setattr("homeassistant.helpers.entity_registry.async_get", lambda _hass: registry)
    call = ServiceCall(domain=DOMAIN, service=SERVICE_LIST_APPS, data={"entity_id": "media_player.living"})
    result = await handle_list_apps(hass, call)
    assert result["count"] == 1
    assert result["targets"][0]["apps"] == [{"name": "Prime Video", "urlType": 0}]
    assert not result["targets"][0]["connected"]
    living.async_turn_on.assert_not_awaited()
    living.async_launch_app.assert_not_awaited()
    living.async_query_initial_state.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("data", [{}, {"entity_id": []}, {"entity_id": "all"}, {"entity_id": ["all"]}])
async def test_list_apps_rejects_missing_or_broadcast_target(tvs, data):
    hass, _, _ = tvs
    call = ServiceCall(domain=DOMAIN, service=SERVICE_LIST_APPS, data=data)
    with pytest.raises(ServiceValidationError) as err:
        await handle_list_apps(hass, call)
    assert err.value.translation_key == "list_apps_target_required"


@pytest.mark.anyio
async def test_list_apps_unmatched_target(tvs):
    hass, _, _ = tvs
    call = ServiceCall(domain=DOMAIN, service=SERVICE_LIST_APPS, data={"entry_id": "unknown"})
    with pytest.raises(ServiceValidationError) as err:
        await handle_list_apps(hass, call)
    assert err.value.translation_key == "no_target_device"


@pytest.mark.anyio
async def test_list_apps_multiple_explicit_entities(tvs, monkeypatch):
    hass, _, _ = tvs
    entries = {
        "media_player.living": SimpleNamespace(config_entry_id="living"),
        "media_player.kitchen": SimpleNamespace(config_entry_id="kitchen"),
    }
    registry = SimpleNamespace(async_get=entries.get)
    monkeypatch.setattr("homeassistant.helpers.entity_registry.async_get", lambda _hass: registry)
    call = ServiceCall(domain=DOMAIN, service=SERVICE_LIST_APPS, data={"entity_id": list(entries)})
    result = await handle_list_apps(hass, call)
    assert result["count"] == 2
    assert [target["apps"][0]["name"] for target in result["targets"]] == ["Prime Video", "ZDF"]
