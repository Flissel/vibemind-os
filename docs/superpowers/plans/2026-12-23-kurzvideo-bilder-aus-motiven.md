# Kurzvideo Bilder aus Motiven und Nachweis (Stufe C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein Motiv im Konzept wird zu einem erzeugten Bild. Der Bild-Arbeiter bekommt dafür eine dritte Art Arbeit (864×1536, streng nacheinander, höchstens 20 je Reel). Der Werkbank-Arbeiter legt die Bildaufträge an, wartet, ohne zu blockieren, höchstens `10 + 4 × Anzahl` Minuten und baut das Reel dann mit den gelieferten Bildern; fehlende werden zu Ersatzbild 1. „Bild neu“ gibt es auf der Prüfseite und als Pult-Weg: Die Szene wird danach aus dem behaltenen Ton ohne neues Sprechen neu gerendert. Dazu ein Nachweisprogramm, das die ganze Strecke auf einer Wegwerf-Datenbank mit der lokalen Bilderzeugung und der lokalen Stimme laufen lässt und P1 bis P4 prüft.

**Architecture:** Migration 120 bringt die Tabelle `marketing.video_motive` (ein Bildauftrag je Abschnitt und Bild), zehn neue Funktionen und die Spalte `video_szenen.ton_aus_variante`; sie ersetzt keine Funktion. Die API bekommt unter `/api/werkbank/arbeiter/motiv/…` die Wege des Bild-Arbeiters und unter `/api/werkbank/arbeiter/{aid}/motive…` die Wege des Werkbank-Arbeiters, beide mit `X-Bild-Key`. Gelieferte Bilder liegen in einem eigenen Unterordner `_motive/<aid>/` der Ablage und sind kein Markenmaterial. Am Rechner der Werkbank liegen die Bilder im Ordner `auftrag` des Auftrags; dieser Ordner geht als Parameter an `video_bild` und `video_rendern`. Ton und Wortzeiten einer Reel-Szene bleiben nach dem Hochladen liegen (`werkbank_ablage`), damit „Bild neu“ ohne Sprechen neu rendern kann. Das Nachweisprogramm startet einen Wegwerf-Postgres, die API des Zweigs im eigenen Prozess auf einem freien Port und beide Arbeiter als Schleifen im Programm.

**Tech Stack:** Python 3 (pytest, FastAPI-TestClient, Fakes wie in den bestehenden Tests, uvicorn im eigenen Prozess nur im Nachweis), PostgreSQL-Migration mit `verify_120` und Rückweg, Wegwerf-Postgres über `tests/hilfen/wegwerf_pg.py`.

**Spec:** `docs/superpowers/specs/2026-12-23-kurzvideo-im-takt-design.md` (Abschnitte „Bilder aus Motiven“, „Reihenfolge“, „Fehlerfälle“, „Tests“, „Nachweis“; Festlegungen N2, N3, N4, N6, N7). Setzt Plan B (`2026-12-23-kurzvideo-werkbank-kurzform.md`) ganz voraus: `werkbank_kurzform` mit `motiv_datei`, `bauen`, `kurzform`, `hinweis_fehlend`; Migration 119 mit `form`, `format`, `vorgabe` und `video_kurzform_setzen`; `_kurzform` im Arbeiter; `KurzApi`, `kurzform_hilfen`; die Prüfseite für Reels; den Schalter `WERKBANK_STIMME_NUR_LOKAL`.

## Global Constraints

- Arbeitsbaum `C:\Users\User\ClaudeWork\wt-kurzform-schnitt`, Zweig `cc/kurzvideo-werkbank`. Kein Push, kein Zusammenführen, kein Ausrollen, kein Neustart und kein Anhalten von irgendetwas, kein Netz, kein bezahlter Aufruf. Nichts unter `spaces/rowboat` ändern.
- Die lokale Bilderzeugung, die auf diesem Rechner läuft, wird nie angehalten und nie neu gestartet. Kein Task ruft sie. Nur der letzte Schritt „Echter Nachweis“ ruft sie, und den führt allein der Controller aus.
- Migration 120 nur auf dem Wegwerf-Postgres der Tests, mit `MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin"` (in der Bash vor dem Aufruf). Nie gegen eine echte Datenbank, auch nicht in einer Transaktion mit ROLLBACK. Der Helfer startet und stoppt nur seinen eigenen Datenordner. Laufen die Live-Tests nicht, steht das mit Grund im Bericht.
- Keine schweren Läufe in den Tasks: kein Render, kein Sprech-Dienst, keine Bilderzeugung, kein Gesamtlauf der Tests.
- Öffentliches Repository:
  - „Betreiber“ schreiben.
  - Keine Namen von Personen, Marken, Kunden oder Rechnern.
  - Kein Stimm-, Bild- oder Videodienst beim Namen in neuen Texten. Bestehende Bezeichner (`bild_comfy`, `erzeugen_flux2`, `direkt_elevenlabs`, `LOKALE_ENGINE`) dürfen aufgerufen werden.
  - Keine Schlüssel ausgeben, keine `.env` lesen. Texte in Tests sind erfunden. Der echte Sprechtext des abgenommenen Reels wird nie committet.
- Fremde uncommittete Änderungen nicht anfassen. Committen nur per Pfad: `git add <pfad>`, `git commit -m "…" -m "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>" -- <pfade>`. Nie `commit -a`, nie `git stash`. Conventional Commits.
- Ein Auftrag ohne `eingabe.kurzvideo` läuft Byte für Byte wie bisher. Keine bestehende Grenze ändert sich. Keine bestehende SQL-Funktion wird ersetzt; der Kopf von 120 sagt das.
- Tests laufen so (aus dem Arbeitsbaum): `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <dateien> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/claude/kvc-<aufgabe>`. Python-Mehrzeiler nicht per `python -c` in der Bash; eine Skriptdatei schreiben.
- Festlegungen dieses Plans, die der Entwurf offenlässt oder die dem Code widersprechen:
  - **Ablage der Motivbilder (Widerspruch).** Der Entwurf nennt den Weg `PUT/GET /{aid}/bild/{name}` die „Ablage des Auftrags“. Im Code legt dieser Weg in den gemeinsamen Medienordner (`api.bilder._ordner()`) und ordnet die Datei der Firma zu (`medien_mandant.zuordnen`). `api.video._medienbilder` und `api.chat._medien` zeigen jede Datei oben in diesem Ordner in der Bildauswahl der Marke. Erzeugte Bilder sollen aber kein Markenmaterial sein. Darum liegen sie in einem Unterordner `<_ordner()>/_motive/<aid>/`, ohne Zuordnung. Diese Listen lesen nur die oberste Ebene.
  - **Frist.** Gerechnet wird in SQL mit der Zeit des Servers: `min(angelegt) + (10 + 4 × Anzahl) Minuten`. Ist die Frist um, setzt der Arbeiter die noch offenen Aufträge auf `gescheitert` („Die Zeit für die Bilder ist abgelaufen.“). Ein Bild, das später noch käme, wird nicht still eingesetzt; „Bild neu“ holt es nach.
  - **Streng nacheinander** gilt in SQL für alle Aufträge zusammen: `video_motiv_naechster` vergibt nichts, solange ein Bild mit gültiger Leihe in Arbeit ist (gesperrt per `pg_advisory_xact_lock`). So erzeugen auch zwei Bild-Arbeiter nie zwei Bilder zugleich.
  - **Grenze 20 (N7).** Die ersten 20 Motive in Konzeptreihenfolge bekommen einen Auftrag; weitere werden zu Ersatzbild 1. `video_motive_anlegen` lehnt mehr als 20 Zeilen je Auftrag ab. „Bild neu“ legt keine Zeile an, es zählt die Fassung der Zeile hoch.
  - **„Bild neu“ und der Stand des Auftrags.** Der Werkbank-Arbeiter sieht nur Aufträge in `in_arbeit` und `werkbank` (`marketing.video_arbeit`). Darum setzt `video_motiv_neu` den Auftrag sofort zurück in `werkbank`, wie „Nur Ton neu“ (115). Misslingt das neue Bild, bleibt das alte, und ein Hinweis steht am Werk. Der Betreiber gibt das Reel dann wieder an Sales, wie nach „Nur Ton neu“.
  - **Behaltener Ton (Widerspruch).** Der Entwurf sagt, Ton und Wortzeiten bleiben, „bis das Werk fertig ist“. Ein fertiges Werk sieht der Arbeiter aber nie wieder, und nach „Bild neu“ kommt es zurück. Darum bleibt der Ton in `<werkbank>/<aid8>/ton/sNN/` liegen und wird nach 14 Tagen ohne Änderung weggeräumt, einmal am Tag aus `main()`. Mit dem Ton bleibt `ablauf.json` liegen; daran misst der Nachweis P2 und P3.
  - **Wann der Ton wiederverwendet wird.** Neue Spalte `video_szenen.ton_aus_variante`. `video_reel_bild_einsetzen` setzt sie beim Wiederöffnen einer fertigen Szene auf die alte Variante. Der Arbeiter nimmt den behaltenen Ton nur, wenn `ton_aus_variante` nicht NULL ist und der behaltene Ton genau diese Variante, denselben Sprechtext, dieselbe Stimme und den Takt nennt (und die Szene jetzt im Takt gesprochen würde). Sonst spricht er wie bisher (eine bezahlte Stimme zählt dann wie jede Szene). Ein neuer Text oder eine neue Variante leert die Spalte über den Trigger `_video_szene_ton_herkunft_weg`, außer derselbe Schritt setzt sie selbst (`video_reel_bild_einsetzen`). „Nur Ton neu“ erhöht die Variante, die Spalte wird NULL, und es wird neu gesprochen.
  - **`motiv_datei` liest den Ordner (Widerspruch zu B).** Plan B nennt `werkbank_kurzform` ein reines Modul. `motiv_datei` liest jetzt den Ordner `auftrag` des Auftrags. Grund: die Naht aus B hat genau diese Signatur.
  - **Ordner `auftrag`.** Sein Pfad folgt wie `arbeitsordner` aus `LOCALAPPDATA`: `<werkbank>/<aid8>/auftrag`. An `video_bild` und `video_rendern` geht er als Parameter. Ein Eintrag `auftrag=…` in `WERKBANK_BILD_WURZELN` wird nie benutzt; der Name ist vergeben.
  - **Dateinamen.** Ablage am Server `m<AA>-<B>-<F>-<V>.jpg` (Abschnitt zweistellig, Bild, Fassung, Versuch). Im Ordner `auftrag` `m<AA>-<B>-f<F>.jpg`; `motiv_datei` nimmt die höchste Fassung. So bekommt ein neues Bild einen neuen Namen.
  - **Neu bauen nach „Bild neu“.** Der Arbeiter baut mit `bauen` alle Szenen neu und nimmt nur die Schritte der betroffenen Szene. Die anderen Szenen behalten ihre Kamerafahrten.
  - **Prompt.** Das Motiv geht wörtlich hinein (nur `strip`, ein Punkt am Ende weg, gekürzt auf `REEL_IDEE_MAX`), ohne `ohne_schrift`. Die Selbstprüfung läuft wie bei Bild-Reels (`BILD_SELBSTPRUEFUNG`). Der Nachweis schaltet sie ab, damit nie zwei schwere Modelle zugleich geladen sind.
  - **Löschen einer Marke.** Der Fremdschlüssel von `video_motive` auf `video_werke` hat `ON DELETE CASCADE`. So läuft `pult_mandant_loeschen` weiter, ohne ersetzt zu werden. Die Dateien unter `_motive/<aid>/` bleiben dabei liegen (offen, siehe Abschluss).
  - **Nachweis ohne `.env` und ohne Netz.** Das Programm setzt alle Schlüssel aus `server._ENV_KEYS` auf Zufallswerte, bevor es `api.server` importiert; so liest `_load_env_fallback` nichts. Es ersetzt `_db._run_psql` durch einen Weg zum Wegwerf-Postgres. Es erlaubt Verbindungen nur zu `127.0.0.1`, `::1` und `localhost`. Es leitet `LOCALAPPDATA`, `MARKETING_BILD_ORDNER` und `MARKETING_MEDIEN_ORDNER` in sein Ziel um. Die Firma `probe` hat keine Musik, damit P1 und P4 nur die Stimme messen.

## Review Focus

- Ein erzeugtes Bild landet in der Bildauswahl der Marke oder wird einer Firma zugeordnet (Test `test_motivbild_nie_in_der_markenauswahl`, Task 2).
- Der Render nimmt ein Bild aus dem Ordner `auftrag` eines anderen Auftrags oder aus einem eingerichteten Ordner namens `auftrag` (Test `test_auftrag_nur_fuer_den_eigenen_auftrag`, Task 5).
- „Bild neu“ spricht erneut oder bucht die bezahlte Stimme, obwohl der Ton passend liegt. Oder umgekehrt: Der alte Ton wird genommen, obwohl Text, Stimme oder „Nur Ton neu“ dazwischen kamen (Test `test_bild_neu_rendert_ohne_sprechen_und_ohne_buchung`, Task 7).
- Zwei Bilder entstehen zugleich, weil eine zweite Leihe vergeben wird, solange eine gültig ist (Test `test_naechster_streng_nacheinander`, Task 1).
- Läuft die Bilderzeugung nicht, wartet das Reel ewig oder hält den Arbeiter an. Richtig ist: Nach der Frist kommt Ersatzbild 1 samt Satz, und der Arbeiter schläft nie selbst (Test `test_frist_abgelaufen_ersatzbild_und_satz`, Task 6).

---

### Task 1: Migration 120 (Bildaufträge, Ton-Herkunft)

**Files:**
- Create: `spaces/marketing/db/120_video_motive.sql`
- Create: `spaces/marketing/db/verify_120.sql`
- Create: `spaces/marketing/db/rueckweg/120_video_motive_zurueck.sql`
- Create: `spaces/marketing/tests/test_migration_120.py`
- Create: `spaces/marketing/tests/test_migration_120_rueckweg.py`

**Interfaces:**
- Consumes: `marketing.video_werke`, `marketing.video_szenen` (mit `form`, `format`, `vorgabe` aus 119), `auftrag.auftraege` (`eingabe jsonb`, `stand`, `art`), `auftrag.stand_setzen`, `marketing._video_zaehlen`, `marketing._video_gesendet`, `marketing.video_kurzform_setzen` (nur in Tests). Alle unverändert.
- Produces:
  - Tabelle, per `CREATE TABLE IF NOT EXISTS`:
    ```
    marketing.video_motive (
      id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      auftrag uuid NOT NULL REFERENCES marketing.video_werke(auftrag) ON DELETE CASCADE,
      abschnitt int NOT NULL CHECK (abschnitt BETWEEN 1 AND 99),
      bild int NOT NULL CHECK (bild BETWEEN 0 AND 9),
      motiv text NOT NULL CHECK (length(btrim(motiv)) BETWEEN 1 AND 600),
      stand text NOT NULL DEFAULT 'offen' CHECK (stand IN ('offen','in_arbeit','fertig','gescheitert')),
      fassung int NOT NULL DEFAULT 1, versuche int NOT NULL DEFAULT 0, vergeben_bis timestamptz,
      datei text, fehler text, erledigt boolean NOT NULL DEFAULT false,
      angelegt timestamptz NOT NULL DEFAULT now(), geaendert timestamptz NOT NULL DEFAULT now(),
      UNIQUE (auftrag, abschnitt, bild))
    ```
  - `ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS ton_aus_variante int;`
  - Funktionen (alle `REVOKE ALL … FROM PUBLIC`, kein GRANT, kein SECURITY DEFINER):
    - `video_motive_anlegen(p_auftrag uuid, p_motive jsonb) RETURNS int`. `NULL` (nichts geschrieben), wenn: `p_motive` keine Liste mit 1 bis 20 Einträgen; ein Eintrag ohne ganzzahliges `abschnitt` 1–99, `bild` 0–9 oder ohne `motiv` mit 1–600 Zeichen nach `btrim`; ein Paar doppelt; der Auftrag nicht `art = 'video'` oder nicht in `in_arbeit`/`werkbank`; `eingabe ? 'kurzvideo'` falsch; das Werk nicht in `gliederung_stand = 'geplant'`; vorhandene plus neue Zeilen mehr als 20. Sonst `INSERT … ON CONFLICT (auftrag, abschnitt, bild) DO NOTHING`. Rückgabe: Zahl aller Zeilen des Auftrags.
    - `video_motive(p_auftrag uuid) RETURNS jsonb`: `{"motive": [...], "frist_abgelaufen": bool, "vergeben": bool}`. Zeilen nach `abschnitt, bild`, je `id, abschnitt, bild, motiv, stand, fassung, versuche, datei, fehler, erledigt`. `frist_abgelaufen` = `now() > min(angelegt) + make_interval(mins => 10 + 4 * count(*))`. `vergeben` = irgendeine Zeile mit `versuche > 0`. Ohne Zeilen `{"motive": [], "frist_abgelaufen": false, "vergeben": false}`.
    - `video_motiv_naechster(p_frist interval) RETURNS jsonb`, in dieser Reihenfolge:
      1. `NULL`, wenn `p_frist` nicht zwischen 1 und 60 Minuten liegt.
      2. `pg_advisory_xact_lock(hashtext('marketing.video_motiv_naechster'))`.
      3. Zeilen `in_arbeit` mit abgelaufener Leihe und `versuche >= 2` werden `gescheitert`, `fehler = 'Die Bilderzeugung brach zweimal ab.'`.
      4. `NULL`, wenn eine Zeile `in_arbeit` mit `vergeben_bis > now()` besteht.
      5. Die älteste Zeile (`angelegt, auftrag, abschnitt, bild`), die `offen` ist oder `in_arbeit` mit abgelaufener Leihe, deren Auftrag in `in_arbeit`/`werkbank` steht und nicht gesendet ist; `FOR UPDATE SKIP LOCKED`. Ohne Treffer `NULL`.
      6. `stand = 'in_arbeit'`, `versuche + 1`, `vergeben_bis = now() + p_frist`. Rückgabe `{id, auftrag, abschnitt, bild, motiv, fassung, versuch}` (`versuch` = neue Zahl der Versuche).
    - `video_motiv_verlaengern(p_id uuid, p_frist interval) RETURNS boolean`: nur `in_arbeit`, Frist wie oben.
    - `video_motiv_fertig(p_id uuid, p_datei text) RETURNS boolean`: nur `in_arbeit` und `p_datei ~ '^m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg$'`. Setzt `fertig`, `datei`, `fehler = NULL`, `vergeben_bis = NULL`, `erledigt = false`.
    - `video_motiv_fehler(p_id uuid, p_fehler text) RETURNS boolean`: nur `in_arbeit`. Setzt `gescheitert`, `fehler = left(coalesce(nullif(btrim(p_fehler), ''), 'Das Bild ist nicht gelungen.'), 300)`, `vergeben_bis = NULL`, `erledigt = false`.
    - `video_motiv_neu(p_auftrag uuid, p_abschnitt int, p_bild int) RETURNS boolean`. `false`, wenn die Zeile fehlt, nicht `fertig`/`gescheitert` ist, das Werk nicht `form = 'kurz'` mit `gliederung_stand <> 'geplant'` hat, der Auftrag gesendet ist oder nicht in `werkbank`/`erzeugt`/`wartet_freigabe` steht. Sonst: `stand = 'offen'`, `fassung + 1`, `versuche = 0`, `vergeben_bis`, `datei` und `fehler` auf `NULL`, `erledigt = false`; steht der Auftrag nicht in `werkbank`, folgt `auftrag.stand_setzen(…, 'werkbank')` (scheitert das: `RAISE`), dann `_video_zaehlen`.
    - `video_motive_erledigt(p_auftrag uuid, p_ids uuid[]) RETURNS int`: `erledigt = true` nur für Zeilen dieses Auftrags in `fertig`/`gescheitert`. Rückgabe: Zahl der geänderten Zeilen.
    - `video_motive_abschliessen(p_auftrag uuid) RETURNS int`: nur bei `gliederung_stand = 'geplant'`. Zeilen `offen`/`in_arbeit` werden `gescheitert` mit `'Die Zeit für die Bilder ist abgelaufen.'`, `vergeben_bis = NULL`.
    - `video_reel_bild_einsetzen(p_szene uuid, p_bild jsonb, p_ids uuid[]) RETURNS boolean`. `false` ohne Änderung, wenn `p_bild` kein Objekt ist, die Szene nicht zu einem Werk mit `form = 'kurz'` gehört oder eine Zeile aus `p_ids` nicht zu diesem Auftrag gehört. Je Stand der Szene:
      - `geplant`, `text_wartet`, `text_ok`: nur `bild = p_bild`, `geaendert = now()`.
      - `fertig`: Auftrag `FOR UPDATE`; nicht in `werkbank`/`erzeugt`/`wartet_freigabe` oder gesendet → `false`. Sonst wie `video_szene_ton_neu` (115): `stand = 'text_ok'`, `ton_aus_variante = variante`, `variante + 1`, `layout_versatz - 1`, `bild = p_bild`, `fehler`, `clip_datei`, `dauer_s`, `aufgegeben` auf `NULL`. Am Werk `video_veraltet = true`, `video_fehler = NULL`. Auftrag nach `werkbank`, `_video_zaehlen`.
      - jeder andere Stand: `false`.
      - Bei `true` zusätzlich `erledigt = true` für `p_ids`.

Kopf, wörtlich:
```
-- RUNBOOK: nach 119. Idempotent, eine Transaktion. Danach verify_120 (in ROLLBACK).
-- 120 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 120 bleibt stehen.
```
Darunter: Zweck; Sperren (`ALTER TABLE` auf `video_szenen` nimmt `ACCESS EXCLUSIVE` bis COMMIT); dass der Fremdschlüssel mit `ON DELETE CASCADE` das Löschen einer Marke ohne neue Lösch-Funktion trägt; `BEGIN; SET LOCAL lock_timeout = '5s'; … COMMIT;`.

`verify_120.sql`: klammert sich selbst (`BEGIN;` … `ROLLBACK;` allein auf ihrer Zeile), liest nur. Geprüft werden: Tabelle mit allen Spalten und Typen, der UNIQUE-Schlüssel, der Fremdschlüssel mit `confdeltype = 'c'`, die Spalte `ton_aus_variante`, alle zehn Funktionen mit genau diesen Signaturen, und dass `anon`, `authenticated` und `sales_app` keine davon ausführen dürfen. Am Ende `RAISE NOTICE 'verify_120 ok';`.

Rückweg, Kopf ab `-- Rueckweg zu 120_video_motive.sql:`. Der Kopf sagt: erst Bild-Arbeiter, Werkbank-Arbeiter und API zurücksetzen. Die Dateien unter `_motive/` am Server und die Ordner `auftrag` und `ton` am Rechner der Werkbank bleiben liegen. Das Skript ist wiederholbar, auch ohne 120 davor. Inhalt: alle zehn `DROP FUNCTION IF EXISTS`, `DROP TABLE IF EXISTS marketing.video_motive`, `ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS ton_aus_variante`, in einer Transaktion mit `lock_timeout`.

- [ ] **Step 1: Fehlschlagende Tests (`test_migration_120.py`, Muster von `test_migration_118.py` und `test_migration_119.py`)**

Statisch (laufen immer):
```python
M120, VERIFY = DB / "120_video_motive.sql", DB / "verify_120.sql"
KOPF = "-- RUNBOOK: nach 119. Idempotent, eine Transaktion. Danach verify_120 (in ROLLBACK)."
REGEL = "-- 120 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 120 bleibt stehen."
NEU = {
    "video_motive_anlegen": "marketing.video_motive_anlegen(uuid, jsonb)",
    "video_motive": "marketing.video_motive(uuid)",
    "video_motiv_naechster": "marketing.video_motiv_naechster(interval)",
    "video_motiv_verlaengern": "marketing.video_motiv_verlaengern(uuid, interval)",
    "video_motiv_fertig": "marketing.video_motiv_fertig(uuid, text)",
    "video_motiv_fehler": "marketing.video_motiv_fehler(uuid, text)",
    "video_motiv_neu": "marketing.video_motiv_neu(uuid, int, int)",
    "video_motive_erledigt": "marketing.video_motive_erledigt(uuid, uuid[])",
    "video_motive_abschliessen": "marketing.video_motive_abschliessen(uuid)",
    "video_reel_bild_einsetzen": "marketing.video_reel_bild_einsetzen(uuid, jsonb, uuid[])",
}

def test_kopf_regel_und_eine_transaktion(): ...       # wie 118/119: Zeilen 1-2, BEGIN/lock_timeout, ein COMMIT
def test_keine_vorhandene_funktion_ersetzt():
    namen = re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+marketing\.(\w+)\(", _ohne_kommentare(_sql()))
    assert sorted(namen) == sorted(NEU)
def test_rechte_nur_entzogen(): ...                   # REVOKE genau NEU, kein GRANT, kein SECURITY DEFINER
def test_fremdschluessel_mit_cascade():
    assert re.search(r"REFERENCES\s+marketing\.video_werke\(auftrag\)\s+ON\s+DELETE\s+CASCADE", _sql())
def test_verify_120_in_rollback_und_zusammen_eine_transaktion(): ...   # wie 118 mit zusammensetzen
```

Live (Fixture `pg`, modulweit): `KETTE_BIS_117`, `M118`, `M119`, dann `M120` zweimal. Hilfen: `HILFEN_119` und `SZENEN` aus `test_migration_119` (Plan B). `reel120(name)` legt einen Auftrag wie `reel119` an; `kurz120(name)` ruft danach `video_kurzform_setzen` und `video_selbst_entscheiden`.
```python
def test_120_wiederholbar_und_verify(pg):
    assert "verify_120 ok" in pg.ausfuehren(_verify())
    assert "verify_120 ok" in pg.ausfuehren(zusammensetzen([str(M120), str(VERIFY)]))

def test_anlegen_idempotent_und_hoechstens_20(pg):
    # zwei Motive -> 2; dieselbe Liste nochmal -> 2, keine neue Zeile, angelegt unveraendert
    # 19 weitere -> NULL, weiter 2 Zeilen; 21 auf einmal an neuem Auftrag -> NULL, 0 Zeilen
    # doppeltes Paar, abschnitt 0, bild 10, motiv "  " -> je NULL

def test_anlegen_nur_vor_der_gliederung_und_nur_fuer_kurzvideo(pg):
    # Werk nach video_kurzform_setzen (text_ok) -> NULL; Auftrag ohne kurzvideo in eingabe -> NULL

def test_naechster_streng_nacheinander(pg):
    # zwei Auftraege mit je einem Motiv
    # erster Aufruf -> Motiv des aelteren, versuch 1; zweiter Aufruf -> NULL (Leihe gueltig)
    # video_motiv_fertig(erstes, 'm01-0-1-1.jpg') -> true; dritter Aufruf -> Motiv des zweiten Auftrags

def test_lease_abgelaufen_zweimal_dann_gescheitert(pg):
    # vergeben_bis per UPDATE in die Vergangenheit (Testaufbau); naechster vergibt dasselbe Motiv, versuch 2
    # nochmal abgelaufen -> naechster gibt NULL; Zeile gescheitert mit 'Die Bilderzeugung brach zweimal ab.'

def test_frist_aus_anzahl(pg):
    # zwei Motive; angelegt = now() - 17 min -> frist_abgelaufen false; 19 min -> true; vergeben false

def test_fertig_und_fehler_nur_in_arbeit(pg):
    # fertig an offener Zeile -> false; fertig mit 'x.jpg' -> false; fehler(leer) -> 'Das Bild ist nicht gelungen.'

def test_abschliessen_setzt_offene_auf_gescheitert(pg): ...

def test_einsetzen_vor_dem_sprechen_nur_bild(pg):
    # kurz120; Szene 1 text_ok; einsetzen(sid, neues bild, [mid]) -> true
    # bild neu, stand text_ok, variante unveraendert, ton_aus_variante NULL, Zeile erledigt

def test_einsetzen_fertig_oeffnet_wie_ton_neu(pg):
    # Szene 1 per UPDATE fertig mit variante 2, layout_versatz 0; Auftrag per stand_setzen auf 'erzeugt'
    # -> true; stand text_ok, variante 3, ton_aus_variante 2, layout_versatz -1, clip_datei NULL,
    #    Werk video_veraltet true, Auftrag 'werkbank'

def test_einsetzen_wird_erzeugt_false_aendert_nichts(pg): ...   # to_jsonb der Szene vor/nach gleich

def test_einsetzen_fremde_zeile_false(pg): ...                  # mid eines anderen Auftrags

def test_bild_neu_nur_nach_fertig_oder_gescheitert_und_nie_gesendet(pg):
    # offen -> false; fertig -> true, fassung 2, stand offen, erledigt false; gesendet (Testaufbau) -> false

def test_marke_loeschen_nimmt_motive_mit(pg):
    # wie test_migration_117.test_marke_loeschen_raeumt_auf, mit Motiven am Werk der Marke:
    # pult_mandant_loeschen laeuft durch, danach 0 Zeilen in video_motive fuer diese Auftraege

def test_lange_form_unberuehrt(pg):
    # Werk aus _werk("w", "t120"): ton_aus_variante NULL; video_szene_ton_neu wie bisher

def test_fremde_rollen_duerfen_nicht(pg): ...                    # has_function_privilege je NEU: false
```
`test_migration_120_rueckweg.py` (Muster `test_migration_119_rueckweg.py`): statisch Kopfzeile und eine Transaktion. Live (eigene Fixture mit derselben Kette): Rückweg zweimal; dann sind Tabelle, Spalte und Funktionen weg; `video_kurzform_setzen` und `video_szene_ton_neu` laufen weiter; 120 lässt sich danach wieder einspielen (`verify_120 ok`).

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl**

Run: `MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin" … -m pytest spaces/marketing/tests/test_migration_120.py spaces/marketing/tests/test_migration_120_rueckweg.py … kvc-1`. Expected: FAIL mit `FileNotFoundError`.

- [ ] **Step 3: die drei SQL-Dateien schreiben** (wie oben).

- [ ] **Step 4: Tests grün**, dazu die Nachbarn

Run: `MARKETING_TEST_PG_BIN=… … test_migration_120.py test_migration_120_rueckweg.py test_migration_119.py test_migration_118.py … kvc-1`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(marketing): Migration 120 - Bildaufträge aus Motiven und Herkunft des Tons` mit den fünf Pfaden.

---

### Task 2: API-Wege des Bild-Arbeiters und Ablage der Motivbilder

**Files:**
- Modify: `spaces/marketing/api/werkbank.py`
- Create: `spaces/marketing/tests/test_werkbank_api_motive.py`

**Interfaces:**
- Consumes: `api.bilder._bild_schluessel`, `api.bilder._ordner`, `api.bilder._jpeg_pruefen`, `HF_BILD_MAX`, `_lesen_einer`, `_schreiben`, `_uuid_oder_404`, die Funktionen aus Task 1.
- Produces in `api/werkbank.py`:
  - `MOTIV_ORDNER = "_motive"`, `MOTIV_NAME = re.compile(r"m[0-9]{2}-[0-9]-[0-9]{1,3}-[0-9]{1,2}\.jpg")`, `MOTIV_FRIST = "10 minutes"`.
  - `MOTIV_NIMMT_NICHTS = "Der Bildauftrag nimmt kein Bild mehr an"` (409), `MOTIV_UNBEKANNT = "Unbekanntes Bild"` (404).
  - `_motiv_ordner(aid: str) -> Path`: `Path(_ordner()) / MOTIV_ORDNER / aid`. Nie `medien_mandant.zuordnen`.
  - `POST /api/werkbank/arbeiter/motiv/naechster` → `{"motiv": <jsonb oder null>}` aus `video_motiv_naechster('10 minutes')`.
  - `POST /api/werkbank/arbeiter/motiv/{mid}/weiter` → `video_motiv_verlaengern(mid, '10 minutes')`; `false` → 409 `MOTIV_NIMMT_NICHTS`.
  - `POST /api/werkbank/arbeiter/motiv/{mid}/fehler`, Body `{"befund": [...]}` wie `/reel-bild/{bid}/fehler` → `video_motiv_fehler(mid, <erster Befund als Text, höchstens 300 Zeichen>)`.
  - `POST /api/werkbank/arbeiter/motiv/{mid}`, rohes JPEG, gestreamt, höchstens `HF_BILD_MAX`, Prüfung mit `_jpeg_pruefen`. Reihenfolge: Schlüssel → `_uuid_oder_404(mid)` → Zeile lesen (`SELECT auftrag, abschnitt, bild, fassung, versuche, stand FROM marketing.video_motive WHERE id = …`); keine Zeile → 404 `MOTIV_UNBEKANNT`; nicht `in_arbeit` → 409 `MOTIV_NIMMT_NICHTS` → Name `m{abschnitt:02d}-{bild}-{fassung}-{versuche}.jpg` → über `.teil` nach `_motiv_ordner(auftrag)` schreiben → `video_motiv_fertig`. `false` oder Fehler dort: Datei weg, 409 `MOTIV_NIMMT_NICHTS`. Antwort `{"name": name}`.
  - Kein neuer Weg darf von einem älteren Weg des `arbeiter_router` verdeckt werden (FastAPI prüft der Reihe nach).

- [ ] **Step 1: Fehlschlagende Tests** (Fixtures `db`, `c` und Konstanten `A`, `B`, `AID` aus `test_werkbank_api.py` importieren)

```python
MID = "0123abcd-8888-8888-8888-888888888888"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
ZEILE = {"auftrag": AID, "abschnitt": 3, "bild": 1, "fassung": 2, "versuche": 1, "stand": "in_arbeit"}

def test_motivbild_nie_in_der_markenauswahl(db, c, monkeypatch):
    zugeordnet = []
    monkeypatch.setattr(medien_mandant, "zuordnen", lambda *a, **k: zugeordnet.append(a))
    db.antworten = [[ZEILE], [{"ok": True}]]
    r = c.post(f"{A}/motiv/{MID}", content=JPEG, headers={**B, "Content-Type": "image/jpeg"})
    assert r.status_code == 200 and r.json() == {"name": "m03-1-2-1.jpg"}
    assert (db.ordner / "_motive" / AID / "m03-1-2-1.jpg").read_bytes() == JPEG
    assert zugeordnet == [] and not list(db.ordner.glob("*.jpg"))          # oben im Medienordner liegt nichts
    assert "m03-1-2-1.jpg" not in json.dumps(video._medienbilder(KOPF_OK["mandant"]))
    assert db.sql[-1] == f"SELECT marketing.video_motiv_fertig('{MID}'::uuid, 'm03-1-2-1.jpg') AS ok"

def test_motivbild_abgelehnt_datei_weg(db, c):
    db.antworten = [[ZEILE], [{"ok": False}]]
    r = c.post(f"{A}/motiv/{MID}", content=JPEG, headers={**B, "Content-Type": "image/jpeg"})
    assert r.status_code == 409 and r.json()["detail"] == "Der Bildauftrag nimmt kein Bild mehr an"
    assert not (db.ordner / "_motive" / AID).exists() or not any((db.ordner / "_motive" / AID).iterdir())

def test_motivbild_nicht_in_arbeit_409_ohne_schreiben(db, c): ...   # stand "fertig" -> 409, keine Datei, kein fertig-SQL
def test_motivbild_kein_jpeg_oder_zu_gross(db, c): ...              # PNG-Kopf -> 422; 2 MB + 1 -> 413; nichts geschrieben
def test_motivbild_unbekannt_404(db, c): ...                        # keine Zeile -> 404 "Unbekanntes Bild"

def test_naechster_weiter_fehler(db, c):
    db.antworten = [[{"m": {"id": MID, "auftrag": AID, "abschnitt": 3, "bild": 1, "motiv": "Ein Feld im Nebel",
                            "fassung": 1, "versuch": 1}}]]
    assert c.post(f"{A}/motiv/naechster", headers=B).json()["motiv"]["id"] == MID
    assert db.sql[-1] == "SELECT marketing.video_motiv_naechster('10 minutes'::interval) AS m"
    db.antworten = [[{"ok": False}]]
    assert c.post(f"{A}/motiv/{MID}/weiter", headers=B).status_code == 409
    db.antworten = [[{"ok": True}]]
    assert c.post(f"{A}/motiv/{MID}/fehler", json={"befund": ["Schrift im Bild"]}, headers=B).status_code == 200
    assert db.sql[-1] == f"SELECT marketing.video_motiv_fehler('{MID}'::uuid, 'Schrift im Bild') AS ok"

def test_ohne_schluessel_401_ohne_sql(db, c): ...                    # alle vier Wege ohne X-Bild-Key

def test_motiv_wege_werden_nicht_verdeckt():
    wege = [(w.path, m) for w in werkbank.arbeiter_router.routes for m in w.methods]
    for i, (pfad, methode) in enumerate(wege):
        if "/motiv" in pfad:
            frueher = [w for w in werkbank.arbeiter_router.routes[:i] if methode in w.methods]
            assert not any(w.path_regex.match(pfad.replace("{mid}", MID).replace("{aid}", AID)) for w in frueher)
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_werkbank_api_motive.py … kvc-2`; Expected: 404/405).
- [ ] **Step 3: Wege schreiben** (Body-Streaming wie `hf_bild_ablegen`; SQL-Text exakt wie in den Tests).
- [ ] **Step 4: grün**, dazu `test_werkbank_api.py`, `test_reel_bilder_api.py` und `test_oberflaeche_medien.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Wege des Bild-Arbeiters für Bilder aus Motiven, eigene Ablage ohne Markenbezug` mit den zwei Pfaden.

---

### Task 3: API-Wege des Werkbank-Arbeiters, Client und Pult „Bild neu“

**Files:**
- Modify: `spaces/marketing/api/werkbank.py`
- Modify: `spaces/marketing/workers/werkbank_api.py`
- Modify: `spaces/marketing/tests/test_werkbank_api_motive.py`
- Modify: `spaces/marketing/workers/tests/test_werkbank_api_client.py`

**Interfaces:**
- Consumes: Task 1 und 2; `_werk`, `_szene_werk`, `_pult_werk`, `_kopf`, `_gesendet`, `GESENDET_SATZ`; aus Plan B `form` im Kopf, `_kurzform_pruefen` und `video_slides.HOCH_VORLAGEN`.
- Produces in `api/werkbank.py`:
  - `MOTIVE_MAX = 20`. Sätze: `MOTIVE_ZAHL = "Bildaufträge brauchen 1 bis 20 Motive"`, `MOTIV_FALSCH = "Motiv {i}: Abschnitt, Bild oder Text passt nicht"`, `MOTIVE_ABGELEHNT = "Die Bildaufträge passen nicht zu diesem Auftrag"` (409), `BILD_NEU_ABGELEHNT = "Das Bild kann gerade nicht neu erzeugt werden"` (409).
  - `_kurzform_bild_pruefen(bild: dict, i: int) -> None`: aus `_kurzform_pruefen` (Plan B) herausgezogen, gleiche Sätze, gleiche Grenzen. `_kurzform_pruefen` ruft sie; ihre Antworten ändern sich nicht.
  - `POST /{aid}/motive`, Body `{"motive": [{abschnitt, bild, motiv}]}` → Prüfung (422 mit den Sätzen) → `video_motive_anlegen` → `{"anzahl": n}`; `NULL` → 409 `MOTIVE_ABGELEHNT`.
  - `GET /{aid}/motive` → das jsonb aus `video_motive`.
  - `GET /{aid}/motiv/{name}`: `MOTIV_NAME` muss passen, sonst 404; Datei nur aus `_motiv_ordner(a)`; `FileResponse`.
  - `POST /{aid}/motive/erledigt`, Body `{"ids": [...]}` (jede eine UUID, höchstens 20) → `{"anzahl": n}`.
  - `POST /{aid}/motive/abschliessen` → `{"anzahl": n}`.
  - `POST /szene/{sid}/motiv-bild`, Body `{"bild": {...}, "ids": [...]}` → `_szene_werk(sid)` → `_kurzform_bild_pruefen(bild, nr)` → `video_reel_bild_einsetzen` → `{"ok": bool}` (auch `false` mit 200; der Arbeiter versucht es später).
  - `pult_werk`: Ist `kopf.get("form") == "kurz"`, kommt `"motive": <video_motive(a)>` dazu, mit genau einer Abfrage mehr. Bei der langen Form keine Abfrage mehr und kein Schlüssel `motive`.
  - Pult `POST /api/pult/werkbank/{aid}/motiv/{abschnitt}/{bild}/neu`, Body `{mandant, von}`. Reihenfolge wie `pult_ton_neu`: `_schluessel` → `_uuid_oder_404` → `abschnitt` 1–99 und `bild` 0–9 als Zahl, sonst 404 `MOTIV_UNBEKANNT` ohne SQL → `_pult_werk(a, _kopf(payload))` (fremde Firma 404) → kein Reel: 404 `MOTIV_UNBEKANNT` → `_gesendet(a)` → 409 `GESENDET_SATZ` → `video_motiv_neu` → `false`: 409 `BILD_NEU_ABGELEHNT`. Antwort `{"ok": true}`.
- Produces in `workers/werkbank_api.py` (`WerkbankApi`):
  - `motive_anlegen(self, aid: str, motive: list[dict]) -> int`
  - `motive(self, aid: str) -> dict`
  - `motiv_holen(self, aid: str, name: str, ziel: Path) -> int` (Bytes; über `.teil` wie `bild_holen`)
  - `motive_erledigt(self, aid: str, ids: list[str]) -> int`
  - `motive_abschliessen(self, aid: str) -> int`
  - `motiv_einsetzen(self, sid: str, bild: dict, ids: list[str]) -> bool`

- [ ] **Step 1: Fehlschlagende Tests**

In `test_werkbank_api_motive.py`:
```python
MOTIVE = [{"abschnitt": 1, "bild": 0, "motiv": "Ein Feld im Nebel"}, {"abschnitt": 2, "bild": 1, "motiv": "Hände im Teig"}]
KOPF_REEL = {**KOPF_OK, "form": "kurz"}

def test_motive_anlegen(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/motive", json={"motive": MOTIVE}, headers=B)
    assert r.status_code == 200 and r.json() == {"anzahl": 2}
    assert db.sql[1].startswith(f"SELECT marketing.video_motive_anlegen('{AID}'::uuid, ")

@pytest.mark.parametrize("motive, satz", [([], "Bildaufträge brauchen 1 bis 20 Motive"),
                                          (MOTIVE * 11, "Bildaufträge brauchen 1 bis 20 Motive"),
                                          ([{"abschnitt": 0, "bild": 0, "motiv": "x"}], "Motiv 1: Abschnitt, Bild oder Text passt nicht"),
                                          ([{"abschnitt": 1, "bild": 0, "motiv": " "}], "Motiv 1: Abschnitt, Bild oder Text passt nicht")])
def test_motive_grenzen_422_ohne_schreiben(db, c, motive, satz): ...

def test_motive_abgelehnt_409(db, c): ...                  # [{"n": None}] -> 409 MOTIVE_ABGELEHNT

def test_motiv_holen_nur_aus_dem_eigenen_ordner(db, c):
    (db.ordner / "_motive" / AID).mkdir(parents=True)
    (db.ordner / "_motive" / AID / "m01-0-1-1.jpg").write_bytes(JPEG)
    (db.ordner / "m01-0-1-1.jpg").write_bytes(b"fremd")
    db.antworten = [[KOPF_OK]]
    assert c.get(f"{A}/{AID}/motiv/m01-0-1-1.jpg", headers=B).content == JPEG
    for name in ("..%2Fm01-0-1-1.jpg", "bild.png", "m1-0-1-1.jpg"):
        db.antworten = [[KOPF_OK]]
        assert c.get(f"{A}/{AID}/motiv/{name}", headers=B).status_code == 404

def test_einsetzen_prueft_das_bild_und_meldet_false(db, c): ...   # 17 Schritte -> 422; {"ok": False} -> 200 {"ok": False}

def test_pult_bild_neu(db, c):
    db.antworten = [[KOPF_REEL], GESENDET_NEIN, [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/motiv/3/1/neu", json={"mandant": KOPF_OK["mandant"], "von": "seite"}, headers=P)
    assert r.status_code == 200 and db.sql[-1] == f"SELECT marketing.video_motiv_neu('{AID}'::uuid, 3, 1) AS ok"

def test_pult_bild_neu_fremde_firma_404_zuerst_lange_form_404_abgelehnt_409(db, c): ...
def test_pult_bild_neu_gesendet_409(db, c): ...
def test_pult_werk_motive_nur_beim_reel(db, c): ...        # lange Form: Zahl der Abfragen wie vorher, kein "motive"
```
In `test_werkbank_api_client.py` je Methode ein Test mit ersetztem `_anfrage`, der Methode, Pfad und Body aufzeichnet (Muster der vorhandenen Client-Tests), z. B. `("POST", f"/{AID}/motive", {"motive": MOTIVE})` und `("POST", f"/szene/{SID}/motiv-bild", {"bild": b, "ids": [MID]})`.

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_werkbank_api_motive.py spaces/marketing/workers/tests/test_werkbank_api_client.py … kvc-3`).
- [ ] **Step 3: Wege, Pult-Weg und Client schreiben.**
- [ ] **Step 4: grün**, dazu `test_werkbank_api.py` (auch Plan Bs Kurzform-Tests) und `test_chat_werkbank.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Bildaufträge anlegen, lesen, holen und einsetzen; Bild neu am Pult` mit den vier Pfaden.

---

### Task 4: Der Bild-Arbeiter erzeugt Bilder aus Motiven

**Files:**
- Modify: `spaces/marketing/claw/bild_prompt.py`
- Modify: `spaces/marketing/workers/bild_worker.py`
- Create: `spaces/marketing/tests/test_bild_worker_motive.py`

**Interfaces:**
- Consumes: `ArbeiterApi`, `ApiFehler`, `_bilder`, `_halten`, `_modelle_fuer`, `REEL_MASSE["reel"]`, `REEL_VERHAELTNIS`, `bildplaetze.Platz`, `modell()`, die Fehlerzuordnung aus `_reel_bild`; die Wege aus Task 2.
- Produces in `bild_prompt.py`:
  - `MOTIV_STIL = "natürliches Foto, natürliches Licht, echte Farben"`
  - `motiv_prompt(motiv: str) -> str` = `f"{kern}. {MOTIV_STIL}, {QUALITAET}, {VERBOT}"` mit `kern = motiv.strip().rstrip(".")[:REEL_IDEE_MAX]`. Ohne Bildstil der Marke, ohne `ohne_schrift`.
- Produces in `bild_worker.py`:
  - `class MotivApi(ArbeiterApi)`: `PRAEFIX = "/api/werkbank/arbeiter/motiv"`; `naechster() -> dict | None` (`.get("motiv")`), `weiter(mid)`, `bild(mid, platz, daten, format) -> str` (rohes JPEG an `/{mid}`, Rückgabe `["name"]`), `fehler(mid, befund)`; `quelle = vorlage = fertig = zurueck = None`.
  - `_motiv_bild(api: MotivApi, auftrag: dict, comfy, prompt, messen) -> str` mit den Ergebnissen `"verworfen"`, `"frist"`, `"motiv_fehler"`, `"motiv_bild"`. Gebaut wie `_reel_bild`: ein Platz `id=f"m{abschnitt:02d}{bild}"`, Anzeige- und Erzeugungsmaß aus `REEL_MASSE["reel"]` (864×1536), `alt=motiv[:200]`, Prompt `prompt.motiv_prompt(motiv)`. Gleiche Fehlerzuordnung, gleiche Zahl der Versuche je Platz. Ohne Bild folgt `api.fehler(mid, befunde)`.
  - `motiv_durchlauf(motiv: MotivApi, comfy, prompt, messen) -> str`: `"leer"` ohne Auftrag, sonst das Ergebnis von `_motiv_bild`.
  - `ein_durchlauf(..., reel=None, motiv=None)`: Reihenfolge Newsletter, dann Reel (Ideen und Bild), dann Motiv. Ein Motiv kommt nur dran, wenn die beiden davor `"leer"` melden. Ohne `motiv` ist alles wie bisher.
  - `main()` baut zusätzlich `MotivApi(url, schluessel)` aus denselben Werten wie `ReelApi` und übergibt `motiv=`.

- [ ] **Step 1: Fehlschlagende Tests** (Fakes wie in `tests/test_bild_worker.py`: falsches Comfy-Objekt mit `erzeugen_flux2`, `erzeugen`, `freigeben`, `laeuft`; falsches `messen`)

```python
def test_prompt_ohne_markenstil():
    p = bild_prompt.motiv_prompt("  Hände kneten Teig.  ")
    assert p == ("Hände kneten Teig. natürliches Foto, natürliches Licht, echte Farben, "
                 "editorial quality, high detail, no text, no letters, no words, no logos, no watermark")
    assert "Bildstil" not in p and bild_prompt.BILDSTIL_STANDARD not in p

def test_reihenfolge_der_drei_arten():
    # Newsletter da -> Newsletter, MotivApi.naechster nie gerufen
    # Newsletter leer, Reel-Bild da -> Reel, Motiv nie gerufen
    # beide leer, Motiv da -> Motiv; ohne motiv= -> "leer" wie bisher

def test_motiv_864_x_1536_und_hochgeladen():
    # erzeugt wird mit (864, 1536); MotivApi.bild bekommt JPEG-Bytes; Ergebnis "motiv_bild"; weiter() vorher gerufen

def test_motiv_ohne_bild_meldet_fehler():          # Selbstpruefung verwirft dreimal -> fehler(mid, befunde), "motiv_fehler"
def test_motiv_api_409_verworfen_500_frist():      # ApiFehler(409) -> "verworfen"; ApiFehler(503) -> "frist"
def test_ohne_motiv_ein_durchlauf_wie_bisher(): ... # Aufrufe der Fakes gleich wie ohne den neuen Parameter
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_bild_worker_motive.py … kvc-4`).
- [ ] **Step 3: Prompt, Adapter, Arbeit und Verdrahtung schreiben.**
- [ ] **Step 4: grün**, dazu `tests/test_bild_worker.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Bild-Arbeiter erzeugt Bilder aus Motiven, nach Newsletter und Reel` mit den drei Pfaden.

---

### Task 5: Ordner `auftrag` als Parameter, behaltener Ton

**Files:**
- Modify: `spaces/marketing/claw/video_bild.py`
- Modify: `spaces/marketing/workers/video_rendern.py`
- Create: `spaces/marketing/workers/werkbank_ablage.py`
- Modify: `spaces/marketing/workers/werkbank_kurzform.py`
- Create: `spaces/marketing/workers/tests/test_werkbank_ablage.py`
- Modify: `spaces/marketing/claw/tests/test_video_bild.py`

**Interfaces:**
- Consumes: `video_stimme.Gesprochen`, `Satz`, `Wort`; `video_bild._finden`.
- Produces in `video_bild.py`:
  - `AUFTRAG = "auftrag"`. `wurzeln()` lässt einen Eintrag dieses Namens weg. `namen`, `liste` und `erlaubte_namen` nennen ihn nie.
  - `finden(datei, erlaubt=None, auftrag_ordner: Path | None = None)`, `finden_clip(datei, erlaubt=None, auftrag_ordner=None)`, `aufloesen(szene, erlaubt=None, auftrag_ordner=None)`. Beginnt `datei` mit `auftrag/`: ohne `auftrag_ordner` immer `None`; sonst wird der Rest nur in diesem Ordner gesucht, mit denselben Regeln (kein Laufwerk, kein `..`, keine versteckten Teile, aufgelöst innerhalb des Ordners, Endung und Größe wie bisher). `erlaubt` gilt dafür nicht. Andere Namen gehen wie bisher.
- Produces in `video_rendern.py`:
  - `szene_rendern(szene, gesprochen, marke, ordner, ziel, auftrag_ordner: Path | None = None) -> float`; der Ordner geht an `video_bild.finden`. Ohne ihn ändert sich nichts.
- Produces in `werkbank_ablage.py`:
  - `wurzel() -> Path`: `%LOCALAPPDATA%\VibeMind\werkbank` (zur Laufzeit gelesen, wie `arbeitsordner`).
  - `auftrag_ordner(aid: str) -> Path`: `wurzel() / aid8 / "auftrag"`.
  - `ton_ordner(aid: str, nr: int) -> Path`: `wurzel() / aid8 / "ton" / f"s{nr:02d}"`.
  - `TON_DATEI = "ton.json"`.
  - `ton_sichern(szene_ordner: Path, ziel: Path, gesprochen: Gesprochen, meta: dict) -> None`: kopiert alle `*.wav` und `ablauf.json` aus `szene_ordner` nach `ziel.teil`, schreibt dort `ton.json` = `{"meta": meta, "gesprochen": …}`, ersetzt dann `ziel` (alter Inhalt weg).
  - `ton_laden(ziel: Path, szene_ordner: Path) -> tuple[dict, Gesprochen] | None`: liest `ton.json`, kopiert die WAV-Dateien nach `szene_ordner` und gibt `Gesprochen` mit `wav = szene_ordner / <name>` zurück. `None` bei fehlender Datei, kaputtem JSON oder fehlender WAV.
  - `aufraeumen(jetzt: float, tage: int = 14) -> int`: löscht Ordner `ton` und `auftrag` unter `wurzel()`, deren neueste Datei älter als `tage` ist. Rückgabe: Zahl der gelöschten Ordner. Andere Ordner bleiben.
- Produces in `werkbank_kurzform.py`:
  - `motiv_datei(auftrag, abschnitt, bild)`: sucht in `werkbank_ablage.auftrag_ordner(auftrag)` die Dateien `m{abschnitt:02d}-{bild}-f<F>.jpg` und gibt `f"auftrag/{name}"` mit der höchsten Fassung `F` zurück; sonst `None`.
  - `motiv_name(abschnitt: int, bild: int, fassung: int) -> str`.
  - `motive_aus(kurzvideo: dict) -> list[dict]`: `{"abschnitt", "bild", "motiv"}` je Motiv ohne `datei` (erstes Bild = 0, `weitere` ab 1), in Konzeptreihenfolge, höchstens die ersten 20.

- [ ] **Step 1: Fehlschlagende Tests**

In `test_video_bild.py`:
```python
def test_auftrag_nur_fuer_den_eigenen_auftrag(tmp_path, monkeypatch):
    a, b = tmp_path / "a" / "auftrag", tmp_path / "b" / "auftrag"
    a.mkdir(parents=True); b.mkdir(parents=True)
    (a / "m01-0-f1.jpg").write_bytes(JPEG_KLEIN)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"auftrag={a}")
    assert video_bild.finden("auftrag/m01-0-f1.jpg") is None                     # eingerichteter Ordner zaehlt nicht
    assert video_bild.finden("auftrag/m01-0-f1.jpg", auftrag_ordner=b) is None    # fremder Auftrag
    assert video_bild.finden("auftrag/m01-0-f1.jpg", auftrag_ordner=a) == str(a / "m01-0-f1.jpg")
    assert video_bild.finden("auftrag/../a/auftrag/m01-0-f1.jpg", auftrag_ordner=b) is None
    assert "auftrag" not in video_bild.namen()
```
(Rückgabetyp von `finden` wie heute; ist er `Path`, gilt der Vergleich mit `Path`.)

In `test_werkbank_ablage.py`:
```python
def test_ton_sichern_und_laden(tmp_path):
    # Szenenordner mit satz-01.wav, satz-02.wav, stimme.wav, ablauf.json; Gesprochen mit zwei Saetzen,
    # Worten, schnitt, takt True -> sichern -> laden in neuen Ordner: gleiche Felder, wav im neuen Ordner,
    # Bytes der WAV gleich, ablauf.json nur im Ton-Ordner
def test_ton_laden_ohne_wav_none(tmp_path): ...
def test_aufraeumen_nur_alt_und_nur_ton_und_auftrag(tmp_path, monkeypatch): ...   # os.utime fuer das Alter
def test_motiv_datei_hoechste_fassung(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    o = werkbank_ablage.auftrag_ordner(AID); o.mkdir(parents=True)
    for f in (1, 3, 2): (o / f"m02-1-f{f}.jpg").write_bytes(b"x")
    assert werkbank_kurzform.motiv_datei(AID, 2, 1) == "auftrag/m02-1-f3.jpg"
    assert werkbank_kurzform.motiv_datei(AID, 2, 0) is None
def test_motive_aus_reihenfolge_und_hoechstens_20(): ...
def test_rendern_reicht_den_ordner_weiter(tmp_path, monkeypatch):
    # video_bild.finden ersetzen und Argumente aufzeichnen; szene_rendern bis vor ffmpeg mit Fake (_lauf ersetzt)
    # -> auftrag_ordner kommt an; ohne Parameter kommt None
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… spaces/marketing/claw/tests/test_video_bild.py spaces/marketing/workers/tests/test_werkbank_ablage.py … kvc-5`).
- [ ] **Step 3: schreiben** (wie oben).
- [ ] **Step 4: grün**, dazu `claw/tests/test_video_ordner_erlaubt.py`, `workers/tests/test_video_rendern.py`, `test_video_rendern_takt.py`, `test_kurzform_probe.py` und `test_werkbank_kurzform.py` unverändert grün. Dort, wo `test_werkbank_kurzform.py` (Plan B) `motiv_datei` per `monkeypatch` ersetzt, bleibt das so; der Test `test_motiv_datei_ist_die_naht` setzt dafür `LOCALAPPDATA` auf einen leeren `tmp_path` (einzige Änderung an Bs Tests, im Bericht nennen).
- [ ] **Step 5: Commit** `feat(marketing): Ordner auftrag als Parameter, behaltener Ton je Reel-Szene` mit den sechs Pfaden (und `test_werkbank_kurzform.py`, falls geändert).

---

### Task 6: Werkbank-Arbeiter bestellt Bilder und wartet ohne zu blockieren

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`
- Create: `spaces/marketing/workers/tests/test_werkbank_arbeiter_motive.py`

**Interfaces:**
- Consumes: `werkbank_kurzform.kurzform`, `motive_aus`, `motiv_name`, `hinweis_fehlend`; `werkbank_ablage.auftrag_ordner`; Client aus Task 3; `_kurzform` aus Plan B.
- Produces:
  - `SATZ_BILDERZEUGUNG = "Die Bilderzeugung lief in der Wartezeit nicht. Fehlende Bilder holst du mit „Bild neu“ nach."`, Hinweis-Schlüssel `kurzform_bilderzeugung`.
  - `_motive_holen(c: _Lauf, aid: str, motive: list[dict]) -> list[str]`: lädt jede Zeile `fertig` mit `datei` nach `auftrag_ordner(aid) / motiv_name(abschnitt, bild, fassung)`, wenn sie dort noch fehlt. Rückgabe: ids der geladenen und schon vorhandenen Zeilen.
  - `_kurzform(c, werk)` (aus B) bekommt vor dem Setzen diese Schritte:
    1. Prüfung wie in B: `kurzform(aid, kurzvideo, figur_gross)`. `KurzformFehler` → aufgeben wie in B; es wird nichts bestellt.
    2. `liste = motive_aus(kurzvideo)`. Leer → weiter wie in B.
    3. `c.lease`, `c.api.motive_anlegen(aid, liste)` (409 → `None`), dann `stand = c.api.motive(aid)`.
    4. Ist eine Zeile `offen`/`in_arbeit` und `frist_abgelaufen` falsch: Rückgabe `None`. Der Arbeiter schläft dabei nie selbst; der nächste Durchlauf nimmt das Werk wieder (es steht weiter in `geplant`).
    5. Ist die Frist um und noch etwas offen: `c.api.motive_abschliessen(aid)`. War `vergeben` falsch, folgt `c.hinweis(aid, "kurzform_bilderzeugung", SATZ_BILDERZEUGUNG)`.
    6. `ids = _motive_holen(...)`, dann noch einmal `kurzform(...)` und `c.api.kurzform(...)` wie in B (mit Hinweis `kurzform_bilder_fehlen`), danach `c.api.motive_erledigt(aid, <alle ids in fertig oder gescheitert>)`.
  - Ein Reel wird erst gesprochen und gerendert, wenn seine Bilder entschieden sind: Vor Schritt 6 gibt es keine Szenen, also nimmt `_erzeugen` nichts.

- [ ] **Step 1: Fehlschlagende Tests** (`KurzApi`, `F`, `werk`, `wirft`, `ein_durchlauf`, `REEL` aus Plan B; neu `class MotivKurzApi(KurzApi)` mit `motive_anlegen`, `motive`, `motiv_holen` (schreibt die Bytes nach `ziel`), `motive_erledigt`, `motive_abschliessen`, alle aufzeichnend; `KONZEPT_MOTIVE` = `KONZEPT` mit Motiven in Abschnitt 1 (erstes Bild) und Abschnitt 2 (`weitere`))

```python
def test_bestellt_einmal_und_wartet_ohne_schlafen(F, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    F["warte"] = wirft(AssertionError("geschlafen"))
    api = MotivKurzApi([werk(eingabe={"thema": "T", "kurzvideo": KONZEPT_MOTIVE})],
                       motive={"motive": [zeile_m(1, 0, "offen"), zeile_m(2, 1, "offen")],
                               "frist_abgelaufen": False, "vergeben": False})
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) is None
    assert api.rufe("motive_anlegen") == [{"aid": AID_A, "motive": [
        {"abschnitt": 1, "bild": 0, "motiv": "Ein Feld im Nebel"}, {"abschnitt": 2, "bild": 1, "motiv": "Hände im Teig"}]}]
    assert api.rufe("kurzform") == []
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)          # zweiter Durchlauf: wieder nur lesen
    assert api.zaehlt("motive_anlegen") == 2 and api.rufe("kurzform") == []   # anlegen ist idempotent

def test_bilder_da_reel_mit_bildern(F, tmp_path, monkeypatch):
    # beide Zeilen fertig mit datei -> motiv_holen zweimal; kurzform mit "auftrag/m01-0-f1.jpg" im ersten Schritt
    # von Szene 1 (vorlage bildszene); kein Hinweis kurzform_bilder_fehlen; motive_erledigt mit beiden ids

def test_frist_abgelaufen_ersatzbild_und_satz(F, tmp_path, monkeypatch):
    F["warte"] = wirft(AssertionError("geschlafen"))
    # beide Zeilen offen, frist_abgelaufen True, vergeben False
    # -> motive_abschliessen einmal; Hinweise in dieser Reihenfolge:
    #    ("kurzform_bilderzeugung", SATZ_BILDERZEUGUNG), ("kurzform_bilder_fehlen", hinweis_fehlend(2))
    # -> kurzform gesetzt, Szene 1 beginnt mit {"vorlage": "avatar", ...}

def test_frist_abgelaufen_eines_gescheitert_nur_fehlend(F, tmp_path, monkeypatch):
    # Zeile 1 fertig, Zeile 2 gescheitert, vergeben True -> kein SATZ_BILDERZEUGUNG, hinweis_fehlend(1)

def test_konzeptfehler_bestellt_nichts(F, tmp_path, monkeypatch):
    # Datei probe/c.png fehlt -> gliederung_aufgegeben wie in B, motive_anlegen nie gerufen

def test_ohne_motive_wie_plan_b(F, tmp_path, monkeypatch): ...   # KONZEPT ohne motiv -> motive_anlegen nie
def test_auftrag_ohne_kurzvideo_ruft_keine_motivwege(F): ...    # api.zaehlt je Motiv-Methode == 0
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_werkbank_arbeiter_motive.py … kvc-6`).
- [ ] **Step 3: `_kurzform` erweitern, `_motive_holen` schreiben.**
- [ ] **Step 4: grün**, mit `test_werkbank_arbeiter.py`, `test_werkbank_arbeiter_takt.py` und `test_werkbank_arbeiter_kurzform.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Werkbank bestellt Bilder aus Motiven und wartet bis zur Frist` mit den zwei Pfaden.

---

### Task 7: „Bild neu“ einsetzen und ohne Sprechen neu rendern

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`
- Modify: `spaces/marketing/workers/tests/test_werkbank_arbeiter_motive.py`

**Interfaces:**
- Consumes: Task 3, Task 5 (`ton_sichern`, `ton_laden`, `ton_ordner`, `auftrag_ordner`, `aufraeumen`), `bauen`.
- Produces:
  - `SATZ_BILD_NEU_GESCHEITERT = "Das neue Bild für Abschnitt {abschnitt} ist nicht gelungen. Das bisherige bleibt."`, Hinweis-Schlüssel `f"motiv_neu_{mid[:8]}_f{fassung}"`.
  - `_motive(c: _Lauf, werk: dict) -> str | None`, ein neuer Schritt zwischen `_texte` und `_erzeugen`. Ohne Reel oder bei `gliederung_stand == "geplant"`: sofort `None`, ohne API-Aufruf. Sonst:
    1. `c.api.motive(aid)`; nur Zeilen mit `erledigt` falsch zählen.
    2. `gescheitert`: Hinweis `SATZ_BILD_NEU_GESCHEITERT`, dann `motive_erledigt` für diese Zeile.
    3. `fertig`: `_motive_holen`, `bauen(aid, kurzvideo)`; je betroffener Szene (die Szene, deren `vorgabe` den Abschnitt nennt) `c.api.motiv_einsetzen(sid, neu.szenen[nr - 1]["bild"], ids)`. Ein `true` gibt `"motiv"` zurück; nur `false` gibt `None` (später wieder).
  - Die Schrittfolge in `ein_durchlauf` wird `(_gliederung, _texte, _motive, _erzeugen, _fertig)`.
  - `_ton_wiederverwenden(c, werk, zeile, stimme, ordner) -> Gesprochen | None`: nur bei einem Reel, wenn `zeile["ton_aus_variante"]` nicht NULL ist (der Trigger leert die Spalte bei neuem Text oder neuer Variante) und `ton_laden(ton_ordner(aid, nr), ordner)` Metadaten mit genau dieser alten Variante, demselben `sprechtext`, derselben `stimme` und `takt` wahr liefert.
  - `_erzeugen` bei einem Reel:
    - nach `rmtree(ordner)`: `gesprochen = _ton_wiederverwenden(...)`. Ist er da, entfallen `_buchen` und `_sprechen_gezaehlt`.
    - `c.rendern(szene, gesprochen, marke, ordner, ziel, auftrag_ordner(aid))` (sechstes Argument nur beim Reel; die lange Form ruft wörtlich wie heute mit fünf).
    - nach `szene_clip` und vor dem letzten `rmtree`: `ton_sichern(ordner, ton_ordner(aid, nr), gesprochen, {"variante": variante, "sprechtext": …, "stimme": stimme, "takt": True})`. Scheitert das, nur eine Warnung im Log.
  - `main()`: einmal am Tag `werkbank_ablage.aufraeumen(time.time())`.

- [ ] **Step 1: Fehlschlagende Tests**

```python
def test_bild_neu_rendert_ohne_sprechen_und_ohne_buchung(F, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    gesprochen = []
    F["sprechen"] = lambda *a, **k: gesprochen.append(a) or sprechen_fake(*a)
    gebucht = []
    monkeypatch.setattr(wa, "_sprech_weg", lambda *a, **k: "direkt")      # bezahlter Weg: Buchung waere faellig
    monkeypatch.setattr(wa, "_buchen", lambda *a: gebucht.append(a) or True)
    # Durchlauf 1: Reel-Szene 1 wird_erzeugt, variante 1 -> gesprochen, gerendert, Ton in ton/s01 gesichert
    # Durchlauf 2: dieselbe Szene, variante 2, ton_aus_variante 1, neues bild -> "clip"
    assert len(gesprochen) == 1 and len(gebucht) == 1           # beim zweiten Mal weder gesprochen noch gebucht
    # rendern bekam beim zweiten Mal ein Gesprochen mit denselben Satz-Zeiten und wav im neuen Szenenordner,
    # sechstes Argument auftrag_ordner(AID_A); szene_clip mit variante 2

def test_ton_neu_nach_bild_neu_spricht_wieder(F, tmp_path, monkeypatch):
    # gesicherter Ton variante 2; Zeile variante 3, ton_aus_variante 1 -> gesprochen
def test_anderer_text_oder_stimme_spricht_wieder(F, tmp_path, monkeypatch): ...
def test_kaputter_ton_spricht_wieder(F, tmp_path, monkeypatch): ...      # ton.json fehlt -> sprechen

def test_motive_setzt_neues_bild_ein(F, tmp_path, monkeypatch):
    # Werk text_ok, Szene 1 fertig mit vorgabe [{"nr":1},{"nr":2}]; Zeile (1,0) fertig fassung 2, erledigt False
    # -> motiv_holen nach auftrag/m01-0-f2.jpg; motiv_einsetzen(sid1, bild mit "auftrag/m01-0-f2.jpg", [mid])
    # Ergebnis "motiv"; _erzeugen in diesem Durchlauf nicht erreicht

def test_bild_neu_gescheitert_hinweis_und_altes_bild_bleibt(F, tmp_path, monkeypatch):
    # Zeile gescheitert, fassung 2 -> Hinweis SATZ_BILD_NEU_GESCHEITERT.format(abschnitt=1),
    # motive_erledigt([mid]), motiv_einsetzen nie

def test_lange_form_rendert_mit_fuenf_argumenten_und_ohne_ton_ablage(F, tmp_path, monkeypatch):
    # rendern_fake prueft len(args) == 4 nach szene; kein Ordner "ton" unter tmp_path; keine Motiv-Aufrufe
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_werkbank_arbeiter_motive.py … kvc-7`).
- [ ] **Step 3: `_motive`, `_ton_wiederverwenden`, die Änderungen in `_erzeugen` und das Aufräumen schreiben.**
- [ ] **Step 4: grün**, dazu `test_werkbank_arbeiter.py`, `test_werkbank_arbeiter_takt.py`, `test_werkbank_arbeiter_kurzform.py` und `test_werkbank_hf.py` unverändert grün (Vergleich „ohne `kurzvideo` unverändert“).
- [ ] **Step 5: Commit** `feat(marketing): Bild neu setzt das Bild ein und rendert aus dem behaltenen Ton` mit den zwei Pfaden.

---

### Task 8: „Bild neu“ auf der Prüfseite

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/werkbank_pruefen.py`
- Modify: `spaces/marketing/api/oberflaeche/werkbank.py`
- Modify: `spaces/marketing/api/oberflaeche/daten.py`
- Modify: `spaces/marketing/api/oberflaeche/__init__.py`
- Modify: `spaces/marketing/tests/test_oberflaeche_werkbank.py` (nur die Attrappe)
- Modify: `spaces/marketing/tests/test_oberflaeche_werkbank_reel.py`

**Interfaces:**
- Consumes: `"motive"` aus `pult_werk` (Task 3), `_vorgabe_html` aus Plan B, der Pult-Weg aus Task 3.
- Produces:
  - `werkbank_pruefen.TEXTE` je Sprache:
    - `motiv_neu` („Bild neu“ / „New image“)
    - `motiv_neu_satz` („Erzeugt dieses Bild neu, auf diesem Rechner. Danach wird die Szene ohne neues Sprechen neu gebaut.“ / „Generates this image again, on this computer. The scene is then rebuilt without speaking again.“)
    - `m_motiv_neu` („Das Bild wird neu erzeugt.“ / „The image is being generated again.“)
    - `mo_offen` („wartet auf die Bilderzeugung“ / „waiting for image generation“), `mo_in_arbeit` („entsteht gerade“ / „being generated“), `mo_fertig` („erzeugt“ / „generated“), `mo_gescheitert` („nicht gelungen: {fehler}“ / „failed: {fehler}“)
  - `motiv_neu_erlaubt(m: dict, auftrag_stand, offen: bool) -> bool`: `offen`, `m["stand"]` in `fertig`/`gescheitert` und `auftrag_stand` in `TON_STAENDE`.
  - `_vorgabe_html(k, s, motive: dict[tuple[int, int], dict] | None = None, aid: str = "")`: Unter jedem Motiv steht der Stand (`mo_*`). Ist `motiv_neu_erlaubt`, folgt der Knopf `motiv_neu` mit `form="wb-motiv-{abschnitt}-{bild}"` und dem Satz `motiv_neu_satz`. Alles per `e(...)`.
  - `_kleine_formulare(..., motiv: set[tuple[int, int]] = frozenset())`: je Paar ein Formular `wb-motiv-{a}-{b}`, `action="{SEITE}/{aid}/motiv/{a}/{b}/neu"`, mit CSRF-Marke und `v` = `video_marke(werk)`.
  - `daten.werk_motiv_neu(mandant: str, aid: str, abschnitt: int, bild: int) -> bool` ruft `werkbank.pult_motiv_neu` (Name der Route aus Task 3).
  - `oberflaeche.werkbank.motiv_neu(request)`: wie `szene_ton_neu` (Marke `v` gegen den frischen Stand mit `video_marke`, dann `daten.werk_motiv_neu`, Umleitung mit Meldung `motiv_neu`; abgelehnt → die Seite mit dem Satz „Das Bild kann gerade nicht neu erzeugt werden.“).
  - Route `/werkbank/{aid}/motiv/{abschnitt}/{bild}/neu` (POST) in `oberflaeche/__init__.py`.
  - Attrappe: `self.motive: dict | None = None`, in `werk` als `**({"motive": self.motive} if self.motive is not None else {})`; `werk_motiv_neu` zeichnet auf.

- [ ] **Step 1: Fehlschlagende Tests** (in `test_oberflaeche_werkbank_reel.py`, `VORGABE` aus Plan B mit Motiv in Abschnitt 2, Bild 1)

```python
def test_reel_motiv_stand_und_bild_neu(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.motive = {"motive": [{"id": MID, "abschnitt": 2, "bild": 1, "stand": "fertig", "fassung": 1,
                            "motiv": "Brot auf dem Tisch", "fehler": None, "erledigt": True}],
                "frist_abgelaufen": False, "vergeben": True}
    t = _seite(c)
    assert "erzeugt" in t and 'form="wb-motiv-2-1"' in t and 'id="wb-motiv-2-1"' in t
    assert "ohne neues Sprechen" in t

def test_bild_neu_nicht_waehrend_es_entsteht(c, a): ...       # stand in_arbeit -> "entsteht gerade", kein Knopf
def test_bild_neu_gescheitert_zeigt_grund_escaped(c, a): ...  # fehler "<b>x" -> "&lt;b&gt;x", Knopf da
def test_bild_neu_post_ruft_den_pult_weg(c, a):
    # POST /werkbank/<aid>/motiv/2/1/neu mit passender Marke -> 303 mit Meldung motiv_neu; a.rufe == [(…, 2, 1)]
def test_bild_neu_alte_marke_ruft_nichts(c, a): ...
def test_ohne_reel_kein_motivknopf(c, a): ...                 # lange Form: HTML wie bisher
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_oberflaeche_werkbank_reel.py … kvc-8`).
- [ ] **Step 3: Seite, Weg und Datenaufruf schreiben** (vorhandene Klassen `meta`, `leise`, kein neues CSS).
- [ ] **Step 4: grün**, mit `test_oberflaeche_werkbank.py`, `test_oberflaeche_werkbank_pruefen.py` und `test_oberflaeche_werkbank_karte.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Bild neu auf der Prüfseite eines Reels` mit den sechs Pfaden.

---

### Task 9: Nachweisprogramm (mit Fakes gebaut und getestet)

**Files:**
- Create: `spaces/marketing/workers/kurzform_nachweis.py`
- Create: `spaces/marketing/workers/tests/test_kurzform_nachweis.py`

**Interfaces:**
- Consumes: `tests.hilfen.wegwerf_pg.wegwerf_postgres`, `scripts.migration_probe.zusammensetzen`, `api.server` (spät importiert), `sync._db`, `bild_worker.MotivApi`, `bild_worker.motiv_durchlauf`, `bild_comfy`, `bild_prompt`, `werkbank_arbeiter.ein_durchlauf`, `WerkbankApi`, `kurzform_probe` (`dienst_lokal`, `SATZ_BEZAHLT`, `SATZ_DIENST`, `SATZ_ADRESSE`, `ton_ausziehen`), `video_stimme`, `video_pruefgroessen.video_pruefen`, `werkbank_ablage`.
- Produces in `kurzform_nachweis.py`:
  - Aufruf: `python -m spaces.marketing.workers.kurzform_nachweis --konzept <datei> --ziel <ordner> [--stimme <name>] [--pg-bin <ordner>] [--speicher-min-gb 6] [--frist-min 180] [--ohne-bild-neu]`. `--pg-bin` hat als Vorgabe `MARKETING_TEST_PG_BIN`.
  - `KETTE: list[Path]`: `unterbau_112`, `unterbau_117`, 096, 098, 099, 100, 101, 102, 106, 112, 115, 116, 117, 118, 119, 120.
  - Sätze, wörtlich:
    - `SATZ_KONZEPT = "Das Konzept ist nicht lesbar oder hat nicht Version 2."`
    - `SATZ_KONZEPT_IM_REPO = "Das Konzept liegt im Repository; der Nachweis liest es nur von außerhalb."`
    - `SATZ_ZIEL_IM_REPO = "Das Ziel liegt im Repository. Abbruch vor dem Start."`
    - `SATZ_SPEICHER = "Zu wenig freier Speicher ({frei:.1f} GB, verlangt {min} GB). Abbruch vor dem Start."`
    - `SATZ_RENDERT = "Auf diesem Rechner läuft gerade ein Render. Abbruch vor dem Start."`
    - `SATZ_BILDER_AUS = "Die Bilderzeugung antwortet nicht; der Nachweis startet sie nicht. Abbruch vor dem Start."`
    - `SATZ_BILDER_BELEGT = "Die Bilderzeugung hat noch Aufträge in ihrer Schlange. Abbruch vor dem Start."`
    - `SATZ_ZEIT = "Der Nachweis ist in {min} Minuten nicht fertig geworden."`
    - `SATZ_NETZ = "Verbindung nach außen verweigert: {ziel}"` (die Ausnahme des Netzwächters)
  - `class NachweisAbbruch(Exception)` (Abbruch vor dem Start; kurzer Satz ohne Pfad und ohne Text des Konzepts).
  - `freier_speicher_gb() -> float` (Windows: `GlobalMemoryStatusEx` über `ctypes`).
  - `rendert_gerade() -> bool` (`tasklist /FO CSV /NH /FI "IMAGENAME eq ffmpeg.exe"`).
  - `bilderzeugung_frei(url: str) -> bool | None`: liest `GET {url}/queue`; `None`, wenn keine Antwort; wahr, wenn beide Listen der Schlange leer sind. Nur lesend.
  - `vorpruefen(konzept: Path, ziel: Path, speicher_min: float, *, speicher=freier_speicher_gb, render=rendert_gerade, bilder=bilderzeugung_frei, stimme_bereit=video_stimme.stimme_bereit) -> dict`: prüft in dieser Reihenfolge Konzept außerhalb des Repos und lesbar mit `version == 2`, Ziel außerhalb des Repos, bezahlte Stimme nicht direkt eingestellt, Sprech-Dienst lokal und bereit, Bilderzeugung antwortet und ist frei, kein Render, Speicher. Der erste Fund wirft `NachweisAbbruch`. Rückgabe: das Konzept.
  - `umgebung(ziel: Path) -> dict[str, str]`: neue Werte für `os.environ`: jeder Schlüssel aus `server._ENV_KEYS` und `MARKETING_BILD_KEY` mit `secrets.token_hex(16)`; `LOCALAPPDATA = ziel/"lokal"`; `MARKETING_BILD_ORDNER` und `MARKETING_MEDIEN_ORDNER = ziel/"ablage"`; `WERKBANK_BILD_WURZELN = ""`; `WERKBANK_STIMME_NUR_LOKAL = "1"`; `BILD_SELBSTPRUEFUNG = "0"`.
  - `nur_lokales_netz() -> Callable[[], None]`: ersetzt `socket.socket.connect` und `socket.create_connection` so, dass nur `127.0.0.1`, `::1` und `localhost` erreichbar sind; sonst `ConnectionRefusedError(SATZ_NETZ.format(ziel=host))`. Rückgabe: eine Funktion, die alles zurückstellt.
  - `psql_weg(w: Wegwerf) -> Callable[[str, str | None, bool], str]`: Ersatz für `_db._run_psql`. Ruft `w.psql -h 127.0.0.1 -p <port> -U postgres -d postgres -tA -f -`, mit `-v ON_ERROR_STOP=1` bei `streng`, SQL über stdin; Fehler → `RuntimeError` wie im Original.
  - `auftrag_anlegen(w: Wegwerf, konzept: dict, stimme: str) -> str`: wie `reel119` aus `test_migration_119.py`, mit Firma `probe` und `eingabe = {"thema": konzept["thema"], "kurzvideo": konzept, "stimme": stimme or "standard"}`; gibt die id.
  - `@dataclass class Lauf: api_url: str; stoppen: threading.Event; sprechen_zaehler: list[int]`.
  - `starten(w: Wegwerf, ziel: Path) -> tuple[Lauf, Callable[[], None]]`: setzt `umgebung`, Netzwächter, `_db._run_psql = psql_weg(w)`, importiert danach `api.server`, startet `uvicorn.Server(Config(server.app, host="127.0.0.1", port=<frei>, log_level="warning"))` in einem Faden und wartet auf `/health`. Rückgabe: Lauf und eine Funktion zum Aufräumen (Server aus, Fäden aus, alles zurückgestellt).
  - `bild_schleife(lauf, comfy=bild_comfy, prompt=bild_prompt, messen=bild_messen, schlafen=time.sleep)`: ruft `motiv_durchlauf` bis `lauf.stoppen`; bei `"leer"` 5 s Pause. Nie `_dienste_bereit`, nie `dienste_starten`.
  - `werkbank_schleife(lauf, sprechen=video_stimme.szene_sprechen, rendern=video_rendern.szene_rendern, fertigstellen=video_zusammen.fertigstellen, marke=…)`: ruft `werkbank_arbeiter.ein_durchlauf` mit `WerkbankApi(lauf.api_url, <Schlüssel>)`, `fragen` und `kontext` als Fakes, die werfen (ein Reel fragt kein Modell), sonst die Vorgaben wie in `werkbank_arbeiter.main()`. `sprechen` ist umwickelt und zählt in `lauf.sprechen_zaehler`. Marke neutral: `{"akzent": "#2f6f4f", "schrift_anzeige": "", "schrift_text": ""}`.
  - `warten_bis(w, aid, bedingung_sql: str, frist_s: float, schlafen=time.sleep) -> None` (fragt alle 10 s; misst dabei den freien Speicher und schreibt beides in `ziel/protokoll.txt`; zu wenig Speicher → Abbruch mit `SATZ_SPEICHER`).
  - `standbilder(video: Path, ablaeufe: list[dict], ziel: Path, lauf=video_rendern._lauf) -> list[Path]`: je Bildschritt ein Standbild 0,4 s nach seinem Beginn (Szenenbeginn + Schrittbeginn) als `ziel/standbilder/NN.jpg`.
  - `nachweis(konzept, ziel, stimme, pg_bin, speicher_min, frist_min, bild_neu: bool) -> dict`: Vorprüfung; Wegwerf-Postgres in `ziel/pg`; `KETTE` einspielen; `starten`; Auftrag anlegen; beide Schleifen in Fäden; warten, bis `video_fassung >= 1`; Video aus `ziel/ablage` nach `ziel/video.mp4`; `ton_ausziehen`; `video_pruefen(ziel/"video.wav", [werkbank_ablage.ton_ordner(aid, nr) …])`; Standbilder; alle Motivbilder nach `ziel/motive/`. Mit `bild_neu`: `video_motiv_neu(aid, <erster Abschnitt mit Motiv>, <Bild>)` direkt in SQL, warten bis `video_fassung >= 2`, Zähler der Sprech-Aufrufe vorher und nachher vergleichen, Prüfung noch einmal als `video-2.mp4` und `pruefung-2.json`. Am Ende in `finally` aufräumen (Fäden, Server, Postgres über den Helfer). Schreibt `ziel/pruefung.json` und `ziel/bericht.txt`.
  - `main(argv=None) -> int`: 0 bestanden, 1 durchgefallen oder gescheitert, 2 Abbruch vor dem Start. Ausgabe nur Sätze und Pfade im Ziel, nie Text des Konzepts.
  - `bericht.txt` nennt: P1 bis P4 je bestanden und schlechtester Wert, Zahl der Motive (erzeugt, Ersatzbild 1), Dauer je Bild und je Szene, Länge gegen `sekunden`, freien Speicher (kleinster Wert), und bei `bild_neu`: „Szene N neu gebaut ohne Sprechen: ja/nein“.

- [ ] **Step 1: Fehlschlagende Tests**

```python
def test_kette_wie_die_tests():
    from spaces.marketing.tests.test_migration_118 import KETTE_BIS_117, M118
    from spaces.marketing.tests.test_migration_119 import M119
    from spaces.marketing.tests.test_migration_120 import M120
    assert [Path(p) for p in kurzform_nachweis.KETTE] == [*KETTE_BIS_117, M118, M119, M120]

@pytest.mark.parametrize("fall, satz", [("speicher", "Zu wenig freier Speicher"), ("render", SATZ_RENDERT),
                                        ("bilder_aus", SATZ_BILDER_AUS), ("bilder_belegt", SATZ_BILDER_BELEGT),
                                        ("konzept_im_repo", SATZ_KONZEPT_IM_REPO), ("ziel_im_repo", SATZ_ZIEL_IM_REPO),
                                        ("version_1", SATZ_KONZEPT), ("bezahlt", SATZ_BEZAHLT)])
def test_vorpruefung_bricht_vor_dem_start_ab(tmp_path, monkeypatch, fall, satz):
    gestartet = []
    monkeypatch.setattr(kurzform_nachweis, "wegwerf_postgres", lambda *a: gestartet.append(a))
    # main([...]) == 2, Ausgabe beginnt mit satz, gestartet == []

def test_umgebung_ohne_env_und_im_ziel(tmp_path):
    u = kurzform_nachweis.umgebung(tmp_path)
    assert all(len(u[k]) == 32 for k in (*server_env_keys(), "MARKETING_BILD_KEY"))
    assert u["LOCALAPPDATA"] == str(tmp_path / "lokal") and u["WERKBANK_STIMME_NUR_LOKAL"] == "1"
    assert u["BILD_SELBSTPRUEFUNG"] == "0" and u["WERKBANK_BILD_WURZELN"] == ""

def test_nur_lokales_netz():
    zurueck = kurzform_nachweis.nur_lokales_netz()
    try:
        with pytest.raises(ConnectionRefusedError, match="192.0.2.1"):
            socket.create_connection(("192.0.2.1", 80), timeout=1)
    finally:
        zurueck()

def test_bild_schleife_startet_nie_dienste(monkeypatch): ...  # bild_worker.dienste_starten / _dienste_bereit werfen; Schleife laeuft

def test_standbilder_zeiten(tmp_path):
    # zwei Ablaeufe (Dauer 10 s, Schritte bei 0 und 4 s; dann 0 s): Aufrufe von lauf mit -ss 0.4, 4.4, 10.4

@pytest.mark.skipif(not os.environ.get("MARKETING_TEST_PG_BIN"), reason="Live nur mit Wegwerf-Postgres")
def test_trockenlauf_ganze_strecke(tmp_path, monkeypatch):
    # echte Wegwerf-DB mit KETTE, echte API im Prozess, Netzwaechter an
    # Fakes: Comfy (gibt ein kleines PNG), sprechen_fake (schreibt satz-01.wav und stimme.wav),
    #        rendern_fake (schreibt clip und ablauf.json), fertigstellen (holt Clips per api.holen, meldet api.fertig
    #        mit einer kleinen Datei), ton_ausziehen und video_pruefen ersetzt, Vorpruefung ersetzt
    # Konzept: KONZEPT_MOTIVE (zwei Motive), bild_neu True, frist_min 5
    # Erwartet: zwei Motivzeilen fertig und erledigt; zwei Bilder unter tmp_path/lokal/.../auftrag;
    #   Szene 1 beginnt mit bildszene "auftrag/m01-0-f1.jpg"; video_fassung 2; Sprech-Zaehler nach Bild neu
    #   unveraendert; nichts unter dem echten LOCALAPPDATA angelegt; bericht.txt nennt "ohne Sprechen: ja"
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`MARKETING_TEST_PG_BIN=… … test_kurzform_nachweis.py … kvc-9`; Expected: `ImportError`).
- [ ] **Step 3: Programm schreiben** (wie oben). Fäden sind Daemon-Fäden und enden über `lauf.stoppen`; die API endet über `server.should_exit = True`.
- [ ] **Step 4: grün** (Run wie Step 2). Läuft der Trockenlauf wegen einer Tabelle, die die Kette nicht hat, ergänzt der Implementierer eine Stummel-Tabelle in einer neuen Datei `spaces/marketing/workers/tests/nachweis_unterbau.sql` (nur für den Nachweis, am Ende von `KETTE`) und nennt sie im Bericht; `test_kette_wie_die_tests` vergleicht dann ohne diese letzte Datei.
- [ ] **Step 5: Commit** `feat(marketing): Nachweisprogramm für Reels aus Motiven auf einer Wegwerf-Datenbank` mit den zwei (oder drei) Pfaden.

---

### Abschluss

- [ ] Alle Dateien dieses Plans zusammen laufen lassen (nicht der Gesamtlauf):
  `MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin" … -m pytest spaces/marketing/tests/test_migration_120.py spaces/marketing/tests/test_migration_120_rueckweg.py spaces/marketing/tests/test_migration_119.py spaces/marketing/tests/test_werkbank_api_motive.py spaces/marketing/tests/test_werkbank_api.py spaces/marketing/workers/tests/test_werkbank_api_client.py spaces/marketing/tests/test_bild_worker_motive.py spaces/marketing/tests/test_bild_worker.py spaces/marketing/claw/tests/test_video_bild.py spaces/marketing/workers/tests/test_werkbank_ablage.py spaces/marketing/workers/tests/test_werkbank_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter_motive.py spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter.py spaces/marketing/workers/tests/test_video_rendern.py spaces/marketing/tests/test_oberflaeche_werkbank_reel.py spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/workers/tests/test_kurzform_nachweis.py -q … kvc-ende`

### Echter Nachweis (nur Controller, nach allen Tasks)

Dieser Schritt ruft die laufende lokale Bilderzeugung und die lokale Stimme. Kein Implementierer führt ihn aus. Er wird nie neben einem anderen schweren Lauf gestartet.

1. **Vorher, von Hand:** Läuft gerade ein Render, eine andere Probe oder eine Bilderzeugung, warten. Freien Speicher ansehen; das Programm verlangt mindestens 6 GB (`--speicher-min-gb`) und misst während des Laufs weiter. Die Bilderzeugung wird nicht gestartet, nicht angehalten und nicht neu gestartet; der Nachweis bricht ab, wenn sie nicht antwortet. Der Nachweis kann Modelle der Bilderzeugung entladen (`comfy.freigeben()` beim Wechsel der Art, wie im Bild-Arbeiter); er hält nichts an.
2. **Eingabe:** das abgenommene Reel als Konzept der Version 2 mit 8 Sätzen und 14 Bildern als Motive, als JSON-Datei **außerhalb** des Repositorys (z. B. `C:/Users/User/AppData/Local/Temp/claude/kvc-nachweis-eingabe/konzept.json`). Der echte Sprechtext wird nie committet; das Programm bricht ab, wenn die Datei im Repository liegt.
3. **Befehl** (Bash, aus dem Arbeitsbaum):
   ```
   MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin" C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m spaces.marketing.workers.kurzform_nachweis --konzept C:/Users/User/AppData/Local/Temp/claude/kvc-nachweis-eingabe/konzept.json --ziel C:/Users/User/AppData/Local/Temp/claude/kvc-nachweis --stimme <lokaler Stimmname>
   ```
   Im Hintergrund starten. Erwartete Dauer: bis `10 + 4 × 14 = 66` Minuten für die Bilder, dazu Sprechen und Render; Frist des Programms 180 Minuten.
4. **Ausgaben im Ziel:** `video.mp4` (erste Fassung), `video.wav`, `pruefung.json`, `video-2.mp4` und `pruefung-2.json` (nach „Bild neu“), `standbilder/NN.jpg`, `motive/` (die 14 erzeugten Bilder), `protokoll.txt`, `bericht.txt`. Die Wegwerf-Datenbank unter `pg/` ist danach gelöscht.
5. **Prüfen:**
   - Rückgabe 0; in beiden `pruefung*.json` sind P1 bis P4 bestanden.
   - `bericht.txt`: 14 Motive erzeugt, keines als Ersatzbild 1; „Szene N neu gebaut ohne Sprechen: ja“; Länge innerhalb eines Viertels von `sekunden`.
   - `video.mp4` neben dem abgenommenen Muster (fünfte Probe-Fassung) öffnen und ansehen: Schnitt am Ton, Untertitel, Bilder natürlich und nicht in Markenfarbe, keine Schrift in den Bildern. Die Standbilder einzeln ansehen.
   - Kleinster freier Speicher im Bericht über 6 GB.
6. **Bericht an den Betreiber:** Ergebnis von P1 bis P4, Pfad des Videos, Auffälliges in den Standbildern. Das Video am Ende öffnen.

Bericht an den Betreiber nach dem Bau:
- Commits.
- Ob die Live-Tests der Migration und der Trockenlauf liefen.
- Offene Punkte: Die Dateien unter `_motive/<aid>/` am Server werden nicht weggeräumt, auch nicht beim Löschen einer Marke. Die Ordner `ton` und `auftrag` am Rechner der Werkbank gehen erst nach 14 Tagen.
- Ausroll-Reihenfolge für später: Datenbank (119, dann 120), API, Werkbank-Arbeiter, Bild-Arbeiter. Jedes davon braucht ein eigenes Ja.
