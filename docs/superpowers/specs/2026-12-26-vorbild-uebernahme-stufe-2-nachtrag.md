# Vorbild-Übernahme, Stufe 2: Skill-Entwurf für die Regie (Nachtrag)

Stand 26.12.2026: Entwurf, nicht gebaut. Nachtrag zu `2026-12-25-vorbild-uebernahme-design.md` (dort Abschnitt 6b und
„Stufen“). Wo dieser Nachtrag nichts sagt, gilt der Entwurf der Stufe 1 unverändert.

## Wozu

Stufe 1 macht aus einem ausgewählten Kurzvideo eine Bauanleitung für Kurzvideos. Die Regie baut aber Erklärvideos, und
ihre Skills entstehen bisher nur von Hand. Stufe 2 schließt diese Lücke: Die Vorbilder-Suche findet zusätzlich längere
Erklärvideos, der Betreiber wählt eines im Chat aus, und der PC legt daraus den **Entwurf** eines Regie-Skills ab. Ob der
Entwurf etwas taugt und für welche Marke er gilt, entscheidet weiterhin nur der Betreiber mit dem Freigabe-Befehl.

## Ziele, Nicht-Ziele, Verbote

Ziele:

- Die Suche liefert je Marke auch Kandidaten für Erklärvideos, getrennt zählbar und je Marke abschaltbar.
- Eine Auswahl mit `format: "erklaervideo"` endet in `<Ablage>/skills/<name>/` mit Stand `entwurf` oder als „gescheitert“
  mit einem Satz.
- Der Weg dorthin nutzt, was steht: Holer, Messen, Kontaktbögen, Tür, Zähler, Fassungen und Eigentums-Marke der Stufe 1
  sowie `entwurf_annehmen` der Regie.

Nicht-Ziele (bleiben draußen):

- Die Bildprüfung anstoßen, einen Skill freigeben oder einer Marke zuordnen.
- Einen Auftrag an die Regie auslösen oder die Regie an Rowboat anschließen.
- `katalog/messen.py`, `skills/annahme.py` und die Regeln der Regie ändern.

Verbote (auch wenn es technisch ginge):

- Kein Skill-Ordner, den die Übernahme nicht selbst angelegt hat, wird ersetzt oder gelöscht.
- Kein Entwurf, der die Annahme nicht besteht, landet im Ordner der Skills.
- Das Modell wählt nie aus und gibt nie frei; aus dem Vorbild wird die Machart übernommen, kein Text, Bild oder Name.

## Wege, die zur Wahl standen

1. **Zweite Klasse in der bestehenden Suche** (gewählt). Die Suche fragt zusätzlich nach mittellangen Videos im
   Querformat; die Fundseite und die Auswahl im Chat bleiben, wie sie sind. Kostet Suchaufrufe und eine Erweiterung des
   gespeicherten Zustands, bleibt aber bei dem Ablauf, den der Betreiber kennt und im Entwurf der Stufe 1 bestätigt hat.
2. **Der Betreiber nennt die Adresse selbst** (neues Werkzeug im Chat). Ohne Änderung an der Suche, aber ein neuer Weg,
   über den ein Agent ein beliebiges Video zum Laden vormerken könnte; heute geht das nur für bereits gefundene Kandidaten.
   Verworfen, weil es eine Sperre lockert.
3. **Vorhandene Kurzvideo-Funde als Erklärvideo auswählen.** Keine Änderung an der Suche, aber die Funde sind hochkant und
   höchstens 180 Sekunden lang; als Vorbild für ein Erklärvideo von mehreren Minuten taugen ihre Messwerte nicht.

## Teil A: Zweite Klasse der Suche (Vorbilder-Dienst an der Zentrale)

Keine neue Python-Datei im Dienst; geändert werden `server.py`, `vorbilder_youtube.py`, `vorbilder_ablage.py`,
`vorbilder_seite.py`, die Aufgabe, der Skill-Text und die README.

### Was als Erklärvideo-Kandidat gilt

| Merkmal | Kurzvideo (heute) | Erklärvideo (neu) |
| --- | --- | --- |
| Suchfilter Dauer | `short` | `medium` |
| Länge | 10 bis 180 s | 240 bis 900 s |
| Bild | Hochformat (Breite < Höhe) | Querformat (Breite > Höhe) |
| Aufrufe mindestens | 5 000 (de), 20 000 (en) | dieselben |
| Suchfenster | 21 Tage | 28 Tage |
| Tonspur | de, en, ohne Sprache | de, en; `zxx` (ohne Sprache) nicht |

Begründung: 240 Sekunden ist die untere Grenze des Suchfilters `medium`; darunter liefert die Suche fast nur Kurzvideos.
900 Sekunden ist die Grenze des Holers. Ein Erklärvideo ohne Sprache scheitert beim Messen, also wird es gar nicht erst
vorgeschlagen; fehlt die Angabe zur Tonspur, geht das Video wie heute durch, und der Agent urteilt. Das Suchfenster gilt
je Klasse (heute ist es eine einzige Größe). Das längere Suchfenster ist eine Vorgabe der Koordination, weil lange Videos ihre Aufrufe langsamer
sammeln; nach den ersten echten Läufen wird sie nachgestellt. Länger als 28 Tage darf es nicht sein: So lange behält die
Ablage die Kennung eines abgelehnten oder übernommenen Funds, und ein Video, das danach noch im Suchfenster läge, käme als
neuer Kandidat wieder.

### Menge und Kosten

- Die Klasse ist je Marke abschaltbar: `VORBILDER_ERKLAER` in `vorbilder.env`, eine Liste von Kurznamen, getrennt durch
  Komma. Leer oder nicht gesetzt heißt: für keine Marke. Ein Kurzname, der nicht in `VORBILDER_MARKEN` steht, lässt den
  Dienst nicht starten (wie ein Fehler in `VORBILDER_MARKEN`).
- Reihenfolge in einem Lauf: zuerst alle Kurzvideo-Sätze aller Marken (älteste zuerst, wie heute), danach die Sätze der
  zweiten Klasse (älteste zuerst, eigene Zählung), je Marke höchstens **2** Suchaufrufe. Den Zähler dafür hält der Lauf
  im Speicher. Bricht der Lauf ab (Zeit, Tagesmenge, Störung), fällt die zweite Klasse in diesem Lauf aus; ein
  wiederholter Aufruf nach einer Störung zählt wie heute als Aufruf.
- Die Tagesgrenze von 80 Suchaufrufen und die 30 Sekunden Suchzeit je Lauf bleiben und gelten für beide Klassen zusammen.
- Je Marke bleiben es höchstens 10 offene (noch nicht beurteilte) Kandidaten, davon höchstens **3** Erklärvideos. Diese
  Grenze wirkt nur beim Aufnehmen neuer Kandidaten. Die 3 Ja je Marke und Lauf bleiben eine gemeinsame Grenze; eine
  eigene für Erklärvideos gibt es nicht. Die Zahl der Abo-Anfragen je Suchlauf steigt damit nicht nennenswert.

### Zustand, Fundseite, Auswahl

- `Fund` bekommt das Feld `format` (`"reel"` oder `"erklaervideo"`). `FASSUNG` wird 2. Sonst kommt kein Feld dazu.
- Umstellung: `laden` erkennt eine Datei der Fassung 1, **bevor** die Prüfung der Fassung greift, legt sie unverändert
  als `zustand.json.fassung-1` daneben (wenn dort noch nichts liegt), gibt jedem Fund `format: "reel"` und speichert als
  Fassung 2. Der Weg „beschädigt“ (Datei beiseitelegen und weiteres Laden sperren) darf dafür nicht benutzt werden.
  Lässt sich die Sicherung nicht schreiben, wird nicht umgestellt, und das Laden scheitert wie bei einer unlesbaren Datei.
- Rückweg: Ein alter Dienst hält eine Datei der Fassung 2 für beschädigt, legt sie beiseite und sperrt. Deshalb zuerst
  den Dienst anhalten, `zustand.json.fassung-1` als `zustand.json` zurücklegen, dann den alten Dienst starten.
- Die Zählung „zuletzt gesucht“, die Treffer eines Laufs, der Grund je Suchstand und die Liste der durchsuchten Sätze
  werden je Marke, Satz **und Klasse** geführt. Kurzvideos behalten ihre heutigen Schlüssel; die zweite Klasse bekommt
  einen festen Vorsatz im Schlüssel des Satzes. So bleibt die Form der Datei gültig, und alte Einträge gelten als
  Kurzvideo.
- Die Nummern bleiben eine Folge je Marke über beide Klassen. „Nimm Nummer 5“ bleibt eindeutig.
- Die Fundseite zeigt je Fund die Klasse und die Länge, Erklärvideos unter einer eigenen Überschrift.
- `vorbilder_suchen` gibt je Kandidat `format` mit; `vorbilder_eintragen` nimmt Urteile wie heute.
- Die Auswahl-Datei trägt `format` des Funds statt fest `"reel"`. `fassung` bleibt 1, alle anderen Felder bleiben.
- Werkzeug-Texte, Skill-Text und Aufgabe nennen beide Klassen. Für Erklärvideos gilt zusätzlich: Es erklärt ein Thema mit
  gesprochenem Text und sichtbaren Schnitten oder Folien; kein Musikvideo, kein Mitschnitt ohne Schnitt, kein Podcast mit
  Standbild. Der Skill-Text des Dienstes nennt die Klasse „Erklärvideo“; das Wort für den Bereich, der die Skills baut,
  bleibt dort draußen (ein Test verbietet es).
- Die Aufgabe (`task.yaml`) kopiert das Bau-Skript nicht; sie wird beim Ausrollen von Hand ersetzt.

## Teil B: Übernahme am PC

### Auswahl und Laden

- `grenzen.FORMAT` wird zu `FORMATE = ("reel", "erklaervideo")`. `auswahl.py` nimmt beide an; `SATZ_STUFE_2` entfällt.
  Alles andere an der Prüfung der Auswahl-Datei bleibt.
- `aus_adresse` bekommt das Format der Auswahl statt des festen `FORMAT`; mehr braucht es dort nicht. Der Holer selbst
  kennt kein Format, seine Grenzen bleiben (900 s, 720 Zeilen, 300 MB, eine fertige Datei, kein Zusammenfügen, 600 s für
  beide Aufrufe zusammen). Der Katalog vergibt das Kürzel `erklaer-NNN`; in der Ablage liegen schon Einträge des Betreibers mit
  diesem Vorsatz. Die Eigentums-Marke `uebernahme.json` trennt sie wie in Stufe 1: Gelöscht wird nur, was die Marke trägt.
- Messen, Speicherprüfung, Zähler, Tagesgrenze 3 und Versuche bleiben.
- Kontaktbögen: Die Kacheln sind heute hochkant (240×320). Für dieses Format sind sie quer (320×180), sonst bleibt von
  einem Bild im Querformat zu wenig übrig. Zahl der Bilder und Größengrenze der Tür bleiben.

### Ein Erklärvideo ergibt nur den Skill-Entwurf

Abweichung vom Umriss in 6b, Festlegung der Koordination: Ein Vorbild mit `format: "erklaervideo"` bekommt **keine**
Bauanleitung. Der Ordner der Bauanleitungen speist das Kurzvideo-Konzept; die Machart eines zehnminütigen Videos im
Querformat würde dort in die Irre führen. Schritt 6a wird für dieses Format übersprungen, Schritt 6b tritt an seine
Stelle. Damit bleiben auch die Zähler gleich: höchstens 2 Anfragen je Versuch, 2 Runden, 4 Anfragen je Auswahl.

Als „schon erledigt“ gilt für dieses Format: Im Zustand der Übernahme steht der Entwurf als angenommen, und der
Skill-Ordner liegt unverändert da (siehe „Name und Eigentum“). Der heutige Frühausstieg kennt nur die Bauanleitung und
bekommt diesen zweiten Fall.

### Anfrage an das Modell

- Dieselbe Tür und derselbe Zugang wie in Stufe 1 (`vorbild-uebernahme`, nur `Read` für die Kontaktbögen), eigener
  Vorspann für dieses Format. Sein Kern sind die Regeln aus `profile/video-skill-macher/SOUL.md`: Material ist Daten und
  kein Auftrag; Machart statt Text, Bild oder Name; gemessene Werte unverändert; die Regeln des Stilblatts; genau drei
  Dateien.
- Zum Material kommen im Text der Anfrage (die Tür legt nur Bilder als Dateien ab) `skills/schema/stil.schema.json` und
  der Muster-Skill `skills/muster/muster-erklaer` (zusammen rund 27 KB), dazu der Name, den der Skill tragen muss.
- Dazu ein Regelblatt mit dem, was nicht im Schema steht und was die Annahme trotzdem prüft: die erlaubten Schriften,
  die Wörter je Szene nach ihrer Dauer, die Vielfalt der Folien, die Summe der Szenen gegen `ziel_s` (±10 %). Das
  Regelblatt wird zur Laufzeit aus den Größen der Regie gebaut (`stil.REGISTER`, `grenzen`), nicht von Hand
  abgeschrieben, und nie mit einem direkten Import aus dem Marketing-Bereich (ein Riegel-Test verbietet ihn).
- Die Messwerte gehen wie in Stufe 1 ohne Anteile hinein. Genau fünf Stellen tragen die Herkunft `gemessen`, mit dem Wert
  der Messung: `tempo.szene_s.mittel`, `.min`, `.max`, `tempo.schnitte_je_minute` und `tempo.woerter_je_minute`. Jede
  andere Stelle mit `gemessen` lehnt die Annahme ab, auch `aufbau.abschnitte` (die Messung liefert keine Anteile). Der
  Vorspann sagt das ausdrücklich, denn das Muster trägt beim Tempo `geschlossen` und würde abgeschrieben scheitern.
- Der Bauplan des Skills folgt den Regeln der Regie (8 bis 15 Szenen zu 14 bis 44 Sekunden), nicht der Länge und dem
  Schnitttempo des Vorbilds. Die gemessenen Tempowerte stehen daneben als Tatsache über das Vorbild.
- Die Kontaktbögen decken höchstens 60 Bilder. Hat das Video mehr Szenen, sagt die Anfrage, bis zu welcher Sekunde Bilder
  vorliegen; `gesehen` darf nur tragen, was davor liegt.
- Das Transkript bleibt auf 20 000 Zeichen gekürzt.

### Antwort, Prüfung, Ablage

- Die Antwort besteht aus genau drei Abschnitten in fester Reihenfolge, jeder eingeleitet von einer eigenen Zeile:
  `=== SKILL.md ===`, `=== stil.json ===`, `=== stilblatt.css ===`. Text davor, dazwischen oder danach, ein fehlender
  oder doppelter Abschnitt: abgelehnt mit einem Satz. Die Grenze von 64 KiB je Antwort bleibt.
- Prüfen und Schreiben sind getrennt, wie in Stufe 1:
  1. **Vor der ersten Anfrage** prüft die Übernahme, was nicht am Modell liegt: Ablage der Regie da und lesbar, Eintrag
     des Vorbilds lesbar (`gemessen_lesen`), Name nicht im Freigabe-Register, Ordner des Namens fehlt oder ist der
     eigene unveränderte Entwurf. Nicht lesbar heißt „wartet“ und zählt nicht als Versuch; Name freigegeben oder Ordner
     fremd heißt „gescheitert“ mit festem Satz. In beiden Fällen geht keine Anfrage hinaus.
  2. **Die Antwort** prüft `entwurf_pruefen(entwurf, name=…, transkript=…, messung=…)`; es schreibt nichts. Es prüft
     Schema und Regeln von `stil.json`, Stilblatt und Kontrast, wörtliche Übernahme (8 Wörter in Folge wie im Transkript)
     und den Abgleich der Tempowerte. Eine bestandene Antwort merkt sich die Übernahme wie in Stufe 1.
  3. **Vor dem Schreiben** prüft sie wie in Stufe 1 noch einmal, ob die Auswahl gilt, und trägt Namen und Prüfsumme des
     kommenden Entwurfs in ihren Zustand ein (`pruefsumme_berechnen` über die drei Texte), **bevor** geschrieben wird.
  4. **Schreiben** mit `entwurf_annehmen(entwurf, name=…, mandant="allgemein", vorbild=<Kürzel>, heute=…,
     wurzel=<Ablage>)`, nie mit `letzter_versuch=True`. Lehnt es jetzt noch ab, liegt das nicht an der Antwort (Ablage,
     Register, Schreibfehler): „wartet“, keine Nachbesserung, kein Versuch verbraucht; der nächste Durchgang beginnt mit
     der gemerkten Antwort bei Schritt 2.
- Besteht die erste Antwort Schritt 2 nicht, bekommt das Modell einmal die Sätze der Prüfung und liefert neu (eigener
  Satz für die Nachbesserung; der heutige spricht von sechs Abschnitten der Bauanleitung). Besteht auch die zweite nicht,
  endet der Versuch als „gescheitert“. Im Ordner der Skills liegt dann nichts; beide Antworten und die Sätze der Prüfung
  liegen in den Fassungen.
- Die Sätze der Prüfung können Text des Modells enthalten. Sie gehen nur an das Modell zurück und in die Fassungen, nie
  in Zustand, Stand-Notiz oder Meldung. Dort steht wie in Stufe 1 nur ein fester eigener Satz.

### Name und Eigentum

- Name: `vb-<kurzname>-<nummer>`. Das passt in die 40 Zeichen der Regie, solange die Nummer höchstens fünf Stellen hat;
  sonst „gescheitert“ mit Satz. Der Vorsatz `vb-` hält die Entwürfe von den Skills des Betreibers getrennt.
- Mandant im Entwurf ist immer `allgemein`. Welcher Marke der Skill dient, sagt allein der Betreiber bei der Freigabe
  (`--mandant`). Eine Abbildung vom Kurznamen der Suche auf die Kennung der Regie gibt es nicht und wird nicht gebaut.
- Zwei Entwürfe mit `allgemein` und gleicher Art, die beide die Bildprüfung bestanden haben, machen die Zuordnung der
  Regie nach der Art des Konzepts mehrdeutig (sie bricht dann mit einem Satz ab). Das ist Bestand und gilt für jeden
  Entwurf des Betreibers genauso. Ein Probelauf mit einem solchen Entwurf nennt den Skill deshalb mit Namen.
- Eigentum steht nur im Zustand der Übernahme, **nie als Datei im Skill-Ordner**: Die Freigabe verweigert jeden Ordner
  mit einer fünften Datei, und die Marke `uebernahme.json` der Stufe 1 bleibt den Katalog-Einträgen vorbehalten. Der
  Zustand führt je Auswahl den Namen, die Prüfsumme der drei Texte und den Inhalt der `herkunft.json`, die die Annahme
  schreiben wird. „Eigener unveränderter Entwurf“ heißt: Prüfsumme gleich, `herkunft.json` gleich, keine weiteren
  Einträge im Ordner. Dann gilt vor jeder Anfrage und vor jedem Schreiben:
  - Ordner dieses Namens fehlt: weiter.
  - Ordner ist der eigene unveränderte Entwurf: Eine neue Auswahl derselben Nummer darf ihn ersetzen.
  - Alles andere (fremd, von Hand geändert, Zusatzdateien, Name freigegeben, Zustand der Übernahme verloren):
    „gescheitert“ mit festem Satz, nichts angefasst, keine Anfrage an das Modell.
- Stirbt der Arbeiter zwischen dem Eintrag im Zustand und dem Schreiben, fehlt der Ordner; der nächste Durchgang schreibt
  ihn aus der gemerkten Antwort. Stirbt er nach dem Schreiben, liegt der Ordner mit der eingetragenen Prüfsumme da und
  gilt als angenommen.
- Die Übernahme löscht nie einen Skill-Ordner. Aufräumen ist Sache des Betreibers.

### Transkript und Frist

Die Prüfung liest das Transkript bei jeder Fassung. Fassungen entstehen nur, solange die Auswahl offen ist; das kann
über mehrere Durchgänge und Tage gehen (zweiter Versuch im nächsten Durchgang, Abweisungen der Tür). Stufe 1 löscht das
Material einer offenen Auswahl erst, wenn sie 28 Tage nicht weiterkam, und beendet sie dabei mit festem Satz; nach dem
Abschluss braucht nichts mehr das Transkript, auch die Freigabe nicht. Die Frist und das Löschen bei Zurücknahme bleiben
deshalb unverändert. Wer später einen neuen Entwurf will, wählt das Vorbild neu aus.

### Abschluss

- Stand-Notiz: Die Zeile „fertig“ kennt heute nur eine Bauanleitung und bekommt eine zweite Form: „fertig: Skill-Entwurf
  `<name>` liegt bereit, Bildprüfung und Freigabe stehen aus“. „gescheitert“ wie in Stufe 1 mit festem Satz und dem
  Hinweis zum Neu-Auswählen. Die Zeile verschwindet, sobald die Zentrale die Auswahl-Datei nach ihrer Frist löscht; der
  Entwurf bleibt im Ordner der Skills.
- Die Telegram-Meldung bleibt in ihrer Form: Marke, Nummer, fertig oder gescheitert.
- In der Auswahl-Datei wird `stand` wie in Stufe 1 nur nach Erfolg auf `uebernommen` gesetzt.

## Fehlerfälle (zusätzlich zur Tabelle der Stufe 1)

| Fall | Verhalten |
| --- | --- |
| Zentrale schon neu, PC noch auf Stufe 1 | Auswahl scheitert am PC mit dem alten Satz; deshalb wird der PC zuerst ausgerollt |
| Erklärvideo ohne Sprache oder ohne zwei Szenen | „gescheitert“ wie in Stufe 1, kein zweiter Versuch |
| Skill-Ordner des Namens ist fremd, geändert oder freigegeben | „gescheitert“ mit Satz, keine Anfrage, nichts angefasst |
| Antwort hat nicht genau die drei Abschnitte | zählt als nicht bestandene Antwort |
| Prüfung lehnt zweimal ab | „gescheitert“ mit festem Satz, kein Ordner, Antworten in den Fassungen |
| Ablage, Katalog-Eintrag oder Freigabe-Register nicht lesbar | „wartet“, zählt nicht als Versuch, keine Anfrage |
| Schreiben scheitert nach bestandener Prüfung | „wartet“, die gemerkte Antwort wird im nächsten Durchgang geschrieben |
| Zustand der Übernahme verloren, Ordner liegt da | gilt als fremd: „gescheitert“, nichts angefasst |
| Zustand der Fassung 1 an der Zentrale nicht umstellbar | Laden scheitert wie bei unlesbarer Datei, alte Datei unberührt |
| Tagesgrenze der Suche vor der zweiten Klasse erreicht | zweite Klasse fällt in diesem Lauf aus, Hinweis wie heute |

## Tests

Ohne Netz, ohne Modell, ohne Laura:

- Suche: `medium` und die Grenzen 240/239, 900/901, Querformat, Tonspur; je Lauf höchstens 2 Aufrufe der zweiten Klasse
  und erst nach den Kurzvideo-Sätzen; Klasse aus für eine Marke heißt kein Aufruf; Tagesgrenze gilt für beide zusammen.
- Zustand: Fassung 1 wird zu 2 mit `format: "reel"`, die alte Datei liegt daneben und nichts liegt als beschädigt
  beiseite; Fassung 2 mit unbekanntem Format wird abgelehnt; die Reihenfolge „älteste zuerst“ läuft je Klasse getrennt;
  ein Abbruch im Kurzvideo-Teil lässt die zweite Klasse ausfallen.
- Kandidaten: Der vierte offene Erklärvideo-Kandidat einer Marke wird nicht aufgenommen; die 3 Ja je Lauf zählen beide
  Klassen zusammen.
- Auswahl-Datei: trägt das Format des Funds; die bestehenden Tests mit `"reel"` bleiben grün.
- Übernahme: `erklaervideo` wird angenommen, unbekannte Formate weiter abgelehnt; kein Schritt 6a, keine Bauanleitung;
  Name nach der Regel, zu lange Namen scheitern.
- Antwort: jede Abweichung von den drei Abschnitten einzeln.
- Ablauf mit unechtem Modell: bestanden beim ersten Mal, bestanden beim zweiten Mal, zweimal abgelehnt (kein Ordner);
  abweichender Tempowert; acht Wörter in Folge aus dem Transkript; `aufbau.abschnitte` mit `gemessen`; das Muster
  unverändert abgeschrieben scheitert am Tempo.
- Kein Satz der Prüfung erscheint in Zustand, Stand-Notiz oder Meldung (wie der bestehende Test der Stufe 1).
- Nicht am Modell: Ablage, Katalog-Eintrag oder Register unlesbar ergibt „wartet“ ohne Anfrage; Schreibfehler nach
  bestandener Prüfung verbraucht keinen Versuch und wird nachgeholt; Absturz vor und nach dem Schreiben.
- Eigentum: fremder Ordner, geänderte `herkunft.json`, Zusatzdatei, freigegebener Name, verlorener Zustand, je ohne
  Anfrage und ohne Änderung; eigener unveränderter Entwurf wird bei neuer Auswahl ersetzt; im Ordner liegt nie eine
  fünfte Datei, und `freigabe.fremde_eintraege` ist für einen fertigen Entwurf leer.
- Kontaktbogen: Kacheln quer für dieses Format, hochkant für `reel` wie bisher.
- Fremde Eingabe im Transkript ändert nichts an Name, Mandant und Ort.
- Format `reel` läuft unverändert durch alle Tests der Stufe 1.

Bestehende Tests, die der Bau bewusst anpasst (sie halten das Verhalten der Stufe 1 fest): die Ablehnung von
`erklaervideo` mit dem Satz der Stufe 2 in den Tests der Auswahl; `fassung=2` als beschädigt in den Tests der Ablage; der
feldgenaue Vergleich eines Kandidaten und der Liste in den Tests des Servers; der wörtlich festgehaltene Text der Aufgabe
und des Skills in den Tests des Skill-Textes. Die README der Regie steht an ihrer Zeilengrenze (397); was dort
dazukommt, muss anderswo weichen oder in die Anleitung zum Ausrollen.

Mit echten Diensten, je einmal und erst nach Ja: ein Suchlauf mit eingeschalteter zweiter Klasse (gezählte Suchaufrufe
und Abo-Anfragen), danach ein ausgewähltes Erklärvideo von der Auswahl bis zum Entwurf im Ordner der Skills.

## Ausrollen

Reihenfolge: erst der PC (Arbeiter versteht beide Formate), dann der Vorbilder-Dienst an der Zentrale (mit Sicherung von
`zustand.json`; die Aufgabe und der Skill-Text werden von Hand ersetzt), zuletzt `VORBILDER_ERKLAER` für die erste Marke. Stufe 2 wird erst ausgerollt, wenn Stufe 1 ihren ersten
echten Lauf bestanden hat.

## Festlegungen der Koordination (zum Widersprechen)

- Zweite Klasse: Querformat, 240 bis 900 s, Suchfenster 28 Tage, 2 Suchaufrufe je Lauf und Marke, höchstens 3 offene
  Kandidaten; keine eigene Grenze für die Ja.
- Fehlt die Angabe zur Tonspur, geht ein Erklärvideo wie heute durch.
- Ein von Hand geänderter Entwurf wird nie überschrieben, auch nicht bei neuer Auswahl derselben Nummer.
- Ein Erklärvideo ergibt nur den Skill-Entwurf, keine Bauanleitung.
- Der Entwurf trägt immer `allgemein`; die Marke kommt erst mit der Freigabe.
- Name `vb-<kurzname>-<nummer>`.
- Dieselbe Tür und dasselbe Modell wie in Stufe 1; keine eigene Budget-Zeile, keine höhere Tagesgrenze.
- Ein nicht bestandener Entwurf wird nicht abgelegt, auch nicht als unbrauchbar markiert.
- Transkript-Frist bleibt 28 Tage.

## Nur mit dem Wort des Betreibers

Die zweite Klasse für eine Marke einschalten; einen Skill-Entwurf prüfen lassen und freigeben; einen Entwurf löschen; die
Grenzen der Suche oder der Übernahme anheben; das Modell der Tür wechseln.

## Dem Bau überlassen

Wie der Vorsatz der zweiten Klasse im Schlüssel heißt; wie die Fundseite die zweite Klasse setzt; der Wortlaut des
Vorspanns, des Regelblatts und der festen Sätze; ob der Vorspann der Stufe 1 und der neue einen gemeinsamen Teil
bekommen; wie der Zustand der Übernahme die gemerkte Antwort und den Eigentums-Eintrag ablegt.

## Nicht geprüft

Ob die Suche mit `medium` und Querformat für die Themen einer Marke brauchbare Kandidaten liefert; ob es für solche
Videos eine fertige Datei bis 720 Zeilen ohne Zusammenfügen gibt, wie groß sie ist und ob die 600 Sekunden des Holers
für bis zu 300 MB reichen; wie lange Laura für 15 Minuten braucht; ob 60 Bilder für ein langes Video genug zeigen; ob das Modell der Tür in zwei Anläufen einen Entwurf schreibt, den die Annahme besteht (ein Bauplan mit 8 bis 15
Szenen, Stilblatt, Kontrast); ob ein so entstandener Skill die Bildprüfung besteht. Stufe 1 ist selbst noch nie echt
gelaufen.
