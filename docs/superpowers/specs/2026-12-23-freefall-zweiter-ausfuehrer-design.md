# Freefall als zweiter Ausführer im Desktop Space (Entwurf, 23.12.2026)

Dieser Entwurf setzt den Entwurf „Desktop per Sprache führen“ vom 22.12.2026 fort
(`docs/superpowers/specs/2026-12-22-desktop-per-sprache-design.md`, Zweig `cc/desktop-sprache`). Dort steht hinter
der Leitstelle ein zweiter Ausführer als Platzhalter. Hier steht, wie das offene Projekt Freefall an diese Stelle
kommt.

**Abgenommen vom Betreiber am 23.12.2026 um 20:42 Uhr**, mit den vier Empfehlungen unter „Offene Punkte“: erst
eine App je Aufgabe, 150 Aufrufe am Tag für den Planer, die veröffentlichte Version, der Browser noch nicht als Ziel.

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
- Stopp: zweimal Esc hält in jedem Modus an und schreibt `stopped: Esc pressed twice`. Endet der Client, beendet
  sich auch das Gehirn, das er gestartet hat.
- Der Client startet sein Gehirn selbst, wenn an der genannten Adresse nichts lauscht, und weist es mit einem
  frischen Geheimnis aus. Vorgabe-Port ist 8765; der ist bei uns vergeben.
- Vor dem ersten Bild nennt der Client jeden Dienst, an den das Gehirn Bildschirm, Text oder Ton sendet, und wartet
  auf Zustimmung (`--yes` gibt sie vorab).
- Eigene Schutzregeln: Fenster von Kennwortmanagern werden geschwärzt; Senden, Löschen, Bezahlen und Zugangsdaten
  verlangen eine Bestätigung. Der Client ohne Oberfläche lehnt jede solche Bestätigung selbst ab.
- Modell: Das Gehirn spricht jeden OpenAI-kompatiblen Dienst an (`FREEFALL_OPENAI_COMPATIBLE_BASE_URL`). Es hängt
  das Bildschirmbild immer an.
- Der mitgelieferte MCP-Server (`freefall_run_task`, `freefall_task_status`, `freefall_stop` und weitere) arbeitet
  nur mit der Mac-App als Eingabe. Ohne sie läuft eine Aufgabe dort als Trockenlauf.

Bei uns, Zweig `cc/desktop-sprache` (gebaut, noch nicht abgenommen):

- `brain/the_brain/core/desktop_ausfuehrer.py` legt fest, was ein Ausführer können muss: `bereit()`,
  `fuehre(auftrag, melden, halt)` und `stoppen()`. `ZweiterAusfuehrer` ist der Platzhalter; an seiner Stelle
  `verbindung` hängt noch nichts.
- Es fährt immer nur einer. Keiner springt für den anderen ein.
- Der Platzhalter prüft, ob an einer festen Adresse etwas lauscht; vorgesehen war Port 8181. Die Adresse darf
  auch der Rechner aus Sicht eines Containers sein, denn das Gehirn kann im Container laufen.
- Unser Abo-Zugang am PC ist ein OpenAI-kompatibler Dienst. Er reicht nur Text weiter und verwirft Bilder.
  Das gilt für die Textfassung (`claude_code_openai_shim.py`), nicht für die des Marketings (`marketing_shim.py`).
- `spaces/desktop/probeaufgaben` enthält den Rahmen für den Vergleich mit drei Beispielen.

## Ziele, Nicht-Ziele, Anti-Ziele

Ziele:

- Die Leitstelle kann eine Aufgabe an Freefall geben, mitlesen, anhalten und das Ergebnis ins Aufgabenbuch tragen.
- Der Planer von Freefall läuft über das Abo.
- Beide Ausführer lassen sich mit dem Rahmen für Probeaufgaben vergleichen.

Nicht-Ziele in diesem Entwurf: der ganze Schirm (Modus `drive`), der Browser als Ziel, ein Mikrofon im
Windows-Client, Änderungen am Quelltext von Freefall, die Sprecherprüfung, das Ablösen der heutigen Schleife.

Anti-Ziele:

- Ein fremdes Programm klickt in Bank, Kennwortmanager oder private Fenster.
- Zwei Ausführer arbeiten gleichzeitig.
- Ein Bildschirmbild verlässt den Rechner.
- Freefall läuft still weiter, nachdem die Leitstelle „Stopp“ gesagt hat.

## Wege (erwogen)

- **A: Ein kleiner Starter-Dienst am PC startet den Windows-Client je Aufgabe.** Das Gehirn kann im Container
  laufen und dort kein Windows-Programm starten. Deshalb läuft am PC ein eigener kleiner Dienst an einer festen
  Adresse. Die Leitstelle gibt ihm den Auftrag; er startet `freefall-windows` mit dem Auftrag als Text, im Modus
  `background` und mit der Ziel-App, wartet das Ende ab und beendet das Programm für einen Stopp. Vorteil: Das ist
  der Teil, der unter Windows heute vorgesehen ist, und der Platzhalter im Zweig `cc/desktop-sprache` ist genau für
  eine solche Adresse gebaut. Nachteil: eine App je Aufgabe, kein ganzer Schirm. **Gewählt.**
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

- F1: Am PC läuft ein Starter-Dienst, nur an 127.0.0.1, mit drei Aufrufen: Aufgabe starten, Stand lesen, anhalten.
  Er fährt höchstens eine Aufgabe zugleich. `ZweiterAusfuehrer` bekommt als `verbindung` einen Anschluss, der diese
  Aufrufe benutzt. `auftrag` kehrt erst zurück, wenn der Starter meldet, dass der Prozess des Clients beendet ist.
- F2: Die Adresse bleibt `VIBEMIND_DESKTOP_ZWEITER_URL`, mit den vorhandenen Regeln für erlaubte Adressen. Der
  Starter verlangt denselben Schlüssel wie der Sprachdienst.
- F3: Der Client startet sein Gehirn je Lauf selbst. Der Preis ist eine Wartezeit zu Beginn jeder Aufgabe, laut
  Quelltext bis zu einer Minute; sie wird in Stufe 0 gemessen.
- F4: Ports. Die Zweige `cc/desktop-sprache` und `cc/open-design-anbindung` beanspruchen beide 8180 und 8181; in
  der Port-Registry steht keiner von beiden. Der Entwurfsdienst behält 8180 und 8181, weil er zuerst abgenommen
  wurde. Der Desktop Space bekommt 8182 für den Sprachdienst, 8183 für den Starter und 8184 für das Gehirn von
  Freefall. Alle drei sind in der Registry frei und am PC unbelegt (am 23.12. geprüft). 8765 und 8766 bleiben
  gesperrt. Die Bau-Sitzung des Zweigs `cc/desktop-sprache` zieht 8180 und 8181 dort nach.
- F5: Der Client weicht um bis zu zehn Ports aus, wenn ein fremdes Programm seinen Port hält. Der Starter prüft
  deshalb vor jedem Lauf, dass 8184 frei ist, und startet sonst nicht.
- F6: Der Pfad zum Programm steht in einer Einstellung des Starters (`VIBEMIND_DESKTOP_FREEFALL_EXE`). Nichts wird
  gesucht oder geraten. Das Programm startet sein Gehirn nur aus einer vollständigen Installation: Neben seinem
  Ordner `bin` muss der Ordner `brain` mit dem mitgelieferten Python liegen. Der Starter prüft beides.
- F7: `bereit()` fragt den Starter. Der antwortet in wenigen Sekunden mit „bereit“ oder einem Grund: nicht
  eingerichtet, Installation unvollständig, Port belegt, Abo-Zugang antwortet nicht, ein Lauf ist noch nicht zu
  Ende. Jeder neue Grund bekommt einen Satz im Bericht und eine Einordnung im Rahmen der Probeaufgaben.

### Ziel-App

- F8: Freefall braucht je Aufgabe genau eine App. Die Leitstelle liest sie aus dem Auftrag über eine feste Tabelle
  von Namen zu Programmnamen (so, wie `--private` sie verlangt, etwa `notepad`). Start der Tabelle:
  Textverarbeitung, Tabellenkalkulation, Editor. Der Betreiber ergänzt sie beim Aufschreiben der Probeaufgaben.
- F9: Nennt der Auftrag keine App aus der Tabelle, endet die Aufgabe mit dem Grund „keine Ziel-App erkannt“. Die
  Schleife springt nicht ein.
- F10: Läuft die App nicht, startet der Starter sie über den vorhandenen App-Start des Desktop Space und wartet
  auf ihr Fenster. Gelingt das nicht, endet die Aufgabe mit Grund.
- F11: Apps aus den geschützten Bereichen stehen nicht in der Tabelle. Der Browser steht in dieser Stufe ebenfalls
  nicht darin, siehe offener Punkt 4: Im Browser kann jede Seite erscheinen, auch Bank und Postfach, und der Schutz
  von Freefall für Kennwortmanager gilt nur für deren eigene Fenster.

### Modell

- F12: Der Planer läuft über das Abo. Der Starter gibt dem Client in der Umgebung mit: den Anbieter
  „OpenAI-kompatibel“ samt Modellname (`FREEFALL_PROVIDER`), die Adresse einer eigenen Instanz unseres Abo-Zugangs
  am PC (`FREEFALL_OPENAI_COMPATIBLE_BASE_URL`) und die Höchstzahl der Planungsrunden (`FREEFALL_MAX_TURNS`,
  Vorgabe dort 6). Einen Schlüssel braucht es nicht. Ein abgerechneter Schlüssel scheidet aus.
- F13: Die eigene Instanz des Abo-Zugangs bekommt einen eigenen Eintrag im Budget. Eine Planungsrunde ist ein Aufruf.
- F14: Der Abo-Zugang verwirft das Bildschirmbild. Bedingung: Es läuft die Textfassung (`claude_code_openai_shim.py`);
  `marketing_shim.py` gibt Bilder an das Modell weiter und scheidet aus.
  Pflicht ist `SHIM_TOOL_CALLS=1`: Der Planer liest fremden Text, darum darf das Modell keine Werkzeuge der CLI haben.
  Der Planer arbeitet mit der Tabelle der Bedienelemente, die als
  Text in derselben Nachricht steht. Sie hat höchstens 150 Einträge, Namen und Werte sind auf 60 Zeichen gekürzt.
  Ob das für die Probeaufgaben reicht und ob unser Abo-Zugang die Anfrage von Freefall (gestreamt, Inhalt als Liste
  aus Bild und Text) annimmt, misst Stufe 0. Reicht es nicht, ist der nächste Versuch „Bild als Datei“ aus dem
  Entwurf vom 22.12., nicht ein abgerechneter Schlüssel.
- F15: Die Sicherheitsprüfung von Freefall bleibt auf dem mitgelieferten Prüfer ohne Netz.
- F16: Was den Rechner verlässt: der Auftrag, die Namen und Werte der Bedienelemente der einen Ziel-App und die
  Antworten des Planers, über das Abo. Kein Bild (nur unter der Bedingung aus F14), kein Ton, nichts
  aus anderen Fenstern. Der Client verlangt vor
  dem ersten Bild eine Zustimmung zu den Empfängern; der Starter gibt sie mit `--yes` und schließt die Eingabe.
  Freefall merkt sich das in einer Datei im Benutzerordner. Grundlage ist die Abnahme dieses Entwurfs.

### Stopp, Trockenlauf, Rückfragen

- F17: Anhalten beendet den Prozess des Clients samt Kindprozessen. Das Gehirn von Freefall beendet sich selbst,
  sobald der Client weg ist; der Starter meldet erst „beendet“, wenn von beiden kein Prozess mehr läuft. Auf Port 8184
  wartet er danach nur kurz: Ist er dann noch belegt, hält ihn ein fremdes Programm, und der nächste Lauf wird
  abgewiesen (F5).
  Im Modus `background` hält das Programm weder Maus noch Tasten; übrig bleiben kann nur halb getippter Text.
- F18: Zweimal Esc sehen Freefall und unser Sprachdienst zugleich. Beide halten an. Das ist gewollt.
- F19: Im Trockenlauf startet der Starter Freefall mit `--mode dry-run` und ebenfalls mit der Ziel-App, damit es
  nicht den ganzen Schirm aufnimmt. Dafür erfährt der Anschluss, ob Trockenlauf ist. Erst damit darf `kann_trocken`
  für Freefall wahr sein.
- F20: Bestätigungen. Der Client ohne Oberfläche lehnt jede Bestätigung von sich aus ab (Senden, Löschen, Bezahlen,
  Zugangsdaten). Der Planer sucht dann womöglich einen anderen Weg; der Lauf endet trotzdem mit Endwert 0. Die
  einzige Spur ist eine Zeile `log: confirm false: …` am Ende der Ausgabe. Steht sie da, gilt die Aufgabe nicht als
  fertig, sondern endet mit dem Grund „braucht Bestätigung“. Niemand bestätigt automatisch. Das weicht von „ohne
  Rückfrage“ ab und gilt, bis die Sprecherprüfung gebaut ist.
- F21: Zeitgrenze. Die Vorgabe des Clients sind 30 Sekunden, und seine Uhr läuft erst nach dem Start des Gehirns.
  Der Starter setzt `--seconds` auf die Zeitgrenze der Schleife abzüglich der Startzeit und eines Abstands, damit
  der Client vor unserem Wächter aufgibt.
- F22: Mitlesen. Der Client schreibt während des Laufs fast nichts; Ergebnisse, Antworten und Protokoll kommen erst
  am Ende. Unterwegs meldet der Starter nur, dass der Lauf lebt und wie lange schon.

### Was als Erfolg gilt

- F23: Alles, was Freefall ausgibt, gilt als fremder Text: gekürzt, von Steuerzeichen befreit, in Spur und
  Ergebnis, nie im Log. Die Fehlerausgabe kann Fenstertitel nennen und wird ebenso behandelt. Ein Satz in der
  Ausgabe macht eine Aufgabe nie zum Erfolg.
- F24: Endwert 0 allein heißt nicht „fertig“. Als fertig gilt ein Lauf nur bei Endwert 0, wenn die Leitstelle nicht
  angehalten hat, die Ausgabe keine Zeile `stopped: Esc pressed twice` enthält und keine Zeile `log: confirm false`.
  Ein Stopp gilt als gestoppt, nicht als gescheitert.
- F25: Endwert 0 bekommt auch ein Lauf, der mit einer Frage an den Menschen endete; zu erkennen ist das nicht
  sicher. Im Vergleich entscheidet deshalb nie die Meldung von Freefall, sondern die eigene Prüfung der
  Probeaufgabe am Ergebnis.
- F26: Im Rahmen der Probeaufgaben zählt ein Stopp durch den Menschen und ein erschöpftes Tagesbudget als „ohne
  Wert“. Eine verweigerte Bestätigung und eine nicht erkannte Ziel-App zählen als Niederlage. Die Probeaufgaben
  dieser Stufe enthalten kein Senden, Löschen oder Bezahlen.

### Grenzen, die bleiben

- F27: Im Modus `background` lehnt Freefall Tastenkürzel mit Strg, Alt oder Umschalt ab. Aufgaben, die nur so
  gehen, verliert es im Vergleich. Das ist Teil dessen, was der Vergleich zeigen soll.
- F28: „Nie zwei zugleich“ gilt wie bisher nur innerhalb eines Gehirn-Prozesses. Der Starter fährt deshalb selbst
  höchstens eine Aufgabe und lehnt eine zweite ab.

### Woher das Programm kommt

- F29: Für Stufe 0 und den Vergleich wird die veröffentlichte Version 0.3.0 benutzt, die der Betreiber selbst
  installiert. Der Fork im Desktop Space dient zum Lesen und für spätere Änderungen. Aus dem Fork wird in dieser
  Stufe nichts gebaut.

## Stufen (je eigener Plan; Ausrollen und Einschalten mit Ja des Betreibers je Schritt)

0. Messung von Hand, sobald Freefall installiert ist: drei Aufgaben in je einer App über das Abo. Gemessen werden:
   Nimmt unser Abo-Zugang die Anfrage an, kommt der Planer ohne Bild aus, wie lange dauert eine Runde, wie lange
   der Start des Gehirns, wie viele Runden braucht eine Aufgabe. Ergebnis ist ein Befund, kein Code.
1. Starter-Dienst, Anschluss, Tabelle der Ziel-Apps, Trockenlauf-Weitergabe, neue Grund-Sätze und Tests. Das
   braucht kein installiertes Freefall: Die Tests fahren gegen ein Stellvertreter-Programm, das Ausgabe und
   Endwerte nachstellt.
2. Einschalten für einzelne Aufträge über die Leitstelle und Vergleich mit den Probeaufgaben.
3. Ganzer Schirm (Weg C) und Browser, je eigener Entwurf, nur wenn der Vergleich dafür spricht.

Stufe 1 setzt voraus, dass der Zweig `cc/desktop-sprache` abgenommen und zusammengeführt ist.

## Fehlerfälle

- Starter läuft nicht oder antwortet nicht: `bereit()` nennt den Grund, die Aufgabe startet nicht.
- Programm nicht eingerichtet, Installation unvollständig, Port belegt, Abo-Zugang antwortet nicht: ebenso.
- Keine Ziel-App erkannt, App startet nicht, Ziel ist ein abgelehntes Fenster: Aufgabe endet mit Grund.
- Endwert 1: Aufgabe gescheitert oder Zeit abgelaufen (`error: timed out before the task ended`); der Grund aus der
  Fehlerausgabe steht gekürzt im Ergebnis.
- Endwert 2: falscher Aufruf. Das ist ein Fehler im Starter und wird als solcher gemeldet.
- Endwert 3: Ein anderes Freefall läuft. Die Aufgabe endet mit Grund; nichts wird beendet, was der Starter nicht
  selbst gestartet hat.
- Tagesgrenze des Budgets erreicht: Die Aufgabe endet mit diesem Grund.
- Das Gehirn oder der Starter startet neu, während Freefall läuft: Beim nächsten `bereit()` erkennt der Starter
  einen übrig gebliebenen Prozess oder den belegten Port und meldet das, statt still etwas zu beenden.

## Tests

- Starter gegen ein Stellvertreter-Programm: Endwerte 0, 1, 2 und 3, Zeitgrenze, Stopp mitten im Lauf, hartes
  Beenden, Port bleibt belegt, zweite Aufgabe wird abgelehnt, Aufruf ohne Schlüssel wird abgelehnt.
- Erfolg: Endwert 0 mit Stopp-Zeile, mit `log: confirm false`, nach Anhalten durch die Leitstelle, und ohne all das.
- Ziel-App: erkannt, nicht erkannt, geschützt, nicht gestartet.
- Trockenlauf: Der Aufruf trägt `--mode dry-run` und die Ziel-App; steht im Aufgabenbuch nicht klar „nein“, gilt
  Trockenlauf.
- Fremder Text: Steuerzeichen, überlange Ausgabe, Fenstertitel in der Fehlerausgabe, Ausgabe, die wie ein Erfolg
  aussieht, bei Endwert 1.
- Die vorhandenen Tests des Platzhalters zu Adresse und Erreichbarkeit bleiben gültig.
- Kein Test ruft ein Modell, startet Freefall oder klickt.

## Offene Punkte für den Betreiber (alle vier am 23.12.2026 nach der Empfehlung entschieden)

1. Erst eine App je Aufgabe (Weg A), der ganze Schirm später? Empfehlung: ja. Es ist der Teil, der unter Windows
   heute vorgesehen ist.
2. Tagesgrenze für den Planer von Freefall im Abo-Budget. Empfehlung: 150 Aufrufe am Tag, wie beim heutigen
   Desktop-Agenten.
3. Woher das Programm kommt: die veröffentlichte Version, die er selbst installiert (Empfehlung), oder aus dem
   Fork gebaut. Für Weg C wird später ohnehin aus dem Fork gebaut.
4. Der Browser als Ziel schon in dieser Stufe? Empfehlung: noch nicht. Erst Textverarbeitung, Tabellenkalkulation
   und Editor; der Browser folgt mit eigenem Schutz, weil Freefall dort Bank- und Postfach-Seiten nicht erkennt.

## Dem Bauenden überlassen

- Name und Ort von Starter und Anschluss, Aufbau der Tabelle der Ziel-Apps, Wortlaut der Grund-Sätze.
- Wie der Anschluss vom Trockenlauf erfährt, ohne die vorhandenen Tests zu brechen.
- Wie Prozess und Kindprozesse beendet und Ausgabe und Fehlerausgabe ohne Blockieren gelesen werden.
- Der Abstand bei `--seconds` und der Wert für `FREEFALL_MAX_TURNS`.
- Wie lange auf das Fenster einer gestarteten App gewartet wird.
