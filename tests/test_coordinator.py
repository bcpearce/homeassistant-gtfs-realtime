"""Test Coordinator."""

from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp.web import HTTPBadRequest
from freezegun.api import FrozenDateTimeFactory
from gtfs_station_stop.feed_subject import FeedSubject
from gtfs_station_stop.schedule import GtfsSchedule
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.gtfs_realtime.coordinator import GtfsRealtimeCoordinator


def test_coordinator_construction(hass: HomeAssistant):
    """Smoke test for creating a coordinator."""
    GtfsRealtimeCoordinator(hass, feed_subject=FeedSubject([]))


async def test_update_static_data(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    entry_v2_full: MockConfigEntry,
    mock_schedule: GtfsSchedule,
):
    """Test updates through the coordinator."""

    with (
        patch(
            "custom_components.gtfs_realtime.coordinator.FeedSubject.async_update",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch(
            "custom_components.gtfs_realtime.coordinator.async_build_schedule",
            new_callable=AsyncMock,
            return_value=mock_schedule,
        ) as async_build_schedule_mock,
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsSchedule.async_build_schedule",
            new_callable=AsyncMock,
            return_value=None,
        ) as async_build_schedule_mock,
    ):
        entry_v2_full.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry_v2_full.entry_id)
        await hass.async_block_till_done()
        async_build_schedule_mock.assert_called()
        async_build_schedule_mock.assert_awaited()
        update_call_count = async_build_schedule_mock.call_count

        # Has provider name
        assert entry_v2_full.runtime_data.gtfs_provider == "Entry V2 Mock"

        # Tick the clock and check if static data is updated
        freezer.tick(timedelta(hours=2, minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert update_call_count < async_build_schedule_mock.call_count


@pytest.mark.parametrize(
    "ex",
    [
        HTTPBadRequest(),
        ExceptionGroup("Failed Requests", [HTTPBadRequest(), HTTPBadRequest()]),
    ],
)
async def test_failed_update_static_data(
    hass: HomeAssistant,
    mock_schedule: GtfsSchedule,
    ex: Exception | ExceptionGroup,
):
    """Test failed updates, expect cleared schedule."""
    with (
        patch(
            "custom_components.gtfs_realtime.coordinator.GtfsSchedule.async_build_schedule",
            new_callable=AsyncMock,
            return_value=None,
            side_effect=ex,
        ),
    ):
        coordinator = GtfsRealtimeCoordinator(
            hass,
            FeedSubject("http://example.com/gtfs.pb"),
            [Path("http://example.com/gtfs.zip")],
        )
        coordinator.gtfs_update_data.schedule = mock_schedule
        schedule = await coordinator.async_update_static_data(True)
        expected_schedule = GtfsSchedule()
        expected_schedule.download_dir_path = schedule.download_dir_path
        assert schedule == expected_schedule


async def test_cleanup_legacy_cache_files(hass: HomeAssistant, tmp_path: Path):
    """Test cleanup removes only files with eight-character names."""
    cache_dir = tmp_path / ".storage" / "gtfs_realtime"
    cache_dir.mkdir(parents=True)
    for filename in (
        "12345678.zip",
        "abcdefAB.zip",
        "ghijklmn",
        "ghijklmn.zip",
        "1234567",
        "123456789",
        "1234567.zip",
        "123456789.zip",
        "12345678.txt",
    ):
        (cache_dir / filename).touch()
    (cache_dir / "abcdefgh").mkdir()

    coordinator = GtfsRealtimeCoordinator(hass, FeedSubject([]))
    with patch.object(hass.config, "path", return_value=str(cache_dir)):
        await coordinator.async_update_static_data()

        assert not (cache_dir / "12345678.zip").exists()
        assert not (cache_dir / "abcdefAB.zip").exists()
        assert (cache_dir / "ghijklmn").is_file()
        assert (cache_dir / "ghijklmn.zip").is_file()
        assert (cache_dir / "1234567").is_file()
        assert (cache_dir / "123456789").is_file()
        assert (cache_dir / "1234567.zip").is_file()
        assert (cache_dir / "123456789.zip").is_file()
        assert (cache_dir / "12345678.txt").is_file()
        assert (cache_dir / "abcdefgh").is_dir()
        cleanup_marker = cache_dir / ".process_salt_hash_cleanup_done"
        assert cleanup_marker.is_file()

        (cache_dir / "0123abcd.zip").touch()
        await coordinator.async_update_static_data()

    assert (cache_dir / "0123abcd.zip").is_file()


async def test_cleanup_legacy_cache_files_missing_directory(
    hass: HomeAssistant, tmp_path: Path
):
    """Test cleanup completes when the cache directory does not exist."""
    cache_dir = tmp_path / ".storage" / "gtfs_realtime"
    coordinator = GtfsRealtimeCoordinator(hass, FeedSubject([]))

    with patch.object(hass.config, "path", return_value=str(cache_dir)):
        await coordinator.async_update_static_data()
        await coordinator.async_update_static_data()

    assert coordinator._remove_legacy_cache_files_done
    assert not cache_dir.exists()
