"""Setup, entities and unload."""

from __future__ import annotations

from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory

from custom_components.alert_hub.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir

from .conftest import KNMI, NOW, POWER_SOURCE, RWS, entity_id, make_entry, setup, subentry_id


async def test_setup_banner_from_meteoalarm(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry(RWS, KNMI))
    assert entry.state is ConfigEntryState.LOADED
    # Two sources, one country: the feed is read once.
    assert fetch.call_count == 1
    assert hass.states.get("binary_sensor.alert_hub_alert_active").state == "on"
    assert hass.states.get("sensor.alert_hub_banner_title").state == "Code yellow - Flooding"
    assert hass.states.get("sensor.alert_hub_banner_text").state.startswith("Floodplains")
    assert hass.states.get("sensor.alert_hub_banner_level").state == "yellow"
    assert hass.states.get("sensor.alert_hub_active_alerts").state == "1"
    assert hass.states.get("binary_sensor.rijkswaterstaat_active").state == "on"
    assert hass.states.get("sensor.rijkswaterstaat_level").state == "yellow"
    assert hass.states.get("binary_sensor.knmi_active").state == "off"
    assert hass.states.get("sensor.knmi_level").state == "none"
    # Diagnostic last-update sensor is disabled by default.
    registry = er.async_get(hass)
    last_update = registry.async_get("sensor.knmi_last_update")
    assert last_update is not None
    assert last_update.disabled_by is er.RegistryEntryDisabler.INTEGRATION


async def test_dutch_labels(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    hass.config.language = "nl"
    entry = await setup(hass, make_entry(RWS))
    title = entity_id(hass, "sensor", f"{entry.entry_id}_banner_title")
    text = entity_id(hass, "sensor", f"{entry.entry_id}_banner_text")
    assert title == "sensor.alert_hub_bannertitel"
    assert hass.states.get(title).state == "Code geel - Hoogwater"
    assert hass.states.get(text).state == "Uiterwaarden en buitendijkse gebieden lopen onder."


async def test_devices(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry(RWS, POWER_SOURCE))
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert sorted(device.name or "" for device in devices) == ["Alert Hub", "Power outage", "Rijkswaterstaat"]
    # Removing a source removes its device.
    hass.config_entries.async_remove_subentry(entry, subentry_id(entry, "Power outage"))
    await hass.async_block_till_done()
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert sorted(device.name or "" for device in devices) == ["Alert Hub", "Rijkswaterstaat"]
    assert hass.states.get("binary_sensor.power_outage_active") is None


async def test_adding_source_reloads(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry())
    assert hass.states.get("sensor.alert_hub_banner_level").state == "none"
    hass.config_entries.async_add_subentry(entry, _subentry(RWS))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.alert_hub_banner_level").state == "yellow"


def _subentry(source: tuple[str, str, dict[str, object]]):  # type: ignore[no-untyped-def]
    from homeassistant.config_entries import ConfigSubentry

    kind, title, data = source
    return ConfigSubentry(data=data, subentry_type=kind, title=title, unique_id=None)  # type: ignore[arg-type]


async def test_unload(hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)
    entry = await setup(hass, make_entry(RWS, POWER_SOURCE))
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.states.get("sensor.alert_hub_banner_title").state == "unavailable"


async def test_orphan_issues_removed(hass: HomeAssistant, fetch: AsyncMock) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        "source_unavailable_gone",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="source_unavailable",
        translation_placeholders={"source": "x", "error": "y"},
    )
    await setup(hass, make_entry(RWS))
    assert ir.async_get(hass).async_get_issue(DOMAIN, "source_unavailable_gone") is None


async def test_subentry_data_typing() -> None:
    # ConfigSubentryData is a TypedDict; make sure our helper keeps using it.
    assert ConfigSubentryData.__required_keys__ >= {"data", "subentry_type", "title"}


async def test_remove_entry_deletes_store(hass: HomeAssistant, fetch: AsyncMock, hass_storage: dict) -> None:  # type: ignore[type-arg]
    entry = await setup(hass, make_entry())
    await hass.services.async_call(DOMAIN, "raise_alert", {"alert_id": "x", "title": "X"}, blocking=True)
    await entry.runtime_data.hub._store.async_save(entry.runtime_data.hub._data_to_store())
    assert f"alert_hub.{entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"alert_hub.{entry.entry_id}" not in hass_storage


async def test_source_added_during_setup(
    hass: HomeAssistant, fetch: AsyncMock, freezer: FrozenDateTimeFactory
) -> None:
    """A source added while the entry is still setting up is picked up by a second reload."""
    freezer.move_to(NOW)
    entry = make_entry(RWS)
    original = fetch.side_effect

    def add_during_fetch(self, country, include_superseded=False):  # type: ignore[no-untyped-def]
        if not any(sub.title == "Power outage" for sub in entry.subentries.values()):
            hass.config_entries.async_add_subentry(entry, _subentry(POWER_SOURCE))
        return original(self, country, include_superseded)

    fetch.side_effect = add_during_fetch
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("binary_sensor.power_outage_active") is not None
