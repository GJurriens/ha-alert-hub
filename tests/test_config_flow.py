"""Config flow and subentry flows."""

from __future__ import annotations

from unittest.mock import AsyncMock

from aiocap_alerts import CapConnectionError
import pytest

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
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from .conftest import POWER, POWER_SOURCE, RWS, make_entry, setup, subentry_id

HUB_INPUT = {CONF_BANNER_MIN_LEVEL: "yellow", CONF_BANNER_TEXT_LENGTH: 90}


async def test_user_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], HUB_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_BANNER_MIN_LEVEL: "yellow", CONF_BANNER_TEXT_LENGTH: 90}


async def test_single_instance(hass: HomeAssistant, fetch: AsyncMock) -> None:
    await setup(hass, make_entry())
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_reconfigure_hub(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry())
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], HUB_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_BANNER_MIN_LEVEL] == "yellow"
    assert entry.runtime_data.hub.min_level == "yellow"


FILTERS = {
    "name": "KNMI",
    CONF_USE_HOME: True,
    CONF_REGIONS: [],
    CONF_SENDERS: [" noreply@knmi.nl "],
    CONF_TYPES: ["wind", "fog"],
    CONF_MIN_LEVEL: "orange",
    CONF_LOOKAHEAD: 24,
    "templates": {CONF_TITLE_TEMPLATE: "{{ type_label }}"},
}


async def test_meteoalarm_subentry(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry())
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_METEOALARM), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_COUNTRY: "NL"})
    assert result["step_id"] == "filters"
    # Suggestions come from the feed.
    schema = result["data_schema"].schema
    regions = next(key for key in schema if key == CONF_REGIONS)
    options = schema[regions].config["options"]
    assert {"value": "NL014", "label": "Gelderland (NL014)"} in options

    with pytest.raises(InvalidData):
        await hass.config_entries.subentries.async_configure(
            result["flow_id"], {**FILTERS, "templates": {CONF_TEXT_TEMPLATE: "{{ broken"}}
        )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**FILTERS, CONF_USE_HOME: False}
    )
    assert result["errors"] == {"base": "no_location"}

    result = await hass.config_entries.subentries.async_configure(result["flow_id"], FILTERS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "KNMI"
    assert result["data"] == {
        CONF_COUNTRY: "NL",
        CONF_USE_HOME: True,
        CONF_REGIONS: [],
        CONF_SENDERS: ["noreply@knmi.nl"],
        CONF_TYPES: ["wind", "fog"],
        CONF_MIN_LEVEL: "orange",
        CONF_LOOKAHEAD: 24.0,
        CONF_TITLE_TEMPLATE: "{{ type_label }}",
        CONF_TEXT_TEMPLATE: None,
    }


async def test_meteoalarm_cannot_connect(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry())
    fetch.side_effect = CapConnectionError("down")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_METEOALARM), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {CONF_COUNTRY: "NL"})
    assert result["errors"] == {"base": "cannot_connect"}


async def test_meteoalarm_reconfigure(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry(RWS))
    sub = subentry_id(entry, "Rijkswaterstaat")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_METEOALARM), context={"source": SOURCE_RECONFIGURE, "subentry_id": sub}
    )
    assert result["step_id"] == "reconfigure"
    changes = {key: value for key, value in FILTERS.items() if key != "name"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**changes, CONF_USE_HOME: False, CONF_REGIONS: []}
    )
    assert result["errors"] == {"base": "no_location"}
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**changes, CONF_REGIONS: ["NL014 "]}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries[sub].data[CONF_MIN_LEVEL] == "orange"
    assert entry.subentries[sub].data[CONF_REGIONS] == ["NL014"]


async def test_meteoalarm_reconfigure_offline(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry(RWS))
    fetch.side_effect = CapConnectionError("down")
    sub = subentry_id(entry, "Rijkswaterstaat")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_METEOALARM), context={"source": SOURCE_RECONFIGURE, "subentry_id": sub}
    )
    assert result["type"] is FlowResultType.FORM  # works without suggestions


ENTITY_INPUT = {"name": "Power outage", **POWER}


async def test_entity_subentry(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry())
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ENTITY), context={"source": SOURCE_USER}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.subentries.async_configure(
            result["flow_id"], {**ENTITY_INPUT, CONF_CONDITION: "{% if %}"}
        )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], ENTITY_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Power outage"
    assert result["data"] == POWER


async def test_entity_reconfigure(hass: HomeAssistant, fetch: AsyncMock) -> None:
    entry = await setup(hass, make_entry(POWER_SOURCE))
    sub = subentry_id(entry, "Power outage")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ENTITY), context={"source": SOURCE_RECONFIGURE, "subentry_id": sub}
    )
    changed = {**POWER, CONF_LEVEL: "orange", CONF_CATEGORY: "safety", CONF_TEXT_TEMPLATE: "", CONF_ICON: ""}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], changed)
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.subentries[sub].data[CONF_LEVEL] == "orange"
    assert entry.subentries[sub].data[CONF_ICON] is None
