# Rückweg des fertigen Videos nach Rowboat — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wird ein Video aus einem Rowboat-Konzept fertig, schreibt der Werkbank-Bote neben das Konzept die Notiz
`knowledge/Konzepte/<Name> – Video.md` und setzt im Konzept einen Verweis darauf. Bei neuer Fassung wird beides ersetzt.

**Architecture:** Ein neues Modul `spaces/marketing/workers/video_rueckweg.py` mit reinen Funktionen (Pfad prüfen,
Notiz bauen, Konzept ergänzen) und einem Durchgang `rueckweg_durchgang(...)`. Der Bote ruft es in jedem Takt nach
seinem bisherigen Durchgang auf, mit eigenem engen Rowboat-Schlüssel (`workspace:readFile`, `workspace:writeFile`)
und eigenem Merker-JSON auf der VM. Fehler im Rückweg berühren den bisherigen Durchgang nie.

**Tech Stack:** Python 3.11, nur Standardbibliothek, pytest. DB über `spaces.marketing.sync._db` (nur SELECT).
Rowboat über `POST /rpc/<kanal>` wie `werkbank_bote._rpc`.

**Spec:** `docs/superpowers/specs/2026-12-15-video-rueckweg-design.md`

## Global Constraints

- Nur diese Dateien: `spaces/marketing/workers/werkbank_bote.py`, neu `spaces/marketing/workers/video_rueckweg.py`,
  neu `spaces/marketing/workers/konzept_lesen.py` (byte-gleiche Kopie), Tests unter `spaces/marketing/workers/tests/`,
  Doku unter `docs/`. NICHT: `werkbank_arbeiter.py`, `video_stimme.py`, `claw/ton_dienst.py`, `api/werkbank.py`,
  Pult, `claw/video_slides.py`, Vorlagen, Rowboat-Fork, Konzept-Skill, `spaces/rowboat/deploy/headless/auftraege/`.
- Notizpfad genau `knowledge/Konzepte/<Name> – Video.md` (Gedankenstrich U+2013, je ein Leerzeichen davor/danach).
- Konzeptpfad gültig nur als `knowledge/Konzepte/<Name>.html`: genau drei Segmente, `<Name>` nicht leer, ohne `/`,
  `\`, `:`, `..`, ohne Zeichen < U+0020, U+007F, ohne Surrogate, Gesamtlänge ≤ 500.
- Notizinhalt nur: Konzeptname, Auftrag (8 Zeichen), Fassung, Länge `m:ss`, Fertig `TT.MM.JJJJ HH:MM` (Europe/Berlin),
  Datei `media-erzeugt/<datei>`, Link `<MARKETING_ANZEIGE_URL>/oberflaeche/werkbank/<auftrag-id>` (Zeile entfällt
  ohne URL). Jeder Wert einzeilig, ohne `[ ] ( )`, gekappt auf 160 Zeichen.
- Verweis im Konzept: `bezuege` += `"[[Konzepte/<Name> – Video]]"` (nur wenn fehlend); Kasten
  `<aside id="rowboat-video-rueckweg">…</aside>` direkt vor dem letzten `</body>`, bei neuer Fassung ersetzt.
  `video` (samt `video.auftrag`) bleibt unverändert. Neue Seite muss mit `konzept_lesen.lesen` gültig lesbar sein,
  gleiches `video`, Block ≤ 20.000 UTF-16-Einheiten; sonst Konzept nicht schreiben.
- Knopf im Kasten: `<button type="button" data-pfad="<HTML-maskierter Notizpfad>"
  onclick="parent.postMessage({type:'rowboat:notiz-oeffnen',pfad:this.dataset.pfad},'*')">`. Der Konzeptname steht
  nie in einem JavaScript-String; im Kasten-Text nur HTML-maskiert (`html.escape(..., quote=True)`).
- Datenblock nach dem Ergänzen Zeichen für Zeichen gleich bis auf den Wert von `bezuege` (Test).
- Nur Aufträge mit `mandant` = `WERKBANK_RUECKWEG_MANDANT`; fehlt die Einstellung, bleibt der Rückweg aus.
- Höchstens 5 Konzepte (Notiz + Verweis) je Durchgang schreiben (`MAX_JE_DURCHGANG = 5`), Rest im nächsten Takt.
- Konzept schreiben nur mit `expectedEtag` aus dem vorherigen `workspace:readFile`. Fehlschlag = nächster Takt.
- Env: `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` (fehlt → Rückweg aus, einmal im Log), `MARKETING_ANZEIGE_URL`,
  `WERKBANK_RUECKWEG_STAND` (Merker-Datei, Vorgabe `~/.local/state/werkbank-rueckweg.json`).
- Schlüssel nie in Log oder Fehlertext (nur Typname und Status, wie `_rpc`).
- Tests nie gegen echte DB oder echtes Rowboat. pytest mit `--basetemp` auf C: und `-p no:cacheprovider`, Python
  `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe`. Conventional Commits mit
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Kein Push, kein Merge.

## Review Focus

1. Konzeptname mit Sonderzeichen (Umlaute, Leerzeichen, `[`, `"`, `</script`) → Notiz und Kasten bleiben harmlos
   (HTML-escaped im Kasten, JSON-escaped im Block, keine eingeschleusten Links).
2. Konzept wurde zwischen Lesen und Schreiben geändert → kein Überschreiben, Merker bleibt offen, nächster Takt neu.
3. Zwei fertige Aufträge zum selben Konzept → nur der jüngste zählt; ältere Fassung überschreibt nie die neuere.
4. Rowboat oder DB nicht erreichbar → bisheriger Bote-Durchgang läuft unverändert, Rückweg zählt Fehler.
5. Merker-Datei fehlt oder ist kaputt → jede Notiz genau einmal neu, höchstens 5 je Durchgang, kein Absturz.
6. Auftrag eines anderen Mandanten mit passendem Konzeptpfad → weder Notiz noch Verweis.

---

### Task 1: Byte-gleiche Kopie von `konzept_lesen`

**Files:**
- Create: `spaces/marketing/workers/konzept_lesen.py` (Kopie von `spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py`)
- Test: `spaces/marketing/workers/tests/test_konzept_lesen_kopie.py`

**Interfaces:** Produces `konzept_lesen.lesen(html) -> (dict|None, str|None)`, `konzept_lesen.KONZEPT_BLOCK_ID`,
`konzept_lesen.BLOCK_MAX`, `konzept_lesen.utf16_laenge`.

- [ ] Test `test_kopie_byte_gleich`: Bytes beider Dateien gleich (liest beide Pfade relativ zur Repo-Wurzel).
- [ ] Test laufen lassen → FAIL (Datei fehlt). Kopieren (`cp`, keine Zeilenend-Umwandlung; `.gitattributes`
      prüfen). Test → PASS. Commit `chore(marketing): konzept_lesen fuer den Rueckweg byte-gleich kopiert`.

### Task 2: Reine Funktionen in `video_rueckweg.py`

**Files:** Create `spaces/marketing/workers/video_rueckweg.py`; Test `spaces/marketing/workers/tests/test_video_rueckweg.py`

**Interfaces (Produces):**
- `konzept_name(pfad: object) -> str | None` — Name aus gültigem Konzeptpfad, sonst None.
- `notiz_pfad(name: str) -> str` — `knowledge/Konzepte/<name> – Video.md`.
- `@dataclass(frozen=True) class Fertig: auftrag_id: str; konzept_pfad: str; datei: str; fassung: int; dauer_s: float; fertig_um: str; fertig_ts: float` (`fertig_um` schon als `TT.MM.JJJJ HH:MM`; `fertig_ts` = Epoch von `w.geaendert`, zum Ordnen „jüngster je Konzept“).
- `notiz_text(f: Fertig, name: str, anzeige_url: str) -> str`
- `konzept_ergaenzen(html: str, name: str, f: Fertig) -> str | None` — neue Seite oder None (unverändert lassen).

- [ ] Tests (Werte aus Global Constraints), mindestens:
  - `konzept_name("knowledge/Konzepte/Technologie Probe LiteLLM kurz.html") == "Technologie Probe LiteLLM kurz"`;
    None für `knowledge/Konzepte/a/b.html`, `knowledge/Kanal/x.html`, `knowledge/Konzepte/.html`,
    `knowledge/Konzepte/x.md`, `../x.html`, Steuerzeichen, 501 Zeichen, Nicht-String.
  - `notiz_pfad("X") == "knowledge/Konzepte/X – Video.md"`.
  - `notiz_text`: enthält `[[Konzepte/<Name>.html]]`, `Auftrag: 50bbaab3`, `Fassung: 1`, `Länge: 3:07` für 187.4 s,
    `Datei: media-erzeugt/wb-50bbaab3-video-f1.mp4`, `Ansehen: https://x.test/oberflaeche/werkbank/<id>`;
    ohne URL keine `Ansehen:`-Zeile; Name mit `](http://böse)` erscheint ohne `[]()`; Zeilenumbruch im Namen wird Leerzeichen.
  - `konzept_ergaenzen` auf einem Musterkonzept (gültiger Block mit `video`, `bezuege: ["[[Marke/Marke]]"]`):
    `bezuege` enthält danach beide; `lesen(neu)` gültig, `video` gleich; Kasten mit `id="rowboat-video-rueckweg"`
    steht vor `</body>`, enthält `Fassung 1` und den `rowboat:notiz-oeffnen`-Pfad; zweiter Aufruf mit Fassung 2 →
    genau ein Kasten, Fassung 2, `bezuege` ohne Dopplung; Name mit `'`, `"`, `</script>`, `<` und Zeilenumbruch → Block bleibt gültig,
    Kasten enthält den Namen nur maskiert, kein `pfad:'` im Kasten, Pfad nur in `data-pfad`; Block-Text nach dem
    Ergänzen gleich dem alten bis auf den `bezuege`-Wert;
    kein Block / ungültiger Block / kein `</body>` / Block würde > 20.000 → None.
- [ ] FAIL sehen, implementieren (Block per `konzept_lesen`-Regeln finden: das `<script id="rowboat-konzept"
      type="application/json">`-Element; nur dessen Inhalt neu serialisieren mit `json.dumps(..., ensure_ascii=False)`
      und `</` als `<\/`; Rest der Seite byte-gleich), PASS, Commit `feat(marketing): Notiz und Konzeptverweis fuer den Video-Rueckweg`.

### Task 3: Durchgang `rueckweg_durchgang`

**Files:** Modify `spaces/marketing/workers/video_rueckweg.py`; Test `spaces/marketing/workers/tests/test_video_rueckweg_durchgang.py`

**Interfaces:**
- Consumes Task 2.
- Produces `fertige_lesen(db) -> list[Fertig]` (eine SELECT-Abfrage, siehe unten) und
  `rueckweg_durchgang(db, rpc, merker_pfad: str, anzeige_url: str, mandant: str) -> dict` mit Zählern
  `{"notizen": n, "konzepte": n, "konflikte": n, "fehler": n}`. `rpc(kanal, body)` wie `werkbank_bote._rpc`.
- SQL (nur lesen, Ergebnis als jsonb je Zeile): Video-Aufträge `a.art = 'video'`, `a.eingabe->'konzept'->>'pfad'`
  beginnt mit `knowledge/Konzepte/`, `a.ergebnis ? 'datei'`, `a.geaendert > now() - interval '14 days'`, verbunden
  mit `marketing.video_werke w ON w.auftrag = a.id`; `fertig_um` = `to_char(w.geaendert AT TIME ZONE 'Europe/Berlin', 'DD.MM.YYYY HH24:MI')`.

- [ ] Tests mit Fake-`db` und Fake-`rpc`:
  - neuer fertiger Auftrag → `workspace:writeFile` für Notiz (`opts.atomic` true, utf8), `workspace:readFile` des
    Konzepts, `workspace:writeFile` des Konzepts mit `expectedEtag` = gelesenes `etag`; Merker hält
    `{notizpfad: {"auftrag": id, "fassung": n}}`; zweiter Durchgang schreibt nichts.
  - Fassung 2 desselben Auftrags oder jüngerer Auftrag zum selben Konzept → beides neu; älterer Auftrag nach jüngerem → nichts.
  - Konzept-Schreiben wirft (Etag-Konflikt) → `konflikte` +1, Merker nicht gesetzt, nächster Durchgang versucht erneut.
  - `konzept_ergaenzen` gibt None → nur Notiz, Merker gesetzt (kein endloses Wiederholen).
  - ungültiger Konzeptpfad aus DB → übersprungen, kein RPC.
  - Auftrag mit anderem `mandant` und passendem Konzeptpfad → kein RPC (Filter im SQL als Parameter UND in Python geprüft).
  - 7 neue fertige Konzepte, leerer Merker → genau 5 geschrieben, die übrigen 2 im nächsten Durchgang.
  - DB wirft → `fehler` +1, kein RPC. Merker-Datei fehlt/kaputt → behandelt wie leer; Speichern atomar (temp + replace).
- [ ] FAIL, implementieren, PASS, Commit `feat(marketing): Durchgang fuer den Video-Rueckweg`.

### Task 4: Einhängen in den Werkbank-Boten

**Files:** Modify `spaces/marketing/workers/werkbank_bote.py`; Test `spaces/marketing/workers/tests/test_werkbank_bote.py` (ergänzen)

**Interfaces:** Consumes `video_rueckweg.rueckweg_durchgang`.

- [ ] Tests:
  - ohne `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` oder ohne `WERKBANK_RUECKWEG_MANDANT` → Rückweg wird nicht
    aufgerufen, ein Log-Eintrag pro Prozess.
  - mit Datei → Rückweg bekommt ein `rpc`, das den Notiz-Schlüssel nutzt (nicht den bisherigen), Host/URL wie `_rpc`.
  - Rückweg wirft → bisheriger `durchgang` liefert seine Zähler unverändert, Fehler nur als Typname im Log.
  - Schlüsselwert erscheint in keinem Log-Text (caplog).
- [ ] Implementieren: `_rpc` um einen Schlüssel-Parameter erweitern (Vorgabe bisheriger Schlüssel), in der
      Hauptschleife nach `durchgang()` `rueckweg_durchgang(...)` in eigenem `try`, mit `MARKETING_ANZEIGE_URL` (getrimmt,
      ohne Schrägstrich am Ende) und `WERKBANK_RUECKWEG_STAND`. Bestehende Tests bleiben grün.
- [ ] Commit `feat(marketing): Werkbank-Bote schreibt den Video-Rueckweg nach Rowboat`.

### Task 5: Ausroll-Anleitung

**Files:** Create `docs/operations/2026-12-15-video-rueckweg-ausrollen.md`

- [ ] Voraussetzung zuerst: Pfadgrenze für Schlüssel im Rowboat-Server (Fork, Sitzung Rowboat) ausgerollt; ohne
      sie wird der Schlüssel nicht angelegt. Hinweis: Link „Ansehen“ ist intern, Notiz nie nach außen.
- [ ] Schritte je eigenes Ja (aus der Spec): Schlüssel mit Pfadgrenze `knowledge/Konzepte/` `node rowboat-server.cjs scoped-key add werkbank-notiz workspace:readFile,workspace:writeFile --path knowledge/Konzepte/` (Pfadgrenze Fork 3ca180f0a)
      (Wert ungesehen in Datei, 0600), Env-Zeilen des Boten, `~/marketing-os` nachziehen (prüft, dass
      `konzept_lesen.py` dort liegt), `marketing-werkbank-bote.service` neu, Probe mit `50bbaab3`, Rückweg.
      Abhängigkeit nennen: Schutzregel im Konzept-Skill (Rowboat-Fork, Zweig cc/haengender-lauf, Commit
      412897e13), damit Agenten Kasten und „– Video“-Eintrag nicht entfernen; sie sollte vor oder mit diesem
      Rückweg ausgerollt sein. Pflicht-Abschnitt aus der Spec übernehmen: vor jedem Zurückgehen auf ein Rowboat-Bündel ohne Pfadgrenze alle Schlüssel mit `paths=` entfernen. Nennen: was nicht geprüft ist (echtes Rowboat, echter Etag-Konflikt). Commit `docs(marketing): Ausrollen Video-Rueckweg`.
