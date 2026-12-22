# Vorbilder-Suche: zweimal am Tag viel gesehene Kurzvideos zur Marke finden (Entwurf, 22.12.2026)

Stand: Der Betreiber hat dem Entwurf am 22.12. mit allen acht Empfehlungen zugestimmt. Stufe 0 ist gelaufen (Abschnitt
„Ergebnis der Probe“). Danach hat er den Bau von Stufe 1 am PC samt den fünf Änderungen aus der Probe freigegeben.

Wortwahl: Ein **Fund** ist ein fremdes Kurzvideo, das die Suche gefunden hat. Ein **Vorbild** ist ein Fund, den der
Betreiber ausgewählt hat. Die **Zentrale** ist Rowboat auf dem Mini-PC.

## Absicht

Gute Reels entstehen leichter, wenn man sieht, was in einem Thema gerade viel gesehen wird. Heute sucht das niemand. Der
Betreiber soll zweimal am Tag ohne eigenes Zutun eine kurze, ehrliche Liste bekommen: Diese Kurzvideos laufen gerade zu
den Themen deiner Marke, so viele Aufrufe haben sie, deshalb könnten sie als Vorbild taugen. Er wählt aus. Erst aus
seiner Auswahl wird Arbeit.

Hier endet diese Aufgabe. Das Herunterladen, das Vermessen und die Bauanleitung gehören zur Video-Regie.

## Was feststeht

Vom Betreiber:
1. Gesucht wird im Sinne der aktiven Marke. Die Themen hängen an der Marke und kommen aus der Markenverwaltung.
2. YouTube Shorts zuerst.
3. Zweimal am Tag.
4. Jedes Herunterladen eines Videos braucht sein Ja je Video. Kopien werden nach der Auswertung gelöscht.
5. Nur das Claude-Abo, kein abgerechneter Modellschlüssel, keine Modelle auf dem Mini-PC.

Festlegung der Koordination in seinem Auftrag, nicht sein eigenes Wort (er kann sie umwerfen):
- Die Datenquelle ist die Fundliste aus der YouTube-Suche. Jeder gute Fund wird ein Eintrag. Mit seiner Auswahl wird
  daraus ein Auftrag. Das Vermessen eines Vorbilds erzeugt die Bauanleitung.

Alles Übrige in diesem Dokument ist Vorschlag.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:
- Je Marke eine Seite in der Zentrale mit höchstens 20 Funden, neueste zuerst. Zu jedem Fund: ansehen, Zahlen,
  ein Satz Begründung.
- Auswahl in einem Satz im Chat („Nimm Nummer 12 als Vorbild“).
- Eine leere Liste sagt, warum sie leer ist.

Nicht-Ziele: andere Plattformen als YouTube; Herunterladen; Vermessen; Konzepte schreiben; Meldung aufs Handy bei neuen
Funden; Auswahl per Knopf (wäre ein Umbau am Rowboat-Kern).

Anti-Ziele (dann wäre es gescheitert, auch wenn es technisch läuft):
- Zahlen, die nicht von YouTube stammen, oder Funde, die es nicht gibt.
- Eine lange Liste, die niemand durchsieht.
- Ein Lauf, der still nichts tut.
- Dass aus einem Fund ohne sein Ja etwas heruntergeladen, bezahlt oder gebaut wird.

## Stand heute (gelesen und gemessen am 22.12.)

- In der Zentrale gibt es genau eine Hintergrund-Aufgabe, sie ist abgeschaltet. Eine Aufgabe ist ein Ordner
  `bg-tasks/<name>/` mit `task.yaml`.
- Zeitplan: `cronExpr` hat zwei Minuten Nachsicht, danach fällt der Lauf aus. Ein Zeitfenster (`windows`) holt innerhalb
  des Fensters nach. Endet ein Lauf mit einer Ausnahme, versucht Rowboat es alle fünf Minuten neu. Endet er sauber mit
  dem Satz „Failed …“, gilt er als erledigt. Die Container-Uhr läuft in UTC.
- Ein Hintergrund-Agent darf nur unter `knowledge/` und in seiner eigenen `index.md`/`index.html` schreiben. Er kann
  MCP-Werkzeuge rufen; jeder Aufruf wird vorher von einem Prüfmodell erlaubt oder abgelehnt.
- **Ein Hintergrund-Lauf kennt keine aktive Marke.** Die App schickt die Marke nur mit einzelnen Anfragen mit.
- Markenprofile liegen als `knowledge/companys/<Firmenordner>/Marke.md` in der Zentrale. **Einen Abschnitt „Themen“
  gibt es nicht.** Das Lesen des Profils nimmt fremde Abschnitte an, und `text()` in
  `spaces/marketing/claw/markenprofil.py` schreibt sie wieder mit. Der Marken-Chat lehnt sie ab
  (`abschnitte_pruefen` in `marken_prompt.py`).
- Tageskontingent der Zentrale: 300 Buchungen (`config/agent_budget.yaml` im äußeren Repository). Höchster Tag im Dezember bisher: 86. Jede
  Modellrunde und jede Rechteprüfung zählt einzeln.
- Der Wissens-Spiegel gleicht `knowledge/` alle fünf Minuten mit dem PC ab. Neue Ordner gehören dem Mini-PC; Löschen dort
  wirkt auch am PC.
- Notizen (`.md`) in `knowledge/` werden von Rowboat versioniert, alte Fassungen bleiben also liegen. Pfade in
  `.gitignore` sind davon ausgenommen.
- Notizen können YouTube-Videos als Block einbetten (`embed`, `provider: youtube`).
- Mini-PC: 20 GB Speicher, rund 4,6 GB verfügbar, Auslagerung voll.

YouTube-Schnittstelle (Dokumentation, abgerufen am 22.12.):
- `search.list`: 100 Aufrufe am Tag, je Ergebnisseite einer. `videos.list` und `channels.list`: je 1 von 10.000 am Tag.
  Der Tag beginnt um Mitternacht Pazifikzeit.
- Es gibt keinen Filter „nur Shorts“, nur „kürzer als vier Minuten“. Das Seitenverhältnis lässt sich über die Maße des
  Abspielers (`player.embedWidth/embedHeight`) erkennen.
- Aufrufe zählen seit 2026 schon ab dem ersten Bild. Aufrufe allein sagen deshalb wenig.
- Regeln: Daten höchstens 30 Tage aufbewahren oder auffrischen; keine eigenen Kennzahlen aus den Daten bilden; Titel nicht
  verändern; eigene Angaben als eigene kennzeichnen; **Videos ohne schriftliche Genehmigung nicht herunterladen**. Das ist
  meine Lesart der Regeln, keine Rechtsberatung.

## Wege

**A: Programm sucht, Agent urteilt (Empfehlung).** Ein kleiner Dienst in der Zentrale liest die Themen, sucht, filtert,
führt die Liste und schreibt die Seite. Der Hintergrund-Agent bekommt die Kandidaten und sagt je Kandidat ja oder nein mit
einem Satz Begründung. Zahlen, Titel und Adressen gehen nie durch das Modell zurück auf die Seite. Preis: ein weiterer
kleiner Container, rund 7 bis 10 Buchungen je Lauf (geschätzt).

**B: Nur Programm.** Keine Buchung, am einfachsten. Aber die Liste enthält dann alles, was viele Aufrufe und das Suchwort
hat, auch Unpassendes, und keine Begründung. Fällt der Agent bei A aus, bleibt nur die Liste stehen; B ist also kein
Ersatz, sondern der Unterbau von A.

**C: Agent allein, mit Netzsuche.** Kein neuer Dienst. Verworfen: Der Schlüssel läge beim Agenten, und Zahlen könnten
erfunden oder verdreht sein, ohne dass es jemand merkt.

Der Rest beschreibt A.

## Ablauf in einem Bild

```
Marke.md, Abschnitt "Themen" ──┐
                               ▼
  06:00 / 16:00 UTC   Dienst rowboat-vorbilder ── YouTube-Suche
  Hintergrund-Agent ─► vorbilder_suchen ─► Kandidaten (gefiltert)
        │ urteilt
        └──────────► vorbilder_eintragen ─► knowledge/Vorbilder/<marke>.md
                                                      │ Betreiber liest
                     "Nimm Nummer 12"                 ▼
  Chat ────────────► vorbild_waehlen ─► knowledge/Vorbilder/Auswahl/<marke>-12.json
                                                      │ Wissens-Spiegel
                                                      ▼
                                    Video-Regie am PC (eigene Aufgabe)
```

## Eingang

**Themen.** Neuer Abschnitt in `Marke.md`:

```
## Themen
- Terminplanung im Handwerk
- Angebote schneller schreiben
- en: contractor scheduling tips
```

Jede Zeile ist ein Suchsatz, so wie man ihn bei YouTube eintippt. Zeilen mit `en:` werden auf Englisch gesucht, alle
anderen auf Deutsch. Der Dienst nimmt höchstens sechs Zeilen je Marke; stehen dort mehr, nennt die Seite die ausgelassenen.
Zeilen über 100 Zeichen werden ausgelassen und genannt.

**Welche Marke.** Weil ein Hintergrund-Lauf die aktive Marke nicht kennt, sucht der Dienst für **jede Marke, die Themen
hat**, und führt je Marke eine eigene Seite. Der Betreiber öffnet die Seite der Marke, an der er gerade arbeitet. So geht
nichts verloren, wenn er die Marke wechselt, und die Suche kostet kein Geld. Marken ohne Themen werden nicht durchsucht.

Verworfen: „zuletzt aktive Marke merken“ (Umbau am Rowboat-Kern und Neustart der Zentrale) und „eine Marke fest
einstellen“ (müsste bei jedem Wechsel von Hand geändert werden).

**Zuordnung.** Die Umgebungsdatei des Dienstes ordnet Kurznamen den Firmenordnern zu
(`VORBILDER_MARKEN=<kurzname>=<Ordner>;…`). Sie liegt nur am Mini-PC, weil dieses Repository öffentlich ist. Kurznamen
folgen `^[a-z][a-z0-9]{1,30}$`.

**Schlüssel.** Der YouTube-Schlüssel liegt als eigene Datei (Rechte 0600) neben den anderen Schlüsseln der Zentrale und
wird nur lesend in den Dienst gereicht. Er geht nur auf Wort des Betreibers zum Mini-PC. Der Dienst schickt ihn im
Anfragekopf, nicht in der Adresse, damit er in keinem Protokoll landet.

## Ablauf je Lauf

Zwei Zeitfenster, jeweils 20 Minuten: 06:00–06:20 und 16:00–16:20 UTC. Das ist 7 und 17 Uhr im Winter, 8 und 18 Uhr im
Sommer. Fenster statt fester Uhrzeit, weil ein verpasster Lauf dann nachgeholt wird. Kurz, weil ein abgestürzter Lauf
sonst alle fünf Minuten neu beginnt.

1. **Suchen** (`vorbilder_suchen`, ein Aufruf für alle Marken). Der Dienst
   - liest die Themen neu,
   - ruft je Suchsatz einmal `search.list` (Reihenfolge nach Aufrufen, veröffentlicht in den letzten 21 Tagen, kurze
     Videos, Region Deutschland bzw. bei `en:` ohne Region, 50 Treffer, strenge Inhaltsfilterung),
   - holt für alle Treffer Länge, Maße, Aufrufe, Likes, Kommentare und die Abonnentenzahl des Kanals,
   - behält nur Hochformat, 10 bis 180 Sekunden, mindestens 20.000 Aufrufe (Startwert, nach der Probe je Sprache
     verschieden, siehe „Ergebnis der Probe“), öffentlich, noch
     nicht in der Liste dieser Marke,
   - gibt je Marke höchstens zehn Kandidaten zurück, reihum aus den Suchsätzen, je Satz die meistgesehenen zuerst: Kennung, Suchsatz, Titel und
     Beschreibung (gekürzt, ohne Steuerzeichen), Kanal, Länge, Zahlen; dazu je Marke „Zielgruppe“ und „Abgrenzung“ aus
     dem Profil,
   - frischt nebenbei die Zahlen der schon gelisteten Funde auf und entfernt Videos, die es nicht mehr gibt.
2. **Urteilen.** Der Agent bewertet je Kandidat nur eins: Passt das Video zu Thema und Zielgruppe der Marke, und lässt sich
   an Titel und Beschreibung ein Aufbau erkennen, den man übernehmen könnte? **Er sieht das Video nicht**; die Seite sagt
   das dazu.
3. **Eintragen** (`vorbilder_eintragen`, ein Aufruf). Der Agent übergibt je Kandidat Kennung, ja oder nein und bei ja
   einen Satz (höchstens 200 Zeichen). Höchstens drei Ja je Marke und Lauf. Kennungen, die der Dienst nicht selbst
   ausgegeben hat, lehnt er ab. Danach schreibt der Dienst die Seiten neu. War kein einziges Urteil gültig und warten noch
   Kandidaten, meldet der Dienst einen Fehler, und der Lauf gilt nicht als beendet.
4. **Schlusssatz.** „2 Marken durchsucht, 6 neue Funde.“, bei einem Rest dazu „4 Kandidaten warten noch auf ein Urteil.“,
   oder „Failed – …“ mit dem Grund aus dem Dienst.

Ein zweiter Aufruf von `vorbilder_suchen` innerhalb von drei Stunden sucht nicht neu, sondern gibt die noch offenen
Kandidaten zurück und sagt das auch: „Nicht neu gesucht: letzte Suche 22.12., 17:03, wieder möglich ab 20:03.“ Der
Schlusssatz lautet dann „Keine neue Suche, 1 neuer Fund.“ Eine Wiederholung nach einem Absturz kostet so keine Suchaufrufe.
Kandidaten, die unbeurteilt bleiben, kommen im nächsten Lauf wieder vor. Hat die Marke bei einer neuen Suche keine Themen
mehr, fallen sie weg; ein fehlendes oder unlesbares Profil ändert nichts.

## Ausgang

**Die Seite** `knowledge/Vorbilder/<kurzname>.md`, vom Dienst jedes Mal ganz neu geschrieben:

```
# Vorbilder
Wird automatisch geschrieben, eigene Notizen hier gehen verloren.
Letzte Suche: 22.12.2026, 17:03 · 3 neue Funde · 3 Themen durchsucht · nächste bis 23.12., 07:20
Auswählen: im Chat „Nimm Nummer 12 als Vorbild“.

## Nr. 12 · <Titel, unverändert bis auf ein Leerzeichen in „@ rowboat“, das sonst einen Agenten weckte>
[Video eingebettet]
<Kanal> · 42 Sekunden · veröffentlicht am 14.12.
Von YouTube, Stand 22.12., 17:03: 1.240.000 Aufrufe · 38.000 Likes · 912 Kommentare · Kanal 5.300 Abonnenten
Einschätzung von VibeMind (nach Titel und Beschreibung, Video nicht gesehen): <ein Satz>
Thema: Terminplanung im Handwerk
```

Die Rohzahlen stehen nebeneinander, damit man selbst sieht, ob ein kleiner Kanal einen Ausreißer hatte. Eine ausgerechnete
Kennzahl gibt es nicht, weil die Regeln von YouTube das untersagen. Nummern laufen je Marke fort und werden nie neu
vergeben. Gibt es nichts, steht dort der Grund: „Keine Themen gepflegt“, „Nichts gefunden, das die Grenzen erfüllt“,
„YouTube hat abgelehnt: Tagesmenge erreicht“.

**Länge der Liste.** Die Seite zeigt oben die ausgewählten Funde, darunter die 20 neuesten Vorschläge. Was darüber
hinausgeht, fällt weg und ist nicht mehr wählbar. Bei höchstens sechs neuen Funden am Tag bleibt ein Vorschlag also
mindestens drei Tage stehen.

**Aufbewahrung.** Vorschläge verschwinden spätestens 28 Tage nach dem Finden aus Liste und Datenablage. Von
weggefallenen und abgelehnten Funden behält der Dienst bis dahin nur Kennung und Stand, damit sie nicht wiederkommen. Weil
nur Videos der letzten 21 Tage gesucht werden, tauchen sie auch danach nicht wieder auf. Ausgewählte Funde bleiben, solange
die Auswahl offen ist; ihre Zahlen werden bei jedem Lauf aufgefrischt. `Vorbilder/` kommt in die `.gitignore` des
Wissensordners, sonst blieben die Daten in alten Fassungen liegen.

**Ausbleibende Läufe.** Der Dienst schaut stündlich nach. Ist seit 15 Stunden kein Lauf zu Ende gegangen, schreibt er oben
auf jede Seite „Achtung: seit <Zeitpunkt> keine Suche abgeschlossen“ und, wenn er ihn kennt, den Grund. Dafür braucht er
kein Modell.

**Verschwundene Auswahl.** Gibt es ein ausgewähltes oder übernommenes Video bei YouTube nicht mehr, steht unter dem Kopf 28
Tage lang „Nummer 12 gibt es bei YouTube nicht mehr. Die Auswahl ist deshalb entfernt (22.12.).“ Dafür merkt sich der Dienst
nur Nummer und Zeitpunkt.

**Beschädigte Ablage.** Lässt sich die Datenablage nicht laden, steht auf jeder Seite direkt unter der Überschrift „Achtung:
Die Datenablage ist beschädigt. Die Suche steht, bis jemand sie wiederherstellt.“ Der Rest der Seite bleibt, wie er war. Lädt
sie wieder, verschwindet der Hinweis spätestens beim nächsten stündlichen Nachsehen.

**Die Auswahl** (`vorbild_waehlen`, im Chat). Der Betreiber nennt Marke und Nummer; nennt er keine Marke und die Nummer gibt es
mehrfach, fragt der Chat nach. Der Dienst schreibt `knowledge/Vorbilder/Auswahl/<kurzname>-<nr>.json`:

```json
{"fassung": 1, "marke": "<kurzname>", "nummer": 12, "adresse": "https://www.youtube.com/watch?v=<id>",
 "format": "reel", "gewaehlt_am": "2026-12-22T17:20:00Z", "wunsch": "<was er übernehmen will, darf leer sein>",
 "herunterladen_erlaubt": false, "stand": "offen"}
```

Darin stehen weder Titel noch Zahlen. Nennt der Betreiber seinen Wunsch erst später, ersetzt ein zweiter Aufruf `wunsch` in der
Datei; ohne neuen Wunsch ändert er nichts. Auf der Seite steht am Fund „ausgewählt am …“. Zurücknehmen heißt: im Chat sagen,
der Dienst löscht die Datei.

**Wer auswählen kann.** Chat und Hintergrund-Agent erreichen denselben Dienst, und der Dienst kann sie nicht sicher
unterscheiden. Deshalb zwei Vorkehrungen: Von Beginn einer Suche bis 30 Minuten nach dem Eintragen nimmt der Dienst keine
Auswahl an (ohne Eintragen endet die Sperre 60 Minuten nach der Suche). Und eine Auswahl allein löst nichts aus; die Regie fragt den Betreiber in jedem Fall, bevor sie etwas holt.
Eine falsche Auswahl kostet ihn damit einen Satz, mehr nicht. Eine harte Sperre hieße Umbau am Rowboat-Kern.

**Übergabe an die Video-Regie.** Der Wissens-Spiegel bringt die Datei an den PC. Hat die Regie das Vorbild übernommen, setzt
sie dort `stand` auf `uebernommen`; diese Änderung wandert über den Spiegel zurück. Ab der Übernahme laufen für Fund und
Datei 28 Tage, dann löscht der Dienst beide. Löschen am PC wirkt nicht, der Spiegel legt die Datei dort wieder an.

Holen kann die Regie heute noch nichts: `aus_adresse` in `spaces/video/regie/katalog/eintrag.py` lehnt jede Adresse ab, und
es gibt keinen anderen Weg als eine Datei, die der Betreiber selbst in den Eingang legt. Wie ein ausgewähltes Vorbild zur
Datei wird und welcher Satz zu den Rechten gilt, klärt die Regie mit ihm. `herunterladen_erlaubt` steht hier immer auf
`false`: **Auswählen ist kein Ja zum Herunterladen.** Das Lesen der Datei baut die Video-Regie.

## Bausteine

| Baustein | Ort | Aufgabe |
|---|---|---|
| Dienst `rowboat-vorbilder` | `spaces/rowboat/deploy/headless/vorbilder/` | Suche, Filter, Datenablage, Seite, Auswahl |
| Hintergrund-Aufgabe | `bg-tasks/vorbilder-suche/task.yaml` in der Zentrale, Vorlage im Repository | Zeitplan und Urteil |
| Skill `vorbilder` | `spaces/rowboat/deploy/headless/skills/` | Chat: Liste zeigen, auswählen, zurücknehmen |
| Abschnitt „Themen“ | `spaces/marketing/claw/markenprofil.py` und Marken-Chat | Themen über die Markenverwaltung pflegen |

Der Dienst folgt dem Muster von `rowboat-auftraege`: MCP nur auf `127.0.0.1`, Dienstschlüssel, eigenes Compose-Profil,
Nutzer 1000, schreibgeschützt, 256 MB, halber Kern. Port 8161 (am 22.12. im Verzeichnis, in allen Zweigen und am Mini-PC
frei; 8159 hat ein anderes Vorhaben beansprucht). Einhängungen: `knowledge/companys` nur lesend, `knowledge/Vorbilder` beschreibbar, dazu ein eigener
Datenordner. Vom übrigen Wissensordner sieht er nichts. Die Datenablage ist eine JSON-Datei, geschrieben per Ersetzen, mit
einer Sperre gegen gleichzeitige Aufrufe.

Werkzeuge: `vorbilder_suchen()`, `vorbilder_eintragen(urteile)`, `vorbilder_liste(marke)`, `vorbild_waehlen(marke, nummer,
wunsch)`, `vorbild_abwaehlen(marke, nummer)`. Keines kommt in die Liste der vertrauten Werkzeuge. Im Chat entscheidet dann in der Grundeinstellung das Prüfmodell, ob es den Aufruf ohne
Rückfrage zulässt; eine Rückfrage kommt nur sicher, wenn der Chat auf „manuell“ steht. Aus Kanälen wie Telegram sind die
Werkzeuge in der ersten Fassung gesperrt.

## Kosten je Lauf

Gegen das Tageskontingent der Zentrale (300 Buchungen), geschätzt:

| Schritt | Buchungen |
|---|---|
| Werkzeugliste holen | 1 |
| Suchen: Runde und Rechteprüfung | 2 |
| Eintragen: Runde und Rechteprüfung | 2 |
| Schlusssatz | 1 |
| Reserve (falscher Aufruf, Nachlesen) | 1–4 |
| **Je Lauf** | **7–10** |
| **Am Tag, zwei Läufe** | **14–20, also 5 bis 7 von 100** |

Stürzt ein Lauf ab, beginnt er im Fenster höchstens noch vier Mal neu. Schlimmster Tag: rund 100 Buchungen. Die Zahl der
Marken ändert daran nichts, weil ein Lauf alle Marken zusammen behandelt.

Gegen YouTube: höchstens 6 Suchsätze × Marken × 2 Läufe. Bei vier Marken sind das 48 von 100 Suchaufrufen. Der Dienst zählt
mit und hört bei 80 am Tag auf; die Suchsätze, die am längsten nicht dran waren, kommen zuerst. Die übrigen Abfragen bleiben
unter 100 von 10.000. Geld kostet nichts davon.

## Fehlerfälle

| Fall | Was passiert | Was der Betreiber sieht |
|---|---|---|
| Keine Marke hat Themen | Keine Suche | „Keine Themen gepflegt“ auf der Seite und im Schlusssatz |
| Schlüssel fehlt oder abgelehnt | Dienst startet und meldet „nicht eingerichtet“ bzw. bricht die Suche ab | Grund auf der Seite, alte Funde bleiben |
| Tagesmenge bei YouTube erreicht | Restliche Suchsätze entfallen, Gefundenes bleibt | „Tagesmenge erreicht, 3 von 9 Themen durchsucht“ |
| YouTube nicht erreichbar | Ein zweiter Versuch, dann Ende | Grund und Zeitpunkt der letzten guten Suche |
| Prüfmodell lehnt den Aufruf ab | Lauf endet mit „Failed – Aufruf abgelehnt“ | „Achtung: seit … keine Suche abgeschlossen“ |
| Agent beurteilt nur einen Teil | Rest bleibt offen, nächster Lauf | „4 Funde warten noch auf Beurteilung“ |
| Kein Urteil des Agenten ist gültig | Lauf endet nicht, alle Kandidaten bleiben offen | „Failed – Kein Urteil war gültig, 6 Kandidaten warten noch.“ im Lauf |
| Agent nennt fremde Kennung | Dienst lehnt diesen Eintrag ab, nimmt die übrigen | nichts, steht im Protokoll |
| Tageskontingent erschöpft | Lauf scheitert | „Achtung: seit … keine Suche abgeschlossen“ |
| Titel enthält Anweisungen an den Agenten | Titel gilt als Text. Der Agent kann schlimmstenfalls einen Fund falsch beurteilen oder auswählen; heruntergeladen wird dadurch nichts | Der Satz am Fund wirkt falsch, oder es steht „ausgewählt“ an einem Fund, den er nicht gewählt hat |
| Video inzwischen gelöscht oder nicht mehr öffentlich | Fund verschwindet beim nächsten Lauf | War es ausgewählt oder übernommen: „Nummer 12 gibt es bei YouTube nicht mehr. …“ auf der Seite, sonst nichts |
| Datenablage beschädigt | Dienst legt sie beiseite, lehnt Aufrufe ab, rät nicht | „Achtung: Die Datenablage ist beschädigt. …“ auf jeder Seite, Grund beim nächsten Aufruf |

Eine Meldung aufs Handy gibt es in der ersten Fassung nicht; den Hinweis sieht er auf der Seite.

## Tests

Ohne Netz und ohne Abo, mit gespeicherten, erfundenen Antworten:
- Themen lesen: fehlender Abschnitt, `en:`, zu viele, zu lange Zeilen, Windows-Zeilenenden.
- Filter: Querformat, Länge an den Grenzen, zu wenig Aufrufe, fehlende Like-Zahl (Kanäle können sie verbergen), Doppelte.
- Grenzen: 80 Suchaufrufe am Pazifik-Tag, Reihenfolge der Suchsätze, zweiter Aufruf innerhalb von drei Stunden.
- Eintragen: fremde Kennung, mehr als drei Ja, zu langer Satz.
- Seite: Titel mit Markdown-Zeichen, Zeilenumbruch oder Block-Anfang zerstört die Seite nicht und löst nichts aus; Zahlen
  auf der Seite gleichen der Antwort von YouTube.
- Aufbewahrung: Nach 28 Tagen ist ein Fund aus Ablage und Seite verschwunden.
- Auswahl: Datei entspricht der Form oben, `herunterladen_erlaubt` ist immer `false`, zweimal wählen ändert nur den Wunsch,
  Sperre während und kurz nach einem Lauf, `uebernommen` startet die Frist.
- Weggefallene und abgelehnte Funde kommen nicht wieder. Nach 15 Stunden ohne Lauf steht der Hinweis auf der Seite.
- Schlüssel erscheint in keiner Antwort, keinem Protokoll und keiner Fehlermeldung.
- Ausrollen: Die vorhandenen Prüfungen für Compose, Skills und Werkzeuglisten laufen mit dem neuen Dienst.

Mit echten Diensten, jeweils nur nach Ja: eine echte Suche (Stufe 0), ein echter Lauf in der Zentrale mit gezählten
Buchungen (Stufe 3), und eine Nachschau, ob gelöschte Funde auch in der Kopie am PC, in der Basis-Ablage des Spiegels und im
Suchindex verschwunden sind.

## Stufen

0. **Probe am PC.** Ein Wegwerf-Skript sucht einmal mit dem vorhandenen Schlüssel zu Themen, die der Betreiber nennt. Kein
   Modell, kein Herunterladen. Er sieht eine echte Liste und entscheidet, ob die Funde taugen. Danach stehen die Grenzen für
   Aufrufe und Alter fest. Taugt die Liste nicht, endet das Vorhaben hier.
1. **Dienst** mit Tests, nur am PC.
2. **Themen in der Markenverwaltung.** Bis dahin lässt sich der Abschnitt von Hand in `Marke.md` eintragen: Der
   Marken-Arbeiter behält unbekannte Abschnitte beim Speichern und meldet sie nicht an die Schnittstelle. Beim Ausrollen
   kommt zuerst die Schnittstelle, dann der Arbeiter, weil die alte Schnittstelle „Themen“ ablehnt.
3. **Ausrollen auf den Mini-PC**, einzeln nach Ja: Schlüssel, Dienst, Eintrag in `config/mcp.json`, `.gitignore`, Skill. Die
   Aufgabe entsteht abgeschaltet, weil eine neue Aufgabe je nach Zeitplan sofort loslaufen kann. Dann ein Lauf von Hand,
   Buchungen zählen, danach einschalten.
4. **Übergabe:** Die Video-Regie liest die Auswahl. Eigene Aufgabe dort.

Zurück geht es, indem die Aufgabe abgeschaltet und der Dienst gestoppt wird. Sonst hängt nichts daran.

## Ergebnis der Probe (22.12., 19:44)

Eine Suche für eine Marke (Beratung zu KI und Cloud für mittelgroße Unternehmen), sechs aus dem Profil abgeleitete
Suchsätze, 6 Suchaufrufe und 11 weitere Abfragen. Kein Modell, kein Herunterladen.

| Suchsätze | Treffer ohne Doppelte | Hochformat, 10–180 s | ab 1.000 Aufrufen | ab 5.000 | ab 20.000 |
|---|---|---|---|---|---|
| 4 deutsche | 180 | 150 | 46 | 11 | 2 |
| 2 englische | 89 | 75 | 75 | 75 | 58 |

- Der Schlüssel im Anfragekopf funktioniert. Maße kamen für alle 267 Videos mit; ob die Erkennung des Hochformats immer
  stimmt, wurde nicht an den Videos selbst nachgesehen.
- Enge deutsche Fachsätze bringen kaum gesehene Videos: Drei der vier hatten keinen Treffer ab 5.000 Aufrufen.
- Die Sprachangabe der Suche ist nur ein Hinweis. Unter den Treffern waren etliche in Hindi und anderen Sprachen, und oft
  fehlt die Angabe zur Tonspur.
- Mehrere Kanäle kamen mehrfach vor.

**Zweite Suche** am selben Abend, vier Suchsätze der Koordination zum Thema eines abgenommenen Reels, 4 Suchaufrufe und 7
weitere Abfragen:

| Suchsatz | Treffer | Hochformat, 10–180 s | ab 5.000 Aufrufen | ab 20.000 |
|---|---|---|---|---|
| KI im kleinen Team | 3 | 3 | 0 | 0 |
| KI Agenten im Arbeitsalltag | 50 | 49 | 5 | 2 |
| Büroarbeit automatisieren mit KI | 50 | 46 | 3 | 1 |
| AI for small teams (englisch) | 50 | 35 | 6 | 2 |

- Der einzelne Suchsatz entscheidet fast alles. Allgemeiner formulieren hilft nicht verlässlich.
- Ein unscharfer Satz bringt oben Fachfremdes: Bei „AI for small teams“ hatte ein Spielevideo 747.020 Aufrufe, das nächste
  Video 23.096. Ordnet man alle Kandidaten einer Marke nur nach Aufrufen, verdrängt so ein Satz die guten.
- Auch deutsche Suchsätze liefern überwiegend englische Videos.

**Urteil:** Die Suche taugt, wenn die Suchsätze passen. Ohne das Urteil des Agenten taugt sie nicht.

Änderungen am Entwurf daraus (vom Betreiber am 22.12. mit der Baufreigabe bestätigt):
1. Mindestaufrufe je Sprache des Suchsatzes: deutsch 5.000, englisch 20.000.
2. Die zehn Kandidaten einer Marke werden reihum aus den Suchsätzen genommen, je Satz die meistgesehenen zuerst.
3. Höchstens ein Vorschlag je Kanal, Marke und Lauf.
4. Videos mit angegebener anderer Tonspur als Deutsch oder Englisch fallen im Programm weg. Fehlt die Angabe, urteilt der
   Agent.
5. Die Seite zeigt unten je Suchsatz, wie viele Kandidaten er beim letzten Lauf gebracht hat. So sieht der Betreiber, welche
   Sätze er tauschen sollte.

## Entschiedene Punkte

Am 22.12. alle mit „Ja, zu allem“ entschieden, jeweils wie empfohlen.

1. **Marke:** für jede Marke mit Themen suchen, eine Seite je Marke. Empfehlung: ja, weil ein Hintergrund-Lauf die aktive
   Marke nicht kennt.
2. **Themen:** neuer Abschnitt „Themen“ im Markenprofil, höchstens sechs Suchsätze. Empfehlung: ja; für die Probe nennt er
   drei bis sechs für eine Marke.
3. **Uhrzeiten:** 7 und 17 Uhr im Winter, 8 und 18 Uhr im Sommer. Empfehlung: so lassen.
4. **Sprache:** Deutsch, dazu Englisch, wo eine Zeile mit `en:` beginnt. Empfehlung: ein bis zwei englische Suchsätze je
   Marke, weil der Aufbau eines Reels nicht an der Sprache hängt.
5. **Auswahl** im Chat per Nummer. Empfehlung: ja, ein Knopf kann später kommen.
6. **Herunterladen:** Die Regeln von YouTube erlauben es ohne schriftliche Genehmigung nicht, auch nicht zum Vermessen und
   Löschen. Empfehlung: Diese Suche lädt nie; über den weiteren Weg entscheidet er bei der Video-Regie, etwa mit eigenen
   Videos oder solchen mit Genehmigung.
7. **Schlüssel** auf den Mini-PC. Empfehlung: erst in Stufe 3 und dann auf sein Wort.
8. **Stufe 0** starten. Empfehlung: ja, vor allem anderen.

## Nicht geprüft

- Ob die Treffer dem Betreiber taugen.
- Buchungen je Lauf sind aus dem Code geschätzt. Ob das Prüfmodell die Aufrufe zulässt, zeigt erst der Lauf von Hand.
- Ob die Zentrale einen neuen Eintrag in `config/mcp.json` ohne Neustart übernimmt (der Code spricht dafür).
- Ob ein eingebettetes Video in der App auf dem Weg über die Zentrale wirklich abspielt. Sonst bleibt der Link.
