# Kampagnenplan Stufe 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Kampagne ist ausgeschrieben (Kernbotschaft, Anlass, Kanäle, Wunsch), der Agent legt sie an und plant sie, der Mensch sagt einmal Ja; dazu Schritte für Sales und Zahlen zur Zielgruppe aus der Pipeline.

**Architecture:** Bestehende Tabellen `marketing.kampagnen` und `marketing.kampagnen_plan` werden erweitert (Migration 103); alle Regeln zu Ständen liegen in DB-Funktionen. Die Marketing-API reicht sie über Pult- und Agent-Routen durch, die Agent-Werkzeuge rufen die Agent-Routen, die Oberfläche bekommt eine eigene Seite je Kampagne und den Bereich „Wartet auf dich“.

**Tech Stack:** Python 3, FastAPI, serverseitiges HTML ohne Framework, Postgres (plpgsql), pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-kampagnenplan-stufe-1-design.md` (verbindlich; bei Widerspruch gilt der Entwurf, den Widerspruch melden).

## Global Constraints

- Arbeitsort ist nur der Worktree `C:\Users\User\ClaudeWork\wt-mk-kampagnenplan`, Zweig `cc/mk-kampagnenplan`. Kein Wechsel des Zweigs, kein Stash, kein Reset, kein Push, kein Merge. Den Ordner `C:\Users\User\Desktop\Vibemind_V1` nicht anfassen.
- Git über PowerShell, immer `git -C <worktree>`; nur eigene Dateien einzeln stagen (`git add <pfad>`), nie `git add -A`, nie `git commit -a`. Conventional Commits, letzte Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Tests: `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe -m pytest <pfad> -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\mk-kp-pytest` aus dem Worktree-Wurzelordner. Nie `--env-file`, nie eine `.env` laden, nie eine echte Datenbank, nie ein echter Dienst.
- Kein Modell- und kein Agentenaufruf, keine Bestellung, `MARKETING_BESTELLEN` nicht anfassen.
- Öffentliches Repo: in Code, Tests, SQL und Commits keine echten Namen (auch kein Vorname), Firmen, Marken, Adressen, Rechnernamen, Schlüssel. Erfundene Daten: Mandant `probe_103`, Firma `beispiel`, Kampagne „Winteraktion“.
- Am PC `127.0.0.1` statt `localhost`.
- Geteilte Dateien (`api/oberflaeche/__init__.py`, `huelle.py`, `daten.py`, `api/plan.py`, `claw/werkzeuge.py`, `claw/server.py`, `claw/shim/marketing-mcp.json`, `tests/test_oberflaeche.py`): nur kleine, anfügende Änderungen an der im Schritt genannten Stelle. Nichts umsortieren, nichts neu formatieren, keine fremden Zeilen anfassen.
- Jeder neue Text der Oberfläche steht in Deutsch und Englisch im `TEXTE` des Moduls. Sprache der Texte: einfach, „du“, keine Fachwörter. Bezeichner im Code deutsch wie im Bestand.
- Postgres am eigenen Rechner: nur der eigene Datenordner unter `--basetemp`, nur 127.0.0.1, freier Port zur Laufzeit; gestoppt nur mit `pg_ctl -D <eigener Ordner> stop`, nie über Prozessnamen. Der Dienst auf Port 5432 gehört nicht dazu.
- Arten: `newsletter, post, podcast, video, aktion, sales, sonstiges`. Stände einer Kampagne: `in_planung, vorschlag, geplant, laeuft, abgeschlossen, abgesagt`. Stufen: `new, researched, qualified, contacted, replied, meeting, won, lost`. Längen: Kernbotschaft 500, Anlass 300, Wunsch 1000, Name 120, Ziel 2000, Kanäle höchstens 7.

## Review Focus

1. **Zweiter Klick auf „Kampagne bestätigen“** (doppelt abgeschickt): keine Fehlerseite, kein doppeltes Zählen; der zweite Aufruf meldet 0 bestätigte Beiträge und der Stand bleibt. Test in Task 1 (`verify_103`) und Task 6.
2. **Altbestand:** eine Kampagne von vor der Migration (leere Kernbotschaft, `filter` `{}` oder mit fremden Schlüsseln wie `{"beziehung": "kunde"}`, Zielgruppe `sales`): Seite zeigt „noch nicht ausgeschrieben“, zählt alle Stufen, Ändern verwirft die fremden Schlüssel nicht stillschweigend beim bloßen Speichern anderer Felder. Test in Task 3 und 6.
3. **Der Agent gibt Listen als Text** (`kanaele="newsletter, video"`, `stufen="contacted,replied"`) statt als Liste: Werkzeuge nehmen beides an. Test in Task 4.
4. **Der Agent kommt zu spät:** `kampagne_ausschreiben` oder `kampagne_geplant`, nachdem ein Mensch schon entschieden hat: 409 mit einem Satz, das Werkzeug liefert `ok: False` mit dem Satz, nichts wird überschrieben. Test in Task 1, 3 und 4.
5. **Zahlen aus Sales nicht lesbar** (Firma ohne Laden, Datenbank weg) oder **fremde bzw. kaputte Kennung** in der Adresse: Die Kampagnenseite bleibt mit einem Satz stehen bzw. antwortet 404, nie 500. Test in Task 6.

---

### Task 1: Migration 103 mit Probe an einem Wegwerf-Postgres

**Files:**
- Create: `spaces/marketing/db/103_kampagne_ausgeschrieben.sql`, `spaces/marketing/db/verify_103.sql`
- Create: `spaces/marketing/tests/hilfen/__init__.py`, `spaces/marketing/tests/hilfen/wegwerf_pg.py`, `spaces/marketing/tests/hilfen/unterbau_103.sql`
- Test: `spaces/marketing/tests/test_migration_103.py`
- Lesen: `db/071_kampagnen_plan.sql`, `db/095_kampagnen.sql`, `db/verify_095.sql`, `scripts/migration_probe.py` (`zusammensetzen`), `tests/test_migration_101.py` (Bauart der statischen Prüfung)

**Interfaces:**
- Produces (SQL, genau diese Signaturen):
  - `marketing.kampagne_vorschlagen(p_mandant text, p_name text, p_ziel text, p_zielgruppe text, p_filter jsonb, p_von date, p_bis date, p_kernbotschaft text, p_anlass text, p_kanaele text[], p_wunsch text, p_wer text) RETURNS uuid`
  - `marketing.kampagne_planung_fertig(p_id uuid) RETURNS text`
  - `marketing.kampagne_aendern(p_id uuid, p_name text, p_ziel text, p_kernbotschaft text, p_anlass text, p_kanaele text[], p_zielgruppe text, p_filter jsonb, p_von date, p_bis date, p_nur_offen boolean) RETURNS text`
  - `marketing.kampagne_entscheiden(p_id uuid, p_wahl text, p_wunsch text) RETURNS jsonb` mit `{"status","bestaetigt","abgesagt"}`
  - Spalten `kampagnen.kernbotschaft, anlass, kanaele, wunsch`; Checks `kampagnen_status_chk`, `kampagnen_plan_art_chk`
  - Feste Ablehnungssätze (die API erkennt den Stand-Konflikt am Anfang „Kampagne ist “): `Kampagne ist nicht in Planung`, `Kampagne ist abgeschlossen oder abgesagt`, `Kampagne unbekannt`, `Wahl unbekannt`, `Kanal unbekannt`, `Stufe unbekannt`, `Art der Kontakte unbekannt`, `Zeitraum schliesst Beitraege aus`, `Kernbotschaft zu lang`, `Anlass zu lang`, `Wunsch zu lang`.
- Produces (Python): `tests/hilfen/wegwerf_pg.py`
  - `BIN_NAME = "MARKETING_TEST_PG_BIN"`
  - `@contextmanager wegwerf_postgres(bin_ordner: Path, ordner: Path) -> Iterator[Wegwerf]` mit `Wegwerf(port: int, psql: Path)` und Methode `ausfuehren(sql: str) -> str` (psql `-h 127.0.0.1 -p <port> -U postgres -d postgres -v ON_ERROR_STOP=1 -X -q -f <datei>`, wirft `RuntimeError` mit der Ausgabe bei Fehler).

- [ ] **Step 1: Statischer Test und Live-Test schreiben (`tests/test_migration_103.py`)**

  Statisch (läuft immer): Kopfzeile `-- RUNBOOK: nach 102.`; genau ein `BEGIN;` und ein `COMMIT;`; die vier neuen Signaturen kommen vor; `REVOKE ALL ON FUNCTION` für genau diese vier; `kampagnen_status_chk` und `kampagnen_plan_art_chk` kommen vor; `'sales'` und `'vorschlag'` stehen in den Checks; `ADD COLUMN IF NOT EXISTS` für die vier Spalten; `verify_103.sql` enthält kein `pult_mandant_loeschen` und kein `COMMIT`; in beiden Dateien kein Name aus der Sperrliste des Tests (mindestens: der Vorname, der in `verify_095.sql` als `p_wer` steht, wird in 103 nicht wiederholt, dort `'betreiber'`).

  Live (`@pytest.mark.skipif(not os.environ.get(BIN_NAME), reason="MARKETING_TEST_PG_BIN nennt keinen Postgres-bin-Ordner")`):

  ```python
  def test_migration_103_laeuft_und_ist_wiederholbar(tmp_path):
      with wegwerf_postgres(Path(os.environ[BIN_NAME]), tmp_path / "pg") as pg:
          for datei in (UNTERBAU, M071, M095, M103, M103):      # 103 zweimal: idempotent
              pg.ausfuehren(datei.read_text(encoding="utf-8"))
          pg.ausfuehren(zusammensetzen([str(VERIFY)]))            # in ROLLBACK
          assert "probe_103" not in pg.ausfuehren("SELECT id FROM marketing.mandanten;")
  ```

- [ ] **Step 2: Lauf, erwartet FAIL** (Dateien fehlen). Mit `$env:MARKETING_TEST_PG_BIN='C:\Program Files\PostgreSQL\16\bin'`.

- [ ] **Step 3: `wegwerf_pg.py` schreiben**

  `initdb -D <ordner> -U postgres -A trust -E UTF8 --locale=C`; freier Port über `socket.bind(("127.0.0.1", 0))`; Start `pg_ctl -D <ordner> -l <ordner>/log.txt -o "-p <port> -c listen_addresses=127.0.0.1" -w start`; im `finally` `pg_ctl -D <ordner> -m fast -w stop`, danach `shutil.rmtree(ordner, ignore_errors=True)`. **Wichtig:** `pg_ctl start` mit `stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL` rufen, nie `capture_output` (der Serverprozess erbt die Pipe, der Aufruf kehrt sonst nicht zurück). Jeder Aufruf mit `timeout`. Kein `taskkill`, kein Suchen nach Prozessen.

- [ ] **Step 4: `unterbau_103.sql` schreiben**

  Nur was 071 und 095 beim Einspielen voraussetzen: `CREATE SCHEMA marketing`, Rolle `sales_app` (falls fehlt), `marketing.mandanten` (mindestens `id text PRIMARY KEY, name text, aktiv boolean, verteiler text[]`, passend zum Insert in `verify_095.sql`), `marketing.inhalte` (`id uuid PRIMARY KEY DEFAULT gen_random_uuid(), status text`, weitere Spalten nur wenn 071/095 sie beim Anlegen brauchen), leere Hüllen der vier `ton_`-Funktionen mit den Signaturen aus 071 Zeilen 81 bis 84. Beim ersten Lauf zeigt der Fehler von psql, was noch fehlt; nur das ergänzen.

- [ ] **Step 5: `103_kampagne_ausgeschrieben.sql` schreiben**

  Regeln genau nach Entwurf, Abschnitt „Datenbank: Migration 103“ (Tabelle der Übergänge, Funktionen). Festlegungen dazu:
  - Alte Checks entfernen ohne den Namen zu raten: ein `DO`-Block löscht jeden CHECK (`contype = 'c'`) auf `marketing.kampagnen`, dessen `conkey` nur die Spalte `status` ist, und jeden auf `marketing.kampagnen_plan`, dessen `conkey` nur `art` ist; danach `ADD CONSTRAINT kampagnen_status_chk` bzw. `kampagnen_plan_art_chk`.
  - Kanäle prüfen: jedes Element in der Liste der Arten, `cardinality <= 7`, keine doppelten. Checks auf den neuen Spalten mit festen Namen (`kampagnen_kernbotschaft_chk` usw.), jeweils `DROP CONSTRAINT IF EXISTS` davor.
  - Filter prüfen (nur bei `zielgruppe = 'sales'`, nur die Schlüssel `stufen` und `art`): `stufen` ist ein Array aus Werten der Stufen-Liste, `art` ist `alle`, `firma` oder `person`. Andere Schlüssel bleiben unberührt.
  - `kampagne_aendern`: `p_filter` NULL lässt den Filter stehen; ein gesetzter `p_filter` wird mit dem vorhandenen zusammengeführt (`filter || p_filter`), damit fremde Schlüssel des Altbestands bleiben.
  - `kampagne_entscheiden`: Zeile `FOR UPDATE`; `bestaetigen` aus `in_planung, vorschlag, geplant, laeuft` (aus `laeuft` bleibt `laeuft`); `ablehnen` und `neu_planen` aus jedem Stand außer `abgeschlossen, abgesagt`; `neu_planen` übernimmt ein nicht leeres `p_wunsch` (gekürzt wird nicht: länger als 1000 ist `Wunsch zu lang`).
  - `kampagne_beitrag` und `kampagne_status` per `CREATE OR REPLACE` mit unveränderter Signatur; den vorhandenen Rumpf aus 095 übernehmen und nur die im Entwurf genannte Regel ergänzen.
  - `angelegt_von` bei `kampagne_vorschlagen` ist `p_wer` (die API gibt `'agent'`).

- [ ] **Step 6: `verify_103.sql` schreiben**

  Ein `DO $$ ... $$`-Block wie `verify_095.sql`, Mandant `probe_103` („Probe 103“), `p_wer` `'betreiber'`. Prüft jede Zeile der Liste im Entwurf („`verify_103` prüft: ...“), dazu Review Focus 1 (zweiter `bestaetigen`-Aufruf: `bestaetigt = 0`, Stand unverändert), Review Focus 2 (`kampagne_aendern` mit `p_filter '{"stufen": ["contacted"]}'` auf einer Kampagne mit `{"beziehung": "kunde"}` lässt `beziehung` stehen) und Review Focus 4 (`kampagne_planung_fertig` und `kampagne_aendern(..., p_nur_offen => true)` nach `bestaetigen`: Ausnahme `Kampagne ist nicht in Planung`). Jede erwartete Ausnahme über `EXCEPTION WHEN raise_exception` mit Prüfung des Satzes. Endet ohne `COMMIT`.

- [ ] **Step 7: Lauf, erwartet PASS** (statisch und live). Danach prüfen, dass kein Postgres des Tests mehr läuft: `Test-Path <basetemp>\...\pg\postmaster.pid` ist falsch.

- [ ] **Step 8: Commit** `feat(marketing): Migration 103 Kampagne ausgeschrieben, ein Ja, Sales-Schritte`

---

### Task 2: API: Zahlen zur Zielgruppe und Plan-Routen

**Files:**
- Modify: `spaces/marketing/api/fakten.py` (anfügen hinter `geschaeftsfakten`), `spaces/marketing/api/plan.py:18,22,56-81`
- Test: `spaces/marketing/tests/test_fakten_api.py`, `spaces/marketing/tests/test_plan_api.py`

**Interfaces:**
- Consumes: `marketing.kampagne_beitrag(uuid, date, text, text, text, text)` (vorhanden).
- Produces:
  - `fakten.ARTEN_KONTAKT = ("alle", "firma", "person")`
  - `fakten.stufen_lesen(roh: str | list | None) -> tuple[str, ...]` (Komma-Text oder Liste; leer heißt alle; unbekannter Wert `HTTPException(422)`; Reihenfolge wie `STUFEN`, ohne doppelte)
  - `fakten.zielgruppe_sql(schema: str, stufen: tuple[str, ...], art: str) -> str`
  - `fakten.zielgruppe_zahlen(mandant: str, stufen: tuple[str, ...], art: str) -> dict` liefert `{"kontakte": int, "newsletter_hoechstens": int, "ohne_einwilligung": int}`; `HTTPException(404)`, wenn die Firma keinen Laden hat.
  - `plan.ARTEN` mit `sales` vor `sonstiges`; `plan._SPALTEN` mit `kampagne`; `pult_anlegen` nimmt optional `kampagne`.

- [ ] **Step 1: Tests schreiben**

  `test_fakten_api.py` (Bauart der vorhandenen Tests dort übernehmen):
  ```python
  def test_zielgruppe_sql_nur_aus_festen_listen():
      s = fakten.zielgruppe_sql("laden_a", ("contacted", "replied"), "firma")
      assert "l.status IN ('contacted', 'replied')" in s
      assert "enrichment->>'art' = 'firma'" in s
      assert "? '_privat'" in s and "? 'archiviert'" in s
      assert "name" not in s.lower() and "email" in s      # E-Mail nur als Bedingung, nie ausgegeben
  def test_zielgruppe_sql_ohne_auswahl_zaehlt_alle_stufen():
      s = fakten.zielgruppe_sql("laden_a", (), "alle")
      assert "l.status IN" not in s and "enrichment->>'art' =" not in s
  def test_stufen_lesen():
      assert fakten.stufen_lesen("replied, contacted,contacted") == ("contacted", "replied")
      assert fakten.stufen_lesen(["meeting"]) == ("meeting",) and fakten.stufen_lesen("") == ()
      with pytest.raises(HTTPException) as e: fakten.stufen_lesen("contacted'; DROP")
      assert e.value.status_code == 422
  def test_zielgruppe_zahlen_rechnet_ohne_einwilligung(monkeypatch):   # _lesen_einer liefert {"f": {"kontakte": 84, "newsletter_hoechstens": 51}}
      assert zahlen == {"kontakte": 84, "newsletter_hoechstens": 51, "ohne_einwilligung": 33}
  def test_zielgruppe_zahlen_ohne_laden_404(monkeypatch): ...
  ```
  `test_plan_api.py`: Art `sales` wird angenommen (Pult und Agent); `pult_lesen` fragt die Spalte `kampagne` ab; `pult_anlegen` mit `kampagne` ruft `marketing.kampagne_beitrag(` mit `'betreiber'`, vorher eine Abfrage, ob die Kampagne zum Mandanten gehört (sonst 404); kaputte Kennung 404; ohne `kampagne` bleibt der Weg `plan_anlegen`.

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: Umsetzen.** `zielgruppe_sql` gleiche Bauart wie `_sql` (Schema nur aus `zuordnung`, Werte nur über `_liste`). In `plan.py` nur die Zeile `ARTEN`, die Zeile `_SPALTEN` und der Weg in `_anlegen`/`pult_anlegen`; sonst nichts verschieben.
- [ ] **Step 4: Lauf beider Dateien, erwartet PASS.**
- [ ] **Step 5: Commit** `feat(marketing): Zahlen zur Zielgruppe aus Sales, Planeintrag der Art sales, Beitrag zur Kampagne`

---

### Task 3: API: Kampagnen-Routen

**Files:**
- Modify: `spaces/marketing/api/kampagnen.py`
- Test: `spaces/marketing/tests/test_kampagnen_api.py`

**Interfaces:**
- Consumes: Funktionen aus Task 1; `fakten.stufen_lesen`, `fakten.zielgruppe_zahlen`, `fakten.ARTEN_KONTAKT` aus Task 2.
- Produces (Python, von Task 6 über `daten.py` in-process gerufen):
  - `STATUS = ("in_planung", "vorschlag", "geplant", "laeuft", "abgeschlossen", "abgesagt")`, `WAHLEN = ("bestaetigen", "ablehnen", "neu_planen")`, `KERN_MAX, ANLASS_MAX, WUNSCH_MAX = 500, 300, 1000`
  - `_SPALTEN` zusätzlich `kernbotschaft, anlass, kanaele, wunsch`
  - `pult_zielgruppe(mandant, stufen="", art="alle", x_pult_key)` → `{"kontakte","newsletter_hoechstens","ohne_einwilligung"}`
  - `pult_eine(kid, mandant, x_pult_key)` → `{"kampagne": {... , "beitraege": [...]}}`, 404 bei fremdem Mandanten
  - `pult_aendern(kid, payload, x_pult_key)` → `{"status": ...}`; Felder `mandant` (Pflicht), `name, ziel, kernbotschaft, anlass, kanaele, zielgruppe, stufen, art, von, bis` (fehlend = unverändert)
  - `pult_entscheiden(kid, payload, x_pult_key)` → `{"status","bestaetigt","abgesagt"}`; Felder `mandant` (Pflicht), `wahl`, `wunsch`
  - Agent: `agent_vorschlagen(payload)` → `{"id","status":"in_planung"}` (Felder `firma, name, wunsch, von, bis, zielgruppe, ziel, kernbotschaft, anlass, kanaele, stufen, art`), `agent_eine(kid, firma="")`, `agent_ausschreiben(kid, payload)` → `{"status"}`, `agent_zielgruppe(firma, stufen, art)`, `agent_geplant(kid, payload=None)` → `{"status": "vorschlag"}`
  - **Freiwillige `firma` an jeder Agent-Route** (Entwurf, Nachtrag der Koordination): `agent_lesen(status, firma="")` (Abfrage-Parameter; gesetzt: nur Kampagnen dieser Firma), `agent_eine` (Abfrage-Parameter), `agent_ausschreiben`, `agent_beitrag`, `agent_geplant` (Feld `firma` im Rumpf; `agent_geplant` nimmt künftig einen freiwilligen Rumpf an, ein leerer oder fehlender Rumpf bleibt gültig). Ist `firma` gesetzt und die Kampagne gehört nicht dazu: 404 vor jedem Schreiben. Ohne `firma` Verhalten wie heute.
- Routen: genau die im Entwurf, Abschnitt „`api/kampagnen.py`“. Die beiden `zielgruppe`-Routen stehen im Code vor den `/{kid}`-Routen.

- [ ] **Step 1: Tests schreiben** (gegen `FalscheDB` wie die vorhandenen Tests der Datei; die DB-Regeln selbst prüft Task 1, hier: richtige Funktion, richtige Argumente, Formprüfung, Statuscodes)

  - `agent_geplant` ruft `marketing.kampagne_planung_fertig(` und nicht mehr `kampagne_status`; der vorhandene Test, der `geplant` erwartet, wird auf `vorschlag` umgestellt.
  - Lehnt die DB mit `Kampagne ist nicht in Planung` ab: `agent_geplant`, `agent_ausschreiben` und `pult_entscheiden` antworten **409** mit genau dem Satz; jede andere Ablehnung bleibt 422 (Review Focus 4).
  - `agent_lesen()` ohne Angabe fragt `status = 'in_planung'`; `?status=vorschlag` wird angenommen; `?status=egal` 422.
  - `agent_vorschlagen`: ruft `marketing.kampagne_vorschlagen(` mit `'agent'` als `p_wer`; Kanäle als Liste und als Komma-Text; unbekannter Kanal, doppelte Kanäle, mehr als 7, unbekannte Stufe, Art außerhalb `ARTEN_KONTAKT`, Kernbotschaft 501 Zeichen, Wunsch 1001 Zeichen jeweils 422 ohne DB-Aufruf; `stufen`/`art` nur bei `zielgruppe = sales` in den Filter, sonst leerer Filter.
  - `agent_ausschreiben`: `p_nur_offen` ist `true`; `p_name`, `p_zielgruppe`, `p_von`, `p_bis` sind immer `NULL`, auch wenn der Aufrufer sie mitschickt.
  - `pult_aendern`: `p_nur_offen` ist `false`; fehlende Felder werden `NULL`; `stufen`/`art` allein (ohne `zielgruppe`) erzeugen einen `p_filter` nur mit diesen Schlüsseln (Review Focus 2: fremde Schlüssel führt die DB zusammen); fehlt beides, ist `p_filter` `NULL`. Fremder Mandant 404 **vor** dem Schreiben.
  - `pult_entscheiden`: unbekannte `wahl` 422; `wunsch` wird nur bei `neu_planen` weitergegeben; fremder Mandant 404.
  - `GET /api/pult/kampagnen/zielgruppe?mandant=beispiel&stufen=contacted` über `TestClient` trifft `pult_zielgruppe` und nicht `pult_eine` (Reihenfolge der Routen); ebenso die Agent-Route.
  - Text mit Hochkomma (`"Wir sind's"`) landet über `lit` im SQL, nicht roh.
  - `firma`: `agent_lesen(firma="beispiel")` hängt `mandant = 'beispiel'` an die Abfrage, ohne `firma` steht kein `mandant =` darin; `agent_eine`, `agent_ausschreiben`, `agent_beitrag`, `agent_geplant` mit fremder `firma` antworten 404 und rufen keine schreibende Funktion; ohne `firma` laufen sie wie bisher (kein zusätzlicher Lese-Aufruf bei `agent_beitrag` und `agent_geplant`); `POST .../geplant` ohne Rumpf bleibt gültig.

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: Umsetzen.** Hilfen `_kanaele(wert) -> list[str] | None`, `_filter(payload) -> dict | None`, `_kurztext(wert, feld, hoechstens) -> str | None`, `_gehoert(kid, mandant) -> dict` (liest die Kampagne oder 404) und `_schreiben_stand(bauen)` (ruft `_schreiben`, macht aus einer 422, deren Text mit „Kampagne ist “ beginnt, eine 409 mit demselben Text). SQL-Arrays als `ARRAY[...]::text[]` aus `lit`-Werten.
- [ ] **Step 4: Lauf der Datei, erwartet PASS.**
- [ ] **Step 5: Commit** `feat(marketing): Kampagne vorschlagen, ausschreiben, aendern und entscheiden ueber die API`

---

### Task 4: Agent-Werkzeuge und Freigabelisten

**Files:**
- Modify: `spaces/marketing/claw/werkzeuge.py` (hinter `kampagne_geplant`, vor `versandauftraege_lesen`), `spaces/marketing/claw/server.py:136`, `spaces/marketing/claw/shim/marketing-mcp.json:57`
- Test: `spaces/marketing/claw/tests/test_plan_werkzeuge.py`

**Interfaces:**
- Consumes: Agent-Routen aus Task 3.
- Produces (alle liefern `{"ok": bool, "daten"|"fehler": ...}` wie die Nachbarn):
  - `kampagne_vorschlagen(name: str, wunsch: str, von: str, bis: str, zielgruppe: str = "oeffentlich", ziel: str = "", kernbotschaft: str = "", anlass: str = "", kanaele: list | str = "", stufen: list | str = "", art: str = "alle", firma: str = "vibemind") -> dict`
  - `kampagne_ausschreiben(kampagne: str, kernbotschaft: str = "", anlass: str = "", kanaele: list | str = "", ziel: str = "", stufen: list | str = "", art: str = "", firma: str = "") -> dict` (leere Angaben werden nicht mitgeschickt)
  - `kampagne_lesen(kampagne: str, firma: str = "") -> dict`
  - Vorhandene Werkzeuge, neuer freiwilliger letzter Parameter `firma: str = ""`: `kampagnen_offen(firma="")`, `kampagne_beitrag_vorschlagen(kampagne, datum, art, titel, notiz="", firma="")`, `kampagne_geplant(kampagne, firma="")`. Ohne Angabe genau der heutige Aufruf (gleiche Adresse, gleiche Nutzlast).
  - `zielgruppe_zaehlen(firma: str = "vibemind", stufen: list | str = "", art: str = "alle") -> dict`

- [ ] **Step 1: Tests schreiben** (mit `Rekorder` wie in der Datei)

  - Jedes Werkzeug trifft seine Route (`POST /api/plan/kampagnen`, `.../{id}/ausschreiben`, `GET .../{id}`, `GET .../zielgruppe?firma=...&stufen=...&art=...`) mit `X-Agent-Key`.
  - `kampagne_vorschlagen(name="  ")` fragt nicht an und liefert `ok: False`; Name, Ziel, Kernbotschaft, Anlass gehen durch `stil.hausstil` (Halbgeviertstrich im Namen kommt nicht an); `wunsch` geht unverändert durch (Worte des Menschen).
  - Review Focus 3: `kanaele="newsletter, video"` und `kanaele=["newsletter", "video"]` ergeben dieselbe Nutzlast `["newsletter", "video"]`; ebenso `stufen`.
  - Review Focus 4: antwortet die API 409 mit `Kampagne ist nicht in Planung`, liefern `kampagne_ausschreiben` und `kampagne_geplant` `ok: False` und der Satz steht im `fehler`.
  - `kampagne_ausschreiben(kampagne="k-1", kernbotschaft="X")` schickt nur `kernbotschaft`.
  - `firma`: ohne Angabe sind Adresse und Nutzlast von `kampagnen_offen()`, `kampagne_beitrag_vorschlagen(...)` und `kampagne_geplant(...)` genau wie vor der Änderung (`/api/plan/kampagnen?status=in_planung`, kein Feld `firma`); mit `firma="beispiel"` hängt `kampagnen_offen` `&firma=beispiel` an, `kampagne_lesen` ebenso als Abfrage-Parameter, und `kampagne_beitrag_vorschlagen`, `kampagne_geplant`, `kampagne_ausschreiben` schicken das Feld `firma` mit.
  - Die vier Namen stehen in `server.WERKZEUGE` direkt hinter `kampagne_geplant` und in `allowedTools` direkt hinter `mcp__marketing__kampagne_geplant`; `test_shim_freigabeliste.py` bleibt grün.
  - Docstrings: `kampagne_vorschlagen` enthält „Kampagnen-Arbeiter“ und „versendet nichts“; `kampagne_beitrag_vorschlagen` nennt `sales`; `kampagne_geplant` sagt, dass die Kampagne danach auf das Ja eines Menschen wartet; `zielgruppe_zaehlen` sagt, dass Archivierte nicht mitzählen (anders als `geschaeftsfakten`); `kampagnen_offen` nennt `wunsch`.

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: Umsetzen.** Eine kleine Hilfe `_als_liste(wert) -> list[str]` im Modul (Text an Kommas teilen, Leerzeichen weg, leere raus). Docstrings sind Anweisungen an den Agenten: kurz, in der Art der Nachbarn. `kampagne_vorschlagen` sagt: nur anlegen und den Wunsch des Menschen wörtlich mitgeben, geplant wird die Kampagne vom Kampagnen-Arbeiter, nicht selbst Beiträge vorschlagen.
- [ ] **Step 4: Lauf** `claw/tests/test_plan_werkzeuge.py claw/tests/test_shim_freigabeliste.py claw/tests/test_werkzeuge.py`, erwartet PASS.
- [ ] **Step 5: Commit** `feat(marketing-claw): Werkzeuge Kampagne vorschlagen, ausschreiben, lesen, Zielgruppe zaehlen`

---

### Task 5: Kampagnen-Arbeiter: Auftragstext und Bremse

**Files:**
- Modify: `spaces/marketing/workers/telegram_bot.py:296-324`, `spaces/marketing/claw/telegram_prompt.md:12-13`
- Test: `spaces/marketing/tests/test_telegram_bot.py`

**Interfaces:**
- Produces:
  - `KAMPAGNEN_PAUSE_S = int(os.environ.get("MARKETING_KAMPAGNEN_PAUSE_S", "3600"))`
  - `kampagnen_abdruck(kampagnen: list) -> tuple` (sortiert, je Kampagne `(id, wunsch, Zahl der Beiträge)`)
  - `kampagnen_runde(telegram, chat_id, system, jetzt, letzte, offen=None, holen=None, merker=None) -> float`; `merker` ist ein dict mit `abdruck` und `gefragt`, Vorgabe das Modul-dict `_KAMPAGNEN_MERKER`.

- [ ] **Step 1: Tests schreiben**

  ```python
  def test_kampagnen_bremse_fragt_bei_gleichem_stand_erst_nach_der_pause():
      offen = lambda: {"ok": True, "daten": [{"id": "k", "wunsch": "", "beitraege": []}]}
      gefragt, m = [], {}
      holen = lambda a, v, s: (gefragt.append(a) or ("ok", True))
      tb.kampagnen_runde(T(), 1, "s", 1000.0, 0.0, offen=offen, holen=holen, merker=m)
      tb.kampagnen_runde(T(), 1, "s", 1700.0, 1000.0, offen=offen, holen=holen, merker=m)   # gleicher Abdruck, 700 s
      assert len(gefragt) == 1
      tb.kampagnen_runde(T(), 1, "s", 4700.0, 1700.0, offen=offen, holen=holen, merker=m)   # 3700 s seit der Frage
      assert len(gefragt) == 2
  def test_kampagnen_bremse_loest_sich_bei_aenderung():     # neuer Wunsch, neuer Beitrag, neue Kampagne: jeweils sofort im normalen Takt
  def test_kampagnen_abdruck_ist_reihenfolge_egal(): ...
  def test_arbeiter_sieht_nur_in_planung():                 # werkzeuge.kampagnen_offen fragt ?status=in_planung (Rekorder)
  def test_auftragstext_nennt_die_werkzeuge():
      for wort in ("kampagnen_offen", "wunsch", "zielgruppe_zaehlen", "kampagne_ausschreiben",
                   "kampagne_beitrag_vorschlagen", "sales", "kampagne_geplant", "nicht in Planung"):
          assert wort in tb.KAMPAGNEN_AUFTRAG
  ```
  Der vorhandene Test `test_kampagnen_runde_fragt_claude_nur_bei_offenen_kampagnen` bleibt gültig; er bekommt `merker={}` mit. Die Meldung an den Chat heißt neu `"Kampagnen vorbereitet, sie warten auf dein Ja:\n"` (statt „Kampagnen geplant“); der Test wird darauf umgestellt.

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: Umsetzen.** Ablauf in `kampagnen_runde`: Takt wie bisher; offene lesen; leer → `merker` leeren, zurück; Abdruck gleich `merker["abdruck"]` und `jetzt - merker["gefragt"] < KAMPAGNEN_PAUSE_S` → nicht fragen; sonst fragen und `merker` setzen. `KAMPAGNEN_AUFTRAG` nach dem Entwurf (Abschnitt „Agent-Werkzeuge“, Absatz zum Auftragstext): Wunsch beachten, bei Zielgruppe sales erst zählen, ausschreiben (nur leere Felder, außer der Wunsch verlangt anderes), Beiträge vorschlagen (auch `sales`-Schritte für Kontakte ohne Einwilligung), `kampagne_geplant`; lehnt ein Werkzeug mit „nicht in Planung“ ab, nicht wiederholen; die Kampagne wartet danach auf das Ja eines Menschen; versendet wird nichts. `claw/telegram_prompt.md` Zeilen 12 und 13 sagen dieselbe Abfolge. Der Kommentar über `KAMPAGNEN_TAKT_S` bekommt zwei Zeilen zur Bremse.
- [ ] **Step 4: Lauf** `tests/test_telegram_bot.py claw/tests/test_agent_prompt.py`, erwartet PASS.
- [ ] **Step 5: Commit** `feat(marketing): Kampagnen-Arbeiter schreibt aus und wartet auf das Ja, Bremse bei unveraendertem Stand`

---

### Task 6: Oberfläche: Seite je Kampagne

**Files:**
- Create: `spaces/marketing/api/oberflaeche/kampagne.py`
- Modify: `spaces/marketing/api/oberflaeche/daten.py` (hinter `kampagne_status`), `spaces/marketing/api/oberflaeche/__init__.py:17,23,66` (Import, `MODULE_MIT_TEXTEN`, Routen direkt hinter `/plan/kampagne/status`), `spaces/marketing/api/oberflaeche/huelle.py` (Block `/* mk-kampagnenplan */` am Ende von `STIL`), `spaces/marketing/api/oberflaeche/plan.py` (`aendern`: Feld `zurueck_kampagne`)
- Test: `spaces/marketing/tests/test_oberflaeche_kampagne.py`
- Lesen: `api/oberflaeche/plan.py` ganz (Bauart, Hilfen `_csrf`, `_feld`, `_auswahl`, `_chip`, `_meldung`, `Abgelehnt`, `_uuid_ok`, `_datum_form`, `_text`, `_zurueck`), `tests/test_oberflaeche_plan_marke.py:1-118` (`Attrappe`, `formularwerte`, CSRF)

**Interfaces:**
- Consumes: `kampagnen.pult_eine`, `pult_aendern`, `pult_entscheiden`, `pult_zielgruppe` (Task 3), `plan.pult_anlegen` mit `kampagne` (Task 2).
- Produces in `daten.py`:
  - `kampagne(mandant: str, kid: str) -> dict | None` (None bei 404)
  - `kampagne_aendern(mandant: str, kid: str, felder: dict) -> str`
  - `kampagne_entscheiden(mandant: str, kid: str, wahl: str, wunsch: str = "") -> dict`
  - `kampagne_beitrag(mandant: str, kid: str, datum: str, art: str, titel: str, notiz: str) -> str`
  - `zielgruppe_zahlen(mandant: str, stufen: list[str], art: str) -> dict | None` (None, wenn nicht lesbar: 404, 503, `DatenFehler`)
- Produces in `kampagne.py`: `SEITE = "/plan"` (Menüpunkt bleibt aktiv), `TEXTE`, `bauen(k, kid)` für `huelle.seiten_route("/plan", kampagne.bauen)`, `entscheiden`, `aendern`, `beitrag`, `pfad(kid: str) -> str` (`/oberflaeche/plan/kampagne/<kid>`), `STUFEN_NAMEN` (Schlüssel der Texte je Stufe).
- Routen: `GET /plan/kampagne/{kid}`, `POST /plan/kampagne/{kid}/entscheiden`, `/aendern`, `/beitrag`. Die feste Route `/plan/kampagne/status` steht davor und bleibt erreichbar.
- Feste Texte (de / en), die Tests prüfen:
  - `wartet_ja`: „wartet auf dein Ja“ / „waiting for your yes“
  - `agent_plant`: „Der Agent plant gerade.“ / „The agent is planning right now.“
  - `bestaetigen`: „Kampagne bestätigen“ / „Confirm campaign“; `ablehnen`: „Ablehnen“ / „Decline“; `neu_planen`: „Neu planen lassen“ / „Have it planned again“; `absagen`: „Absagen“ / „Cancel campaign“
  - `nichts_raus`: „Bestätigen versendet nichts und bestellt nichts.“ / „Confirming sends nothing and orders nothing.“
  - `was_anders`: „Was soll anders werden?“ / „What should change?“
  - `nicht_ausgeschrieben`: „noch nicht ausgeschrieben“ / „not written out yet“
  - `zahlen`: „{k} Kontakte, davon {n} mit Newsletter-Einwilligung, {o} ohne“ / „{k} contacts, {n} of them with newsletter consent, {o} without“
  - `keine_zahlen`: „Für diese Firma liegen keine Zahlen aus Sales vor.“ / „There are no numbers from Sales for this company.“
  - `sagt`: „sagt:“ / „says:“; `streichen`: „Streichen“ / „Remove“; `offene_bestaetigen`: „Offene Vorschläge bestätigen ({n})“ / „Confirm open suggestions ({n})“
  - `dein_wunsch`: „Dein Wunsch“ / „Your wish“; `nicht_warten`: „Nicht warten: so bestätigen“ / „Don't wait: confirm as is“
  - Stufen in Worten: neu, recherchiert, qualifiziert, kontaktiert, geantwortet, Termin, gewonnen, verloren / new, researched, qualified, contacted, replied, meeting, won, lost.

- [ ] **Step 1: Tests schreiben** (`Attrappe` mit erfundenen Kampagnen in jedem Stand; Kampagne „Winteraktion“ wie im Bild des Entwurfs)

  - Seite im Stand `vorschlag`: Name, Chip `wartet_ja`, Zeitraum `01.12.2026 bis 24.12.2026`, alle Steckbrief-Zeilen, Zahlen-Satz mit 84/51/33, drei Knöpfe, Satz `nichts_raus`, drei Beiträge mit „sagt:“, je Beitrag ein Formular nach `/oberflaeche/plan/aendern` mit `status=abgesagt` und `zurueck_kampagne=<kid>`.
  - `in_planung`: `agent_plant`, kein Knopf „Neu planen lassen“, aber `nicht_warten` und „Ablehnen“. `geplant`: Knopf für `laeuft`, „Neu planen lassen“, „Absagen“; mit einem Beitrag im Stand `vorschlag` zusätzlich `offene_bestaetigen` mit 1. `laeuft`: Knopf für `abgeschlossen`. `abgeschlossen`/`abgesagt`: keine Knöpfe, kein „Beitrag hinzufügen“.
  - Review Focus 2: Kampagne mit leeren Feldern und `filter` `{"beziehung": "kunde"}` zeigt viermal bzw. je Feld `nicht_ausgeschrieben`, Zielgruppe „alle Stufen“, und ruft `zielgruppe_zahlen` mit `[]` und `alle`.
  - Review Focus 5: `zielgruppe_zahlen` liefert None → Satz `keine_zahlen`, Status 200. Unbekannte Kennung, Kennung einer anderen Firma und `kein-uuid` → 404, kein Aufruf einer schreibenden Funktion. Zielgruppe `oeffentlich` → `zielgruppe_zahlen` wird gar nicht gerufen.
  - `POST .../entscheiden`: jede der drei Wahlen ruft `daten.kampagne_entscheiden(mandant, kid, wahl, wunsch)` und leitet auf `pfad(kid)` um (303); `wunsch` nur bei `neu_planen`; unbekannte Wahl → zurück mit Meldung, kein Aufruf; ohne CSRF kein Aufruf. Review Focus 1: zweimal `bestaetigen` hintereinander, die Attrappe antwortet beim zweiten Mal `{"status": "geplant", "bestaetigt": 0, "abgesagt": 0}` → wieder 303 auf die Seite, keine Fehlerseite. Lehnt `daten` mit einem Stand-Satz ab (`DatenFehler` bzw. 409) → zurück auf die Seite mit dem Satz als Meldung.
  - `POST .../aendern`: gibt nur ausgefüllte bzw. geänderte Felder weiter; Kanäle und Stufen aus Ankreuzfeldern als Listen; Zeitraum-Ablehnung der DB wird als Meldung gezeigt.
  - `POST .../beitrag`: ruft `daten.kampagne_beitrag`; Art außerhalb der sieben → Meldung; leerer Titel → Meldung.
  - `plan.aendern` mit gültigem `zurueck_kampagne` leitet auf die Kampagnenseite, mit ungültigem (`../x`, `http://böse`) auf den Plan wie bisher.
  - Englisch (`?sprache=en` bzw. wie in `test_oberflaeche_plan_marke.py` umgeschaltet): „waiting for your yes“, „Confirm campaign“ stehen da, kein deutscher Knopftext.
  - Kein Skript-Einschleusen: Name `<b>x</b>` und Wunsch mit `"` erscheinen maskiert.
  - `kampagne` steht in `oberflaeche.MODULE_MIT_TEXTEN`; der vorhandene Test, der prüft, dass jeder Text in beiden Sprachen da ist, bleibt grün.

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: `daten.py` umsetzen** (fünf Funktionen, in-process über `_rufen` wie die Nachbarn; `mandant` geht an die Pult-Funktionen mit).
- [ ] **Step 4: `kampagne.py` umsetzen** nach dem Bild und den Punkten im Entwurf, Abschnitt „Neues Modul `api/oberflaeche/kampagne.py`“. Hilfen aus `plan.py` importieren statt kopieren (`from spaces.marketing.api.oberflaeche import plan as _plan`), `plan.py` dafür nicht umbauen. Aufklappbares mit `<details>` wie in `plan.py`, kein JavaScript. Abgesagte Beiträge ausgegraut am Ende. Schreibende Wege prüfen Zugang, CSRF und Firma genau wie `plan.anlegen`.
- [ ] **Step 5: `__init__.py`, `huelle.py`, `plan.py` (`zurueck_kampagne`) umsetzen.** CSS-Klassen mit Vorsilbe `kp-`.
- [ ] **Step 6: Lauf** `tests/test_oberflaeche_kampagne.py tests/test_oberflaeche_plan_marke.py tests/test_oberflaeche.py`, erwartet PASS.
- [ ] **Step 7: Commit** `feat(marketing-oberflaeche): eigene Seite je Kampagne mit einem Ja, Ablehnen und Neu planen lassen`

---

### Task 7: Oberfläche: Plan-Seite („Wartet auf dich“, Karten, Reiter Sales)

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/plan.py`
- Test: `spaces/marketing/tests/test_oberflaeche_plan_marke.py`

**Interfaces:**
- Consumes: `kampagne.pfad(kid)` aus Task 6 (Import im Funktionsrumpf, falls sonst ein Kreis-Import entsteht); `daten.kampagnen(mandant)` liefert je Kampagne jetzt auch `kernbotschaft` und Beiträge mit `status`; `daten.plan(...)` liefert je Eintrag `kampagne`.
- Produces: `plan.ARTEN` mit `sales`; `plan.K_STATUS` gleich `kampagnen.STATUS`; `plan.K_STATUS_KARTE = ("laeuft", "abgeschlossen")`; Texte `wartet_titel` („Wartet auf dich“ / „Waiting for you“), `wartet_nichts`, `ansehen` („Ansehen“ / „View“), `neue_vorschlaege` („{n} neue Vorschläge“ / „{n} new suggestions“), `einzelne_vorschlaege` („{n} einzelne Vorschläge in diesem Monat“ / „{n} single suggestions this month“), `art_sales` („Sales“ / „Sales“).

- [ ] **Step 1: Tests schreiben**

  - „Wartet auf dich“ steht über dem Kalender; nennt eine Kampagne im Stand `vorschlag` mit Verweis auf `pfad(kid)`, Zeitraum, Zahl der Beiträge und „Ansehen“; nennt eine Kampagne im Stand `geplant` mit einem Beitrag im Stand `vorschlag` als „1 neue Vorschläge“-Zeile (Text über `neue_vorschlaege`); nennt die Zahl der Vorschläge ohne Kampagne im gezeigten Monat; wartet nichts, steht `wartet_nichts` und keine leere Liste.
  - Kampagnen-Karte: Name ist ein Verweis auf die Kampagnenseite; Kernbotschaft steht darunter, bei mehr als 140 Zeichen gekürzt mit „…“; Stand `vorschlag` als Chip „wartet auf dein Ja“; auf der Karte gibt es kein `<select name="status">` mehr.
  - `POST /oberflaeche/plan/kampagne/status` nimmt `laeuft` und `abgeschlossen` an und lehnt `geplant`, `vorschlag`, `in_planung`, `abgesagt` mit Meldung ab, ohne `daten.kampagne_status` zu rufen. Der vorhandene Test, dass `K_STATUS` gleich der API-Liste ist, bleibt.
  - Kalender: Reiter „Sales“ filtert auf Art `sales`; ein Eintrag mit `kampagne` zeigt deren Namen als Verweis auf die Kampagnenseite; ein Eintrag, dessen Kampagne nicht in der Liste ist (älter als die 100 gelesenen), zeigt keinen Verweis und bricht nicht.
  - Formular „Neuer Eintrag“ bietet die Art `sales` an; Englisch: „Waiting for you“.
  - Die übrigen Tests der Datei bleiben grün; wo einer die Statuswahl auf der Karte prüft, wird er auf die neue Regel umgestellt (im Commit nennen).

- [ ] **Step 2: Lauf, erwartet FAIL.**
- [ ] **Step 3: Umsetzen** nach Entwurf, Abschnitt „Änderungen an `api/oberflaeche/plan.py`“. `_kampagne_status_form` entfällt auf der Karte; die Funktion `kampagne_status` bleibt und prüft gegen `K_STATUS_KARTE`.
- [ ] **Step 4: Lauf** `tests/test_oberflaeche_plan_marke.py tests/test_oberflaeche_kampagne.py tests/test_oberflaeche.py`, erwartet PASS.
- [ ] **Step 5: Commit** `feat(marketing-oberflaeche): Wartet auf dich, Kampagnenkarten mit Verweis, Reiter Sales`

---

### Task 8: Gesamtlauf und Gegenlesen

- [ ] **Step 1:** `$env:MARKETING_TEST_PG_BIN='C:\Program Files\PostgreSQL\16\bin'`, dann `python -m pytest spaces/marketing -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\mk-kp-pytest`. Erwartet: alles grün; Übersprungenes mit Grund auflisten und gegen den Stand von `origin/master` vergleichen (nur dieselben Tests dürfen übersprungen sein).
- [ ] **Step 2:** Prüfen, dass kein Postgres aus dem Lauf übrig ist (kein `postmaster.pid` unter dem basetemp).
- [ ] **Step 3:** `git -C <worktree> diff origin/master --stat` gegen die Dateiliste dieses Plans halten: keine Datei außerhalb, in den geteilten Dateien nur die genannten Stellen.
- [ ] **Step 4:** Suche im Diff nach echten Namen, Adressen, Schlüsseln (`git diff origin/master | Select-String` mit den bekannten Mustern): nichts.
- [ ] **Step 5:** Unabhängiges Gegenlesen des ganzen Zweigs gegen Entwurf und Review Focus; Befunde beheben, je Befund ein Test.
