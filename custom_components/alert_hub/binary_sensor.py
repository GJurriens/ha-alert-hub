"""Binary sensors: any alert on the banner, and per source."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .data import AlertHubConfigEntry
from .entity import HubEntity, source_device
from .entity_source import EntitySource
from .meteoalarm import MeteoAlarmCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: AlertHubConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the binary sensors."""
    async_add_entities([BannerActiveSensor(entry, "banner_active")])
    for subentry_id, coordinator in entry.runtime_data.meteoalarm.items():
        async_add_entities([MeteoAlarmActiveSensor(coordinator)], config_subentry_id=subentry_id)
    for subentry_id, source in entry.runtime_data.entity_sources.items():
        async_add_entities([EntitySourceActiveSensor(source)], config_subentry_id=subentry_id)


class BannerActiveSensor(HubEntity, BinarySensorEntity):
    """On while the banner has something to show."""

    _attr_device_class = BinarySensorDeviceClass.SAFETY

    @property
    def is_on(self) -> bool:
        """True if any alert is shown."""
        return self.hub.top is not None


class MeteoAlarmActiveSensor(CoordinatorEntity[MeteoAlarmCoordinator], BinarySensorEntity):
    """On while this MeteoAlarm source has a matching warning."""

    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.SAFETY
    _attr_translation_key = "source_active"

    def __init__(self, coordinator: MeteoAlarmCoordinator) -> None:
        super().__init__(coordinator)
        subentry = coordinator.subentry
        self._attr_unique_id = f"{subentry.subentry_id}_active"
        self._attr_device_info = source_device(subentry, "MeteoAlarm feed", "MeteoAlarm")

    @property
    def is_on(self) -> bool:
        """True if the source has alerts."""
        return bool(self.coordinator.data)


class EntitySourceActiveSensor(BinarySensorEntity):
    """On while this entity source's condition is true."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.SAFETY
    _attr_translation_key = "source_active"

    def __init__(self, source: EntitySource) -> None:
        self.source = source
        subentry = source.subentry
        self._attr_unique_id = f"{subentry.subentry_id}_active"
        self._attr_device_info = source_device(subentry, "Condition", "Alert Hub")

    async def async_added_to_hass(self) -> None:
        """Follow the source."""
        self.async_on_remove(self.source.async_add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Unavailable while a template fails."""
        return self.source.error is None

    @property
    def is_on(self) -> bool:
        """True while the condition is true."""
        return self.source.active
