"""Runtime data of a config entry."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry

from .entity_source import EntitySource
from .hub import AlertHub
from .meteoalarm import FeedCache, MeteoAlarmCoordinator
from .render import Labels


@dataclass(slots=True)
class AlertHubData:
    """Everything a loaded entry needs."""

    hub: AlertHub
    labels: Labels
    feeds: FeedCache
    banner_text_length: int
    meteoalarm: dict[str, MeteoAlarmCoordinator] = field(default_factory=dict)
    entity_sources: dict[str, EntitySource] = field(default_factory=dict)


type AlertHubConfigEntry = ConfigEntry[AlertHubData]
