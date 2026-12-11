#include "sensors.h"

#include <Wire.h>

#include "board.h"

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
    pinMode(B_FLOW_PIN, INPUT); /* the module has its own pull-up */
    attachInterrupt(digitalPinToInterrupt(B_FLOW_PIN), on_flow_pulse, FALLING);
}

bool sensors_read_tmp117(uint8_t addr, float *out_c)
{
    Wire.beginTransmission(addr);
    Wire.write((uint8_t)0x00); /* temperature register */
    if (Wire.endTransmission(false) != 0)
        return false;
    if (Wire.requestFrom((int)addr, 2) != 2)
        return false;
    int16_t raw = ((int16_t)Wire.read() << 8) | (uint8_t)Wire.read();
    *out_c = (float)raw / 128.0f;
    return true;
}

bool sensors_read_bh1750(uint8_t addr, float *out_lux)
{
    Wire.beginTransmission(addr);
    Wire.write((uint8_t)0x01); /* power on */
    if (Wire.endTransmission() != 0)
        return false;
    Wire.beginTransmission(addr);
    Wire.write((uint8_t)0x10); /* continuous, high resolution */
    if (Wire.endTransmission() != 0)
        return false;

    delay(180);
    if (Wire.requestFrom((int)addr, 2) != 2)
        return false;
    uint16_t raw = ((uint16_t)Wire.read() << 8) | (uint8_t)Wire.read();
    *out_lux = (float)raw / 1.2f;
    return true;
}

float sensors_flow_lpm(uint32_t elapsed_ms)
{
    uint32_t pulses;
    noInterrupts();
    pulses = flow_pulses;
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
    float hz = (float)delta * 1000.0f / (float)elapsed_ms;
    return hz / FLOW_HZ_PER_LPM;
}
