#include "protocol.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *quality_name(quality_t q)
{
    switch (q) {
    case QUALITY_OK:
        return "ok";
    case QUALITY_FAULT:
        return "fault";
    case QUALITY_STALE:
        return "stale";
    }
    return "fault";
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
    case REG_FAULT:
        return "FAULT";
    }
    return "FAULT";
}

bool proto_parse_regime(const char *s, regime_t *out)
{
    if (!s)
        return false;
    if (strcmp(s, "GAS_ONLY") == 0)
        *out = REG_GAS_ONLY;
    else if (strcmp(s, "TRIM") == 0)
        *out = REG_TRIM;
    else if (strcmp(s, "BLEND") == 0)
        *out = REG_BLEND;
    else if (strcmp(s, "FAULT") == 0)
        *out = REG_FAULT;
    else
        return false;
    return true;
}

/* Render the ts field: a quoted string, or the bare null literal. */
static int ts_token(char *buf, size_t n, const char *ts)
{
    if (!ts)
        return snprintf(buf, n, "null");
    return snprintf(buf, n, "\"%s\"", ts);
}

static int wrap(int r, int n)
{
    return (r < 0 || (size_t)r >= (size_t)n) ? -1 : r;
}

int proto_encode_solar(char *buf, size_t n, unsigned seq, const char *ts,
                       const solar_sample_t *s)
{
    char tsbuf[40];
    ts_token(tsbuf, sizeof tsbuf, ts);
    int r = snprintf(
        buf, n,
        "{\"v\":%d,\"node\":\"A\",\"seq\":%u,\"ts\":%s,"
        "\"tank_c\":%.1f,\"collector_c\":%.1f,\"ambient_c\":%.1f,"
        "\"quality\":{\"tank\":\"%s\",\"collector\":\"%s\",\"ambient\":\"%s\"}}",
        PROTO_SCHEMA_V, seq, tsbuf, s->tank_c, s->collector_c, s->ambient_c,
        quality_name(s->tank_q), quality_name(s->collector_q),
        quality_name(s->ambient_q));
    return wrap(r, n);
}

int proto_encode_valves(char *buf, size_t n, unsigned seq, const char *ts,
                        const valve_state_t *v)
{
    char tsbuf[40];
    ts_token(tsbuf, sizeof tsbuf, ts);
    int r = snprintf(
        buf, n,
        "{\"v\":%d,\"node\":\"B\",\"seq\":%u,\"ts\":%s,"
        "\"regime\":\"%s\",\"setpoint_c\":%.1f,\"out_c\":%.1f,"
        "\"mixer_pct\":%d,\"pump\":%s,\"flow_lpm\":%.2f,\"faults\":%d}",
        PROTO_SCHEMA_V, seq, tsbuf, proto_regime_name(v->regime), v->setpoint_c,
        v->out_c, v->mixer_pct, v->pump ? "true" : "false", v->flow_lpm,
        v->faults);
    return wrap(r, n);
}

int proto_encode_status(char *buf, size_t n, const char *node, bool online,
                        unsigned seq)
{
    int r = snprintf(
        buf, n, "{\"v\":%d,\"node\":\"%s\",\"online\":%s,\"seq\":%u}",
        PROTO_SCHEMA_V, node, online ? "true" : "false", seq);
    return wrap(r, n);
}

/* Find "key": and parse the number that follows. */
static bool find_float(const char *json, const char *key, float *out)
{
    char pat[40];
    int k = snprintf(pat, sizeof pat, "\"%s\":", key);
    if (k < 0 || (size_t)k >= sizeof pat)
        return false;
    const char *p = strstr(json, pat);
    if (!p)
        return false;
    p += k;
    while (*p == ' ')
        p++;
    char *end;
    float v = strtof(p, &end);
    if (end == p)
        return false;
    *out = v;
    return true;
}

/* Find "key":"value" and return a pointer to value (until the closing quote).
 * Returns the token length, or -1. */
static int find_string(const char *json, const char *key, char *out, size_t n)
{
    char pat[40];
    int k = snprintf(pat, sizeof pat, "\"%s\":\"", key);
    if (k < 0 || (size_t)k >= sizeof pat)
        return -1;
    const char *p = strstr(json, pat);
    if (!p)
        return -1;
    p += k;
    const char *e = strchr(p, '"');
    if (!e)
        return -1;
    size_t len = (size_t)(e - p);
    if (len >= n)
        return -1;
    memcpy(out, p, len);
    out[len] = '\0';
    return (int)len;
}

static quality_t parse_quality(const char *s)
{
    if (strcmp(s, "ok") == 0)
        return QUALITY_OK;
    if (strcmp(s, "stale") == 0)
        return QUALITY_STALE;
    return QUALITY_FAULT;
}

bool proto_parse_solar(const char *json, solar_sample_t *s)
{
    bool ok_tank = find_float(json, "tank_c", &s->tank_c);
    bool ok_col = find_float(json, "collector_c", &s->collector_c);
    bool ok_amb = find_float(json, "ambient_c", &s->ambient_c);

    char q[16];
    if (find_string(json, "tank", q, sizeof q) >= 0)
        s->tank_q = parse_quality(q);
    if (find_string(json, "collector", q, sizeof q) >= 0)
        s->collector_q = parse_quality(q);
    if (find_string(json, "ambient", q, sizeof q) >= 0)
        s->ambient_q = parse_quality(q);

    return ok_tank && ok_col && ok_amb;
}
