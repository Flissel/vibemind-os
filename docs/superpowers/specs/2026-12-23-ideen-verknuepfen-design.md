# Idee als Anker: wie Ideen, Entwürfe, Rowboat und Werkbank zusammenhängen (Entwurf, 23.12.2026)

Stand: vom Betreiber am 23.12.2026 abgenommen, alle drei Fragen aus Abschnitt 10 nach der
Empfehlung entschieden. Gebaut ist nichts. Geschrieben von der Koordination im Auftrag des
Betreibers. Gelesen am Stand `46743d8f` von master, Submodul `voice` am Stand des PC-Betriebs.

## 1. Absicht

Heute entstehen Ergebnisse an vier Orten, die nichts voneinander wissen: Ideen mit ihren Karten
in der App, Prototypen im Entwurfsdienst (in Arbeit), Konzepte im Wissen von Rowboat und Videos
in der Werkbank. Wer von einem Video zur Idee dahinter will, muss suchen.

Der Betreiber will einen Plan, wie das zusammenhängt. Sein Auftrag am 23.12., sinngemäß: Open
Design gehört in VibeMind, als Werkstatt neben dem Ideen-Bereich; das Verknüpfen über die Idee
„klingt eigentlich ganz gut“; offen sei, wie viel wo angezeigt wird; in Rowboat müsse eigentlich
alles stehen, am besten gleich als HTML.

## 2. Was der Betreiber entschieden hat und was nicht

Von ihm an die Koordination gesagt (23.12.):

- Die Idee ist der Anker, Ergebnisse hängen an ihr. („Das klingt eigentlich ganz gut.“)
- In Rowboat soll alles stehen, bevorzugt als HTML.
- Open Design hat er selbst als App ausprobiert und will es in VibeMind haben.

Nur in der Mitschrift eines Sprachanrufs gehört, von ihm nicht bestätigt:

- Der Ideen-Bereich soll neben Projekten auch Marketing-Konzepte tragen.
- Open Design soll eher eine eigene Anwendung sein, in der Prototypen und Entwürfe gestaltet
  werden; im Ideen-Bereich bleiben Recherche und der Weg zum Projekt.
- Kampagnenseite und Folien gehören beide dazu.

Alles Weitere in diesem Papier ist Festlegung der Koordination im Auftrag des Betreibers und in
Abschnitt 11 einzeln aufgeführt. Ein Prüfer hat den Entwurf am 23.12. gegen den Code gelesen;
seine Funde sind eingearbeitet.

## 3. Ziele, Nicht-Ziele, Anti-Ziele

Ziele

- Von jedem Ergebnis kommt man mit einem Schritt zur Idee und von der Idee zu jedem Ergebnis.
- In Rowboat ist zu jeder Idee alles lesbar und über die Wissens-Suche auffindbar.
- Es gibt je Sache genau eine Stelle, an der sie geändert wird.

Nicht-Ziele

- Bearbeiten in beide Richtungen. Die Kopie in Rowboat ist nur zum Lesen.
- Die Ideen-Datenbank nach Rowboat verlegen oder Rowboat in den Ideen-Bereich einbetten.
- Neue Tabellen oder Felder. Keine Stufe braucht eine Datenbank-Erweiterung.
- Änderungen an Sales oder am Bestell-Werkzeug.

Anti-Ziele (wäre ein Fehlschlag, auch wenn es läuft)

- Kopien, die still auseinanderlaufen, weil jemand die Kopie ändert.
- Adressen, Schlüssel oder Auftragsgeheimnisse in Karten oder im Wissen.
- Private Ideen landen im Wissen, das Hintergrund-Agenten lesen.
- Eine fremd erzeugte HTML-Seite im Wissen lädt etwas aus dem Netz.

## 4. Stand heute (am Code gelesen)

Wörter: „Idee“ meint in diesem Papier, was der Betreiber eine Idee nennt und der Code eine
Bubble: eine Zeile in `ideas`. Ihre Karten sind Zeilen in `canvas_nodes`. Im Code heißen die
Werkzeuge für Ideen `bubble_*` und die für Karten `idea_*`.

Von der Koordination selbst nachgelesen:

- Karten haben `node_type`, `title`, `content`, `linked_idea_id`, `linked_project_id`,
  `summary` und ein freies Feld `metadata` (jsonb).
- Ideen haben schon eine Einordnung: `ideas.category` mit den Werten `marketing`,
  `crowdfunding`, `code_project`, `research`, `general`, abgesichert in der Datenbank
  (`spaces/marketing/db/036_bubble_classifier_columns.sql`). Ein Klassifizierer setzt sie und
  merkt das in `auto_classified`. Daneben gibt es `ideas.kind` (`idea` oder `post_draft`).
- Ein Verteiler macht aus Ideen mit `auto_classified`, `category='marketing'` und Kanälen
  Entwürfe zum Versenden, die auf Freigabe warten (`spaces/marketing/workers/bubble_dispatcher.py`).
- `bubble_update` ändert an einer Idee nur Titel, Beschreibung und Schlagwörter
  (`spaces/ideas/mcp_server.py`). Kein Werkzeug erreicht `category` oder `ideas.metadata`.
- Dokument-Karten kennen heute die Arten `zusammenfassung` und `white_paper`.
- Die Wissens-Suche von Rowboat liest `.md`, `.html` und `.htm`.
- HTML unter `knowledge/` läuft in Rowboat mit einer Regel ohne Netz: Skripte und Stile nur
  eingebettet, Bilder nur als eingebettete Daten. Konzepte tragen einen Datenblock
  `rowboat-konzept` mit `art`, `bezuege` und wahlweise `video`. Ein Bezug muss in doppelten
  eckigen Klammern stehen, sonst ergibt er keine Verknüpfung. Ein Videokonzept trägt nach der
  Übergabe die kurze Auftragsnummer in `video.auftrag`. Die Ansicht fasst HTML bis 5 MB an
  (`packages/shared/src/konzept.ts` im Rowboat-Fork).
- Änderungen an Ideen landen über einen Auslöser in `ideas_sync_outbox`
  (`supabase/migrations/20260610_ideas_sync_triggers.sql`).
- Der vorhandene Abgleich „Worker A“ schreibt Markdown in den Wissens-Ordner der PC-App
  (`~/.rowboat/knowledge/`), nicht an die Zentrale. Er ist per Schalter aus
  (`VIBEMIND_BUBBLE_SYNC_ENABLED`).
- An die Zentrale schreibt heute der Rückweg der Werkbank, über `workspace:writeFile`
  (`spaces/marketing/workers/video_rueckweg.py`).
- Der Entwurf des Entwurfsdienstes legt die Prototyp-Karte fest: `node_type="dokument"`,
  `metadata.art="prototyp"`, `metadata.auftrag`, `metadata.stand`, keine Adresse, höchstens ein
  Prototyp je Idee, und nur das Werkzeug `idea_prototyp` schreibt sie. Der Dienst bietet nur
  Prototypen an, keine Folien und keine Kampagnenseite.

Von einem Prüfer am Code gelesen, von der Koordination nicht nachgeprüft:

- Kartenänderungen landen in einer zweiten Warteschlange, `canvas_sync_outbox`, aber nur für
  Karten mit `linked_idea_id`. Worker A leert beide.
- Die Leinwand der App hat keinen Zweig für `dokument` und setzt Text an mehreren Stellen
  ungeschützt als HTML ein: bei unbekannten Arten, bei Notizen, bei Links und Bildern
  (`voice/electron-app/renderer/universe_canvas.js`).
- `metadata` wird überall ganz gelesen und ganz zurückgeschrieben. Schreiben zwei zugleich,
  verliert einer seine Änderung.
- Die Bewertung einer Idee zählt Titel und Text der Karten, nicht ihr `metadata`.
- Anzeige: Jede Dokument-Art außer `zusammenfassung` und `white_paper` wird als „White Paper“
  angezeigt.
- Das Bestell-Werkzeug schickt den Video-Auftrag an Sales und schreibt nicht selbst ins
  Auftragsbuch. Beide Stellen übernehmen nur bekannte Felder; ein Zusatzfeld würde still
  verworfen und änderte außerdem den Schutz gegen doppelte Aufträge.
- `bubble_delete` löscht mit der Angabe `mit_karten` die Karten mit; ohne sie bleiben sie ohne
  Idee stehen.
- Ein weiterer Weg nach Rowboat existiert: `spaces/marketing/workers/bubble_rowboat_export.py`
  schreibt je eingeordneter Idee ein Dokument mit ihrer Beschreibung, in eine Richtung.
- Ein Kennzeichen für private Ideen gibt es nicht.

## 5. Wege (erwogen)

**A. Idee als Anker, Verweise auf Karten, Rowboat bekommt eine Lese-Kopie als HTML.** Gewählt.
Die Idee bleibt in der Datenbank der Meister. Jedes Ergebnis ist eine Karte an der Idee, die
nur einen Verweis trägt. Ein Schreiber erzeugt je Idee eine HTML-Seite in Rowboat. Kostet: ein
neuer Schreiber und ein Werkzeug; Rowboat zeigt den Stand vom letzten Schreiben, nicht live.

**B. Rowboat als Anker.** Das Konzept in Rowboat ist der Meister, die Idee verweist nur darauf.
Passt wörtlich zu „in Rowboat steht alles“. Verworfen, weil Bewertung, Reife und Befördern an
der Idee in der Datenbank hängen. Es gäbe zwei Meister, und Rowboat liefe am Mini-PC, während
Prototypen nur am PC ansehbar sind.

**C. Den vorhandenen Abgleich in beide Richtungen ausbauen.** Er existiert und ist getestet.
Verworfen als Hauptweg, weil er Markdown schreibt und nicht HTML, weil ein Rückweg Schleifen
und stille Abweichungen möglich macht, und weil Prototypen Ordner sind und kein Text.
Außerdem schreibt er in die PC-App und nicht an die Zentrale. Wiederverwendet werden seine
Auslöser, also die zwei Warteschlangen.

## 6. Festlegungen

### 6.1 Die Verweis-Karte

Jedes Ergebnis außerhalb des Ideen-Bereichs ist eine Karte an der Idee:

- `node_type = "dokument"`, `linked_idea_id` = die Idee.
- `metadata.art`: `prototyp` (aus dem Entwurfsdienst, schon festgelegt), neu `konzept`
  (HTML-Konzept in Rowboat) und `video` (Auftrag der Werkbank). Vorgemerkt, aber noch von
  keinem Dienst geliefert: `folien` und `kampagnenseite` (Abschnitt 6.5).
- `metadata.dienst`: `entwurf`, `rowboat` oder `werkbank`.
- `metadata.kennung`: was der Dienst braucht, um die Sache zu finden. Bei Rowboat der Pfad
  unter `knowledge/`, bei der Werkbank die kurze Auftragsnummer aus dem Konzept.
- `metadata.stand`, `metadata.stand_am`, bei Bedarf `metadata.fassung`.
- `title` und `content`: Titel und ein fester kurzer Satz. Alles, was sich ändert (Stand,
  Fassung, Datum), steht nur in `metadata`. So wird die Bewertung der Idee durch einen
  Standwechsel nicht ungültig. Kein Volltext, keine Adresse.

Wörter für den Stand der Karte: `laeuft`, `wartet`, `fertig`, `abgebrochen`, `fehler`,
`unbekannt`. Jeder Dienst hat eigene Wörter; je Dienst bildet eine kleine Tabelle sie darauf ab
(Entwurfsdienst etwa `baut` auf `laeuft`, das Auftragsbuch `wartet_freigabe` auf `wartet`).

Karten schreibt nur der Ideen-Dienst. Für `konzept` und `video` bekommt er ein Werkzeug
`idea_verweis` (Idee, Art, Dienst, Kennung, Stand, Titel). Es legt an oder frischt auf; gleich
ist, was in Idee, Art und Kennung übereinstimmt. Die Art `prototyp` lehnt es ab: Die
Prototyp-Karte schreibt weiter nur `idea_prototyp`, wie der Entwurfsdienst es festlegt, und
behält ihr Feld `metadata.auftrag`. Lesender Code behandelt es als Kennung des Dienstes `entwurf`.

`metadata` wird beim Schreiben zusammengeführt, nicht ganz ersetzt, und nur geschrieben, wenn
sich der Stand wirklich geändert hat. Sonst erzeugt jedes Nachsehen einen Eintrag in der
Warteschlange.

Der Stand wird geholt, nicht gemeldet: beim Öffnen der Idee und bei jedem Lauf des Schreibers
(6.4). Antwortet ein Dienst nicht, bleibt die Karte, der Stand heißt `unbekannt`, und
`stand_am` zeigt, wie alt das letzte Wissen ist.

### 6.2 Die Art einer Idee

Es entsteht kein neues Feld. Die vorhandene Einordnung `ideas.category` entscheidet den Weg:

- `marketing`: Recherche, Konzept in Rowboat, Auftrag an die Werkbank, Video. Bewerten und
  Befördern zum Projekt werden nicht angeboten.
- alles andere, auch leer: Recherche, White Paper, Prototyp, Bewerten, Befördern. Wie heute.

Der Mensch muss die Einordnung selbst setzen können. Dafür bekommt der Ideen-Dienst ein
Werkzeug, das `category` setzt und dabei `auto_classified` auf falsch stellt. Damit greift der
Verteiler nicht: Er verarbeitet nur automatisch eingeordnete Ideen. Eine von Hand als Marketing
eingeordnete Idee wird also nicht von selbst zu Versand-Entwürfen.

### 6.3 Was wo angezeigt wird

| Ort | Wofür | Zeigt | Zeigt nicht |
| --- | --- | --- | --- |
| Ideen-Bereich der App | Überblick und Entscheiden | Die Idee mit allen Karten. Je Ergebnis eine Karte mit Art, Titel, Stand, Datum und einem Knopf „Öffnen“ | Den Prototyp selbst, das Video, den Volltext eines Konzepts |
| Werkstatt (Entwurfsdienst mit Open Design) | Gestalten | Den Prototyp in voller Größe mit seinen Fassungen; oben steht, zu welcher Idee er gehört | Recherche, Bewertung |
| Rowboat, Wissen an der Zentrale | Lesen, Suchen, Bestellen | Je Idee eine HTML-Seite mit allem Lesbaren: Beschreibung, Recherche und White Paper im Volltext, je Ergebnis ein Abschnitt mit Stand, dazu der fertige Prototyp als eigene Datei daneben | Nichts zum Ändern. Die Seite ist erzeugt und sagt das oben |
| Werkbank | Video prüfen | Den Auftrag wie heute. Der Weg zur Idee führt über das Konzept | Karten der Idee |

Merksatz: Im Ideen-Bereich wird entschieden, in der Werkstatt gestaltet, in Rowboat gelesen
und bestellt, in der Werkbank das Video geprüft.

So sieht die Karte in der App aus. Stand, Fassung und Datum kommen aus den Kartendaten, nicht
aus dem Text:

```
┌ Prototyp ──────────────── fertig ┐
│ Buchungsseite für Kurse           │
│ Fassung 2 · 23.12. 16:05          │
│                       [ Öffnen ]  │
└───────────────────────────────────┘
```

### 6.4 Die Kopie in Rowboat

Ziel ist die Zentrale am Mini-PC, nicht die PC-App. Ort: `knowledge/Ideen/<Titel> ~<Kurzkennung>/`.
Der Ordnername wird beim ersten Schreiben festgelegt und danach nicht mehr geändert, damit
Bezüge aus Konzepten nicht brechen. Der Titel auf der Seite folgt der Idee.

Dateien:

- `index.html`: die Seite der Idee. Eigenes, schlichtes HTML ohne Skript. Jeder Text aus der
  Datenbank wird geschützt eingesetzt. Oben steht: erzeugt, wann, nur zum Lesen, Änderungen
  werden überschrieben. Ein Datenblock mit der eigenen Kennung `vibemind-idee` trägt Idee,
  Einordnung und die Liste der Verweise (Art, Dienst, Kennung, Stand). Der Block
  `rowboat-konzept` wird nicht benutzt; so braucht es keine Änderung am Rowboat-Fork.
- `prototyp.html`: der fertige Prototyp als eine in sich geschlossene Datei, nur wenn er
  `fertig` ist. Er darf nichts aus dem Netz laden; die Regel von Rowboat verhindert es
  ohnehin. Ist die Datei größer als 5 MB oder lässt sie sich nicht in sich geschlossen
  erzeugen, entfällt sie, und die Seite sagt „Ansehen nur am PC in der Werkstatt“.

Schreiber: ein neuer Arbeiter am PC, in eine Richtung. Er liest die zwei vorhandenen
Warteschlangen mit einem eigenen Lesestand und lässt ihre Zeilen unberührt, damit er dem
abgeschalteten Abgleich nichts wegnimmt. Er schreibt über `workspace:writeFile` an die
Zentrale, nach dem Muster des Rückwegs der Werkbank. Der Markdown-Abgleich in die PC-App bleibt
aus. Der vorhandene Export der Beschreibung (`bubble_rowboat_export`) bleibt, wie er ist; ob er
danach noch gebraucht wird, entscheidet sich nach V2.

Nicht gespiegelt wird eine Idee mit `metadata.spiegeln = false` (Frage 3 in Abschnitt 10).
Wird eine Idee gelöscht, löscht der Schreiber nichts; die Seite bekommt oben den Vermerk
„Idee gelöscht“.

### 6.5 Der Weg eines Marketing-Konzepts

1. Idee mit Einordnung `marketing` im Ideen-Bereich, mit Recherche.
2. In Rowboat schreibt der vorhandene Konzept-Skill das HTML-Konzept nach `knowledge/Konzepte/`
   und nennt die Seite der Idee in `bezuege`, in doppelten eckigen Klammern.
3. Der Schreiber aus 6.4 liest bei seinem Lauf die Konzepte an der Zentrale. Nennt ein Konzept
   die Seite einer Idee, legt er über `idea_verweis` die Karte `konzept` an. Trägt das Konzept
   eine Auftragsnummer in `video.auftrag`, legt er auch die Karte `video` an.
4. Der Auftrag an die Werkbank läuft wie heute über das Bestell-Werkzeug und Sales. Dort ändert
   sich nichts: kein neues Feld, kein Eingriff in den Schutz gegen doppelte Aufträge. Die
   Kette Idee, Konzept, Auftrag ergibt sich aus dem Konzept.

Kampagnenseite und Folien: Der Entwurfsdienst kann heute nur Prototypen. Beide brauchen dort
eine eigene Auftragsart und damit eine Erweiterung jenes Entwurfs. Sie sind hier als Stufe V5
vorgemerkt. Ebenso offen ist, wie ein Prototyp, der aus Rowboat bestellt wird (Stufe 3 des
Entwurfsdienstes), zur Idee findet: Am einfachsten vermerkt jenes Werkzeug seine Kennung im
Konzept, so wie es das Video tut.

### 6.6 Die Werkstatt und ihre Läufe

Der Entwurfsdienst zählt jeden Lauf und hält die Tagesgrenze von zehn. Das gilt nur für Läufe,
die über ihn bestellt werden. Die App, die der Betreiber selbst installiert hat, läuft daran
vorbei: ungezählt, nicht abgeschottet, und ihre Ergebnisse hängen an keiner Idee.

Festlegung: Verknüpft und gezählt wird nur, was über den Entwurfsdienst läuft. Die Werkstatt
ist in Stufe V1 bis V3 das Bestellen über Werkzeuge und das Ansehen der Auslieferung. Die
Oberfläche von Open Design in VibeMind einzubetten, ist Stufe V4 und hängt an einer Messung
(Abschnitt 9). Was aus der eigenen App des Betreibers kommt, wird nicht übernommen (Frage 1 in
Abschnitt 10).

## 7. Stufen

Jede Stufe bekommt einen eigenen Plan und ein eigenes Ausrollen mit Ja des Betreibers.

| Stufe | Inhalt | Braucht vom Betreiber |
| --- | --- | --- |
| V0 | Messen, kein Code: die Punkte aus Abschnitt 9 | nichts |
| V1 | Einordnung von Hand setzen, Werkzeug `idea_verweis`, Karte in der App mit Stand und „Öffnen“, Text auf der Leinwand überall geschützt einsetzen, Anzeige der neuen Arten | Ja zum Ausrollen der App |
| V2 | Kopie an der Zentrale als HTML, in eine Richtung, mit dem fertigen Prototyp daneben | Ja zum Schreiben an der Zentrale |
| V3 | Weg des Marketing-Konzepts: Bezug im Konzept, Karten `konzept` und `video` | Ja zum Ändern des Konzept-Skills an der Zentrale |
| V4 | Oberfläche der Werkstatt in VibeMind, falls V0 zeigt, dass es geht | eigenes Ja |
| V5 | Folien und Kampagnenseite, nach einer Erweiterung des Entwurfsdienstes | eigener Entwurf |

V1 hängt nicht am Entwurfsdienst. V2 zeigt Prototypen erst, wenn dessen Stufe 1 ausgerollt ist.
Keine Stufe braucht eine Erweiterung der Datenbank. Sales und das Bestell-Werkzeug bleiben
unberührt.

## 8. Fehlerfälle

- Ein Dienst antwortet nicht: Karte bleibt, Stand `unbekannt`, kein Fehlerdialog.
- Der PC ist aus: Rowboat zeigt den Stand vom letzten Schreiben, mit Datum. „Öffnen“ in der
  Werkstatt geht nur am PC.
- Die Zentrale ist nicht erreichbar: Der Schreiber rückt seinen Lesestand nicht vor und
  versucht es beim nächsten Lauf wieder.
- Eine Idee wird umbenannt: Ordner bleibt, Titel auf der Seite ändert sich.
- Eine Idee wird gelöscht: Je nach Aufruf verschwinden ihre Karten mit oder bleiben ohne Idee
  stehen. Die Seite in Rowboat bleibt und bekommt den Vermerk.
- Zwei Verweise mit gleicher Art und Kennung: `idea_verweis` frischt auf, statt doppelt anzulegen.
- Der Prototyp ist zu groß oder nicht in sich geschlossen: Datei entfällt, die Seite sagt es.
- Jemand ändert die Seite in Rowboat: Der nächste Lauf überschreibt sie. Der Hinweis oben sagt
  das vorher.
- Ein Konzept nennt eine Idee, die es nicht gibt: kein Verweis, ein Eintrag im Protokoll.
- Zwei schreiben gleichzeitig an `metadata` einer Karte: Zusammenführen statt Ersetzen.

## 9. Ungeprüft, klärt Stufe V0

1. Sind die Auslöser für beide Warteschlangen auf der echten Datenbank eingespielt?
2. Lässt sich ein Prototyp von Open Design als eine in sich geschlossene HTML-Datei erzeugen,
   und wie groß ist ein üblicher?
3. Lässt sich die Oberfläche von Open Design in ein Fenster von VibeMind einbetten, oder
   verbietet sie das?
4. Kann ein Bezug in doppelten eckigen Klammern in Rowboat auf eine `.html`-Datei zeigen?
5. Lässt der Klassifizierer eine von Hand gesetzte Einordnung in Ruhe?
6. Lässt sich der Stand eines Werkbank-Auftrags mit der kurzen Nummer lesend erfragen?

### Ergebnis der Stufe V0 (gemessen am 23.12.2026)

Nur gelesen, nichts geändert.

1. **Ja, eingespielt und aktiv.** `ideas` und `canvas_nodes` tragen beide den Auslöser. In den
   Warteschlangen stehen 203 und 888 Zeilen, davon ist keine offen. **Abweichung vom Entwurf:** Der
   Markdown-Abgleich in die PC-App ist nicht abgeschaltet. Sein Starter setzt den Schalter auf an, und
   der Prozess läuft. Abschnitt 6.4 und Festlegung 9 in Abschnitt 11 gehen vom Gegenteil aus. V1 berührt
   das nicht; vor V2 muss entschieden sein, ob er ausgeht oder ob beide nebeneinander laufen.
2. **Offen.** Geht erst nach einem echten Lauf des Entwurfsdienstes.
3. **Offen.** Geht erst nach einem echten Lauf; die gebaute Umgebung enthält keine Oberfläche.
4. **Ja, laut Quelltext** des laufenden Rowboat-Stands, nicht in der App ausprobiert. Der Bezug braucht
   Ordner und Endung, also `[[Ideen/<Ordner>/index.html]]`: Ohne sie gilt ein Name nur, wenn es ihn
   einmal gibt, und `index.html` gibt es je Idee. Im Ordnernamen sind `[ ] | # ^ / \ :` und `..` nicht
   erlaubt.
5. **Nur, wenn `classified_at` gesetzt ist.** Der Klassifizierer nimmt jede Idee ohne diesen Zeitpunkt
   und überschreibt die Einordnung, egal was in `auto_classified` steht. Das Werkzeug aus 6.2 setzt den
   Zeitpunkt deshalb mit. Dann überschreibt nur noch ein Lauf mit ausdrücklich genannten Kennungen.
   Nebenbefund: Die Prüfregel für die erlaubten Werte von `category` fehlt auf der echten Datenbank. Das
   Werkzeug prüft sie selbst.
6. **Nur in der Datenbank.** Die kurze Nummer ist der Anfang der Auftragskennung, der Stand steht in
   `auftrag.auftraege`. Einen Weg über HTTP, der die kurze Nummer annimmt, habe ich nicht gefunden. V3
   braucht dafür eine lesende Abfrage oder einen kleinen neuen Weg.

## 10. Fragen an den Betreiber (alle drei am 23.12.2026 entschieden)

Seine Antworten, getippt am 23.12.2026: zu 1 „ja“ (die Werkstatt läuft nur über unseren Dienst,
kein Knopf zum Anhängen), zu 2 „ja“ (die vorhandene Einordnung entscheidet, kein eigenes Feld),
zu 3 „ja alles spiegelen“ (jede Idee wird gespiegelt, einzelne lassen sich ausnehmen).

1. **Werkstatt nur über unseren Dienst?** Verknüpft, gezählt und abgeschottet ist nur, was
   über den Entwurfsdienst läuft; deine selbst installierte App bleibt ein getrenntes
   Spielfeld. Empfehlung: ja. Die andere Möglichkeit wäre ein Knopf „Ergebnis anhängen“ für
   Dinge aus deiner App. Das wäre ungezählt und käme aus einer Umgebung ohne Abschottung.
2. **Einordnung statt neuer Art?** Ob eine Idee ein Projekt oder ein Marketing-Konzept ist,
   liest der Plan aus der vorhandenen Einordnung, die du von Hand setzen kannst. Empfehlung:
   ja, weil ein zweites Feld der Einordnung widersprechen könnte.
3. **Alles spiegeln, einzelne ausnehmen?** Jede Idee wird nach Rowboat gespiegelt, außer du
   nimmst sie aus. Ein Kennzeichen für private Ideen gibt es heute nicht, und was in Rowboat
   steht, lesen auch die Hintergrund-Agenten. Empfehlung: ja, mit dem Ausnehmen je Idee, weil
   du alles in Rowboat haben willst. Die vorsichtige Möglichkeit wäre, nur auf dein Ja je Idee
   zu spiegeln.

## 11. Festlegungen der Koordination im Auftrag des Betreibers

Er kann jede davon kippen.

1. Karten tragen nur Verweis und Titel. Stand, Fassung und Datum stehen nur in den Kartendaten.
2. Nur der Ideen-Dienst schreibt Karten; der Stand wird geholt, nicht gemeldet.
3. Die Prototyp-Karte bleibt beim Werkzeug des Entwurfsdienstes.
4. Die Kopie liegt an der Zentrale, ist nur zum Lesen und wird überschrieben.
5. Eigener Datenblock `vibemind-idee` statt einer neuen Art im Konzept-Format von Rowboat.
6. Der Ordnername in Rowboat ändert sich nach dem ersten Schreiben nicht mehr.
7. Gelöschte Ideen: in Rowboat wird nichts gelöscht, nur vermerkt.
8. Der fertige Prototyp steht als eigene Datei neben der Seite, höchstens 5 MB.
9. Der Markdown-Abgleich in die PC-App bleibt aus.
10. Die Kette zum Video läuft über das Konzept. Sales und das Bestell-Werkzeug bleiben, wie
    sie sind.
11. Kampagnenseite und Folien kommen später, nach einer Erweiterung des Entwurfsdienstes.

## 12. Tests

- `idea_verweis`: anlegen, auffrischen statt doppeln, Art `prototyp` und unbekannte Arten
  abgelehnt, Karte trägt keine Adresse, Text ändert sich bei einem Standwechsel nicht,
  `metadata` wird zusammengeführt, ohne Standwechsel kein Schreiben.
- Stand holen: Dienst antwortet, Dienst antwortet nicht (`unbekannt`, altes `stand_am` bleibt),
  Abbildung der Wörter je Dienst.
- Einordnung: von Hand gesetzt stellt `auto_classified` auf falsch; `marketing` bietet
  Befördern nicht an; leer verhält sich wie heute.
- Seite für Rowboat: Text mit HTML-Zeichen kommt geschützt an; Datenblock ist lesbar; gleiche
  Eingabe ergibt Byte für Byte dieselbe Seite; ausgenommene Idee wird nicht geschrieben;
  Prototyp über 5 MB entfällt mit Hinweis; keine Adresse und kein Schlüssel in der Ausgabe.
- Schreiber: Lesestand rückt erst nach dem Schreiben vor; Zeilen der Warteschlangen bleiben
  unberührt; gelöschte Idee löscht nichts; Konzept mit Bezug ergibt Karte `konzept`, mit
  Auftragsnummer auch `video`; Konzept ohne Bezug ergibt nichts.
- App: Karte der Art `dokument` zeigt Stand und Knopf; Text von Notizen, Links, Bildern und
  unbekannten Arten wird nicht als HTML ausgeführt.

## 13. Dem Bauenden überlassen

Namen der Dateien und Funktionen, Aussehen der Seite und der Karte, der Takt des Schreibers,
wie der Lesestand geführt wird, die Tabellen der Stand-Wörter, Wortlaut der Hinweise, wie
„Öffnen“ je Dienst zur Ansicht kommt, wie der Schreiber die Konzepte an der Zentrale findet.
