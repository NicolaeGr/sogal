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
