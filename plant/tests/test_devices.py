"""Unit tests for the co-simulation device models. No emulator needed:

    PYTHONPATH=plant python -m unittest discover -s plant/tests -v
"""

import unittest

from sogal_sim import board
from sogal_sim.devices import (
    Bh1750,
    FlowPulse,
    RelayState,
    Sht31,
    Tmp117,
    relay_level,
    sht31_crc,
)


class TestTmp117(unittest.TestCase):
    def test_device_id(self):
        d = Tmp117(20.0)
        ack, data = d.xfer(b"\x0f", 2)
        self.assertTrue(ack)
        self.assertEqual(data, b"\x01\x17")

    def test_temperature_encoding(self):
        d = Tmp117(42.5)
        ack, data = d.xfer(b"\x00", 2)
        self.assertTrue(ack)
        raw = int.from_bytes(data, "big", signed=True)
        self.assertAlmostEqual(raw / 128.0, 42.5, places=6)

    def test_negative_temperature(self):
        d = Tmp117(-5.25)
        _, data = d.xfer(b"\x00", 2)
        raw = int.from_bytes(data, "big", signed=True)
        self.assertAlmostEqual(raw / 128.0, -5.25, places=6)

    def test_pointer_auto_increments(self):
        d = Tmp117(30.0)
        _, data = d.xfer(b"\x00", 3)
        # Temperature is two bytes; the third is the config's low byte.
        self.assertEqual(data[2], 0x20)

    def test_probe_acks(self):
        d = Tmp117(20.0)
        self.assertEqual(d.xfer(b"", 0), (True, b""))

    def test_write_then_read_pointer(self):
        d = Tmp117(20.0)
        d.xfer(b"\x01\x00\x00", 0)  # write CONFIG
        _, data = d.xfer(b"", 1)    # read from the same pointer
        self.assertEqual(data, b"\x00")


class TestSht31(unittest.TestCase):
    def test_crc_matches_sensirion_vector(self):
        self.assertEqual(sht31_crc(b"\xbe\xef"), 0x92)

    def test_measurement_read(self):
        d = Sht31(25.0)
        d.xfer(b"\x24\x00", 0)
        ack, data = d.xfer(b"", 6)
        self.assertTrue(ack)
        self.assertEqual(len(data), 6)
        self.assertEqual(sht31_crc(data[0:2]), data[2])
        self.assertEqual(sht31_crc(data[3:5]), data[5])
        raw = int.from_bytes(data[0:2], "big")
        self.assertAlmostEqual(-45.0 + 175.0 * raw / 65535.0, 25.0, places=2)

    def test_uncommanded_read_is_zero(self):
        d = Sht31(25.0)
        _, data = d.xfer(b"", 6)
        self.assertEqual(data, bytes(6))


class TestBh1750(unittest.TestCase):
    def test_lux_after_measurement(self):
        d = Bh1750(120.0)
        d.xfer(b"\x01", 0)
        d.xfer(b"\x10", 0)
        _, data = d.xfer(b"", 2)
        raw = int.from_bytes(data, "big")
        self.assertAlmostEqual(raw / 1.2, 120.0, places=2)

    def test_no_measurement_before_power_on(self):
        d = Bh1750(120.0)
        _, data = d.xfer(b"", 2)
        self.assertEqual(data, b"\x00\x00")


class TestFlowPulse(unittest.TestCase):
    def test_one_second_of_constant_flow(self):
        flow = FlowPulse()
        quantum = 10_000_000  # 10 ms
        edges = 0
        for _ in range(100):
            shaped = flow.waveform(quantum, 10.0)
            if shaped is not None:
                edges += len(shaped[1])
        # 10 L/min -> 75 Hz -> 75 edges a second (a square wave has two
        # edges a cycle; the waveform helper counts both).
        self.assertAlmostEqual(edges, 150, delta=2)

    def test_no_flow_no_edges(self):
        flow = FlowPulse()
        self.assertIsNone(flow.waveform(10_000_000, 0.0))

    def test_level_toggles_between_grants(self):
        flow = FlowPulse()
        quantum = 10_000_000
        first = flow.waveform(quantum, 10.0)
        second = flow.waveform(quantum, 10.0)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first[0], second[0])


class TestRelays(unittest.TestCase):
    def test_direction(self):
        r = RelayState()
        r.mixer_open, r.mixer_close = True, False
        self.assertEqual(r.valve_dir, 1)
        r.mixer_open, r.mixer_close = False, True
        self.assertEqual(r.valve_dir, -1)
        r.mixer_open, r.mixer_close = False, False
        self.assertEqual(r.valve_dir, 0)

    def test_both_closed_is_stop(self):
        r = RelayState()
        r.mixer_open = r.mixer_close = True
        self.assertEqual(r.valve_dir, 0)

    def test_pump_unknown_until_driven(self):
        self.assertIsNone(RelayState().pump)

    def test_level_mapping(self):
        self.assertEqual(relay_level(True), board.RELAY_ACTIVE_HIGH)
        self.assertEqual(relay_level(False), not board.RELAY_ACTIVE_HIGH)


class TestPinMap(unittest.TestCase):
    def test_addresses_distinct_per_bus(self):
        a = {board.A_ADDR_TANK, board.A_ADDR_COLLECTOR,
             board.A_ADDR_AMBIENT, board.A_ADDR_LUX}
        b = {board.B_ADDR_COLD, board.B_ADDR_HOT,
             board.B_ADDR_MIX, board.B_ADDR_OUTLET}
        self.assertEqual(len(a), 4)
        self.assertEqual(len(b), 4)

    def test_relay_pins_are_in_the_watch_mask(self):
        for pin in (board.B_MIX_OPEN_PIN, board.B_MIX_CLOSE_PIN, board.B_PUMP_PIN):
            self.assertTrue(board.B_WATCHED_PINS & (1 << pin))


if __name__ == "__main__":
    unittest.main()
