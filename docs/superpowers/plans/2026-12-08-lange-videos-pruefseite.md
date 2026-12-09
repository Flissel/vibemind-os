# Lange Videos: Vorschau und Prüfseite – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die langen Videos der Marketing-Oberfläche bekommen eine Übersicht mit Vorschau je Karte und eine einzige Prüfseite je Video (Player, mitlaufender Sprechtext, sammeln und einmal abgeben, Text selbst ändern).

**Architecture:** Serverseitiges HTML wie bisher (FastAPI, `spaces/marketing/api/oberflaeche/`). Die Prüfseite ist ein neues Modul `werkbank_pruefen.py` neben `werkbank.py`; ein Formular über alle Szenen wird von einem Abgabe-Weg in einzelne Aufrufe der vorhandenen Datenwege zerlegt. Ein kleines statisches Skript liest nur `data-`-Angaben aus dem HTML. Der eigene Text ist der einzige neue schreibende Weg (SQL-Funktion in Migration 106, eine Pult-Route).

**Tech Stack:** Python 3, FastAPI, Postgres (plpgsql), pytest mit Attrappen, Vanilla-JavaScript ohne Abrufe, Playwright (Chromium) für den Skripttest.

**Spec:** `docs/superpowers/specs/2026-12-08-lange-videos-pruefseite-design.md` (zuerst lesen).

## Global Constraints

- Arbeitsort: Worktree `C:\Users\User\ClaudeWork\wt-mk-lange-videos`, Zweig `cc/mk-lange-videos`. Nichts außerhalb anfassen, nie `git stash`, `reset`, Zweigwechsel, `commit -a`. Dateien einzeln stagen, vor dem Commit `git diff --cached --name-only`. Git über PowerShell.
- Tests: `C:\Users\User\Desktop\Vibemind_V1\.venv\Scripts\python.exe -m pytest <pfad> -q -p no:cacheprovider --basetemp C:\Users\User\AppData\Local\Temp\pytest-mk-lv` aus dem Worktree-Root. Nie `--env-file`, nie gegen echte Dienste oder die echte Datenbank. `127.0.0.1` statt `localhost`.
- Öffentliches Repo: keine echten Namen, Firmen, Marken, Adressen, Rechnernamen, Schlüssel. Tests nur mit erfundenen Daten (vorhandene Erfindungen: Firma `alpha`, „Sauerteig“).
- Geteilte Dateien (`oberflaeche/__init__.py`, `huelle.py`, `daten.py`, `medien.py`, `api/werkbank.py`, `tests/test_oberflaeche_werkbank.py`, `tests/test_werkbank_api.py`): nur anfügen oder die genannte Stelle ändern, nichts umsortieren, nichts umformatieren. Drei Geschwister-Sitzungen ändern Nachbarstellen.
- Jeder sichtbare Text in Deutsch und Englisch im `TEXTE`-Wörterbuch des Moduls; einfache Sprache (Ladeninhaber). Alles, was aus Daten kommt, mit `huelle.e` maskieren.
- Kosten-Schalter: Abgeben, eigener Text, Nochmal, Öffnen, Neu schreiben nur mit `bestellen.an()`. Wünsche speichern und Lesen immer. Kein Test und kein Lauf legt den Schalter in der echten Umgebung um.
- Inhaltsrichtlinie: keine Inline-Skripte, keine `style=`-Attribute, keine `on…=`-Attribute im HTML. Das Skript enthält weder `fetch`, `XMLHttpRequest`, `WebSocket`, `sendBeacon`, `EventSource` noch `import(`.
- Kein `print`/`console.log` im Code. Bestehenden Stil der Dateien übernehmen (Zeilenlänge bis 120, deutsche Bezeichner, ASCII in Kommentaren).
- Commits: Conventional Commits auf Deutsch wie im Verlauf, letzte Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. Kein Push, kein Merge durch Unteragenten.

## Review Focus

1. Die Seite ist alt: eine Szene wurde inzwischen anderswo entschieden. Erwartet: der Rest wird abgegeben, Wunsch und eigener Text der betroffenen Szene stehen zum Kopieren da. (Task 3)
2. Der Browser schickt Textfelder mit `\r\n` und Leerraum am Ende. Erwartet: ein unveränderter Sprechtext gilt nicht als „selbst geändert“. (Task 3)
3. Großes Formular (15 Szenen, je 4000 Zeichen Text und 2000 Zeichen Wunsch, Umlaute). Erwartet: wird angenommen; über der Grenze eine klare Ablehnung, kein stilles Leeren. (Task 3)
4. Clipname ungültig oder Szene ohne Clip mitten in der Folge. Erwartet: kein kaputter Player, die Szene wird übersprungen und als „noch kein Clip“ gezeigt. (Task 2, Task 4)
5. Signierte Adresse abgelaufen (Seite länger als zwei Stunden offen) oder Datei fehlt. Erwartet: ein Satz „Seite neu laden“, kein stummes Stehenbleiben. (Task 4)

## File Structure

| Datei | Aufgabe |
| --- | --- |
| `spaces/marketing/db/106_video_text_selbst.sql` (neu) | Spalte `text_selbst_fassung`, Funktion `video_szene_text_selbst` |
| `spaces/marketing/db/verify_106.sql` (neu) | Proben der Migration (wie `verify_102.sql`) |
| `spaces/marketing/api/werkbank.py` | + Route eigener Text, + `kennungen` im Werk, + `vorschau_clip`/`gliederung_stand` in der Liste |
| `spaces/marketing/api/oberflaeche/daten.py` | + `werk_text_selbst` |
| `spaces/marketing/api/oberflaeche/werkbank_pruefen.py` (neu) | Prüfseite, Abgabe, Wünsche speichern, Auslieferung des Skripts |
| `spaces/marketing/api/oberflaeche/werkbank_pruefen.js` (neu) | Mitlaufen, Springen, Clipfolge, Zählung, Vorschau der Karten |
| `spaces/marketing/api/oberflaeche/werkbank.py` | Übersicht mit Vorschau; alte Übersichts- und Szenenseite entfallen |
| `spaces/marketing/api/oberflaeche/__init__.py` | Routen |
| `spaces/marketing/api/oberflaeche/huelle.py` | `Kontext.skript_still`, CSP-Zweig, CSS-Block |
| `spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py` (neu) | Tests Prüfseite und Abgabe |
| `spaces/marketing/tests/werkbank_probelauf.py` (neu) | Lokaler Lauf mit erfundenen Daten und Testclips |
| `spaces/marketing/tests/test_werkbank_pruefen_browser.py` (neu) | Skripttest mit Chromium (`browser`-Marke) |

---

### Task 1: Migration 106 und API für den eigenen Text

**Files:**
- Create: `spaces/marketing/db/106_video_text_selbst.sql`, `spaces/marketing/db/verify_106.sql`
- Modify: `spaces/marketing/api/werkbank.py` (`pult_liste` ~Z. 913, `pult_werk` ~Z. 976, neue Route nach `pult_oeffnen`)
- Test: `spaces/marketing/tests/test_werkbank_api.py` (anfügen)

**Interfaces:**
- Produces (SQL): `marketing.video_szene_text_selbst(p_szene uuid, p_text text, p_fassung int) RETURNS boolean`; Spalte `marketing.video_szenen.text_selbst_fassung int` (erscheint über `to_jsonb(s)` von selbst in jeder Szene des Werks).
- Produces (API): `POST /api/pult/werkbank/{aid}/szene/{nr}/text`, Körper `{mandant, von, text, fassung}`, Antwort `{"ok": true}` oder 409 `"Der Text kann gerade nicht geändert werden"`; Python-Name `pult_text_selbst(aid: str, nr: int, payload: dict, x_pult_key)`.
- Produces (API): `pult_werk` liefert zusätzlich `"kennungen": {"<nr>": "<kennung>"}` (je Szene der jüngste lebende Vorschlag, Stand `wartend` oder `offen`); `pult_liste` liefert je Zeile zusätzlich `vorschau_clip` (Clipdatei der Szene mit der kleinsten Nummer, die eine hat und in `clip_wartet` oder `fertig` steht, sonst NULL) und `gliederung_stand`.

- [ ] **Step 1: Vorbilder lesen.** `db/099_video_werkbank.sql` (Tabellen Z. 10–95, `video_entscheiden` Z. 339–433, `video_szene_oeffnen` Z. 586–614, Rechte am Dateiende), `db/102_video_hf_clips.sql` (`_video_hf_aktuell`, Kopf und Ende der Datei für Form, Transaktion und Rechte), `db/verify_102.sql` (Aufbau der Proben, fasst nur eigene Probezeilen an).

- [ ] **Step 2: Migration schreiben** (`106_video_text_selbst.sql`, Form wie 102: `BEGIN; … COMMIT;`, idempotent mit `ADD COLUMN IF NOT EXISTS` und `CREATE OR REPLACE`).
  - `ALTER TABLE marketing.video_szenen ADD COLUMN IF NOT EXISTS text_selbst_fassung int;`
  - `video_szene_text_selbst`: Zeile `FOR UPDATE` sperren. `false` ohne Änderung, wenn: Szene unbekannt; `btrim(p_text)` leer oder länger als 4000 Zeichen; `p_fassung IS DISTINCT FROM fassung`; Stand nicht in (`text_wartet`, `text_ok`, `clip_wartet`, `fertig`); Auftragsstand (aus `auftrag.auftraege`, `art = 'video'`) nicht in (`werkbank`, `erzeugt`, `wartet_freigabe`).
  - Sonst: `sprechtext = btrim(p_text)`, `fassung = fassung + 1`, `text_selbst_fassung = fassung + 1`, `stand = 'text_ok'`, `variante = variante + 1`, `clip_datei`, `dauer_s`, `fehler`, `aufgegeben`, `wunsch`, `rueckgabe_von`, `vergeben_bis` auf NULL, `geaendert = now()`. `bild`, `bildart`, `quellen`, `belege`, `wuensche` bleiben.
  - Lebende Vorschläge der Szene schließen: `offen` → `zurueckziehen`, `wartend` → `erledigt`, `entschieden_am = now()`.
  - War der alte Stand `fertig`: `video_werke.video_veraltet = true, video_fehler = NULL`; steht der Auftrag nicht in `werkbank`, über `auftrag.stand_setzen(auftrag, alter_stand, 'werkbank')` zurücksetzen und bei `false` eine Ausnahme werfen (genau wie `video_szene_oeffnen`).
  - `PERFORM marketing._video_zaehlen(auftrag)`; `RETURN true`. Rechte und Besitzer wie bei `video_szene_oeffnen`.

- [ ] **Step 3: `verify_106.sql` schreiben** (Stil von `verify_102.sql`, eigene Probezeilen, `RAISE EXCEPTION '106.n: …'`). Proben: (1) aus `text_wartet`: `true`, Stand `text_ok`, Fassung +1, `text_selbst_fassung` = neue Fassung, Vorschlag `wartend` → `erledigt`, `offen` → `zurueckziehen`; (2) aus `clip_wartet`: Variante +1, `clip_datei` NULL; (3) aus `fertig` bei Auftrag `erzeugt`: `video_veraltet`, Auftrag wieder `werkbank`; (4) `false` und unverändert bei `geplant`, `wird_erzeugt`, falscher Fassung, leerem Text, 4001 Zeichen, Auftrag `fertig`; (5) nach `video_szene_text_setzen` (Agent schreibt neu) gilt `text_selbst_fassung <> fassung`; (6) `_video_werk_json` enthält `text_selbst_fassung` in der Szene.
  Die Probe wird in diesem Task NICHT gegen eine Datenbank ausgeführt (das macht die Hauptsitzung in einer Wegwerf-Datenbank). Syntax sorgfältig gegen 099/102 abgleichen.

- [ ] **Step 4: Fehlschlagende API-Tests anfügen** (`test_werkbank_api.py`, Muster der Nachbartests für `pult_oeffnen`: `db.antworten`, `P`-Kopf, erfundene Werte):

```python
def test_pult_text_selbst_ruft_die_funktion(db, c):
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": True}]]
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P,
               json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": " Neuer Wortlaut. ", "fassung": 3})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert "marketing.video_szene_text_selbst(" in db.sql[-1] and "'Neuer Wortlaut.'" in db.sql[-1] and ", 3)" in db.sql[-1]

def test_pult_text_selbst_abgelehnt_409(db, c):
    db.antworten = [[KOPF_OK], [{"id": SID}], [{"ok": False}]]
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P,
               json={"mandant": KOPF_OK["mandant"], "von": "seite", "text": "x", "fassung": 3})
    assert r.status_code == 409

@pytest.mark.parametrize("koerper", [{"text": "", "fassung": 1}, {"text": "x" * 4001, "fassung": 1},
                                     {"text": "x", "fassung": "1"}, {"text": "x"}, {"text": 5, "fassung": 1}])
def test_pult_text_selbst_eingaben_422(db, c, koerper):
    r = c.post(f"{PW}/{AID}/szene/1/text", headers=P, json={"mandant": KOPF_OK["mandant"], "von": "seite", **koerper})
    assert r.status_code == 422 and not db.sql      # vor jedem Datenbankzugriff abgelehnt

def test_pult_text_selbst_fremde_firma_404_und_ohne_schluessel_401(db, c): ...
def test_pult_werk_liefert_kennungen(db, c): ...        # Antwort enthaelt "kennungen": {"1": KENNUNG}
def test_pult_liste_liefert_vorschau_und_gliederung(db, c): ...   # SQL nennt vorschau_clip und gliederung_stand, bleibt ein SELECT
```
  (Wie `FalscheDB` SQL und Antworten führt, steht in `tests/test_pult_api.py`; die Feldnamen dort verwenden, falls sie nicht `db.sql` heißen. Die drei `...`-Tests nach demselben Muster ausschreiben.)

- [ ] **Step 5: Rot prüfen.** `pytest spaces/marketing/tests/test_werkbank_api.py -q` → die neuen Tests scheitern (404/KeyError).

- [ ] **Step 6: API umsetzen.** `pult_text_selbst`: `_schluessel`, `_uuid_oder_404`, `mandant = _kopf(payload)`, `text = _text(payload.get("text"), "text", SPRECHTEXT_MAX)`, `fassung = _ganz(payload.get("fassung"), "fassung", 0, 100000)` – alle Formprüfungen VOR dem ersten Datenbankzugriff –, dann `_pult_werk`, `_szene_id`, `_schreiben(lambda: f"SELECT marketing.video_szene_text_selbst({lit(sid)}::uuid, {lit(text)}, {int(fassung)}) AS ok")`. `pult_werk`: zweite Unterabfrage `kennungen` (`jsonb_object_agg(nr::text, kennung)` über `DISTINCT ON (s.nr) … ORDER BY s.nr, v.angelegt DESC`, leer `{}`). `pult_liste`: zwei korrelierte Unterabfragen; die vorhandenen Testzeichenketten (`mandant = 'alpha'`, `an = 'marketing'`, `art = 'video'`, `LIMIT n`) bleiben wörtlich im SQL.

- [ ] **Step 7: Grün prüfen.** `pytest spaces/marketing/tests/test_werkbank_api.py spaces/marketing/tests/test_oberflaeche_werkbank.py -q` → alles grün.

- [ ] **Step 8: Commit.** `feat(werkbank): Sprechtext selbst aendern (Migration 106, Pult-Route), Kennungen und Vorschau fuer die Oberflaeche`

---

### Task 2: Prüfseite (lesen)

**Files:**
- Create: `spaces/marketing/api/oberflaeche/werkbank_pruefen.py`, `spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py`
- Modify: `spaces/marketing/api/oberflaeche/werkbank.py` (`werk_bauen`, `szene_bauen` und nur von ihnen gebrauchte Formularhelfer entfernen; Helfer, die die neue Seite braucht, bleiben), `oberflaeche/__init__.py` (Routen Z. 89–91, `MODULE_MIT_TEXTEN`), `huelle.py` (`Kontext.skript_still: bool = False`; in `seite`: `elif k.skript_still: csp += "; script-src 'self'"`; CSS-Block am Ende von `STIL`), `tests/test_oberflaeche_werkbank.py` (Tests der alten Übersichts- und Szenenseite durch Umleitungstest ersetzen)

**Interfaces:**
- Consumes: `daten.werk(firma, aid)` → `{werk, stand, werkbank, gliederung_kennung, kennungen}`; `daten.werke(firma)`; Helfer aus `werkbank.py` (`_kurz`, `_liste`, `_ganz`, `_quelle_text`, `_minuten`, `_stand_chip`, `_schritte_html`, `_aussagen`, `gliederung_html`, `_aid`, `_csrf`, `_CLIP`, `_KENNUNG`, `STAENDE`, `WARTET`, `MIT_CLIP`, `SEITE`, `TEXTE`); `medien.adresse(firma, name)`.
- Produces: `werkbank_pruefen.seite_bauen(k: Kontext) -> tuple[str, str]`; `werkbank_pruefen.zeitplan(szenen: list[dict], uebergaenge: list) -> dict[int, float]` (Startsekunde je Szenennummer im zusammengefügten Video: Summe der `dauer_s` aller früheren Szenen plus `dauer_s` jedes Übergangs mit `nach_nr <=` dieser Nummer; Szenen ohne Länge zählen 0); `werkbank_pruefen.modus(werk: dict, zeile: dict | None) -> str` (`"video"`, wenn `alle_fertig is True`, `video_veraltet is not True` und `zeile["datei"]` ein gültiger Name ist; sonst `"clips"`, wenn mindestens eine Szene in `MIT_CLIP` einen gültigen `clip_datei` hat; sonst `"leer"`); `werkbank_pruefen.bedienung(szene: dict, kennung: str | None) -> str` (`"urteil"` | `"oeffnen"` | `"neu"` | `""`); `werkbank_pruefen.selbst_erlaubt(szene: dict) -> bool` (Stand in `text_wartet`, `text_ok`, `clip_wartet`, `fertig`, Sprechtext nicht leer); `werkbank_pruefen.TEXTE`.
- Produces (HTML-Vertrag für Task 3, 4):
  - Wurzel `<div class="werkbank pruefen" data-modus="video|clips|leer" data-aid="{aid}">`.
  - Leiste `<ol class="ablauf">` mit vier `<li class="fertig|wartet|laeuft|spaeter">`.
  - Player `<video id="wb-player" controls playsinline preload="metadata" src="…">` (Modus `video`: das Video; `clips`: der erste vorhandene Clip; `leer`: kein `<video>`, stattdessen `<div class="platzhalter">` mit Grund). Darunter `<div class="spur">` mit je Szene `<span data-nr="{nr}" data-dauer="{sek}">` (Klasse `ohne`, wenn die Szene im Player nicht vorkommt) und `<p class="lauf" data-lauf hidden>` (Text „Szene {nr} von {n}“, vom Skript gefüllt: Vorlage in `data-vorlage`), `<p class="fehler" data-abspielfehler hidden>` (Satz „Das Video lässt sich gerade nicht abspielen. Bitte die Seite neu laden.“).
  - Formular `<form id="wb-abgabe" method="post" action="/oberflaeche/werkbank/{aid}/abgabe">` mit CSRF; darin Gliederung `<details class="gliederung" id="gliederung">` und `<ol class="szenen">`.
  - Szene `<li class="szene" id="szene-{nr}" data-nr="{nr}" data-start="{sek|leer}" data-dauer="{sek|leer}" data-src="{signierte Adresse|leer}">`; Kopf als `<button type="button" class="sprung" data-nr="{nr}">Szene {nr} · {kurz}</button>` plus Stand-Chip; Sprechtext `<p class="lesetext">`; ohne Clip im Modus `clips`/`video` der Hinweis „noch kein Clip“; mit Clip ein Verweis `<a class="clip-verweis" href="{data-src}">` (Rückfall ohne Skript); `<details class="mehr">` mit Aussagen und Quellen, Bildidee, Belegen, früheren Wünschen.
  - Felder: `u-{nr}` als Radios (`passt`, `nochmal`, `offen`; Vorgabe `offen`; bei `oeffnen` und `neu` nur `nochmal` und `offen`), `w-{nr}` Textfeld `maxlength="2000"` vorbelegt mit `szene["wunsch"]`, `f-{nr}` verstecktes Feld mit `szene["fassung"]`, `t-{nr}` Textfeld `maxlength="4000"` mit dem jetzigen Sprechtext in `<details class="selbst">` (nur bei `selbst_erlaubt`). Gliederung: `u-g`, `w-g` (nur wenn `gliederung_stand == "text_wartet"` und Kennung da; bei aufgegebener Gliederung nur `nochmal`/`offen`).
  - Vermerk `<span class="chip warn">selbst geändert</span>` und Satz „Aussagen nicht neu gegen die Quellen geprüft.“, wenn `text_selbst_fassung` eine ganze Zahl und gleich `fassung` ist.
  - Fehler beim Erzeugen: `<button type="submit" form="wb-nochmal-{nr}">Nochmal versuchen</button>`; die Formulare `<form id="wb-nochmal-{nr}" method="post" action="/oberflaeche/werkbank/{aid}/szene/{nr}/nochmal">` stehen NACH dem großen Formular (keine verschachtelten Formulare). „Video neu zusammenfügen“ ebenso über `form="wb-neu-bauen"`.
  - Fuß `<div class="abgabe-fuss">`: Zählung `<p class="zaehlung">` mit `<span data-zahl="passt">0</span>`, `data-zahl="nochmal"`, `data-zahl="selbst"`, `data-zahl="offen"` (serverseitig mit den Anfangswerten), Knöpfe `<button type="submit" name="weg" value="abgabe">Abgeben</button>` (`disabled`, wenn der Schalter aus ist, plus Satz `werkbank.TEXTE["aus"]`) und `<button type="submit" formaction="/oberflaeche/werkbank/{aid}/wuensche" class="leise">Wünsche speichern</button>`.
  - Fertiges Video: Kopierfelder Titel, Beschreibung, Zeitmarken wie bisher (`werkbank._video_html` ohne den Player wiederverwenden oder dorthin umbauen).
  - Hinweis auf Übergänge: wenn `d["werkbank"]["hf_wartet"]` > 0, Satz „{n} Übergänge warten in Sales auf deine Freigabe.“
  - Am Ende `<script src="/oberflaeche/werkbank/pruefen.js" defer></script>`; `k.skript_still = True`.
- `GET /oberflaeche/werkbank/{aid}/szene/{nr}` → 303 auf `/oberflaeche/werkbank/{aid}#szene-{nr}` (Zugang prüfen wie `_zur_newsletter_seite`; ungültige `aid`/`nr` → 422 wie bisher über `huelle.abgelehnt`).

**Leiste, Regeln** (`schritte(werk, szenen, m) -> list[tuple[str, str, int]]`, Schlüssel `gliederung`, `texte`, `clips`, `video`; Zustand in dieser Rangfolge):
- `gliederung`: `wartet` (1) bei `gliederung_stand == "text_wartet"`; `fertig`, wenn Szenen existieren oder `gliederung_stand == "text_ok"`; sonst `laeuft`.
- `texte`: `wartet` (Anzahl `text_wartet`) wenn > 0; `spaeter` ohne Szenen; `laeuft`, wenn eine Szene `geplant` ist; sonst `fertig`.
- `clips`: `wartet` (Anzahl `clip_wartet`) wenn > 0; `fertig`, wenn alle `fertig`; `laeuft`, wenn eine Szene `text_ok` oder `wird_erzeugt` ist; sonst `spaeter`.
- `video`: `fertig` bei Modus `video`; `laeuft`, wenn `alle_fertig is True`; sonst `spaeter`.
- Satz darunter: der erste Schritt mit `wartet` („Als Nächstes wartet auf dich: …“), sonst der erste mit `laeuft` („Gerade in Arbeit: …“), sonst „Alles fertig.“

- [ ] **Step 1: Tests schreiben** (`test_oberflaeche_werkbank_pruefen.py`; Fixtures `a`, `an`, `c`, `_get`, `_post`, `Attrappe`, Konstanten aus `test_oberflaeche_werkbank.py` importieren; die Attrappe dort um `kennungen` in der Antwort von `werk` erweitern: `{"werk": …, "gliederung_kennung": …, "kennungen": self.kennungen}` mit Vorgabe `{"1": KENNUNG}`). Mindestens:

```python
def test_seite_zeigt_player_liste_und_formular(c, a):
    t = _get(c, f"/oberflaeche/werkbank/{AID}").text
    assert 'data-modus="clips"' in t and 'id="wb-player"' in t and 'id="wb-abgabe"' in t
    assert 'id="szene-1"' in t and 'data-src="/oberflaeche/medien/wb-aaaaaaaa-s01-f1.mp4?' in t
    assert 'name="u-1" value="passt"' in t and 'name="w-1"' in t and "noch kein Clip" in t

def test_zeitplan_mit_uebergang():
    szenen = [{"nr": 1, "dauer_s": 30}, {"nr": 2, "dauer_s": 20.5}, {"nr": 3, "dauer_s": None}, {"nr": 4, "dauer_s": 10}]
    assert werkbank_pruefen.zeitplan(szenen, [{"nach_nr": 2, "dauer_s": 2.0}]) == {1: 0.0, 2: 32.0, 3: 52.5, 4: 52.5}

def test_modus_video_clips_leer(): ...                 # alle drei Faelle, veraltetes Video -> clips
def test_fertiges_video_startzeiten_und_kopierfelder(c, a): ...   # data-modus="video", data-start je Szene, Titel/Zeitmarken
def test_ohne_clip_platzhalter_mit_grund(c, a): ...     # alle Szenen text_wartet -> kein <video>, Satz zum Grund
def test_ungueltiger_clipname_wird_uebersprungen(c, a): ...   # clip_datei "../x.mp4" -> data-src="" und Klasse ohne
def test_leiste_je_stand(): ...                         # schritte() fuer: Gliederung wartet / Texte warten / Clips laufen / fertig
def test_bedienung_je_stand(): ...                      # urteil / oeffnen / neu / leer; selbst_erlaubt
def test_vermerk_selbst_geaendert(c, a): ...            # text_selbst_fassung == fassung -> Chip; ungleich -> kein Chip
def test_schalter_aus_abgeben_gesperrt_wuensche_frei(c, a): ...
def test_gliederung_als_erster_abschnitt(c, a): ...     # name="u-g", offen bei text_wartet
def test_alles_maskiert(c, a): ...                      # kurz/sprechtext/wunsch mit <b> und " -> &lt;b&gt;, kein rohes HTML
def test_csp_skript_ohne_abrufe(c, a):
    kopf = _get(c, f"/oberflaeche/werkbank/{AID}").headers["content-security-policy"]
    assert "script-src 'self'" in kopf and "connect-src" not in kopf
def test_keine_inline_stile_oder_skripte(c, a): ...     # ' style="' und '<script>' und ' on' + 'click=' kommen nicht vor
def test_szenenseite_leitet_um(c, a):
    r = c.get(f"/oberflaeche/werkbank/{AID}/szene/3", headers={**H, **C}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}#szene-3"
def test_englisch(c, a): ...                            # Cookie sprache=en: englische Knoepfe und Leiste
```

- [ ] **Step 2: Rot prüfen.** `pytest spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py -q` → ImportError/Fehlschläge.
- [ ] **Step 3: Umsetzen** (`werkbank_pruefen.py`, Routen, `huelle`-Ergänzungen, CSS-Block `/* --- Lange Videos: Pruefseite (08.12.) --- */`: zweispaltig ab 900 px Breite, Player klebt oben (`position: sticky`), laufende Szene `.szene.laeuft` hervorgehoben, Leiste und Spur als Flex-Zeilen; nur Klassen unter `.pruefen` und `.werkbank .vorschau`). Alte Tests in `test_oberflaeche_werkbank.py`, die die entfernte Übersichts- oder Szenenseite prüfen, löschen oder auf die neue Seite umziehen; POST-Tests bleiben, ihre Umleitungsziele `…/szene/{nr}?m=…` werden zu `…/{aid}?m=…#szene-{nr}` (`werkbank.seite_url` entsprechend ändern).
- [ ] **Step 4: Grün prüfen.** `pytest spaces/marketing/tests/test_oberflaeche_werkbank.py spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/tests/test_oberflaeche.py -q` (Sprach- und Menütests der Oberfläche laufen mit).
- [ ] **Step 5: Commit.** `feat(marketing): eine Pruefseite je langem Video (Player, Szenenliste, Leiste)`

---

### Task 3: Abgeben und Wünsche speichern

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/werkbank_pruefen.py`, `oberflaeche/daten.py` (anfügen nach `werk_neu_bauen`), `oberflaeche/__init__.py` (zwei POST-Routen)
- Test: `spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py`

**Interfaces:**
- Consumes: Feldnamen aus Task 2; `daten.werk_urteil`, `werk_wunsch`, `werk_szene_oeffnen`, `werk_neu_schreiben`; API-Route aus Task 1.
- Produces: `daten.werk_text_selbst(mandant: str, aid: str, nr: int, text: str, fassung: int) -> bool` (ruft `werkbank.pult_text_selbst`, `payload={"mandant", "von": VON, "text", "fassung"}`); `werkbank_pruefen.abgabe(request) -> Response` (`POST /oberflaeche/werkbank/{aid}/abgabe`); `werkbank_pruefen.wuensche(request) -> Response` (`POST …/wuensche`); `werkbank_pruefen.FORM_GRENZE = 512 * 1024`; `werkbank_pruefen.gleich(a: str, b: str) -> bool` (Vergleich nach `\r\n`→`\n` und `strip()` je Zeilenende und am Ganzen).

**Regeln:**
1. Anfang wie `werkbank._anfang` (Zugang, CSRF, Firma, `aid`), aber mit `FORM_GRENZE`; ist der Körper größer, 422 mit dem Satz „Die Eingabe ist zu groß. Bitte kürzen.“ (vor der CSRF-Prüfung feststellen: `huelle._formular` leert zu große Formulare still). `abgabe` verlangt `bestellen.an()` (sonst 422 mit `werkbank.TEXTE["aus"]`, nichts wird gerufen); `wuensche` nicht.
2. Frisch lesen: `daten.werk(firma, aid)`; daraus je Szene Stand, Fassung, Sprechtext, Kennung (`kennungen`), Gliederung.
3. Alles prüfen, bevor irgendetwas gerufen wird (sonst 422, kein Aufruf): `u-*` nur erlaubte Werte; `w-*` höchstens 2000 Zeichen; `t-*` höchstens 4000 Zeichen; `f-*` nur Ziffern; Bedienung `neu` mit `nochmal` braucht einen Wunsch.
4. Je Szene aufsteigend genau eine Handlung: (a) `t-{nr}` vorhanden, `selbst_erlaubt` und `not gleich(t, sprechtext)` → `werk_text_selbst(firma, aid, nr, t, f)`; (b) sonst `u == "passt"` und Bedienung `urteil` → `werk_urteil(firma, kennung, "passt", w)`; (c) `u == "nochmal"`: `urteil` → `werk_urteil(…, "nochmal", w)`, `oeffnen` → `werk_szene_oeffnen(firma, aid, nr, w)`, `neu` → `werk_neu_schreiben(firma, aid, nr, w)`; (d) `u == "offen"` mit nicht leerem `w`, Bedienung `urteil` und `w` anders als der gespeicherte Wunsch → `werk_wunsch(firma, kennung, w)`. Gliederung (`u-g`, `w-g`) zuerst, nach denselben Regeln mit `gliederung_kennung` bzw. `werk_neu_schreiben(firma, aid, None, w)`.
5. Passt `f-{nr}` nicht zur frischen Fassung oder passt die Handlung nicht mehr zur frischen Bedienung, zählt die Szene als abgelehnt, ohne Aufruf. Ein Aufruf mit `False` oder `DatenFehler("abgelehnt")` zählt als abgelehnt; die übrigen Szenen laufen weiter. Ein anderer `DatenFehler` beendet die Schleife; die restlichen Szenen zählen als nicht gesendet.
6. Ergebnis: nichts abgelehnt → 303 auf `/oberflaeche/werkbank/{aid}?m=abgabe&n={anzahl}` (bei `wuensche`: `m=wuensche&n=…`); die Seite zeigt „{n} abgegeben.“ bzw. „{n} Wünsche gespeichert.“ (`n` nur Ziffern, höchstens 3 Stellen). Sonst eine Seite mit Status 409 (bei Abbruch 503): Zahl der abgegebenen, je abgelehnter oder nicht gesendeter Szene Nummer, Wunsch und eigener Text in `<textarea readonly>` zum Kopieren, Verweis „Seite neu laden“. `wuensche` führt nur Regel 4d aus.

- [ ] **Step 1: Tests schreiben** (anfügen; `an`-Fixture = Schalter an):

```python
def test_abgabe_schickt_je_szene_eine_handlung(c, an):
    an.werk["szenen"] = [
        {"nr": 1, "stand": "clip_wartet", "fassung": 2, "sprechtext": "Alt eins.", "clip_datei": CLIP},
        {"nr": 2, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt zwei."},
        {"nr": 3, "stand": "fertig", "fassung": 4, "sprechtext": "Alt drei."},
        {"nr": 4, "stand": "text_wartet", "fassung": 1, "sprechtext": "Alt vier."}]
    an.kennungen = {"1": KENNUNG, "2": "wb-bbbbbbbbbb", "4": "wb-dddddddddd"}
    r = _post(c, f"/oberflaeche/werkbank/{AID}/abgabe", {
        "u-1": "passt", "w-1": "", "f-1": "2", "t-1": "Alt eins.\r\n",
        "u-2": "nochmal", "w-2": "kürzer", "f-2": "1", "t-2": "Alt zwei.",
        "u-3": "offen", "w-3": "", "f-3": "4", "t-3": "Neu drei.",
        "u-4": "offen", "w-4": "später ansehen", "f-4": "1", "t-4": "Alt vier."})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=abgabe&n=4"
    assert an.von("werk_urteil") == [("alpha", KENNUNG, "passt", ""), ("alpha", "wb-bbbbbbbbbb", "nochmal", "kürzer")]
    assert an.von("werk_text_selbst") == [("alpha", AID, 3, "Neu drei.", 4)]
    assert an.von("werk_wunsch") == [("alpha", "wb-dddddddddd", "später ansehen")]

def test_abgabe_schalter_aus_422_nichts_gerufen(c, a): ...
def test_abgabe_eine_abgelehnt_rest_geht_wunsch_bleibt_lesbar(c, an): ...   # 409, Wunsch und Text der Szene in der Antwort
def test_abgabe_alte_fassung_zaehlt_als_abgelehnt_ohne_aufruf(c, an): ...
def test_abgabe_ungueltig_422_nichts_gerufen(c, an): ...   # u-1=egal / w zu lang / t zu lang / f-1=x / neu ohne Wunsch
def test_abgabe_verbindung_weg_bricht_ab_503(c, an): ...
def test_abgabe_gliederung_zuerst(c, an): ...
def test_abgabe_fertige_szene_nochmal_oeffnet(c, an): ...
def test_abgabe_aufgegebene_szene_neu_schreiben(c, an): ...
def test_abgabe_grosses_formular_15_szenen(c, an): ...     # je 4000 x "ä" Text und 2000 Zeichen Wunsch -> 303
def test_abgabe_zu_gross_klare_ablehnung(c, an): ...       # > 512 KiB -> 422 mit Satz, nichts gerufen
def test_abgabe_ohne_csrf_403_ohne_schluessel_401(c, an): ...
def test_wuensche_speichert_nur_wuensche_auch_bei_schalter_aus(c, a): ...
def test_gleich_ignoriert_zeilenenden_und_rand(): ...
def test_daten_werk_text_selbst_ruft_die_pult_route(monkeypatch): ...
def test_meldung_nach_abgabe(c, a): ...                    # ?m=abgabe&n=4 -> "4 abgegeben."; n=abc -> keine Meldung
```
  (Attrappe um `werk_text_selbst` in der Liste der schreibenden Wege erweitern.)

- [ ] **Step 2: Rot prüfen**, **Step 3: Umsetzen**, **Step 4: Grün prüfen** (`pytest spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/tests/test_oberflaeche_werkbank.py -q`).
- [ ] **Step 5: Commit.** `feat(marketing): lange Videos - sammeln und einmal abgeben, Text selbst aendern, Wuensche speichern`

---

### Task 4: Skript, Probelauf, Browsertest

**Files:**
- Create: `spaces/marketing/api/oberflaeche/werkbank_pruefen.js`, `spaces/marketing/tests/werkbank_probelauf.py`, `spaces/marketing/tests/test_werkbank_pruefen_browser.py`
- Modify: `werkbank_pruefen.py` (`skript`), `oberflaeche/__init__.py` (Route `GET /werkbank/pruefen.js` VOR `/werkbank/{aid}`), `huelle.py` (CSS im eigenen Block ergänzen)
- Test: zusätzlich `test_oberflaeche_werkbank_pruefen.py`

**Interfaces:**
- Consumes: HTML-Vertrag aus Task 2.
- Produces: `werkbank_pruefen.skript(request) -> Response` (hinter dem Schlüssel wie `assistent.skript`, `text/javascript; charset=utf-8`, `Cache-Control: no-cache`); `werkbank_probelauf.app_bauen(ordner: pathlib.Path) -> FastAPI` und `python -m spaces.marketing.tests.werkbank_probelauf --port 8791` (bindet `127.0.0.1`).

**Verhalten des Skripts** (eine IIFE, `"use strict"`, ohne Abrufe, ohne Abhängigkeiten):
- Modus `video`: `timeupdate` bestimmt die laufende Szene aus `data-start` (letzte Szene mit `start <= currentTime`); Klick auf `.sprung` oder einen Abschnitt der `.spur` setzt `currentTime = start` und spielt.
- Modus `clips`: Wiedergabeliste aller Szenen mit `data-src` in Reihenfolge; `ended` lädt die nächste Quelle und spielt weiter; nach dem letzten Clip Stopp beim ersten. Klick auf `.sprung` lädt den Clip dieser Szene; Szenen ohne Quelle sind nicht anklickbar (Knopf `disabled`).
- Laufende Szene: Klasse `laeuft` auf `li.szene` und auf dem Abschnitt der Spur, `data-lauf` gefüllt und sichtbar; die Liste rollt die Szene ins Bild (`scrollIntoView({block: "nearest"})`), aber nicht, solange ein Feld dieser Liste den Fokus hat.
- Spur: Breite je Abschnitt über `element.style.flexGrow = dauer` (CSSOM ist erlaubt, `style=`-Attribute nicht).
- Sprungziel: steht in der Adresse `#szene-{nr}`, beginnt der Player bei dieser Szene (ohne loszuspielen).
- Zählung: bei jeder Änderung der Radios und Textfelder die vier Zahlen neu setzen (`selbst` = Szenen, deren `t-{nr}` vom Anfangswert abweicht).
- Markierungen und Wünsche in `sessionStorage` unter `wb-pruefen:{aid}` halten (bei `change`/`input`), nach dem Laden wieder einsetzen, wenn die Fassung (`f-{nr}`) noch dieselbe ist; beim Absenden des Formulars löschen.
- Fehler am `<video>` (`error`-Ereignis): `data-abspielfehler` sichtbar machen; im Modus `clips` zusätzlich zum nächsten Clip weitergehen, höchstens einmal je Clip.
- Übersicht (Task 5): `.vorschau video[data-src]` erst laden, wenn im Bild (`IntersectionObserver`; ohne ihn sofort): `src = data-src + "#t=1"`, `preload = "metadata"`; `mouseenter`/`focusin`/`touchstart` → `currentTime = 0; play()`; `mouseleave`/`focusout` → `pause(); currentTime = 1`. `play()`-Ablehnungen abfangen.

**Probelauf** (`werkbank_probelauf.py`, nur Test-Hilfe): baut eine App mit `oberflaeche.router`, ersetzt die `daten`-Funktionen durch erfundene Daten (drei Videos: eines fertig mit zusammengefügtem Video, eines mit 9 Szenen in gemischten Ständen samt einer selbst geänderten, einer mit Fehler und einer aufgegebenen, eines nur mit wartenden Texten), erzeugt mit `ffmpeg` (aus dem `PATH`; fehlt es: klare Meldung) kleine Clips 640×360, 4–6 s, Farbfläche mit Szenennummer und Sinuston, sowie das zusammengefügte Video; setzt `MARKETING_UI_KEY` auf einen Zufallswert und hängt ihn in einer Middleware an jede Anfrage ohne `Authorization` (nur dieser Probelauf, nur `127.0.0.1`); schreibende `daten`-Wege ändern die erfundenen Daten im Speicher, damit Abgeben sichtbar wirkt; Schalter über `--bestellen an|aus` (setzt nur die Umgebung dieses Prozesses).

- [ ] **Step 1: Tests schreiben.** In `test_oberflaeche_werkbank_pruefen.py`:

```python
def test_skript_wird_ausgeliefert_und_ruft_nichts_ab(c, a):
    r = c.get("/oberflaeche/werkbank/pruefen.js", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    for verboten in ("fetch(", "XMLHttpRequest", "WebSocket", "sendBeacon", "EventSource", "import(", "eval(", "console."):
        assert verboten not in r.text
    assert c.get("/oberflaeche/werkbank/pruefen.js").status_code == 401
```
  In `test_werkbank_pruefen_browser.py` (`pytestmark = pytest.mark.browser`; überspringt sich ohne Playwright-Chromium oder ohne `ffmpeg`, Muster `tests/test_seite_pruefbild.py`; startet `app_bauen` mit uvicorn in einem Thread auf einem freien Port):
  `test_clips_laufen_nacheinander_und_markierung_folgt`, `test_klick_auf_szene_springt` (Modus `video`: `currentTime` ≈ `data-start` ± 0,5 s), `test_szene_ohne_clip_wird_uebersprungen`, `test_zaehlung_folgt_den_markierungen`, `test_markierungen_ueberstehen_neuladen`, `test_sprungziel_in_der_adresse`, `test_abspielfehler_zeigt_hinweis` (Quelle einer Szene auf eine fehlende Datei setzen), `test_keine_csp_verletzung` (keine Konsolenfehler mit „Content Security Policy“), `test_karte_spielt_beim_drueberfahren` (nach Task 5 anfügen).
- [ ] **Step 2: Rot prüfen.** **Step 3: Umsetzen.** **Step 4: Grün prüfen** (`pytest spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/tests/test_werkbank_pruefen_browser.py -q`; meldet der Browsertest „skipped“, den Grund im Bericht nennen).
- [ ] **Step 5: Commit.** `feat(marketing): Skript der Pruefseite (Mitlaufen, Springen, Clipfolge), Probelauf mit erfundenen Daten`

---

### Task 5: Übersicht mit Vorschau

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/werkbank.py` (`bauen`, neue Helfer), `huelle.py` (CSS im eigenen Block)
- Test: `spaces/marketing/tests/test_oberflaeche_werkbank.py`, `test_werkbank_pruefen_browser.py`

**Interfaces:**
- Consumes: `daten.werke` mit `vorschau_clip`, `gliederung_stand`, `werkbank.je_stand`, `datei`, `dauer_s` (Task 1); Skriptteil aus Task 4.
- Produces: `werkbank.vorschau_html(k, w: dict) -> str`; `werkbank.wartet_zahl(w: dict) -> int` (= `je_stand.text_wartet + je_stand.clip_wartet` + 1 bei `gliederung_stand == "text_wartet"`; ohne `je_stand` der alte Wert `werkbank.wartet`).

**Regeln:**
- Karte bleibt ein `<a class="karte">`; darin zuerst `<div class="vorschau">`.
- Quelle: `datei` (gültiger Name, Stand `erzeugt`, `wartet_freigabe` oder `fertig`), sonst `vorschau_clip` (gültiger Name). Dann `<video muted playsinline preload="none" data-src="{signierte Adresse}" aria-label="{Titel}"></video>` ohne `controls`, ohne `src`; `k.skript_still = True` nur, wenn mindestens eine Karte eine Quelle hat.
- Ohne Quelle `<div class="platzhalter">` mit zwei Zeilen: „Noch kein Bild“ und der Grund: `gliederung_stand == "text_wartet"` → „Gliederung wartet auf dein Ja“; `je_stand.text_wartet > 0` → „{n} Texte warten auf dein Ja“; `text_ok + wird_erzeugt > 0` → „Clips entstehen“; Auftrag `fehler`/`abgebrochen`/`abgelaufen` → kein Grund, nur der Standtext; sonst „Wird vorbereitet“.
- Fortschritt in der Meta-Zeile: mit fertigem Video „Länge m:ss“; sonst „{m} von {n} Clips da“ (`m` = `clip_wartet + fertig`, `n` = `werkbank.szenen`), nur wenn `n > 0`.
- Chip „{n} warten auf dich“ aus `wartet_zahl`.
- Der vorhandene Test `test_uebergaben_csp_unveraendert` prüft künftig: der Abschnitt der Übergaben ändert die CSP nicht (gleiche Kopfzeile mit und ohne Übergaben) und sie enthält kein `connect-src`.

- [ ] **Step 1: Tests schreiben** (in `test_oberflaeche_werkbank.py`): `test_karte_mit_video_vorschau` (`data-src="/oberflaeche/medien/wb-aaaaaaaa-video-f2.mp4?` und kein `src=` am `<video>`, kein `controls`), `test_karte_mit_erstem_clip_und_fortschritt` („4 von 9 Clips da“), `test_karte_platzhalter_je_grund` (parametrisiert über die vier Gründe), `test_karte_ungueltiger_name_platzhalter`, `test_wartet_zahl_zaehlt_texte_clips_gliederung`, `test_liste_ohne_vorschau_ohne_skript` (CSP gleich `huelle.CSP`), `test_liste_mit_vorschau_skript_ohne_abrufe`, `test_karte_englisch`. Browsertest `test_karte_spielt_beim_drueberfahren` (nach `hover` ist `paused` falsch, nach Wegbewegen wahr).
- [ ] **Step 2: Rot prüfen.** **Step 3: Umsetzen.** **Step 4: Grün prüfen** (`pytest spaces/marketing -q`, ganze Marketing-Suite).
- [ ] **Step 5: Commit.** `feat(marketing): lange Videos - Uebersicht mit Vorschau, Platzhalter und Fortschritt`

---

## Abschluss (Hauptsitzung)

- Ganze Suite `pytest spaces/marketing -q` grün.
- `verify_106.sql` in einer Wegwerf-Datenbank (`python -m spaces.marketing.scripts.migration_probe` nur dorthin).
- Probelauf starten, Bilder von Übersicht und Prüfseite (hell, schmal und breit), kurzer Mitschnitt.
- WORKBOARD-Zeile aktualisieren, Ausrollschritte nennen (Spec, letzter Abschnitt).
