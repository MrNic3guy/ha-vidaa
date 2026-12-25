"""Diagnostic sensor entities for VIDAA Smart TV."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import EntityCategory

from ..const import (
    AUTH_PROFILES,
    BRAND_MAP,
    BRAND_PROFILES,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    DEFAULT_AUTH_PROFILE,
    DEFAULT_BRAND,
    DEFAULT_BRAND_OPTION,
)
from .clock_drift import (
    HisenseVidaaBaseSensor,
    HisenseVidaaClockDriftSensor,
    VidaaBaseSensor,
    VidaaClockDriftSensor,
)

if TYPE_CHECKING:
    from .. import VidaaConfigEntry
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


def _format_utc_iso(ts: float) -> str | None:
    """Safely format a UNIX timestamp as UTC ISO-8601, returning None if out of range."""
    try:
        return datetime.fromtimestamp(ts, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


class VidaaSessionStatusSensor(VidaaBaseSensor):
    """Sensor displaying current authentication and session status."""

    _attr_translation_key = "session_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_options = ["active", "standby", "reauth_required"]
        self._attr_unique_id = f"{self._entry_id}_session_status"
        self._reauth_required = getattr(client, "auth_failed", False) is True
        self._update_state()

    async def async_added_to_hass(self) -> None:
        self._client.register_connected_callback(self._handle_connected)
        self._client.register_disconnected_callback(self._handle_disconnected)
        self._client.register_token_refreshed_callback(self._handle_state_change)
        self._client.register_auth_failed_callback(self._handle_auth_failed)
        self._client.register_device_info_callback(self._handle_state_change)
        if getattr(self._client, "auth_failed", False) is True:
            self._reauth_required = True
        self._update_state()

    async def async_will_remove_from_hass(self) -> None:
        self._client.unregister_connected_callback(self._handle_connected)
        self._client.unregister_disconnected_callback(self._handle_disconnected)
        self._client.unregister_token_refreshed_callback(self._handle_state_change)
        self._client.unregister_auth_failed_callback(self._handle_auth_failed)
        self._client.unregister_device_info_callback(self._handle_state_change)

    def _handle_state_change(self, *args: Any) -> None:
        self._update_state()
        self._schedule_state_update()

    def _handle_connected(self, *args: Any) -> None:
        # A successful (re)connect clears the reauth latch.
        self._reauth_required = False
        self._update_state()
        self._schedule_state_update()

    def _handle_disconnected(self, *args: Any) -> None:
        # Must NOT overwrite a pending "Reauth Required" state.
        self._update_state()
        self._schedule_state_update()

    def _handle_auth_failed(self, client: VidaaClient) -> None:
        self._reauth_required = True
        self._attr_native_value = "reauth_required"
        self._schedule_state_update()

    def _update_state(self) -> None:
        if self._reauth_required:
            self._attr_native_value = "reauth_required"
        elif self._client.connected:
            self._attr_native_value = "active"
        else:
            self._attr_native_value = "standby"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return diagnostic session and profile details."""
        raw_cid = self._client.client_id or ""
        masked_cid = f"{raw_cid[:8]}...{raw_cid[-4:]}" if len(raw_cid) > 12 else raw_cid
        entry_data = getattr(self._entry, "data", None)
        data_dict: Mapping[str, Any] = entry_data if isinstance(entry_data, Mapping) else {}
        opts_dict: Mapping[str, Any] = self._options if isinstance(self._options, Mapping) else {}

        auth_key = opts_dict.get(
            CONF_AUTH_PROFILE,
            data_dict.get(CONF_AUTH_PROFILE, getattr(self._client, "auth_profile", DEFAULT_AUTH_PROFILE)),
        )
        brand_key = opts_dict.get(
            CONF_BRAND,
            data_dict.get("brand_profile", data_dict.get(CONF_BRAND, DEFAULT_BRAND_OPTION)),
        )
        active_code = getattr(self._client, "brand", None)
        if not isinstance(active_code, str) or not active_code:
            active_code = data_dict.get(CONF_BRAND, DEFAULT_BRAND)
        if active_code == "auto":
            active_code = data_dict.get("resolved_brand", DEFAULT_BRAND)

        raw_port = getattr(self._client, "port", None)
        port = raw_port if isinstance(raw_port, int) and not isinstance(raw_port, bool) else 36669
        attrs: dict[str, Any] = {
            "client_id": masked_cid,
            "auth_profile": self._client.auth_profile,
            "configured_auth_profile": AUTH_PROFILES.get(str(auth_key), str(auth_key).title() if auth_key else "Auto"),
            "brand_profile": BRAND_PROFILES.get(str(brand_key), str(brand_key).title() if brand_key else "Auto"),
            "active_brand": BRAND_MAP.get(str(active_code), str(active_code).upper() if active_code else "Hisense"),
            "encryption": f"TLSv1.2 (Port {port})" if self._client.use_ssl else f"Unencrypted (Port {port})",
            "local_only": True,
        }
        offset = getattr(self._client, "clock_offset", 0) or 0
        if self._client.access_token_time:
            if paired_iso := _format_utc_iso(self._client.access_token_time - offset):
                attrs["paired_at"] = paired_iso
            if self._client.access_token_duration:
                exp = (self._client.access_token_time + (self._client.access_token_duration * 86400)) - offset
                if exp_iso := _format_utc_iso(exp):
                    attrs["access_token_expires_at"] = exp_iso
        if self._client.refresh_token_time and self._client.refresh_token_duration:
            exp = (self._client.refresh_token_time + (self._client.refresh_token_duration * 86400)) - offset
            if exp_iso := _format_utc_iso(exp):
                attrs["refresh_token_expires_at"] = exp_iso
        return attrs


class VidaaReportedNameSensor(VidaaBaseSensor):
    """Sensor displaying live reported friendly TV name and system hardware details."""

    _attr_translation_key = "reported_name"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_reported_name"
        self._update_value()

    @property
    def available(self) -> bool:
        """Return True if the TV entity is available."""
        return super().available and getattr(self._client, "auth_failed", False) is not True

    async def async_added_to_hass(self) -> None:
        self._client.register_connected_callback(self._handle_update)
        self._client.register_state_callback(self._handle_state_or_info)
        self._client.register_device_info_callback(self._handle_update)
        self._client.register_disconnected_callback(self._handle_update)
        self._client.register_auth_failed_callback(self._handle_update)
        self._update_value()

    async def async_will_remove_from_hass(self) -> None:
        self._client.unregister_connected_callback(self._handle_update)
        self._client.unregister_state_callback(self._handle_state_or_info)
        self._client.unregister_device_info_callback(self._handle_update)
        self._client.unregister_disconnected_callback(self._handle_update)
        self._client.unregister_auth_failed_callback(self._handle_update)

    def _handle_state_or_info(self, data: dict[str, Any]) -> None:
        if isinstance(data, dict) and any(
            k in data for k in ("devicename", "device_name", "friendly_name", "tv_name", "name")
        ):
            self._update_value()
            self._schedule_state_update()

    def _handle_update(self, *args: Any) -> None:
        self._update_value()
        self._schedule_state_update()

    def _handle_device_info(self, *args: Any) -> None:
        self._handle_update(*args)

    def _update_value(self) -> None:
        brand_code = getattr(self._client, "brand", DEFAULT_BRAND) or DEFAULT_BRAND
        brand_name = BRAND_MAP.get(brand_code, "VIDAA")
        self._attr_native_value = (
            getattr(self._client, "device_name", None)
            or (self._entry.title if self._entry else None)
            or getattr(self._client, "name", None)
            or f"{brand_name} TV ({self._client.ip})"
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return diagnostic device details."""
        attrs: dict[str, Any] = {"ip_address": self._client.ip}
        if self._mac:
            attrs["mac_address"] = self._mac
        if self._client.model_name or self._model:
            attrs["model_name"] = self._client.model_name or self._model
        if self._client.manufacturer or self._manufacturer:
            attrs["manufacturer"] = self._client.manufacturer or self._manufacturer
        if self._client.firmware_version or self._sw_version:
            attrs["firmware_version"] = self._client.firmware_version or self._sw_version
        return attrs


# Backwards-compatible aliases during migration
HisenseVidaaSessionStatusSensor = VidaaSessionStatusSensor
HisenseVidaaReportedNameSensor = VidaaReportedNameSensor

__all__ = [
    "HisenseVidaaBaseSensor",
    "HisenseVidaaClockDriftSensor",
    "HisenseVidaaReportedNameSensor",
    "HisenseVidaaSessionStatusSensor",
    "VidaaBaseSensor",
    "VidaaClockDriftSensor",
    "VidaaReportedNameSensor",
    "VidaaSessionStatusSensor",
]
