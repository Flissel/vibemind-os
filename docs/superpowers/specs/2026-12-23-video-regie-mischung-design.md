# Video-Regie: Mischung aus Folien, Bildern, Clips und Figur

Stand 23.12.2026. Auftrag des Betreibers nach einer Probe von Hand: „Ja, einbauen“. Sein Einwand davor: Die Filme
bestehen nur aus Folien. Eine Obergrenze für Kosten hat er noch nicht genannt; bis dahin wird nichts Bezahltes bestellt.

## Ziel

Die Regie baut ihre Erklärvideos künftig als Mischung: höchstens gut die Hälfte Folien, dazu Vollbilder, wenige kurze
Clips und die große Figur. Bilder und Clips beschafft das Programm, prüft sie und hält eine Obergrenze je Film ein.

Nicht Teil davon: das Freischalten der Vollbild-Vorlagen für Skills (`grenzen.VORLAGEN` bleibt), Änderungen an
`spaces/marketing`, Musik, Bilder für den Prüfer, ein echter Lauf.

## Wege

1. **Vollbilder als normale Vorlagen freischalten.** Bauplan, Schema, Stilblatt und die 29 Probefolien der Skills
   müssten mit, und jede bisherige Freigabe verfiele. Fällt ein Bild aus, fehlt der Szene ein Schritt.
2. **Mischung als zweite Schicht über den Folien (gewählt).** Die Regie schreibt ihre Folien wie bisher und legt je
   Szene Einschübe darüber. Fehlt ein Bild oder besteht es nicht, läuft die Folie darunter einfach weiter. Skills,
   Bauplan, Freigaben und alte Läufe bleiben, wie sie sind.
3. **Das Programm wählt Motive selbst.** Kein Wissen über den Inhalt, beliebige Bilder. Verworfen.

## Einschübe

Eine Szene trägt neben `bild` das Feld `mischung`, eine Liste mit 1 bis 3 Einschüben:

`{"ab_satz": 0, "art": "bild|clip|figur", "motiv": "…", "bewegung": "…", "schlagwort": "…", "unterzeile": "…"}`

- Ein Einschub gilt ab seinem Satz bis zum nächsten Schritt, Folie oder Einschub. Beginnt er am selben Satz wie eine
  Folie, ersetzt er sie.
- `motiv` (bild, clip): englische Bildbeschreibung, 20 bis 400 Zeichen; `bewegung` (nur clip): was sich bewegt, 10 bis
  300 Zeichen; `schlagwort` 1 bis 28 Zeichen, `unterzeile` freiwillig bis 60, beide ohne Ziffern (Zahlen gehören mit
  Beleg auf eine Folie). Steuerzeichen und unbekannte Felder sind Fehler.
- Je Szene höchstens eine Figur und ein Clip, im Video höchstens zwei Clips. Figur nur, wenn die Marke eine hat.
- Szene 1 beginnt mit einem Bild oder Clip: Der Einstieg entscheidet.
- Folien tragen je Szene höchstens 55 % der Wörter; mindestens eine Folie bleibt sichtbar.
- Jeder Schritt der gemischten Szene trägt mindestens 5 Wörter, ein Clip höchstens 18 (rund 7 Sekunden).
- Die Figur trägt ebenfalls höchstens 18 Wörter: Sie steht still, und länger wäre sie nur die Folie unter anderem Namen.
  Sie sitzt auf dem letzten Satz, oder gleich nach ihr beginnt ein Bild oder eine Folie.
- Kein Motiv kommt im Video zweimal vor.
- Die gemischte Szene besteht dieselbe Prüfung wie jede andere (`video_slides.bild_pruefen`), auch ohne Einschübe.

Verstöße sind Ablehnungen der Szene wie bisher. Ohne Mischung (alte Läufe, `--nur-folien`) gibt es das Feld nicht.

## Beschaffen

Vor dem Bauen einer Runde beschafft das Programm alles, was offene Szenen brauchen, Clips zuerst. Je Motiv:

1. **Bezahlt**, wenn der Lauf eine Obergrenze hat und der abgefragte Preis in den Rest passt.
2. Sonst **lokal** über die Bilderzeugung am PC, wenn sie läuft. Sie wird nie gestartet und nie gestoppt, danach wird
   nur ihr Speicher freigegeben. Clips gibt es lokal nicht: Dort steht das Startbild als Bild.
3. Sonst bleibt die Folie.

Regeln für Geld:

- Vorgabe der Obergrenze ist 0. `--credits N` (0 bis 100) bei `neu` setzt sie; bezahlt wird nur mit `--mit-kosten`.
- Jede Bestellung steht mit Preis im Bestellbuch (`medien/bestellbuch.json`), bevor sie abgeht. Steht sie dort, wird sie
  nie ein zweites Mal abgeschickt. Ohne Auftragsnummer wird nur gesucht.
- Als ausgegeben zählt jede Bestellung, von der nicht sicher ist, dass sie nie abging. Verworfene Bilder zählen mit.
- Eine neue Runde nach dem Prüfer benutzt vorhandene Motive weiter. `vertonen` übernimmt sie samt Bestellbuch.
- Der Trockenlauf bestellt nichts und ruft kein Modell; er zeichnet Musterbilder selbst.

## Bildprüfung

Kein Bild und kein Clip kommt ohne bestandene Prüfung ins Video. Alles läuft am PC, ohne Sprachmodell:

- **Form:** lesbar, Querformat nahe 16:9, mindestens 1280 breit, nicht einfarbig; danach auf 1920 × 1080 gebracht.
- **Schrift:** Die Texterkennung von Windows liest das Bild. Ab zwei Buchstaben oder Ziffern in Folge fällt es durch.
  Gemessen an den zehn Bildern der Probe: kein Fehlalarm, 19 von 20 künstlich beschrifteten erkannt.
- **Motiv:** Das vorhandene Messmodell (CLIP) vergleicht Bild und Motiv; unter 0,23 fällt es durch. Gemessen: richtige
  Motive 0,254 bis 0,333. Schrift erkennt es nicht, dafür ist die Texterkennung da.
- **Doppelt:** fast gleiche Bilder im selben Lauf fallen durch.
- **Clip:** mindestens 4,5 Sekunden, Querformat, bewegt sich, keine Schrift am Anfang, in der Mitte und am Ende.

Kann die Prüfung selbst nicht laufen, wird nichts beschafft und nichts bestellt, und der Bericht sagt es. Fällt ein Bild
durch, gibt es genau einen zweiten Versuch, danach bleibt die Folie. Das Schlagwort ist immer lesbar: Es steht weiß auf
dem festen dunklen Streifen der Werkbank, selbst über einem weißen Bild rund 9 zu 1.

Was die Prüfung nicht sieht: verzerrte Hände oder Gesichter, Geschmack, ein Motiv, das nur ungefähr passt. Darum bleibt
der Betreiber der letzte Blick.

## Bericht

Anteile in Sekunden (Folien, Bilder, Clips, Figur), Zahl der Bilder und Clips je Weg, Credits ausgegeben und Obergrenze,
dazu jeder Einschub, der entfiel, mit seinem Grund.

## Offen beim Betreiber

Die Obergrenze je Film. Empfehlung: 40 Credits, das entspricht der Probe (zehn Bilder, zwei Clips, 37,5 Credits). Mit
seiner Zahl entfällt der Klick je Clip aus dem Entwurf vom 16.12.; ohne sie bleibt es bei Bildern vom PC.
