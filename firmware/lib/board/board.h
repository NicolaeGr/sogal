/* Must match plant/sogal_sim/board.py. */
#ifndef BOARD_H
#define BOARD_H

#define A_I2C_SCL 22
#define A_I2C_SDA 21
#define A_ADDR_TANK 0x48
#define A_ADDR_COLLECTOR 0x49
#define A_ADDR_AMBIENT 0x4A

#define B_I2C_SCL 22
#define B_I2C_SDA 21
#define B_ADDR_COLD 0x48
#define B_ADDR_HOT 0x49
#define B_ADDR_MIX 0x4A
#define B_ADDR_OUTLET 0x4B

#define B_FLOW_PIN 34
#define B_MIX_OPEN_PIN 25
#define B_MIX_CLOSE_PIN 26

#define FLOW_PULSES_PER_LITRE 450.0f

#define RELAY_ACTIVE_HIGH 1

#endif
