"""Actions, hub behaviour, persistence and diagnostics."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.alert_hub.const import DOMAIN
from custom_components.alert_hub.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from .conftest import NOW, POWER_SOURCE, RWS, make_entry, setup


async def _call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=service == "get_alerts"
    )


async def test_raise_and_clear(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    await setup(hass, make_entry(RWS))
    await _call(
        hass, "raise_alert", alert_id="freezer", title="Freezer open", text="Close it", level="orange"
    )
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Freezer open"
    assert hass.states.get("sensor.alert_hub_active_alerts").state == "2"
    response = await _call(hass, "get_alerts")
    assert next(alert["alert_id"] for alert in response["alerts"]) == "manual_freezer"
    await _call(hass, "clear_alert", alert_id="freezer")
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Code yellow - Flooding"
    with pytest.raises(ServiceValidationError, match="no alert"):
        await _call(hass, "clear_alert", alert_id="freezer")


async def test_expiry(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    await setup(hass, make_entry())
    await _call(hass, "raise_alert", alert_id="short", title="Short", duration={"minutes": 10})
    await _call(
        hass, "raise_alert", alert_id="timed", title="Timed", expires=(NOW + timedelta(hours=1)).isoformat()
    )
    assert hass.states.get("sensor.alert_hub_active_alerts").state == "2"
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alert_hub_active_alerts").state == "1"
    with pytest.raises(ServiceValidationError, match="past"):
        await _call(
            hass, "raise_alert", alert_id="old", title="Old", expires=(NOW - timedelta(hours=1)).isoformat()
        )


async def test_acknowledge_snooze_restore(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    await setup(hass, make_entry())
    await _call(hass, "raise_alert", alert_id="a", title="A")
    await _call(hass, "acknowledge", alert_id="manual_a")
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "off"
    response = await _call(hass, "get_alerts", include_hidden=True)
    assert response["alerts"][0]["hidden"] == "acknowledged"
    # A changed alert shows again.
    await _call(hass, "raise_alert", alert_id="a", title="A changed")
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "on"

    await _call(hass, "snooze", alert_id="manual_a", duration={"minutes": 30})
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "off"
    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "on"

    await _call(hass, "acknowledge", alert_id="manual_a")
    await _call(hass, "restore", alert_id="manual_a")
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "on"
    with pytest.raises(ServiceValidationError, match="not acknowledged"):
        await _call(hass, "restore", alert_id="manual_a")
    with pytest.raises(ServiceValidationError, match="no alert"):
        await _call(hass, "acknowledge", alert_id="nope")


async def test_min_level(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    await setup(hass, make_entry(RWS, banner_min_level="orange"))
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "off"
    response = await _call(hass, "get_alerts", include_hidden=True)
    assert response["alerts"][0]["hidden"] == "below_minimum"


async def test_persistence(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry())
    await _call(
        hass, "raise_alert", alert_id="keep", title="Keep me", url="https://example.org", icon="mdi:fridge"
    )
    await _call(hass, "raise_alert", alert_id="snoozed", title="Snoozed")
    await _call(hass, "snooze", alert_id="manual_snoozed", duration={"hours": 1})
    freezer.tick(timedelta(seconds=5))  # let the delayed save run
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    response = await _call(hass, "get_alerts", include_hidden=True)
    by_id = {alert["alert_id"]: alert for alert in response["alerts"]}
    assert by_id["manual_keep"]["url"] == "https://example.org"
    assert by_id["manual_keep"]["icon"] == "mdi:fridge"
    assert by_id["manual_snoozed"]["hidden"] == "snoozed"


async def test_not_loaded(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry())
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError, match="not set up"):
        await _call(hass, "raise_alert", alert_id="x", title="X")


async def test_diagnostics(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry(RWS, POWER_SOURCE))
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    sources = list(diagnostics["sources"].values())
    assert {source["type"] for source in sources} == {"meteoalarm", "entity"}
    assert diagnostics["alerts"][0]["title"] == "Code yellow - Flooding"


async def test_stale_acknowledgements_forgotten(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry())
    await _call(hass, "raise_alert", alert_id="gone", title="Gone")
    await _call(hass, "acknowledge", alert_id="manual_gone")
    await _call(hass, "clear_alert", alert_id="gone")
    hub = entry.runtime_data.hub
    assert "manual_gone" in hub._acknowledged
    freezer.tick(timedelta(days=31))
    await _call(hass, "raise_alert", alert_id="other", title="Other")
    assert "manual_gone" not in hub._acknowledged


async def test_last_update_sensor(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    from homeassistant.helpers import entity_registry as er

    freezer.move_to(NOW)
    entry = make_entry(RWS)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    sub = next(iter(entry.subentries))
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{sub}_last_update",
        config_entry=entry,
        config_subentry_id=sub,
        suggested_object_id="rws_last_update",
        disabled_by=None,
    )
    await setup(hass, entry)
    assert hass.states.get("sensor.rws_last_update").state == NOW.isoformat()
