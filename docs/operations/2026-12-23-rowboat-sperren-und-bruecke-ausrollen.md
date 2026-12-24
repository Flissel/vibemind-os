# Sperren für Läufe ohne Menschen und Browser-Brücke: Liste fürs Ausrollen

Stand: 2026-12-24, 12:38. Schritt 0 bis 6 sind ausgerollt, V3 ist erledigt. Schritt 7 (Anschluss an das
Browser-Werkzeug) ist gebaut und nicht ausgerollt; er wartet auf das Ja des Betreibers.

Wer was getan hat: Die Schritte 0 bis 5 hat die Koordinations-Sitzung ausgeführt, je mit Ja des Betreibers. Die
Angaben dazu unten (Uhrzeiten, Stände, Prüfergebnisse) stammen aus ihrer Meldung und sind hier nicht nachgeprüft.
Die Sitzung, die diese Liste schreibt, hat weder die Zentrale noch die laufende App angefasst. Sie hat die Zweige
gebaut und V3 lokal zusammengeführt. Das Zusammenführen dieses Zweigs in den Hauptzweig macht die Koordination.

| Schritt | Stand |
|---|---|
| 0 Stand lesen | erledigt. An der Zentrale lief genau der Stand vom 16.12. |
| 1 Server der Zentrale | erledigt 13:39. `rowboat-server.cjs` aus `af90c8c95`, Sicherung `app.vor-sperren-20261223`, Dienst healthy |
| 2 Live-Kanal am PC | erledigt, der Kanal steht |
| 3 PC-App | erledigt 14:02. Abgleich der gepinnten Kopie als Commit `97ab072f` im Zweig `cc/rowboat-sperren-abgleich` (hochgeladen, nicht im Hauptzweig), Betriebs-Checkout der App losgelöst darauf |
| 4 UI-Brücke | erledigt 14:18. `cc/rowboat-ui-bestaetigung` als Merge `6e281764` auf dem Arbeitszweig des äußeren Repos. Die App bestätigt die Anmeldung als Programm, ein Terminal-Aufruf als Programm wird abgelehnt. Probe 14:32: Programm-Chat bekommt keine Shell; Gegenprobe des Betreibers steht aus |
| V3 dieser Zweig | lokal erledigt, siehe unten |
| 5 Dienstschlüssel | erledigt 14:47. Der Werkzeug-Dienst der Zentrale verlangt den Dienstschlüssel, ein Probe-Chat mit der Liste der Repos ging durch, der Rowboat-Server wurde nicht neu gestartet |
| 6 Browser-Brücke am PC | erledigt 15:16. Aufgabe „VibeMind PC-Browser“ läuft aus dem Betriebs-Checkout (`6fca82ae`), Port 8159; ohne Browser-Werkzeug meldet sie „nicht eingerichtet“ |
| 7 Anschluss an das Browser-Werkzeug | gebaut am 24.12. in diesem Zweig, nicht ausgerollt. Das Programm ist am PC geladen und nie gestartet. Ablauf unter Schritt 7 |

Entwurf: `docs/superpowers/specs/2026-12-22-rowboat-browser-bruecke-design.md`.
Betrieb der Zentrale: `spaces/rowboat/deploy/headless/README.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen einen
Schritt. Schritte, die nur lesen, sind markiert. Auch sie laufen erst nach einem Ja, weil sie die Zentrale oder die
laufende App berühren.

**Claims:** Vor jedem Schritt an der Zentrale oder an der PC-App zweimal claimen (Workboard im äußeren Repo und
die maschinenweite Koordinationsdatei im Vault), beide sofort committen, nach dem Schritt freigeben. Bei fremdem
aktivem Claim auf Rowboat, der Zentrale oder der PC-App: nicht anfangen, den Betreiber fragen.

## Was ausgerollt wird

Paket A, B und D und Schritt 1 von Paket C laufen seit dem 23.12. Offen ist Schritt 2 von Paket C. Die Spalte
„Wo es liegt“ nennt die Zweige; der Fork-Zweig ist weiter nur lokal.

| Paket | Inhalt | Wo es liegt | Wo es wirkt |
|---|---|---|---|
| A | Sperren im Rowboat-Fork: Browser, Shell und Coding-Agent nur in Läufen mit einem Menschen (Browser auch in der alten Laufzeit); Schlüssel beim Auflisten der MCP-Server verborgen; ob ein Lauf begleitet ist, setzt der Host nach der Herkunft des Aufrufs; die Einbettung bestätigt die Anmeldung als Programm; Terminal nur für einen Menschen, Terminal-Ausgabe nicht an angemeldete Programme | Fork-Zweig `cc/browser-sperre-ohne-menschen`, Kopf `af90c8c95`, nur lokal. Enthält den laufenden Stand `cc/orga-1c` (`ab527aef3`) als Vorfahr. Der Kopf vor dem Vereinen steht zusätzlich als Zweig `cc/browser-sperre-vor-orga-1c` (`ca9e4ed24`) | Server der Zentrale und PC-App |
| B | Dienstschlüssel am Werkzeug-Dienst | im Hauptzweig | Zentrale |
| C | Browser-Brücke, Schritt 1: Dienst am PC (Port 8159) und Weiterleitung im Werkzeug-Dienst. Schritt 2 (Schritt 7 dieser Liste): der Anschluss an das Browser-Werkzeug | Schritt 1 im Hauptzweig, Schritt 2 im Zweig `cc/rowboat-browser-bruecke`, nur lokal | PC und Zentrale |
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

Erledigt am 23.12. um 14:47 (laut Koordination). Der Text unten ist der Ablauf, wie er geplant war, und bleibt als
Nachweis und für den Rückweg stehen.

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

**Ausgerollt am 23.12. um 15:16 durch die Koordination, mit Ja des Betreibers.** Gelaufen sind 6.1 bis 6.4, 6.6
und 6.7 ohne den Aufruf aus einem Chat. Eine Firewall-Regel (6.5) wurde nicht angelegt. Der Betriebs-Checkout
steht seitdem auf dem lokalen Commit `6fca82ae` (Zweig `cc/pc-browser-betrieb`, nicht hochgeladen). Geprüft: Von
der Zentrale antwortet die Brücke ohne Schlüssel mit 403; ein direkter Aufruf von `pc_browser` am Werkzeug-Dienst,
ohne Modell, meldet „Browser MCP ist am PC nicht eingerichtet.“, und das Log am PC nennt den Ausgang
`nicht_eingerichtet`. Der Ablauf unten bleibt als Anleitung für einen neuen Schlüssel oder einen neuen Rechner
stehen.

Voraussetzungen:

- Schritt 5 ist ausgerollt. Der Werkzeug-Dienst der Zentrale bringt `pc_browser` und die Weiterleitung seitdem mit.
  Ihm fehlt nur der Schlüssel der Brücke.
- Der Weg für den Schlüssel ist gebaut: in diesem Repo `0ddd508c` (Gruppe `pc_browser` im Zugangs-Skript), im
  äußeren Repo `cbaa2563` (Befehl `rowboat-zugang pc-browser-schluessel`). Der Befehl im äußeren Repo wirkt am PC
  sofort, das Zugangs-Skript muss erst an die Zentrale (6.1).
- OpenFang läuft am PC. Dort liegt der Tresor.

Was der Schritt anfasst:

| Wo | Was |
|---|---|
| Zentrale | eine Datei getauscht (`werkzeuge-zugang-eintragen.sh`), eine Zeile in `werkzeuge.env`, der Dienst `rowboat-werkzeuge` einmal neu erzeugt (ohne Neubau), eine Skill-Datei |
| PC | ein Wert im Tresor, sechs neue Dateien im Betriebs-Checkout, eine geplante Aufgabe, ein Dienst auf Port 8159 |

Der Rowboat-Server, der Shim und die anderen Dienste der Zentrale laufen weiter. Die Kopie des Rowboat-Kerns im
Betriebs-Checkout wird nicht angefasst.

`<Zentrale>` steht unten für den ssh-Namen der Zentrale, den `bauen.ps1` als Vorgabe im Schalter `-Ziel` trägt.

#### 6.1 Zugangs-Skript an die Zentrale (eine Datei)

An der Zentrale liegt seit Schritt 5 das Skript ohne die Gruppe `pc_browser`. Es lehnt die Gruppe mit Exit 2 ab.
Am PC, aus einem Checkout mit `0ddd508c` (dieser Arbeitsbaum oder der Hauptzweig nach dem Zusammenführen):

```powershell
scp -q spaces/rowboat/deploy/headless/werkzeuge-zugang-eintragen.sh <Zentrale>:~/rowboat-headless/
ssh <Zentrale> 'bash ~/rowboat-headless/werkzeuge-zugang-eintragen.sh --gruppen; bash ~/rowboat-headless/werkzeuge-zugang-eintragen.sh --namen pc_browser'
```

Erwartet: erst die fünf Gruppen, die letzte ist `pc_browser`, dann `PC_BROWSER_KEY`. Beide Abfragen lesen nichts
und schreiben nichts. `bauen.ps1 -NurWerkzeuge` ginge auch, überträgt aber elf Dateien, von denen zehn seit
Schritt 5 gleich sind. Die alte Fassung des Skripts steht im Stand `dee3fe09` und in der Sicherung aus 5.1.

#### 6.2 Schlüssel der Brücke erzeugen und eintragen

Am PC, im äußeren Repo:

```powershell
scripts\rowboat-zugang.cmd pc-browser-schluessel
```

Der Befehl tut in dieser Reihenfolge:

1. Er erzeugt einen neuen Wert und legt ihn im Tresor als `ROWBOAT_PC_BROWSER_KEY` ab. Ein älterer Wert wird
   überschrieben.
2. Er gibt nur „gespeichert“ und die ersten zwölf Zeichen des SHA-256 aus, nie den Wert.
3. Er liest den Wert aus dem Tresor zurück und reicht ihn über ssh-stdin an das Zugangs-Skript der Zentrale
   (Gruppe `pc_browser`).

Das Zugangs-Skript an der Zentrale:

- ersetzt in `~/rowboat-headless/werkzeuge.env` nur die Zeile `PC_BROWSER_KEY=`. Der Dienstschlüssel und alle anderen
  Zeilen bleiben.
- legt vorher die Sicherung `werkzeuge.env.vor-pc_browser-<Zeitstempel>` an und **löscht alle älteren Sicherungen
  `werkzeuge.env.vor-*`**, auch die aus Schritt 5. Die neue Sicherung enthält den Dienstschlüssel schon.
- **erzeugt den Dienst `rowboat-werkzeuge` neu, wenn er läuft** (`docker compose up -d --no-deps --force-recreate
  rowboat-werkzeuge`). Das ist ein Neustart dieses einen Dienstes, kein Neubau: Es läuft weiter das Abbild aus
  Schritt 5. Die Werkzeuge der Zentrale sind im Chat für einige Sekunden weg.

Ein eigener Befehl „Werkzeug-Dienst neu erzeugen“ ist deshalb nicht nötig. Meldet der Befehl am PC „Eintragen auf
der VM fehlgeschlagen (Exit 2)“, fehlt 6.1; der Wert liegt dann schon im Tresor, und `scripts\rowboat-zugang.cmd
abgleichen pc_browser` holt den Rest nach.

Prüfen an der Zentrale (zeigt keinen Wert):

```sh
cd ~/rowboat-headless
grep -c '^PC_BROWSER_KEY=' werkzeuge.env          # 1
curl -s http://127.0.0.1:8150/health               # "zugang":"gesetzt"
docker compose ps rowboat-werkzeuge                # läuft, healthy
```

Meldet ein Chat danach 401 bei den Werkzeugen, braucht der Rowboat-Server einen Neustart (eigenes Ja, danach
Schritt 2). In Schritt 5 war das nicht nötig.

#### 6.3 Die Brücke in den Betriebs-Checkout bringen

Befund vom 23.12.: Die Aufgabe der PC-Suche läuft aus dem Betriebs-Checkout (losgelöst auf `97ab072f`) mit dem
`pythonw` aus der `.venv` des äußeren Repos. Den Ordner `spaces/rowboat/pc_browser` gibt es dort nicht. Die Brücke
braucht den Nachbarn `spaces/rowboat/pc_suche` (Adresse, erlaubter Absender, Zugriff auf den Tresor); dessen
`pc_suche.py` ist im Betriebs-Checkout Byte für Byte gleich wie in diesem Zweig.

Das Aufgaben-Skript trägt den Checkout, in dem es selbst liegt, als Arbeitsordner und Dateipfad in die Aufgabe
ein. Es muss deshalb aus dem Betriebs-Checkout laufen. Nicht aus diesem Arbeitsbaum (er wird später aufgeräumt)
und nicht aus dem Haupt-Checkout (dort wechseln die Stände).

Dorthin müssen genau die sechs Dateien des Ordners: `pc_browser.py`, `pc_browser_aufgabe.ps1`, `pcb_befehle.py`,
`pcb_erlaubnis.py`, `pcb_fenster.py`, `pcb_kind.py`. Sie sind seit `dee3fe09` unverändert. Sonst nichts, auch keine
Tests.

```powershell
cd <Betriebs-Checkout>
git status --short                                        # merken, was vorher schon offen war
git fetch origin master                                   # erst nach dem Hochladen des Hauptzweigs
git checkout origin/master -- spaces/rowboat/pc_browser
git diff --cached --stat                                  # genau sechs neue Dateien, alle unter spaces/rowboat/pc_browser
git commit -m "chore(rowboat): Browser-Bruecke in den Betriebsstand"
git branch cc/pc-browser-betrieb                          # gibt dem Commit einen Namen, HEAD bleibt losgelöst
```

`git checkout <Stand> -- <Pfad>` legt nur die Dateien unter diesem Pfad an. Alles andere im Betriebs-Checkout
bleibt, wie es ist; die laufende PC-Suche und die App merken davon nichts. Ist der Hauptzweig noch nicht
hochgeladen, geht statt `origin/master` jeder Stand, der den Ordner enthält, zum Beispiel per `git fetch` aus
diesem Arbeitsbaum.

#### 6.4 Aufgabe anlegen und starten

Erst nach 6.2: Die Brücke liest den Schlüssel nur beim Start. Findet sie ihn nicht, versucht sie es zehnmal im
Abstand von 30 Sekunden und beendet sich dann; die Aufgabenplanung startet sie danach jede Minute neu.

```powershell
pwsh -File <Betriebs-Checkout>\spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Install
Start-ScheduledTask -TaskName 'VibeMind PC-Browser'
```

`-Install` legt die Aufgabe „VibeMind PC-Browser“ nur an (Start bei Anmeldung), es startet sie nicht. Das Skript
sucht `pythonw.exe` erst im Checkout, dann im Ordner darüber, dann im äußeren Repo; vom Betriebs-Checkout aus
findet es die `.venv` des äußeren Repos, dieselbe wie die PC-Suche. Meldet das Anlegen „Zugriff verweigert“, muss
der Betreiber die Zeile in einer erhöhten PowerShell ausführen.

Prüfen am PC:

```powershell
Get-Content <äußeres Repo>\logs\rowboat\pc_browser.log -Tail 3
Get-NetTCPConnection -State Listen -LocalPort 8159
```

Erwartet im Log: „PC-Browser gestartet auf …:8159 (nur von …), Browser MCP eingerichtet: nein“. Erwartet beim
Lauscher: genau einer, auf der Tailnet-Adresse des PCs, nicht auf allen Adressen. Ob die Brücke wirklich antwortet,
zeigt erst 6.7; am PC selbst lässt sie sich nicht abfragen, weil sie nur die Zentrale als Absender annimmt.

Nach einem neuen Schlüssel (6.2 erneut): `pc_browser_aufgabe.ps1 -Stop`, dann wieder `Start-ScheduledTask`.

#### 6.5 Firewall am PC

Befund vom 23.12., nur gelesen, nichts geändert:

- **Zum Funktionieren ist keine Regel für 8159 nötig.** Tailscale hat selbst eine Regel `Tailscale-In` angelegt,
  die alles Eingehende an die Tailnet-Adresse des PCs erlaubt, in den Profilen „Domäne“ und „Privat“. Das
  Tailscale-Netz ist als „Privat“ eingestuft. So ist auch die PC-Suche auf 8149 erreichbar, für die es keine eigene
  Regel gibt. Die Erlaubnis-Regeln für Python sind es nicht: Sie nennen `python.exe` und `python3.exe`, der Dienst
  läuft als `pythonw.exe`.
- **Eine Erlaubnis-Regel „8159 nur von der Zentrale“ grenzt nichts ein**, solange `Tailscale-In` steht.
  Erlaubnis-Regeln addieren sich. Eingrenzen kann nur eine Sperr-Regel, wie sie für Port 8131 schon besteht.
- Ohne Regel schützt sich die Brücke selbst: Sie lauscht nur auf der Tailnet-Adresse, nimmt nur die Zentrale als
  Absender an und verlangt den Schlüssel in der Kopfzeile. Jedes andere Gerät im Tailnet bekommt 403 ohne Inhalt.

Empfohlen: ohne Regel beginnen. Die Sperr-Regel ist eine zweite Schicht und kann jederzeit dazu. Sie braucht eine
erhöhte PowerShell des Betreibers; die Adresse der Zentrale liest der Befehl aus dem Code der PC-Suche:

```powershell
$py = '<äußeres Repo>\.venv\Scripts\python.exe'
$z  = & $py -c "import sys; sys.path.insert(0, r'<Betriebs-Checkout>\spaces\rowboat\pc_suche'); import pc_suche; print(pc_suche.Einstellungen(wurzeln=()).vm_ip)"
$n  = [uint32]0; ([ipaddress]$z).GetAddressBytes() | ForEach-Object { $n = $n * 256 + $_ }
function Adr([uint32]$x) { '{0}.{1}.{2}.{3}' -f (($x -shr 24) -band 255), (($x -shr 16) -band 255), (($x -shr 8) -band 255), ($x -band 255) }
New-NetFirewallRule -DisplayName 'VibeMind PC-Browser 8159 (nur Zentrale)' -Direction Inbound -Action Block -Protocol TCP -LocalPort 8159 -RemoteAddress @("100.64.0.0-$(Adr ($n - 1))", "$(Adr ($n + 1))-100.127.255.255")
```

Die Regel sperrt Port 8159 für den ganzen Adressbereich des Tailnets außer der Zentrale. Entfernen:
`Remove-NetFirewallRule -DisplayName 'VibeMind PC-Browser 8159 (nur Zentrale)'`.

Eine Erlaubnis-Regel wird erst nötig, wenn Windows das Tailscale-Netz als „Öffentlich“ einstuft. Dann greift
`Tailscale-In` nicht mehr, und PC-Suche und Brücke melden beide „PC ist aus“. Für diesen Fall, ebenfalls erhöht und
mit `$z` von oben: `New-NetFirewallRule -DisplayName 'VibeMind PC-Browser 8159 (Zentrale)' -Direction Inbound
-Action Allow -Protocol TCP -LocalPort 8159 -RemoteAddress $z`.

Die Rechnung für den Adressbereich ist mit einer Beispieladresse geprüft. Angelegt wurde keine der beiden Regeln.

#### 6.6 Skill an die Zentrale (eine Datei)

`-NurWerkzeuge` überträgt keine Skills. Ohne diesen Schritt kennt der Agent das Werkzeug `pc_browser` nur aus
dessen eigener Beschreibung.

```powershell
scp -q spaces/rowboat/deploy/headless/skills/zentrale-werkzeuge/SKILL.md <Zentrale>:~/rowboat-data/skills/zentrale-werkzeuge/
```

Die Datei an der Zentrale wird dabei ohne Sicherung überschrieben. Ihre Fassung vor diesem Zweig steht im
Hauptzweig vor dem Zusammenführen (`e43c1b4a`).

#### 6.7 Prüfen

An der Zentrale, ohne Agentenlauf und ohne Schlüssel:

```sh
pc="$(sed -n 's#.*PC_SUCHE_URL: *\(http://[^:]*\):.*#\1#p' ~/rowboat-headless/compose.yml)"
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 "$pc:8159/health"
```

`403` heißt: Die Brücke ist von der Zentrale aus erreichbar und lehnt die Anfrage ohne Schlüssel ab. So soll es
sein. `000` heißt: nicht erreichbar (Aufgabe läuft nicht, Tailscale steht nicht, oder die Firewall sperrt).

Danach ein Aufruf aus einem Chat. Das ist ein Agentenlauf.

Was der Betreiber sieht: Bittet er in einem eigenen Chat um eine Browser-Aktion am PC, meldet der Agent „Browser MCP
ist am PC nicht eingerichtet.“ Das zeigt, dass die Kette Zentrale, Werkzeug-Dienst, PC mit Schlüssel steht. Ein
Fenster zur Bestätigung erscheint in diesem Schritt noch nicht, weil das Browser-Werkzeug fehlt (siehe „Nicht in
dieser Liste“). Läuft die Brücke am PC nicht, lautet die Meldung „PC ist aus“. Fehlt der Schlüssel an der Zentrale,
lautet sie „Die Browser-Brücke ist nicht eingerichtet.“ Im Log am PC steht je Aufruf eine Zeile ohne Inhalte.

#### 6.8 Rückweg

- PC: `pwsh -File <Betriebs-Checkout>\spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Remove` stoppt und entfernt
  die Aufgabe. Der Werkzeug-Dienst meldet dann „PC ist aus“. Die sechs Dateien im Betriebs-Checkout stören nicht.
- Firewall-Regel entfernen, falls eine angelegt wurde.
- Zentrale: Die Zeile `PC_BROWSER_KEY=` darf stehen bleiben. Wer sie loswerden will, spielt die Sicherung
  `werkzeuge.env.vor-pc_browser-<Zeitstempel>` zurück und erzeugt `rowboat-werkzeuge` neu (eigenes Ja); danach
  lautet die Meldung wieder „Die Browser-Brücke ist nicht eingerichtet.“
- Der Wert im Tresor darf bleiben. Ein neuer Lauf von 6.2 überschreibt ihn.

### Schritt 7. Anschluss an das Browser-Werkzeug (Paket C, Schritt 2)

**Gebaut am 24.12., nicht ausgerollt.** Der Betreiber hat „Anschluss bauen“ getippt. Der Bau liegt im Zweig
`cc/rowboat-browser-bruecke`. Das Browser-Programm selbst ist seit dem 23.12. am PC geladen (mit seinem Ja), aber
noch nie gestartet worden; auch die Tests starten es nicht, sie laufen gegen einen Platzhalter, der so antwortet,
wie es der Quelltext des Programms beschreibt. Starten, Ausrollen und die Probe brauchen ein eigenes Ja.

Was der Anschluss tut:

- Die Brücke startet das Programm erst beim ersten bestätigten Aufruf, und nur in der festgelegten Version
  (`spaces/rowboat/pc_browser/werkzeug/package.json` und `package-lock.json`, mit Prüfsummen). Liegt am PC eine
  andere Version, meldet sie weiter „nicht eingerichtet“. Zur Laufzeit lädt nichts aus dem Netz.
- Sie arbeitet nur in dem Tab, den sie selbst geöffnet hat. Vor jedem Befehl, der nicht `goto` ist, und nach
  jedem Befehl fragt sie das Programm, welcher Tab der aktuelle ist und auf welcher Adresse er steht. Ein
  Ergebnis geht nur zurück, wenn es der eigene Tab ist und er auf einem Rechner steht, den der Aufruf dem Betreiber
  gezeigt hat.
- Leitet eine Seite auf einen anderen Rechner weiter (auch von `example.org` auf `www.example.org` oder auf eine
  Anmeldeseite), endet der Aufruf dort. Der Agent bekommt den neuen Rechnernamen und kann mit einem neuen Aufruf
  ohne `goto` dort lesen; der Betreiber sieht dann diesen Rechner am PC.
- Steht der Tab auf einer Adresse im eigenen Netz oder auf einer Seite des Browsers selbst, wird nie gelesen.
- Hat der Betreiber einen anderen Tab zum aktuellen gemacht oder den Arbeits-Tab geschlossen, läuft kein Befehl
  dort; der nächste Aufruf öffnet einen neuen eigenen Tab.
- Läuft am PC schon ein Hintergrundprozess des Programms in einer anderen Fassung (ein anderes Programm hat ihn
  gestartet), arbeitet die Brücke nicht und sagt das.
- Öffnet eine Seite ein Dialogfenster, sagt die Meldung das; der nächste Aufruf arbeitet in einem neuen Tab.
- Wartet die Erweiterung auf die Freigabe, ist sie pausiert oder fehlt Chrome, sagt die Meldung das in einem
  festen Satz (bei der Freigabe mit dem sechsstelligen Code, den die Erweiterung zeigt). Am PC erscheint dafür kein
  Fenster zur Bestätigung.
- Die Startzeit des Programms zählt in die 50 Sekunden eines Aufrufs.
- Die Aufgabe läuft mit normaler Priorität (bisher erbte der Dienst die niedrige der Aufgabenplanung).

Was der Schritt anfasst:

| Wo | Was |
|---|---|
| PC | zwei neue Angaben in der Einstellungsdatei der Brücke, neun Dateien im Betriebs-Checkout (vier geändert, fünf neu), die Aufgabe einmal neu angelegt und neu gestartet |
| PC, beim ersten bestätigten Aufruf | das Browser-Programm startet und mit ihm ein eigener Hintergrundprozess, der nur auf dem PC selbst lauscht |
| Chrome | die Erweiterung, die der Betreiber selbst hinzufügt und freigibt |
| Zentrale | eine Skill-Datei (führt „im Chrome am PC“ zur Brücke, erklärt die neuen Meldungen), sonst nichts |

`<Werkzeug-Ordner>` steht unten für den Ordner am PC, in dem das Programm seit dem 23.12. liegt, `<node>` für den
vollen Pfad von `node.exe`.

#### 7.1 Prüfen, dass am PC die festgelegte Version liegt

```powershell
cd <Arbeitsbaum oder Checkout mit diesem Stand>
git diff --no-index --ignore-cr-at-eol --stat spaces/rowboat/pc_browser/werkzeug/package-lock.json <Werkzeug-Ordner>/package-lock.json
```

Keine Ausgabe heißt: gleich (Zeilenenden zählen nicht). Auf einem neuen Rechner: die zwei Dateien aus `werkzeug/` in einen leeren Ordner
außerhalb des Repos legen und dort `npm ci --ignore-scripts` ausführen. Das lädt aus dem Netz und braucht ein
eigenes Ja.

#### 7.2 Einstellungsdatei am PC

Die Datei `%LOCALAPPDATA%\VibeMind\pc-browser\einstellungen.json` bekommt zwei Angaben. Der Schalter `handeln`
bleibt, wie er ist (ohne ihn: aus).

```json
{"handeln": false, "node": "<node>", "werkzeug_ordner": "<Werkzeug-Ordner>"}
```

Aus einer gewöhnlichen PowerShell des Betreibers anlegen, nicht aus einer abgeschotteten Sitzung: ein Ordner, den
eine solche Sitzung dort anlegt, kann für andere Programme unsichtbar bleiben. Die Brücke liest die beiden
Angaben nur beim Start.

#### 7.3 Den Anschluss in den Betriebs-Checkout bringen

Wie 6.3, mit dem Stand, der den Anschluss enthält:

```powershell
cd <Betriebs-Checkout>
git status --short
git checkout <Stand> -- spaces/rowboat/pc_browser
git diff --cached --stat        # pc_browser.py, pc_browser_aufgabe.ps1, pcb_befehle.py, pcb_kind.py geändert;
                                # pcb_werkzeug.py, werkzeug/package.json, werkzeug/package-lock.json neu
git commit -m "chore(rowboat): Anschluss des Browser-Werkzeugs in den Betriebsstand"
```

#### 7.4 Aufgabe neu anlegen und starten

Neu anlegen, weil die Priorität in der Aufgabe selbst steht:

```powershell
pwsh -File <Betriebs-Checkout>\spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Stop
(Get-ScheduledTask -TaskName 'VibeMind PC-Browser').State      # warten, bis hier Ready steht
pwsh -File <Betriebs-Checkout>\spaces\rowboat\pc_browser\pc_browser_aufgabe.ps1 -Install
Start-ScheduledTask -TaskName 'VibeMind PC-Browser'
```

Ein Start, während die Aufgabe noch läuft, wird still verworfen; deshalb erst auf `Ready` warten. Prüfen:

```powershell
Get-Content <äußeres Repo>\logs\rowboat\pc_browser.log -Tail 2
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object CommandLine -match 'pc_browser.py' | Select-Object ProcessId, Priority
```

Erwartet im Log: „… Browser MCP eingerichtet: ja“. Steht dort „nein (…)“, nennt die Klammer den Grund: `keine
Angaben` (7.2 fehlt oder ist nicht lesbar), `node fehlt`, `Programm fehlt` oder `andere Version`. Erwartet bei der
Priorität: 8 (normal). Das Browser-Programm läuft danach noch nicht; es startet mit dem ersten bestätigten Aufruf.

#### 7.5 Erweiterung und Freigabe (nur der Betreiber)

Der Betreiber fügt die Erweiterung „Browser MCP“ in seinem Chrome hinzu. Beim ersten Aufruf meldet die Brücke
„Die Erweiterung im Chrome am PC wartet auf die Freigabe …“ und nennt den Code. Steht derselbe Code im Fenster der
Erweiterung, klickt er dort auf „Allow“. Danach den Aufruf wiederholen.

#### 7.6 Probe mit dem Betreiber am PC

In einem eigenen Chat der Zentrale um eine harmlose Seite bitten, zum Beispiel: „Öffne example.org im Chrome am PC
und lies mir die Überschrift vor.“ Das ist ein Agentenlauf. Erwartet: am PC erscheint das Fenster zur Bestätigung
mit dem Rechnernamen; nach dem Ja öffnet sich im Chrome ein eigener Tab im Hintergrund, und der Agent nennt die
Überschrift. Im Log am PC steht je Aufruf eine Zeile ohne Inhalte.

Dabei gleich mitprüfen, was nur am echten Programm zu sehen ist (siehe „Was ungeprüft bleibt“): wie lange der
erste Aufruf braucht, ob ein zweiter Aufruf ohne `goto` im selben Tab liest, und ob nach
`pc_browser_aufgabe.ps1 -Stop` kein Prozess des Programms übrig bleibt
(`Get-CimInstance Win32_Process -Filter "Name='node.exe'"`).

#### 7.7 Skill an die Zentrale (eine Datei)

Ohne diesen Schritt nimmt der Agent die Brücke nur, wenn der Betreiber das Werkzeug `pc_browser` beim Namen nennt.
So lief der erste echte Versuch am 24.12.: Auf „Öffne … im Chrome am PC und lies mir die Überschrift vor“ lud der
Agent den Skill nicht, holte die Seite mit `fetch-url`, wollte per Shell einen Browser an der Zentrale starten und
rief die Sprachausgabe auf. Die neue Fassung ändert vier Dinge und erklärt außerdem die neuen Meldungen:

- Die Beschreibung des Skills nennt „im Chrome am PC“, „in meinem Browser am PC“ und „schau in meinem Konto nach“.
- Nennt der Betreiber den Chrome oder Browser am PC, nimmt der Agent `pc_browser` auch ohne Anmeldung und holt die
  Seite nicht ersatzweise auf anderem Weg.
- Der Agent startet nie selbst einen Browser per Shell.
- „Lies mir vor“ heißt bei der Brücke: als Text antworten, ohne Sprachausgabe.

Erst sichern, dann übertragen (die Datei wird überschrieben):

```powershell
ssh <Zentrale> 'cp -p ~/rowboat-data/skills/zentrale-werkzeuge/SKILL.md ~/rowboat-data/skills/zentrale-werkzeuge.SKILL.md.vor-chrome-am-pc'
scp -q spaces/rowboat/deploy/headless/skills/zentrale-werkzeuge/SKILL.md <Zentrale>:~/rowboat-data/skills/zentrale-werkzeuge/
```

Die Sicherung liegt mit Absicht neben dem Skill-Ordner und nicht darin. Kein Neustart: Rowboat beobachtet die
Skill-Ordner und liest geänderte Dateien neu (`runtime/assembly/skills/watcher.ts`). Stand 24.12.: so ausgerollt
(14:02, ohne Neustart); danach liefen Aufrufe aus neuen Chats über die Brücke. Ob der Server die Datei selbst neu
gelesen hat oder erst der neue Chat sie las, ist dabei nicht getrennt gemessen; die Probe deshalb weiter in einem
**neuen** Chat machen.

Probe, vom Betreiber in einem eigenen Chat: „Öffne https://example.org im Chrome am PC und sag mir die
Überschrift.“ Erwartet: das Fenster der Brücke am PC, danach die Antwort „Example Domain“ als Text, im Log der
Brücke eine neue Zeile mit Ziel `example.org`. Holt der Agent die Seite wieder mit `fetch-url`, hat er die neue
Fassung nicht geladen.

Grenze: Der Text wirkt nur, wenn der Agent diesen Skill lädt. Die Sprachausgabe hat einen eigenen Skill mit eigener
Beschreibung, der außerhalb dieser Datei liegt; „lies mir vor“ kann ihn weiterhin auslösen, bevor dieser Skill
geladen ist.

Zurück: `ssh <Zentrale> 'cp -p ~/rowboat-data/skills/zentrale-werkzeuge.SKILL.md.vor-chrome-am-pc ~/rowboat-data/skills/zentrale-werkzeuge/SKILL.md'`.

#### 7.8 Rückweg

- Die beiden Angaben `node` und `werkzeug_ordner` aus der Einstellungsdatei nehmen, Aufgabe stoppen und starten:
  die Brücke meldet wieder „Browser MCP ist am PC nicht eingerichtet.“ und startet kein Programm.
- Oder den Betriebs-Checkout auf den Stand vor 7.3 zurückstellen (`git checkout 6fca82ae -- spaces/rowboat/pc_browser`
  entfernt die neuen Dateien nicht, sie stören aber nicht) und die Aufgabe neu anlegen.
- Der Hintergrundprozess des Programms endet mit der Aufgabe, wenn die Brücke ihn gestartet hat, sonst von selbst
  nach zehn Minuten ohne verbundenes Programm. Die Erweiterung entfernt der Betreiber selbst.

#### 7.9 Befunde vom ersten Tag (24.12.) und Nachbau am Log

**„Chrome am PC ist nicht verbunden“ ist kein Fehler der Brücke.** Der Hintergrundprozess des Programms meldet das
sofort, wenn keine Erweiterung verbunden ist; er wartet nur in den ersten zehn Sekunden nach seinem Start oder nach
dem Trennen einer Erweiterung auf sie. Am ersten Tag kam die Meldung zweimal: einmal in der Lücke zwischen „Allow“
und dem Neuverbinden der Erweiterung (rund 20 Sekunden), einmal, weil Chrome geschlossen war. Die Brücke startet
Chrome nicht; der Betreiber öffnet ihn, danach läuft der nächste Aufruf. (Mit 7.10 startet die Brücke ihn selbst.)

**Das Log nennt, woran die Prüfung der Befehle scheiterte** (am PC seit 24.12. 15:04). Lehnt die Brücke einen
Aufruf schon beim Prüfen der Befehle ab, endet die Zeile mit „gescheitert an: …“:

- ein Befehlswort des Programms (`scroll`, `eval`, `goto` …),
- bei Lese-Befehlen zusätzlich das Wort oder der Schalter, an dem es lag („get mit --max“),
- „anderes Wort“ oder „anderem Schalter“, wenn es kein Befehl oder Schalter des Programms ist,
- „Form“, wenn es nicht an einem Befehl lag (keine Liste, leerer Zweck).

Text des Aufrufers kommt dabei nie ins Log, nur Wörter aus festen Listen. So lässt sich nach ein paar Tagen sagen,
welche Befehle der Agent vermisst (Entscheidung 8).

Ausrollen am PC: wie 7.3 und 7.4 (drei Dateien unter `spaces/rowboat/pc_browser`: `pc_browser.py`,
`pcb_befehle.py`, `pcb_werkzeug.py`; Aufgabe stoppen, auf `Ready` warten, starten; neu anlegen ist nicht nötig).
Zurück: dieselben drei Dateien auf den Stand davor, Aufgabe neu starten.

#### 7.10 Chrome starten und schließen (am PC seit 24.12. 15:57, am echten Chrome noch ungesehen)

Läuft Chrome nicht, startet die Brücke ihn selbst, aber erst nachdem der Betreiber im Fenster „Erlauben“ geklickt
hat; das Fenster sagt vorher in einer eigenen, hervorgehobenen Zeile, dass Chrome für diesen Aufruf gestartet und
nach so vielen Minuten Ruhe wieder geschlossen wird. Geschlossen wird nur ein Chrome, den die Brücke selbst gestartet
hat, und nur, wenn darin kein Tab des Betreibers liegt (sonst gehört er ab dann ihm); geschlossen wird über das
Fenster wie mit dem Kreuz, nie durch Beenden des Prozesses. „Ruhe“ heißt: so lange kein Aufruf.

Drei Fälle, in denen die Brücke im Zweifel nie schließt:

- Der Chrome hat mehr als ein Fenster. Ein zweites Fenster hat der Betreiber geöffnet, und liegt es in einem anderen
  Profil oder ist es ein Inkognito-Fenster, zeigt die Tab-Liste des Browser-Programms seine Tabs nicht. Alle Fenster
  eines Chrome gehören zum selben Prozess (gemessen am PC: je offenem Fenster genau ein sichtbares Hauptfenster).
  Log: „Chrome bleibt offen (mehr als ein Fenster)“.
- Mehrere Browser sind mit dem Programm verbunden: dann ist nicht zu sehen, welcher der gestartete ist.
- Die Tab-Liste lässt sich nicht Zeile für Zeile einordnen. Das Zeilenformat ist im Quelltext des Programms
  (Fassung 2.5.0) nachgelesen, samt der Zusätze `(yours)`, `(active)` und `(yours, active)`; ändert eine neue Fassung
  es, bleibt Chrome offen, bis die Brücke nachgezogen ist.

Neue Schlüssel in der Einstellungsdatei aus 7.2 (alle frei wählbar; fehlt einer oder ist er unbrauchbar, gilt die
Vorgabe; die Brücke liest sie bei jedem Aufruf neu und schreibt die Datei nie):

| Schlüssel | Vorgabe | Bedeutung |
|---|---|---|
| `chrome_starten` | `true` | `false`: die Brücke startet Chrome nie (Verhalten wie vor 7.10) |
| `chrome_schliessen` | `true` | `false`: die Brücke schließt Chrome nie |
| `chrome_ruhe_minuten` | `5` | Ruhe bis zum Schließen, 1 bis 120 |
| `chrome_programm` | keiner | voller Pfad zur `chrome.exe`; ohne ihn sucht die Brücke an den üblichen Orten |
| `chrome_profil` | keiner | Name eines Profilordners (zum Beispiel `Default`), wenn Chrome sonst eine Profilauswahl zeigt |

Ausrollen am PC: wie 7.3 und 7.4, mit fünf Dateien unter `spaces/rowboat/pc_browser`: `pc_browser.py`,
`pcb_erlaubnis.py`, `pcb_fenster.py`, `pcb_werkzeug.py` geändert, `pcb_chrome.py` neu. Aufgabe stoppen, auf `Ready`
warten, starten; neu anlegen ist nicht nötig. Erwartet am Ende der Startzeile im Log: „…, Chrome starten: ja,
schließen: ja“. Je Start steht dort „Chrome von der Brücke gestartet“, nach der Ruhe „Chrome nach Ruhe geschlossen“
oder „Chrome bleibt offen (…)“; nie eine Adresse oder ein Titel. Neue Meldung an den Agenten: `chrome_startet`
(„Chrome startet gerade am PC. Den Aufruf gleich noch einmal senden.“), wenn sich die Erweiterung nicht in der Zeit
des Aufrufs verbunden hat.

Zurück: `"chrome_starten": false` in die Einstellungsdatei (wirkt ab dem nächsten Aufruf, ohne Neustart), oder die
fünf Dateien auf den Stand davor (`pcb_chrome.py` stört dann nicht) und die Aufgabe neu starten.

Am PC noch ungesehen:

- ob ein Chrome, den die Aufgabe gestartet hat, das Stoppen der Aufgabe überlebt. Die Brücke startet ihn abgelöst
  und, wo die Aufgabenplanung es erlaubt, außerhalb ihres Auftrags; erlaubt sie das nicht, startet sie ihn innerhalb,
  und dann könnte `Stop-ScheduledTask` ihn mit beenden. Das Log sagt, welcher Fall vorliegt: steht dort „Chrome
  startet innerhalb des Auftrags der Aufgabenplanung (Ausbrechen nicht erlaubt): er endet mit dem Stoppen der
  Brücke“, dann die Brücke nicht stoppen, solange ein von ihr gestarteter Chrome offen ist, in dem der Betreiber
  arbeitet. Probe ohne diese Zeile: Chrome von der Brücke starten lassen, die Aufgabe stoppen, schauen, ob Chrome
  noch läuft;
- ob das Schließen über das Fenster am echten Chrome wirkt (bisher nur gegen Attrappen geprüft; die Fenster des
  laufenden Chrome sind einmal nur lesend gezählt worden);
- ob Chrome bei mehreren Profilen zuerst eine Profilauswahl zeigt; dann `chrome_profil` setzen;
- wie lange das Verbinden der Erweiterung nach einem kalten Start dauert (gemessen bisher ein Lauf: rund 4 Sekunden).
  Die Brücke wartet im Aufruf höchstens 25 Sekunden.

## Nicht in dieser Liste

- **Lese-Schalter und weitere Befehle.** Die Tabelle der erlaubten Befehle ist beim Anschluss nicht gewachsen:
  lesen `snapshot`, `find`, `get`; öffnen `goto`; handeln (abgeschaltet) `click`, `fill`, `type`, `press`,
  `dialog`. Schalter an Lese-Befehlen bleiben abgelehnt, also auch `snapshot -i` und `get text --max all` des
  Programms; ebenso `wait`, `scroll`, `back`, `forward`, `reload`, `hover`, `select`, `check`. Was davon dazukommt,
  entscheidet der Betreiber.
- **Zwei Reste beim Terminal.** Paket A sperrt Starten, Tippen und Lesen für alle, die kein Mensch sind
  (`dbdb3751f`, `c99af85ba`, `af90c8c95`). Offen bleibt: Die Kanäle `codeSession:delete` und `codeSession:setDone`
  beenden das Terminal einer Code-Sitzung ohne diese Prüfung. Und ein Programm mit dem Besitzer-Schlüssel, das
  sich nicht als Programm meldet, gilt weiter als Mensch; das ist die Grundannahme der ganzen Regel.
- **Marke bei Läufen aus Aufgaben und Spaces.** Sie tragen „begleitet oder nicht“ vom Host, aber keine Marke. Das
  hat der laufende Stand nie gebaut; es gehört zur Arbeit an Organisation und Marken.
- **Zusammenführen der Fork-Zweige in den Hauptzweig des Forks** und das Hochladen. Der Fork ist öffentlich.
- **Port 8159 in der Port-Liste des äußeren Repos** (`vibemind.config.json`): seit dem 23.12. eingetragen
  (äußeres Repo `ed323e45`).
- **Priorität der Aufgabe der PC-Suche.** Sie läuft weiter mit Priorität 7 (unter normal). Das Skript der Brücke
  setzt seit Schritt 7 normal; die PC-Suche ist nicht angefasst.

## Was ungeprüft bleibt, bis es einmal an der Zentrale gelaufen ist

- Die Gegenprobe aus Schritt 4: dieselbe Bitte, vom Betreiber in seiner Oberfläche getippt, wird ausgeführt. Die
  Probe selbst (Programm-Chat ohne Shell) lief laut Koordination am 23.12. um 14:32.
- Was an der Zentrale im Ordner des Werkzeug-Dienstes und als `compose.yml` liegt. Die Sitzung, die diese Liste
  schreibt, hat es nie gelesen. Seit Schritt 5 sollten dort die elf Dateien aus `dee3fe09` liegen.
- Der neue Werkzeug-Dienst läuft seit Schritt 5 als Container (laut Koordination). Die Weiterleitung `pc_browser`
  darin lief noch nie gegen eine echte Brücke.
- Schritt 6 als Ganzes. Geprüft sind die Stücke einzeln: das Zugangs-Skript in der Git-Bash unter Windows (nie auf
  dem Rechner der Zentrale mit der neuen Gruppe), der Befehl `pc-browser-schluessel` gegen einen nachgebauten Tresor
  und ein nachgebautes ssh, die Brücke in ihren eigenen Tests. Nie gelaufen sind: der Befehl gegen den echten
  Tresor, das Anlegen der Aufgabe, der Start der Brücke aus dem Betriebs-Checkout, ein Aufruf von der Zentrale an
  Port 8159, die beiden Firewall-Befehle.
- Ob das Anlegen der Aufgabe ohne erhöhte Rechte geht.
- Der Test, der die Gruppen des Zugangs-Skripts mit denen des äußeren Repos vergleicht, überspringt sich in diesem
  Arbeitsbaum, weil er das äußere Repo von hier aus nicht findet. Der Vergleich lief stattdessen einmal von Hand
  (gleich, fünf Gruppen). Im Haupt-Checkout ist dieser eine Test rot, bis `0ddd508c` dort angekommen ist, weil das
  äußere Repo die Gruppe schon kennt.
- Eine wartende Nachricht eines Programms kann nach einem gescheiterten Schritt den begleiteten Lauf des
  Betreibers schließen (er ist danach nicht mehr fortsetzbar). Das kommt aus dem laufenden Stand und verletzt
  keine der Regeln; ob es so bleiben soll, ist offen.
- Das Zusammenspiel über drei Stationen: Brücke meldet sich an, App reicht die Kopfzeile weiter, Server setzt den
  Lauf auf unbegleitet. Jede Station ist einzeln getestet, die Kette als Ganzes nie. Für den Hauptprozess der App
  gibt es keine Tests, nur die Typprüfung.
- Ob ein Programm an der Zentrale mit eingeschränktem Schlüssel Läufe startet, die Shell oder Browser brauchen. Im
  Code der bekannten Programme ist keines gefunden, die ausgestellten Schlüssel sind nicht gelesen.
- Ob eingerichtete Agenten oder Hintergrund-Aufgaben an der Zentrale das abgeschaltete Werkzeug zum Starten einer
  Code-Aufgabe nutzen.
- Die Fristen der Brücke (30 s Fenster, 50 s Aufruf, 55 s Weiterleitung) gegen den echten Abbruch von Rowboat nach
  60 s.
- Zwei Tests des Servers sind unter Windows immer rot, weil sie Unix voraussetzen. Sie liefen nie unter Linux gegen
  diesen Stand.
- Schritt 7 gegen das echte Browser-Programm. Es wurde nie gestartet. Aus dem Quelltext gelesen, aber nie am
  laufenden Programm gesehen: die Form der Antworten (`tab new`, Tab-Liste, Adresse, Schlusszeile), die festen
  Sätze bei fehlendem Browser, Freigabe und Pause, und dass `tab new` den Tab im Hintergrund öffnet.
- Wie lange der erste Aufruf braucht. Das Programm startet dabei seinen Hintergrundprozess (laut Quelltext bis
  15 Sekunden) und wartet bis 10 Sekunden auf den Browser; die Brücke gibt einem Befehl 20 Sekunden. Dauert der
  Start länger, meldet der erste Aufruf „Chrome am PC ist nicht verbunden“, obwohl nur die Zeit fehlte.
- Ob beim Stoppen der Aufgabe wirklich alle Prozesse des Programms enden. Die Brücke beendet ihr Kind samt dessen
  Kindern; der Hintergrundprozess löst sich aber vom Kind ab. Hat ihn ein anderes Programm des Betreibers
  gestartet, das dieselbe Erweiterung nutzt, bleibt er mit Absicht.
- Ob sich die Brücke den Hintergrundprozess mit anderen Programmen am PC teilt, die dasselbe Browser-Werkzeug
  nutzen, und was das für die Tabs bedeutet. Die Abfrage vor und nach jedem Befehl fängt einen fremden aktuellen
  Tab ab; erprobt ist das nur am Platzhalter.
- Die Priorität 4 in der Aufgabe (gemessen wird sie erst nach 7.4) und ob das Anlegen der Aufgabe sie ohne erhöhte
  Rechte annimmt.
- Eingebettete Rahmen: `snapshot` und `find` des Programms lesen Rahmen mit, die eine Seite einbettet, auch von
  anderen Rechnern. Die Brücke prüft nur die Adresse des Tabs. Das ist eine bekannte Grenze, kein offener Test.
- Die Brücke schließt keine Tabs. Aufgegebene Arbeits-Tabs bleiben im Chrome offen.
- Wo der Hintergrundprozess seine Datei mit der Version ablegt, ist aus dem Quelltext gelesen (Ordner
  `.browsermcp` im Benutzerprofil). Findet die Brücke sie nicht, sendet sie keinen Befehl, meldet „Am PC lässt
  sich nicht prüfen, in welcher Fassung das Browser-Werkzeug läuft“ und schreibt „Fassung des Hintergrundprozesses
  nicht lesbar“ ins Log. Kommt diese Meldung beim ersten Versuch, liegt die Datei woanders als gelesen: dann ist
  es ein Fehler im Bau, kein Fehler am PC.
- Der Hintergrundprozess führt im selben Ordner ein eigenes Log; darin können Fehlertexte gescheiterter Schritte
  stehen. Die Brücke schreibt dort nichts und liest es nicht.
- Die Antwort auf die Abfrage enthält am PC die Titel und Adressen aller offenen Tabs. Die Brücke wertet nur die
  Zeile des eigenen Tabs aus, gibt nichts davon zurück und schreibt nichts davon ins Log (Test dafür: nur am
  Platzhalter).

## Offene Entscheidungen des Betreibers

1. Entschieden am 23.12.: Die Terminal-Sperre bleibt im Fork-Zweig.
2. Die geänderte Lenkregel aus V1 („nichts überholt“) so lassen. Empfohlen: ja. Sie läuft seit Schritt 1.
3. Schritt 5 ist erledigt. Schritt 6 hat laut Koordination sein Ja (23.12.). Darin bleibt beim Betreiber: die
   Sperr-Regel der Firewall aus 6.5, falls er sie will (erhöhte PowerShell), und die Gegenprobe im Chat aus 6.7.
4. Zusammenführen dieses Zweigs in den Hauptzweig und Hochladen: laut Koordination freigegeben, sie führt es aus.
   Die Commits nach `dee3fe09` (Gruppe `pc_browser`, diese Liste) gehören dazu.
5. Zusammenführen und Hochladen der Fork-Zweige. Der Fork ist öffentlich.
6. Den Abgleich der gepinnten Kopie (`cc/rowboat-sperren-abgleich`) in den Hauptzweig bringen. Erst danach fällt
   die Sperre „kein volles `bauen.ps1`“ (V4).
7. Schritt 7 scharf schalten: das Browser-Programm erstmals starten lassen (7.2 bis 7.4), die Erweiterung
   hinzufügen (7.5) und die Probe (7.6). Empfohlen: ja, zusammen in einer Sitzung am PC, weil 7.5 und 7.6 ihn
   brauchen. Dazu gehört das Zusammenführen des Anschlusses in den Hauptzweig.
8. Lese-Schalter und weitere Befehle freigeben (siehe „Nicht in dieser Liste“). Empfohlen: nach der Probe
   entscheiden; ohne `snapshot -i` und `get text` mit Schalter liest der Agent mit `snapshot`, `find` und `get`.
9. Weiterleitungen streng lassen (jeder andere Rechnername endet den Aufruf, auch `www.`). Empfohlen: ja. Der
   Preis ist eine zweite Bestätigung bei Seiten, die weiterleiten.
