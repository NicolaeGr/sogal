/* Native unit tests for the protocol module. */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "protocol.h"
#include "topics.h"

static void test_solar_roundtrip(void)
{
    solar_sample_t in = { 51.3f, 68.9f, 14.2f, QUALITY_OK, QUALITY_OK,
                          QUALITY_STALE };
    char buf[256];
    int n = proto_encode_solar(buf, sizeof buf, 1042, "2026-12-09T14:30:05Z",
                               &in);
    assert(n > 0);

    solar_sample_t out;
    memset(&out, 0, sizeof out);
    assert(proto_parse_solar(buf, &out));
    assert(fabsf(out.tank_c - 51.3f) < 0.05f);
    assert(fabsf(out.collector_c - 68.9f) < 0.05f);
    assert(fabsf(out.ambient_c - 14.2f) < 0.05f);
    assert(out.tank_q == QUALITY_OK);
    assert(out.collector_q == QUALITY_OK);
    assert(out.ambient_q == QUALITY_STALE);
}

static void test_ts_null(void)
{
    solar_sample_t s = { 40, 40, 10, QUALITY_OK, QUALITY_OK, QUALITY_OK };
    char buf[256];
    assert(proto_encode_solar(buf, sizeof buf, 1, NULL, &s) > 0);
    assert(strstr(buf, "\"ts\":null") != NULL);
}

static void test_valves(void)
{
    valve_state_t v = { REG_BLEND, 42.0f, 42.4f, 6.2f, 63, true, 0 };
    char buf[256];
    int n = proto_encode_valves(buf, sizeof buf, 5521, NULL, &v);
    assert(n > 0);
    assert(strstr(buf, "\"regime\":\"BLEND\"") != NULL);
    assert(strstr(buf, "\"mixer_pct\":63") != NULL);
    assert(strstr(buf, "\"pump\":true") != NULL);
    assert(strstr(buf, "\"flow_lpm\":6.20") != NULL);
}

static void test_regimes(void)
{
    assert(strcmp(proto_regime_name(REG_GAS_ONLY), "GAS_ONLY") == 0);
    assert(strcmp(proto_regime_name(REG_FAULT), "FAULT") == 0);

    regime_t r;
    assert(proto_parse_regime("TRIM", &r) && r == REG_TRIM);
    assert(!proto_parse_regime("bogus", &r));
}

static void test_status(void)
{
    char buf[128];
    assert(proto_encode_status(buf, sizeof buf, "A", true, 77) > 0);
    assert(strstr(buf, "\"online\":true") != NULL);
    assert(strstr(buf, "\"node\":\"A\"") != NULL);
}

static void test_truncation(void)
{
    solar_sample_t s = { 40, 40, 10, QUALITY_OK, QUALITY_OK, QUALITY_OK };
    char tiny[8];
    assert(proto_encode_solar(tiny, sizeof tiny, 1, NULL, &s) == -1);
}

static void test_topics(void)
{
    assert(strcmp(TOPIC_SOLAR_TELEMETRY, "sogal/solar/telemetry") == 0);
    assert(strcmp(TOPIC_CONTROL_SETPOINT, "sogal/control/setpoint") == 0);
}

int main(void)
{
    test_solar_roundtrip();
    test_ts_null();
    test_valves();
    test_regimes();
    test_status();
    test_truncation();
    test_topics();
    puts("protocol tests passed");
    return 0;
}
