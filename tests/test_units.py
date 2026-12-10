"""Small units: shortening, labels, stored data."""

from __future__ import annotations

from custom_components.alert_hub.const import AlertLevel
from custom_components.alert_hub.hub import AlertHub, _alert_from_dict
from custom_components.alert_hub.render import Labels, shorten
from homeassistant.core import HomeAssistant


def test_shorten() -> None:
    assert shorten("  short   text ", 50) == "short text"
    long = "First sentence that is rather long and wordy. Impact here."
    assert shorten(long, 20) == "Impact here."
    assert shorten("one two three four five six", 12) == "one two…"
    assert shorten("abcdefghijklmnop", 5) == "abcd…"


def test_labels_fallback() -> None:
    from aiocap_alerts import AwarenessType

    labels = Labels({})
    assert labels.level(AlertLevel.ORANGE) == "Orange"
    assert labels.awareness_type(AwarenessType.SNOW_ICE) == "Snow ice"


def test_bad_stored_alert() -> None:
    assert _alert_from_dict({"title": "no id"}) is None


async def test_hub_without_store(hass: HomeAssistant) -> None:
    hub = AlertHub(hass, "x", AlertLevel.INFO)
    await hub.async_load()
    assert hub.top is None
    assert hub.async_restore("nothing") is False
    hub.async_remove_source("unknown")
