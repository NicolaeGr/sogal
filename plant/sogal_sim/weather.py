"""Sun, ambient temperature and cold mains over a day, with per-day variance."""

from math import pi, sin

from .config import SimConfig


def irradiance(tod_s: float, cfg: SimConfig, cloud: float = 1.0) -> float:
    """Solar irradiance on the collector, W/m^2. Zero outside sunrise..sunset."""
    if tod_s <= cfg.sunrise_s or tod_s >= cfg.sunset_s:
        return 0.0
    x = (tod_s - cfg.sunrise_s) / (cfg.sunset_s - cfg.sunrise_s)
    return cfg.solar_peak_w_m2 * sin(pi * x) * cloud


def ambient_c(tod_s: float, cfg: SimConfig, day_bias_c: float) -> float:
    """Ambient air temperature: daily sine, coldest around 05:00."""
    phase = 2.0 * pi * (tod_s - 15 * 3600) / cfg.day_s
    return cfg.ambient_mean_c + day_bias_c + cfg.ambient_amp_c * sin(phase)


def cold_mains_c(cfg: SimConfig, day_bias_c: float, tod_s: float) -> float:
    """Mains water temperature: a summer constant with a slight night dip.

    Ground and mains water barely move over a summer day; the small sine is
    coldest around 05:00 and only a fraction of a degree either side of the
    mean, so it never dominates the tank energy balance.
    """
    phase = 2.0 * pi * (tod_s - 5 * 3600) / cfg.day_s
    return cfg.cold_mean_c + 0.3 * day_bias_c \
        + cfg.cold_drift_amp_c * sin(phase)
