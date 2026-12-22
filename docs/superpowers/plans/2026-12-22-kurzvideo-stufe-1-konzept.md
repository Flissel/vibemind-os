# Kurzvideo Stufe 1: Konzept in Rowboat — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Rowboat-Agent kann nach einer Bauanleitung ein Kurzvideo-Konzept (Reel) als Seite schreiben, und ein Programm prüft dessen Datenblock gegen feste Grenzen. Ohne Übergabe an die Werkbank.

**Architecture:** Ein reines Python-Modul `kurzvideo_lesen.py` neben `konzept_lesen.py` prüft das Objekt `kurzvideo`; gemeinsame Vektoren halten sein Verhalten fest. Ein Platten-Skill `kurzvideo-konzept` (eine `SKILL.md` mit eingebetteter Seitenvorlage) sagt dem Agenten, wie er die Seite schreibt; Tests binden die Zahlen im Skill an die Konstanten des Moduls. Dazu eine Muster-Bauanleitung, die Verteilung des Skills und eine Ausroll-Anleitung.

**Tech Stack:** Python 3.12 (nur Standardbibliothek im Modul), pytest, PyYAML (in Tests, schon vorhanden), eine HTML-Datei mit Inline-Skript, PowerShell (`bauen.ps1`).

**Spec:** `docs/superpowers/specs/2026-12-22-kurzvideo-nach-konzept-design.md` (Abschnitte „Bauanleitung“, „Skill `kurzvideo-konzept`“, „Kurzvideo-Konzept (Datenblock)“, „Prüfprogramm“, Stufe 1).

## Global Constraints

- Öffentliches Repository: keine Namen von Personen, Marken, Kunden, Rechnern, keine Adressen, Preise, Schlüssel; in Texten heißt der Mensch „Betreiber“. Kein Name eines Video- oder Bilddienstes in neuen Dateien.
- `spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py` bleibt Byte für Byte unverändert (Sales hält ihren Hash fest). Ebenso unverändert: `server.py` und alles unter `spaces/rowboat/rowboat/` (der Fork).
- `kurzvideo_lesen.py`: genau eine Datei, nur Standardbibliothek, kein Import aus diesem Repository, keine Ein- und Ausgabe, nur reine Funktionen, Quelltext reines ASCII (Umlaute als `\uXXXX`). Gleiche Regel wie im Kopf von `konzept_lesen.py`.
- `SKILL.md` des neuen Skills: höchstens 19.000 Zeichen (ein Werkzeugergebnis wird sonst bei 20.000 abgeschnitten), Sprache Deutsch wie die Nachbar-Skills unter `spaces/rowboat/deploy/headless/skills/`.
- Die Seitenvorlage hält die Regel der App für Wissens-HTML ein (`WORKSPACE_HTML_CSP` in `spaces/rowboat/rowboat/apps/x/packages/shared/src/konzept.ts`): nur Inline-`<script>` und Inline-`<style>`, nichts aus dem Netz, keine Formulare, keine `href`-Links.
- Tests laufen aus der Wurzel des Arbeitsbaums: `PYTHONDONTWRITEBYTECODE=1 python -m pytest <pfade> -q -p no:cacheprovider`. Bestehende Tests bleiben grün: `spaces/rowboat/tests/test_auftraege_konzept.py`, `test_auftraege_server.py`, `test_zentrale_skill.py`, `test_headless_deploy.py`.
- Commits: Conventional Commits, je Aufgabe einer oder wenige, nur die genannten Dateien einzeln stagen.

## Review Focus

- `sekunden` als `60.0` (ganzzahliger Gleitwert, so kommt JSON in Sales an) gilt; als `"60"`, `true` oder `60.5` gibt es einen Satz mit `"sekunden"`. → Task 1, Vektoren `sekunden_*`.
- Ein Abschnitt mit `datei` und `motiv` zugleich, oder ein `clip` mit `.mp4` und `bewegung`, wird abgelehnt und der Satz beginnt mit `Abschnitt <n>: `. → Task 1, Vektoren `bild_beides`, `clip_mp4_mit_bewegung`.
- Ein Text mit `<\/script` im Datenblock wird gelesen und kommt als `</script` an. → Task 1, Test `test_lesen_mit_maskiertem_script_ende`.
- Ein Datenblock über 20.000 Zeichen ergibt einen Satz und kein Objekt. → Task 1, Test `test_lesen_block_zu_lang`.
- Eine Seite mit kaputtem JSON im Datenblock zeigt einen lesbaren Satz statt einer leeren Seite. → Task 2, Test `test_vorlage_faengt_kaputtes_json` (das Skript enthält die Meldung und ein `try` um `JSON.parse`).

---

### Task 1: Prüfprogramm `kurzvideo_lesen.py` mit Vektoren

**Files:**
- Create: `spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py`
- Create: `spaces/rowboat/tests/kurzvideo_vektoren.json`
- Test: `spaces/rowboat/tests/test_auftraege_kurzvideo.py`

**Interfaces:**
- Consumes: aus dem übergebenen Modul `kl` (das ist `konzept_lesen`): `kl._block_finden(html) -> str | None`, `kl._json_parse(roh)` (wirft `ValueError`), `kl.utf16_laenge(s) -> int`, `kl.BLOCK_MAX`. Das Modul wird als Argument gereicht, weil die drei späteren Orte es verschieden importieren.
- Produces:
  - Konstanten `VERSION = 1`, `BILDER = ("avatar", "bild", "clip", "folie")`, `FOLIEN = ("titel", "zahl", "zitat", "stichpunkte")`, `SEKUNDEN_MIN, SEKUNDEN_MAX = 20, 90`, `ABSCHNITTE_MIN, ABSCHNITTE_MAX = 6, 24`, `ABSCHNITT_S_MIN, ABSCHNITT_S_MAX = 2.5, 12`, `THEMA_MIN, THEMA_MAX = 3, 300`, `ZIELGRUPPE_MAX = 300`, `BAUANLEITUNG_MAX = 200`, `KOPF_MAX = 2000`, `SAGT_MIN, SAGT_MAX = 10, 200`, `SCHLAGWORT_MAX = 28`, `UNTERZEILE_MAX = 60`, `DATEI_MAX = 120`, `MOTIV_MIN, MOTIV_MAX = 10, 300`, `ZEIGT_MIN, ZEIGT_MAX = 10, 200`, `CLIPS_MAX = 3`, `BILD_ENDUNGEN = (".png", ".jpg", ".jpeg", ".webp")`, `CLIP_ENDUNG = ".mp4"`.
  - `lesen(html: str, kl) -> tuple[dict | None, str | None]`: `(kurzvideo, None)`, `(None, satz)` oder `(None, None)`, wenn es keinen Datenblock gibt.
  - `pruefen(objekt: object) -> list[str]`: Fehlersätze in fester Reihenfolge; leer heißt gültig. Wirft nie.

Regeln von `lesen`: Block suchen; länger als `kl.BLOCK_MAX` (in Zeichen oder UTF-16-Einheiten) → Satz; kein gültiges JSON → Satz; kein Objekt → Satz; `art` ungleich `"konzept"` → Satz mit `"art"`; `bezuege` keine Liste von Texten → Satz mit `"bezuege"`; `kurzvideo` kein Objekt → Satz mit `"kurzvideo"`. Zurück geht nur das Objekt `kurzvideo`.

Regeln von `pruefen`, in dieser Reihenfolge, je Feld höchstens ein Satz. Jeder Satz zu einem Feld der obersten Ebene enthält den Feldnamen in doppelten Anführungszeichen; jeder Satz zu einem Abschnitt beginnt mit `Abschnitt <n>: ` (n ab 1) und es gibt je Abschnitt höchstens einen Satz (der erste Verstoß). Längen zählen die Zeichen des Texts ohne Leerraum an den Rändern (`str.strip()`).
1. Kein Objekt → ein Satz, sonst nichts.
2. Unbekannter Schlüssel auf der obersten Ebene → ein Satz, der den ersten unbekannten Namen nennt. Erlaubt und Pflicht sind genau: `version`, `thema`, `zielgruppe`, `bauanleitung`, `sekunden`, `hook`, `kernaussage`, `abschluss`, `auftrag`, `abschnitte`.
3. `version` ist die ganze Zahl 1 (kein Wahrheitswert).
4. `thema` Text, 3 bis 300. `zielgruppe` Text, höchstens 300 (leer erlaubt).
5. `bauanleitung` ist `null` oder Text mit 1 bis 200 Zeichen, ohne `\`, ohne `..`, nicht mit `/` beginnend, nicht auf `.md` endend.
6. `sekunden`: ganze Zahl oder ganzzahliger Gleitwert, kein Wahrheitswert, 20 bis 90.
7. `hook`, `kernaussage`, `abschluss`: je Text mit mindestens 1 Zeichen (je eigener Satz); zusammen höchstens 2.000 (ein Satz mit `"abschluss"`).
8. `auftrag`: `null` oder genau 8 Zeichen aus `0-9a-f`.
9. Kein Text irgendwo im Objekt enthält U+0000 (ein Satz).
10. `abschnitte`: Liste mit 6 bis 24 Einträgen. Ist `sekunden` gültig: mindestens `ceil(sekunden / 12)` und höchstens `floor(sekunden / 2.5)` Einträge (ein Satz mit `"abschnitte"` und beiden Zahlen).
11. Je Abschnitt: Objekt; `sagt` Text 10 bis 200; `bild` aus `BILDER`; danach nach Bildart:
    - `avatar`: erlaubt `sagt`, `bild`, `schlagwort`, `unterzeile`.
    - `bild`: `schlagwort` Pflicht; `unterzeile` freiwillig; genau eines von `datei` (Bild) und `motiv`.
    - `clip`: entweder `datei` mit Endung `.mp4` und weder `motiv` noch `bewegung`; oder genau eines von `datei` (Bild) und `motiv`, dazu `bewegung` Pflicht. `schlagwort`, `unterzeile` freiwillig.
    - `folie`: `folie` aus `FOLIEN`, `zeigt` Text 10 bis 200; sonst nichts.
    - Jeder nicht erlaubte Schlüssel ist ein Verstoß.
    - `schlagwort` 1 bis 28, `unterzeile` 1 bis 60, `motiv` und `bewegung` 10 bis 300.
    - `datei`: höchstens 120 Zeichen, Form `<ordner>/<pfad>` mit `<ordner>` aus `[a-z0-9_]{1,30}`, kein `\`, kein leeres Segment, kein Segment `.` oder `..`, Endung (ohne Beachtung der Großschreibung) aus `BILD_ENDUNGEN` für ein Bild oder `.mp4` für einen Clip.
    - Alle Texte eines Abschnitts sind einzeilig: kein Zeichen unter U+0020.
12. Höchstens 3 Abschnitte `clip` mit `bewegung` (ein Satz mit `"abschnitte"`).

`kurzvideo_vektoren.json`: `{"_hinweis": "...", "basis": <ein gültiges Objekt mit sekunden 60 und 8 Abschnitten, die alle vier Bildarten und beide Bildquellen zeigen, ohne Namen>, "faelle": [{"name", "aenderung", "gueltig", "fehler_enthaelt"?}]}`. `aenderung` ist eine Liste von Schritten `["setze", <pfad>, <wert>]` oder `["entferne", <pfad>]`; `<pfad>` ist eine Liste aus Schlüsseln und Indizes (z. B. `["abschnitte", 2, "schlagwort"]`). `fehler_enthaelt` ist ein Teiltext des ERSTEN Satzes. Die Datei ist hier maßgeblich; die späteren Kopien des Moduls prüfen gegen dieselbe Datei.

- [ ] **Step 1: Vektoren und Tests schreiben**

`kurzvideo_vektoren.json` mit mindestens diesen Fällen (Name → Änderung → Erwartung):

| name | aenderung | gueltig | fehler_enthaelt |
| --- | --- | --- | --- |
| basis | keine | ja | |
| sekunden_gleitwert_ganz | sekunden = 60.0 | ja | |
| sekunden_text | sekunden = "60" | nein | `"sekunden"` |
| sekunden_wahr | sekunden = true | nein | `"sekunden"` |
| sekunden_bruch | sekunden = 60.5 | nein | `"sekunden"` |
| sekunden_19 / sekunden_91 | 19 / 91 | nein | `"sekunden"` |
| sekunden_20_mit_8 | sekunden = 20 (8 Abschnitte, Grenze `floor(20/2.5)=8`) | ja | |
| sekunden_90_mit_8 | sekunden = 90 (Grenze `ceil(90/12)=8`) | ja | |
| sekunden_90_mit_7 | sekunden = 90, einen Abschnitt entfernen | nein | `"abschnitte"` |
| sekunden_20_mit_9 | sekunden = 20, einen Abschnitt anhängen | nein | `"abschnitte"` |
| version_2 / version_wahr | 2 / true | nein | `"version"` |
| thema_kurz | thema = "ab" | nein | `"thema"` |
| zielgruppe_leer | zielgruppe = "" | ja | |
| bauanleitung_null | null | ja | |
| bauanleitung_md | "Bauanleitungen/X.md" | nein | `"bauanleitung"` |
| bauanleitung_hoch | "../X" | nein | `"bauanleitung"` |
| hook_leer | hook = " " | nein | `"hook"` |
| kopf_zu_lang | abschluss = 2000 mal "a" | nein | `"abschluss"` |
| auftrag_hex | "0a1b2c3d" | ja | |
| auftrag_gross | "0A1B2C3D" | nein | `"auftrag"` |
| fremder_schluessel | setze `["titel"]` = "x" | nein | `titel` |
| schluessel_fehlt | entferne `["hook"]` | nein | `"hook"` |
| abschnitte_5 | auf 5 kürzen | nein | `"abschnitte"` |
| sagt_kurz | Abschnitt 3 sagt = "kurz" | nein | `Abschnitt 3: ` |
| bild_unbekannt | Abschnitt 1 bild = "film" | nein | `Abschnitt 1: ` |
| bild_ohne_schlagwort | bei einem `bild` schlagwort entfernen | nein | `Abschnitt ` |
| schlagwort_29 | 29 Zeichen | nein | `Abschnitt ` |
| bild_beides | bei einem `bild` zusätzlich motiv setzen | nein | `Abschnitt ` |
| bild_keines | bei einem `bild` datei entfernen | nein | `Abschnitt ` |
| datei_ohne_ordner | datei = "bild.png" | nein | `Abschnitt ` |
| datei_hoch | datei = "ordner/../x.png" | nein | `Abschnitt ` |
| datei_endung | datei = "ordner/x.gif" | nein | `Abschnitt ` |
| datei_grosse_endung | datei = "ordner/x.PNG" | ja | |
| clip_eigen | clip mit datei "ordner/c.mp4" allein | ja | |
| clip_mp4_mit_bewegung | dazu bewegung | nein | `Abschnitt ` |
| clip_ohne_bewegung | clip mit motiv, ohne bewegung | nein | `Abschnitt ` |
| clip_vier | vier clips mit bewegung | nein | `"abschnitte"` |
| folie_unbekannt | folie = "agenda" | nein | `Abschnitt ` |
| folie_mit_schlagwort | bei einer folie schlagwort setzen | nein | `Abschnitt ` |
| avatar_nackt | avatar nur mit sagt und bild | ja | |
| zeilenumbruch | sagt mit "\n" | nein | `Abschnitt ` |
| nul | thema mit U+0000 | nein | |
| kein_objekt | ganzes Objekt = [] | nein | |

Tests in `test_auftraege_kurzvideo.py` (Modul per `importlib.util.spec_from_file_location` laden wie in `test_auftraege_konzept.py`, `konzept_lesen` ebenso als `kl`):
- `test_vektoren(fall)` parametrisiert über `faelle`: Änderung auf eine tiefe Kopie von `basis` anwenden; `pruefen(...) == []` genau bei `gueltig`; sonst `fehler_enthaelt in pruefen(...)[0]`.
- `test_basis_ist_gueltig_und_wird_nicht_veraendert`: `pruefen` lässt sein Argument unverändert (Vergleich mit tiefer Kopie).
- `test_pruefen_wirft_nie`: für `None`, `3`, `"x"`, `[]`, `{"abschnitte": 3}`, `{"abschnitte": [None, 3, "x"]}` kommt eine nicht leere Liste von Texten.
- `test_je_abschnitt_hoechstens_ein_satz`: zwei Verstöße in Abschnitt 2 und einer in Abschnitt 5 ergeben genau zwei Sätze, `Abschnitt 2: ` vor `Abschnitt 5: `.
- `test_lesen_gueltige_seite`: HTML mit Datenblock `{"art":"konzept","bezuege":[],"kurzvideo":<basis>}` → `(basis, None)`.
- `test_lesen_ohne_block` → `(None, None)`; `test_lesen_art_videokonzept` → Satz mit `"art"`; `test_lesen_ohne_kurzvideo` → Satz mit `"kurzvideo"`; `test_lesen_kaputtes_json` → Satz.
- `test_lesen_block_zu_lang`: Block mit 20.001 Zeichen → `(None, satz)`.
- `test_lesen_mit_maskiertem_script_ende`: `thema` enthält im HTML `<\/script`; gelesen kommt `</script`.
- `test_quelle_ist_ascii_und_ohne_fremde_importe`: Bytes der Datei alle unter 128; per `ast` nur Importe aus der Standardbibliothek (`__future__`, `math`, `re` genügen).
- `test_konzept_lesen_unveraendert`: `git diff --quiet d379222e -- spaces/rowboat/deploy/headless/auftraege/konzept_lesen.py` hat Rückgabe 0 (übersprungen, wenn `git` oder der Commit fehlt).

- [ ] **Step 2: Tests laufen lassen, sie scheitern**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_auftraege_kurzvideo.py -q -p no:cacheprovider`
Expected: FAIL beim Laden, weil `kurzvideo_lesen.py` fehlt.

- [ ] **Step 3: `kurzvideo_lesen.py` schreiben**

Kopf der Datei wie bei `konzept_lesen.py`: wozu, Vendoring-Regel (byte-gleich an später drei Orten, Änderungen nur hier), öffentliche Namen. Dann Konstanten, `lesen`, `pruefen` nach den Regeln oben.

- [ ] **Step 4: Tests laufen lassen, sie bestehen**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_auftraege_kurzvideo.py spaces/rowboat/tests/test_auftraege_konzept.py -q -p no:cacheprovider`
Expected: alle bestanden (Übersprungene nur dort, wo sie es vorher schon waren).

- [ ] **Step 5: Commit**

```bash
git add spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py
git add spaces/rowboat/tests/kurzvideo_vektoren.json
git add spaces/rowboat/tests/test_auftraege_kurzvideo.py
git commit -m "feat(rowboat): Pruefprogramm fuer Kurzvideo-Konzepte mit Vektoren"
```

---

### Task 2: Skill `kurzvideo-konzept` mit Seitenvorlage

**Files:**
- Create: `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md`
- Test: `spaces/rowboat/tests/test_kurzvideo_skill.py`

**Interfaces:**
- Consumes: `kurzvideo_lesen.lesen(html, kl)`, `kurzvideo_lesen.pruefen(objekt)` und alle Konstanten aus Task 1.
- Produces: den Skill-Ordner; Task 3 verteilt genau die Datei `SKILL.md`.

Aufbau der `SKILL.md`:
- Kopf (YAML): `name: kurzvideo-konzept`; `description` in einem Satz mit den Auslösern „Reel-Konzept“, „Kurzvideo-Konzept“, „Reel nach Bauanleitung“ und der Abgrenzung „lange Videokonzepte bleiben bei der Fähigkeit konzept“; `tools: [file-readText, file-writeText, file-editText, file-mkdir, file-list, file-grep, file-glob]`.
- Abschnitte in dieser Reihenfolge, mit genau diesen Überschriften: `## Wann`, `## Ablauf`, `## Harte Regeln`, `## Datenblock`, `## Bildart wählen`, `## Vorlage`, `## Ändern`, `## Übergabe`, `## Vor dem Abschluss`.
- `## Ablauf`: (1) Bauanleitung bestimmen: Notizen unter `knowledge/Bauanleitungen/` auflisten; nennt der Betreiber eine, diese lesen; nennt er keine und gibt es mehrere, fragen; gibt es keine, das sagen und fragen, ob ohne gebaut werden soll (dann `bauanleitung: null`). (2) Inhalt aus dem Wissen holen, was der Betreiber nennt; nichts erfinden. (3) Abschnitte nach `Aufbau` und `Bildfolge` der Bauanleitung planen. (4) Seite schreiben. (5) Ein Satz an den Betreiber: was entstanden ist und wie viele Clip-Stellen es hat.
- `## Harte Regeln`: Ort `knowledge/Konzepte/<Name>.html`, nie unter `knowledge/Kanal/`; eine Datei; nichts aus dem Netz; keine Namen, Kontaktdaten oder Kundendetails, die der Betreiber nicht genannt hat; die Datei nicht selbst öffnen; kein HTML in den Chat.
- `## Datenblock`: die Form aus dem Entwurf und alle Grenzen aus Task 1 in Worten und Zahlen; `"art": "konzept"`; `bezuege` enthält `[[Bauanleitungen/<Name>]]` und jede benutzte Notiz; `</script` im Text als `<\/script` schreiben.
- `## Bildart wählen`: `avatar` für Einstieg, Übergang, Abschluss; `bild` mit `datei` nur, wenn der Betreiber die Datei im Gespräch nennt, sonst `motiv` (was zu sehen ist, ohne Text im Bild, ohne erkennbare Personen des öffentlichen Lebens, ohne Markenzeichen); `clip` sparsam, höchstens 3 mit `bewegung`, und der Hinweis, dass jeder Clip erst nach dem Ja des Betreibers mit Preis bestellt wird und bis dahin das Startbild steht; `folie` für Zahl, Zitat, Aufzählung.
- `## Vorlage`: genau ein Codeblock ` ```html `, die vollständige Seite. Anweisung: nur den Datenblock, den Titel (zweimal, gleich: `<title>` und `<h1>`) und den Absatz der Zusammenfassung ändern.
- `## Ändern`: mit `file-editText`, gezielt, nur im Datenblock; vorher neu lesen, wenn die Datei nicht eben selbst geschrieben wurde.
- `## Übergabe`: Die Übergabe von Kurzvideo-Konzepten an die Werkbank gibt es noch nicht. Bittet der Betreiber darum, das in einem Satz sagen. Das Werkzeug `video_auftrag_aus_konzept` nie für ein Kurzvideo-Konzept rufen.
- `## Vor dem Abschluss`: Prüfliste (Ort, Reihenfolge, Grenzen, nichts Externes, ein Satz).

Seitenvorlage (im Codeblock):
- Reihenfolge `<title>` → Datenblock `<script type="application/json" id="rowboat-konzept">` → `<style>` → Inhalt → `<script>`.
- Der Datenblock der Vorlage ist ein gültiges Beispiel mit neutralem Thema (kein Name, keine Marke), `sekunden` 60, 8 Abschnitte, darin jede Bildart, `bild` einmal mit `datei` und einmal mit `motiv`, ein `clip` mit `motiv` und `bewegung`.
- Statischer Inhalt: `<h1>` mit dem Titel, ein Absatz `<p id="zusammenfassung">` mit ein bis zwei Sätzen (Thema und Kernaussage; diesen Text findet die Suche der App), leere Behälter für Kopf, Tabelle, Fußzeile.
- Das Skript liest den Block mit `JSON.parse(document.getElementById('rowboat-konzept').textContent)` in einem `try`; scheitert das, zeigt die Seite „Der Datenblock ist kein gültiges JSON.“. Es zeichnet: Kopfzeile (Länge in Sekunden, Zielgruppe), einen Knopf „Bauanleitung öffnen“ nur bei gesetzter `bauanleitung` (Klick: `parent.postMessage({ type: 'rowboat:notiz-oeffnen', pfad: 'knowledge/' + bauanleitung + '.md' }, '*')`), Hook, Kernaussage, Abschluss, die Tabelle mit den Spalten „Nr“, „Was gesagt wird“, „Bildart“, „Was zu sehen ist“, und die Fußzeile „<n> Clip-Stellen. Jeder Clip wird erst nach deinem Ja mit Preis bestellt.“ (bei n = 0: „Keine Clip-Stellen.“; gezählt werden `clip` mit `bewegung`).
- Anzeige der Bildart: `avatar` → „Figur“, `bild` → „Bild“, `clip` → „Clip“, `folie` → „Folie“. „Was zu sehen ist“: Schlagwort und Unterzeile; darunter „Datei: …“ oder „Motiv: …“; beim Clip dazu „Bewegung: …“; bei der Folie „<Folienart>: <zeigt>“.
- Jeder Text aus dem Datenblock kommt über `textContent` in die Seite, nie über `innerHTML`.
- Aussehen: Farben als CSS-Variablen oben im `<style>`, hell und dunkel über `prefers-color-scheme`, lesbar ab 320 px (die Tabelle wird unter 600 px zu gestapelten Karten), nur Systemschriften.

- [ ] **Step 1: Tests schreiben**

`test_kurzvideo_skill.py` (lädt `kurzvideo_lesen` und `konzept_lesen` per Dateipfad; `_vorlage()` liefert den Inhalt des einzigen ` ```html `-Blocks):
- `test_kopf`: `name == "kurzvideo-konzept"`, `description` nicht leer und enthält „Reel“, `tools` ist genau die Liste oben.
- `test_werkzeuge_gibt_es_im_fork`: jeder Name aus `tools` kommt als Zeichenkette in `"…"` oder `'…'` in den Quelldateien unter `spaces/rowboat/rowboat/apps/x/packages/core/src/runtime/` vor (übersprungen, wenn der Ordner fehlt).
- `test_laenge`: `len(text) <= 19000`.
- `test_ueberschriften_in_reihenfolge`: die neun Überschriften stehen je genau einmal und in der Reihenfolge oben.
- `test_genau_eine_vorlage`: genau ein ` ```html `-Block.
- `test_reihenfolge_der_teile`: Positionen `<title>` < Datenblock < `<style>` < `<h1` < letztes `<script>`.
- `test_beispiel_ist_gueltig`: `lesen(_vorlage(), kl)` liefert ein Objekt, `pruefen(objekt) == []`; das Beispiel hat jede Bildart, ein `bild` mit `datei`, eines mit `motiv`, einen `clip` mit `bewegung`.
- `test_nichts_externes`: in der Vorlage kommt keines davon vor (ohne Beachtung der Großschreibung): `http://`, `https://`, `href=`, `src=`, `<form`, `<img`, `<link`, `<iframe`, `@import`, `url(`, `innerHTML`, `eval(`, `new Function`, `document.write`.
- `test_vorlage_faengt_kaputtes_json`: das Skript enthält `try`, `JSON.parse` und den Satz „Der Datenblock ist kein gültiges JSON.“.
- `test_skript_ist_gueltiges_javascript`: das letzte `<script>` in eine Datei unter `tmp_path` schreiben, `node --check <datei>` hat Rückgabe 0 (übersprungen ohne `node`).
- `test_zahlen_im_skill_folgen_dem_pruefprogramm`: der Text außerhalb der Vorlage enthält, aus den Konstanten gebildet, `f"{SEKUNDEN_MIN} bis {SEKUNDEN_MAX}"`, `f"{ABSCHNITTE_MIN} bis {ABSCHNITTE_MAX}"`, `str(SCHLAGWORT_MAX)`, `str(UNTERZEILE_MAX)`, `f"{MOTIV_MIN} bis {MOTIV_MAX}"`, `f"{SAGT_MIN} bis {SAGT_MAX}"`, `f"{ZEIGT_MIN} bis {ZEIGT_MAX}"`, `str(DATEI_MAX)`, `f"höchstens {CLIPS_MAX}"`, jede Bildart aus `BILDER` und jede Folienart aus `FOLIEN` in Backticks.
- `test_uebergabe_gibt_es_noch_nicht`: der Abschnitt `## Übergabe` enthält „gibt es noch nicht“ und `video_auftrag_aus_konzept` zusammen mit „nie“.
- `test_datei_nur_auf_nennung`: der Abschnitt `## Bildart wählen` enthält „nur, wenn der Betreiber die Datei im Gespräch nennt“.
- `test_keine_fremden_namen`: der Text enthält keinen Eintrag einer kleinen Sperrliste von Dienstnamen, die der Test selbst aus den Dateinamen `spaces/marketing/workers/*_cli.py` ableitet (Stamm vor `_cli`), ohne Beachtung der Großschreibung.

- [ ] **Step 2: Tests laufen lassen, sie scheitern**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py -q -p no:cacheprovider`
Expected: FAIL, weil `SKILL.md` fehlt.

- [ ] **Step 3: `SKILL.md` schreiben** nach dem Aufbau oben.

- [ ] **Step 4: Tests laufen lassen, sie bestehen**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py spaces/rowboat/tests/test_zentrale_skill.py -q -p no:cacheprovider`
Expected: alle bestanden.

- [ ] **Step 5: Die Seite aus der Vorlage als Datei erzeugen und den Pfad im Bericht nennen**

Den ` ```html `-Block unverändert nach `<Plan-Arbeitsordner>/beispiel-kurzvideo.html` schreiben (nicht ins Repository). Die Koordination sieht sie im Browser an (hell, dunkel, 320 px, kaputtes JSON).

- [ ] **Step 6: Commit**

```bash
git add spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md
git add spaces/rowboat/tests/test_kurzvideo_skill.py
git commit -m "feat(rowboat): Skill kurzvideo-konzept mit Seitenvorlage"
```

---

### Task 3: Muster-Bauanleitung, Verteilung, Ausroll-Anleitung

**Files:**
- Create: `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Erklaer-Reel.md`
- Modify: `spaces/rowboat/deploy/headless/bauen.ps1` (Kopfkommentar um Zeile 18, Variablen um Zeile 132, Prüfung um Zeile 148, Kopierschritt um Zeile 190: der dritte Skill wie die zwei vorhandenen)
- Modify: `spaces/rowboat/deploy/headless/README.md` (wo die zwei Skills genannt sind, den dritten nennen)
- Modify: `spaces/rowboat/tests/test_headless_deploy.py` (nur wo er die Skill-Liste von `bauen.ps1` festhält)
- Create: `docs/operations/2026-12-22-kurzvideo-stufe-1-ausrollen.md`
- Test: `spaces/rowboat/tests/test_kurzvideo_skill.py` (anhängen)

**Interfaces:**
- Consumes: den Skill-Ordner aus Task 2.
- Produces: nichts, worauf spätere Stufen im Code bauen.

Inhalt der Muster-Bauanleitung (Überschriften genau so, in dieser Reihenfolge): `# Erklär-Reel`, `## Wofür`, `## Aufbau`, `## Bildfolge`, `## Bewegtbild`, `## Ton`, `## Nicht`.
- Wofür: ein Gedanke in 45 bis 75 Sekunden erklärt, Hochformat.
- Aufbau: Einstieg mit dem Ergebnis oder der Überraschung (etwa 10 %), Frage oder Problem (15 %), Erklärung in zwei bis drei Schritten (50 %), Beleg oder Zahl (10 %), Abschluss mit einem nächsten Schritt (15 %).
- Bildfolge: Einstieg als Figur mit Schlagwort; die Frage als Clip oder Bild; in der Erklärung wechseln Bild und Figur, alle 3 bis 5 Sekunden ein Wechsel; Zahl, Zitat und Aufzählung als Folie; Abschluss als Figur. Nie zwei Folien hintereinander, höchstens ein Drittel der Abschnitte sind Folien.
- Bewegtbild: höchstens 2 Clip-Stellen, am Einstieg oder an der Frage; Menschen in einer Handlung, die Kamera fährt heran; nie für Text oder Zahlen.
- Ton: kurze Sätze, direkte Anrede, keine Begrüßung, kein Abspann.
- Nicht: keine Übergangseffekte zwischen Szenen, keine Kundennamen, keine Versprechen, die das Wissen nicht deckt.

Ausroll-Anleitung (ohne Rechnernamen und Adressen; Platzhalter `<host>`): Schritt 0 nur lesen (welcher Rowboat-Server den Chat des Betreibers bedient und wo sein Arbeitsordner liegt; es gibt `skills/` dort; es gibt noch kein `skills/kurzvideo-konzept` und keine Notiz `knowledge/Bauanleitungen/Erklaer-Reel.md`), Schritt 1 `SKILL.md` nach `<Arbeitsordner>/skills/kurzvideo-konzept/` kopieren (nur diese Datei, kein voller Lauf von `bauen.ps1`), Schritt 2 die Muster-Bauanleitung als `knowledge/Bauanleitungen/Erklaer-Reel.md` ablegen, Schritt 3 im Protokoll des Servers die Zeile `[disk-skills] reloaded` suchen, Schritt 4 Probe im Chat (ein Aufruf über das Abo, nur mit Ja): „Mach ein Reel-Konzept zu <Thema> nach der Bauanleitung Erklär-Reel“ und die entstandene Datei mit `kurzvideo_lesen` prüfen. Jeder Schritt braucht das Ja des Betreibers. Rücknahme: den Skill-Ordner und die Notiz löschen; entstandene Konzepte bleiben.

- [ ] **Step 1: Tests anhängen**

In `test_kurzvideo_skill.py`:
- `test_muster_bauanleitung_ueberschriften`: die sieben Überschriften je genau einmal, in Reihenfolge.
- `test_muster_bauanleitung_passt_zu_den_grenzen`: die Zahl hinter „höchstens“ im Abschnitt `## Bewegtbild` ist kleiner oder gleich `CLIPS_MAX`.
- `test_bauen_kopiert_den_skill`: `bauen.ps1` enthält `skills/kurzvideo-konzept` und einen Kopierschritt für dessen `SKILL.md`; der Ordner `Bauanleitungen` wird dort nicht kopiert.
- `test_ausroll_anleitung_ohne_adressen`: die Anleitung enthält `<host>`, keine IPv4-Adresse (Muster `\b\d{1,3}(\.\d{1,3}){3}\b`) und kein `@`.

- [ ] **Step 2: Tests laufen lassen, sie scheitern**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py -q -p no:cacheprovider`
Expected: die vier neuen Tests scheitern.

- [ ] **Step 3: Dateien schreiben und ändern** wie oben.

- [ ] **Step 4: Alle betroffenen Tests laufen lassen**

Run: `PYTHONDONTWRITEBYTECODE=1 python -m pytest spaces/rowboat/tests/test_kurzvideo_skill.py spaces/rowboat/tests/test_auftraege_kurzvideo.py spaces/rowboat/tests/test_headless_deploy.py spaces/rowboat/tests/test_zentrale_skill.py spaces/rowboat/tests/test_auftraege_konzept.py spaces/rowboat/tests/test_auftraege_server.py -q -p no:cacheprovider`
Expected: alle bestanden.

- [ ] **Step 5: Commit**

```bash
git add spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Erklaer-Reel.md
git add spaces/rowboat/deploy/headless/bauen.ps1
git add spaces/rowboat/deploy/headless/README.md
git add spaces/rowboat/tests/test_headless_deploy.py
git add spaces/rowboat/tests/test_kurzvideo_skill.py
git add docs/operations/2026-12-22-kurzvideo-stufe-1-ausrollen.md
git commit -m "feat(rowboat): Muster-Bauanleitung, Verteilung und Ausroll-Anleitung fuer kurzvideo-konzept"
```
