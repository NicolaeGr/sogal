#include "actuators.h"

#include "board.h"

static inline void write_pin(int pin, bool closed)
{
    bool level = RELAY_ACTIVE_HIGH ? closed : !closed;
    digitalWrite(pin, level ? HIGH : LOW);
}

void actuators_begin(void)
{
    pinMode(B_MIX_OPEN_PIN, OUTPUT);
    pinMode(B_MIX_CLOSE_PIN, OUTPUT);
    pinMode(B_PUMP_PIN, OUTPUT);
    write_pin(B_MIX_OPEN_PIN, false);
    write_pin(B_MIX_CLOSE_PIN, false);
    write_pin(B_PUMP_PIN, false);
}

void actuators_set_mixer(int dir)
{
    write_pin(B_MIX_OPEN_PIN, dir > 0);
    write_pin(B_MIX_CLOSE_PIN, dir < 0);
}

void actuators_set_pump(bool on)
{
    write_pin(B_PUMP_PIN, on);
}
