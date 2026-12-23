# Freefall als zweiter Ausführer im Desktop Space (Entwurf, 23.12.2026)

Dieser Entwurf setzt den Entwurf „Desktop per Sprache führen“ vom 22.12.2026 fort
(`docs/superpowers/specs/2026-12-22-desktop-per-sprache-design.md`, Zweig `cc/desktop-sprache`). Dort steht hinter
der Leitstelle ein zweiter Ausführer als Platzhalter. Hier steht, wie das offene Projekt Freefall an diese Stelle
kommt. Gebaut wird erst nach der Abnahme durch den Betreiber.

## Absicht

Der Betreiber will seinen Rechner per Sprache führen und hat Freefall als Baustein gewählt. Er hält es für besser und
schneller als die heutige Schleife und will beide an denselben Aufgaben vergleichen. Am 23.12. ließ er das Projekt
forken und den Fork in den Desktop Space klonen, um den Code anzusehen und es einzubinden.

## Was der Betreiber entschieden hat

1. Der Agent arbeitet auf seiner Maschine, über das Abo, und erledigt ganze Aufgaben ohne Rückfrage.
2. Freefall ist der Baustein. Es läuft zuerst neben der heutigen Automatisierung.
3. Die Sprache kommt aus unserem eigenen Sprachdienst.
4. Geschützte Bereiche (Bank und Bezahlen, Passwörter, Löschen, öffentliches Posten, Mails versenden,
   Systemeinstellungen) brauchen später eine Sprecherprüfung.
5. Gemessen wird an den Aufgaben, die er am häufigsten macht: Textverarbeitung, Tabellenkalkulation, Browser.

## Stand heute (am 23.12. im Quelltext gelesen, nichts davon ausgeführt)

Freefall, Kopf `9c4912d` des Forks, Version 0.3.0:

- Drei Teile: das Gehirn in Python (`src/freefall`, plant und prüft), die Mac-App in Swift, die Clients für Windows
  und Linux in Rust (`clients/`). Windows und Linux nennt das Projekt eine Vorschau.
- Der Windows-Client `freefall-windows` ist ein Programm für die Kommandozeile. Einen Auftrag nimmt er nur als Text
  (`--text`). Ein Mikrofon bedient er nicht.
- Modi des Windows-Clients: `dry-run` (Vorgabe, fasst nichts an), `guide` und `background`. `background` verlangt
  `--private APP` und bedient genau diese eine laufende App über die Bedienhilfen von Windows, ohne den Mauszeiger zu
  bewegen. Terminal-Fenster mit Reitern lehnt er als Ziel ab.
- Der Modus `drive` (echte Maus und Tastatur, ganzer Schirm) ist gebaut, wird aber verweigert
  (`clients/core/src/runner.rs`): Es fehlt ein Zustimmungs-Schritt, und laut Anleitung lief er noch auf keinem
  echten Windows.
- In `background` liest der Client die Bedienelemente der Ziel-App in eine nummerierte Tabelle (Rolle, Name, Wert,
  Lage). Der Planer bekommt sie neben dem Bildschirmbild und kann über die Nummer handeln (`press #12`).
- Rückgabe: Ergebnisse und Antworten auf der Standardausgabe. Endwert 0 heißt fertig oder vom Menschen gestoppt,
  1 heißt vom Gehirn gestoppt, Zeit abgelaufen oder gescheitert (Grund auf der Fehlerausgabe), 2 falsche Argumente,
  3 ein anderes Freefall läuft schon.
- Stopp: zweimal Esc hält in jedem Modus an. Endet der Client, endet auch das Gehirn, das er gestartet hat.
- Der Client startet sein Gehirn selbst, wenn an der genannten Adresse nichts lauscht, und weist es mit einem
  frischen Geheimnis aus. Vorgabe-Port ist 8765; der ist bei uns vergeben.
- Vor dem ersten Bild nennt der Client jeden Dienst, an den das Gehirn Bildschirm, Text oder Ton sendet, und wartet
  auf Zustimmung (`--yes` gibt sie vorab).
- Eigene Schutzregeln: Fenster von Kennwortmanagern werden geschwärzt; Senden, Löschen, Bezahlen und Zugangsdaten
  verlangen eine Bestätigung.
- Modell: Das Gehirn spricht jeden OpenAI-kompatiblen Dienst an (`FREEFALL_OPENAI_COMPATIBLE_BASE_URL`). Es hängt
  das Bildschirmbild immer an.
- Der mitgelieferte MCP-Server (`freefall_run_task`, `freefall_task_status`, `freefall_stop` und weitere) arbeitet
  nur mit der Mac-App als Eingabe. Ohne sie läuft eine Aufgabe dort als Trockenlauf.

Bei uns, Zweig `cc/desktop-sprache` (gebaut, noch nicht abgenommen):

- `brain/the_brain/core/desktop_ausfuehrer.py` legt fest, was ein Ausführer können muss: `bereit()`,
  `fuehre(auftrag, melden, halt)` und `stoppen()`. `ZweiterAusfuehrer` ist der Platzhalter; an seiner Stelle
  `verbindung` hängt noch nichts.
- Es fährt immer nur einer. Keiner springt für den anderen ein.
- Der Platzhalter prüft, ob an einer festen Adresse etwas lauscht; vorgesehen war Port 8181.
- Unser Abo-Zugang am PC ist ein OpenAI-kompatibler Dienst. Er reicht nur Text weiter und verwirft Bilder.
- `spaces/desktop/probeaufgaben` enthält den Rahmen für den Vergleich mit drei Beispielen.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:

- Die Leitstelle kann eine Aufgabe an Freefall geben, mitlesen, anhalten und das Ergebnis ins Aufgabenbuch tragen.
- Der Planer von Freefall läuft über das Abo.
- Beide Ausführer lassen sich mit dem Rahmen für Probeaufgaben vergleichen.

Nicht-Ziele in diesem Entwurf: der ganze Schirm (Modus `drive`), ein Mikrofon im Windows-Client, Änderungen am
Quelltext von Freefall, die Sprecherprüfung, das Ablösen der heutigen Schleife.

Anti-Ziele:

- Ein fremdes Programm klickt in Bank, Kennwortmanager oder private Fenster.
- Zwei Ausführer arbeiten gleichzeitig.
- Ein Bildschirmbild verlässt den Rechner.
- Freefall läuft still weiter, nachdem die Leitstelle „Stopp“ gesagt hat.

## Wege (erwogen)

- **A: Den Windows-Client je Aufgabe starten.** Die Leitstelle startet `freefall-windows` mit dem Auftrag als Text,
  im Modus `background` und mit der Ziel-App. Sie liest die Ausgabe mit, wertet den Endwert aus und beendet das
  Programm für einen Stopp. Vorteil: Das ist der Teil, der unter Windows heute vorgesehen ist, und er passt ohne
  Umbau auf unsere Schnittstelle. Nachteil: eine App je Aufgabe, kein ganzer Schirm. **Gewählt.**
- B: Über den MCP-Server von Freefall. Saubere Aufrufe für Start, Stand und Stopp. Verworfen für jetzt: Unter
  Windows fehlt die App, die dort als Eingabe dient; Aufgaben liefen nur als Trockenlauf.
- C: Den Modus `drive` im Fork freischalten und einen eigenen Zustimmungs-Schritt bauen. Damit ginge der ganze
  Schirm. Zurückgestellt: Der Modus lief laut Anleitung noch auf keinem echten Windows, unsere Sperrliste gilt für
  ein fremdes Programm nicht, und es braucht Arbeit am Rust-Teil. Das ist eine eigene Stufe mit eigenem Entwurf,
  nach dem Vergleich.
- D: Freefall nur als Hände unter unserem Planer (`freefall_act`). Verworfen: Der Betreiber will den Planer von
  Freefall erproben, und dieser Weg braucht ebenfalls die App.

## Festlegungen

Festlegungen der Koordination im Auftrag des Betreibers, soweit nicht anders vermerkt. Er kann jede kippen.

### Anbindung

- F1: `ZweiterAusfuehrer` bekommt als `verbindung` einen Anschluss, der je Aufgabe genau einen Lauf von
  `freefall-windows` startet und sein Ende abwartet. `auftrag` kehrt erst zurück, wenn der Prozess beendet ist.
- F2: Der Client startet sein Gehirn je Lauf selbst. Es gibt keinen dauernd laufenden Dienst und keinen Eintrag in
  der Startliste. Der Preis ist eine Wartezeit zu Beginn jeder Aufgabe; sie wird in Stufe 0 gemessen.
- F3: Das Gehirn bekommt einen eigenen Port aus der Port-Registry. Vorschlag: 8183. Die Ports 8765 und 8766 bleiben
  gesperrt. Port 8181 aus dem Zweig `cc/desktop-sprache` entfällt, weil er für einen anderen Dienst vorgesehen ist.
- F4: `bereit()` prüft für Freefall: Der Pfad zum Programm ist eingestellt und die Datei gibt es, der Port ist
  frei, der Abo-Zugang antwortet. Fehlt etwas, nennt der Grund-Code, was.
- F5: Der Pfad zum Programm steht in einer Einstellung (`VIBEMIND_DESKTOP_FREEFALL_EXE`). Ohne sie gilt Freefall
  als nicht eingerichtet. Nichts wird gesucht oder geraten.

### Ziel-App

- F6: Freefall braucht je Aufgabe genau eine App. Die Leitstelle liest sie aus dem Auftrag über eine feste Tabelle
  von Namen zu Programmen. Start der Tabelle: Textverarbeitung, Tabellenkalkulation, Browser, Editor. Der Betreiber
  ergänzt sie beim Aufschreiben der zehn Probeaufgaben.
- F7: Nennt der Auftrag keine App aus der Tabelle, endet die Aufgabe mit dem Grund „keine Ziel-App erkannt“. Die
  Schleife springt nicht ein.
- F8: Läuft die App nicht, startet der Anschluss sie über den vorhandenen App-Start des Desktop Space und wartet
  auf ihr Fenster. Gelingt das nicht, endet die Aufgabe mit Grund.
- F9: Apps aus den geschützten Bereichen stehen nicht in der Tabelle. Damit kann Freefall sie in dieser Stufe nicht
  als Ziel bekommen.

### Modell

- F10: Der Planer läuft über das Abo. Das Gehirn von Freefall bekommt als Adresse eine eigene Instanz unseres
  Abo-Zugangs am PC, mit eigenem Eintrag im Budget. Ein abgerechneter Schlüssel scheidet aus.
- F11: Der Abo-Zugang verwirft das Bildschirmbild. Der Planer arbeitet mit der Tabelle der Bedienelemente. Ob das
  für die Probeaufgaben reicht, misst Stufe 0. Reicht es nicht, ist der nächste Versuch „Bild als Datei“ aus dem
  Entwurf vom 22.12., nicht ein abgerechneter Schlüssel.
- F12: Die Sicherheitsprüfung von Freefall bleibt auf dem mitgelieferten Prüfer ohne Netz. Kein zweiter Dienst
  bekommt Daten.
- F13: Was den Rechner verlässt: der Auftrag, die Namen und Werte der Bedienelemente der einen Ziel-App und die
  Antworten des Planers, über das Abo. Kein Bild, kein Ton, nichts aus anderen Fenstern. Die Zustimmung, die der
  Client verlangt, gibt die Leitstelle mit `--yes`. Grundlage ist die Abnahme dieses Entwurfs.

### Stopp, Trockenlauf, Rückfragen

- F14: `stoppen()` beendet den Prozess des Clients. Antwortet er nach der vorhandenen Wartezeit nicht, wird er hart
  beendet, danach wird geprüft, dass auch sein Gehirn nicht mehr läuft. Im Modus `background` hält das Programm
  weder Maus noch Tasten.
- F15: Zweimal Esc sehen Freefall und unser Sprachdienst zugleich. Beide halten an. Das ist gewollt.
- F16: Im Trockenlauf startet der Anschluss Freefall mit `--mode dry-run`. Dafür erfährt `fuehre`, ob Trockenlauf
  ist. Erst damit darf `kann_trocken` für Freefall wahr sein.
- F17: Verlangt Freefall eine Bestätigung (Senden, Löschen, Bezahlen, Zugangsdaten), bestätigt niemand
  automatisch. Die Aufgabe endet mit dem Grund „braucht Bestätigung“ und nennt, wofür. Das weicht von „ohne
  Rückfrage“ ab und gilt, bis die Sprecherprüfung gebaut ist.
- F18: Jeder Lauf hat eine Zeitgrenze (`--seconds`), gleich der Zeitgrenze der Schleife.

### Fremder Text

- F19: Alles, was Freefall ausgibt, gilt als fremder Text: gekürzt, von Steuerzeichen befreit, in Spur und
  Ergebnis, nie im Log. Ein Satz in der Ausgabe macht eine Aufgabe nie zum Erfolg.
- F20: Endwert 0 allein heißt nicht „fertig“: Er steht auch für einen Stopp per zweimal Esc. Als fertig gilt eine
  Aufgabe nur bei Endwert 0, wenn weder die Leitstelle angehalten hat noch der Client einen Stopp meldet. Woran der
  Stopp in der Ausgabe sicher zu erkennen ist, hält Stufe 0 fest; bis dahin gilt ein Lauf, den unser Sprachdienst
  als gestoppt sah, als gestoppt.

### Woher das Programm kommt

- F21: Für Stufe 0 und den Vergleich wird die veröffentlichte Version 0.3.0 benutzt, die der Betreiber selbst
  installiert. Der Fork im Desktop Space dient zum Lesen und für spätere Änderungen. Aus dem Fork wird in dieser
  Stufe nichts gebaut.

## Stufen (je eigener Plan; Ausrollen und Einschalten mit Ja des Betreibers je Schritt)

0. Messung von Hand, sobald Freefall installiert ist: drei Aufgaben in je einer App über das Abo. Gemessen werden:
   Kommt der Planer ohne Bild aus, wie lange dauert ein Schritt, wie lange der Start des Gehirns. Ergebnis ist ein
   Befund, kein Code.
1. Anschluss, Tabelle der Ziel-Apps, Trockenlauf-Weitergabe und Tests. Das braucht kein installiertes Freefall:
   Die Tests fahren gegen ein Stellvertreter-Programm, das Ausgabe und Endwerte nachstellt.
2. Einschalten für einzelne Aufträge über die Leitstelle und Vergleich mit den zehn Probeaufgaben.
3. Ganzer Schirm (Weg C), eigener Entwurf, nur wenn der Vergleich dafür spricht.

Stufe 1 setzt voraus, dass der Zweig `cc/desktop-sprache` abgenommen und zusammengeführt ist.

## Fehlerfälle

- Programm nicht eingerichtet, Datei fehlt, Port belegt, Abo-Zugang antwortet nicht: `bereit()` nennt den Grund,
  die Aufgabe startet nicht.
- Keine Ziel-App erkannt, App startet nicht, Ziel ist ein abgelehntes Fenster: Aufgabe endet mit Grund.
- Endwert 1: Aufgabe gescheitert, der Grund aus der Fehlerausgabe steht gekürzt im Ergebnis.
- Endwert 3: Ein anderes Freefall läuft. Die Aufgabe endet mit Grund; nichts wird beendet, was die Leitstelle
  nicht selbst gestartet hat.
- Tagesgrenze des Budgets erreicht: Die Aufgabe endet mit diesem Grund und zählt im Vergleich nicht als
  „schlechter“.
- Das Gehirn startet neu, während Freefall läuft: Beim nächsten `bereit()` wird ein übrig gebliebener Prozess
  erkannt und gemeldet, nicht still beendet.

## Tests

- Anschluss gegen ein Stellvertreter-Programm: Endwerte 0, 1, 2 und 3, Zeitgrenze, Stopp mitten im Lauf, hartes
  Beenden, übrig gebliebenes Gehirn.
- Ziel-App: erkannt, nicht erkannt, geschützt, nicht gestartet.
- Trockenlauf: Der Aufruf trägt `--mode dry-run`; steht im Aufgabenbuch nicht klar „nein“, gilt Trockenlauf.
- Fremder Text: Steuerzeichen, überlange Ausgabe, Ausgabe, die wie ein Erfolg aussieht, bei Endwert 1.
- Nie zwei zugleich: Die vorhandenen Tests der Leitstelle gelten unverändert für den echten Anschluss.
- Kein Test ruft ein Modell, startet Freefall oder klickt.

## Offene Punkte für den Betreiber

1. Erst eine App je Aufgabe (Weg A), der ganze Schirm später? Empfehlung: ja. Es ist der Teil, der unter Windows
   heute vorgesehen ist, und seine drei häufigsten Aufgaben sind je eine App.
2. Tagesgrenze für den Planer von Freefall im Abo-Budget. Empfehlung: 150 Aufrufe am Tag, wie beim heutigen
   Desktop-Agenten. Ein Schritt ist ein Aufruf.
3. Woher das Programm kommt: die veröffentlichte Version, die er selbst installiert (Empfehlung), oder aus dem
   Fork gebaut. Für Weg C wird später ohnehin aus dem Fork gebaut.

## Dem Bauenden überlassen

- Name und Ort des Anschlusses, Aufbau der Tabelle der Ziel-Apps, Wortlaut der Grund-Sätze.
- Wie `fuehre` vom Trockenlauf erfährt.
- Wie die Ausgabe des Clients in Meldungen für die Spur geteilt wird.
- Wie ein übrig gebliebener Prozess erkannt wird.
