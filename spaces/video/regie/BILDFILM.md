# Bildfilm: ein Erklärvideo aus deinen eigenen Bildern

Für den Betreiber. Wie ein Lauf allgemein geht (Zugänge, Deckel, Halt, Fachquellen, Umgebung), steht in der
[README](README.md); hier steht, was beim Bildfilm anders ist.

## Was ein Bildfilm ist

Mit `--machart bild` entsteht statt eines Folienfilms ein Bildfilm. Er zeigt in jeder Szene ein einziges Bild, das die
ganze Fläche füllt und langsam größer wird. Die Bilder legst du bereit, das ist der Bestand. Das Programm macht keine
neuen Bilder und bestellt nichts.

Text im Bild gibt es nur als Einblendung, höchstens eine je Szene:

- **Titel:** Titel und Unterzeile, nur in der ersten Szene.
- **Wortreihe:** zwei bis vier Wörter unten im Bild. Jedes wird hell, wenn es gesprochen wird.
- **Tafel:** eine Überschrift und bis zu drei Punkte über dem abgedunkelten, unscharfen Bild. Die Punkte kommen nach
  und nach mit den Sätzen.
- **Keine:** Das Bild steht für sich.

Welches Bild und welche Einblendung eine Szene bekommt, wählt die Regie.

## Grenzen

- 2 bis 4 Minuten, 6 bis 12 Szenen, je Szene 25 bis 80 Wörter in 2 bis 8 Sätzen.
- 2 bis 24 Bilder im Bestand. Zwei Szenen nacheinander zeigen nie dasselbe Bild, sonst darf es wiederkehren.
- **Nimm mindestens drei Bilder.** Mit zweien müssen sie sich von Szene zu Szene abwechseln. Dann steht für jede Szene
  schon fest, welches Bild sie zeigt, auch wenn das andere besser zum Text passt.
- Nicht zusammen mit `--konzept-pfad`, `--foliensatz`, `--credits` oder `--bildweg mcp`. Einschübe und die große Figur
  gibt es nicht; `--nur-folien` brauchst du nicht anzugeben.

## Der Bestand

Ein Ordner mit den Bildern und einer Liste `bestand.json`. Die Bilder liegen direkt in diesem Ordner, ohne Unterordner:

```json
{
  "version": 1,
  "bilder": [
    {"name": "werkbank-weit", "datei": "werkbank-weit.jpg", "zeigt": "Eine Werkbank in einer hellen Werkstatt, von weitem."},
    {"name": "werkbank-nah", "datei": "werkbank-nah.jpg", "zeigt": "Dieselbe Werkbank von nahem, darauf liegt Werkzeug."},
    {"name": "regal", "datei": "regal.png", "zeigt": "Ein Regal mit beschrifteten Kisten."}
  ]
}
```

- `name`: kleine Buchstaben von a bis z, Ziffern und Bindestriche, höchstens 40 Zeichen, kein Bindestrich am Anfang.
  Jeder Name kommt nur einmal vor.
- `datei`: der Dateiname, genau so geschrieben wie im Ordner, mit der Endung .jpg, .jpeg oder .png. Verknüpfungen
  gelten nicht.
- `zeigt`: was auf dem Bild zu sehen ist, in einer Zeile mit höchstens 300 Zeichen.
- Jedes Bild ist ein Querformat nahe 16:9, mindestens 1280 Punkte breit und höchstens 20 MB groß. Der Film hat 1920 ×
  1080 Punkte; kleinere Bilder werden dafür vergrößert.
- Andere Angaben in der Liste sind ein Fehler. Stimmt etwas nicht, beginnt der Lauf nicht und nennt alle Mängel auf
  einmal. Kein Bild fällt still weg.

**Regie und Prüfer sehen die Bilder nie.** Beide lesen nur `name` und `zeigt`. Ist die Beschreibung falsch oder
ungenau, passt am Ende das Bild nicht zum Satz, und niemand merkt es. Das Programm prüft nur die Form der Bilder, nicht
ihren Inhalt. Sieh dir den fertigen Film darum selbst an. Im Bericht steht zum Aussehen immer „nicht geprüft“.

**Lass den Ordner unverändert, bis der Film fertig ist, auch der vertonte.** Mit dem ersten Start stehen Bilder und
Beschreibungen fest. Ändert sich danach etwas, kommt ein Bild dazu oder fehlt eines, hält der Lauf beim nächsten Start
und nennt die betroffenen Namen. Passiert es, während gebaut wird, hält er bei diesem Bild und nennt es. Stell dann den
alten Bestand wieder her und nimm `fortsetzen`, oder leg einen neuen Lauf an. Die Reihenfolge in der Liste ist egal.

## Von `neu` bis `fortsetzen`

Alle Befehle laufen in der Wurzel des Repositorys. Zuerst trocken: Das kostet nichts, die Texte sind Muster, aber deine
Bilder, die Schrift und alle Einblendungen sind echt.

```text
# Trockenlauf
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant firma-a --thema "Wie eine Übergabe gelingt" --zielgruppe "Teams im Schichtbetrieb" --minuten 2 --machart bild --bestand <ordner>
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --trocken
# Echter Lauf: kostet Aufrufe. Er hält nach dem Konzept, damit du es lesen und ändern kannst
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant firma-a --thema "Wie eine Übergabe gelingt" --zielgruppe "Teams im Schichtbetrieb" --minuten 3 --machart bild --bestand <ordner> --halt-nach-konzept
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
python -m spaces.video.regie.werkzeuge.ablauf stand <kennung>
python -m spaces.video.regie.werkzeuge.ablauf fortsetzen <kennung> --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
# Nur aus geprüften Fachquellen, mit anderem Ton als sonst bei der Marke
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant firma-a --thema "Wie eine Übergabe gelingt" --zielgruppe "Teams im Schichtbetrieb" --minuten 3 --machart bild --bestand <ordner> --fachquelle Fachquellen/<datei>.md --steuerung ton=nuechtern --steuerung anrede=sie
# Den fertigen stummen Film vertonen
python -m spaces.video.regie.werkzeuge.ablauf vertonen <kennung>
python -m spaces.video.regie.werkzeuge.ablauf starten <neue-kennung> --nur-bauen --mit-kosten
```

`neu` legt nur an und nennt die Kennung und die höchste Zahl der Aufrufe. Ein Trockenlauf lässt sich nicht in einen
echten verwandeln und nicht vertonen; leg dafür einen neuen Lauf an. Trocken hat der Film immer sechs Szenen, egal wie
viele Minuten du angibst, und zeigt nur die ersten sechs Bilder deiner Liste. Auch `vertonen` legt nur an: Es entsteht
ein neuer Lauf mit eigener Kennung, und die gehört in den Befehl danach. Der stumme Film bleibt, wie er ist.

**Stimme.** Ohne weitere Angabe ist der Film stumm. Erst wird der Ton aller Szenen gemacht, dann kommen die Bilder
dazu. Gibt der Prüfer eine Szene zurück, wird sie nachgebessert. Bleibt dabei ihr Sprechtext Wort für Wort gleich, gilt
ihr Ton weiter, und nur das Bild entsteht neu. Ändert er sich, wird sie noch einmal gesprochen; mit einer bezahlten
Stimme kostet das. Sparsamer ist es, den Film stumm fertig zu machen und ihn dann zu vertonen: Dabei ändert sich kein
Text mehr.

- **Lass die Umgebungsvariable `WERKBANK_STIMME` zwischen einem Halt und `fortsetzen` gleich.** Schaltest du sie auf
  elevenlabs um oder davon weg, gilt der abgelegte Ton nicht mehr: Jede Szene, deren Clip noch fehlt, wird noch einmal
  gesprochen und mit einer bezahlten Stimme noch einmal bezahlt.
- **Hält der Lauf, weil der abgelegte Ton zu kurz ist,** nennt der Satz die Datei, `szenen/s<nr>-r<runde>/ton.wav`.
  Lösche im Ordner des Laufs nur diese und nimm `fortsetzen`. Dann wird diese eine Szene noch einmal gesprochen, mit
  einer bezahlten Stimme kostet das. Liegt aus der ersten Runde noch ganzer Ton zum selben Text da, gilt der.

## Ton und Aufbau: `--steuerung`

Mit `--steuerung` und einem Paar aus Feld und Wert legst du fest, wie der Film spricht, je Feld einmal:

```text
vorwissen     laie, praktiker, fachperson
ziel          neugier, entscheiden, lernen, handeln
ton           locker, freundlich_sachlich, nuechtern
anrede        du, sie
humor         keiner, leicht, deutlich
spannung      ruhig, mittel, aufregend
erzaehlform   erklaerung, fallgeschichte, frage_antwort, schritt_fuer_schritt
belege        unterlagen, quelle_nennen
```

- Dein Wert geht dem Wert der Marke vor. Die Marke nennt ihre Werte im Kopf ihrer Marke.md.
- Ist auch nur ein Feld gesetzt, gilt für jedes Feld ein Wert. Was weder du noch die Marke nennen, ist dann: laie,
  entscheiden, freundlich_sachlich, sie, leicht, mittel, erklaerung, unterlagen. Ist gar nichts gesetzt, gilt die
  Schreibvorgabe des Hauses ohne diese Felder.
- **Ist die Umgebungsvariable ROWBOAT_WISSEN_ORDNER gesetzt, fehlen die Werte der Marke.** Die Regie sucht die Marke.md
  dann trotzdem im gewohnten Ordner von Rowboat. Heute gelten in diesem Fall nur die Schalter: Gib jedes Feld, auf das
  es ankommt, mit `--steuerung` an.

## Skill und Stilvorlage

Von einem Video-Skill gilt im Bildfilm nur seine Anleitung, also wie erzählt wird. Sein Bauplan und sein Aussehen sind
für Folien gemacht und wirken nicht. Ein Skill geht nur, wenn seine `stil.json` eine Stilvorlage trägt, das Feld
`bildstil`:

```json
{"bildstil": {
  "name": "werkstatt-hell",
  "bild_rahmen": "Ruhiges Foto einer Werkstatt, Tageslicht von links, gedeckte Farben.",
  "clip_rahmen": "Langsame, gerade Kamerafahrt, sonst bewegt sich nichts.",
  "verbote": ["Schrift im Bild", "Gesichter"],
  "dunkel": false
}}
```

- `name` hat 3 bis 40 Zeichen wie oben. `bild_rahmen` hat 20 bis 600 Zeichen, `clip_rahmen` 20 bis 400, beide ohne
  Umbruch. `verbote` hat höchstens 8 Einträge mit je höchstens 80 Zeichen. Freiwillig sind `clip_nutzen_s` (1 bis 15)
  und `vorlage_pruefsumme`.
- **Was sie heute tut:** Das Programm prüft ihre Form und legt sie zum Lauf. An deinen Bildern ändert sie nichts. Erst
  wenn neue Bilder entstehen können, bestimmt sie deren Aussehen.
- Ändert sich `stil.json`, gelten Freigabe und Bildprüfung des Skills nicht mehr. Beides muss neu gemacht werden.

Was geschieht, wenn mit dem Skill etwas nicht stimmt:

- **Keine Stilvorlage:** Hast du den Skill mit `--skill` oder über `--art` gewählt, hält der Lauf und sagt es. Ebenso,
  wenn ein Muster aus `zuordnung.json` ihn über das Thema gewählt hat. Dann hilft ein anderer `--skill`, eine
  Stilvorlage in diesem Skill oder eine Änderung am Muster. War es nur der Standard-Skill der Marke, fällt er weg: Der
  Film entsteht ohne Skill, und ein Hinweis nennt den Grund.
- **Keine bestandene Bildprüfung für diese Marke:** Hast du den Skill genannt oder hat ein Muster ihn gewählt, hält der
  Lauf; der Standard-Skill der Marke fällt auch hier mit Hinweis weg. Passt nur die Art aus `--art`, hält ein Skill
  dieser Marke den Lauf, ein Skill von `allgemein` wird übergangen. Ein Bildfilm lässt die Prüfung nicht selbst laufen,
  ein Folienfilm schon. Leg mit diesem Skill einen Folienfilm der Marke an und starte ihn, am billigsten mit
  `--trocken`. Bei einem Entwurf gehört zu `neu` auch `--auch-entwurf`. Danach geht der Bildfilm. Ist der Skill in der
  Prüfung durchgefallen, hilft nur: den Skill ändern oder einen anderen nennen.
- **Die Auswahl ändert sich unterwegs:** Steht die Gliederung und würde das Programm jetzt einen anderen Skill nehmen,
  oder hat sich der Skill geändert, hält der Lauf. Dann brauchst du einen neuen.

## Was am Ende da ist

- **Ohne Fachquellen:** `video.mp4`, bei einem Skill im Entwurf (`--auch-entwurf`) `probe-video.mp4`, und `bericht.md`.
  Der Bericht nennt die Machart und wie viele deiner Bilder zu sehen sind.
- **Werkbuch der Marke:** Was der Prüfer aus einem Bildfilm lernt und was du mit `urteil` dazu schreibst, bekommen nur
  spätere Bildfilme zu lesen, nie ein Folienfilm. Ein Bildfilm liest auch die Einträge aus Folienfilmen.
- **Mit `--fachquelle`:** Dazu kommt `quellenblatt.md` für die Fachperson. Es nennt je Szene jeden Satz, jeden Text der
  Einblendung und das Bild mit deiner Beschreibung. Ob das Bild fachlich stimmt, muss die Fachperson selbst ansehen.
- **Aufdruck:** Ein Film aus Fachquellen trägt von Anfang bis Ende unten links „Entwurf · fachlich nicht geprüft“. Er
  heißt: Das Programm hat bei den Aussagen Fundstelle, Wortlaut und Zahlen mit den Quellen verglichen, nicht den Sinn,
  und keine Fachperson hat den Film freigegeben. Der Aufdruck lässt sich nicht abschalten.
- **Quellenkarte:** Danach folgen fünf Sekunden ohne Ton mit den Quellen, etwa „Muster GmbH (2024): Leitfaden Beispiel
  2024“. Eine Quelle bekommt höchstens zwei Zeilen. Reicht das nicht, werden Herausgeber und Titel je nach einem ganzen
  Wort mit „…“ gekürzt; vollständig stehen sie im Quellenblatt. Vom Feld `herausgeber` zeigt die Karte nur den ersten
  Satz, also bis zu einem Punkt, nach dem ein Leerzeichen und ein Großbuchstabe folgen. Gängige Abkürzungen erkennt
  sie. Bei mehr als sechs Quellen stehen fünf da, und die letzte Zeile sagt, wie viele fehlen.
- **Schrift:** Einen anderen Zeichensatz nennst du in der Umgebungsvariable `VIDEO_REGIE_SCHRIFT` als Pfad einer
  Schriftdatei. Sonst nimmt das Programm Segoe UI oder DejaVu Sans, was es findet.
- **Titel auf sehr hellen Bildern sind schwächer lesbar.** Prüf das im Trockenlauf: Dort bekommt Szene 1 mit dem Titel
  das erste Bild deiner Liste. Die nächsten folgen der Reihe nach bis zum sechsten; spätere Bilder zeigt er nicht.

## Was erst später kommt

- **Stufe 3:** neue Bilder, die zur Stilvorlage passen, und Bildpaare, bei denen im Bild etwas erscheint.
- **Stufe 4:** Clips.
- **Stufe 5:** die Freigabe durch die Fachperson auf der Prüfseite und danach der Film ohne Aufdruck.
- **Stufe 6:** ein Bildfilm aus einem Konzept in Rowboat. Bis dahin startet er nur mit den Befehlen oben.
