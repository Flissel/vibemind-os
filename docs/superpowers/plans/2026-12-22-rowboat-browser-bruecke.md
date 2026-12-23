# Browser-Brücke (Schritt 1: alles ohne das Fremdprogramm) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dienst am PC, Weiterleitung und Werkzeug der Zentrale für die Browser-Brücke bauen, mit Tests gegen einen
Platzhalter, ohne das Programm Browser MCP zu laden.

**Architecture:** Wie die PC-Suche. Am PC ein Dienst nur aus der Standardbibliothek: HTTP-Annahme mit Schlüssel,
eine Erlaubnis-Stelle (Klassen der Befehle und Bestätigung in einem Fenster am PC), ein Kindprozess, mit dem er MCP
über stdio spricht. In der Zentrale eine Weiterleitung und ein neues Werkzeug `pc_browser` im Dienst
`vibemind-werkzeuge`.

**Tech Stack:** Python 3.11, nur Standardbibliothek am PC (`http.server`, `subprocess`, `tkinter`); in der Zentrale
FastMCP wie bisher; pytest.

**Spec:** `docs/superpowers/specs/2026-12-22-rowboat-browser-bruecke-design.md` (vom Betreiber freigegeben: Bestätigung
am PC, erst lesen, Klicken später). Dieser Plan deckt Schritt 1 der „Reihenfolge beim Bau“.

## Global Constraints

- Das Repo ist öffentlich: in Code, Tests, Doku und Commit-Nachrichten „Betreiber“ schreiben. Keine Namen, keine neuen
  Adressen oder Rechnernamen. Adressen kommen aus dem, was `pc_suche` schon festlegt, nie als neues Literal.
- Nichts aus dem Netz laden, kein `npm`, kein `npx`, kein `node`. Der echte Kindprozess ist in Schritt 1 nicht
  eingerichtet; alle Tests laufen gegen `tests/pc_browser_platzhalter.py`.
- Am PC nur Standardbibliothek. Kein `shell=True`.
- Nicht anfassen: `spaces/rowboat/rowboat/` (festgeschriebene Kopie), `spaces/rowboat/pc_suche/`, `compose.yml`,
  `werkzeuge-zugang-eintragen.sh`, alles außerhalb dieses Arbeitsbaums. Kein Push, kein Zusammenführen.
- Kein Test öffnet ein echtes Fenster und keiner bindet einen Port außerhalb von `127.0.0.1`.
- Schlüssel erscheinen nie in Ergebnis, Log oder Fehlermeldung. Fehler nennen nur den Ausnahme-Typ.
- Port des Dienstes: `8159`. Kopfzeile: `X-PC-Browser-Key`. Name im Tresor: `PC_BROWSER_KEY`.
- Grenzen: höchstens 10 Befehle je Aufruf, je Befehl 2000 Zeichen, `zweck` 1 bis 200 Zeichen; je Befehl 20 000
  Zeichen Ergebnis, je Aufruf 60 000; Bestätigung 60 s; Ausführung je Befehl 30 s; Weiterleitung 3 s Aufbau, 170 s
  Lesen; 15 Minuten = 900 s.
- Tests: `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe -m pytest <dateien> -q -p no:cacheprovider
  --basetemp <ordner auf C:>`, aus dem Wurzelordner des Arbeitsbaums. Ausgangsstand der fünf vorhandenen Dateien
  (`test_pc_suche`, `test_werkzeuge_relay`, `test_werkzeuge_server`, `test_werkzeuge_zugang_skript`,
  `test_zentrale_skill`): 173 bestanden, 1 übersprungen.
- Commits: Conventional Commits, je Aufgabe einer, nur die Dateien der Aufgabe, letzte Zeile
  `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.

## Review Focus

1. Ein Befehl mit Zeilenumbruch oder Steuerzeichen (`"snapshot\neval 1"`) schmuggelt einen zweiten Befehl am
   Klassen-Vergleich vorbei. Erwartet: der ganze Aufruf wird abgelehnt, ohne zu fragen. Test in Aufgabe 1.
2. `goto` mit `javascript:`, `file:`, `chrome:` oder mit Zugangsdaten in der Adresse (`https://nutzer:wort@host`).
   Erwartet: abgelehnt; im Log steht nie mehr als der Rechnername. Test in Aufgabe 1.
3. Der Fenster-Prozess stürzt ab, hängt oder gibt etwas Unbekanntes aus. Erwartet: gilt als nicht bestätigt, kein
   Befehl erreicht den Kindprozess. Test in Aufgabe 3.
4. Der Kindprozess schließt mitten im Aufruf, antwortet mit einem Fehler oder mit etwas, das kein Text ist. Erwartet:
   saubere Meldung, kein Hängen, Neustart beim nächsten Aufruf. Test in Aufgabe 2.
5. Ein zweiter Aufruf kommt, während das Fenster noch offen ist. Erwartet: sofort „beschäftigt“, kein zweites Fenster.
   Test in Aufgabe 4.

## Dateien

| Datei | Aufgabe | Zweck |
|---|---|---|
| `spaces/rowboat/pc_browser/pcb_befehle.py` | 1 | Befehle prüfen und einordnen, Ergebnis kürzen und Werte ausblenden. Rein, ohne Ein- und Ausgabe. |
| `spaces/rowboat/pc_browser/pcb_kind.py` | 2 | Kindprozess starten, MCP über stdio sprechen, beenden. |
| `spaces/rowboat/tests/pc_browser_platzhalter.py` | 2 | Platzhalter-Programm, das MCP über stdio spricht. |
| `spaces/rowboat/pc_browser/pcb_erlaubnis.py` | 3 | Die eine Stelle, die erlaubt: Klassen, Einstellung „handeln“, 15 Minuten, Frage ans Fenster. |
| `spaces/rowboat/pc_browser/pcb_fenster.py` | 3 | Das Fenster am PC als eigener Prozess. |
| `spaces/rowboat/pc_browser/pc_browser.py` | 4 | Dienst: Ablauf eines Aufrufs, HTTP-Annahme, Start. |
| `spaces/rowboat/pc_browser/pc_browser_aufgabe.ps1` | 4 | Windows-Aufgabe anlegen, stoppen, entfernen. Wird hier nicht ausgeführt. |
| `spaces/rowboat/deploy/headless/werkzeuge/pc_browser_relay.py` | 5 | Weiterleitung der Zentrale zum PC. |
| `spaces/rowboat/deploy/headless/werkzeuge/server.py` | 5 | Werkzeug `pc_browser`. |
| `spaces/rowboat/deploy/headless/skills/zentrale-werkzeuge/SKILL.md`, `deploy/headless/README.md` | 5 | Anleitung für den Agenten, Beschreibung des Dienstes. |

Modulnamen tragen das Präfix `pcb_`, weil die Tests die Ordner in `sys.path` einhängen und nackte Namen mit anderen
Testmodulen kollidieren. Der Dienst wird als Datei gestartet (nicht per `-m`), Geschwister-Module importiert er direkt.

---

### Task 1: Befehle einordnen, Ergebnis säubern

**Files:**
- Create: `spaces/rowboat/pc_browser/pcb_befehle.py`
- Test: `spaces/rowboat/tests/test_pc_browser_befehle.py`

**Interfaces:**
- Produces:
  - `MAX_BEFEHLE = 10`, `MAX_BEFEHL_ZEICHEN = 2000`, `MAX_ZWECK_ZEICHEN = 200`, `MAX_ERGEBNIS_ZEICHEN = 20_000`,
    `MAX_AUFRUF_ZEICHEN = 60_000`
  - `KLASSEN: dict[str, str]`, erstes Wort (klein) nach Klasse: `snapshot`, `find`, `get` → `"lesen"`; `goto` →
    `"oeffnen"`; `click`, `fill`, `type`, `press`, `dialog` → `"handeln"`; `eval`, `upload`, `download`, `pdf`,
    `screenshot`, `console`, `requests`, `tab`, `browser` → `"gesperrt"`. Alles andere ist `"unbekannt"`.
  - `@dataclass(frozen=True) class Befehl: text: str; wort: str; klasse: str; ziel: str | None` (`ziel` = Rechnername
    bei `goto`, sonst `None`)
  - `class Abgelehnt(ValueError)` mit Attribut `meldung: str`
  - `einordnen(befehle: object, zweck: object) -> tuple[list[Befehl], str]`: prüft Form und Grenzen, gibt die Befehle
    und den bereinigten Zweck zurück oder wirft `Abgelehnt`. Lehnt ab: keine Liste, leere Liste, mehr als 10, ein
    Eintrag ist kein Text, leer oder länger als 2000, ein Eintrag enthält ein Steuerzeichen (alles unter U+0020 und
    U+007F), Zweck kein Text, leer oder länger als 200, ein Befehl der Klasse `gesperrt` oder `unbekannt`
    (Meldung genau `Dieser Befehl ist über die Brücke nicht erlaubt: <wort>.`), `goto` ohne Adresse, mit anderem Schema
    als `http`/`https`, ohne Rechnernamen oder mit Zugangsdaten in der Adresse. Befehle der Klasse `handeln` lässt
    `einordnen` durch; ob sie laufen dürfen, entscheidet Aufgabe 3.
  - `ausblenden(text: str) -> str`: ersetzt nur Werte, die wie ein Schlüssel aussehen, durch `[ausgeblendet]`; der Rest
    der Zeile bleibt. Als Wert gilt: eine der bekannten Formen (`sk-…`, `ghp_…`, `github_pat_…`, `xox?-…`, `AKIA…`,
    `AIza…`, `-----BEGIN … PRIVATE KEY`), ein `Bearer <wert>`, Zugangsdaten in `schema://nutzer:wort@`, und ein
    zusammenhängendes Wort aus mindestens 24 Zeichen aus `[A-Za-z0-9_\-+/=.]` mit mindestens einem Buchstaben und
    mindestens einer Ziffer, das auf eine Beschriftung mit `key`, `token`, `secret`, `passw` oder `schlüssel` und
    `:` oder `=` folgt (auch in der nächsten Zeile).
  - `kuerzen(text: str, grenze: int) -> tuple[str, bool]`
- Consumes: nichts.

- [ ] **Step 1: Write the failing tests** in `test_pc_browser_befehle.py` (`sys.path.insert(0, …/"pc_browser")`,
  Muster wie `tests/test_pc_suche.py`):

```python
def test_klassen():
    b, zweck = einordnen(["snapshot", "find Anmelden", "get title", "goto https://example.org/a?b=1"], " Titel lesen ")
    assert [x.klasse for x in b] == ["lesen", "lesen", "lesen", "oeffnen"]
    assert b[3].ziel == "example.org" and zweck == "Titel lesen"
    assert [x.klasse for x in einordnen(["CLICK 3", "fill 2 abc"], "z")[0]] == ["handeln", "handeln"]

@pytest.mark.parametrize("wort", ["eval", "upload", "download", "pdf", "screenshot", "console", "requests",
                                  "tab", "browser", "hover", "frei erfunden"])
def test_gesperrt_und_unbekannt(wort):
    with pytest.raises(Abgelehnt) as e:
        einordnen(["snapshot", f"{wort} x"], "z")
    assert e.value.meldung == f"Dieser Befehl ist über die Brücke nicht erlaubt: {wort.split()[0]}."

@pytest.mark.parametrize("befehle", [None, "snapshot", [], ["snapshot"] * 11, [1], [""], ["   "],
                                     ["x" * 2001], ["snapshot\neval 1"], ["snapshot\r"], ["get\ttitle\x00"]])
def test_form_abgelehnt(befehle):
    with pytest.raises(Abgelehnt):
        einordnen(befehle, "z")

@pytest.mark.parametrize("zweck", [None, "", "   ", "x" * 201, 5])
def test_zweck_abgelehnt(zweck):
    with pytest.raises(Abgelehnt):
        einordnen(["snapshot"], zweck)

@pytest.mark.parametrize("adresse", ["", "javascript:alert(1)", "file:///C:/x", "chrome://settings", "about:blank",
                                     "example.org", "https://", "https://nutzer:wort@example.org/", "ftp://example.org"])
def test_goto_abgelehnt(adresse):
    with pytest.raises(Abgelehnt):
        einordnen([f"goto {adresse}".strip()], "z")

def test_ausblenden_nur_werte():
    t = "API-Schlüssel: sk-abcDEF1234567890xyz\nToken\nA1b2C3d4E5f6G7h8I9j0K1l2M3\nName: Beispiel GmbH"
    r = ausblenden(t)
    assert "sk-abcDEF" not in r and "A1b2C3d4E5f6G7h8I9j0K1l2M3" not in r
    assert "API-Schlüssel:" in r and "Token" in r and "Name: Beispiel GmbH" in r and r.count("[ausgeblendet]") == 2
    assert ausblenden("Authorization: Bearer abc.def-ghi_123456") == "Authorization: Bearer [ausgeblendet]"
    assert ausblenden("Token-Verwaltung: hier neue Token anlegen") == "Token-Verwaltung: hier neue Token anlegen"

def test_kuerzen():
    assert kuerzen("abc", 3) == ("abc", False) and kuerzen("abcd", 3) == ("abc", True)
```

- [ ] **Step 2: Run** `pytest spaces/rowboat/tests/test_pc_browser_befehle.py -q`. Expected: FAIL beim Import
  (`No module named 'pcb_befehle'`).
- [ ] **Step 3: Implement** `pcb_befehle.py` nach dem Interfaces-Block. Rechnername über `urllib.parse.urlsplit`,
  klein geschrieben, ohne Port.
- [ ] **Step 4: Run** dieselbe Datei. Expected: alle bestanden.
- [ ] **Step 5: Commit** `feat(rowboat): Befehle der Browser-Bruecke einordnen und Ergebnis saeubern`.

---

### Task 2: Kindprozess über stdio

**Files:**
- Create: `spaces/rowboat/pc_browser/pcb_kind.py`
- Create: `spaces/rowboat/tests/pc_browser_platzhalter.py`
- Test: `spaces/rowboat/tests/test_pc_browser_kind.py`

**Interfaces:**
- Produces:
  - `class KindFehler(RuntimeError)` mit Attribut `art: str`, eines von `"start"`, `"zeit"`, `"beendet"`, `"antwort"`,
    `"werkzeug"`. Die Nachricht enthält nie Inhalte, nur die Art.
  - `class Kind`:
    - `__init__(self, befehl: Sequence[str], *, start_zeitlimit_s: float = 15.0)`
    - `laeuft(self) -> bool`
    - `rufen(self, werkzeug: str, argumente: dict, zeitlimit_s: float) -> str`: startet den Prozess bei Bedarf (samt
      `initialize` und `notifications/initialized`), sendet `tools/call`, gibt den zusammengefügten Text aller
      `content`-Teile vom Typ `text` zurück. `isError: true` oder ein JSON-RPC-Fehler → `KindFehler("werkzeug")`,
      kein Text-Teil → `KindFehler("antwort")`, Zeitlimit → `KindFehler("zeit")` und der Prozess wird beendet,
      geschlossene Ausgabe → `KindFehler("beendet")`. Nach jedem `KindFehler` außer `"werkzeug"` läuft der Prozess
      nicht mehr; der nächste `rufen` startet ihn neu.
    - `werkzeuge(self) -> list[str]` (Namen aus `tools/list`)
    - `stoppen(self) -> None`: beendet den Prozess samt Kindern; mehrfach aufrufbar.
  - Protokoll: JSON-RPC 2.0, ein Objekt je Zeile, UTF-8, `protocolVersion` `"2024-11-05"`, `clientInfo`
    `{"name": "pc-browser", "version": "1"}`. Zeilen ohne passende `id` (Meldungen des Programms) werden überlesen.
  - Start: `subprocess.Popen` mit Pipes für Ein- und Ausgabe, Fehlerausgabe nach `DEVNULL`, `close_fds=True`, unter
    Windows `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`. Beenden unter Windows über `taskkill /PID <pid> /T /F`
    (als Liste, ohne Shell), sonst `kill`.
  - `pc_browser_platzhalter.py`: spricht dasselbe Protokoll, kennt ein Werkzeug `browser` mit Argument `command`.
    Antwort je Befehl: `tab new` → `tab 1 offen`; `get title` → `Titel: Beispiel`; `get gross` → 50 000 mal `x`;
    `get haengen` → antwortet nie; `get sterben` → beendet sich ohne Antwort; `get fehler` → `isError: true`;
    `get kein-text` → ein `content`-Teil vom Typ `image`; alles andere → `ok: <befehl>`. (Die Sonderfälle hängen an
    `get`, damit sie in Aufgabe 4 die Klassen-Prüfung bestehen.) Schreibt vor der ersten Antwort eine Meldung ohne
    `id`. Mit `--protokoll <datei>` hängt es jeden empfangenen Befehl als Zeile an die Datei an, bevor es antwortet.
- Consumes: nichts.

- [ ] **Step 1: Write the failing tests** in `test_pc_browser_kind.py`. `K = lambda *a: Kind([sys.executable,
  str(PLATZHALTER), *a])`; jede Prüfung beendet ihr Kind in `finally`.

```python
def test_rufen_und_werkzeuge():
    k = K()
    assert not k.laeuft()
    assert k.rufen("browser", {"command": "get title"}, 10) == "Titel: Beispiel"
    assert k.laeuft() and k.werkzeuge() == ["browser"]

@pytest.mark.parametrize("befehl, art", [("get fehler", "werkzeug"), ("get kein-text", "antwort"),
                                         ("get sterben", "beendet")])
def test_fehlerarten(befehl, art):
    k = K()
    with pytest.raises(KindFehler) as e:
        k.rufen("browser", {"command": befehl}, 10)
    assert e.value.art == art and befehl not in str(e.value)

def test_zeitlimit_beendet_und_startet_neu():
    k = K()
    start = time.monotonic()
    with pytest.raises(KindFehler) as e:
        k.rufen("browser", {"command": "get haengen"}, 1.0)
    assert e.value.art == "zeit" and time.monotonic() - start < 6 and not k.laeuft()
    assert k.rufen("browser", {"command": "snapshot"}, 10) == "ok: snapshot"

def test_nach_werkzeugfehler_laeuft_es_weiter():
    k = K()
    with pytest.raises(KindFehler):
        k.rufen("browser", {"command": "get fehler"}, 10)
    assert k.laeuft()

def test_start_scheitert():
    with pytest.raises(KindFehler) as e:
        Kind(["C:/gibt/es/nicht.exe"]).rufen("browser", {"command": "x"}, 5)
    assert e.value.art == "start"

def test_stoppen_mehrfach():
    k = K(); k.rufen("browser", {"command": "snapshot"}, 10); k.stoppen(); k.stoppen()
    assert not k.laeuft()
```

- [ ] **Step 2: Run** die Datei. Expected: FAIL beim Import.
- [ ] **Step 3: Implement** Platzhalter und `pcb_kind.py`. Ein Lese-Thread legt Antwortzeilen in eine `queue.Queue`;
  `rufen` wartet darauf mit Zeitlimit. Eine Sperre macht `rufen` für mehrere Threads sicher.
- [ ] **Step 4: Run** die Datei. Expected: alle bestanden, danach läuft kein Platzhalter-Prozess mehr.
- [ ] **Step 5: Commit** `feat(rowboat): Kindprozess der Browser-Bruecke ueber stdio`.

---

### Task 3: Die Erlaubnis-Stelle und das Fenster

**Files:**
- Create: `spaces/rowboat/pc_browser/pcb_erlaubnis.py`
- Create: `spaces/rowboat/pc_browser/pcb_fenster.py`
- Test: `spaces/rowboat/tests/test_pc_browser_erlaubnis.py`

**Interfaces:**
- Consumes: `pcb_befehle.Befehl`.
- Produces in `pcb_erlaubnis.py`:
  - `FENSTER_FRIST_S = 60.0`, `FREIGABE_DAUER_S = 900.0`
  - `@dataclass(frozen=True) class Anfrage: zweck: str; befehle: tuple[str, ...]; ziele: tuple[str, ...]; mit_dauer: bool`
  - `Antwort = Literal["erlauben", "erlauben_15", "ablehnen", "keine_antwort"]`
  - `@dataclass(frozen=True) class Entscheid: erlaubt: bool; art: str; meldung: str`. `art` und `meldung` genau:
    `"erlaubt"`/`""`; `"abgelehnt"`/`"Am PC abgelehnt."`; `"keine_antwort"`/`"Am PC hat niemand bestätigt. Die Brücke
    geht nur, wenn jemand am PC sitzt."`; `"nicht_erlaubt"`/`"Klicken und Tippen ist über die Brücke noch
    ausgeschaltet."`
  - `class Erlaubnis`:
    - `__init__(self, fragen: Callable[[Anfrage], str], *, handeln_an: Callable[[], bool],
      uhr: Callable[[], float] = time.monotonic)`
    - `entscheiden(self, befehle: Sequence[Befehl], zweck: str) -> Entscheid`
  - Regeln von `entscheiden`, in dieser Reihenfolge:
    1. Enthält der Aufruf `handeln` und `handeln_an()` ist falsch → `nicht_erlaubt`, ohne zu fragen.
    2. Enthält er kein `handeln` und läuft eine 15-Minuten-Freigabe → `erlaubt`, ohne zu fragen.
    3. Sonst `fragen(Anfrage(…, mit_dauer=<kein handeln im Aufruf>))`. `erlauben` → `erlaubt`. `erlauben_15` →
       `erlaubt`, und nur wenn `mit_dauer` wahr war, beginnt die Freigabe (`uhr() + 900`). `ablehnen` → `abgelehnt`
       und eine laufende Freigabe endet. Jede andere Rückgabe und jede Ausnahme von `fragen` → `keine_antwort`.
  - `einstellung_handeln(datei: Path) -> bool`: wahr nur, wenn die Datei lesbares JSON ist und genau
    `{"handeln": true}` enthält (weitere Schlüssel erlaubt). Fehlt sie oder ist sie kaputt: falsch.
  - `fragen_im_prozess(anfrage: Anfrage, *, befehl: Sequence[str], frist_s: float = FENSTER_FRIST_S,
    nachlauf_s: float = 5.0) -> str`: startet `befehl` als eigenen Prozess, schreibt die Anfrage als eine JSON-Zeile
    in dessen Eingabe (Schlüssel `zweck`, `befehle`, `ziele`, `mit_dauer`, `frist_s`), wartet höchstens
    `frist_s + nachlauf_s` Sekunden und gibt eine der vier Antworten zurück. Zeitüberschreitung (Prozess wird beendet), Exit-Code ungleich 0, leere oder unbekannte Ausgabe →
    `"keine_antwort"`.
- Produces in `pcb_fenster.py`:
  - `fenster_text(anfrage: dict) -> str`: der Text des Fensters: Zeile `Zweck: …`, dann die Befehle nummeriert, dann
    `Ziele: a, b` (entfällt ohne Ziele).
  - `main() -> int`: liest die JSON-Zeile von der Eingabe, zeigt mit `tkinter` ein Fenster im Vordergrund
    (`-topmost`), Titel `Rowboat möchte deinen Chrome benutzen`, Knöpfe `Erlauben`, `15 Minuten erlauben` (nur wenn
    `mit_dauer`), `Ablehnen`. Fokus und Eingabetaste liegen auf `Ablehnen`. Die Knöpfe sind in der ersten Sekunde
    gesperrt. Schließen des Fensters = `ablehnen`. Nach `frist_s` schließt es sich mit `keine_antwort`. Schreibt genau
    ein Wort auf die Ausgabe, Exit 0. Jede Ausnahme: nichts ausgeben, Exit 1.

- [ ] **Step 1: Write the failing tests** in `test_pc_browser_erlaubnis.py`. Hilfen: `B(text)` baut einen `Befehl`
  über `pcb_befehle.einordnen`; `Frager` merkt sich Anfragen und gibt eine vorgegebene Antwort; `Uhr` ist stellbar.

```python
def test_handeln_aus_fragt_nicht():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: False)
    assert e.entscheiden(B("click 3"), "z") == Entscheid(False, "nicht_erlaubt",
        "Klicken und Tippen ist über die Brücke noch ausgeschaltet.")
    assert f.anfragen == []

def test_erlauben_einmal_fragt_jedes_mal():
    f = Frager("erlauben"); e = Erlaubnis(f, handeln_an=lambda: False)
    assert e.entscheiden(B("goto https://example.org", "get title"), "Titel").erlaubt
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 2
    a = f.anfragen[0]
    assert (a.zweck, a.befehle, a.ziele, a.mit_dauer) == ("Titel", ("goto https://example.org", "get title"),
                                                         ("example.org",), True)

def test_15_minuten_nur_lesen_und_oeffnen_und_laeuft_ab():
    uhr = Uhr(100.0); f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True, uhr=uhr)
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 1
    uhr.t = 999.0
    assert e.entscheiden(B("goto https://example.org"), "z").erlaubt and len(f.anfragen) == 1
    assert e.entscheiden(B("click 1"), "z").erlaubt and len(f.anfragen) == 2 and f.anfragen[1].mit_dauer is False
    uhr.t = 1000.1
    assert e.entscheiden(B("snapshot"), "z").erlaubt and len(f.anfragen) == 3

def test_erlauben_15_bei_handeln_oeffnet_keine_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B("click 1"), "z"); e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 2

def test_ablehnen_beendet_freigabe():
    f = Frager("erlauben_15"); e = Erlaubnis(f, handeln_an=lambda: True)
    e.entscheiden(B("snapshot"), "z"); f.antwort = "ablehnen"
    assert e.entscheiden(B("click 1"), "z") == Entscheid(False, "abgelehnt", "Am PC abgelehnt.")
    f.antwort = "erlauben"; e.entscheiden(B("snapshot"), "z")
    assert len(f.anfragen) == 3

@pytest.mark.parametrize("antwort", ["keine_antwort", "", "ja", None, RuntimeError("x")])
def test_alles_andere_ist_keine_antwort(antwort):
    e = Erlaubnis(Frager(antwort), handeln_an=lambda: False)
    r = e.entscheiden(B("snapshot"), "z")
    assert (r.erlaubt, r.art) == (False, "keine_antwort") and r.meldung.startswith("Am PC hat niemand bestätigt.")

def test_einstellung_handeln(tmp_path):
    d = tmp_path / "e.json"
    assert einstellung_handeln(d) is False
    for inhalt, soll in [('{"handeln": true}', True), ('{"handeln": true, "x": 1}', True), ('{"handeln": "true"}', False),
                         ('{"handeln": 1}', False), ('{}', False), ('kaputt', False), ('[true]', False)]:
        d.write_text(inhalt, encoding="utf-8"); assert einstellung_handeln(d) is soll, inhalt

@pytest.mark.parametrize("skript, soll", [
    ("import sys; sys.stdin.readline(); print('erlauben')", "erlauben"),
    ("import sys; sys.stdin.readline(); print('erlauben_15')", "erlauben_15"),
    ("print('ablehnen')", "ablehnen"),
    ("print('vielleicht')", "keine_antwort"),
    ("print('erlauben'); raise SystemExit(1)", "keine_antwort"),
    ("raise RuntimeError('x')", "keine_antwort"),
    ("import time; time.sleep(60)", "keine_antwort"),
])
def test_fragen_im_prozess(skript, soll):
    a = Anfrage("z", ("snapshot",), (), True)
    start = time.monotonic()
    assert fragen_im_prozess(a, befehl=[sys.executable, "-c", skript], frist_s=2.0, nachlauf_s=0.0) == soll
    assert time.monotonic() - start < 8

def test_fragen_im_prozess_uebergibt_die_anfrage(tmp_path):
    ziel = tmp_path / "anfrage.json"
    skript = f"import sys, pathlib; pathlib.Path({str(ziel)!r}).write_text(sys.stdin.readline(), encoding='utf-8'); print('ablehnen')"
    fragen_im_prozess(Anfrage("Titel", ("goto https://example.org",), ("example.org",), True),
                      befehl=[sys.executable, "-c", skript], frist_s=3.0)
    assert json.loads(ziel.read_text(encoding="utf-8")) == {"zweck": "Titel", "befehle": ["goto https://example.org"],
                                                            "ziele": ["example.org"], "mit_dauer": True, "frist_s": 3.0}

def test_fenster_text():
    assert pcb_fenster.fenster_text({"zweck": "Titel", "befehle": ["goto https://example.org", "get title"],
                                     "ziele": ["example.org"]}) == \
        "Zweck: Titel\n\n1. goto https://example.org\n2. get title\n\nZiele: example.org"
    assert pcb_fenster.fenster_text({"zweck": "z", "befehle": ["snapshot"], "ziele": []}) == "Zweck: z\n\n1. snapshot"
```

  Kein Test ruft `pcb_fenster.main()` auf.
- [ ] **Step 2: Run** die Datei. Expected: FAIL beim Import.
- [ ] **Step 3: Implement** beide Module. `tkinter` wird nur innerhalb von `main()` importiert.
- [ ] **Step 4: Run** die Datei. Expected: alle bestanden, es erschien kein Fenster.
- [ ] **Step 5: Commit** `feat(rowboat): Erlaubnis-Stelle der Browser-Bruecke mit Bestaetigung am PC`.

---

### Task 4: Der Dienst am PC

**Files:**
- Create: `spaces/rowboat/pc_browser/pc_browser.py`
- Create: `spaces/rowboat/pc_browser/pc_browser_aufgabe.ps1`
- Test: `spaces/rowboat/tests/test_pc_browser.py`

**Interfaces:**
- Consumes: `pcb_befehle.einordnen/ausblenden/kuerzen/Abgelehnt/Befehl` und die Grenzen (Aufgabe 1);
  `pcb_kind.Kind/KindFehler` (Aufgabe 2); `pcb_erlaubnis.Erlaubnis/Entscheid/einstellung_handeln/fragen_im_prozess`
  (Aufgabe 3). Aus dem Nachbarordner `pc_suche` nur lesend: `pc_suche.Einstellungen` (für die Vorgaben von `host`
  und `vm_ip`) und `pc_suche._tresor_laden`.
- Produces:
  - `PORT = 8159`, `KOPFZEILE = "X-PC-Browser-Key"`, `TRESOR_NAME = "PC_BROWSER_KEY"`, `BEFEHL_ZEITLIMIT_S = 30.0`,
    `MAX_KOERPER = 40_000`, `WERKZEUG = "browser"`, `ARGUMENT = "command"`, `TAB_NEU = "tab new"` (alle drei laut
    Doku von Browser MCP, in Schritt 2 am Programm zu prüfen; so im Kommentar vermerken)
  - `@dataclass(frozen=True) class Einstellungen: host: str; vm_ip: str; port: int = PORT`, dazu
    `einstellungen_vorgabe() -> Einstellungen`, das `host` und `vm_ip` aus `pc_suche.Einstellungen` übernimmt.
  - `class Dienst`:
    - `__init__(self, *, erlaubnis: Erlaubnis, kind: Kind | None, log: logging.Logger)`
    - `ausfuehren(self, befehle: object, zweck: object) -> dict`
    - `stoppen(self) -> None`
  - Ablauf von `ausfuehren`, in dieser Reihenfolge; jeder Ausstieg gibt `{"ok": False, "art": <art>, "meldung": <text>}`:
    1. Läuft schon ein Aufruf (auch wenn er gerade am Fenster wartet) → `art` `"beschaeftigt"`, Meldung
       `Der Browser ist beschäftigt – gleich noch einmal versuchen.`
    2. `einordnen` wirft `Abgelehnt` → `"nicht_erlaubt"`, Meldung aus der Ausnahme.
    3. `kind is None` → `"nicht_eingerichtet"`, Meldung `Browser MCP ist am PC nicht eingerichtet.`
    4. `erlaubnis.entscheiden` nicht erlaubt → `art` und `meldung` des Entscheids.
    5. Arbeits-Tab: Läuft der Kindprozess noch nicht oder wurde er seit dem letzten `TAB_NEU` neu gestartet, zuerst
       `TAB_NEU` senden. Scheitert das, weiter wie bei 6. Der Agent selbst kann `tab …` nie senden (Klasse gesperrt).
    6. Befehle der Reihe nach über `kind.rufen(WERKZEUG, {ARGUMENT: text}, BEFEHL_ZEITLIMIT_S)`. `KindFehler` beendet
       den Aufruf: Art `"start"` → `"nicht_eingerichtet"`; `"zeit"` → `"chrome_nicht_verbunden"`, Meldung `Chrome am PC
       ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden.`; alles andere → `"fehler"`, Meldung
       `Der Browser meldet einen Fehler bei: <wort>.` Schon gelesene Ergebnisse gehen in diesem Fall mit zurück
       (Schlüssel `ergebnisse`).
    7. Erfolg: `{"ok": True, "ergebnisse": [{"befehl": <text>, "text": <ausgeblendet, gekürzt>, "abgeschnitten":
       <bool>}, …], "abgeschnitten": <bool>}`. Zuerst `ausblenden`, dann je Befehl auf 20 000 kürzen; ist die Summe
       über 60 000, werden die letzten Texte weiter gekürzt und `abgeschnitten` ist wahr.
    - Log je Aufruf genau eine Zeile: Zahl der Befehle, Klassen, Ziele (nur Rechnernamen), Ausgang (`art` oder
      `erlaubt`). Nie Befehlstexte, Zweck, Adressen oder Ergebnisse.
  - `handler_bauen(einst: Einstellungen, schluessel: str, dienst: Dienst) -> type[BaseHTTPRequestHandler]`: wie
    `pc_suche.handler_bauen` (Absender nur `einst.vm_ip`, `hmac.compare_digest`, sonst 403 mit verworfenem Körper,
    kein Zugriffslog). `GET /health` → 200 `{"status": "ok", "eingerichtet": <bool>}`. `POST /befehle` mit JSON-Objekt
    bis `MAX_KOERPER` Bytes → 200 mit dem Ergebnis von `ausfuehren`; `art` `"beschaeftigt"` → 503 mit demselben
    Körper; unlesbarer Körper → 400 `{"ok": False, "meldung": "Anfrage nicht lesbar"}`. Alles andere 405.
  - `main(argv=None, *, tresor=None, schlafen=time.sleep, server_klasse=ThreadingHTTPServer) -> int`: wie
    `pc_suche.main` (Schlüssel bis zu 10 Versuche im Abstand von 30 s, Bindung bis zu 120 Versuche, Exit 2 ohne
    Schlüssel, 3 ohne Bindung). Baut `Erlaubnis(fragen=…fragen_im_prozess mit [sys.executable, <pcb_fenster.py>],
    handeln_an=…einstellung_handeln(<LOCALAPPDATA>/VibeMind/pc-browser/einstellungen.json))` und `Dienst(kind=None)`:
    In Schritt 1 ist kein Kindprozess eingerichtet. Schalter `--log <datei>`.
  - `pc_browser_aufgabe.ps1`: wie `pc_suche_aufgabe.ps1`, Aufgabe `VibeMind PC-Browser`, Schalter `-Install`,
    `-Remove`, `-Stop`, ohne Schalter Vordergrundlauf, Log `<VIBEMIND_ROOT>\logs\rowboat\pc_browser.log`. Im Kopf steht:
    Anlegen nur nach Betreiber-OK. Das Skript wird in diesem Plan nicht ausgeführt.

- [ ] **Step 1: Write the failing tests** in `test_pc_browser.py`. Hilfen: `kind()` baut ein `Kind` auf den
  Platzhalter mit `--protokoll <tmp>`; `Ja`/`Nein`/`Stumm` sind `Erlaubnis`-Platzhalter mit `entscheiden`, die sich
  Aufrufe merken; der HTTP-Test startet den Handler auf `127.0.0.1:0` mit `Einstellungen(host="127.0.0.1",
  vm_ip="127.0.0.1")` wie `test_pc_suche.py`.

```python
def test_erfolg_mit_arbeits_tab(tmp_path):
    d, protokoll = dienst(tmp_path, Ja())
    r = d.ausfuehren(["goto https://example.org", "get title"], "Titel")
    assert r == {"ok": True, "abgeschnitten": False, "ergebnisse": [
        {"befehl": "goto https://example.org", "text": "ok: goto https://example.org", "abgeschnitten": False},
        {"befehl": "get title", "text": "Titel: Beispiel", "abgeschnitten": False}]}
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "goto https://example.org", "get title", "snapshot"]

@pytest.mark.parametrize("erlaubnis, art", [(Nein(), "abgelehnt"), (Stumm(), "keine_antwort")])
def test_ohne_bestaetigung_erreicht_nichts_das_kind(tmp_path, erlaubnis, art):
    d, protokoll = dienst(tmp_path, erlaubnis)
    r = d.ausfuehren(["goto https://example.org"], "z")
    assert (r["ok"], r["art"]) == (False, art) and protokoll() == []

def test_gesperrt_fragt_nicht(tmp_path):
    e = Ja(); d, protokoll = dienst(tmp_path, e)
    r = d.ausfuehren(["snapshot", "tab list"], "z")
    assert r == {"ok": False, "art": "nicht_erlaubt", "meldung": "Dieser Befehl ist über die Brücke nicht erlaubt: tab."}
    assert e.aufrufe == [] and protokoll() == []

def test_nicht_eingerichtet_fragt_nicht():
    e = Ja(); d = Dienst(erlaubnis=e, kind=None, log=logging.getLogger("t"))
    assert d.ausfuehren(["snapshot"], "z") == {"ok": False, "art": "nicht_eingerichtet",
                                               "meldung": "Browser MCP ist am PC nicht eingerichtet."}
    assert e.aufrufe == []

def test_zweiter_aufruf_waehrend_das_fenster_offen_ist(tmp_path):
    e = Wartend(); d, _ = dienst(tmp_path, e)          # entscheiden() blockiert, bis e.frei gesetzt wird
    t = threading.Thread(target=d.ausfuehren, args=(["snapshot"], "z")); t.start(); e.gestartet.wait(5)
    assert d.ausfuehren(["snapshot"], "z")["art"] == "beschaeftigt" and len(e.aufrufe) == 1
    e.frei.set(); t.join(10)

def test_werkzeugfehler_bricht_ab_und_behaelt_den_tab(tmp_path):
    d, protokoll = dienst(tmp_path, Ja())
    r = d.ausfuehren(["snapshot", "get fehler", "get title"], "z")
    assert r == {"ok": False, "art": "fehler", "meldung": "Der Browser meldet einen Fehler bei: get.",
                 "ergebnisse": [{"befehl": "snapshot", "text": "ok: snapshot", "abgeschnitten": False}]}
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "snapshot", "get fehler", "snapshot"]

def test_zeitlimit_bricht_ab_und_neuer_tab_nach_neustart(tmp_path):
    d, protokoll = dienst(tmp_path, Ja(), befehl_zeitlimit_s=1.0)
    r = d.ausfuehren(["snapshot", "get haengen", "get title"], "z")
    assert (r["ok"], r["art"]) == (False, "chrome_nicht_verbunden")
    assert [x["befehl"] for x in r["ergebnisse"]] == ["snapshot"]
    d.ausfuehren(["snapshot"], "z")
    assert protokoll() == ["tab new", "snapshot", "get haengen", "tab new", "snapshot"]

def test_ausblenden_und_kuerzen(tmp_path):
    d, _ = dienst(tmp_path, Ja())
    r = d.ausfuehren(["get gross", "get gross", "get gross", "get gross"], "z")
    laengen = [len(x["text"]) for x in r["ergebnisse"]]
    assert laengen == [20000, 20000, 20000, 0] and r["abgeschnitten"] is True
    assert [x["abgeschnitten"] for x in r["ergebnisse"]] == [True, True, True, True]

def test_log_ohne_inhalte(tmp_path, caplog):
    d, _ = dienst(tmp_path, Ja())
    with caplog.at_level(logging.INFO):
        d.ausfuehren(["goto https://example.org/geheim?token=abc", "get title"], "Geheimer Zweck")
    text = caplog.text
    assert "example.org" in text and "oeffnen" in text and "lesen" in text
    assert "geheim" not in text.lower() and "token" not in text and "Titel: Beispiel" not in text

def test_http(tmp_path):
    # GET /health mit Schlüssel → {"status": "ok", "eingerichtet": True}
    # ohne Schlüssel, mit falschem Schlüssel → 403; POST /befehle erfolgreich → 200 und ok True;
    # POST mit unlesbarem Körper → 400; PUT → 405; Körper über MAX_KOERPER → 400
    ...

def test_main_ohne_schluessel_endet_mit_2():
    assert pc_browser.main([], tresor=lambda name: None, schlafen=lambda s: None) == 2

def test_main_fragt_den_richtigen_namen():
    namen = []
    pc_browser.main([], tresor=lambda n: namen.append(n), schlafen=lambda s: None)
    assert set(namen) == {"PC_BROWSER_KEY"}
```

  `test_http` schreibt der Umsetzer nach dem Kommentar aus, je Fall eine Prüfung von Status und Körper.
  `dienst(tmp_path, erlaubnis, befehl_zeitlimit_s=…)` darf das Zeitlimit je Befehl für den Test verkürzen; dafür
  bekommt `Dienst.__init__` den Parameter `befehl_zeitlimit_s: float = BEFEHL_ZEITLIMIT_S`.
- [ ] **Step 2: Run** die Datei. Expected: FAIL beim Import.
- [ ] **Step 3: Implement** `pc_browser.py` und `pc_browser_aufgabe.ps1`.
- [ ] **Step 4: Run** `test_pc_browser.py` und die drei Dateien aus Aufgabe 1 bis 3. Expected: alle bestanden.
- [ ] **Step 5: Commit** `feat(rowboat): Dienst der Browser-Bruecke am PC`.

---

### Task 5: Weiterleitung und Werkzeug der Zentrale

**Files:**
- Create: `spaces/rowboat/deploy/headless/werkzeuge/pc_browser_relay.py`
- Modify: `spaces/rowboat/deploy/headless/werkzeuge/server.py`
- Modify: `spaces/rowboat/deploy/headless/werkzeuge/Dockerfile` (Zeile `COPY …`: `pc_browser_relay.py` dazu; der
  Kommentar „die vier Module“ wird „die fünf Module“)
- Modify: `spaces/rowboat/deploy/headless/bauen.ps1` (`$werkzeugeDateien` und der Kommentar in Zeile 23:
  `pc_browser_relay.py` dazu). Das Skript wird nicht ausgeführt.
- Modify: `spaces/rowboat/tests/test_headless_deploy.py` (die beiden Dateilisten bei Zeile 382 und 392 um
  `pc_browser_relay.py` ergänzen)
- Modify: `spaces/rowboat/deploy/headless/skills/zentrale-werkzeuge/SKILL.md`
- Modify: `spaces/rowboat/deploy/headless/README.md` (die Sätze zu „zwölf Werkzeuge, alle nur lesend“)
- Test: `spaces/rowboat/tests/test_werkzeuge_browser_relay.py` (neu), `tests/test_werkzeuge_server.py`,
  `tests/test_zentrale_skill.py` (erweitert)

**Interfaces:**
- Consumes: `pc_suche_relay.http_post_json`, `pc_suche_relay.KeineAntwort`, `pc_suche_relay.HttpPostJson`. Die Antwort
  des PC-Dienstes aus Aufgabe 4 (`ok`, `art`, `meldung`, `ergebnisse`, `abgeschnitten`; Status 200, 400, 403, 503).
- Produces in `pc_browser_relay.py`:
  - `CONNECT_TIMEOUT_S = 3.0`, `READ_TIMEOUT_S = 170.0`, `PORT = 8159`
  - Meldungen als Konstanten, Wortlaut genau:
    `PC_AUS_MELDUNG = "PC ist aus – im Chrome am PC kann ich gerade nichts öffnen."`,
    `PC_ANTWORTET_NICHT = "PC antwortet nicht – der Browser-Dienst hängt oder die Seite lädt zu lange."`,
    `NICHT_EINGERICHTET = "Die Browser-Brücke ist nicht eingerichtet."`,
    `ABGELEHNT = "Die Browser-Brücke lehnt ab."`
  - `url_aus_suche(pc_suche_url: str) -> str`: derselbe Rechner wie die PC-Suche, Port 8159.
  - `pc_browser(befehle: list[str], zweck: str, *, url: str, schluessel: str | None,
    post: HttpPostJson = http_post_json) -> dict`: ohne Schlüssel `{"ok": False, "meldung": NICHT_EINGERICHTET}`.
    Prüft vor dem Senden nur die Form (Liste aus 1 bis 10 Texten, Zweck 1 bis 200 Zeichen) und meldet sie verständlich;
    die Klassen prüft der PC. Sendet `POST <url>/befehle` mit Kopfzeile `X-PC-Browser-Key` und Körper
    `{"befehle": …, "zweck": …}`. Verbindungsfehler → `{"ok": False, "pc_aus": True, "meldung": PC_AUS_MELDUNG}`;
    `KeineAntwort` → `{"ok": False, "pc_aus": False, "meldung": PC_ANTWORTET_NICHT}`; 403 → `ABGELEHNT`; 200 und 503
    mit `ok: false` → `{"ok": False, "meldung": <meldung des PC>}`, dazu `ergebnisse`, wenn der PC welche mitgibt;
    200 mit `ok: true` → `{"ok": True, "ergebnisse": …, "abgeschnitten": …}`; jeder andere Status →
    `{"ok": False, "meldung": "Die Browser-Brücke antwortet <status>."}`; jede andere Ausnahme →
    `{"ok": False, "meldung": "Browser-Brücke fehlgeschlagen: <Typ>"}`.
- Produces in `server.py`:
  - `pc_browser(befehle: list[str], zweck: str) -> dict` mit einem Docstring für das Modell: wofür (nur Aufgaben, die
    eine Anmeldung brauchen), dass mehrere Befehle in einen Aufruf gehören, dass der Betreiber am PC bestätigt, welche
    Befehle es gibt (`goto <adresse>`, `snapshot`, `find <text>`, `get <was>`), dass Klicken und Tippen noch aus ist.
  - `WERKZEUGE_NUR_CHAT: list[Callable[..., dict]] = [pc_browser]`. `WERKZEUGE` bleibt bei den zwölf lesenden.
    `bauen` meldet beide Listen an. `_Kontext` bekommt `browser_url` und `browser_schluessel`; `bauen` liest
    `PC_BROWSER_KEY` und `PC_BROWSER_URL` (ohne Angabe: `url_aus_suche(_K.pc_url)`).
- `SKILL.md`: neuer Abschnitt zu `pc_browser` mit denselben Regeln wie der Docstring, dazu: nie Passwörter oder
  Schlüssel eingeben, ohne Anmeldung den eingebauten Browser oder die Netzsuche nehmen, und die Bedeutung der
  Meldungen. Frontmatter unverändert.

- [ ] **Step 1: Write the failing tests.** In `test_werkzeuge_browser_relay.py` (Attrappe `Post` wie in
  `test_werkzeuge_relay.py`):

```python
U = "http://pc.test:8159"

def test_wortlaut():
    assert relay.PC_AUS_MELDUNG == "PC ist aus – im Chrome am PC kann ich gerade nichts öffnen."
    assert relay.NICHT_EINGERICHTET == "Die Browser-Brücke ist nicht eingerichtet."

def test_url_aus_suche():
    assert relay.url_aus_suche("http://pc.test:8149") == "http://pc.test:8159"
    assert relay.url_aus_suche("http://pc.test:8149/") == "http://pc.test:8159"

def test_ohne_schluessel_kein_aufruf():
    p = Post()
    assert pc_browser(["snapshot"], "z", url=U, schluessel=" ", post=p) == {"ok": False, "meldung": relay.NICHT_EINGERICHTET}
    assert p.aufrufe == []

def test_sendet_kopfzeile_koerper_und_zeitlimits():
    p = Post(daten={"ok": True, "ergebnisse": [{"befehl": "get title", "text": "Titel: Beispiel", "abgeschnitten": False}],
                    "abgeschnitten": False})
    r = pc_browser(["get title"], " Titel ", url=U + "/", schluessel="k", post=p)
    assert p.aufrufe == [(U + "/befehle", {"X-PC-Browser-Key": "k"}, {"befehle": ["get title"], "zweck": "Titel"}, 3.0, 170.0)]
    assert r == {"ok": True, "ergebnisse": p.daten["ergebnisse"], "abgeschnitten": False}

@pytest.mark.parametrize("fehler", [ConnectionRefusedError(), OSError("no route")])
def test_pc_aus(fehler): ...            # {"ok": False, "pc_aus": True, "meldung": PC_AUS_MELDUNG}
def test_keine_antwort(): ...           # KeineAntwort → pc_aus False, PC_ANTWORTET_NICHT
def test_403(): ...                     # ABGELEHNT
@pytest.mark.parametrize("status", [200, 503])
def test_meldung_des_pc_wird_durchgereicht(status): ...   # {"ok": False, "art": "abgelehnt", "meldung": "Am PC abgelehnt."} → Meldung gleich, kein "art"
def test_teilergebnisse_bleiben(): ...  # ok False mit ergebnisse → ergebnisse im Ergebnis
def test_anderer_status(): ...          # 500 → "Die Browser-Brücke antwortet 500."
def test_schluessel_nie_im_ergebnis(): ...   # für jeden der obigen Fälle: "k-geheim" not in json.dumps(ergebnis)
@pytest.mark.parametrize("befehle, zweck", [([], "z"), (["a"] * 11, "z"), ("snapshot", "z"), ([1], "z"), (["a"], ""), (["a"], "x" * 201)])
def test_form_wird_vor_dem_senden_geprueft(befehle, zweck): ...   # ok False, post nie aufgerufen
```

  In `test_werkzeuge_server.py`: `test_genau_die_zwoelf_werkzeuge` erwartet aus `list_tools` jetzt
  `ZWOELF | {"pc_browser"}`, während `server.WERKZEUGE` bei zwölf bleibt und
  `[fn.__name__ for fn in server.WERKZEUGE_NUR_CHAT] == ["pc_browser"]`. Neu: `pc_browser` ohne `PC_BROWSER_KEY` meldet
  `NICHT_EINGERICHTET`; mit Schlüssel und ohne `PC_BROWSER_URL` geht der Aufruf an den Rechner aus `PC_SUCHE_URL` mit
  Port 8159; `inputSchema` von `pc_browser` hat genau `{"befehle", "zweck"}`.

  In `test_zentrale_skill.py`: neu `test_nur_chat_werkzeuge_in_keiner_kanal_freigabe` (für jedes Werkzeug aus
  `server.WERKZEUGE_NUR_CHAT`: der Name steht weder in `DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS` des Forks noch in einer
  `*.json` unter `deploy/`, die `readOnlyMcpTools` enthält); `test_alle_werkzeugnamen_genannt` läuft zusätzlich über
  `WERKZEUGE_NUR_CHAT`. `test_kanal_vorgabe_kennt_alle_werkzeuge` bleibt unverändert.
- [ ] **Step 2: Run** die drei Dateien. Expected: die neuen und geänderten Prüfungen scheitern, die übrigen bestehen.
- [ ] **Step 3: Implement** Weiterleitung, Werkzeug, Skill-Text, README.
- [ ] **Step 4: Run** alle Dateien dieses Plans, die fünf vorhandenen und `tests/test_headless_deploy.py`. Expected:
  alles bestanden; übersprungen ist höchstens, was vor der Änderung schon übersprungen war (vorher messen).
- [ ] **Step 5: Commit** `feat(rowboat): Werkzeug pc_browser im Werkzeug-Dienst der Zentrale`.

---

## Nicht Teil dieses Plans (braucht je ein eigenes Ja des Betreibers)

- Browser MCP laden und in fester Version einrichten; danach den echten Kindprozess in `main` eintragen, die
  Werkzeugliste prüfen und die Befehlstabelle endgültig machen (Schritt 2 des Entwurfs).
- `werkzeuge-zugang-eintragen.sh` (Gruppe `pc_browser`), `scripts/rowboat_zugang.py` und der Port-Eintrag in
  `vibemind.config.json` im äußeren Repo: Sie müssen zusammen mit diesem Zweig landen, weil ein vorhandener Test beide
  Seiten vergleicht.
- Schlüssel erzeugen, Aufgabe am PC anlegen, Firewall-Regel, Werkzeug-Container neu bauen, Skill-Text in der Zentrale
  ablegen, Probelauf, Zusammenführen, Push.
