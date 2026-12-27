# Sales über die VibeMind-Anmeldung (Teil 3): Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wer in der App angemeldet ist, landet im Reiter „Sales“ ohne eigene Anmeldeseite in der aktiven Marke und mit der Rolle aus der Verwaltung; die eigene Sales-Anmeldung bleibt für das Handy.

**Architecture:** Die App gibt ihre Anmeldung und die aktive Marke bei jeder Anfrage an Sales als Kopf mit, wie schon bei Marketing und Abrechnung. Sales fragt damit den Zugangsdienst (darf die Person in den Bereich `sales`, ist sie gesperrt, ist sie Admin) und ordnet sie über die neue Spalte `benutzer.zugang_konto` einer Zeile zu. Alles hängt an zwei Schaltern, deren Vorgabe „aus“ ist: `VIBEMIND_ZUGANG_STUFE_SALES` in Sales und `SALES_ANMELDUNG` in der App.

**Tech Stack:** Python 3.12, Starlette, psycopg, Postgres 16 (Sales); FastAPI (Zugangsdienst, nur ein Vertragstest); Electron, `node --test` (App).

**Spec:** `docs/superpowers/specs/2026-12-25-sales-team-anmeldung-design.md`, Teil 3.

**Stand:** Entwurf vom 27.12.2026. Gebaut wird erst nach dem Ja des Betreibers.

## Arbeitsbäume

Alle auf dem Zweig `cc/sales-vibemind-anmeldung`:

| Kürzel | Repo | Basis |
|---|---|---|
| vos | vibemind-os | `origin/master` `e1329f73` |
| sales | sales-claw | `origin/feat/stufe-1-fundament` `01de32b` |
| voice | voice (App) | `origin/main` `2dafe06` |

## Was geklärt ist

**(a) Ohne Ergänzung `003` und ohne Teams.** Der Dienst im Betrieb nennt schon alles für die Anmeldung: `GET /v1/zugang` sagt Person, Sperre und Bereiche, `GET /v1/organisationen` sagt Admin und Betreiber. Es braucht keine Änderung am Zugangsdienst; `sales` ist dort nur eine Kennung in der Liste der Bereiche. Erst mit Teil 1 im Betrieb gehen: Zugehörigkeit zum Verkaufsteam und eine Sperre, die auch eine Handy-Sitzung sofort beendet. Erst mit Teil 2: „nur eigene Entwürfe freigeben“.

**(b) Marke und Laden.** Jeder Laden ist ein eigener Container mit eigenem Schema und nennt seine Marke in `VIBEMIND_ZUGANG_ORGANISATION`. Ist in der App eine andere Marke aktiv, zeigt Sales einen Hinweis und keine Daten. `VIBEMIND_ZUGANG_UEBER` bleibt in Sales leer. Mehrere Läden hinter einem Reiter baut dieser Plan nicht.

**(c) Weg der Anmeldung.** Nur als Kopf `Authorization`, gesetzt vom Hauptprozess der App, nie in einer Adresse und nie für die Seite lesbar. Die App gibt sie nur über https oder an den eigenen Rechner heraus. Die Adresse des Sales-Reiters muss darum https sein; ob sie es heute ist, wird erst beim Ausrollen geprüft.

**(d) Sperre wirkt sofort.** Sales fragt vor jeder Änderung frisch und lehnt ab, wenn keine frische Antwort kommt. Für das bloße Ansehen gilt eine Antwort höchstens 5 Sekunden.

**(e) Wechsel der Marke.** Die App lädt den Reiter neu, die Marke geht bei jeder Anfrage frisch mit.

**Abweichung vom Entwurf.** Der Entwurf sieht einen Einstieg `/anmelden/vibemind` mit anschließender Sales-Sitzung vor. Eine solche Sitzung könnte eine Sperre ohne `003` nicht bemerken, weil Sales nach dem Einstieg nichts mehr hätte, womit es nachfragen kann. Die Anmeldung bei jeder Anfrage löst das und braucht weder Einstieg noch neue Cookies.

## Global Constraints

- Ohne Einstellung bleibt alles wie heute: Stufe `aus` ignoriert die Köpfe und liest die neue Spalte nie; ohne `SALES_ANMELDUNG=an` sendet die App nichts an Sales.
- Stufen: `aus`; `melden` (eine gültige VibeMind-Anmeldung gilt zusätzlich, eine abgelehnte fällt auf die eigene Sitzung zurück und steht im Log); `scharf` (trägt die Anfrage eine VibeMind-Anmeldung oder einen Marken-Kopf, entscheidet allein sie). Ohne beide Köpfe gilt in jeder Stufe die eigene Anmeldung.
- Admin oder Mitglied bestimmt allein die Antwort des Zugangsdienstes, nie eine Eingabe.
- Ein Dienst-Schlüssel (`vmk_…` oder `subject.kind == "key"`) führt nie zu einer Web-Sitzung.
- Die letzte Zustimmung vor jedem Versand auf `/freigaben` bleibt unverändert. CSRF-Prüfung und `HostWache` bleiben unverändert.
- Kein Anmeldewert, keine Mail und keine Konto-Kennung in Logzeilen oder Fehlermeldungen.
- Öffentliche Repos: „Betreiber“ schreiben, keine Namen, Marken, Kunden, Adressen, Nummern.
- Conventional Commits mit der Zeile `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`; nur genannte Dateien stagen; kein Push, kein Merge, kein Ausrollen.
- pytest mit `--basetemp` auf C:, nie mit `--env-file`; am PC `127.0.0.1` statt `localhost`; schwere Läufe einzeln.
- Datenbank-Tests laufen nur gegen eine Wegwerf-Postgres mit dem Aufbau aus `.github/workflows/tests.yml`, nie gegen `sales_test` der echten Datenbank.
- Docker Desktop am PC startet nur der Betreiber, auch nicht über WSL oder die Kommandozeile. Läuft Docker, vor dem Container den freien Speicher der Docker-VM messen (mindestens 2,5 GB) und der Koordination Bescheid geben. Läuft es bis zum Ende nicht, stehen die Datenbank-Tests im Bericht ausdrücklich als „nicht geprüft“.
- Alles, was ohne Datenbank prüfbar ist, wird ohne sie geprüft: `SALES_DB_URL` zeigt dann auf einen geschlossenen Port am eigenen Rechner, die Datenbankzugriffe sind im Test ersetzt.

## Rollen

| Wer (laut Zugangsdienst) | Rolle in Sales |
|---|---|
| Betreiber oder Admin der Marke | `freigeben` |
| Mitglied, verknüpfte Zeile hat `kalender` | `kalender` |
| jedes andere Mitglied | `lesen`, bis Teams und „nur eigene Entwürfe“ laufen |
| Admin, aber nicht Betreiber | `freigeben`, ohne die drei Seiten, die auf dem Wirt handeln: `/team/laden-anlegen`, `/team/tailscale-einladen`, `/whatsapp/besitzer-verbinden` |

## Review Focus

1. **Der Betreiber kommt vor der Verknüpfung hinein.** Er bekäme eine neue Zeile ohne Post und privaten Kalender. Das Skript muss die Verknüpfung danach noch auf seine alte Zeile umhängen (Aufgabe 2, `test_verbinden_loest_die_automatische_zeile_ab`).
2. **Mail gleich einem vorhandenen Benutzernamen.** Die fremde Zeile wird nie übernommen, es kommt ein Hinweis (Aufgabe 2, `test_namenskonflikt_uebernimmt_nie`).
3. **Zugangsdienst fällt mitten in der Arbeit aus.** Ansehen geht mit der letzten Antwort weiter, Ändern wird mit klarem Text abgelehnt und nichts getan (Aufgabe 1, `test_ausfall_lesen_ja_schreiben_nein`).
4. **Alte Sales-Sitzung im Reiter.** Ein noch gültiges Cookie darf in `scharf` weder eine Sperre noch die Rolle umgehen (Aufgabe 3, `test_scharf_cookie_umgeht_sperre_nicht`).
5. **Hinweis kommt in der App nicht an.** Heute macht die App aus jeder Antwort außer 2xx die Karte „meldet einen Fehler“. Der Hinweis von Sales muss lesbar sein (Aufgabe 5, `Hinweis des Dienstes wird geladen`).

---

### Task 1: Prüfung der Anmeldung (sales, ohne Datenbank)

**Files:**
- Create: `sales-mcp/spaces/zugang/einlass.py`, `sales-mcp/spaces/zugang/vertrauen.py` (unveränderte Kopien aus vos `e1329f73`)
- Create: `sales-mcp/vibemind_anmeldung.py`
- Test: `sales-mcp/tests/test_vibemind_anmeldung.py`

**Interfaces:**
- Consumes: aus `spaces.zugang.einlass`: `Einlass`, `einstellungen_lesen(env, "sales")`, `bearer_aus`, `organisation_aus`, `http_holen`, `KOPF_ORGANISATION`, `SCHLUESSEL_VORSATZ`.
- Produces:

```python
KOPF_HINWEIS = "X-VibeMind-Hinweis"
LESEN_MERKEN_S = 5

@dataclass(frozen=True)
class Person:
    konto: str                       # Kennung ohne "member:"
    mail: str = field(repr=False)    # "" wenn der Dienst keine nennt
    admin: bool
    betreiber: bool

@dataclass(frozen=True)
class Urteil:
    art: str                         # "person" | "eigene" | "abgelehnt"
    person: Person | None = None
    status: int = 200                # nur bei "abgelehnt": 401, 403 oder 503
    titel: str = ""
    text: str = ""

def organisationen_holen(adresse: str, wert: str) -> tuple[int, bytes]   # GET /v1/organisationen

class Anmeldung:
    def __init__(self, env, *, holen=http_holen, rollen_holen=organisationen_holen, uhr=time.time)
    stufe: str
    def pruefen(self, authorization: str | None, marke: str | None, schreibend: bool) -> Urteil
```

- [ ] **Step 1: Kopie und ihr Wächter.** Test `test_kopie_ist_unveraendert`: SHA-256 beider Dateien (Zeilenenden auf LF gebracht) gleich den Werten, die beim Kopieren mit `git show e1329f73:spaces/zugang/<datei>` gemessen wurden. Rot, dann kopieren, dann grün.

- [ ] **Step 2: Die roten Tests für `pruefen`.** Alle mit gefälschtem `holen`, `rollen_holen` und `uhr`; eingestellte Organisation `eigene`.

```python
def test_aus_ignoriert_alles(): ...            # Stufe aus, gueltiger Bearer -> art "eigene", kein Aufruf von holen
def test_ohne_koepfe_gilt_die_eigene(): ...    # scharf, (None, None) -> "eigene"
def test_admin_und_mitglied(): ...             # scharf: admin True -> person.admin; admin False -> not person.admin
def test_betreiber_ohne_mitgliedschaft_admin(): ...  # betreiber True, organizations ohne admin -> person.betreiber
def test_dienst_schluessel_nie(): ...          # "Bearer vmk_x" -> abgelehnt 403, holen nie gerufen;
                                               # Antwort mit kind "key" -> abgelehnt 403
def test_gesperrt_und_bereich_fehlt(): ...     # beide abgelehnt 403, verschiedene Titel
def test_andere_marke(): ...                   # Kopf "andere" -> abgelehnt 403, holen nie gerufen
def test_ungueltiger_markenkopf(): ...         # Kopf "../x" -> abgelehnt 403
def test_marke_ohne_anmeldung(): ...           # scharf, (None, "eigene") -> abgelehnt 401; melden -> "eigene"
def test_sperre_wirkt_beim_schreiben_sofort(): ...
    # lesen erlaubt; Dienst sperrt; gleiche Uhrzeit: schreibend -> abgelehnt 403
def test_sperre_wirkt_beim_lesen_nach_5s(): ...
    # uhr + 4.9 -> person; uhr + 5 -> abgelehnt 403
def test_admin_entzug_wirkt_beim_schreiben_sofort(): ...
def test_ausfall_lesen_ja_schreiben_nein(): ...
    # nach einer guten Antwort scheitern holen und rollen_holen mit OSError:
    # lesend -> person mit der letzten Rolle; schreibend -> abgelehnt 503
def test_ausfall_ohne_vorherige_antwort(): ... # abgelehnt 503
def test_unlesbare_rollen_antwort(): ...       # kein JSON, falsche Typen -> abgelehnt 503, nie Admin
def test_melden_faellt_zurueck_und_meldet(caplog): ...
    # gesperrt -> "eigene"; Logzeile nennt die Art, nicht Wert, Mail oder Kennung
```

- [ ] **Step 3: Rot sehen.** `python -m pytest tests/test_vibemind_anmeldung.py -q --basetemp C:\Users\User\AppData\Local\Temp\sales-pt`; erwartet: Import von `vibemind_anmeldung` scheitert.

- [ ] **Step 4: `vibemind_anmeldung.py` bauen.** Zwei `Einlass`-Stücke, eines mit `merken_s=LESEN_MERKEN_S`, eines mit `merken_s=0` für Änderungen; bei einer Änderung gilt `Auskunft.alt` als nicht erreichbar. Die Rollen-Antwort folgt derselben Regel, je SHA-256 des Werts, höchstens 500 Einträge. `admin` gilt nur aus der Zeile, deren `slug` die eingestellte Organisation ist, und nur bei `is True`. Netzzugriff wie im Einlass: keine Weiterleitung, kein Zwischenrechner, gleiche Zeit- und Größengrenze.

Feste Texte (Titel / Text):

| Fall | Titel | Text |
|---|---|---|
| andere Marke | Kein Sales für diese Marke | Für die gewählte Marke gibt es hier noch kein Sales. Wechsle oben die Marke. |
| gesperrt | Zugang gesperrt | Dein Zugang ist gesperrt. Nichts wurde getan. |
| Bereich fehlt, fremd, Schlüssel | Kein Zugang zu Sales | Deine Anmeldung ist für Sales nicht freigeschaltet. Das ändert ein Admin in der Verwaltung. |
| kein oder unbekannter Wert | Anmeldung fehlt | Die Anmeldung der App kam nicht an. Öffne den Reiter noch einmal. |
| nicht erreichbar, nicht eingerichtet | Anmeldung gerade nicht prüfbar | Der Zugangsdienst antwortet nicht. Nichts wurde getan. Versuche es gleich noch einmal. |

- [ ] **Step 5: Grün sehen,** gleicher Befehl.
- [ ] **Step 6: Commit** `feat(anmeldung): VibeMind-Anmeldung je Anfrage pruefen (Vorgabe aus)`

---

### Task 2: Zeile zur Person (sales, mit Wegwerf-Datenbank)

**Files:**
- Create: `db/zugang-konto.sql`, `db/zugang-konto-zurueck.sql`
- Create: `sales-mcp/vibemind_benutzer.py`, `sales-mcp/benutzer_verbinden.py`
- Modify: `.github/workflows/tests.yml` (Skript zweimal auf `sales_test`, wie `video-uebergabe.sql`)
- Create: `scripts/testdb-wegwerf.ps1` (Wegwerf-Postgres `pgvector/pgvector:pg16` ohne veröffentlichten Port, Aufbau wie in `tests.yml`, genannte Testdateien, Abbau auch nach Fehlern; bricht unter 2,5 GB freiem Speicher und ohne laufendes Docker ab, startet Docker nie)
- Test: `sales-mcp/tests/test_vibemind_benutzer.py`

**Interfaces:**
- Consumes: `vibemind_anmeldung.Person`.
- Produces:

```python
KEIN_PASSWORT = "kein-passwort"      # als passwort_hash; _passwort_pruefen gibt dafuer immer False

class KeinBenutzer(Exception):       # .titel, .text fuer die Hinweis-Seite
def rolle_fuer(person: Person, zeilen_rolle: str) -> str
def benutzer_fuer(person: Person) -> dict      # {"name": str, "rolle": str}; legt die Zeile bei Bedarf an
# benutzer_verbinden.py
def verbinden(name: str, konto: str) -> str    # "OK: …" oder "FEHLER: …"
def loesen(name: str) -> str
```

- [ ] **Step 1: SQL-Datei.** Aufruf `psql -v ON_ERROR_STOP=1 -v schema=<schema> -f db/zugang-konto.sql`, wiederholbar: `alter table … add column if not exists zugang_konto uuid` und eindeutiger Teilindex `benutzer_zugang_konto` auf nicht leere Werte. Der Rückweg entfernt Index und Spalte. Beide laufen als Admin; `sales_app` bekommt kein DDL.

- [ ] **Step 2: Rote Tests.**

```python
def test_spalte_und_index(): ...                 # uuid, nullbar; dieselbe Kennung zweimal -> UniqueViolation
def test_rollen():                               # reine Funktion
    # admin -> freigeben, auch wenn die Zeile "kalender" oder "lesen" hat
    # betreiber ohne admin -> freigeben
    # Mitglied: Zeile kalender -> kalender; Zeile lesen und Zeile freigeben -> lesen
def test_verknuepfte_zeile_behaelt_ihren_namen(): ...
def test_neue_person_bekommt_zeile(): ...        # name == mail, rolle lesen, email NULL, Hash KEIN_PASSWORT
def test_neue_person_kommt_nicht_ueber_login(): ...  # POST /login mit "kein-passwort" -> abgewiesen
def test_ohne_mail_oder_mit_sonderzeichen(): ... # mail "" oder "a|b@x" -> name "vibemind-" + erste 8 Zeichen der Kennung
def test_namenskonflikt_uebernimmt_nie(): ...    # Zeile mit gleichem Namen ohne Kennung -> KeinBenutzer, Zeile unveraendert
def test_inaktive_zeile_bleibt_draussen(): ...   # aktiv=false -> KeinBenutzer, keine neue Zeile
def test_zwei_anfragen_zugleich(): ...           # zwei Threads, eine Zeile, beide bekommen denselben Namen
def test_verbinden_prueft(): ...                 # unbekannter Name, keine uuid, Kennung an einer echten Zeile -> FEHLER
def test_verbinden_loest_die_automatische_zeile_ab(): ...
    # Kennung haengt an einer Zeile mit KEIN_PASSWORT -> dort geloest und aktiv=false, am Ziel gesetzt, eine Transaktion
def test_rueckweg_und_wieder_hin(): ...          # zurueck.sql, dann zugang-konto.sql: Tabelle wieder wie vorher
```

- [ ] **Step 3: Rot sehen,** `test_rollen` ohne Datenbank; die übrigen mit `scripts/testdb-wegwerf.ps1`, sobald Docker läuft. Bis dahin wird der Code geschrieben, die Aufgabe bleibt aber offen.
- [ ] **Step 4: Bauen.** Neue Zeile mit `insert … on conflict do nothing`, danach nach `zugang_konto` lesen. Gespeichert wird immer Rolle `lesen`; die wirksame Rolle rechnet `rolle_fuer` bei jeder Anfrage. Text von `KeinBenutzer`: Titel „Benutzer nicht zugeordnet“, Text „Zu deiner Anmeldung passt hier kein Benutzer. Das ordnet der Betreiber zu.“ `benutzer_verbinden.py <name> <kennung>` und `benutzer_verbinden.py --loesen <name>` nach dem Muster von `benutzer_anlegen.py`.
- [ ] **Step 5: Grün sehen,** dazu `tests/test_login.py`.
- [ ] **Step 6: Commit** `feat(anmeldung): Benutzer mit dem VibeMind-Konto verknuepfen`

---

### Task 3: Einbau in die Oberfläche (sales)

**Files:**
- Modify: `sales-mcp/ui.py` (`_pfad_erlaubt`, `AnmeldeWache`, `_abmelden_formular`)
- Test: `sales-mcp/tests/test_vibemind_wache.py`

**Interfaces:**
- Consumes: `Anmeldung.pruefen`, `KOPF_HINWEIS`, `benutzer_fuer`, `KeinBenutzer`.
- Produces: `ui.VIBEMIND_ANMELDUNG: Anmeldung` (beim Import aus `os.environ`, in Tests ersetzbar); `ui._WIRT_ERLAUBT` und `ui._UEBER_VIBEMIND` als `ContextVar[bool]` mit Vorgabe `True` und `False`; Hinweis-Antworten mit Kopf `X-VibeMind-Hinweis: 1`.

- [ ] **Step 1: Rote Tests** mit `HOST_OK`, Fixture `scharf` und einer gefälschten `Anmeldung`. Ohne Datenbank: `AnmeldeWache` um eine kleine Probe-App, die Name und Rolle zurückgibt, `benutzer_fuer` und `_benutzer_lesen` ersetzt. Nur Tests, die echte Seiten oder Entwürfe brauchen (`test_admin_gibt_frei_mit_seinem_namen`, `test_mitglied_sieht_und_aendert_nicht`), kommen in `test_vibemind_seiten.py` und laufen gegen die Wegwerf-Postgres.

```python
def test_aus_alles_wie_heute(): ...             # mit beiden Koepfen: GET / -> 303 /login
def test_admin_landet_direkt(): ...             # GET / -> 200, kein set-cookie
def test_admin_gibt_frei_mit_seinem_namen(): ...  # POST /aktion/freigeben -> approved_by == Name der Zeile
def test_mitglied_sieht_und_aendert_nicht(): ...  # GET /freigaben 200; POST /aktion/freigeben 403, Entwurf bleibt pending
def test_gesperrt_zeigt_hinweis(): ...          # 403, KOPF_HINWEIS "1", Titel "Zugang gesperrt", kein Menue, keine Kontaktdaten
def test_scharf_cookie_umgeht_sperre_nicht(): ...  # gueltiges Cookie und gesperrte Anmeldung -> 403
def test_scharf_cookie_hebt_rolle_nicht(): ...  # Cookie "freigeben", Anmeldung Mitglied -> POST 403
def test_melden_laesst_cookie_gelten(): ...     # gesperrte Anmeldung und gueltiges Cookie -> 200
def test_handy_ohne_koepfe(): ...               # scharf: /login, Cookie, GET / -> 200 wie heute
def test_login_seite_leitet_weiter(): ...       # GET /login mit gueltiger Anmeldung -> 303 "/"
def test_abmelden_knopf(): ...                  # ueber VibeMind nicht da, mit eigener Sitzung da
def test_wirt_seiten_nur_betreiber(): ...       # Admin: die drei Pfade 403 und nicht im Menue; Betreiber 200; eigene Sitzung wie heute
def test_schreibend_wird_als_solches_gefragt(): ...  # GET, HEAD -> schreibend False; POST -> True
def test_dienstwege_unberuehrt(): ...           # /api/freigaben/… und ui_auftraege_api.PFAD: Anmeldung.pruefen nie gerufen
def test_websocket_gleiche_pruefung(): ...      # gesperrt -> 1008; Admin wie bei freigeben
def test_spalte_fehlt(): ...                    # benutzer_fuer wirft UndefinedColumn -> 503 mit Hinweis, kein Traceback
def test_ohne_ui_secret(): ...                  # UI_SESSION_SECRET leer, scharf: mit Koepfen gilt die Pruefung, ohne wie heute
```

- [ ] **Step 2: Rot sehen.**
- [ ] **Step 3: Bauen.** In `AnmeldeWache` nach den Ausnahmen für die Dienstwege, Schrift und Bild und vor `/login` und dem Cookie: `await run_in_threadpool(VIBEMIND_ANMELDUNG.pruefen, …)`. `person` setzt `benutzer_name` und `benutzer_rolle` und läuft durch dieselben Prüfungen für Pfad und Nur-Lesen wie eine eigene Sitzung. `eigene` geht den heutigen Weg. `abgelehnt` und `KeinBenutzer` ergeben eine schlichte Seite ohne Menü und Zähler. `_pfad_erlaubt` lehnt die drei Wirt-Seiten ab, wenn `_WIRT_ERLAUBT` falsch ist.
- [ ] **Step 4: Grün sehen,** dann, sobald Docker läuft, die ganze Suite im Test-Image, Zahlen gegen einen Lauf der Basis `01de32b` in eigenem Arbeitsbaum.
- [ ] **Step 5: Commit** `feat(ui): Anmeldung aus der App annehmen, eigene Anmeldung bleibt`

---

### Task 4: Einstellungen und Handbuch (sales)

**Files:**
- Modify: `docker-compose.yml` (Dienst `sales-ui`), `.env.example`, `deploy/laeden/beispiel.env`, `docs/03_RUNBOOK.md`
- Test: `scripts/tests/test_proxmox_compose.py`

- [ ] **Step 1: Roter Test** `test_sales_ui_reicht_vibemind_anmeldung_durch`: `sales-ui` hat genau `VIBEMIND_ZUGANG_URL=${VIBEMIND_ZUGANG_URL:-}`, `VIBEMIND_ZUGANG_ORGANISATION=${VIBEMIND_ZUGANG_ORGANISATION:-}`, `VIBEMIND_ZUGANG_STUFE_SALES=${VIBEMIND_ZUGANG_STUFE_SALES:-aus}` und kein `VIBEMIND_ZUGANG_UEBER`; kein anderer Dienst bekommt eine davon; beide Beispieldateien nennen die drei Namen, Stufe `aus`.
- [ ] **Step 2: Rot,** Dateien ergänzen, **grün** (`python -m pytest scripts/tests/test_proxmox_compose.py -q --basetemp …`).
- [ ] **Step 3: Handbuch-Abschnitt** „Anmeldung über VibeMind“: Stufen, Rollen-Tabelle, Verknüpfen und Lösen, was bei Ausfall des Zugangsdienstes geht.
- [ ] **Step 4: Commit** `chore(deploy): Einstellungen der VibeMind-Anmeldung durchreichen`

---

### Task 5: App gibt Anmeldung und Marke mit (voice)

**Files:**
- Modify: `electron-app/external-spaces.js`, `electron-app/marken.js`, `electron-app/anmeldung-start.js`, `electron-app/overlay-status.js`
- Test: `external-spaces.test.js`, `marken.test.js`, `anmeldung-start.test.js`, `overlay-status.test.js`

**Interfaces:**
- Produces: `markenfaehigeListe(env): string[]` in `marken.js` (`MARKENFAEHIG`, dazu `'sales'` nur bei `SALES_ANMELDUNG=an`); Feld `anmeldungEnv: 'SALES_ANMELDUNG'` am Eintrag `sales`, aus dem `resolveSpaces` `anmeldung: true` macht, nur beim Wert `an` (Leerraum und Großschreibung egal); Zielfeld `hinweisErlaubt: true` für `checkOverlayTarget`.

- [ ] **Step 1: Rote Tests.**
  - `marken.test.js`: `markenfaehigeListe({})` gleich `MARKENFAEHIG`; mit `an` zusätzlich `sales`; `ja`, `1` und leer nicht. `MARKENFAEHIG` selbst bleibt fest.
  - `external-spaces.test.js`: ohne Schalter gibt `authFor` für `sales` `null`; mit Schalter beide Köpfe, nur an den eigenen Ursprung, je Anfrage frisch; bei `http://` an einen anderen Rechner nichts und eine Logzeile ohne Adresse; Anmeldung der App aus: nichts; `neuLadenMarkenfaehig` lädt `sales` nur mit Schalter; die Vorprüfung trägt beide Köpfe.
  - `anmeldung-start.test.js`: `markeFuerSeite` nennt `sales` nur mit Schalter.
  - `overlay-status.test.js`: `Hinweis des Dienstes wird geladen`: 401, 403 und 503 mit `X-VibeMind-Hinweis: 1` und `hinweisErlaubt` ergeben `ok: true`; ohne Kopf, ohne `hinweisErlaubt` oder mit 500 bleibt die Statuskarte.
- [ ] **Step 2: Rot sehen:** `node --test external-spaces.test.js marken.test.js anmeldung-start.test.js overlay-status.test.js`.
- [ ] **Step 3: Bauen.** `ExternalSpaceManager` und der Aufrufer von `markeFuerSeite` nehmen `markenfaehigeListe(env)` statt der festen Liste, wenn keine eigene übergeben ist. `hinweisErlaubt` setzt `_targets` nur für Spaces mit `anmeldungEnv`.
- [ ] **Step 4: Grün sehen,** danach `npm run test:unit`, Zahlen gegen die Basis `2dafe06`.
- [ ] **Step 5: Commit** `feat(sales): Reiter ueber die Anmeldung der App (Schalter SALES_ANMELDUNG)`

---

### Task 6: Vertrag, Durchstich, Betriebsnotiz (vos, sales)

**Files:**
- Create (vos): `spaces/zugang/tests/test_vertrag_sales.py`, `docs/operations/2026-12-27-sales-anmeldung-ausrollen.md`
- Create (sales): `sales-mcp/tests/test_vibemind_durchstich.py`

- [ ] **Step 1: Vertragstest (vos)** mit `tests/hilfen.py`: `/v1/zugang` und `/v1/organisationen` nennen für Admin, Mitglied, Betreiber, Mitglied der übergeordneten Organisation und Gesperrte genau die Felder, die `vibemind_anmeldung.py` liest; ein Schlüssel bekommt an `/v1/organisationen` nie 200. Der Test ist sofort grün; einmal ein Feld im Test verfälschen und Rot sehen. Commit `test(zugang): Vertrag fuer Sales festhalten`.
- [ ] **Step 2: Durchstich (sales)** gegen einen kleinen HTTP-Dienst auf `127.0.0.1` mit echtem `http_holen`: Admin öffnet, gibt einen Entwurf frei, wird gesperrt, nächste Änderung 403, nach 5 Sekunden auch das Ansehen. Commit `test(anmeldung): Durchstich mit echtem HTTP`.
- [ ] **Step 3: Betriebsnotiz (vos)** mit dieser Reihenfolge, jeder Schritt mit Prüfung und eigenem Ja des Betreibers:
  1. prüfen, ob die Adresse des Sales-Reiters https ist, und ob seine Marke den Bereich `sales` hat;
  2. Zweige zusammenführen; Sicherung der Tabelle `benutzer`, dann `db/zugang-konto.sql` auf dem Schema des Ladens;
  3. seine Zeile mit `benutzer_verbinden.py` verknüpfen;
  4. Sales mit Stufe `aus` ausrollen, danach `melden`;
  5. App mit `SALES_ANMELDUNG=an` neu starten, gemeinsam ansehen;
  6. nach einigen Tagen ohne Auffälligkeit `scharf`.

  Rückweg: App-Schalter weg oder Stufe `aus`, beides wirkt nach Neustart allein; die Spalte darf stehen bleiben, `zugang-konto-zurueck.sql` nur bei Bedarf.
- [ ] **Step 4: Prüfung aller drei Zweige** durch einen frischen Prüf-Agenten auf Opus, Befunde beheben, betroffene Suiten wiederholen. Commit der Notiz `docs(ops): Sales ueber die VibeMind-Anmeldung ausrollen`.

## Bekannte Grenzen

- Eine Sitzung am Handy über die eigene Anmeldung bemerkt eine Sperre in VibeMind erst mit Teil 1. Neu angelegte Personen haben kein Passwort und damit keinen Handy-Weg; betroffen ist nur, wer heute schon ein Sales-Passwort hat. Sofort sperren lässt sich dort über `aktiv=false`.
- Google-Kalender verbinden: Google öffnet sich dann im Browser statt im Reiter, die Rückkehr verlangt dort die eigene Sales-Anmeldung.
- Ein zweiter Laden braucht eine eigene Adresse; der Reiter zeigt nur den einen eingestellten.
