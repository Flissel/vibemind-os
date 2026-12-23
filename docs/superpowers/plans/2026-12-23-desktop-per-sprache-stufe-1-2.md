# Desktop per Sprache, Stufe 1 und 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Taste halten, sprechen, sehen was verstanden wurde, die Aufgabe läuft in der heutigen Desktop-Schleife, Bericht als Text (Stufe 1); dazu eine Leitstelle, hinter der wahlweise ein zweiter Ausführer steht, vorerst als Platzhalter, und ein Rahmen für Probeaufgaben (Stufe 2).

**Architecture:** Ein eigener Sprachdienst am PC (`spaces/desktop/sprache/`) nimmt auf, erkennt lokal, zeigt an und übergibt den Satz mit einem Zeichen aus eigenem Schlüssel an die Leitstelle im Brain (`/api/desktop/auftrag`). Die Leitstelle reiht ein, startet über den vorhandenen Plan-Ausführer genau einen Auftrag zur Zeit, hält an und berichtet. Welcher Ausführer fährt, entscheidet sich an der einen Stelle, durch die heute jede Desktop-Aufgabe geht (`nach_aufgabenstart`); Sperre, Herkunft, Aufgabenbuch und Schlussmeldung gelten so für beide.

**Tech Stack:** Python 3.11; Brain: FastAPI; Sprachdienst: Standardbibliothek (`http.server`, `urllib`, `ctypes`, `tkinter`), `faster-whisper`, `sounddevice`, `numpy`; Probeaufgaben: `pyyaml`; pytest. Alles ist in der vorhandenen Umgebung schon da.

**Spec:** `docs/superpowers/specs/2026-12-22-desktop-per-sprache-design.md`

## Nicht in diesem Plan

- Stufe 0, 3 (Nebenaufgaben, Vorlesen), 4 (Berechtigungen, Sprecherprüfung), 5 (Telefon), 6 (Zusammenführen).
- Ausrollen: Schlüssel anlegen, Port-Registry, Autostart, Fenster-App, Compose. Nur beschrieben, nicht getan.
- Die zehn Probeaufgaben. Sie entstehen später mit dem Betreiber.
- Die Anbindung an das echte fremde Programm.

## Global Constraints

- Arbeitsbaum und Zweig: nur der Zweig `cc/desktop-sprache`. Kein Push, kein Zusammenführen, kein Ausrollen, kein Dienst-Neustart, keine geplante Aufgabe, kein Autostart, keine Datenbank-Migration.
- Nichts laden oder installieren: kein Paket, kein Modell, kein Programm. Der Erkenner lädt Modelle nur mit `local_files_only=True`.
- Kein Test und kein Bauschritt öffnet ein Mikrofon, startet eine Aufnahme, klickt, tippt, bewegt die Maus oder ruft ein Sprachmodell (Abo oder Schlüssel). `VIBEMIND_DESKTOP_AUSFUEHREN` bleibt außerhalb von Attrappen aus. Der Automatisierungs-Dienst wird nicht gestartet.
- Alles bleibt am eigenen Rechner: Aufnahme nur im Arbeitsspeicher, nach der Erkennung verworfen; kein erkannter Satz, kein Schlüssel und kein Zeichen in einem Log.
- Keine Rückfragen: Die Anzeige des Verstandenen ist eine Anzeige. Abbrechen geht per Zuruf oder Stopp-Taste.
- Nie zwei Ausführer gleichzeitig an Maus und Tastatur. Fällt der gewählte Ausführer aus, wird das gemeldet; nie still auf den anderen ausweichen.
- Ports: Sprachdienst `8180`, zweiter Ausführer `8181`; nie `8765` oder `8766`. `vibemind.config.json` wird nicht geändert.
- Am PC `127.0.0.1` schreiben, nicht `localhost`.
- Öffentliches Repository: keine Namen von Personen, Kunden, Marken oder Maschinen, keine Adressen, keine echten Schlüssel. „Betreiber“ schreiben. Den zweiten Ausführer nennt der Code `zweiter`.
- Texte für den Betreiber: klares Deutsch mit Umlauten. Kommentare erklären das Warum. Commits: Conventional Commits, Dateien einzeln stagen, nie `git add -A`.
- Tests: Brain-Tests aus `brain/the_brain`, Space-Tests aus dem Wurzelordner. Vorbestehend rot, nicht anfassen: `test_desktop_freigabe.py::test_der_plan_ausfuehrer_nutzt_den_hauptschalter` und `test_stdio_robust.py` (13 statt 11 Werkzeuge).

## Festlegungen (was – warum – was es kostet, wenn falsch)

- F1 **Ein neuer Eingang `/api/desktop/auftrag` statt `/api/multihop/execute`.** Der alte Weg fährt Planer und Abkürzungen über den Satz; ein gesprochener Auftrag soll immer eine Desktop-Aufgabe sein. Kostet sonst: ein Router.
- F2 **Belegte Herkunft heißt innen `gesprochen_belegt`, nicht `gesprochen`.** „gesprochen“ ist im Brain schon eine unbelegte Angabe des Aufrufers (Satz-Ereignis) und bleibt gesperrt; alle bestehenden Tests dazu gelten weiter. Kostet sonst: eine Konstante.
- F3 **App-Start und Freigabe von Werkzeugen bleiben „nur getippt“.** Der Entwurf öffnet die Schalter der Schleife, nicht mehr. Kostet sonst: Gesprochenes „Öffne …“ läuft als Desktop-Aufgabe statt über den schnellen festen Weg.
- F4 **Der getippte Weg über `/api/multihop/execute` bleibt.** Er geht durch dieselbe Stelle (Wahl, Sperre, Buch, Schlussmeldung) und steht im Bericht; nur die Warteschlange gilt allein am neuen Eingang. Kostet sonst: die App auf den neuen Eingang umstellen.
- F5 **Warteschlange und Bericht im Arbeitsspeicher, höchstens 5 wartende, 50 beendete.** Ein Neustart des Brain verwirft Wartendes; das ist sicherer, als alte Aufträge später auszuführen. Das Aufgabenbuch bleibt die Akte. Kostet sonst: eine Datei.
- F6 **Stopp der heutigen Schleife = Aufgabe im Buch schließen.** Das Buch lehnt ab dann jeden weiteren Schritt ab, der laufende Schritt endet noch. Die Schleife bleibt unverändert, wie der Entwurf es verlangt.
- F7 **Taste: rechte Strg halten.** Tippt nichts, ist auf deutschen Tastaturen nicht Teil von AltGr. Einstellbar. **Stopp: zweimal Esc in 0,6 s**, nur wirksam, wenn dieser Dienst etwas Offenes hat.
- F8 **Erkenner-Modell `small`, auf der CPU.** Größer als beim vorhandenen Erkenner und schon auf dem Rechner. Einstellbar. Kostet sonst: ein Wort in der Umgebung.
- F9 **1,5 s Bedenkzeit zwischen Anzeige und Übergabe.** Sonst wäre die Anzeige „bevor die Aufgabe läuft“ nicht lesbar. Einstellbar, 0 erlaubt.
- F10 **Der Dienst hat keinen Weg, der Text oder Ton annimmt.** Sonst könnte jeder Prozess am Rechner seine Sätze als gesprochen belegen lassen.
- F11 **Mikrofon nur mit `VIBEMIND_SPRACHE_MIKROFON=1`.** Der Dienst lässt sich so ohne Aufnahme starten und prüfen.
- F12 **Im Trockenlauf fährt nur ein Ausführer, der Trockenlauf kann.** Der Schalter für echte Klicks sitzt im Werkzeug-Dienst; ein fremdes Programm kennt ihn nicht.
- F14 **Der Sammelbericht verlangt ein Lesezeichen, Stand und Stopp nicht.** Gründe in Aufgabe 3. Kostet sonst: eine Prüfung.
- F13 **Der Probelauf zeichnet seine Aufträge mit dem Schlüssel des Sprachdienstes.** Er wird vom Betreiber von Hand gestartet; ohne Schlüssel und mit strengen Schaltern lehnt die Leitstelle ab. Kostet sonst: ein eigener Schlüssel.

## Review Focus

1. Der Betreiber spricht den nächsten Auftrag, während einer läuft: Der zweite wartet, die Anzeige sagt das, und er startet danach (Aufgaben 2, 6).
2. Stopp zwischen „verstanden“ und Start, oder während der Start gerade läuft: Es bewegt sich danach nichts (Aufgaben 2, 6).
3. Das Brain startet mitten in einer Aufgabe neu oder ist weg: Die Anzeige sagt es und fragt nicht endlos nach (Aufgabe 6).
4. Das Mikrofon fehlt oder verschwindet während der Aufnahme: verständliche Anzeige, der Dienst lebt weiter (Aufgaben 5, 6).
5. Der Bericht auf Zuruf, wenn noch nichts gelaufen ist oder gerade etwas läuft: ein klarer Satz statt eines leeren Fensters (Aufgabe 2).

## Dateien

| Datei | Verantwortung |
|---|---|
| `brain/the_brain/core/desktop_sprache.py` | Zeichen des Sprachdienstes bilden und prüfen |
| `brain/the_brain/core/desktop_bericht.py` | Aus Abschlüssen lesbarer Text |
| `brain/the_brain/core/desktop_leitstelle.py` | Reihe, Start, Stopp, Stand; Bindung an den Plan-Ausführer |
| `brain/the_brain/web/routers/desktop_leitstelle.py` | HTTP-Eingang, nur lokal |
| `brain/the_brain/core/desktop_ausfuehrer.py` | Schnittstelle, Wahl, Wächter, Platzhalter |
| `spaces/desktop/sprache/einstellungen.py` | Umgebung lesen und prüfen |
| `…/sprache/erkenner.py` | Erkenner-Schnittstelle, lokales Modell, Unsinn-Filter |
| `…/sprache/aufnahme.py`, `taste.py`, `anzeige.py` | Mikrofon, Tasten, Fenster |
| `…/sprache/uebergabe.py` | Zeichen, HTTP-Klient der Leitstelle |
| `…/sprache/ablauf.py` | Der Weg vom Ton bis zum Bericht |
| `…/sprache/dienst.py`, `__main__.py`, `probe.py`, `README.md` | HTTP, Zusammenbau, Probe von Hand, Anleitung |
| `spaces/desktop/probeaufgaben/` | Aufgabenliste, Prüfung, Vergleich, Lauf von Hand |
| `brain/the_brain/tests/test_desktop_{sprache,bericht,leitstelle,leitstelle_weg,sprache_kette,ausfuehrer}.py`, `spaces/desktop/tests/test_sprache_*.py`, `test_probeaufgaben.py` | Tests |

`spaces/desktop` hat absichtlich keine `__init__.py`; `spaces.desktop.sprache` wird aus dem Wurzelordner importiert (`python -m …`). `sprache/` und `probeaufgaben/` bekommen je eine leere `__init__.py`.

---

# Teil A: Stufe 1

### Task 1: Herkunft „gesprochen“ mit Nachweis

**Files:**
- Create: `brain/the_brain/core/desktop_sprache.py`
- Modify: `brain/the_brain/core/desktop_freigabe.py` (Konstante, `ZUGELASSEN`, `desktop_herkunft`, Kopfkommentar)
- Test: `brain/the_brain/tests/test_desktop_sprache.py`

**Interfaces:**
- Consumes: `core.geheimnis.geheimnis(name, umgebung)`; aus `core.desktop_tagesrest`: `SCHLUESSEL_MINDESTLAENGE` (32), `ZEICHEN_FENSTER_S` (60).
- Produces: `KOPF_SPRACHE = "X-Vibemind-Sprache"`, `SCHLUESSEL_NAME = "VIBEMIND_SPRACHE_SCHLUESSEL"`, `sprach_zeichen(schluessel: str, satz: str, zeit: int) -> str`, `gesprochen_pruefen(satz: str, zeichen: object, *, umgebung=None, jetzt_ts: float | None = None) -> str | None`, `lese_zeichen(schluessel: str, zeit: int) -> str`, `lesen_pruefen(zeichen: object, *, umgebung=None, jetzt_ts=None) -> bool`; in `desktop_freigabe`: `GESPROCHEN = "gesprochen_belegt"`, enthalten in `ZUGELASSEN`.

Zeichen: `"<zeit>." + hmac_sha256(schluessel, "sprache-v1\n<zeit>\n<satz>").hexdigest()`. Der Vorsatz `sprache-v1` trennt es vom Zeichen der App, auch wenn jemand versehentlich denselben Schlüssel einträgt. Jedes Zeichen gilt einmal; Muster samt Sperre und Aufräumen: `core/desktop_hand.beleg_pruefen`.

Das Lesezeichen für den Sammelbericht hat einen eigenen Vorsatz (`"sprache-lesen-v1\n<zeit>\nbericht"`), damit es nie als Auftrag gilt, und ist innerhalb der 60 s mehrfach gültig: Lesen verändert nichts.

- [ ] **Step 1: Failing tests schreiben**

```python
K = "k" * 32
ZEIT = 1_700_000_000
SATZ = "Öffne den Editor"
FEST = "845ea770ea1b7dc6bfd123a8f006b11fa27ac2495511e00baf909146e0973bfe"
U = {"VIBEMIND_SPRACHE_SCHLUESSEL": K}

def test_das_zeichen_ist_festgeschrieben():        # derselbe Wert steht im Test des Sprachdienstes
    assert sprach_zeichen(K, SATZ, ZEIT) == f"{ZEIT}.{FEST}"

def test_ein_gueltiges_zeichen_gilt_genau_einmal():
    z = sprach_zeichen(K, SATZ, ZEIT)
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 5) == GESPROCHEN
    assert gesprochen_pruefen(SATZ, z, umgebung=U, jetzt_ts=ZEIT + 6) is None

def test_das_lesezeichen_ist_festgeschrieben_und_kein_auftrag():
    z = lese_zeichen(K, ZEIT)
    assert z == f"{ZEIT}.376ec45c3dd4aa0b76900cda052f4f0f3ca52f75e1b3b2d8c512336662d0ab99"
    assert lesen_pruefen(z, umgebung=U, jetzt_ts=ZEIT) and lesen_pruefen(z, umgebung=U, jetzt_ts=ZEIT)
    assert gesprochen_pruefen("bericht", z, umgebung=U, jetzt_ts=ZEIT) is None
```

Weitere Tests, je mit `is None`: anderer Satz; 61 s alt und 61 s voraus; Schlüssel mit 31 Zeichen; kein Schlüssel; `VIBEMIND_SPRACHE_SCHLUESSEL_FILE` auf fehlende Datei; Zeichen der App (`eingabe_zeichen` mit demselben Schlüssel); `None`, `5`, `""`, `"abc"`; leerer Satz. Für `desktop_herkunft`: `GESPROCHEN` kommt durch bei `RUECKFRAGE=1`, bei `NUR_GETIPPT=1` und bei beiden; mit `kanal={"art": "telegram"}` immer `None`; die unbelegte Angabe `"gesprochen"` bleibt bei strengen Schaltern `None`; `app_start_erlaubt(GESPROCHEN, {"VIBEMIND_DESKTOP_NUR_GETIPPT": "1"}) is False`.

- [ ] **Step 2: Rot sehen** – `pytest tests/test_desktop_sprache.py` → ImportError
- [ ] **Step 3: Umsetzen** wie oben; ein abgelehntes Zeichen verbraucht nichts.
- [ ] **Step 4: Grün sehen** – dazu `tests/test_desktop_freigabe.py tests/test_desktop_schleife.py` ohne neue Fehler
- [ ] **Step 5: Commit** `feat(desktop): Herkunft gesprochen mit Nachweis des Sprachdienstes`

### Task 2: Leitstelle und Bericht (Kern, ohne HTTP)

**Files:**
- Create: `brain/the_brain/core/desktop_bericht.py`, `brain/the_brain/core/desktop_leitstelle.py`
- Test: `brain/the_brain/tests/test_desktop_bericht.py`, `brain/the_brain/tests/test_desktop_leitstelle.py`

**Interfaces:**
- Consumes: `desktop_freigabe.desktop_herkunft`, `von_aussen`.
- Produces (`desktop_bericht`):
  - `eintrag_aus_abschluss(abschluss: Mapping) -> dict` mit `titel, zustand, grund, ergebnis, trocken, schritte: int, dauer_s: int | None, task_id`. Quelle ist `abschluss["aufgabe"]` (Eintrag des Aufgabenbuchs: `aufgabe, zustand, trocken, begonnen, beendet, schritte, ergebnis`), ergänzt aus `abschluss` (`zustand, grund, ergebnis, task_id, trocken`); fehlt das Buch, gilt der Abschluss allein.
  - `einzelbericht(eintrag: Mapping) -> str`, `sammelbericht(eintraege: Sequence[Mapping]) -> str`, `grund_satz(grund: str | None) -> str`.
- Produces (`desktop_leitstelle`):
  - `MAX_WARTEND = 5`, `MAX_BEENDET = 50`, `MAX_ZEICHEN = 500`, `ENDZUSTAENDE = ("fertig", "fehlgeschlagen", "abgebrochen", "abgelaufen", "abgelehnt")`
  - `@dataclass class Auftrag: id, text, herkunft, antwortweg, ausfuehrer, eingang, zustand="wartet", task_id=None, eintrag=None`
  - `class Leitstelle(*, starten: Callable[[Auftrag], dict], anhalten: Callable[[str], bool], laufende: Callable[[], str | None], uhr=time.time, pause=0.2, mit_faden=True)`
  - `.annehmen(text, *, herkunft, antwortweg="api", ausfuehrer=None) -> dict` → `{"ok": True, "id", "zustand", "platz"}` oder `{"ok": False, "grund"}` mit `leer | zu_lang | herkunft | voll`
  - `.stand(auftrag_id) -> dict | None` → `{"id", "zustand", "platz", "text", "task_id", "fertig": bool, "bericht": str | None}`
  - `.stopp() -> dict` → `{"ok": bool, "angehalten": str | None, "verworfen": int, "text": str}`
  - `.melde_ende(abschluss: Mapping) -> None`, `.bericht() -> dict` → `{"text", "offen": int, "beendet": int}`, `.schritt() -> None` (eine Runde des Arbeiters; Tests rufen sie direkt mit `mit_faden=False`).

Verhalten:
- `starten(auftrag)` liefert `{"ok": True, "task_id"}` oder `{"ok": False, "grund"}`. Grund `beschaeftigt` (Plan-Ausführer voll) oder `schon_eine_aufgabe`: der Auftrag bleibt vorn und wird alle 2 s wieder versucht, bis 60 s nach dem ersten Versuch, danach `abgelehnt`. Der Abstand zählt: Jeder Versuch ist ein ganzer Plan. Jeder andere Grund: sofort `abgelehnt`.
- Gestartet wird nur, wenn kein eigener Auftrag läuft UND `laufende() is None`. Eine getippte Aufgabe hält die Reihe also ebenso auf.
- `melde_ende` kommt aus einem fremden Faden und kann VOR der Rückkehr von `starten` eintreffen: Enden werden nach `task_id` abgelegt und beim Eintragen der Kennung abgeholt. Ein Ende ohne eigenen Auftrag (getippte Aufgabe) wird als beendet geführt und steht im Bericht, genau einmal.
- Läuft ein Auftrag, `laufende()` ist seit 10 s `None` und kein Ende kam: `fehlgeschlagen`, Grund `ohne_abschluss`.
- `stopp()`: Wartende verwerfen (`abgebrochen`, Grund `gestoppt`); läuft etwas (eigener Auftrag oder `laufende()`), `anhalten(task_id)`; ist ein Start unterwegs, wird nach seiner Rückkehr sofort angehalten. `ok` ist `False`, wenn `anhalten` `False` liefert oder wirft; der Aufrufer greift dann zum Not-Aus. Während `starten` und `anhalten` wird die Sperre nicht gehalten.
- Der Arbeiter ist EIN Daemon-Faden, der beim ersten Auftrag anläuft; eine Ausnahme in `starten` beendet den Auftrag (`fehlgeschlagen`, `start_fehler`), nie den Faden.
- Log: nur Kennung, Zustand, Grund. Kein Satztext.

Berichtstext (genau so):
- einzeln, fertig: `Erledigt: Öffne den Editor. Editor ist offen. (3 Schritte, 12 s)`; Trockenlauf: `Trockenlauf, nichts ausgeführt: …`; sonst `Nicht geschafft: <Titel>. <Grundsatz> (<Schritte>, <Dauer>)`. Bei `abgebrochen` durch Stopp (Grund `gestoppt` oder `von_aussen_beendet`, so meldet es die Schleife): `Angehalten: <Titel>. Bis dahin: 2 Schritte.`
- gesammelt: Abschnitte `Erledigt (n)`, `Nicht geschafft (n)`, `Offen (n)`, je Zeile `- …`, leere Abschnitte entfallen, höchstens die letzten 10 beendeten, neueste zuerst. Ohne jeden Eintrag: `Seit dem letzten Start des Gehirns lief keine Desktop-Aufgabe.`
- `1 Schritt`, `0 Schritte`. Titel höchstens 80 Zeichen, Ergebnis höchstens 300, gekürzt mit `…`.
- `grund_satz` deckt mindestens ab: `budget_erschoepft`, `zeitgrenze` und die übrigen Gründe, die `fuehre_aufgabe` liefert (im Code nachlesen), `herkunft`, `schon_eine_aufgabe`, `beschaeftigt`, `gestoppt`, `ohne_abschluss`, `start_fehler`, `not_aus`, `dienst_nicht_erreichbar`; unbekannt: `Der Grund ist nicht bekannt.` plus Code in Klammern.

- [ ] **Step 1: Failing tests schreiben.** Attrappe: `starten` legt Aufträge in eine Liste und liefert vorgegebene Antworten, `laufende` liest eine Variable. Pflicht:

```python
def test_der_zweite_auftrag_wartet_und_startet_nach_dem_ende_des_ersten(ls, welt): ...
    # annehmen A, B; schritt(); gestartet == [A]; stand(B)["platz"] == 1
    # melde_ende(A) solange laufende() noch A meldet; schritt(); gestartet == [A]
    # welt.laufend = None; schritt(); gestartet == [A, B]
def test_ein_ende_vor_der_rueckkehr_von_starten_geht_nicht_verloren(ls, welt): ...
def test_eine_getippte_aufgabe_haelt_die_reihe_auf_und_steht_einmal_im_bericht(ls, welt): ...
def test_stopp_verwirft_wartende_und_haelt_den_laufenden_an(ls, welt): ...
def test_stopp_waehrend_des_starts_haelt_sofort_nach_dem_start_an(ls, welt): ...
def test_stopp_meldet_wenn_das_anhalten_scheitert(ls, welt): ...     # ok False
def test_nie_zwei_gleichzeitig_mit_echten_faeden(): ...
    # 5 Aufträge aus 5 Fäden, mit_faden=True, Attrappe zählt gleichzeitig laufende; Höchstwert == 1
def test_lauf_ohne_abschluss_blockiert_die_reihe_nicht(ls, welt): ...
def test_bericht_ohne_aufgaben_und_waehrend_eine_laeuft(ls, welt): ...
```

Dazu: leer, 501 Zeichen, sechster Wartender, Herkunft `None` bei strengem Schalter, `antwortweg="telegram"` → `herkunft`; `beschaeftigt` wird wiederholt und nach 60 s abgelehnt; Ausnahme in `starten`; Bericht: alle Textformen oben wörtlich, Grenzen der Kürzung, 51 Enden lassen 50 übrig.

- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**
- [ ] **Step 5: Commit** `feat(desktop): Leitstelle mit Reihe, Stopp und Bericht`

### Task 3: Eingang im Brain und Bindung an die heutige Schleife

**Files:**
- Create: `brain/the_brain/web/routers/desktop_leitstelle.py`
- Modify: `brain/the_brain/core/desktop_leitstelle.py` (Bindung), `brain/the_brain/core/desktop_schleife.py` (nur `laufende_aufgabe`), `brain/the_brain/core/plan_executor.py` (nur `_desktop_ende`), `brain/the_brain/web/brain_server.py` (Router direkt nach `desktop_klicks_router`)
- Test: `brain/the_brain/tests/test_desktop_leitstelle_weg.py`

**Interfaces:**
- Consumes: Task 1 und 2; `Plan`, `HopSpec`; `laufzeit_kontext`, `fester_aufruf`; `host_ist_lokal`, `aus_einer_webseite` aus `web.routers.desktop_klicks`; `KOPF_EINGABE`, `herkunft_pruefen`.
- Produces: `desktop_schleife.laufende_aufgabe() -> str | None` (Kennung aus `_LAUFEND` unter der Sperre); `desktop_leitstelle.leitstelle(plan_executor=None) -> Leitstelle` (eine je Prozess), `desktop_leitstelle.ende_melden(abschluss) -> None` (wirft nie, legt bei Bedarf die Leitstelle an, die Enden sammelt), `starten_ueber(plan_executor) -> Callable[[Auftrag], dict]`, `anhalten(task_id: str) -> bool`.

Wege (JSON, alle nur lokaler Host und nie aus einer Webseite; GET erlaubt denselben Ursprung):

| Weg | Antwort |
|---|---|
| `POST /api/desktop/auftrag` `{"text", "antwortweg"?}` | 202 `{"ok": true, "id", "zustand", "platz"}`; 400 `eingabe_ungueltig`/`leer`/`zu_lang`; 403 `nur_lokal`/`nicht_belegt`/`herkunft`; 429 `voll`; 503 `kein_ausfuehrer` |
| `GET /api/desktop/auftrag/{id}` | 200 Stand; 404 `unbekannt` |
| `POST /api/desktop/stopp` | 200 mit dem Ergebnis von `stopp()`, auch bei `ok: false` |
| `GET /api/desktop/bericht` | 200 `{"text", …}`; 403 `nicht_belegt` ohne gültiges Lesezeichen in `X-Vibemind-Sprache` |

- Der Sammelbericht zeigt Auftragstexte, und der Port des Brain kann von außen erreichbar sein; darum das Lesezeichen (`desktop_klicks` gibt aus demselben Grund nie einen Auftragstext heraus). Der einzelne Stand braucht keins: Die Kennung ist zufällig (`da-` + 32 Hex-Zeichen) und steht nur in der Antwort an den Auftraggeber. Stopp braucht keins: Anhalten soll nie an einem Schlüssel scheitern.
- Zeichen gelten über den Text genau wie im Körper; erst danach werden Leerräume zusammengezogen. Kopf `X-Vibemind-Sprache` gültig → `GESPROCHEN`; Kopf `X-Vibemind-Eingabe` gültig (`herkunft_pruefen` mit Kontext `{"eingabe": "getippt"}`, `plan_vom_aufrufer=False`) → `getippt`; kein Kopf → `None`, dann entscheiden die Schalter; ein Kopf, der nicht stimmt → 403 `nicht_belegt`, nie still „frei“. `antwortweg` nur `sprache`, `app`, `api` (Vorgabe); anderes → 400. Unbekannte Felder → 400.
- `starten_ueber`: Ein-Schritt-Plan wie die vorhandene Abkürzung (`plan_id=f"shortcut_{ms}"`, `intent=f"Desktop-Aufgabe: {text}"`, ein Hop `s1`, `capability="desktop_task_start"`, `arg_kwarg="task"`, `arg_template=text`), eindeutige Kennung auch bei zwei Starts in derselben Millisekunde; `pe.execute(plan, antwortkanal={"art": "api"}, eingabe_herkunft=auftrag.herkunft)`. Aus der Antwort: `busy` → `beschaeftigt`; `executed["s1"]["result"]["task_id"]` bei `ok` → gestartet; sonst Grund aus `result["grund"]`, sonst der erste Code aus dem Fehlertext (`not_aus`, `aufgabe_laeuft`, `dienst_nicht_erreichbar`, …; `aufgabe_laeuft` zählt wie `schon_eine_aufgabe`), sonst `start_fehler`. `pending` → `freigabe_ausstehend`.
- `anhalten(task_id)`: `desktop_task_finish` mit `state="abgebrochen"`, `result="Vom Betreiber angehalten."` als fester Aufruf mit eigener Plan-Kennung `stopp_<ms>` (Muster `aufgabenbuch_pruefen`, `desktop_hand.kontext`); „aufgabe_beendet“ zählt als angehalten; `WerkzeugFehler`/`FreigabeAusstehend` → `False`.
- `_desktop_ende`: `ende_melden(abschluss)` als Erstes in `ende`, noch vor der Prüfung auf `plan_id`, in eigenem `try`. Sonst ändert sich am Plan-Ausführer nichts; die Quelltext-Tests in `test_desktop_schleife.py` bleiben grün.
- Blockierende Aufrufe im Router über `run_in_threadpool`.

- [ ] **Step 1: Failing tests schreiben.** Wege mit `TestClient(app, base_url="http://127.0.0.1:5000")` und Leitstelle mit Attrappen; Bindung mit `Aufbau` und `NachgebautesOpenFang` aus `tests/test_desktop_schleife.py` (importieren, nicht kopieren):

```python
def test_gesprochen_mit_nachweis_startet_trotz_beider_strenger_schalter(...): ...
    # RUECKFRAGE=1, NUR_GETIPPT=1; 202; Aufgabe steht mit genau diesem Satz im Aufgabenbuch
def test_ohne_nachweis_bleibt_gesprochenes_bei_strengen_schaltern_blockiert(...): ...   # 403, Buch leer
def test_ein_falsches_zeichen_wird_nie_zu_frei(...): ...          # lockere Schalter, 403 nicht_belegt
def test_stopp_schliesst_die_laufende_aufgabe_im_buch(...): ...   # zustand abgebrochen, Bericht "Angehalten"
def test_das_ende_der_schleife_kommt_bei_der_leitstelle_an(...): ...
def test_eine_getippte_aufgabe_steht_im_bericht(...): ...
def test_fremder_host_und_webseite_werden_abgewiesen(...): ...    # alle vier Wege
```

- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu alle sechs `tests/test_desktop_*.py` der Ausgangsmessung (542 grün, 1 vorbestehend rot)
- [ ] **Step 5: Commit** `feat(desktop): Eingang der Leitstelle im Brain`

### Task 4: Sprachdienst: Einstellungen und Erkenner

**Files:**
- Create: `spaces/desktop/sprache/__init__.py`, `einstellungen.py`, `erkenner.py`
- Test: `spaces/desktop/tests/test_sprache_erkenner.py`, `test_sprache_einstellungen.py`, `test_sprache_erkennung_echt.py`

**Interfaces:**
- Produces (`einstellungen`): `class EinstellungsFehler(Exception)`; `@dataclass(frozen=True) class Einstellungen` mit `port: int, brain_url: str, modell: str, mikrofon: bool, taste: str, taste_code: int, bedenkzeit_s: float, schluessel: str` (`schluessel` mit `field(repr=False)`); `laden(umgebung: Mapping[str, str] | None = None) -> Einstellungen`.
- Produces (`erkenner`): `@dataclass(frozen=True) class Erkannt: text: str, sprache: str, sicherheit: float, kein_ton: float`; `class ErkennerFehler(Exception)`; `Erkenner` (Protocol: `erkenne(ton: "numpy.ndarray") -> Erkannt`, `stand() -> str`); `class WhisperErkenner(modell: str, *, fabrik=None)`; `unsinn(erkannt: Erkannt) -> str | None`.

| Umgebung | Vorgabe | Prüfung |
|---|---|---|
| `VIBEMIND_SPRACHE_PORT` | `8180` | 1024–65535, nie 8765/8766 |
| `VIBEMIND_SPRACHE_BRAIN_URL` | `http://127.0.0.1:5000` | nur `http`, Host `127.0.0.1`, `localhost` oder `[::1]`; ohne Pfad |
| `VIBEMIND_SPRACHE_MODELL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo` oder vorhandener Ordner |
| `VIBEMIND_SPRACHE_MIKROFON` | aus | nur `1` schaltet ein |
| `VIBEMIND_SPRACHE_TASTE` | `strg_rechts` | `strg_rechts` 0xA3, `pause` 0x13, `f8` 0x77, `f9` 0x78 |
| `VIBEMIND_SPRACHE_BEDENKZEIT` | `1.5` | 0–10 s, endlich |
| `VIBEMIND_SPRACHE_SCHLUESSEL` / `_FILE` | leer | Datei geht vor, unlesbare Datei = leer; unter 32 Zeichen = leer mit Warnung ohne Wert |

- `WhisperErkenner` lädt erst beim ersten Gebrauch, unter einer Sperre: `WhisperModel(modell, device="cpu", compute_type="int8", local_files_only=True)`; `transcribe(ton, language=None, vad_filter=True, condition_on_previous_text=False)`. `sicherheit` ist das nach Dauer gewichtete Mittel von `avg_logprob`, `kein_ton` das Höchste von `no_speech_prob`; ohne Abschnitte: Text leer, `sicherheit=-9.0`, `kein_ton=1.0`. Import von `faster_whisper` erst in der Fabrik. Fehlt Modell oder Paket: `ErkennerFehler` mit einem Satz, der sagt, dass nichts nachgeladen wird. `stand()`: `nicht geladen | geladen | fehlt`.
- `unsinn` liefert `nichts_verstanden` (leer, kein Buchstabe, unter 2 Buchstaben), `kein_ton` (`kein_ton > 0.6` und `sicherheit < -0.8`), `unsicher` (`sicherheit < -1.2`), `floskel` (der ganze Satz ist eine bekannte Erfindung solcher Modelle bei Stille: beginnt mit `untertitel`, `subtitles by`, `copyright`; oder ist genau `vielen dank fürs zuschauen`, `thanks for watching`, `bis zum nächsten mal`), sonst `None`. Ein Auftrag, der nur eines dieser Wörter enthält („Schalte die Untertitel aus“), bleibt gültig.

- [ ] **Step 1: Failing tests schreiben.** Modell-Attrappe über `fabrik`. Pflicht: `language is None` und `local_files_only is True` werden wirklich übergeben; zwei Fäden laden nur einmal; Deutsch und Englisch aus der Attrappe kommen mit Sprache an; jede Zeile der Tabelle mit gutem und schlechtem Wert; `repr(einstellungen)` enthält den Schlüssel nicht; `unsinn` mit allen Beispielen oben. `test_sprache_erkennung_echt.py` läuft nur, wenn `VIBEMIND_SPRACHE_PROBEN` auf einen Ordner mit `de.wav` und `en.wav` (16 kHz, mono) zeigt, sonst `skip`; prüft Sprache `de`/`en` und je ein Wort aus `de.txt`/`en.txt`.
- [ ] **Step 2: Rot sehen** – aus dem Wurzelordner `pytest spaces/desktop/tests/test_sprache_erkenner.py …`
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**
- [ ] **Step 5: Commit** `feat(desktop): Sprachdienst, Einstellungen und lokaler Erkenner`

### Task 5: Sprachdienst: Taste, Aufnahme, Anzeige

**Files:**
- Create: `spaces/desktop/sprache/taste.py`, `aufnahme.py`, `anzeige.py`
- Test: `spaces/desktop/tests/test_sprache_taste.py`, `test_sprache_aufnahme.py`, `test_sprache_anzeige.py`

**Interfaces:**
- Produces (`taste`): `class TastenWaechter(*, taste_code: int, gedrueckt: Callable[[int], bool], andere: Callable[[], bool], auf_druck, auf_los, auf_abbruch, auf_stopp, uhr=time.monotonic)` mit `.takt() -> None`; `windows_tasten(taste_code: int) -> tuple[Callable[[int], bool], Callable[[], bool]]`; Konstanten `MINDESTDAUER_S = 0.3`, `HOECHSTDAUER_S = 60.0`, `ESC_FENSTER_S = 0.6`, `TAKT_S = 0.02`.
- Produces (`aufnahme`): `ABTASTRATE = 16000`; `class AufnahmeFehler(Exception)`; Protocol `Mikrofon` (`beginnen() -> None`, `beenden() -> numpy.ndarray` float32 mono, `verwerfen() -> None`); `class KeinMikrofon` (`beginnen` wirft mit Hinweis auf den Schalter); `class SounddeviceMikrofon(*, stream_fabrik=None, hoechstens_s=60.0)`.
- Produces (`anzeige`): `@dataclass(frozen=True) class Meldung: art: str, text: str` mit `art` aus `bereit, hoert, erkennt, verstanden, laeuft, bericht, hinweis, fehler`; `fenstertext(m: Meldung) -> str`; `class StilleAnzeige` (`zeige(m)`, `letzte`); `class FensterAnzeige` (`zeige(m)` aus jedem Faden, `laufen()` im Hauptfaden, `schliessen()`).

Verhalten:
- Druck → `auf_druck()`. Loslassen nach ≥ 0,3 s → `auf_los()`, vorher → `auf_abbruch("zu_kurz")`. Andere Taste dazwischen → sofort `auf_abbruch("kombination")`; nach 60 s → `auf_abbruch("zu_lang")`. Nach einem Abbruch zählt erst der nächste frische Druck. Eine Taste, die beim Start schon unten ist, zählt nicht. Zwei Esc-Drücke (je mit Loslassen) binnen 0,6 s → `auf_stopp()`, einmal je Paar; auch während der Aufnahme.
- `windows_tasten` nutzt nur `GetAsyncKeyState` (Bit 0x8000). `andere` prüft 0x01–0xFE ohne die eigene Taste, ohne 0x11 (Sammelcode Strg) und ohne Esc. Es wird nur „irgendeine Taste ist unten“ gelesen, nie gemerkt oder geschrieben welche. Kein Hook, nichts wird gesendet. Tests rufen die echte Funktion nicht auf.
- `SounddeviceMikrofon`: Import erst in `beginnen`; `InputStream(samplerate=16000, channels=1, dtype="float32", callback=…)`; sammelt höchstens 60 s, danach wird verworfen, nicht gespeichert; `beenden` und `verwerfen` schließen den Stream immer und leeren den Puffer; Gerätefehler beim Öffnen, während der Aufnahme (Status im Callback, ausbleibende Daten) und beim Schließen → `AufnahmeFehler` mit deutschem Satz; danach geht ein neuer Versuch.
- `fenstertext`: `Ich höre zu …`, `Ich erkenne …`, `Verstanden: „…“` + zweite Zeile `Abbrechen: zweimal Esc`, `Läuft: …`, `Bericht`-Text, `Hinweis`/`Fehler` als Satz; höchstens 1200 Zeichen. `bereit` → leer, Fenster unsichtbar.
- `FensterAnzeige`: tkinter, ohne Rahmen, immer oben, unten rechts, nimmt nie den Fokus und lässt Klicks durch (`WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED`), damit sie den Ausführer weder verdeckt noch bei ihm als Fenster erscheint; `zeige` legt in eine `queue.Queue`, der Hauptfaden holt ab. `bericht`, `hinweis`, `fehler` verschwinden nach 20 s, `laeuft` bleibt. Import von `tkinter` erst in `laufen`. Die Hülle selbst bleibt ungetestet; das steht im Modul und im README.

- [ ] **Step 1: Failing tests schreiben** – Zustandsautomat mit gestellter Uhr und Tastenmenge, jeder Satz oben ein Test; Mikrofon mit Stream-Attrappe, die Blöcke liefert, einen Fehler wirft oder mitten in der Aufnahme verstummt; `test_kein_modul_oeffnet_beim_import_geraete`: `sounddevice` und `tkinter` stehen nach dem Import der drei Module nicht in `sys.modules` (im Unterprozess prüfen).
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**
- [ ] **Step 5: Commit** `feat(desktop): Sprachdienst, Taste halten, Aufnahme und Anzeige`

### Task 6: Sprachdienst: Übergabe und Ablauf

**Files:**
- Create: `spaces/desktop/sprache/uebergabe.py`, `ablauf.py`
- Test: `spaces/desktop/tests/test_sprache_uebergabe.py`, `test_sprache_ablauf.py`

**Interfaces:**
- Consumes: Task 4 und 5; die Wege aus Task 3.
- Produces (`uebergabe`): `sprach_zeichen(schluessel, satz, zeit) -> str` (gleiche Formel wie im Brain; das Brain lässt sich hier nicht importieren, darum prüft derselbe feste Wert beide Seiten), `lese_zeichen(schluessel, zeit) -> str` ebenso; `class LeitstelleWeg(Exception)` (nicht erreichbar); `class LeitstelleSagtNein(Exception)` mit `.grund`; `class Klient(brain_url, schluessel, *, senden=None, uhr=time.time)` mit `auftrag(text, ausfuehrer=None) -> dict`, `stand(id) -> dict | None` (404 → `None`), `stopp() -> dict`, `bericht() -> dict`. `senden(methode, url, koerper: bytes | None, koepfe: dict, zeit_s: float) -> tuple[int, bytes]`.
- Produces (`ablauf`): `befehl(text) -> str | None` (`stopp`, `bericht`, `None`); `class Ablauf(*, erkenner, mikrofon, klient, zeige: Callable[[Meldung], None], bedenkzeit_s: float, not_aus: Callable[[], bool], abfrage_s=1.0, warten=None)` mit `druck()`, `los()`, `abbruch(grund)`, `stopp()`, `offen() -> bool`, `verarbeite(ton)`, `schliessen()`.

Verhalten:
- `Klient`: `urllib` ohne Umgebungs-Proxy und ohne Weiterleitungen; 5 s Zeitgrenze; Antwort höchstens 64 KB. Ohne Schlüssel wirft `auftrag` `LeitstelleSagtNein("kein_schluessel")`, ohne zu senden. `ausfuehrer` steht nur im Körper, wenn er gesetzt ist. Signiert wird der gesendete Text (`" ".join(text.split())`).
- `druck` beginnt die Aufnahme, `los` beendet sie und gibt den Ton an EINEN Arbeiter-Faden; danach hält der Dienst keinen Verweis mehr auf den Ton.
- `verarbeite`: erkennen → `unsinn` → Hinweis, nichts startet. Über 500 Zeichen → Hinweis, nichts startet. `befehl`: Satz ohne Satzzeichen und klein ist genau eines von `stopp, stop, halt, anhalten, abbrechen, cancel` bzw. `was ist fertig, was ist erledigt, bericht, what is done, status report`. Sonst `Verstanden: „…“`, Bedenkzeit abwarten (Stopp bricht sie ab: `Abgebrochen, nichts gestartet.`), übergeben, dann verfolgen.
- Verfolgen in einem Faden für alle offenen Aufträge: `wartet` → `Wartet auf Platz n: …`; `laeuft` → `Läuft: …`; `fertig: true` → Bericht zeigen. `stand` `None` → `Das Gehirn kennt den Auftrag nicht mehr (neu gestartet?). Ich verfolge ihn nicht weiter.`; 30 s lang nicht erreichbar → `Das Gehirn antwortet nicht. Ob die Aufgabe noch läuft, weiß ich nicht.`, danach Ende der Verfolgung. Hört oder erkennt der Dienst gerade, überschreibt die Verfolgung die Anzeige nicht; ein Bericht wird nachgeholt, nicht verschluckt.
- `stopp()` (Taste oder Zuruf): Bedenkzeit läuft → nur sie abbrechen. Übergabe unterwegs → nach ihr anhalten. Sonst `klient.stopp()` und dessen Text zeigen. Nicht erreichbar oder `ok: false` → `not_aus()` legt die Datei `STOP` ins Aufgabenbuch: `Not-Aus gesetzt: Es wird kein Schritt mehr ausgeführt. Zum Weitermachen die Datei STOP im Aufgaben-Ordner löschen.`; scheitert auch das: `Anhalten hat nicht geklappt. Bitte selbst eingreifen.` Per Taste ohne Offenes: nichts tun. Per Zuruf: immer.
- `not_aus_setzen() -> bool` in `uebergabe`: Ordner über `spaces.desktop.aufgaben.ordner()`, Datei `STOP` anlegen (vorhandene bleibt).
- Ablehnungen der Leitstelle werden zu Sätzen: `herkunft`, `nicht_belegt`, `kein_schluessel`, `voll`, `zu_lang`, `kein_ausfuehrer`; Rest: `Die Leitstelle hat abgelehnt (<grund>).`
- Kein Fehler beendet Dienst oder Arbeiter-Faden: Jede Ausnahme wird eine Meldung `fehler`; Log nur mit dem Namen der Ausnahme.

- [ ] **Step 1: Failing tests schreiben** – fester Wert aus Task 1; jeder Satz oben ein Test; Pflicht für den Review Focus:

```python
def test_zweiter_auftrag_waehrend_einer_laeuft_wartet_und_wird_angezeigt(): ...
def test_stopp_in_der_bedenkzeit_sendet_nichts(): ...          # klient.auftraege == []
def test_stopp_waehrend_der_uebergabe_haelt_danach_an(): ...
def test_neu_gestartetes_gehirn_beendet_die_verfolgung(): ...
def test_gehirn_weg_beendet_die_verfolgung_nach_30_s(): ...
def test_mikrofon_faellt_aus_und_der_naechste_versuch_geht(): ...
def test_der_ton_wird_nach_der_erkennung_freigegeben(): ...    # weakref auf das Array ist tot
def test_kein_satz_und_kein_schluessel_im_log(caplog): ...
```

- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**
- [ ] **Step 5: Commit** `feat(desktop): Sprachdienst, Übergabe an die Leitstelle und Ablauf`

### Task 7: Sprachdienst: Dienst, Probe, Anleitung, ganze Kette

**Files:**
- Create: `spaces/desktop/sprache/dienst.py`, `__main__.py`, `probe.py`, `README.md`
- Test: `spaces/desktop/tests/test_sprache_dienst.py`, `brain/the_brain/tests/test_desktop_sprache_kette.py`

**Interfaces:**
- Consumes: Task 3 bis 6.
- Produces: `dienst.server_bauen(einstellungen, ablauf, anzeige, erkenner) -> ThreadingHTTPServer`, `dienst.main(argv=None) -> int`; Aufrufe `python -m spaces.desktop.sprache` und `python -m spaces.desktop.sprache.probe (--wav DATEI | --text SATZ) [--uebergeben]`.

Verhalten:
- Bindet nur `127.0.0.1`, exklusiv (`SO_EXCLUSIVEADDRUSE` unter Windows, `allow_reuse_address = False` dort); Port belegt → Satz auf stderr, Rückgabe 2.
- `GET /healthz` → `{"ok": true, "dienst": "desktop-sprache", "mikrofon": bool, "erkenner": "<stand>", "schluessel": bool}`; `GET /stand` → `{"art", "text", "offen"}`; `POST /stopp` → `{"ok": true}` und `ablauf.stopp()` wie per Zuruf. Alles andere 404, falsche Methode 405. Host-Kopf muss `127.0.0.1:<port>` oder `localhost:<port>` sein, `Origin` oder `Sec-Fetch-Site` → 403. Kein Weg nimmt Text oder Ton an; ein Test zählt die Wege auf.
- Ohne `VIBEMIND_SPRACHE_MIKROFON=1`: kein Tasten-Faden, `KeinMikrofon`, `StilleAnzeige`; der Dienst läuft trotzdem und sagt es in `/healthz`. Mit Schalter: Tasten-Faden im Takt von 20 ms, Fenster im Hauptfaden, HTTP im Nebenfaden, sauberes Ende bei Strg+C.
- `probe`: `--wav` liest 16-bit PCM mit `wave`, mischt auf mono, rechnet mit `numpy` auf 16 kHz um, zeigt Text, Sprache, Sicherheit und Urteil des Filters samt Dauer der Erkennung; `--text` überspringt den Erkenner. Übergeben wird nur mit `--uebergeben`; dann wird bis zum Bericht verfolgt.
- README: Zweck; Schalter (Tabelle aus Task 4); was zum Ausrollen gehört und nicht getan ist (Schlüssel in Brain und Dienst, Zeile `"desktop_sprache": 8180` in der Port-Registry, Start mit dem Space); Schritte zum Ausprobieren in dieser Reihenfolge: Probe mit WAV, Probe mit Text im Trockenlauf, Dienst ohne Mikrofon, Dienst mit Mikrofon im Trockenlauf, erst dann echte Klicks; Stopp und Not-Aus samt Lösen; was ungetestet ist.

- [ ] **Step 1: Failing tests schreiben.** HTTP auf Port 0 mit echtem Socket. Die Kette in `test_desktop_sprache_kette.py`: Wurzelordner in `sys.path`; Ton-Attrappe → Erkenner-Attrappe → `Ablauf` → echter `Klient`, dessen `senden` in einen `TestClient` mit dem Router aus Task 3 geht → echte Bindung → `Aufbau`/`NachgebautesOpenFang` im Trockenlauf → Bericht in der Anzeige. Beide strengen Schalter an. Geprüft: Satz steht im Buch, Bericht beginnt mit `Trockenlauf, nichts ausgeführt`, der Werkzeug-Dienst bekam keinen Klick; mit falschem Schlüssel: Anzeige nennt den Grund, Buch leer.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu ganz `spaces/desktop/tests`
- [ ] **Step 5: Commit** `feat(desktop): Sprachdienst als Dienst, Probe von Hand und Anleitung`

**Hier ist Stufe 1 vollständig; ab hier kommt nur Stufe 2 dazu.**

---

# Teil B: Stufe 2

### Task 8: Zweiter Ausführer hinter einer Schnittstelle

**Files:**
- Create: `brain/the_brain/core/desktop_ausfuehrer.py`
- Modify: `core/desktop_schleife.py` (`nach_aufgabenstart(..., fahrer=None)`), `core/plan_executor.py` (`execute(..., desktop_ausfuehrer=None)` → `plan_ctx["desktop_ausfuehrer"]`; `fahrer=` am einen Aufruf), `core/desktop_leitstelle.py` (Feld durchreichen, `ausfuehrer_unbekannt`, Stopp), `core/desktop_bericht.py` (Ausführer im Bericht, neue Gründe), `web/routers/desktop_leitstelle.py` (Feld `ausfuehrer`), `spaces/desktop/sprache/ablauf.py` (Satz zu `ausfuehrer_unbekannt`)
- Test: `brain/the_brain/tests/test_desktop_ausfuehrer.py`; Ergänzungen in `test_desktop_leitstelle*.py`

**Interfaces:**
- Produces:

```python
SCHALTER = "VIBEMIND_DESKTOP_AUSFUEHRER"      # schleife (Vorgabe) | zweiter
ADRESSE = "VIBEMIND_DESKTOP_ZWEITER_URL"
SCHLEIFE, ZWEITER = "schleife", "zweiter"

class Ausfuehrer(Protocol):
    name: str
    kann_trocken: bool
    def bereit(self) -> str | None: ...                       # None = bereit, sonst Grund-Code
    def fuehre(self, auftrag: str, *, melden: Callable[[str], None],
               halt: threading.Event) -> dict: ...            # {"zustand", "ergebnis", "grund"?}
    def stoppen(self) -> None: ...                            # sofort, aus jedem Faden, mehrfach erlaubt

class ZweiterAusfuehrer:                                      # Platzhalter
    def __init__(self, adresse: str, *, verbindung=None, zeit_s: float = 2.0): ...

def gewaehlt(wunsch: str | None = None, umgebung=None) -> str     # wunsch vor Schalter vor Vorgabe
def fahrer(wunsch: str | None = None, umgebung=None) -> Callable | None   # None = heutige Schleife
def fremd_fahren(ausfuehrer: Ausfuehrer) -> Callable                # gleiche Aufrufform wie fuehre_aufgabe
def halt_setzen(task_id: str) -> bool                               # True, wenn ein fremder Ausführer fuhr
```

Verhalten:
- `nach_aufgabenstart` nimmt an beiden Stellen `(fahrer or fuehre_aufgabe)(task_id, auftrag, **gebunden)`. Sonst nichts. Ohne Schalter und ohne Wunsch ist das Verhalten unverändert.
- Unbekannter Wert im Schalter: `fahrer` liefert einen Fahrer, der die Aufgabe im Buch mit `fehlgeschlagen`/`ausfuehrer_unbekannt` schließt. Unbekannter Wunsch am Eingang: 400 `ausfuehrer_unbekannt`.
- `fremd_fahren`: 1. Buch lesen (`desktop_task_status`), Not-Aus oder nicht mehr offen → Ende. 2. Trockenlauf und `kann_trocken` ist `False` → `trockenlauf_nicht_moeglich`. 3. `bereit()` mit Grund → Ende mit diesem Grund. 4. `fuehre` in eigenem Faden; der Wächter prüft alle 0,5 s `halt`, die Datei `STOP` und den Zustand im Buch (Datei direkt über `desktop_klicks.ordner()`, sonst alle 5 s `desktop_task_status`) und die Grenze `ZEITGRENZE_SEKUNDEN`; tritt eines ein: `halt.set()`, `stoppen()`, höchstens 5 s auf den Faden warten. Reagiert er nicht: `fehlgeschlagen`/`reagiert_nicht`, und bis der Faden endet, lehnt `fremd_fahren` UND die heutige Schleife jede neue Aufgabe ab (`maus_nicht_frei`), denn sonst hätten zwei die Maus. 5. Buch mit `desktop_task_finish` schließen, falls noch offen. Rückgabe mit denselben Schlüsseln wie `fuehre_aufgabe` (`task_id, zustand, grund, ergebnis, agentenlaeufe=0, aufrufe, trocken, geplant=[]`) plus `ausfuehrer`. Ein `fertig` im Buch entsteht nur aus `zustand == "fertig"`; jede andere Antwort ist `fehlgeschlagen`.
- Für „auch die heutige Schleife lehnt ab“: `nach_aufgabenstart` zählt einen hängenden fremden Faden als besetzt (`desktop_ausfuehrer.haengt() -> bool`).
- `melden(text)` geht an `spur` und wird gezählt; die Zahl steht im Bericht als Schritte, weil ein fremdes Programm nicht ins Buch schreibt.
- `ZweiterAusfuehrer.bereit()`: keine Adresse → `zweiter_nicht_eingerichtet`; Adresse nicht `http` mit Host `127.0.0.1`, `localhost`, `[::1]` oder `host.docker.internal`, oder Port 8765/8766 → `zweiter_adresse_unzulaessig`; kein TCP-Anschluss in 2 s → `zweiter_nicht_erreichbar`; erreichbar, aber ohne `verbindung` → `zweiter_anbindung_fehlt`. `verbindung` ist die Stelle für das echte Programm: Objekt mit `auftrag(text, melden, halt) -> dict` und `stopp()`. `kann_trocken = False`.
- `Leitstelle.stopp`: `halt_setzen(task_id)` vor `anhalten`, damit ein fremder Ausführer ohne Umweg über das Buch hält. Der Stand und beide Berichte nennen den Ausführer, wenn es nicht die Schleife war: `(zweiter Ausführer, 4 Schritte, 20 s)`.
- Grundsätze im Bericht, wörtlich: `zweiter_nicht_eingerichtet` → `Der zweite Ausführer ist nicht eingerichtet.`; `zweiter_nicht_erreichbar` → `Der zweite Ausführer läuft nicht.`; `zweiter_anbindung_fehlt` → `Der zweite Ausführer läuft, ist aber noch nicht angebunden.`; `trockenlauf_nicht_moeglich` → `Der zweite Ausführer kann keinen Trockenlauf; echte Klicks sind aus.`; `ausfuehrer_unbekannt`, `zweiter_adresse_unzulaessig`, `reagiert_nicht`, `maus_nicht_frei` sinngemäß.
- Modulkopf nennt den offenen Punkt für die echte Anbindung: Sperrliste und Vertrag je Schritt gelten für ein fremdes Programm nicht.

- [ ] **Step 1: Failing tests schreiben** mit Attrappen-Ausführern (schafft es, hängt, ignoriert Stopp, wirft, behauptet Unfug). Pflicht:

```python
def test_ohne_schalter_faehrt_die_heutige_schleife_unveraendert(...): ...
def test_nicht_erreichbar_wird_gemeldet_und_die_schleife_faehrt_nicht_ersatzweise(...): ...  # Agent nie gefragt
def test_der_platzhalter_haengt_nicht_an_einer_stummen_adresse(...): ...   # lauschender Socket ohne accept, < 4 s
def test_nie_zwei_ausfuehrer_gleichzeitig(...): ...        # Schleife und zweiter in beiden Reihenfolgen
def test_ein_haengender_fremder_haelt_die_maus_und_sperrt_auch_die_schleife(...): ...
def test_stopp_und_not_aus_und_zeitgrenze_rufen_stoppen(...): ...
def test_im_trockenlauf_faehrt_kein_fremder(...): ...      # fuehre nie gerufen
def test_jede_aufgabe_des_zweiten_steht_im_buch_mit_ende(...): ...
```

- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu alle `tests/test_desktop_*.py` ohne neue Fehler
- [ ] **Step 5: Commit** `feat(desktop): zweiter Ausführer als Platzhalter hinter der Leitstelle`

### Task 9: Rahmen für Probeaufgaben

**Files:**
- Create: `spaces/desktop/probeaufgaben/__init__.py`, `aufgaben.yaml`, `rahmen.py`, `__main__.py`, `README.md`
- Modify: `spaces/desktop/sprache/README.md` (Verweis; Port-Zeile `"desktop_zweiter_ausfuehrer": 8181`)
- Test: `spaces/desktop/tests/test_probeaufgaben.py`

**Interfaces:**
- Consumes: `spaces.desktop.sprache.uebergabe.Klient`, `einstellungen.laden`.
- Produces: `@dataclass(frozen=True) class Probeaufgabe: id, auftrag, geschafft_wenn, vorher, beispiel: bool`; `laden(pfad=None) -> list[Probeaufgabe]`; `@dataclass class Messung: aufgabe, ausfuehrer, geschafft: bool, dauer_s: float, eingriffe: int, trocken: bool, zustand: str`; `messen(aufgabe, ausfuehrer, *, klient, frage, uhr, warten) -> Messung`; `vergleich(aufgaben, messungen) -> dict` mit `urteil: "besser" | "nicht_besser" | "offen"`, `gruende: list[str]`, `tabelle`; Aufruf `python -m spaces.desktop.probeaufgaben [--echt] [--nur ID] [--ausgabe DATEI]`.

`aufgaben.yaml`: Kopfkommentar, dass die zehn Aufgaben später mit dem Betreiber entstehen; genau drei Einträge, alle `beispiel: true`: Texteditor öffnen und einen Satz schreiben; in einer Tabellenkalkulation zwei Zahlen zusammenzählen; im Browser eine Seite öffnen und die Überschrift suchen. Ohne Marken, ohne Speichern, Löschen, Senden.

Verhalten:
- `laden` lehnt ab (`ValueError` mit Eintrag und Feld): fehlende oder unbekannte Felder, doppelte `id`, `id` nicht `[a-z0-9-]{3,40}`, Auftrag über 500 Zeichen, `beispiel` kein Wahrheitswert, mehr als 10 Aufgaben ohne `beispiel`. `yaml.safe_load`.
- Ohne `--echt`: zeigt nur, was liefe, und sendet nichts. Mit `--echt`: fragt je Aufgabe und Ausführer am Terminal nach dem Ausgangszustand (`vorher`), übergibt, misst von der Übergabe bis zum Ende, fragt dann `Geschafft? (j/n)` und `Wie oft musstest du eingreifen?`. Das sind Fragen des Messrahmens an den, der misst; der Agent selbst fragt weiterhin nichts. Eine Aufgabe, die die Leitstelle ablehnt oder die im Trockenlauf lief, zählt als `geschafft=False` und macht das Urteil `offen`.
- `vergleich`: Beispiele zählen nie. `offen`, wenn keine echte Aufgabe da ist, einer Aufgabe die Messung eines Ausführers fehlt oder eine Messung trocken war. `besser` genau dann, wenn der zweite mehr Aufgaben geschafft hat als die Schleife und bei jeder Aufgabe, die beide geschafft haben, nicht langsamer war. Eingriffe stehen in der Tabelle, entscheiden aber nicht. Bei mehreren Messungen je Paar gilt die letzte.
- Ergebnis als JSON nur mit `--ausgabe`; sonst Tabelle am Terminal.

- [ ] **Step 1: Failing tests schreiben** – jede Regel oben; `test_die_mitgelieferten_aufgaben_sind_alle_als_beispiel_markiert` (genau 3); `test_ohne_echt_wird_nichts_gesendet`; Vergleich: mehr geschafft und gleich schnell → `besser`; mehr geschafft, eine langsamer → `nicht_besser`; gleich viele → `nicht_besser`; nur Beispiele → `offen`.
- [ ] **Step 2: Rot sehen**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Grün sehen**, dazu ganz `spaces/desktop/tests`
- [ ] **Step 5: Commit** `feat(desktop): Rahmen für Probeaufgaben mit drei Beispielen`

## Nachträge aus der Schlussprüfung

Vier Entscheidungen gelten anders als oben beschrieben:

- **Sprechtaste:** Vorgabe ist `f9`, nicht mehr `strg_rechts` (weiter wählbar). Eine gehaltene Strg-Taste machte aus Klick und Enter der Automatisierung Strg+Klick und Strg+Enter.
- **Andere Taste verwirft die Aufnahme:** nur noch bei `strg_rechts`. Bei den übrigen Tasten verwürfen sonst die Klicks der laufenden Aufgabe jede Aufnahme.
- **Stopp in der Bedenkzeit:** Er verwirft den Satz und hält auch an, was schon läuft. Nur den Satz verwirft, wer die Sprechtaste antippt.
- **Ports:** Der Sprachdienst bekommt 8182 statt 8180, der zweite Ausführer 8183 statt 8181. Die alten Zahlen gehören dem früher abgenommenen Entwurfsdienst.
