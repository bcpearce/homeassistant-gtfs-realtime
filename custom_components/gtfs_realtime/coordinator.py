"""GTFS Realtime Coordinator."""

import logging
import os
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import cast

from gtfs_station_stop.feed_subject import FeedSubject
from gtfs_station_stop.route_status import RouteStatus
from gtfs_station_stop.schedule import (
    GtfsSchedule,
    async_build_schedule,  # noqa: F401
)
from gtfs_station_stop.station_stop import StationStop
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT, DOMAIN

PARALLEL_UPDATES = 0

_LOGGER = logging.getLogger(__name__)


@dataclass
class GtfsUpdateData:
    """Collection of GTFS Data For Sensors to Lookup."""

    station_stops: dict[str, StationStop] = field(default_factory=dict)
    routes_statuses: dict[str, RouteStatus] = field(default_factory=dict)
    schedule: GtfsSchedule = field(default_factory=GtfsSchedule)


class GtfsRealtimeCoordinator(DataUpdateCoordinator[GtfsUpdateData]):
    def __init__(
        self,
        hass: HomeAssistant,
        feed_subject: FeedSubject,
        gtfs_static_zip: Iterable[os.PathLike] | os.PathLike | None = None,
        *,
        gtfs_provider: str | None = None,
        static_timedelta: dict[os.PathLike, timedelta] | None = None,
        route_icons: str | None = None,
        stop_ids: Iterable[str] | None = None,
        max_scheduled_arrivals: int | Mapping = 0,
        **kwargs,
    ) -> None:
        """Initialize the GTFS Update Coordinator to notify all entities upon poll."""
        if static_timedelta is None:
            static_timedelta = {}
        self.realtime_timedelta: timedelta = kwargs.get(
            "realtime_timedelta", timedelta(seconds=60)
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=self.realtime_timedelta,
        )
        self.static_timedelta = static_timedelta
        self.kwargs = kwargs
        self.gtfs_provider = gtfs_provider
        self.hub: FeedSubject = feed_subject
        self.hub.max_scheduled_arrivals = max_scheduled_arrivals
        self.hub.max_api_calls_per_second = 1  # rate limit
        self.gtfs_update_data = GtfsUpdateData()
        if isinstance(gtfs_static_zip, os.PathLike):
            gtfs_static_zip = [gtfs_static_zip]
        elif gtfs_static_zip is None:
            gtfs_static_zip = []
        self.gtfs_static_zip: Iterable[os.PathLike] = gtfs_static_zip
        self.route_icons = route_icons
        # Load stop_times for the configured stops eagerly: station_stops is not
        # populated until the sensor platform registers (after the first static
        # load), so relying on it alone leaves stop_sequence-resolved feeds (e.g.
        # TriMet) unresolved until the next static refresh interval.
        self.configured_stop_ids: set[str] = set(stop_ids or [])
        self.static_update_targets: set[os.PathLike] = set(gtfs_static_zip)
        self.last_static_update: dict[os.PathLike, datetime] = {}
        _LOGGER.debug("Setup GTFS Realtime Update Coordinator")
        _LOGGER.debug("Realtime GTFS update interval %s", self.realtime_timedelta)
        for uri, delta in self.static_timedelta.items():
            _LOGGER.info("Static GTFS update interval for %s is %s", uri, delta)

    async def _async_update_data(self) -> GtfsUpdateData:
        """Fetch data from API endpoint."""
        self.static_update_targets |= {
            uri
            for uri, last_update in self.last_static_update.items()
            if datetime.now().astimezone() - last_update
            > self.static_timedelta.get(
                uri, timedelta(hours=CONF_STATIC_SOURCES_UPDATE_FREQUENCY_DEFAULT)
            )
        }
        self.gtfs_update_data.schedule = await self.async_update_static_data()
        self.hub.schedule = self.gtfs_update_data.schedule
        # Point the hub at the current schedule's stop_times dataset so feeds that
        # identify stops only by stop_sequence (e.g. TriMet, which omits stop_id)
        # can be resolved back to subscribed stop_ids. Re-assign on every update:
        # async_update_static_data deepcopies the schedule, so a one-time injection
        # would leave the hub holding a stale dataset. Guard against a missing
        # schedule so a failed static update does not crash the realtime poll.
        if self.gtfs_update_data.schedule is not None:
            self.hub.stop_times_ds = self.gtfs_update_data.schedule.stop_times_ds
        await self.hub.async_update(async_get_clientsession(self.hass))
        return self.gtfs_update_data

    async def async_update_static_data(self, clear_old_data=False) -> GtfsSchedule:
        """Update or clear static feeds and merge with existing datasets."""
        # Check for clear old data to reset the datasets
        if clear_old_data:
            schedule = GtfsSchedule()
            _LOGGER.debug("GTFS Static data cleared")
        else:
            schedule = deepcopy(self.gtfs_update_data.schedule)

        schedule.download_dir_path = cast(
            os.PathLike[str], self.hass.config.path(f".storage/{DOMAIN}")
        )

        # Snapshot the target set: static_update_targets is mutated concurrently by
        # overlapping updates (`|=`), the manual refresh button (`.add()`), and the
        # `.clear()` below. Iterating it directly across the awaits in this loop
        # raises "Set changed size during iteration" (issue #137).
        targets = list(self.static_update_targets)
        try:
            for target in targets:
                await schedule.async_build_schedule(
                    target,
                    session=async_get_clientsession(self.hass),
                    **self.kwargs,
                )
                _LOGGER.debug(
                    "Using %s for temporary static feed data",
                    schedule.download_dir_path,
                )
                await schedule.async_load_stop_times(
                    set(self.gtfs_update_data.station_stops.keys())
                    | self.configured_stop_ids
                )
                _LOGGER.debug("GTFS Static Feed %s updated", target)
                self.last_static_update[target] = datetime.now().astimezone()
        except ExceptionGroup as eg:
            for e in eg.exceptions:
                _LOGGER.exception(e)
        except Exception as e:
            _LOGGER.exception(e)  # noqa TRY401
        # Only drop the targets we actually processed; a concurrent update or button
        # press may have added new ones while we were awaiting above.
        self.static_update_targets.difference_update(targets)
        return schedule
