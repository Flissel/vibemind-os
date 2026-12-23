# Kurzform: Schnitt und Untertitel am echten Ton – Umsetzungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Szene im Hochformat wird in der Video-Werkbank so gesprochen, geschnitten und untertitelt wie das
abgenommene Probe-Reel: Schnitte und Wort-Untertitel sitzen auf dem echten Ton, zwischen den Sätzen ist Luft, Bilder
blenden weich.

**Architecture:** Drei neue reine Rechenmodule (Zuschnitt am Ton, Wort-Zeiten, Untertitel-Blöcke) und ein
Prüfprogramm. `szene_sprechen` bekommt einen Takt-Modus, der den Ton zuschneidet und Wort-Zeiten liefert; `zeitplan`
und `komposition` bekommen einen Takt-Modus, der Schritte am Wort schneidet, blendet und eine Untertitel-Ebene
anhängt; `zusammenfuegen` blendet hochkante Clips ineinander. Ohne Takt bleibt jede Ausgabe byte-gleich.

**Tech Stack:** Python 3 (nur Standardbibliothek in den Rechenmodulen: `wave`, `array`, `math`, `difflib`), CSS-Keyframes
in der HTML-Komposition des vorhandenen Renderers, `ffmpeg`/`ffprobe`, lokale Spracherkennung über die Bibliothek
`faster-whisper` (nur zur Laufzeit, in Tests eingespritzt), `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-22-kurzform-schnitt-untertitel-design.md` (Stand 1f233878). Wer baut, liest
beide.

**Freigabe:** Der Entwurf ist von der Koordination im Auftrag des Betreibers freigegeben (22.12.2026). Der Betreiber
selbst hat ihn nicht gelesen. Die Koordination hat Aufbau, Ziele und Anti-Ziele, Stufen und berührte Stellen
überflogen, nicht Zeile für Zeile geprüft. Dieser Plan gilt unter derselben Freigabe.

**Drei Stellen, an denen der Plan den Wortlaut der Spec schärft (Ergebnis gleich):**
1. Vorlauf und Nachlauf der Szene sind getauscht: Vorlauf 0,30 s, Nachlauf in Länge der Szenenblende (Grund in
   Aufgabe 1). Die Spec ist an dieser Stelle nachgezogen.
2. Die Komposition schaltet den Takt nicht am Format allein, sondern daran, dass der gesprochene Ton im Takt
   kommt (Sätze mit Wort-Zeiten). Der Arbeiter spricht jedes Hochformat im Takt, also bleibt es bei „das Format
   entscheidet“. Der Vorteil: Jeder bestehende Test und der Zweig `cc/folien-hoch` sehen im Hochformat ohne Takt
   weiter byte-gleiches HTML.
3. Das Schlagwort des Figur-Schritts läuft wie die anderen als Einblendung in der Ebene über den Schritten (über
   der Figur, in Textfarbe), nicht mehr als Text im Schritt. Nur so kann es mit seinem Satz enden.

## Global Constraints

- Öffentliches Repository: keine Namen von Personen, Marken, Rechnern; kein Stimm-, Bild- oder Videodienst beim Namen
  (auch nicht in Kommentaren, Tests, Commit-Nachrichten); „Betreiber“ statt Name; keine Schlüssel; keine Ton- oder
  Bilddateien des Musters; keine Pfade eines Rechners.
- Kein bezahlter Aufruf, auch nicht in Tests oder im Probe-Skript. Kein Laden aus dem Netz zur Laufzeit.
- Querformat und jeder Aufruf ohne Takt bleiben byte-gleich: `claw/tests/test_video_komposition_gleich.py` und alle
  bestehenden Tests von `video_stimme`, `video_slides`, `video_rendern`, `video_zusammen`, `werkbank_arbeiter` bleiben
  unverändert grün. Bestehende Tests werden nicht umgeschrieben.
- Nicht anfassen: `api/werkbank.py`, `api/chat_lesen.py`, `chat/`, `claw/chat_werkzeuge.py`,
  `workers/bereich_arbeiter.py`, `spaces/video/`, `claw/ton_dienst.py`, die `.env` im Wurzelordner.
- `claw/video_slides.py` und `video_werkbank/vorlagen/hoch.css` nur an den Stellen aus „Berührte Stellen“ der Spec.
  Größen, Dichte und Platz der Folien (`_BREITE`, `_HOEHE`, `_dichte`, `_skala`, Folien-Zweige in `_inhalt`) bleiben.
- Zahlen des Musters stehen als benannte Konstanten mit einem Satz zur Herkunft im Code („Muster: abgenommenes
  Probe-Reel vom 22.12.2026“), nie als nackte Zahl in einer Formel.
- Schwellen der Tonmessung sind Anteile der lauten Sprache (95-Prozent-Wert der Pegel des gemessenen Tons), nicht feste
  Werte: Ausklang 0,012, Pause 0,08, leise 0,05, Stille 0,03. Am Muster (laute Sprache um 5000) sind das 60, 400, 250
  und 150.
- Sprache: Deutsch mit ASCII-Umschreibung in Bezeichnern und Kommentaren wie im Bestand (`ue`, `ae`, `ss`); Texte für
  Menschen (Fehlersätze, die die Oberfläche zeigt) wie im Bestand.
- Commits: Conventional Commits, je Aufgabe einer, nur die Dateien der Aufgabe (`git add <pfad>`, nie `-a`), kein Push.
  Die Tests schreiben unter `spaces/marketing/claw/schaufenster/` einen Ordner mit Datum; er gehört nie in einen Commit.
- Tests laufen mit dem Python der gemeinsamen Umgebung aus dem Wurzelordner des Arbeitsbaums:
  `<python> -m pytest <pfade> -q -p no:cacheprovider -o addopts=""`.

## Review Focus

1. **Satz mit einem Wort oder nur Ziffern („2026.“, „Nein!“):** Zuschnitt, Wort-Zeiten, Blöcke und Zeitplan ergeben
   genau ein Wort mit positiver Dauer; kein Teilen durch null, kein leerer Block. Test in Aufgabe 2 und 6.
2. **Erkennung liefert mehr, weniger oder andere Wörter als der Text (Zahlen ausgeschrieben, Wort verschluckt):** Jedes
   Wort des eigenen Textes bekommt eine Zeit, Anfänge steigen, kein Wort endet vor seinem Anfang. Test in Aufgabe 2.
3. **Sehr leise oder verrauschte Aufnahme:** Unter dem Mindestpegel scheitert die Szene mit einem Satz, statt auf Länge
   null zu schneiden; Rauschen ohne Sprache darf nicht als Satz durchgehen. Test in Aufgabe 1 und 3.
4. **Schritt kürzer als seine Blende (Schnitt auf zwei kurze Nachbarwörter) und Blende, die vor Sekunde 0 begänne:**
   Blende wird gekürzt, kein Start unter 0, keine negative Dauer, Schritte auf einer Spur überlappen nie. Test in
   Aufgabe 5.
5. **Video aus einer einzigen Szene und Clip, der kürzer ist als Vorlauf plus Blende:** Verbinden ohne Blende bzw.
   `ZusammenFehler` mit Szenennummer, nie ein ffmpeg-Lauf mit negativem Versatz. Test in Aufgabe 10.

---

## Dateien

| Datei | Aufgabe | Verantwortung |
|---|---|---|
| `spaces/marketing/workers/video_takt.py` (neu) | 1 | Pegel, Zuschnitt eines Satzes am Ton, Konstanten des Takts |
| `spaces/marketing/workers/video_worte.py` (neu) | 2 | Wort-Zeiten: Zuordnung, Schätzung, Einrasten, Erkennung |
| `spaces/marketing/claw/video_saetze.py` | 2 | neu nur `woerter(satz)` |
| `spaces/marketing/workers/video_stimme.py` | 3 | `szene_sprechen(..., takt, endhalt_s, erkenner)`, neue Felder an `Satz` und `Gesprochen` |
| `spaces/marketing/workers/video_pruefgroessen.py` (neu) | 4, 9, 12 | P1 bis P4, Aufruf als Modul |
| `spaces/marketing/claw/video_slides.py` | 5, 7, 8 | `Schritt`, `bild_pruefen`, `zeitplan`, `komposition` im Takt |
| `spaces/marketing/claw/video_untertitel.py` (neu) | 6, 7 | Blöcke, Einblendungen, HTML und CSS der Ebene |
| `spaces/marketing/video_werkbank/vorlagen/takt.css` (neu) | 7, 8 | Regeln nur für den Takt |
| `spaces/marketing/workers/video_rendern.py` | 9 | Takt durchreichen, `ablauf.json` |
| `spaces/marketing/workers/video_zusammen.py` | 10 | Szenenblende hochkant |
| `spaces/marketing/workers/werkbank_arbeiter.py` | 11 | Hochformat mit Takt sprechen, Endhalt, Warnzeile |
| `spaces/marketing/workers/kurzform_probe.py` (neu), `video_werkbank/probe/kurzform-beispiel.json` (neu), `video_werkbank/README.md` | 12 | Probe-Skript |

Tests liegen neben dem Bestand: `workers/tests/test_video_takt.py`, `test_video_worte.py`, `test_video_stimme_takt.py`,
`test_video_pruefgroessen.py`, `test_video_rendern_takt.py`, `test_video_zusammen_blende.py`,
`test_werkbank_arbeiter_takt.py`, `test_kurzform_probe.py`; `claw/tests/test_video_takt_plan.py`,
`test_video_untertitel.py`, `test_video_takt_komposition.py`, `test_video_takt_figur.py`.

Gemeinsamer Testhelfer (Aufgabe 1 legt ihn an, spätere Aufgaben benutzen ihn): `workers/tests/ton_helfer.py` mit
`ton(dauer_s, pegel=8000, rate=24000) -> bytes` (Sinus 220 Hz, rohe 16-Bit-Daten), `stille(dauer_s, rate=24000) -> bytes`,
`als_wav(daten, rate=24000) -> bytes`.

---

## Teil 1: Ton

### Task 1: Zuschnitt am Ton (`video_takt`)

**Files:**
- Create: `spaces/marketing/workers/video_takt.py`, `spaces/marketing/workers/tests/ton_helfer.py`
- Test: `spaces/marketing/workers/tests/test_video_takt.py`

**Interfaces:**
- Produces (Konstanten, alle mit Herkunftssatz): `ABSCHNITT_S = 0.01`, `AUSKLANG_ANTEIL = 0.012`,
  `PAUSEN_ANTEIL = 0.08`, `LEISE_ANTEIL = 0.05`, `STILLE_ANTEIL = 0.03`, `LAUT_MIN = 100.0`, `RAND_VOR_S = 0.04`,
  `RAND_NACH_S = 0.06`, `TONBLENDE_S = 0.012`, `ATEMPAUSE_S = 0.30`, `STILLE_MIN_S = 0.10`, `FPS = 30`,
  `SZENENBLENDE_BILDER = 10`, `VORLAUF_S = ATEMPAUSE_S`, `NACHLAUF_S = SZENENBLENDE_BILDER / FPS`, `ENDHALT_S = 1.0`.
- Produces: `pegel(daten: bytes, rate: int) -> list[float]` (quadratischer Mittelwert je vollem Abschnitt von 10 ms,
  mono 16 Bit); `laut(p: list[float]) -> float` (95-Prozent-Wert, 0.0 bei leerer Liste);
  `class TaktFehler(ValueError)`; `@dataclass(frozen=True) class Zuschnitt: daten: bytes; ab_s: float; bis_s: float;
  laut: float`; `zuschneiden(daten: bytes, rate: int) -> Zuschnitt`.

Regeln für `zuschneiden` (Spec „Ton“): erster und letzter Abschnitt über `AUSKLANG_ANTEIL * laut`; `ab_s` = Anfang des
ersten minus `RAND_VOR_S`, `bis_s` = Ende des letzten plus `RAND_NACH_S`, beide in Sekunden der Aufnahme und auf sie
begrenzt. `daten` hat immer genau `RAND_VOR_S` vor dem ersten und `RAND_NACH_S` nach dem letzten lauten Abschnitt:
fehlt der Aufnahme Rand, wird mit Stille aufgefüllt. An beiden Kanten `TONBLENDE_S` lineares Ein- und Ausblenden.
`laut < LAUT_MIN` oder kein Abschnitt über der Schwelle: `TaktFehler`.

Vorlauf und Nachlauf weichen in einem Punkt vom Wortlaut der Spec ab, mit gleichem Ergebnis (0,40 s zwischen
Ausklingen und nächstem Wortanfang, auch über die Szenengrenze): Der Vorlauf ist die Atempause (0,30 s, 9 Bilder), der
Nachlauf hat die Länge der Szenenblende (10 Bilder). So schneidet das Verbinden genau den Nachlauf ab, der reine
Stille ist, statt in den Rand des letzten Satzes zu schneiden.

- [ ] **Step 1: Testhelfer und fehlschlagende Tests schreiben**

```python
from spaces.marketing.workers import video_takt as vt
from spaces.marketing.workers.tests.ton_helfer import ton, stille

R = 24000

def test_pegel_je_zehn_millisekunden():
    p = vt.pegel(stille(0.05) + ton(0.10), R)
    assert len(p) == 15 and max(p[:5]) == 0 and min(p[5:]) > 5000

def test_zuschnitt_laesst_genau_die_raender():
    z = vt.zuschneiden(stille(0.30) + ton(1.00) + stille(0.50), R)
    assert round(z.ab_s, 2) == 0.26 and round(z.bis_s, 2) == 1.36
    assert round(len(z.daten) / 2 / R, 2) == 1.10

def test_zuschnitt_fuellt_fehlenden_rand_mit_stille():
    z = vt.zuschneiden(ton(1.00), R)                      # Aufnahme ohne Rand
    assert z.ab_s == 0.0 and round(z.bis_s, 2) == 1.00
    assert round(len(z.daten) / 2 / R, 2) == 1.10         # trotzdem 0,04 davor und 0,06 danach

def test_leises_ausklingen_bleibt_drin():
    # Ausklang bei 2 Prozent der lauten Sprache liegt ueber der Ausklang-Schwelle (1,2 Prozent)
    z = vt.zuschneiden(ton(1.00) + ton(0.20, pegel=160) + stille(0.50), R)
    assert round(z.bis_s, 2) == 1.26

def test_kanten_sind_geblendet():
    z = vt.zuschneiden(stille(0.30) + ton(1.00) + stille(0.30), R)
    p = vt.pegel(z.daten, R)
    assert p[0] < 0.012 * z.laut and p[-1] < 0.012 * z.laut

@pytest.mark.parametrize("daten", [b"", stille(1.0), ton(1.0, pegel=40)])
def test_ohne_sprache_taktfehler(daten):
    with pytest.raises(vt.TaktFehler):
        vt.zuschneiden(daten, R)

def test_vorlauf_und_nachlauf_ergeben_die_luft_des_musters():
    assert round(vt.RAND_NACH_S + vt.ATEMPAUSE_S + vt.RAND_VOR_S, 2) == 0.40
    assert round(vt.VORLAUF_S * vt.FPS) == 9 and round(vt.NACHLAUF_S * vt.FPS) == 10
```

- [ ] **Step 2: Lauf, erwartet FAIL** (`ModuleNotFoundError: video_takt`)
- [ ] **Step 3: `video_takt.py` und `ton_helfer.py` schreiben** (Standardbibliothek; `array("h")` für die Samples)
- [ ] **Step 4: Lauf, erwartet PASS**; dazu `workers/tests/test_video_stimme.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): Zuschnitt eines Satzes am echten Ton`

### Task 2: Wort-Zeiten (`video_worte`)

**Files:**
- Create: `spaces/marketing/workers/video_worte.py`
- Modify: `spaces/marketing/claw/video_saetze.py` (nur anhängen)
- Test: `spaces/marketing/workers/tests/test_video_worte.py`, eine Testfunktion in `claw/tests/test_video_saetze.py`

**Interfaces:**
- Consumes: `video_takt.pegel`, `laut`, `PAUSEN_ANTEIL`, `STILLE_MIN_S`, `ABSCHNITT_S`.
- Produces: `video_saetze.woerter(satz: str) -> list[str]` (`satz.split()`, das Satzzeichen bleibt am Wort).
- Produces in `video_worte`: `@dataclass class Wort: text: str; start_s: float; ende_s: float`;
  `Erkannt = list[tuple[str, float, float]]`; `MODELL_VARIABLE = "WERKBANK_WORTE_MODELL"`, `MODELL_VORGABE = "small"`,
  `ZUORDNUNG_MIN = 0.5`;
  `zuordnen(woerter: list[str], erkannt: Erkannt) -> tuple[list[tuple[float, float] | None], float]` (Zeit je eigenem
  Wort oder None, dazu der Anteil zugeordneter Zeichen);
  `schaetzen(woerter: list[str], ab_s: float, bis_s: float) -> list[tuple[float, float]]`;
  `einrasten(worte: list[Wort], p: list[float], schwelle: float) -> list[Wort]`;
  `satz_worte(text: str, daten: bytes, rate: int, erkannt: Erkannt | None) -> tuple[list[Wort], str]` (Zeiten im
  zugeschnittenen Satz, Quelle `"erkannt"` oder `"geschaetzt"`);
  `erkennen(wav: Path, sprache: str = "de") -> Erkannt | None`.

Regeln:
- `zuordnen`: Wörter auf Kleinbuchstaben und Ziffern normieren; die Zeit eines erkannten Wortes gleichmäßig auf seine
  Zeichen verteilen; `difflib.SequenceMatcher(None, soll, ist, autojunk=False).get_matching_blocks()` legt Zeichen auf
  Zeichen; ein eigenes Wort bekommt den Anfang seines ersten und das Ende seines letzten getroffenen Zeichens.
- `satz_worte`: Ton-Anfang `RAND_VOR_S`, Ausklingen `Dauer - RAND_NACH_S` (der Satz ist schon zugeschnitten). Ist
  `erkannt` None oder der Anteil unter `ZUORDNUNG_MIN`: `schaetzen` zwischen Ton-Anfang und Ausklingen nach
  Zeichenzahl, Quelle `geschaetzt`. Sonst Wörter ohne Treffer in die Lücke zwischen ihren Nachbarn legen (mindestens
  0,05 s), Quelle `erkannt`. Danach in beiden Fällen: Anfänge und Enden auf den Satz begrenzen und steigend machen,
  `einrasten` mit `PAUSEN_ANTEIL * laut`, erstes Wort beginnt am Ton-Anfang, letztes Wort endet am Ausklingen.
- `einrasten` (Muster): für jedes Wort ab dem zweiten im Fenster von 0,06 s vor seinem Anfang bis
  `max(0,14 s, 0,55 * Wortdauer)` danach den ersten leisen Lauf von mindestens `STILLE_MIN_S` suchen; das Wort beginnt
  am Ende des Laufs (Ende mindestens 0,10 s danach), das Wort davor endet am Anfang des Laufs, wenn der mehr als
  0,05 s hinter dessen Anfang liegt.
- `erkennen`: Bibliothek `faster_whisper` erst hier laden, Modell aus `MODELL_VARIABLE`, `device="cpu"`,
  `compute_type="int8"`, `local_files_only=True`, `word_timestamps=True`, einmal je Prozess gehalten. Vorbild für das
  Laden: `workers/telegram_bot.py` (dort die Spracherkennung). Jeder Fehler (Bibliothek fehlt, Modell fehlt,
  Erkennung wirft): Warnzeile mit dem Typnamen und None. Nie eine Ausnahme nach außen.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
from spaces.marketing.workers import video_worte as vw
from spaces.marketing.workers.tests.ton_helfer import ton, stille

R = 24000

def _satz(*teile):            # zugeschnittener Satz: 0,04 Rand, Teile, 0,06 Rand
    return stille(0.04) + b"".join(teile) + stille(0.06)

def test_zuordnen_legt_erkannte_zeiten_auf_eigene_woerter():
    zeiten, anteil = vw.zuordnen(["Null", "Server", "stehen."],
                                 [("null", 0.1, 0.4), ("Server", 0.4, 0.9), ("stehen", 0.9, 1.4)])
    assert [tuple(round(x, 6) for x in z) for z in zeiten] == [(0.1, 0.4), (0.4, 0.9), (0.9, 1.4)] and anteil == 1.0

def test_zuordnen_ueberlebt_andere_schreibung_und_fehlendes_wort():
    zeiten, anteil = vw.zuordnen(["Seit", "2026", "gilt", "das."], [("seit", 0.0, 0.3), ("das", 1.2, 1.5)])
    assert zeiten[1] is None and zeiten[2] is None
    assert [round(x, 6) for x in zeiten[0]] == [0.0, 0.3] and [round(x, 6) for x in zeiten[3]] == [1.2, 1.5]
    assert 0.3 < anteil < 0.7

def test_satz_worte_wort_beginnt_nach_der_sprechpause():
    # die Erkennung schlaegt die Pause dem zweiten Wort zu (Anfang 0,54 statt 0,84)
    daten = _satz(ton(0.50), stille(0.30), ton(0.50))
    worte, quelle = vw.satz_worte("Eins zwei.", daten, R, [("Eins", 0.04, 0.54), ("zwei", 0.54, 1.34)])
    assert quelle == "erkannt" and round(worte[1].start_s, 2) == 0.84 and round(worte[0].ende_s, 2) == 0.54
    assert round(worte[0].start_s, 2) == 0.04 and round(worte[-1].ende_s, 2) == 1.34

def test_ohne_erkennung_geschaetzt_und_trotzdem_eingerastet():
    daten = _satz(ton(0.50), stille(0.30), ton(0.50))
    worte, quelle = vw.satz_worte("Eins zwei.", daten, R, None)
    assert quelle == "geschaetzt" and [w.text for w in worte] == ["Eins", "zwei."]
    assert round(worte[1].start_s, 2) == 0.84

def test_zu_wenig_zugeordnet_gilt_als_geschaetzt():
    _, quelle = vw.satz_worte("Eins zwei drei vier.", _satz(ton(1.0)), R, [("uff", 0.1, 0.2)])
    assert quelle == "geschaetzt"

@pytest.mark.parametrize("text", ["2026.", "Nein!", "KI"])
def test_ein_wort_hat_positive_dauer(text):
    worte, _ = vw.satz_worte(text, _satz(ton(0.4)), R, None)
    assert len(worte) == 1 and worte[0].ende_s > worte[0].start_s

def test_wortfolge_steigt_auch_bei_wirrer_erkennung():
    worte, _ = vw.satz_worte("Eins zwei drei.", _satz(ton(1.2)), R,
                             [("drei", 0.1, 0.3), ("eins", 0.9, 1.0), ("zwei", 0.2, 0.25)])
    assert all(a.start_s < a.ende_s <= b.start_s + 1e-9 for a, b in zip(worte, worte[1:]))
    assert all(0 <= w.start_s and w.ende_s <= 1.30 + 1e-9 for w in worte)

def test_erkennen_ohne_bibliothek_gibt_none(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)      # Import scheitert
    monkeypatch.setattr(vw, "_modell", None, raising=False)
    assert vw.erkennen(tmp_path / "satz.wav") is None
```

In `claw/tests/test_video_saetze.py`: `assert video_saetze.woerter("Null Server, null Sorgen.") == ["Null", "Server,", "null", "Sorgen."]`.

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `woerter` und `video_worte.py` schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**
- [ ] **Step 5: Commit** `feat(werkbank): Wort-Zeiten am Ton mit Einrasten und Rueckfall`

### Task 3: `szene_sprechen` im Takt

**Files:**
- Modify: `spaces/marketing/workers/video_stimme.py` (`Satz`, `Gesprochen`, `szene_sprechen`)
- Test: `spaces/marketing/workers/tests/test_video_stimme_takt.py`

**Interfaces:**
- Consumes: `video_takt.zuschneiden`, `TaktFehler`, Konstanten; `video_worte.satz_worte`, `erkennen`, `Wort`.
- Produces: `Satz` zusätzlich `worte: list[Wort] = field(default_factory=list)`, `aufnahme: str = ""` (Dateiname der
  Aufnahme vor dem Zuschnitt), `schnitt: tuple[float, float] | None = None` (Schnittstellen in der Aufnahme).
  `Gesprochen` zusätzlich `takt: bool = False`, `worte_quelle: str = ""`.
  `szene_sprechen(text, stimme, ordner, senden=None, sprache="de", aussprache=None, *, takt: bool = False,
  endhalt_s: float = 0.0, erkenner=None) -> Gesprochen`; `erkenner` ist `Callable[[Path, str], Erkannt | None]`,
  Vorgabe `video_worte.erkennen`.

Regeln mit `takt=True` (ohne `takt` ändert sich keine Zeile der Ausgabe):
- Nach `_vereinheitlichen`: jede Aufnahme unverändert als `ordner/satz-NN.wav` ablegen (NN ab 01), dann
  `zuschneiden`. `TaktFehler` wird `StimmeFehler("Der Sprech-Dienst lieferte einen Satz ohne hörbare Sprache.")`.
- `erkenner(ordner/satz-NN.wav, sprache)` liefert Zeiten in der Aufnahme; vor `satz_worte` um `schnitt[0]` verschieben
  (bei aufgefülltem Rand entsprechend, sodass sie zum zugeschnittenen Satz passen).
- `stimme.wav`: `VORLAUF_S` Stille, die Sätze mit je `ATEMPAUSE_S` Stille dazwischen, danach `endhalt_s` Stille, wenn
  größer 0, sonst `NACHLAUF_S`. Am Ende mit Stille auf ganze Bilder (`1 / FPS`) aufgerundet.
- `Satz.start_s` und `dauer_s` sind Lage und Länge des zugeschnittenen Satzes in der Szene; `Satz.worte` in
  Szenenzeit. `Gesprochen.takt = True`; `worte_quelle = "geschaetzt"`, sobald ein Satz geschätzt wurde, sonst
  `"erkannt"`.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
class Aufnahmen:
    """Ersetzt den HTTP-Aufruf: liefert je Satz eine vorbereitete Aufnahme."""
    def __init__(self, *aufnahmen): self.aufnahmen, self.nutzlasten = aufnahmen, []
    def __call__(self, nutzlast):
        self.nutzlasten.append(nutzlast)
        return 200, {"X-Ton-Engine": "lokal"}, als_wav(self.aufnahmen[len(self.nutzlasten) - 1])

ROH = stille(0.05) + ton(1.0) + stille(0.24)          # so kommt ein Satz aus dem Sprech-Dienst

def test_ohne_takt_bleibt_alles_wie_bisher(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH))
    assert g.takt is False and g.worte_quelle == "" and all(s.worte == [] and s.schnitt is None for s in g.saetze)
    assert round(g.saetze[1].start_s, 2) == 1.44 and not list(tmp_path.glob("satz-*.wav"))

def test_takt_vorlauf_atempause_nachlauf(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True, erkenner=lambda p, s: None)
    assert g.takt and g.worte_quelle == "geschaetzt"
    assert [round(s.start_s, 2) for s in g.saetze] == [0.30, 1.70] and [round(s.dauer_s, 2) for s in g.saetze] == [1.10, 1.10]
    assert round(g.dauer_s * 30, 6) == round(g.dauer_s * 30) and 3.13 <= g.dauer_s <= 3.17      # ganze Bilder
    assert [s.aufnahme for s in g.saetze] == ["satz-01.wav", "satz-02.wav"] and (tmp_path / "satz-02.wav").is_file()
    assert [round(x, 2) for x in g.saetze[0].schnitt] == [0.01, 1.11]

def test_takt_stille_zwischen_den_saetzen_ist_die_des_musters(tmp_path):
    g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path, senden=Aufnahmen(ROH, ROH), takt=True, erkenner=lambda p, s: None)
    with wave.open(str(g.wav)) as w:
        p = video_takt.pegel(w.readframes(w.getnframes()), w.getframerate())
    still = [i for i, x in enumerate(p) if x < 0.03 * video_takt.laut(p)]
    mitte = [i for i in still if 130 < i < 180]                      # Luecke zwischen Satz 1 und Satz 2
    assert 38 <= len(mitte) <= 42

def test_takt_endhalt_statt_nachlauf(tmp_path):
    kurz = vs.szene_sprechen("Eins.", "s", tmp_path / "a", senden=Aufnahmen(ROH), takt=True, erkenner=lambda p, s: None)
    lang = vs.szene_sprechen("Eins.", "s", tmp_path / "b", senden=Aufnahmen(ROH), takt=True, endhalt_s=1.0,
                             erkenner=lambda p, s: None)
    assert 0.62 <= lang.dauer_s - kurz.dauer_s <= 0.70

def test_takt_worte_in_szenenzeit_aus_der_erkennung(tmp_path):
    roh = stille(0.05) + ton(0.5) + stille(0.24) + ton(0.5) + stille(0.2)
    erk = lambda p, s: [("Eins", 0.05, 0.55), ("zwei", 0.55, 1.29)]          # Zeiten in der Aufnahme
    g = vs.szene_sprechen("Eins zwei.", "s", tmp_path, senden=Aufnahmen(roh), takt=True, erkenner=erk)
    w = g.saetze[0].worte
    assert g.worte_quelle == "erkannt" and [x.text for x in w] == ["Eins", "zwei."]
    assert round(w[0].start_s, 2) == 0.34 and round(w[1].start_s, 2) == 1.08       # Vorlauf 0,30 + Rand 0,04; nach der Pause

def test_takt_satz_ohne_sprache_scheitert_mit_einem_satz(tmp_path):
    with pytest.raises(vs.StimmeFehler):
        vs.szene_sprechen("Eins.", "s", tmp_path, senden=Aufnahmen(stille(1.0)), takt=True, erkenner=lambda p, s: None)

def test_zwei_tempi_gleiche_luft(tmp_path):
    for nr, dauer in enumerate((1.4, 0.7)):                # derselbe Satz langsam und schnell
        roh = stille(0.05) + ton(dauer) + stille(0.24)
        g = vs.szene_sprechen("Eins. Zwei.", "s", tmp_path / str(nr), senden=Aufnahmen(roh, roh), takt=True,
                              erkenner=lambda p, s: None)
        ende_1 = g.saetze[0].start_s + g.saetze[0].dauer_s - 0.06
        assert round(g.saetze[1].start_s + 0.04 - ende_1, 2) == 0.40
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `szene_sprechen` erweitern** (der Zweig ohne `takt` bleibt Zeile für Zeile stehen)
- [ ] **Step 4: Lauf, erwartet PASS**; `workers/tests/test_video_stimme.py` und `test_werkbank_arbeiter.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): szene_sprechen im Takt mit Atempause und Wort-Zeiten`

### Task 4: Prüfgrößen am Ton (P1, P2, P4)

**Files:**
- Create: `spaces/marketing/workers/video_pruefgroessen.py`
- Test: `spaces/marketing/workers/tests/test_video_pruefgroessen.py`

**Interfaces:**
- Consumes: `video_takt.pegel`, `laut`, Anteile.
- Produces: `P1_GRENZE_S = 0.10`, `P4_SPANNE_S = (0.30, 0.50)`;
  `wav_lesen(pfad: Path) -> tuple[bytes, int]` (mono 16 Bit; Stereo wird gemittelt);
  `p1(daten: bytes, rate: int, wortanfaenge: list[float]) -> dict`;
  `p2(aufnahme: bytes, rate: int, schnitt: tuple[float, float]) -> dict`;
  `p4(daten: bytes, rate: int, luecken: list[tuple[float, float]]) -> dict`.
  Jedes Ergebnis: `{"bestanden": bool, "schlechtester": float, "faelle": [...]}`; `faelle` nennt nur, was durchfällt
  (Zeit und Messwert).

Regeln: P1: je Wortanfang die Zeit bis zum ersten Abschnitt über `PAUSEN_ANTEIL * laut`; durchgefallen ab
`P1_GRENZE_S`. P2: kein Abschnitt über `LEISE_ANTEIL * laut` hinter `schnitt[1]` und keiner vor `schnitt[0]`
(`laut` der Aufnahme). P4: je erwarteter Lücke (Ausklingen des einen, Wortanfang des nächsten Satzes) der stille Lauf
(Abschnitte unter `STILLE_ANTEIL * laut`), der die Mitte der Lücke enthält; bestanden innerhalb `P4_SPANNE_S`.

- [ ] **Step 1: Fehlschlagende Tests schreiben** – je Prüfgröße ein Fall, der besteht, und einer, der durchfällt:

```python
def test_p1_besteht_wenn_das_wort_am_ton_beginnt():
    daten = ton(0.5) + stille(0.3) + ton(0.5)
    assert vp.p1(daten, R, [0.0, 0.80])["bestanden"] is True

def test_p1_faellt_durch_wenn_das_wort_in_der_pause_beginnt():
    e = vp.p1(ton(0.5) + stille(0.3) + ton(0.5), R, [0.0, 0.55])
    assert e["bestanden"] is False and round(e["schlechtester"], 2) == 0.25 and len(e["faelle"]) == 1

def test_p2_besteht_am_ausgeklungenen_satz_und_faellt_am_abgeschnittenen():
    aufnahme = stille(0.05) + ton(1.0) + stille(0.24)
    assert vp.p2(aufnahme, R, (0.01, 1.11))["bestanden"] is True
    assert vp.p2(aufnahme, R, (0.01, 0.90))["bestanden"] is False        # 0,15 s Sprache hinter dem Schnitt

def test_p4_misst_die_stille_um_die_luecke():
    daten = ton(1.0) + stille(0.40) + ton(1.0)
    assert vp.p4(daten, R, [(1.0, 1.40)])["bestanden"] is True
    zu_kurz = vp.p4(ton(1.0) + stille(0.20) + ton(1.0), R, [(1.0, 1.20)])
    assert zu_kurz["bestanden"] is False and round(zu_kurz["schlechtester"], 2) == 0.20
    assert vp.p4(ton(1.0) + stille(0.70) + ton(1.0), R, [(1.0, 1.70)])["bestanden"] is False

def test_schwellen_haengen_an_der_lautstaerke_nicht_am_absoluten_pegel():
    leise = ton(0.5, pegel=800) + stille(0.3) + ton(0.5, pegel=800)
    assert vp.p1(leise, R, [0.0, 0.80])["bestanden"] is True and vp.p1(leise, R, [0.0, 0.55])["bestanden"] is False
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: Modul schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**
- [ ] **Step 5: Commit** `feat(werkbank): Pruefgroessen P1, P2 und P4 am Ton`

---

## Teil 2: Untertitel und Bildfolge in der Szene

Die Rechnung der Schnittpunkte (Aufgabe 5) steht vor den Untertiteln, weil ein Block an einem Schnitt beginnt.

### Task 5: Bildplan und Zeitplan im Takt

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py` (`Schritt`, `_felder`, `_felder_fehler` nur Zweig `bildszene`,
  `bild_pruefen`, `zeitplan`)
- Test: `spaces/marketing/claw/tests/test_video_takt_plan.py`

**Interfaces:**
- Consumes: `Satz.worte`, `Satz.start_s`; `video_saetze.woerter`.
- Produces: Konstanten `SCHRITTE_MAX_HOCH = 16`, `SCHNITT_VOR_WORT_S = 0.06`, `BLENDE_SATZ_BILDER = 10`,
  `BLENDE_INNEN_BILDER = 7`, `TAKT_FPS = 30`, `BEWEGUNGEN = {"rein": (1.00, 1.14), "raus": (1.17, 1.04),
  "nah": (1.24, 1.32)}`.
- `Schritt` zusätzlich (alle mit Vorgabe, damit bestehende Aufrufe und Vergleiche gleich bleiben): `ab_satz: int = 0`,
  `ab_wort: int = 0`, `schnitt_s: float | None = None` (Zeit, ab der der Schritt gilt), `blende_s: float = 0.0`
  (Einblenden ab `start_s`), `fahrt: tuple[float, float] | None = None` (Maßstab am Anfang und Ende des Schritts),
  `spur: int = 0` (0 oder 1).
- `bild_pruefen(bild, saetze, format="quer", worte: list[int] | None = None) -> list[str]` (`worte` = Zahl der Wörter
  je Satz).
- `zeitplan(bild, saetze, dauer_s, takt: bool = False) -> list[Schritt]`. Ohne `takt` exakt wie heute (neue Felder
  bleiben auf ihrer Vorgabe).

Regeln `bild_pruefen`:
- Quer: `ab_wort` oder `bewegung` in einem Schritt ist ein Fehler („… gibt es nur im Hochformat“); Schrittzahl 2 bis 5.
- Hoch: 2 bis `SCHRITTE_MAX_HOCH` Schritte. `ab_wort` freiwillig, ganze Zahl ab 0; mit `worte` kleiner als die
  Wortzahl seines Satzes. Statt „ab_satz steigt“ gilt: die Paare (`ab_satz`, `ab_wort`) steigen streng. `bewegung` nur
  auf `bildszene` und nur ein Schlüssel aus `BEWEGUNGEN`. `schlagwort` der `bildszene` ist freiwillig (steht es da,
  gilt `SCHLAGWORT_MAX` weiter). `_felder` lässt `ab_wort` wie `ab_satz` aus den Feldern.

Regeln `zeitplan(takt=True)` (Spec „Bildfolge“; alle Zeiten auf ganze Bilder gerundet):
- `schnitt_s`: Schritt 1 bei 0; sonst Anfang des Wortes `ab_wort` im Satz `ab_satz` minus `SCHNITT_VOR_WORT_S`.
- `blende_s`: `BLENDE_SATZ_BILDER` Bilder bei `ab_wort == 0`, die Blende endet am Schnitt; `BLENDE_INNEN_BILDER` bei
  `ab_wort > 0`, sie beginnt 4 Bilder vor dem Schnitt und endet 3 danach (allgemein: aufgerundete Hälfte davor).
  0 bei Schritt 1, zwischen zwei Folien (keiner der beiden aus `VOLLBILD_VORLAGEN`) und zwischen zwei `bildszene`
  mit derselben `datei`.
- Kappe: Die Blende eines Schritts ist höchstens halb so lang wie die Zeit vom Schnitt davor bis zu seinem Schnitt
  und höchstens halb so lang wie die Zeit von seinem Schnitt bis zum nächsten (beim letzten bis `dauer_s`), in
  ganzen Bildern abgerundet. So überlappen zwei Schritte derselben Spur nie.
- `start_s = schnitt_s - Anteil der Blende vor dem Schnitt`, nie unter 0. Ein Schritt steht, bis die Blende des
  nächsten fertig ist (`start_s + blende_s` des nächsten), der letzte bis `dauer_s`.
- `spur`: wechselt 0, 1, 0, 1 … (zwei Schritte, die sich überlappen, liegen nie auf derselben Spur).
- `fahrt` nur für `bildszene`: Bewegung aus dem Feld `bewegung`, sonst `rein` bei geradem, `raus` bei ungeradem Index
  der Bildgruppe. Aufeinanderfolgende `bildszene` mit derselben `datei` bilden eine Gruppe mit einer Fahrt über die
  ganze Gruppe; jeder Schritt bekommt seinen Abschnitt daraus (linear nach Zeit), sodass am harten Wechsel der Maßstab
  gleich bleibt. Anfang der Gruppe und Ende der Gruppe tragen genau die Werte aus `BEWEGUNGEN`.
- `einblendungen` wie heute (Startzeiten der weiteren Sätze im Schritt).

- [ ] **Step 1: Fehlschlagende Tests schreiben** (Helfer `_saetze()` baut `Satz` mit `worte` von Hand)

```python
def _satz(start, *worte):     # worte: (text, anfang, ende) in Szenenzeit
    return Satz(" ".join(w[0] for w in worte), start, worte[-1][2] + 0.06 - start,
                worte=[Wort(*w) for w in worte])

S = [_satz(0.30, ("Null", 0.34, 0.80), ("Server", 0.80, 1.30), ("stehen.", 1.30, 1.84)),
     _satz(2.20, ("Alles", 2.24, 2.70), ("laeuft.", 2.70, 3.30))]
B = lambda *schritte: {"schritte": list(schritte)}
bs = lambda datei, **k: {"vorlage": "bildszene", "datei": datei, **k}

def test_quer_kennt_kein_ab_wort_und_keine_bewegung():
    f = vsl.bild_pruefen(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"},
                           {"vorlage": "titel", "ab_satz": 1, "ab_wort": 1, "titel": "B"}), 2)
    assert any("ab_wort" in x and "Hochformat" in x for x in f)

def test_hoch_erlaubt_sechzehn_schritte_und_schritt_mitten_im_satz():
    plan = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1))
    assert vsl.bild_pruefen(plan, 2, "hoch", worte=[3, 2]) == []
    assert vsl.bild_pruefen(B(*[bs("a/1.png", ab_satz=0, ab_wort=i) for i in range(17)]), 1, "hoch") != []

@pytest.mark.parametrize("zweiter", [dict(ab_satz=0, ab_wort=0), dict(ab_satz=0, ab_wort=3), dict(ab_satz=0, ab_wort=-1),
                                     dict(ab_satz=0, ab_wort=True), dict(ab_satz=0, ab_wort=1, bewegung="quer")])
def test_hoch_falsches_ab_wort_oder_bewegung_ist_ein_fehler(zweiter):
    assert vsl.bild_pruefen(B(bs("a/1.png", ab_satz=0), bs("a/2.png", **zweiter)), 2, "hoch", worte=[3, 2]) != []

def test_takt_schnitt_am_wort_und_blenden():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1)),
                        S, 4.0, takt=True)
    assert [round(p.schnitt_s, 3) for p in plan] == [0.0, 1.233, 2.167]         # 1,30-0,06 und 2,24-0,06 auf Bilder
    assert [round(p.blende_s * 30) for p in plan] == [0, 7, 10]
    assert round(plan[1].start_s, 3) == round(1.233 - 4 / 30, 3)                # mittig um den Schnitt
    assert round(plan[2].start_s + plan[2].blende_s, 3) == 2.167                # endet am Schnitt
    assert round(plan[0].start_s + plan[0].dauer_s, 3) == round(plan[1].start_s + plan[1].blende_s, 3)
    assert round(plan[2].start_s + plan[2].dauer_s, 3) == 4.0 and [p.spur for p in plan] == [0, 1, 0]
    assert [(p.ab_satz, p.ab_wort) for p in plan] == [(0, 0), (0, 2), (1, 0)]

def test_takt_gleiches_bild_ohne_blende_mit_durchgehender_fahrt():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/1.png", ab_satz=0, ab_wort=2), bs("a/2.png", ab_satz=1)),
                        S, 4.0, takt=True)
    assert plan[1].blende_s == 0 and round(plan[0].start_s + plan[0].dauer_s, 3) == round(plan[1].start_s, 3)
    assert plan[0].fahrt[0] == 1.00 and plan[0].fahrt[1] == plan[1].fahrt[0] and plan[1].fahrt[1] == 1.14
    assert plan[2].fahrt == (1.17, 1.04)

def test_takt_bewegung_aus_dem_feld():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, bewegung="nah"), bs("a/2.png", ab_satz=1)), S, 4.0, takt=True)
    assert plan[0].fahrt == (1.24, 1.32) and "bewegung" in plan[0].felder

def test_takt_kurzer_schritt_kuerzt_die_blende_und_nichts_beginnt_vor_null():
    eng = [_satz(0.05, ("A", 0.09, 0.19), ("B", 0.19, 0.29), ("C.", 0.29, 0.60))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=1), bs("a/3.png", ab_satz=0, ab_wort=2)),
                        eng, 1.0, takt=True)
    assert all(p.start_s >= 0 and p.dauer_s > 0 and p.blende_s >= 0 for p in plan)
    for a, b in zip(plan, plan[2:]):                                           # gleiche Spur ueberlappt nie
        assert a.start_s + a.dauer_s <= b.start_s + 1e-9

def test_takt_folie_auf_folie_wechselt_hart():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"}, {"vorlage": "zahl", "ab_satz": 1, "zahl": "0",
                          "einheit": "x", "erklaerung": "y"}), S, 4.0, takt=True)
    assert plan[1].blende_s == 0

def test_ohne_takt_bleiben_die_neuen_felder_auf_vorgabe():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B")), S, 4.0)
    assert plan[1] == vsl.Schritt("bildszene", {"datei": "a/2.png", "schlagwort": "B"}, 2.2, 1.8, [])
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `Schritt`, `bild_pruefen`, `zeitplan` erweitern**
- [ ] **Step 4: Lauf, erwartet PASS**; alle `claw/tests/test_video_*.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): Bildplan und Zeitplan im Takt mit Schnitt am Wort`

### Task 6: Untertitel-Blöcke und Einblendungen (Rechnung)

**Files:**
- Create: `spaces/marketing/claw/video_untertitel.py`
- Test: `spaces/marketing/claw/tests/test_video_untertitel.py`

**Interfaces:**
- Consumes: `Schritt` (mit `ab_satz`, `ab_wort`, `schnitt_s`, `start_s`, `blende_s`, `vorlage`, `felder`), `Satz.worte`,
  `video_slides.VOLLBILD_VORLAGEN`.
- Produces: `BLOCK_WORTE_MAX = 3`, `BLOCK_ZEICHEN_MAX = 15`, `BLOCK_NACHHALL_S = 0.45`, `SATZENDE_NACH_S = 0.10`,
  `NACH_BLENDENBEGINN_S = 0.08`, `AUSBLENDEN_S = 0.11`, `AUFPLOPPEN_S = 0.13`, `ZWEI_ZEILEN_AB = 11`,
  `GROESSE_MAX_PX = 172`, `GROESSE_FIGUR_MAX_PX = 120`, `BREITE_PX = 850`, `ZEICHEN_EM = 0.52`, `GELB = "#FFE600"`,
  `MITTE_X = 505`, `MITTE_Y = 1240`, `MITTE_Y_FIGUR = 1372`.
- `@dataclass class Block: satz: int; worte: list[Wort]; start_s: float; ende_s: float; zeilen: list[str];
  groesse_px: int; lage: str` (`"mitte"` oder `"figur"`).
- `@dataclass class Einblendung: schritt: int; text: str; start_s: float; ende_s: float; auf_grund: bool`.
- `bloecke(saetze: list[Satz], plan: list[Schritt]) -> list[Block]`;
  `einblendungen(saetze: list[Satz], plan: list[Schritt]) -> list[Einblendung]`;
  `satz_grenze(nr: int, saetze, plan) -> float` (späteste Zeit, zu der Block und Einblendung des Satzes `nr` weg sind).

Regeln (Spec „Untertitel“):
- Neuer Block, wenn mit dem Wort ein Schritt beginnt (`(ab_satz, ab_wort)`), wenn das Wort davor auf `.,;:!?…` endet,
  wenn der Block `BLOCK_WORTE_MAX` Wörter hat oder mit dem Wort (samt Leerzeichen) über `BLOCK_ZEICHEN_MAX` Zeichen
  käme. Ein einzelnes Wort über der Grenze ist ein eigener Block. Jeder Satz beginnt einen neuen Block.
- `satz_grenze`: `Ausklingen + SATZENDE_NACH_S` (Ausklingen = Ende des letzten Wortes), höchstens der Anfang des ersten
  Wortes des nächsten Satzes, und, wenn ein Schritt mit dem nächsten Satz oder später beginnt, höchstens dessen
  `start_s + NACH_BLENDENBEGINN_S`.
- Block: von `start_s` seines ersten Wortes bis zum Anfang des nächsten Blocks, höchstens `BLOCK_NACHHALL_S` nach dem
  Ende seines letzten Wortes; der letzte Block eines Satzes bis `satz_grenze`, mindestens 0,2 s lang, aber nie über
  den Anfang des nächsten Blocks.
- Ein Block wird nur gezeigt, wenn der Schritt, der zu seinem ersten Wort gilt (letzter Schritt mit `schnitt_s` nicht
  nach dem Wortanfang), aus `VOLLBILD_VORLAGEN` ist; `lage = "figur"` auf `avatar`.
- Zeilen: Großbuchstaben. Über `ZWEI_ZEILEN_AB` Zeichen und mehr als ein Wort: zwei Zeilen an der Wortgrenze, die die
  Längen am nächsten angleicht. `groesse_px = min(Obergrenze, BREITE_PX / (ZEICHEN_EM * längste Zeile))`, Obergrenze
  `GROESSE_MAX_PX`, auf der Figur `GROESSE_FIGUR_MAX_PX`.
- Einblendung: für jeden Vollbild-Schritt mit nicht leerem `schlagwort`. Start `schnitt_s` (Schritt 1: Anfang des
  ersten Wortes). Ende: `satz_grenze` des Satzes `ab_satz`, höchstens `start_s + NACH_BLENDENBEGINN_S` des nächsten
  Schritts. `auf_grund` auf `avatar` (Schrift in Textfarbe, weil der Grund hell sein kann).

- [ ] **Step 1: Fehlschlagende Tests schreiben** (Sätze `S` und Helfer wie in Aufgabe 5; Plan über `vsl.zeitplan(..., takt=True)`)

```python
PLAN = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=0, ab_wort=2),
                      bs("a/3.png", ab_satz=1, schlagwort="LAEUFT")), S, 4.0, takt=True)

def test_block_bricht_am_schritt_und_am_satz():
    b = vu.bloecke(S, PLAN)
    assert [[w.text for w in x.worte] for x in b] == [["Null", "Server"], ["stehen."], ["Alles", "laeuft."]]
    assert [x.satz for x in b] == [0, 0, 1]

def test_block_bricht_nach_drei_woertern_nach_satzzeichen_und_ueber_fuenfzehn_zeichen():
    lang = [_satz(0.3, ("Ja,", .34, .5), ("wir", .5, .6), ("sind", .6, .7), ("da", .7, .8), ("und", .8, .9),
                  ("Verfuegbarkeit", .9, 1.5), ("zaehlt.", 1.5, 2.0))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=6)), lang, 2.6, takt=True)
    assert [[w.text for w in x.worte] for x in vu.bloecke(lang, plan)] == [
        ["Ja,"], ["wir", "sind", "da"], ["und"], ["Verfuegbarkeit"], ["zaehlt."]]

def test_blockzeiten_und_satzende():
    b = vu.bloecke(S, PLAN)
    assert round(b[0].start_s, 2) == 0.34 and round(b[0].ende_s, 2) == 1.30      # bis zum naechsten Block
    grenze = vu.satz_grenze(0, S, PLAN)
    assert round(grenze, 3) == round(min(1.84 + 0.10, PLAN[2].start_s + 0.08), 3) and round(b[1].ende_s, 3) == round(grenze, 3)
    assert round(b[2].ende_s, 2) == 3.40                                          # letzter Satz: Ausklingen + 0,10

def test_block_steht_nie_ueber_dem_bild_des_naechsten_satzes():
    for x in vu.bloecke(S, PLAN):
        assert x.ende_s <= vu.satz_grenze(x.satz, S, PLAN) + 1e-9

def test_zeilen_und_groesse():
    b = vu.bloecke(S, PLAN)
    assert b[0].zeilen == ["NULL SERVER"] and b[0].groesse_px == round(850 / (0.52 * 11))
    zwei = [_satz(0.3, ("Verfuegbarkeit", .34, 1.0), ("zaehlt.", 1.0, 1.5))]
    lang = vu.bloecke(zwei, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=1)), zwei, 2.0, takt=True))
    assert lang[0].zeilen == ["VERFUEGBARKEIT"] and lang[0].groesse_px == round(850 / (0.52 * 14))
    kurz = [_satz(0.3, ("KI", .34, 1.0), ("hilft.", 1.0, 1.5))]
    gross = vu.bloecke(kurz, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=1)), kurz, 2.0, takt=True))
    assert gross[0].zeilen == ["KI"] and gross[0].groesse_px == 172           # Obergrenze

def test_zwei_zeilen_ab_zwoelf_zeichen():
    s = [_satz(0.3, ("Ohne", .34, .6), ("jeden", .6, .9), ("Server.", .9, 1.5)), _satz(1.9, ("Gut.", 1.94, 2.3))]
    b = vu.bloecke(s, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), s, 3.0, takt=True))
    assert [w.text for w in b[0].worte] == ["Ohne", "jeden"] and b[0].zeilen == ["OHNE JEDEN"]
    t = [_satz(0.3, ("Null", .34, .6), ("Ausfaelle", .6, 1.5)), _satz(1.9, ("Gut.", 1.94, 2.3))]
    c = vu.bloecke(t, vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), t, 3.0, takt=True))
    assert c[0].zeilen == ["NULL", "AUSFAELLE"]                               # 14 Zeichen, zwei Zeilen

def test_kein_block_auf_folien_und_kleiner_auf_der_figur():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"}, {"vorlage": "avatar", "ab_satz": 1}), S, 4.0, takt=True)
    b = vu.bloecke(S, plan)
    assert [x.satz for x in b] == [1] and b[0].lage == "figur" and b[0].groesse_px <= 120

def test_einblendung_endet_mit_satz_oder_schritt():
    e = vu.einblendungen(S, PLAN)
    assert [(x.schritt, x.text) for x in e] == [(0, "NULL"), (2, "LAEUFT")]
    assert round(e[0].ende_s, 3) == round(PLAN[1].start_s + 0.08, 3)             # ihr Schritt endet mitten im Satz
    assert round(e[1].ende_s, 2) == 3.40 and e[0].auf_grund is False

def test_einblendung_ueber_mehrere_saetze_endet_mit_dem_ersten():
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=1, ab_wort=1)), S, 4.0, takt=True)
    assert round(vu.einblendungen(S, plan)[0].ende_s, 2) == 1.94                  # Ausklingen Satz 1 + 0,10

def test_satz_mit_einem_wort():
    eins = [_satz(0.3, ("Nein!", 0.34, 0.9)), _satz(1.3, ("Doch.", 1.34, 1.9))]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=1)), eins, 2.5, takt=True)
    b = vu.bloecke(eins, plan)
    assert len(b) == 2 and all(x.ende_s > x.start_s and x.zeilen for x in b)
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: Modul schreiben** (nur Rechnung; HTML und CSS kommen in Aufgabe 7)
- [ ] **Step 4: Lauf, erwartet PASS**
- [ ] **Step 5: Commit** `feat(werkbank): Untertitel-Bloecke und Einblendungen am Wort`

### Task 7: Komposition im Takt

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py` (`komposition`; in `_inhalt` nur die Zweige `bildszene`, `clipszene`)
- Modify: `spaces/marketing/claw/video_untertitel.py` (HTML und CSS der Ebene)
- Create: `spaces/marketing/video_werkbank/vorlagen/takt.css`
- Test: `spaces/marketing/claw/tests/test_video_takt_komposition.py`

**Interfaces:**
- Consumes: Aufgabe 5 und 6.
- Produces: `komposition(szene, plan, marke, ton_datei, dauer_s, erklaer=None, mund_css="", saetze=None) -> str`. Der
  Takt gilt genau dann, wenn `format_von(szene) == "hoch"` und `saetze` eine Liste ist, deren Sätze `worte` tragen.
  Ohne das ist das HTML byte-gleich zu heute (auch im Hochformat).
- `video_untertitel.ebene(bloecke: list[Block], einblendungen: list[Einblendung], dauer_s: float) -> tuple[str, str]`
  (HTML der Ebene, CSS der Keyframes).

Regeln im Takt:
- Schrittzeile: `data-start`/`data-duration` aus `start_s`/`dauer_s`; `data-track-index` 1 bei `spur == 0`, 4 bei
  `spur == 1`; das `<video>` der Clip-Szene auf 3 bzw. 5. Spätere Schritte liegen über früheren (`z-index` nach
  Index). `blende_s > 0`: Klasse `einblenden` und `--blende:<s>s` am Schritt (Deckkraft 0 auf 1, zählt ab Start des
  Schritts). Getestet am 22.12.: Der Renderer blendet so zwei überlappende Schritte auf verschiedenen Spuren.
- `bildszene` mit `fahrt`: statt `zoom` die Klasse `fahrt` mit `--von`, `--bis` (drei Nachkommastellen) und
  `--fahrt-dauer` (Schrittdauer, linear). Das Wort `zoom` kommt im Körper des HTML dann nicht vor.
- `bildszene` und `clipszene`: kein `schleier`, kein Schlagwort, keine Unterzeile im Schritt.
- `szene["uebergang"] == "blende"` wird übergangen (kein `.blende`-Element).
- Nach den Schritten die Ebene aus `ebene(...)`: je Block ein Element außerhalb der Schritte mit Keyframes über die
  ganze Szenendauer (unsichtbar, Aufploppen `AUFPLOPPEN_S` ab `start_s`, sichtbar, Ausblenden über `AUSBLENDEN_S`,
  das bei `ende_s` endet); je Wort ein `<span>` mit eigener Farb-Animation (weiß, `GELB` vom Anfang des Wortes bis zum
  Anfang des nächsten, das letzte bis zum Ende des Blocks). Einblendungen ebenso, oben in der sicheren Zone
  (Mitte x 505, Oberkante y 232), Schriftgröße über `_s_schlagwort(text, "hoch")`. Prozentwerte der Keyframes mit vier
  Nachkommastellen; alle Texte durch `html.escape`.
- `takt.css` hängt nach `hoch.css` am Stil, nur im Takt. Es enthält die Regeln für `einblenden`, `fahrt`, Block
  (Anzeigeschrift `var(--anzeige)` bzw. die Variable, die `stil.css` für Überschriften nutzt, schwerstes geladenes
  Gewicht, Großbuchstaben, schwarze Kontur und Schatten, mittig um `MITTE_X`/`MITTE_Y`) und Einblendung.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
MARKE = {"akzent": "#22AA66"}
def _html(bild, saetze=S, dauer=4.0, **szene):
    plan = vsl.zeitplan(bild, saetze, dauer, takt=True)
    for i, p in enumerate(plan, 1):
        if p.vorlage == "bildszene": p.felder = {**p.felder, "bild_name": f"bild{i}.png"}
    return vsl.komposition({"format": "hoch", **szene}, plan, MARKE, "ton.wav", dauer, saetze=saetze)

BILD = B(bs("a/1.png", ab_satz=0, schlagwort="NULL"), bs("a/2.png", ab_satz=0, ab_wort=2), bs("a/3.png", ab_satz=1))

def test_ohne_saetze_ist_hochformat_byte_gleich_wie_bisher():
    alt = B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B"))
    plan = vsl.zeitplan(alt, S, 4.0)
    a = vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0)
    assert "untertitel" not in a and "schleier" in a and a == vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0, saetze=None)

def test_quer_mit_saetzen_bleibt_ohne_takt():
    plan = vsl.zeitplan(B({"vorlage": "titel", "ab_satz": 0, "titel": "A"}, {"vorlage": "titel", "ab_satz": 1, "titel": "B"}), S, 4.0)
    assert vsl.komposition({}, plan, MARKE, "ton.wav", 4.0, saetze=S) == vsl.komposition({}, plan, MARKE, "ton.wav", 4.0)

def test_takt_spuren_blende_und_fahrt():
    h = _html(BILD)
    assert re.search(r'id="schritt2"[^>]*data-track-index="4"', h) and re.search(r'id="schritt3"[^>]*data-track-index="1"', h)
    assert re.search(r'id="schritt2" class="[^"]*einblenden[^"]*"[^>]*--blende:0\.233s', h)
    assert 'class="bewegung fahrt"' in h and "--von:1.000" in h and "--bis:1.140" in h and "zoom" not in h.split("<body>")[1]

def test_takt_kein_balken_und_keine_unterzeile():
    h = _html(B(bs("a/1.png", ab_satz=0, schlagwort="TEMPO", unterzeile="Zeile darunter"), bs("a/2.png", ab_satz=1)))
    koerper = h.split("<body>")[1]
    assert "schleier" not in koerper and "Zeile darunter" not in koerper and koerper.count("TEMPO") == 1
    assert 'class="ut-einblendung' in koerper and "auf-grund" not in koerper

def test_takt_untertitel_ebene_mit_gelbem_wort():
    h = _html(BILD)
    koerper = h.split("<body>")[1]
    assert koerper.count('class="ut-block') == 3 and ">NULL</span>" in koerper and ">SERVER</span>" in koerper
    assert "#FFE600" in h and koerper.index('class="ut-block') > koerper.index('id="schritt3"')
    # die Farbe des gesprochenen Worts ist fest und haengt nicht an der Marke
    css = vu.ebene(vu.bloecke(S, vsl.zeitplan(BILD, S, 4.0, takt=True)), [], 4.0)[1]
    assert "#FFE600" in css and "var(--akzent" not in css and "22AA66" not in css

def test_takt_block_keyframes_liegen_an_den_blockzeiten():
    plan = vsl.zeitplan(BILD, S, 4.0, takt=True)
    b = vu.bloecke(S, plan)
    _, css = vu.ebene(b, [], 4.0)
    assert f"{b[0].start_s / 4.0 * 100:.4f}%" in css and f"{b[0].ende_s / 4.0 * 100:.4f}%" in css

def test_takt_uebergang_blende_wird_uebergangen():
    assert 'class="blende' not in _html(BILD, uebergang="blende")

def test_takt_texte_sind_maskiert():
    boese = [_satz(0.30, ("<b>", 0.34, 0.80), ("&", 0.80, 1.30), ("x.", 1.30, 1.84))]
    h = _html(B(bs("a/1.png", ab_satz=0, schlagwort="<i>"), bs("a/2.png", ab_satz=0, ab_wort=2)), boese, 2.5)
    assert "<b>" not in h.split("<body>")[1] and "&lt;B&gt;" in h and "&lt;I&gt;" in h.upper()

def test_takt_css_nur_im_takt():
    assert "ut-block" in _html(BILD).split("<body>")[0]
    plan = vsl.zeitplan(B(bs("a/1.png", ab_satz=0, schlagwort="A"), bs("a/2.png", ab_satz=1, schlagwort="B")), S, 4.0)
    assert "ut-block" not in vsl.komposition({"format": "hoch"}, plan, MARKE, "ton.wav", 4.0)
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `ebene`, `takt.css` und den Takt-Zweig in `komposition`/`_inhalt` schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**; alle `claw/tests/test_video_*.py` unverändert grün (insbesondere
  `test_video_komposition_gleich.py`, `test_video_format.py`, `test_video_bildszene.py`, `test_video_clipszene.py`)
- [ ] **Step 5: Commit** `feat(werkbank): Komposition im Takt mit Blenden und Wort-Untertiteln`

### Task 8: Figur-Schritt im Takt, keine Beschriftung der Figur

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py` (in `_inhalt` nur der Zweig `avatar`; `_avatar_hoch` bleibt für den
  Weg ohne Takt), `spaces/marketing/video_werkbank/vorlagen/takt.css`
- Test: `spaces/marketing/claw/tests/test_video_takt_figur.py`

**Interfaces:**
- Consumes: Aufgabe 7; `video_untertitel.MITTE_Y_FIGUR`, `GROESSE_FIGUR_MAX_PX`.
- Produces: `AVATAR_TAKT_FIGUR = 640`, `AVATAR_TAKT_OBEN = 554` (Oberkante der Figur) in `video_slides`.

Regeln im Takt: Der Figur-Schritt zeigt im Schritt nur die Figur (kein `avatartext`, keine Unterzeile), mit fester
Größe `AVATAR_TAKT_FIGUR` und Oberkante `AVATAR_TAKT_OBEN`, waagrecht mittig in der sicheren Zone. Sein Schlagwort
läuft als Einblendung (`auf_grund`) über der Figur, der Block (`lage == "figur"`) darunter. Zwei Zeilen Block in
`GROESSE_FIGUR_MAX_PX` um `MITTE_Y_FIGUR` dürfen die Figur nicht berühren und nicht aus der sicheren Zone (y 232 bis
1516) laufen; zwei Zeilen Einblendung ab y 232 dürfen die Figur nicht berühren.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
ERKLAER = {"firma": "Beispiel", "titel": "Thema", "stufe": "", "stufe_nr": None, "stufen": 0, "figur": "tux",
           "figur_name": "Pinguin-Name", "figur_gross": True, "schild": "Schild-Hinweis"}

def test_figur_block_und_einblendung_ueberdecken_sich_nicht():
    unten = vsl.AVATAR_TAKT_OBEN + vsl.AVATAR_TAKT_FIGUR
    block_oben = vu.MITTE_Y_FIGUR - vu.GROESSE_FIGUR_MAX_PX * 1.1          # zwei Zeilen, Zeilenhoehe 1,1
    assert unten + 24 <= block_oben and vu.MITTE_Y_FIGUR + vu.GROESSE_FIGUR_MAX_PX * 1.1 <= 1516
    assert 232 + 2 * 132 * 1.04 + 24 <= vsl.AVATAR_TAKT_OBEN               # zwei Zeilen Schlagwort darueber

def test_figur_schritt_im_takt_hat_keinen_text_im_schritt(figur_ordner):
    h = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO", "unterzeile": "Zeile darunter"},
                bs("a/2.png", ab_satz=1)), erklaer=ERKLAER)
    koerper = h.split("<body>")[1]
    assert "avatartext" not in koerper and "Zeile darunter" not in koerper
    assert koerper.count("HALLO") == 1 and "ut-einblendung auf-grund" in koerper and f"--figur:{vsl.AVATAR_TAKT_FIGUR}px" in koerper

def test_name_und_schild_der_figur_stehen_in_keinem_vollbild_schritt_und_keiner_neuen_ebene(figur_ordner):
    h = _html(B({"vorlage": "avatar", "ab_satz": 0, "schlagwort": "HALLO"}, bs("a/2.png", ab_satz=1, schlagwort="NULL")),
              erklaer=ERKLAER)
    koerper = h.split("<body>")[1]
    rahmen = koerper[koerper.index('class="erklaer'):] if 'class="erklaer' in koerper else ""
    ohne_rahmen = koerper.replace(rahmen, "")
    for text in ("Pinguin-Name", "Schild-Hinweis", "PINGUIN-NAME", "SCHILD-HINWEIS"):
        assert text not in ohne_rahmen
```

`_html` aus Aufgabe 7 bekommt dafür den Durchgriff `erklaer=`. `figur_ordner` ist eine Fixture, die `figur_dateien`
drei vorhandene Mundbilder liefert (Vorbild: `claw/tests/test_video_avatar.py`). Wo genau der Rahmen im HTML beginnt,
liest der Bauende aus `_erklaer_rahmen` und passt die Abgrenzung im dritten Test an; die Zusicherung bleibt: Name und
Schild kommen außerhalb des Rahmens nicht vor.

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: Zweig `avatar` im Takt und die Regeln in `takt.css` schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**; `claw/tests/test_video_avatar.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): Figur-Schritt im Takt ohne Beschriftung der Figur`

### Task 9: `szene_rendern` im Takt, `ablauf.json`, P3

**Files:**
- Modify: `spaces/marketing/workers/video_rendern.py` (`szene_rendern`), `spaces/marketing/workers/video_pruefgroessen.py`
- Test: `spaces/marketing/workers/tests/test_video_rendern_takt.py`, Ergänzung in `test_video_pruefgroessen.py`

**Interfaces:**
- Consumes: `Gesprochen.takt`, `worte_quelle`, `Satz.worte`/`aufnahme`/`schnitt`; Aufgaben 5 bis 8.
- Produces: `video_rendern.ablauf(gesprochen, plan, bloecke, einblendungen) -> dict` und die Datei
  `ordner/ablauf.json` (nur im Takt):

```json
{"takt": true, "dauer_s": 4.0, "quelle": "erkannt",
 "saetze": [{"text": "…", "start_s": 0.3, "dauer_s": 1.6, "aufnahme": "satz-01.wav", "schnitt": [0.01, 1.61],
             "worte": [["Null", 0.34, 0.8]]}],
 "schritte": [{"vorlage": "bildszene", "start_s": 0.0, "dauer_s": 1.33, "schnitt_s": 0.0, "blende_s": 0.0,
               "ab_satz": 0, "ab_wort": 0}],
 "bloecke": [{"satz": 0, "text": "NULL SERVER", "start_s": 0.34, "ende_s": 1.3}],
 "einblendungen": [{"schritt": 0, "text": "NULL", "start_s": 0.34, "ende_s": 1.18}]}
```

- Produces: `video_pruefgroessen.p3(ablauf: dict) -> dict` (gleiche Ergebnisform wie P1).

Regeln: `takt = format == "hoch" and getattr(gesprochen, "takt", False)`. Im Takt: `bild_pruefen(bild, n, format,
worte=[Wortzahl je Satz])`, `zeitplan(..., takt=True)`, `komposition(..., saetze=gesprochen.saetze)`, danach
`ablauf.json` schreiben (UTF-8, Zeiten auf drei Nachkommastellen). Ohne Takt bleibt jeder Aufruf wie heute. P3 fällt
durch, wenn ein Block oder eine Einblendung später endet als `start_s + 0.08` des ersten Schritts, der mit einem
späteren Satz beginnt (`ab_satz` größer als der eigene Satz), wenn ein Block später endet als das erste Wort des
nächsten Satzes beginnt oder vor dem ersten Wort seines Satzes beginnt, oder wenn eine Einblendung später endet als
`start_s + 0.08` des nächsten Schritts.

- [ ] **Step 1: Fehlschlagende Tests schreiben** (Rendern und ffmpeg wie in `test_video_rendern.py` ersetzt:
  `monkeypatch.setattr(video_rendern, "rendern", …)`, `_lauf`, `pruefen`; Bilder über `WERKBANK_BILD_WURZELN` auf
  einen `tmp_path`-Ordner mit zwei erzeugten PNG)

```python
def test_takt_schreibt_ablauf_und_komposition_mit_untertiteln(monkeypatch, tmp_path, gesprochen_takt, bilder):
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD}, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    a = json.loads((tmp_path / "s" / "ablauf.json").read_text(encoding="utf-8"))
    assert a["takt"] is True and a["quelle"] == "geschaetzt" and len(a["saetze"]) == 2 and a["saetze"][0]["aufnahme"] == "satz-01.wav"
    assert [s["blende_s"] for s in a["schritte"]] == [0.0, 0.233, 0.333] and a["bloecke"] and a["saetze"][0]["worte"][0][0] == "Null"
    assert "ut-block" in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    assert video_pruefgroessen.p3(a)["bestanden"] is True

def test_ohne_takt_kein_ablauf_und_altes_html(monkeypatch, tmp_path, gesprochen_alt, bilder):
    video_rendern.szene_rendern({"format": "hoch", "bild": BILD_ALT}, gesprochen_alt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")
    assert not (tmp_path / "s" / "ablauf.json").exists() and "ut-block" not in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")

def test_ab_wort_hinter_dem_letzten_wort_ist_renderfehler(monkeypatch, tmp_path, gesprochen_takt, bilder):
    plan = B(bs("a/1.png", ab_satz=0), bs("a/2.png", ab_satz=0, ab_wort=9))
    with pytest.raises(video_rendern.RenderFehler):
        video_rendern.szene_rendern({"format": "hoch", "bild": plan}, gesprochen_takt, {}, tmp_path / "s", tmp_path / "s" / "c.mp4")

def test_p3_faellt_durch_wenn_ein_block_ueber_dem_naechsten_bild_steht(ablauf_gut):
    schlecht = json.loads(json.dumps(ablauf_gut)); schlecht["bloecke"][1]["ende_s"] += 0.5
    e = video_pruefgroessen.p3(schlecht)
    assert e["bestanden"] is False and len(e["faelle"]) == 1

def test_p3_faellt_durch_wenn_eine_einblendung_ihren_schritt_ueberlebt(ablauf_gut):
    schlecht = json.loads(json.dumps(ablauf_gut)); schlecht["einblendungen"][0]["ende_s"] += 0.5
    assert video_pruefgroessen.p3(schlecht)["bestanden"] is False
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `szene_rendern` erweitern, `ablauf` und `p3` schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**; `workers/tests/test_video_rendern.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): szene_rendern im Takt mit Ablauf und Pruefgroesse P3`

---

## Teil 3: Verbinden und Strecke

### Task 10: Szenenblende beim Verbinden

**Files:**
- Modify: `spaces/marketing/workers/video_zusammen.py` (`zusammenfuegen`, neue Funktion `blende_argumente`)
- Test: `spaces/marketing/workers/tests/test_video_zusammen_blende.py`

**Interfaces:**
- Consumes: `video_takt.VORLAUF_S`, `SZENENBLENDE_BILDER`, `FPS`; `pruefen(clip)["dauer_s"]`.
- Produces: `blende_argumente(clips: list[Path], dauern: list[float], ziel: Path) -> list[str]`. `zusammenfuegen`
  behält seine Signatur.

Regeln: Die Blende gilt genau dann, wenn die Maße des ersten Clips `MASSE["hoch"]` sind; sonst läuft der heutige Weg
(`concat_argumente`, ohne Neukodierung) Zeichen für Zeichen weiter. Mit Blende: Vom ersten Clip werden `VORLAUF_S`
(9 Bilder) am Anfang abgeschnitten. Bild: Kette aus `xfade=transition=fade` mit Dauer `SZENENBLENDE_BILDER / FPS`,
Versatz jeweils die bisherige Bilddauer minus Blende. Ton: je Clip auf genau seinen Anteil gebracht (alle bis auf den
letzten enden `SZENENBLENDE_BILDER / FPS` vor ihrem Bildende; fehlender Ton wird mit Stille aufgefüllt), dann
aneinandergehängt, nicht gemischt. Ausgabe H.264 `yuv420p`, 30 Bilder, AAC 48 kHz Stereo, `+faststart`. Danach die
beiden Lautheits-Durchgänge wie heute. Ein einzelner Clip: nur der Vorlauf fällt weg. Ein Clip, der kürzer ist als
Vorlauf plus Blende plus ein Bild: `ZusammenFehler` mit der Szenennummer (`_was`), vor jedem ffmpeg-Lauf.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
def test_quer_verbindet_wie_bisher_ohne_neukodierung(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1920, 1080), dauern=[5.0, 6.0])
    vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert "concat" in laeufe[0] and "xfade" not in " ".join(laeufe[0])

def test_hoch_blendet_und_schneidet_den_vorlauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 6.0, 4.0])
    vz.zusammenfuegen([tmp_path / f"wb-x-s0{i}-f0.mp4" for i in (1, 2, 3)], tmp_path / "v.mp4")
    graph = laeufe[0][laeufe[0].index("-filter_complex") + 1]
    assert graph.count("xfade=transition=fade:duration=0.333") == 2
    assert "offset=4.367" in graph and "offset=10.033" in graph      # 5-0,3-0,333 und 4,367+6-0,333
    assert "amix" not in graph and "acrossfade" not in graph and "concat=n=3:v=0:a=1" in graph
    assert laeufe[0][-1].endswith(".roh.mp4") and "libx264" in laeufe[0]

def test_hoch_mit_einem_clip_schneidet_nur_den_vorlauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0])
    vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4"], tmp_path / "v.mp4")
    assert "xfade" not in " ".join(laeufe[0]) and "0.300" in " ".join(laeufe[0])

def test_hoch_zu_kurzer_clip_nennt_die_szene_vor_jedem_lauf(tmp_path, monkeypatch):
    laeufe = _ffmpeg_mitschneiden(monkeypatch, masse=(1080, 1920), dauern=[5.0, 0.5])
    with pytest.raises(vz.ZusammenFehler) as e:
        vz.zusammenfuegen([tmp_path / "wb-x-s01-f0.mp4", tmp_path / "wb-x-s02-f0.mp4"], tmp_path / "v.mp4")
    assert "Szene 2" in e.value.grund and laeufe == []

@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg fehlt")
def test_hoch_echter_lauf_dauer_und_stille_an_der_naht(tmp_path):
    # zwei erzeugte Farbclips 1080x1920 von 2,133 s: 0,30 s Stille, 1,4 s Ton 220 Hz, 0,433 s Stille
    a, b = _farbclip(tmp_path / "wb-x-s01-f0.mp4", "red"), _farbclip(tmp_path / "wb-x-s02-f0.mp4", "blue")
    vz.zusammenfuegen([a, b], tmp_path / "v.mp4")
    assert abs(pruefen(tmp_path / "v.mp4")["dauer_s"] - (2.133 - 0.3 + 2.133 - 0.333)) < 0.08
    daten, rate = vp.wav_lesen(_ton_aus(tmp_path / "v.mp4"))
    assert vp.p4(daten, rate, [(1.4, 1.8)])["bestanden"] is True      # 0,40 s Stille zwischen den Toenen
```

`_ffmpeg_mitschneiden` ersetzt `vz.pruefen` (Maße, 30 fps, Ton, Dauer je Clip) und `vz._ffmpeg` (merkt die Argumente,
legt für den Messlauf ein Protokoll mit gültigen Lautheitswerten ab, schreibt die Zieldatei); Vorbild sind die
Fixtures in `test_video_zusammen.py`.

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `blende_argumente` und den Zweig in `zusammenfuegen` schreiben**
- [ ] **Step 4: Lauf, erwartet PASS**; `workers/tests/test_video_zusammen.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): Szenenblende beim Verbinden hochkanter Clips`

### Task 11: Arbeiter spricht das Hochformat im Takt

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py` (`_erzeugen`, `_sprechen_gezaehlt`)
- Test: `spaces/marketing/workers/tests/test_werkbank_arbeiter_takt.py`

**Interfaces:**
- Consumes: `szene_sprechen(..., takt=, endhalt_s=)`, `video_takt.ENDHALT_S`, `video_slides.format_von`.
- Produces: `_sprechen_gezaehlt(c, weg, aid8, nr, text, stimme, ordner, aussprache=None, takt: dict | None = None)`;
  `takt` geht als Schlüsselwörter an `c.sprechen` (`{"takt": True, "endhalt_s": …}`), None lässt den Aufruf wie heute.

Regeln: In `_erzeugen` ist `takt` gesetzt genau dann, wenn `video_slides.format_von(zeile) == "hoch"`; `endhalt_s`
ist `ENDHALT_S` für die Szene mit der höchsten `nr` in `werk["szenen"]`, sonst 0. Eine Querformat-Szene ruft
`c.sprechen` mit genau den heutigen Argumenten. Ist `gesprochen.worte_quelle == "geschaetzt"`, schreibt der Arbeiter
eine Warnzeile (ohne Text der Szene, ohne Namen): „Wort-Zeiten geschaetzt (Szene N)“. Die Szene läuft weiter.

- [ ] **Step 1: Fehlschlagende Tests schreiben** (Aufbau von `_Lauf`, API-Attrappe und Werk wie in
  `test_werkbank_arbeiter.py`; `sprechen` ist eine Attrappe, die ihre Schlüsselwörter merkt)

```python
def test_querformat_ruft_sprechen_wie_bisher(lauf, werk_quer):
    arbeiter._erzeugen(lauf, werk_quer)
    assert set(lauf.sprechen.schluessel[0]) == {"aussprache"}

def test_hochformat_spricht_im_takt_und_nur_die_letzte_szene_haelt(lauf, werk_hoch_zwei_szenen):
    arbeiter._erzeugen(lauf, werk_hoch_zwei_szenen)                 # nimmt Szene 1
    assert lauf.sprechen.schluessel[0]["takt"] is True and lauf.sprechen.schluessel[0]["endhalt_s"] == 0
    arbeiter._erzeugen(lauf, werk_hoch_zwei_szenen)                 # nimmt Szene 2, die letzte
    assert lauf.sprechen.schluessel[1]["endhalt_s"] == video_takt.ENDHALT_S

def test_geschaetzte_wort_zeiten_geben_eine_warnzeile_und_einen_clip(lauf_geschaetzt, werk_hoch, caplog):
    assert arbeiter._erzeugen(lauf_geschaetzt, werk_hoch) == "clip"
    assert any("geschaetzt" in r.message and "Szene 1" in r.message for r in caplog.records)
```

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: `_erzeugen` und `_sprechen_gezaehlt` erweitern**
- [ ] **Step 4: Lauf, erwartet PASS**; `workers/tests/test_werkbank_arbeiter.py` unverändert grün
- [ ] **Step 5: Commit** `feat(werkbank): Arbeiter spricht Hochformat-Szenen im Takt`

### Task 12: Probe-Skript und Prüfung am fertigen Video

**Files:**
- Create: `spaces/marketing/workers/kurzform_probe.py`, `spaces/marketing/video_werkbank/probe/kurzform-beispiel.json`
- Modify: `spaces/marketing/workers/video_pruefgroessen.py` (`video_pruefen`, Aufruf als Modul),
  `spaces/marketing/video_werkbank/README.md` (ein Abschnitt „Kurzform im Takt“)
- Test: `spaces/marketing/workers/tests/test_kurzform_probe.py`, Ergänzung in `test_video_pruefgroessen.py`

**Interfaces:**
- Consumes: alles Vorige; `video_stimme._post`, `direkt_elevenlabs`, `szene_sprechen`; `video_rendern.szene_rendern`,
  `eingerichtet`; `video_zusammen.zusammenfuegen`. Die Marke kommt aus der Eingabedatei, nicht aus der Verwaltung.
- Produces: `kurzform_probe.LOKALE_ENGINE` (der Wert, den der Bestand im Feld `engine` für die lokale Stimme schon
  benutzt, siehe den Kommentar an `Gesprochen.engine` in `video_stimme`);
  `lokal_senden(nutzlast) -> tuple[int, dict, bytes]` (schickt an den lokalen Sprech-Dienst und setzt das Feld
  `engine` immer auf `LOKALE_ENGINE`); `main(argv: list[str] | None = None) -> int` (0 bestanden, 1 Prüfung
  durchgefallen oder Bau gescheitert, 2 Abbruch vor dem Sprechen);
  `aufnahmen_senden(ordner: Path) -> Callable` (liefert der Reihe nach `*.wav` aus dem Ordner, sortiert nach Name,
  über alle Szenen fortlaufend; fehlt eine, Status 500);
  `bauen(szenen_datei: Path, bilder: Path, ziel: Path, aufnahmen: Path | None = None, stimme: str = "",
  erkenner=None) -> dict` (Ergebnis der Prüfung);
  `video_pruefgroessen.video_pruefen(video_ton: Path, szenen: list[Path]) -> dict` mit Schlüsseln `p1`, `p2`, `p3`,
  `p4`, `bestanden`. `szenen` sind die Szenenordner in Reihenfolge (jeder mit `ablauf.json` und den Aufnahmen).
  Aufruf: `python -m spaces.marketing.workers.video_pruefgroessen <probe-ordner>` gibt das Ergebnis als JSON aus und
  endet mit 0 oder 1.

Regeln:
- Eingabedatei: `{"marke": {"akzent": "#…", "schrift": "…"}, "szenen": [{"text": "…", "bild": {"schritte": […]}}]}`;
  jede Szene wird mit `format: "hoch"` gebaut. `bilder` wird als freigegebener Ordner `probe` gesetzt
  (`WERKBANK_BILD_WURZELN` nur für diesen Prozess, `bild_ordner = {"probe"}`); `datei` in den Schritten heißt
  `probe/<name>`.
- Vor dem ersten Satz: Ist `video_stimme.direkt_elevenlabs()` wahr, Abbruch mit „Die Werkbank ist auf die bezahlte
  Stimme gestellt; die Probe spricht nur lokal oder aus vorhandenen Aufnahmen.“ und Rückgabewert 2. Ohne `aufnahmen`
  spricht die Probe ausschließlich über `lokal_senden`.
- Je Szene `szene_sprechen(..., senden=…, takt=True, endhalt_s=ENDHALT_S für die letzte)`, dann `szene_rendern`, am
  Ende `zusammenfuegen(clips, ziel/"video.mp4")` ohne Musik. Ablage: `ziel/szene-NN/` (bleibt liegen), `ziel/video.mp4`,
  `ziel/video.wav` (Ton des Videos, mono 48 kHz), `ziel/pruefung.json`.
- `video_pruefen`: P2 je Satz an Aufnahme und Schnitt; P3 je Szene am Ablauf; P1 und P4 am Ton des fertigen Videos.
  Lage der Szene k im Video: Summe über die Szenen davor von (`dauer_s` minus `SZENENBLENDE_BILDER / FPS`), minus
  `VORLAUF_S`. Lücken für P4: zwischen je zwei aufeinanderfolgenden Sätzen, auch über die Szenengrenze, vom Ausklingen
  (Ende des letzten Wortes) bis zum Anfang des ersten Wortes.
- Das Beispiel hat zwei Szenen mit zusammen fünf Sätzen, neutralem Text ohne Namen, sieben Schritten (davon zwei mit
  `ab_wort`, einmal zweimal dasselbe Bild, ein Schlagwort) und Bildnamen `probe/bild-1.png` bis `bild-4.png`.
- README: ein kurzer Abschnitt, der Aufruf, Eingabedatei, die vier Prüfgrößen und den Satz „Die Probe löst nie einen
  bezahlten Aufruf aus“ nennt.

- [ ] **Step 1: Fehlschlagende Tests schreiben**

```python
def test_lokal_senden_verlangt_immer_die_lokale_stimme(monkeypatch):
    gesehen = []
    monkeypatch.setattr(kp.video_stimme, "_post", lambda n, url=None: (gesehen.append(n), (200, {}, b""))[1])
    kp.lokal_senden({"text": "Eins.", "engine": "auto", "stimme": "s"})
    assert gesehen[0]["engine"] != "auto" and gesehen[0]["engine"] == kp.LOKALE_ENGINE and gesehen[0]["text"] == "Eins."

def test_abbruch_wenn_die_werkbank_auf_bezahlt_steht(monkeypatch, tmp_path, beispiel, bilder):
    monkeypatch.setattr(kp.video_stimme, "direkt_elevenlabs", lambda: True)
    gesprochen = []
    monkeypatch.setattr(kp.video_stimme, "szene_sprechen", lambda *a, **k: gesprochen.append(1))
    assert kp.main(["--szenen", str(beispiel), "--bilder", str(bilder), "--ziel", str(tmp_path / "z")]) == 2
    assert gesprochen == []

def test_probe_laeuft_durch_die_strecke_und_besteht_die_pruefung(monkeypatch, tmp_path, beispiel, bilder, aufnahmen):
    # Rendern und Verbinden ersetzt (schreiben Dateien mit passender Dauer); gesprochen wird aus erzeugten Aufnahmen
    ergebnis = kp.bauen(beispiel, bilder, tmp_path / "z", aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    assert ergebnis["bestanden"] is True and {"p1", "p2", "p3", "p4"} <= set(ergebnis)
    assert (tmp_path / "z" / "szene-01" / "ablauf.json").is_file() and (tmp_path / "z" / "pruefung.json").is_file()

def test_aufnahmen_senden_meldet_fehlende_aufnahme(tmp_path):
    assert kp.aufnahmen_senden(tmp_path)({"text": "Eins."})[0] == 500

def test_video_pruefen_rechnet_die_lage_der_szenen(tmp_path, zwei_szenen_ordner, video_ton):
    e = vp.video_pruefen(video_ton, zwei_szenen_ordner)
    assert e["bestanden"] is True and e["p4"]["schlechtester"] == pytest.approx(0.40, abs=0.03)

@pytest.mark.skipif(not video_rendern.eingerichtet() or shutil.which("ffmpeg") is None, reason="Renderer fehlt")
def test_probe_echter_renderlauf_mit_erzeugtem_ton_und_erzeugten_bildern(tmp_path, beispiel, bilder, aufnahmen):
    ergebnis = kp.bauen(beispiel, bilder, tmp_path / "z", aufnahmen=aufnahmen, erkenner=lambda p, s: None)
    assert ergebnis["bestanden"] is True and pruefen(tmp_path / "z" / "video.mp4")["hoehe"] == 1920
```

Fixtures: `bilder` erzeugt vier einfarbige PNG (über `ffmpeg` oder von Hand geschriebene Bytes), `aufnahmen` erzeugt
je Satz des Beispiels eine WAV aus `ton_helfer` (0,05 s Stille, 1 bis 2 s Ton mit einer Pause von 0,24 s, 0,24 s
Stille), `video_ton` baut den Ton, den das Verbinden ergäbe, aus den Szenen-Tönen.

- [ ] **Step 2: Lauf, erwartet FAIL**
- [ ] **Step 3: Probe-Skript, `video_pruefen`, Modulaufruf, Beispiel und README-Abschnitt schreiben**
- [ ] **Step 4: Lauf, erwartet PASS** (der echte Renderlauf läuft, wo der Renderer eingerichtet ist; er dauert rund
  eine Minute)
- [ ] **Step 5: Commit** `feat(werkbank): Probe-Skript der Kurzform und Pruefung am fertigen Video`

---

## Schluss (nach Aufgabe 12, von der führenden Sitzung)

1. Gesamtlauf `spaces/marketing` und `spaces/video/tests` gegen den Basislauf vom 22.12. (Vergleich der Listen der
   fehlgeschlagenen Tests; neu fehlschlagen darf keiner).
2. Eichung am Muster von Hand (außerhalb des Repositorys): P2 an den Aufnahmen, P4 und P1 an den fertigen Dateien der
   abgenommenen und der abgelehnten vierten Fassung. Erwartung: die abgenommene besteht, die vierte fällt an P2 durch
   (Eichung: 7 von 8 Sätzen, bis 0,19 s Sprache hinter dem Schnitt); P1 und P4 besteht sie.
3. Probevideo durch die Strecke: mit vorhandenen Aufnahmen und vorhandenen Bildern sofort; mit lokaler Stimme erst,
   wenn der lokale Sprech-Dienst läuft (ihn zu starten braucht das Ja des Betreibers).
4. Blick auf Standbilder des Probevideos: Untertitel lesbar und in der sicheren Zone, kein Balken, Blenden sauber,
   Figur und Block überdecken sich nicht.
5. Bericht: was gebaut ist, Tests, Prüfgrößen, was nicht geprüft ist. Kein Zusammenführen, kein Push, kein Ausrollen.
