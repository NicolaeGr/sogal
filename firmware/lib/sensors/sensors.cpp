#include "sensors.h"

#include <Arduino.h>
#include <Wire.h>

#include "board.h"

#define TMP117_REG_TEMP 0x00
#define TMP117_C_PER_LSB (1.0f / 128.0f)

static volatile uint32_t flow_pulses = 0;
static uint32_t flow_last_pulses = 0;
static bool flow_started = false;

static void IRAM_ATTR on_flow_pulse()
{
    flow_pulses = flow_pulses + 1;
}

void sensors_begin(int scl_pin, int sda_pin)
{
    Wire.begin(sda_pin, scl_pin, 100000);
}

void sensors_begin_flow(void)
{
    pinMode(B_FLOW_PIN, INPUT); /* the YF-S201 has its own pull-up */
    attachInterrupt(digitalPinToInterrupt(B_FLOW_PIN), on_flow_pulse, FALLING);
}

bool sensors_read_tmp117(uint8_t addr, float *out_c)
{
    *out_c = SENSOR_FAULT_C;
    Wire.beginTransmission(addr);
    Wire.write((uint8_t)TMP117_REG_TEMP);
    if (Wire.endTransmission(false) != 0)
        return false;
    if (Wire.requestFrom((int)addr, 2) != 2)
        return false;
    uint8_t hi = Wire.read();
    uint8_t lo = Wire.read();
    int16_t raw = (int16_t)((hi << 8) | lo);
    *out_c = raw * TMP117_C_PER_LSB;
    return true;
}

float sensors_flow_lpm(uint32_t elapsed_ms)
{
    noInterrupts();
    uint32_t pulses = flow_pulses;
    interrupts();

    if (!flow_started) {
        flow_started = true;
        flow_last_pulses = pulses;
        return 0.0f;
    }
    if (elapsed_ms == 0)
        return 0.0f;

    uint32_t delta = pulses - flow_last_pulses;
    flow_last_pulses = pulses;
    float litres = delta / FLOW_PULSES_PER_LITRE;
    return litres * 60000.0f / elapsed_ms;
}
