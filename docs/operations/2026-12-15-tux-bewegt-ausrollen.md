# Ausroll-Schritte: Tux hüpft und zeigt (cc/tux-bewegt), 15.12.2026

Zweig: vibemind-os `cc/tux-bewegt`. Der feste Stand für `spaces/marketing` ist **49891ae4**, abgezweigt von `bb6b46c9`.
Die Koordination hat den Stand ganz durchgesehen: Feinschliff, Feld `bilder` und Bewegung A, auf dunklem und hellem Grund.
Diese Datei kommt als eigener Commit dazu und ändert nichts unter `spaces/marketing`.

Ausgeführt ist nichts. Jeden Schritt fragt die Koordination beim Betreiber einzeln an.

## 1. Auf welchen Stand Tux gehört

- **Keine gemeinsame Datei.** Seit `bb6b46c9` berührt weder Block 1 (`ac38b227`) noch Block 2 (`82a9618a`) eine der sechs Tux-Dateien. Geprüft mit `git diff --stat bb6b46c9 ac38b227|82a9618a -- <Tux-Dateien>`, beide Ausgaben leer.
- **Reihenfolge ist frei.** Tux kann vor Block 2 oder danach kommen.
  - **T1, Tux allein jetzt:** auf den laufenden PC-Stand `cca2991d`. Das kostet einen eigenen Neustart des Arbeiters.
  - **T2, Tux zusammen mit Schritt C von Block 2:** zwei Patches, ein Neustart.
  - In beiden Fällen gilt: Der Tux-Patch muss direkt vor dem Anwenden noch einmal gegen den dann laufenden HEAD geprüft werden (Schritt 0).
- **Weder neu aufsetzen noch mergen.** Am PC wird wie bei Block 1 ein Patch angewendet, nicht gemergt. Ein Rebase des Zweigs ist dafür unnötig. Probe-Merge von `49891ae4` in `82a9618a` (Wegwerf-Arbeitsbaum): kein Konflikt, Tests siehe Abschnitt 6.
- **`git apply --check --3way` gegen `cca2991d`:** sauber. Geprüft mit einem eigenen Index, ohne den Betriebs-Checkout zu berühren:
  ```
  GIT_INDEX_FILE=<tmp> git read-tree cca2991d
  GIT_INDEX_FILE=<tmp> git apply --cached --check --3way -v tux.patch   -> alle drei Code-Dateien "cleanly"
  ```
  Gegen `82a9618a` ebenso sauber, sogar ohne `--3way`.

## 2. Welche Dateien der Patch am PC berührt

Patch: `git diff --binary bb6b46c9 49891ae4 -- spaces/marketing`, 879 Zeilen,
sha256 `ae1713d773bef03bf8cca5549fe542340ddc97a5125fa9c2fe70e36ac51ebd21`.

| Datei | Art |
|---|---|
| `spaces/marketing/claw/video_slides.py` | Code: Themenzeile, Schild, Zahl-Marker, Feld `bilder`, Figurbewegung |
| `spaces/marketing/video_werkbank/vorlagen/erklaer.css` | Vorlage: Spiegeln, Aufleuchten, Bildkarte, Schild in v2 |
| `spaces/marketing/video_werkbank/vorlagen/stil.css` | Vorlage: Zahl-Marker |
| `spaces/marketing/claw/tests/test_video_erklaer.py` | Test (Wurzelklasse `layout-vN`) |
| `spaces/marketing/claw/tests/test_video_feinschliff.py` | Test, neu |
| `spaces/marketing/claw/tests/test_video_figur_bewegung.py` | Test, neu |

**Keine davon liegt im Patch von Block 2.** Block 2 berührt die Datenbank (116), `api/werkbank.py`, `workers/werkbank_arbeiter.py`, `workers/video_stimme.py`, `workers/werkbank_api.py`, die Oberfläche und deren Tests.
Auch das Startskript `marketing-dienste-starten.ps1` und die Betriebs-Abweichungen im PC-Checkout fasst Tux nicht an.

## 3. Mini-PC

**Der Mini-PC braucht nichts von Tux.**
- Die Marketing-API dort holt aus `video_slides` nur `VORLAGEN` (`api/werkbank.py:29`), und die ist unverändert.
- Ihre eigene Prüfung `_bild_pruefen` sieht nur auf `vorlage`.
- Gerendert wird nur am PC, im Werkbank-Arbeiter über `workers/video_rendern.py`.
- Die Sperre am Mini-PC (kein Wechsel auf master, kein Vorspulen) bleibt davon unberührt.

## 4. Schritte am PC

Der PC-Betrieb liegt in `C:\Users\User\Desktop\Vibemind_V1\vibemind-os` mit losgelöstem HEAD. Fremde Änderungen außerhalb von `spaces/marketing` nicht anfassen.
Die Objekte von `cc/tux-bewegt` liegen schon im selben Repo, weil der Arbeitsbaum `wt-tux-bewegt` zu diesem Repo gehört.

Die sechs Pfade, im Folgenden `$TUX`:
```
$TUX = 'spaces/marketing/claw/video_slides.py','spaces/marketing/video_werkbank/vorlagen/erklaer.css',
       'spaces/marketing/video_werkbank/vorlagen/stil.css','spaces/marketing/claw/tests/test_video_erklaer.py',
       'spaces/marketing/claw/tests/test_video_feinschliff.py','spaces/marketing/claw/tests/test_video_figur_bewegung.py'
```

### Schritt 0: Vorab-Prüfung (nur lesen)

- `git -C <PC-Betrieb> rev-parse --short HEAD`: Bei T1 ist das `cca2991d`. Bei T2 ist es der Betriebs-Commit von Block 2, der neu ist; dann alle folgenden Prüfungen gegen diesen HEAD.
- `git -C <PC-Betrieb> status --short -- $TUX` ist leer, die sechs Dateien sind also unverändert.
- `git -C <PC-Betrieb> diff --cached --quiet` endet mit 0, es ist also nichts vorgemerkt. Sonst würde der Commit fremde Änderungen mitnehmen.
- `git -C <PC-Betrieb> diff --stat bb6b46c9 HEAD -- $TUX` ist leer, die Ausgangsdateien sind also gleich `bb6b46c9`.
- Es läuft kein Werk. Der Arbeiter meldet auf `/healthz` (Port 8155) „wartet“, keine Szene steht in `wird_erzeugt`, kein offener Video-Auftrag liegt in der Werkbank. Sonst warten.
- **Erfolg:** alle fünf Punkte erfüllt.
- **Sonst:** stoppen und der Koordination melden.

### Schritt 1: Patch einspielen und als Betriebs-Commit festhalten

```
git -C <Arbeitsbaum> diff --binary bb6b46c9 49891ae4 -- spaces/marketing > <scratchpad>\tux.patch
(Get-FileHash <scratchpad>\tux.patch -Algorithm SHA256).Hash   # muss ae1713d7...bd21 sein
git -C <PC-Betrieb> apply --check --3way <scratchpad>\tux.patch
git -C <PC-Betrieb> apply --3way <scratchpad>\tux.patch
git -C <PC-Betrieb> add -- $TUX
git -C <PC-Betrieb> commit -m "chore(betrieb): spaces/marketing Tux bewegt (cc/tux-bewegt 49891ae4)"
```
Nur die sechs Pfade stagen, nicht `spaces/marketing` als Ganzes.

**Erfolg:**
- `git -C <PC-Betrieb> show --stat --format= HEAD` nennt genau die sechs Dateien.
- `git -C <PC-Betrieb> diff 49891ae4 HEAD -- $TUX` ist leer.
- Im Betriebs-Checkout lesend testen, ohne Dienste und ohne Modell:
  ```
  C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe -m pytest spaces/marketing/claw/tests/test_video_figur_bewegung.py spaces/marketing/claw/tests/test_video_feinschliff.py spaces/marketing/claw/tests/test_video_erklaer.py spaces/marketing/claw/tests/test_video_slides.py -q -p no:cacheprovider --basetemp=<C:-Scratchpad>
  ```
  Erwartet: alles grün, auf 49891ae4 sind es 152.

**Wirkung bis zum Neustart: keine.** Der laufende Arbeiter hat `video_slides` und die Vorlagen schon geladen. `_baustein` hält die CSS-Dateien im `lru_cache`, also gibt es keinen Mischstand von altem Code mit neuem CSS.

**Zurück, falls der Test rot ist:**
```
git -C <PC-Betrieb> revert --no-edit HEAD
```
Danach gilt wieder der Ausgangsstand. Einen Neustart braucht es nicht, weil der Arbeiter noch den alten Stand hat.

### Schritt 2: Arbeiter neu starten (eigenes Ja)

- **Vorher:** Schritt 0, Punkt „kein Werk läuft“, noch einmal prüfen.
- **Bei T2** fällt dieser Schritt mit Schritt C von Block 2 zusammen: ein einziger Neustart, nachdem beide Commits stehen.
- **Befehle**, wie bei Block 1:
  ```
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*spaces.marketing.workers.werkbank_arbeiter*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  & 'C:\Users\User\Desktop\Vibemind_V1\vibemind-os\spaces\marketing\claw\scripts\marketing-dienste-starten.ps1' -Nur marketing_werkbank_arbeiter
  ```
  Der Filter auf `python.exe` ist Pflicht, sonst trifft das Muster auch die eigene Shell.
- **Erfolg:**
  - Genau ein Prozess-Paar des Arbeiters läuft (Zählung mit psutil oder CIM).
  - `/healthz` auf 8155 meldet „wartet“.
  - `logs\marketing\marketing_werkbank_arbeiter.err.log` ist ohne neuen Fehler.
  - `WERKBANK_ELEVENLABS_TAG` ist am Prozess weiter gesetzt. Nur prüfen, ob er gesetzt ist; das Startskript ändert sich nicht.
- **Zurück:** Die Rücknahme ist ein Betriebs-Commit, kein Zurücksetzen.
  ```
  git -C <PC-Betrieb> revert --no-edit <Tux-Betriebs-Commit>
  ```
  Danach den Arbeiter genauso neu starten.
  - **Bei T2:** nur den Tux-Commit zurücknehmen. Block 2 bleibt, weil sich die Dateien nicht überschneiden.

### Schritt 3: Prüfung danach

- **Ohne bezahlten Aufruf:** Der nächste neue Video-Auftrag des Betreibers zeigt die Bewegung. Ein Probe-Video eigens dafür wäre ein Abo- und ElevenLabs-Lauf und braucht ein eigenes Ja.
- **Mit einem bezahlten Aufruf:** „Nur Ton neu“ an einer Szene. Das kostet einen ElevenLabs-Aufruf und einen Platz der Tagesgrenze und braucht ein eigenes Ja. Die Szene wird neu gerendert: Tux hüpft, und die Themenzeile ist an der Wortgrenze gekürzt.
- **Erwartet im Bild:**
  - Tux ist gespiegelt, der Stock zeigt zum Text.
  - Bei jeder neuen Folie und jedem neuen Punkt springt er, landet und neigt sich.
  - Der Mund läuft weiter.
  - Der Strich des neuen Punkts leuchtet kurz auf, ohne Text zu überdecken.
  - Mit großer Figur läuft nichts über das Namensschild.

## 5. Bekannte Wirkungen und offene Punkte

- **Gemischtes Video nach „Nur Ton neu“:** An einem Video, das vor dem Ausrollen fertig war, wird nur die eine Szene neu gerendert. Diese Szene zeigt dann Tux in Bewegung und die neue Themenzeile, die übrigen Szenen den alten Stand. Ein ganz neuer Durchlauf ist einheitlich.
- **Feld `bilder` wirkt im echten Video noch nicht.**
  - Der Arbeiter und `video_texte` erzeugen das Feld nicht, und niemand kopiert Bilddateien neben die Szene.
  - Die Bildkarten erscheinen also erst nach der Verdrahtung. Sie gehört nicht zu Tux; die Koordination hat dem Betreiber dafür eine eigene Sitzung vorgeschlagen.
  - **Offen beim Betreiber:** Seine Antwort zur Bildquelle lautet wörtlich „Aus den Videocutter Laura. video space“. Dazu: „und falls eine scene animiert werden muss dann video gen mit higgsfield“. Was genau aus Laura kommt, klärt diese Sitzung mit ihm. Jede Higgsfield-Bestellung nur mit seinem eigenen Ja und genanntem Preis.
- **Restrisiko Bildnamen vom Modell:** Das Textmodell kennt das Feld nicht (`video_texte` ist unverändert). Schriebe es trotzdem ein `bilder`, gilt:
  - Ein ungültiger Wert ist ein Prüffehler; der Arbeiter verwirft den Plan wie bei jedem anderen Feldfehler.
  - Ein gültiger Dateiname ohne Datei ergibt ein leeres Bild mit `alt=""`.
  - Vorher wurden unbekannte Felder still übergangen.
- **Ohne Erklär-Rahmen ändert sich am Bild nichts.**
  - Ausnahme ist der Zahl-Marker: Bei hellem Grund und sehr hellem Akzent wird die große Zahl dunkel mit Leuchtmarker gesetzt, mit und ohne Rahmen.
  - Das Aufleuchten des Punkts gehört zum Erklär-Rahmen; die Koordination hat es auch ohne Figur angenommen.
- **Nicht im Bild geprüft:**
  - Layouts v1 und v2 mit Bewegung
  - Folie „Ausgänge“ mit Bewegung
  - sehr helle Akzente mit großer Figur

## 6. Tests

- Auf `49891ae4` (Zweig allein): `claw/tests -k "video or stil or slide"` 601 grün.
- Ganzer Marketing-Bereich (`claw/tests`, `workers/tests`, `tests`, ohne Datenbank-Tests gegen Postgres), je in einem Wegwerf-Arbeitsbaum:
  - `82a9618a` ohne Tux: 8027 grün, 4 rot, 92 übersprungen.
  - Probe-Merge `82a9618a` + `49891ae4`: 8104 grün, 4 rot, 92 übersprungen.
  - Die 4 roten sind in beiden Läufen dieselben: `test_abschnitte.py`, `test_formular_entwurf.py`, `test_gestaltung_pruefen.py`, `test_cockpit_contract.py`.
  - Keine davon berührt Tux; durch Tux wird kein Test rot. Die 77 zusätzlichen Tests sind die Tux-Tests.

## 7. Nachtrag: ausgerollt am PC, 15.12.2026 19:13 (Variante T2)

Ausgeführt von der Koordination unter dem Claim `cc-koordination-stimmwahl-c-tux` (19:06 bis 19:14).
Ja des Betreibers 19:05, wörtlich: „Ja, mit Tux“.

- **Block 2 zuerst:** Betriebs-Commit `8d22782f` auf `cca2991d`.
- **Schritt 0** gegen `8d22782f`: Die sechs Dateien sind sauber, nichts ist vorgemerkt, alles ist gleich `bb6b46c9`.
- **Schritt 1, 19:09:**
  - Patch mit sha256 `ae1713d7…bd21`; `git apply --check --3way` endet mit 0 und spielt ohne Konflikt ein, nur die sechs Pfade sind vorgemerkt.
  - Betriebs-Commit **`d6711ded`** (Eltern `8d22782f`) mit genau sechs Dateien; `diff 49891ae4 HEAD -- $TUX` ist leer.
  - Tests: 152 grün in den vier Testdateien, gemeinsamer Lauf mit Block 2 1522 grün.
- **Schritt 2:** ein Neustart für Block 2 und Tux zusammen.
  - 19:12:41 altes Paar per PID über psutil beendet.
  - 19:12:52 neues Paar 45696/56596.
  - `/healthz` meldet „wartet“, das Fehler-Log ist leer, `WERKBANK_ELEVENLABS_TAG` ist gesetzt.
  - **Korrektur zu Abschnitt 4:** Der `Get-CimInstance`-Befehl aus Schritt 2 geht an diesem PC nicht. Beendet wird per PID über psutil, gefiltert auf die Kommandozeile mit `spaces.marketing.workers.werkbank_arbeiter`.
- **Schritt 3 nicht ausgeführt:** Kein Bild aus dem echten Arbeiter ist angesehen. Ein Probe-Video oder „Nur Ton neu“ ist ein bezahlter Aufruf und braucht ein eigenes Ja des Betreibers.
- **Zurück nur für Tux:** im PC-Betrieb `git revert --no-edit d6711ded`, dann den Arbeiter neu starten. Block 2 (`8d22782f`) bleibt davon unberührt.
- **Weiter offen:** Zusammenführen von `cc/tux-bewegt` in die Integrationslinie (nicht beauftragt), Bildquelle und Verdrahtung der aufploppenden Bilder (eigene Sitzung).
