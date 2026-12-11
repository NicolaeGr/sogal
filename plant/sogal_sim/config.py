"""Parameters for the Sogal plant model.

Units are SI unless the name says otherwise. Temperatures are degrees Celsius,
flows litres per minute, power watts, energy kilowatt-hours. Every value here
is a starting guess for a small domestic installation; the simulator is the
place to tune them.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SimConfig:
    dt_s: float = 1.0
    day_s: float = 86400.0
    sunrise_s: float = 6 * 3600
    sunset_s: float = 20 * 3600

    # Sun and weather (summer experiment)
    solar_peak_w_m2: float = 950.0
    ambient_mean_c: float = 22.0
    ambient_amp_c: float = 6.0
    ambient_daily_bias_c: float = 1.5
    cold_mean_c: float = 18.0
    cold_drift_amp_c: float = 0.6
    lux_per_w_m2: float = 120.0

    # Collector and tank: 2.5 m2 of collector on a 120 l tank is sized so a
    # clear summer day drives the tank close to its limit by mid-afternoon.
    collector_area_m2: float = 2.5
    collector_eff: float = 0.80
    collector_ua_w_per_k: float = 8.0
    tank_volume_l: float = 120.0
    tank_ua_w_per_k: float = 2.0
    circulation_lpm: float = 5.0
    max_tank_c: float = 95.0

    # Water properties
    water_cp_j_per_kgk: float = 4186.0
    water_rho_kg_per_l: float = 1.0

    # Valves and heater
    tmv_c: float = 48.0
    setpoint_c: float = 42.0
    gas_target_c: float = 45.0
    # A real heater will not ignite when its inlet is already within a few
    # degrees of its own setpoint: it would add heat it cannot control and
    # short-cycle. This keeps gas off while the mixer blends solar water
    # down to the delivery setpoint.
    gas_lockout_band_c: float = 5.0
    gas_power_w: float = 20000.0
    gas_min_flow_lpm: float = 2.5
    gas_max_inlet_c: float = 65.0
    valve_travel_s: float = 120.0
    mix_tau_s: float = 5.0

    # Sensors
    sensor_noise_c: float = 0.05
    sensor_quant_c: float = 0.01
    flow_noise_lpm: float = 0.05

    seed: int = 1
