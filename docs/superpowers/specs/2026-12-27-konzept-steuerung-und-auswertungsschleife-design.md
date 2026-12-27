# Konzept-Steuerung und Auswertungsschleife für Videos: Entwurf

Stand 27.12.2026. Entwurf der Koordination, vom Betreiber noch nicht freigegeben.
Basis: `origin/master` `ad4bcb33`.

## 1. Worum es geht und warum

Die Werkbank schreibt jedes Erklärvideo mit derselben Schreibvorgabe
(`spaces/marketing/claw/video_brief.md`). Darin steht fest: „Entscheider, 34 und älter, keine
Technikfans“, dazu Hook-Formeln, früher Einwand und Humor aus Pannen. Das passt für Werbung an
Entscheider, aber nicht für jede Marke. Auslöser war eine Fortbildung für Fachpersonen: Dort
stünde im Prompt oben die feste Zielgruppe und unten die aus dem Konzept. Die feste steht weiter
vorn und gewinnt.

Der Betreiber will (27.12., sinngemäß):

- Die Zielgruppe wird bei der Marke eingestellt oder steht im Konzept und ist immer auf die
  Leute abgestimmt, die erreicht werden sollen.
- Mehr solcher Felder, fein genug, dass Rowboat immer vollständige Konzepte erstellt. Sein
  Beispiel: 33-Jährige wollen noch Spaß, 40-Jährige wollen Entscheidungsgrundlagen.
- Die Vorbilder-Suche füllt dieselbe Form und sagt, für welche Zielgruppe ein Fund ist.
- Ein Konzept wird mit diesen Angaben erzeugt, auf dem eigenen Kanal verfolgt und ausgewertet.
- Recherche, Konzept, jede neue Fassung und die Zahlen sind immer verknüpft, sodass ein
  wiederholbarer, auswertbarer Vorgang entsteht.
- Eine Rückmeldeschleife an der Prüfseite, und das fertige Video soll zusätzlich von einem
  Modell beurteilt werden.

## 2. Ziele, Nicht-Ziele, was nicht passieren darf

**Ziele**

1. Eine Steuerung aus acht festen Auswahlfeldern, die im Prompt wirklich etwas ändert.
2. Die Marke gibt den Standard, das Konzept darf je Video abweichen.
3. Vorbild, Konzept, Fassungen, Beitrag, Zahlen und Bewertung hängen an einer Kette und stehen
   an einer Stelle lesbar beieinander.
4. Eine Bewertung des fertigen Videos vor der Freigabe, mit Vorschlägen, die er als Wunsch
   übernehmen kann.

**Nicht-Ziele (bewusst später oder gar nicht)**

- Kein selbsttätiges Ändern von Prompts, Skills oder Marken-Standards aus den Zahlen. Die
  Schleife zeigt, der Betreiber entscheidet.
- Kein selbsttätiges Anwenden von Vorschlägen der Bewertung. „Verbessern“ drückt nur er.
- Kein Posten ohne seine Freigabe auf der Freigabe-Seite in Sales. Daran ändert sich nichts.
- Der Regie-Weg (`spaces/video/regie`) hat eigene Prompts und bekommt die Steuerung in einem
  eigenen späteren Schritt.
- Zahlen anderer Plattformen als YouTube, sowie Wiedergabezeit und Abbruchkurve (brauchen eine
  erweiterte Freigabe seines Kontos).

**Was nicht passieren darf**

- Videos bestehender Marken ändern sich, ohne dass jemand etwas eingestellt hat.
- Ein Feld, das man ausfüllt und das nichts bewirkt.
- Eine Zahl, die ein Modell erfunden hat, steht als Messwert da.
- Vom Vorbild wird mehr übernommen als die Machart. Inhalt, Figuren, Bilder und Stimme eines
  fremden Videos bleiben draußen.
- Die Bewertung ersetzt die Fachfreigabe bei Fachinhalten.

## 3. Was heute schon da ist

Selbst nachgelesen:

- Marken-Datei `companys/<Firma>/Marke.md` mit Kopfteil (`schluessel: wert`) und Abschnitten,
  darunter „Zielgruppe“ (`claw/markenprofil.py`, `claw/markenwissen.py`).
- Die Vorbilder-Suche liest Zielgruppe und Abgrenzung der Marke schon aus dieser Datei
  (`deploy/headless/vorbilder/server.py`, `profil_lesen`).
- Das Videokonzept hat das Pflichtfeld `zielgruppe`. Die Prüfung gibt es in mehreren Kopien mit
  gleichem Wortlaut: im Rowboat-Fork (`skills/konzept`), in
  `deploy/headless/auftraege/konzept_lesen.py` („Teil des Vertrags mit dem Fork“, gemeinsame
  Prüfvektoren), als Kopie in Sales und unter `spaces/marketing/workers/`.
- Das Kurzvideo-Konzept (`deploy/headless/skills/kurzvideo-konzept/SKILL.md`, Version 2) hat
  `zielgruppe` und `bauanleitung`. Seine Prüfung hat eine eigene Kopie, lehnt unbekannte
  Schlüssel ab, und eine Übergabe an die Werkbank gibt es für diese Konzepte noch nicht.
- Die Werkbank schreibt für Kurzvideos keinen Text, sie nimmt den Sprechtext wörtlich aus dem
  Konzept. Beim Erklärvideo mit Konzept wird die erste Gliederung ohne Modell 1:1 übernommen.
- Feste Annahmen zum Aufbau stehen nicht nur in der Schreibvorgabe, sondern auch im Prompt der
  Gliederung (`claw/video_texte.py`, `gliederung_prompt`: Einstieg mit Ergebnis, Einwand und
  Agenda, am Ende ehrliche Grenzen und Wiederholung des Hooks).
- Die Schreibvorgabe kommt aus `werkbank_arbeiter._brief()`; `_brief_mit_stil` hängt Ton und
  Hooks aus dem Stilprofil der Marke an.
- `marketing.video_werke.hinweise` (jsonb) mit dem Weg `POST /{aid}/hinweis`.

Laut Suchbericht, nicht Zeile für Zeile geprüft:

- Die Kette Konzept → Übergabe → Auftrag → Werkbank → Sales-Beitrag → Plattform-Kennung ist
  gespeichert (`video_uebergabe`, `drafts.auftrag`, `activities.payload.beitrag`), aber
  nirgends zusammengeführt. Am Auftrag fehlt die Nummer des Vorbilds.
- Jede Szenenfassung mit dem Wunsch, der zu ihr führte, liegt in
  `marketing.video_szenen_fassungen`. Die Lesefunktion `marketing.video_fassungen` hat keinen
  Aufrufer.
- Fertige Videos misst nur der Reel-Weg (`workers/video_claw.py`, `reel_messen`, ohne Modell).
  Die Machart-Vermessung der Vorbild-Übernahme kann auch eine eigene Datei messen
  (`regie/katalog/eintrag.py`, `aus_datei`), braucht dafür aber das Schnittprogramm.
- Zahlen eigener Videos holt kein Code. Es gibt eine ausgeschaltete Rowboat-Aufgabe, die
  Aufrufzahlen für eine feste Liste von Hand über den Browser am PC abliest.

## 4. Wege, die zur Wahl standen

**A. Eine zweite Schreibvorgabe je Marke** („Marketing“ oder „Fortbildung“). Klein, aber grob:
Zwei Marken mit verschiedenem Ton bräuchten wieder eine dritte Datei. Verworfen, weil der
Betreiber feiner steuern will.

**B. Freitext-Felder** für Ton, Spannung und so weiter. Flexibel, aber nicht prüfbar und nicht
vergleichbar. Zwei Konzepte mit „eher locker“ und „ziemlich locker“ lassen sich nicht
auswerten. Verworfen.

**C. Feste Auswahlfelder mit Bausteinen im Prompt, Bündel als Abkürzung.** Jeder Wert eines
Felds hat genau einen Textbaustein. Marke gibt den Standard, Konzept überschreibt. Werte sind
zählbar, also später gegen Zahlen auswertbar. **Gewählt**, vom Betreiber am 27.12. bestätigt
(„finde ich gut“).

## 5. Der Entwurf in fünf Stufen

Jede Stufe ist für sich nutzbar und bekommt einen eigenen Plan.

### Stufe 1: Steuerung im Konzept und bei der Marke

**Die Felder** (Objekt `steuerung`, in beiden Konzeptarten gleich):

| Schlüssel | Werte | Wirkung im Text |
|---|---|---|
| `vorwissen` | `laie`, `praktiker`, `fachperson` | Fachbegriffe erklärt, sparsam oder frei |
| `ziel` | `neugier`, `entscheiden`, `lernen`, `handeln` | Aufbau: Hook und Twist, Entscheidungsgrundlage, Lernziel und Wiederholung, klare Aufforderung |
| `ton` | `locker`, `freundlich_sachlich`, `nuechtern` | Wortwahl |
| `anrede` | `du`, `sie` | Anrede |
| `humor` | `keiner`, `leicht`, `deutlich` | ob Pannen und Augenzwinkern vorkommen |
| `spannung` | `ruhig`, `mittel`, `aufregend` | Stärke des Einstiegs, Satzlänge, Takt der Bildschritte |
| `erzaehlform` | `erklaerung`, `fallgeschichte`, `frage_antwort`, `schritt_fuer_schritt` | Abfolge der Szenen |
| `belege` | `unterlagen`, `quelle_nennen` | bei `quelle_nennen` wird die Quelle im Sprechtext oder auf der Folie genannt |

Ton und Anrede zählen für den Betreiber als eine Stellschraube; es sind die sieben
abgestimmten.

**Bündel** (fertige Sätze der acht Werte):

- `bisher`: kein Wert gesetzt. Der Prompt bleibt Zeichen für Zeichen wie heute, samt festem
  Zielgruppen-Satz. Das ist der Zustand jeder Marke, die nichts einstellt.
- `fortbildung`: fachperson, lernen, freundlich_sachlich, sie, keiner, ruhig, erklaerung,
  quelle_nennen.
- `entscheider`: praktiker, entscheiden, nuechtern, sie, keiner, mittel, erklaerung, unterlagen.
- `jung_locker`: laie, neugier, locker, du, deutlich, aufregend, fallgeschichte, unterlagen.

**Wo die Werte stehen und was gilt**

1. Im Konzept: `steuerung` im Videokonzept und im Kurzvideo-Konzept. Fehlt das Objekt, ist das
   gültig (alte Konzepte). Ist es da, müssen alle acht Schlüssel da und gültig sein.
2. Bei der Marke: Kopfteil von `Marke.md`, Schlüssel `video_buendel` und je Feld
   `video_<schluessel>`. Einstellbar auf der Markenseite als Block „Video-Vorgaben“ mit
   Auswahllisten.
3. Rangfolge je Feld: Konzept, dann Marke, dann Bündel der Marke, dann `bisher`.
4. Zielgruppe: Feld im Konzept, sonst Abschnitt „Zielgruppe“ der Marke. Der feste Satz in der
   Schreibvorgabe gilt nur noch im Zustand `bisher`.

**Zwei Zustände, nichts dazwischen.**

- *Nichts gesetzt* (weder Konzept noch Marke): Zustand `bisher`. Schreibvorgabe und Prompts
  sind Zeichen für Zeichen wie heute.
- *Mindestens ein Wert gesetzt*: Es gilt die zusammengesetzte Vorgabe. Felder, die niemand
  gesetzt hat, bekommen den Grundsatz, der dem heutigen Verhalten am nächsten kommt: `laie`,
  `entscheiden`, `freundlich_sachlich`, `sie`, `leicht`, `mittel`, `erklaerung`, `unterlagen`.

**Welche Marke zählt.** Standard und Zielgruppe kommen aus der Marken-Datei der Marke, deren
Ton schon heute gilt (`werkbank_arbeiter.stil_mandant`): bei einem Video im Aussehen einer
anderen Marke also aus deren Datei.

**Rowboat erstellt vollständige Konzepte.** Beide Konzept-Skills lesen den Standard aus der
Marken-Datei, schlagen Abweichungen aus der Zielgruppe vor und nennen sie dem Betreiber in
einem Satz („Marke steht auf Sie und nüchtern, für diese Zielgruppe schlage ich du und leichten
Humor vor“). Geschrieben wird `steuerung` mit allen acht Werten, sobald die Marke Vorgaben hat
oder der Betreiber Werte bestätigt. Hat die Marke nichts eingestellt und bestätigt niemand
etwas (zum Beispiel ein Konzept aus einer Hintergrundaufgabe), bleibt `steuerung` weg. So
ändert sich kein Video einer Marke, bei der niemand etwas eingestellt hat. Die Konzeptseite
zeigt die acht Werte an.

**Wo die Felder greifen.**

- `ziel` und `erzaehlform` bestimmen den Aufbau. Der entsteht beim Schreiben des Konzepts in
  Rowboat, weil die Werkbank die Gliederung eines Konzepts 1:1 übernimmt. Die Bausteine dafür
  stehen deshalb in den Konzept-Skills. Bei einem Auftrag ohne Konzept ersetzt der Baustein
  die festen Aufbau-Zeilen im Prompt der Gliederung.
- Die übrigen Felder wirken auf den Sprechtext: beim Erklärvideo in der Werkbank, beim
  Kurzvideo in Rowboat, weil dessen Sprechtext wörtlich aus dem Konzept kommt.
- Steuerung schlägt Stilprofil: `ton` und `anrede` gelten vor den Beispielsätzen der Marke.
  Die Beispielsätze bleiben als Vorbild für die Wortwahl. Hooks aus dem Stilprofil gehen nur
  bei `ziel` `neugier` oder `handeln` mit.

**In der Werkbank.** Die Schreibvorgabe wird aus Bausteinen zusammengesetzt: ein Kern (Regeln
für Sprechtext, Bildarten, Übergänge) plus je Feld der Baustein des gewählten Werts plus eine
Zeile Zielgruppe. Die Rangfolge „Wunsch vor bisheriger Fassung vor Konzept“ bleibt.

**Zwei Felder wirken mechanisch**, damit sie nicht nur Bitten sind:

- `anrede`: Der Sprechtext enthält keine Anrede der anderen Form. Ein Verstoß läuft wie jede
  andere Szenenprüfung: Fehlersatz zurück ans Modell, ein neuer Versuch, danach ein Hinweis.
- `belege = quelle_nennen`: Der Code setzt selbst eine Quellenzeile auf die Folien der Szene,
  aus den Belegen der Szene und mit dem Namen des Dokuments im Wissen. Das Modell muss dafür
  nichts tun und kann es nicht vergessen. `auftrag` und `konzept` sind keine nennbare Quelle
  und erscheinen nicht. Für Kurzvideos gibt es diesen Wert erst, wenn deren Konzept Belege
  führt; bis dahin lässt die Prüfung dort nur `unterlagen` zu.

Die übrigen Felder lenken nur. Ob sie wirken, zeigt die Probe.

**Probe vor dem Ausrollen.** Je Bündel ein Probetext zum selben Testkonzept, nebeneinander für
den Betreiber. Das läuft über die bestehende Modell-Tür der Werkbank und ihre Tagesgrenze.

### Stufe 2: Die Vorbilder-Suche füllt die Form

- Beim Urteil `ja` gibt die Suche zusätzlich einen Satz „Für wen ist das Video“ ab (höchstens
  200 Zeichen). Mehr lässt sich aus Titel und Beschreibung nicht ehrlich ableiten.
- Die Übernahme (Vermessung mit Text und Standbildern) schätzt die acht Werte des Vorbilds und
  schreibt sie in den Kopf der Bauanleitung oder des Skill-Entwurfs. Das ist eine Schätzung
  eines Modells und wird so genannt.
- Baut Rowboat ein Konzept auf einem Vorbild auf, zeigt es beide Sätze nebeneinander: Werte des
  Vorbilds und Standard der Marke. Wo sie abweichen, entscheidet der Betreiber.
- Das Konzept bekommt das Feld `vorbild` (`null` oder die Kennung aus Marke und Nummer). Es
  wandert mit in Übergabe und Auftrag. Titel und Adresse des Vorbilds schreibt die Übernahme
  in den Abschnitt Herkunft der Bauanleitung oder des Skill-Entwurfs, weil der Fund nach 28
  Tagen aufgeräumt wird. Der Verlauf (Stufe 5) liest sie von dort.
- **Übergabe für Kurzvideo-Konzepte.** Die fehlt heute und gehört zu dieser Stufe, sonst endet
  die Kette beim Reel am Konzept: gleicher Ablauf wie beim Erklärvideo, mit Bestätigung des
  Betreibers in Sales.
- Auswählen darf weiter nur der Betreiber. Abschrift und Standbilder bleiben am PC.

### Stufe 3: Bewertung des fertigen Videos

Nach dem Zusammenfügen, vor „Fertig, an Sales“, für Erklärvideo und Kurzvideo.

1. **Messen ohne Modell:** Länge, Szenenzahl, Bildwechsel je Minute, längstes Standbild, Wörter
   je Minute, Sekunden bis zur ersten Aussage, Lautstärke, Pausen. Grundlage ist die
   Reel-Vermessung, erweitert auf lange Videos. Ist ein Vorbild verknüpft und sind dessen
   Messwerte noch da, stehen sie daneben.
2. **Urteilen mit Modell:** ein Aufruf je Videofassung über die Modell-Tür der Werkbank.
   Eingang: Steuerung, Zielgruppe, Sprechtexte, Messwerte. Ausgang als JSON: je Feld
   `getroffen`, `teilweise` oder `verfehlt` mit einem Satz Begründung, dazu höchstens fünf
   Vorschläge, jeder an eine Szenennummer gebunden. Keine Zahl vom Modell. Die Kurzform
   „6 von 8 getroffen“ rechnet der Code.
3. **Anzeige auf der Prüfseite:** ein Kasten „Bewertung“ mit Messwerten, Urteil je Feld und
   Vorschlägen. Je Vorschlag ein Knopf „Als Wunsch übernehmen“, der nur das Wunschfeld der
   Szene füllt. Anwenden bleibt sein Klick.
4. **Ehrliche Grenzen im Kasten:** Das Modell hört den Ton nicht und sieht in der ersten
   Ausbaustufe keine Bilder. Ob Standbilder mitgehen können, klärt der Plan am Regie-Prüfer,
   der das schon tut.
5. **Die Bewertung sperrt nichts.** Sie ersetzt keine Fachfreigabe.

Ablage ohne neue Tabelle: Der volle Befund als Datei neben dem Video, die Kurzform über den
bestehenden Hinweis-Weg. Reicht das für die Prüfseite nicht, braucht es eine Spalte und damit
das Wort des Betreibers.

### Stufe 4: Zahlen der eigenen Videos

- Ein fester Abruf ohne Browser und ohne Modell: für jeden versendeten Beitrag mit
  YouTube-Kennung Aufrufe, Likes und Kommentare über die YouTube-Schnittstelle. Den Zugang
  dafür gibt es bei der Vorbilder-Suche schon. Nicht öffentliche Videos liefern keine Zahlen
  und werden so vermerkt.
- Auslöser ist eine Rowboat-Hintergrundaufgabe nach dem Muster der Vorbilder-Suche: Sie ruft
  ein Werkzeug auf und schreibt selbst nichts. Einmal täglich.
- Jede Messung wird mit Zeitpunkt gespeichert. Ausgewertet werden feste Alter: Tag 1, 3, 7, 28.
- Ablage zum Start als Datei an der Zentrale, wie die Ablage der Vorbilder-Suche. Eine Tabelle
  folgt, wenn über viele Videos hinweg gezählt werden soll.
- Die Kennungen kommen aus den Versand-Belegen in Sales und werden dort nur gelesen.
- Die alte Browser-Aufgabe bleibt ausgeschaltet liegen. Löschen entscheidet der Betreiber.

### Stufe 5: Der Verlauf je Konzept

Die bestehende Notiz neben dem Konzept („… – Video“) wird zum Verlauf. Code schreibt sie, kein
Modell:

- **Vorbild:** Kennung, Titel, Adresse, geschätzte Werte.
- **Vorgaben:** die acht Werte und je Wert die Herkunft (Konzept, Marke, Bündel).
- **Fassungen:** je Fassung Datum, der Wunsch, der zu ihr führte, und die Kurzform der Bewertung.
- **Beitrag:** Kanal, Adresse, Datum der Freigabe.
- **Zahlen:** Tabelle nach Messalter.

Dafür bekommt die vorhandene Lesefunktion der Fassungen einen Lese-Endpunkt. Die
Konzept-Skills lesen den Verlauf, wenn eine neue Fassung oder ein Folgekonzept entsteht, und
dürfen daraus vorschlagen, nicht entscheiden.

## 6. Festlegungen der Koordination

Vom Betreiber nicht einzeln entschieden, hier gesetzt und jederzeit änderbar:

- Die Schlüssel und Werte der Tabelle in Stufe 1, die drei Bündel und ihre Zusammensetzung.
- `steuerung` fehlt = gültig; ist es da, dann vollständig.
- Nur zwei mechanisch wirkende Felder (Anrede, Quelle nennen); die Quellenzeile setzt der Code.
- Der Grundsatz für nicht gesetzte Felder und die Regel „`steuerung` nur schreiben, wenn die
  Marke Vorgaben hat oder der Betreiber bestätigt“.
- Steuerung vor Stilprofil; Standard aus der Marke, deren Ton gilt.
- `ziel` und `erzaehlform` wirken beim Schreiben des Konzepts.
- Die Übergabe für Kurzvideo-Konzepte gehört zu Stufe 2.
- Keine Punktzahl vom Modell.
- Dateiablage vor Tabelle in Stufe 3 und 4.
- Tagesabruf und die Messalter 1, 3, 7, 28.
- Der Regie-Weg folgt getrennt.

## 7. Was das Wort des Betreibers braucht

- Ausrollen jeder Stufe an PC und Zentrale.
- Welche Marke welches Bündel bekommt. Bis dahin bleiben alle auf `bisher`.
- Stufe 3: ob die Bewertung die Tagesgrenze der Werkbank mitnutzt oder eine eigene bekommt.
- Stufe 4: Abruf mit seinem YouTube-Zugang, Einschalten der Hintergrundaufgabe, Lesen der
  Versand-Belege.
- Jede neue Spalte oder Tabelle auf der echten Datenbank, falls die Dateiablage nicht reicht.
- Erweiterte Kontofreigabe für Wiedergabezeit und Abbruchkurve.

## 8. Dem Plan überlassen

- Wortlaut der Bausteine je Wert und der Kern der Schreibvorgabe.
- Wie die Steuerung vom Auftrag zum Arbeiter gelangt (Felder der Arbeitsabfrage).
- Wie alle Kopien der Konzeptprüfung im Gleichschritt bleiben (Fork, Zentrale, Sales,
  Marketing; gemeinsame Prüfvektoren und die Kopie-Tests erweitern). Reihenfolge beim
  Ausrollen: erst jede Prüfung, die die neuen Schlüssel kennen muss, zuletzt die Skills, die
  sie schreiben. Sonst lehnt eine alte Prüfung ein neues Konzept ab.
- Ob die Folienvorlagen eine Quellenzeile tragen können oder eine bekommen.
- Auf welchem Weg Kurzvideos heute zum Auftrag werden und wo die neue Übergabe anschließt.
- Form der Bewertungsdatei und des Kastens auf der Prüfseite.
- Wo das Werkzeug für die Zahlen sitzt und wie es die Versand-Belege liest.
- Erweiterung der Reel-Vermessung auf lange Videos mit weichen Blenden, die der heutige
  Schnitt-Zähler unterschätzt.

## 9. Reihenfolge

1, dann 3, dann 2, dann 4 und 5 zusammen. Stufe 1 und 3 brauchen nichts von außen und liefern
sofort etwas Sichtbares: passende Texte und eine Bewertung. Stufe 2 baut auf den Feldern aus 1
auf. Stufe 4 und 5 brauchen seine Freigaben und ergeben erst zusammen den Verlauf.
