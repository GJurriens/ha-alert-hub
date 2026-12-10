"""Event entity: fires when an alert appears on or leaves the banner."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_CLEARED, EVENT_RAISED
from .data import AlertHubConfigEntry
from .entity import HubEntity
from .models import HubAlert

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: AlertHubConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the event entity."""
    async_add_entities([AlertEventEntity(entry, "alerts")])


class AlertEventEntity(HubEntity, EventEntity):
    """Events ``raised`` and ``cleared`` with the alert as event data."""

    _attr_event_types = [EVENT_RAISED, EVENT_CLEARED]

    async def async_added_to_hass(self) -> None:
        """Listen for hub events (not for plain state changes)."""
        self.async_on_remove(self.hub.async_add_event_listener(self._handle))

    @callback
    def _handle(self, event_type: str, alert: HubAlert) -> None:
        self._trigger_event(event_type, alert.as_dict())
        self.async_write_ha_state()
