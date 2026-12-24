# Umgebung des Entwurfswerkzeugs

Richtet am PC eine eigene WSL2-Distro `vibemind-entwurf` ein, in der Open Design ohne Oberfläche und die Agenten-CLI
laufen. Der Entwurfsdienst spricht nur über `http://127.0.0.1:7456` mit ihr. Andere Distros, Docker und die globale
`.wslconfig` bleiben unberührt.

Stand 24.12.2026: eingerichtet, ein echter Lauf hat eine fertige Fassung geliefert. Danach kam der Vermittler dazu
(Abschottung). Er ist mit einer Attrappe an der Stelle des Modells geprüft, mit dem echten Modell noch nicht. Bis zur
neuen Anmeldung startet Open Design nicht.

## Was geladen wird

Fassungen und Prüfsummen stehen in `fassung.env`. Stimmt eine Prüfsumme oder der Commit nicht, bricht das Einrichten ab.

| Was | Fassung | Woher | Größe |
| --- | --- | --- | --- |
| Alpine Linux (Grundsystem) | 3.23.8 | `dl-cdn.alpinelinux.org` | 3,7 MB geladen |
| Pakete von Alpine: Node 24, git, nftables, slirp4netns u. a. | Zweig v3.23, Stand des Einrichtens | `dl-cdn.alpinelinux.org` | rund 100 MB |
| Open Design (Apache-2.0) | `open-design-v0.27.4`, Commit `ed27ee54…` | `github.com/nexu-io/open-design` | 782 MB eingespielt |
| Abhängigkeiten von Open Design | nach dessen `pnpm-lock.yaml` | `registry.npmjs.org` | im Bau 1,3 GB und mehr, danach gelöscht |
| Claude Code (Agenten-CLI) | 2.1.352, musl | `downloads.claude.ai` | 311 MB |

Belegt sind rund 1,2 GB in der Distro. Die Plattendatei `ext4.vhdx` ist durch den Bau auf 4,8 GB gewachsen und
schrumpft nicht von selbst. Nicht auf eine Fassung festgelegt sind nur die Pakete von Alpine.

## Befehle

```powershell
pwsh -File einrichten.ps1 -Ordner <Ordner für die Distro>   # wiederholbar, überspringt Fertiges
pwsh -File pruefen.ps1                                       # Abschottung prüfen, ohne Modell und ohne Anmeldung
pwsh -File anmelden.ps1                                      # nur der Betreiber, einmal im Jahr
pwsh -File starten.ps1                                       # läuft im Vordergrund, braucht OD_API_TOKEN(_FILE)
pwsh -File stoppen.ps1                                       # hält nur diese Distro an
pwsh -File dienste_messen.ps1 -Ausgabe <Datei>               # welche Dienste des PCs ohne Schlüssel antworten
                                                             # -Ports misst nur einzelne nach
```

`einrichten.ps1` misst vor jedem schweren Schritt den freien Speicher und bricht unter 6 GB ab. Es braucht keine
Administratorrechte.

**Vorher auf die Platte achten.** Liegt die Distro auf derselben Festplatte wie eine Auslagerungsdatei von Windows,
bremst jeder schwere Schritt die ausgelagerten Dienste. Nach dem ersten Einrichten antworteten mehrere Dienste des PCs
lange nicht, ihre Threads warteten auf ausgelagerten Speicher. Ob der Bau allein die Ursache war, ist nicht geklärt.

## Anmelden

Das macht nur der Betreiber, in einem eigenen Fenster:

```powershell
pwsh -File anmelden.ps1
```

`claude setup-token` zeigt eine Adresse. Die im Browser öffnen, zustimmen, den Code ins Fenster einfügen. Danach steht
ein Schlüssel auf dem Bildschirm; ihn an der letzten Frage einfügen und das Fenster schließen. Er gilt ein Jahr, erlaubt
nach der Doku von Claude Code nur Modellaufrufe und liegt in `/home/vermittler/schluessel`, lesbar nur für den Vermittler.

Die frühere Anmeldung liegt noch beim Benutzer `entwurf`. Im Abteil ist sie verdeckt. Ganz weg ist sie erst nach:

```powershell
wsl -d vibemind-entwurf -u entwurf --cd /home/entwurf -- claude auth logout
```

## Abschottung

Der Agent in Open Design arbeitet ohne Rückfragen. Deshalb gibt es zwei Hüllen:

1. **Die Distro**: keine Windows-Laufwerke, keine Windows-Programme, eigener Benutzer `entwurf` ohne Rechte. Programm und
   CLI gehören root und sind für ihn nur lesbar.
2. **Das Abteil** (`abteil.sh`): eigenes Netz, eigene Prozesse, eigene Einhängungen. Der Agent und Open Design kommen
   gar nicht hinaus (`netz.nft`), auch nicht an den PC, das Heimnetz, das Tailnet und andere Distros.

**Der Vermittler** (`vermittler.py`) läuft im Abteil unter dem eigenen Benutzer `vermittler`. Nur er darf ins Internet, nur
er kann die Anmeldung lesen. Die CLI des Agenten hat einen wertlosen Platzhalter und spricht mit `127.0.0.1:7457`. Der
Vermittler setzt die echte Anmeldung ein und reicht nur `POST /v1/messages` und `/v1/messages/count_tokens` an
`api.anthropic.com` weiter. `pruefen.ps1` belegt das mit der echten CLI und `attrappe.py` an der Stelle des Modells.

**Was er weiterreicht.** Das Modell kann selbst ins Internet: mit Werkzeugen des Anbieters, etwa dem Abrufen einer Seite,
und bei Bildern, die nur als Adresse in der Anfrage stehen. So käme Inhalt eines Projekts nach außen, obwohl der Agent
kein Netz hat. Deshalb liest der Vermittler jede Anfrage und lässt nur Bekanntes durch: die Felder und Bausteine, die die
CLI braucht, und Werkzeuge, die sie selbst ausführt. Alles andere bekommt `400`, auch was es heute noch nicht gibt.
Weiter geht die neu geschriebene Anfrage, nicht der ursprüngliche Text. Die Listen stehen oben in `vermittler.py`.
Gemessen sind sie am 24.12.2026 an der CLI 2.1.353 am PC, gegen einen Platzhalter an der Stelle des Modells: Datei
schreiben, Bild und PDF lesen, Befehl, Unteragent, Werkzeuge nachladen und Skill gehen durch. Nur die Websuche der CLI
braucht ein Werkzeug des Anbieters. Sie meldet dem Agenten jetzt einen Fehler, und der Lauf geht weiter.

Nach einer neuen Fassung der CLI kann eine Anfrage abgelehnt werden, die sie wirklich braucht. Dann steht im Protokoll
`Abgelehnt:` mit dem Grund, ohne Inhalte. `pruefen.ps1` findet das nur, wenn es schon einen kurzen Lauf trifft.

Das Abteil ist mehr, als der Entwurf in 5.5 verlangt. Der Grund ist ein Fund am Quelltext: Open Design prüft
`OD_API_TOKEN` nicht, wenn eine Anfrage über Loopback kommt (`apps/daemon/src/server.ts`). Teilt WSL sein Loopback mit
dem PC, wäre 7456 für jedes Programm am PC ohne Schlüssel offen. Im Abteil kommt der PC von außen an und braucht ihn.
Gemessen: ohne und mit falschem Schlüssel `401`, mit dem richtigen `200`, über die anderen Adressen des PCs zu.

**Keine Konnektoren des Kontos.** Mit einer Abo-Anmeldung lädt die CLI von selbst die Konnektoren des Kontos, etwa Post,
Kalender und Ablage. Im ersten echten Lauf standen sie dem Agenten offen; aufgerufen hat er laut Protokoll keinen.
Seitdem sperren sie zwei Stellen aus `cli.sh`: `/etc/claude-code/managed-mcp.json` mit leerer Liste, für den Agenten
nicht änderbar, und `ENABLE_CLAUDEAI_MCP_SERVERS=false` in der Hülle. Gemessen mit `claude mcp list`: vorher zwölf
Konnektoren, danach keiner, auch beim direkten Aufruf der CLI ohne die Hülle.

Was bleibt:

- Der Agent kann das Modell über den Vermittler beliebig oft aufrufen, solange Open Design läuft. Das wird bisher nur
  gezählt (nächster Abschnitt). Schutz sind bis dahin die Laufzeit von 30 Minuten und zehn Läufe am Tag.
- Was der Agent dem Modell schreibt, liest der Anbieter des Modells, wie bei jedem Aufruf.
- Er teilt sich den Benutzer mit Open Design. Er kann also dessen Daten und andere Projekte darin lesen und Open Design
  ohne Schlüssel ansprechen.
- `anmelden.ps1` und `dienste_messen.ps1` laufen ohne Abteil.

## Modellaufrufe zählen

Der Vermittler schreibt beim Start und je Aufruf eine Zeile mit Zeit (UTC), Weg und Status auf die Fehlerausgabe:

```text
vermittler: 2026-12-24T16:26:04Z POST /v1/messages 200
```

Die Ausgabe von `starten.ps1` muss dafür in eine Datei gehen, `*>> <Datei>`. Wie viele Aufrufe ein Lauf gemacht hat, zeigt
danach, aus dem Ordner, der `spaces` enthält:

```powershell
python -m spaces.entwurf.umgebung.aufrufe_zaehlen <Datei>
```

Je Lauf steht dort eine Zeile: Aufrufe, davon ohne Erfolg, davon nach dem Ende des Auftrags, dazu die Vorabfragen
(`count_tokens`). Zugeordnet wird über die Zeit, denn es läuft immer nur ein Auftrag. Geht die Uhr der Distro anders als die
des PCs, etwa nach dem Aufwachen, verrutscht die Zuordnung am Rand. `UNVOLLSTAENDIG` heißt: Das Protokoll beginnt erst
nach dem Beginn des Laufs.

## Nutzungsdaten

Abgeschaltet durch dreierlei: eine leere Umgebung ohne jedes Ziel, `app-config.json` mit allem auf „aus“ und die Schalter
der CLI (`DISABLE_TELEMETRY` und weitere). Belegt am 23.12.2026:

- `GET /api/analytics/config` antwortet `{"enabled":false,…,"key":null,"host":null}`; das Protokoll meldet beim Start
  `effective run sink { kind: 'none' }`.
- `verkehr.sh` hat vom Start an 150 Sekunden mitgezählt, samt Anlegen eines Projekts, Hochladen, Abrufen und
  Agentenliste: keine Namensanfrage, keine Verbindung, kein abgelehnter Versuch. Zehn verworfene Pakete waren die
  IPv6-Nachbarsuche des Kernels. Eine Gegenprobe am Ende tauchte in der Messung auf.

Im ersten echten Lauf (24.12.2026, 36 Sekunden) gingen Verbindungen nur an `api.anthropic.com` und
`mcp-proxy.anthropic.com`, die Adresse der Konnektoren, die die CLI seitdem nicht mehr lädt. Erneut messen:

```powershell
wsl -d vibemind-entwurf -u root --cd / -- /usr/local/lib/vibemind/verkehr.sh 600
```

## Entfernen

`--unregister` löscht die Distro samt Anmeldung und allen Projekten darin endgültig. Danach den Ordner löschen, der bei
`-Ordner` stand.

```powershell
wsl --unregister vibemind-entwurf
```
