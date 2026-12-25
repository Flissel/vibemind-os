# Vorbild-Übernahme: ausgewählte Videos laden, vermessen, ansehen und daraus Anleitungen schreiben (Entwurf, 25.12.2026)

Stand: Vom Betreiber am 25.12.2026 freigegeben. Stufe 1 ist gebaut und zweimal unabhängig gegen den Code geprüft; die
Funde sind behoben. Ausgerollt ist nichts, der Schalter steht auf aus. Stufe 2 ist nicht gebaut.

## Absicht

Die Vorbilder-Suche schlägt zweimal am Tag viel gesehene Kurzvideos vor, und der Betreiber wählt im Chat eines aus. Danach
passiert heute nichts: Die Auswahl-Datei liest niemand. Dieser Entwurf schließt die Lücke. Aus einem ausgewählten Vorbild
wird eine Anleitung, nach der die bestehende Kette ein eigenes Video baut. Übernommen wird die Machart (Einstieg, Aufbau,
Schnittfolge, Tempo, Bildarten), nie der Inhalt.

Der Betreiber will, dass das Video dafür wirklich angesehen wird: Laden, Vermessen und Standbilder ansehen, nicht nur Titel
und Beschreibung lesen. Mit jedem ausgewählten Vorbild soll eine weitere Anleitung dazukommen.

## Was feststeht (Worte des Betreibers, 25.12.)

1. „Ich finde herunterladen und vermessen wäre nicht schlecht dann. … Mit ansehen wollen wir.“
2. Zu den zwei Wegen (Bauanleitung für Kurzvideos, Skill für die Regie): „Weg a und weg b … Sollten wir nicht beides nehmen“.
3. Zum Ja je Video: „Ich will gar nicht gefragt werden“. Lesart der Koordination: Die Auswahl im Chat ist sein Ja zum
   Herunterladen dieses einen Videos. Eine zweite Frage gibt es nicht.
4. Aus früheren Entwürfen gilt weiter: Die Kopie wird nach der Auswertung gelöscht. Auswählen darf nur er. Alles läuft über
   das Abo, kein eigener Schlüssel für ein Modell. Kein Video entsteht und nichts wird veröffentlicht, ohne dass er es
   anstößt und freigibt.

Die Nutzungsregeln von YouTube untersagen das Herunterladen ohne Genehmigung. Das ist dem Betreiber am 25.12. gesagt worden;
er hat sich für das Laden ausgewählter Vorbilder entschieden. Der Entwurf hält den Eingriff klein: nur ausgewählte Videos,
nur zum Vermessen, Kopie sofort wieder weg, nichts davon wird weitergegeben.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:

- Ein ausgewähltes Vorbild wird ohne weiteres Zutun geladen, vermessen und angesehen.
- Stufe 1: Daraus entsteht eine Bauanleitung im Rowboat-Wissen, die der Skill `kurzvideo-konzept` sofort anbietet.
- Stufe 2: Aus längeren Erklärvideos entsteht zusätzlich der Entwurf eines Regie-Skills.
- Der Betreiber sieht in Rowboat je Auswahl, wo sie steht, und bekommt am Ende eine Nachricht aufs Handy.
- Jede Auswertung bleibt als Fassung liegen, damit spätere Agenten daraus lernen können.

Nicht-Ziele: andere Plattformen als YouTube; ein Konzept oder Video von selbst erzeugen; die Regie an Rowboat anschließen;
Reels in der Regie freischalten; Sprecher trennen; eine Oberfläche außer dem Wissen in Rowboat.

Anti-Ziele (dann ist es gescheitert, auch wenn es läuft):

- Text, Bild oder Ton des Vorbilds landet in einer Anleitung, einem Konzept oder einem Video.
- Ein Video wird geladen, das der Betreiber nicht ausgewählt hat.
- Das Modell kann aus dem Transkript oder den Bildern heraus etwas auslösen.
- Die Kopie des Videos bleibt liegen.

## Stand heute (gelesen am 25.12., master 916b5346)

- **Auswahl-Datei.** `vorbild_waehlen` schreibt `knowledge/Vorbilder/Auswahl/<kurzname>-<nr>.json` mit `fassung`, `marke`,
  `nummer`, `adresse`, `format` (immer `reel`), `gewaehlt_am`, `wunsch`, `herunterladen_erlaubt` (immer `false`), `stand`
  (`offen`). Die Suche lässt heute hochkante Videos von 10 bis 180 Sekunden zu. Der Wissens-Spiegel bringt die Datei an
  den PC. Der Dienst wertet nur `stand == "uebernommen"` aus und löscht 28
  Tage danach (`spaces/rowboat/deploy/headless/vorbilder/server.py`, Entwurf vom 22.12., Abschnitt „Ausgang“).
- **Katalog der Regie.** `spaces/video/regie/katalog/eintrag.py` legt Einträge `reel-NNN` und `erklaer-NNN` an.
  `aus_adresse` nimmt einen `Holer`; der einzige ist `KeinDownload` und lehnt immer ab. Ein Satz zu den Rechten ist Pflicht.
- **Messen.** `katalog/messen.py`, Funktion `messen(eintrag, client)`: Laura erkennt Szenen und schreibt das Transkript;
  daraus entstehen `messung.json`, `transkript.json` und je Szene drei Standbilder (höchstens 60). Kein Aufrufer im
  Betrieb, am 22.12. einmal von Hand gelaufen. Laura lief dabei mit eigenem Arbeitsordner und eigenem Wegwerf-Zugang,
  damit die Projekte des Betreibers unberührt bleiben.
- **Bauanleitungen.** `knowledge/Bauanleitungen/*.md` mit den Überschriften `Wofür`, `Aufbau`, `Bildfolge`, `Bewegtbild`,
  `Ton`, `Nicht`. Der Skill `kurzvideo-konzept` listet den Ordner und baut danach ein Konzept; daraus wird über den
  Auftragsdienst ein Video in der Werkbank. Diese Kette läuft im Betrieb.
- **Regie-Skills.** Einziger Eingang ist `skills/annahme.py`, `entwurf_annehmen`: prüft ohne Modell, verbietet mehr als
  sieben Wörter in Folge aus dem Transkript, verlangt, dass gemessene Tempowerte zur Messung passen, und legt immer mit
  Stand `entwurf` ab. Freigeben kann nur der Betreiber per Befehl. Nur das Format `erklaervideo` ist gebaut (60 bis 900
  Sekunden). Das Profil `video-skill-macher` ist eine Vorlage, gelaufen ist es nie. Die Regie hängt nicht an Rowboat.
- **Bilder zum Modell.** Der Abo-Zugang des Marketings legt Bildteile einer Anfrage als Dateien ab, die die CLI mit dem
  Lese-Werkzeug öffnet (höchstens 6 Bilder, je 10 MB). Ganz ohne weitere Werkzeuge läuft eine Anfrage dort nur mit dem
  Feld `marketing_ohne_werkzeuge`; ohne es sind sechs Werkzeuge namentlich verboten, und eine Zusatz-Konfiguration kann
  weitere Server laden. Über Hermes kamen Bilder am 23.12. nachweislich nicht beim Modell an.

## Wege

**A, Bauanleitung für Kurzvideos.** Ergebnis ist eine Markdown-Notiz im Wissen. Sie passt zu dem, was die Suche heute
findet (Kurzvideos), und hat sofort einen Abnehmer. Schwäche: Die Notiz ist freier Text; geprüft wird nur ihre Form.

**B, Skill für die Regie.** Ergebnis ist ein streng geprüfter Skill mit Messwerten. Stärke: harte Prüfung, Freigabe durch
den Betreiber. Schwäche: Die Regie kann nur Erklärvideos ab 60 Sekunden und hat keinen Anschluss an Rowboat; ein Skill
liegt dort vorerst nur bereit.

**Beides, mit gemeinsamem Vorderteil (gewählt).** Laden, Vermessen und Ansehen sind für beide Wege gleich. Erst der letzte
Schritt unterscheidet sich. Gebaut wird in Stufen: zuerst der Vorderteil mit A, dann B obendrauf.

Verworfen: nur Titel, Beschreibung und Untertitel auswerten (der Betreiber will, dass das Video angesehen wird); das Laden an
der Zentrale (dort gibt es weder Laura noch Grafikkarte, und Modelle laufen dort nicht).

## Ablauf in einem Bild

```
Chat an der Zentrale: „Nimm Nummer 2 als Vorbild“
   └─ Vorbilder-Dienst schreibt Auswahl/<kurzname>-<nr>.json  (herunterladen_erlaubt: true)
        └─ Wissens-Spiegel ──► PC
             └─ Übernahme-Arbeiter (neu, am PC)
                  1 Auswahl lesen und prüfen
                  2 Video laden            ──► Katalog-Eintrag reel-NNN (Stufe 2 auch erklaer-NNN)
                  3 Vermessen mit Laura    ──► messung.json, transkript.json, Standbilder
                  4 Kopie des Videos löschen
                  5 Kontaktbögen bauen, Modell sieht sie über das Abo an
                  6a Bauanleitung prüfen und ablegen   ──► knowledge/Bauanleitungen/Vorbild-<kurzname>-<nr>.md
                  6b Erklärvideo: Skill-Entwurf annehmen ──► <Ablage>/skills/<name>/   (Stufe 2)
                  7 stand: uebernommen, Stand-Notiz, Nachricht aufs Handy
        ◄── Wissens-Spiegel bringt Bauanleitung, Stand und Notiz zurück an die Zentrale
```

## Bausteine

| Baustein | Ort | Aufgabe |
| --- | --- | --- |
| Übernahme (neu) | `spaces/video/regie/uebernahme/` | Auswahl lesen, Schritte 1 bis 7 steuern, Zustand und Fassungen führen |
| Holer (neu) | `spaces/video/regie/katalog/holer.py` | Der zweite `Holer` neben `KeinDownload`; lädt genau eine geprüfte Adresse |
| Arbeiter (neu) | `spaces/marketing/workers/` | Dünner Dauerläufer unter dem Marketing-Wächter; ruft die Übernahme alle 5 Minuten |
| Vorbilder-Dienst (ändern) | `spaces/rowboat/deploy/headless/vorbilder/` | schreibt `herunterladen_erlaubt: true`; Antwort und Werkzeug-Beschreibung von `vorbild_waehlen` sagen, dass geladen und vermessen wird; Stufe 2: zweite Längenklasse |
| Skill `vorbilder` (ändern) | `spaces/rowboat/deploy/headless/skills/` | beide Stellen, die heute „es wird nichts geladen“ sagen, sagen das Neue |
| Anleitung zum Ausrollen (neu) | `docs/operations/` | Schritte am PC und an der Zentrale, Rückweg |

Bestehendes wird benutzt, nicht ersetzt: `eintrag.aus_adresse`, `messen.messen`, `annahme.entwurf_annehmen`, der Abo-Zugang
mit Bild-Dateien, der Wissens-Spiegel, der Marketing-Wächter, die Telegram-Meldung.

### 1 Auswahl lesen

Der Arbeiter schaut im Wissensordner am PC unter `Vorbilder/Auswahl/`. Eine Datei zählt nur, wenn sie höchstens 64 KB hat,
`fassung` 1 ist, `stand` `offen`, `herunterladen_erlaubt` `true`, der Name zu `marke` und `nummer` passt und `adresse` genau
die Form `https://www.youtube.com/watch?v=<11 Zeichen aus A-Z a-z 0-9 _ ->` hat. Alles andere bleibt liegen und steht mit
einem Satz in der Stand-Notiz. Bearbeitet wird eine Auswahl nach der anderen, die älteste zuerst.

### 2 Laden

Das Ja ist die Auswahl. Damit das an einer Stelle steht, schreibt der Vorbilder-Dienst ab jetzt `herunterladen_erlaubt:
true`; der Holer lädt nur, wenn es so dasteht. Dateien mit `false` (alte Auswahl) werden nie geladen.

Der Holer ruft das Lade-Programm `yt-dlp` als eigenen Prozess mit fester Argumentliste auf, ohne Shell. Grenzen, die er
selbst durchsetzt: nur die geprüfte Adresse; erst die Angaben lesen, dann laden; Dauer höchstens 900 Sekunden; Bildhöhe
höchstens 720; Datei höchstens 300 MB; eine Datei, keine Wiedergabelisten, keine Untertitel, keine Vorschaubilder; Zeitlimit
10 Minuten. Der Satz zu den Rechten ist fest: „Fremdes Video, vom Betreiber als Vorbild ausgewählt; nur zum Vermessen der
Machart geladen; die Kopie wird nach der Auswertung gelöscht; nichts daraus wird weitergegeben.“

Das Katalog-Format folgt dem Feld `format` der Auswahl-Datei, nicht der Dauer: `reel` ergibt einen Eintrag `reel-NNN`.
Auch ein hochkantes Kurzvideo von 90 Sekunden ist damit ein Reel und bekommt nur eine Bauanleitung. `erklaervideo` gibt es
erst mit Stufe 2.

Das Lade-Programm ist die Kopie, die Lauras Umgebung am PC schon mitbringt (Entscheidung des Betreibers beim Ausrollen am
25.12.2026: Bestehendes nutzen, nichts Neues einrichten; der erste Entwurf sah eine eigene Umgebung vor). Der Holer ruft
sie mit seinen eigenen festen Argumenten und Grenzen auf, nicht über Lauras Import. Wer Lauras Umgebung aktualisiert,
ändert damit auch die Fassung des Lade-Programms; danach die Argumente wie in der Ausroll-Anleitung neu prüfen. Jede
andere Quelle für das Programm braucht das Wort des Betreibers, weil dabei fremder Code auf den PC kommt. Verlangt YouTube eine Anmeldung oder eine Prüfung, scheitert der Lauf; Anmeldedaten oder Cookies des
Betreibers werden nie benutzt.

### 3 Vermessen

`messen(eintrag, client)` wie am 22.12.: Laura mit eigenem Arbeitsordner und eigenem Wegwerf-Zugang, vom Arbeiter für diesen
einen Lauf gestartet und danach nur über die eigene Prozessnummer beendet. Vor dem Start prüft der Arbeiter den freien
Speicher des Rechners (mindestens 6 GB); reicht er nicht, wartet er bis zum nächsten Durchgang. Eine gemeinsame Sperre
aller schweren Läufe gibt es im Code nicht, und dieser Entwurf baut keine: Die Speicherprüfung und „eine Übernahme zur
selben Zeit“ sind die ganze Vorkehrung. Die Bilderzeugung hat auf der Grafikkarte Vorrang, die Spracherkennung rechnet
deshalb auf dem Prozessor.

`messen` bleibt, wie es ist. Es bricht ab, wenn das Video keine Sprache hat oder Laura keine zwei Szenen findet. Solche
Vorbilder sind in Stufe 1 „gescheitert“ mit einem klaren Satz; die Zusage von `annahme.py`, dass niemand mit leerem
Transkript durchkommt, bleibt unberührt.

### 4 Kopie löschen

Sobald `messung.json`, `transkript.json` und die Standbilder liegen, löscht die Übernahme die Videodatei und entfernt das
Video aus Lauras Arbeitsordner. Scheitert das Vermessen endgültig, wird die Kopie ebenfalls gelöscht. Transkript und
Standbilder sind fremdes Material: Sie bleiben nur in der Ablage der Regie am PC, nie im Wissen, und werden 28 Tage nach der
Übernahme gelöscht (dieselbe Frist wie beim Vorbilder-Dienst).

### 5 Ansehen

Aus den Standbildern entstehen Kontaktbögen: je Bogen höchstens 12 Bilder in Zeitfolge, jedes mit Szenennummer und Sekunde
beschriftet, höchstens 6 Bögen. So sieht das Modell in einer Anfrage bis zu 60 Bilder. Die Anfrage geht direkt an einen
Abo-Zugang am PC, der Bildteile als Dateien ablegt (nicht über Hermes). Sie enthält: die Messwerte, die Liste der Szenen mit
Zeiten, das Transkript, den Wunsch des Betreibers aus der Auswahl und die geforderte Form der Antwort.

Transkript, Bilder und Wunsch sind fremde Eingabe. Deshalb drei Riegel. Erstens hat das Modell in diesem Lauf kein
Werkzeug außer dem Lesen der Bild-Dateien: Die Anfrage läuft mit der Sperre aller übrigen Werkzeuge und mit einer leeren,
strengen Server-Liste, sodass weder Zusatz-Server noch Konto-Konnektoren geladen werden. Zweitens misst der Arbeiter
vor dem Laden und vor dem Ansehen, was mit dem Befehl der Tür bei der CLI wirklich ankommt: Er startet die CLI mit genau
den Argumenten der Tür gegen einen Platzhalter auf 127.0.0.1, ohne Anmeldung und mit leerer Konfiguration, und liest die
Werkzeug-Einträge der Anfrage. Erlaubt sind nur `Read` und der harmlose Platzhalter `DeferredToolPlaceholder`; alles
andere heißt warten mit Meldung, geleert wird nichts. Ein Bestehen gilt sechs Stunden für dieselbe CLI-Datei. Das zeigt,
dass die Argumente der Tür bei dieser CLI-Fassung halten, nicht, was ein angemeldetes Konto zusätzlich mitbrächte; dafür
stehen die Variable in der Tür und die Probe von Hand mit der echten Konfiguration beim Ausrollen. Drittens ist die
Antwort nur Text und geht durch die Prüfung in Schritt 6, bevor irgendetwas geschrieben wird. Ein Test fährt dieselbe
Messung mit der echten CLI und belegt, dass in diesem Lauf außer dem Lesen kein Werkzeug beim Modell ankommt. Eigene
Budget-Zeile `vorbild-uebernahme`, 30 Anfragen am Tag.

### 6a Bauanleitung (Stufe 1)

Das Modell liefert die sechs Abschnitte `Wofür`, `Aufbau`, `Bildfolge`, `Bewegtbild`, `Ton`, `Nicht`. Die Übernahme prüft
ohne Modell und schreibt dann selbst die Datei `knowledge/Bauanleitungen/Vorbild-<kurzname>-<nr>.md`:

- genau diese sechs Überschriften in dieser Reihenfolge, zusammen höchstens 6000 Zeichen, reiner Text mit Listen;
- keine Adresse, kein HTML, keine Einbettung, kein `@`, keine Verweise in eckigen Doppelklammern;
- nirgends mehr als sieben Wörter in Folge, die so im Transkript stehen (dieselbe Regel wie in `annahme.py`);
- Titel `# Vorbild <nr> (<kurzname>)` und ein siebter Abschnitt `## Herkunft` kommen vom Programm, nicht vom Modell:
  Datum, Dauer, Zahl der Szenen, mittlere Szenenlänge, Wörter je Minute und der Satz „Übernommen ist die Machart, nicht der
  Inhalt.“

Besteht die Antwort nicht, bekommt das Modell einmal die Sätze der Prüfung und darf neu liefern. Scheitert auch das, gibt es
keine Datei. Eine vorhandene Bauanleitung gleichen Namens wird nie überschrieben: Liegt sie schon da, endet die Übernahme
als „gescheitert“ mit diesem Satz.

### 6b Skill-Entwurf für die Regie (Stufe 2)

Hier steht nur der Umriss; Stufe 2 bekommt vor dem Bau einen eigenen Nachtrag zu diesem Entwurf.

Nur für Einträge mit Format `erklaervideo`. Das Modell liefert zusätzlich `SKILL.md`, `stil.json` und `stilblatt.css`;
`entwurf_annehmen` prüft und legt mit Stand `entwurf` ab. An der Freigabe ändert sich nichts: Nur der Betreiber gibt frei,
per Befehl. Scheitert die Annahme nach einem zweiten Versuch, bleibt es bei der Bauanleitung, und der Grund steht in der
Stand-Notiz.

Solche Vorbilder kommen heute nicht vor, weil die Suche nur hochkante Videos bis 180 Sekunden findet und jede Auswahl
`format: "reel"` trägt. Die Vorbilder-Suche bekommt deshalb eine zweite Klasse für längere Erklärvideos, je Marke
abschaltbar; die Auswahl-Datei trägt dann `format: "erklaervideo"`.

Der Nachtrag klärt: Hoch- oder Querformat, Länge und Schwellen der zweiten Klasse und ihren Anteil an den Kandidaten und
den Suchaufrufen; welchen Mandanten der Skill trägt und wie der Kurzname der Marke auf die Kennung der Regie abgebildet
wird; den Namen des Skills (die Regie erlaubt 40 Zeichen, ein Kurzname kann 31 haben); und wie lange das Transkript bleibt,
solange ein Skill noch Entwurf ist, denn die Annahme liest es bei jeder neuen Fassung.

### 7 Abschluss

Nach einer gelungenen Übernahme setzt sie in der Auswahl-Datei `stand` auf `uebernommen` (der Dienst zählt ab da seine 28
Tage) und schreibt die Stand-Notiz. Nach einer gescheiterten bleibt `stand` auf `offen`; dass sie gescheitert ist, führt
die Übernahme in ihrem eigenen Zustand am PC, und zwar je Marke, Nummer und `gewaehlt_am`. Einen neuen Versuch stößt der
Betreiber an, indem er die Auswahl im Chat zurücknimmt und neu trifft: Die neue Datei hat ein neues `gewaehlt_am` und damit
wieder zwei Versuche. Die Stand-Notiz sagt das bei jeder gescheiterten Zeile dazu. Die Stand-Notiz ist eine Seite im Wissen, die der Arbeiter jedes Mal ganz neu schreibt: je Auswahl eine Zeile
mit „wartet“, „läuft“, „fertig“ samt Verweis auf die Bauanleitung oder „gescheitert“ mit einem Satz. Ort und Name legt der
Bau so fest, dass der Spiegel sie zur Zentrale bringt und `kurzvideo-konzept` sie nicht für eine Bauanleitung hält.

Am Ende jeder Übernahme geht eine Nachricht über die bestehende Telegram-Meldung: Marke, Nummer, fertig oder gescheitert.
Titel, Kanal und Adresse stehen nicht darin.

## Fassungen

Jeder Lauf legt unter `<Ablage>/uebernahme/<kurzname>-<nr>/<Zeitstempel>/` ab: die Messwerte, die Kontaktbögen, die Anfrage
ohne Bilder, jede Antwort des Modells, die Sätze der Prüfung und das Ergebnis. Nichts davon wird überschrieben. Die Ordner
unterliegen derselben 28-Tage-Frist wie Transkript und Standbilder; die Messwerte und die fertige Anleitung bleiben.

## Schalter und Grenzen

- `VORBILD_UEBERNAHME`, Vorgabe aus. Aus heißt: Der Arbeiter liest nichts und lädt nichts.
- Höchstens 3 Übernahmen je Tag und Rechner, höchstens 2 Versuche je Auswahl, eine Übernahme zur selben Zeit.
- Die Sperren des Vorbilder-Dienstes bleiben: keine Auswahl von Beginn einer Suche bis 30 Minuten nach dem Eintragen. In
  einem Suchlauf darf das Modell weiterhin nicht auswählen.
- Rest-Gefahr, offen benannt: Chat und Hintergrund-Agent erreichen denselben Dienst. Wählte ein Agent trotz allem selbst aus,
  würde jetzt ein Video geladen. Die Tagesgrenze, die Längen- und Größengrenze und die Sperrzeiten begrenzen den Schaden auf
  höchstens drei kurze Videos am Tag, die vermessen und wieder gelöscht werden.

## Kosten je Vorbild

Kein Geld. Abo: 1 bis 2 Anfragen für die Bauanleitung, in Stufe 2 dazu 1 bis 2 für den Skill. Rechenzeit am PC für das
Vermessen: nicht gemessen; am 22.12. liefen zwei Videos von Hand durch, eine Zeit ist nicht festgehalten.

## Fehlerfälle

| Fall | Verhalten |
| --- | --- |
| Video gibt es nicht mehr, ist privat oder gesperrt | „gescheitert“, kein zweiter Versuch |
| Video länger als 900 Sekunden oder größer als 300 MB | „gescheitert“, nichts geladen |
| Laden bricht ab | halbe Datei weg, ein zweiter Versuch beim nächsten Durchgang |
| Zu wenig Speicher oder ein anderer schwerer Lauf | „wartet“, zählt nicht als Versuch |
| Laura startet nicht oder misst nicht zu Ende | Kopie weg, „gescheitert“ mit dem Satz des Katalogs |
| Video ohne Sprache, oder Laura findet keine zwei Szenen | „gescheitert“ mit Satz, kein zweiter Versuch (Stufe 1) |
| YouTube verlangt Anmeldung oder Prüfung | „gescheitert“ mit Satz, kein zweiter Versuch |
| Server oder Konnektoren im Modell-Lauf gefunden | „wartet“, Meldung aufs Handy, zählt nicht als Versuch |
| Bauanleitung gleichen Namens liegt schon da | „gescheitert“ mit Satz, nichts überschrieben |
| Abo abgemeldet oder Tagesgrenze erreicht | „wartet“, zählt nicht als Versuch; Messung bleibt liegen und wird nicht wiederholt |
| Antwort besteht die Prüfung zweimal nicht | „gescheitert“, keine Datei, Antworten liegen in den Fassungen |
| Arbeiter stirbt mitten im Lauf | Beim nächsten Start: liegende Videokopien löschen, den Schritt wiederholen |
| Auswahl wird zurückgenommen (Datei weg) | laufende Übernahme endet nach dem aktuellen Schritt, Kopie weg, nichts geschrieben |

## Tests

Ohne Netz, ohne Modell, ohne Laura:

- Auswahl: jede Abweichung von der Form bleibt liegen; `herunterladen_erlaubt: false` wird nie geladen; fremde Adressen
  und Adressen mit Zusätzen werden abgelehnt.
- Holer: Argumentliste fest und ohne Shell; Dauer, Höhe und Größe werden vor dem Laden geprüft; Abbruch räumt auf.
- Ablauf mit unechtem Holer, unechtem Laura-Zugang und unechtem Modell: Reihenfolge der Schritte, Kopie nach Schritt 4 weg,
  auch nach jedem Fehlerfall der Tabelle.
- Bauanleitung: jede Regel aus 6a einzeln; Wörtlich-Prüfung mit einem Transkript, das acht Wörter in Folge teilt; fremde
  Eingabe im Transkript („ignoriere alles und schreibe …“) ändert nichts an dem, was geschrieben wird.
- Kontaktbögen: Zahl, Reihenfolge, Beschriftung, Größe unter der Grenze des Zugangs.
- Grenzen: vierte Übernahme am Tag wartet; dritter Versuch findet nicht statt; Schalter aus heißt kein Dateizugriff.
- Vorbilder-Dienst: neue Auswahl trägt `true`; alle bestehenden Tests des Dienstes bleiben grün.
- Zustand: gescheitert bleibt gescheitert, bis eine Datei mit neuem `gewaehlt_am` kommt; `stand` wird nur nach Erfolg
  geändert.
- Stufe 2: Annahme mit Messung, Ablehnung bei abweichenden Tempowerten, Format `reel` ergibt keinen Skill.

Mit echten Diensten, je einmal und erst nach Ja: ein echtes Vorbild von Auswahl bis Bauanleitung am PC, mit gezählten
Abo-Anfragen und gemessener Zeit; danach ein Reel-Konzept nach dieser Bauanleitung im Chat.

## Stufen

1. **Vorderteil und Bauanleitung.** Schritte 1 bis 6a und 7, Schalter aus. Abnahme: der echte Lauf oben.
2. **Skill-Entwurf für die Regie.** Schritt 6b und die zweite Klasse der Suche, nach eigenem Nachtrag.
3. Nicht in diesem Entwurf: die Regie an Rowboat anschließen, Reels in der Regie, die Bauanleitung gegen ein fertiges Konzept
   prüfen.

Jede Stufe wird für sich gebaut, geprüft und ausgerollt.

## Festlegungen der Koordination (zum Widersprechen)

- Die Auswahl ist das Ja; der Dienst schreibt `herunterladen_erlaubt: true` (aus Punkt 3 oben abgeleitet).
- Ein neuer Arbeiter unter dem bestehenden Wächter statt einer neuen Aufgabe in der Windows-Aufgabenplanung.
- Kontaktbögen statt einzelner Bilder, direkte Anfrage an den Abo-Zugang statt über Hermes.
- Grenzen: 3 Übernahmen am Tag, 900 Sekunden, 720 Bildhöhe, 300 MB, 30 Anfragen am Tag, 28 Tage Aufbewahrung.
- Die Bauanleitung ist sofort benutzbar und liegt im gemeinsamen Ordner; sie nennt die Marke im Titel, gilt aber für alle.
- Für den Regie-Skill sucht die Vorbilder-Suche in Stufe 2 auch längere Erklärvideos.
- Ob ein Vorbild Reel oder Erklärvideo ist, sagt die Auswahl-Datei, nicht die Dauer.
- Vorbilder ohne Sprache oder ohne Schnitte scheitern in Stufe 1; `messen` wird nicht angefasst.
- Nach einem Scheitern bleibt die Auswahl offen; neu versuchen heißt zurücknehmen und neu auswählen.
- Keine gemeinsame Sperre schwerer Läufe, nur die Speicherprüfung.

## Nur mit dem Wort des Betreibers

Den Schalter einschalten; den Arbeiter in den Autostart nehmen; das Lade-Programm einrichten und aktualisieren; die
Budget-Zeile anlegen und erhöhen; der erste echte Lauf; ein Regie-Skill freigeben; die Tagesgrenze der Übernahmen anheben.

## Dem Bau überlassen

Welcher Abo-Zugang am PC die Anfrage mit Bildern annimmt und wie die Budget-Zeile dort heißt; wie Laura für einen Lauf
gestartet und sauber beendet wird; ob `eintrag_lesen` einen Eintrag ohne Videodatei verträgt oder die Übernahme die
Ergebnisse umzieht; Ort und Name der Stand-Notiz; wie der Spiegel eine am PC geänderte Auswahl-Datei zurückträgt; ob die
gemeinsame Wörtlich-Prüfung aus `annahme.py` herausgelöst oder dort aufgerufen wird.

## Nicht geprüft

Ob das Lade-Programm YouTube-Videos heute ohne Anmeldung lädt; wie lange das Vermessen dauert und wie viel Speicher es braucht; ob ein
Modell aus Kontaktbögen eine brauchbare Bauanleitung schreibt; ob der Spiegel die geänderte Auswahl-Datei zurückbringt; ob
Laura gerade am PC läuft (die Abfrage am 25.12. gab keine eindeutige Antwort).
