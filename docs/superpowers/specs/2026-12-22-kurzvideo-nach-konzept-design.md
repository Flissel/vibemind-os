# Kurzvideo nach Konzept: die Abfolge kommt aus dem Konzept (Entwurf, 22.12.2026)

Baut auf `2026-12-22-video-mischform-design.md` auf (Hochformat, Bildszene, Avatar-Szene, Clip-Szene; Zweig
`cc/video-mischform`). Dieser Entwurf beschreibt den Weg, auf dem ein Auftrag diese Bausteine benutzt.

Wortwahl: Der Betreiber sagt „Reel“. In der Werkbank heißt `reel` schon etwas anderes (Auftragsart für das
Bild-Reel des PC-Arbeiters, `api/auftrag.py`, Migration 090). Daten und Code dieses Entwurfs heißen deshalb
`kurzvideo`; in Texten für den Betreiber steht „Reel“.

## Absicht

Das Probevideo der Mischform ist von Hand entstanden: Jemand hat je Satz entschieden, ob Figur, Bild, Folie oder Clip
kommt, die Schlagworte geschrieben und die Bilder ausgesucht. Der Betreiber will, dass genau das aus dem Konzept
kommt, dass Konzepte in Rowboat nach einer Bauanleitung entstehen, und dass die Arbeiter im Marketing sie abarbeiten.
Vor dem Bau soll sichtbar sein, was wann zu sehen ist und was der Agent dafür herstellt.

## Entscheidungen des Betreibers (22.12.)

1. Wann Figur, Bild, Folie oder Bewegtbild kommt, legt das Konzept fest; es ist klar, was der Agent herstellt.
2. Konzepte entstehen in Rowboat über Skills; die Arbeiter im Marketing arbeiten ab.
3. Konzepte entstehen zuerst nur auf Bitte im Chat, nicht von selbst.
4. Weg: Die Abfolge steht Abschnitt für Abschnitt im Konzept; die Werkbank folgt genau.
5. Bezahltes Bewegtbild: Das erste Video entsteht ohne. An der Stelle steht das Startbild still. Bestellt wird erst
   nach seinem Ja je Clip, mit Preis.
6. Bilder: beides. Je Bild nennt das Konzept eine Datei aus einem freigegebenen Ordner oder ein Motiv in Worten; für
   Motive erzeugt der Bild-Arbeiter das Bild lokal.

## Festlegungen des Entwurfs (Vorschlag, vom Betreiber nicht ausdrücklich bestätigt)

- F1: Zuerst nur das Kurzvideo im Hochformat, 20 bis 90 Sekunden. Lange Videos bleiben unverändert.
- F2: Das Konzept nennt je Abschnitt in einem Satz, was gesagt wird. Den Wortlaut schreibt das Textmodell der Werkbank.
- F3: Schlagwort und Unterzeile der Vollbild-Schritte stehen wörtlich im Konzept. Die Felder einer Folie schreibt das
  Textmodell nach dem Hinweis im Konzept.
- F4: Eine Bauanleitung ist in Stufe 1 bis 5 Anleitung für den Rowboat-Agenten und wird nicht per Programm gegen das
  Konzept geprüft. Geprüft werden die festen Grenzen dieses Entwurfs. Grund: Der Betreiber sieht die Abfolge im Konzept
  und gibt sie mit der Übergabe frei.
- F5: Die Auftragsart bleibt `video`; die Form steht in `eingabe.kurzvideo`. Grund: Warteschlange, Prüfseite, Fassungen
  und Rückgabe hängen an `video`, und `reel` ist vergeben. Die Tagesgrenze für Videos gilt damit auch hier.
- F6: Kein Rowboat-Bau in Stufe 1 bis 5. Das Kurzvideo-Konzept ist ein allgemeines Konzept (`"art": "konzept"`) mit dem
  zusätzlichen Schlüssel `kurzvideo`; die App duldet zusätzliche Schlüssel (`readKonzept` in `shared/src/konzept.ts`).
  Die eingebaute Fähigkeit `konzept` und ihre Videokonzept-Seite bleiben unberührt.
- F8: Der Rowboat-Agent sieht die Bildordner der Werkbank nicht (sie liegen am PC des Arbeiters, Rowboat läuft
  woanders). Er schreibt `datei` deshalb nur, wenn der Betreiber die Datei im Gespräch nennt; sonst schreibt er ein
  `motiv`. Eine Liste der Ordner für den Agenten und ein Bildwechsel aus dem Ordner auf der Prüfseite sind nicht Teil
  dieses Entwurfs.
- F7: Bearbeiten nach dem ersten Bau läuft zuerst über die vorhandene Prüfseite. Schreibende Werkzeuge im Chat sind
  Stufe 6 mit eigenem Entwurf (der Marketing-Chat kann die Werkbank heute nur lesen).

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Der Betreiber sagt in Rowboat „Mach ein Reel-Konzept zu <Thema> nach <Bauanleitung>“ und bekommt eine Seite mit einer
  Tabelle: Nr, was gesagt wird, Bildart, was zu sehen ist.
- „Gib das Konzept an die Werkbank“ legt einen Auftrag an; die Werkbank baut daraus von selbst ein erstes Video im
  Hochformat, dessen Bildfolge Schritt für Schritt dem Konzept entspricht.
- Motive werden lokal zu Bildern; Clip-Stellen werden nach Ja je Clip zu Bewegtbild.

Nicht-Ziele (später, je eigener Entwurf): Hintergrund-Agent, der Vorbilder sucht und Konzepte vorschlägt;
Bauanleitung aus einem vermessenen Vorbild erzeugen; Prüfung des Konzepts gegen die Bauanleitung per Programm;
schreibende Chat-Werkzeuge (Stufe 6); Rowboat-Bau (eingebaute Seite, Marke aus der App, Werkzeug ohne Rückfrage,
Sperre in Kanälen); Rückweg-Notiz am Konzept für Kurzvideos; Querformat für Kurzvideos.

Anti-Ziele:
- Nichts Bezahltes ohne Ja des Betreibers je Clip mit gesehenem Preis.
- Die Werkbank ändert die Abfolge des Konzepts nie still. Was nicht geht, ist ein Fehler mit einem Satz, keine Anpassung.
  Einzige Ausnahmen sind die zwei benannten Ersatzbilder unten (Motiv noch ohne Bild, Clip noch nicht bestellt).
- Der Weg langer Videos bleibt in Verhalten und Ausgabe gleich (Vergleichstest der Mischform bleibt grün).
- Öffentliche Repositories: keine Namen von Personen, Marken, Kunden, Preisen, Schlüsseln.

## Stand heute (gelesen am 22.12., Zweig `cc/video-mischform` 336d073b; Sales `feat/stufe-1-fundament` 0f18b14)

- Rowboat: Die Fähigkeit `konzept` schreibt Videokonzepte (3 bis 5 Minuten, 8 bis 15 Szenen, vier Bildarten) und
  übergibt mit dem Werkzeug `video_auftrag_aus_konzept` des Dienstes `rowboat-auftraege`
  (`spaces/rowboat/deploy/headless/auftraege/server.py`). Rowboat lädt weitere Skills aus `<Arbeitsordner>/skills/<name>/SKILL.md`
  ohne Bau (`disk-loader.ts`); der Agent kann Dateien in diesem Ordner lesen.
- Der Dienst liest die Datei, prüft sie mit `konzept_lesen.py` (Nachbau der App-Prüfung, dreimal byte-gleich: Rowboat,
  Sales, Marketing, mit gemeinsamen Vektoren) und schickt sie an Sales `POST /api/auftraege/video`.
- Sales prüft erneut, verwirft unbekannte Felder (`video_konzept.bereinigen`), führt `video_uebergabe` (Doppelschutz,
  höchstens 5 offen) und legt über `auftrag.sales_anlegen('marketing', …, 'video', eingabe)` den Auftrag an. Marke: ohne
  Feld `marke` gilt die Marke des Ladens; mit `marke` nur, wenn sie freigegeben ist.
- Werkbank (`workers/werkbank_arbeiter.py`, am PC): `gliederung_aus_konzept` übernimmt nur `kurz`, `bildart`, `quellen`;
  das Textmodell schreibt Sprechtext und Schritte und darf Vollbild-Vorlagen nicht wählen; alles entscheidet sich im
  Selbstlauf ohne Schalter. Kein Code setzt `szene["format"]` oder `szene["bild_ordner"]`.
- Grenzen 3 bis 5 Minuten, 8 bis 15 Szenen, 35 bis 110 Wörter stehen an mindestens fünf Stellen in drei Repositories.
- Bild-Arbeiter (`workers/bild_worker.py`) erzeugt lokal für Newsletter und Bild-Reel und legt in einen Ordner der
  Marketing-API ab; in die Bildordner der Werkbank schreibt nichts.
- Bewegtbild (`workers/werkbank_hf.py`) kennt nur Übergänge im Querformat, ist seit dem Selbstlauf abgeschaltet und hat
  eine fertige Freigabe je Clip mit gesehenem Preis (`video_hf_entscheiden`, nur über die Seite).

## Wege (erwogen)

- A, Abfolge im Konzept (gewählt): Der Rowboat-Agent schreibt die Abfolge ins Konzept, ein Programm prüft die Grenzen,
  die Werkbank folgt. Der Betreiber sieht vor dem Bau, was kommt. Kostet: neue Konzeptform, eigener Eingang in Sales,
  Kurzform in der Werkbank.
- B, Werkbank verteilt: Das Konzept nennt nur die Bauanleitung, die Werkbank errechnet die Abfolge. Wenig Umbau in
  Rowboat, aber die Abfolge kommt nicht aus dem Konzept und ist erst im Video zu sehen.
- C, Werkbank schlägt vor: wie B, mit Freigabe der errechneten Abfolge vor dem Rendern. Zwei Runden an zwei Orten.

## Festlegungen

### Bauanleitung

Eine Notiz im Wissen: `knowledge/Bauanleitungen/<Name>.md`, mit festen Überschriften: `Wofür`, `Aufbau` (Rollen in
Reihenfolge, z. B. Einstieg, Problem, Beleg, Lösung, Abschluss, je mit Anteil an der Länge), `Bildfolge` (welche Bildart
zu welcher Rolle, Takt des Wechsels in Sekunden), `Bewegtbild` (wo ein Clip lohnt, höchstens wie viele), `Ton`
(Sprechweise, Anrede), `Nicht` (was diese Machart weglässt). Die Überschriften folgen den Abschnitten von `stil.json`
der Arbeit „Video-Skills“ (Zweig `cc/video-skills`, nicht auf master), damit Messwerte eines Vorbilds später hineinpassen.
Mitgeliefert wird eine Bauanleitung als Muster („Erklär-Reel“), abgeleitet aus dem Probevideo der Mischform, ohne Namen.

### Skill `kurzvideo-konzept`

Ordner im Repository `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/` mit `SKILL.md` (Kopf `name`,
`description`) und der Seitenvorlage im Text der `SKILL.md` (wie die eingebaute Fähigkeit es mit ihrer Vorlage tut; so
reicht das Verteilen einer Datei). Inhalt: wann laden („Reel-Konzept“, „Kurzvideo-Konzept“), Bauanleitung im Wissen
suchen und lesen (fehlt sie oder gibt es mehrere passende: fragen), Datenform und Grenzen unten, Seite schreiben
(nur den Datenblock ändern), Übergabe nur auf ausdrückliche Bitte. Die Regeln der Fähigkeit `konzept` für Ort, Größe,
Links und fremde Namen gelten sinngemäß und stehen im Skill noch einmal.

### Kurzvideo-Konzept (Datenblock)

Datei `knowledge/Konzepte/<Name>.html`, Datenblock `rowboat-konzept` mit `"art": "konzept"`, `bezuege` (darin die
Bauanleitung) und:

```json
"kurzvideo": {
  "version": 1,
  "thema": "3 bis 300 Zeichen",
  "zielgruppe": "höchstens 300",
  "bauanleitung": "Bauanleitungen/<Name> oder null",
  "sekunden": 60,
  "hook": "…", "kernaussage": "…", "abschluss": "…",
  "auftrag": null,
  "abschnitte": [
    {"sagt": "ein Satz, was gesagt wird", "bild": "avatar", "schlagwort": "…", "unterzeile": "…"},
    {"sagt": "…", "bild": "bild", "datei": "ordner/pfad.png", "schlagwort": "…"},
    {"sagt": "…", "bild": "bild", "motiv": "was zu sehen ist, in Worten", "schlagwort": "…"},
    {"sagt": "…", "bild": "clip", "motiv": "Startbild in Worten", "bewegung": "was sich bewegt, Kamera", "schlagwort": "…"},
    {"sagt": "…", "bild": "clip", "datei": "ordner/clips/eigener.mp4"},
    {"sagt": "…", "bild": "folie", "folie": "titel", "zeigt": "was die Folie zeigt"}
  ]
}
```

Grenzen (ein Programm prüft sie, je Feld höchstens ein Satz):
- `sekunden` ganze Zahl 20 bis 90; `hook`, `kernaussage`, `abschluss` zusammen höchstens 2.000 Zeichen; `auftrag` wie
  beim Videokonzept (`null` oder 8 Hex-Zeichen).
- `abschnitte`: 6 bis 24, und passend zur Länge: mindestens `ceil(sekunden / 12)`, höchstens `floor(sekunden / 2,5)`
  (ein Abschnitt dauert 2 bis 12 Sekunden). `sagt` 10 bis 200 Zeichen. `bild` ist `avatar`, `bild`, `clip` oder `folie`.
- `avatar`: `schlagwort` (höchstens 28) und `unterzeile` (höchstens 60) freiwillig.
- `bild`: `schlagwort` Pflicht, `unterzeile` freiwillig; genau eines von `datei` (Bild, höchstens 120 Zeichen, Form
  `<ordner>/<pfad>`) und `motiv` (10 bis 300 Zeichen).
- `clip`: entweder `datei` mit Endung `.mp4` (eigener Clip aus einem freigegebenen Ordner, kostet nichts) oder
  Startbild (`datei` als Bild oder `motiv`) plus `bewegung` (10 bis 300 Zeichen). `schlagwort`, `unterzeile` freiwillig.
  Höchstens 3 Clip-Stellen mit `bewegung` je Konzept.
- `folie`: `folie` ist `titel`, `zahl`, `zitat` oder `stichpunkte`; `zeigt` 10 bis 200 Zeichen.
- Unbekannte Schlüssel in `kurzvideo` oder einem Abschnitt sind ein Fehler (damit ein Tippfehler nicht still entfällt).
- Der ganze Datenblock bleibt unter der Grenze der App (20.000 Zeichen).

Die Seite zeichnet aus dem Datenblock: Kopf (Thema, Länge, Bauanleitung als Knopf zur Notiz), Tabelle der Abschnitte,
darunter eine Zeile „<n> Clip-Stellen. Jeder Clip wird erst nach deinem Ja mit Preis bestellt.“ Die Tabelle wird
aus dem Datenblock gezeichnet und steht nicht ein zweites Mal im HTML, damit Seite und Auftrag nicht auseinanderlaufen.
Fest im HTML stehen nur der Titel und ein Absatz mit Thema und Kernaussage; das ist, was die Suche der App findet (sie
liest sichtbaren Text, nicht den Schlüssel `kurzvideo`).

### Prüfprogramm

Ein reines Modul `kurzvideo_lesen.py` (nur Standardbibliothek, ohne Ein- und Ausgabe): `lesen(html)` liefert das Objekt
`kurzvideo` oder einen Satz, `pruefen(objekt)` liefert die Liste der Fehlersätze. Es liegt wie `konzept_lesen.py`
byte-gleich an drei Stellen (Rowboat-Dienst, Sales, Marketing) mit gemeinsamen Vektoren in einer JSON-Datei; ein Test
je Stelle hält die Gleichheit fest. Eine Kopie in TypeScript gibt es nicht, weil die App die Form nicht prüft.

### Übergabe

- Dienst `rowboat-auftraege`: zweites Werkzeug `kurzvideo_auftrag_aus_konzept(pfad, marke=None)`. Pfadprüfung, Lesen
  der Datei, Zeitbudget und Deuten der Antwort wie beim ersten Werkzeug (gemeinsamer Code, nicht kopiert). Es schickt
  `{thema, zielgruppe, sekunden, kurzvideo, pfad, name, marke?}` an Sales `POST /api/auftraege/kurzvideo`.
- `marke`: Der Agent füllt es nur, wenn der Betreiber im Gespräch eine Marke nennt (Kurzname). Sales lässt nur die
  Marke des Ladens und freigegebene Marken zu; die Antwort nennt die Marke, und der Agent sagt sie dem Betreiber.
  (Die App setzt die Marke heute nur für das erste Werkzeug und nur mit einem Rowboat-Bau.)
- Rückfrage: Das Werkzeug steht nicht auf der Liste ohne Rückfrage. Im Chat entscheidet die Rechteprüfung der App
  (sie fragt oder lässt zu); in Kanälen ist es gesperrt; ein Lauf ohne Menschen hängt an der Rechteprüfung. Was einen
  ungewollten Aufruf begrenzt: Doppelschutz und Tagesgrenze in Sales, und nichts daran kostet Geld.
- Sales: neuer Eingang `/api/auftraege/kurzvideo` neben dem bestehenden, mit derselben Anmeldung. Er prüft mit
  `kurzvideo_lesen`, nutzt `video_uebergabe` weiter (Schlüssel über den Inhalt ohne `auftrag`, `pfad`, `name`;
  Doppelschutz, höchstens 5 offen, 24 Stunden) und legt den Auftrag an mit
  `eingabe = {thema, zielgruppe, sekunden, von: "rowboat", kurzvideo: <geprüftes Objekt samt pfad, name, marke>, konzept_sha, uebergabe}`.
  Der bestehende Eingang bleibt Zeichen für Zeichen, wie er ist.
- Antworten und Sätze wie heute (`angelegt` mit Auftragsnummer und Link, sonst ein Satz).

### Werkbank: Kurzform

Erkannt an `eingabe.kurzvideo`. Ein Auftrag ohne dieses Feld läuft wie bisher.

- Gliederung ohne Modell, per Programm: Die Abschnitte werden in Reihenfolge zu Szenen gepackt, `k = ceil(n / 4)`
  Szenen, so gleich groß wie möglich, die vorderen bekommen den Rest; jede Szene hat 2 bis 4 Abschnitte. Dieselbe
  Eingabe ergibt dieselbe Gliederung, Byte für Byte.
- Jede Szene trägt ihre Vorgabe (die Abschnitte samt Feldern) in der Datenbank mit; sie überlebt Rückgabe und neue
  Fassung. Dafür braucht es eine Migration: ein Kennzeichen der Form am Werk und die Vorgabe je Szene. Die Prüfungen der
  langen Form (8 bis 15 Szenen, 35 bis 110 Wörter, 2 bis 8 Sätze; in Datenbank, API und `video_texte`) bleiben
  unverändert und gelten weiter für jedes Werk ohne das Kennzeichen; die Kurzform bekommt daneben eigene Grenzen
  (2 bis 6 Szenen) und verzweigt an diesem Kennzeichen. Nichts Bestehendes wird gelockert. Namen legt der Bauende fest.
- Text: Das Modell schreibt je Abschnitt den Wortlaut (1 bis 2 Sätze, 5 bis 30 Wörter) und für `folie` die Felder der
  Vorlage. Schritte, Vorlagen, `ab_satz`, Schlagworte, Dateien setzt das Programm aus der Vorgabe: `avatar` →
  Vorlage `avatar`, `bild` → `bildszene`, `clip` → `clipszene`, `folie` → die genannte Folienart. Der Sprechtext der
  Szene ist die Folge der Wortlaute. Die Grenzen der langen Form je Szene (35 bis 110 Wörter, 2 bis 8 Sätze) gelten
  hier nicht; es gilt höchstens 110 Wörter je Szene. Belege und Zahlenregel wie heute, Quelle ist der Text des Konzepts.
- Länge: Ziel `sekunden × 2,5` Wörter über alle Abschnitte, verteilt nach Anzahl (durch die Grenze der Abschnittszahl
  liegt das Ziel je Abschnitt immer zwischen 6 und 30 Wörtern); für den Wortlaut des Modells gilt die Grenze je
  Abschnitt, nicht die Summe. Weicht das fertige Video um mehr als
  ein Viertel von `sekunden` ab, steht das als Hinweis am Werk, ohne Neubau.
- Format: jede Szene `format: "hoch"`. Übergänge zwischen Szenen: Schnitt.
- Bilder und eigene Clips aus Ordnern: `datei` (Bild wie `.mp4`) wird gegen die freigegebenen Ordner geprüft, bevor
  Text geschrieben wird. Freigegeben sind die Ordner, die der Arbeiter heute kennt (`WERKBANK_BILD_WURZELN`); sobald
  die Zuteilung je Marke (`video_setup.bild_ordner`, heute nicht angeschlossen) wirkt, gilt sie auch hier. Fehlt die
  Datei oder gibt es keinen freigegebenen Ordner, bleibt der Auftrag mit einem Satz stehen
  („Abschnitt 4: Das Bild <datei> gibt es nicht.“). Ein `motiv` braucht keinen Ordner.
- Ersatzbild 1 (Motiv noch ohne Bild, bis Stufe 3 immer): Der Schritt erscheint als Folie `titel` mit dem Schlagwort.
- Ersatzbild 2 (Clip mit `bewegung`, noch nicht bestellt oder abgelehnt): Der Schritt erscheint als `bildszene` mit dem
  Startbild; gilt für das Startbild Ersatzbild 1, dann dieses.
- Figur: Hat die Marke keine Figur, gilt das Verhalten der Mischform (Schritt als Titel mit Schlagwort).
- Selbstlauf, Prüfseite, Wünsche je Szene, „Ganz neu“, Fassungen: wie heute. Ein Wunsch ändert Wortlaut und
  Folienfelder; die Vorgabe (Bildart, Schlagwort, Datei) ändert er nicht. Die Prüfseite zeigt je Szene die Vorgabe.

### Bilder aus Motiven (Stufe 3)

Für jeden Abschnitt mit `motiv` entsteht ein Bildauftrag (eigene Tabelle oder eigene Art in der bestehenden Reihe des
Bild-Arbeiters, legt der Bauende fest). Der Bild-Arbeiter erzeugt im Hochformat 9:16 (mindestens 864×1536) aus dem Motiv
und der Bildsprache der Marke und legt das Bild so ab, dass der Werkbank-Arbeiter es nur für diesen Auftrag lesen kann.
Das erste Video wartet auf seine Bilder höchstens 20 Minuten; danach baut es mit Ersatzbild 1 und zieht nach, sobald
das Bild da ist (Szene veraltet, neu rendern, Video neu fügen). Läuft der Bilddienst nicht, steht das als Satz am Werk.
Ein Wunsch „anderes Bild“ an einem Schritt erzeugt neu.

### Bewegtbild nach Ja (Stufe 5)

Für jeden Abschnitt `clip` mit `bewegung` entsteht ein Vorschlag in der bestehenden Clip-Tabelle (Art `szene`), sobald
sein Startbild da ist (eine `datei` sofort, ein `motiv` nach dem Erzeugen), mit Preis aus der kostenlosen Preisabfrage.
Sagt der Betreiber Nein, bleibt der Schritt die Bildszene mit dem Startbild; ein neuer Vorschlag für dieselbe Stelle
ist nicht Teil dieses Entwurfs. Freigabe nur über den vorhandenen Weg
(`video_hf_entscheiden`: nur von der Seite, nur mit gesehenem Preis). Nach Ja: Bestellung im Hochformat 9:16, 5 Sekunden,
Startbild und `bewegung`; nach Lieferung wird der Schritt zur `clipszene`, die Szene neu gerendert, das Video neu gefügt.
Übergangsclips bleiben abgeschaltet. Vor dem ersten echten Lauf: Das Bestellprogramm gab am 22.12. bei gelungener
Bestellung keine Auftragsnummer zurück; die Erkennung der Nummer wird an der heutigen Ausgabe geprüft und berichtigt,
und es bleibt dabei, dass nie ein zweites Mal bestellt wird.

## Stufen (je eigener Plan, je eigenes Ausrollen mit Ja des Betreibers je Schritt)

1. Konzept in Rowboat: Skill, Muster-Bauanleitung, Seitenvorlage, `kurzvideo_lesen.py` mit Vektoren. Nach dem Ablegen
   des Skills kann der Betreiber Konzepte schreiben lassen und ansehen. Ohne Übergabe.
2. Werkbank-Kurzform: Migration, Gliederung per Programm, Text nach Vorgabe, Hochformat, Bilder aus Ordnern, beide
   Ersatzbilder. Nachweis ohne Sales: Tests und ein Probelauf, der ein geprüftes `eingabe`-Objekt in eine
   Wegwerf-Datenbank legt und ein Video rendert.
3. Bilder aus Motiven (vor der Übergabe, weil Konzepte nach F8 fast nur Motive tragen und das erste echte Video sonst
   ohne Bilder wäre).
4. Übergabe: zweites Werkzeug im Dienst (dieses Repository) und Eingang in Sales. Sales ist ein eigenes, öffentliches
   Repository; gebaut wird in einem eigenen Arbeitsbaum ab seiner Betriebslinie (`feat/stufe-1-fundament`, gelesen bei
   0f18b14), Dateien unter `sales-mcp/` (`ui_auftraege_api.py`, `video_konzept.py`, `video_uebergabe.py`, die Kopie von
   `konzept_lesen.py` mit ihrem Hash-Test als Muster für die neue Kopie). Reihenfolge beim Ausrollen: erst Werkbank,
   dann Sales, dann Dienst.
5. Bewegtbild nach Ja.
6. Bearbeiten im Chat (eigener Entwurf).

## Fehlerfälle

- Datenblock ungültig oder Grenze verletzt: Der Dienst nennt den ersten Satz, nichts wird angelegt.
- Sales nicht erreichbar, unklare Antwort, Doppel, Tagesgrenze: wie beim ersten Werkzeug.
- Alte Werkbank bekommt einen Kurzvideo-Auftrag (falsche Ausroll-Reihenfolge): darf nicht vorkommen; der Eingang in
  Sales wird erst nach der Werkbank ausgerollt, und die Anleitung prüft das als Schritt.
- Modell liefert für einen Abschnitt keinen oder zu langen Wortlaut: Ablehnung der Szene mit Satz, neuer Versuch wie
  heute; die Vorgabe bleibt.

## Tests

- `kurzvideo_lesen`: Vektoren für jede Grenze, je Feld gültig und ungültig; Gleichheit der drei Kopien.
- Dienst: zweites Werkzeug neben dem ersten (die Tests „genau ein Werkzeug“ werden zu „genau diese zwei“); der Rumpf
  des ersten Werkzeugs bleibt byte-gleich.
- Sales: neuer Eingang, Doppelschutz über beide Formen, bestehender Eingang unverändert.
- Werkbank: Packen der Szenen (deterministisch), Text nach Vorgabe (Vorlagen und Schlagworte kommen nie vom Modell),
  beide Ersatzbilder, Auftrag ohne `kurzvideo` unverändert (Vergleichstest), Migration auf Wegwerf-Datenbank und Probe
  auf der echten Datenbank in einer Transaktion mit ROLLBACK vor dem Ausrollen.
- Ein Probevideo je Stufe ab Stufe 2, im Bild geprüft.

## Offene Punkte für den Betreiber

1. Bearbeiten im Chat: sein Ziel nennt den Chat; dieser Entwurf fängt mit der Prüfseite an (F7).
2. Die Arbeit „Video-Skills“ plant einen eigenen Regie-Agenten für dieselbe Aufgabe. Ob sie daneben weiterläuft,
   entscheidet der Betreiber.
3. Marke: bis zu einem Rowboat-Bau nennt der Agent die Marke nur, wenn der Betreiber sie im Gespräch sagt.
4. Eigene Bilder: nur, wenn der Betreiber die Datei nennt (F8). Will er, dass der Agent selbst aus seinen Ordnern
   wählt, braucht es eine Bildliste für Rowboat als eigene Stufe.

## Dem Bauenden überlassen

Namen von Tabellen, Spalten und Funktionen; Aussehen der Konzeptseite im Rahmen der Regeln für Konzepte; Wortlaut der
Fehlersätze; Schnitt des gemeinsamen Codes im Dienst; wie der Bild-Arbeiter die neue Auftragsreihe führt; genaue
Wortverteilung je Abschnitt innerhalb der Grenzen.
