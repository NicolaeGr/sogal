#ifndef ACTUATORS_H
#define ACTUATORS_H

#ifdef __cplusplus
extern "C" {
#endif

void actuators_begin(void);

/* +1 towards solar, -1 towards cold, 0 stop. */
void actuators_set_mixer(int dir);

#ifdef __cplusplus
}
#endif
#endif
