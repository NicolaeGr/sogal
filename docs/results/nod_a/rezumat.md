# Legătura Nodului A întreruptă

## Evenimente

| t, s | acțiune | parametri |
|---|---|---|
| 10 | draw | {"lpm": 8} |
| 360 | link_cut | {"node": "A"} |
| 480 | link_restore | {"node": "A"} |

## Schimbări de regim (din monitorul serial al Nodului B)

| t, s | din | în |
|---|---|---|
| 120 | GAS_ONLY | TRIM |
| 240 | TRIM | BLEND |
| 390 | BLEND | GAS_ONLY |
| 595 | GAS_ONLY | TRIM |
| 711 | TRIM | FAULT |

## Măsurători

- T_ieșire maximă: 47.7 °C
- BLEND 240–390 s (după 60 s de stabilizare): eroare medie |T_amestec − consemn| = 0.31 °C, maximă 0.31 °C
- schimbări ale comenzii releelor: 33
