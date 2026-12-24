# Avatar einer Person mit Lippen-Bewegung Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Marke legt eine Person als Figur an, und die Werkbank baut Szenen mit der großen Figur von selbst mit bewegten Lippen, gekennzeichnet als „KI-generiert“.

**Architecture:** Die vorhandene Figuren-Sammlung (Migration 117) bekommt die Art `person`: ein hochgeladener Clip mit dokumentierter Einwilligung, nie freigegeben. Der Rechner des Arbeiters holt den Clip, bereitet ihn einmal vor und legt Standbilder daneben, sodass alle vorhandenen Figur-Stellen unverändert arbeiten. Ein neues Modul `workers/lippen.py` ruft die Lippen-Laufzeit für das Tonstück jedes Fensters der großen Figur auf; der Renderer setzt das Ergebnis als stummes Video in die Figur. Der Arbeiter liest die Figur der Marke erstmals aus dem Video-Setup.

**Tech Stack:** Python 3, FastAPI, PostgreSQL (plpgsql), ffmpeg und ffprobe (am Rechner des Arbeiters vorhanden), pytest, `urllib`, `wave`. Kein neues Paket.

**Spec:** `docs/superpowers/specs/2026-12-24-avatar-lippen-design.md`

## Global Constraints

- Arbeitsbaum und Zweig nennt der Auftrag an den Helfer. Kein anderer Ordner, kein Zweigwechsel, kein Stash, kein Push, kein Merge.
- Das Repository ist öffentlich: „Betreiber“ schreiben. In neuem Code, neuen Tests, Texten und Commit-Nachrichten keine Namen von Personen, Marken, Rechnern, Stimmen, Modellen oder Diensten. Testwerte für Marken: `vibemind`, `markeb`, `acme`. Vorhandene Namen (Module, Einstellungen, Konstanten) bleiben und dürfen benutzt werden.
- Kein Test ruft die Lippen-Laufzeit, einen Stimm-, Bild- oder Videodienst, die echte Datenbank oder einen laufenden Dienst. Abrufe werden eingespritzt (`oeffnen`, `senden`, `lauf`, `pruefen`, `holen_clip`). Kein Test lädt etwas aus dem Netz.
- Datenbank-Tests nur gegen den Wegwerf-Postgres aus `spaces/marketing/tests/hilfen/wegwerf_pg.py` (Umgebung `MARKETING_TEST_PG_BIN`). Kein Dienst wird gestartet oder neu gestartet.
- Jede geänderte Funktion behält ihr heutiges Verhalten, wenn der neue Parameter fehlt. Ein Werk ohne Feld `setup` und jede Szene ohne Personen-Figur wird gebaut wie heute; `claw/tests/test_video_komposition_gleich.py` bleibt unverändert grün.
- Feste Werte: Art `person`; Kennung einer Figur `^[a-z0-9_]{1,30}$`; Fassung `^[0-9a-f]{64}$`; Clip höchstens `48 * 1024 * 1024` Bytes, erkannt an `ftyp` in den Bytes 4 bis 7; Name der Person 1 bis 80 Zeichen; Einwilligung `eigene` oder `schriftlich`; Ausschnitt `anfang`, `mitte`, `ende`; Schild und Kennzeichen `KI-generiert`; vorbereiteter Clip 480 × 480, 25 Bilder je Sekunde, höchstens 10 Sekunden, mindestens 3; Standbild 640 × 640; Zeitlimit eines Lippen-Laufs 900 Sekunden; Sperre 960 Sekunden; Vorgabe je Szene 40 Sekunden.
- Logzeilen nennen nie Kennung, Namen einer Person, Pfad oder Schlüssel; nur feste Wörter, Fehlerklasse, Status und Zahlen.
- Sprache von Code, Kommentaren und Sätzen der Oberfläche wie die Nachbardateien: deutsche Bezeichner, Umlaute im Code als ae/oe/ue, in den Sätzen der Oberfläche echte Umlaute, Sätze deutsch und englisch. Zeilen bis 120 Zeichen.
- Tests laufen aus dem Wurzelordner des Arbeitsbaums: `python -m pytest <datei> -q -p no:cacheprovider --basetemp <Ordner auf dem Systemlaufwerk>` mit dem Python der Projekt-Umgebung. Nur die berührten Dateien; ein schwerer Lauf zur Zeit.
- Commits: nur `git add <pfad>`, nie `git commit -a`, Conventional Commits auf Deutsch, letzte Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.

## Review Focus

1. Der Ton einer Szene ist bezahlt gesprochen, dann scheitert der Lippen-Lauf oder läuft ins Zeitlimit: Die Szene entsteht mit dem Standbild, das Werk bekommt einen Hinweis, es wird kein zweites Mal gesprochen. Test in Aufgabe 9.
2. Die Liste der Personen-Figuren lässt sich nicht lesen: Im Zwischenspeicher wird nichts gelöscht. Sie ist lesbar und nennt eine Person nicht mehr: ihr Ordner samt `lippen/` ist weg, Ordner von Bildfiguren bleiben. Tests in Aufgabe 4 und 9.
3. Die Marke hat eine Personen-Figur gewählt, die ihr nicht (mehr) gehört: Das Setup liefert `figur: null` mit dem Hinweis `figur_nicht_mehr_erlaubt`; der Clip-Weg des Arbeiters liefert für eine unbekannte Kennung 404. Tests in Aufgabe 1 und 2.
4. Hochgeladen wird eine leere Datei, ein Bild mit der Endung `.mp4`, ein Clip über 48 MB, oder das Kästchen zur Einwilligung fehlt: Nichts wird gespeichert, weder Datei noch Zeile, und die Seite nennt den Grund. Tests in Aufgabe 2 und 3.
5. Die Laufzeit antwortet mit Status 200, aber der Rumpf ist kein Video, hat keine Bildspur oder eine Dauer, die mehr als 0,5 Sekunden vom Tonstück abweicht: Das Ergebnis wird nicht übernommen und nicht in den Speicher gelegt. Test in Aufgabe 6.
6. Zwei Prozesse wollen zugleich einen Lippen-Lauf: Der zweite wartet an der Sperrdatei; eine liegen gebliebene Sperrdatei (älter als 960 Sekunden) blockiert niemanden. Test in Aufgabe 6.

## Dateien

| Datei | Aufgabe | Rolle |
| --- | --- | --- |
| `spaces/marketing/db/121_video_person.sql`, `db/verify_121.sql` | 1 | Art `person`, Einwilligung, drei ersetzte Funktionen, zwei neue |
| `spaces/marketing/api/video_setup.py` | 2 | Person anlegen, Clip und Liste für den Arbeiter |
| `spaces/marketing/api/oberflaeche/marke_video.py`, `api/oberflaeche/__init__.py` | 3 | Formular und Liste auf der Markenseite |
| `spaces/marketing/claw/video_figuren.py` | 4 | Zwischenspeicher für Personen, Aufräumen, Ablage der Lippen-Clips |
| `spaces/marketing/claw/video_setup.py`, `workers/werkbank_api.py` | 5 | Werte mit Art und Ausschnitt, Abrufe des Arbeiters |
| `spaces/marketing/workers/lippen.py` (neu) | 6 | Vorbereiten, Tonstück, Lauf, Sperre, Felder der Figur |
| `spaces/marketing/claw/video_slides.py`, `video_werkbank/vorlagen/erklaer.css`, `hoch.css` | 7 | Figur mit Clip, Kennzeichen, Fenster |
| `spaces/marketing/workers/video_rendern.py` | 8 | Lippen-Clips neben die Seite legen |
| `spaces/marketing/workers/werkbank_arbeiter.py` | 9 | Figur aus dem Setup, Warten, Hinweise, Aufräumen |
| `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1`, `docs/operations/2026-12-24-avatar-lippen-ausrollen.md`, `spaces/marketing/video_werkbank/README.md` | 10 | Schalter, Ausroll-Liste, Messlauf |

Alle Pfade unten sind relativ zu `spaces/marketing/`, wenn sie nicht mit `docs/` beginnen.

---

### Task 1: Migration 121

**Files:**
- Create: `db/121_video_person.sql`, `db/verify_121.sql`
- Test: `tests/test_migration_121.py`, `tests/test_migration_121_rueckweg.py` (Muster: `tests/test_migration_120.py` und `tests/test_migration_120_rueckweg.py`, Hilfen von dort importieren)

**Interfaces:**
- Produces:
  - Spalten an `marketing.video_figuren`: `person text NOT NULL DEFAULT ''`, `einwilligung_art text NOT NULL DEFAULT ''`, `einwilligung_von text NOT NULL DEFAULT ''`, `einwilligung_am timestamptz`, `ausschnitt text NOT NULL DEFAULT 'mitte'`.
  - `marketing.video_figur_person_anlegen(p_kennung text, p_name text, p_besitzer text, p_fassung text, p_person text, p_einwilligung_art text, p_ausschnitt text, p_von text) RETURNS text` (gibt die Kennung zurück).
  - `marketing.video_figuren_personen() RETURNS jsonb`: `[{"kennung": ..., "fassung": ...}]`, sortiert nach Kennung, ohne Personen `[]`.
  - `video_setup_lesen`: der Eintrag der Figur trägt zusätzlich `art` und `ausschnitt`.
  - `video_figuren_fuer`: jeder Eintrag trägt `art`; eigene Personen zusätzlich `person`, `einwilligung_art`, `einwilligung_am`.

- [ ] **Step 1: Die Tests schreiben (statisch und live)**

Statisch, ohne Datenbank:

```python
KOPF = "-- RUNBOOK: nach 120. Idempotent, eine Transaktion. Danach verify_121 (in ROLLBACK)."
REGEL = ("-- 121 ersetzt video_setup_lesen, video_figuren_fuer und video_figur_freigabe_setzen aus 117: "
         "117 nie ohne danach 121.")

def test_kopf_und_regel():
    zeilen = M121.read_text(encoding="utf-8").splitlines()
    assert zeilen[0] == KOPF and zeilen[1] == REGEL

def test_ersetzt_nur_die_drei_funktionen():
    # jede CREATE OR REPLACE FUNCTION in 121 ist eine der drei ersetzten oder eine der zwei neuen
    assert _funktionen(M121) == {"video_setup_lesen", "video_figuren_fuer", "video_figur_freigabe_setzen",
                                 "video_figur_person_anlegen", "video_figuren_personen"}

def test_ersetzte_ruempfe_sind_117_plus_feld():
    # ohne die neuen Schluessel ('art', 'ausschnitt', 'person', 'einwilligung_art', 'einwilligung_am') und ohne den
    # Personen-Zweig der Freigabe gleicht jeder ersetzte Rumpf dem aus 117 Zeichen fuer Zeichen
    ...
```

Live (nur mit `MARKETING_TEST_PG_BIN`; Kette wie in `test_migration_120`, dann 121 zweimal), je Test eine Transaktion mit ROLLBACK:

| Test | Erwartung |
| --- | --- |
| `test_person_anlegen` | Zeile mit `art='person'`, `quelle='ablage'`, `bilder=0`, `freigegeben=false`, `schild='KI-generiert'`, `einwilligung_am` gesetzt; Rückgabe ist die Kennung |
| `test_person_ohne_einwilligung` | `p_einwilligung_art` leer oder `irgendwas`: Ausnahme, Text beginnt mit `Figuren: `; keine Zeile |
| `test_person_name_grenzen` | `p_person` leer, nur Leerraum oder 81 Zeichen: Ausnahme; 80 Zeichen: geht |
| `test_person_fassung_muster` | Fassung mit 63 Zeichen oder Großbuchstaben: Ausnahme |
| `test_person_ausschnitt` | `anfang`, `mitte`, `ende` gehen; `oben`: Ausnahme |
| `test_person_nie_freigegeben` | `video_figur_freigabe_setzen(kennung, besitzer, true, von)`: Ausnahme `Figuren: Eine Person kann nicht für andere Marken freigegeben werden.`; ein direktes `UPDATE ... SET freigegeben = true` scheitert an der Prüfregel |
| `test_bildfigur_unveraendert` | `video_figur_anlegen` mit 1 und 3 Bildern geht wie in 117; `bilder = 0` bei `mundbilder` scheitert |
| `test_fremde_person_im_setup` | Marke B wählt per direktem `UPDATE` die Person von Marke A: `video_setup_lesen('markeb')` liefert `figur` null und den Hinweis `figur_nicht_mehr_erlaubt` |
| `test_setup_traegt_art` | Marke A wählt ihre Person: der Eintrag der Figur hat `art='person'` und den gespeicherten `ausschnitt`; bei `tux` `art='mundbilder'` |
| `test_figuren_fuer` | eigene Person: `art`, `person`, `einwilligung_art`, `einwilligung_am` da; in der Liste von Marke B fehlt die Person von A ganz |
| `test_personen_liste` | zwei Personen zweier Marken: beide, sortiert, nur die Schlüssel `kennung` und `fassung` |
| `test_loeschen_und_marke_loeschen` | `video_figur_loeschen` entfernt die Person; `pult_mandant_loeschen` der Besitzer-Marke entfernt sie ebenfalls |
| `test_rechte` | die Rollen aus `ROLLEN` dürfen die zwei neuen Funktionen so ausführen wie `video_figur_anlegen` |

`test_migration_121_rueckweg.py`: nach 121 wieder 117 und 118 einspielen, dann 121; `verify_121` läuft danach durch.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_migration_121.py -q -p no:cacheprovider`
Expected: FAIL, die Datei `121_video_person.sql` fehlt.

- [ ] **Step 3: `db/121_video_person.sql` schreiben**

Eine Transaktion, idempotent (`ADD COLUMN IF NOT EXISTS`, Prüfregeln erst `DROP CONSTRAINT IF EXISTS`, dann neu). Die ersten zwei Zeilen sind `KOPF` und `REGEL` aus Step 1; danach ein Kommentarblock im Stil von 120, der die Punkte nennt und sagt, welche Sperre `ALTER TABLE` nimmt.

- `video_figuren_art_chk`: `art IN ('mundbilder', 'person')`.
- `video_figuren_bilder_chk`: `(art = 'mundbilder' AND bilder IN (1, 3)) OR (art = 'person' AND bilder = 0)`.
- neu `video_figuren_person_chk`: `art <> 'person' OR (quelle = 'ablage' AND besitzer IS NOT NULL AND NOT freigegeben AND fassung ~ '^[0-9a-f]{64}$' AND char_length(btrim(person)) BETWEEN 1 AND 80 AND einwilligung_art IN ('eigene', 'schriftlich') AND btrim(einwilligung_von) <> '' AND einwilligung_am IS NOT NULL)`.
- neu `video_figuren_ausschnitt_chk`: `ausschnitt IN ('anfang', 'mitte', 'ende')`.
- Die drei ersetzten Funktionen: Rumpf wörtlich aus 117, nur die neuen Schlüssel in den `jsonb_build_object` und in `video_figur_freigabe_setzen` vor dem Schreiben der Zweig für Personen.
- `video_figur_person_anlegen` prüft wie `video_figur_anlegen` (Marke bekannt und aktiv, Kennung, Name), setzt `einwilligung_von = p_von`, `einwilligung_am = now()`, `schild = 'KI-generiert'`, `angelegt_von = p_von`. Sätze der Ausnahmen beginnen mit `Figuren: `.
- Rechte wie die Nachbarfunktionen in 117.

- [ ] **Step 4: `db/verify_121.sql` schreiben**

Im Stil von `verify_120.sql`, in `BEGIN ... ROLLBACK`: Spalten und Prüfregeln da; eine Person anlegen, lesen, Freigabe scheitert, löschen; jede Abweichung per `RAISE EXCEPTION`.

- [ ] **Step 5: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_migration_121.py spaces/marketing/tests/test_migration_121_rueckweg.py spaces/marketing/tests/test_migration_117.py -q -p no:cacheprovider`
Expected: PASS (ohne `MARKETING_TEST_PG_BIN` laufen nur die statischen, der Rest ist übersprungen; im Bericht die Zahlen beider Arten nennen).

- [ ] **Step 6: Commit**

```bash
git add spaces/marketing/db/121_video_person.sql spaces/marketing/db/verify_121.sql spaces/marketing/tests/test_migration_121.py spaces/marketing/tests/test_migration_121_rueckweg.py
git commit -m "feat(marketing): Migration 121, Figur der Art Person mit Einwilligung"
```

---

### Task 2: API, Person anlegen, Clip und Liste für den Arbeiter

**Files:**
- Modify: `api/video_setup.py`
- Test: `tests/test_video_setup_api.py`

**Interfaces:**
- Consumes: `marketing.video_figur_person_anlegen(...)`, `marketing.video_figuren_personen()` aus Aufgabe 1.
- Produces:
  - `PERSON_BYTES_MAX = 48 * 1024 * 1024`, `PERSON_DATEI = "clip.mp4"`, `PERSON_ARTEN = ("eigene", "schriftlich")`, `AUSSCHNITTE = ("anfang", "mitte", "ende")`.
  - Sätze: `PERSON_LEER = "Figuren: Der Clip ist leer."`, `PERSON_ZU_GROSS = "Figuren: Der Clip ist größer als 48 MB."`, `PERSON_KEIN_VIDEO = "Figuren: Nur MP4 oder MOV."`, `PERSON_NAME = "Figuren: Der Name der Person braucht 1 bis 80 Zeichen."`, `PERSON_EINWILLIGUNG = "Figuren: Ohne bestätigte Einwilligung wird keine Person gespeichert."`, `PERSON_AUSSCHNITT = "Figuren: Unbekannter Ausschnitt."`.
  - `person_anlegen(mandant: str, name: str, clip: bytes, person: str, einwilligung_art: str, bestaetigt: bool, ausschnitt: str, von: str) -> dict` gibt `{"kennung", "name", "fassung", "art": "person"}`.
  - Arbeiter-Route `GET /api/marke/arbeiter/video-setup/figuren/{kennung}/clip`: der Clip als `video/mp4`.
  - Arbeiter-Route `GET /api/marke/arbeiter/video-setup/personen`: `{"personen": [{"kennung", "fassung"}]}`.

- [ ] **Step 1: Die Tests schreiben**

Im Stil der vorhandenen Tests zu `figur_anlegen` (Ablage in `tmp_path`, Datenbank als eingespritzte Funktion):

```python
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64

def test_person_anlegen_legt_clip_und_zeile_an(ablage, db):
    aus = video_setup.person_anlegen("vibemind", "Sprecherin", MP4, "Person A", "eigene", True, "mitte", "pult")
    assert aus["art"] == "person" and aus["fassung"] == hashlib.sha256(MP4).hexdigest()
    assert (ablage / "_figuren" / aus["kennung"] / "clip.mp4").read_bytes() == MP4
    assert "video_figur_person_anlegen" in db.letzte

@pytest.mark.parametrize("clip,person,art,bestaetigt,ausschnitt,satz", [
    (b"", "Person A", "eigene", True, "mitte", video_setup.PERSON_LEER),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "Person A", "eigene", True, "mitte", video_setup.PERSON_KEIN_VIDEO),
    (MP4, "", "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, "x" * 81, "eigene", True, "mitte", video_setup.PERSON_NAME),
    (MP4, "Person A", "eigene", False, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "muendlich", True, "mitte", video_setup.PERSON_EINWILLIGUNG),
    (MP4, "Person A", "eigene", True, "oben", video_setup.PERSON_AUSSCHNITT),
])
def test_person_anlegen_lehnt_ab_und_speichert_nichts(ablage, db, clip, person, art, bestaetigt, ausschnitt, satz):
    with pytest.raises(HTTPException) as f:
        video_setup.person_anlegen("vibemind", "Sprecherin", clip, person, art, bestaetigt, ausschnitt, "pult")
    assert f.value.status_code == 422 and f.value.detail == satz
    assert not (ablage / "_figuren").exists() or not any((ablage / "_figuren").iterdir())
    assert db.aufrufe == 0
```

Dazu:
- `test_person_zu_gross`: `PERSON_BYTES_MAX + 1` Bytes mit gültigem Anfang, Satz `PERSON_ZU_GROSS`, nichts gespeichert.
- `test_person_db_scheitert_raeumt_datei`: die Datenbank antwortet 503, der Ordner der Figur ist danach weg.
- `test_clip_route`: mit Schlüssel und Kennung einer Person 200 und die Bytes; ohne Schlüssel wie `figur_bild` heute; unbekannte Kennung, Bildfigur oder `tux`: 404.
- `test_bild_route_person`: `GET .../figuren/<person>/zu` gibt 404.
- `test_personen_route`: gibt genau, was die Funktion liefert; Datenbank nicht erreichbar: 503.
- `test_figur_loeschen_entfernt_clip`: nach `figur_loeschen` ist `clip.mp4` und der Ordner weg.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_video_setup_api.py -q -p no:cacheprovider -k "person or clip or personen"`
Expected: FAIL mit `AttributeError: module ... has no attribute 'person_anlegen'`.

- [ ] **Step 3: `person_anlegen` und die zwei Routen bauen**

Reihenfolge und Aufräumen wie `figur_anlegen`: erst prüfen (in der Reihenfolge leer, zu groß, kein Video, Name der Figur, Name der Person, Einwilligung, Ausschnitt), dann Ordner belegen (`_ordner_belegen`), Clip atomar schreiben, dann die Datenbank; scheitert sie, geht der Ordner. `bestaetigt` muss genau `True` sein. Die Fassung ist `hashlib.sha256(clip).hexdigest()`. Die Clip-Route erweitert `figur_bild`: `bild == "clip"` gilt nur bei `art = 'person'` und `quelle = 'ablage'`; ein Bild (`zu`, `halb`, `offen`) einer Person ist 404.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_video_setup_api.py -q -p no:cacheprovider`
Expected: PASS, alle vorhandenen Tests der Datei bleiben grün.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/api/video_setup.py spaces/marketing/tests/test_video_setup_api.py
git commit -m "feat(marketing): Person als Figur anlegen, Clip und Liste fuer den Arbeiter"
```

---

### Task 3: Markenseite, Person hochladen und anzeigen

**Files:**
- Modify: `api/oberflaeche/marke_video.py`, `api/oberflaeche/__init__.py` (eine Route)
- Test: `tests/test_oberflaeche_marke_video.py`

**Interfaces:**
- Consumes: `video_setup.person_anlegen(...)`, die Sätze und `PERSON_BYTES_MAX`, `PERSON_ARTEN`, `AUSSCHNITTE` aus Aufgabe 2; `art`, `person`, `einwilligung_art`, `einwilligung_am` in den Einträgen von `video_figuren_fuer` aus Aufgabe 1.
- Produces: `PERSON_KOERPER_MAX = video_setup.PERSON_BYTES_MAX + 64 * 1024`; `async def person_hochladen(request: Request) -> Response` an `POST /oberflaeche/marke/video/person` (mehrteilig, Felder `name`, `person`, `einwilligung_art`, `bestaetigt`, `ausschnitt`, Datei `clip`); nach Erfolg Weiterleitung mit der Meldung `person_neu`.

- [ ] **Step 1: Die Tests schreiben**

Im Stil der vorhandenen Tests zu `figur_hochladen` (dieselben Hilfen für Sitzung, CSRF und mehrteilige Anfragen):

| Test | Erwartung |
| --- | --- |
| `test_formular_person_steht_da` | Die Seite enthält ein Formular mit `action` auf `.../video/person`, `enctype="multipart/form-data"`, den Feldern oben, zwei Auswahlknöpfen `eigene` und `schriftlich` (keiner vorgewählt), einem Pflicht-Kästchen `bestaetigt` und dem Satz zur Größe (48 MB) |
| `test_person_hochladen_ruft_api` | gültige Anfrage: `person_anlegen` bekommt die Werte der Felder, `bestaetigt=True`, die Bytes des Clips; Antwort 303 mit `person_neu` |
| `test_person_ohne_kaestchen` | Feld `bestaetigt` fehlt: `person_anlegen` bekommt `bestaetigt=False`; die Seite zeigt den Satz `PERSON_EINWILLIGUNG` (422) |
| `test_person_ohne_datei` | kein Clip: 422 mit `PERSON_LEER`, die API wird nicht gerufen |
| `test_person_zu_gross` | Körper über `PERSON_KOERPER_MAX`: 413 mit dem vorhandenen Satz `f_zu_gross`, nichts gelesen |
| `test_person_fremde_marke` | Marke der Seite und Marke des Formulars verschieden: abgelehnt wie bei `figur_hochladen` |
| `test_liste_zeigt_person` | eigene Figur mit `art='person'`: Name der Figur, Wort „Person“, Name der Person, Art und Datum der Einwilligung; kein Schalter zur Freigabe; der Knopf zum Löschen heißt „Einwilligung widerrufen und löschen“, daneben der Satz, dass fertige Videos bestehen bleiben |
| `test_liste_bildfigur_unveraendert` | der HTML-Ausschnitt einer Bildfigur ist derselbe wie vor der Änderung |
| `test_auswahl_nennt_person` | in der Auswahl der Figur steht die eigene Person; alles durch `html.escape` (Name `<b>` erscheint als `&lt;b&gt;`) |
| `test_texte_zweisprachig` | jeder neue Schlüssel in `TEXTE` hat `de` und `en` |

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_oberflaeche_marke_video.py -q -p no:cacheprovider -k person`
Expected: FAIL, das Formular und `person_hochladen` fehlen.

- [ ] **Step 3: Formular, Route und Liste bauen**

Das Formular steht unter dem vorhandenen zum Hochladen von Bildern, gebaut mit denselben Helfern (`_formular`, `tx`, `grund`). Der Satz neben dem Kästchen: „Ich bestätige: Diese Person hat der Nutzung ihres Bildes für KI-erzeugte Videos zugestimmt.“ (deutsch und englisch). `person_hochladen` liest wie `figur_hochladen` über `marke_unterlagen.mehrteilig_lesen(request, PERSON_KOERPER_MAX)`. Die Route kommt in `api/oberflaeche/__init__.py` neben `/marke/video/figur`.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/tests/test_oberflaeche_marke_video.py spaces/marketing/tests/test_oberflaeche_marke.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/api/oberflaeche/marke_video.py spaces/marketing/api/oberflaeche/__init__.py spaces/marketing/tests/test_oberflaeche_marke_video.py
git commit -m "feat(marketing): Markenseite nimmt eine Person als Figur an, mit Einwilligung"
```

---

### Task 4: Zwischenspeicher für Personen

**Files:**
- Modify: `claw/video_figuren.py`
- Test: `claw/tests/test_video_figuren.py`

**Interfaces:**
- Produces:
  - `CLIP = "clip.mp4"`, `BEREIT = "bereit.mp4"`, `CLIP_BYTES_MAX = 48 * 1024 * 1024`, `LIPPEN_ORDNER = "lippen"`, `LIPPEN_BEHALTEN = 40`, `SPERRE = "lippen.sperre"`, `SCHLUESSEL_MUSTER = re.compile(r"[0-9a-f]{64}")`.
  - `person_vorhandene(kennung: str, fassung: str, wurzel: Path) -> dict[str, Path]`: `{"bereit", "zu", "halb", "offen"}` aus `<wurzel>/<kennung>/<fassung>/`, wenn alle vier echte Dateien sind; sonst `{}`.
  - `person_dateien(kennung: str, fassung: str, ausschnitt: str, holen_clip, vorbereiten) -> dict[str, Path]`: wie `person_vorhandene`; fehlt etwas, holt es den Clip (`holen_clip(kennung) -> bytes | None`), prüft ihn, legt ihn als `clip.mp4` ab und ruft `vorbereiten(quelle: Path, ordner: Path, ausschnitt: str) -> bool`. Wirft nie.
  - `personen_aufraeumen(gueltig: frozenset[tuple[str, str]], wurzel: Path | None = None) -> int`: Zahl der entfernten Fassungs-Ordner.
  - `lippen_pfad(kennung: str, fassung: str, schluessel: str, wurzel: Path | None = None) -> Path | None`: `<wurzel>/<kennung>/<fassung>/lippen/<schluessel>.mp4`, der Ordner `lippen` ist danach angelegt; `None`, wenn Kennung, Fassung oder Schlüssel nicht dem Muster genügen oder der Fassungs-Ordner fehlt.
  - `lippen_begrenzen(kennung: str, fassung: str, wurzel: Path | None = None) -> int`: lässt die `LIPPEN_BEHALTEN` jüngsten Dateien in `lippen/`, gibt die Zahl der entfernten zurück.

- [ ] **Step 1: Die Tests schreiben**

```python
CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 64
FASSUNG = hashlib.sha256(CLIP).hexdigest()

def _vorbereiten(quelle, ordner, ausschnitt):
    (ordner / "bereit.mp4").write_bytes(b"bereit-" + ausschnitt.encode())
    for teil in ("zu", "halb", "offen"):
        (ordner / f"{teil}.png").write_bytes(video_figuren.PNG + b"x")
    return True

def test_person_dateien_holt_und_bereitet_vor(ablage):
    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "ende", lambda k: CLIP, _vorbereiten)
    ordner = ablage / "sprecherin" / FASSUNG
    assert set(aus) == {"bereit", "zu", "halb", "offen"} and aus["bereit"] == ordner / "bereit.mp4"
    assert (ordner / "clip.mp4").read_bytes() == CLIP and aus["bereit"].read_bytes() == b"bereit-ende"

def test_person_dateien_zweiter_aufruf_holt_nichts(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    def nie(*a):
        raise AssertionError("nicht noch einmal")
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", nie, nie)

@pytest.mark.parametrize("roh", [None, b"", CLIP + b"anders", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64])
def test_person_dateien_falscher_clip(ablage, roh):
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: roh, _vorbereiten) == {}
    assert not (ablage / "sprecherin" / FASSUNG / "bereit.mp4").exists()
```

Dazu:
- `test_person_dateien_vorbereiten_scheitert`: `vorbereiten` gibt `False` oder wirft: `{}`, kein halber Satz zählt beim nächsten `person_vorhandene`.
- `test_person_dateien_alte_fassung_geht`: nach einem vollständigen Satz einer neuen Fassung ist der Ordner der alten Fassung derselben Kennung weg (wie bei `dateien`).
- `test_person_dateien_zu_gross`: `holen_clip` liefert `CLIP_BYTES_MAX + 1` Bytes: `{}`.
- `test_aufraeumen_nur_personen`: eine Person in `gueltig`, eine nicht, eine Bildfigur (drei PNG, kein `clip.mp4`): nur der Ordner der zweiten Person ist weg, samt `lippen/`; Rückgabe 1.
- `test_aufraeumen_folgt_keiner_verknuepfung`: ein Ordner, der eine Verknüpfung ist, bleibt unberührt, und sein Ziel auch (Muster des vorhandenen Tests zu `_entfernen`).
- `test_lippen_pfad`: gültig gibt den Pfad und legt `lippen/` an; Schlüssel `../x`, Fassung mit Großbuchstaben oder fehlender Fassungs-Ordner: `None`.
- `test_lippen_begrenzen`: 43 Dateien mit gestaffelter Änderungszeit: 3 älteste weg, Rückgabe 3.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_figuren.py -q -p no:cacheprovider -k "person or aufraeumen or lippen"`
Expected: FAIL mit `AttributeError`.

- [ ] **Step 3: Die fünf Funktionen bauen**

Mit den vorhandenen Helfern der Datei (`ablage`, `_gueltig`, `_ordner_ok`, `_direkt_unter`, `_atomar`, `_entfernen`, `verknuepfung`). Ein Clip zählt nur, wenn er `bytes` ist, 1 bis `CLIP_BYTES_MAX` lang, `roh[4:8] == b"ftyp"` und `hashlib.sha256(roh).hexdigest() == fassung`. `vorbereiten` schreibt in einen neuen temporären Ordner neben dem Ziel; erst der vollständige Satz wird hineingeschoben, damit kein halber Satz zählt. Der Ordner einer Person ist am `clip.mp4` zu erkennen; `personen_aufraeumen` fasst keinen Ordner ohne diese Datei an.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_figuren.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/claw/video_figuren.py spaces/marketing/claw/tests/test_video_figuren.py
git commit -m "feat(marketing): Zwischenspeicher fuer Personen-Figuren samt Aufraeumen"
```

---

### Task 5: Werte der Marke mit Art und Ausschnitt, Abrufe des Arbeiters

**Files:**
- Modify: `claw/video_setup.py`, `workers/werkbank_api.py`
- Test: `claw/tests/test_video_setup.py`, `workers/tests/test_werkbank_api_client.py`

**Interfaces:**
- Consumes: die Routen aus Aufgabe 2.
- Produces:
  - `Werte.figur_art: str` (`"mundbilder"` oder `"person"`; leer ohne Figur) und `Werte.figur_ausschnitt: str` (`"anfang"`, `"mitte"`, `"ende"`; leer ohne Figur). Jeder andere gelieferte Wert wird zu `"mundbilder"` bzw. `"mitte"`.
  - `PFAD_FIGUR_CLIP = PRAEFIX + "/figuren/{kennung}/clip"`, `PFAD_PERSONEN = PRAEFIX + "/personen"`, `CLIP_BYTES_MAX = 48 * 1024 * 1024`, `CLIP_ZEIT_S = 300`.
  - `figur_clip_holen(api: str, schluessel: str, kennung: str, oeffnen=None) -> bytes | None`.
  - `personen_holen(api: str, schluessel: str, oeffnen=None) -> frozenset[tuple[str, str]] | None` (`None` heißt nicht lesbar).
  - `WerkbankApi.figur_bild(kennung: str, bild: str, oeffnen=None) -> bytes | None`, `WerkbankApi.figur_clip(kennung: str, oeffnen=None) -> bytes | None`, `WerkbankApi.personen(oeffnen=None) -> frozenset[tuple[str, str]] | None`; jede reicht an die Funktion in `video_setup` weiter, mit Adresse und Schlüssel des Zugangs, wie `WerkbankApi.konto_stimmen`.

- [ ] **Step 1: Die Tests schreiben**

```python
def test_werte_tragen_art_und_ausschnitt():
    setup = {"figur": {"kennung": "sprecherin", "name": "Sprecherin", "schild": "KI-generiert", "nennung": "",
                       "quelle": "ablage", "fassung": "a" * 64, "art": "person", "ausschnitt": "ende"}}
    w = video_setup.werte({"setup": setup}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("sprecherin", "person", "ende")

@pytest.mark.parametrize("art,ausschnitt", [(None, None), ("hologramm", "oben"), (7, [])])
def test_werte_unbekannte_art_ist_bildfigur(art, ausschnitt):
    ...  # figur_art == "mundbilder", figur_ausschnitt == "mitte"

def test_werte_ohne_figur_leer():
    ...  # ohne_figur: figur None, figur_art == "", figur_ausschnitt == ""

def test_werte_ohne_setup_wie_heute():
    w = video_setup.werte({"eingabe": {}}, {})
    assert (w.figur, w.figur_art, w.figur_ausschnitt) == ("tux", "mundbilder", "mitte")
```

Dazu, mit eingespritztem `oeffnen` wie die vorhandenen Tests zu `figur_bild_holen`:
- `test_figur_clip_holen`: Status 200 und Bytes; Kennung außerhalb des Musters: `None` ohne Anfrage; Status 404, leerer Rumpf, mehr als `CLIP_BYTES_MAX`, Netzfehler: `None`. Der Schlüssel steht in keiner Logzeile (`caplog`).
- `test_personen_holen`: `{"personen": [{"kennung": "a", "fassung": "f" * 64}]}` wird zur Menge; ein Eintrag mit falscher Form oder falschem Muster fällt heraus; Status ungleich 200, kein JSON, `personen` keine Liste: `None`.
- `test_api_client_reicht_weiter`: die drei Methoden rufen die Funktionen mit `basis` und `schluessel`.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_setup.py spaces/marketing/workers/tests/test_werkbank_api_client.py -q -p no:cacheprovider -k "art or clip or personen or reicht"`
Expected: FAIL.

- [ ] **Step 3: Felder und Abrufe bauen**

`_figur_werte` liefert die zwei neuen Felder mit; `werte` reicht sie durch. `figur_clip_holen` nutzt `_antwort(..., grenze=CLIP_BYTES_MAX)` mit `CLIP_ZEIT_S`; braucht `_antwort` dafür ein Zeitlimit als Parameter, bekommt es einen mit der heutigen Vorgabe.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_setup.py spaces/marketing/workers/tests/test_werkbank_api_client.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/claw/video_setup.py spaces/marketing/workers/werkbank_api.py spaces/marketing/claw/tests/test_video_setup.py spaces/marketing/workers/tests/test_werkbank_api_client.py
git commit -m "feat(marketing): Werte der Marke kennen Art und Ausschnitt der Figur, Abrufe fuer Clip und Personen"
```

---

### Task 6: Lippen-Baustein

**Files:**
- Create: `workers/lippen.py`
- Test: `workers/tests/test_lippen.py`

**Interfaces:**
- Consumes: `video_figuren.person_dateien`, `figur_ablage`-Regel aus `video_setup` (für Bildfiguren: `video_setup.figur_ablage(w, holen_bild)`), `video_figuren.lippen_pfad`, `lippen_begrenzen`, `SPERRE`, `ablage()`; `video_rendern._lauf` und `video_rendern.pruefen`; `video_setup.Werte`.
- Produces:
  - Konstanten: `URL_ENV = "WERKBANK_LIPPEN_URL"`, `MAX_S_ENV = "WERKBANK_LIPPEN_MAX_S"`, `MAX_S_VORGABE = 40.0`, `ZEIT_S = 900`, `SPERRE_S = 960`, `SPERRE_SCHRITT_S = 2.0`, `BEREIT_KANTE = 480`, `BEREIT_FPS = 25`, `BEREIT_MAX_S = 10.0`, `BEREIT_MIN_S = 3.0`, `STANDBILD_KANTE = 640`, `ANTWORT_MAX = 200 * 1024 * 1024`, `DAUER_TOLERANZ_S = 0.5`, `KENNZEICHEN = "KI-generiert"`, `FENSTER_MIN_S = 0.5`.
  - `adresse(umgebung: Mapping[str, str] | None = None) -> str | None`
  - `max_s(umgebung: Mapping[str, str] | None = None) -> float`
  - `erreichbar(url: str, oeffnen=None) -> bool`
  - `vorbereiten_argumente(quelle: Path, ziel: Path, ausschnitt: str) -> list[str]`
  - `standbild_argumente(bereit: Path, ziel: Path) -> list[str]`
  - `vorbereiten(quelle: Path, ordner: Path, ausschnitt: str, lauf=None, pruefen=None) -> bool`
  - `ton_stueck(wav: Path, ab_s: float, dauer_s: float, ziel: Path) -> bool`
  - `bewegen(url: str, bereit: Path, ton: Path, ziel: Path, senden=None, pruefen=None) -> bool`
  - `class Lippen` mit `__init__(self, url: str, kennung: str, fassung: str, bereit: Path, max_s: float, wurzel: Path | None = None, bewegen=bewegen, warte=time.sleep, jetzt=time.time)`, Methode `clip(self, wav: Path, ab_s: float, dauer_s: float) -> Path | None`, Zähler `ausfaelle: int`, `gekappt: int`, `verbraucht_s: float`.
  - `figur_felder(w: Werte, holen_bild, holen_clip, vorbereiten=vorbereiten) -> dict`

- [ ] **Step 1: Die Tests schreiben**

```python
def test_adresse_nur_lokal():
    assert lippen.adresse({}) is None
    assert lippen.adresse({"WERKBANK_LIPPEN_URL": "http://127.0.0.1:8901/"}) == "http://127.0.0.1:8901"
    for falsch in ("http://localhost:8901", "https://127.0.0.1:8901", "http://127.0.0.1", "http://10.0.0.5:8901",
                   "http://nutzer@127.0.0.1:8901", "http://127.0.0.1:8901/pfad", "http://127.0.0.1:8901?x=1"):
        assert lippen.adresse({"WERKBANK_LIPPEN_URL": falsch}) is None

def test_max_s():
    assert lippen.max_s({}) == 40.0
    assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": "12.5"}) == 12.5
    for falsch in ("", "viel", "-1", "nan", "inf", "0"):
        assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": falsch}) == 40.0
    assert lippen.max_s({"WERKBANK_LIPPEN_MAX_S": "5000"}) == 600.0       # Deckel

def test_vorbereiten_argumente():
    a = lippen.vorbereiten_argumente(Path("q.mp4"), Path("z.mp4"), "ende")
    assert a[:6] == ["ffmpeg", "-y", "-loglevel", "error", "-t", "10"]
    assert "-an" in a and a[a.index("-map_metadata") + 1] == "-1" and a[-1] == "z.mp4"
    vf = a[a.index("-vf") + 1]
    assert vf == ("crop='min(iw,ih)':'min(iw,ih)':'(iw-min(iw,ih))*1':'(ih-min(iw,ih))*1',"
                  "scale=480:480,fps=25")
    assert "*0.5'" in lippen.vorbereiten_argumente(Path("q"), Path("z"), "mitte")[a.index("-vf") + 1]
    assert "*0'" in lippen.vorbereiten_argumente(Path("q"), Path("z"), "anfang")[a.index("-vf") + 1]

def test_ton_stueck(tmp_path):
    wav = _sinus(tmp_path / "ton.wav", sekunden=4.0, rate=24000)            # Hilfe im Test, Standardbibliothek
    assert lippen.ton_stueck(wav, 1.0, 2.0, tmp_path / "stueck.wav")
    with wave.open(str(tmp_path / "stueck.wav")) as w:
        assert w.getframerate() == 24000 and abs(w.getnframes() / 24000 - 2.0) < 0.01
    assert not lippen.ton_stueck(wav, 5.0, 1.0, tmp_path / "leer.wav")      # hinter dem Ende
    assert not lippen.ton_stueck(tmp_path / "fehlt.wav", 0, 1, tmp_path / "x.wav")
```

Dazu:
- `test_erreichbar`: `oeffnen` gibt Status 200: `True`; 503, Ausnahme, Zeitlimit: `False`. Gerufen wird `<url>/healthz` mit 5 Sekunden.
- `test_vorbereiten`: `lauf` gibt 0 und legt Dateien an, `pruefen` meldet `dauer_s=10.0`, Breite 480: `True`, im Ordner liegen `bereit.mp4`, `zu.png`, `halb.png`, `offen.png` (die drei PNG mit gleichem Inhalt). `pruefen` meldet 2,9 Sekunden, keine Breite oder `lauf` gibt 1: `False`, und keine der vier Dateien bleibt.
- `test_bewegen_schickt_mehrteilig`: `senden` bekommt Adresse `<url>/lipsync`, Methode POST, einen mehrteiligen Rumpf mit den Feldern `video` (Dateiname `bereit.mp4`), `audio` (`ton.wav`), `fps_num` `25`, `fps_den` `1` und das Zeitlimit 900; gibt es 200 und Bytes, die `pruefen` als Video mit der Dauer des Tons meldet, liegt die Datei am Ziel.
- `test_bewegen_lehnt_ab` (Review Focus 5), parametrisiert: Status 500; Rumpf leer; `pruefen` ohne Bildspur; Dauer 1,0 Sekunden länger oder kürzer als der Ton; `senden` wirft: jeweils `False`, am Ziel liegt nichts, auch keine temporäre Datei.
- `test_lippen_clip_speichert_und_nutzt_wieder`: zwei Aufrufe mit demselben Tonstück: `bewegen` läuft einmal, beide geben denselben Pfad unter `lippen/`.
- `test_lippen_obergrenze`: `max_s=10`, Fenster 6 und 6 Sekunden: das erste gibt einen Pfad, das zweite `None` und `gekappt == 1`; `bewegen` lief einmal.
- `test_lippen_ausfall_zaehlt`: `bewegen` gibt `False`: `None`, `ausfaelle == 1`, nichts im Speicher.
- `test_lippen_zu_kurzes_fenster`: 0,3 Sekunden: `None`, kein Lauf, kein Zähler.
- `test_sperre_wartet_und_uebernimmt` (Review Focus 6): Sperrdatei da und frisch: `warte` wird gerufen, bis ein anderer sie entfernt, dann läuft `bewegen`; Sperrdatei älter als 960 Sekunden (über `jetzt`): sofortiger Lauf; nach jedem Lauf, auch einem gescheiterten, ist die Sperrdatei weg.
- `test_figur_felder`: ohne Figur `{}`; Figur des Hauses `{"figur", "figur_name", "schild", "figur_art": "mundbilder"}`; Bildfigur der Ablage dieselben Felder und dazu `figur_ablage` (Zeichenkette) und `figur_fassung`; Person alle Felder der Bildfigur der Ablage mit `figur_art == "person"`, dazu `figur_bereit` (Pfad von `bereit.mp4` als Zeichenkette) und `kennzeichen == "KI-generiert"`; lässt sich eine Figur der Ablage nicht holen oder vorbereiten: `{"grund": "figur_nicht_bereit"}` bzw. `{"grund": "person_nicht_bereit"}` und kein Feld `figur`.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_lippen.py -q -p no:cacheprovider`
Expected: FAIL mit `ModuleNotFoundError`.

- [ ] **Step 3: `workers/lippen.py` schreiben**

Modulkopf im Stil von `spaces/video/regie/katalog/laura_client.py`: was das Modul tut und welche Grenzen gelten (nur `http://127.0.0.1:<port>`, keine Weiterleitung, kein Proxy aus der Umgebung, die Antwort ist fremde Eingabe, keine Funktion wirft).

- `standbild_argumente`: `["ffmpeg", "-y", "-loglevel", "error", "-i", str(bereit), "-frames:v", "1", "-vf", "scale=640:640", str(ziel)]`.
- `vorbereiten_argumente` nach dem Test; hinter dem Filter `"-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart"`, dazu `"-map", "0:v:0", "-sn", "-dn", "-map_chapters", "-1"`.
- `ton_stueck` schneidet mit `wave` auf ganze Abtastwerte, ohne Neukodierung, und kappt am Ende der Datei.
- `Lippen.clip`: Fenster unter `FENSTER_MIN_S` oder über dem Rest von `max_s` geben `None`. Schlüssel des Speichers ist die SHA-256-Prüfsumme der Bytes des Tonstücks. Tonstück und Ergebnis entstehen in einem temporären Ordner; nur ein angenommenes Ergebnis wird atomar an `lippen_pfad(...)` gelegt, danach `lippen_begrenzen`. Die Sperrdatei liegt in `video_figuren.ablage()` (bzw. `wurzel`) und wird mit `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY)` angelegt.
- Logzeilen: nur feste Wörter, Fehlerklasse, Status, Sekunden.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_lippen.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/workers/lippen.py spaces/marketing/workers/tests/test_lippen.py
git commit -m "feat(marketing): Lippen-Baustein, vorbereiten, Tonstueck, Lauf mit Sperre und Speicher"
```

---

### Task 7: Komposition, Figur mit Clip und Kennzeichen

**Files:**
- Modify: `claw/video_slides.py`, `video_werkbank/vorlagen/erklaer.css`, `video_werkbank/vorlagen/hoch.css`
- Test: `claw/tests/test_video_figur_person.py` (neu); unverändert grün: `claw/tests/test_video_komposition_gleich.py`, `test_video_takt_figur.py`, `test_video_hoch_ohne_figurbeschriftung.py`, `test_video_takt_komposition.py`

**Interfaces:**
- Produces:
  - `figur_von(erklaer: dict | None) -> dict[str, Path]`: `figur_dateien(erklaer["figur"], Path(erklaer["figur_ablage"]), erklaer["figur_fassung"])`, wenn beide Felder Zeichenketten sind, sonst `figur_dateien(erklaer.get("figur"))`; `{}` ohne `erklaer`.
  - `figur_fenster(plan: list[Schritt], dauer_s: float, erklaer: dict | None) -> list[tuple[int | None, float, float]]`: `(Index des Schritts ab 1 oder None für den Rahmen, start_s, dauer_s)`. Der Eintrag für den Rahmen (`(None, 0.0, dauer_s)`) steht genau dann darin, wenn `komposition` die Figur des Rahmens groß zeichnet; die Bedingung (heute: `figur_gross`, kein Schritt der Vorlage `ausgaenge`, die Figur hat Bilder) wandert dafür in eine gemeinsame Hilfsfunktion, die beide rufen. Dazu kommt, mit und ohne Takt, je ein Eintrag für jeden Schritt der Vorlage `avatar`, der die Figur zeichnet. Ohne `erklaer` oder ohne Bilder der Figur: `[]`.
  - Feld `erklaer["figur_clip"]` (ohne Takt) und `Schritt.felder["figur_clip"]` (Schritt der Vorlage `avatar` im Takt): Dateiname nach `LIPPEN_NAME = re.compile(r"lippen-\d{1,2}\.mp4")`, neben der HTML-Datei.
  - Feld `erklaer["kennzeichen"]`: nicht leere Zeichenkette, höchstens 40 Zeichen.
  - Spur des Figur-Clips: `FIGUR_CLIP_SPUR = 6`.

- [ ] **Step 1: Die Tests schreiben**

```python
ERKLAER = {"firma": "Acme", "titel": "Thema", "stufe": "", "stufe_nr": None, "stufen": 0,
           "figur": "tux", "figur_name": "Tux", "figur_gross": True}

def test_ohne_neue_felder_wie_bisher(szene, plan, marke):
    alt = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer=dict(ERKLAER))
    assert "figurclip" not in alt and "kennzeichen" not in alt

def test_figur_clip_im_rahmen(szene, plan, marke):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "figur_clip": "lippen-0.mp4"})
    assert ('<video class="figurclip" muted playsinline src="lippen-0.mp4" data-start="0.000" '
            'data-duration="8.000" data-track-index="6"></video>') in html
    assert html.count("figur_zu.png") == 1          # die Bilder bleiben darunter

@pytest.mark.parametrize("name", ["../x.mp4", "lippen-1.mov", "clip-1.mp4", 7, "lippen-1.mp4\" onerror=\"x"])
def test_figur_clip_nur_schlichter_name(szene, plan, marke, name):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "figur_clip": name})
    assert "figurclip" not in html

@pytest.mark.parametrize("format_", ["quer", "hoch"])
def test_kennzeichen_in_jedem_format(szene, plan, marke, format_):
    html = video_slides.komposition({**szene, "format": format_}, plan, marke, "ton.wav", 8.0,
                                    erklaer={**ERKLAER, "kennzeichen": "KI-generiert"})
    assert html.count('<div class="kennzeichen">KI-generiert</div>') == 1

def test_kennzeichen_wird_maskiert(szene, plan, marke):
    html = video_slides.komposition(szene, plan, marke, "ton.wav", 8.0, erklaer={**ERKLAER, "kennzeichen": "<b>"})
    assert '<div class="kennzeichen">&lt;b&gt;</div>' in html
```

Dazu:
- `test_kennzeichen_auch_ohne_grosse_figur`: `figur_gross=False`: das Kennzeichen steht trotzdem da.
- `test_figur_clip_im_takt_schritt`: hochkant im Takt, ein Schritt der Vorlage `avatar` mit `felder["figur_clip"] = "lippen-2.mp4"`: das `<video class="figurclip">` steht in der Figur dieses Schritts mit `data-start` und `data-duration` des Schritts; ein zweiter `avatar`-Schritt ohne das Feld hat keines.
- `test_figur_fenster`: `figur_gross` ohne `avatar`-Schritt: `[(None, 0.0, dauer_s)]`; nicht groß und kein `avatar`-Schritt: `[]`; `figur_gross`, aber ein Schritt der Vorlage `ausgaenge`: kein Eintrag für den Rahmen; zwei `avatar`-Schritte (einmal mit, einmal ohne Takt): je ein Eintrag mit Index und Zeiten des Schritts; große Figur im Rahmen und ein `avatar`-Schritt: beide Einträge; ohne `erklaer` oder ohne Bilder der Figur: `[]`.
- `test_fenster_und_komposition_einig`: für jede der Lagen oben zeichnet `komposition` die Figur des Rahmens genau dann groß (Klasse `figur-gross` an der Wurzel), wenn `figur_fenster` den Eintrag für den Rahmen liefert.
- `test_figur_von`: mit `figur_ablage` und `figur_fassung` kommen die Pfade aus dem Zwischenspeicher (drei PNG in `tmp_path` angelegt); ohne die Felder aus dem Repository; `figur_ablage` da, aber kein Satz im Ordner: `{}`.
- `test_css_hat_die_regeln`: `erklaer.css` enthält Regeln für `.figurclip` und `.kennzeichen`, `hoch.css` eine für `.hoch .kennzeichen`.

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_figur_person.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: `video_slides` und die zwei Stilblätter ändern**

- `_figur(klasse, clip=None)`: mit `clip = (name, start_s, dauer_s)` steht das `<video>` nach den drei Bildern in `.wippe`.
- `_erklaer_rahmen` und der Zweig `avatar` in `_inhalt` reichen den Clip durch; jede Stelle der Datei, die heute `figur_dateien(erklaer.get("figur"))` ruft, ruft `figur_von(erklaer)`.
- Das Kennzeichen hängt `_erklaer_rahmen` als letztes Element an, unabhängig von `beschriftung`.
- CSS: `.figurclip` füllt die Figur (`position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover`) und erbt ihre Rundung. `.kennzeichen` steht unten rechts im Bild, Schrift mindestens 22 px bei 1080 px Bildbreite, mit halb deckendem Grund, lesbar auf hellem und dunklem Grund; hochkant außerhalb der Zone der Untertitel (`video_untertitel`, Blöcke um `MITTE_Y` und `MITTE_Y_FIGUR`) und der Fortschrittsanzeige.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/claw/tests/test_video_figur_person.py spaces/marketing/claw/tests/test_video_komposition_gleich.py spaces/marketing/claw/tests/test_video_takt_figur.py spaces/marketing/claw/tests/test_video_hoch_ohne_figurbeschriftung.py spaces/marketing/claw/tests/test_video_takt_komposition.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/claw/video_slides.py spaces/marketing/video_werkbank/vorlagen/erklaer.css spaces/marketing/video_werkbank/vorlagen/hoch.css spaces/marketing/claw/tests/test_video_figur_person.py
git commit -m "feat(marketing): Figur mit Lippen-Clip und Kennzeichen in der Komposition"
```

---

### Task 8: Rendern, Lippen-Clips neben die Seite

**Files:**
- Modify: `workers/video_rendern.py`
- Test: `workers/tests/test_video_rendern.py`, `workers/tests/test_video_rendern_takt.py`

**Interfaces:**
- Consumes: `video_slides.figur_von`, `figur_fenster`, `LIPPEN_NAME` aus Aufgabe 7.
- Produces: `szene_rendern(szene, gesprochen, marke, ordner, ziel, auftrag_ordner=None, lippen=None) -> float`. `lippen` ist eine Funktion `(wav: Path, ab_s: float, dauer_s: float) -> Path | None` (etwa `lippen.Lippen(...).clip`). Je Fenster aus `figur_fenster` wird sie einmal gerufen; ein Pfad wird als `lippen-<i>.mp4` (`i` = Index des Schritts, `0` für den Rahmen) in den Ordner kopiert und als `figur_clip` gesetzt; `None` lässt das Fenster ohne Clip.

- [ ] **Step 1: Die Tests schreiben**

Im Stil der vorhandenen Tests der Datei (Renderer ersetzt, die Komposition wird aus dem Ordner gelesen):

| Test | Erwartung |
| --- | --- |
| `test_ohne_lippen_wie_bisher` | ohne `lippen` ist `index.html` Byte für Byte wie vor der Änderung (Vergleich mit einem Aufruf auf dem alten Weg im selben Test) |
| `test_lippen_fuer_grosse_figur` | Szene mit `erklaer.figur_gross`, `lippen` gibt eine Datei: gerufen genau einmal mit `(gesprochen.wav, 0.0, gesprochen.dauer_s)`; `lippen-0.mp4` liegt im Ordner; `index.html` enthält das `<video class="figurclip" ... src="lippen-0.mp4"` |
| `test_keine_grosse_figur_kein_lauf` | `figur_gross=False`: `lippen` wird nicht gerufen |
| `test_lippen_none_baut_mit_bildern` | `lippen` gibt `None`: kein `figurclip`, die drei Bilder der Figur liegen im Ordner, die Szene rendert |
| `test_lippen_wirft_nicht_durch` | `lippen` wirft `RuntimeError`: wie `None`, kein `RenderFehler` |
| `test_wert_aus_der_szene_zaehlt_nie` | `szene["erklaer"]["figur_clip"] = "lippen-9.mp4"` ohne `lippen`: kein `figurclip` in der Seite |
| `test_takt_je_avatar_schritt` (Datei `_takt`) | hochkant im Takt, zwei `avatar`-Schritte: `lippen` je Fenster aus `figur_fenster` einmal gerufen, mit Start und Dauer des Fensters; `lippen-<i>.mp4` je Schritt; `ablauf.json` unverändert zu einem Lauf ohne `lippen` |
| `test_figur_der_ablage_wird_kopiert` | `erklaer` mit `figur_ablage` und `figur_fassung` (drei PNG in `tmp_path`): die drei Bilder im Ordner stammen aus der Ablage |
| `test_echter_render_zeigt_clip` | nur wenn `video_rendern.eingerichtet()` (sonst übersprungen): ein 2-Sekunden-Testclip mit wechselnder Farbe (mit ffmpeg `testsrc` im Test erzeugt) als Lippen-Clip; aus dem fertigen MP4 zwei Bilder bei 0,5 s und 1,5 s: der Bereich der Figur unterscheidet sich zwischen beiden (mittlere Farbabweichung über 10 von 255) |

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_video_rendern.py spaces/marketing/workers/tests/test_video_rendern_takt.py -q -p no:cacheprovider -k "lippen or ablage or zaehlt_nie or echter_render"`
Expected: FAIL mit `TypeError: szene_rendern() got an unexpected keyword argument 'lippen'`.

- [ ] **Step 3: `szene_rendern` erweitern**

Die Fenster werden nach dem Zeitplan bestimmt und vor dem Schreiben der Komposition gefüllt. `erklaer` wird kopiert, bevor `figur_clip` gesetzt oder entfernt wird: ein `figur_clip` aus der Szene wird immer zuerst entfernt (wie `clip_name`). Ein vorhandenes `lippen-<i>.mp4` im Ordner wird vor dem Kopieren gelöscht. Zeigt `test_echter_render_zeigt_clip`, dass der Renderer das Video in der Figur nicht zeichnet, hält der Helfer an und meldet es mit dem Befund (BLOCKED), statt eine andere Einbettung zu erfinden.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_video_rendern.py spaces/marketing/workers/tests/test_video_rendern_takt.py -q -p no:cacheprovider`
Expected: PASS; im Bericht steht, ob `test_echter_render_zeigt_clip` lief oder übersprungen wurde.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/workers/video_rendern.py spaces/marketing/workers/tests/test_video_rendern.py spaces/marketing/workers/tests/test_video_rendern_takt.py
git commit -m "feat(marketing): Renderer setzt Lippen-Clips in die grosse Figur"
```

---

### Task 9: Arbeiter, Figur aus dem Setup, Warten, Hinweise, Aufräumen

**Files:**
- Modify: `workers/werkbank_arbeiter.py`
- Test: `workers/tests/test_werkbank_arbeiter_figur.py` (neu); unverändert grün: `test_werkbank_arbeiter.py`, `test_werkbank_arbeiter_takt.py`, `test_werkbank_arbeiter_kurzform.py`, `test_werkbank_arbeiter_motive.py`

**Interfaces:**
- Consumes: `video_setup.werte`, `lippen.figur_felder`, `lippen.adresse`, `lippen.erreichbar`, `lippen.max_s`, `lippen.Lippen`, `WerkbankApi.figur_bild`, `figur_clip`, `personen`, `video_figuren.personen_aufraeumen`, `szene_rendern(..., lippen=)`.
- Produces:
  - `erklaer_rahmen(werk: dict, zeile: dict, figur: dict | None = None) -> dict | None`: ohne `figur` wie heute; mit `figur` (Ergebnis von `figur_felder`) kommen `figur`, `figur_name`, `schild` und, wenn vorhanden, `figur_ablage`, `figur_fassung`, `figur_art`, `kennzeichen` daraus. Ein `figur`-Wörterbuch ohne den Schlüssel `figur` heißt: keine Figur.
  - Sätze: `SATZ_LIPPEN_WARTET = "Die Lippen-Bewegung für die Figur der Marke läuft gerade nicht. Das Video wartet."`, `SATZ_PERSON_NICHT_BEREIT = "Der Clip der Figur lässt sich gerade nicht holen oder nicht vorbereiten. Das Video wartet."`, `SATZ_LIPPEN_AUSGEFALLEN = "Eine Szene zeigt die Figur ohne Lippen-Bewegung, weil der Lauf scheiterte."`, `SATZ_LIPPEN_GEKAPPT = "Eine Szene zeigt die Figur teils ohne Lippen-Bewegung, weil die Obergrenze je Szene erreicht war."`
  - `PERSONEN_ABSTAND_S = 3600`, `PERSONEN_FEHLER_ABSTAND_S = 600`.
  - `ein_durchlauf(..., lippen_bereit=None, figur_felder=None, personen=None)`: einspritzbar für Tests; Vorgaben sind die echten Funktionen.

- [ ] **Step 1: Die Tests schreiben**

Im Stil von `test_werkbank_arbeiter.py` (falsche API, falsches Sprechen und Rendern):

| Test | Erwartung |
| --- | --- |
| `test_ohne_setup_wie_heute` | Werk ohne `setup`: `figur_felder` wird nicht gerufen, `szene["erklaer"]` gleicht dem heutigen Wörterbuch, `rendern` bekommt kein `lippen` |
| `test_figur_aus_dem_setup` | Setup mit einer Bildfigur der Ablage: `erklaer` trägt Kennung, Name, Schild, `figur_ablage`, `figur_fassung` |
| `test_ohne_figur_im_setup` | Setup mit „ohne Figur“: `erklaer` trägt keine nutzbare Figur, die Szene entsteht |
| `test_figur_einmal_je_werk_und_durchlauf` | zwei Szenen desselben Werks in einem Durchlauf: `figur_felder` läuft einmal |
| `test_person_wartet_ohne_laufzeit` | Figur ist eine Person, `lippen_bereit` gibt `False`: Ergebnis `wartet`, `sprechen` nie gerufen, Hinweis `SATZ_LIPPEN_WARTET` genau einmal je Werk und Tag (zweiter Durchlauf am selben Tag meldet nichts) |
| `test_person_wartet_ohne_clip` | `figur_felder` gibt `{"grund": "person_nicht_bereit"}`: `wartet`, kein Sprechen, Hinweis `SATZ_PERSON_NICHT_BEREIT` |
| `test_bildfigur_nicht_bereit_baut_ohne_figur` | `{"grund": "figur_nicht_bereit"}`: die Szene entsteht ohne Figur, kein Warten |
| `test_person_baut_mit_lippen` | Laufzeit bereit: `rendern` bekommt `lippen=` (aufrufbar), `erklaer["kennzeichen"] == "KI-generiert"`, `erklaer["figur_art"] == "person"` |
| `test_ausfall_nach_dem_sprechen` (Review Focus 1) | das falsche `rendern` ruft `lippen(...)`, das `None` gibt und einen Ausfall zählt: die Szene wird als Clip gemeldet, `sprechen` lief genau einmal, Hinweis `SATZ_LIPPEN_AUSGEFALLEN`; ein weiterer Durchlauf spricht diese Szene nicht noch einmal |
| `test_gekappt_meldet_hinweis` | der Zähler `gekappt` ist nach dem Rendern 1: Hinweis `SATZ_LIPPEN_GEKAPPT`, Szene gemeldet |
| `test_behaltener_ton_ohne_laufzeit` | Szene wird aus behaltenem Ton neu gerendert, Laufzeit nicht bereit: kein Warten; `rendern` bekommt `lippen=`, und es wird nicht gesprochen |
| `test_aufraeumen_stuendlich` (Review Focus 2) | `personen` gibt eine Menge: `personen_aufraeumen` läuft beim ersten Durchlauf und erst nach 3600 Sekunden wieder (über `jetzt`); gibt `personen` `None`: kein Aufräumen, neuer Versuch nach 600 Sekunden |
| `test_setup_nicht_lesbar_bleibt` | `setup` ist `{"nicht_lesbar": True}`: Verhalten wie heute (`SATZ_SETUP_NICHT_LESBAR`), `figur_felder` nicht gerufen |
| `test_logzeilen_ohne_kennung` | in `caplog` steht weder die Kennung der Figur noch der Name der Person |

- [ ] **Step 2: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_werkbank_arbeiter_figur.py -q -p no:cacheprovider`
Expected: FAIL.

- [ ] **Step 3: Den Arbeiter anschließen**

- Die Figur eines Werks wird je Durchlauf höchstens einmal festgestellt und am Lauf (`_Lauf`) gemerkt, Schlüssel ist der Auftrag.
- Die Prüfung „Person, aber Laufzeit nicht bereit“ und „Clip nicht bereit“ steht bei `_setup_wartet`, vor jedem Weg zum Sprechen; für eine Szene aus behaltenem Ton (`wieder`) gilt sie nicht.
- Hinweise über `_tag_hinweis`, Schlüssel `lippen_wartet_<Jahr>_<Monat>_<Tag>`, `person_nicht_bereit_...`, `lippen_ausgefallen_...`, `lippen_gekappt_...`.
- `_format_und_figur` und `_figur_gross_fuer` nehmen dieselbe Figur wie der Render (über `video_slides.figur_von`).
- `c.rendern(...)` bekommt `lippen=` nur, wenn die Figur eine Person ist; alle anderen Aufrufe bleiben wie heute, damit vorhandene Ersatz-Funktionen in Tests weiter passen.
- Das Aufräumen läuft am Anfang von `ein_durchlauf`, mit eigenem Zeitstempel im Prozess-Gedächtnis des Moduls (wie die Liste der Konto-Stimmen), und wirft nie.

- [ ] **Step 4: Tests laufen lassen**

Run: `python -m pytest spaces/marketing/workers/tests/test_werkbank_arbeiter_figur.py spaces/marketing/workers/tests/test_werkbank_arbeiter.py spaces/marketing/workers/tests/test_werkbank_arbeiter_takt.py spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter_motive.py -q -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/workers/werkbank_arbeiter.py spaces/marketing/workers/tests/test_werkbank_arbeiter_figur.py
git commit -m "feat(marketing): Arbeiter nimmt die Figur der Marke aus dem Setup und baut Personen mit Lippen-Bewegung"
```

---

### Task 10: Schalter, Ausroll-Liste mit Messlauf, Gesamtlauf

**Files:**
- Modify: `claw/scripts/marketing-dienste-starten.ps1` (nur Kommentar und eine auskommentierte Zeile in der Umgebung des Werkbank-Arbeiters; die Datei hat Windows-Zeilenenden, sie bleiben), `video_werkbank/README.md` (ein Abschnitt)
- Create: `docs/operations/2026-12-24-avatar-lippen-ausrollen.md`
- Test: `claw/tests/test_dienst_waechter.py`, `claw/tests/test_starter_sperre.py` bleiben grün

- [ ] **Step 1: Startskript**

Hinter der Zeile mit `WERKBANK_KONTO_STIMMEN_ARTEN` bzw., wenn sie fehlt, hinter der Zeile mit `WERKBANK_STIMME`:

```
                  # Lippen-Bewegung fuer Personen-Figuren: nur wenn die Lippen-Laufzeit am selben Rechner laeuft.
                  # Ohne die Zeile ist der Baustein aus; Videos einer Marke mit einer Person als Figur warten dann.
                  # WERKBANK_LIPPEN_URL = 'http://127.0.0.1:8901'
```

Prüfen, dass das Skript weiter fehlerfrei gelesen wird: `[System.Management.Automation.Language.Parser]::ParseFile(...)` meldet 0 Fehler.

- [ ] **Step 2: `docs/operations/2026-12-24-avatar-lippen-ausrollen.md` schreiben**

Im Stil von `docs/operations/2026-12-16-video-setup-je-marke-ausrollen.md`. Abschnitte:

1. **Was sich ändert, sobald der Arbeiter neu startet** (auch ohne Personen): Marken mit Setup bekommen ihre Figur aus dem Setup. „Ohne Figur“ wirkt erstmals, hochgeladene Bildfiguren erscheinen erstmals. Vor dem Ausrollen je Marke nachsehen, was im Setup steht (eine lesende Abfrage, Wortlaut in der Liste).
2. **Messlauf** (vor dem Einschalten des Bausteins; braucht das Zeichen der Koordination und ein freies Zeitfenster, weil die Laufzeit die Docker-VM mit anderen Diensten teilt): Clip mit `lippen.vorbereiten` erzeugen; zwei Läufe mit 8 und 30 Sekunden Ton; je Lauf Dauer und tiefster Stand von freiem Speicher und Swap der VM (alle 5 Sekunden gelesen); Abbruch, wenn frei unter 300 MB und Swap unter 1 GB fällt oder nach 20 Minuten. Tabelle zum Eintragen. Entscheidung danach: dauerhaft laufen lassen, Zeitfenster oder Umbau der Laufzeit.
3. **Reihenfolge**: Migration 121 mit Probe in einer Transaktion mit ROLLBACK auf der echten Datenbank und `verify_121`; API am Mini-PC und am PC; Arbeiter. Jeder Schritt mit dem Zeichen, an dem man den Erfolg sieht.
4. **Einschalten**: die Zeile `WERKBANK_LIPPEN_URL` im Startskript, Neustart des Arbeiters. Die Laufzeit startet der Betreiber oder die Koordination, nie der Arbeiter.
5. **Vor der ersten Person**: Einwilligung liegt vor (bei einer anderen Person schriftlich); der Clip zeigt das Gesicht von vorn, ruhig, 10 bis 20 Sekunden, höchstens 48 MB.
6. **Zurück**: Zeile entfernen und Arbeiter neu starten (Videos mit Personen warten); die Figur im Setup der Marke umstellen; 121 bleibt stehen (additiv). Nie 117 ohne danach 118 und 121.
7. **Ungeprüft am echten Rechner**: Hochladen von 48 MB über den Weg zum Mini-PC; Aussehen der Lippen bei einem Alltagsclip; Lage des Kennzeichens in einem echten Video; ein Widerruf von Anfang bis Ende.
8. **Bekannte Reste**: Lippen nur in der großen Figur; kein Deckel über das ganze Video; der Zuschnitt findet das Gesicht nicht selbst; fertige Videos bleiben nach einem Widerruf; die Video-Regie ist nicht angeschlossen (Schnittstelle im Entwurf).

- [ ] **Step 3: Abschnitt in `video_werkbank/README.md`**

Kurz: was eine Personen-Figur ist, die Dateien im Zwischenspeicher, die zwei Einstellungen (`WERKBANK_LIPPEN_URL`, `WERKBANK_LIPPEN_MAX_S`), das Verhalten beim Warten und Scheitern (die Tabelle aus dem Entwurf), Verweis auf die Ausroll-Liste.

- [ ] **Step 4: Berührte Tests und Gesamtlauf**

Run: `python -m pytest spaces/marketing/claw/tests/test_dienst_waechter.py spaces/marketing/claw/tests/test_starter_sperre.py -q -p no:cacheprovider`
Expected: PASS.

Danach, nur wenn mindestens 6 GB Arbeitsspeicher zugesagt werden können und kein anderer schwerer Lauf läuft: `python -m pytest spaces/marketing -q -p no:cacheprovider --basetemp <Ordner auf dem Systemlaufwerk>`. Im Bericht: Zahlen, und zu jedem Fehlschlag, ob die Datei von diesem Zweig berührt wird. Legt der Lauf Ordner im Arbeitsbaum an (`git status`), werden sie entfernt.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/claw/scripts/marketing-dienste-starten.ps1 spaces/marketing/video_werkbank/README.md docs/operations/2026-12-24-avatar-lippen-ausrollen.md
git commit -m "docs(marketing): Schalter, Ausroll-Liste und Messlauf fuer Personen-Figuren mit Lippen-Bewegung"
```

---

## Nicht in diesem Plan

- Der Messlauf selbst, jeder Lauf in der Lippen-Laufzeit, Merge, Push und Ausrollen: jeweils erst auf das Wort des Betreibers.
- Anschluss der Video-Regie (`spaces/video/regie/werkzeuge/bauen.py`): die Sitzung der Video-Regie, nach der Schnittstelle im Entwurf.
- Stimm-Aufnahmen für geklonte Stimmen: eigener Entwurf und eigener Plan.
- Umbau der Lippen-Laufzeit im privaten Repository.
