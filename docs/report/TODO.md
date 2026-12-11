# Raport: ce mai rămâne

Stare la 11.12.2026: raportul se generează complet (60 p.), cu rezultatele pentru
`baseline`, `broker`, `senzor_b`. Scenariile rulează din arborele principal
(`../solar-gas/docs/results/`), cu firmware-ul de dinainte de curățare.

## După ce se termină scenariile `nod_a` și `latenta`

1. Citește `docs/results/nod_a/rezumat.md`, `serial_b.log`, `broker.log` și `grafic.png`;
   la fel pentru `latenta`.
2. Verifică în grafic și în jurnale că afirmațiile din `continut.py` sunt adevărate:
   - `nod_a`: LWT publicat de broker (caută în `broker.log`/`mqtt.csv` `online":false`),
     GAS_ONLY la ~30–35 s după tăiere, revenire în TRIM după refacere.
   - `latenta`: aceleași momente de regim ca în `baseline` (120 s, 240 s) și aceeași
     eroare în BLEND.
   - Dacă ceva nu se confirmă, corectează textul (inclusiv „Concluzii”, al treilea punct).
3. Completează `OBSERVATII["nod_a"]`, `OBSERVATII["latenta"]` și `VERDICT` în
   `continut.py`, pe modelul celor existente.
4. Regenerează:

       M=../solar-gas
       python3 docs/report/build.py --results $M/docs/results \
           --template "$M/references/Proiect de An IC 2022.docx"

5. Verifică vizual paginile noi (`pdftoppm -r 50`) și validează .docx-ul
   (`validate.py` din skill-ul docx).

## Înainte de predare

- Unește ramura `code-cleanup` în `report-prep` (după ce agentul de teste nu mai
  rulează nimic din `firmware/`), apoi rulează din nou scenariile pe firmware-ul curățat,
  ca rezultatele din raport să corespundă codului din Anexa 1.
- Data din „Eliberată” și „APROB” a rămas cea din șablon (10 septembrie 2026); de
  schimbat dacă profesorul cere altă dată.
- Rubricile „Concluzii: ____” și semnăturile din Sarcina tehnică rămân de completat de mână.

## Constatare în `nod_a` (11.12.2026)

- LWT-ul a funcționat: la 360 s brokerul a publicat `online:false` (seq 0) pe
  `sogal/solar/status` (în `mqtt.csv` ghilimelele sunt dublate, deci grep după `""online"":false`).
- Rândul „711 TRIM → FAULT” din `rezumat.md` e după sfârșitul scenariului (660 s):
  modelul se oprise, citirile I²C au eșuat. De filtrat rândurile cu t > durata scenariului.
- Între 360 și 480 s ceasul Nodului B a mers de ~1,8× mai repede decât timpul modelului
  (`valves/telemetry` la 2,8 s de timp-model în loc de 5 s; în `baseline`/`broker` e 5 s).
  Estimarea poziției vanei (pe ceasul nodului) a ajuns la 0 % când vana reală era la 32 %,
  de aici supracreșterea la 47,7 °C după revenirea în TRIM. Problemă a sincronizării
  ceasurilor în bridge/scenario.py când legătura Nodului A e tăiată, nu a firmware-ului.
  De reparat în mediul de test și de repetat scenariul.
- Idee de îmbunătățire reală a firmware-ului (de menționat la limitări): la comanda spre
  capăt de cursă, menținerea releului încă o cursă completă, ca estimarea să se
  resincronizeze cu poziția reală.

## Prezentare

https://claude.ai/artifact/An8pm6GtjmVm312btRCRZj (14 slide-uri, varianta C).
De actualizat după scenarii: slide-ul 12 (rândurile `nod_a` și `latenta`).

## Constatare în `latenta` (12.12.2026)

- `rezumat.md` nu are nicio schimbare de regim, iar în `mqtt.csv` apare o singură pereche
  de mesaje `valves/telemetry`: rularea pare stricată (Nodul B aproape nu a publicat sau
  nu a ieșit din GAS_ONLY). De verificat `serial_b.log` și `broker.log` și de repetat
  scenariul înainte de a-l pune în raport sau pe slide-ul 12. Până atunci, NU marca
  `latenta` ca trecut.
