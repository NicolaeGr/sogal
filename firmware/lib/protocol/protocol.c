#include "protocol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *quality_name(quality_t q)
{
    switch (q) {
    case QUALITY_OK:
        return "ok";
    case QUALITY_STALE:
        return "stale";
    default:
        return "fault";
    }
}

static quality_t parse_quality(const char *s)
{
    if (strcmp(s, "ok") == 0)
        return QUALITY_OK;
    if (strcmp(s, "stale") == 0)
        return QUALITY_STALE;
    return QUALITY_FAULT;
}

const char *proto_regime_name(regime_t r)
{
    switch (r) {
    case REG_GAS_ONLY:
        return "GAS_ONLY";
    case REG_TRIM:
        return "TRIM";
    case REG_BLEND:
        return "BLEND";
    default:
        return "FAULT";
    }
}

static int checked(int r, size_t n)
{
    return (r < 0 || (size_t)r >= n) ? -1 : r;
}

int proto_encode_solar(char *buf, size_t n, unsigned seq, const solar_sample_t *s)
{
    int r = snprintf(buf, n,
                     "{\"v\":%d,\"node\":\"A\",\"seq\":%u,"
                     "\"tank_c\":%.1f,\"collector_c\":%.1f,\"ambient_c\":%.1f,"
                     "\"quality\":{\"tank\":\"%s\",\"collector\":\"%s\","
                     "\"ambient\":\"%s\"}}",
                     SCHEMA_VERSION, seq, s->tank_c, s->collector_c, s->ambient_c,
                     quality_name(s->tank_q), quality_name(s->collector_q),
                     quality_name(s->ambient_q));
    return checked(r, n);
}

int proto_encode_valves(char *buf, size_t n, unsigned seq, const valve_state_t *v)
{
    int r = snprintf(buf, n,
                     "{\"v\":%d,\"node\":\"B\",\"seq\":%u,"
                     "\"regime\":\"%s\",\"setpoint_c\":%.1f,\"out_c\":%.1f,"
                     "\"mixer_pct\":%d,\"flow_lpm\":%.2f,\"faults\":%d}",
                     SCHEMA_VERSION, seq, proto_regime_name(v->regime), v->setpoint_c,
                     v->out_c, v->mixer_pct, v->flow_lpm, v->faults);
    return checked(r, n);
}

int proto_encode_status(char *buf, size_t n, const char *node, bool online,
                        unsigned seq)
{
    int r = snprintf(buf, n, "{\"v\":%d,\"node\":\"%s\",\"online\":%s,\"seq\":%u}",
                     SCHEMA_VERSION, node, online ? "true" : "false", seq);
    return checked(r, n);
}

/* Only understands the flat messages this firmware produces. */
static const char *find_value(const char *json, const char *key, bool quoted)
{
    char pat[40];
    int k = snprintf(pat, sizeof pat, quoted ? "\"%s\":\"" : "\"%s\":", key);
    if (k < 0 || (size_t)k >= sizeof pat)
        return NULL;
    const char *p = strstr(json, pat);
    return p ? p + k : NULL;
}

static bool find_float(const char *json, const char *key, float *out)
{
    const char *p = find_value(json, key, false);
    if (!p)
        return false;
    char *end;
    float v = strtof(p, &end);
    if (end == p)
        return false;
    *out = v;
    return true;
}

static void find_quality(const char *json, const char *key, quality_t *out)
{
    const char *p = find_value(json, key, true);
    const char *e = p ? strchr(p, '"') : NULL;
    char s[16];
    if (!e || (size_t)(e - p) >= sizeof s)
        return;
    memcpy(s, p, (size_t)(e - p));
    s[e - p] = '\0';
    *out = parse_quality(s);
}

bool proto_parse_solar(const char *json, solar_sample_t *s)
{
    bool ok = find_float(json, "tank_c", &s->tank_c);
    ok = find_float(json, "collector_c", &s->collector_c) && ok;
    ok = find_float(json, "ambient_c", &s->ambient_c) && ok;

    find_quality(json, "tank", &s->tank_q);
    find_quality(json, "collector", &s->collector_q);
    find_quality(json, "ambient", &s->ambient_q);
    return ok;
}
