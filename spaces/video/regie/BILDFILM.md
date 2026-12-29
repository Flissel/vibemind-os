# Bildfilm: ein Erklärvideo aus Bildern

Für den Betreiber. Wie ein Lauf allgemein geht (Zugänge, Deckel, Halt, Fachquellen, Umgebung), steht in der
[README](README.md); hier steht, was beim Bildfilm anders ist.

## Was ein Bildfilm ist

Mit `--machart bild` entsteht statt eines Folienfilms ein Bildfilm. In jeder Szene füllt ein Bild die ganze Fläche und
wird langsam größer. Oder zwei Bilder werden zum Bildpaar: Während gesprochen wird, erscheint im ersten, was im zweiten
dazukommt. Die Bilder haben zwei Quellen:

- **Der Bestand:** eigene Bilder, die du bereitlegst. Sie kosten nichts.
- **Bestellte Bilder:** Die Regie beschreibt ein Bild mit einem Text, und der Bilddienst macht es. Das geht nur mit
  `--credits` und kostet Geld. Ohne `--credits` bestellt das Programm nichts.

Beides geht auch in einem Film.

Text im Bild gibt es nur als Einblendung, höchstens eine je Szene:

- **Titel:** Titel und Unterzeile, nur in der ersten Szene.
- **Wortreihe:** zwei bis vier Wörter unten im Bild. Jedes wird hell, wenn es gesprochen wird.
- **Tafel:** eine Überschrift und bis zu drei Punkte über dem abgedunkelten, unscharfen Bild. Die Punkte kommen nach
  und nach mit den Sätzen.
- **Keine:** Das Bild steht für sich.

Welches Bild, welche Bewegung und welche Einblendung eine Szene bekommt, wählt die Regie.

## Grenzen

- 2 bis 4 Minuten, 6 bis 12 Szenen, je Szene 25 bis 80 Wörter in 2 bis 8 Sätzen.
- **Meist liegt die Obergrenze je Szene unter 80 Wörtern,** damit der Film nicht länger wird als bestellt. Das Programm
  teilt die Wörter für deine Minuten (150 je Minute) auf die Szenen auf und lässt je Szene ein Fünftel mehr zu. Bei 2
  Minuten und 7 Szenen sind das etwa 43 und höchstens 52 Wörter. Eine längere Szene muss die Regie kürzen.
- 2 bis 24 Bilder im Bestand; mit `--credits` geht es auch ganz ohne. Zwei Szenen nacheinander zeigen nie dasselbe Bild,
  sonst darf es wiederkehren.
- **Nimm mindestens drei Bilder, wenn du nichts bestellst.** Mit zweien müssen sie sich von Szene zu Szene abwechseln.
  Dann steht für jede Szene schon fest, welches Bild sie zeigt, auch wenn das andere besser zum Text passt.
- Nicht zusammen mit `--konzept-pfad`, `--foliensatz` oder `--bildweg mcp`. Einschübe und die große Figur gibt es nicht;
  `--nur-folien` brauchst du nicht anzugeben.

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

## Neue Bilder bestellen: `--credits` und `--vorlage`

**Noch hat niemand so ein Bild bestellt.** Belegt ist nur: Das Programm des Bilddienstes nennt in seiner Hilfe einen
Schalter für Vorlagenbilder (--image-references). Ob das Bildmodell sie so annimmt und wie gut die Bilder zueinander
passen, zeigt erst der erste bezahlte Film. Fang darum mit einer kleinen Obergrenze an.

- **Motiv als Text:** Die Regie beschreibt auf Englisch, was zu sehen ist. Hast du auch einen Bestand, nimmt sie daraus,
  was zum Satz passt, und beschreibt nur den Rest. Schrift im Bild ist nicht erlaubt.
- **Vorlage:** das Bild, dem alle bestellten im Aussehen folgen. Ohne weitere Angabe ist es das erste bestellte Bild des
  Films: Es wird allein bestellt und geprüft, und jedes weitere geht mit ihm als Muster zum Bilddienst. Mit
  `--vorlage <datei>` gibst du bei `neu` ein eigenes vor. Es muss dieselbe Form haben wie die Bilder im Bestand, und
  auch diese Datei bleibt unverändert, bis der Film fertig ist. Dein eigenes erscheint im Film nur als Ersatzbild.
- **Bezug auf eine frühere Szene:** Soll ein Bild das einer früheren Szene sein, in dem sich nur etwas ändert, nennt die
  Regie deren Nummer im Feld `bezug_auf_szene`. Ihr Text beschreibt dann nur die Änderung, und als Muster geht das Bild
  jener Szene mit. So entstehen die Bilder für ein Bildpaar.

**Was es kostet und was es begrenzt**

- `--credits` ist die Obergrenze (bis 100) für den Film mit allen Vertonungen. `starten` und `fortsetzen` gehen dann nur
  mit `--mit-kosten`, sonst halten sie vor jeder Arbeit.
- Vor jeder Bestellung fragt das Programm den Preis und bestellt nur, wenn er noch in die Obergrenze passt. Ein Bild
  kostete zuletzt 2 Credits. Je Motiv gibt es höchstens zwei Versuche; zwölf bestellte Bilder kosten also 24, mit
  lauter zweiten Versuchen 48 Credits.
- **Nach der Prüfung kann mehr dazukommen.** Gibt der Prüfer eine Szene zurück und die Regie schreibt ein neues Motiv,
  hat es wieder bis zu zwei Versuche, und das alte Bild bleibt bezahlt. Über die Obergrenze geht es auch dann nie.
- Den zweiten Versuch gibt es nur, wenn das erste Bild da ist und in der Prüfung durchfällt. Konnte der Dienst einen
  Auftrag nicht erfüllen oder ist offen, ob er ankam, wird dieser Text im ganzen Film nie noch einmal bestellt.
- **Auch ein durchgefallenes Bild ist bezahlt.** Das Programm misst Größe, Schrift und Nähe zum Motiv. Den zweiten
  Versuch vergleicht es außerdem mit dem ersten und lehnt ihn als doppelt ab, wenn beide fast gleich aussehen. Das kann
  auch ein brauchbares Bild treffen, am ehesten bei dunklen Bildern und bei kleinen Änderungen an einem früheren.
- Bleibt das Motiv einer zurückgegebenen Szene gleich, kostet ihr Bild nicht noch einmal. Anders bei einem Bild mit
  Bezug: Zeigt die frühere Szene jetzt ein anderes Bild, wird auch dieses neu bestellt und bezahlt, selbst wenn sein
  Text gleich bleibt.
- Ein neuer Lauf bezahlt alle Aufrufe und alle bestellten Bilder von vorn. Nur `vertonen` übernimmt, was da ist.

Was ein bestelltes Bild wirklich zeigt, hat niemand angesehen, auch der Prüfer nicht: Er liest nur den Motivtext. Bei
einem Bild mit Bezug entfällt auch der Vergleich mit dem Text. Sieh dir jedes Bild selbst an, bevor der Film den Rechner
verlässt.

**Wann der Lauf hält, statt weiterzubauen**

- **Beim Start,** wenn das Programm des Bilddienstes keine Vorlagenbilder annimmt oder nicht antwortet oder wenn die
  Bildprüfung hier nicht laufen kann. Der Satz nennt, was fehlt. Bei einem neuen Lauf ist bis dahin nichts bezahlt und
  kein Modell gefragt.
- **„Das erste Bild des Films, seine Vorlage, gibt es nicht“:** Es fiel zweimal durch, der Auftrag scheiterte, oder die
  Obergrenze reicht nicht. Ohne Vorlage passen die übrigen nicht zusammen, darum wird nichts weiter bestellt. Es hilft
  ein neuer Lauf, mit mehr Credits oder mit einem eigenen Bild als `--vorlage`. Nennt der Satz diesen Ausweg nicht, kann
  `fortsetzen` noch helfen.
- **„Das erste Bild des Films, seine Vorlage, ist bestellt, aber nicht zu finden“:** Der Dienst nannte keine Nummer, und
  in seiner Liste steht der Auftrag nicht. `fortsetzen` sieht nur wieder nach. Taucht er nicht auf, hilft ein neuer
  Lauf, wahlweise mit `--vorlage`.
- **„Bestellt und noch nicht da“:** Nimm später `fortsetzen`. Es sieht nur nach und bestellt nichts davon noch einmal.
  Kommt das Bild nie, hilft ein neuer Lauf.
- **„Nicht jedes Bild ließ sich bestellen“:** Der Dienst nannte keinen Preis oder nahm die Bestellung nicht an, der
  Schalter `--mit-kosten` fehlte, oder das Bestellbuch einer anderen Fassung ist gerade nicht lesbar. `fortsetzen`
  versucht es noch einmal. Bleibt es beim Preis oder bei der Bestellung, prüf das Programm des Bilddienstes und seine
  Anmeldung. Ist dort alles in Ordnung, hilft nur ein neuer Lauf: Von selbst nimmt das Programm hier kein Ersatzbild.

**Ersatzbild.** Fehlt ein anderes Bild als die Vorlage endgültig, wird der Film trotzdem fertig, und die Szene zeigt ein
Ersatzbild: bei einem Bezug das Bild jener früheren Szene, sonst die Vorlage. Das geschieht, wenn der Auftrag
scheiterte, beide Versuche durchfielen, der Rest der Obergrenze nicht reicht oder ein Auftrag beim Dienst nicht zu
finden ist. Fehlt die Vorlage selbst, hält der Lauf, siehe oben. Bericht und Quellenblatt nennen es „Ersatzbild“ und
sagen, warum. `fortsetzen` holt in einem fertigen Film nichts nach; dafür brauchst du einen neuen Lauf.

## Bildpaar: Im Bild erscheint etwas

Eine Szene mit Bildpaar beginnt mit dem Bild einer früheren Szene (`bezug_auf_szene`) und endet mit ihrem eigenen. Beide
müssen dieselbe Einstellung zeigen und sich nur in dem unterscheiden, was dazukommt. Das geht mit zwei Bildern aus dem
Bestand oder mit einem bestellten, das nur eine Änderung beschreibt. Zwei eigene Bilder soll die Regie nur nehmen, wenn
aus `zeigt` hervorgeht, dass sie zusammengehören. Schreib es darum hinein, etwa: „Dasselbe Regal in derselben Ansicht,
jetzt mit zwei Lampen.“

- **`erscheinen`:** Eine bis sechs Stellen kommen nacheinander, je Satz eine.
- **`ausbreiten`:** Die Änderung wächst als Ganzes, von ihrer deutlichsten Stelle aus oder von einer Seite. Beginnt sie
  an der Stelle, kann der Rest mit dem nächsten Satz von einer Seite kommen und ein heller Schein mitlaufen.

Wo sich etwas ändert, findet das Programm selbst. Dafür gilt, gemessen im fertigen Bild von 1920 × 1080 Punkten:

- **Eine Stelle ist eine kleine Fläche,** bis etwa 80 Punkte breit. Von einer größeren erscheint erst die Mitte, der
  Rest am Schluss. Für große Flächen ist `ausbreiten` da.
- **Lass zwischen zwei Stellen Abstand.** Liegen ihre Mitten näher als etwa 115 Punkte, können sie zu einer verschmelzen
  oder etwas versetzt erscheinen. Bleiben dann weniger Stellen übrig als verlangt, gibt es kein Bildpaar.

**Rückfall:** Passen die Bilder nicht aufeinander, unterscheiden sie sich kaum oder ist eines davon nur ein Ersatzbild,
zeigt die Szene nur ein Bild, das langsam größer wird. Der Film wird fertig, und der Bericht nennt Szene und Grund.

Zwei eigene Bilder probierst du ohne Lauf aus. Das kostet nichts; je Sekunde Film rechnet es etwa zwei bis vier Sekunden
und braucht rund 1 GB freien Speicher. Die Zieldatei darf es noch nicht geben, ihr Ordner muss da sein:

```text
python -m spaces.video.regie.werkzeuge.bildpaar <bild-a> <bild-b> <ziel.mp4> --form erscheinen --zeiten 1.5,3,4.5 --dauer 8
python -m spaces.video.regie.werkzeuge.bildpaar <bild-a> <bild-b> <ziel.mp4> --form ausbreiten --zeiten 1.5,4 --dauer 8 --von punkt --dann rechts --licht
```

`--zeiten` nennt in Sekunden, wann jede Stelle kommt. Trifft das Programm sie nicht, gibst du sie mit `--orte` selbst
an, bei `ausbreiten` den Anfang mit `--ursprung`. In einem Lauf gibt es diese Angaben nicht.

## Von `neu` bis `fortsetzen`

Alle Befehle laufen in der Wurzel des Repositorys. Zuerst trocken: Das kostet nichts, auch mit `--credits` nicht. Die
Texte sind Muster, aber deine Bilder, die Schrift, alle Einblendungen und das Bildpaar sind echt gerechnet.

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
# Mit bestellten Bildern: kostet Aufrufe und Credits. Ohne --bestand ist jedes Bild bestellt
python -m spaces.video.regie.werkzeuge.ablauf neu --mandant firma-a --thema "Wie eine Übergabe gelingt" --zielgruppe "Teams im Schichtbetrieb" --minuten 2 --machart bild --bestand <ordner> --credits 20 --vorlage <datei> --halt-nach-konzept
python -m spaces.video.regie.werkzeuge.ablauf starten <kennung> --mit-kosten --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
python -m spaces.video.regie.werkzeuge.ablauf fortsetzen <kennung> --mit-kosten --zugang-regie <adresse> --zugang-pruefer <adresse> --budget <skript>
# Den fertigen stummen Film vertonen
python -m spaces.video.regie.werkzeuge.ablauf vertonen <kennung>
python -m spaces.video.regie.werkzeuge.ablauf starten <neue-kennung> --nur-bauen --mit-kosten
```

`neu` legt nur an und nennt die Kennung und die höchste Zahl der Aufrufe. Ein Trockenlauf lässt sich nicht in einen
echten verwandeln und nicht vertonen; leg dafür einen neuen Lauf an. Trocken hat der Film immer sechs Szenen, egal wie
viele Minuten du angibst, und zeigt nur die ersten sechs Bilder deiner Liste. Mit `--credits` stehen in den Szenen 1, 3
und 4 gezeichnete Musterbilder statt deiner, ohne Bestand in allen, und Szene 4 ist ein Bildpaar. Auch `vertonen` legt
nur an: Es entsteht ein neuer Lauf mit eigener Kennung, und die gehört in den Befehl danach. Der stumme Film bleibt, wie
er ist. Bestellte Bilder nimmt die Vertonung mit und bezahlt sie nicht noch einmal; Bildpaare rechnet sie neu, passend
zur Stimme.

**Stimme.** Ohne weitere Angabe ist der Film stumm. Erst wird der Ton aller Szenen gemacht, dann kommen die Bilder dazu.
Fehlt danach die Vorlage endgültig, macht der neue Lauf auch den Ton neu, und mit einer bezahlten Stimme kostet der dann
noch einmal. Gibt der Prüfer eine Szene zurück, wird sie nachgebessert. Bleibt dabei ihr Sprechtext Wort für Wort
gleich, gilt ihr Ton weiter, und nur das Bild entsteht neu. Ändert er sich, wird sie noch einmal gesprochen; mit einer
bezahlten Stimme kostet das. Sparsamer ist es, den Film stumm fertig zu machen und ihn dann zu vertonen: Dabei ändert
sich kein Text mehr.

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
- **Was sie tut:** Sie bestimmt das Aussehen der bestellten Bilder. `bild_rahmen` und `verbote` stehen wörtlich in jeder
  Bestellung, außer bei einem Bild mit Bezug: Dort gibt das frühere Bild alles vor. Mit `dunkel` lässt die Prüfung auch
  dunkle Bilder mit wenig Unterschied zwischen Hell und Dunkel durch. An den Bildern deines Bestands ändert sie nichts,
  und `clip_rahmen` wirkt erst mit Clips.
- **Ohne Skill mit `bildstil`** gilt für bestellte Bilder ein fester Rahmen: wie ein dokumentarisches Foto bei
  Tageslicht, in natürlichen Farben, ruhig aufgebaut, ohne Schrift und Logos.
- **Immer dieselbe Vorlage:** Trägst du in `vorlage_pruefsumme` die Prüfsumme (sha256) einer Bilddatei ein, geht ein
  Lauf mit `--credits` nur mit genau dieser Datei als `--vorlage`. So bleibt etwa eine Figur über mehrere Filme gleich.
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
  Der Bericht nennt die Machart, wie viele deiner Bilder zu sehen sind, wie viele bestellt wurden und für wie viele
  Credits, und wie viele Bildpaare gerechnet sind. Bezahlte Bilder, die nicht oder nur als Ersatzbild im Film sind,
  stehen in eigenen Zeilen.
- **Werkbuch der Marke:** Was der Prüfer aus einem Bildfilm lernt und was du mit `urteil` dazu schreibst, bekommen nur
  spätere Bildfilme zu lesen, nie ein Folienfilm. Ein Bildfilm liest auch die Einträge aus Folienfilmen.
- **Mit `--fachquelle`:** Dazu kommt `quellenblatt.md` für die Fachperson. Es nennt je Szene jeden Satz, jeden Text der
  Einblendung und das Bild, eines aus dem Bestand mit deiner Beschreibung, ein bestelltes mit seinem Motivtext. Ob das
  Bild fachlich stimmt, muss die Fachperson selbst ansehen, bei bestellten erst recht.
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
- **Titel auf sehr hellen Bildern sind schwächer lesbar.** Prüf das im Trockenlauf ohne `--credits`: Dort bekommt Szene
  1 mit dem Titel das erste Bild deiner Liste. Die nächsten folgen der Reihe nach bis zum sechsten; spätere Bilder zeigt
  er nicht.

## Was erst später kommt

- **Stufe 4:** Clips, also Szenen, in denen sich im Bild wirklich etwas bewegt.
- **Stufe 5:** die Freigabe durch die Fachperson auf der Prüfseite und danach der Film ohne Aufdruck.
- **Stufe 6:** ein Bildfilm aus einem Konzept in Rowboat. Bis dahin startet er nur mit den Befehlen oben.
