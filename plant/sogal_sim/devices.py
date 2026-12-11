"""I2C device and pin-waveform models for the co-simulation bridge.

Each device answers the bytes a real part would for the transactions the
firmware's driver makes. They are deliberately small: only the registers a
driver reads at start-up and in its polling loop are modelled, and an
unmodelled register reads as zero, which is also what an unwritten register
of the real part holds.
"""

from .board import FLOW_HZ_PER_LPM, RELAY_ACTIVE_HIGH


def _u16_be(value: int) -> bytes:
    value &= 0xFFFF
    return bytes((value >> 8, value & 0xFF))


# ------------------------------------------------------------------ TMP117


class Tmp117:
    """TI TMP117 temperature sensor.

    Register 0x00 is the temperature, a signed 16-bit word in 1/128 °C; the
    pointer register auto-increments, as on the part. A probe (no write and
    no read) is acknowledged, a write-only transaction configures a register,
    and a write-then-read gives the register the write pointed at.
    """

    TEMP = 0x00
    CONFIG = 0x01
    DEVICE_ID = 0x0F
    ID_VALUE = 0x0117

    def __init__(self, temperature_c):
        self._temperature = temperature_c
        self.regs = bytearray(256)
        self.regs[self.CONFIG] = 0x02
        self.regs[self.CONFIG + 1] = 0x20
        self.regs[self.DEVICE_ID] = self.ID_VALUE >> 8
        self.regs[self.DEVICE_ID + 1] = self.ID_VALUE & 0xFF
        self.pointer = 0

    def set_temperature(self, temperature_c: float) -> None:
        self._temperature = temperature_c

    def _store_temperature(self) -> None:
        raw = int(round(self._temperature * 128.0))
        raw = max(-32768, min(32767, raw))
        self.regs[self.TEMP] = (raw >> 8) & 0xFF
        self.regs[self.TEMP + 1] = raw & 0xFF

    def xfer(self, write: bytes, read_len: int) -> tuple[bool, bytes]:
        if write:
            self.pointer = write[0]
            for offset, value in enumerate(write[1:]):
                self.regs[(self.pointer + offset) & 0xFF] = value
        if not read_len:
            return True, b""
        self._store_temperature()
        out = bytearray()
        for _ in range(read_len):
            out.append(self.regs[self.pointer & 0xFF])
            self.pointer = (self.pointer + 1) & 0xFF
        return True, bytes(out)


# ------------------------------------------------------------------- SHT31


def sht31_crc(data: bytes) -> int:
    """CRC-8, polynomial 0x31, init 0xFF, no reflection, no final XOR."""
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class Sht31:
    """Sensirion SHT31 humidity and temperature sensor.

    A measurement command (0x24xx single shot, 0x2Cxx, 0x21xx periodic) is
    followed by a 6-byte read: temperature, its CRC, humidity, its CRC, all
    big-endian. The temperature word maps as -45 + 175 * raw / 65535.
    """

    def __init__(self, temperature_c, humidity_pct=50.0):
        self._temperature = temperature_c
        self._humidity = humidity_pct
        self.command = None

    def set_temperature(self, temperature_c: float) -> None:
        self._temperature = temperature_c

    def _measurement(self) -> bytes:
        t_raw = int(round((self._temperature + 45.0) / 175.0 * 65535.0))
        h_raw = int(round(self._humidity / 100.0 * 65535.0))
        t_raw = max(0, min(65535, t_raw))
        h_raw = max(0, min(65535, h_raw))
        t = _u16_be(t_raw)
        h = _u16_be(h_raw)
        return t + bytes((sht31_crc(t),)) + h + bytes((sht31_crc(h),))

    def xfer(self, write: bytes, read_len: int) -> tuple[bool, bytes]:
        if write:
            if len(write) >= 2:
                self.command = (write[0] << 8) | write[1]
            if self.command == 0x30A2:  # soft reset
                self.command = None
                return True, b""
        if not read_len:
            return True, b""
        if self.command is None:
            return True, bytes(read_len)
        if self.command == 0x30A2:
            return True, bytes(read_len)
        return True, self._measurement()[:read_len]


# ----------------------------------------------------------------- BH1750


class Bh1750:
    """ROHM BH1750 ambient-light sensor: power on, a measurement mode, then
    a 16-bit big-endian count that reads lux = count / 1.2."""

    def __init__(self, lux=0.0):
        self._lux = lux
        self.powered = False
        self.measuring = False

    def set_lux(self, lux: float) -> None:
        self._lux = lux

    def xfer(self, write: bytes, read_len: int) -> tuple[bool, bytes]:
        if write:
            command = write[0]
            if command == 0x01:
                self.powered = True
            elif command == 0x00:
                self.powered = False
                self.measuring = False
            elif command in (0x10, 0x11, 0x20, 0x21):
                self.powered = True
                self.measuring = True
        if not read_len:
            return True, b""
        if not self.measuring:
            return True, bytes(read_len)
        raw = int(round(max(0.0, self._lux) * 1.2))
        raw = max(0, min(0xFFFF, raw))
        return True, _u16_be(raw)[:read_len]


# --------------------------------------------------------------- flow pin


class FlowPulse:
    """The YF-S201's square wave, generated one grant at a time.

    The firmware counts falling edges, so the absolute level matters less
    than the number of edges; this keeps the phase between grants so a
    pulse that straddles a boundary is not lost.
    """

    def __init__(self, pulses_per_litre_per_min: float = FLOW_HZ_PER_LPM):
        self.hz_per_lpm = pulses_per_litre_per_min
        self.level = False          # idle low
        self.phase_ns = 0           # time since the last edge

    def waveform(self, quantum_ns: int, flow_lpm: float):
        """Return (first_level, widths_ns) for the next quantum, or None.

        Widths are the gaps between successive edges inside the quantum; the
        pin starts at `first_level`, toggles after each width, and holds the
        level after the last one.
        """
        frequency = self.hz_per_lpm * max(0.0, flow_lpm)
        if frequency <= 0.0:
            self.phase_ns = 0
            return None

        half_ns = max(1, int(round(1e9 / (2.0 * frequency))))

        # Skip whole half periods that passed while the frequency changed.
        while self.phase_ns >= half_ns:
            self.phase_ns -= half_ns
            self.level = not self.level

        first_level = self.level
        edges = []
        next_edge = half_ns - self.phase_ns
        while next_edge < quantum_ns:
            edges.append(next_edge)
            next_edge += half_ns

        if not edges:
            self.phase_ns += quantum_ns
            return None

        widths = []
        previous = 0
        for edge in edges:
            widths.append(edge - previous)
            previous = edge
        self.phase_ns = quantum_ns - edges[-1]
        if len(edges) % 2:
            self.level = not self.level
        return first_level, widths


# ------------------------------------------------------------- relay pins


class RelayState:
    """The valve and pump as the firmware's relay pins leave them."""

    def __init__(self):
        self.mixer_open = False
        self.mixer_close = False
        # None until the firmware drives the pin: the plant then uses its
        # own circulation rule, as a board with no controller would.
        self.pump = None

    @property
    def valve_dir(self) -> int:
        """+1 towards solar, -1 towards cold, 0 stopped.

        Both relay pins closed is a wiring or timing fault; the safe read is
        that the valve does not move.
        """
        if self.mixer_open == self.mixer_close:
            return 0
        return 1 if self.mixer_open else -1


def relay_level(level: bool) -> bool:
    """Map a pin's electrical level to "relay closed"."""
    return level if RELAY_ACTIVE_HIGH else not level
