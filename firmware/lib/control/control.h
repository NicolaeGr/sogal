/* Node B control logic. No hardware, network or clock access. */
#ifndef CONTROL_H
#define CONTROL_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { REG_GAS_ONLY, REG_TRIM, REG_BLEND, REG_FAULT } regime_t;

typedef struct {
    regime_t state;
    float in_state_s;
    float warm_s;
    float clear_s;
} regime_fsm_t;

typedef struct {
    float tank_c;
    bool tank_fresh;
    bool fault;
} regime_in_t;

void regime_init(regime_fsm_t *f);
regime_t regime_step(regime_fsm_t *f, const regime_in_t *in, float dt_s);

typedef struct {
    float pos;      /* estimated, 0 = all cold, 1 = all solar */
    float integral;
} mixer_t;

typedef struct {
    float set_c, hot_c, cold_c, mix_c, flow_lpm;
} mixer_in_t;

void mixer_init(mixer_t *m);
/* Returns the relay direction: +1 towards solar, -1 towards cold, 0 stop. */
int mixer_step(mixer_t *m, regime_t regime, const mixer_in_t *in, float dt_s);

typedef struct {
    float over_s;
} overtemp_t;

void overtemp_init(overtemp_t *o);
bool overtemp_step(overtemp_t *o, float temp_c, float dt_s);

#ifdef __cplusplus
}
#endif
#endif
