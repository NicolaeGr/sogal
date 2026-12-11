#include <WiFi.h>
#include <MQTT.h>

#include "board.h"
#include "protocol.h"
#include "sensors.h"
#include "topics.h"

WiFiClient net;
MQTTClient mqtt(512, 512);

static unsigned seq = 0;
static unsigned long lastPub = 0;

static void publish_status(bool online)
{
    char buf[96];
    if (proto_encode_status(buf, sizeof buf, "A", online, ++seq) > 0)
        mqtt.publish(TOPIC_SOLAR_STATUS, buf, true, 1); /* retained, QoS1 */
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

/* Roof sensors on the local I2C bus; irradiance is optional. */
static solar_sample_t read_solar()
{
    solar_sample_t s;

    if (sensors_read_tmp117(A_ADDR_TANK, &s.tank_c))
        s.tank_q = QUALITY_OK;
    else {
        s.tank_c = SENSOR_FAULT_C;
        s.tank_q = QUALITY_FAULT;
    }
    if (sensors_read_tmp117(A_ADDR_COLLECTOR, &s.collector_c))
        s.collector_q = QUALITY_OK;
    else {
        s.collector_c = SENSOR_FAULT_C;
        s.collector_q = QUALITY_FAULT;
    }
    if (sensors_read_tmp117(A_ADDR_AMBIENT, &s.ambient_c))
        s.ambient_q = QUALITY_OK;
    else {
        s.ambient_c = SENSOR_FAULT_C;
        s.ambient_q = QUALITY_FAULT;
    }

    float lux;
    if (sensors_read_bh1750(A_ADDR_LUX, &lux))
        Serial.printf("lux %.1f\n", lux);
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
    if (now - lastPub >= 5000) {
        lastPub = now;
        solar_sample_t s = read_solar();
        char buf[256];
        if (proto_encode_solar(buf, sizeof buf, ++seq, NULL, &s) > 0)
            mqtt.publish(TOPIC_SOLAR_TELEMETRY, buf, false, 0); /* QoS0 */
        publish_status(true);
    }
    mqtt.loop();
}
