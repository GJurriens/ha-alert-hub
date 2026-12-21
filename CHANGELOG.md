# Changelog

## [0.1.1] - 2026-12-21

- MeteoAlarm feeds are polled every 15 minutes (was 5). The Netherlands feed is ~37 MB.
- Requires aiocap-alerts 0.2.0: feeds are parsed in a child process, so a refresh no longer
  freezes Home Assistant (it blocked the event loop for ~30 s with 0.1.0).

## [0.1.0] - 2026-12-10

- First release.
- Hub with banner entities (title, text, level, active), an event entity and actions to raise,
  clear, acknowledge, snooze, restore and list alerts.
- MeteoAlarm source: official warnings from 38 European countries, filtered on your home
  location (warning polygons), region, sender, warning type, minimum level and look-ahead, with
  readable translated titles ("Code yellow - Fog") and optional templates.
- Condition source: an alert while a template is true (power outage, smoke detector, ...).
- English and Dutch.
