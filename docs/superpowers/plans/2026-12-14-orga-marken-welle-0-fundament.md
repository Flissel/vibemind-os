# Organisationen und Marken, Welle 0 (Fundament) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Zugangsdienst kennt eine übergeordnete Organisation und Marken-Organisationen, der Einlass nimmt Anfragen für jede Marke unter derselben übergeordneten Organisation an, und die App wechselt die Marke oben in der Titelleiste ohne Neustart und legt neue Marken an.

**Architecture:** Zwei Spalten an `zugang.organisation` (`art`, `ueber_mitarbeit`) und eine reine Funktion für die Regelkette über die übergeordnete Organisation. Die Auskunft beantwortet Anfragen für eine Marke auch für Mitglieder und Schlüssel der übergeordneten Organisation. Der Einlass bekommt einen optionalen Parameter `organisation` und die Einstellung `VIBEMIND_ZUGANG_UEBER`. In der App wird die Organisationswahl der Sitzung zu einem Wechsel im laufenden Betrieb; ein Knopf in der Titelleiste öffnet ein natives Menü wie der Kontoknopf.

**Tech Stack:** Python 3.12, FastAPI, psycopg, pytest (vibemind-os); Electron, CommonJS, `node:test` (voice).

**Spec:** `docs/superpowers/specs/2026-12-14-organisationen-marken-stufe-1-design.md` (freigegeben 14.12.). Dieser Plan deckt Welle 0: Abschnitte 0, 1, 2, 3, 5, 6 und 10. Abschnitte 4, 7, 8, 9 sind Welle 1.

## Global Constraints

- Zwei Repos, je ein Arbeitsbaum, nie im Betriebs-Checkout arbeiten:
  - vibemind-os: `C:\Users\User\ClaudeWork\wt-orga-marken`, Zweig `cc/orga-marken` (existiert).
  - voice: `C:\Users\User\ClaudeWork\wt-orga-marken-voice`, Zweig `cc/orga-marken` ab `origin/main` (Task 6 legt ihn an).
- Öffentliche Repos: in Code, Tests, Kommentaren und Commits nur erfundene Daten (`acme`, `marke-b` gibt es nicht, Beispiele `vibemind`, `markeb`, `markec`); keine Personennamen, Hosts, Adressen, Schlüssel.
- Marken-Kurzname: `^[a-z][a-z0-9]{1,30}$` (weder `-` noch `_`). Kurzname der übergeordneten Organisation: bestehende Regel `^[a-z][a-z0-9-]{1,62}$`.
- Höchstens eine Organisation mit `art = 'ueber'`.
- Kopf der App: `X-VibeMind-Organisation`. Einstellung am Dienst: `VIBEMIND_ZUGANG_UEBER`.
- Der Desktop Space hängt nicht an der Marke. In Welle 0 ist die Liste der markenfähigen Bereiche leer.
- `spaces/zugang/einlass.py` bleibt nur Standardbibliothek plus `vertrauen.py`.
- Tests vibemind-os: `python -m pytest <pfad> -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\pt-om` mit dem Python der äußeren `.venv` (`C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe`), aus dem Wurzelordner des Arbeitsbaums. Tests App: `node --test <datei>` im Ordner `electron-app`; jede neue Testdatei in `package.json` bei `test:unit` anhängen.
- Commits: Conventional Commits auf Deutsch, Dateien einzeln `git add`, Schluss `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Nichts ausrollen, keine echte Datenbank, kein Neustart laufender Dienste oder der laufenden App. Ausrollen steht in Task 9 nur als Liste.

## Review Focus

1. Eine Person ist direkt Mitglied einer Marke **und** Mitglied der übergeordneten Organisation: Es gilt nur die direkte Mitgliedschaft, auch wenn sie dort gesperrt ist (keine Umgehung einer Sperre über den zweiten Weg). → Task 3.
2. Derselbe Wert (Anmeldung oder Schlüssel) wird im Einlass für zwei Marken gefragt: zwei getrennte Gedächtnis-Einträge, nie die Antwort der einen Marke für die andere. → Task 5.
3. Ein Kopf `X-VibeMind-Organisation` mit ungültigem Wert (`../x`, `MarkeB`, `marke-b`, 32 Zeichen, leer): Ablehnung `fremd` ohne Frage an die Auskunft. → Task 5.
4. Der Wechsel der Marke scheitert (Auskunft antwortet nicht oder sagt 403): Die alte Marke bleibt aktiv, die App startet nicht neu, der Umschalter sagt es. → Task 7.
5. „Neue Marke" mit einem Namen aus Umlauten, Ziffern vorne oder Sonderzeichen: Der Vorschlag für den Kurznamen ist immer gültig oder leer; ein ungültiger eingetippter Kurzname wird vor dem Absenden abgelehnt, und der Dienst antwortet bei Verstoß 422. → Task 4 und Task 8.

---

### Task 1: Schema und Speicher kennen Art und Mitarbeit

**Files:**
- Create: `spaces/zugang/db/002_ueber_marke.sql`, `spaces/zugang/db/rueckweg/002_ueber_marke_zurueck.sql`
- Modify: `spaces/zugang/speicher.py` (`SPALTEN`, `Org`, `Speicher`, `PgSpeicher`), `spaces/zugang/tests/hilfen.py` (`SpeicherImGedaechtnis`), `spaces/zugang/deploy/speicher_probe.py` (neue Methoden mitprüfen)
- Test: `spaces/zugang/tests/test_schema.py`, neu `spaces/zugang/tests/test_ueber_speicher.py`

**Interfaces:**
- Produces:
  - `Org(id: str, kurzname: str, name: str, art: str = "marke", ueber_mitarbeit: bool = True)`
  - `Speicher.ueber_organisation() -> Org | None`
  - `Speicher.organisation_anlegen(kurzname: str, name: str, art: str = "marke") -> Org` (wirft `GibtEsSchon` auch bei zweiter `ueber`)
  - `Speicher.ueber_mitarbeit_setzen(org_id: str, an: bool) -> None`
  - `MARKE_KURZNAME = re.compile(r"[a-z][a-z0-9]{1,30}")` in `speicher.py`

- [ ] **Step 1: Tests schreiben.** In `test_schema.py` den Gleichstand `SPALTEN["organisation"] == ("id", "kurzname", "name", "angelegt_am", "art", "ueber_mitarbeit")` gegen 001+002. In `test_ueber_speicher.py` (mit `SpeicherImGedaechtnis`):
  - `test_neue_organisation_ist_marke_mit_mitarbeit`: `organisation_anlegen("markeb", "Marke B")` → `art == "marke"`, `ueber_mitarbeit is True`.
  - `test_nur_eine_ueber`: zweite `art="ueber"` → `GibtEsSchon`; `ueber_organisation()` gibt die erste.
  - `test_mitarbeit_abschalten`: nach `ueber_mitarbeit_setzen(id, False)` liefert `organisation("markeb").ueber_mitarbeit is False`.
  - `test_migration_sql`: Text von 002 enthält `CHECK (art IN ('ueber', 'marke'))`, einen eindeutigen Teilindex `WHERE art = 'ueber'` und die Prüfung `art = 'ueber' OR kurzname ~ '^[a-z][a-z0-9]{1,30}$'`.
- [ ] **Step 2: Laufen lassen, FAIL erwartet.** `python -m pytest spaces/zugang/tests/test_schema.py spaces/zugang/tests/test_ueber_speicher.py -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\pt-om`
- [ ] **Step 3: Bauen.** 002 in einer Transaktion: `art text NOT NULL DEFAULT 'marke'` mit Prüfung, `ueber_mitarbeit boolean NOT NULL DEFAULT true`, Teilindex `organisation_eine_ueber`, Prüfung `organisation_marke_kurzname`. Rückweg entfernt genau das. `PgSpeicher` liest und schreibt die zwei Spalten; `SpeicherImGedaechtnis` bildet die Eindeutigkeit nach. `speicher_probe.py` ruft die neuen Methoden in seiner Wegwerf-Transaktion.
- [ ] **Step 4: Grün,** dazu `python -m pytest spaces/zugang/tests -q …` ganz grün.
- [ ] **Step 5: Commit** `feat(zugang): Organisation kennt Art und Mitarbeit der uebergeordneten`.

### Task 2: Regelkette über die übergeordnete Organisation

**Files:**
- Modify: `spaces/zugang/regeln.py`
- Test: `spaces/zugang/tests/test_regeln.py`

**Interfaces:**
- Produces: `wirksam_ueber(marke: Regel, ueber: Regel, rest: Sequence[Regel]) -> Zugang`. `marke` und `ueber` sind Regeln der Ebene `organization`, `rest` ist `()`, `(member,)`, `(key,)` oder `(member, key)` aus der übergeordneten Organisation.

Regel: Sperre zuerst in der Reihenfolge `marke`, `ueber`, `rest` (erste gewinnt). Bereiche: `B = marke.bereiche or ∅`; `E = ueber.bereiche or ∅` (die eingebauten); `R = Schnitt aller gesetzten Bereiche in rest` (ungesetzt: keine Einschränkung). Ergebnis `(B ∩ E ∩ R) ∪ (B − E)`, sortiert.

- [ ] **Step 1: Tests schreiben:**
  - `test_ueber_ohne_eigene_regeln_bekommt_die_bereiche_der_marke`: marke `{ideas, sales}`, ueber `{ideas, sales, marketing}`, rest `()` → `("ideas", "sales")`.
  - `test_mitglied_der_ueber_schraenkt_eingebaute_ein`: rest member `{ideas}` → `("ideas",)`.
  - `test_custom_space_der_marke_bleibt`: marke `{ideas, belege}`, ueber `{ideas}`, member `{ideas}` → `("belege", "ideas")`.
  - `test_sperre_der_marke_gewinnt` und `test_sperre_des_mitglieds_der_ueber_sperrt`: `gesperrt.ebene` ist jeweils `"organization"` bzw. `"member"`, `bereiche == ()`.
  - `test_falsche_kette`: rest `(key, member)` → `ValueError`.
- [ ] **Step 2: FAIL erwartet** (`test_regeln.py`).
- [ ] **Step 3: Bauen** in `regeln.py`, `wirksam` bleibt unverändert.
- [ ] **Step 4: Grün.**
- [ ] **Step 5: Commit** `feat(zugang): Regelkette ueber die uebergeordnete Organisation`.

### Task 3: Auskunft, Liste der Organisationen und Verwalten über die übergeordnete

**Files:**
- Modify: `spaces/zugang/dienst.py` (`auskunft`, `meine_organisationen`, `verwalter`, `org_bild`)
- Test: neu `spaces/zugang/tests/test_ueber_auskunft.py`; bestehende exakte Erwartungen in `test_auskunft.py`, `test_verwaltung.py` um die neuen Felder ergänzen

**Interfaces:**
- Consumes: Task 1 (`Org.art`, `Org.ueber_mitarbeit`, `ueber_organisation`), Task 2 (`wirksam_ueber`).
- Produces (Antworten):
  - `GET /v1/zugang`: `organization = {"id", "slug", "art"}` plus `"ueber": <kurzname>` bei einer Marke, wenn es eine übergeordnete gibt; `subject` bekommt `"via": "mitglied" | "ueber"`.
  - `GET /v1/organisationen`: jede Zeile `{"id", "slug", "name", "admin", "art", "via"}`.
  - `org_bild(org)` enthält `art` und `ueber_mitarbeit`.

Entscheidungsreihenfolge in `auskunft` für Organisation X:
1. Direktes Mitglied von X bzw. Schlüssel von X → wie heute, `via: "mitglied"`. Nie Rückfall auf Schritt 2.
2. Sonst: X ist `marke`, `X.ueber_mitarbeit`, es gibt eine übergeordnete U, und das Konto ist Mitglied von U bzw. der Schlüssel gehört U → `wirksam_ueber(regel(X), regel(U), kette_rest_in_U)`, `via: "ueber"`.
3. Sonst 403 wie heute.

`meine_organisationen`: direkte Mitgliedschaften; dazu für Mitglieder von U jede Marke mit `ueber_mitarbeit`, die nicht schon direkt in der Liste steht (`via: "ueber"`, `admin` = Admin in U). Sortiert nach `slug`.

`verwalter(request, X)`: zusätzlich zugelassen ist ein nicht gesperrter Admin von U, wenn X eine Marke mit `ueber_mitarbeit` ist.

- [ ] **Step 1: Tests schreiben** (Welt mit U `plattform` art `ueber`, Bereiche `{ideas, sales, marketing}`; Marken `markeb` `{ideas, sales}` und `markec` mit `ueber_mitarbeit=False`; Konto `ben` Admin in U):
  - `test_ueber_mitglied_bekommt_marke`: Auskunft `markeb` für `ben` → 200, `spaces == ["ideas", "sales"]`, `subject.via == "ueber"`, `organization.ueber == "plattform"`, `organization.art == "marke"`.
  - `test_ohne_mitarbeit_kein_zugang`: `markec` → 403.
  - `test_direkte_sperre_wird_nicht_umgangen`: `ben` zusätzlich direktes Mitglied von `markeb`, dort gesperrt → 200 mit `access.blocked` gesetzt und `via == "mitglied"`.
  - `test_schluessel_der_ueber_gilt_fuer_marke`: Schlüssel von U → 200 für `markeb`, `subject.kind == "key"`.
  - `test_schluessel_einer_marke_gilt_nicht_fuer_andere`: Schlüssel von `markeb` für `markec` → 403.
  - `test_liste_enthaelt_marken_ueber`: `/v1/organisationen` für `ben` enthält `plattform` (`art "ueber"`, `via "mitglied"`) und `markeb` (`via "ueber"`, `admin True`), nicht `markec`.
  - `test_admin_der_ueber_verwaltet_marke`: `GET /v1/verwaltung/markeb/mitglieder` als `ben` → 200; für `markec` → 403.
- [ ] **Step 2: FAIL erwartet.**
- [ ] **Step 3: Bauen** nach der Reihenfolge oben; bestehende Tests nur um die neuen Felder ergänzen, keine Erwartung lockern.
- [ ] **Step 4: Grün,** ganzer Ordner `spaces/zugang/tests` grün.
- [ ] **Step 5: Commit** `feat(zugang): Auskunft fuer Marken ueber die uebergeordnete Organisation`.

### Task 4: Marken anlegen, Mitarbeit schalten, Einrichten, Vorschau

**Files:**
- Modify: `spaces/zugang/dienst.py`, `spaces/zugang/einrichten.py`, `spaces/zugang/tests/vorschau.py`
- Test: neu `spaces/zugang/tests/test_ueber_marken.py`; `spaces/zugang/tests/test_einrichten.py`

**Interfaces:**
- Consumes: Task 1, Task 3 (`verwalter`).
- Produces:
  - `POST /v1/ueber/marken` Körper `{"kurzname": str, "name": str}` → 201 `{"organization": org_bild}`. Erlaubt: Betreiber oder nicht gesperrter Admin von U. Bereiche der neuen Marke = Bereiche von U. Fehler: 403 ohne Recht, 409 `"Es gibt keine uebergeordnete Organisation"`, 409 `"Diesen Kurznamen gibt es schon"`, 422 `"Ungueltiger Kurzname"` (gegen `MARKE_KURZNAME`).
  - `PATCH /v1/verwaltung/{org}` Körper `{"ueber_mitarbeit": bool}` → 200 `{"organization": org_bild}`; nur Admin der Marke selbst oder Betreiber (nicht Admin von U: die Marke entscheidet über sich); 422 bei `art == "ueber"`.
  - `einrichten organisation … --art ueber` (bestehender Befehl, neue Option, Vorgabe `marke`) und neuer Befehl `einrichten marke KURZNAME NAME` (ohne Mitglieder, Bereiche von U).
  - Vorschau: U `plattform`, Marken `vibemind`, `markeb`; das Vorschau-Konto ist Admin in U und direktes Mitglied von `vibemind`.
  - Verwaltungsseite (`web/verwaltung.js`): Mit `?app=1&org=<kurzname>` ist diese Organisation vorgewählt (Spec Abschnitt 5: der Reiter zeigt die aktive Organisation). Ein unbekannter oder ungültiger Wert wird ignoriert.

- [ ] **Step 1: Tests schreiben:**
  - `test_admin_der_ueber_legt_marke_an`: 201, `art == "marke"`, Bereiche gleich U.
  - `test_kurzname_mit_bindestrich_abgelehnt`: `"marke-b"` → 422; ebenso `"Markeb"`, `"1marke"`, 32 Zeichen.
  - `test_gewoehnliches_mitglied_darf_nicht`: Mitglied von U ohne Admin → 403.
  - `test_ohne_ueber_409`.
  - `test_mitarbeit_schaltet_nur_die_marke`: Admin von U → 403; Admin der Marke → 200 und danach Auskunft über U für diese Marke 403.
  - `test_einrichten_marke`: legt `markeb` ohne Mitglieder an.
- [ ] **Step 2: FAIL erwartet.**
- [ ] **Step 3: Bauen.**
- [ ] **Step 4: Grün,** ganzer Ordner grün; `python -m spaces.zugang.tests.vorschau` startet und `/v1/organisationen` zeigt U und beide Marken.
- [ ] **Step 5: Commit** `feat(zugang): Marken anlegen und Mitarbeit schalten`.

### Task 5: Einlass für jede Marke unter derselben übergeordneten

**Files:**
- Modify: `spaces/zugang/einlass.py`, `spaces/zugang/deploy/einlass.md`
- Test: neu `spaces/zugang/tests/test_einlass_marke.py`

**Interfaces:**
- Consumes: Antwortform aus Task 3.
- Produces:
  - `KOPF_ORGANISATION = "X-VibeMind-Organisation"`
  - `organisation_aus(kopf: object) -> str | None`: Wert, wenn er `^[a-z][a-z0-9]{1,30}$` erfüllt; `""` für ungültig; `None` für fehlend.
  - `Einstellungen.ueber: str` aus `VIBEMIND_ZUGANG_UEBER` (`""` wenn leer oder ungültig).
  - `Einlass.entscheiden(wert, bereich, *, alt_erlaubt, wert_ist_alt=False, organisation: str | None = None)` und `Einlass.fragen(wert, bereich, organisation: str | None = None)`.
  - `Auskunft.organisation: str` (Kurzname, für den die Antwort gilt; `""` bei Ablehnung).

Regeln: `organisation=None` → eingestellte Organisation, Verhalten wie heute. `organisation == ""` → `Auskunft("fremd")` ohne Frage. Eine andere Marke als die eingestellte wird gefragt; angenommen wird die Antwort nur, wenn `organization.slug == organisation` und `organization.ueber == einstellungen.ueber` und `einstellungen.ueber` nicht leer ist; sonst `fremd`. Ist `einstellungen.ueber` leer, gibt eine fremde Marke sofort `fremd`. Gedächtnis-Schlüssel: SHA-256 über `organisation + "\n" + wert`. `http_holen` fragt mit der angefragten Organisation.

- [ ] **Step 1: Tests schreiben** (mit gefälschtem `holen`, das die Organisation mitschreibt):
  - `test_ohne_organisation_wie_bisher`: kein Parameter → Frage mit eingestellter Organisation, Ergebnis wie heute.
  - `test_marke_unter_derselben_ueber`: `ueber="plattform"`, Antwort mit `ueber: "plattform"` → `erlaubt`, `auskunft.organisation == "markeb"`.
  - `test_marke_unter_anderer_ueber`: Antwort `ueber: "fremd"` → `fremd`.
  - `test_ohne_ueber_einstellung_keine_fremde_marke`: keine Frage, `fremd`.
  - `test_ungueltiger_kopf`: für `"../x"`, `"MarkeB"`, `"marke-b"`, `"a"*32`, `""` → `organisation_aus` gibt `""`, `fragen(…, organisation="")` → `fremd`, `holen` nie gerufen.
  - `test_gedaechtnis_je_marke`: derselbe Wert erst für `markeb` (erlaubt), dann für `markec` (403) → zwei Fragen, zweites Ergebnis `fremd`, erstes bleibt im Gedächtnis `erlaubt`.
- [ ] **Step 2: FAIL erwartet.**
- [ ] **Step 3: Bauen;** `einlass.md` beschreibt Kopf, `VIBEMIND_ZUGANG_UEBER` und dass ein Dienst `organisation_aus(request.headers.get(KOPF_ORGANISATION))` weiterreicht (Welle 1).
- [ ] **Step 4: Grün,** dazu `test_einlass.py`, `test_einlass_kette.py`, `test_einlass_tls.py` unverändert grün, und `python -m pytest spaces/marketing/tests -q -k einlass …` sowie `spaces/coding/tests`, `spaces/abrechnung/tests`, `spaces/portfolio/tests` grün (Nutzer des Moduls).
- [ ] **Step 5: Commit** `feat(zugang): Einlass nimmt Marken unter derselben uebergeordneten Organisation an`.

### Task 6: App-Sitzung wechselt die Marke im Betrieb

**Files (voice, neuer Arbeitsbaum):**
- Setup: `git -C C:\Users\User\ClaudeWork\vibemind-betrieb\voice fetch origin` und `git worktree add -b cc/orga-marken C:\Users\User\ClaudeWork\wt-orga-marken-voice origin/main`; im Arbeitsbaum `npm ci` in `electron-app` (oder `node_modules` per Junction aus dem Betriebs-Checkout, nie `git worktree remove` mit Junction, siehe Notiz `feedback_worktree_remove_junction`).
- Modify: `electron-app/zugang-client.js`, `electron-app/zugang-sitzung.js`
- Test: `electron-app/zugang-client.test.js`, `electron-app/zugang-sitzung.test.js`

**Interfaces:**
- Consumes: Antwortformen aus Task 3 und 4.
- Produces:
  - `client.organisationen()` Zeilen `{ id, slug, name, admin, art, via }` (`art` Vorgabe `'marke'`, `via` Vorgabe `'mitglied'`).
  - `client.markeAnlegen(access_token, kurzname, name)` → `{ ok: true, organisation: { slug, name } }` oder `{ ok: false, art, text }` (`art` wie die übrigen Rufe; 409/422 → `'ungueltig'` mit dem Satz des Dienstes).
  - `sitzung.organisationWechseln(slug)` → Zustand. Nur in Stufe `angemeldet`, nur für eine Marke aus der Liste. Scheitert die Auskunft (kein Netz, 403, gesperrt, keine Bereiche), bleiben `organisation` und `bereiche` wie vorher, Stufe bleibt `angemeldet`, `meldung` = `'Die Marke konnte nicht gewechselt werden.'`. 401 wie bisher (`offen`).
  - `sitzung.markeAnlegen(name, kurzname)` → `{ ok, text }`; bei Erfolg Liste neu holen und dorthin wechseln.
  - `zustand()` bekommt `organisationen: [{ slug, name, art }]` und `markeAnlegen: boolean` (Betreiber oder Admin einer Zeile mit `art 'ueber'`).
  - Wahl beim Start und `wahl`-Stufe zeigen nur Zeilen mit `art !== 'ueber'`; hat das Konto genau eine solche, wird sie ohne Wahl genommen.

- [ ] **Step 1: Tests schreiben:**
  - `organisationWechseln wechselt ohne Neustart`: nach Erfolg `zustand().organisation.slug === 'markeb'`, Bereiche neu, `speicher.wahlLesen() === 'markeb'`, Stufe `angemeldet`.
  - `Wechsel scheitert, alte Marke bleibt`: Client gibt `nicht-erreichbar` bzw. `kein-zugang` → Organisation und Bereiche unverändert, Stufe `angemeldet`, `meldung` wie oben, kein Abmelden.
  - `uebergeordnete ist keine Wahl`: Liste `[plattform(ueber), vibemind]` → ohne Wahl `vibemind`.
  - `markeAnlegen nur mit Recht`: `zustand().markeAnlegen` false für gewöhnliches Mitglied, true für Admin von U.
- [ ] **Step 2: FAIL erwartet** (`node --test zugang-sitzung.test.js zugang-client.test.js`).
- [ ] **Step 3: Bauen;** Wechsel und Anlegen laufen über `nacheinander` wie die übrigen Aufrufe.
- [ ] **Step 4: Grün,** `npm run test:unit` grün.
- [ ] **Step 5: Commit** `feat(anmeldung): Marke im laufenden Betrieb wechseln`.

### Task 7: Hauptprozess folgt dem Wechsel und schickt die Marke mit

**Files:**
- Create: `electron-app/marken.js`, `electron-app/marken.test.js`
- Modify: `electron-app/anmeldung-start.js` (`erlaubnis`, `beiAenderung`, `einrichten`), `electron-app/external-spaces.js` (`authFor`), `electron-app/main.js` (Verdrahtung)
- Test: `electron-app/anmeldung-start.test.js`, `electron-app/external-spaces.test.js`

**Interfaces:**
- Consumes: Task 6.
- Produces:
  - `marken.js`: `MARKENFAEHIG = Object.freeze([])`; `markenfaehig(spaceId) -> boolean`; `kurznameVorschlag(name) -> string` (klein, `ä→ae ö→oe ü→ue ß→ss`, alles außer `a-z0-9` weg, führende Ziffern weg, auf 31 kürzen; Ergebnis erfüllt `^[a-z][a-z0-9]{1,30}$` oder ist `''`); `KURZNAME = /^[a-z][a-z0-9]{1,30}$/`.
  - `erlaubnis()` bekommt `wechseln(neu)`: ersetzt die Liste auch erweiternd und meldet, ob sich etwas geändert hat.
  - `beiAenderung`: Hat sich `bild.organisation.slug` gegenüber dem letzten Bild geändert, gilt `grenze.wechseln(...)` statt `einschraenken`, danach `space_switches_changed` wie heute, `externe().neuLadenMarkenfaehig()` und an das Hauptfenster `{ type: 'marke_geaendert', marke: { slug, name } }`. Kein `neuStarten`.
  - `authFor`: Für einen Space mit `anmeldung` und `markenfaehig(space.id)` gibt das Ergebnis zusätzlich `kopfOrganisation: () => slug der aktiven Marke`; die Stelle in `external-spaces.js`, die heute `Authorization` aus `header()` setzt, setzt dann auch `X-VibeMind-Organisation`. Für andere Spaces nie.
  - `ExternalSpaceManager.neuLadenMarkenfaehig()`: lädt jede geöffnete Seite eines markenfähigen Space neu und den Reiter `verwaltung` mit `/verwaltung?app=1&org=<slug>` (siehe Task 4).
  - `einrichten(...).marke()` → `{ an, slug, name, liste: [{ slug, name }], anlegen: boolean }`.

- [ ] **Step 1: Tests schreiben:**
  - `kurznameVorschlag`: `'Marke Über 2'` → `'markeueber2'`; `'123'` → `''`; `'Ä'` → `'ae'`; 40 Buchstaben → 31; jedes Ergebnis erfüllt `KURZNAME` oder ist `''`.
  - `beiAenderung bei Markenwechsel startet nicht neu`: Bild mit neuer Organisation und mehr Bereichen → `app.relaunch` nicht gerufen, Grenze erweitert, `marke_geaendert` gesendet.
  - `ohne Wechsel weiter nur einschraenken`: gleiche Organisation, mehr Bereiche → Grenze bleibt (Verhalten wie heute).
  - `authFor schickt die Marke nur markenfaehigen Spaces`: mit `MARKENFAEHIG` leer kein `kopfOrganisation`; mit einer im Test eingesetzten Liste `['marketing']` für `marketing` ja, für `ideas` nein.
  - `Verwaltung folgt der Marke`: nach `neuLadenMarkenfaehig()` lädt der Reiter `verwaltung` die Adresse mit `org=markeb`.
- [ ] **Step 2: FAIL erwartet.**
- [ ] **Step 3: Bauen;** `MARKENFAEHIG` bleibt in Welle 0 leer, Tests setzen die Liste über einen Parameter, nicht über das Modul.
- [ ] **Step 4: Grün,** `npm run test:unit` grün.
- [ ] **Step 5: Commit** `feat(app): Hauptprozess folgt dem Markenwechsel ohne Neustart`.

### Task 8: Umschalter in der Titelleiste und „Neue Marke"

**Files:**
- Create: `electron-app/renderer/marke.js`, `electron-app/marke-menue.test.js`
- Modify: `electron-app/renderer/index.html` (Knopf `#marke-btn` vor `#konto-btn`, Skript), Stil der Titelleiste, `electron-app/preload.js` (`getMarke`, `markeMenue`, Ereignis `marke_geaendert`), `electron-app/anmeldung-start.js` (`markeMenue(hauptfenster)` als natives Menü), `electron-app/anmeldefenster.js` und seine Seite (Stufe `neue-marke`), `electron-app/main.js` (IPC)

**Interfaces:**
- Consumes: Task 6 (`organisationWechseln`, `markeAnlegen`, `zustand`), Task 7 (`marke()`, `kurznameVorschlag`, `KURZNAME`, `markenfaehig`).
- Produces: `markeMenueVorlage({ zustand, tun }) -> MenuTemplate` (rein, testbar): je Marke eine Zeile `type: 'radio'`, `checked` bei der aktiven, `click: () => tun.wechseln(slug)`; bei `zustand.markeAnlegen` Trenner und `'+ Neue Marke…'`; bei `zustand.meldung` eine graue Zeile mit dem Satz.

Verhalten:
- Der Knopf zeigt den Namen der aktiven Marke und ist nur sichtbar, wenn die Anmeldung an ist. Wer nur eine Marke hat und keine anlegen darf, sieht den Namen ohne Menü.
- Während des Wechsels zeigt der Knopf „Wechsle…“ und ist gesperrt.
- Ist die aktive Marke nicht `vibemind` und der sichtbare Space nicht markenfähig (`markenfaehig`), hängt `#titlebar-space` an seinen Text „ · gilt noch für alle Marken“ an. Der Desktop Space bekommt den Zusatz nie.
- „+ Neue Marke…“ öffnet das Anmeldefenster in der Stufe `neue-marke`: Feld Name, Feld Kurzname (vorbelegt mit `kurznameVorschlag`, bei jeder Namensänderung neu, solange nicht von Hand geändert), Knopf „Anlegen“ gesperrt, solange `KURZNAME` nicht passt; Satz des Dienstes bei Ablehnung; nach Erfolg schließt das Fenster, die App ist auf der neuen Marke.

- [ ] **Step 1: Tests schreiben:** `markeMenueVorlage` mit drei Marken (eine aktiv) ohne Anlegerecht → drei Radio-Zeilen, keine „Neue Marke“; mit Recht → Trenner und „+ Neue Marke…“; mit Meldung → graue Zeile mit dem Satz. Für das Fenster: Kurzname `'marke-b'` sperrt den Knopf.
- [ ] **Step 2: FAIL erwartet.**
- [ ] **Step 3: Bauen.**
- [ ] **Step 4: Grün** (`npm run test:unit`), dann Beweis in der echten App gegen die Vorschau (`python -m spaces.zugang.tests.vorschau` aus dem vibemind-os-Arbeitsbaum, App abgeschirmt wie `npm run test:anmeldung-beweis`, eigenes Profil, nie die laufende App): Knopf zeigt `VibeMind`; Wechsel auf `markeb` ohne Neustart (gleiche Prozess-ID); Reiter danach nach den Bereichen von `markeb`; „+ Neue Marke…“ legt `markec` an und wechselt dorthin; Bildschirmfoto je Schritt unter `C:\Users\User\AppData\Local\Temp\claude\s\203302768128\scratchpad\welle0-beweis\`. Den Beweis als Schritte in das bestehende Beweis-Skript aufnehmen.
- [ ] **Step 5: Commit** `feat(app): Marken-Umschalter in der Titelleiste und neue Marke anlegen`.

### Task 9: Ausroll-Liste

**Files:**
- Create: `docs/operations/2026-12-14-orga-marken-welle-0-ausrollen.md` (vibemind-os)

Inhalt, je Schritt mit Rückweg und dem Satz „Nur mit eigenem Ja des Betreibers“:
1. Probe auf der echten Datenbank: 002 plus Prüfabfragen in einer Transaktion mit `ROLLBACK`.
2. 002 einspielen.
3. Zugangsdienst auf das neue Abbild (wie `deploy/ausrollen.md` Stufe 3); Rückweg altes Abbild, 002-Rückweg.
4. `einrichten organisation <kurzname-plattform> "VibeMind (Plattform)" --art ueber` mit dem Betreiber als Admin; `vibemind` bleibt unverändert.
5. Je weitere Zeile in `marketing.mandanten`: `einrichten marke <kennung> <name>` (Liste beim Ausrollen lesen, nicht im Repo).
6. Betriebs-voice auf den neuen Stand, App neu starten.
7. Prüfen: Umschalter zeigt alle Marken, Wechsel ohne Neustart, Reiter folgen.

`VIBEMIND_ZUGANG_UEBER` wird erst in Welle 1 an einzelnen Diensten gesetzt.

- [ ] **Step 1: Datei schreiben.**
- [ ] **Step 2: Commit** `docs(zugang): Ausroll-Liste Welle 0`.
