"""MeteoAlarm and entity sources: failures, repairs, templates, events."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

from aiocap_alerts import CapConnectionError
from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed

from custom_components.alert_hub.const import (
    CONF_TEXT_TEMPLATE,
    CONF_TITLE_TEMPLATE,
    DOMAIN,
    SUBENTRY_METEOALARM,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .conftest import KNMI_HOME, NOW, POWER_SOURCE, RWS, RWS_GELDERLAND, make_entry, setup, subentry_id


async def test_feed_failure_repair(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry(RWS))
    sub = subentry_id(entry, "Rijkswaterstaat")
    fetch.side_effect = CapConnectionError("down")
    for _ in range(14):  # 70 minutes of failing polls
        freezer.tick(timedelta(minutes=5))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.rijkswaterstaat_active").state == "unavailable"
    # The last known warning stays on the banner while the feed is down (until it expires).
    assert hass.states.get("sensor.alert_hub_banner_level").state in ("yellow", "none")
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"source_unavailable_{sub}")
    assert issue is not None
    assert issue.translation_placeholders == {"source": "Rijkswaterstaat", "error": "down"}

    fetch.side_effect = None
    fetch.return_value = []
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.rijkswaterstaat_active").state == "off"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"source_unavailable_{sub}") is None
    assert hass.states.get("sensor.rijkswaterstaat_last_update") is None  # disabled by default


async def test_location_and_lookahead(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    # KNMI fog warning of 7 December covered Arnhem from 22:00 the evening before.
    freezer.move_to(NOW.replace(day=6, hour=20))
    await setup(hass, make_entry((SUBENTRY_METEOALARM, "KNMI", {**KNMI_HOME, "lookahead_hours": 3})))
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Code yellow - Fog"
    assert hass.states.get("sensor.knmi_level").state == "yellow"


async def test_templates(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    data = {
        **RWS_GELDERLAND,
        CONF_TITLE_TEMPLATE: "{{ sender }}: {{ type_label | lower }} ({{ level }})",
        CONF_TEXT_TEMPLATE: "{{ area }}",
    }
    await setup(hass, make_entry((SUBENTRY_METEOALARM, "RWS", data)))
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Rijkswaterstaat: flooding (yellow)"
    assert hass.states.get("sensor.alert_hub_banner_text").state == "Gelderland"


async def test_broken_template_falls_back(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    data = {**RWS_GELDERLAND, CONF_TITLE_TEMPLATE: "{{ 1 / 0 }}"}
    await setup(hass, make_entry((SUBENTRY_METEOALARM, "RWS", data)))
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Code yellow - Flooding"


async def test_entity_source(hass: HomeAssistant, fetch: AsyncMock) -> None:
    hass.states.async_set("input_boolean.grid_down", "off")
    hass.states.async_set("sensor.soc", "80")
    await setup(hass, make_entry(POWER_SOURCE))
    events = async_capture_events(hass, "state_changed")
    assert hass.states.get("binary_sensor.power_outage_active").state == "off"
    assert hass.states.get("sensor.alert_hub_banner_level").state == "none"

    hass.states.async_set("input_boolean.grid_down", "on")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.power_outage_active").state == "on"
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Power outage"
    assert hass.states.get("sensor.alert_hub_banner_text").state == "Running on battery (80%)"
    assert hass.states.get("sensor.alert_hub_banner_level").state == "red"
    event_state = hass.states.get("event.alert_hub_alerts")
    assert event_state.attributes["event_type"] == "raised"
    assert event_state.attributes["title"] == "Power outage"

    hass.states.async_set("sensor.soc", "79")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alert_hub_banner_text").state == "Running on battery (79%)"

    hass.states.async_set("input_boolean.grid_down", "off")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "off"
    assert hass.states.get("event.alert_hub_alerts").attributes["event_type"] == "cleared"
    assert events


async def test_entity_source_template_error(hass: HomeAssistant, fetch: AsyncMock) -> None:
    source = (
        POWER_SOURCE[0],
        "Broken",
        {**POWER_SOURCE[2], "condition": "{{ states('sensor.x') | int > 1 }}"},
    )
    hass.states.async_set("sensor.x", "abc")
    entry = await setup(hass, make_entry(source))
    sub = subentry_id(entry, "Broken")
    assert hass.states.get("binary_sensor.broken_active").state == "unavailable"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"template_error_{sub}") is not None
    hass.states.async_set("sensor.x", "5")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.broken_active").state == "on"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"template_error_{sub}") is None


async def test_entity_source_empty_title_uses_name(hass: HomeAssistant, fetch: AsyncMock) -> None:
    source = (
        POWER_SOURCE[0],
        "Freezer",
        {**POWER_SOURCE[2], CONF_TITLE_TEMPLATE: "{{ '' }}", "condition": "{{ true }}"},
    )
    await setup(hass, make_entry(source))
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Freezer"
