# Vorbild-Übernahme Stufe 2, Teil A: zweite Klasse der Suche – Bauplan

**Ziel:** Der Vorbilder-Dienst an der Zentrale findet je freigeschalteter Marke zusätzlich Erklärvideos (Querformat, 240
bis 900 s), führt sie als eigene Klasse in Zustand, Fundseite, Kandidaten, Liste und Auswahl-Datei und bleibt für
Kurzvideos, wie er ist.

**Entwurf:** `docs/superpowers/specs/2026-12-26-vorbild-uebernahme-stufe-2-nachtrag.md`, Teil A (bindend), dazu
„Fehlerfälle“, „Tests“, „Ausrollen“. Wo der Nachtrag schweigt, gilt `2026-12-25-vorbild-uebernahme-design.md`.

**Ort:** `spaces/rowboat/deploy/headless/vorbilder/` und `skills/vorbilder/SKILL.md`, Tests unter `spaces/rowboat/tests/`.
Keine neue Python-Datei im Dienst (`test_vorbilder_dockerfile` hält die Modul-Liste fest).

**Tests:** von der Wurzel des Arbeitsbaums, ohne Netz, Docker, echte Dienste oder CLI:
`PYTHONDONTWRITEBYTECODE=1 <venv>/python.exe -m pytest spaces/rowboat/tests/test_vorbilder_*.py
spaces/rowboat/tests/test_headless_deploy.py -q -p no:cacheprovider --basetemp /c/Users/User/ClaudeWork/pt-vbu/stufe2-a`.
Ausgangsstand `29dbaa7a`: 535 bestanden, 2 übersprungen.

## Festlegungen des Baus (Nachtrag: „Dem Bau überlassen“)

- **Klassen:** `REEL = "reel"`, `ERKLAERVIDEO = "erklaervideo"`, `FORMATE = (REEL, ERKLAERVIDEO)` in `vorbilder_ablage.py`;
  dort auch Länge, Bildlage und Tonspuren je Klasse. Suchfilter und Suchfenster je Klasse im Dienst.
- **Vorsatz:** `VORSATZ_ERKLAER = "*erklaer:"`, vor dem Schlüssel des Satzes in `laeufe.gesucht` (`*erklaer:de:<satz>`)
  und vor dem Satz in `Suchstand.saetze`. Ein Suchsatz aus dem Profil kann nie mit `*` beginnen (`themen_lesen` streift
  `-`, `*` und Leerzeichen vorn ab), ein Schlüssel der Kurzvideos beginnt immer mit `de:` oder `en:`; beides bleibt so
  eindeutig, und alte Einträge gelten als Kurzvideo.
- **Grund je Marke:** bleibt ein Satz je Suchstand. Bricht der Lauf ab, bekommt jede Marke, deren geplante Suchen
  (gleich welcher Klasse) nicht alle drankamen, den Satz des Abbruchs. Der Satz nennt die Klasse, wenn der Abbruch erst in
  der zweiten Klasse kam.
- **Zähler der zweiten Klasse:** zählt Suchaufrufe (wie die Tagesgrenze, also auch den zweiten Versuch). Ein zweiter
  Versuch, der die 2 überschritte, geht nicht hinaus und gilt als Störung (der Lauf bricht ab wie bei jeder Störung).
- **Aufnahme:** Plätze für Erklärvideos werden zuerst vergeben (höchstens 3 offene, höchstens die freien der 10), danach
  die Kurzvideos mit dem Rest. Sonst füllten die Kurzvideos die 10 fast immer allein.
- **Fundseite:** jeder Eintrag bekommt nach „Thema:“ die Zeile `Klasse: Kurzvideo · Länge 0:42` bzw. `Klasse:
  Erklärvideo · Länge 10:05`. Ausgewählte bleiben gemeinsam unter „Ausgewählt“; Vorschläge für Erklärvideos stehen unter
  `## Vorschläge: Erklärvideos` (nur wenn es welche gibt). Die Tabelle der Suchsätze zeigt die zweite Klasse als
  `<satz> (Erklärvideo)`; der Kopf zählt nur Kurzvideo-Sätze als „Themen durchsucht“ und nennt die zweite Klasse
  daneben.
- **Liste im Chat:** trägt wie die Kandidaten `format` (der feldgenaue Test der Liste wird dafür angepasst).

## Aufgaben

### 1. Klassen und Filter (`vorbilder_ablage.py`)

- `brauchbar(v: Video, sprache: str, format: str = REEL) -> bool`; Konstanten `FORMATE`, `SEKUNDEN` (je Klasse),
  `TONSPUREN` (je Klasse). `SEKUNDEN_MIN/MAX` entfallen (nur hier benutzt).
- Tests (`test_vorbilder_ablage.py`): `test_brauchbar_erklaervideo` (239/240, 900/901, Hochformat, Quadrat, `zxx`, fehlende
  Tonspur, `de-AT`, Aufrufe je Sprache), `test_brauchbar` bleibt.

### 2. `Fund.format`, Fassung 2, Umstellung (`vorbilder_ablage.py`)

- `Fund.format: str = REEL` (letztes Feld), `FASSUNG = 2`, `nimm_auf(marke, videos, jetzt, format=REEL)`.
- `laden`: liest `fassung == 1` vor der Prüfung der Fassung, baut im Speicher die Fassung 2 (`format: "reel"` je Fund),
  prüft sie wie jede Datei; erst dann `zustand.json.fassung-1` (nur wenn dort nichts liegt) und Ersetzen der Datei.
  Scheitert eines davon (`OSError`): `AblageFehler("Die Datenablage ist nicht lesbar.")`, gesperrt, Datei unberührt.
  Eine Fassung 1, die auch umgestellt nicht passt, ist beschädigt wie heute (ohne Sicherung).
- `_fund` lehnt ein unbekanntes `format` ab.
- Tests: `test_fassung_1_wird_umgestellt`, `test_umstellung_laesst_vorhandene_sicherung_stehen`,
  `test_umstellung_ohne_sicherung_scheitert_wie_unlesbar`, `test_umstellung_ersetzen_scheitert`,
  `test_kaputte_fassung_1_ist_beschaedigt`, `test_nimm_auf_mit_format`; in `test_falsche_form_gilt_als_beschaedigt`
  wird `fassung=2` bewusst zu `fassung=1`/`3` (Fassung 2 ist jetzt gültig, 1 wird umgestellt), dazu unbekanntes Format.

### 3. Suchzählung je Klasse (`vorbilder_ablage.py`)

- `zaehle_suche(marke, satz, jetzt, format=REEL)`, `aelteste_zuerst(marke_saetze, format=REEL)`,
  `_satzname(satz, format)` mit `VORSATZ_ERKLAER`.
- Tests: `test_zaehlung_je_klasse` (Schlüssel, gemeinsame Tagesmenge), `test_aelteste_zuerst_je_klasse`.

### 4. Suchfilter Dauer (`vorbilder_youtube.py`)

- `YouTube.suchen(satz, seit, dauer="short")`, nur `short` und `medium` (sonst `ValueError`).
- Tests (`test_vorbilder_youtube.py`): `test_suche_mittellang`, `test_suche_unbekannte_dauer`.

### 5. `VORBILDER_ERKLAER` (`server.py`)

- `Einstellungen.erklaer: frozenset[str] = frozenset()`, `_erklaer_aus(umgebung, marken)`; Kurzname, der nicht in
  `VORBILDER_MARKEN` steht, ist `StartFehler`.
- Tests (`test_vorbilder_server.py`): `test_erklaer_einstellung`, `test_start_verweigert_fremde_erklaer_marke`.

### 6. Suchlauf mit zweiter Klasse (`server.py`)

- Konstanten `SUCHFENSTER = {REEL: 21 Tage, ERKLAERVIDEO: 28 Tage weniger 1 s}` (nachgearbeitet: nie länger als die Aufbewahrung), `SUCHDAUER`, `ERKLAER_SUCHEN_MAX = 2`.
- `Treffer` je `(marke, satz, format)`; `_durchsuchen(paare, zweite, jetzt, anfang) -> (treffer, abbruch, unvollstaendig)`:
  erst alle Kurzvideo-Sätze (älteste zuerst), dann die zweite Klasse (älteste zuerst, je Marke höchstens 2 Aufrufe,
  Zähler im Speicher); ein Abbruch lässt die zweite Klasse ausfallen. `_eine_suche(marke, satz, format, seit, zeit, ...)`.
- `_uebernehmen`: Filter je Klasse, `Suchstand.saetze` mit Vorsatz für die zweite Klasse.
- Tests: `test_zweite_klasse_nach_den_kurzvideos`, `test_zweite_klasse_hoechstens_zwei_je_marke`,
  `test_zweite_klasse_aus_heisst_kein_aufruf`, `test_zweite_klasse_aelteste_zuerst`,
  `test_abbruch_laesst_zweite_klasse_ausfallen`, `test_tagesgrenze_gilt_fuer_beide`,
  `test_zweiter_versuch_ueber_der_grenze_geht_nicht_hinaus`, `test_suchfenster_je_klasse`, `test_erklaervideo_filter`,
  `test_abbruch_in_der_zweiten_klasse`.

### 7. Aufnahme, Kandidat, Liste, Auswahl (`server.py`)

- `ERKLAER_OFFEN_MAX = 3`; `_kandidat` und `_liste` tragen `format`; `_auswahl_schreiben` schreibt `fund.format`.
- Tests: `test_hoechstens_drei_offene_erklaervideos`, `test_ja_grenze_gilt_fuer_beide_klassen`,
  `test_nummern_eine_folge_ueber_beide_klassen`, `test_auswahl_traegt_das_format`, `test_umstellung_im_dienst`;
  bewusst angepasst: `test_suchen_liefert_die_vereinbarte_form`, `test_liste` (Feld `format`).

### 8. Fundseite (`vorbilder_seite.py`)

- `_eintrag` mit Zeile „Klasse“, `seite_bauen` mit eigener Überschrift, `_kopf` und `_suchsaetze` kennen den Vorsatz.
- Tests (`test_vorbilder_seite.py`): `test_klasse_und_laenge`, `test_erklaervideos_eigene_ueberschrift`,
  `test_nur_erklaervideos_vorgeschlagen`, `test_suchsaetze_der_zweiten_klasse`, `test_kopf_zaehlt_beide_klassen`.

### 9. Texte (Werkzeuge, Skill, Aufgabe, README, compose)

- `BESCHREIBUNG_SUCHEN`, `BESCHREIBUNG_EINTRAGEN`, `BESCHREIBUNG_LISTE` nennen beide Klassen und die Urteils-Hinweise.
- `skills/vorbilder/SKILL.md` und `vorbilder/aufgabe.yaml` ebenso; „Erklärvideo“, nie das Wort für den Bereich, der die
  Skills baut.
- README des Headless-Deploys (Abschnitt Vorbilder) und Kommentar in `compose.yml`: `VORBILDER_ERKLAER` in
  `vorbilder.env`, nicht im Repo.
- Tests: `test_werkzeugliste` (Ergänzung), `test_vorbilder_skill.py` (Wortlaut der Aufgabe bewusst angepasst, neue
  `test_skill_nennt_beide_klassen`, `test_aufgabe_nennt_die_urteile_fuer_erklaervideos`), `test_headless_deploy.py`
  (`VORBILDER_ERKLAER` nicht in der Umgebung von compose, im README genannt).

### 10. Anleitung zum Ausrollen

- Neue Datei `docs/operations/2026-12-26-vorbild-uebernahme-stufe-2.md`, Abschnitt „Stufe 2, Teil A ausrollen“: Sicherung
  von `zustand.json`, schmaler Weg `bauen.ps1 -NurVorbilder` samt Vergleich, Aufgabe und Skill-Text von Hand ersetzen,
  `VORBILDER_ERKLAER` setzen, Rückweg mit `zustand.json.fassung-1`.

## Nicht in diesem Teil

Teil B (Übernahme am PC, `spaces/video/regie/…`), Ausrollen, echte Suchläufe.
