# Funcționare normală și schimbarea consemnului

## Evenimente

| t, s | acțiune | parametri |
|---|---|---|
| 10 | draw | {"lpm": 8} |
| 480 | setpoint | {"value": 45} |

## Schimbări de regim (din monitorul serial al Nodului B)

| t, s | din | în |
|---|---|---|
| 120 | GAS_ONLY | TRIM |
| 240 | TRIM | BLEND |

## Măsurători

- T_ieșire maximă: 45.2 °C
- BLEND 240–480 s (după 60 s de stabilizare): eroare medie |T_amestec − consemn| = 0.06 °C, maximă 0.06 °C
- BLEND 480–720 s (după 60 s de stabilizare): eroare medie |T_amestec − consemn| = 0.03 °C, maximă 0.03 °C
- schimbări ale comenzii releelor: 11
