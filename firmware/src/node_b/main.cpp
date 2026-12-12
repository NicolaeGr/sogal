#include <WiFi.h>
#include <MQTT.h>

#include <math.h>
#include <stdlib.h>

#include "actuators.h"
#include "board.h"
#include "control.h"
#include "protocol.h"
#include "sensors.h"

#define CONTROL_MS 1000
#define REGIME_MS 5000
#define PUBLISH_MS 5000
#define SOLAR_FRESH_MS 30000UL
#define BACKOFF_MIN_MS 1000
#define BACKOFF_MAX_MS 30000
/* The library default of 1 s is too short for a slow Wi-Fi link. */
#define MQTT_TIMEOUT_MS 3000
#ifndef MQTT_KEEPALIVE_S
#define MQTT_KEEPALIVE_S 10
#endif
#define SETPOINT_MIN_C 30.0f
#define SETPOINT_MAX_C 60.0f

typedef struct {
    float cold_c, hot_c, mix_c, out_c;
    bool cold_ok, hot_ok, mix_ok, out_ok;
    float flow_lpm;
} water_t;

static WiFiClient net;
static MQTTClient mqtt(512, 512);

static unsigned seq = 0;
static unsigned long last_control_ms = 0, last_regime_ms = 0, last_publish_ms = 0;
static unsigned long next_connect_ms = 0, backoff_ms = BACKOFF_MIN_MS;

static bool have_solar = false;
static unsigned long last_solar_ms = 0;
static float tank_c = 0;
static float setpoint_c = 42.0f;

static regime_fsm_t fsm;
static mixer_t mixer;
static overtemp_t overtemp;
static bool overheated = false;
static water_t water;

static void publish_status(bool online)
{
    char buf[96];
    if (proto_encode_status(buf, sizeof buf, "B", online, ++seq) > 0)
        mqtt.publish(TOPIC_VALVES_STATUS, buf, true, 1);
}

static void on_message(String &topic, String &payload)
{
    if (topic == TOPIC_SOLAR_TELEMETRY) {
        solar_sample_t s = {};
        s.tank_q = QUALITY_FAULT;
        /* A faulty tank probe counts as no data, not as a cold tank. */
        if (proto_parse_solar(payload.c_str(), &s) && s.tank_q == QUALITY_OK) {
            tank_c = s.tank_c;
            last_solar_ms = millis();
            have_solar = true;
        }
    } else if (topic == TOPIC_SETPOINT) {
        float v = strtof(payload.c_str(), NULL);
        if (v >= SETPOINT_MIN_C && v <= SETPOINT_MAX_C) {
            setpoint_c = v;
            Serial.printf("[%lu] setpoint %.1f C\n", millis(), v);
        }
    }
}

static void connect_mqtt()
{
    char will[96];
    proto_encode_status(will, sizeof will, "B", false, 0);
    mqtt.setWill(TOPIC_VALVES_STATUS, will, true, 1);
    if (mqtt.connect("sogal-B")) {
        mqtt.subscribe(TOPIC_SOLAR_TELEMETRY, 1);
        mqtt.subscribe(TOPIC_SETPOINT, 1);
        publish_status(true);
        Serial.printf("[%lu] mqtt connected\n", millis());
    } else {
        Serial.printf("[%lu] mqtt connect failed\n", millis());
    }
}

static water_t read_water(uint32_t elapsed_ms)
{
    water_t w;
    w.cold_ok = sensors_read_tmp117(B_ADDR_COLD, &w.cold_c);
    w.hot_ok = sensors_read_tmp117(B_ADDR_HOT, &w.hot_c);
    w.mix_ok = sensors_read_tmp117(B_ADDR_MIX, &w.mix_c);
    w.out_ok = sensors_read_tmp117(B_ADDR_OUTLET, &w.out_c);
    w.flow_lpm = sensors_flow_lpm(elapsed_ms);
    return w;
}

static int fault_count(const water_t *w)
{
    return !w->cold_ok + !w->hot_ok + !w->mix_ok + !w->out_ok;
}

static void log_regime_change(regime_t before)
{
    if (fsm.state != before)
        Serial.printf("[%lu] regime %s -> %s\n", millis(),
                      proto_regime_name(before), proto_regime_name(fsm.state));
}

/* Every second, local sensors only, never waits on the network. */
static void control_tick(unsigned long now)
{
    float dt = fminf((now - last_control_ms) / 1000.0f, 5.0f);
    water = read_water(now - last_control_ms);
    last_control_ms = now;

    float hottest = SENSOR_FAULT_C;
    if (water.mix_ok)
        hottest = water.mix_c;
    if (water.out_ok && water.out_c > hottest)
        hottest = water.out_c;
    overheated = overtemp_step(&overtemp, hottest, dt);

    /* Enter FAULT now instead of at the next regime tick, so the valve never
     * acts on a fault reading or on water that is already too hot. */
    bool sensor_lost = fault_count(&water) > 0;
    if ((overheated || sensor_lost) && fsm.state != REG_FAULT) {
        regime_t before = fsm.state;
        regime_in_t trip = { tank_c, false, true };
        regime_step(&fsm, &trip, 0.0f);
        if (overheated)
            Serial.printf("[%lu] over-temperature %.1f C\n", millis(), hottest);
        else
            Serial.printf("[%lu] sensor fault\n", millis());
        log_regime_change(before);
    }

    mixer_in_t in = { setpoint_c, water.hot_c, water.cold_c, water.mix_c,
                      water.flow_lpm };
    actuators_set_mixer(mixer_step(&mixer, fsm.state, &in, dt));
}

static void regime_tick(unsigned long now)
{
    last_regime_ms = now;
    bool fresh = have_solar && now - last_solar_ms < SOLAR_FRESH_MS;
    regime_in_t in = { tank_c, fresh, fault_count(&water) > 0 || overheated };
    regime_t before = fsm.state;
    regime_step(&fsm, &in, REGIME_MS / 1000.0f);
    log_regime_change(before);
}

/* mqtt.connect() blocks, so the valve is stopped first: a relay left on would
 * keep the actuator moving with nobody watching it. */
static void service_network(unsigned long now)
{
    if (mqtt.connected()) {
        mqtt.loop();
        return;
    }
    if (WiFi.status() != WL_CONNECTED || (long)(now - next_connect_ms) < 0)
        return;

    actuators_set_mixer(0);
    connect_mqtt();
    if (mqtt.connected()) {
        backoff_ms = BACKOFF_MIN_MS;
    } else {
        next_connect_ms = millis() + backoff_ms;
        backoff_ms = min(backoff_ms * 2, (unsigned long)BACKOFF_MAX_MS);
    }
}

static void publish_tick(unsigned long now)
{
    last_publish_ms = now;
    if (!mqtt.connected())
        return;
    valve_state_t v = {
        fsm.state, setpoint_c, water.out_c, water.flow_lpm,
        (int)lroundf(mixer.pos * 100.0f), fault_count(&water),
    };
    char buf[256];
    if (proto_encode_valves(buf, sizeof buf, ++seq, &v) > 0)
        mqtt.publish(TOPIC_VALVES_TELEMETRY, buf, false, 0);
    publish_status(true);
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
    mqtt.setTimeout(MQTT_TIMEOUT_MS);
    mqtt.setKeepAlive(MQTT_KEEPALIVE_S);
    mqtt.onMessage(on_message);

    regime_init(&fsm);
    mixer_init(&mixer);
    overtemp_init(&overtemp);
    last_control_ms = millis();
}

void loop()
{
    unsigned long now = millis();
    if (now - last_control_ms >= CONTROL_MS)
        control_tick(now);
    if (now - last_regime_ms >= REGIME_MS)
        regime_tick(now);
    if (now - last_publish_ms >= PUBLISH_MS)
        publish_tick(now);
    service_network(millis());
}
