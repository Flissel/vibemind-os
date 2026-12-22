# Rowboat-Server ohne Oberflaeche (offload-vm)

Rowboats Kern (`rowboat-server.cjs`, upstream `apps/server`, `npm run build:headless`) laeuft auf dem
Mini-PC in einem Container. Erreichbar im Tailnet unter `http://100.67.177.45:3220`.

Die Umstellung vom PC auf den Mini-PC (Reihenfolge, Abnahme, Rueckweg) steht in
[`UMSTELLUNG.md`](UMSTELLUNG.md); diese Datei ist dafuer die verbindliche Schrittliste.

## Bauen und uebertragen (am PC)

```powershell
pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurBauen   # nur bauen
pwsh -File spaces/rowboat/deploy/headless/bauen.ps1             # bauen + nach offload-vm kopieren
```

Quelle ist die gepinnte Kopie im Betriebs-Checkout (`-Quelle`, Vorgabe
`C:/Users/User/ClaudeWork/vibemind-betrieb/spaces/rowboat/rowboat/apps/x`). Diese Kopie nie von Hand
aendern, Aenderungen nur ueber den Fork und `spaces/rowboat/scripts/sync_desktop.py`.
Das Skript kopiert `dist-headless/` nach `~/rowboat-headless/app/` und `Dockerfile`, `.dockerignore`,
`compose.yml`, `start.sh`, `rowboat-firewall.nft` nach `~/rowboat-headless/`. Es legt
`~/rowboat-data` (0700) an, falls er fehlt, und loescht nichts auf der VM.
Dazu die drei Disk-Skills `skills/wissen-suchen/`, `skills/zentrale-werkzeuge/` und `skills/kurzvideo-konzept/`,
von jedem nur `SKILL.md`, nach `~/rowboat-data/skills/<name>/`; andere Skills dort bleiben unberuehrt. Die
Muster-Bauanleitungen in `skills/kurzvideo-konzept/Bauanleitungen/` kopiert das Skript nicht: Der Betreiber legt sie
selbst als Notiz unter `knowledge/Bauanleitungen/` ab (`docs/operations/2026-12-22-kurzvideo-stufe-1-ausrollen.md`).

## Firewall (vor dem ersten Start)

Der Server lauscht wegen `lanEnabled` auf allen Schnittstellen. `rowboat-firewall.nft` laesst die
Ports 3220-3229 (3220 plus die Ausweichports des Servers) nur ueber `lo` und `tailscale0` zu. Es ist
eine eigene Tabelle `inet rowboat`, Dockers Regeln bleiben unberuehrt.

```sh
sudo nft -f ~/rowboat-headless/rowboat-firewall.nft    # sofort aktiv
sudo nft list table inet rowboat                       # pruefen
```

**Pflicht: dauerhaft ueber Neustarts** ueber die eigene Einheit `rowboat-firewall.service`
(laedt nur die Tabelle `inet rowboat`, vor Docker). NICHT `nftables.service` einschalten: Debians
`/etc/nftables.conf` beginnt mit `flush ruleset` und raeumt Dockers Regeln ab.

```sh
sudo install -d -m 755 /etc/nftables.d
sudo install -m 644 ~/rowboat-headless/rowboat-firewall.nft /etc/nftables.d/rowboat-firewall.nft
sudo install -m 644 ~/rowboat-headless/rowboat-firewall.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now rowboat-firewall
sudo nft list table inet rowboat          # Tabelle da, Regeln einfach (Neuladen ersetzt sie)
```

Eingerichtet auf offload-vm am 25.10.2026 (Neuladen geprueft, Docker-Tabellen unberuehrt).

Probe:

- von einem anderen Rechner im LAN: `curl --max-time 5 http://<LAN-IP>:3220/health` muss in den
  Timeout laufen;
- aus dem Tailnet: `curl -s http://100.67.177.45:3220/health` liefert 200.

## Starten, stoppen, Logs (auf der VM, nur mit Betreiber-OK)

`~/rowboat-data` muss vorher existieren (Besitzer debian, 0700); compose legt ihn bewusst nicht an
(`create_host_path: false`), sonst gehoerte er root und der Server (uid 1000) koennte nicht schreiben.

```sh
cd ~/rowboat-headless
docker compose up -d --build     # starten (baut node-pty im Image; rowboat-auftraege nur mit --profile auftraege)
docker compose stop              # stoppen
docker compose logs -f --tail 200
curl -s http://100.67.177.45:3220/health
```

Steht der Container auf `unhealthy`: `docker compose logs` nach "port 3220 is taken" durchsuchen. Dann
ist 3220 belegt und der Server auf 3221 ff. ausgewichen; der Healthcheck prueft nur 3220.

## Claude-Shim `rowboat-shim` (127.0.0.1:8121)

Rowboats Modell-Anbieter "openai-compatible" zeigt auf `http://127.0.0.1:8121/v1`. Der Dienst ist der
Shim vom PC (`claude_code_openai_shim.py`, `SHIM_TOOL_CALLS=1`) in einem Container mit der Claude-CLI
(gleiche Version wie am PC, im `shim/Dockerfile` gepinnt). Ein Modell laeuft dort nicht, die CLI ruft
das Abo auf. Er bindet nur Loopback, ist also weder im LAN noch im Tailnet erreichbar.

- Budget-Huelle `shim/rowboat_shim_huelle.py` (Muster `Vibemind_V1/scripts/brain_devops_shim.py`):
  vor jedem CLI-Aufruf `claude_budget.pruefen("rowboat-server")`, danach `buchen`. Lehnt der Waechter
  ab oder geht er kaputt, kommt eine Fehlermeldung und kein Aufruf (fail-closed). Grenze: 150 Aufrufe
  am Tag (Klasse `auftrag`, also keine Pause, waehrend der Betreiber am PC arbeitet),
  `Vibemind_V1/config/agent_budget.yaml`.
- Das Konto der VM liegt in `~/rowboat-headless/budget/` (0700, legt `bauen.ps1` an) und ist
  **getrennt** vom Konto am PC. Not-Aus: `touch ~/rowboat-headless/budget/STOP`.
- Shim, Werkzeugmodul, `claude_budget.py` und `agent_budget.yaml` liegen nicht im Repo. `bauen.ps1`
  kopiert sie bei jedem Uebertragen frisch nach `~/rowboat-headless/shim/`. Wer die Grenze aendert,
  uebertraegt neu und baut neu (`docker compose up -d --build rowboat-shim`).
- Anmeldung: `~/rowboat-headless/claude-token` mit genau einer Zeile `CLAUDE_CODE_OAUTH_TOKEN=...`,
  Modus 0600, per `env_file`. Erzeugt am PC mit `claude setup-token`, uebergeben ohne Anzeige:
  `ssh offload-vm 'umask 077; cat > ~/rowboat-headless/claude-token' < <datei>`. Fehlt die Datei,
  verweigert compose den Start.

Probe (auf der VM, nach Betreiber-OK):

```sh
cd ~/rowboat-headless && docker compose up -d --build rowboat-shim
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8121/v1/models   # 200, bucht nichts
tail -n 2 ~/rowboat-headless/budget/$(date +%F).jsonl                       # nach einem Testaufruf: pruefung + buchung
```

## Wo die Daten liegen

- Arbeitsordner: `/home/debian/rowboat-data` (Besitzer debian, Modus 0700), im Container `/data`.
- Darin: `server-key` (Zugangsschluessel fuer App und Skripte, 0600), `cipher-key`, `config/`,
  `knowledge/`, `storage/`. Beide Schluessel nie kopieren, nie in Logs oder Commits.
- Beim ersten Start legt `start.sh` `config/server.json` mit `lanEnabled: true` an, sonst bindet der
  Server nur 127.0.0.1. Eine vorhandene Datei bleibt unveraendert.

## Warum `network_mode: host`

Der Server lehnt jede Anfrage mit fremdem `Host`-Header ab (403 "unrecognized Host header"). Erlaubt
sind nur `localhost`, der eigene Rechnername und die IPs der eigenen Netzschnittstellen. In einem
Docker-Bridge-Netz kennt der Container die Tailscale-IP nicht, deshalb Host-Netz und kein `ports:`.
Aus demselben Grund geht `tailscale serve` mit `*.ts.net`-Namen nicht; die App verbindet sich direkt
per `http://100.67.177.45:3220`. Mit `lanEnabled` lauscht der Server auf allen Schnittstellen der VM;
ohne gueltigen `server-key` antwortet er nur auf `/health`.

## Bedeutungssuche `rowboat-wissen` (127.0.0.1:3240)

Dienst im selben Compose: MCP-Server (Streamable HTTP, `http://127.0.0.1:3240/mcp/`) mit den Werkzeugen
`wissen_suchen(frage, anzahl=8)` und `wissen_stand()`, dazu `GET /gesund`. Bindet nur Loopback, Host-Netz,
kein `ports:`, also keine Firewall-Regel noetig. Quelle: `spaces/rowboat/wissen_suche/`.

- Ein Indexer-Faden gleicht alle 10 min `knowledge/` (nur lesend als `/wissen` eingehaengt) mit dem Index
  `~/rowboat-headless/wissen-index/wissen.sqlite` ab und schickt geaenderte Notizen an Ollama am PC
  (`OLLAMA_URL`, Vorgabe `http://100.84.127.84:11435` = `tailscale serve` am PC, Modell
  `qwen3-embedding:0.6b`, `num_ctx` 2048). Auf der VM laeuft kein Modell.
- Ist der PC aus (Aufbau > 3 s, Gesamtzeit > 15 s, 5xx/404, Verbindung zurueckgesetzt), bleiben Notizen
  `offen` und die Suche antwortet per Stichwort mit festem Hinweis. Noch nicht eingebettete Notizen werden
  auch bei Bedeutungssuche per Stichwort ergaenzt.
- Fehlt mehr als die Haelfte der indexierten Notizen (leerer oder fehlender Mount), loescht der Indexer
  nichts und schreibt eine Warnung ins Log.
- Wechseln `EMBED_MODELL` oder `EMBED_DIM`, baut sich der Index von selbst neu auf.

`bauen.ps1` kopiert `wissen/` (Dockerfile, requirements.txt) und das Paket nach `~/rowboat-headless/wissen/`
und legt `wissen-index/` (0700) an. Start und Probe (auf der VM, nur mit Betreiber-OK):

```sh
cd ~/rowboat-headless && docker compose up -d --build rowboat-wissen   # Rowboat-Server bleibt unberuehrt
curl -s http://127.0.0.1:3240/gesund                                   # {"ok":true}
docker compose logs -f rowboat-wissen                                  # Runden: eingebettet / offen / PC erreichbar
```

### Diagnose im Container

Am 2026-10-26 lief eine Ad-hoc-Probe (`docker exec -i rowboat-headless-rowboat-wissen-1 python -`, Skript
ueber stdin) 16 Tage lang mit 100 % CPU weiter. Sie suchte die Index-Datei rekursiv ab `/` und lief dabei
endlos durch die Symlink-Zyklen in `/sys` (`node0 -> memoryN -> node0`). Ihr Aufrufer war laengst
abgebrochen. Seitdem gilt fuer jede Probe in diesem und jedem anderen Container:

- **Nie rekursiv ab `/` suchen.** `glob("**", recursive=True)`, `os.walk(..., followlinks=True)` und
  `find -L` folgen den Zyklen in `/sys` endlos. Pfade stehen in der Konfiguration. Die Index-DB liegt
  unter `WISSEN_INDEX` (`/index/wissen.sqlite`), die Notizen unter `WISSEN_ORDNER` (`/wissen`).
- **`timeout` gehoert in den Container.** Ein `timeout` um den `docker`-Client oder ein abgebrochener
  Tool-Aufruf beendet nur den Client. Der per `docker exec` gestartete Prozess laeuft verwaist weiter.
- **Nach jeder abgebrochenen Probe mit `docker top` nach Resten schauen.** Das Image hat kein `procps`,
  deshalb geht `kill` nur ueber die Shell.

```sh
C=rowboat-headless-rowboat-wissen-1
docker exec -i $C timeout 30 python - <<'PY'
import os, sqlite3
db = sqlite3.connect(f"file:{os.environ['WISSEN_INDEX']}?mode=ro", uri=True)
print(db.execute("select count(*) from sqlite_master").fetchone())
PY
docker top $C                                     # nur der Dienst, kein `python -`
docker exec $C sh -c 'kill <pid>'                 # Rest beenden (PID aus Sicht des Containers)
```

`cpus: "1.0"` in `compose.yml` begrenzt einen solchen Ausreisser zusaetzlich auf einen Kern.

## HTML-Konzepte (Konzept-Flaeche)

Seit Fork `40ba520b` (14.11.2026) schreibt der Rowboat-Agent klickbare Ein-Datei-Seiten nach
`knowledge/Konzepte/*.html` (hoechstens 1 MB). Die App zeigt sie neben dem Chat, sie sind Knoten im
Wissensgraphen, durchsuchbar (`rowboat-wissen` liest den sichtbaren Text) und werden wie Notizen gespiegelt.
Entwurf: `Vibemind_V1/docs/superpowers/specs/2026-11-13-konzept-flaeche-rowboat-design.md`.

- **Geltungsbereich:** alle Schutzregeln gelten nur fuer HTML unter `knowledge/`. HTML an anderen Orten des
  Arbeitsordners (z. B. Berichte von Hintergrundaufgaben) hat sie nicht.
- **Kein Netz:** der Server liefert Wissens-HTML mit einer Kein-Netz-Regel aus (`default-src 'none'`, nur
  Inline-Skript/-Stil, Bilder/Schrift/Medien nur als `data:`/`blob:`, `sandbox allow-scripts`). In der App
  laeuft die Seite in einem abgeschotteten Gast (eigene Sitzung `konzept`, toter Proxy, WebRTC nur ueber den
  Proxy, keine Dateien, keine Fenster, keine Navigation). Kann der tote Proxy beim Start nicht bestaetigt
  werden, zeigt die App statt der Seite "Konzepte lassen sich hier nicht anzeigen.".
- **Links und Notizen** aus einer Seite oeffnen sich nie von selbst: die Seite bittet, die App fragt in der
  Kopfzeile der Flaeche nach ("Link oeffnen? (Adresse unten)").
- **Bekannter Rest, vom Betreiber am 14.11.2026 angenommen:** `<link rel="dns-prefetch">` in einer Seite
  loest eine Namensaufloesung beim Betriebssystem aus. Darueber koennte eine Seite Daten in Rechnernamen
  nach aussen tragen (braucht einen Namensserver des Angreifers). Keine erprobte Einstellung von
  Electron 39 stellt das ab.
- **Eingebettet in VibeMind (Voice-App):** dort werden Konzepte nicht ausgefuehrt, es erscheint nur der
  Hinweis. Ansehen geht in Rowboats eigenem Fenster.
- **Versucht etwas, den Gast umzulenken,** wird er beendet: "Dieses Konzept wurde angehalten." mit
  "Neu laden".
- **Rueckweg:** Pin in `spaces/rowboat/rowboat/UPSTREAM.md` auf Fork `2981a0a7` zuruecksetzen
  (`sync_desktop.py`), PC-App und Server neu bauen. Auf der VM liegt der vorige Server-Stand als
  `~/rowboat-headless/app.vor-konzept-20261114`. Vorhandene Dateien unter `knowledge/Konzepte/` bleiben
  liegen; die alte App zeigt sie als gewoehnliche Dateien.

## Werkzeuge `rowboat-werkzeuge` (127.0.0.1:8150)

MCP-Server `vibemind-werkzeuge` (Streamable HTTP, `http://127.0.0.1:8150/mcp`, ohne Schraegstrich:
mcp 1.27 leitet `/mcp/` per 307 um) mit zwoelf nur lesenden Werkzeugen: `github_repos`, `github_issues`,
`github_prs`, `github_commits`, `github_ci`, `github_datei`, `github_ueberblick`, `gitea_repos`,
`gitea_issues`, `gitea_commits`, `gitea_datei`, `pc_suchen`; dazu `GET /health`.
Als dreizehntes Werkzeug kommt `pc_browser` dazu (Seiten im Chrome am PC öffnen und lesen). Der Betreiber
bestätigt am PC; er kann die genannten Seiten für 15 Minuten erlauben, dann laufen Aufrufe an diese Seiten in der
Zeit ohne neue Rückfrage. Es steht in `WERKZEUGE_NUR_CHAT`, nicht in der Liste der zwoelf, und in keiner
Kanal-Freigabe: nur der Chat ruft es auf.
Quelle: `werkzeuge/`, Skill: `skills/zentrale-werkzeuge/`, Eintrag fuer `config/mcp.json`: `mcp-eintrag.json`.

**Der Endpunkt verlangt den Dienstschlüssel (`Authorization: Bearer …`), außer `GET /health`. Ohne Schlüssel nimmt
der Dienst keine Aufrufe an (503).** Der Schlüssel steht in `werkzeuge.env` (Zeile `WERKZEUGE_ZUGANG`) und in
Rowboats `config/mcp.json` (Eintrag `vibemind-werkzeuge`, Kopfzeile `Authorization`); eingerichtet wird er mit
`werkzeuge-dienstschluessel.sh` (s. u. „Dienstschlüssel einrichten“). Ein falscher oder fehlender Schlüssel gibt 401.
`GET /health` antwortet immer 200 und nennt `"zugang": "gesetzt"` oder `"zugang": "fehlt"`. Der Endpunkt bindet
weiter nur Loopback (Host-Netz, kein `ports:`) und liest nur; wer den Schlüssel hat, kann ihn benutzen, aber weder
schreiben noch die Tokens sehen. Bei `pc_browser` kann ein solcher Aufrufer außerdem Seiten im Chrome am PC
anfragen; geöffnet wird nur, was der Betreiber am PC bestätigt oder für 15 Minuten erlaubt hat, und Klicken und
Tippen ist aus: für `pc_browser` bleibt die Bestätigung am PC die Sperre. Eine 15-Minuten-Freigabe gilt für jeden
Aufrufer, der den Schlüssel hat, nicht nur für den Chat, der sie ausgelöst hat.
Der Schlüssel schützt nur gegen Aufrufer, die ihn nicht kennen. Rowboat darf ihn dem Agenten nicht zeigen; was dafür
im Rowboat-Kern nötig ist, steht in der Befund-Notiz `docs/superpowers/specs/2026-12-22-werkzeug-dienst-umweg-befund.md`.

- Geheimnisse nur in `werkzeuge.env` (0600, `env_file` mit `required: false`), Kopie aus dem Tresor am PC
  per `rowboat-zugang speichern|abgleichen <gruppe>` / `rowboat-zugang pc-schluessel` (ssh-stdin in
  `werkzeuge-zugang-eintragen.sh`; behaelt nur die juengste Sicherung `werkzeuge.env.vor-*`).
- GitHub-Token je Besitzer: fein granuliert (`github_pat_…`), 90 Tage, alle Repos des Kontos, nur
  **Read**: Metadata, Contents, Issues, Pull requests, Actions (fuer `github_ci`), Commit statuses.
  Kein Write-Recht – auch nicht Issues oder Actions; Schreiben gehoert nicht in diesen Dienst.
- Gitea (`GITEA_URL`, Vorgabe `http://127.0.0.1:3002`, Container `debian-coding-gitea-1`, spaeter
  Sicherungsziel): ein Token `GITEA_LESEN` des Kontos `vibemind` mit nur `read:repository,read:issue,
  read:user,read:organization`, erzeugt per `rowboat-zugang gitea-token` am PC (Wert nur Tresor -> VM).
  Startprobe: sechs POSTs mit leerem Koerper (`/user/repos`, `/repos/migrate`, `/orgs`, `/admin/users`,
  Repo-`issues`/`labels`); gemessen an Gitea 1.23 am 26.10.: Lese-Token 403 ueberall, Schreib-Token 422.
  Log: `Zugang Gitea: <zustand>`.
- Beim Start prueft der Dienst jeden GitHub-Token an einem privaten Repo mit sechs Schreibproben
  (leerer Koerper, bei `git/refs` gueltig geformt mit Null-SHA, weil GitHub dort zuerst das Schema prueft); nur wenn alle 403 liefern, ist der Besitzer freigegeben. `unklar` wird nach 30 min
  erneut geprueft, `darf_schreiben`/`abgelehnt` bleiben bis zum Neustart gesperrt.
  Log: `Zugang <Besitzer>: <zustand> (Token läuft ab JJJJ-MM-TT)`.
- Telegram/WhatsApp duerfen nur MCP-Werkzeuge aus einer Freigabeliste aufrufen (Fork:
  `DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS` in `packages/shared/src/channels.ts`). Seit 26.10. setzt die VM
  sie selbst: `~/rowboat-data/config/channels.json` -> `readOnlyMcpTools` (16 Eintraege, inkl.
  `github_ci` und `gitea_*`; wird je Nachricht gelesen, kein Neustart). Dieser Schluessel ERSETZT die
  Vorgabe des Forks - ein neues Werkzeug muss dort mit eingetragen werden. Die Fork-Vorgabe ist seit
  Fork `99943af5` gleich; `tests/test_zentrale_skill.py` meldet rot, wenn ein Werkzeug aus `server.py` darin
  fehlt.
- `pc_suchen` leitet an den PC weiter (`100.84.127.84:8149`): keine Verbindung = "PC ist aus",
  Verbindung ohne Antwort binnen 20 s = "PC antwortet nicht".
- `pc_browser` leitet an die Browser-Brücke am PC weiter: derselbe Rechner wie `PC_SUCHE_URL`, Port 8159
  (`PC_BROWSER_URL` setzt eine andere Adresse), Schlüssel `PC_BROWSER_KEY` in `werkzeuge.env`, Kopfzeile
  `X-PC-Browser-Key`. Keine Verbindung binnen 3 s = "PC ist aus", keine Antwort binnen 55 s = "PC antwortet
  nicht"; jede andere Meldung des PCs geht unverändert an den Agenten. Fristen: das Fenster am PC wartet 30 s auf
  die Bestätigung, ein Aufruf am PC dauert samt Bestätigung höchstens 50 s, die Weiterleitung wartet 55 s. Alle
  drei bleiben unter 60 s, denn Rowboat bricht einen Werkzeug-Aufruf nach 60 s ab; sonst bekäme der Agent den
  Abbruch, während der PC noch arbeitet.
  Anders als die zwoelf lesenden Werkzeuge kommt `pc_browser` nie in `readOnlyMcpTools`
  (`tests/test_zentrale_skill.py` prüft das).

Beim ersten Ausrollen mit Dienstschlüssel gilt die Reihenfolge aus „Dienstschlüssel einrichten“ (unten): den Dienst
erst nach dem Einrichte-Skript neu bauen.

```sh
cd ~/rowboat-headless && docker compose up -d --build rowboat-werkzeuge   # nur mit Betreiber-OK
curl -s http://127.0.0.1:8150/health                                       # {"status":"ok","zugang":"gesetzt"}
docker compose logs rowboat-werkzeuge | grep Zugang                        # Ergebnis der Schreibprobe
```

### Dienstschlüssel einrichten

Reihenfolge ohne Lücke (jeder Neustart und jedes Neu-Erzeugen nur mit Ja des Betreibers):

0. `bauen.ps1` überträgt nur die Dateien. Den Dienst `rowboat-werkzeuge` danach NICHT sofort neu bauen: Ohne
   Schlüssel lehnt der neue Dienst jeden Aufruf mit 503 ab.
1. Auf dem Rechner der Zentrale `bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh`. Das Skript erzeugt den
   Schlüssel dort (nicht am PC, nicht aus dem Tresor), trägt ihn in `werkzeuge.env` und unter `mcpServers` in
   `~/rowboat-data/config/mcp.json` ein, gibt ihn nie aus und startet nichts neu; ein zweiter Lauf ändert nichts.
   Der noch laufende alte Dienst stört sich an der Zeile und an der Kopfzeile nicht. Rowboat liest `mcp.json` bei
   jedem Aufruf neu und sendet die Kopfzeile ab dem nächsten Aufruf.
2. Das laufende Abbild für den Rückweg festhalten, dann den Dienst neu erzeugen:
   `docker tag rowboat-werkzeuge:local rowboat-werkzeuge:vor-dienstschluessel` und danach
   `docker compose up -d --build --no-deps rowboat-werkzeuge`. Der `docker tag`-Befehl gilt nur beim ersten Mal.
   Bei einem späteren Neubau den Tag nicht noch einmal setzen, sonst zeigt der Rückweg auf das schon neue Abbild.
3. Prüfen: `GET /health` nennt `"zugang": "gesetzt"`; ein Werkzeugaufruf aus dem Chat geht durch. Meldet er 401, den
   Rowboat-Server einmal neu starten (nur dann, und nur mit Ja des Betreibers).

```sh
curl -s http://127.0.0.1:8150/health                                          # "zugang":"gesetzt"
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8150/mcp   # 401 ohne Schlüssel
```

**Rückweg:** `docker tag rowboat-werkzeuge:vor-dienstschluessel rowboat-werkzeuge:local`, dann
`docker compose up -d --no-build --force-recreate --no-deps rowboat-werkzeuge`. Zeile und Kopfzeile bleiben stehen;
der alte Dienst stört sich nicht daran.

**Schlüssel wechseln:** `bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh --neu`, danach den Dienst neu erzeugen
(`docker compose up -d --force-recreate --no-deps rowboat-werkzeuge`). Dazwischen scheitern Aufrufe mit 401, und zwar
gleich nach dem Skript. Scheitert das Skript, nachdem `werkzeuge.env` schon ersetzt ist, sagt es das; dann einfach
noch einmal ohne `--neu` laufen lassen, es verwendet den Wert weiter.

Zwei Läufe des Skripts gleichzeitig und Änderungen an den MCP-Servern über Rowboats Oberfläche während eines Laufs
vermeiden (das Skript sperrt die Dateien nicht).

## Aufträge `rowboat-auftraege` (127.0.0.1:8156)

**Reihenfolge beim Ausrollen** (jeder Schritt erst, wenn der vorige geprüft ist; bis Schritt 4 bleibt das Feature
dunkel):

1. **SQL in Sales zuerst:** `db/freigabe-eingang.sql` und `db/video-uebergabe.sql` auf das Schema `sales` (nur dieses;
   die Annahme verweigert jedes andere). Beide sind additiv. Danach `\d sales.freigabe_schluessel` prüfen: der alte
   CHECK auf `herkunft` darf `rowboat` nicht mehr ausschließen.
2. **Sales-Code** (sales-claw-Zweig mergen, `update.sh`). Vorher in der Sales-Umgebung (nur Namen prüfen, nie die
   Datei öffnen): `UI_SESSION_SECRET` gesetzt (sonst 403 beim Bestätigen), `UI_BASIS_URL` = die Adresse, die Felix
   wirklich öffnet (sonst zeigt der Link auf `127.0.0.1:8791`), `MARKETING_MANDANT` gesetzt.
3. **Dieser Dienst** mit `--profile auftraege`: Schlüssel und `auftraege.env` anlegen (s. u.; dort
   `MARKETING_ANZEIGE_URL` = derselbe Wert wie in Sales, `SALES_UI_ANZEIGE_URL` = `UI_BASIS_URL` des Ladens),
   **Port 8156 muss frei sein**:
   `ss -ltn | grep ':8156 '` (keine Ausgabe = frei), nur `rowboat-auftraege` bauen (nicht parallel zu anderen
   Builds, vorher freien Speicher prüfen), `docker compose config` einmal auf der VM laufen lassen
   (`env_file` mit `required: false` und `create_host_path` brauchen ein neues Compose), dann Start und Probe.
4. **Zuletzt der Eintrag in `mcp.json`** (s. u.): erst damit existiert das Werkzeug für den Agenten.

**Stoppen / Rückgängig:** Dienst `docker compose --profile auftraege stop rowboat-auftraege` (und `rm -f`), Eintrag
`rowboat-auftraege` aus `~/rowboat-data/config/mcp.json` nehmen (Details unter „Rückweg" unten).
**Not-Aus auf der Sales-Seite:** den `rowboat`-Schlüssel ersetzen oder abschalten, siehe sales-claw
`docs/03_RUNBOOK.md`, Abschnitt „Not-Aus für Rowboat-Übergaben" (danach antwortet Sales mit 401, der Dienst meldet
„Schlüssel nicht angenommen"; offene Übergaben verfallen nach 24 h oder lassen sich mit „Nein" verwerfen).

MCP-Server `rowboat-auftraege` (Streamable HTTP, `http://127.0.0.1:8156/mcp`, dazu `GET /health`) mit genau einem
Werkzeug, `video_auftrag_aus_konzept(pfad, marke=None)`: Er liest ein Videokonzept `knowledge/Konzepte/**/*.html`
(höchstens 1 MB, nie unter `knowledge/Kanal/`) selbst aus dem nur lesend eingehängten Wissensordner, prüft den
Datenblock wie die App (`auftraege/konzept_lesen.py`, Nachbau von `readKonzept`/`checkVideoKonzept`, gemessen an
den 236 Fällen in `tests/konzept_vektoren.json`) und legt in Sales eine **vorbereitete Übergabe** an
(`POST /api/auftraege/video`, `SALES_UI_URL`, Vorgabe `http://127.0.0.1:8791`). Quelle: `auftraege/`, Konzept-Fläche
Teil B (`Vibemind_V1/docs/superpowers/plans/2026-11-14-konzept-flaeche-teil-b.md`, Aufgaben 5 und 10).

- **Auftrag sofort, ohne Klick** (Werkbank-Spec 2026-12-10, 5.1): Sales legt den Auftrag gleich an und antwortet
  `{"status": "angelegt", "auftrag": "<8 hex>", "link"?: "<URL>"}`; `link` ist die Werkbank-Seite des Auftrags in
  Marketing (`MARKETING_ANZEIGE_URL` in Sales). Der Agent sagt „Auftrag angelegt. Die Werkbank baut ein erstes Video.
  Ansehen und verbessern in Marketing." und nennt den Link, falls einer da ist. Läuft aus demselben Konzept schon ein
  Auftrag, antwortet Sales 409 mit `fehler` und `link` dorthin; beides geht durch. An der Tagesgrenze (429) bleibt die
  Übergabe in Sales vorgemerkt und wird von selbst zum Auftrag, sobald die Grenze es zulässt; der Agent sagt dann
  „Heute ist das Tageslimit erreicht. Das Konzept bleibt vorgemerkt und wird morgen automatisch zum Auftrag."
  Übergangsweise versteht der Dienst auch die alte Antwort `{"status": "vorbereitet", "vorgang", "link"}` (Ja in
  Sales), damit die Reihenfolge beim Ausrollen egal ist.
- **Aktive Marke (Welle 1c):** `marke` setzt der Rowboat-Kern selbst aus der aktiven Marke der App (Kurzname
  `^[a-z][a-z0-9]{1,30}$`, z. B. `markeb`; ungültig -> „Die Marke ist ungültig. Es wurde nichts angelegt.", geprüft
  vor dem Lesen der Datei) und steht als `konzept.firma` im Auftrag, egal was das Konzept nennt; ohne `marke` bleibt
  der Rumpf wie bisher. Dazu steht sie als eigenes Feld `konzept.marke` im Rumpf: Nur für dieses Feld liest Sales
  seine Freigabeliste, nie für die `firma` aus der Konzeptdatei; ein Schlüssel `marke` in der Konzeptdatei geht nie
  an Sales. Bei `angelegt` reicht der Dienst `marke` aus der Antwort von Sales durch (z. B. `vibemind`; fehlt bei
  einem älteren Sales) und ergänzt `hinweis`, wenn das Konzept eine andere Marke nennt („Das Konzept nennt
  die Marke … Das Video geht an die aktive Marke markeb.").
- **Was zum Modell zurückgeht, ist geprüft:** nur `status`, `auftrag` bzw. `vorgang` (genau 8 Kleinbuchstaben-Hex),
  `marke` und `hinweis` (s. o.) und `link` (http(s), höchstens 300 Zeichen, nur druckbares ASCII, ohne Zugangsdaten; bei `angelegt` und 409 muss
  er, ist `MARKETING_ANZEIGE_URL` gesetzt, genau auf deren Ursprung zeigen, sonst fällt er weg; bei `vorbereitet`
  gilt dasselbe mit `SALES_UI_ANZEIGE_URL`, sonst ist die Antwort „unerwartet"). Sätze von Sales höchstens
  300 Zeichen, ohne Steuer- und Formatzeichen.
  Alles andere: „Die Annahme hat unerwartet geantwortet. Bitte in Marketing → Lange Videos nachsehen."
- **Pfadregel** (gleich der Sales-Grenze): genau `knowledge/Konzepte/…/<Name>.html`, höchstens 500 Zeichen, genauer 500 UTF-16-Einheiten (ein Emoji zählt 2), `/` als
  Trenner, keine leeren, `.`- oder `..`-Segmente, kein `\`, kein `:`, keine Steuerzeichen, kein einzelnes Surrogat,
  kein Segment mit Punkt oder Leerzeichen am Ende. Kein Segment ab `Konzepte` (auch `Konzepte` selbst) darf ein
  Symlink oder eine Junction sein; gelesen wird nur eine reguläre Datei, einmal geöffnet (`O_NOFOLLOW|O_NONBLOCK`)
  und am offenen Griff geprüft (dieselbe Datei wie beim Prüfen, Größe). Der Rumpf an Sales darf 64 KiB nicht
  überschreiten („Das Konzept ist zu groß für die Übergabe.", es geht nichts hinaus).
- **Mit Anmeldung:** außer `GET /health` braucht jede Anfrage `Authorization: Bearer <Dienstschlüssel>`, sonst 401.
  Der Agent erreicht den Dienst (der Schlüssel steht in Rowboats `config/mcp.json`). **Jeder Aufruf legt in Sales
  direkt einen echten Auftrag an**, ohne Klick von Felix. Was bleibt: Der Agent übergibt nur auf ausdrücklichen
  Wunsch (Fähigkeit `konzept`); solange ein Auftrag aus demselben Konzept läuft, kommt kein zweiter (Doppelschutz,
  409); je Laden gilt die Tagesgrenze (429). Den Dienstschlüssel darum wie jeden Schlüssel schützen: wer ihn hat,
  kann Aufträge anlegen.
- **Nie in einer Kanal-Freigabeliste:** `video_auftrag_aus_konzept` gehört weder in die Fork-Vorgabe
  `DEFAULT_CHANNEL_READ_ONLY_MCP_TOOLS` noch in `~/rowboat-data/config/channels.json` -> `readOnlyMcpTools`
  (aus Telegram/WhatsApp gibt es keine Übergabe). `tests/test_zentrale_skill.py` prüft die Vorgabe.
- **Kein Wiederholen:** Der Dienst sendet höchstens einmal. Keine Verbindung -> „Die Annahme ist gerade nicht
  erreichbar. Es wurde nichts vorbereitet."; jeder Fehler vor dem Senden sagt ebenfalls „Es wurde nichts vorbereitet."
  Das stimmt weiter: Sales hat dann nichts erhalten, es gibt weder Übergabe noch Auftrag. Nur wenn die Anfrage
  gesendet sein könnte (Antwort nicht vollständig binnen **einem** Budget von 20 s für Verbinden, Kopf und Körper
  zusammen, oder Abbruch) -> „Ob der Auftrag angelegt wurde, ist unklar – bitte in Marketing → Lange Videos nachsehen,
  bevor du es noch einmal versuchst." Sales kann den Auftrag dann schon angelegt haben. Eine binnen des Budgets
  vollständig empfangene Antwort wird nie verworfen. 400/409/413/429 und **503 mit `fehler`-Satz** geben den Satz von
  Sales weiter. 503 heißt Störung in Sales: vor dem Eintrag (Tabelle oder Recht fehlt, „Die Übergabe ist auf diesem
  Laden noch nicht eingerichtet.") ist nichts gespeichert; danach bleibt die Übergabe offen und Sales holt sie von
  selbst nach. Ohne lesbaren Satz sagt der Dienst „Sales ist gerade nicht bereit. Ist die Übergabe dort schon
  gespeichert, wird sie von selbst nachgeholt." Ein anderer 5xx ohne `fehler`-Satz heißt „unerwartet … nachsehen". 401
  sagt, dass Sales den Schlüssel nicht angenommen hat.
- **Unzulässige Zeichen:** ein U+0000 irgendwo im Konzepttext wird vor dem Senden abgelehnt („Das Konzept enthält
  ein unzulässiges Zeichen. Bitte die Datei prüfen."); Postgres kann es nicht speichern.
- **Protokoll** `~/rowboat-headless/auftraege-log/auftraege.log` (dreht bei 1 MB, drei Vorgänger): je Aufruf Zeit,
  Pfad und Ergebnis (`angelegt <auftrag>`, `vorbereitet <vorgang>` oder `fehler <art>`), zuletzt `marke=<kurzname>`
  bzw. `marke=-` (ohne oder ungültige Marke, die nie im Protokoll steht), etwa
  `pfad="knowledge/Konzepte/x.html" ergebnis=angelegt 1a2b3c4d marke=markeb`; nie ein Schlüssel, nie Konzeptinhalt,
  nie der Link, nie der Hinweis.
- **Container gehärtet:** nur lesbares Wurzeldateisystem (`read_only`, `/tmp` als tmpfs, schreibbar nur
  `auftraege-log/`), `cap_drop: [ALL]`, `no-new-privileges`, uid 1000, `pids_limit` 64.
- **Eigenes Compose-Profil `auftraege`:** `docker compose up -d` für den ganzen Stapel lässt den Dienst aus und
  scheitert so nicht an fehlenden Schlüsseldateien. Gestartet wird er nur mit `--profile auftraege` (s. u.).
- Port 8156 ist ein Port des Mini-PC (nur Loopback). Die Port-Liste `vibemind.config.json` im äußeren Repo führt
  die Ports des PC.

Dateien auf der VM unter `~/rowboat-headless/` (alle 0600, keine im Repo, keine im Image; `bauen.ps1` legt nur
`auftraege-log/` an, nie eine Schlüsseldatei):

| Datei | Inhalt | Woher |
|---|---|---|
| `auftraege-zugang` | Dienstschlüssel (Bearer am MCP-Endpunkt) | auf der VM erzeugt, s. u. |
| `sales-schluessel` | Schlüssel der Herkunft `rowboat` der Sales-Annahme | Sales: `python -m freigabe_schluessel anlegen rowboat` (sales-mcp) |
| `auftraege.env` | kein Geheimnis, drei Zeilen (s. u.) | Betreiber |

`auftraege.env` im Einzelnen:

- `AUFTRAEGE_LADEN_ANZEIGE=<Laden>`: Pflicht, steht in der Werkzeugbeschreibung.
- `MARKETING_ANZEIGE_URL=<Ursprung der Marketing-Oberfläche>`: optional, prüft die Links bei `angelegt` und beim
  Doppelschutz 409. Genau wie `MARKETING_UI_URL` der App (Schema, Host, Port) und gleich dem
  `MARKETING_ANZEIGE_URL` in Sales. Passt ein Link nicht, fällt er weg und der Agent nennt nur den Satz.
- `SALES_UI_ANZEIGE_URL=<Ursprung der Sales-Oberfläche>`: optional, nur für die alte Antwort `vorbereitet`
  (Übergang). **Muss dem `UI_BASIS_URL` des Ladens genau entsprechen** (Schema, Host, Port), sonst gilt jeder
  Erfolg als „unerwartet", obwohl die Übergabe existiert.

Es gibt genau diese zwei Schlüsseldateien, überall mit denselben Namen (compose, `bauen.ps1`, `mcp-eintrag.json`,
Tests): `auftraege-zugang` und `sales-schluessel`. Ein anderer Name aus älteren Plänen
(`auftraege-sales-schluessel`) gilt nicht. Den Sales-Schlüssel nie anzeigen, direkt in die Datei leiten:
`docker compose exec -T sales-ui python -m freigabe_schluessel anlegen rowboat | (umask 077; tee ~/rowboat-headless/sales-schluessel > /dev/null)`
(auf dem Mini-PC im Sales-Ordner; danach `ls -l`, nie `cat`).

Beide Schlüssel liest der Dienst beim Start: ein neuer Schlüssel braucht einen Neustart des Dienstes. Fehlt eine
Datei, legt compose den Container nicht an; ist sie leer oder fehlt `AUFTRAEGE_LADEN_ANZEIGE`, startet der Dienst
nicht und nennt nur den Variablennamen.

Schlüssel anlegen (gibt nichts aus; der Sales-Schlüssel wird verdeckt eingefügt, dann Enter). Läuft in jeder
POSIX-Shell (`sh`/`dash`, nicht nur `bash`): Die Eingabe wird mit `stty -echo` verdeckt, die Anzeige wird auch bei
Abbruch (Strg+C) wieder eingeschaltet. Jede Datei entsteht erst als `.neu` mit 0600 und ersetzt das Ziel nur,
wenn sie vollständig und nicht leer ist; ein Rest `.neu` aus einem abgebrochenen Lauf wird vorher gelöscht, damit
nie eine Datei mit alten Rechten weiterlebt. Kein Befehl gibt einen Schlüssel aus.

```sh
cd ~/rowboat-headless
rm -f auftraege-zugang.neu sales-schluessel.neu
( umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > auftraege-zugang.neu \
    && mv -f auftraege-zugang.neu auftraege-zugang )
( umask 077; trap 'stty echo' EXIT; trap 'exit 1' INT TERM; stty -echo; IFS= read -r k; stty echo; echo
  [ -n "$k" ] && printf '%s\n' "$k" > sales-schluessel.neu && mv -f sales-schluessel.neu sales-schluessel )
# MARKETING_ANZEIGE_URL: derselbe Wert wie in Sales (Ursprung der Marketing-Oberfläche, Schema, Host, Port)
( umask 077; printf 'AUFTRAEGE_LADEN_ANZEIGE=%s\nMARKETING_ANZEIGE_URL=%s\n' '<Laden>' \
    'http://<host>:<port>' > auftraege.env )
ls -l auftraege-zugang sales-schluessel auftraege.env       # alle -rw------- ; Inhalt nie anzeigen
```

Eintrag in Rowboats `config/mcp.json` (Vorlage `mcp-eintrag.json`, Platzhalter `<AUS-DATEI auftraege-zugang>`):
das Skript setzt den Wert aus der Datei ein, schreibt `mcp.json` mit 0600 und gibt den Schlüssel nie aus. Ein Rest
`.mcp.json.neu` wird erst gelöscht, dann neu mit `O_EXCL` und 0600 angelegt (nie eine alte Datei mit anderen Rechten).

```sh
python3 - <<'PY'
import json, os, pathlib
h = pathlib.Path.home()
eintrag = json.loads((h / "rowboat-headless/mcp-eintrag.json").read_text())["rowboat-auftraege"]
eintrag["headers"]["Authorization"] = "Bearer " + (h / "rowboat-headless/auftraege-zugang").read_text().strip()
ziel = h / "rowboat-data/config/mcp.json"
cfg = json.loads(ziel.read_text()) if ziel.exists() else {}
cfg.setdefault("mcpServers", {})["rowboat-auftraege"] = eintrag
neu = ziel.with_name(".mcp.json.neu")
neu.unlink(missing_ok=True)
with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    json.dump(cfg, f, indent=2)
os.replace(neu, ziel)
print("rowboat-auftraege in mcp.json eingetragen")
PY
```

Start und Probe (nur mit Betreiber-OK). Der Dienst liegt im Profil `auftraege`; ohne `--profile auftraege` startet
compose ihn nicht:

```sh
pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurAuftraege            # am PC: nur dieser Kontext
cd ~/rowboat-headless && docker compose --profile auftraege up -d --build rowboat-auftraege   # auf der VM
curl -s http://127.0.0.1:8156/health                                         # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8156/mcp   # 401 ohne Schlüssel
tail -n 5 ~/rowboat-headless/auftraege-log/auftraege.log                     # je Aufruf eine Zeile
```

**Rückweg:** `docker compose --profile auftraege stop rowboat-auftraege && docker compose --profile auftraege rm -f
rowboat-auftraege`, den Eintrag `rowboat-auftraege` aus `~/rowboat-data/config/mcp.json` nehmen und in Sales den
`rowboat`-Schlüssel sperren. Offene vorbereitete Übergaben verfallen in Sales nach 24 h (oder dort mit „Nein"
verwerfen). Bestehende Aufträge und Konzepte bleiben unberührt; `auftraege-zugang`, `sales-schluessel` und das
Protokoll bleiben liegen, bis der Betreiber sie löscht. Ein späteres `docker compose up -d` ohne Profil ist davon
nicht betroffen.
