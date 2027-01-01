"""Test Config Flow."""

import zipfile
from typing import cast
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp.web import HTTPNotFound
from gtfs_station_stop.schedule import GtfsSchedule
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.gtfs_realtime.config_flow import GtfsRealtimeConfigFlow
from custom_components.gtfs_realtime.const import (
    CONF_ARRIVAL_LIMIT,
    CONF_GTFS_PROVIDER,
    CONF_GTFS_PROVIDER_ID,
    CONF_GTFS_STATIC_DATA,
    CONF_MAX_SCHEDULED_TRIPS,
    CONF_ROUTE_IDS,
    CONF_STATIC_SOURCES_UPDATE_FREQUENCY,
    CONF_STOP_IDS,
    CONF_URL_ENDPOINTS,
    CONF_USE_LOCAL_FEEDS,
    DOMAIN,
)


@pytest.fixture(name="flow")
def flow_fixture(hass: HomeAssistant):
    """Fixture that constructs the flow."""
    with patch.object(GtfsRealtimeConfigFlow, "_get_feeds", return_value={}):
        flow = GtfsRealtimeConfigFlow()
        flow.hass = hass
        yield flow


@pytest.fixture(name="example_gtfs_feed_data")
def example_gtfs_feed_data_fixture():
    """Fixture for example provider data."""
    yield {
        CONF_GTFS_PROVIDER: "Example GTFS Provider",
        CONF_GTFS_PROVIDER_ID: "example_gtfs_provider",
        CONF_URL_ENDPOINTS: [
            "https://gtfs.example.com/rt1",
            "https://gtfs.example.com/rt2",
        ],
        CONF_GTFS_STATIC_DATA: ["https://gtfs.example.com/static1.zip"],
    }


@pytest.fixture(name="bad_routes_response_patch")
def bad_routes_response_patch_fixture():
    """Fixture for bad feed response for pre-populating routes."""
    yield patch.object(
        GtfsRealtimeConfigFlow,
        "_get_route_options",
        side_effect=HTTPNotFound(),
    )


@pytest.fixture(name="bad_stops_response_patch")
def bad_stops_response_patch_fixture():
    """Fixture for bad feed response for pre-populating stops."""
    yield patch.object(
        GtfsRealtimeConfigFlow,
        "_get_stop_options",
        side_effect=HTTPNotFound(),
    )


@pytest.fixture(name="example_gtfs_informed_entities_data")
def example_gtfs_informed_entities_data_fixture():
    """Fixture for informed entities data."""
    yield {CONF_ROUTE_IDS: ["X", "Y", "Z"], CONF_STOP_IDS: ["A", "B", "C"]}


# pylint: disable=unused-argument
async def test_form(hass: HomeAssistant, flow) -> None:
    """Test we get the form."""
    result: ConfigFlowResult = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {}


async def test_step_user(flow: GtfsRealtimeConfigFlow) -> None:
    """Test User Setup through Config Flow."""
    result: ConfigFlowResult = await flow.async_step_user(None)
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {}
    data_schema = result["data_schema"]
    assert data_schema is not None
    provider_selector = data_schema.schema[CONF_GTFS_PROVIDER_ID]
    assert provider_selector.config["translation_key"] == "gtfs_provider"
    assert provider_selector.config["options"][0]["value"] == "custom_feed"
    assert provider_selector.config["options"][0]["label"] == (
        "Custom feed (enter URLs manually)"
    )
    # check feeds were acquired
    cast(AsyncMock, GtfsRealtimeConfigFlow._get_feeds).assert_called()


async def test_step_user_get_local_feeds(hass: HomeAssistant) -> None:
    """Test Getting Local Feeds. Verify the feeds.json file can be read."""
    result: ConfigFlowResult = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={CONF_USE_LOCAL_FEEDS: True},
    )
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {}


async def test_step_user_input_manual_provider(flow: GtfsRealtimeConfigFlow) -> None:
    """Test User input selection 'Manual' GTFS provider."""
    result: ConfigFlowResult = await flow.async_step_user(
        user_input={CONF_GTFS_PROVIDER_ID: "custom_feed"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_static_and_realtime_feeds"


async def test_user_step_get_feeds_fails(
    flow: GtfsRealtimeConfigFlow,
) -> None:
    """Test that failures getting feeds do not break config flow."""
    with patch.object(GtfsRealtimeConfigFlow, "_get_feeds", side_effect=HTTPNotFound()):
        result: ConfigFlowResult = await flow.async_step_user(None)
        assert result["errors"] is not None
        assert "base" in result["errors"]
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "user"


async def test_step_choose_static_and_realtime_feeds_no_prefill(
    flow: GtfsRealtimeConfigFlow,
) -> None:
    """Test config flow for choosing static and realtime feeds."""
    result: ConfigFlowResult = await flow.async_step_choose_static_and_realtime_feeds()
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_static_and_realtime_feeds"


async def test_step_choose_static_and_realtime_feeds_prefilled(
    flow: GtfsRealtimeConfigFlow,
    example_gtfs_feed_data,
    good_stops_response_patch,
    good_routes_response_patch,
):
    """Test that choosing feeds pre-fills from the previous step."""
    with (
        patch.object(
            GtfsRealtimeConfigFlow,
            "feeds",
            {"example_gtfs_provider": {"recommended_static_scheduled_arrivals": 1}},
        ),
        good_stops_response_patch,
        good_routes_response_patch,
    ):
        await flow.async_step_choose_static_and_realtime_feeds(
            {CONF_GTFS_PROVIDER_ID: "example_gtfs_provider"}
        )
        assert flow.hub_config[CONF_MAX_SCHEDULED_TRIPS] == 1
        result: ConfigFlowResult = (
            await flow.async_step_choose_static_and_realtime_feeds(
                example_gtfs_feed_data
            )
        )
        # hub will be configured with the provider name and ID
        assert flow.hub_config[CONF_GTFS_PROVIDER_ID] == "example_gtfs_provider"
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_informed_entities"


async def test_step_choose_informed_entities(
    flow: GtfsRealtimeConfigFlow,
    example_gtfs_feed_data,
    good_stops_response_patch,
    good_routes_response_patch,
) -> None:
    """Test config flow for choosing informed entities."""
    flow.hub_config |= example_gtfs_feed_data

    with good_stops_response_patch, good_routes_response_patch:
        result: ConfigFlowResult = await flow.async_step_choose_informed_entities()
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_informed_entities"


async def test_step_choose_informed_entities_shows_feed_selector_if_data_pull_fails(
    flow: GtfsRealtimeConfigFlow,
    example_gtfs_feed_data,
    bad_stops_response_patch,
    bad_routes_response_patch,
) -> None:
    """Test config flow for choosing informed entities."""
    flow.hub_config |= example_gtfs_feed_data

    with bad_stops_response_patch, bad_routes_response_patch:
        result: ConfigFlowResult = await flow.async_step_choose_informed_entities()
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_static_and_realtime_feeds"
    assert result["errors"]


async def test_step_choose_informed_entities_good_data(
    flow: GtfsRealtimeConfigFlow,
    example_gtfs_feed_data,
    example_gtfs_informed_entities_data,
) -> None:
    """Test config flow finish after choosing informed entities."""
    flow.hub_config |= example_gtfs_feed_data
    result: ConfigFlowResult = await flow.async_step_choose_informed_entities(
        user_input=example_gtfs_informed_entities_data
    )
    # creates an entry
    assert result["type"] == FlowResultType.CREATE_ENTRY


async def test_step_choose_informed_entities_no_entities(
    flow: GtfsRealtimeConfigFlow,
    example_gtfs_feed_data,
    good_stops_response_patch,
    good_routes_response_patch,
) -> None:
    """Test config flow finish after choosing informed entities."""
    flow.hub_config |= example_gtfs_feed_data
    with good_stops_response_patch, good_routes_response_patch:
        result: ConfigFlowResult = await flow.async_step_choose_informed_entities(
            user_input={CONF_ROUTE_IDS: [], CONF_STOP_IDS: []}  # ty:ignore[invalid-argument-type]
        )
    # creates an entry
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "choose_informed_entities"


async def test_step_reconfigure(
    hass: HomeAssistant,
    entry_v2_full: MockConfigEntry,
    flow,  # pylint: disable=unused-argument
    good_stops_response_patch,
    good_routes_response_patch,
    mock_schedule,
) -> None:
    """Test Reconfigure."""
    entry_v2_full.add_to_hass(hass)

    with (
        good_stops_response_patch,
        good_routes_response_patch,
        patch(
            "custom_components.gtfs_realtime.coordinator.FeedSubject.async_update",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch(
            "custom_components.gtfs_realtime.coordinator.async_build_schedule",
            new_callable=AsyncMock,
            return_value=mock_schedule,
        ),
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsSchedule.async_build_schedule",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        result = await entry_v2_full.start_reconfigure_flow(hass)

        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "reconfigure"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={
                CONF_STATIC_SOURCES_UPDATE_FREQUENCY: {
                    "https://example.com/gtfs1.zip": {"hours": 15},
                    "https://example.com/gtfs2.zip": {"days": 42},
                },
                CONF_ROUTE_IDS: [],
                CONF_STOP_IDS: [],
                CONF_GTFS_PROVIDER: "Test GTFS Provider",
                CONF_ARRIVAL_LIMIT: 4,
                CONF_URL_ENDPOINTS: ["https://example.com/gtfs-rt"],
            },
        )

        assert result["type"] == FlowResultType.ABORT
        assert result["reason"] == "reconfigure_successful"
        entry = hass.config_entries.async_get_entry(entry_v2_full.entry_id)
        await hass.async_block_till_done()
        assert entry is not None

        assert (
            entry.data[CONF_STATIC_SOURCES_UPDATE_FREQUENCY][
                "https://example.com/gtfs1.zip"
            ]["hours"]
            == 15
        )
        assert (
            entry.data[CONF_STATIC_SOURCES_UPDATE_FREQUENCY][
                "https://example.com/gtfs2.zip"
            ]["days"]
            == 42
        )

        assert entry.data[CONF_URL_ENDPOINTS] == ["https://example.com/gtfs-rt"]

    hass.stop()


async def test_step_reconfigure_passes_auth_header(
    hass: HomeAssistant,
    entry_v2_full_auth: MockConfigEntry,
) -> None:
    """Test reconfigure passes the stored auth header to static feed downloads."""
    entry_v2_full_auth.add_to_hass(hass)

    with (
        patch.object(
            GtfsRealtimeConfigFlow,
            "_get_stop_options",
            return_value=[],
        ) as get_stops,
        patch.object(
            GtfsRealtimeConfigFlow,
            "_get_route_options",
            return_value=[],
        ) as get_routes,
    ):
        result = await entry_v2_full_auth.start_reconfigure_flow(hass)

    assert result["type"] == FlowResultType.FORM
    expected_headers = {"Ocp-Apim-Subscription-Key": "test-key"}
    get_stops.assert_awaited_once_with(expected_headers)
    get_routes.assert_awaited_once_with(expected_headers)

    hass.stop()


async def test_step_reconfigure_static_feed_failure_aborts(
    hass: HomeAssistant,
    entry_v2_full: MockConfigEntry,
) -> None:
    """A static feed download failure aborts the reconfigure flow, not raises."""
    entry_v2_full.add_to_hass(hass)

    with (
        patch.object(
            GtfsSchedule,
            "async_build_schedule",
            AsyncMock(
                side_effect=ExceptionGroup(
                    "unhandled errors in a TaskGroup",
                    [zipfile.BadZipFile("File is not a zip file")],
                )
            ),
        ),
    ):
        result = await entry_v2_full.start_reconfigure_flow(hass)

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reconfigure_failed_static_feed"

    hass.stop()
