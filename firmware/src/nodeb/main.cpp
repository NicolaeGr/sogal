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
static unsigned long nextConnectMs = 0;
static unsigned long backoffMs = 1000;
static bool haveSolar = false;
static float lastTankC = 55.0f;
static float setpoint = 42.0f;

static regime_fsm_t fsm;
static mixer_t mixer;
static safety_t safety;
static bool overtemp = false;

/* Local water sensors, as the plant presents them. */
typedef struct {
    float cold_c, hot_c, mix_c, out_c;
    bool cold_ok, hot_ok, mix_ok, out_ok;
    float flow_lpm;
} water_t;

static water_t water;
static unsigned long lastFlowMs = 0;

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
        /* A faulty tank probe counts as no data, not as a cold tank. */
        if (proto_parse_solar(payload.c_str(), &s) && s.tank_q == QUALITY_OK) {
            lastTankC = s.tank_c;
            lastSolarMs = millis();
            haveSolar = true;
        }
    } else if (topic == TOPIC_CONTROL_SETPOINT) {
        float v = strtof(payload.c_str(), NULL);
        if (v >= 30.0f && v <= 60.0f) {
            setpoint = v;
            Serial.printf("[%lu] setpoint %.1f C\n", millis(), v);
        }
    }
}

/* Blocking: the MQTT library waits for the TCP connect and CONNACK. */
static void connect_mqtt()
{
    char will[96];
    proto_encode_status(will, sizeof will, "B", false, 0);
    mqtt.setWill(TOPIC_VALVES_STATUS, will, true, 1);
    if (mqtt.connect("sogal-B")) {
        mqtt.subscribe(TOPIC_SOLAR_TELEMETRY, 1);
        mqtt.subscribe(TOPIC_CONTROL_SETPOINT, 1);
        publish_status(true);
        Serial.printf("[%lu] mqtt connected\n", millis());
    } else {
        Serial.printf("[%lu] mqtt connect failed\n", millis());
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
    safety_init(&safety);
    lastFlowMs = lastTick = millis();
}

/* Log every regime change on the serial console. */
static void note_regime(regime_t before)
{
    if (fsm.state != before)
        Serial.printf("[%lu] regime %s -> %s\n", millis(),
                      proto_regime_name(before), proto_regime_name(fsm.state));
}

static bool sensor_fault(const water_t *w)
{
    return !(w->cold_ok && w->hot_ok && w->mix_ok && w->out_ok);
}

/* Mixer loop: 1 s, uses only local sensors. Never waits on the network. */
static void control_tick(unsigned long now)
{
    float dt = (now - lastTick) / 1000.0f;
    if (dt > 5.0f) dt = 5.0f;
    lastTick = now;

    water = read_water(now);

    float hottest = SENSOR_FAULT_C;
    if (water.mix_ok) hottest = water.mix_c;
    if (water.out_ok && water.out_c > hottest) hottest = water.out_c;
    overtemp = safety_overtemp(&safety, hottest, dt);
    bool lost = sensor_fault(&water);
    if ((overtemp || lost) && fsm.state != REG_FAULT) {
        /* Enter FAULT now rather than at the next 5 s regime tick: until then
         * the mixer would act on the sensor's fault value, or on water that
         * is already too hot. */
        regime_t before = fsm.state;
        regime_in_t trip = { lastTankC, false, true };
        regime_step(&fsm, &trip, 0.0f);
        if (overtemp)
            Serial.printf("[%lu] over-temperature %.1f C\n", millis(), hottest);
        else
            Serial.printf("[%lu] sensor fault\n", millis());
        note_regime(before);
    }

    mixer_in_t in = { setpoint, water.hot_c, water.cold_c,
                      water.mix_c, water.flow_lpm };
    int dir = mixer_step(&mixer, fsm.state, &in, dt);
    actuators_set_mixer(dir);
}

/* Regime FSM: 5 s, may use Node A's tank temperature. */
static void regime_tick(unsigned long now)
{
    lastRegimeTick = now;
    bool fresh = haveSolar && (now - lastSolarMs) < 30000UL;
    regime_in_t rin = { lastTankC, fresh, sensor_fault(&water) || overtemp };
    regime_t before = fsm.state;
    regime_step(&fsm, &rin, 5.0f);
    note_regime(before);
}

/* Reconnect with exponential backoff, 1 s to 30 s. The connect call blocks,
 * so the valve is stopped first: a relay left on during the wait would keep
 * the actuator travelling with nobody watching it. */
static void service_network(unsigned long now)
{
    if (mqtt.connected()) {
        mqtt.loop();
        return;
    }
    if (WiFi.status() != WL_CONNECTED || (long)(now - nextConnectMs) < 0)
        return;

    actuators_set_mixer(0);
    connect_mqtt();
    if (mqtt.connected()) {
        backoffMs = 1000;
    } else {
        nextConnectMs = millis() + backoffMs;
        backoffMs = backoffMs * 2 > 30000 ? 30000 : backoffMs * 2;
    }
}

static void publish_tick(unsigned long now)
{
    lastPub = now;
    if (!mqtt.connected())
        return;
    int faults = (water.cold_ok ? 0 : 1) + (water.hot_ok ? 0 : 1) +
                 (water.mix_ok ? 0 : 1) + (water.out_ok ? 0 : 1);
    valve_state_t v = {
        fsm.state, setpoint, water.out_c, water.flow_lpm,
        (int)lroundf(mixer.pos * 100.0f), faults,
    };
    char buf[256];
    if (proto_encode_valves(buf, sizeof buf, ++seq, NULL, &v) > 0)
        mqtt.publish(TOPIC_VALVES_TELEMETRY, buf, false, 0); /* QoS0 */
    publish_status(true);
}

void loop()
{
    unsigned long now = millis();
    if (now - lastTick >= 1000)
        control_tick(now);
    if (now - lastRegimeTick >= 5000)
        regime_tick(now);
    if (now - lastPub >= 5000)
        publish_tick(now);
    service_network(millis());
}
