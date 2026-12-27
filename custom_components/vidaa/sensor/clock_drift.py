"""Base sensor and clock drift diagnostic sensor for VIDAA Smart TV."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfTime

from ..entity import VidaaEntity
from ..protocol.network_utils import format_drift_human

if TYPE_CHECKING:
    from .. import VidaaConfigEntry
    from ..client import VidaaClient


class VidaaBaseSensor(VidaaEntity, SensorEntity):
    """Base class for VIDAA sensors with safe state scheduling."""

    def _schedule_state_update(self) -> None:
        """Safely schedule state update if entity is added to hass."""
        self._schedule_ha_update()


class VidaaClockDriftSensor(VidaaBaseSensor):
    """Sensor displaying TV internal clock drift relative to host time."""

    _attr_translation_key = "clock_drift"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_entity_registry_enabled_default = False

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry)
        self._attr_unique_id = f"{self._entry_id}_clock_drift"
        self._update_state()

    @property
    def available(self) -> bool:
        """Return True if the TV entity is available."""
        return super().available and getattr(self._client, "auth_failed", False) is not True

    async def async_added_to_hass(self) -> None:
        self._client.register_connected_callback(self._handle_update)
        self._client.register_clock_drift_callback(self._handle_update)
        self._client.register_disconnected_callback(self._handle_update)
        self._client.register_auth_failed_callback(self._handle_update)
        self._update_state()

    async def async_will_remove_from_hass(self) -> None:
        self._client.unregister_connected_callback(self._handle_update)
        self._client.unregister_clock_drift_callback(self._handle_update)
        self._client.unregister_disconnected_callback(self._handle_update)
        self._client.unregister_auth_failed_callback(self._handle_update)

    def _handle_update(self, *args: Any) -> None:
        self._update_state()
        self._schedule_state_update()

    def _update_state(self) -> None:
        offset = getattr(self._client, "clock_offset", 0)
        if offset is None:
            self._attr_native_value = None
            self._attr_icon = "mdi:clock-outline"
            return
        self._attr_native_value = offset
        if abs(offset) < 60:
            self._attr_icon = "mdi:clock-check-outline"
        else:
            self._attr_icon = "mdi:clock-alert-outline"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return diagnostic clock details."""
        offset = getattr(self._client, "clock_offset", 0)
        if offset is None:
            return {
                "drift_seconds": None,
                "synchronized": False,
                "drift_human": "Unknown",
                "host_time": datetime.now(UTC).isoformat(),
            }
        now_ts = int(datetime.now(UTC).timestamp())
        tv_ts = getattr(self._client, "tv_timestamp", None)
        if tv_ts is None and offset != 0:
            tv_ts = now_ts + offset

        attrs: dict[str, Any] = {
            "drift_seconds": offset,
            "synchronized": abs(offset) < 60,
            "drift_human": format_drift_human(offset),
        }

        def _safe_utc_iso(ts: float) -> str | None:
            try:
                return datetime.fromtimestamp(ts, tz=UTC).isoformat()
            except (OverflowError, OSError, ValueError):
                return None

        if tv_ts and (tv_iso := _safe_utc_iso(tv_ts)):
            attrs["tv_time"] = tv_iso
        attrs["host_time"] = datetime.now(UTC).isoformat()

        last_sync = getattr(self._client, "last_clock_sync", 0.0)
        if last_sync and (sync_iso := _safe_utc_iso(last_sync)):
            attrs["last_synced"] = sync_iso

        return attrs


HisenseVidaaBaseSensor = VidaaBaseSensor
HisenseVidaaClockDriftSensor = VidaaClockDriftSensor
