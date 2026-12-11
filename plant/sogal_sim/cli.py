"""Run the plant model standalone and print/CSV its trace.

    PYTHONPATH=plant python -m sogal_sim --days 1 --print-every 3600
    PYTHONPATH=plant python -m sogal_sim --days 3 --csv results/day.csv
"""

import argparse
import csv
import os

from .config import SimConfig
from .plant import Plant

CSV_COLUMNS = [
    "t_s", "day", "tod_h", "tank_c", "collector_c", "ambient_c", "cold_c",
    "mix_c", "outlet_c", "flow_lpm", "valve_pct", "pump", "gas",
    "solar_kwh", "gas_kwh",
]


def _row(plant: Plant) -> list:
    t = plant.truth()
    return [
        f"{plant.t_s:.0f}", t["day"], f"{t['tod_s'] / 3600:.2f}",
        f"{t['tank_c']:.2f}", f"{t['collector_c']:.2f}", f"{t['ambient_c']:.2f}",
        f"{t['cold_c']:.2f}", f"{t['mix_c']:.2f}", f"{t['outlet_c']:.2f}",
        f"{t['flow_lpm']:.2f}", f"{t['valve_pos'] * 100:.0f}",
        int(t["pump_on"]), int(t["gas_on"]),
        f"{t['solar_kwh']:.3f}", f"{t['gas_kwh']:.3f}",
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Sogal plant simulator")
    ap.add_argument("--days", type=float, default=1.0, help="simulated days")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--dt", type=float, default=1.0, help="step, seconds")
    ap.add_argument("--csv", help="write the full trace to this CSV")
    ap.add_argument("--print-every", type=float, default=3600.0,
                    help="print a line every N simulated seconds (0 = off)")
    args = ap.parse_args(argv)

    cfg = SimConfig(dt_s=args.dt, seed=args.seed)
    plant = Plant(cfg)
    steps = int(args.days * cfg.day_s / cfg.dt_s)

    writer = None
    fh = None
    if args.csv:
        parent = os.path.dirname(args.csv)
        if parent:
            os.makedirs(parent, exist_ok=True)
        fh = open(args.csv, "w", newline="")
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)

    next_print = 0.0
    print(f"{'day':>3} {'time':>5} {'tank':>6} {'coll':>6} {'amb':>6} "
          f"{'mix':>6} {'out':>6} {'flow':>5} {'valve':>5} {'pump':>4}")
    for _ in range(steps):
        plant.step()
        if writer:
            writer.writerow(_row(plant))
        if args.print_every > 0 and plant.t_s >= next_print:
            next_print += args.print_every
            t = plant.truth()
            hh = int(t["tod_s"] // 3600)
            mm = int((t["tod_s"] % 3600) // 60)
            print(f"{t['day']:>3} {hh:02d}:{mm:02d} {t['tank_c']:>6.1f} "
                  f"{t['collector_c']:>6.1f} {t['ambient_c']:>6.1f} "
                  f"{t['mix_c']:>6.1f} {t['outlet_c']:>6.1f} "
                  f"{t['flow_lpm']:>5.1f} {t['valve_pos'] * 100:>5.0f} "
                  f"{int(t['pump_on']):>4}")

    if fh:
        fh.close()

    t = plant.truth()
    print(f"\n{args.days:g} day(s): tank {t['tank_c']:.1f} C, "
          f"solar {t['solar_kwh']:.2f} kWh, gas {t['gas_kwh']:.2f} kWh")
    if args.csv:
        print(f"trace written to {args.csv}")
    return 0
