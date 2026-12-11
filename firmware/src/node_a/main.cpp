#include <WiFi.h>
#include <MQTT.h>

#include "board.h"
#include "protocol.h"
#include "sensors.h"

#define PUBLISH_MS 5000

static WiFiClient net;
static MQTTClient mqtt(512, 512);

static unsigned seq = 0;
static unsigned long last_publish_ms = 0;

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
