"""MeteoAlarm source: a coordinator per subentry, sharing one fetch per country."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
import hashlib
import logging
from typing import Any

from aiocap_alerts import (
    AlertFilter,
    AlertMatch,
    AwarenessLevel,
    AwarenessType,
    CapAlertsError,
    MeteoAlarmClient,
)
from aiocap_alerts.models import Alert

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COUNTRY,
    CONF_LOOKAHEAD,
    CONF_MIN_LEVEL,
    CONF_REGIONS,
    CONF_SENDERS,
    CONF_TEXT_TEMPLATE,
    CONF_TITLE_TEMPLATE,
    CONF_TYPES,
    CONF_USE_HOME,
    DEFAULT_BANNER_TEXT_LENGTH,
    DEFAULT_LOOKAHEAD,
    DOMAIN,
    METEOALARM_INTERVAL,
    UNAVAILABLE_ISSUE_AFTER,
    AlertCategory,
    AlertLevel,
)
from .hub import AlertHub
from .models import HubAlert
from .render import LEVELS, Labels, render_template, shorten

_LOGGER = logging.getLogger(__name__)

WATER_TYPES = {AwarenessType.FLOODING, AwarenessType.COASTAL_EVENT, AwarenessType.RAIN_FLOOD}
FEED_CACHE_SECONDS = 60


class FeedCache:
    """One request per country per minute, however many sources use that country."""

    def __init__(self, client: MeteoAlarmClient) -> None:
        self.client = client
        self._cache: dict[str, tuple[datetime, list[Alert]]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def async_get(self, country: str) -> list[Alert]:
        """Return the current alerts of a country."""
        async with self._locks.setdefault(country, asyncio.Lock()):
            now = dt_util.utcnow()
            cached = self._cache.get(country)
            if cached and (now - cached[0]).total_seconds() < FEED_CACHE_SECONDS:
                return cached[1]
            alerts = await self.client.fetch_country(country)
            self._cache[country] = (now, alerts)
            return alerts


@dataclass(frozen=True, slots=True)
class MeteoAlarmSettings:
    """A MeteoAlarm subentry's settings."""

    country: str
    use_home: bool
    regions: frozenset[str]
    senders: frozenset[str]
    types: frozenset[AwarenessType]
    min_level: AwarenessLevel
    lookahead_hours: float
    title_template: str | None
    text_template: str | None

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> MeteoAlarmSettings:
        """Read subentry data."""
        return cls(
            country=data[CONF_COUNTRY],
            use_home=bool(data.get(CONF_USE_HOME, True)),
            regions=frozenset(data.get(CONF_REGIONS) or ()),
            senders=frozenset(data.get(CONF_SENDERS) or ()),
            types=frozenset(AwarenessType[key.upper()] for key in data.get(CONF_TYPES) or ()),
            min_level=AwarenessLevel[str(data.get(CONF_MIN_LEVEL, AlertLevel.YELLOW)).upper()],
            lookahead_hours=float(data.get(CONF_LOOKAHEAD, DEFAULT_LOOKAHEAD)),
            title_template=data.get(CONF_TITLE_TEMPLATE) or None,
            text_template=data.get(CONF_TEXT_TEMPLATE) or None,
        )

    def alert_filter(self, hass: HomeAssistant) -> AlertFilter:
        """Build the library filter; the location is Home Assistant's home."""
        language = hass.config.language
        return AlertFilter(
            senders=self.senders,
            areas=self.regions,
            location=(hass.config.latitude, hass.config.longitude) if self.use_home else None,
            awareness_types=self.types,
            min_level=self.min_level,
            languages=(language, "en"),
            lookahead_seconds=self.lookahead_hours * 3600,
        )


def template_variables(match: AlertMatch, labels: Labels) -> dict[str, Any]:
    """Variables for the title and text templates."""
    info = match.info
    level = LEVELS.get(info.awareness_level or AwarenessLevel.YELLOW, AlertLevel.YELLOW)
    kind = info.awareness_type
    return {
        "level": str(level),
        "level_label": labels.level(level),
        "type": kind.key if kind else None,
        "type_label": labels.awareness_type(kind) if kind else info.event,
        "event": info.event,
        "headline": info.headline,
        "description": info.description,
        "instruction": info.instruction,
        "area": ", ".join(area.description for area in info.areas),
        "sender": info.sender_name or match.alert.sender,
        "onset": info.onset or info.effective,
        "expires": info.expires,
        "web": info.web,
    }


def _stable_key(match: AlertMatch) -> str:
    info = match.info
    parts = (
        match.alert.sender,
        info.awareness_type.key if info.awareness_type else info.event,
        *sorted(area.description for area in info.areas),
    )
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:12]


def to_hub_alerts(
    hass: HomeAssistant,
    subentry_id: str,
    source_name: str,
    settings: MeteoAlarmSettings,
    matches: list[AlertMatch],
    labels: Labels,
) -> list[HubAlert]:
    """Convert filter matches into hub alerts with readable text."""
    alerts: list[HubAlert] = []
    seen: dict[str, int] = {}
    for match in sorted(matches, key=lambda m: m.info.onset or m.alert.sent):
        info = match.info
        variables = template_variables(match, labels)
        key = _stable_key(match)
        seen[key] = seen.get(key, 0) + 1
        alert_id = f"meteoalarm_{subentry_id}_{key}" + (f"_{seen[key]}" if seen[key] > 1 else "")
        title = f"{variables['level_label']} - {variables['type_label']}"
        text = shorten(info.description or info.headline, DEFAULT_BANNER_TEXT_LENGTH * 2)
        try:
            title = render_template(hass, settings.title_template, variables) or title
            text = render_template(hass, settings.text_template, variables) or text
        except TemplateError as err:
            _LOGGER.warning("Template error in MeteoAlarm source %s: %s", source_name, err)
        kind = info.awareness_type
        alerts.append(
            HubAlert(
                alert_id=alert_id,
                source_id=subentry_id,
                source_name=source_name,
                level=LEVELS.get(info.awareness_level or AwarenessLevel.YELLOW, AlertLevel.YELLOW),
                category=AlertCategory.WATER if kind in WATER_TYPES else AlertCategory.WEATHER,
                title=title,
                text=text,
                url=info.web or None,
                onset=info.onset or info.effective,
                expires=info.expires,
                updated=match.alert.sent,
                extra={"sender": variables["sender"], "type": variables["type"], "area": variables["area"]},
            )
        )
    return alerts


class MeteoAlarmCoordinator(DataUpdateCoordinator[list[HubAlert]]):
    """Polls one country's feed for one subentry and hands the matches to the hub."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        subentry: ConfigSubentry,
        feeds: FeedCache,
        hub: AlertHub,
        labels: Labels,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {subentry.title}",
            update_interval=METEOALARM_INTERVAL,
        )
        self.subentry = subentry
        self.settings = MeteoAlarmSettings.from_data(subentry.data)
        self.feeds = feeds
        self.hub = hub
        self.labels = labels
        self.last_success: datetime | None = None
        self.failing_since: datetime | None = None
        self.raw_count = 0

    @property
    def issue_id(self) -> str:
        """Repair issue id for this source."""
        return f"source_unavailable_{self.subentry.subentry_id}"

    async def _async_update_data(self) -> list[HubAlert]:
        now = dt_util.utcnow()
        try:
            alerts = await self.feeds.async_get(self.settings.country)
        except CapAlertsError as err:
            self.failing_since = self.failing_since or now
            if now - self.failing_since >= UNAVAILABLE_ISSUE_AFTER:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    self.issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="source_unavailable",
                    translation_placeholders={"source": self.subentry.title, "error": str(err)},
                )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="feed_failed",
                translation_placeholders={"source": self.subentry.title, "error": str(err)},
            ) from err
        if self.failing_since is not None:
            ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)
        self.failing_since = None
        self.last_success = now
        self.raw_count = len(alerts)
        matches = self.settings.alert_filter(self.hass).apply(alerts, now)
        hub_alerts = to_hub_alerts(
            self.hass, self.subentry.subentry_id, self.subentry.title, self.settings, matches, self.labels
        )
        self.hub.async_set_source_alerts(self.subentry.subentry_id, hub_alerts)
        return hub_alerts

    def diagnostics(self) -> dict[str, Any]:
        """Diagnostics for this source."""
        return {
            "last_success": self.last_success.isoformat() if self.last_success else None,
            "failing_since": self.failing_since.isoformat() if self.failing_since else None,
            "messages_in_feed": self.raw_count,
            "matches": [alert.as_dict() for alert in self.data or []],
            "last_update_success": self.last_update_success,
        }
