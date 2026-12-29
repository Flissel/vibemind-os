# Erklärfilm Stufe 3, Bilder mit Vorlage und Bildpaar: Bauplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Der Bildfilm der Regie kann neben Bildern aus dem Bestand auch Standbilder bestellen, die alle derselben Vorlage folgen, und er kann aus zwei deckungsgleichen Standbildern am PC eine Bewegung rechnen (`bildpaar`), ohne Modell und ohne Bestellung.

**Architecture:** Der Bildplan einer Szene nennt entweder ein Bild des Bestands oder ein Motiv als Text. Bestellt wird über denselben einen Geldweg wie im Folienfilm (`medien._Beschaffung._bezahlen`), mit einem neuen Motivschlüssel und einem Bestellbuch in Version 2, das Bücher der Version 1 unverändert liest. Das erste bestandene Bild eines Films ist seine Vorlage und geht bei jeder weiteren Bestellung als Vorlagenbild mit; `bezug_auf_szene` bestellt eine deckungsgleiche Abwandlung eines schon vorhandenen Bildes. Ein neues Modul `bildpaar.py` rechnet aus zwei Bildern mit numpy und Pillow die Einzelbilder und gibt sie an ffmpeg; passt das Paar nicht, baut die Szene mit `zoom` über dem zweiten Bild.

**Tech Stack:** Python 3.11, numpy, Pillow, ffmpeg (nur über die vorhandenen Bauteile), pytest. Keine neue Abhängigkeit.

**Spec:** `docs/superpowers/specs/2026-12-28-erklaerfilm-aus-fachquellen-design.md`, Abschnitte 5.3, 5.4 (nur `bildpaar`), 6, 7 (Stufe 3), 8, 10.

---

## Global Constraints

- **Ort:** Arbeitsbaum `<arbeitsbaum>`, Zweig `cc/erklaerfilm-stufe-3`, Ausgang `cc87b071`. Kein Push, kein Merge, kein Ausrollen, kein Dienststart.
- **Kein Modellaufruf, keine Bestellung, kein Netz** im Bau und in Tests, auch nicht für die Sichtprüfung und nicht für einen Preis. Alles, was den Bilddienst, die Augen der Sichtprüfung oder eine Stimme berührt, läuft über Attrappen (`QuellenAttrappe`, `BauteileAttrappe`). Die einzige Ausnahme steht in Task 5: die Hilfe-Ausgabe des Bilddienst-Programms lesen. Nie eine `.env` lesen.
- **Öffentliches Repo.** In Code, Tests, Texten, Kommentaren und Commit-Texten stehen keine Namen von Personen, Kunden oder Marken, keine Adressen, keine Schlüssel und kein Beispiel aus einem echten Auftrag. Beispiele heißen `firma-a`, „Muster GmbH“, Bilder `werkbank-weit`, `werkbank-nah`, `regal`; Motive beschreiben Werkbank, Regal und Werkzeug. Wer den Auftrag gibt, heißt „Betreiber“.
- **Keine DB-Änderung**, nichts unter `spaces/rowboat/rowboat`, keine Submodul-Zeiger.
- **Git:** Dateien einzeln stagen, nie `git add -A`, `commit -a`, `--no-verify`, `stash`, `reset`. Conventional Commits, Trailer `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`. Texte für Menschen mit echten Umlauten; Kommentare und Docstrings im Stil der Nachbardatei (in `werkzeuge/` und `skills/` mit ae/oe/ue).
- **Tests:** aus der Wurzel des Arbeitsbaums, nie mit `--env-file`:
  `<python> -m pytest <pfad> -q -p no:cacheprovider --basetemp=<temp>/ef3-pytest`, im Plan abgekürzt `PYTEST <pfad>`.
- **Platte:** Vor jedem Testlauf den freien Platz auf C: lesen (`Get-PSDrive C`). Unter 15 GB frei läuft die ganze Suite nicht, unter 5 GB gar nichts. Nach jedem Lauf den Ordner `ef3-pytest` löschen, auch nach einem roten. Die Videotests lassen je Lauf mehrere GB liegen; am 29.12. lief die Platte so durch 18 GB Zwischendateien voll.
- **Speicher:** Vor jedem Testlauf den freien Arbeitsspeicher messen. Unter 4 GB frei läuft die ganze Suite nicht, unter 6 GB kein Test mit echtem ffmpeg. Nie zwei Läufe zugleich.
- **ffmpeg in Tests:** höchstens 3 Sekunden je Clip, nacheinander, übersprungen, wo ffmpeg fehlt. Bildpaare in Tests sind erzeugte Bilder, nie Dateien von außen.
- **Sperren werden nie gelockert, um einen Test grün zu bekommen.** Das gilt für den Preis vor der Bestellung, den Filmdeckel, `--mit-kosten`, die Regel nach unklarem Ausgang und die Sichtprüfung. Ein roter Test, der nur mit einer weicheren Sperre grün würde, ist ein Befund für die Koordination.
- **Läufe von `cc87b071` bleiben lesbar.** `lauf.json`, `stand.json`, `vorgaben.json` und `medien/bestellbuch.json` eines Laufs, der mit `cc87b071` angelegt wurde, laden unverändert und bauen denselben Film. Kein neues Pflichtfeld. Das eine neue Feld `vorlage` steht nur in `lauf.json`, wenn es gesetzt ist; ein Lauf ohne `--vorlage` bleibt damit auch für den Code von `cc87b071` ladbar. Für ein Zurücknehmen gilt wie bei P28 der Übergabe von Stufe 2: Läufe mit `--vorlage` und Bücher in Version 2 liest der alte Code nicht.
- **Unverändert, wenn nichts bestellt wird:** Ein Bildplan, der heute gilt, gilt weiter und ergibt denselben Film. Der Folienfilm ändert sich nur an der einen Stelle aus Task 7 (kein zweiter bezahlter Versuch nach einem gescheiterten Auftrag). Ein Bestellbuch ohne Eintrag der neuen Art bleibt in Version 1 und byteweise, wie es heute geschrieben würde.
- **Byte-gleich bleiben:** die Golden-Dateien `video_texte_prompts_golden.json` und `steuerung_bestand_golden.json`, `LEERER_STAND`, die Schlüsselmengen von `stand.json` und `auftrag_lesen`, die Werkzeuglisten je Rolle, die Sätze von `_video_fehler`, Dateiname und Aufrufe beim Zusammenfügen.
- **Gesperrte Dateien aus Stufe 2 bleiben gesperrt:** `spaces/marketing/claw/video_slides.py`, die Vorlagen der Werkbank, `skills/stilblatt.py`, `skills/selektoren.py`, `skills/probe.py`, `skills/bildpruefung.py`, `skills/probe_inhalt.json`, `skills/huelle.py`. Stufe 3 ändert keine davon. Sie ändert auch `skills/stil.py` und `skills/schema/stil.schema.json` nicht: `bildstil` mit `dunkel` und `vorlage_pruefsumme` steht dort seit Stufe 2 vollständig. `spaces/marketing/claw/video_texte.py` und `spaces/marketing/workers/higgsfield_cli.py` bleiben ebenfalls, wie sie sind.
- `spaces/video/regie/README.md` hat genau 425 Zeilen und darf nicht wachsen (`test_regie_readme.py`, `ZEILEN_MAX`).
- **Kein Werkzeug eines Agenten bekommt einen Pfad vom Modell.** `bezug_auf_szene` ist eine Szenennummer, ein Motiv ist Text, eine Stelle im Bild nennt das Modell nie.

- Die Regie liest keinen neuen Schalter aus der Umgebung und fragt `MARKETING_BESTELLEN` nicht ab. Ob bestellt wird, sagen allein `--credits` und `--mit-kosten`.

---

## Der Geldweg heute

So sichert `cc87b071` eine Bestellung ab, und so bleibt es. Alles steht in `werkzeuge/medien.py` und hängt heute an `daten.mischung`; der Bildfilm hat noch gar keine Beschaffung.

- Credits werden nur in `_Beschaffung._bezahlen` ausgegeben. Dort: Sind die anderen Fassungen des Films nicht zählbar, wird nichts bestellt. Der Preis wird gefragt und geprüft. Die Summe aller Fassungen plus Preis darf `credits` nicht übersteigen. Der Eintrag steht im Buch, bevor das Programm des Dienstes startet.
- Endet der Aufruf unklar (`HfUnklar`), bleibt der Eintrag `bestellt` und wird später nur nachgesehen (`_nachsehen` über `nummer_suchen` und `stand`).
- `ablauf._laufen` verlangt `--mit-kosten`, sobald der Lauf bezahlen könnte, und nennt Deckel und Ausgegebenes.
- Vor der ersten Bestellung muss die Sichtprüfung laufen können (`bereit_fordern`).

---

## Review Focus

1. **Etwas wird zweimal bezahlt.** Ein Motiv, das in diesem Lauf, in einer anderen Fassung desselben Films oder in einem Buch der Version 1 schon bestellt oder bestanden ist, wird nie neu bestellt. Besonders: Das Bild, das zur Vorlage wurde, hat den Schlüssel ohne Vorlage; es darf später nicht unter dem Schlüssel mit Vorlage als fehlend gelten. Tasks 4, 7.
2. **Nach unklarem Ausgang oder gescheitertem Auftrag wird neu bestellt oder umformuliert.** Ein Eintrag im Zustand `bestellt` wird nur nachgesehen. Nach `gescheitert` gibt es für dieses Motiv in diesem Film keine Bestellung mehr, in beiden Macharten, und die Szene nimmt kein neues Textmotiv an. Tasks 7, 2.
3. **Bestellung ohne Preis, über dem Deckel oder ohne `--mit-kosten`.** Jede Bestellung im Bildfilm geht durch `_bezahlen`: Preis fragen, Summe aller Fassungen plus Preis gegen `credits`, Eintrag im Buch vor dem Aufruf. Sind die anderen Fassungen nicht zählbar, wird nichts bestellt. Ohne `--mit-kosten` hält `ablauf` an, bevor etwas läuft. Tasks 1, 7.
4. **Falsche oder fehlende Vorlage.** Bestellt wird in fester Reihenfolge, die Vorlage zuerst und allein. Ohne bestandene Vorlage wird nichts Weiteres bestellt. Eine Vorlagendatei, deren Prüfsumme nicht mehr stimmt, hält den Lauf an. Kennt das Programm des Bilddienstes den Schalter für Vorlagenbilder nicht, wird gar nicht bestellt, auch nicht „ersatzweise ohne“. Tasks 5, 7.
5. **Ein Paar, das nicht deckt, wird animiert.** `bildpaar` rechnet nur, wenn `deckung` bestanden ist und genug Stellen gefunden sind; sonst `zoom` über dem zweiten Bild, und der Bericht sagt es. Die Szene endet immer genau auf dem zweiten Bild. Tasks 8, 9, 10.
6. **Das Modell erreicht etwas, das ihm nicht zusteht.** `bezug_auf_szene` zeigt nur auf eine frühere Szene, kein Kreis; ein Textmotiv ist nur in einem Lauf mit Credits erlaubt; kein Feld des Bildplans wird als Pfad, Schalter oder Bildpunkt gelesen; der Bestelltext entsteht nur aus festen Sätzen des Programms, dem Rahmen des Skills und dem einzeiligen Motiv. Tasks 2, 4.
7. **Der Bildfilm aus dem Bestand oder der Folienfilm verhält sich anders als vorher.** Abnahme-Tests von Stufe 1 und 2 bleiben unverändert grün; das Buch eines Folienfilms bleibt Version 1. Tasks 4, 12.

---

## Festlegungen des Plans

Jede mit einem Satz Grund. Die Koordination prüft sie und legt dem Betreiber vor, was seins ist.

1. **Motiv im Bildplan ist entweder `{"bestand": "<name>"}` oder `{"text": "<englische Beschreibung>"}`** (20 bis 400 Zeichen, einzeilig). Grund: `bildplan_lesen` behält `motiv.text` schon seit Stufe 2, und die Grenzen sind die der Einschübe im Folienfilm.
2. **Ein Textmotiv gilt nur in einem Lauf mit `--credits` über 0.** Grund: Ohne Deckel gäbe es ein Motiv, das nie ein Bild bekommt.
3. **`--bestand` ist im Bildfilm nur noch Pflicht, wenn `--credits` 0 ist.** Grund: Ein Film ganz aus bestellten Bildern braucht keinen Ordner.
4. **Ohne Skill mit `bildstil` gilt der Rahmen `medien.BILD_STIL` unter dem Stilnamen `standard`.** Grund: Der Entwurf sagt, `bild_rahmen` ersetzt den Rahmen für diesen Skill; ohne Skill bleibt der heutige.
5. **Die Vorlage eines Films ist sein erstes bestandenes bestelltes Bild und bleibt es**, auch wenn die Szene später ein anderes Motiv bekommt; sie steht im Buch unter `vorlage` und gilt für alle Fassungen. Grund: Sonst würde eine einzige zurückgegebene Szene alle Schlüssel ändern und jedes Bild neu kosten.
6. **Eine feste Vorlage gibt der Betreiber mit `--vorlage <datei>` an.** Trägt der Skill `vorlage_pruefsumme`, muss die Datei genau diese Prüfsumme haben, und ohne `--vorlage` startet ein Lauf mit Credits nicht. Grund: Die Datei liegt laut Entwurf außerhalb des Skill-Ordners, und einen Pfad nennt nur der Betreiber.
7. **Buch Version 2 entsteht erst mit dem ersten Eintrag der neuen Art; gelesen werden 1 und 2.** Einträge der Version 1 bleiben, wie sie sind, und werden weiter über `gehoert_zu` gefunden. Grund: So bleibt jedes Buch eines Folienfilms für alten und neuen Code gleich.
8. **Bestellte Bilder im Bildfilm kommen nur vom Bilddienst, nie von der Bilderzeugung am PC.** Grund: Die nimmt kein Vorlagenbild, und der Entwurf nennt sie in Abschnitt 10 als ungeprüft.
9. **Kein eigener Zustand `abgelehnt` in Stufe 3.** Grund: `higgsfield_cli.stand` meldet eine Ablehnung des Dienstes und einen technischen Fehler beide als `gescheitert`; die Regie kann sie nicht unterscheiden, also gilt die strengere Regel für beide: nach `gescheitert` keine Bestellung mehr für dieses Motiv. Der Zustand samt Erstattung bleibt Stufe 4.
10. **Dieselbe Regel gilt ab jetzt auch im Folienfilm.** Heute bestellt `_bild_bezahlt` nach einem gescheiterten Auftrag einmal neu, und `_text` hängt dabei „Slightly different framing.“ an. Grund: Das ist ein umformulierter zweiter Versuch nach einer möglichen Ablehnung. Die Bilderzeugung am PC als zweiter Weg des Folienfilms bleibt.
11. **Nach einer nicht bestandenen Sichtprüfung gibt es im Bildfilm genau einen zweiten bezahlten Versuch**, mit dem Zusatz „ Second take.“ statt „ Slightly different framing.“. Grund: Der Zusatz dient nur dazu, zwei Bestellungen beim Dienst zu unterscheiden, und darf den Ausschnitt einer deckungsgleichen Abwandlung nicht ändern.
12. **Fehlt ein bestelltes Bild endgültig, baut die Szene mit einem Ersatzbild und der Bericht nennt Szene und Grund:** bei `bezug_auf_szene` das Bild der Bezugsszene, sonst die Vorlage des Films. Nur wenn die Vorlage selbst fehlt, hält der Lauf an. Grund: So entsteht ohne weitere Kosten ein Entwurf, und der Folienfilm hält bei einem fehlenden Medium auch nicht an.
13. **`bildpaar` braucht `bezug_auf_szene`:** Bild A ist das Bild der Bezugsszene, Bild B das der eigenen Szene. Ein Paar aus zwei Bildern des Bestands ist erlaubt. Grund: So kommt der Entwurf mit seinem einen Feld aus, und die Abnahme geht ohne Bestellung.
14. **Das Modell nennt nie eine Stelle im Bild.** `paar` sagt nur Form, Anzahl, Reihenfolge und ab welchem Satz; die Stellen findet das Programm aus dem Unterschied. Grund: Bildpunkte vom Modell wären geraten.
15. **Das gerechnete Paar steht nicht im Bestellbuch und läuft nicht durch `clip_maengel`.** Es ist ein Bauprodukt der Szene wie ihr Clip. Grund: Es kostet nichts, hängt von der Sprechdauer ab und wird bei jeder Fassung neu gerechnet; die Ausnahme aus dem Entwurf entfällt damit.
16. **Deckung hat zwei Maße statt einem:** Anteil des geänderten Inhalts und mittlere Abweichung außerhalb der Maske, beide nur dort, wo eines der Bilder Inhalt hat. Grund: Die mittlere Abweichung allein, wie im Entwurf, hält dunkle Bilder mit ganz anderem Inhalt für deckungsgleich (gemessen 1,7 bis 3,4 bei einer Grenze um 12).
17. **Bei einem Bild mit `bezug_auf_szene` entfällt der Vergleich mit dem Motivtext**, die Prüfung auf Schrift bleibt. Grund: Der Text beschreibt dort nur die Änderung.
18. **Die Längenregel ist Programmregel und gilt in jeder Runde:** höchstens `ceil(1,2 × Zielwörter)` Wörter je Szene. Grund: Sie ist ohne Modell prüfbar, und der Satz nennt dem Modell die genaue Zahl.
19. **Die Regel zur Wortreihe ist beides:** ein Satz in der Vorgabe und eine Programmregel für den prüfbaren Fall (der Eintrag steht wörtlich im Sprechtext, endet klein geschrieben und wird dort unmittelbar von einem groß geschriebenen Wort fortgesetzt). Grund: Grammatik prüft das Programm nicht, diesen einen Fall schon.
20. **Welche Szenen gerechnet wurden, steht in einer eigenen Datei `bildpaare.json` im Lauf.** Grund: Die Schlüsselmenge von `stand.json` bleibt, wie sie ist.

## Abweichungen vom Entwurf

- **Schwelle für dunkle Bilder:** Der Entwurf nimmt an, die Streuungsgrenze verwerfe dunkle Bilder. Gemessen an acht dunklen Bildern des Betreibers liegt die Streuung bei 39 bis 75, die Grenze bei 12. Die eigene Grenze für `dunkel: true` wird trotzdem gebaut (Startwert 4,0), sie greift aber nur bei sehr leeren Bildern.
- **Doppeltprüfung:** bestätigt. Zwischen verschiedenen Motiven desselben dunklen Stils lagen die Abstände bei 1, 3, 5, 6 und 7 (Grenze 6).
- **Deckungsprüfung:** siehe Festlegung 16.
- **`clip_maengel`:** siehe Festlegung 15.
- **„Dieselben Animationen“:** Die Paare vom 28.12. wurden von Hand gerechnet, mit von Hand gewählten Stellen, einem von Hand gesetzten Ursprung und einer von Hand gezeichneten Zone. Das Programm wählt Stellen und Ursprung selbst und kennt keine Zone. Für die Abnahme nimmt der Probe-Befehl Stellen, Ursprung und Reichweite als Angabe; verglichen werden Form, Reihenfolge, erstes und letztes Bild, nicht Bild für Bild.
- **Schalter für Vorlagenbilder:** im Repo nirgends belegt, siehe Task 5.
- **„Standbilder vor Clips“ und `clip_rahmen`:** In Stufe 3 gibt es im Bildfilm keine Clips. Die Reihenfolge der Standbilder steht in Task 7; `clip_rahmen` und `clip_nutzen_s` liest erst Stufe 4.
- **Ablehnung durch den Dienst:** Der Entwurf führt `abgelehnt` als eigenen Zustand in Stufe 4. Der Code kann ihn heute nicht erkennen, siehe Festlegung 9.

---

## Dateien

| Neu | Zweck |
| --- | --- |
| `spaces/video/regie/werkzeuge/bildmotive.py` | Stil, Motivschlüssel der neuen Art, Bestelltext |
| `spaces/video/regie/werkzeuge/bildpaar.py` | Deckung, Stellen, Einzelbilder, Clip, Probe-Befehl |
| `spaces/video/tests/test_regie_werkzeug_bildmotive.py` | |
| `spaces/video/tests/test_regie_werkzeug_bildpaar.py` | |

Geändert: `werkzeuge/lauf.py`, `ablauf.py`, `vorgaben.py`, `bestand.py`, `bildfilm.py`, `texte.py`, `server.py`, `medien.py`, `sichtpruefung.py`, `bauen.py`, `bauteile.py`, `bildbau.py`, `bericht.py`, `quellenblatt.py`, `befund.py`, `trocken.py`, `BILDFILM.md`, `README.md` (ohne neue Zeile), die Tests dazu und `regie_werkzeug_hilfe.py`.

---

### Task 1: Auftrag und Kostenwege für den Bildfilm mit Bestellung

**Files:**
- Modify: `spaces/video/regie/werkzeuge/lauf.py` (`Auftragsdaten`, `_machart_pruefen`, `Lauf.anlegen`), `ablauf.py` (`_neu`, `_laufen`, `_braucht_schalter`, Parser), `vorgaben.py` (`vorbereiten`), `bestand.py`
- Test: `test_regie_werkzeug_lauf.py`, `test_regie_werkzeug_ablauf.py`, `test_regie_werkzeug_vorgaben.py`, `test_regie_werkzeug_bestand.py`

**Interfaces:**
- Produces:
  `Auftragsdaten.vorlage: str | None = None` (absoluter Pfad einer Datei des Betreibers; nur mit `machart == "bild"` und `credits > 0`)
  `def kann_bestellen(daten: Auftragsdaten) -> bool` in `lauf.py`: `daten.credits > 0 and (daten.mischung or daten.machart == "bild")`
  `def vorlage_lesen(pfad: str) -> Bild` in `bestand.py` (Name `vorlage`; dieselben Regeln wie ein Bild des Bestands: echte Datei, keine Verknüpfung, höchstens `DATEI_MAX`, JPEG oder PNG, nahe 16:9, mindestens `BREITE_MIN`; `LaufFehler` mit einem Satz ohne Pfad)
  `vorgaben.json` im Bildfilm: `bestand` ist ohne `--bestand` die leere Liste; neuer Schlüssel `vorlage` (`{"quelle", "pruefsumme"}`) nur, wenn `--vorlage` gesetzt ist.
  Schalter `--vorlage DATEI` an `neu`.
- Regeln in `_machart_pruefen` für `bild`: `bestand is not None or credits > 0` (Satz: „Ein Bildfilm braucht --bestand oder --credits über 0.“); `mischung` bleibt aus; die allgemeine Regel wird `mischung or machart == "bild" or credits == 0`.
- `Lauf.anlegen` schreibt `vorlage` nur, wenn es nicht `None` ist.
- `vorbereiten`: Hat der Skill `bildstil.vorlage_pruefsumme` und kann der Lauf bestellen, muss `--vorlage` gesetzt sein und die Prüfsumme stimmen; sonst `LaufFehler`. Ein zweites `vorbereiten` mit geänderter Vorlagendatei ist `LaufFehler` nach dem Muster von `_bestand_vergleichen`.
- `ablauf`: `_credits_nennen`, die Kostenzeile in `_neu` und die Prüfung auf `--mit-kosten` hängen an `kann_bestellen(daten)` statt an `daten.mischung`. `_bilder_moeglich` bleibt, wie es ist, und gilt weiter nur für die Mischung.

- [ ] **Step 1: Tests schreiben.**

```python
def test_bildfilm_mit_credits_braucht_keinen_bestand():
    daten = auftrag(machart="bild", bestand=None, credits=20)
    assert kann_bestellen(daten) and daten.mischung is False

def test_bildfilm_ohne_bestand_und_ohne_credits_ist_kein_auftrag():
    with pytest.raises(LaufFehler, match="--bestand oder --credits"):
        auftrag(machart="bild", bestand=None, credits=0)

def test_lauf_json_ohne_vorlage_hat_das_feld_nicht(tmp_path, monkeypatch):
    lauf = lauf_anlegen(tmp_path, monkeypatch, machart="bild", bestand=str(bestand_ordner(tmp_path)))
    assert "vorlage" not in json.loads(lauf.pfad("lauf.json").read_text("utf-8"))
```

  (`auftrag` steht für den Helfer der Testdatei, der `Auftragsdaten` mit Musterwerten füllt.) Dazu: eine `lauf.json` in der Form von `cc87b071` (ohne `vorlage`) lädt; `--vorlage` im Folienfilm oder ohne Credits ist `LaufFehler`; `starten` eines Bildfilms mit Credits ohne `--mit-kosten` endet mit dem Satz von `_credits_nennen`, und keine Attrappe wurde gerufen; mit `--trocken` läuft er ohne den Schalter; die Kostenzeile von `neu` nennt den Deckel; ein Bildfilm mit `credits == 0` gibt genau die heutigen Zeilen aus; `vorlage_lesen` lehnt Textdatei, Hochformat, zu schmales Bild und Verknüpfung ab; Skill mit `vorlage_pruefsumme` und falsche Datei ist `LaufFehler`, der keine Prüfsumme und keinen Pfad nennt.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_lauf.py spaces/video/tests/test_regie_werkzeug_ablauf.py spaces/video/tests/test_regie_werkzeug_vorgaben.py spaces/video/tests/test_regie_werkzeug_bestand.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** `_neu` macht `--vorlage` absolut wie `--bestand`.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_vertonen.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildfilm mit Credits, Bestand wahlweise, feste Vorlage am Auftrag`

---

### Task 2: Bildplan mit Textmotiv, Bezug und Bildpaar

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bildfilm.py`, `texte.py` (`_szenen_pruefen`, `_entscheiden`, `_regeln_bildfilm`), `server.py` (Beschreibung von `bildplan`)
- Test: `test_regie_werkzeug_bildfilm.py`, `test_regie_werkzeug_texte.py`, `test_regie_werkzeug_server.py`; Helfer `szene_bild` in `regie_werkzeug_hilfe.py` bekommt `motiv_text`, `bezug`, `paar`

**Interfaces:**
- Consumes: `lauf.kann_bestellen`, `mischung.MOTIV_MIN`, `mischung.MOTIV_MAX`, `mischung._text_fehler`.
- Produces in `bildfilm.py`:
  `BEWEGUNGEN = ("zoom", "bildpaar")`, `SPAETER = {"clip": 4}`
  `PAAR_FORMEN = ("erscheinen", "ausbreiten")`, `STELLEN = (1, 6)`, `FOLGEN = ("staerke", "links", "oben")`, `RICHTUNGEN = ("links", "rechts", "oben", "unten")`, `VON = ("punkt", *RICHTUNGEN)`, `PAAR_SCHLUSS_S = 1.2`
  `def bildplan_fehler(szene: Mapping[str, Any], bestand: Sequence[Mapping[str, str]], *, bestellen: bool = False) -> list[str]`
  `def bezug_fehler(szenen: Mapping[int, Mapping[str, Any]]) -> list[str]` (über den ganzen Film)
  `def paar_zeiten(paar: Mapping[str, Any], saetze: Sequence[Any], dauer_s: float) -> tuple[float, ...]`
  Texte für das Modell: `REGEL`, `PRUEF_REGEL`, `PRUEF_BILDER_REGEL`, `SZENEN_FORM` wachsen um `bildpaar` und `bezug_auf_szene`; `REGEL_BESTELLEN` und der Formteil für `motiv.text` kommen nur dazu, wenn der Lauf bestellen kann.
- Form:

```json
{"motiv": {"text": "A tidy workbench seen from the front, a vise on the left, soft side light"},
 "bewegung": "zoom"}

{"motiv": {"text": "Add three small glowing marks on the shelf boards"}, "bezug_auf_szene": 3,
 "bewegung": "bildpaar",
 "paar": {"form": "erscheinen", "ab_satz": 0, "stellen": 3, "folge": "links"}}

{"motiv": {"bestand": "werkbank-nah"}, "bezug_auf_szene": 2, "bewegung": "bildpaar",
 "paar": {"form": "ausbreiten", "ab_satz": 1, "von": "punkt", "dann": "unten", "licht": true}}
```

  (`einblendung` wie heute.)
- Regeln, je mit eigenem Satz, der die Szene nennt:
  `motiv` hat genau einen der Schlüssel `bestand`, `text`. `text` ist einzeilig, 20 bis 400 Zeichen, und nur mit `bestellen=True` erlaubt.
  `bezug_auf_szene` ist eine ganze Zahl, kleiner als die eigene Nummer, und die Szene gibt es. Es steht nur bei einem Textmotiv oder bei `bildpaar`.
  Mit `bezug_auf_szene` und Textmotiv beschreibt der Text nur, was sich gegenüber dem Bild jener Szene ändert; das sagt die Vorgabe, prüfen kann es das Programm nicht.
  `bildpaar` verlangt `bezug_auf_szene` und `paar`; `paar` steht nur bei `bildpaar`.
  `paar.form` `erscheinen`: Schlüssel genau `form`, `ab_satz`, `stellen` (1 bis 6), `folge`. `ausbreiten`: genau `form`, `ab_satz`, `von`, `licht` (Wahrheitswert) und wahlweise `dann` (eine Richtung, nur bei `von: "punkt"`). `ab_satz` ist kleiner als die Zahl der Sätze.
  `clip` bleibt abgelehnt mit dem heutigen Satz für Stufe 4.
- `paar_zeiten`: bei `erscheinen` je Stelle eine Zeit, Stelle k beginnt mit Satz `ab_satz + k`; Stellen ohne eigenen Satz teilen sich die Zeit bis `dauer_s - PAAR_SCHLUSS_S` zu gleichen Teilen, nach dem Muster von `_tafel_beginne`. Bei `ausbreiten` eine Zeit (Satz `ab_satz`), mit `dann` zwei (Satz `ab_satz + 1`, sonst die Mitte der verbleibenden Zeit).
- `_regeln_bildfilm` bekommt den Schlüssel `bestellen` (`{"erlaubt": bool}`), und in einem Lauf ohne Bestand sagt die Vorgabe, dass jedes Motiv ein Text ist.

- [ ] **Step 1: Tests schreiben.**

```python
def test_textmotiv_gilt_nur_wenn_der_lauf_bestellen_kann():
    szene = szene_bild(2, motiv_text="A tidy workbench seen from the front, soft side light")
    assert bildfilm.bildplan_fehler(szene, BESTAND, bestellen=True) == []
    assert "bestellt" in " ".join(bildfilm.bildplan_fehler(szene, BESTAND))

def test_bezug_zeigt_nur_auf_eine_fruehere_szene():
    szenen = {1: szene_bild(1, "werkbank-weit"), 2: szene_bild(2, "werkbank-nah", bezug=2, paar=ERSCHEINEN)}
    assert "Szene 2" in bildfilm.bezug_fehler(szenen)[0]

def test_stellen_ohne_eigenen_satz_teilen_sich_den_rest():
    saetze = [Satz("Eins.", 0.0, 2.0), Satz("Zwei.", 2.0, 2.0)]
    zeiten = bildfilm.paar_zeiten({"form": "erscheinen", "ab_satz": 0, "stellen": 4, "folge": "links"}, saetze, 10.0)
    assert zeiten[:2] == (0.0, 2.0) and zeiten[1] < zeiten[2] < zeiten[3] < 10.0 - bildfilm.PAAR_SCHLUSS_S
```

  Dazu: jeder heute gültige Bildplan bleibt ohne Fehler; `bildplan_lesen` behält `paar` und wirft fremde Schlüssel darin weg; abgelehnt mit eigenem Satz: beide Motivschlüssel, mehrzeiliger Text, Text mit 19 und mit 401 Zeichen, `bezug_auf_szene` als Text, als 0, auf die eigene oder eine spätere Szene, bei Bestandsbild mit `zoom`, `bildpaar` ohne Bezug, `paar` ohne `bildpaar`, `stellen` 0 und 7, unbekannte `folge`, `dann` bei `von: "links"`, `ab_satz` jenseits der Sätze, `licht` als Zahl, ein Feld `ort` oder `punkt` in `paar` (fällt beim Lesen weg und erreicht keinen Aufruf); `clip` wie heute. Texte: `_regeln_bildfilm` eines Laufs ohne Credits enthält `REGEL_BESTELLEN` nicht; die Beschreibung im Werkzeugschema nennt `paar` und nennt `motiv.text` als „nur wenn der Lauf bestellt“.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildfilm.py spaces/video/tests/test_regie_werkzeug_texte.py spaces/video/tests/test_regie_werkzeug_server.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** `_szenen_pruefen` reicht `bestellen=kann_bestellen(lauf.daten)` durch; `_entscheiden` ruft `bezug_fehler` neben `wechsel_fehler`. Die Regel „nie zweimal hintereinander dasselbe Bild“ vergleicht bei Textmotiven den vereinheitlichten Text.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS; `git status --short` zeigt keine Golden-Datei.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildplan mit Textmotiv, Bezug auf eine Szene und Bildpaar`

---

### Task 3: Zwei Regeln für das Modell: Szenenlänge und Wortreihe

Anlass: Im ersten echten Bildfilm liefen vier von sieben Szenen länger als vorgesehen, und in einer Wortreihe stand ein Eigenschaftswort ohne sein Hauptwort.

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bildfilm.py`, `texte.py` (`_entscheiden`, `_naechstes`)
- Test: `test_regie_werkzeug_bildfilm.py`, `test_regie_werkzeug_texte.py`

**Interfaces:**
- Produces:
  `ZIEL_ANTEIL_MAX = 1.2`
  `def hoechst_woerter(ziel: int) -> int` (`min(BILD.woerter[1], math.ceil(ZIEL_ANTEIL_MAX * ziel))`)
  `def laenge_fehler(nr: int, sprechtext: str, ziel: int) -> str | None` (Wörter gezählt wie in `video_texte.video_pruefen`, also `len(sprechtext.split())`; Satz: „Szene 3 hat 61 Wörter, vorgesehen sind höchstens 52. Kürze den Sprechtext.“)
  `def reihe_fehler(nr: int, plan: Mapping[str, Any], sprechtext: str) -> list[str]`
- `reihe_fehler` meldet einen Eintrag der Wortreihe, wenn alle drei zutreffen: Er steht wörtlich im Sprechtext; sein letztes Wort beginnt mit einem Kleinbuchstaben; im Sprechtext folgt unmittelbar, ohne Satzzeichen dazwischen, ein Wort mit großem Anfangsbuchstaben. Satz: „Szene 4: In der Wortreihe steht ‚fest verschraubte‘ ohne sein Hauptwort. Nimm das Hauptwort dazu oder wähle ein anderes Wort.“
- Sätze in `REGEL` und `PRUEF_REGEL`: Jeder Eintrag einer Wortreihe ist ein Hauptwort oder ein vollständiger Begriff, der für sich allein verständlich ist; nie ein Eigenschaftswort ohne sein Hauptwort. Eine Szene hat höchstens so viele Wörter, wie die Vorgabe nennt.
- `_naechstes` sagt: „Eine Szene hat etwa {ziel}, höchstens {hoechst} Wörter.“
- Startwert und Messung: 1,2 lässt bei 150 Wörtern je Minute eine Szene höchstens ein Fünftel über ihrer vorgesehenen Dauer zu. Der Bauer misst mit `bauteile.stille_sprechen` an einem Mustertext mit `hoechst_woerter(ziel)` Wörtern in fünf Sätzen für 2 Minuten und 7 Szenen: Die gemessene Dauer liegt unter dem 1,35-Fachen von `120 / 7` Sekunden. Liegt sie darüber, meldet er das, statt den Wert still zu ändern.

- [ ] **Step 1: Tests schreiben.**

```python
def test_eine_zu_lange_szene_wird_mit_der_genauen_grenze_abgelehnt():
    satz = bildfilm.laenge_fehler(3, sprechtext(61), 43)
    assert "61" in satz and str(bildfilm.hoechst_woerter(43)) in satz and satz.startswith("Szene 3")

def test_haengendes_eigenschaftswort_in_der_wortreihe():
    plan = {"einblendung": {"art": "wortreihe", "woerter": ["fest verschraubte", "Werkbank"]}}
    text = "Die fest verschraubte Platte trägt die Werkbank."
    assert len(bildfilm.reihe_fehler(4, plan, text)) == 1

def test_eigenschaftswort_fuer_sich_bleibt_erlaubt():
    plan = {"einblendung": {"art": "wortreihe", "woerter": ["schnell", "sicher"]}}
    assert bildfilm.reihe_fehler(4, plan, "Das geht schnell, sicher und leise.") == []
```

  (Die Feldnamen der Wortreihe nimmt der Bauer aus `einblendung_texte`.) Dazu: `hoechst_woerter` nie über der harten Grenze von 80; genau an der Grenze kein Fehler; ein Eintrag, der nicht im Sprechtext steht, wird nicht gemeldet; ein Eintrag am Satzende wird nicht gemeldet; Szene ohne Wortreihe ergibt die leere Liste; die Längenregel greift in Runde 0 und in einer späteren Runde, die untere Grenze weiter nur in Runde 0; der Folienfilm kennt beide Regeln nicht.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildfilm.py spaces/video/tests/test_regie_werkzeug_texte.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Beide Regeln stehen in `bildfilm.py` und werden nur für `machart == "bild"` gerufen; `video_texte.py` bleibt unberührt.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_bildfilm_abnahme.py` (der Mustertext des Trockenlaufs muss beide Regeln bestehen). Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Szenenlänge nach oben begrenzt, Wortreihe ohne hängendes Eigenschaftswort`

---

### Task 4: Motivschlüssel der neuen Art und Bestellbuch Version 2

**Files:**
- Create: `spaces/video/regie/werkzeuge/bildmotive.py`
- Modify: `spaces/video/regie/werkzeuge/medien.py` (`BUCH_VERSION`, `_eintrag_gilt`, `_buch_lesen`, Schreiben des Buchs, `gehoert_zu`, `_eintrag_uebernehmen`, `kopieren`)
- Test: `test_regie_werkzeug_bildmotive.py`, `test_regie_werkzeug_medien.py`

**Interfaces:**
- Produces in `bildmotive.py`:
  `STIL_OHNE = "standard"`
  `VORLAGE_SATZ = "Use the reference image as the exact style and the same figure."`
  `BEZUG_SATZ = "Edit the reference image and keep everything exactly as it is: the same framing, the same subject, the same lighting. Change only this:"`
  `OHNE_SCHRIFT = "No text, no labels, no logos."`
  `ROLLEN = ("vorlage", "mit_vorlage", "bezug")`
  `@dataclass(frozen=True) class Stil: name: str; rahmen: str; verbote: tuple[str, ...]; dunkel: bool`
  `def stil_von(vorgaben: Mapping[str, Any], rahmen_ohne: str) -> Stil` (aus `vorgaben["bildstil"]`, sonst `Stil(STIL_OHNE, rahmen_ohne, (), False)`; `medien` reicht `BILD_STIL` herein, damit kein Kreis-Import entsteht)
  `def schluessel(text: str, stilname: str, vorlage: str, dauer_s: int = 0) -> str` (`sha256(json.dumps(["bild2", einheitlich(text), stilname, vorlage, dauer_s]))`, 16 Hex-Zeichen; `vorlage` ist `""` oder eine Prüfsumme mit 64 Hex-Zeichen)
  `def auftrag(text: str, stil: Stil, rolle: str) -> str`
- `auftrag` baut nur aus festen Sätzen, Rahmen, Verboten und dem Motiv:
  `vorlage`: `"{satzende(text)} {rahmen}{verbote} {OHNE_SCHRIFT}"`
  `mit_vorlage`: `"{VORLAGE_SATZ} {satzende(text)} {rahmen}{verbote} {OHNE_SCHRIFT}"`
  `bezug`: `"{BEZUG_SATZ} {satzende(text)} {OHNE_SCHRIFT}"`
  `verbote` ist leer oder `" Avoid: a; b."`. Die Reihenfolge Motiv vor Rahmen ist die von `medien._text` heute.
- Buch: `BUCH_VERSION = 2`, `BUCH_VERSIONEN = (1, 2)`. Ein Eintrag der neuen Art trägt zusätzlich `stil` (Stilname), `vorlage` (`""` oder Prüfsumme), `dauer_s` (0), `szene` (Nummer bei der Bestellung), `text` (vereinheitlichtes Motiv). Er ist am Feld `stil` zu erkennen. Auf oberster Ebene kommt `vorlage` dazu: `None` oder `{"motiv": <schluessel | None>, "datei": "medien/…", "pruefsumme": "<64 hex>", "fest": bool}`.
  `_buch_lesen` nimmt beide Versionen; ein Buch der Version 1 hat keine Einträge der neuen Art und kein `vorlage`. Geschrieben wird Version 2 genau dann, wenn ein Eintrag der neuen Art oder `vorlage` da ist, sonst Version 1 in heutiger Form.
  `def vorlage(lauf: Lauf) -> dict | None`
  `def schluessel_im_film(lauf: Lauf, text: str, stil: Stil, bezug: str | None) -> tuple[str, str]` gibt Schlüssel und Rolle. Regel: mit `bezug` (Prüfsumme des Bezugsbildes) Rolle `bezug`. Sonst zuerst `ohne = schluessel(text, stil.name, "")`: Ist das Buch ohne Vorlage oder ist `vorlage["motiv"] == ohne`, dann `(ohne, "vorlage")`. Sonst `(schluessel(text, stil.name, vorlage["pruefsumme"]), "mit_vorlage")`.
- `gehoert_zu` findet Einträge der neuen Art nur über ihren Schlüssel; Einträge der Version 1 wie heute.

- [ ] **Step 1: Tests schreiben.**

```python
def test_ein_buch_der_version_1_wird_gelesen_wie_bisher(tmp_path, monkeypatch):
    lauf = bis_bauen(lauf_anlegen(tmp_path, monkeypatch, mischung=True, credits=20))
    lauf.schreiben_json(medien.BUCH_DATEI, BUCH_V1)          # in der Form von cc87b071 im Test ausgeschrieben
    assert medien.bestellungen(lauf) == BUCH_V1["bestellungen"] and medien.ausgegeben(lauf) == 2.0

def test_das_vorlagenbild_behaelt_seinen_schluessel_wenn_es_vorlage_geworden_ist(bildlauf_mit_vorlage):
    lauf, text, stil = bildlauf_mit_vorlage
    schluessel, rolle = medien.schluessel_im_film(lauf, text, stil, None)
    assert rolle == "vorlage" and schluessel == bildmotive.schluessel(text, stil.name, "")

def test_der_bestelltext_entsteht_nur_aus_festen_teilen():
    stil = bildmotive.Stil("werkstatt-hell", "Clean product photo, soft light.", ("people", "cables"), False)
    text = bildmotive.auftrag("A tidy workbench seen from the front", stil, "mit_vorlage")
    assert text.startswith(bildmotive.VORLAGE_SATZ) and "Avoid: people; cables." in text
    assert text.endswith(bildmotive.OHNE_SCHRIFT)
```

  Dazu: ein Durchgang von `beschaffen` über ein Buch der Version 1 schreibt wieder Version 1 und verliert keinen Eintrag; Schlüssel ändert sich mit Motiv, Stilname, Vorlage und Dauer und nicht mit Groß- und Kleinschreibung oder doppelten Leerzeichen; er gleicht nie `mischung.bild_schluessel` desselben Textes; Buch mit Version 3 oder mit Eintrag der neuen Art unter Version 1 ist `LaufFehler(SATZ_BUCH)`; ein Eintrag der neuen Art ohne `szene` oder mit `vorlage` aus 10 Zeichen gilt nicht; `vorlage` auf oberster Ebene mit einer Datei außerhalb von `medien/` gilt nicht; eine Vertonung übernimmt Einträge der neuen Art und `vorlage` (`kopieren`, `_eintrag_uebernehmen`); die Summe über alle Fassungen zählt Einträge beider Arten.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildmotive.py spaces/video/tests/test_regie_werkzeug_medien.py`. Erwartet: FAIL, Modul fehlt.
- [ ] **Step 3: Umsetzen.**
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_vertonen.py spaces/video/tests/test_regie_werkzeug_mischung.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Motivschlüssel mit Stil und Vorlage, Bestellbuch Version 2`

---

### Task 5: Vorlagenbild am Bilddienst

Das Repo belegt den Schalter nicht. Von Hand lief am 28.12. `--image-references <datei>`, einmal je Vorlagenbild, beim Preis und bei der Bestellung.

**Files:**
- Modify: `spaces/video/regie/werkzeuge/medien.py` (`Quellen`, `Quellen.echt`, `_bild_argumente`-Aufrufer), `regie_werkzeug_hilfe.py` (`QuellenAttrappe`), die `Welt` in `test_regie_werkzeug_medien.py`
- Test: `test_regie_werkzeug_medien.py`

**Interfaces:**
- Produces:
  `VORLAGEN_SCHALTER = "--image-references"`
  `Quellen.bild_preis_mit: Callable[[str, Path], float]`
  `Quellen.bild_bestellen_mit: Callable[[str, Path], tuple[str | None, str | None]]`
  `Quellen.vorlagen_moeglich: Callable[[], bool]`
  `def _bild_preis_mit(prompt: str, vorlage: Path) -> float` und `def _bild_bestellen_mit(prompt: str, vorlage: Path) -> tuple[str | None, str | None]` rufen `_bild_argumente(befehl, prompt, VORLAGEN_SCHALTER, str(vorlage))`; alles andere wie `_bild_preis` und `_bild_bestellen`, auch die Regel, dass nach dem Start des Programms jeder Fehler `HfUnklar` ist.
  `def _vorlagen_moeglich() -> bool`: ruft die Hilfe des Bestellbefehls für `BILD_MODELL` und ist `True` nur, wenn der Aufruf mit 0 endet und `VORLAGEN_SCHALTER` in der Ausgabe steht. Jeder Fehler ist `False`.
  `QuellenAttrappe` bekommt `vorlagen: bool = True` und schreibt `bild_preis_mit`, `bild_bestellen_mit` samt Dateiname in `aufrufe`.
- Die vorhandenen `bild_preis` und `bild_bestellen` bleiben, wie sie sind; der Folienfilm ruft die neuen nie.

- [ ] **Step 1: Am Programm prüfen, ohne Bestellung.** Der Bauer ruft genau einen Befehl von Hand: die Hilfe des Bestellbefehls (`<programm> generate create nano_banana_2 --help`; das Programm findet `higgsfield_cli.programm()`). Kein `cost`, kein `create` ohne `--help`. Er hält in der Übergabe fest: den genauen Aufruf, ob er ohne Anmeldung und ohne Netz antwortet, den Namen des Schalters und ob er mehrfach stehen darf. Die Zeile der Hilfe mit dem Schalter kommt als Kommentar über `VORLAGEN_SCHALTER`.
  **Wenn der Schalter fehlt, anders heißt oder die Hilfe nicht ohne Netz antwortet:** `VORLAGEN_SCHALTER` bekommt den Namen aus der Hilfe, wenn er eindeutig ist. Ist er es nicht, bleibt der Startwert stehen, `_vorlagen_moeglich` gibt fest `False` zurück, alle weiteren Tasks werden mit Attrappen gebaut und getestet, und die Übergabe nennt das als ersten Punkt. Dann bestellt kein Bildfilm (Task 7), Bestand und Bildpaar gehen weiter.
- [ ] **Step 2: Tests schreiben.**

```python
def test_das_vorlagenbild_steht_als_schalter_vor_json(monkeypatch, tmp_path):
    gerufen = []
    monkeypatch.setattr(hf, "_lauf", lambda args, zeitlimit_s: gerufen.append(args) or (0, '{"credits": 2}'))
    medien._bild_preis_mit("A tidy workbench.", tmp_path / "vorlage.jpg")
    args = gerufen[0]
    assert args[args.index(medien.VORLAGEN_SCHALTER) + 1].endswith("vorlage.jpg") and args[-1] == "--json"

def test_ohne_schalter_in_der_hilfe_sind_vorlagen_nicht_moeglich(monkeypatch):
    monkeypatch.setattr(hf, "_lauf", lambda args, zeitlimit_s: (0, "--prompt  --aspect_ratio"))
    assert medien._vorlagen_moeglich() is False
```

  (Die Form der Preisantwort nimmt der Bauer aus dem vorhandenen Test zu `_bild_preis`.) Dazu: Hilfe endet mit Fehler oder wirft, ergibt `False`; `_bild_bestellen_mit` macht aus einem Fehler nach dem Start `HfUnklar`; `_bild_preis` und `_bild_bestellen` bauen genau die heutigen Argumente.
- [ ] **Step 3: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_medien.py`. Erwartet: FAIL.
- [ ] **Step 4: Umsetzen und laufen lassen.** Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Vorlagenbild bei Preis und Bestellung, vorher an der Hilfe des Programms geprüft`

---

### Task 6: Sichtprüfung für dunkle Bilder und Bezugsbilder

**Files:**
- Modify: `spaces/video/regie/werkzeuge/sichtpruefung.py` (`bild_zurichten`, `bild_maengel`)
- Test: `test_regie_werkzeug_sichtpruefung.py`

**Interfaces:**
- Produces:
  `STREUUNG_MIN_DUNKEL = 4.0`
  `def bild_zurichten(roh: bytes, ziel: Path, *, einfarbig_erlaubt: bool = False, dunkel: bool = False) -> str | None`
  `def bild_maengel(bild: Path, motiv: str | None, andere: Sequence[Path], augen: Augen) -> list[str]` (`motiv=None` lässt den Vergleich mit dem Motivtext aus; Schrift und Doppelt bleiben)
- Wer `andere` füllt, entscheidet, womit verglichen wird. Im Bildfilm sind das nur Dateien früherer Versuche mit demselben Motivschlüssel (Task 7); der Folienfilm ruft unverändert.
- Startwert und Messung: 4,0 liegt zwischen einem schwarzen Bild (0) und einem Bild mit einem einzigen kleinen hellen Fleck (im Test gemessen, erwartet um 10). Der Bauer misst beide im Test und meldet, wenn ein gemaltes Bild mit einem Fleck von 2 % der Fläche unter 4,0 liegt.

- [ ] **Step 1: Tests schreiben.**

```python
def test_ein_dunkles_bild_mit_wenig_inhalt_besteht_nur_als_dunkel(tmp_path):
    roh = gemalt(grund=(6, 6, 10), fleck=(200, 150, 90), anteil=0.02)
    assert sichtpruefung.bild_zurichten(roh, tmp_path / "a.jpg") == "Das Bild ist fast einfarbig."
    assert sichtpruefung.bild_zurichten(roh, tmp_path / "b.jpg", dunkel=True) is None

def test_ein_schwarzes_bild_faellt_auch_als_dunkel_durch(tmp_path):
    assert sichtpruefung.bild_zurichten(gemalt(grund=(0, 0, 0)), tmp_path / "c.jpg", dunkel=True) is not None
```

  (`gemalt` ist ein Helfer der Testdatei; trifft das erste Bild die heutige Grenze von 12 nicht, wählt der Bauer den Anteil so, dass die Streuung zwischen 4 und 12 liegt, und schreibt den gemessenen Wert in den Test.) Dazu: `bild_maengel` mit `motiv=None` ruft `augen.motiv` nie und prüft weiter auf Schrift; mit leerem `andere` gibt es keinen Mangel „doppelt“; jeder vorhandene Test bleibt unverändert grün.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_sichtpruefung.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.**
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Sichtprüfung mit eigener Grenze für dunkle Bilder und ohne Motivvergleich bei Bezugsbildern`

---

### Task 7: Bilder für den Bildfilm beschaffen

**Files:**
- Modify: `spaces/video/regie/werkzeuge/medien.py` (neuer Abschnitt nach `beschaffen`; `_bild_bezahlt`), `bauen.py` (`bilder_holen`), `ablauf.py` (`fahren`), `texte.py` (`_szenen_pruefen`)
- Test: `test_regie_werkzeug_medien.py`, `test_regie_werkzeug_bauen.py`, `test_regie_werkzeug_ablauf.py`, `test_regie_werkzeug_texte.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 4, 5, 6.
- Produces in `medien.py`:
  `VERSUCHE_BILDFILM = 2`, `ZWEITER_VERSUCH = " Second take."`
  `SATZ_KEIN_SCHALTER = "Der Bilddienst nimmt auf diesem Rechner kein Vorlagenbild an. Darum wird für diesen Film nichts bestellt."`
  `SATZ_VORLAGE_FEHLT = "Das erste Bild des Films, seine Vorlage, gibt es nicht: {grund} Ohne Vorlage wird kein weiteres Bild bestellt."`
  `SATZ_VORLAGE_VERAENDERT = "Das Vorlagenbild des Films ist nicht mehr die Datei, die bestellt wurde."`
  `@dataclass(frozen=True) class Szenenbild: datei: str | None; art: str; grund: str` (`art` ist `bestand`, `bestellt` oder `ersatz`; `grund` ist leer oder ein Satz)
  `def bilder_beschaffen(lauf: Lauf, q: Quellen, *, mit_kosten: bool) -> None`
  `def szenenbild(lauf: Lauf, nr: int) -> Szenenbild`
  `def gesperrte_szenen(lauf: Lauf) -> set[int]` (Szenen mit einem Eintrag der neuen Art im Zustand `bestellt` oder `gescheitert`)
  in `bauen.py`: `def bilder_holen(lauf: Lauf, t: Bauteile, *, mit_kosten: bool) -> None` (nach dem Muster von `medien_holen`: `_bauplatz`, `_nicht_angehalten`, `_medienhalt`)
- `fahren` ruft im Bildfilm nach `bestand_holen`: `bilder_holen(lauf, bauteile, mit_kosten=mit_kosten and not trockenlauf)`.
- **Reihenfolge in `bilder_beschaffen`**, nur für Szenen mit Textmotiv, deren Bau offen ist:
  1. Wie in `beschaffen`: Fassungen zählen, Einträge anderer Fassungen übernehmen, `bereit_fordern`. Kann der Lauf bezahlen und ist `q.vorlagen_moeglich()` falsch: `LaufFehler(SATZ_KEIN_SCHALTER)`, vor jeder Preisfrage.
  2. Vorlage. Steht `vorlage` im Buch, wird ihre Datei gegen `pruefsumme` geprüft (`SATZ_VORLAGE_VERAENDERT` als `LaufFehler`). Sonst: Hat der Lauf `--vorlage`, wird sie zugerichtet als `medien/vorlage.jpg` abgelegt und mit `fest: true` eingetragen. Sonst wird das Motiv ohne Bezug mit der kleinsten Szenennummer in der Rolle `vorlage` bestellt, über `bild_preis` und `bild_bestellen` ohne Vorlagenbild. Besteht es, wird es als `vorlage` eingetragen. Besteht es endgültig nicht, `LaufFehler(SATZ_VORLAGE_FEHLT)`; ist es noch offen, endet der Durchgang ohne weitere Bestellung.
  3. Alle weiteren Motive ohne Bezug in Szenenfolge, Rolle `mit_vorlage`, Vorlagenbild ist die Datei der Vorlage.
  4. Motive mit `bezug_auf_szene` in Szenenfolge, Rolle `bezug`. Vorlagenbild ist `szenenbild(lauf, k).datei`, wenn dessen `art` nicht `ersatz` ist; sonst wird nicht bestellt.
  5. Im Trockenlauf (erkannt wie in `beschaffen` am Stand) dieselbe Reihenfolge mit Musterbildern auf dem Weg `muster`, ohne Preis und ohne Bestellung; das erste Musterbild wird als Vorlage eingetragen. Das Muster eines Bezugsmotivs ist das Bezugsbild mit zwei bis drei aufgemalten hellen Scheiben an Stellen, die aus dem Schlüssel folgen, damit der Trockenlauf ein echtes Bildpaar zeigt. Ein Mustereintrag ist nie die Vorlage einer echten Bestellung: Kann der Lauf bezahlen und zeigt `vorlage` im Buch auf ein Muster, gilt die Vorlage als fehlend.
- **Vor dem Start:** `ablauf._laufen` prüft für einen Bildfilm, der bestellen kann und nicht trocken läuft, vor jeder anderen Arbeit `sichtpruefung.bereit(t.quellen.augen)` und `t.quellen.vorlagen_moeglich()`; `LaufFehler` mit dem Satz der Sichtprüfung oder mit `SATZ_KEIN_SCHALTER`. So verbraucht ein Lauf, der nicht bestellen könnte, keine Aufrufe für Texte.
- **Je Motiv**, Schlüssel und Rolle aus `schluessel_im_film`: Eintrag `bestanden` im Film: nichts tun. `bestellt`: nur `_nachsehen`. `gescheitert`: nichts tun, endgültig. Ein `durchgefallen`: ein zweiter Versuch, Bestelltext plus `ZWEITER_VERSUCH`. Zwei Versuche: endgültig. Sonst bestellen, und zwar nur über `_bezahlen` mit dem Text aus `bildmotive.auftrag`; `ZUSATZ` und `_text` werden im Bildfilm nicht verwendet. `nicht_bestellt` zählt, wie `_versuche` es im Folienfilm heute zählt; der Bauer liest das nach und schreibt den Test dazu.
- **Urteil:** `bild_zurichten(roh, ziel, dunkel=stil.dunkel)`, dann `bild_maengel(ziel, motiv, andere, augen)` mit `motiv=None` in der Rolle `bezug` und `andere` gleich den Dateien früherer Versuche mit demselben Schlüssel, gleich in welchem Zustand.
- **`szenenbild`:** Bestandsmotiv: `bestand_datei`. Textmotiv: der bestandene Eintrag zum Schlüssel aus `schluessel_im_film`. Fehlt er: Ersatz nach Festlegung 12, mit dem letzten Hinweis des Motivs als `grund`. Gibt es auch den Ersatz nicht, `datei=None`.
- **Sperre an der Szene:** `_szenen_pruefen` lehnt für eine Szene aus `gesperrte_szenen` ein Textmotiv ab, dessen vereinheitlichter Text ein anderer ist als der bestellte. Satz: „Szene 4: Für diese Szene wurde ein Bild bestellt, das es nicht oder noch nicht gibt. Lass das Motiv, wie es ist, oder nimm ein Bild aus dem Bestand.“
- **`_bild_bezahlt` (beide Macharten):** In der Bedingung, die eine neue bezahlte Bestellung verhindert, steht zusätzlich der Zustand `gescheitert`.

- [ ] **Step 1: Tests schreiben.**

```python
def test_die_vorlage_wird_zuerst_und_allein_bestellt(bildlauf_bestellt, welt):
    lauf = bildlauf_bestellt(texte={1: MOTIV_A, 2: MOTIV_B, 3: MOTIV_C})
    welt.bild_bleibt_offen(1)                                # der Dienst antwortet auf das erste Bild noch nicht
    medien.bilder_beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.bezahltes() == ["bild_preis", "bild_bestellen"] and medien.vorlage(lauf) is None

def test_jede_bestellung_steht_vor_dem_aufruf_im_buch(bildlauf_bestellt, welt):
    lauf = bildlauf_bestellt(texte={1: MOTIV_A, 2: MOTIV_B})
    welt.beim_bestellen(lambda: [e["zustand"] for e in medien.bestellungen(lauf)][-1] == medien.BESTELLT)
    medien.bilder_beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.geprueft == 2 and welt.aufrufe.count("bild_bestellen_mit") == 1

def test_nach_gescheitert_gibt_es_keine_zweite_bestellung_und_keinen_anderen_text(bildlauf_bestellt, welt):
    lauf = bildlauf_bestellt(texte={1: MOTIV_A, 2: MOTIV_B})
    welt.scheitert(2)
    for _ in range(3):
        medien.bilder_beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe.count("bild_bestellen_mit") == 1
    assert medien.szenenbild(lauf, 2).art == "ersatz" and 2 in medien.gesperrte_szenen(lauf)

def test_ein_unklarer_ausgang_wird_nur_nachgesehen(bildlauf_bestellt, welt):
    lauf = bildlauf_bestellt(texte={1: MOTIV_A, 2: MOTIV_B})
    welt.unklar(2)
    for _ in range(3):
        medien.bilder_beschaffen(lauf, welt.quellen(), mit_kosten=True)
    assert welt.aufrufe.count("bild_bestellen_mit") == 1 and "nummer_suchen" in welt.aufrufe
```

  (`bildlauf_bestellt` legt einen Bildfilm mit Credits bis zum Bauen an; `welt` ist die vorhandene Störungs-Attrappe der Testdatei, um die genannten Fälle erweitert.) Dazu, je ein Test:
  ein zweiter Durchgang nach einem ganz bestandenen bestellt und fragt nichts;
  eine Vertonung desselben Films bestellt nichts und zeigt dieselben Bilder;
  ändert die Regie das Motiv von Szene 1, bleibt die Vorlage die alte, und nur Szene 1 wird bestellt;
  reicht der Rest des Deckels nicht, wird nicht bestellt, die Szene bekommt Ersatz, der Hinweis ist `SATZ_REST`;
  sind die anderen Fassungen nicht zählbar, wird nichts bestellt (`SATZ_GESPERRT`);
  ohne `mit_kosten` wird nichts gefragt und nichts bestellt;
  `vorlagen_moeglich` falsch: `starten` endet mit `SATZ_KEIN_SCHALTER`, bevor eine Rolle gerufen wurde, und `bilder_beschaffen` wirft denselben Satz ohne eine einzige Preisfrage;
  nach einem Trockenlauf bestellt ein echter Durchgang seine Vorlage neu, statt das Muster als Vorlagenbild zu schicken;
  die Vorlage scheitert: `LaufFehler(SATZ_VORLAGE_FEHLT)`, `bilder_holen` hält mit Grund `medien`, es gab genau eine Bestellung;
  veränderte Vorlagendatei: `LaufFehler(SATZ_VORLAGE_VERAENDERT)`, keine Bestellung;
  `--vorlage`: das erste Motiv wird schon mit Vorlagenbild bestellt, die Rolle ist `mit_vorlage`;
  Bezug auf ein Bestandsbild: das Vorlagenbild der Bestellung ist dessen Datei im Lauf;
  Bezug auf eine Szene mit Ersatz: keine Bestellung;
  durchgefallen: genau eine zweite Bestellung, deren Text auf `ZWEITER_VERSUCH` endet und sonst gleich ist; nach dem zweiten Durchfallen keine dritte;
  das zweite Bild wird nur mit dem ersten Versuch desselben Schlüssels auf „doppelt“ verglichen, nie mit Bildern anderer Motive;
  im Stil mit `dunkel` geht `dunkel=True` an `bild_zurichten`;
  kein Aufruf von `lokal_bild` oder `lokal_laeuft` im Bildfilm;
  Trockenlauf: Musterbilder, kein Preis, keine Bestellung, das Muster eines Bezugsmotivs unterscheidet sich vom Bezugsbild nur an wenigen Stellen;
  Textmotiv mit neuem Text in einer gesperrten Szene wird abgelehnt, derselbe Text und ein Bestandsbild werden angenommen;
  Folienfilm: nach `gescheitert` keine zweite bezahlte Bestellung, der Weg über die Bilderzeugung am PC bleibt; nach `durchgefallen` wie heute.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_medien.py spaces/video/tests/test_regie_werkzeug_bauen.py spaces/video/tests/test_regie_werkzeug_ablauf.py spaces/video/tests/test_regie_werkzeug_texte.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Der Bildfilm bekommt eigene Motive (`_Motiv` mit einem Einschub der Form `{"art": "bild", "motiv": text}` und dem neuen Schlüssel) und treibt dieselbe `_Beschaffung`; es entsteht kein zweiter Weg, auf dem `bild_bestellen` oder `bild_bestellen_mit` gerufen wird. Ein vorhandener Test des Folienfilms, der nach `gescheitert` eine zweite bezahlte Bestellung erwartet, wird auf die neue Regel umgeschrieben und im Commit-Text genannt.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_werkzeug_vertonen.py spaces/video/tests/test_regie_werkzeug_mischung.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): bestellte Bilder im Bildfilm, Vorlage zuerst, nach gescheitertem Auftrag keine neue Bestellung`

---

### Task 8: Bildpaar: Unterschied, Deckung, Stellen

Reine Rechnung auf Feldern, ohne ffmpeg. Alle Größen gelten für 1920×1080.

**Files:**
- Create: `spaces/video/regie/werkzeuge/bildpaar.py`
- Test: `spaces/video/tests/test_regie_werkzeug_bildpaar.py`

**Interfaces:**
- Produces:
  `MASKE_AB, MASKE_BREITE, MASKE_WEICH, MASKE_FAKTOR, MASKE_SCHWELLE = 30.0, 40.0, 7, 3.0, 0.5`
  `INHALT_AB = 24.0`
  `DECKUNG_INHALT_MAX, DECKUNG_AUSSEN_MAX = 0.25, 12.0`
  `AENDERUNG_MIN = 0.002`
  `FLECK_FELD, FLECK_MIN, FLECK_SPERRE, FLECKEN_MAX = 8, 40.0, 10, 6`
  `@dataclass(frozen=True) class Deckung: maske_anteil: float; inhalt_anteil: float; aussen: float; deckt: bool`
  `def laden(pfad: Path) -> np.ndarray` (float32, Form `(1080, 1920, 3)`, Werte 0 bis 255; `LaufFehler`, wenn die Datei eine andere Größe hat)
  `def unterschied(a: np.ndarray, b: np.ndarray) -> np.ndarray` (größter Kanal von `|b - a|`)
  `def maske(d: np.ndarray) -> np.ndarray` (weich, 0 bis 1: `clip((d - MASKE_AB) / MASKE_BREITE, 0, 1)`, mit Radius `MASKE_WEICH` weichgezeichnet, mal `MASKE_FAKTOR`, auf 0 bis 1 begrenzt)
  `def deckung(a: np.ndarray, b: np.ndarray) -> Deckung`
  `def flecken(a: np.ndarray, b: np.ndarray, hoechstens: int = FLECKEN_MAX) -> list[tuple[int, int]]` (Bildpunkte `(x, y)`, stärkste zuerst)
  `def ordnen(orte: Sequence[tuple[int, int]], folge: str) -> list[tuple[int, int]]` (`staerke` lässt die Reihenfolge, `links` ordnet nach x, `oben` nach y)
- `deckung`: Inhalt ist, wo der größte Kanal von A oder B mindestens `INHALT_AB` ist. `maske_anteil` ist der Anteil der Punkte mit Maske über `MASKE_SCHWELLE` am ganzen Bild, `inhalt_anteil` derselbe Anteil am Inhalt, `aussen` der Mittelwert von `unterschied` über den Inhalt außerhalb der Maske. `deckt` ist wahr, wenn `maske_anteil >= AENDERUNG_MIN`, `inhalt_anteil <= DECKUNG_INHALT_MAX` und `aussen <= DECKUNG_AUSSEN_MAX`. Ohne Inhalt ist `deckt` falsch.
- `flecken`: `unterschied` in Feldern von `FLECK_FELD` Punkten gemittelt; wiederholt das stärkste Feld nehmen, solange es mindestens `FLECK_MIN` hat, und alle Felder im Abstand bis `FLECK_SPERRE` sperren; der Ort ist die Feldmitte.
- Startwerte und Messung: Mit genau diesen Definitionen ergaben zwei deckungsgleiche Bildpaare des Betreibers `inhalt_anteil` 0,07 und 0,21 und `aussen` 6,5 und 10,4; fünf nicht deckungsgleiche Paare im selben Stil lagen bei 0,30 bis 0,94 oder bei `aussen` über 13. Der Abstand des zweiten Paars zur Grenze ist klein. Der Bauer ändert die Werte nicht; er misst an den erzeugten Paaren der Tests und meldet die Zahlen in der Übergabe. Bekannte Grenze: Eine Verschiebung um wenige Punkte erkennt die Regel bei Bildern mit wenig Inhalt nicht (gemessen bis 8 Punkte).

- [ ] **Step 1: Tests schreiben.**

```python
def test_ein_paar_mit_wenigen_neuen_flecken_deckt():
    a = grundbild(saat=1)
    b = mit_scheiben(a, [(400, 300), (1200, 700), (1500, 250)], radius=40)
    urteil = bildpaar.deckung(a, b)
    assert urteil.deckt and urteil.inhalt_anteil < 0.15 and urteil.aussen < 3.0

def test_zwei_verschiedene_bilder_decken_nicht():
    assert not bildpaar.deckung(grundbild(saat=1), grundbild(saat=2)).deckt

def test_die_staerksten_stellen_werden_gefunden_und_geordnet():
    orte = [(400, 300), (1200, 700), (1500, 250)]
    gefunden = bildpaar.flecken(grundbild(saat=1), mit_scheiben(grundbild(saat=1), orte, radius=40))
    assert len(gefunden) == 3
    for (x, y), (gx, gy) in zip(sorted(orte), bildpaar.ordnen(gefunden, "links")):
        assert abs(x - gx) <= 8 and abs(y - gy) <= 8
```

  (`grundbild` malt dunklen Grund mit einigen weichen, mittelhellen Formen aus der Saat; `mit_scheiben` legt helle weiche Scheiben darauf. Beide stehen in der Testdatei.) Dazu: gleiches Bild zweimal deckt nicht (`maske_anteil` unter `AENDERUNG_MIN`) und hat keine Stellen; ein inhaltsreiches Bild gegen sich selbst um 16 Punkte verschoben deckt nicht; zwei schwarze Bilder decken nicht; zwei Scheiben näher als die Sperre ergeben eine Stelle; `hoechstens=2` gibt die zwei stärksten; `laden` lehnt 1280×720 ab; die gemessenen Zahlen der drei Paare stehen als Kommentar im Test.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildpaar.py`. Erwartet: FAIL, Modul fehlt.
- [ ] **Step 3: Umsetzen.** Weichzeichnen mit Pillow (`ImageFilter.GaussianBlur`) auf dem einkanaligen Feld; kein neues Paket.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildpaar, Deckung und Stellen aus dem Unterschied zweier Bilder`

---

### Task 9: Bildpaar: Formen rechnen und Probe-Befehl

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bildpaar.py`
- Test: `spaces/video/tests/test_regie_werkzeug_bildpaar.py`

**Interfaces:**
- Consumes: Task 8, `bildbau.FPS`, `bildbau.ZOOM_ENDE`, `bildbau.BREITE`, `bildbau.HOEHE`.
- Startwerte: Radien und Zeiten sind die des von Hand gerechneten Verfahrens, von dessen Bildbreite auf 1920 Punkte umgerechnet (Faktor 0,70). Der Bauer ändert sie nicht; ob sie gefallen, sagt die Abnahme von Hand.
- Produces:
  `FLECK_RADIUS, FLECK_RAND, FLECK_EIN_S = 56, 32, 0.9`
  `GLUT_WEICH, GLUT_ANTEIL, GLUT_S = 28, 0.55, 2.2`
  `AUSBREITEN_RAND, RING_BREITE, RING_ANTEIL, FRONT_RAND = 63, 31, 0.6, 112`
  `REICHWEITE, AUSBREITEN_HOECHSTENS_S, PULS_S = 0.36, 6.5, 0.8`
  `SCHLUSS_S, SCHLUSS_EIN_S = bildfilm.PAAR_SCHLUSS_S, 0.8` (ein Wert an einer Stelle: die Zeiten aus `paar_zeiten` und der Schluss der Rechnung müssen zusammenpassen)
  `@dataclass(frozen=True) class Paarplan: form: str; zeiten: tuple[float, ...]; orte: tuple[tuple[int, int], ...]; von: str = "punkt"; dann: str | None = None; licht: bool = False; reichweite: float | None = None`
  `def planen(a: np.ndarray, b: np.ndarray, paar: Mapping[str, Any], zeiten: Sequence[float]) -> Paarplan | str` (ein Text ist der Grund für den Rückfall, ein ganzer Satz)
  `def einzelbild(a: np.ndarray, b: np.ndarray, plan: Paarplan, t: float, dauer_s: float) -> np.ndarray` (uint8, ohne Zoom)
  `def rechnen(a: Path, b: Path, plan: Paarplan, dauer_s: float, ziel: Path, *, ffmpeg: Callable[[list[str], bytes | Iterable[bytes]], None]) -> None` (stummes MP4, `bildbau.FPS`, mit gemeinsamem Zoom)
  `def main(argv: Sequence[str] | None = None) -> int` und `python -m spaces.video.regie.werkzeuge.bildpaar`
- `glatt(x) = x² (3 − 2x)` auf 0 bis 1 begrenzt.
- **`planen`:** nicht `deckung(a, b).deckt`: „Die beiden Bilder decken sich nicht.“ `erscheinen`: weniger Stellen gefunden als `paar["stellen"]`: „Im Unterschied der Bilder sind nur {n} Stellen zu finden.“; sonst die stärksten `stellen` Orte, nach `folge` geordnet. `ausbreiten` mit `von: "punkt"`: Ursprung ist die stärkste Stelle; gibt es keine, Rückfall. `reichweite` ist `REICHWEITE`, wenn `dann` gesetzt ist, sonst `None` (bis zum fernsten Punkt der Maske).
- **`einzelbild`, `erscheinen`:** je Stelle k mit Beginn `t_k`: Maske `m_k = glatt((FLECK_RADIUS + FLECK_RAND/2 − abstand) / FLECK_RAND)`, Fortschritt `e_k = glatt((t − t_k) / FLECK_EIN_S)`. Deckkraft von B ist das Maximum der `m_k · e_k`. Dazu je Stelle ein Leuchten: die mittlere Farbe von B in der Stelle, weichgezeichnet mit `GLUT_WEICH`, mit Stärke `GLUT_ANTEIL · e_k · max(0, 1 − (t − t_k) / GLUT_S)` aufaddiert.
- **`ausbreiten`:** `bahn = maske(unterschied(a, b))`. Mit `licht` zuerst ein Puls am Ursprung über `PULS_S` (Leuchten wie oben). Vom Punkt: Radius `R(t)` wächst ab der ersten Zeit gleichmäßig bis zur Reichweite, höchstens über `AUSBREITEN_HOECHSTENS_S` und nie über den Beginn des zweiten Durchgangs hinaus; Deckkraft `glatt((R − r) / AUSBREITEN_RAND) · bahn`; mit `licht` ein heller Ring `exp(−((r − R) / RING_BREITE)²) · bahn · RING_ANTEIL`. Aus einer Richtung (als `von` oder als `dann` ab der zweiten Zeit): Eine Front läuft von dieser Seite über das ganze Bild bis `dauer_s − SCHLUSS_S`; Deckkraft `glatt((front − ort) / FRONT_RAND)`, im zweiten Durchgang für alles, was noch fehlt.
- **Schluss, beide Formen:** Ab `dauer_s − SCHLUSS_S` geht jeder verbleibende Unterschied über `SCHLUSS_EIN_S` in B über. Das letzte Bild ist genau B, das Bild bei `t = 0` genau A.
- **`rechnen`:** je Einzelbild `einzelbild`, dann der gemeinsame Zoom von 1,0 bis `bildbau.ZOOM_ENDE` um die Bildmitte mit `Image.resize(..., box=...)` (Bruchteile von Punkten, darum ohne Ruckeln), roh an ffmpeg (`-f rawvideo -pix_fmt rgb24`), Ausgabe mit denselben Schaltern wie `bildbau._AUSGABE`. Es liegt nie mehr als ein Einzelbild im Speicher.
- **Probe-Befehl** für die Abnahme von Hand: `bildpaar A B ZIEL --form erscheinen|ausbreiten --zeiten 1.5,3,4.5 --dauer 8 [--stellen 4] [--folge links] [--orte 400,300;1200,700] [--von punkt|links|rechts|oben|unten] [--dann unten] [--ursprung 960,500] [--reichweite 0.36] [--licht]`. Er richtet beide Bilder mit `bild_zurichten(..., einfarbig_erlaubt=True)` zu, gibt die Maße von `deckung` und die gefundenen Stellen aus und schreibt den Clip. `--orte`, `--ursprung` und `--reichweite` ersetzen die eigene Wahl. Decken die Bilder nicht, schreibt er nichts und endet mit 1. Den Befehl ruft nur ein Mensch; kein Werkzeug eines Agenten erreicht ihn.

- [ ] **Step 1: Tests schreiben.**

```python
def test_das_erste_bild_ist_a_und_das_letzte_ist_b():
    a, b, plan = paar_mit_plan(stellen=3, zeiten=(0.5, 1.0, 1.5))
    assert np.array_equal(bildpaar.einzelbild(a, b, plan, 0.0, 4.0), a.astype(np.uint8))
    assert np.array_equal(bildpaar.einzelbild(a, b, plan, 4.0, 4.0), b.astype(np.uint8))

def test_eine_stelle_erscheint_erst_zu_ihrer_zeit():
    a, b, plan = paar_mit_plan(stellen=2, zeiten=(0.5, 2.0))
    (x1, y1), (x2, y2) = plan.orte
    frueh = bildpaar.einzelbild(a, b, plan, 1.6, 6.0)
    assert abs(int(frueh[y1, x1, 0]) - int(b[y1, x1, 0])) <= 2          # erste Stelle steht
    assert abs(int(frueh[y2, x2, 0]) - int(a[y2, x2, 0])) <= 2          # zweite noch nicht

def test_zu_wenige_stellen_sind_ein_grund_fuer_den_rueckfall():
    a = grundbild(saat=1)
    grund = bildpaar.planen(a, mit_scheiben(a, [(400, 300)], radius=40), ERSCHEINEN_3, (0.5, 1.0, 1.5))
    assert isinstance(grund, str) and "1" in grund
```

  Dazu: nicht deckendes Paar ergibt einen Satz; `ausbreiten` vom Punkt: ein Ort nahe am Ursprung zeigt B früher als ein ferner; aus `links`: ein Ort links früher als einer rechts; mit `dann`: außerhalb der Reichweite bleibt A bis zur zweiten Zeit; ohne `licht` ist kein Punkt heller als das Maximum von A und B; außerhalb der Maske gleicht jedes Einzelbild A (bis auf 2 Stufen). Mit ffmpeg (übersprungen ohne), ein Clip von 2 Sekunden: Größe 1920×1080, Dauer 2 s (± 0,1), das erste Einzelbild gleicht A im Mittel auf 3 Stufen. Probe-Befehl: mit zwei erzeugten Dateien endet er mit 0, nennt drei Stellen und die Maße; mit zwei verschiedenen Bildern endet er mit 1 und schreibt keine Datei.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildpaar.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Felder, die über die ganze Szene gleich bleiben (Abstände, Masken, Leuchtbilder), werden einmal je Plan gerechnet, nicht je Einzelbild.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS. Der Bauer misst dabei die Rechenzeit je Sekunde Film und den höchsten Speicher des Tests mit dem 2-Sekunden-Clip und nennt beide in der Übergabe.
- [ ] **Step 5: Commit.** `feat(video-regie): Bildpaar rechnet erscheinen und ausbreiten, Probe-Befehl für zwei Bilder`

---

### Task 10: Szenenbau mit bestelltem Bild und Bildpaar

**Files:**
- Modify: `spaces/video/regie/werkzeuge/bildbau.py`, `bauteile.py`, `bauen.py` (`_bildplan_pruefen`, `_bildname`, `_bild_bauen`, `bestand_holen`), `regie_werkzeug_hilfe.py` (`BauteileAttrappe`)
- Test: `test_regie_werkzeug_bildbau.py`, `test_regie_werkzeug_bauen.py`

**Interfaces:**
- Consumes: `medien.szenenbild`, `bildfilm.paar_zeiten`, `bildpaar.planen`, `bildpaar.rechnen`, `bildpaar.deckung`.
- Produces:
  `def paarszene_argumente(clip: Path, ebenen: Sequence[Ebene], ton: Path, dauer_s: float, ziel: Path) -> list[str]` in `bildbau.py` (wie `szene_argumente`, aber mit dem gerechneten Clip als Bild und ohne `zoompan`; Einblendungen, Blenden, Ton und Ausgabe gleich)
  `Bauteile.paarclip: Callable[[Path, Path, Paarplan, float, Path], None]`
  `Bauteile.paarszene: Callable[[Path, Sequence[Ebene], Path, float, Path], None]`
  `PAARE_DATEI = "bildpaare.json"` in `bauen.py`: `{"<nr>": {"form": "erscheinen", "gerechnet": true, "rueckfall": "", "deckung": {"inhalt_anteil": 0.07, "aussen": 6.5}}}`
  `SATZ_SZENENBILD_FEHLT = "Für Szene {nr} gibt es kein Bild."`
- `_bild_bauen`: Das Bild der Szene kommt aus `medien.szenenbild(lauf, nr)`; `datei is None` hält mit Grund `medien` und `SATZ_SZENENBILD_FEHLT`. Bei `bewegung == "bildpaar"`: A ist das Szenenbild der Bezugsszene, B das eigene. Ist eines von beiden Ersatz oder sind A und B dieselbe Datei: Rückfall. Sonst `planen`; ein Text ist der Rückfall. Sonst `t.paarclip(a, b, plan, dauer_s, bau / "paar.mp4")` und `t.paarszene(...)`. Beim Rückfall baut die Szene wie heute mit `t.bildszene` über B. In beiden Fällen schreibt sie ihren Eintrag in `bildpaare.json`. Die Ebenen der Einblendung liegen über B.
- Vor `paarclip` gilt die Speicherprüfung von `_bauplatz`; reicht der Speicher nicht, hält der Lauf wie heute, er fällt nicht still auf `zoom` zurück.
- `bestand_holen` trägt nur Szenen mit Bestandsmotiv ein; ein Lauf ohne Bestand trägt nichts ein.

- [ ] **Step 1: Tests schreiben.**

```python
def test_ein_deckendes_paar_wird_gerechnet_und_als_paarszene_gebaut(paarlauf, teile):
    lauf = paarlauf(deckend=True)                            # Szene 3 mit bildpaar und bezug_auf_szene 2
    bauen.szene_bauen(lauf, 3, teile.bauteile())
    assert len(teile.von("paarclip")) == len(teile.von("paarszene")) == 1 and teile.von("bildszene") == []
    assert lauf.lesen_json(bauen.PAARE_DATEI)["3"]["gerechnet"] is True

def test_ein_paar_das_nicht_deckt_baut_mit_zoom_ueber_dem_zweiten_bild(paarlauf, teile):
    lauf = paarlauf(deckend=False)
    bauen.szene_bauen(lauf, 3, teile.bauteile())
    assert teile.von("paarclip") == [] and len(teile.von("bildszene")) == 1
    eintrag = lauf.lesen_json(bauen.PAARE_DATEI)["3"]
    assert eintrag["gerechnet"] is False and eintrag["rueckfall"].endswith(".")
```

  (`paarlauf` legt einen Bildfilm an, dessen Bestand zwei erzeugte Bilder enthält, deckend oder nicht; `szene_bauen` steht für den vorhandenen Einstieg, den die Nachbartests benutzen.) Dazu: `paarszene_argumente` enthält kein `zoompan`, dieselben Blenden und dieselbe Ausgabe wie `szene_argumente` und den Clip als erste Eingabe; die Zeiten an `planen` sind die von `paar_zeiten` aus den Sätzen des gesprochenen Tons; eine Szene mit Ersatzbild als A oder B fällt zurück und nennt den Grund; eine Szene mit bestelltem Bild und `zoom` baut mit der Datei aus dem Buch; eine Szene ohne jedes Bild hält mit `medien`; ein Bildfilm aus dem Bestand ohne Bildpaar schreibt `bildpaare.json` nicht und ruft genau die heutigen Bauteile; eine Vertonung rechnet das Paar mit den neuen Zeiten neu. Mit ffmpeg (übersprungen ohne): eine Paarszene von 3 Sekunden aus zwei erzeugten Bildern mit einer Wortreihe, Ergebnis 1920×1080, Dauer 3 s (± 0,2), mit Tonspur.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_bildbau.py spaces/video/tests/test_regie_werkzeug_bauen.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.** Die echten Bauteile rufen `bildpaar.rechnen` und `_ffmpeg` mit `paarszene_argumente`; die Attrappen schreiben wie bei `bildszene` nur auf, womit sie gerufen wurden.
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl, dazu `PYTEST spaces/video/tests/test_regie_bildfilm_abnahme.py`. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Szenenbau mit bestelltem Bild und gerechnetem Bildpaar, Rückfall auf zoom`

---

### Task 11: Wer den Bildplan liest: Prüfer, Bericht, Quellenblatt, Trockenlauf

Heute lesen fünf Stellen `plan["motiv"]["bestand"]` direkt: `texte.py` (`_szene_zeigen`), `befund.py`, `quellenblatt.py`, `bericht.py`, `trocken.py`.

**Files:**
- Modify: `spaces/video/regie/werkzeuge/texte.py`, `befund.py`, `quellenblatt.py`, `bericht.py`, `trocken.py`, `bildfilm.py`
- Test: `test_regie_werkzeug_texte.py`, `test_regie_werkzeug_befund.py`, `test_regie_werkzeug_quellenblatt.py`, `test_regie_bildfilm_abnahme.py`

**Interfaces:**
- Produces:
  `def motiv_zeigen(plan: Mapping[str, Any], bestand: Sequence[Mapping[str, str]]) -> str` in `bildfilm.py`: für ein Bestandsbild wie heute `<name>: <zeigt>`, für ein Textmotiv `bestellt: <text>`, mit Bezug der Zusatz `, wie Szene <k>, nur geändert`. Alle fünf Stellen benutzen diese eine Funktion.
  Prüfer: sieht weiter keine Bilder; `PRUEF_BILDER_REGEL` sagt, dass ein bestelltes Bild noch niemand gesehen hat und nur sein Motivtext zu beurteilen ist, und dass ein Motivtext nichts behaupten darf, was die Quellen nicht tragen.
  Bericht: ohne Bestellung und ohne Bildpaar genau der heutige Satz. Sonst: „Machart: Bildfilm. <n> Bilder aus dem Bestand, <m> bestellt für <x> Credits.“, dazu je nach Fall „<p> Bildpaare gerechnet.“, je Rückfall „Szene <nr>: Bildpaar nicht gerechnet. <grund>“ und je Ersatz „Szene <nr>: Ersatzbild. <grund>“.
  Quellenblatt: je Szene mit bestelltem Bild die Zeile „Bestelltes Bild“ mit dem Motivtext und dem Zusatz „vom Bilddienst erzeugt, bitte fachlich ansehen“; bei Ersatz „Ersatzbild“ mit dem Grund.
  Trockenlauf: Kann der Lauf nicht bestellen, bleibt alles wie heute. Kann er es: Szene 1 und 3 Textmotiv, Szene 4 Textmotiv mit `bezug_auf_szene: 3` und `bildpaar` (`erscheinen`, 2 Stellen), die übrigen aus dem Bestand, wenn es einen gibt, sonst Textmotiv; Mustermotive beschreiben eine Werkbank.

- [ ] **Step 1: Tests schreiben.**

```python
def test_bericht_ohne_bestellung_sagt_den_heutigen_satz(bildfilm_fertig):
    assert "Bilder aus dem Bestand, nichts bestellt." in bericht_text(bildfilm_fertig())

def test_bericht_nennt_bestellte_bilder_rueckfall_und_ersatz(bildfilm_fertig):
    text = bericht_text(bildfilm_fertig(bestellt=3, rueckfall={4: "Die beiden Bilder decken sich nicht."}, ersatz={5}))
    assert "3 bestellt für 6 Credits" in text and "Szene 4: Bildpaar nicht gerechnet." in text
    assert "Szene 5: Ersatzbild." in text
```

  Dazu: `motiv_zeigen` für alle drei Formen; kein Leser wirft bei einem Textmotiv; das Quellenblatt eines Films mit bestelltem Bild trägt den Zusatz zum fachlichen Ansehen; der Befund zeigt dem Prüfer den Motivtext und keine Datei; der Trockenlauf eines Laufs mit Credits ruft `paarclip` genau einmal, bestellt nichts und fragt keinen Preis; der Trockenlauf ohne Credits gibt genau die heutigen Szenen.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_werkzeug_texte.py spaces/video/tests/test_regie_werkzeug_befund.py spaces/video/tests/test_regie_werkzeug_quellenblatt.py spaces/video/tests/test_regie_bildfilm_abnahme.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.**
- [ ] **Step 4: Laufen lassen.** Gleicher Befehl. Erwartet: PASS.
- [ ] **Step 5: Commit.** `feat(video-regie): Prüfer, Bericht, Quellenblatt und Trockenlauf kennen bestellte Bilder und Bildpaare`

---

### Task 12: Abnahme und Anleitung

**Files:**
- Modify: `spaces/video/tests/test_regie_bildfilm_abnahme.py`, `spaces/video/regie/BILDFILM.md`, `spaces/video/regie/README.md`
- Test: dieselbe Datei, `test_regie_readme.py`

**Interfaces:**
- Consumes: alles aus Task 1 bis 11.
- Produces:
  `BILDFILM.md`: Motiv aus dem Bestand oder als Text; was eine Vorlage ist und wie `--vorlage` geht; `bezug_auf_szene`; `bildpaar` mit beiden Formen und dem Rückfall; was ein Lauf kosten kann und was ihn begrenzt (`--credits`, `--mit-kosten`, Preis vor jeder Bestellung, nie eine zweite Bestellung nach unklarem Ausgang oder gescheitertem Auftrag); der Probe-Befehl für zwei eigene Bilder; was erst Stufe 4 bringt. Beispiele nur mit `firma-a` und den Musternamen.
  `README.md`: der neue Schalter in einer vorhandenen Befehlszeile, an anderer Stelle so viele Zeilen sparen; höchstens 425.

- [ ] **Step 1: Tests schreiben.**

```python
def test_bildfilm_mit_bestellten_bildern_und_bildpaar_ohne_modell(eingetragen, teile, tmp_path, capsys):
    lauf = angelegt(eingetragen, QUELLE_1, schalter=("--machart", "bild", "--credits", "30", "--minuten", "2"))
    assert befehl(teile, "starten", lauf.kennung, "--trocken") == 0, capsys.readouterr().out
    assert lauf.schritt() == FERTIG and teile.quellen_attrappe.bezahltes() == []
    assert {e["weg"] for e in medien.bestellungen(lauf)} == {"muster"}
    assert len(teile.von("paarclip")) == 1 and "Bestelltes Bild" in blatt(lauf)

def test_echter_weg_mit_attrappen_bezahlt_jedes_bild_einmal(eingetragen, teile, tmp_path, capsys):
    lauf = bildfilm_bis_bauen(eingetragen, textmotive=4, credits=30)
    assert befehl(teile, "fortsetzen", lauf.kennung, "--mit-kosten") == 0, capsys.readouterr().out
    assert medien.ausgegeben(lauf) == 8.0 and teile.quellen_attrappe.aufrufe.count("bild_bestellen") == 1
    assert teile.quellen_attrappe.aufrufe.count("bild_bestellen_mit") == 3
    assert befehl(teile, "fortsetzen", lauf.kennung, "--mit-kosten") == 0 and medien.ausgegeben(lauf) == 8.0
```

  (Wie die Fixture die Attrappe der Quellen zeigt, nimmt der Bauer aus den vorhandenen Abnahme-Tests; `bildfilm_bis_bauen` ist ein neuer Helfer, der Konzept und Szenen mit Textmotiven über die Attrappen der Rollen einreicht.) Dazu:
  derselbe Lauf ohne `--mit-kosten` und ohne `--trocken` endet vor jeder Arbeit mit dem Satz der Kostenprüfung;
  ein Bildfilm aus zwei erzeugten deckenden Bestandsbildern mit `bildpaar` wird fertig, ohne dass eine Quelle gefragt wird (das ist die Abnahme „ohne Bestellung“ in klein);
  `vertonen` eines Films mit bestellten Bildern bezahlt nichts, übernimmt Vorlage und Einträge und rechnet das Paar neu (Stimme als Attrappe);
  ein Lauf in der Form von `cc87b071` (Dateien im Test ausgeschrieben: `lauf.json`, `stand.json`, `vorgaben.json`, Buch Version 1 mit Bestandseinträgen) wird geladen und zu Ende gebaut und ruft dieselben Bauteile wie heute;
  die Abnahme-Tests von Stufe 1 und Stufe 2 bleiben unverändert grün.
  Mit ffmpeg (übersprungen ohne): Trockenlauf mit Credits und echten Bauteilen für Bild, Paar, Karte und Abschluss, Minuten 2, Szenen im Test auf höchstens 3 Sekunden gekürzt wie in der Abnahme von Stufe 2; `video.mp4` hat 1920×1080.

- [ ] **Step 2: Laufen lassen.** `PYTEST spaces/video/tests/test_regie_bildfilm_abnahme.py spaces/video/tests/test_regie_readme.py`. Erwartet: FAIL.
- [ ] **Step 3: Umsetzen.**
- [ ] **Step 4: Alles laufen lassen.** Platz und Speicher messen, dann `PYTEST spaces/video/tests` und `PYTEST spaces/marketing/claw/tests`, nacheinander, nach jedem den Ordner `ef3-pytest` löschen. Erwartet: PASS bis auf die drei Tests in `test_laura_wiring.py`, die schon auf `cc87b071` rot sind; `git status --short` zeigt keine Golden-Datei. Ausgang auf `cc87b071`: 5006 bestanden, 26 übersprungen, 3 rot.
- [ ] **Step 5: Namens-Scan und Commit.** Über alle geänderten und neuen Dateien nach Namen, Marken, Adressen, Schlüsseln und Beispielen aus echten Aufträgen suchen, wie vor einem Hochladen. Dann `docs(video-regie): Anleitung und Abnahme für bestellte Bilder und Bildpaar`

---

## Nach dem Bau, nicht Teil der Aufgaben

Diese Schritte macht die Koordination, die bezahlten nur auf das Wort des Betreibers:

1. **Abnahme laut Entwurf, ohne Bestellung:** Mit dem Probe-Befehl aus Task 9 werden zwei Bildpaare des Betreibers außerhalb des Repos gerechnet, eines mit `erscheinen`, eines mit `ausbreiten` (`von punkt`, `dann` eine Richtung, `licht`), und neben die von Hand gerechneten Clips gelegt. Verglichen wird: Form, Reihenfolge der Stellen, Ursprung, erstes und letztes Bild. Stellen, Ursprung und Reichweite werden dabei angegeben, wenn die eigene Wahl des Programms von der Hand abweicht; das hält die Koordination fest. Vorher Speicher messen.
2. **Messen, was der Plan nicht messen konnte:** die Maße von `deckung` an beiden Paaren mit dem fertigen Programm; die Prüfung auf Schrift und der Vergleich mit dem Motivtext an dunklen Bildern (läuft am PC, ist aber ein Modelllauf); Rechenzeit und Speicher eines Bildpaars in voller Szenenlänge.
3. **Probefilm ohne Modell:** Trockenlauf mit Credits am PC, wie in Stufe 2.
4. **Erster Film mit bestellten Bildern:** braucht das Ja des Betreibers mit dem Deckel als Preis, und vorher sein Wort zum Skill mit `bildstil`.
5. **Hochladen und Ausrollen** je eigenes Ja.

## Was der Betreiber entscheidet

1. **Der Deckel je Film** (`--credits`, höchstens 100) und sein Ja zu jedem Film, der bestellt. Ein Standbild kostete zuletzt 2 Credits; ein Film mit zwölf Szenen kann mit zweiten Versuchen bis 48 Credits brauchen.
2. **Der Skill mit `bildstil`:** Rahmen, Verbote, `dunkel` und, wenn er über mehrere Filme dieselbe Figur will, die feste Vorlage samt Prüfsumme. Anlegen und Freigeben macht nur er.
3. **Ob die strengere Regel auch im Folienfilm gelten soll** (Festlegung 10). Sie ändert Verhalten, das heute im Betrieb ist.
4. **Ob ein Film mit Ersatzbildern fertig gebaut wird oder anhält** (Festlegung 12).
5. **Eine Tagesgrenze für Credits je Marke.** Der Entwurf schlägt sie vor; dieser Plan baut sie nicht.
6. **Wer erzeugte Bilder fachlich ansieht**, bevor ein Film mit ihnen den Rechner verlässt.

## Was diese Stufe nicht baut

Clips im Bildfilm, Cliplängen, `clip_nutzen_s`, Strecken, der Zustand `abgelehnt` mit Erstattung (Stufe 4); Brücke zur Prüfseite, Fachfreigabe, Fassung ohne Aufdruck (Stufe 5); Bildfilm aus einem Rowboat-Konzept (Stufe 6); Stimme und Musik; Bilder für den Prüfer; bestellte Bilder aus der Bilderzeugung am PC; eine Tagesgrenze für Credits.
