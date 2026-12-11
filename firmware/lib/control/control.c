#include "control.h"

#define BLEND_ENTER_C 47.0f
#define BLEND_EXIT_C  44.0f
#define TRIM_ENTER_C  30.0f
#define TRIM_EXIT_C   27.0f
#define DWELL_S       120.0f
#define WARM_S        60.0f
#define FAULT_CLEAR_S 60.0f

#define TRAVEL_S      120.0f /* ESBE ARA 661, end to end */
#define KP            0.02f
#define KI            0.002f
#define I_MAX         0.3f
#define DEADBAND_C    0.5f
#define MIN_MOVE      0.01f
#define MIN_FLOW_LPM  1.0f

/* Above both the TMV limit (48 C) and the gas heater target. */
#define OVERTEMP_C    50.0f
#define OVERTEMP_S    3.0f

static float clampf(float v, float lo, float hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

static void enter(regime_fsm_t *f, regime_t s)
{
    f->state = s;
    f->in_state_s = 0;
    f->warm_s = 0;
    f->clear_s = 0;
}

void regime_init(regime_fsm_t *f)
{
    enter(f, REG_GAS_ONLY);
}

regime_t regime_step(regime_fsm_t *f, const regime_in_t *in, float dt_s)
{
    f->in_state_s += dt_s;

    /* Fault and stale data act at once, without waiting for the dwell time. */
    if (in->fault) {
        if (f->state != REG_FAULT)
            enter(f, REG_FAULT);
        f->clear_s = 0;
        return f->state;
    }
    if (f->state == REG_FAULT) {
        f->clear_s += dt_s;
        if (f->clear_s >= FAULT_CLEAR_S)
            enter(f, REG_GAS_ONLY);
        return f->state;
    }
    if (!in->tank_fresh) {
        if (f->state != REG_GAS_ONLY)
            enter(f, REG_GAS_ONLY);
        f->warm_s = 0;
        return f->state;
    }

    f->warm_s = in->tank_c > TRIM_ENTER_C ? f->warm_s + dt_s : 0;
    if (f->in_state_s < DWELL_S)
        return f->state;

    switch (f->state) {
    case REG_GAS_ONLY:
        if (f->warm_s >= WARM_S)
            enter(f, REG_TRIM);
        break;
    case REG_TRIM:
        if (in->tank_c > BLEND_ENTER_C)
            enter(f, REG_BLEND);
        else if (in->tank_c < TRIM_EXIT_C)
            enter(f, REG_GAS_ONLY);
        break;
    case REG_BLEND:
        if (in->tank_c < BLEND_EXIT_C)
            enter(f, REG_TRIM);
        break;
    default:
        break;
    }
    return f->state;
}

void mixer_init(mixer_t *m)
{
    /* The real position is unknown at boot. Assuming full solar makes the
     * first move to cold run the actuator for its whole travel. */
    m->pos = 1.0f;
    m->integral = 0;
}

static int drive(mixer_t *m, float target, float dt_s)
{
    float diff = target - m->pos;
    bool end_stop = target <= 0.0f || target >= 1.0f;

    /* Small moves are skipped, except the last step into an end stop. */
    if (diff > -MIN_MOVE && diff < MIN_MOVE && (!end_stop || diff == 0.0f))
        return 0;

    float step = dt_s / TRAVEL_S;
    m->pos += clampf(diff, -step, step);
    return diff > 0 ? 1 : -1;
}

int mixer_step(mixer_t *m, regime_t regime, const mixer_in_t *in, float dt_s)
{
    if (regime == REG_GAS_ONLY || regime == REG_FAULT) {
        m->integral = 0;
        return drive(m, 0.0f, dt_s);
    }

    /* Mixing equation: share of hot water that gives set_c. */
    float span = in->hot_c - in->cold_c;
    float ff = span > 1.0f ? (in->set_c - in->cold_c) / span : 1.0f;
    ff = clampf(ff, 0.0f, 1.0f);

    /* Without flow the mix sensor reads standing water, so only feedforward is used. */
    if (in->flow_lpm < MIN_FLOW_LPM) {
        m->integral = 0;
        return drive(m, ff, dt_s);
    }

    float err = in->set_c - in->mix_c;
    if (err > -DEADBAND_C && err < DEADBAND_C)
        return drive(m, ff, dt_s);

    float want = ff + KP * err + m->integral;
    float target = clampf(want, 0.0f, 1.0f);

    /* Anti-windup: integrate only while the valve can follow the command. */
    float lag = target - m->pos;
    float step = dt_s / TRAVEL_S;
    if (want == target && lag <= step && lag >= -step)
        m->integral = clampf(m->integral + KI * err * dt_s, -I_MAX, I_MAX);

    return drive(m, target, dt_s);
}

void overtemp_init(overtemp_t *o)
{
    o->over_s = 0;
}

bool overtemp_step(overtemp_t *o, float temp_c, float dt_s)
{
    o->over_s = temp_c > OVERTEMP_C ? o->over_s + dt_s : 0;
    return o->over_s >= OVERTEMP_S;
}
