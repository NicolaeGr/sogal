#ifndef SENSORS_H
#define SENSORS_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SENSOR_FAULT_C (-127.0f)

void sensors_begin(int scl_pin, int sda_pin);
void sensors_begin_flow(void);

/* On failure *out_c is set to SENSOR_FAULT_C. */
bool sensors_read_tmp117(uint8_t addr, float *out_c);

/* The first call only starts the measuring interval and returns 0. */
float sensors_flow_lpm(uint32_t elapsed_ms);

#ifdef __cplusplus
}
#endif
#endif
