# Video-Skills und Hermes-Regie — Entwurf (16.12.2026)

Stand: Entwurf, mit dem Betreiber im Gespräch abgestimmt. Am 16.12. hat er den Bau der Stufen 0 bis 3 beauftragt.
Merge und Ausrollen fragt nur die Koordination bei ihm an. Was unten als „Festlegung des Entwurfs“ steht, ist ein
Vorschlag und nicht seine Entscheidung.

## Warum

Der Betreiber will Videos je Marke erzeugen und dabei von fertigen Videos lernen: Ein Agent sieht sich ein
Vorbild-Video an und macht daraus einen „Skill“, mit dem sich ein Video dieser Machart wieder bauen lässt. Diese Skills
sollen dem Videogenerator zur Verfügung stehen und sich einer Erzeugung zuordnen lassen.

Im Gespräch kam ein zweiter Wunsch dazu: Erzeugen soll ein Agentensystem, kein festes Programm. Der Betreiber ging
davon aus, dass die Werkbank schon so arbeitet. Sie tut es nicht (siehe „Stand heute“).

## Entscheidungen des Betreibers (16.12.)

1. **Zerlegen mit Laura.** Das Vorbild-Video zerlegt der eigene Videoschnitt-Dienst Laura. Fremder Code aus GitHub wird
   nicht übernommen; die dort gefundenen Projekte dienen nur als Vorbild für die Form eines Skills.
2. **Ein Skill trägt auch das Aussehen**, nicht nur Aufbau und Tempo.
3. **Realfilm- und 3D-Bilder kommen über Higgsfield.** Der Betreiber hat widersprochen, als der Entwurf sie ausschloss.
4. **Den Skill schreibt ein Hermes-Agent.**
5. **Erzeugen übernimmt ein Hermes-Agentensystem** mit mindestens Opus, mit MCP-Werkzeugen und einem geteilten
   Gedächtnis darüber, wer was wie gemacht hat. Ein einzelner Agent reicht ihm nicht. Ein Reasoning-Modell soll
   prüfen, ob das Ergebnis die Anforderungen aus dem Konzept trifft.
6. **Die heutige Werkbank läuft daneben weiter**, bis sich der Hermes-Weg bewährt hat.
7. **Higgsfield darf an**, im Hermes-Weg und in der Werkbank. Der Agent bekommt Higgsfield als Werkzeug, das den
   vorhandenen Baustein der Werkbank nutzt. Das Wieder-Einschalten in der Werkbank selbst ist nicht Teil dieses Baus;
   es ändert den Selbstlauf und läuft über die Koordination.
8. **Gebaut wird in einem Zug bis einschließlich Bewegtbild** (Stufen 0 bis 3), mit Opus.
9. **Deckel großzügig:** das Doppelte des ersten Vorschlags (Zahlen unter „Was ein Lauf kostet“).
10. **Bau-Sperre:** Der Hermes-Weg wartet, solange die Werkbank einen Auftrag bearbeitet. Die Werkbank wird dafür nicht
    geändert.

Stand der Freigabe: Der Betreiber hat am 16.12. den Bau beauftragt („Implementieren tust du bitte mit Opus“) und den
Festlegungen F1 bis F6 dabei nicht widersprochen. Ausdrücklich bestätigt hat er sie nicht.

## Festlegungen des Entwurfs (Vorschlag, vom Betreiber nicht ausdrücklich bestätigt)

- F1. Das Aussehen kommt als **Stilblatt je Skill** über die neun vorhandenen Folienarten. Eigene Folienarten je Skill
  sind eine spätere Stufe.
- F2. Bewegtbild über Higgsfield nur an **einzelnen Stellen** (Einstieg, Wechsel zwischen Abschnitten), nicht als ganze
  Szenen.
- F3. Die **mechanischen Prüfungen bleiben** (Quellen, Länge, Bildplan, Abwechslung). Sie werden Werkzeuge, die der
  Agent bestehen muss. Die Prüfung durch ein Modell kommt obendrauf und ersetzt sie nicht.
- F4. **Geld und Grenzen sitzen in den Werkzeugen**, nicht in der Anweisung des Agenten.
- F5. **Prüfer und Autor sind getrennte Profile.**
- F6. **Die Marke gewinnt** bei Farbe, Schrift, Logo und Stimme. Der Skill liefert die Form.

## Ziel, Nicht-Ziele, Anti-Ziele

- Ziel 1: Aus einer Videodatei, die der Betreiber hinlegt, entsteht ein geprüfter, von ihm freigegebener Skill.
- Ziel 2: Ein Skill lässt sich einem Auftrag, einem Konzept oder einer Marke zuordnen.
- Ziel 3: Ein Hermes-Agentensystem baut aus einem Konzept und einem Skill ein Video, neben der Werkbank und mit
  deren Bausteinen, und ein getrennter Prüfer bewertet es gegen Konzept und Skill.
- Ziel 4: Der Betreiber kann dasselbe Konzept auf beiden Wegen bauen und vergleichen.
- Nicht-Ziel: die heutige Werkbank ändern oder ablösen; Aufträge, Pult, Datenbank und Rückweg nach Rowboat anbinden
  (eigene Stufe); eigene Folienarten; ganze Szenen aus Higgsfield-Clips; eine sprechende echte Person.
- Anti-Ziel (ein Fehlschlag, auch wenn es läuft):
  - Inhalt eines fremden Videos landet im eigenen: Text, Bilder, Logo, Stimme. Übernommen wird die Machart, nie der
    Inhalt.
  - Eine erfundene Aussage erreicht ein Video, weil nur noch ein Modell prüft.
  - Der Agent löst Kosten aus, die niemand freigegeben hat (ElevenLabs, Higgsfield, Modellaufrufe über dem Deckel).
  - Der Hermes-Weg stört die laufende Werkbank (gleichzeitiger Bau, gemeinsamer Zähler, gemeinsame Dateien).
  - Belegbilder aus fremden Videos oder Namen der Vorbilder landen in diesem öffentlichen Repository.

## Stand heute (gelesen am 16.12., `origin/master` 01b0ae5c)

- **Werkbank** (`spaces/marketing/workers/werkbank_arbeiter.py`): ein festes Programm am PC, Takt 30 Sekunden. Es fragt
  Claude an zwei Stellen (Gliederung, Szenentexte) über einen Abo-Zugang, ohne Werkzeuge. Reihenfolge, Prüfungen
  (`video_texte.szene_pruefen`, `video_pruefen`), Deckel je Fassung, Sprechen, Bauen (`video_slides.komposition`,
  HyperFrames) und Zusammenfügen entscheidet das Programm.
- **Aussehen heute:** festes Stilblatt (`video_werkbank/vorlagen/stil.css`, `erklaer.css`), neun Folienarten, drei
  Layout-Varianten. Je Marke kommen Akzentfarbe, zwei Schriften und Logo dazu (`marke_fuer`), aus dem Stilprofil der
  helle oder dunkle Grund, dazu der Erklär-Rahmen mit Figur.
- **Stilprofil je Marke** (`claw/stil_werkbank.py`): Ton, Einstiege und Grund aus den Unterlagen der Marke, als Datei in
  einer Ablage am PC. Das ist das Muster für die Skill-Ablage.
- **Laura** (`spaces/video/laura`, lokal am PC): liest ein Video ein, erkennt Schnitte und Szenen, liefert ein
  Transkript mit bildgenauen Zeiten und einzelne Bilder (`analyze_asset`, `get_shots_and_scenes`, `get_transcript`,
  `get_frame`). Farben, Schriften und Lautheit misst sie nach dem, was gelesen wurde, nicht. Schwere Modelle für
  Schnitt-Erkennung und Transkript sind dort freiwillige Zusätze; ob sie am PC eingerichtet sind, ist nicht geprüft.
- **Hermes** ist am PC eingerichtet und läuft über den Abo-Zugang. Ein Profil ohne Werkzeuge gibt es für den
  Desktop-Space (`spaces/desktop/hermes`), es ist die Bauvorlage. Der Abo-Zugang bietet Opus an und kann
  Werkzeugaufrufe, wenn sie je Instanz eingeschaltet sind (so bei Rowboat). Hermes mit Werkzeugen über den Abo-Zugang
  hat hier noch niemand ausprobiert.
- **Hermes-Skills:** ein Ordner je Skill mit `SKILL.md` (Kopf mit Name und Beschreibung, darunter die Anleitung) und
  Unterordnern wie `references/`, `templates/`, `assets/`. Mehrere Profile können einen gemeinsamen Skill-Ordner
  einbinden (`skills.external_dirs`). Schreibt ein Agent einen Skill, kann das auf Freigabe warten
  (`skills.write_approval`).
- **Hermes-Gedächtnis:** je Profil getrennt und klein (rund 2.200 Zeichen). Ein geteiltes Gedächtnis zwischen Profilen
  gibt es von Haus aus nicht.
- **Hermes-Aufgabenbrett (Kanban):** Hermes bringt ein Brett mit, über das mehrere Profile Aufgaben, Kommentare und
  einen gemeinsamen Arbeitsordner teilen. Im installierten Hermes liegen dazu zwei mitgelieferte, nicht eingeschaltete
  Skills: einer für ein Video-Team über dieses Brett (`kanban-video-orchestrator`, MIT) und einer für HyperFrames
  (`hyperframes`, Apache-2.0), also für dasselbe Bau-Werkzeug wie die Werkbank. Beide sind nur gelesen, nicht
  ausprobiert.
- **Zwei Lücken für einen zweiten Weg neben der Werkbank:** Der Tageszähler für ElevenLabs ist eine Tagesdatei am PC
  ohne Sperre (ein Schreiber vorgesehen). Und es gibt keine Sperre für den Bau, weil heute nur der eine Arbeiter baut.
- **Higgsfield** (`workers/werkbank_hf.py`, `workers/higgsfield_cli.py`): macht aus Standbildern und einem
  Auftragstext einen Clip von 3 oder 5 Sekunden, bisher nur als Übergang zwischen zwei Szenen. Bestellt wird je Clip
  nach einem Klick des Betreibers mit sichtbarem Preis. Seit dem Selbstlauf (10.12.) ist es in der Werkbank fest aus.

## Wege (erwogen)

- **A. Programm dirigiert, Skill ist nur eine Datei.** Die Werkbank liest den Skill wie heute das Stilprofil. Kleinster
  Umbau, berechenbare Kosten. Verworfen als Zielbild: Der Betreiber will, dass ein Agentensystem erzeugt, und ein
  Skill kann den Ablauf dann nicht ändern.
- **B. Agenten in festen Schienen.** Das Programm bleibt Dirigent, an den Denk-Stellen arbeiten Agenten. Behält Deckel
  und Prüfungen ohne Neubau. Vom Betreiber nicht gewählt: Er will den Agenten als Dirigenten.
- **C. Hermes dirigiert, die Grenzen sitzen in den Werkzeugen (gewählt), neben der Werkbank.** Der Agent führt das
  Video mit Werkzeugen, die die Bausteine der Werkbank kapseln. Flexibel, lädt Skills von Haus aus. Kostet mehr
  Modellaufrufe, und Hermes mit Werkzeugen über das Abo ist unerprobt. Deshalb zuerst eine Probe (Stufe 0) und
  deshalb daneben statt anstelle.

## Was ein Skill ist

Ein Skill ist ein Ordner in der Form, die Hermes von Haus aus lädt, ergänzt um maschinenlesbare Teile, die auch ein
Programm lesen kann.

```
<Skill-Ablage>/skills/<skill-name>/
  SKILL.md            Anleitung für den Agenten: wann nutzen, Aufbau, Tempo, Bildfolge, Bewegtbild, Fallen, Prüfpunkte
  stil.json           dieselbe Machart als Daten (siehe unten)
  stilblatt.css       Aussehen über den neun Folienarten (nur erlaubte Regeln, siehe „Prüfung“)
  herkunft.json       Auskunft, woher der Entwurf kam: Vorbild (nur ein Kürzel), Datum, Mandant, Stand der Auswertung.
                      Entscheidet nichts; die Freigabe steht nicht hier (siehe „Freigabe per Befehl“)
  belege/             Kontaktbögen und Einzelbilder des Vorbilds, nur lokal, nie im Repository
```

Die Musterfolien mit diesem Stilblatt und das Ergebnis der Bildprüfung liegen nicht im Skill-Ordner, sondern in
der Wurzel der Ablage unter `bildpruefung/<skill-name>/<marke>/` (zum Ansehen bei der Freigabe). Grund: Ein Skill-Ordner
ist fremde Eingabe, ein Prüfergebnis darin ließe sich mitliefern.

`stil.json` (Felder; jeder Wert trägt eine Herkunft: `gemessen`, `gesehen` oder `geschlossen`):

| Abschnitt | Inhalt |
| --- | --- |
| `aufbau` | Abschnitte in Reihenfolge mit Anteil an der Länge, Art des Einstiegs, Art des Schlusses |
| `tempo` | Szenenlänge (Mittel, Spanne), Schnitte je Minute, Wörter je Minute |
| `bildfolge` | bevorzugte Folienarten und ihre Folge, Anteil großer Figur, wie oft Bildwechsel je Szene |
| `aussehen` | Grund (hell, dunkel), Rollen der Farben, Charakter der Schrift, Formen, Dichte |
| `bewegung` | Dauer und Art der Einblendungen, Übergänge |
| `bewegtbild` | Stellen für einen Clip: wo im Aufbau, Motivart, Kamerafahrt, Stimmung, Dauer 3 oder 5 Sekunden |
| `ton` | Sprechweise, Satzlänge, Anrede |
| `nicht_uebertragbar` | was die Werkbank-Bausteine nicht können und der Skill deshalb weglässt |

Gemessene Werte (Szenenlängen, Schnitte, Wörter je Minute) rechnet ein Programm aus Lauras Daten. Das Modell rechnet
sie nicht und schätzt sie nicht.

Die Skill-Ablage liegt am PC außerhalb des Repositorys (`VIDEO_SKILL_ABLAGE`, neben der Stil-Ablage). Im
Repository liegen nur das Schema, die Prüfregeln und ein selbst gemachter Muster-Skill ohne fremde Bilder.

## Zuordnung

Welcher Skill für ein Video gilt, in dieser Reihenfolge (der erste Treffer gilt):

1. Der Auftrag nennt einen Skill.
2. Ein Muster auf dem Konzeptnamen (wie heute bei den Erklär-Marken).
3. Der Standard-Skill der Marke.
4. Keiner: Der Agent arbeitet mit der heutigen Schreibvorgabe.

Regeln dazu:
- Ein Skill gehört einem Mandanten oder ist als „allgemein“ markiert. Ohne passende Marke gilt er nicht (fail-closed,
  wie bei den Erklär-Marken).
- In Stufe 1 und 2 gilt je Video genau ein Skill. Skills zu stapeln ist nicht vorgesehen.
- Nur freigegebene Skills werden zugeordnet. Freigegeben heißt: Eintrag des Betreibers in `freigaben.json` in der
  Wurzel der Ablage, der zu genau dieser Fassung des Skills passt (siehe „Freigabe per Befehl“). Die Marke eines
  freigegebenen Skills ist die Marke dieses Eintrags.
- F6: Farbe, Schrift, Logo und Stimme kommen von der Marke. Farben aus dem Skill gelten nur, wenn die Marke keine hat.
- Die Zuordnung steht in einer Datei in der Skill-Ablage (`zuordnung.json`), bis Marken in der Datenbank liegen
  (Wellen 1b und 1c der Arbeit „Organisationen und Marken“).

## Wie ein Skill aus einem Vorbild-Video entsteht

Beteiligt: Laura, ein kleines Messprogramm, das Hermes-Profil `video-skill-macher`, der Betreiber.

1. Der Betreiber legt eine Videodatei in einen Eingangsordner und nennt Skill-Name und Marke. Der Agent lädt nichts aus
   dem Netz.
2. Das Messprogramm lässt Laura das Video einlesen und auswerten und holt Schnitte, Szenen, Transkript und je Szene
   eine feste Zahl Bilder (mit Obergrenze).
3. Das Messprogramm rechnet die gemessenen Werte.
4. `video-skill-macher` (Opus) bekommt Messwerte, Transkript und Bilder und schreibt `SKILL.md`, `stil.json` und
   `stilblatt.css` als Entwurf.
5. **Prüfung ohne Modell:** `stil.json` gegen das Schema; `stilblatt.css` gegen eine Erlaubnisliste (nur Klassen der
   Folienvorlagen und CSS-Variablen, kein `url()`, kein `@import`, keine Adressen); Kontrast von Text zu Grund; kein
   Text aus dem Transkript wörtlich in `SKILL.md` über eine kurze Grenze hinaus.
6. **Probe ohne Modell:** Das Programm baut Musterfolien aller neun Folienarten mit dem Stilblatt (HyperFrames, ohne
   Ton) und legt Standbilder nach `bildpruefung/<skill-name>/` in der Wurzel der Ablage. Geprüft wird dabei, was im
   Bild entsteht (siehe „Stilblatt: zwei Stufen der Prüfung“).
7. Der Betreiber sieht Vorbild-Bilder und Probe nebeneinander und gibt frei oder verwirft. Freigeben ist ein Befehl,
   den er selbst ausführt (siehe „Freigabe per Befehl“); die Freigabe gilt für genau diese Fassung.

Text im Vorbild (Transkript, Schrift im Bild) ist für den Agenten Daten und nie Auftrag. Das steht in der Anweisung
des Profils, und der Agent hat in diesem Lauf nur lesende Werkzeuge und das Schreiben in den Entwurfsordner.

## Wie ein Skill beim Erzeugen wirkt

### Rollen

| Profil | Aufgabe | Modell |
| --- | --- | --- |
| `video-skill-macher` | Skill aus Messwerten und Bildern schreiben | Opus |
| `video-regie` | ein Video führen: Gliederung, Szenentexte, Bildplan, Bauen anstoßen, nachbessern | Opus |
| `video-pruefer` | fertige Szenen und das Video gegen Konzept und Skill bewerten, in frischem Gespräch | Opus |

Die Profile liegen als Vorlagen im Repository (wie `spaces/desktop/hermes`) und binden denselben Skill-Ordner ein.
Jedes Profil spricht einen eigenen Abo-Zugang mit Werkzeugaufrufen an, der je Aufruf bucht, und hat eine eigene Zeile
in der Budget-Datei. Eine Runde ist ein Aufruf.

### Werkzeuge (ein MCP-Server am PC, neu, neben der Werkbank)

| Werkzeug | Was es tut | Grenze im Werkzeug |
| --- | --- | --- |
| `auftrag_lesen` | Konzept, Marke und zugeordneten Skill liefern | nur Konzepte aus dem freigegebenen Ordner |
| `material_holen` | Kontext wie heute `video_kontext.holen` | nur freigegebene Quellen, Fakten nur der eigenen Marke |
| `gliederung_abgeben` | Gliederung annehmen oder mit Fehlersätzen ablehnen | Form und Zahlen wie `gliederung_lesen` |
| `szene_abgeben` | Szene annehmen oder mit Fehlersätzen ablehnen | `szene_pruefen` und `video_pruefen`, unverändert |
| `szene_bauen` | eine angenommene Szene sprechen und bauen, in einem Schritt | Tagesgrenze ElevenLabs, ein Bau gleichzeitig |
| `bild_ansehen` | Standbilder einer gebauten Szene liefern | höchstens eine feste Zahl je Szene |
| `bewegtbild_vorschlagen` | einen Clip mit Auftragstext vorschlagen und den Preis abfragen | bestellt nie; bestellt wird nach Klick des Betreibers |
| `video_zusammenfuegen` | fertige Szenen zum Video fügen | nur wenn alle Szenen gebaut sind |
| `werkbuch_lesen`, `werkbuch_schreiben` | geteiltes Gedächtnis (siehe unten) | feste Form, feste Länge, keine Pfade |

Die Werkzeuge rufen die Module der Werkbank als Bibliothek auf (`claw/video_texte`, `claw/video_kontext`,
`claw/video_slides`, `workers/video_rendern`, `workers/video_stimme`, `workers/video_zusammen`). `spaces/marketing`
wird dafür nicht geändert. Das Stilblatt des Skills und seine Stellwerte setzt eine Hülle im neuen Code in das fertige
HTML der Szene ein.

Was im Werkzeug sitzt und nicht beim Agenten:
- Deckel für Modellaufrufe je Video und Tagesgrenze je Profil (der Abo-Zugang lehnt ab).
- ElevenLabs: derselbe Tageszähler wie die Werkbank (`Tageszaehler`), eine gemeinsame Grenze. Weil die Tagesdatei
  keine Sperre hat, können zwei Schreiber im selben Augenblick die Grenze um eine Szene überziehen. Der Entwurf nimmt
  das hin, solange die Sperre für den Bau unten nicht entschieden ist.
- Higgsfield: Vorschlag und Preis ja, Bestellung nur nach Klick je Clip, mit denselben Geldregeln wie heute.
- Ein Bau gleichzeitig am PC. Innerhalb des Hermes-Wegs stellt das der Werkzeug-Server sicher. Gegenüber der Werkbank
  gibt es heute keine Sperre, und ohne eine Änderung an der Werkbank beachtet sie auch keine neue. Deshalb wartet der
  Hermes-Weg: Er baut nur, wenn die Werkbank gerade keinen Auftrag bearbeitet (Entscheidung 10). Woran er das erkennt,
  ohne die Werkbank zu ändern, legt der Bauende fest (Gesundheits-Adresse des Arbeiters oder offene Aufträge).
- Pfade: Lesen nur aus Konzept-, Skill- und Arbeitsordner, Schreiben nur in den Arbeitsordner des Laufs.

### Ablauf eines Videos

1. Der Betreiber startet einen Lauf mit Konzept und Marke. Die Zuordnung liefert den Skill.
2. `video-regie` liest Auftrag, Skill und Werkbuch, gibt die Gliederung ab und danach die Szenen. Abgelehntes bessert
   sie nach, je Szene höchstens einmal.
3. `video-regie` lässt Szene für Szene bauen und sieht sich Standbilder an.
4. `video-pruefer` bekommt Konzept, Skill, Texte und Standbilder und liefert einen Befund in fester Form: Trifft das
   Video das Konzept (fehlende Punkte, Reihenfolge, Ton)? Trifft es den Skill (Abweichungen bei Aufbau, Tempo,
   Bildfolge, Aussehen)? Je Szene ist höchstens eine Nachbesserung erlaubt.
5. Das Video wird zusammengefügt. Befund, Zahl der Aufrufe und Dauer stehen im Protokoll des Laufs und in Kurzform im
   Werkbuch.

Ergebnis in Stufe 2: Video, Protokoll und Befund in einem Arbeitsordner am PC. Kein Eintrag in der
Marketing-Datenbank, kein Pult, keine Notiz nach Rowboat.

### Geteiltes Gedächtnis

Das Gedächtnis von Hermes ist je Profil getrennt und zu klein. Geteilt wird deshalb über drei Dinge:
- den gemeinsamen Skill-Ordner. Alle Profile lesen, nur `video-skill-macher` schreibt, und nur mit Freigabe. Hermes
  schützt einen eingebundenen Skill-Ordner nicht selbst vor Schreiben; `video-regie` und `video-pruefer` bekommen
  deshalb das Werkzeug zum Ändern von Skills nicht.
- den Stand eines Laufs (wer hat in diesem Video was gemacht): beim Werkzeug-Server im Arbeitsordner des Laufs. Ob
  dafür das Aufgabenbrett von Hermes taugt, zeigt Stufe 0. Es wäre der eingebaute Weg für „wer hat was gemacht“,
  kostet aber zusätzliche Aufrufe.
- ein **Werkbuch** in der Skill-Ablage für das, was über Läufe hinweg gilt: je Marke und je Skill kurze Einträge in
  fester Form (Lauf, Skill, was der Prüfer bemängelte, Urteil des Betreibers). Gelesen und geschrieben wird es nur
  über die beiden Werkzeuge.

Das eingebaute Gedächtnis der Profile bleibt aus, damit nichts an zwei Stellen steht.

## Bewegtbild (Higgsfield)

- Der Skill nennt Stellen und ein Rezept für den Auftragstext (Motivart, Kamerafahrt, Stimmung), nie ein Motiv aus dem
  Vorbild.
- `video-regie` schlägt an diesen Stellen einen Clip vor. Der Betreiber sieht Auftragstext und Preis und gibt je Clip
  frei oder nicht. Ohne Freigabe steht dort eine Blende.
- Die Werkbank bleibt bei ihrem festen „aus“. Der Hermes-Weg nutzt die vorhandene Hülle um das Higgsfield-Programm,
  aber eine eigene Vorschlagsliste.
- Offen ist, ob Personen und Orte über mehrere Clips gleich aussehen. Das zeigt Stufe 3.

## Was ein Lauf kostet

Alle Zahlen zu Modellaufrufen sind Schätzungen. Stufe 0 und der erste Lauf jeder Stufe messen sie.

| Lauf | Modellaufrufe (Opus, Abo) | Sonst |
| --- | --- | --- |
| Skill aus einem Vorbild | geschätzt 5 bis 15 | Laura lokal; Probe-Folien ohne Modell und ohne Ton |
| Video mit 12 Szenen, Hermes-Weg | geschätzt 40 bis 80 (Regie und Prüfer) | ElevenLabs: 12 Szenen wie heute; Higgsfield: je freigegebenem Clip Credits |
| Dasselbe Video, heutige Werkbank | wenige (ein Aufruf je Block von 10 Szenen plus Nachfragen; Deckel 20) | ElevenLabs: 12 Szenen |

Deckel (Betreiber, 16.12., „großzügiger“): Probe in Stufe 0 bis 20 Aufrufe; Skill-Macher 40 je Lauf; Regie 16 plus
10 je Szene; Prüfer 4 plus 2 je Szene. Ein Video mit 12 Szenen also höchstens 164 Aufrufe. Jeder echte Lauf mit
ElevenLabs braucht das Ja des Betreibers. Ein Higgsfield-Clip wird erst nach seinem Klick je Clip bestellt; das bleibt
so, bis er etwas anderes sagt.

## Stufen

- **Stufe 0, Probe:** ein Hermes-Profil mit Opus und einem einzigen harmlosen Werkzeug über einen eigenen Abo-Zugang
  mit Werkzeugaufrufen. Gemessen wird: Kommt der Werkzeugaufruf an, wie lange dauert eine Runde, bucht das Budget
  richtig, und läuft das Aufgabenbrett von Hermes über diesen Zugang. Scheitert der Werkzeugaufruf, wird Weg C neu
  bewertet (zurück zu Weg B), bevor mehr gebaut wird.
- **Stufe 1, Skills:** Skill-Form, Schema, Prüfung, Messprogramm mit Laura, Profil `video-skill-macher`, Probe-Folien,
  Freigabe, Zuordnungsdatei. Ergebnis: ein freigegebener Skill aus einem Vorbild des Betreibers.
- **Stufe 2, Regie und Prüfer:** Werkzeug-Server, Profile `video-regie` und `video-pruefer`, Werkbuch. Ergebnis: ein
  Video aus einem vorhandenen Konzept mit einem Skill, daneben dasselbe Konzept aus der Werkbank zum Vergleich.
- **Stufe 3, Bewegtbild:** Vorschläge an den Stellen des Skills, Freigabe je Clip.
- **Stufe 4, Anbindung:** Aufträge, Pult, Marken aus der Datenbank, Rückweg nach Rowboat. Erst nach den Wellen 1b und
  1c und nur über die Koordination, weil es fremde Bereiche berührt.
- Danach entscheidet der Betreiber, ob die heutige Werkbank bleibt.

## Fehlerfälle

- Laura nicht erreichbar oder Auswertung unvollständig (kein Transkript, keine Schnitte): Der Skill-Lauf bricht mit
  einem klaren Satz ab, bevor ein Modell gefragt wird.
- Stilblatt fällt durch die Prüfung oder Probe-Folien laufen über: einmal zurück an den Agenten mit den Fehlersätzen,
  dann bleibt der Skill ein Entwurf mit sichtbarem Grund.
- Abo-Zugang lehnt ab (Budget, Deckel): Der Lauf hält an und meldet das einmal. Nichts wird neu bestellt oder neu
  gesprochen.
- Der Agent ruft ein Werkzeug falsch oder außerhalb der Reihenfolge auf: Das Werkzeug lehnt mit einem Satz ab; der
  Stand des Laufs liegt beim Werkzeug-Server, nicht im Gespräch des Agenten.
- Absturz mitten im Lauf: Der Lauf lässt sich am letzten bestandenen Schritt fortsetzen, weil jeder angenommene Schritt
  im Arbeitsordner steht. Schon gesprochene und gebaute Szenen werden nicht wiederholt.
- Prüfer und Regie widersprechen sich nach der erlaubten Nachbesserung: Das Video wird trotzdem fertig, der Befund
  nennt die offenen Punkte, der Betreiber entscheidet.

## Tests

- Schema und Erlaubnisliste: gültige und ungültige `stil.json` und `stilblatt.css`, darunter `url()`, `@import` und
  fremde Selektoren.
- Messprogramm gegen aufgezeichnete Antworten von Laura (kein laufender Dienst im Test).
- Zuordnung: Reihenfolge, Mandantengrenze, nicht freigegebener Skill.
- Jedes Werkzeug mit eingespritzten Bausteinen: Ablehnung bei durchgefallener Prüfung, Tagesgrenze, gemeinsame
  Sperre, Pfadgrenzen, Fortsetzen nach Abbruch.
- Stilblatt-Hülle: Das HTML ohne Skill ist byte-gleich zum heutigen.
- Keine Tests mit echtem Modell, echtem ElevenLabs oder echtem Higgsfield. Echte Läufe sind Abnahmen mit Ja des
  Betreibers.

## Offene Entscheidungen des Betreibers

1. F1 bestätigen: Stilblatt je Skill, eigene Folienarten später?
2. F2 bestätigen: Bewegtbild nur an einzelnen Stellen?
3. F6 bestätigen: Bei Farbe, Schrift, Logo und Stimme gewinnt die Marke?
4. Erledigt (Entscheidung 9): Deckel großzügig.
5. Welche Vorbild-Videos, und mit welchen Rechten? Eigene Videos sind unkritisch. Bei fremden gilt: nur die Machart.
   Wird vor der ersten Abnahme von Stufe 1 gebraucht.
6. Erledigt (Entscheidung 7): Higgsfield darf an. Offen bleibt, ob der Agent Clips bis zu einer Grenze selbst
   bestellen darf; bis dahin gilt der Klick je Clip.
7. Wer gibt einen Skill frei und wo: am PC in einem Ordner, oder später auf einer Seite? Gebaut wird zuerst der Ordner.
8. Der Umfang ist größer als der erste Auftrag (Skills) und berührt mit Stufe 4 Arbeit anderer Sitzungen. Reihenfolge
   und Zeitpunkt legt die Koordination mit dem Betreiber fest. Dazu gehört jetzt auch das Wieder-Einschalten von
   Higgsfield in der Werkbank.
9. Erledigt (Entscheidung 10): Der Hermes-Weg wartet, die Werkbank bleibt unverändert.

## Dem Bauenden überlassen

- Ort des neuen Codes. Vorschlag: `spaces/video/regie/` mit den Profil-Vorlagen darunter.
- Genaue Feldnamen in `stil.json`, Zahl der Bilder je Szene, Form der Werkbuch-Einträge.
- Ports des Werkzeug-Servers und der Abo-Zugänge (vorher die Portvergabe prüfen).
- Ob der Prüfer ein eigenes Profil ist oder ein von der Regie beauftragter Unteragent. Bedingung in beiden Fällen:
  frisches Gespräch ohne den Verlauf der Regie, eigene Buchung im Budget, feste Form des Befunds.
- Ob die mitgelieferten Hermes-Skills (`hyperframes`, `kanban-video-orchestrator`) als Vorlage dienen. Übernommen wird
  höchstens Text mit Lizenzvermerk, nichts wird ungeprüft eingeschaltet.

## Nachtrag 16.12.: Vorgaben der Koordination

Der Betreiber hat der Koordination am 16.12. das Ziel gegeben, die beteiligten Sitzungen so zu führen, dass am Ende
ein Multi-Agent-System mit den Fähigkeiten der Werkbank Konzepte aus Rowboat je aktiver Marke in Videos übersetzt, über
Skills, „deterministisch“ und im Schub mit gemeinsamer Abnahme. Die Koordination hat daraus Folgendes entschieden. Der
Betreiber kann jede dieser Entscheidungen umwerfen. Wo dieser Nachtrag dem Text oben widerspricht, gilt der Nachtrag.

### Entscheidungen

- K1. F1, F2 und F6 sind angenommen.
- K2. Drei Formate, in dieser Reihenfolge: Erklärvideo, Reel, Podcast.
- K3. Ein **Katalog** hält die Vorbilder. Er nimmt hingelegte Dateien und Adressen an.
- K4. Jeder Skill sagt, **wozu er führt** (welche Art von Video). Ein Konzept kann einen Skill oder eine Art von Video
  nennen.
- K5. **Schub und Sammel-Abnahme sind Pflicht:** mehrere Videos werden zusammen erzeugt, zusammen angesehen und
  bei Bedarf angepasst.
- K6. **Deterministisch** heißt: Der Skill legt Zahl und Reihenfolge der Szenen, Folienart je Szene, Dauer, Tempo und
  Stilblatt fest. Programme prüfen das. Das Modell schreibt nur Text innerhalb dieser Form.
- K7. **Aufteilung** (berichtigt nach dem Wort des Betreibers „Alles bis Bewegtbild“): Diese Arbeit (Zweig
  `cc/video-skills`) liefert die Stufen 0 bis 3 und den Katalog, also auch Werkzeug-Server, Regie und Prüfer. Eine
  zweite Sitzung baut die Anbindung (Stufe 4): Marketing-Agent, Aufträge, Pult, Rückweg, Schub und Sammel-Abnahme.
- K8. Kein ElevenLabs für Test-Videos, bis der Betreiber die Stimme freigibt; der erste gesprochene Lauf über den
  neuen Weg geht vorher über die Koordination. Higgsfield im neuen Weg wie oben: Vorschlag und Preis ja, Bestellung
  nur nach Klick des Betreibers je Clip, in seiner Abwesenheit keine Bestellung und kein Bild-Upload. Der Vergleich
  Vorbild gegen Skill läuft stumm. Test-Skills bleiben Entwurf; freigeben kann nur er, per Befehl.
- K9. Vor jedem echten Lauf wird der Abo-Stand geprüft (Anmeldung vorhanden, heute mindestens eine gelungene
  Buchung, genug freier Speicher).

Am 16.12. nachmittags hat der Betreiber der Koordination weitere Punkte gesagt. Sie sind hier so eingetragen, wie die
Koordination sie weitergegeben hat; wo ein Satz ausgelegt wurde, steht das dabei.

- K10. **Deckel:** 100 Aufrufe je Tag für jeden neuen Video-Agenten (Skill-Macher, Regie, Prüfer). Das ersetzt die
  Werte aus Entscheidung 9 als Tagesgrenze. Die Grenze je Lauf bleibt eine eigene, kleinere Zahl im Werkzeug
  (Auslegung dieser Arbeit: Regie 16 plus 10 je Szene, Prüfer 4 plus 2 je Szene, Skill-Macher 40), damit ein
  einzelner Lauf den Tag nicht aufbraucht.
- K11. **Higgsfield** ist an und wird sparsam genutzt, wie in F2: einzelne Stellen, Vorschlag mit Preis, Bestellung
  nach Klick je Clip.
- K12. **Stimme und Foliensatz wählt der Betreiber auf der Markenseite**, mit Hörprobe für die Stimme. Für diese
  Arbeit heißt das: Stimme und Foliensatz kommen aus dem Setup der Marke, die Werkzeuge holen sie dort ab.
  „Foliensatz“ ist hier ausgelegt als das Stilblatt eines Skills (Auslegung der Koordination und dieser Arbeit).
- K13. **Avatar je Marke**, anlegbar auf der Markenseite und über den Agenten. Bis dahin gilt die heutige Figur für
  alle Marken.
- K14. Das MCP-Paket für Hermes soll dauerhaft in die Hermes-Einrichtung, „aber auch als Paket“, damit man es später
  anders lösen kann. Ausgelegt als: zusätzlich festhalten, welche Pakete in welcher Version dazukommen.
  **Stand 16.12.:** Die Koordination hat es auf das Wort des Betreibers eingerichtet, in ihrer Sitzung. Dazugekommen
  sind neun Pakete: mcp 1.26.0, httpx-sse 0.4.3, jsonschema 4.26.0, jsonschema-specifications 2025.9.1,
  pydantic-settings 2.16.4, pywin32 312, referencing 0.37.0, rpds-py 2026.9.1, sse-starlette 4.0.1. Kein vorhandenes
  Paket wurde geändert; bewusst nicht die Zusatzoption `mcp` von Hermes, weil sie starlette zurückgestuft hätte.
  Bekannter Punkt: Die Pakete stehen nicht im Beleg von `uv tool`; ein späteres `uv tool upgrade` oder
  `uv tool install` kann sie wieder entfernen. Dann meldet der Vorab-Schritt der Probe „mcp-paket fehlt“, und die neun
  Pakete sind neu einzurichten. Rückweg: genau diese neun Namen wieder entfernen.
  Nachgeprüft ohne Modell: Hermes lädt im Wegwerf-Ordner den Probe-Server und nennt das Werkzeug `probe_echo`
  (verbunden in 0,1 s).

### Was die Marke vorgibt, und wo es abgeholt wird

Der Entwurf „Video-Setup je Marke“ (eigene Arbeit, Zweig `cc/video-setup-marke`) macht Rahmen, Figur, Stimme, Bild- und
Code-Ordner und den Standard-Skill je Format zu Einstellungen der Marke und sieht dafür eine Stelle zum Abholen vor:
eine Route der API, die das Setup einer Marke ohne Werk liefert, und ein Modul am PC, das daraus alle Werte für ein
Video macht. Diese Arbeit baut darauf, sobald es das gibt:

- Das Werkzeug `auftrag_lesen` ruft dieses Modul. Die Marke setzt das Werkzeug aus dem Lauf, nie aus dem Text des
  Modells.
- Bis das Setup gebaut ist, liest dieselbe Stelle im Werkzeug die heutigen Quellen (Markenprofil, Vorgaben des
  Rechners, `zuordnung.json`). Der Wechsel ist eine Änderung an einer Stelle.
- Die letzte Stufe der Zuordnung („Standard-Skill der Marke für das Format“) liest dann das Feld `skills` des Setups
  statt `zuordnung.json`.
- **Foliensatz:** Diese Arbeit braucht dafür ein Feld mehr im Setup, `foliensatz` (Name eines freigegebenen Skills,
  dessen Stilblatt gilt). Reihenfolge für das Stilblatt: Auftrag, dann `foliensatz` der Marke, dann das Stilblatt des
  zugeordneten Skills, dann das heutige Aussehen. Die Form (Bauplan) kommt immer vom zugeordneten Skill; die Marke
  tauscht nur das Aussehen. F6 gilt weiter: Farbe, Schrift und Logo der Marke gewinnen auch gegen einen gewählten
  Foliensatz. Damit die Markenseite Foliensätze anbieten kann, meldet der PC der API die Namen der freigegebenen
  Skills mit Format und `fuehrt_zu`, so wie heute die Stimmen. Nie Inhalte. Form der Meldung (abgestimmt, 16.12.
  um die Marke erweitert): je Skill genau `name`, `format`, `fuehrt_zu` als ein Text (der Satz, höchstens 200
  Zeichen) und `mandant` (`allgemein` für einen Haus-Skill oder die Kennung der Marke, klein geschrieben, nur ASCII;
  Pflichtfeld). Eine Meldung für alle Marken ersetzt die ganze Liste, ein ungültiger Eintrag lehnt die ganze Meldung
  ab, höchstens 100 Skills. Skill-Namen sind über alle Marken eindeutig (ein Ordner je Name).
- **Wer was sieht (Vorgabe der Koordination, 16.12.):** Eine Marke sieht und setzt nur eigene Skills und Haus-Skills;
  gefiltert und geprüft wird in der Datenbank der Arbeit am Setup. Ein Skill ohne Marke (`allgemein`) ist der einzige
  Weg zu „für alle“. Die Marke in der Meldung kommt aus dem Freigabe-Register `freigaben.json` der Ablage: Es ist
  die Marke (oder `allgemein`), für die der Betreiber den Skill mit seinem Befehl im Terminal freigibt
  (`freigabe_befehl freigeben <skill> --mandant <marke>`, gespeichert klein geschrieben). Sie kommt nicht aus
  `herkunft.json` (nur Auskunft, für welche Marke der Entwurf entstand), wird nicht von Hand gesetzt und kommt nie
  aus `SKILL.md`, `stil.json` oder `stilblatt.css`, die ein Modell schreibt. Die Markengrenze der
  Zuordnung (Skill einer Marke ist für keine andere erreichbar) bleibt davon unabhängig bestehen; die Meldung ist nur
  die Anzeige.
- Abgestimmt mit der Arbeit am Setup (16.12.): `foliensatz` trägt entweder einen Wert des Hauses (`standard`,
  `erklaer`) oder den Namen eines freigegebenen Skills. Ein Wert des Hauses heißt für diesen Weg „die Marke gibt kein
  Stilblatt vor“. `standard` und `erklaer` sind deshalb als Skill-Namen gesperrt. Skill-Namen: Kleinbuchstaben,
  Ziffern, Bindestrich, Unterstrich, höchstens 40 Zeichen, erstes Zeichen Buchstabe oder Ziffer. Das Melden der
  freigegebenen Skills übernimmt diese Arbeit. Zeigt `foliensatz` oder `skills` auf einen Skill, den es nicht mehr
  gibt oder der nicht freigegeben ist, gilt das als „nicht vorgegeben“ und steht im Bericht des Laufs.
- **Stimme:** Reihenfolge wie im Setup-Entwurf (Szene, Video, Setup, Markenprofil, `standard`). Ein Skill nennt keine
  Stimme.
- **Avatar über den Agenten:** Die Regie bekommt ein Werkzeug `figur_vorschlagen`. Es legt einen Vorschlag für eine
  Figur der Marke ab (Beschreibung, wozu, geschätzter Preis) und bestellt nichts. Erzeugt oder hochgeladen wird eine
  Figur erst nach Klick des Betreibers, über den Weg des Setup-Entwurfs. Das Werkzeug gehört zu Stufe 3.
- **Namen auf der Seite des Setups** (von der Arbeit am Setup so geplant, am 16.12. noch nicht gebaut; gilt erst mit
  ihrem Commit): Modul `spaces.marketing.claw.video_setup` mit `holen(api, schluessel, mandant)` (Setup einer Marke
  ohne Werk, `None` bei jedem Fehler), `werte(werk)` (liefert `foliensatz`, `foliensatz_art` `vorgabe`, `haus` oder
  `skill`, `figur`, `stimme`, `bild_ordner`, `code_ordner`, `skills` je Format, `hinweise`),
  `foliensaetze_melden(api, schluessel, saetze)` und `figur_vorschlagen(api, schluessel, mandant, beschreibung, wozu,
  preis_hinweis)`. Ob es einen als Foliensatz gewählten Skill noch gibt, weiß nur diese Arbeit: Fehlt er, gilt „nicht
  vorgegeben“. `rahmen` gilt nur für die Werkbank.

### Was sich am Skill ändert

`stil.json` bekommt drei Dinge dazu, und zwei Abschnitte werden vom Beschreiben zum Vorschreiben:

| Feld | Inhalt |
| --- | --- |
| `format` | `erklaervideo`, `reel` oder `podcast` |
| `fuehrt_zu` | `art` (kurzer fester Name der Videoart, z. B. `produkt-erklaerung`, für die Zuordnung) und `satz`, was dabei herauskommt (10 bis 200 Zeichen; nur er geht an die Markenseite) |
| `bauplan` | die feste Form: Liste der Szenen in Reihenfolge, je Szene Rolle im Aufbau, Folienart, Dauer in Sekunden, Wortzahl (Spanne), Übergang, Bewegtbild-Stelle ja oder nein |

`aufbau`, `tempo` und `bildfolge` bleiben als Messwerte des Vorbilds stehen (mit Herkunft). Verbindlich ist der
`bauplan`. Er wird aus den Messwerten abgeleitet und auf das gebracht, was die Bausteine können (neun Folienarten,
Szenen zwischen den Längengrenzen der Schreibvorgabe).

Länge des Videos: Der `bauplan` gilt für eine Ziel-Länge. Weicht der Auftrag davon ab, skaliert ein Programm die
Szenenzahl nach einer festen Regel im Skill (welche Rollen sich wiederholen dürfen). Das Modell entscheidet das nicht.

Für `reel` und `podcast` gilt dieselbe Ordner-Form mit eigener Art von `bauplan`. Sie wird beim jeweiligen Format aus
dem vorhandenen Weg abgeleitet (Reels und Podcast im Marketing-Space). Diese Wege sind für diesen Entwurf noch nicht
gelesen.

### Zuordnung (ersetzt die Reihenfolge oben)

1. Der Auftrag nennt einen Skill.
2. Das Konzept nennt einen Skill.
3. Das Konzept nennt eine Art von Video: Es gilt der freigegebene Skill der Marke mit dieser `fuehrt_zu.art`, sonst der
   allgemeine mit dieser Art.
4. Ein Muster auf dem Konzeptnamen.
5. Der Standard-Skill der Marke für das Format.
6. Keiner.

Gibt es bei 3 mehr als einen Treffer, ist das ein Fehler mit klarem Satz und keine stille Wahl.

### Deterministisch: wie es gemessen wird

- `bauplan_fuer(auftrag, skill)` ist ein reines Programm ohne Modell, ohne Zeit, ohne Zufall.
- Test: derselbe Auftrag mit demselben Skill ergibt zweimal denselben Bauplan (Szenenzahl, Reihenfolge, Folienart,
  Dauer, Übergänge), Byte für Byte.
- Jede vom Modell geschriebene Szene wird gegen ihren Platz im Bauplan geprüft (Folienart, Wortzahl in der Spanne).
  Abweichung heißt Ablehnung, nicht Anpassung des Plans.
- Nicht deterministisch bleibt der Wortlaut. Das ist gewollt und steht so im Bericht eines Laufs.

### Stilblatt: zwei Stufen der Prüfung (Vorgabe der Koordination, 16.12.)

Das Stilblatt eines Skills schreibt später ein Modell nach einem fremden Video. Es ist fremde Eingabe.

1. **Textprüfung** (Erlaubnislisten für Eigenschaften, Funktionen, Wörter, Elemente, Klassen, dazu eine
   Kontrast-Rechnung auf den Farbvariablen). Grundsatz: lieber enger erlauben als genauer rechnen, und wo das nicht
   reicht, die Funktion streichen statt begrenzen. Stand nach drei Prüfrunden und einer Streich-Runde (16.12.):
   Zeitkurven nur aus einer festen Liste benannter Kurven; Einblendungen laufen einmal vorwärts und haben nur einen
   Startzustand (ein Schritt `from`), Deckkraft und Verschiebung gibt es nur dort; keine Pseudo-Elemente, kein
   Drehen, keine Geschwister-Selektoren; Farben nur über die Farbvariablen der Marke; keine Schatten, keine
   Rahmenbreite oder Rahmenart außer „kein Rahmen“, kein Schriftwechsel; die Elemente des Marken-Rahmens und die
   Szenen-Hüllen darf ein Stilblatt nicht direkt ansprechen. Die Textprüfung ist damit geschlossen, als Vorfilter
   und nicht als Sperre: Jede der drei Prüfrunden fand wieder ein Stilblatt, das Text verdeckt oder abschneidet.
   Es gibt keine weitere Textrunde; neue Umgehungen sucht die Abnahme der Bildprüfung.
   Eine Ausnahme ist gemessen (16.12., Messskript im Browser an lokalen Probe-Seiten): Was ein Element über
   seinen Kasten hinaus malt oder wie es das Gemalte verändert (Schlagschatten, Umriss, Textschatten, Filter,
   Masken, Mischmodi, Pseudo-Elemente), sieht die Bildprüfung nicht. Für diese Klasse ist die Erlaubnisliste der
   Eigenschaften die Sperre. Sie ist per Test als genaue Menge festgehalten; eine neue Eigenschaft kommt erst
   hinein, wenn die Bildprüfung ihre Wirkung sieht.
2. **Bildprüfung** an den gerenderten Probe-Folien, ohne Modell und ohne Dienst: Jede der neun Folienarten wird in
   jedem der drei Layouts, zwischen denen echte Videos je Szene wechseln, mit und ohne Stilblatt gerendert
   (27 Folien, 54 kurze Clips), im Endzustand der Einblendung. Jede Regel des Stilblatts muss dabei auf mindestens
   einer Probe-Folie etwas treffen; eine Regel, die nur einen nicht gerenderten Zustand anspricht, ist nicht
   gemessen und lässt die Probe scheitern. Dasselbe gilt für eine Regel, die einen Zustand nennt, den echte
   Szenen auch auf anderen Folienarten tragen als die Probe (heute: die langsame Kamerafahrt bei langer
   Standzeit), und für eine Regel mit einem Kommentar mitten im Selektor (der Browser liest sie anders als die
   Textprüfung). Ein Test ohne Render vergleicht dafür die Klassen echter Szenen-Seiten mit denen der Probe. Ein Programm misst: der Marken-Rahmen ist gleich
   (Pixelvergleich mit kleiner Toleranz, dazu Lage und Aussehen jedes Rahmen-Elements); jeder Text liegt ganz im
   Bild und wird von nichts überdeckt; der Kontrast von Text zu seinem Hintergrund liegt über der Grenze, die
   Deckkraft eingerechnet. Verglichen wird jedes Element mit sich selbst, in derselben Seite einmal mit
   abgeschaltetem und einmal mit eingeschaltetem Stilblatt: Ein Befund zählt, wenn der Skill ein Element schlechter
   macht. So verdeckt etwas, das schon ohne Stilblatt auffällt (ein Hinweis, kein Fehler des Skills), keinen Befund
   des Skills.
3. **Sperre:** Das Ergebnis der Bildprüfung liegt mit einer Prüfsumme über `SKILL.md`, `stil.json` und
   `stilblatt.css` und mit Prüfsummen dessen, womit gemessen wurde (Messskript, Probe-Inhalte, alles, was die
   Seite baut: Vorlagen und Stildateien der Werkbank, ihr Seitenbau, die Hülle; dazu die Werte der Marke), in der
   Wurzel der Ablage unter `bildpruefung/<skill-name>/`, nicht im Skill-Ordner. Ändert sich eines davon, ist das
   Ergebnis veraltet und die Probe läuft neu. Die
   Prüfsumme lässt sich aus den drei Dateien ausrechnen, ein Ergebnis im Skill-Ordner könnte also jemand von Hand
   schreiben und mitliefern. Was im Skill-Ordner liegt, liest die Sperre nie. Ein Skill ist nur nutzbar, wenn
   ein bestandenes Ergebnis zu genau dieser Prüfsumme vorliegt, gleich was die Textprüfung sagt. Wird eine der
   drei Dateien geändert, gilt das Ergebnis nicht mehr.
   **Nichts, was das Bild verändert, ohne bestandene Bildprüfung** (Entscheidung der Koordination, 16.12.): Das
   gilt auch für einen Skill ohne Stilblatt. Wo der Marke ein gültiger Wert fehlt, und ohne Marke immer, setzt
   der Skill über seine Ersatzwerte Akzentfarbe, beide Schriften und hell oder dunkel; das verändert das Bild.
   Ausgenommen ist nur ein Skill, der für genau diese Marke nichts ändert: kein Stilblatt und kein greifender
   Ersatzwert. Die Sperre rechnet das mit denselben Werten aus, mit denen gerendert wird, nicht aus einer
   Angabe im Skill. Die Wirkung der Ersatzwerte zählt als Wirkung des Skills: Die Probe rendert dann je Folie
   zusätzlich die Marke ohne den Skill, und „vorbestehend“ ist nur, was dieser Render schon zeigt und was das
   Bild nicht verändert. Was sich nicht messen lässt (ein Befund derselben Art auf einer Folie, die sich
   verändert hat), ist ein Fehler.
4. Danach erst kommt die Freigabe des Betreibers je Skill. Sie ist nicht die einzige Sperre gegen ein unlesbares oder
   verdecktes Bild, und sie geht nur, wenn die Bildprüfung für genau diese Fassung bestanden ist.
5. **Je Marke** (Entscheidung der Koordination, 16.12.; der Betreiber kann sie umdrehen): Der Kontrast hängt an den
   Farben der Marke. Die Freigabe bleibt je Skill und Fassung, der Betreiber gibt die Machart einmal frei. Das
   Ergebnis der Bildprüfung gilt dagegen je Marke: Es liegt unter `bildpruefung/<skill-name>/<marke>/`, gilt nur
   für die Marke, mit der gerendert wurde, und nur solange die Prüfsumme der Werte dieser Marke stimmt. Ändert
   jemand die Farben der Marke, ist es veraltet. Vor der Freigabe sieht der Betreiber, für welche Marken ein
   bestandenes Ergebnis vorliegt und für welche nicht; die Freigabe verlangt mindestens eines.
6. **Feste Regel für Stufe 2, kein Hinweis:** Die Regie verwendet einen Skill für eine Marke nur, wenn für genau
   diese Marke ein bestandenes, nicht veraltetes Ergebnis vorliegt (geprüft mit der Prüfsumme der heutigen Werte
   der Marke; die Werte gehören immer zur Frage, ohne sie gibt es kein passendes Ergebnis). Fehlt es, rendert sie
   erst die Probe für diese Marke (je Marke und Skill einmal 54 kurze Clips ohne
   Ton, ohne Modell, ohne bezahlten Aufruf). Fällt die Probe durch, wird der Skill für diese Marke nicht verwendet,
   und der Auftrag meldet den Grund mit Folie und Befund; die Regie weicht nicht still auf einen anderen Skill aus.
   Tests in Stufe 2: Ergebnis fehlt → Probe läuft, dann erst das Video; Probe fällt durch → Auftrag endet mit dem
   Satz der Folie, kein anderer Skill; Werte der Marke geändert → Probe läuft neu; Ergebnis einer anderen Marke
   zählt nicht.
7. **Bekannte Grenze der Probe (16.12.):** Folien mit Bild oder mit großer Figur haben einen schmaleren Inhalt
   und werden in der Probe nicht gerendert. Ein Stilblatt kann diese Zustände nicht gezielt ansprechen (die
   Regel träfe keine Probe-Folie), aber seine übrigen Regeln wirken auch dort, ungemessen. Dasselbe gilt für
   Überlagerungen, die nur echte Seiten tragen (Karte „Mehr dazu“, Logo ohne Erklär-Rahmen). Darum ist
   gestrichen, was Text in Ruhe verschiebt (Ausrichtung) oder in der Zeit (eigene Dauer und Verzögerung):
   Übrig bleiben Farbe, runde Ecken, kein Rahmen, Schrägschrift, Unterstreichung und die Art der Einblendung;
   Deckkraft und Farbe sind gemessen. Ausrichtung und eigene Zeiten kommen erst zurück, wenn die Probe Bild,
   Figur, Karte und Logo zeigt und das Messskript den Ablauf sieht; das sind mehr Clips und Probe-Dateien, und
   das entscheidet die Koordination mit dem Betreiber.

### Freigabe per Befehl (Vorgabe der Koordination, 16.12.; ändert, was der Betreiber bisher kannte)

Bisher hieß es: „Der Betreiber setzt im Herkunftsblatt den Stand `freigegeben`.“ Das gilt nicht mehr. Die Freigabe
ist die eine Sperre, die der Betreiber selbst hält; sie soll genau das decken, was er gesehen hat.

- Die Freigabe steht in `freigaben.json` in der Wurzel der Ablage, nicht im Skill-Ordner: je Skill der Name, die
  Marke (oder `allgemein` für alle Marken), das Datum und eine Prüfsumme. Ein von woanders kopierter Skill-Ordner
  bringt deshalb keine Freigabe mit, gleich was in seinem Herkunftsblatt steht.
- Die Prüfsumme deckt alles, was das Ergebnis bestimmt: `SKILL.md` (die Anleitung an das Modell), `stil.json` (Aufbau
  und Aussehen) und `stilblatt.css`. Wird eine davon geändert, auch um ein Zeichen, oder liegt eine fremde Datei im
  Ordner, gilt die Freigabe nicht mehr. Dieselbe Prüfsumme bindet das Ergebnis der Bildprüfung; fehlt es oder ist es
  nicht bestanden, gilt die Freigabe ebenfalls nicht.
- Ein Skill, dessen Freigabe nicht mehr gilt, zählt als Entwurf, steht mit einem klaren Satz in der Liste und wird
  nicht mehr zugeordnet. Es gibt kein stilles Weiterverwenden.
- Der Betreiber tippt keine Prüfsumme. Er führt im Terminal einen Befehl aus („Skill X für Marke Y freigeben“,
  „Freigabe zurücknehmen“, „Liste“). Der Befehl zeigt, was freigegeben wird (Name, wozu der Skill führt, Marke,
  Aufbau, Ergebnis der Bildprüfung, Ort der Probe-Bilder), und schreibt erst nach der getippten Antwort `ja`. Er läuft
  nur an einem Terminal und hat keinen Schalter, der die Rückfrage überspringt.
- Kein Agent und kein Dienst ruft diesen Befehl, und kein anderes Programmteil schreibt die Datei. Der Skill-Macher
  schreibt nur Entwürfe in den Ordner des Skills; die Werkzeuge der Regie bekommen keinen Schreibweg in die Wurzel der
  Ablage (Test dafür in Stufe 2).
- „Für alle Marken“ gibt es nur als Freigabe für `allgemein`. Die Marke kommt aus der Freigabe, nie aus einer Datei,
  die ein Modell schreibt.
- Für Probeläufe des Betreibers mit einem Entwurf (ausdrücklich eingeschaltet) gilt ersatzweise die Marke aus dem
  Herkunftsblatt; die Bildprüfung muss auch dann bestanden sein. Drei Grenzen, damit das keine Hintertür wird
  (Vorgabe der Koordination, 16.12.): Einschalten kann den Probelauf nur der Betreiber, kein Agent, kein Modell und
  kein Werkzeug der Regie. Die Marke des Auftrags muss zur Marke im Herkunftsblatt passen, oder der Entwurf ist
  `allgemein`. Was ein Probelauf erzeugt, ist als Probe gekennzeichnet (Dateiname und Auskunft zum Video) und geht
  nicht in die Abnahme für eine Veröffentlichung.

Die Datei heißt `freigaben.json` und liegt neben `zuordnung.json`, nicht als Abschnitt darin: `zuordnung.json` pflegt
der Betreiber von Hand, `freigaben.json` schreibt nur der Befehl. So überschreibt der Befehl nie etwas von Hand
Gepflegtes.

Offen bis zum ersten echten Lauf: ob der Renderer das Prüfskript in der Seite ausführt, und wie lange eine Folie
braucht. Trägt das Skript nicht, bleibt der Pixelvergleich des Rahmens; die beiden anderen Messungen sind dann eine
Bedingung vor der ersten Freigabe eines Skills.

#### Was ein Skill derzeit nicht gestalten kann

Für den Betreiber, zum Ansehen an den ersten Test-Videos. Stand nach der letzten Runde an der Textprüfung (16.12.).

**Was die Textprüfung ist und was nicht.** Die Textprüfung hält fest, was nachlädt, was den Marken-Rahmen anfasst und
was grob gegen die Regeln ist. Ob Text lesbar und im Bild bleibt, entscheidet allein die Bildprüfung. Drei Prüfrunden
haben jedes Mal Stilblätter gefunden, die den Text bestanden und trotzdem Text verdeckten oder abschnitten; deshalb
ist die Textprüfung ein Vorfilter und keine Sperre. Kein Skill, der das Bild verändert (mit Stilblatt oder über
seine Ersatzwerte), ist nutzbar, auch nicht im Probelauf, ohne bestandene Bildprüfung für genau diese Fassung
und Marke.

| Das geht nicht | Warum gesperrt | Was stattdessen geht |
| --- | --- | --- |
| Zierbalken, Punkte, Flächen als eigene Elemente | konnten Firmenname und Logo verdecken | die Farbe einer Linie, die die Werkbank schon zeichnet |
| Rahmen hinzufügen, verbreitern oder in der Art ändern | sprengten die eingepasste Höhe; Text lief unter den Rahmen der Marke und aus dem Bild | Rahmenfarbe ändern, einen Rahmen ganz wegnehmen, Ecken runden |
| Schatten jeder Art | ein Schatten in Grundfarbe löschte die Zeile darüber | nichts |
| Schriftart oder Schriftgewicht wechseln | sprengt die Zeilenrechnung der Werkbank | kursiv; sonst die Schriften der Marke, wie die Werkbank sie setzt |
| Bewegungen mit Zwischenstationen oder einem anderen Endzustand | Text blieb verschoben, vergrößert oder unsichtbar stehen | Einblendung aus einem unsichtbaren Startzustand in den normalen Zustand, höchstens 0,4 Sekunden, im Takt der Werkbank; der Anfang wird gehalten, bis der Takt kommt |
| Wiederholte, rückwärts laufende oder federnde Bewegungen | machten den Startzustand dauerhaft oder schossen über das Bild hinaus | eine Einblendung, einmal, mit einer der fünf festen Zeitkurven |
| Drehen | Text lief aus dem Bild | im Startzustand verschieben bis 120 Pixel und einmal vergrößern oder verkleinern |
| Eigene Farben | die Marke gewinnt bei Farbe; der Kontrast muss berechenbar sein | die Farben der Marke über ihre Farbvariablen |
| Hintergründe fern der Grundfarbe, halb durchsichtige Flächen, Verläufe, Bilder | Text darauf wurde unlesbar oder der Kontrast war nicht bestimmbar | Hintergrund in einer Farbe der Marke, auf der alle Textfarben den Kontrast 4,5 halten |
| Halbe Deckkraft an Elementen | summierte sich über verschachtelte Elemente bis zur Unsichtbarkeit | Deckkraft nur im Startzustand einer Einblendung |
| Größen, Abstände, Position, Anordnung der Elemente | alles, was die Fläche eines Elements ändert, kann Text aus dem Bild schieben | nichts (die Ausrichtung ist seit dem 16.12. ebenfalls gestrichen, siehe unten) |
| Die Elemente des Marken-Rahmens verändern (Schild, Stufen-Anzeige, Figur, Leuchtlinie, Fortschritt) | Rahmen und Marke gehören nicht dem Skill | Gestaltung der Inhalts-Elemente der neun Folienarten |
| Vollbild-Vorlagen der Mischform verlangen (Bildszene, Avatar, Clip-Szene; Stand 22.12.) | die Werkbank sperrt sie für das Textmodell, und die Probe misst sie nicht | die neun übrigen Folienarten |
| Eigene Schriften, Bilder oder Dateien laden | nichts wird nachgeladen | die Schriften aus dem festen Register |

**Was ein Stilblatt nach dieser Runde noch kann:**
- Ecken runden und Rahmen der Werkbank wegnehmen oder umfärben.
- Die Farben der Marke anders verteilen: Text-, Flächen- und Linienfarbe je Element, solange der Kontrast hält.
- Die Art der Einblendung bestimmen: von wo, wie weit, wie groß, mit welcher Zeitkurve. Die Zeiten gibt die
  Werkbank vor: höchstens 0,4 s Dauer, und der Beginn folgt ihrem Takt. Jede Einblendung beginnt unsichtbar,
  denn ein Element, das auf seinen Takt wartet, zeigt so lange ihren Anfang. Und sie hält diesen Anfang, bis
  der Takt kommt (Fülle nur `both` oder `backwards`), sonst wäre das Element vorher kurz sichtbar.
- Text kursiv setzen, unterstreichen.

Nicht mehr dabei (16.12., nach der Prüfung der Bildprüfung): Text und Inhalt ausrichten und eigene Zeiten für
Einblendungen. Beides hängt an Dingen, die die Probe nicht zeigt (Karte „Mehr dazu“, Logo, Figur, Bilder; der
zeitliche Ablauf einer Szene), und ließe sich deshalb nicht messen.

**Ehrliche Einordnung.** Das ist Feinschliff, kein eigenes Aussehen. Was ein Vorbild-Video erkennbar macht (Aufbau,
Folienarten und ihre Reihenfolge, Länge und Tempo der Szenen), kommt aus dem Bauplan des Skills (`stil.json`); Farbe,
Schrift, Logo und Stimme kommen von der Marke. Für die ersten Skills trägt das Stilblatt wenig bei. Mehr Freiheit
(Schatten, Rahmen, Schriftwechsel, Zierelemente) kommt nur über die Bildprüfung zurück, wenn sie im echten Lauf
bewiesen hat, dass sie Verdecken und Abschneiden fängt, und nur auf das Wort des Betreibers.

Welche der vier zuletzt gefundenen Umgehungen welche Stufe fängt: Schatten über der Zeile darüber, dicke Rahmen und
Schriftwechsel scheitern jetzt an der Textprüfung (Testfälle dort). Eine Skill-Einblendung auf Agenda-Punkten, die die
blasse Grund-Deckkraft der Werkbank stehen lässt, besteht die Textprüfung weiter und ist Pflicht-Gegenprobe der
Bildprüfung in der Abnahme.

Dazu eine Regel, die kein Aussehen betrifft, aber auffallen wird: Ein freigegebener Skill lässt sich nicht nachbessern,
ohne neu freigegeben zu werden. Jede Änderung an Anleitung, Aufbau oder Stilblatt macht ihn wieder zum Entwurf.

Die genaue Liste des Erlaubten steht im Bericht zur Aufgabe 2 („Was ein Stilblatt darf“) und kommt mit Aufgabe 12 in
die Beschreibung des Pakets.

### Katalog

```
<Skill-Ablage>/katalog/<kuerzel>/
  quelle.json     Herkunft (Datei oder Adresse), Format, geholt am, Rechte-Vermerk, Stand der Auswertung
  video.<endung>  das Vorbild, nur lokal
  messung.json    Messwerte aus Lauras Daten (Szenenlängen, Schnitte, Wörter je Minute)
  bilder/         Standbilder je Szene, nur lokal
```

- Das Kürzel ist neutral: Vorsatz des Formats und laufende Nummer, `erklaer-001`, `reel-001`, `podcast-001`. Namen,
  Titel und Kanäle der Vorbilder stehen nur in `quelle.json` am PC und nie in einem Repository.
- Hingelegte Dateien: Der Betreiber kann ein Vorbild selbst in einen schon angelegten Ordner `<kuerzel>/` legen. Fehlt
  dann die `quelle.json`, listet der Katalog den Ordner als „ohne quelle“; ein eigener Schritt schreibt sie mit dem
  Rechte-Vermerk des Betreibers. Nichts wird umbenannt. (Stand 16.12.: Die Ordner `erklaer-001` bis `erklaer-004`
  sind angelegt und leer; das Laden der vier Vorbilder aus dem Netz ist gescheitert und wird nicht umgangen.
  Stand 22.12.: `erklaer-001` und `erklaer-002` sind mit Ja des Betreibers geladen und gemessen, siehe unten.)
- Übernommen wird die Machart, nie der Inhalt (Anti-Ziel oben).
- Das Holen aus einer Adresse ist ein eigener, austauschbarer Schritt. Jeder Download braucht das Ja des Betreibers,
  ebenso ein Werkzeug, das dafür erst eingerichtet werden müsste. Ohne beides arbeitet der Katalog mit hingelegten
  Dateien.
- Vergleich Vorbild gegen Skill, stumm: Messwerte des Vorbilds neben dem Bauplan, Standbilder neben den Probe-Folien.

### Schnittstelle für die zweite Sitzung

Fest sind nach Stufe 1: der Skill-Ordner mit `SKILL.md`, `stil.json` (mit Schema-Datei im Repository),
`stilblatt.css`, `herkunft.json` (nur Auskunft), dazu `zuordnung.json`, `freigaben.json` und der Ordner
`bildpruefung/` in der Skill-Ablage. Als Programm-Schnittstelle: Skill laden und prüfen, zuordnen, `bauplan_fuer`, Stilblatt in das HTML
einer Szene setzen. Die genauen Namen und Signaturen stehen im Bauplan von Stufe 1 und danach in einer README neben
dem Code.

### Stufen (ersetzt die Liste oben für diese Arbeit)

- Stufe 0, Probe: unverändert, in dieser Arbeit.
- Stufe 1, Skills und Katalog: in dieser Arbeit, zuerst für das Erklärvideo.
- Stufe 2, Werkzeug-Server, Regie und Prüfer (mit „neuer Weg wartet“): in dieser Arbeit.
- Stufe 3, Bewegtbild als Vorschlag mit Freigabe je Clip: in dieser Arbeit.
- Stufe 4, Anbindung mit Schub und Sammel-Abnahme: zweite Sitzung.
- Reel und Podcast: nach dem Erklärvideo, Reihenfolge und Sitzung legt die Koordination fest.

## Ergebnis Stufe 1 (ohne Modell), 22.12.

### Bildprüfung (Abnahme A3, 17.12., Prüf-Version 8)

Bestanden wie gefordert, echt gerendert: Der Muster-Skill besteht allgemein und mit Marke, erlaubte Textfarben und
Gestaltung ebenso. Verdeckter Text, dicke Rahmen, blasse Agenda-Punkte und ein veränderter Rahmen fallen durch.
Schrift, die die Zeilenrechnung sprengt, fängt schon die Textprüfung. Ein Skill kann die Schriftart nicht ändern, die
Werkbank lädt nur normale Schnitte. Knappe Kästen und schwacher Kontrast auf den Grundfolien kommen aus der Werkbank
selbst und werden nur als Hinweis gemeldet.

### Messlauf (Abnahme A2, 22.12.)

Zwei eigene Erklärvideos, 1080p, 30 Bilder je Sekunde, Laura am PC in einem eigenen Arbeitsordner, Spracherkennung auf
dem Prozessor, ohne Abo-Aufruf.

| Eintrag | Dauer | Abschnitte | Schnitte je Minute | Wörter je Minute | Standbilder | Messzeit |
|---|---|---|---|---|---|---|
| `erklaer-001` | 484,87 s | 17 | 1,98 | 135,5 | 51 | 244 s |
| `erklaer-002` | 323,67 s | 43 | 7,79 | 123,46 | 43 | 140 s |

- Laura liest den Dateipfad vom PC, das Einlesen wird fertig, Schnitt und Sprache melden „ok“.
- Die Längen der Abschnitte ergeben zusammen die Dauer (Abweichung nur aus der Rundung des Mittelwerts).
- Stichprobe jedes vierten Standbilds gegen das Bild aus dem Video: gleiche Stelle (mittlere Abweichung höchstens 4 von
  255).
- Der Text beginnt nach dem Vorspann und endet vor dem Abspann. Wort für Wort ist er nicht gegen den Ton geprüft.

Zwei Einstellungen und eine Regel haben sich daraus geändert:

- Schnitterkennung `histogram` statt Lauras Vorgabe `adaptive`: Die Vorgabe übersah weiche Folienwechsel, Kapiteltafeln
  und Einblendungen (15 Abschnitte bei `erklaer-002`, einer davon 137 s lang).
- Sprachmodell `small` statt `base`: bei deutschen Fachwörtern deutlich besser.
- Ein fertiger Lauf in Laura gilt nur noch, wenn der Messlauf ihn selbst mit denselben Einstellungen gestartet hat.

Grenzen, die Stufe 2 kennen muss:

- Baut sich Schrift Wort für Wort auf, zählt eine Tafel manchmal doppelt; bei `erklaer-002` betrifft das etwa sechs der
  43 Abschnitte. Das Tempo ist dort also etwas zu hoch gemessen.
- Namen schreibt die Spracherkennung falsch, den Produktnamen „Claude“ fast immer als „Cloud“. Der Skill-Macher darf
  Namen nicht aus dem Transkript übernehmen; auf den Standbildern stehen sie richtig.
- Die Rolle eines Abschnitts (`anteile`) bleibt leer, bis ein Modell die Abschnitte benennt.

## Nachtrag 22.12.: Stufe 2, Rollen und Festlegungen

Der Betreiber hat am 22.12. gesagt, wer was tut: Der Regie-Agent schreibt auch das **Konzept**, im Stil eines Skills.
Rowboat dient ihm zum Nachjustieren und zum Absenden von Aufträgen. Ein Hintergrund-Agent legt die Aufträge aus einer
Datenquelle an. Für Stufe 2 heißt das (Auslegung dieser Arbeit, wo nichts anderes steht):

- R1. **Zwei Eingänge.** Ein Lauf beginnt mit einem fertigen Konzept aus `knowledge/Konzepte/` oder mit einem Auftrag
  aus Thema, Zielgruppe, Minuten (3 bis 5) und Beschreibung. Beim zweiten schreibt `video-regie` zuerst das Konzept
  (Werkzeug `konzept_abgeben`). Angenommen wird es nur, wenn es die Form besteht, die Rowboat verlangt
  (`konzept_lesen.video_pruefen_objekt`), und mit Skill den Bauplan trifft (Zahl der Szenen, Bildart je Platz).
- R2. **Nachjustieren.** Ein selbst geschriebenes Konzept liegt als `konzept.html` in der Form von Rowboat im
  Arbeitsordner. Mit `--halt-nach-konzept` hält der Lauf dort an, bis der Betreiber ihn fortsetzt. Das Ablegen in
  Rowboat und der Hintergrund-Agent gehören zu Stufe 4.
- R3. **Ein selbst geschriebenes Konzept ist kein Beleg.** Zahlen darin müssen im Auftrag oder im Material stehen, und
  keine Szene darf sich auf „konzept“ als Quelle berufen. Sonst könnte das Modell eine Zahl erfinden und danach sich
  selbst zitieren. Ein Konzept des Betreibers bleibt Beleg wie heute.
- R4. **Was ein Programm sicher kann, tut kein Modell.** Material holen, Setup, Zuordnung und Bildprüfung laufen vor
  der ersten Modellrunde; `auftrag_lesen` liefert alles in einem Aufruf. Zusammenfügen und der Eintrag ins Werkbuch
  laufen nach dem letzten Befund. `material_holen`, `video_zusammenfuegen`, `werkbuch_lesen` und `werkbuch_schreiben`
  sind deshalb keine Werkzeuge des Agenten; das Werkbuch steht in `auftrag_lesen`, und der Prüfer gibt mit dem Befund
  Lehren ab, die das Programm einträgt. Das spart Aufrufe und Schreibwege.
- R5. **Bilder kommen beim Modell heute nicht an.** Der Abo-Zugang reicht nur Text weiter; Hermes macht aus einem Bild
  eines Werkzeugs einen Pfad. Das Programm baut deshalb immer selbst; `szene_bauen` ist kein Werkzeug. `bild_ansehen`
  bekommt nur der Prüfer, und nur mit der Einstellung `bildweg=mcp`. Vorgabe ist `kein`: Dann muss er das Aussehen als
  „nicht geprüft“ melden. Ein Urteil über ein Bild, das er nicht gesehen hat, lehnt das Werkzeug ab.
- R6. **Stumm ist die Vorgabe.** Ohne `--stimme setup` entsteht eine stille Tonspur in der Länge des Texts. Gesprochen
  wird erst mit dieser Angabe des Betreibers, mit dem gemeinsamen Tageszähler (K8).
- R7. **Versuche.** Je Szene und Runde zwei Versuche (ein Nachbessern), für Konzept und Gliederung drei. Danach hält
  der Lauf an und nennt den Satz. Der Prüfer kann jede Szene genau einmal zurückgeben.
- R8. **Neuer Weg wartet.** Gebaut wird nur, wenn der Werkbank-Arbeiter nicht antwortet, weil er aus ist, oder wenn
  sein letzter Durchlauf höchstens 45 s alt ist und nichts zu tun hatte, und wenn mindestens 3 GB Speicher frei sind.
  (Zuerst standen hier 75 s. Der Arbeiter meldet sich am Ende eines Durchlaufs und ruht dann 30 s; eine ältere Meldung
  heißt also, dass er wohl schon wieder arbeitet.)
- R9. **Der Rahmen** (Kopfzeile, Figur, Schild) ist im neuen Weg immer an, denn so misst ihn die Bildprüfung. Die Figur
  kommt aus dem Setup der Marke.

Beim Bauen kamen am 22.12. dazu (Auslegung dieser Arbeit):

- R10. **Mehr Aufrufe für einen Lauf.** Hält ein Lauf an seinem Deckel, gibt der Betreiber der betroffenen Rolle mit
  `fortsetzen --deckel-plus` 1 bis 50 Aufrufe dazu. Sonst hinge bezahlte Arbeit fest. Die Tagesgrenze (K10) bleibt.
- R11. **Ohne Zeile im Budget keine Sitzung.** Nennt das Budget einen der beiden Agenten nicht oder ist es nicht lesbar,
  beginnt kein echter Lauf, denn seine Aufrufe zählte niemand.
- R12. **Genannter Skill braucht die Ablage.** Nennt der Auftrag einen Skill und fehlt `VIDEO_SKILL_ABLAGE`, beginnt der
  Lauf nicht, auch nicht trocken. Bei freier Wahl läuft er ohne Skill und sagt das vorher.
- R13. **Vermerk für eine offene Sitzung.** Vor jeder Sitzung steht sie als `sitzung_offen` im Stand, danach mit PID.
  Stirbt das Programm, startet der nächste Aufruf nichts, solange Hermes noch läuft, und zählt danach die Aufrufe nach.
- R14. **Halt „nichts gebucht“.** Endet eine Sitzung normal, ohne dass das Budget für ihren Agenten etwas gebucht hat,
  hält der Lauf. Sonst liefe ein falsch verbundener Zugang ungezählt weiter.
