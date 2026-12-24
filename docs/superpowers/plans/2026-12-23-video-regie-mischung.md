# Video-Regie-Mischung Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Video-Regie baut Filme als Mischung aus Folien, Bildern, Clips und Figur, mit Bildprüfung und Kostendeckel.

**Architecture:** Einschübe (`mischung`) liegen als zweite Schicht über dem unveränderten Folienplan `bild`. `mischung.py`
prüft und mischt (rein), `sichtpruefung.py` prüft Bilder, `medien.py` beschafft mit Bestellbuch, `bauen.py` baut die
gemischte Szene. Ohne Medium bleibt die Folie.

**Tech Stack:** Python 3.11, Pillow, numpy, fastembed (CLIP, nur vorhandene Dateien), Windows OCR über `powershell.exe`,
ffmpeg, pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-video-regie-mischung-design.md`

## Global Constraints

- Geändert werden nur `spaces/video/regie/**`, `spaces/video/tests/**` und diese beiden Dokumente. `spaces/marketing/**`,
  `skills/grenzen.py`, `skills/bauplan.py`, `skills/bildpruefung.py`, `skills/muster/**` bleiben unverändert (nur lesen).
- Kein Test und kein Handgriff bestellt, ruft ein Modell, Netz, Port 8188 oder den Bilddienst. Alles davon ist in Tests
  eine Attrappe. Port 8188 wird nie gestartet und nie gestoppt.
- Öffentliches Repo: keine Namen von Personen, Marken, Kunden, keine Schlüssel, keine Pfade dieses Rechners in Code,
  Tests, Doku, Commits; „Betreiber“ statt Name.
- Sätze für Menschen und Agenten: Deutsch mit Umlauten. Kommentare und Docstrings: wie in den Nachbardateien
  (ASCII-Umschrift, kurz, nur wo nötig). Zeilen höchstens 120 Zeichen.
- `LaufFehler`-Sätze ohne Pfade; fremde Ausnahmetexte nie weitergeben, nur Typnamen ins Protokoll.
- Alte Läufe: `lauf.json`, `stand.json` ohne die neuen Felder laden und laufen unverändert.
- Tests: `PYTHONPATH=<Arbeitsbaum>`, Python der Hauptumgebung, `-p no:cacheprovider --basetemp` auf `C:`.
- Conventional Commits, Fuß `Co-Authored-By: Claude Code <noreply@anthropic.com>`; nie stash, reset, amend, push,
  `commit -a`; nur eigene Pfade.

## Review Focus

1. Absturz zwischen Eintrag im Bestellbuch und Antwort: der nächste Start bestellt nicht noch einmal, sondern sucht.
2. Obergrenze kleiner als ein Clip, aber größer als ein Bild: Startbild wird bezahlt, der Clip nicht, Bild statt Clip.
3. Bilderzeugung am PC fällt während des Laufs aus, Obergrenze 0: der Lauf wird ohne Halt fertig, nur mit Folien und
   Figur, Hinweis im Bericht. Ist sie schon beim Start aus, hält er vor dem ersten Modellaufruf und nennt die Auswege.
4. Medium verschwindet zwischen Beschaffen und Bauen (Datei gelöscht): Folie statt Halt.
5. Der Agent schickt Unsinn in `mischung` (Text statt Liste, Zahl statt Objekt, `ab_satz` true): Ablehnungssatz, nie ein
   interner Fehler.

---

### Task 1: Einschübe schreiben, prüfen, mischen

**Files:**
- Create: `spaces/video/regie/werkzeuge/mischung.py`, `spaces/video/tests/test_regie_werkzeug_mischung.py`
- Modify: `werkzeuge/lauf.py` (Auftragsdaten), `werkzeuge/texte.py`, `werkzeuge/server.py`, `werkzeuge/befund.py`,
  `werkzeuge/trocken.py`, `werkzeuge/ablauf.py` (nur `neu`), `profile/video-regie/SOUL.md`
- Test: dazu `test_regie_werkzeug_texte.py`, `_server.py`, `_befund.py`, `_lauf.py`, `_ablauf.py`

**Interfaces — Produces:**

```python
# mischung.py (rein: keine Datei, keine Uhr)
ARTEN = ("bild", "clip", "figur")
EINSCHUEBE_MAX, CLIPS_MAX = 3, 2
FOLIEN_ANTEIL_MAX = 0.55
SCHRITT_WOERTER_MIN, CLIP_WOERTER_MAX = 5, 18
MOTIV_MIN, MOTIV_MAX, BEWEGUNG_MIN, BEWEGUNG_MAX = 20, 400, 10, 300
MISCHUNG_FORM: str          # die Form eines Einschubs fuer den Agenten
def regel(mit_figur: bool, clip_szenen: list[int] | None) -> str      # Regeltext fuer auftrag_lesen
def pruefen(szene: dict, *, mit_figur: bool, clip_erlaubt: bool) -> list[str]      # Saetze je Szene, wirft nie
def video_fehler(szenen: dict[int, dict]) -> dict[int, list[str]]     # Motive doppelt, mehr als CLIPS_MAX Clips
def motiv_schluessel(einschub: dict) -> str     # sha256(art, motiv, bewegung; Leerraum vereinheitlicht)[:16]
def mischen(bild: dict, mischung: list[dict], medien: dict[str, tuple[str, str]]) -> dict
```

`medien` bildet `motiv_schluessel` auf `(vorlage, datei)` ab, `vorlage` ist `"bildszene"` oder `"clipszene"`; Einschübe
ohne Eintrag fallen weg, `figur` wird immer zu `avatar`. `mischen` ändert seine Eingaben nicht.
`Auftragsdaten` bekommt `mischung: bool = False` und `credits: int = 0` (0 bis `CREDITS_MAX = 100`, nur mit `mischung`).

- [ ] **Step 1: Tests schreiben** (rot), mindestens:
  - `mischen`: Einschub am selben Satz ersetzt die Folie; dazwischen teilt er sie; ohne Medium ist das Ergebnis Byte für
    Byte `bild`; ein Clip mit `("bildszene", …)` wird eine Bildszene; Eingaben unverändert; Ergebnis besteht
    `video_slides.bild_pruefen`.
  - `pruefen`: je Regel des Abschnitts „Einschübe“ ein Fall mit genau einem Satz, dazu die gültige Szene mit `[]`; Unsinn
    (`None`, `"x"`, `[1]`, `ab_satz: True`, `ab_satz` hinter dem letzten Satz, doppelter `ab_satz`) gibt Sätze, wirft nie.
  - `video_fehler`: gleiches Motiv in Szene 2 und 5 (auch mit anderem Leerraum, anderer Großschreibung) meldet Szene 5;
    ein dritter Clip meldet die späteste Szene.
  - `texte`: mit `mischung=True` steht das Feld nach der Annahme im Stand; ohne Feld wird abgelehnt; mit `False` steht es
    weder in Regeln und Formen noch im Stand, und die Antwort von `auftrag_lesen` gleicht der bisherigen; die
    Schlussprüfung öffnet eine Szene mit doppeltem Motiv wieder.
  - `befund`: `pruefstoff_lesen` nennt je Szene `einschuebe` (ab_satz, art, schlagwort, unterzeile, motiv) im Zaun; ohne
    Mischung fehlt der Schlüssel.
  - `ablauf neu`: Vorgabe ist `mischung=True, credits=0`; `--nur-folien`; `--credits 40`; `--credits` mit `--nur-folien`
    und `--credits 101` sind Fehler; die Ausgabe nennt die Obergrenze.
  - Trockenlauf-Texte bestehen `pruefen` mit und ohne Figur, mit und ohne Bauplan.
- [ ] **Step 2: Rot sehen**, dann umsetzen. `video_texte.szenen_lesen` wirft unbekannte Felder weg und behält die
  Reihenfolge: `szenen_abgeben` hängt `mischung` danach aus der Rohabgabe wieder an. Clips sind mit Bauplan nur auf
  Plätzen mit `bewegtbild: true` erlaubt, ohne Bauplan überall. Szene 1 muss bei Satz 0 mit `bild` oder `clip` beginnen.
  „Mit Figur“ heißt: `video_slides.figur_dateien(vorgaben["figur"])` ist nicht leer.
- [ ] **Step 3: SOUL.md** der Regie um einen kurzen Absatz: Bilder zeigen Menschen, Hände, Dinge, Orte, ein klares
  Vergleichsbild für den Satz, der gerade gesprochen wird; nie Bildschirme mit Text, Schilder, Logos, Diagramme.
- [ ] **Step 4: Grün, Commit** `feat(video-regie): Szenen tragen Einschuebe aus Bild, Clip und Figur`

### Task 2: Bilder prüfen und beschaffen

**Files:**
- Create: `werkzeuge/sichtpruefung.py`, `werkzeuge/schrift_lesen.ps1`, `werkzeuge/medien.py`,
  `spaces/video/tests/test_regie_werkzeug_sichtpruefung.py`, `spaces/video/tests/test_regie_werkzeug_medien.py`

**Interfaces — Consumes:** `mischung.motiv_schluessel`, `Lauf`, `spaces.marketing.workers.higgsfield_cli`
(`_lauf`, `_json`, `_nummer_finden`, `preis`, `bestellen`, `nummer_suchen`, `stand`, `HfFehler`, `HfUnklar`),
`spaces.marketing.claw.bild_comfy` (`laeuft`, `erzeugen`, `freigeben`, `ComfyFehler`).

**Produces:**

```python
# sichtpruefung.py
BREITE_MIN, MOTIV_MIN_WERT, STREUUNG_MIN, DOPPELT_ABSTAND, CLIP_MIN_S = 1280, 0.23, 12.0, 6, 4.5
class PruefungFehlt(RuntimeError): ...          # Satz ohne Pfad
@dataclass
class Augen:                                     # was nach aussen wirkt; Tests setzen Attrappen ein
    schrift: Callable[[list[Path]], list[str]]   # je Datei der gelesene Text
    motiv: Callable[[Path, str], float]          # Kosinus Bild gegen Motiv
    clip: Callable[[Path], dict]                 # breite, hoehe, dauer_s
    clipbild: Callable[[Path, float, Path], None]
    @classmethod
    def echt(cls) -> "Augen": ...
def bereit(augen: Augen) -> str | None           # None = kann pruefen, sonst ein Satz
def bild_zurichten(roh: bytes, ziel: Path) -> str | None      # Form pruefen, 1920x1080 JPEG schreiben; Satz bei Mangel
def bild_maengel(bild: Path, motiv: str, andere: list[Path], augen: Augen) -> list[str]
def clip_maengel(clip: Path, ordner: Path, augen: Augen) -> list[str]

# medien.py
MEDIEN_ORDNER, BUCH_DATEI = "medien", "medien/bestellbuch.json"
VERSUCHE_MAX = 2
@dataclass
class Quellen:                                   # alles nach aussen; Tests setzen Attrappen ein
    augen: Augen
    bild_preis: Callable[[str], float]
    bild_bestellen: Callable[[str], tuple[str | None, str | None]]      # (nummer, url); HfUnklar
    clip_preis: Callable[[str, Path], float]
    clip_bestellen: Callable[[str, Path], str]
    nummer_suchen: Callable[[str, str, str], str | None]                # prompt, seit_iso, modell
    stand: Callable[[str], dict]
    laden: Callable[[str], bytes]
    lokal_laeuft: Callable[[], bool]
    lokal_bild: Callable[[str, int], bytes]
    lokal_freigeben: Callable[[], None]
    muster_bild: Callable[[int], bytes]
    muster_clip: Callable[[Path], None]
    schlafen: Callable[[float], None]
    jetzt: Callable[[], datetime]                # mit Zeitzone UTC
    @classmethod
    def echt(cls) -> "Quellen": ...
def beschaffen(lauf: Lauf, q: Quellen, *, mit_kosten: bool) -> None
def fertige(lauf: Lauf) -> dict[str, tuple[str, str]]     # fuer mischung.mischen; nur Dateien, die da sind
def ausgegeben(lauf: Lauf) -> float
def zusammenfassung(lauf: Lauf) -> dict                    # bilder/clips je Weg, credits, grenze, entfallen: [Saetze]
```

- [ ] **Step 1: Tests für `sichtpruefung`** (rot): jede Regel mit einem bestandenen und einem durchgefallenen Bild aus
  Pillow; OCR-Text `"Mutual Bank"` und `"a1"` fallen durch, `""`, `"."`, `"i"` nicht; Motivwert 0,2299 fällt, 0,23
  besteht; fast gleiches Bild fällt; stehender Clip fällt; `bereit` nennt fehlendes `powershell.exe`, fehlendes
  Messmodell. Das Messmodell lädt nur mit `local_files_only=True`, nie aus dem Netz; Ordner aus `FASTEMBED_CACHE_PATH`.
- [ ] **Step 2: Umsetzen.** `schrift_lesen.ps1` liest Pfade aus einer UTF-8-Datei und gibt je Datei eine Zeile JSON
  `{"text": …}` als UTF-8 aus, in der Reihenfolge der Datei; Start nur mit `powershell.exe -NoProfile
  -ExecutionPolicy Bypass -File`, Zeitlimit 60 s, falsche Zeilenzahl oder Exit ≠ 0 ist `PruefungFehlt`.
- [ ] **Step 3: Tests für `medien`** (rot), Bestellungen zählt eine Attrappe:
  - Obergrenze 0: keine bezahlte Funktion wird je gerufen, auch keine Preisfrage; ebenso `mit_kosten=False`.
  - Der Eintrag mit Preis steht im Buch, bevor `bild_bestellen`/`clip_bestellen` läuft (die Attrappe liest das Buch).
  - Absturz in `bild_bestellen` (`KeyboardInterrupt`), neuer Aufruf: keine zweite Bestellung, `nummer_suchen` läuft.
  - `HfUnklar` und Suche ohne Treffer: zählt als ausgegeben, bleibt offen, wird nie neu bestellt.
  - `HfFehler` beim Bild oder Clip heißt sicher nicht bestellt: zählt nicht, es geht lokal weiter.
  - Summe überschreitet die Grenze nie, auch nicht mit zweitem Versuch, über mehrere Aufrufe und Runden; Preis `nan`,
    negativ oder nicht lesbar heißt: nicht bezahlt bestellen.
  - Reihenfolge: Clips samt Startbild zuerst, dann Bilder nach Szene; Startbild fällt durch: kein Clip.
  - Clip zu teuer, gescheitert oder durchgefallen: `fertige` gibt für ihn `("bildszene", <Startbild>)`.
  - Durchgefallenes Bild: genau ein zweiter Versuch, danach ein Satz in `entfallen`; ein zweiter Aufruf versucht nichts neu.
  - Prüfung nicht bereit: nichts bestellt, nichts erzeugt, ein Satz.
  - Lokal läuft nicht: ein Satz, kein Fehler; ein späterer Start versucht es wieder. `lokal_freigeben` genau einmal,
    wenn lokal erzeugt wurde, auch nach einem Fehler; sonst nie.
  - Trocken (`stand["trocken"]`): nur `muster_*`, keine Prüfung, keine Bestellung.
  - Kaputtes Bestellbuch ist ein `LaufFehler`, nie ein leeres Buch.
- [ ] **Step 4: Umsetzen.** Prompt = `motiv` + fester Stil: `Candid documentary photograph, natural daylight,
  true-to-life neutral colours, 35mm lens, shallow depth of field, calm uncluttered composition with quiet space in the
  lower third. No text, no letters, no numbers, no logos, no watermark.` Clip-Prompt = `bewegung` + `Natural calm
  movement, realistic, steady camera, no text appears.` (zusammen höchstens 1000 Zeichen). Bezahlt mit dem
  Bildmodell des Bilddienstes, 16:9 (`generate create … --wait --json`; Preis über `generate cost … --json`), Clip
  5 s über dasselbe Modul. Lokal 1536 × 864. Auf Clips wartet das Programm höchstens 25 Minuten, danach bleibt der
  Eintrag offen, das Startbild gilt, und ein späterer Start sieht wieder nach. Heruntergeladen wird nur über `https`, höchstens
  40 MB (Bild) und 200 MB (Clip), erst in eine Teildatei.
- [ ] **Step 5: Grün, Commits** `feat(video-regie): Bilder und Clips automatisch pruefen` und
  `feat(video-regie): Bilder und Clips mit Bestellbuch und Obergrenze beschaffen`

### Task 3: Bauen, Ablauf, Bericht, Handbuch

**Files:**
- Modify: `werkzeuge/bauen.py`, `werkzeuge/ablauf.py`, `werkzeuge/bauteile.py`, `werkzeuge/vertonen.py`,
  `werkzeuge/bericht.py`, `spaces/video/regie/README.md`, `spaces/video/tests/regie_werkzeug_hilfe.py`
- Test: `test_regie_werkzeug_bauen.py`, `_ablauf.py`, `_vertonen.py`, `test_regie_readme.py`

**Interfaces — Consumes:** `mischung.mischen`, `medien.fertige`, `medien.beschaffen`, `medien.zusammenfassung`,
`medien.Quellen`. **Produces:** `Bauteile.quellen: Quellen` und
`Bauteile.clip_zuschneiden: Callable[[Path, Path, float], None]`; `clip` im Stand trägt zusätzlich `bild` (der
gemischte Plan), nur bei Läufen mit Mischung.

- [ ] **Step 1: Tests** (rot):
  - Eine Szene mit Bild, Clip und Figur legt `bild<i>.jpg` und `clip-<i>.mp4` neben die Seite; die Seite enthält
    Schlagwort und Figur; ohne Mischung ist die Seite Byte für Byte die bisherige.
  - Datei des Mediums fehlt beim Bauen: Folie, kein Halt, ein Hinweis.
  - `standbilder` folgt dem gemischten Plan.
  - `fahren` beschafft vor dem ersten Bau und in der zweiten Runde nur Neues; die Bausperre ist dabei gehalten.
  - `starten` mit Obergrenze über 0 ohne `--mit-kosten` ist ein Fehler mit Satz, trocken nicht.
  - `vertonen` übernimmt `medien/` samt Buch und bestellt nichts Vorhandenes neu; die Obergrenze gilt über beide Läufe.
  - Bericht: Anteile summieren zur Dauer, Credits und Grenze, Sätze zu entfallenen Einschüben; alte Läufe ohne Abschnitt.
  - Ganzer Trockenlauf mit Mischung über `main` mit Attrappen bis `fertig`.
- [ ] **Step 2: Umsetzen.** Clip-Zuschnitt: Argumente aus `video_rendern.clip_argumente`, davor `setpts`, das den Clip
  bis höchstens 1,4-fach dehnt; danach steht das letzte Bild. Nur `bildszene` und `clipszene` kommen aus `medien/`, alle
  anderen Bilder weiter aus den freigegebenen Ordnern.
- [ ] **Step 3: README** (Abschnitt „Mischung“, Schalter, Bestellbuch, Grenzen, was die Prüfung nicht sieht).
- [ ] **Step 4: Alle Tests von `spaces/video/tests` grün, Commit**
  `feat(video-regie): gemischte Szenen bauen und berichten`

### Task 4: Nachweis am echten Rechner (macht die Leitung, kein Unteragent)

- [ ] Sichtprüfung `Augen.echt()` an den zehn vorhandenen Probebildern und beiden Clips: alle bestehen.
- [ ] Trockenlauf mit Mischung echt gerendert (kein Modell, keine Bestellung), jeden Schritt als Standbild ansehen.
- [ ] Gesamtprüfung des Zweigs durch einen frischen Gutachter, Befunde beheben, Tests noch einmal.
