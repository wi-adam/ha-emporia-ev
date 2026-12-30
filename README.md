# Emporia EV Charger: Home Assistant Integration

This fork of [Eunanibus/ha-emporia-ev](https://github.com/Eunanibus/ha-emporia-ev)
starts in **monitoring-only mode**. After checking the readings, you can enable
the charging switch and charge-rate control in the integration options.
Use Emporia for breaker settings and load management. Cloud readings can lag,
and commands from the Emporia app can race with Home Assistant.

> **Cloud-only.** The Emporia charger has no local API. This integration
> connects to `api.emporiaenergy.com` using the same AWS Cognito credentials
> as the official app. A working internet connection is required.

![Emporia EV Charger device page in Home Assistant: Controls (Charging), Sensors (Energy, Plugged in, Power, Status), Charge rate slider, and Activity feed](docs/images/device-page.png)

## Contents

- [Requirements](#requirements)
- [Installation (HACS)](#-installation-hacs)
- [Features](#features)
- [Configuration](#configuration)
- [Entities](#entities)
- [Options](#options)
- [Energy Dashboard](#energy-dashboard)
- [Community EV-Charger Card](#community-ev-charger-card)
- [Reauthorisation](#reauthorisation)
- [Multiple accounts](#multiple-accounts)
- [Troubleshooting](#troubleshooting)
- [Verification](#verification)
- [Credits](#credits)

## Requirements

- Home Assistant Core 2026.12.4 is the target version for this fork.
- [HACS](https://hacs.xyz) installed
- An Emporia Energy account with at least one EV charger linked

## 📦 Installation (HACS)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=wi-adam&repository=ha-emporia-ev&category=integration)

Verify a recent Home Assistant backup that includes configuration and custom integrations. Use the fork’s `main` branch until there is a fork release.

1. Install [HACS](https://hacs.xyz/) if you don't have it already.
2. Click the button above to open this repository in HACS, or add it
   manually: **HACS → ⋮ → Custom repositories**, paste
   `https://github.com/wi-adam/ha-emporia-ev`, category **Integration**, **Add**.
3. Search for **Emporia EV Charger** and click **Download**.
4. **Restart Home Assistant.**
5. Add the integration via **Settings → Devices & Services → Add Integration**
   (see Configuration below).

## Features

- 🔌 **One login → all chargers** auto-discovered, each as its own device
- 🎛️ **Charging switch:** optional start and stop with a status check before each command
- 🎚️ **Charge-rate slider:** amperage, min/max read from the charger
- 📊 **Power / Energy / Status** sensors + a **Plugged-in** binary sensor
- 🚗 **Vehicle battery** sensor when a vehicle is linked in the Emporia app
- 🔁 **Adaptive polling:** faster while charging, relaxes when idle (configurable)
- 🔑 **Sign in three ways:** email and password, Sign in with Google, or Sign in with Apple
- 🔐 **Reauth-in-place** on token expiry; refresh token persisted across restarts
- ⚡ **Async throughout:** one status read and one usage read per normal poll

## Configuration

After restarting, go to **Settings → Devices & Services → Add Integration**
and search for **Emporia EV Charger**.

You are asked how you sign in to Emporia. Pick the same method you use in the
Emporia app:

| Method                  | What happens                                            |
| ----------------------- | ------------------------------------------------------- |
| **Email and password**  | Enter your Emporia email and password in Home Assistant |
| **Sign in with Apple**  | Emporia's own sign-in page opens in your browser        |
| **Sign in with Google** | Emporia's own sign-in page opens in your browser        |

Once authenticated, a device is created for each EV charger on the account and
the monitoring entities are registered. The control option applies to all chargers on this account.

### Email and password

| Field        | Description                   |
| ------------ | ----------------------------- |
| **Email**    | Your Emporia account email    |
| **Password** | Your Emporia account password |

The integration authenticates via AWS Cognito (same credentials as the Emporia
app). New entries store the username and refresh token. The password is
used for sign-in and discarded. Reauthenticating an older entry removes
its previously saved password. Protect your configuration and backups. Even
in monitoring mode the account token can grant control at the provider.

### Google and Apple sign-in

An Emporia account created with "Continue with Google" or "Continue with Apple"
has no password, so it cannot be signed in with the form above.
Choose the matching button on the first screen instead.

Home Assistant hands you to Emporia's own sign-in page, you authenticate with
Google or Apple as usual, and the browser returns you to Home Assistant.
Your Google or Apple password is never seen by this integration or by Home
Assistant.

This route needs
[My Home Assistant](https://my.home-assistant.io/) set up in the browser you
sign in with, because Emporia returns you through
`https://my.home-assistant.io/redirect/oauth`.
That is the one return address Emporia has registered for Home Assistant, and
it is the same mechanism every cloud integration in Home Assistant uses.
If you have not used My Home Assistant in that browser before, it asks once for
your instance address and remembers it.

When the refresh token expires, repeat the browser sign-in.

Apple sign-in is implemented but has not been tested against a real
Apple-linked Emporia account, because no such account was available. The
Emporia side is confirmed to reach Apple. If you use it, please report what
happens in
[issue #2](https://github.com/Eunanibus/ha-emporia-ev/issues/2).

## Entities

Each charger creates the following entities. Entity IDs are composed from the
device name, e.g. a charger named **Garage** produces `switch.garage_charging`.
All entity names are device-relative (`has_entity_name = True`).

| Platform        | Entity                   | Example entity ID                  | Description                                                                                                                                                                                                                 |
| --------------- | ------------------------ | ---------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `switch`        | **Charging**             | `switch.<name>_charging`           | Enable or disable charging. HA marks requested settings as assumed after a successful write until a poll confirms them.                                                                                                      |
| `number`        | **Charge rate**          | `number.<name>_charge_rate`        | Amperage slider. Unavailable without a verified current range. Shown in the Configuration category.                                                                                                                 |
| `sensor`        | **Power**                | `sensor.<name>_power`              | Charging power in **W**. This is the primary energy-monitoring signal. Derived from the Emporia 1-minute energy bucket (kWh x 60 x 1 000), so it is an _average_ over the last ~1 minute, not a true instantaneous reading. |
| `sensor`        | **Energy (last minute)** | `sensor.<name>_energy_last_minute` | kWh consumed in the most recent 1-minute window. Resets each minute. Not a lifetime total and not suitable as a direct Energy-dashboard source. Useful for at-a-glance display and automations.                             |
| `sensor`        | **Status**               | `sensor.<name>_status`             | Enum: `charging` / `plugged_in_idle` / `not_plugged_in` / `error`.                                                                                                                                                          |
| `binary_sensor` | **Plugged in**           | `binary_sensor.<name>_plugged_in`  | `on` when a vehicle is connected to the charger.                                                                                                                                                                            |
| `sensor`        | **Vehicle battery**      | `sensor.<name>_vehicle_battery`    | State-of-charge percentage of the linked vehicle. Only present when a vehicle is associated with the charger in the Emporia app.                                                                                            |

## Options

After setup, click **Configure** on the integration card to adjust polling and
default behaviour.

| Option | Default | Behavior |
| --- | --- | --- |
| **Enable charging switch and current adjustments** | Off | Expose both controls and allow writes. |
| **Idle poll interval**     | 30 s    | How often to poll when not charging.                                                                                                                            |
| **Charging poll interval** | 15 s    | How often to poll while a session is active (faster refresh for live power data).                                                                               |
| **Adaptive polling**       | Enabled | Automatically switches between the two intervals based on charging state, with hysteresis to avoid rapid toggling. Disable to always poll at the idle interval. |

Home Assistant checks the latest status before every write. The two controls
share one pending command per charger. The next successful polls reconcile
both fields, dropping unconfirmed values on the first poll after 45 seconds.
A failed write is never replayed automatically. Check the Emporia app after
a timeout before trying again.

Power is a one-minute average. Missing usage appears as unknown. A nonzero
setpoint alone cannot establish charging. A disconnected charger or rate
limit makes affected entities unavailable until the next successful poll.

## Energy Dashboard

### Why you cannot add an Emporia sensor directly

The Emporia cloud API exposes _per-bucket energy_ (kWh in the last 1-minute
window) rather than a running lifetime meter. Because the
**Energy (last minute)** sensor resets each minute it does not have
`state_class: total_increasing`, which is what the Energy dashboard requires
in order to record a cumulative total. Attempting to add it as a dashboard
source will not work correctly.

### Option 1: Riemann-sum integral helper (recommended)

Create a helper that integrates the **Power** sensor over time to produce a
proper cumulative kWh counter:

1. Go to **Settings → Devices & Services → Helpers → Create Helper**.
2. Choose **Integration: Riemann sum integral**.
3. Configure:

   | Field                  | Value                         |
   | ---------------------- | ----------------------------- |
   | **Name**               | e.g. `Garage EV energy total` |
   | **Input sensor**       | `sensor.<name>_power`         |
   | **Integration method** | Trapezoidal or Left           |
   | **Metric prefix**      | k (produces kWh)              |
   | **Time unit**          | Hours                         |

4. The resulting sensor has `state_class: total_increasing` and can be added to
   **Settings → Energy → Individual devices** as an energy source.

### Option 2: Utility meter helper (billing cycles)

Add a [`utility_meter`](https://www.home-assistant.io/integrations/utility_meter/)
helper on top of the Riemann-sum sensor to reset at the start of each billing
cycle and track monthly totals.

### Why Power rather than Energy (last minute)?

The Power sensor is updated on every coordinator poll (every 15-30 seconds)
and the Riemann integration accumulates those readings over time into a
reliable kWh figure. The Energy (last minute) value is a raw per-bucket
reading that would be double-counted or miscounted if used directly as a
cumulative source.

## Community EV-Charger Card

The
[Lovelace EV Charger card](https://github.com/tmjo/charger-card)
(available in HACS) provides a purpose-built UI for EV chargers. Map its slots
to the real entity IDs:

```yaml
type: custom:charger-card
entity: switch.<name>_charging
customCardTheme: theme_custom
details:
  collapsibles: []
  info:
    - type: attribute
      attribute: ""
  stats:
    default:
      - entity_id: sensor.<name>_power
        unit: W
        subtitle: Power
      - entity_id: sensor.<name>_status
        subtitle: Status
      - entity_id: number.<name>_charge_rate
        unit: A
        subtitle: Charge rate
    charging:
      - entity_id: sensor.<name>_power
        unit: W
        subtitle: Power
      - entity_id: binary_sensor.<name>_plugged_in
        subtitle: Plugged in
toolbar:
  default:
    - service: switch.turn_on
      service_data:
        entity_id: switch.<name>_charging
      label: Start
      icon: mdi:play
    - service: switch.turn_off
      service_data:
        entity_id: switch.<name>_charging
      label: Stop
      icon: mdi:stop
```

> **No lifetime energy entity.** If the card has a dedicated kWh/energy slot,
> point it at the Riemann-sum helper you created (see
> [Energy Dashboard](#energy-dashboard)), not at `sensor.<name>_energy_last_minute`.

## Reauthorisation

If Emporia rejects a read with HTTP 401, the integration refreshes the
token and retries that read once. If the token is rejected, use the Home
Assistant reauthentication prompt to sign in again with the same account.
Removing an entry attempts to revoke its refresh token.

## Multiple accounts

Each Emporia account is a separate config entry. You can add the integration
more than once with different credentials and all chargers from all accounts
will appear as separate devices in Home Assistant.

## Troubleshooting

### "Invalid email or password" with credentials that work in the Emporia app

Check how the Emporia account was created.
An account made with "Continue with Google" or "Continue with Apple" has no
password at all, and Emporia's sign-in service answers a login attempt against
it with the same "incorrect password" response it gives for a genuinely wrong
password, so the error is misleading rather than wrong.
Go back and choose "Sign in with Google" or "Sign in with Apple" instead. See
[Google and Apple sign-in](#google-and-apple-sign-in).

### "Invalid state. Is My Home Assistant configured to go to the right instance?"

This appears after a Google or Apple sign-in when Home Assistant cannot match
the returning browser to the sign-in it started.

The usual cause is a Home Assistant restart part way through signing in: the
value used to match the two halves is generated fresh on each start, so a
restart invalidates a sign-in already in progress. Start again and it works.

Otherwise, check that My Home Assistant points at this instance: open
[my.home-assistant.io](https://my.home-assistant.io/) in the same browser and
confirm the instance address it has stored.

### Setup succeeded but no entities appeared

Check that you signed in with the account that owns the charger.
Chargers listed only in the status response can appear under their numeric IDs.

### Entities are unavailable / coordinator fails

Check that `api.emporiaenergy.com` is reachable from your HA host. The
integration will log the underlying error at `WARNING` level; enable debug
logging for more detail:

```yaml
# configuration.yaml
logger:
  default: warning
  logs:
    custom_components.emporia_ev: debug
```

### Power reads 0 W / Energy (last minute) reads 0 kWh when charging

The Emporia API returns a 1-minute energy bucket. At the start of a session
the first bucket may be zero or very small. Values typically stabilise within
one or two poll cycles.

### Vehicle battery sensor is missing

The battery entity appears when the status response first includes a
linked vehicle and updates on each poll. The vehicle fields are provisional
and have only been tested using simulated payloads.

### Status sensor shows "error"

Check the fault reported by the Emporia app. Review diagnostics before sharing
them. Never publish raw cloud captures.

## Verification

Use Python 3.14 in a fresh virtual environment for the development checks.
The pytest helper pins Home Assistant 2026.10.4. The separate Green check
boots Core 2026.12.4 with a new temporary configuration in an isolated
Linux arm64 container. It reads only the integration directory, disables
network access and uses simulated responses. Docker needs the pinned image
locally or internet access for the initial pull.

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .
ruff format --check .
mypy custom_components/emporia_ev
./scripts/verify_green.sh
```

The Green check covers setup, options reload, control ordering, current
limits, telemetry, token recovery and unload. It does not authenticate with
Emporia or operate physical equipment.

## Credits

Based on [Eunanibus/ha-emporia-ev v0.1.5](https://github.com/Eunanibus/ha-emporia-ev/tree/v0.1.5).
This community integration is unaffiliated with Emporia Energy.
