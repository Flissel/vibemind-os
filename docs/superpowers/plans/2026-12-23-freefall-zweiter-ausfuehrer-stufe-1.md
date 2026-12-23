# Freefall als zweiter Ausführer, Stufe 1: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Leitstelle kann eine Desktop-Aufgabe an das fremde Programm Freefall geben, mitlesen, anhalten und das Ergebnis ehrlich ins Aufgabenbuch tragen.

**Architecture:** Am PC läuft ein kleiner Starter-Dienst (`spaces/desktop/starter`), nur an 127.0.0.1. Er startet `freefall-windows` je Aufgabe, überwacht und beendet es und wertet die Ausgabe aus. Im Gehirn hängt ein Anschluss (`core/desktop_freefall.py`) als `verbindung` am vorhandenen `ZweiterAusfuehrer`; Leitstelle, Fahrt, Nachwache und Bericht bleiben, wie sie sind.

**Tech Stack:** Python 3 Standardbibliothek (http.server, subprocess, ctypes, urllib), pytest. Kein neues Paket.

**Spec:** `docs/superpowers/specs/2026-12-23-freefall-zweiter-ausfuehrer-design.md` (abgenommen, bindend; F1 bis F29). Diese Datei baut nur ihre Stufe 1.

## Global Constraints

- Öffentliches Repo: keine Namen von Personen, Kunden oder Rechnern, keine Adressen außer 127.0.0.1; „Betreiber“ statt Name.
- Kein Test ruft ein Modell, startet Freefall, öffnet ein Mikrofon, startet eine echte App oder klickt. Tests fahren gegen ein Stellvertreter-Programm (Python-Skript im Testordner).
- Vom fremden Quelltext wird nichts kopiert, gebaut oder ausgeführt.
- Ports: Starter `8183`, Gehirn von Freefall `8184`; nie `8765` oder `8766`. `vibemind.config.json`, Budget und Startlisten werden nicht geändert, nur in der README genannt.
- Ohne die neuen Umgebungsvariablen verhält sich alles wie bisher. Die vorhandenen Tests des Platzhalters bleiben gültig und unverändert.
- Fremder Text (Ausgabe, Fehlerausgabe, Fenstertitel) steht nie im Log, ist gekürzt (Ergebnis höchstens 500 Zeichen) und von Steuerzeichen befreit. Der Auftragssatz steht nie im Log. Ein Satz in der Ausgabe macht eine Aufgabe nie zum Erfolg.
- Der Starter fährt höchstens eine Aufgabe zugleich und beendet nur Prozesse, die er selbst gestartet hat.
- `beendet` meldet der Starter erst, wenn der Prozess samt Kindprozessen weg ist UND Port 8184 frei ist.
- Trockenlauf ist die Vorgabe: Nur ein klares `trocken = false` im Aufgabenbuch führt zu `--mode background`.
- Moduskopf, Kommentare, Namen und Texte auf Deutsch im Stil der Nachbardateien; keine Netzadresse `localhost` in eigenen Aufrufen, sondern `127.0.0.1`.

## Festlegungen des Plans

Form: was – warum – was es kostet, wenn falsch.

- **P1** Neuer Ordner `spaces/desktop/starter`, Start mit `python -m spaces.desktop.starter` – gleicher Aufbau wie der Sprachdienst – Umbenennen.
- **P2** Der Schlüssel (`VIBEMIND_SPRACHE_SCHLUESSEL(_FILE)`) geht nie über die Leitung. Jeder Aufruf trägt ein HMAC-Zeichen mit eigenem Vorsatz `starter-v1` über Zeit, Methode, Weg und Körper – so gilt kein Zeichen des Sprachdienstes hier und umgekehrt – eine Zeile in beiden Seiten.
- **P3** Drei Wege wie in F1: `POST /lauf`, `GET /stand`, `POST /stopp`. `GET /stand` trägt auch die Bereitschaft – kein vierter Weg nötig – einen Weg ergänzen.
- **P4** Der Aufrufer vergibt die Kennung des Laufs. `/stopp` nennt sie, und eine angehaltene Kennung startet danach nie mehr – sonst träfe ein verspäteter Stopp den nächsten Lauf, und ein verlorener Start liefe unbemerkt an – ohne sie bliebe die Lücke aus der Schlussprüfung.
- **P5** Das Programm läuft in einem Windows-Job mit „Ende beim Schließen“. Stirbt der Starter, sterben Client und Gehirn mit – F17 „samt Kindprozessen“ – ohne Job bliebe ein Rest, den dann `bereit` meldet.
- **P6** Lebenszeichen: Fragt 30 s lang niemand nach dem Stand, beendet der Starter seinen eigenen Lauf. Dazu sieht er selbst nach der Datei `STOP` – Anti-Ziel „läuft still weiter“, auch wenn das Gehirn stirbt; fremde Prozesse beendet er weiterhin nie – bei langem Stocken des Gehirns endet ein Lauf zu früh.
- **P7** Tabelle der Ziel-Apps zweigeteilt: Das Gehirn kennt Wörter → Schlüssel, der Starter Schlüssel → Programm. Der Starter nimmt nur Schlüssel an, nie Programmnamen – ein Aufrufer kann so keine beliebige App wählen – eine App steht an zwei Stellen; ein Test hält beide gleich.
- **P8** Schlüssel: `textverarbeitung` (`winword`), `tabellenkalkulation` (`excel`), `editor` (`notepad`) – so heißen die ausführbaren Dateien der drei Apps der Spec am häufigsten – andere Programme sind je eine Zeile.
- **P9** Die Tabelle steht nicht in `app_start.PROGRAMME`, sondern im Starter, der `app_start.starten` benutzt – `PROGRAMME` ist zugleich die Auswahl des vorhandenen Werkzeugs und würde sich sonst erweitern – keine.
- **P10** Im Trockenlauf startet der Starter keine App. Ist sie zu, endet die Aufgabe mit `ziel_app_nicht_offen` – Trockenlauf fasst nichts an – der Betreiber muss sie vorher öffnen.
- **P11** Hat die Ziel-App irgendein gesperrtes Fenster (Sperrliste in `blick`), startet nichts (`fenster_gesperrt`) – Freefall bindet den ganzen Prozess, nicht ein Fenster – ein harmloser Titel mit „Passwort“ blockiert die App, bis das Fenster zu ist.
- **P12** Die Umgebung des Programms ist eine Erlaubnisliste plus unsere Werte; Arbeitsordner ist ein eigener leerer Ordner – sonst erbte das fremde Gehirn API-Schlüssel und eine `freefall.toml` – ein fehlender Name verhindert den Start und fällt in Stufe 0 auf.
- **P13** Planungsrunden: Vorgabe 10 – 6 ist für Büroaufgaben knapp, 10 lässt bei 150 Aufrufen am Tag mindestens 15 Aufgaben zu – ein Schalter.
- **P14** `--seconds` = Zeitgrenze des Gehirns (480) − 60 (Start des fremden Gehirns) − 20 (Abstand) − schon verbrauchte Zeit, mindestens 30 – so gibt der Client vor unserem Wächter auf – zwei Konstanten.
- **P15** Das Ergebnis ist die letzte Zeile `say:`; Schritte sind die Zeilen `<kennung> ok=…` – sonst zählte der Bericht Lebenszeichen als Schritte – nur Anzeige.
- **P16** `ziel_app_*`, `zweiter_*` (neu) und `fenster_gesperrt` sind im Vergleich ohne Wert; `keine_ziel_app` und `braucht_bestaetigung` sind Niederlagen (F26).
- **P17** Zur Kenntnis: Der Client nennt in seiner Fehlerausgabe die Titel ALLER sichtbaren Fenster, wenn er die App nicht findet. Verwendet wird darum nur die erste Zeile nach `error:`; der Rest wird verworfen.

## Review Focus

1. Der Starter stirbt oder wird neu gestartet, während ein Lauf fährt: Client und Kind sind weg, die Aufgabe endet mit Grund, der nächste Auftrag startet wieder. (Task 2, 7)
2. Die Antwort auf `POST /lauf` geht verloren: Der Lauf wird gefunden oder sicher verhindert, nie doppelt gestartet. (Task 6)
3. Riesige oder endlose Ausgabe ohne Zeilenende, falsche Kodierung: kein Hängen, kein Speicherwachstum, die Merkmale am Ende werden trotzdem gesehen. (Task 2)
4. Ausgabe, die Erfolg oder Stopp vortäuscht (`say:` mit eingebetteten Zeilen): kann eine Aufgabe nur abwerten, nie zum Erfolg machen. (Task 1)
5. Der Betreiber hat mehrere Fenster der Ziel-App offen, eines davon gesperrt oder alle minimiert: kein Zugriff bzw. klarer Grund. (Task 3)

## Dateien

| Datei | Aufgabe |
|---|---|
| `spaces/desktop/starter/__init__.py`, `__main__.py` | Paket, Aufruf |
| `spaces/desktop/starter/einstellungen.py` | Umgebung lesen und prüfen |
| `spaces/desktop/starter/auswertung.py` | Ausgabezeilen und Endwert → Zustand, Grund, Text (rein) |
| `spaces/desktop/starter/prozess.py` | Aufruf, Umgebung, Job, Lesen, Beenden, Port |
| `spaces/desktop/starter/zielapp.py` | Schlüssel → Programm, Fenster, Start |
| `spaces/desktop/starter/lauf.py` | der eine Lauf: Zustand, Wächter, Stopp |
| `spaces/desktop/starter/dienst.py` | HTTP, Zeichen, Start und Ende |
| `spaces/desktop/starter/README.md` | Zweck, Schalter, Ausprobieren, Grenzen, Ausrollen |
| `spaces/desktop/tests/stellvertreter_freefall.py` | Stellvertreter-Programm |
| `spaces/desktop/tests/test_starter_*.py` | je Datei ein Test |
| `brain/the_brain/core/desktop_zielapp.py` | Wörter → Schlüssel |
| `brain/the_brain/core/desktop_freefall.py` | der Anschluss |
| `brain/the_brain/core/desktop_ausfuehrer.py`, `desktop_bericht.py`, `bereichs_spur.py` | geändert |
| `spaces/desktop/probeaufgaben/rahmen.py`, READMEs | geändert |

---

### Task 1: Einstellungen und Auswertung

**Files:** Create `spaces/desktop/starter/__init__.py`, `einstellungen.py`, `auswertung.py`; Modify `spaces/desktop/sprache/einstellungen.py` (`_schluessel` heißt künftig `schluessel_lesen`, sonst unverändert); Test `spaces/desktop/tests/test_starter_einstellungen.py`, `test_starter_auswertung.py`

**Interfaces, produces:**

```python
# einstellungen.py
@dataclass(frozen=True)
class Einstellungen:
    port: int                      # VIBEMIND_DESKTOP_STARTER_PORT, 8183
    gehirn_port: int               # VIBEMIND_DESKTOP_FREEFALL_PORT, 8184
    exe: Path | None               # VIBEMIND_DESKTOP_FREEFALL_EXE, keine Vorgabe
    abo_url: str                   # VIBEMIND_DESKTOP_FREEFALL_ABO_URL, keine Vorgabe ("")
    modell: str                    # VIBEMIND_DESKTOP_FREEFALL_MODELL, "sonnet"
    runden: int                    # VIBEMIND_DESKTOP_FREEFALL_RUNDEN, 10
    schluessel: str = field(repr=False)     # VIBEMIND_SPRACHE_SCHLUESSEL(_FILE), "" heißt: es gilt keiner
def laden(umgebung: Mapping[str, str] | None = None) -> Einstellungen     # EinstellungsFehler wie im Sprachdienst
def installation(exe: Path | None) -> str | None      # None vollständig, sonst Grund

# auswertung.py
@dataclass(frozen=True)
class Merkmale:
    esc: bool = False; bestaetigung: bool = False; budget: bool = False; zeit: bool = False
    schritte: int = 0; gesagt: str = ""; fehler: str = ""
class Zeilenleser:                                    # sammelt Merkmale Zeile für Zeile, ohne die Zeilen zu behalten
    def ausgabe(self, zeile: str) -> None; def fehlerausgabe(self, zeile: str) -> None
    def merkmale(self) -> Merkmale
@dataclass(frozen=True)
class Ergebnis:
    zustand: str; grund: str; ergebnis: str; schritte: int
def auswerten(endwert: int | None, m: Merkmale, *, angehalten: str | None = None) -> Ergebnis
```

Regeln der Einstellungen: Ports 1024–65535, nicht 8765/8766, beide verschieden. `exe` muss absolut sein. `abo_url` nur `http://127.0.0.1:<port>/v1` (oder leer). `modell` `[A-Za-z0-9._-]{1,60}`. `runden` 1–30. Falscher Wert → `EinstellungsFehler`, der Name und Erlaubtes nennt, nie den Wert. `installation`: `None`/fehlende Datei/anderer Dateiname als `freefall-windows.exe` → `zweiter_nicht_eingerichtet`; Datei da, aber `<exe>/../../brain/python/python.exe` fehlt → `zweiter_unvollstaendig`.

Regeln der Zeilen (Ausgabe): `stopped: Esc pressed twice` ganz → `esc`; beginnt mit `log: confirm false` → `bestaetigung`; `^\S{1,80} ok=(true|false)\b` → Schritt; beginnt mit `say: ` → `gesagt` (letzte gewinnt, höchstens 500 Zeichen, ohne Steuer- und Richtungszeichen). Fehlerausgabe: erste Zeile, die mit `error: ` beginnt → `fehler` (gleich bereinigt); enthält sie `timed out before the task ended` → `zeit`. Beide: enthält `budget: abgelehnt (tagesgrenze)` und beginnt nicht mit `say:` → `budget`.

Reihenfolge in `auswerten` (erste zutreffende gewinnt):

| Lage | Zustand | Grund |
|---|---|---|
| `angehalten` gesetzt | `abgebrochen` bei `gestoppt`, `not_aus`; sonst `fehlgeschlagen` | `angehalten` |
| `esc` | `abgebrochen` | `gestoppt` |
| Endwert 2 | `fehlgeschlagen` | `zweiter_aufruf_falsch` |
| Endwert 3 | `fehlgeschlagen` | `zweiter_anderer_laeuft` |
| Endwert weder 0 noch 1 | `fehlgeschlagen` | `zweiter_abgebrochen` |
| `budget` | `fehlgeschlagen` | `budget_erschoepft` |
| `bestaetigung` | `fehlgeschlagen` | `braucht_bestaetigung` |
| Endwert 0 | `fertig` | `zweiter_meldet_fertig` |
| `zeit` | `fehlgeschlagen` | `zeitgrenze` |
| sonst | `fehlgeschlagen` | `zweiter_gescheitert` |

`ergebnis` ist bei `fertig` `gesagt`, sonst `fehler` oder `gesagt` (leer erlaubt).

- [ ] **Step 1: Fehlschlagende Tests schreiben:** Vorgaben ohne Umgebung; je Feld ein erlaubter und die verbotenen Werte (`8765`, `8766`, gleiche Ports, relative exe, `https://…`, fremder Host, Adresse mit Zugangsdaten, `0`/`31` Runden) mit der Prüfung, dass der Wert nicht in der Meldung steht; `repr` ohne Schlüssel; `installation` mit `tmp_path` in allen vier Lagen. Auswertung: jede Tabellenzeile; `say: fertig` bei Endwert 1 bleibt gescheitert; `say:` mit folgender Zeile `stopped: Esc pressed twice` wertet nur ab; Endwert 0 mit `log: confirm false: … (x2)` ist nicht fertig; zweite Zeile der Fehlerausgabe mit Fenstertiteln taucht nirgends auf; Steuerzeichen und 10 000 Zeichen; `True` als Endwert zählt nicht als 1.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu `test_sprache_einstellungen.py`
- [ ] **Step 5: Commit** `feat(desktop): Starter, Einstellungen und Auswertung der fremden Ausgabe`

### Task 2: Das fremde Programm fahren

**Files:** Create `spaces/desktop/starter/prozess.py`, `spaces/desktop/tests/stellvertreter_freefall.py`; Test `spaces/desktop/tests/test_starter_prozess.py`

**Interfaces, consumes:** `Einstellungen`, `Zeilenleser`, `Merkmale`. **Produces:**

```python
def aufruf(e: Einstellungen, *, auftrag: str, programm: str, trocken: bool, sekunden: int) -> list[str]
def umgebung(e: Einstellungen, *, sekunden: int, ordner: Path, quelle: Mapping[str, str] | None = None) -> dict[str, str]
def port_frei(port: int) -> bool
class Programm:
    """Ein gestartetes Programm samt Kindprozessen."""
    def __init__(self, befehl: Sequence[str], umgebung: Mapping[str, str], ordner: Path, *, gehirn_port: int) -> None   # startet; OSError
    def laeuft(self) -> bool                          # nur der Hauptprozess
    def endwert(self) -> int | None
    def beenden(self) -> None                         # hart, samt Kindprozessen, mehrfach rufbar, wartet nicht
    def aufgeraeumt(self, frist_s: float) -> bool     # Hauptprozess weg, Kindprozesse beendet, Port frei, Ausgabe gelesen
    def merkmale(self) -> Merkmale
```

- `aufruf`: `[exe, "--brain", "ws://127.0.0.1:<gehirn_port>/v1/session", "--text", auftrag, "--mode", "dry-run"|"background", "--private", programm, "--seconds", str(sekunden), "--yes"]`.
- `umgebung`: aus `quelle` nur `SystemRoot, SystemDrive, windir, ComSpec, PATHEXT, TEMP, TMP, USERPROFILE, HOMEDRIVE, HOMEPATH, LOCALAPPDATA, APPDATA, ProgramData, ProgramFiles, ProgramFiles(x86), NUMBER_OF_PROCESSORS, PROCESSOR_ARCHITECTURE, OS` (Vergleich ohne Groß/Klein), `PATH` = nur `<SystemRoot>\System32` und `<SystemRoot>`; dazu `NO_PROXY=127.0.0.1`, `FREEFALL_PROVIDER=openai-compatible:<modell>`, `FREEFALL_OPENAI_COMPATIBLE_BASE_URL=<abo_url>`, `FREEFALL_MAX_TURNS`, `FREEFALL_MAX_SECONDS=<sekunden>`, `FREEFALL_DECIDER=local`, `FREEFALL_STT=off`, `FREEFALL_CONFIRMATIONS=true`, `FREEFALL_RISK_CHECK=mutating`, `FREEFALL_DRIVE_ALLOWED=false`, `FREEFALL_LOG_SESSIONS=false`, `FREEFALL_RUNS_DIR=<ordner>`. Nichts sonst, insbesondere kein Name mit `KEY`, `TOKEN` oder `VIBEMIND`.
- Start ohne Shell, `stdin=DEVNULL`, eigene Prozessgruppe, ohne Konsolenfenster. Unter Windows sofort in einen Job mit `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` (ctypes, `argtypes`/`restype` gesetzt); scheitert das, wird der Prozess beendet und `OSError` geworfen. Der Job-Griff wird nicht vererbt.
- Zwei Lesefäden, UTF-8 mit Ersatzzeichen, je Lesevorgang höchstens 8192 Zeichen; eine längere Zeile wird abgeschnitten gewertet, der Rest bis zum Zeilenende verworfen.
- `aufgeraeumt` beendet nach dem Hauptprozess auch übrige Kindprozesse und fragt dann `port_frei`, bis die Frist um ist.

Stellvertreter: Skript, das seine Argumente wie der Client annimmt und per Umgebungsvariable `STELLVERTRETER` (JSON: `ausgabe`, `fehler`, `endwert`, `dauer_s`, `kind_port`, `flut`) nachstellt; `kind_port` startet einen Kindprozess, der den Port hält. Weil `umgebung` nichts Fremdes durchlässt, bekommt der Test die Angabe über das Argument `befehl` (Skriptpfad und JSON-Datei vor den echten Argumenten).

- [ ] **Step 1: Fehlschlagende Tests schreiben:** genauer Aufruf für beide Modi; Auftrag `--mode drive` und Auftrag mit Anführungszeichen, Umlauten und Zeilenumbruch kommen als EIN Wert an (über den Stellvertreter zurückgelesen); Umgebung als vollständiger Vergleich, mit Schlüsseln in der Quelle; Endwerte 0, 1, 2, 3; Beenden mitten im Lauf nimmt den Kindprozess mit (Port danach frei, PID weg); Hauptprozess endet, Kind hält den Port: `aufgeraeumt` räumt es ab; fremder Halter des Ports: `aufgeraeumt` liefert `False` und fasst ihn nicht an; Flut von 20 MB ohne Zeilenende und danach `log: confirm false: x`: Merkmal gesehen, Speicher begrenzt; kaputtes UTF-8; der Prozess, der `Programm` hält, wird hart beendet: Client und Kind sind weg (Unterprozess im Test).
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, die Testdatei zehnmal
- [ ] **Step 5: Commit** `feat(desktop): Starter fährt und beendet das fremde Programm samt Kindprozessen`

### Task 3: Ziel-App und der eine Lauf

**Files:** Create `spaces/desktop/starter/zielapp.py`, `lauf.py`; Modify `spaces/desktop/app_start.py` (nur der Import von `blick`, damit das Modul auch als `spaces.desktop.app_start` ladbar ist); Test `test_starter_zielapp.py`, `test_starter_lauf.py`

**Produces:**

```python
# zielapp.py
ZIELE = {"textverarbeitung": "winword", "tabellenkalkulation": "excel", "editor": "notepad"}
WARTEN_S = 20.0
def vorbereiten(schluessel: str, *, trocken: bool, halt: threading.Event) -> str | None    # None: Fenster da, sonst Grund

# lauf.py
STARTZEIT_S, ABSTAND_S, MINDESTENS_S, LEBENSZEICHEN_S = 60, 20, 30, 30.0
class Starter:
    def __init__(self, e: Einstellungen, *, programm=Programm, vorbereiten=zielapp.vorbereiten, abo_da=abo_da,
                 port_frei=port_frei, not_aus=aufgaben.not_aus, uhr=time.monotonic) -> None
    def bereit(self) -> str | None
    def beginnen(self, kennung: str, auftrag: str, app: str, *, trocken: bool, grenze_s: int) -> str | None
    def stand(self) -> dict[str, Any]
    def stoppen(self, kennung: str, frist_s: float = 4.0) -> bool
    def schliessen(self) -> None
def abo_da(abo_url: str, zeit_s: float = 2.0) -> bool      # GET <wurzel>/healthz antwortet 200, ohne Proxy, ohne Weiterleitung
```

- `vorbereiten`: unbekannter Schlüssel → `keine_ziel_app`; Fensterliste unlesbar oder Programmdatei fehlt → `ziel_app_startet_nicht`; irgendein gesperrtes Fenster des Programms → `fenster_gesperrt` (auch nach dem Start erneut geprüft); Fenster da → `None`; sonst im Trockenlauf → `ziel_app_nicht_offen`, sonst über `app_start.starten` starten und bis `WARTEN_S` auf das Fenster warten (`halt` bricht ab → `gestoppt`), danach `ziel_app_startet_nicht`. Kein Fenster wird nach vorn geholt.
- `bereit`, erste zutreffende: Lauf nicht `beendet` → `zweiter_beschaeftigt`; `installation(...)`; `abo_url` leer → `zweiter_nicht_eingerichtet`; Port 8184 belegt → `zweiter_port_belegt`; Abo antwortet nicht → `zweiter_abo_nicht_erreichbar`; `None`.
- `beginnen`: kehrt sofort zurück. Kennung `[0-9a-f]{32}`, Auftrag 1–2000 Zeichen, `grenze_s` 120–3600, sonst `zweiter_aufruf_falsch`. Schon angehaltene Kennung → `gestoppt`. Dieselbe Kennung läuft schon → `None` (kein zweiter Start). Ein anderer Lauf → `zweiter_beschaeftigt`. Sonst `bereit()` und ein Faden, der `vorbereiten` ruft, `sekunden` nach P14 berechnet, `Programm` startet und alle 0,25 s nachsieht: angehalten, `not_aus()`, Lebenszeichen, eigene Uhr (`grenze_s − 5`) → `beenden()`; Gründe `gestoppt`, `not_aus`, `zweiter_abgebrochen`, `zeitgrenze`.
- Zustände: `startet` → `laeuft` → (`haelt_an`) → `beendet`. Nach dem Ende bleibt `haelt_an`, bis `aufgeraeumt` `True` liefert; bis dahin ist nichts bereit. Ein Fehler im Faden ist `zweiter_abgebrochen`, nie ein ewiges `laeuft`.
- `stand()`: `{"grund": bereit(), "lauf": None | {"id", "zustand", "seit_s", "ergebnis": None | {"zustand", "grund", "ergebnis", "schritte"}}}`; gilt als Lebenszeichen. Der letzte Lauf bleibt lesbar, bis der nächste beginnt.
- `stoppen`: merkt sich die Kennung (die letzten 100), hält diesen Lauf an und sagt, ob er danach `beendet` ist; eine fremde oder unbekannte Kennung hält nichts an und liefert `True`.

- [ ] **Step 1: Fehlschlagende Tests schreiben** (Attrappen für alle eingesetzten Teile; je Regel oben mindestens einer), dazu: Stopp während `vorbereiten`, Stopp vor `beginnen`, Stopp genau beim Programmstart (Zaun), Not-Aus mitten im Lauf, 31 s ohne `stand`, Zeit-Rechnung (verbrauchte 15 s → `--seconds` 385; Untergrenze 30), Port bleibt belegt → `haelt_an` und `zweiter_beschaeftigt`, mehrere Fenster mit einem gesperrten, minimierte Fenster.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, `test_starter_lauf.py` zwanzigmal, dazu die vorhandenen Tests zu `app_start`
- [ ] **Step 5: Commit** `feat(desktop): Starter mit Ziel-App, einem Lauf zugleich und Wächter`

### Task 4: Der Starter als Dienst

**Files:** Create `spaces/desktop/starter/dienst.py`, `__main__.py`; Test `spaces/desktop/tests/test_starter_dienst.py`

**Produces:**

```python
KOPF = "X-Vibemind-Starter"; FENSTER_S = 60
def zeichen(schluessel: str, methode: str, weg: str, koerper: bytes, zeit: int) -> str
    # f"{zeit}." + hmac_sha256(schluessel, f"starter-v1\n{zeit}\n{methode} {weg}\n{sha256(koerper).hexdigest()}")
def server_bauen(e: Einstellungen, starter: Starter, *, uhr=time.time) -> ThreadingHTTPServer
def main(argv: Sequence[str] | None = None) -> int
```

| Weg | Körper | Antwort |
|---|---|---|
| `GET /stand` | – | 200 `{"ok": true, "dienst": "desktop-starter", **starter.stand()}` |
| `POST /lauf` | `{"id", "auftrag", "app", "trocken": bool, "grenze_s": int}`, genau diese Felder | 200 `{"ok": true}` oder 409 `{"ok": false, "grund"}` |
| `POST /stopp` | `{"id"}` | 200 `{"ok": true}`, wenn beendet; sonst 503 `reagiert_nicht` |

- Jeder Weg verlangt ein gültiges Zeichen, sonst 403 `zweiter_schluessel`; ohne eigenen Schlüssel gilt keins. Bei POST gilt ein Zeichen genau einmal. Prüfung vor dem Lesen von JSON, Vergleich mit `hmac.compare_digest`.
- Bindet nur an 127.0.0.1, exklusiv. Erlaubte `Host`-Köpfe: `127.0.0.1`, `localhost`, `host.docker.internal` mit dem eigenen Port (das Gehirn kann im Container laufen). `Origin` oder `Sec-Fetch-Site` → 403 `nur_lokal`. Körper höchstens 16 KB (413), ungültiges JSON oder falsche Typen 400 `zweiter_aufruf_falsch`. `trocken` muss ein echtes `bool` sein. Zeitgrenze je Anfrage 5 s.
- Aufbau, Schutz und Strg+C wie `sprache/dienst.py`; Gemeinsames des HTTP-Teils wird nicht kopiert, sondern von dort eingeführt, wenn das ohne Umbau geht. Beim Ende: erst HTTP schließen, dann `starter.schliessen()` (hält an und wartet).
- Fehlt der Schlüssel oder das Programm, startet der Dienst trotzdem und sagt es auf der Konsole; `bereit` meldet den Grund.

- [ ] **Step 1: Fehlschlagende Tests schreiben:** fester Wert für `zeichen` (Schlüssel `"k" * 32`, `POST`, `/stopp`, `b"{}"`, Zeit `1700000000`; der Wert wird mit einer zweiten, im Test ausgeschriebenen Rechnung erzeugt und als Text festgehalten); jede Tabellenzeile; ohne, mit falschem, altem, doppeltem Zeichen und mit einem Zeichen des Sprachdienstes; Zeichen für einen anderen Körper; jeder Kopf-Schutz; zu großer Körper; belegter Port → Rückgabe 2; Auftrag und Ergebnis stehen in keinem Log; Strg+C hält einen Lauf an.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu `test_sprache_dienst.py`
- [ ] **Step 5: Commit** `feat(desktop): Starter als Dienst mit Schlüssel an 127.0.0.1`

### Task 5: Gehirn: Trockenlauf, Gründe und Schritte des zweiten Ausführers

**Files:** Modify `brain/the_brain/core/desktop_ausfuehrer.py`, `desktop_bericht.py`, `bereichs_spur.py` (und der Aufruf in `plan_executor.py`), `spaces/desktop/probeaufgaben/rahmen.py`; Test die vorhandenen Testdateien dazu

**Produces:**

- `Ausfuehrer` darf `nimmt_trocken = True` tragen; nur dann bekommt `fuehre` zusätzlich `trocken: bool`. `ZweiterAusfuehrer.nimmt_trocken` und `.kann_trocken` sind genau dann `True`, wenn `verbindung.kann_trocken is True`; `verbindung.auftrag` bekommt dann `trocken=`. Weiß das Buch es nicht, ist `trocken` `True`.
- `ZweiterAusfuehrer.bereit()` fragt nach den vorhandenen Prüfungen `verbindung.bereit()`, falls es das gibt.
- `GRUENDE_DES_ZWEITEN: frozenset[str]`: `keine_ziel_app, braucht_bestaetigung, ziel_app_startet_nicht, ziel_app_nicht_offen, fenster_gesperrt, zweiter_beschaeftigt, zweiter_nicht_eingerichtet, zweiter_unvollstaendig, zweiter_port_belegt, zweiter_abo_nicht_erreichbar, zweiter_nicht_erreichbar, zweiter_schluessel, zweiter_aufruf_falsch, zweiter_anderer_laeuft, zweiter_abgebrochen, budget_erschoepft, zeitgrenze, gestoppt, not_aus`. Nur ein Grund daraus wird aus der Antwort übernommen, jeder andere ist `zweiter_gescheitert`. `abgebrochen` gilt nur mit `gestoppt` oder `not_aus`. Dasselbe gilt für Gründe aus `verbindung.bereit()`.
- `antwort["schritte"]` (echte Ganzzahl ≥ 0) geht vor der Zahl der Meldungen in `aufrufe`.
- Die Spur nennt den, der fuhr: `agent="desktop-zweiter"`, wenn der Abschluss `ausfuehrer == "zweiter"` trägt.
- Sätze in `desktop_bericht._GRUND` für alle neuen Gründe, Sortierung in `rahmen.py` nach P16.

Neue Sätze (wörtlich):

| Grund | Satz |
|---|---|
| `keine_ziel_app` | Der Auftrag nennt keine App, die der zweite Ausführer bedienen darf. |
| `braucht_bestaetigung` | Ein Schritt hätte eine Bestätigung gebraucht und wurde deshalb nicht ausgeführt. |
| `ziel_app_startet_nicht` | Die gemeinte App ließ sich nicht öffnen. |
| `ziel_app_nicht_offen` | Die gemeinte App ist nicht offen; im Trockenlauf wird sie nicht gestartet. |
| `zweiter_beschaeftigt` | Der zweite Ausführer ist mit seinem letzten Lauf noch nicht zu Ende. |
| `zweiter_unvollstaendig` | Das Programm des zweiten Ausführers ist nicht vollständig installiert. |
| `zweiter_port_belegt` | Der Port, den der zweite Ausführer braucht, ist belegt. |
| `zweiter_abo_nicht_erreichbar` | Der Abo-Zugang für den zweiten Ausführer antwortet nicht. |
| `zweiter_schluessel` | Der zweite Ausführer nimmt den Schlüssel nicht an, oder die Uhren gehen mehr als eine Minute auseinander. |
| `zweiter_aufruf_falsch` | Der zweite Ausführer wurde falsch aufgerufen; das ist ein Fehler im Starter. |
| `zweiter_anderer_laeuft` | Es läuft schon ein anderes Freefall. |
| `zweiter_abgebrochen` | Der zweite Ausführer brach unerwartet ab. |

- [ ] **Step 1: Fehlschlagende Tests schreiben:** `trocken` kommt an (`True` bei `True` und bei unbekannt, `False` nur bei klarem `False`), Attrappen ohne `nimmt_trocken` laufen unverändert; jeder erlaubte Grund kommt durch, ein erfundener und einer der Schleife (`rundengrenze`) nicht; `fertig` mit Grund bleibt `zweiter_meldet_fertig`; `abgebrochen` mit fremdem Grund; Schritte `3`, `True`, `-1`, `"5"`; Spur beider Ausführer; jeder Grund hat einen Satz und einen Platz im Rahmen.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen:** alle `tests/test_desktop_*.py`, Tests zu `bereichs_spur`, `test_probeaufgaben.py`
- [ ] **Step 5: Commit** `feat(desktop): zweiter Ausführer kennt Trockenlauf, eigene Gründe und echte Schritte`

### Task 6: Gehirn: Ziel-App erkennen und Anschluss an den Starter

**Files:** Create `brain/the_brain/core/desktop_zielapp.py`, `desktop_freefall.py`; Modify `desktop_ausfuehrer.py` (`fahrer` setzt die Verbindung ein, Modulkopf); Test `brain/the_brain/tests/test_desktop_zielapp.py`, `test_desktop_freefall.py`

**Produces:**

```python
# desktop_zielapp.py
WOERTER: dict[str, tuple[str, ...]]        # Schlüssel wie ZIELE im Starter
def ziel_app(auftrag: str) -> str | None   # genau eine erkannte App, sonst None

# desktop_freefall.py
class StarterAnschluss:
    kann_trocken = True
    def __init__(self, ziel: tuple[str, int], *, schluessel: Callable[[], str], senden=..., schlafen=..., uhr=..., wanduhr=...) -> None
    def bereit(self) -> str | None
    def auftrag(self, text: str, melden: Callable[[str], None], halt: threading.Event, *, trocken: bool = True) -> dict
    def stopp(self) -> None
```

- `WOERTER`: `textverarbeitung`: word, winword, textverarbeitung, word-dokument; `tabellenkalkulation`: excel, tabellenkalkulation, excel-tabelle, excel-datei; `editor`: editor, texteditor, text-editor, notepad, windows-editor. Ganze Wörter ohne Groß/Klein. Nennt der Satz Wörter zweier Apps, ist es keine: raten wäre falsch (der Betreiber schreibt dann zwei Aufträge). Zusammensetzungen anderer Produkte („WordPress“, „Passwort“) treffen nicht.
- `bereit`: `GET /stand`; abgewiesen/keine Antwort → `zweiter_nicht_erreichbar`; 403 → `zweiter_schluessel`; unlesbar → `zweiter_nicht_erreichbar`; sonst `grund` aus der Antwort.
- `auftrag`: keine App → `{"zustand": "fehlgeschlagen", "grund": "keine_ziel_app", "ergebnis": ""}`, ohne den Starter zu rufen. Sonst `POST /lauf` mit frischer Kennung (je Anschluss eine), `grenze_s = ZEITGRENZE_SEKUNDEN`. Danach jede Sekunde `GET /stand`; alle 15 s `melden("läuft seit N s")`. Kehrt nur zurück, wenn der Starter diese Kennung als `beendet` meldet, sie nach eigener Auskunft nie begann, oder eine andere/keine Kennung trägt, obwohl unsere lief (Starter neu gestartet: `zweiter_abgebrochen`). Antwortet er 20 s nicht: Fehler werfen, dann hält die Fahrt über `stopp` an. Ging die Antwort auf `POST /lauf` verloren, entscheidet `GET /stand`; kennt er die Kennung nicht, sperrt `POST /stopp` sie, bevor zurückgekehrt wird.
- `stopp`: `POST /stopp` mit der eigenen Kennung; ohne Fehler nur bei 200 oder wenn die Verbindung abgewiesen wird (der Starter ist weg und mit ihm der Job); alles andere wirft. Vor `auftrag` gerufen sperrt es die Kennung.
- `fahrer("zweiter")`: Ist die Adresse zulässig, hängt ein `StarterAnschluss` als `verbindung` daran. Der Schlüssel wird je Aufruf über `desktop_sprache` gelesen; ohne ihn `zweiter_schluessel`. Kein Proxy, keine Weiterleitung, Antworten höchstens 64 KB, nichts Fremdes im Log.

- [ ] **Step 1: Fehlschlagende Tests schreiben:** Tabelle der Sätze (je App drei, zwei Apps, keine, „WordPress“, „Passwort“, Browser und Bank → `None`); derselbe feste Zeichen-Wert wie in Task 4; jede Regel oben mit nachgebautem `senden`; verlorene Antwort auf `POST /lauf` in beiden Ausgängen; Starter neu gestartet; Ausfall 5 s und 21 s; `stopp` bei 200, 503, 403, abgewiesen, Zeitüberschreitung; `fahrer` mit und ohne zulässige Adresse; die vorhandenen Tests des Platzhalters unverändert.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen:** alle `tests/test_desktop_*.py`
- [ ] **Step 5: Commit** `feat(desktop): Anschluss des Gehirns an den Starter für Freefall`

### Task 7: Kette, Anleitung und Gleichstand der Tabellen

**Files:** Create `brain/the_brain/tests/test_desktop_freefall_kette.py`, `spaces/desktop/starter/README.md`; Modify `spaces/desktop/sprache/README.md`, `spaces/desktop/probeaufgaben/README.md`

Die Kette fährt echten Code auf beiden Seiten (Leitstelle → Fahrt → Anschluss → HTTP → Starter → Stellvertreter-Programm), Attrappen nur am Rand (Aufgabenbuch-Werkzeug, Fensterliste, App-Start, Abo-Auskunft).

- [ ] **Step 1: Tests schreiben:** Auftrag bis `fertig` mit Bericht; Trockenlauf erreicht das Programm als `--mode dry-run`; Stopp der Leitstelle mitten im Lauf → `gestoppt`, Kindprozess weg, Port frei, nächster Auftrag startet; `log: confirm false` → `braucht_bestaetigung`; Starter stirbt mitten im Lauf (Unterprozess hart beendet) → Aufgabe endet, Client weg, nach Neustart geht es weiter; falscher Schlüssel; `set(WOERTER) == set(ZIELE)`.
- [ ] **Step 2:** Was dabei rot ist, ist ein Fehler aus Task 1 bis 6: dort beheben, mit Test.
- [ ] **Step 3: README:** Zweck; Schalter-Tabelle; Ausprobieren ohne Freefall (Dienst starten, Stand lesen, Grund sehen) und mit installiertem Freefall Schritt für Schritt im Trockenlauf; was den Rechner verlässt (F16); Bestätigungen (F20); Grenzen (F27, F28, P10, P11); „Nicht geprüft“; „Was zum Ausrollen gehört und nicht getan ist“ mit den genauen Zeilen: Port-Registry `"desktop_sprache": 8182`, `"desktop_zweiter_ausfuehrer": 8183`, `"desktop_freefall_gehirn": 8184`, `"desktop_freefall_shim": 8185` (Vorschlag), Budget-Eintrag `desktop-freefall: {bereich: betrieb, klasse: auftrag, modell: sonnet, tagesgrenze: 150, wrapper: shim}`, eigene Instanz des Abo-Zugangs, Schlüssel, Startliste. Verweise in den beiden anderen READMEs; „noch nicht angebunden“ dort berichtigen.
- [ ] **Step 4: Grün sehen:** Kette zehnmal, dann einmal ganz `spaces/desktop/tests` und alle `tests/test_desktop_*.py`
- [ ] **Step 5: Commit** `feat(desktop): Kette bis zum Stellvertreter-Programm und Anleitung für den Starter`
