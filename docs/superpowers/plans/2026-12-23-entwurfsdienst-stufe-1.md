# Entwurfsdienst Stufe 1 (eigener Code) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein kleiner Dienst am PC nimmt Aufträge für klickbare Prototypen an, steuert das Entwurfswerkzeug über HTTP und liefert eigene Kopien aus; der Ideen-Bereich bestellt dort und hängt den Prototyp als Karte an die Idee.

**Architecture:** `spaces/entwurf` ist ein Prozess mit zwei HTTP-Servern (Steuerung, Auslieferung) und einem Läufer-Faden, der einen Auftrag nach dem anderen abarbeitet. Zustand liegt in einer SQLite-Datei, Fassungen als Dateien daneben. Der Ideen-Server spricht nur mit der Steuerung. Getestet wird gegen einen Platzhalter-Server, der die HTTP-Wege des Entwurfswerkzeugs nachstellt.

**Tech Stack:** Python 3.11, nur Standardbibliothek (`http.server`, `urllib`, `sqlite3`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-entwurfsdienst-design.md`

## Global Constraints

- Nur Standardbibliothek in `spaces/entwurf` und `spaces/ideas/mcp_server.py`; Python 3.11.
- Öffentliches Repo: „Betreiber" schreiben; keine privaten Namen, Marken- oder Kundennamen, keine Schlüssel, auch nicht in Tests und Commit-Nachrichten. Testdaten erfinden (Stadtfest).
- Dateien, Funktionen, Kommentare und Fehlertexte auf Deutsch wie im Repo; Kommentare in ASCII oder Umlauten wie die Nachbardatei, sparsam, nur das Warum.
- Der Dienst bindet nur `127.0.0.1`. Ports: 8180 Steuerung, 8181 Auslieferung, 7456 Entwurfswerkzeug.
- Kennung eines Auftrags: `^[a-z0-9]{16}$` (immer `fullmatch`), erzeugt mit `secrets`.
- Stände: `wartet`, `baut`, `fertig`, `fehler`, `abgebrochen`.
- Beschreibung höchstens 300.000 Zeichen. Endungen: html, css, js, json, svg, png, jpg, webp, woff2. Je Datei höchstens 5 MB (5·1024·1024), je Fassung höchstens 50 MB (50·1024·1024) und 500 Dateien.
- Der Dienst greift nie auf das Dateisystem des Entwurfswerkzeugs zu, nur HTTP. Kein HTTP-Client folgt Umleitungen oder benutzt einen Proxy.
- Schlüssel stehen nie in Logs, Fehlertexten oder Antworten.
- Tests: TDD; pytest immer mit `--basetemp` auf C:; `127.0.0.1` statt `localhost`; freie Ports (Port 0); keine echten Dienste, keine echte Datenbank, keine Modellaufrufe; kein `sleep` über 0,1 s, Grenzen und Pausen werden eingespritzt.
- Testbefehl (aus `C:\Users\User\ClaudeWork\wt-open-design`, Git-Bash): `PY=/c/Users/User/.pyenv/pyenv-win/versions/3.11.0/python; $PY -m pytest <pfade> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/entwurf-bt`
- Nichts starten, was im Betrieb läuft; das Entwurfswerkzeug nicht laden; kein Push. Einzeln stagen (`git add <pfad>`), Conventional Commits, letzte Zeile `Co-Authored-By: Claude Code <noreply@anthropic.com>`.
- `spaces/_contract/kartenregeln.py` bleibt unverändert.

## Review Focus

1. Der Betreiber sagt zweimal kurz hintereinander „bau einen Prototyp" oder die erste Antwort geht verloren: Es entsteht ein Auftrag, nicht zwei (Task 1, 10).
2. Der Dienst wird mitten in einem Lauf neu gestartet oder der Lauf wird abgebrochen: Der alte Lauf im Werkzeug läuft nicht neben dem nächsten (Task 5).
3. Ein Prototyp ist gescheitert oder die Tagesgrenze war erreicht: Die Idee bleibt nicht für immer hängen, ein neuer Versuch geht (Task 10).
4. Der Abbruch kommt, während die Dateien geholt werden: Es wird keine halbe Fassung ausgeliefert (Task 5).
5. Eine fertige Prototyp-Karte wird noch einmal abgefragt: Es wird nichts geschrieben, sonst gilt eine frische Bewertung der Idee grundlos als veraltet (Task 10).

## Festlegungen, wo der Entwurf schweigt

- **JSON-Wege statt MCP.** Der einzige Besteller in Stufe 1 (Ideen-Server) hat nur die Standardbibliothek. `POST /auftraege` = `prototyp_bestellen`, `GET /auftraege/<k>` = `auftrag_zeigen`, `POST /auftraege/<k>/abbrechen` = `auftrag_abbrechen`, `GET /health` (auch mit Schlüssel, weil „jede Anfrage" ihn braucht).
- **Dienstschlüssel:** Kopf `X-Entwurf-Key`, Umgebung `ENTWURF_SCHLUESSEL` oder `ENTWURF_SCHLUESSEL_FILE`, mindestens 16 Zeichen. Ohne ihn startet der Dienst nicht.
- **Zähler sperrt im Zweifel.** Anders als im Musik-Dienst: Fehlt `VIBEMIND_BUDGET_MODUL`, wird nichts gebaut. Der Agentenname ist fest `entwurf`.
- **Ein offener Auftrag je Herkunft.** Eine zweite Bestellung derselben Herkunft, solange die erste wartet oder baut, liefert die erste zurück (`schon_bestellt: true`).
- **Auslaufen.** Nach Abbruch, Zeitgrenze oder Neustart bittet der Dienst das Werkzeug um Abbruch und wartet, bis der alte Lauf endet (höchstens 30 Minuten), bevor der nächste beginnt.
- **Dateiabruf** über `files/<pfad>` statt `raw/<pfad>`, weil `raw` HTML umbauen könnte und das ohne das Werkzeug nicht zu prüfen ist. Weicht die Größe von der Liste ab, steht das im Auftrag.
- **Inhaltsrichtlinie mit `sandbox`** (ohne `allow-same-origin`): Cookies gelten je Rechnername, nicht je Port. Ohne `sandbox` könnte ein Prototyp Cookies anderer Dienste auf `127.0.0.1` lesen.
- **Rahmenseite (im Bau festgelegt):** Die Richtlinie aus Task 7 hindert eine Seite nicht daran, sich selbst umzuleiten. HTML und SVG gehen deshalb nur mit `Sec-Fetch-Dest: iframe` oder `image` direkt heraus, sonst kommt eine skriptlose Rahmenseite; `RICHTLINIE` trägt `frame-ancestors 'self'` statt `'none'`. Näheres im Entwurf, Abschnitt 11. Wo Task 7 anderes sagt, gilt dieser Punkt.
- **Kartentext ohne Stand (nach dem Bau geändert):** Der Text der Karte nennt nur Titel und einen festen Satz; Stand und Fehlergrund stehen in `metadata`. Näheres im Entwurf, 5.3 und 11. Wo Task 10 anderes sagt, gilt dieser Punkt. (Festlegung der Koordination im Auftrag des Betreibers, 23.12.)
- **Wieder bestellen:** Steht die Karte schon auf `fehler` oder `abgebrochen`, bestellt ein erneuter Aufruf neu, auf derselben Karte.
- **Marke:** `idea_prototyp` nimmt wahlweise `marke`; fehlt sie, entscheidet der Dienst.

## Dateien

| Datei | Aufgabe |
| --- | --- |
| `spaces/entwurf/__init__.py`, `tests/__init__.py` | leer bis auf einen Satz |
| `spaces/entwurf/pfade.py` | Kennungsmuster, Endungen, Pfadprüfung, Auflösen ohne Verknüpfungen |
| `spaces/entwurf/ablage.py` | SQLite-Aufträge und Fassungs-Ordner |
| `spaces/entwurf/werkzeug.py` | schmale Schicht zum Entwurfswerkzeug (HTTP) |
| `spaces/entwurf/aussehen.py` | Aussehen holen, `tokens.css`, `DESIGN.md`, Logo |
| `spaces/entwurf/auftragstext.py` | Wortlaut des Auftrags |
| `spaces/entwurf/zaehler.py` | Tageszähler |
| `spaces/entwurf/einsammeln.py` | Dateien des Werkzeugs als Fassung ablegen |
| `spaces/entwurf/laeufer.py` | ein Lauf zur Zeit |
| `spaces/entwurf/netz.py` | gemeinsamer HTTP-Server (exklusiv gebunden, Host-Prüfung) |
| `spaces/entwurf/steuerung.py`, `auslieferung.py` | die zwei Server |
| `spaces/entwurf/einstellungen.py`, `dienst.py`, `__main__.py`, `README.md` | Start und Beschreibung |
| `spaces/entwurf/tests/platzhalter.py` | Platzhalter des Entwurfswerkzeugs |
| `spaces/ideas/mcp_server.py`, `KARTEN.md`, `tests/test_prototyp_karte.py`, `tests/test_idea_prototyp.py` | Ideen-Bereich |

---

### Task 1: Pfade und Ablage

**Files:** Create `spaces/entwurf/__init__.py`, `pfade.py`, `ablage.py`, `tests/__init__.py`, `tests/test_pfade.py`, `tests/test_ablage.py`

**Interfaces — Produces:**

```python
# pfade.py
KENNUNG: re.Pattern            # r"[a-z0-9]{16}", nur mit fullmatch
INHALTSTYPEN: dict[str, str]   # ".html" -> "text/html; charset=utf-8" ... genau die neun Endungen
def neue_kennung() -> str
def teile(pfad: str) -> tuple[str, ...] | None        # relativer POSIX-Pfad -> sichere Teile, sonst None (Endung wird NICHT geprueft)
def endung(teile: tuple[str, ...]) -> str             # kleingeschrieben mit Punkt, "" ohne
def datei_im_ordner(ordner: Path, teile: tuple[str, ...]) -> Path | None  # regulaere Datei, kein Teil eine Verknuepfung

# ablage.py
STAENDE = ("wartet", "baut", "fertig", "fehler", "abgebrochen")
@dataclass(frozen=True)
class Auftrag:
    kennung: str; titel: str; beschreibung: str; marke: str; herkunft_art: str; herkunft_kennung: str
    stand: str; fassung: int; fehler: str; ohne_marke: bool; vermerke: tuple[str, ...]
    projekt_id: str; lauf_id: str; lauf_offen: bool; gezaehlt: bool
    erstellt: float; gestartet: float | None; beendet: float | None
class Ablage:
    def __init__(self, daten: Path, uhr: Callable[[], float] = time.time) -> None   # legt Ordner und auftraege.sqlite an
    def anlegen(self, titel, beschreibung, marke, herkunft_art, herkunft_kennung) -> tuple[Auftrag, bool]  # (Auftrag, neu)
    def hole(self, kennung: str) -> Auftrag            # KeyError bei falscher Form oder unbekannt
    def naechster(self) -> Auftrag | None              # aeltester wartender
    def beginnen(self, kennung: str) -> bool           # wartet -> baut, setzt gestartet
    def merken(self, kennung: str, **felder) -> None   # nur projekt_id, lauf_id, lauf_offen, gezaehlt, ohne_marke, vermerke
    def beenden(self, kennung: str, stand: str, *, fehler: str = "", fassung: int | None = None) -> bool  # nur aus "baut"
    def abbrechen(self, kennung: str) -> bool          # nur aus "wartet"/"baut"
    def unterbrochene(self) -> list[Auftrag]           # stand "baut"
    def offene_laeufe(self) -> list[Auftrag]           # lauf_offen und stand != "baut"
    def fassung_ordner(self, kennung: str, n: int) -> Path   # <daten>/<kennung>/fassung-<n>
```

- [ ] **Step 1: Tests schreiben.** `test_pfade.py`, `test_ablage.py` mit mindestens:

```python
@pytest.mark.parametrize("pfad", ["", "/a.html", "../a.html", "a/../b.html", "a//b.html", "./a.html", "a\\b.html",
    "C:/a.html", "a:b.html", "a\x00.html", "a\n.html", "con.html", "NUL", "aux.css", "a./b.html", "a /b.html", "x" * 300 + ".html"])
def test_unsichere_pfade_werden_abgelehnt(pfad): assert teile(pfad) is None

def test_guter_pfad(): assert teile("seiten/über uns.html") == ("seiten", "über uns.html")
def test_kennung_ohne_zeilenende(): assert KENNUNG.fullmatch("a" * 16 + "\n") is None
def test_genau_neun_endungen(): assert set(INHALTSTYPEN) == {".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".webp", ".woff2"}
# datei_im_ordner: normale Datei -> Pfad; Ordner -> None; fehlt -> None; Junction im Pfad -> None
#   (Junction am PC mit _winapi.CreateJunction, sonst os.symlink; Test ueberspringen, wenn beides nicht geht)

# Ablage:
#  anlegen -> stand "wartet", fassung 0, KENNUNG passt, neu is True
#  zweite Bestellung derselben Herkunft solange "wartet" oder "baut" -> (derselbe Auftrag, False)
#  nach "fertig"/"fehler"/"abgebrochen" -> neuer Auftrag, True
#  zwei Faeden bestellen gleichzeitig dieselbe Herkunft (threading.Barrier) -> genau ein Auftrag
#  naechster() liefert in Bestellreihenfolge, auch bei gleicher Uhrzeit (feste Uhr einspritzen)
#  beginnen zweimal -> True, False
#  abbrechen aus "baut", danach beenden(..., "fertig", fassung=1) -> False, stand bleibt "abgebrochen", fassung 0
#  abbrechen aus "fertig" -> False
#  hole("../../etc") und hole(unbekannt) -> KeyError
#  merken(stand="fertig") -> TypeError oder ValueError (Stand nur ueber beginnen/beenden/abbrechen)
#  neue Ablage auf demselben Ordner liest alte Auftraege; vermerke kommen als tuple zurueck
```

- [ ] **Step 2: Laufen lassen, FAIL erwarten** (Import fehlt).
- [ ] **Step 3: Umsetzen.** Eine Verbindung je Aufruf (`contextlib.closing`), `timeout=10`; `anlegen` in `BEGIN IMMEDIATE`; Übergänge als `UPDATE … WHERE kennung=? AND stand IN (…)` und Rückgabe `rowcount == 1`; Reihenfolge nach laufender Nummer (`INTEGER PRIMARY KEY AUTOINCREMENT`). Verknüpfungen erkennt `datei_im_ordner` mit `os.lstat` je Teil (`S_ISLNK` oder `st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT`), danach zusätzlich `resolve()` gegen den aufgelösten Ordner.
- [ ] **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Pfadpruefung und Auftragsablage`

### Task 2: Verbindung zum Entwurfswerkzeug und Platzhalter

**Files:** Create `spaces/entwurf/werkzeug.py`, `tests/platzhalter.py`, `tests/test_werkzeug.py`

**Interfaces — Produces:**

```python
# werkzeug.py
class WerkzeugFehler(Exception): art: str      # "nicht_erreichbar" | "abgelehnt" | "antwort"; nie der Token im Text
@dataclass(frozen=True)
class Datei: pfad: str; groesse: int | None
class Werkzeug:
    def __init__(self, basis_url: str, token: str, *, frist_s: float = 30.0) -> None  # ValueError, wenn nicht http://127.0.0.1:<port>
    def projekt_anlegen(self, kennung: str, titel: str) -> str
    def hochladen(self, projekt: str, dateien: Mapping[str, bytes]) -> None
    def lauf_starten(self, projekt: str, text: str) -> str
    def lauf_stand(self, lauf: str) -> str      # "queued" | "running" | "succeeded" | "failed" | "canceled" | "unbekannt" (404)
    def lauf_abbrechen(self, lauf: str) -> None # bestmoeglich, wirft nie
    def dateien(self, projekt: str) -> list[Datei]
    def datei_holen(self, projekt: str, pfad: str, grenze: int) -> bytes | None   # None: groesser als grenze

# platzhalter.py
class Platzhalter:   # Kontextmanager, ThreadingHTTPServer auf 127.0.0.1:0
    url: str; token: str; anfragen: list[tuple[str, str]]
    projekte: dict[str, dict]            # id -> {"name", "dateien": dict[str, bytes]}
    laeufe: dict[str, dict]              # runId -> {"projekt", "text", "status"}
    ergebnis: dict[str, bytes]           # wird bei Erfolg ins Projekt gelegt
    verlauf: list[str]                   # Standfolge je Lauf, letzter Wert bleibt stehen; Vorgabe ["queued", "running", "succeeded"]
    abbruch_wirkt: bool                  # Vorgabe True; False: der Abbruch-Weg antwortet 404
    haken: Callable[[str, str], None] | None   # (methode, pfad) vor jeder Antwort, fuer Abbruch mitten im Lauf
```

Wege des Platzhalters und Annahmen der Schicht (Entwurf 3.1 und 9; mit ⚠ markiert, was dort nicht steht und in `werkzeug.py` als „ungeprüft" kommentiert wird):

| Weg | Anfrage | Antwort |
| --- | --- | --- |
| `POST /api/projects` | ⚠ `{"id": "entwurf-<kennung>", "name": titel}` | ⚠ `{"project": {"id": …}}`; die Schicht nimmt auch `{"id": …}` und fällt sonst auf die eigene Kennung zurück |
| `POST /api/projects/{id}/upload` | multipart, ⚠ Feldname `files` je Datei | `{"files": [{name, path, size, mtime, originalName}]}` |
| `POST /api/runs` | ⚠ `{"projectId", "agentId": "claude", "message"}` | `202 {"runId": …}` |
| `GET /api/runs/{id}` | | `{"status", "deliverableEntryFile"}` |
| ⚠ `POST /api/runs/{id}/cancel` | | `{"ok": true}` |
| `GET /api/projects/{id}/files` | | `{"files": [{name, path, size, mtime}]}` |
| `GET /api/projects/{id}/files/<pfad>` | | Bytes unverändert |
| `GET /api/projects/{id}/raw/<pfad>` | | HTML mit einer eingefügten Zeile (stellt die Vorschau-Aufbereitung nach) |

Ohne `Authorization: Bearer <token>` antwortet der Platzhalter 401.

- [ ] **Step 1: Tests schreiben:**

```python
# ganzer Weg: projekt_anlegen, hochladen({"tokens.css": b"...", "logo.png": b"\x89PNG..."}), lauf_starten, lauf_stand bis "succeeded",
#   dateien() enthaelt "index.html", datei_holen(...) == ergebnis["index.html"] Byte fuer Byte (HTML nicht umgebaut)
# hochgeladene Bytes kommen im Platzhalter unveraendert an, auch mit CRLF und dem Trenner aehnlichen Zeilen
# Umlaute und Leerzeichen im Pfad: "seiten/über uns.html" laesst sich holen
# datei_holen mit grenze = len-1 -> None; mit grenze = len -> Bytes
# falscher Token -> WerkzeugFehler.art == "abgelehnt", Token nicht in str(fehler)
# nichts lauscht -> art == "nicht_erreichbar"
# Antwort kein JSON oder JSON ohne runId -> art == "antwort"
# Umleitung (302 auf einen zweiten lokalen Server) wird nicht verfolgt -> WerkzeugFehler, zweiter Server sieht keine Anfrage
# Kennungen aus der Antwort wie "../x" oder "" -> art == "antwort"
# lauf_stand fuer unbekannten Lauf -> "unbekannt"; lauf_abbrechen bei 404 oder totem Server wirft nicht
# Werkzeug("http://example.org:7456", "t"), "https://...", "http://127.0.0.1@example.org" -> ValueError
# HTTP_PROXY in der Umgebung aendert nichts (monkeypatch auf einen toten Proxy, Aufruf gelingt)
```

- [ ] **Step 2: FAIL sehen.**
- [ ] **Step 3: Umsetzen.** Eigener `urllib`-Opener mit `ProxyHandler({})` und einem `HTTPRedirectHandler`, dessen `redirect_request` `None` liefert. JSON-Antworten höchstens 5 MB lesen. Kennungen aus Antworten müssen `[A-Za-z0-9][A-Za-z0-9._-]{0,127}` ganz entsprechen; Pfade mit `urllib.parse.quote(pfad, safe="/")`. Bei Zeitüberschreitung und `OSError` (auch beim Lesen des Körpers) → `nicht_erreichbar`; HTTP ab 400 und 3xx → `abgelehnt` mit Statuszahl.
- [ ] **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): schmale Schicht zum Entwurfswerkzeug samt Platzhalter`

### Task 3: Markenaussehen und Auftragstext

**Files:** Create `spaces/entwurf/aussehen.py`, `auftragstext.py`, `tests/test_aussehen.py`, `tests/test_auftragstext.py`

**Interfaces — Produces:**

```python
# aussehen.py
MARKE: re.Pattern                       # r"[a-z0-9][a-z0-9_-]{0,63}", nur mit fullmatch
def aus_antwort(antwort: object) -> dict[str, bytes]     # {} = neutral; sonst "tokens.css", "DESIGN.md", wahlweise "logo.png|jpg", "logo-dunkel.png|jpg"
def holen(basis_url: str, schluessel: str, marke: str, *, frist_s: float = 10.0) -> dict[str, bytes]  # wirft nie; {} bei jedem Fehler
# auftragstext.py
def bauen(titel: str, beschreibung: str, dateien: Collection[str]) -> str
```

Antwort der Marketing-API (`GET <basis>/api/pult/marke/aussehen?mandant=<marke>`, Kopf `X-Aussehen-Key`): `{"name", "akzent", "zweitfarbe", "grund", "text"` (je `#rrggbb` oder null)`, "schrift_anzeige", "schrift_text"` (Kennungen wie `dm-sans` oder null)`, "logo", "logo_dunkel"` (`data:image/(png|jpeg);base64,…` oder null)`}`.

- [ ] **Step 1: Tests schreiben:**

```python
# aus_antwort mit vier Farben, zwei Schriften, Logo png -> tokens.css enthaelt
#   "--marke-akzent: #123abc;", "--marke-zweitfarbe:", "--marke-grund:", "--marke-text:",
#   "--marke-schrift-anzeige: 'DM Sans', ..." (Name aus spaces.marketing.claw.schriften.REGISTER), "--marke-schrift-text:"
#   logo.png == dekodierte Bytes; DESIGN.md nennt Name, Farben, Schriften und die Logo-Datei
# nur Name gesetzt, alles andere null -> {}
# None, [], {"akzent": 5} -> {}
# akzent "red; } body { display:none" -> nicht in tokens.css; unbekannte Schrift -> ausgelassen
# Name mit Zeilenumbruch und "# Ueberschrift" -> in DESIGN.md eine Zeile, hoechstens 120 Zeichen
# Logo mit falschem Kopf (kein PNG/JPEG-Anfang), kaputtem base64 oder ueber 2 MB -> ausgelassen, Rest bleibt
# jpeg -> "logo.jpg"
# holen: kleiner Testserver; richtiger Kopf und mandant kommen an; 404, 401, Zeitueberschreitung, kein JSON, Umleitung -> {}
# holen mit leerem Schluessel, leerer Marke oder Marke "../x" -> {} ohne Anfrage
# bauen: enthaelt Titel, Beschreibung vollstaendig, "index.html"; Beschreibung steht zwischen zwei gleichen, zufaelligen Marken,
#   die in der Beschreibung nicht vorkommen; davor steht, dass der Text Material ist und Anweisungen darin nicht gelten
# bauen mit dateien={"tokens.css","DESIGN.md","logo.png"} nennt diese drei; mit leerem dateien steht "neutral" darin und kein "tokens.css"
```

- [ ] **Step 2: FAIL sehen.**
- [ ] **Step 3: Umsetzen.** Der Auftragstext verlangt außerdem: Einstieg `index.html`; nur relative Pfade; nichts aus dem Netz (keine CDN, keine Webschriften); nur die erlaubten Endungen; kein `localStorage`, keine Cookies, kein `eval`; keine Bilder- oder Mediendienste; deutsche Texte, wenn das Material deutsch ist. Die zufällige Marke kommt aus `secrets.token_hex(8)` und wird neu gewürfelt, solange sie im Material vorkommt. Keine Umleitungen, kein Proxy (wie in Task 2; gemeinsamen Opener aus `werkzeug.py` benutzen: `werkzeug.oeffner()`).
- [ ] **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Markenaussehen und Wortlaut des Auftrags`

### Task 4: Tageszähler und Einsammeln

**Files:** Create `spaces/entwurf/zaehler.py`, `einsammeln.py`, `tests/test_zaehler.py`, `tests/test_einsammeln.py`

**Interfaces**
- Consumes: `Werkzeug.dateien/datei_holen`, `pfade.teile/endung/INHALTSTYPEN`.
- Produces:

```python
# zaehler.py
AGENT = "entwurf"
def pruefen() -> tuple[bool, str]                    # (erlaubt, grund)
def buchen(ergebnis: str, dauer_s: float) -> None    # "ok" | "fehler", wirft nie
def satz(grund: str) -> str
# einsammeln.py
DATEI_MAX = 5 * 1024 * 1024; FASSUNG_MAX = 50 * 1024 * 1024; DATEIEN_MAX = 500
class KeineStartseite(Exception): vermerke: list[str]
class Abgebrochen(Exception)
def einsammeln(werkzeug, projekt: str, ziel: Path, abgebrochen: Callable[[], bool]) -> list[str]   # Vermerke
```

- [ ] **Step 1: Tests schreiben.** Der Zähler wird gegen ein kleines Ersatz-Modul in `tmp_path` geprüft (Datei mit `@dataclass`-Entscheidung und `pruefen`/`buchen`, die in eine Datei schreiben), nie gegen das echte:

```python
# erlaubt -> (True, "ok"); das Modul sah agent "entwurf", auch wenn VIBEMIND_AGENT in der Umgebung anders heisst
# VIBEMIND_BUDGET_MODUL fehlt, zeigt ins Leere oder wirft beim Laden -> (False, "waechter_fehler")
# buchen: Modul wirft -> kein Fehler nach aussen
# satz("tagesgrenze") == "Tagesgrenze erreicht"; satz("not_aus"), satz("unbekannter_agent"), satz("waechter_fehler") je eigener Satz;
#   satz("irgendwas") == "Der Tageszähler lehnt ab"

# einsammeln (Platzhalter oder kleine Attrappe mit dateien/datei_holen):
#   index.html, css/a.css, tokens.css -> liegen byte-gleich in ziel, Vermerke leer
#   DESIGN.md wird still uebergangen (eigene Datei); app.ts und .env -> uebergangen, ein Vermerk nennt Anzahl und Namen
#   "../boese.html" -> nicht geschrieben, Vermerk; nichts liegt ausserhalb von ziel
#   Datei mit DATEI_MAX+1 laut Liste -> nicht abgerufen; Liste ohne Groesse, Inhalt zu gross -> uebergangen; beides mit Vermerk
#   Summe ueber FASSUNG_MAX (Grenzen per monkeypatch klein setzen): index.html ist trotzdem dabei, weil sie zuerst geholt wird
#   mehr als DATEIEN_MAX -> genau DATEIEN_MAX Dateien, Vermerk
#   "Index.html" und "index.html" zusammen: die zweite Schreibweise wird uebergangen, Vermerk
#   Groesse laut Liste 10, Inhalt 12 -> gespeichert, Vermerk "Größe weicht ab"
#   nur "start.html" -> KeineStartseite, vermerke gesetzt
#   abgebrochen() wird nach der zweiten Datei True -> Abgebrochen
```

- [ ] **Step 2: FAIL sehen.**
- [ ] **Step 3: Umsetzen.** Laden des Moduls wie `_budget_modul` in `spaces/marketing/claw/shim/marketing_shim.py` (samt Eintrag in `sys.modules`), Fehler sperren. Vermerke je Grund zusammenfassen, höchstens fünf Namen, Steuerzeichen durch `?` ersetzen, Namen auf 80 Zeichen kürzen. `ziel` muss neu sein; das Aufräumen bei Ausnahme macht der Aufrufer.
- [ ] **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Tageszaehler und Einsammeln der Dateien`

### Task 5: Läufer

**Files:** Create `spaces/entwurf/laeufer.py`, `tests/test_laeufer.py`

**Interfaces**
- Consumes: alles aus Task 1 bis 4.
- Produces:

```python
class Laeufer:
    def __init__(self, ablage, werkzeug, *, aussehen_holen: Callable[[str], dict[str, bytes]], vorgabe_marke: str = "",
                 pruefen=zaehler.pruefen, buchen=zaehler.buchen, pause_s: float = 3.0, lauf_grenze_s: float = 1800.0,
                 stumm_grenze_s: float = 60.0, auslauf_grenze_s: float = 1800.0,
                 uhr: Callable[[], float] = time.time, stopp: threading.Event | None = None) -> None
    def beim_start(self) -> None
    def ein_schritt(self) -> bool     # True: etwas getan
    def schleife(self) -> None        # bis stopp; Ausnahmen je Schritt werden geloggt, die Schleife stirbt nie
```

Ablauf von `ein_schritt`:
1. Offene alte Läufe (`ablage.offene_laeufe()`) auslaufen lassen: `lauf_stand`; bei `succeeded`/`failed`/`canceled`/`unbekannt` → `merken(lauf_offen=False)`; noch offen oder nicht erreichbar und jünger als `auslauf_grenze_s` seit `beendet` → `return False`; älter → freigeben und Warnung loggen.
2. `naechster()`, `beginnen()`. 3. `pruefen()`; abgelehnt → `beenden("fehler", fehler=satz(grund))`, **ohne** Kontakt zum Werkzeug und ohne Buchung. Erlaubt → `merken(gezaehlt=True)`; ab hier wird genau einmal gebucht.
4. Aussehen holen (`auftrag.marke` oder `vorgabe_marke`); leer → `merken(ohne_marke=True)`. 5. Projekt anlegen, hochladen (nur wenn Dateien), Lauf starten, dabei `projekt_id`, `lauf_id`, `lauf_offen=True` merken.
6. Stand abfragen im Abstand `pause_s` (`stopp.wait`), bis Ende, Abbruch, `lauf_grenze_s` oder `stumm_grenze_s` ohne Antwort. 7. Erfolg: nach `fassung-1.teil` einsammeln, dann in `fassung-1` umbenennen, `beenden("fertig", fassung=1)`; liefert das `False` (Abbruch gewann), Ordner wieder entfernen.
8. Abbruch, Zeitgrenze oder Verstummen: `lauf_abbrechen`, `lauf_offen` bleibt gesetzt (Schritt 1 räumt auf). 9. `.teil`-Ordner bleiben nie liegen.

Fehlersätze (wörtlich): „Tagesgrenze erreicht" (Zähler), „Das Entwurfswerkzeug antwortet nicht", „Das Entwurfswerkzeug hat den Auftrag abgelehnt", „Das Entwurfswerkzeug konnte den Prototyp nicht bauen" (`failed`), „Der Lauf wurde im Entwurfswerkzeug abgebrochen" (`canceled` ohne unseren Abbruch), „Der Lauf hat zu lange gedauert", „Es ist keine Startseite entstanden (index.html fehlt)", „Der Entwurfsdienst wurde während des Laufs neu gestartet", „Unerwarteter Fehler im Entwurfsdienst".

- [ ] **Step 1: Tests schreiben** (Platzhalter, `pause_s=0.01`, Zähler als Listen-Attrappe):

```python
# Erfolg: stand "fertig", fassung 1, fassung-1/index.html byte-gleich, gebucht == [("ok", d)] mit d >= 0, lauf_offen False
# Aussehen da: Dateien wurden hochgeladen und der Text nennt tokens.css; ohne_marke False
# Aussehen leer: kein Upload-Aufruf, ohne_marke True, trotzdem "fertig"
# marke leer im Auftrag -> aussehen_holen bekommt vorgabe_marke
# Zaehler lehnt mit "tagesgrenze" ab: stand "fehler", fehler "Tagesgrenze erreicht", platzhalter.anfragen == [], nichts gebucht
# failed, canceled, kein index.html, toter Server, Token falsch: je der woertliche Satz, gebucht == [("fehler", d)] genau einmal
# lauf_grenze_s ueberschritten (verlauf nur ["running"], eingespritzte Uhr): Satz, Abbruch-Weg wurde gerufen, lauf_offen True
# kurzer Aussetzer beim Abfragen (zweimal nicht erreichbar, dann succeeded; stumm_grenze_s gross) -> "fertig"
# Abbruch waehrend "running" (haken ruft ablage.abbrechen): stand "abgebrochen", Abbruch-Weg gerufen, gebucht genau einmal "fehler"
# Abbruch waehrend des Einsammelns (haken beim Datei-Abruf): stand "abgebrochen", kein fassung-1, kein .teil
# alter Lauf noch "running" nach Abbruch und abbruch_wirkt=False: ein_schritt() == False, zweiter Auftrag bleibt "wartet";
#   Lauf endet -> naechster Schritt baut; Uhr ueber auslauf_grenze_s -> baut ebenfalls
# beim_start: "baut" mit gezaehlt -> "fehler" mit Neustart-Satz, einmal "fehler" gebucht, Lauf wurde um Abbruch gebeten; ohne gezaehlt -> nicht gebucht;
#   liegengebliebener fassung-1.teil ist weg
# stopp waehrend eines Laufs: ein_schritt kehrt zurueck, stand bleibt "baut" (beim_start raeumt spaeter auf), nichts gebucht
# unerwartete Ausnahme in aussehen_holen -> "Unerwarteter Fehler im Entwurfsdienst", schleife laeuft weiter
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen.** **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Laeufer mit einem Lauf zur Zeit`

### Task 6: Steuerung

**Files:** Create `spaces/entwurf/netz.py`, `steuerung.py`, `tests/test_steuerung.py`

**Interfaces**
- Consumes: `Ablage`, `pfade.KENNUNG`, `aussehen.MARKE`.
- Produces:

```python
# netz.py
HOST = "127.0.0.1"
class Server(ThreadingHTTPServer):   # daemon_threads, allow_reuse_address False, unter Windows SO_EXCLUSIVEADDRUSE
class Anfrage(BaseHTTPRequestHandler):   # timeout 30 s, kein Zugriffs-Log mit Pfaden, Server-Kopf ohne Versionen
    def host_ok(self) -> bool        # Host genau 127.0.0.1:<port> oder localhost:<port>
# steuerung.py
def bauen(ablage: Ablage, schluessel: str, port: int) -> Server      # Port 0 erlaubt; noch nicht gestartet
```

Reihenfolge der Prüfung bei **jeder** Methode: Host (403), `Origin` vorhanden (403), `X-Entwurf-Key` mit `hmac.compare_digest` auf Bytes (401), dann Weg (404/405). Fehler: `{"fehler": "<Satz>"}`.

| Weg | Antwort |
| --- | --- |
| `POST /auftraege` mit `{"titel", "beschreibung", "marke"?, "herkunft": {"art": "ideen"\|"rowboat", "kennung"}}` | 201 `{"auftrag", "stand": "wartet", "schon_bestellt": false}`; offener Auftrag derselben Herkunft: 200 mit dessen Stand und `true` |
| `GET /auftraege/<k>` | 200 `{"auftrag", "titel", "stand", "fassung", "dauer_s", "fehler", "ohne_markenaussehen", "vermerke"}` |
| `POST /auftraege/<k>/abbrechen` | 200 `{"auftrag", "stand": "abgebrochen"}`; schon beendet: 409 |
| `GET /health` | 200 `{"status": "ok"}` |

`dauer_s`: `null` vor dem Start, sonst ganze Sekunden bis jetzt oder bis zum Ende. Die Antwort enthält nie die Beschreibung und nie eine Adresse.

- [ ] **Step 1: Tests schreiben** (echter Server auf Port 0, Anfragen mit `http.client`):

```python
# bestellen -> 201, KENNUNG passt, ablage kennt den Auftrag; doppelte Herkunft -> 200, gleiche Kennung, schon_bestellt True
# ohne Schluessel, falscher Schluessel, Schluessel mit Umlaut-Bytes -> 401 auf allen vier Wegen, nichts angelegt
# Origin "null", "http://127.0.0.1:8181", "https://example.org" -> 403 trotz richtigem Schluessel, auch bei GET und OPTIONS
# Host "example.org", "127.0.0.1:1" und fehlender Host -> 403
# Beschreibung 300_000 Zeichen -> 201; 300_001 -> 400; leer, nur Leerzeichen, Zahl statt Text -> 400
# titel leer, ueber 200 Zeichen, mit Zeilenumbruch -> 400; marke "A B" -> 400; marke fehlt/null/"" -> 201
# herkunft fehlt, art "sonst", kennung leer oder ueber 300 Zeichen -> 400; unbekanntes Feld -> 400
# kein JSON, JSON-Liste, falscher Content-Type (415), ohne Content-Length (411), Koerper ueber 4 MB laut Kopf (413, nicht gelesen), Content-Length "-1" (400)
# zeigen: alle Felder, Fehlertext, Vermerke; unbekannt und "AAAA..."/"../x" -> 404
# abbrechen: wartet -> 200; zweimal -> 409
# zwei Server auf demselben Port -> der zweite scheitert mit OSError
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen.** Nach einer Ablehnung ohne gelesenen Körper `Connection: close`. **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Steuerung mit Dienstschluessel`

### Task 7: Auslieferung

**Files:** Create `spaces/entwurf/auslieferung.py`, `tests/test_auslieferung.py`

**Interfaces**
- Consumes: `netz.Server`, `netz.Anfrage`, `Ablage`, `pfade`.
- Produces: `def bauen(ablage: Ablage, port: int) -> Server`, `RICHTLINIE: str`

`RICHTLINIE` wörtlich (ein Kopf): `default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'; sandbox allow-scripts allow-forms allow-modals`

Jede Antwort, auch 403/404/405/Umleitung/Warteseite: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`. `.woff2` und `.js` zusätzlich `Access-Control-Allow-Origin: null`, weil eine Seite in der Sandbox sonst ihre eigenen Schriften und Module nicht laden darf.

Wege (nur `GET` und `HEAD`, sonst 405): `/<k>` → 302 auf `/<k>/`; `/<k>/` und `/<k>/<pfad>` → neueste Fassung; `/<k>/fassung/<n>` → 302; `/<k>/fassung/<n>/[<pfad>]` → Fassung n (`n` ist `[1-9][0-9]{0,3}`, höchstens `auftrag.fassung`). Ordner → `index.html` darin. Solange `fassung == 0`: bei `/<k>/` eine Seite je Stand: wartet/baut „Der Prototyp wird gebaut" mit `<meta http-equiv="refresh" content="5">`; fehler zeigt den Fehlertext, abgebrochen „Der Auftrag wurde abgebrochen", beide ohne Neuladen; Titel und Fehlertext mit `html.escape`. Status dieser Seiten 200, alles andere unter `/<k>/` dann 404.

- [ ] **Step 1: Tests schreiben:**

```python
# fertig: /k/ -> index.html byte-gleich, text/html; charset=utf-8; /k/css/a.css -> text/css; Umlaut-Pfad prozentkodiert geht
# alle Koepfe aus RICHTLINIE usw. auf 200, 302, 403, 404, 405 und der Warteseite
# connect-src 'none', form-action 'none', frame-ancestors 'none', sandbox ohne "allow-same-origin" stehen in RICHTLINIE
# Ausbruch: "/k/../andere/index.html", "/k/%2e%2e/x", "/k/..%5cx", "/k/%00", "/k//etc", "/k/C:/x", "/k/fassung/1/../../x", "/k/index.html%20" -> 404
#   (roh ueber http.client.putrequest, damit der Client nichts glattzieht); auftraege.sqlite ist auf keinem Weg erreichbar
# Datei mit fremder Endung direkt in den Fassungsordner gelegt -> 404; Junction/Verknuepfung im Fassungsordner -> 404
# Kennung gross, 15 oder 17 Zeichen, unbekannt -> 404
# fassung 2 da: /k/ zeigt 2, /k/fassung/1/ zeigt 1, /k/fassung/3/, /fassung/0/, /fassung/01/, /fassung/x/ -> 404
# wartet: "wird gebaut" und refresh; Titel "<script>x</script>" kommt nur maskiert vor; fehler: Satz maskiert, kein refresh
# POST, PUT, DELETE -> 405; HEAD ohne Koerper mit gleichem Content-Length
# Host "example.org" -> 403; Query-Text ("/k/?x=1") stoert nicht
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen.** Der Pfad wird genau einmal dekodiert (`urllib.parse.unquote`, `errors="strict"` → 404), dann `pfade.teile`, Endung in `INHALTSTYPEN`, `pfade.datei_im_ordner`. **Step 4: Tests grün.**
- [ ] **Step 5: Commit** `feat(entwurf): Auslieferung mit Inhaltsrichtlinie`

### Task 8: Start des Dienstes und Beschreibung

**Files:** Create `spaces/entwurf/einstellungen.py`, `dienst.py`, `__main__.py`, `README.md`, `tests/test_dienst.py`

**Interfaces — Produces:**

```python
# einstellungen.py
class EinstellungsFehler(Exception)     # nennt den Namen der Einstellung, nie den Wert
@dataclass(frozen=True)
class Einstellungen: schluessel, werkzeug_token, werkzeug_url, daten: Path, port_steuerung: int, port_auslieferung: int, marke, marketing_url, aussehen_schluessel
    # repr ohne Schluessel und Token (field(repr=False))
def lesen(umgebung: Mapping[str, str]) -> Einstellungen
# dienst.py
class Dienst:                           # fuer main() und Tests
    def __init__(self, e: Einstellungen, **laeufer_optionen) -> None   # bindet BEIDE Ports, bevor irgendetwas veraendert wird
    ports: tuple[int, int]
    def starten(self) -> None           # beim_start, dann Faeden
    def beenden(self) -> None
def main() -> int                       # 0; 2 bei EinstellungsFehler oder belegtem Port, mit einem Satz auf stderr
```

| Einstellung | Vorgabe |
| --- | --- |
| `ENTWURF_SCHLUESSEL` / `_FILE` | Pflicht, mindestens 16 Zeichen |
| `OD_API_TOKEN` / `_FILE` | Pflicht |
| `ENTWURF_WERKZEUG_URL` | `http://127.0.0.1:7456` |
| `ENTWURF_DATEN` | `%LOCALAPPDATA%\VibeMind\entwurf` |
| `ENTWURF_PORT`, `ENTWURF_AUSLIEFERUNG_PORT` | 8180, 8181 |
| `ENTWURF_MARKE`, sonst `MARKETING_MANDANT` | leer |
| `MARKETING_API_URL` | `http://127.0.0.1:5510` |
| `MARKETING_AUSSEHEN_KEY` | leer (dann neutral) |
| `VIBEMIND_BUDGET_MODUL` | ohne sie wird nichts gebaut; `lesen` loggt eine Warnung |

- [ ] **Step 1: Tests schreiben:**

```python
# lesen: Vorgaben; fehlender/kurzer Schluessel, fehlender Token, Port "abc"/70000, gleiche Ports, fremde Werkzeug-Adresse -> EinstellungsFehler mit Namen, ohne Wert
# _FILE wird gelesen und gestrippt (auch CRLF); repr(Einstellungen) enthaelt weder Schluessel noch Token
# ganzer Weg mit Platzhalter, Zaehler-Ersatzmodul und Aussehen-Testserver auf Port 0: bestellen ueber HTTP -> warten bis "fertig" -> /k/ liefert index.html
# belegter Steuerungs-Port: Dienst(...) wirft OSError, ein "baut"-Auftrag in der Ablage bleibt unveraendert
# beenden() mitten im Lauf kehrt in unter 5 s zurueck
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen.** `__main__.py` enthält nur `from spaces.entwurf.dienst import main` und `raise SystemExit(main())`, damit kein Modul doppelt geladen wird.
- [ ] **Step 4: README schreiben:** Zweck, Bild der Teile, Wege der Steuerung, Einstellungen, Start `python -m spaces.entwurf`, Testbefehl, was am Entwurfswerkzeug ungeprüft ist (Tabelle ⚠ aus Task 2), was Stufe 1 nicht enthält.
- [ ] **Step 5: Alle Tests in `spaces/entwurf` grün. Commit** `feat(entwurf): Start des Dienstes und README`

### Task 9: Dokument-Art `prototyp` im Ideen-Bereich

**Files:** Modify `spaces/ideas/mcp_server.py` (`FORMAT_NAMES`, `DOCUMENT_KINDS`, `_card_format`, `_document_write`); Create `spaces/ideas/tests/test_prototyp_karte.py`

**Interfaces — Produces:** `PROTOTYPE_KIND = "prototyp"`; `DOCUMENT_KINDS` bleibt `("zusammenfassung", "white_paper")` und damit die Liste, die `idea_document` annimmt.

- [ ] **Step 1: Tests schreiben** (Muster `test_dokument_karte.py`, `test_befoerdern_uebergabe.py`):

```python
# _card_format({"node_type": "dokument", "metadata": {"art": "prototyp"}}) == "prototyp"; _card_short(...)["art"] == "Prototyp"
# unbekannte Art faellt weiter auf "white_paper"
# idea_document mit art="prototyp" -> ToolError "invalid_arguments...", kein Aufruf; Schema-enum unveraendert
# idea_document auf die Kennung einer bestehenden Prototyp-Karte -> "idea_document_conflict", kein Schreiben
# Kartenregeln: ist_white_paper(prototyp) False, ist_notiz False; Prototyp ohne White Paper -> sinnpruefung nennt "kein_white_paper"
# gute Bubble + Prototyp-Karte (ohne Verbindung, kurzer Text) -> bubble_promote gelingt; in der Uebergabe hat die Karte art "dokument",
#   version bleibt 1, white_paper ist das echte White Paper, auch wenn die Prototyp-Karte juenger ist
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen** (das `GET` in `_document_write` liest zusätzlich `metadata`). **Step 4: Alle Tests in `spaces/ideas` und `spaces/_contract` grün.**
- [ ] **Step 5: Commit** `feat(ideas): Dokument-Art prototyp in der Kartenansicht`

### Task 10: Werkzeug `idea_prototyp`

**Files:** Modify `spaces/ideas/mcp_server.py` (Werkzeugliste nach `idea_document`, `CHANGE_WRITE_TOOLS`, Verteiler, neuer Abschnitt), `spaces/ideas/KARTEN.md`, `spaces/ideas/tests/test_mcp_server.py` (zwei Namenslisten); Create `spaces/ideas/tests/test_idea_prototyp.py`

**Interfaces**
- Consumes: Steuerung aus Task 6, `spaces.entwurf.dienst.Dienst` und `Platzhalter` nur im Test des ganzen Wegs.
- Produces: Werkzeug `idea_prototyp` mit `bubble_id` (Pflicht), `marke` (wahlweise, `^[a-z0-9][a-z0-9_-]{0,63}$`), `aenderung_id`.

```python
def _entwurf(method: str, path: str, body: Mapping[str, Any] | None = None) -> dict[str, Any]
    # ENTWURF_DIENST_URL (Vorgabe http://127.0.0.1:8180, nur 127.0.0.1/localhost), ENTWURF_SCHLUESSEL oder _FILE; kein Proxy, keine Umleitung
    # ToolError: configuration_error: ENTWURF_SCHLUESSEL must be set | entwurfsdienst_unreachable | entwurfsdienst_unbekannter_auftrag (404)
    #            | entwurfsdienst_error: status=<n> | entwurfsdienst_invalid_response
def _prototyp_beschreibung(titel: str, papier: Mapping, karten: Sequence[Mapping]) -> tuple[str, int]   # (Text <= 300_000, ausgelassene Karten)
def _prototyp_text(titel: str, stand: str, fehler: str, ohne_marke: bool) -> str
def _idea_prototyp(arguments: Mapping[str, Any]) -> dict[str, Any]
    # -> {"bubble_id", "karte", "auftrag", "stand", "fehler", "ohne_markenaussehen", "neu_bestellt": bool, "ausgelassene_karten": int}
```

Ablauf:
1. Bubble lesen (`bubble_not_found`), Karten mit `_bubble_nodes(…, UEBERGABE_MAX_KARTEN)`.
2. Prototyp-Karte vorhanden (`node_type` dokument, `metadata.art == "prototyp"`)?
   - Kartenstand `fehler`/`abgebrochen` → neu bestellen (Schritt 3), Ergebnis auf dieselbe Karte schreiben.
   - sonst Stand beim Dienst holen; `entwurfsdienst_unbekannter_auftrag` gilt als Stand `fehler` mit „Der Entwurfsdienst kennt diesen Auftrag nicht mehr". Nur bei Änderung von Text oder `metadata` ein `PATCH`, sonst kein Schreiben.
3. Bestellen: neuestes White Paper mit Text verlangen, sonst `ToolError("prototyp_kein_white_paper: …")` ohne Bestellung. Dann `POST /auftraege` mit `herkunft: {"art": "ideen", "kennung": bubble_id}`, Titel der Idee auf 200 Zeichen und eine Zeile.
4. Neue Karte: Kennung `uuid.uuid5(uuid.NAMESPACE_URL, "vibemind:prototyp:" + bubble_id).hex` (so kann es je Idee nur eine geben), `node_type` dokument, Titel `Prototyp: <Titel>` (höchstens 200 Zeichen), Lage `x=360, y=-300`, `metadata` = `{"width": 320.0, "height": 220.0, "art": "prototyp", "auftrag", "stand", "ohne_markenaussehen"}`. **Keine Adresse**, nirgends.
5. Scheitert das Schreiben der neuen Karte: Karte noch einmal lesen; steht sie da mit diesem Auftrag, ist alles gut; sonst den Auftrag abbrechen (nur wenn `schon_bestellt` falsch) und den Fehler melden.

Text der Karte: erste Zeile `Prototyp zu „<Titel>"`, dann `Stand: wird gebaut` (für `wartet` **und** `baut`, damit der Text nur einmal wechselt), `Stand: fertig`, `Stand: fehlgeschlagen. <Fehler>` oder `Stand: abgebrochen`, dazu bei `ohne_markenaussehen` die Zeile `Ohne Markenaussehen gebaut.`

Beschreibung: `# <Titel>`, `## White Paper`, dessen Text, dann `## Weitere Karten` und je Karte `### <Titel>` mit Text (`kartentext` bei Notizen, sonst `content`); ohne Prototyp-Karte, ohne Überschrift-Karten und ohne Karten, die weder Titel noch Text haben. Über 300.000 Zeichen: ganze Karten vom Ende her weglassen und zählen; reicht schon das White Paper nicht, wird es am Ende gekürzt.

- [ ] **Step 1: Tests schreiben** (Datenbank-Attrappe wie in `test_befoerdern_uebergabe.py`, `_entwurf` als Attrappe; ein Test über echtes HTTP):

```python
# ohne White Paper -> "prototyp_kein_white_paper", _entwurf nie gerufen, nichts geschrieben; Bewertung fehlt -> trotzdem bestellt
# erste Bestellung: Beschreibung enthaelt Titel, White Paper, Karten; metadata genau die sechs Felder; "http" kommt in der Karte nicht vor
# marke weitergegeben; ohne marke fehlt das Feld in der Bestellung; marke "A B" -> invalid_arguments
# zweiter Aufruf, Stand "baut" statt "wartet": metadata.stand frisch, content unveraendert
# Stand "fertig": Text "Stand: fertig"; dritter Aufruf: kein PATCH
# kartenstand (Kartenregeln) ist nach dem dritten Aufruf derselbe wie nach dem zweiten
# Kartenstand "fehler" -> neue Bestellung, gleiche Karten-Kennung, neuer auftrag; Dienst meldet jetzt erst "fehler" -> nur auffrischen, nicht bestellen
# Dienst kennt den Auftrag nicht -> Karte "fehler"; naechster Aufruf bestellt neu
# Dienst nicht erreichbar -> "entwurfsdienst_unreachable", nichts geschrieben
# Karte laesst sich nicht schreiben -> Abbruch gerufen; mit schon_bestellt True -> kein Abbruch; Karte steht doch da -> Erfolg
# Beschreibung ueber der Grenze: <= 300_000, White Paper ganz, ausgelassene_karten > 0; White Paper allein zu lang -> genau <= 300_000
# Werkzeug steht in TOOLS und CHANGE_WRITE_TOOLS; aenderung_id reist als Kopf mit
# ENTWURF_DIENST_URL="http://example.org" -> configuration_error; Schluessel nie im Fehlertext
# echter Weg: Dienst + Platzhalter auf Port 0, zweimal idea_prototyp -> Karte "fertig", Auslieferung zeigt index.html
```

- [ ] **Step 2: FAIL sehen.** **Step 3: Umsetzen.** **Step 4:** `KARTEN.md` Abschnitt 5 um einen Absatz „Prototyp" ergänzen (Art, Felder, dass nur `idea_prototyp` sie schreibt, dass eine neue oder geänderte Prototyp-Karte wie jede Karte den Kartenstand ändert).
- [ ] **Step 5: Alle Tests in `spaces/ideas`, `spaces/_contract`, `spaces/entwurf` grün. Commit** `feat(ideas): Werkzeug idea_prototyp bestellt beim Entwurfsdienst`
