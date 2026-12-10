# Alert Hub for Home Assistant

One warning banner, fed by many sources. Alert Hub collects alerts from official warning feeds,
from anything Home Assistant already knows (template conditions), and from your automations,
filters them, and tells your dashboards what to show: a readable title and text, a level
(info, yellow, orange, red) and a list of everything that is active.

- **MeteoAlarm**: the official warnings of the weather services of 38 European countries (KNMI,
  DWD, Met Office, ...), matched against **your home location** using the warning's own area, so
  you only see what applies to you. Titles like "Code yellow - Fog" instead of
  `awareness_type=4,awareness_level=2`.
- **Conditions**: an alert while a template is true: a power outage, a smoke detector, a water
  leak, a service that is down.
- **Actions**: raise and clear your own alerts from automations, acknowledge or snooze alerts,
  and get the full list for a dashboard card.
- Set up and changed entirely from the UI. English and Dutch.

Full documentation: [docs/index.md](docs/index.md).

## Installation

Alert Hub is installed through the Home Assistant Marketplace (formerly HACS):

1. **Settings > Marketplace > Add from link** and enter `https://github.com/GJurriens/ha-alert-hub`.
2. Install **Alert Hub** and restart Home Assistant.
3. **Settings > Devices & services > Add integration > Alert Hub**.

Then add sources from the integration page: **Add MeteoAlarm source** or **Add condition source**.

## Status

Version 0.1.0. Follows the Home Assistant Integration Quality Scale up to platinum (see
[quality_scale.yaml](custom_components/alert_hub/quality_scale.yaml)); custom integrations are
not rated officially. The MeteoAlarm code lives in the
[aiocap-alerts](https://github.com/GJurriens/aiocap-alerts) library.

## Licence

MIT
