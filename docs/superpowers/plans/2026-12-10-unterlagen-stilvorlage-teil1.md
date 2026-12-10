# Unterlagen als Stilvorlage – Teil 1 (Kästchen, Stilprofil, Anzeige) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Jede Marken-Unterlage bekommt Kästchen („wofür ist sie Vorbild“). Beim Lesen entsteht am PC ein Stilprofil
je Unterlage, und die Markenseite zeigt Kästchen, Rückfrage, Profil-Kurzfassung und den Schalter „Unterlagen als
Stilvorlage für Videos“. Die Werkbank nutzt das Profil erst in Teil 2 (eigener Plan nach dem Zusammenführen von
`cc/werkbank-selbstlauf`).

**Architecture:** Kein neuer Dienst und keine neue Auftragsart. Der Marken-Arbeiter am PC erkennt zwei feste
Auftragstexte (`UNTERLAGEN_AUFTRAG`, neu `STILPROFIL_AUFTRAG`) und ruft vor dem Marken-Vorschlag bzw. statt ihm den
neuen Schritt `stil_arbeiter.stil_erstellen`. Der Schritt holt die Unterlagen-Bytes über den vorhandenen Medienweg des
Auftrags, löst Bilder und Text ohne Claude heraus, macht 1 Lese-Aufruf und bis zu 3 Bild-Aufrufe, prüft alles streng
und schreibt das Profil nach `MARKETING_STIL_ABLAGE/<mandant>/`. Eine Kurzfassung und die Kästchen-Vorschläge meldet er
über eine neue Arbeiter-Route an die VM. Migration 113 trägt die neuen Spalten und Funktionen.

**Tech Stack:** Python 3 (FastAPI, Standardbibliothek zipfile/hashlib), pypdfium2 + Pillow (nur am PC), Postgres
(plpgsql), Server-HTML der Marketing-Oberfläche, pytest.

**Spec:** `docs/superpowers/specs/2026-12-10-unterlagen-stilvorlage-design.md` (vor jeder Aufgabe lesen; Abschnitte
3, 6.1–6.3 sind Teil 1).

## Global Constraints

- Alle Pfade relativ zu `spaces/marketing/`. Arbeitsbaum `C:\Users\User\ClaudeWork\wt-unterlagen-stil`, Zweig
  `cc/unterlagen-stil`. Nicht anfassen: `workers/werkbank_arbeiter.py`, `workers/werkbank_api.py`, `api/werkbank.py`,
  `api/oberflaeche/daten.py`, `api/oberflaeche/werkbank*.py`, `claw/video_*.py`, `video_werkbank/`, `api/video.py`,
  `api/server.py` (fremde Claims).
- Python: `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe`. pytest immer mit
  `-p no:cacheprovider --basetemp=C:\Users\User\AppData\Local\Temp\pt-stil`.
- Tests nur gegen Wegwerf-Postgres (`tests/hilfen/wegwerf_pg.py`, `MARKETING_TEST_PG_BIN`), nie gegen echte Dienste,
  kein `--env-file`. Kein echter Claude-Aufruf in Tests (`fragen_strom` wird ersetzt).
- Kästchen-Werte genau: `ZWECKE = ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")`.
  Anzeige: Folien-Set, Design & Look, Bilder, Ton, Hooks, Inhalt, Avatar, Stimme. `avatar` nur bei `art = 'bild'`.
- Folien-Merkmale genau: `grund_art` ∈ {hell, dunkel}; `titel_lage` ∈ {oben_links, oben_mitte, mitte};
  `logo_ecke` ∈ {oben_rechts, unten_rechts, unten_links, keins}; `dichte` ∈ {luftig, dicht};
  `akzent_form` ∈ {balken, linie, flaeche, keine}.
- Grenzen: Ton-Beispielsätze 3–6 (weniger als 3 gültige → `ton` nur mit Beschreibung), Hooks ≤ 5, Fakten ≤ 20
  je Unterlage, Bilder: Kante ≥ 300 px, doppelte (sha256) weg, höchstens 18 beschrieben je Auftrag, Rückfrage ≤ 200
  Zeichen, Beschreibung ≤ 300 Zeichen. Je Auftrag höchstens 1 Lese-Aufruf + 3 Bild-Aufrufe (je ≤ 6 Bilder,
  `chat_worker.MAX_BILDER`).
- Feste Texte: `UNTERLAGEN_AUFTRAG` bleibt wie in `api/marke.py:740`;
  `STILPROFIL_AUFTRAG = "Erstelle das Stilprofil aus diesen Unterlagen."`.
- Ablage-Umgebungsvariable `MARKETING_STIL_ABLAGE`. Nicht gesetzt → Profil wird nicht erstellt, ein Hinweis,
  der Marken-Lauf geht wie heute weiter. Nie unter dem Rowboat-Wissensordner (`markenwissen.wurzel()`).
- Ein Fehler im Stil-Schritt bricht den Marken-Vorschlag nie ab (Hinweis statt Ausnahme). Nur `cw._Verloren`
  (Vergabe verloren) geht durch.
- Keine Kunden- oder Markennamen in Code, Tests, Doku; Testfirmen erfunden.
- Migrationen ändern keine bestehende Funktion (insbesondere nicht `pult_mandant_loeschen`, `pult_unterlagen_geben`,
  `pult_marke_anlegen`) und keine bestehende CHECK-Bedingung. Kopfzeile: `-- RUNBOOK: nach 110 (Reihenfolge 104, 105, 107, 108, 110, 113); unabhaengig von 112.` 113 fasst nur
  `marken_unterlagen` und `marken_spiegel` an und darf vor oder nach 112 eingespielt werden.
- Conventional Commits, je Aufgabe ein Commit, Abschluss `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  Nur eigene Dateien stagen (`git add <pfad>`), nie `-a`.

## Review Focus

1. **Felix hat umgehakt, danach läuft ein neues Lesen** → seine Kästchen (`zwecke_von = 'betreiber'`) bleiben exakt;
   nur Unterlagen mit `zwecke_von <> 'betreiber'` bekommen Vorschläge. Test in Task 1 (SQL) und Task 5 (Worker).
2. **Claude liefert umformulierte „Zitate“, erfundene Zahlen oder Merkmale außerhalb der Auswahl** → sie fallen raus,
   der Rest des Teils bleibt. Test in Task 3.
3. **Eine Unterlage ist kaputt, verschlüsselt, ohne Bilder oder zu groß** → die anderen Teile entstehen trotzdem, ein
   Hinweis nennt die Unterlage. Test in Task 2 und Task 5.
4. **Unterlage wird nach dem Profil entfernt** → beim nächsten Speichern fällt ihr Teil weg; die Markenseite zeigt
   für entfernte Unterlagen nichts und zählt sie nicht als „veraltet“. Test in Task 3 und Task 6.
5. **Mandantenkennung mit Pfadzeichen oder fremde Marke** → Ablage schreibt nur unter `<wurzel>/<mandant>/`, eine
   ungültige Kennung schreibt gar nichts; die Arbeiter-Route meldet Zwecke nur für Unterlagen dieser Marke. Test in
   Task 3 und Task 6.

---

### Task 1: Migration 113 (Spalten und Funktionen)

**Files:**
- Create: `db/113_unterlagen_stil.sql`, `db/verify_113.sql`
- Test: `tests/test_migration_113.py` (statisch + Live-Probe nach dem Muster `tests/test_migration_110.py`)

**Interfaces:**
- Produces (SQL, alle `LANGUAGE plpgsql`, nicht für PUBLIC, wie 108):
  - `marketing.marken_unterlagen` + `zwecke text[] NOT NULL DEFAULT '{}'` mit
    `CONSTRAINT marken_unterlagen_zwecke_check CHECK (zwecke <@ ARRAY['folien','design','bilder','ton','hooks','inhalt','avatar','stimme']::text[])`,
    + `zwecke_von text NOT NULL DEFAULT ''` mit `CHECK (zwecke_von IN ('', 'assistent', 'betreiber'))`,
    + `frage text` mit `CHECK (frage IS NULL OR char_length(frage) BETWEEN 1 AND 200)`.
  - `marketing.marken_spiegel` + `stil jsonb` (`CHECK (stil IS NULL OR jsonb_typeof(stil) = 'object')`),
    + `stil_aktiv boolean NOT NULL DEFAULT true`.
  - `marketing.pult_unterlage_zwecke(p_mandant text, p_id uuid, p_zwecke text[], p_von text) RETURNS boolean` –
    setzt `zwecke` (doppelte einmal, Reihenfolge von ZWECKE), `zwecke_von = 'betreiber'`, `frage = NULL`; false, wenn
    die Unterlage nicht dieser Marke gehört; `RAISE 'Avatar geht nur bei Bildern.'` bei `avatar` und `art <> 'bild'`;
    `RAISE 'Unbekanntes Kästchen.'` bei Werten außerhalb.
  - `marketing.pult_stil_aktiv(p_mandant text, p_aktiv boolean) RETURNS boolean` – Upsert in `marken_spiegel`
    (nur `stil_aktiv`), false bei unbekannter Marke.
  - `marketing.pult_marke_stil_melden(p_mandant text, p_stil jsonb, p_zwecke jsonb) RETURNS integer` – setzt
    `marken_spiegel.stil = p_stil` (Upsert, `stil_aktiv` unberührt); `p_zwecke` ist ein Array
    `[{"dateiname": text, "zwecke": [text], "frage": text}]`; für jede Unterlage DIESER Marke mit diesem Dateinamen
    und `zwecke_von <> 'betreiber'`: `zwecke` = gültige Werte (avatar nur bei bild), `zwecke_von = 'assistent'`,
    `frage` = getrimmt, leer → NULL, über 200 Zeichen gekürzt. Rückgabe: Zahl geänderter Zeilen.

- [x] **Step 1: Write the failing test** – statisch: Kopfzeile `-- RUNBOOK: nach 110`, die drei Signaturen wörtlich,
  die CHECK-Texte wörtlich, `verify_113.sql` existiert und endet mit `ROLLBACK`; kein `CREATE OR REPLACE` einer
  Funktion aus 064–112. Live (skip ohne `MARKETING_TEST_PG_BIN`): Unterbau wie `test_migration_110` (`tests/hilfen/unterbau_110.sql`), dann 113 zweimal (idempotent), dann `verify_113` ok. Live-Fälle:
  `test_betreiber_kaestchen_bleiben_beim_melden` (erst `pult_unterlage_zwecke(...,ARRAY['ton'],...)`, dann
  `pult_marke_stil_melden` mit `["folien"]` → Zeile behält `{ton}`, Rückgabe 0),
  `test_melden_setzt_vorschlag_und_frage`, `test_avatar_nur_bei_bild`, `test_melden_fremde_marke_aendert_nichts`,
  `test_stil_aktiv_bleibt_beim_melden` (`pult_stil_aktiv(m,false)` → melden → `stil_aktiv` false).
- [x] **Step 2: Run** `...python.exe -m pytest tests/test_migration_113.py -p no:cacheprovider --basetemp=...` → FAIL (Datei fehlt).
- [x] **Step 3: Implement** `db/113_unterlagen_stil.sql` (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, Constraints per
  `DO`-Block nur anlegen, wenn nicht vorhanden) und `db/verify_113.sql` (`BEGIN; ... RAISE bei Abweichung ...; ROLLBACK;`,
  prüft Spalten, Constraints, drei Funktionen, die Betreiber-Regel an einer Probezeile).
- [x] **Step 4: Run** wie Step 2, mit gesetztem `MARKETING_TEST_PG_BIN` → PASS (statisch und live).
- [x] **Step 5: Commit** `feat(marketing): Migration 113 – Kästchen je Unterlage und Stilprofil der Marke`.

### Task 2: Bilder und Folienaufbau herauslösen (ohne Claude)

**Files:**
- Create: `claw/stil_bilder.py`
- Test: `claw/tests/test_stil_bilder.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Bild: kennung: str; endung: str; roh: bytes; breite: int; hoehe: int; herkunft: str`
    (`kennung` = sha256 der Bytes, erste 32 Hex; `endung` ∈ {"png", "jpg"}; `herkunft` z. B. "Folie 3", "Seite 2",
    "Datei").
  - `MIN_KANTE = 300`, `BESCHREIBEN_MAX = 18`
  - `bilder_aus(name: str, roh: bytes) -> tuple[list[Bild], list[str]]` – (Bilder, Hinweise). pptx: `ppt/media/*`
    mit Folie aus den Beziehungen; docx: `word/media/*`; pdf: eingebettete Bildobjekte über pypdfium2
    (`FPDF_PAGEOBJ_IMAGE`, Bitmap ohne Rendern, als PNG); png/jpg: die Datei selbst (`herkunft="Datei"`). Andere
    Formate in den Medienordnern (emf, wmf, svg, gif) werden übersprungen. Kante < 300 fällt weg; doppelte Kennung
    einmal. Nutzt die Zip-Grenzen aus `claw/unterlagen.py` (`_MAX_ENTPACKT`). Wirft nie.
  - `auswahl(bilder: list[Bild], n: int = BESCHREIBEN_MAX) -> list[Bild]` – die n größten nach Fläche, stabil.
  - `folien_aufbau(roh: bytes, max_folien: int = 10) -> str` – kurzer Text je Folie: Folienformat aus
    `ppt/presentation.xml` (`p:sldSz`), je Platzhalter Typ (`p:ph type`) und Lage in Prozent der Folie (aus `a:off`/
    `a:ext`), Hintergrundfarbe falls `p:bg` gesetzt. Leer bei Fehlern. Für den Lese-Aufruf (Task 4).

- [x] **Step 1: Write the failing tests** – Fixtures im Test erzeugen (zipfile + Pillow, PDF mit Bild über
  reportlab oder pypdfium2): `test_pptx_bild_mit_folie`, `test_kleine_bilder_fallen_weg` (299 px raus, 300 px drin),
  `test_doppelte_bilder_einmal`, `test_pdf_eingebettetes_bild`, `test_png_datei_selbst`,
  `test_kaputte_datei_hinweis_kein_fehler`, `test_emf_uebersprungen`, `test_auswahl_groesste_zuerst`,
  `test_folien_aufbau_titel_oben_links` (Platzhalter `title` bei x=5 %, y=4 % → Text enthält „title“ und „oben“).
- [x] **Step 2: Run** `pytest claw/tests/test_stil_bilder.py ...` → FAIL (Modul fehlt).
- [x] **Step 3: Implement** `claw/stil_bilder.py` mit den obigen Signaturen.
- [x] **Step 4: Run** → PASS.
- [x] **Step 5: Commit** `feat(marketing): Bilder und Folienaufbau aus Unterlagen herauslösen`.

### Task 3: Stilprofil – Prüfung, Zusammenführen, Ablage, Kurzfassung

**Files:**
- Create: `claw/stilprofil.py`
- Test: `claw/tests/test_stilprofil.py`

**Interfaces:**
- Consumes: `stil_bilder.Bild` (Task 2).
- Produces:
  - Konstanten `ZWECKE`, `MERKMALE: dict[str, tuple[str, ...]]` (Werte aus Global Constraints), `ENV = "MARKETING_STIL_ABLAGE"`,
    `UNTERLAGE_NAME = re.compile(r"unt-[0-9a-f]{32}\.(?:pdf|docx|pptx|txt|md|png|jpg)")` (gleiche Regel wie
    `marken_arbeiter._UNTERLAGE`; ein Test hält beide gleich).
  - `wurzel() -> str | None` – Wert von `ENV`, leer/None → None.
  - `teil_pruefen(roh: object, text: str, art: str) -> tuple[dict, list[str], str, list[str]]` – aus der Claude-Antwort
    für EINE Unterlage: (teil, zwecke, frage, hinweise). `teil` hat nur gültige Schlüssel `folien`, `ton`
    (`{"beschreibung": str ≤300, "saetze": [str]}`), `hooks`, `fakten` (`[{"aussage", "zitat"}]`). Regeln:
    Sätze, Hooks und Zitate müssen nach `normal()` als Teilzeichenkette in `normal(text)` stehen; jede Zahlfolge
    (`\d+(?:[.,]\d+)*`) einer Aussage muss im Zitat stehen; Merkmale nur aus `MERKMALE`; `zwecke` ⊆ `ZWECKE`,
    `avatar` nur bei `art == "bild"`; `frage` getrimmt ≤ 200. Ungültiges fällt weg, mit Hinweis je Art (nicht je Satz).
  - `normal(s: str) -> str` – Leerraum zu einem Leerzeichen, „ “ ” " ‚ ‘ ’ ' → `"`, getrimmt. Keine Groß/Klein-Änderung.
  - `zusammenfuehren(alt: dict | None, neu: dict[str, dict], vorhanden: set[str], jetzt: str) -> dict` – Profil
    `{"fassung": 1, "erstellt_am": jetzt, "teile": {dateiname: teil}}`: Teile aus `neu` ersetzen gleichnamige,
    andere aus `alt` bleiben, Dateinamen außerhalb `vorhanden` fallen weg.
  - `speichern(wurzel: str, mandant: str, profil: dict, bilder: list[Bild]) -> list[str]` – schreibt
    `<wurzel>/<mandant>/stilprofil.json` (atomar: temp + replace) und `bilder/<kennung>.<endung>`; löscht Bilddateien,
    auf die kein Teil mehr zeigt. Mandant muss `^[a-z0-9][a-z0-9_-]{0,63}$` sein (wie `markenprofil`), sonst nichts
    schreiben, Hinweis. Rückgabe: Hinweise.
  - `lesen(wurzel: str, mandant: str) -> dict | None` – nie werfen; kaputte Datei → None.
  - `kurzfassung(profil: dict, hinweise: list[str]) -> dict` – für die VM: `{"erstellt_am", "teile": {dateiname:
    {"folien": {...}, "ton": beschreibung, "hooks": n, "fakten": n, "bilder": n, "avatar": bool}}, "hinweise": [≤10]}`,
    als JSON höchstens 16 KB (sonst Ton-Beschreibungen kürzen).

  Ein Teil hat zusätzlich (vom Worker gesetzt): `"anzeigename"`, `"art"`, `"gelesen_am"`, `"bilder": [{"kennung",
  "datei": "bilder/<kennung>.<endung>", "herkunft", "breite", "hoehe", "beschreibung"}]`, `"avatar": "bilder/..." | None`.

- [x] **Step 1: Write the failing tests** – `test_umformuliertes_zitat_faellt_weg`, `test_zahl_nicht_im_zitat_faellt_weg`,
  `test_anfuehrungszeichen_und_leerraum_gelten_gleich`, `test_merkmal_ausserhalb_faellt_weg`,
  `test_avatar_nur_bei_bild`, `test_zu_wenige_saetze_nur_beschreibung`, `test_zusammenfuehren_ersetzt_nur_gelesene`,
  `test_zusammenfuehren_entfernte_unterlage_faellt_weg`, `test_speichern_raeumt_verwaiste_bilder`,
  `test_speichern_ungueltiger_mandant_schreibt_nichts` (`"../x"`), `test_lesen_kaputte_datei_none`,
  `test_kurzfassung_hoechstens_16kb`, `test_wurzel_leer_ist_none` (alle mit `tmp_path`).
- [x] **Step 2: Run** `pytest claw/tests/test_stilprofil.py ...` → FAIL.
- [x] **Step 3: Implement** `claw/stilprofil.py`.
- [x] **Step 4: Run** → PASS.
- [x] **Step 5: Commit** `feat(marketing): Stilprofil prüfen, zusammenführen und ablegen`.

### Task 4: Prompts für Lese- und Bild-Aufruf

**Files:**
- Create: `claw/stil_prompt.py`
- Test: `claw/tests/test_stil_prompt.py`

**Interfaces:**
- Consumes: `stilprofil.ZWECKE`, `stilprofil.MERKMALE`, `stil_bilder.Bild`.
- Produces:
  - `SYSTEM_LESEN: str`, `SYSTEM_BILDER: str` – deutsch; verlangt NUR JSON; wörtliche Zitate; keine Erfindung;
    erklärt die acht Kästchen in einem Satz je Kästchen; Rückfrage nur bei echter Unsicherheit.
  - `lesen_text(unterlagen: list[dict]) -> str` – je Unterlage `{"dateiname", "anzeigename", "art", "text",
    "aufbau"}` (Text aus `unterlagen.text_aus`, auf `unterlagen.MAX_ZEICHEN // len(unterlagen)` gekürzt; `aufbau` aus
    `stil_bilder.folien_aufbau` für pptx), dazu die erwartete Antwortform:
    `{"unterlagen": [{"dateiname": "...", "zwecke": [...], "frage": "", "folien": {...}, "ton": {"beschreibung": "...",
    "saetze": [...]}, "hooks": [...], "fakten": [{"aussage": "...", "zitat": "..."}]}]}`.
  - `bilder_text(bilder: list[Bild]) -> str` – Kennungen in Reihenfolge der Bildteile; Antwortform
    `{"bilder": [{"kennung": "...", "beschreibung": "..."}]}`.
  - `antwort_json(text: str) -> dict` – erstes JSON-Objekt aus der Antwort (auch in ```json-Zaun); wirft
    `StilAntwortFehler` bei keinem gültigen Objekt.

- [x] **Step 1: Write the failing tests** – `test_lesen_text_nennt_alle_dateinamen_und_kaestchen`,
  `test_lesen_text_kuerzt_je_unterlage`, `test_bilder_text_kennungen_in_reihenfolge`, `test_antwort_json_mit_zaun`,
  `test_antwort_json_ohne_objekt_wirft`.
- [x] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [x] **Step 5: Commit** `feat(marketing): Prompts für das Stilprofil`.

### Task 5: Stil-Schritt im Marken-Arbeiter

**Files:**
- Create: `workers/stil_arbeiter.py`
- Modify: `workers/marken_arbeiter.py` (`MarkenApi` um `stil`, Weiche am Anfang von `_chat_mit_spur`)
- Test: `workers/tests/test_stil_arbeiter.py`, Ergänzung `tests/test_marken_arbeiter.py`

**Interfaces:**
- Consumes: Task 2–4; `chat_worker._holen`, `chat_worker._bild_als_teil`, `chat_worker.halten`, `chat_worker.MAX_BILDER`,
  `unterlagen.text_aus`.
- Produces:
  - `stil_arbeiter.UNTERLAGEN_AUFTRAG`, `stil_arbeiter.STILPROFIL_AUFTRAG` (gleich den Konstanten in `api/marke.py`;
    ein Test hält beide gleich, wie bei `_UNTERLAGE`).
  - `@dataclass class StilErgebnis: antwort: str; hinweise: list[str]; teile: int`
  - `stil_erstellen(api, aid: str, auftrag: dict, mandant: str, fragen_strom, halten_takt_s: float, spur,
    wurzel_stil: str | None = None, jetzt=datetime.datetime.now) -> StilErgebnis` – Ablauf: Anhänge aus
    `kontext.anhaenge` mit Namen nach `stilprofil.UNTERLAGE_NAME` (kein Import aus `marken_arbeiter`, sonst Kreisimport) → Bytes über `api.medium` (unter `cw.halten`) →
    `unterlagen.text_aus`, `stil_bilder.bilder_aus` → 1 Lese-Aufruf (`SYSTEM_LESEN`, ohne Websuche) → je Unterlage
    `stilprofil.teil_pruefen` → `stil_bilder.auswahl` → bis zu 3 Bild-Aufrufe zu je `cw.MAX_BILDER` → Beschreibungen
    an die Bilder (Bilder ohne gültige Beschreibung fallen weg) → `zusammenfuehren` mit `lesen(...)` und
    `vorhanden` = Dateinamen aus `api.unterlagen_namen(mandant)` (falls die Route fehlt: die gelesenen) →
    `speichern` → `api.stil(mandant, kurzfassung, zwecke)`. `wurzel_stil` None → `stilprofil.wurzel()`; immer noch None
    → `StilErgebnis("", ["Die Ablage für Stilprofile ist nicht eingerichtet."], 0)` ohne Claude-Aufruf. Jeder andere
    Fehler → Hinweis, nie Ausnahme (außer `cw._Verloren`). Eine unlesbare Antwort wird einmal mit Korrekturtext
    nachgefragt (zählt als der eine Lese-Aufruf plus eine Korrektur, wie `marken_arbeiter`), dann aufgegeben.
    `antwort` z. B. „Stilprofil aus 2 Unterlagen erstellt: 4 Hooks, 18 Fakten, 9 Bilder.“
  - `MarkenApi.stil(self, mandant: str, stil: dict, zwecke: list[dict]) -> dict` → `POST /stil`;
    `MarkenApi.unterlagen_namen(self, mandant: str) -> list[str]` → `GET /unterlagen_namen?mandant=` (Route in Task 6).
  - Weiche in `_chat_mit_spur`: `nachricht == STILPROFIL_AUFTRAG` → `stil_erstellen`, dann
    `api.fertig(aid, {"antwort": erg.antwort or <Satz>, "hinweise": _hinweise(erg.hinweise)})`, return "fertig" –
    kein Marken-Vorschlag. `nachricht == UNTERLAGEN_AUFTRAG` → `stil_erstellen` zuerst, seine Hinweise vor die
    Hinweise des Marken-Laufs, dann weiter wie heute.

- [x] **Step 1: Write the failing tests** (Fake-API mit `medium`, `stil`, `fertig`, `vorschlag`; `fragen_strom` als
  Liste vorbereiteter Antworten; Zähler der Aufrufe): `test_stilprofil_auftrag_nur_profil_kein_vorschlag`,
  `test_unterlagen_auftrag_profil_dann_vorschlag`, `test_hoechstens_ein_lese_und_drei_bild_aufrufe` (20 Bilder →
  genau 1 + 3 Aufrufe), `test_ohne_ablage_kein_aufruf_und_hinweis`, `test_kaputte_unterlage_andere_gehen`,
  `test_unlesbare_antwort_marken_lauf_geht_weiter`, `test_zwecke_meldung_mit_dateinamen`,
  `test_konstanten_gleich_api` (vergleicht mit `api.marke.UNTERLAGEN_AUFTRAG`/`STILPROFIL_AUFTRAG`).
- [x] **Step 2: Run** `pytest workers/tests/test_stil_arbeiter.py tests/test_marken_arbeiter.py ...` → neue Tests FAIL.
- [x] **Step 3: Implement** `workers/stil_arbeiter.py`, Ergänzungen in `workers/marken_arbeiter.py`.
- [x] **Step 4: Run** → PASS, inklusive aller bestehenden Tests in `tests/test_marken_arbeiter.py`.
- [x] **Step 5: Commit** `feat(marketing): Stilprofil im Lese-Lauf des Marken-Assistenten`.

### Task 6: API – Arbeiter-Meldung und Pult-Routen

**Files:**
- Modify: `api/marke.py`
- Test: `tests/test_marke_stil_api.py` (neu), Ergänzung `tests/test_marke_unterlagen_api.py` für die erweiterte Liste

**Interfaces:**
- Consumes: SQL aus Task 1.
- Produces:
  - `STILPROFIL_AUFTRAG` (Wert siehe Global Constraints), `STIL_KEINE = "Hake zuerst bei mindestens einer Unterlage
    an, wofür sie Vorbild ist."`, `STIL_KOERPER_MAX = 64 * 1024`.
  - `POST /api/marke/arbeiter/stil` (arbeiter_router, `_bild_schluessel`) – Körper `{"mandant", "stil": object,
    "zwecke": [{"dateiname", "zwecke", "frage"}]}`, gekappt auf `STIL_KOERPER_MAX` (`_json_gekappt`), Dateinamen nach
    `unterlagen_ablage.NAME`, sonst 422 → `pult_marke_stil_melden` → `{"ok": true, "zwecke": n}`.
  - `GET /api/marke/arbeiter/unterlagen_namen?mandant=` (`_bild_schluessel`) → `{"namen": [dateiname]}` (für
    `vorhanden` in Task 5).
  - `GET /marke/unterlagen` (bestehend) liefert je Eintrag zusätzlich `zwecke`, `zwecke_von`, `frage` und oben
    `"stil": {"kurz": dict | None, "aktiv": bool, "veraltet": [anzeigename]}`; `veraltet` = Unterlagen mit Kästchen
    ohne Teil in `kurz.teile`; Teile entfernter Unterlagen werden aus `kurz` herausgefiltert.
  - `POST /marke/unterlagen/zwecke` `{"mandant", "id", "zwecke": [text], "von"}` → `pult_unterlage_zwecke`;
    unbekannte Werte oder avatar bei Nicht-Bild 422 mit dem Satz der DB; fremde/unbekannte Unterlage 404.
  - `POST /marke/stil/aktiv` `{"mandant", "aktiv": bool, "von"}` → `{"ok": true}`.
  - `POST /marke/stil/neu` `{"mandant", "von"}` → wählt bis 5 Unterlagen (zuerst mit Kästchen ohne Teil in
    `marken_spiegel.stil`, dann neueste mit Kästchen); keine → 422 `STIL_KEINE`; sonst
    `_unterlagen_geben(m, ids, STILPROFIL_AUFTRAG)` → `{"auftrag": id}`.

- [x] **Step 1: Write the failing tests** (Muster von `tests/test_marke_unterlagen_api.py`, DB über die vorhandenen
  Test-Ersetzungen von `_lesen`/`_schreiben`): `test_arbeiter_stil_ohne_schluessel_401`,
  `test_arbeiter_stil_zu_gross` (gleicher Status wie `arbeiter_spiegeln` bei zu großem Körper), `test_arbeiter_stil_falscher_dateiname_422`,
  `test_liste_mit_zwecken_und_stil`, `test_veraltet_ohne_entfernte`, `test_zwecke_unbekannt_422`,
  `test_zwecke_fremde_unterlage_404`, `test_stil_neu_ohne_kaestchen_422`, `test_stil_neu_waehlt_ohne_teil_zuerst`,
  `test_stil_aktiv_aus`.
- [x] **Step 2: Run** → FAIL. **Step 3: Implement** in `api/marke.py`. **Step 4: Run** → PASS, inklusive
  `tests/test_marke_unterlagen_api.py`, `tests/test_marke_api.py`.
- [x] **Step 5: Commit** `feat(marketing): Routen für Kästchen, Stilprofil und Schalter`.

### Task 7: Markenseite – Kästchen, Rückfrage, Stilprofil-Block

**Files:**
- Modify: `api/oberflaeche/marke_unterlagen.py` (+ ggf. die Liste in `api/oberflaeche/marke.py`, nur wenn der
  Unterlagen-Block dort gerendert wird)
- Test: Ergänzung `tests/test_oberflaeche_marke_unterlagen.py`

**Interfaces:**
- Consumes: Routen aus Task 6.
- Produces: Server-HTML nach dem Muster der vorhandenen Formulare (`_knopf`, `TEXTE` de/en, kein JavaScript-Zwang):
  - Je Unterlage eine Kästchenzeile (acht Kästchen, Avatar nur bei Bildern) mit „Speichern“ →
    Oberflächen-Route `POST {WEG}/zwecke` → `POST /marke/unterlagen/zwecke`, Rückweg mit Meldung `kaestchen`.
  - Liegt `frage` vor: Zeile „Der Assistent fragt: <frage>“ über den Kästchen, Hinweis „Hake an, was stimmt, und
    speichere.“; `zwecke_von == "assistent"` zeigt „vom Assistenten vorgeschlagen“.
  - Unter der Kästchenzeile die Kurzfassung des Teils in Worten (Folien-Merkmale als Text wie
    „heller Grund · Titel oben links · Logo unten rechts · Balken“, Ton-Beschreibung, „4 Hooks · 18 Fakten ·
    9 Bilder“, „Avatar-Bild“).
  - Block „Stilprofil“: „erstellt am <Datum>“ oder „noch kein Stilprofil“, Hinweis „veraltet: <Namen> – neu
    erstellen“, Schalter „Unterlagen als Stilvorlage für Videos“ (an/aus, `POST {WEG}/stil_aktiv`), Knopf
    „Stilprofil neu erstellen“ (`POST {WEG}/stil_neu`, Meldung `stil_neu`; 422 zeigt `STIL_KEINE`).
  - Neue Kennworte in `MELDUNGEN`: `kaestchen`, `stil_neu`, `stil_aktiv`.
  - Alle Texte escapen (`html.escape`), auch `frage` und Anzeigenamen.

- [x] **Step 1: Write the failing tests** – `test_kaestchen_je_unterlage_avatar_nur_bei_bild`,
  `test_frage_wird_gezeigt_und_escaped` (`<script>` in frage), `test_vorgeschlagen_vermerk`,
  `test_kurzfassung_in_worten`, `test_stilprofil_block_veraltet`, `test_schalter_aus_gezeigt`,
  `test_stil_neu_422_zeigt_satz`, `test_englische_texte_vollstaendig` (gleiche Schlüssel in de und en).
- [x] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS, inklusive aller bestehenden Tests der Datei.
- [x] **Step 5: Commit** `feat(marketing): Kästchen und Stilprofil auf der Markenseite`.

### Task 8: Gesamtlauf und Übergabe

**Files:**
- Modify: `docs/superpowers/plans/2026-12-10-unterlagen-stilvorlage-teil1.md` (Haken setzen, Ergebnis notieren)

- [x] **Step 1:** Ganze Marketing-Reihe laufen lassen:
  `...python.exe -m pytest spaces/marketing -p no:cacheprovider --basetemp=C:\Users\User\AppData\Local\Temp\pt-stil -q`
  (vom Arbeitsbaum-Wurzelordner), mit gesetztem `MARKETING_TEST_PG_BIN`. Erwartet: nur die bekannten Altfehler von
  master `ebef1a99` (vorher auf master gleich gemessen und gegenübergestellt), keine neuen.
- [x] **Step 2:** Abschluss-Review über den ganzen Zweig (Spec 3, 6.1–6.3 und Review Focus).
- [x] **Step 3:** Commit `docs(marketing): Plan Teil 1 abgehakt`, Push an `origin` (`cc/unterlagen-stil`).
  Nicht zusammenführen, keine Migration einspielen, nichts ausrollen, `MARKETING_STIL_ABLAGE` nirgends setzen – das
  sind eigene Freigaben von Felix.

## Danach (nicht Teil dieses Plans)

- Probelauf mit echtem Claude (Ja von Felix), Probe 113 auf der echten DB mit ROLLBACK, Einspielen, Zusammenführen,
  Ausrollen am PC (Marken-Arbeiter, Umgebung `MARKETING_STIL_ABLAGE`) und an der VM (API) – je eigenes Ja.
- Plan Teil 2 (Werkbank nutzt das Profil, Migration 114) auf dem Stand nach `cc/werkbank-selbstlauf`.
- Offen für später: Profil-Ordner beim Löschen einer Marke am PC mit entfernen.

## Ergebnis (10.12.2026)

- Alle 8 Aufgaben gebaut und einzeln geprüft; Abschlussprüfung über den ganzen Zweig mit einer Nachbesserungsrunde
  (Mindestlänge und Wortbezug für Wörtliches, Bild-Unterlagen im Lese-Aufruf, keine Plattennamen in Rückfrage und
  Ton, Stil-Hinweise hinten und höchstens zehn, begrenztes Bilder-Lesen, alte Teile bleiben bei fehlender Namensliste).
- Ganze Marketing-Reihe: Zweig 16 Fehler / 8074 bestanden, master `ebef1a99` 16 Fehler / 7892 bestanden – dieselben 16
  Altfehler (Sales-Claw-Vergleiche ohne `SALES_CLAW_DIR`, `test_cockpit_contract`, Postgres-Tests), keine neuen.
- Nicht gemacht (je eigenes Ja von Felix): Probelauf mit echtem Claude, Probe 113 mit ROLLBACK, Einspielen,
  Zusammenführen, Ausrollen, `MARKETING_STIL_ABLAGE` setzen.
- Für Teil 2 notiert: „Stilprofil neu erstellen“ setzt `gegeben_am`; Bild-Unterlagen unter 300 px werden nie Avatar;
  kein CSS für Kästchen/Stilprofil (huelle.py erst nach cc/werkbank-selbstlauf); Profil-Ordner beim Löschen einer Marke.
