/* Relay outputs for the 3-way valve and the pump. Active level is board.h's
 * RELAY_ACTIVE_HIGH; the plant watches the same pins and integrates the true
 * valve position from them. */
#ifndef ACTUATORS_H
#define ACTUATORS_H

#include <Arduino.h>

#ifdef __cplusplus
extern "C" {
#endif

void actuators_begin(void);

/* dir: +1 towards solar, -1 towards cold, 0 stop. Both directions high at
 * once is never driven; the plant treats it as a stop anyway. */
void actuators_set_mixer(int dir);

void actuators_set_pump(bool on);

#ifdef __cplusplus
}
#endif
#endif
