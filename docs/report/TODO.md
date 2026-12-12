# Raport: ce mai rămâne

Stare la 11.12.2026: raportul se generează complet (60 p.), cu rezultatele pentru
`baseline`, `broker`, `senzor_b`. Scenariile rulează din arborele principal
(`../solar-gas/docs/results/`), cu firmware-ul de dinainte de curățare.

## Scenariul `latenta`: SCOS (12.12.2026)

Emulatoarele merg cel mult la ~0,46× timp real, deci o rulare corectă (cu ritm fix)
ar dura peste 22 min. Decizie: testul e scos din raport și din prezentare. Reparațiile de
firmware pe care le-a scos la iveală sunt făcute (timeout 3 s, backoff la Nodul A, commit fc629de).
Secțiunile de mai jos despre `latenta` rămân doar ca istoric.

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
Slide-ul 12: rândul `latenta` scos; `nod_a` rămâne „trecut, de repetat”.

## Constatare în `latenta` (12.12.2026), cauză găsită

- Nu e o problemă de prospețime a datelor: nodurile nu au rămas conectate deloc.
  Nodul A s-a reconectat de ~9 900 de ori în 10 min (brokerul trimite CONNACK, clientul
  închide imediat); Nodul B a încercat cu backoff (2, 3, 5 … 30 s) și a eșuat de fiecare dată.
- Cauza de mediu: scenariile rulează cu `--rate 0`, deci ceasurile emulate nu sunt legate
  de timpul real (în medie ~0,45×, dar neuniform: pornesc în viteză cât firmware-ul
  așteaptă în rețea). Întârzierea Toxiproxy e în timp real, iar biblioteca MQTT
  (256dpi/MQTT) renunță după 1000 ms de ceas emulat la CONNACK/PUBACK. 600–800 ms reali
  de dus-întors ajung să depășească 1 s emulat. Aceeași lipsă de sincronizare explică
  și deriva de 1,8× din `nod_a`.
- Reparare în mediul de test: rularea cu ritm fix, pe care emulatoarele îl pot ține
  (de ex. `--rate 0.25`), iar latența Toxiproxy scalată cu ritmul
  (`ms_real = ms / rate`, la fel jitter-ul), ca 300 ms să însemne 300 ms de ceas emulat.
  De repetat `latenta` și `nod_a` așa.
- Slăbiciuni reale de firmware scoase la iveală (de decis dacă se repară sau se trec la
  limitări):
  - timeout-ul implicit de 1 s al bibliotecii e la limită pentru 300 ± 100 ms pe sens
    (RTT până la 800 ms); `mqtt.setTimeout(3000)` pe ambele noduri;
  - Nodul A nu are backoff la reconectare (reîncearcă în buclă strânsă, ~16 conexiuni/s);
    de copiat schema din Nodul B;
  - Nodul A publică `status` cu QoS1 la fiecare 5 s, ceea ce blochează bucla cât așteaptă PUBACK.
- Până la rerulare, NU marca `latenta` ca trecut.

## Alte observații de la agentul de teste (12.12.2026)

- `baseline`: eroarea maximă de 2,69 °C vine din saltul de consemn 42 → 45 °C la 480 s;
  în rezumat, eroarea din BLEND de calculat separat înainte și după salt.
- `docs/results` are 59 MB în commit (jurnale, CSV-uri): jurnalele brute în `.gitignore`,
  păstrate doar graficele, rezumatele și capturile.
- De revăzut graficele și capturile camerei de control pentru toate cele cinci rulări.
