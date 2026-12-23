# Sperren für Läufe ohne Menschen und Browser-Brücke: Liste fürs Ausrollen

Stand: 2026-12-23. Dies ist ein Plan. Nichts ist zusammengeführt, nichts hochgeladen, nichts neu gebaut, nichts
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
| A | Sperren im Rowboat-Fork: Browser, Shell und Coding-Agent nur in Läufen mit einem Menschen; Schlüssel beim Auflisten der MCP-Server verborgen; ob ein Lauf begleitet ist, setzt der Host nach der Herkunft des Aufrufs | Fork-Zweig `cc/browser-sperre-ohne-menschen`, Kopf `ca9e4ed24`, 14 Commits über `411f37602`, nur lokal | Server der Zentrale und PC-App |
| B | Dienstschlüssel am Werkzeug-Dienst | dieser Zweig `cc/rowboat-browser-bruecke`, Kopf `b2f292fb`, nur lokal | Zentrale |
| C | Browser-Brücke, Schritt 1: Dienst am PC (Port 8159) und Weiterleitung im Werkzeug-Dienst. Noch ohne das Browser-Werkzeug selbst | derselbe Zweig | PC und Zentrale |
| D | Die UI-Brücke meldet sich beim Verbinden als Programm an | äußeres Repo, Commit `4096fb0f`, nur lokal | wirkt erst zusammen mit A |

Paket A ist die Voraussetzung für B und C: Der Entwurf verlangt die Sperre „Browser nur mit Menschen“ und das
Verbergen der Schlüssel, bevor die Brücke erreichbar wird.

## Was heute im Weg steht

Diese vier Punkte müssen vor Schritt 1 erledigt sein. Jeder ist eigene Arbeit mit eigenem Ja.

### V1. Der Sperren-Zweig setzt auf einem älteren Stand auf als dem, der läuft

Gemessen am 23.12.:

- Der Sperren-Zweig beginnt bei `411f37602`. Das ist der Stand, den die gepinnte Rowboat-Kopie auf dem Hauptzweig
  dieses Repos nennt (`spaces/rowboat/rowboat/UPSTREAM.md`).
- An der Zentrale läuft laut den Ausroll-Notizen vom 16.12. ein Bündel aus dem Fork-Zweig `cc/orga-1c`, Kopf
  `ab527aef3`. Die PC-App ist laut ihrem Betriebs-Checkout aus `d4d2eeb37` gebaut. Beides nicht live geprüft.
- `cc/orga-1c` enthält 19 Commits, die dem Sperren-Zweig fehlen. Darunter: die Pfadgrenze für enge Schlüssel, die
  Marke am Lauf, die Kopfzeile für die Organisation und die Korrekturen am hängenden Lauf.

Folge: Würde der Sperren-Zweig so ausgerollt, wie er ist, fielen diese 19 Commits an der Zentrale weg. Enge
Schlüssel mit Pfadgrenze würden dann als Schlüssel ohne Grenze gelesen.

Was zu tun ist: den Sperren-Zweig mit `cc/orga-1c` zusammenbringen, im eigenen Zweig. Eine Probe im Speicher (ohne
Arbeitsbaum, ohne Zweig zu ändern) zeigt 14 Dateien mit zusammen 25 Konfliktstellen:

| Datei (unter `apps/x`) | Stellen |
|---|---|
| `apps/server/src/server.ts` | 4 |
| `packages/core/src/runtime/sessions/sessions.ts` | 4 |
| `apps/server/src/auth-context.ts` | 3 |
| `apps/server/src/core-deps.ts` | 3 |
| `packages/core/src/mcp/mcp.ts` | 2 |
| neun weitere im Kern (`spawn-agent`, `sessions/api`, `tools/domains/mcp`, `exec-tool`, `real-tool-registry`, `runtime`, `tool-registry`, zwei Tests) | je 1 |

Heikel sind drei Stellen, weil dort zwei Regeln denselben Code ändern:

- `sessions.ts`: Beide Seiten ändern, wann eine wartende Nachricht in einen laufenden Lauf gesteuert wird (dort
  „nur bei derselben Marke“, hier „eine Programm-Nachricht nie in einen begleiteten Lauf“). Beide Bedingungen
  müssen gelten.
- `server.ts` und `auth-context.ts`: Beide Seiten lesen eine eigene Kopfzeile und legen sie am Aufruf ab.
- `mcp.ts`: Dort die Markenregel am MCP-Eintrag, hier das Verbergen der Schlüssel.

Danach nötig: alle Tests des Kerns und des Servers neu, Typprüfung, eine unabhängige Prüfung der zusammengeführten
Stellen. Die bisherigen Testzahlen (Kern 1243, Server 219) gelten nur für den Stand vor der Zusammenführung.

### V2. Die Brücke prüft nicht, ob ihre Anmeldung angekommen ist

Paket D schickt beim Verbinden das Feld `unattended`. Ein Rowboat ohne Paket A verwirft das Feld stillschweigend,
und die Brücke merkt es nicht. Empfohlen, zusammen mit V1 zu bauen: Rowboat bestätigt die Anmeldung in seiner
Antwort, und die Brücke lehnt das Senden eines Chats ab, wenn die Bestätigung fehlt. Lesen und Notizen gingen
weiter. Ohne diesen Punkt bleibt nach dem Ausrollen ein stiller Fehlerfall: Wird die App später auf einen älteren
Stand zurückgesetzt, gelten Chats der Brücke wieder als begleitet, ohne dass es jemand sieht.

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

1. Bau im Fork-Arbeitsbaum mit dem Stand aus V1: in `apps/x/packages/core` `npx tsc -p tsconfig.build.json` (ohne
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
Coding-Agent und Browser. Das Werkzeug zum Starten einer Code-Aufgabe ist in jedem Lauf aus.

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

### Schritt 4. Die UI-Brücke meldet sich an (Paket D)

Der Commit liegt schon im äußeren Repo. Eine laufende Sitzung hat das alte Skript geladen. Die Anmeldung gilt für
eine Sitzung erst, wenn ihr Werkzeug-Server `rowboat-ui` neu gestartet ist, also in jeder neuen Sitzung oder nach
einem Neuladen des Werkzeug-Servers.

Probe (ein Agentenlauf, eigenes Ja): Aus einer neuen Sitzung über die UI-Brücke einen Chat schicken, der um einen
Shell-Befehl bittet. Erwartet: Der Agent meldet, dass ihm in diesem Lauf keine Shell zur Verfügung steht. Gegenprobe:
Dieselbe Bitte, vom Betreiber in seiner Oberfläche getippt, wird ausgeführt.

Was der Betreiber sieht: Chats, die ein Programm über die Brücke gestartet hat, antworten weiter, führen aber keine
Befehle aus, starten keinen Coding-Agenten und öffnen keinen Browser.

**Rückweg:** den Commit im äußeren Repo zurücknehmen. Nötig ist das nur, wenn ein Programm über die Brücke Shell
oder Browser wirklich braucht.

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
- **Die Terminal-Kanäle.** Über sie bekommt ein Aufrufer mit Besitzer-Schlüssel oder Einbettungszugang direkt eine
  Shell auf dem Rechner des Servers, ohne Agentenlauf. Paket A ändert daran nichts. Der Befund mit Wegen liegt dem
  Betreiber vor.
- **Zusammenführen der Fork-Zweige in den Hauptzweig des Forks** und das Hochladen. Der Fork ist öffentlich.

## Was ungeprüft bleibt, bis es einmal an der Zentrale gelaufen ist

- Welcher Stand an der Zentrale und in der PC-App wirklich läuft. Schritt 0 klärt das.
- Der zusammengeführte Stand aus V1 existiert noch nicht. Alle bisherigen Tests liefen auf dem Stand davor.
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

1. V1 bauen lassen: den Sperren-Zweig mit dem laufenden Stand zusammenbringen. Ohne das geht Schritt 1 nicht.
2. V2 dazunehmen: Bestätigung der Anmeldung. Empfohlen.
3. Terminal-Kanäle: nur für einen Menschen sperren. Empfohlen, im selben Zug wie V1.
4. Danach, je einzeln: V3, Schritt 0 bis 6 in dieser Reihenfolge.
