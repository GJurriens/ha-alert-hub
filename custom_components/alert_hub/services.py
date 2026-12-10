"""Actions: raise and clear own alerts, acknowledge, snooze, restore and list alerts."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import probatio as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
from homeassistant.util.json import JsonValueType

from .const import (
    ATTR_ALERT_ID,
    ATTR_DURATION,
    ATTR_EXPIRES,
    ATTR_INCLUDE_HIDDEN,
    ATTR_TEXT,
    ATTR_TITLE,
    ATTR_URL,
    CONF_CATEGORY,
    CONF_ICON,
    CONF_LEVEL,
    DOMAIN,
    MANUAL_SOURCE,
    SERVICE_ACKNOWLEDGE,
    SERVICE_CLEAR,
    SERVICE_GET_ALERTS,
    SERVICE_RAISE,
    SERVICE_RESTORE,
    SERVICE_SNOOZE,
    AlertCategory,
    AlertLevel,
)
from .data import AlertHubConfigEntry
from .hub import AlertHub
from .models import HubAlert

ALERT_ID = vol.All(cv.string, vol.Length(min=1, max=100))

RAISE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ALERT_ID): cv.slug,
        vol.Required(ATTR_TITLE): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Optional(ATTR_TEXT, default=""): cv.string,
        vol.Optional(CONF_LEVEL, default=AlertLevel.YELLOW): vol.Coerce(AlertLevel),
        vol.Optional(CONF_CATEGORY, default=AlertCategory.OTHER): vol.Coerce(AlertCategory),
        vol.Optional(CONF_ICON): cv.icon,
        vol.Optional(ATTR_URL): cv.url,
        vol.Exclusive(ATTR_EXPIRES, "end"): cv.datetime,
        vol.Exclusive(ATTR_DURATION, "end"): cv.positive_time_period,
    }
)
CLEAR_SCHEMA = vol.Schema({vol.Required(ATTR_ALERT_ID): cv.slug})
ID_SCHEMA = vol.Schema({vol.Required(ATTR_ALERT_ID): ALERT_ID})
SNOOZE_SCHEMA = vol.Schema(
    {vol.Required(ATTR_ALERT_ID): ALERT_ID, vol.Required(ATTR_DURATION): cv.positive_time_period}
)
GET_SCHEMA = vol.Schema({vol.Optional(ATTR_INCLUDE_HIDDEN, default=False): cv.boolean})


def _hub(hass: HomeAssistant) -> AlertHub:
    entries: list[AlertHubConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries or entries[0].state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entries[0].runtime_data.hub


def _find(hub: AlertHub, alert_id: str) -> HubAlert:
    alert = hub.find(alert_id)
    if alert is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_alert",
            translation_placeholders={"alert_id": alert_id},
        )
    return alert


async def _raise(call: ServiceCall) -> None:
    hub = _hub(call.hass)
    data = call.data
    now = dt_util.utcnow()
    expires = None
    if ATTR_EXPIRES in data:
        expires = dt_util.as_utc(dt_util.as_local(data[ATTR_EXPIRES]))
    elif ATTR_DURATION in data:
        expires = now + data[ATTR_DURATION]
    if expires is not None and expires <= now:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="expires_in_past")
    hub.async_raise(
        HubAlert(
            alert_id=f"{MANUAL_SOURCE}_{data[ATTR_ALERT_ID]}",
            source_id=MANUAL_SOURCE,
            source_name="",
            level=data[CONF_LEVEL],
            category=data[CONF_CATEGORY],
            title=data[ATTR_TITLE],
            text=data[ATTR_TEXT],
            icon=data.get(CONF_ICON),
            url=data.get(ATTR_URL),
            onset=now,
            expires=expires,
            updated=now,
        )
    )


async def _clear(call: ServiceCall) -> None:
    alert_id = f"{MANUAL_SOURCE}_{call.data[ATTR_ALERT_ID]}"
    if not _hub(call.hass).async_clear(alert_id):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_alert",
            translation_placeholders={"alert_id": call.data[ATTR_ALERT_ID]},
        )


async def _acknowledge(call: ServiceCall) -> None:
    hub = _hub(call.hass)
    hub.async_acknowledge(_find(hub, call.data[ATTR_ALERT_ID]))


async def _snooze(call: ServiceCall) -> None:
    hub = _hub(call.hass)
    duration: timedelta = call.data[ATTR_DURATION]
    hub.async_snooze(_find(hub, call.data[ATTR_ALERT_ID]), dt_util.utcnow() + duration)


async def _restore(call: ServiceCall) -> None:
    if not _hub(call.hass).async_restore(call.data[ATTR_ALERT_ID]):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_hidden",
            translation_placeholders={"alert_id": call.data[ATTR_ALERT_ID]},
        )


async def _get_alerts(call: ServiceCall) -> ServiceResponse:
    hub = _hub(call.hass)
    alerts: list[JsonValueType] = []
    for alert in hub.alerts(include_hidden=call.data[ATTR_INCLUDE_HIDDEN]):
        item: dict[str, Any] = alert.as_dict()
        item["hidden"] = hub.hidden_reason(alert)
        alerts.append(item)
    return {"alerts": alerts}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions (once, in async_setup)."""
    hass.services.async_register(DOMAIN, SERVICE_RAISE, _raise, schema=RAISE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_CLEAR, _clear, schema=CLEAR_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_ACKNOWLEDGE, _acknowledge, schema=ID_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SNOOZE, _snooze, schema=SNOOZE_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_RESTORE, _restore, schema=ID_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_GET_ALERTS, _get_alerts, schema=GET_SCHEMA, supports_response=SupportsResponse.ONLY
    )
