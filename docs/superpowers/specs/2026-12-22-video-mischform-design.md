# Video-Mischform: Hochformat, Bildszene, Avatar-Szene (Kurzentwurf)

Stand 22.12.2026. Auftrag des Betreibers: die drei Lücken schließen, die einer Mischform aus Erklärvideo und
Kurzvideo im Weg stehen. Gebaut wird nur der Render-Kern; der Weg vom Auftrag bis dorthin ist eine eigene Stufe.

## Absicht

Ein Video der Werkbank soll aus Szenen verschiedener Art bestehen können: Folien wie bisher, Bilder im Vollformat
mit Schlagwort, und Szenen, in denen die Figur groß ins Bild spricht. Dazu soll dasselbe Video hochkant
(1080x1920) entstehen können, weil die Vorbilder Kurzvideos im Hochformat sind. Anlass: Ein vermessenes Kurzvideo
zeigte genau diesen Aufbau (Sprecher als Anker, dazwischen Bilder von 1 bis 2 Sekunden mit je einem Schlagwort).

## Ziele

1. Eine Szene kann im Format `hoch` (1080x1920) gerendert werden. Ohne Angabe bleibt alles wie bisher (`quer`).
2. Neue Vorlage `bildszene`: ein Bild füllt das ganze Bild, darüber ein Schlagwort und eine freiwillige Unterzeile.
3. Neue Vorlage `avatar`: die Figur steht groß in der Bildmitte und spricht, mit freiwilligem Schlagwort.
4. Clips im Hochformat lassen sich zu einem Video verbinden.

## Nicht-Ziele

- Kein Feld am Auftrag, keine Oberfläche, keine Migration, keine Änderung an den Anweisungen für das Textmodell.
  Das ist die nächste Stufe und braucht eine eigene Freigabe.
- Keine neue Bildquelle. Die Bildszene nimmt Bilder aus den freigegebenen Bildordnern wie die Bildschirm-Folie.
- Keine Bewegtbild-Clips (der bezahlte Weg bleibt aus).
- Im Hochformat nicht alle Vorlagen: `vergleich`, `agenda`, `code`, `ausgaenge`, `bildschirm` gibt es dort nicht.

## Was nie passieren darf

- Ein bestehendes Querformat-Video sieht nach der Änderung anders aus. Jede Ausgabe ohne `format` ist
  byte-gleich zur bisherigen, bis auf die Stellen, die dieser Entwurf ausdrücklich nennt (keine).
- Eine Bildszene zeigt ein Bild, das nicht aus einem freigegebenen Ordner stammt.

## Ansätze

1. **Format und neue Vorlagen in die bestehende Bauweise (gewählt).** Die Werkbank baut jede Szene aus HTML-Bausteinen
   und rendert sie einzeln. Format wird eine Eigenschaft der Szene, die neuen Szenenarten werden Vorlagen neben
   `titel`, `zahl` usw. Vorteil: Sprechen, Mundbewegung, Freigabe, Selbstlauf und Zusammenfügen bleiben, wie sie sind.
2. **Den Reel-Bauer wiederbeleben.** Er schneidet vorhandenes Material und kennt keine Folien und keine Figur. Die
   Mischform bräuchte dann zwei Bauwege in einem Video. Verworfen.
3. **Hochformat durch Zuschneiden des Querformats.** Schrift und Aufteilung passen dann nicht, Text wird
   abgeschnitten. Verworfen.

Entscheidung des Betreibers: bauen ("schließt die Lücken"). Dass zuerst nur das Hochformat die neuen Szenenarten
voll ausspielt und die Querformat-Folien unverändert bleiben, ist eine Annahme dieses Entwurfs.

## Festlegungen

**Format.** `video_slides.FORMATE = ("quer", "hoch")`, `video_slides.MASSE = {"quer": (1920, 1080), "hoch": (1080, 1920)}`,
`video_slides.format_von(szene) -> str`: `"hoch"` nur bei genau diesem Wert in `szene["format"]`, sonst `"quer"`.
Die Wurzel der Komposition trägt im Hochformat die Klasse `hoch` und die Maße aus `MASSE`; der Stil dafür liegt in
einer eigenen Datei `vorlagen/hoch.css`, die nur im Hochformat angehängt wird. Im Hochformat gilt immer Layout 0.

**Sichere Zone im Hochformat.** Kurzvideo-Oberflächen verdecken Ränder. Inhalt, Schlagworte und Figur bleiben
innerhalb von: oben 200 px, unten 380 px, links 70 px, rechts 140 px frei.

**Vorlagen im Hochformat.** `video_slides.HOCH_VORLAGEN = ("titel", "zahl", "zitat", "stichpunkte", "bildszene", "avatar")`.
`bild_pruefen(bild, saetze, format="quer")` meldet im Hochformat jede andere Vorlage mit
`"<vorlage>: gibt es im Hochformat nicht"`.

**Bildszene.** Felder `datei` (wie bei `bildschirm`: `"<ordnername>/<relativer pfad>"`), `schlagwort` (Pflicht,
höchstens `SCHLAGWORT_MAX = 28` Zeichen), `unterzeile` (freiwillig, höchstens `ZEILE_MAX`). Das Bild füllt das ganze
Bild (zugeschnitten, langsam heranfahrend), unten liegt ein dunkler Schleier ohne Verlauf (flache Fläche mit
Deckkraft, Verläufe bändern in H.264), darauf ein kurzer Strich in der Akzentfarbe, das Schlagwort fett in
Großbuchstaben in Weiß mit harter Schattenkante und die Unterzeile in Weiß. (Nach dem ersten echten Render am
22.12. geändert: Akzentfarbe als Schriftfarbe war auf hellen Bildern schlecht lesbar und das Schlagwort zu klein.) Der Schritt liegt über Kopfzeile und Figur des Rahmens (ganzes Bild) und zeigt, wenn die
Marke eines hat, das Logo oben rechts. Die Bildszene gibt es in beiden Formaten.

**Avatar-Szene.** Felder `schlagwort` und `unterzeile`, beide freiwillig. Der Schritt trägt eine eigene, große
Instanz der Figur in der Bildmitte (dieselben drei Mundbilder, dieselbe Mundbewegung) und liegt wie die Bildszene über
dem Rahmen. Gibt es keine Figur (kein Erklär-Rahmen oder Bilder fehlen), erscheint der Schritt als Titel mit dem
Schlagwort; ohne Schlagwort bleibt er leer bis auf den Grund. Die Avatar-Szene gibt es in beiden Formaten.

**Rendern und Verbinden.** Das Einheitsformat der Clips richtet sich nach dem Format der Szene. Beim Verbinden
bestimmt der erste Clip das Format; alle weiteren müssen dieselben Maße haben.

**Clip-Szene (Vorlage `clipszene`, Nachtrag vom 22.12. auf Wunsch des Betreibers).** Ein Schritt zeigt ein kurzes
Video im Vollformat, darüber wie bei der Bildszene Balken, Akzentstrich, Schlagwort und Unterzeile (beide optional;
ohne beide nur das Video). Felder: `datei` (eine `.mp4` in einem freigegebenen Ordner, dieselben Wurzeln und dieselbe
Einschränkung über `bild_ordner` wie bei den Bildern), `ab_s` (ab welcher Sekunde, 0 bis 600). Der Clip ist immer
stumm; der Ton der Szene bleibt die Stimme. Vor dem Rendern bringt die Werkbank den Clip auf die Maße des Formats
(Bild füllend, nie verzerrt), auf 30 Bilder je Sekunde und genau auf die Dauer des Schritts; ist er kürzer, bleibt
das letzte Bild stehen. Die Clip-Szene gibt es in beiden Formaten.

**Stilregeln (nach der Schlussprüfung geändert).** Die Regeln der Vollbild-Schritte liegen in einer eigenen Datei
`vollbild.css`, die nur angehängt wird, wenn eine Szene einen solchen Schritt hat. `stil.css` und `erklaer.css`
bleiben Byte für Byte wie vor diesem Bau, damit das HTML bestehender Szenen wörtlich gleich bleibt.

**Textmodell.** Die Prüfung des Textmodells lehnt alle Vollbild-Vorlagen ab, bis die nächste Stufe sie öffnet.

## Dem Bauenden überlassen

Schriftgrößen, Abstände und die genaue Lage im Hochformat innerhalb der sicheren Zone; die Werte der Dichte-Tabelle
für das Hochformat; Klassennamen im HTML, soweit dieser Entwurf sie nicht nennt.

## Nächste Stufe (nicht Teil dieses Baus)

Format am Auftrag wählen, das Textmodell die neuen Vorlagen einsetzen lassen, eine Bauanleitung (Skill) aus einem
Vorbild an den Auftrag hängen, und eine Quelle für eigens erzeugte Bilder und Clips. Dazu vor dem Öffnen des Formats am Auftrag: Übergangsclips
im Hochformat, Umbruch der Stufenanzeige im Hochformat, eine Grenze für die Länge eines einzelnen Worts im Schlagwort,
Anzeigenamen der neuen Vorlagen in der Oberfläche, größere Folien im Hochformat.
