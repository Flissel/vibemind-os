# Desktop per Sprache führen: eigener Sprachdienst, zweiter Ausführer daneben (Entwurf, 22.12.2026)

Der Betreiber will den Desktop Space so bedienen wie die bekannten Assistenten, die vor den eigenen Augen am eigenen
Rechner arbeiten und auf Sprache hören. Als Baustein hat er das offene Projekt Freefall gewählt. Dieser Entwurf
beschreibt den Aufbau drumherum. Er entsteht, während der Betreiber Freefall selbst ausprobiert.

## Absicht

Heute startet eine Desktop-Aufgabe als getippter Auftrag, und niemand sagt dem Betreiber am Ende gebündelt, was
herauskam. Er will sprechen, zusehen und Nebenaufgaben abgeben, ohne dass ihn eine Rückfrage aufhält. Es soll
„deutlich besser“ werden als die heutige Desktop-Automatisierung.

## Entscheidungen des Betreibers (22.12., sinngemäß aus dem Gespräch, Wortlaut liegt bei der Koordination)

1. Der Agent arbeitet auf seiner Maschine, über das Abo, und erledigt ganze Aufgaben ohne Rückfrage.
2. Freefall ist der Baustein; er hält es für deutlich besser und schneller.
3. Er führt per Sprache und sieht zu. Nebenaufgaben gehen an einen Helfer; dafür ist der Hermes-Agent da. Die
   Ergebnisse laufen gebündelt an einer Stelle zusammen. Gar keine Rückfragen.
4. Erst ausprobieren, der Plan entsteht gleich mit.
5. Die Sprache kommt aus einem eigenen Dienst, den wir selbst pflegen: mehrere Sprachen, und er sorgt dafür, dass das
   Gesprochene ausgeführt wird. Eingabe heute über das Mikrofon am PC, später Fernzugriff über das Telefon.
6. Freefall läuft erst neben der heutigen Automatisierung. Später wird geschaut, wie beide zusammenkommen.
7. Ganz ohne Grenzen im Agenten. Was nicht zugänglich sein soll, regeln Berechtigungen. Einige Berechtigungen
   verlangen eine stärkere Anmeldung über die Stimme: Eine hinterlegte Stimmprobe wird mit einer Live-Aufnahme
   verglichen.

## Festlegungen des Entwurfs (Vorschlag, vom Betreiber nicht ausdrücklich bestätigt)

- F1: Der Sprachdienst ist ein eigener kleiner Dienst am PC. Er baut auf dem lokalen Erkenner auf, den es im
  Sales-Space schon gibt (eine Datei je Anfrage, lokales Modell auf der CPU), mit größerem Modell und automatischer
  Spracherkennung statt fest Deutsch. Kein Fremdprogramm, kein Erkenner in der Cloud.
- F2: Auslöser in Stufe 1 ist „Taste halten und sprechen“. Ein Weckwort kommt später, wenn überhaupt.
- F3: Der Sprachdienst tippt nichts in Fenster. Er übergibt den erkannten Satz als Auftrag an eine Leitstelle im
  Brain, mit der Herkunft „gesprochen“ und einem Nachweis, dass er vom Sprachdienst dieses Rechners kommt.
- F4: Hinter der Leitstelle stehen zwei Ausführer nebeneinander: die heutige Desktop-Schleife und Freefall. Welcher
  eine Aufgabe bekommt, entscheidet ein Schalter. Beide schreiben in dasselbe Aufgabenbuch.
- F5: Nebenaufgaben gibt die Leitstelle an den Hermes-Agenten ab. Der Betreiber muss dafür nichts tun außer es zu
  sagen („nebenher: …“) oder die Leitstelle erkennt es an der Aufgabe (Vorschlag: zuerst nur auf Zuruf).
- F6: Am Ende jeder Aufgabe, und gesammelt für alle Nebenaufgaben, gibt es EINEN Bericht: was erledigt ist, was nicht,
  was offen blieb. Er erscheint als Text und wird auf Wunsch vorgelesen.
- F7: Keine Rückfragen heißt: Der Agent hält nie an, um zu fragen. Bleiben dürfen ein Stopp (Taste oder Zuruf) und
  ein Protokoll je Aufgabe. Beides ist keine Rückfrage.
- F8: Berechtigungen gelten je Bereich (zum Beispiel Bank, Passwortspeicher, Bezahlen, Postfächer). Jeder Bereich hat
  eine Stufe: frei, oder „nur nach Sprecherprüfung“. Eine bestandene Prüfung gilt für eine begrenzte Zeit.
- F9: Sprecherprüfung: einmal hinterlegte Stimmprobe gegen eine Live-Aufnahme. Zusatz des Entwurfs: Der Dienst gibt
  einen zufälligen Satz zum Nachsprechen vor, damit eine abgespielte Aufnahme nicht reicht. Für die höchste Stufe ist
  ein zweiter Nachweis vorgesehen (Bestätigung am Telefon); den kann der Betreiber streichen.
- F10: Freefall bekommt einen eigenen freien Port aus der Port-Registry. Sein Vorgabe-Port ist bei uns vergeben.
- F11: Telefon später über denselben Sprachdienst: Er nimmt Aufnahmen über das private Netz mit Schlüssel an. Der
  Messenger-Weg bleibt für Desktop-Aufgaben gesperrt, bis die Berechtigungen stehen.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Taste halten, auf Deutsch oder Englisch sprechen, und der Desktop Space führt es aus.
- Der Betreiber sieht zu und kann jederzeit stoppen.
- Nebenaufgaben laufen bei einem Helfer, und es kommt ein gebündelter Bericht.
- Freefall und die heutige Schleife lassen sich an denselben Aufgaben vergleichen.

Nicht-Ziele: die heutige Automatisierung ablösen (eigener späterer Schritt); ein Weckwort; Diktieren in beliebige
Textfelder; ein Erkenner auf dem Server oder am Mini-PC; die Sprach-App mit dem Echtzeit-Modell reparieren.

Anti-Ziele:
- Etwas wird ausgeführt, das niemand gesagt hat (falsch erkannter Satz ohne Anzeige dessen, was verstanden wurde).
- Ein Bereich mit Sprecherprüfung wird ohne bestandene Prüfung berührt.
- Eine Aufnahme oder Stimmprobe verlässt den Rechner.
- Zwei Ausführer bedienen gleichzeitig Maus und Tastatur.

## Stand heute (von einer lesenden Erkundung am 22.12. berichtet; die mit * markierten Punkte selbst nachgeprüft)

- Es gibt drei getrennte Sprach-Stränge, keiner ist mit dem Desktop Space verbunden:
  - Die Sprach-App nutzt ein Echtzeit-Modell und einen Erkenner in der Cloud. Ihr Start ist derzeit kaputt (sie
    importiert einen Agenten, den es nicht mehr gibt).
  - Im Desktop Space liegt ein Sprachmodul mit eigenen Wegen (`/api/voice/command` und weitere). Der Router ist nie
    eingehängt, die Sprache ist fest Deutsch.
  - Der lokale Erkenner des Sales-Space läuft am PC: eine Datei je Anfrage, kleines Modell, Vorgabe Deutsch, leer
    heißt automatisch erkennen, Zugang mit Schlüssel im Kopf der Anfrage.*
- Desktop-Schleife: Eine Aufgabe kommt über `/api/multihop/execute` ins Brain und läuft in
  `brain/the_brain/core/desktop_schleife.py` (`fuehre_aufgabe`, höchstens 8 Runden und 480 Sekunden*). Zurück kommen
  Zustand, Grund und Text; im Hintergrund nur eine Kennung.
- Schalter: Echte Klicks nur mit `VIBEMIND_DESKTOP_AUSFUEHREN=1`*, sonst Trockenlauf. Eine STOP-Datei hält alles an.
  `VIBEMIND_DESKTOP_RUECKFRAGE=1`* und `VIBEMIND_DESKTOP_NUR_GETIPPT=1`* schalten auf streng; dann wird Gesprochenes
  blockiert. Wer denkt, wählt `VIBEMIND_DESKTOP_AGENT=hermes|brain`*.
- Der Messenger-Weg kann nie eine Desktop-Aufgabe starten (`AUSSEN` in `desktop_freigabe.py`*).
- Es gibt kein Weckwort, kein „Taste halten“, keinen signierten Nachweis „vom Betreiber gesprochen“ und niemanden,
  der das Aufgabenbuch liest und einen gebündelten Bericht gibt.
- Freefall (im Quelltext des Projekts gelesen, nicht ausprobiert): Der Windows-Teil ist eine Vorschau. Er nimmt
  Aufträge als Text an, noch keine Sprache. Das Klicken ist dort noch gesperrt. Sein Planer schickt immer
  Bildschirmbilder an das Modell. Ein Stopp per doppelter Esc-Taste ist eingebaut. Es ist nur ein MCP-Server und
  benutzt selbst keine fremden MCP-Werkzeuge.
- Unser Abo-Zugang reicht nur Text an das Modell weiter und verwirft Bilder.*

## Wege (erwogen)

- A: Ein fertiges offenes Diktier-Programm, das Gesprochenes an den Cursor tippt. Verworfen vom Betreiber: Wir
  brauchen etwas, das wir selbst pflegen, mehrere Sprachen abdeckt und für die Ausführung sorgt.
- B: Die Sprach-App mit dem Echtzeit-Modell reparieren und an den Desktop hängen. Verworfen: Erkenner in der Cloud,
  abgerechneter Schlüssel, und der Strang ist kaputt.
- C: Eigener Sprachdienst auf dem vorhandenen lokalen Erkenner, davor „Taste halten“, dahinter eine Leitstelle mit
  zwei Ausführern. Gewählt.
- D: Nur Freefall, die heutige Schleife sofort ablösen. Verworfen: Der Windows-Teil ist eine Vorschau, und der
  Betreiber will beide zuerst nebeneinander.

## Festlegungen

### Sprachdienst

- Eigener Dienst im Desktop Space, startet mit dem Space, eigener Port aus der Registry, nur am eigenen Rechner
  erreichbar. Gesundheitsweg wie bei den anderen Diensten.
- Aufnahme: Taste halten, loslassen beendet. Die Aufnahme bleibt im Arbeitsspeicher und wird nach der Erkennung
  verworfen.
- Erkennung: lokales Modell, Sprache automatisch. Der Dienst zeigt sofort an, was er verstanden hat, bevor die
  Aufgabe läuft. Das ist eine Anzeige, keine Rückfrage; ein Zuruf oder die Stopp-Taste bricht ab.
- Übergabe an die Leitstelle mit Herkunft „gesprochen“ und einem Nachweis aus einem Schlüssel, den nur der
  Sprachdienst kennt. Die strengen Schalter der Schleife lassen diese Herkunft durch, wenn der Nachweis stimmt.

### Leitstelle

- Ein Eingang im Brain für alle Desktop-Aufträge: Text, Herkunft, Antwortweg. Sie wählt den Ausführer, sorgt dafür,
  dass immer nur einer Maus und Tastatur hat, und trägt jede Aufgabe ins Aufgabenbuch ein.
- Nebenaufgaben gehen an den Hermes-Agenten und laufen ohne Maus und Tastatur, soweit möglich.
- Bericht: Die Leitstelle liest das Aufgabenbuch und gibt nach jeder Hauptaufgabe und auf Zuruf („was ist fertig?“)
  einen gebündelten Bericht.

### Zwei Ausführer

- Heutige Schleife: unverändert, sie bekommt ihre Aufträge künftig über die Leitstelle.
- Freefall: als zweiter Ausführer, Auftrag als Text. Der Planer läuft am PC. Welches Modell ihn antreibt, klärt
  Stufe 0; drei Möglichkeiten stehen unter „Offene Punkte“.
- Vergleich: ein fester Satz von Probeaufgaben (Vorschlag: zehn alltägliche Aufgaben des Betreibers). Gemessen werden
  Erfolg, Dauer und Zahl der nötigen Eingriffe. „Deutlich besser“ heißt: mehr Aufgaben geschafft und keine langsamer.

### Berechtigungen und Sprecherprüfung

- Eine Liste von Bereichen mit Stufe, vom Betreiber gepflegt. Der Agent fragt nicht; er bekommt bei einem gesperrten
  Bereich eine Ablehnung und berichtet sie am Ende.
- Sprecherprüfung als Teil des Sprachdienstes: Stimmprobe einmal hinterlegen, bei Bedarf Zufallssatz nachsprechen,
  Vergleich lokal. Das Ergebnis schaltet die betroffenen Bereiche für eine begrenzte Zeit frei.
- Stimmprobe und Vergleich bleiben am Rechner.

## Stufen (je eigener Plan, je eigenes Ausrollen mit Ja des Betreibers je Schritt)

0. Versuch: Der Betreiber installiert Freefall selbst und probiert drei Aufgaben. Dazu wird gemessen, welcher
   Modellweg trägt und welche Ports frei sind. Ergebnis ist ein Befund, kein Code.
1. Sprachdienst am PC bis zur heutigen Schleife: Taste halten, sprechen, Anzeige des Verstandenen, Aufgabe läuft,
   Bericht als Text.
2. Leitstelle mit Freefall als zweitem Ausführer und dem Satz von Probeaufgaben.
3. Helfer für Nebenaufgaben und gebündelter Bericht, auf Wunsch vorgelesen.
4. Berechtigungen mit Sprecherprüfung.
5. Telefon.
6. Zusammenführen oder Ablösen, nach dem Vergleich.

## Fehlerfälle

- Nichts oder Unsinn erkannt: Der Dienst zeigt es an und startet keine Aufgabe.
- Der gewählte Ausführer läuft nicht: Die Leitstelle meldet das und weicht nicht still auf den anderen aus.
- Zwei Aufträge kurz hintereinander: Der zweite wartet oder wird zur Nebenaufgabe, je nach Zuruf.
- Sprecherprüfung nicht bestanden: Der Bereich bleibt zu, die Aufgabe läuft ohne ihn weiter und berichtet es.
- Stopp: hält den laufenden Ausführer sofort an; der Bericht nennt, was bis dahin geschah.

## Tests

- Sprachdienst: Erkennung mit festen Probeaufnahmen in Deutsch und Englisch; Nachweis der Herkunft; ohne Nachweis
  bleibt Gesprochenes bei strengen Schaltern blockiert.
- Leitstelle: nie zwei Ausführer gleichzeitig an Maus und Tastatur; Eintrag im Aufgabenbuch je Aufgabe; Bericht.
- Berechtigungen: gesperrter Bereich ohne Prüfung wird abgelehnt; Freischaltung läuft ab.
- Alle Tests im Trockenlauf, ohne echte Klicks und ohne Modellaufruf. Der Vergleich mit echten Klicks ist ein
  eigener, vom Betreiber gestarteter Lauf.

## Offene Punkte für den Betreiber

1. Modell für Freefall: entschieden vom Betreiber am 22.12., es muss über das Abo laufen. Er verweist auf unseren
   eigenen Bildschirm-Dienst im Desktop Space. Daraus folgen zwei Wege, die Stufe 0 beide misst:
   (a) Text statt Bild: Der Planer bekommt, was unser Dienst schon liefert (gelesener Bildschirmtext, Liste der
   Bedienelemente, Suche nach einem Element), und kein Bildschirmbild. Das geht über den Abo-Zugang, wie er ist.
   (b) Bild als Datei: Der Abo-Zugang legt das Bildschirmbild als Datei ab, und das Modell liest sie mit seinem
   Datei-Werkzeug. Ob das trägt und wie lange es je Schritt dauert, ist nicht gemessen.
   Ein abgerechneter Schlüssel und ein Modell auf dem Server scheiden aus.
2. Bereiche mit Sprecherprüfung: entschieden vom Betreiber am 22.12.: Bank und Bezahlen, Passwörter, Löschen,
   öffentliches Posten, das Versenden von Mails und Systemeinstellungen. Alles andere ist frei.
3. Weckwort: entschieden vom Betreiber am 22.12.: erst einmal keins. Auslöser bleibt „Taste halten“.
4. Messlatte: entschieden vom Betreiber am 22.12.: die Aufgaben, die am häufigsten gemacht werden, etwa die
   Textverarbeitung, die Tabellenkalkulation und den Browser bedienen. Er ist beim Vergleich dabei und macht mit.
   Die zehn Aufgaben werden deshalb zu Beginn von Stufe 2 mit ihm zusammen aufgeschrieben, nicht vorab festgelegt.
5. Bericht: Festlegung der Koordination in seinem Auftrag, von ihm nicht ausdrücklich bestätigt: eine kurze
   Zusammenfassung wird vorgelesen, die Einzelheiten stehen schriftlich im Bericht.

Offen bleibt damit nur Punkt 1 (welcher der zwei Wege über das Abo trägt); das klärt Stufe 0.

## Dem Bauenden überlassen

Namen der Dienste und Dateien, die Taste, das Modell des Erkenners, wie lange eine Freischaltung gilt, Aufbau des
Berichts, Wortlaut der Anzeigen.
