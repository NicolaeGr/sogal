"""Server-rendered SVG schematic of the plant.

The drawing is a simplified P&ID of the whole system: the roof (a vented solar
heater with a relief valve, a pump and a pressure tank) and the house (TMV,
3-way valve, gas heater, taps). Cold mains fills the heater from the bottom,
hot water leaves the top, the pump pushes it into the pressure tank, and the
pressurised tank feeds the house. The solar heater is drawn as a column of
bands from its real top-to-bottom temperature profile, and pipes are coloured
by the water temperature they carry.
"""

import html as _html
import math

# Colours match static/style.css (dark control-room theme).
_BG = "#0d1117"
_PANEL = "#161b22"
_EDGE = "#303a47"
_TEXT = "#e6edf3"
_MUTED = "#8b949e"
_WATER = "#58a6ff"
_OK = "#3fb950"
_WARN = "#d29922"
_BAD = "#f85149"


def _e(value) -> str:
    return _html.escape(str(value))


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _hsv(h, s, v):
    h %= 360.0
    c = v * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = v - c
    if h < 60:
        r, g, b = c, x, 0.0
    elif h < 120:
        r, g, b = x, c, 0.0
    elif h < 180:
        r, g, b = 0.0, c, x
    elif h < 240:
        r, g, b = 0.0, x, c
    elif h < 300:
        r, g, b = x, 0.0, c
    else:
        r, g, b = c, 0.0, x
    return (round((r + m) * 255), round((g + m) * 255), round((b + m) * 255))


def _temp_color(c):
    """Blue at 15 C through orange to red at 70 C."""
    t = _clamp((c - 15.0) / 55.0, 0.0, 1.0)
    hue = 210.0 * (1.0 - t)
    r, g, b = _hsv(hue, 0.85, 0.95)
    return f"rgb({r},{g},{b})"


def _line(points, color, width=4, cls=""):
    pts = " ".join(f"{x},{y}" for x, y in points)
    cls_attr = f' class="{cls}"' if cls else ""
    return (f'<polyline points="{pts}" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" '
            f'stroke-linejoin="round"{cls_attr} />')


def _poly(points, fill, stroke=_EDGE, width=1.5):
    pts = " ".join(f"{x},{y}" for x, y in points)
    return (f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{width}" />')


def _text(x, y, s, size=12, fill=_TEXT, anchor="middle", weight="normal"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-family="system-ui, sans-serif" '
            f'font-weight="{weight}">{_e(s)}</text>')


def _circle(cx, cy, r, fill, stroke=_EDGE, width=1.5):
    return (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{width}" />')


def _zone(x, y, w, h, title, subtitle):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" '
            f'fill="none" stroke="{_EDGE}" stroke-width="1.5" '
            f'stroke-dasharray="6 5" />'
            f'<text x="{x + 16}" y="{y + 24}" font-size="13" '
            f'fill="{_MUTED}" text-anchor="start" '
            f'font-family="system-ui, sans-serif" '
            f'letter-spacing="0.12em">{_e(title)}</text>'
            f'<text x="{x + 16}" y="{y + 42}" font-size="11" '
            f'fill="#5b6572" text-anchor="start" '
            f'font-family="system-ui, sans-serif">{_e(subtitle)}</text>')


def _sensor(x, y, label, value, unit, color):
    return (f'<circle cx="{x}" cy="{y}" r="4.5" fill="{color}" '
            f'stroke="{_BG}" stroke-width="1.5" />'
            f'<text x="{x}" y="{y - 9}" font-size="10" fill="{_MUTED}" '
            f'text-anchor="middle" font-family="ui-monospace, monospace">'
            f'{_e(label)}</text>'
            f'<text x="{x}" y="{y + 19}" font-size="11" fill="{_TEXT}" '
            f'text-anchor="middle" font-family="ui-monospace, monospace" '
            f'font-weight="600">{_e(value)}</text>'
            f'<text x="{x}" y="{y + 32}" font-size="9" fill="#5b6572" '
            f'text-anchor="middle" font-family="system-ui, sans-serif">'
            f'{_e(unit)}</text>')


def _sun(x, y, r, irradiance):
    rays = []
    for i in range(8):
        a = i * math.pi / 4
        rays.append(f'<line x1="{x + (r + 4) * math.cos(a)}" '
                    f'y1="{y + (r + 4) * math.sin(a)}" '
                    f'x2="{x + (r + 11) * math.cos(a)}" '
                    f'y2="{y + (r + 11) * math.sin(a)}" '
                    f'stroke="{_WARN}" stroke-width="2" />')
    core = f'<circle cx="{x}" cy="{y}" r="{r}" fill="{_WARN}" opacity="0.9" />'
    return core + "".join(rays) + \
        _text(x, y + r + 22, f"{irradiance:.0f} W/m2", 11, _WARN)


def _solar_heater(x, y, w, h, profile):
    """The roof panel that holds the water, drawn as temperature bands."""
    bands = []
    n = len(profile)
    band_h = h / n
    for i, temp in enumerate(profile):
        color = _temp_color(temp)
        bands.append(
            f'<rect x="{x}" y="{y + i * band_h:.1f}" width="{w}" '
            f'height="{band_h + 0.5:.1f}" fill="{color}" />')
    tubes = []
    for k in range(1, 5):
        tx = x + k * w / 5
        tubes.append(f'<line x1="{tx:.0f}" y1="{y}" x2="{tx:.0f}" '
                     f'y2="{y + h}" stroke="{_BG}" stroke-width="1" '
                     f'opacity="0.25" />')
    outline = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" '
               f'fill="none" stroke="{_EDGE}" stroke-width="2" />')
    label = _text(x + w / 2, y + h / 2, "solar", 13, _TEXT, "middle", "600") + \
        _text(x + w / 2, y + h / 2 + 18, "heater", 13, _TEXT, "middle", "600")
    return "".join(bands) + "".join(tubes) + outline + label


def _relief(x, y):
    """Relief valve at the top of the vented heater."""
    pipe = _line([(x, y), (x, y - 18)], _MUTED, 3)
    valve = _circle(x, y - 22, 5, _PANEL, _WARN, 2)
    label = _text(x, y - 38, "relief", 10, _MUTED)
    return pipe + valve + label


def _pump(x, y):
    """Pressure-boosting pump on the hot line, cut by a pressure switch."""
    body = _circle(x, y, 16, _PANEL, _MUTED, 2.5)
    impeller = (f'<path d="M {x - 6} {y} L {x + 6} {y} M {x} {y - 6} '
                f'L {x} {y + 6}" stroke="{_MUTED}" stroke-width="2.5" '
                f'stroke-linecap="round" />')
    label = _text(x, y + 30, "pump", 11, _MUTED)
    return body + impeller + label


def _tank(x, y, w, h, temp):
    color = _temp_color(temp)
    body = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" '
            f'fill="{color}" stroke="{_EDGE}" stroke-width="2" />')
    label = _text(x + w / 2, y + h / 2 + 4, "tank", 11, _TEXT, "middle", "600")
    return body + label


def _box(x, y, w, h, title, subtitle="", fill=_PANEL):
    rect = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" ' \
           f'fill="{fill}" stroke="{_EDGE}" stroke-width="2" />'
    t = _text(x + w / 2, y + h / 2 - 2, title, 11, _TEXT, "middle", "600")
    if subtitle:
        t += _text(x + w / 2, y + h / 2 + 14, subtitle, 10, _MUTED)
    return rect + t


def _valve3way(x, y, pos):
    """Proportional 3-way valve: cold below, hot above, mixed to the right."""
    body = _circle(x, y, 24, _PANEL, _MUTED, 2.5)
    angle = 90 - pos * 120
    tip = (x + 16 * math.cos(math.radians(angle)),
           y - 16 * math.sin(math.radians(angle)))
    needle = f'<line x1="{x}" y1="{y}" x2="{tip[0]:.1f}" ' \
             f'y2="{tip[1]:.1f}" stroke="{_TEXT}" stroke-width="3" ' \
             f'stroke-linecap="round" />'
    pct = _text(x, y - 36, f"{pos * 100:.0f}% solar", 11, _TEXT, "middle", "600")
    return body + needle + pct


def _gas_heater(x, y, on):
    body = _box(x, y, 92, 72, "gas heater", "", _PANEL)
    flame = ""
    if on:
        flame = (f'<path d="M {x + 30} {y + 66} '
                 f'c 4 -8 8 -8 8 -16 c 6 8 10 14 10 20 c 0 7 -6 10 -14 10 '
                 f'c -6 0 -10 -4 -10 -10 c 0 -2 2 -4 6 -4 z" fill="{_WARN}" />')
    return body + flame


def _tap(x, y, flowing):
    body = (f'<path d="M {x} {y} L {x + 26} {y} L {x + 20} {y - 34} '
            f'L {x + 6} {y - 34} Z" fill="{_PANEL}" stroke="{_EDGE}" '
            f'stroke-width="2" />'
            f'<path d="M {x + 13} {y - 34} C {x + 13} {y - 46} '
            f'{x + 1} {y - 44} {x + 4} {y - 56}" fill="none" '
            f'stroke="{_EDGE}" stroke-width="2" />')
    if flowing:
        stream = (f'<path d="M {x + 13} {y} L {x + 13} {y + 26}" '
                  f'stroke="{_WATER}" stroke-width="4" '
                  f'stroke-linecap="round" class="anim-flow" />')
        body += stream
    return body


def render(state: dict) -> str:
    truth = state["truth"]
    sensors = state["sensors"]

    heater_top = truth["heater_top_c"]
    heater_bottom = truth["heater_bottom_c"]
    tank_c = truth["tank_c"]
    cold_c = truth["cold_c"]
    hot_c = truth["hot_line_c"]
    mix_c = truth["mix_c"]
    outlet_c = truth["outlet_c"]
    flow = truth["flow_lpm"]
    gas_on = truth["gas_on"]
    valve_pos = truth["valve_pos"]
    profile = truth["heater_profile"]

    col_cold = _temp_color(cold_c)
    col_heater = _temp_color(heater_top)
    col_hot = _temp_color(hot_c)
    col_mix = _temp_color(mix_c)
    col_out = _temp_color(outlet_c)
    col_tank = _temp_color(tank_c)

    parts = []

    parts.append(_zone(16, 16, 454, 380, "ROOF", "Node A"))
    parts.append(_zone(520, 16, 624, 668, "HOUSE", "Node B"))

    parts.append(_sun(45, 45, 17, truth["solar_w_m2"]))
    parts.append(_solar_heater(75, 80, 200, 280, profile))
    parts.append(_relief(230, 80))

    # Hot line: heater top -> pump -> pressure tank -> house.
    parts.append(_pump(300, 130))
    parts.append(_tank(340, 100, 60, 60, tank_c))

    parts.append(_line([(170, 80), (170, 40), (300, 40), (300, 114)],
                       col_heater, 5, cls="anim-flow" if flow > 0 else ""))
    parts.append(_line([(316, 130), (340, 130)], col_hot, 5,
                       cls="anim-flow" if flow > 0 else ""))
    parts.append(_line([(400, 130), (400, 40), (785, 40), (785, 95)],
                       col_hot, 5, cls="anim-flow" if flow > 0 else ""))

    # Cold mains main at the bottom, riser into the house, fill to the heater.
    parts.append(_line([(170, 620), (680, 620)], col_cold, 5))
    parts.append(_line([(680, 620), (680, 165)], col_cold, 5))
    parts.append(_line([(170, 620), (170, 360)], col_cold, 4))
    parts.append(_text(700, 636, "cold mains", 11, _MUTED, "start"))

    parts.append(_line([(680, 165), (820, 165)], col_cold, 4))
    parts.append(_line([(680, 266), (880, 266)], col_cold, 4))

    parts.append(_box(785, 95, 70, 70, "TMV", "48 C"))
    parts.append(_valve3way(880, 240, valve_pos))
    parts.append(_gas_heater(955, 265, gas_on))
    parts.append(_tap(1060, 400, flow > 0.01))

    parts.append(_line([(855, 130), (880, 130), (880, 214)], col_hot, 4,
                       cls="anim-flow" if flow > 0 else ""))
    parts.append(_line([(906, 240), (955, 240), (955, 265)], col_mix, 4,
                       cls="anim-flow" if flow > 0 else ""))
    parts.append(_line([(1047, 300), (1060, 300), (1060, 400)], col_out, 4,
                       cls="anim-flow" if flow > 0 else ""))

    # Sensor points.
    parts.append(_sensor(182, 60, "heater", f"{sensors['A']['collector_c']:.1f}",
                         "C", col_heater))
    parts.append(_sensor(370, 88, "tank", f"{sensors['A']['tank_c']:.1f}",
                         "C", col_tank))
    parts.append(_sensor(300, 300, "ambient",
                         f"{sensors['A']['ambient_c']:.1f}", "C",
                         _temp_color(truth["ambient_c"])))
    parts.append(_sensor(700, 300, "T_cold", f"{sensors['B']['cold_c']:.1f}",
                         "C", col_cold))
    parts.append(_sensor(872, 120, "T_hot", f"{sensors['B']['hot_c']:.1f}",
                         "C", col_hot))
    parts.append(_sensor(932, 226, "T_mix", f"{sensors['B']['mix_c']:.1f}",
                         "C", col_mix))
    parts.append(_sensor(1066, 282, "T_out", f"{sensors['B']['outlet_c']:.1f}",
                         "C", col_out))
    parts.append(_sensor(970, 208, "flow", f"{sensors['B']['flow_lpm']:.1f}",
                         "L/min", _WATER))

    legend = (
        f'<rect x="520" y="640" width="14" height="14" rx="3" '
        f'fill="{_temp_color(18)}" />'
        f'<text x="540" y="652" font-size="11" fill="{_MUTED}" '
        f'text-anchor="start" font-family="system-ui, sans-serif">'
        f'15 C</text>'
        f'<rect x="610" y="640" width="14" height="14" rx="3" '
        f'fill="{_temp_color(45)}" />'
        f'<text x="630" y="652" font-size="11" fill="{_MUTED}" '
        f'text-anchor="start" font-family="system-ui, sans-serif">'
        f'45 C</text>'
        f'<rect x="680" y="640" width="14" height="14" rx="3" '
        f'fill="{_temp_color(70)}" />'
        f'<text x="700" y="652" font-size="11" fill="{_MUTED}" '
        f'text-anchor="start" font-family="system-ui, sans-serif">'
        f'70 C</text>'
    )
    parts.append(legend)

    return ('<svg class="schematic" viewBox="0 0 1160 700" '
            'preserveAspectRatio="xMidYMid meet" '
            'role="img" aria-label="plant schematic">'
            + "".join(parts) + "</svg>")
