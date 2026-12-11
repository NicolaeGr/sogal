# Solar-Gas Hot Water Controller: Project Design Document

Year project, Networking and Computers, UTM. Two ESP32 nodes, an MQTT broker, and a simulated physical plant.

## 1. Summary

A home has a rooftop solar water heater and an instant (tankless) gas heater. Today the household switches valves by hand, so in spring and autumn they often end up without hot water, and in summer the low-pressure, very hot solar water risks scalding.

This project builds a two-node networked controller that:

1. Keeps the water delivered to the tap at a safe setpoint (about 40-45 °C), mixing cold water into overheated solar water.
2. Decides automatically whether the water passes through the solar loop, through the gas heater as a top-up, or bypasses the roof entirely.
3. Shares sensor data and decisions between nodes over MQTT, and keeps working safely when the network or a node fails.
4. Is built and tested entirely in simulation: simulated ESP32 firmware (Wokwi or native build) plus a Python model of the house plumbing.

The central design principle: **fast, safety-relevant control stays local; slow, advisory data travels over the network.**

## 2. Goals and non-goals

### Goals

- Two ESP32 nodes communicating through an MQTT broker.
- A hybrid controller: a discrete regime state machine on top, a continuous mixing-valve controller underneath.
- Defined failure behaviour (node loss, sensor faults, broker loss), demonstrated with tests.
- A reproducible simulation with scripted scenarios and measurable results.
- Network evidence: packet captures, latency and loss tests, QoS and LWT behaviour.

### Non-goals

- Real hardware, real plumbing or real gas control. This is a design and simulation project.
- Real fluid dynamics. Hydraulics are modelled crudely.
- Replacing the hardware safety devices. A thermostatic mixing valve (TMV) is assumed to exist in the real installation.
- Machine learning beyond simple, explainable trend estimation (stretch goal).

## 3. The real-world system being modelled

### 3.1 Components

- **Solar collector and storage:** roof-mounted heater (thermosiphon-style or tank on the roof). Water heats during the day, and its pressure at the bath is low because of the small height difference.
- **Instant gas heater:** fires only when it detects sufficient flow and heats water up to its own setpoint. No tank of its own.
- **Booster pump (heat-rated):** raises pressure on the solar path when there is demand.
- **Three-way mixing valve (motorised):** blends hot solar water with cold mains water.
- **Diverter valve (motorised):** selects between "through solar loop" and "bypass, mains straight to gas heater".
- **Hardware TMV at the outlet:** passive safety device, not controlled by software.

### 3.2 Plumbing diagram (logical)

```mermaid
flowchart TD
  subgraph Roof["Roof - Node A"]
    S["Solar tank / collector"] --> SV{{"Stop valve + Node A sensors"}}
    SV --> P["Pressurizer pump"]
  end
  CM["Cold mains"] -->|fill| SD{{"Stop / drain valve"}} --> S
  subgraph Inside["Inside - Node B"]
    TMV(("TMV"))
    V{"3-way proportional valve"}
    GH["Tankless gas heater"]
    TMV -->|"tempered solar"| V
    V --> GH
  end
  P -->|hot| TMV
  CM -->|cold inlet| TMV
  CM -->|cold| V
  GH --> TAP["Taps"]
```

Cold mains feeds the roof tank through the stop/drain valve, the TMV's cold inlet, and one inlet of Node B's 3-way valve. That valve is proportional: fully on cold mains is gas only, fully on the solar side is solar with gas trim, and positions between blend the two. All water always passes through the gas heater; there is no bypass valve and no direct line to the taps. The TMV sits inside next to the valve so it shares Node B's location and needs no cold line to the roof.

### 3.3 Why an instant heater changes the design

Because the gas heater only burns what it needs, the system does not choose between heaters. Solar water is always plumbed through the gas heater, and the controller's job is to deliver the setpoint with minimum gas. The "three states" come from the water temperature and from faults, not from a heater selection.

### 3.4 TMV placement

The TMV sits on the solar line, upstream of the mixing valve and the gas heater, because the gas heater can only add heat. It cannot cool water that arrives too hot, and its internal thermostat protects the burner, not the user. Some heater manuals require a thermostatic or mixing valve before the appliance when solar inlet water can exceed about 60 °C, and some heaters will not ignite when the inlet is within about 5 °C of their setpoint ([example manual](https://Manualslib.com/manual/3421182/Bosch-830-Es.html?page=50)). The real heater's manual decides the limits used in the simulator.

The TMV is a passive clamp set above the delivered setpoint (for example 50-55 °C). Node B's mixing valve does the fine adjustment down to the 42 °C setpoint. The TMV keeps protecting the heater and the user when Node B or the network is dead.

Two hydraulic limits matter. A solar TMV needs a minimum flow of about 5 L/min and hot and cold inlet pressures within 2:1 ([Caleffi 2521 manual](https://s3.amazonaws.com/s3.supplyhouse.com/product_files/Caleffi-R29326-Install-Instructions.pdf)). The low-head roof tank is the weak side, which is why the pressurizer pump belongs on the solar line. A point-of-use TMV at the bath may also be required by local rules; it is outside the model.

### 3.5 Reference components (EU market)

These parts give the simulator realistic ratings and travel times. Rows marked "not checked" come from general knowledge, not from a datasheet read for this project, and Moldovan retail availability was not checked. Any equivalent with the same ratings works.

| Role | Reference part | Key figures | Note |
| --- | --- | --- | --- |
| Controller (A and B) | ESP32-DevKitC (ESP32-WROOM-32E) | Wi-Fi, 3.3 V logic | Not checked |
| Temperature sensors | DS18B20 waterproof stainless probe | Chip -55 to +125 °C; some probes are rated only 85 °C ([example](https://www.domadoo.fr/ro/termometru-smart/8303-apollo-automation-senzor-de-temperatura-temp-1.html)) | 4.7 kΩ pull-up; clamp to pipe or use a thermowell |
| Flow sensor | YF-S201 Hall-effect | Roughly 1-30 L/min | Not checked; verify its temperature limit and fit it after the mixing valve |
| Mixing valve and actuator | ESBE VRG 131 3-way rotary valve ([set with ARA 661](https://www.heiz24.de/Anniversary-offer-Complete-set-comprising-ESBE-mixer-and-actuator-DN32-1-1-4-Kvs-16-NEW)) with ARA 600-series 3-point actuator ([ARA 651, 60 s](https://www.ahlsell.se/en/products/heating-and-sanitation/heating/automatic-mechanisms/actuators/5396177), [ARA 661, 120 s](https://www.ahlsell.se/en/products/heating-and-sanitation/heating/automatic-mechanisms/actuators/5396178)) | Valve -10 to +130 °C; 230 V; full travel 60 s or 120 s | Travel time sets the controller's slew limit |
| Bypass valve | ESBE 3-way electric ball valve (MBA 132) or VRG 23x diverting valve ([ESBE range](https://www.weinmann-schanz.de/us/en/marken/e/esbe.html)) | 2-point actuator | Port arrangement to confirm against the open point in 3.2 |
| TMV | Caleffi 521 / 2521 series solar TMV ([manual](https://s3.amazonaws.com/s3.supplyhouse.com/product_files/Caleffi-R29326-Install-Instructions.pdf)) | Hot inlet to 100 °C; min flow about 5 L/min; inlet pressure ratio up to 2:1; min 0.2 bar | Check the EU model code |
| Pressurizer pump | Heat-rated domestic booster pump with flow switch (Grundfos, Wilo, DAB ranges) | Must be rated above solar water temperature | Not checked; add dry-run protection |
| Gas heater | The home's existing instant heater (Ariston, Bosch, Junkers class) | Max inlet temperature, min ignition flow | Take both from its manual |
| Valve drivers | Opto-isolated relay module, 10 A, 2 channels per 3-point valve | 230 V AC | Not checked; software interlock so both never close together |
| Broker host | PC or Raspberry Pi running Mosquitto in Docker |  |  |

## 4. Operating regimes

| Regime | Condition | Solar path (stop valve, pump, TMV) | 3-way valve | Gas heater |
| --- | --- | --- | --- | --- |
| SOLAR\_BLEND | Solar water hotter than setpoint plus margin | Open; pump on during demand | Blends solar with cold mains to hit the setpoint | Idle (inlet already hot enough) |
| SOLAR\_TRIM | Solar water between minimum useful temperature and setpoint | Open; pump on during demand | Fully on the solar side | Fires to top up |
| GAS\_BYPASS | Solar water too cold, frost or drain procedure, or any fault | Pump off | Fully on cold mains | Fires to the full setpoint |
| FAULT | Critical sensor or logic fault | Same as GAS\_BYPASS, latched | Fail-safe position (cold mains) | Fires |

FAULT is behaviourally the same as GAS\_BYPASS in actuator terms, but it is a distinct state because it latches, raises an alert and requires conditions to clear before leaving.

### 4.1 Fail-safe positions (unpowered / unknown)

- Bypass valve: solar path closed (gas path).
- Mixer: position that does not feed unmixed overheated water (defaults to cold-biased).
- Pump: off.

The principle: if the controller dies, the household still has hot water from gas and nobody gets scalded.

## 5. System architecture

```mermaid
flowchart LR
  A["Node A\nroof sensors"] <-->|MQTT| BR[("Mosquitto broker")]
  B["Node B\n3-way valve, pump, regimes"] <-->|MQTT| BR
  SIM["Plant simulator\n(Python)"] <-->|"sim/ topics"| BR
  DASH["Dashboard\n(optional)"] -->|subscribe| BR
```

### 5.1 Components

- **Node A (ESP32, roof):** reads collector temperature, tank outlet temperature, ambient temperature; optionally a light sensor as an irradiance proxy. Publishes periodically. Reports its health with heartbeat and Last Will.
- **Node B (ESP32, valves):** reads cold-inlet, hot-inlet, post-mix and outlet temperatures and flow. Runs the regime state machine and the mixing controller. Drives diverter, mixer and pump. Also publishes all of its readings and state.
- **Broker (Mosquitto):** runs in Docker. Authentication, ACLs, optional TLS.
- **Plant simulator (Python):** the virtual world. Publishes sensor values on behalf of both nodes in simulation mode, receives actuator commands, advances the physics.
- **Dashboard (optional):** time-series view of temperatures, regime and valve position over the day or week.

### 5.2 Design rules

1. Node B's mixing loop never depends on the network. It uses only locally-read sensors.
2. Regime decisions may use data from Node A, but have a timeout and a safe fallback.
3. Every actuator command has a defined safe state.
4. Every message has a timestamp and a sequence number so staleness is detectable.
5. The simulator is the only component that "knows" the true physical state. Firmware only sees sensor readings, including faulty ones.

## 6. Firmware design (C++ / Arduino framework on ESP32)

### 6.1 Build targets

A single codebase with build flags:

- `SIMULATED_SENSORS=1`: sensor values come from MQTT topics published by the simulator, and actuator commands are published to MQTT instead of driving GPIO.
- `SIMULATED_SENSORS=0`: real driver code (DS18B20, flow sensor pulses, relay/servo outputs). Optional, and can be stubs if no hardware is used.

Suggested toolchain: PlatformIO with the Arduino framework. For testing without a board, use Wokwi for the ESP32 and Wi-Fi, and a native (PC) build of the pure-logic modules for unit tests.

### 6.2 Modules

Keep pure logic separate from hardware and networking, so it can be unit-tested on a PC.

| Module | Responsibility | Depends on hardware/network? |
| --- | --- | --- |
| `sensors` | Read, filter and validate temperatures and flow; flag faults (-127, NaN, out of range, stuck) | Yes (abstracted behind an interface) |
| `filter` | Median/moving-average filtering | No |
| `regime_fsm` | Regime state machine with hysteresis and minimum dwell time | No |
| `mixer_ctrl` | Mixing-valve controller (PI with deadband, slew limit, anti-windup) | No |
| `safety` | Over-temperature cutoff, sensor-fault handling, watchdogs | No |
| `actuators` | Diverter, mixer, pump output (GPIO/PWM or MQTT command in sim) | Yes (abstracted) |
| `net_mqtt` | Connection, reconnect with backoff, publish/subscribe, LWT | Yes |
| `protocol` | Topic names, JSON encode/decode, schema version | No |
| `timekeeper` | NTP sync, monotonic timestamps | Yes |
| `predictor` (stretch) | Trend and time-to-threshold estimate | No |
| `main` | Task scheduling, wiring the modules together | Yes |

### 6.3 Task structure (FreeRTOS or cooperative loop)

| Task | Period | Notes |
| --- | --- | --- |
| Sensor sampling | 1 s | Node B; Node A can use 5 s |
| Mixer control | 1 s (B only) | Fixed period so PI gains stay meaningful |
| Regime FSM evaluation | 5 s | Slow; uses tank data from A |
| Telemetry publish | 5 s | Plus an immediate publish on state change |
| Heartbeat | 5 s | Node A and B both |
| Network maintenance | continuous | Reconnect with exponential backoff |

The mixer task must keep running when the network is down. Network code must never block it (no blocking `connect()` in the control task).

## 7. Control design

### 7.1 Regime state machine

Inputs: tank outlet temperature `T_tank` (from A, validated and fresh), cold inlet `T_cold`, outlet temperature `T_out`, flow `F`, node-A health, mode override, fault flags.

Parameters (initial values, tune in simulation):

- `T_set` = 42 °C (delivered setpoint)
- `T_blend_enter` = `T_set` + 5 °C, `T_blend_exit` = `T_set` + 2 °C
- `T_trim_enter` = `T_set` - 12 °C (minimum useful solar temperature), `T_trim_exit` = `T_set` - 15 °C
- Minimum dwell time in any state: 120 s (prevents rapid cycling)
- Node-A data timeout: 30 s without fresh data triggers fallback

Transitions:

- GAS\_BYPASS to SOLAR\_TRIM: `T_tank` above `T_trim_enter` for a continuous period (for example 60 s).
- SOLAR\_TRIM to SOLAR\_BLEND: `T_tank` above `T_blend_enter`.
- SOLAR\_BLEND to SOLAR\_TRIM: `T_tank` below `T_blend_exit`.
- SOLAR\_TRIM to GAS\_BYPASS: `T_tank` below `T_trim_exit`.
- Any to GAS\_BYPASS: Node A heartbeat timeout, stale tank data, frost condition (ambient below threshold), manual override.
- Any to FAULT: critical sensor fault on Node B, outlet over-temperature, actuator feedback mismatch.
- FAULT exit: conditions clear for a minimum time and, optionally, a manual reset.

The two thresholds per boundary give hysteresis, and the dwell time prevents switching more often than valves can physically respond.

### 7.2 Mixing-valve controller

Goal: hold `T_out` at `T_set` by adjusting the mix ratio, without making the valve flutter.

Controlled variable: `T_out` (post-mix, measured at Node B). Manipulated variable: mixer position `u` in 0-100 % (0 = all cold, 100 = all hot).

Approach: **PI control with feedforward, and anti-flutter measures.**

1. **Feedforward:** estimate the ideal ratio from the mixing equation: `u_ff = (T_set - T_cold) / (T_hot - T_cold)`, clamped to 0-1. This gets close immediately, and the PI term only corrects the remainder.
2. **PI correction:** `u = u_ff + Kp*e + Ki*integral(e)`, where `e = T_set - T_out`.
3. **Deadband:** if `|e|` is below about 0.5 °C, do not move the valve.
4. **Minimum step:** ignore commands smaller than the valve's resolution (about 1-2 %).
5. **Slew-rate limit:** limit the change per second (a real ARA 651 actuator needs 60 s for full travel, about 1.7 % per second; an ARA 661 needs 120 s, about 0.8 % per second) to mimic a real motorised valve and to avoid hunting.
6. **Anti-windup:** stop integrating when `u` is saturated or the slew limit is active.
7. **Sensor smoothing:** median-of-3 then exponential filter on `T_out`. Account for the sensor's transport delay (the thermal lag between valve and sensor) when choosing gains, since too-high gains cause oscillation.
8. **Flow gating:** do not integrate when flow is near zero (no water moving means the sensor reading is stale).

The derivative term is deliberately omitted because temperature sensors are noisy and the process is slow.

Tuning method: step-response tests in the simulator, then adjust `Kp`, `Ki` to meet targets (overshoot under 2 °C, settling under about 30 s, no sustained oscillation).

### 7.3 Safety layer

- **Hard cutoff:** if `T_out` exceeds a limit (for example 50 °C) for more than a few seconds, force the mixer cold-biased and raise FAULT.
- **Sensor sanity:** reject readings outside -10 to 110 °C, -127 (DS18B20 disconnected), NaN, and values frozen for too long while flow is present.
- **Plausibility checks:** the post-mix temperature must lie between cold and hot inlet temperatures (with tolerance). If not, a sensor is suspect.
- **Watchdog:** if the control task stops running, hardware watchdog resets the node, which starts in fail-safe positions.
- **Actuator timeouts:** a valve command that does not reach its position in a given time is a fault.

## 8. Networking design

### 8.1 Broker

- Eclipse Mosquitto in Docker.
- Per-client credentials (`node_a`, `node_b`, `sim`, `dashboard`).
- ACLs: Node A can publish only under `home/solar/#`; Node B under `home/valves/#`; only `sim` publishes under `sim/#`; dashboard is read-only.
- TLS on port 8883 (self-signed CA), plain 1883 for early development.

### 8.2 Topic tree

```
home/solar/tank/temp            (A -> all)   tank outlet temperature
home/solar/collector/temp       (A -> all)   collector temperature
home/solar/ambient/temp         (A -> all)   ambient temperature
home/solar/status               (A -> all)   online/offline + heartbeat (LWT here)

home/valves/cold/temp           (B -> all)
home/valves/hot/temp            (B -> all)
home/valves/mix/temp            (B -> all)   post-mix, controlled variable
home/valves/outlet/temp         (B -> all)   after gas heater
home/valves/flow                (B -> all)
home/valves/state               (B -> all)   regime, mixer %, diverter, pump (retained)
home/valves/status              (B -> all)   online/offline + heartbeat (LWT here)

home/control/setpoint           (UI -> B)    retained
home/control/mode               (UI -> B)    auto / force_gas / force_solar (retained)

sim/sensors/<node>/<sensor>     (sim -> node)   simulated sensor input
sim/actuators/<node>/<name>     (node -> sim)   actuator commands
sim/inject/<fault>              (test -> sim)   fault injection
```

If the number of topics per reading feels heavy, combine readings into one JSON message per node (see below). Pick one style and keep it for the whole project.

### 8.3 Message schema (JSON, version 1)

Telemetry from Node A:

```json
{
  "v": 1,
  "node": "A",
  "seq": 1042,
  "ts": "2026-12-09T14:30:05Z",
  "uptime_s": 86400,
  "tank_c": 51.3,
  "collector_c": 68.9,
  "ambient_c": 14.2,
  "quality": {"tank": "ok", "collector": "ok", "ambient": "ok"}
}
```

State from Node B:

```json
{
  "v": 1,
  "node": "B",
  "seq": 5521,
  "ts": "2026-12-09T14:30:05Z",
  "regime": "SOLAR_BLEND",
  "setpoint_c": 42.0,
  "out_c": 42.4,
  "mixer_pct": 63,
  "diverter": "solar",
  "pump": true,
  "flow_lpm": 6.2,
  "faults": []
}
```

Status (heartbeat and LWT):

```json
{"v": 1, "node": "A", "online": true, "seq": 77, "ts": "..."}
```

The LWT payload is the same shape with `"online": false`.

Rules: timestamps in UTC ISO-8601, temperatures in °C, units in field names, a `v` field for schema evolution, and `seq` to detect lost or duplicate messages.

### 8.4 QoS and retain policy

| Data | QoS | Retained | Reasoning |
| --- | --- | --- | --- |
| Periodic telemetry | 0 | No | Frequent, loss-tolerant; the next sample replaces it |
| Regime state, setpoint, mode | 1 | Yes | New subscribers (and a rebooted node) must get the latest value immediately |
| Status / heartbeat / LWT | 1 | Yes | Reliable "is it alive" information |
| Actuator commands (sim) | 1 | No | Must arrive; stale commands must not be replayed |
| Fault injection | 1 | No | One-shot events |

The report should explain each choice. QoS 2 is not needed here, and saying why is a good point to make.

### 8.5 Liveness and failure handling

- **Last Will and Testament:** each node registers an LWT on its status topic. If it disappears without a clean disconnect, the broker publishes `online: false`.
- **Heartbeat:** every 5 s. LWT does not detect a hung node that is still connected, so a heartbeat timeout (for example 15 s) is also needed.
- **Keep-alive:** set MQTT keep-alive (for example 15 s) so the broker detects dead connections quickly.
- **Reconnect:** exponential backoff with jitter, non-blocking.
- **Staleness:** Node B treats any Node A value older than 30 s as invalid.
- **Fallback:** on Node A loss or stale data, Node B moves to GAS\_BYPASS while continuing local mixer control.
- **Broker loss:** Node B behaves as if A is lost, keeps running locally, and resumes when the broker returns.

### 8.6 Time

NTP sync on each node for timestamps. Control timing uses the monotonic clock (`millis()`), never wall-clock time, so an NTP jump cannot disturb the controller.

## 9. Plant simulator (Python)

The simulator replaces the physical world. It does not need to be exact, but it must be physically plausible and deterministic when seeded.

### 9.1 Models

- **Sun and ambient:** solar irradiance as a clipped sine over the day, with cloud noise (random multiplicative dips); ambient temperature as a daily sine plus seasonal offset.
- **Collector and tank:** lumped thermal model. Tank temperature changes with absorbed solar power, heat loss to ambient, and water drawn from it (replaced by cold mains water). `dT/dt = (P_solar - UA*(T - T_amb) - m_dot*cp*(T - T_cold)) / (m*cp)`
- **Mains cold temperature:** seasonal constant (for example 10-18 °C).
- **Usage profile:** scripted draws (e.g. morning short, afternoon long shower, evening dishes) with randomness; flow in L/min.
- **Flow vs head pressure:** simplified: `flow = f(head, pump_on, valve_positions)`. Low head on the solar path gives low flow, the pump adds a fixed boost.
- **Mixing:** `T_mix = x*T_hot + (1-x)*T_cold`, where `x` is the mixer position, with a first-order lag plus transport delay before the sensor sees the change.
- **Gas heater:** fires only if flow exceeds the ignition threshold; raises water to its setpoint, limited by maximum power (so at high flow it cannot reach the setpoint); refuses to fire (or trips) when inlet exceeds its maximum temperature.
- **Valve dynamics:** motorised valves move at a limited rate; diverter has a travel time.
- **Sensor model:** true value plus noise, quantisation (DS18B20 steps of 0.0625 °C), optional bias and drift.

### 9.2 Interfaces

- Publishes sensor values on `sim/sensors/...` at the sampling rate.
- Subscribes to `sim/actuators/...` and applies commands each step.
- Subscribes to `sim/inject/...` to trigger faults.
- Supports **time acceleration** (for example 60x or faster) so a simulated week runs in minutes. Firmware timing must be tolerant of this, or the simulator must publish a virtual clock; decide this early (see open decisions).
- Logs everything to CSV for analysis.

### 9.3 Fault injection

| Fault | Effect |
| --- | --- |
| Sensor disconnected | Reading becomes -127 |
| Sensor stuck | Value frozen |
| Sensor drift/bias | Constant offset or slow ramp |
| Mixer stuck at position | Valve ignores commands |
| Diverter stuck | Valve ignores commands |
| Pump dead | No pressure boost |
| Node A silent | Stops publishing (clean or unclean) |
| Network degradation | Latency, loss, jitter (via tc netem or Toxiproxy) |
| Broker down | Container stopped and restarted |
| Gas heater refuses to fire | No ignition |

## 10. Prediction and soft logic (stretch goals)

Attempt only after the baseline works end to end.

1. **Time-to-threshold estimate:** fit a linear regression over the last N tank-temperature samples to estimate when `T_tank` will cross `T_trim_exit` or `T_blend_exit`. Use it to switch regime early (pre-emptive BLEND to TRIM).
2. **Usage profile:** per-hour-of-day moving average of water draw, used to anticipate drawdown of the tank.
3. **Pre-mixing:** if the collector temperature is rising quickly late in the morning, bring the mixer into a protective position early.
4. **Soft thresholds:** replace sharp thresholds with a smooth blending of the mixer position across a temperature band.

Evaluation: run identical simulated days (same seeds) with the plain state machine and the predictive version. Compare:

- gas energy used,
- time spent with outlet below setpoint (comfort loss),
- peak outlet temperature (safety),
- number of valve switches (wear).

Report honestly if the predictive version does not win. A well-measured negative result still counts.

## 11. Testing and evaluation plan

### 11.1 Levels

1. **Unit tests (PC, native build):** `filter`, `regime_fsm`, `mixer_ctrl`, `safety`, `protocol`. Table-driven tests for state transitions and hysteresis.
2. **Integration tests:** one node plus broker plus simulator.
3. **System tests:** both nodes, scripted scenarios, automatic pass/fail checks against logged CSV.
4. **Network tests:** latency, loss, reconnect, broker restart, with packet captures.

### 11.2 Scenario table

| # | Scenario | Expected behaviour |
| --- | --- | --- |
| 1 | Summer afternoon, hot tank, no controller | Outlet exceeds safe limit (baseline for comparison) |
| 2 | Same day with controller | Outlet holds setpoint within tolerance |
| 3 | Spring day, tank drops during evening use | Smooth transition BLEND, TRIM, GAS\_BYPASS with no valve chatter |
| 4 | Cold winter morning | Stays in GAS\_BYPASS; frost rule respected |
| 5 | Node A killed (unclean) | LWT fires, B goes to GAS\_BYPASS, mixer loop continues |
| 6 | Node A hung (connected but silent) | Heartbeat timeout detected, same fallback |
| 7 | Broker restarted | Nodes reconnect, retained state restored, no unsafe actuator state |
| 8 | Mixer stuck hot | Over-temperature cutoff, FAULT, alert |
| 9 | Outlet sensor reads -127 | Sensor fault detected, safe fallback |
| 10 | Pump dead | Low-flow detection, gas heater ignition issue flagged |
| 11 | 20% packet loss, 300 ms latency | Control quality unchanged (mixer is local); state sync degrades gracefully |
| 12 | Cloud passes, tank temperature swings | No oscillation between regimes (hysteresis and dwell work) |

### 11.3 Metrics

- Outlet temperature: mean error, max overshoot, time within ±2 °C of setpoint.
- Gas energy used per simulated day.
- Number of valve movements and regime changes per day.
- Fault detection time and recovery time.
- MQTT: end-to-end latency, message loss, reconnect time.

### 11.4 Evidence to keep for the report and defence

Demo video, Wokwi screenshots, Wireshark captures (connect, publish, LWT, QoS 1 acknowledgements), result tables and plots, and the CSV logs behind them.

## 12. Repository structure

```
solar-gas-controller/
  docs/                 this document, diagrams, report
  broker/               docker-compose.yml, mosquitto.conf, acl, certs/
  firmware/
    platformio.ini
    src/                main.cpp and hardware-facing code
    lib/
      regime_fsm/  mixer_ctrl/  safety/  filter/  protocol/
    test/               native unit tests
  simulator/
    plant/              models (tank, mixer, gas heater, sun)
    scenarios/          scripted days and fault injections
    run_scenario.py
    analyze.py          metrics and plots
  dashboard/            Node-RED flow or Grafana config
  captures/             pcap files
  results/              CSV logs, plots
```

## 13. What to decide and draw before writing code

These artifacts are small but they stop the code from drifting. Do them in this order.

1. **Plumbing diagram** (section 3.2), final version. Every sensor and actuator is named on it.
2. **Sensor and actuator list** with name, node, unit, range, sample rate, fault value, and fail-safe state.
3. **Topic tree and message schema** (sections 8.2 and 8.3), frozen as v1.
4. **Regime state-machine diagram** with every transition labelled by condition (section 7.1).
5. **Mixer controller block diagram:** feedforward plus PI, deadband, slew limiter, anti-windup, filters (section 7.2).
6. **Sequence diagrams** for: startup, normal telemetry, Node A death (LWT), broker restart.
7. **Fail-safe table:** each fault, how it is detected, what the system does, how it recovers.
8. **Simulator model equations and parameter table** with units and default values.
9. **Time handling decision** for accelerated simulation (open decision below).
10. **Test scenario list** with pass/fail criteria (section 11.2).

Once 1-4 are settled, the firmware can start, since the pure-logic modules depend only on those.

## 14. Implementation phases

| Phase | Deliverable | Done when |
| --- | --- | --- |
| 0 | Broker in Docker, MQTT Explorer connected | Two test clients exchange messages |
| 1 | Protocol module and node skeletons | Both nodes publish schema-valid JSON in Wokwi |
| 2 | Plant simulator v1 (tank, sun, usage) | Simulated day produces plausible curves |
| 3 | Regime state machine and unit tests | All transitions tested, no chatter in scenario 12 |
| 4 | Mixer controller and tuning | Scenario 2 meets targets |
| 5 | Failure handling (LWT, heartbeat, fault states) | Scenarios 5-10 pass |
| 6 | Network tests, captures, TLS and auth | Scenario 11, evidence collected |
| 7 | Dashboard (optional) | Day/week view of temperatures and regime |
| 8 | Prediction (stretch) | Comparison table plain vs predictive |
| 9 | Report and demo | Writeup, video, defence slides |

Phases 0-6 form the complete, defensible project. Phases 7-8 are bonus.

## 15. Open decisions

1. **Accelerated time:** the firmware uses real `millis()`. Options: (a) run the simulator in real time for demos and use short scenario windows; (b) scale all firmware timing by a configurable factor in simulation builds; (c) have the simulator publish a virtual clock that the firmware uses in simulation builds. Option (b) or (c) is needed for week-long runs.
2. **Sensor transport in simulation:** Wokwi cannot easily reach a broker on your own machine without its private gateway. Alternatives are a public test broker for demos, or running the firmware's logic as a native PC build that talks to the local broker for the long automated runs. Check current Wokwi documentation.
3. **Single JSON message per node versus one topic per sensor.** One message is simpler and atomic; separate topics are easier to inspect.
4. **Mixer valve type:** servo-like position control (simple) or relay-driven open/close motor with timing (more realistic and harder).
5. **Where the regime decision lives:** this document puts it on Node B (the valve node). Putting it on Node A is possible but then B depends on A for safety decisions, which contradicts design rule 1.
6. **Gas heater limits:** maximum inlet temperature and minimum ignition flow for the real unit (check the manual) and set the simulator parameters accordingly.

## 16. Report outline

1. Problem and real-world context
2. Requirements and assumptions
3. System architecture and plumbing
4. Control design (regimes, mixer, safety)
5. Network design (topics, schema, QoS, LWT, security)
6. Simulation setup and models
7. Test scenarios and results
8. Network measurements
9. Prediction experiment (if done)
10. Limitations and what real deployment would require (hardware TMV, certified gas safety, real sensors and valves)
11. Conclusions

## 17. Honest limitations to state

- Parameters are assumed, not measured from a real installation.
- The simulator is a simplified model; real thermal and hydraulic behaviour is more complex.
- Software control does not replace hardware safety devices, and a real deployment would need them and professional gas and plumbing work.
