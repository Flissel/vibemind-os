# Rückweg des fertigen Videos nach Rowboat — Entwurf (15.12.2026)

## Warum
Der Betreiber übergibt in Rowboat ein Videokonzept (`video_auftrag_aus_konzept`). Die Übergabe bleibt asynchron, Rowboat
wartet nicht. Ist das Video fertig, erfährt in Rowboat heute niemand davon. Der Betreiber will, dass das fertige Video in
Rowboat beim Konzept „reingelegt“ wird: „einfach so eine Übergabe-Prompt mit Dateipfad und sowas“.

## Entscheidungen des Betreibers (15.12., 16:3x)
1. In Rowboat kommt eine **Notiz mit Link**. Die Videodatei bleibt auf dem Mini-PC bei Sales.
2. **Nur die Notiz.** Kein Eintrag im Rowboat-Eingang, keine Chat-Nachricht.
3. Bei einer neuen Fassung wird die Notiz **ersetzt**. Sie zeigt immer die neueste Fassung.
4. Betreiber, 15.12.: Aufträge mit stand 'abgebrochen' bekommen keine Notiz und keinen Verweis; schon geschriebene bleiben.
5. Betreiber, 15.12.: Erstlauf beschreibt alle vorhandenen fertigen Videos (heute 7); die Zeile heißt weiter „Fertig:“ und zeigt bei alten Videos den Ausroll-Zeitpunkt.
6. Betreiber, 15.12.: fehlt die Konzept-Datei, keine Notiz; gemerkt je Auftrag und Fassung.

## Ziel, Nicht-Ziele
- Ziel: Wird ein Video aus einem Rowboat-Konzept fertig, steht spätestens einen Takt des Werkbank-Boten (60 s)
  später neben dem Konzept die Notiz `knowledge/Konzepte/<Konzeptname> – Video.md`.
- Nicht-Ziel: im Konzept mehr ändern als den Verweis (siehe unten), die Videodatei kopieren, Rowboat-Chat, die
  Rowboat-App oder den Konzept-Skill ändern, den Arbeiter oder die API anfassen.
- Anti-Ziel: sensible Daten in der Wissensbasis. In der Notiz steht nur Konzeptname, Auftragskennung, Dateipfad,
  Link, Länge und Datum. Kein Konzepttext, keine Kundendaten, kein Schlüssel.

## Inhalt der Notiz
```
# Video: <Konzeptname>

Konzept: [[Konzepte/<Konzeptname>.html]]
Auftrag: <erste 8 Zeichen der Auftrags-ID>
Fassung: <n>
Länge: <m:ss>
Fertig: <TT.MM.JJJJ HH:MM> (Ortszeit)
Datei: media-erzeugt/wb-<auftrag8>-video-f<n>.mp4 (Mini-PC, ~/sales-claw)
Ansehen: <MARKETING_ANZEIGE_URL>/oberflaeche/werkbank/<auftrag-id>
```
Der Link ist derselbe, den Sales in seinen Meldungen baut (`marketing_anzeige.py`). Fehlt die Adresse, entfällt nur
die Zeile „Ansehen“.

## Wie (Ansatz)
Erwogen:
- **A. Werkbank-Bote schreibt die Notiz (gewählt).** Er läuft schon auf der VM, liest die Datenbank und spricht
  Rowboat über `POST /rpc/<kanal>` mit einem engen Schlüssel an. Neu ist ein Schritt je Durchgang.
- B. Der Dienst Rowboat-Aufträge schreibt: Er hat den Wissensordner nur lesend eingebunden und kennt kein „fertig“.
  Er müsste die Datenbank abfragen und Schreibrechte bekommen. Mehr Umbau, schlechtere Trennung.
- C. Der Arbeiter meldet „fertig“: liegt außerhalb dieses Pakets (fremder Bereich), und er läuft am PC ohne Rowboat.

Ablauf in Ansatz A:
1. Lesen (nur SELECT): Video-Aufträge, deren `eingabe.konzept.pfad` mit `knowledge/Konzepte/` beginnt und auf `.html`
   endet und deren `ergebnis` eine Datei (`datei`), eine Fassung (`fassung`) und eine Länge (`dauer_s`) hat. Dazu
   die Fertig-Zeit (`geaendert` des Werks). Nur die letzten 14 Tage.
2. Je Konzept zählt der jüngste fertige Auftrag (neue Fassung oder neuer Auftrag zum selben Konzept ersetzt).
3. Ein kleiner Merker des Boten (Datei auf der VM, `WERKBANK_RUECKWEG_STAND`) hält je Notizpfad, welcher Auftrag mit
   welcher Fassung schon geschrieben ist. Nur bei Änderung wird geschrieben, damit Rowboat nicht jede Minute neu
   indiziert. Fehlt der Merker, wird jede Notiz einmal neu geschrieben (gleicher Inhalt, harmlos).
4. Schreiben mit `workspace:writeFile` (`{path, data, opts: {encoding: "utf8", atomic: true}}`). Der Pfad ist
   relativ zum Rowboat-Arbeitsordner, also `knowledge/Konzepte/<Name> – Video.md`.
5. Eigener enger Schlüssel nur mit `workspace:readFile` und `workspace:writeFile`, eigene Schlüsseldatei
   (`WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI`). Fehlt sie, bleibt der Rückweg aus und meldet das einmal im Log; die
   bisherigen Aufgaben des Boten laufen unverändert.

## Sicherheit
- Der Kanal `workspace:writeFile` erlaubt Schreiben überall außerhalb der geschützten Einträge. Darum prüft der Bote
  den Pfad selbst streng: genau `knowledge/Konzepte/<Name>.html`, ein Segment, keine `..`, keine Steuerzeichen, kein
  `\`, Länge begrenzt. Die Notiz landet nur als `knowledge/Konzepte/<Name> – Video.md`.
- Der Konzeptname wird nicht bereinigt, sondern streng geprüft (ohne `[ ] | # ^`, ohne Steuerzeichen, höchstens
  160 Zeichen) und steht unverändert im Konzept-Link. Er darf `(`, `)` enthalten; ohne `[`, `]` entsteht daraus kein
  Link (Ruling 6). In der Überschrift der Notiz sind `&` und `<` maskiert. Jeder andere Wert in der Notiz wird
  einzeilig gemacht und von `[`, `]`, `(`, `)` befreit (kein eingeschleuster Link).
- Der Schlüssel erscheint nie in Log oder Fehlertext (wie heute).

Auflagen der Koordination (15.12., 16:44):
1. **Pfadgrenze auf dem Server.** Der Rowboat-Server begrenzt den neuen Schlüssel selbst auf `knowledge/Konzepte/`
   (Lesen und Schreiben). Das baut die Sitzung am Rowboat-Fork. Ohne diese Grenze wird der Schlüssel nicht
   angelegt. Die Pfadprüfung im Boten bleibt zusätzlich.
2. **Nur der Mandant des Betreibers.** Einstellung `WERKBANK_RUECKWEG_MANDANT`; nur Aufträge mit genau diesem
   `mandant` zählen. Fehlt sie, bleibt der Rückweg aus (fail-closed).
3. **Knopf ohne Skript-String.** Der Notizpfad steht HTML-maskiert in einem `data-pfad`-Attribut; der Klick liest
   ihn aus (`this.dataset.pfad`). Kein Konzeptname in einem JavaScript-String. Der Datenblock ist nach dem Schreiben
   Zeichen für Zeichen gleich bis auf `bezuege`.
- Hinweis: Der Link „Ansehen“ ist eine interne Adresse. Die Notiz liegt nur in der Rowboat-Wissensbasis des
  Betreibers und darf nie in ein öffentliches Repo oder nach außen gehen.
- Merker kaputt oder fehlend: höchstens 5 Konzepte je Durchgang neu schreiben, der Rest folgt in den nächsten Takten.

## Verweis im Konzept (Betreiber, 15.12.: „Verweis auch im Konzept“)
Das Konzept `knowledge/Konzepte/<Name>.html` bekommt zwei Dinge, beide nur einmal angelegt bzw. bei neuer Fassung
ersetzt:
1. **Im Datenblock** (`<script id="rowboat-konzept" type="application/json">`) wird `bezuege` um
   `"[[Konzepte/<Name> – Video]]"` ergänzt, falls der Eintrag fehlt. So zeigt Rowboat die Verbindung im Graphen.
   Sonst bleibt der Block Zeichen für Zeichen gleich, auch `video` und `video.auftrag` (das setzt laut Konzept-Skill
   nur der Betreiber; es geht in den Doppelschutz von Sales ein).
2. **Auf der Seite** ein kleiner Kasten am Ende von `<body>`, erkennbar an `id="rowboat-video-rueckweg"`: „Video
   fertig (Fassung n, m:ss)“ mit einem Knopf, der die Notiz öffnet. Der Knopf folgt der Regel des Konzept-Skills
   (`parent.postMessage({type: 'rowboat:notiz-oeffnen', pfad: 'knowledge/Konzepte/<Name> – Video.md'}, '*')`).
   Bei neuer Fassung wird nur dieser Kasten ersetzt. Der Pfad steht im Attribut `data-pfad`, nicht im Skript
   (Auflage 3 unten).

Schutz für die Konzeptdatei:
- Der Bote liest das Konzept zuerst und schreibt erst danach die Notiz (Entscheidung 6). Fehlt die Datei (Rowboat
  antwortet mit HTTP 500 und `ENOENT`), schreibt er nichts und liest dieses Konzept für denselben Auftrag und dieselbe
  Fassung nicht wieder.
- Lesen mit `workspace:readFile`, Schreiben mit `workspace:writeFile` und `expectedEtag`. Hat jemand die Datei
  inzwischen geändert (Konzept-Skill, Betreiber), scheitert das Schreiben, und der Bote versucht es im nächsten Takt
  mit dem neuen Stand. Nichts wird überschrieben.
- Vor dem Schreiben liest der Bote die neue Seite mit `konzept_lesen.lesen` (byte-gleiche Kopie, wie in Sales) und
  schreibt nur, wenn der Block gültig bleibt, `video` unverändert ist und der Block unter 20.000 Zeichen bleibt.
- Kein Datenblock, ungültiger Block oder kein `</body>`: Das Konzept bleibt unberührt, nur die Notiz entsteht.
- Der Schlüssel des Boten bekommt dafür zusätzlich `workspace:readFile`.

## Ausrollen (Vorschlag, je eigenes Ja)
0. Voraussetzung: Pfadgrenze für enge Schlüssel im Rowboat-Server ausgerollt (Fork `cc/haengender-lauf`,
   3ca180f0a) und die Schutzregel im Konzept-Skill (412897e13). Ohne Pfadgrenze wird kein Schlüssel angelegt.
1. Schlüssel anlegen im Rowboat-Server:
   `node rowboat-server.cjs scoped-key add werkbank-notiz workspace:readFile,workspace:writeFile --path knowledge/Konzepte/`
   Wert ungesehen in die Schlüsseldatei auf der VM (0600). Danach `scoped-key list`: der Eintrag zeigt `paths=`.
2. Env des Boten: `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI`, `WERKBANK_RUECKWEG_MANDANT`, `MARKETING_ANZEIGE_URL`,
   `WERKBANK_RUECKWEG_STAND`.
3. `~/marketing-os` nachziehen, `marketing-werkbank-bote.service` neu starten.
4. Probe mit dem heutigen Auftrag `50bbaab3`: Notiz erscheint neben „Technologie Probe LiteLLM kurz.html“, das
   Konzept zeigt den Kasten, und ein Schreibversuch des Schlüssels außerhalb `knowledge/Konzepte/` wird abgelehnt.
- Rückweg: Env-Zeile für den Schlüssel entfernen und den Boten neu starten; Schlüssel mit `scoped-key remove`
  widerrufen; geschriebene Notizen bleiben oder werden von Hand gelöscht.
- **Pflicht vor jedem Zurückgehen auf ein Rowboat-Bündel ohne Pfadgrenze:** Ein altes Bündel kennt die Grenze
  nicht und liest den Eintrag als Schlüssel OHNE Grenze. Darum zuerst `scoped-key list`, jeden Eintrag mit
  `paths=` per `scoped-key remove <name>` entfernen, erneut `list`; erst wenn kein `paths=` mehr erscheint, das
  alte Bündel einsetzen.

## Was dem Bauer bleibt
Namen der Hilfsfunktionen, Form des Merkers, Testaufbau. Tests zuerst, ohne echte Datenbank und ohne echtes Rowboat
(beides ist im Boten schon austauschbar: `durchgang(db=..., rpc=...)`).
