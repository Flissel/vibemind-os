# Erklärfilm Stufe 2, Machart Bildfilm: Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Regie baut neben dem Folienfilm einen Bildfilm: jede Szene ein Vollbild aus dem Bestand mit leichtem Zoom und höchstens einer Einblendung, und jeder Film aus Fachquellen trägt den Aufdruck „Entwurf · fachlich nicht geprüft“ und endet mit einer Quellenkarte.

**Architecture:** Der Auftrag bekommt eine Machart (`folien` wie heute, `bild` neu). Der Bildfilm hat eigene Grenzen und einen eigenen Bildplan je Szene; seine Bilder gibt der Betreiber als Ordner mit, sie stehen mit Prüfsumme als vierter Weg „Bestand“ im Bestellbuch. Gebaut wird er auf einem eigenen Weg aus Pillow und ffmpeg, nicht über die Folienvorlagen; das Ergebnis hat dasselbe Format wie ein Folien-Clip, damit Zusammenfügen, Prüfer und Bericht bleiben. Aufdruck und Quellenkarte entstehen in einem letzten Durchgang nach dem Zusammenfügen.

**Tech Stack:** Python 3, Pillow und numpy (beide vorhanden), ffmpeg (vorhanden), pytest, vorhandener MCP-Server der Regie über stdio.

**Spec:** `docs/superpowers/specs/2026-12-28-erklaerfilm-aus-fachquellen-design.md`, §5.2, §5.3 (nur „Stilvorlage im Skill“), §5.4 (nur `zoom`), §5.5, §7 (Stufe 2), §9 Punkt 3.

## Global Constraints

- Arbeitsbaum `C:/Users/User/ClaudeWork/wt-erklaerfilm-stufe-2`, Zweig `cc/erklaerfilm-stufe-2` (von `origin/master` `b1233d43`). Nirgendwo sonst schreiben. Der alte Zweig `cc/erklaerfilm-entwurf` wird nicht benutzt.
- Kein Push, kein Merge, kein Ausrollen, kein Dienststart.
- Kein Modellaufruf, kein Netz, keine Bestellung, keine bezahlte Stimme, weder in Tests noch durch den Bauenden. Nie eine `.env` oder Schlüsseldatei lesen.
- Keine Änderung an der Datenbank, keine Migration. Nichts unter `spaces/rowboat/rowboat`, keine Submodul-Zeiger.
- Das Repository ist öffentlich: keine Namen von Personen, Kunden oder Marken, keine Adressen, Nummern, Schlüssel, kein medizinisches Beispiel einer echten Marke. Beispiele heißen `firma-a`, „Muster GmbH“, „Leitfaden Beispiel 2024“; Bilder im Bestand heißen `werkbank-weit`, `werkbank-nah`, `regal`.
- Dateien einzeln vormerken. Nie `git add -A`, `commit -a`, `--no-verify`, `stash`, `reset`.
- Conventional Commits; letzte Zeile jeder Nachricht: `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- Texte für Menschen und Modell mit echten Umlauten; Kommentare und Docstrings im Stil der Nachbardatei (in `werkzeuge/`, `skills/` und `claw/` mit ae, oe, ue).
- Tests immer aus der Wurzel des Arbeitsbaums, nie mit `--env-file`:
  `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <pfad> -q --basetemp=C:/Users/User/AppData/Local/Temp/efb-pytest`
  Unten steht dafür kurz `PYTEST <pfad>`.
- Tests mit echtem ffmpeg rendern höchstens 3 Sekunden je Clip, laufen nacheinander und werden übersprungen, wenn ffmpeg fehlt (`shutil.which("ffmpeg") is None`). Vor dem ersten solchen Lauf freien Speicher messen; unter 6 GB frei nicht rendern.
- **Ein Auftrag ohne `--machart bild` und ohne Fachquellen bleibt, wie er ist.** Byte-gleich bleiben: die Golden-Dateien `video_texte_prompts_golden.json` und `steuerung_bestand_golden.json`; `LEERER_STAND`; die Schlüsselmengen von `vorgaben.json`, `stand.json` und `auftrag_lesen`; die Werkzeuglisten je Rolle; die Sätze von `_video_fehler` mit seinen Vorgaben; der Dateiname und die Aufrufe beim Zusammenfügen. Ein altes `lauf.json` ohne die neuen Felder lädt.
- **Ein Folienfilm mit Fachquellen ändert sich nur am Ende** (Aufdruck, Quellenkarte, Task 9).
- Nicht anfassen: `spaces/marketing/claw/video_slides.py`, die Vorlagen der Werkbank, `skills/stilblatt.py`, `skills/selektoren.py`, `skills/probe.py`, `skills/bildpruefung.py`, `skills/probe_inhalt.json`, `skills/huelle.py`. Grund: Jede Änderung dort macht die Bildprüfung aller Skills ungültig.
- `spaces/video/regie/README.md` bleibt bei höchstens 425 Zeilen (`test_regie_readme.py`, `ZEILEN_MAX`); die Grenze wird nicht angehoben.
- Kein Agenten-Werkzeug bekommt einen Pfad vom Modell. Das Modell nennt nur Namen aus der Bestandsliste.

## Review Focus

1. **Das Modell nennt ein Bild, das es nicht gibt, oder einen Namen mit Pfadzeichen** (`../x`, `C:\x`, leer, Großbuchstaben). Erwartet: abgelehnt mit einem Satz, kein Dateizugriff, der Stand bleibt. Tests in Task 3 und Task 5.
2. **Ein Bild im Bestand ist beim Bauen nicht mehr dasselbe wie beim Anlegen** (ersetzt, gelöscht, ein Byte geändert). Erwartet: Halt, der Satz nennt das Bild; kein anderes Bild rückt still nach. Tests in Task 2 und Task 8.
3. **Eine Einblendung trägt eine Zahl oder Aussage ohne Beleg.** Erwartet: abgelehnt wie ein Folientext; jede Einblendung steht im Quellenblatt. Tests in Task 5 und Task 11.
4. **Ein Film aus Fachquellen wird ohne Aufdruck fertig** (letzter Durchgang scheitert, Absturz dazwischen, Vertonung, Fortsetzen). Erwartet: Es bleibt keine Datei ohne Aufdruck unter dem Namen des Videos liegen, und `stand["video"]` steht erst nach dem letzten Durchgang. Tests in Task 9 und Task 11.
5. **Ein alter Lauf oder ein Folienfilm, dessen Prompt, Stand, Werkzeugliste oder Zusammenbau sich ändert.** Tests in Task 1, 4, 5 und 9.
6. **Ein Text passt nicht ins Bild** (Titel mit 60 Zeichen, Punkt der Tafel mit 60 Zeichen, vier lange Wörter, Zeichen ohne Glyphe). Erwartet: Die Schrift wird kleiner, nichts läuft über den Rand, kein Absturz. Test in Task 7.

## Festlegungen der Koordination

1. **Machart am Auftrag, nicht am Skill.** `Auftragsdaten.machart` ist `folien` (Vorgabe) oder `bild`; `neu --machart bild`. Grund: Wie `stimme` und `bildweg` entscheidet der Betreiber je Lauf; ein Skill kann für beide Macharten taugen.
2. **Grenzen des Bildfilms** (vom Betreiber angenommen, Entwurf §9 Punkt 3): 2 bis 4 Minuten, 6 bis 12 Szenen, 25 bis 80 Wörter je Szene; 2 bis 8 Sätze wie im Folienfilm. Die Grenzen des Folienfilms bleiben.
3. **Die festen Grenzen werden Parameter mit den heutigen Werten als Vorgabe**, in `_video_fehler`, `gliederung_lesen`, `gliederung_aus_konzept` und `szene_pruefen`. Grund: Eine zweite Kopie dieser Prüfungen würde auseinanderlaufen; mit Vorgaben bleibt jedes heutige Ergebnis gleich.
4. **Bildart.** Im Bildfilm hat jede Szene die Bildart `bild`; das Programm setzt sie, das Modell schreibt sie nicht. Grund: Zeile im Stand und Gliederung behalten ihr Feld, und `BILDARTEN` des Folienfilms bleibt unberührt.
5. **Bilder kommen in dieser Stufe nur aus dem Bestand.** `neu --bestand <ordner>` nennt einen Ordner mit `bestand.json` und den Bildern; mindestens 2, höchstens 24. Das Modell sieht je Bild `name` und `zeigt` und wählt mit `{"bestand": "<name>"}`. Grund: Stufe 2 bestellt nichts; und ein Mensch kann so einem Film eigene Bilder mitgeben.
6. **Der Bestand eines Laufs steht fest.** Beim Vorbereiten werden Namen, Beschreibung, Pfad und Prüfsumme in `vorgaben.json` abgelegt; beim Fortsetzen und beim Bauen müssen sie stimmen, sonst hält der Lauf. Grund: Der Film darf kein anderes Bild zeigen, als die Regie beschrieben bekam.
7. **Eintrag im Bestellbuch** (Buch bleibt Version 1): `weg: "bestand"`, `art: "bild"`, `zustand: "bestanden"`, `preis: 0`, `nummer: null`, `ladeversuche: 0`, `prompt`, `modell`, `grund` leer, `motiv` ist `sha256("bestand\n" + name)` mit 16 Hex-Zeichen, `datei` ist `medien/bestand-<name>.jpg`, `pruefsumme` die der abgelegten, zugerichteten Datei. Die neue Buch-Version kommt mit Stufe 3.
8. **Geprüft wird ein Bestandsbild nur auf Form:** lesbar, 16:9 mit `SEITEN_SPIEL`, mindestens `BREITE_MIN` breit, höchstens 20 MB, JPEG oder PNG. Keine Motiv- und keine Schriftprüfung. Grund: Der Betreiber hat es selbst hingelegt; die Prüfung für dunkle Bilder gehört zu Stufe 3.
9. **Bildplan je Szene:** `{"motiv": {"bestand": "<name>"}, "bewegung": "zoom", "einblendung": null | {...}}`. Einblendungen:
   - `{"art": "titel", "titel": "≤ 60", "unterzeile": "≤ 90"}`, nur in Szene 1;
   - `{"art": "wortreihe", "ab_satz": 0, "woerter": ["2 bis 4 Einträge, je ≤ 24 Zeichen"]}`;
   - `{"art": "tafel", "ab_satz": 0, "ueberschrift": "≤ 40", "punkte": ["1 bis 3 Einträge, je ≤ 60 Zeichen"]}`.
   Direkte Nachbarn zeigen nicht dasselbe Bild. `bildpaar`, `clip`, `bezug_auf_szene` und ein Motiv als Text werden mit einem Satz abgelehnt, der die spätere Stufe nennt.
10. **Zeitpunkte ohne Wortzeiten:** Ein Wort der Wortreihe wird hell, wo es im Sprechtext steht: im ersten Satz ab `ab_satz`, der es enthält (ohne Groß und Klein), bei `start_s + dauer_s * Position / Satzlänge`. Steht eines nicht im Text oder stimmt die Reihenfolge nicht, verteilen sich alle gleichmäßig vom Beginn des Satzes `ab_satz` bis eine Sekunde vor Szenenende. Punkt k der Tafel erscheint mit dem Beginn von Satz `ab_satz + 1 + k`, sonst gleichmäßig über den Rest. Der Titel steht von 0,4 s bis zum Ende des ersten Satzes, mindestens 3 s.
11. **Texte einer Einblendung gelten wie Folientext:** Jede Zahl darin braucht einen Beleg derselben Szene, und sie stehen im Quellenblatt.
12. **Eigener Bauweg.** Eine Szene des Bildfilms entsteht aus dem Bild, durchsichtigen Ebenen aus Pillow und einem ffmpeg-Aufruf (`zoompan`, `overlay`, Blenden), nicht über HyperFrames. Ausgabe wie `normal_argumente`: 1920×1080, 30 Bilder je Sekunde, libx264 yuv420p, AAC 48 kHz stereo. Grund: So bleiben die Folienvorlagen unberührt, und der Weg ist der, der beim Probefilm von Hand trug.
13. **Zoom:** von 1,0 auf 1,05 über die ganze Szene, das Bild vorher auf 3840×2160 vergrößert (sonst ruckelt `zoompan`). Szene blendet 0,35 s ein und aus; eine Ebene blendet 0,6 s ein.
14. **Ton vor Medien.** Im Bildfilm spricht der Schritt `bauen` erst alle offenen Szenen, holt dann die Bilder und baut dann. Grund: Ab Stufe 4 richtet sich die Länge der Clips nach dem Ton; die Reihenfolge steht jetzt schon.
15. **Aufdruck und Quellenkarte gelten für jeden Lauf mit Fachquellen, in beiden Macharten**, auch im Trockenlauf und bei einer Vertonung. Grund: Bis Stufe 5 gibt es keine Fachfreigabe im System; ohne Aufdruck sähe ein solcher Film fertig aus.
16. **Es entsteht nur die Datei mit Aufdruck.** Die Zwischendatei ohne Aufdruck wird nach dem letzten Durchgang gelöscht. Die Fassung ohne Aufdruck baut Stufe 5 aus den Szenen neu.
17. **Aufdruck:** Text „Entwurf · fachlich nicht geprüft“, unten links bei (60, Höhe − 62), 26 Punkt, weiß mit Deckkraft 150 auf einem dunklen Feld mit Deckkraft 110, über dem ganzen Film samt Karte.
18. **Quellenkarte:** 5 Sekunden, schwarz, ohne Ton (stille Tonspur), „Quellen“ und je Quelle eine Zeile `<herausgeber> (<jahr>): <titel>`, bei 70 Zeichen gekürzt, höchstens 6 Zeilen; bei mehr Quellen 5 Zeilen und „und N weitere, siehe Quellenblatt“. Sie hängt hinter dem fertig gemischten Film, damit auch keine Musik darunter liegt.
19. **Steuerungsfelder:** Der Bildfilm löst sie auf wie die Werkbank (`video_steuerung.aufloesen` mit den Werten der Marke) und gibt sie an `stil_werkbank.schreibvorgabe(mandant, steuerung)`. Der Betreiber kann je Lauf übersteuern: `neu --steuerung feld=wert`, wiederholbar. Das Modell setzt sie nie. Der Folienfilm bleibt ohne sie.
20. **Stilvorlage:** `stil.json` darf `bildstil` tragen (Form aus dem Entwurf). In dieser Stufe wird das Feld geprüft, und ein Bildfilm mit benanntem Skill verlangt es; Bauplan und Aussehen eines Skills (beides für Folien) gelten im Bildfilm nicht. Bestellt wird mit `bild_rahmen` und `clip_rahmen` erst ab Stufe 3.
21. **Schrift:** erst die Datei aus `VIDEO_REGIE_SCHRIFT`, dann Segoe UI unter Windows, dann DejaVu Sans, zuletzt `ImageFont.load_default(size=…)`. Grund: Im Repository liegt keine Schriftdatei, und ein Test darf nicht an einer fehlenden Schrift scheitern.
22. **Farben der Einblendungen sind fest:** Text (240, 244, 250), Akzent (255, 176, 92). Markenfarben bleiben offen (Entwurf §8).
23. **Anleitung:** eigene Datei `spaces/video/regie/BILDFILM.md`; in der README nur die neuen Schalter in bestehenden Zeilen.

## Abweichungen vom Entwurf

1. **Der Bildfilm entsteht nur aus dem eigenen Konzept der Regie, nicht aus `--konzept-pfad`.** Ein Konzept aus Rowboat hat 3 bis 5 Minuten und 8 bis 15 Szenen (`checkVideoKonzept`, Vertrag mit dem Fork). Der Anschluss ist Stufe 6.
2. **„Nachgebaut“ heißt in der Abnahme: dieselben Bilder, dieselbe Machart.** Die drei Szenen, die im Probefilm Clips waren, zeigen ihr Standbild mit Zoom. Die Texte schreibt die Regie neu (echter Lauf) oder es sind Mustertexte (Trockenlauf); der alte Ton wird nicht übernommen.
3. **Der Prüfer sieht im Bildfilm noch keine Bilder** (`--bildweg mcp` wird für `bild` abgelehnt). Er urteilt über Text, Bildwahl und Einblendung nach der Beschreibung. Grund: `standbilder` rechnet mit Folienschritten; ein eigener Weg ist klein, gehört aber nicht zur Abnahme dieser Stufe.
4. **`bildstil` wirkt in dieser Stufe noch nicht auf Bestellungen** (Festlegung 20).
5. **Der Aufdruck liegt auch über Folienfilmen aus Fachquellen** (Festlegung 15). Der Entwurf nennt ihn beim Zusammenbau, ohne die Machart einzuschränken.

## Dateien

Neu:

| Datei | Aufgabe |
| --- | --- |
| `spaces/video/regie/werkzeuge/bildfilm.py` | Grenzen je Machart, Bildplan lesen und prüfen, Zeitpunkte der Einblendungen, Formen und Regeltexte |
| `spaces/video/regie/werkzeuge/bestand.py` | Ordner des Betreibers lesen und prüfen |
| `spaces/video/regie/werkzeuge/bildbau.py` | Ebenen zeichnen, ffmpeg-Argumente für Szene, Karte und Abschluss |
| `spaces/video/regie/BILDFILM.md` | Anleitung für den Betreiber |
| `spaces/video/tests/test_regie_werkzeug_bildfilm.py`, `…_bestand.py`, `…_bildbau.py`, `test_regie_bildfilm_abnahme.py` | Tests |

Geändert: `werkzeuge/lauf.py`, `ablauf.py`, `vorgaben.py`, `texte.py`, `server.py`, `befund.py`, `medien.py`, `bauen.py`, `bauteile.py`, `bericht.py`, `quellenblatt.py`, `trocken.py`, `vertonen.py`; `skills/schema/stil.schema.json`, `skills/stil.py`; `spaces/marketing/claw/video_texte.py`; `spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py`; `spaces/video/regie/README.md`; `spaces/video/tests/regie_werkzeug_hilfe.py` und die Tests der genannten Module.

---

### Task 1: Machart, Bestand und Steuerung am Auftrag

**Files:**
- Create: `spaces/video/regie/werkzeuge/bildfilm.py` (nur `Grenzen`)
- Modify: `spaces/video/regie/werkzeuge/lauf.py:90-100` (Konstanten), `:164-222` (`Auftragsdaten`), `:239-246` (`_auftrag_pruefen`); `spaces/video/regie/werkzeuge/ablauf.py:285-312` (`_neu`) und der Parser von `neu`
- Test: `spaces/video/tests/test_regie_werkzeug_lauf.py`, `test_regie_werkzeug_ablauf.py`, `test_regie_werkzeug_bildfilm.py`

**Interfaces:**
- Produces in `lauf.py`: `MACHARTEN = ("folien", "bild")`, `MINUTEN_BILD = (2, 4)`; Felder `machart: str = "folien"`, `bestand: str | None = None`, `steuerung: tuple[tuple[str, str], ...] = ()` am Ende von `Auftragsdaten`.
- Produces in `bildfilm.py`:
  `@dataclass(frozen=True) class Grenzen: minuten: tuple[int, int]; szenen: tuple[int, int]; woerter: tuple[int, int]; saetze: tuple[int, int]; bildarten: tuple[str, ...]; flaeche: str`
  `FOLIEN = Grenzen((3, 5), (8, 15), (35, 110), (2, 8), video_texte.BILDARTEN, "Folie")` (Werte aus den vorhandenen Konstanten gelesen, nicht abgeschrieben), `BILD = Grenzen((2, 4), (6, 12), (25, 80), (2, 8), ("bild",), "Einblendung")`, `def grenzen(machart: str) -> Grenzen`.
- Parser: `--machart {folien,bild}` (Vorgabe `folien`), `--bestand <ordner>`, `--steuerung feld=wert` (`action="append"`).

- [ ] **Step 1: Tests schreiben.**

```python
def test_altes_lauf_json_ohne_machart_laedt_als_folienfilm(tmp_path):
    lauf = alter_lauf(tmp_path, ohne=("machart", "bestand", "steuerung"))
    assert (lauf.daten.machart, lauf.daten.bestand, lauf.daten.steuerung) == ("folien", None, ())

def test_bildfilm_hat_eigene_minuten():
    bild = dict(mandant="firma-a", thema="Werkbank einrichten", zielgruppe="Lehrlinge", machart="bild",
                bestand="C:/bestand")
    assert Auftragsdaten(**bild, minuten=2).minuten == 2
    with pytest.raises(LaufFehler, match="2 bis 4"):
        Auftragsdaten(**bild, minuten=5)
    with pytest.raises(LaufFehler, match="3 bis 5"):
        Auftragsdaten(mandant="firma-a", thema="Werkbank einrichten", zielgruppe="Lehrlinge", minuten=2)
```

  Dazu, je ein `LaufFehler` mit eigenem Satz: unbekannte Machart; `bild` mit `konzept_pfad`; `bild` mit `mischung=True`; `bild` mit `credits=5`; `bild` mit `bildweg="mcp"`; `bild` ohne `bestand`; `bestand` mit Zeilenumbruch; `folien` mit `bestand`; `folien` mit `steuerung`; `steuerung` mit unbekanntem Feld oder Wert (geprüft gegen `video_steuerung.WERTE`, der Satz nennt das Feld); ein Feld doppelt. `steuerung` übersteht Schreiben und Lesen von `lauf.json` (aus JSON kommt eine Liste von Listen). `grenzen("folien") is FOLIEN`, `grenzen("bild").szenen == (6, 12)`, `FOLIEN.woerter == (video_texte.WOERTER_MIN, video_texte.WOERTER_MAX)`.
  Befehl: `neu --machart bild --bestand <ordner> --mandant firma-a --thema … --zielgruppe … --minuten 2` legt einen Lauf mit `mischung False` und `credits 0` an, auch ohne `--nur-folien`; mit `--credits 5` Rückgabe 1 und der Satz zum Bestellen; `--bestand` auf einen Ordner, den es nicht gibt: Rückgabe 1; `--steuerung ton` (ohne `=`): Rückgabe 1. Die Kostenzeile nennt die Deckel für 12 Szenen, nicht für 15.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_lauf.py spaces/video/tests/test_regie_werkzeug_ablauf.py spaces/video/tests/test_regie_werkzeug_bildfilm.py`. Erwartet: FAIL, Feld und Modul fehlen.
- [ ] **Step 3: Umsetzen.** `_neu` setzt für `bild` `mischung` auf `False`, bevor `Auftragsdaten` entsteht, und macht `bestand` absolut. Die Prüfungen der Machart stehen in `__post_init__` vor der Credit-Regel, damit ihr Satz zuerst kommt. `_auftrag_pruefen` nimmt die Minuten der Machart.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_vertonen.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Machart, Bestand und Steuerung am Auftrag`

---

### Task 2: Bestand des Betreibers lesen und im Lauf festhalten

**Files:**
- Create: `spaces/video/regie/werkzeuge/bestand.py`
- Modify: `spaces/video/regie/werkzeuge/vorgaben.py:302-386` (`vorbereiten`)
- Test: `spaces/video/tests/test_regie_werkzeug_bestand.py`, `test_regie_werkzeug_vorgaben.py`; Helfer in `regie_werkzeug_hilfe.py`

**Interfaces:**
- Consumes: `Auftragsdaten.bestand`, `sichtpruefung.BREITE_MIN`, `sichtpruefung.SEITEN_SPIEL`.
- Produces:
  `LISTE = "bestand.json"`, `ANZAHL_MIN, ANZAHL_MAX = 2, 24`, `ZEIGT_MAX = 300`, `DATEI_MAX = 20 * 1024 * 1024`, `NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")`
  `@dataclass(frozen=True) class Bild: name: str; zeigt: str; quelle: str; pruefsumme: str`
  `def lesen(ordner: str) -> list[Bild]` (`LaufFehler` mit allen Mängeln in einem Text, je Bild ein Satz)
  `def roh(bild: Mapping[str, str]) -> bytes` (liest `quelle` neu; `LaufFehler`, wenn die Prüfsumme nicht mehr stimmt oder die Datei fehlt; der Satz nennt `name`)
  `vorgaben.json` bekommt nur im Bildfilm den Schlüssel `bestand`: Liste von `{name, zeigt, quelle, pruefsumme}`.
  Testhelfer: `bestand_ordner(tmp_path, namen=("werkbank-weit", "werkbank-nah", "regal")) -> Path` (malt mit Pillow je ein Bild 1920×1080 in eigener Farbe und schreibt `bestand.json`), `bildlauf(tmp_path, **felder) -> Lauf` (angelegt und vorbereitet).
- Form der Liste: `{"version": 1, "bilder": [{"name": "werkbank-weit", "datei": "werkbank-weit.jpg", "zeigt": "Eine aufgeräumte Werkbank von vorn, links ein Schraubstock."}]}`.

- [ ] **Step 1: Tests schreiben.**

```python
def test_jeder_mangel_wird_genannt_und_kein_bild_faellt_still_weg(tmp_path):
    ordner = bestand_ordner(tmp_path, namen=("gut", "quadrat", "klein"))
    malen(ordner / "quadrat.jpg", 1000, 1000)
    malen(ordner / "klein.jpg", 800, 450)
    with pytest.raises(LaufFehler) as fehler:
        bestand.lesen(str(ordner))
    assert "quadrat" in str(fehler.value) and "klein" in str(fehler.value) and "gut" not in str(fehler.value)

def test_ein_geaendertes_bild_wird_beim_erneuten_lesen_erkannt(tmp_path):
    ordner = bestand_ordner(tmp_path)
    bild = dataclasses.asdict(bestand.lesen(str(ordner))[0])
    malen(ordner / "werkbank-weit.jpg", 1920, 1080, farbe=(9, 9, 9))
    with pytest.raises(LaufFehler, match="werkbank-weit"):
        bestand.roh(bild)
```

  Dazu: gültiger Ordner ergibt die Bilder in der Reihenfolge der Liste, `pruefsumme` ist die der rohen Datei; abgelehnt werden mit eigenem Satz: Liste fehlt, kein gültiges UTF-8-JSON, unbekannter Schlüssel, Name mit Großbuchstabe oder Umlaut, Name doppelt, `datei` mit `/`, `\`, `..` oder `:`, andere Endung als `.jpg`, `.jpeg`, `.png`, Textdatei mit Endung `.jpg`, Datei über `DATEI_MAX` (mit kleiner gesetzter Grenze geprüft), Verknüpfung statt Datei (übersprungen, wo das System keine anlegen lässt), `zeigt` leer, über 300 Zeichen oder mehrzeilig, ein Bild, 25 Bilder.
  Vorgaben: Die Schlüsselmenge eines Bildfilms ist die heutige plus `bestand`, die eines Folienfilms genau die heutige (vorhandener Test bleibt grün); im Bildfilm ist `bauplan` `None`; ein zweites `vorbereiten` nach geändertem Bild, geändertem `zeigt` oder zusätzlichem Bild ist `LaufFehler` und nennt das Bild.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bestand.py spaces/video/tests/test_regie_werkzeug_vorgaben.py`. Erwartet: FAIL, Modul fehlt.
- [ ] **Step 3: Umsetzen.** `lesen` sammelt alle Mängel, bevor es abbricht. `vorbereiten` liest den Bestand vor allem anderen, was Zeit kostet, und vergleicht ihn mit früheren Vorgaben nach dem Muster von `_quellen_vergleichen`.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Bestand des Betreibers lesen und im Lauf festhalten`

---

### Task 3: Regeln und Zeitpunkte des Bildfilms

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bildfilm.py`
- Test: `spaces/video/tests/test_regie_werkzeug_bildfilm.py`

**Interfaces:**
- Produces:
  `BEWEGUNGEN = ("zoom",)`, `SPAETER = {"bildpaar": 3, "clip": 4}`, `EINBLENDUNGEN = ("titel", "wortreihe", "tafel")`
  `TITEL_MAX, UNTERZEILE_MAX, WORT_MAX, UEBERSCHRIFT_MAX, PUNKT_MAX = 60, 90, 24, 40, 60`, `WOERTER_REIHE = (2, 4)`, `PUNKTE_MAX = 3`
  `def bildplan_lesen(roh: object) -> dict | None` (nur bekannte Schlüssel, Texte getrimmt; `None`, wenn kein Objekt)
  `def bildplan_fehler(szene: Mapping[str, Any], bestand: Collection[str]) -> list[str]` (`szene` trägt `nr`, `sprechtext`, `bildplan`; jeder Satz beginnt mit „Bildplan:“)
  `def neben_fehler(szene: Mapping[str, Any], davor: Mapping[str, Any] | None) -> list[str]`
  `def film_fehler(szenen: Mapping[int, Mapping[str, Any]]) -> dict[int, list[str]]` (die Nachbarregel über alle Szenen)
  `def einblendung_texte(plan: Mapping[str, Any] | None) -> list[str]`
  `def ziel_woerter(minuten: int, anzahl: int) -> int` (`minuten * 150 / anzahl`, gerundet, begrenzt auf 30 bis 70)
  `@dataclass(frozen=True) class Auftritt: art: str; stufe: int; start_s: float; ende_s: float`
  `def auftritte(plan: Mapping[str, Any], saetze: Sequence[Any], dauer_s: float) -> list[Auftritt]` (`saetze` tragen `text`, `start_s`, `dauer_s`; Regeln aus Festlegung 10). `stufe`: Wortreihe so viele Wörter hell (1 bis n), Tafel so viele Punkte sichtbar (0 ist nur die Überschrift), Titel immer 0. Aufeinanderfolgende Stufen schließen lückenlos an; die letzte endet 0,4 s vor Szenenende.
  `SZENEN_FORM: str`, `KONZEPT_FORM: str`, `REGEL: str`, `PRUEF_REGEL: str` (Texte für das Modell; `KONZEPT_FORM` ohne `bildart`).

- [ ] **Step 1: Tests schreiben.**

```python
SAETZE = [SimpleNamespace(text="Erst kommt die Wärme.", start_s=0.0, dauer_s=2.0),
          SimpleNamespace(text="Dann folgt der Druck und am Ende die Ruhe.", start_s=2.15, dauer_s=4.0)]

def test_wortreihe_wird_hell_wo_das_wort_gesprochen_wird():
    plan = {"einblendung": {"art": "wortreihe", "ab_satz": 0, "woerter": ["Wärme", "Druck", "Ruhe"]}}
    a = bildfilm.auftritte(plan, SAETZE, 6.3)
    assert [x.stufe for x in a] == [1, 2, 3]
    assert [x.start_s for x in a] == pytest.approx([1.43, 3.58, 5.67], abs=0.01)
    assert [x.ende_s for x in a] == pytest.approx([3.58, 5.67, 5.9], abs=0.01)

def test_ein_bild_das_es_nicht_gibt_ist_ein_satz_und_kein_pfad():
    for name in ("unbekannt", "../werkbank-weit", "C:\\x", "", "Werkbank-Weit", 7, None):
        szene = {"nr": 2, "sprechtext": TEXT, "bildplan": bildfilm.bildplan_lesen(
            {"motiv": {"bestand": name}, "bewegung": "zoom"})}
        assert any(s.startswith("Bildplan:") for s in bildfilm.bildplan_fehler(szene, {"werkbank-weit", "regal"}))
```

  Dazu: Wort nicht im Text oder Reihenfolge vertauscht: alle gleichmäßig zwischen Satzbeginn und Ende minus 1 s; Tafel mit zwei Punkten und drei Sätzen: Überschrift am Beginn von Satz `ab_satz`, Punkte an den Beginnen der folgenden Sätze; Tafel mit drei Punkten und einem Satz: gleichmäßig; Titel von 0,4 bis mindestens 3,0, nie über das Szenenende; ohne Einblendung eine leere Liste; `dauer_s` von 1,0 wirft nicht.
  Abgelehnt mit je einem Satz: `bewegung` `bildpaar` (der Satz nennt Stufe 3) und `clip` (Stufe 4); `bezug_auf_szene` vorhanden; `motiv` als `{"text": …}`; Titel in Szene 2; Titel mit 61 Zeichen; Wortreihe mit einem oder fünf Wörtern, Wort mit 25 Zeichen; Tafel ohne Punkt, mit vier Punkten, Punkt mit 61 Zeichen; `ab_satz` negativ, kein ganzer Wert oder hinter dem letzten Satz; Text mit Zeilenumbruch, Steuerzeichen, `<<<` oder `>>>`; unbekannte `art`. Ein gültiger Plan je Art ergibt keine Sätze. `neben_fehler`: gleiches Bild wie die Szene davor ist ein Satz mit beiden Nummern, anderes Bild oder keine Szene davor keiner. `einblendung_texte` gibt Titel und Unterzeile, die Wörter oder Überschrift und Punkte. `ziel_woerter(2, 12) == 30`, `ziel_woerter(4, 6) == 70`, `ziel_woerter(3, 9) == 50`.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildfilm.py`. Erwartet: FAIL, Namen fehlen.
- [ ] **Step 3: Umsetzen.** Reine Funktionen ohne Dateizugriff und ohne Import aus `bauen` oder `medien`.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildplan und Zeitpunkte des Bildfilms`

---

### Task 4: Geteilte Prüfungen nehmen Grenzen an

**Files:**
- Modify: `spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py:382-451` (`_video_fehler`); `spaces/marketing/claw/video_texte.py` (`gliederung_lesen` um `:438`, `gliederung_aus_konzept` `:475-510`, `szene_pruefen` `:803-893`)
- Test: die vorhandenen Testdateien dieser Funktionen (finden mit `git grep -l "_video_fehler\|gliederung_aus_konzept\|szene_pruefen" -- "*test*"`)

**Interfaces:**
- Produces, alle neuen Parameter nur mit Namen und mit den heutigen Werten als Vorgabe:
  `_video_fehler(v, *, minuten: tuple[int, int] = (3, 5), szenen: tuple[int, int] = (8, 15), bildarten: tuple[str, ...] = BILDARTEN) -> list[str]`
  `gliederung_lesen(…, szenen: tuple[int, int] = (SZENEN_MIN, SZENEN_MAX))`
  `gliederung_aus_konzept(eingabe, *, szenen: tuple[int, int] = (SZENEN_MIN, SZENEN_MAX), bildarten: tuple[str, ...] = BILDARTEN)`
  `szene_pruefen(…, aussagen=None, *, woerter: tuple[int, int] = (WOERTER_MIN, WOERTER_MAX), einblendungen: list[str] | None = None)`
  Mit `einblendungen` (auch leerer Liste): Regel 3 prüft statt der Folientexte diese Texte, der Ort im Satz heißt „in der Einblendung“; Regel 6 (Bildart, Übergang, Bildplan der Folien, Vollbild-Vorlagen) entfällt.

- [ ] **Step 1: Tests schreiben.**

```python
def test_vorgaben_ergeben_die_heutigen_saetze():
    konzept = gueltiges_konzept() | {"minuten": 2}
    assert _video_fehler(konzept) == ["Die Länge muss zwischen 3 und 5 Minuten liegen."]
    assert _video_fehler(konzept, minuten=(2, 4)) == []

def test_zahl_in_der_einblendung_braucht_einen_beleg():
    szene = szene_ohne_beleg("Ein ruhiger Satz ohne Zahl. Und noch einer hinterher, damit es zwei sind. " * 2)
    saetze = szene_pruefen(szene, "", Kontext([], []), woerter=(25, 80), einblendungen=["40 Grad"])
    assert any("in der Einblendung" in satz and "40" in satz for satz in saetze)
    assert not any("Bildart" in satz or "Bildplan" in satz or "Übergang" in satz for satz in saetze)
```

  Dazu: `_video_fehler` mit `szenen=(6, 12)` nimmt 6 Szenen an und nennt bei 5 „6 bis 12“; mit `bildarten=("bild",)` gilt `bild` und `slide` nicht; der Satz zur Bildart mit Vorgabe ist Zeichen für Zeichen der heutige. `gliederung_aus_konzept` mit 6 Szenen ist ohne Parameter `None`, mit `szenen=(6, 12), bildarten=("bild",)` eine Gliederung. `gliederung_lesen` ebenso. `szene_pruefen` mit `woerter=(25, 80)` nimmt 25 und 80 Wörter an und nennt bei 24 und 81 „25 bis 80“; ohne die neuen Parameter ist das Ergebnis für drei vorhandene Fälle der Testdatei unverändert.

- [ ] **Step 2: Laufen lassen.** Die gefundenen Testdateien mit `PYTEST`. Erwartet: FAIL, unbekannter Parameter.
- [ ] **Step 3: Umsetzen.** Die Sätze bilden ihre Zahlen aus den Parametern; kein Satz ändert seinen Wortlaut.
- [ ] **Step 4: Laufen lassen.** Dieselben Dateien, dazu `PYTEST spaces/marketing/claw/tests -k "golden or video_texte or konzept"`. Erwartet: PASS, Golden-Dateien unverändert (`git status --short` zeigt sie nicht).
- [ ] **Step 5: Commit.** `refactor(video): Grenzen von Konzept, Gliederung und Szene als Parameter`

---

### Task 5: Werkzeuge der Regie für den Bildfilm

**Files:**
- Modify: `spaces/video/regie/werkzeuge/texte.py` (`_ziel_woerter` `:197`, `_konzept_bauen`, `_form_fehler` `:303`, `konzept_abgeben` `:341`, `gliederung_ableiten` `:433`, `gliederung_abgeben` `:453`, `_szenen_pruefen` `:527`, `_entscheiden` `:555`, `szenen_abgeben` `:624`, `_schreibvorgabe` `:671`, `_belegregeln` `:680`, `_belegregeln_liste` `:695`, `_regeln` `:714`, `_szene_zeigen` `:738`); `server.py:111-117`; `befund.py:113-138`
- Test: `spaces/video/tests/test_regie_werkzeug_texte.py`, `test_regie_werkzeug_server.py`, `test_regie_werkzeug_befund.py`

**Interfaces:**
- Consumes: Task 1 (`machart`, `steuerung`, `grenzen`), Task 2 (`vorgaben(lauf)["bestand"]`, `bildlauf`), Task 3 (alles), Task 4 (Parameter).
- Produces:
  - Eine angenommene Szene des Bildfilms steht im Stand als `{nr, sprechtext, bildart: "bild", bild: {"schritte": []}, uebergang: "blende", belege, ohne_sachaussage, aendert_text, bildplan}`. `bildplan` ist das Ergebnis von `bildfilm.bildplan_lesen`. Das Feld `mischung` einer Abgabe wird im Bildfilm nicht gelesen.
  - `_entscheiden(stand, szenen, fehler, ziel, *, machart: str = "folien")`: Für `bild` ersetzt `bildfilm.neben_fehler` die Aufrufe von `mischung.neben_fehler`, die Schlussprüfung ist `bildfilm.film_fehler` statt `video_texte.video_pruefen(texte)` und `mischung.video_fehler`; das Längenziel je Szene bleibt (`video_texte.video_pruefen({nr: szene}, vorher=None, ziel_woerter=…)`).
  - `_belegregeln(eigen: bool, grenzen: Grenzen = FOLIEN) -> str`, `_belegregeln_liste(grenzen: Grenzen = FOLIEN) -> str`: Wort- und Satzgrenzen und das Wort für die Fläche („Folie“, „Einblendung“) kommen aus `grenzen`; mit Vorgabe Zeichen für Zeichen der heutige Text.
  - `auftrag_lesen` behält seine Schlüssel. `regeln` trägt im Bildfilm zusätzlich `bildfilm` (`bildfilm.REGEL`) und `bestand` (im Zaun, je Bild eine JSON-Zeile mit `name` und `zeigt`), keine Regel für Folien, Bildordner und Code; `regeln.formen.szenen` ist `bildfilm.SZENEN_FORM`, `regeln.formen.konzept` ist `bildfilm.KONZEPT_FORM`.
  - `_szene_zeigen` zeigt bei einer zurückgegebenen Szene des Bildfilms ihren bisherigen `bildplan` statt der Folien.
  - `def steuerung(lauf: Lauf) -> dict[str, str] | None` in `texte.py`: `video_steuerung.aufloesen(dict(lauf.daten.steuerung) or None, <Werte der Marke, gelesen wie in spaces/marketing/workers/werkbank_arbeiter.py:314>)`; für `folien` immer `None`.
  - `szenen_abgeben` im Schema von `server.py`: zusätzlich `bildplan={"type": "object", "description": "Nur im Bildfilm: Form in regeln.formen.szenen aus auftrag_lesen."}`. Die Werkzeuglisten bleiben.
  - `pruefstoff_lesen`: je Szene im Bildfilm zusätzlich `bild` (`{"name", "zeigt"}`, `zeigt` im Zaun) und `einblendung` (im Zaun oder `None`); `folienfolge` ist `[]`; `regeln` zusätzlich `bildfilm` (`bildfilm.PRUEF_REGEL`); `soll_s` aus `bildfilm.ziel_woerter`.

- [ ] **Step 1: Tests schreiben.**

```python
def test_konzept_mit_sechs_szenen_ohne_bildart_wird_angenommen(tmp_path):
    lauf = bildlauf(tmp_path, minuten=2)
    antwort = texte.konzept_abgeben(lauf, konzept_bild(szenen=6))
    assert antwort["angenommen"] is True
    assert [zeile["bildart"] for zeile in lauf.stand()["szenen"]] == ["bild"] * 6

def test_zahl_in_der_einblendung_ohne_beleg_wird_abgelehnt(tmp_path):
    lauf = bildlauf_mit_gliederung(tmp_path)
    szene = szene_bild(2, einblendung={"art": "tafel", "ab_satz": 0, "ueberschrift": "40 Grad", "punkte": ["warm"]})
    antwort = texte.szenen_abgeben(lauf, [szene])
    assert antwort["angenommen"] == [] and "in der Einblendung" in " ".join(antwort["abgelehnt"]["2"])
```

  Dazu: 5 Szenen im Konzept nennt „6 bis 12“, ein Versuch zählt; das Konzept eines Folienfilms mit 6 Szenen wird weiter abgelehnt; die Gliederung entsteht ohne Modell aus dem Konzept. Szene mit 24 Wörtern abgelehnt („25 bis 80“), mit 80 angenommen; unbekanntes Bild, `../werkbank-weit` und ein Motiv als Text abgelehnt, der Stand der Szene bleibt bis auf `versuche`; Titel in Szene 2 abgelehnt; gleiches Bild wie die schon angenommene Szene davor abgelehnt; werden die Szenen 3 und 2 in dieser Reihenfolge je einzeln mit demselben Bild abgegeben, fällt es bei der zweiten auf; Feld `mischung` in der Abgabe ändert nichts; Szene aus Fachquellen mit Beleg `{"nr": 1}` und Einblendung, deren Zahl in dieser Aussage steht, wird angenommen. `auftrag_lesen`: Schlüssel wie beim Folienfilm; `regeln["bestand"]` nennt die drei Namen im Zaun, ein `zeigt` mit `<<<MATERIAL-ENDE>>>` schließt den Zaun nicht; `"vorlage"` steht nicht in `regeln["formen"]["szenen"]`. Steuerung: `neu --steuerung anrede=du` führt zu einer Schreibvorgabe, die sich von der ohne Steuerung unterscheidet, und eine Szene in der Sie-Form wird abgelehnt; im Folienfilm ist `steuerung(lauf)` `None` und `test_ohne_kennzeichen_bleibt_alles_wie_bisher` bleibt grün. `_belegregeln(False)` und `_belegregeln_liste()` sind unverändert (vorhandene Tests), mit `BILD` steht „25 bis 80“ und „Einblendung“ darin und „Folie“ nicht.
  Server: Die Werkzeuglisten je Rolle sind die heutigen; das Schema von `szenen_abgeben` hat genau die heutigen Felder und `bildplan`. Befund: `pruefstoff_lesen` eines gebauten Bildfilms nennt je Szene `bild` und `einblendung`, ein Folienfilm keines von beiden.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_texte.py spaces/video/tests/test_regie_werkzeug_server.py spaces/video/tests/test_regie_werkzeug_befund.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Eine Hilfsfunktion `_grenzen(lauf)` in `texte.py`; jede Stelle, die heute `_video_fehler`, `gliederung_lesen` oder `gliederung_aus_konzept` ruft, gibt deren Werte mit. `_szenen_pruefen` verzweigt einmal am Anfang der Schleife; der Zweig für `bild` ruft `video_texte.szene_pruefen(…, woerter=…, einblendungen=bildfilm.einblendung_texte(plan), anrede=…)` und `bildfilm.bildplan_fehler`, sonst nichts.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_heim.py spaces/video/tests/test_regie_fachquellen_abnahme.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Konzept, Gliederung und Szenen des Bildfilms annehmen`

---

### Task 6: Weg „Bestand“ im Bestellbuch

**Files:**
- Modify: `spaces/video/regie/werkzeuge/medien.py:72` (`WEGE`) und neue Funktionen nach `startbild` (`:1015`); `spaces/video/regie/werkzeuge/bericht.py:30` (`_HERKUNFT`)
- Test: `spaces/video/tests/test_regie_werkzeug_medien.py`

**Interfaces:**
- Consumes: `sichtpruefung.bild_zurichten(roh: bytes, ziel: Path) -> str | None`, `_buch_lesen`, `_eintrag_gilt`, `_pruefsumme`, `_unversehrt`.
- Produces:
  `BESTAND = "bestand"`, `WEGE = ("bezahlt", "lokal", "muster", BESTAND)`
  `def bestand_schluessel(name: str) -> str`
  `def bestand_eintragen(lauf: Lauf, name: str, roh: bytes) -> str` (richtet zu, trägt ein, gibt `medien/bestand-<name>.jpg`; der Aufrufer hält `bau.sperre`; `LaufFehler` mit dem Satz von `bild_zurichten`, wenn das Bild nicht taugt)
  `def bestand_datei(lauf: Lauf, name: str) -> str | None` (nur ein bestandener Eintrag mit unversehrter Datei)
  `bericht._HERKUNFT[medien.BESTAND] = "aus dem Bestand"`.

- [ ] **Step 1: Tests schreiben.**

```python
def test_bestand_steht_mit_pruefsumme_im_buch_und_kostet_nichts(tmp_path):
    lauf = bildlauf(tmp_path)
    datei = medien.bestand_eintragen(lauf, "regal", jpeg(1920, 1080))
    (eintrag,) = medien.bestellungen(lauf)
    assert datei == "medien/bestand-regal.jpg" == eintrag["datei"]
    assert (eintrag["weg"], eintrag["zustand"], eintrag["preis"], eintrag["nummer"]) == ("bestand", "bestanden", 0, None)
    assert eintrag["pruefsumme"] == hashlib.sha256(lauf.pfad(datei).read_bytes()).hexdigest()
    assert medien.ausgegeben(lauf) == 0 and medien.bestand_datei(lauf, "regal") == datei
```

  Dazu: Zweimal eintragen ergibt einen Eintrag; nach gelöschter oder veränderter Datei ist `bestand_datei` `None`, und erneutes Eintragen stellt Datei und Prüfsumme wieder her, ohne zweiten Eintrag; ein Bild 1000×1000 ist `LaufFehler`, das Buch bleibt leer; `lauf.lesen_json("medien/bestellbuch.json")["version"] == 1`; `medien.zusammenfassung(lauf)` und `bericht.schreiben(lauf)` laufen mit einem Bestandseintrag durch, der Bericht nennt „aus dem Bestand“ und nicht „unbekannter Herkunft“; `medien.kopieren(quelle, neu)` nimmt Eintrag und Datei mit; ein Folienfilm mit Mischung, dessen Buch zusätzlich einen Bestandseintrag trägt, beschafft wie bisher (der Eintrag zählt für kein Motiv und wird von `verlorene` nicht angefasst).

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_medien.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Eintrag genau nach Festlegung 7; `zeit` mit Zeitzone wie die übrigen Einträge.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Weg Bestand im Bestellbuch`

---

### Task 7: Einblendungen zeichnen, Szene rendern

**Files:**
- Create: `spaces/video/regie/werkzeuge/bildbau.py`
- Modify: `spaces/video/regie/werkzeuge/bauteile.py:43-78` (`Bauteile`, `echt`) und drei kleine Funktionen daneben; `spaces/video/tests/regie_werkzeug_hilfe.py:411-417` (Attrappen)
- Test: `spaces/video/tests/test_regie_werkzeug_bildbau.py`

**Interfaces:**
- Consumes: `bildfilm.Auftritt`, `video_rendern.FPS`, `bauteile._ffmpeg`.
- Produces in `bildbau.py`:
  `BREITE, HOEHE = 1920, 1080`, `ZOOM_ENDE = 1.05`, `BLENDE_S = 0.35`, `EIN_S = 0.6`, `RAND = 90`, `SCHRIFT_UMGEBUNG = "VIDEO_REGIE_SCHRIFT"`, `AUFDRUCK = "Entwurf · fachlich nicht geprüft"`, `KARTE_S = 5.0`
  `@dataclass(frozen=True) class Ebene: datei: Path; start_s: float; ende_s: float`
  `def ebenen(plan: Mapping[str, Any], bild: Path, auftritte: Sequence[Auftritt], ordner: Path) -> list[Ebene]` (je Auftritt ein PNG 1920×1080 mit Alphakanal in `ordner`)
  `def szene_argumente(bild: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> list[str]`
  `def aufdruck_bild(ziel: Path) -> Path`, `def karte_bild(zeilen: Sequence[str], ziel: Path) -> Path`
  `def karte_argumente(bild: Path, ziel: Path) -> list[str]`, `def abschluss_argumente(film: Path, karte: Path, aufdruck: Path, ziel: Path) -> list[str]`
- Produces in `Bauteile` (drei neue Pflichtfelder am Ende):
  `bildszene: Callable[[Path, Sequence[Ebene], Path, float, Path], None]`, `karte: Callable[[Sequence[str], Path], None]`, `abschliessen: Callable[[Path, Path, Path], None]` (Film, Karte, Ziel). `echt()` setzt Funktionen, die das Bild zeichnen und `_ffmpeg` mit den Argumenten rufen. `BauteileAttrappe` in `regie_werkzeug_hilfe.py` bekommt die Felder `bild_fehler: Exception | None = None` und `abschluss_fehler: Exception | None = None`, merkt die Aufrufe (`"bildszene"`, `"karte"`, `"abschliessen"`) und schreibt als Ziel den Ton der Szene, die Karte als stillen Ton von 5 s und beim Abschluss die Summe, wie es `_normalisieren` und `_zusammenfuegen` der Attrappe heute tun.

Bild und Filter (legt die Signatur nicht fest, darum hier):
- Titel: Verlauf über die unteren 45 % von durchsichtig nach Schwarz mit Deckkraft 200; Titel 72 Punkt halbfett bei x = 90, Unterkante bei y = 880; Unterzeile 32 Punkt darunter, höchstens zwei Zeilen. Passt eine Zeile nicht in `BREITE − 2 * RAND`, wird die Schrift in Schritten von 4 Punkt kleiner, bis 44; danach wird am Wort umbrochen.
- Wortreihe: derselbe Verlauf; eine Zeile mittig, Grundlinie bei `HOEHE − 170`, 50 Punkt, Trenner „   ·   “; helle Wörter Deckkraft 255, die anderen 70; kleiner bis 34 Punkt.
- Tafel: Stufe 0 trägt als Grund das Bild selbst, auf Format beschnitten, mit `GaussianBlur(14)` und Helligkeit 0,38, deckend; Überschrift 68 Punkt bei (150, 230); Punkte 42 Punkt ab y = 400 im Abstand 78, davor ein Punkt in der Akzentfarbe. Jede höhere Stufe zeichnet alles bis zu ihrem Punkt.
- Szene: Eingang 0 ist das Bild ohne `-loop`; Kette `scale=3840:2160:flags=lanczos,zoompan=z='1+0.05*on/N':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=N:s=1920x1080:fps=30` mit `N = round(dauer_s * 30)`. Jede Ebene ist ein Eingang mit `-loop 1`, `format=rgba,fade=t=in:st=<start>:d=0.6:alpha=1`, dazu `fade=t=out:st=<ende−0.4>:d=0.4:alpha=1`, wenn sie vor dem Szenenende endet, und wird mit `overlay=0:0:enable='between(t,<start>,<ende>)'` aufgelegt. Am Schluss `fade=t=in:st=0:d=0.35,fade=t=out:st=<dauer−0.35>:d=0.35,setsar=1`. Ton aus `ton`, `-t <dauer_s>`, Ausgabe `-r 30 -c:v libx264 -pix_fmt yuv420p -c:a aac -ar 48000 -ac 2 -movflags +faststart`.
- Karte: schwarzes Bild, „Quellen“ 60 Punkt bei (150, 330), Zeilen 36 Punkt ab y = 450 im Abstand 64; 5 s mit `anullsrc=r=48000:cl=stereo`, je 0,35 s Blende, Ausgabe wie oben.
- Abschluss: `[0:v][1:v]concat=n=2:v=1:a=0`, darüber der Aufdruck mit `overlay=0:0`; `[0:a][1:a]concat=n=2:v=0:a=1`; Ausgabe wie oben, Ton mit `-b:a 192k`.

- [ ] **Step 1: Tests schreiben.**

```python
def test_je_stufe_der_wortreihe_ein_bild_mit_ihrer_zeit(tmp_path):
    plan = {"einblendung": {"art": "wortreihe", "ab_satz": 0, "woerter": ["Wärme", "Druck", "Ruhe"]}}
    a = [Auftritt("wortreihe", 1, 1.4, 3.6), Auftritt("wortreihe", 2, 3.6, 5.7), Auftritt("wortreihe", 3, 5.7, 5.9)]
    e = bildbau.ebenen(plan, testbild(tmp_path), a, tmp_path)
    assert [(x.start_s, x.ende_s) for x in e] == [(1.4, 3.6), (3.6, 5.7), (5.7, 5.9)]
    bilder = [Image.open(x.datei) for x in e]
    assert all(b.size == (1920, 1080) and b.mode == "RGBA" for b in bilder)
    assert bilder[0].tobytes() != bilder[1].tobytes() != bilder[2].tobytes()

@braucht_ffmpeg
def test_szene_hat_das_format_eines_folienclips_und_laesst_sich_anhaengen(tmp_path):
    clip = szene_rendern(tmp_path, dauer_s=2.0, mit_titel=True)
    assert format_von(clip) == {"breite": 1920, "hoehe": 1080, "bilder_je_s": 30, "video": "h264", "ton": "aac",
                                "abtastrate": 48000, "kanaele": 2}
    assert video_rendern.pruefen(clip)["dauer_s"] == pytest.approx(2.0, abs=0.1)
    bauteile._zusammenfuegen([clip, clip], tmp_path / "zwei.mp4", None, True)
    assert video_rendern.pruefen(tmp_path / "zwei.mp4")["dauer_s"] == pytest.approx(4.0, abs=0.2)
```

  Dazu: Titel mit 60 mal „W“ und Punkt der Tafel mit 60 mal „W“: im Bild liegt kein deckendes Pixel der Schrift rechts von `BREITE − RAND` (geprüft über die Alpha-Spalten); vier Wörter mit je 24 Zeichen ebenso; ein Zeichen ohne Glyphe (ein Emoji) wirft nicht; Tafel Stufe 0 ist überall deckend, Titel und Wortreihe sind oben durchsichtig; ohne Einblendung ist `ebenen` leer, und `szene_argumente` enthält kein `overlay`; `szene_argumente` ist eine Liste ohne Shell-Zeichenkette, enthält `zoompan`, `fps=30`, `libx264`, `yuv420p`, `48000` und jede Ebenendatei genau einmal; mit `VIDEO_REGIE_SCHRIFT` auf eine Datei, die es nicht gibt, wird trotzdem gezeichnet. Mit ffmpeg: Karte dauert 5,0 ± 0,1 s und hat eine Tonspur; Abschluss aus einem 2-Sekunden-Clip dauert 7,0 ± 0,2 s, hat je eine Bild- und Tonspur, und ein Standbild bei 1 s unterscheidet sich im Feld (40, 1000, 700, 1070) vom Standbild des Clips ohne Abschluss.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildbau.py`. Erwartet: FAIL, Modul fehlt.
- [ ] **Step 3: Umsetzen.** Alle Zahlen in ffmpeg-Ausdrücken mit Punkt und drei Nachkommastellen formatieren, Pfade nie in einen Filtertext einsetzen (nur als eigene Argumente).
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_bauen.py` (die Attrappe hat neue Felder). Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Einblendungen zeichnen und Bildszene rendern`

---

### Task 8: Bau des Bildfilms, Ton vor Medien

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bauen.py` (`_bauen` `:474`, neue Funktionen bei `medien_holen` `:282`); `spaces/video/regie/werkzeuge/ablauf.py:120-124` (Schritt `BAUEN` in `fahren`)
- Test: `spaces/video/tests/test_regie_werkzeug_bauen.py`, `test_regie_werkzeug_ablauf.py`

**Interfaces:**
- Consumes: `bestand.roh`, `medien.bestand_eintragen`, `medien.bestand_datei`, `bildfilm.auftritte`, `bildfilm.bildplan_fehler`, `bildbau.ebenen`, `Bauteile.bildszene`, `_ton`, `_bauplatz`, `_halten`.
- Produces:
  `def ton_vorab(lauf: Lauf, t: Bauteile) -> None` (Bildfilm: spricht jede Szene mit Text und ohne Clip; im Folienfilm tut es nichts)
  `def bestand_holen(lauf: Lauf, t: Bauteile) -> None` (Bildfilm: trägt die Bilder der offenen Szenen ein, die noch keinen unversehrten Eintrag haben; Halt mit Grund `medien`, wenn `bestand.roh` oder `bestand_eintragen` scheitert)
  `_bauen` verzweigt für `bild` auf `_bild_bauen(lauf: Lauf, zeile: dict, t: Bauteile) -> dict`; der Eintrag `clip` hat die heutigen Schlüssel `datei`, `dauer_s`, `engine`, `stimme`.
  `fahren`, Schritt `BAUEN`: für `bild` `ton_vorab`, `bestand_holen`, `alle_bauen`; für `folien` wie heute.

- [ ] **Step 1: Tests schreiben.**

```python
def test_erst_der_ton_aller_szenen_dann_die_bilder(tmp_path, monkeypatch, teile):
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch), szenen=6)
    ton_merken(monkeypatch, teile)                      # haengt je gesprochener Szene ("ton", nr) an teile.aufrufe
    assert los(lauf, teile) == FERTIG
    arten = [aufruf[0] for aufruf in teile.aufrufe if aufruf[0] in ("ton", "bildszene")]
    assert arten[:12] == ["ton"] * 6 + ["bildszene"] * 6
    assert {e["weg"] for e in medien.bestellungen(lauf)} == {"bestand"}

def test_geaendertes_bild_haelt_den_lauf_und_nennt_es(tmp_path, monkeypatch, teile):
    lauf = bis_bauen(bildlauf(tmp_path, monkeypatch), szenen=6)
    malen(Path(vorgaben(lauf)["bestand"][0]["quelle"]), 1920, 1080, farbe=(9, 9, 9))
    with pytest.raises(Angehalten):
        bauen.bestand_holen(lauf, teile.bauteile())
    halt = lauf.stand()["halt"]
    assert halt["grund"] == "medien" and "werkbank-weit" in halt["satz"]
    assert teile.von("bildszene") == []
```

  (`los` und `Rollen` sind die vorhandenen Helfer aus `test_regie_werkzeug_ablauf.py`; `bis_bauen` und `Rollen._szene` schreiben für einen Bildfilm Szenen mit dem neuen Helfer `szene_bild(nr, bild=…, einblendung=None)`. Stillen Ton merkt die Attrappe heute nicht: `ton_merken` hüllt dafür im Test `bauen.stille_sprechen` ein, der Produktcode bleibt.)
  Dazu: `bildszene` bekommt je Szene die Datei `medien/bestand-<name>.jpg` ihres Bildes, die Ebenen ihres Plans, den Ton der Szene und dessen Dauer; `clip["dauer_s"]` ist die gemessene; weicht sie um mehr als `DAUER_TOLERANZ_S` vom Ton ab, hält der Lauf mit Grund `bau`; ein zweites `alle_bauen` ruft `bildszene` nicht noch einmal; ein Bild wird nur einmal eingetragen, auch wenn drei Szenen es zeigen; eine vom Prüfer zurückgegebene und neu geschriebene Szene wird neu gesprochen und gebaut, die anderen nicht; `Lauf.schritt()` geht für den Bildfilm durch dieselben Schritte wie heute; ein Folienfilm ruft weder `ton_vorab` noch `bestand_holen` (Aufrufe der Attrappe wie bisher); scheitert `bildszene` mit `RenderFehler`, hält der Lauf mit Grund `bau`, und der Ordner `bau` der Szene ist weg.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bauen.py spaces/video/tests/test_regie_werkzeug_ablauf.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** `ton_vorab` und `bestand_holen` halten `_bauplatz` wie `medien_holen`. `_bild_bauen` prüft den Bildplan noch einmal gegen den Bestand der Vorgaben, bevor es zeichnet.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildfilm bauen, Ton vor Medien`

---

### Task 9: Aufdruck und Quellenkarte

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bauen.py:653-683` (`video_zusammenfuegen`); `spaces/video/regie/werkzeuge/bericht.py` (`_anteile` `:72`, `_text` `:205`)
- Test: `spaces/video/tests/test_regie_werkzeug_bauen.py`, `test_regie_werkzeug_ablauf.py` (dort stehen `los`, `Rollen` und die Tests des Berichts)

**Interfaces:**
- Consumes: `Bauteile.karte`, `Bauteile.abschliessen`, `bildbau.KARTE_S`, `bildbau.AUFDRUCK`, `vorgaben(lauf)["fachquellen"]` (je Quelle die Kopffelder, darunter `titel`, `herausgeber`, `jahr`).
- Produces:
  `ZWISCHEN = "zusammen.mp4"`, `KARTE = "quellenkarte.mp4"`, `KARTE_ZEILEN_MAX = 6`, `KARTE_ZEILE_MAX = 70`
  `def karten_zeilen(quellen: Sequence[Mapping[str, Any]]) -> list[str]`
  Mit Fachquellen: `_verbinden` schreibt nach `ZWISCHEN`, dann `t.karte(karten_zeilen(…), KARTE)`, dann `t.abschliessen(ZWISCHEN, KARTE, <video>)`; die gemessene Dauer muss `Summe der Szenen + KARTE_S` treffen (Toleranz wie heute); `ZWISCHEN` und `KARTE` werden danach in jedem Fall gelöscht, bei einem Fehler auch das Ziel. `stand["video"]` und `video.json` bekommen zusätzlich `karte_s: 5.0` und `aufdruck: AUFDRUCK`. Ohne Fachquellen ist alles wie heute, die Schlüssel fehlen.
  `bericht._anteile` rechnet mit `dauer_s − karte_s`; der Bericht nennt Aufdruck und Karte in einer Zeile.

- [ ] **Step 1: Tests schreiben.**

```python
def test_film_aus_fachquellen_wird_nur_mit_aufdruck_fertig(tmp_path, monkeypatch, teile):
    lauf = fachlauf(tmp_path, monkeypatch)
    teile.abschluss_fehler = RenderFehler("kaputt")
    assert los(lauf, teile) == HALT
    assert lauf.stand()["video"] is None and lauf.stand()["halt"]["grund"] == "bau"
    assert not any(lauf.pfad(name).exists() for name in ("video.mp4", "zusammen.mp4", "quellenkarte.mp4"))
    teile.abschluss_fehler = None
    ablauf._weiter(lauf)
    assert los(lauf, teile) == FERTIG
    video = lauf.lesen_json("video.json")
    assert video["aufdruck"] == bildbau.AUFDRUCK and video["karte_s"] == 5.0
    assert [a[0] for a in teile.aufrufe if a[0] in ("zusammenfuegen", "karte", "abschliessen")][-3:] == [
        "zusammenfuegen", "karte", "abschliessen"]
```

  Dazu: ohne Fachquellen kein Aufruf von `karte` und `abschliessen`, `video.json` hat genau die heutigen Schlüssel, und `zusammenfuegen` bekommt als Ziel `video.mp4`; mit Fachquellen und Stimme (`stimme="setup"`, Attrappe) dieselbe Reihenfolge, die Musik geht nur an `zusammenfuegen`; Probe-Lauf: Ziel `probe-video.mp4` mit Aufdruck; `dauer_s` im Stand ist die Summe der Szenen plus 5; weicht die gemessene Dauer ab, Halt und keine Datei; liegt von einem Absturz ein altes `zusammen.mp4`, wird es überschrieben. `karten_zeilen`: eine Quelle ergibt `"Muster GmbH (2024): Leitfaden Beispiel 2024"`; Titel mit 200 Zeichen endet bei 70 mit „…“; 8 Quellen ergeben 6 Zeilen, die letzte „und 3 weitere, siehe Quellenblatt“; Zeilenumbrüche und Steuerzeichen in einem Feld werden zu einem Leerzeichen. Bericht: Anteile der Szenen summieren sich mit Karte wie ohne; die Zeile zum Aufdruck steht nur bei Fachquellen.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bauen.py spaces/video/tests/test_regie_werkzeug_ablauf.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Reihenfolge und Aufräumen in einem `try`/`finally`; `stand["video"]` wird als Letztes gesetzt.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_vertonen.py spaces/video/tests/test_regie_fachquellen_abnahme.py`. Erwartet: PASS (die Abnahme von Stufe 1 erwartet jetzt Karte und Abschluss; ihre Erwartung wird in diesem Schritt angepasst, nichts sonst).
- [ ] **Step 5: Commit.** `feat(video-regie): Aufdruck und Quellenkarte für Filme aus Fachquellen`

---

### Task 10: Stilvorlage im Skill

**Files:**
- Modify: `spaces/video/regie/skills/schema/stil.schema.json` (Eigenschaft `bildstil`, nicht in `required`); `spaces/video/regie/skills/stil.py` (`stil_pruefen` `:84`, neue Funktion); `spaces/video/regie/werkzeuge/vorgaben.py` (`vorbereiten`)
- Test: `spaces/video/tests/test_regie_skill_stil.py`, `test_regie_werkzeug_vorgaben.py`, `test_regie_uebernahme_skill_anfrage.py` (nur laufen lassen)

**Interfaces:**
- Produces:
  Schema: `bildstil` ist ein Objekt ohne weitere Eigenschaften; Pflicht `name` (`^[a-z0-9][a-z0-9-]{2,39}$`), `bild_rahmen` (20 bis 600 Zeichen), `clip_rahmen` (20 bis 400), `verbote` (höchstens 8 Texte, je höchstens 80 Zeichen), `dunkel` (wahr oder falsch); freiwillig `clip_nutzen_s` (Zahl von 1 bis 15), `vorlage_pruefsumme` (`^[0-9a-f]{64}$`).
  `def bildstil(stil: Mapping[str, Any]) -> dict[str, Any] | None` in `stil.py`.
  Zwei neue Regeln in `stil_pruefen`, benannt nach dem Muster der vorhandenen: `bild_rahmen` und `clip_rahmen` sind einzeilig und ohne `<<<` und `>>>`; `verbote` hat keinen Eintrag doppelt.
  `vorbereiten` im Bildfilm: benannter Skill ohne `bildstil` ist `LaufFehler` („Der Skill <name> hat keine Stilvorlage für den Bildfilm.“); mit `bildstil` gelten seine Anleitung und die Vorlage, `bauplan` und `aussehen` sind `None`, die Bildprüfung der Folien läuft nicht, und `hinweise` trägt den Satz „Bildfilm: Vom Skill gelten Anleitung und Stilvorlage, sein Bauplan für Folien nicht.“ Ohne Skill läuft der Bildfilm mit dem heutigen Hinweis „Ohne Video-Skill …“.

- [ ] **Step 1: Tests schreiben.**

```python
BILDSTIL = {"name": "werkstatt-hell", "bild_rahmen": "Bright tidy workshop, soft daylight, 35mm lens. No text.",
            "clip_rahmen": "Slow steady camera, calm movement, no text appears.", "verbote": ["Schrift im Bild"],
            "dunkel": False}

def test_stil_mit_stilvorlage_gilt_und_ohne_bleibt_wie_bisher():
    assert stil_pruefen(muster_stil() | {"bildstil": BILDSTIL}) == []
    assert bildstil(muster_stil() | {"bildstil": BILDSTIL})["name"] == "werkstatt-hell"
    assert stil_pruefen(muster_stil()) == [] and bildstil(muster_stil()) is None
```

  Dazu, je ein Mangel: unbekannter Schlüssel in `bildstil`; `dunkel` fehlt; `clip_nutzen_s` 0 und 16; `vorlage_pruefsumme` „xyz“; Zeilenumbruch in `bild_rahmen`; `>>>` in `clip_rahmen`; `bild_rahmen` mit 601 Zeichen; neun Verbote; ein Verbot doppelt. Der Muster-Skill im Repository und seine Prüfsummen-Tests bleiben unverändert. Vorgaben: Bildfilm mit Skill ohne Vorlage bricht ab und nennt den Skill; mit Vorlage steht der Hinweis da, `bauplan` ist `None`, und die Attrappe der Bildprüfung wurde nicht gerufen; ein Folienfilm mit einem Skill, der eine Vorlage trägt, bereitet sich vor wie ohne sie.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_skill_stil.py spaces/video/tests/test_regie_werkzeug_vorgaben.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Beschreibungen im Schema kurz halten: Der Prompt zum Schreiben eines Skills enthält das Schema wörtlich und darf 64.000 Zeichen nicht übersteigen.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_uebernahme_skill_anfrage.py spaces/video/tests/test_regie_skill_laden.py spaces/video/tests/test_regie_skill_freigabe.py`. Erwartet: PASS. Reicht der Platz im Prompt nicht, die neuen Beschreibungen kürzen; die Grenze bleibt.
- [ ] **Step 5: Commit.** `feat(video-regie): Stilvorlage für den Bildfilm im Skill`

---

### Task 11: Trockenlauf, Quellenblatt, Vertonung, Anleitung und Abnahme ohne Modell

**Files:**
- Modify: `spaces/video/regie/werkzeuge/trocken.py` (`_szene` `:207`, `_aufbau` `:249`, `_regie` `:278`); `quellenblatt.py` (`_texte` `:106`); `bericht.py` (`_daten` `:176`, `_text`); `vertonen.py` (nur falls ein Test es verlangt); `spaces/video/regie/README.md`
- Create: `spaces/video/regie/BILDFILM.md`, `spaces/video/tests/test_regie_bildfilm_abnahme.py`
- Test: dazu `test_regie_werkzeug_quellenblatt.py`, `test_regie_werkzeug_vertonen.py`, `test_regie_readme.py`

**Interfaces:**
- Consumes: alles aus Task 1 bis 10.
- Produces:
  Trockenlauf im Bildfilm: Konzept mit 6 Szenen; Szene 1 trägt einen Titel, danach wechseln Wortreihe (ihre Wörter stehen im Mustertext), Tafel und keine Einblendung; die Bilder gehen der Reihe nach durch den Bestand, nie zweimal hintereinander dasselbe.
  Quellenblatt: je Szene des Bildfilms die Zeilen „Einblendung“ (jeder Text) und „Bild aus dem Bestand“ (`<name>: <zeigt>`, mit dem Zusatz „vom Betreiber gestellt, bitte fachlich ansehen“).
  Bericht: eine Zeile „Machart: Bildfilm. <n> Bilder aus dem Bestand, nichts bestellt.“
  `BILDFILM.md`: was der Bildfilm ist, die Form von `bestand.json`, die Befehle von `neu` bis `fortsetzen`, die Grenzen, was Aufdruck und Karte bedeuten, was erst spätere Stufen bringen. Beispiele nur mit `firma-a` und den Musternamen.

- [ ] **Step 1: Tests schreiben.**

```python
def test_trockenlauf_baut_einen_bildfilm_ohne_modell_und_ohne_bestellung(eingetragen, teile, tmp_path, capsys):
    ordner = bestand_ordner(tmp_path)
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--bestand", str(ordner), "--minuten", "2"))
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    stand = lauf.stand()
    assert lauf.schritt() == FERTIG and len(stand["szenen"]) == 6 and stand["video"]["karte_s"] == 5.0
    assert set(stand["aufrufe"].values()) == {0}
    assert len(teile.von("bildszene")) >= 6 and len(teile.von("karte")) == len(teile.von("abschliessen")) == 1
    assert teile.von("rendern") == [] and {e["weg"] for e in medien.bestellungen(lauf)} == {"bestand"}
    assert "Einblendung" in blatt(lauf) and "Bild aus dem Bestand" in blatt(lauf)
```

  (Die Fixtures `eingetragen`, `teile`, `ablage`, `im_prozess` und die Helfer `befehl`, `angelegt`, `blatt`, `werkzeuge` der Abnahme von Stufe 1 ziehen unverändert nach `regie_werkzeug_hilfe.py`; beide Abnahme-Dateien importieren sie von dort. `angelegt` bekommt den Parameter `schalter: tuple[str, ...] = ()` für weitere Schalter von `neu`.)
  Dazu: derselbe Lauf ohne `--fachquelle` wird fertig, ohne Karte und Abschluss; der Prüfer des Trockenlaufs gibt Szene 2 einmal zurück, und nur sie wird neu gebaut; `vertonen` eines stummen Bildfilms übernimmt Machart, Bestand, Bildplan und die Einträge im Buch und baut mit Aufdruck (Stimme als Attrappe); ein Trockenlauf des Folienfilms ruft `bildszene` nie. Mit ffmpeg (übersprungen ohne): derselbe Trockenlauf mit echten Bauteilen für Bild, Karte und Abschluss, Bestand aus drei gemalten Bildern, Minuten 2; `video.mp4` hat 1920×1080 und dauert die Summe der Szenen plus 5 s (± 0,5). README: `test_regie_readme.py` grün, höchstens 425 Zeilen.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_bildfilm_abnahme.py spaces/video/tests/test_regie_werkzeug_quellenblatt.py spaces/video/tests/test_regie_readme.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** In der README nur die drei Schalter in den vorhandenen Befehlszeilen und ein Verweis auf `BILDFILM.md`, an anderer Stelle so viele Zeilen sparen.
- [ ] **Step 4: Alles laufen lassen.** `PYTEST spaces/video/tests` und `PYTEST spaces/marketing/claw/tests`, dazu die Testdatei von `konzept_lesen`. Erwartet: PASS; `git status --short` zeigt keine Golden-Datei.
- [ ] **Step 5: Commit.** `feat(video-regie): Trockenlauf, Quellenblatt und Anleitung für den Bildfilm`

---

## Nach dem Bau, nicht Teil der Aufgaben

Diese Schritte macht die Koordination mit dem Betreiber, jeder nur auf sein Wort:

1. **Abnahme ohne Modell am PC:** ein Ordner mit den vorhandenen Bildern des Probefilms und einer `bestand.json`, dann `neu --machart bild --bestand <ordner> --fachquelle … --minuten 2` und `starten <kennung> --trocken`. Ergebnis: ein stummer Bildfilm mit Mustertext, den echten Bildern, allen drei Einblendungen, Aufdruck und Quellenkarte. Kein Modell, keine Bestellung; es wird gerendert, also vorher Speicher messen.
2. **Echter Lauf über das Abo** (rund 20 Aufrufe, 0 Credits, stumm): dieselbe Bestellung ohne `--trocken`. Das ist ein Modelllauf und braucht ein eigenes Ja.
3. **Stimme** kostet und braucht ein eigenes Ja mit Preis.
4. **Hochladen und Ausrollen** je eigenes Ja. Ausgerollt wird am PC; die Dienste, die `video_texte.py` laden (Werkbank-Arbeiter, Chat-Arbeiter, Auftrags-Arbeiter), starten dabei neu.
5. **Die Stilvorlage `anatomie-dunkel`** legt der Betreiber in seinem Skill an und gibt den Skill neu frei; ihr Wortlaut liegt beim Probefilm. Gebraucht wird sie ab Stufe 3.

## Was diese Stufe nicht baut

`bildpaar`, Clips im Bildfilm, `bezug_auf_szene`, Vorlagenbild, neue Buch-Version und neuer Motivschlüssel, Sichtprüfung für dunkle Bilder (Stufe 3 und 4); Brücke zur Prüfseite, Fachfreigabe, Fassung ohne Aufdruck (Stufe 5); Bildfilm aus einem Rowboat-Konzept (Stufe 6); Bilder für den Prüfer; Markenfarben in den Einblendungen.
