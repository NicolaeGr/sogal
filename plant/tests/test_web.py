"""Tests for the control room: state assembly and operator actions.

The HTTP layer is a thin wrapper over `ControlRoom`, so these drive the room
directly with a fake MQTT mirror and never open a socket.

    PYTHONPATH=plant python -m unittest discover -s plant/tests -v
"""

import json
import types
import unittest
import urllib.request

from sogal_sim import board
from sogal_sim.bridge import NodeA, NodeB, PauseGate, SharedPlant
from sogal_sim.config import SimConfig
from sogal_sim.plant import Plant
from sogal_sim.web import ControlRoom


class FakeMirror:
    root = "sogal"

    def __init__(self):
        self.published = []
        self.connected = True
        self.reports = {}

    def start(self):
        pass

    def stop(self):
        pass

    def publish_setpoint(self, value):
        self.published.append(value)
        return True

    def reported(self):
        return self.reports

    def set_report(self, topic, payload, age_s=0.0):
        self.reports[topic] = {"payload": json.dumps(payload),
                               "age_s": age_s, "json": payload}

    def status(self):
        return {"connected": self.connected, "host": "fake", "port": 0}


def make_room():
    plant = Plant(SimConfig(seed=3))
    state = SharedPlant(plant)
    gate = PauseGate()
    from sogal_sim.bridge import Pacer
    pacers = [Pacer(1.0, gate), Pacer(1.0, gate)]
    mirror = FakeMirror()
    return ControlRoom(state, gate, pacers, plant.cfg, mirror)


class TestState(unittest.TestCase):
    def test_shape(self):
        room = make_room()
        s = room.build_state()
        for key in ("clock", "truth", "sensors", "actuators", "faults",
                    "controls", "reported", "mqtt"):
            self.assertIn(key, s)
        self.assertEqual(s["clock"]["day"], 0)
        self.assertEqual(s["controls"]["setpoint_c"], room.cfg.setpoint_c)
        self.assertEqual(s["faults"]["disconnect"], [])


class TestFaults(unittest.TestCase):
    def test_disconnect_refuses_sensor(self):
        room = make_room()
        room.handle("/api/fault", {"name": "tank", "kind": "disconnect", "on": True})
        self.assertIsNone(room.state.sensor_value("tank", 42.0))
        room.handle("/api/fault", {"name": "tank", "kind": "disconnect", "on": False})
        self.assertEqual(room.state.sensor_value("tank", 42.0), 42.0)

    def test_stuck_holds_first_value(self):
        room = make_room()
        room.handle("/api/fault", {"name": "mix", "kind": "stuck", "on": True})
        self.assertEqual(room.state.sensor_value("mix", 30.0), 30.0)
        self.assertEqual(room.state.sensor_value("mix", 60.0), 30.0)
        room.handle("/api/fault", {"name": "mix", "kind": "stuck", "on": False})
        self.assertEqual(room.state.sensor_value("mix", 60.0), 60.0)

    def test_valve_and_pump_flags(self):
        room = make_room()
        room.handle("/api/fault", {"name": "valve_stuck", "on": True})
        room.handle("/api/fault", {"name": "pump_dead", "on": True})
        faults = room.build_state()["faults"]
        self.assertTrue(faults["valve_stuck"])
        self.assertTrue(faults["pump_dead"])

    def test_gas_refuse_reaches_plant(self):
        room = make_room()
        room.handle("/api/fault", {"name": "gas_refuse", "on": True})
        self.assertTrue(room.state.plant.gas_refuse)
        room.handle("/api/fault", {"name": "gas_refuse", "on": False})
        self.assertFalse(room.state.plant.gas_refuse)

    def test_unknown_fault_rejected(self):
        room = make_room()
        with self.assertRaises(ValueError):
            room.handle("/api/fault", {"name": "nonsense", "on": True})


class TestNudges(unittest.TestCase):
    def test_ambient_and_irradiance(self):
        room = make_room()
        room.handle("/api/nudge", {"ambient_offset_c": 5.0,
                                   "irradiance_scale": 0.5})
        self.assertEqual(room.state.plant.ambient_offset_c, 5.0)
        self.assertEqual(room.state.plant.irradiance_scale, 0.5)
        room.handle("/api/nudge", {"irradiance_scale": -3})
        self.assertEqual(room.state.plant.irradiance_scale, 0.0)


class TestControls(unittest.TestCase):
    def test_setpoint_published(self):
        room = make_room()
        result = room.handle("/api/setpoint", {"value": 48.0})
        self.assertTrue(result["ok"])
        self.assertEqual(room.mirror.published, [48.0])

    def test_setpoint_range(self):
        room = make_room()
        with self.assertRaises(ValueError):
            room.handle("/api/setpoint", {"value": 90.0})

    def test_setpoint_holds_until_esp_reports_it(self):
        room = make_room()
        room.mirror.set_report("sogal/valves/telemetry", {"setpoint_c": 42.0})
        self.assertEqual(room.build_state()["controls"]["setpoint_c"], 42.0)
        room.handle("/api/setpoint", {"value": 48.0})
        # the ESPs have not reported 48 yet; the slider must not snap back
        self.assertEqual(room.build_state()["controls"]["setpoint_c"], 48.0)
        room.mirror.set_report("sogal/valves/telemetry", {"setpoint_c": 48.0})
        self.assertEqual(room.build_state()["controls"]["setpoint_c"], 48.0)
        # after the ESP agrees, a different report is followed again
        room.mirror.set_report("sogal/valves/telemetry", {"setpoint_c": 44.0})
        self.assertEqual(room.build_state()["controls"]["setpoint_c"], 44.0)

    def test_draw_endpoint(self):
        room = make_room()
        room.handle("/api/draw", {"on": "true"})
        self.assertEqual(room.build_state()["faults"]["manual_draw_lpm"], 8.0)
        room.handle("/api/draw", {"on": "false"})
        self.assertEqual(room.build_state()["faults"]["manual_draw_lpm"], 0.0)

    def test_clock_pause_step_rate(self):
        room = make_room()
        room.handle("/api/clock", {"action": "pause"})
        self.assertTrue(room.gate.state()["paused"])
        room.handle("/api/clock", {"action": "step"})
        self.assertGreater(room.gate.state()["steps"], 0)
        room.handle("/api/clock", {"action": "resume"})
        self.assertFalse(room.gate.state()["paused"])
        room.handle("/api/clock", {"action": "rate", "rate": 4.0})
        self.assertEqual(room.pacers[0].rate, 4.0)
        self.assertEqual(room.pacers[1].rate, 4.0)

    def test_seek_sets_afternoon(self):
        room = make_room()
        room.handle("/api/clock", {"action": "seek", "tod": "15:00"})
        s = room.build_state()
        self.assertAlmostEqual(s["clock"]["tod_s"], 15 * 3600, delta=60)
        self.assertGreater(s["truth"]["tank_c"], 60.0)

    def test_seek_random_in_window(self):
        room = make_room()
        room.handle("/api/clock", {"action": "seek-random"})
        tod = room.build_state()["clock"]["tod_s"]
        self.assertGreaterEqual(tod, 11 * 3600 - 60)
        self.assertLessEqual(tod, 17 * 3600 + 60)

    def test_usage_toggle(self):
        room = make_room()
        room.handle("/api/usage", {"on": "false"})
        self.assertFalse(room.build_state()["faults"]["usage_enabled"])
        room.handle("/api/usage", {"on": "true"})
        self.assertTrue(room.build_state()["faults"]["usage_enabled"])

    def test_live_fragment_has_chart_after_two_samples(self):
        room = make_room()
        room.build_state()
        room.build_state()
        self.assertIn("<svg", room.render_live())
        self.assertIn("Plant truth", room.render_live())


class TestNodeReads(unittest.TestCase):
    """The bridge's i2c path must find every sensor in the snapshot."""

    def _nodes(self):
        state = SharedPlant(Plant(SimConfig(seed=3)))
        gate = PauseGate()
        return state, NodeA(state, 10.0, 0.0, gate), NodeB(state, 10.0, 0.0, gate)

    def test_every_address_answers(self):
        state, node_a, node_b = self._nodes()
        for addr in (board.A_ADDR_TANK, board.A_ADDR_COLLECTOR,
                     board.A_ADDR_AMBIENT, board.A_ADDR_LUX):
            t = types.SimpleNamespace(addr=addr, write=bytes([0]), read_len=2)
            ack, data = node_a.i2c(t)
            self.assertTrue(ack, f"Node A address 0x{addr:02X}")
            self.assertEqual(len(data), 2)
        for addr in (board.B_ADDR_COLD, board.B_ADDR_HOT,
                     board.B_ADDR_MIX, board.B_ADDR_OUTLET):
            t = types.SimpleNamespace(addr=addr, write=bytes([0]), read_len=2)
            ack, data = node_b.i2c(t)
            self.assertTrue(ack, f"Node B address 0x{addr:02X}")
            self.assertEqual(len(data), 2)

    def test_disconnected_sensor_refuses(self):
        state, node_a, _ = self._nodes()
        state.set_fault("tank", True, "disconnect")
        t = types.SimpleNamespace(addr=board.A_ADDR_TANK, write=bytes([0]),
                                  read_len=2)
        ack, _ = node_a.i2c(t)
        self.assertFalse(ack)


class TestServer(unittest.TestCase):
    def test_serves_page_and_state(self):
        room = make_room()
        room.start("127.0.0.1", 0)
        try:
            host, port = room.address
            base = f"http://{host}:{port}"
            with urllib.request.urlopen(base + "/api/state") as res:
                state = json.load(res)
            self.assertIn("truth", state)

            with urllib.request.urlopen(base + "/") as res:
                page = res.read().decode("utf-8")
            self.assertIn("Sogal Control Room", page)
            self.assertIn("Plant truth", page)
            self.assertIn("htmx.min.js", page)

            with urllib.request.urlopen(base + "/fragment/live") as res:
                live = res.read().decode("utf-8")
            self.assertIn("Plant truth", live)

            with urllib.request.urlopen(base + "/fragment/controls") as res:
                controls = res.read().decode("utf-8")
            self.assertIn("Sensor faults", controls)

            request = urllib.request.Request(
                base + "/api/setpoint",
                data=json.dumps({"value": 44.0}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request) as res:
                result = json.load(res)
            self.assertTrue(result["ok"])
            self.assertEqual(room.mirror.published, [44.0])

            form = urllib.request.Request(
                base + "/api/fault",
                data=b"name=valve_stuck&on=true",
                headers={"Content-Type": "application/x-www-form-urlencoded",
                         "HX-Request": "true"}, method="POST")
            with urllib.request.urlopen(form) as res:
                fragment = res.read().decode("utf-8")
                self.assertIn("text/html", res.headers.get("Content-Type", ""))
            self.assertIn("Sensor faults", fragment)
            self.assertTrue(room.build_state()["faults"]["valve_stuck"])
        finally:
            room.stop()


class TestPhysicalOverrides(unittest.TestCase):
    def test_seek_afternoon_is_hot(self):
        plant = Plant(SimConfig(seed=3))
        plant.seek(14 * 3600)
        self.assertGreater(plant.tank_c, 55.0)
        self.assertGreater(plant.solar_w_m2, 0.0)
        self.assertAlmostEqual(plant.tod_s, 14 * 3600, delta=60)

    def test_seek_later_is_hotter(self):
        early = Plant(SimConfig(seed=3))
        late = Plant(SimConfig(seed=3))
        early.seek(11 * 3600)
        late.seek(16 * 3600)
        self.assertGreater(late.tank_c, early.tank_c + 10.0)

    def test_usage_switch_stops_draws(self):
        plant = Plant(SimConfig(seed=3))
        plant._events = [(7 * 3600, 3600, 8.0)]
        plant.tod_s = 7.5 * 3600
        plant.usage_enabled = False
        plant.step()
        self.assertEqual(plant.flow_lpm, 0.0)
        plant.usage_enabled = True
        plant.step()
        self.assertGreater(plant.flow_lpm, 0.0)

    def test_manual_tap_draws_water(self):
        plant = Plant(SimConfig(seed=3))
        plant.usage_enabled = False
        plant.tod_s = 12 * 3600
        plant.manual_draw_lpm = 8.0
        plant.step()
        self.assertAlmostEqual(plant.flow_lpm, 8.0, places=1)
        plant.manual_draw_lpm = 0.0
        plant.step()
        self.assertEqual(plant.flow_lpm, 0.0)

    def test_cold_mains_almost_flat(self):
        plant = Plant(SimConfig(seed=3))
        cold = []
        for _ in range(12 * 3600):
            plant.step()
            cold.append(plant.cold_c)
        self.assertLess(max(cold) - min(cold), 1.3)

    def test_irradiance_scale_zeros_solar(self):
        plant = Plant(SimConfig(seed=3))
        plant.irradiance_scale = 0.0
        for _ in range(12 * 3600):
            plant.step()
        self.assertEqual(plant.solar_w_m2, 0.0)

    def test_ambient_offset(self):
        base = Plant(SimConfig(seed=3))
        warm = Plant(SimConfig(seed=3))
        warm.ambient_offset_c = 6.0
        for _ in range(3600):
            base.step()
            warm.step()
        self.assertAlmostEqual(warm.ambient_c - base.ambient_c, 6.0, places=6)

    def test_gas_refuse(self):
        plant = Plant(SimConfig(seed=3))
        plant.mix_true_c = 20.0
        plant.flow_lpm = 10.0
        plant.gas_refuse = True
        plant._run_gas_heater(dt=1.0)
        self.assertFalse(plant.gas_on)
        self.assertEqual(plant.outlet_c, plant.mix_true_c)


if __name__ == "__main__":
    unittest.main()
