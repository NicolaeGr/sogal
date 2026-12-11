"""The control room: a small HTTP server over the live plant.

The plant process is the authority on physical state and on the emulated
clock. This module adds two read/write surfaces on top of it, in the same
process and on the same state object:

- a small server-rendered dashboard (htmx, standard library only on the
  Python side), so the operator can watch truth beside what the ESPs report
  and can nudge the world or inject faults;
- an MQTT mirror that subscribes to `sogal/#` for display and publishes the
  one operator command that belongs on the bus, the setpoint.

Faults and nudges act on the plant or on the pins, never by faking an MQTT
message. MQTT stays what the ESPs say to each other and to observers.
"""

import html
import json
import math
import os
import random
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .schematic import render as render_schematic

TOPIC_ROOT = "sogal"
SETPOINT_TOPIC = f"{TOPIC_ROOT}/control/setpoint"

_STATIC = os.path.join(os.path.dirname(__file__), "static")
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}

SENSOR_LABELS = [
    ("tank", "tank"), ("collector", "collector"), ("ambient", "ambient"),
    ("cold", "cold"), ("hot", "hot"), ("mix", "mix"), ("outlet", "outlet"),
]

PLANT_FAULTS = [
    ("valve_stuck", "valve stuck"),
    ("gas_refuse", "gas refuses to fire"),
]


# ---------------------------------------------------------------- MQTT mirror


class MqttMirror:
    """Subscribe to the project's topics for display, publish the setpoint."""

    def __init__(self, host: str, port: int = 1883, root: str = TOPIC_ROOT):
        self.host = host
        self.port = port
        self.root = root
        self.connected = False
        self._lock = threading.Lock()
        self._messages: dict[str, dict] = {}
        self._client = None

    def start(self) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            return
        try:
            self._client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2, client_id="sogal-control-room")
        except AttributeError:  # paho-mqtt 1.x
            self._client = mqtt.Client(client_id="sogal-control-room")

        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.connect_async(self.host, self.port, keepalive=15)
        self._client.loop_start()

    def stop(self) -> None:
        if self._client is not None:
            self._client.loop_stop()
            self._client.disconnect()

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        failed = getattr(reason_code, "is_failure", reason_code != 0)
        self.connected = not failed
        if not failed:
            client.subscribe(f"{self.root}/#", qos=1)

    def _on_disconnect(self, *args):
        self.connected = False

    def _on_message(self, client, userdata, msg):
        with self._lock:
            self._messages[msg.topic] = {
                "payload": msg.payload.decode("utf-8", "replace"),
                "at": time.monotonic(),
            }

    def publish_setpoint(self, value: float) -> bool:
        if self._client is None:
            return False
        info = self._client.publish(
            SETPOINT_TOPIC, f"{value:.1f}", qos=1, retain=True)
        return info.rc == 0

    def reported(self) -> dict:
        now = time.monotonic()
        with self._lock:
            out = {}
            for topic, message in self._messages.items():
                entry = {
                    "payload": message["payload"],
                    "age_s": round(now - message["at"], 1),
                }
                try:
                    entry["json"] = json.loads(message["payload"])
                except ValueError:
                    pass
                out[topic] = entry
            return out

    def status(self) -> dict:
        return {"connected": self.connected, "host": self.host, "port": self.port}


# ---------------------------------------------------------------- control room


class ControlRoom:
    """Assemble the state the page renders and apply operator actions."""

    def __init__(self, state, gate, pacers, cfg, mirror: MqttMirror):
        self.state = state
        self.gate = gate
        self.pacers = list(pacers)
        self.cfg = cfg
        self.mirror = mirror
        self._history = deque(maxlen=300)
        self._setpoint_override: float | None = None
        self._server = None
        self._thread = None
        self._page = _read_page()

    # -- state -----------------------------------------------------------

    def build_state(self, record: bool = True) -> dict:
        truth = self.state.truth()
        sensors = self.state.snapshot()
        faults = self.state.fault_state()
        reported = self.mirror.reported()

        setpoint = self.cfg.setpoint_c
        valves = reported.get(f"{self.root}/valves/telemetry", {}).get("json")
        if isinstance(valves, dict) and "setpoint_c" in valves:
            setpoint = valves["setpoint_c"]

        # Right after the operator publishes, the ESPs have not reported the
        # new value yet. Hold the published value until the reports agree,
        # then follow the reported value again.
        if self._setpoint_override is not None:
            if abs(float(setpoint) - self._setpoint_override) < 0.05:
                self._setpoint_override = None
            else:
                setpoint = self._setpoint_override

        if record:
            self._history.append(
                (truth["heater_top_c"], truth["heater_bottom_c"],
                 truth["mix_c"], truth["outlet_c"]))

        clock = self.gate.state()
        return {
            "clock": {
                "day": truth["day"],
                "tod_s": truth["tod_s"],
                "tod": _hhmmss(truth["tod_s"]),
                "rate": self.pacers[0].rate if self.pacers else 0.0,
                "paused": clock["paused"],
                "steps": clock["steps"],
            },
            "truth": truth,
            "sensors": sensors,
            "actuators": {
                "mixer_open": self.state.actuators.mixer_open,
                "mixer_close": self.state.actuators.mixer_close,
                "valve_dir": self.state.actuators.valve_dir,
            },
            "faults": faults,
            "controls": {"setpoint_c": setpoint},
            "reported": reported,
            "mqtt": self.mirror.status(),
        }

    @property
    def root(self) -> str:
        return self.mirror.root

    # -- actions ---------------------------------------------------------

    def handle(self, path: str, data: dict) -> dict:
        if path == "/api/setpoint":
            value = float(data["value"])
            if not 30.0 <= value <= 60.0:
                raise ValueError("setpoint must be 30..60 C")
            ok = self.mirror.publish_setpoint(value)
            self._setpoint_override = value
            return {"ok": ok, "setpoint_c": value}
        if path == "/api/clock":
            return self._clock(data)
        if path == "/api/nudge":
            self.state.nudge(
                ambient_offset_c=_opt_float(data, "ambient_offset_c"),
                irradiance_scale=_opt_float(data, "irradiance_scale"))
            return {"ok": True, **self.state.fault_state()}
        if path == "/api/fault":
            self._fault(data)
            return {"ok": True, **self.state.fault_state()}
        if path == "/api/usage":
            self.state.set_usage(_as_bool(data.get("on", True)))
            return {"ok": True, **self.state.fault_state()}
        if path == "/api/draw":
            self.state.set_draw(_as_bool(data.get("on", True)),
                                _opt_float(data, "lpm") or 8.0)
            return {"ok": True, **self.state.fault_state()}
        raise ValueError(f"unknown endpoint {path}")

    def _fault(self, data: dict) -> None:
        name = str(data["name"])
        kind = data.get("kind")
        if kind == "ok":
            self.state.set_fault(name, False, "disconnect")
            self.state.set_fault(name, False, "stuck")
            return
        self.state.set_fault(name, _as_bool(data.get("on", True)), kind)

    def _clock(self, data: dict) -> dict:
        action = data.get("action")
        if action == "pause":
            self.gate.pause()
        elif action == "resume":
            self.gate.resume()
        elif action == "step":
            count = data.get("count")
            self.gate.step(int(count) if count else self._step_quanta())
        elif action == "rate":
            rate = float(data["rate"])
            if not 0.0 <= rate <= 1000.0:
                raise ValueError("rate must be 0..1000")
            for pacer in self.pacers:
                pacer.rate = rate
                pacer.rebase()
        elif action == "seek":
            tod_s = _parse_time(data.get("tod"))
            usage = data.get("usage")
            usage_bool = None if usage is None else _as_bool(usage)
            self._history.clear()
            self.state.seek(tod_s, usage_bool)
        elif action == "seek-random":
            self._history.clear()
            self.state.seek(random.uniform(11 * 3600, 17 * 3600))
        else:
            raise ValueError(f"unknown clock action {action!r}")
        return {"ok": True, **self.gate.state()}

    def _step_quanta(self) -> int:
        """One physics step's worth of clock quanta, for the Step button."""
        if not self.pacers:
            return 1
        quantum_ns = getattr(self.pacers[0], "quantum_ns", 0) or 10_000_000
        return max(1, round(1e9 / quantum_ns))

    # -- rendering -------------------------------------------------------

    def render_live(self, s: dict | None = None) -> str:
        s = s or self.build_state()
        truth, clock, faults = s["truth"], s["clock"], s["faults"]
        reported = s["reported"]

        def tile(label, value, unit, cls=""):
            return (f'<div class="tile"><label>{_e(label)}</label>'
                    f'<b class="{cls}">{_e(value)}</b>'
                    f'<i>{unit}</i></div>')

        solar = reported.get(f"{self.root}/solar/telemetry", {})
        solar_json = solar.get("json", {})
        solar_status = reported.get(f"{self.root}/solar/status", {}).get("json", {})
        valves = reported.get(f"{self.root}/valves/telemetry", {})
        valves_json = valves.get("json", {})
        valves_status = reported.get(f"{self.root}/valves/status", {}).get("json", {})

        a_online = solar_status.get("online")
        b_online = valves_status.get("online")

        def node_pill(online):
            if online is None:
                return '<span class="pill">no data</span>'
            return (f'<span class="pill {"on" if online else "off"}">'
                    f'{"online" if online else "offline"}</span>')

        clock_pill = ('<span class="pill paused">paused</span>' if clock["paused"]
                      else '<span class="pill on">running</span>')
        mqtt_pill = (f'<span class="pill {"on" if s["mqtt"]["connected"] else "off"}">'
                     f'mqtt {"up" if s["mqtt"]["connected"] else "down"}</span>')

        truth_tiles = "".join([
            tile("heater top", _fmt(truth["heater_top_c"]), "&deg;C", "warm"),
            tile("heater mean", _fmt(truth["heater_mean_c"]), "&deg;C", "warm"),
            tile("heater bottom", _fmt(truth["heater_bottom_c"]), "&deg;C", "cool"),
            tile("tank", _fmt(truth["tank_c"]), "&deg;C", "warm"),
            tile("ambient", _fmt(truth["ambient_c"]), "&deg;C"),
            tile("cold mains", _fmt(truth["cold_c"]), "&deg;C", "cool"),
            tile("hot line", _fmt(truth["hot_line_c"]), "&deg;C", "warm"),
            tile("mixed", _fmt(truth["mix_c"]), "&deg;C", "cool"),
            tile("outlet", _fmt(truth["outlet_c"]), "&deg;C", "cool"),
            tile("flow", _fmt(truth["flow_lpm"], 2), "L/min"),
            tile("valve", _fmt(truth["valve_pos"] * 100, 0), "% solar"),
            tile("gas", "on" if truth["gas_on"] else "off", "firing",
                 "on" if truth["gas_on"] else "off"),
            tile("solar energy", _fmt(truth["solar_kwh"], 2), "kWh"),
            tile("gas energy", _fmt(truth["gas_kwh"], 2), "kWh"),
            tile("sun", _fmt(truth["solar_w_m2"], 0), "W/m&sup2;"),
            tile("water drawn", _fmt(truth["drawn_l"], 0), "L"),
        ])

        solar_kv = "".join([
            _kv("tank", _fmt(solar_json.get("tank_c")) + " &deg;C"
                if "tank_c" in solar_json else "--"),
            _kv("collector", _fmt(solar_json.get("collector_c")) + " &deg;C"
                if "collector_c" in solar_json else "--"),
            _kv("ambient", _fmt(solar_json.get("ambient_c")) + " &deg;C"
                if "ambient_c" in solar_json else "--"),
            _kv("seq / age", _seq_age(solar_json, solar)),
        ])
        valves_kv = "".join([
            _kv("regime", _e(valves_json.get("regime", "--"))),
            _kv("setpoint", _fmt(valves_json.get("setpoint_c")) + " &deg;C"
                if "setpoint_c" in valves_json else "--"),
            _kv("outlet", _fmt(valves_json.get("out_c")) + " &deg;C"
                if "out_c" in valves_json else "--"),
            _kv("mixer est.", f'{valves_json["mixer_pct"]} %'
                if "mixer_pct" in valves_json else "--"),
            _kv("flow", _fmt(valves_json.get("flow_lpm"), 2) + " L/min"
                if "flow_lpm" in valves_json else "--"),
            _kv("faults", str(valves_json.get("faults", "--"))),
            _kv("seq / age", _seq_age(valves_json, valves)),
        ])

        return f"""
<section class="panel span-3 clock-strip">
  <div class="clock">
    <span class="clock-day">day {clock["day"]}</span>
    <span class="clock-time">{clock["tod"]}</span>
  </div>
  {clock_pill}
  {mqtt_pill}
  <span class="rate">{_e(_rate_text(clock["rate"]))}</span>
  <span class="flow-pill {'on' if truth['flow_lpm'] > 0.01 else ''}">
    flow {_fmt(truth['flow_lpm'], 2)} L/min</span>
  <span class="pill {'on' if truth['manual_draw_lpm'] > 0 else ''}">
    tap {'open' if truth['manual_draw_lpm'] > 0 else 'closed'}</span>
  <span class="usage-pill {'on' if faults['usage_enabled'] else 'off'}">
    draws {'on' if faults['usage_enabled'] else 'off'}</span>
</section>

<section class="panel span-3">
  <h2>Plant <span class="hint">the physical world, live</span></h2>
  {render_schematic(s)}
</section>

<section class="panel span-2">
  <h2>Plant truth <span class="hint">what the world really is</span></h2>
  <div class="tiles">{truth_tiles}</div>
</section>

<section class="panel">
  <h2>Reported <span class="hint">what the ESPs publish on MQTT</span></h2>
  <div class="node-card">
    <div class="node-head"><b>Node A &middot; roof</b>{node_pill(a_online)}</div>
    {solar_kv}
  </div>
  <div class="node-card">
    <div class="node-head"><b>Node B &middot; valves</b>{node_pill(b_online)}</div>
    {valves_kv}
  </div>
</section>

<section class="panel span-3">
  <h2>Temperatures <span class="hint">heater top / bottom / mixed / outlet</span></h2>
  {self._chart_svg()}
</section>
"""

    def render_controls(self, error: str | None = None) -> str:
        s = self.build_state(record=False)
        faults = s["faults"]
        setpoint = s["controls"]["setpoint_c"]

        banner = ""
        if error:
            banner = f'<div class="banner err">{_e(error)}</div>'

        sensor_rows = []
        for name, label in SENSOR_LABELS:
            buttons = []
            for mode in ("ok", "disconnect", "stuck"):
                if mode == "ok":
                    active = name not in faults["disconnect"] and name not in faults["stuck"]
                    vals = f'{{"name":"{name}","kind":"ok"}}'
                else:
                    active = name in faults[mode if mode == "disconnect" else "stuck"]
                    vals = f'{{"name":"{name}","kind":"{mode}","on":"true"}}'
                cls = f"segbtn active {mode}" if active else "segbtn"
                buttons.append(
                    f'<button class="{cls}" hx-post="/api/fault" '
                    f'hx-vals=\'{vals}\' hx-target="#controls">{mode}</button>')
            sensor_rows.append(
                f'<div class="sf-row"><span>{label}</span>'
                f'<div class="seg">{"".join(buttons)}</div></div>')
        rows_html = "".join(sensor_rows)

        plant_buttons = "".join(
            f'<button class="faultbtn{" active" if faults[name] else ""}" '
            f'hx-post="/api/fault" '
            f'hx-vals=\'{{"name":"{name}","on":"{"false" if faults[name] else "true"}"}}\' '
            f'hx-target="#controls">{_e(label)}: '
            f'{"on" if faults[name] else "off"}</button>'
            for name, label in PLANT_FAULTS)

        usage_on = faults["usage_enabled"]
        tap_on = s["truth"]["manual_draw_lpm"] > 0
        flow = s["truth"]["flow_lpm"]
        return f"""
{banner}
<form hx-post="/api/setpoint" hx-target="#controls" class="stack">
  <label>setpoint <b data-out="setpoint">{_fmt(setpoint)} &deg;C</b></label>
  <input type="range" name="value" min="30" max="60" step="0.5"
         value="{setpoint}"
         oninput="this.form.querySelector('[data-out=setpoint]').textContent=Number(this.value).toFixed(1)+' \u00b0C'">
  <button class="primary" type="submit">publish setpoint</button>
</form>

<form hx-post="/api/nudge" hx-target="#controls" class="stack">
  <label>ambient bias <b data-out="amb">{_fmt(faults["ambient_offset_c"])} &deg;C</b></label>
  <input type="range" name="ambient_offset_c" min="-15" max="15" step="0.5"
         value="{faults["ambient_offset_c"]}"
         oninput="this.form.querySelector('[data-out=amb]').textContent=Number(this.value).toFixed(1)+' \u00b0C'">
  <label>irradiance <b data-out="irr">{_fmt(faults["irradiance_scale"], 2)}x</b></label>
  <input type="range" name="irradiance_scale" min="0" max="2" step="0.05"
         value="{faults["irradiance_scale"]}"
         oninput="this.form.querySelector('[data-out=irr]').textContent=Number(this.value).toFixed(2)+'x'">
  <button type="submit">apply environment</button>
</form>

<h3>Water</h3>
<div class="row">
  <button class="toggle {'on' if usage_on else 'off'}"
          hx-post="/api/usage" hx-vals='{{"on":"{"false" if usage_on else "true"}"}}'
          hx-target="#controls">
    scheduled draws: {'ON' if usage_on else 'OFF'}
  </button>
  <button class="toggle {'on' if tap_on else 'off'}"
          hx-post="/api/draw" hx-vals='{{"on":"{"false" if tap_on else "true"}"}}'
          hx-target="#controls">
    tap: {'OPEN' if tap_on else 'CLOSED'}
  </button>
  <span class="flow-readout {'on' if flow > 0.01 else ''}">
    flow {_fmt(flow, 2)} L/min</span>
</div>
<p class="hint">scheduled draws are the morning, midday and evening use; the tap is a manual draw you hold open.</p>

<h3>Clock</h3>
<div class="row">
  <button hx-post="/api/clock" hx-vals='{{"action":"pause"}}' hx-target="#controls">pause</button>
  <button hx-post="/api/clock" hx-vals='{{"action":"resume"}}' hx-target="#controls">resume</button>
  <button hx-post="/api/clock" hx-vals='{{"action":"step"}}' hx-target="#controls">step 1 s</button>
  <form hx-post="/api/clock" hx-target="#controls" class="inline">
    <input type="hidden" name="action" value="rate">
    <input type="number" name="rate" min="0" max="1000" step="0.25"
           value="{s["clock"]["rate"]}" class="narrow">
    <button type="submit">rate</button>
  </form>
</div>

<div class="row">
  <form hx-post="/api/clock" hx-target="#controls" class="inline">
    <input type="hidden" name="action" value="seek">
    <label>start at</label>
    <input type="time" name="tod" value="{s["clock"]["tod"][:5]}">
    <button type="submit" class="primary">burn in</button>
  </form>
  <button hx-post="/api/clock" hx-vals='{{"action":"seek-random"}}'
          hx-target="#controls">random 11:00-17:00</button>
</div>

<h3>Sensor faults</h3>
<div class="sensor-faults">{rows_html}</div>

<h3>Plant faults</h3>
<div class="faults">{plant_buttons}</div>
"""

    def _chart_svg(self) -> str:
        history = list(self._history)
        if len(history) < 2:
            return '<div class="chart-empty">collecting samples&hellip;</div>'
        width, height = 640, 220
        pad_l, pad_r, pad_t, pad_b = 38, 10, 10, 22
        plot_w = width - pad_l - pad_r
        plot_h = height - pad_t - pad_b

        values = [v for row in history for v in row]
        lo, hi = min(values), max(values)
        if hi - lo < 10:
            mid = (hi + lo) / 2
            lo, hi = mid - 5, mid + 5
        lo -= 2
        hi += 2

        def x(i):
            return pad_l + plot_w * i / (len(history) - 1)

        def y(v):
            return pad_t + plot_h * (1 - (v - lo) / (hi - lo))

        series = [("heater top", 0, "#f0a04b"), ("heater bottom", 1, "#58a6ff"),
                  ("mixed", 2, "#7ee787"), ("outlet", 3, "#ff7b72")]
        lines = []
        for _, index, color in series:
            points = " ".join(f"{x(i):.1f},{y(row[index]):.1f}"
                              for i, row in enumerate(history))
            lines.append(
                f'<polyline fill="none" stroke="{color}" stroke-width="1.8" '
                f'points="{points}" />')

        grid = []
        for k in range(5):
            gy = pad_t + plot_h * k / 4
            value = hi - (hi - lo) * k / 4
            grid.append(
                f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{width - pad_r}" '
                f'y2="{gy:.1f}" stroke="#232b36" stroke-width="1" />'
                f'<text x="4" y="{gy + 3:.1f}" fill="#8b949e" '
                f'font-size="10" font-family="ui-monospace, monospace">'
                f'{value:.0f}</text>')

        legend = []
        lx = pad_l
        for label, _, color in series:
            legend.append(
                f'<rect x="{lx}" y="{height - 12}" width="8" height="8" '
                f'fill="{color}" />'
                f'<text x="{lx + 12}" y="{height - 5}" fill="#8b949e" '
                f'font-size="10" font-family="system-ui, sans-serif">{label}</text>')
            lx += 84

        return (f'<svg class="chart" viewBox="0 0 {width} {height}" '
                f'preserveAspectRatio="xMidYMid meet">'
                f'{"".join(grid)}{"".join(lines)}{"".join(legend)}</svg>')

    def page(self) -> str:
        body = self._page.replace("{{live}}", self.render_live())
        return body.replace("{{controls}}", self.render_controls())

    # -- server ----------------------------------------------------------

    def start(self, host: str = "127.0.0.1", port: int = 8080) -> None:
        room = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                path = urlparse(self.path).path
                if path in ("/", "/index.html"):
                    self._html(room.page())
                elif path == "/fragment/live":
                    self._html(room.render_live())
                elif path == "/fragment/controls":
                    self._html(room.render_controls())
                elif path == "/api/state":
                    self._json(room.build_state())
                elif path.startswith("/static/"):
                    self._static(path[len("/static/"):])
                else:
                    self._json({"error": "not found"}, status=404)

            def do_POST(self):
                path = urlparse(self.path).path
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                content_type = self.headers.get("Content-Type", "")
                htmx = self.headers.get("HX-Request") == "true"
                try:
                    if "application/json" in content_type:
                        data = json.loads(raw.decode("utf-8") or "{}")
                    else:
                        form = parse_qs(raw.decode("utf-8"))
                        data = {key: values[-1] for key, values in form.items()}
                    room.handle(path, data)
                except (ValueError, KeyError, TypeError) as exc:
                    if htmx:
                        self._html(room.render_controls(error=str(exc)))
                    else:
                        self._json({"error": str(exc)}, status=400)
                    return
                if htmx:
                    self._html(room.render_controls())
                else:
                    self._json({"ok": True})

            def _html(self, body: str):
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def _json(self, payload, status=200):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _static(self, name):
                safe = os.path.basename(name)
                full = os.path.join(_STATIC, safe)
                try:
                    with open(full, "rb") as handle:
                        body = handle.read()
                except OSError:
                    self._json({"error": "not found"}, status=404)
                    return
                content_type = _CONTENT_TYPES.get(
                    os.path.splitext(safe)[1], "application/octet-stream")
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True,
            name="sogal-control-room")
        self._thread.start()

    @property
    def address(self):
        return self._server.server_address if self._server else None

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()


# ------------------------------------------------------------------- helpers


def _read_page() -> str:
    with open(os.path.join(_STATIC, "index.html"), encoding="utf-8") as handle:
        return handle.read()


def _e(value) -> str:
    return html.escape(str(value))


def _fmt(value, digits: int = 1) -> str:
    if value is None:
        return "--"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _e(value)
    if math.isnan(number):
        return "--"
    return f"{number:.{digits}f}"


def _kv(label: str, value: str) -> str:
    return f'<div class="kv"><span>{_e(label)}</span><b>{value}</b></div>'


def _seq_age(payload: dict, message: dict) -> str:
    seq = payload.get("seq", "--")
    age = message.get("age_s")
    return f"{seq} / {age}s" if age is not None else str(seq)


def _rate_text(rate: float) -> str:
    return f"{rate:.2f}".rstrip("0").rstrip(".") + "x"


def _hhmmss(tod_s: float) -> str:
    tod_s = tod_s % 86400.0
    return f"{int(tod_s // 3600):02d}:{int(tod_s % 3600 // 60):02d}:" \
           f"{int(tod_s % 60):02d}"


def _parse_time(text) -> float:
    if text is None:
        return 12 * 3600.0
    if isinstance(text, (int, float)):
        return float(text)
    hours, _, minutes = str(text).partition(":")
    return (int(hours) % 24) * 3600 + (int(minutes or 0) % 60) * 60


def _opt_float(data: dict, key: str):
    value = data.get(key)
    return None if value is None or value == "" else float(value)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "on", "yes")
