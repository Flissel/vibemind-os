# Kurzvideo-Konzept Version 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Das Kurzvideo-Konzept bekommt Version 2: wörtlicher Sprechtext, bis zu drei Bilder je Abschnitt mit Wortanker, Folien mit wörtlichen Feldern. Prüfprogramm, Vektoren, Kopie im Marketing, Skill, Seite und Bauanleitungen ziehen nach.

**Architecture:** Eine reine Prüfdatei (`kurzvideo_lesen.py`, nur Standardbibliothek, ASCII) ist die Quelle der Wahrheit für die Form; sie liegt byte-gleich beim Rowboat-Dienst und im Marketing. Der Skill beschreibt dieselbe Form dem Agenten, seine Seitenvorlage zeichnet sie. Nichts wird ausgerollt.

**Tech Stack:** Python 3 (pytest), eine JSON-Vektordatei, Markdown-Skill mit eingebettetem HTML und JavaScript (Tests führen das Skript mit Node aus).

**Spec:** `docs/superpowers/specs/2026-12-23-kurzvideo-im-takt-design.md` (Abschnitte „Konzept Version 2“, „Prüfprogramm“, „Skill, Seite und Bauanleitung“), aufbauend auf `docs/superpowers/specs/2026-12-22-kurzvideo-nach-konzept-design.md`.

## Global Constraints

- Arbeitsbaum `C:\Users\User\ClaudeWork\wt-kurzform-schnitt`, Zweig `cc/kurzvideo-werkbank`. Kein Push, kein Zusammenführen, kein Ausrollen, kein `bauen.ps1`, kein Neustart, keine Datenbank, kein Netz, kein bezahlter Aufruf.
- Öffentliches Repository: „Betreiber“ schreiben; keine Namen von Personen, Marken, Kunden, Rechnern; kein Stimm-, Bild- oder Videodienst beim Namen in neuen Texten. Keine Schlüssel ausgeben, keine `.env` lesen.
- Fremde uncommittete Änderungen nicht anfassen. Committen nur per Pfad (`git add <pfad>`, `git commit -- <pfad>`), nie `commit -a`, nie `git stash`. Conventional Commits, letzte Zeile `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- `kurzvideo_lesen.py`: genau eine Datei, nur Standardbibliothek, keine Importe aus dem Repo, keine Ein-/Ausgabe, Quelle reines ASCII (Umlaute als `\uXXXX`), `pruefen` wirft nie.
- Je Abschnitt höchstens ein Fehlersatz, er beginnt mit `Abschnitt <n>: `. Je Feld der obersten Ebene höchstens ein Satz.
- Die Fehlersätze dieses Plans gelten wörtlich (in der Quelle mit `\u`-Escapes).
- Tests laufen so (aus dem Arbeitsbaum): `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <dateien> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/claude/kv2-<aufgabe>`. Python-Mehrzeiler nicht per `python -c` in der Bash; eine Skriptdatei schreiben.
- Keine schweren Läufe (kein Render, kein Sprech-Dienst, kein Gesamtlauf der Tests).

## Review Focus

- Ein `bei`, dessen Wörter in `sagt` zweimal vorkommen: gemeint ist das erste Vorkommen hinter dem Beginn des Bildes davor (Test in Task 2).
- `sagt` mit Leerraum am Rand oder mehreren Leerzeichen: Wörter zählen nach `str.split()`, Anfang und Ende nach `str.strip()` (Test in Task 1).
- `bei` nur aus Satzzeichen („–“, „…“): ein Satz, kein Absturz (Test in Task 2).
- Ein Konzept der Version 1: genau ein Satz, keine Folgefehler (Test in Task 1).
- Texte in `weitere` und `felder` mit Zeilenumbruch, U+0000 oder falschem Typ (Zahl, Liste, `null`): ein Satz, kein Absturz (Tests in Task 1 und 2).

---

### Task 1: Prüfprogramm Version 2 (Wortlaut, Folienfelder, Länge)

**Files:**
- Modify: `spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py`
- Modify: `spaces/rowboat/tests/kurzvideo_vektoren.json`
- Modify: `spaces/rowboat/tests/test_auftraege_kurzvideo.py`

**Interfaces:**
- Produces (Konstanten, von Task 2 bis 4 benutzt): `VERSION = 2`, `WORTE_MIN, WORTE_MAX = 3, 30`, `WORTE_JE_10S_MIN, WORTE_JE_10S_MAX = 18, 32`, `ZEILE_MAX, PUNKT_MAX, ZAHL_MAX = 60, 80, 12`, `PUNKTE_MIN, PUNKTE_MAX = 2, 5`, `WERKBANK_ORDNER = "auftrag"`, `FOLIEN_FELDER = {"titel": ("zeile", "unterzeile"), "zahl": ("zahl", "einheit", "erklaerung"), "zitat": ("zitat", "von"), "stichpunkte": ("ueberschrift", "punkte")}`, `FELD_MAX = {"zeile": 60, "unterzeile": 60, "zahl": 12, "einheit": 60, "erklaerung": 80, "zitat": 80, "von": 60, "ueberschrift": 60}`. `ZEIGT_MIN` und `ZEIGT_MAX` entfallen.
- Produces: `pruefen(objekt) -> list[str]` und `lesen(html, kl)` mit unveränderter Signatur.

Regeln (zusätzlich zu Version 1, alles Übrige bleibt):

1. `version`: `2`. Ist sie `1` (auch `1.0`), gibt `pruefen` genau `["Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."]` zurück und prüft nichts weiter. Jeder andere Wert: `"version" muss die Zahl 2 sein.`
2. `sagt`, in dieser Reihenfolge nach der bestehenden Längenprüfung:
   - Wörter `len(sagt.split())` außerhalb 3 bis 30: `"sagt" muss 3 bis 30 Wörter haben, nicht <n>.`
   - erstes Zeichen von `sagt.strip()` ist weder `str.isupper()` noch `str.isdigit()` noch eines aus `"„“»«'‘([`: `"sagt" muss mit einem Großbuchstaben, einer Ziffer oder einem Anführungszeichen beginnen.`
   - `sagt.strip()` endet, nach Abschneiden schließender Zeichen aus `"“”„’')»«` am Ende, nicht auf `.`, `!` oder `?`: `"sagt" muss auf ".", "!" oder "?" enden.`
3. `bild: "bild"`: `schlagwort` ist freiwillig (der Satz `"schlagwort" fehlt; …` entfällt).
4. `datei`, nach der Formprüfung: liegt sie im Ordner `auftrag` (erster Teil gleich `WERKBANK_ORDNER`): `"datei" darf nicht im Ordner "auftrag" liegen; der gehört der Werkbank.`
5. `folie`: erlaubte Schlüssel `sagt, bild, folie, felder` (`zeigt` gibt es nicht mehr). Nach der bestehenden Prüfung von `folie`:
   - `felder` kein Objekt: `"felder" muss ein Objekt mit den Texten der Folie sein.`
   - ein Schlüssel, den `FOLIEN_FELDER[folie]` nicht nennt: `"felder" kennt bei "folie": "<folie>" kein "<k>".`
   - in der Reihenfolge von `FOLIEN_FELDER[folie]`, jedes Feld ist Pflicht: Text mit 1 bis `FELD_MAX[k]` Zeichen (Mindestlänge ohne Rand, Höchstlänge roh), sonst `"felder": "<k>" muss 1 bis <max> Zeichen lang sein.`; `punkte`: Liste mit 2 bis 5 Texten von je 1 bis 80 Zeichen, sonst `"felder": "punkte" muss eine Liste mit 2 bis 5 Texten von je 1 bis 80 Zeichen sein.`
6. Einzeilig: Die bestehende Prüfung (`"<k>" muss einzeilig sein …`) gilt auch für jeden Text in `felder` (auch jeden Punkt; `<k>` ist der Feldname).
7. Länge, als letzter Satz von `_abschnitte`, nur wenn `sekunden` gültig ist und bis dahin kein Satz zu `abschnitte` oder einem Abschnitt entstand: Wortzahl aller `sagt` außerhalb `kleinst = (s * 18 + 5) // 10` bis `groesst = (s * 32 + 5) // 10`: `Für <s> Sekunden braucht das Konzept <kleinst> bis <groesst> Wörter in "sagt", nicht <n>.`

- [ ] **Step 1: Vektoren auf Version 2 bringen**

`basis` neu: `version` 2, `sekunden` 30, 8 Abschnitte, zusammen 60 bis 90 Wörter, jeder `sagt` ein ganzer Satz; alle vier Bildarten; bei `bild` und `clip` je einmal `datei` und einmal `motiv`; ein `bild` ohne `schlagwort`; zwei Folien (`zahl` und `stichpunkte`) mit vollständigen `felder`. Noch kein `weitere` (kommt in Task 2). Thema und Texte frei erfunden und neutral (wie bisher: Wasser sparen).

Jeden der 124 Fälle durchgehen: Fälle, deren Regel bleibt, behalten Namen und Aussage (wo nötig `aenderung` an die neue Basis anpassen, sodass der ERSTE Satz weiter der gemeinte ist); Fälle zu `zeigt` werden zu Fällen der `felder`; `bild_ohne_schlagwort` wird gültig; `version_2` wird zu `version_1` (ungültig, `fehler_enthaelt`: `alte Form (Version 1)`) und `version_3` (ungültig, `"version" muss die Zahl 2 sein.`). Die Fälle `sekunden_*_mit_*` prüfen weiter die Zahl der Abschnitte: Wo die neue Wortgrenze den ersten Satz verdrängen würde, die `sagt` der Änderung so wählen, dass die Wortzahl passt.

Neue Fälle (Namen verbindlich): `sagt_2_woerter`, `sagt_31_woerter`, `sagt_klein_am_anfang`, `sagt_ziffer_am_anfang` (gültig), `sagt_anfuehrung_am_anfang` (gültig), `sagt_ohne_satzende`, `sagt_ende_mit_anfuehrung` (gültig), `sagt_leerraum_am_rand` (gültig), `datei_ordner_auftrag`, `folie_zeigt_gibt_es_nicht`, `felder_fehlt`, `felder_kein_objekt`, `felder_fremdes_feld`, `felder_titel_ohne_unterzeile`, `felder_zahl_13_zeichen`, `felder_erklaerung_81`, `felder_zitat_ohne_von`, `felder_punkte_einer`, `felder_punkte_sechs`, `felder_punkt_leer`, `felder_punkt_zahl`, `felder_zeilenumbruch`, `worte_zu_wenige`, `worte_zu_viele`, `worte_untere_grenze` (gültig, genau `kleinst`), `worte_obere_grenze` (gültig, genau `groesst`), `version_1`, `version_3`.

- [ ] **Step 2: Tests anpassen und ergänzen (`test_auftraege_kurzvideo.py`)**

`test_vektoren_vollstaendig`: die neuen Namen in die Pflichtliste, entfallene Namen heraus. `test_basis_zeigt_alle_bildarten_und_beide_quellen`: `sekunden == 30`. Dazu:

```python
def test_version_1_ist_genau_ein_satz():
    objekt = copy.deepcopy(BASIS)
    objekt["version"] = 1
    objekt["abschnitte"][0]["sagt"] = "kurz"
    assert kv.pruefen(objekt) == ["Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."]


def _kurz(a):
    """Abschnitt mit drei Woertern und ohne weitere Bilder (deren "bei" sonst nicht mehr im Satz stuende)."""
    return {k: w for k, w in a.items() if k != "weitere"} | {"sagt": "Eins zwei drei."}


def test_wortgrenzen_folgen_den_konstanten():
    assert (kv.WORTE_MIN, kv.WORTE_MAX) == (3, 30)
    assert (kv.WORTE_JE_10S_MIN, kv.WORTE_JE_10S_MAX) == (18, 32)
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"] = [_kurz(a) for a in objekt["abschnitte"]]
    fehler = kv.pruefen(objekt)
    assert fehler == ['F\u00fcr 30 Sekunden braucht das Konzept 54 bis 96 W\u00f6rter in "sagt", nicht 24.']


def test_wortsatz_schweigt_bei_abschnittsfehlern():
    objekt = copy.deepcopy(BASIS)
    objekt["abschnitte"] = [_kurz(a) for a in objekt["abschnitte"]]
    objekt["abschnitte"][2]["sagt"] = "eins zwei drei."
    fehler = kv.pruefen(objekt)
    assert len(fehler) == 1 and fehler[0].startswith("Abschnitt 3: ")


def test_folienfelder_decken_die_vier_folien():
    assert set(kv.FOLIEN_FELDER) == set(kv.FOLIEN)
    for felder in kv.FOLIEN_FELDER.values():
        assert all(k == "punkte" or k in kv.FELD_MAX for k in felder)
```

Die Liste in `test_pruefen_wirft_nie` um `{"version": 2, "abschnitte": [{"sagt": 3, "bild": "folie", "felder": 3}, {"sagt": "A b c.", "bild": "folie", "folie": "stichpunkte", "felder": {"punkte": [None, 3]}}]}` ergänzen.

- [ ] **Step 3: Tests laufen lassen, sie scheitern**

Run: `… -m pytest spaces/rowboat/tests/test_auftraege_kurzvideo.py -q …`
Expected: FAIL (u. a. `test_version_1_ist_genau_ein_satz`, die neuen Vektoren).

- [ ] **Step 4: `kurzvideo_lesen.py` auf Version 2 bringen**

Die Regeln 1 bis 7 oben umsetzen; Kopfkommentar der Datei auf Version 2 und den Stand bringen (VENDORING-REGEL: „liegt byte-gleich beim Rowboat-Dienst und im Marketing, später auch bei Sales“). Die Folienfelder dürfen `video_slides` nicht importieren; die Grenzen stehen als Konstanten hier.

- [ ] **Step 5: Tests laufen lassen, sie bestehen**

Run: wie Step 3. Expected: PASS, auch `test_quelle_ist_ascii_und_ohne_fremde_importe`.

- [ ] **Step 6: Commit**

```bash
git add spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py spaces/rowboat/tests/kurzvideo_vektoren.json spaces/rowboat/tests/test_auftraege_kurzvideo.py
git commit -m "feat(rowboat): Kurzvideo-Konzept Version 2 - Wortlaut, Folienfelder, Wortzahl" -- spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py spaces/rowboat/tests/kurzvideo_vektoren.json spaces/rowboat/tests/test_auftraege_kurzvideo.py
```

Hinweis: `test_kurzvideo_skill.py` wird nach dieser Aufgabe rot (Skill und Beispiel stehen noch auf Version 1); das behebt Task 4. Nicht in dieser Aufgabe anfassen.

---

### Task 2: Mehrere Bilder je Abschnitt (`weitere`, `bildfolge`)

**Files:**
- Modify: `spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py`
- Modify: `spaces/rowboat/tests/kurzvideo_vektoren.json`
- Modify: `spaces/rowboat/tests/test_auftraege_kurzvideo.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `WEITERE_MAX = 2`, `WEITERE_BILDER = ("avatar", "bild", "clip")`, `BEI_MAX = 60`, `MOTIVE_MAX = 20`.
- Produces: `bildfolge(abschnitt: dict) -> list[int] | str`. Vorbedingung: `abschnitt["sagt"]` ist Text, `abschnitt.get("weitere")` fehlt oder ist eine Liste von Objekten. Ergebnis: das Startwort (ab 0, Zählung nach `sagt.split()`) je Bild, erstes immer 0, streng steigend, Länge `1 + len(weitere)`; oder ein Fehlersatz ohne Präfix. Wirft bei erfüllter Vorbedingung nie. Die Werkbank (Plan B) ruft genau diese Funktion.

Regeln:

1. `weitere` ist erlaubt bei `avatar`, `bild`, `clip`, nicht bei `folie` (dort greift der bestehende Satz `"weitere" ist bei "bild": "folie" nicht erlaubt.`). Keine Liste mit 1 bis 2 Einträgen: `"weitere" muss eine Liste mit 1 bis 2 Bildern sein.`
2. Je Eintrag, `<nr>` ist die Bildnummer im Abschnitt (erster Eintrag: 2). Der erste Verstoß zählt, Sätze mit Präfix `<nr>. Bild: `:
   - kein Objekt: `<nr>. Bild: muss ein Objekt sein.`
   - `bild` nicht in `WEITERE_BILDER`: `<nr>. Bild: "bild" muss einer von avatar, bild oder clip sein.`
   - Schlüssel außerhalb von `avatar: (bild, bei)`, `bild: (bild, bei, datei, motiv)`, `clip: (bild, bei, datei, motiv, bewegung)`: `<nr>. Bild: "<k>" ist bei "bild": "<art>" nicht erlaubt.`
   - ein Text mit Zeilenumbruch oder Steuerzeichen: `<nr>. Bild: "<k>" muss einzeilig sein (kein Zeilenumbruch, kein Steuerzeichen).`
   - Quelle wie am Abschnitt (dieselben Funktionen und Sätze wie bei `bild` und `clip`, ohne `schlagwort` und `unterzeile`), Satz mit dem Präfix davor.
   - `bei` da, aber kein Text mit 1 bis 60 Zeichen: `<nr>. Bild: "bei" muss 1 bis 60 Zeichen lang sein.`
3. Danach `bildfolge(a)`; ein Fehlersatz von dort ist der Satz des Abschnitts.
4. `bildfolge`: `n = len(sagt.split())`, `m` Bilder.
   - Manche weiteren Bilder tragen `bei`, andere nicht: `Entweder nennen alle weiteren Bilder "bei" oder keines.`
   - Ohne `bei`: `m > n`: `<m> Bilder brauchen mindestens <m> Wörter; "sagt" hat <n>.`; sonst Start von Bild `k` ist `(2 * k * n + m) // (2 * m)`.
   - Mit `bei`: Wörter vergleichen als `wort.strip(RAND).casefold()` mit `RAND` = die Zeichen `. , ; : ! ? " ' ( ) [ ] „ “ ” ‚ ‘ ’ » « … – — -`. Hat `bei` danach kein nicht-leeres Wort: `"bei" im <nr>. Bild nennt kein Wort.` Gesucht wird die kleinste Stelle `i` größer als der Start des Bildes davor, an der die Wörter von `sagt` ab `i` den Wörtern von `bei` gleichen. Keine Stelle: `"bei" im <nr>. Bild nennt Wörter, die in "sagt" dahinter nicht vorkommen.`
5. Zählungen in `_abschnitte` (wie bisher nur, wenn kein Satz zur Anzahl entstand; Reihenfolge: Clips, Motive, dann die Wortzahl aus Task 1):
   - Clips mit `bewegung` zählen auch in `weitere`; Satz wie bisher.
   - Motive (jedes `motiv`, am Abschnitt und in `weitere`) mehr als 20: `"abschnitte" hat <n> Motive; erlaubt sind höchstens 20.`
   - Die Wortzahl-Prüfung aus Task 1 schweigt auch, wenn einer dieser beiden Sätze entstand.

- [ ] **Step 1: Vektoren ergänzen**

`basis` bekommt an einem `bild`-Abschnitt `weitere` mit zwei Einträgen samt `bei` und an einem `avatar`-Abschnitt `weitere` mit einem Eintrag ohne `bei`. Neue Fälle (Namen verbindlich): `weitere_bei_folie`, `weitere_leer`, `weitere_drei`, `weitere_kein_objekt`, `weitere_bild_folie`, `weitere_schlagwort`, `weitere_bild_beides`, `weitere_bild_keines`, `weitere_clip_ohne_bewegung`, `weitere_clip_eigen` (gültig), `weitere_avatar` (gültig), `weitere_zeilenumbruch`, `bei_leer`, `bei_61`, `bei_zahl`, `bei_nur_teils`, `bei_nicht_im_satz`, `bei_vor_dem_bild_davor`, `bei_nur_satzzeichen`, `bei_gross_klein_und_satzzeichen` (gültig), `bei_zweites_vorkommen` (gültig), `drei_bilder_auf_drei_woertern` (gültig), `motive_21`, `clips_vier_mit_weitere`.

- [ ] **Step 2: Tests ergänzen**

Pflichtliste in `test_vektoren_vollstaendig` erweitern; `test_basis_zeigt_alle_bildarten_und_beide_quellen` verlangt zusätzlich einen Abschnitt mit `weitere` samt `bei` und einen ohne `bei`. Dazu:

```python
@pytest.mark.parametrize("sagt, weitere, erwartet", [
    ("Eins zwei drei vier fuenf sechs.", [], [0]),
    ("Eins zwei drei vier fuenf sechs.", [{"bild": "avatar"}], [0, 3]),
    ("Eins zwei drei vier fuenf.", [{"bild": "avatar"}], [0, 3]),
    ("Eins zwei drei vier fuenf sechs sieben acht.", [{"bild": "avatar"}, {"bild": "avatar"}], [0, 3, 5]),
    ("Kundendaten, Vertraege, Gehaelter.", [{"bild": "avatar"}, {"bild": "avatar"}], [0, 1, 2]),
    ("Dein Team nutzt laengst KI, heimlich.", [{"bild": "avatar", "bei": "Heimlich"}], [0, 5]),
    ("Erst die Daten, dann die Daten der Kunden.", [{"bild": "avatar", "bei": "die Daten"},
                                                   {"bild": "avatar", "bei": "die daten"}], [0, 1, 4]),
])
def test_bildfolge(sagt, weitere, erwartet):
    a = {"sagt": sagt, "bild": "avatar"}
    if weitere:
        a["weitere"] = weitere
    assert kv.bildfolge(a) == erwartet


@pytest.mark.parametrize("sagt, weitere, teil", [
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "vier"}], "dahinter nicht vorkommen"),
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "Eins"}], "dahinter nicht vorkommen"),
    ("Eins zwei drei.", [{"bild": "avatar", "bei": "\u2013 \u2026"}], "nennt kein Wort"),
    ("Eins zwei drei vier.", [{"bild": "avatar", "bei": "zwei"}, {"bild": "avatar"}], "Entweder nennen alle"),
])
def test_bildfolge_fehler(sagt, weitere, teil):
    ergebnis = kv.bildfolge({"sagt": sagt, "bild": "avatar", "weitere": weitere})
    assert isinstance(ergebnis, str) and teil in ergebnis
    assert not ergebnis.startswith("Abschnitt")


def test_bildfolge_der_basis_steigt_streng():
    for a in BASIS["abschnitte"]:
        folge = kv.bildfolge(a)
        assert isinstance(folge, list) and folge[0] == 0
        assert folge == sorted(set(folge)) and len(folge) == 1 + len(a.get("weitere", []))
        assert folge[-1] < len(a["sagt"].split())
```

`test_pruefen_wirft_nie` um `{"version": 2, "abschnitte": [{"sagt": "A b c.", "bild": "avatar", "weitere": [None, 3, {"bild": "bild", "bei": 3, "motiv": None}]}]}` ergänzen.

- [ ] **Step 3: Tests laufen lassen, sie scheitern** (`kv.bildfolge` fehlt).

- [ ] **Step 4: `weitere`, `bildfolge` und die Zählungen umsetzen** (Regeln 1 bis 5). `bildfolge` und die neuen Konstanten im Kopfkommentar unter „Oeffentlich“ nennen.

- [ ] **Step 5: Tests laufen lassen, sie bestehen**

Run: `… -m pytest spaces/rowboat/tests/test_auftraege_kurzvideo.py -q …` Expected: PASS.

- [ ] **Step 6: Commit** (dieselben drei Dateien, per Pfad): `feat(rowboat): Kurzvideo-Konzept Version 2 - bis zu drei Bilder je Abschnitt mit Wortanker`

---

### Task 3: Kopie des Prüfprogramms im Marketing

**Files:**
- Create: `spaces/marketing/workers/kurzvideo_lesen.py` (byte-gleiche Kopie der Quelle nach Task 2)
- Create: `spaces/marketing/workers/tests/test_kurzvideo_lesen_kopie.py`

**Interfaces:**
- Consumes: die Quelle nach Task 2 und `spaces/rowboat/tests/kurzvideo_vektoren.json`.
- Produces: `from spaces.marketing.workers import kurzvideo_lesen` mit `pruefen`, `bildfolge`, `lesen` und den Konstanten; Plan B importiert so.

- [ ] **Step 1: Test schreiben** (Muster: `spaces/marketing/workers/tests/test_konzept_lesen_kopie.py`)

```python
def test_kopie_byte_gleich():
    assert KOPIE.read_bytes() == QUELLE.read_bytes()


def test_kopie_ist_importierbar():
    from spaces.marketing.workers import kurzvideo_lesen
    assert kurzvideo_lesen.VERSION == 2
    assert kurzvideo_lesen.bildfolge({"sagt": "Eins zwei drei vier.", "bild": "avatar",
                                      "weitere": [{"bild": "avatar"}]}) == [0, 2]


@pytest.mark.parametrize("fall", FAELLE, ids=[f["name"] for f in FAELLE])
def test_kopie_besteht_die_vektoren(fall):
    # dieselbe Anwendung der Aenderungen wie in spaces/rowboat/tests/test_auftraege_kurzvideo.py (_anwenden)
    fehler = kurzvideo_lesen.pruefen(_anwenden(BASIS, fall["aenderung"]))
    assert (fehler == []) is fall["gueltig"], fehler
    if not fall["gueltig"] and "fehler_enthaelt" in fall:
        assert fall["fehler_enthaelt"] in fehler[0], fehler
```

`_anwenden` in die Testdatei übernehmen (20 Zeilen, keine Importe über Space-Grenzen in Tests).

- [ ] **Step 2: Test läuft rot** (Kopie fehlt). **Step 3: Datei kopieren** (Bytes, kein Editor: `cp`). **Step 4: Test läuft grün**, dazu `test_konzept_lesen_kopie.py`.

- [ ] **Step 5: Commit**: `feat(marketing): Kopie des Kurzvideo-Pruefprogramms mit Gleichheitstest`

---

### Task 4: Skill und Seite auf Version 2

**Files:**
- Modify: `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md`
- Modify: `spaces/rowboat/tests/test_kurzvideo_skill.py`

**Interfaces:**
- Consumes: Konstanten und `pruefen` aus Task 1 und 2.
- Produces: `SKILL.md` mit Version 2; das Beispiel der Vorlage ist die Eingabe für die Bauanleitungs-Tests in Task 5 (30 Sekunden, 8 Abschnitte, `bauanleitung: "Bauanleitungen/Schnelles-Reel"`).

Festlegungen:

- Die sieben Überschriften und ihre Reihenfolge bleiben. Kein Name eines Dienstes, kein Markenname.
- `## Datenblock`: `version` 2; `sagt` ist der Wortlaut („wörtlich das, was gesprochen wird; die Werkbank ändert kein Wort“), mit allen Grenzen aus Task 1 (3 bis 30 Wörter, Anfang, Ende); Wortzahl zur Länge als Regel `sekunden × 1,8` bis `sekunden × 3,2` mit den Beispielen für 20, 30, 45, 60 und 90 Sekunden (36 bis 64, 54 bis 96, 81 bis 144, 108 bis 192, 162 bis 288); Tabelle der Bildarten mit `weitere` und ohne Pflicht-Schlagwort bei `bild`; `weitere` und `bei` mit einem Beispiel; Folien mit `felder` je Art und ihren Längen; höchstens 20 Motive; `datei` nie im Ordner `auftrag`.
- `## Bildart wählen`: neue Regel zum Takt: „Wechselt das Bild im Satz, nenne mit `bei` das Wort, mit dem das neue Bild beginnt. Ohne `bei` verteilt die Werkbank die Bilder gleichmäßig über die Wörter.“ und „Ein Bild darf auf einem einzigen Wort stehen; spar dir das für Aufzählungen.“
- `## Vor dem Abschluss`: zwei neue Punkte: Wörter gezählt (je Abschnitt und zusammen), jedes `bei` steht wörtlich in seinem `sagt`.
- Beispiel der Vorlage: gültig nach Version 2, 30 Sekunden, 8 Abschnitte, alle vier Bildarten, `datei` und `motiv`, genau ein Clip mit `bewegung` (aus einem Motiv, an Stelle 2), erster Abschnitt `avatar`, ein Abschnitt mit zwei `weitere` samt `bei`, einer mit einem `weitere` ohne `bei`, eine Folie `zahl`, eine Folie `stichpunkte`.
- Skript der Seite: Spalte „Bildart“ nennt die Bildart jedes Bildes untereinander; Spalte „Was zu sehen ist“ zeichnet zuerst das erste Bild wie bisher, dann je weiterem Bild eine Zeile `ab »<bei>«: ` bzw. ohne `bei` `dann: `, gefolgt von `Figur`, `Datei: …`, `Motiv: …` und bei Clips `Bewegung: …`. Eine Folie zeigt ihre Art und ihre Felder (`punkte` mit ` · ` verbunden). Die Fußzeile zählt Clips auch in `weitere`. Alles weiter über `textContent`, nie `innerHTML`.
- `test_laenge`: Grenze 24000, Kommentar: Version 2 beschreibt mehr Form; der Lader kennt keine Grenze.

- [ ] **Step 1: Tests anpassen und ergänzen**

Bestehende Tests an Version 2 anpassen (`test_beispiel_ist_gueltig`: 30 Sekunden, 8 Abschnitte, dazu `any("weitere" in a …)` mit und ohne `bei`; `test_zahlen_im_skill_folgen_dem_pruefprogramm`: `ZEIGT_*` heraus, dafür `f"{kv.WORTE_MIN} bis {kv.WORTE_MAX} Wörter"`, `f"höchstens {kv.MOTIVE_MAX} Motive"`, `str(kv.BEI_MAX)`, jedes Feld aus `kv.FOLIEN_FELDER` als `` `<feld>` `` und für `s` in 20, 30, 45, 60, 90 der Text `f"{s} s {(s*18+5)//10} bis {(s*32+5)//10}"` in einer eigenen Wort-Liste neben der bestehenden Abschnitts-Liste). Neu:

```python
def test_wortlaut_und_bildfolge_stehen_im_skill():
    text = " ".join(_ohne_vorlage().split())
    assert "die Werkbank ändert kein Wort" in text
    assert "nenne mit `bei` das Wort" in text
    assert "`auftrag`" in _punkt("datei")
    schluss = " ".join(_abschnitt("## Vor dem Abschluss").split())
    assert "Wörter gezählt" in schluss and "`bei`" in schluss


def test_vorlage_zeichnet_weitere_bilder(tmp_path):
    # mit dem bestehenden Helfer, der das Skript der Vorlage mit Node gegen den DOM-Ersatz ausfuehrt
    ausgabe = _zeichnen(tmp_path, _beispiel())
    assert "ab \u00bb" in ausgabe and "dann: " in ausgabe


def test_fusszeile_zaehlt_clips_in_weitere(tmp_path):
    daten = _beispiel()
    daten["kurzvideo"]["abschnitte"][0]["weitere"] = [
        {"bild": "clip", "motiv": "Ein Glas Wasser auf einem Tisch", "bewegung": "Wasser schwappt, Kamera ruhig"}]
    assert "2 Clip-Stellen." in _zeichnen(tmp_path, daten)
```

(`_zeichnen` steht für den Weg, den `test_vorlage_zeichnet_das_beispiel` und `test_fusszeile_zaehlt_eigene_clips_extra` schon gehen; den vorhandenen Helfer benutzen oder aus ihnen herausziehen.)

- [ ] **Step 2: Tests laufen rot.** **Step 3: `SKILL.md` umschreiben** (Datenblock, Bildart wählen, Vorlage samt Beispiel und Skript, Vor dem Abschluss). **Step 4: Tests laufen grün**

Run: `… -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py spaces/rowboat/tests/test_auftraege_kurzvideo.py -q …`
Expected: PASS bis auf die Tests der Muster-Bauanleitung, die am Beispiel hängen (`test_muster_bauanleitung_passt_zu_den_grenzen`, `test_muster_bauanleitung_einstieg_ist_figur_clips_an_der_frage`): die repariert Task 5. Im Bericht die roten Namen nennen.

- [ ] **Step 5: Commit**: `feat(rowboat): Skill Kurzvideo-Konzept auf Version 2 - Wortlaut, Bildfolge, Folienfelder`

---

### Task 5: Bauanleitungen

**Files:**
- Create: `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Schnelles-Reel.md`
- Modify: `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Erklaer-Reel.md`
- Modify: `spaces/rowboat/tests/test_kurzvideo_skill.py`

**Interfaces:**
- Consumes: das Beispiel der Vorlage aus Task 4 (`Bauanleitungen/Schnelles-Reel`, 30 Sekunden, 8 Abschnitte).

Festlegungen:

- `Schnelles-Reel.md`, dieselben sieben Überschriften wie das Erklär-Reel (`# Schnelles Reel`, `## Wofür`, `## Aufbau`, `## Bildfolge`, `## Bewegtbild`, `## Ton`, `## Nicht`), ohne Namen, Marken und Beispiele aus echten Videos:
  - Wofür: Eine Aussage in 20 bis 40 Sekunden, Hochformat, schnell geschnitten.
  - Aufbau: Einstieg mit der Überraschung (ein Satz), zwei bis drei Sätze Zuspitzung, die Wendung, ein Satz Abschluss mit dem nächsten Schritt; 6 bis 10 Abschnitte, jeder ein kurzer ganzer Satz.
  - Bildfolge: „alle 2 bis 3 Sekunden ein Bildwechsel“; im Schnitt knapp zwei Bilder je Satz, also an den meisten Abschnitten ein `weitere` mit `bei`; eine Aufzählung bekommt ein Bild je Wort; Bilder als `motiv`, natürlich, ohne Text im Bild; höchstens eine Folie; Einstieg immer als Figur.
  - Bewegtbild: „Höchstens 1 Clip-Stelle, an der Zuspitzung, nie am Einstieg.“
  - Ton: kurze Sätze, direkte Anrede, zwischen den Sätzen Luft; keine Begrüßung, kein Abspann.
  - Nicht: keine Kundennamen, keine Versprechen, die das Wissen nicht deckt, keine Folie am Einstieg.
- `Erklaer-Reel.md`: Die Zeile „- Keine Übergangseffekte zwischen Szenen.“ entfällt. Unter `## Wofür` bleibt die Länge. Sonst nichts ändern.
- Tests: Die Tests der Muster-Bauanleitung laufen für beide Dateien (parametrisiert über Datei und Überschriften). Der Vergleich mit dem Beispiel der Vorlage (`sekunden / abschnitte` im Takt, Einstieg Figur, Clip an Stelle 2) gilt für die Bauanleitung, die das Beispiel nennt (`Schnelles-Reel`); dafür misst er den Wechsel je BILD: `sekunden / Anzahl der Bilder` (Abschnitte plus `weitere`) liegt im genannten Takt. Für das Erklär-Reel bleibt die Prüfung, dass sein Takt in den Grenzen je Abschnitt liegt. Neu: `test_erklaer_reel_verbietet_keine_blenden` (das Wort „Übergangseffekte“ kommt nicht mehr vor) und `test_schnelles_reel_nennt_die_bildfolge` (`weitere`, `bei`, „2 bis 3 Sekunden“ im Abschnitt Bildfolge).
- `test_bauen_kopiert_den_skill` bleibt unverändert grün: `bauen.ps1` kopiert weiter keine Bauanleitungen.

- [ ] **Step 1: Tests anpassen und ergänzen.** **Step 2: Tests laufen rot.** **Step 3: Dateien schreiben.** **Step 4: Tests laufen grün**

Run: `… -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py spaces/rowboat/tests/test_auftraege_kurzvideo.py spaces/marketing/workers/tests/test_kurzvideo_lesen_kopie.py spaces/marketing/workers/tests/test_konzept_lesen_kopie.py -q …`
Expected: PASS, kein roter Test.

- [ ] **Step 5: Commit**: `feat(rowboat): Bauanleitung Schnelles Reel, Erklaer-Reel ohne Blendenverbot`
