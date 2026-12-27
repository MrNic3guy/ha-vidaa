"""Regression tests for Phase 3 protocol, flow, service, sensor, and MQTT polish fixes."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.mqtt.schema import validate_topic_prefix
from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message
from custom_components.vidaa.protocol.pairing_cascade import _is_auth_rejection_error


def test_vkbinvoke_json_false_positive_and_schema_dollar_prefix() -> None:
    """vkbinvoke JSON with vkbstatus=0 and digit '1' must be False; $ MQTT prefix rejected."""
    client = VidaaClient(ip="192.168.1.120", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    states: list[bool] = []
    client._dispatch_keyboard_update = states.append  # type: ignore[method-assign]

    topic = f"{client.topics.broadcast}ui_service/actions/vkbinvoke"
    dispatch_incoming_mqtt_message(client, topic=topic, payload=json.dumps({"vkbstatus": 0, "id": 10}))
    dispatch_incoming_mqtt_message(client, topic=topic, payload=json.dumps({"vkbstatus": 1, "id": 10}))
    dispatch_incoming_mqtt_message(client, topic=topic, payload="1")
    dispatch_incoming_mqtt_message(client, topic=topic, payload="100")
    assert states == [False, True, True, False]

    assert validate_topic_prefix("$SYS/tv") is None
    assert validate_topic_prefix("vidaa/bedroom") == "vidaa/bedroom"


def test_auth_rejection_error_does_not_match_code_404() -> None:
    """_is_auth_rejection_error matches exact MQTT rejection codes, not substrings like code 404."""
    assert _is_auth_rejection_error(Exception("MQTT connection rejected with code 5")) is True
    assert _is_auth_rejection_error(Exception("MQTT connection rejected with code 4")) is True
    assert _is_auth_rejection_error(Exception("HTTP code 404 not found")) is False


@pytest.mark.anyio
async def test_async_query_fails_fast_on_subscribe_failure() -> None:
    """async_query raises ConnectionError immediately when subscribe returns False."""
    client = VidaaClient(ip="192.168.1.121", mac="aa:bb:cc:dd:ee:ff", client_id="c1")
    client.mqtt_client = MagicMock(closed=False)
    client.async_subscribe = AsyncMock(return_value=False)  # type: ignore[method-assign]
    client.async_publish = AsyncMock(return_value=True)  # type: ignore[method-assign]

    with pytest.raises(ConnectionError, match="Failed to subscribe"):
        await client.async_query("pub/topic", "sub/topic", timeout=5.0)
    client.async_publish.assert_not_awaited()
