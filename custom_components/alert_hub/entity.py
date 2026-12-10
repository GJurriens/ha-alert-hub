"""Base entities."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .data import AlertHubConfigEntry
from .hub import AlertHub


def hub_device(entry: AlertHubConfigEntry) -> DeviceInfo:
    """Return the device of the hub itself."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        entry_type=DeviceEntryType.SERVICE,
        manufacturer="Alert Hub",
        model="Alert Hub",
    )


def source_device(subentry: ConfigSubentry, model: str, manufacturer: str) -> DeviceInfo:
    """Return the device of one source."""
    return DeviceInfo(
        identifiers={(DOMAIN, subentry.subentry_id)},
        name=subentry.title,
        entry_type=DeviceEntryType.SERVICE,
        manufacturer=manufacturer,
        model=model,
    )


class HubEntity(Entity):
    """An entity on the hub device that follows the hub."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: AlertHubConfigEntry, key: str) -> None:
        self.entry = entry
        self.hub: AlertHub = entry.runtime_data.hub
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = hub_device(entry)

    async def async_added_to_hass(self) -> None:
        """Follow hub changes."""
        self.async_on_remove(self.hub.async_add_listener(self.async_write_ha_state))
