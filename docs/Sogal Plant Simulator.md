# Sogal Plant Simulator and Control Room

Status: design and implementation note. Companion to `Solar-Gas Hot Water
Controller Project Design Document.md`. Where this file and the design document
disagree about the simulator, this file wins.

## Purpose

The plant simulator is the physical world. It owns every temperature, flow and
pressure the firmware ever sees, plus the actuator positions. It runs a day and
night cycle with day-to-day variance, so scenarios behave like a real
installation across a week, not a canned recording. A web page over the same
process is the control room: live system state on one side, manual controls and
fault injection on the other.

## The firmware is pin-based, always

There is **no simulation build** of the firmware. Node A and Node B read sensors
and drive relays through GPIO exactly as on a board. The simulator is attached
to the emulated chips **at the pin level**, so the firmware cannot tell a
simulated run from a real one. Nothing about the control code, the drivers or
the MQTT traffic changes between the two.

This replaces the design document's `SIMULATED_SENSORS=1` idea. That idea fed
sensor values over MQTT and published actuator commands to MQTT topics, which
would make the simulated firmware a different program from the real one and
would put the physical world on the broker. It does not. The physical world is
wired to the pins.

MQTT carries only what the two ESPs say to each other and to observers:
regime, telemetry, status, LWT, setpoint. It never carries sensor readings or
actuator commands between the plant and the firmware.

## How pins are driven: co-simulation

`esp-emu --cosim-tcp HOST:PORT` serves the co-simulation bus of
`proto/esp_cosim.proto` on a socket. A Python process connects and registers
what it owns:

- **Drives sensor inputs.** `GpioDrive` for a logic level, `PulseDrive` for a
  timed waveform on one pin (a 1-Wire slot sequence, a Hall-effect flow pulse),
  `AnalogDrive`/`AnalogWave` for an ADC pad.
- **Watches actuator outputs.** A `GpioClaim` with `watch_pins`/`edge_pins`
  delivers every transition of the relay pins the firmware drives,
  stamped with emulated time.
- **Answers bus transactions.** An `I2cClaim` on an address makes the emulator
  ask the plant for each I2C transaction (`BusRequest`), and the plant replies
  (`BusReply`) as the device would.
- **Holds the clock (optional).** A `TimeClaim` makes the chip run only as far
  as the plant grants, so the plant's physics loop and both emulators advance
  in step and a run is repeatable.

Each connection is one device, or a board of several registered together. The
plant opens one connection to Node A and one to Node B; both are handled by the
same process and the same in-memory world.

The transport is the one `esp-emu` serves on `--cosim-tcp`: a length-prefixed
frame carrying a 16-bit topic and the protobuf message body. The plant uses
the emulator's own dependency-free Python client (`tools/cosim_tcp` upstream,
vendored under `plant/cosim_tcp/`), which encodes and decodes the few messages
the bridge needs by hand. No protobuf runtime, no `protoc`, no generated code.
The wire format is checked against the emulator's `proto/esp_cosim.proto` at
`Register` time by the protocol version, so a mismatch is refused rather than
silently misread.

## Running it

Build the merged images once, then start both emulators and the plant:

```sh
./scripts/run-sim.sh --rate 1 --seed 1
```

The script builds both nodes, runs `merge-emu.sh` for each, starts two
`esp-emu` instances with `--cosim-tcp` on ports 5591 and 5592, and starts
`python -m sogal_sim.bridge`. Ctrl-C stops all three. `make sim` is the same
thing without arguments. The bridge holds each chip's clock (`TimeClaim`), so
the firmware cannot boot past registration and miss its sensors; time is
granted in 10 ms quanta, paced to real time by default.

The same process serves the control room. It prints its address at start-up,
by default <http://127.0.0.1:8080/>. The page is server-rendered with htmx
(vendored in `plant/sogal_sim/static/`), so there is no client build step.

```sh
./scripts/run-sim.sh --rate 1 --seed 1            # start 14:00, web UI on :8080
./scripts/run-sim.sh --start-time 16:00          # start with an afternoon tank
./scripts/run-sim.sh --start-random              # uniform 11:00-17:00
./scripts/run-sim.sh --start-window 13:00-16:00  # different random window
./scripts/run-sim.sh --no-usage                  # tank keeps the same water
./scripts/run-sim.sh --web-port 8090             # another port (0 = no UI)
./scripts/run-sim.sh --broker 10.0.0.5           # non-default broker
./scripts/run-sim.sh --no-mqtt                   # plant only, no display mirror
```

A run does not start at midnight with cold water. The plant **burns the day
in**: it resets, then steps its own physics from dawn to the chosen start
time, so the heater is hot because the sun heated it, not because a
temperature was injected. The morning draw happens on the way when usage is
on. This keeps the history honest at the pin level; nothing is faked on MQTT.
The control room's **start at** field does the same on a live run.

## Architecture

```mermaid
flowchart LR
  A["esp-emu Node A\n(pin I/O)"] <-->|"cosim: GPIO/ADC"| P
  B["esp-emu Node B\n(pin I/O)"] <-->|"cosim: GPIO/ADC/I2C"| P
  A <-->|"MQTT sogal/..."| BR[("Mosquitto")]
  B <-->|"MQTT sogal/..."| BR
  subgraph P["sogal-sim (one process)"]
    PHYS["Physics loop\n(day/night, tank, mixer)"]
    DEV["Board models\nA-side + B-side"]
    WEB["Web control room"]
    PHYS <--> DEV
    PHYS <--> WEB
  end
  BR -. subscribe, display only .-> P
  OP["Operator"] <-->|WebSocket| WEB
```

The physics loop is the only writer of the physical state. The board models
translate that state onto pins and bus transactions. The web UI reads the same
state object. MQTT is subscribed only to show what the ESPs _report_ next to
what the plant _knows_, for the control room.

## One system, even if it has parts

The plant is one logical system. It runs as one process that opens both cosim
connections, serves one web page, and keeps one clock. If it is ever split into
two OS processes (physics and web), a supervisor starts them together, state
passes over one internal channel, and the operator still sees one system. The
rule: one plant, one clock, one authority; never two copies of the physical
state that can disagree.

## Pin map

Pins are the contract between firmware and plant, so they are fixed in one
place and read by both: `plant/sogal_sim/board.py` and
`firmware/lib/Board/src/board.h` carry the same numbers.

| Node | Signal                          | Direction (chip) | Kind       | Plant side                           | GPIO           |
| ---- | ------------------------------- | ---------------- | ---------- | ------------------------------------ | -------------- |
| A    | tank temperature                | in               | I2C        | `I2cClaim` 0x48                      | SDA 21, SCL 22 |
| A    | collector temperature           | in               | I2C        | `I2cClaim` 0x49                      | SDA 21, SCL 22 |
| A    | ambient temperature             | in               | I2C        | `I2cClaim` 0x4A (TMP117; SHT31 0x44) | SDA 21, SCL 22 |
| A    | irradiance (optional)           | in               | I2C        | `I2cClaim` 0x23 (BH1750)             | SDA 21, SCL 22 |
| B    | cold/hot/mix/outlet temperature | in               | I2C        | four `I2cClaim`, 0x48–0x4B           | SDA 21, SCL 22 |
| B    | flow                            | in               | GPIO pulse | `PulseDrive`                         | 34             |
| B    | mixer open relay                | out              | GPIO       | watched pin                          | 25             |
| B    | mixer close relay               | out              | GPIO       | watched pin                          | 26             |

The plant turns the two relay pins into a valve direction and integrates the
3-way valve's true position at the actuator's travel rate, independent of the
firmware's own estimate, so a stuck relay or a wrong estimate is observable.

## Device models, easiest first

1. **Relays** — watch the pins, integrate valve position. Trivial.
2. **Flow sensor** — `PulseDrive` a square wave whose frequency maps to L/min.
   Easy; the firmware counts edges.
3. **I2C temperature sensors** — `I2cClaim` per address, answer `BusRequest`
   with the register the firmware reads. Straightforward and robust.
4. **DS18B20 on 1-Wire (optional)** — model the reset/presence/search/convert/read
   scratchpad slots with `PulseDrive`. Doable but the hardest piece: the
   master's microsecond timing against edges placed within one peripheral tick
   (~1.6 µs). Several probes on one wire also need the ROM search.
5. **ADC sensors** — `AnalogDrive`. Easy if any analog reading is used.

## Temperature sensor bus (resolved)

The design document originally listed DS18B20 (1-Wire) for waterproof probes.
Emulating 1-Wire at the pin level is the hardest device in the plant and the
most likely to be timing-fragile. The project uses **I2C temperature sensors**
(TMP117; MCP9808 as the budget option) on both real and simulated hardware, so
the firmware is identical in both cases and the plant answers each sensor with
a plain `BusRequest`. The YF-S201 pulse flow sensor is kept because there is no
cheap I2C equivalent; it is emulated with `PulseDrive`. The mixer relays stay
on GPIO. DS18B20 remains an optional later addition if 1-Wire fidelity is
wanted.

## Physics loop

Fixed step, default 1 s of simulated time. Deterministic when seeded.

- **Sun and ambient.** Irradiance as a clipped daily sine with cloud noise;
  ambient as a daily sine plus seasonal offset. Each simulated day reseeds a
  small per-day bias so no two days are identical. The default tuning is a
  summer day (sunrise 06:00, sunset 20:00, peak ~950 W/m²).
- **Solar heater.** The roof panel that holds the water and heats it. It is
  modelled as a stack of water slugs, top to bottom, not a single average
  temperature. The sun heats the water directly. Drawing from the top and
  refilling cold mains at the bottom builds a thermocline, so after a draw the
  outlet stays hot while the inlet is cold. Natural convection is a full-mix of
  any hot-below-cold inversion plus a small vertical conduction. Sized for the
  experiment: 2.5 m² of heater area holding 120 l.
- **Pressure tank and pump.** The heater is vented, with a relief valve at the
  top. Hot water leaves the top and a pump pushes it into a small pressure tank
  (a bladder with an air cushion) that supplies the house at pressure. The tank
  tracks the heater top with a short lag. The pump is cut by a pressure switch,
  not by the firmware, and has no thermal effect here because flow is set by
  usage, not head.
- **Mains cold.** A summer constant with a slight night dip: 18 °C mean and
  about ±0.6 °C over the day, coldest around 05:00. It never dominates the
  heater energy balance.
- **Usage.** Scripted draws with randomness (morning, midday, evening); flow
  in L/min. The operator can turn the schedule off and can hold a manual tap
  open, which produces a real flow the flow sensor sees. With all draws off
  the heater keeps the same water and heats faster.
- **Domestic chain.** The TMV clamps the solar line at 48 °C (first-order lag),
  the 3-way valve blends that tempered water with cold mains, and the gas
  heater tops it up. Each stage is a first-order lag, so the mix and outlet
  sensors read values that trail the water leaving the heater.
- **Gas heater.** Fires above the ignition flow; raises the water toward its
  setpoint limited by power; refuses when inlet is too hot. It also does not
  ignite when the inlet is within 5 °C of its own setpoint (a real heater's
  short-cycle lockout), so it stays off while the mixer blends solar water
  down to the delivery setpoint.
- **Valve dynamics.** The 3-way valve moves at the actuator's travel rate,
  integrated from the relay pins the firmware drives.

## Control room (web)

One page, served by the plant process and updated at 1 Hz. The live panels are
server-rendered HTML fragments fetched by htmx (`hx-get="/fragment/live"`,
`hx-trigger="every 1s"`); operator controls POST and the server returns the
updated control fragment. No client framework, no build step; htmx is the
single vendored file `static/htmx.min.js`. It is a local lab tool.

- **System view.** Heater (top/mean/bottom/profile), tank, ambient,
  hot/cold/mix/outlet temperatures, flow, valve %, regime, setpoint,
  estimated gas energy, and a rolling temperature chart. Values are the plant's truth; the ESPs' own reported
  values are shown beside them so drift between truth and report is visible.
- **Manual inputs.** Change setpoint (publishes `sogal/control/setpoint`,
  retained, QoS 1), nudge ambient or irradiance, pause, resume, step one
  physics step, change the emulated rate, burn the day in to a chosen time
  (or a random 11:00–17:00 start), switch the household draw schedule on or
  off, and hold a manual tap open. The live strip shows flow and tap state.
- **Fault injection.** Sensor disconnected, sensor stuck, valve stuck (ignore
  the relay pins), gas heater refuse-to-fire. Faults act on the
  plant or on the pins, never by faking an MQTT message.

HTTP surface (JSON or htmx form posts):

| Method | Path                 | Body                                                                                                                       |
| ------ | -------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/`                  | the page                                                                                                                   |
| GET    | `/fragment/live`     | live dashboard fragment                                                                                                    |
| GET    | `/fragment/controls` | operator control fragment                                                                                                  |
| GET    | `/api/state`         | truth, sensors, reported, clock, faults                                                                                    |
| POST   | `/api/setpoint`      | `{"value": 42.0}` (30..60)                                                                                                 |
| POST   | `/api/clock`         | `{"action": "pause"\|"resume"\|"step"\|"rate"\|"seek"\|"seek-random", "rate": 4, "tod": "15:00"}`                          |
| POST   | `/api/nudge`         | `{"ambient_offset_c": 3, "irradiance_scale": 0.6}`                                                                         |
| POST   | `/api/usage`         | `{"on": true}`                                                                                                             |
| POST   | `/api/fault`         | `{"name": "tank", "kind": "disconnect"\|"stuck"\|"ok", "on": true}` or `{"name": "valve_stuck"\|"gas_refuse", "on": true}` |

The manual tap is `POST /api/draw` with `{"on": true, "lpm": 8}`, and
`{"on": false}` closes it. Flow then appears on the live strip and in the
firmware's reported telemetry within one publish interval.

The control room is a lab tool: no authentication, no multi-user state. Every
operator action is a synchronous request that changes the plant or publishes
one command; there is no second copy of the world.

## Timing and acceleration

Run the emulators advisory at 1× for live demos. For multi-day runs, the plant
takes `TimeClaim` on each emulator and grants emulated time one physics step at
a time, so the two chips and the plant advance together and the run is
repeatable. This resolves the design document's open decision (§15.1) in favour
of (c): the plant is the clock.

## What this changes in the firmware

- No `SIMULATED_SENSORS` build flag. One firmware for simulation and hardware.
- A `sensors` module reads the chosen sensor bus on real pins.
- An `actuators` module drives the relay pins; the same pins the plant watches.
- MQTT stays as built: telemetry QoS 0, state/status QoS 1 and retained.

## Non-goals

- Real fluid dynamics, pressure waves, or combustor physics.
- Replacing the hardware TMV or any gas-safety interlock.
- A multi-user or authenticated control room; it is a local lab tool.
