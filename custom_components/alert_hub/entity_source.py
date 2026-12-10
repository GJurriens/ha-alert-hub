"""Entity source: an alert while a template condition is true."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    EventStateChangedData,
    TrackTemplate,
    TrackTemplateResult,
    TrackTemplateResultInfo,
    async_track_template_result,
)
from homeassistant.helpers.template import Template, result_as_boolean
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CATEGORY,
    CONF_CONDITION,
    CONF_ICON,
    CONF_LEVEL,
    CONF_TEXT_TEMPLATE,
    CONF_TITLE_TEMPLATE,
    DOMAIN,
    AlertCategory,
    AlertLevel,
)
from .hub import AlertHub
from .models import HubAlert

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EntitySourceSettings:
    """An entity subentry's settings."""

    condition: str
    level: AlertLevel
    category: AlertCategory
    title: str
    text: str
    icon: str | None

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> EntitySourceSettings:
        """Read subentry data."""
        return cls(
            condition=data[CONF_CONDITION],
            level=AlertLevel(data.get(CONF_LEVEL, AlertLevel.YELLOW)),
            category=AlertCategory(data.get(CONF_CATEGORY, AlertCategory.OTHER)),
            title=data[CONF_TITLE_TEMPLATE],
            text=data.get(CONF_TEXT_TEMPLATE) or "",
            icon=data.get(CONF_ICON) or None,
        )


class EntitySource:
    """Watches a condition template and keeps one alert in the hub while it is true."""

    def __init__(self, hass: HomeAssistant, subentry: ConfigSubentry, hub: AlertHub) -> None:
        self.hass = hass
        self.subentry = subentry
        self.hub = hub
        self.settings = EntitySourceSettings.from_data(subentry.data)
        self.active = False
        self.error: str | None = None
        self.since: datetime | None = None
        self._templates = {
            "condition": Template(self.settings.condition, hass),
            "title": Template(self.settings.title, hass),
            "text": Template(self.settings.text, hass),
        }
        self._results: dict[str, Any] = {}
        self._info: TrackTemplateResultInfo | None = None
        self._listeners: list[CALLBACK_TYPE] = []

    @property
    def alert_id(self) -> str:
        """The id of this source's alert."""
        return f"entity_{self.subentry.subentry_id}"

    @property
    def issue_id(self) -> str:
        """Repair issue id for a broken template."""
        return f"template_error_{self.subentry.subentry_id}"

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` when the state of this source changes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def async_start(self) -> None:
        """Start tracking the templates."""
        self._info = async_track_template_result(
            self.hass,
            [TrackTemplate(template, None) for template in self._templates.values()],
            self._handle,
        )
        self._info.async_refresh()

    @callback
    def async_stop(self) -> None:
        """Stop tracking and remove the alert."""
        if self._info is not None:
            self._info.async_remove()
            self._info = None
        self.hub.async_remove_source(self.subentry.subentry_id)

    @callback
    def _handle(self, event: Event[EventStateChangedData] | None, updates: list[TrackTemplateResult]) -> None:
        by_template = {id(template): name for name, template in self._templates.items()}
        errors = []
        for update in updates:
            name = by_template[id(update.template)]
            if isinstance(update.result, TemplateError):
                errors.append(f"{name}: {update.result}")
                self._results.pop(name, None)
            else:
                self._results[name] = update.result
        self._set_error("; ".join(errors) if errors else None)
        self._evaluate()

    def _set_error(self, error: str | None) -> None:
        if error == self.error:
            return
        self.error = error
        if error:
            _LOGGER.warning("Template error in alert source %s: %s", self.subentry.title, error)
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                self.issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="template_error",
                translation_placeholders={"source": self.subentry.title, "error": error},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, self.issue_id)

    def _evaluate(self) -> None:
        active = "condition" in self._results and result_as_boolean(self._results["condition"])
        if active and not self.active:
            self.since = dt_util.utcnow()
        self.active = active
        if active:
            title = str(self._results.get("title") or self.subentry.title).strip()
            text = str(self._results.get("text") or "").strip()
            alert = HubAlert(
                alert_id=self.alert_id,
                source_id=self.subentry.subentry_id,
                source_name=self.subentry.title,
                level=self.settings.level,
                category=self.settings.category,
                title=title,
                text=text,
                icon=self.settings.icon,
                onset=self.since,
                updated=self.since,
            )
            self.hub.async_set_source_alerts(self.subentry.subentry_id, [alert])
        else:
            self.since = None
            self.hub.async_set_source_alerts(self.subentry.subentry_id, [])
        for listener in list(self._listeners):
            listener()

    def diagnostics(self) -> dict[str, Any]:
        """Diagnostics for this source."""
        return {
            "active": self.active,
            "since": self.since.isoformat() if self.since else None,
            "error": self.error,
        }
