# Senzorul T_amestec al Nodului B deconectat

## Evenimente

| t, s | acțiune | parametri |
|---|---|---|
| 10 | draw | {"lpm": 8} |
| 360 | fault | {"name": "mix", "kind": "disconnect", "on": true} |
| 420 | fault | {"name": "mix", "kind": "disconnect", "on": false} |

## Schimbări de regim (din monitorul serial al Nodului B)

| t, s | din | în |
|---|---|---|
| 120 | GAS_ONLY | TRIM |
| 240 | TRIM | BLEND |
| 360 | BLEND | FAULT |
| 480 | FAULT | GAS_ONLY |
| 600 | GAS_ONLY | TRIM |

## Măsurători

- T_ieșire maximă: 45.0 °C
- BLEND 240–360 s (după 60 s de stabilizare): eroare medie |T_amestec − consemn| = 0.31 °C, maximă 0.31 °C
- schimbări ale comenzii releelor: 9
