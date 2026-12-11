/* Protocol module: schema v1 encode/decode. No hardware, network or clock
 * access, so it can be unit-tested natively. See section 8.3 of the design
 * document. JSON is built and parsed by hand to keep the module dependency
 * free; it is deliberately small and only understands the fields we send. */
#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stdbool.h>
#include <stddef.h>

#include "control.h" /* regime_t */

#ifdef __cplusplus
extern "C" {
#endif

#define PROTO_SCHEMA_V 1

/* Sensor quality, as strings in the schema. */
typedef enum {
    QUALITY_OK = 0,
    QUALITY_FAULT,
    QUALITY_STALE,
} quality_t;

/* Node A telemetry (solar/telemetry). */
typedef struct {
    float tank_c;
    float collector_c;
    float ambient_c;
    quality_t tank_q;
    quality_t collector_q;
    quality_t ambient_q;
} solar_sample_t;

/* Node B telemetry/state (valves/telemetry). */
typedef struct {
    regime_t regime;
    float setpoint_c;
    float out_c;
    float flow_lpm;
    int mixer_pct; /* 0..100 */
    bool pump;
    int faults; /* number of active fault flags */
} valve_state_t;

/* Encode helpers. Each returns the string length, or -1 if buf is too small.
 * ts may be NULL, in which case "ts":null is written. */
int proto_encode_solar(char *buf, size_t n, unsigned seq, const char *ts,
                       const solar_sample_t *s);
int proto_encode_valves(char *buf, size_t n, unsigned seq, const char *ts,
                        const valve_state_t *v);
int proto_encode_status(char *buf, size_t n, const char *node, bool online,
                        unsigned seq);

/* Parse Node A telemetry. Returns true if at least the three temperatures
 * were found. Fields not present keep their previous value. */
bool proto_parse_solar(const char *json, solar_sample_t *s);

/* Regime <-> string, using the Decisions-document names. */
const char *proto_regime_name(regime_t r);
bool proto_parse_regime(const char *s, regime_t *out);

#ifdef __cplusplus
}
#endif
#endif
