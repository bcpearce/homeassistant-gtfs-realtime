"""Test sensor."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from gtfs_station_stop.alert import Alert
from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.gtfs_realtime.coordinator import GtfsRealtimeCoordinator
from tests.util import async_setup_coordinator


async def test_setup_binary_sensors(
    hass: HomeAssistant, entry_v2_nodialout: MockConfigEntry
):
    """Test setting up binary sensors for integration."""
    with (
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsRealtimeCoordinator._async_update_data",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsRealtimeCoordinator.async_update_static_data",
            new_callable=AsyncMock,
        ),
    ):
        entry_v2_nodialout.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry_v2_nodialout.entry_id)
        await hass.async_block_till_done()

        alert_1 = hass.states.get("binary_sensor.gtfs_schedule_1_service_alerts")
        assert isinstance(alert_1, State)
        assert alert_1.state == STATE_OFF

        alert_2 = hass.states.get("binary_sensor.gtfs_schedule_2_service_alerts")
        assert isinstance(alert_2, State)
        assert alert_2.state == STATE_OFF

        entry = er.async_get(hass).async_get(
            "binary_sensor.gtfs_schedule_1_service_alerts"
        )
        assert entry is not None
        assert entry.device_id is not None
        device = dr.async_get(hass).async_get(entry.device_id)
        assert device is not None
        assert device.name == "GTFS Schedule"


async def test_schedule_device_name_is_localized(
    hass: HomeAssistant, entry_v2_nodialout: MockConfigEntry
):
    """Test the Schedule device name uses the configured language."""
    hass.config.language = "fr"
    with (
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsRealtimeCoordinator._async_update_data",
            new_callable=AsyncMock,
        ),
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsRealtimeCoordinator.async_update_static_data",
            new_callable=AsyncMock,
        ),
    ):
        entry_v2_nodialout.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry_v2_nodialout.entry_id)
        await hass.async_block_till_done()

    entity_id = er.async_get(hass).async_get_entity_id(
        BINARY_SENSOR_DOMAIN, "gtfs_realtime", "alert_1"
    )
    assert entity_id is not None
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    assert entry.device_id is not None
    device = dr.async_get(hass).async_get(entry.device_id)
    assert device is not None
    assert device.name == "Horaire GTFS"


async def test_binary_sensor_header_and_descriptions(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry_v2_nodialout: MockConfigEntry,
):
    hass.config.language = "en"  # Pin the language for this test
    start_time = datetime.now(tz=UTC)
    coordinator: GtfsRealtimeCoordinator = await async_setup_coordinator(
        hass, entry_v2_nodialout
    )
    coordinator.route_icons = None
    coordinator.hub.realtime_feed_uris = set()

    @dataclass
    class UpdateCounter:
        """Class to count updates."""

        update_count: int = 0

    update_counter = UpdateCounter(update_count=0)

    def make_ts(minutes) -> float:
        return (
            start_time + timedelta(minutes=minutes - update_counter.update_count)
        ).timestamp()

    def coordinator_update_side_effects(_):
        next(iter(coordinator.hub.subscribers["1"])).alerts = [
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Alert"},
                {"EN": "There is a problem"},
            )
        ]
        next(iter(coordinator.hub.subscribers["2"])).alerts = [
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en-AU": "Alert"},
                {"en-AU": "There is a problem down under"},
            )
        ]
        update_counter.update_count += 1

    coordinator.hub.async_update = AsyncMock()
    coordinator.hub.async_update.side_effect = coordinator_update_side_effects
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert coordinator.hub.async_update.call_count == 1

    alert_sensor_1_data = hass.states.get(
        f"{BINARY_SENSOR_DOMAIN}.gtfs_schedule_1_service_alerts"
    )
    assert alert_sensor_1_data is not None
    assert alert_sensor_1_data.state == "on"
    assert alert_sensor_1_data.attributes["header_1"] == "Alert"
    assert alert_sensor_1_data.attributes["description_1"] == "There is a problem"

    alert_sensor_2_data = hass.states.get(
        f"{BINARY_SENSOR_DOMAIN}.gtfs_schedule_2_service_alerts"
    )
    assert alert_sensor_2_data is not None
    assert alert_sensor_2_data.state == "on"
    assert alert_sensor_2_data.attributes["header_1"] == "Alert"
    assert (
        alert_sensor_2_data.attributes["description_1"]
        == "There is a problem down under"
    )

    alert_sensor_3_data = hass.states.get(
        f"{BINARY_SENSOR_DOMAIN}.gtfs_schedule_3_service_alerts"
    )
    assert alert_sensor_3_data is not None
    assert alert_sensor_3_data.state == "off"


async def test_binary_sensor_deduplicates_alerts(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry_v2_nodialout: MockConfigEntry,
):
    """Test that duplicate alerts from multiple informed_entities are deduplicated."""
    hass.config.language = "en"
    coordinator: GtfsRealtimeCoordinator = await async_setup_coordinator(
        hass, entry_v2_nodialout
    )
    coordinator.route_icons = None
    coordinator.hub.realtime_feed_uris = set()

    def coordinator_update_side_effects(_):
        # Simulate the bug: separate Alert instances with identical content,
        # as produced by multiple informed_entities sharing the same route_id
        next(iter(coordinator.hub.subscribers["1"])).alerts = [
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Light Rail Delay"},
                {"en": "Service is delayed on all stops"},
            ),
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Light Rail Delay"},
                {"en": "Service is delayed on all stops"},
            ),
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Light Rail Delay"},
                {"en": "Service is delayed on all stops"},
            ),
        ]

    coordinator.hub.async_update = AsyncMock()
    coordinator.hub.async_update.side_effect = coordinator_update_side_effects
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    alert_sensor_data = hass.states.get(
        f"{BINARY_SENSOR_DOMAIN}.gtfs_schedule_1_service_alerts"
    )
    assert alert_sensor_data is not None
    assert alert_sensor_data.state == "on"
    # Should only show 1 alert, not 3
    assert alert_sensor_data.attributes["header_1"] == "Light Rail Delay"
    assert (
        alert_sensor_data.attributes["description_1"]
        == "Service is delayed on all stops"
    )
    assert "header_2" not in alert_sensor_data.attributes


async def test_binary_sensor_mixed_unique_and_duplicate_alerts(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry_v2_nodialout: MockConfigEntry,
):
    """Test that unique alerts are preserved alongside deduplication."""
    hass.config.language = "en"
    coordinator: GtfsRealtimeCoordinator = await async_setup_coordinator(
        hass, entry_v2_nodialout
    )
    coordinator.route_icons = None
    coordinator.hub.realtime_feed_uris = set()

    def coordinator_update_side_effects(_):
        # Interleaved duplicates: separate Alert instances with identical content
        next(iter(coordinator.hub.subscribers["1"])).alerts = [
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Alert A"},
                {"en": "Description A"},
            ),
            Alert(
                freezer.time_to_freeze.timestamp() + 2000,
                {"en": "Alert B"},
                {"en": "Description B"},
            ),
            Alert(
                freezer.time_to_freeze.timestamp() + 1000,
                {"en": "Alert A"},
                {"en": "Description A"},
            ),
            Alert(
                freezer.time_to_freeze.timestamp() + 2000,
                {"en": "Alert B"},
                {"en": "Description B"},
            ),
        ]

    coordinator.hub.async_update = AsyncMock()
    coordinator.hub.async_update.side_effect = coordinator_update_side_effects
    freezer.tick(timedelta(minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    alert_sensor_data = hass.states.get(
        f"{BINARY_SENSOR_DOMAIN}.gtfs_schedule_1_service_alerts"
    )
    assert alert_sensor_data is not None
    assert alert_sensor_data.state == "on"
    # Should show 2 unique alerts, not 4
    assert alert_sensor_data.attributes["header_1"] == "Alert A"
    assert alert_sensor_data.attributes["description_1"] == "Description A"
    assert alert_sensor_data.attributes["header_2"] == "Alert B"
    assert alert_sensor_data.attributes["description_2"] == "Description B"
    assert "header_3" not in alert_sensor_data.attributes
