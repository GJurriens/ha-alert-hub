"""Diagnostics download."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .data import AlertHubConfigEntry

# Templates can contain entity ids, but nothing secret; the home location is never stored.
TO_REDACT: set[str] = set()


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AlertHubConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for the hub and every source."""
    data = entry.runtime_data
    hub = data.hub
    return {
        "entry": {"data": async_redact_data(dict(entry.data), TO_REDACT), "version": entry.version},
        "sources": {
            subentry_id: {
                "type": subentry.subentry_type,
                "title": subentry.title,
                "data": async_redact_data(dict(subentry.data), TO_REDACT),
                "state": (
                    data.meteoalarm[subentry_id].diagnostics()
                    if subentry_id in data.meteoalarm
                    else data.entity_sources[subentry_id].diagnostics()
                    if subentry_id in data.entity_sources
                    else None
                ),
            }
            for subentry_id, subentry in entry.subentries.items()
        },
        "alerts": [
            {**alert.as_dict(), "hidden": hub.hidden_reason(alert)}
            for alert in hub.alerts(include_hidden=True)
        ],
    }
