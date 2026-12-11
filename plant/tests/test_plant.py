"""Unit tests for the plant model. Run with:

    PYTHONPATH=plant python -m unittest discover -s plant/tests -v
"""

import unittest

from sogal_sim.config import SimConfig
from sogal_sim.plant import Plant


def run(plant: Plant, steps: int, valve_dir: int = 0) -> None:
    for _ in range(steps):
        plant.step(valve_dir=valve_dir)


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_trace(self):
        a = Plant(SimConfig(seed=7))
        b = Plant(SimConfig(seed=7))
        run(a, 7200)
        run(b, 7200)
        self.assertAlmostEqual(a.truth()["heater_top_c"],
                               b.truth()["heater_top_c"], places=9)
        self.assertAlmostEqual(a.tank_c, b.tank_c, places=9)
        self.assertEqual(a.sensors(), b.sensors())

    def test_different_seed_differs(self):
        a = Plant(SimConfig(seed=1))
        b = Plant(SimConfig(seed=2))
        run(a, 4 * 3600)
        run(b, 4 * 3600)
        self.assertNotEqual(a.sensors(), b.sensors())


class TestValve(unittest.TestCase):
    def test_full_travel(self):
        p = Plant(SimConfig(seed=3))
        p.valve_pos = 0.0
        p.flow_lpm = 0.0
        run(p, int(p.cfg.valve_travel_s), valve_dir=+1)
        self.assertAlmostEqual(p.valve_pos, 1.0, places=2)

        run(p, int(p.cfg.valve_travel_s), valve_dir=-1)
        self.assertAlmostEqual(p.valve_pos, 0.0, places=2)

    def test_clamped(self):
        p = Plant(SimConfig(seed=3))
        p.valve_pos = 1.0
        run(p, 10, valve_dir=+1)
        self.assertEqual(p.valve_pos, 1.0)
        p.valve_pos = 0.0
        run(p, 10, valve_dir=-1)
        self.assertEqual(p.valve_pos, 0.0)


class TestThermal(unittest.TestCase):
    def test_sunny_day_heats_heater(self):
        p = Plant(SimConfig(seed=5))
        morning = p.truth()["heater_top_c"]
        run(p, 12 * 3600)  # to ~18:00
        self.assertGreater(p.truth()["heater_top_c"], morning + 5.0)
        self.assertGreater(p.truth()["heater_top_c"], p.ambient_c)

    def test_heater_stays_in_bounds(self):
        p = Plant(SimConfig(seed=9))
        for _ in range(4000):
            p.step()
            t = p.truth()
            for temp in t["heater_profile"]:
                self.assertGreaterEqual(temp, p.cold_c - 1.0 - 1e-9)
                self.assertLessEqual(temp, p.cfg.max_heater_c + 1e-9)

    def test_heater_volume_is_conserved(self):
        p = Plant(SimConfig(seed=5))
        p.seek(14 * 3600)
        self.assertAlmostEqual(p.truth()["heater_volume_l"],
                               p.cfg.heater_volume_l, places=1)


class TestStratification(unittest.TestCase):
    def test_draw_keeps_top_hot_and_bottom_cold(self):
        """Drawing from a hot heater pulls hot water off the top and leaves a
        cold band at the bottom where mains water refills it."""
        p = Plant(SimConfig(seed=3))
        p.seek(16 * 3600)  # hot afternoon heater
        self.assertGreater(p.truth()["heater_top_c"], 60.0)

        p.usage_enabled = False
        p.manual_draw_lpm = 8.0
        run(p, 600)  # 10 minutes at 8 L/min

        t = p.truth()
        self.assertGreater(t["heater_top_c"], t["heater_bottom_c"] + 25.0)
        self.assertLess(t["heater_bottom_c"], p.cfg.cold_mean_c + 2.0)

    def test_no_draw_keeps_uniform_heater(self):
        p = Plant(SimConfig(seed=3))
        p.usage_enabled = False
        p._slugs = [[60.0, p.cfg.heater_volume_l]]
        run(p, 600)
        profile = p.truth()["heater_profile"]
        self.assertLess(max(profile) - min(profile), 5.0)


class TestGasHeater(unittest.TestCase):
    def test_raises_temperature_when_flowing(self):
        p = Plant(SimConfig(seed=11))
        p.mix_c = 20.0
        p.flow_lpm = 10.0
        p._run_gas_heater(dt=1.0)
        self.assertTrue(p.gas_on)
        self.assertGreater(p.outlet_c, p.mix_c)

    def test_no_fire_without_flow(self):
        p = Plant(SimConfig(seed=11))
        p.mix_c = 20.0
        p.flow_lpm = 0.0
        p._run_gas_heater(dt=1.0)
        self.assertFalse(p.gas_on)
        self.assertEqual(p.outlet_c, p.mix_c)

    def test_no_fire_when_blending_at_setpoint(self):
        p = Plant(SimConfig(seed=11))
        p.mix_c = p.cfg.setpoint_c  # 42 C, within the ignition lockout
        p.flow_lpm = 10.0
        p._run_gas_heater(dt=1.0)
        self.assertFalse(p.gas_on)
        self.assertEqual(p.outlet_c, p.mix_c)

    def test_fires_when_inlet_far_below_target(self):
        p = Plant(SimConfig(seed=11))
        p.mix_c = p.cfg.gas_target_c - p.cfg.gas_lockout_band_c - 2.0
        p.flow_lpm = 10.0
        p._run_gas_heater(dt=1.0)
        self.assertTrue(p.gas_on)
        self.assertAlmostEqual(p.outlet_c, p.cfg.gas_target_c, places=6)

    def test_lockout_band_is_respected(self):
        cfg = SimConfig(seed=11)
        p = Plant(cfg)
        p.mix_c = cfg.gas_target_c - cfg.gas_lockout_band_c
        p.flow_lpm = 10.0
        p._run_gas_heater(dt=1.0)
        self.assertFalse(p.gas_on)


class TestSensors(unittest.TestCase):
    def test_shape_and_ranges(self):
        p = Plant(SimConfig(seed=13))
        run(p, 3600)
        s = p.sensors()
        self.assertEqual(set(s["A"]), {"tank_c", "collector_c", "ambient_c", "lux"})
        self.assertEqual(set(s["B"]),
                         {"cold_c", "hot_c", "mix_c", "outlet_c", "flow_lpm"})
        self.assertLess(s["B"]["hot_c"], 60.0)
        self.assertGreaterEqual(s["B"]["flow_lpm"], 0.0)


if __name__ == "__main__":
    unittest.main()
