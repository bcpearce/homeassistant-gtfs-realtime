"""Constants for the GTFS Realtime integration."""

from enum import StrEnum

DOMAIN = "gtfs_realtime"

CONF_GTFS_PROVIDER = "gtfs_provider"
CONF_GTFS_PROVIDER_ID = "gtfs_provider_id"
CONF_USE_LOCAL_FEEDS = "use_local_feeds"
CONF_AUTH_HEADER = "auth_header"
CONF_GTFS_STATIC_DATA = "gtfs_static_data"
CONF_STATIC_SOURCES_UPDATE_FREQUENCY = "static_sources_update_frequency"
CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT = 2  # hours
CONF_URL_ENDPOINTS = "url_endpoints"
# Sentinel scheme for an Umo IQ (NextBus) realtime source listed among the
# realtime feed URLs. "umo://<agency>" (e.g. "umo://portland-sc") is pulled out of
# CONF_URL_ENDPOINTS and built as an UmoFeedSubject, which derives its per-stop
# request URIs from its subscribers instead of a fixed URL. The Umo feed is JSON,
# not GTFS-realtime protobuf, so it cannot be fetched as a plain realtime URL.
UMO_URL_SCHEME = "umo://"
CONF_ROUTE_ICONS = "route_icons"
CONF_ROUTE_IDS = "route_ids"
CONF_STOP_IDS = "stop_ids"
CONF_ARRIVAL_LIMIT = "arrival_limit"
CONF_MAX_SCHEDULED_TRIPS = "max_scheduled_trips"
CONF_VERSION = 2
CONF_MINOR_VERSION = 0

# ERRORS
CONF_SELECT_AT_LEAST_ONE_STOP_OR_ROUTE = "select_at_least_one_stop_or_route"

FEEDS_URL = "https://raw.githubusercontent.com/bcpearce/homeassistant-gtfs-realtime/refs/heads/main/custom_components/gtfs_realtime/feeds.json"

STOP_ID = "stop_id"
ROUTE_ID = "route_id"
TRIP_ID = "trip_id"
ROUTE_COLOR = "route_color"
ROUTE_TEXT_COLOR = "route_text_color"
HEADSIGN = "headsign"
DESTINATION = "destination"
ROUTE_TYPE = "route_type"
ROUTE_SHORT_NAME = "route_short_name"
ROUTE_LONG_NAME = "route_long_name"
ROUTE_DISPLAY_NAME = "route_display_name"
LOCATION_SOURCE = "location_source"


class LocationSource(StrEnum):
    """Source for location data"""

    VEHICLE_POSITION_MESSAGE = "vehicle_position_message"
    NEAREST_STATION_ESTIMATE = "nearest_station_estimate"


SSI_DB = "station_stop_info_db"
TI_DB = "trip_info_db"
CAL_DB = "calendar_db"
RTI_DB = "route_info_db"

COORDINATOR_REALTIME = "coordinator_realtime"

PLATFORM = "platform"

# Services
GENERATE_ARRIVAL_BOARD = "generate_arrival_board"
