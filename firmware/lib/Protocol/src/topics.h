/* Topic tree, schema version 1. See docs/Solar-Gas Hot Water Controller
 * Project Design Document.md, section 8.2. One JSON telemetry message per
 * node (the document allows this instead of one topic per sensor).
 *
 * Everything lives under the project root "sogal" (solar-gas), overridable
 * with -DTOPIC_ROOT=\"...\".
 */
#ifndef TOPICS_H
#define TOPICS_H

#ifndef TOPIC_ROOT
#define TOPIC_ROOT "sogal"
#endif

#define TOPIC_SOLAR_TELEMETRY TOPIC_ROOT "/solar/telemetry"
#define TOPIC_SOLAR_STATUS    TOPIC_ROOT "/solar/status"

#define TOPIC_VALVES_TELEMETRY TOPIC_ROOT "/valves/telemetry"
#define TOPIC_VALVES_STATUS    TOPIC_ROOT "/valves/status"

#define TOPIC_CONTROL_SETPOINT TOPIC_ROOT "/control/setpoint"
#define TOPIC_CONTROL_MODE     TOPIC_ROOT "/control/mode"

#endif
