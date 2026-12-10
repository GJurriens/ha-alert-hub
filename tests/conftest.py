"""Fixtures for Alert Hub tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from aiocap_alerts import current_alerts, parse_meteoalarm_feed
from aiocap_alerts.models import Alert
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alert_hub.const import (
    CONF_BANNER_MIN_LEVEL,
    CONF_BANNER_TEXT_LENGTH,
    CONF_CATEGORY,
    CONF_CONDITION,
    CONF_COUNTRY,
    CONF_ICON,
    CONF_LEVEL,
    CONF_LOOKAHEAD,
    CONF_MIN_LEVEL,
    CONF_REGIONS,
    CONF_SENDERS,
    CONF_TEXT_TEMPLATE,
    CONF_TITLE_TEMPLATE,
    CONF_TYPES,
    CONF_USE_HOME,
    DOMAIN,
    SUBENTRY_ENTITY,
    SUBENTRY_METEOALARM,
)
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant

FIXTURES = Path(__file__).parent / "fixtures"
# 2026-12-10 16:30 UTC: the Rijkswaterstaat Gelderland warnings are in force.
NOW = datetime(2026, 12, 10, 16, 30, tzinfo=UTC)
ARNHEM = (51.985, 5.899)


def feed_alerts() -> list[Alert]:
    """Current alerts of the recorded Dutch feed."""
    document = json.loads((FIXTURES / "feeds-netherlands.json").read_text(encoding="utf-8"))
    return current_alerts(parse_meteoalarm_feed(document))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> Generator[None]:
    """Load custom_components."""
    return


@pytest.fixture(autouse=True)
async def home(hass: HomeAssistant) -> None:
    """Home in Arnhem, English."""
    await hass.config.async_update(latitude=ARNHEM[0], longitude=ARNHEM[1], country="NL")
    hass.config.language = "en"


@pytest.fixture
def fetch() -> Generator[AsyncMock]:
    """Patch the MeteoAlarm client everywhere."""
    with patch("aiocap_alerts.MeteoAlarmClient.fetch_country", autospec=True) as mock:
        mock.side_effect = lambda self, country, include_superseded=False: feed_alerts()
        yield mock


RWS_GELDERLAND: dict[str, Any] = {
    CONF_COUNTRY: "NL",
    CONF_USE_HOME: False,
    CONF_REGIONS: ["NL014"],
    CONF_SENDERS: [],
    CONF_TYPES: ["flooding"],
    CONF_MIN_LEVEL: "yellow",
    CONF_LOOKAHEAD: 12.0,
    CONF_TITLE_TEMPLATE: None,
    CONF_TEXT_TEMPLATE: None,
}
KNMI_HOME: dict[str, Any] = {
    **RWS_GELDERLAND,
    CONF_USE_HOME: True,
    CONF_REGIONS: [],
    CONF_SENDERS: ["noreply@knmi.nl"],
    CONF_TYPES: [],
}
POWER: dict[str, Any] = {
    CONF_CONDITION: "{{ is_state('input_boolean.grid_down', 'on') }}",
    CONF_LEVEL: "red",
    CONF_CATEGORY: "power",
    CONF_TITLE_TEMPLATE: "Power outage",
    CONF_TEXT_TEMPLATE: "Running on battery ({{ states('sensor.soc') }}%)",
    CONF_ICON: "mdi:transmission-tower-off",
}


def make_entry(*subentries: tuple[str, str, dict[str, Any]], **data: Any) -> MockConfigEntry:
    """A hub entry with subentries (type, title, data)."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Alert Hub",
        data={CONF_BANNER_MIN_LEVEL: "info", CONF_BANNER_TEXT_LENGTH: 110, **data},
        subentries_data=[
            ConfigSubentryData(data=sub_data, subentry_type=kind, title=title, unique_id=None)
            for kind, title, sub_data in subentries
        ],
    )


RWS = (SUBENTRY_METEOALARM, "Rijkswaterstaat", RWS_GELDERLAND)
KNMI = (SUBENTRY_METEOALARM, "KNMI", KNMI_HOME)
POWER_SOURCE = (SUBENTRY_ENTITY, "Power outage", POWER)


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    """Add and set up an entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def subentry_id(entry: MockConfigEntry, title: str) -> str:
    """Find a subentry by title."""
    return next(sid for sid, sub in entry.subentries.items() if sub.title == title)


def entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    """Entity id from a unique id (entity ids depend on the language)."""
    from homeassistant.helpers import entity_registry as er

    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found is not None, unique_id
    return found
