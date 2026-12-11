"""The Sogal plant model: tank, collector, usage, mixing valve, TMV, gas heater.

The model is the authority on physical state. It advances on a fixed time step,
accepts actuator inputs (valve direction and pump, as the firmware drives them
on pins), and exposes sensor-ready values through `sensors()`.

It is deterministic for a given seed: the same seed and the same actuator
inputs produce the same trace, which is what makes a test run repeatable.
"""

import random
from math import pi

from .config import SimConfig
from . import weather


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


class Plant:
    def __init__(self, cfg: SimConfig | None = None):
        self.cfg = cfg or SimConfig()
        self.sensor_rng = random.Random(self.cfg.seed ^ 0x5EED)
        self.usage_enabled = True
        self.reset()

    # -- lifecycle -------------------------------------------------------

    def reset(self) -> None:
        cfg = self.cfg
        self.t_s = 0.0          # elapsed simulated time
        self.tod_s = cfg.sunrise_s - 1 * 3600  # start before dawn
        self.day = 0
        self.tank_c = cfg.cold_mean_c
        self.collector_c = cfg.ambient_mean_c
        self.ambient_c = cfg.ambient_mean_c
        self.cold_c = cfg.cold_mean_c
        self.valve_pos = 1.0    # firmware assumes fully solar at boot
        self.mix_true_c = cfg.cold_mean_c
        self.outlet_c = cfg.cold_mean_c
        self.flow_lpm = 0.0
        self.manual_draw_lpm = 0.0   # operator-held tap, independent of schedule
        self.solar_w_m2 = 0.0
        self.pump_on = False
        self.gas_on = False
        self.solar_kwh = 0.0
        self.gas_kwh = 0.0
        self._cloud = 1.0
        self._events: list[tuple[float, float, float]] = []
        self._day_bias_c = 0.0

        # Operator overrides and injected faults. These are the only ways the
        # control room touches the physical world; nothing here fakes MQTT.
        self.gas_refuse = False        # heater never fires
        self.ambient_offset_c = 0.0    # added to the ambient sine
        self.irradiance_scale = 1.0    # multiplies the solar sine
        self._new_day()

    # -- per-day randomness ---------------------------------------------

    def _new_day(self) -> None:
        cfg = self.cfg
        rng = random.Random(self.cfg.seed * 100003 + self.day)
        self._rng = rng
        self._day_bias_c = rng.uniform(-cfg.ambient_daily_bias_c,
                                       cfg.ambient_daily_bias_c)
        self._cloud = 1.0
        self.cold_c = weather.cold_mains_c(cfg, self._day_bias_c, self.tod_s)

        # A small, repeating household usage pattern with jitter.
        base = [
            (7 * 3600, 8 * 60, 8.0),    # morning
            (13 * 3600, 5 * 60, 6.0),   # dishes
            (19 * 3600, 12 * 60, 10.0), # evening shower
        ]
        events = []
        for start, dur, flow in base:
            jitter = rng.uniform(-30 * 60, 30 * 60)
            events.append((
                max(0.0, start + jitter),
                dur * rng.uniform(0.7, 1.3),
                flow * rng.uniform(0.8, 1.2),
            ))
        self._events = events

    def _usage_lpm(self) -> float:
        total = self.manual_draw_lpm
        if self.usage_enabled:
            for start, dur, flow in self._events:
                if start <= self.tod_s < start + dur:
                    total += flow
        return total

    def seek(self, tod_s: float, usage: bool | None = None) -> None:
        """Restart the day and run the physics forward to `tod_s`.

        This is how a run starts in the afternoon with a hot tank: the heat
        is not injected, it is accumulated by the same model the rest of the
        simulation uses. With usage enabled the day's draws happen on the way.
        """
        if usage is not None:
            self.usage_enabled = usage
        self.reset()
        target = tod_s % self.cfg.day_s
        if target <= self.tod_s:
            target += self.cfg.day_s
        guard = int(2 * self.cfg.day_s / self.cfg.dt_s)
        while self.tod_s < target and guard > 0:
            self.step()
            guard -= 1

    def _auto_pump(self, solar_w_m2: float) -> bool:
        cfg = self.cfg
        return (
            solar_w_m2 > 50.0
            and self.tank_c < cfg.max_tank_c - 1.0
            and self.collector_c > self.tank_c + 2.0
        )

    # -- simulation step -------------------------------------------------

    def step(self, valve_dir: int = 0, pump_on: bool | None = None,
             dt_s: float | None = None) -> None:
        cfg = self.cfg
        dt = cfg.dt_s if dt_s is None else dt_s

        self.t_s += dt
        self.tod_s += dt
        if self.tod_s >= cfg.day_s:
            self.tod_s -= cfg.day_s
            self.day += 1
            self._new_day()

        # Weather: cloud is an Ornstein-Uhlenbeck-ish slow walk.
        self._cloud = _clamp(
            self._cloud + 0.02 * (1.0 - self._cloud)
            + self._rng.gauss(0.0, 0.03),
            0.25, 1.0,
        )
        solar_w_m2 = max(0.0, weather.irradiance(self.tod_s, cfg, self._cloud)
                         * self.irradiance_scale)
        self.solar_w_m2 = solar_w_m2
        self.ambient_c = (weather.ambient_c(self.tod_s, cfg, self._day_bias_c)
                          + self.ambient_offset_c)
        self.cold_c = weather.cold_mains_c(cfg, self._day_bias_c, self.tod_s)

        if pump_on is None:
            pump_on = self._auto_pump(solar_w_m2)
        self.pump_on = pump_on

        self._advance_valve(valve_dir, dt)
        self.flow_lpm = self._usage_lpm()

        hot_line_c = min(self.tank_c, cfg.tmv_c)
        mix_ideal_c = self.valve_pos * hot_line_c + (1.0 - self.valve_pos) * self.cold_c
        if self.flow_lpm > 0.0:
            alpha = _clamp(dt / cfg.mix_tau_s, 0.0, 1.0)
            self.mix_true_c += (mix_ideal_c - self.mix_true_c) * alpha

        self._run_gas_heater(dt)
        self._run_tank(solar_w_m2, dt)
        self._run_collector(solar_w_m2)

    def _advance_valve(self, direction: int, dt: float) -> None:
        rate = dt / self.cfg.valve_travel_s
        if direction > 0:
            self.valve_pos = min(1.0, self.valve_pos + rate)
        elif direction < 0:
            self.valve_pos = max(0.0, self.valve_pos - rate)

    def _run_gas_heater(self, dt: float) -> None:
        cfg = self.cfg
        self.gas_on = False
        self.outlet_c = self.mix_true_c
        if self.gas_refuse:
            return
        if self.flow_lpm < cfg.gas_min_flow_lpm:
            return
        if self.mix_true_c > cfg.gas_max_inlet_c:
            return  # too hot to fire; pass through
        # The inlet is already close to the heater's own setpoint: blending
        # has done the job, so the burner stays off instead of reheating the
        # water the mixer just cooled. This is the SOLAR_BLEND case.
        if self.mix_true_c >= cfg.gas_target_c - cfg.gas_lockout_band_c:
            return
        m_dot = self.flow_lpm / 60.0 * cfg.water_rho_kg_per_l
        if m_dot <= 0.0:
            return
        max_rise = cfg.gas_power_w / (m_dot * cfg.water_cp_j_per_kgk)
        target = min(cfg.gas_target_c, self.mix_true_c + max_rise)
        if target > self.mix_true_c:
            self.gas_on = True
            self.outlet_c = target
            q_gas = m_dot * cfg.water_cp_j_per_kgk * (target - self.mix_true_c)
            self.gas_kwh += q_gas * dt / 3.6e6

    def _run_tank(self, solar_w_m2: float, dt: float) -> None:
        cfg = self.cfg
        mass_kg = cfg.tank_volume_l * cfg.water_rho_kg_per_l
        p_solar = cfg.collector_eff * cfg.collector_area_m2 * solar_w_m2 \
            if self.pump_on else 0.0
        p_loss = cfg.tank_ua_w_per_k * (self.tank_c - self.ambient_c)
        q_draw = 0.0
        if self.flow_lpm > 0.0:
            m_dot = self.flow_lpm / 60.0 * cfg.water_rho_kg_per_l
            q_draw = m_dot * cfg.water_cp_j_per_kgk * (self.tank_c - self.cold_c)
        d_t = (p_solar - p_loss - q_draw) / (mass_kg * cfg.water_cp_j_per_kgk)
        self.tank_c += d_t * dt
        self.tank_c = _clamp(self.tank_c, self.cold_c - 1.0, cfg.max_tank_c)
        self.solar_kwh += p_solar * dt / 3.6e6

    def _run_collector(self, solar_w_m2: float) -> None:
        cfg = self.cfg
        p_solar = cfg.collector_eff * cfg.collector_area_m2 * solar_w_m2
        if self.pump_on and solar_w_m2 > 0.0:
            m_flow = cfg.circulation_lpm / 60.0 * cfg.water_rho_kg_per_l
            self.collector_c = self.tank_c + p_solar / (m_flow * cfg.water_cp_j_per_kgk)
        else:
            self.collector_c = self.ambient_c + p_solar / cfg.collector_ua_w_per_k
        self.collector_c = _clamp(self.collector_c, self.ambient_c, 150.0)

    # -- sensor-facing values -------------------------------------------

    def _sensor(self, value_c: float) -> float:
        cfg = self.cfg
        noisy = value_c + self.sensor_rng.gauss(0.0, cfg.sensor_noise_c)
        return round(noisy / cfg.sensor_quant_c) * cfg.sensor_quant_c

    def sensors(self) -> dict:
        cfg = self.cfg
        flow = max(0.0, self.flow_lpm
                   + self.sensor_rng.gauss(0.0, cfg.flow_noise_lpm))
        hot_line_c = min(self.tank_c, cfg.tmv_c)
        return {
            "A": {
                "tank_c": self._sensor(self.tank_c),
                "collector_c": self._sensor(self.collector_c),
                "ambient_c": self._sensor(self.ambient_c),
                "lux": round(self.solar_w_m2 * cfg.lux_per_w_m2, 1),
            },
            "B": {
                "cold_c": self._sensor(self.cold_c),
                "hot_c": self._sensor(hot_line_c),
                "mix_c": self._sensor(self.mix_true_c),
                "outlet_c": self._sensor(self.outlet_c),
                "flow_lpm": round(flow, 2),
            },
        }

    def truth(self) -> dict:
        return {
            "tank_c": self.tank_c,
            "collector_c": self.collector_c,
            "ambient_c": self.ambient_c,
            "cold_c": self.cold_c,
            "hot_line_c": min(self.tank_c, self.cfg.tmv_c),
            "mix_c": self.mix_true_c,
            "outlet_c": self.outlet_c,
            "flow_lpm": self.flow_lpm,
            "manual_draw_lpm": self.manual_draw_lpm,
            "solar_w_m2": self.solar_w_m2,
            "valve_pos": self.valve_pos,
            "pump_on": self.pump_on,
            "gas_on": self.gas_on,
            "solar_kwh": self.solar_kwh,
            "gas_kwh": self.gas_kwh,
            "day": self.day,
            "tod_s": self.tod_s,
        }
