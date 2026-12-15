# Organisationen und Marken, Welle 1b: Marketing samt Video Studio — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Marketing-Oberfläche (samt „Lange Videos“, Reels, Podcast und Chat-Leiste) zeigt in der App genau die aktive Marke. Die Marke kommt aus dem Einlass, nie mehr aus dem Cookie `mk_firma`, und fremde Inhalte sind für die Anfrage nicht vorhanden.

**Architecture:**
- Die Hülle der Oberfläche (`spaces/marketing/api/oberflaeche/huelle.py`) ruft den Einlass schon heute. Neu leitet sie mit `organisation_der_anfrage` (Welle 1a) die Marke der Anfrage ab und legt sie an die Anfrage.
- Eine Hilfe `firma_der_anfrage` ersetzt jedes Lesen des Cookies. Kommt die Marke aus dem Einlass („fest“), gibt es keinen Umschalter, keine Liste aller Marken und keinen Wechsel über `?einrichtung=`.
- Eine Marke ohne Zeile in `marketing.mandanten` landet in der Einrichtung, mit ihrem Kurznamen als Kennung (Migration 114).
- Neue Kennungen aus einem Namen enthalten kein `_` mehr, damit jede neue Marketing-Marke eine Organisation werden kann.
- Die App schickt den Kopf an Marketing und an die zweite Marketing-Ansicht im Video Studio und lädt beide beim Wechsel neu.

**Tech Stack:** Python 3.11 (FastAPI, Oberfläche im Prozess `marketing-api`), PostgreSQL-Migration im Schema `marketing`, pytest; Electron mit `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-14-organisationen-marken-stufe-1-design.md`, Abschnitte 0, 3, 4, 5 und 10, dazu „Grenzen und Risiken“ (Kurzname gleich Marke, Wechsel ohne Neustart).
- Welle 1 ist in vier Teilpläne geteilt (Betreiber 14.12.). 1a (Abrechnung, Portfolio, Custom Spaces) ist auf master `58147afa`. Dies ist 1b.
- 1c ist Konzept → Rowboat-Aufträge → Sales. Dorthin gehören die Pult-Routen, die die Sales-Oberfläche mit `X-Pult-Key` ruft. 1d ist Event-Management und Auftragsbuch.

**Repos:** vibemind-os auf Zweig `cc/orga-1b` (Arbeitsbaum `<arbeitsbaum-vos>`, ab master `58147afa`). voice auf Zweig `cc/orga-1b` (Arbeitsbaum `<arbeitsbaum-voice>`, ab main `b67791e`).

**Platzhalter** für Pfade am Arbeitsrechner:
- `<arbeitsbaum-vos>` und `<arbeitsbaum-voice>`: die beiden Arbeitsbäume.
- `<projekt-python>`: das Python der Projektumgebung.
- `<temp-ordner>`: der Temp-Ordner des Benutzers.
- `<betriebs-voice>`: der Betriebs-Checkout von voice.

**Überschneidungen mit offenen Claims:**
- `cc-messbarkeit` (Zweig nicht auf master) ändert `spaces/marketing/claw/werkzeuge.py`, `api/video.py` und belegt Migration 111. Dieser Plan fasst keine der drei an. Deshalb ist 114 die nächste freie Nummer.
- `cc-unterlagen-stil` Teil 2 betrifft die Werkbank. Dieser Plan ändert an `api/oberflaeche/werkbank.py` nichts, weil die Seite die Firma über `seiten_route` bekommt.

## Global Constraints

- Ein Bereich nimmt die Organisation nur aus dem Ergebnis des Einlasses, nie aus Adresse, Cookie, Formular oder dem Text einer Anfrage (Entwurf, Abschnitt 0).
- Lesen filtert immer auf die aktive Organisation. Ein Datensatz einer anderen Organisation ist für die Anfrage nicht vorhanden: 404, nicht 403.
- Ohne Kopf `X-VibeMind-Organisation` und auf Stufe `aus` oder `melden` bleibt die Oberfläche, wie sie ist: Cookie, Umschalter, „Neue Marke“ (Entwurf, Abschnitt 4: außerhalb der App bleibt der Umschalter, solange Marketing nicht auf `scharf` steht).
- Nennt der Kopf eine andere Marke als die eingestellte und hat die Auskunft genau diese Marke nicht erlaubt, antwortet die Oberfläche mit 403. Sie zeigt nie still die Daten der eingestellten Marke. Das gilt auch auf Stufe `aus`.
- Der Kurzname einer Marke folgt `^[a-z][a-z0-9]{1,30}$` (`einlass._MARKE`). `marketing.mandanten.id` darf weiter `_` tragen (`050`). Nur neue Kennungen entstehen ohne `_`.
- Alle heutigen Daten gehören der Marke `vibemind`. Die eingestellte Organisation von Marketing ist `VIBEMIND_ZUGANG_ORGANISATION`; ist sie leer, gilt `vibemind`.
- Die Pult-, Agent- und Arbeiter-Routen (`/api/pult/*`, `/api/agent/*`, `/api/*/arbeiter/*`) bleiben unverändert. Ihre Schlüssel gehören Diensten, nicht Menschen (Entwurf, Abschnitt 3: bestehende Schlüssel bleiben gültig).
- Die Repos sind öffentlich: keine echten Namen, Adressen, Hostnamen oder Schlüssel, nur erfundene Testdaten (`acme`, `markeb`, `example.invalid`).
- Nie die echte Datenbank, die VM, den Mini-PC, den PC-Betrieb oder die laufende VibeMind-App anfassen. Nichts pushen.
- Commits: Conventional Commits auf Deutsch, Dateien einzeln mit `git add <pfad>`, am Ende `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Testbefehle:
  - Python, aus der Wurzel des Arbeitsbaums: `<projekt-python> -m pytest <pfad> -q -p no:cacheprovider --basetemp <temp-ordner>\pt-o1b`.
  - Die Marketing-Reihe hat auf master bekannte Fehlschläge. Vor Aufgabe 1 wird `spaces/marketing/tests` einmal auf dem Ausgangsstand laufen gelassen und die Liste der Fehlschläge im Protokoll festgehalten. Später zählt nur, dass keiner dazukommt.
  - Migrationstests laufen lebend nur mit `MARKETING_TEST_PG_BIN`: Wegwerf-Postgres auf 127.0.0.1 (`tests/wegwerf_pg.py`).
  - App: `npm run -s test:unit` in `electron-app`. Neue Testdateien kommen in die Liste von `test:unit`.
  - Das `node_modules` der App ist eine Verknüpfung auf `<betriebs-voice>\electron-app\node_modules`. Sie wird vor dem ersten App-Test angelegt (`New-Item -ItemType Junction`) und vor dem Entfernen des Arbeitsbaums mit `cmd /c rmdir` gelöst. Nie `npm install` oder `npm ci`.
- Texte für Menschen auf Deutsch mit echten Umlauten. Im Python- und SQL-Code bleibt die Schreibweise der Datei.

## Review Focus

1. **App schickt `markeb`, Marketing steht auf `aus`.** Es gibt keine Auskunft. Erwartet wird 403 auf Seite, Formular und Chat-Leiste, nie die Daten von `vibemind`. Abgedeckt in Aufgabe 2.
2. **Altes Cookie `mk_firma=vibemind` in der App-Partition, Kopf nennt `markeb`.** Erwartet wird `markeb`. Das Cookie zählt nicht, und `POST /oberflaeche/firma` gibt 404. Abgedeckt in Aufgabe 2.
3. **Editor-Adresse eines `vibemind`-Newsletters, aufgerufen unter `markeb`.** Erwartet wird 404 auf Lesen, Speichern, Einreichen und Medien. Abgedeckt in Aufgabe 4.
4. **Organisation `markeb` ohne Zeile in `marketing.mandanten`.** Jede Seite führt in die Einrichtung mit der Kennung `markeb`, und die entstehende Zeile hat genau diese `id`. Auch ein Name wie „Marke B“ ergibt nie `marke_b`. Abgedeckt in Aufgabe 1 und 3.
5. **Wechsel der Marke, während die Video-Quellen-Ansicht „Aus dem Marketing“ offen ist.** Sie lädt mit der neuen Marke neu, und kein Bild der alten Marke bleibt stehen. Abgedeckt in Aufgabe 5.

---

### Task 1: Migration 114 — Kennung vorgeben, neue Kennungen ohne `_`

**Files:**
- Create: `spaces/marketing/db/114_marke_kennung.sql`
- Create: `spaces/marketing/db/verify_114.sql`
- Create: `spaces/marketing/db/rueckweg/114_marke_kennung_zurueck.sql` (erster Rückweg in Marketing; Form wie `spaces/abrechnung/db/rueckweg/001_abrechnung_zurueck.sql`)
- Create: `spaces/marketing/tests/test_migration_114.py` (Form wie `test_migration_113.py`, mit Kopfzeile `KOPF`), bei Bedarf `spaces/marketing/tests/hilfen/unterbau_114.sql`
- Modify: `spaces/marketing/api/marke.py` (`_einrichten`, `_marke_neu`, `marke_neu_mit_unterlagen`)
- Test: `spaces/marketing/tests/test_marke_kennung.py`

**Interfaces:**
- Produces:
  - SQL `marketing._mandant_id_aus_name(p_name text) RETURNS text`, neu gefasst.
  - SQL `marketing.pult_mandant_einrichten(p_name text, p_von text, p_kennung text) RETURNS jsonb`. Rückgabe wie die Form mit zwei Argumenten: `{"id","name","fortgesetzt"}`.
  - Python `marke._einrichten(name: str, von: str, kennung: str | None = None) -> dict`. `marke.marke_neu_mit_unterlagen(..., kennung: str | None = None)`. `/marke_neu` liest `kontext["kennung"]`, wenn vorhanden.

- [ ] **Step 1: Write the failing tests**
  - Statisch (laufen immer):
    - `test_114_hat_rueckweg_und_verify`: Datei 114, `verify_114`, Rückweg vorhanden.
    - `test_114_aendert_086_nicht`: `086_marke_einrichtung.sql` ist unverändert. `verify_086.sql` gilt für 086 allein und bleibt.
  - Lebend (`MARKETING_TEST_PG_BIN`), je Test mit Rückrollen:
    - `test_neue_kennung_ohne_unterstrich`: `marketing._mandant_id_aus_name('Müller & Söhne GmbH') = 'muellersoehnegmbh'`, `('3D-Druck') = 'm3ddruck'`, `('A') = 'amarke'`. Jedes Ergebnis passt auf `^[a-z][a-z0-9]{1,30}$`.
    - `test_kollision_bekommt_ziffer`: Ist `muellersoehnegmbh` belegt, legt die Form mit zwei Argumenten `muellersoehnegmbh2` an.
    - `test_kennung_vorgegeben`: `pult_mandant_einrichten('Marke B','Test','markeb')` legt `id='markeb'` mit `aktiv=false, einrichtung='laeuft'` an.
    - `test_kennung_vorgegeben_fortsetzen`: Ein zweiter Aufruf mit derselben Kennung ergibt `fortgesetzt: true` und keine zweite Zeile.
    - `test_kennung_ungueltig`: Kennung `marke_b` oder `Mb` → Fehler mit dem Satz `Ungueltige Kennung`.
    - `test_kennung_schon_aktiv`: Ist `markeb` aktiv → Fehler `Diese Marke ist schon eingerichtet`.
    - `test_kennung_abgeschaltet`: Ist `markeb` inaktiv und läuft nicht in der Einrichtung → Fehler `Diese Marke ist abgeschaltet`.
    - `test_kennung_name_einer_anderen_marke`: Der Name gehört einer aktiven anderen Marke → derselbe Satz wie in 086 (`Diese Marke gibt es schon …`).
    - `test_114_zweimal`: 114 zweimal einspielen ist grün, danach `verify_114`.
    - `test_114_rueckweg`: Rückweg, dann ist nur die Form mit zwei Argumenten da und baut wieder `marke_b`.
  - Python, in `test_marke_kennung.py`, mit `FalscheDB` wie `test_pult_api.py`:
    - `test_einrichten_mit_kennung_ruft_drei_argumente`: Das gesendete SQL enthält `pult_mandant_einrichten(`, den Namen, `von` und `'markeb'`.
    - `test_marke_neu_kennung_aus_kontext`: Kontext `{"kennung":"markeb"}` → Aufruf mit Kennung. Eine ungültige Kennung im Kontext → 400 vor jedem SQL.
    - `test_marke_neu_ohne_kennung_wie_bisher`.

- [ ] **Step 2: Run them, expect FAIL** (Datei 114 und Argument `kennung` fehlen).

- [ ] **Step 3: Implement**
  - 114 ersetzt `_mandant_id_aus_name` (`CREATE OR REPLACE`):
    - wie 086: Umlaute zu ae/oe/ue/ss, Kleinbuchstaben;
    - dann jedes Zeichen außerhalb `[a-z0-9]` entfernen;
    - beginnt das Ergebnis nicht mit einem Buchstaben, kommt `m` davor; ist es kürzer als 2 Zeichen, kommt `marke` dahinter;
    - auf 31 Zeichen kürzen.

    Die Kollisionsschleife in der Form mit zwei Argumenten hängt `2`, `3`, … an, ohne `_`, und kürzt vorher so, dass 31 Zeichen nicht überschritten werden. Dafür wird die Form mit zwei Argumenten in 114 neu gefasst, ihr Verhalten sonst unverändert.
  - Die Form mit drei Argumenten:
    - nimmt dieselbe Namensprüfung und dieselbe Advisory-Sperre wie 086;
    - prüft die Kennung gegen `^[a-z][a-z0-9]{1,30}$`;
    - prüft dann die Zeile mit dieser `id`: läuft ihre Einrichtung → fortsetzen; aktiv → Fehler; sonst → Fehler „abgeschaltet“;
    - legt ohne Zeile wie 086 an.
  - Rechte wie 086: `REVOKE ALL … FROM PUBLIC`, `GRANT EXECUTE` an dieselben Rollen. `verify_114` prüft die Beispiele aus Step 1 und die Rechte.
  - `_einrichten` ruft mit Kennung die Form mit drei Argumenten. `_marke_neu` nimmt `kontext.get("kennung")`, prüft es mit `einlass._MARKE` (über eine öffentliche Hilfe `marke_kurzname_ok(wert) -> bool` in `spaces/zugang/einlass.py`, die neu dazukommt) und reicht es weiter.

- [ ] **Step 4: Run the tests, expect PASS** (lebend mit `MARKETING_TEST_PG_BIN`). Danach die Marketing-Reihe: keine neuen Fehlschläge.

- [ ] **Step 5: Commit** — `feat(marketing): Kennung einer Marke vorgeben, neue Kennungen ohne Unterstrich (114)`

---

### Task 2: Die Hülle nimmt die Marke aus dem Einlass

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/huelle.py` (`_zugang_rechnen`, `zugang_vorab`, `zugang_pruefen`, `firma_waehlen`-Aufrufer, `Kontext`, `seiten_route`, `formular_mit_firma`, `_firmen_umschalter`, `firma_setzen`)
- Modify: `spaces/marketing/api/oberflaeche/daten.py` (neu `firma_zeile(mid: str) -> dict | None`, liest eine Zeile aus `mandanten_liste(einrichtung=True)`)
- Modify: `spaces/zugang/deploy/einlass.md` (Marketing in die Liste der Dienste, die den Kopf auswerten, mit `VIBEMIND_ZUGANG_UEBER`; Marketing hat keine eigene Vorlage der Umgebung)
- Test: `spaces/marketing/tests/test_oberflaeche_marke.py`

**Interfaces:**
- Consumes: `einlass.organisation_der_anfrage(urteil, kopf, eingestellt) -> str | None`, `einlass.organisation_aus`, `KOPF_ORGANISATION`, `Entscheidung` (auf Stufe `aus` liefert `entscheiden` schon `durch` mit `ueber="alt"`).
- Produces:
  - `huelle.FirmaWahl` (frozen dataclass) mit `firma: str | None`, `fest: bool`, `zeile: dict | None` (die Zeile aus `mandanten`, falls vorhanden).
  - `async huelle.firma_der_anfrage(request: Request) -> FirmaWahl | Response`. Bei Ablehnung kommt eine Fehlerseite zurück: 403, oder 404 für fremde Werte (siehe Aufgabe 3).
  - `Kontext.fest: bool = False`.
  - `request.state.zugang = (status, organisation)`; `organisation` ist `None`, wenn der Einlass keine Marke festlegt.

- [ ] **Step 1: Write the failing tests** (`huelle.einlass_setzen` mit Attrappe der Auskunft wie `test_oberflaeche_einlass.py`, `daten.*` mit `monkeypatch` wie `test_oberflaeche_merkzettel.py`, zwei aktive Firmen `vibemind` und `markeb`):
  - `test_kopf_markeb_erlaubt_zeigt_markeb`: Stufe `melden`, Auskunft erlaubt `markeb` → `k.firma == "markeb"`, `k.fest`, kein Umschalter im HTML.
  - `test_cookie_zaehlt_nicht_bei_kopf`: Wie oben, dazu Cookie `mk_firma=vibemind` → weiter `markeb`.
  - `test_kopf_fremd_ohne_erlaubnis_403`: Stufe `melden`, Auskunft erlaubt nur `vibemind`, Kopf `markeb` → 403 auf `GET /oberflaeche/newsletter`, auf ein `POST` mit CSRF und auf `GET /oberflaeche/chat.json`.
  - `test_stufe_aus_kopf_fremd_403` und `test_stufe_aus_kopf_eingestellt_ok` (Kopf `vibemind` → `vibemind`, `fest`).
  - `test_ohne_kopf_wie_bisher`: Stufe `melden`, kein Kopf → Cookie und Umschalter wie heute.
  - `test_scharf_ohne_kopf_eingestellte_marke_fest`: Stufe `scharf`, kein Kopf → `vibemind`, kein Umschalter.
  - `test_ungueltiger_kopf_403`: Kopf `marke_b` → 403.
  - `test_firma_setzen_bei_fest_404`: `POST /oberflaeche/firma` mit Kopf → 404, kein `set-cookie`.
  - `test_eingestellte_leer_gilt_vibemind`: `VIBEMIND_ZUGANG_ORGANISATION` leer, Kopf `vibemind` → `vibemind`.

- [ ] **Step 2: Run, expect FAIL.**

- [ ] **Step 3: Implement**
  - `_zugang_rechnen(request) -> tuple[int | None, str | None]`:
    - Auf `aus` erst wie heute `schluessel_pruefen`. Gibt es einen gültigen Kopf, rechnet es zusätzlich mit `stueck.entscheiden(...)`, das auf `aus` ohne Netz entscheidet, und `organisation_der_anfrage`.
    - Sonst reicht es `organisation=organisation_aus(kopf)` an `entscheiden` weiter.
    - Liefert die Hilfe `None`, während ein Kopf da ist oder die Stufe `scharf` ist, ist das Ergebnis `(403, None)`.
  - Die Marke gilt als fest, wenn ein Kopf da ist oder die Stufe `scharf` ist. `firma_der_anfrage` setzt dann `firma` auf die Organisation und liest die Zeile mit `daten.firma_zeile`. Sonst gilt `firma_waehlen(cookie, daten.firmen())` wie heute.
  - `seiten_route` und `formular_mit_firma` nutzen `firma_der_anfrage`.
  - Bei fest ist `k.firmen` nur die eine Zeile. Damit erscheint der Umschalter nicht (er zeigt sich erst ab zwei Firmen).
  - Eine feste Marke ohne aktive Zeile behandelt Aufgabe 3. Bis dahin gilt die bestehende Seite `keine_firma`.

- [ ] **Step 4: Run, expect PASS.** Danach alle `spaces/marketing/tests/test_oberflaeche*.py`: keine neuen Fehlschläge.

- [ ] **Step 5: Commit** — `feat(marketing): Oberfläche nimmt die Marke aus dem Einlass`

---

### Task 3: Jede Stelle mit Firma folgt der Anfrage, Einrichtung für eine neue Marke

**Files:**
- Modify (Cookie-Leser auf `firma_der_anfrage`):
  - `api/oberflaeche/assistent.py` (`_firma`, ~401-419)
  - `api/oberflaeche/entwuerfe.py` (`_vorbereiten`, ~640)
  - `api/oberflaeche/vorlagen.py` (`anlegen`, ~236)
  - `api/oberflaeche/marke_unterlagen.py` (`_firma`/`firma_lesen`, ~860-914)
  - `api/oberflaeche/marken_liste.py` (`alle`, `liste_html`, `fortsetzen`, `loeschen_html`, `loeschen`)
  - `api/oberflaeche/marke.py` (`neue_marke_html`, `neu`, Einrichtung ~496-738)
- Modify: `api/oberflaeche/daten.py` (`marke_neu(..., kennung: str | None = None)`, `marke_neu_mit_unterlagen(..., kennung=None)`)
- Modify: `api/server.py` (beim Start eine Warnzeile je Zeile in `mandanten`, deren `id` nicht auf `^[a-z][a-z0-9]{1,30}$` passt: „Marke <id> kann keine Organisation werden“; nie ein Abbruch)
- Test: `spaces/marketing/tests/test_oberflaeche_marke_einrichtung.py`, Erweiterung von `test_oberflaeche_marke.py`

**Interfaces:**
- Consumes: `FirmaWahl`, `firma_der_anfrage`, `Kontext.fest` (Aufgabe 2), `daten.marke_neu(..., kennung=)` → `/marke_neu` mit `kontext["kennung"]` (Aufgabe 1).
- Produces: `huelle.EINRICHTUNG_FEHLT = "Diese Marke ist in Marketing noch nicht eingerichtet."` und `huelle.ABGESCHALTET = "Diese Marke ist in Marketing abgeschaltet."`.

- [ ] **Step 1: Write the failing tests** (Kopf `markeb`, Auskunft erlaubt `markeb`):
  - `test_einrichtung_param_fremd_404`: `GET /oberflaeche/marke?einrichtung=acme` → 404. Ebenso Formfeld `einrichtung=acme` auf `marke_unterlagen` → 404. Mit `einrichtung=markeb` geht es.
  - `test_formfeld_firma_fremd_404`: Formfeld `firma=vibemind` in `loeschen` → 404.
  - `test_alle_marken_nur_aktive`: `GET /oberflaeche/marke?ansicht=alle` listet nur `markeb`. Der Knopf „Neue Marke“ fehlt. `POST /marke/fortsetzen` und `POST /marke/loeschen` für `vibemind` → 404.
  - `test_neue_marke_bei_fest_404`: `POST /oberflaeche/marke/neu` → 404.
  - `test_ohne_zeile_fuehrt_in_einrichtung`:
    - `daten.firma_zeile` liefert `None`. Jede Seite (`/newsletter`, `/reels`, `/werkbank`) leitet auf `/oberflaeche/marke?einrichtung=markeb` um.
    - Dort steht `EINRICHTUNG_FEHLT` mit einem Formular (Name, Webseite, Unterlagen) ohne Feld für die Kennung.
    - `POST /oberflaeche/marke/einrichten` ruft `daten.marke_neu(..., kennung="markeb")` und nie ohne Kennung.
  - `test_einrichtung_laeuft_fuehrt_dorthin`: Zeile mit `einrichtung="laeuft"` → Seiten leiten auf die Einrichtung von `markeb` um, Formulare anderer Seiten → 409.
  - `test_abgeschaltet`: Zeile inaktiv, `einrichtung` nicht `laeuft` → Seite mit `ABGESCHALTET`, 409, ohne Formular.
  - `test_chat_leiste_folgt_kopf`: `GET /oberflaeche/chat.json` sendet `mandant=markeb` an `daten`, auch mit Cookie `mk_firma=vibemind`.
  - `test_start_warnt_bei_unterstrich`: Startfunktion mit `mandanten` `[{"id":"marke_b"}]` → eine Warnzeile, die `marke_b` nennt.
  - Ohne Kopf: `test_ohne_kopf_alle_marken_wie_bisher` (Liste aller, „Neue Marke“ da).

- [ ] **Step 2: Run, expect FAIL.**

- [ ] **Step 3: Implement**
  - Jede der genannten Stellen holt die Firma über `firma_der_anfrage`.
  - Bei `fest`:
    - Ein Wert aus `?einrichtung=`, Formfeld `einrichtung` oder Formfeld `firma` muss gleich der Firma sein, sonst 404.
    - Die Liste aller Marken ist nur die eigene.
    - „Neue Marke“ (Ansicht und `POST /marke/neu`) gibt es nicht, weil eine neue Marke in der App entsteht (Entwurf, Abschnitt 5).
  - Neue Route `POST /oberflaeche/marke/einrichten` (nur bei `fest`, sonst 404) für die Einrichtung einer Marke ohne Zeile. Danach geht es auf dieselbe Einrichtungsseite wie heute.
  - Die Umleitung in die Einrichtung sitzt in `firma_der_anfrage` bzw. `seiten_route`. Ausgenommen sind `/marke` selbst und die Wege der Einrichtung.

- [ ] **Step 4: Run, expect PASS**, dann alle Oberflächen-Tests: keine neuen Fehlschläge.

- [ ] **Step 5: Commit** — `feat(marketing): Einrichtung und Markenliste folgen der Marke der Anfrage`

---

### Task 4: Editor und Wege über eine Kennung prüfen die Marke

**Files:**
- Modify: `api/oberflaeche/editor.py` (`_firma_des_inhalts` ~484, Routen ~921-950, `medien` ~465, `vorschau_bild` ~476, `medien/zuordnung` ~524)
- Modify, wo eine Kennung ohne `mandant` an `daten` geht: `api/oberflaeche/plan.py` (~615-671), `api/oberflaeche/bestellen.py` (`folge_abbrechen`), `api/oberflaeche/entwuerfe.py` (`entwurf`, `einreichen`, `chat_*`)
- Test: `spaces/marketing/tests/test_oberflaeche_marke_kennung.py`

**Interfaces:**
- Consumes: `firma_der_anfrage`, `FirmaWahl.fest` (Aufgabe 2); `medien_mandant.ist_fremd(name, mandant, sicht(mandant))`.
- Produces: `editor._inhalt_der_firma(iid: str, wahl: FirmaWahl) -> dict | None`. Bei `fest` gibt es `None` für einen Inhalt einer anderen Marke, und der Aufrufer antwortet 404.

- [ ] **Step 1: Write the failing tests** (Kopf `markeb`, Inhalt `n1` gehört `vibemind`):
  - `test_editor_fremder_inhalt_404`: `GET /oberflaeche/editor/n1`, Speichern, Einreichen, Chat, Export → je 404, und `editor.pult` bekommt keinen schreibenden Aufruf.
  - `test_editor_eigener_inhalt_geht`: Inhalt `n2` von `markeb` → 200.
  - `test_editor_medien_fremd_404`: `GET /oberflaeche/editor/medien/logo-vibemind-0123456789.png` → 404. Ein geteiltes Bild ohne Zeile in `medien_mandant` → 200.
  - `test_editor_zuordnung_mandant_aus_body_zaehlt_nicht`: Body `mandant=vibemind` → wird als `markeb` gespeichert oder mit 404 abgelehnt. Nie `vibemind`.
  - `test_plan_aendern_fremd_404`, `test_kampagne_status_fremd_404`, `test_folge_abbrechen_fremd_404`, `test_entwurf_fremd_404`: Die Kennung gehört `vibemind` → 404, und `daten` sieht keinen ändernden Aufruf.
  - `test_editor_ohne_kopf_wie_bisher`: kein Kopf, Stufe `melden` → Inhalt von `vibemind` öffnet wie heute.

- [ ] **Step 2: Run, expect FAIL.**

- [ ] **Step 3: Implement**
  - Bei `fest` lesen der Editor und jede oben genannte Route den Inhalt (bzw. Plan, Kampagne, Folge) zuerst mit der Firma der Anfrage und vergleichen dessen `mandant`. Bei Abweichung kommt dieselbe 404 wie für eine unbekannte Kennung.
  - `medien/zuordnung` nimmt die Firma der Anfrage statt des Body-Felds.
  - Ohne `fest` bleibt alles, wie es ist.

- [ ] **Step 4: Run, expect PASS**, dann alle Oberflächen-Tests: keine neuen Fehlschläge.

- [ ] **Step 5: Commit** — `fix(marketing): Editor und Kennungswege zeigen nur Inhalte der eigenen Marke`

---

### Task 5: App — Marketing und Video Studio schicken die Marke

**Files (voice, `electron-app`):**
- Modify: `marken.js` (`MARKENFAEHIG` um `'marketing'`)
- Modify: `video-quellen.js` (~22-121: `authFor` mit `marke`, Kopf der Seite abstreifen wie `mainHeaders`, Vorabprüfung mit Kopf, neue Methode `neuLadenMarke()`)
- Modify: `video-manager.js` (Konstruktor nimmt `marke`) und `main.js` (~3381: `marke: () => anmeldung.marke().slug` an den VideoManager)
- Modify: `anmeldung-start.js` (`beiAenderung` ~150: nach `neuLadenMarkenfaehig()` auch `video().neuLadenMarke()`)
- Test: `marken.test.js`, `external-spaces.test.js` (die Erwartungen ~648 und ~699-703 drehen sich um), `video-quellen.test.js`, `anmeldung-start.test.js`

**Interfaces:**
- Consumes: `authFor(space, env, bearer, logger, marke)`, `markenfaehig(id, liste)`, `mainHeaders`, `neuLadenMarkenfaehig` (1a).
- Produces: `VideoQuellen.neuLadenMarke(): void`. Es lädt die Ansicht „Aus dem Marketing“ neu, wenn sie offen ist, und vergisst vorher ihren Verlauf.

- [ ] **Step 1: Write the failing tests**
  - `marken.test.js`: `markenfaehig('marketing')` ist wahr.
  - `external-spaces.test.js`: Die Marketing-Ansicht bekommt den Kopf mit der aktiven Marke, auch ohne Anmeldewert. Eine Anfrage einer fremden Seite bekommt ihn nicht. Ein Kopf, den die Seite selbst setzt, wird ersetzt. Die Vorabprüfung sendet ihn.
  - `video-quellen.test.js`:
    - `test kopf mit marke`: Die Ansicht „Aus dem Marketing“ sendet `X-VibeMind-Organisation: markeb`, die Vorabprüfung auch.
    - `test seiten-kopf wird ersetzt`.
    - `test neuLadenMarke laedt offene ansicht neu`.
    - `test neuLadenMarke ohne offene ansicht tut nichts`.
  - `anmeldung-start.test.js`: Ein echter Markenwechsel ruft `neuLadenMarke` der Video-Quellen genau einmal. Ein Wechsel auf dieselbe Marke ruft es nicht.

- [ ] **Step 2: Run `npm run -s test:unit`, expect FAIL** in genau diesen Tests.

- [ ] **Step 3: Implement** wie in Interfaces. Der Hinweis „gilt noch für alle Marken“ verschwindet für Marketing von selbst über `markeFuerSeite`.

- [ ] **Step 4: Run, expect PASS** (ganze Reihe).

- [ ] **Step 5: Beweis in einer getrennten App-Instanz** (nie die laufende App, nie Port 9223):
  - Eine Vorschau-Oberfläche starten: neues Testhilfsmodul `spaces/marketing/tests/hilfen/vorschau_marken.py` in vibemind-os.
    - Es baut aus `oberflaeche.router` eine App mit Attrappen-`daten` für `vibemind` (Newsletter „Probe A“) und `markeb` (Newsletter „Probe B“).
    - Dazu ein Einlass auf `melden`, dessen Auskunft beide erlaubt, gebunden an 127.0.0.1 auf einem freien Port.
  - Die App mit `MARKETING_UI_URL` auf diese Vorschau und eigenem Profilordner starten. Unter `vibemind` steht „Probe A“, nach dem Wechsel auf `markeb` „Probe B“.
  - Danach im Video Studio „Aus dem Marketing“: unter `markeb` nur Reels von `markeb`.
  - Zwei Bildschirmfotos in die Sitzungsablage, Pfade ins Protokoll.

- [ ] **Step 6: Commit** — voice: `feat(app): Marke an Marketing und Video Studio`; vibemind-os: `test(marketing): Vorschau mit zwei Marken für den App-Beweis`

---

### Task 6: Ausroll-Liste Welle 1b und Abgleich

**Files:**
- Create: `docs/operations/2026-12-15-orga-marken-welle-1b-ausrollen.md`
- Create: `spaces/marketing/db/pruefen_marken_abgleich.sql` (nur lesend: Marken ohne Organisation, Organisationen der Art `marke` ohne Zeile in `marketing.mandanten`, `id`s mit `_`)
- Test: `spaces/marketing/tests/test_ausrollen_1b.py`. Statisch: Die Liste nennt 114, `verify_114`, Rückweg, den Abgleich und `VIBEMIND_ZUGANG_UEBER`. Das SQL enthält kein `INSERT|UPDATE|DELETE|ALTER|DROP|CREATE`.

**Interfaces:** —

- [ ] **Step 1: Write the failing test** (wie oben).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Write the list.**
  - **Voraussetzung:** Welle 0 und 1a sind ausgerollt.
  - **Schritte**, jeder mit eigenem Ja des Betreibers und mit Rückweg:
    1. 114 auf der echten Datenbank in einer Transaktion mit `verify_114` und ROLLBACK proben.
    2. 114 einspielen, `verify_114`.
    3. Abgleich laufen lassen. Ergebnis: keine Abweichung, oder eine Liste für den Betreiber.
    4. `marketing-api` auf VM und PC mit `VIBEMIND_ZUGANG_UEBER` neu starten; Stufe unverändert.
    5. Prüfen: ohne Kopf wie bisher; mit Kopf `vibemind` dieselbe Seite.
    6. Erst dann die App mit `marketing` in `MARKENFAEHIG`.
  - **Bekannte Grenzen:**
    - Pult-, Agent- und Arbeiterwege vertrauen dem mitgegebenen `mandant` (Sales-Oberfläche, Agenten). Das ändert 1c bzw. `scharf`.
    - Der Telegram-Bot des Betreibers wählt die Firma selbst.
    - Die Arbeiter bearbeiten alle Marken.
    - `WERKBANK_ERKLAER_MARKEN` zeigt absichtlich eine fremde Marke.
    - Das Laura-Material ist eine gemeinsame Liste.
    - `video_werke.mandant` hat keinen Fremdschlüssel.
    - Außerhalb der App bleibt der Cookie-Weg, bis Marketing auf `scharf` steht.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `docs(orga): Ausroll-Liste Welle 1b`
