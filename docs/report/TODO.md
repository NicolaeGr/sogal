# Raport: ce mai rămâne

Stare la 12.12.2026: raportul se generează complet (63 p.), cu toate cele patru scenarii
(`baseline`, `broker`, `nod_a`, `senzor_b`) rulate pe firmware-ul final și trecute.
Prezentarea (https://claude.ai/artifact/An8pm6GtjmVm312btRCRZj, 14 slide-uri) are
aceleași cifre.

## De completat de mână

- Data din „Eliberată” și „APROB” a rămas cea din șablon (10 septembrie 2026); de
  schimbat dacă profesorul cere altă dată.
- Rubricile „Concluzii: ____” și semnăturile din Sarcina tehnică.

## Cum se repetă testele

Firmware-ul se compilează o dată, apoi scenariile rulează în paralel, fiecare în
propriul spațiu de nume de rețea (porturile sunt fixe în cod). Spațiul de utilizator
imbricat e necesar pentru că Mosquitto refuză să pornească drept „root”.

    cd firmware && pio run -e nodea-lab -e nodeb-lab && cd ..
    for e in nodea-lab nodeb-lab; do scripts/merge-emu.sh $e; done
    for s in baseline broker nod_a senzor_b; do
      SOGAL_SKIP_BUILD=1 unshare -rn sh -c "ip link set lo up; exec unshare \
        --map-user=$(id -u) --map-group=$(id -g) python3 scripts/scenario.py $s --rate 0" &
    done; wait
    python3 docs/report/build.py --results docs/results \
        --template "references/Proiect de An IC 2022.docx"

Durează ~35 min (8 emulatoare merg la ~0,34× timp real). Dacă se schimbă rezultatele,
cifrele din `OBSERVATII` (`continut.py`) și slide-urile 11–12 trebuie verificate din nou.

## Decizii și constatări

- `latenta` a fost scos: emulatoarele nu pot ține un ritm fix cu latență reală în
  timpul disponibil. Reparațiile de firmware pe care le-a scos la iveală sunt făcute
  (timeout MQTT 3 s pe ambele noduri, backoff la Nodul A).
- `--rate 0.4` nu merge cu 4 scenarii în paralel: emulatoarele rămân în urmă și
  brokerul deconectează nodurile. Se rulează cu `--rate 0`.
- Firmware-ul de laborator are keep-alive 30 s (cel real 10 s): la ~0,34× timp real,
  cele 5 s dintre mesajele Nodului A depășeau limita de 15 s a brokerului.
- Limită reală de firmware (în raport, 7.5 și Concluzii): estimarea poziției vanei
  avansează și cât releele sunt oprite în timpul conectării blocante (`dt` din
  `node_b/main.cpp`), la `broker` abaterea a fost 8 %. Remediere propusă: integrare
  doar cât releul e pornit și resincronizare la capătul cursei.
