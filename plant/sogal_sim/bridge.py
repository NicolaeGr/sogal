"""Attach the plant model to two emulated ESP32s over `esp-emu --cosim-tcp`.

The plant owns the physical state. Each connection is one node:
Node A answers the roof sensors on its I2C bus, Node B answers the water
sensors, generates the flow-sensor pulse train, and watches the relay pins.
Both nodes hand the plant their clock (TimeClaim), so the chips run only as
far as the plant grants and no firmware transaction arrives before the
devices are registered.

Run the emulators first, then this:

    esp-emu --chip esp32 --firmware firmware/.pio/build/nodea/merged.bin \\
        --net user --cosim-tcp 127.0.0.1:5591
    esp-emu --chip esp32 --firmware firmware/.pio/build/nodeb/merged.bin \\
        --net user --cosim-tcp 127.0.0.1:5592
    PYTHONPATH=plant python -m sogal_sim.bridge --a-port 5591 --b-port 5592

MQTT is not involved here at all: the bridge only drives pins and answers
bus transactions, exactly as a board would.
"""

import argparse
import os
import random
import signal
import socket
import sys
import threading
import time

from cosim_tcp import wire
from cosim_tcp.device import Device, Session

from . import board
from .config import SimConfig
from .devices import Bh1750, FlowPulse, RelayState, Tmp117, relay_level
from .plant import Plant
from .web import ControlRoom, MqttMirror


SENSORS = ("tank", "collector", "ambient", "cold", "hot", "mix", "outlet")


class SharedPlant:
    """The one copy of the physical state, with a lock around it.

    The physics advances only when BOTH emulators' clocks have reached the
    next boundary, so the plant never reports a state the slower chip has
    not reached yet. The node devices read the last snapshot and write only
    the actuators they observe on the pins.

    The control room mutates the world through the small operator surface at
    the bottom: `set_fault`, `nudge`. Those act on the plant or on the pins,
    never on the MQTT bus.
    """

    def __init__(self, plant: Plant):
        self.plant = plant
        self.actuators = RelayState()
        self._lock = threading.Lock()
        self._snapshot = plant.sensors()
        self._now = {"A": 0, "B": 0}
        self._plant_ns = 0
        self._dt_ns = int(round(plant.cfg.dt_s * 1e9))
        self.faults = {
            "disconnect": set(),
            "stuck": set(),
            "valve_stuck": False,
            "pump_dead": False,
            "gas_refuse": False,
        }
        self._stuck_values: dict[str, float] = {}

    def advance(self, node: str, at_ns: int) -> None:
        """Tell the plant where one node's clock stands; step when both
        have passed a boundary."""
        with self._lock:
            self._now[node] = max(self._now[node], at_ns)
            horizon = min(self._now.values())
            valve_dir = 0 if self.faults["valve_stuck"] \
                else self.actuators.valve_dir
            pump = self.actuators.pump
            if self.faults["pump_dead"]:
                pump = False
            steps = 0
            while self._plant_ns + self._dt_ns <= horizon and steps < 3600:
                self.plant.step(valve_dir=valve_dir, pump_on=pump)
                self._plant_ns += self._dt_ns
                steps += 1
            if steps:
                self._snapshot = self.plant.sensors()

    def snapshot(self):
        with self._lock:
            return self._snapshot

    def set_pin(self, pin: int, level: bool) -> None:
        with self._lock:
            if pin == board.B_MIX_OPEN_PIN:
                self.actuators.mixer_open = relay_level(level)
            elif pin == board.B_MIX_CLOSE_PIN:
                self.actuators.mixer_close = relay_level(level)
            elif pin == board.B_PUMP_PIN:
                self.actuators.pump = relay_level(level)

    def truth(self):
        with self._lock:
            return self.plant.truth()

    # -- operator surface ------------------------------------------------

    def sensor_value(self, key: str, value: float):
        """The value a sensor model should answer with, after faults.

        A disconnected sensor is `None` (the model refuses the transaction).
        A stuck sensor keeps the value it had when the fault was injected.
        """
        with self._lock:
            if key in self.faults["disconnect"]:
                return None
            if key in self.faults["stuck"]:
                return self._stuck_values.setdefault(key, value)
            self._stuck_values.pop(key, None)
            return value

    def set_fault(self, name: str, on: bool, kind: str | None = None) -> None:
        with self._lock:
            if kind in ("disconnect", "stuck"):
                if name not in SENSORS:
                    raise ValueError(f"unknown sensor {name!r}")
                if on:
                    self.faults[kind].add(name)
                else:
                    self.faults[kind].discard(name)
                if kind == "disconnect" or not on:
                    self._stuck_values.pop(name, None)
            elif name == "valve_stuck":
                self.faults["valve_stuck"] = on
            elif name == "pump_dead":
                self.faults["pump_dead"] = on
            elif name == "gas_refuse":
                self.faults["gas_refuse"] = on
                self.plant.gas_refuse = on
            else:
                raise ValueError(f"unknown fault {name!r}")

    def nudge(self, ambient_offset_c: float | None = None,
              irradiance_scale: float | None = None) -> None:
        with self._lock:
            if ambient_offset_c is not None:
                self.plant.ambient_offset_c = ambient_offset_c
            if irradiance_scale is not None:
                self.plant.irradiance_scale = max(0.0, irradiance_scale)

    def seek(self, tod_s: float, usage: bool | None = None) -> None:
        """Burn the day in to `tod_s` so the tank arrives hot, not injected."""
        with self._lock:
            self.plant.seek(tod_s, usage)
            self._snapshot = self.plant.sensors()
            self._stuck_values.clear()

    def set_usage(self, on: bool) -> None:
        with self._lock:
            self.plant.usage_enabled = on

    def set_draw(self, on: bool, lpm: float = 8.0) -> None:
        """Operator-held tap: a draw that is not part of the schedule."""
        with self._lock:
            self.plant.manual_draw_lpm = max(0.0, lpm) if on else 0.0

    def fault_state(self) -> dict:
        with self._lock:
            return {
                "disconnect": sorted(self.faults["disconnect"]),
                "stuck": sorted(self.faults["stuck"]),
                "valve_stuck": self.faults["valve_stuck"],
                "pump_dead": self.faults["pump_dead"],
                "gas_refuse": self.faults["gas_refuse"],
                "ambient_offset_c": self.plant.ambient_offset_c,
                "irradiance_scale": self.plant.irradiance_scale,
                "usage_enabled": self.plant.usage_enabled,
                "manual_draw_lpm": self.plant.manual_draw_lpm,
            }


class PauseGate:
    """A shared pause/step control both emulator pacers wait on."""

    def __init__(self):
        self._cv = threading.Condition()
        self.paused = False
        self.steps = 0
        self.generation = 0

    def wait(self) -> None:
        with self._cv:
            while self.paused and self.steps <= 0:
                self._cv.wait()
            if self.paused and self.steps > 0:
                self.steps -= 1

    def pause(self) -> None:
        with self._cv:
            self.paused = True

    def resume(self) -> None:
        with self._cv:
            self.paused = False
            self.steps = 0
            self.generation += 1
            self._cv.notify_all()

    def step(self, count: int = 1) -> None:
        with self._cv:
            self.paused = True
            self.steps += max(1, count)
            self._cv.notify_all()

    def state(self) -> dict:
        with self._cv:
            return {"paused": self.paused, "steps": self.steps}


class Pacer:
    """Hold each emulator to `rate` emulated seconds per host second."""

    def __init__(self, rate: float, gate: PauseGate | None = None):
        self.rate = rate
        self.gate = gate or PauseGate()
        self.quantum_ns = 10_000_000
        self.start = None
        self.granted_ns = 0
        self._gen = self.gate.generation

    def rebase(self) -> None:
        """Continue from now after a rate change or a pause."""
        if self.rate > 0 and self.start is not None:
            self.start = time.monotonic() - self.granted_ns / 1e9 / self.rate
        else:
            self.start = None

    def wait_turn(self) -> None:
        self.gate.wait()
        # After a pause the wall clock ran on while `granted_ns` did not;
        # rebase so the pacer continues from now instead of sprinting to catch up.
        if self.gate.generation != self._gen:
            self._gen = self.gate.generation
            self.rebase()
        if self.rate <= 0:
            return
        now = time.monotonic()
        if self.start is None:
            self.start = now
        due = self.start + self.granted_ns / 1e9 / self.rate
        delay = due - now
        if delay > 0:
            time.sleep(delay)


class Node(Device):
    """Common part of both node models: hold the clock and grant it."""

    def __init__(self, state: SharedPlant, quantum_ms: float, rate: float,
                 gate: PauseGate | None = None):
        super().__init__(None)
        self.state = state
        self.quantum_ns = max(1, int(quantum_ms * 1e6))
        self.pacer = Pacer(rate, gate)
        self.pacer.quantum_ns = self.quantum_ns
        self.ready = threading.Event()

    def attached(self, ack) -> None:
        self.ready.set()

    def grant(self, at_ns: int) -> None:
        self.pacer.wait_turn()
        self.pacer.granted_ns += self.quantum_ns
        self.bus.grant(self.quantum_ns)

    def time_waiting(self, at: int) -> None:
        self.state.advance(self.node, at)
        self.before_grant(at)
        self.grant(at)

    def before_grant(self, at_ns: int) -> None:
        """Hook for work that must be scheduled before the chip runs."""


class NodeA(Node):
    """Roof node: tank, collector and ambient temperature, irradiance."""

    node = "A"

    def __init__(self, state: SharedPlant, quantum_ms: float, rate: float,
                 gate: PauseGate | None = None):
        super().__init__(state, quantum_ms, rate, gate)
        self.tank = Tmp117(20.0)
        self.collector = Tmp117(20.0)
        self.ambient = Tmp117(20.0)
        self.lux = Bh1750(0.0)
        self.devices = {
            board.A_ADDR_TANK: self.tank,
            board.A_ADDR_COLLECTOR: self.collector,
            board.A_ADDR_AMBIENT: self.ambient,
            board.A_ADDR_LUX: self.lux,
        }
        self._keys = {
            board.A_ADDR_TANK: ("tank", "tank_c"),
            board.A_ADDR_COLLECTOR: ("collector", "collector_c"),
            board.A_ADDR_AMBIENT: ("ambient", "ambient_c"),
            board.A_ADDR_LUX: ("lux", "lux"),
        }

    def claims(self):
        return [
            wire.i2c_claim(board.A_ADDR_TANK, board.A_I2C_SCL, board.A_I2C_SDA),
            wire.i2c_claim(board.A_ADDR_COLLECTOR, board.A_I2C_SCL, board.A_I2C_SDA),
            wire.i2c_claim(board.A_ADDR_AMBIENT, board.A_I2C_SCL, board.A_I2C_SDA),
            wire.i2c_claim(board.A_ADDR_LUX, board.A_I2C_SCL, board.A_I2C_SDA),
            wire.time_claim(),
        ]

    def i2c(self, t):
        device = self.devices.get(t.addr)
        if device is None:
            return False, b""
        snap = self.state.snapshot()["A"]
        fault_key, snap_key = self._keys[t.addr]
        value = self.state.sensor_value(fault_key, snap.get(snap_key, 0.0))
        if value is None:
            return False, b""
        if fault_key == "lux":
            self.lux.set_lux(value)
        else:
            device.set_temperature(value)
        return device.xfer(t.write, t.read_len)


class NodeB(Node):
    """Indoor node: four water temperatures, flow pulses, relay pins."""

    node = "B"

    def __init__(self, state: SharedPlant, quantum_ms: float, rate: float,
                 gate: PauseGate | None = None):
        super().__init__(state, quantum_ms, rate, gate)
        self.cold = Tmp117(15.0)
        self.hot = Tmp117(20.0)
        self.mix = Tmp117(20.0)
        self.outlet = Tmp117(20.0)
        self.flow = FlowPulse()
        self.devices = {
            board.B_ADDR_COLD: self.cold,
            board.B_ADDR_HOT: self.hot,
            board.B_ADDR_MIX: self.mix,
            board.B_ADDR_OUTLET: self.outlet,
        }
        self._keys = {
            board.B_ADDR_COLD: ("cold", "cold_c"),
            board.B_ADDR_HOT: ("hot", "hot_c"),
            board.B_ADDR_MIX: ("mix", "mix_c"),
            board.B_ADDR_OUTLET: ("outlet", "outlet_c"),
        }

    def claims(self):
        return [
            wire.i2c_claim(addr, board.B_I2C_SCL, board.B_I2C_SDA)
            for addr in (board.B_ADDR_COLD, board.B_ADDR_HOT,
                         board.B_ADDR_MIX, board.B_ADDR_OUTLET)
        ] + [
            wire.gpio_claim(0, board.B_WATCHED_PINS),
            wire.time_claim(),
        ]

    def before_grant(self, at_ns: int) -> None:
        snap = self.state.snapshot()["B"]
        shaped = self.flow.waveform(self.quantum_ns, snap.get("flow_lpm", 0.0))
        if shaped is not None:
            first_level, widths = shaped
            self.bus.send(wire.pulse_drive(at_ns, board.B_FLOW_PIN,
                                           first_level, widths))

    def i2c(self, t):
        device = self.devices.get(t.addr)
        if device is None:
            return False, b""
        snap = self.state.snapshot()["B"]
        fault_key, snap_key = self._keys[t.addr]
        value = self.state.sensor_value(fault_key, snap[snap_key])
        if value is None:
            return False, b""
        device.set_temperature(value)
        return device.xfer(t.write, t.read_len)

    def gpio(self, pin, level):
        self.state.set_pin(pin, level)


def _run_session(session: Session, failures: list) -> None:
    try:
        result = session.run()
    except OSError:
        # The peer or the teardown closed the socket under the blocked recv.
        return
    if result:
        failures.extend(result)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Sogal plant <-> emulator bridge")
    ap.add_argument("--a-port", type=int, default=5591, help="Node A cosim port")
    ap.add_argument("--b-port", type=int, default=5592, help="Node B cosim port")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rate", type=float, default=1.0,
                    help="emulated seconds per host second; 0 runs flat out")
    ap.add_argument("--quantum-ms", type=float, default=10.0,
                    help="emulated time per clock grant")
    ap.add_argument("--duration", type=float, default=0.0,
                    help="stop after this many host seconds (0 = until Ctrl-C)")
    ap.add_argument("--status-every", type=float, default=15.0,
                    help="print a status line this often, host seconds (0 = off)")
    ap.add_argument("--web-host", default="127.0.0.1")
    ap.add_argument("--web-port", type=int, default=8080,
                    help="control-room HTTP port (0 = no web UI)")
    ap.add_argument("--broker", default=os.environ.get("SOGAL_BROKER", "mqtt.internal"),
                    help="MQTT broker host for the control-room mirror")
    ap.add_argument("--broker-port", type=int, default=1883)
    ap.add_argument("--no-mqtt", action="store_true",
                    help="do not connect the display mirror to the broker")
    ap.add_argument("--start-time", default="14:00",
                    help="start the day at this time, HH:MM (default 14:00)")
    ap.add_argument("--start-random", action="store_true",
                    help="pick the start time uniformly from --start-window")
    ap.add_argument("--start-window", default="11:00-17:00",
                    help="HH:MM-HH:MM window for --start-random")
    ap.add_argument("--no-usage", action="store_true",
                    help="no household draws; the tank keeps the same water")
    args = ap.parse_args(argv)

    plant = Plant(SimConfig(seed=args.seed))
    start_s = _start_time(args)
    plant.seek(start_s, usage=not args.no_usage)
    state = SharedPlant(plant)
    gate = PauseGate()

    dev_a = NodeA(state, args.quantum_ms, args.rate, gate)
    dev_b = NodeB(state, args.quantum_ms, args.rate, gate)

    mirror = MqttMirror(args.broker, args.broker_port)
    if not args.no_mqtt:
        mirror.start()

    room = ControlRoom(state, gate, [dev_a.pacer, dev_b.pacer], plant.cfg, mirror)
    if args.web_port:
        try:
            room.start(args.web_host, args.web_port)
            host, port = room.address
            print(f"control room: http://{host}:{port}/  (broker {args.broker}:{args.broker_port})",
                  flush=True)
        except OSError as exc:
            print(f"control room not started: {exc}", file=sys.stderr, flush=True)

    print(f"connecting Node A on {args.host}:{args.a_port}", flush=True)
    sess_a = Session(args.a_port, [dev_a], args.host, name="sogal-nodeA")
    print(f"connecting Node B on {args.host}:{args.b_port}", flush=True)
    sess_b = Session(args.b_port, [dev_b], args.host, name="sogal-nodeB")

    # Both chips are held by their clocks; let the physics move only once
    # the board is fully registered, so the first second the firmware sees
    # is a real one.
    dev_a.ready.wait(5.0)
    dev_b.ready.wait(5.0)

    failures: list[str] = []
    threads = [
        threading.Thread(target=_run_session, args=(sess_a, failures), daemon=True),
        threading.Thread(target=_run_session, args=(sess_b, failures), daemon=True),
    ]
    for thread in threads:
        thread.start()

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    started = time.monotonic()
    next_status = started + args.status_every if args.status_every else None

    print(f"plant running: seed {args.seed}, rate {args.rate:g}x, "
          f"step {plant.cfg.dt_s:g}s, start {_hhmm(start_s)}, "
          f"usage {'on' if plant.usage_enabled else 'off'}", flush=True)
    try:
        while not stop.is_set():
            if args.duration and time.monotonic() - started >= args.duration:
                break
            if not all(thread.is_alive() for thread in threads):
                print("an emulator connection closed", file=sys.stderr)
                break
            if next_status is not None and time.monotonic() >= next_status:
                next_status += args.status_every
                _print_status(state)
            stop.wait(0.2)
    finally:
        for sock in (sess_a.sock, sess_b.sock):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for thread in threads:
            thread.join(timeout=1.0)
        for sock in (sess_a.sock, sess_b.sock):
            try:
                sock.close()
            except OSError:
                pass
        room.stop()
        mirror.stop()

    if failures:
        print("bridge stopped with errors:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1
    return 0


def _hhmm(tod_s: float) -> str:
    tod_s %= 86400.0
    return f"{int(tod_s // 3600):02d}:{int(tod_s % 3600 // 60):02d}"


def _parse_hhmm(text: str) -> float:
    hours, _, minutes = text.partition(":")
    return (int(hours) % 24) * 3600 + (int(minutes or 0) % 60) * 60


def _start_time(args) -> float:
    if not args.start_random:
        return _parse_hhmm(args.start_time)
    lo_text, _, hi_text = args.start_window.partition("-")
    lo = _parse_hhmm(lo_text)
    hi = _parse_hhmm(hi_text or "17:00")
    rng = random.Random(args.seed ^ 0x570A7)
    return rng.uniform(lo, hi)


def _print_status(state: SharedPlant) -> None:
    t = state.truth()
    hh = int(t["tod_s"] // 3600)
    mm = int((t["tod_s"] % 3600) // 60)
    print(
        f"[day {t['day']} {hh:02d}:{mm:02d}] "
        f"tank {t['tank_c']:.1f} coll {t['collector_c']:.1f} "
        f"amb {t['ambient_c']:.1f} mix {t['mix_c']:.1f} "
        f"out {t['outlet_c']:.1f} flow {t['flow_lpm']:.1f} "
        f"valve {t['valve_pos'] * 100:.0f}% pump {int(t['pump_on'])} "
        f"gas {int(t['gas_on'])}",
        flush=True,
    )


if __name__ == "__main__":
    sys.exit(main())
