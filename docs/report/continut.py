"""Textul raportului. build.py îl transformă în .docx și .pdf."""

import re
from pathlib import Path

AUTOR = "Grosu Nicolae"
GRUPA = "CR-251FR"
AN = "2026"
DISCIPLINA = "Structuri de calcul și comunicare"
TEMA = "Sistem de comandă a apei calde solar–gaz pe bază de ESP32 și protocolul MQTT"

CAMPURI = [
    ("Interfete de Comunicare", "Structuri de Calcul și Comunicare"),
    ("Interfete de comunicare", DISCIPLINA),
    ("Sinteza unui Web server în baza ESP-01 + set de senzori", TEMA),
    ("CR-201", GRUPA),
    ("CR-211", GRUPA),
    ("Nume, Prenume", AUTOR),
    ("Chişinău - 2022", "Chişinău - " + AN),
    ("_septembrie_2022", "_septembrie_" + AN),
    ("10.09.2022", "10.09." + AN),
    ("WiFi (IoT) mini Server",
     "două noduri ESP32 legate prin Wi-Fi și MQTT, reglarea temperaturii apei "
     "la consemn, funcționare sigură la pierderea rețelei, verificare prin co-simulare"),
    ("______________________________________________________________",
     "ESP32-DevKitC ×2, senzori TMP117 ×7, debitmetru YF-S201, modul de relee cu 2 canale, "
     "vană cu 3 căi ESBE VRG 131 cu servomotor ARA 661, vană termostatică, broker Mosquitto"),
    ("(E-Drive, Proteus, Fritzing)", "(Fritzing, D2)"),
    ("(Arduino IDE)", "(PlatformIO, C/C++)"),
    ("(ESP, NodeMCU, Genuino)", "(ESP32, emulatorul esp-emu)"),
]


def ajusteaza_front(xml):
    """„CR-251FR” e mai lung decât „CR-201”: un tab mai puțin pe rândul autorului."""
    k = xml.index("st. gr. CR-")
    p_end = xml.index("</w:p>", k)
    m = re.search(r"<w:r [^>]*>(?:<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)?<w:tab/></w:r>", xml[k:p_end], re.S)
    if m:
        xml = xml[:k + m.start()] + xml[k + m.end():]
    return xml


class Num:
    """Numerotarea figurilor și tabelelor pe capitole."""

    def __init__(self):
        self.ch = 0
        self.fig = 0
        self.tab = 0

    def chapter(self, n):
        self.ch, self.fig, self.tab = n, 0, 0

    def f(self):
        self.fig += 1
        return "Figura %d.%d" % (self.ch, self.fig)

    def t(self):
        self.tab += 1
        return "Tabelul %d.%d" % (self.ch, self.tab)


def scrie(d, root: Path, results: Path):
    dia = root / "docs" / "diagrams" / "out"
    sch = root / "docs" / "schematics" / "out"
    fw = root / "firmware"
    n = Num()

    # ------------------------------------------------------------ Introducere
    d.h1("Introducere")
    d.p("Multe case din Republica Moldova au pe acoperiș un încălzitor solar de apă, iar în "
        "interior un încălzitor instant pe gaz. Cele două surse sunt legate de obicei prin "
        "robinete manuale, pe care familia le comută după anotimp. Vara apa din rezervorul "
        "solar ajunge la 70–90 °C și poate opări, iar presiunea ei la robinet este mică, "
        "pentru că diferența de înălțime dintre rezervor și baie este de doar câțiva metri. "
        "Primăvara și toamna apa solară este doar călduță: dacă robinetele au rămas pe solar, "
        "dușul este rece, iar dacă au rămas pe gaz, energia gratuită a soarelui se pierde.")
    d.p("Un încălzitor instant pe gaz arde doar cât îi trebuie ca să ridice apa până la "
        "temperatura proprie. Dacă apa care intră în el este deja caldă, consumă puțin gaz; "
        "dacă este destul de caldă, nu se aprinde deloc. Problema nu este deci alegerea uneia "
        "dintre surse, ci dozarea apei solare: cât de multă apă caldă de pe acoperiș trebuie "
        "amestecată cu apă rece pentru ca la robinet să ajungă temperatura dorită, cu cât mai "
        "puțin gaz și fără pericol de opărire.")
    d.p("În acest proiect a fost realizat sistemul **Sogal** (de la „solar” și „gaz”), un "
        "regulator distribuit format din două noduri pe bază de ESP32. Nodul A stă pe acoperiș, "
        "lângă încălzitorul solar, și măsoară temperatura rezervorului, a colectorului și a "
        "aerului. Nodul B stă în casă, lângă vana cu trei căi, măsoară temperaturile apei reci, "
        "calde, amestecate și de la ieșire, precum și debitul, și comandă servomotorul vanei. "
        "Nodurile comunică prin Wi-Fi folosind protocolul MQTT, printr-un broker Mosquitto.")
    d.p("Principiul de bază al proiectului este următorul: **reglarea rapidă, de care depinde "
        "siguranța, se face local, iar prin rețea circulă doar date lente, de informare**. "
        "Nodul B ține temperatura la consemn folosind numai senzorii proprii, deci continuă "
        "să lucreze corect și atunci când Nodul A, brokerul sau rețeaua Wi-Fi nu sunt "
        "disponibile. Datele de la Nodul A sunt folosite doar pentru alegerea regimului de "
        "lucru, iar lipsa lor duce sistemul într-un regim sigur.")
    d.p("Proiectul a fost realizat și verificat în întregime prin simulare, cu acordul "
        "conducătorului. Firmware-ul rulează nemodificat în emulatorul `esp-emu` al firmei "
        "Espressif, iar instalația fizică (soarele, încălzitorul solar, vanele, încălzitorul pe "
        "gaz și consumul de apă) este modelată de un program Python conectat la pinii "
        "procesoarelor emulate. Astfel firmware-ul nu „știe” că rulează în simulare: citește "
        "aceleași adrese I²C și comandă aceiași pini ca pe o placă reală.")
    d.p("**Scopul proiectului** este proiectarea și realizarea unui sistem distribuit de "
        "comandă a apei calde menajere, în care două noduri ESP32 schimbă date prin MQTT, "
        "țin temperatura apei la consemn folosind energia solară cu prioritate și trec automat "
        "într-o stare sigură la defectarea senzorilor sau a rețelei.")

    # ------------------------------------------------------------ 1. Analiza
    n.chapter(1)
    d.h1("1. Analiza situaţiei în domeniul de proiectare")
    d.p("**Problema:** într-o instalație cu încălzitor solar și încălzitor instant pe gaz, "
        "alegerea sursei de apă caldă se face manual. Rezultatul este fie apă prea fierbinte "
        "vara, fie apă rece sau consum inutil de gaz în anotimpurile de tranziție, iar "
        "utilizatorul nu are nicio informație despre starea instalației.")
    d.p("**Sarcina:** proiectarea unui sistem cu două noduri ESP32, care măsoară temperaturile "
        "din instalație, comandă o vană de amestec astfel încât apa livrată să aibă "
        "temperatura de consemn, alege automat regimul de lucru după temperatura apei solare, "
        "comunică prin MQTT și are un comportament definit la orice defect de senzor, de nod "
        "sau de rețea.")
    d.h2("1.1 Soluții existente")
    d.p("Pentru legarea unui încălzitor solar cu unul pe gaz se folosesc astăzi câteva tipuri "
        "de soluții:")
    d.bullets([
        "**Comutarea manuală cu robinete.** Este cea mai ieftină și cea mai răspândită. Nu "
        "protejează împotriva opăririi și depinde complet de atenția utilizatorului.",
        "**Vana termostatică de amestec (TMV).** Un element pasiv care amestecă apa fierbinte "
        "cu apă rece astfel încât la ieșire să nu depășească o limită fixă (de exemplu 48 °C). "
        "Protejează împotriva opăririi, dar nu știe nimic despre încălzitorul pe gaz și nu "
        "poate alege sursa.",
        "**Kiturile solare cu încălzitor „compatibil solar”.** Unii producători oferă "
        "încălzitoare instant care acceptă apă preîncălzită și își modulează flacăra. Sunt "
        "scumpe, legate de un anumit producător și nu se pot adăuga la un încălzitor existent.",
        "**Controlerele solare diferențiale.** Comandă pompa circuitului solar după diferența "
        "dintre colector și rezervor. Se ocupă de captarea energiei, nu de temperatura apei la "
        "robinet, și de regulă nu au interfață de rețea.",
    ])
    d.p("Comparația acestor soluții cu sistemul propus este prezentată în Tabelul 1.1.")
    t1 = n.t()
    d.table(t1, "Compararea soluțiilor de legare a încălzitorului solar cu cel pe gaz",
            ["Criteriu", "Robinete manuale", "TMV", "Kit solar dedicat", "Sistemul propus"],
            [["Protecție la opărire", "nu", "da", "da", "da (TMV + limită software)"],
             ["Folosirea automată a apei solare", "nu", "parțial", "da", "da"],
             ["Funcționează cu încălzitorul existent", "da", "da", "nu", "da"],
             ["Temperatură reglată la consemn", "nu", "nu (limită fixă)", "da", "da, 30–60 °C"],
             ["Informații de la distanță", "nu", "nu", "uneori, prin cloud", "da, MQTT local"],
             ["Comportament definit la defecte", "—", "pasiv", "închis", "documentat și testat"],
             ["Cost", "foarte mic", "mic", "mare", "mic–mediu"]],
            [3, 2, 2, 2.4, 3])
    d.h2("1.2 Cerințe față de sistem")
    d.bullets([
        "Apa livrată se ține la consemn (implicit 42 °C, reglabil între 30 și 60 °C) cu o "
        "eroare de cel mult ±1 °C în regim stabil.",
        "Energia solară are prioritate; gazul doar completează ce lipsește.",
        "Reglarea vanei nu depinde de rețea: dacă Nodul A, brokerul sau Wi-Fi-ul cad, "
        "temperatura la robinet rămâne sigură.",
        "Orice defect de senzor sau supratemperatură duce vana pe apă rece în cel mult câteva "
        "secunde.",
        "Fiecare nod își anunță starea (online/offline) prin MQTT, inclusiv la o deconectare "
        "neașteptată (Last Will and Testament).",
        "Același firmware rulează pe placa reală și în simulare.",
    ], numbered=True)
    d.p("Sistemul nu înlocuiește dispozitivele de siguranță hidraulice: vana termostatică "
        "rămâne în instalație ca limită pasivă, iar partea de gaz rămâne sub controlul "
        "automaticii proprii a încălzitorului.")

    # ------------------------------------------------------------ 2. Algoritmi
    n.chapter(2)
    d.h1("2. Sinteza algoritmilor de funcţionare a sistemului proiectat")
    d.p("Sistemul are două niveluri de comandă. Nivelul de sus este un automat cu stări finite "
        "care alege **regimul de lucru** după temperatura apei din rezervorul solar și după "
        "starea senzorilor. Nivelul de jos este un **regulator continuu** al vanei de amestec, "
        "care ține temperatura apei amestecate la consemn. Ambele rulează pe Nodul B. Nodul A "
        "doar măsoară și publică.")
    d.h2("2.1 Regimurile de lucru")
    t = n.t()
    d.p("Regimurile sunt prezentate în {T}, iar tranzițiile dintre ele în {F}.".replace(
        "{T}", t).replace("{F}", "Figura 2.1"))
    d.table(t, "Regimurile de lucru ale sistemului",
            ["Regim", "Condiție", "Vana cu 3 căi", "Încălzitorul pe gaz"],
            [["GAS_ONLY", "apa solară prea rece sau date lipsă de la Nodul A",
              "toată apa rece", "încălzește până la temperatura proprie"],
             ["TRIM", "apa solară între 30 °C și 47 °C", "regulată, de obicei spre solar",
              "completează ce lipsește"],
             ["BLEND", "apa solară peste 47 °C", "amestecă apa solară cu apă rece la consemn",
              "nu se aprinde"],
             ["FAULT", "defect de senzor la Nodul B sau supratemperatură",
              "toată apa rece", "încălzește (ca în GAS_ONLY)"]],
            [1.6, 4, 3, 3])
    d.image(dia / "06_regimuri.png", n.f(), "Automatul cu stări al regimurilor de lucru",
            width_cm=13)
    d.p("Fiecare prag de temperatură are două valori, una de intrare și una de ieșire "
        "(histerezis): în BLEND se intră peste 47 °C și se iese sub 44 °C, în TRIM se intră "
        "după 60 s continue peste 30 °C și se iese sub 27 °C. În plus, o tranziție pe "
        "temperatură are loc numai după cel puțin 120 s în starea curentă. Aceste două măsuri "
        "împiedică comutarea repetată a regimului atunci când temperatura rezervorului "
        "oscilează în jurul unui prag, de exemplu la trecerea unui nor.")
    d.p("Tranzițiile de siguranță nu așteaptă: dacă de la Nodul A nu a venit o temperatură "
        "validă a rezervorului de 30 s, sistemul trece imediat în GAS_ONLY, iar un defect de "
        "senzor sau o supratemperatură trec imediat în FAULT. Din FAULT se iese numai după "
        "60 s fără defect și se trece întâi în GAS_ONLY.")
    d.h2("2.2 Algoritmul Nodului A")
    d.p("Nodul A are o sarcină simplă ({F}). După inițializarea magistralei I²C și conectarea "
        "la Wi-Fi, nodul se conectează la broker, înregistrând un mesaj de testament (Last "
        "Will) pe topicul `sogal/solar/status`. Dacă nodul dispare fără o deconectare "
        "corectă, brokerul publică singur acest mesaj cu `online = false`. La fiecare 5 s "
        "nodul citește cei trei senzori TMP117, formează mesajul JSON și îl publică pe "
        "`sogal/solar/telemetry`; tot atunci republică starea `online = true`, care servește "
        "drept semnal de viață (heartbeat).".replace("{F}", "Figura 2.2"))
    d.image(dia / "01_nod_a_algoritm.png", n.f(), "Schema bloc a algoritmului Nodului A",
            width_cm=12)
    d.p("Un senzor care nu răspunde pe I²C nu oprește publicarea: valoarea lui devine −127 °C, "
        "iar câmpul de calitate devine `fault`, astfel încât Nodul B să știe că valoarea nu "
        "trebuie folosită.")
    d.h2("2.3 Algoritmul Nodului B")
    d.p("La pornire ({F1}) Nodul B pornește magistrala I²C, configurează intrarea de "
        "impulsuri a debitmetrului cu întrerupere și ieșirile releelor (ambele oprite), apoi "
        "pornește clientul MQTT. Poziția reală a vanei nu este cunoscută la pornire, de aceea "
        "estimarea ei se pune la 100 % solar: prima comandă spre apă rece va mișca "
        "servomotorul pe toată cursa și îl va aduce sigur la capăt.".replace(
            "{F1}", "Figura 2.3"))
    d.image(dia / "02_nod_b_setup.png", n.f(), "Schema bloc a inițializării Nodului B",
            width_cm=8)
    d.p("Bucla principală ({F}) nu folosește un sistem de operare cu sarcini, ci trei "
        "temporizatoare bazate pe `millis()`: ciclul de control la fiecare secundă, evaluarea "
        "regimului la fiecare 5 s și publicarea la fiecare 5 s. Întreținerea conexiunii MQTT "
        "se face la fiecare trecere prin buclă.".replace("{F}", "Figura 2.4"))
    d.image(dia / "03_nod_b_loop.png", n.f(), "Schema bloc a buclei principale a Nodului B",
            width_cm=9)
    d.p("Ciclul de control ({F}) citește cei patru senzori de temperatură și debitul, verifică "
        "supratemperatura și calculează comanda vanei. Dacă un senzor nu răspunde sau apa "
        "livrată depășește 50 °C timp de 3 s, nodul trece în FAULT chiar în acest ciclu, fără "
        "să aștepte următoarea evaluare a regimului: altfel, timp de până la 5 s, vana ar "
        "acționa pe baza unei valori false sau ar continua să trimită apă prea caldă.".replace(
            "{F}", "Figura 2.5"))
    d.image(dia / "04_nod_b_control.png", n.f(), "Schema bloc a ciclului de control",
            width_cm=8)
    d.h2("2.4 Regulatorul vanei de amestec")
    d.p("Vana cu trei căi primește la o intrare apa solară (după vana termostatică), la "
        "cealaltă apa rece, iar poziția ei hotărăște proporția. Servomotorul este de tip "
        "„3 puncte”: are două fire de comandă, unul pentru deschidere și unul pentru "
        "închidere, și parcurge toată cursa în 120 s. Poziția nu se măsoară; firmware-ul o "
        "estimează integrând timpul în care a ținut fiecare releu pornit.")
    d.p("Regulatorul ({F1}, {F2}) combină o precompensare cu un regulator PI. Precompensarea "
        "pornește de la ecuația amestecului: dacă temperaturile apei calde și reci sunt "
        "măsurate, proporția de apă caldă care dă exact consemnul este".replace(
            "{F1}", "Figura 2.6").replace("{F2}", "Figura 2.7"))
    d.p("u_ff = (T_consemn − T_rece) / (T_cald − T_rece),", jc="center", first=0)
    d.p("limitată la intervalul 0…1. Această valoare aduce vana aproape de poziția corectă "
        "imediat, iar componenta PI corectează doar restul, adică pierderile de căldură, "
        "erorile senzorilor și neliniaritatea vanei:")
    d.p("u = u_ff + Kp·e + I,   e = T_consemn − T_amestec,   I ← I + Ki·e·dt,",
        jc="center", first=0)
    d.p("cu Kp = 0,02 și Ki = 0,002 (pe secundă). Lângă aceste formule regulatorul are câteva "
        "măsuri care țin cont de un servomotor real:")
    d.bullets([
        "**Zonă moartă de ±0,5 °C:** în jurul consemnului vana stă pe poziția de "
        "precompensare și nu se mișcă la fiecare zgomot al senzorului.",
        "**Pas minim de 1 %:** mișcările mai mici decât rezoluția vanei nu se execută, cu "
        "excepția ultimului pas până la capătul de cursă.",
        "**Limitarea vitezei:** poziția estimată se mișcă cel mult cu dt/120 s pe ciclu, "
        "exact cât poate servomotorul.",
        "**Anti-windup:** integrala crește numai cât timp comanda nu este saturată și vana "
        "poate urma comanda în acest pas; integrala este limitată la ±0,3.",
        "**Blocarea pe debit:** sub 1 L/min apa din conductă stă, iar senzorul de amestec "
        "măsoară apă care nu curge. Integrala se anulează, iar vana se poziționează doar după "
        "precompensare, ca să fie deja la locul ei când se deschide robinetul.",
    ])
    d.p("Componenta derivativă lipsește intenționat: senzorii de temperatură au zgomot, iar "
        "procesul este lent, așa că o derivată ar amplifica zgomotul fără câștig real.")
    d.image(dia / "11_bucla_reglare.png", n.f(), "Schema bloc a buclei de reglare a vanei",
            width_cm=9)
    d.image(dia / "05_mixer_step.png", n.f(), "Schema bloc a algoritmului regulatorului "
            "(funcția mixer_step)", width_cm=12)
    d.h2("2.5 Algoritmii de rețea")
    d.p("Conectarea la broker în biblioteca MQTT folosită este blocantă: funcția așteaptă "
        "conexiunea TCP și răspunsul CONNACK. Ca un broker indisponibil să nu oprească "
        "reglarea, nodurile încearcă reconectarea cu pauză exponențială: 1 s, 2 s, 4 s și așa "
        "mai departe, până la 30 s ({F}). La Nodul B, înainte de fiecare încercare releele "
        "vanei se opresc, pentru ca servomotorul să nu continue să se miște necontrolat cât "
        "timp bucla așteaptă. Biblioteca renunță implicit după 1 s de așteptare a răspunsului "
        "brokerului (CONNACK, PUBACK), prea puțin pe o rețea Wi-Fi lentă; ambele noduri o "
        "configurează la 3 s.".replace("{F}", "Figura 2.8"))
    d.image(dia / "07_nod_b_retea.png", n.f(), "Schema bloc a întreținerii conexiunii MQTT "
            "a Nodului B", width_cm=10)
    d.p("Mesajele primite sunt tratate de funcția `on_message` ({F}). O temperatură a "
        "rezervorului se salvează numai dacă senzorul are calitatea `ok`: un senzor defect "
        "pe acoperiș înseamnă „nu știu”, nu „rezervorul este rece”. Consemnul primit pe "
        "`sogal/control/setpoint` se acceptă numai între 30 și 60 °C.".replace(
            "{F}", "Figura 2.9"))
    d.image(dia / "08_nod_b_mesaje.png", n.f(), "Schema bloc a prelucrării mesajelor primite",
            width_cm=10)
    d.p("Schimbul complet de mesaje dintre noduri, broker și operator, inclusiv pornirea, "
        "funcționarea normală, schimbarea consemnului și dispariția Nodului A, este prezentat "
        "în diagrama de secvență din {F}.".replace("{F}", "Figura 2.10"))
    d.image(dia / "13_secventa_mqtt.png", n.f(), "Schimbul de mesaje MQTT dintre noduri, "
            "broker și operator", width_cm=14)

    # ------------------------------------------------------------ 3. Componente
    n.chapter(3)
    d.h1("3. Descrierea componentelor/dispozitivelor utilizate în procesul de proiectare")
    d.p("Componentele au fost alese astfel încât fiecare să existe pe piața europeană și să "
        "aibă o fișă tehnică din care modelul de simulare să-și ia parametrii. Lista lor este "
        "prezentată în {T}.".replace("{T}", "Tabelul 3.1"))
    d.table(n.t(), "Lista componentelor",
            ["Componentă", "Rol", "Cant.", "Caracteristici principale"],
            [["ESP32-DevKitC V4 (ESP32-WROOM-32E)", "nodurile A și B", "2",
              "2 nuclee Xtensa LX6, 240 MHz, 520 KB SRAM, Wi-Fi 802.11 b/g/n, 3,3 V"],
             ["TMP117", "senzor de temperatură I²C", "7",
              "±0,1 °C (−20…50 °C), 16 biți, 1/128 °C pe unitate, 4 adrese posibile"],
             ["YF-S201", "debitmetru cu efect Hall", "1", "1–30 L/min, ~450 impulsuri/L"],
             ["ESBE VRG 131 + ARA 661", "vana cu 3 căi și servomotorul ei", "1",
              "−10…+130 °C, 230 V~, comandă în 3 puncte, cursă completă 120 s"],
             ["Modul de relee optoizolat", "comanda servomotorului", "1",
              "2 canale, 10 A / 250 V~, intrare 3,3–5 V"],
             ["Caleffi seria 2521", "vana termostatică (TMV)", "1",
              "intrare caldă până la 100 °C, reglată la 48 °C, debit minim ~5 L/min"],
             ["HLK-PM05", "alimentarea nodurilor", "2", "230 V~ → 5 V, 0,6 A"],
             ["Rezistoare 4,7 kΩ", "pull-up I²C", "4", "câte două pe nod"],
             ["Mosquitto", "broker MQTT", "1", "pe un PC sau Raspberry Pi din rețeaua locală"]],
            [3.2, 3, 1, 5])
    d.h2("3.1 Placa ESP32-DevKitC")
    d.p("ESP32 este un microcontroler al firmei Espressif cu două nuclee de 240 MHz, Wi-Fi și "
        "Bluetooth integrate. Placa de dezvoltare DevKitC aduce pe pini aproape toate "
        "semnalele, are stabilizator de 3,3 V și convertor USB–UART pentru programare. Pentru "
        "proiect contează următoarele: controlerul I²C hardware (folosit pe GPIO21/SDA și "
        "GPIO22/SCL), întreruperile pe front pe orice pin de intrare (GPIO34 pentru debitmetru) "
        "și stiva TCP/IP cu Wi-Fi, pe care rulează clientul MQTT. GPIO34 este doar de intrare "
        "și nu are rezistor intern de pull-up; semnalul debitmetrului ajunge la el printr-un "
        "divizor rezistiv (secțiunea 3.3).")
    d.p("Aceeași placă, ESP32-WROOM-32E, este modelată de emulatorul `esp-emu`, astfel încât "
        "imaginea de firmware compilată pentru placă rulează nemodificată și în simulare.")
    d.h2("3.2 Senzorul de temperatură TMP117")
    d.p("TMP117 de la Texas Instruments este un senzor digital de temperatură de precizie, "
        "legat prin I²C. Valoarea se citește din registrul 0x00 ca număr cu semn pe 16 biți, "
        "în pași de 1/128 °C (0,0078 °C). Adresa se alege prin pinul ADD0 legat la GND (0x48), "
        "VCC (0x49), SDA (0x4A) sau SCL (0x4B), deci pe aceeași magistrală pot sta patru "
        "senzori, exact câți are nevoie Nodul B.")
    d.p("Proiectul inițial prevedea senzori DS18B20 pe magistrala 1-Wire, foarte răspândiți "
        "în varianta cu teacă de inox. Emularea protocolului 1-Wire la nivel de pin cere "
        "sincronizări de ordinul microsecundelor și s-a dovedit cea mai fragilă parte a "
        "simulării, de aceea s-a trecut la senzori I²C. Pentru montarea pe conductă senzorul se "
        "pune într-o teacă (termocămașă) sau se prinde cu colier pe țeavă, sub izolație.")
    d.h2("3.3 Debitmetrul YF-S201")
    d.p("YF-S201 are în interior o turbină cu magnet și un senzor Hall. La fiecare rotație "
        "ieșirea dă un impuls, iar frecvența impulsurilor este proporțională cu debitul: "
        "aproximativ 450 de impulsuri pe litru, adică f [Hz] = 7,5 · Q [L/min]. Nodul B "
        "numără impulsurile într-o întrerupere pe frontul descrescător și calculează debitul "
        "o dată pe secundă din numărul de impulsuri și timpul scurs. Senzorul se alimentează "
        "la 5 V, iar ieșirea lui are nivelul de 5 V, prea mare pentru ESP32; divizorul R3/R4 "
        "(10 kΩ / 20 kΩ) o coboară la 5 · 20 / 30 ≈ 3,3 V. Debitmetrul se montează după vana "
        "de amestec, unde apa nu depășește temperatura de lucru a carcasei.")
    d.h2("3.4 Vana cu trei căi și servomotorul")
    d.p("Vana rotativă ESBE VRG 131 are trei racorduri: două intrări (apă solară și apă "
        "rece) și o ieșire. Servomotorul ARA 661 o rotește cu 90° în 120 s. Comanda în "
        "„3 puncte” înseamnă trei fire: nulul și câte o fază pentru fiecare sens. Cât timp "
        "faza de deschidere este alimentată, vana se rotește spre solar; cât timp este "
        "alimentată faza de închidere, spre rece; fără alimentare rămâne pe loc. Din această "
        "cauză, la o cădere de tensiune vana rămâne unde era, iar protecția împotriva opăririi "
        "în acest caz o asigură vana termostatică.")
    d.p("Timpul de cursă de 120 s este un parametru central al regulatorului: el limitează "
        "viteza de răspuns și apare direct în estimarea poziției și în limitarea vitezei.")
    d.h2("3.5 Modulul de relee")
    d.p("Servomotorul lucrează la 230 V~, deci nu poate fi comandat direct de pinii de 3,3 V "
        "ai ESP32. Se folosește un modul cu două relee optoizolate: GPIO25 comandă releul de "
        "deschidere, GPIO26 pe cel de închidere. Firmware-ul nu activează niciodată ambele "
        "relee deodată, iar schema are în plus o interblocare hardware: faza ajunge la "
        "contactul comun al releului de închidere numai prin contactul normal-închis NC1 al "
        "releului de deschidere. Cât timp releul de deschidere este acționat, faza de "
        "închidere nu poate fi alimentată, indiferent de starea firmware-ului.")
    d.h2("3.6 Vana termostatică, pompa și încălzitorul pe gaz")
    d.p("Vana termostatică de amestec (TMV) este un element pur mecanic: un element "
        "termostatic cu ceară deschide sau închide intrarea de apă rece astfel încât apa de "
        "la ieșire să nu depășească valoarea reglată (aici 48 °C). Ea stă pe linia solară, "
        "înaintea vanei cu trei căi, pentru că încălzitorul pe gaz poate doar adăuga căldură, "
        "nu și răci apa. TMV-ul protejează utilizatorul și încălzitorul chiar dacă Nodul B "
        "este oprit.")
    d.p("Pompa cu vas de presiune ridică presiunea apei solare, care altfel ar fi prea mică "
        "pentru TMV (aceasta cere presiuni apropiate pe cele două intrări, în raport de cel "
        "mult 2:1). Pompa are presostat propriu și nu este comandată de noduri. Încălzitorul "
        "instant pe gaz este cel existent în casă; din manualul lui contează debitul minim de "
        "aprindere, temperatura maximă admisă la intrare și faptul că nu se aprinde dacă apa "
        "care intră este deja aproape de temperatura lui proprie.")
    d.h2("3.7 Programele folosite")
    d.table(n.t(), "Programele și instrumentele folosite",
            ["Program", "Utilizare"],
            [["PlatformIO + framework Arduino pentru ESP32", "compilarea firmware-ului, "
              "gestionarea bibliotecilor, configurații separate pentru fiecare nod"],
             ["Biblioteca MQTT (256dpi/arduino-mqtt) 2.5", "clientul MQTT 3.1.1 al nodurilor"],
             ["Eclipse Mosquitto 2", "brokerul MQTT"],
             ["esp-emu (Espressif)", "emularea plăcilor ESP32, cu magistrală de co-simulare "
              "prin TCP pentru pini, I²C și ceas"],
             ["Python 3 (sogal-sim)", "modelul instalației, camera de control web, scripturile "
              "de test"],
             ["Toxiproxy", "întreruperea legăturii fiecărui nod cu brokerul"],
             ["GCC (cod nativ)", "testele unitare ale logicii de control și ale protocolului"],
             ["Fritzing", "schemele electrice de principiu"],
             ["D2", "schemele bloc, schemele de structură și diagrama de secvență"],
             ["Nix", "mediu de lucru reproductibil cu toate instrumentele de mai sus"]],
            [5, 8])

    # ------------------------------------------------------------ 4. Scheme
    n.chapter(4)
    d.h1("4. Sinteza şi descrierea schemelor funcţionale/electrice de principiu")
    d.h2("4.1 Schema instalației hidraulice")
    d.p("{F} arată unde se află fiecare senzor și fiecare element de execuție. Apa rece din "
        "rețea alimentează trei puncte: încălzitorul solar de pe acoperiș, intrarea rece a "
        "TMV-ului și intrarea rece a vanei cu trei căi. Apa caldă de la încălzitorul solar "
        "trece prin pompă și vasul de presiune, apoi prin TMV, care o limitează la 48 °C. "
        "Vana cu trei căi amestecă această apă cu apă rece, iar amestecul trece întotdeauna "
        "prin încălzitorul pe gaz spre robinete. Nu există nicio cale ocolitoare: dacă vana "
        "este pe rece, încălzitorul pe gaz face toată treaba; dacă apa amestecată are deja "
        "temperatura de consemn, el nu se aprinde.".replace("{F}", "Figura 4.1"))
    d.image(dia / "10_instalatie.png", n.f(), "Schema instalației și amplasarea senzorilor",
            max_h_cm=17)
    d.h2("4.2 Schema funcțională a sistemului")
    d.p("Schema funcțională ({F}) prezintă cele trei părți ale sistemului: Nodul A cu "
        "senzorii de pe acoperiș, Nodul B cu senzorii, debitmetrul, releele și servomotorul "
        "vanei, și rețeaua locală cu routerul Wi-Fi, brokerul și operatorul. Nodul A doar "
        "publică date, iar Nodul B și publică, și primește: temperatura rezervorului de la "
        "Nodul A și consemnul de la operator.".replace("{F}", "Figura 4.2"))
    d.image(dia / "09_structura_sistem.png", n.f(), "Schema funcțională a sistemului")
    d.h2("4.3 Schemele electrice de principiu")
    d.p("Schema Nodului A ({F}) are o singură magistrală I²C cu trei senzori TMP117, ale "
        "căror adrese sunt alese prin pinul ADD0. Rezistoarele R1 și R2 de 4,7 kΩ sunt "
        "rezistoarele de pull-up ale magistralei; rezistoarele de pe modulele senzorilor se "
        "deconectează, ca să nu rezulte o rezistență echivalentă prea mică. Nodul se "
        "alimentează de la rețea printr-un modul HLK-PM05.".replace("{F}", "Figura 4.3"))
    d.p("Nodul B ({F}) are patru senzori TMP117 pe magistrala I²C (toate cele patru adrese "
        "posibile), debitmetrul pe GPIO34 prin divizorul R3/R4 și modulul de relee K1 pe GPIO25 "
        "și GPIO26. Contactele releelor alimentează cele două faze ale servomotorului M1, cu "
        "interblocare prin NC1. Conexiunile ambelor "
        "noduri sunt rezumate în Tabelul 4.1.".replace("{F}", "Figura 4.4"))
    d.table(n.t(), "Conexiunile electrice ale nodurilor",
            ["Nod", "Semnal", "Pin ESP32", "Dispozitiv", "Adresă / observații"],
            [["A, B", "SDA", "GPIO21", "magistrala I²C", "100 kHz, pull-up 4,7 kΩ"],
             ["A, B", "SCL", "GPIO22", "magistrala I²C", "100 kHz, pull-up 4,7 kΩ"],
             ["A", "T_rezervor", "I²C", "TMP117", "0x48 (ADD0 la GND)"],
             ["A", "T_colector", "I²C", "TMP117", "0x49 (ADD0 la VCC)"],
             ["A", "T_ambiant", "I²C", "TMP117", "0x4A (ADD0 la SDA)"],
             ["B", "T_rece", "I²C", "TMP117", "0x48"],
             ["B", "T_cald (după TMV)", "I²C", "TMP117", "0x49"],
             ["B", "T_amestec", "I²C", "TMP117", "0x4A"],
             ["B", "T_ieșire (după gaz)", "I²C", "TMP117", "0x4B (ADD0 la SCL)"],
             ["B", "debit", "GPIO34", "YF-S201", "intrare, întrerupere pe front descrescător"],
             ["B", "vană DESCH (spre solar)", "GPIO25", "releu 1", "activ pe nivel înalt"],
             ["B", "vană ÎNCH (spre rece)", "GPIO26", "releu 2", "activ pe nivel înalt"]],
            [1, 3, 2, 2.4, 4.5])
    d.landscape_images([
        (sch / "node_a_schematic.png", n.f(), "Schema electrică de principiu a Nodului A"),
        (sch / "node_b_schematic.png", n.f(), "Schema electrică de principiu a Nodului B"),
    ])
    d.h2("4.4 Interfețele de comunicare")
    d.table(n.t(), "Interfețele de comunicare utilizate în sistem",
            ["Interfață", "Între", "Parametri", "Ce transportă"],
            [["I²C", "ESP32 și senzorii TMP117", "100 kHz, adrese de 7 biți",
              "citirea registrului de temperatură"],
             ["Impulsuri digitale", "YF-S201 și ESP32", "0–225 Hz", "debitul"],
             ["GPIO → relee → 230 V~", "ESP32 și servomotor", "nivel logic 3,3 V",
              "sensul de mișcare al vanei"],
             ["Wi-Fi 802.11 b/g/n", "noduri și router", "2,4 GHz, modul Station",
              "pachete TCP/IP"],
             ["TCP/IP + MQTT 3.1.1", "noduri, broker, operator", "port 1883, keep-alive 10 s",
              "telemetrie, stare, consemn"],
             ["Co-simulare TCP (doar în simulare)", "esp-emu și sogal-sim", "porturile 5591/5592",
              "tranzacții I²C, stări de pini, ceasul emulat"]],
            [3, 3.2, 3.2, 3.6])

    # ------------------------------------------------------------ 5. Program
    n.chapter(5)
    d.h1("5. Dezvoltarea produsului program elaborat în PlatformIO (C/C++)")
    d.p("Firmware-ul este scris în C și C++ pe framework-ul Arduino pentru ESP32 și se "
        "compilează cu PlatformIO. Logica de control și protocolul sunt scrise în C pur, fără "
        "acces la hardware, la rețea sau la ceas, astfel încât se compilează și se testează și "
        "pe calculator. Codul care atinge hardware-ul (senzori, relee) și cel de rețea sunt "
        "separate în module proprii. Codul sursă complet este dat în Anexa 1.")
    d.h2("5.1 Structura proiectului")
    d.table(n.t(), "Modulele firmware-ului",
            ["Fișier", "Rol"],
            [["lib/board/board.h", "harta pinilor și a adreselor I²C, comună cu modelul de "
              "simulare (plant/sogal_sim/board.py)"],
             ["lib/control/control.c, .h", "automatul regimurilor, regulatorul vanei, protecția "
              "la supratemperatură; fără dependențe de hardware"],
             ["lib/protocol/protocol.c, .h", "topicurile MQTT, codarea și decodarea mesajelor "
              "JSON; fără dependențe de hardware"],
             ["lib/sensors/sensors.cpp, .h", "citirea TMP117 prin I²C și numărarea impulsurilor "
              "debitmetrului"],
             ["lib/actuators/actuators.cpp, .h", "comanda celor două relee ale vanei"],
             ["src/node_a/main.cpp", "programul Nodului A"],
             ["src/node_b/main.cpp", "programul Nodului B"],
             ["test/test_control.c, test_protocol.c", "testele unitare native"],
             ["platformio.ini", "configurațiile nodea, nodeb și variantele -lab pentru teste"]],
            [5, 8])
    d.p("Fișierul `platformio.ini` definește câte o configurație pentru fiecare nod. Ele "
        "diferă doar prin directorul sursă (`src/node_a` sau `src/node_b`); bibliotecile din "
        "`lib/` sunt comune. Datele rețelei (SSID, parolă, adresa și portul brokerului) se dau "
        "ca macrouri la compilare. Configurațiile `nodea-lab` și `nodeb-lab` sunt identice, dar "
        "trimit fiecare nod la broker printr-un port Toxiproxy separat, ca un test să poată "
        "tăia legătura unui singur nod. Tot ele ridică intervalul keep-alive MQTT de la 10 s la "
        "30 s: emulatorul rulează de circa trei ori mai încet decât timpul real, așa că cele "
        "5 s dintre două mesaje ale Nodului A ajung la 13–16 s reale, iar brokerul ar "
        "deconecta nodul după 15 s fără niciun pachet primit.")
    d.h2("5.2 Topicurile și mesajele MQTT")
    d.p("Toate topicurile sunt sub rădăcina `sogal/`. Fiecare nod publică un singur mesaj "
        "JSON cu toate valorile, nu câte un topic pentru fiecare senzor: un mesaj este "
        "atomic (valorile din el sunt din același moment) și este mai ușor de decodat.")
    d.table(n.t(), "Topicurile MQTT ale sistemului",
            ["Topic", "Publică", "Abonat", "QoS", "Reținut", "Perioadă"],
            [["sogal/solar/telemetry", "Nodul A", "Nodul B, operator", "0", "nu", "5 s"],
             ["sogal/solar/status", "Nodul A / broker (LWT)", "operator", "1", "da", "5 s"],
             ["sogal/valves/telemetry", "Nodul B", "operator", "0", "nu", "5 s"],
             ["sogal/valves/status", "Nodul B / broker (LWT)", "operator", "1", "da", "5 s"],
             ["sogal/control/setpoint", "operator", "Nodul B", "1", "da", "la schimbare"]],
            [4, 3, 2.6, 1, 1.4, 2])
    d.p("Exemple de mesaje, așa cum sunt formate de modulul `protocol`:")
    d.code("sogal/solar/telemetry",
           '{"v":1,"node":"A","seq":1042,"tank_c":51.3,"collector_c":68.9,"ambient_c":14.2,\n'
           ' "quality":{"tank":"ok","collector":"ok","ambient":"ok"}}')
    d.code("sogal/valves/telemetry",
           '{"v":1,"node":"B","seq":5521,"regime":"BLEND","setpoint_c":42.0,"out_c":42.4,\n'
           ' "mixer_pct":63,"flow_lpm":6.20,"faults":0}')
    d.code("sogal/solar/status, sogal/valves/status",
           '{"v":1,"node":"A","online":true,"seq":77}')
    d.p("Câmpul `v` este versiunea schemei, ca mesajele să poată evolua fără a strica "
        "abonații vechi. Câmpul `seq` crește la fiecare mesaj al nodului și permite "
        "observarea mesajelor pierdute sau duplicate. Unitățile sunt în numele câmpurilor "
        "(`_c` pentru grade Celsius, `_lpm` pentru litri pe minut, `_pct` pentru procente).", )
    d.h2("5.3 Calitatea serviciului (QoS) și mesajele reținute")
    d.p("Telemetria se trimite cu QoS 0: vine la fiecare 5 s, iar dacă un mesaj se pierde, "
        "următorul îl înlocuiește; confirmarea fiecărui mesaj ar dubla traficul fără folos. "
        "Starea nodurilor și consemnul se trimit cu QoS 1 și sunt reținute (retained): un "
        "abonat nou sau un nod repornit primește imediat ultima valoare, fără să aștepte "
        "următoarea publicare. QoS 2 nu este necesar nicăieri: un consemn sau o stare primite "
        "de două ori nu schimbă nimic, deci livrarea „exact o dată” nu aduce nimic în plus "
        "față de „cel puțin o dată”.")
    d.p("Fiecare nod înregistrează la conectare un mesaj de testament (Last Will and "
        "Testament) pe topicul propriu de stare, cu `online = false`. Brokerul îl publică dacă "
        "nodul nu mai răspunde la keep-alive (10 s în biblioteca folosită, plus toleranța "
        "brokerului) fără să se fi deconectat corect. Pentru că mesajul este reținut, oricine "
        "se abonează mai târziu vede imediat că nodul este offline.")
    d.h2("5.4 Implementarea logicii de control")
    d.p("Automatul regimurilor este funcția `regime_step`, care primește temperatura "
        "rezervorului, un indicator „date proaspete” și un indicator de defect, plus timpul "
        "scurs de la apelul precedent. Funcția nu citește ceasul: timpul i se dă ca "
        "parametru, așa că testele pot simula ore întregi în câteva milisecunde. Același "
        "lucru este valabil pentru `mixer_step` și pentru `overtemp_step`.")
    d.table(n.t(), "Funcțiile principale ale firmware-ului",
            ["Funcție", "Fișier", "Ce face"],
            [["regime_step", "control.c", "un pas al automatului regimurilor"],
             ["mixer_step", "control.c", "comanda vanei: precompensare, PI, zonă moartă, "
              "anti-windup; întoarce +1, −1 sau 0"],
             ["overtemp_step", "control.c", "detectează 50 °C depășiți timp de 3 s"],
             ["proto_encode_*", "protocol.c", "formează mesajele JSON; −1 dacă bufferul e mic"],
             ["proto_parse_solar", "protocol.c", "extrage temperaturile și calitatea din "
              "telemetria Nodului A"],
             ["sensors_read_tmp117", "sensors.cpp", "citește un senzor; la eroare dă −127 °C"],
             ["sensors_flow_lpm", "sensors.cpp", "debitul din impulsurile numărate"],
             ["actuators_set_mixer", "actuators.cpp", "pornește releul de deschidere, de "
              "închidere sau niciunul"],
             ["control_tick", "node_b/main.cpp", "ciclul de control de 1 s"],
             ["regime_tick", "node_b/main.cpp", "evaluarea regimului la 5 s"],
             ["service_network", "node_b/main.cpp", "reconectarea MQTT cu pauză exponențială"],
             ["on_message", "node_b/main.cpp", "telemetria Nodului A și consemnul"]],
            [3.4, 3, 6.6])
    d.p("Câteva decizii de implementare merită menționate:")
    d.bullets([
        "Variabilele de stare ale Nodului B sunt statice și nu se alocă memorie dinamic; tot "
        "firmware-ul folosește aproximativ 52 KB de RAM din 320 KB.",
        "Decodorul JSON este scris de mână și înțelege doar mesajele plate pe care le produce "
        "chiar firmware-ul. O bibliotecă JSON generală ar fi adus mai mult cod decât tot "
        "restul modulului.",
        "Citirea celor doi octeți de la TMP117 se face în două instrucțiuni separate. Într-o "
        "singură expresie de forma `read() << 8 | read()`, ordinea apelurilor nu este "
        "garantată de standardul C++, iar octeții ar putea fi inversați.",
        "Contorul de impulsuri al debitmetrului este `volatile` și se copiază cu "
        "întreruperile oprite, ca valoarea citită să nu fie modificată la jumătate.",
        "Diferențele de timp se calculează cu aritmetică fără semn (`now - last >= period`), "
        "care rămâne corectă și când `millis()` revine la zero după 49 de zile.",
    ])
    d.h2("5.5 Modelul instalației (simulatorul)")
    d.p("Pentru că proiectul se verifică fără hardware, o parte importantă a lucrului a fost "
        "modelul instalației, `sogal-sim`, scris în Python ({F}). Acesta este singura parte a "
        "sistemului care cunoaște starea fizică reală: temperaturile apei, poziția reală a "
        "vanei, starea încălzitorului pe gaz. Modelul se leagă de cele două emulatoare ESP32 "
        "prin magistrala de co-simulare a `esp-emu`: răspunde la tranzacțiile I²C ca senzorii "
        "TMP117, generează impulsurile debitmetrului pe GPIO34 și urmărește pinii releelor, "
        "din care integrează poziția reală a vanei. Modelul poate fi rulat cu un ritm fix "
        "(secunde simulate pe secundă reală) sau cât de repede pot emulatoarele; în al doilea "
        "caz, folosit la testele din capitolul 7, ceasurile celor două noduri nu sunt legate "
        "strict de model și se pot abate puțin de la el, de exemplu cât timp un nod așteaptă "
        "blocat o conexiune.".replace("{F}", "Figura 5.1"))
    d.image(dia / "12_structura_simulare.png", n.f(), "Structura mediului de simulare",
            width_cm=13)
    d.p("MQTT nu este folosit pentru a „trimite” valori de senzori: firmware-ul citește "
        "senzorii exact ca pe placă, iar brokerul transportă doar ce își spun nodurile între "
        "ele. Parametrii modelului sunt dați în {T}.".replace("{T}", "Tabelul 5.4"))
    d.table(n.t(), "Parametrii principali ai modelului instalației",
            ["Parametru", "Valoare"],
            [["Pas de calcul", "1 s de timp simulat"],
             ["Soare", "răsărit 06:00, apus 20:00, maxim ~950 W/m², nori aleatori"],
             ["Aer", "22 °C ± 6 °C pe zi, abatere zilnică aleatoare"],
             ["Apă rece din rețea", "18 °C ± 0,6 °C, minimă în jurul orei 05:00"],
             ["Încălzitor solar", "2,5 m², 120 L, randament 0,8, modelat ca straturi de apă "
              "(stratificare termică)"],
             ["Vas de presiune", "8 L, constantă de timp 10 s"],
             ["TMV", "limită 48 °C, constantă de timp 3 s"],
             ["Încălzitor pe gaz", "20 kW, temperatură proprie 45 °C, aprindere peste "
              "2,5 L/min, nu pornește dacă intrarea e la mai puțin de 5 °C sub 45 °C, "
              "refuză intrare peste 65 °C"],
             ["Vana cu 3 căi", "cursă 120 s, constantă de timp a amestecului 5 s"],
             ["Senzori", "zgomot 0,05 °C, cuantificare 0,01 °C; debit ± 0,05 L/min"]],
            [4, 9])
    d.p("Încălzitorul solar este împărțit în straturi orizontale de apă: apa caldă se ia de "
        "sus, iar apa rece intră jos, astfel încât după o tragere mare partea de sus rămâne "
        "caldă, iar cea de jos este rece, ca într-un rezervor real. Înainte de un test modelul "
        "„arde ziua”: pornește de la răsărit și calculează fizica până la ora aleasă, ca "
        "temperatura rezervorului să fie rezultatul soarelui, nu o valoare introdusă de mână.")

    # ------------------------------------------------------------ 6. Utilizare
    n.chapter(6)
    d.h1("6. Descrierea modului de utilizare a sistemului proiectat")
    d.p("În funcționare normală sistemul nu cere nicio intervenție: Nodul B alege singur "
        "regimul și ține temperatura. Utilizatorul are două lucruri de făcut: să aleagă "
        "consemnul și să urmărească starea instalației.")
    d.h2("6.1 Instalarea și pornirea")
    d.bullets([
        "Se pornește brokerul Mosquitto pe un calculator din rețeaua locală (configurația "
        "este în `infra/mosquitto.conf`).",
        "În `platformio.ini` se completează SSID-ul și parola rețelei Wi-Fi și adresa "
        "brokerului, apoi se compilează și se încarcă firmware-ul: "
        "`pio run -e nodea -t upload` pentru Nodul A și `pio run -e nodeb -t upload` pentru "
        "Nodul B.",
        "La pornire fiecare nod scrie în monitorul serial (115200 baud) momentul conectării "
        "la broker, iar Nodul B scrie fiecare schimbare de regim.",
    ], numbered=True)
    d.p("În simulare toți acești pași sunt făcuți de un singur script, `./scripts/run-sim.sh`, "
        "care compilează ambele noduri, pornește cele două emulatoare și modelul instalației.")
    d.h2("6.2 Schimbarea consemnului")
    d.p("Consemnul se schimbă publicând o valoare numerică pe topicul `sogal/control/setpoint`, "
        "cu QoS 1 și flag-ul retain, de exemplu cu `mosquitto_pub` sau din orice client MQTT "
        "(MQTT Explorer, aplicații de telefon):")
    d.code("Terminal", 'mosquitto_pub -h <broker> -t sogal/control/setpoint -m 45 -q 1 -r')
    d.p("Nodul B acceptă valori între 30 și 60 °C și le ignoră pe celelalte. Pentru că mesajul "
        "este reținut, după o repornire nodul primește imediat ultimul consemn de la broker.")
    d.h2("6.3 Urmărirea stării")
    d.p("Abonarea la `sogal/#` arată tot ce se întâmplă în sistem: temperaturile de pe "
        "acoperiș, regimul, poziția estimată a vanei, debitul, numărul de senzori defecți și "
        "starea online/offline a fiecărui nod.")
    d.p("În simulare există în plus **camera de control**, o pagină web servită de modelul "
        "instalației ({F}). În partea de sus se vede schema instalației cu temperaturile reale "
        "ale apei, mai jos valorile „adevărate” ale modelului alături de ce raportează nodurile "
        "prin MQTT, iar în partea de jos comenzile operatorului: consemnul, condițiile de mediu "
        "(temperatura aerului, iradierea), robinetul manual, programul de consum al casei și "
        "injectarea defectelor (senzor deconectat sau blocat, vană blocată, gaz care nu se "
        "aprinde).".replace("{F}", "Figura 6.1"))
    shot = results / "senzor_b" / "camera_control_t0600_final.png"
    if shot.exists():
        d.image(shot, n.f(), "Camera de control a simulatorului", width_cm=12)

    # ------------------------------------------------------------ 7. Testare
    n.chapter(7)
    d.h1("7. Testarea funcțională a proiectului (ESP32, emulatorul esp-emu)")
    d.p("Testarea s-a făcut pe trei niveluri: teste unitare ale logicii pe calculator, "
        "compilarea firmware-ului pentru ESP32 și scenarii complete, în care ambele noduri "
        "rulează în emulator legate de modelul instalației și de un broker real.")
    d.h2("7.1 Testele unitare")
    d.p("Modulele `control` și `protocol` se compilează cu GCC pe calculator și se verifică "
        "prin `make test`. Testele verifică tranzițiile automatului (inclusiv timpul minim în "
        "stare și histerezisul), faptul că regulatorul aduce apa la 42 ± 1 °C fără "
        "suprareglaj mai mare de 2 °C pentru apă caldă de 48 °C și de 60 °C, poziționarea "
        "vanei fără debit, protecția la supratemperatură, precum și codarea, decodarea și "
        "trunchierea mesajelor JSON.")
    d.code("make test",
           "./build/test_control\n"
           "hot 48: final 42.30, peak 42.30\n"
           "hot 60: final 42.40, peak 42.40\n"
           "all tests passed\n"
           "./build/test_protocol\n"
           "protocol tests passed")
    d.h2("7.2 Compilarea firmware-ului")
    d.code("pio run -e nodea -e nodeb",
           "nodea: RAM 15.8% (51632 / 327680 B), Flash 75.0% (983417 / 1310720 B)  SUCCESS\n"
           "nodeb: RAM 15.9% (52200 / 327680 B), Flash 76.0% (996149 / 1310720 B)  SUCCESS")
    d.h2("7.3 Scenariile de test")
    d.p("Fiecare scenariu este rulat automat de scriptul `scripts/scenario.py`. Scriptul "
        "pornește un broker Mosquitto propriu, câte un Toxiproxy în fața legăturii fiecărui "
        "nod, cele două emulatoare și modelul instalației, deschide un robinet cu 8 L/min și "
        "execută evenimentele scenariului la momente fixe de timp simulat. În paralel "
        "înregistrează starea reală a instalației la fiecare 0,5 s, toate mesajele MQTT, "
        "monitoarele seriale ale nodurilor și jurnalul brokerului. Simularea pornește la ora "
        "14:00, cu rezervorul solar fierbinte. Cele patru scenarii rulează în paralel, fiecare "
        "într-un spațiu de nume de rețea Linux separat (`unshare`), ca porturile fixe ale "
        "brokerului și ale emulatoarelor să nu se ciocnească.")
    d.p("Fiecare grafic de mai jos are trei părți: sus temperaturile apei (caldă după TMV, "
        "amestecată, la ieșire după gaz, rece și consemnul), la mijloc poziția reală a vanei și "
        "intervalele în care arde gazul, jos regimul raportat de Nodul B. Liniile verticale "
        "roșii marchează evenimentele scenariului.")
    _scenarii(d, n, results)
    d.h2("7.%d Rezultatul testării" % (3 + _scenarii.count + 1))
    _tabel_final(d, n, results)

    # ------------------------------------------------------------ Concluzii
    d.h1("Concluzii")
    d.p("În urma realizării proiectului „%s” am ajuns la următoarele concluzii:" % TEMA)
    d.bullets([
        "Problema legării unui încălzitor solar cu unul instant pe gaz nu este alegerea "
        "sursei, ci dozarea apei solare. Pentru că încălzitorul pe gaz arde doar cât îi "
        "lipsește, o singură vană de amestec comandată corect este suficientă pentru a "
        "folosi soarele cu prioritate și gazul doar ca completare.",
        "Împărțirea comenzii pe două niveluri, un automat lent cu histerezis și timp minim "
        "în stare și un regulator rapid cu precompensare și PI, dă un sistem simplu de "
        "înțeles, de testat și de explicat. Precompensarea din ecuația amestecului face "
        "majoritatea muncii; componenta PI corectează doar câteva procente.",
        "Regula „reglarea locală, rețeaua doar pentru informare” s-a confirmat în teste: la "
        "oprirea brokerului și la tăierea legăturii Nodului A "
        "temperatura apei a rămas în limite sigure, iar sistemul a revenit singur la "
        "funcționarea normală.",
        "Mecanismele MQTT (QoS 1 cu mesaje reținute pentru stare și consemn, QoS 0 pentru "
        "telemetrie, Last Will and Testament pentru detectarea nodurilor dispărute) acoperă "
        "toate nevoile de comunicare ale sistemului fără protocoale suplimentare.",
        "Emularea procesoarelor la nivel de pin, cu un model fizic care răspunde pe I²C și "
        "generează impulsuri, a permis testarea firmware-ului real, fără nicio versiune "
        "„de simulare”, și repetarea exactă a defectelor de senzor și de rețea, lucru greu "
        "de făcut pe o instalație adevărată.",
        "Testele au scos la iveală și o limită a firmware-ului: poziția vanei este doar "
        "estimată din timpul de funcționare al releelor, iar la căderea brokerului estimarea "
        "s-a abătut cu 8 % de la poziția reală. Siguranța nu este afectată, dar estimarea "
        "ar trebui actualizată numai cât releul este pornit și resincronizată la capătul cursei.",
        "Parametrii modelului sunt luați din fișe tehnice și estimări, nu măsurați pe o "
        "instalație reală. O instalare reală ar cere măsurarea întârzierilor termice, "
        "reacordarea regulatorului și lucrări autorizate la partea de gaz; vana termostatică "
        "rămâne obligatorie ca protecție pasivă.",
    ])

    # ------------------------------------------------------------ Bibliografie
    d.h1("Date bibliografice")
    for i, ref in enumerate(BIBLIOGRAFIE, 1):
        d.p("[%d] %s" % (i, ref), first=0, jc="left", after=80)

    # ------------------------------------------------------------ Anexa
    d.h1("Anexa 1. Codul sursă al firmware-ului")
    for rel in COD:
        d.code("firmware/" + rel, (fw / rel).read_text(encoding="utf8"))


COD = [
    "lib/board/board.h",
    "lib/control/control.h",
    "lib/control/control.c",
    "lib/protocol/protocol.h",
    "lib/protocol/protocol.c",
    "lib/sensors/sensors.h",
    "lib/sensors/sensors.cpp",
    "lib/actuators/actuators.h",
    "lib/actuators/actuators.cpp",
    "src/node_a/main.cpp",
    "src/node_b/main.cpp",
]

BIBLIOGRAFIE = [
    "Espressif Systems. ESP32 Series Datasheet. https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf",
    "Espressif Systems. ESP32-DevKitC V4 Getting Started Guide. https://docs.espressif.com/projects/esp-idf/en/stable/esp32/hw-reference/esp32/get-started-devkitc.html",
    "Espressif Systems. esp-emulator (esp-emu). https://github.com/espressif/esp-emulator",
    "Texas Instruments. TMP117 High-Accuracy, Low-Power, Digital Temperature Sensor. https://www.ti.com/product/TMP117",
    "OASIS. MQTT Version 3.1.1. OASIS Standard, 2014. https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/mqtt-v3.1.1.html",
    "Eclipse Foundation. Eclipse Mosquitto, documentație. https://mosquitto.org/documentation/",
    "J. Gaehwiler. arduino-mqtt (biblioteca MQTT pentru Arduino). https://github.com/256dpi/arduino-mqtt",
    "PlatformIO Labs. PlatformIO Documentation. https://docs.platformio.org/",
    "ESBE. Seria ARA600, servomotoare pentru vane rotative. https://esbe.eu/",
    "Caleffi. Seria 2521, vană termostatică de amestec pentru instalații solare, instrucțiuni de montaj. https://s3.amazonaws.com/s3.supplyhouse.com/product_files/Caleffi-R29326-Install-Instructions.pdf",
    "Shopify. Toxiproxy, proxy TCP pentru simularea condițiilor de rețea. https://github.com/Shopify/toxiproxy",
    "Terrastruct. D2, limbaj declarativ pentru diagrame. https://d2lang.com/",
    "Fritzing. Fritzing, programul de proiectare electronică. https://fritzing.org/",
    "K. J. Åström, T. Hägglund. PID Controllers: Theory, Design, and Tuning, ed. 2. ISA, 1995.",
]


# ------------------------------------------------------------ scenarii

VERDICT = {
    "baseline": "trecut",
    "nod_a": "trecut",
    "senzor_b": "trecut",
    "broker": "trecut",
}

OBSERVATII = {
    "baseline": [
        "Nodul B trece în TRIM la 120 s și în BLEND la 240 s, adică imediat ce expiră "
        "timpii minimi în stare. Vana pornește din poziția estimată de 100 %, coboară spre "
        "apă rece în GAS_ONLY, apoi în TRIM se deschide din nou spre solar.",
        "Pe la 210 s apa amestecată atinge consemnul și încălzitorul pe gaz se stinge: "
        "TMV-ul limitează apa solară la 48 °C, peste consemn, deci gazul nu mai are ce "
        "completa. Până la sfârșitul testului gazul nu s-a mai aprins.",
        "În BLEND T_amestec rămâne la 42,06 °C, în interiorul zonei moarte de ±0,5 °C, iar "
        "vana stă nemișcată la 80 %. Eroarea medie în BLEND este 0,06 °C.",
        "La 480 s consemnul de 45 °C ajunge la Nodul B prin MQTT; vana se deschide în circa "
        "12 s până la 90 %, T_amestec urcă cel mult la 45,2 °C (503 s) și se stabilizează la "
        "45,03 °C. Măsurată separat după salt (cu 60 s de stabilizare), eroarea medie este "
        "0,03 °C.",
    ],
    "broker": [
        "Brokerul se oprește la 360 s. Ultimul mesaj al Nodului A ajunsese la 356 s, așa că "
        "Nodul B trece din BLEND în GAS_ONLY la 390 s: 30 s fără date proaspete, plus cel "
        "mult 5 s până la următoarea evaluare a regimului.",
        "Până la trecerea în GAS_ONLY reglarea continuă normal, fără broker: T_amestec "
        "rămâne la 42,3 °C. După trecere vana se închide spre apă rece, iar gazul preia "
        "încălzirea (aprins la 405 s); T_ieșire maximă pe tot testul a fost 45,0 °C.",
        "Monitorul serial al Nodului B arată încercările de reconectare la 363, 367, 372, "
        "379, 390, 409, 442 și 475 s: pauzele cresc exponențial până la limita de 30 s, la "
        "care se adaugă cele 3 s cât așteaptă fiecare încercare. Brokerul repornește la "
        "480 s; Nodul A se reconectează la 488 s, iar Nodul B la 505 s, la următoarea "
        "încercare programată.",
        "Pe graficul poziției vanei se văd opriri scurte în timpul închiderii (la circa "
        "409, 442 și 475 s): cât timp așteaptă o conectare blocantă, Nodul B oprește "
        "intenționat releele.",
        "Aceste opriri scot la iveală o limită reală: estimarea poziției vanei a continuat "
        "să scadă și cât timp releele erau oprite, așa că nodul a considerat vana închisă "
        "complet, deși ea s-a oprit la 8 % (circa 9 s de opriri, la 0,83 %/s). Abaterea nu "
        "afectează siguranța, dar arată că poziția este doar estimată. Remedierea: estimarea "
        "să fie actualizată numai cât releul este efectiv pornit, iar la o comandă spre "
        "capătul cursei releul să rămână pornit încă o cursă completă, ca estimarea să se "
        "resincronizeze.",
        "După reconectare telemetria Nodului A ajunge din nou la Nodul B, iar la 562 s, după "
        "60 s cu date proaspete, sistemul revine în TRIM și vana se deschide din nou spre solar.",
        "Prețul acestei strategii prudente este că, pe durata căderii brokerului, apa a "
        "fost încălzită cu gaz deși rezervorul solar era fierbinte.",
    ],
    "nod_a": [
        "În momentul tăierii (360 s) brokerul publică mesajul de testament al Nodului A, "
        "`online: false` pe `sogal/solar/status`, deci operatorul vede imediat că nodul "
        "de pe acoperiș a dispărut, fără să aștepte vreun timeout al aplicației.",
        "Ultimele date ale Nodului A sunt de la 358 s; Nodul B trece din BLEND în GAS_ONLY "
        "la 390 s (30 s fără date proaspete plus evaluarea la 5 s), iar gazul preia "
        "încălzirea de la 404 s: la robinet apa rămâne la 45 °C.",
        "Spre deosebire de căderea brokerului, Nodul B rămâne conectat tot timpul, deci "
        "releele nu sunt oprite de încercări de reconectare: vana ajunge la capătul rece "
        "(1 %) pe la 485 s.",
        "La 480 s legătura este refăcută. Nodul A, aflat în pauza dintre două încercări, se "
        "reconectează la următoarea încercare programată, iar telemetria reîncepe la 500 s. "
        "După 60 s cu date proaspete, la 560 s, Nodul B revine în TRIM, iar T_amestec urcă "
        "din nou spre consemn fără depășire.",
        "Pe tot testul T_ieșire maximă a fost 45,0 °C, iar comanda releelor s-a schimbat de "
        "12 ori, cât în celelalte teste.",
    ],
    "senzor_b": [
        "În aceeași secundă în care senzorul de amestec dispare (360 s), Nodul B trece din "
        "BLEND în FAULT, fără să aștepte evaluarea de 5 s a regimului, iar vana începe să se "
        "închidă spre apă rece.",
        "Când apa amestecată se răcește, încălzitorul pe gaz se aprinde (circa 375 s), așa "
        "că la robinet apa rămâne la 45 °C. T_ieșire maximă pe tot testul a fost 45,0 °C: "
        "defectul nu a produs nicio creștere a temperaturii.",
        "Senzorul revine la 420 s, iar Nodul B iese din FAULT la 480 s, după exact 60 s "
        "fără defect, în GAS_ONLY. La 600 s, după timpul minim de 120 s în stare, trece din "
        "nou în TRIM.",
    ],
}

SCENARII = [
    ("baseline", "Funcționare normală și schimbarea consemnului",
     "Scenariul de referință: robinetul este deschis tot timpul, iar la 480 s operatorul "
     "schimbă consemnul de la 42 °C la 45 °C prin MQTT. Se verifică trecerea prin regimuri "
     "GAS_ONLY → TRIM → BLEND, precizia reglării în BLEND și reacția la noul consemn."),
    ("broker", "Brokerul MQTT oprit și repornit",
     "La 360 s brokerul este oprit, iar la 480 s este pornit din nou. Nodul B pierde datele "
     "de la Nodul A, deci după 30 s trebuie să treacă în GAS_ONLY; reglarea locală continuă, "
     "iar după repornirea brokerului nodurile se reconectează singure."),
    ("nod_a", "Legătura Nodului A întreruptă",
     "La 360 s legătura Nodului A cu brokerul este tăiată prin Toxiproxy, ca la o cădere a "
     "Wi-Fi-ului de pe acoperiș, iar la 480 s este refăcută. Se verifică mesajul de testament "
     "(LWT) și trecerea Nodului B în GAS_ONLY după 30 s fără date."),
    ("senzor_b", "Senzorul T_amestec al Nodului B deconectat",
     "La 360 s senzorul de amestec al Nodului B este deconectat de pe magistrala I²C, iar la "
     "420 s este reconectat. Nodul B trebuie să treacă imediat în FAULT, să ducă vana pe apă "
     "rece și să revină în GAS_ONLY după 60 s fără defect."),
]


def _rezumat(path: Path):
    """Secțiunile din rezumat.md: {titlu: [linii]}."""
    sec, cur = {}, None
    for line in path.read_text(encoding="utf8").splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            sec[cur] = []
        elif cur and line.strip():
            sec[cur].append(line.strip())
    return sec


def _md_table(lines):
    rows = [[c.strip() for c in l.strip("|").split("|")] for l in lines if l.startswith("|")]
    rows = [r for r in rows if not all(re.fullmatch(r"-+", c) for c in r)]
    return rows[0], rows[1:]


def _scenarii(d, n, results: Path):
    _scenarii.count = 0
    _scenarii.done = []
    for key, title, text in SCENARII:
        folder = results / key
        rez = folder / "rezumat.md"
        if not rez.exists():
            continue
        _scenarii.count += 1
        d.h2("7.%d %s" % (3 + _scenarii.count, title))
        d.p(text)
        sec = _rezumat(rez)
        if (folder / "grafic.png").exists():
            d.image(folder / "grafic.png", n.f(), "Scenariul „%s”" % title)
        for name, lines in sec.items():
            if any(l.startswith("|") for l in lines):
                head, rows = _md_table(lines)
                d.table(n.t(), "%s: %s" % (title, name[0].lower() + name[1:]), head, rows,
                        [1] * len(head) if len(head) != 3 else [1, 1.4, 3])
            else:
                items = [l[2:] for l in lines if l.startswith("- ")]
                if items:
                    d.p("**%s:**" % name, first=0, after=60)
                    d.bullets(items)
        if key in OBSERVATII:
            d.p("**Observații:**", first=0, after=60)
            d.bullets(OBSERVATII[key])
        _scenarii.done.append((key, title, sec))


_scenarii.count = 0
_scenarii.done = []


def _tabel_final(d, n, results: Path):
    rows = [["Teste unitare (control, protocol)", "toate testele trec", "trecut"],
            ["Compilare nodea, nodeb", "fără erori și avertismente", "trecut"]]
    for key, title, sec in _scenarii.done:
        rows.append([title, _asteptat(key), VERDICT.get(key, "vezi 7.%d" % (4 + [k for k, *_ in _scenarii.done].index(key)))])
    d.table(n.t(), "Testarea funcțională", ["Test", "Comportament așteptat", "Rezultat"],
            rows, [4.5, 6.5, 2])
    if len(_scenarii.done) < len(SCENARII):
        lipsa = [t for k, t, _ in SCENARII if k not in [x[0] for x in _scenarii.done]]
        d.p("Scenarii fără rezultate la data generării raportului: %s." % "; ".join(lipsa))


def _asteptat(key):
    return {
        "baseline": "GAS_ONLY → TRIM → BLEND; T_amestec la consemn ±1 °C; urmează noul consemn",
        "broker": "GAS_ONLY după 30 s fără date; reconectare automată",
        "nod_a": "LWT publicat; GAS_ONLY după 30 s; revenire după refacerea legăturii",
        "senzor_b": "FAULT imediat, vana pe rece; GAS_ONLY după 60 s fără defect",
    }[key]
