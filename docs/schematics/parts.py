"""Schematic symbols for the Sogal nodes. Pin names follow the real boards."""

from fzgen import PartDef, Pin

# ESP32-DevKitC V4, both 19-pin headers, top to bottom as on the board.
_ESP_LEFT = ["3V3", "EN", "VP/IO36", "VN/IO39", "IO34", "IO35", "IO32", "IO33", "IO25",
             "IO26", "IO27", "IO14", "IO12", "GND", "IO13", "SD2", "SD3", "CMD", "5V"]
_ESP_RIGHT = ["GND ", "IO23", "IO22/SCL", "TXD0", "RXD0", "IO21/SDA", "GND  ", "IO19", "IO18",
              "IO5", "IO17", "IO16", "IO4", "IO0", "IO2", "IO15", "SD1", "SD0", "CLK"]


def esp32(node: str) -> PartDef:
    pins = [Pin(n, "L", i + 1) for i, n in enumerate(_ESP_LEFT)]
    pins += [Pin(n, "R", i + 1) for i, n in enumerate(_ESP_RIGHT)]
    return PartDef(f"esp32_devkitc_{node.lower()}", "ESP32-DevKitC V4", "U", 14, 20, pins,
                   text=["ESP32-DevKitC V4", "ESP32-WROOM-32E", f"Nod {node}"])


def tmp117(role: str, addr: str) -> PartDef:
    """SparkFun-style TMP117 breakout. ADD0 picks the address:
    GND 0x48, V+ 0x49, SDA 0x4A, SCL 0x4B."""
    return PartDef(f"tmp117_{role.lower()}", "TMP117 temperature sensor", "U", 8, 6, [
        Pin("VCC", "T", 1), Pin("SDA", "T", 4), Pin("SCL", "T", 6),
        Pin("GND", "B", 1), Pin("ADD0", "B", 7),
    ], text=["TMP117", role, addr])


def bh1750() -> PartDef:
    return PartDef("bh1750", "BH1750 light sensor", "U", 8, 6, [
        Pin("VCC", "T", 1), Pin("SDA", "T", 4), Pin("SCL", "T", 6),
        Pin("GND", "B", 1), Pin("ADDR", "B", 7),
    ], text=["BH1750", "iradiere", "0x23"])


def yf_s201() -> PartDef:
    return PartDef("yf_s201", "YF-S201 flow sensor", "F", 8, 6, [
        Pin("VCC", "R", 1), Pin("SIG", "R", 3), Pin("GND", "R", 5),
    ], text=["YF-S201", "debitmetru Hall", "450 imp/L"])


def relay2() -> PartDef:
    """Two-channel opto-isolated 5 V relay module, high-level trigger."""
    return PartDef("relay2", "2-channel relay module", "K", 12, 12, [
        Pin("VCC", "T", 1), Pin("IN1", "T", 8), Pin("IN2", "T", 10),
        Pin("GND", "R", 2),
        Pin("COM1", "B", 1), Pin("NO1", "B", 3), Pin("NC1", "B", 5),
        Pin("COM2", "B", 7), Pin("NO2", "B", 9), Pin("NC2", "B", 11),
    ], text=["Modul relee 2 canale", "optoizolat, 5 V", "comandă nivel HIGH"])


def actuator() -> PartDef:
    return PartDef("ara661", "ESBE ARA 661 3-point actuator", "M", 14, 5, [
        Pin("N", "T", 1), Pin("DESCH", "T", 5), Pin("ÎNCH", "T", 11),
    ], text=["ESBE ARA 661 + VRG 131", "servomotor 3 puncte, 230 V~", "cursă 120 s"])


def mains() -> PartDef:
    return PartDef("mains", "230 V AC supply", "X", 6, 4, [
        Pin("L", "R", 1), Pin("N", "R", 3),
    ], text=["Rețea", "230 V~"])


def psu() -> PartDef:
    return PartDef("hlk_pm05", "HLK-PM05 AC-DC module", "PS", 10, 4, [
        Pin("AC-N", "B", 2), Pin("AC-L", "B", 4),
        Pin("+5V", "R", 1), Pin("GND", "R", 3),
    ], text=["HLK-PM05", "230 V~ → 5 V⎓ 0,6 A"])
