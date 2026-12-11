"""Node A (roof): ESP32 with three TMP117 and a BH1750 on one I2C bus."""

import sys

from fzgen import Sketch, resistor
from parts import esp32, tmp117, bh1750, mains, psu


def build(path):
    s = Sketch("Sogal - Nod A")
    u1 = s.add(esp32("A"), 40, 14, "U1")
    P = lambda name: (u1, name)
    s.to_sup("+3V3", P("3V3"), dx=-2)
    s.to_sup("+5V", P("5V"), dx=-2)
    s.to_gnd(P("GND  "), dx=2)

    def px(ref, pin):
        return s.pin(ref, pin)[0]

    TS, TD = 62, 64          # SCL and SDA trunks
    Y_SCL, Y_SDA = 4, 6      # rails
    ty = 14
    t_tank = s.add(tmp117("T_rezervor", "0x48"), 76, ty)
    t_coll = s.add(tmp117("T_colector", "0x49"), 94, ty)
    t_amb = s.add(tmp117("T_ambiant", "0x4A"), 112, ty)
    lux = s.add(bh1750(), 130, ty)
    devs = [t_tank, t_coll, t_amb, lux]

    r_scl = s.add(resistor("4,7k"), 64, -4, "R1")
    r_sda = s.add(resistor("4,7k"), 69, -2, "R2")
    s.to_sup("+3V3", (r_scl, "1"))
    s.to_sup("+3V3", (r_sda, "1"))

    rx_coll = s.parts[t_coll][1] + 13
    rx_amb = s.parts[t_amb][1] + 13
    scl = s.rail(Y_SCL, [TS, px(r_scl, "2")] + [px(d, "SCL") for d in devs])
    sda = s.rail(Y_SDA, [TD, px(r_sda, "2"), rx_amb] + [px(d, "SDA") for d in devs])
    s.wire(P("IO22/SCL"), scl[TS], via=[(TS, s.pin(u1, "IO22/SCL")[1])])
    s.wire(P("IO21/SDA"), sda[TD], via=[(TD, s.pin(u1, "IO21/SDA")[1])])
    s.wire((r_scl, "2"), scl[px(r_scl, "2")])
    s.wire((r_sda, "2"), sda[px(r_sda, "2")])

    for d in devs:
        s.wire(sda[px(d, "SDA")], (d, "SDA"))
        s.wire(scl[px(d, "SCL")], (d, "SCL"))
        s.to_sup("+3V3", (d, "VCC"), dy=-2)
        s.to_gnd((d, "GND"))

    s.to_gnd((t_tank, "ADD0"))
    s.to_gnd((lux, "ADDR"))
    x, y = s.pin(t_coll, "ADD0")
    sup = s.sup_at("+3V3", (rx_coll, ty - 2))
    s.wire((t_coll, "ADD0"), sup, via=[(x, y + 1), (rx_coll, y + 1)])
    x, y = s.pin(t_amb, "ADD0")
    s.wire((t_amb, "ADD0"), sda[rx_amb], via=[(x, y + 1), (rx_amb, y + 1)])

    # mains and 5 V supply
    x1 = s.add(mains(), -4, 33, "X1")
    ps1 = s.add(psu(), 14, 22, "PS1")
    lx, nx = s.pin(x1, "L"), s.pin(x1, "N")
    L = s.rail(lx[1], [lx[0], px(ps1, "AC-L")])
    N = s.rail(nx[1], [nx[0], px(ps1, "AC-N")])
    s.wire((x1, "L"), L[lx[0]])
    s.wire((x1, "N"), N[nx[0]])
    s.wire((ps1, "AC-L"), L[px(ps1, "AC-L")])
    s.wire((ps1, "AC-N"), N[px(ps1, "AC-N")])
    s.to_sup("+5V", (ps1, "+5V"), dx=2)
    s.to_gnd((ps1, "GND"), dx=2)

    notes = [
        "Nod A - schemă electrică de principiu",
        "",
        "1. Toți senzorii sunt pe aceeași magistrală I2C (SDA = GPIO21, SCL = GPIO22, 100 kHz).",
        "2. Adresa TMP117 se alege cu ADD0: GND 0x48, VCC 0x49, SDA 0x4A; BH1750 cu ADDR la GND: 0x23.",
        "3. Pull-up-urile I2C sunt R1/R2; jumperele de pull-up de pe module se deschid.",
        "4. Pompa are presostat propriu și nu este comandată de nod.",
    ]
    for i, line in enumerate(notes):
        if line:
            s.note(76, 32 + i * 1.8, line)
    s.write(path)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "node_a.fzz")
