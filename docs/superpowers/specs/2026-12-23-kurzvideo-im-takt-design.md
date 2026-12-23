# Kurzvideo im Takt: die Werkbank baut das Reel aus dem Konzept (Nachtrag, 23.12.2026)

Nachtrag zu `2026-12-22-kurzvideo-nach-konzept-design.md`, dort die Stufen 2 (Werkbank-Kurzform) und 3 (Bilder aus
Motiven). Wo dieser Nachtrag dem Entwurf widerspricht, gilt der Nachtrag; alles andere dort gilt weiter. Er baut auf
`2026-12-22-kurzform-schnitt-untertitel-design.md` auf (Schnitt und Untertitel am echten Ton, auf dem Hauptzweig).

## Absicht

Der Betreiber hat ein Probe-Reel abgenommen: schnell, mit Luft zwischen den Sätzen, das Bild wechselt etwa alle zwei
Sekunden, Schnitte und Untertitel sitzen auf der Stimme. Die Werkbank kann so schneiden, aber nur über die
Probe-Strecke. Der Entwurf vom 22.12. für den Weg vom Konzept zur Werkbank ist älter als dieser Schnitt: Er kennt ein
Bild je Abschnitt (etwa alle sechs Sekunden ein Wechsel), lässt den Wortlaut von einem Textmodell der Werkbank
schreiben und schneidet hart zwischen den Szenen. Dieser Nachtrag bringt beides zusammen: Aus einem Konzept entsteht
ein Reel, das geschnitten ist wie das abgenommene.

## Entscheidungen des Betreibers (23.12.)

1. Ein Abschnitt im Konzept darf bis zu drei Bilder nennen; die Werkbank verteilt sie an Wortgrenzen.
2. Gesprochen wird wörtlich, was im Konzept steht.
3. Stufe 2 und Stufe 3 werden zusammen gebaut. Nachweis ist ein Reel ohne Sales. Die Übergabe (Stufe 4) folgt als
   eigener Schritt.
4. Alle Proben dieses Baus laufen mit der lokalen Stimme. Ob sie für echte Reels reicht, entscheidet er nach dem Anhören.

Die sechs Entscheidungen vom 22.12. gelten weiter (Abfolge im Konzept, Konzepte in Rowboat auf Bitte, erstes Video ohne
bezahltes Bewegtbild, Bild als Datei oder als Motiv).

## Festlegungen dieses Nachtrags (Vorschlag; mit der Abnahme des Nachtrags bestätigt)

- N1: Die Werkbank ruft für ein Kurzvideo kein Modell. Auch die Texte der Folien stehen wörtlich im Konzept. Grund:
  Entscheidung 2 nimmt dem Textmodell den Wortlaut; für die paar Folienfelder allein lohnt kein zweiter Weg, und ohne
  Modell ergibt dasselbe Konzept immer dasselbe Video.
- N2: Ein Reel wird in dieser Stufe nicht über „Verbessern“, „Ganz neu“ oder einen Wunsch im Chat geändert. Diese
  Wege rufen das Textmodell, und danach stünde im Video etwas anderes als im Konzept. Sie antworten bei einem Reel mit
  einem Satz („Ein Reel änderst du im Konzept und gibst es neu an die Werkbank.“). Erlaubt bleiben „Nur Ton neu“ und
  neu: „Bild neu“ je erzeugtem Bild. Ändern eines Reels im Chat ist eine spätere Stufe.
- N3: Erzeugte Bilder bekommen einen festen, natürlichen Bildstil und nicht die Bildsprache der Marke. Grund: Der
  Betreiber hat am 22.12. Bilder abgelehnt, die in der Markenfarbe getränkt waren.
- N4: Erzeugt wird zuerst in 864×1536, der Größe, die der Bild-Arbeiter für Hochformat schon kennt. Die Werkbank
  vergrößert um ein Viertel. Ob das scharf genug ist, zeigt die Probe.
- N5: Die neue Form des Konzepts ist Version 2 und ersetzt Version 1. Ein Konzept der Version 1 wird mit einem Satz
  abgelehnt. Grund: Es gibt noch keine Übergabe, nichts hängt an Version 1.
- N6: Der Nachweis nimmt den Text des abgenommenen Probe-Reels als Konzept der Version 2, mit Motiven statt der
  bezahlten Bilder. So lässt sich das Ergebnis direkt mit dem Muster vergleichen. Ein Konzept, das der Agent in der
  Zentrale schreibt, braucht dort den neuen Skill; das Ablegen und die Probe im Chat brauchen je ein eigenes Ja.
- N7: Höchstens 20 erzeugte Bilder je Konzept. Ein Bild braucht lokal rund zwei Minuten, der erste Start des
  Bildmodells rund zehn.
- N8: Die Kamerafahrt je Bild setzt das Programm (hinein und heraus im Wechsel, ganz kurze Bilder nah); das Konzept
  nennt sie nicht.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Ein geprüftes Konzept der Version 2 wird in der Werkbank ohne Modell zu einem Video im Hochformat, im Takt: Wort-Untertitel,
  Schnitte am echten Ton, weiche Blenden, Bildfolge genau wie im Konzept.
- Motive werden lokal zu Bildern. Ein misslungenes Bild lässt sich einzeln neu erzeugen.
- Das fertige Video besteht die Prüfgrößen P1 bis P4 (`workers/video_pruefgroessen.py`).

Nicht-Ziele: Übergabe über Sales und das zweite Werkzeug im Dienst (Stufe 4); bezahltes Bewegtbild (Stufe 5); Ändern
eines Reels im Chat; Bildliste der Ordner für den Rowboat-Agenten; Querformat für Kurzvideos; Anschluss der Ordner je
Marke (`video_setup.bild_ordner`); bezahlte Standbilder.

Anti-Ziele:
- Kein bezahlter Aufruf in diesem Bau, auch nicht in der Probe.
- Die lange Form bleibt in Verhalten und Ausgabe gleich. Keine bestehende Grenze wird gelockert; die Kurzform bekommt
  eigene Grenzen daneben und verzweigt an einem Kennzeichen.
- Die Werkbank ändert die Abfolge des Konzepts nie still. Einzige Ausnahmen sind die zwei Ersatzbilder unten.
- Öffentliches Repository: keine Namen von Personen, Marken, Kunden, Rechnern; kein Stimm-, Bild- oder Videodienst
  beim Namen in neuen Texten (bestehende Bezeichner des Codes dürfen aufgerufen werden).

## Stand heute (gelesen am 23.12., Hauptzweig `49c86c2d`)

- Kein Code setzt `format: "hoch"` an einer Szene; `video_slides.format_von` liest es aus der Szenenzeile, und die
  Tabelle `video_szenen` hat keine solche Spalte. Im Betrieb läuft deshalb alles quer und nie im Takt.
- Grenzen der langen Form: 8 bis 15 Szenen (`api/werkbank.py`, `claw/video_texte.py`), 2 bis 5 Schritte
  (`api/werkbank._bild_pruefen`), 35 bis 110 Wörter und 2 bis 8 Sätze je Szene, Vollbild-Vorlagen für das Textmodell
  gesperrt. Die Renderseite erlaubt hochkant schon bis 16 Schritte samt `ab_wort` (`video_slides.bild_pruefen`).
- Text und Bildplan schreibt das Textmodell (`werkbank_arbeiter._gliederung`, `_texte`). `eingabe` am Auftrag ist freies
  JSON; `gliederung_aus_konzept` übernimmt daraus heute nur die lange Form.
- Prüfprogramm `kurzvideo_lesen.py` (Version 1) liegt nur beim Rowboat-Dienst, mit 124 Vektoren. Der Skill
  `kurzvideo-konzept` und die Bauanleitung „Erklär-Reel“ liegen im Repository und in der Zentrale.
- Bild-Arbeiter (`workers/bild_worker.py`): ein Prozess, eine Schleife, streng nacheinander; holt Arbeit über die
  Marketing-API (zwei Adapter: Newsletter, Bild-Reel), erzeugt lokal, kennt 864×1536, lädt das Ergebnis hoch.
  `bild_prompt.reel_prompt` baut den Prompt ohne Textmodell aus Idee, Bildstil der Marke, Qualität und Verbot.
- Die Werkbank-API hat je Auftrag eine Ablage für Standbilder (`PUT`/`GET /{aid}/bild/{name}`, JPEG bis 2 MB;
  `werkbank_api.bild_ablegen`, `bild_holen`).
- Bilder einer `bildszene` kommen nur aus freigegebenen Ordnern (`WERKBANK_BILD_WURZELN`, `claw/video_bild.py`).
- Fassungen (Migration 118) merken je Szene `fassung, sprechtext, bildart, bild`.
- „Verbessern“, „Ganz neu“ und Wünsche (Pult und Chat) führen zum Textmodell; „Nur Ton neu“ nicht.
- Der Arbeiter spricht schon heute Satz für Satz (`workers/video_stimme.py`), verlangt vom Sprech-Dienst keine
  bestimmte Stimme und löscht den Ordner einer Szene samt Aufnahme nach dem Hochladen. Die Tagesgrenze der bezahlten
  Stimme zählt Szenen.
- Die Folien verlangen jedes ihrer Felder (`video_slides._felder_fehler`). Ein Schritt `avatar` ohne Figur erscheint
  als Titel mit dem Schlagwort.

## Wege (erwogen)

Mehr Bilder je Satz:
- A, weitere Bilder am Abschnitt (gewählt): Ein Abschnitt bleibt eine Aussage mit ihrem Text; er nennt ein bis drei
  Bilder. Die Tabelle im Konzept bleibt lesbar, und die Abfolge steht weiter im Konzept.
- B, kürzere Abschnitte: ein Abschnitt je Halbsatz. Dann zerfällt der Text in Bruchstücke, und Sätze lassen sich im
  Konzept nicht mehr lesen und ändern.
- C, die Werkbank teilt selbst (dasselbe Bild in mehreren Ausschnitten). Die Abfolge käme nicht aus dem Konzept.

Wo die Bilder entstehen:
- A, eigene Reihe beim Bild-Arbeiter (gewählt): Er rechnet schon streng nacheinander; eine dritte Art Arbeit reiht
  sich ein, und nie rechnen zwei Bilder zugleich.
- B, der Werkbank-Arbeiter ruft die Bilderzeugung selbst auf. Weniger Teile, aber zwei Prozesse könnten zugleich auf
  der Grafikkarte rechnen.

## Festlegungen

### Konzept Version 2 (Datenblock)

Wie Version 1, mit diesen Änderungen:

```json
"kurzvideo": {
  "version": 2,
  "thema": "…", "zielgruppe": "…", "bauanleitung": "Bauanleitungen/<Name> oder null", "sekunden": 30,
  "hook": "…", "kernaussage": "…", "abschluss": "…", "auftrag": null,
  "abschnitte": [
    {"sagt": "Wörtlich, was gesprochen wird.", "bild": "avatar", "schlagwort": "…"},
    {"sagt": "Dein Anbieter liest mit, und zwar jede einzelne Kundendatei.", "bild": "bild", "motiv": "…",
     "schlagwort": "…",
     "weitere": [{"bild": "bild", "motiv": "…", "bei": "jede einzelne"}, {"bild": "bild", "datei": "ordner/pfad.png"}]},
    {"sagt": "…", "bild": "clip", "motiv": "Startbild in Worten", "bewegung": "was sich bewegt"},
    {"sagt": "…", "bild": "folie", "folie": "zahl",
     "felder": {"zahl": "5", "einheit": "Minuten", "erklaerung": "am Abend reichen"}}
  ]
}
```

- `version`: die Zahl 2. Bei 1 der Satz: „Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben.“
- `sagt`: der Wortlaut. 10 bis 200 Zeichen, 3 bis 30 Wörter (getrennt an Leerraum), beginnt mit einem
  Großbuchstaben, einer Ziffer oder einem Anführungszeichen und endet auf `.`, `!` oder `?`. So beginnt jeder
  Abschnitt einen neuen Satz. Die Werkbank prüft das mit ihrem eigenen Satz-Trenner nach (unten, Schritt 2).
- `weitere` (freiwillig; nicht bei `folie`): Liste mit 1 oder 2 Einträgen. Jeder Eintrag hat `bild` (`avatar`, `bild`
  oder `clip`) und die Quelle wie am Abschnitt (`datei` oder `motiv`, bei `clip` aus Startbild dazu `bewegung`);
  `schlagwort` und `unterzeile` gibt es dort nicht. Freiwillig `bei`: ein Wort oder eine Wortfolge aus `sagt` (1 bis
  60 Zeichen), mit der dieses Bild beginnt.
- Bildfolge eines Abschnitts mit `n` Wörtern und `m` Bildern: Das erste Bild beginnt bei Wort 0. Entweder tragen alle
  weiteren Bilder `bei` oder keines. Mit `bei` beginnt das Bild am ersten Vorkommen der Wortfolge hinter dem Beginn des
  Bildes davor (Vergleich ohne Groß- und Kleinschreibung und ohne Satzzeichen an den Wortenden). Ohne `bei` beginnt
  Bild `k` (ab 0) bei Wort `round(k·n/m)` (ab ,5 aufgerundet). Jedes Bild umfasst mindestens ein Wort: Das
  abgenommene Probe-Reel zeigt an einer Stelle drei Bilder auf drei Wörtern. Ein Verstoß ist ein Satz („Abschnitt 4:
  "bei" im 2. Bild nennt Wörter, die in "sagt" dahinter nicht vorkommen.“).
- `schlagwort` ist auch bei `bild` freiwillig (Version 1 verlangte es). Das abgenommene Probe-Reel zeigt keines, und
  die Werkbank verlangt es hochkant nicht.
- `folie`: statt `zeigt` das Objekt `felder`, wörtlich, mit genau den Feldern, die die Werkbank für die Vorlage
  verlangt (`video_slides._felder_fehler`), alle Pflicht: `titel` hat `zeile` und `unterzeile`; `zahl` hat `zahl`
  (höchstens 12 Zeichen), `einheit` und `erklaerung`; `zitat` hat `zitat` und `von`; `stichpunkte` hat
  `ueberschrift` und `punkte` (Liste mit 2 bis 5 Texten). Längen wie dort: Zeile höchstens 60, Punkt, Zitat und
  Erklärung höchstens 80. Unbekannte Felder sind ein Fehler. Die Regeln der Folien werden nicht gelockert.
- Länge: Die Wortzahl aller `sagt` liegt zwischen `sekunden × 1,8` und `sekunden × 3,2` (gerundet), sonst ein Satz mit
  beiden Grenzen. Die Grenzen für die Zahl der Abschnitte bleiben.
- Höchstens 20 Motive im ganzen Konzept (jedes `motiv` zählt, auch das Startbild eines Clips). Höchstens 3 Clips mit
  `bewegung`, die in `weitere` zählen mit.
- `datei` darf nicht mit `auftrag/` beginnen (dieser Ordnername gehört der Werkbank, siehe unten).

### Prüfprogramm

`kurzvideo_lesen.py` bekommt Version 2 und eine reine Funktion `bildfolge(abschnitt) -> list[int] | str` (das Startwort
je Bild oder der Fehlersatz). `pruefen` benutzt sie; die Werkbank benutzt dieselbe Funktion, damit Prüfung und Bau nie
auseinanderlaufen. Die Datei bleibt eine Datei, nur Standardbibliothek, reines ASCII. Sie liegt ab jetzt byte-gleich an
zwei Orten: beim Rowboat-Dienst (Quelle) und in `spaces/marketing/workers/` (Kopie mit Gleichheitstest, wie
`konzept_lesen.py`). Die Vektoren werden auf Version 2 gebracht und um jede neue Grenze ergänzt, je gültig und ungültig.

### Skill, Seite und Bauanleitung

- `SKILL.md`: Datenform und Grenzen der Version 2; `sagt` ist der Wortlaut („schreib es so, wie es gesprochen wird,
  kurze Sätze“); Regel für die Bildfolge („wechselt das Bild im Satz, nenne mit `bei` das Wort, an dem es wechselt“);
  Folien wörtlich. Die Seite zeichnet je Abschnitt alle Bilder untereinander, mit „ab »…«“ bei `bei`.
- Neue Bauanleitung „Schnelles Reel“, abgeleitet aus dem abgenommenen Probe-Reel, ohne Namen: 20 bis 40 Sekunden,
  Einstieg mit der Überraschung, Bildwechsel alle zwei bis drei Sekunden, im Schnitt knapp zwei Bilder je Satz, Bilder
  natürlich und ohne Text, höchstens eine Folie, Abschluss mit einem Satz.
- „Erklär-Reel“: Die Zeile „Keine Übergangseffekte zwischen Szenen.“ entfällt; die Werkbank blendet im Takt immer weich.
- Der Test, der die Größe der `SKILL.md` begrenzt, darf angehoben werden; der Lader kennt keine Grenze.

### Werkbank: Kurzform ohne Modell

Erkannt an `eingabe.kurzvideo`. Ein Auftrag ohne dieses Feld läuft Byte für Byte wie bisher.

Ablauf im Arbeiter, an der Stelle der heutigen Gliederung:
1. Prüfen mit der Kopie von `kurzvideo_lesen`. Ein Fehler lässt den Auftrag mit dem ersten Satz scheitern.
2. Satzgrenzen prüfen: Der Satz-Trenner der Werkbank (`claw/video_saetze.py`) muss an jeder Grenze zwischen zwei
   Abschnitten trennen. Tut er es nicht (Abkürzung oder Ordnungszahl am Ende), scheitert der Auftrag mit einem Satz
   („Abschnitt 4 endet nicht an einer Satzgrenze.“). Sonst liefen zwei Abschnitte ohne Atempause ineinander.
3. Jede `datei` gegen die freigegebenen Ordner prüfen (Bild und `.mp4`), bevor irgendetwas entsteht. Fehlt eine, steht
   der Auftrag mit einem Satz („Abschnitt 4: Das Bild <datei> gibt es nicht.“).
4. Die Folien hochkant prüfen (`video_slides.bild_pruefen`); passt ein Text nicht, ein Satz mit der Abschnittsnummer.
5. Bildaufträge für alle Motive anlegen und auf sie warten (siehe „Bilder aus Motiven“).
6. Szenen packen wie im Entwurf: `k = ceil(n / 4)` Szenen, so gleich groß wie möglich, die vorderen bekommen den Rest,
   jede Szene hat 2 bis 4 Abschnitte. Dieselbe Eingabe ergibt dieselben Szenen.
7. Je Szene per Programm: Sprechtext ist die Folge der `sagt`. Jedes Bild wird ein Schritt: `avatar` → Vorlage
   `avatar`, `bild` → `bildszene`, `clip` → `clipszene` (eigene `.mp4`) oder Ersatzbild 2, `folie` → die Folienart mit
   ihren `felder`. `ab_satz` und `ab_wort` kommen aus `bildfolge`, umgerechnet auf Satz und Wort im Satz mit dem
   Satz-Trenner der Werkbank; ein Bild am Satzanfang trägt kein `ab_wort`. `schlagwort` und `unterzeile` stehen am
   ersten Bild des Abschnitts. Jede `bildszene` bekommt `bewegung`: Ein Bild, das weniger als 3 Wörter lang steht,
   bekommt `nah`; die übrigen wechseln `rein`, `raus`, gezählt über das ganze Video. Für die erste Szene des
   abgenommenen Probe-Reels ergibt die Regel genau dessen Kamerafahrten. Danach stehen hinein und heraus
   gegenüber dem Muster vertauscht, weil das Muster in jeder seiner drei Szenen von Hand neu mit `rein` begann;
   der Wechsel selbst ist derselbe (Berichtigung vom 23.12. nach dem Nachzählen am Muster).
8. Jede Szene trägt `format: "hoch"` und ihre Vorgabe (die Abschnitte samt Feldern). Danach läuft alles wie heute im
   Selbstlauf: sprechen im Takt, rendern, verbinden mit Blende, Prüfseite.

Ersatzbilder (die einzigen stillen Abweichungen):
- Ersatzbild 1, ein Motiv ohne Bild (Erzeugung gescheitert oder Zeit abgelaufen): Das erste Bild eines Abschnitts
  wird zum Schritt `avatar` mit Schlagwort und Unterzeile des Abschnitts, die Figur spricht also an dieser Stelle.
  Ein Bild aus `weitere` entfällt, das Bild davor bleibt stehen. Am Werk steht ein Hinweis mit der Zahl der fehlenden
  Bilder. (Der Entwurf vom 22.12. nannte hier eine Folie `titel`; die verlangt aber eine Unterzeile, und auf Folien
  gibt es keine Wort-Untertitel.)
- Ersatzbild 2, ein Clip mit `bewegung` (in dieser Stufe immer): Der Schritt erscheint als `bildszene` mit dem
  Startbild; fehlt das Startbild, gilt Ersatzbild 1.
- Hat die Marke keine Figur, gilt das Verhalten der Mischform.

Grenzen der Kurzform (neben denen der langen Form, verzweigt am Kennzeichen): 2 bis 6 Szenen, 2 bis 16 Schritte je
Szene mit den Vorlagen des Hochformats, keine Wortgrenze je Szene außer der, die sich aus den Abschnitten ergibt.

Datenbank (zwei Migrationen, nur auf der Wegwerf-Datenbank; Namen legt der Bauende fest. Nachtrag vom 23.12.:
statt einer Migration je Stufe eine, damit Stufe B für sich prüfbar bleibt):
- 119 (Stufe B): Kennzeichen der Form am Werk, Format und Vorgabe je Szene.
- 120 (Stufe C): eine Reihe für die Bildaufträge (Auftrag, Abschnitt, Bildnummer, Motiv, Stand, Versuche, Leihe,
  Dateiname, Fehlersatz).
- Neue Funktionen für den Weg der Kurzform stehen neben den alten. Jede bestehende Funktion, die die Migration doch
  ersetzen muss, steht mit Grund im Kopf der Migration, und die Regel „nie … erneut ohne danach 119“ (bzw. 120)
  nennt die betroffenen älteren Dateien. Je Migration ein `verify` und eine Rückweg-Datei wie bei 117 und 118.
- Die Fassungen (118) merken weiter Sprechtext und Bildplan; Format und Vorgabe ändern sich je Szene nie und werden
  nicht mitgeführt.
- Welche Bildart eine Szene der Kurzform trägt (ein bestehender Wert oder ein neuer), legt der Bauende fest; die
  Prüfungen der langen Form bleiben, wie sie sind.

API:
- Für den Arbeiter ein eigener Weg, der die Szenen der Kurzform samt Text, Bildplan, Format und Vorgabe setzt und mit
  den Grenzen der Kurzform prüft. Die bestehenden Wege und `_bild_pruefen` (2 bis 5) bleiben unverändert.
- Für den Bild-Arbeiter: nächsten Bildauftrag holen, Leihe verlängern, Bild abgeben (in die Ablage des Auftrags),
  Fehler melden. Anmeldung wie bei seinen anderen Wegen.
- Am Pult: „Bild neu“ je erzeugtem Bild. Bei einem Reel antworten mit dem Satz aus N2 und ändern nichts: Wunsch je
  Szene, Wunsch zur Gliederung, Wunsch-Entwurf, „Verbessern“, „Ganz neu“, das Eintragen eines Wunsches aus dem Chat.
  Erlaubt bleiben „Nur Ton neu“, das Vormerken des Tons aus dem Chat und das Anwenden eines Vermerks, der nur den Ton
  betrifft (einen vorgemerkten Wunsch kann es bei einem Reel nicht geben).

Prüfseite: zeigt bei einem Reel je Szene die Vorgabe (was gesagt wird, die Bilder in ihrer Reihenfolge, Schlagwort),
die erzeugten Bilder klein mit dem Knopf „Bild neu“, und statt „Verbessern“ und „Ganz neu“ den Satz aus N2. Die
Vorlagen `bildszene`, `avatar` und `clipszene` bekommen Anzeigenamen.

### Bilder aus Motiven

- Der Bild-Arbeiter bekommt eine dritte Art Arbeit, nach Newsletter und Bild-Reel, streng nacheinander wie heute.
- Prompt ohne Textmodell: das Motiv wörtlich, dann ein fester Stil („natürliches Foto, natürliches Licht, echte
  Farben“), dann die bestehenden Zusätze für Qualität und das Verbot von Schrift im Bild. Kein Bildstil der Marke (N3).
- Größe 864×1536, abgegeben als JPEG bis 2 MB in die Ablage des Auftrags. Selbstprüfung und Versuche je Bild wie beim
  Bild-Reel.
- Der Werkbank-Arbeiter wartet, bis jedes Bild fertig oder gescheitert ist, höchstens `10 + 4 × Anzahl` Minuten. Was
  dann noch offen ist, gilt als gescheitert (Ersatzbild 1). Läuft die Bilderzeugung nicht, steht das als Satz am Werk.
- Fertige Bilder lädt er in den Arbeitsordner des Auftrags. Dieser Ordner ist für genau diesen Auftrag als Ordner
  `auftrag` freigegeben, über einen Parameter an `video_bild` und `video_rendern`, nicht über die Umgebung des
  Prozesses. Ein eingerichteter Ordner dieses Namens wird nicht benutzt.
- „Bild neu“ setzt den Bildauftrag zurück. Kommt das neue Bild, wird die Szene neu gerendert und das Video neu
  verbunden. Dafür behält der Arbeiter bei einem Reel je Szene die Aufnahme und die Wort-Zeiten im Arbeitsordner des
  Auftrags, bis das Werk abgeschlossen ist, und rendert daraus neu, ohne zu sprechen. Fehlen sie (anderer Rechner,
  Ordner geleert), spricht er die Szene neu wie beim ersten Bau; bei bezahlter Stimme zählt das wie jede Szene.
- Erzeugte Bilder zählen nicht als Material der Marke und erscheinen in keiner Bildauswahl.

### Reihenfolge der schweren Arbeit

Der Arbeiter spricht und rendert ein Reel erst, wenn seine Bilder entschieden sind. Bilder rechnen einzeln beim
Bild-Arbeiter. Mehr regelt dieser Nachtrag nicht; wie sich Bilderzeugung und lokale Stimme den Grafikspeicher teilen,
bleibt wie heute.

### Stimme

Wie heute je Werk, nichts wird umgestellt: Der Arbeiter spricht schon heute Satz für Satz, und die Tagesgrenze der
bezahlten Stimme zählt Szenen (`video_stimme.TAG_VORGABE`), nicht Sätze. Ein Reel zählt also mit seinen 2 bis 6 Szenen.

Für den Nachweis reicht das nicht: Der Arbeiter verlangt vom Sprech-Dienst heute keine bestimmte Stimme, der Dienst
wählt selbst. Der Arbeiter bekommt deshalb einen Schalter „nur lokal“ (Vorgabe aus, Verhalten im Betrieb unverändert).
Ist er an, verlangt der Arbeiter die lokale Stimme ausdrücklich, nimmt nur einen Sprech-Dienst auf diesem Rechner an
und bricht ab, wenn die Antwort eine andere Stimme nennt, so wie es `workers/kurzform_probe.py` schon tut.

## Fehlerfälle

- Konzept ungültig, Datei fehlt, Folie passt nicht: Der Auftrag scheitert vor dem ersten Bild mit einem Satz.
- Ein Satz ohne Wort-Zeiten oder ein Schritt, dessen Wort es im gesprochenen Satz nicht gibt: Die Szene scheitert laut
  mit Satznummer (Verhalten des Takts, schon gebaut).
- Bilderzeugung aus, Bild gescheitert, Zeit abgelaufen: Ersatzbild 1 und Hinweis am Werk; „Bild neu“ holt es nach.
- Ein alter Arbeiter bekommt ein Reel (falsche Reihenfolge beim Ausrollen): darf nicht vorkommen; die Ausroll-Liste
  nennt die Reihenfolge Datenbank, API, Arbeiter, Bild-Arbeiter, und erst danach kommt die Übergabe (Stufe 4).
- Das fertige Video weicht um mehr als ein Viertel von `sekunden` ab: Hinweis am Werk, kein Neubau.

## Tests

- `kurzvideo_lesen`: Vektoren für jede Grenze der Version 2; `bildfolge` mit und ohne `bei`, Wortfolge doppelt im
  Satz, zu wenige Wörter; Gleichheit der zwei Kopien.
- Skill: Beispiel im Skill ist gültig nach Version 2; die Seite zeichnet mehrere Bilder je Abschnitt.
- Werkbank: Szenen packen (dieselbe Eingabe, dieselben Szenen); Schritte aus der Vorgabe samt `ab_satz` und `ab_wort`
  über zwei Sätze eines Abschnitts hinweg; beide Ersatzbilder; kein Modellaufruf bei einem Reel (der Test scheitert,
  sobald der Modellweg berührt wird); Auftrag ohne `kurzvideo` unverändert (Vergleichstest bleibt grün); Sperren aus
  N2 an jedem der betroffenen Wege; „Nur Ton neu“ baut eine Szene eines Reels wieder im Takt; zwei Abschnitte, die der Satz-Trenner nicht trennt,
  lassen den Auftrag scheitern; der Schalter „nur lokal“ bricht bei einer anderen Stimme ab.
- Bilder: Reihenfolge der drei Arten im Bild-Arbeiter; Prompt ohne Bildstil der Marke; Ordner `auftrag` gilt nur für
  den eigenen Auftrag; „Bild neu“ rendert neu, ohne zu sprechen.
- Migration auf der Wegwerf-Datenbank samt `verify_119` und Rückweg. Die Probe auf der echten Datenbank in einer
  Transaktion mit ROLLBACK gehört zum Ausrollen und braucht ein eigenes Ja.

## Nachweis

Ein Probelauf ohne Sales: Wegwerf-Datenbank, die API dieses Zweigs auf einem freien Port dieses Rechners, echte lokale
Bilderzeugung, lokale Stimme mit dem Schalter „nur lokal“. Die Arbeiter des Zweigs laufen dabei als Schleifen im
Probe-Programm selbst, ohne eigene Gesundheits-Ports, neben den Diensten des Betriebs; im Betrieb wird nichts
angehalten und nichts neu gestartet. Vor dem Lauf prüft der Bauende, dass die lokale Bilderzeugung ihre Aufträge
nacheinander abarbeitet (dann rechnen auch bei Arbeit im Betrieb nie zwei Bilder zugleich) und dass der Betrieb
gerade nichts rendert; sonst wartet der Lauf. Eingabe ist der Text des abgenommenen Probe-Reels
als Konzept der Version 2 (8 Sätze, 14 Bilder, alle als Motiv). Das Ergebnis besteht P1 bis P4, wird an Standbildern
geprüft und dem Betreiber neben dem Muster geöffnet. Vor dem Lauf wird der freie Speicher gemessen; nie zwei schwere
Läufe nebeneinander; die laufende Bilderzeugung des Rechners wird benutzt und nie gestoppt.

## Stufen (je eigener Plan)

- A, Konzept Version 2: Prüfprogramm, Vektoren, Kopie im Marketing, Skill, Seite, Bauanleitungen.
- B, Werkbank-Kurzform: Migration, API, Arbeiter, Prüfseite, Sperren. Zwischenstand prüfbar mit Bildern aus Ordnern.
- C, Bilder aus Motiven: Reihe, Wege, Bild-Arbeiter, „Bild neu“, dann der Nachweis.

Zusammenführen, Push, Ausrollen, die Migration auf der echten Datenbank und das Ablegen des Skills in der Zentrale
brauchen je ein eigenes Ja des Betreibers.

## Offene Punkte für den Betreiber

1. Stimme im Betrieb: Welche Stimme ein Reel dort bekommt, entscheidet wie heute der Sprech-Dienst und die Wahl am
   Werk. Ein Reel zählt mit 2 bis 6 Szenen gegen die Tagesgrenze der bezahlten Stimme (40 Szenen). Ob Reels lokal
   oder bezahlt sprechen sollen, entscheidet der Betreiber vor dem Ausrollen, nach dem Anhören der lokalen Probe.
2. Bildgröße und Bildstil (N3, N4) zeigt erst die Probe.
3. Ändern eines Reels im Chat (N2) ist nicht Teil dieses Baus.

## Dem Bauenden überlassen

Namen von Tabellen, Spalten, Funktionen, Wegen; Wortlaut der Fehlersätze im Rahmen der Beispiele; der genaue feste
Bildstil; Aussehen der Vorgabe auf der Prüfseite; Aufbau des Probelaufs; ob Stufe B und C je ein Zweig-Abschnitt oder
ein Plan mit zwei Teilen sind.
