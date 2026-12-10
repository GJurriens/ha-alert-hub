"""Turn raw warnings into banner text."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from aiocap_alerts import AwarenessLevel, AwarenessType

from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, AlertLevel

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_WHITESPACE = re.compile(r"\s+")

LEVELS: dict[AwarenessLevel, AlertLevel] = {
    AwarenessLevel.YELLOW: AlertLevel.YELLOW,
    AwarenessLevel.ORANGE: AlertLevel.ORANGE,
    AwarenessLevel.RED: AlertLevel.RED,
}


def shorten(text: str, limit: int) -> str:
    """Fit ``text`` in ``limit`` characters.

    Keeps the whole text when it fits; otherwise its last sentence (in warnings this is
    usually the impact) when that fits; otherwise cuts at a word and adds an ellipsis.
    """
    text = _WHITESPACE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    sentences = [part for part in _SENTENCE_END.split(text) if part]
    if len(sentences) > 1 and len(sentences[-1]) <= limit:
        return sentences[-1]
    cut = text[: max(limit - 1, 1)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(",;: ") + "…"


class Labels:
    """Translated labels for levels and awareness types, in Home Assistant's language."""

    def __init__(self, strings: Mapping[str, str]) -> None:
        self._strings = strings

    @classmethod
    async def async_load(cls, hass: HomeAssistant) -> Labels:
        """Load the labels for the configured language (English as fallback)."""
        strings = await async_get_translations(hass, hass.config.language, "selector", [DOMAIN])
        return cls(strings)

    def _get(self, selector: str, key: str, fallback: str) -> str:
        return self._strings.get(f"component.{DOMAIN}.selector.{selector}.options.{key}", fallback)

    def level(self, level: AlertLevel) -> str:
        """E.g. 'Code geel'."""
        return self._get("level", level, level.capitalize())

    def awareness_type(self, kind: AwarenessType) -> str:
        """E.g. 'Hoogwater'."""
        return self._get("awareness_type", kind.key, kind.key.replace("_", " ").capitalize())


def render_template(hass: HomeAssistant, source: str | None, variables: Mapping[str, Any]) -> str | None:
    """Render an optional user template; None when there is no template."""
    if not source:
        return None
    return str(Template(source, hass).async_render(dict(variables), parse_result=False)).strip()
