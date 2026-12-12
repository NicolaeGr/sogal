#include <WiFi.h>
#include <MQTT.h>

#include "board.h"
#include "protocol.h"
#include "sensors.h"

#define PUBLISH_MS 5000
#define BACKOFF_MIN_MS 1000
#define BACKOFF_MAX_MS 30000
/* The library gives up on a CONNACK or PUBACK after 1 s by default, too
 * little for a slow Wi-Fi link (300 ms each way is not unusual). */
#define MQTT_TIMEOUT_MS 3000
#ifndef MQTT_KEEPALIVE_S
#define MQTT_KEEPALIVE_S 10
#endif

static WiFiClient net;
static MQTTClient mqtt(512, 512);

static unsigned seq = 0;
static unsigned long last_publish_ms = 0;
static unsigned long next_connect_ms = 0, backoff_ms = BACKOFF_MIN_MS;

static void publish_status(bool online)
{
    char buf[96];
    if (proto_encode_status(buf, sizeof buf, "A", online, ++seq) > 0)
        mqtt.publish(TOPIC_SOLAR_STATUS, buf, true, 1);
}

static void connect_mqtt()
{
    char will[96];
    proto_encode_status(will, sizeof will, "A", false, 0);
    mqtt.setWill(TOPIC_SOLAR_STATUS, will, true, 1);
    if (mqtt.connect("sogal-A")) {
        publish_status(true);
        Serial.printf("[%lu] mqtt connected\n", millis());
    } else {
        Serial.printf("[%lu] mqtt connect failed\n", millis());
    }
}

/* Reconnect with exponential backoff, 1 s to 30 s, so a broken link does not
 * turn into a tight loop of connection attempts against the broker. */
static void service_network(unsigned long now)
{
    if ((long)(now - next_connect_ms) < 0)
        return;
    connect_mqtt();
    if (mqtt.connected()) {
        backoff_ms = BACKOFF_MIN_MS;
    } else {
        next_connect_ms = millis() + backoff_ms;
        backoff_ms = min(backoff_ms * 2, (unsigned long)BACKOFF_MAX_MS);
    }
}

static quality_t read_temp(uint8_t addr, float *out_c)
{
    return sensors_read_tmp117(addr, out_c) ? QUALITY_OK : QUALITY_FAULT;
}

static solar_sample_t read_solar()
{
    solar_sample_t s;
    s.tank_q = read_temp(A_ADDR_TANK, &s.tank_c);
    s.collector_q = read_temp(A_ADDR_COLLECTOR, &s.collector_c);
    s.ambient_q = read_temp(A_ADDR_AMBIENT, &s.ambient_c);
    return s;
}

void setup()
{
    Serial.begin(115200);
    sensors_begin(A_I2C_SCL, A_I2C_SDA);

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    mqtt.begin(BROKER_HOST, BROKER_PORT, net);
    mqtt.setTimeout(MQTT_TIMEOUT_MS);
    mqtt.setKeepAlive(MQTT_KEEPALIVE_S);
}

void loop()
{
    if (WiFi.status() != WL_CONNECTED)
        return;
    unsigned long now = millis();
    if (!mqtt.connected()) {
        service_network(now);
        return;
    }

    if (now - last_publish_ms >= PUBLISH_MS) {
        last_publish_ms = now;
        solar_sample_t s = read_solar();
        char buf[256];
        if (proto_encode_solar(buf, sizeof buf, ++seq, &s) > 0)
            mqtt.publish(TOPIC_SOLAR_TELEMETRY, buf, false, 0);
        publish_status(true);
    }
    mqtt.loop();
}
