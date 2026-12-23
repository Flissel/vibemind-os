# Sperren für Läufe ohne Menschen und Browser-Brücke: Liste fürs Ausrollen

Stand: 2026-12-23, 14:40. Schritt 0 bis 4 sind ausgerollt, V3 ist lokal erledigt. Offen sind Schritt 5 und 6, je mit
eigenem Ja des Betreibers.

Wer was getan hat: Die Schritte 0 bis 4 hat die Koordinations-Sitzung ausgeführt, je mit Ja des Betreibers. Die
Angaben dazu unten (Uhrzeiten, Stände, Prüfergebnisse) stammen aus ihrer Meldung und sind hier nicht nachgeprüft.
Die Sitzung, die diese Liste schreibt, hat weder die Zentrale noch die laufende App angefasst. Sie hat die Zweige
gebaut und V3 lokal zusammengeführt; in den Hauptzweig dieses Repos ist davon nichts zusammengeführt und nichts
hochgeladen.

| Schritt | Stand |
|---|---|
| 0 Stand lesen | erledigt. An der Zentrale lief genau der Stand vom 16.12. |
| 1 Server der Zentrale | erledigt 13:39. `rowboat-server.cjs` aus `af90c8c95`, Sicherung `app.vor-sperren-20261223`, Dienst healthy |
| 2 Live-Kanal am PC | erledigt, der Kanal steht |
| 3 PC-App | erledigt 14:02. Abgleich der gepinnten Kopie als Commit `97ab072f` im Zweig `cc/rowboat-sperren-abgleich` (hochgeladen, nicht im Hauptzweig), Betriebs-Checkout der App losgelöst darauf |
| 4 UI-Brücke | erledigt 14:18. `cc/rowboat-ui-bestaetigung` als Merge `6e281764` auf dem Arbeitszweig des äußeren Repos. Die App bestätigt die Anmeldung als Programm, ein Terminal-Aufruf als Programm wird abgelehnt. Probe 14:32: Programm-Chat bekommt keine Shell; Gegenprobe des Betreibers steht aus |
| V3 dieser Zweig | lokal erledigt, siehe unten |
| 5 Dienstschlüssel | offen, eigenes Ja. Was genau geschieht, steht unter Schritt 5 |
| 6 Browser-Brücke am PC | offen, eigenes Ja |

Entwurf: `docs/superpowers/specs/2026-12-22-rowboat-browser-bruecke-design.md`.
Betrieb der Zentrale: `spaces/rowboat/deploy/headless/README.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen einen
Schritt. Schritte, die nur lesen, sind markiert. Auch sie laufen erst nach einem Ja, weil sie die Zentrale oder die
laufende App berühren.

**Claims:** Vor jedem Schritt an der Zentrale oder an der PC-App zweimal claimen (Workboard im äußeren Repo und
die maschinenweite Koordinationsdatei im Vault), beide sofort committen, nach dem Schritt freigeben. Bei fremdem
aktivem Claim auf Rowboat, der Zentrale oder der PC-App: nicht anfangen, den Betreiber fragen.

## Was ausgerollt wird

Paket A und D laufen seit dem 23.12. (Schritt 1, 3 und 4). Paket B und C sind offen. Die Spalte „Wo es liegt“
nennt die Zweige; der Fork-Zweig ist weiter nur lokal.

| Paket | Inhalt | Wo es liegt | Wo es wirkt |
|---|---|---|---|
| A | Sperren im Rowboat-Fork: Browser, Shell und Coding-Agent nur in Läufen mit einem Menschen (Browser auch in der alten Laufzeit); Schlüssel beim Auflisten der MCP-Server verborgen; ob ein Lauf begleitet ist, setzt der Host nach der Herkunft des Aufrufs; die Einbettung bestätigt die Anmeldung als Programm; Terminal nur für einen Menschen, Terminal-Ausgabe nicht an angemeldete Programme | Fork-Zweig `cc/browser-sperre-ohne-menschen`, Kopf `af90c8c95`, nur lokal. Enthält den laufenden Stand `cc/orga-1c` (`ab527aef3`) als Vorfahr. Der Kopf vor dem Vereinen steht zusätzlich als Zweig `cc/browser-sperre-vor-orga-1c` (`ca9e4ed24`) | Server der Zentrale und PC-App |
| B | Dienstschlüssel am Werkzeug-Dienst | dieser Zweig `cc/rowboat-browser-bruecke`, nur lokal | Zentrale |
| C | Browser-Brücke, Schritt 1: Dienst am PC (Port 8159) und Weiterleitung im Werkzeug-Dienst. Noch ohne das Browser-Werkzeug selbst | derselbe Zweig | PC und Zentrale |
| D | Die UI-Brücke meldet sich beim Verbinden als Programm an (D1) und sendet einen Chat nur, wenn Rowboat die Anmeldung bestätigt hat (D2) | äußeres Repo: D1 Commit `4096fb0f` auf dem Arbeitszweig, D2 Commit `9d768a52` im eigenen Zweig `cc/rowboat-ui-bestaetigung`, beides nur lokal | D1 wirkt erst zusammen mit A. D2 darf erst nach A auf den Arbeitszweig, sonst sendet die Brücke gar keinen Chat mehr |

Paket A ist die Voraussetzung für B und C: Der Entwurf verlangt die Sperre „Browser nur mit Menschen“ und das
Verbergen der Schlüssel, bevor die Brücke erreichbar wird.

## Was im Weg stand

V1, V2 und V3 sind erledigt. V4 gilt weiter: kein volles `bauen.ps1`.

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

### V3. Dieser Zweig war hinter dem Hauptzweig (lokal erledigt)

Vor dem Zusammenführen fehlten dem Zweig 131 Commits des Hauptzweigs (`origin/master`, `e43c1b4a`), er hatte 36
eigene. Der Hauptzweig ist als Merge-Commit `ca98f93e` in den Zweig geholt (Eltern `7a5b189b` und `e43c1b4a`,
nichts umgeschrieben). Danach: 0 Commits hinter dem Hauptzweig, 37 davor. Nur lokal, nichts hochgeladen.

Fünf Dateien hatten beide Seiten geändert. Drei hatten je eine Konfliktstelle:

- `spaces/rowboat/deploy/headless/bauen.ps1`: beide Seiten gelten. Der volle Lauf überträgt den Skill der
  Vorbilder-Suche, und der Schlusshinweis nennt den Dienstschlüssel vor dem Start und beide Profile.
- `spaces/rowboat/tests/test_headless_deploy.py`: beide Seiten gelten. Die Vorlage `mcp-eintrag.json` trägt den
  Platzhalter-Kopf am Werkzeug-Dienst und den Eintrag der Vorbilder-Suche.
- `spaces/rowboat/tests/test_zentrale_skill.py`: beide Seiten untereinander. Die Tests zu `pc_browser` und zum
  Dienstschlüssel bleiben, der Test zur Vorbilder-Suche kommt dazu.

`README.md` und `mcp-eintrag.json` im selben Ordner hat git ohne Konflikt vereint. `bauen.ps1` ist auf Syntax
geprüft, aber nicht gelaufen.

Tests auf dem vereinten Stand, unter Windows:

| Lauf | Ergebnis |
|---|---|
| alle Tests unter `spaces/rowboat/tests` | 2805 grün, 11 übersprungen, 2 rot |
| davon die Browser-Brücke (`test_pc_browser*.py`, `test_werkzeuge_browser_relay.py`) | 500 grün |
| davon Dienstschlüssel und Ausroll-Dateien (`test_headless_deploy.py`, `test_zentrale_skill.py`, `test_werkzeuge_server.py`, `test_werkzeuge_dienstschluessel_skript.py`, `test_werkzeuge_zugang*.py`) | 227 grün, 6 übersprungen |

Die zwei roten Tests stehen in `test_agenten_verzeichnis.py`: Der Space `musik` steht im Verzeichnis der Bereiche,
hat aber keine Rolle im Skript des Agenten-Verzeichnisses. Das ist auf dem Hauptzweig genauso rot und war es in
diesem Zweig schon vor dem Zusammenführen; die Eingaben dieser Tests sind auf beiden Seiten gleich.

### V4. Die gepinnte Rowboat-Kopie

Im Workboard steht seit dem 16.12.: „SPERRE: kein volles bauen.ps1, bis die gepinnte Rowboat-Kopie in vibemind-os
abgeglichen ist“. Grund: Ein volles `bauen.ps1` baut den Server aus der gepinnten Kopie. Die nennt auf dem
Hauptzweig `411f37602`, im Betriebs-Checkout der PC-App `d4d2eeb37`. Beide sind älter als das, was an der Zentrale
läuft. Ein voller Lauf brächte den alten Kern zurück.

Diese Liste kommt ohne volles `bauen.ps1` aus. Die Sperre bleibt bestehen.

Stand 23.12.: Schritt 3 hat die Kopie abgeglichen, aber nur im Zweig `cc/rowboat-sperren-abgleich` (`97ab072f`),
auf dem der Betriebs-Checkout der App jetzt steht. Im Hauptzweig dieses Repos und damit auch in diesem Zweig nennt
`spaces/rowboat/rowboat/UPSTREAM.md` weiter `411f37602`. Ein voller Lauf baut aus dem Ordner, den `-Quelle` nennt;
die Vorgabe ist die Kopie im Betriebs-Checkout der App. Aus der Kopie des Hauptzweigs gebaut käme weiter der alte
Kern. Ein voller Lauf überträgt außerdem die Dateien aller Dienste und alle Skills, also viel mehr, als Schritt 5
braucht. Die Koordination hält die Sperre aufrecht, bis der Abgleich im Hauptzweig liegt.

## Reihenfolge

Server und App vertragen sich in jeder Mischung: Ein alter Server übergeht die neue Kopfzeile der App, eine alte App
übergeht das neue Feld der Brücke. Deshalb darf zwischen den Schritten Zeit liegen. Die Regel „begleitet nach
Herkunft“ greift für die UI-Brücke aber erst, wenn Schritt 1, 3 und 4 alle erledigt sind.

### Schritt 0. Stand lesen (nur lesen)

**Erledigt am 23.12.** An der Zentrale lief genau der Stand vom 16.12.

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

**Erledigt am 23.12. um 13:39.** `rowboat-server.cjs` aus `af90c8c95`, Sicherung `app.vor-sperren-20261223`, Dienst
healthy.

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

**Erledigt am 23.12. nach Schritt 1.** Der Kanal steht. Der Schritt gilt weiter nach jedem Neustart des Servers.

Nach einem Neustart des Servers hat die Einbettung am PC früher ihren Live-Kanal verloren: Nachrichten kamen an,
aber Zwischenstände, Antworten und Rückfragen erschienen nicht.

- Im Wächter-Log steht beim nächsten Lauf `probe=ok` und kein `live=fehlt`.
- Die UI-Brücke listet die Chats.
- Fehlt der Kanal zweimal in Folge, startet der Wächter die Einbettung selbst neu. Ein Neustart des Fensters der
  umgebenden App hilft nicht.

Was der Betreiber sieht: Er schickt eine kurze Nachricht in einen Chat, und die Antwort erscheint laufend.

### Schritt 3. PC-App neu bauen (Paket A)

**Erledigt am 23.12. um 14:02.** Abgleich als Commit `97ab072f` im Zweig `cc/rowboat-sperren-abgleich`
(hochgeladen, nicht im Hauptzweig), Betriebs-Checkout der App losgelöst darauf.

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

**Erledigt am 23.12. um 14:18.** Merge `6e281764` auf dem Arbeitszweig des äußeren Repos. Gelesen: Die App bestätigt
die Anmeldung als Programm, ein Terminal-Aufruf als Programm wird abgelehnt. Die Probe unten lief laut Koordination
um 14:32 mit echtem Modell: Ein Chat, den ein Programm über die Brücke schickt, bekommt keine Shell. Die Gegenprobe
des Betreibers in seiner Oberfläche steht aus.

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

Voraussetzungen, beide erfüllt: V3 ist erledigt, und Paket A läuft an der Zentrale (Schritt 1). Seit Paket A zeigt
Rowboat den Schlüssel beim Auflisten der MCP-Server nicht mehr.

Der Lauf startet aus dem Arbeitsbaum dieses Zweigs. Der Hauptzweig und der Betriebs-Checkout kennen den neuen
Dienst und das Einrichte-Skript noch nicht. Soll er aus dem Hauptzweig starten, kommt vorher das Zusammenführen
dieses Zweigs dazu (eigenes Ja).

#### 5.1 Was übertragen wird

Befehl am PC: `pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurWerkzeuge`. Das ist kein voller Lauf: kein
npm-Bau, kein Server-Bündel, keine Skills. Das Skript legt an der Zentrale `~/rowboat-headless/werkzeuge` an, falls
der Ordner fehlt, und kopiert elf Dateien. Es löscht nichts, überschreibt aber Dateien gleichen Namens ohne
Sicherung, und es startet nichts.

Die Spalte „gegenüber dem Hauptzweig“ vergleicht mit `origin/master` (`e43c1b4a`). Was heute an der Zentrale liegt,
ist nicht gelesen.

| Ziel an der Zentrale | Datei | gegenüber dem Hauptzweig |
|---|---|---|
| `~/rowboat-headless/werkzeuge/` | `server.py` | geändert: verlangt den Dienstschlüssel, bringt das Werkzeug `pc_browser` mit |
| | `pc_browser_relay.py` | neu |
| | `Dockerfile` | geändert: kopiert das neue Modul mit |
| | `github_lesen.py`, `gitea_lesen.py`, `pc_suche_relay.py` | gleich |
| `~/rowboat-headless/` | `werkzeuge-dienstschluessel.sh` | neu |
| | `mcp-eintrag.json` | geändert. Nur eine Vorlage zum Nachlesen, Rowboat liest sie nicht |
| | `compose.yml` | gleich. Enthält den Dienst der Vorbilder-Suche in eigenem Profil; er startet dadurch nicht |
| | `.dockerignore` | gleich |
| | `werkzeuge-zugang-eintragen.sh` | gleich |

Nicht übertragen werden: der Rowboat-Server, die Skills, `werkzeuge.env`, irgendein Schlüssel. Der Skill
`zentrale-werkzeuge` an der Zentrale bleibt der alte und nennt `pc_browser` nicht.

Davor, weil das Skript nicht sichert (nur lesen und kopieren an der Zentrale, gehört zum selben Ja):

```sh
cd ~/rowboat-headless
sha256sum compose.yml .dockerignore mcp-eintrag.json werkzeuge-zugang-eintragen.sh werkzeuge/*   # was liegt heute da
mkdir -m 0700 vor-dienstschluessel-20261223
cp -a compose.yml .dockerignore mcp-eintrag.json werkzeuge-zugang-eintragen.sh werkzeuge vor-dienstschluessel-20261223/
```

Dieselbe `sha256sum`-Zeile am PC in der Git-Bash, im Ordner `spaces/rowboat/deploy/headless` dieses Arbeitsbaums,
gibt die Gegenwerte (die Dateien liegen dort mit denselben Zeilenenden wie an der Zentrale). Der Vergleich zeigt vor
dem Übertragen, welche der elf Dateien sich an der Zentrale wirklich ändern. Erwartet sind `server.py`, `Dockerfile`
und `mcp-eintrag.json`; `compose.yml` und `.dockerignore` nur, wenn an der Zentrale noch der Stand vor der
Vorbilder-Suche liegt. Zeigt `compose.yml` dort etwas, das der Hauptzweig nicht hat, erst klären und nicht
übertragen.

#### 5.2 Was das Einrichte-Skript anfasst

Befehl an der Zentrale: `bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh`. Es fasst genau zwei Dateien an:

- `~/rowboat-headless/werkzeuge.env`: setzt die eine Zeile `WERKZEUGE_ZUGANG=…`. Alle anderen Zeilen bleiben. Vorher
  legt es eine Sicherung `werkzeuge.env.vor-dienstschluessel-<Zeitstempel>` an (Rechte 600) und **löscht alle
  älteren Sicherungen `werkzeuge.env.vor-*`**, auch die des Zugangs-Skripts. Das ist Absicht: jede Sicherung ist
  eine weitere Kopie der Schlüssel.
- `~/rowboat-data/config/mcp.json`: setzt unter `mcpServers` beim Eintrag `vibemind-werkzeuge` die Kopfzeile
  `Authorization`. Die Datei wird dabei als Ganzes neu geschrieben (gleicher Inhalt, Einrückung zwei Zeichen). Von
  dieser Datei legt das Skript **keine** Sicherung an.

Es erzeugt den Schlüssel an der Zentrale selbst, gibt ihn nie aus und startet nichts neu. Fehlt etwas (der Ordner,
`mcp.json`, der Eintrag `vibemind-werkzeuge` unter `mcpServers`, oder gehört eine der Dateien einem anderen
Benutzer), bricht es ab und ändert nichts. Ein zweiter Lauf ändert nichts. Der noch laufende alte Dienst stört sich
an Zeile und Kopfzeile nicht; Rowboat liest `mcp.json` bei jedem Aufruf neu.

Empfohlen davor, weil das Skript `mcp.json` nicht sichert: `cp -p ~/rowboat-data/config/mcp.json
~/rowboat-data/config/mcp.json.vor-dienstschluessel` (die Kopie enthält die Kopfzeilen der anderen MCP-Server, also
Rechte 600 lassen und nach der Prüfung in 5.4 löschen).

#### 5.3 Was neu gestartet wird

Nur der eine Dienst `rowboat-werkzeuge`, und erst nach dem Einrichte-Skript (ohne Schlüssel lehnt der neue Dienst
jeden Aufruf mit 503 ab):

```sh
cd ~/rowboat-headless
docker tag rowboat-werkzeuge:local rowboat-werkzeuge:vor-dienstschluessel    # nur beim ersten Mal
docker compose up -d --build --no-deps rowboat-werkzeuge
```

Der Rowboat-Server, der Shim, die Bedeutungssuche und der Auftrags-Dienst laufen weiter. Während des Neubaus sind
die Werkzeuge der Zentrale im Chat kurz weg. Der Rowboat-Server wird nur dann einmal neu gestartet, wenn der Chat
danach 401 meldet (eigenes Ja, danach Schritt 2).

#### 5.4 Prüfen

```sh
curl -s http://127.0.0.1:8150/health                                          # "zugang":"gesetzt"
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8150/mcp   # 401 ohne Schlüssel
docker compose logs --since 5m rowboat-werkzeuge | grep Zugang                # Schreibproben wie vorher
```

Dazu ein Werkzeug-Aufruf aus dem Chat (zum Beispiel die Liste der Repos). Das ist ein Agentenlauf.

Was der Betreiber sieht: Die Werkzeuge der Zentrale gehen im Chat wie vorher. Neu steht `pc_browser` in der Liste
der Werkzeuge. Ruft ein Chat es auf, kommt „Die Browser-Brücke ist nicht eingerichtet.“, bis Schritt 6 gelaufen
ist. Aus Telegram und WhatsApp ist es nicht aufrufbar, es steht in keiner Freigabeliste.

#### 5.5 Rückweg

```sh
cd ~/rowboat-headless
docker tag rowboat-werkzeuge:vor-dienstschluessel rowboat-werkzeuge:local
docker compose up -d --no-build --force-recreate --no-deps rowboat-werkzeuge
```

Damit läuft wieder der alte Dienst ohne Schlüssel und ohne `pc_browser`. Die Zeile in `werkzeuge.env` und die
Kopfzeile in `mcp.json` dürfen stehen bleiben, der alte Dienst stört sich nicht daran. Die übertragenen Dateien
liegen dann noch neu im Ordner: ein späteres `docker compose up --build` würde wieder den neuen Dienst bauen. Wer
ganz zurück will, kopiert deshalb die Sicherung aus 5.1 zurück (`cp -a vor-dienstschluessel-20261223/. .`).

Nicht zurückholen lassen sich die älteren Sicherungen `werkzeuge.env.vor-*`, die das Einrichte-Skript gelöscht hat.

### Schritt 6. Browser-Brücke am PC (Paket C, Schritt 1)

1. Schlüssel der Brücke anlegen: einen neuen Wert erzeugen und an zwei Stellen eintragen, im Tresor am PC und in den
   Einstellungen des Werkzeug-Dienstes an der Zentrale. Den Wert nie ausgeben.
2. Firewall-Regel am PC für Port 8159, nur von der Zentrale. Das Start-Skript legt sie nicht an.
3. Die geplante Aufgabe anlegen: `pwsh -File spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Install`.
4. Den Werkzeug-Dienst an der Zentrale neu erzeugen, damit er den Schlüssel der Brücke liest.
5. Den Skill `zentrale-werkzeuge` an die Zentrale bringen: nur die eine Datei
   `spaces/rowboat/deploy/headless/skills/zentrale-werkzeuge/SKILL.md` nach
   `~/rowboat-data/skills/zentrale-werkzeuge/`. `-NurWerkzeuge` überträgt keine Skills; ohne diesen Schritt kennt der
   Agent das Werkzeug `pc_browser` nur aus dessen eigener Beschreibung.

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

- Die Gegenprobe aus Schritt 4: dieselbe Bitte, vom Betreiber in seiner Oberfläche getippt, wird ausgeführt. Die
  Probe selbst (Programm-Chat ohne Shell) lief laut Koordination am 23.12. um 14:32.
- Was an der Zentrale im Ordner des Werkzeug-Dienstes und als `compose.yml` liegt. 5.1 liest das vor dem Übertragen.
- Der neue Werkzeug-Dienst lief nie als Container, nur in Tests unter Windows.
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

1. Entschieden am 23.12.: Die Terminal-Sperre bleibt im Fork-Zweig.
2. Die geänderte Lenkregel aus V1 („nichts überholt“) so lassen. Empfohlen: ja. Sie läuft seit Schritt 1.
3. Schritt 5, dann Schritt 6, je mit eigenem Ja.
4. Zusammenführen dieses Zweigs in den Hauptzweig und Hochladen. Der Zweig ist seit V3 ohne Rückstand.
5. Zusammenführen und Hochladen der Fork-Zweige. Der Fork ist öffentlich.
6. Den Abgleich der gepinnten Kopie (`cc/rowboat-sperren-abgleich`) in den Hauptzweig bringen. Erst danach fällt
   die Sperre „kein volles `bauen.ps1`“ (V4).
