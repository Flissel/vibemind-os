# Organisationen und Marken, Welle 1c: Das Video folgt der aktiven Marke — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Video aus einem Rowboat-Konzept landet bei der Marke, die in der App gerade aktiv ist, und wird mit Farben, Schriften, Logo, Ton und Fakten dieser Marke gebaut.

**Architecture:**
- Die App schickt im Direkt-Modus bei jeder Anfrage an den Rowboat-Server den Kopf `X-VibeMind-Organisation` mit der aktiven Marke.
- Der Rowboat-Server legt die Marke an den Lauf. Ruft der Agent das Werkzeug `video_auftrag_aus_konzept`, setzt der Kern das Argument `marke` selbst. Was das Modell dort einträgt, wird verworfen.
- Der Dienst Rowboat-Aufträge schreibt die Marke als `firma` in den Auftrag an Sales. Sales nimmt sie an, wenn der Laden für sie freigegeben ist, und antwortet mit der Marke, an die das Video geht.
- Ab dem Auftragsbuch gilt der vorhandene Weg: Marketing und der Werkbank-Arbeiter arbeiten schon heute je Werk mit dem Mandanten der Auftragszeile.
- Jeder Teil verhält sich ohne Marke wie heute. Die Teile können deshalb einzeln ausgerollt werden.

**Tech Stack:** Python 3.11 (FastMCP-Dienst, FastAPI in Sales und Marketing, pytest), TypeScript (Rowboat-Kern und -Server, vitest), Electron mit `node:test`.

**Spec:** `docs/superpowers/specs/2026-12-14-organisationen-marken-stufe-1-design.md`, Abschnitt 8 mit dem Nachtrag vom 16.12., dazu Abschnitt 0 und „Grenzen und Risiken“.

**Repos und Zweige** (alle heißen `cc/orga-1c`):
- vibemind-os ab master `01b0ae5c`, Arbeitsbaum `<arbeitsbaum-vos>`.
- sales-claw ab dem Stand, den vibemind-os pinnt (`192f1afc`), Arbeitsbaum `<arbeitsbaum-sales>`.
- voice ab main `94551b8`, Arbeitsbaum `<arbeitsbaum-voice>`.
- Rowboat-Fork ab `cc/haengender-lauf` (`d4d2eeb37`, der Stand, der zentral läuft), Arbeitsbaum `<arbeitsbaum-fork>`. Der Zweig bleibt lokal und wird nie gepusht. Die Kopie des Forks in vibemind-os (`spaces/rowboat/rowboat`) fasst dieser Plan nicht an; ihr Abgleich ist eine eigene, offene Arbeit.

**Platzhalter:** `<projekt-python>`, `<temp-ordner>`, `<betriebs-voice>` wie in Plan 1b. `<wissens-ordner>` ist die Ablage der Firmenordner (`companys/`).

**Überschneidungen mit offenen Claims:**
- `cc-video-skills` (nur Entwurf) liest `spaces/marketing` und `spaces/video`. Kein gemeinsamer Schreibbereich.
- `cc-unterlagen-stil` betrifft Stilprofil und Werkbank. Dieser Plan ändert in `werkbank_arbeiter.py` nur `erklaer_rahmen` (eine Zeile) und in `api/werkbank.py` nur die Abfrage, die dem Arbeiter das Werk gibt. Vor Aufgabe 5 den Stand des Claims lesen.

## Entscheidungen des Betreibers (16.12.)

1. **Die aktive Marke gilt.** Nennt das Konzept eine andere Marke, geht das Video trotzdem an die aktive Marke. Rowboat sagt das in einem Satz.
2. **Jede Marke bekommt später ein eigenes Video-Setup** (Rahmen, Figur, Folien, Stimme, Avatare zum Auswählen). Das ist ein eigener Plan nach 1c.
3. **Bis dahin nutzen alle Marken die heutige Figur** und den heutigen Rahmen.

## Meine Festlegungen (vom Betreiber am 16.12. mit dem Plan bestätigt)

1. Die Marke kommt über den Aufruf an (Ansatz B im Nachtrag), nicht über das Modell.
2. Ohne aktive Marke bleibt alles wie heute: Es gilt `firma` aus dem Konzept, sonst die Marke des Ladens. Das betrifft Rowboat im Embed-Modus, Hintergrund-Läufe und eine ältere App.
3. Die Konzeptdatei wird beim Übergeben nicht verändert. Die Marke steht am Auftrag.
4. Der eine Sales-Laden wird für alle eingerichteten Marken freigegeben. Die Liste pflegt der Betreiber.
5. Der Behelf `WERKBANK_ERKLAER_MARKEN` (eine Videoreihe im Aussehen einer anderen Marke) wird beim Ausrollen abgeschaltet. Videos, die über den Behelf entstanden sind, bleiben bei der Marke, unter der sie angelegt wurden.
6. Die Tagesgrenzen (Videos je Tag in Sales, gesprochene Szenen je Tag) gelten weiter für alle Marken zusammen.
7. Alle Marken sprechen vorerst mit derselben Stimme.
8. Reels und Newsletter in der Sales-Oberfläche bleiben bei der Marke des Ladens. Die Pult-Routen, die Sales mit `X-Pult-Key` ruft, ändert dieser Plan nicht.
9. Der Reiter Rowboat bleibt in der App als „gilt für alle Marken“ gekennzeichnet. Das Wissen in Rowboat wird erst mit der Rowboat-Zentrale (Stufe 2) je Marke getrennt.

## Was am Werkbank-Arbeiter je Marke eingestellt sein muss

Der Arbeiter liest je Werk den Mandanten der Auftragszeile. Dieser Plan ändert daran nichts. Die Tabelle sagt, was eine Marke braucht, damit ihr Video nach ihr aussieht.

| Was | Wo es liegt | Je Marke? | Ohne Eintrag |
|---|---|---|---|
| Marke eingerichtet (Zeile in `marketing.mandanten`, aktiv) | Einrichtung in Marketing (Welle 1b) | ja, Pflicht | Video entsteht, ist in Marketing aber erst nach der Einrichtung sichtbar |
| Farben, Schriften, Logo | `<wissens-ordner>/companys/<Name der Marke>/Marke.md` samt Logo für dunklen Grund | ja | Vorgabe-Aussehen ohne Logo |
| Ton und Grund (Stilprofil) | `MARKETING_STIL_ABLAGE\<kurzname>` | ja, freiwillig | Schreibvorgabe ohne Stil der Marke |
| Fakten und Bezüge | `knowledge/Konzepte/` und der Firmenordner der Marke | ja, von selbst | nur das Konzept |
| Markenstimme | Feld `stimme` der Marke; der Name muss in `TON_ELEVENLABS_STIMMEN` stehen | ja, freiwillig | Stimme `standard` |
| Aussprache-Liste | Marketing-Oberfläche der Marke | ja, freiwillig | keine Ersetzungen |
| Name in der Kopfzeile | `marketing.mandanten.name` (neu, Aufgabe 5) | ja, von selbst | Kurzname |
| Figur | `WERKBANK_FIGUR` im Startskript | nein, eine für alle | `tux` |
| Rahmen des Erklärvideos | `WERKBANK_ERKLAER` im Startskript | nein, für alle | aus |
| Bildordner für Bildschirm-Folien | `WERKBANK_BILD_WURZELN` im Startskript | nein, für alle | keine Bildschirm-Folien |
| Code-Ordner für Code-Folien | `WERKBANK_CODE_WURZELN` im Startskript | nein, für alle | keine Code-Folien |
| Freigabe im Laden | `MARKETING_MANDANTEN_ERLAUBT` in Sales (neu, Aufgabe 1) | ja, Pflicht | Sales lehnt ab |

Bild- und Code-Ordner gelten für jede Marke. Bis zum Plan „Video-Setup je Marke“ gilt deshalb: In diesen Ordnern liegt nur, was in Videos jeder Marke stehen darf.

## Global Constraints

- Ein Bereich nimmt die Organisation nie aus dem Text einer Anfrage oder vom Sprachmodell (Entwurf, Abschnitt 0). Für den Rowboat-Lauf heißt das: nur aus dem Kopf der Anfrage, und nur wenn der Besitzer-Schlüssel sie schickt.
- Der Kurzname einer Marke folgt `^[a-z][a-z0-9]{1,30}$`. Jede Stelle prüft das selbst.
- Ohne Marke verhält sich jeder Teil genau wie vor diesem Plan.
- Seit dem Selbstlauf (10.12.) legt Sales den Auftrag sofort an. Kein Test und kein Text darf sich auf ein späteres Ja eines Menschen verlassen.
- `konzept_lesen.py` und die gemeinsamen Prüfvektoren (`konzept_vektoren.json`) bleiben unverändert. `firma` bleibt freiwillig.
- Keine Datenbank-Migration in diesem Plan.
- Die Repos sind öffentlich: keine echten Namen, Adressen, Hostnamen, Kunden oder Schlüssel. Testdaten heißen `vibemind`, `markeb`, `acme`, `example.invalid`.
- Nie die echte Datenbank, die VM, den Mini-PC, den PC-Betrieb oder die laufende App anfassen. Nichts pushen, nichts mergen, keinen Dienst neu starten.
- Kein Aufruf eines Sprachmodells, von ElevenLabs oder Higgsfield in Tests.
- Commits: Conventional Commits auf Deutsch, Dateien einzeln mit `git add <pfad>`, am Ende `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Texte für Menschen auf Deutsch mit echten Umlauten. Der Skill-Text bleibt englisch wie die Datei. Im Python-Code bleibt die Schreibweise der Datei.
- Testbefehle:
  - vibemind-os, aus der Wurzel: `<projekt-python> -m pytest <pfad> -q -p no:cacheprovider --basetemp <temp-ordner>\pt-o1c`.
  - sales-claw: wie im Kopf von `sales-mcp/tests/test_auftraege_api.py` beschrieben (im Container gegen `sales_test`). Nie mit `--env-file .env`.
  - Fork, in `apps/x`: `npm run test:shared`, `npm run test:core`, `npm run test:server`.
  - App, in `electron-app`: `npm run -s test:unit`. `node_modules` ist eine Verknüpfung auf `<betriebs-voice>\electron-app\node_modules` (anlegen und lösen wie in Plan 1b). Nie `npm install`.
- Vor Aufgabe 1 läuft jede betroffene Testreihe einmal auf dem Ausgangsstand. Bekannte Fehlschläge werden notiert. Später zählt, dass keiner dazukommt.

## Review Focus

1. **Das Modell trägt selbst `marke: "acme"` ein, die App ist auf `markeb`.** Erwartet: Der Auftrag geht an `markeb`. Ohne aktive Marke wird `marke` ganz entfernt. Abgedeckt in Aufgabe 3.
2. **Die Marke wird gewechselt, während ein Lauf arbeitet.** Erwartet: Für diesen Lauf gilt die Marke vom Start des Laufs, und die Antwort des Werkzeugs nennt sie. Die nächste Nachricht läuft mit der neuen Marke. Abgedeckt in Aufgabe 3 und 2.
3. **Die aktive Marke ist im Laden nicht freigegeben.** Erwartet: ein klarer Satz mit dem Namen der Marke, kein Auftrag, keine offene Übergabe. Nie still die Marke des Ladens. Abgedeckt in Aufgabe 1.
4. **Das Konzept nennt `firma: "Acme"`, aktiv ist `markeb`.** Erwartet: Auftrag für `markeb`, dazu der Satz, dass das Konzept eine andere Marke nennt. Abgedeckt in Aufgabe 2.
5. **Kein Kopf (Embed-Modus, Hintergrund-Lauf, ältere App).** Erwartet: wie heute, und die Antwort nennt die Marke des Ladens, damit der Betreiber sieht, wohin das Video geht. Abgedeckt in Aufgabe 1 und 2.
6. **Kaputter Kopf (`X-VibeMind-Organisation: Marke B`).** Erwartet: 400 vom Rowboat-Server, kein Lauf mit der Marke des Ladens. Abgedeckt in Aufgabe 4.

---

### Task 1: Sales nimmt die Marke aus dem Auftrag, wenn der Laden freigegeben ist

**Repo:** sales-claw.

**Files:**
- Modify: `sales-mcp/video_uebergabe.py` (neue Funktion, `_bestellung`, neue Sätze)
- Modify: `sales-mcp/ui_auftraege_api.py:147-152` und `_angelegt`
- Modify: `.env.example:52-55`, `docker-compose.yml:243,1267,1407`, `deploy/laeden/beispiel.env`, `docs/03_RUNBOOK.md:4408-4420`
- Test: `sales-mcp/tests/test_video_uebergabe.py`, `test_auftraege_api.py`, `test_uebergaben_nachholen.py`

**Interfaces:**
- Produces:
  - `video_uebergabe.marke_des_auftrags(konzept: dict) -> tuple[str | None, str | None]`: `(mandant, None)` oder `(None, Satz)`.
  - Umgebung `MARKETING_MANDANTEN_ERLAUBT`: Kurznamen, durch Komma getrennt. Leer heißt: nur `MARKETING_MANDANT`.
  - Antwort von `POST /api/auftraege/video` bei Erfolg: `{"status":"angelegt","auftrag":"<8 hex>","marke":"<kurzname>","link"?}`.
  - `SATZ_MARKE_NICHT_FREI = "Dieser Laden ist für die Marke {marke} nicht freigegeben."`

- [ ] **Step 1: Write the failing tests**
  - `test_marke_ohne_firma_ist_laden`: `MARKETING_MANDANT=vibemind`, Konzept ohne `firma` → `("vibemind", None)`.
  - `test_marke_aus_liste`: Liste `markeb, acme`, `firma: "markeb"` → `("markeb", None)`.
  - `test_marke_gross_geschrieben`: `firma: " MarkeB "` → `("markeb", None)` (getrimmt, ohne Groß- und Kleinschreibung; das Ergebnis ist der Eintrag der Liste).
  - `test_marke_nicht_frei`: Liste leer, `firma: "markeb"` → `(None, "Dieser Laden ist für die Marke markeb nicht freigegeben.")`.
  - `test_marke_kein_kurzname`: `firma: "Marke B GmbH"` → `(None, SATZ_FIRMA)`; der freie Text steht nicht im Satz.
  - `test_liste_mit_ungueltigem_eintrag`: Liste `markeb, Marke_B,` → nur `markeb` zählt, eine Warnzeile ohne den Wert.
  - `test_ohne_laden_marke`: `MARKETING_MANDANT` leer → `(None, SATZ_KEINE_FIRMA)`, auch wenn `firma` in der Liste steht.
  - API: `test_video_fuer_freigegebene_marke`: Auftrag wird mit `mandant="markeb"` an `auftrag_buch` gegeben, Antwort trägt `"marke": "markeb"`.
  - API: `test_video_ohne_firma_antwortet_mit_laden_marke`: Antwort trägt `"marke": "vibemind"`.
  - API: `test_video_nicht_frei_400`: 400 mit `SATZ_MARKE_NICHT_FREI`, keine Zeile in `video_uebergabe`.
  - Nachholen: `test_nachholen_prueft_liste_erneut`: Übergabe für `markeb` gespeichert, Liste danach leer → abgelehnt mit `SATZ_MARKE_NICHT_FREI`, die Übergabe wird verworfen (der Satz steht nicht in `SAETZE_LADEN`).
- [ ] **Step 2: Run the tests, expect FAIL** (`marke_des_auftrags` gibt es nicht).
- [ ] **Step 3: Implement `marke_des_auftrags` in `video_uebergabe.py`** und rufe sie an beiden Stellen (`ui_auftraege_api.video`, `_bestellung`) statt der doppelten Prüfung. `_angelegt(aid, marke)` nimmt die Marke in die Antwort.
- [ ] **Step 4: Trage `MARKETING_MANDANTEN_ERLAUBT` ein** in `.env.example` (leer, mit einer Zeile Erklärung), in den drei Diensten von `docker-compose.yml`, die `MARKETING_MANDANT` schon bekommen, in `deploy/laeden/beispiel.env` und im Runbook neben `MARKETING_MANDANT`.
- [ ] **Step 5: Run the tests, expect PASS;** dazu die ganze Reihe `sales-mcp/tests`, kein neuer Fehlschlag.
- [ ] **Step 6: Commit** `feat(auftraege): Marke aus dem Auftrag, wenn der Laden freigegeben ist`.

### Task 2: Rowboat-Aufträge nimmt `marke` an und nennt sie in der Antwort

**Repo:** vibemind-os.

**Files:**
- Modify: `spaces/rowboat/deploy/headless/auftraege/server.py` (`BESCHREIBUNG`, `rumpf_bauen`, `Dienst.uebergeben`, `_uebergeben`, `antwort_deuten`, Werkzeug in `bauen`)
- Test: `spaces/rowboat/tests/test_auftraege_server.py`

**Interfaces:**
- Consumes: Antwortfeld `marke` aus Aufgabe 1 (fehlt es, weil Sales noch alt ist, fehlt es auch in der eigenen Antwort).
- Produces:
  - Werkzeug `video_auftrag_aus_konzept(pfad: str, marke: str | None = None) -> dict`. Beschreibung des Feldes: „Setzt Rowboat selbst aus der aktiven Marke der App. Nicht ausfüllen.“
  - `rumpf_bauen(video: dict, pfad: str, marke: str | None = None) -> dict`: Mit `marke` ist `konzept["firma"] = marke`, egal was das Konzept nennt.
  - Ergebnis bei Erfolg: `{"status":"angelegt","auftrag":…,"marke"?: "<kurzname>","hinweis"?: "<Satz>","link"?}`.
  - `SATZ_MARKE_UNGUELTIG = "Die Marke ist ungültig. Es wurde nichts angelegt."`
  - `SATZ_MARKE_GEWECHSELT = "Das Konzept nennt die Marke {alt}. Das Video geht an die aktive Marke {neu}."`

- [ ] **Step 1: Write the failing tests**
  - `test_marke_steht_als_firma_im_rumpf`: Konzept ohne `firma`, `marke="markeb"` → gesendeter Rumpf hat `konzept.firma == "markeb"`.
  - `test_marke_geht_vor_konzept`: Konzept mit `firma: "Acme"`, `marke="markeb"` → Rumpf `markeb`, Ergebnis trägt `hinweis == "Das Konzept nennt die Marke Acme. Das Video geht an die aktive Marke markeb."`.
  - `test_gleiche_marke_ohne_hinweis`: `firma: " MarkeB "`, `marke="markeb"` → kein `hinweis`.
  - `test_hinweis_gesaeubert`: `firma` mit Zeilenumbruch und 500 Zeichen → `hinweis` ist eine Zeile, `alt` höchstens 40 Zeichen.
  - `test_ohne_marke_wie_bisher`: Rumpf ist byte-gleich zu dem von heute (mit und ohne `firma` im Konzept).
  - `test_marke_ungueltig`: `marke="Marke B"`, `"a"`, `""`, `7` → `{"fehler": SATZ_MARKE_UNGUELTIG}`, nichts gesendet.
  - `test_antwort_reicht_marke_durch`: Sales antwortet mit `"marke": "markeb"` → im Ergebnis. Mit `"marke": "x y"` → fällt weg.
  - `test_protokoll_nennt_marke`: Die Protokollzeile endet auf `marke=markeb` bzw. `marke=-`.
- [ ] **Step 2: Run the tests, expect FAIL.**
- [ ] **Step 3: Implement** die Änderungen. `marke` wird vor dem Lesen der Datei geprüft.
- [ ] **Step 4: Run the tests, expect PASS;** dazu `spaces/rowboat/tests/test_auftraege_konzept.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(rowboat-auftraege): aktive Marke als Argument, Antwort nennt die Marke`.

### Task 3: Rowboat-Kern trägt die Marke am Lauf und setzt das Argument selbst

**Repo:** Rowboat-Fork, in `apps/x`.

**Files:**
- Modify: `packages/shared/src/turns.ts:203-205` (Feld am Lauf)
- Modify: `packages/core/src/runtime/sessions/api.ts:44-49`, `sessions/sessions.ts:430-446`
- Modify: `packages/core/src/runtime/turns/runtime.ts:208-214,1164-1169`
- Modify: `packages/core/src/runtime/bridges/tool-registry.ts`, `bridges/real-tool-registry.ts:182`, `tools/exec-tool.ts:40`
- Create: `packages/core/src/runtime/tools/domains/mcp-marke.ts`
- Modify: `packages/core/src/runtime/tools/domains/mcp.ts:122-131`
- Modify: `packages/shared/src/vertraute-mcp-werkzeuge.ts` (nur der Kommentar zur Begründung)
- Modify: `packages/core/src/runtime/assembly/skills/konzept/skill.ts` (Schritt 5)
- Test: `packages/core/src/runtime/tools/domains/mcp-marke.test.ts`, dazu je ein Fall neben den vorhandenen Tests für `channel` (`sessions`, `turns/runtime`)

**Interfaces:**
- Produces:
  - `SendMessageConfig.organisation?: string` und `TurnCreated.config.organisation?: string` (Schema: `^[a-z][a-z0-9]{1,30}$`, freiwillig).
  - `ToolContext.organisation?: string`.
  - `argumenteMitMarke(serverName: string, toolName: string, args: Record<string, unknown>, organisation: string | undefined): Record<string, unknown>` in `mcp-marke.ts`.

- [ ] **Step 1: Write the failing tests**
  - `mcp-marke.test.ts`:
    - vertrautes Werkzeug (`rowboat-auftraege` / `video_auftrag_aus_konzept`), `organisation: "markeb"`, Argumente `{pfad, marke: "acme"}` → `{pfad, marke: "markeb"}`.
    - dasselbe ohne `organisation` → `{pfad}` (das `marke` des Modells ist entfernt).
    - anderes Werkzeug oder anderer Server → Argumente unverändert, auch ein eigenes `marke`.
    - Die Eingabe wird nicht verändert (neues Objekt).
  - Lauf: `sendOrQueueMessage` mit `config.organisation = "markeb"` → das gespeicherte `turn_created` trägt sie, und der `ToolContext` eines Werkzeugaufrufs in diesem Lauf auch.
  - Lauf: Eine zweite Nachricht mit `organisation = "acme"`, während der erste Lauf arbeitet, ändert dessen `ToolContext` nicht.
  - Lauf: Wo ein Kind-Lauf `channel` vom Eltern-Lauf erbt, erbt er auch `organisation` (ein Fall je Stelle, an der `channel` kopiert wird).
  - Schema: `organisation: "Marke B"` wird abgelehnt.
- [ ] **Step 2: Run `npm run test:core` und `npm run test:shared`, expect FAIL.**
- [ ] **Step 3: Implement** nach dem Muster von `channel`: gleiche Stellen, gleiche Reihenfolge. `executeMcpTool` ruft `argumenteMitMarke(serverName, toolName, args, ctx?.organisation)` vor `executeTool`. Der Vorfilter ist `istVertrauterMcpName`.
- [ ] **Step 4: Bring die Texte auf Stand**
  - Kommentar in `vertraute-mcp-werkzeuge.ts`: Das Werkzeug legt den Auftrag seit dem Selbstlauf sofort an. Die Marke setzt der Kern, nicht das Modell.
  - `skill.ts`, Schritt 5: Der Agent trägt `marke` nie selbst ein und nennt dem Nutzer die Marke aus dem Ergebnis (`marke`) und, wenn vorhanden, den `hinweis` wörtlich.
- [ ] **Step 5: Run `npm run test:shared` und `npm run test:core`, expect PASS.**
- [ ] **Step 6: Commit** `feat(runtime): aktive Marke am Lauf, Kern setzt das Argument der Videouebergabe`.

### Task 4: Rowboat-Server liest den Kopf

**Repo:** Rowboat-Fork, in `apps/x`.

**Files:**
- Modify: `apps/server/src/auth-context.ts`, `apps/server/src/server.ts:158-183`, `apps/server/src/core-deps.ts:1108-1110`
- Test: neben den vorhandenen Tests von `server.ts` und `auth-context.ts`

**Interfaces:**
- Consumes: `SendMessageConfig.organisation` aus Aufgabe 3.
- Produces: `AuthScope.organisation?: string`, `currentOrganisation(): string | null`. Kopf `x-vibemind-organisation`.

- [ ] **Step 1: Write the failing tests**
  - Besitzer-Schlüssel mit Kopf `markeb` → `sessions:sendOrQueueMessage` gibt dem Kern `config.organisation === "markeb"`.
  - Ohne Kopf → `config` hat kein Feld `organisation`.
  - Kopf `Marke B` oder leer → 400 mit `code: "invalid_organisation"`, kein Aufruf des Kerns.
  - Eingeschränkter Schlüssel (`scoped`) oder Besitzer-Schlüssel mit `x-rowboat-principal: restricted` und Kopf `markeb` → der Kopf wird nicht beachtet, `config` hat kein Feld.
  - Ein Feld `organisation` im JSON der Anfrage erreicht den Kern nicht (das Schema in `ipc.ts` bleibt, wie es ist).
- [ ] **Step 2: Run `npm run test:server`, expect FAIL.**
- [ ] **Step 3: Implement:** Die Anmelde-Stufe in `server.ts` prüft den Kopf und gibt ihn `runWithAuth` mit. Der Handler mischt `currentOrganisation()` in `config`.
- [ ] **Step 4: Run `npm run test:server`, expect PASS.**
- [ ] **Step 5: Commit** `feat(server): Kopf X-VibeMind-Organisation gilt fuer den Lauf`.

### Task 5: Kopfzeile des Videos zeigt den Namen der Marke, Behelf im Startskript aus

**Repo:** vibemind-os.

**Files:**
- Modify: `spaces/marketing/api/werkbank.py` (die Abfrage um Zeile 1212, die dem Arbeiter `_video_werk_json` gibt)
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py:1057` (`erklaer_rahmen`)
- Modify: `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1:270-276`
- Test: `spaces/marketing/tests/` neben den vorhandenen Tests für `erklaer_rahmen` und für die Arbeiter-Route

**Interfaces:**
- Produces: Feld `mandant_name` im Werk, das der Arbeiter bekommt (Text aus `marketing.mandanten.name`, leer ohne Zeile).

- [ ] **Step 1: Write the failing tests**
  - `test_werk_traegt_mandant_name`: Die Route gibt `mandant_name` mit; ohne Zeile in `mandanten` ist es `""`.
  - `test_rahmen_firma_ist_name_der_marke`: `werk = {"mandant": "markeb", "mandant_name": "Marke B GmbH", …}` → `erklaer_rahmen(...)["firma"] == "Marke B GmbH"`.
  - `test_rahmen_firma_ohne_name`: ohne `mandant_name` → `"markeb"` wie heute.
  - `test_rahmen_eingabe_firma_geht_vor`: `eingabe.firma` gewinnt weiter.
  - `test_startskript_ohne_erklaer_marken`: Das Startskript setzt `WERKBANK_ERKLAER_MARKEN` nicht mehr; `WERKBANK_FIGUR = 'tux'` und `WERKBANK_ERKLAER = '1'` bleiben.
- [ ] **Step 2: Run the tests, expect FAIL.**
- [ ] **Step 3: Implement.** Im Startskript den Eintrag `WERKBANK_ERKLAER_MARKEN` samt seinen Kommentarzeilen entfernen und in einer Zeile festhalten, dass die Marke seit Welle 1c am Auftrag steht. Der Code des Behelfs im Arbeiter bleibt.
- [ ] **Step 4: Run the tests, expect PASS;** dazu die Reihe `spaces/marketing/tests`, kein neuer Fehlschlag.
- [ ] **Step 5: Commit in zwei Teilen,** damit das Ausrollen sie trennen kann:
  - `feat(werkbank): Kopfzeile nennt den Namen der Marke` (API, Arbeiter und ihre Tests).
  - `chore(werkbank): Behelf fuer fremdes Aussehen im Startskript aus` (Startskript und sein Test).

### Task 6: App schickt die aktive Marke an den Rowboat-Server

**Repo:** voice, in `electron-app`.

**Files:**
- Modify: `rowboat-direkt-verbindung.js` (Option und Kopf in `rpc`)
- Modify: `rowboat-direkt-client.js` (Option durchreichen), `rowboat-modus.js` (Direkt-Stapel), `main.js` (dort, wo der Stapel gebaut wird: `aktiveMarke` aus Zeile 206 übergeben)
- Test: `rowboat-direkt-verbindung.test.js`, `rowboat-direkt-client.test.js`

**Interfaces:**
- Consumes: `KURZNAME` aus `marken.js`.
- Produces: `createRowboatDirektVerbindung({ …, organisation?: () => string })`. Bei jedem `rpc` wird der Rückruf neu gefragt.

- [ ] **Step 1: Write the failing tests**
  - `organisation: () => 'markeb'` → jeder `rpc` trägt den Kopf `x-vibemind-organisation: markeb`.
  - Der Rückruf gibt erst `markeb`, dann `acme` → der zweite `rpc` trägt `acme` (kein Neuaufbau nötig).
  - Rückruf fehlt, gibt `''`, wirft oder gibt `Marke B` → kein Kopf, der `rpc` läuft trotzdem.
  - `GET /health` und der WebSocket-Aufbau tragen den Kopf nie.
  - Der Client reicht `deps.organisation` an die Verbindung weiter.
- [ ] **Step 2: Run `npm run -s test:unit`, expect FAIL.**
- [ ] **Step 3: Implement.** Der Embed-Weg bleibt unverändert.
- [ ] **Step 4: Run `npm run -s test:unit`, expect PASS.**
- [ ] **Step 5: Commit** `feat(rowboat): aktive Marke als Kopf an den Rowboat-Server`.

### Task 7: Ausroll-Liste schreiben

**Repo:** vibemind-os.

**Files:**
- Create: `docs/operations/2026-12-16-orga-marken-welle-1c-ausrollen.md` (Form wie `2026-12-15-orga-marken-welle-1b-ausrollen.md`: jeder Schritt mit eigenem Ja, Rückweg je Schritt, Platzhalter statt echter Pfade und Namen)

- [ ] **Step 1: Schreibe die Liste** nach der Reihenfolge unten. Jeder Schritt nennt Stand vorher, Befehl, Prüfung und Rückweg.
- [ ] **Step 2: Commit** `docs: Ausroll-Liste Orga und Marken Welle 1c`.

## Ausroll-Reihenfolge

Ausrollen, Neustarts und Zusammenführen fragt nur die Koordination beim Betreiber an. Jeder Schritt braucht ein eigenes Ja. Jeder Teil verhält sich ohne Marke wie heute, deshalb ändert sich für den Betreiber erst mit Schritt 6 etwas.

**Voraussetzungen**
- Welle 1a und 1b sind ausgerollt (1b mit Migration 114), auch ihre App-Teile.
- Jede Marke, für die Videos entstehen sollen, ist in Marketing eingerichtet (Prüfung: aktive Zeile in `marketing.mandanten`).
- Im Firmenordner der Marke liegen `Marke.md` und das richtige Logo für dunklen Grund.
- Geprüft ist, in welchem Modus die App Rowboat öffnet. Nur im Direkt-Modus kommt die Marke an.

**Schritte**
1. **Sales, Code.** Liste noch leer. Prüfung: Ein Auftrag ohne `firma` entsteht wie bisher, die Antwort nennt die Marke des Ladens. Achtung: Das Update-Skript von Sales zieht Marketing mit; mit leerem `MARKETING_OS` überspringen.
2. **Rowboat-Aufträge, neues Abbild.** Prüfung: Werkzeug ohne `marke` wie bisher.
3. **Marketing-API und Werkbank-Arbeiter** (nur der erste Commit von Aufgabe 5, die Kopfzeile). Der Behelf im Startskript bleibt noch an, damit zwischen Schritt 3 und 6 kein Video der Reihe im falschen Aussehen entsteht.
4. **Rowboat-Server, schmal** (Kern an Ort übersetzen, nur die Server-Datei tauschen). Prüfung: Anfrage ohne Kopf wie bisher, kaputter Kopf gibt 400.
5. **Sales, Liste setzen:** `MARKETING_MANDANTEN_ERLAUBT` mit den eingerichteten Marken, betroffene Sales-Dienste neu starten.
6. **App.** Ab hier gilt die aktive Marke.
7. **Probe mit einer zweiten Marke.** Ein Konzept übergeben, Antwort nennt die Marke, das Video erscheint in Marketing unter dieser Marke im richtigen Aussehen. Braucht ein eigenes Ja, weil dabei Sprachmodell und ElevenLabs laufen.
8. **Behelf abschalten:** zweiter Commit von Aufgabe 5 (Startskript), Arbeiter neu starten.

**Rückweg:** je Schritt der vorige Stand des einen Teils. Der schnellste Rückweg für alles ist Schritt 5 rückwärts: Liste leeren, dann lehnt Sales jede andere Marke ab.

## Bekannte Grenzen

- Ob eine freigegebene Marke in Marketing eingerichtet ist, prüft niemand. Ein Video für eine nicht eingerichtete Marke entsteht im Vorgabe-Aussehen und ist erst nach der Einrichtung sichtbar. Die Prüfung gehört ins Auftragsbuch (Welle 1d).
- Bild- und Code-Ordner, Figur, Rahmen und Stimme sind für alle Marken gleich (eigener Plan „Video-Setup je Marke“).
- Im Embed-Modus von Rowboat, bei Hintergrund-Läufen und bei direkten Werkzeugaufrufen ohne Lauf kommt keine aktive Marke an.
- Dasselbe Konzept kann nacheinander für zwei Marken übergeben werden. Der Doppelschutz gilt je Marke.
- Das Wissen in Rowboat ist nicht nach Marken getrennt (Stufe 2).

## Nicht in diesem Plan

- Video-Setup je Marke: Rahmen, Figur, Folien, Stimme und Bildordner als Daten der Marke, Avatare zum Auswählen.
- Die Werkbank als Agentensystem (Entwurf „Video-Skills und Hermes-Regie“, eigene Sitzung).
- Event-Management und Auftragsbuch (Welle 1d).
