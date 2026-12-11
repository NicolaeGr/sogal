"""Generate Fritzing sketches (.fzz) from Python.

Fritzing has no scripting API, but a .fzz is a zip of the sketch XML (.fz)
plus any custom parts (.fzp + SVGs). This module writes custom parts in the
Fritzing schematic style (0.1 in grid, 0.2 in pins, Droid Sans labels) and
lays out parts and orthogonal wires on that grid, so the schematic view is
drawn here and Fritzing only renders it:

    xvfb-run Fritzing -svg <folder>     # writes <name>_schematic.svg

Only the schematic view is meaningful. Breadboard and PCB views get simple
placeholder graphics so the parts load.
"""

import io
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

MM = 2.54          # one grid step (0.1 in) in mm, the SVG unit
PX = 9.0           # one grid step in scene pixels (Fritzing uses 90 dpi)
PIN = 2            # pin length, grid steps
FONT = "'Droid Sans'"


def q(s) -> str:
    return escape(str(s), {'"': "&quot;"})


@dataclass
class Pin:
    name: str
    side: str      # L, R, T, B
    at: float      # grid steps along the side, from the top/left body edge
    label: bool = True


@dataclass
class PartDef:
    """A rectangular schematic symbol with pins on its sides."""

    key: str                    # file-safe id
    title: str
    label: str                  # reference prefix: U, R, K, ...
    w: int                      # body width, grid steps
    h: int                      # body height, grid steps
    pins: list
    text: list = field(default_factory=list)   # lines in the body
    props: dict = field(default_factory=dict)
    shape: str = "box"          # box | gnd | supply | resistor

    @property
    def module_id(self) -> str:
        return f"sogal-{self.key}-ModuleID"

    @property
    def fzp_name(self) -> str:
        return f"sogal_{self.key}.fzp"

    @property
    def svg_name(self) -> str:
        return f"sogal_{self.key}.svg"

    def cid(self, name: str) -> str:
        for i, p in enumerate(self.pins):
            if p.name == name:
                return f"connector{i}"
        raise KeyError(f"{self.key}: no pin {name}")

    # --- geometry, in grid steps from the SVG origin -------------------
    def size(self):
        return self.w + 2 * PIN, self.h + 2 * PIN

    def terminal(self, name: str):
        """Outer end of a pin, grid steps from the symbol's top-left."""
        p = self.pins[int(self.cid(name)[9:])]
        W, H = self.size()
        return {
            "L": (0, PIN + p.at),
            "R": (W, PIN + p.at),
            "T": (PIN + p.at, 0),
            "B": (PIN + p.at, H),
        }[p.side]

    # --- SVG ----------------------------------------------------------
    def schematic_svg(self) -> str:
        W, H = self.size()
        o = []
        sw = 0.3175
        if self.shape == "box":
            o.append(f"<rect x='{PIN*MM}' y='{PIN*MM}' width='{self.w*MM}' height='{self.h*MM}' "
                     f"fill='#FFFFFF' stroke='#000000' stroke-width='{sw}' stroke-linecap='round'/>")
            n = len(self.text)
            for i, line in enumerate(self.text):
                y = (PIN + self.h / 2) * MM + (i - (n - 1) / 2) * 1.9 + 0.6
                size = 1.6 if i == 0 else 1.3
                o.append(f"<text font-family=\"{FONT}\" fill='#000000' font-size='{size}' "
                         f"x='{(PIN + self.w/2)*MM}' y='{y}' text-anchor='middle'>{q(line)}</text>")
        elif self.shape == "gnd":
            cx = (PIN + self.w / 2) * MM
            y0 = PIN * MM
            for i, half in enumerate((1.9, 1.2, 0.5)):
                y = y0 + i * 0.7
                o.append(f"<line x1='{cx-half}' y1='{y}' x2='{cx+half}' y2='{y}' stroke='#000000' "
                         f"stroke-width='{sw}' stroke-linecap='round'/>")
        elif self.shape == "supply":
            cx = (PIN + self.w / 2) * MM
            y = (PIN + self.h) * MM
            o.append(f"<line x1='{cx-1.8}' y1='{y}' x2='{cx+1.8}' y2='{y}' stroke='#000000' "
                     f"stroke-width='{sw}' stroke-linecap='round'/>")
            o.append(f"<text font-family=\"{FONT}\" fill='#000000' font-size='1.6' x='{cx}' "
                     f"y='{y-0.8}' text-anchor='middle'>{q(self.text[0])}</text>")
        elif self.shape == "resistor":
            # vertical zigzag between the T and B pins
            cx = (PIN + self.w / 2) * MM
            y0, y1 = PIN * MM, (PIN + self.h) * MM
            n = 6
            pts = [(cx, y0)]
            for i in range(n):
                pts.append((cx + (1.0 if i % 2 == 0 else -1.0), y0 + (i + 0.5) * (y1 - y0) / n))
            pts.append((cx, y1))
            d = " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)
            o.append(f"<polyline points='{d}' fill='none' stroke='#000000' stroke-width='{sw}' "
                     f"stroke-linejoin='round'/>")
            for i, line in enumerate(self.text):
                o.append(f"<text font-family=\"{FONT}\" fill='#000000' font-size='1.4' "
                         f"x='{cx+1.8}' y='{(PIN+self.h/2)*MM + i*1.7 - 0.3}'>{q(line)}</text>")

        for i, p in enumerate(self.pins):
            tx, ty = self.terminal(p.name)
            if p.side in "LR":
                inner = tx + (PIN if p.side == "L" else -PIN)
                o.append(f"<line x1='{tx*MM}' y1='{ty*MM}' x2='{inner*MM}' y2='{ty*MM}' stroke='#787878' "
                         f"stroke-width='0.246944' stroke-linecap='round' id='connector{i}pin'/>")
                if p.label:
                    lx = inner + (0.25 if p.side == "L" else -0.25)
                    anchor = "start" if p.side == "L" else "end"
                    o.append(f"<text font-family=\"{FONT}\" fill='#8c8c8c' font-size='1.23472' "
                             f"x='{lx*MM}' y='{ty*MM+0.45}' text-anchor='{anchor}'>{q(p.name)}</text>")
            else:
                inner = ty + (PIN if p.side == "T" else -PIN)
                o.append(f"<line x1='{tx*MM}' y1='{ty*MM}' x2='{tx*MM}' y2='{inner*MM}' stroke='#787878' "
                         f"stroke-width='0.246944' stroke-linecap='round' id='connector{i}pin'/>")
                if p.label and self.shape == "box":
                    ly = inner + (0.55 if p.side == "T" else -0.35)
                    o.append(f"<text font-family=\"{FONT}\" fill='#8c8c8c' font-size='1.23472' "
                             f"x='{tx*MM}' y='{ly*MM}' text-anchor='middle'>{q(p.name)}</text>")
            t = 0.246944
            o.append(f"<rect x='{tx*MM-t/2}' y='{ty*MM-t/2}' width='{t}' height='{t}' fill='none' "
                     f"stroke='none' id='connector{i}terminal'/>")
        return self._svg(W, H, "schematic", o)

    def placeholder_svg(self, layer: str) -> str:
        W, H = self.size()
        o = [f"<rect x='0' y='0' width='{W*MM}' height='{H*MM}' fill='#dddddd' stroke='#444444' stroke-width='0.2'/>"]
        for i, p in enumerate(self.pins):
            tx, ty = self.terminal(p.name)
            tx, ty = min(max(tx, 0.5), W - 0.5), min(max(ty, 0.5), H - 0.5)
            ident = f"connector{i}pad" if layer.startswith("copper") else f"connector{i}pin"
            o.append(f"<rect x='{tx*MM-0.6}' y='{ty*MM-0.6}' width='1.2' height='1.2' fill='#999999' id='{ident}'/>")
        if layer == "pcb":
            inner = "\n".join(o[1:])
            body = (f"<g id='silkscreen'>{o[0]}</g><g id='copper0'>{inner}</g>"
                    f"<g id='copper1'>{inner}</g>")
            return self._svg(W, H, None, [body])
        return self._svg(W, H, layer, o)

    @staticmethod
    def _svg(W, H, layer, body) -> str:
        inner = "\n".join(body)
        if layer:
            inner = f"<g id='{layer}'>\n{inner}\n</g>"
        return ("<?xml version='1.0' encoding='UTF-8' standalone='no'?>\n"
                "<svg xmlns='http://www.w3.org/2000/svg' version='1.2' baseProfile='tiny' "
                f"width='{W*0.1}in' height='{H*0.1}in' viewBox='0 0 {W*MM} {H*MM}'>\n{inner}\n</svg>\n")

    def fzp(self) -> str:
        props = "".join(f"<property name='{q(k)}'>{q(v)}</property>" for k, v in
                        {"family": f"sogal {self.key}", **self.props}.items())
        conns = []
        for i, p in enumerate(self.pins):
            conns.append(
                f"<connector id='connector{i}' name='{q(p.name)}' type='male'><description>{q(p.name)}</description><views>"
                f"<breadboardView><p layer='breadboard' svgId='connector{i}pin'/></breadboardView>"
                f"<schematicView><p layer='schematic' svgId='connector{i}pin' terminalId='connector{i}terminal'/></schematicView>"
                f"<pcbView><p layer='copper0' svgId='connector{i}pad'/><p layer='copper1' svgId='connector{i}pad'/></pcbView>"
                f"</views></connector>")
        s = self.svg_name
        return ("<?xml version='1.0' encoding='UTF-8'?>\n"
                f"<module fritzingVersion='1.0.0' moduleId='{self.module_id}'>"
                f"<version>1</version><author>sogal fzgen</author><title>{q(self.title)}</title>"
                f"<label>{q(self.label)}</label><date>2026-12-11</date><tags/>"
                f"<properties>{props}</properties><description>{q(self.title)}</description>"
                "<views>"
                f"<iconView><layers image='breadboard/{s}'><layer layerId='icon'/></layers></iconView>"
                f"<breadboardView><layers image='breadboard/{s}'><layer layerId='breadboard'/></layers></breadboardView>"
                f"<schematicView><layers image='schematic/{s}'><layer layerId='schematic'/></layers></schematicView>"
                f"<pcbView><layers image='pcb/{s}'><layer layerId='copper0'/><layer layerId='silkscreen'/>"
                "<layer layerId='copper1'/></layers></pcbView>"
                "</views>"
                f"<connectors>{''.join(conns)}</connectors></module>\n")


# --- common symbols ------------------------------------------------------

def gnd() -> PartDef:
    return PartDef("gnd", "Ground", "GND", 2, 1, [Pin("GND", "T", 1, label=False)], shape="gnd")


def supply(name: str) -> PartDef:
    key = name.lower().replace("+", "p").replace(".", "v")
    return PartDef(f"sup_{key}", name, name, 2, 1, [Pin(name, "B", 1, label=False)],
                   text=[name], shape="supply")


def resistor(value: str) -> PartDef:
    return PartDef(f"res_{value}", f"Resistor {value}", "R", 2, 4,
                   [Pin("1", "T", 1, label=False), Pin("2", "B", 1, label=False)],
                   text=[value], shape="resistor", props={"resistance": value})


# --- sketch --------------------------------------------------------------

class Sketch:
    def __init__(self, title: str):
        self.title = title
        self.defs = {}
        self.parts = {}         # ref -> (def, gx, gy, index)
        self.wires = []         # list of dicts
        self.texts = []
        self._index = 1000
        self._counts = {}
        self._parent = {}

    def _next(self) -> int:
        self._index += 1
        return self._index

    def add(self, d: PartDef, gx: float, gy: float, ref: str = None) -> str:
        self.defs[d.key] = d
        if ref is None:
            n = self._counts.get(d.label, 0)
            while ref is None or ref in self.parts:
                n += 1
                ref = f"{d.label}{n}"
            self._counts[d.label] = n
        if ref in self.parts:
            raise ValueError(f"duplicate ref {ref}")
        self.parts[ref] = (d, gx, gy, self._next())
        return ref

    def pin(self, ref: str, name: str):
        """Scene position of a pin terminal, grid steps."""
        d, gx, gy, _ = self.parts[ref]
        tx, ty = d.terminal(name)
        return gx + tx, gy + ty

    def _ep(self, idx, c):
        return ("wire", idx, c)

    def _union(self, x, y):
        px, py = self._find(x), self._find(y)
        if px != py:
            self._parent[px] = py

    def _find(self, x):
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def wire(self, a, b, via=(), color="#404040"):
        """Orthogonal wire from a to b through grid points via.

        a and b are (ref, pin) tuples or nodes returned by wire()/rail().
        Returns the nodes at each point after the first, so later wires can
        join this one there (a T-junction)."""
        pa, ea = self._resolve(a)
        pb, eb = self._resolve(b)
        pts = [pa, *via, pb]
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        for p0, p1 in zip(pts, pts[1:]):
            if p0[0] != p1[0] and p0[1] != p1[1]:
                raise ValueError(f"diagonal segment {p0} -> {p1}")
        segs = []
        for p0, p1 in zip(pts, pts[1:]):
            segs.append({"idx": self._next(), "p0": p0, "p1": p1, "color": color})
        if not segs:
            # pin end lies on the other point: join without a wire
            self._union(ea, eb)
            return []
        self.wires.extend(segs)
        self._union(self._ep(segs[0]["idx"], "connector0"), ea)
        self._union(self._ep(segs[-1]["idx"], "connector1"), eb)
        for s0, s1 in zip(segs, segs[1:]):
            self._union(self._ep(s0["idx"], "connector1"), self._ep(s1["idx"], "connector0"))
        return [("node", s["idx"], "connector1") for s in segs]

    def rail(self, y, xs, start=None):
        """Straight horizontal (or, with y=None and xs as ys at x=start,
        vertical) run through several points. Returns {coordinate: node}."""
        pts = sorted(set(xs))
        if len(pts) < 2:
            raise ValueError("rail needs two points")
        mk = (lambda v: (v, y)) if y is not None else (lambda v: (start, v))
        nodes = {}
        prev = None
        for v0, v1 in zip(pts, pts[1:]):
            idx = self._next()
            self.wires.append({"idx": idx, "p0": mk(v0), "p1": mk(v1), "color": "#404040"})
            if prev is None:
                nodes[v0] = ("node", idx, "connector0")
            else:
                self._union(self._ep(prev, "connector1"), self._ep(idx, "connector0"))
            nodes[v1] = ("node", idx, "connector1")
            prev = idx
        return nodes

    def _resolve(self, a):
        if a[0] == "node":
            _, idx, c = a
            s = next(w for w in self.wires if w["idx"] == idx)
            return (s["p1"] if c == "connector1" else s["p0"]), self._ep(idx, c)
        ref, name = a
        d = self.parts[ref][0]
        return self.pin(ref, name), ("part", ref, d.cid(name))

    def gnd_at(self, p):
        """Ground symbol hanging from point p; returns its (ref, pin)."""
        ref = self.add(gnd(), p[0] - (PIN + 1), p[1])
        return (ref, "GND")

    def sup_at(self, name, p):
        """Supply symbol standing on point p; returns its (ref, pin)."""
        ref = self.add(supply(name), p[0] - (PIN + 1), p[1] - (2 * PIN + 1))
        return (ref, name)

    def to_gnd(self, a, dx=0, dy=1):
        """Short stub from a pin to a ground symbol."""
        x, y = self._resolve(a)[0]
        if dx:
            g = self.gnd_at((x + dx, y))
            self.wire(a, g)
            return g
        g = self.gnd_at((x, y + dy))
        self.wire(a, g)
        return g

    def to_sup(self, name, a, dx=0, dy=-1):
        """Short stub from a pin to a supply symbol."""
        x, y = self._resolve(a)[0]
        s = self.sup_at(name, (x + dx, y + (0 if dx else dy)))
        self.wire(a, s)
        return s

    def note(self, gx, gy, text, size=8):
        self.texts.append((gx, gy, text, size))

    # --- XML ------------------------------------------------------------
    def _connections(self):
        """Map endpoint -> endpoints it touches. Wire ends join every other
        member of their group; parts join only wire ends."""
        groups = {}
        for x in list(self._parent):
            groups.setdefault(self._find(x), []).append(x)
        conn = {}
        for members in groups.values():
            for x in members:
                for y in members:
                    if x == y or (x[0] == "part" and y[0] == "part"):
                        continue
                    conn.setdefault(x, []).append(y)
        return conn

    def _model(self, node):
        kind, ident, c = node
        if kind == "wire":
            return ident, c, "schematicTrace"
        return self.parts[ident][3], c, "schematic"

    def fz(self) -> str:
        conns = self._connections()
        out = []
        for ref, (d, gx, gy, idx) in self.parts.items():
            cs = []
            for i, p in enumerate(d.pins):
                key = ("part", ref, f"connector{i}")
                if key not in conns:
                    continue
                links = "".join(
                    f"<connect connectorId='{c}' modelIndex='{m}' layer='{l}'/>"
                    for m, c, l in map(self._model, conns[key]))
                cs.append(f"<connector connectorId='connector{i}' layer='schematic'><geometry x='0' y='0'/>"
                          f"<connects>{links}</connects></connector>")
            W, H = d.size()
            if d.shape == "resistor":
                lx, ly = gx + PIN + 2.0, gy + PIN + d.h / 2 - 2.2
            else:  # above the body's top-right corner
                lx, ly = gx + PIN + d.w + 0.3, gy + PIN - 1.7
            out.append(
                f"<instance moduleIdRef='{d.module_id}' modelIndex='{idx}' path='{d.fzp_name}'>"
                f"<title>{q(ref)}</title><views>"
                f"<breadboardView layer='breadboard'><geometry z='2.5' x='{gx*PX*1.5}' y='{gy*PX*1.5}'/></breadboardView>"
                f"<pcbView layer='copper0'><geometry z='2.5' x='{gx*PX*1.5}' y='{gy*PX*1.5}'/></pcbView>"
                f"<schematicView layer='schematic'><geometry z='2.5' x='{gx*PX}' y='{gy*PX}'/>"
                f"<titleGeometry visible='{'true' if d.shape in ('box','resistor') else 'false'}' "
                f"x='{lx*PX}' y='{ly*PX}' z='7' xOffset='{(lx-gx)*PX}' yOffset='{(ly-gy)*PX}' textColor='#000000' fontSize='5'>"
                "<displayKey key=''/></titleGeometry>"
                f"<connectors>{''.join(cs)}</connectors></schematicView>"
                "</views></instance>")
        for w in self.wires:
            (x0, y0), (x1, y1) = w["p0"], w["p1"]
            cs = []
            for c in ("connector0", "connector1"):
                links = "".join(
                    f"<connect connectorId='{cc}' modelIndex='{m}' layer='{l}'/>"
                    for m, cc, l in map(self._model, conns.get(("wire", w["idx"], c), [])))
                cs.append(f"<connector connectorId='{c}' layer='schematicTrace'><geometry x='0' y='0'/>"
                          f"<connects>{links}</connects></connector>")
            out.append(
                f"<instance moduleIdRef='WireModuleID' modelIndex='{w['idx']}' path=':/resources/parts/core/wire.fzp'>"
                f"<title>Wire{w['idx']}</title><views><schematicView layer='schematicTrace'>"
                f"<geometry z='5.5' x='{x0*PX}' y='{y0*PX}' x1='0' y1='0' x2='{(x1-x0)*PX}' y2='{(y1-y0)*PX}' wireFlags='128'/>"
                f"<wireExtras mils='9.7222' color='{w['color']}' opacity='1' banded='0'/>"
                f"<connectors>{''.join(cs)}</connectors></schematicView></views></instance>")
        for i, (gx, gy, text, size) in enumerate(self.texts):
            idx = self._next()
            html = escape(text).replace("\n", "<br/>")
            out.append(
                f"<instance moduleIdRef='SchematicLogoTextModuleID' modelIndex='{idx}' path=':/resources/parts/core/schematiclogotext.fzp'>"
                f"<property name='logo' value='{q(text)}'/>"
                f"<title>Note{i}</title><views><schematicView layer='schematicText'>"
                f"<geometry z='8' x='{gx*PX}' y='{gy*PX}'/>"
                f"</schematicView></views></instance>")
        return ("<?xml version='1.0' encoding='UTF-8'?>\n"
                "<module fritzingVersion='1.0.8' icon='.png'><boards/><views>"
                "<view name='schematicView' gridSize='0.1in' showGrid='0' alignToGrid='1' viewFromBelow='0'/>"
                "</views><instances>" + "".join(out) + "</instances>"
                f"<programs/><title>{q(self.title)}</title></module>\n")

    def write(self, path: str):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            base = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            z.writestr(f"{base}.fz", self.fz())
            for d in self.defs.values():
                z.writestr(f"part.{d.fzp_name}", d.fzp())
                z.writestr(f"svg.schematic.{d.svg_name}", d.schematic_svg())
                z.writestr(f"svg.breadboard.{d.svg_name}", d.placeholder_svg("breadboard"))
                z.writestr(f"svg.pcb.{d.svg_name}", d.placeholder_svg("pcb"))
        with open(path, "wb") as f:
            f.write(buf.getvalue())
