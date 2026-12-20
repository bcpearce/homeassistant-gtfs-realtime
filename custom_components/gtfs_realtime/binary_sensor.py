"""Platform for binary sensor integration."""

from __future__ import annotations

import typing
from collections.abc import Mapping
from typing import Any

import homeassistant.helpers.config_validation as cv
import probatio as vol
from gtfs_station_stop.route_status import RouteStatus
from gtfs_station_stop.station_stop import StationStop
from homeassistant.components.binary_sensor import (
    PLATFORM_SCHEMA as BINARY_SENSOR_PLATFORM_SCHEMA,
)
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from custom_components.gtfs_realtime import GtfsRealtimeConfigEntry

from .const import CONF_ROUTE_IDS, DOMAIN, ROUTE_ID, STOP_ID
from .coordinator import GtfsRealtimeCoordinator

PLATFORM_SCHEMA = BINARY_SENSOR_PLATFORM_SCHEMA.extend(
    {
        vol.Required(
            vol.Any(ROUTE_ID, STOP_ID),
            msg=f"Must specify at least one of ['{ROUTE_ID}', 'f{STOP_ID}']",
        ): cv.string
    }
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GtfsRealtimeConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensor platform."""
    coordinator: GtfsRealtimeCoordinator = entry.runtime_data
    if CONF_ROUTE_IDS in entry.data:
        add_entities(
            [
                AlertSensor(
                    coordinator,
                    RouteStatus(route_id, coordinator.hub),
                    hass.config.language,
                )
                for route_id in entry.data[CONF_ROUTE_IDS]
            ]
        )


class AlertSensor(BinarySensorEntity, CoordinatorEntity):
    """Representation of a Station GTFS Realtime Alert Sensor."""

    CLEAN_ALERT_DATA: typing.ClassVar = {"header_0": "", "description_0": ""}

    _attr_translation_key = "alert_descriptions"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self,
        coordinator: GtfsRealtimeCoordinator,
        informed_entity: StationStop | RouteStatus,
        language: str = "",
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator=coordinator)  # ty:ignore[invalid-argument-type]
        self.informed_entity = informed_entity
        self.language = language
        self._attr_name: str | None = f"{informed_entity.id} Service Alerts"
        self._attr_is_on = False
        self._alert_detail: dict[str, str] = AlertSensor.CLEAN_ALERT_DATA
        self._attr_unique_id = f"alert_{informed_entity.id}"
        self._attr_device_info = DeviceInfo(
            identifiers={
                (DOMAIN, ",".join(str(z) for z in coordinator.gtfs_static_zip))
            },
            translation_key="gtfs_schedule",
            manufacturer=coordinator.gtfs_provider,
        )

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Return descriptions of active alerts."""
        return self._alert_detail

    @extra_state_attributes.setter
    def extra_state_attributes(self, value: Mapping[str, Any] | None) -> None:
        self._alert_detail = dict(value or {})

    def _get_text(self, translation: dict[str, str]) -> str:
        """Extract text from translation dict using configured language."""
        return translation.get(
            self.language,
            translation.get(
                self.language.upper(),
                next(iter(translation.values()), ""),
            ),
        )

    def update(self) -> None:
        """Update state from coordinator data."""
        alerts = self.informed_entity.alerts
        self._alert_detail = {}
        if len(alerts) == 0:
            self._attr_is_on = False
            return

        self._attr_is_on = True

        # Using dict instead of set preserves order.
        unique_alerts = dict.fromkeys(
            (self._get_text(a.header_text), self._get_text(a.description_text))
            for a in alerts
        ).keys()

        for i, (header, description) in enumerate(unique_alerts):
            self._alert_detail[f"header_{i + 1}"] = header
            self._alert_detail[f"description_{i + 1}"] = description

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle coordinator update callback."""
        self.update()
        super()._handle_coordinator_update()
