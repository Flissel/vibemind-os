# Werkbank im Selbstlauf — Liste fürs Ausrollen

Stand: 2026-12-10. Gebaut sind nur drei Zweige. Nichts ist zusammengeführt, nichts gepusht, nichts neu gestartet,
keine echte Datenbank angefasst.

Spec: `docs/superpowers/specs/2026-12-10-werkbank-selbstlauf-design.md` (Abschnitt 7).
Plan: `docs/superpowers/plans/2026-12-10-werkbank-selbstlauf.md`.

## Die drei Zweige

| Repo | Zweig | Basis | Kopf |
|---|---|---|---|
| vibemind-os | `cc/werkbank-selbstlauf` | `ebef1a99` (origin/master) | `0eda4adb` (vor diesem Dokument) |
| sales-claw | `cc/werkbank-selbstlauf` | `a8cac2f` (origin/feat/stufe-1-fundament) | `2f30da6` |
| App (VibeMind-VoiceDialog) | `cc/werkbank-selbstlauf` | `68befff` (origin/main) | `619258a` |

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen
einen Schritt, nicht für den nächsten. Auf der echten Datenbank wird zuerst nur mit ROLLBACK geprobt. Eingespielt
wird erst nach einem eigenen Ja zum Einspielen, nicht schon nach dem Ja zur Probe.

## 1. Testergebnis (Schlusslauf 10.12., verglichen mit der Ausgangslage vom selben Tag)

| Suite | Ausgangslage | Jetzt | Unterschied |
|---|---|---|---|
| Marketing + Rowboat-Dienst (`spaces/marketing/tests`, `spaces/marketing/workers/tests`, `spaces/rowboat/tests/test_auftraege_server.py`, ohne Browser-Tests, mit Wegwerf-Postgres 16) | 1 rot, 5365 grün, 4 übersprungen | 1 rot, 5482 grün, 4 übersprungen | keine neuen Roten; 117 Tests mehr |
| Rowboat, ganzer Ordner `spaces/rowboat/tests` | nicht gemessen | 2 rot, 1467 grün, 7 übersprungen | beide Rote schon auf der Basis da (siehe unten) |
| Sales, ganze Suite (Wegwerf-Datenbank im Testcontainer) | 31 rot, 9091 grün, 72 übersprungen | 35 rot, 9024 grün, 72 übersprungen | keine neuen Roten (siehe unten) |
| App (`external-spaces.test.js`, `rowboat-link-reiter.test.js`) | 113 grün | 116 grün | 3 Tests mehr |

Erklärungen:

- **Marketing, die eine Rote:** `test_cockpit_contract.py::test_marketing_cockpit_contract_is_evidence_classified_and_inventory_backed`.
  Schon auf der Basis rot. Der Vertrag erwartet nur die Migrationen 001 bis 062.
- **Rowboat, die zwei Roten:** `test_agenten_verzeichnis.py` (zwei Tests). Grund: Für den Space `musik` fehlt
  eine deutsche Rolle in `ROLLEN`. Der Space liegt schon auf der Basis, dieser Zweig berührt ihn nicht.
- **Sales:** Wie in der Ausgangslage sind 25 Tests rot, weil die `deploy/*.sh` im Windows-Arbeitsbaum CRLF-Zeilenenden
  haben. Im Linux-CI sind sie grün. Dazu kamen im Gesamtlauf 10 Rote mit „Cannot allocate memory“ über den
  Docker-Bind-Mount. Das sind 4 in `test_smoke_herzschlag.py`, je 1 in `test_kalender_paket.py`,
  `test_kalender_verbinden_schema.py`, `test_post_werkzeuge.py` und `test_termine_eigen.py` und 3 in
  `test_server_als_main.py`. Dazu ging `test_stt_anbinden.py::test_runbook_abschnitt` im Gesamtlauf schief. Alle
  diese Dateien liefen danach allein: 86 grün, 5 übersprungen. Rot blieb nur der bekannte CRLF-Fall
  `test_stt_anbinden.py::test_skript_hat_gueltige_bash_syntax`. Weniger grüne Tests als vorher, weil die alte
  Werkbank-Seite in Sales samt ihrer drei Testdateien entfernt ist.
- **Grenzen geprüft:** `git diff --name-only ebef1a99..HEAD` in vibemind-os nennt weder `api/video.py`,
  `api/server.py`, `chat/` noch `api/chat_lesen.py`.

## 2. Schritte

Die Reihenfolge ist Pflicht. Grund: Die neue Marketing-API braucht die Migration 112. Ohne sie antwortet sie mit
503 bei Öffnen, eigenem Text, Nochmal und Neu bauen. Die Liste der Nachholung muss man ansehen, bevor Sales neu
startet.

Wo was läuft:
- **PC, zwei Betriebs-Checkouts von vibemind-os** (beide stehen ohne Zweig, „detached“):
  - `Vibemind_V1/vibemind-os`: Marketing. Daraus laufen Marketing-API, Werkbank-Arbeiter, Higgsfield-Arbeiter und
    Shim, und von hier läuft das Skript aus Schritt 5. Nachziehen wie bisher: vorher `git status` und
    `git diff --stat HEAD <neuer Stand>` lesen, dann nur `spaces/marketing` auf den neuen master-Stand bringen
    (Muster: Betriebs-Commit „spaces/marketing auf master …“). Fremde, noch nicht ausgelieferte Arbeit auf master
    nicht mitnehmen.
  - `ClaudeWork/vibemind-betrieb`: Rowboat. Aus diesem Checkout baut `bauen.ps1` (Vorgabe von `-Quelle` ist dessen
    `spaces/rowboat/rowboat/apps/x`). `-NurAuftraege` nimmt den Ordner `auftraege/` neben dem Skript. Darum
    `bauen.ps1` immer aus diesem Checkout aufrufen, nachdem dort `spaces/rowboat` auf den neuen Stand gebracht ist
    (vor 3c und noch einmal vor Schritt 7).
- **VM auf dem Mini-PC:** die echte Datenbank, Sales (Checkout `~/sales-claw` auf dem Zweig
  `feat/stufe-1-fundament`), die zweite Marketing-API (`marketing-api.service`, schlanker vibemind-os-Checkout), der
  Werkbank-Bote (`marketing-werkbank-bote.service`) und der Rowboat-Server samt Dienst `auftraege`
  (`~/rowboat-headless`).
- Sales-Befehle unten gelten im Verzeichnis `~/sales-claw` auf der VM, mit
  `C="docker compose -f docker-compose.yml -f docker-compose.fenster.yml"` wie im Sales-Runbook. Das gilt für den
  Basis-Laden. Weitere Läden siehe 3f.

### Schritt 1 — Zweige zusammenführen (braucht eigenes Ja)

- Vorher im WORKBOARD claimen. Prüfen, dass die Migrationsnummer 112 noch frei ist. 111 hat `cc-messbarkeit`.
- vibemind-os: `cc/werkbank-selbstlauf` nach `master`.
- sales-claw: `cc/werkbank-selbstlauf` nach `feat/stufe-1-fundament`. Danach den Pin `spaces/sales-claw` in
  vibemind-os auf diesen Stand setzen.
- App: `cc/werkbank-selbstlauf` nach `main`. Danach den Pin `voice` in vibemind-os setzen.
- Im äußeren Repo den Pin `vibemind-os` nachziehen. Einen Pin `voice` hat das äußere Repo nicht.
- Beim Zusammenführen: `test_kein_video_py_server_py` in `spaces/marketing/tests/test_migration_112.py` vergleicht
  gegen `ebef1a99`. Wenn die Änderungen von `cc-messbarkeit` an `api/video.py` und `api/server.py` im selben Stand
  sind, wird er rot. Dann die Basis im Test anpassen oder den Test streichen. Er bewacht nur diesen Zweig.
- Danach die drei Suiten noch einmal laufen lassen (Befehle wie in Abschnitt 1).
- **Noch nicht pushen.** Gepusht wird erst nach Schritt 2, und nur auf `origin`. Grund: Die VM holt Marketing und
  Sales von GitHub. Vor 112 darf dort kein neuer Marketing-Stand ankommen.
- **Bis Schritt 3e kein `deploy/update.sh`** und kein Start von `sales-update.service`, auch nicht als Auftrag über
  den Sales-Bot. `update.sh` holt den neuen Sales-Stand, startet die Dienste neu und ruft dabei auch
  `marketing-aktualisieren.sh` auf. Das würde die Reihenfolge unten überspringen.
- **Achtung Rowboat:** Mit dem Zusammenführen liegt die von Hand geänderte Fähigkeit (`skill.ts`) auf `master`.
  Bis Schritt 7 darum kein volles `bauen.ps1` (nur `-NurAuftraege`, das baut nichts mit npm) und kein Bau der
  Rowboat-App aus dem Betriebs-Checkout. Die Übertragung in den Fork bleibt bewusst in Schritt 7. Vorher ändert sie
  nichts am Betrieb, und die Fähigkeit soll erst gelten, wenn Sales neu läuft.
- **Rückweg:** Vor dem Push genügt es, die Merge-Commits lokal mit `git revert -m 1` zurückzunehmen und die Pins
  auf den alten Stand zu setzen. Nach dem Push dasselbe, dann die Reverts pushen. Nie Force-Push. Solange nichts
  neu gestartet ist, ändert das Zusammenführen allein am Betrieb nichts.

### Schritt 2 — Migration 112 (zwei Ja: eins für die Probe, eins fürs Einspielen)

- Gearbeitet wird vom PC aus, im lokalen Checkout, in dem Schritt 1 master zusammengeführt hat. Die
  Betriebs-Checkouts haben die Datei 112 noch nicht, sie ist ja noch nicht gepusht. Die Skripte erreichen die
  Datenbank über `spaces/marketing/sync/_db.py`. Vorher prüfen, dass `SUPABASE_SSH_HOST` und
  `SUPABASE_DB_CONTAINER` gesetzt sind. Die `.env` des äußeren Repos liest `_db.py` nur, wenn der Checkout darin
  liegt. Sonst die beiden Werte in der Umgebung setzen. Nur dann geht es per SSH an die echte Datenbank auf der VM.
  Fehlt `SUPABASE_SSH_HOST`, trifft das Skript die lokale Datenbank am PC, und die ist nicht die Quelle der Wahrheit.
- Vorher die heutigen Fassungen der sieben Funktionen sichern, die 112 ersetzt. Das geht mit `pg_get_functiondef`,
  nur lesend, in eine Datei außerhalb des Repos:
  `marketing.video_entscheiden`, `marketing.video_fertig_setzen`, `marketing._video_werk_json`,
  `auftrag.sales_stand_setzen`, `auftrag.stand_setzen`, `auftrag.ablaufen`, `auftrag._vergeben`.
- Probe mit ROLLBACK auf der echten Datenbank:
  `python -m spaces.marketing.scripts.migration_probe spaces/marketing/db/112_video_selbstlauf.sql spaces/marketing/db/verify_112.sql`
  Am Ende muss `PROBE OK (zurueckgerollt)` stehen.
- Nur `verify_112` nutzen. `verify_099`, `verify_102` und `verify_106` schlagen nach 112 fehl, weil sie den alten
  Endstand `erzeugt` erwarten. Das ist kein Fehler der Migration.
- Einspielen wie 110: eine Transaktion, `lock_timeout` 5 s, wiederholbar. 112 kommt nach 110 und hängt nicht von
  111 ab.
- **Regel ab jetzt: 096, 098, 099, 101 und 102 nie erneut einspielen ohne danach 112.**
- Neu mit 112 (Abschlussprüfung): Ein offener Video-Auftrag läuft nicht mehr ab. Er wartet auf den Arbeiter, auch
  wenn der lange aus war, und bekommt beim Vergeben eine neue Frist von 120 Minuten. `in_arbeit` läuft weiter nach
  Fristende ab. Reels sind unverändert. Video-Aufträge, die vor 112 schon abgelaufen sind, bleiben abgelaufen.
- Danach (eigenes Ja) pushen, nur auf `origin`, in dieser Reihenfolge: erst die Teil-Repos, dann wer sie pinnt.
  1. sales-claw `feat/stufe-1-fundament` und App `main` (VibeMind-VoiceDialog).
  2. vibemind-os `master`, darin die Pins `spaces/sales-claw` und `voice`.
  3. Zuletzt das äußere Repo mit dem Pin `vibemind-os`.
  So zeigt nie ein Pin auf einen Stand, den GitHub noch nicht hat.
- **Rückweg:** Die gesicherten sieben Fassungen wieder einspielen. Die neuen Spalten und Funktionen bleiben und
  stören den alten Code nicht. Werke, die schon im neuen Ablauf ein Rohvideo haben, stehen dann auf `werkbank`.
  Der alte Code reicht sie nicht weiter, sie von Hand prüfen. Nur zusammen mit dem Rückweg von Schritt 3 sinnvoll.

### Schritt 3 — Neustarts (je Dienst ein eigenes Ja, in dieser Reihenfolge)

**3a Marketing-API am PC und auf der VM.** Nur nach Schritt 2.
- PC: `spaces/marketing` in `Vibemind_V1/vibemind-os` auf den neuen Stand bringen (siehe „Wo was läuft“), den
  laufenden API-Prozess beenden und neu starten.
  `marketing-dienste-starten.ps1` startet nur fehlende Dienste.
- VM: `bash ~/sales-claw/deploy/marketing-aktualisieren.sh`. Das Skript zieht den schlanken Checkout nach und
  startet `marketing-api` selbst neu, wenn sich unter `spaces/marketing` etwas geändert hat. Ein eigener Neustart
  ist dann nicht nötig.
- Prüfen: Die Prüfseite eines Werks öffnet sich ohne 503.
- **Rückweg:** voriger Stand, Dienst neu starten. Mit 112 in der Datenbank bleibt ein neues Rohvideo dann auf
  `werkbank` liegen. Darum gehört der Rückweg von Schritt 2 dazu.

**3b Werkbank-Arbeiter am PC.** Erst nach 3a, denn er ruft die neue Route `selbst`.
- Der Arbeiter läuft nur am PC (Port 8155), auf der VM gibt es keinen Arbeiter-Dienst. Die Spec sagt „Arbeiter am
  PC und auf dem Mini-PC“. Gemeint ist dort die API auf beiden Rechnern, den Arbeiter gibt es nur einmal.
- Neu starten, prüfen mit `/healthz` auf Port 8155.
- `WERKBANK_HF_UEBERGAENGE` wirkt nicht mehr. Higgsfield ist im Arbeiter fest aus.
- **Rückweg:** voriger Stand, neu starten.

**3c Rowboat-Dienst `auftraege` auf der VM.** Vor Sales, denn der neue Dienst versteht die alte Antwort
`vorbereitet` und die neue `angelegt`. Der alte Dienst versteht `angelegt` nicht. Er sagt dann „unerwartet“,
obwohl der Auftrag schon angelegt ist.
- `~/rowboat-headless/auftraege/` ist eine Kopie. Zuerst am PC `spaces/rowboat` in `ClaudeWork/vibemind-betrieb`
  auf den neuen master-Stand bringen, wie bei Marketing. Vorher `git status` und
  `git diff --stat HEAD <neuer Stand> -- spaces/rowboat` lesen. Enthält der Unterschied unter
  `spaces/rowboat/deploy/headless/auftraege/` mehr als die Änderungen dieses Zweigs, liegt dort fremde, noch nicht
  ausgelieferte Arbeit. Dann nicht übertragen, sondern erst mit deren Besitzer klären. Dann aus diesem Checkout
  übertragen:
  `pwsh -File spaces/rowboat/deploy/headless/bauen.ps1 -NurAuftraege`. Das kopiert nur den Dienst, `compose.yml`,
  `.dockerignore` und `mcp-eintrag.json` auf die VM und baut nichts mit npm. Die Rowboat-App selbst wird hier
  nicht gebaut (das kommt in Schritt 7).
- Auf der VM in `~/rowboat-headless/auftraege.env` die Zeile `MARKETING_ANZEIGE_URL=` setzen. Der Wert ist derselbe
  wie in Sales (siehe 3d). Die Datei enthält kein Geheimnis. `bauen.ps1` legt sie nie an und ändert sie nie.
- Auf der VM: `cd ~/rowboat-headless && docker compose --profile auftraege up -d --build rowboat-auftraege`.
- Prüfen auf der VM: `curl -s http://127.0.0.1:8156/health` meldet `{"status":"ok"}`.
- **Rückweg:** `spaces/rowboat` in `vibemind-betrieb` auf den vorigen Stand, `bauen.ps1 -NurAuftraege`, dann
  derselbe `up`-Befehl. Die neue Env-Zeile darf stehen bleiben.

**3d Vor dem Sales-Neustart, auf der VM: prüfen und Liste ansehen (nur lesen und bauen).**
- `MARKETING_ANZEIGE_URL` in `~/sales-claw/.env` eintragen. Der Wert ist der Ursprung (Schema, Host, Port, kein
  Pfad) von `MARKETING_UI_URL` in der App. Ohne den Wert fehlen die Links in den Meldungen. Dann steht nur „in
  Marketing“ da.
- Prüfen, dass die Tabelle `video_uebergabe` im Schema des Auftrag-Boten (`SALES_DB_SCHEMA`) da ist und die Rolle
  aus `SALES_DB_URL` (üblich `sales_app`) lesen, anlegen und ändern darf, zum Beispiel mit
  `select to_regclass('<schema>.video_uebergabe')` und
  `has_table_privilege('sales_app', '<schema>.video_uebergabe', 'select, insert, update')`.
  Fehlt sie, wird der Herzschlag des Boten rot. Dann zuerst `db/video-uebergabe.sql` für dieses Schema einspielen
  (eigenes Ja).
- **Werkbank-Bote (`marketing-werkbank-bote.service`) läuft weiter.** Im Selbstlauf entscheidet der neue Arbeiter
  (3b) jeden Vorschlag in jedem Takt selbst. Darum hat der Bote nichts Wartendes mehr zu posten (Spec, Nicht-Ziele).
  Seine alten Vorschläge in Rowboat tragen einen Link auf Sales `/marketing/werkbank/v/...` (`werkbank_bote.py:74`).
  Diese Seite gibt es nach dem Sales-Neustart nicht mehr (404). Entscheidet der Arbeiter eine Zeile selbst, steht
  sie auf `angenommen` (112). Der Bote hakt sie im nächsten Durchgang ab. Im Durchgang danach hat ihr offener
  Vorschlag keine lebende Zeile mehr, und der Bote zieht ihn zurück (`werkbank_bote.py:248`). Schon früher
  angenommene Einträge in der Rowboat-Liste werden nur abgehakt und behalten ihren toten Link. Das schadet nicht.
  Darum den Boten nicht stoppen, er räumt so auf.
  Prüfen: In Rowboat stehen einige Minuten nach 3b keine offenen Vorschläge mit `/marketing/werkbank/v/` mehr.
  Stehen noch welche, dem Betreiber nennen und von Hand verwerfen. Ein kurzes Fenster bleibt: Wird eine Zeile
  zwischen zwei Takten des Arbeiters wartend, kann der Bote sie noch posten. Der Arbeiter entscheidet sie im
  nächsten Takt, und der Bote räumt sie danach ab. Ob der Bote später ganz abgeschaltet wird, ist ein Folgepunkt.
- Den neuen Sales-Stand holen, auf dem Zweig bleiben, nie „detached“ auschecken (`update.sh` braucht den Zweig).
  Vorher den alten Stand notieren: `git -C ~/sales-claw rev-parse HEAD`. Dann `git -C ~/sales-claw fetch origin`
  und `git -C ~/sales-claw merge --ff-only origin/feat/stufe-1-fundament`. Die laufenden Container ändern sich
  dadurch nicht.
- Erst das alte Abbild für den Rückweg markieren:
  `docker tag sales-claw-sales-mcp:local sales-claw-sales-mcp:vor-selbstlauf`
- Dann das neue Abbild gedeckelt bauen: `bash deploy/bau-gedeckelt.sh`. Nie `$C build` und nie BuildKit ohne
  Deckel. Ein Bau genügt, alle Sales-Dienste unten nutzen dieses Abbild. Die laufenden Container behalten das alte.
- **Liste der Nachholung zeigen (Schritt 4a)** in einem Einmal-Container mit dem neuen Abbild:
  `$C run --rm --no-deps sales-mcp python uebergaben_nachholen.py` (ohne `--ausfuehren`, ändert nichts).
- **Videos, die schon bei Sales liegen, ansehen:** Am PC (nach 3a) die Liste aus Schritt 5 lesen, ohne
  `--ausfuehren`: `python -m spaces.marketing.scripts.werkbank_hf_abschalten`. Unten stehen „nur zur Kenntnis“ die
  Video-Aufträge in `erzeugt` und `wartet_freigabe`. Aus jedem davon macht der Auftrag-Bote nach dem Sales-Neustart
  (3e) Kanal-Entwürfe, ohne dass jemand in Marketing „Fertig, an Sales“ gedrückt hat. Gesendet wird nichts ohne
  „Senden“ in Sales. Die Liste dem Betreiber zeigen. Will er eins davon nicht, verwirft er dessen Entwürfe in Sales.
  Dann endet der Auftrag als abgebrochen.
- Warum vorher: Im ersten Takt nach dem Neustart bestätigt der Auftrag-Bote selbst alle offenen Übergaben, die
  jünger als 24 Stunden sind. Stehen dort zwei oder mehr, verbraucht er damit die Tagesgrenze von 2 Videos je
  Laden. Was er an der Grenze nicht schafft, bleibt offen und wird am nächsten Tag Auftrag.
- **Rückweg:** Es wurde nur gelesen und gebaut. `docker tag sales-claw-sales-mcp:vor-selbstlauf
  sales-claw-sales-mcp:local`, auf den notierten alten Stand zurück, die `.env`-Zeile wieder entfernen.

**3e Sales-Container auf der VM (Basis-Laden).** Nie ein nacktes `$C up -d`: Es würde `sales-auto` starten (zweiter
Antwortweg neben dem Cron-Job, siehe `deploy/update.sh`) und auch Dienste wie `auftrag-abholer`, die bewusst nicht
laufen. Darum nur namentlich, und nur, was vorher lief:
- Laufende Dienste am Containernamen erkennen, nicht über `$C ps`: `docker ps --format '{{.Names}}'`. Sonst fehlen
  Dienste hinter einem Profil, etwa `sales-post-mcp` (Profil `besitzer`). Der Containername ist
  `<LADEN_PRAEFIX>-<Dienst ohne „sales-“>`, im Basis-Laden also zum Beispiel `sales-mcp`, `sales-post-mcp`,
  `sales-freigabe-bote`, `sales-auftrag-bote` (so wie `containername` in `update.sh`).
- Davon alle mit dem Abbild `sales-claw-sales-mcp:local` neu erstellen, außer `sales-ui` und nie `sales-auto`.
  Das Abbild nutzen `sales-mcp`, `sales-dispatch`, `sales-inbox`, `sales-mail`, `sales-telegram`,
  `sales-linkedin`, `sales-kanaele`, `sales-kalender`, `sales-termine`, `sales-post`, `sales-post-mcp`,
  `freigabe-bote`, `auftrag-bote` und `auftrag-abholer`. Befehl mit den Dienstnamen (nicht den Containernamen):
  `$C up -d --no-deps --no-build <die laufenden Dienste aus dieser Liste>`. Ist `sales-post-mcp` dabei, steht das
  Profil vor `up`: `$C --profile besitzer up -d --no-deps --no-build sales-post-mcp …`.
- `auftrag-bote` und `freigabe-bote` gehören dazu. Der Auftrag-Bote macht aus dem Video die Kanal-Entwürfe und holt
  offene Übergaben nach. Lief er vorher nicht, ist sein erster Start eine eigene Entscheidung (eigenes Ja).
- `sales-ui` nur über `bash deploy/sales-ui-neu.sh`. Sonst verliert sie das Netz zum Portal-Fenster.
- **Danach das Gateway neu starten:** Ein Neustart von `sales-mcp` trennt still die MCP-Verbindung des Gateways
  (`update.sh`, Flag `GATEWAY_NEU`). Lief `sales-claw`, dann `docker restart sales-claw` und etwa 30 Sekunden warten.
- **Und das Gateway des Besitzer-Chats (eigenes Ja):** `sales-besitzer-claw` hält MCP-Verbindungen zu `sales-mcp`
  und `sales-post-mcp` (`deploy/post-besitzer-anbinden.sh`). Lief es, dann nach dem Neuerstellen der beiden
  `docker restart sales-besitzer-claw`, etwa 30 Sekunden warten, danach `sudo -n /usr/local/sbin/sperren-pruefen`
  (wie im Sales-Runbook). Läuft es, prüft `smoke.sh` die WhatsApp-Sitzung dort statt bei `sales-claw`.
- Erst dann prüfen: `bash deploy/smoke.sh`, Herzschlag des Auftrag-Boten grün,
  `sudo -n /usr/local/sbin/sperren-pruefen` grün.
- Statt dieser Handgriffe ginge auch `bash deploy/update.sh` (holt den Stand, baut, startet nur, was lief, startet
  das Gateway neu, prüft, baut bei Rot zurück). Es ruft aber am Ende auch `marketing-aktualisieren.sh` auf und baut
  ohne `bau-gedeckelt.sh`. Weil sich `docker-compose.yml` geändert hat, baut es außerdem `openwa` neu, startet es neu
  und wartet bis zu 4 Minuten auf die WhatsApp-Sitzung. Darum hier die Handgriffe.
- **Rückweg:** `docker tag sales-claw-sales-mcp:vor-selbstlauf sales-claw-sales-mcp:local`, in `~/sales-claw`
  auf den notierten alten Stand zurück (auf dem Zweig bleiben, kein Force-Push), dieselben Dienste
  mit `$C up -d --no-deps --no-build …` (mit `--profile besitzer` für `sales-post-mcp`) und `sales-ui-neu.sh` neu
  erstellen, dann wieder `docker restart sales-claw` und, wenn es lief, `docker restart sales-besitzer-claw` (eigenes
  Ja), 30 Sekunden warten und `deploy/smoke.sh`. Aufträge, die der Bote schon angelegt hat, bleiben echt.

**3f Weitere Läden.** `update.sh` behandelt jede Datei `deploy/laeden/*.env` (außer `beispiel.env`) als eigenen
Laden. Auf der VM nachsehen: `ls ~/sales-claw/deploy/laeden/`. Im Repo liegt nur `beispiel.env`.
- Gibt es weitere Läden, für jeden prüfen, ob er Video-Übergaben nutzt: Gibt es `video_uebergabe` in seinem Schema
  und stehen dort Zeilen? Übergaben aus Rowboat kommen nur bei dem Laden an, auf den der Dienst `auftraege` zeigt.
- Für jeden Laden, der sie nutzt: `MARKETING_ANZEIGE_URL` in seiner `.env`-Datei, die Liste der Nachholung und den
  Neustart wie in 3d und 3e. Dabei überall `docker compose -f docker-compose.yml --env-file deploy/laeden/<laden>.env`
  statt `$C`, nie mit `docker-compose.fenster.yml`. Für `sales-ui` gilt `sales-ui-neu.sh` nur im Basis-Laden. In
  anderen Läden `up -d --no-deps --no-build sales-ui` mit derselben `--env-file`.
- Läden ohne Video-Übergaben bekommen den neuen Code trotzdem (gleiches Abbild). Ihre Dienste neu erstellen, sobald
  der Basis-Laden grün ist. Eigenes Ja je Laden.

### Schritt 4 — Nachholung offener Übergaben (braucht eigenes Ja)

- 4a: Liste ansehen. Das geschieht schon in 3d, vor dem Sales-Neustart. Darin steht die alte Übergabe `826f7730`,
  wenn sie offen oder abgelaufen und jünger als 14 Tage ist.
- 4b: Auf Ja im laufenden Sales-Container auf der VM:
  `docker exec sales-mcp python uebergaben_nachholen.py --ausfuehren` (Basis-Laden; der Container heißt
  `<LADEN_PRAEFIX>-mcp`). Das holt abgelaufene und ältere offene Übergaben der letzten 14 Tage nach, die älteste
  zuerst. Es hält an der Tagesgrenze, bei einer Störung oder bei einem Satz, der am Laden liegt. Der Rest bleibt
  liegen. Am nächsten Tag noch einmal aufrufen.
- Die Ausgabe zeigt nur Kurz-ids, Stand und Zeiten, keinen Konzeptinhalt.
- **Rückweg:** keiner. Ein angelegter Auftrag ist echt. Er kostet Modellaufrufe bis zum Rohvideo und geht ohne den
  Knopf „an Sales“ nirgends hin. Nur ein Nein vor 4b verhindert ihn.

### Schritt 5 — Laufende Werke von Higgsfield auf Blende (braucht eigenes Ja)

- Vom PC aus, in `Vibemind_V1/vibemind-os` (nach 3a liegt das Skript dort), mit denselben Datenbank-Einstellungen
  wie in Schritt 2. Dort liest `_db.py` sie aus der `.env` des äußeren Repos.
- Liste (nur ein SELECT): `python -m spaces.marketing.scripts.werkbank_hf_abschalten`
- Auf Ja: `python -m spaces.marketing.scripts.werkbank_hf_abschalten --ausfuehren`. Jedes Werk läuft in einer
  eigenen kurzen Transaktion. Ein Fehler bei einem Werk hält die anderen nicht auf (Rückgabe dann 1).
- Clips im Stand `bestellt` bleiben stehen. Der laufende Higgsfield-Arbeiter gleicht sie ab. Vorgeschlagene Clips
  sind danach verworfen.
- **Rückweg:** keiner vorgesehen. Higgsfield ist im neuen Arbeiter ohnehin aus. Die alten Übergänge stehen nicht
  in der Liste und lassen sich nur von Hand zurücksetzen.

### Schritt 6 — App (braucht eigenes Ja)

- In der `.env` der App `MARKETING_UI_PATHS=/oberflaeche/werkbank` setzen und die App neu laden.
- Prüfen: Ein Werkbank-Link aus Rowboat öffnet sich im Marketing-Reiter.
- **Rückweg:** Zeile entfernen, App neu laden. Der Link öffnet sich dann nicht mehr im Reiter.

### Schritt 7 — Fähigkeit in Rowboat (braucht eigenes Ja)

- Den Abschnitt „Handing over to the Werkbank“ aus
  `spaces/rowboat/rowboat/apps/x/packages/core/src/runtime/assembly/skills/konzept/skill.ts` samt `skill.test.ts`
  und dem neuen Kommentar in `apps/x/packages/shared/src/vertraute-mcp-werkzeuge.ts` in den Fork `Flissel/rowboat`
  übertragen. Basis ist der gepinnte Fork-Stand `411f3760`.
- Im Fork vitest laufen lassen. Hier war das nicht möglich (siehe Abschnitt 5).
- Danach den Pin mit `spaces/rowboat/scripts/sync_desktop.py` auf den neuen Fork-Stand ziehen. **Achtung:** Die drei
  Dateien sind in diesem Zweig von Hand geändert. Das Skript hält dann an („edited by hand since the last sync“).
  Darum die drei Dateien zuerst auf den Pin-Stand zurücksetzen und dann synchronisieren. Der Inhalt kommt über den
  Fork gleich wieder.
- Den neuen Pin pushen (eigenes Ja, Reihenfolge wie in Schritt 2) und `spaces/rowboat` in
  `ClaudeWork/vibemind-betrieb` auf diesen Stand bringen. Erst dann aus diesem Checkout bauen. Alternativ
  `bauen.ps1 -Quelle <Checkout mit dem neuen Pin>/spaces/rowboat/rowboat/apps/x` ausdrücklich angeben.
- Die Rowboat-App am PC und den Rowboat-Server neu bauen und neu starten (`bauen.ps1` ohne `-NurAuftraege`, wie im
  README des Rowboat-Servers).
- Die Fähigkeit und der Dienst nutzen denselben Satz für „angelegt“. `test_satz_angelegt_steht_in_der_faehigkeit`
  wacht darüber.
- **Rückweg:** Pin auf `411f3760` zurück (`sync_desktop.py`), App und Server neu bauen. Die alte Fähigkeit sagt
  dann noch „vorbereitet, in Sales bestätigen“. Das stimmt nach Schritt 3 nicht mehr.

## 3. Offene Entscheidungen für den Betreiber

1. **Tagesbudget:** Die Shim hat für `marketing-werkbank` die Grenze 30 Aufrufe am Tag. Ein erstes Rohvideo mit 15
   Szenen braucht meist 2. Im schlechtesten Fall greift der Deckel je Fassung: `ceil(n/10)*3 + 2 + n`, also 23 bei
   15 Szenen. Verbessern mit k Wunsch-Szenen braucht etwa k Aufrufe. Bleibt es bei 30?
2. **Werkzeug ohne Rückfrage:** `video_auftrag_aus_konzept` steht in den vertrauten Werkzeugen. Der Rowboat-Agent legt
   damit einen echten Auftrag an, ohne zu fragen, auch in einem Hintergrund-Lauf. Schranken sind die Fähigkeit („nur
   auf ausdrücklichen Wunsch“), der Doppelschutz, die Tagesgrenze von 2 je Laden und das Budget. Soll das so
   bleiben?
3. **Tagesgrenze:** Eine Übergabe an der Tagesgrenze wird nicht abgelehnt. Sie bleibt offen und wird am nächsten
   Tag von selbst Auftrag. Ist sie nach 24 Stunden noch an der Grenze, fällt sie heraus. Dann holt sie nur das Skript
   aus Schritt 4 nach (bis 14 Tage).
4. **Größe des Videos:** Auf Kanalwegen gilt für das fertige Werkbank-Video die Grenze des Kanals, höchstens 50 MiB
   (LinkedIn hat keine eigene Grenze und bekommt die 50 MiB). Vorher waren es 200 MiB. Gesenkt in der
   Abschlussprüfung, weil die Versanddienste das Video ganz in den Speicher lesen. Ein langes Video in hoher
   Auflösung kann über 50 MiB liegen. Dann nimmt es kein Kanal, und es geht zurück an die Werkbank. Soll die Grenze
   wieder steigen, muss der Versand erst in Teilen lesen. WhatsApp und Mail bleiben bei 15 MB. YouTube lehnt schon beim Entwurf ab, wenn das Video quer ist
   oder länger als 3 Minuten.
5. **Satz bei vielen offenen Übergaben** (`SATZ_VOLL` in `video_uebergabe.py`) ist neu formuliert: „Es sind schon 5
   Übergaben offen. Sie werden nachgeholt, bitte später noch einmal.“ Früher: „Bitte erst in Sales entscheiden.“
   Diese Seite gibt es nicht mehr. Bitte lesen.

## 4. Abweichungen von der Spec (vom Plan entschieden)

1. Kein Kanal nimmt das Video: Die Migration erlaubt Sales für Videos `erzeugt → werkbank`, aber nur solange nichts
   gesendet ist.
2. Deckel je Fassung `ceil(n/10)*3 + 2 + n` statt ohne `+ n`, weil Wunsch-Szenen einzeln gefragt werden. Gezählt
   wird über `aufrufe - aufrufe_basis`.
3. „Ganz neu“: Die alten Szenen werden als JSON in `video_werke.alte_szenen` gesichert und dann gelöscht. Neue
   Szenen beginnen bei `variante_ab`, damit kein alter Clipname überschrieben wird.
4. Eine Szene mit eigenem Text UND Wunsch in derselben Abgabe lehnt die Seite mit einem Satz ab.
5. Als Anhang ist nur das fertige Werkbank-Video `wb-<8hex>-video-f<n>.mp4` erlaubt, Clips bleiben gesperrt.
   `/medien/datei/` zeigt es nur für einen eigenen Auftrag.
6. Beim Zurück auf `werkbank` bekommen ungesendete Entwürfe den Status „verworfen“ und keinen Auftrag mehr. So
   bleibt der Index je Auftrag und Kanal frei für die nächste Fassung.
7. Ein Video in `wartet_freigabe` ohne Entwürfe (Altbestand) geht nach `erzeugt` statt abgebrochen zu werden. Der
   alte Eingangseintrag wird geschlossen.
8. Sperre „Schon gesendet“: Sales setzt `ergebnis.gesendet = true`, die Marketing-API prüft das vor Öffnen,
   eigenem Text, Nochmal und Neu bauen. Seit der Abschlussprüfung schließt 112 den Wettlauf mit Verbessern und Ganz
   neu: Der Versanddienst ruft nach dem Beanspruchen eines Entwurfs `auftrag.sales_video_senden`. Das sperrt die
   Auftragszeile und setzt `gesendet`, nur wenn der Auftrag auf `wartet_freigabe` steht. Sonst geht nichts hinaus,
   der Entwurf steht mit einem Satz auf „fehlgeschlagen“. Verbessern und Ganz neu sperren dieselbe Zeile, bevor sie
   `gesendet` prüfen. Öffnen, eigener Text und Nochmal prüfen nur in der API. Geht dort doch ein Video in die
   Werkbank, nachdem gesendet wurde, setzt der Auftrag-Bote `werkbank → fertig`, sobald am Auftrag nur noch
   gesendete Entwürfe hängen (112 erlaubt das nur mit `gesendet`). Vorsichtig gewählt: Scheitert ein Versand nach
   der Markierung endgültig, bleibt `gesendet` stehen. Das Video ist dann in Marketing gesperrt, bis der Bote die
   Entwürfe abräumt oder jemand neu freigibt.
9. `MARKETING_ANZEIGE_URL` ist der Ursprung der Marketing-Oberfläche, so wie die App sie öffnet. Sales baut damit den
   Link, der Rowboat-Dienst prüft ihn damit.
10. Offene Video-Aufträge laufen nicht ab (`auftrag.ablaufen`), und `auftrag._vergeben` gibt sie auch nach Fristende
    noch heraus, mit neuer Frist. Ohne das könnte ein Video-Auftrag, der nachts oder beim Nachholen angelegt wird,
    vor dem ersten Takt des Arbeiters verfallen.
11. Die Prüfseite eines Videos ist auch ohne Senden nur noch zum Lesen da, wenn der Auftrag `fertig`, `abgebrochen`,
    `fehler` oder `abgelaufen` ist.

## 5. Nicht ausgeführte Tests

- `skill.test.ts` (vitest): Im Arbeitsbaum gibt es kein `node_modules`. Nur eine Node-Hilfe lief ersatzweise
  (16/16). Der echte Lauf gehört in Schritt 7 in den Fork.
- Browser-Tests der Marketing-Seiten (`-m "not browser"`, 56 abgewählt, darunter
  `test_werkbank_pruefen_browser.py`).
- Die 25 CRLF-Tests in Sales sind unter Windows nicht prüfbar. Dieser Zweig ändert keine `deploy/*.sh`.
- Kein Lauf gegen eine echte Datenbank, kein Modellaufruf, kein echtes Higgsfield, kein Lauf von Anfang bis Ende im
  Betrieb.

## 6. Folgepunkte (nicht in diesem Zweig)

- `test_agenten_verzeichnis`: Rolle für `musik` fehlt (schon auf der Basis rot).
- Sales `server.py`: Späte `import server` in Funktionen laden das Modul beim Aufruf ein zweites Mal (gab es schon
  vorher).
- `video_uebergabe.offene` und `video_uebergabe.verwerfen` nutzen nur noch Tests.
- Rowboat erkennt die Tagesgrenze am genauen Satz von Sales. Besser wäre ein eigenes Feld oder ein Vertragstest.
- Veralteter Kommentar `chat_lesen.py:317` nennt `_uebergabe_karte`. Die Datei gehört einem anderen Claim.
- Das Sales-Werkzeug zum Bearbeiten eines Entwurfs hat beim Medientausch auf LinkedIn noch die Grenze 15 MB.
- Eine Übergabe, die dauerhaft scheitert, hält die Nachholung bis zu 24 Stunden auf.
- Beim Senden liest Sales das Video ganz in den Speicher (bis 50 MiB). Wer die Grenze wieder heben will, braucht
  einen Versand in Teilen (sechs Kanal-Adapter und LinkedIn arbeiten mit den ganzen Bytes).
- Nimmt kein Kanal das Video ein zweites Mal in derselben Fassung, kommt keine neue Meldung von Sales
  (`auftrag_meldung` meldet einmal je Fassung).
- Der Deckel je Fassung kann zu wenig zählen, wenn `api.aufruf` scheitert: Der gescheiterte Aufruf wird nicht
  mitgezählt.
- Eine offene Übergabe an der Tagesgrenze trägt einen Text im Feld `fehler`. Wer `fehler` als „abgelehnt“ liest,
  deutet sie falsch. Die Leser dieses Felds prüfen.
- Marketing-Prüfseite: „Wünsche gespeichert.“ erscheint auch, wenn sich nichts geändert hat.
- Marketing-Übersicht: Der Hinweis „Lange Videos Szene für Szene abnehmen“ passt nicht ganz zum Selbstlauf.
- Die YouTube-Prüfung beim Entwurf (`_kein_short` in Sales `server.py`) liest die Videodatei ganz und bei jeder
  YouTube-Bearbeitung neu.
- Ein Kanal-Entwurf prüft nicht, ob der `wb-`-Dateiname zu einem eigenen Auftrag gehört (war vor diesem Zweig schon
  so).
- `medien_datei` in Sales lädt für jede Ansicht alle Aufträge. Das wird bei vielen Aufträgen langsam.
- Der Werkbank-Bote hat im Selbstlauf nur noch Aufräumarbeit. Ob er abgeschaltet wird, und wie seine alten Links
  auf Sales `/marketing/werkbank/v/` ersetzt werden, ist offen.
