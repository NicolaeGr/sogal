/* cc -std=c11 -Wall -Wextra test_control.c control.c -o test && ./test */
#include <assert.h>
#include <stdio.h>
#include "control.h"

static regime_t run(regime_fsm_t *f, regime_in_t in, int seconds)
{
    for (int i = 0; i < seconds; i++)
        regime_step(f, &in, 1.0f);
    return f->state;
}

static void test_regimes(void)
{
    regime_fsm_t f;
    regime_init(&f);
    regime_in_t hot = { 60, true, false };

    assert(run(&f, hot, 119) == REG_GAS_ONLY); /* dwell */
    assert(run(&f, hot, 1) == REG_TRIM);
    assert(run(&f, hot, 120) == REG_BLEND);

    regime_in_t band = { 45, true, false };    /* hysteresis */
    assert(run(&f, band, 600) == REG_BLEND);

    regime_in_t stale = { 60, false, false };
    assert(run(&f, stale, 1) == REG_GAS_ONLY);

    regime_in_t bad = { 60, true, true };
    assert(run(&f, bad, 1) == REG_FAULT);
    assert(run(&f, hot, 59) == REG_FAULT);
    assert(run(&f, hot, 1) == REG_GAS_ONLY);
}

/* Crude plant: ideal mixing plus a 5 s sensor lag. */
static void test_mixer(float hot_c)
{
    mixer_t m;
    mixer_init(&m);
    mixer_in_t in = { 42, hot_c, 12, 12, 6 };

    for (int i = 0; i < 200; i++) /* home to cold */
        mixer_step(&m, REG_GAS_ONLY, &in, 1.0f);
    assert(m.pos == 0.0f);

    float peak = 0;
    for (int i = 0; i < 600; i++) {
        mixer_step(&m, REG_BLEND, &in, 1.0f);
        float ideal = in.cold_c + m.pos * (in.hot_c - in.cold_c);
        in.mix_c += (ideal - in.mix_c) / 5.0f;
        if (in.mix_c > peak)
            peak = in.mix_c;
    }
    printf("hot %.0f: final %.2f, peak %.2f\n", hot_c, in.mix_c, peak);
    assert(in.mix_c > 41.0f && in.mix_c < 43.0f);
    assert(peak < 44.0f);
}

/* With no flow the valve must still move to the feedforward position, so it
 * is already trimmed when the next draw starts instead of delivering a slug
 * of cold water and firing gas. */
static void test_mixer_prepositions_without_flow(void)
{
    mixer_t m;
    mixer_init(&m);
    mixer_in_t in = { 42, 48, 18, 18, 0 };

    for (int i = 0; i < 200; i++) /* home to cold through GAS_ONLY */
        mixer_step(&m, REG_GAS_ONLY, &in, 1.0f);
    assert(m.pos == 0.0f);

    for (int i = 0; i < 120; i++) /* no flow, blend regime */
        mixer_step(&m, REG_BLEND, &in, 1.0f);

    /* feedforward for hot 48 / cold 18 / set 42 is 0.8 */
    assert(m.pos > 0.7f && m.pos < 0.9f);
}

static void test_overtemp(void)
{
    safety_t s;
    safety_init(&s);

    assert(!safety_overtemp(&s, 48.0f, 1.0f)); /* TMV clamp: fine */
    assert(!safety_overtemp(&s, 55.0f, 1.0f));
    assert(!safety_overtemp(&s, 55.0f, 1.0f));
    assert(!safety_overtemp(&s, 45.0f, 1.0f)); /* a spike resets */
    assert(!safety_overtemp(&s, 55.0f, 1.0f));
    assert(!safety_overtemp(&s, 55.0f, 1.0f));
    assert(safety_overtemp(&s, 55.0f, 1.0f));  /* 3 s over: trip */

    /* A trip drives the mixer cold whatever the regime was. */
    regime_fsm_t f;
    regime_init(&f);
    regime_in_t trip = { 60, true, true };
    regime_step(&f, &trip, 0.0f);
    assert(f.state == REG_FAULT);

    mixer_t m;
    mixer_init(&m);
    mixer_in_t in = { 42, 60, 12, 55, 6 };
    assert(mixer_step(&m, f.state, &in, 1.0f) == -1);
}

int main(void)
{
    test_overtemp();
    test_regimes();
    test_mixer(48);
    test_mixer(60);
    test_mixer_prepositions_without_flow();
    puts("all tests passed");
    return 0;
}
