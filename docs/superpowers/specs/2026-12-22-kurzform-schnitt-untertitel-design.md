# Kurzform: Schnitt und Untertitel am echten Ton (Entwurf, 22.12.2026)

Baut auf `2026-12-22-video-mischform-design.md` (Hochformat, Bildszene, Avatar-Szene, Clip-Szene) auf und liefert
Bausteine, die Stufe 2 von `2026-12-22-kurzvideo-nach-konzept-design.md` (Abschnitt „Werkbank: Kurzform“) später benutzt.
Zweig `cc/kurzform-schnitt` ab `origin/master` f213391e.

## Absicht

Der Betreiber bekam zum ersten Hochformat-Video die Rückmeldung, es sei „noch kein catchy Reel“. Daraufhin entstand
außerhalb der Werkbank von Hand ein Probe-Reel (27,6 s, 8 Sätze, 14 Einstellungen), das er in fünf Fassungen nach seinen
Rückmeldungen abgenommen hat („Ja, passt“). Die Werkbank kann nichts von dem, was dieses Muster ausmacht. Dieser Entwurf
bringt es in die Bausteine der Werkbank, damit ein Kurzvideo aus der Werkbank so geschnitten und untertitelt ist wie das
Muster. Maßstab ist die Wirkung, nicht die Korrektheit: schnell, aber mit Luft zwischen den Sätzen; Schnitte und
Untertitel sitzen auf der echten Stimme.

Das Muster liegt außerhalb des Repositorys beim Betreiber und wird nur gelesen. In das Repository kommen daraus Regeln
und Zahlen, keine Ton- oder Bilddateien.

## Was das Muster kann und die Werkbank nicht

Jeder Punkt stammt aus einer Rückmeldung des Betreibers zu einer der fünf Fassungen.

1. Untertitel Wort für Wort, das gesprochene Wort hervorgehoben.
2. Wortanfänge am echten Ton: Die Spracherkennung schlägt Sprechpausen dem nächsten Wort zu (gemessen bis 0,4 s zu früh).
3. Satzenden am echten Ausklingen: Die Erkennung meldet das letzte Wort bis 0,35 s zu früh zu Ende; wer danach schneidet,
   schneidet Wörter ab.
4. Eine Atempause von rund einer Drittelsekunde zwischen den Sätzen.
5. Weiche Blenden statt harter Schnitte; dasselbe Bild nie in sich selbst überblenden, dann eine durchgehende Einstellung.
6. Untertitel und Einblendungen enden mit ihrem Satz und stehen nie über dem nächsten Bild.
7. Mehrere kurze Einstellungen je Satz.

## Entscheidungen

- **Umfang (Festlegung der Koordination im Auftrag des Betreibers, 22.12., von ihm nicht ausdrücklich bestätigt):** alle
  sieben Punkte, in der Reihenfolge Ton, Untertitel, Bild, nur für das Hochformat. Lange Videos bleiben unverändert.
  Begründung der Koordination: Er hat die fünfte Fassung als Ganzes abgenommen, und jeder Punkt stammt aus einer seiner
  Rückmeldungen.
- **Grenze (von der Koordination bestätigt):** Den Weg „Konzept rein, Kurzvideo raus“ gibt es noch nicht (Stufe 2 des
  Kurzvideo-Entwurfs; heute setzt kein Code `szene["format"]`). Gebaut wird in die Bausteine; der Nachweis ist ein
  Probevideo, das durch dieselben Funktionen läuft wie später ein Auftrag. Selbst bestellen kann der Betreiber ein
  solches Video erst nach Stufe 2.
- **Gestaltung G1 bis G4 (Festlegungen der Koordination im Auftrag des Betreibers, 22.12., von ihm nicht ausdrücklich
  bestätigt):**
  - G1: Das gesprochene Wort ist fest gelb wie im abgenommenen Muster, nicht in der Akzentfarbe der Marke. Dazu passt
    seine Rückmeldung, die Bilder sollten nicht so stark von der Marke gefärbt sein.
  - G2: Im Hochformat fällt der dunkle Balken weg. Ein Schlagwort erscheint oben in der sicheren Zone und endet mit
    seinem Satz; ohne Schlagwort gibt es keine Einblendung. Die Beschriftung der Figur (Name und Schild) darf auf
    diesem Weg nicht wieder ins Bild kommen; ein Test hält das fest.
  - G3: Wort-Untertitel auf Bild-, Clip- und Figur-Schritten, auf Folien nicht. Kein Umbau der Folien.
  - G4: Kein festes Beschleunigen der Stimme. Schnitt, Pausen und Untertitel müssen bei jedem Sprechtempo sitzen, weil
    sie am echten Ton hängen; ein Test mit zwei Tempi hält das fest.
- **Zweige (Koordination):** Gebaut wird ab `master`; für `cc/folien-hoch` gibt es kein Ja zum Zusammenführen. Neues
  liegt so weit wie möglich in eigenen Dateien; die berührten Stellen stehen unter „Berührte Stellen“.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Jede Szene im Hochformat bekommt den neuen Schnitt (im Folgenden „Takt“): Ton nach Punkt 2 bis 4, Wort-Untertitel
  nach Punkt 1 und 6, Bildfolge nach Punkt 5 und 7. Es gibt keinen eigenen Schalter; `video_slides.format_von(szene)
  == "hoch"` entscheidet.
- Ein Prüfprogramm misst an einem fertigen Video dieselben Prüfgrößen, an denen das Muster abgenommen wurde.
- Ein dauerhaftes Probe-Skript im Repository baut aus Text, Schritten und einem Bildordner ein Probevideo durch die
  Strecke der Werkbank (sprechen, rendern, verbinden, prüfen).

Nicht-Ziele (später oder woanders):
- Stufe 2 des Kurzvideo-Entwurfs (Gliederung per Programm, Text nach Vorgabe, Migration, Übergabe).
- Inhalt des Musters: Schlusszeile mit Aufforderung, die große Null, der Wortlaut. Das gehört ins Konzept.
- Musik, festes Beschleunigen der Stimme (G4), bezahlte Stimme, bezahlte Bilder oder Clips, Mehrfachaufnahmen je Satz mit
  Auswahl.
- Untertitel oder Takt im Querformat.

Anti-Ziele:
- Das Querformat ändert sich nicht: Eine Szene ohne `format: "hoch"` ergibt byte-gleich dieselbe Komposition und
  dieselbe Tonspur wie vorher (`test_video_komposition_gleich.py` und die bestehenden Tests von `video_stimme` bleiben
  unverändert grün).
- Kein bezahlter Aufruf, auch nicht in Tests oder im Probe-Skript. Kein Laden aus dem Netz zur Laufzeit.
- Kein Untertitel und keine Einblendung steht über dem Bild des nächsten Satzes.
- Kein Wort wird abgeschnitten, um Tempo zu gewinnen.
- Öffentliches Repository: keine Namen von Personen, Marken, Rechnern; kein Stimm-, Bild- oder Videodienst beim Namen;
  keine Schlüssel; keine Ton- oder Bilddateien des Musters.

## Stand heute (gelesen am 22.12., `origin/master` f213391e)

- `workers/video_stimme.py`, `szene_sprechen`: spricht Satz für Satz, vereinheitlicht auf mono 16 Bit, hängt die Sätze
  mit festen 0,15 s Stille aneinander und liefert je Satz Start und Dauer. Kein Zuschnitt am Ton, keine Wort-Zeiten.
- `claw/video_slides.py`: Ein Bildplan hat 2 bis 5 Schritte; ein Schritt beginnt am Satz `ab_satz` (`zeitplan`). Die
  Komposition ist HTML mit CSS-Animationen; der Renderer (`workers/video_rendern.py`) macht daraus je Szene einen Clip.
  Schritte wechseln hart. Vollbild-Schritte (`bildszene`, `avatar`, `clipszene`) tragen Schlagwort und Unterzeile auf
  einem dunklen Balken im unteren Drittel; die Bildszene fährt sehr langsam heran (4 Prozent über den Schritt).
- `workers/video_zusammen.py`, `zusammenfuegen`: verbindet die Clips ohne Neukodierung, also mit hartem Schnitt.
- Untertitel gibt es in der Werkbank nicht.
- Am Rechner des Arbeiters liegt eine lokale Spracherkennung (Bibliothek `faster-whisper` in der gemeinsamen
  Python-Umgebung, Modelle `tiny`, `base`, `small` im lokalen Modellspeicher). Die Werkbank benutzt sie nicht.
- Wegwerf-Probe am 22.12. (nicht im Repository): Der Renderer blendet zwei zeitlich überlappende Schritte auf
  verschiedenen Spuren mit einer CSS-Deckkraft-Animation sauber ineinander; die Animation eines Schritts zählt ab
  seinem Start. Elemente außerhalb der Schritte folgen Keyframes über die ganze Szenendauer bildgenau (Wort wird zur
  genannten Zeit gelb, ein Block erscheint und verschwindet zur genannten Zeit).

## Wege (erwogen)

- **A, im HTML-Weg der Werkbank bleiben (gewählt):** Ton in `video_stimme`, Wort-Zeiten daneben, Schritte und
  Untertitel als CSS in der Komposition, Blende zwischen Szenen beim Verbinden. Schrift und Farben der Marke, Prüfseite
  je Szene, Fassungen und Wünsche bleiben, wie sie sind; es gibt weiter genau einen Renderweg. Kostet: Das Verbinden im
  Hochformat kodiert einmal neu. Die Probe oben zeigt, dass der Renderer es kann.
- **B, Untertitel nachträglich einbrennen:** wie im Muster eine Untertiteldatei, die ein zweiter Lauf über den Clip
  legt. Weniger Arbeit an der Komposition, aber ein zweites Satzsystem neben den Vorlagen (Schriften der Marke müssten
  doppelt gepflegt werden), und der Untertitel läge über allem, auch über Blenden. Bleibt Rückfall, falls A an einer
  Grenze des Renderers scheitert.
- **C, Kurzform ohne den Renderer der Werkbank:** das Bauskript des Musters übernehmen (Standbilder, Zoom, Blenden
  direkt im Videoprogramm). Am nächsten am Muster, kennt aber weder Folien noch Figur noch Vorlagen und widerspricht
  der Mischform. Verworfen.

## Festlegungen

Zahlen mit „Muster“ sind die des abgenommenen Probe-Reels. Sie stehen als benannte Konstanten im Code.

### Ton

`szene_sprechen(..., takt=False)`. Ohne `takt` bleibt jede geschriebene Datei und jedes Ergebnis wie bisher. Mit `takt`:

- **Zuschnitt je Satz** an der Lautstärke in Abschnitten von 10 ms (quadratischer Mittelwert, 16 Bit):
  Anfang 0,04 s vor dem ersten Abschnitt über der Ausklang-Schwelle; Ende 0,06 s nach dem letzten Abschnitt über der
  Ausklang-Schwelle (Muster: 60). Das Satzende kommt nie aus den Zeiten der Erkennung. An beiden Kanten 12 ms
  Ein- und Ausblenden des Tons.
- **Atempause** zwischen zwei Sätzen: 0,30 s eingefügte Stille. Mit den Rändern des Zuschnitts (0,06 s und 0,04 s)
  liegen zwischen Ausklingen und nächstem Wortanfang 0,40 s, wie am Muster gemessen (0,39 bis 0,41 s).
- **Vorlauf und Nachlauf der Szene:** Der Ton beginnt mit einem Vorlauf in Länge der Atempause (0,30 s, 9 Bilder) und
  endet mit einem Nachlauf in Länge der Szenenblende (10 Bilder, 0,333 s). Das Verbinden schneidet genau den Nachlauf
  ab, der reine Stille ist. So liegt die Blende zwischen zwei Szenen ganz in der Stille, und zwischen dem letzten Satz
  einer Szene und dem ersten der nächsten bleibt dieselbe Stille wie zwischen zwei Sätzen. (Beim Planen getauscht:
  zuerst stand hier Vorlauf 10 Bilder und Nachlauf Atempause; dann hätte das Verbinden in den Rand des letzten Satzes
  geschnitten.)
- **Wort-Zeiten** je Satz (neues Modul, Vorschlag `workers/video_worte.py`):
  1. Die Erkennung liefert Wörter mit Anfang und Ende. Ihre Zeiten werden zeichenweise auf die Wörter des eigenen
     Textes gelegt (der Untertitel zeigt immer den eigenen Text, nie den erkannten); Wörter ohne Treffer bekommen die
     Lücke zwischen ihren Nachbarn.
  2. Einrasten: Liegt am Anfang eines Wortes eine Stille von mindestens 0,10 s (Abschnitte unter der Pausen-Schwelle,
     Muster: 400), beginnt das Wort erst nach der Stille, und das Wort davor endet, wo sie beginnt.
  3. Das letzte Wort endet am echten Ausklingen des Satzes.
- **Erkennung:** lokal, in der Umgebung des Arbeiters, erst beim ersten Hochformat-Satz geladen, nur aus dem lokalen
  Modellspeicher (nie aus dem Netz), auf dem Prozessor (die Grafikkarte gehört der Bilderzeugung und der Stimme).
  Modellname über eine Umgebungsvariable, Vorgabe `small`. In Tests ist sie eingespritzt. Vorbild für das Laden ist
  die Spracherkennung in `workers/telegram_bot.py`, hier zusätzlich nur aus lokalen Dateien und mit Zeiten je Wort.
- **Ohne Erkennung** (Bibliothek oder Modell fehlt, Fehler, oder weniger als die Hälfte der Zeichen des Satzes ließ
  sich zuordnen): Die Wort-Zeiten werden nach Zeichenzahl zwischen Satzanfang und Ausklingen verteilt und danach
  eingerastet. Das Ergebnis nennt die Quelle (`erkannt` oder `geschaetzt`); der Arbeiter schreibt eine Warnzeile. Die
  Szene scheitert daran nicht: Satzgrenzen, Atempause und Satzenden stimmen weiter, nur die Hervorhebung ist ungenauer.
- `Satz` bekommt die Wörter (Text, Anfang, Ende in Szenenzeit); ohne `takt` bleibt die Liste leer.
- **Was vor dem Takt mit dem Ton geschieht, bleibt (meine Festlegung):** Der Sprech-Dienst und der direkte Weg
  kürzen jeden Satz schon heute (`ton_dienst.STILLE_FILTER`): Stille am Anfang auf 0,05 s, jede weitere Stille ab
  0,10 s unter -40 dB auf rund 0,24 s. Der Takt arbeitet auf diesem gekürzten Satz. Das passt zusammen: Der
  Filter lässt nach jedem Abfall 0,12 s stehen, also bleibt das Ausklingen erhalten (am Muster liegen zwischen
  -40 dB und der Ausklang-Schwelle 0,02 bis 0,04 s), und eine gekürzte Pause im Satz ist mit 0,24 s weiter lang
  genug zum Einrasten. Der Vertrag von `/satz` und der Dienst werden nicht angefasst, es braucht keinen Neustart.

### Bildfolge

- **Schritt mitten im Satz:** Ein Schritt darf im Hochformat neben `ab_satz` ein `ab_wort` tragen (Nummer des Wortes
  im Satz, ab 0; ohne Angabe 0). Die Paare (`ab_satz`, `ab_wort`) steigen streng. Im Querformat ist `ab_wort` ein
  Fehler. Im Hochformat sind 2 bis 16 Schritte je Szene erlaubt (Muster: 14 Einstellungen in 8 Sätzen); quer bleibt es
  bei 2 bis 5.
- **Schnittpunkt:** 0,06 s vor dem Anfang des genannten Wortes, auf ganze Bilder gerundet. Der erste Schritt beginnt
  bei 0.
- **Blende statt Schnitt:** am Satzanfang 10 Bilder, die mit dem Schnittpunkt enden (die Blende liegt in der
  Atempause, das neue Bild steht, wenn der Satz beginnt); mitten im Satz 7 Bilder, mittig um den Schnittpunkt.
  Geblendet wird über die Deckkraft des Schritts, der oben liegt. Folie auf Folie bleibt wie heute (der Inhalt
  erscheint mit seiner Einblend-Bewegung).
- **Gleiches Bild:** Nennen zwei aufeinanderfolgende Bildszenen dieselbe `datei`, gibt es zwischen ihnen keine Blende
  und eine durchgehende Fahrt über beide.
- **Fahrt der Bildszene im Hochformat:** deutlich statt kaum sichtbar. Freiwilliges Feld `bewegung`: `rein`
  (1,00 auf 1,14), `raus` (1,17 auf 1,04), `nah` (1,24 auf 1,32), Werte des Musters. Ohne Angabe wechseln `rein` und
  `raus` mit der Schrittnummer. Quer bleibt die Fahrt, wie sie ist.
- **Zwischen zwei Szenen (Szenenblende):** `zusammenfuegen` bekommt eine Blende (10 Bilder). Sie gilt, wenn die
  Clips höher als breit sind; `zusammenfuegen` kennt das Format nur aus den Maßen des ersten Clips, nicht aus der
  Szene. Die Clips werden dann einmal neu kodiert und ineinander geblendet; der Ton wird in der Stille verbunden,
  nicht gemischt. Der Vorlauf der ersten Szene wird bis auf 0,04 s abgeschnitten, damit das Video sofort spricht.
  Die letzte Szene endet mit einem Endhalt von rund einer Sekunde, in dem das letzte Bild weiterfährt. Quer
  bleibt das Verbinden ohne Neukodierung.
- **Feld `uebergang` der Szene (meine Festlegung):** Im Querformat legt `uebergang: "blende"` heute eine Blende
  von 0,2 s auf die Grundfarbe an Anfang und Ende der Szene. Im Hochformat wird sie nicht gerendert, sonst läge
  sie doppelt unter der Szenenblende und der Vorlauf begänne mit der Grundfarbe statt mit dem Bild. Der Wert
  bleibt gültig und wird im Hochformat übergangen; quer bleibt alles, wie es ist.

### Untertitel

Neues Modul (Vorschlag `claw/video_untertitel.py`) und eigene Regeldatei (Vorschlag `vorlagen/untertitel.css`), die
nur im Hochformat an die Komposition gehängt wird.

- **Blöcke:** Ein neuer Block beginnt, wenn mit dem Wort ein Schritt beginnt, wenn das Wort davor mit einem
  Satzzeichen endet, wenn der Block drei Wörter hat oder mit dem Wort über 15 Zeichen käme. Ein Block gehört zu genau
  einem Satz.
- **Zeit:** Ein Block steht vom Anfang seines ersten Wortes bis zum Anfang des nächsten Blocks, höchstens 0,45 s über
  das Ende seines letzten Wortes hinaus. Der letzte Block eines Satzes endet spätestens 0,10 s nach dem Ausklingen und
  spätestens 0,08 s nach Beginn der Blende in das erste Bild des nächsten Satzes, mit 0,11 s Ausblenden.
- **Hervorhebung:** Das gesprochene Wort ist gelb (`#FFE600`, G1), die anderen weiß; es bleibt gelb bis zum Anfang des
  nächsten Wortes. Die Farbe ist fest und hängt nicht an der Marke.
- **Aussehen:** Großbuchstaben in der Anzeigeschrift der Marke im schwersten geladenen Gewicht, schwarze Kontur und
  Schatten, mittig in der sicheren Zone (x 505), Mitte bei y 1240. Über 11 Zeichen zwei möglichst gleich lange Zeilen.
  Größe nach der längsten Zeile, höchstens 172 px. Der Block erscheint mit einem kurzen Aufploppen (0,13 s).
- **Wo:** auf Vollbild-Schritten (`bildszene`, `clipszene`, `avatar`); auf Folien nicht (G3). Ein Block, dessen
  Wörter in einen Folien-Schritt fallen, wird nicht gezeigt. Auf dem Figur-Schritt steht der Block unter der Figur
  und ist kleiner (siehe „Figur-Schritt im Hochformat“).
- **Schlagwort im Hochformat (G2):** Der dunkle Balken im unteren Drittel entfällt. Ein Schlagwort erscheint als
  Einblendung oben in der sicheren Zone. Bei der Bildszene wird `schlagwort` im Hochformat freiwillig; ohne
  Schlagwort gibt es keine Einblendung. Die Unterzeile wird im Hochformat auf Vollbild-Schritten nicht gezeigt.
- **Ende einer Einblendung (meine Festlegung, weil ein Schritt jetzt mitten im Satz enden kann):** Sie endet mit
  dem Satz, in dem ihr Schritt beginnt, nach derselben Grenze wie der letzte Block dieses Satzes. Endet ihr
  Schritt schon vorher mitten im Satz, endet sie mit ihm: spätestens 0,08 s nach Beginn der Blende in den
  nächsten Schritt. Reicht ein Schritt über mehrere Sätze, steht sein Bild danach ohne Einblendung.
- **Figur-Schritt im Hochformat:** Dort gibt es schon heute keinen Balken; das Schlagwort steht in der Textfarbe
  über der Figur und bleibt dort (das ist die Einblendung dieses Schritts, mit demselben Ende wie oben). Die
  Unterzeile entfällt. Der Untertitel-Block steht unter der Figur; dafür wird die Figur so bemessen und gesetzt,
  dass ihr unterer Rand über dem Block bleibt (heute rechnet `_avatar_hoch` nur mit Schlagwort und Unterzeile).
  Die Zahlen wählt der Bauende; ein Test hält fest, dass Figur und Block sich nicht überdecken.
- **Keine Beschriftung der Figur:** Weder die Einblendung noch die Untertitel-Ebene zeigen den Namen der Figur oder
  ihr Schild. Ein Test baut die Komposition einer Hochformat-Szene mit Figur, Name und Schild im Rahmen und prüft,
  dass beide Texte in keinem Vollbild-Schritt und in keiner neuen Ebene vorkommen. Die Beschriftung unter der kleinen
  Figur des Erklär-Rahmens steuert weiter allein das Video-Setup je Marke; daran ändert dieser Bau nichts.
- Die Untertitel liegen über den Vollbild-Schritten. Mit „Szenenblende“ ist in diesem Entwurf immer die Blende
  beim Verbinden zweier Szenen gemeint (siehe „Bildfolge“); sie entsteht außerhalb der Komposition, und der letzte
  Block einer Szene ist vor ihrem Beginn ausgeblendet.

### Ablauf und Prüfgrößen

- Im Takt legt `szene_sprechen` die Aufnahme jedes Satzes vor dem Zuschnitt neben `stimme.wav` ab (eine Datei je
  Satz), und `szene_rendern` schreibt neben die Komposition eine Datei `ablauf.json`: Sätze mit ihren Schnittstellen
  in der Aufnahme, Wörter, Schritte mit ihren Blenden, Blöcke, Einblendungen, Quelle der Wort-Zeiten; alle Zeiten in
  Szenenzeit.
- Neues Prüfprogramm (Vorschlag `workers/video_pruefgroessen.py`, als Modul aufrufbar, Ergebnis als JSON und über den
  Rückgabewert). Es rechnet nichts aus dem Bau nach, sondern misst am Ton:
  - **P1, kein Wortanfang vor dem Ton** (an der Tonspur der Szene oder des fertigen Videos): Von keinem Wortanfang
    bis zum ersten Abschnitt über der Pausen-Schwelle vergehen 0,10 s oder mehr.
  - **P2, am Satzende klingt nichts mehr** (an den Aufnahmen der Sätze): Hinter der Schnittstelle am Satzende liegt in
    der Aufnahme kein Abschnitt über der leisen Schwelle, vor der Schnittstelle am Satzanfang auch nicht. Zahlen des
    Musters am unbearbeiteten Ton: in der abgenommenen Fassung unter 220, in der abgelehnten vierten bis 3100.
  - **P3, kein Untertitel über dem nächsten Bild** (am Ablauf): Kein Block und keine Einblendung reicht über die Grenze
    aus „Untertitel, Zeit“ hinaus; kein Block gehört zu zwei Sätzen.
  - **P4, Luft** (an der Tonspur des fertigen Videos): Zwischen zwei Sätzen ist es 0,30 bis 0,50 s still.
- Gemessen am 22.12. an den fertigen Dateien des Musters (Stille = unter 3 Prozent der lauten Sprache): Die abgenommene
  Fassung hat zwischen den Sätzen 0,39 bis 0,41 s Stille, die abgelehnte vierte 0,32 bis 0,34 s. Der Pegel direkt vor
  einer Pause taugt am fertigen Video nicht als Prüfgröße: Auch in der abgenommenen Fassung fällt die Stimme an
  natürlichen Stopps in 30 ms von der halben Lautstärke auf Stille. Darum misst P2 an der Aufnahme und ihrer
  Schnittstelle.
- Die Schwellen für das fertige Video gelten relativ zur lauten Sprache der Datei, weil das Video in der Lautheit
  angeglichen ist. Die Zahlen kommen als Konstanten mit einem Satz zur Herkunft in den Code; die Dateien des Musters
  kommen nicht ins Repository.
- **Eichung am Muster:** von Hand und außerhalb des Repositorys. Das Prüfprogramm läuft einmal über die Aufnahmen
  und das fertige Video des Musters (sie liegen beim Betreiber und werden nur gelesen); die abgenommene Fassung muss
  bestehen, die abgelehnte vierte an P2 durchfallen (Eichung: 7 von 8 Sätzen, bis 0,19 s Sprache hinter dem
  Schnitt; P1 und P4 besteht sie). P4 trennt die beiden Fassungen nicht: ihre Pausen liegen beide in der Spanne.
  Das Ergebnis steht im Bericht, nicht im Repository. Die Tests im Repository arbeiten nur mit erzeugtem Ton.

### Arbeiter

`werkbank_arbeiter._erzeugen` spricht eine Szene im Hochformat mit `takt` (das hängt an `format_von`) und nennt der
letzten Szene des Werks den Endhalt (letzte Szene nach `werk["szenen"]`, wie es `erklaer_rahmen` schon liest).
`fertigstellen` verbindet hochkant mit Blende (das hängt an den Maßen der Clips). Solange kein Code das Format
setzt (bis Stufe 2), ändert sich im Betrieb nichts.

Zwei Grenzen, die dieser Bau stehen lässt:

- **Musik:** `fertigstellen` mischt ein Musikbett unter das Video, wenn für den Mandanten eine Datei liegt. Mit
  Musik gibt es am fertigen Video keine Stille mehr; P1 und P4 messen darum an der Tonspur ohne Musik (die
  Tonspuren der Szenen oder das verbundene Video vor dem Mischen). Das Probe-Skript verbindet ohne Musik.
- **Schrittzahl in der Schnittstelle:** `api/werkbank.py` nimmt Bildpläne nur mit 2 bis 5 Schritten an und kennt
  das Format nicht. Die Datei gehört zum Bereich einer anderen laufenden Sitzung und bleibt unberührt. Bausteine
  und Probe-Skript prüfen über `video_slides.bild_pruefen` und brauchen die Schnittstelle nicht. Wer Stufe 2
  baut, muss die Grenze dort für das Hochformat auf 16 heben.

### Probe-Skript

Dauerhaft im Repository (Vorschlag `spaces/marketing/video_werkbank/probe/kurzform_probe.py`): liest eine Datei mit
Szenen (Text, Schritte), einen Bildordner und ein Ziel, spricht über den lokalen Sprech-Dienst oder nimmt vorhandene
Aufnahmen je Satz aus einem Ordner, rendert, verbindet, prüft und legt Video, Abläufe und Prüfergebnis ab. Es ruft
dieselben Funktionen wie der Arbeiter. Ein Beispiel mit neutralem Text liegt bei; Bilder und Ton nicht.

Das Probe-Skript kann keinen bezahlten Aufruf auslösen: Es spricht über ein eigenes Senden, das beim Sprech-Dienst
ausdrücklich die lokale Stimme verlangt (ohne das wählt der Dienst mit `engine: "auto"` selbst und kann auf eine
bezahlte Stimme fallen), und es bricht mit einem Satz ab, wenn die Werkbank über `WERKBANK_STIMME` auf den direkten
bezahlten Weg gestellt ist. Ein Test hält beides fest. Verbunden wird mit `zusammenfuegen`, also ohne Musik.

## Stufen des Baus (ein Plan, drei Teile in der Reihenfolge des Betreibers)

1. **Ton:** Zuschnitt, Atempause, Vorlauf und Nachlauf, Wort-Zeiten mit Einrasten, Erkennung, Prüfgrößen P1, P2, P4
   samt Eichung am Muster.
2. **Untertitel:** Blöcke, Regeldatei, Hervorhebung, Schlagwort als Einblendung, `ablauf.json`, Prüfgröße P3.
3. **Bild:** `ab_wort`, Blenden, durchgehende Fahrt, `bewegung`, Verbinden mit Blende, Arbeiter, Probe-Skript.

Fertig ist es, wenn die Tests von `spaces/marketing` und des Video-Space gegenüber dem Basislauf keinen neuen
Fehlschlag haben und ein Probevideo aus der Strecke (lokale Stimme, vorhandene Bilder) P1 bis P4 besteht. Das
Probevideo wird dem Betreiber am Ende geöffnet.

## Fehlerfälle

- Aufnahme eines Satzes ist durchgehend leise (kein Abschnitt über der Schwelle): `StimmeFehler` mit einem Satz, wie
  bei unlesbarem Ton. Kein Zuschnitt auf Länge null.
- Erkennung fehlt oder ordnet zu wenig zu: geschätzte Wort-Zeiten, Warnzeile, Szene läuft.
- `ab_wort` hinter dem letzten Wort des Satzes: Fehlersatz aus der Prüfung des Bildplans vor dem Rendern.
- Schritt kürzer als seine Blende (sehr kurzes Wort): Die Blende wird auf die halbe Schrittdauer gekürzt.
- Clips mit verschiedenen Maßen beim Verbinden: wie heute `ZusammenFehler` mit der Szenennummer.

## Tests

- Reine Rechnung mit künstlichem Ton (erzeugte Töne und Stille): Zuschnitt, Ausklingen, Einrasten, Zuordnung der
  Wort-Zeiten, Schätzung ohne Erkennung, Blöcke, Zeiten der Blöcke, Zeitplan mit `ab_wort`, gleiche Bilder.
- `szene_sprechen` ohne `takt`: bestehende Tests unverändert. Mit `takt`: Pausen, Vorlauf, Nachlauf, Wörter.
- Zwei Tempi: Derselbe künstliche Satz einmal langsam und einmal schnell gesprochen ergibt in beiden Fällen Schnitte,
  Blöcke und Pausen, die P1 bis P4 bestehen.
- Keine Beschriftung der Figur im Hochformat außerhalb des Rahmens (siehe „Untertitel“).
- Komposition: quer byte-gleich (bestehender Vergleichstest); hoch enthält Untertitel-Ebene und Blenden mit den
  erwarteten Zeiten, keine Untertitel auf Folien, kein Balken.
- Verbinden: Aufrufzeilen mit und ohne Blende; ein echter kurzer Lauf mit erzeugten Farbclips prüft Gesamtdauer und
  Tonlage.
- Prüfprogramm: je Prüfgröße ein Fall, der besteht, und einer, der durchfällt.
- Ein Renderlauf des Probe-Skripts mit erzeugtem Ton und erzeugten Bildern, wo der Renderer eingerichtet ist.

## Berührte Stellen (für das spätere Zusammenführen mit `cc/folien-hoch`)

`cc/folien-hoch` ändert `claw/video_slides.py` (Größen und Platz der Folien im Hochformat) und `vorlagen/hoch.css`
(Regeln der Folien). Dieser Bau fasst dort nur an:

- `video_slides.py`: `Schritt` (neue Felder für Blende und Fahrt), `_felder` und `bild_pruefen` (`ab_wort`,
  Schrittzahl im Hochformat, `bewegung`, `schlagwort` der Bildszene im Hochformat freiwillig), `zeitplan` (Schnittpunkt
  am Wort, Blenden, gleiche Bilder), in `_inhalt` nur die Zweige `bildszene`, `clipszene`, `avatar` (kein Balken im
  Hochformat), `_avatar_hoch` (Platz für den Block unter der Figur), in `komposition` die Zeile je Schritt (Blende,
  Spur), das Übergehen von `uebergang` im Hochformat und das Anhängen der Untertitel-Ebene samt Regeldatei. Größen,
  Dichte und Platz der Folien (`_BREITE`, `_HOEHE`, `_dichte`, `_skala` und die Zweige der Folien in `_inhalt`)
  bleiben unberührt.
- `hoch.css`: keine Änderung an Regeln der Folien. Was die Vollbild-Schritte im Hochformat neu brauchen, steht in der
  neuen Regeldatei der Untertitel; aus `hoch.css` wird höchstens entfernt, was den Balken der Vollbild-Schritte im
  Hochformat stellt.
- Neu und damit ohne Überschneidung: die Module für Takt, Wort-Zeiten, Untertitel und Prüfgrößen, die Regeldatei der
  Untertitel, das Probe-Skript und alle neuen Testdateien.

## Offene Punkte für den Betreiber

1. Umfang und G1 bis G4 sind Festlegungen der Koordination in seinem Auftrag. Er kann sie beim Lesen umwerfen.
2. **Sprechtempo:** Das abgenommene Muster lief mit 135 Wörtern je Minute; die Stimme war dafür um 8 Prozent
   beschleunigt. Er hat dieses Tempo ausdrücklich in Ordnung gefunden. Dieser Bau beschleunigt nichts. Ob die Werkbank
   das Tempo je Marke über die Stimme erreicht, gehört zum Video-Setup und ist seine Entscheidung.
3. Die lokale Stimme ist schwächer als die des Musters (sie verschluckt nach Erfahrung vom 22.12. kurze Wörter und
   Satzanfänge). Das Probevideo zeigt Schnitt und Untertitel, nicht die Stimme.
4. Der Zweig `cc/folien-hoch` (Folien im Hochformat größer, nicht zusammengeführt) ändert dieselben zwei Dateien. Wer
   als Zweiter zusammenführt, löst die Überschneidung an den Stellen oben.
5. Meine eigenen Festlegungen, die er beim Lesen umwerfen kann: Der Stille-Filter des Sprech-Dienstes bleibt, wie er
   ist. Eine Einblendung endet mit dem Satz, in dem ihr Schritt beginnt, oder früher mit ihrem Schritt. Das Feld
   `uebergang` wird im Hochformat übergangen. Im Figur-Schritt bleibt das Schlagwort über der Figur, die Untertitel
   stehen darunter. Ohne Spracherkennung läuft die Szene mit geschätzten Wort-Zeiten weiter, statt zu scheitern.
6. Der lokale Sprech-Dienst lief am 22.12. beim Schreiben dieses Entwurfs nicht. Für das Probevideo mit lokaler
   Stimme muss er laufen; ihn zu starten ist ein Dienststart und braucht sein Ja.

## Dem Bauenden überlassen

Namen von Modulen, Funktionen, Feldern und Konstanten; Schnitt der neuen Module; genaue CSS-Regeln und Kontur der
Untertitel; wie die Fahrt über gleiche Bilder in CSS läuft; wie der Endhalt der letzten Szene an `szene_sprechen`
kommt; genaue Aufrufzeile der Blende beim Verbinden; Form von `ablauf.json`; ob die Schwellen der Tonmessung fest oder
relativ zur Lautstärke des Satzes sind, solange die Zahlen des Musters an dessen Ton dieselben Ergebnisse geben;
Wortlaut der Fehlersätze.
