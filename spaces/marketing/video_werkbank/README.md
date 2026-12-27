# Video-Werkbank: HyperFrames-Einrichtung (Stand 11.11.2026)

HyperFrames rendert HTML zu MP4 (Chrome-Frames + FFmpeg). Aufruf nur ueber `workers/video_rendern.py`.

## Befunde der Probe (Task 1)

| Frage | Befund |
| --- | --- |
| Version | `hyperframes` **0.9.33**, exakt gepinnt in `package.json` (Lizenz Apache-2.0). Node v24.4.0, FFmpeg 8.1 (Systeminstallation). |
| Telemetrie | `npx hyperframes telemetry disable` ist ausgefuehrt (persistiert in der Benutzerkonfiguration dieses PCs, nicht im Repo). Zusaetzlich setzt `video_rendern.rendern()` fuer den Kindprozess `DO_NOT_TRACK=1`. Auf einem anderen Rechner beides wiederholen. |
| Ton im MP4 unter Windows | **Ja.** `<audio src data-start data-duration>` wird direkt als AAC-Spur ins MP4 geschrieben (Probe: `mean_volume` -21.1 dB bei 440-Hz-Sinus, nicht stumm). Der Rueckfall `rendern(..., ton=wav)` funktioniert ebenfalls (getestet, 15.6 s), ist aber nicht noetig. |
| GSAP noetig? | **Nein.** Reine CSS-`@keyframes` (Klasse `rein` in `probe/index.html`) werden gefunden und frameweise gesucht; Frame bei 0,1 s zeigt den Text halb eingeblendet. Es gibt in der Probe keinen Timeline-/GSAP-Code und kein CDN. HyperFrames-Dokumentation (`references/runtimes.md`): CSS-Keyframes sind fuer einfache Schleifen/Dekoration gedacht (endliche Wiederholungen, `animation-fill-mode: both`); komplexe Choreografie waere GSAP. `lib/` bleibt daher leer. |
| Renderdauer 10 s Full-HD, 30 fps | CLI-Meldung 13.6 s (Setup 4.3 s, Capture 7.4 s mit 6 Workern, Encode 0.2 s, Assemble 0.4 s); Pytest-Probe inkl. Prozessstart 15 s; Rueckfall mit ffmpeg-Nachlauf 15.6 s. Rechner: i9-14900, 32 Kerne, 32 GB. Faustregel etwa 1,4x Echtzeit. |
| Chrome-Download | Keiner noetig: `chrome-headless-shell` 152.0.7977.75 lag schon im gemeinsamen Puppeteer-Cache `C:\Users\User\.cache\puppeteer\` (seit 08.09.2026, der ganze Cache ca. 0,7 GB). Neue Rechner laden beim ersten Render selbst; `npx hyperframes doctor` zeigt den Pfad. |
| Groesse | `node_modules/` ca. 105 MB (nicht eingecheckt, `.gitignore`). |

## Abweichungen vom Plan

- Die CLI-Flags `--composition`, `--output`, `--fps` sind echt (`render --help`, v0.9.33); kein Unterschied zum Plan.
  Zusatz: `-c` darf eine einzelne HTML-Datei sein, ist aber relativ zum Projektordner. `video_rendern` uebergibt absolute Pfade und startet mit `cwd=video_werkbank`.
- Das Wurzelelement der Probe traegt zusaetzlich `data-fps="30"`. Kein Timeline-Skript noetig, solange nur CSS-Animation und zeitgesteuerte `.clip`-Elemente genutzt werden.
- `rendern(..., ton=...)` rendert erst nach `<ziel>.roh.mp4` und setzt dann die Tonspur per ffmpeg; die Rohdatei wird danach geloescht.
- `npm audit` meldet 2 Schwachstellen (undici, transitiv ueber hyperframes; moderate/high). Nicht angefasst; der Renderer laedt nur lokale Dateien.

## Kompositionsschema (fuer spaetere Tasks)

Wurzel: `data-composition-id`, `data-start="0"`, `data-duration`, `data-width` und `data-height` (quer `"1920"` und `"1080"`,
hochkant `"1080"` und `"1920"`, siehe Format), `data-fps="30"`.
Kinder: `id`, `class="clip"`, `data-start`, `data-duration`, `data-track-index`. Ton: `<audio id src data-start data-duration data-track-index data-volume="1">`,
`src` relativ zur HTML-Datei. Schriften: Inter, Montserrat, Poppins u. a. sind gebuendelt (Namen direkt nutzbar).

## Format (Stand 22.12.2026)

Eine Szene ist quer (Vorgabe, 1920x1080) oder mit `szene["format"] = "hoch"` hochkant (1080x1920); jeder andere Wert
gilt als quer. Eine Szene ohne Angabe und ohne Schritt aus `video_slides.VOLLBILD_VORLAGEN` ergibt byte-gleich
dieselbe Komposition wie vor der Mischform; das prueft `claw/tests/test_video_komposition_gleich.py` gegen gespeicherte
Ausgaben des alten Stands (`claw/tests/daten/komposition_quer/`). Gelesen wird das Format nur ueber
`video_slides.format_von`. Hochkant traegt die Wurzel die Klasse `hoch` und `data-width="1080" data-height="1920"`,
`vorlagen/hoch.css` kommt als letzte Datei dazu (nach `erklaer.css` und, falls vorhanden, `vollbild.css`), es gilt
immer Layout 0, und `bild_pruefen(..., format="hoch")`
erlaubt nur `video_slides.HOCH_VORLAGEN`. Inhalt, Kopfzeile und Figur bleiben in der sicheren Zone (oben 200, unten
380, links 70, rechts 140 px frei). `video_rendern` normalisiert den Clip auf die Masse des Formats; beim Verbinden
(`video_zusammen.zusammenfuegen`) bestimmt der erste Clip das Format, alle weiteren muessen dieselben Masse haben.

Folien hochkant (Feinschliff 22.12.2026): ohne Rahmen steht der Block senkrecht mittig in der ganzen sicheren Zone
(y 200-1540), im Erklaervideo zwischen Stufenanzeige und Figur (kleine Figur y 392-1143, grosse y 392-972; die Figur
streckt sich beim Huepfen nach oben, das ist eingerechnet). Schriftgroessen hochkant stehen in
`video_slides._HOCH_PX` und gleich in `hoch.css` (Titel 132, Zahl 260, Zitat 88 mit grossem Anfuehrungszeichen,
Ueberschrift 96 ueber Punkten 64, Unterzeilen 52, nichts unter 44). `--s` haelt das laengste Wort in der Spalte
(`_s_hoch`), `--k` (Dichte) verkleinert hochkant auch Titel, Zahl und Zitat, wenn der Text sonst nicht in den Platz
passt (`_HOEHE["hoch"]`, `["hoch_erklaer"]`, `["hoch_gross"]`; nur neben der grossen Figur bis `DICHTE_MIN_HOCH`).

Nachbesserung hochkant (22.12.2026):

- Rahmen des Erklaervideos am Telefon lesbar: Firma, Schild und Stufenanzeige 34 px (quer bleiben 22, 24 und 20 px
  aus `erklaer.css`), untereinander in x 70-940: Kopfzeile y 200-244 (Firma einzeilig, zu lang mit "…"; Logo bis
  44 px, auch mit der Plakette auf hellem Grund), Schild y 252-300 (einzeilig, zu lang mit "…"), Stufenanzeige ab
  y 310 als fliessender Text mit Kaestchen, bricht um und ist auf zwei Zeilen begrenzt (bis y 386). Der Inhalt im
  Rahmen beginnt darum bei y 392 (`_HOEHE["hoch_erklaer"]` 715, `["hoch_gross"]` 550).
- Weniger Text neben der grossen Figur: `video_slides.bild_pruefen(..., format="hoch", figur_gross=True)` erlaubt bei
  Stichpunkten hoechstens `HOCH_GROSS_PUNKTE_MAX` (3) Punkte zu je `HOCH_GROSS_PUNKT_MAX` (30) Zeichen (Ueberschrift
  weiter 60) und lehnt als Rueckhalt einen Text ab, der dort nur mit einer Dichte unter `HOCH_GROSS_DICHTE_MIN`
  (0,70) passt; die Punkte stehen so ab 44 px (laengster erlaubter Text: 0,72, also 46 px). Die Fehlersaetze sagen
  dem Textmodell, was zu kuerzen ist. `video_texte.szene_pruefen` reicht Format und Figur weiter: ohne Angabe gelten
  `szene["format"]` und `szene["erklaer"]["figur_gross"]`. Quer und hochkant ohne grosse Figur bleibt alles wie bisher.
  Der Arbeiter (`werkbank_arbeiter._bewerten`) uebergibt beides so, wie spaeter gerendert wird: das Format der Zeile
  (`video_slides.format_von`) und, nur hochkant, die grosse Figur aus `erklaer_rahmen` mit der Bildart der Antwort
  (erste und letzte Szene oder `avatar_gross`, nur wenn es die Bilder der Figur gibt). Der Prompt nennt die Grenze
  noch nicht: die Bildregeln (`video_texte._bildregeln`) kennen weder Format noch Figur.

## Bildszene (Stand 22.12.2026)

Vorlage `bildszene` mit den Feldern `datei` (wie bei `bildschirm`: `"<ordnername>/<relativer pfad>"` in einem
freigegebenen Bildordner), `schlagwort` (Pflicht, hoechstens `video_slides.SCHLAGWORT_MAX = 28` Zeichen) und
`unterzeile` (freiwillig, hoechstens `ZEILE_MAX`), quer und hochkant. Das Bild fuellt das ganze Bild (zugeschnitten,
faehrt immer langsam heran); unten liegt ein flacher dunkler Schleier (`rgba(0,0,0,.72)`, mindestens das untere
Drittel, hochkant waechst er mit dem Text nach oben), darauf ein kurzer Strich in der Akzentfarbe (quer 120x12,
hochkant 140x14), das Schlagwort in Grossbuchstaben (per CSS) im schwersten geladenen Gewicht der Anzeigeschrift, weiss
mit harter flacher Schattenkante (quer 120 px, hochkant 132 px), und die Unterzeile in Weiss (46 bzw. 52 px). Die
Skala des Schlagworts (`--s`, `video_slides._s_schlagwort`) haelt es bei hoechstens zwei Zeilen, ohne ein Wort zu
brechen. (Nach dem ersten echten Render am 22.12. groesser und weiss statt in der Akzentfarbe.)
`video_bild.aufloesen` prueft die Datei und `video_rendern.szene_rendern` kopiert sie als `bild<i><endung>`
neben die Komposition, beides wie bei der Bildschirm-Folie (`video_bild.VORLAGEN_MIT_BILD`).

Schritte aus `video_slides.VOLLBILD_VORLAGEN` (Bildszene, Avatar-Szene) haben ihre Regeln in `vorlagen/vollbild.css`;
`komposition` haengt die Datei nur an, wenn der Plan mindestens einen solchen Schritt hat, nach `erklaer.css` und vor
`hoch.css`. `stil.css` und `erklaer.css` sind unveraendert wie vor der Mischform.
Diese Schritte tragen die Klasse `vollschritt`: ganzes Bild, deckender Grund,
`z-index: 7` ueber Kopfzeile, Schild, Stufenanzeige und Figur des Erklaer-Rahmens, keine Deko des Layouts. Hat die
Marke ein Logo, steht es als `ecklogo` oben rechts im Schritt (quer an der Stelle der Kopfzeile, hochkant ab y 200
bis x 940 in der sicheren Zone). Die Karte `mehr` rueckt quer unter das Logo; hochkant gibt es `mehr` und `bilder`
nicht (`bild_pruefen` meldet sie).

## Quellenzeile (Stand 27.12.2026)

Gilt fuer ein Video die Vorgabe `belege` = `quelle_nennen` (Konzept oder `video_belege` der Marke), gibt der Arbeiter der
Szene beim Rendern das Feld `quellenzeile` mit, einen fertigen Text wie `Quellen: Leitlinie 2024 · Handbuch`
(`claw/video_quellen.py`, aus den gespeicherten `belege` der Szene: letzter Teil des Dokumentnamens ohne Endung,
hoechstens drei Quellen und 110 Zeichen; eine Webadresse ohne Abfrage und Sprungmarke). Nie genannt werden Auftrag,
Konzept, `Marke.md` samt `Marke-Verlauf/`, der Auszug aus den Unterlagen der Firma (`stil_werkbank.FAKTEN_NAME`), jeweils
in jedem Ordner, mit und ohne Endung, und alles unter `bezug/` (Notizen aus Rowboat). Bleibt nichts uebrig, fehlt das
Feld. Laesst sich die Zeile nicht bilden oder `quellen.css` nicht lesen, entsteht die Szene ohne sie. Das Feld steht
nie im gespeicherten Bildplan. `komposition` setzt dafuer quer genau ein Element
`<div class="quellenzeile">` ueber alle Schritte und haengt `vorlagen/quellen.css` an: 22 px, unten links im Streifen
zwischen Leuchtlinie und Fortschrittsbalken, auf einer Platte in der Grundfarbe, damit sie auch auf Bild und Clip
lesbar ist. Hochkant und ohne das Feld bleibt das HTML byte-gleich. Schon gerenderte Szenen aendern sich nicht, wenn
die Vorgabe spaeter wechselt; erst ein neuer Render ("nochmal", "Bild neu", "Ton neu") nimmt sie auf.

## Avatar-Szene (Stand 22.12.2026)

Vorlage `avatar` mit den Feldern `schlagwort` (hoechstens `SCHLAGWORT_MAX`) und `unterzeile` (hoechstens
`ZEILE_MAX`), beide freiwillig, quer und hochkant; ein Schritt aus `VOLLBILD_VORLAGEN` wie die Bildszene (deckender
Grund ueber dem Rahmen, `ecklogo`, keine Deko). Mit Erklaer-Rahmen und vorhandener Figur traegt der Schritt eine
eigene, grosse Instanz der Figur (`<div class="figur mitte">` mit denselben drei Mundbildern): der Mund folgt der
Stimme ueber dieselben Regeln aus `video_mund.keyframes`, die innere `.wippe` wippt, das Huepfen des Rahmens gilt fuer
sie nicht. Quer steht sie mit 620 px links der Mitte und das Schlagwort rechts daneben, hochkant mit 760 px waagrecht
mittig in der sicheren Zone, das Schlagwort darueber. Das Schlagwort sieht aus wie das der Bildszene (Strich in der
Akzentfarbe, gleiche Groessen und Skala `_s_schlagwort`), nur in der Textfarbe der Marke ohne Schattenkante, weil es auf
dem Grund der Marke steht. Ohne Figur (kein Erklaer-Rahmen oder Bilder fehlen) erscheint der Schritt als Titel mit dem
Schlagwort; ohne Schlagwort bleibt er leer bis auf den Grund.

## Clip-Szene (Stand 22.12.2026)

Vorlage `clipszene` mit den Feldern `datei` (Pflicht, `"<ordnername>/<relativer pfad>.mp4"` in einem freigegebenen
Ordner aus `WERKBANK_BILD_WURZELN`, eingeschraenkt durch `bild_ordner` der Szene, hoechstens `video_bild.DATEI_MAX`
Zeichen), `ab_s` (freiwillig, Zahl von 0 bis 600, ab welcher Sekunde des Clips gespielt wird, Vorgabe 0),
`schlagwort` (freiwillig, hoechstens `SCHLAGWORT_MAX`) und `unterzeile` (freiwillig, hoechstens `ZEILE_MAX`), quer
und hochkant; `mehr` und `bilder` gibt es auf ihr nicht. Ein Schritt aus `VOLLBILD_VORLAGEN` wie die Bildszene
(deckender Grund ueber dem Rahmen, `ecklogo`, keine Deko). `video_bild.finden_clip` sucht den Clip nach denselben
Regeln wie die Bilder (nur `.mp4`, hoechstens `CLIP_MAX_BYTES`), `video_bild.aufloesen` meldet eine fehlende
Clipdatei. `video_rendern.szene_rendern` bringt den Clip mit `clip_argumente` (ffmpeg: ab `ab_s`, fuellend skaliert
und mittig zugeschnitten auf die Masse des Formats, 30 fps, ohne Ton, ist er kuerzer, bleibt das letzte Bild stehen)
auf genau die Dauer des Schritts und legt ihn als `clip-<nr>.mp4` neben die Komposition; `komposition` zeigt ihn als
stummes `<video class="vollclip">` mit Start und Dauer des Schritts, ohne Zoom. Der Ton der Szene bleibt die Stimme.
Schlagwort und Unterzeile stehen wie bei der Bildszene auf dem dunklen Balken (dieselben Regeln in `vollbild.css`
und `hoch.css`, Skala `_s_schlagwort`); ohne beide gibt es keinen Balken, nur das Video.

## Kurzform im Takt (Stand 22.12.2026)

Ein kurzes Hochformat-Video laeuft als Probe durch die ganze Strecke (sprechen im Takt, rendern, mit Szenenblende
verbinden) und wird danach am fertigen Video gemessen:

```
python -m spaces.marketing.workers.kurzform_probe --szenen spaces/marketing/video_werkbank/probe/kurzform-beispiel.json \
    --bilder <ordner mit bild-1.png bis bild-4.png> --ziel <ordner> [--aufnahmen <ordner>] [--stimme <name>]
python -m spaces.marketing.workers.video_pruefgroessen <ziel>     # nur die Pruefung, Ergebnis als JSON
```

Die Eingabedatei nennt die Marke und die Szenen:
`{"marke": {"akzent": "#...", "schrift": "..."}, "szenen": [{"text": "...", "bild": {"schritte": [...]}}]}`. Jede
Szene wird hochkant gebaut; `--bilder` gilt nur waehrend des Baus als freigegebener Bildordner `probe`, die Schritte
nennen ihre Bilder `probe/<name>`. Mit `--aufnahmen` kommt der Ton aus vorhandenen WAV-Dateien (nach Name sortiert,
eine je Satz ueber alle Szenen), sonst vom lokalen Sprech-Dienst, dem jede Anfrage die lokale Stimme vorschreibt;
antwortet er nicht, bricht die Probe vor dem ersten Satz ab (gestartet wird er nie). Steht die Werkbank auf der
bezahlten Stimme, bricht sie ebenfalls vor dem ersten Satz ab. Die Probe loest nie einen bezahlten Aufruf aus.

Im Ziel liegen danach `szene-NN/` (rohe Aufnahmen, `ablauf.json`, Clip), `video.mp4`, `video.wav` (Ton des Videos,
mono 48 kHz) und `pruefung.json`. Gemessen werden vier Groessen (`workers/video_pruefgroessen.py`):

- P1, Wortanfang am Ton: jedes Wort beginnt hoechstens knapp vor seinem Ton (am Ton des Videos).
- P2, Satzende ausgeklungen: kein Satz ist im Ton abgeschnitten (je Satz an der rohen Aufnahme und ihrem Schnitt).
- P3, kein Untertitel ueber dem naechsten Bild: Untertitel und Schlagworte enden mit ihrem Bild (am Ablauf der Szene).
- P4, Luft: zwischen zwei Saetzen, auch ueber die Szenengrenze, liegen 0,30 bis 0,50 s Stille (am Ton des Videos).

Wo eine Szene im Video liegt, rechnet die Pruefung aus den Dauern der Ablaeufe: vom ersten faellt der Vorlauf weg,
jede weitere beginnt eine Szenenblende vor dem Ende der vorigen. Rueckgabe der Probe: 0 bestanden, 1 durchgefallen
oder Bau gescheitert, 2 Abbruch vor dem Sprechen.

## Personen-Figur mit Lippen-Bewegung (Stand 24.12.2026)

Eine Personen-Figur ist eine Figur der Art `person` (Migration 121): ein hochgeladener Clip einer Person mit
dokumentierter Einwilligung. Sie gehoert nur ihrer Marke und wird nie freigegeben. Der Arbeiter nimmt sie, wenn das
Video-Setup der Marke sie als Figur nennt und der Erklaer-Rahmen an ist. Wo die Figur gross steht, bewegt die Person die
Lippen zum Ton der Szene: in der ganzen Szene, wenn die Figur des Rahmens gross ist, und in jedem Schritt der Vorlage
`avatar` (`video_slides.figur_fenster`; jedes Fenster ein eigener Lauf). Der kleine Kreis zeigt ein Standbild. Jede
Szene mit Person zeigt das Kennzeichen „KI-generiert“: quer unten rechts (`erklaer.css`), hochkant oben rechts in der
sicheren Zone, in der Zeile des Schilds der Stufe (`hoch.css`, x bis 940, y 252-300).

**Zwischenspeicher am Rechner des Arbeiters** (`claw/video_figuren.py`; Ordner `WERKBANK_FIGUREN_ABLAGE`, sonst
`<MARKETING_STIL_ABLAGE>/_figuren`, sonst `vibemind_werkbank_figuren` im Temp-Verzeichnis), je Person
`<kennung>/<fassung>/`, die Fassung ist die SHA-256 des Clips:

- `clip.mp4`: der geholte Clip, gegen die Fassung geprueft, hoechstens 48 MiB (50 331 648 Bytes, wie
  `api/video_setup.PERSON_BYTES_MAX` beim Hochladen).
- `bereit.mp4`: die ersten 10 Sekunden, quadratisch aus der Mitte, dem Anfang oder dem Ende der laengeren Kante,
  480 x 480, 25 Bilder je Sekunde, ohne Ton und Metadaten (`lippen.vorbereiten`). Unter 3 Sekunden gilt der Clip als
  nicht vorbereitbar.
- `zu.png`, `halb.png`, `offen.png`: dreimal dasselbe Standbild (640 x 640) aus dem ersten Bild von `bereit.mp4`.
- `ausschnitt.txt`: fuer welchen Ausschnitt `bereit.mp4` und die Standbilder gelten. Der Ausschnitt steht nicht im
  Pfad. Aendert er sich, wird aus dem `clip.mp4` im Speicher neu vorbereitet, ohne neu zu holen, und die Lippen-Clips
  dieser Fassung gehen mit.
- `lippen/<sha256 des Tonstuecks>.mp4`: angenommene Ergebnisse. Derselbe Ton derselben Fassung loest keinen zweiten
  Lauf aus. Es bleiben die 40 zuletzt genutzten (`video_figuren.LIPPEN_BEHALTEN`).
- In der Wurzel `lippen.sperre` (und kurz `lippen.sperre.uebernahme`): die Sperre der Laeufe, siehe unten.

**Zwei Einstellungen** in der Umgebung des Arbeiters:

- `WERKBANK_LIPPEN_URL`: Adresse der Lippen-Laufzeit, nur `http://127.0.0.1:<port>`. Fehlt sie oder ist sie anders,
  ist der Baustein aus (eine andere Adresse meldet das Log). Im Startskript steht die Zeile auskommentiert.
- `WERKBANK_LIPPEN_MAX_S`: Sekunden Lippen-Bewegung je Szene, Vorgabe 40 (`lippen.max_s`). Ein Wert ueber 600 gilt
  als 600; keine Zahl, keine endliche Zahl, 0 oder weniger gibt 40. Ein Fenster, das nicht mehr in den Rest passt,
  bekommt ganz das Standbild. Treffer im Speicher zaehlen nicht mit.

**Ein Lauf** (`lippen.Lippen.clip`): „laeuft“ heisst, `GET /healthz` antwortet in 5 Sekunden mit 200. Das Tonstueck des
Fensters (WAV, ohne Neukodierung geschnitten) geht mit `bereit.mp4` an `POST /lipsync`, mit einer Gesamtfrist von
900 Sekunden (`lippen.ZEIT_S`). Angenommen wird die Antwort nur als Video mit Bildspur, hoechstens 200 MiB, mit einer
Dauer, die hoechstens 0,5 Sekunden vom Tonstueck abweicht. Es laeuft immer nur ein Lauf zur Zeit, auch ueber Prozesse:
Die Sperrdatei wird exklusiv angelegt und alle 60 Sekunden aufgefrischt. Liegen geblieben ist sie erst nach 960
Sekunden ohne Auffrischen (`lippen.SPERRE_S`). Auf die Sperre wird insgesamt hoechstens 1920 Sekunden gewartet
(`lippen.WARTEN_MAX_S`). Nach einem Zeitlimit oder einem aufgegebenen Warten bekommt der Rest der Szene das Standbild,
ohne weiteren Lauf und ohne weiteres Warten (`Lippen.eingestellt` ist dann True). Nach einem Zeitlimit bleibt die
Sperrdatei liegen, bis sie verfaellt: Die Laufzeit rechnet vielleicht noch. Der Arbeiter haelt die Laufzeit danach
`lippen.SPERRE_S` (960 s) lang fuer nicht bereit, ohne sie zu fragen; Videos mit Personen warten so lange vor dem
Sprechen. `clip` liefert aus drei Gruenden nichts: Obergrenze erreicht (`gekappt`), Lauf gescheitert (`ausfaelle`),
eingestellt nach Zeitlimit oder aufgegebenem Warten (`ausfaelle` und `eingestellt`). Der Zwischenspeicher muss auf
einem lokalen Laufwerk liegen, das weder synchronisiert noch gesichert wird; temporaere Ordner eines Laufs (`.lippen-*`)
raeumt er bei einer gueltigen Person erst nach `video_figuren.LIPPEN_REST_SEKUNDEN_MAX` (3600 s).

**Warten und Scheitern** (`workers/werkbank_arbeiter.py`; jeder Hinweis einmal je Werk und Tag):

| Lage | Verhalten |
| --- | --- |
| Figur der Marke ist eine Person; `WERKBANK_LIPPEN_URL` fehlt oder `/healthz` antwortet nicht | Das Video wartet vor dem Sprechen, Hinweis `SATZ_LIPPEN_WARTET` |
| Eine Szene endete mit Zeitlimit oder aufgegebenem Warten auf die Sperre | `lippen.SPERRE_S` lang wie oben, ohne `/healthz` zu fragen, auch fuer das naechste Werk im selben Durchlauf |
| Clip der Person laesst sich nicht holen oder nicht vorbereiten | Das Video wartet vor dem Sprechen, Hinweis `SATZ_PERSON_NICHT_BEREIT`; neuer Versuch fuer diese Kennung, Fassung und diesen Ausschnitt erst nach `PERSON_NICHT_BEREIT_S` (600 s) |
| Bilder einer hochgeladenen Bildfigur lassen sich nicht holen | Die Szene entsteht ohne Figur, ohne Warten, Hinweis `SATZ_FIGUR_NICHT_BEREIT` |
| Ton ist gesprochen, ein Lauf scheitert, laeuft ins Zeitlimit oder das Warten auf die Sperre wird aufgegeben | Das Fenster zeigt das Standbild, Hinweis `SATZ_LIPPEN_AUSGEFALLEN`; nichts wird neu gesprochen |
| Fenster ueber dem Rest von `WERKBANK_LIPPEN_MAX_S` | Standbild, Hinweis `SATZ_LIPPEN_GEKAPPT` |
| Szene aus behaltenem Ton („Bild neu“ im Reel mit Motiven) | Wartet nur bei nicht lesbarem Setup oder nicht bereitem Clip. Sonst Lippen-Clips aus dem Speicher; fehlt einer, ein neuer Lauf, scheitert er: Standbild mit Hinweis. Ohne `WERKBANK_LIPPEN_URL` jedes Fenster Standbild, auch mit Clip im Speicher |

Wartet eine Szene mit behaltenem Ton, gelten ihr Ton und der Ordner des Auftrags als benutzt
(`werkbank_ablage.ton_benutzt`, `auftrag_benutzt`): Die Frist des taeglichen Aufraeumens zaehlt ab dem Warten.

Die Hinweise dieser Tabelle legt der Arbeiter am Werk ab, die Pruefseite zeigt den gespeicherten Satz
(`api/oberflaeche/werkbank_pruefen.gespeicherte_hinweise`): `lippen_wartet_*` und `person_nicht_bereit_*` am Tag des
Hinweises, solange eine Szene wartet; `lippen_ausgefallen_*`, `lippen_gekappt_*` und `figur_nicht_bereit_*` nur am Tag
des Hinweises; `person_widerrufen_f<n>` und `person_ungeprueft_f<n>` (unten) solange das Video die Fassung `n` ist.

**Kopien einer Person und Widerruf.** Der Arbeiter liest beim Start und danach hoechstens stuendlich die Liste der
Personen und entfernt jede, die nicht mehr darin steht, aus dem Zwischenspeicher; eine nicht lesbare Liste loescht
nichts. Im Ordner einer Szene liegt waehrend des Baus die Marke `person.marke`, ebenso im Spiegel des Renderers
(`renders/szene-*`, Marke zuerst angelegt, zuletzt entfernt). Nach dem Bau einer Szene mit Person bleibt dort nur der
Ton; liess sich eine Datei der Person nicht entfernen, bleiben Marke und Ordner fuer das naechste Aufraeumen. Nach
einem Absturz raeumt das stuendliche Aufraeumen markierte Ordner und Spiegel, die aelter als 3600 Sekunden sind. An
einer vierten Stelle: Beim Zusammenfuegen holt der Arbeiter jeden Szenen-Clip (er zeigt die Person) nach
`%LOCALAPPDATA%\VibeMind\werkbank\<aid8>\video` (`video_zusammen.arbeitsordner`). `video_zusammen.fertigstellen`
entfernt im `finally` die Dateien, die es dort angelegt hat. Nach einem Absturz mitten im Zusammenfuegen bleiben sie
liegen, ohne Marke; das stuendliche Aufraeumen (`werkbank_arbeiter._zusammen_reste_aufraeumen`) leert den Ordner, wenn
seine neueste echte Datei aelter als `ZUSAMMEN_RESTE_S` (24 Stunden) ist, und entfernt ihn, wenn er dann leer ist;
eine Datei mit Zeitstempel in der Zukunft haelt ihn, Verknuepfungen und Unterordner bleiben unberuehrt. Die drei
Ordner-Aufraeumer laufen auch, wenn die Liste der Personen nicht lesbar ist.

Widerruf an der Markenseite: Lag der Clip nicht in der Ablage dieser `marketing-api`, sagt die Seite das statt
„geloescht“ (`m_widerrufen_anderswo`), und das Log warnt ohne Kennung und Namen. Lag er hier und liess sich nicht
entfernen (auch: eine Verknuepfung an seiner Stelle), sagt sie `m_widerrufen_blieb`, und `video_setup` loggt einen
Fehler (`figur_loeschen_mit_ordner` gibt `ORDNER_ENTFERNT`, `ORDNER_NICHT_HIER` oder `ORDNER_BLIEB`). Die Klasse der
Ausnahme steht nur dabei, wenn das Entfernen eine Ausnahme warf; bei einer Verknuepfung an der Stelle des Ordners und
bei einem Ordner, der ohne Ausnahme liegen blieb, steht ein fester Satz ohne Klasse. Der Satz am Widerruf sagt, dass
fertige Videos bleiben und Videos in Arbeit die schon gebauten Szenen mit der Person behalten.

Vor der Meldung jedes Clips mit Person vermerkt der Arbeiter Kennung und Fassung im Ordner des Auftrags
(`<aid8>\personen.json`, `werkbank_ablage.person_vermerken`); scheitert das, wird die Szene trotzdem gemeldet und
der Auftrag im Gedaechtnis gemerkt (`vermerk_unvollstaendig`, nur bis zum Neustart). Direkt vor dem Zusammenfuegen
vergleicht `_personen_pruefen` den Vermerk (`werkbank_ablage.vermerk_lesen`: fehlt, da oder unlesbar) mit der Liste
der gueltigen Personen (dieselbe Abfrage und Regel wie das stuendliche Aufraeumen) und gibt
`person_widerrufen_f<n>`, sonst `person_ungeprueft_f<n>` bei nicht lesbarer Liste, unlesbarem Vermerk oder
unvollstaendigem Vermerken. Ein Hinweis, der nicht ankommt, geht in `meldungen_offen` und wird in jedem Durchlauf
nachgeholt, bis der Server antwortet. Das ist nur ein Hinweis, das Video wird trotzdem gemeldet. Jeder Durchlauf
frischt den Vermerk der Auftraege aus `arbeit()` auf (`werkbank_ablage.personen_benutzt`); das taegliche Aufraeumen
nimmt ihn erst, wenn 14 Tage lang kein Durchlauf den Auftrag hatte.

Kein Hinweis kommt in vier Faellen: bei einem Widerruf nach dem Zusammenfuegen; wenn der Arbeiter nach einem
gescheiterten Vermerken vor dem Zusammenfuegen neu startet (`vermerk_unvollstaendig` liegt nur im Speicher); wenn ein
Hinweis noch in `meldungen_offen` wartet und der Arbeiter neu startet (auch diese Liste liegt nur im Speicher); und
bei einem Auftrag, den 14 Tage lang kein Durchlauf hatte und der danach zusammengefuegt wird (sein Vermerk ist weg).

Das Formular fuer Personen zeigt die Seite erst, wenn es die Funktion aus Migration 121 gibt
(`video_setup.personen_eingerichtet`).
Zeiten und Rueckweg: `docs/operations/2026-12-24-avatar-lippen-ausrollen.md`.

## Probe nachspielen

```
cd spaces/marketing/video_werkbank && npm ci
ffmpeg -f lavfi -i sine=frequency=440:duration=10 -ar 48000 probe/ton.wav   # der Test legt sie selbst an
python -m pytest spaces/marketing/workers/tests/test_video_rendern.py -q
```
