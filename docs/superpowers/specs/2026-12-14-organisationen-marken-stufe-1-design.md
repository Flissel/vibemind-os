# Organisationen und Marken, Stufe 1: jede Marke eine Organisation, darüber VibeMind

Stand 2026-12-14. Entwurf, noch nicht freigegeben. Gebaut ist nichts.

## Wozu

VibeMind soll ein Werkzeug werden, in dem mehrere Organisationen zusammenarbeiten. Jede Firma hat
ihre eigene Marke, ihre eigenen Leute und ihre eigenen Daten. Später sollen Firmen in einzelnen
Bereichen zusammenarbeiten können, zum Beispiel „Firma A und Firma B machen gemeinsam Marketing".

Heute kennt VibeMind genau eine Organisation. Die Marken leben nur in Marketing (Tabelle
`marketing.mandanten`), ohne Bezug zu Organisation, Mitgliedern oder Bereichen. Deshalb weiß zum
Beispiel ein Konzept aus Rowboat nicht, für welche Marke es gedacht ist, und der Weg in die
Werkbank nimmt immer die Marke, die am Laden fest eingestellt ist.

Stufe 1 legt das Fundament: Marke und Organisation werden dasselbe, und der Betreiber kann oben in
der App zwischen den Marken springen.

## Die Stufen im Überblick

1. **Dieser Entwurf.** Jede Marke ist eine Organisation, darüber steht genau eine übergeordnete
   Organisation (VibeMind). Umschalter auf der Hauptseite, Marken anlegen auf der Hauptseite,
   Custom Spaces gehören einer Organisation, Rowboat-Konzepte und Video-Aufträge tragen die Marke
   verbindlich mit.
2. **Partnerschaften** (eigener Entwurf): Eine Organisation gibt einer anderen einen Bereich frei,
   mit der Stufe ansehen, mitbauen oder gemeinsam. Dazu die Rowboat-Zentrale als gemeinsamer Ort.
3. **Gesamtsicht für VibeMind** (eigener Entwurf): Zahlen zum Wachstum des Wissensgraphen je
   Organisation, keine Inhalte.

## Entscheidungen des Betreibers (14.12.)

- VibeMind wird ein kollaboratives Werkzeug, in dem verschiedene Organisationen zusammenarbeiten.
- Wer was sieht, legt **der Zugangsdienst** fest (Weg A, siehe „Ansätze").
- **Jede Marke ist eine eigene Organisation.** Zusammengeführt wird später (Stufe 2).
- Es gibt **genau eine übergeordnete Organisation: VibeMind.** Andere Firmen können keine
  übergeordnete Organisation sein.
- Wer Mitglied der übergeordneten Organisation ist, **arbeitet in jeder Marken-Organisation voll
  mit**, ohne dort einzeln Mitglied zu sein.
- **Custom Spaces** gehören in die Organisationen.
- Marke und Organisation stehen im Zusammenhang. Organisationen anlegen und zwischen ihnen
  wechseln gehört **auf die Hauptseite** der App.
- Konzepte in Rowboat sind **gemeinsame Vorlagen** je Space, damit sie immer gleich ausgefüllt
  werden. Unterscheiden muss sich, für wen die Daten gelten und wer sie sieht.
- **Alle Bereiche hängen an der Marke**, nicht nur die Marketing-Strecke: auch Ideas, Project,
  Gehirn und Chat, Lernen, Sales-Oberfläche, Abrechnung, Portfolio, Events und die übrigen Spaces
  trennen ihre Daten je Organisation.

## Ziele

- Jede Marke ist eine Organisation im Zugangsdienst, mit eigenen Mitgliedern, Schlüsseln und
  Bereichen.
- Die übergeordnete Organisation VibeMind sieht alle Marken-Organisationen und arbeitet in ihnen mit.
- Oben in der App wählt man die aktive Marke. Alles, was die App danach zeigt, gilt für diese
  Marke. Nach der letzten Welle (siehe „Wellen") gilt das für jeden Bereich.
- Der Wechsel geht ohne Neustart der App.
- Mitglieder der übergeordneten Organisation legen neue Marken direkt auf der Hauptseite an.
- Ein Custom Space gehört der Marke, in der er übernommen wurde, und erscheint nur dort.
- Ein Videokonzept aus Rowboat nennt seine Marke verbindlich, und der Auftrag landet bei genau
  dieser Marke.

## Nicht-Ziele

- Keine Zusammenarbeit zwischen Marken-Organisationen (Stufe 2).
- Keine Zahlen über alle Organisationen (Stufe 3).
- Keine zweite übergeordnete Organisation und keine tiefere Verschachtelung.
- Kein Umstellen eines Dienstes auf `scharf`. Das bleibt je Dienst ein eigener Schritt (siehe
  „Grenzen").
- Keine Grenze für Custom Spaces je Organisation. Die Grenze von drei gleichzeitig laufenden gilt
  weiter für ganz VibeMind, weil ein Rechner sie trägt.
- Der Sales-Agent und sein Ratenlimit sind nicht Teil dieses Entwurfs.

## Anti-Ziele (wäre ein Fehlschlag, auch wenn es technisch läuft)

- Ein Mitglied nur einer Marke sieht Daten, Konzepte oder Custom Spaces einer anderen Marke.
- Ein Konzept für Marke A wird als Video für Marke B gebaut.
- Der Wechsel der Marke lässt Teile der App auf der alten Marke stehen, ohne dass man es merkt.
- Bestehende Daten (Marken, Markenhandbücher, Aufträge, der laufende Custom Space) gehen verloren
  oder hängen danach an keiner Organisation.

## Ansätze

**A, im Zugangsdienst (gewählt).** Organisationen, ihre Rangordnung und die Bereiche liegen an einer
Stelle, dem Zugangsdienst. Jeder Dienst fragt wie heute über den Einlass nach und erfährt dabei,
für welche Organisation eine Anfrage gilt. Passt zu dem, was schon läuft (Anmeldung, Verwaltung,
Einlass), und wird an einer Stelle gepflegt.

**B, in jedem Space selbst.** Marketing behält seine Marken-Tabelle und baut eigene Freigaben,
Sales und Rowboat ebenso. Für Marketing allein schneller, aber dreimal dasselbe Modell, das
auseinanderläuft. Verworfen.

**C, in der Datenbank selbst.** Jede Tabelle bekommt eine Organisation, und die Datenbank sperrt
fremde Zeilen. Trennt am sichersten, verlangt aber einen Umbau jedes Schemas und der Dienste, die
heute mit vollen Rechten zugreifen. Für Stufe 1 zu viel. Kann später für einzelne Schemas
dazukommen, ohne A zu ersetzen.

## Wie es heute ist (Bestand, gelesen am 14.12.)

- **Zugangsdienst** (`spaces/zugang`, Schema `zugang`): Organisation, Mitglied, Schlüssel, Regel je
  Ebene (Organisation, Mitglied, Schlüssel), Einladung. Ein Konto kann schon heute Mitglied mehrerer
  Organisationen sein (`/v1/organisationen` listet sie). Betreiber stehen in `ZUGANG_BETREIBER`;
  nur sie legen Organisationen an (`POST /v1/betrieb/organisationen`). Es gibt genau eine
  Organisation, `vibemind`, mit allen Bereichen der App.
- **Einlass** (`spaces/zugang/einlass.py`): Ein Dienst läuft für genau eine Organisation
  (`VIBEMIND_ZUGANG_ORGANISATION`) und nimmt nur Anfragen an, deren Auskunft diese Organisation
  nennt. Stufen `aus`, `melden`, `scharf` je Dienst.
- **App**: Anmeldung ist an. Die Organisation wird bei der Anmeldung gewählt. „Organisation
  wechseln…" vergisst die Wahl und startet die App neu. Bereiche blenden Reiter aus
  (`zugang-bereiche.js`). Der Reiter „Verwaltung" zeigt die Seite des Zugangsdienstes.
- **Marketing**: Marken in `marketing.mandanten` (Kennung, Name, aktiv, Einrichtung). Die Kennungen
  haben schon die Form eines Kurznamens. Die Oberfläche hat einen eigenen Firmen-Umschalter (Cookie)
  und reicht `mandant` an alle Lesewege. Marketing hängt auf `melden` am Einlass.
- **Rowboat**: Der Datenblock eines Konzepts kennt das Feld `firma`, aber nur als Prüfung (passt sie
  nicht, lehnt Sales ab); der Skill `konzept` schreibt es nicht. Markenhandbücher liegen als Ordner
  je Firma im Wissensordner.
- **Rowboat-Aufträge** (Mini-PC): genau ein Werkzeug, gebunden an genau einen Laden von Sales.
- **Sales**: Die Marke eines Video-Auftrags kommt aus `MARKETING_MANDANT` des Ladens.
- **Custom Spaces**: Einträge in `custom-spaces.json` (Kennung, Titel, Port, Zustand, Vertrag) ohne
  Besitzer. Die Kennung des Space ist zugleich sein Bereich im Zugangsdienst.

## Wellen

Stufe 1 wird in vier Wellen gebaut und ausgerollt. Jede Welle bekommt einen eigenen Plan, jede
wird einzeln mit dem Betreiber ausgerollt. Reihenfolge vom Betreiber bestätigt (14.12.).

| Welle | Inhalt | Warum hier |
|---|---|---|
| 0 Fundament | Zugangsdienst (Abschnitte 1, 2, 6), Einlass (3), App-Umschalter und „Neue Marke" (5), Bestand übernehmen (10) | Ohne sie geht keine andere Welle |
| 1 Bereiche mit Firmenbezug | Marketing samt Video Studio (4), Custom Spaces (7), Rowboat-Konzepte und Video-Aufträge mit Sales (8), Abrechnung, Portfolio, Event-Management, Auftragsbuch (9) | Ein Firmenbegriff ist schon da und wird nur auf die Organisation abgebildet; danach ist der Umschalter brauchbar |
| 2 Gemeinsame Tabellen | Ideas, Project, SWE Design, Blue Rose, Agent Farm, Lernen | Tabellen in `public` ohne Firma, verdrahtet über Abgleich-Trigger; eigener Entwurfsnachtrag |
| 3 Wissensgraphen | Gehirn und Chat (Qdrant, Neo4j), MiroFish, Rowboat-Wissensordner | Am teuersten und mit dem größten Risiko; Wachstumszahlen je Organisation (Stufe 3) hängen daran; eigener Entwurfsnachtrag |

Welle 2 und 3 bekommen vor ihrem Plan je einen kurzen Nachtrag zu diesem Entwurf, weil dort die
Datenablage erst genauer gelesen werden muss (Lernen ist noch gar nicht erhoben). Die Regeln in
Abschnitt 0 gelten für alle Wellen.

## Entwurf

### 0. Regeln für jeden Bereich

- Ein Bereich nimmt die Organisation nur aus dem Ergebnis des Einlasses, nie aus Adresse, Cookie,
  Formular oder dem Text einer Anfrage.
- Jeder gespeicherte Datensatz eines Bereichs trägt die Organisation (Kurzname). Ein vorhandener
  Firmenbegriff (`org`, `mandant`, `laden`, `firma`) wird darauf abgebildet, nicht doppelt geführt.
- Lesen filtert immer auf die aktive Organisation. Ein Datensatz einer anderen Organisation ist für
  die Anfrage nicht vorhanden (404, nicht 403).
- Alle heutigen Daten gehören der Marke `vibemind`.
- *Meine Festlegung:* Der Desktop Space hängt nicht an der Marke. Er steuert den Bildschirm des
  Geräts und hat keine eigenen Daten.
- Ein Bereich, der den Kopf noch nicht versteht, steht nicht auf der Liste der App (Abschnitt 3)
  und zeigt bis zu seiner Welle für jede Marke die Daten von `vibemind`. Der Umschalter sagt bei
  solchen Bereichen „gilt noch für alle Marken".

### 1. Datenmodell im Zugangsdienst

Neue Migration im Schema `zugang`:

- `organisation.art` mit den Werten `ueber` und `marke`, Vorgabe `marke`. Höchstens eine Zeile
  mit `ueber` (eindeutiger Teilindex).
- `organisation.ueber_mitarbeit boolean NOT NULL DEFAULT true`. Nur bei `marke` von Bedeutung:
  ob die übergeordnete Organisation hier mitarbeitet. *Mein Vorschlag:* je Marken-Organisation
  abschaltbar, damit eine fremde Firma später sagen kann „VibeMind sieht bei uns nur Zahlen"
  (Stufe 3). Für alle heutigen Marken an.
- Der Kurzname einer Marken-Organisation ist zugleich die Kennung ihrer Marke in Marketing
  (`marketing.mandanten.id`). Keine Fremdschlüssel über Schemas hinweg; die Gleichheit der Namen ist
  die Verbindung. Ein Kurzname kann nach dem Anlegen nicht mehr geändert werden.
- *Meine Festlegung:* Die beiden Schemas erlauben verschiedene Zeichen (Zugang `^[a-z][a-z0-9-]{1,62}$`,
  Marketing `^[a-z][a-z0-9_]{1,30}$`). Der Kurzname einer Marke muss in beide passen und darf deshalb
  weder `-` noch `_` enthalten: `^[a-z][a-z0-9]{1,30}$`. Die heutigen Kennungen erfüllen das alle
  (am 14.12. gelesen, auch `vibemind` steht in `marketing.mandanten`). Keine Umrechnung, keine
  Umbenennung. Die übergeordnete Organisation ist keine Marke und darf `-` tragen.

### 2. Auskunft: wer darf in welche Organisation

`GET /v1/zugang?organization=<kurzname>` bleibt die Nahtstelle. Neu:

- Ist das Konto (oder der Schlüssel) direkt Mitglied dieser Organisation: wie heute.
- Sonst, wenn das Konto Mitglied der übergeordneten Organisation ist, die angefragte Organisation
  eine Marke ist und `ueber_mitarbeit` an ist: Zugang mit den Bereichen der Marken-Organisation,
  eingeschränkt durch die Regeln des Kontos in der übergeordneten Organisation (Mitglied, Schlüssel).
  Eine Sperre dort gilt auch hier. Die Antwort sagt das mit `subject.via = "ueber"`.
- Schlüssel der übergeordneten Organisation gelten ebenso. So braucht das Gehirn nicht je Marke
  einen eigenen Schlüssel.
- Die Antwort nennt zusätzlich `organization.art` und, bei einer Marke, `organization.ueber`
  (Kurzname der übergeordneten Organisation).
- `GET /v1/organisationen` listet die direkten Mitgliedschaften und, für Mitglieder der
  übergeordneten Organisation, alle Marken mit `ueber_mitarbeit`. Jede Zeile trägt `art` und `via`.

### 3. Einlass: ein Dienst für alle Marken

Heute läuft ein Dienst für genau eine Organisation. *Meine Festlegung:* Die Einstellung bleibt, wie
sie ist (`VIBEMIND_ZUGANG_ORGANISATION=vibemind`, die Heim-Marke des Dienstes). Neu nimmt der
Einlass auch Anfragen für jede andere Marke unter derselben übergeordneten Organisation an:

- Die App schickt die aktive Marke in einem Kopf `X-VibeMind-Organisation: <kurzname>` mit. Der
  Einlass fragt die Auskunft für genau diese Organisation und nimmt die Anfrage an, wenn sie die
  eingestellte Organisation ist oder eine Marke mit derselben übergeordneten Organisation
  (`organization.ueber`). Die übergeordnete Organisation steht als eigene Einstellung
  `VIBEMIND_ZUGANG_UEBER` am Dienst (Nachtrag 14.12. beim Plan: einfacher und prüfbarer als sie aus
  der Auskunft zu lernen). Fehlt sie, nimmt der Einlass wie heute nur die eigene Organisation an.
- Ohne Kopf gilt die eingestellte Organisation, genau wie heute. So bleiben alle bestehenden
  Schlüssel (Gehirn, Rowboat-Aufträge, Coding) gültig, und kein Dienst muss umgestellt werden.
- Das Ergebnis des Einlasses gibt dem Dienst die Organisation weiter (Kurzname). Ein Dienst, der
  Marken kennt, nimmt sie als Marke und keinen Wert aus Adresse, Cookie oder Formular.
- Die App schickt den Kopf nur an Dienste, die Marken kennen (Liste in der App). Das neue
  Einlass-Modul muss bei diesen Diensten laufen, bevor die App den Kopf schickt (Reihenfolge beim
  Ausrollen). Sonst würde ein Dienst mit altem Einlass eine fremde Marke ablehnen.

### 4. Marketing folgt der aktiven Marke

- Kommt eine Anfrage mit einer Organisation aus dem Einlass, gilt deren Kurzname als Firma. Der
  eigene Firmen-Umschalter in der Marketing-Oberfläche verschwindet in der App. Außerhalb der App
  (direkt im Browser) bleibt er, solange Marketing nicht auf `scharf` steht.
- Eine Marke ohne Zeile in `marketing.mandanten` zeigt die bestehende Einrichtung „Neue Marke" mit
  dieser Kennung vorbelegt. `marketing.pult_mandant_einrichten` bildet die Kennung heute selbst aus
  dem Namen; es bekommt eine Form, die eine vorgegebene Kennung annimmt (neue Migration).
- Ein Mitglied nur einer Marke bekommt nie die Liste aller Marken (Lesewege `mandanten_liste`
  und Ähnliche filtern auf die Organisationen der Auskunft).

### 5. App: Umschalter und Marken anlegen auf der Hauptseite

```
┌──────────────────────────────────────────────────────────────────────┐
│ VibeMind   Ideas · Project · Rowboat · Marketing · …    [ VibeMind ▾ ] │
└──────────────────────────────────────────────────────────────────────┘
                                                        ┌──────────────┐
                                                        │ ● VibeMind   │
                                                        │   Marke B    │
                                                        │   Marke C    │
                                                        │ ──────────── │
                                                        │ + Neue Marke │
                                                        └──────────────┘
```

- Rechts oben auf der Hauptseite (dort, wo heute der Name des Space steht) sitzt der Umschalter
  der Marke. Er listet `/v1/organisationen`. Wer nur eine Organisation hat, sieht ihren Namen ohne
  Auswahl.
- Ein Wechsel startet die App nicht neu. Die App fragt die Auskunft für die neue Organisation,
  blendet Reiter nach den neuen Bereichen ein und aus, lädt jede offene Seite eines Space neu, die
  die Organisation mitschickt (Marketing, Custom Spaces, Rowboat), und merkt sich die Wahl für den
  nächsten Start.
- Während des Wechsels zeigt der Umschalter „Wechsle…". Scheitert die Auskunft, bleibt die alte
  Marke aktiv, und der Umschalter sagt es.
- „+ Neue Marke" sehen nur Admins der übergeordneten Organisation und Betreiber. Ein kleines Fenster
  fragt Name und Kurzname (aus dem Namen vorgeschlagen), legt die Marken-Organisation im
  Zugangsdienst an (neuer Weg, siehe 6) und wechselt dann dorthin. Marketing zeigt danach die
  Einrichtung der neuen Marke.
- Der Reiter „Verwaltung" bleibt für Mitglieder, Schlüssel und Bereiche und zeigt die aktive
  Organisation. Die Liste der Organisationen links in der Verwaltung bleibt für Betreiber.

### 6. Neue Wege im Zugangsdienst

- `POST /v1/ueber/marken` (Admin der übergeordneten Organisation oder Betreiber): legt eine
  Marken-Organisation an. Ihre Bereiche sind am Anfang die der übergeordneten Organisation.
- `PATCH /v1/verwaltung/{org}` mit `ueber_mitarbeit` (Admin der Marke oder Betreiber).
- Die übergeordnete Organisation legt der Betreiber einmal beim Ausrollen an (`einrichten`).

### 7. Custom Spaces gehören einer Marke

- Ein Eintrag in `custom-spaces.json` bekommt `org` (Kurzname). Beim Übernehmen setzt der
  Coding-Dienst die aktive Marke der Anfrage aus dem Einlass ein.
- Die App zeigt einen Custom Space nur, wenn sein `org` die aktive Marke ist und seine Kennung zu
  den Bereichen gehört. Ein Eintrag ohne `org` gilt als Space der Marke VibeMind (Bestand).
- Das Gehirn bekommt `org` mit, damit es einen Custom Space nur für Anfragen dieser Marke anspricht.
- Beim Übernehmen nimmt der Zugangsdienst die Kennung des neuen Space in die Bereiche dieser
  Marke auf, beim Entfernen nimmt er sie wieder heraus. Dafür gibt es den Weg
  `POST`/`DELETE /v1/verwaltung/{org}/bereiche/{kennung}`, den Admins der Marke, Betreiber und
  Schlüssel der Marke `vibemind` mit dem Recht „Custom Spaces" rufen dürfen (*meine Festlegung*:
  das ist der Schlüssel des Coding-Dienstes).
- *Meine Festlegung:* Bereichslisten auf Ebene Mitglied oder Schlüssel in der übergeordneten
  Organisation schränken nur die eingebauten Bereiche ein. Die Kennung eines Custom Space regelt
  allein die Marke, der er gehört. Sonst wäre ein neuer Space für den Betreiber unsichtbar, sobald
  er in der übergeordneten Organisation eine eigene Liste hat.
- Die Grenze von drei laufenden Custom Spaces bleibt für ganz VibeMind.

### 8. Rowboat-Konzepte und Video-Aufträge tragen die Marke

- Für Videokonzepte wird `firma` im Datenblock Pflicht. Es enthält den Kurznamen der Marke.
- Der Skill `konzept` schreibt `firma` aus der aktiven Marke, die die App an das eingebettete
  Rowboat weitergibt. Weiß Rowboat keine aktive Marke, fragt der Skill nach und schlägt die Marken
  vor, die Rowboat kennt.
- Die gemeinsamen Vorlagen für Konzepte bleiben für alle Marken gleich. Nur `firma` unterscheidet sie.
- Rowboat-Aufträge liest `firma` aus dem Konzept und gibt es an Sales weiter. Ein Konzept ohne
  `firma` lehnt das Werkzeug mit einem klaren Satz ab und legt nichts an.
- Sales nimmt die Marke aus dem Auftrag, wenn der Laden für sie freigegeben ist (Liste je Laden),
  sonst lehnt Sales mit einem klaren Satz ab. Ohne Liste gilt wie heute nur `MARKETING_MANDANT`.
- *Meine Festlegung:* In Stufe 1 reicht diese Liste. Ob `firma` zur Organisation dessen passt, der
  das Konzept geschrieben hat, prüft niemand, denn Rowboat läuft je Rechner für eine Person, und
  `firma` kommt aus der aktiven Marke der App. Diese Prüfung kommt mit der Rowboat-Zentrale
  (Stufe 2), wenn mehrere Organisationen in denselben Wissensordner schreiben.
- Markenhandbücher in Rowboat: Der Ordner einer Firma wird über den Namen der Organisation gefunden.
  Groß- und Kleinschreibung zählt dabei nicht.

#### Nachtrag 16.12.: die aktive Marke gilt (ersetzt die ersten vier Punkte oben)

Beim Planen von Welle 1c hat der Betreiber zwei Dinge anders entschieden, und der Bestand hat sich
seit dem 14.12. an einer Stelle geändert.

**Entscheidungen des Betreibers (16.12.)**

- **Die aktive Marke gilt.** Beim Übergeben eines Konzepts zählt die Marke, die in der App gerade
  aktiv ist. Nennt das Konzept eine andere Marke, wird nicht abgelehnt: Das Video geht an die aktive
  Marke, und Rowboat sagt das in einem Satz.
- **Jede Marke bekommt ein eigenes Video-Setup** (Rahmen, Figur, Folien, Stimme, wiederverwendbare
  Avatare zum Auswählen). Das ist ein eigenes Vorhaben nach Welle 1c, kein Teil von Stufe 1.
- **Bis dahin nutzen alle Marken die heutige Figur** und den heutigen Rahmen. Farben, Schriften, Logo,
  Ton und Fakten kommen schon heute aus den Unterlagen der Marke.

**Was sich am Bestand geändert hat:** Seit dem Selbstlauf der Werkbank (10.12.) legt Sales den Auftrag
sofort an. Kein Mensch bestätigt ihn mehr in Sales. Die Marke muss deshalb auf einem Weg ankommen, den
das Sprachmodell nicht beeinflussen kann.

**Ansätze für den Weg der Marke von der App bis zum Auftrag**

- **A: Der Skill schreibt `firma` ins Konzept** (so stand es oben). Kleinster Umbau. Aber das Modell
  tippt die Marke ab, die Datei lässt sich von Hand ändern, und es zählt die Marke vom Schreiben, nicht
  die vom Übergeben. Das widerspricht „die aktive Marke gilt“ und ist ohne Ja in Sales zu unsicher.
- **B: Die Marke reist am Aufruf mit** (gewählt). Die App schickt bei jeder Anfrage an den
  Rowboat-Server den Kopf `X-VibeMind-Organisation`. Der Server legt die Marke an den Lauf. Ruft der
  Agent das Übergabe-Werkzeug, setzt der Rowboat-Kern das Argument `marke` selbst und verwirft, was das
  Modell dort eingetragen hat. Etwa sechs Dateien im Kern, nach dem vorhandenen Muster für
  Kanal-Läufe.
- **C: Der Dienst Rowboat-Aufträge fragt die aktive Marke selbst ab.** Verworfen: Der Dienst läuft
  zentral und weiß nicht, welche App und welcher Mensch den Lauf gestartet hat.

**Was damit gilt**

- `firma` im Datenblock bleibt freiwillig. Der Skill schreibt sie nicht, und alte Konzepte brauchen
  keine Umstellung. Die Konzeptdatei wird beim Übergeben nicht verändert.
- Reihenfolge beim Übergeben: aktive Marke aus der App, sonst `firma` aus dem Konzept, sonst die
  Marke des Ladens (`MARKETING_MANDANT`).
- Sales nimmt eine Marke nur an, wenn der Laden für sie freigegeben ist (Liste je Laden). Sonst
  lehnt Sales mit einem klaren Satz ab und legt nichts an. Ohne Liste gilt wie heute nur
  `MARKETING_MANDANT`.
- Die Antwort des Werkzeugs nennt immer die Marke, an die das Video geht.
- Das Anti-Ziel „Ein Konzept für Marke A wird als Video für Marke B gebaut“ heißt jetzt genauer:
  Ein Video landet nie bei einer Marke, die der Betreiber beim Übergeben nicht sehen konnte.
- *Meine Festlegung:* Ohne aktive Marke (Rowboat im Embed-Modus, Hintergrund-Lauf, ältere App)
  bleibt alles wie heute. Abgelehnt wird deswegen nichts.

Plan: `docs/superpowers/plans/2026-12-16-orga-marken-welle-1c.md`.

### 9. Weitere Bereiche mit Firmenbezug (Welle 1)

Gelesen am 14.12., die Einzelheiten klärt der Plan der Welle:

- **Abrechnung** hat `org` in allen Tabellen und hängt am Einlass. Die Organisation kommt künftig
  aus dem Einlass statt aus der Einstellung.
- **Portfolio** hat eine eigene Tabelle `portfolio.organisation` und hängt am Einlass. Ihre
  Kennungen werden auf die Kurznamen des Zugangsdienstes abgebildet; die eigene Tabelle bleibt
  für die Daten der Organisation im Portfolio, nicht für Rechte.
- **Event-Management** führt `event.firma` mit `firma_id` in fast allen Tabellen und hängt noch
  nicht am Einlass. Eine Firma dort ist ein Geschäftspartner einer Messe, nicht die eigene
  Organisation; die eigene Organisation kommt als neue Spalte dazu.
- **Auftragsbuch** kennt `mandant` und `laden`. `mandant` wird der Kurzname der Organisation.
- **Sales** trennt je Laden mit eigenem Schema. Jeder Laden gehört genau einer Organisation
  (Liste in Sales), die Sales-Oberfläche zeigt nur Läden der aktiven Marke.

### 10. Bestand übernehmen

- Die heutige Organisation `vibemind` bleibt, was sie ist, und wird die Marken-Organisation
  VibeMind. Mitglieder, Schlüssel, Regeln und Bereiche bleiben unverändert, ebenso die
  Einstellungen der Dienste, die sie nennen.
- Neu entsteht die übergeordnete Organisation. *Meine Festlegung:* Kurzname `vibemind-plattform`,
  Anzeigename „VibeMind (Plattform)", weil `vibemind` schon die Marke ist. Der Betreiber wird ihr
  Admin.
- Für jede weitere Zeile in `marketing.mandanten` entsteht eine Marken-Organisation mit derselben
  Kennung und demselben Namen. Ohne Mitglieder; der Betreiber arbeitet über die übergeordnete
  Organisation darin.
- Der laufende Custom Space bekommt `org = vibemind`.
- Die Dienste bleiben auf `vibemind` eingestellt (siehe 3). Sie bekommen nur das neue
  Einlass-Modul.

## Grenzen und Risiken

- **Echte Trennung erst mit `scharf`.** Auf `melden` gilt der bisherige Weg weiter. Wer die
  Adresse eines Dienstes kennt, kommt also an allen Marken vorbei. Solange nur der Betreiber
  arbeitet, ist das so gewollt. Bevor ein Mitglied nur einer fremden Marke dazukommt, muss jeder
  Dienst, den es erreicht, auf `scharf` stehen. Das ist eine eigene Entscheidung des Betreibers.
- **Wissensordner von Rowboat** liegen als Dateien auf einem Rechner. Stufe 1 trennt dort nur über
  `firma` und den Firmenordner, nicht über Rechte. Echte Trennung kommt mit der Rowboat-Zentrale
  (Stufe 2).
- **Wechsel ohne Neustart** berührt jede Seite eines Space, die eine Organisation trägt. Was dabei
  vergessen wird, zeigt die alte Marke weiter (Anti-Ziel). Der Bau braucht einen Beweis in der
  echten App, dass nach dem Wechsel keine Seite die alte Marke zeigt.
- **Kurzname gleich Marke**: Eine Marke in Marketing ohne passende Organisation oder umgekehrt
  ist ein Fehler, den eine Prüfung beim Start meldet.

## Ausrollen

Jeder Schritt mit eigenem Ja des Betreibers: Migration zuerst auf der echten Datenbank mit
Prüfung in einer Transaktion und ROLLBACK proben, dann einspielen; Zugangsdienst neu; übergeordnete
Organisation und Marken anlegen; Marketing, Coding-Dienst, Rowboat-Aufträge und Sales einzeln mit
dem neuen Einlass und ihren Marken-Änderungen; erst dann die App, die den Kopf schickt. Eine Liste mit Rückweg je Schritt entsteht mit dem Plan.

## Dem Bau überlassen

- Name und genaue Form des neuen Kopfes, solange er nur von der App gesetzt und vom Einlass gelesen
  wird.
- Wie die App die aktive Marke an das eingebettete Rowboat weitergibt.
- Wie Sales die Liste der Marken je Laden speichert.
- Aufteilung innerhalb einer Welle in mehrere Pläne, wenn eine Welle zu groß für einen wird.
