"""The hub: collects alerts from all sources and decides what is shown."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
import logging
from typing import Any, TypedDict

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    EVENT_CLEARED,
    EVENT_RAISED,
    MANUAL_SOURCE,
    STORAGE_KEY,
    STORAGE_VERSION,
    AlertCategory,
    AlertLevel,
)
from .models import HubAlert

_LOGGER = logging.getLogger(__name__)

type EventListener = Callable[[str, HubAlert], None]


# An acknowledgement of an alert that is gone is forgotten after this long. Not at once:
# at startup the sources report one by one, so an alert can be missing for a moment.
ACK_RETENTION = timedelta(days=30)


class StoredAck(TypedDict):
    """An acknowledgement: what the alert looked like, and when."""

    fingerprint: str
    at: str


class StoredData(TypedDict):
    """What the hub persists between restarts."""

    manual: list[dict[str, Any]]
    acknowledged: dict[str, StoredAck]
    snoozed: dict[str, str]


def _alert_from_dict(data: dict[str, Any]) -> HubAlert | None:
    try:
        return HubAlert(
            alert_id=data["alert_id"],
            source_id=MANUAL_SOURCE,
            source_name=data.get("source") or "",
            level=AlertLevel(data["level"]),
            category=AlertCategory(data.get("category", AlertCategory.OTHER)),
            title=data["title"],
            text=data.get("text") or "",
            icon=data.get("icon"),
            url=data.get("url"),
            onset=dt_util.parse_datetime(data["onset"]) if data.get("onset") else None,
            expires=dt_util.parse_datetime(data["expires"]) if data.get("expires") else None,
            updated=dt_util.parse_datetime(data["updated"]) if data.get("updated") else None,
        )
    except (KeyError, ValueError, TypeError):
        _LOGGER.warning("Dropping stored manual alert that cannot be read: %s", data)
        return None


class AlertHub:
    """Holds the alerts of every source, the acknowledgements and the snoozes."""

    def __init__(self, hass: HomeAssistant, entry_id: str, min_level: AlertLevel) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.min_level = min_level
        self._store: Store[StoredData] = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}.{entry_id}")
        self._sources: dict[str, list[HubAlert]] = {}
        self._manual: dict[str, HubAlert] = {}
        self._acknowledged: dict[str, StoredAck] = {}
        self._snoozed: dict[str, datetime] = {}
        self._listeners: list[CALLBACK_TYPE] = []
        self._event_listeners: list[EventListener] = []
        self._shown: dict[str, HubAlert] = {}
        self._timer: CALLBACK_TYPE | None = None
        self._loaded = False

    # -- persistence -------------------------------------------------------------------

    async def async_load(self) -> None:
        """Load manual alerts, acknowledgements and snoozes."""
        data = await self._store.async_load()
        if data:
            for raw in data.get("manual", []):
                if (alert := _alert_from_dict(raw)) is not None:
                    self._manual[alert.alert_id] = alert
            self._acknowledged = dict(data.get("acknowledged", {}))
            for alert_id, until in data.get("snoozed", {}).items():
                if (parsed := dt_util.parse_datetime(until)) is not None:
                    self._snoozed[alert_id] = parsed
        self._loaded = True
        self._shown = {alert.alert_id: alert for alert in self.alerts()}

    async def async_remove_store(self) -> None:
        """Delete the stored data (when the entry is removed)."""
        await self._store.async_remove()

    def _data_to_store(self) -> StoredData:
        return {
            "manual": [alert.as_dict() for alert in self._manual.values()],
            "acknowledged": dict(self._acknowledged),
            "snoozed": {alert_id: until.isoformat() for alert_id, until in self._snoozed.items()},
        }

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._data_to_store, 1)

    @callback
    def async_shutdown(self) -> None:
        """Cancel the timer (on unload)."""
        if self._timer:
            self._timer()
            self._timer = None

    # -- listeners ---------------------------------------------------------------------

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` whenever the alerts change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_add_event_listener(self, listener: EventListener) -> CALLBACK_TYPE:
        """Call ``listener(event_type, alert)`` when an alert appears on or leaves the banner."""
        self._event_listeners.append(listener)
        return lambda: self._event_listeners.remove(listener)

    @callback
    def _changed(self) -> None:
        now = dt_util.utcnow()
        self._prune(now)
        shown = {alert.alert_id: alert for alert in self.alerts()}
        if self._loaded:
            for alert_id, alert in shown.items():
                previous = self._shown.get(alert_id)
                if previous is None or previous.fingerprint != alert.fingerprint:
                    for event_listener in list(self._event_listeners):
                        event_listener(EVENT_RAISED, alert)
            for alert_id, alert in self._shown.items():
                if alert_id not in shown:
                    for event_listener in list(self._event_listeners):
                        event_listener(EVENT_CLEARED, alert)
        self._shown = shown
        self._schedule(now)
        for listener in list(self._listeners):
            listener()

    def _prune(self, now: datetime) -> None:
        expired = [alert_id for alert_id, alert in self._manual.items() if not alert.is_active(now)]
        ended = [alert_id for alert_id, until in self._snoozed.items() if until <= now]
        for alert_id in expired:
            del self._manual[alert_id]
        for alert_id in ended:
            del self._snoozed[alert_id]
        known = {alert.alert_id for alert in self._all()}
        stale_acks = [
            alert_id
            for alert_id, ack in self._acknowledged.items()
            if alert_id not in known
            and (at := dt_util.parse_datetime(ack["at"])) is not None
            and now - at > ACK_RETENTION
        ]
        for alert_id in stale_acks:
            del self._acknowledged[alert_id]
        if expired or ended or stale_acks:
            self._save()

    def _schedule(self, now: datetime) -> None:
        """Wake up at the next expiry or snooze end."""
        if self._timer:
            self._timer()
            self._timer = None
        moments = [alert.expires for alert in self._all() if alert.expires and alert.expires > now]
        moments += [until for until in self._snoozed.values() if until > now]
        if moments:
            self._timer = async_track_point_in_utc_time(self.hass, self._wake, min(moments))

    @callback
    def _wake(self, _now: datetime) -> None:
        self._timer = None
        self._changed()

    # -- sources -----------------------------------------------------------------------

    @callback
    def async_set_source_alerts(self, source_id: str, alerts: Iterable[HubAlert]) -> None:
        """Replace the alerts of one source."""
        self._sources[source_id] = list(alerts)
        self._changed()

    @callback
    def async_remove_source(self, source_id: str) -> None:
        """Forget a source (when it is unloaded)."""
        if self._sources.pop(source_id, None) is not None:
            self._changed()

    @callback
    def async_raise(self, alert: HubAlert) -> None:
        """Add or replace a manual alert."""
        self._manual[alert.alert_id] = alert
        self._save()
        self._changed()

    @callback
    def async_clear(self, alert_id: str) -> bool:
        """Remove a manual alert; returns False if there was none."""
        if self._manual.pop(alert_id, None) is None:
            return False
        self._save()
        self._changed()
        return True

    # -- hiding ------------------------------------------------------------------------

    def find(self, alert_id: str) -> HubAlert | None:
        """Return the current alert with this id."""
        return next((alert for alert in self._all() if alert.alert_id == alert_id), None)

    @callback
    def async_acknowledge(self, alert: HubAlert) -> None:
        """Hide ``alert`` until its level, title or text changes."""
        self._acknowledged[alert.alert_id] = {
            "fingerprint": alert.fingerprint,
            "at": dt_util.utcnow().isoformat(),
        }
        self._save()
        self._changed()

    @callback
    def async_snooze(self, alert: HubAlert, until: datetime) -> None:
        """Hide ``alert`` until ``until``."""
        self._snoozed[alert.alert_id] = until
        self._save()
        self._changed()

    @callback
    def async_restore(self, alert_id: str) -> bool:
        """Undo acknowledge and snooze; returns False if the alert was not hidden."""
        found = self._acknowledged.pop(alert_id, None) is not None
        found = self._snoozed.pop(alert_id, None) is not None or found
        if found:
            self._save()
            self._changed()
        return found

    # -- queries -----------------------------------------------------------------------

    def _all(self) -> list[HubAlert]:
        alerts = [alert for alerts in self._sources.values() for alert in alerts]
        alerts.extend(self._manual.values())
        return alerts

    def hidden_reason(self, alert: HubAlert, now: datetime | None = None) -> str | None:
        """Return why an alert is not shown: acknowledged, snoozed, below_minimum or None."""
        now = now or dt_util.utcnow()
        ack = self._acknowledged.get(alert.alert_id)
        if ack is not None and ack["fingerprint"] == alert.fingerprint:
            return "acknowledged"
        if (until := self._snoozed.get(alert.alert_id)) is not None and until > now:
            return "snoozed"
        if alert.level.rank < self.min_level.rank:
            return "below_minimum"
        return None

    def alerts(self, *, include_hidden: bool = False) -> list[HubAlert]:
        """Return the active alerts, most important first, then most recent."""
        now = dt_util.utcnow()
        result = [
            alert
            for alert in self._all()
            if alert.is_active(now) and (include_hidden or self.hidden_reason(alert, now) is None)
        ]
        result.sort(
            key=lambda alert: (
                -alert.level.rank,
                -(alert.updated or alert.onset or dt_util.utc_from_timestamp(0)).timestamp(),
                alert.alert_id,
            )
        )
        return result

    @property
    def top(self) -> HubAlert | None:
        """The alert for the banner."""
        alerts = self.alerts()
        return alerts[0] if alerts else None
