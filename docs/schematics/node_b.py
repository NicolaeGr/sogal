"""Node B (indoors): ESP32, four TMP117 on I2C, YF-S201 flow sensor,
2-channel relay module driving the 3-point mixing-valve actuator."""

import sys

from fzgen import Sketch, resistor
from parts import esp32, tmp117, yf_s201, relay2, actuator, mains, psu


def build(path):
    s = Sketch("Sogal - Nod B")
    u1 = s.add(esp32("B"), 40, 14, "U1")
    P = lambda name: (u1, name)

    # ESP32 power and ground
    s.to_sup("+3V3", P("3V3"), dx=-2)
    s.to_sup("+5V", P("5V"), dx=-2)
    s.to_gnd(P("GND  "), dx=2)

    # --- I2C bus: SCL trunk x=62, SDA trunk x=64 -------------------------
    TS, TD = 62, 64
    R1_SCL, R1_SDA = 4, 6          # row 1 rails (SCL above SDA)
    R2_SDA, R2_SCL = 33, 35        # row 2 rails (SDA above SCL)
    cols = (76, 94)
    rows = (14, 43)                # sensor top-terminal y per row

    sens = {}
    for (row, col, role, addr) in [(0, 0, "T_rece", "0x48"), (0, 1, "T_cald", "0x49"),
                                   (1, 0, "T_amestec", "0x4A"), (1, 1, "T_ieșire", "0x4B")]:
        sens[addr] = s.add(tmp117(role, addr), cols[col], rows[row])

    def px(ref, pin):
        return s.pin(ref, pin)[0]

    # pull-ups on row 1
    r_scl = s.add(resistor("4,7k"), 64, -4, "R1")
    r_sda = s.add(resistor("4,7k"), 69, -2, "R2")
    s.to_sup("+3V3", (r_scl, "1"))
    s.to_sup("+3V3", (r_sda, "1"))

    # ADD0 detours on the right of each sensor
    def add0_route(ref, target_y):
        x, y = s.pin(ref, "ADD0")
        rx = s.parts[ref][1] + 13
        return x, y, rx

    a48, a49, a4a, a4b = sens["0x48"], sens["0x49"], sens["0x4A"], sens["0x4B"]
    _, _, rx49 = add0_route(a49, 0)
    _, _, rx4a = add0_route(a4a, 0)
    _, _, rx4b = add0_route(a4b, 0)

    scl1 = s.rail(R1_SCL, [TS, px(r_scl, "2"), px(a48, "SCL"), px(a49, "SCL")])
    sda1 = s.rail(R1_SDA, [TD, px(r_sda, "2"), px(a48, "SDA"), px(a49, "SDA")])
    sda2 = s.rail(R2_SDA, [TD, px(a4a, "SDA"), rx4a, px(a4b, "SDA")])
    scl2 = s.rail(R2_SCL, [TS, px(a4a, "SCL"), px(a4b, "SCL"), rx4b])

    # trunks, with the ESP32 taps
    io22_y = s.pin(u1, "IO22/SCL")[1]
    io21_y = s.pin(u1, "IO21/SDA")[1]
    scl_t = s.rail(None, [R1_SCL, io22_y, R2_SCL], start=TS)
    sda_t = s.rail(None, [R1_SDA, io21_y, R2_SDA], start=TD)
    # join trunks to rails: trunk end nodes coincide with rail start nodes
    s.wire(scl_t[R1_SCL], scl1[TS])
    s.wire(scl_t[R2_SCL], scl2[TS])
    s.wire(sda_t[R1_SDA], sda1[TD])
    s.wire(sda_t[R2_SDA], sda2[TD])
    s.wire(P("IO22/SCL"), scl_t[io22_y])
    s.wire(P("IO21/SDA"), sda_t[io21_y])

    s.wire((r_scl, "2"), scl1[px(r_scl, "2")])
    s.wire((r_sda, "2"), sda1[px(r_sda, "2")])

    for ref, sda, scl in [(a48, sda1, scl1), (a49, sda1, scl1), (a4a, sda2, scl2), (a4b, sda2, scl2)]:
        s.wire(sda[px(ref, "SDA")], (ref, "SDA"))
        s.wire(scl[px(ref, "SCL")], (ref, "SCL"))
        s.to_sup("+3V3", (ref, "VCC"), dy=-2)
        s.to_gnd((ref, "GND"))

    # address straps
    s.to_gnd((a48, "ADD0"))
    x, y = s.pin(a49, "ADD0")
    sup = s.sup_at("+3V3", (rx49, rows[0] - 2))
    s.wire((a49, "ADD0"), sup, via=[(x, y + 1), (rx49, y + 1)])
    x, y = s.pin(a4a, "ADD0")
    s.wire((a4a, "ADD0"), sda2[rx4a], via=[(x, y + 1), (rx4a, y + 1)])
    x, y = s.pin(a4b, "ADD0")
    s.wire((a4b, "ADD0"), scl2[rx4b], via=[(x, y + 1), (rx4b, y + 1)])

    # --- flow sensor with 5 V -> 3.3 V divider on IO34 -------------------
    f1 = s.add(yf_s201(), 12, 6, "F1")
    r3 = s.add(resistor("10k"), 27, 11, "R3")
    r4 = s.add(resistor("20k"), 27, 23, "R4")
    s.to_sup("+5V", (f1, "VCC"), dx=2)
    s.to_gnd((f1, "GND"), dx=2)
    s.wire((f1, "SIG"), (r3, "1"))
    n = s.wire((r3, "2"), P("IO34"), via=[(30, 21)])
    s.wire(n[0], (r4, "1"))
    s.to_gnd((r4, "2"))

    # --- relay module and valve actuator ---------------------------------
    k1 = s.add(relay2(), 24, 40, "K1")
    s.wire(P("IO25"), (k1, "IN1"), via=[(px(k1, "IN1"), s.pin(u1, "IO25")[1])])
    s.wire(P("IO26"), (k1, "IN2"), via=[(px(k1, "IN2"), s.pin(u1, "IO26")[1])])
    s.to_sup("+5V", (k1, "VCC"))
    s.to_gnd((k1, "GND"), dx=2)

    m1 = s.add(actuator(), 22, 64, "M1")
    s.wire((k1, "NO1"), (m1, "DESCH"))
    s.wire((k1, "NO2"), (m1, "ÎNCH"))
    yb = s.pin(k1, "NC1")[1]
    s.wire((k1, "NC1"), (k1, "COM2"), via=[(px(k1, "NC1"), yb + 2), (px(k1, "COM2"), yb + 2)])

    # mains: L rail y=60, N rail y=62
    x1 = s.add(mains(), -12, 57, "X1")
    ps1 = s.add(psu(), 0, 44, "PS1")
    lx = s.pin(x1, "L")
    nx = s.pin(x1, "N")
    L = s.rail(60, [lx[0], px(ps1, "AC-L"), px(k1, "COM1")])
    N = s.rail(62, [nx[0], px(ps1, "AC-N"), px(m1, "N")])
    s._union(s._resolve(L[lx[0]])[1], ("part", x1, s.parts[x1][0].cid("L")))
    s._union(s._resolve(N[nx[0]])[1], ("part", x1, s.parts[x1][0].cid("N")))
    s.wire(L[px(k1, "COM1")], (k1, "COM1"))
    s.wire(N[px(m1, "N")], (m1, "N"))
    s.wire((ps1, "AC-L"), L[px(ps1, "AC-L")])
    s.wire((ps1, "AC-N"), N[px(ps1, "AC-N")])
    s.to_sup("+5V", (ps1, "+5V"), dx=2)
    s.to_gnd((ps1, "GND"), dx=2)

    notes = [
        "Nod B - schemă electrică de principiu",
        "",
        "1. K1: NC1 -> COM2 este interblocarea hardware: sensurile DESCH și ÎNCH nu pot fi alimentate simultan.",
        "2. R3/R4 coboară impulsurile YF-S201 (5 V) la 3,3 V pentru GPIO34 (doar intrare, fără pull-up intern).",
        "3. Adresa TMP117 se alege cu ADD0: GND 0x48, VCC 0x49, SDA 0x4A, SCL 0x4B.",
        "4. Pull-up-urile I2C sunt R1/R2; jumperele de pull-up de pe modulele TMP117 se deschid.",
        "5. Partea de 230 V~ (X1, K1 contacte, M1) se izolează de partea de 3,3/5 V.",
    ]
    for i, line in enumerate(notes):
        if line:
            s.note(44, 70 + i * 1.8, line)
    s.write(path)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "node_b.fzz")
