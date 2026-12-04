# Plan: Rowboat ohne eigene App – die Oberfläche läuft in VibeMind, der Kern im Hintergrund

Stand 04.12.2026. Der Betreiber hat den Plan am 04.12. freigegeben, mit dem Auftrag zu bauen. Die Antworten auf die offenen Fragen stehen unter „Entscheidungen 04.12.“ (Abschnitt 11).

Grundlagen:
- Spezifikation: `docs/superpowers/specs/2026-10-24-rowboat-geschaeftsdaten-zentrale-design.md`, ein Kern auf dem Mini-PC und der PC im Fern-Modus.
- Plan `2026-10-17-rowboat-einbettung.md`, der heutige Embed-Weg.
- Plan `2026-10-24-rowboat-zentrale-teil-a-mini-pc.md`, der kopflose Kern.

Gelesener Stand:
- vibemind-os master `f06274d1`, gelesen wurden `spaces/rowboat/rowboat/apps/x` (vendored) und `scripts/`.
- voice `electron-app/`, gelesen wurden `rowboat-manager.js`, `rowboat-embed-view.js` und `rowboat-embed-client.js`.

## 0. Kurzantwort auf die zwei Fragen

**„Was hält uns davon ab, nur die Umgebung zu haben und je Space umzubenennen?“**

Technisch hält uns wenig davon ab. Die Rowboat-Oberfläche (der Renderer) ist eine abgeschottete Webseite. Sie braucht von außen nur drei Dinge:
- `window.ipc` mit invoke/send/on,
- `window.featureFlags`,
- `window.electronUtils` mit getPathForFile und getZoomFactor (`apps/main/src/preload.ts`).

Der Kern läuft heute schon kopflos als `rowboat-server`. Er bietet `POST /rpc/{kanal}`, WS `/events`, `GET /workspace/*` und `GET /health`.

VibeMind lädt den Renderer bereits in einer eigenen BrowserView. Heute hängt dahinter aber noch die zweite Electron-App (`start_desktop.py --embed`), und die erzeugt Tray, Kurzbefehle und Prozess.

Für den Wegfall der zweiten App fehlen vier Dinge:
1. Ein Adapter `window.ipc` → Kern.
2. Etwa 20 Fensterkanäle, die VibeMind selbst bedient.
3. Die Auslieferung der Oberflächendateien durch VibeMind.
4. Die Rückrufe des Kerns, zum Beispiel für Anmeldung und Links.

„Umbenennen je Space“ hat zwei Ebenen:
- **Rahmen in VibeMind:** Kopfzeile, Reiter und Fenstertitel tragen den Space-Namen. Das geht sofort und ohne Eingriff in Rowboat.
- **In der Rowboat-Oberfläche selbst:** Begrüßung, Titel und Menütexte sind fest verdrahtet, mit rund 470 Fundstellen im Renderer. Einen Laufzeitschalter gibt es nicht. Dafür ist ein kleiner Eingriff im Fork nötig (siehe 5.4).

**„Können wir das Frontend von denen nicht benutzen?“**

Doch. Wir benutzen genau ihr Frontend, also den Renderer. Wir benutzen nur ihre **Hülle** nicht, also den Electron-Hauptprozess mit Tray, Fenstern, Menü und Updater.

Nicht mitkommen können die Teile, die an der Hülle hängen:
- der eingebaute Browser-Bereich,
- das Video-Fenster,
- Quick-Ask und die Sprechtaste,
- die Meeting-Erkennung,
- der Selbst-Updater.

Diese Teile meldet die Oberfläche dann als „nicht verfügbar“.

## 1. Zielbild

```
VibeMind (voice/electron-app, EIN Prozess, EIN Taskleisten-Eintrag)
├─ Hauptfenster
│   └─ Space-Ansicht „<Space-Name>“
│        └─ BrowserView  app://-/index.html   (Rowboat-Renderer, gebündelt in VibeMind)
│             preload: rowboat-direkt-preload  → window.ipc / featureFlags / electronUtils / branding
├─ main: RowboatDirekt
│   ├─ Verbindung zum Kern: POST /rpc/{kanal}, WS /events, GET /workspace/*   (Token nur hier)
│   ├─ bediente Fensterkanäle (dialog, shell, export …) und Start-Stummel
│   └─ Rückrufe des Kerns: Benachrichtigung, Link öffnen, Fokus, Anmelde-Loopback
└─ (nur Lokal-Modus) Kind-Prozess rowboat-server mit eigenem WorkDir

Mini-PC (Fern-Modus, Normalfall)
└─ EIN rowboat-server = EIN Kern = EIN WorkDir
    ├─ agents/spaces/<space-id>.md        je Space ein Agent
    ├─ Projekt „<Space-Name>“             je Space Gruppen-Chats
    ├─ knowledge/spaces/<space-id>/       je Space ein Wissensbereich
    └─ config/oauth.json + cipher-key     Anmeldungen bleiben beim Kern
```

Grundsätze:
- **Ein Kern.** Keine Rowboat-Instanz je Space. Das entspricht dem Anti-Ziel der Spezifikation, nach dem zwei Kerne nicht auf demselben Wissen arbeiten sollen.
- **Keine zweite App.** Es gibt keinen Tray-Eintrag und keinen eigenen Reiter unten in der Taskleiste. Rowboat ist eine Ansicht in VibeMind.
- **Dasselbe Frontend.** Der Renderer kommt unverändert aus dem Fork, bis auf einen kleinen Branding-Haken.
- **Das Token bleibt im VibeMind-Hauptprozess.** Der Renderer sieht es nie.

## 2. Kritische Prüfung der Vorschläge der Koordination

| Vorschlag | Bewertung |
|---|---|
| VibeMind spricht direkt mit dem kopflosen Kern, die zweite App entfällt | **Richtig.** Server und Client-Bausteine (`packages/client`: `createRpcClient`, Events-Client) gibt es schon, und sie sind portabel. |
| Ein Kern, je Space Agent oder Bereich, keine Instanz je Space | **Richtig.** Eine Instanz je Space hieße je Space ein WorkDir mit Sperre, ein eigener Port, eine eigene OAuth-Anmeldung und ein eigener Wissens-Spiegel. Das sind bei 19 Spaces 19 Mal Aufwand und 19 Wissensstände. |
| Renderer in VibeMind-Electron, `window.ipc` per Adapter auf `/rpc` und WS | **Machbar, mit einer Korrektur:** Der Adapter gehört in den **Hauptprozess**, nicht in den Preload. Sonst läge das Bearer-Token in der Webseite. Der Preload reicht nur `ipcRenderer.invoke('rowboat:rpc', kanal, args)` weiter. |
| Kanalzahlen | **Korrektur:** `packages/shared/src/ipc.ts` hat **503** Kanäle: 449 Aufrufe und 54 Push-Kanäle. Der Server bedient **314** Aufrufkanäle in einer einzigen Positivliste (`apps/server/src/channels.ts`, `RPC_CHANNELS`) und 21 Push-Kanäle über WS. Eine Sperrliste gibt es nicht. Die zuerst genannten 458/287 waren zu niedrig. Damit bleiben **rund 135 Aufrufkanäle**, die heute nur der Electron-Hauptprozess kennt. Die genaue Zahl schreibt der Abdeckungstest fest (7.1). |
| Electron-Kanäle „weglassen oder bedienen“ | **Weder pauschal noch still.** Ein Aufruf ohne Antwort lässt die Oberfläche hängen. Jeder Kanal kommt in genau eine von vier Klassen: Kern / VibeMind bedient / fester Stummel / abgelehnt mit klarer Meldung (wie heute `embed_unsupported` für `browser:` und `video:`). |
| Branding je Space | **Teilweise.** Im Rahmen geht es sofort, in der Oberfläche nur mit Fork-Haken. Die einzige Stelle von außen ist heute CSS-Einspritzung. |
| `turns:subscribe` über RPC | **Geht nicht über `/rpc`.** Das Abonnement läuft über WS `{type:'subscribe', topic:'turn-deltas'}`. Der Adapter muss die beiden Kanäle umleiten. |

Zusätzlich gefunden, im Vorschlag nicht enthalten:
- **Die Oberflächendateien liegen nicht beim Kern.** Der Server liefert keine UI aus. VibeMind muss den Renderer-Build selbst mitbringen und unter `app://-` ausliefern.
- **Der Vault-Map-Job** läuft heute in der Embed-App mit, aber nur lokal. Er fällt nicht einfach weg, sondern muss in den Kern oder als VibeMind-Aufgabe umziehen.
- **Dateipfade im Fern-Modus:** `shell:openPath`, `getPathForFile` und ähnliche Kanäle liefern Pfade auf dem PC, der Kern liegt aber auf dem Mini-PC. Das braucht Hochladen und Herunterladen statt Pfaden (siehe 3.3).
- **Versionsgleichheit:** Der gebündelte Renderer und der Kern müssen zur selben Rowboat-Fassung gehören.

## 3. Was VibeMind (voice/electron-app) selbst übernehmen muss

### 3.1 Verbindung

- **`RowboatDirekt` im Hauptprozess**, als neues Modul neben `rowboat-manager.js`, kein Ersatz.
  - Er nutzt die Logik aus `packages/client` (`rpc.ts`, `events.ts`) bzw. baut sie nach.
  - Er stellt bereit: `invoke(kanal, args)` → `POST /rpc/{kanal}` mit Bearer, `on(push)` → WS `/events` und `subscribe('turn-deltas')`.
  - Zeitlimits, Wiederverbindung mit Wartezeit und die Fehlerklassen Netz, 401, 403 und 5xx werden sauber an den Renderer gemeldet.
- **Preload `rowboat-direkt-preload`** im Sandbox-Modus mit `contextIsolation`. Er stellt bereit:
  - `window.ipc` als Brücke zu `RowboatDirekt`,
  - `window.featureFlags` mit `{spaces:false, konzeptGast:false}`,
  - `window.electronUtils`, darin `getPathForFile` über `webUtils.getPathForFile` und `getZoomFactor`,
  - neu `window.branding` (siehe 5.4).
- **Protokoll `app://`** in der Sitzung `persist:rowboat-embed`:
  - `app://-/…` liefert den gebündelten Renderer-Build aus dem Dateisystem. Die Pfade sind auf das Build-Verzeichnis begrenzt, `..` wird abgelehnt.
  - `app://workspace/…` wird als `GET /workspace/…` am Kern mit Bearer aus dem Hauptprozess weitergeleitet.
  - Herkunft und Partition bleiben **gleich wie heute**. Dann bleibt der Browser-Speicher erhalten (siehe 9.3).
- **Zwei Modi:**
  - **Fern (Normalfall):** nur die Verbindung zum Kern auf dem Mini-PC.
  - **Lokal (optional, Frage 10.4):** VibeMind startet `rowboat-server` als Kind-Prozess, mit dem Electron-Binary und `ELECTRON_RUN_AS_NODE=1`, eigenem WorkDir und eigenem Port. Den Port wählt das System, VibeMind liest ihn aus dem Start-Handschlag.
- **Gesundheit:** `GET /health` beim Start und alle 30 s.
  - Ist der Kern nicht erreichbar, zeigt die Space-Ansicht „Kern nicht erreichbar“ und einen Knopf „Erneut verbinden“. Ein Prozess wird dabei nicht neu gestartet.
- **Versionsabgleich:** Beim Start werden die Version des Renderer-Builds und die Kernversion aus `/health` bzw. `app:getVersions` verglichen. Bei Abweichung erscheint ein Hinweis in der Ansicht, ohne Sperre.

### 3.2 Token

- **Kern-Token (Bearer):**
  - Es liegt wie heute in der Fern-Konfiguration des Betreibers, außerhalb von Repo und Plan.
  - Nur der VibeMind-Hauptprozess liest es. Es wird nie an den Renderer gegeben, nie geloggt und nie in Fehlermeldungen geschrieben.
  - Das Anlegen übernimmt der Betreiber beim Ausrollen.
- **Eingeschränkter Schlüssel (Vorschlag):** Der Server kann beschränkte Schlüssel (`scoped-keys`). VibeMind bekommt einen eigenen Schlüssel nur für die Kanäle, die die Oberfläche braucht. Dann kann eine gekaperte Oberfläche keine Server-Verwaltung (`server:*`) aufrufen.
- **Anmeldungen bei Diensten (OAuth):**
  - Die Tokens bleiben im Kern (`config/oauth.json`, verschlüsselt mit `cipher-key`), wie in der Spezifikation vorgesehen. VibeMind speichert keine.
  - Neu ist, dass VibeMind den Rückruf `loopback-bind`/`loopback-close` bedient. VibeMind öffnet den lokalen Rückkehrport am PC, auf dem der Browser läuft, und leitet über das vorhandene Loopback-Relay an den Kern weiter.
  - Ohne diesen Rückruf scheitert jede neue Anmeldung bei Post oder Kalender.

### 3.3 Fensterkanäle

**A. Rückrufe des Kerns** (`apps/main/src/server-host.ts`, heute bedient die Embed-App sie):

| Rückruf | VibeMind macht |
|---|---|
| `notifications` | VibeMind-Benachrichtigung mit Space-Namen |
| `open-url` | `shell.openExternal`, nur für `https:`, `http:` und `mailto:`. Alles andere wird abgelehnt. |
| `focus-client` | VibeMind-Fenster und Space-Ansicht nach vorn |
| `loopback-bind` / `loopback-close` | Anmelde-Rückkehrport (siehe 3.2) |
| `browser-control`, `screen-pointer`, `text-insert` | Ablehnen mit „in VibeMind nicht verfügbar“ |

**B. Fehlende Kanäle für die Kernfunktionen.** Das ist die Antwort auf „welche werden wirklich gebraucht“:

| Funktion | Kanal | VibeMind macht | Fern-Modus |
|---|---|---|---|
| Chat | `turns:subscribe` / `turns:unsubscribe` | Umleitung auf WS-Thema `turn-deltas` | gleich |
| Chat | `sessions:downloadLog`, `runs:downloadLog` | Speichern-Dialog, Inhalt per RPC holen, Datei schreiben | gleich |
| Chat | `dialog:openDirectory` | Ordner-Dialog | **Problem:** Der Pfad liegt auf dem PC. Im Fern-Modus nur dort anbieten, wo der Kern den Pfad nicht selbst öffnet, sonst ausgrauen. |
| Chat | Datei ablegen (`electronUtils.getPathForFile`) | `webUtils.getPathForFile` | **Hochladen statt Pfad**, über den vorhandenen Anhangsweg des Kerns (in Schritt P1 prüfen) |
| Notizen | `export:note`, `workspace:exportCopy` | Speichern-Dialog, Inhalt per RPC oder `/workspace/*`, Datei schreiben | gleich |
| Notizen | `workspace:pickImage` | Datei-Dialog, Bild hochladen | gleich |
| Notizen | `shell:openPath` (10 Aufrufstellen) | Lokal: öffnen. Fern: über `/workspace/*` in einen temporären Ordner laden und öffnen. | Download nötig |
| Notizen | `shell:showItemInFolder` | Lokal: zeigen. Fern: ausgrauen. | ausgrauen |
| Notizen | `shell:previewFile` | wie `openPath` | Download nötig |
| Notizen | `spreadsheet:load`, `spreadsheet:find` | Lokal bedienen, im Fern-Modus erst nach Download | Download nötig |
| Wissen | Liste, Suche, Graph | **nichts fehlt**, alles liegt beim Kern | – |

**C. Start-Kanäle.** Ohne sie startet die Oberfläche nicht sauber. Es sind feste Stummel:

| Kanal | Antwort |
|---|---|
| `analytics:bootstrap` | aus |
| `app:consumePendingDeepLink` | Space-Auswahl (siehe 5.3) |
| `app:consumeUpdateInfo` | keine |
| `app:consumePendingTrayCommand` | keiner |
| `quickAsk:getShortcut` | leer |
| `quickAsk:appReady` | ok, ohne Wirkung |
| `ptt:getStatus` | aus |
| `models:checkRecommendationUpdate` | nichts |
| `app:getVersions` | Versionen von VibeMind, Renderer-Build und Kern |
| `updater:getStatus` | „von VibeMind verwaltet“ |
| `models:listImageModels` | leere Liste, bis geklärt ist, ob der Kern das kann |

**D. Alle übrigen Electron-Kanäle:**
- Sie werden abgelehnt, mit derselben Fehlerform wie heute `embed_unsupported`.
- Die Liste steht im Abdeckungstest.
- Nach Gruppen sind das: Fenster, Dialog und Shell-Rest (58), `spaces:*` (26), `app:*`-Rest (12), `integrations:*` (8), `server:*` (6), `updater:*` (3), `browser:*`, `video:*` und Kleinkram.

## 4. Was wegfällt

- Die zweite Electron-App mit eigenem Prozess, Fenster, Taskleisten-Eintrag und Tray-Symbol.
- `start_desktop.py --embed` mit `ROWBOAT_EMBED`, `ROWBOAT_SINGLE_INSTANCE` und `ROWBOAT_TELEMETRY_DISABLED`. Erst in Stufe 5 wird es entfernt, bis dahin ist es der Rückweg.
- Der Embed-Weg in voice: `rowboat-embed-client.js` (WS `/embed`), der HTTP-Abruf der UI vom Embed-Host und auf Rowboat-Seite `embed-bridge`. Auch das erst in Stufe 5.
- Quick-Ask, die Sprechtaste (PTT) und ihre globalen Kurzbefehle, die der versteckte Prozess heute anmeldet. Sie können mit VibeMind-Kurzbefehlen kollidieren (Frage 10.3).
- Der eingebaute Browser-Bereich, das Video-Fenster und die Meeting-Erkennung.
- Selbst-Updater, Autostart-Eintrag und das eigene Link-Schema (Deep Links von außen).
- `integrations:*` als Fensterkanäle. Die Anmeldungen laufen weiter über den Kern und den Loopback.
- `server:*`-Kopplung über das lokale Netz und die 26 `spaces:*`-Kanäle der Web-Variante.
- Das Single-Instance-Problem, also zwei Prozesse, die um dasselbe userData ringen.

**Fällt nicht weg, zieht um:**
- **Vault-Map-Job:** in den Kern (bevorzugt, da Fern-Modus) oder als VibeMind-Aufgabe.
- **Benachrichtigungen und Links:** Sie laufen jetzt über VibeMind.

## 5. Je Space: Name, Agent und Bereich

### 5.1 Aufbau im einen Kern

| Teil | Ort im Kern | Zweck |
|---|---|---|
| Agent | `agents/spaces/<space-id>.md` mit Frontmatter `name`, `provider`, `model`, `description`, `tools` | Persona, Werkzeuge und Modell je Space |
| Projekt | `projects:*` mit dem Namen des Space | Gruppen-Chats und Verlauf je Space |
| Wissensbereich | `knowledge/spaces/<space-id>/` | Notizen und Ablagen je Space |

**Name:**
- Es gibt eine einzige Quelle, `space_agent_registry.yml` (19 Spaces). Ein Anzeigefeld kommt dazu, falls es fehlt.
- Rowboat kennt nur `space-id`. Den sichtbaren Namen setzt VibeMind, im Rahmen und über `window.branding` (siehe 5.4).
- Die 13 Karten in `vibemind-spaces/` sind Lesekarten, keine Agenten. Eine Zuordnung Space → Agent gibt es heute nicht. Dieser Plan führt sie ein.

### 5.2 Welche Spaces zuerst

Nicht jeder der 19 Spaces braucht einen Rowboat-Agenten. Der Vorschlag lautet, mit drei Spaces zu beginnen und den Rest nach Bedarf zu ergänzen (Frage 10.5):
- `rowboat` wird zum allgemeinen Assistenten. Der heutige Agent `rowboat-chat` wird zu `agents/spaces/rowboat.md`.
- `ideas` als Space mit Bubble-Wissen über den Spiegel.
- `research` als Space mit Wissensablage.

Agenten-Dateien werden **erst nach Ja** angelegt (Regel: kein Agent ohne Freigabe).

### 5.3 Space-Auswahl beim Öffnen

- Öffnet man in VibeMind „Rowboat im Space X“, beantwortet VibeMind `app:consumePendingDeepLink` mit einem Verweis. Dieser wählt Agent und Projekt des Space vor.
- Beim Wechsel ohne Neuladen nutzt VibeMind den zugehörigen Push-Kanal des Renderers. Welcher das ist, wird in P1 im Renderer-Code geprüft. Gibt es keinen, lädt die Ansicht neu.
- Eine BrowserView für alle Spaces, mit Wechsel per Verweis, spart Speicher. Je Space eine eigene View wäre schneller beim Wechsel, kostet aber Speicher. Der Vorschlag ist **eine** View.

### 5.4 Branding in der Oberfläche

- Fest verdrahtet sind `productName`, die Forge-Konfiguration, der Titel in `index.html`, Menü, Tray und rund 470 Stellen im Renderer.
- Vorschlag für einen **minimalen Fork-Haken** auf dem Fork-Zweig `vibemind`:
  - Der Renderer liest `window.branding?.{produkt, space, akzentfarbe}`.
  - Er nutzt das an wenigen sichtbaren Stellen: Fenstertitel, Begrüßung im leeren Chat, Kopf der Seitenleiste und Leerzustände.
  - Fehlt `window.branding`, bleibt alles wie im Original. Das hält spätere Updates klein.
- Alles Übrige passt CSS-Einspritzung an, die es schon gibt.
- Der Lizenzhinweis von Rowboat bleibt erhalten, etwa unter „Über“ (Frage 10.7).

## 6. Übergang und Rückweg

### Stufe 0: Rowboat-Kern als Ziel und Spiegel-Schalter (offener Punkt, unabhängig, zuerst)

- **Inhalt:**
  - Der Bubble-Abgleich schreibt direkt in den Kern (`ZIEL=kern`, voice-Zweig mit „Rowboat-Kern schreiben“).
  - Der Wissens-Spiegel lässt die Bubble-Ordner aus (`--ohne-bubble-ordner`, in master).
  - So gibt es nie zwei Schreiber für dieselben Ordner.
- **Voraussetzungen:** Die Kanten-Auslöser-Migration (`20261202_canvas_edges_sync_trigger.sql`, ein eigenes Ja) ist eingespielt, und der Umzug ist erledigt.
- **Rückweg:** `ZIEL` zurückstellen und `--mit-bubble-ordner` setzen. Der Spiegel behält `bubble_stand` in `zuletzt`, der nächste Lauf gleicht deshalb ohne Doppelungen ab. Die Kanten-Migration hat ein eigenes Rückweg-Skript.
- **Bezug zu diesem Plan:** keiner im Code. Stufe 0 klärt aber, dass das Wissen in **einem** Kern liegt. Erst dann ist es egal, welche Oberfläche drauf schaut.

### Stufe 1: Direkt-Modus hinter Schalter, ausgeliefert, aber aus

- Neu in voice ist der Schalter `VIBEMIND_ROWBOAT_MODUS=embed|direkt`, **voreingestellt `embed`**.
- Der ganze Code aus Abschnitt 3 ist da, aber für den Nutzer ändert sich nichts.

### Stufe 2: Direkt-Modus gegen einen Testkern

- Getestet wird am Entwicklungsrechner gegen einen lokalen Kind-Kern mit Test-WorkDir und erfundenen Notizen.
- Es gibt keinen Modell-Lauf ohne vorher genannte Aufrufzahl.

### Stufe 3: Direkt-Modus gegen den echten Kern (nur mit Ja)

- Der Schalter wird beim Betreiber auf `direkt` gestellt.
- Die Embed-App bleibt installiert, wird aber nicht mehr gestartet.
- VibeMind prüft beim Start im Direkt-Modus, dass kein Embed-Prozess läuft, und meldet es, falls doch.

### Stufe 4: Space-Agenten anlegen (nur mit Ja)

- Agenten-Dateien, Projekte und Wissensordner werden für die freigegebenen Spaces angelegt (siehe 5.2).

### Stufe 5: Embed-Weg entfernen (nach stabiler Zeit, Vorschlag zwei Wochen, nur mit Ja)

- Entfernt werden `start_desktop.py --embed`, `rowboat-embed-client.js`, der Embed-HTTP-Abruf und auf Rowboat-Seite `embed-bridge` bzw. die Embed-Kanalliste.
- Ab dann ist der Schalter fest auf `direkt`.

**Rückweg (Stufen 1 bis 4):**
- Den Schalter auf `embed` stellen und VibeMind neu starten (Neustart nur mit dem Betreiber).
- **Bedingung:** Die Embed-App muss ebenfalls im Fern-Modus auf **denselben** Kern zeigen. Mit eigenem lokalem Kind-Kern entstünden zwei Wissensstände. Das prüft der Rückweg-Test (7.6), und ein Startcheck warnt davor.
- **UI-Zustand:** Herkunft `app://-` und Partition `persist:rowboat-embed` bleiben in beiden Modi gleich. Entwürfe, zuletzt offener Chat und Einstellungen im Browser-Speicher überstehen den Wechsel in beide Richtungen.

## 7. Tests

Für alle Tests gilt: Sie laufen einzeln und erst ab 2,5 GB freiem Speicher. Es gibt keinen echten Modell-Lauf. Alle Daten sind erfunden.

1. **Kanal-Abdeckungstest:**
   - Beim Renderer-Build entsteht ein Kanal-Manifest aus `packages/shared/src/ipc.ts`, das mit dem Build ausgeliefert wird.
   - Der voice-Test prüft: Jeder Aufrufkanal steht in **genau einer** Klasse (Kern-Liste, VibeMind bedient, Stummel, abgelehnt).
   - Jeder Push-Kanal ist WS-Thema, VibeMind-Ereignis oder ausdrücklich „kommt nicht“.
   - **Er schlägt fehl, wenn ein Rowboat-Update neue Kanäle bringt.**
2. **Adapter-Einheitstests** gegen einen Schein-Server:
   - RPC-Erfolg, 401, 403, 5xx, Netzabbruch und Zeitlimit,
   - WS-Wiederverbindung und `turn-deltas`-Abo und -Abbestellung,
   - Push-Weitergabe nur an die richtige View.
3. **Token-Test:**
   - Der Preload stellt kein Token bereit, und die Renderer-Globals enthalten keines.
   - Logs und Fehlermeldungen enthalten keines; geprüft wird mit einem erfundenen Token-Muster.
4. **Protokoll-Test `app://`:**
   - Auslieferung nur aus dem Build-Verzeichnis, `..` und absolute Pfade werden abgelehnt.
   - `app://workspace/*` wird mit Bearer weitergeleitet.
   - Die Herkunft bleibt `app://-`.
5. **Rückruf-Tests:**
   - `open-url` nur mit erlaubten Schemata,
   - `loopback-bind`/`-close` mit einem Schein-Anbieter (Gegenstück zu `loopback-relay.test.ts` auf Serverseite),
   - abgelehnte Rückrufe melden einen klaren Fehler.
6. **Rückweg-Test:**
   - Umschalten `direkt` → `embed` → `direkt`: Der Browser-Speicher bleibt.
   - Startcheck „beide Modi zeigen auf denselben Kern“.
   - Startcheck „im Direkt-Modus läuft kein Embed-Prozess“.
7. **Ende-zu-Ende mit Testkern** (lokaler Kind-Kern, Test-WorkDir, Schein-Modellanbieter oder ganz ohne Senden):
   - Space öffnen, Name im Rahmen und in der Begrüßung,
   - Chat-Nachricht mit Schein-Antwort und `turn-deltas`,
   - Notiz anlegen, ändern und speichern, `workspace:didChange` kommt an,
   - Wissen suchen und Graph laden,
   - Export einer Notiz,
   - Bild einfügen.
8. **Bestehende Tests bleiben grün:**
   - Rowboat-Seite: `embed-bridge`, `embed-pfad`, `embed-channels`, `server`, `events-client`, `workspace-route`, `scoped-keys`, `restricted-callers`, `loopback-relay`, `headless`.
   - voice: `rowboat-embed-client`, `rowboat-embed-view`.
   - Python: `test_start_desktop`, `test_headless_deploy`, `test_rowboat_umzug`, `test_wissens_spiegel`.
9. **Lücke schließen:** Für `server-host.ts` gibt es heute keinen Test. Für die Rückrufe kommt mindestens ein Vertragstest dazu, der die erwartete Form festhält.

## 8. Reihenfolge der Arbeitspakete und Ausrollen

Immer arbeitet nur ein Opus-Agent, und jedes Paket bekommt einen eigenen Zweig. Gemergt wird erst nach Durchsicht, gepusht oder ausgerollt erst nach Ja.

| Paket | Inhalt | hängt ab von |
|---|---|---|
| P0 | Stufe 0 (Kern als Ziel und Spiegel-Schalter). Code ist da, es fehlt nur Ausrollen mit Ja. | Kanten-Migration, Umzug |
| P1 | Klärung im Code: Anhangsweg im Kern, Push-Kanal für Verweise, `models:listImageModels`, Kanal-Manifest beim Build | – |
| P2 | Fork: Kanal-Manifest erzeugen, `window.branding`-Haken, Sync nach vibemind-os | P1 |
| P3 | voice: `RowboatDirekt` (Verbindung, Token, Gesundheit, Versionsabgleich) und Adapter-Tests | P1 |
| P4 | voice: Preload, `app://`-Protokoll, gebündelter Renderer-Build, Protokoll- und Token-Tests | P2, P3 |
| P5 | voice: Fensterkanäle B, Stummel C, Ablehnung D, Rückrufe A, Abdeckungstest | P4 |
| P6 | voice: Schalter `VIBEMIND_ROWBOAT_MODUS`, Startchecks, Space-Rahmen und Auswahl, Rückweg-Test | P5 |
| P7 | Ende-zu-Ende mit Testkern (Stufe 2) | P6 |
| P8 | Vault-Map-Job umziehen | P1 |
| P9 | Stufe 5 (Embed-Weg entfernen) | Stufe 3 stabil, Ja |

**Ausrollen:**
- Jede Stufe einzeln und nur mit Ja des Betreibers.
- Zuerst Entwicklungsrechner, dann Betreiber-PC.
- Neustarts nur in Abstimmung mit der Koordination.
- Das Token legt der Betreiber selbst an.

## 9. Risiken

### 9.1 Single-Instance
- **Heute:** Die Embed-App sperrt ihr userData. Ein zweiter Start (Nutzer klickt Rowboat, VibeMind startet die versteckte App) kollidiert, und Kurzbefehle werden doppelt angemeldet.
- **Nachher:** Es gibt nur einen Prozess, das Problem entfällt.
- **Im Übergang:**
  - Der Direkt-Modus darf die Embed-App nie starten. Ein Startcheck meldet einen laufenden Embed-Prozess.
  - Im Lokal-Modus hält der Kind-Kern seine WorkDir-Sperre. Ein zweiter VibeMind-Start nutzt den vorhandenen Kern, statt einen zweiten zu starten.

### 9.2 Anmeldungen
- Neue OAuth-Anmeldungen brauchen den Loopback-Rückruf, den jetzt VibeMind bedient. Fehlt er, scheitern Post- und Kalender-Anmeldungen still.
- Im Fern-Modus öffnet der Browser auf dem PC, das Token landet über das Relay im Kern.
- Nach dem Umzug werden die Anmeldungen einmal neu registriert (Spezifikation).
- Bereits gespeicherte Tokens im Kern bleiben vom Moduswechsel unberührt.

### 9.3 Browser-Speicher
- Der Zustand der Oberfläche (Entwürfe, Einstellungen, zuletzt offener Chat) liegt in localStorage und IndexedDB der Partition `persist:rowboat-embed` unter Herkunft `app://-`.
- **Jede Änderung von Herkunft oder Partition löscht ihn sichtbar.** Darum bleiben beide gleich.
- Die Partition wird nicht mit dem VibeMind-Hauptfenster geteilt, sonst gäbe es fremden Zugriff und Kollisionen.
- Mit einer View für alle Spaces teilen sich die Spaces den Speicher. Das ist so gewollt, die Trennung erfolgt über Agent und Projekt.

### 9.4 Rowboat-Updates
- Renderer-Build und Kern kommen aus demselben Fork-Stand. Sie werden gemeinsam aktualisiert, sonst passen die Kanäle nicht. Der Versionsabgleich warnt.
- Neue Kanäle fängt der Abdeckungstest ab, er schlägt beim Update fehl.
- Der Adapter liegt in voice, **außerhalb** des vendored Codes. Im Fork kommen nur das Manifest und der kleine Branding-Haken dazu, das hält Konflikte beim Upstream-Abgleich klein.
- Letzter Upstream-Abgleich war am 24.10., danach gab es mehrere Fork-Syncs. Die Abgleichs-Notiz in `scripts/sync_desktop.py` bekommt einen Hinweis auf das Manifest.

### 9.5 Weitere Risiken
- **Fremdcode im VibeMind-Prozess:** Der Renderer läuft dauerhaft in VibeMind. Darum gelten Sandbox, `contextIsolation`, kein Node, Navigationssperre (nur `app://`) und neue Fenster nur über `open-url`.
- **Dateipfade im Fern-Modus:** Pfade auf dem PC bedeuten dem Kern nichts. Abhilfe sind Hochladen und Herunterladen statt Pfaden (siehe 3.3). Einzelne Knöpfe werden ausgegraut.
- **Netz zum Mini-PC:** Chat-Streaming über WS braucht Wiederverbindung. Fällt der Kern aus, gibt es eine klare Anzeige statt einer weißen Fläche.
- **Speicher:** Die BrowserView verbraucht etwa so viel wie heute die Embed-Ansicht. Der zweite Electron-Prozess entfällt, unterm Strich wird es weniger.

## 10. Offene Fragen an den Betreiber

1. **Trennung je Space:**
   - Reicht die weiche Trennung über Agent, Projekt und Wissensordner im einen Kern? Suche und Graph sehen dann alles.
   - Oder braucht ein Space harte Trennung? Das hieße einen eigenen Kern und widerspricht der Spezifikation.
2. **Branding:** Ist ein kleiner Haken im Fork in Ordnung (`window.branding` an wenigen Stellen)? Oder soll der Name nur im VibeMind-Rahmen stehen?
3. **Dürfen diese Teile wegfallen?** Quick-Ask, Sprechtaste, eingebauter Browser-Bereich, Video-Fenster, Meeting-Erkennung und das Tray-Symbol von Rowboat. Wird davon etwas als VibeMind-Funktion gebraucht?
4. **Lokal-Modus:** Brauchen wir ihn, etwa für einen Einzelplatz ohne Mini-PC? Oder reicht nur Fern?
5. **Welche Spaces** bekommen zuerst einen Rowboat-Agenten? Der Vorschlag ist `rowboat`, `ideas` und `research`.
6. **Zeitpunkt für Stufe 5:** Wie lange soll der Embed-Weg als Rückweg bleiben? Der Vorschlag ist zwei Wochen stabiler Betrieb.
7. **Produktname:** Soll „Rowboat“ in der Oberfläche ganz verschwinden? Der Lizenzhinweis bleibt in jedem Fall unter „Über“.

## 11. Entscheidungen 04.12.

Der Betreiber hat den Plan freigegeben und bauen lassen. Für die Fragen aus Abschnitt 10 gelten die Empfehlungen:

1. **Trennung je Space:** Die weiche Trennung über Agent, Projekt und Wissensordner im einen Kern reicht.
   - **Bedingung:** Sensible Daten kommen nicht in die Rowboat-Wissensbasis, denn sie liegt unverschlüsselt.
   - Folge für den Bau: Was über Abgleich oder Spiegel in den Kern geschrieben wird, bleibt auf Inhalte beschränkt, die dafür freigegeben sind.
2. **Branding:** Ein kleiner Haken im Fork (`window.branding` an wenigen Stellen) ist in Ordnung.
3. **Fällt weg:** Quick-Ask, Sprechtaste, eingebauter Browser-Bereich, Video-Fenster, Meeting-Erkennung und das Tray von Rowboat.
   - Ihre Kanäle werden ausdrücklich abgelehnt oder bekommen einen festen Stummel. Keiner fällt still weg (siehe 3.3 C und D).
4. **Zuerst nur der Fern-Modus.** Der Lokal-Modus mit eigenem Kind-Kern kommt später als eigener Schritt.
   - Folge: Die Teile aus Abschnitt 3, die nur „lokal“ betreffen, werden jetzt nicht gebaut. Im Fern-Modus öffnen `shell:openPath` und `previewFile` über einen Download; `showItemInFolder` ist ausgegraut.
5. **Zuerst die Spaces** `rowboat`, `ideas` und `research`.
6. **Embed-Weg:** Er bleibt nach stabilem Betrieb zwei Wochen als Rückweg. Entfernt wird er (P9 bzw. Stufe 5) nur mit einem neuen Ja.
7. **Produktname:** „Rowboat“ verschwindet aus der Oberfläche. Der Lizenzhinweis bleibt unter „Über“.

**Rahmen für den Bau:**
- Die Reihenfolge ist Stufe 0, dann P1 bis P8 nacheinander, alles hinter `VIBEMIND_ROWBOAT_MODUS` mit Voreinstellung `embed`. P9 kommt erst mit neuem Ja.
- Es gibt eigene Zweige und testgetriebene Entwicklung. Testdateien laufen einzeln, vorher wird der Speicher geprüft.
- Nicht pushen und nicht mergen. Ein Push in den Fork braucht ein eigenes Ja.
- Keine Neustarts von App, OpenFang, Gehirn oder Rowboat-Kern ohne Rückfrage, nichts am Mini-PC und keine Abo-Aufrufe.
- Builds laufen mit wenigen Jobs.
- **Stufe 0:** Dafür ist kein neuer Code nötig, der Code ist gebaut. Offen ist nur das Ausrollen, das ein eigenes Ja braucht und Kanten-Migration und Umzug voraussetzt. Das liegt bei der Koordination.

## 12. Befunde aus P1 (Klärung im Code, 04.12.)

Diese Befunde ändern den Plan an folgenden Stellen:

1. **Eingeschränkter Schlüssel reicht nicht (ändert 3.2).**
   - Ein `scoped`-Schlüssel darf nur `POST /rpc/<eigener Kanal>` aufrufen. WS `/events` und `/workspace/*` sind für ihn gesperrt.
   - Freigaben zählen dann als `delegated` und nicht als `human`.
   - `oauth:deliverLoopbackCallback` ist für ihn gesperrt.
   - Für die Oberfläche braucht VibeMind deshalb den Owner-Schlüssel. Er bleibt nur im Hauptprozess.
2. **Den Agenten wählt der Renderer nicht selbst (ändert 5.3).**
   - `agentId` ist im Renderer fest `copilot`.
   - Ein Verweis über `app:consumePendingDeepLink` oder die Push-Nachricht `app:openUrl` kann Chat, Datei, Wissensansicht, Projekt usw. öffnen, aber keinen Agenten.
   - Darum liefert der Fork-Haken neben dem Namen auch den Agenten: `window.vibemind = {produkt, space:{id,name}, agentId, begruessung}`.
   - Ohne den Haken bleibt alles wie im Original.
   - Ein Space-Wechsel ohne Neuladen läuft über `app:openUrl`.
3. **Anhänge im Fern-Modus (ändert 3.3 B).**
   - Der Kern bekommt nur Pfade.
   - VibeMind lädt lokale Anhänge vor `sessions:sendMessage` bzw. `sessions:sendOrQueueMessage` mit `workspace:writeFile` hoch (`encoding:'base64'`, `mkdirp`). Ziel ist `uploads/<kennung>/<name>`.
   - Danach schreibt VibeMind den Pfad um.
   - `shell:readFileBase64` auf Kern-Pfade wird zu `workspace:readFile` plus `workspace:stat`.
4. **`models:listImageModels`:** Das ist reine Kernlogik. Der Kanal kommt im Fork als Zeile in `RPC_CHANNELS` dazu, mit einem Handler nach dem Muster von `models:list`.
5. **Verbindungsbausteine (ändert 3.1).**
   - `packages/client` ist ESM und braucht ein globales `WebSocket`.
   - voice ist CommonJS mit Electron 33.
   - Deshalb baut VibeMind `rpc` und `events` als CommonJS mit dem vorhandenen Paket `ws` nach. Das Token geht im Kopf `authorization` mit, nicht in der URL.
   - WS-Ablauf:
     - Innerhalb von 5 s sendet VibeMind `hello` mit `capabilities`; der Server antwortet mit `welcome`.
     - Ereignisse kommen als `{seq,type:'event',channel,payload}`.
     - Deltas abonniert VibeMind mit `{type:'subscribe',topic:'turn-deltas',turnId}`.
6. **Rückrufe (ändert 3.3 A).**
   - Sie laufen über dieselbe WS-Verbindung: `capability-request` → `capability-response`, gesendet an den zuletzt verbundenen fähigen Client.
   - Die Loopback-Rückkehr leitet VibeMind per `POST /rpc/oauth:deliverLoopbackCallback` weiter.
7. **„Über“ und Lizenz.**
   - Der Über-Dialog öffnet sich nur über die Push-Nachricht `menu:command {command:'open-about'}`. VibeMind sendet sie aus seinem eigenen Menü.
   - Dort bleibt der Hinweis „Rowboat Labs · Apache 2.0“ stehen.
8. **Renderer-Build.**
   - `vite build` schreibt nach `apps/renderer/dist` mit `base: './'`.
   - VibeMind bekommt den Pfad zum Build über eine Einstellung. Im Repo liegt kein Build.
   - Fehlt der Build, bleibt der Embed-Modus aktiv und VibeMind gibt einen Hinweis aus. *Überholt durch die Entscheidung vom 04.12., siehe unten.*
   - **Entscheidung 04.12. (Variante a):** Ist `VIBEMIND_ROWBOAT_MODUS=direkt` gesetzt und fehlen Fern-Datei oder Renderer-Build, bleibt VibeMind im Direkt-Modus. Es protokolliert den Grund und zeigt in der Rowboat-Ansicht einen Hinweis. Ein stiller Wechsel auf `embed` findet nicht statt.
     - Grund: Ab Stufe 3 läuft die Embed-App nicht mehr. Ein stiller Wechsel könnte einen zweiten Wissensstand neben dem Kern erzeugen.
     - Umgesetzt ist das in `rowboat-modus.js` (voice, P6).
9. **P8 (Vault-Map) entfällt.**
   - Die Embed-App startet den Job nicht; das macht `start_desktop.py`, und im Fern-Modus lässt es ihn aus.
   - Auf dem Mini-PC läuft die Karte schon über einen Timer.
10. **Fork-Stand.**
    - Die vendorte Kopie steht auf Fork-Commit `1e6af727`. Der Commit liegt nur auf einem lokalen, nicht gepushten Fork-Zweig.
    - Die Fork-Änderungen aus P2 entstehen auf einem eigenen Zweig von genau diesem Commit und werden in einen vibemind-os-Zweig übertragen.
    - Der Fork-Push braucht ein eigenes Ja.
