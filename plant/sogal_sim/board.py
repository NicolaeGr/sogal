"""The pin and I2C-address map shared by the plant and the firmware.

This is the contract between the two sides. The firmware's `board.h` must
carry the same numbers; when one changes, change the other. The values are
for a plain ESP32 DevKit board and are chosen to stay clear of the pins the
flash and the UART use.

Relays are active HIGH here: a pin driven high closes the relay. The real
opto module may invert that, in which case only `RELAY_ACTIVE_HIGH` in the
firmware driver changes, not the map.
"""

# --- Node A: roof, solar tank and collector -------------------------------

A_I2C_SCL = 22
A_I2C_SDA = 21

A_ADDR_TANK = 0x48       # TMP117
A_ADDR_COLLECTOR = 0x49  # TMP117
A_ADDR_AMBIENT = 0x4A    # TMP117 (SHT31 would be 0x44)
A_ADDR_LUX = 0x23        # BH1750, optional

# --- Node B: indoors, mixing valve and gas heater -------------------------

B_I2C_SCL = 22
B_I2C_SDA = 21

B_ADDR_COLD = 0x48       # TMP117
B_ADDR_HOT = 0x49        # TMP117
B_ADDR_MIX = 0x4A        # TMP117
B_ADDR_OUTLET = 0x4B     # TMP117

B_FLOW_PIN = 34          # YF-S201, input only, pulse counting
B_MIX_OPEN_PIN = 25      # relay: valve towards solar
B_MIX_CLOSE_PIN = 26     # relay: valve towards cold
B_PUMP_PIN = 27          # relay: circulation pump

# Electronics: the YF-S201 gives this many pulses per litre.
FLOW_PULSES_PER_LITRE = 450.0
FLOW_HZ_PER_LPM = FLOW_PULSES_PER_LITRE / 60.0

RELAY_ACTIVE_HIGH = True


def pin_mask(*pins: int) -> int:
    """A GpioClaim pins field: bit N for GPIO N."""
    mask = 0
    for pin in pins:
        mask |= 1 << pin
    return mask


B_WATCHED_PINS = pin_mask(B_MIX_OPEN_PIN, B_MIX_CLOSE_PIN, B_PUMP_PIN)
