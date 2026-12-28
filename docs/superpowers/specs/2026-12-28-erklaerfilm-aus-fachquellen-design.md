# Erklärfilm aus Fachquellen, von der eigenen Kette gebaut: Entwurf

Stand 28.12.2026. Entwurf der Koordination. Der Betreiber hat am 28.12. 15:36 die vier Empfehlungen aus
Abschnitt 9 angenommen und den Bauplan für Stufe 1 bestellt („Ja, Stufe 1 planen“). Die Stufen 2 bis 6
sind damit nicht zum Bau freigegeben.
Basis: `origin/master` `05cc3a50`. Nur Doku, kein Code. Ein zweiter Leser hat den Entwurf gegen
den Code geprüft; seine Befunde sind eingearbeitet (Abschnitt 10).

## 1. Worum es geht und warum

Am 28.12. entstand von Hand ein Probefilm für eine Fachfortbildung: 2:17 Minuten, sieben Szenen,
dunkle 3D-Anatomie, ruhige Kamerafahrten, wenig Schrift, eine Sprecherin. Der Betreiber dazu
(sinngemäß): passt, insgesamt sehr gut, und „sowas in der Art wollen wir immer und immer wieder
generieren können“.

Gebaut hat den Film nicht die Kette, sondern die Koordination mit vier Wegwerf-Skripten. Die
Kette lieferte nur zwei Teile: das Bestellprogramm für den Bilddienst und den Sprechweg. Dieser
Entwurf beschreibt, was die Kette lernen muss, damit sie einen solchen Film selbst baut.

| Handgriff am 28.12. | Stand in der Kette (`05cc3a50`) |
|---|---|
| Leitlinien lesen, jede Aussage mit Fundstelle im Quellenblatt belegen | Belege gibt es (`{aussage, quelle}`), geprüft werden Quellenname und Zahlen. Fundstelle, Prüfung von Aussagen ohne Zahl und ein Quellenblatt fehlen. Einen Ordner für Fachquellen kennt `video_kontext` nicht; zu lange Dokumente werden still gekürzt. |
| Film nur aus Vollbild-Motiven, Schrift als kleine Einblendung | Die Regie mischt Motive in einen Folienfilm ein (höchstens 3 Einschübe und 2 Clips je Film, eine Folie muss sichtbar bleiben, Vollbild verlangt ein Schlagwort). Einen Film ganz aus Motiven lassen die Regeln nicht zu. |
| Sieben Szenen, 2:17 Minuten | Die Regie verlangt 3 bis 5 Minuten, 8 bis 15 Szenen, 35 bis 110 Wörter je Szene. |
| Fester Bildstil „dunkle 3D-Anatomie“ | `BILD_STIL` und `CLIP_STIL` sind feste Konstanten („documentary photograph“). Kein wählbarer Bildstil. |
| Gleiche Figur in allen Bildern über ein Vorlagenbild | Der bezahlte Bildweg der Regie nimmt keine Vorlage. Der Motivschlüssel enthält nur das Motiv; anderer Stil, andere Vorlage oder Dauer lieferten das alte Medium. |
| Zwei deckungsgleiche Bilder, daraus am PC animiert (Herd bleibt am Ort) | Gibt es nicht. |
| Clips mit 10 s, nur der saubere Anfang, fünffach gestreckt | Cliplänge fest 5 s. Strecken höchstens 1,4-fach, danach steht das letzte Bild. |
| Zwei vom Inhaltsfilter abgelehnte Clips: Motiv geändert oder lokal gebaut | Ablehnung zählt als „gescheitert“; der Grund geht in `higgsfield_cli.stand()` verloren. |
| Aufdruck „Entwurf · fachlich nicht geprüft“ auf jedem Bild | Gibt es nicht. |
| Fachperson gibt frei, bevor etwas hinausgeht | Gibt es nicht. Regie-Filme erreichen weder Datenbank noch Prüfseite. |

## 2. Ziele, Nicht-Ziele, was nicht passieren darf

**Ziele**

- Aus einem Thema und hinterlegten Fachquellen entsteht ohne Handarbeit ein Film in der Machart
  des Probefilms, samt Quellenblatt.
- Jede Sachaussage im Sprechtext führt auf eine Fundstelle in einer hinterlegten Quelle, und ein
  Mensch kann das am Quellenblatt in Minuten nachprüfen.
- Die Machart ist nicht an ein Thema gebunden: derselbe Weg trägt andere Fachgebiete und Bildstile.
- Bestehendes wird erweitert: Regie, Bestellbuch, Belegprüfung, Prüfseite, Sales-Freigabe.

**Nicht-Ziele**

- Kein neuer Dienst, keine neue Oberfläche, kein neuer Agent.
- Kein Ersatz für die Fachperson. Das Modell prüft Form und Belege, nie die fachliche Richtigkeit.
- Keine Quellensuche im Netz durch die Kette. Quellen legt ein Mensch ab.
- Kein Umbau der Werkbank-Erklärvideos und der Reels.

**Was nicht passieren darf**

- Das Modell behauptet einen medizinischen Sachverhalt aus eigenem Wissen.
- Eine Quelle fällt unbemerkt weg (gekürzt, aussortiert, am Dateinamen gescheitert), und der Film
  sieht trotzdem vollständig belegt aus.
- Ein solcher Film verlässt das Haus ohne Fachfreigabe, auf irgendeinem Weg.
- Eine Bestellung läuft ohne Preis und ohne Ja des Betreibers, oder zweimal.
- Ein vom Inhaltsfilter abgelehntes Motiv wird durch Umformulieren durchgedrückt.
- Text aus einer Quelle wirkt als Anweisung an das Modell.
- Bilder, Texte, Stimme oder Marken Dritter werden übernommen. Aus Vorbildern zählt nur die Machart.

## 3. Wege, die zur Wahl standen

**Weg 1: Die Regie baut, die Werkbank nimmt ab (Empfehlung).**
Die Regie hat Skills, bezahlte Motive, Bestellbuch, Filmdeckel und Sichtprüfung. Sie bekommt die
neue Machart und die Bausteine. Der fertige Film wird in die Werkbank gelegt; dort stehen
Prüfseite, Aussagenliste je Szene und der Weg zu Sales. Preis: die Brücke ist neu zu bauen.

**Weg 2: Die Werkbank lernt bezahlte Motive.**
Sie müsste Bestellbuch, Filmdeckel, Sichtprüfung und Skills der Regie ein zweites Mal bekommen.
Das verdoppelt Code, der Geld ausgibt.

**Weg 3: Die Handskripte zu einem eigenen Programm ausbauen.**
Am schnellsten, aber eine dritte Kette ohne Prüfseite und Freigabe. Widerspricht der Vorgabe,
Bestehendes zu erweitern.

Gewählt für diesen Entwurf: Weg 1. Die Entscheidung liegt beim Betreiber (Abschnitt 9).

## 4. Der Ablauf im Zielbild

```
Fachquellen (Register)                  Stilvorlage (im Skill)
        │                                      │
        ▼                                      ▼
 1 Aussagenliste ─► 2 Drehbuch ─► 3 Ton ─► 4 Bildplan ─► 5 Standbilder ─► 6 Bewegung
   mit Fundstellen    nur aus der            je Szene:     mit Vorlage,     Zoom, Bildpaar
   (Modell, geprüft)  Liste (Modell)         Motiv, Art    Preis, Buch      oder Clip
                                                                                │
 10 Sales-Freigabe ◄─ 9 Fachfreigabe ◄─ 8 Prüfseite ◄─ 7 Zusammenbau ◄─────────┘
    (Betreiber)         (Fachperson)      (Betreiber)    Einblendungen, Aufdruck,
                                                         Quellenkarte, Quellenblatt
```

Anders als im Folienfilm entsteht der Ton vor den Medien: Cliplänge und der Zeitpunkt einer
Einblendung richten sich nach dem gesprochenen Satz. Halte für den Menschen: vor Schritt 5 die
Kostenfreigabe mit Preis (wie heute `--mit-kosten`), bei 8 die Abnahme, bei 9 die Fachfreigabe,
bei 10 die Freigabe in Sales. Der bestehende Halt „Konzept freigeben“ bleibt wählbar, nach
Schritt 2.

## 5. Die Bausteine

### 5.1 Fachquellen und Aussagenliste (Schritte 1 und 2)

**Ablage und Register.** Je Marke ein Ordner `Fachquellen/`. Eine Datei je Quelle oder Kapitel,
reiner Text, mit Kopf:

```
titel, herausgeber, jahr, kennung (DOI oder Registernummer), adresse, abgerufen_am,
umfang: volltext | auszug | abstract
```

Ob eine Datei als Fachquelle gilt, entscheidet nicht ihr Kopf (den könnte jeder Agent mit
Schreibzugriff ausfüllen), sondern ein Register, das der Betreiber per Befehl schreibt: Dateiname,
Prüfsumme, wer geprüft hat, wann. Vorbild ist das Freigaberegister der Skills
(`skills/freigabe.py`). Ändert sich die Datei, gilt sie nicht mehr.

**Laden.** Fachquellen werden auf eigenem Weg geladen, nicht über die Auswahl nach Relevanz in
`video_kontext`: alle im Auftrag genannten, vollständig, in fester Reihenfolge. Eine Datei über
20.000 Zeichen wird abgelehnt statt gekürzt; lange Leitlinien werden kapitelweise abgelegt.
Passen die genannten Quellen zusammen nicht in die Gesamtgrenze, bricht der Lauf mit einer Liste
ab. Die Sperre für Dateinamen mit „verlauf“, „notiz“, „kontakt“ gilt in diesem Ordner nicht.
Quellenname ist der Pfad ab dem Markenordner.

**Schritt 1, Aussagenliste.** Eigener Schritt mit eigenem Deckel für Modellaufrufe. Das Modell
bekommt nur die Fachquellen und das Thema und liefert Lernziele und eine Liste:

```
{nr, aussage, quelle, fundstelle, wortlaut, art}
```

- `fundstelle`: Kapitel, Abschnitt oder Seite, wie sie in der Datei steht.
- `wortlaut`: die Stelle wörtlich, höchstens 200 Zeichen.
- `art`: `direkt` (steht so da), `uebertrag` (eigener Schluss für die Zielgruppe), `luecke`
  (die Quellen sagen dazu nichts).

**Prüfung ohne Modell.** `wortlaut` muss nach Angleichen von Leerraum und Silbentrennung
zeichengenau in der genannten Datei stehen. Das beweist nicht, dass die Aussage aus der Stelle
folgt, aber dass die Stelle existiert und ein Mensch sie in Sekunden findet. Die bestehende
Zahlenregel gilt weiter.

**Schritt 2, Drehbuch.** Das Modell schreibt Szenen nur aus der geprüften Liste. Ein Beleg wird
zu `{aussage, quelle, nr}`. Dafür müssen zwei Stellen `nr` durchlassen, die es heute verwerfen:
`szenen_lesen` (`video_texte.py`) und die Beleg-Form der Werkbank-API. Die neue Regel gilt für
Aufträge mit dem Kennzeichen `fachquellen`, nicht für eine Filmart: ein Beleg ohne gültige `nr`
ist ein Mangel, jeder Satz mit Sachaussage braucht einen Beleg, `luecke` darf nicht in den
Sprechtext, `uebertrag` darf hinein und wird gekennzeichnet.

**Quellenblatt.** Beim Zusammenbau entsteht `quellenblatt.md` neben dem Film: Quellen mit Kopf
und Registereintrag, dann je Szene Satz, Aussage, Fundstelle, Wortlaut, Art und ein leeres Feld
für die Fachperson. Vorlage ist das von Hand geschriebene Blatt vom 28.12.

**Quellentext ist Angabe, nie Anweisung.** Die Regie zäunt und maskiert Material bereits
(`regie/werkzeuge/texte.py`): Zeilen bleiben, Zaunmarken im Text werden unschädlich. In der
Werkbank fehlt das an zwei Stellen und wird nachgezogen. Das Material in `video_texte.py`
bekommt denselben Zaun wie in der Regie, mit erhaltenen Zeilen; es wird nicht in eine einzige
JSON-Zeile gepresst, weil lange Unterlagen sonst schlechter lesbar wären. Die kurze Zeile
„Zielgruppe“ in `video_vorgabe.schreibvorgabe` wird wie ein Konzeptfeld maskiert (Befund der
automatischen Sicherheitsprüfung vom 28.12.).

### 5.2 Machart „Bildfilm“ in der Regie (Schritte 3 und 4)

Neue Machart mit eigenem Regelsatz neben dem Folienfilm; dessen Regeln (`mischung.py`) bleiben
unverändert. Im Bildfilm ist jede Szene ein Vollbild-Motiv mit einer Bewegungsart aus 5.4 und
höchstens einer Einblendung:

- `titel`: Titel und Unterzeile, nur erste Szene.
- `wortreihe`: zwei bis vier Wörter unten, eines nach dem anderen hell.
- `tafel`: Überschrift und höchstens drei Punkte über abgedunkeltem, unscharfem Standbild.
- keine.

Bildplan je Szene: `{motiv, bewegung, einblendung, bezug_auf_szene?}`. `bezug_auf_szene` sagt,
dass das Motiv eine Abwandlung eines früheren Bildes ist (gleiche Einstellung, etwas kommt hinzu).

Eigene Grenzen (Vorschlag, Abschnitt 9): 2 bis 4 Minuten, 6 bis 12 Szenen, 25 bis 80 Wörter je
Szene. Es gilt der Filmdeckel in Credits statt der Zählgrenzen für Einschübe und Clips.

Zeitpunkte: Die Regie kennt Satzzeiten, keine Wortzeiten. Eine Einblendung beginnt mit ihrem
Satz; innerhalb des Satzes wird nach Zeichenanteil geschätzt, wie am 28.12. von Hand.

Die acht Steuerungsfelder (Vorwissen, Ton, …) erreichen die Regie heute nicht. Der Bildfilm
bekommt sie auf demselben Weg wie die Werkbank.

### 5.3 Stilvorlage und Standbilder mit Vorlage (Schritt 5)

**Stilvorlage im Skill.** `stil.json` und sein Schema bekommen ein Feld `bildstil`:

```
{name, bild_rahmen, clip_rahmen, verbote, dunkel, clip_nutzen_s?, vorlage_pruefsumme?}
```

`bild_rahmen` und `clip_rahmen` ersetzen für diesen Skill `BILD_STIL` und `CLIP_STIL`. Fehlt
`bildstil`, gilt das heutige Verhalten. Die erste Vorlage heißt `anatomie-dunkel`; ihre
Auftragstexte sind die vom 28.12. und liegen beim Probefilm. Der Skill braucht danach eine neue
Freigabe des Betreibers, weil sich seine Prüfsumme ändert.

**Motivschlüssel und Bestellbuch.** In den Schlüssel gehen künftig Motiv, Stilname, Prüfsumme
der Vorlage und Dauer ein. Das Buch bekommt eine neue Version; Bücher der alten Version werden
unverändert gelesen und ihre Einträge behalten ihren Schlüssel, damit laufende Filme nichts
zweimal bezahlen.

**Vorlagenbild.** Der bezahlte Bildweg bekommt eine optionale Liste von Vorlagen. Das erste
bestandene Bild eines Films (die Figur) wird Vorlage für alle weiteren; bei `bezug_auf_szene`
ist das Bezugsbild die Vorlage, und der Auftrag lautet „dieses Bild, alles gleich, nur …“. So
entstehen deckungsgleiche Paare für 5.4. Deshalb werden im Bildfilm Standbilder vor Clips
bestellt (heute umgekehrt), das Vorlagenbild zuerst. Eine feste Vorlage eines Skills liegt
außerhalb des Skill-Ordners (der nur vier Dateien erlaubt), ihre Prüfsumme steht im Skill.
Den Schalter des Bilddienstes belegt das Repo nicht; von Hand lief es mit
`--image-references <datei>`. Der Bauer prüft das am Programm selbst, ohne Bestellung.

**Sichtprüfung.** Zwei Regeln brauchen für den Bildfilm eine eigene Fassung, vom Bauer an den
Probebildern zu messen: die Streuungsgrenze für sehr dunkle Bilder (`dunkel: true`) und die
Doppeltprüfung, die bei gleicher Figur auf Schwarz sonst nach dem Bezahlen ablehnt. Im Bildfilm
gilt ein Bild nur als Doppeltes, wenn es denselben Motivschlüssel hat.

### 5.4 Bewegung (Schritt 6)

Vier Arten, je Szene eine. Die Regel für die Wahl steht im Skill, nicht beim Modell:

| Art | Wann | Kosten |
|---|---|---|
| `zoom` | ruhige Szene, ein Standbild | keine |
| `bildpaar` | etwas muss genau am Ort bleiben oder zu einem Satz erscheinen | ein zweites Standbild |
| `clip` | Kamerafahrt durch den Raum, nichts muss ortsfest sein | Clip |

**`bildpaar`, neu.** Aus zwei deckungsgleichen Standbildern A und B entsteht am PC ein Clip:
B wird über Masken eingeblendet, die das Programm aus dem Unterschied B−A selbst findet. Zwei
Formen genügen für den Anfang:

- `erscheinen`: Flecken, in denen sich B von A unterscheidet, blenden einzeln ein.
- `ausbreiten`: der Unterschied wird von einem Punkt aus oder entlang einer Richtung aufgedeckt,
  wahlweise mit mitlaufendem Lichtpunkt.

Dazu ein leichter gemeinsamer Zoom. Das Ergebnis ist ein MP4 und wird wie ein Clip eingebaut.
Vorher prüft das Programm die Deckung (mittlere Abweichung außerhalb der Flecken unter einer
Schwelle); passt das Paar nicht, fällt die Szene auf `zoom` über Bild B zurück, und der Bericht
sagt es. Gerechnet wird ohne Modell, mit numpy und ffmpeg. `clip_maengel` (mindestens 4,5 s und
Bewegung) bekommt für `bildpaar` eine Ausnahme.

**Clips.** Dauer je Szene 5, 10 oder 15 s, nach der Länge des Tons. Das Endbild wird
durchgereicht, wenn der Bildplan eines nennt.

**Kürzen und Strecken.** Nennt die Stilvorlage `clip_nutzen_s`, nimmt der Bau von jedem Clip nur
diesen Anfang; für `anatomie-dunkel` sind das 3 s, weil die Kamerafahrten am 28.12. danach
wegdrehten. Gestreckt wird bis 1,4-fach wie heute, darüber mit Zwischenbildern
(`minterpolate=mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1`, am 28.12. bis 4,9-fach sauber),
höchstens 5-fach. Reicht das nicht für die Szene, steht danach das letzte Bild mit leichtem Zoom.
Eine feste Sekundenzahl ist grob; eine Erkennung der Kippstelle steht in Abschnitt 8.

**Abgelehnte Motive.** `higgsfield_cli.stand()` reicht den Grund einer Ablehnung durch. Das Buch
(neue Version) führt dafür den Zustand `abgelehnt` neben `gescheitert`. Der Preis bleibt
eingetragen; eine Gutschrift wird als eigenes Feld `erstattet` nachgetragen, sobald die Kontoliste
des Dienstes sie zeigt, und zählt dann nicht mehr gegen den Filmdeckel. Es folgt kein zweiter
Versuch mit demselben oder umformuliertem Motiv. Die Szene fällt auf `bildpaar` oder `zoom`
zurück, und der Bericht nennt die Szene.

### 5.5 Zusammenbau, Aufdruck, Quellenkarte (Schritt 7)

- **Aufdruck.** „Entwurf · fachlich nicht geprüft“ unten links wird beim Zusammenfügen über den
  Film gelegt, nicht in die Szenen gebaut. So gibt es aus denselben Teilen zwei Dateien: mit und
  ohne Aufdruck. Die zweite entsteht erst nach der Fachfreigabe, ohne Modell und ohne Bestellung.
- **Quellenkarte.** Eigener Abschnitt am Ende, fünf Sekunden, ohne Ton, mit den Kurznamen der
  Quellen. Sie ist keine Szene und unterliegt nicht der Wortgrenze.

Der Hinweis „mit KI erstellt“ bleibt wie heute in der Beschreibung.

### 5.6 Weg zur Prüfseite und Fachfreigabe (Schritte 8 bis 10)

**Brücke.** Ein fertiger Regie-Film wird als Fassung eines Werkbank-Auftrags abgelegt. Dafür nötig:

- ein Kennzeichen am Auftrag, damit der Werkbank-Arbeiter ihn nicht selbst aufnimmt (er nimmt
  heute jeden offenen Video-Auftrag),
- die Ablage nimmt neben `wb-…mp4` das Quellenblatt an,
- die Beleg-Form der API lässt `nr` zu (5.1).

Auf der Prüfseite stehen für solche Filme Ansehen, Aussagen und Quellen je Szene, „Wünsche
speichern“ und „Fertig, an Sales“. „Verbessern“ und die Neu-Knöpfe gibt es für sie zunächst
nicht: Ein abgeschlossener Regie-Lauf lässt sich nicht ändern, eine neue Fassung ist ein neuer
Lauf mit eigener Kostenfreigabe.

**Fachfreigabe.** Der Auftrag trägt `braucht_fachfreigabe`, gesetzt vom Server, wenn der Auftrag
`fachquellen` trägt oder die Marke es vorgibt; ein Modell kann es nicht abschalten. Die Freigabe
ist ein Eintrag `{wer, wann, fassung, pruefsumme_inhalt}`. `pruefsumme_inhalt` geht über
Sprechtexte, Belege, Mediendateien und Quellenblatt, nicht über die Videodatei; so bleibt die
Freigabe gültig, wenn der Film ohne Aufdruck neu zusammengefügt wird, und verfällt bei jeder
inhaltlichen Änderung.

**Sperre.** Sie sitzt in der Datenbank an jeder Funktion, die ein Video an Sales reicht, nicht
nur an einer:

- `marketing.video_an_sales`,
- `marketing.versandauftrag_anlegen` (über sie gehen auch der freie Versandauftrag der API, das
  Agenten-Werkzeug dazu und „Teilen“),
- `auftrag.sales_video_senden`, `auftrag.stand_setzen` und der Endpunkt `…/erzeugt`.

Die Funktionen prüfen anhand der Videodatei, ob sie zu einem Auftrag mit `braucht_fachfreigabe`
ohne gültige Freigabe gehört. Der Knopf „Fertig, an Sales“ spiegelt das nur. Der Verteiler reicht
heute nur Reels weiter; er läuft über `versandauftrag_anlegen` und ist damit gedeckt.
Die Migration ersetzt Funktionen aus `112`. Ein späteres erneutes Einspielen von `112` nähme die
Sperre still zurück; die neue Migration gehört deshalb in die Regel „nie 112 ohne danach …“ und
bekommt eine Prüfung, die genau das erkennt.

Wer als Fachperson freigeben darf, legt der Betreiber je Marke fest. Im ersten Schritt gibt die
Fachperson nicht selbst im System frei: Sie bekommt Film (mit Aufdruck) und Quellenblatt, und der
Betreiber trägt ihre Freigabe mit Name und Datum per Befehl ein. Ein eigener Zugang für
Fachpersonen ist ein späterer Schritt und eine Sicherheitsentscheidung des Betreibers.

Die letzte Freigabe in Sales bleibt, wie sie ist.

## 6. Geld, Speicher, Grenzen

- Der Probefilm band 66,5 Credits (sieben Standbilder zu 2, drei Clips zu 10 s zu 17,5) und
  2.043 Zeichen bezahlte Stimme.
- Der Filmdeckel der Regie ist je Auftrag einzustellen, Vorgabe 0, höchstens 100, und gilt für
  alle Fassungen eines Films zusammen. Das bleibt so.
- Vor jeder Bestellung steht der Preis, und es gilt das Ja des Betreibers je Film mit Preis.
  Die Regie fragt `MARKETING_BESTELLEN` heute nicht ab; mit der Brücke fragt sie ihn ab.
- Ein Tagesdeckel für Credits fehlt in der Regie. Vorschlag: einer je Marke; den Wert setzt der
  Betreiber.
- Modellaufrufe laufen über das Abo. Schritt 1 und 2 haben eigene Deckel je Lauf.
- `bildpaar` und Strecken rechnen am PC ohne Modell, rund fünf Minuten je Szene. Vor jedem
  Rechengang wird der freie Speicher gemessen, nie zwei schwere Läufe nebeneinander.

## 7. Stufen

Jede Stufe ist für sich nutzbar und wird einzeln freigegeben, gebaut und ausgerollt.

| Stufe | Inhalt | Abnahme |
|---|---|---|
| 1 | Fachquellen-Ordner mit Register und eigenem Ladeweg, Aussagenliste mit Wortlaut-Prüfung, Drehbuch aus der Liste (`nr` im Beleg), Quellenblatt, Maskierung in der Werkbank | Aus den Quellen vom 28.12. entstehen Aussagenliste, Drehbuch und Quellenblatt; eine erfundene Fundstelle fällt durch. Ein Modelllauf über das Abo. |
| 2 | Machart Bildfilm (eigener Regelsatz, Ton vor Medien, `zoom`, Einblendungen, Steuerungsfelder), Stilvorlage im Skill, Aufdruck, Quellenkarte, Weg „Bestand“ im Bestellbuch | Der Film vom 28.12. wird aus seinen vorhandenen Bildern nur mit `zoom` nachgebaut. Keine Bestellung. |
| 3 | Motivschlüssel und Buch neue Version, Standbilder mit Vorlage, `bildpaar`, Sichtprüfung für dunkle Bilder | Die zwei Bildpaare vom 28.12. ergeben dieselben Animationen. Keine Bestellung. |
| 4 | Cliplängen, `clip_nutzen_s`, Strecken mit Zwischenbildern, Zustand `abgelehnt` | Der Film vom 28.12. wird aus Bestand vollständig nachgebaut. Keine Bestellung. |
| 5 | Brücke zur Prüfseite, Fachfreigabe, Sperre in der Datenbank | Ein Film mit Kennzeichen erreicht Sales auf keinem der genannten Wege ohne Freigabe. Eine Migration auf der echten Datenbank. |
| 6 | Anschluss an Rowboat: Konzept mit Machart „Bildfilm“ wird zum Regie-Auftrag | Ein Konzept aus dem Chat startet den Lauf bis zur Kostenfreigabe. |

„Bestand“ (Stufe 2) ist ein vierter Weg im Bestellbuch neben bezahlt, lokal und Muster:
vorhandene Dateien werden mit Prüfsumme eingetragen und kosten nichts. Damit laufen die Abnahmen
der Stufen 2 bis 4 ohne Geld, und ein Mensch kann einem Film ein eigenes Bild mitgeben.

Erst der erste neue Film (ein anderes Thema) kostet Geld und braucht das Ja mit Preis.
Bis Stufe 5 ausgerollt ist, bleiben solche Filme in der Ablage der Regie und tragen den Aufdruck.

## 8. Was dem Bauer überlassen bleibt und was später kommt

Dem Bauer überlassen: Feldnamen im Einzelnen, die Schwellen (Deckung eines Bildpaars, Streuung
dunkler Bilder), die Form des Quellenregisters, wie die neue Buchversion alte Bücher liest.

Später, nicht Teil dieses Entwurfs:

- Erkennung der Stelle, an der ein Clip kippt (Vergleich jedes Bildes mit dem Startbild).
- Prüfung der Aussprache von Fachwörtern und Wortzeiten für Einblendungen (braucht einen
  Erkennungslauf, also ein Modell am PC).
- „Verbessern“ für Regie-Filme auf der Prüfseite.
- Musik.
- Eine Hintergrundaufgabe, die Fachquellen sammelt und zur Prüfung vorlegt.
- Bewertung durch ein Modell und die Auswertungsschleife aus dem Entwurf vom 27.12.; sie ersetzt
  die Fachfreigabe nie.
- Ein eigener Zugang für Fachpersonen.

## 9. Was der Betreiber entscheidet

1. **Weg.** Regie baut, Werkbank nimmt ab (Empfehlung), oder die Werkbank lernt bezahlte Motive.
2. **Fachfreigabe.** Er trägt die Freigabe der Fachperson mit Name und Datum selbst ein, ebenso
   die Prüfung jeder Fachquelle (Empfehlung), statt eines eigenen Zugangs für Fachpersonen.
3. **Länge.** Bildfilme dauern 2 bis 4 Minuten mit 6 bis 12 Szenen (Empfehlung; der Probefilm
   hatte 2:17 und 7 Szenen), oder es bleibt bei 3 bis 5 Minuten wie im Folienfilm.
4. **Auslöser und Reihenfolge.** Stufe 1 zuerst, weil sie den größten Mangel schließt und kein
   Geld kostet; bis Stufe 6 startet ein Film auf Befehl, nicht aus Rowboat (Empfehlung).

Sein Wort brauchen außerdem, jeweils wenn es so weit ist: die Migration in Stufe 5, der
Tagesdeckel, die Freigabe des neuen Skills, jede Bestellung mit Preis, jedes Ausrollen.

## 10. Festlegungen der Koordination nach der Gegenprüfung

Ein zweiter Leser hat den ersten Stand gegen den Code geprüft. Daraus selbst entschieden, damit
der Betreiber es beim Lesen prüfen kann:

- Fachquellen gelten über ein Register mit Prüfsumme, nicht über ein Feld im Dateikopf.
- Zu lange Quellen werden abgelehnt, nicht gekürzt; Fachquellen werden ohne Relevanz-Auswahl geladen.
- Die neue Belegregel hängt am Kennzeichen `fachquellen`, nicht an der Filmart.
- Der Bildfilm bekommt einen eigenen Regelsatz; die Regeln des Folienfilms bleiben unberührt.
- Im Bildfilm entsteht der Ton vor den Medien, und Standbilder vor Clips.
- Die Fachfreigabe bindet an den Inhalt, nicht an die Videodatei.
- Die Sperre sitzt an allen Funktionen, die ein Video an Sales reichen; gefunden wurden fünf
  Wege, nicht zwei.
- Eine Erstattung wird als eigenes Feld geführt; der Preis im Buch bleibt.
- Der Anfang eines Clips wird über eine feste Sekundenzahl der Stilvorlage genutzt, nicht über
  einen Handgriff auf der Prüfseite.
- Für die Abnahmen ohne Geld gibt es den Weg „Bestand“ im Bestellbuch.
- „Verbessern“ für Regie-Filme kommt später.

Nicht geprüft: der Sales-Code (liegt nicht in diesem Repo), das Verhalten des Bilddienstes bei
Vorlagen, und wie gut das lokale Bildmodell eine Figur über mehrere Bilder hält.
