#!/usr/bin/env python3
"""Run one scripted test scenario end to end and keep the evidence.

    nix develop -c python scripts/scenario.py baseline
    nix develop -c python scripts/scenario.py --list

Starts its own Mosquitto (18830), a Toxiproxy in front of each node's MQTT
link (A: 18832, B: 18833), both emulators running the *-lab firmware builds
(cosim 5691/5692) and the plant with its control room (8091), so it does not
touch a simulation already running on the default ports. While the
scenario's timeline plays (keyed to plant time, not wall time) it records:

    state.csv     plant truth every 0.5 s (wall time)
    mqtt.csv      every MQTT message seen by a recorder client
    serial_a.log  Node A UART (emulator stdout)
    serial_b.log  Node B UART: regime changes, MQTT connects, setpoint
    broker.log    Mosquitto log
    events.csv    what the script did and when
    grafic.png    temperatures, valve, gas and regime over time
    rezumat.md    events, regime changes and the measured numbers

into docs/results/<scenario>/.
"""

import argparse
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BROKER_PORT = 18830
PROXY = {"A": ("sogal_a", 18832), "B": ("sogal_b", 18833)}
TOXI_API = 18474
COSIM = {"A": 5691, "B": 5692}
WEB = 8091

# ------------------------------------------------------------------ scenarios
# (plant seconds after start, action, args). The firmware needs ~250 s to go
# GAS_ONLY -> TRIM -> BLEND (two 120 s dwells), so disturbances start later.

SCENARIOS = {
    "baseline": {
        "title": "Funcționare normală și schimbarea consemnului",
        "duration": 720,
        "events": [
            (10, "draw", {"lpm": 8}),
            (480, "setpoint", {"value": 45}),
        ],
    },
    "broker": {
        "title": "Brokerul MQTT oprit și repornit",
        "duration": 660,
        "events": [
            (10, "draw", {"lpm": 8}),
            (360, "broker_stop", {}),
            (480, "broker_start", {}),
        ],
    },
    "nod_a": {
        "title": "Legătura Nodului A întreruptă",
        "duration": 660,
        "events": [
            (10, "draw", {"lpm": 8}),
            (360, "link_cut", {"node": "A"}),
            (480, "link_restore", {"node": "A"}),
        ],
    },
    "senzor_b": {
        "title": "Senzorul T_amestec al Nodului B deconectat",
        "duration": 600,
        "events": [
            (10, "draw", {"lpm": 8}),
            (360, "fault", {"name": "mix", "kind": "disconnect", "on": True}),
            (420, "fault", {"name": "mix", "kind": "disconnect", "on": False}),
        ],
    },
    "latenta": {
        "title": "Rețea degradată: 300 ms ± 100 ms pe ambele legături",
        "duration": 600,
        "events": [
            (5, "latency", {"node": "A", "ms": 300, "jitter": 100}),
            (5, "latency", {"node": "B", "ms": 300, "jitter": 100}),
            (10, "draw", {"lpm": 8}),
        ],
    },
}

REGIMES = ["FAULT", "GAS_ONLY", "TRIM", "BLEND"]


# ------------------------------------------------------------------ helpers

def http(method, url, body=None, timeout=5):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw) if raw[:1] in (b"{", b"[") else raw


def wait_port(port, timeout=30):
    import socket
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"port {port} did not open")


class Lab:
    def __init__(self, out: Path, rate: float):
        self.out = out
        self.rate = rate
        self.procs = {}
        self.files = []

    def spawn(self, name, argv, log, **kw):
        f = open(self.out / log, "w")
        self.files.append(f)
        self.procs[name] = subprocess.Popen(argv, stdout=f, stderr=subprocess.STDOUT, **kw)

    def broker_start(self):
        conf = self.out / "mosquitto.conf"
        conf.write_text(f"listener {BROKER_PORT} 127.0.0.1\nallow_anonymous true\n"
                        "log_type all\nconnection_messages true\nlog_timestamp_format %H:%M:%S\n")
        f = open(self.out / "broker.log", "a")
        self.files.append(f)
        self.procs["broker"] = subprocess.Popen(["mosquitto", "-c", str(conf)], stdout=f,
                                                stderr=subprocess.STDOUT)
        wait_port(BROKER_PORT)

    def broker_stop(self):
        p = self.procs.pop("broker")
        p.send_signal(signal.SIGKILL)
        p.wait()

    def toxi(self, method, path, body=None):
        return http(method, f"http://127.0.0.1:{TOXI_API}{path}", body)

    def start(self, start_time):
        fw = ROOT / "firmware"
        if not os.environ.get("SOGAL_SKIP_BUILD"):
            subprocess.run(["pio", "run", "-d", str(fw), "-e", "nodea-lab", "-e", "nodeb-lab"],
                           check=True, stdout=subprocess.DEVNULL)
            for env in ("nodea-lab", "nodeb-lab"):
                subprocess.run([str(ROOT / "scripts" / "merge-emu.sh"), env], check=True,
                               stdout=subprocess.DEVNULL)
        self.broker_start()
        self.spawn("toxi", ["toxiproxy-server", "-port", str(TOXI_API)], "toxiproxy.log")
        wait_port(TOXI_API)
        for name, port in PROXY.values():
            try:
                self.toxi("DELETE", f"/proxies/{name}")
            except Exception:
                pass
            self.toxi("POST", "/proxies", {"name": name, "listen": f"127.0.0.1:{port}",
                                            "upstream": f"127.0.0.1:{BROKER_PORT}",
                                            "enabled": True})
        for node, port in COSIM.items():
            img = fw / ".pio" / "build" / f"node{node.lower()}-lab" / "merged.bin"
            self.spawn(f"emu_{node}", ["esp-emu", "--chip", "esp32", "--firmware", str(img),
                                       "--net", "user", "--cosim-tcp", f"127.0.0.1:{port}"],
                       f"serial_{node.lower()}.log")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "plant") + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        self.spawn("bridge", [sys.executable, "-m", "sogal_sim.bridge",
                              "--a-port", str(COSIM["A"]), "--b-port", str(COSIM["B"]),
                              "--web-port", str(WEB), "--broker", "127.0.0.1",
                              "--broker-port", str(BROKER_PORT), "--rate", str(self.rate),
                              "--start-time", start_time, "--no-usage",
                              "--status-every", "0"], "bridge.log", env=env)
        wait_port(WEB, timeout=60)

    def stop(self):
        for name in ("bridge", "emu_A", "emu_B", "toxi", "broker"):
            p = self.procs.get(name)
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
        for f in self.files:
            f.close()


class Recorder:
    """MQTT client on the broker itself (no proxy), reconnecting on its own."""

    def __init__(self, path: Path, clock):
        import paho.mqtt.client as mqtt
        self.clock = clock
        self.f = open(path, "w", newline="")
        self.w = csv.writer(self.f)
        self.w.writerow(["wall_s", "t_s", "topic", "retain", "payload"])
        self.lock = threading.Lock()
        try:
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="scenario-recorder")
        except AttributeError:
            self.c = mqtt.Client(client_id="scenario-recorder")
        self.c.on_connect = lambda c, *a: c.subscribe("sogal/#", qos=1)
        self.c.on_message = self._msg
        self.c.reconnect_delay_set(1, 2)
        self.c.connect_async("127.0.0.1", BROKER_PORT, keepalive=10)
        self.c.loop_start()
        self.t0 = time.monotonic()

    def _msg(self, client, userdata, m):
        with self.lock:
            self.w.writerow([f"{time.monotonic() - self.t0:.2f}", f"{self.clock():.1f}",
                             m.topic, int(m.retain), m.payload.decode("utf-8", "replace")])
            self.f.flush()

    def stop(self):
        self.c.loop_stop()
        self.f.close()


# ------------------------------------------------------------------ run

STATE_COLS = ["wall_s", "t_s", "tod", "tank_c", "hot_line_c", "cold_c", "mix_c", "outlet_c",
              "flow_lpm", "valve_pct", "valve_dir", "gas_on", "setpoint_c"]


def run(name, rate, start_time):
    sc = SCENARIOS[name]
    out = ROOT / "docs" / "results" / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    lab = Lab(out, rate)
    print(f"[{name}] {sc['title']}", flush=True)
    hh, _, mm = start_time.partition(":")
    t0_tod = [int(hh) * 3600 + int(mm or 0) * 60]   # plant starts here, at chip boot
    clock_now = [0.0]

    def clock():
        return clock_now[0]

    events = open(out / "events.csv", "w", newline="")
    ew = csv.writer(events)
    ew.writerow(["t_s", "action", "args"])
    rec = None
    try:
        lab.start(start_time)
        rec = Recorder(out / "mqtt.csv", clock)
        sf = open(out / "state.csv", "w", newline="")
        sw = csv.writer(sf)
        sw.writerow(STATE_COLS)
        pending = sorted(sc["events"], key=lambda e: e[0])
        wall0 = time.monotonic()
        last_print = 0
        while True:
            st = http("GET", f"http://127.0.0.1:{WEB}/api/state")
            tod = st["clock"]["tod_s"]
            t = (tod - t0_tod[0]) % 86400
            clock_now[0] = t
            tr = st["truth"]
            sw.writerow([f"{time.monotonic() - wall0:.2f}", f"{t:.0f}", st["clock"]["tod"],
                         f"{tr['tank_c']:.2f}", f"{tr['hot_line_c']:.2f}", f"{tr['cold_c']:.2f}",
                         f"{tr['mix_c']:.2f}", f"{tr['outlet_c']:.2f}", f"{tr['flow_lpm']:.2f}",
                         f"{tr['valve_pos'] * 100:.1f}", st["actuators"]["valve_dir"],
                         int(tr["gas_on"]), st["controls"]["setpoint_c"]])
            sf.flush()
            while pending and pending[0][0] <= t:
                at, action, args = pending.pop(0)
                do(lab, action, args)
                ew.writerow([f"{t:.0f}", action, json.dumps(args, ensure_ascii=False)])
                events.flush()
                print(f"[{name}] t={t:.0f}s {action} {args}", flush=True)
                if action != "draw":
                    screenshot(out, f"t{int(t):04d}_{action}")
            if t >= sc["duration"]:
                screenshot(out, f"t{int(t):04d}_final")
                break
            if time.monotonic() - last_print > 60:
                last_print = time.monotonic()
                print(f"[{name}] t={t:.0f}/{sc['duration']} s, wall {time.monotonic() - wall0:.0f} s",
                      flush=True)
            if lab.procs["bridge"].poll() is not None:
                raise RuntimeError("bridge exited, see bridge.log")
            time.sleep(0.5)
        sf.close()
    finally:
        if rec:
            rec.stop()
        events.close()
        lab.stop()
        shutil.rmtree(out / ".ffprofile", ignore_errors=True)
    report(name, out)


def do(lab, action, args):
    web = f"http://127.0.0.1:{WEB}"
    if action == "draw":
        http("POST", f"{web}/api/draw", {"on": True, "lpm": args["lpm"]})
    elif action == "draw_off":
        http("POST", f"{web}/api/draw", {"on": False})
    elif action == "setpoint":
        http("POST", f"{web}/api/setpoint", {"value": args["value"]})
    elif action == "fault":
        http("POST", f"{web}/api/fault", args)
    elif action == "broker_stop":
        lab.broker_stop()
    elif action == "broker_start":
        lab.broker_start()
    elif action in ("link_cut", "link_restore"):
        name = PROXY[args["node"]][0]
        lab.toxi("POST", f"/proxies/{name}", {"enabled": action == "link_restore"})
    elif action == "latency":
        name = PROXY[args["node"]][0]
        for stream in ("upstream", "downstream"):
            lab.toxi("POST", f"/proxies/{name}/toxics",
                     {"name": f"lat_{stream}", "type": "latency", "stream": stream,
                      "attributes": {"latency": args["ms"], "jitter": args["jitter"]}})
    else:
        raise ValueError(action)


def screenshot(out: Path, label: str):
    """Control room as the operator sees it (headless Firefox, own profile)."""
    ff = shutil.which("firefox")
    if not ff:
        return
    prof = out / ".ffprofile"
    prof.mkdir(exist_ok=True)
    subprocess.run([ff, "--headless", "-no-remote", "-profile", str(prof),
                    "--window-size=1500,2300", "--screenshot",
                    str(out / f"camera_control_{label}.png"), f"http://127.0.0.1:{WEB}/"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)


# ------------------------------------------------------------------ report

def serial_regimes(path: Path):
    """[(t_s, from, to)] from Node B's serial log; millis() is plant time."""
    out = []
    for line in path.read_text(errors="replace").splitlines():
        m = re.search(r"\[(\d+)\] regime (\w+) -> (\w+)", line)
        if m:
            out.append((int(m.group(1)) / 1000.0, m.group(2), m.group(3)))
    return out


def report(name, out: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    sc = SCENARIOS[name]
    rows = list(csv.DictReader(open(out / "state.csv")))
    t = [float(r["t_s"]) for r in rows]
    col = lambda k: [float(r[k]) for r in rows]
    events = list(csv.DictReader(open(out / "events.csv")))
    # Lines logged after the scenario's end come from the shutdown (the plant
    # stops answering I2C before the emulators are killed), not from the test.
    regs = [r for r in serial_regimes(out / "serial_b.log") if r[0] <= sc["duration"]]

    # serial millis() starts at boot, slightly before plant t=0: align on the
    # first regime-relevant timestamp by assuming boot == plant start.
    reg_t, reg_v = [0.0], ["GAS_ONLY"]
    for ts, _, to in regs:
        reg_t.append(ts)
        reg_v.append(to)
    reg_t.append(t[-1] if t else 0)
    reg_v.append(reg_v[-1])

    fig, ax = plt.subplots(3, 1, figsize=(12, 8), sharex=True,
                           gridspec_kw={"height_ratios": [3, 1.4, 1]})
    ax[0].plot(t, col("hot_line_c"), label="T_cald (după TMV)", color="#c0392b", lw=1.2)
    ax[0].plot(t, col("mix_c"), label="T_amestec", color="#2471a3", lw=1.6)
    ax[0].plot(t, col("outlet_c"), label="T_ieșire (după gaz)", color="#7d3c98", lw=1.2)
    ax[0].plot(t, col("cold_c"), label="T_rece", color="#5dade2", lw=1, ls=":")
    ax[0].step(t, col("setpoint_c"), label="consemn", color="#222222", lw=1, ls="--", where="post")
    ax[0].set_ylabel("°C")
    ax[0].legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=8)
    ax[0].grid(alpha=0.3)
    ax[1].plot(t, col("valve_pct"), color="#117a65", lw=1.4, label="poziția vanei, % solar")
    ax[1].fill_between(t, 0, [g * 100 for g in col("gas_on")], step="post", color="#f5b041",
                       alpha=0.35, label="gaz aprins")
    ax[1].set_ylim(-5, 105)
    ax[1].set_ylabel("%")
    ax[1].legend(loc="upper left", bbox_to_anchor=(1.01, 1), fontsize=8)
    ax[1].grid(alpha=0.3)
    ax[2].step(reg_t, [REGIMES.index(v) for v in reg_v], where="post", color="#222222", lw=1.6)
    ax[2].set_yticks(range(len(REGIMES)), REGIMES, fontsize=8)
    ax[2].set_ylim(-0.5, len(REGIMES) - 0.5)
    ax[2].set_ylabel("regim (Nod B)")
    ax[2].set_xlabel("timp de la pornire, s (timp simulat)")
    ax[2].grid(alpha=0.3)
    for e in events:
        if e["action"] in ("draw",):
            continue
        x = float(e["t_s"])
        for a in ax:
            a.axvline(x, color="#e74c3c", lw=1, ls="--", alpha=0.8)
        label = {"broker_stop": "broker oprit", "broker_start": "broker pornit",
                 "link_cut": "legătură A tăiată", "link_restore": "legătură A refăcută",
                 "setpoint": "consemn nou", "latency": "latență"}.get(e["action"], e["action"])
        if e["action"] == "fault":
            label = "defect " + ("activ" if json.loads(e["args"]).get("on") else "eliminat")
        ax[0].annotate(label, (x, 1.01), xycoords=("data", "axes fraction"),
                       va="bottom", ha="center", fontsize=8, color="#c0392b")
    fig.suptitle(sc["title"], fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "grafic.png", dpi=130)
    plt.close(fig)

    # numbers
    def window(lo, hi, key):
        return [float(r[key]) for r in rows if lo <= float(r["t_s"]) < hi]

    lines = [f"# {sc['title']}", "", "## Evenimente", "", "| t, s | acțiune | parametri |",
             "|---|---|---|"]
    lines += [f"| {e['t_s']} | {e['action']} | {e['args']} |" for e in events]
    lines += ["", "## Schimbări de regim (din monitorul serial al Nodului B)", "",
              "| t, s | din | în |", "|---|---|---|"]
    lines += [f"| {ts:.0f} | {a} | {b} |" for ts, a, b in regs]
    blend = [(s, e) for (s, v), (e, _) in zip(zip(reg_t, reg_v), zip(reg_t[1:], reg_v[1:]))
             if v == "BLEND"]
    # A setpoint step is a new transient, not a control error: measure the
    # stretch before it and the stretch after it (with its own settling) apart.
    for x in sorted(float(e["t_s"]) for e in events if e["action"] == "setpoint"):
        blend = [p for s, e in blend for p in ([(s, x), (x, e)] if s < x < e else [(s, e)])]
    lines += ["", "## Măsurători", ""]
    outs = col("outlet_c")
    lines.append(f"- T_ieșire maximă: {max(outs):.1f} °C" if outs else "- fără date")
    for s, e in blend:
        s2 = s + 60  # let it settle
        if e - s2 < 30:
            continue
        mix = window(s2, e, "mix_c")
        sp = window(s2, e, "setpoint_c")
        err = [abs(m - p) for m, p in zip(mix, sp)]
        if err:
            lines.append(f"- BLEND {s:.0f}–{e:.0f} s (după 60 s de stabilizare): "
                         f"eroare medie |T_amestec − consemn| = {sum(err) / len(err):.2f} °C, "
                         f"maximă {max(err):.2f} °C")
    moves = sum(1 for a, b in zip(rows, rows[1:]) if a["valve_dir"] != b["valve_dir"])
    lines.append(f"- schimbări ale comenzii releelor: {moves}")
    (out / "rezumat.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("scenario", nargs="*", help="scenario names (default: all)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--rate", type=float, default=0.0,
                    help="plant rate; 0 = as fast as the emulators go")
    ap.add_argument("--start-time", default="14:00")
    ap.add_argument("--report-only", action="store_true",
                    help="redo the plot and summary from saved data")
    args = ap.parse_args()
    if args.list:
        for k, v in SCENARIOS.items():
            print(f"{k:10s} {v['duration']:4d} s  {v['title']}")
        return
    for name in args.scenario or list(SCENARIOS):
        if args.report_only:
            report(name, ROOT / "docs" / "results" / name)
        else:
            run(name, args.rate, args.start_time)


if __name__ == "__main__":
    main()
