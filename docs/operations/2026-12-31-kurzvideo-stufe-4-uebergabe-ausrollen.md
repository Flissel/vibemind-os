# Kurzvideo Stufe 4 (Übergabe an die Werkbank): Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. **Jeder Schritt braucht sein eigenes Ja des
Betreibers**, auch die Rückwege.

Stufe 4 übergibt ein Reel-Konzept aus Rowboat an die Werkbank: Werkzeug `kurzvideo_auftrag_aus_konzept` im Dienst
`rowboat-auftraege`, Eingang `POST /api/auftraege/kurzvideo` in Sales, Abschnitt „Übergabe“ im Skill
`kurzvideo-konzept`. Keine Datenbank-Änderung, kein neuer Schlüssel, kein neuer Port, kein Eintrag in `mcp.json`.

**Reihenfolge: Werkbank, Sales, Dienst, Skill, dann einschalten.** Bis zum Einschalten (Schritt 5) nimmt Sales kein
Kurzvideo an. Zurück geht es in umgekehrter Reihenfolge, der Schalter zuerst.

**`bauen.ps1` wird hier nicht benutzt.** Der volle Lauf und `-NurGedaechtnis` übertragen auch den Kontext des
Claude-Shims samt Budget-Dateien. Der Shim wird in keinem Schritt übertragen, gebaut oder neu gestartet. (`-NurAuftraege`
fasst den Shim nicht an, überschreibt aber `compose.yml` am Ziel; darum kopiert Schritt 3 nur die vier Dateien.)

Platzhalter: `<host>` ist der Rechner mit Rowboat-Server und Sales, `<Arbeitsordner>` der Arbeitsordner des
Rowboat-Servers (darin `skills/`), `<commit>` der Stand von vibemind-os mit dieser Stufe. Befehle am PC in Git Bash, im
Wurzelordner eines Checkouts auf `<commit>`.

## Der Schalter

| Wo | Variable | Vorgabe | Wirkung |
|---|---|---|---|
| Sales (`sales-ui` und `auftrag-bote`) | `KURZVIDEO_BESTELLEN` | leer = aus | nur `an` nimmt Bestellungen an |

Aus heißt: Sales antwortet 409 „Kurzvideos sind hier noch nicht eingeschaltet. Es wurde nichts bestellt.“ Der Schalter gilt
nur für das einfache Kurzvideo. Strich- und Song-Reels haben eigene Schalter und brauchen diesen nicht; lange Videos
haben keinen.

## Schritt 1: Werkbank-Arbeiter am PC

Die Kurzform (Migrationen 119 und 120) steht schon, **dieser kleine Nachtrag aber nicht**: Sales legt `pfad`, `name`
und `marke` mit in `eingabe.kurzvideo`. Ein Arbeiter ohne `UEBERGABE_FELDER` lehnt jede Übergabe ab („Unbekanntes Feld
"pfad" im Kurzvideo-Konzept.“), und der Auftrag zählt trotzdem zur Tagesgrenze.

1. Vorher sehen, dass kein Video in Arbeit ist (Marketing → Lange Videos).
2. `spaces/marketing/workers/werkbank_kurzform.py` im PC-Betrieb auf `<commit>` bringen, auf dem dort üblichen Weg.
3. Den Prozess des Werkbank-Arbeiters beenden (der Starter startet nur fehlende Dienste), dann:

```
powershell -File spaces/marketing/claw/scripts/marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter
```

**Startet neu:** nur der Werkbank-Arbeiter. Der Marketing-Wächter zählt auch geplante Neustarts; mit anderen Neustarts
bündeln. **Prüfen:** `/healthz` des Arbeiters, Startzeit nach dem Umstellen.

**Rückweg:** die vorige Fassung der Datei, Arbeiter neu starten. Nur, solange kein Auftrag aus einer
Kurzvideo-Übergabe offen ist.

## Schritt 2: Sales

Zweig `cc/song-reel-annahme` im Sales-Repo zusammenführen und auf dem üblichen Weg ausrollen (Runbook dort, Abschnitt
„Übergaben aus Rowboat“). Er enthält `cc/kurzvideo-annahme` und den Schalter. **`cc/kurzvideo-annahme` allein kennt den
Schalter nicht** und nähme Bestellungen sofort an. Kein SQL. Den laufenden Stand vorher notieren und das laufende Abbild mit einem eigenen Tag
sichern. Vorher die WhatsApp-Sitzung prüfen: Steht sie auf `failed`, wird die Abnahme rot und das Update nimmt sich
zurück.

**Startet neu:** `sales-ui` (neuer Eingang) und `auftrag-bote` (holt offene Übergaben nach) brauchen den neuen Code
**beide**; ein alter Bote verwirft eine offene Kurzvideo-Übergabe. Das übliche Update stellt alle Sales-Dienste neu und
zieht Marketing auf demselben Rechner mit; das vorher wissen. `KURZVIDEO_BESTELLEN` bleibt leer.

**Prüfen** (legt nichts an, weil kein Schlüssel mitgeht), auf `<host>`:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8791/api/auftraege/kurzvideo
```

Erwartung `401`. `303` oder `404` heißt: Der neue Code läuft nicht.

**Rückweg:** den gesicherten Stand und das gesicherte Abbild, dieselben Dienste neu erstellen. Vorher nachsehen, ob
Kurzvideo-Übergaben offen sind (`status = 'offen' and konzept ? 'kurzvideo'`); alter Code verwirft sie. Fertige und
laufende Aufträge bleiben unberührt.

## Schritt 3: Dienst `rowboat-auftraege`

Nur nach Schritt 2. Altes Abbild und alte Dateien sichern, vier Dateien kopieren, nur diesen einen Dienst bauen:

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:local rowboat-auftraege:vor-kurzvideo && cp -a auftraege auftraege.vor-kurzvideo'
(cd spaces/rowboat/deploy/headless/auftraege && scp Dockerfile server.py konzept_lesen.py kurzvideo_lesen.py <host>:rowboat-headless/auftraege/)
ssh <host> 'cd ~/rowboat-headless && docker compose --profile auftraege build rowboat-auftraege && docker compose --profile auftraege up -d --no-deps --no-build rowboat-auftraege'
```

`docker compose` nie ohne den Namen `rowboat-auftraege` aufrufen, sonst fasst es andere Dienste an, auch den Shim.

**Startet neu:** nur `rowboat-auftraege`, wenige Sekunden. Der Rowboat-Server bleibt laufen.

**Prüfen:** `docker compose --profile auftraege ps rowboat-auftraege` zeigt `healthy`; das Protokoll des Containers
zeigt keinen `ModuleNotFoundError`. Das erste Werkzeug `video_auftrag_aus_konzept` ist unverändert.

**Rückweg:**

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:vor-kurzvideo rowboat-auftraege:local && rm -r auftraege && mv auftraege.vor-kurzvideo auftraege && docker compose --profile auftraege up -d --no-deps --no-build --force-recreate rowboat-auftraege'
```

## Schritt 4: Skill `kurzvideo-konzept`

Nur nach Schritt 3. Erst damit weiß der Agent von der Übergabe. Die Sicherung liegt außerhalb von `skills/`, damit sie
nicht als zweiter Skill geladen wird:

```
ssh <host> 'cp <Arbeitsordner>/skills/kurzvideo-konzept/SKILL.md ~/kurzvideo-konzept.SKILL.vor-stufe-4.md'
ssh <host> 'cat > <Arbeitsordner>/skills/kurzvideo-konzept/SKILL.md' < spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md
```

**Startet neu:** nichts. Das Protokoll des Rowboat-Servers meldet `[disk-skills] reloaded`.

**Rückweg:** `ssh <host> 'cp ~/kurzvideo-konzept.SKILL.vor-stufe-4.md <Arbeitsordner>/skills/kurzvideo-konzept/SKILL.md'`

## Schritt 5: Einschalten

Mit eigenem Ja, nach den Schritten 1 bis 4 und vor der Probe: In der Umgebungsdatei von Sales `KURZVIDEO_BESTELLEN=an`, dann
`sales-ui` und `auftrag-bote` neu anlegen. Beide brauchen den Wert.

**Startet neu:** `sales-ui`, `auftrag-bote`. **Prüfen:** Beide laufen, ihre Protokolle zeigen keinen Fehler. Ob der Schalter
wirkt, zeigt erst die Probe.

**Rückweg (Not-Aus):** `KURZVIDEO_BESTELLEN` leeren und beide Container neu anlegen: Es kommt nichts mehr an. Schon angelegte
Aufträge laufen weiter. Eine noch offene Übergabe bleibt liegen und verfällt nach 24 Stunden; bis dahin warten auch jüngere
offene Übergaben, lange Videos eingeschlossen.

## Schritt 6: Probe

**Das legt einen echten Auftrag an** und zählt zur Tagesgrenze (zwei Videos je Laden und Tag, lange und kurze zusammen).
Die Werkbank baut danach ein Video; was dabei kostet, hängt von Stimme und Bildern des Konzepts ab. Nur mit eigenem Ja.

Im Chat: „Gib das Reel-Konzept <Name> an die Werkbank.“ Erwartung: Auftrag angelegt, die richtige Marke, der Link
öffnet die Werkbank-Seite. Dieselbe Bitte noch einmal: „Dieses Konzept läuft schon als Auftrag …“. Das Protokoll des
Dienstes zeigt `form=kurzvideo`.

## Gut zu wissen

- **Marke:** Beim Reel setzt die App die Marke nicht. Ohne genannte Marke geht der Auftrag an die Marke des Ladens, auch
  wenn in der App eine andere aktiv ist. Nennt der Betreiber eine, trägt der Agent sie ein; erlaubt sind nur die Marken
  aus `MARKETING_MANDANTEN_ERLAUBT` in Sales.
- **Erlaubnis im Chat:** Das Werkzeug ist nicht vorab freigegeben. Im Auto-Modus (Vorgabe) entscheidet ein Modell über
  den Aufruf, sonst fragt Rowboat den Betreiber.
