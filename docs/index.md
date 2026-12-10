# Alert Hub

Alert Hub collects alerts from several sources and decides what a warning banner on your
dashboards shows. It has no devices of its own: each source is a *service* device with a few
entities, and the hub itself exposes the banner.

## Use cases

- Show the official weather warning for your home on a wall tablet, in your own language, without
  the codes some feeds put in their text.
- Put a red banner on every dashboard during a power outage, with the battery level in the text.
- Let an automation post "Freezer door open" until the door is closed.
- Hide a warning you have seen (acknowledge) or hide it for an hour (snooze).
- Trigger a phone notification when a new orange or red alert appears.

## Installation

1. In Home Assistant go to **Settings > Marketplace > Add from link** and enter
   `https://github.com/GJurriens/ha-alert-hub`. Install **Alert Hub**.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **Alert Hub**.

### Installation parameters

| Setting | Meaning |
|---|---|
| Minimum level on the banner | Alerts below this level are kept (see `get_alerts`) but not shown. Default: info (show everything). |
| Maximum banner text length | Longer texts are shortened for the *Banner text* sensor: the last sentence if that fits (in warnings that is usually the impact), otherwise cut at a word. 40-255, default 110. |

Change them later with **Reconfigure** on the integration page.

## Sources

Add sources from the integration page. Each source becomes a device; change it with
**Reconfigure** on that source, remove it with **Delete** (its device goes with it).

### MeteoAlarm source

[MeteoAlarm](https://meteoalarm.org) publishes the official warnings of the national weather
services of 38 European countries and, in some countries, of other agencies (in the Netherlands
also Rijkswaterstaat for water levels).

| Setting | Meaning |
|---|---|
| Country | The country feed to read. The feed is checked before the source is created. |
| Name | Shown as the source of the alert, e.g. *KNMI*. |
| Use the home location | Match warnings whose area (polygon or circle) contains your home, as set in **Settings > System > General**. Most weather services, including KNMI, send areas this way. |
| Regions | Match warnings for these regions, by name or region code (EMMA_ID, e.g. `NL014` for Gelderland). Needed for senders that send region codes instead of areas. Suggestions come from the current feed. |
| Senders | Only warnings from these senders, e.g. `noreply@knmi.nl`. Empty: all senders. Suggestions come from the current feed. |
| Warning types | Wind, snow/ice, thunderstorm, fog, heat, cold, coastal event, forest fire, avalanche, rain, flooding, rain flooding. Empty: all. |
| Minimum level | Yellow, orange or red. Lower levels (and "green", no warning) are ignored. |
| Show warnings starting within | Hours of look-ahead: a warning that starts later today can already be shown. 0: only warnings in force now. |
| Custom text | Optional templates for the title and text (see below). |

A warning matches if it matches the location **or** one of the regions, **and** the sender,
type and level filters.

**Title and text.** By default the title is *level - type* ("Code yellow - Fog") and the text is
the warning's description, in Home Assistant's language when the sender provides it. Templates
can replace both. Available variables:

| Variable | Example |
|---|---|
| `level`, `level_label` | `yellow`, `Code yellow` |
| `type`, `type_label` | `fog`, `Fog` |
| `event`, `headline`, `description`, `instruction` | as sent |
| `area`, `sender`, `web` | `Gelderland`, `KNMI`, link |
| `onset`, `expires` | datetimes |

Example title template: `{{ level_label }}: {{ type_label | lower }} ({{ sender }})`.

### Condition source

| Setting | Meaning |
|---|---|
| Name | Name of the source. Used as title if the title template renders empty. |
| Condition | Template; the alert is active while it renders true. |
| Level, Category | How important it is, and what it is about. |
| Title, Text | Plain text or templates; they update while the alert is active. |
| Icon | Optional. |

## Entities

On the **Alert Hub** device:

| Entity | Meaning |
|---|---|
| Banner title, Banner text | Title and (shortened) text of the most important alert; unknown when there is none. |
| Banner level | `none`, `info`, `yellow`, `orange` or `red`. |
| Alert active | On while the banner has something to show. |
| Active alerts | Number of alerts the banner could show. |
| Alerts (event) | Fires `raised` when an alert appears on the banner or changes, `cleared` when it leaves. The event data is the alert (see `get_alerts`). |

On each source device: **Active** (binary sensor) and, for MeteoAlarm sources, **Level** and
**Last update** (diagnostic, disabled by default).

The most important alert is the one with the highest level; among equal levels the most recent.

## Actions

| Action | Fields | What it does |
|---|---|---|
| `alert_hub.raise_alert` | `alert_id`, `title`, optional `text`, `level`, `category`, `icon`, `url`, and `expires` (time) or `duration` | Adds your own alert, or replaces the one with the same id. Its full id becomes `manual_<alert_id>`. Survives restarts. |
| `alert_hub.clear_alert` | `alert_id` | Removes an alert added with `raise_alert`. |
| `alert_hub.acknowledge` | `alert_id` (full id) | Hides an alert until its level, title or text changes. |
| `alert_hub.snooze` | `alert_id`, `duration` | Hides an alert for a while. |
| `alert_hub.restore` | `alert_id` | Undoes acknowledge and snooze. |
| `alert_hub.get_alerts` | optional `include_hidden` | Returns `alerts`: a list with `alert_id`, `source`, `level`, `category`, `title`, `text`, `icon`, `url`, `onset`, `expires`, `updated` and `hidden` (`acknowledged`, `snoozed`, `below_minimum` or null). |

## Examples

Banner card (Mushroom template card, or any card that takes templates):

```yaml
type: conditional
conditions:
  - condition: state
    entity: binary_sensor.alert_hub_alert_active
    state: "on"
card:
  type: markdown
  content: |
    **{{ states('sensor.alert_hub_banner_title') }}**
    {{ states('sensor.alert_hub_banner_text') }}
```

Notify on new orange or red alerts:

```yaml
triggers:
  - trigger: state
    entity_id: event.alert_hub_alerts
conditions:
  - condition: template
    value_template: >
      {{ trigger.to_state.attributes.event_type == 'raised'
         and trigger.to_state.attributes.level in ['orange', 'red'] }}
actions:
  - action: notify.mobile_app_phone
    data:
      title: "{{ trigger.to_state.attributes.title }}"
      message: "{{ trigger.to_state.attributes.text }}"
```

Raise an alert from an automation:

```yaml
action: alert_hub.raise_alert
data:
  alert_id: freezer_open
  title: Freezer open
  text: The freezer door has been open for 5 minutes.
  level: orange
  category: technical
  duration:
    hours: 2
```

## Data updates

MeteoAlarm feeds are read every 5 minutes; sources that use the same country share one request.
Condition sources update the moment their template changes. Alerts disappear by themselves when
they expire.

## Known limitations

- Senders differ in how they describe areas. KNMI sends polygons (match by home location);
  Rijkswaterstaat sends region codes only (match by region). Check which your sender uses in the
  *Regions* and *Senders* suggestions.
- Some senders re-issue the same warning every few minutes. Alert Hub keeps only the newest
  version of overlapping warnings from the same sender, area and type.
- The banner sensors hold at most 255 characters (a Home Assistant limit); `get_alerts` returns
  the full text.
- Only one Alert Hub can be set up.

## Troubleshooting

- **A warning on meteoalarm.org does not show up.** Check the source's filters: is your home
  inside the warning area, or is its region in *Regions*? Is the level at or above *Minimum
  level*, and the sender in *Senders*? Download diagnostics: it lists each source's matches.
- **"Alert source ... is unavailable" repair.** The feed could not be read for over an hour. The
  last known alerts stay until they expire; the issue clears itself when the feed works again.
- **"Template error in alert source ..." repair.** A condition source's template fails; its
  *Active* entity is unavailable until you fix it with **Reconfigure**.
- **Text looks cut off.** Raise *Maximum banner text length*, or use a text template.

## Removal

1. **Settings > Devices & services > Alert Hub > ⋮ > Delete**.
2. Optionally remove the integration in **Settings > Marketplace** and restart.

Manual alerts, acknowledgements and snoozes are stored in `.storage/alert_hub.<entry id>`, which
is removed with the integration entry.
