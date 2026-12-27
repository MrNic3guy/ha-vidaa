"""TV volume actions for VIDAA Smart TV."""

from __future__ import annotations

import json
import logging

from ..protocol._types import _ClientAttrBase

_LOGGER = logging.getLogger(__name__)


async def async_set_volume(client: _ClientAttrBase, volume: int) -> bool:
    """Sets the absolute volume on the TV (0–100) asynchronously."""
    if client.connected and client.mqtt_client:
        return await client.async_publish(f"{client.topics.platform}actions/changevolume", str(volume))
    return False


async def async_stop_dlna(client: _ClientAttrBase) -> bool:
    """Stops active DLNA/UPnP cast playback via ``actions/dlnastop`` asynchronously."""
    if client.connected and client.mqtt_client:
        return await client.async_publish(f"{client.topics.ui}actions/dlnastop", "")
    return False


async def async_request_app_icon(client: _ClientAttrBase, app_id: str) -> bool:
    """Requests an app icon via ``actions/applisticon`` over local MQTT."""
    if client.connected and client.mqtt_client and app_id:
        return await client.async_publish(f"{client.topics.ui}actions/applisticon", json.dumps({"appId": app_id}))
    return False


class TvMediaActionsMixin(_ClientAttrBase):
    """Mixin providing volume and DLNA/app-icon media actions."""

    async def async_set_volume(self, volume: int) -> bool:
        """Sets the absolute volume on the TV (0–100) asynchronously."""
        return await async_set_volume(self, volume=volume)

    async def async_stop_dlna(self) -> bool:
        """Stops active DLNA/UPnP cast playback via ``actions/dlnastop`` asynchronously."""
        return await async_stop_dlna(self)

    async def async_request_app_icon(self, app_id: str) -> bool:
        """Requests an app icon via ``actions/applisticon`` over local MQTT."""
        return await async_request_app_icon(self, app_id=app_id)
