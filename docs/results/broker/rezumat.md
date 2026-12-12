# Brokerul MQTT oprit și repornit

## Evenimente

| t, s | acțiune | parametri |
|---|---|---|
| 10 | draw | {"lpm": 8} |
| 360 | broker_stop | {} |
| 480 | broker_start | {} |

## Schimbări de regim (din monitorul serial al Nodului B)

| t, s | din | în |
|---|---|---|
| 120 | GAS_ONLY | TRIM |
| 240 | TRIM | BLEND |
| 390 | BLEND | GAS_ONLY |
| 562 | GAS_ONLY | TRIM |

## Măsurători

- T_ieșire maximă: 45.0 °C
- BLEND 240–390 s (după 60 s de stabilizare): eroare medie |T_amestec − consemn| = 0.31 °C, maximă 0.31 °C
- schimbări ale comenzii releelor: 18
