/* Board map shared with the plant simulator. Keep in step with
 * plant/sogal_sim/board.py: the bridge answers these addresses on these pads
 * and watches these pins.
 *
 * Plain ESP32 DevKit. Relays are active HIGH; change RELAY_ACTIVE_HIGH here
 * only if the opto module inverts. */
#ifndef BOARD_H
#define BOARD_H

/* Node A: roof. */
#define A_I2C_SCL 22
#define A_I2C_SDA 21
#define A_ADDR_TANK 0x48
#define A_ADDR_COLLECTOR 0x49
#define A_ADDR_AMBIENT 0x4A
#define A_ADDR_LUX 0x23

/* Node B: indoors. */
#define B_I2C_SCL 22
#define B_I2C_SDA 21
#define B_ADDR_COLD 0x48
#define B_ADDR_HOT 0x49
#define B_ADDR_MIX 0x4A
#define B_ADDR_OUTLET 0x4B

#define B_FLOW_PIN 34
#define B_MIX_OPEN_PIN 25
#define B_MIX_CLOSE_PIN 26
#define B_PUMP_PIN 27

#define FLOW_PULSES_PER_LITRE 450.0f
#define FLOW_HZ_PER_LPM (FLOW_PULSES_PER_LITRE / 60.0f)

#define RELAY_ACTIVE_HIGH 1

#endif
