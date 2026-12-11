/* Pure control logic for Node B: no hardware, network or clock access. */
#ifndef CONTROL_H
#define CONTROL_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { REG_GAS_ONLY, REG_TRIM, REG_BLEND, REG_FAULT } regime_t;

typedef struct {
    regime_t state;
    float in_state_s; /* time spent in the current state */
    float warm_s;     /* how long the tank has been warm enough */
    float clear_s;    /* how long a fault has been gone */
} regime_fsm_t;

typedef struct {
    float tank_c;    /* from Node A */
    bool tank_fresh; /* false if stale or Node A is offline */
    bool fault;      /* critical local fault */
} regime_in_t;

void regime_init(regime_fsm_t *f);
regime_t regime_step(regime_fsm_t *f, const regime_in_t *in, float dt_s);

typedef struct {
    float pos;      /* estimated valve position: 0 = cold, 1 = solar */
    float integral; /* PI integral term, in position units */
} mixer_t;

typedef struct {
    float set_c, hot_c, cold_c, mix_c, flow_lpm;
} mixer_in_t;

void mixer_init(mixer_t *m);
/* Returns relay direction: +1 towards solar, -1 towards cold, 0 stop. */
int mixer_step(mixer_t *m, regime_t regime, const mixer_in_t *in, float dt_s);

/* Over-temperature cutoff. Trips when the hottest delivered water reading
 * stays above the limit for a few seconds; the caller turns a trip into the
 * FAULT regime, which drives the mixer to cold. */
typedef struct {
    float over_s; /* how long the limit has been exceeded */
} safety_t;

void safety_init(safety_t *s);
/* temp_c: hottest valid reading of the mix and outlet sensors. */
bool safety_overtemp(safety_t *s, float temp_c, float dt_s);

#ifdef __cplusplus
}
#endif
#endif
