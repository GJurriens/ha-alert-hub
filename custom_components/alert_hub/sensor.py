"""Sensors: the banner (hub) and the level of each MeteoAlarm source."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import AlertLevel
from .data import AlertHubConfigEntry
from .entity import HubEntity, source_device
from .meteoalarm import MeteoAlarmCoordinator
from .render import shorten

PARALLEL_UPDATES = 0

NONE = "none"
LEVEL_OPTIONS = [NONE, *(str(level) for level in AlertLevel)]


async def async_setup_entry(
    hass: HomeAssistant, entry: AlertHubConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the sensors."""
    async_add_entities(
        [
            BannerTitleSensor(entry, "banner_title"),
            BannerTextSensor(entry, "banner_text"),
            BannerLevelSensor(entry, "banner_level"),
            ActiveAlertsSensor(entry, "active_alerts"),
        ]
    )
    for subentry_id, coordinator in entry.runtime_data.meteoalarm.items():
        async_add_entities(
            [SourceLevelSensor(coordinator), SourceLastUpdateSensor(coordinator)],
            config_subentry_id=subentry_id,
        )


class BannerTitleSensor(HubEntity, SensorEntity):
    """Title of the alert on the banner."""

    @property
    def native_value(self) -> str | None:
        """The top alert's title."""
        top = self.hub.top
        return top.title[:255] if top else None


class BannerTextSensor(HubEntity, SensorEntity):
    """Text of the alert on the banner, shortened to fit."""

    @property
    def native_value(self) -> str | None:
        """The top alert's text."""
        top = self.hub.top
        if top is None:
            return None
        return shorten(top.text, min(self.entry.runtime_data.banner_text_length, 255))


class BannerLevelSensor(HubEntity, SensorEntity):
    """Level of the alert on the banner: none, info, yellow, orange or red."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = LEVEL_OPTIONS

    @property
    def native_value(self) -> str:
        """The top alert's level."""
        top = self.hub.top
        return str(top.level) if top else NONE


class ActiveAlertsSensor(HubEntity, SensorEntity):
    """Number of alerts the banner would show."""

    @property
    def native_value(self) -> int:
        """Count of visible alerts."""
        return len(self.hub.alerts())


class _SourceSensor(CoordinatorEntity[MeteoAlarmCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: MeteoAlarmCoordinator, key: str) -> None:
        super().__init__(coordinator)
        subentry = coordinator.subentry
        self._attr_unique_id = f"{subentry.subentry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = source_device(subentry, "MeteoAlarm feed", "MeteoAlarm")


class SourceLevelSensor(_SourceSensor):
    """Highest level among this source's alerts."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = LEVEL_OPTIONS

    def __init__(self, coordinator: MeteoAlarmCoordinator) -> None:
        super().__init__(coordinator, "source_level")

    @property
    def native_value(self) -> str:
        """Highest level, or none."""
        alerts = self.coordinator.data or []
        if not alerts:
            return NONE
        return str(max((alert.level for alert in alerts), key=lambda level: level.rank))


class SourceLastUpdateSensor(_SourceSensor):
    """When the feed was last read successfully."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: MeteoAlarmCoordinator) -> None:
        super().__init__(coordinator, "last_update")

    @property
    def available(self) -> bool:
        """Stays available so the time of the last success remains visible."""
        return True

    @property
    def native_value(self) -> datetime | None:
        """Time of the last successful read."""
        return self.coordinator.last_success
