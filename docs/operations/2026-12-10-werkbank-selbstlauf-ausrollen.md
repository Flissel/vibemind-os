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

### Schritt 1 — Zweige zusammenführen (braucht eigenes Ja)

- Vorher im WORKBOARD claimen. Prüfen, dass die Migrationsnummer 112 noch frei ist. 111 hat `cc-messbarkeit`.
- vibemind-os: `cc/werkbank-selbstlauf` nach `master`.
- sales-claw: `cc/werkbank-selbstlauf` nach `feat/stufe-1-fundament`. Danach den Pin `spaces/sales-claw` in
  vibemind-os auf diesen Stand setzen.
- App: `cc/werkbank-selbstlauf` nach `main`. Danach den Pin `voice` in vibemind-os und im äußeren Repo setzen.
  Auch den Pin `vibemind-os` im äußeren Repo nachziehen.
- Beim Zusammenführen: `test_kein_video_py_server_py` in `spaces/marketing/tests/test_migration_112.py` vergleicht
  gegen `ebef1a99`. Wenn die Änderungen von `cc-messbarkeit` an `api/video.py` und `api/server.py` im selben Stand
  sind, wird er rot. Dann die Basis im Test anpassen oder den Test streichen. Er bewacht nur diesen Zweig.
- Danach die drei Suiten noch einmal laufen lassen (Befehle wie in Abschnitt 1).
- **Rückweg:** Die Merge-Commits mit `git revert -m 1` zurücknehmen und die Pins auf den alten Stand setzen. Kein
  Force-Push. Solange nichts neu gestartet ist, ändert das Zusammenführen allein am Betrieb nichts.

### Schritt 2 — Migration 112 (zwei Ja: eins für die Probe, eins fürs Einspielen)

- Vorher die heutigen Fassungen der vier Funktionen sichern, die 112 ersetzt. Das geht mit `pg_get_functiondef`,
  nur lesend, in eine Datei außerhalb des Repos:
  `marketing.video_entscheiden`, `marketing.video_fertig_setzen`, `marketing._video_werk_json`,
  `auftrag.sales_stand_setzen`.
- Probe mit ROLLBACK auf der echten Datenbank, aus vibemind-os:
  `python -m spaces.marketing.scripts.migration_probe spaces/marketing/db/112_video_selbstlauf.sql spaces/marketing/db/verify_112.sql`
  Am Ende muss `PROBE OK (zurueckgerollt)` stehen.
- Nur `verify_112` nutzen. `verify_099`, `verify_102` und `verify_106` schlagen nach 112 fehl, weil sie den alten
  Endstand `erzeugt` erwarten. Das ist kein Fehler der Migration.
- Einspielen wie 110: eine Transaktion, `lock_timeout` 5 s, wiederholbar. 112 kommt nach 110 und hängt nicht von
  111 ab.
- **Regel ab jetzt: 096, 098, 099 und 102 nie erneut einspielen ohne danach 112.**
- **Rückweg:** Die gesicherten vier Fassungen wieder einspielen. Die neuen Spalten und Funktionen bleiben und
  stören den alten Code nicht. Werke, die schon im neuen Ablauf ein Rohvideo haben, stehen dann auf `werkbank`.
  Der alte Code reicht sie nicht weiter, sie von Hand prüfen. Nur zusammen mit dem Rückweg von Schritt 3 sinnvoll.

### Schritt 3 — Neustarts (je Dienst ein eigenes Ja, in dieser Reihenfolge)

**3a Marketing-API am PC und auf dem Mini-PC.** Nur nach Schritt 2.
- PC: Betriebs-Checkout auf den neuen Stand bringen, den laufenden API-Prozess beenden und neu starten.
  `marketing-dienste-starten.ps1` startet nur fehlende Dienste.
- Mini-PC: die zweite Instanz mit `deploy/marketing-aktualisieren.sh` (in sales-claw) auf den neuen Stand bringen,
  dann `marketing-api.service` neu starten.
- Prüfen: Die Prüfseite eines Werks öffnet sich ohne 503.
- **Rückweg:** voriger Stand, Dienst neu starten. Mit 112 in der Datenbank bleibt ein neues Rohvideo dann auf
  `werkbank` liegen. Darum gehört der Rückweg von Schritt 2 dazu.

**3b Werkbank-Arbeiter am PC.** Erst nach 3a, denn er ruft die neue Route `selbst`.
- Neu starten, prüfen mit `/healthz` auf Port 8155.
- `WERKBANK_HF_UEBERGAENGE` wirkt nicht mehr. Higgsfield ist im Arbeiter fest aus.
- **Rückweg:** voriger Stand, neu starten.

**3c Rowboat-Dienst `auftraege`.** Vor Sales, denn der neue Dienst versteht die alte Antwort `vorbereitet` und die
neue `angelegt`. Der alte Dienst versteht `angelegt` nicht. Er sagt dann „unerwartet“, obwohl der Auftrag schon
angelegt ist.
- In `~/rowboat-headless/auftraege.env` die neue Zeile `MARKETING_ANZEIGE_URL=` setzen. Der Wert ist derselbe wie
  in Sales (siehe 3d). Die Datei enthält kein Geheimnis.
- `docker compose --profile auftraege up -d --build rowboat-auftraege`.
- **Rückweg:** voriger Stand und neu bauen. Die neue Env-Zeile darf stehen bleiben.

**3d Vor dem Sales-Neustart: prüfen und Liste ansehen (nur lesen).**
- `MARKETING_ANZEIGE_URL` in die Sales-`.env` eintragen. Der Wert ist der Ursprung (Schema, Host, Port, kein Pfad)
  von `MARKETING_UI_URL` in der App. Ohne den Wert fehlen die Links in den Meldungen. Dann steht nur „in Marketing“
  da.
- Prüfen, dass die Tabelle `video_uebergabe` im Schema des Auftrag-Boten (`SALES_DB_SCHEMA`) da ist und die Rolle
  aus `SALES_DB_URL` (üblich `sales_app`) lesen, anlegen und ändern darf, zum Beispiel mit
  `select to_regclass('<schema>.video_uebergabe')` und
  `has_table_privilege('sales_app', '<schema>.video_uebergabe', 'select, insert, update')`.
  Fehlt sie, wird der Herzschlag des Boten rot. Dann zuerst `db/video-uebergabe.sql` für dieses Schema einspielen
  (eigenes Ja).
- In Rowboat nach alten Vorschlägen des Werkbank-Boten suchen, die einen Link auf `/marketing/werkbank/v/...`
  tragen (`werkbank_bote.py:74`). Diese Seite gibt es in Sales nach dem Neustart nicht mehr (404). Gefundene
  Vorschläge dem Betreiber nennen und verwerfen.
- Neues Sales-Image bauen, noch ohne Neustart: `docker compose build sales-mcp`. Die laufenden Container behalten
  ihr altes Image. Vorher das alte Image für den Rückweg markieren, zum Beispiel
  `docker tag sales-claw-sales-mcp:local sales-claw-sales-mcp:vor-selbstlauf`.
- **Liste der Nachholung zeigen (Schritt 4a)** in einem Einmal-Container mit dem neuen Image:
  `docker compose run --rm --no-deps sales-mcp python uebergaben_nachholen.py` (ohne `--ausfuehren`, ändert
  nichts).
- Warum vorher: Im ersten Takt nach dem Neustart bestätigt der Auftrag-Bote selbst alle offenen Übergaben, die
  jünger als 24 Stunden sind. Stehen dort zwei oder mehr, verbraucht er damit die Tagesgrenze von 2 Videos je
  Laden. Was er an der Grenze nicht schafft, bleibt offen und wird am nächsten Tag Auftrag.
- **Rückweg:** Es wurde nur gelesen und gebaut. Die `.env`-Zeile wieder entfernen.

**3e Sales-Container.** Alle Dienste mit dem Image `sales-claw-sales-mcp:local` (unter anderem `sales-mcp`,
`sales-dispatch`, Kanal- und LinkedIn-Versand, `freigabe-bote`, `auftrag-bote`) und `sales-ui`:
`docker compose up -d`.
- Prüfen: `deploy/smoke.sh`, Herzschlag des Auftrag-Boten grün.
- **Rückweg:** das markierte alte Image zurück auf `sales-claw-sales-mcp:local` taggen, den vorigen Stand
  auschecken und `docker compose up -d`. Aufträge, die der Bote schon angelegt hat, bleiben echt.

### Schritt 4 — Nachholung offener Übergaben (braucht eigenes Ja)

- 4a: Liste ansehen. Das geschieht schon in 3d, vor dem Sales-Neustart. Darin steht die alte Übergabe `826f7730`,
  wenn sie offen oder abgelaufen und jünger als 14 Tage ist.
- 4b: Auf Ja `python uebergaben_nachholen.py --ausfuehren` im laufenden Sales-Container. Das holt abgelaufene und
  ältere offene Übergaben der letzten 14 Tage nach, die älteste zuerst. Es hält an der Tagesgrenze, bei einer
  Störung oder bei einem Satz, der am Laden liegt. Der Rest bleibt liegen. Am nächsten Tag noch einmal aufrufen.
- Die Ausgabe zeigt nur Kurz-ids, Stand und Zeiten, keinen Konzeptinhalt.
- **Rückweg:** keiner. Ein angelegter Auftrag ist echt. Er kostet Modellaufrufe bis zum Rohvideo und geht ohne den
  Knopf „an Sales“ nirgends hin. Nur ein Nein vor 4b verhindert ihn.

### Schritt 5 — Laufende Werke von Higgsfield auf Blende (braucht eigenes Ja)

- Liste aus vibemind-os (nur ein SELECT): `python -m spaces.marketing.scripts.werkbank_hf_abschalten`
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
- Die Rowboat-App am PC und den Rowboat-Server neu bauen und neu starten.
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
4. **Größe des Videos:** Auf Kanalwegen gilt für das fertige Werkbank-Video die Grenze des Kanals, höchstens 200 MiB
   (LinkedIn). WhatsApp und Mail bleiben bei 15 MB. YouTube lehnt schon beim Entwurf ab, wenn das Video quer ist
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
   eigenem Text, Nochmal und Neu bauen. Ein Wettlauf im Sekundenfenster bleibt möglich.
9. `MARKETING_ANZEIGE_URL` ist der Ursprung der Marketing-Oberfläche, so wie die App sie öffnet. Sales baut damit den
   Link, der Rowboat-Dienst prüft ihn damit.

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
- Beim Senden liest Sales das Video ganz in den Speicher (bis 200 MiB).
