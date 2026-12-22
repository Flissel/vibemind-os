# Video-Mischform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Video-Werkbank kann eine Szene hochkant (1080x1920) rendern und kennt zwei neue Vorlagen, `bildszene` und `avatar`.

**Architecture:** Format wird eine Eigenschaft der Szene (`szene["format"]`), gelesen an einer Stelle (`video_slides.format_von`) und durch Komposition, Render und Verbinden gereicht. Die neuen Szenenarten sind Vorlagen in `video_slides` neben den bestehenden. Stil fürs Hochformat liegt in einer eigenen Datei, die nur im Hochformat angehängt wird.

**Tech Stack:** Python 3.11, pytest, HTML/CSS-Bausteine für HyperFrames 0.9.33, ffmpeg.

**Spec:** `docs/superpowers/specs/2026-12-22-video-mischform-design.md`

## Global Constraints

- Arbeitsordner: der Git-Arbeitsbaum, in dem dieser Plan liegt (Zweig `cc/video-mischform`). Nichts außerhalb anfassen, nichts pushen, nichts zusammenführen.
- Tests laufen so (aus der Wurzel des Arbeitsbaums): `PYTHONDONTWRITEBYTECODE=1 python -m pytest <pfade> -q -p no:cacheprovider --basetemp C:/Users/User/AppData/Local/Temp/pt-mischform`
- Vor jeder Aufgabe und danach müssen diese vier Dateien grün sein: `spaces/marketing/claw/tests/test_video_slides.py`, `spaces/marketing/claw/tests/test_video_bild.py`, `spaces/marketing/workers/tests/test_video_rendern.py`, `spaces/marketing/workers/tests/test_video_zusammen.py` (Ausgangsstand: 106 bestanden, 3 übersprungen). Kein bestehender Test wird geändert oder gelöscht.
- Ohne `format` in der Szene ist jede Ausgabe wie bisher: `komposition(...)` liefert für eine Szene ohne `format` und ohne die neuen Vorlagen byte-gleiches HTML wie vor der Änderung. `stil.css` und `erklaer.css` bleiben byte-gleich (nach der Schlussprüfung geändert: die Regeln der neuen Klassen liegen in `vollbild.css`, die nur mit einem Vollbild-Schritt angehängt wird).
- Das Repository ist öffentlich: keine Namen von Personen, Firmen, Marken oder Kunden in Code, Kommentaren, Tests und Commit-Nachrichten. Für den Menschen, der die Anlage betreibt, steht "Betreiber".
- Stil des Hauses: deutsche Bezeichner und Docstrings wie im Bestand, Zeilen bis etwa 120 Zeichen, alle Texte im HTML durch `html.escape` (`_e`), keine Verläufe im CSS (flache Flächen), Schriften nur lokal.
- TDD: erst der Test, der scheitert, dann der Code. Conventional Commits auf Deutsch (`feat(werkbank): ...`), ein Commit je Aufgabe genügt. Nur die eigenen Dateien einzeln mit `git add <pfad>` aufnehmen.
- Sichere Zone im Hochformat (aus dem Entwurf): oben 200 px, unten 380 px, links 70 px, rechts 140 px bleiben frei von Inhalt, Schlagworten und Figur.

## Review Focus

- `szene["format"]` mit einem unbekannten Wert (z. B. `"quadrat"`, `None`, `1`): gilt als `quer`, nichts bricht.
- Bildszene mit einer `datei`, die es nicht gibt oder die außerhalb der freigegebenen Ordner liegt: `RenderFehler` wie bei der Bildschirm-Folie, kein Clip.
- Avatar-Schritt in einer Szene ohne Figur (kein Erklär-Rahmen): erscheint als Titel mit dem Schlagwort, ohne Schlagwort leer; kein kaputtes Bild.
- Verbinden gemischter Clips (einer quer, einer hoch): `ZusammenFehler` mit der Szenennummer, kein Video.
- Sehr langes Schlagwort oder langer Stichpunkt im Hochformat: wird abgelehnt (Schlagwort) bzw. verkleinert sich (Dichte), läuft nie aus dem Bild.

---

### Task 1: Format `hoch` durch Komposition, Render und Verbinden

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py`
- Modify: `spaces/marketing/video_werkbank/vorlagen/rahmen.html`
- Create: `spaces/marketing/video_werkbank/vorlagen/hoch.css`
- Modify: `spaces/marketing/workers/video_rendern.py`
- Modify: `spaces/marketing/workers/video_zusammen.py`
- Modify: `spaces/marketing/video_werkbank/README.md` (kurzer Abschnitt "Format")
- Test: `spaces/marketing/claw/tests/test_video_format.py` (neu), `spaces/marketing/workers/tests/test_video_rendern.py` und `test_video_zusammen.py` (neue Tests anhängen)

**Interfaces:**
- Produces (in `video_slides`): `FORMATE = ("quer", "hoch")`; `MASSE = {"quer": (1920, 1080), "hoch": (1080, 1920)}`; `HOCH_VORLAGEN = ("titel", "zahl", "zitat", "stichpunkte", "bildszene", "avatar")`; `format_von(szene: object) -> str` (`"hoch"` nur, wenn `szene` ein dict ist und `szene.get("format") == "hoch"`, sonst `"quer"`); `bild_pruefen(bild: dict, saetze: int, format: str = "quer") -> list[str]`.
- Produces (in `video_rendern`): `normal_argumente(quelle, ziel, ton=None, format="quer")`; `rendern(komposition, ziel, ton=None, zeitlimit_s=900, format="quer")`; `szene_rendern` liest `video_slides.format_von(szene)` und reicht es an `bild_pruefen` und an die Normalisierung.
- Produces (in `video_zusammen`): `zusammenfuegen` nimmt Clips in einem der beiden Formate an.

- [ ] **Step 1: Tests schreiben, die scheitern** (`test_video_format.py`, mit den Helfern aus `spaces/marketing/claw/tests/slide_hilfen.py`):
  - `test_format_von`: `format_von({"format": "hoch"}) == "hoch"`; für `{}`, `{"format": "quer"}`, `{"format": "quadrat"}`, `{"format": None}`, `{"format": 1}`, `None` jeweils `"quer"`.
  - `test_ohne_format_bleibt_die_komposition_gleich`: `komposition(szene(), plan, {}, "ton.wav", 6.0)` ist gleich `komposition({**szene(), "format": "quer"}, ...)`, enthält `data-width="1920" data-height="1080"`, enthält die Klasse `hoch` nicht an der Wurzel und keinen Text aus `hoch.css`.
  - `test_hochformat_setzt_masse_und_klasse`: mit `{"format": "hoch"}` enthält das HTML `data-width="1080" data-height="1920"`, die Wurzel trägt die Klasse `hoch`, und der Inhalt von `hoch.css` steht im `<style>`.
  - `test_hochformat_nimmt_immer_layout_0`: eine Szene mit `nr` 2 und 3 im Hochformat trägt an den Schritten `v0`, nie `v1`/`v2`, und an der Wurzel im Erklär-Rahmen `layout-v0`.
  - `test_hochformat_lehnt_fremde_vorlagen_ab`: `bild_pruefen` mit `format="hoch"` meldet für `vergleich`, `agenda`, `code`, `ausgaenge`, `bildschirm` je `"<vorlage>: gibt es im Hochformat nicht"`; `titel`, `zahl`, `zitat`, `stichpunkte` bleiben ohne diesen Fehler; mit `format="quer"` kommt der Fehler nie.
  - `test_hochformat_dichte_verkleinert_lange_stichpunkte`: fünf Stichpunkte mit je 110 Zeichen ergeben im Hochformat ein `--k` kleiner als 1 und nicht kleiner als `DICHTE_MIN`.
  - in `test_video_rendern.py`: `normal_argumente(q, z, format="hoch")` enthält `scale=1080:1920,setsar=1`; ohne `format` weiter `scale=1920:1080,setsar=1`.
  - in `test_video_zusammen.py` (mit dem dort üblichen Ersatz für `pruefen`): zwei Clips 1080x1920 werden angenommen; ein Clip 1920x1080 nach einem Clip 1080x1920 gibt `ZusammenFehler`, dessen Text die Szenennummer und `1920x1080 statt 1080x1920` enthält; ein erster Clip 1280x720 gibt weiter den bisherigen Text mit `statt 1920x1080`.
- [ ] **Step 2: Laufen lassen, scheitern sehen.**
- [ ] **Step 3: Umsetzen.**
  - `rahmen.html`: die festen Maße durch `%%breite%%` und `%%hoehe%%` ersetzen; `komposition` füllt sie aus `MASSE[format_von(szene)]`.
  - `komposition`: im Hochformat `variante = 0`, Wurzelklasse zusätzlich ` hoch`, `hoch.css` nach `erklaer.css` anhängen; die Dichte rechnet mit einem eigenen Modus `"hoch"` (neue Einträge in `_BREITE` und `_HOEHE`, Werte so, dass Text in der sicheren Zone bleibt).
  - `hoch.css` (alle Regeln beginnen mit `.hoch`): Wurzel 1080x1920; Inhalt der Vorlagen `titel`, `zahl`, `zitat`, `stichpunkte` in der sicheren Zone, linksbündig, vertikal in der oberen Bildhälfte bis Mitte; Kopfzeile, Schild, Stufenanzeige und Leuchtlinie des Erklär-Rahmens so gesetzt, dass sie in der sicheren Zone liegen; die Figur des Rahmens unten mittig oberhalb der unteren Sperrzone (klein etwa 260 px, `gross` etwa 420 px), der Name darunter; Fortschrittsbalken am unteren Bildrand.
  - `video_rendern`: `format` wie in Interfaces; der Docstring nennt beide Maße.
  - `video_zusammen`: der erste Clip bestimmt das erwartete Maß, wenn seine Maße in `MASSE.values()` liegen, sonst gilt 1920x1080.
- [ ] **Step 4: Alle Tests der vier Dateien und die neue Datei laufen lassen, grün.**
- [ ] **Step 5: Commit** `feat(werkbank): Szenen im Hochformat rendern und verbinden`.

### Task 2: Vorlage `bildszene`

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py`, `spaces/marketing/claw/video_bild.py`, `spaces/marketing/workers/video_rendern.py`
- Create: `spaces/marketing/video_werkbank/vorlagen/bildszene.html`
- Modify: `spaces/marketing/video_werkbank/vorlagen/stil.css` (nur neue Regeln), `hoch.css`, `README.md`
- Test: `spaces/marketing/claw/tests/test_video_bildszene.py` (neu), `spaces/marketing/workers/tests/test_video_rendern.py` (anhängen), `spaces/marketing/claw/tests/test_video_bild.py` (anhängen)

**Interfaces:**
- Consumes: aus Task 1 `format_von`, `MASSE`, `HOCH_VORLAGEN`, `bild_pruefen(..., format=)`.
- Produces: `"bildszene"` in `video_slides.VORLAGEN`; `FELDER["bildszene"] = ("datei", "schlagwort", "unterzeile")`; `SCHLAGWORT_MAX = 28`; `video_slides.VOLLBILD_VORLAGEN = ("bildszene",)` (Task 3 hängt `"avatar"` an) für Schritte, die das ganze Bild füllen und über dem Rahmen liegen.

- [ ] **Step 1: Tests schreiben, die scheitern.**
  - Prüfung: gültig mit `datei` und `schlagwort`; Fehler bei fehlendem `schlagwort`, bei 29 Zeichen, bei fehlender `datei`; `unterzeile` freiwillig, zu lang ist ein Fehler; gültig in beiden Formaten.
  - HTML: der Schritt trägt `t-bildszene`; das Bild ist `<img class="vollbild" src="bild1.jpg" alt="">` mit dem `bild_name` aus dem Zeitplan; Schlagwort und Unterzeile stehen durch `html.escape` im HTML (Test mit `<b>` im Schlagwort); der Schritt hat immer die Klasse `bewegung zoom` (langsam heranfahrend); mit Logo der Marke enthält der Schritt `<img class="ecklogo" src="...">`, ohne Logo nicht; ohne `bild_name` kein `<img class="vollbild"` (leerer Grund statt kaputtem Bild).
  - Render (`test_video_rendern.py`, nach dem Muster der bestehenden Bildschirm-Tests dort): die Datei der Bildszene wird als `bild<i><endung>` neben die Komposition kopiert; eine unbekannte Datei gibt `RenderFehler` mit "Bilddatei, die es nicht gibt"; `bild_ordner` schränkt wie bei der Bildschirm-Folie ein.
  - `video_bild`: was das Modul heute für Schritte der Vorlage `bildschirm` tut (Stelle um Zeile 124), tut es genauso für `bildszene`.
- [ ] **Step 2: Laufen lassen, scheitern sehen.**
- [ ] **Step 3: Umsetzen.** Baustein `bildszene.html` mit Bild, Schleier (flache Fläche `rgba(0,0,0,.55)` über dem unteren Drittel), Schlagwort (fett, Großbuchstaben per CSS, Akzentfarbe, Anzeigeschrift) und Unterzeile (Großbuchstaben, Textfarbe weiß unabhängig vom Grund der Marke, da sie auf dem Schleier steht). Der Schritt bekommt `z-index` über Kopfzeile und Figur des Rahmens und einen deckenden Grund. Querformat: Schlagwort unten links. Hochformat: Schlagwort im unteren Drittel innerhalb der sicheren Zone, Schriftgröße so, dass 28 Zeichen in zwei Zeilen passen. In `szene_rendern` gilt die Kopier-Schleife für `bildschirm` und `bildszene`.
- [ ] **Step 4: Tests grün (die vier Dateien, `test_video_format.py`, die neue Datei).**
- [ ] **Step 5: Commit** `feat(werkbank): Bildszene mit Schlagwort im Vollformat`.

### Task 3: Vorlage `avatar`

**Files:**
- Modify: `spaces/marketing/claw/video_slides.py`
- Create: `spaces/marketing/video_werkbank/vorlagen/avatar.html`
- Modify: `spaces/marketing/video_werkbank/vorlagen/erklaer.css` (nur neue Regeln), `hoch.css`, `README.md`
- Test: `spaces/marketing/claw/tests/test_video_avatar.py` (neu)

**Interfaces:**
- Consumes: aus Task 2 `VOLLBILD_VORLAGEN`, `SCHLAGWORT_MAX`, die Klasse `ecklogo`.
- Produces: `"avatar"` in `VORLAGEN` und in `VOLLBILD_VORLAGEN`; `FELDER["avatar"] = ("schlagwort", "unterzeile")`, beide freiwillig.

- [ ] **Step 1: Tests schreiben, die scheitern.**
  - Prüfung: gültig ohne Felder, mit Schlagwort, mit beiden; Schlagwort über `SCHLAGWORT_MAX` und Unterzeile über `ZEILE_MAX` sind Fehler; gültig in beiden Formaten.
  - HTML mit Erklär-Rahmen und vorhandener Figur (die Figur `tux` aus dem Repository): der Schritt trägt `t-avatar` und enthält genau eine eigene Figur `<div class="figur mitte">` mit den drei Bildern `m0`, `m1`, `m2` (`figur_zu.png`, `figur_halb.png`, `figur_offen.png`); das Schlagwort steht escaped darin; im ganzen HTML gibt es dann zwei Elemente mit der Klasse `figur` (Rahmen und Schritt).
  - Mund: die Regeln aus `video_mund.keyframes` (`.figur .m0` usw.) treffen auch die Figur im Schritt; ein Test prüft, dass keine neue Regel in `erklaer.css` oder `hoch.css` die Eigenschaften `animation` oder `opacity` von `.figur.mitte .m0`, `.m1`, `.m2` überschreibt (die Dateien enthalten für `.mitte` keine Regel auf `img` mit `animation` oder `opacity`).
  - Ohne Erklär-Rahmen oder ohne Figur: der Schritt enthält keine `figur`; mit Schlagwort erscheint es als Titel (Klasse `kopf`), ohne Schlagwort ist der Inhalt leer.
  - Der Schritt liegt über dem Rahmen (`t-avatar` hat im CSS `z-index` über der Rahmenfigur und einen deckenden Grund in `var(--grund)`).
- [ ] **Step 2: Laufen lassen, scheitern sehen.**
- [ ] **Step 3: Umsetzen.** Die Figur im Schritt ist rund wie die Rahmenfigur, nur groß: Querformat etwa 620 px, links der Mitte, Schlagwort rechts daneben; Hochformat etwa 760 px, waagrecht mittig, in der Bildmitte, Schlagwort darüber in der sicheren Zone. Die Hüpf-Animation des Rahmens (`@keyframes tux` an `.erklaer .figur`) gilt für die Figur im Schritt nicht (`.figur.mitte { animation: none; }` auf dem Element selbst; das Wippen der inneren `.wippe` bleibt). `komposition` reicht `_inhalt` die Angabe, ob es eine Figur gibt.
- [ ] **Step 4: Tests grün (alle Dateien dieses Plans).**
- [ ] **Step 5: Commit** `feat(werkbank): Avatar-Szene mit großer Figur in der Bildmitte`.

### Task 4: Vorlage `clipszene` (Nachtrag)

Nach der Schlussprüfung auf Wunsch des Betreibers ergänzt; die Festlegungen stehen im Entwurf unter „Clip-Szene“.
Dateien: `claw/video_slides.py`, `claw/video_bild.py` (`finden_clip`, `VORLAGEN_MIT_CLIP`), `workers/video_rendern.py`
(`clip_argumente`, Vorbereitung in `szene_rendern`), `video_werkbank/vorlagen/clipszene.html`, `vollbild.css`,
`hoch.css`, Tests in `claw/tests/test_video_clipszene.py` und Anhänge in den Testdateien von `video_bild`,
`video_rendern` und `video_texte`.
