"""Constants for the Alert Hub integration."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Final

DOMAIN: Final = "alert_hub"

SUBENTRY_METEOALARM: Final = "meteoalarm"
SUBENTRY_ENTITY: Final = "entity"

# Main entry options
CONF_BANNER_MIN_LEVEL: Final = "banner_min_level"
CONF_BANNER_TEXT_LENGTH: Final = "banner_text_length"
DEFAULT_BANNER_TEXT_LENGTH: Final = 110

# MeteoAlarm subentry
CONF_COUNTRY: Final = "country"
CONF_USE_HOME: Final = "use_home_location"
CONF_REGIONS: Final = "regions"
CONF_SENDERS: Final = "senders"
CONF_TYPES: Final = "awareness_types"
CONF_MIN_LEVEL: Final = "min_level"
CONF_LOOKAHEAD: Final = "lookahead_hours"
CONF_TITLE_TEMPLATE: Final = "title_template"
CONF_TEXT_TEMPLATE: Final = "text_template"
DEFAULT_LOOKAHEAD: Final = 12
# The Netherlands feed is ~37 MB (every Rijkswaterstaat re-issue is kept); warnings
# rarely change faster than this, so poll gently.
METEOALARM_INTERVAL: Final = timedelta(minutes=15)
# A feed that keeps failing for this long raises a repair issue.
UNAVAILABLE_ISSUE_AFTER: Final = timedelta(hours=1)

# Entity subentry
CONF_CONDITION: Final = "condition"
CONF_LEVEL: Final = "level"
CONF_CATEGORY: Final = "category"
CONF_ICON: Final = "icon"

# Actions
SERVICE_RAISE: Final = "raise_alert"
SERVICE_CLEAR: Final = "clear_alert"
SERVICE_ACKNOWLEDGE: Final = "acknowledge"
SERVICE_SNOOZE: Final = "snooze"
SERVICE_RESTORE: Final = "restore"
SERVICE_GET_ALERTS: Final = "get_alerts"
ATTR_ALERT_ID: Final = "alert_id"
ATTR_TITLE: Final = "title"
ATTR_TEXT: Final = "text"
ATTR_URL: Final = "url"
ATTR_DURATION: Final = "duration"
ATTR_EXPIRES: Final = "expires"
ATTR_INCLUDE_HIDDEN: Final = "include_hidden"

EVENT_RAISED: Final = "raised"
EVENT_CLEARED: Final = "cleared"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

MANUAL_SOURCE: Final = "manual"


class AlertLevel(StrEnum):
    """How important an alert is; ordered from low to high."""

    INFO = "info"
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"

    @property
    def rank(self) -> int:
        """Return the order: info 0 ... red 3."""
        return list(AlertLevel).index(self)


class AlertCategory(StrEnum):
    """What an alert is about."""

    WEATHER = "weather"
    WATER = "water"
    POWER = "power"
    SAFETY = "safety"
    SECURITY = "security"
    HEALTH = "health"
    TECHNICAL = "technical"
    TRAFFIC = "traffic"
    OTHER = "other"


LEVEL_ICONS: Final = {
    AlertLevel.INFO: "mdi:information",
    AlertLevel.YELLOW: "mdi:alert",
    AlertLevel.ORANGE: "mdi:alert",
    AlertLevel.RED: "mdi:alert-octagon",
}
