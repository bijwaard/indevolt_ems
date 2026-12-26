# Indevolt EMS for Home Assistant

Use surplus PV power to charge an Indevolt battery, discharge it to reduce grid
import, and optionally switch an electric water heater when sufficient surplus is available.
The controller uses a configurable power limit, proportional adjustment and a
minimum target difference to reduce small control updates.

Optional support for faster current-transformer (CT) measurements at the household
grid connection helps the battery respond to changes in PV production and household 
consumption between smart-meter updates. The smart meter remains the reference; 
CT assistance uses changes in measured power and has an adjustable contribution, 
including 0% to disable it. See [Optional fast CT assistance](#optional-fast-ct-assistance) 
for setup and response timing.

This implementation can be used as an alternative to the Indevolt built-in battery control, 
e.g. when you have an older smartmeter (DSMR<=4) that only updates every 10 seconds and 
you want to avoid the battery constantly switching between charging and discharging. 
It can also control a boiler or other load when surplus power is available.
The dashboard's **Force Cheap Energy** toggle can be enabled manually to request
battery charging up to the configured power limit and enable the optional boiler.
An optional dynamic-tariff scheduler is included: it can select low-price hours for
battery charging and run the boiler in the cheapest eligible hours when electricity
is below its gas break-even price. It uses the Home Assistant EnergyZero integration.

This repository contains a working installation's YAML configuration. It is a
reference configuration, **not an importable blueprint or a complete, portable
Home Assistant installation**. Replace the installation-specific entities and
device IDs before enabling its automations.

## Files

| File | Purpose |
| --- | --- |
| [configuration.yaml](configuration.yaml) | Example helpers, template sensors and power-limit scripts to merge into your configuration |
| [automations.yaml](automations.yaml) | Battery control, dynamic-tariff schedule, helper reset and optional boiler automations |
| [battery_panel.yaml](battery_panel.yaml) | Full dashboard definition with monitoring and controls |
| [mqtt_without_smartmeter.yaml](mqtt_without_smartmeter.yaml) | MQTT sensors without the smart-meter entities; includes shared PV sensor fragments |
| [mqtt_with_smartmeter.yaml](mqtt_with_smartmeter.yaml) | MQTT sensors with the smart-meter entities; includes the same shared PV sensor fragments |
| [mqtt_pv/](mqtt_pv/) | Shared Domoticz MQTT PV sensors, each defined once and included by both MQTT variants |
| [examples/](examples/README.md) | Portable helper, meter and dashboard snippets with installation instructions |

The grid measurements from the P1 meter can be distributed using ser2net:


## Requirements

- Home Assistant supporting the YAML syntax used in these files. No minimum
  supported version has been established.
- An installed Indevolt integration providing `indevolt.charge`,
  `indevolt.discharge`, a standby button, battery SOC and real-time mode.
  The integration itself is not included here. Check its action fields in
  **Developer Tools > Actions**; this configuration uses `device_id`,
  `target_soc` and `power` in watts.
- For dynamic tariffs, the EnergyZero integration configured in Home Assistant.
  Its `energyzero.get_energy_prices` action requires the EnergyZero config-entry
  ID from this specific Home Assistant instance.
- Current grid import/export power, either as two non-negative sensors or as
  one signed sensor. Energy totals in kWh cannot substitute for power readings.
- For boiler control: a controllable power plug and, preferably, a power sensor to
  distinguish a requested switch state from actual heating. 
  I use a Navid smart plug that includes power measurement via the Tuya Local integration,
  but any controllable plug would do. Some of the cheap plugs need to be taken out of the 
  socket once per month since they may stop providing power readings at some point but 
  may still switch. I already fixed its DHCP lease in my router.
  It can be a problem for the boiler control if the plug is not available when needed.

## Installation

1. Back up your Home Assistant configuration. Keep this controller disabled
   while mapping entities and checking the templates.
2. Install/configure the Indevolt integration. In **Developer Tools > States**,
   identify the battery SOC, real-time mode, AC input/output power and standby
   button. Replace all `indevolt_cms_sf2000` references with your actual entities.
   Confirm that real-time mode reports `charging`, `discharging` and `standby`,
   or adapt the `Battery Virtual State` template to your integration's values.
3. Replace the battery device ID `YOUR_INDEVOLT_DEVICE_ID` in both
   `indevolt` actions. This is an installation-specific device registry ID,
   not the battery model or serial number. Select your device in the action
   editor and inspect the resulting YAML to obtain the correct ID.
4. Merge [examples/helpers.yaml](examples/helpers.yaml) into your existing
   configuration. These helpers are also defined in the root configuration;
   install each definition only once. Keep `input_boolean.boiler_block_battery`
   off when you do not use boiler control. CT assistance defaults to 0% (off).
5. Configure exactly one `sensor.power_surplus`. Use the root template for
   separate import/export sensors in kW, or adapt one of the
   [meter examples](examples/README.md#meter-inputs). Do not install multiple
   definitions for the same entity.
6. Copy the root configuration's `Battery Virtual State`, `battery_surplus` and
   `Total PV generation` template sensors into your `template:` configuration.
   Battery charging from PV surplus is capped at this total PV reading; if it is
   missing or stale, PV-only charging is blocked. Force Cheap Energy and the
   dynamic battery price schedule bypass this cap. Include the two PV report
   sensors from `mqtt_pv/`, or adapt the template to your own fresh PV inputs.
   The measured battery power template is useful for monitoring, but is not used
   as the controller's remembered power. Check actual entity IDs after loading:
   existing registry entries may retain an older entity ID despite a
   `default_entity_id`.
7. Merge `script battery:` from the root configuration if you want the
   configurable increase/decrease buttons. Preserve your existing
   `script: !include scripts.yaml`. Home Assistant supports separately labelled
   script sections; see [splitting configuration](https://www.home-assistant.io/docs/configuration/splitting_configuration/).
8. Add **battery control** and **battery reset memory on static** from
   `automations.yaml` to your own automation list. Do not overwrite existing
   automations. Keep IDs unique and avoid installing a second copy.
9. If using the boiler, also add **Boiler on**, **Boiler off**,
   **Boiler Safety Block Turn Off** and **Boiler virtual state follows switch changes**.
   Replace `YOUR_BOILER_DEVICE_ID` in the boiler actions, or replace their targets with your
   explicit `switch.<your_boiler>` entity. Also replace the switch entity in the
   virtual-state synchronization automation. Otherwise omit these four boiler
   automations and keep the block helper off.
10. If you enable the optional boiler PV gate, also merge
    `boiler_pv_threshold_enabled` and `boiler_pv_on_threshold`. The shared total
    PV template and its MQTT report sensors are covered in step 6.
11. Check the configuration with Home Assistant's configuration check before
    restarting/reloading. Inspect the new sensors and helpers before enabling
    battery control. Disable old **battery charging**, **battery discharge**,
    **battery idle**, charging/discharging reset automations, or other
    controllers that issue competing commands. Keep the new helper-reset
    automation enabled.
12. Add the dashboard. `battery_panel.yaml` is a **whole dashboard** (`views:`),
    not a single card. Use a new dashboard's raw configuration editor, or merge
    its view into your existing dashboard. Replace/remove unrelated entities.
    [examples/controls-card.yaml](examples/controls-card.yaml) is a smaller card
    that also exposes the configurable limit-step scripts.

Do not replace your whole `configuration.yaml` with the root example. It contains
gas/energy meters, unrelated appliance sensors and
includes for `scripts.yaml`, `scenes.yaml` and `themes`, which are not provided.
Keep your own `default_config:` and existing integration settings. MQTT is optional;
the supplied MQTT file provides optional PV sensors but does not provide the grid
meter entities expected by `sensor.power_surplus`. The optional boiler PV gate
uses the two PV sensor entities and their report timestamps from the selected
MQTT file. It is controlled separately from the surplus threshold.

## Home Assistant instance IDs

The YAML uses generic placeholders for registry IDs. Replace these with values
from the Home Assistant instance where the automations will run; do not copy
IDs from another instance.

- Replace `YOUR_INDEVOLT_DEVICE_ID` in the `indevolt.charge` and
  `indevolt.discharge` actions with the device ID generated by your integration.
- Replace `YOUR_BOILER_DEVICE_ID` in the boiler actions, or change the targets
  to your own `switch.<your_boiler>` entity. Also update the plug entity used by
  **Boiler virtual state follows switch changes**.
- Replace `YOUR_ENERGYZERO_CONFIG_ENTRY_ID` in both tariff price requests with
  the config-entry ID generated by your EnergyZero integration.
- Replace Indevolt sensor/button names and meter entities with IDs from your
  own Home Assistant instance. Keep existing `unique_id` values stable when
  updating an installed template entity.
- Keep automation IDs unique in the target instance.

## Dynamic tariffs

The schedule is disabled until `input_boolean.dynamic_tariffs_enabled` is turned
on. It runs at Home Assistant startup and hourly, fetches today's and tomorrow's
hourly market prices, and updates `price_schedule_boiler` and
`price_schedule_battery`. Add the **Dynamic tariff schedule for boiler and
battery** automation, the tariff helpers, the break-even template sensor and the
three tariff booleans from the root YAML if you are merging only selected parts
of this repository. Do not add duplicate helper or sensor definitions.

- **Boiler:** adds the purchase fee and energy tax to market prices, compares the
  result with the gas break-even price, then selects up to
  `input_number.cheap_boiler_hours` of the eligible cheapest hours for today.
  The break-even sensor uses gas price, gas and electric heating efficiencies,
  and 9.769 kWh/m³ gas heat content.
- **Battery:** schedules the required charging hours in the cheapest available
  slots overnight (21:00–07:00) and in the daytime top-up window (13:00–16:00),
  subject to `cheap_battery_hours`, battery SOC, usable capacity, efficiency and
  power limit. When its schedule boolean is on, the battery controller treats it
  as a charge request up to the configured limit.
- Tune the gas price, purchase fee and energy tax to your contract, and set the
  battery capacity and efficiencies to your equipment. These values change which
  hours are selected.

The dashboard does not currently expose every tariff helper. You can edit them
under **Settings > Devices & services > Helpers**, or add tiles/cards for
`dynamic_tariffs_enabled`, the schedule booleans and the numeric helpers to a
dashboard.

## Sign conventions and units

| Value | Unit | Positive | Negative |
| --- | --- | --- | --- |
| `sensor.power_surplus` | kW | Net export to the grid | Net import from the grid |
| `input_number.real_time_battery_power` | kW | Remembered charging setpoint | Remembered discharging setpoint |
| `sensor.battery_surplus` | kW | Estimated surplus before battery compensation | Estimated deficit before battery compensation |
| Measured battery power template | W | AC input exceeds AC output | AC output exceeds AC input |
| `indevolt.charge` / `indevolt.discharge` action `power` | W | Positive magnitude for either action | Never send a negative action magnitude |

The templates use:

```text
power_surplus = grid_export_kW - grid_import_kW
battery_surplus = power_surplus + remembered_battery_power_kW
measured_battery_power_W = battery_AC_input_W - battery_AC_output_W
```

For example, exporting 0.2 kW while charging at a remembered 1.5 kW gives an
estimated 1.7 kW of surplus before battery compensation. Importing 0.1 kW while
discharging at a remembered -1.0 kW gives an estimated -1.1 kW deficit.

The helper is the **last requested setpoint**, not a measurement of actual
battery power. The surplus estimate assumes the battery follows that request.
Communication delays, losses, SOC constraints and rejected commands can make
that assumption temporarily wrong. The boiler remains part of the household
load in this estimate.

## How battery control works

The default surplus sensor waits until both DSMR import and export states have
been unchanged for 250 ms before calculating their difference. This combines
closely spaced updates and avoids publishing intermediate combinations of old
and new values. A source that stays at zero does not need to change. This is a
settling window, not a guarantee that both states belong to the same telegram;
updates more than 250 ms apart can still produce an intermediate value. The
separate import/export example uses the same approach. CT updates are unaffected.
Reload template entities after changing this configuration.


The automation runs on changes to `sensor.power_surplus`, the power limit,
damping percentage, minimum difference or CT contribution. Optional fresh CT
updates also trigger the fast correction described below. It is event-driven,
not a fixed-rate control loop. The following steps describe the smart-meter path.

The smart-meter path calculates available battery power directly from the current
grid surplus and the remembered battery command in the same run. It does not
wait for the derived `sensor.battery_surplus`, which can update later.

1. In virtual `static` state, use grid surplus directly and treat remembered
   battery power as zero. The separate reset automation also clears the helper
   on transitions to `static` or `idle`.
2. Choose a target, in kW:
   - Force Cheap Energy on: positive power limit.
   - Surplus above 0.05 kW and SOC below 100%: charge, capped by the limit.
   - Surplus below -0.05 kW and SOC above 10%: discharge, capped by the limit.
   - Otherwise: target zero.
3. Smooth the request:

   ```text
      new_power = current + (target - current) * damping_percent / 100
      new_power = clamp(new_power, -power_limit_kW, +power_limit_kW)
   ```
4. For charging/discharging, issue a command only when the absolute difference
   between **target and current** exceeds the minimum difference. While
   `boiler_block_battery` is on, both smart-meter and CT updates may
   reduce existing positive charging power, but may not increase it or start
   charging. The block does not suppress discharge or standby.
5. When the smoothed value is within ±0.05 kW and `current != 0`, clear the
   helper and request standby. The numeric action is rounded to watts.

With current 1.0 kW, target 2.0 kW and 30% damping, the next request is 1.3 kW.
At 50% it is 1.5 kW. With 50% damping and a 100 W minimum target difference,
a difference of exactly 100 W does not trigger an update (`>` is strict).
A difference of 120 W produces a 60 W adjustment, if other conditions pass.

The virtual-state sensor marks charging above 99% SOC, discharging at or below
10%, and standby as `static`. These thresholds and the action target SOCs
(100% / 10%) are separate literals; adapt them together if needed.

## Optional fast CT assistance

The smart meter (`sensor.power_surplus`) remains the billing reference. CT
assistance uses **changes**, so a constant CT calibration offset cancels out.
It requires a CT meter at the whole-house grid connection, including the battery.

Copy the labelled `template battery_fast:` section from `configuration.yaml`
only if you use CT assistance. Its MQTT trigger requires a configured MQTT
integration; the optional PV MQTT include is not required for this trigger.
Adapt its topic (default `domoticz/in`) and signal name (default `CT:power_median` 
which relates to the median power over the last second from 
[LV-Sensors](https://SmartStateTechnology.nl/lv-sensors/) to your source.
The expected JSON payload is:

```json
  {"name": "CT:power_median", "svalue": "24.8;108.0;-206.9"}
```

Exactly three phase powers in watts are expected: positive import, negative
export. This example gives `sensor.battery_ct_surplus = 0.0741 kW`.
Messages use reception time because the payload has no measurement timestamp.
Both one-second and five-second updates fit the 15-second CT timeout. The
smart-meter freshness check uses a 120-second `last_updated` limit; it is not
an independent heartbeat check for unchanged meter values.

Set `battery_fast_weight` above 0 to enable assistance. Between commands, a
settled reference supplies:

```text
  ct_change_kW   = ct_surplus_now - ct_surplus_at_reference
  fast_target_kW = reference_command_kW + damping_fraction * weight_fraction * ct_change_kW
```

Normal power/SOC limits and the minimum difference still apply. The fast path
does not apply the full slow-meter error each second and does not add the
requested battery power to the CT change as if the battery had already obeyed.
After every changed battery command it pauses CT correction for
`battery_response_settle_seconds` (default 10 s), then takes a fresh CT reference.
The next CT changes can correct that reference. A new command restarts the wait.
The slow smart-meter controller continues during this period; it handles changes
that occur while CT assistance is waiting. This is a conservative settling-time
approximation, not a measured confirmation of battery response. If actual response
is slower than the selected time, the residual response can still affect CT control.

Useful diagnostics on `sensor.battery_fast_surplus` are `ready`, `settling`,
`status`, `weighted_load_change_kw`, `base_power_kw` and `reference`. Status is
`off`, `active`, `waiting_for_battery_response` or `waiting_for_fresh_reference`.
The sensor's displayed value is a weighted **grid surplus estimate**, not the
battery target; the automation uses its attributes for the fast command.
Stale/invalid CT data disables fast corrections without disabling slow control.
For battery-only use without MQTT, omit the fast template section and remove
its optional sensor rows from the dashboard; keep the CT contribution at 0%.

After installing the helpers and templates, reload Input numbers, Input booleans,
Template entities and Automations, or restart Home Assistant. Defaults are
starting points; tune against measured battery and grid power, not just commands.
The latest settling-time and boiler fixes pass local regression tests but still
need field validation across charging, discharging and thermostat cycles.

## Settings

| Helper (`input_number.` prefix) | Initial value | Meaning |
| --- | --- | --- |
| `battery_fast_weight` | 0% | Optional CT change contribution; 0 disables fast correction, range 0–100% |
| `battery_response_settle_seconds` | 10 s | Wait after battery command before establishing a fresh CT reference; range 1–60 s |
| `battery_power_limit` | 2400 W | Common cap for charging and discharging; range 100–3000 W |
| `battery_damping_percent` | 30% | Fraction of the target error applied each update; range 1–100% |
| `battery_min_power_difference` | 100 W | Minimum absolute target/current difference; range 0–1000 W |
| `battery_power_limit_step` | 100 W | Increment used only by the increase/decrease scripts; range 1–1000 W |
| `real_time_battery_power` | Restored state, or helper default | Internal remembered setpoint, range -3 to +3 kW; do not use as a manual power command |

A larger damping percentage responds faster. A smaller percentage smooths the
response but follows changing cloud cover or loads more slowly. A larger minimum
difference suppresses small updates; it does not filter large cloud-related
power changes. Tune one setting at a time and compare grid power and actual
battery power under similar conditions.

The step helper does **not** affect automatic damping or the native helper's
100 W arrows. Use `script.battery_power_limit_increase` and
`script.battery_power_limit_decrease`: from 2400 W, a 50 W step gives 2450/2350 W,
whereas a 200 W step gives 2600/2200 W. Scripts clamp the result to helper bounds.

An active `initial:` line sets an input number to that value whenever Home
Assistant starts, so a value changed in the UI is reset at the next restart.
For the tariff helpers, the example defaults are comments such as
`# initial: 1.869`; while the `#` is present, Home Assistant ignores that
line and restores the helper's previously saved value. Remove the `#` to make
`initial:` active and reset the helper to that value on each startup. If you
remove `initial:` entirely, Home Assistant restores the last saved state (or
uses its default for a helper with no saved state). The root file also has some
battery helpers with active `initial:` lines; those reset on startup as written.
See [input number state restoration](https://www.home-assistant.io/integrations/input_number/#restore-state).

The configured power limit is a requested limit, not a guarantee of the power
the battery will accept. Actual charge and discharge power depend on the battery,
firmware, state of charge and installation. Select a limit supported by your
equipment.

## Optional boiler and cheap-energy control

- Battery charging follows the measured P1 surplus. When total PV generation is
  available, it adds a cap at the lower of PV generation and the configured
  battery power limit; if PV generation is `unknown` or `unavailable`, that extra
  cap is skipped and P1 surplus control continues. A valid 0 W PV measurement
  still caps PV charging at 0 W. When active, the cap is enforced after damping
  and bypasses the minimum-difference filter if current charging exceeds PV.
  Force Cheap Energy and the dynamic battery price schedule bypass both the PV
  cap and damping.
- Boiler on: `battery_surplus > boiler_surplus_on_threshold` for 10 seconds,
  Force Cheap Energy turning on, or the dynamic price schedule turning on.
  `input_boolean.boiler_pv_threshold_enabled` optionally adds a minimum total-PV
  requirement, set by `input_number.boiler_pv_on_threshold`. When enabled, a valid
  0 W reading is still a measurement and fails any positive threshold. If PV data
  is missing or stale, the extra PV check is skipped and the normal surplus
  threshold still applies. Force Cheap Energy and the dynamic price schedule
  remain independent overrides. PV reports are considered stale
after 120 seconds; the time-based availability check re-evaluates once per minute.
- `input_boolean.boiler_requested_on` remembers the requested relay state.
  Only a new off-to-on **request** starts the 30-second battery block. Repeated
  on requests still call `switch.turn_on`, even with stale plug status, without
  restarting the block. A handled switch-action error does not skip block cleanup.
- Boiler off clears the virtual request before calling the switch. Any additional
  scheduled off automation you add must also clear `boiler_requested_on`.
- Reported `off`/`on` transitions synchronize the virtual state for manual use.
  Unchanged, `unknown` and `unavailable` reports do not overwrite it. It is restored
  across HA restarts; on first installation an uninitialized request is treated
  as off. This helper records intent, not confirmation that the hardware obeyed.
  A physically frozen plug may still need a manual reset.
- Boiler off: a deficit below `boiler_surplus_off_threshold` for 15 seconds,
  Force Cheap Energy ending while that deficit exists, or the dynamic price
  window ending when surplus is at or below the boiler-on threshold. The force
  and price-schedule booleans must both be off before the boiler is switched off.
- The block cleanup checks once per minute and at startup, plus after the block
  has been on for one minute. Its condition requires at least 45 seconds on.
  Its description still says 30 seconds; the actual YAML timings govern.

These are surplus-power rules, not water-temperature control. A switch reporting
on does not prove heating: inspect both switch state and measured power.
A numeric-state trigger is a threshold-crossing event, not a repeated command
while surplus stays high. Use automation traces when investigating a missed
switch action.

**Force Cheap Energy** (`input_boolean.force_cheap_energy`) remains a manual or
user-automation override. Dynamic tariff scheduling is separate and is enabled with
`input_boolean.dynamic_tariffs_enabled`. A change to Force Cheap Energy alone is
read by battery control on its next trigger; the tariff battery schedule itself is
a battery-control trigger. Both controls can request charging, but only the tariff
scheduler automatically turns its schedule booleans on and off.

## Current limitations and troubleshooting

- Missing/unknown input values are often converted with `float(0)`. This is not
  an explicit stale-data timeout or a guaranteed standby fallback. Verify meter
  availability and integration behavior before relying on unattended control.
- The remembered power helper is updated **before** the battery action. A failed
  action can leave memory different from actual power. Check action errors and
  compare the helper against measured AC input/output power.
- Changes to SOC, battery mode/state or `boiler_block_battery` do not trigger
  `battery control`. Force Cheap Energy alone is read at the next battery-control
  trigger; the dynamic battery schedule boolean does trigger it.
- `mode: single` ignores a new trigger while a run is still executing; it does
  not queue every meter update. See [automation modes](https://www.home-assistant.io/docs/automation/modes/).
- An automation's top-level on/off state is visible in the automation list or
  its `automation.*` entity. `enabled: false` on one trigger does not disable
  the entire automation.
- For a boiler that fails to heat, inspect its switch history and the trace's
  resolved switch target. A block-helper pulse alone is not confirmation that
  the plug turned on.

Use Home Assistant's configuration check and automation traces for deployment
validation. Parsing YAML outside Home Assistant cannot verify device IDs,
entity availability, integration action schemas or physical battery behavior.

## Local regression tests

```sh
python3 -m pip install -r tests/requirements.txt
python3 -m unittest discover -s tests -v
```

Tests evaluate the YAML templates and action sequences with simulated states:
CT steps, delayed battery response, timeouts, boiler blocking, frozen plug status
and communication errors. They do not replace Home Assistant configuration
validation or tests on the real integration/device.

## Credits and licensing:

If you use or adapt this integration, please credit the original project and 
link to this repository.
