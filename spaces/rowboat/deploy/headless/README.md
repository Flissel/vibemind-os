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
Dazu die sechs Disk-Skills `skills/wissen-suchen/`, `skills/zentrale-werkzeuge/`, `skills/kurzvideo-konzept/`,
`skills/strich-reel/`, `skills/song-reel/` und
`skills/vorbilder/`, von jedem nur `SKILL.md`, nach `~/rowboat-data/skills/<name>/`; andere Skills dort bleiben unberuehrt. Die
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
docker compose up -d --build     # starten (baut node-pty im Image; rowboat-auftraege und rowboat-vorbilder nur mit ihrem --profile)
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
  ab oder geht er kaputt, kommt eine Fehlermeldung und kein Aufruf (fail-closed). Die Tagesgrenze steht
  in der Budget-Konfiguration `Vibemind_V1/config/agent_budget.yaml` (Eintrag `rowboat-server`, Klasse
  `auftrag`, also keine Pause, waehrend der Betreiber am PC arbeitet); sie wird im Betrieb angepasst,
  deshalb steht hier keine Zahl.
- Das Konto der VM liegt in `~/rowboat-headless/budget/` (0700, legt `bauen.ps1` an) und ist
  **getrennt** vom Konto am PC. Not-Aus: `touch ~/rowboat-headless/budget/STOP`.
- Anhaenge: Der Shim selbst behaelt von einer Nachricht nur die Text-Teile. Die Huelle reicht darum Bilder
  (PNG, JPEG, GIF, WebP, je hoechstens 5 MB, hoechstens 20 je Anfrage) als Bild-Bloecke an die CLI; dafuer
  laeuft die CLI in diesem einen Fall mit `--input-format stream-json --output-format stream-json`. Reine
  Textaufrufe gehen unveraendert durch. Was sie nicht weiterreichen kann (PDF und andere Dateien, Ton, ein
  Bild als Netzadresse, eine andere Bildart), beantwortet sie mit einem Fehler statt mit einer Antwort ohne
  Anhang - vor dem Budget, also ungebucht. Die geteilte Shim-Datei bleibt dabei unveraendert.
- Probe ohne Abo-Aufruf, ob die CLI-Fassung im Container ein Bild annimmt (lokaler Platzhalter statt des
  Modells, die echte Anmeldung wird dem Kind entzogen):
  `docker compose cp shim/bildprobe.py rowboat-shim:/tmp/ && docker compose exec rowboat-shim python3 /tmp/bildprobe.py`
  (in `~/rowboat-headless`). Erwartet: `BILD KOMMT AN (CLI <Fassung>)`. Kommt
  `BILD KOMMT NICHT AN`, die Huelle nicht ausrollen und die CLI-Fassung im `shim/Dockerfile` anheben.
- Grenzen: Ein Bild in einem Werkzeugergebnis ueber etwa 15 kB wird vom Shim gekuerzt und endet als Fehler
  (nichts geht still verloren). Bilder in System-Nachrichten werden abgelehnt.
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

### Lokale Modelle und Werkzeug `erinnern` (eingeschaltet seit 27.12.2026)

Gebaut am 25.12.2026, auf dem Mini-PC eingeschaltet am 27.12.2026 (siehe "Gedaechtnis ausrollen").
Ohne die Einstellungen unten verhaelt sich der Dienst wie frueher (Vektoren vom PC, Werkzeuge
`wissen_suchen` und `wissen_stand`). Ein- und Ausschalten ist ein Ausrollen und braucht das Ja des
Betreibers.

**Wozu:** Der Dienst kann selbst einbetten und nachsortieren, damit die Suche auch laeuft, wenn der PC
aus ist, und er bekommt das Werkzeug `erinnern(frage, anzahl=3, bereich="")` fuer Agenten, die vor
einer Arbeit nachsehen wollen, was es schon gibt. `erinnern` liefert den Text der passenden Abschnitte
mit Quelle, mehrere Abschnitte je Notiz, und NUR aus freigegebenen Ordnern.

**Einstellungen (Env des Dienstes):**

| Name | Bedeutung |
|---|---|
| `EINBETTER_ART` | `ollama` (Vorgabe) oder `onnx` (der Dienst bettet selbst ein) |
| `ONNX_EMBED_MODELL`, `ONNX_EMBED_TOKENIZER` | Dateien des Einbett-Modells; bei `onnx` Pflicht |
| `EMBED_MODELL`, `EMBED_DIM` | bei `onnx`: ein eigener Name fuer das Modell und `384` |
| `SORTIER_MODELL`, `SORTIER_TOKENIZER` | Dateien des Nachsortierers; nur beide zusammen, sonst endet der Start |
| `SORTIER_KANDIDATEN` | wie viele Treffer nachsortiert werden (Vorgabe 20) |
| `MODELL_FAEDEN` | Rechenfaeden je Modell (Vorgabe 1, passend zu `cpus: "1.0"`) |
| `ERINNERN_ORDNER` | kommagetrennte Ordner unter `knowledge/`, z. B. `Doku/`. Leer = kein Werkzeug `erinnern` |

**Modell-Dateien** (nie im Image; als eigener Ordner nur lesend einhaengen, z. B.
`~/rowboat-headless/wissen-modelle` nach `/modelle`):

| Datei | Quelle | sha256 |
|---|---|---|
| `e5/model_qint8_avx512_vnni.onnx` (118 MB) | `intfloat/multilingual-e5-small`, Revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, `onnx/` | `dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88` |
| `e5/tokenizer.json` (17 MB) | dieselbe Revision | `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` |
| `sortierer/model.onnx` (161 MB) | `hindsight-ai/hs-rerank-1`, Revision `6bc7caf42bfcd5873ed76309cd0785cb1f550f51`, `onnx/` | `c866580692c6bf274b11ca622db4329f4cbfd6f08f96af964badc31d748ef243` |
| `sortierer/tokenizer.json` (34 MB) | dieselbe Revision | `609d8f4c067cd3950f88594c5a802616cea245823836ef5848ee4fc40aab5b6f` |

Beide Modelle stehen unter der MIT-Lizenz.

**Einschalten** geschieht ueber die Zusatzdatei `compose.gedaechtnis.yml` (Modell-Ordner, Env-Zeilen,
`mem_limit: 1536m`), siehe "Gedaechtnis ausrollen". `compose.yml` selbst bleibt fuer `rowboat-wissen`
unveraendert; ohne die Zusatzdatei laeuft der Dienst wie bisher.

**Gemessen am PC (25.12., ein Rechenfaden, 212 Notizen ohne Kundendaten, 50 Aufgaben):**

- Arbeitsspeicher mit beiden Modellen rund 0,7 GB (die Tokenizer allein rund 0,3 GB). Deshalb reicht
  `512m` nicht. Auf Linux ist es mehr, siehe die Messung auf dem Mini-PC unten.
- Einbetten: 703 Abschnitte in 68 s. Fuer den ganzen Bestand ist das auf dem Mini-PC eine Sache von
  Stunden; solange antwortet die Suche fuer noch offene Notizen per Stichwort.
- `erinnern` mit 5 Abschnitten: ohne Nachsortieren 25 von 50 Aufgaben, mit Nachsortieren 35 bis 36
  (20 bzw. 30 Kandidaten). Mit dem kleinen Einbett-Modell gehoert der Nachsortierer also dazu. Er
  kostet je Anfrage im Mittel 3 bis 4 s, im laengsten Fall 7 s.
- Eine Vorab-Messung mit eigener Zerlegung kam auf 40 von 50. Der Abstand ist nicht erklaert: kleinere
  Abschnitte (1200, 900 Zeichen) und Einbetten ohne Kopfzeile aendern das Ergebnis nicht merklich
  (33 bis 37). Der Testsatz ist klein; zwei bis drei Aufgaben Unterschied sind Rauschen.
- `wissen_suchen` mit 5 Notizen: ohne Nachsortieren 27 von 50, mit 37 von 50.

**Gemessen auf dem Mini-PC (26.12.2026, Probe im eigenen Ordner neben dem Betrieb, Port 8194, ohne
Hindsight; ganzer Bestand: 4253 Notizen, 7269 Abschnitte; 30 Aufgaben zu `Doku/`):**

- Die verkleinerte Modell-Fassung (`qint8_avx512_vnni`) rechnet auch ohne AVX512-VNNI (nur AVX2). Die
  Vektoren weichen leicht von denen des PC ab (Kosinus je Satz 0,990 bis 0,997); der Nachsortierer
  liefert dieselben Werte. Treffer: 14 von 30 mit 3 Abschnitten, 16 von 30 mit 5; am PC waren es fuer
  dieselben 30 Aufgaben 14 bis 15. Die groessere Fassung ist also nicht noetig.
- Arbeitsspeicher: in Ruhe 0,85 bis 1,0 GB, hoechstens 1,26 GB (Index-Aufbau und Anfragen zugleich).
  `mem_limit: 1536m` passt.
- Index-Aufbau: rund 5 bis 6 Minuten je Runde (2000 Abschnitte, ein Rechenfaden); mit den Pausen
  zwischen den Runden (`INDEX_INTERVALL_S=600`) war der ganze Bestand nach 47 Minuten fertig. Die
  Index-Datei hat 29 MB.
- `erinnern` mit 3 Abschnitten, 20 Kandidaten: ein Faden und ein Kern im Mittel 4,5 s, laengstens
  5,6 s; zwei Faeden und zwei Kerne (`MODELL_FAEDEN=2`, `cpus: 2.0`) im Mittel 3,0 s, laengstens 4,1 s.
  Am PC waren es 1,2 s. Waehrend einer Index-Runde dauert eine Anfrage bis 12 s, und der Nachsortierer
  laesst dann Teile aus (der Hinweis in der Antwort sagt es).

**Vor dem Einschalten zu pruefen (nicht gemessen):**

- Der Neubau des Images holt neue Staende der Folge-Pakete von `mcp` (z. B. `starlette`, `uvicorn`).
  Erst bauen und `GET /gesund` sowie einen Werkzeug-Aufruf pruefen, dann umschalten.

**Was sich mit `EINBETTER_ART=onnx` aendert:**

- Der Index baut sich einmal ganz neu auf (anderes Modell, andere Dimension). Wird spaeter nur die
  Modell-Datei getauscht, muss auch `EMBED_MODELL` einen neuen Namen bekommen, sonst mischen sich die
  Vektoren zweier Modelle.
- Ist ein Nachsortierer gesetzt, sortiert auch `wissen_suchen` nach; jede Suche wird dadurch um
  Sekunden langsamer und deutlich treffsicherer.
- Eine Notiz, an der das Modell scheitert, wird nach drei Versuchen als fehlerhaft gefuehrt; der
  Indexer bleibt nicht an ihr haengen.
- Fehlt eine Modell-Datei oder passt `EMBED_DIM` nicht, endet der Start mit einer Meldung, bevor der
  Index angefasst wird.

**Schutz der Kundennotizen in `erinnern`:**

- Geliefert wird nur aus `ERINNERN_ORDNER`; das gilt auch fuer den Stichwort-Rueckfall, fuer noch
  nicht eingebettete Notizen und fuer die Zahlen in `stand`.
- Ein Verweis (Symlink) aus einem freigegebenen Ordner auf eine Notiz ausserhalb liefert nichts.
- Der MCP-Endpunkt `127.0.0.1:3240/mcp` traegt auch `wissen_suchen` ohne Filter. Wer den Endpunkt
  erreicht, kann beides aufrufen. Fremde Agenten (Gehirn, Hermes) gehoeren deshalb nie an diesen
  Endpunkt, sondern an den **zweiten Anschluss**: Mit `ERINNERN_PORT` (z. B. `8193`) bedient derselbe
  Dienst einen zweiten Endpunkt `127.0.0.1:<port>/mcp`, der genau ein Werkzeug traegt, `erinnern`,
  dazu `GET /gesund`. Er teilt Index und Modelle mit dem ersten. Ohne `ERINNERN_ORDNER` oder mit dem
  Port des ersten Endpunkts endet der Start. Gebaut und am PC erprobt (26.12.2026), aber nirgends
  eingetragen: auch er bindet nur `127.0.0.1` und hat keine Anmeldung. Bevor ein Agent von einem
  anderen Rechner ihn erreicht, braucht er einen Dienstschluessel wie `rowboat-auftraege`.

### Gedaechtnis: Fakten aus Hindsight und stuendliche Aufnahme (Dienst laeuft seit 27.12.2026, Aufnahme noch aus)

Gebaut am 26.12.2026. Baut auf "Lokale Modelle und Werkzeug `erinnern`" auf. Ohne `HINDSIGHT_URL` aendert
sich nichts. Hindsight laeuft seit dem 27.12.2026 auf dem Mini-PC; die stuendliche Aufnahme ist dort
noch ausgeschaltet, die Sammlung ist leer. Einschalten braucht das Ja des Betreibers.

**Wozu:** `erinnern` liefert zusaetzlich kurze Fakten (Vorgabe 8), jeden mit der Notiz, aus der er
stammt. Die Fakten zieht der Dienst Hindsight aus den freigegebenen Notizen; dafuer ruft Hindsight ein
Sprachmodell auf (Haiku ueber das Abo), `rowboat-wissen` selbst ruft keines auf. Rowboat-Notizen
bleiben die Quelle: das Gedaechtnis ist ein Abbild und laesst sich jederzeit neu aufbauen.

**Einstellungen (Env von `rowboat-wissen`):**

| Name | Bedeutung |
|---|---|
| `HINDSIGHT_URL` | Adresse von Hindsight, genau `http://127.0.0.1:<port>` (Hindsight hat keine Anmeldung). Leer = aus |
| `HINDSIGHT_BANK` | Name der Sammlung in Hindsight (Vorgabe `vibemind`) |
| `FAKTEN_ANZAHL` | Fakten je Antwort von `erinnern` (Vorgabe 8) |
| `SPERRLISTE_DATEI` | Datei mit gesperrten Namen, ein Eintrag je Zeile. Pflicht fuer die Aufnahme |
| `AUFNAHME_ABSTAND_S` | Abstand der Runden (Vorgabe 3600; 0 = keine Aufnahme, nur Abruf) |
| `AUFNAHME_HOECHSTENS` | Notizen je Runde (Vorgabe 40; jede kostet 2 bis 3 Aufrufe des Sprachmodells) |
| `AUFNAHME_PARALLEL` | Notizen zugleich (Vorgabe 4) |
| `ERINNERN_PORT` | zweiter Anschluss, der nur `erinnern` traegt (leer = aus), siehe "Schutz der Kundennotizen" |

Aufgenommen wird nur aus `ERINNERN_ORDNER`, nur `*.md`, hoechstens 12.000 Zeichen je Notiz.

**Datenschutz-Pruefung vor jeder Aufnahme** (`wissen_suche/pruefung.py`): Eine Notiz geht nur an
Hindsight, wenn die Pruefung in Pfad und Text nichts findet (beides wird gesendet). Sie sperrt bei
IP-, Mail- und Postadressen, Rechner- und Tailnet-Namen, Telefon-, Karten- und Registernummern,
Schluesseln und Passwort-Zeilen, zufaellig aussehenden Zeichenketten, Schlagworten zu Aemtern,
Gesundheit und Geld und bei jedem Eintrag der Sperrliste. Im Zweifel bleibt die Notiz draussen; die
Abschnitts-Suche findet sie weiter.

- **Sperrliste:** liegt NICHT im Repo (es ist oeffentlich), sondern als Datei neben dem Dienst, nur
  fuer den Betreiber lesbar. Hinein gehoeren Namen von Personen, Kundinnen und Kunden, Firmen,
  Handles und Kunden-Domains. Projektnamen, die wie Vornamen aussehen, gehoeren nicht hinein.
  Verglichen wird ohne Gross-/Kleinschreibung, ohne Akzente, mit Umschrift (ä = ae), mit Genitiv-s,
  in zusammengesetzten Woertern und, bei mehrteiligen Eintraegen, auch in umgekehrter Folge. Ein
  Eintrag unter sechs Buchstaben trifft nur als ganzes Wort.
- **Fehlt die Datei,** startet der Dienst trotzdem (Suche und Abruf laufen), aber jede Runde der
  Aufnahme setzt mit einer Fehlermeldung im Log aus. Eine leere Liste gibt eine Warnung.
- **Aendert sich die Sperrliste**, prueft die naechste Runde alle Notizen neu, ohne Aufruf des
  Sprachmodells: neu gesperrte verschwinden aus dem Gedaechtnis, frei gewordene werden aufgenommen.
- **Was draussen bleibt, steht in einer Liste:** `python -m wissen_suche.aufnahme --liste` zeigt je
  Notiz den Grund als Stichwort (nie den gefundenen Wert). `--einmal` faehrt eine Runde von Hand
  (nicht neben einer laufenden Runde des Dienstes).
- **Vorher zaehlen, ohne etwas zu senden:** `python -m wissen_suche.aufnahme --trocken` prueft alle
  freigegebenen Notizen und gibt nur Zahlen aus (sauber, gesperrt, zu lang, je Grund). Er braucht die
  Sperrliste, aber kein Hindsight, legt kein Buch an und ruft kein Sprachmodell.
- **Sperrliste erzeugen:** `python -m wissen_suche.namensliste --personen <Ordner> --firmen <Ordner>
  --nach <Datei>` schreibt die Datei nur fuer ihren Besitzer lesbar und meldet allein Zahlen. Die Art
  des Ordners wird angegeben, nicht geraten: bei Personen zaehlt jede Notiz und jeder Unterordner in
  jeder Tiefe (lieber zu viel gesperrt), bei Firmen nur die erste Ebene (tiefer liegen Themen).
  `--ausnahmen <Datei>` nimmt Eintraege heraus (Projektnamen, die wie Vornamen aussehen), `--teile-ab 5`
  sperrt zusaetzlich jeden Namensteil ab fuenf Buchstaben einzeln. Was der Betreiber unter der Zeile
  "von Hand" ergaenzt, bleibt beim naechsten Erzeugen stehen; die Fassung davor liegt als `.vorher`
  daneben, und `entfallen` nennt, wie viele bisher gesperrte Eintraege die neue Liste nicht mehr hat.
  Eine vorhandene Datei ohne diese Zeile oder eine unlesbare Datei wird nie ueberschrieben. Ein Lauf,
  der weniger sperren wuerde, schreibt nicht (Code 1, `"geschrieben": false`): wenn ein genannter
  Ordner keinen Namen liefert, wenn kein Eintrag uebrig bleibt oder wenn mehr als die Haelfte der
  bisherigen Eintraege entfiele. Letzteres erlaubt nur `--weniger-erlaubt`. Der Betreiber sieht die
  Datei selbst durch, bevor die Aufnahme startet.
- **Grenzen der Pruefung:** Sie ist kein Beweis. Sie erkennt nicht: eine Anschrift ohne Postleitzahl
  und ohne "…strasse/…weg", eine Postleitzahl ueber einen Zeilenumbruch, ein Passwort mitten im Satz,
  einen Lizenzschluessel in Vierergruppen, einen Namen, der nicht in der Sperrliste steht. Deshalb:
  Kundennotizen gehoeren nicht in einen freigegebenen Ordner. Umgekehrt sperrt sie manches zu Unrecht
  (eine vierteilige Versionsnummer gilt als IP, "bewerbung" als persoenlich).

**Was die Aufnahme sonst sicherstellt:**

- Geloeschte, verschobene, gesperrte und nicht mehr freigegebene Notizen verschwinden aus Hindsight.
- Jede Notiz wird erst geloescht, dann aufgenommen: es bleibt nie eine alte Fassung neben der neuen.
- Bleibt die Antwort einer Aufnahme aus, gilt die Notiz als "vielleicht drin" und wird spaeter
  mitgeloescht.
- Ist der Wissensordner gerade nicht eingehaengt, wird nichts geloescht. Sollen in einer Runde mehr
  als zehn Notizen und mehr als die Haelfte verschwinden (z. B. fehlt nur der freigegebene Ordner),
  wird ebenfalls nicht geloescht; `python -m wissen_suche.aufnahme --aufraeumen` loescht dann bewusst.
- Scheitert eine Notiz dreimal, ruht sie einen Tag und wird dann wieder versucht.
- Aendert der Doku-Generator nur seine Kopfzeile (`commit:`), kostet das keine neue Aufnahme.
- Das Buch liegt neben dem Index (`aufnahme.sqlite`). Loescht man es, wird alles neu aufgenommen
  (Kosten: 2 bis 3 Aufrufe je Notiz). Notizen, die in der Zwischenzeit geloescht wurden, bleiben dann
  in Hindsight liegen; `erinnern` gibt ihre Fakten nicht aus. Sauber wird es, indem man mit dem Buch
  auch die Sammlung in Hindsight leert.

**Was `erinnern` sicherstellt:** Fakten kommen nur aus Notizen, die JETZT freigegeben und vorhanden
sind; alles andere aus Hindsight wird verworfen. Antwortet Hindsight nicht binnen 12 Sekunden, gibt es
nur Abschnitte und einen Hinweis; danach fragt der Dienst Hindsight eine Minute lang gar nicht an.
Die Frage selbst geht ungeprueft an Hindsight. Das ist nur in Ordnung, solange Hindsight zum Abrufen
kein fremdes Modell ruft (so bei Hindsight 1.4.1 mit lokalen Hilfsmodellen).

**Der Zugang zu Hindsight** nutzt nie einen Proxy aus der Umgebung und nimmt nur eine Adresse auf dem
eigenen Rechner an. Ein 404 beim Loeschen gilt nur dann als "schon weg", wenn Hindsight selbst das
Dokument vermisst (`Document not found`), nicht wenn es die Adresse nicht gibt.

**Gemessen am PC (26.12.2026, 212 Notizen ohne Kundendaten, 50 Aufgaben, 4 Faeden, Hindsight 1.4.1):**

| Antwort von `erinnern` | Aufgaben geloest | Stichworte | Zeichen | Zeit (Mitte / laengste) |
|---|---|---|---|---|
| 3 Abschnitte, ohne Fakten | 32 von 50 | 66 % | 2.669 | 2,1 s / 2,4 s |
| 5 Fakten + 3 Abschnitte | 38 von 50 | 84 % | 4.120 | 6,6 s / 7,9 s |
| 8 Fakten + 3 Abschnitte (Vorgabe) | 44 von 50 | 87 % | 4.989 | 6,7 s / 8,2 s |
| 8 Fakten + 5 Abschnitte | 45 von 50 | 89 % | 6.820 | 6,7 s / 8,6 s |

Die Zeit bestimmt der Abruf in Hindsight (rund 6 s am PC). Auf der VM mit einem Kern dauert er
laenger; die Frist von 12 Sekunden ist dort zu pruefen.

**Schreibweg erprobt am PC (26.12.2026, Hindsight 1.4.1, Haiku, 5 Notizen ohne Kundendaten, frische
Testdatenbank):** Alle Punkte bestanden.

- Aufnahme: 5 von 5; jede Notiz liegt in Hindsight unter ihrem Pfad, auch mit Unterordnern, Umlaut
  und Leerzeichen. Fakten kommen mit dem Pfad als Quelle zurueck.
- Geaenderte Notiz: der neue Fakt ist da, der alte ist weg.
- Geloeschte Notiz: Dokument und die daraus gezogenen Fakten sind weg.
- Name neu auf der Sperrliste: Notiz und Fakten sind weg, ohne Aufruf des Sprachmodells.
- Unveraenderte Runde: kein Aufruf. Nicht freigegebene Notiz: nie im Gedaechtnis.
- Kosten: 11 Aufrufe des Sprachmodells fuer 6 Aufnahmen (je Aufnahme einer, dazu die Verdichtung im
  Hintergrund und ein Verbindungstest beim Start von Hindsight), je 2 bis 8 Sekunden.

Vor der ersten Aufnahme gibt es die Sammlung in Hindsight nicht; `erinnern` liefert dann einfach
keine Fakten.

**Der Dienst Hindsight** ist als `rowboat-gedaechtnis` mit eigenem Abo-Zugang
`rowboat-gedaechtnis-shim` vorbereitet, siehe "Gedaechtnis ausrollen". Gemessen am PC mit Hindsight
1.4.1: rund 0,7 GB RAM samt Datenbank (Windows). Auf Linux sind es 1,2 bis 1,4 GB, siehe unten.

**Hindsight ruft das Sprachmodell auch von selbst.** Nach einer Aufnahme verdichtet es im Hintergrund
(`consolidation`), und nach einem Neustart holt es liegen gebliebene Verdichtungen nach, ohne dass
`rowboat-wissen` etwas anstoesst. Bei der Probe am 26.12.2026 waren das nach dem Start ueber 30
Anfragen in wenigen Minuten (alle gescheitert, weil die Abo-Anmeldung abgelaufen war). Wer das nicht
will, schaltet es in Hindsight ab: `HINDSIGHT_API_ENABLE_AUTO_CONSOLIDATION=false` oder
`HINDSIGHT_API_ENABLE_OBSERVATIONS=false`. Die Messwerte oben entstanden mit der Vorgabe (an); ohne
Verdichtung ist nichts gemessen. Die Kosten je Notiz (2 bis 3 Aufrufe) schliessen sie ein.

**Hindsight auf Linux, Probe auf dem Mini-PC am 26.12.2026** (eigener Ordner, eigene Abbilder, neben
dem Betrieb; aufgenommen wurde nur eine erfundene Testnotiz in eine eigene Test-Sammlung):

- Das Abbild braucht zwei Dinge, die dem schlanken Python-Abbild fehlen: einen Benutzer-Eintrag fuer
  die Nummer 1000 (sonst bricht `initdb` ab) und `ps` aus `procps` (sonst haelt das Hilfsprogramm `pg0`
  seinen laufenden Datenbank-Server fuer nicht gestartet, und Hindsight gibt nach fuenf Versuchen auf).
  Beides steht im `gedaechtnis/Dockerfile`. Danach meldet der Dienst nach rund 25 s gesund.
- Jeder Start kostet einen Haiku-Aufruf (Hindsight prueft die Verbindung zum Sprachmodell).
- Schreibweg: Aufnahme einer kurzen Notiz 34 s (ein Haiku-Aufruf), Abruf 0,05 bis 0,1 s, Loeschen geht.
- Arbeitsspeicher: der Hindsight-Prozess belegt 1,15 bis 1,2 GB, die eingebaute Datenbank 0,17 GB; der
  Container steht bei 1,2 bis 1,4 GB und stoesst beim Start an `mem_limit: 1536m` (Dateipuffer
  mitgezaehlt). `MALLOC_ARENA_MAX=2` und die Rueckgabe-Schwellen der C-Bibliothek aendern daran
  nichts; der Speicher ist wirklich belegt. Der Abo-Zugang braucht in Ruhe 20 MB, waehrend eines
  Aufrufs bis 285 MB.
- **Am 26.12. hatte der Mini-PC dafuer zu wenig freien Arbeitsspeicher.** Ohne die Probe waren 3,2 bis
  4,3 GB verfuegbar, mit allen drei Diensten (Suche mit lokalen Modellen, Hindsight, Abo-Zugang;
  zusammen 2,3 bis 2,6 GB) noch 1,7 GB. Als gegen 10 Uhr andere Dienste des Rechners mehr brauchten,
  fiel der Wert binnen Minuten auf 0,4 GB; der Auslagerungsspeicher (4 GB) war schon vorher voll. Die
  Last stieg fuer einige Minuten auf rund 90, Anfragen an `erinnern` liefen in die Frist (60 s). Die
  Probe wurde angehalten. Kein Dienst wurde ungesund oder neu gestartet, aber ein anderer Dienst des
  Rechners verlor fuer knapp zwei Minuten seine Sitzung, weil dessen Lebenspruefung in der Ueberlast
  ausfiel.
- **Wiederholung am 27.12.2026**, nachdem der Betreiber ungenutzte Dienste angehalten hatte (rund
  6,0 GB verfuegbar statt 3,8 GB). Daneben lief ein Waechter-Skript, das die Probe unter 2,5 GB
  verfuegbar oder ab Last 25 selbst anhaelt; es musste nicht eingreifen. Hindsight meldet nach 15 s
  gesund und belegt 1,2 bis 1,3 GB, die Suche 1,1 GB. Die 30 Doku-Aufgaben liefen zweimal mit
  angehaengtem Hindsight (Sammlung leer, zwei Rechenfaeden): `erinnern` mit 3 Abschnitten 14 von 30,
  Mitte 2,7 bis 2,8 s, laengste 4,0 s; mit 5 Abschnitten 15 von 30, Mitte 2,6 bis 2,7 s. Verfuegbar im
  Leerlauf 3,8 bis 4,0 GB, kleinster Wert in der Messung 2,85 GB, hoechste Last 7 bei 12 Kernen; kein
  Dienst ungesund, keine Sitzung getrennt.
- **Richtwert:** Vor dem Einschalten sollen rund 6 GB verfuegbar sein, damit nach dem Start 3 GB
  bleiben. Eine Probe auf diesem Rechner laeuft nur mit einem solchen Waechter.
- Nicht gemessen: Treffer mit Fakten auf dem Mini-PC (es wurde nichts aus dem Bestand aufgenommen).

### Gedaechtnis ausrollen (eingeschaltet am 27.12.2026, Aufnahme noch aus)

**Stand im Betrieb seit 27.12.2026:** `rowboat-gedaechtnis` und `rowboat-gedaechtnis-shim` laufen,
`rowboat-wissen` laeuft mit der Zusatzdatei (eigene Modelle, Index `wissen-e5.sqlite`, Werkzeuge
`erinnern`, `wissen_suchen`, `wissen_stand`). In `~/rowboat-headless/.env` steht
`ROWBOAT_AUFNAHME_ABSTAND_S=0`: es geht kein Notiztext an das Sprachmodell, die Sammlung ist leer,
`erinnern` liefert Abschnitte ohne Fakten. Die Aufnahme beginnt erst, wenn der Betreiber die
Sperrliste durchgesehen hat. Jeder weitere Schritt auf dem Mini-PC braucht das Ja des Betreibers.

- **`rowboat-wissen` im Betrieb immer mit beiden Dateien starten:**
  `docker compose -f compose.yml -f compose.gedaechtnis.yml up -d rowboat-wissen`. Ein Aufruf ohne
  die Zusatzdatei stellt den Dienst still auf den alten Stand zurueck (alter Index, Vektoren vom PC,
  kein lokales Modell); das ist der Rueckweg, aber auch eine Falle.
- Gemessen am Betriebsdienst (ein Rechenfaden, ein Kern, Sammlung leer): `erinnern` mit 3 Abschnitten
  14 von 30 Doku-Aufgaben, Mitte 4,7 s, laengste 6,5 s; `wissen_suchen` rund 4 s. Speicher: Suche 0,9
  bis 1,0 GB, Hindsight 1,3 GB. Der Neustart des Dienstes dauerte wenige Sekunden, der Index wurde
  aus der Probe uebernommen.
- Zum Zuruecksetzen liegt das Abbild von vorher als `rowboat-wissen:vor-gedaechtnis-20261227` und der
  Dateistand unter `~/rowboat-headless/vor-gedaechtnis-20261227-131058/`.
- **Budget-Datei:** `rowboat-server` darf 600 Aufrufe am Tag (Betreiber, 27.12.2026; im Betrieb seit dem
  24.12.2026, im aeusseren Repo `config/agent_budget.yaml` seit dem 27.12.). Beim Ausrollen am 27.12. stand
  das Repo noch auf 300; deshalb wurden die Dateien von Hand uebertragen und im Betrieb nur die Zeile
  `rowboat-gedaechtnis` ergaenzt. `shim/agent_budget.yaml` und `claude_budget.py` im Betrieb sind dadurch
  aelter als am PC; der naechste Lauf von `bauen.ps1` bringt beide auf den Stand vom PC, die Grenze bleibt
  dabei 600. Vor einem Lauf trotzdem beide Dateien vergleichen: wer im Betrieb von Hand eine Grenze
  aendert, muss sie auch im Repo aendern, sonst geht sie beim naechsten Bau verloren.
- Noch offen: ob Rowboat das Werkzeug `erinnern` ohne Neustart sieht (seit der Umstellung gab es
  noch keinen Lauf), und ein kurzer Faehigkeiten-Text "vor einer Arbeit erst `erinnern` fragen".

Die Schritte unten beschreiben, wie es eingerichtet wurde.

**Was dazukommt:**

| Dienst | Adresse | Aufgabe |
|---|---|---|
| `rowboat-gedaechtnis` | `127.0.0.1:8190`, Datenbank `127.0.0.1:8191` | Hindsight 1.4.1 mit eingebauter Datenbank. Sieht den Wissensordner nie, traegt keinen Token |
| `rowboat-gedaechtnis-shim` | `127.0.0.1:8192` | Abo-Zugang nur fuer Hindsight: Budget-Name `rowboat-gedaechtnis` (200 Aufrufe am Tag), festes Modell Haiku |
| `rowboat-wissen` (Zusatzdatei) | `127.0.0.1:3240`, wahlweise `8193` | bettet selbst ein, sortiert nach, liefert `erinnern` aus `Doku/`, nimmt vier Notizen je Stunde auf |

Die zwei neuen Dienste liegen im Profil `gedaechtnis`: ein `docker compose up -d` fuer den ganzen
Stapel startet sie nicht. Die Umstellung von `rowboat-wissen` steht in `compose.gedaechtnis.yml` und
gilt nur, wenn die Datei beim Aufruf genannt wird.

**Festes Modell, keine Werkzeuge:** Mit `SHIM_NUR_MODELL=claude-code-haiku` laeuft jeder Aufruf ueber
diesen Zugang mit Haiku, egal was der Aufrufer verlangt. Mit `SHIM_OHNE_WERKZEUGE=1` startet die CLI
ohne ihre eingebauten Werkzeuge (`--tools ""`): Hindsight schickt Notiztext mit, und eine Anweisung
darin darf in dem Container mit dem Abo-Token nichts lesen, schreiben oder ausfuehren koennen. Hindsight ruft hoechstens zwei zugleich
(`HINDSIGHT_API_LLM_MAX_CONCURRENT=2`). Ist der Deckel erreicht, lehnt der Zugang ab; die Aufnahme
versucht die Notiz in einer spaeteren Runde wieder.

**Ordner und Dateien auf dem Mini-PC** (`~/rowboat-headless/`, alle `0700`, nie im Repo):

| Ort | Inhalt |
|---|---|
| `gedaechtnis-daten/` | Datenbank von Hindsight (`pgdata`), ausgepackte Datenbank-Programme (`pg0`), Benutzerordner |
| `wissen-modelle/e5/` | `model_qint8_avx512_vnni.onnx`, `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`, `config.json`, `sentencepiece.bpe.model` |
| `wissen-modelle/sortierer/` | `model.onnx`, `tokenizer.json`, `tokenizer_config.json`, `config.json` |
| `wissen-geheim/sperrliste.txt` | Namen von Personen und Firmen, vom Betreiber durchgesehen |
| `wissen-index/wissen-e5.sqlite`, `aufnahme.sqlite` | neuer Index und Buch der Aufnahme; der alte Index `wissen.sqlite` bleibt liegen |

`rowboat-wissen` braucht aus den Modell-Ordnern nur die `.onnx`-Datei und `tokenizer.json`; Hindsight
liest den ganzen Ordner. Pruefsummen der vier grossen Dateien stehen oben unter "Modell-Dateien".

**Reihenfolge:**

1. `bauen.ps1 -NurGedaechtnis` uebertraegt die Bau-Kontexte, beide Compose-Dateien und legt die Ordner
   an. Es startet nichts und bricht ab, wenn `agent_budget.yaml` den Namen `rowboat-gedaechtnis` nicht
   kennt.
2. Modell-Dateien uebertragen und Pruefsummen vergleichen.
3. Sperrliste erzeugen (`wissen_suche.namensliste`), der Betreiber sieht sie durch. Dann
   `wissen_suche.aufnahme --trocken`: wie viele Notizen blieben draussen und aus welchem Grund.
4. `docker compose --profile gedaechtnis up -d --build rowboat-gedaechtnis-shim rowboat-gedaechtnis`,
   `GET http://127.0.0.1:8190/health` pruefen. Hindsight prueft beim Start die Verbindung zum
   Sprachmodell (ein Aufruf).
5. `docker compose -f compose.yml -f compose.gedaechtnis.yml up -d --build rowboat-wissen`. Der Index
   baut sich einmal ganz neu auf; die Aufnahme beginnt mit der ersten Runde.

**Zurueck:** `docker compose up -d rowboat-wissen` (ohne Zusatzdatei) stellt den alten Dienst mit dem
alten Index wieder her. `docker compose --profile gedaechtnis stop rowboat-gedaechtnis
rowboat-gedaechtnis-shim` haelt das Gedaechtnis an. Geloescht wird dabei nichts.

**Aufnahme anhalten, ohne etwas umzubauen:** Die Zeile `ROWBOAT_AUFNAHME_ABSTAND_S=0` in
`~/rowboat-headless/.env` schaltet die stuendliche Aufnahme aus; `erinnern` und die Suche laufen
weiter, es geht nur kein Notiztext mehr an das Sprachmodell. So startet der Dienst auch, solange der
Betreiber die Sperrliste noch nicht durchgesehen hat. Zeile entfernen und `rowboat-wissen` mit beiden
Compose-Dateien neu starten schaltet die Aufnahme ein.

**Stand nach den Proben auf dem Mini-PC (26. und 27.12.2026):** Hindsight und seine Datenbank starten
im Container auf Linux, die Modell-Fassung `qint8_avx512_vnni` rechnet auch ohne AVX512-VNNI, und mit
rund 6 GB verfuegbarem Arbeitsspeicher laufen alle drei Dienste stabil (Zahlen im Abschnitt
"Hindsight auf Linux" oben). Bei weniger Speicher nicht einschalten. Weiter nicht gemessen: Treffer
mit Fakten auf dem Mini-PC; ob Rowboat das Werkzeug `erinnern` ohne Neustart sieht.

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
  per `rowboat-zugang speichern|abgleichen <gruppe>` / `rowboat-zugang pc-schluessel` /
  `rowboat-zugang pc-browser-schluessel` (ssh-stdin in `werkzeuge-zugang-eintragen.sh`; behaelt nur die juengste
  Sicherung `werkzeuge.env.vor-*`).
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
  Der Schlüssel kommt vom PC mit `rowboat-zugang pc-browser-schluessel`: Der Befehl erzeugt ihn, legt ihn im Tresor
  als `ROWBOAT_PC_BROWSER_KEY` ab und trägt ihn über die Gruppe `pc_browser` von `werkzeuge-zugang-eintragen.sh` in
  `werkzeuge.env` ein. Das Skript erzeugt dabei `rowboat-werkzeuge` neu, wenn der Dienst läuft (nur mit
  Betreiber-OK). Die Brücke am PC liest den Schlüssel beim Start aus dem Tresor; nach einem neuen Schlüssel die
  Brücke neu starten. Ohne den Schlüssel meldet `pc_browser` „Die Browser-Brücke ist nicht eingerichtet.“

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

MCP-Server `rowboat-auftraege` (Streamable HTTP, `http://127.0.0.1:8156/mcp`, dazu `GET /health`) mit genau vier
Werkzeugen, `video_auftrag_aus_konzept(pfad, marke=None)`, `kurzvideo_auftrag_aus_konzept(pfad, marke=None)`
(Reel, s. „Kurzvideo“ unten), `strich_auftrag_aus_konzept(pfad, marke=None)` (s. „Strich-Reel“ unten) und
`song_auftrag_aus_konzept(pfad, marke=None)` (s. „Song-Reel“ unten; Pfadregel, Zeitbudget, Antworten und Protokoll sind gemeinsam). Er liest ein Videokonzept `knowledge/Konzepte/**/*.html`
(höchstens 1 MB, nie unter `knowledge/Kanal/`) selbst aus dem nur lesend eingehängten Wissensordner, prüft den
Datenblock wie die App (`auftraege/konzept_lesen.py`, Nachbau von `readKonzept`/`checkVideoKonzept`, gemessen an
den 236 Fällen in `tests/konzept_vektoren.json`, das Feld `steuerung` an `tests/steuerung_vektoren.json`)
und legt in Sales eine **vorbereitete Übergabe** an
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
- **Kurzvideo (Stufe 4):** `kurzvideo_auftrag_aus_konzept` nimmt nur Seiten der Fähigkeit `kurzvideo-konzept` (Objekt
  `kurzvideo` im Datenblock, geprüft mit `auftraege/kurzvideo_lesen.py` an `tests/kurzvideo_vektoren.json`); bei
  einem ungültigen Konzept nennt es genau einen Satz und sendet nichts. Es schickt
  `{thema, zielgruppe, sekunden, kurzvideo, pfad, name, marke?}` an `POST /api/auftraege/kurzvideo`. **Die Marke
  setzt Rowboat hier nicht selbst:** Der Agent füllt `marke` nur aus, wenn der Betreiber sie im Gespräch nennt; sonst
  gilt die Marke des Ladens, auch wenn in der App eine andere aktiv ist. Welche Marken gehen, begrenzt die
  Freigabeliste in Sales. Das Werkzeug steht nicht in `vertraute-mcp-werkzeuge.ts`: Jeder Aufruf braucht in Rowboat
  eine Erlaubnis. Im Auto-Modus (der Vorgabe im Chat) erteilt sie ein Modell, sonst der Betreiber. Die Antwort nennt die Marke, an die das Video geht; einen `hinweis` gibt es nicht. Im Protokoll steht `form=kurzvideo`.
- **Strich-Reel:** `strich_auftrag_aus_konzept` nimmt nur Seiten der Fähigkeit `strich-reel` (Objekt `strich` im
  Datenblock, die Auftragsdatei des Zeichenprogramms, geprüft mit `auftraege/strich_lesen.py`). Es schickt
  `{thema, strich, pfad, name, marke?}` an `POST /api/auftraege/strich`. Marke, Erlaubnis und Antworten wie beim
  Kurzvideo; im Protokoll steht `form=strich`. Hier gilt nur die harte Grenze des Formats; Schalter und Zeichengrenze
  stehen in Sales (`STRICH_REEL_BESTELLEN`, `STRICH_ZEICHEN`). Ausrollen:
  `docs/operations/2026-12-31-strich-reel-anschluss-ausrollen.md`.
- **Song-Reel:** `song_auftrag_aus_konzept` nimmt nur Seiten der Fähigkeit `song-reel` (Objekt `song` im Datenblock,
  Form in `spaces/marketing/docs/SONG-REEL.md`, geprüft mit `auftraege/song_lesen.py`). Es schickt
  `{thema, song, pfad, name, marke?}` an `POST /api/auftraege/song`. Marke, Erlaubnis und Antworten wie beim
  Kurzvideo; im Protokoll steht `form=song`. Schalter in Sales: `SONG_REEL_BESTELLEN`. Der Musik-Dienst läuft am PC nur
  auf `127.0.0.1`; weder dieser Dienst noch der Agent erreicht ihn. Songliste und Textzeilen nennt darum der Betreiber,
  und ob es Song und Zeilen gibt, prüft erst die Werkbank. Ausrollen: `docs/operations/2027-01-02-song-reel-ausrollen.md`.
- **Steuerung (freiwillig):** Das Videokonzept darf unter `video` das Objekt `steuerung` tragen: acht Vorgaben für Ton
  und Aufbau (`vorwissen`, `ziel`, `ton`, `anrede`, `humor`, `spannung`, `erzaehlform`, `belege`; erlaubte Werte in
  `konzept_lesen.STEUERUNG_WERTE`). Fehlt es, bleibt der Rumpf an Sales wie bisher. Ist es da, müssen alle acht gültig
  sein, sonst lehnt der Dienst das Konzept mit einem Satz ab; an Sales gehen genau diese acht als `konzept.steuerung`.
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
  Wunsch (Fähigkeiten `konzept`, `kurzvideo-konzept`, `strich-reel` und `song-reel`); solange ein Auftrag aus demselben Konzept läuft, kommt kein zweiter (Doppelschutz,
  409); je Laden gilt die Tagesgrenze (429). Den Dienstschlüssel darum wie jeden Schlüssel schützen: wer ihn hat,
  kann Aufträge anlegen.
- **Nie in einer Kanal-Freigabeliste:** `video_auftrag_aus_konzept`, `kurzvideo_auftrag_aus_konzept`, `strich_auftrag_aus_konzept` und `song_auftrag_aus_konzept` gehören weder in die Fork-Vorgabe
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

## Vorbilder `rowboat-vorbilder` (127.0.0.1:8161)

Zweck: zweimal am Tag viel gesehene Kurzvideos (YouTube Shorts) zu den Themen jeder Marke finden. Der Dienst sucht und
filtert, eine Hintergrund-Aufgabe der Zentrale beurteilt die Kandidaten, der Dienst schreibt je Marke eine Seite
`knowledge/Vorbilder/<kurzname>.md`. Der Betreiber wählt im Chat aus („Nimm Nummer 12 als Vorbild“, Skill
`skills/vorbilder/`). **Der Dienst lädt nie ein Video herunter; die Auswahl ist das Ja, dass der PC genau dieses eine
Video lädt, vermisst und die Kopie löscht** (Stand: `knowledge/Vorbilder/Uebernahme-Stand.md`). Entwurf:
`docs/superpowers/specs/2026-12-22-vorbilder-suche-design.md`.

MCP-Server `rowboat-vorbilder` (Streamable HTTP, `http://127.0.0.1:8161/mcp`, nur Loopback). Außer `GET /health` braucht jede
Anfrage `Authorization: Bearer <Dienstschlüssel>`, sonst 401. Fünf Werkzeuge: `vorbilder_suchen` und `vorbilder_eintragen`
für die Aufgabe, `vorbilder_liste`, `vorbild_waehlen` und `vorbild_abwaehlen` für den Chat. Keines davon gehört in eine
Kanal-Freigabeliste (`readOnlyMcpTools`) oder zu den vertrauten Werkzeugen; `tests/test_zentrale_skill.py` prüft die
Vorgaben.

Gesucht wird für jede Marke, die in ihrem `knowledge/companys/<Firmenordner>/Marke.md` einen Abschnitt `## Themen` hat: je
Zeile ein Suchsatz, höchstens sechs, mit `en:` am Anfang auf Englisch.

Zweite Klasse: Für die Marken in `VORBILDER_ERKLAER` sucht der Dienst nach allen Kurzvideo-Sätzen auch Erklärvideos (quer,
4 bis 15 Minuten, Suchfenster 28 Tage), je Lauf und Marke mit höchstens zwei Suchaufrufen; von den zehn offenen Kandidaten
einer Marke sind höchstens drei Erklärvideos. Die Tagesgrenze von 80 Suchaufrufen gilt für beide Klassen zusammen.
Ausrollen und Rückweg: `docs/operations/2026-12-26-vorbild-uebernahme-stufe-2.md`.

### Dateien und Ordner am Mini-PC

Alles gehört dem Nutzer mit der uid 1000 (`debian`), denn so läuft der Container. Fehlt eine der Einhängungen, legt compose
den Container nicht an.

| Ort | Rechte | Inhalt |
|---|---|---|
| `~/rowboat-headless/vorbilder-zugang` | 0600 | Dienstschlüssel (Bearer am MCP-Endpunkt), auf dem Mini-PC erzeugt |
| `~/rowboat-headless/youtube-schluessel` | 0600 | nur der Wert des YouTube-Schlüssels, eine Zeile; darf anfangs leer sein |
| `~/rowboat-headless/vorbilder.env` | 0600 | `VORBILDER_MARKEN` und `VORBILDER_ERKLAER`, kein Geheimnis, aber nicht für dieses öffentliche Repo |
| `~/rowboat-headless/vorbilder-daten/` | 0700 | Datenablage `zustand.json` |
| `~/rowboat-data/knowledge/Vorbilder/` | 0755 | Seiten je Marke und der Ordner `Auswahl/`, beides schreibt der Dienst |
| `~/rowboat-data/knowledge/companys/` | vorhanden | Markenprofile, für den Dienst nur lesend |

### Container-Test am PC

Vor dem ersten Ausrollen lässt sich das Abbild am PC prüfen, ohne den Mini-PC. Netz braucht nur das Bauen (Grundabbild und
`pip install`). Es läuft nur dieser eine Container, ohne Netz und **ohne veröffentlichten Port** (`--network none`; der Dienst
bindet im Container nur 127.0.0.1, geprüft wird mit `docker exec`), mit
Wegwerf-Ordnern, einem Wegwerf-Zugangswert und **leerer** YouTube-Schlüsseldatei, mit denselben Begrenzungen wie der
Compose-Eintrag. Die Prüfungen macht `vorbilder/probe/container_probe.py`. Es kommt nicht ins Abbild, sondern per
Standardeingabe in den Container, liest den Zugangswert aus der Datei, zeigt ihn nie an und endet bei einer Abweichung mit einem
Rückgabewert ungleich 0. Befehle für PowerShell 7, im obersten Ordner von `vibemind-os`.

**Vorher den freien Speicher der Docker-VM ansehen.** Der Container darf bis 256 MB belegen, das Bauen kurz mehr. Bleibt danach
wenig übrig (unter etwa 1 GB), nicht starten und erst klären, was dort läuft:

```powershell
$probe = Resolve-Path spaces/rowboat/deploy/headless/vorbilder/probe/container_probe.py
Get-Content $probe -Raw | docker run --rm -i --network none python:3.12-slim python3 - speicher   # "... MB frei von ... MB"
```

Bauen, Wegwerf-Ordner anlegen, starten:

```powershell
docker build -t rowboat-vorbilder:probe spaces/rowboat/deploy/headless/vorbilder
$p = Join-Path $env:TEMP "vorbilder-probe-$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory "$p\firmen", "$p\seiten", "$p\ablage" | Out-Null
[IO.File]::WriteAllText("$p\vorbilder-zugang", [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)))
New-Item -ItemType File "$p\youtube-schluessel" | Out-Null        # leer: Suche "nicht eingerichtet", kein Aufruf bei YouTube
function Start-VorbilderProbe([string]$ablage = '') {                # ',readonly' haengt die Ablage nur lesend ein
  docker run -d --name vorbilder-probe --network none `
    --user 1000:1000 --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true `
    --memory 256m --cpus 0.5 --pids-limit 64 `
    -e VORBILDER_PORT=8161 -e FIRMEN_ORDNER=/firmen -e SEITEN_ORDNER=/seiten -e ABLAGE_ORDNER=/ablage `
    -e VORBILDER_ZUGANG_DATEI=/schluessel/vorbilder-zugang -e YOUTUBE_SCHLUESSEL_DATEI=/schluessel/youtube-schluessel `
    -e VORBILDER_MARKEN=probe=Probe `
    --mount "type=bind,source=$p\firmen,target=/firmen,readonly" `
    --mount "type=bind,source=$p\seiten,target=/seiten" `
    --mount "type=bind,source=$p\ablage,target=/ablage$ablage" `
    --mount "type=bind,source=$p\vorbilder-zugang,target=/schluessel/vorbilder-zugang,readonly" `
    --mount "type=bind,source=$p\youtube-schluessel,target=/schluessel/youtube-schluessel,readonly" `
    rowboat-vorbilder:probe
}
Start-VorbilderProbe
Get-Content $probe -Raw | docker exec -i vorbilder-probe python3 - grund; "Rückgabe $LASTEXITCODE"
```

Erwartet, je Zeile mit `ok` und am Ende `Ergebnis: alles wie erwartet` und `Rückgabe 0`: `GET /health` antwortet 200, `/mcp`
ohne Schlüssel 401, mit Schlüssel fünf Werkzeuge, `vorbilder_suchen` meldet „Die YouTube-Suche ist noch nicht eingerichtet.“,
`vorbilder_liste` für `probe` ist leer und hat einen Hinweis. `tools/list` und `tools/call` gehen ohne `initialize`, denn der
Dienst arbeitet zustandslos. Startet der Dienst nicht, zeigt `docker logs vorbilder-probe` den Grund (nie einen Schlüssel).

Die zwei Proben zur beschädigten Ablage. Zuerst eine tief verschachtelte `zustand.json`: Der Dienst legt sie beiseite, meldet
„Die Datenablage ist beschädigt und wurde beiseitegelegt.“, und auf der Seite steht der Hinweis.

```powershell
[IO.File]::WriteAllText("$p\ablage\zustand.json", '[' * 200000)
Get-Content $probe -Raw | docker exec -i vorbilder-probe python3 - verschachtelt; "Rückgabe $LASTEXITCODE"
```

Dann ein neuer Container mit nur lesend eingehängter Ablage, in der eine verdorbene `zustand.json` liegt: Das Beiseitelegen
scheitert, der Dienst meldet „Die Datenablage ist beschädigt und ließ sich nicht beiseitelegen.“, lässt die Datei liegen und
schreibt den Hinweis auf die (vorher gelöschte) Seite.

```powershell
docker rm -f vorbilder-probe
Remove-Item "$p\seiten\probe.md"
[IO.File]::WriteAllText("$p\ablage\zustand.json", 'kaputt')
Start-VorbilderProbe ',readonly'
Get-Content $probe -Raw | docker exec -i vorbilder-probe python3 - nicht-beiseite; "Rückgabe $LASTEXITCODE"
```

Aufräumen; der Container, das Probe-Abbild und die Wegwerf-Ordner samt Zugangswert verschwinden:

```powershell
docker rm -f vorbilder-probe
docker image rm rowboat-vorbilder:probe
Remove-Item -Recurse -Force $p
```

### Einrichten

Jeder Schritt nur mit Ja des Betreibers, in dieser Reihenfolge.

**1. Versionierung ausnehmen, bevor der Ordner entsteht.** In `~/rowboat-data/knowledge/.gitignore` kommt die Zeile
`Vorbilder/`, **außerhalb** des Blocks „rowboat-geschaeftsdaten: Anfang … Ende“, denn den schreibt ein Programm neu. Ohne die
Zeile blieben Angaben von YouTube in alten Fassungen liegen, obwohl der Dienst sie nach 28 Tagen löscht. Zuerst nachsehen:

```sh
grep -c '^# rowboat-geschaeftsdaten: \(Anfang\|Ende\)' ~/rowboat-data/knowledge/.gitignore   # muss 2 ergeben
```

**Fehlt die Datei oder kommt nicht 2 heraus: anhalten, nichts anlegen und nichts eintragen.** Das Programm hält eine Datei ohne
seinen Block für fremd und ergänzt ihn nie; Kontakte, Termine und Post kämen dann in die Versionsgeschichte. Erst klären, warum
der Block fehlt. Bei 2 ans Ende schreiben:

```sh
cd ~/rowboat-data/knowledge && { grep -qx 'Vorbilder/' .gitignore || printf '\nVorbilder/\n' >> .gitignore; }
```

**2. Ordner und Dateien anlegen.** Kein Befehl zeigt einen Schlüssel an. Vorhandene Schlüsseldateien bleiben, wie sie sind.

```sh
mkdir -p ~/rowboat-headless/vorbilder ~/rowboat-data/knowledge/Vorbilder
mkdir -p -m 0700 ~/rowboat-headless/vorbilder-daten
cd ~/rowboat-headless
[ -s vorbilder-zugang ] || ( umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > vorbilder-zugang )
[ -e youtube-schluessel ] || ( umask 077; : > youtube-schluessel )
# Kurzname=Firmenordner unter knowledge/companys, mit ";" getrennt. Kurzname: a-z und 0-9, 2 bis 31 Zeichen
( umask 077; printf '%s\n' "VORBILDER_MARKEN='radhaus=Radhaus;kaffeeeck=Kaffee Eck'" > vorbilder.env )
# Erklärvideos (zweite Klasse) sucht nur, wer hier steht: Kurznamen mit "," getrennt; ohne die Zeile sucht keine Marke welche
# printf '%s\n' "VORBILDER_ERKLAER=radhaus" >> vorbilder.env
ls -ldn vorbilder-daten vorbilder-zugang youtube-schluessel vorbilder.env ~/rowboat-data/knowledge/Vorbilder   # uid 1000
```

Den YouTube-Schlüssel gibt der Betreiber selbst ein, verdeckt, dann Enter:

```sh
cd ~/rowboat-headless && rm -f youtube-schluessel.neu
( umask 077; trap 'stty echo' EXIT; trap 'exit 1' INT TERM; stty -echo; IFS= read -r k; stty echo; echo
  [ -n "$k" ] && printf '%s\n' "$k" > youtube-schluessel.neu && mv -f youtube-schluessel.neu youtube-schluessel )
```

**3. Übertragen, starten, prüfen.** `-NurVorbilder` überschreibt am Mini-PC auch `compose.yml`, `mcp-eintrag.json` und
`.dockerignore`, die allen Diensten gehören. Aus einem alten Stand nähme das fremde Änderungen still zurück. Deshalb zuerst
vergleichen, am PC in Git Bash, im obersten Ordner von `vibemind-os`:

```sh
git fetch origin && git status --short && git rev-list --left-right --count origin/master...HEAD   # nur die Zeile "0  0"
ssh offload-vm 'cd ~/rowboat-headless && s=vor-vorbilder-$(date -u +%Y%m%d-%H%M%S) && mkdir "$s" && cp -p compose.yml mcp-eintrag.json .dockerignore "$s"/ && ls -A "$s"'
for d in compose.yml mcp-eintrag.json .dockerignore; do
  echo "== $d"; ssh offload-vm "cat ~/rowboat-headless/$d" | diff --strip-trailing-cr - "spaces/rowboat/deploy/headless/$d"
done
```

- `git status` zeigt Dateien, oder es kommt nicht `0  0`: Der Stand ist nicht der aktuelle Hauptzweig. Anhalten.
- Beim ersten Mal darf es nur Zeilen mit `>` geben, und alle gehören zu `rowboat-vorbilder`. Bei einem späteren Ausrollen darf
  auch `<` vorkommen, aber nur im Teil dieses Dienstes. **Weicht etwas anderes ab: anhalten** und klären, wer es ausgerollt hat.
- Zurück geht es mit den Dateien aus `~/rowboat-headless/vor-vorbilder-<Zeitpunkt>/`.

Port 8161 muss frei sein. Vor dem Bauen freien Speicher ansehen.

```sh
pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurVorbilder            # am PC: Kontext, Skill, compose.yml
ss -ltn | grep ':8161 '                                                      # Mini-PC: keine Ausgabe = frei
cd ~/rowboat-headless
docker compose --profile vorbilder up -d --build rowboat-vorbilder
curl -s http://127.0.0.1:8161/health                                         # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8161/mcp   # 401 ohne Schlüssel
docker compose --profile vorbilder logs --tail 20 rowboat-vorbilder
```

Ohne `--profile vorbilder` startet compose den Dienst nicht. Er liest Schlüssel und Marken nur beim Start: nach einem neuen
Schlüssel `docker compose --profile vorbilder restart rowboat-vorbilder`, nach einer Änderung an `vorbilder.env`
`docker compose --profile vorbilder up -d rowboat-vorbilder`. Fehlt `vorbilder.env`, läuft der Dienst ohne Marken und meldet
„Keine Themen gepflegt.“

**4. Eintrag in Rowboats `config/mcp.json`** (Vorlage `mcp-eintrag.json`). Erst damit gibt es die Werkzeuge im Chat. Das
Skript setzt den Dienstschlüssel aus der Datei ein und zeigt ihn nicht an:

```sh
python3 - <<'PY'
import json, os, pathlib
h = pathlib.Path.home()
eintrag = json.loads((h / "rowboat-headless/mcp-eintrag.json").read_text())["rowboat-vorbilder"]
eintrag["headers"]["Authorization"] = "Bearer " + (h / "rowboat-headless/vorbilder-zugang").read_text().strip()
ziel = h / "rowboat-data/config/mcp.json"
cfg = json.loads(ziel.read_text()) if ziel.exists() else {}
cfg.setdefault("mcpServers", {})["rowboat-vorbilder"] = eintrag
neu = ziel.with_name(".mcp.json.neu")
neu.unlink(missing_ok=True)
with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    json.dump(cfg, f, indent=2)
os.replace(neu, ziel)
print("rowboat-vorbilder in mcp.json eingetragen")
PY
```

**5. Themen eintragen.** Ohne sie endet der erste Lauf mit „Keine Themen gepflegt.“ In
`knowledge/companys/<Firmenordner>/Marke.md` jeder Marke aus `vorbilder.env` kommt ein Abschnitt, je Zeile ein Satz, so wie man
ihn bei YouTube eintippt:

```markdown
## Themen
- Fahrrad im Winter pflegen
- Fahrradkette wechseln
- en: bike repair tips
```

Höchstens sechs Zeilen mit je 100 Zeichen. Was am PC eingetragen wird, bringt der Wissens-Spiegel in etwa fünf Minuten auf den
Mini-PC; vor dem ersten Lauf dort nachsehen (`grep -A7 '^## Themen' ~/rowboat-data/knowledge/companys/*/Marke.md`). Nimmt man
einer Marke später alle Themen weg, fallen bei der nächsten Suche ihre noch nicht beurteilten Funde weg.

**6. Hintergrund-Aufgabe, zuerst abgeschaltet.** Aus der Vorlage `vorbilder/aufgabe.yaml` wird
`~/rowboat-data/bg-tasks/vorbilder-suche/task.yaml`; `bauen.ps1` kopiert sie nicht. Eine eingeschaltete Aufgabe könnte sofort
loslaufen, deshalb steht dort `active: false`. Am PC, in Git Bash:

```sh
ssh offload-vm 'b=~/rowboat-data/bg-tasks; mkdir -p "$b" && mkdir "$b/vorbilder-suche" && cat > "$b/vorbilder-suche/task.yaml"' < spaces/rowboat/deploy/headless/vorbilder/aufgabe.yaml
```

Meldet `mkdir`, dass es den Ordner schon gibt, wird nichts überschrieben.

**7. Erster Lauf von Hand, dann einschalten.** Buchungen vorher und nachher zählen und dazwischen in der Zentrale nicht chatten,
denn das Konto zählt alles zusammen (geschätzt sind 7 bis 10 je Lauf):

```sh
grep -c '"buchung"' ~/rowboat-headless/budget/$(date +%F).jsonl
```

In der App die Aufgabe „Vorbilder-Suche“ einmal laufen lassen. Danach die Dauer je Werkzeugaufruf ansehen; **nach 60 Sekunden
bricht Rowboat einen Aufruf ab**:

```sh
cd ~/rowboat-data && python3 - "$(head -n 1 bg-tasks/vorbilder-suche/runs.log)" <<'PY'
import json, pathlib, sys
from datetime import datetime
lauf, start = sys.argv[1].strip(), {}
datei = pathlib.Path("storage/turns", *lauf[:10].split("-"), f"{lauf}.jsonl")
for z in map(json.loads, datei.read_text(encoding="utf-8").splitlines()):
    if z["type"] in ("tool_invocation_requested", "tool_result"):
        zeit = datetime.fromisoformat(z["ts"].replace("Z", "+00:00"))
        if z["type"] == "tool_invocation_requested":
            start[z["toolCallId"]] = zeit, z["input"].get("toolName", z["toolName"])
        elif z["toolCallId"] in start:
            beginn, name = start[z["toolCallId"]]
            print(f"{name}: {(zeit - beginn).total_seconds():.1f} s")
PY
```

Weiter nachsehen:

- Der Schlusssatz des Laufs nennt durchsuchte Marken und neue Funde, und je Marke gibt es eine Seite unter `knowledge/Vorbilder/`.
- Steht in einem Titel ein `$`, sieht er auf der Seite richtig aus und nicht wie eine Formel.
- Ein zweiter Lauf innerhalb von drei Stunden **sucht nicht neu**, auch nicht nach geänderten Themen. Er gibt nur die noch
  offenen Kandidaten aus und sagt „Nicht neu gesucht: letzte Suche …, wieder möglich ab …“.

Erst wenn das passt, schaltet der Betreiber die Aufgabe in der App ein. Sie läuft dann um 06:00 und um 16:00 UTC, jeweils mit 20
Minuten Spielraum.

**8. Nach dem ersten Ablauf nachsehen.** Vorschläge verschwinden 28 Tage nach dem Finden. Beim ersten Lauf die Kennung (hinter
`watch?v=`) eines nicht ausgewählten Funds notieren. Nach 29 Tagen darf sie nirgends mehr stehen: auf der Seite, in der Kopie am
PC, in der Basis-Ablage des Spiegels und im Suchindex.

```sh
kennung=<Kennung>
grep -rl -- "$kennung" ~/.rowboat/knowledge/Vorbilder "$LOCALAPPDATA/VibeMind/wissens_spiegel/basis/Vorbilder"   # am PC, Git Bash
grep -rl -- "$kennung" ~/rowboat-data/knowledge/Vorbilder ~/rowboat-headless/vorbilder-daten                     # am Mini-PC
docker exec -i rowboat-headless-rowboat-wissen-1 timeout 30 python - "$kennung" <<'PY'
import os, sqlite3, sys
db = sqlite3.connect(f"file:{os.environ['WISSEN_INDEX']}?mode=ro", uri=True)
print(db.execute("select count(*) from abschnitte where instr(text, ?)", (sys.argv[1],)).fetchone()[0], "Abschnitte")
PY
```

Erwartet: keine Datei und `0 Abschnitte`. Bleibt etwas stehen, die Aufgabe abschalten und die Ursache klären.

### Wenn etwas nicht stimmt

- **„Die YouTube-Suche ist noch nicht eingerichtet.“** `youtube-schluessel` ist leer oder der Dienst seit dem Eintragen nicht
  neu gestartet.
- **„Gerade läuft eine Suche. Auswählen geht wieder ab 17:35.“** Von der Suche bis 30 Minuten nach dem Ende des Laufs nimmt der
  Dienst keine Auswahl an, damit die Aufgabe, die fremde Titel liest, nicht selbst auswählen kann. Bricht ein Lauf ab, gilt die
  Sperre 60 Minuten ab der Suche.
- **„Nicht neu gesucht: …“** Seit der letzten Suche sind noch keine drei Stunden vergangen.
- **„Kein Urteil war gültig, 6 Kandidaten warten noch.“** oder **„Es kam kein Urteil an, …“** Die Aufgabe hat gesucht, aber nichts
  Brauchbares eingetragen. Der Lauf gilt nicht als beendet, die Kandidaten kommen im nächsten wieder. Warum die Urteile nicht
  galten, steht im Protokoll des Dienstes.
- **Mehr als sechs Marken:** Haben alle eine volle Liste mit zehn Kandidaten, wird die Antwort von `vorbilder_suchen` länger als
  die 60.000 Zeichen, die der Shim durchlässt (sechs Marken: rund 53.000). Dann fehlen der Aufgabe Kandidaten. Bei sechs Marken
  Schluss machen.
- **„Achtung: seit … keine Suche abgeschlossen“** auf der Seite: Seit mehr als 15 Stunden ist kein Lauf zu Ende gegangen. Den
  letzten Lauf der Aufgabe in der App ansehen.
- **„Die Datenablage ist beschädigt und wurde beiseitegelegt.“** Der Dienst konnte `zustand.json` nicht lesen und hat sie in
  `vorbilder-daten/zustand.json.beschaedigt-<Zeitpunkt>` umbenannt. Bis jemand entscheidet, lehnt er jeden Aufruf ab, auch
  nach einem Neustart, und auf jeder Seite steht oben „Achtung: Die Datenablage ist beschädigt. …“. Der Hinweis verschwindet
  von selbst, sobald die Ablage wieder lädt. Lässt sich die Datei nicht umbenennen (etwa weil `vorbilder-daten` nicht
  schreibbar ist), heißt der Satz **„Die Datenablage ist beschädigt und ließ sich nicht beiseitelegen.“**: `zustand.json` bleibt
  dann liegen, sonst gilt dasselbe, und jeder Aufruf versucht es erneut. Erst Besitzer und Rechte von `vorbilder-daten`
  prüfen (uid 1000, 0700). Es gibt zwei Wege, beide bei gestopptem Dienst
  (`docker compose --profile vorbilder stop rowboat-vorbilder`, danach `start` statt `stop`):
  - **Zurücklegen:** die Datei reparieren oder eine heile Kopie nehmen und als `vorbilder-daten/zustand.json` ablegen
    (uid 1000, 0600). Nummern und Auswahl bleiben.
  - **Wegräumen und neu anfangen:** Alle Funde sind weg, und **die Nummern beginnen wieder bei 1**. Deshalb muss auch der
    Ordner `Auswahl` geleert werden, sonst gälte eine alte Auswahl für einen neuen Fund mit derselben Nummer. Offene
    Auswahlen vorher notieren. Die Befehle verschieben nur, sie löschen nichts:

```sh
cd ~/rowboat-headless
alt=vorbilder-daten/alt-$(date -u +%Y%m%d-%H%M%S)
mkdir "$alt" && mv vorbilder-daten/zustand.json.beschaedigt-* "$alt"/
[ ! -d ~/rowboat-data/knowledge/Vorbilder/Auswahl ] || mv ~/rowboat-data/knowledge/Vorbilder/Auswahl "$alt"/
```

In beiden Fällen gilt: Beiseitegelegte Dateien (`zustand.json.beschaedigt-*` und die Ordner `alt-*`) enthalten Angaben von YouTube,
und niemand räumt sie auf. **Spätestens 30 Tage nach dem Schaden von Hand löschen.** Solange keine heile `zustand.json` daliegt, ist
das Löschen von `zustand.json.beschaedigt-*` zugleich der Neuanfang von oben, also auch dann `Auswahl` leeren. **Solange die
Ablage beschädigt ist, bleiben auch die alten Seiten mit fremden Videodaten stehen** (Titel, Kanäle, Zahlen; ebenso in der Kopie
am PC), denn der Dienst schreibt sie erst neu, wenn die Ablage wieder lädt. Die Löschfrist aus dem Entwurf (Angaben von YouTube
höchstens 30 Tage) muss dann von Hand eingehalten werden: Ist die Ablage 28 Tage nach dem letzten gelungenen Lauf noch nicht heil,
die Seiten `knowledge/Vorbilder/*.md` am Mini-PC löschen; der Wissens-Spiegel löscht sie am PC.

### Marke entfernen oder umbenennen

Heißt nur der Firmenordner anders, genügt der neue Name rechts vom `=` in `vorbilder.env`; der Kurzname und alle Funde bleiben. Fällt
eine Marke weg oder bekommt sie einen neuen Kurznamen, räumt der Dienst ihre Seite nicht weg. Ein neuer Kurzname beginnt leer und
wieder bei Nummer 1. Reihenfolge:

1. Im Chat jede offene Auswahl der Marke zurücknehmen („doch nicht Nummer 12“). Danach kennt der Dienst den Kurznamen nicht mehr,
   und eine ausgewählte Nummer läuft nie ab. Übernommenes läuft von selbst ab.
2. `vorbilder.env` ändern und den Dienst neu anlegen: `docker compose --profile vorbilder up -d rowboat-vorbilder`. Steht der
   alte Kurzname auch in `VORBILDER_ERKLAER`, dort ebenfalls ändern oder streichen; sonst startet der Dienst nicht.
3. Seite und Auswahldateien am Mini-PC von Hand löschen; der Wissens-Spiegel löscht sie am PC mit:

```sh
kurz=radhaus                                         # der alte Kurzname
cd ~/rowboat-data/knowledge/Vorbilder && ls -d "$kurz".md Auswahl/"$kurz"-[0-9]*.json    # erst ansehen
rm -f -- "$kurz".md Auswahl/"$kurz"-[0-9]*.json
```

Vorschläge der alten Marke löscht der Dienst in seiner Datenablage nach 28 Tagen.

### Aufgabe abgeschaltet

Ohne Läufe frischt niemand die Zahlen auf, und ausgewählte Funde laufen nicht ab. Bleibt die Aufgabe länger aus, deshalb auch den
Dienst anhalten (`docker compose --profile vorbilder stop rowboat-vorbilder`) und 28 Tage nach dem letzten Lauf die Seiten und die
Ablage löschen. Nummern und Auswahl sind dann weg, offene Auswahlen vorher notieren:

```sh
rm -rf -- ~/rowboat-data/knowledge/Vorbilder/* ~/rowboat-headless/vorbilder-daten/*
```

Die beiden Ordner selbst bleiben, sonst startet der Dienst später nicht.

### Rückweg

1. Die Aufgabe „Vorbilder-Suche“ in der App abschalten.
2. Den Eintrag `rowboat-vorbilder` aus `~/rowboat-data/config/mcp.json` nehmen und den Ordner
   `~/rowboat-data/skills/vorbilder/` entfernen.
3. `docker compose --profile vorbilder stop rowboat-vorbilder && docker compose --profile vorbilder rm -f rowboat-vorbilder`

Seiten, Auswahl, Datenablage und Schlüsseldateien bleiben liegen, bis der Betreiber sie löscht. Ohne den Dienst räumt niemand
mehr auf: Angaben von YouTube dürfen höchstens 30 Tage alt werden. Bleibt der Dienst aus, 28 Tage nach dem letzten Lauf Seiten und
Ablage löschen wie unter „Aufgabe abgeschaltet“. Die anderen Dienste sind vom Rückweg nicht betroffen.

## Zahlen-Tafel `rowboat-zahlen`

Zweck: Aufrufe, Likes und Kommentare eigener YouTube-Videos stündlich in eine Seite schreiben. Ein festes Programm
(`vorbilder/youtube_zahlen.py`) fragt die offizielle YouTube-Schnittstelle, rechnet das Delta und schreibt `index.md` ganz neu.
Kein Modell, kein Browser am PC, kein Tageslimit des Abos. Ein Lauf braucht zwei Abrufe von YouTube (Videos und Kanal).

Der Dienst ersetzt eine Hintergrund-Aufgabe, die dieselben Zahlen über den Browser am PC las: Dort musste jemand am PC bestätigen,
die Zahl fehlte oft im gelesenen Text, und das Speichern hing am Modell.

### Einrichten (auf der VM, nur mit Betreiber-OK)

1. Übertragen am PC: `bauen.ps1 -NurVorbilder` (legt auch `~/rowboat-headless/zahlen-daten` an).
2. `~/rowboat-headless/zahlen-daten/liste.json` anlegen:

   ```json
   {"titel": "Zahlen meiner Videos", "videos": [{"id": "aaaaaaaaaa1", "name": "Rad im Winter"}]}
   ```

   `id` sind die elf Zeichen hinter `watch?v=`. Die Datei wird bei jedem Lauf neu gelesen, Änderungen brauchen keinen Neustart.
3. Ordner der Seite in `~/rowboat-headless/.env` eintragen: `ZAHLEN_SEITE_ORDNER=/home/debian/rowboat-data/bg-tasks/<aufgabe>`.
   Die Seite steht dann dort, wo die Aufgabe sie bisher hatte.
4. Die alte Hintergrund-Aufgabe in der App abschalten, sonst schreiben zwei in dieselbe Datei. Die bisherige `index.md` sichern.
   Die Aufgabe nicht löschen: Ihr Ordner ist der Ort der Seite.
5. `docker compose --profile zahlen up -d --build rowboat-zahlen`, dann `docker compose --profile zahlen logs rowboat-zahlen`:
   „Seite geschrieben, Abruf gelungen“.

Frühere Werte mitnehmen: vor dem ersten Start `zahlen-daten/verlauf.json` anlegen. `zeit` ist der alte Abruf in UTC:

```json
{"videos": {"aaaaaaaaaa1": {"zeit": "2026-12-24T14:17:00Z", "aufrufe": 8, "likes": 0, "kommentare": null, "delta": null,
                            "tage": {"2026-12-24": 8}}}}
```

### Verhalten

- Störung bei YouTube: Die Zahlen bleiben stehen, der Grund steht mit Uhrzeit über der Tabelle. Der nächste Lauf versucht es neu.
- Angaben von YouTube werden höchstens 30 Tage alt; Älteres fällt bei jedem Lauf weg. Bleibt der Dienst länger aus, Seite und
  `verlauf.json` spätestens nach 30 Tagen von Hand löschen.
- Ist `liste.json` unbrauchbar, bleibt die Seite unverändert, und im Protokoll steht, was fehlt.

### Rückweg

`docker compose --profile zahlen rm -sf rowboat-zahlen`, gesicherte `index.md` zurücklegen, Aufgabe in der App wieder einschalten.
Andere Dienste sind nicht betroffen.
