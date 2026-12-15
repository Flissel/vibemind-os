# Rückweg des fertigen Videos nach Rowboat — Entwurf (15.12.2026)

## Warum
Felix übergibt in Rowboat ein Videokonzept (`video_auftrag_aus_konzept`). Die Übergabe bleibt asynchron, Rowboat
wartet nicht. Ist das Video fertig, erfährt in Rowboat heute niemand davon. Felix will, dass das fertige Video in
Rowboat beim Konzept „reingelegt“ wird: „einfach so eine Übergabe-Prompt mit Dateipfad und sowas“.

## Entscheidungen von Felix (15.12., 16:3x)
1. In Rowboat kommt eine **Notiz mit Link**. Die Videodatei bleibt auf dem Mini-PC bei Sales.
2. **Nur die Notiz.** Kein Eintrag im Rowboat-Eingang, keine Chat-Nachricht.
3. Bei einer neuen Fassung wird die Notiz **ersetzt**. Sie zeigt immer die neueste Fassung.

## Ziel, Nicht-Ziele
- Ziel: Wird ein Video aus einem Rowboat-Konzept fertig, steht spätestens einen Takt des Werkbank-Boten (60 s)
  später neben dem Konzept die Notiz `knowledge/Konzepte/<Konzeptname> – Video.md`.
- Nicht-Ziel: das Konzept selbst ändern (siehe Abweichung unten), die Videodatei kopieren, Rowboat-Chat, die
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
5. Eigener enger Schlüssel nur mit `workspace:writeFile`, eigene Schlüsseldatei
   (`WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI`). Fehlt sie, bleibt der Rückweg aus und meldet das einmal im Log; die
   bisherigen Aufgaben des Boten laufen unverändert.

## Sicherheit
- Der Kanal `workspace:writeFile` erlaubt Schreiben überall außerhalb der geschützten Einträge. Darum prüft der Bote
  den Pfad selbst streng: genau `knowledge/Konzepte/<Name>.html`, ein Segment, keine `..`, keine Steuerzeichen, kein
  `\`, Länge begrenzt. Die Notiz landet nur als `knowledge/Konzepte/<Name> – Video.md`.
- Jeder Wert in der Notiz wird einzeilig gemacht und von `[`, `]`, `(`, `)` befreit (kein eingeschleuster Link).
- Der Schlüssel erscheint nie in Log oder Fehlertext (wie heute).

## Abweichung von meinem Vorschlag an Felix
Im Vorschlag stand „das Konzept bekommt einen Verweis auf die Notiz“. Das Konzept ist eine HTML-Datei mit
Datenblock, die der Konzept-Skill liest und schreibt (fremder Bereich). Ein zweiter Schreiber in derselben Datei
riskiert, dass einer den anderen überschreibt. Darum verweist nur die Notiz auf das Konzept. Rowboat zeigt den
Rückverweis im Graphen. Will Felix den Verweis im Konzept selbst, ist das ein Schritt für den Konzept-Skill.

## Ausrollen (Vorschlag, je eigenes Ja)
1. Schlüssel anlegen: `scoped-key add werkbank-notiz workspace:writeFile` im Rowboat-Server, Wert ungesehen in die
   Schlüsseldatei auf der VM.
2. Env des Boten: `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI`, `MARKETING_ANZEIGE_URL`, `WERKBANK_RUECKWEG_STAND`.
3. `~/marketing-os` nachziehen, `marketing-werkbank-bote.service` neu starten.
4. Probe mit dem heutigen Auftrag `50bbaab3`: Notiz erscheint neben „Technologie Probe LiteLLM kurz.html“.
- Rückweg: Env-Zeile für den Schlüssel entfernen und den Boten neu starten; Schlüssel mit `scoped-key remove`
  widerrufen; geschriebene Notizen bleiben oder werden von Hand gelöscht.

## Was dem Bauer bleibt
Namen der Hilfsfunktionen, Form des Merkers, Testaufbau. Tests zuerst, ohne echte Datenbank und ohne echtes Rowboat
(beides ist im Boten schon austauschbar: `durchgang(db=..., rpc=...)`).
