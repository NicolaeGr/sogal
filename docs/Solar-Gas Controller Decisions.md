# Solar-Gas Controller: Decisions

As of 10 December 2026. Where this differs from the design document, this page wins.

## Decisions

- **Layout:** option 2. One proportional 3-way valve, all water goes through the gas heater, no diverter and no direct line.
- **TMV:** inside, before the 3-way valve, set to about 48 °C. It is the passive safety limit.
- **Control:** Node B holds 42 °C with feedforward + PI, using local sensors only.
- **Sensors:** I2C temperature sensors (TMP117; MCP9808 as the budget option) on a short local bus per node, instead of DS18B20 1-Wire. Ambient via SHT31, optional irradiance via BH1750 on Node A. Flow stays the YF-S201 Hall-pulse sensor (no cheap I2C equivalent). Relays and pump drive opto relay modules on GPIO.
- **Simulation:** the plant attaches at the pin/bus level through `esp-emu --cosim-tcp`, not over MQTT. See `Sogal Plant Simulator.md`.
- **Regimes:** BLEND, TRIM, GAS\_ONLY, FAULT.
- **Power loss:** a 3-point actuator stays where it is, so the TMV is the protection. The pump stops.

## Plumbing

```mermaid
flowchart LR
  subgraph Roof["Roof (Node A)"]
    S["Solar tank + sensors"] --> P["Pump"]
  end
  subgraph Inside["Inside (Node B)"]
    TMV["TMV, 48 °C"] --> TH["Hot sensor"] --> V{"3-way valve"}
    V --> TM["Mix sensor"] --> GH["Gas heater"] --> TAP["Taps"]
  end
  P --> TMV
  COLD["Cold mains"] --> S
  COLD --> TMV
  COLD --> V
```
