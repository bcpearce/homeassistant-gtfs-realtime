"""The GTFS Realtime integration."""

# GTFS Station Stop Feed Subject serves as the data hub for the integration

import logging
from datetime import timedelta
from typing import Any

from gtfs_station_stop.feed_subject import FeedSubject
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.json import JsonObjectType, JsonValueType

from .const import (
    CONF_AUTH_HEADER,
    CONF_GTFS_PROVIDER,
    CONF_GTFS_STATIC_DATA,
    CONF_MAX_SCHEDULED_TRIPS,
    CONF_ROUTE_ICONS,
    CONF_STATIC_SOURCES_UPDATE_FREQUENCY,
    CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT,
    CONF_STOP_IDS,
    CONF_URL_ENDPOINTS,
    DOMAIN,
)
from .coordinator import GtfsRealtimeCoordinator
from .helpers import header_dict_from_header_str

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
]

type GtfsRealtimeConfigEntry = ConfigEntry[GtfsRealtimeCoordinator]

_LOGGER = logging.getLogger(__name__)


def create_gtfs_update_hub(
    hass: HomeAssistant, config: dict[str, Any]
) -> GtfsRealtimeCoordinator:
    """Create the Update Coordinator."""
    headers = header_dict_from_header_str(config.get(CONF_AUTH_HEADER))
    hub = FeedSubject(
        config[CONF_URL_ENDPOINTS],
        headers=headers,
    )
    route_icons: str | None = config.get(CONF_ROUTE_ICONS)  # optional
    gtfs_provider: str | None = config.get(CONF_GTFS_PROVIDER)

    static_timedelta = {
        uri: timedelta(**timedelta_dict)
        for uri, timedelta_dict in config[CONF_STATIC_SOURCES_UPDATE_FREQUENCY].items()
    }
    max_scheduled_arrivals = config.get(CONF_MAX_SCHEDULED_TRIPS, 0)
    if isinstance(max_scheduled_arrivals, float):
        if not max_scheduled_arrivals.is_integer():
            raise ValueError("Maximum Scheduled Trips must be a whole number")
        max_scheduled_arrivals = int(max_scheduled_arrivals)
    # if the value is 0, it is likely user input errors due to a bug in config flow UI, so coerce it to the default
    for value in static_timedelta.values():
        if value == timedelta(seconds=0):
            value = timedelta(hours=CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT)
    # There is a bug in the integer version of this passed to the hub which shares the budget
    # across all stops. To get around this, convert the number to the Mapping version.
    if max_scheduled_arrivals > 0:
        max_scheduled_arrivals = {
            stop_id: max_scheduled_arrivals for stop_id in config.get(CONF_STOP_IDS, [])
        }
    return GtfsRealtimeCoordinator(
        hass,
        hub,
        config[CONF_GTFS_STATIC_DATA],
        static_timedelta=static_timedelta,
        route_icons=route_icons,
        gtfs_provider=gtfs_provider,
        max_scheduled_arrivals=max_scheduled_arrivals,
        headers=headers,
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: GtfsRealtimeConfigEntry
) -> bool:
    """Set up GTFS Realtime Feed Subject for use by all sensors."""
    coordinator: GtfsRealtimeCoordinator = create_gtfs_update_hub(
        hass, dict(entry.data)
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload GTFS config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(
    hass: HomeAssistant, entry: GtfsRealtimeConfigEntry
) -> bool:
    """Migrate old entry."""
    _LOGGER.debug(
        "Migrating configuration from version %s.%s",
        entry.version,
        entry.minor_version,
    )
    if entry.version > 1:
        return False
    if entry.version == 1:
        new_data = {**entry.data}
        new_data[CONF_STATIC_SOURCES_UPDATE_FREQUENCY] = {}
        for uri in new_data[CONF_GTFS_STATIC_DATA]:
            _LOGGER.debug(
                "Static data source %s set to update on interval of %s",
                uri,
                timedelta(seconds=CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT),
            )
            new_data[CONF_STATIC_SOURCES_UPDATE_FREQUENCY][uri] = {
                "hours": CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT
            }
        hass.config_entries.async_update_entry(
            entry, data=new_data, version=2, minor_version=0
        )
    return True


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up actions"""

    @callback
    def handle_generate_arrival_board(call: ServiceCall) -> ServiceResponse:
        """Handle Generate Arrival Board service call"""
        device_id: str = call.data["device_id"]
        output: JsonObjectType = {}
        output["type"] = "vertical-stack"
        device_reg = dr.async_get(call.hass)
        device = device_reg.async_get(device_id)
        if device:
            device_name = device.name_by_user if device.name_by_user else device.name
            cards: list[JsonValueType] = [
                {
                    "type": "heading",
                    "icon": "mdi:train-bus",
                    "heading_style": "title",
                    "heading": device_name,
                }
            ]
            output["cards"] = cards
            entity_reg = er.async_get(call.hass)
            entries = er.async_entries_for_device(entity_reg, device_id)

            for id, name in [(entry.entity_id, entry.name) for entry in entries]:
                card: JsonObjectType = {
                    "type": "conditional",
                    "conditions": [
                        {
                            "condition": "state",
                            "entity": id,
                            "state_not": ["unknown", "undefined"],
                        }
                    ],
                    "card": {
                        "type": "tile",
                        "entity": id,
                        "name": name or "",
                        "show_entity_picture": call.data["show_entity_picture"],
                        "state_content": ["state", "destination"],
                    },
                }
                cards.append(card)

        return output

    hass.services.async_register(
        DOMAIN,
        "generate_arrival_board",
        handle_generate_arrival_board,
        supports_response=SupportsResponse.ONLY,
    )

    return True
