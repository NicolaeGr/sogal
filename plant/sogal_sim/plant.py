"""The Sogal physical plant: a vented solar heater, pressure tank, TMV, mixer
and gas heater.

The model is the authority on physical state. It advances on a fixed time step,
accepts the 3-way valve direction the firmware drives on the mixer relays, and
exposes sensor-ready values through `sensors()`.

The water lives in the roof-mounted solar heater: a panel of tubes that heats
in the sun and stratifies, hot at the top and cold at the bottom. It is vented,
with a relief valve at the top, so it never holds pressure. Cold mains enters
at the bottom and hot water leaves the top. A pump then pushes that hot water
into a small pressure tank (a bladder with an air cushion) which supplies the
house at pressure; the pump is cut by a pressure switch, not by the firmware.
The house holds the TMV (passive 48 C clamp), the motorised 3-way valve, the
tankless gas heater and the taps.

It is deterministic for a given seed: the same seed and the same actuator
inputs produce the same trace.
"""

import random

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
        self.t_s = 0.0
        self.tod_s = cfg.sunrise_s - 1 * 3600  # start before dawn
        self.day = 0
        self.ambient_c = cfg.ambient_mean_c
        self.cold_c = cfg.cold_mean_c
        self.tank_c = cfg.cold_mean_c
        self.valve_pos = 1.0    # firmware assumes fully solar at boot
        self.tmv_out_c = cfg.cold_mean_c
        self.mix_c = cfg.cold_mean_c
        self.outlet_c = cfg.cold_mean_c
        self.flow_lpm = 0.0
        self.manual_draw_lpm = 0.0   # operator-held tap, independent of schedule
        self.solar_w_m2 = 0.0
        self.gas_on = False
        self.solar_kwh = 0.0
        self.gas_kwh = 0.0
        self.drawn_l = 0.0           # total water drawn at the taps
        self._cloud = 1.0
        self._events: list[tuple[float, float, float]] = []
        self._day_bias_c = 0.0

        # Operator overrides and injected faults. These are the only ways the
        # control room touches the physical world; nothing here fakes MQTT.
        self.gas_refuse = False        # heater never fires
        self.ambient_offset_c = 0.0    # added to the ambient sine
        self.irradiance_scale = 1.0    # multiplies the solar sine

        self._init_heater()
        self._new_day()

    def _init_heater(self) -> None:
        self._slugs: list[list[float]] = [[self.cfg.cold_mean_c,
                                           self.cfg.heater_volume_l]]

    # -- per-day randomness ---------------------------------------------

    def _new_day(self) -> None:
        cfg = self.cfg
        rng = random.Random(self.cfg.seed * 100003 + self.day)
        self._rng = rng
        self._day_bias_c = rng.uniform(-cfg.ambient_daily_bias_c,
                                       cfg.ambient_daily_bias_c)
        self._cloud = 1.0
        self.cold_c = weather.cold_mains_c(cfg, self._day_bias_c, self.tod_s)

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

        This is how a run starts in the afternoon with a hot heater: the heat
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

    # -- heater slug helpers --------------------------------------------

    def _top_c(self) -> float:
        return self._slugs[0][0] if self._slugs else self.cold_c

    def _bottom_c(self) -> float:
        return self._slugs[-1][0] if self._slugs else self.cold_c

    def _mean_c(self) -> float:
        vol = sum(v for _, v in self._slugs)
        if vol <= 1e-9:
            return self.cold_c
        return sum(t * v for t, v in self._slugs) / vol

    def _merge(self) -> None:
        eps = self.cfg.heater_mix_epsilon_c
        merged: list[list[float]] = []
        for t, v in self._slugs:
            if v <= 1e-9:
                continue
            if merged and abs(t - merged[-1][0]) < eps:
                old_t, old_v = merged[-1]
                merged[-1] = [(old_t * old_v + t * v) / (old_v + v), old_v + v]
            else:
                merged.append([t, v])
        self._slugs = merged

    def _stabilize(self) -> None:
        """Full-mix any hot-below-cold inversion, bottom to top, then clamp.

        A stable thermocline (hot on top, cold at the bottom) is left alone.
        This is the discrete stand-in for natural convection: hot water rises
        through colder water, cold water sinks.
        """
        self._merge()
        changed = True
        while changed:
            changed = False
            out: list[list[float]] = []
            i = 0
            while i < len(self._slugs):
                if i + 1 < len(self._slugs) and \
                        self._slugs[i + 1][0] > self._slugs[i][0] + self.cfg.heater_inversion_c:
                    upper, lower = self._slugs[i], self._slugs[i + 1]
                    vol = upper[1] + lower[1]
                    temp = (upper[0] * upper[1] + lower[0] * lower[1]) / vol
                    out.append([temp, vol])
                    i += 2
                    changed = True
                else:
                    out.append(self._slugs[i])
                    i += 1
            self._slugs = out
        self._slugs = [s for s in self._slugs if s[1] > 1e-9]

        lo = self.cold_c - 1.0
        hi = self.cfg.max_heater_c
        for s in self._slugs:
            s[0] = _clamp(s[0], lo, hi)

    def _draw_from_top(self, dv_l: float) -> float:
        """Remove `dv_l` from the top and return its temperature."""
        if dv_l <= 0.0:
            return self._top_c()
        taken = 0.0
        acc = 0.0
        while dv_l > 1e-9 and self._slugs:
            t, v = self._slugs[0]
            take = min(v, dv_l)
            acc += t * take
            taken += take
            if take >= v - 1e-9:
                self._slugs.pop(0)
            else:
                self._slugs[0][1] = v - take
            dv_l -= take
        if taken <= 1e-9:
            return self._top_c()
        return acc / taken

    def _fill_bottom(self, dv_l: float) -> None:
        if dv_l <= 0.0:
            return
        self._slugs.append([self.cold_c, dv_l])
        self._merge()

    def _profile(self, n: int = 12) -> list[float]:
        """Top-to-bottom temperatures sampled at `n` levels, for display."""
        total = sum(v for _, v in self._slugs)
        if total <= 1e-9:
            return [round(self.cold_c, 2)] * n
        out: list[float] = []
        pos = 0.0
        idx = 0
        for k in range(n):
            target = total * (k + 0.5) / n
            while idx < len(self._slugs) and pos + self._slugs[idx][1] < target:
                pos += self._slugs[idx][1]
                idx += 1
            if idx < len(self._slugs):
                out.append(round(self._slugs[idx][0], 2))
            else:
                out.append(round(self._slugs[-1][0], 2))
        return out

    # -- simulation step -------------------------------------------------

    def step(self, valve_dir: int = 0, dt_s: float | None = None) -> None:
        cfg = self.cfg
        dt = cfg.dt_s if dt_s is None else dt_s

        self.t_s += dt
        self.tod_s += dt
        if self.tod_s >= cfg.day_s:
            self.tod_s -= cfg.day_s
            self.day += 1
            self._new_day()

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

        self._advance_valve(valve_dir, dt)

        # Domestic draw: out of the heater top, cold mains in at the bottom.
        self.flow_lpm = self._usage_lpm()
        dv_draw = self.flow_lpm / 60.0 * dt
        heater_out_c = self._draw_from_top(dv_draw)
        if dv_draw > 0.0:
            self._fill_bottom(dv_draw)
            self.drawn_l += dv_draw

        self._apply_solar(solar_w_m2, dt)
        self._heat_transfer(dt)
        self._stabilize()

        self._run_buffer(dt)
        self._run_domestic(dt, heater_out_c)

    def _apply_solar(self, solar_w_m2: float, dt: float) -> None:
        cfg = self.cfg
        p_solar = cfg.heater_eff * cfg.heater_area_m2 * solar_w_m2
        total = sum(v for _, v in self._slugs) or cfg.heater_volume_l
        for s in self._slugs:
            t, v = s
            frac = v / total
            q = p_solar * frac * dt
            c = v * cfg.water_rho_kg_per_l * cfg.water_cp_j_per_kgk
            if c > 1e-9:
                s[0] = t + q / c
        self.solar_kwh += p_solar * dt / 3.6e6

    def _heat_transfer(self, dt: float) -> None:
        cfg = self.cfg
        if len(self._slugs) > 1:
            k = cfg.heater_cond_w_per_k
            for i in range(len(self._slugs) - 1):
                t1, v1 = self._slugs[i]
                t2, v2 = self._slugs[i + 1]
                q = k * (t1 - t2) * dt
                c1 = v1 * cfg.water_rho_kg_per_l * cfg.water_cp_j_per_kgk
                c2 = v2 * cfg.water_rho_kg_per_l * cfg.water_cp_j_per_kgk
                if c1 > 1e-9:
                    self._slugs[i][0] = t1 - q / c1
                if c2 > 1e-9:
                    self._slugs[i + 1][0] = t2 + q / c2

        total = self.cfg.heater_volume_l
        for s in self._slugs:
            t, v = s
            frac = v / total if total > 0 else 0.0
            q = cfg.heater_ua_w_per_k * frac * (t - self.ambient_c) * dt
            c = v * cfg.water_rho_kg_per_l * cfg.water_cp_j_per_kgk
            if c > 1e-9:
                s[0] = t - q / c

    def _run_buffer(self, dt: float) -> None:
        """Pressure tank on the hot line, tracking the heater top."""
        alpha = _clamp(dt / self.cfg.tank_tau_s, 0.0, 1.0)
        self.tank_c += (self._top_c() - self.tank_c) * alpha

    def _advance_valve(self, direction: int, dt: float) -> None:
        rate = dt / self.cfg.valve_travel_s
        if direction > 0:
            self.valve_pos = min(1.0, self.valve_pos + rate)
        elif direction < 0:
            self.valve_pos = max(0.0, self.valve_pos - rate)

    def _run_domestic(self, dt: float, heater_out_c: float) -> None:
        cfg = self.cfg
        alpha = _clamp(dt / cfg.tmv_tau_s, 0.0, 1.0)
        mix_alpha = _clamp(dt / cfg.mix_tau_s, 0.0, 1.0)

        if self.flow_lpm > 0.0:
            tmv_target = min(heater_out_c, cfg.tmv_c)
            self.tmv_out_c += (tmv_target - self.tmv_out_c) * alpha

        mix_ideal = self.valve_pos * self.tmv_out_c + (1.0 - self.valve_pos) * self.cold_c
        if self.flow_lpm > 0.0:
            self.mix_c += (mix_ideal - self.mix_c) * mix_alpha

        self._run_gas_heater(dt)

    def _run_gas_heater(self, dt: float) -> None:
        cfg = self.cfg
        self.gas_on = False
        self.outlet_c = self.mix_c
        if self.gas_refuse:
            return
        if self.flow_lpm < cfg.gas_min_flow_lpm:
            return
        if self.mix_c > cfg.gas_max_inlet_c:
            return  # too hot to fire; pass through
        if self.mix_c >= cfg.gas_target_c - cfg.gas_lockout_band_c:
            return
        m_dot = self.flow_lpm / 60.0 * cfg.water_rho_kg_per_l
        if m_dot <= 0.0:
            return
        max_rise = cfg.gas_power_w / (m_dot * cfg.water_cp_j_per_kgk)
        target = min(cfg.gas_target_c, self.mix_c + max_rise)
        if target > self.mix_c:
            self.gas_on = True
            self.outlet_c = target
            q_gas = m_dot * cfg.water_cp_j_per_kgk * (target - self.mix_c)
            self.gas_kwh += q_gas * dt / 3.6e6

    # -- sensor-facing values -------------------------------------------

    def _sensor(self, value_c: float) -> float:
        cfg = self.cfg
        noisy = value_c + self.sensor_rng.gauss(0.0, cfg.sensor_noise_c)
        return round(noisy / cfg.sensor_quant_c) * cfg.sensor_quant_c

    def sensors(self) -> dict:
        cfg = self.cfg
        flow = max(0.0, self.flow_lpm
                   + self.sensor_rng.gauss(0.0, cfg.flow_noise_lpm))
        return {
            "A": {
                "tank_c": self._sensor(self.tank_c),
                "collector_c": self._sensor(self._top_c()),
                "ambient_c": self._sensor(self.ambient_c),
                "lux": round(self.solar_w_m2 * cfg.lux_per_w_m2, 1),
            },
            "B": {
                "cold_c": self._sensor(self.cold_c),
                "hot_c": self._sensor(self.tmv_out_c),
                "mix_c": self._sensor(self.mix_c),
                "outlet_c": self._sensor(self.outlet_c),
                "flow_lpm": round(flow, 2),
            },
        }

    def truth(self) -> dict:
        return {
            "heater_top_c": self._top_c(),
            "heater_mean_c": self._mean_c(),
            "heater_bottom_c": self._bottom_c(),
            "heater_profile": self._profile(),
            "heater_volume_l": sum(v for _, v in self._slugs),
            "tank_c": self.tank_c,
            "tank_volume_l": self.cfg.tank_volume_l,
            "collector_c": self._top_c(),
            "ambient_c": self.ambient_c,
            "cold_c": self.cold_c,
            "hot_line_c": self.tmv_out_c,
            "mix_c": self.mix_c,
            "outlet_c": self.outlet_c,
            "flow_lpm": self.flow_lpm,
            "manual_draw_lpm": self.manual_draw_lpm,
            "solar_w_m2": self.solar_w_m2,
            "valve_pos": self.valve_pos,
            "gas_on": self.gas_on,
            "solar_kwh": self.solar_kwh,
            "gas_kwh": self.gas_kwh,
            "drawn_l": self.drawn_l,
            "day": self.day,
            "tod_s": self.tod_s,
        }
