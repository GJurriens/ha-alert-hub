"""Config flow: the hub, and subentries for each alert source."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from aiocap_alerts import COUNTRIES, AwarenessType, CapAlertsError, MeteoAlarmClient
from aiocap_alerts.models import Alert
import probatio as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    IconSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
)

from .const import (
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
    DEFAULT_BANNER_TEXT_LENGTH,
    DEFAULT_LOOKAHEAD,
    DOMAIN,
    SUBENTRY_ENTITY,
    SUBENTRY_METEOALARM,
    AlertCategory,
    AlertLevel,
)

_LOGGER = logging.getLogger(__name__)

CONF_NAME = "name"
CONF_TEMPLATES = "templates"


def _select(options: list[str], key: str, *, multiple: bool = False, dropdown: bool = True) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options,
            translation_key=key,
            multiple=multiple,
            mode=SelectSelectorMode.DROPDOWN if dropdown else SelectSelectorMode.LIST,
        )
    )


def _hub_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_BANNER_MIN_LEVEL, default=defaults.get(CONF_BANNER_MIN_LEVEL, AlertLevel.INFO)
            ): _select([str(level) for level in AlertLevel], "level"),
            vol.Required(
                CONF_BANNER_TEXT_LENGTH,
                default=defaults.get(CONF_BANNER_TEXT_LENGTH, DEFAULT_BANNER_TEXT_LENGTH),
            ): NumberSelector(NumberSelectorConfig(min=40, max=255, step=1, mode=NumberSelectorMode.BOX)),
        }
    )


def _hub_data(user_input: Mapping[str, Any]) -> dict[str, Any]:
    return {
        CONF_BANNER_MIN_LEVEL: user_input[CONF_BANNER_MIN_LEVEL],
        CONF_BANNER_TEXT_LENGTH: int(user_input[CONF_BANNER_TEXT_LENGTH]),
    }


class AlertHubConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the hub; sources are added as subentries."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the source types."""
        return {SUBENTRY_METEOALARM: MeteoAlarmSubentryFlow, SUBENTRY_ENTITY: EntitySubentryFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Create the hub."""
        if user_input is not None:
            return self.async_create_entry(title="Alert Hub", data=_hub_data(user_input))
        return self.async_show_form(step_id="user", data_schema=_hub_schema({}))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the banner settings."""
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_and_abort(entry, data=_hub_data(user_input))
        return self.async_show_form(step_id="reconfigure", data_schema=_hub_schema(entry.data))


# -- MeteoAlarm ---------------------------------------------------------------------------


def _feed_options(
    alerts: list[Alert], language: str
) -> tuple[list[SelectOptionDict], list[SelectOptionDict]]:
    """Regions (EMMA_ID) and senders seen in the feed, for suggestions."""
    regions: dict[str, str] = {}
    senders: dict[str, str] = {}
    for alert in alerts:
        info = alert.info_for([language, "en"])
        if info is None:
            continue
        if alert.sender:
            senders.setdefault(alert.sender, info.sender_name or alert.sender)
        for area in info.areas:
            if area.emma_id:
                regions.setdefault(area.emma_id, f"{area.description} ({area.emma_id})")
    return (
        [
            SelectOptionDict(value=code, label=label)
            for code, label in sorted(regions.items(), key=lambda i: i[1])
        ],
        [
            SelectOptionDict(value=sender, label=label if label == sender else f"{label} ({sender})")
            for sender, label in sorted(senders.items(), key=lambda i: i[1].casefold())
        ],
    )


def _meteoalarm_schema(
    defaults: Mapping[str, Any],
    regions: list[SelectOptionDict],
    senders: list[SelectOptionDict],
    *,
    with_name: bool,
) -> vol.Schema:
    def free_multi(options: list[SelectOptionDict]) -> SelectSelector:
        return SelectSelector(
            SelectSelectorConfig(
                options=options, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
            )
        )

    templates = defaults.get(CONF_TEMPLATES, defaults)
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, ""))] = TextSelector()
    fields.update(
        {
            vol.Required(CONF_USE_HOME, default=defaults.get(CONF_USE_HOME, True)): BooleanSelector(),
            vol.Optional(CONF_REGIONS, default=list(defaults.get(CONF_REGIONS, []))): free_multi(regions),
            vol.Optional(CONF_SENDERS, default=list(defaults.get(CONF_SENDERS, []))): free_multi(senders),
            vol.Optional(CONF_TYPES, default=list(defaults.get(CONF_TYPES, []))): _select(
                [kind.key for kind in AwarenessType], "awareness_type", multiple=True
            ),
            vol.Required(CONF_MIN_LEVEL, default=defaults.get(CONF_MIN_LEVEL, AlertLevel.YELLOW)): _select(
                [AlertLevel.YELLOW, AlertLevel.ORANGE, AlertLevel.RED], "level"
            ),
            vol.Required(
                CONF_LOOKAHEAD, default=defaults.get(CONF_LOOKAHEAD, DEFAULT_LOOKAHEAD)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=72, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="h"
                )
            ),
            vol.Required(CONF_TEMPLATES): section(
                vol.Schema(
                    {
                        vol.Optional(
                            CONF_TITLE_TEMPLATE,
                            description={"suggested_value": templates.get(CONF_TITLE_TEMPLATE)},
                        ): TemplateSelector(),
                        vol.Optional(
                            CONF_TEXT_TEMPLATE,
                            description={"suggested_value": templates.get(CONF_TEXT_TEMPLATE)},
                        ): TemplateSelector(),
                    }
                ),
                {"collapsed": True},
            ),
        }
    )
    return vol.Schema(fields)


def _meteoalarm_data(country: str, user_input: Mapping[str, Any]) -> dict[str, Any]:
    templates = user_input.get(CONF_TEMPLATES) or {}
    return {
        CONF_COUNTRY: country,
        CONF_USE_HOME: user_input[CONF_USE_HOME],
        CONF_REGIONS: [region.strip() for region in user_input.get(CONF_REGIONS, []) if region.strip()],
        CONF_SENDERS: [sender.strip() for sender in user_input.get(CONF_SENDERS, []) if sender.strip()],
        CONF_TYPES: list(user_input.get(CONF_TYPES, [])),
        CONF_MIN_LEVEL: user_input[CONF_MIN_LEVEL],
        CONF_LOOKAHEAD: float(user_input[CONF_LOOKAHEAD]),
        CONF_TITLE_TEMPLATE: templates.get(CONF_TITLE_TEMPLATE) or None,
        CONF_TEXT_TEMPLATE: templates.get(CONF_TEXT_TEMPLATE) or None,
    }


class MeteoAlarmSubentryFlow(ConfigSubentryFlow):
    """Add or change a MeteoAlarm source."""

    def __init__(self) -> None:
        self._country = ""
        self._regions: list[SelectOptionDict] = []
        self._senders: list[SelectOptionDict] = []

    async def _async_load_feed(self, country: str) -> bool:
        client = MeteoAlarmClient(async_get_clientsession(self.hass))
        try:
            alerts = await client.fetch_country(country, include_superseded=True)
        except CapAlertsError as err:
            _LOGGER.debug("Cannot read MeteoAlarm feed %s: %s", country, err)
            return False
        self._regions, self._senders = _feed_options(alerts, self.hass.config.language)
        return True

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Choose the country and check its feed."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._country = user_input[CONF_COUNTRY]
            if await self._async_load_feed(self._country):
                return await self.async_step_filters()
            errors["base"] = "cannot_connect"
        default = self.hass.config.country if self.hass.config.country in COUNTRIES else "NL"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_COUNTRY, default=default): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=code, label=f"{slug.replace('-', ' ').title()} ({code})"
                                )
                                for code, slug in sorted(COUNTRIES.items(), key=lambda item: item[1])
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_filters(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Choose which warnings to show."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_USE_HOME] and not user_input.get(CONF_REGIONS):
                errors["base"] = "no_location"
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip() or f"MeteoAlarm {self._country}",
                    data=_meteoalarm_data(self._country, user_input),
                )
        defaults = user_input or {CONF_NAME: f"MeteoAlarm {self._country}"}
        return self.async_show_form(
            step_id="filters",
            data_schema=_meteoalarm_schema(defaults, self._regions, self._senders, with_name=True),
            errors=errors,
            description_placeholders={"country": self._country},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Change the filters of an existing source."""
        subentry = self._get_reconfigure_subentry()
        country = subentry.data[CONF_COUNTRY]
        if not self._regions and not self._senders:
            await self._async_load_feed(country)  # suggestions only; the form works without them
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_USE_HOME] and not user_input.get(CONF_REGIONS):
                errors["base"] = "no_location"
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(), subentry, data=_meteoalarm_data(country, user_input)
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_meteoalarm_schema(
                user_input or subentry.data, self._regions, self._senders, with_name=False
            ),
            errors=errors,
            description_placeholders={"country": country},
        )


# -- Entity / template ----------------------------------------------------------------------


def _entity_schema(defaults: Mapping[str, Any], *, with_name: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, ""))] = TextSelector()
    fields.update(
        {
            vol.Required(CONF_CONDITION, default=defaults.get(CONF_CONDITION, "")): TemplateSelector(),
            vol.Required(CONF_LEVEL, default=defaults.get(CONF_LEVEL, AlertLevel.YELLOW)): _select(
                [str(level) for level in AlertLevel], "level"
            ),
            vol.Required(CONF_CATEGORY, default=defaults.get(CONF_CATEGORY, AlertCategory.OTHER)): _select(
                [str(category) for category in AlertCategory], "category"
            ),
            vol.Required(
                CONF_TITLE_TEMPLATE, default=defaults.get(CONF_TITLE_TEMPLATE, "")
            ): TemplateSelector(),
            vol.Optional(
                CONF_TEXT_TEMPLATE, description={"suggested_value": defaults.get(CONF_TEXT_TEMPLATE)}
            ): TemplateSelector(),
            vol.Optional(CONF_ICON, description={"suggested_value": defaults.get(CONF_ICON)}): IconSelector(),
        }
    )
    return vol.Schema(fields)


def _entity_data(user_input: Mapping[str, Any]) -> dict[str, Any]:
    return {
        CONF_CONDITION: user_input[CONF_CONDITION],
        CONF_LEVEL: user_input[CONF_LEVEL],
        CONF_CATEGORY: user_input[CONF_CATEGORY],
        CONF_TITLE_TEMPLATE: user_input[CONF_TITLE_TEMPLATE],
        CONF_TEXT_TEMPLATE: user_input.get(CONF_TEXT_TEMPLATE) or "",
        CONF_ICON: user_input.get(CONF_ICON) or None,
    }


class EntitySubentryFlow(ConfigSubentryFlow):
    """Add or change a condition-based source."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Define the condition and the text."""
        if user_input is not None:
            return self.async_create_entry(title=user_input[CONF_NAME].strip(), data=_entity_data(user_input))
        return self.async_show_form(step_id="user", data_schema=_entity_schema({}, with_name=True))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Change an existing condition-based source."""
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(self._get_entry(), subentry, data=_entity_data(user_input))
        return self.async_show_form(
            step_id="reconfigure", data_schema=_entity_schema(subentry.data, with_name=False)
        )
