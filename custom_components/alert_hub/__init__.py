"""The Alert Hub integration: one banner fed by many alert sources."""

from __future__ import annotations

import asyncio
from typing import Any

from aiocap_alerts import MeteoAlarmClient

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_BANNER_MIN_LEVEL,
    CONF_BANNER_TEXT_LENGTH,
    DEFAULT_BANNER_TEXT_LENGTH,
    DOMAIN,
    SUBENTRY_ENTITY,
    SUBENTRY_METEOALARM,
    AlertLevel,
)
from .data import AlertHubConfigEntry, AlertHubData
from .entity_source import EntitySource
from .hub import AlertHub
from .meteoalarm import FeedCache, MeteoAlarmCoordinator
from .render import Labels
from .services import async_setup_services

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


def _snapshot(entry: AlertHubConfigEntry) -> dict[str, Any]:
    return {
        subentry_id: (subentry.subentry_type, subentry.title, dict(subentry.data))
        for subentry_id, subentry in entry.subentries.items()
    } | {"": dict(entry.data)}


async def async_setup_entry(hass: HomeAssistant, entry: AlertHubConfigEntry) -> bool:
    """Set up the hub and its sources."""
    snapshot = _snapshot(entry)
    hub = AlertHub(hass, entry.entry_id, AlertLevel(entry.data.get(CONF_BANNER_MIN_LEVEL, AlertLevel.INFO)))
    await hub.async_load()
    data = AlertHubData(
        hub=hub,
        labels=await Labels.async_load(hass),
        feeds=FeedCache(MeteoAlarmClient(async_get_clientsession(hass))),
        banner_text_length=int(entry.data.get(CONF_BANNER_TEXT_LENGTH, DEFAULT_BANNER_TEXT_LENGTH)),
    )
    for subentry_id, subentry in entry.subentries.items():
        if subentry.subentry_type == SUBENTRY_METEOALARM:
            data.meteoalarm[subentry_id] = MeteoAlarmCoordinator(
                hass, entry, subentry, data.feeds, hub, data.labels
            )
        elif subentry.subentry_type == SUBENTRY_ENTITY:
            data.entity_sources[subentry_id] = EntitySource(hass, subentry, hub)
    entry.runtime_data = data

    # Sources are independent: a feed that is down makes only its own entities
    # unavailable (and raises a repair issue later); it does not block the others.
    await asyncio.gather(*(coordinator.async_refresh() for coordinator in data.meteoalarm.values()))
    for source in data.entity_sources.values():
        source.async_start()
    _remove_orphan_issues(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    if _snapshot(entry) != snapshot:
        # A source was added or changed while this setup ran (the update listener was not
        # registered yet), so the change would otherwise be missed until the next restart.
        hass.config_entries.async_schedule_reload(entry.entry_id)
    return True


async def _async_reload(hass: HomeAssistant, entry: AlertHubConfigEntry) -> None:
    """Reload when settings or sources change."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


def _remove_orphan_issues(hass: HomeAssistant, entry: AlertHubConfigEntry) -> None:
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if domain == DOMAIN and not any(issue_id.endswith(subentry_id) for subentry_id in entry.subentries):
            ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_unload_entry(hass: HomeAssistant, entry: AlertHubConfigEntry) -> bool:
    """Unload the entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for source in entry.runtime_data.entity_sources.values():
            source.async_stop()
        entry.runtime_data.hub.async_shutdown()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: AlertHubConfigEntry) -> None:
    """Delete the stored manual alerts, acknowledgements and snoozes."""
    await AlertHub(hass, entry.entry_id, AlertLevel.INFO).async_remove_store()
