/* Sensor drivers: TMP117 over I2C, YF-S201 pulse counting.
 *
 * No simulation hooks. The same code reads a real bus and the plant's
 * modelled one. A failed read returns false and leaves the value at the
 * sentinel the protocol uses for a fault (-127.0 C). */
#ifndef SENSORS_H
#define SENSORS_H

#include <Arduino.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SENSOR_FAULT_C (-127.0f)

/* Start the I2C bus. Call once from setup(). */
void sensors_begin(int scl_pin, int sda_pin);

/* Start the YF-S201 pulse input, on the node that is wired to it. */
void sensors_begin_flow(void);

/* One TMP117, signed 16-bit in 1/128 C. */
bool sensors_read_tmp117(uint8_t addr, float *out_c);

/* BH1750 ambient light, optional. Returns false if the part is absent. */
bool sensors_read_bh1750(uint8_t addr, float *out_lux);

/* YF-S201 on a pulse-counting input. Call with the time since the previous
 * call; the first call returns 0 and starts the interval. */
float sensors_flow_lpm(uint32_t elapsed_ms);

#ifdef __cplusplus
}
#endif
#endif
