# Werkbank im Selbstlauf – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Video-Konzept aus Rowboat wird ohne Klick zum Auftrag. Die Werkbank baut daraus selbst ein Rohvideo. Felix verbessert es in Marketing mit Wünschen und gibt es mit „Fertig, an Sales“ weiter. Sales legt daraus Kanal-Entwürfe an und sendet nur noch.

**Architecture:**
- **Marketing (vibemind-os):** Eine Migration erweitert die Zustandsmaschine `marketing.video_*`:
  - Weg `selbst`
  - Rohvideo bleibt auf `werkbank`
  - `video_an_sales`
  - Wunsch-Entwurf je Szene, „Verbessern“, „Ganz neu“
  - Sperre nach dem Senden
  - Zusätzlich der Übergang `erzeugt → werkbank` für Sales.

  Die API bekommt dünne Routen in `api/werkbank.py`. Der Arbeiter entscheidet nach jedem Ablegen selbst, mit Deckel je Fassung und ohne Higgsfield. Die Prüfseite verliert die Radios und den Kosten-Schalter.
- **Sales (sales-claw):**
  - Die Annahme bestätigt sofort.
  - Der Auftrag-Bote macht aus dem Video Kanal-Entwürfe über den Reel-Weg.
  - Die Sales-Werkbankseite und der Freigabe-Eingang für Videos fallen weg.
- **Rowboat-Dienst:** versteht `angelegt`.
- **App:** Der Marketing-Reiter nimmt Werkbank-Links.

**Tech Stack:**
- Python 3 mit FastAPI (Marketing) und Starlette (Sales)
- Postgres (plpgsql)
- pytest mit Attrappen und Wegwerf-Postgres
- Node `node:test` (App), vitest (Rowboat-Fähigkeit)

**Spec:** `docs/superpowers/specs/2026-12-10-werkbank-selbstlauf-design.md` (zuerst lesen; bei Widerspruch gilt die Spec, außer an den Stellen, die dieser Plan unter „Abweichungen von der Spec“ ausdrücklich nennt).

## Global Constraints

**Drei Repos, drei Zweige.** Commits nur hier:

| Repo | Zweig | Arbeitsbaum | Basis |
|---|---|---|---|
| vibemind-os | `cc/werkbank-selbstlauf` | `C:/Users/User/ClaudeWork/wt-werkbank-selbstlauf` | origin/master `ebef1a99` |
| sales-claw | `cc/werkbank-selbstlauf` | `C:/Users/User/ClaudeWork/wt-sc-werkbank-selbstlauf` | `origin/feat/stufe-1-fundament` (`a8cac2f`), legt Task 0 an |
| App (VibeMind-VoiceDialog) | `cc/werkbank-selbstlauf` | `C:/Users/User/ClaudeWork/wt-app-werkbank-selbstlauf` | `origin/main` (`68befff`), legt Task 0 an. Das lokale `main` ist veraltet und hat kein `external-spaces.js`. |

**Git**
- Nie Betriebs-Checkouts anfassen: `C:/Users/User/Desktop/Vibemind_V1/vibemind-os`, `C:/Users/User/ClaudeWork/vibemind-betrieb/*`, Mini-PC.
- Nie `git stash`, `reset`, Zweigwechsel, `commit -a`.
- Dateien einzeln stagen. Vor jedem Commit `git diff --cached --name-only` prüfen. `pyrightconfig.json` nie stagen.
- Git über PowerShell.
- Push nur auf ausdrückliche Anweisung. vibemind-os nur auf Remote `origin`.

**Fremdes Gebiet (`cc-messbarkeit`)**
- `spaces/marketing/api/video.py` und `spaces/marketing/api/server.py` NICHT ändern.
- Neue Routen gehören in `api/werkbank.py`. Deren Router (`arbeiter_router`, `pult_router`) sind schon eingebunden.

**Migrationsnummer**
- Vor dem Anlegen im WORKBOARD (`C:/Users/User/Desktop/Vibemind_V1/WORKBOARD.md`) und in origin/master prüfen, ob 111 schon vergeben ist (cc-messbarkeit plant eine Migration).
- Stand 10.12.: Das WORKBOARD meldet „Migrationsnummer 111 belegt“. Darum nennt dieser Plan die Migration **112**.
- Ist 112 inzwischen auch vergeben, die nächste freie Nummer nehmen und überall in diesem Plan ersetzen (Dateinamen, `verify_NNN`, `RAISE`-Präfixe, Testdatei, RUNBOOK-Kopf).

**Form der Migration**
- RUNBOOK-Kopfzeile wie 106/110.
- `BEGIN; SET LOCAL lock_timeout = '5s'; … COMMIT;`, idempotent (`ADD COLUMN IF NOT EXISTS`, `CREATE OR REPLACE`).
- `REVOKE ALL … FROM PUBLIC` für jede neue Funktion. `verify_112.sql` läuft in ROLLBACK.

**Datenbank**
- Die Probe gegen die echte Datenbank gehört NICHT in diesen Plan, sie braucht Felix' Ja.
- Marketing-SQL nur gegen Wegwerf-Postgres prüfen: `MARKETING_TEST_PG_BIN=C:/Program Files/PostgreSQL/16/bin`, `tests/hilfen/wegwerf_pg.py`. Sonst Attrappen.
- Sales-Tests nur gegen die Wegwerf-Datenbank aus Task 0. `SALES_DB_URL` zeigt nur dorthin, nie auf die Betriebs-`SALES_DB_URL`. Nie `--env-file`.

**Python und pytest**
- `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe` (im Plan: `$PY`).
- pytest immer mit `--basetemp=C:/Users/User/AppData/Local/Temp/pytest-wb -p no:cacheprovider` (im Plan: `$PT`).
- Marketing- und Rowboat-Tests aus dem Root des vibemind-os-Arbeitsbaums. Sales-Tests aus `<sc-Arbeitsbaum>/sales-mcp`.

**Verboten**
- Kein Modell- oder Agentenaufruf, kein echtes Higgsfield.
- Kein Deploy, keine Migration auf der echten DB, kein Neustart von Diensten.
- Kein Umlegen von `MARKETING_BESTELLEN`.
- Nichts aus dem Netz laden ohne Rückfrage (Docker-Image, npm, pip).

**Öffentliche Repos**
- Nur erfundene Daten (Firma `alpha`, „Sauerteig“), keine echten Namen, Kanäle, Rechner oder Schlüssel.

**Geteilte Dateien**
- Betrifft `api/werkbank.py`, `oberflaeche/__init__.py`, `huelle.py`, `daten.py`, `sales-mcp/ui.py` und `auftrag_bote.py`.
- Nur die genannten Stellen ändern. Nichts umsortieren oder umformatieren.

**Stil**
- Sichtbarer Text in DE und EN im `TEXTE`-Wörterbuch des Moduls, in einfacher Sprache. Daten mit `huelle.e` maskieren.
- Keine Inline-Skripte und keine `style=`/`on…=`-Attribute. Das Skript ruft nichts ab.
- Kein `print`/`console.log` im Code (Ausnahme: die zwei Einmal-Skripte aus Task 11, die eine Liste für Felix ausgeben).
- Deutsche Bezeichner, ASCII in Kommentaren, Zeilen bis 120.

**Commits**
- Conventional Commits auf Deutsch.
- Letzte Zeile: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Kein Merge.

**Tagesbudget**
- Die Shim :8154 hat für `marketing-werkbank` die Tagesgrenze 30 (`config/agent_budget.yaml` im äußeren Repo). Dieser Plan ändert sie nicht.
- Ein erstes Rohvideo mit 15 Szenen braucht typisch 2 Aufrufe: Gliederung 1:1 ohne Modell, Texte in 2 Blöcken.
- Im schlechtesten Fall braucht es den Deckel aus Task 4 (23).
- Ein Verbessern mit k Wunsch-Szenen braucht etwa k Aufrufe, weil Wunsch-Szenen einzeln gefragt werden.
- Ob die Grenze steigt, entscheidet Felix beim Ausrollen.

## Abweichungen von der Spec (vom Plan entschieden, im Bericht genannt)

1. **Kein-Kanal-Rückweg:** `auftrag.sales_stand_setzen` (098) erlaubt Sales für Videos kein `erzeugt → werkbank`. Die Migration nimmt das Paar dazu (Task 1).
2. **Deckel je Fassung:** Die Formel ist `ceil(n/10)*3 + 2 + n` (n = Szenenzahl) statt `ceil(n/10)*3 + 2`, weil Wunsch-Szenen einzeln gefragt werden. Gezählt wird persistent über `aufrufe - aufrufe_basis` (Task 1/4).
3. **Ganz neu:** Die alten Szenen werden als JSON in `video_werke.alte_szenen` gesichert und dann gelöscht. Ihre Vorschläge behalten den Datensatz mit `szene = NULL`, die HF-Clips werden mitgesichert und gelöscht. Neue Szenen beginnen mit `variante = variante_ab`, damit kein alter Clipname überschrieben wird (Task 2).
4. **Szene mit eigenem Text UND Wunsch** in derselben Abgabe: Die Seite lehnt diese Szene mit einem Satz ab, statt still eins zu verwerfen (Task 5).
5. **Werkbank-Video als Anhang:** `medien.pruefe`/`pruefe_anhang` lehnen Werkbank-Dateien heute ab. Neu ist nur `wb-<8hex>-video-f<n>.mp4` erlaubt, Clips bleiben gesperrt. `/medien/datei/` zeigt das Video nur für einen eigenen Auftrag (Task 7).
6. **Kanal-Index:** Der Index `drafts_auftrag_kanal_uidx (auftrag, channel)` würde Entwürfe einer späteren Fassung verhindern. Beim Zurück auf `werkbank` bekommen ungesendete Entwürfe deshalb `status` „verworfen“ und `auftrag = NULL` (Task 7).
7. **Videos ohne Entwürfe:** `_wartet` (Reel) bricht einen Auftrag ohne Entwürfe ab. Für Videos in `wartet_freigabe` ohne Entwürfe (Altbestand aus dem Freigabe-Eingang) geht es stattdessen `wartet_freigabe → erzeugt`. Der alte Eingangseintrag wird geschlossen (Task 7).
8. **Sperre „Schon gesendet“:** Sales setzt `ergebnis.gesendet = true`. Die Marketing-API prüft die Sperre vor Öffnen, eigenem Text, Nochmal und Neu bauen. Die Funktionen aus 099/106 werden dafür nicht ersetzt. Ein Wettlauf im Sekundenfenster bleibt möglich und ist im Bericht genannt (Task 3).
9. **Env-Name:** `MARKETING_ANZEIGE_URL` ist der Ursprung der Marketing-Oberfläche, so wie die App sie öffnet. Sales baut damit den Link, der Rowboat-Dienst prüft ihn damit (Task 6/9).

## Review Focus

1. **Ein Werk eines anderen Bereichs oder ein beendeter Auftrag** kommt in den Selbstlauf.
   - Erwartet: Die Arbeiter-Route `selbst` entscheidet nur für `an='marketing'`, `art='video'` und nicht beendete Aufträge, sonst 404/409 ohne Änderung.
   - Test: `test_selbst_nur_fuer_marketing_video` (Task 3); verify 112.3 (Task 1).
2. **Das Rohvideo ist zusammengefügt, Felix hat noch nicht „Fertig“ gesagt.**
   - Erwartet: Der Auftrag bleibt `werkbank`. `video_an_sales` mit veralteter oder falscher Fassung ändert nichts.
   - Test: verify 112.5/112.6 (Task 1); `test_an_sales_alte_fassung_409` (Task 3).
3. **In Sales ist ein Entwurf gesendet, Felix drückt danach in Marketing „Verbessern“, „Ganz neu“, „Öffnen“, „Eigener Text“ oder „Fertig“.**
   - Erwartet: Alles gesperrt mit dem Satz „Schon gesendet …“, nichts geändert.
   - Test: verify 112.12 (Task 2); `test_gesendet_sperrt_alle_aenderungen` (Task 3); `test_seite_gesendet_ohne_knoepfe` (Task 5).
4. **Ein Werk hängt in einer Schleife:** Die Prüfung scheitert immer wieder und kostet Aufrufe.
   - Erwartet: Bei Erreichen des Deckels ein Hinweis und keine weiteren Modellaufrufe dieser Fassung, Rendern und Zusammenfügen gehen weiter. Nach „Verbessern“ geht es wieder.
   - Test: `test_deckel_haelt_texte_an_rendert_weiter`, `test_nach_verbessern_wieder_frei` (Task 4).
5. **Rowboat schickt dasselbe Konzept zweimal, oder Sales ist bei der Annahme kurz gestört.**
   - Erwartet: Solange der erste Auftrag läuft, kein zweiter (409 mit Link). Eine Störung lässt die Zeile `offen` (503) und der nächste Bote-Takt holt sie nach. Eine Ablehnung wird `verworfen`.
   - Test: `test_annahme_doppelt_409_mit_link`, `test_annahme_stoerung_bleibt_offen_503`, `test_bote_holt_offene_uebergaben_nach` (Task 6).

## File Structure

| Datei | Aufgabe |
|---|---|
| **vibemind-os** | |
| `spaces/marketing/db/112_video_selbstlauf.sql` (neu) | Spalten `wunsch_entwurf`, `aufrufe_basis`, `alte_szenen`, `variante_ab`. Funktionen `_video_gesendet`, `video_selbst_entscheiden`, `video_an_sales`, `video_szene_wunsch_entwurf`, `video_szene_neu_mit_wunsch`, `video_verbessern`, `video_ganz_neu`, `video_hf_abschalten`. Ersetzt `video_entscheiden`, `video_fertig_setzen`, `_video_werk_json`, `auftrag.sales_stand_setzen` |
| `spaces/marketing/db/verify_112.sql` (neu) | Proben 112.n in ROLLBACK |
| `spaces/marketing/tests/hilfen/unterbau_112.sql` (neu) | Rollen und Stub-Schemas für den Wegwerf-Lauf 096 … 112 |
| `spaces/marketing/tests/test_migration_112.py` (neu) | statisch + live (Wegwerf-Postgres) |
| `spaces/marketing/api/werkbank.py` | Arbeiter-Route `selbst`; Pult-Routen `wunsch-entwurf`, `verbessern`, `ganz-neu`, `an-sales`; `pult_werk` + `gesendet`/`kein_kanal`; Sperre bei gesendet |
| `spaces/marketing/workers/werkbank_api.py` | `WerkbankApi.selbst` |
| `spaces/marketing/workers/werkbank_arbeiter.py` | Selbstentscheid, Nachholen, Deckel, Higgsfield → Blende, `hf_stellen` weg |
| `spaces/marketing/api/oberflaeche/daten.py` | `werk_wunsch_entwurf`, `werk_verbessern`, `werk_ganz_neu`, `werk_an_sales` |
| `spaces/marketing/api/oberflaeche/werkbank_pruefen.py` | Radios weg, Wunschfeld je Szene, Knöpfe, Sperren, Hinweise |
| `spaces/marketing/api/oberflaeche/werkbank_abgabe.py` | `/abgabe` → `/verbessern`, `/wuensche` speichert Entwürfe, `/ganz-neu`, `/an-sales`; kein Schalter |
| `spaces/marketing/api/oberflaeche/werkbank_pruefen.js` | Zählung der Radios weg |
| `spaces/marketing/api/oberflaeche/werkbank.py` | `uebergaben_abschnitt`/`_uebergabe_karte` weg, kein Schalter |
| `spaces/marketing/api/oberflaeche/huelle.py`, `marken_liste.py` | Menüzahl und `uebergaben_lesen`-Aufrufe weg |
| `spaces/marketing/api/oberflaeche/__init__.py` | Routen |
| `spaces/marketing/scripts/werkbank_hf_abschalten.py` (neu) | Einmal-Skript: Liste, auf `--ausfuehren` umstellen |
| `spaces/rowboat/deploy/headless/auftraege/server.py` (+ `README` im selben Ordner) | `angelegt`, `MARKETING_ANZEIGE_URL` |
| `spaces/rowboat/rowboat/apps/x/packages/core/src/runtime/assembly/skills/konzept/skill.ts` (+ `skill.test.ts`) | Abschnitt „Handing over to the Werkbank“ |
| `docs/operations/2026-12-10-werkbank-selbstlauf-ausrollen.md` (neu) | Ausroll-Liste (Task 12) |
| **sales-claw** (`sales-mcp/`) | |
| `video_uebergabe.py` | `Anlage`, Doppelschutz über laufende Aufträge, `bestaetigen(…, ablehnung_verwirft, alter_egal)`, `nachholen` |
| `ui_auftraege_api.py` | sofort bestätigen, Antwort `angelegt` |
| `auftrag_bote.py` | Video → Entwürfe, Kein-Kanal-Rückweg, Abräumen bei `werkbank`, `gesendet`, Nachholen je Takt |
| `medien.py`, `ui.py` (`medien_datei`) | `werkbank_video`; Werkbank-Video als Anhang und Vorschau |
| `auftrag_meldung.py` | Rohvideo-Meldung, Endtext ohne Sales-Werkbank-Link |
| `ui_werkbank.py` (weg), `ui.py`, `ui_reels.py`, `ui_freigabe_eingang.py` | Entfernen laut Spec 5.5 |
| `uebergaben_nachholen.py` (neu) | Einmal-Skript Nachholung |
| `tests/…` | siehe Tasks |
| **App** (`electron-app/`) | |
| `external-spaces.js`, `external-spaces.test.js`, `rowboat-link-reiter.test.js`, `../.env.example` | `pathsEnv: 'MARKETING_UI_PATHS'` |

---

### Task 0: Arbeitsbäume, Wegwerf-Datenbank, Ausgangslage

**Files:** keine Codeänderung. Notiz unter `C:/Users/User/AppData/Local/Temp/wb-ausgangslage.txt`, nicht im Repo.

**Interfaces:**
- Produces: Arbeitsbäume `wt-sc-werkbank-selbstlauf` und `wt-app-werkbank-selbstlauf`; Wegwerf-Postgres für Sales auf `127.0.0.1:55433`; Liste der schon vorher roten Tests je Suite.

- [ ] **Step 1: Claim prüfen.** WORKBOARD-Zeile `cc-werkbank-selbstlauf` lesen. Sie nennt den Arbeitsbereich. Liegt ein fremder Claim auf denselben Dateien, stoppen und fragen.
- [ ] **Step 2: Sales-Arbeitsbaum.** Im Submodul `C:/Users/User/Desktop/Vibemind_V1/vibemind-os/spaces/sales-claw` NUR lesend `git fetch origin` ausführen, dann `git worktree add -b cc/werkbank-selbstlauf C:/Users/User/ClaudeWork/wt-sc-werkbank-selbstlauf origin/feat/stufe-1-fundament`. Danach `git -C <neu> log -1` zeigen: `a8cac2f` oder neuer. Ist es neuer, den Kopf notieren. Der Arbeitsbaum des Submoduls bleibt unberührt, es entsteht nur ein neuer Zweig.
- [ ] **Step 3: App-Arbeitsbaum.** `git -C C:/Users/User/ClaudeWork/vibemind-betrieb/voice worktree add -b cc/werkbank-selbstlauf C:/Users/User/ClaudeWork/wt-app-werkbank-selbstlauf origin/main` ausführen, dann `git log -1` zeigen (`68befff` oder neuer). Kein `node_modules` per Junction verlinken. Das Entfernen eines Arbeitsbaums folgt Junctions.
- [ ] **Step 4: Wegwerf-Postgres für Sales.**
  - Erst `docker image ls pgvector/pgvector` ausführen. Fehlt das Image `pg16`, Felix fragen, bevor es gezogen wird.
  - Prüfen, dass der Port frei ist: `Get-NetTCPConnection -LocalPort 55433 -ErrorAction SilentlyContinue` muss leer sein.
  - Container starten: `docker run -d --rm --name wb-sales-test-pg -e POSTGRES_PASSWORD=ci -p 127.0.0.1:55433:5432 pgvector/pgvector:pg16`.
  - Schema wie `.github/workflows/tests.yml`, Job `container-suite`, einspielen, mit `psql` aus `C:/Program Files/PostgreSQL/16/bin` und der URL `postgresql://postgres:ci@127.0.0.1:55433/postgres`:
    - Schema `extensions` und `vector`/`pgcrypto`/`pg_trgm`
    - `db/provision.sql`, `compliance-test.sql`
    - `kalender-verbinden.sql -v schema=sales_test -v besitzer=felix`
    - `post-sammelstelle.sql`, `freigabe-eingang.sql`
    - `video-uebergabe.sql` ×2
    - Rolle `abrechnung_dienst`, dann `abrechnung-bruecke.sql`
    - `angebot-versand.sql` ×2
  - Die Befehle genau aus der Workflow-Datei übernehmen, nicht frei nachbauen.
- [ ] **Step 5: Sales-Ausgangslage.** In `<sc>/sales-mcp`:
  - Env: `SALES_DB_SCHEMA=sales_test`, `SALES_DB_URL=postgresql://postgres:ci@127.0.0.1:55433/postgres`, `SALES_TEST_AUFTRAG_STANDIN=1`, `SALES_TEST_ABRECHNUNG_BRUECKE=1`.
  - Lauf: `$PY -m pytest tests/ -q --tb=line $PT`. Rote Tests mit Namen notieren.
  - Fehlen Pakete aus `requirements.txt` im venv (Importfehler), stoppen und fragen. Nicht selbst installieren.
- [ ] **Step 6: Marketing- und Rowboat-Ausgangslage.**
  - Lauf aus `wt-werkbank-selbstlauf`: `$PY -m pytest spaces/marketing/tests spaces/marketing/workers/tests spaces/rowboat/tests/test_auftraege_server.py -q --tb=line $PT -m "not browser"`, mit `MARKETING_TEST_PG_BIN` gesetzt. Rote Tests notieren.
  - Laufen alle Dateien gemeinsam zu lange oder gegenseitig störend, je Datei laufen lassen (wie cc-messbarkeit).
- [ ] **Step 7: App-Ausgangslage.**
  - In `wt-app…/electron-app`: `node --test external-spaces.test.js rowboat-link-reiter.test.js`.
  - Scheitert ein `require` an fehlendem `node_modules`, das notieren. Nichts installieren.
  - Rowboat-Fähigkeit: Gibt es im vibemind-os-Arbeitsbaum unter `spaces/rowboat/rowboat/apps/x/` kein `node_modules`, ist `skill.test.ts` nicht ausführbar. Notieren.
- [ ] **Step 8:** Kein Commit. Die Ausgangslage geht in den Schlussbericht (Task 12).

---

### Task 1: Migration 112, Teil A – Selbstlauf, Rohvideo bleibt, an Sales, Sales-Rückweg, Higgsfield aus

**Files:**
- Create: `spaces/marketing/db/112_video_selbstlauf.sql`, `spaces/marketing/db/verify_112.sql`, `spaces/marketing/tests/hilfen/unterbau_112.sql`, `spaces/marketing/tests/test_migration_112.py`

**Interfaces:**
- Produces (Spalten):
  - `video_werke.aufrufe_basis int NOT NULL DEFAULT 0`
  - `video_werke.alte_szenen jsonb NOT NULL DEFAULT '[]'`
  - `video_werke.variante_ab int NOT NULL DEFAULT 0`
  - `video_szenen.wunsch_entwurf text` mit CHECK `length <= 2000`
  - Alle Spalten legt Teil A an, Teil B nutzt sie.
- Produces (SQL):
  - `marketing._video_gesendet(p_auftrag uuid) RETURNS boolean`: Auftrag `fertig` ODER `ergebnis->>'gesendet' = 'true'`.
  - `marketing.video_selbst_entscheiden(p_auftrag uuid) RETURNS int`: Zahl der entschiedenen Vorschläge.
  - `marketing.video_an_sales(p_auftrag uuid, p_fassung int) RETURNS boolean`.
  - `marketing.video_hf_abschalten(p_auftrag uuid) RETURNS jsonb`: `{"szenen": n, "clips": m, "bestellt": k}`.
  - Ersetzt:
    - `video_entscheiden(text, text, text)`: Weg `selbst`; neue Szenen mit `variante = variante_ab`.
    - `video_fertig_setzen(uuid, jsonb)`: ohne `stand_setzen`.
    - `_video_werk_json(uuid)`: + `aufrufe_basis`, + `gesendet`.
    - `auftrag.sales_stand_setzen(...)`: Video + `('erzeugt','werkbank')`.
- Produces (Python): `test_migration_112.py` mit Modul-Fixture `pg` (Wegwerf-Lauf, Muster `test_migration_110.py`). Teil B hängt Tests daran an.

- [ ] **Step 1: Vorbilder lesen.**
  - `db/099_video_werkbank.sql`: Tabellen Z. 10–95, `video_entscheiden` Z. 339–433, `video_szene_oeffnen` Z. 586–614, `video_vorschlaege_lebend` Z. 721–741, Rechte am Ende.
  - `db/102_video_hf_clips.sql`: Tabelle `video_hf_clips`, `_video_hf_blockiert`, `_video_werk_json` Z. 158, `video_fertig_setzen` Z. 230–264.
  - `db/098_auftragsbuch_video.sql`: `stand_setzen`, `sales_stand_setzen` Z. 186–199.
  - `db/106_video_text_selbst.sql`: Kopf, Sperrfolge, REVOKE.
  - `db/110_chat_merkzettel.sql`, `verify_110.sql`, `tests/test_migration_110.py`, `tests/hilfen/unterbau_110.sql`, `scripts/migration_probe.py` (`zusammensetzen`).
  - Mit `git grep -l "video_\|auftrag\." spaces/marketing/db/1[0-9][0-9]_*.sql` feststellen, welche Migrationen 096 … 110 der Wegwerf-Lauf in welcher Reihenfolge braucht. Die RUNBOOK-Kopfzeilen nennen die Kette.
- [ ] **Step 2: Nummer prüfen** (siehe Global Constraints). Ergebnis in die Commit-Nachricht.
- [ ] **Step 3: Fehlschlagende Tests schreiben** (`test_migration_112.py`).
  - Statische Tests (laufen immer):
    - `test_kopf_und_regel`: Datei beginnt mit `-- RUNBOOK: nach 110 (unabhängig von 111). Idempotent, eine Transaktion. Danach verify_112 (in ROLLBACK).`; zweite Zeile `-- 096, 098, 099 und 102 nie erneut einspielen ohne danach 112.`
    - `test_transaktion_und_lock_timeout`: `BEGIN;` und `SET LOCAL lock_timeout = '5s';` am Anfang, `COMMIT;` am Ende.
    - `test_revoke_je_neuer_funktion`: für jede Signatur aus `NEU` genau ein `REVOKE ALL ON FUNCTION … FROM PUBLIC`.
    - `test_kein_video_py_server_py`: Diff des Zweigs gegen `ebef1a99` nennt weder `api/video.py` noch `api/server.py`; per `git diff --name-only`.
  - Live-Teil (`skipif(not os.environ.get(BIN_NAME))`). Die Modul-Fixture spielt in dieser Reihenfolge ein:
    1. Unterbau
    2. die nötigen Migrationen 096 … 110
    3. 112 zweimal (wiederholbar)
    4. `verify_112` in ROLLBACK

    Jeder Test läuft in eigener Transaktion mit ROLLBACK. Die Tests:
    - `test_verify_112_laeuft`
    - `test_selbst_wird_angenommen`: Vorschlag `wartend` → `video_entscheiden(k,'passt','selbst')` → `ok`, Stand `angenommen`, `abgehakt = false`.
    - `test_unbekannter_weg_abgelehnt`
    - `test_fertig_setzen_bleibt_auf_werkbank`: Auftrag bleibt `werkbank`, `video_fassung` +1, `ergebnis` trägt `datei`/`fassung`.
    - `test_an_sales_nur_aktuelle_fassung`
    - `test_sales_darf_erzeugt_nach_werkbank_nur_fuer_video`
    - `test_hf_abschalten`
- [ ] **Step 4: Rot prüfen.** `MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin" $PY -m pytest spaces/marketing/tests/test_migration_112.py -q $PT` → rot (Datei fehlt).
- [ ] **Step 5: Unterbau schreiben** (`unterbau_112.sql`).
  - Rollen (`sales_app`, `supabase_admin` usw.) und nur die Stub-Objekte, die 096 … 110 voraussetzen.
  - Vorbild `unterbau_110.sql`/`unterbau_103.sql`. Inhalt nicht erfinden: Was fehlt, zeigt der erste Lauf.
- [ ] **Step 6: Migration Teil A schreiben.**
  - Spalten per `ADD COLUMN IF NOT EXISTS`.
  - **`video_entscheiden`:** Den Körper aus 099 vollständig übernehmen. Erlaubte Wege sind (`rowboat`,`seite`,`selbst`). `selbst` behandelt den Endstand des Vorschlags wie `rowboat` (passt → `angenommen`).
    - Der Bote hakt solche Zeilen mit leerem Item-Schlüssel nur in der DB ab (`werkbank_bote.py` Regel 3). Ein schon gepostetes `offen` wird dort aus Rowboat entfernt.
    - Beim Anlegen der Szenen nach der Gliederung: `variante = v_w.variante_ab`.
  - **`video_fertig_setzen`:** Den Körper aus 102 übernehmen. `ergebnis_mischen(teil || {ki_hinweis, fassung})` bleibt, das Rohvideo braucht `datei`, `titel`, `fassung` im Ergebnis. Der Aufruf `auftrag.stand_setzen(…,'werkbank','erzeugt')` fällt weg. Steht der Auftrag nicht auf `werkbank`, ist das Ergebnis `false` wie heute.
  - **`video_an_sales(p_auftrag, p_fassung)`:** Werk und Auftrag `FOR UPDATE`. Nur `true`, wenn alles gilt:
    - Auftrag `werkbank`, `art = 'video'`
    - `video_veraltet` nicht true
    - `video_fassung = p_fassung > 0`, `video_datei` gesetzt
    - `alle_fertig`, `_video_hf_blockiert` false
    - nicht `_video_gesendet`

    Dann `ergebnis_mischen({"kein_kanal": null, "kein_kanal_fassung": null})` und `auftrag.stand_setzen(p_auftrag,'werkbank','erzeugt')`.
  - **`video_selbst_entscheiden(p_auftrag)`:**
    - Nur für `auftrag.auftraege` mit `an='marketing'`, `art='video'` und Stand in (`in_arbeit`,`werkbank`), sonst 0.
    - Lebende Vorschläge (`wartend`,`offen`) `FOR UPDATE` lesen, Gliederung zuerst, dann nach `nr`. Je Kennung `video_entscheiden(k,'passt','selbst')`, `ok`-Zeilen zählen.
  - **`_video_werk_json`:** Aus 102 übernehmen und `aufrufe_basis` sowie `gesendet` (`_video_gesendet`) anhängen. `alte_szenen` NICHT ausgeben. `wunsch_entwurf` kommt über `to_jsonb(s)` von selbst.
  - **`auftrag.sales_stand_setzen`:** Aus 098 übernehmen, Liste der Video-Paare + `('erzeugt','werkbank')`. Den Kommentar anpassen: Kein Kanal nimmt das Video, Rückgabe an die Werkbank.
  - **`video_hf_abschalten(p_auftrag)`:**
    - Werk `FOR UPDATE`.
    - Szenen mit `uebergang = 'higgsfield'` → `blende`.
    - `video_hf_clips` in (`vorgeschlagen`,`freigegeben`) → `verworfen`, ihre lebenden Vorschläge schließen wie in 106.
    - `bestellt` nur zählen (nicht anfassen), damit ein laufender Auftrag bei Higgsfield nicht verloren geht.
    - Lag schon ein Video vor (`video_fassung > 0`) und wurde etwas umgestellt: `video_veraltet = true`.
  - REVOKE für die neuen Funktionen. Die ersetzten behalten ihre Rechte.
- [ ] **Step 7: `verify_112.sql` Teil A** (Stil `verify_110.sql`, eigene Probezeilen, `RAISE EXCEPTION '112.n: …'`):
  - 112.1: Spalten da.
  - 112.2: `selbst` → `angenommen`.
  - 112.3: `video_selbst_entscheiden` = 0 für `art='reel'`, für `an<>'marketing'` und für Auftrag `fertig`.
  - 112.4: Nach der Gliederung entstehen Szenen mit `variante = variante_ab`.
  - 112.5: `video_fertig_setzen` lässt `werkbank`.
  - 112.6: `video_an_sales` lehnt ab bei veraltet, falscher Fassung, Fassung 0, `gesendet` und Stand `erzeugt`; nimmt die aktuelle Fassung.
  - 112.7: `sales_stand_setzen` `erzeugt→werkbank` ist true für Video und false für `werkbank→erzeugt`.
  - 112.8: `video_hf_abschalten` stellt um und lässt `bestellt` stehen.
- [ ] **Step 8: Grün prüfen.** Gleicher Befehl wie Step 4 → grün, auch der doppelte Lauf von 112.
- [ ] **Step 9: Commit (vibemind-os).** `feat(werkbank): Migration 112 Teil A – Weg selbst, Rohvideo bleibt in Marketing, video_an_sales, Rueckweg kein Kanal`

---

### Task 2: Migration 112, Teil B – Wunsch-Entwurf, Verbessern, Ganz neu, Sperre nach dem Senden

**Files:**
- Modify: `spaces/marketing/db/112_video_selbstlauf.sql` (anhängen vor `COMMIT;`), `verify_112.sql`, `tests/test_migration_112.py`

**Interfaces:**
- Consumes: Spalten und `_video_gesendet` aus Task 1.
- Produces (SQL):
  - `marketing.video_szene_wunsch_entwurf(p_szene uuid, p_text text) RETURNS boolean`: jeder Stand; leer oder nur Leerraum → NULL; > 2000 Zeichen → false; Auftrag beendet oder gesendet → false.
  - `marketing.video_szene_neu_mit_wunsch(p_szene uuid, p_wunsch text) RETURNS boolean`
  - `marketing.video_verbessern(p_auftrag uuid) RETURNS jsonb`: `{"ok": bool, "szenen": n}`
  - `marketing.video_ganz_neu(p_auftrag uuid, p_wunsch text) RETURNS boolean`

- [ ] **Step 1: Vorbilder lesen.**
  - 106 (`video_szene_text_selbst`: Sperrfolge erst lebende Vorschläge, dann Szene; Schließen der Vorschläge; Rückweg auf `werkbank`).
  - 099 `video_szene_oeffnen`, `video_szene_wunsch`, `video_gliederung_wunsch`, `_video_wunsch_anhaengen`, Clip-Tor von `video_entscheiden` (`rueckgabe_von='clip'`).
  - 102 `video_szene_text_setzen` (Variante +1 und Clip leeren bei `rueckgabe_von='clip'`).
- [ ] **Step 2: Fehlschlagende Live-Tests anhängen:**
  - `test_wunsch_entwurf_jeder_stand_und_leeren`
  - `test_neu_mit_wunsch_je_stand` (parametrisiert über `geplant`, `text_wartet`, `text_ok`, `wird_erzeugt`, `clip_wartet`, `fertig`; erwartet `rueckgabe_von` und Stand, siehe Step 3)
  - `test_verbessern_wendet_alle_an_und_leert`
  - `test_ganz_neu_sichert_loescht_und_neue_szenen_entstehen`
  - `test_gesendet_sperrt` (alle vier Funktionen und `video_an_sales` → false, nichts geändert)
- [ ] **Step 3: Funktionen schreiben.**
  - **`video_szene_neu_mit_wunsch`:** Sperrfolge wie 106. Wunsch 1..2000 Zeichen nach `btrim`. Gilt nur bei Auftrag in (`in_arbeit`,`werkbank`,`erzeugt`,`wartet_freigabe`) und nicht gesendet.
    - Stand `geplant`: nur `wunsch`.
    - `text_wartet`/`text_ok`: `rueckgabe_von='text'`, Stand `geplant`.
    - `wird_erzeugt`/`clip_wartet`/`fertig`: `rueckgabe_von='clip'`, Stand `geplant`.
    - Immer: `wunsch = p_wunsch`, `wuensche = _video_wunsch_anhaengen(wuensche, p_wunsch, 'text')`, `aufgegeben`, `fehler`, `vergeben_bis` = NULL.
    - Lebende Vorschläge der Szene schließen wie 106.
    - War die Szene `fertig`: `video_veraltet = true`, `video_fehler = NULL`, Auftrag ≠ `werkbank` → `auftrag.stand_setzen(…,'werkbank')`, bei false eine Ausnahme (wie `video_szene_oeffnen`).
    - Am Ende `_video_zaehlen`.
  - **`video_verbessern`:**
    - Werk `FOR UPDATE`, gesendet → `{"ok": false}`.
    - Je Szene mit `wunsch_entwurf` (nach `nr`): `video_szene_neu_mit_wunsch(id, wunsch_entwurf)`. Bei false ein `RAISE` mit Szenennummer, das macht die ganze Funktion atomar. Danach `wunsch_entwurf = NULL`.
    - Anschließend `aufrufe_basis = aufrufe`, auch bei 0 Szenen. Ergebnis `{"ok": true, "szenen": n}`.
  - **`video_ganz_neu`:**
    - Wunsch 1..2000 Pflicht. Nicht gesendet, Auftrag nicht beendet.
    - Sperrfolge: lebende Vorschläge des Auftrags → Werk → Szenen.
    - Lebende Vorschläge schließen.
    - Sichern: `alte_szenen = alte_szenen || jsonb_build_array({"gliederung_fassung", "am", "szenen": [to_jsonb(s) …], "hf_clips": [to_jsonb(h) …]})`.
    - `variante_ab = max(variante)+1`.
    - `UPDATE video_vorschlaege SET szene = NULL WHERE auftrag = … AND szene IS NOT NULL`. `video_vorschlaege_lebend` nutzt einen LEFT JOIN, das ist geprüft.
    - `DELETE` der `video_hf_clips` und der `video_szenen` des Auftrags.
    - Gliederung: `gliederung_stand='geplant'`, `gliederung_fassung+1`, `gliederung_wunsch = p_wunsch`, `gliederung_wuensche` anhängen (Tor `gliederung`), `gliederung_aufgegeben = NULL`. `gliederung` bleibt als Vorlage für das Modell.
    - `video_veraltet = (video_fassung > 0)`, `video_fehler = NULL`, `aufrufe_basis = aufrufe`.
    - Auftrag ≠ `werkbank` → zurück wie oben.
  - **`video_szene_wunsch_entwurf`:** nur die Spalte setzen, löst nichts aus.
- [ ] **Step 4: `verify_112.sql` Teil B:**
  - 112.9: Wunsch-Entwurf.
  - 112.10: `neu_mit_wunsch` je Stand, inklusive Rückweg von `erzeugt`.
  - 112.11: Verbessern ist atomar (eine kaputte Szene → nichts geändert, Entwürfe stehen noch).
  - 112.12: Gesendet sperrt alles.
  - 112.13: Ganz neu sichert, löscht und setzt die Gliederung auf `geplant`. Danach legt `video_gliederung_setzen` und `video_entscheiden(…,'passt','selbst')` frische Szenen mit `variante = variante_ab` an.
  - 112.14: Die Wunsch-Historie der Gliederung enthält den Wunsch.
- [ ] **Step 5: Grün prüfen** (Befehl aus Task 1 Step 4).
- [ ] **Step 6: Commit.** `feat(werkbank): Migration 112 Teil B – Wunsch-Entwurf, Verbessern, Ganz neu ab Gliederung, Sperre nach dem Senden`

---

### Task 3: API – Arbeiter-Route `selbst`, Pult-Routen, Sperre

**Files:**
- Modify: `spaces/marketing/api/werkbank.py` (Arbeiter-Route nach `aufruf`; Pult-Routen nach `pult_text_selbst`; `_werk` und `pult_werk` erweitern); `spaces/marketing/workers/werkbank_api.py`; `spaces/marketing/api/oberflaeche/daten.py`
- Test: `spaces/marketing/tests/test_werkbank_api.py` (anfügen), Test des Clients in `spaces/marketing/workers/tests/` (Datei der vorhandenen `WerkbankApi`-Tests, anfügen)

**Interfaces:**
- Consumes: SQL aus Task 1/2.
- Produces (Arbeiter):
  - `POST /api/werkbank/arbeiter/{aid}/selbst` (X-Bild-Key) → `{"entschieden": n}`.
  - 404, wenn der Auftrag nicht `an='marketing'`/`art='video'` ist (Prüfweg wie die Nachbarrouten).
  - Python: `arbeiter_selbst(aid: str, x_bild_key)`.
  - Client: `WerkbankApi.selbst(aid: str) -> int`.
- Produces (Pult, Körper immer mit `{mandant, von}`):

  | Route | Körper (zusätzlich) | Antwort | 409-Satz |
  |---|---|---|---|
  | `POST /api/pult/werkbank/{aid}/szene/{nr}/wunsch-entwurf` | `text` (0..2000) | `{"ok": true}` | „Der Wunsch kann gerade nicht gespeichert werden“ |
  | `POST …/{aid}/verbessern` | – | `{"szenen": n}` | „Das Video kann gerade nicht verbessert werden“ |
  | `POST …/{aid}/ganz-neu` | `wunsch` (1..2000) | `{"ok": true}` | „Das Video kann gerade nicht neu begonnen werden“ |
  | `POST …/{aid}/an-sales` | `fassung` (int ≥ 1) | `{"ok": true}` | „Das Rohvideo ist nicht mehr aktuell. Bitte die Seite neu laden.“ |

- Produces: `pult_werk` liefert zusätzlich `"gesendet": bool` und `"kein_kanal": str | null`. Der Satz kommt aus `ergebnis->>'kein_kanal'`, nur wenn `ergebnis->>'kein_kanal_fassung'` = `video_fassung`.
- Produces: `GESENDET_SATZ = "Schon gesendet. Dieses Video lässt sich nicht mehr ändern; eine neue Fassung wäre ein neuer Auftrag."`
  - Antwort 409 mit diesem Satz auf `pult_oeffnen`, `pult_text_selbst`, `pult_nochmal`, `pult_neu_bauen`, `verbessern`, `ganz-neu`, `an-sales`, wenn `marketing._video_gesendet(aid)`.
  - Gelesen in derselben Anfrage vor dem Schreiben.
- Produces (`daten.py`, Muster `werk_text_selbst`):
  - `werk_wunsch_entwurf(mandant, aid, nr, text) -> dict`
  - `werk_verbessern(mandant, aid) -> dict`
  - `werk_ganz_neu(mandant, aid, wunsch) -> dict`
  - `werk_an_sales(mandant, aid, fassung) -> dict`
  - Fehler über `DatenFehler` wie die Nachbarn.

- [ ] **Step 1: Vorbilder lesen.** In `api/werkbank.py`:
  - die Helfer `_werk`, `_kopf`, `_text`, `_ganz`, `_pult_werk`, `_szene_id`
  - die Routen `aufruf`, `fertig` (Z. 442), `pult_werk` (Z. 983), `pult_oeffnen`, `pult_text_selbst`
  - wie die Arbeiter-Routen `AN`/`ART` prüfen

  Dazu `workers/werkbank_api.py` (`_anfrage`, `aufruf`), `daten.py` (`werk_text_selbst`) und in `tests/test_werkbank_api.py` die Konstanten `AID`, `SID`, `PW`, `KOPF_OK` sowie die Fixtures `db`, `c`.
- [ ] **Step 2: Fehlschlagende Tests** (Muster `db.antworten`/`db.sql`):
  - `test_selbst_ruft_die_funktion`: SQL enthält `marketing.video_selbst_entscheiden(`, Antwort `{"entschieden": 2}`.
  - `test_selbst_nur_fuer_marketing_video`: fremder Auftrag → 404, kein Schreib-SQL.
  - `test_selbst_ohne_schluessel_401`
  - `test_wunsch_entwurf_speichert_und_leert` (leerer Text erlaubt)
  - `test_wunsch_entwurf_2001_zeichen_422_vor_db`
  - `test_verbessern_liefert_szenenzahl`
  - `test_ganz_neu_braucht_wunsch_422`
  - `test_an_sales_ruft_mit_fassung`
  - `test_an_sales_alte_fassung_409` (Funktion liefert false → 409 mit dem Satz aus der Tabelle)
  - `test_gesendet_sperrt_alle_aenderungen` (parametrisiert über die sieben Routen: `_video_gesendet` → true ⇒ 409 `GESENDET_SATZ`, keine Schreibfunktion im SQL)
  - `test_pult_werk_liefert_gesendet_und_kein_kanal` (mit passender und mit alter `kein_kanal_fassung`)
  - Für den Client: `test_werkbank_api_selbst` (POST auf `/{aid}/selbst`, liefert int)
- [ ] **Step 3: Rot prüfen.** `$PY -m pytest spaces/marketing/tests/test_werkbank_api.py spaces/marketing/workers/tests -q $PT` → neue Tests rot.
- [ ] **Step 4: Umsetzen.**
  - Alle Formprüfungen vor dem ersten DB-Zugriff.
  - Schreiben nur über `_schreiben(lambda: f"SELECT marketing.<f>(…) AS x")`, Werte über `lit`.
  - Die Sperre als kleiner Helfer `_gesendet(aid) -> bool`.
  - `_werk` liest zusätzlich `ergebnis->'kein_kanal'` und `ergebnis->'kein_kanal_fassung'`.
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl → grün. Dazu `tests/test_oberflaeche_werkbank*.py` laufen lassen, die Oberfläche darf noch nichts brechen.
- [ ] **Step 6: Commit.** `feat(werkbank): API fuer Selbstlauf, Wunsch-Entwurf, Verbessern, Ganz neu, an Sales und Sperre nach dem Senden`

---

### Task 4: Arbeiter – selbst entscheiden, nachholen, Deckel, ohne Higgsfield

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`
- Test: `spaces/marketing/workers/tests/test_werkbank_arbeiter.py`
  - Die HF-Tests um Z. 1476–1528 (`test_mit_einstellung_bekommt_die_erste_szene_jeder_weiteren_stufe_higgsfield`, `test_hf_stellen`) ersetzen.
  - `FakeApi` bekommt `selbst`.

**Interfaces:**
- Consumes: `WerkbankApi.selbst(aid) -> int` (Task 3); Werk-JSON mit `aufrufe`, `aufrufe_basis`, `gliederung_fassung` (Task 1).
- Produces:
  - `aufruf_grenze(szenen: int) -> int` = `ceil(szenen / BLOCK) * 3 + 2 + szenen`. Vor der Gliederung gilt `szenen = video_texte.SZENEN_MAX`.
  - `class GrenzeErreicht(Exception)`
  - `_Lauf.selbst(aid: str) -> int`: Ein `ApiFehler` 404/409 ergibt 0, andere werden geloggt und ergeben 0, damit kein Takt abbricht.
  - `SATZ_DECKEL = "Für diese Fassung sind alle Modell-Aufrufe verbraucht. Weiter geht es mit „Verbessern“ oder „Ganz neu ab Gliederung“."`
  - Hinweis-Schlüssel `deckel_f{gliederung_fassung}_b{aufrufe_basis}`.

- [ ] **Step 1: Vorbilder lesen.**
  - `_Lauf` (`gezaehlt`, `hinweis`, `aufgeben`, `budget`), `BudgetErschoepft` und seine Behandlung in `ein_durchlauf`
  - `_fragen_lesen` (zählt jeden Versuch), `_gliederung` (Z. 291) mit Bedingung 1:1
  - `_gliederung_speichern` (Z. 340), `_szenen_fragen` (Z. 383)
  - `hf_stellen` (Z. 413), `_abgeben` (Z. 423–434), `_texte` (Z. 499), `_fertig` (Z. 742), `ein_durchlauf` (Z. 772)
  - in den Tests `FakeApi`, `Fragen`, `werk()`, `szene_dict()`
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_nach_gliederung_entscheidet_er_selbst`: Reihenfolge der Rufe `gliederung` → `selbst`.
  - `test_nach_szenentext_und_clip_entscheidet_er_selbst`
  - `test_takt_beginnt_mit_nachholen`: `selbst` für jedes Werk aus `arbeit()` vor dem ersten Modellaufruf. Liefert es > 0, wird `arbeit()` neu gelesen.
  - `test_selbst_fehler_bricht_den_takt_nicht_ab`
  - `test_aufruf_grenze`: 15 → 23, 8 → 13, 10 → 15.
  - `test_deckel_haelt_texte_an_rendert_weiter`: `aufrufe - aufrufe_basis = grenze`.
    - Kein `Fragen`-Aufruf.
    - Hinweis `SATZ_DECKEL` genau einmal je Schlüssel.
    - Eine Szene in `text_ok` wird trotzdem gerendert, `_fertig` fügt zusammen.
  - `test_deckel_zaehlt_auch_den_laufenden_takt`: Grenze minus 1, zwei Blöcke nötig → nur ein Aufruf.
  - `test_nach_verbessern_wieder_frei`: `aufrufe_basis = aufrufe` → fragt wieder.
  - `test_higgsfield_wird_blende_auch_mit_alter_einstellung`: `WERKBANK_HF_UEBERGAENGE=stufen` gesetzt, Szene mit `uebergang='higgsfield'` → `szene_text` bekommt `blende`.
  - `test_erste_gliederung_eins_zu_eins_nur_fassung_null`
  - `test_ganz_neu_schreibt_gliederung_mit_modell`: `gliederung_fassung=1`, Wunsch gesetzt, `gliederung` vorhanden → `Fragen` gerufen mit vorheriger Gliederung, `gliederung_aus_konzept` nicht.
- [ ] **Step 3: Rot prüfen.** `$PY -m pytest spaces/marketing/workers/tests/test_werkbank_arbeiter.py -q $PT`
- [ ] **Step 4: Umsetzen.**
  - `hf_stellen` und das Lesen der Env entfernen. In `_abgeben` gilt: `uebergang = "blende" if szene["uebergang"] == "higgsfield" else szene["uebergang"]`.
  - Nach den erfolgreichen API-Rufen `gliederung`, `szene_text`, `szene_clip` jeweils `c.selbst(aid)`.
  - Am Anfang von `ein_durchlauf` nachholen (siehe Test).
  - Deckel: Vor jedem Modellaufruf (`_gliederung` Modellweg, `_szenen_fragen`, Einzelfrage bei `rueckgabe_von`) gilt: `int(werk["aufrufe"]) - int(werk.get("aufrufe_basis") or 0) + c.gezaehlt_fuer(aid) >= aufruf_grenze(n)` → `GrenzeErreicht`.
  - In `ein_durchlauf` wie `BudgetErschoepft` behandeln, aber nur das Werk überspringen und `_erzeugen`/`_fertig` weiterlaufen lassen. Hinweis über `c.hinweis(aid, schluessel, SATZ_DECKEL)`.
  - Die 1:1-Bedingung bleibt wörtlich. Der Test sichert sie nur ab.
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl, dazu `workers/tests` komplett.
- [ ] **Step 6: Commit.** `feat(werkbank): Arbeiter entscheidet selbst, holt nach, Deckel je Fassung, Higgsfield fest aus`

---

### Task 5: Prüfseite in Marketing

**Files:**
- Modify:
  - `spaces/marketing/api/oberflaeche/werkbank_pruefen.py`
  - `werkbank_abgabe.py`
  - `werkbank_pruefen.js`
  - `werkbank.py`
  - `huelle.py` (Menüzahl Z. 455–461, `uebergaben_lesen` Z. 444 und Aufruf Z. 556, `Kontext.uebergaben`, Texte `menue_uebergaben`)
  - `marken_liste.py` (Z. 353)
  - `__init__.py` (Routen Z. 109–117)
- Test:
  - `tests/test_oberflaeche_werkbank_pruefen.py`, `tests/test_oberflaeche_werkbank.py`
  - die Huelle-Tests, die die Menüzahl prüfen (per `git grep -n "menue_uebergaben\|uebergaben_lesen" spaces/marketing/tests`)
  - `tests/test_werkbank_pruefen_browser.py`: Test `test_zaehlung_folgt_den_markierungen` entfernen. Die übrigen bleiben `browser`-markiert und laufen nur, wenn Chromium lokal da ist.

**Interfaces:**
- Consumes: `daten.werk_*` aus Task 3; `werk.gesendet`, `kein_kanal` aus `pult_werk`.
- Produces (Routen unter `/oberflaeche`):

  | Route | Wirkung | Ergebnis |
  |---|---|---|
  | `POST /werkbank/{aid}/wuensche` | speichert `w-{nr}` als Entwurf | Umleitung mit Meldung „Wünsche gespeichert.“ |
  | `POST /werkbank/{aid}/verbessern` | speichert Entwürfe, übernimmt `t-{nr}` (eigener Text, über `werk_text_selbst`), dann `werk_verbessern` | Meldung „{n} Szenen werden mit deinen Wünschen neu gebaut.“ bzw. „Keine gespeicherten Wünsche – nichts zu verbessern.“; Teilfehler wie `_ergebnis` |
  | `POST /werkbank/{aid}/ganz-neu` | zweistufig, ohne Skript: ohne `bestaetigt=1` eine Bestätigungsseite mit dem Satz „Alle Szenen werden neu geschrieben und gerendert.“ und dem Wunsch versteckt; mit `bestaetigt=1` → `werk_ganz_neu` | Umleitung |
  | `POST /werkbank/{aid}/an-sales` | Feld `fassung` | Meldung „An Sales übergeben – wartet dort auf Senden.“ |

  `/abgabe` entfällt.
- Produces (Seite):
  - Je Szene `w-{nr}` (vorbelegt mit `wunsch_entwurf`) und `t-{nr}` wie bisher.
  - Keine Radios `u-*`, `ZAHLEN` fällt weg.
  - Knöpfe „Wünsche speichern“, „Verbessern“, „Ganz neu ab Gliederung“ (mit Wunschfeld `w-neu`), „Fertig, an Sales“. Letzterer nur, wenn `alle_fertig`, nicht veraltet, `video_fassung > 0`, `stand == "werkbank"`, nicht gesendet.
  - Stand `erzeugt`/`wartet_freigabe`: Zeile „An Sales übergeben – wartet dort auf Senden.“
  - `gesendet`: Zeile `GESENDET_SATZ`, keine ändernden Knöpfe.
  - `kein_kanal`: Hinweis mit dem Satz.
  - Deckel-Hinweis über die vorhandenen Hinweise des Werks.
- Produces (Satz bei eigener Text plus Wunsch in derselben Szene): „Szene {nr}: entweder eigener Text oder Wunsch – bitte eins davon leeren.“

- [ ] **Step 1: Vorbilder lesen.**
  - `werkbank_pruefen.py` (`TEXTE` Z. 41ff., `bedienung`, `_urteil_html`, `_selbst_html`, `szene_html`, `fuss_html`, `_fertig_html`, `_kleine_formulare`, `seite_bauen` mit `an = bestellen.an()` Z. 611)
  - `werkbank_abgabe.py` (`planen`, `_ausfuehren`, `_ergebnis`, `_anfang` Z. 311, `wuensche`)
  - `werkbank.py` (`uebergaben_abschnitt` Z. 268, `bauen` Z. 390, `_anfang` Z. 504, `szene_nochmal`, `neu_bauen`)
  - `werkbank_pruefen.js` (Radios Z. 78–153, Formularliste Z. 186)
  - `api/chat_lesen.py` Z. 317–333 nur lesen, NICHT ändern
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_seite_ohne_radios_mit_wunschfeld_und_entwurf`
  - `test_wuensche_speichern_ohne_schalter` (`MARKETING_BESTELLEN` nicht gesetzt → 303, `werk_wunsch_entwurf` je Szene gerufen)
  - `test_verbessern_ohne_schalter_und_reihenfolge` (Entwurf → eigener Text → verbessern)
  - `test_verbessern_text_und_wunsch_gleiche_szene_abgelehnt`
  - `test_verbessern_teilfehler_zeigt_kopierfelder`
  - `test_ganz_neu_fragt_erst_nach`
  - `test_ganz_neu_ohne_wunsch_abgelehnt`
  - `test_ganz_neu_bestaetigt_ruft_daten`
  - `test_fertig_knopf_nur_mit_aktuellem_rohvideo` (parametrisiert: veraltet, Fassung 0, Stand `erzeugt`, gesendet → kein Knopf)
  - `test_an_sales_zeigt_satz`
  - `test_seite_gesendet_ohne_knoepfe`
  - `test_kein_kanal_hinweis`
  - `test_nochmal_und_neu_bauen_ohne_schalter`
  - `test_uebersicht_ohne_uebergaben_abschnitt`
  - `test_menue_ohne_uebergaben_zahl`
  - `test_skript_ohne_radio_zaehlung` (statisch: `werkbank_pruefen.js` enthält kein `input[type=radio]` und kein `fetch`)
  - `test_texte_de_en_gleiche_schluessel`
- [ ] **Step 3: Rot prüfen.** `$PY -m pytest spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/tests/test_oberflaeche_werkbank.py -q $PT`
- [ ] **Step 4: Umsetzen.**
  - `bestellen.an()` aus `werkbank.py`, `werkbank_abgabe.py` und `werkbank_pruefen.py` entfernen, samt Text `aus` und `gesperrt`-Zeile.
  - `bestellen` selbst bleibt für Reels und Podcast unverändert.
  - `uebergaben_abschnitt`, `_uebergabe_karte`, `SALES_URL_ENV` nur entfernen, wenn nichts anderes sie braucht (`git grep`).
  - `huelle.uebergaben_lesen` und `Kontext.uebergaben` entfernen und beide Aufrufer anpassen. `daten.uebergaben` und `pult_uebergaben` bleiben, weil `chat_lesen` sie braucht.
  - Englische Texte zu jedem neuen Satz, sinngemäß:
    - „Wishes saved.“
    - „{n} scenes will be rebuilt with your wishes.“
    - „No saved wishes – nothing to improve.“
    - „All scenes will be rewritten and rendered.“
    - „Handed over to Sales – waiting there to be sent.“
    - „Already sent. This video can no longer be changed; a new version would be a new order.“
    - „Scene {nr}: either your own text or a wish – please clear one.“
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl plus `$PY -m pytest spaces/marketing/tests -q $PT -m "not browser"` (oder je Datei). Keine neuen Roten gegenüber Task 0.
- [ ] **Step 6: Commit.** `feat(werkbank): Pruefseite mit Wunsch-Entwuerfen, Verbessern, Ganz neu, Fertig an Sales; ohne Kosten-Schalter und Uebergaben`

---

### Task 6: Sales – Annahme ohne Klick, Doppelschutz, Nachholen

**Files:**
- Modify: `sales-mcp/video_uebergabe.py`, `sales-mcp/ui_auftraege_api.py`, `sales-mcp/auftrag_bote.py` (nur der Aufruf von `nachholen` je Takt)
- Test: `sales-mcp/tests/test_video_uebergabe.py`, `test_video_uebergabe_sql.py`, `test_auftraege_api.py`, `test_auftrag_bote.py` (anfügen bzw. die Antwortform `vorbereitet` umstellen)

**Interfaces:**
- Produces:
  - `class Anlage(NamedTuple)`: `kennung: str` (volle id, sonst ""), `satz: str | None`, `laeuft: str | None` (volle Auftrags-id eines laufenden Auftrags aus demselben Konzept).
  - `anlegen(konzept: dict, sha: str) -> Anlage`
  - `SATZ_LAEUFT = "Dieses Konzept läuft schon als Auftrag {kurz}."`
  - `bestaetigen(kennung: str, von: str, ablehnung_verwirft: bool = False, alter_egal: bool = False) -> tuple[str, dict | str]`. Die Rückgabeform bleibt: `("ok", {"auftrag", "id"})` | `("abgelehnt", satz)`.
    - Bei `ablehnung_verwirft` wird eine Ablehnung `verworfen` mit `fehler = satz` statt `offen`.
    - `alter_egal` überspringt die 24-h-Prüfung (nur für das Einmal-Skript).
  - `nachholen(alte_tage: int = 0, ausfuehren: bool = True) -> list[dict]`
    - Ohne `ausfuehren` nur die Liste: `{kennung8, status, erstellt_am}` der `offen`-Zeilen und, bei `alte_tage > 0`, der `abgelaufen`-Zeilen dieser Tage.
    - Mit `ausfuehren` bestätigt es jede Zeile (`von="nachholung"`, `ablehnung_verwirft=True`, `alter_egal = alte_tage > 0`; `abgelaufen` vorher in derselben Transaktion auf `offen`).
    - Bei einer Störung bricht es ab und lässt den Rest liegen.
  - `MARKETING_ANZEIGE_ENV = "MARKETING_ANZEIGE_URL"`
  - `werkbank_link(aid: str) -> str | None` = `{url}/oberflaeche/werkbank/{aid}`. Ohne gültige http(s)-Env ist das Ergebnis None.
- Produces (Antworten von `POST /api/auftraege/video`):
  - 200 `{"status": "angelegt", "auftrag": aid[:8], "link"?: …}`
  - 409 `{"fehler": SATZ_LAEUFT, "link"?: …}` bei Doppelschutz
  - 409 `{"fehler": satz}` bei Ablehnung, 429 bei der Tagesgrenze
  - 503 bei Störung mit dem bisherigen Satz, die Zeile bleibt `offen`

- [ ] **Step 1: Vorbilder lesen.**
  - `video_uebergabe.py`: `anlegen` Z. 59, `bestaetigen` Z. 160, `warum_nicht`, `_bestellung`, Sätze
  - `ui_auftraege_api.py` Z. 89–136
  - `auftrag_buch.py` (`anlegen`, `eigene`): Woran erkennt man die Tagesgrenze im Ablehnungssatz bzw. Code? Nachlesen.
  - `db/video-uebergabe.sql` (Status-CHECK, Index `video_uebergabe_offen_je_hash`)
  - `tests/auftrag_standin.sql` (gibt es `sales_eigene`? Sonst im Stand-in ergänzen, nur dort)
  - die Haupt-Schleife des Auftrag-Boten (wo je Takt und je Laden gearbeitet wird)
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_anlegen_liefert_volle_id`
  - `test_annahme_angelegt_mit_link` (Env gesetzt; Link endet auf `/oberflaeche/werkbank/<volle id>`)
  - `test_annahme_ohne_env_ohne_link`
  - `test_annahme_doppelt_409_mit_link` (bestätigte Zeile, Auftrag `werkbank` → kein zweiter Auftrag)
  - `test_annahme_nach_ende_wieder_erlaubt` (Auftrag `fertig` → neuer Auftrag)
  - `test_annahme_abgelehnt_wird_verworfen` (Zeile `verworfen`, `fehler` = Satz, 409)
  - `test_annahme_tagesgrenze_429`
  - `test_annahme_stoerung_bleibt_offen_503`
  - `test_nachholen_bestaetigt_offene`
  - `test_nachholen_stoppt_bei_stoerung`
  - `test_nachholen_liste_ohne_ausfuehren_aendert_nichts`
  - `test_nachholen_abgelaufene_14_tage_nur_mit_alte_tage` (Zeile 15 Tage alt bleibt)
  - `test_bote_holt_offene_uebergaben_nach`
  - Die vorhandenen Tests, die `vorbereitet` erwarten, auf `angelegt` umstellen. Das ist kein Abschwächen: Felix hat die Antwort geändert.
- [ ] **Step 3: Rot prüfen.** In `<sc>/sales-mcp` mit der Env aus Task 0: `$PY -m pytest tests/test_video_uebergabe.py tests/test_video_uebergabe_sql.py tests/test_auftraege_api.py tests/test_auftrag_bote.py -q $PT`
- [ ] **Step 4: Umsetzen.**
  - Der Doppelschutz läuft unter der vorhandenen Beratungssperre. Gesucht wird die jüngste `bestaetigt`-Zeile mit demselben `konzept_sha`, dann deren `auftrag_id` in den nicht beendeten Ständen (`auftrag_buch.eigene` mit allen Ständen außer `fertig`, `abgebrochen`, `fehler`, `abgelaufen`).
  - Der alte Doppel- und Voll-Schutz für `offen`/`wird_uebergeben` bleibt.
  - Im Log nur Kennung (8), Status und Hash-Anfang.
  - Den Modul-Docstring auf den neuen Ablauf umschreiben.
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl, dann die ganze Sales-Suite. Keine neuen Roten gegenüber Task 0.
- [ ] **Step 6: Commit (sales-claw).** `feat(video): Uebergabe aus Rowboat wird sofort Auftrag, Doppelschutz ueber laufende Auftraege, Nachholen`

---

### Task 7: Sales – vom Rohvideo zu Kanal-Entwürfen

**Files:**
- Modify: `sales-mcp/auftrag_bote.py` (`_video_erzeugt`, `_video_wartet`, `_video_werkbank`, Z. 327–390), `sales-mcp/medien.py`, `sales-mcp/ui.py` (nur `medien_datei` Z. 3335–3360)
- Test: `sales-mcp/tests/test_auftrag_bote.py` (Video-Tests Z. 502–673 ersetzen bzw. anfügen), `tests/test_medien*.py` (die Datei mit `test_werkbankdatei_ist_kein_medium`), die Tests von `medien_datei`

**Interfaces:**
- Consumes: Sales darf `erzeugt → werkbank` (Task 1); `ergebnis.datei`, `titel`, `fassung` aus `video_fertig_setzen`.
- Produces:
  - `medien.werkbank_video(basis: str) -> bool`: nur `^wb-[0-9a-f]{8}-video-f[0-9]{1,3}\.mp4$`.
  - `medien.pruefe`/`pruefe_anhang` nehmen solche Namen an. Clip-Namen bleiben abgelehnt.
- Produces (`ergebnis` des Auftrags):
  - `entwuerfe` (wie bei Reels)
  - `kanal_fehler: {kanal: satz}`
  - `gesendet: true` (sobald ein Entwurf des Auftrags gesendet ist)
  - `kein_kanal: str`, `kein_kanal_fassung: int`
- Produces: `KEIN_KANAL = "Kein Kanal nimmt dieses Video: {gruende}"` mit `gruende` = `"; ".join(f"{kanal}: {satz}")`. Ohne verbundenen Kanal heißt der Grund „kein Video-Kanal verbunden“.

- [ ] **Step 1: Vorbilder lesen.**
  - `auftrag_bote.py`: `durchgang`, `_erzeugt`, `_wartet`, `_entwuerfe`, `_verwaist`, `_zuordnen` (UniqueViolation), `_anlegen`, `_zuruecknehmen`, `_kanal_fehler`, `_video_*`, Konstanten
  - `reel_teilen.py` (`ziele(q, nur=None, art="video", mit_linkedin=True)`, `fassung(info, thema, texte, link="")`)
  - `medien.py` (`WERKBANK_MUSTER`, `werkbankdatei`, `pruefe` Z. 184, `pruefe_anhang`, `werkbankname_verdaechtig` Z. 336, `erzeugt_wurzel`, `wurzeln`)
  - `ui.py` `medien_datei`
  - der Index `drafts_auftrag_kanal_uidx` und die Draft-Stände (welche gelten als gesendet bzw. ungesendet)
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_video_erzeugt_legt_entwurf_je_ziel_an`: zwei Ziele → zwei Entwürfe mit `auftrag`, `media_ref` = Videodatei, Text aus Titel und Beschreibung → `wartet_freigabe`.
  - `test_video_erzeugt_kanal_fehler_einmal`
  - `test_video_kein_kanal_zurueck_auf_werkbank`: alle Ziele lehnen ab → `kein_kanal` mit Gründen, `kein_kanal_fassung`, Stand `werkbank`, kein Entwurf.
  - `test_video_ohne_verbundenen_kanal_zurueck`
  - `test_video_kein_neuer_versuch_je_takt`: Auftrag in `werkbank` nach Kein-Kanal → zweiter Takt ruft keine Ziele.
  - `test_video_falsche_datei_meldet_problem`: Clipname oder fremder 8-Hex-Präfix → `freigabe_problem`, kein Entwurf.
  - `test_video_wartet_fertig_wenn_einer_gesendet`
  - `test_video_wartet_abgebrochen_wenn_alle_verworfen`
  - `test_video_wartet_setzt_gesendet`
  - `test_video_wartet_ohne_entwuerfe_zurueck_nach_erzeugt_und_schliesst_alten_eingang`
  - `test_video_werkbank_raeumt_ungesendete_ab_und_gibt_index_frei`: danach legt eine neue Fassung wieder je Kanal einen Entwurf an, ohne UniqueViolation.
  - `test_werkbank_video_ist_anhang_clip_nicht` (ersetzt `test_werkbankdatei_ist_kein_medium` sinngemäß: Clips bleiben abgelehnt)
  - `test_medien_datei_zeigt_eigenes_werkbank_video_fremdes_404`
- [ ] **Step 3: Rot prüfen.** `$PY -m pytest tests/test_auftrag_bote.py tests/<medien-test>.py -q $PT`
- [ ] **Step 4: Umsetzen.**
  - `_video_erzeugt` folgt dem Reel-Weg `_erzeugt`, mit eigener Dateiprüfung `werkbank_video` und Präfix = `aid[:8]`.
  - Der Text kommt aus `ergebnis.titel` bzw. `eingabe.thema` plus `eingabe.beschreibung`, über `reel_teilen.fassung`.
  - Das Abräumen in `_video_werkbank`: ungesendete Entwürfe des Auftrags auf den Stand „verworfen“, den der Reel-Weg nutzt, mit `auftrag = NULL`. Dann `ergebnis_mischen({"entwuerfe": None, "kanal_fehler": None, "gesendet": None})`, aber nur, wenn nichts gesendet ist. Der alte Eingangseintrag wird wie heute geschlossen.
  - In `medien_datei` gilt: Werkbank-Video nur, wenn ein eigener Auftrag (`auftrag_buch.eigene`) mit diesem Präfix existiert. Sonst 404 wie heute.
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl, dann die ganze Sales-Suite.
- [ ] **Step 6: Commit.** `feat(video): Rohvideo wird zu Kanal-Entwuerfen, kein Kanal geht zurueck an die Werkbank, Entwuerfe werden beim Zurueck abgeraeumt`

---

### Task 8: Sales – Entfernen und Meldungen

**Files:**
- Delete:
  - `sales-mcp/ui_werkbank.py`
  - `tests/test_werkbank_ui.py`, `tests/test_werkbank_hf_ui.py`, `tests/test_video_uebergabe_ui.py`
  - Vorher prüfen, dass die Annahme-Tests in `test_auftraege_api.py` liegen und nichts davon nur in `test_video_uebergabe_ui.py` steht. Sonst die betroffenen Tests umziehen.
- Modify:
  - `sales-mcp/ui.py`: Import Z. 241, Menüzähler Z. 2326–2336, Unterreiter Z. 4125–4134, Routen Z. 10593/10600/10602
  - `ui_reels.py`: Knopf Z. 305
  - `ui_freigabe_eingang.py`: Art `marketing_video` Z. 46/56/191–227, `video_freigeben` Z. 339–364, Route Z. 412
  - `auftrag_meldung.py`: `_video_endtext` Z. 117, `_video_zeilen` Z. 147
  - Tests: `test_abrechnung_angebote.py` Z. 24, `test_freigabe_eingang_ui.py`, `test_freigabe_bote.py`, `test_freigabe_eingang_tabelle.py`, `test_freigaben_reiter.py`, `test_auftrag_meldung.py`, `conftest.py` Z. 135–162 (soweit nur für die Werkbankseite)

**Interfaces:**
- Consumes: `video_uebergabe.werkbank_link(aid)` (Task 6).
- Produces (Meldungen):
  - Rohvideo: „{kopf}: Das Rohvideo (Fassung {n}) ist fertig. Ansehen und verbessern: {link}“
    - ohne Link: „{kopf}: Das Rohvideo (Fassung {n}) ist fertig. Ansehen und verbessern in Marketing.“
    - einmal je Fassung, Markierung `werkbank_gemeldet.rohvideo_fassung`, nur im Stand `werkbank`, wenn `ergebnis.fassung` gesetzt ist
  - Endtext `fertig`: „{kopf} ist gesendet.“
  - Endtext `abgebrochen`: „{kopf} wurde verworfen.“ (bleibt)
  - Zeile „wartet in /freigaben“ für Videos: „{kopf}: Die Entwürfe warten in Sales auf Senden.“ (einmal je Fassung)
- Die Datenbank-Tabellen (`freigabe_eintraege`, `video_uebergabe`) bleiben unverändert. Es gibt keine Sales-Migration.

- [ ] **Step 1: Vorbilder lesen.**
  - `git grep -n "ui_werkbank\|marketing_video\|video_freigeben\|/marketing/werkbank\|Lange Videos\|uebergaben" -- sales-mcp` (vollständig, nicht gekappt)
  - `auftrag_meldung.py` Kopf und Z. 110–222
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_kein_werkbank_routen_mehr` (`/marketing/werkbank` → 404)
  - `test_menue_ohne_uebergaben_zaehler`
  - `test_freigabe_eingang_kennt_kein_marketing_video`
  - `test_reels_ohne_lange_videos_knopf`
  - `test_meldung_rohvideo_einmal_je_fassung`
  - `test_meldung_endtext_ohne_sales_link`
  - `test_meldung_entwuerfe_warten`
- [ ] **Step 3: Rot prüfen.** Die betroffenen Testdateien.
- [ ] **Step 4: Entfernen und anpassen.** Nach dem Entfernen `git grep` erneut: Es darf keine Referenz bleiben, auch nicht in `static/` oder `leitfaden.yaml`.
- [ ] **Step 5: Grün prüfen.** Ganze Sales-Suite. Neue Rote gegenüber Task 0 gibt es nicht. Entfernte Tests in der Commit-Nachricht nennen.
- [ ] **Step 6: Commit.** `refactor(video): Werkbankseite, Video-Uebergaben und Video-Freigabe in Sales entfernt, Meldungen auf Rohvideo umgestellt`

---

### Task 9: Rowboat-Dienst und Rowboat-Fähigkeit

**Files:**
- Modify: `spaces/rowboat/deploy/headless/auftraege/server.py`, das README im selben Ordner (Env-Tabelle), `spaces/rowboat/rowboat/apps/x/packages/core/src/runtime/assembly/skills/konzept/skill.ts`, `skill.test.ts`
- Test: `spaces/rowboat/tests/test_auftraege_server.py`

**Interfaces:**
- Consumes: Antwortform aus Task 6.
- Produces:
  - `antwort_deuten(status, daten, anzeige) -> tuple[dict, str]`
    - `200 + status "angelegt"`, `auftrag` passt auf `[0-9a-f]{8}`, `link` gültig gegen die Marketing-Anzeige → `({"status": "angelegt", "auftrag", "link"}, "angelegt {auftrag}")`.
    - Ohne gültigen Link: `({"status": "angelegt", "auftrag"}, …)`, der Agent nennt dann nur den Satz.
    - `vorbereitet` wird übergangsweise weiter verstanden wie heute.
  - `Einstellungen.marketing_anzeige` aus `MARKETING_ANZEIGE_URL`, gleiche Prüfung wie `SALES_UI_ANZEIGE_URL` (`_http_adresse`). `SALES_UI_ANZEIGE_URL` bleibt für `vorbereitet`.
  - `BESCHREIBUNG`: „Übergibt das Konzept an die Video-Werkbank. Der Auftrag entsteht sofort, die Werkbank baut ein erstes Video.“ (DE wie die bisherige)
  - `SATZ_ANGELEGT = "Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing."`
  - Bei 409 mit `link` wird der Link durchgereicht, wenn er gültig ist.

- [ ] **Step 1: Vorbilder lesen.** `server.py`:
  - `BESCHREIBUNG` Z. 65, Sätze Z. 79–86, `Einstellungen` Z. 121
  - `_http_adresse` Z. 145, `einstellungen_aus` Z. 171, `rumpf_bauen` Z. 284, `link_gueltig` Z. 385, `antwort_deuten` Z. 400, Z. 489

  Dazu die Tests Z. 236, 606, 621, 862 und `skill.ts` Z. 84–96 mit `skill.test.ts`.
- [ ] **Step 2: Fehlschlagende Tests:**
  - `test_angelegt_mit_gueltigem_link`
  - `test_angelegt_link_muss_zur_marketing_anzeige_passen`
  - `test_angelegt_ohne_link_nur_satz`
  - `test_vorbereitet_weiter_verstanden`
  - `test_doppelt_409_reicht_link_durch`
  - `test_start_verweigert_kaputte_marketing_anzeige_url`
  - `test_protokoll_angelegt_ohne_inhalt`
  - In `skill.test.ts`: Der Abschnitt nennt `angelegt` und den deutschen Satz, enthält nicht mehr „PREPARED“ bzw. „confirm it on the Sales page“, und die Regel gegen Umwege bleibt.
- [ ] **Step 3: Rot prüfen.** `$PY -m pytest spaces/rowboat/tests/test_auftraege_server.py -q $PT`
- [ ] **Step 4: Umsetzen.**
  - Dienst wie oben.
  - Fähigkeit, Abschnitt „Handing over to the Werkbank“:
    - Satz 2 neu: „The order is created right away; the Werkbank builds a first video on its own.“
    - Schritt 4: Antwortform `{ "status": "angelegt", "auftrag": "<8 hex>", "link"?: "<URL>" }` oder `{ "fehler" }`.
    - Schritt 5: „On `angelegt`, tell the user in their language (German: "Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing.") and give the link if there is one.“
    - Schritt 6: Der Rückfallsatz nennt statt der Sales-Seite „die Werkbank in Marketing (Marketing → Lange Videos)“. Die Sätze gegen Wiederholen und Umwege bleiben, ohne „confirming is the user's act“.
    - Schritt 7 (Nummer eintragen nur auf Wunsch) bleibt unverändert.
  - README: neue Env-Zeile `MARKETING_ANZEIGE_URL` (Ursprung der Marketing-Oberfläche, genau wie `MARKETING_UI_URL` der App: Schema, Host, Port).
- [ ] **Step 5: Grün prüfen.** Python-Test grün. `skill.test.ts` nur, wenn `node_modules` da ist (Task 0). Sonst im Bericht „nicht ausgeführt“.
- [ ] **Step 6: Commit (vibemind-os).** `feat(rowboat): Werkbank-Uebergabe meldet "angelegt" mit Link nach Marketing`
- [ ] **Step 7: Hinweis für das Ausrollen.** `spaces/rowboat/rowboat` ist nur eine gepinnte Kopie. Die laufende
  Rowboat-App wird aus dem Fork `Flissel/rowboat` gebaut. Die Änderung an `skill.ts` muss beim Ausrollen auch dort
  landen. Das gehört in die Ausroll-Liste (Task 12) und ist hier nicht zu tun.

---

### Task 10: App – Werkbank-Links im Marketing-Reiter

**Files:**
- Modify: `electron-app/external-spaces.js` (Marketing-Eintrag Z. 48–55), `electron-app/external-spaces.test.js`, `electron-app/rowboat-link-reiter.test.js`, `.env.example`

**Interfaces:**
- Produces: Marketing-Eintrag mit `pathsEnv: 'MARKETING_UI_PATHS'`. Zielwert in der Betriebs-`.env`: `MARKETING_UI_PATHS=/oberflaeche/werkbank`. Das setzt erst das Ausrollen, nicht dieser Task.

- [ ] **Step 1: Vorbilder lesen.**
  - Sales-Eintrag Z. 39–47, `parsePaths` Z. 134, `resolveSpaces` Z. 170, `pathTarget`, `reiterFuerLink` Z. 487
  - die Tests zu Portfolio (Z. 818ff., `pathsEnv` fehlt dort absichtlich) und zu Sales
- [ ] **Step 2: Fehlschlagende Tests:**
  - `Marketing nimmt Seiten aus MARKETING_UI_PATHS`
  - `reiterFuerLink: Werkbank-Link geht in den Marketing-Reiter` (erfundene Adresse `http://127.0.0.1:5510`, Pfad `/oberflaeche/werkbank/0b5e…` mit UUID-Bindestrichen) → `{ id: 'marketing', pfad: … }`
  - `Werkbank-Link einer anderen Herkunft bleibt draußen`
- [ ] **Step 3: Rot prüfen.** `node --test external-spaces.test.js rowboat-link-reiter.test.js`
- [ ] **Step 4: Umsetzen.** Eine Zeile im Eintrag. In `.env.example` einen Kommentar mit dem Zielwert ergänzen.
- [ ] **Step 5: Grün prüfen.** Gleicher Befehl, dann `npm run test:unit`, sofern ohne `node_modules` lauffähig. Sonst nur die zwei Dateien und das im Bericht sagen.
- [ ] **Step 6: Commit (App).** `feat(app): Werkbank-Links aus Rowboat oeffnen im Marketing-Reiter`

---

### Task 11: Einmal-Skripte für das Ausrollen

**Files:**
- Create: `spaces/marketing/scripts/werkbank_hf_abschalten.py` mit Test `spaces/marketing/tests/test_werkbank_hf_abschalten.py`; `sales-mcp/uebergaben_nachholen.py` mit Test `sales-mcp/tests/test_uebergaben_nachholen.py`

**Interfaces:**
- Consumes: `marketing.video_hf_abschalten` (Task 1); `video_uebergabe.nachholen` (Task 6).
- Produces:
  - `werkbank_hf_abschalten.main(argv) -> int`
    - Ohne `--ausfuehren` nur lesen. Je Werk in `in_arbeit`/`werkbank`: Kurz-id, Zahl der `higgsfield`-Übergänge und HF-Clips je Stand. Dazu getrennt die Video-Aufträge in `erzeugt`/`wartet_freigabe`, nur zur Kenntnis.
    - Mit `--ausfuehren` je Werk `video_hf_abschalten` und die Antwort zeigen.
    - DB-Zugang wie `scripts/migration_probe.py` (`_db._run_psql`).
  - `uebergaben_nachholen.main(argv) -> int`
    - Ohne `--ausfuehren` die Liste aus `nachholen(alte_tage=14, ausfuehren=False)`, dazu offene Video-Aufträge in `wartet_freigabe` mit altem Eingangseintrag.
    - Mit `--ausfuehren` `nachholen(alte_tage=14)` und je Zeile das Ergebnis.
- Ausgabe nur Kurzkennungen, Status, Zeiten. Kein Konzeptinhalt.

- [ ] **Step 1: Fehlschlagende Tests:**
  - `test_hf_liste_aendert_nichts` (Attrappe sieht nur SELECT)
  - `test_hf_ausfuehren_ruft_je_werk`
  - `test_nachholen_skript_liste_ohne_schreiben` (Wegwerf-DB aus Task 0, mit Zeile `abgelaufen` von vor 3 Tagen und einer von vor 20 Tagen)
  - `test_nachholen_skript_ausfuehren_legt_auftraege_an`
- [ ] **Step 2: Rot prüfen**, **Step 3: umsetzen**, **Step 4: Grün prüfen** (jeweils die zwei Testdateien).
- [ ] **Step 5: Commits** (je Repo einer): `feat(werkbank): Einmal-Skript Higgsfield-Uebergaenge laufender Werke auf Blende` und `feat(video): Einmal-Skript Nachholung offener und kuerzlich abgelaufener Uebergaben`

---

### Task 12: Schlussläufe und Ausroll-Liste

**Files:**
- Create: `docs/operations/2026-12-10-werkbank-selbstlauf-ausrollen.md` (vibemind-os-Zweig)

- [ ] **Step 1: Volle Läufe.**
  - Marketing und Rowboat je Testdatei. Sales ganze Suite (Wegwerf-DB). App wie in Task 10.
  - Ergebnis mit der Ausgangslage aus Task 0 vergleichen: keine neuen Roten. Jeder Unterschied wird benannt.
- [ ] **Step 2: Grenzen prüfen.**
  - `git diff --name-only ebef1a99..HEAD` im vibemind-os-Zweig nennt weder `api/video.py`, `api/server.py`, `chat/` noch `api/chat_lesen.py`.
  - Keine Datei außerhalb der File-Structure-Tabelle.
- [ ] **Step 3: Ausroll-Liste schreiben.** Reihenfolge laut Spec 7, je Schritt „braucht eigenes Ja“:
  1. Zweige zusammenführen (vibemind-os, sales-claw samt Pin, App samt Pin).
  2. Migration 112 als Probe mit ROLLBACK auf der echten DB (`migration_probe` mit 112 + `verify_112`), dann einspielen. Die Regel nennen: „096, 098, 099, 102 nie ohne danach 112“.
  3. Neustarts:
     - Marketing-API und Arbeiter an PC und Mini-PC
     - Sales-Container
     - Rowboat-Dienst `auftraege` (neue Env `MARKETING_ANZEIGE_URL` in `auftraege.env`)
     - Sales-Env `MARKETING_ANZEIGE_URL`
  4. `uebergaben_nachholen.py`: erst Liste (inklusive `826f7730`), dann `--ausfuehren` auf Ja.
  5. `werkbank_hf_abschalten.py`: erst Liste, dann `--ausfuehren` auf Ja.
  6. App-`.env` `MARKETING_UI_PATHS=/oberflaeche/werkbank` setzen, App neu laden.
  7. Den Abschnitt der Fähigkeit (`skill.ts`) in den Rowboat-Fork `Flissel/rowboat` übertragen und die Rowboat-App
     neu bauen bzw. neu starten.

  Dazu:
  - Rückwege je Schritt
  - offene Punkte: Tagesbudget 30, Abweichungen 1–9, nicht ausgeführte Tests
  - die Köpfe der drei Zweige
- [ ] **Step 4: Commit.** `docs(werkbank): Ausroll-Liste Selbstlauf`

---

## Self-Review

1. **Abdeckung der Spec:**
   - 5.1 → Task 6/9
   - 5.2 → Task 1/3/4 (Deckel, Budgetzahl in den Global Constraints)
   - 5.3 → Task 1
   - 5.4 → Task 2/3/5
   - 5.5 → Task 7/8
   - 5.6 → Task 6/11
   - 5.7 → Task 10
   - 7 → Task 12
   - 8: jede Entscheidung hat einen Test (Doppelschutz T6, verworfen T6, Deckel T4, laufende Werke T1/T11, gesendet T2/T3/T5, kein Kanal T7, Ziel-Kanäle T7, 14 Tage T6/T11)
2. **Platzhalter:** keine „TBD“. Offen bleiben nur Dinge, die erst beim Lesen des Codes feststehen. Sie stehen als Leseauftrag im Step 1 des Tasks: Erkennen der Tagesgrenze, Draft-Stände, Stub-Inhalt des Unterbaus.
3. **Namen über Tasks:**
   - `video_an_sales(uuid,int)`, `video_selbst_entscheiden(uuid)`, `_video_gesendet(uuid)`, `aufrufe_basis`, `wunsch_entwurf`, `GESENDET_SATZ`, `MARKETING_ANZEIGE_URL`, `werkbank_video`, `nachholen(alte_tage, ausfuehren)`
   - in Produces und Consumes gleich geschrieben
4. **Review Focus:** fünf Zeilen, jede mit Test im zuständigen Task (T1/T3, T1/T3, T2/T3/T5, T4, T6).
5. **Verhältnis:** Der Plan ist etwa doppelt so lang wie die Spec, bei drei Repos und 13 Tasks. Code steht nur als Signatur, Testname und Satz.
