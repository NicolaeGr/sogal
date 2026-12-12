#include "actuators.h"

#include <Arduino.h>

#include "board.h"

static void set_relay(int pin, bool on)
{
    digitalWrite(pin, on == (bool)RELAY_ACTIVE_HIGH ? HIGH : LOW);
}

void actuators_begin(void)
{
    pinMode(B_MIX_OPEN_PIN, OUTPUT);
    pinMode(B_MIX_CLOSE_PIN, OUTPUT);
    set_relay(B_MIX_OPEN_PIN, false);
    set_relay(B_MIX_CLOSE_PIN, false);
}

void actuators_set_mixer(int dir)
{
    set_relay(B_MIX_OPEN_PIN, dir > 0);
    set_relay(B_MIX_CLOSE_PIN, dir < 0);
}
