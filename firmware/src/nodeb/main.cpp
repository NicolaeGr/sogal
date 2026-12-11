#include <WiFi.h>
#include <MQTT.h>

#include <stdlib.h>
#include <string.h>
#include <math.h>

#include "actuators.h"
#include "board.h"
#include "control.h"
#include "protocol.h"
#include "sensors.h"
#include "topics.h"

WiFiClient net;
MQTTClient mqtt(512, 512);

static unsigned seq = 0;
static unsigned long lastPub = 0, lastTick = 0, lastRegimeTick = 0;
static unsigned long lastSolarMs = 0;
static bool haveSolar = false;
static float lastTankC = 55.0f;
static float lastCollectorC = 15.0f;
static float setpoint = 42.0f;

static regime_fsm_t fsm;
static mixer_t mixer;

/* Local water sensors, as the plant presents them. */
typedef struct {
    float cold_c, hot_c, mix_c, out_c;
    bool cold_ok, hot_ok, mix_ok, out_ok;
    float flow_lpm;
} water_t;

static water_t water;
static unsigned long lastFlowMs = 0;
static bool pump_on = false;

static void publish_status(bool online)
{
    char buf[96];
    if (proto_encode_status(buf, sizeof buf, "B", online, ++seq) > 0)
        mqtt.publish(TOPIC_VALVES_STATUS, buf, true, 1); /* retained, QoS1 */
}

static void on_message(String &topic, String &payload)
{
    if (topic == TOPIC_SOLAR_TELEMETRY) {
        solar_sample_t s;
        memset(&s, 0, sizeof s);
        s.tank_q = s.collector_q = s.ambient_q = QUALITY_FAULT;
        if (proto_parse_solar(payload.c_str(), &s)) {
            lastTankC = s.tank_c;
            lastCollectorC = s.collector_c;
            lastSolarMs = millis();
            haveSolar = true;
        }
    } else if (topic == TOPIC_CONTROL_SETPOINT) {
        float v = strtof(payload.c_str(), NULL);
        if (v >= 30.0f && v <= 60.0f)
            setpoint = v;
    }
}

static void connect_mqtt()
{
    char will[96];
    proto_encode_status(will, sizeof will, "B", false, 0);
    mqtt.setWill(TOPIC_VALVES_STATUS, will, true, 1);
    if (mqtt.connect("sogal-B")) {
        mqtt.subscribe(TOPIC_SOLAR_TELEMETRY, 1);
        mqtt.subscribe(TOPIC_CONTROL_SETPOINT, 1);
        publish_status(true);
    }
}

static water_t read_water(unsigned long now)
{
    water_t w;
    w.cold_ok = sensors_read_tmp117(B_ADDR_COLD, &w.cold_c);
    w.hot_ok = sensors_read_tmp117(B_ADDR_HOT, &w.hot_c);
    w.mix_ok = sensors_read_tmp117(B_ADDR_MIX, &w.mix_c);
    w.out_ok = sensors_read_tmp117(B_ADDR_OUTLET, &w.out_c);
    if (!w.cold_ok) w.cold_c = SENSOR_FAULT_C;
    if (!w.hot_ok) w.hot_c = SENSOR_FAULT_C;
    if (!w.mix_ok) w.mix_c = SENSOR_FAULT_C;
    if (!w.out_ok) w.out_c = SENSOR_FAULT_C;
    w.flow_lpm = sensors_flow_lpm(now - lastFlowMs);
    lastFlowMs = now;
    return w;
}

/* Move the collector pump with what Node A reports. The pump only adds
 * circulation when the roof is hotter than the tank. */
static bool pump_wanted(bool fresh)
{
    return fresh
        && lastCollectorC > lastTankC + 2.0f
        && lastTankC < 90.0f;
}

void setup()
{
    Serial.begin(115200);
    sensors_begin(B_I2C_SCL, B_I2C_SDA);
    sensors_begin_flow();
    actuators_begin();

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    mqtt.begin(BROKER_HOST, BROKER_PORT, net);
    mqtt.onMessage(on_message);

    regime_init(&fsm);
    mixer_init(&mixer);
    lastFlowMs = millis();
}

void loop()
{
    if (WiFi.status() != WL_CONNECTED)
        return;
    if (!mqtt.connected()) {
        connect_mqtt();
        mqtt.loop();
        return;
    }

    unsigned long now = millis();
    bool fresh = haveSolar && (now - lastSolarMs) < 30000UL;

    /* Mixer loop: 1 s, uses only local sensors. */
    if (now - lastTick >= 1000) {
        float dt = (now - lastTick) / 1000.0f;
        if (dt > 5.0f) dt = 5.0f;
        lastTick = now;

        water = read_water(now);

        mixer_in_t in = { setpoint, water.hot_c, water.cold_c,
                          water.mix_c, water.flow_lpm };
        int dir = mixer_step(&mixer, fsm.state, &in, dt);
        actuators_set_mixer(dir);

        pump_on = pump_wanted(fresh);
        actuators_set_pump(pump_on);
    }

    /* Regime FSM: 5 s, may use Node A's tank temperature. */
    if (now - lastRegimeTick >= 5000) {
        lastRegimeTick = now;
        bool sensor_fault = !(water.cold_ok && water.hot_ok &&
                              water.mix_ok && water.out_ok);
        regime_in_t rin = { lastTankC, fresh, sensor_fault };
        regime_step(&fsm, &rin, 5.0f);
    }

    if (now - lastPub >= 5000) {
        lastPub = now;
        int faults = (water.cold_ok ? 0 : 1) + (water.hot_ok ? 0 : 1) +
                     (water.mix_ok ? 0 : 1) + (water.out_ok ? 0 : 1);
        valve_state_t v = {
            fsm.state, setpoint, water.out_c, water.flow_lpm,
            (int)lroundf(mixer.pos * 100.0f), pump_on, faults,
        };
        char buf[256];
        if (proto_encode_valves(buf, sizeof buf, ++seq, NULL, &v) > 0)
            mqtt.publish(TOPIC_VALVES_TELEMETRY, buf, false, 0); /* QoS0 */
        publish_status(true);
    }

    mqtt.loop();
}
