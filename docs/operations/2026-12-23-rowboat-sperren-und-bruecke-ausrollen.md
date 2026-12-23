# Sperren für Läufe ohne Menschen und Browser-Brücke: Liste fürs Ausrollen

Stand: 2026-12-23, nach dem Vereinen der Fork-Zweige (V1) und dem Bau der Bestätigung (V2). Dies ist ein Plan.
Nichts ist in einen Hauptzweig zusammengeführt, nichts hochgeladen, keine App und kein Server-Bündel gebaut, nichts
ausgerollt, nichts neu gestartet. Diese Sitzung hat weder die Zentrale noch die laufende App angefasst. Alle Angaben
zum laufenden Stand stammen aus Notizen früherer Ausroll-Schritte und sind als solche markiert.

Entwurf: `docs/superpowers/specs/2026-12-22-rowboat-browser-bruecke-design.md`.
Betrieb der Zentrale: `spaces/rowboat/deploy/headless/README.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen einen
Schritt. Schritte, die nur lesen, sind markiert. Auch sie laufen erst nach einem Ja, weil sie die Zentrale oder die
laufende App berühren.

**Claims:** Vor jedem Schritt an der Zentrale oder an der PC-App zweimal claimen (Workboard im äußeren Repo und
die maschinenweite Koordinationsdatei im Vault), beide sofort committen, nach dem Schritt freigeben. Bei fremdem
aktivem Claim auf Rowboat, der Zentrale oder der PC-App: nicht anfangen, den Betreiber fragen.

## Was ausgerollt würde

| Paket | Inhalt | Wo es liegt | Wo es wirkt |
|---|---|---|---|
| A | Sperren im Rowboat-Fork: Browser, Shell und Coding-Agent nur in Läufen mit einem Menschen (Browser auch in der alten Laufzeit); Schlüssel beim Auflisten der MCP-Server verborgen; ob ein Lauf begleitet ist, setzt der Host nach der Herkunft des Aufrufs; die Einbettung bestätigt die Anmeldung als Programm; Terminal nur für einen Menschen, Terminal-Ausgabe nicht an angemeldete Programme | Fork-Zweig `cc/browser-sperre-ohne-menschen`, Kopf `af90c8c95`, nur lokal. Enthält den laufenden Stand `cc/orga-1c` (`ab527aef3`) als Vorfahr. Der Kopf vor dem Vereinen steht zusätzlich als Zweig `cc/browser-sperre-vor-orga-1c` (`ca9e4ed24`) | Server der Zentrale und PC-App |
| B | Dienstschlüssel am Werkzeug-Dienst | dieser Zweig `cc/rowboat-browser-bruecke`, nur lokal | Zentrale |
| C | Browser-Brücke, Schritt 1: Dienst am PC (Port 8159) und Weiterleitung im Werkzeug-Dienst. Noch ohne das Browser-Werkzeug selbst | derselbe Zweig | PC und Zentrale |
| D | Die UI-Brücke meldet sich beim Verbinden als Programm an (D1) und sendet einen Chat nur, wenn Rowboat die Anmeldung bestätigt hat (D2) | äußeres Repo: D1 Commit `4096fb0f` auf dem Arbeitszweig, D2 Commit `9d768a52` im eigenen Zweig `cc/rowboat-ui-bestaetigung`, beides nur lokal | D1 wirkt erst zusammen mit A. D2 darf erst nach A auf den Arbeitszweig, sonst sendet die Brücke gar keinen Chat mehr |

Paket A ist die Voraussetzung für B und C: Der Entwurf verlangt die Sperre „Browser nur mit Menschen“ und das
Verbergen der Schlüssel, bevor die Brücke erreichbar wird.

## Was heute im Weg steht

V1 und V2 sind seit dem 23.12. lokal gebaut und geprüft. V3 und V4 müssen vor den Schritten erledigt sein, die sie
nennen. Jeder ist eigene Arbeit mit eigenem Ja.

### V1. Der Sperren-Zweig setzte auf einem älteren Stand auf als dem, der läuft (lokal erledigt)

Der Fehler: Die 14 Commits der Sperren begannen bei `411f37602`, dem Stand der gepinnten Rowboat-Kopie auf dem
Hauptzweig dieses Repos. An der Zentrale läuft laut den Ausroll-Notizen vom 16.12. aber ein Bündel aus dem Fork-Zweig
`cc/orga-1c` (`ab527aef3`), die PC-App ist laut ihrem Betriebs-Checkout aus `d4d2eeb37` gebaut (beides nicht live
geprüft). Dem Sperren-Zweig fehlten damit 19 Commits: Pfadgrenze für enge Schlüssel, Marke am Lauf, Kopfzeile für
die Organisation, Korrekturen am hängenden Lauf.

Was gebaut ist: `cc/orga-1c` ist in den Sperren-Zweig zusammengeführt, als Merge-Commit `6164eb136` (Eltern
`ca9e4ed24` und `ab527aef3`, nichts umgeschrieben). 14 Dateien hatten zusammen 25 Konfliktstellen, elf davon nur im
Kopfkommentar. Die drei heiklen Stellen und ihre Lösung:

- `sessions.ts`, Lenken einer wartenden Nachricht in den laufenden Lauf: Beide Bedingungen gelten. Gelenkt wird nur
  die führende Folge wartender Einträge mit derselben Marke, die nicht unbegleitet in einen begleiteten Lauf gingen.
  Der erste Eintrag, der eine Bedingung verletzt, beendet die Folge; nichts überholt ihn. **Geändertes Verhalten:**
  Eine Nachricht des Betreibers hinter einer zurückgehaltenen Programm-Nachricht wartet jetzt, statt vorgezogen zu
  werden. Ist der laufende Lauf nicht lesbar, wird nichts gelenkt.
- `server.ts` und `auth-context.ts`: ein Speicher je Anfrage mit Schlüsselart, Anmeldung als Programm, Pfadgrenze
  und Marke. Ein enger Schlüssel behält seine Pfadgrenze und ist nie ein Mensch.
- `mcp.ts`: Die Markenregel am aufgelösten MCP-Eintrag läuft immer, Fehlertexte bleiben verdeckt.

Geprüft: eine unabhängige Prüfung des Merge-Commits (alle 25 Stellen und die Stellen, die git selbst vereint hat;
kein Test einer Seite fehlt oder ist abgeschwächt), danach eine zweite für die Commits darauf. Tests auf dem
Endstand `af90c8c95`, unter Windows:

| Lauf | Ergebnis |
|---|---|
| Kern, Ordner `runtime`, `security`, `mcp`, `spaces`, `todo` (auf `a14fc6f28`; der letzte Commit ändert den Kern nicht) | 78 Dateien, 1380 Tests grün |
| Server | 320 grün, 2 rot, 1 Datei lädt nicht |
| geteiltes Paket, Einbettungs-Kanäle | 5 grün |
| Typprüfung Kern, Bau des Kerns | 0 Fehler |
| Typprüfung Server, App | nur die bekannten Fehler um `@x/client` (6 und 9) |

Rot am Server sind die drei bekannten Fälle: zwei Tests setzen Unix voraus (Dateirechte, Prozess 1), eine
Testdatei lädt nicht, weil `@x/client` nicht übersetzt ist. Die ganze Kernsuite lief nicht als mein Lauf; ein Lauf
des Umsetzers zeigte dort wechselnde Zeitüberschreitungen in Dateien, die keine Seite geändert hat.

Die unabhängige Prüfung fand dabei eine ältere Lücke der Sperren selbst: Über die alte Laufzeit (`runs:create`,
`runs:createMessage`) lief der eingebaute Browser ohne Menschen. Behoben in `7866a692e`: Der Browser läuft nur noch
in einem ausdrücklich begleiteten Lauf. In der alten Laufzeit gibt es ihn damit gar nicht mehr; die Oberfläche
nutzt sie nicht.

### V2. Die Brücke prüfte nicht, ob ihre Anmeldung angekommen ist (lokal erledigt)

Paket D1 schickt beim Verbinden das Feld `unattended`. Ein Rowboat ohne Paket A verwirft das Feld stillschweigend.
Gebaut sind beide Hälften:

- Fork, `07632a048`: Rowboat bestätigt die Anmeldung in seiner Begrüßung mit `unattended: true`. Ohne Anmeldung
  fehlt das Feld.
- Äußeres Repo, `9d768a52` im Zweig `cc/rowboat-ui-bestaetigung` (106 Tests grün): Die Brücke legt ohne diese
  Bestätigung keine Sitzung an und sendet keinen Chat. Lesen, Auflisten und Notizen gehen weiter.

Die zweite Hälfte liegt bewusst nicht auf dem Arbeitszweig des äußeren Repos: Die Werkzeug-Profile laden das Skript
von dort, und gegen das heute laufende Rowboat wäre das Chat-Senden über die Brücke in jeder neuen Sitzung aus.
Sie kommt in Schritt 4 dazu.

### V3. Dieser Zweig ist hinter dem Hauptzweig

Gemessen gegen `origin/master` (`49c86c2d`): dem Zweig fehlen 123 Commits, er hat 34 eigene. Fünf Dateien haben
beide Seiten geändert. Die Probe im Speicher zeigt drei Konfliktstellen, je eine in:

- `spaces/rowboat/deploy/headless/bauen.ps1`
- `spaces/rowboat/tests/test_headless_deploy.py`
- `spaces/rowboat/tests/test_zentrale_skill.py`

`README.md` und `mcp-eintrag.json` im selben Ordner lassen sich ohne Konflikt zusammenführen. Nach der
Zusammenführung die Tests unter `spaces/rowboat/tests` neu laufen lassen.

### V4. Die gepinnte Rowboat-Kopie

Im Workboard steht seit dem 16.12.: „SPERRE: kein volles bauen.ps1, bis die gepinnte Rowboat-Kopie in vibemind-os
abgeglichen ist“. Grund: Ein volles `bauen.ps1` baut den Server aus der gepinnten Kopie. Die nennt auf dem
Hauptzweig `411f37602`, im Betriebs-Checkout der PC-App `d4d2eeb37`. Beide sind älter als das, was an der Zentrale
läuft. Ein voller Lauf brächte den alten Kern zurück.

Diese Liste kommt ohne volles `bauen.ps1` aus. Die Sperre bleibt bestehen, bis die Kopie auf den Stand aus V1
abgeglichen ist (Schritt 3 unten macht das für die PC-App).

## Reihenfolge

Server und App vertragen sich in jeder Mischung: Ein alter Server übergeht die neue Kopfzeile der App, eine alte App
übergeht das neue Feld der Brücke. Deshalb darf zwischen den Schritten Zeit liegen. Die Regel „begleitet nach
Herkunft“ greift für die UI-Brücke aber erst, wenn Schritt 1, 3 und 4 alle erledigt sind.

### Schritt 0. Stand lesen (nur lesen)

An der Zentrale:

- `cd ~/rowboat-headless && docker compose ps rowboat-server` zeigt healthy.
- `sha256sum app/rowboat-server.cjs` und die vorhandenen Sicherungen `app.vor-*` notieren. Die Prüfsumme sagt, ob
  wirklich der Stand vom 16.12. läuft (V1 baut darauf).
- `docker compose exec rowboat-server node rowboat-server.cjs scoped-key list`: jeden Eintrag notieren. Wichtig sind
  Einträge mit `paths=` und Einträge mit einem Kanal, der mit `terminal:` beginnt.
- Im Datenordner nachsehen, ob vorgefertigte Agenten (`agents/`) oder Hintergrund-Aufgaben eingerichtet sind, die
  Shell oder Coding-Agent brauchen. Nach Schritt 1 bekämen sie beides nicht mehr.
- Kein Lauf in Arbeit: keine Datei unter `~/rowboat-data/storage/turns`, die jünger als 3 Minuten ist.

Am PC:

- Stand des Betriebs-Checkouts der App und der Pin in dessen `spaces/rowboat/rowboat/UPSTREAM.md`.
- Ob die App im Fern-Modus an der Zentrale hängt (Fern-Datei vorhanden).
- `logs\rowboat\waechter.log`: letzter Lauf mit `probe=ok`, kein `live=fehlt`.

Was der Betreiber sieht: nichts ändert sich.

### Schritt 1. Rowboat-Server an der Zentrale tauschen (Paket A, schmal)

Regel: Den Server nur schmal ausrollen. Nicht im Betriebs-Checkout bauen, kein volles `bauen.ps1`, nur die eine
Datei `rowboat-server.cjs` tauschen, nur diesen einen Dienst neu starten.

1. Bau im Fork-Arbeitsbaum mit dem Stand aus V1 (`af90c8c95`): in `apps/x/packages/core` `npx tsc -p tsconfig.build.json` (ohne
   den Ausgabeordner vorher zu löschen), dann in `apps/x/apps/server` `node scripts/build-headless.mjs`. Prüfsumme der
   erzeugten `rowboat-server.cjs` notieren.
2. An der Zentrale sichern: `cp -a ~/rowboat-headless/app ~/rowboat-headless/app.vor-sperren-<JJJJMMTT>`.
3. Nur `rowboat-server.cjs` übertragen, Prüfsumme an der Zentrale gegen die aus 1 prüfen.
4. `docker compose build rowboat-server`, dann `docker compose up -d --no-deps rowboat-server`.
5. Prüfen: Dienst healthy, `/health` antwortet mit 200 (über die Adresse prüfen, über die der PC den Server erreicht,
   die lokale Adresse täuscht), in den Logs der letzten zwei Minuten keine Fehler.

Was der Betreiber sieht: Seine Chats in der App laufen wie vorher, mit Shell und Browser. Für ihn ändert sich an
dieser Stelle nichts, weil die App noch keine neue Kopfzeile schickt.

Was sich für Programme ändert, sofort: Ein Aufruf mit eingeschränktem Schlüssel startet nur noch Läufe ohne Shell,
Coding-Agent und Browser. Das Werkzeug zum Starten einer Code-Aufgabe ist in jedem Lauf aus. Die Terminal-Kanäle
gehen nur noch mit dem Besitzer-Schlüssel ohne Programm-Kopfzeile. Läufe über die alte Laufzeit (`runs:create`)
bekommen keinen Browser mehr. Eine Nachricht hinter einer zurückgehaltenen Programm-Nachricht wartet (V1).

**Rückweg:** Sicherung aus 2 zurückkopieren, Prüfsumme prüfen, `docker compose build rowboat-server`,
`docker compose up -d --no-deps rowboat-server`, dann Schritt 2. Die Sicherung ist der Stand vom 16.12. und kennt
die Pfadgrenze. Wer noch weiter zurückgeht (vor den 15.12.), muss vorher alle Schlüssel mit `paths=` entfernen,
sonst liest der alte Server sie als Schlüssel ohne Grenze.

### Schritt 2. Live-Kanal am PC prüfen (nach jedem Neustart des Servers)

Nach einem Neustart des Servers hat die Einbettung am PC früher ihren Live-Kanal verloren: Nachrichten kamen an,
aber Zwischenstände, Antworten und Rückfragen erschienen nicht.

- Im Wächter-Log steht beim nächsten Lauf `probe=ok` und kein `live=fehlt`.
- Die UI-Brücke listet die Chats.
- Fehlt der Kanal zweimal in Folge, startet der Wächter die Einbettung selbst neu. Ein Neustart des Fensters der
  umgebenden App hilft nicht.

Was der Betreiber sieht: Er schickt eine kurze Nachricht in einen Chat, und die Antwort erscheint laufend.

### Schritt 3. PC-App neu bauen (Paket A)

1. Gepinnte Kopie abgleichen, in einem eigenen Arbeitsbaum dieses Repos auf dem Betriebsstand, nie im
   Betriebs-Checkout: `python spaces/rowboat/scripts/sync_desktop.py` mit dem Fork-Stand aus V1. `UPSTREAM.md` nennt
   danach diesen Stand. Committen, Zweig hochladen (eigenes Ja), Betriebs-Checkout losgelöst nachziehen.
2. Einbettung bewusst stoppen, damit der Wächter sie während des Baus nicht neu startet: Stopp-Marker setzen, die
   Startkette an ihrer einen Wurzel beenden, die geplante Aufgabe der Einbettung stoppen, Instanzsperre abwarten.
3. Im Betriebs-Checkout bauen: `python spaces/rowboat/scripts/start_desktop.py --build-embed`.
4. Stopp-Marker entfernen, die geplante Aufgabe starten, dann Schritt 2.

Was der Betreiber sieht: Die eingebettete Ansicht ist für die Dauer des Baus weg und kommt danach wieder. Seine
eigenen Chats haben weiter Shell und Browser.

**Rückweg:** Einbettung stoppen wie in 2, Betriebs-Checkout losgelöst auf den in Schritt 0 notierten Stand zurück,
bauen, starten. Server und App lassen sich einzeln zurücknehmen.

### Schritt 4. Die UI-Brücke meldet sich an und verlangt die Bestätigung (Paket D)

Voraussetzung: Schritt 1 und Schritt 3 sind gelaufen (Server und App bestätigen die Anmeldung).

1. Den Zweig `cc/rowboat-ui-bestaetigung` (`9d768a52`) im äußeren Repo auf den Arbeitszweig übernehmen. D1
   (`4096fb0f`) liegt dort schon.
2. Eine laufende Sitzung hat das alte Skript geladen. Die Änderung gilt für eine Sitzung erst, wenn ihr
   Werkzeug-Server `rowboat-ui` neu gestartet ist, also in jeder neuen Sitzung oder nach einem Neuladen des
   Werkzeug-Servers.

Probe (ein Agentenlauf, eigenes Ja): Aus einer neuen Sitzung über die UI-Brücke einen Chat schicken, der um einen
Shell-Befehl bittet. Erwartet: Der Agent meldet, dass ihm in diesem Lauf keine Shell zur Verfügung steht. Gegenprobe:
Dieselbe Bitte, vom Betreiber in seiner Oberfläche getippt, wird ausgeführt.

Was der Betreiber sieht: Chats, die ein Programm über die Brücke gestartet hat, antworten weiter, führen aber keine
Befehle aus, starten keinen Coding-Agenten und öffnen keinen Browser. Meldet die Brücke stattdessen „Rowboat hat die
Anmeldung als Programm nicht bestätigt“, läuft in der App noch der alte Stand (Schritt 3 fehlt oder wurde
zurückgenommen).

**Rückweg:** die Übernahme aus 1 im äußeren Repo zurücknehmen. Nötig ist das, wenn die App auf einen Stand ohne
Paket A zurückgeht und Programme trotzdem Chats senden sollen; sie laufen dann wieder wie begleitet.

### Schritt 5. Dienstschlüssel am Werkzeug-Dienst (Paket B)

Voraussetzung: V3 erledigt. Reihenfolge ohne Lücke, wie in der README unter „Dienstschlüssel einrichten“:

1. Nur die Dateien des Werkzeug-Dienstes und das Einrichte-Skript übertragen (`bauen.ps1 -NurWerkzeuge`, kein
   voller Lauf). Den Dienst danach nicht sofort neu bauen: ohne Schlüssel lehnt der neue Dienst jeden Aufruf ab.
2. An der Zentrale `bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh`. Das Skript erzeugt den Schlüssel dort,
   trägt ihn in die Einstellungen des Dienstes und in die MCP-Konfiguration von Rowboat ein, gibt ihn nie aus und
   startet nichts neu.
3. Das laufende Abbild festhalten (`docker tag rowboat-werkzeuge:local rowboat-werkzeuge:vor-dienstschluessel`, nur
   beim ersten Mal), dann `docker compose up -d --build --no-deps rowboat-werkzeuge`.
4. Prüfen: `/health` des Dienstes nennt `"zugang": "gesetzt"`, ein Aufruf ohne Schlüssel bekommt 401, ein
   Werkzeug-Aufruf aus dem Chat geht durch. Meldet der Chat 401, den Rowboat-Server einmal neu starten (eigenes Ja,
   danach Schritt 2).

Was der Betreiber sieht: Die Werkzeuge der Zentrale gehen im Chat wie vorher. Beim Auflisten der MCP-Server zeigt
Rowboat den Schlüssel nicht (das kommt aus Paket A).

**Rückweg:** `docker tag rowboat-werkzeuge:vor-dienstschluessel rowboat-werkzeuge:local`, dann
`docker compose up -d --no-build --force-recreate --no-deps rowboat-werkzeuge`. Die eingetragenen Zeilen dürfen
stehen bleiben, der alte Dienst stört sich nicht daran.

### Schritt 6. Browser-Brücke am PC (Paket C, Schritt 1)

1. Schlüssel der Brücke anlegen: einen neuen Wert erzeugen und an zwei Stellen eintragen, im Tresor am PC und in den
   Einstellungen des Werkzeug-Dienstes an der Zentrale. Den Wert nie ausgeben.
2. Firewall-Regel am PC für Port 8159, nur von der Zentrale. Das Start-Skript legt sie nicht an.
3. Die geplante Aufgabe anlegen: `pwsh -File spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Install`.
4. Den Werkzeug-Dienst an der Zentrale neu erzeugen, damit er den Schlüssel der Brücke liest.

Was der Betreiber sieht: Bittet er in einem eigenen Chat um eine Browser-Aktion am PC, meldet der Agent „Browser MCP
ist am PC nicht eingerichtet.“ Das zeigt, dass die Kette Zentrale, Werkzeug-Dienst, PC steht. Ein Fenster zur
Bestätigung erscheint in diesem Schritt noch nicht, weil das Browser-Werkzeug fehlt (siehe „Nicht in dieser
Liste“). Ist der Dienst am PC aus, lautet die Meldung „PC ist aus“.

**Rückweg:** `pc_browser_aufgabe.ps1 -Remove`, Firewall-Regel entfernen. Der Werkzeug-Dienst meldet dann „PC ist
aus“.

## Nicht in dieser Liste

- **Das Browser-Werkzeug selbst (Schritt 2 des Entwurfs).** Es kommt aus dem Netz. Laden und Starten braucht ein
  eigenes Ja. Die Chrome-Erweiterung fügt der Betreiber selbst hinzu und gibt sie selbst frei.
- **Zwei Reste beim Terminal.** Paket A sperrt Starten, Tippen und Lesen für alle, die kein Mensch sind
  (`dbdb3751f`, `c99af85ba`, `af90c8c95`). Offen bleibt: Die Kanäle `codeSession:delete` und `codeSession:setDone`
  beenden das Terminal einer Code-Sitzung ohne diese Prüfung. Und ein Programm mit dem Besitzer-Schlüssel, das
  sich nicht als Programm meldet, gilt weiter als Mensch; das ist die Grundannahme der ganzen Regel.
- **Marke bei Läufen aus Aufgaben und Spaces.** Sie tragen „begleitet oder nicht“ vom Host, aber keine Marke. Das
  hat der laufende Stand nie gebaut; es gehört zur Arbeit an Organisation und Marken.
- **Zusammenführen der Fork-Zweige in den Hauptzweig des Forks** und das Hochladen. Der Fork ist öffentlich.

## Was ungeprüft bleibt, bis es einmal an der Zentrale gelaufen ist

- Welcher Stand an der Zentrale und in der PC-App wirklich läuft. Schritt 0 klärt das.
- Der zusammengeführte Stand aus V1 ist nur unter Windows und nur in Tests gelaufen, nie als gebautes Bündel und
  nie an der Zentrale oder in der App.
- Eine wartende Nachricht eines Programms kann nach einem gescheiterten Schritt den begleiteten Lauf des
  Betreibers schließen (er ist danach nicht mehr fortsetzbar). Das kommt aus dem laufenden Stand und verletzt
  keine der Regeln; ob es so bleiben soll, ist offen.
- Das Zusammenspiel über drei Stationen: Brücke meldet sich an, App reicht die Kopfzeile weiter, Server setzt den
  Lauf auf unbegleitet. Jede Station ist einzeln getestet, die Kette als Ganzes nie. Für den Hauptprozess der App
  gibt es keine Tests, nur die Typprüfung.
- Das Einrichte-Skript für den Dienstschlüssel lief nie auf dem echten Rechner der Zentrale.
- Ob ein Programm an der Zentrale mit eingeschränktem Schlüssel Läufe startet, die Shell oder Browser brauchen. Im
  Code der bekannten Programme ist keines gefunden, die ausgestellten Schlüssel sind nicht gelesen.
- Ob eingerichtete Agenten oder Hintergrund-Aufgaben an der Zentrale das abgeschaltete Werkzeug zum Starten einer
  Code-Aufgabe nutzen.
- Die Fristen der Brücke (30 s Fenster, 50 s Aufruf, 55 s Weiterleitung) gegen den echten Abbruch von Rowboat nach
  60 s.
- Zwei Tests des Servers sind unter Windows immer rot, weil sie Unix voraussetzen. Sie liefen nie unter Linux gegen
  diesen Stand.

## Offene Entscheidungen des Betreibers

1. Die Terminal-Sperre behalten oder zurücknehmen. Sie beruht auf einer weitergegebenen mündlichen Erlaubnis, nicht
   auf einem getippten Ja. Zurücknehmen in dieser Reihenfolge: `af90c8c95`, `c99af85ba`, dann `dbdb3751f`
   (`07632a048` bleibt, es gehört zu V2). Empfohlen: behalten.
2. Die geänderte Lenkregel aus V1 („nichts überholt“) so lassen. Empfohlen: ja.
3. Danach, je einzeln: V3, Schritt 0 bis 6 in dieser Reihenfolge. Zusammenführen und Hochladen der Fork-Zweige
   bleibt ein eigener Schritt.
