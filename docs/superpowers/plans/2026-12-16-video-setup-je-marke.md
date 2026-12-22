# Video-Setup je Marke: Bauplan (Pakete A bis D)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Foliensatz, Figur, Stimme, Bild- und Code-Ordner werden Einstellungen der Marke in der Marketing-Datenbank, einstellbar auf der Markenseite, abholbar für Werkbank und Hermes-Weg.

**Architecture:** Migration 117 hält Setup, Figuren, gemeldete Auswahl und Figuren-Vorschläge. Eine neue API-Datei liefert Pult- und Arbeiter-Routen, ein neuer Abschnitt der Markenseite stellt ein. Am PC macht ein neues Modul aus Werk und geliefertem Setup die Werte für ein Video. Die Dateien, die Welle 1c gerade ändert, bleiben unberührt; ihr Anschluss ist Aufgabe 9 und wird jetzt nicht gebaut.

**Tech Stack:** Python 3, FastAPI, PostgreSQL (plpgsql), Pillow, pytest, `urllib` für HTTP. Keine neuen Pakete.

**Spec:** `docs/superpowers/specs/2026-12-16-video-setup-je-marke-design.md`. Abschnitt 16a geht dem Text davor vor.

## Global Constraints

- Arbeitsbaum `C:\Users\User\ClaudeWork\wt-video-setup-marke`, Zweig `cc/video-setup-marke`. Kein anderer Ordner, kein Zweigwechsel, kein Stash, kein Push, kein Merge.
- **Nie anfassen** (Welle 1c ändert sie): `spaces/marketing/api/werkbank.py`, `spaces/marketing/workers/werkbank_arbeiter.py`, `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1`, `spaces/marketing/tests/test_werkbank_api.py`, `spaces/marketing/workers/tests/test_werkbank_arbeiter.py`, `spaces/marketing/claw/tests/test_dienst_waechter.py`. Lesen und daraus importieren ist erlaubt.
- Kein echter Aufruf von ElevenLabs, Higgsfield oder einem Sprachmodell, auch nicht in Tests. HTTP nach außen läuft in Tests über eine übergebene Funktion `oeffnen`.
- Keine echte Datenbank. Datenbank-Tests laufen nur gegen den Wegwerf-Postgres aus `spaces/marketing/tests/hilfen/wegwerf_pg.py` (Umgebung `MARKETING_TEST_PG_BIN`). Kein Dienst wird gestartet oder neu gestartet.
- Öffentliches Repository: kein Markenname außer `vibemind`, `markeb`, `acme` als Testwerte, kein Personenname, kein Schlüssel, keine Stimmen-Kennung eines echten Kontos, kein Pfad eines echten Rechners. „Betreiber“ statt Name.
- Jede geänderte Funktion behält ihr heutiges Verhalten, wenn der neue Parameter fehlt. Ein Werk ohne Feld `setup` wird gebaut wie heute.
- Sprache von Code, Kommentaren und Sätzen der Oberfläche: wie die Nachbardateien (deutsche Bezeichner, Umlaute im Code als ae/oe/ue, in den Sätzen der Oberfläche echte Umlaute, Sätze deutsch und englisch).
- Tests: `python -m pytest <datei> -q --basetemp C:\Users\User\AppData\Local\Temp\vsm-pytest` aus dem Arbeitsbaum. Ein schwerer Lauf zur Zeit, nie zwei nebeneinander.
- Commits: nur `git add <pfad>`, Conventional Commits auf Deutsch, Ende `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Feste Werte: Kennung einer Figur und Name eines Ordners `^[a-z0-9_]{1,30}$`. Name einer Stimme `^[a-z0-9][a-z0-9_-]{0,31}$`. Stimme des Kontos `konto:<kennung>` mit Kennung `^[A-Za-z0-9]{8,64}$`. Name eines Skills `^[a-z0-9][a-z0-9_-]{0,39}$`, nie `standard` oder `erklaer`. Formate `erklaervideo`, `reel`, `podcast`. Foliensätze des Hauses `standard`, `erklaer`. Schild-Vorgabe `KI-Figur`. Figurbilder 640 × 640 PNG, Namen `zu`, `halb`, `offen`.

## Review Focus

1. Eine Marke hat eine Figur gewählt, deren Besitzer die Freigabe zurücknimmt oder die Figur löscht: Das Setup liefert `figur: null` und den Hinweis `figur_nicht_mehr_erlaubt`, kein Fehler, das Video läuft ohne Figur (Aufgabe 1, Aufgabe 6).
2. ElevenLabs antwortet nicht oder mit Unsinn: Die gemeldete Stimmenliste bleibt stehen, es wird nichts gemeldet und nichts geleert; der Schlüssel steht in keiner Logzeile und keinem Fehlertext (Aufgabe 7).
3. Die Vorschau-Adresse einer Stimme zeigt auf einen nicht erlaubten Rechner, leitet um, ist kein Ton oder ist größer als 2 MB: Antwort 404, nichts wird durchgereicht (Aufgabe 3).
4. Hochgeladenes Figurbild ist leer, kein Bild trotz Endung, nicht quadratisch, riesig oder trägt Aufnahmedaten: klare Ablehnung mit Satz, gespeicherte Datei ohne Aufnahmedaten (Aufgabe 3).
5. Im Setup steht ein Ordner-Name, den der Rechner nicht kennt, oder eine Szene nennt eine Datei aus einem nicht zugeteilten Ordner: nichts wird gelesen, die Szene meldet es wie heute eine fehlende Datei (Aufgabe 5).
6. Die API ist neuer als die Datenbank (117 fehlt): `fuer_arbeit` gibt `None`, die Markenseite zeigt den Abschnitt mit einem Satz „noch nicht eingerichtet“ statt eines Fehlers (Aufgabe 2, Aufgabe 4).

---

## Dateien

| Datei | Aufgabe | Zweck |
| --- | --- | --- |
| `spaces/marketing/db/117_video_setup.sql`, `db/verify_117.sql` | 1 | Tabellen, Funktionen, Figur `tux` |
| `spaces/marketing/tests/test_migration_117.py` | 1 | statisch und gegen Wegwerf-Postgres |
| `spaces/marketing/api/video_setup.py` | 2, 3 | Lesen, Speichern, Melden, Figuren, Hörprobe, Routen |
| `spaces/marketing/api/marke.py` | 2, 3b | am Dateiende die zwei Router des Video-Setups einhängen; beim Löschen einer Marke die Figur-Ordner entfernen. **Nicht** `api/server.py`: die Datei gehört einer anderen laufenden Arbeit (Claim `cc-messbarkeit`, Wächter `tests/test_migration_112.py::test_kein_video_py_server_py`), siehe Entwurf, Abschnitt 16a „Wo die Routen hängen“ |
| `spaces/marketing/tests/test_video_setup_api.py` | 2, 3 | API-Tests |
| `spaces/marketing/api/oberflaeche/marke_video.py` | 4 | Abschnitt „Video“ |
| `spaces/marketing/api/oberflaeche/marke.py`, `oberflaeche/__init__.py` | 4 | nur Einhängen |
| `spaces/marketing/tests/test_oberflaeche_marke_video.py` | 4 | Seiten-Tests |
| `spaces/marketing/claw/video_bild.py`, `video_code.py`, `video_texte.py`, `workers/video_rendern.py` | 5 | erlaubte Ordner durchreichen |
| `spaces/marketing/claw/video_foliensatz.py`, `claw/video_setup.py` | 6 | Werte einer Marke am PC |
| `spaces/marketing/claw/video_figuren.py`, `claw/video_slides.py` | 6 | Zwischenspeicher, Schild |
| `spaces/marketing/workers/konto_stimmen.py`, `claw/ton_dienst.py` | 7 | Stimmenliste des Kontos, Sprechen mit Konto-Stimme |
| Tests je Modul unter `spaces/marketing/claw/tests/` und `workers/tests/` | 5, 6, 7 | neue Dateien `test_video_setup.py`, `test_video_figuren.py`, `test_video_ordner_erlaubt.py`, `test_konto_stimmen.py` |
| `docs/operations/2026-12-16-video-setup-je-marke-ausrollen.md` | 8 | Ausroll-Liste, jeder Schritt mit eigenem Ja |

---

### Task 1: Migration 117

**Files:**
- Create: `spaces/marketing/db/117_video_setup.sql`, `spaces/marketing/db/verify_117.sql`
- Test: `spaces/marketing/tests/test_migration_117.py` (Aufbau wie `test_migration_116.py`: statischer Teil immer, Live-Teil nur mit `MARKETING_TEST_PG_BIN`; Kette wie dort, danach 116, dann 117 zweimal, dann `verify_117`)

**Interfaces (Produces, alle im Schema `marketing`):**
- Tabelle `video_figuren(kennung PK, name, besitzer NULL → mandanten(id), freigegeben bool, art 'mundbilder', quelle 'haus'|'ablage', schild, nennung, fassung, bilder 1|3, angelegt_am, angelegt_von)`. `besitzer` darf nur bei `quelle = 'haus'` leer sein.
- Tabelle `video_setup(mandant PK → mandanten(id), foliensatz NULL, figur NULL → video_figuren(kennung) ON DELETE SET NULL, ohne_figur bool, stimme NULL, bild_ordner text[], code_ordner text[], skills jsonb, geaendert_am, geaendert_von)`.
- Tabelle `video_gemeldet(art 'stimme'|'bild_ordner'|'code_ordner'|'foliensatz', kennung, name, angaben jsonb, gemeldet_am, PK (art, kennung))`.
- Tabelle `video_figur_vorschlaege(id uuid PK, mandant → mandanten(id), beschreibung, wozu, preis_hinweis, stand 'offen'|'verworfen'|'erledigt', angelegt_am, von)`.
- `video_setup_lesen(p_mandant text) RETURNS jsonb`: `{foliensatz, figur, ohne_figur, stimme, bild_ordner, code_ordner, skills, hinweise}`. `figur` ist `null` oder `{kennung, name, schild, nennung, quelle, fassung, bilder}`. Eine Marke ohne Zeile bekommt lauter Leerwerte. Eine gewählte Figur, die die Marke nicht mehr nutzen darf, kommt als `null` mit Hinweis `figur_nicht_mehr_erlaubt`. Die Vorgaben des Rechners löst die Datenbank nicht auf.
- `video_setup_speichern(p_mandant text, p_foliensatz text, p_figur text, p_ohne_figur boolean, p_stimme text, p_bild_ordner text[], p_code_ordner text[], p_von text) RETURNS jsonb` (Rückgabe wie `video_setup_lesen`). Lehnt ab mit Satz: unbekannte oder inaktive Marke; Foliensatz weder `standard`, `erklaer` noch als `foliensatz` gemeldet; Figur nicht nutzbar; Stimme weder Name noch gemeldete `konto:<kennung>`; Ordner-Name gegen das Muster oder mehr als 20 je Art; `p_von` leer.
- `video_setup_skill_setzen(p_mandant text, p_format text, p_skill text, p_von text) RETURNS jsonb`; `p_skill` NULL löscht den Eintrag.
- `video_gemeldet_setzen(p_art text, p_eintraege jsonb) RETURNS integer`: ersetzt alle Zeilen der Art in einem Zug. Eintrag `{kennung, name, angaben}`. Grenzen: 500 Stimmen, 50 je Ordner-Art, 100 Foliensätze. Stimme: `kennung` nach dem Kennungs-Muster, `angaben.probe` leer oder `https://…` bis 500 Zeichen. Ein ungültiger Eintrag lehnt die ganze Meldung ab.
- `video_figur_nutzbar(p_kennung text, p_mandant text) RETURNS boolean`: Besitzer, freigegeben oder ohne Besitzer.
- `video_figuren_fuer(p_mandant text) RETURNS jsonb`: `{eigene: [...], waehlbar: [...], vorschlaege: [...]}`; je eigener Figur `gewaehlt_von` (Zahl anderer Marken).
- `video_figur_anlegen(p_kennung text, p_name text, p_besitzer text, p_bilder smallint, p_fassung text, p_schild text, p_von text) RETURNS text` (Quelle `ablage`, höchstens 20 je Marke, vergebene Kennung lehnt ab).
- `video_figur_freigabe_setzen(p_kennung text, p_besitzer text, p_freigegeben boolean, p_von text) RETURNS integer` und `video_figur_loeschen(p_kennung text, p_besitzer text, p_von text) RETURNS integer` (nur der Besitzer; Löschen nur bei Quelle `ablage`; Rückgabe: Zahl der anderen Marken, die sie gewählt hatten).
- `video_figur_besitzer_setzen(p_kennung text, p_besitzer text, p_freigegeben boolean, p_von text) RETURNS boolean`: nur für Figuren der Quelle `haus`, für die Ausroll-Liste.
- `video_figur_vorschlag_anlegen(p_mandant text, p_beschreibung text, p_wozu text, p_preis_hinweis text, p_von text) RETURNS uuid` (höchstens 20 offene je Marke) und `video_figur_vorschlag_stand(p_id uuid, p_mandant text, p_stand text, p_von text) RETURNS boolean`.
- Spalte `figur text` an der Tabelle, in der je Clip Stimme und Engine stehen (in 099/115 nachsehen), und `video_clip_figur_setzen(<Schlüssel des Clips>, p_figur text) RETURNS boolean`. Vorhandene Funktionen bleiben unverändert.
- `pult_mandant_loeschen`: die letzte Fassung im Ordner `db/` wörtlich übernehmen (suchen, welche Migration sie zuletzt schreibt) und nur ergänzen: Setup der Marke löschen, Vorschläge löschen, Figuren der Quelle `ablage` löschen, Figuren der Quelle `haus` auf `besitzer = NULL, freigegeben = true` setzen. Ein statischer Test hält fest, dass der Rest wörtlich gleich blieb (so wie 110 es für 108 prüft).
- Startwert: Figur `tux`, Quelle `haus`, ohne Besitzer, freigegeben, 3 Bilder, Schild `KI-Figur`, Nennung `Tux von Larry Ewing`. Kein Markenname in der Datei.
- Kopf, Transaktion, `lock_timeout`, `REVOKE ALL … FROM PUBLIC` und Rechte wie 116. Zweimal einspielbar.

- [ ] **Step 1: Tests schreiben** (statisch: Kopf, Wiederholbarkeit, Rechte, kein Markenname, `pult_mandant_loeschen` wörtlich plus Ergänzung; live, je in eigener Transaktion mit ROLLBACK):
  - `test_leeres_setup`: Marke ohne Zeile → alle Felder leer, `hinweise == []`.
  - `test_speichern_und_lesen`: speichern mit `erklaer`, `tux`, `standard`, `{bilder_a}`, `{}` → lesen gibt dasselbe, `figur.kennung == "tux"`.
  - `test_fremde_figur_abgelehnt`: Figur von `markeb`, nicht freigegeben → `vibemind` darf sie nicht speichern; nach Freigabe ja.
  - `test_freigabe_zurueck`: `vibemind` hat die Figur von `markeb` gewählt, `markeb` nimmt die Freigabe zurück (Rückgabe 1) → lesen gibt `figur: null` und den Hinweis.
  - `test_figur_loeschen_leert_wahl`, `test_haus_figur_nicht_loeschbar`, `test_hoechstens_20_figuren`.
  - `test_konto_stimme_muss_gemeldet_sein`: `konto:AbCdEfGh1234` ohne Meldung abgelehnt, nach `video_gemeldet_setzen('stimme', …)` angenommen.
  - `test_gemeldet_ersetzt_und_begrenzt`: zweite Meldung ersetzt die erste; 501 Stimmen, `http://`-Probe und `kennung` mit Leerzeichen lehnen die ganze Meldung ab.
  - `test_foliensatz_haus_oder_gemeldet`, `test_ordner_muster_und_grenze`, `test_skill_setzen` (gültig, `standard` abgelehnt, unbekanntes Format abgelehnt, NULL löscht).
  - `test_vorschlag_anlegen_und_stand`, `test_marke_loeschen_raeumt_auf` (Setup weg, eigene Ablage-Figur weg, Haus-Figur ohne Besitzer und freigegeben).
  - `test_verify_117_gruen`.
- [ ] **Step 2: Lauf, erwartet rot** (`python -m pytest spaces/marketing/tests/test_migration_117.py -q --basetemp …`).
- [ ] **Step 3: `117_video_setup.sql` und `verify_117.sql` schreiben.**
- [ ] **Step 4: Lauf, erwartet grün.** Ohne `MARKETING_TEST_PG_BIN` laufen nur die statischen Tests; dann einen Postgres-`bin`-Ordner auf dem Rechner suchen und den Live-Teil wirklich laufen lassen. Geht das nicht, im Bericht wörtlich sagen, dass der Live-Teil nicht lief.
- [ ] **Step 5: Commit** `feat(marketing): Migration 117 Video-Setup je Marke`.

### Task 2: API, Lesen, Speichern, Melden

**Files:**
- Create: `spaces/marketing/api/video_setup.py`
- Modify: `spaces/marketing/api/marke.py` (am Dateiende: Import von `video_setup` und zwei `include_router` an `pult_router` und `arbeiter_router`). **Berichtigt 16.12.:** zuerst stand hier `api/server.py`; die Datei gehört einer anderen laufenden Arbeit und bleibt auf dem Stand von master.
- Test: `spaces/marketing/tests/test_video_setup_api.py` (Datenbank ersetzt wie in `test_video_api.py`)

**Interfaces:**
- Consumes: Funktionen aus Task 1; Schlüsselprüfung der Arbeiter und Marke aus dem Einlass so, wie `api/marke.py` und `api/werkbank.py` es tun (importieren, nicht kopieren).
- Produces:
  - `fuer_arbeit(mandant: str) -> dict | None`: Ergebnis von `video_setup_lesen`, `None` bei jedem Fehler oder fehlender 117. Wirft nie. (Für den späteren Anschluss in `arbeit()`.)
  - `lesen(mandant: str) -> dict`: `{"setup": …, "figuren": …, "auswahl": {"stimmen": [...], "bild_ordner": [...], "code_ordner": [...], "foliensaetze": [...]}, "eingerichtet": bool}`. `eingerichtet` ist `False`, wenn 117 fehlt; dann sind die übrigen Felder leer.
  - `speichern(mandant: str, werte: dict, von: str) -> dict`: Sätze der Datenbank werden zu `HTTPException(422, satz)`.
  - `pult_router = APIRouter(prefix="/api/pult/video-setup")`: `GET /{mandant}`, `POST /{mandant}`.
  - **Berichtigt 16.12. (Pfade):** Die Arbeiter-Routen liegen unter `/api/marke/arbeiter/video-setup/…`, weil sie an `marke.arbeiter_router` hängen: `konto-stimmen`, `ordner`, `foliensaetze`, `figur-vorschlag`, `figuren/{kennung}/{bild}`, `marke/{mandant}` (statt `GET /video-setup/{mandant}`), `marke/{mandant}/skill`. Die Pult-Routen bleiben unter `/api/pult/video-setup/…`. Wo dieser Plan weiter unten noch die alten Pfade nennt, gelten diese. Je Arbeiter-Route ein Test ohne und mit falschem Schlüssel, dazu ein Test über alle Routen unter `/api/marke/arbeiter/`.
  - Ursprünglich: `arbeiter_router = APIRouter(prefix="/api/werkbank/arbeiter")`: `POST /konto-stimmen` (`{"stimmen": [{kennung, name, art, sprache, probe}]}`), `POST /ordner` (`{"bild": [...], "code": [...]}`), `POST /foliensaetze` (`{"saetze": [{name, format, fuehrt_zu}]}`), `GET /video-setup/{mandant}`, `POST /figur-vorschlag` (`{mandant, beschreibung, wozu, preis_hinweis}`), `POST /video-setup/{mandant}/skill` (`{format, skill}`).

- [ ] **Step 1: Tests schreiben:** `test_arbeiter_ohne_schluessel_401`; `test_konto_stimmen_melden_ruft_gemeldet_setzen` (Angaben `art`, `sprache`, `probe` landen in `angaben`); `test_ordner_melden_filtert_nach_muster` (Name `Bilder A` fällt weg, `bilder_a` bleibt); `test_setup_ohne_werk` (`GET /video-setup/vibemind`); `test_speichern_422_mit_satz_der_datenbank`; `test_fuer_arbeit_none_ohne_117` (Datenbank wirft „function … does not exist“ → `None`); `test_lesen_nicht_eingerichtet`; `test_vorschlag_anlegen`; `test_skill_setzen`.
- [ ] **Step 2: rot.** **Step 3: bauen.** **Step 4: grün**, dazu `python -m pytest spaces/marketing/tests/test_video_api.py -q` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): API Video-Setup je Marke, Lesen, Speichern, Melden`.

### Task 3: API, Figuren hochladen und Hörprobe durchreichen

**Files:**
- Modify: `spaces/marketing/api/video_setup.py`
- Test: `spaces/marketing/tests/test_video_setup_api.py`

**Interfaces (Produces):**
- `FIGUR_BYTES_MAX = 4 * 1024 * 1024`, `FIGUR_KANTE_MAX = 4096`, `FIGUR_KANTE = 640`.
- `figur_bild_pruefen(roh: bytes) -> bytes`: PNG oder JPG nach Inhalt (Pillow, wie `marke._logo_pruefen`), quadratisch mit höchstens 2 % Abweichung, Kante ≤ 4096; gibt ein neu geschriebenes PNG 640 × 640 ohne Aufnahmedaten zurück. Sonst `HTTPException(422, satz)`.
- `figur_anlegen(mandant: str, name: str, bilder: list[bytes], von: str) -> dict`: 1 oder 3 Bilder (Reihenfolge `zu`, `halb`, `offen`; bei einem Bild alle drei Dateien gleich). Kennung aus dem Namen (klein, nur erlaubte Zeichen, bei Belegung `_2`, `_3`). Ablage `medienablage.wurzel() / "_figuren" / <kennung> / <zu|halb|offen>.png`, atomar geschrieben. `fassung` = SHA-256 über die drei Dateien in dieser Reihenfolge. Scheitert die Datenbank, werden die Dateien wieder entfernt.
- `figur_freigabe(mandant, kennung, freigegeben, von) -> int`, `figur_loeschen(mandant, kennung, von) -> int` (entfernt auch den Ordner), `vorschlag_stand(mandant, vid, stand, von) -> bool`.
- Arbeiter-Route `GET /figuren/{kennung}/{bild}`: PNG einer Figur der Quelle `ablage`, `bild` nur `zu|halb|offen`, sonst 404.
- `STIMMPROBE_MAX = 2 * 1024 * 1024`; `stimmprobe_hosts() -> frozenset[str]` aus `MARKETING_STIMMPROBE_HOSTS` (Komma-Liste), Vorgabe `{"storage.googleapis.com"}`.
- `stimmprobe_holen(kennung: str, oeffnen=None) -> tuple[bytes, str]`: Adresse nur aus `video_gemeldet` (`angaben.probe`), nur `https`, Rechner in der erlaubten Liste, keine Umleitung folgen, Zeitlimit 10 s, Inhaltstyp beginnt mit `audio/`, höchstens `STIMMPROBE_MAX`. Jede Abweichung: `HTTPException(404)`.

- [ ] **Step 1: Tests schreiben:** `test_figur_drei_bilder` (Dateien da, 640 × 640, Fassung 64 Hex-Zeichen); `test_figur_ein_bild_dreimal`; `test_figur_leer_422`, `test_figur_kein_bild_422` (Text mit Endung `.png`), `test_figur_nicht_quadratisch_422`, `test_figur_zu_gross_422`; `test_figur_ohne_aufnahmedaten` (JPG mit EXIF hinein, PNG ohne heraus); `test_figur_db_fehler_raeumt_dateien`; `test_figur_bild_route_nur_ablage` (`tux` → 404, `../x` → 404); `test_probe_durchgereicht` (nachgebautes `oeffnen` liefert `audio/mpeg`); `test_probe_fremder_rechner_404`, `test_probe_http_404`, `test_probe_umleitung_404`, `test_probe_kein_ton_404`, `test_probe_zu_gross_404`, `test_probe_unbekannte_kennung_404` (in allen 404-Fällen außer „kein Ton“ und „zu groß“ wurde `oeffnen` nie gerufen).
- [ ] **Step 2: rot. Step 3: bauen. Step 4: grün.**
- [ ] **Step 5: Commit** `feat(marketing): Figuren hochladen und Hoerprobe der Stimmen durchreichen`.

### Task 4: Markenseite, Abschnitt „Video“

**Files:**
- Create: `spaces/marketing/api/oberflaeche/marke_video.py`
- Modify: `spaces/marketing/api/oberflaeche/marke.py` (Abschnitt unter „Unterlagen“ einhängen), `spaces/marketing/api/oberflaeche/__init__.py` (Routen eintragen, wie `marke_unterlagen` es tut)
- Test: `spaces/marketing/tests/test_oberflaeche_marke_video.py`

**Interfaces:**
- Consumes: `video_setup.lesen`, `speichern`, `figur_anlegen`, `figur_freigabe`, `figur_loeschen`, `vorschlag_stand`, `stimmprobe_holen`.
- Produces: `ANKER = "video"`; `abschnitt(…) -> str` mit derselben Parameterform wie der Abschnitt in `marke_unterlagen.py`; Routen `POST /oberflaeche/marke/video`, `POST /oberflaeche/marke/video/figur` (multipart, Feld `name`, Dateien `zu`, `halb`, `offen`; nur `zu` gefüllt heißt ein Bild), `POST /oberflaeche/marke/video/figur/freigabe`, `POST /oberflaeche/marke/video/figur/loeschen`, `POST /oberflaeche/marke/video/vorschlag`, `GET /oberflaeche/marke/video/stimmprobe/{kennung}` (Antwort mit `Cache-Control: private, max-age=86400`).
- Kein Skript, die Regel `media-src 'self'` bleibt. Formulare mit dem CSRF-Feld der Nachbarformulare. Die Marke kommt aus dem Einlass, das Formular trägt sie nur zur Gegenprobe. Multipart so lesen, wie `marke.py` es für sein vorhandenes Upload-Formular tut.
- Aufbau: Foliensatz (Auswahlliste: „wie der Rechner es vorgibt“, Schlicht, Erklär-Rahmen mit Figur, danach gemeldete Skills mit Format; an einem Skill der Satz, dass die Werkbank dafür die Vorgabe des Rechners nimmt). Figur (Auswahlliste: Vorgabe, keine, eigene, wählbare mit „freigegeben von <Kennung der Marke>“). Stimme (Radioknöpfe: „wie im Markenprofil“, dann jede gemeldete Stimme mit Name, Art, Sprache und `<audio controls preload="none">` auf die Stimmprobe-Route; ohne Probe der Satz „keine Hörprobe“; mehr als 12 Stimmen in einem `<details>`). Bilder aus und Code aus (Kästchen je gemeldetem Namen). Darunter „Figuren dieser Marke“: je Figur Name, Schild, Freigabe-Schalter mit „von n anderen Marken gewählt“, Löschen mit Bestätigungs-Kästchen; Formular „Neue Figur hochladen“; offene Vorschläge des Agenten mit Beschreibung, Zweck, Preis-Hinweis und Knopf „Verwerfen“.
- Leere Zustände, je ein Satz: nichts gemeldet („Der Rechner hat noch keine Stimmen gemeldet.“, ebenso Ordner); 117 fehlt („Das Video-Setup ist auf diesem Stand noch nicht eingerichtet.“, dann kein Formular); Hinweis `figur_nicht_mehr_erlaubt` („Die gewählte Figur ist nicht mehr freigegeben. Videos laufen ohne Figur, bis eine andere gewählt ist.“).

- [ ] **Step 1: Tests schreiben:** `test_abschnitt_zeigt_gewaehlte_werte`; `test_stimme_mit_hoerprobe_und_ohne`; `test_viele_stimmen_in_details` (13 Stimmen); `test_nicht_eingerichtet_ohne_formular`; `test_nichts_gemeldet_saetze`; `test_hinweis_figur_nicht_mehr_erlaubt`; `test_speichern_ohne_csrf_abgelehnt`; `test_speichern_ruft_speichern_mit_marke_des_einlasses` (Formular nennt `markeb`, Einlass `vibemind` → abgelehnt); `test_upload_drei_dateien`; `test_freigabe_zeigt_zahl`; `test_vorschlag_verwerfen`; `test_stimmprobe_route_reicht_durch`; `test_kein_skript_und_keine_fremde_adresse` (im HTML kein `<script`, kein `http` außerhalb von Texten, kein `storage.googleapis.com`); `test_englisch`.
- [ ] **Step 2: rot. Step 3: bauen. Step 4: grün**, dazu die vorhandenen Tests der Markenseite (`python -m pytest spaces/marketing/tests -q -k "oberflaeche_marke"`) unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Markenseite Abschnitt Video mit Stimme, Foliensatz, Figur, Ordnern`.

### Task 5: Erlaubte Ordner in den Lesestellen

**Files:**
- Modify: `spaces/marketing/claw/video_bild.py`, `spaces/marketing/claw/video_code.py`, `spaces/marketing/claw/video_texte.py`, `spaces/marketing/workers/video_rendern.py`
- Test: `spaces/marketing/claw/tests/test_video_ordner_erlaubt.py`

**Interfaces (Produces):**
- In `video_bild` und `video_code`: `wurzeln(erlaubt: frozenset[str] | None = None) -> dict`, und derselbe Parameter `erlaubt` an `erlaubt()`, `liste()`, `finden()`, `aufloesen()`. `None` heißt wie heute alle Ordner; eine Menge heißt nur diese Namen, die leere Menge keinen.
- `namen() -> list[str]` in beiden Modulen: sortierte Namen der Umgebung, die dem Ordner-Muster genügen (zum Melden). Ein Name gegen das Muster fällt weg, einmal je Prozess eine Warnzeile ohne Pfad.
- `video_texte`: die Funktionen um Zeile 513 bis 527 nehmen `bild_ordner` und `code_ordner` (je `frozenset[str] | None = None`) und reichen sie weiter. `video_rendern`: die Stelle um Zeile 186 nimmt `bild_ordner` auf dem Weg, auf dem sie heute `erklaer` bekommt.

- [ ] **Step 1: Tests schreiben:** `test_ohne_parameter_wie_heute`; `test_nur_erlaubte_ordner` (zwei Wurzeln, eine erlaubt: `liste` zeigt nur deren Bilder, `finden` auf eine Datei der anderen gibt nichts); `test_leere_menge_nichts`; `test_unbekannter_name_zaehlt_nicht`; `test_pfad_mit_punktpunkt_nichts`; `test_namen_nur_nach_muster`; `test_texte_bieten_nur_erlaubte_bilder_an`; `test_rendern_findet_kein_bild_aus_fremdem_ordner`.
- [ ] **Step 2: rot. Step 3: bauen. Step 4: grün**, dazu die vorhandenen Tests zu `video_bild`, `video_code`, `video_texte`, `video_rendern` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Bild- und Code-Ordner je Video einschraenkbar`.

### Task 6: Werte einer Marke am PC, Figuren-Zwischenspeicher, Schild

**Files:**
- Create: `spaces/marketing/claw/video_foliensatz.py`, `spaces/marketing/claw/video_setup.py`, `spaces/marketing/claw/video_figuren.py`
- Modify: `spaces/marketing/claw/video_slides.py` (`figur_dateien`, `_erklaer_rahmen`)
- Test: `spaces/marketing/claw/tests/test_video_setup.py`, `spaces/marketing/claw/tests/test_video_figuren.py`

**Interfaces (Produces):**
- `video_foliensatz.HAUS = ("standard", "erklaer")`; `art(name: str | None) -> str` gibt `"vorgabe"`, `"haus"` oder `"skill"`; `rahmen_an(name: str | None, vorgabe: bool) -> bool` (`erklaer` ja, `standard` nein, sonst die Vorgabe).
- `video_setup.Werte` (eingefrorene Datenklasse): `foliensatz: str`, `foliensatz_art: str`, `rahmen: bool`, `figur: str | None`, `figur_name: str`, `schild: str`, `nennung: str`, `figur_fassung: str`, `figur_quelle: str`, `stimme: str | None`, `bild_ordner: frozenset[str] | None`, `code_ordner: frozenset[str] | None`, `skills: dict`, `hinweise: tuple[str, ...]`.
- `video_setup.werte(werk: dict, umgebung: Mapping[str, str] | None = None) -> Werte`. Ohne `werk["setup"]`: genau das heutige Verhalten (`rahmen` aus `eingabe.stil == "erklaer"` oder `WERKBANK_ERKLAER == "1"`; `figur` aus `eingabe.figur`, sonst `WERKBANK_FIGUR`, sonst `tux`; `schild = "KI-Figur"`; beide Ordner `None`; `stimme = None`). Mit Setup: `rahmen` = `eingabe.stil == "erklaer"` oder `rahmen_an(foliensatz, Vorgabe)`; Figur: `ohne_figur` → `None`; sonst die Figur des Setups; ist keine gewählt, die Vorgabe des Rechners. `eingabe.figur` gilt nur, wenn sie der Figur des Setups gleicht oder `tux` ist und das Setup keine Figur ausschließt. Ordner: die Mengen aus dem Setup (leer heißt keine).
- `video_setup.stimme_fuer(werk: dict, szene: dict, namen: frozenset[str] | None, konto: frozenset[str] | None) -> tuple[str, bool]`: Reihenfolge Szene, Werk, Setup, Markenprofil, `standard`. Rückgabe `(stimme, wartet)`. `konto:<kennung>` ist bekannt, wenn die Kennung in `konto` steht; `konto is None` heißt nicht feststellbar, dann wartet sie. Für gewählte Namen und die Markenstimme dieselben Regeln wie `werkbank_arbeiter.stimme_bestimmen` heute (dort nachlesen, nicht ändern).
- `video_setup.holen(api: str, schluessel: str, mandant: str, oeffnen=None) -> dict | None`, `foliensaetze_melden(api, schluessel, saetze: list[dict], oeffnen=None) -> bool`, `ordner_melden(api, schluessel, bild: list[str], code: list[str], oeffnen=None) -> bool`, `konto_stimmen_melden(api, schluessel, stimmen: list[dict], oeffnen=None) -> bool`, `figur_vorschlagen(api, schluessel, mandant, beschreibung, wozu, preis_hinweis, oeffnen=None) -> bool`. Kopf und Form wie der vorhandene Arbeiter-Zugriff auf die API. Kein Aufruf wirft; Fehler geben `None` oder `False`.
- `video_figuren.ablage() -> Path` (`WERKBANK_FIGUREN_ABLAGE`, sonst `<MARKETING_STIL_ABLAGE>/_figuren`, sonst ein Ordner im Temp-Verzeichnis); `dateien(kennung: str, fassung: str, holen) -> dict[str, Path]`: liegt `<ablage>/<kennung>/<fassung>/` mit drei PNG vor, diese; sonst je Bild `holen(kennung, bild) -> bytes` rufen, prüfen (PNG-Signatur, höchstens 4 MB), atomar ablegen, ältere Fassungen derselben Kennung entfernen. Fehlt danach ein Bild: leeres Verzeichnis.
- `video_slides.figur_dateien(figur, ablage: Path | None = None)`: erst das Repository wie heute, dann `<ablage>/<figur>/*/` (die eine vorhandene Fassung). `_erklaer_rahmen`: das Schild kommt aus `erklaer.get("schild", "KI-Figur")`; ein leeres Schild lässt den Zusatz „· …“ ganz weg; der Text wird wie der Name maskiert.

- [ ] **Step 1: Tests schreiben:** `test_ohne_setup_wie_heute` (vier Fälle der Umgebung); `test_foliensatz_erklaer_standard_skill_vorgabe`; `test_auftrag_schaltet_rahmen_ein`; `test_ohne_figur`; `test_figur_des_setups`; `test_auftrag_figur_nur_wenn_erlaubt` (`eingabe.figur = "fremd"` → Figur des Setups); `test_figur_null_mit_hinweis` (Setup `figur: null`, Hinweis da → Vorgabe des Rechners nur, wenn sie `tux` ist, sonst keine); `test_ordner_mengen`; `test_stimme_reihenfolge` (fünf Stufen); `test_konto_stimme_unbekannt_wartet`; `test_konto_nicht_feststellbar_wartet`; `test_holen_fehler_none` und je Meldefunktion ein Test mit nachgebautem `oeffnen` (Adresse, Kopf, Rumpf); `test_figuren_holt_und_legt_ab`; `test_figuren_zweiter_aufruf_holt_nicht`; `test_figuren_neue_fassung_raeumt_alte`; `test_figuren_kein_png_leer`; `test_slides_findet_figur_in_ablage`; `test_schild_eigen`, `test_schild_leer_kein_zusatz`, `test_schild_maskiert` (`<b>`).
- [ ] **Step 2: rot. Step 3: bauen. Step 4: grün**, dazu die vorhandenen Tests zu `video_slides` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Werte einer Marke am PC, Figuren-Zwischenspeicher, Schild je Figur`.

### Task 7: Stimmenliste des Kontos und Sprechen mit einer Konto-Stimme

**Files:**
- Create: `spaces/marketing/workers/konto_stimmen.py`
- Modify: `spaces/marketing/claw/ton_dienst.py` (`elevenlabs_stimme`)
- Test: `spaces/marketing/workers/tests/test_konto_stimmen.py`, ein Fall in `spaces/marketing/claw/tests/test_ton_dienst.py`

**Interfaces (Produces):**
- `konto_stimmen.ADRESSE = "https://api.elevenlabs.io/v2/voices"`, `SEITE = 100`, `HOECHSTENS = 500`, `ZEIT_S = 20`.
- `class KontoFehler(Exception)`: Text nur Art des Fehlers oder HTTP-Status, nie Adresse mit Schlüssel, nie der Schlüssel.
- `liste(oeffnen=None, schluessel: str | None = None) -> list[dict]`: seitenweise `GET` mit `page_size` und `next_page_token`, Kopf `xi-api-key`; folgt `has_more`, höchstens 10 Seiten. Je Stimme `{"kennung": voice_id, "name": name[:60], "art": category, "sprache": labels.language oder erste verified_languages[].language oder "", "probe": preview_url oder ""}`. Einträge ohne gültige Kennung fallen weg, doppelte Kennungen einmal. Der Schlüssel kommt aus dem Parameter, sonst aus der Umgebung über denselben Weg wie `video_stimme._schluessel_laden`. Kein Schlüssel, HTTP-Fehler, kein JSON, `voices` keine Liste: `KontoFehler`.
- `kennungen(stimmen: list[dict]) -> frozenset[str]`.
- `ton_dienst.elevenlabs_stimme("konto:<kennung>")` gibt die Kennung zurück, wenn sie dem Muster genügt; sonst der heutige Fehler. Namen wie heute.

- [ ] **Step 1: Tests schreiben** (nachgebautes `oeffnen`, das Adresse und Kopf aufzeichnet): `test_zwei_seiten` (erste Antwort `has_more: true` mit Token, zweite ohne; 3 Stimmen); `test_probe_fehlt_leer`; `test_ohne_kennung_faellt_weg`; `test_doppelte_einmal`; `test_hoechstens_500`; `test_hoechstens_10_seiten`; `test_kein_schluessel_fehler`; `test_http_401_fehler_ohne_schluessel_im_text` (Schlüssel `geheim-123` steht weder im Fehlertext noch in `caplog`); `test_kein_json_fehler`; `test_kennungen`; in `test_ton_dienst.py`: `test_konto_stimme_direkt`, `test_konto_stimme_ungueltig_fehler`.
- [ ] **Step 2: rot. Step 3: bauen. Step 4: grün**, dazu `python -m pytest spaces/marketing/claw/tests/test_ton_dienst.py spaces/marketing/workers/tests/test_video_stimme.py -q` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Stimmenliste des ElevenLabs-Kontos lesen, Konto-Stimme sprechen`.

### Task 8: Ausroll-Liste und Gesamtlauf

**Files:**
- Create: `docs/operations/2026-12-16-video-setup-je-marke-ausrollen.md` (Form wie `docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`, falls vorhanden)

- [ ] **Step 1:** Liste schreiben. Jeder Schritt mit eigenem Ja und Rückweg: (1) Probe von 117 und `verify_117` auf der echten Datenbank in einer Transaktion mit ROLLBACK; (2) 117 einspielen; (3) API auf den neuen Stand, Neustart; (4) Besitzer der heutigen Figur und Ordner der laufenden Reihen eintragen (welche Marken, an den Werken der letzten Wochen prüfen; die Namen stehen nicht im Repository); (5) Markenseite im Bild prüfen. Vermerk: Solange Aufgabe 9 fehlt, meldet niemand Stimmen und Ordner, und kein Video ändert sich.
- [ ] **Step 2: Gesamtlauf**, nacheinander: `python -m pytest spaces/marketing/tests -q --basetemp …`, dann `spaces/marketing/claw/tests`, dann `spaces/marketing/workers/tests`. Zahlen festhalten; rote Tests, die es auf `origin/master` auch gibt, als vorbestehend belegen (derselbe Test auf dem Stand vor Task 1).
- [ ] **Step 3: Commit** `docs(marketing): Ausroll-Liste Video-Setup je Marke`.

### Task 9: Anschluss an Arbeiter und `/arbeit` (NICHT in diesem Bau)

Erst wenn Welle 1c auf master liegt und dieser Zweig darauf nachgezogen ist. Dann:

- `api/werkbank.py`, `arbeit()`: je Werk `setup = video_setup.fuer_arbeit(mandant)` anhängen, wenn nicht `None`.
- `workers/werkbank_arbeiter.py`: `erklaer_an` und `erklaer_rahmen` nehmen `video_setup.werte(werk)` (Rahmen, Figur, Name, Schild); `stimme_bestimmen` ruft `video_setup.stimme_fuer`; die Lesestellen bekommen `bild_ordner` und `code_ordner`; je Durchlauf einmal `konto_stimmen.liste()` lesen und melden (bei `KontoFehler` nichts melden), dazu `ordner_melden`; Figuren der Quelle `ablage` vor dem Bauen über `video_figuren.dateien` holen; je Clip die Figur melden.
- Startskript: nur ein Kommentar, dass Rahmen, Figur, Stimme und Ordner je Marke seit 117 an der Marke stehen und die Einträge Vorgabe des Rechners sind.
- Eigene Tests neben den vorhandenen, eigener Abschnitt in der Ausroll-Liste (Arbeiter neu starten, erster Abruf der Stimmenliste ist ein echter Aufruf bei ElevenLabs und braucht das Ja des Betreibers).
