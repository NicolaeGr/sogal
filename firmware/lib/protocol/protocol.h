#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stdbool.h>
#include <stddef.h>

#include "control.h"

#ifdef __cplusplus
extern "C" {
#endif

#define SCHEMA_VERSION 1

#define TOPIC_SOLAR_TELEMETRY  "sogal/solar/telemetry"
#define TOPIC_SOLAR_STATUS     "sogal/solar/status"
#define TOPIC_VALVES_TELEMETRY "sogal/valves/telemetry"
#define TOPIC_VALVES_STATUS    "sogal/valves/status"
#define TOPIC_SETPOINT         "sogal/control/setpoint"

typedef enum { QUALITY_OK, QUALITY_FAULT, QUALITY_STALE } quality_t;

typedef struct {
    float tank_c, collector_c, ambient_c;
    quality_t tank_q, collector_q, ambient_q;
} solar_sample_t;

typedef struct {
    regime_t regime;
    float setpoint_c;
    float out_c;
    float flow_lpm;
    int mixer_pct;
    int faults;
} valve_state_t;

/* Encoders return the length written, or -1 if buf is too small. */
int proto_encode_solar(char *buf, size_t n, unsigned seq, const solar_sample_t *s);
int proto_encode_valves(char *buf, size_t n, unsigned seq, const valve_state_t *v);
int proto_encode_status(char *buf, size_t n, const char *node, bool online,
                        unsigned seq);

/* True if all three temperatures were found. Missing fields keep their value. */
bool proto_parse_solar(const char *json, solar_sample_t *s);

const char *proto_regime_name(regime_t r);

#ifdef __cplusplus
}
#endif
#endif
