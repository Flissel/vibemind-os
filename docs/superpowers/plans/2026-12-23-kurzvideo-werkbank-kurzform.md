# Kurzvideo Werkbank-Kurzform (Stufe B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein geprüftes Konzept der Version 2 (`eingabe.kurzvideo`) wird in der Werkbank ohne Modell zu einem Reel im Hochformat: Szenen gepackt, Schritte samt `ab_satz`, `ab_wort` und Kamerafahrt per Programm, Szenen mit `format: "hoch"` und Vorgabe gespeichert, danach Selbstlauf wie heute. Dazu die Sperren aus N2, die Prüfseite für Reels und der Schalter „nur lokal“ für die Stimme. Motive werden in dieser Stufe nie zu Bildern (immer Ersatzbild 1).

**Architecture:** Ein reines Modul `workers/werkbank_kurzform.py` prüft das Konzept (Prüfprogramm, Satzgrenzen, Dateien, Hochformat) und baut daraus Gliederung und Szenen; die Naht zu Stufe C ist `motiv_datei(...)`, heute immer `None`. Der Arbeiter verzweigt in `_gliederung` an `eingabe.kurzvideo` vor jedem Modellweg und gibt alles über einen eigenen Arbeiter-Weg `POST /api/werkbank/arbeiter/{aid}/kurzform` an die neue SQL-Funktion `marketing.video_kurzform_setzen` (Migration 119), die die bestehende `video_szene_text_setzen` wiederverwendet; ab dort laufen Tore, Selbstlauf, Sprechen im Takt und Render unverändert. Die API liest das Kennzeichen `form` per `to_jsonb` im ohnehin gelesenen Kopf und sperrt die Änderungswege mit dem Satz aus N2.

**Tech Stack:** Python 3 (pytest, FastAPI-TestClient, Fakes wie in den bestehenden Tests), PostgreSQL-Migration mit `verify_119` und Rückweg, Wegwerf-Postgres über `tests/hilfen/wegwerf_pg.py`.

**Spec:** `docs/superpowers/specs/2026-12-23-kurzvideo-im-takt-design.md` (Abschnitte „Werkbank: Kurzform ohne Modell“, „Stimme“, „Fehlerfälle“, „Tests“, Festlegungen N1, N2, N8), aufbauend auf `2026-12-22-kurzvideo-nach-konzept-design.md` und `2026-12-22-kurzform-schnitt-untertitel-design.md`. Setzt Plan A (`2026-12-23-kurzvideo-konzept-version-2.md`, Task 3) voraus: `from spaces.marketing.workers import kurzvideo_lesen` mit `pruefen` und `bildfolge`.

## Global Constraints

- Arbeitsbaum `C:\Users\User\ClaudeWork\wt-kurzform-schnitt`, Zweig `cc/kurzvideo-werkbank`. Kein Push, kein Zusammenführen, kein Ausrollen, kein Neustart und kein Anhalten von irgendetwas, kein Netz, kein bezahlter Aufruf. Nichts unter `spaces/rowboat` ändern.
- Migration 119 nur auf dem Wegwerf-Postgres der Tests (`MARKETING_TEST_PG_BIN`). Nie gegen eine echte Datenbank, auch nicht in einer Transaktion mit ROLLBACK (das gehört zum Ausrollen und braucht ein eigenes Ja). Für die Tests der Migration wird `MARKETING_TEST_PG_BIN` auf `C:/Program Files/PostgreSQL/16/bin` gesetzt (in der Bash vor dem Aufruf: `MARKETING_TEST_PG_BIN="C:/Program Files/PostgreSQL/16/bin" <aufruf>`); so laufen die Live-Tests auf dem Wegwerf-Postgres im Temp-Ordner. Der Helfer startet und stoppt nur seinen eigenen Datenordner; nie einen Postgres über den Prozessnamen beenden. Laufen die Live-Tests trotzdem nicht, steht das mit Grund im Bericht.
- Keine schweren Läufe: kein Render, kein Sprech-Dienst, keine Bilderzeugung, kein Gesamtlauf der Tests, kein Probelauf (der Nachweis gehört zu Stufe C).
- Öffentliches Repository: „Betreiber“ schreiben; keine Namen von Personen, Marken, Kunden, Rechnern; kein Stimm-, Bild- oder Videodienst beim Namen in neuen Texten (bestehende Bezeichner wie `direkt_elevenlabs` oder `LOKALE_ENGINE` dürfen aufgerufen werden). Keine Schlüssel ausgeben, keine `.env` lesen. Texte in Tests sind erfunden.
- Fremde uncommittete Änderungen nicht anfassen. Committen nur per Pfad (`git add <pfad>`, `git commit -m "…" -m "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>" -- <pfade>`), nie `commit -a`, nie `git stash`. Conventional Commits.
- Ein Auftrag ohne `eingabe.kurzvideo` läuft Byte für Byte wie bisher. Keine bestehende Grenze und keine bestehende SQL-Funktion wird geändert; die Kurzform bekommt eigene Grenzen und Wege daneben.
- Tests laufen so (aus dem Arbeitsbaum): `C:/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <dateien> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/claude/kvb-<aufgabe>`. Python-Mehrzeiler nicht per `python -c` in der Bash; eine Skriptdatei schreiben.
- Festlegungen dieses Plans, die der Entwurf offenlässt oder anders sagt:
  - **Zwei Migrationen statt einer.** 119 (diese Stufe) trägt nur Kennzeichen, Format, Vorgabe und `video_kurzform_setzen`. Die Reihe der Bildaufträge kommt mit Stufe C in Migration 120. Grund: jede Stufe soll für sich prüfbar und abnehmbar sein.
  - **Kamerafahrt:** Gebaut wird die Regel aus Schritt 7 wörtlich: weniger als 3 Wörter `nah`, sonst `rein` und `raus` im Wechsel, gezählt über das ganze Video, ohne Neubeginn. Für die erste Szene des abgenommenen Probe-Reels ergibt das genau dessen Fahrten. Danach stehen hinein und heraus gegenüber dem Muster vertauscht, weil das Muster in jeder seiner drei Szenen von Hand neu mit `rein` begann; der Wechsel selbst ist derselbe.
  - Namen: Spalte `marketing.video_werke.form` (`'lang'`/`'kurz'`), Spalten `marketing.video_szenen.format` (`NULL`/`'hoch'`) und `vorgabe` (jsonb-Liste), Funktion `marketing.video_kurzform_setzen(uuid, jsonb, jsonb) → int`, Weg `POST /api/werkbank/arbeiter/{aid}/kurzform`, Bildart der Reel-Szenen `slide` (bestehender Wert), Übergang `blende`.
  - Hat die Marke keine Figur, zeichnet der Render einen Schritt `avatar` schon heute als Titel mit Schlagwort (Verhalten der Mischform, `video_slides`); dafür ist nichts zu bauen.
  - „Scheitert der Auftrag“ heißt hier: Die Gliederung wird mit dem Satz aufgegeben (`gliederung_aufgegeben`), steht damit auf der Prüfseite, und das Werk ruht. Ein geändertes Konzept ist ein neuer Auftrag.
  - Gesperrt nach N2 werden zusätzlich zur Liste des Entwurfs: eigener Text (`/szene/{nr}/text`), `oeffnen` mit Wunsch, das Urteil „nochmal“ und der Wunsch an einen Vorschlag (`/v/{kennung}/wunsch`). Alle vier schicken eine Szene sonst zum Textmodell zurück oder ändern den Wortlaut.

## Review Focus

- Ein Abschnitt endet auf eine Abkürzung („usw.“) und der Satz-Trenner trennt nicht. Der Auftrag scheitert dann vor jedem Schreiben mit „Abschnitt 4 endet nicht an einer Satzgrenze.“ (Test `test_satzgrenze_abkuerzung_scheitert`, Task 2).
- `bei` zeigt in den zweiten Satz eines Abschnitts: auf dessen erstes Wort (kein `ab_wort`) und mitten hinein (`ab_wort` im Satz, `ab_satz` über die Szene gezählt; Test `test_bildfolge_ueber_zwei_saetze`, Task 1).
- Ein Bild aus `weitere` ohne Datei entfällt. Das Bild davor steht länger, und seine Kamerafahrt wird neu bestimmt (Test `test_ersatzbild_1_weitere_entfaellt_fahrt_neu`, Task 1).
- Ein Reel berührt den Modellweg nie, auch wenn eine seiner Szenen über einen nicht gesperrten Weg nach `geplant` zurückfällt (Test `test_reel_ruft_nie_das_modell`, Task 5).
- Eine fremde Firma an einem gesperrten Weg bekommt 404, bevor der Satz aus N2 verrät, dass es ein Reel ist. Eine Sperre greift immer vor jedem Schreiben (Test `test_reel_sperre_fremde_firma_404_zuerst`, Task 7).

---

### Task 1: Szenen und Schritte aus dem Konzept (reines Modul)

**Files:**
- Modify: `spaces/marketing/claw/werkbank_grenzen.py`
- Create: `spaces/marketing/workers/werkbank_kurzform.py`
- Create: `spaces/marketing/workers/tests/kurzform_hilfen.py`
- Create: `spaces/marketing/workers/tests/test_werkbank_kurzform.py`

**Interfaces:**
- Consumes: `kurzvideo_lesen.bildfolge(abschnitt) -> list[int] | str` (Plan A), `video_saetze.saetze(text) -> list[str]`, `video_saetze.woerter(satz) -> list[str]`.
- Produces in `werkbank_grenzen.py`: `KURZ_SZENEN_MIN, KURZ_SZENEN_MAX = 2, 6`, `KURZ_ABSCHNITTE_JE_SZENE = 4`, `KURZ_ABSCHNITTE_MIN, KURZ_ABSCHNITTE_MAX = 2, 4`, `KURZ_SCHRITTE_MIN, KURZ_SCHRITTE_MAX = 2, 16`, `NAH_WORTE = 3`, `REEL_SATZ = "Ein Reel änderst du im Konzept und gibst es neu an die Werkbank."`.
- Produces in `werkbank_kurzform.py`:
  - `szenen_packen(n: int) -> list[list[int]]`: Abschnittsindizes (ab 0) je Szene, `k = ceil(n / 4)`, die vorderen Szenen bekommen den Rest.
  - `stelle(worte_je_satz: list[int], wort: int) -> tuple[int, int]`: Satz im Abschnitt und Wort im Satz.
  - `bewegungen(spannen: list[list[int | None]]) -> list[list[str | None]]`: je Abschnitt je Schritt die Wortzahl, die eine Bildszene steht (`None` für andere Vorlagen). Ergebnis `nah` bei weniger als `NAH_WORTE` Wörtern, sonst `rein` und `raus` im Wechsel, gezählt über das ganze Video (das erste solche Bild `rein`); `nah` und `None` zählen nicht mit.
  - `motiv_datei(auftrag: str, abschnitt: int, bild: int) -> str | None`: Naht zu Stufe C (Abschnitt ab 1, Bild ab 0); gibt heute immer `None`.
  - `@dataclass(frozen=True) class Kurzform: gliederung: dict; szenen: list[dict]; fehlend: int`. Je Szene `{"kurz", "sprechtext", "bild": {"schritte": [...]}, "vorgabe": [...]}`.
  - `bauen(auftrag: str, kurzvideo: dict) -> Kurzform`: setzt ein geprüftes Konzept voraus und prüft selbst nichts.

Regeln für `bauen`, je Abschnitt `a` (Nummer `nr` ab 1), Bilder = `[a, *a.get("weitere", [])]`, Startwörter aus `bildfolge(a)`:
1. `avatar` → `{"vorlage": "avatar"}`. `folie` → `{"vorlage": a["folie"], **a["felder"]}`. `bild` mit `datei` → `{"vorlage": "bildszene", "datei": …}`. `clip` ohne `bewegung` (eigene `.mp4`) → `{"vorlage": "clipszene", "datei": …}`. `clip` mit `bewegung` (Ersatzbild 2) → wie `bild` mit seinem Startbild (`datei` oder `motiv`).
2. `motiv` → `motiv_datei(auftrag, nr, i)`. Ist das `None` (Ersatzbild 1), wird das erste Bild eines Abschnitts zu `{"vorlage": "avatar"}`. Ein Bild aus `weitere` entfällt dann. Beides zählt in `fehlend`.
3. `ab_satz` ist der Satz in der Szene: Sätze der Abschnitte davor plus `stelle(...)[0]`. `ab_wort` steht nur, wenn `stelle(...)[1] > 0`.
4. `schlagwort` und `unterzeile` des Abschnitts (wenn nicht leer) stehen am ersten Schritt, nur bei `bildszene`, `avatar` und `clipszene`.
5. `bewegung` nur an `bildszene`. Gezählt wird die Spanne bis zum nächsten verbliebenen Schritt desselben Abschnitts oder bis zu seinem Ende, erst nach dem Wegfallen.
6. Szene: `sprechtext = " ".join(sagt …)`, `kurz` = die ersten 8 Wörter des ersten `sagt`, `vorgabe = [{"nr": nr, **deepcopy(a)} …]`. Gliederung: `{"titel": thema, "hook": hook, "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": …, "bildart": "slide"} je Szene]}], "fehlt": []}`.

- [ ] **Step 1: Hilfen und fehlschlagende Tests schreiben**

`kurzform_hilfen.py` enthält `KONZEPT`, ein gültiges Konzept der Version 2 (`version: 2`, `sekunden: 30`, `bauanleitung: None`, `auftrag: None`, erfundene Kopf-Texte). Seine acht Abschnitte haben genau den Wortbau des abgenommenen Probe-Reels (gleiche Wortzahlen und Bildstarts, also gleiche Spannen), aber einen neutralen Text:

```python
ABSCHNITTE = [  # (sagt, Bilder: erste Datei, dann (Datei, bei) je weiteres)
    ("Der Teig ruht heute Nacht, lange.", "a", [("b", "lange")]),
    ("Mit wenig Hefe wird das Brot am Ende luftig.", "c", [("d", "am Ende")]),
    ("Mehl, Wasser, Salz.", "e", [("f", None), ("g", None)]),
    ("Ein Rezept hilft nichts, dann bleibt der Teig flach.", "h", [("i", "dann bleibt")]),
    ("Die Lösung: viel Zeit im Kühlschrank, über Nacht.", "j", []),
    ("Kein Kneten mehr am Morgen.", "k", []),
    ("Dein Ofen macht den Rest, und dein Brot bekommt eine dicke Kruste.", "l", [("m", "und dein")]),
    ("Wie lange ruht dein Teig bei dir?", "n", []),
]
```
Jedes Bild hat `{"bild": "bild", "datei": f"probe/{x}.png"}`, `bei` nur wo angegeben. Abschnitt 5 trägt `"schlagwort": "Zeit statt Hefe"`. Dazu `bilder_anlegen(tmp_path, monkeypatch) -> Path`: legt `probe/a.png` … `probe/n.png` (je ein paar Bytes) an und setzt `WERKBANK_BILD_WURZELN=probe=<ordner>`.

Tests in `test_werkbank_kurzform.py`:

```python
def test_konzept_ist_gueltig():
    assert kurzvideo_lesen.pruefen(KONZEPT) == []

@pytest.mark.parametrize("n, erwartet", [
    (6, [[0, 1, 2], [3, 4, 5]]), (7, [[0, 1, 2, 3], [4, 5, 6]]), (8, [[0, 1, 2, 3], [4, 5, 6, 7]]),
    (13, [[0, 1, 2, 3], [4, 5, 6], [7, 8, 9], [10, 11, 12]]), (24, [list(range(i, i + 4)) for i in range(0, 24, 4)])])
def test_szenen_packen(n, erwartet):
    assert szenen_packen(n) == erwartet == szenen_packen(n)

def test_stelle():
    assert [stelle([3, 4], w) for w in (0, 2, 3, 5)] == [(0, 0), (0, 2), (1, 0), (1, 2)]

def test_muster_reel_kamerafahrten():
    k = bauen("aid", KONZEPT)
    ist = [[(s["datei"][6], s["ab_satz"], s.get("ab_wort"), s["bewegung"]) for s in sz["bild"]["schritte"]]
           for sz in k.szenen]
    assert ist == [[("a", 0, None, "rein"), ("b", 0, 5, "nah"), ("c", 1, None, "raus"), ("d", 1, 6, "rein"),
                    ("e", 2, None, "nah"), ("f", 2, 1, "nah"), ("g", 2, 2, "nah"), ("h", 3, None, "raus"),
                    ("i", 3, 4, "rein")],
                   [("j", 0, None, "raus"), ("k", 1, None, "rein"), ("l", 2, None, "raus"), ("m", 2, 5, "rein"),
                    ("n", 3, None, "raus")]]
    assert k.fehlend == 0 and k.szenen[1]["bild"]["schritte"][0]["schlagwort"] == "Zeit statt Hefe"
    assert "schlagwort" not in k.szenen[1]["bild"]["schritte"][1]

def test_bewegungen_wechsel_ueber_das_ganze_video():
    assert bewegungen([[5], [5]]) == [["rein"], ["raus"]]
    assert bewegungen([[5], [1], [5]]) == [["rein"], ["nah"], ["raus"]]                 # nah zaehlt nicht mit
    assert bewegungen([[5, None], [None], [5]]) == [["rein", None], [None], ["raus"]]   # andere Vorlagen auch nicht
    assert bewegungen([[3], [2]]) == [["rein"], ["nah"]]                                # 3 Woerter sind nicht nah

def test_bildfolge_ueber_zwei_saetze():
    # Abschnitt 2 als zwei Saetze (3 + 6 Woerter): "am Ende" ist Wort 3 im zweiten Satz, "Wird" dessen Anfang
    ...  # sagt = "Mit wenig Hefe. Wird das Brot am Ende luftig."
    assert d == {"vorlage": "bildszene", "datei": "probe/d.png", "ab_satz": 2, "ab_wort": 3, ...}
    assert e["ab_satz"] == 3                      # alles danach rueckt um einen Satz
    # mit bei "Wird": ab_satz 2 und kein ab_wort

def test_ersatzbild_1_erstes_bild_wird_avatar_mit_schlagwort():
    # Abschnitt 1: erstes Bild {"bild": "bild", "motiv": "...", }, "schlagwort": "Über Nacht"
    assert schritte[0] == {"vorlage": "avatar", "ab_satz": 0, "schlagwort": "Über Nacht"} and k.fehlend == 1

def test_ersatzbild_1_weitere_entfaellt_fahrt_neu():
    # Abschnitt 3: Bilder f und g als Motiv -> entfallen; e steht jetzt 3 Woerter statt 1
    assert [s["datei"][6] for s in k.szenen[0]["bild"]["schritte"]] == ["a", "b", "c", "d", "e", "h", "i"]
    assert [s["bewegung"] for s in k.szenen[0]["bild"]["schritte"]][4:] == ["raus", "rein", "raus"]  # e nicht mehr nah
    assert k.fehlend == 2

def test_ersatzbild_2_clip_mit_bewegung():
    # {"bild": "clip", "datei": "probe/k.png", "bewegung": "Dampf steigt auf"} -> bildszene probe/k.png mit Fahrt
    # {"bild": "clip", "motiv": "...", "bewegung": "..."} als erstes Bild -> avatar, fehlend 1
    # {"bild": "clip", "datei": "probe/k.mp4"} -> {"vorlage": "clipszene", "datei": "probe/k.mp4", ...} ohne bewegung

def test_folie_mit_feldern():
    # Abschnitt 3 als {"bild": "folie", "folie": "zahl", "felder": {"zahl": "3", "einheit": "Zutaten", ...}}
    assert schritt == {"vorlage": "zahl", "ab_satz": 2, "zahl": "3", "einheit": "Zutaten", "erklaerung": ...}

def test_motiv_datei_ist_die_naht(monkeypatch):
    assert werkbank_kurzform.motiv_datei("aid", 1, 0) is None
    monkeypatch.setattr(werkbank_kurzform, "motiv_datei", lambda a, n, b: f"auftrag/m{n}-{b}.png")
    # Motiv im ersten Bild -> bildszene auftrag/m1-0.png, fehlend 0

def test_gliederung_vorgabe_und_text():
    k = bauen("aid", KONZEPT)
    assert k.szenen[0]["sprechtext"] == " ".join(a["sagt"] for a in KONZEPT["abschnitte"][:4])
    assert [v["nr"] for v in k.szenen[1]["vorgabe"]] == [5, 6, 7, 8]
    assert k.gliederung["stufen"][0]["szenen"] == [{"kurz": "Der Teig ruht heute Nacht, lange.", "bildart": "slide"},
                                                  {"kurz": "Die Lösung: viel Zeit im Kühlschrank, über Nacht.", "bildart": "slide"}]
```
Die mit `...` angedeuteten Tests bauen ihr Konzept als `deepcopy(KONZEPT)` mit genau der genannten Änderung. Lehnt `pruefen` aus Plan A eine Hilfe ab, wird der Text angepasst, nie der Wortbau.

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl**

Run: `… -m pytest spaces/marketing/workers/tests/test_werkbank_kurzform.py -q … --basetemp …/kvb-1`
Expected: FAIL mit `ModuleNotFoundError: spaces.marketing.workers.werkbank_kurzform`.

- [ ] **Step 3: Grenzen und Modul schreiben**

In `werkbank_grenzen.py` stehen die Konstanten oben (`REEL_SATZ` als einzige Quelle für API, Arbeiter und Seite). `werkbank_kurzform.py` importiert nur `claw.video_saetze`, `claw.werkbank_grenzen` und `workers.kurzvideo_lesen`; keine Ein- und Ausgabe. `bauen` wirft `ValueError`, wenn `bildfolge` einen Satz liefert, denn das ist ein Fehler des Aufrufers.

- [ ] **Step 4: Tests grün**

Run wie Step 2. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add spaces/marketing/claw/werkbank_grenzen.py spaces/marketing/workers/werkbank_kurzform.py spaces/marketing/workers/tests/kurzform_hilfen.py spaces/marketing/workers/tests/test_werkbank_kurzform.py
git commit -m "feat(marketing): Kurzform-Szenen und -Schritte aus dem Konzept ohne Modell" -m "Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>" -- <dieselben Pfade>
```

---

### Task 2: Prüfungen vor dem Bau

**Files:**
- Modify: `spaces/marketing/workers/werkbank_kurzform.py`
- Modify: `spaces/marketing/workers/tests/test_werkbank_kurzform.py`

**Interfaces:**
- Consumes: `kurzvideo_lesen.pruefen`, `video_bild.finden`, `video_bild.finden_clip`, `video_slides.bild_pruefen(bild, saetze, format, figur_gross, worte)`, `bauen` aus Task 1.
- Produces:
  - `class KurzformFehler(Exception)` mit Attribut `satz: str`.
  - `kurzform(auftrag: str, kurzvideo: dict, figur_gross: Callable[[int, int], bool]) -> Kurzform`. `figur_gross(nr, anzahl)` sagt, ob Szene `nr` von `anzahl` die große Figur zeigt.
  - Sätze, wörtlich:
    - `SATZ_GRENZE = "Abschnitt {nr} endet nicht an einer Satzgrenze."`
    - `SATZ_WORTE = "Abschnitt {nr}: Die Werkbank zählt in \"sagt\" andere Wörter als das Konzept."`
    - `SATZ_BILD = "Abschnitt {nr}: Das Bild {datei} gibt es nicht."`
    - `SATZ_CLIP = "Abschnitt {nr}: Den Clip {datei} gibt es nicht."`
    - `SATZ_HOCH = "Abschnitt {nr}: Die Folie passt nicht ins Hochformat ({grund})."`

Reihenfolge in `kurzform`; der erste Fund wirft:
1. `pruefen(kurzvideo)` liefert etwas: `KurzformFehler(fehler[0])`.
2. Je Abschnitt: `sum(len(woerter(s)) for s in saetze(sagt)) != len(sagt.split())` ergibt `SATZ_WORTE`. Je Nachbarpaar: `saetze(a + " " + b) != saetze(a) + saetze(b)` ergibt `SATZ_GRENZE` mit der Nummer von `a`.
3. Jede `datei` in Abschnittsreihenfolge (erstes Bild, dann `weitere`). `.mp4` ohne `bewegung` geht über `finden_clip`, alles andere über `finden`, je mit `erlaubt=None` (wie `szene_rendern` ohne `bild_ordner`).
4. `bauen(...)`. Danach je Szene `bild_pruefen(bild, len(s), "hoch", figur_gross(nr, k), [len(woerter(x)) for x in s])` mit `s = saetze(sprechtext)`. Beim ersten Satz gilt: `Schritt i: <grund>` → Abschnitt des Schritts `i`; ohne Schrittnummer der erste Abschnitt der Szene. Daraus wird `SATZ_HOCH` mit `<grund>` ohne Präfix.

- [ ] **Step 1: Fehlschlagende Tests**

```python
def test_kurzform_gueltig(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    gefragt = []
    k = kurzform("aid", KONZEPT, lambda nr, n: gefragt.append((nr, n)) or False)
    assert len(k.szenen) == 2 and gefragt == [(1, 2), (2, 2)]

def test_alte_version_erster_satz(tmp_path, monkeypatch):
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", {**KONZEPT, "version": 1}, lambda nr, n: False)
    assert f.value.satz == "Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."

def test_satzgrenze_abkuerzung_scheitert(tmp_path, monkeypatch):
    # Abschnitt 4: "Ein Rezept hilft nichts, dann bleibt der Teig flach usw."
    assert f.value.satz == "Abschnitt 4 endet nicht an einer Satzgrenze."

def test_datei_fehlt(tmp_path, monkeypatch):
    (bilder_anlegen(tmp_path, monkeypatch) / "c.png").unlink()
    assert f.value.satz == "Abschnitt 2: Das Bild probe/c.png gibt es nicht."
    # Pfad nach oben ("probe/../c.png") faellt ebenso durch

def test_folie_zu_eng_neben_grosser_figur(tmp_path, monkeypatch):
    # Abschnitt 3 als stichpunkte mit 4 Punkten; figur_gross immer True (hochkant gross: hoechstens 3 Punkte)
    assert f.value.satz.startswith("Abschnitt 3: Die Folie passt nicht ins Hochformat (")
    # dieselbe Folie mit figur_gross False: gueltig

def test_nichts_entsteht_vor_den_pruefungen(tmp_path, monkeypatch):
    gebaut = []
    monkeypatch.setattr(werkbank_kurzform, "bauen", lambda *a: gebaut.append(a))
    # Datei fehlt -> KurzformFehler, bauen nie gerufen
    assert gebaut == []
```

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl**

Run: `… test_werkbank_kurzform.py … kvb-2`. Expected: FAIL mit `ImportError` (`kurzform`, `KurzformFehler`).

- [ ] **Step 3: `kurzform` und `KurzformFehler` schreiben** (wie oben; Import von `claw.video_bild` und `claw.video_slides` dazu).

- [ ] **Step 4: Tests grün** (Run wie Step 2, Expected: PASS).

- [ ] **Step 5: Commit** `feat(marketing): Kurzform prüft Konzept, Satzgrenzen, Dateien und Hochformat vor dem Bau` mit den zwei Pfaden.

---

### Task 3: Migration 119 (Kennzeichen, Format, Vorgabe, Setzen)

**Files:**
- Create: `spaces/marketing/db/119_video_kurzform.sql`
- Create: `spaces/marketing/db/verify_119.sql`
- Create: `spaces/marketing/db/rueckweg/119_video_kurzform_zurueck.sql`
- Create: `spaces/marketing/tests/test_migration_119.py`
- Create: `spaces/marketing/tests/test_migration_119_rueckweg.py`

**Interfaces:**
- Consumes: `marketing.video_szene_text_setzen(uuid, jsonb) → text` (zuletzt in 112 ersetzt; gilt, wie sie nach 118 in der Datenbank steht), `auftrag.stand_setzen`, `marketing._video_zaehlen`. Alle unverändert.
- Produces:
  - `marketing.video_werke.form text NOT NULL DEFAULT 'lang' CONSTRAINT video_werke_form_check CHECK (form IN ('lang', 'kurz'))`
  - `marketing.video_szenen.format text CONSTRAINT video_szenen_format_check CHECK (format = 'hoch')`
  - `marketing.video_szenen.vorgabe jsonb CONSTRAINT video_szenen_vorgabe_check CHECK (jsonb_typeof(vorgabe) = 'array')`
  - Alle drei per `ADD COLUMN IF NOT EXISTS`, die CHECKs inline: so bleibt 119 wiederholbar.
  - `marketing.video_kurzform_setzen(p_auftrag uuid, p_gliederung jsonb, p_szenen jsonb) RETURNS int`. Liefert die Zahl der Szenen, `NULL` = abgelehnt, und dann ändert sich nichts.

Kopf, wörtlich:
```
-- RUNBOOK: nach 118. Idempotent, eine Transaktion. Danach verify_119 (in ROLLBACK).
-- 119 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 119 bleibt stehen.
```
Darunter: Zweck, Sperren (`ALTER TABLE` nimmt `ACCESS EXCLUSIVE` auf `video_werke` und `video_szenen` bis COMMIT), der Hinweis, dass die Reihe der Bildaufträge in 120 folgt, `BEGIN; SET LOCAL lock_timeout = '5s'; … COMMIT;`, `REVOKE ALL ON FUNCTION marketing.video_kurzform_setzen(uuid, jsonb, jsonb) FROM PUBLIC;`. Kein GRANT, kein SECURITY DEFINER.

`video_kurzform_setzen`, in dieser Reihenfolge:
1. `NULL`, wenn `p_gliederung` kein Objekt ist oder `p_szenen` keine Liste mit 2 bis 6 Einträgen. Ebenso, wenn ein Eintrag kein Objekt ist, `bild` kein Objekt, `vorgabe` keine Liste oder `sprechtext` leer nach `btrim`. Bis hier wird nichts geschrieben.
2. Den Auftrag (`an = 'marketing' AND art = 'video'`) `FOR UPDATE` lesen. `NULL`, wenn sein Stand nicht `in_arbeit` oder `werkbank` ist. Dann das Werk `FOR UPDATE`. `NULL` ohne Werk, wenn `gliederung_stand <> 'geplant'` oder wenn es schon Szenen gibt.
3. Am Werk setzen: `form = 'kurz'`, `gliederung = p_gliederung`, `gliederung_stand = 'text_ok'`, `gliederung_fassung + 1`, `gliederung_aufgegeben = NULL`, `geaendert = now()`.
4. Je Eintrag (`nr` ab 1) eine Szene einfügen: `stufe` = Name der ersten Stufe, sonst `'Kurzvideo'`; `kurz = left(coalesce(x->>'kurz', ''), 200)`; `bildart 'slide'`, `uebergang 'blende'`, `format 'hoch'`, `vorgabe`, `stand 'geplant'`. Danach `video_szene_text_setzen(id, {sprechtext, bildart 'slide', bild, uebergang 'blende'})`; liefert das `NULL`, folgt `RAISE EXCEPTION`. So entstehen Fassung, Fassungseintrag (118) und Text-Vorschlag wie bei der langen Form, und der Selbstlauf entscheidet sie.
5. Steht der Auftrag in `in_arbeit`, folgt `auftrag.stand_setzen(p_auftrag, 'in_arbeit', 'werkbank')`; scheitert das, `RAISE`. Dann `_video_zaehlen` und Rückgabe der Szenenzahl.

`verify_119.sql`: klammert sich selbst (`BEGIN;` … `ROLLBACK;` allein auf ihrer Zeile) und liest nur. Geprüft werden die drei Spalten mit Typ, Vorgabe und CHECK, die Funktion mit genau dieser Signatur und dass `anon`, `authenticated` und `sales_app` sie nicht ausführen dürfen. Am Ende `RAISE NOTICE 'verify_119 ok';`, wie bei verify_118.

Rückweg, Kopf ab `-- Rueckweg zu 119_video_kurzform.sql:`. Der Kopf sagt: erst API und Arbeiter zurücksetzen. Reels verlieren Kennzeichen, Format und Vorgabe; ihre Szenen bleiben und liefen danach quer. Das Skript ist wiederholbar, auch ohne 119 davor. Inhalt: `DROP FUNCTION IF EXISTS marketing.video_kurzform_setzen(uuid, jsonb, jsonb);`, dann `DROP COLUMN IF EXISTS` für `vorgabe`, `format` und `form`, in einer Transaktion mit `lock_timeout`.

- [ ] **Step 1: Fehlschlagende Tests (`test_migration_119.py`, Muster von `test_migration_118.py`)**

Statisch (laufen immer):
```python
M119, VERIFY = DB / "119_video_kurzform.sql", DB / "verify_119.sql"
KOPF = "-- RUNBOOK: nach 118. Idempotent, eine Transaktion. Danach verify_119 (in ROLLBACK)."
REGEL = "-- 119 ersetzt keine Funktion; aeltere Dateien lassen sich danach erneut einspielen, 119 bleibt stehen."
NEU = {"video_kurzform_setzen": "marketing.video_kurzform_setzen(uuid, jsonb, jsonb)"}

def test_kopf_regel_und_eine_transaktion(): ...          # wie 118: Zeilen 1-2, BEGIN/lock_timeout, ein COMMIT
def test_keine_vorhandene_funktion_ersetzt():
    assert re.findall(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([\w.]+)\(", _ohne_kommentare(_sql())) == [
        "marketing.video_kurzform_setzen"]
def test_rechte_nur_entzogen(): ...                      # REVOKE genau NEU, kein GRANT, kein SECURITY DEFINER
def test_keine_tabelle_fuer_bildauftraege():
    assert not re.search(r"CREATE\s+TABLE", _ohne_kommentare(_sql()), flags=re.IGNORECASE)   # kommt mit 120
def test_verify_119_in_rollback_und_zusammen_eine_transaktion(): ...   # wie 118 mit zusammensetzen
```

Live (Fixture `pg`, Modulweit): `KETTE_BIS_117`, `M118`, dann `M119` zweimal. Hilfs-SQL `HILFEN_119` legt `pg_temp.reel119(p_laden text) RETURNS uuid` an: `auftrag.anlegen('sales', 'marketing', p_laden, 'probe', 'video', '{"thema":"Reel","kurzvideo":{"version":2}}')`, Stand `in_arbeit` mit Frist, `marketing.video_werk_beginnen(a)`. Dazu die Tabelle `r119(name, a)`. `SZENEN` sind zwei erfundene Szenen mit je zwei Schritten (`avatar` und `bildszene` mit `ab_wort` und `bewegung`) und je zwei Abschnitten als Vorgabe.
```python
def test_119_wiederholbar_und_verify(pg):
    assert "verify_119 ok" in pg.ausfuehren(_verify())
    assert "verify_119 ok" in pg.ausfuehren(zusammensetzen([str(M119), str(VERIFY)]))

def test_setzen_legt_reel_an_und_selbstlauf_nimmt_es(pg):
    # setzen -> 2; Werk form 'kurz', gliederung_stand 'text_ok'; Szenen 1, 2: text_wartet, format 'hoch',
    # vorgabe = Eingabe, bildart 'slide', uebergang 'blende', bild = Eingabe; Auftrag 'werkbank'
    # video_selbst_entscheiden -> 2; beide text_ok; video_szene_nehmen(a, '10 min')->>'format' = 'hoch'
    # video_fassungen(a): je Szene eine Fassung 1 mit dem Sprechtext

@pytest.mark.parametrize("fall", ["eine_szene", "sieben_szenen", "ohne_text", "vorgabe_kein_array",
                                  "bild_kein_objekt", "auftrag_erzeugt", "schon_szenen"])
def test_setzen_abgelehnt_aendert_nichts(pg, fall):
    # Ergebnis NULL; Werk, Szenen, Vorschlaege und Auftrag wie vorher (to_jsonb-Vergleich vor/nach)
    # "schon_szenen": Werk aus HILFEN_SQL/_werk (lange Form mit zwei Szenen)

def test_ton_neu_behaelt_format_vorgabe_und_bild(pg):
    # Reel setzen, selbst entscheiden, Szene 1 per UPDATE auf 'fertig' (Testaufbau), dann video_szene_ton_neu
    # -> true; format, vorgabe, bild, sprechtext unveraendert; stand 'text_ok'

def test_lange_form_bleibt(pg):
    # Werk aus _werk("w", "t119"): form 'lang', Szenen format/vorgabe NULL; _video_werk_json(a)->'szenen'->0
    # hat die Schluessel format und vorgabe mit null (to_jsonb), sonst unveraendert

def test_fremde_rollen_duerfen_nicht(pg):    # has_function_privilege fuer anon, authenticated, sales_app: false
```
`test_migration_119_rueckweg.py` (Muster `test_migration_118_rueckweg.py`): statisch Kopfzeile und eine Transaktion. Live (eigene Fixture mit derselben Kette): erst Rückweg zweimal, dann sind die Spalten und die Funktion weg, andere Spalten von `video_szenen` sind unverändert, `video_szene_ton_neu` läuft weiter, und 119 lässt sich danach wieder einspielen (danach `verify_119 ok`).

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl**

Run: `… -m pytest spaces/marketing/tests/test_migration_119.py spaces/marketing/tests/test_migration_119_rueckweg.py … kvb-3`. Expected: die statischen Tests mit `FileNotFoundError`; die Live-Tests ebenso, wenn `MARKETING_TEST_PG_BIN` gesetzt ist, sonst übersprungen.

- [ ] **Step 3: die drei SQL-Dateien schreiben** (wie oben).

- [ ] **Step 4: Tests grün**, dazu die Nachbarn:

Run: `… test_migration_119.py test_migration_119_rueckweg.py test_migration_118.py test_migration_117.py … kvb-3`. Expected: PASS (Live-Tests nur mit `MARKETING_TEST_PG_BIN`; sonst den Satz „Live übersprungen“ in den Bericht).

- [ ] **Step 5: Commit** `feat(marketing): Migration 119 - Kurzform am Werk, Format und Vorgabe je Szene` mit den fünf Pfaden.

---

### Task 4: Arbeiter-Weg der Kurzform und Kennzeichen im Kopf

**Files:**
- Modify: `spaces/marketing/api/werkbank.py`
- Modify: `spaces/marketing/workers/werkbank_api.py`
- Modify: `spaces/marketing/tests/test_werkbank_api.py`
- Create: `spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py`

**Interfaces:**
- Consumes: Grenzen aus Task 1, `video_slides.HOCH_VORLAGEN`, `marketing.video_kurzform_setzen` aus Task 3.
- Produces:
  - In `_werk(aid)` kommt das Feld `form` dazu, per `(SELECT to_jsonb(w)->>'form' FROM marketing.video_werke w WHERE w.auftrag = auftraege.id) AS form` in derselben Abfrage. Ohne 119 ist es `NULL`; die Zahl der Abfragen bleibt gleich.
  - In `_vorschlag(kennung, mandant)` kommt `form` ebenso dazu (`… WHERE w.auftrag = v.auftrag) AS form`).
  - `pult_werk` antwortet zusätzlich mit `"reel": kopf.get("form") == "kurz"`.
  - `_kurzform_pruefen(payload: dict) -> tuple[dict, list[dict]]` mit 422 und den Sätzen:
    - `Eine Kurzform braucht eine Gliederung`
    - `Eine Kurzform braucht 2 bis 6 Szenen`
    - `Szene {i}: Sprechtext fehlt`
    - `Szene {i}: Ein Bild der Kurzform braucht 2 bis 16 Schritte`
    - `Szene {i}: Schritt {j} hat keine Vorlage des Hochformats`
    - `Szene {i}: Die Vorgabe nennt 2 bis 4 Abschnitte`
    - `Die Kurzform ist zu groß`, wenn `len(json.dumps(payload)) > JSON_MAX`.
  - `_bild_pruefen` und `_gliederung_pruefen` bleiben unverändert.
  - Route `POST /api/werkbank/arbeiter/{aid}/kurzform`, Body `{gliederung, szenen}`. Reihenfolge wie bei `gliederung_setzen`: `_bild_schluessel` → `_uuid_oder_404` → `_werk` → `_kurzform_pruefen` → `_schreiben("SELECT marketing.video_kurzform_setzen(<a>::uuid, <g>, <s>) AS n")`. Antwort `{"szenen": n}`; `n` ist `NULL` → 409 `Die Kurzform ist gerade nicht dran`.
  - `WerkbankApi.kurzform(self, aid: str, gliederung: dict, szenen: list[dict]) -> int`.

- [ ] **Step 1: Fehlschlagende Tests**

In `test_werkbank_api.py`:
```python
KURZ = {"gliederung": {"titel": "T", "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": "a"}, {"kurz": "b"}]}]},
        "szenen": [{"kurz": "a", "sprechtext": "Eins zwei drei. Vier fünf sechs.",
                    "bild": {"schritte": [{"vorlage": "avatar", "ab_satz": 0},
                                          {"vorlage": "bildszene", "ab_satz": 1, "datei": "probe/a.png"}]},
                    "vorgabe": [{"nr": 1}, {"nr": 2}]}] * 2}

def test_kurzform_setzt_ueber_die_neue_funktion(db, c):
    db.antworten = [[KOPF_OK], [{"n": 2}]]
    r = c.post(f"{A}/{AID}/kurzform", json=KURZ, headers=B)
    assert r.status_code == 200 and r.json() == {"szenen": 2}
    assert "to_jsonb(w)->>'form'" in db.sql[0]
    assert db.sql[1].startswith(f"SELECT marketing.video_kurzform_setzen('{AID}'::uuid, ")

def test_kurzform_nicht_dran_409(db, c): ...               # [{"n": None}] -> 409, Satz wie oben

@pytest.mark.parametrize("aenderung, satz", [
    ({"szenen": KURZ["szenen"][:1]}, "Eine Kurzform braucht 2 bis 6 Szenen"),
    ({"szenen": KURZ["szenen"] * 4}, "Eine Kurzform braucht 2 bis 6 Szenen"),
    (17 Schritte in Szene 1, "Szene 1: Ein Bild der Kurzform braucht 2 bis 16 Schritte"),
    (Vorlage "agenda" in Szene 2, "Szene 2: Schritt 1 hat keine Vorlage des Hochformats"),
    (Vorgabe mit 5 Abschnitten, "Szene 1: Die Vorgabe nennt 2 bis 4 Abschnitte"),
    ({"gliederung": None}, "Eine Kurzform braucht eine Gliederung")])
def test_kurzform_grenzen_422_ohne_schreiben(db, c, aenderung, satz):
    db.antworten = [[KOPF_OK]]
    r = c.post(f"{A}/{AID}/kurzform", json={**KURZ, **aenderung}, headers=B)
    assert r.status_code == 422 and r.json()["detail"] == satz and len(db.sql) == 1

def test_kurzform_ohne_schluessel_401_fremder_auftrag_404(db, c): ...

def test_lange_form_grenzen_unveraendert():
    assert (werkbank.SZENEN_MIN, werkbank.SZENEN_MAX) == (8, 15) and werkbank.SCHRITTE_MAX == 5

def test_pult_werk_meldet_reel(db, c): ...   # Kopf mit form 'kurz' -> "reel": True; ohne form -> False
```
In `test_werkbank_arbeiter_kurzform.py` der Client-Test: `api._anfrage` wird ersetzt und zeichnet `("POST", f"/{AID}/kurzform", {"gliederung": g, "szenen": s})` auf, Rückgabe `{"szenen": 2}`, `api.kurzform(AID, g, s) == 2`.

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl** (`… test_werkbank_api.py spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py … kvb-4`; Expected: 404/405 für die Route, `AttributeError` für `kurzform`).

- [ ] **Step 3: API und Client ändern** (wie oben; Imports aus `werkbank_grenzen` und `video_slides` neben die bestehenden).

- [ ] **Step 4: Tests grün**, dazu `test_chat_werkbank.py` und `test_oberflaeche_werkbank_pruefen.py` unverändert grün (die Kopfabfrage ist nur breiter).

- [ ] **Step 5: Commit** `feat(marketing): Arbeiter-Weg für die Kurzform und Kennzeichen im Kopf` mit den vier Pfaden.

---

### Task 5: Arbeiter verzweigt ohne Modell

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`
- Modify: `spaces/marketing/workers/werkbank_kurzform.py`
- Modify: `spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py`

**Interfaces:**
- Consumes: `werkbank_kurzform.kurzform`, `KurzformFehler`, `WerkbankApi.kurzform`, `REEL_SATZ`.
- Produces in `werkbank_arbeiter.py`:
  - `_ist_reel(werk: dict) -> bool`: `eingabe` ist ein Objekt mit dem Schlüssel `kurzvideo`.
  - `_figur_gross_fuer(werk: dict) -> Callable[[int, int], bool]`: ruft `_format_und_figur({**werk, "szenen": [{"nr": i} for i in 1..anzahl]}, {"nr": nr, "format": "hoch", "bildart": "slide"}, {"bildart": "slide"})[1]`. So entscheidet die Prüfung mit derselben Figur wie später der Render.
  - `_kurzform(c: _Lauf, werk: dict) -> str | None`, Ergebnisse `"gliederung"`, `"fehler"` oder `None`:
    - `KurzformFehler` → `c.aufgeben(lambda: c.api.gliederung_aufgegeben(aid, f.satz, wunsch), _gliederung_schluessel(werk))`.
    - API 409 → `None`.
    - API 422 → aufgeben mit `f"{ABGELEHNT} {grund[:200]}"`.
    - Sonst `c.lease`, `c.api.kurzform(...)`. Bei `fehlend > 0` folgt `c.hinweis(aid, "kurzform_bilder_fehlen", hinweis_fehlend(n))`, dann `c.selbst(aid)`.
  - `_gliederung`: direkt nach der Prüfung auf `geparkt` kommt `if _ist_reel(werk): return _kurzform(c, werk)`, vor Konzept-, Budget-, Deckel- und Modellweg.
  - `_texte`: direkt nach der Standprüfung, bei einem Reel: Jede Szene in `geplant` ohne `aufgegeben` wird einmal mit `REEL_SATZ` aufgegeben (`c.aufgeben(lambda: c.api.szene_aufgegeben(sid, REEL_SATZ, wunsch), ("szene", sid, wunsch))`). Rückgabe `None`, kein Modell.
  - `_fertig`: Bei einem Reel mit dem Ergebnis `"video"` gilt die Länge als Summe der `dauer_s` der Szenen. Weicht sie um mehr als ein Viertel von `kurzvideo.sekunden` ab, folgt `c.hinweis(aid, "kurzform_laenge", SATZ_LAENGE.format(ist=round(ist), soll=sekunden))`, ohne Neubau.
- Produces in `werkbank_kurzform.py`:
  - `hinweis_fehlend(n: int) -> str`: `"1 Bild aus einem Motiv fehlt. An seiner Stelle spricht die Figur, oder das Bild davor bleibt stehen."` bzw. `"{n} Bilder aus Motiven fehlen. An ihrer Stelle spricht die Figur, oder das Bild davor bleibt stehen."`
  - `SATZ_LAENGE = "Das Video ist {ist} Sekunden lang, das Konzept nennt {soll}. Neu gebaut wird es deshalb nicht."`

- [ ] **Step 1: Fehlschlagende Tests** (Fakes aus `test_werkbank_arbeiter`: `FakeApi`, `werk`, `zeile`, `wirft`, `sprechen_fake`, `rendern_fake`, Fixture `F`; dazu `class KurzApi(FakeApi)` mit `kurzform(aid, gliederung, szenen)`, die aufzeichnet und `len(szenen)` zurückgibt)

```python
REEL = {"thema": "Sauerteig", "kurzvideo": KONZEPT}

def test_reel_ruft_nie_das_modell(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    modell = wirft(AssertionError("Modellweg beruehrt"))
    F["kontext"] = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Kontext beruehrt"))
    api = KurzApi([werk(eingabe=REEL)])
    assert ein_durchlauf(api, fragen=modell, **F) == "gliederung"
    (aufruf,) = api.rufe("kurzform")
    assert len(aufruf["szenen"]) == 2 and api.zaehlt("aufruf") == 0 and api.zaehlt("gliederung") == 0
    # zweiter Durchlauf: Werk text_ok, Szene 2 faellt nach geplant -> aufgegeben mit REEL_SATZ, Modell nie
    api.werke = [werk(eingabe=REEL, stand="text_ok", szenen=[zeile(1, stand="fertig"), zeile(2)])]
    assert ein_durchlauf(api, fragen=modell, **F) != "fehler"   # _schritt faengt Ausnahmen: ein Modellruf hiesse "fehler"
    assert [a["grund"] for a in api.rufe("szene_aufgegeben")] == [REEL_SATZ] and api.zaehlt("aufruf") == 0

def test_reel_fehler_haelt_die_gliederung_an(F, tmp_path, monkeypatch):
    (bilder_anlegen(tmp_path, monkeypatch) / "c.png").unlink()
    api = KurzApi([werk(eingabe=REEL)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == ["Abschnitt 2: Das Bild probe/c.png gibt es nicht."]
    assert api.rufe("kurzform") == []
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)          # geparkt: kein zweiter Versuch
    assert api.zaehlt("gliederung_aufgegeben") == 1

def test_reel_motive_ersatzbild_und_hinweis(F, tmp_path, monkeypatch):
    # Abschnitt 1 erstes Bild und Abschnitt 2 Bild d als motiv -> hinweis kurzform_bilder_fehlen, n=2
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen",
                                    "satz": hinweis_fehlend(2)}]

def test_reel_api_409_wartet_422_gibt_auf(F, tmp_path, monkeypatch): ...   # KurzApi.kurzform wirft ApiFehler

def test_auftrag_ohne_kurzvideo_wie_bisher(F):
    api = KurzApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    assert api.rufe("kurzform") == [] and api.zaehlt("gliederung") == 1

def test_ton_neu_eines_reels_spricht_im_takt(F):
    gerufen = []
    F["sprechen"] = lambda text, stimme, ordner, **kw: gerufen.append(kw) or sprechen_fake(text, stimme, ordner)
    z = zeile(2, stand="wird_erzeugt", format="hoch", sprechtext="Eins zwei drei.", variante=1,
              layout_versatz=-1, vorgabe=[{"nr": 1}], bild={"schritte": [...]})
    api = KurzApi([werk(eingabe=REEL, stand="text_ok", szenen=[zeile(1, stand="fertig"), z])],
                  nehmen={AID_A: z})
    gerendert = []
    F["rendern"] = lambda szene, *a: gerendert.append(szene) or rendern_fake(szene, *a)
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "clip"
    assert gerufen[0]["takt"] is True and gerendert[0]["format"] == "hoch" and gerendert[0]["variante"] == 0

def test_reel_laenge_weicht_ab_hinweis(F): ...   # alle_fertig, fertigstellen=lambda api, w: "video";
                                                  # dauer_s 25 + 25 bei sekunden 30 -> Hinweis; 15 + 15 -> keiner
```

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl** (`… test_werkbank_arbeiter_kurzform.py … kvb-5`; Expected: `assert ein_durchlauf(...) == "gliederung"` scheitert, weil der Modellweg gerufen wird).

- [ ] **Step 3: Verzweigung, Hilfen, Hinweise schreiben** (wie oben).

- [ ] **Step 4: Tests grün, Vergleich mit dem Bestand**

Run: `… spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter.py spaces/marketing/workers/tests/test_werkbank_arbeiter_takt.py spaces/marketing/workers/tests/test_werkbank_kurzform.py … kvb-5`. Expected: PASS. Die beiden bestehenden Dateien bleiben ohne Änderung grün; das ist der Vergleichstest „ohne `kurzvideo` unverändert“.

- [ ] **Step 5: Commit** `feat(marketing): Werkbank baut ein Reel aus dem Konzept ohne Modell` mit den drei Pfaden.

---

### Task 6: Schalter „nur lokal“ für die Stimme

**Files:**
- Modify: `spaces/marketing/workers/werkbank_arbeiter.py`
- Modify: `spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py`

**Interfaces:**
- Consumes: `kurzform_probe.dienst_lokal(adresse) -> bool`, `kurzform_probe.lokal_senden(nutzlast)`, `video_stimme.DIENST` (als Modulattribut gelesen), `direkt_elevenlabs()`. Der Import `from spaces.marketing.workers import kurzform_probe` ist frei von Zyklen (`kurzform_probe` importiert den Arbeiter nicht).
- Produces:
  - `NUR_LOKAL_ENV = "WERKBANK_STIMME_NUR_LOKAL"`, `nur_lokal() -> bool`: wahr, wenn der Wert nach `strip()` gleich `"1"` ist. Das wird bei jedem Aufruf gelesen. Vorgabe aus.
  - `SATZ_NUR_LOKAL = "Die Werkbank soll nur lokal sprechen, aber der Sprech-Dienst liegt nicht auf diesem Rechner oder die bezahlte Stimme ist direkt eingestellt. Gesprochen wird nichts."`
  - In `_erzeugen`, nach `_stimme_bereit` und vor dem Nehmen: `if nur_lokal() and (direkt_elevenlabs() or not kurzform_probe.dienst_lokal(video_stimme.DIENST))`. Dann `c.hinweis(aid, "stimme_nur_lokal", SATZ_NUR_LOKAL)` und `return "wartet"`; keine Szene wird genommen.
  - In `_sprechen_gezaehlt`: Ist `nur_lokal()`, geht zusätzlich `senden=kurzform_probe.lokal_senden` an `c.sprechen`. Ohne Schalter bleibt der Aufruf wörtlich wie heute. Nennt die Antwort eine andere Stimme, wirft `lokal_senden` `StimmeFehler`, und die Szene scheitert über den bestehenden Weg `_szene_scheitert` (`szene_fehler`, kein Clip).

- [ ] **Step 1: Fehlschlagende Tests**

```python
def test_ohne_schalter_kein_senden(F, monkeypatch):        # kw von sprechen ohne "senden"
def test_schalter_an_lokal_senden(F, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    ...
    assert gerufen[0]["senden"] is kurzform_probe.lokal_senden

def test_schalter_an_dienst_nicht_lokal_wartet(F, monkeypatch):
    # DIENST "http://10.0.0.5:8138" -> Ergebnis "wartet", Hinweis stimme_nur_lokal, szene_nehmen nie gerufen

def test_schalter_an_bezahlte_stimme_direkt_wartet(F, monkeypatch):
    # monkeypatch.setattr(wa, "direkt_elevenlabs", lambda: True) -> wie oben

def test_schalter_an_fremde_stimme_bricht_ab(F, monkeypatch):
    monkeypatch.setattr(video_stimme, "_post", lambda n, url=None: (200, {"X-Ton-Engine": "fremd"}, b""))
    F["sprechen"] = lambda text, stimme, ordner, senden=None, **kw: senden({"text": text})
    # -> Ergebnis "fehler", ein szene_fehler, kein szene_clip, kein hochladen
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… kvb-6`).
- [ ] **Step 3: Schalter einbauen** (wie oben).
- [ ] **Step 4: grün**, mit `test_werkbank_arbeiter.py`, `test_werkbank_arbeiter_takt.py` und `test_kurzform_probe.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Werkbank-Schalter nur lokal für die Stimme` mit den zwei Pfaden.

---

### Task 7: Sperren aus N2 an Pult und Chat

**Files:**
- Modify: `spaces/marketing/api/werkbank.py`
- Modify: `spaces/marketing/tests/test_werkbank_api.py`
- Modify: `spaces/marketing/tests/test_chat_werkbank.py`

**Interfaces:**
- Consumes: `form` aus `_werk` und `_vorschlag` (Task 4), `REEL_SATZ`.
- Produces:
  - `_reel_gesperrt(zeile: dict) -> None`: Ist `form == "kurz"`, folgt `HTTPException(409, REEL_SATZ)`. Der Aufruf steht immer direkt nach der Mandantenprüfung (`_pult_werk` bzw. `_vorschlag(kennung, mandant)`) und vor jedem weiteren Lesen oder Schreiben.
  - Gesperrt sind:
    - `pult_szene_wunsch`, `pult_gliederung_wunsch`, `pult_wunsch_entwurf`, `pult_verbessern`, `pult_ganz_neu`
    - `pult_text_selbst`
    - `pult_oeffnen`, nur mit nicht leerem Wunsch
    - `pult_urteil`, nur mit `urteil == "nochmal"`
    - `pult_wunsch` (`/v/{kennung}/wunsch`)
    - `wuensche_eintragen`, der Chat. Dafür bekommt `_vormerken(aid, mandant, aufruf, reel_gesperrt: bool = False)` den Parameter; `wuensche_eintragen` übergibt `True`, `ton_vormerken` nicht.
  - Unverändert erlaubt: `pult_ton_neu`, `ton_vormerken`, `pult_vorgemerkt_anwenden`, `pult_oeffnen` ohne Wunsch, `nochmal-versuchen`, `neu-bauen`, `an-sales`, Stimme, Aussprache, `pult_urteil` mit `passt`.

- [ ] **Step 1: Fehlschlagende Tests**

```python
KOPF_REEL = {**KOPF_OK, "form": "kurz"}
GESPERRT = [("post", f"{PW}/{AID}/szene/2/wunsch", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/gliederung/wunsch", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/szene/2/wunsch-entwurf", {"text": "x"}),
            ("post", f"{PW}/{AID}/verbessern", {}), ("post", f"{PW}/{AID}/ganz-neu", {"wunsch": "x"}),
            ("post", f"{PW}/{AID}/szene/2/text", {"text": "x", "fassung": 1}),
            ("post", f"{PW}/{AID}/szene/2/oeffnen", {"wunsch": "anders"})]

@pytest.mark.parametrize("methode, pfad, extra", GESPERRT)
def test_reel_gesperrt_ohne_schreiben(db, c, methode, pfad, extra):
    db.antworten = [[KOPF_REEL]]
    r = getattr(c, methode)(pfad, json={"mandant": KOPF_OK["mandant"], "von": "seite", **extra}, headers=P)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and len(db.sql) == 1

def test_reel_urteil_nochmal_und_wunsch_am_vorschlag_gesperrt(db, c):   # {**VZ, "form": "kurz"}; passt geht durch
def test_reel_sperre_fremde_firma_404_zuerst(db, c):
    db.antworten = [[KOPF_REEL]]
    r = c.post(f"{PW}/{AID}/verbessern", json={"mandant": "beispielfirma", "von": "seite"}, headers=P)
    assert r.status_code == 404 and REEL_SATZ not in r.text
@pytest.mark.parametrize(...)   # ton-neu, oeffnen ohne Wunsch, vorgemerkt/anwenden, an-sales mit KOPF_REEL
def test_reel_erlaubte_wege_schreiben(db, c, ...): ...   # die jeweilige SQL-Funktion wird gerufen
```
In `test_chat_werkbank.py`:
```python
def test_reel_wunsch_aus_dem_chat_gesperrt_ton_erlaubt(db, c):
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz"}]]
    r = _chat(c, "wuensche", WUNSCH)
    assert r.status_code == 409 and r.json()["detail"] == REEL_SATZ and _geschrieben(db) == []
    db.antworten = [FIRMA_OK, [{**KOPF_OK[0], "form": "kurz"}], GESENDET_NEIN, [{"e": {"ok": True, "szenen": []}}]]
    assert _chat(c, "ton", {"szenen": [3]}).status_code == 200
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_werkbank_api.py test_chat_werkbank.py … kvb-7`; Expected: 200 statt 409).
- [ ] **Step 3: `_reel_gesperrt` an den genannten Stellen einsetzen.**
- [ ] **Step 4: grün** (dieselben Dateien, dazu `test_oberflaeche_werkbank_pruefen.py`: lange Form unverändert).
- [ ] **Step 5: Commit** `feat(marketing): Reel nur über das Konzept ändern (Sperren an Pult und Chat)` mit den drei Pfaden.

---

### Task 8: Prüfseite für Reels

**Files:**
- Modify: `spaces/marketing/api/oberflaeche/werkbank.py`
- Modify: `spaces/marketing/api/oberflaeche/werkbank_pruefen.py`
- Modify: `spaces/marketing/tests/test_oberflaeche_werkbank.py` (nur die Attrappe)
- Create: `spaces/marketing/tests/test_oberflaeche_werkbank_reel.py`

**Interfaces:**
- Consumes: `"reel"` aus `pult_werk` (über `daten.werk`), `vorgabe` je Szene (`to_jsonb(s)`), `REEL_SATZ`.
- Produces:
  - `werkbank.VORLAGEN` um `"bildszene", "avatar", "clipszene"` ergänzt. In `werkbank.TEXTE` gibt es je Sprache `v_bildszene`, `v_avatar` und `v_clipszene`: auf Deutsch „Bild“, „Figur spricht“, „Clip“, auf Englisch „Image“, „Presenter speaks“, „Clip“.
  - `werkbank_pruefen.TEXTE` je Sprache:
    - `vorgabe` („Vorgabe aus dem Konzept“ / „Brief from the concept“)
    - `vg_avatar` („Figur spricht“ / „Presenter speaks“)
    - `vg_bild` („Bild {datei}“ / „Image {datei}“)
    - `vg_motiv` („Motiv: {motiv}“ / „Motif: {motiv}“)
    - `vg_clip` („Clip {datei}“ / „Clip {datei}“)
    - `vg_folie` („Folie {art}“ / „Slide {art}“)
    - `vg_schlagwort` („Schlagwort: {text}“ / „Keyword: {text}“)
    - `reel_satz` (auf Deutsch `REEL_SATZ`; auf Englisch „You change a reel in its concept and hand it to the workbench again.“)
  - `_vorgabe_html(k, s) -> str`: Je Abschnitt der Vorgabe ein Listenpunkt mit `sagt` als `lesetext`. Darunter die Bilder in ihrer Reihenfolge (erstes Bild, dann `weitere`; `datei` vor `motiv`; Folie mit Art) und das Schlagwort, falls vorhanden. Alles per `e(...)` und `_kurz(...)`; ohne Vorgabe der leere Text.
  - `szene_html(..., reel: bool = False)`: Bei einem Reel kommt `_vorgabe_html` vor `_mehr_html`. Es gibt dann kein `_wunsch_html`, kein `_selbst_html` und keine versteckten Felder `f-`, `v-` und `ws-`.
  - `reel_fuss_html(k, fertig: bool) -> str`: `<p class="hinweis">` mit `reel_satz`, dazu bei `fertig` der Knopf „Fertig, an Sales“ (`form="wb-an-sales"`).
  - `seite_bauen`: Es gilt `reel = d.get("reel") is True`. Ist das Video bei einem Reel offen, steht statt des großen Formulars `<div class="reel">{inhalt}{reel_fuss_html(...)}</div>`, ohne `ganz_neu_html`. Die kleinen Formulare (Nur Ton neu, Stimme, Aussprache, An Sales) bleiben. Ohne `reel` bleibt das HTML wie bisher.
  - Attrappe: `self.reel: bool | None = None`, in `werk` als `**({"reel": self.reel} if self.reel is not None else {})`.

- [ ] **Step 1: Fehlschlagende Tests (`test_oberflaeche_werkbank_reel.py`, Fixtures `a`, `c` aus `test_oberflaeche_werkbank`)**

```python
VORGABE = [{"nr": 1, "sagt": "Der Teig ruht heute Nacht, lange.", "bild": "avatar", "schlagwort": "Über Nacht"},
           {"nr": 2, "sagt": "Mit wenig Hefe wird das Brot luftig.", "bild": "bild", "datei": "probe/c.png",
            "weitere": [{"bild": "bild", "motiv": "Brot auf dem Tisch", "bei": "luftig"}]}]

def test_reel_zeigt_vorgabe_und_satz_statt_verbessern(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.werk["szenen"][2].pop("fehler")                     # fertig ohne Fehler: Nur Ton neu ist erlaubt
    t = _seite(c)
    assert REEL_SATZ in t and 'value="verbessern"' not in t and 'id="wb-ganz-neu"' not in t
    assert 'name="w-3"' not in t and "Figur spricht" in t and "Bild probe/c.png" in t
    assert "Motiv: Brot auf dem Tisch" in t and "Schlagwort: Über Nacht" in t
    assert 'id="wb-ton-3"' in t                           # Nur Ton neu bleibt

def test_ohne_reel_alles_wie_bisher(c, a):
    assert 'value="verbessern"' in _seite(c) and REEL_SATZ not in _seite(c)

def test_reel_vorgabe_wird_escaped(c, a): ...          # sagt mit "<b>" erscheint als &lt;b&gt;

def test_anzeigenamen_der_hochformat_vorlagen():
    assert {"bildszene", "avatar", "clipszene"} <= set(werkbank.VORLAGEN)
    for s in ("de", "en"):
        assert all(werkbank.TEXTE[s][f"v_{v}"] for v in ("bildszene", "avatar", "clipszene"))

def test_reel_englisch(c, a): ...                      # Cookie sprache=en: "You change a reel in its concept"
```

- [ ] **Step 2: laufen lassen, sie schlagen fehl** (`… test_oberflaeche_werkbank_reel.py … kvb-8`).
- [ ] **Step 3: Seite ändern** (wie oben; Stil über vorhandene Klassen `meta`, `lesetext`, `hinweis`, kein neues CSS nötig).
- [ ] **Step 4: grün**, mit `test_oberflaeche_werkbank.py`, `test_oberflaeche_werkbank_pruefen.py` und `test_oberflaeche_werkbank_karte.py` unverändert grün.
- [ ] **Step 5: Commit** `feat(marketing): Prüfseite zeigt bei einem Reel die Vorgabe und den Satz aus N2` mit den vier Pfaden.

---

### Abschluss

- [ ] Alle Dateien dieses Plans zusammen laufen lassen (nicht der Gesamtlauf):
  `… -m pytest spaces/marketing/workers/tests/test_werkbank_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter_kurzform.py spaces/marketing/workers/tests/test_werkbank_arbeiter.py spaces/marketing/workers/tests/test_werkbank_arbeiter_takt.py spaces/marketing/workers/tests/test_kurzform_probe.py spaces/marketing/tests/test_migration_119.py spaces/marketing/tests/test_migration_119_rueckweg.py spaces/marketing/tests/test_migration_118.py spaces/marketing/tests/test_werkbank_api.py spaces/marketing/tests/test_chat_werkbank.py spaces/marketing/tests/test_oberflaeche_werkbank.py spaces/marketing/tests/test_oberflaeche_werkbank_pruefen.py spaces/marketing/tests/test_oberflaeche_werkbank_reel.py -q … kvb-ende`
- [ ] Bericht an den Betreiber:
  - Commits.
  - Ob die Live-Tests der Migration liefen.
  - Die Kamerafahrt-Regel und dass sie ab der zweiten Szene des Musters gegenüber dem Muster vertauscht läuft.
  - Die Ausroll-Reihenfolge für später: Datenbank (119), API, Arbeiter. Erst danach kommt eine Übergabe von Reels. Jedes davon braucht ein eigenes Ja.
