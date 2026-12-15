# Ausroll-Liste Werkbank Ton, Block 1 (15.12.2026)

Zweig `cc/stil-werkbank` im Repo vibemind-os. Diese Liste wird nur gelesen. **Nichts davon ist ausgeführt.**
Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Merge auf master braucht ebenfalls ein eigenes Ja.

## 1. Fester Stand

**Fester Stand: `ac38b227`** auf dem Zweig **`cc/werkbank-ton-block1`**. Er umfasst `33ea11eb` plus die Marken
„Wunsch notiert“ und „Wunsch gespeichert“. Die Koordination hat alles durchgesehen, ihre letzte Durchsicht war am
15.12. um 18:14. Die Stimmwahl ist NICHT enthalten. Der Betreiber hat am 15.12. Variante A gewählt, also ohne Tux.

| Teil | Commits |
|---|---|
| Mandantengrenze der Erklär-Marke, `+fakten` | dbb87783, 81525b74, 55ca2021 |
| Thema an der Wortgrenze | 2b7d18c1 |
| ElevenLabs-Tagesgrenze, keine Ersatzstimme | c3ce3794, 7db9d29f |
| „Nur Ton neu“ behält das Layout (Migration 115) | e7969a29, 6df6f28d, d5c2b922 |
| Aussprache je Firma (Datei, ohne Migration) | ce41e15c, 83ee220e, 5cb701bb |
| Werkbank-Seite: laufende Szene unter dem Video | 33ea11eb |
| Marken „Wunsch notiert“ und „Wunsch gespeichert“ in der Szenenliste | 9f69c70c, ac38b227 |

**Variante:** A, gewählt vom Betreiber am 15.12. um 18:10: nur Block 1, ohne Tux. `cc/tux-bewegt` wird nicht
zusammengeführt. Ist Tux später gewünscht, geht das als eigener Schritt (Patch und Neustart am PC).

- Die Stimmwahl mit Migration 116 baut auf `cc/stil-werkbank` und gehört NICHT dazu. Sie kommt später.
- Alle Änderungen liegen unter `spaces/marketing/`. Neue Abhängigkeiten gibt es nicht.
- Basis ist `58147afa`, das ist der Stand von Welle 1a. Auf genau diesem Stand läuft heute die Marketing-API am Mini-PC.
- Welle 1b und Migration 114 sind NICHT im Zweig. Sie liegen nur auf master, von 4b98f0c3 bis 712e7aa9.

## 2. Weg auf den Mini-PC (ohne 1b und 114)

- **Heute:** `~/marketing-os` steht auf `58147afa`, Branch `master`, sauber.
- **Normaler Weg:** Der Sales-Laden ruft `deploy/marketing-aktualisieren.sh` auf, das `git merge --ff-only origin/master` ausführt. Dieser Weg würde 1b mitnehmen und darf deshalb NICHT benutzt werden.
- **Statt dessen:** Den Checkout direkt auf `ac38b227` stellen, losgelöst vom Branch. Das geht, weil `ac38b227` ein Nachfahre von `58147afa` ist.
- **Folge bis zum Merge:**
  - Der nächste Sales-Lauf von `update.sh` scheitert im Marketing-Teil mit „Not possible to fast-forward“. Das bricht Sales nicht ab, und Marketing bleibt auf `ac38b227`.
  - Bis zum Merge bei Sales-Läufen `MARKETING_OS=` (leer) setzen, damit der Marketing-Teil übersprungen wird.
- **Merge auf master (später, eigenes Ja):** `ac38b227` lässt sich konfliktfrei in `origin/master` (`ac2a1752`) zusammenführen. Geprüft am 15.12. kurz vor 18:14 in einem Wegwerf-Arbeitsbaum. Vor dem Merge erneut prüfen, falls master sich bis dahin bewegt.
  - Danach läge auf master beides: 1b mit 114 und dieser Block.
  - `~/marketing-os` darf dann erst wieder auf master, wenn 114 eingespielt und 1b freigegeben ist.
- **Voller Testlauf auf `ac38b227`** (Koordination, 15.12., fertig 18:18, ganz `spaces/marketing`, mit Wegwerf-Postgres, 5 min 48 s): 8430 grün, 16 rot, 6 übersprungen.
  - Die 16 roten Tests sind dieselben Testnamen in denselben 7 Dateien wie auf `33ea11eb` und auf der Basis `58147afa`: test_abschnitte, test_formular_entwurf, test_gestaltung_pruefen, test_cockpit_contract, tools/test_hand_bridge, tools/test_integrations, tools/test_send_paranoid.
  - Keine dieser Dateien berührt der Block. Er bringt also keinen neuen Fehler.

## 3. Schritte (Reihenfolge Pflicht)

**Vor jedem Schritt:**
- Einen Claim im WORKBOARD eintragen und sofort committen.
- Weil Datenbank und Dienst am Mini-PC maschinenweit sind, auch einen Claim im Vault eintragen (`secondbrain\00_Meta\002_Koordination_Live.md`) und sofort committen.
- Die Koordination führt aus, Schritt für Schritt, nach dem jeweiligen Ja des Betreibers.

### Schritt A: Migration 115 auf der echten Datenbank

- **ERLEDIGT 15.12. 18:39:58** durch die Koordination, Ja des Betreibers 18:38 („Ja, einspielen“).
  - Claim cc-koordination-ton-block1 in WORKBOARD und Vault, 18:39 eingetragen, 18:40 geschlossen.
  - Vorab lesend: Spalte und Funktion fehlten, 72 Szenen alle fertig, keine Sperren, keine lange Transaktion.
  - Eingespielt aus dem Blob `ac38b227`, exit 0. Danach `verify_115 ok`.
  - Lesend danach: `layout_versatz` integer NOT NULL Vorgabe 0, `video_szene_ton_neu(p_szene uuid)` gibt boolean,
    PUBLIC ohne Ausführrecht, 72 Szenen fertig, keine mit Versatz ungleich 0, keine Probe-Reste. Marketing-API
    health 200, `~/marketing-os` unverändert auf `58147afa`, Arbeiter am PC „wartet“.
  - **Stand jetzt:** Spalte und Funktion sind da, der laufende alte Code nutzt sie nicht, also noch keine Wirkung. Schritt B und C brauchen je ein eigenes Ja.
- **Stand vorher:** Probe grün, 15.12. 17:54, von der Koordination mit `verify_115.sql` in einer Transaktion mit ROLLBACK.
- **Befehl** am Mini-PC, SQL über stdin, Muster wie bei den bisherigen Migrationen:
  ```
  git cat-file blob ac38b227:spaces/marketing/db/115_video_ton_neu.sql | tr -d '\r' | ssh offload-vm "docker exec -i debian-supabase-db-1 psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d postgres"
  ```
  Die Datei wird an den Commit gebunden, nicht aus dem Arbeitsbaum gelesen, und ohne Wagenrückläufe übergeben. Der Arbeitsbaum am PC kann CRLF haben und steht nicht auf `ac38b227`. Seit der Probe ist die Datei unverändert.
- **Was er ändert:**
  - Neue Spalte `marketing.video_szenen.layout_versatz`, Vorgabe 0.
  - Neue Funktion `marketing.video_szene_ton_neu(uuid)`.
  - Keine bestehende Funktion wird geändert.
  - `lock_timeout` 5 s: Ist die Tabelle belegt, bricht die Migration ab, statt den Betrieb aufzuhalten.
- **Erfolg:**
  - `COMMIT` ohne Fehler.
  - Danach `verify_115.sql` in einer Transaktion mit ROLLBACK, Ergebnis grün.
  - Nur lesend: Die Spalte existiert, alle Szenen haben `layout_versatz = 0`.
- **Zurück** (erst nachdem API und Arbeiter zurück sind):
  ```
  DROP FUNCTION marketing.video_szene_ton_neu(uuid);
  ALTER TABLE marketing.video_szenen DROP COLUMN layout_versatz;
  ```
  Folge: Szenen, die schon über „Nur Ton neu“ liefen, wechseln beim nächsten Rendern einmal das Layout. Fertige Clips bleiben, wie sie sind.

### Schritt B: Marketing-API am Mini-PC

- **ERLEDIGT 15.12. 18:43:50** durch die Koordination, Ja des Betreibers 18:42 („Ja, umstellen“).
  - Claim cc-koordination-ton-block1-api in WORKBOARD und Vault, 18:43 eingetragen, 18:45 geschlossen. Die Sperre
    gegen `git checkout master` am Mini-PC steht dort weiter.
  - Vorab lesend 18:42: `~/marketing-os` sauber auf `58147afa` (master), Standdatei `58147afa`, API aktiv, 72 Szenen
    fertig, 4 Video-Aufträge in werkbank, 2 in wartet_freigabe, 2 fertig, nichts in Arbeit, kein fremder Claim.
  - 18:43:39 fetch und losgelöster Checkout: FETCH_HEAD `ac38b227`, 27 Dateien gewechselt, alle unter spaces/marketing, Baum sauber.
  - 18:43:50 Neustart marketing-api: health 200, aktiv seit 18:43:51, Standdatei `ac38b227`, kein Traceback und kein 5xx seit dem Start.
  - Routen ohne Schlüssel: `…/szene/1/ton-neu`, `…/aussprache` und `…/aussprache/entfernen` antworten 401, eine erfundene Route 404.
  - Der Arbeiter am PC lief genau in den Neustart: ein Durchlauf „fehler“, dabei einmal 503 auf szene-nehmen in der
    Sekunde des Stopps. Der nächste Durchlauf um 18:44:23 meldete wieder „wartet“, alle Aufrufe 200. Szenen und Aufträge danach unverändert.
  - **Stand jetzt:** der Mischstand unten (neue API, alter Arbeiter). Schritt C braucht ein eigenes Ja.
- **Nicht neu gestartet werden** der marketing-werkbank-bote und die Rowboat-Läufe aus demselben Ordner. Der Bote
  importiert aus dem Paket nur `sync/_db`, das der Block nicht berührt.
- **Befehle** (`~/marketing-os`):
  ```
  git status --porcelain --untracked-files=no   # muss leer sein
  git rev-parse HEAD                             # muss 58147afa… sein
  git fetch --no-recurse-submodules origin cc/werkbank-ton-block1
  git merge-base --is-ancestor 58147afa ac38b227 && git checkout --detach ac38b227
  sudo -n systemctl restart marketing-api
  curl -fsS --max-time 5 http://127.0.0.1:5510/api/health
  git rev-parse HEAD > .git/marketing-api-gestartet
  ```
- **Was er ändert:**
  - Prüfseite mit Kasten der laufenden Szene, Knopf „Nur Ton neu“, Aussprache-Zeile, Hinweise zur Tagesgrenze.
  - Neue Pult-Routen `ton-neu` und `aussprache`, `aussprache/entfernen`.
  - `/arbeit` liefert je Werk das Feld `aussprache`.
  - Aussprache-Dateien entstehen erst beim ersten „Merken“ in `<MARKETING_FIRMEN_ABLAGE>/_aussprache/`. Die Variable ist am laufenden API-Prozess gesetzt, geprüft 15.12.
- **Erfolg:**
  - `systemctl is-active marketing-api` meldet active, die Gesundheitsprobe antwortet mit 200.
  - Eine Prüfseite eines fertigen Videos öffnen: Kasten unter dem Video, die Szene wechselt beim Abspielen.
- **Sperre, solange der Mini-PC losgelöst auf dem Block steht:**
  - Niemand macht dort `git checkout master` mit Vorspulen, auch nicht für Welle 1b.
  - Grund: Das nähme den Block aus der API, während 115 in der Datenbank bleibt.
  - Erst nach dem Merge des Blocks auf master und der Freigabe von 1b und 114 geht es wieder über den normalen Weg.
- **Mischstand:** Die API kommt vor dem Arbeiter. Der alte Arbeiter übergeht das neue Feld `aussprache`, er spricht ohne Firmenliste wie heute. „Nur Ton neu“ wirkt dann schon, nur die Layout-Treue fehlt bis Schritt C.
- **Zurück:**
  ```
  git checkout master                           # lokal 58147afa
  sudo -n systemctl restart marketing-api
  git rev-parse HEAD > .git/marketing-api-gestartet
  ```
  Die Aussprache-Dateien dürfen liegen bleiben, sie stören nicht.

### Schritt C: Arbeiter und Startskript am PC (ein Neustart)

- **ERLEDIGT 15.12. 18:51:59** durch die Koordination, Ja des Betreibers 18:47 („Ja, umstellen“). **Damit ist Block 1 ganz ausgerollt.**
  - Claim cc-koordination-ton-block1-pc in WORKBOARD und Vault, 18:49 eingetragen, 18:53 geschlossen.
  - Vorab 18:48: PC-Betrieb auf `72755b52`, unter spaces/marketing nichts geändert und nichts gestaged, `git apply --check --3way` für `bb6b46c9..ac38b227` (24 Dateien) exit 0.
  - 18:49:27 Patch eingespielt, dreimal „Falling back to direct application“, kein Konflikt. Danach weicht der Stand vom Block nur im Startskript und in `test_starter_sperre.py` ab, wie erwartet.
  - Startskript beim Werkbank-Arbeiter: `WERKBANK_ELEVENLABS_TAG = '100'`, Kommentar „Wert des Betreibers vom 15.12.2026: 100“.
  - Tests im eingespielten Stand: test_starter_sperre, test_dienst_waechter, test_werkbank_arbeiter, test_video_stimme, test_werkbank_api_client, 261 grün.
  - Betriebs-Commit **`cca2991d`** (Elter `72755b52`), 24 Dateien unter spaces/marketing, nur die Patch-Dateien gestaged, nicht gepusht. Die 10 fremden Änderungen im Checkout sind unberührt.
  - Vor dem Neustart 18:51:19: 72 Szenen fertig, keine in einem anderen Stand, Arbeiter „wartet“, kein Render-Prozess. Vier Video-Aufträge im Stand werkbank, aber keiner sprach oder renderte.
  - 18:51:53 beide alten Prozesse per PID beendet, Port 8155 zu. 18:51:59 Start mit `-Nur marketing_werkbank_arbeiter`: „0 liefen, 1 gestartet“.
  - Danach: genau ein Prozess-Paar, `/healthz` auf 8155 „wartet“ (18:52:02, 18:52:34, 18:53:06). Am Prozess TAG 100, STIMME elevenlabs, Stil-Ablage gesetzt. Fehler-Log leer, an der API am Mini-PC seit dem Start nur 200.
  - Der Zähler-Ordner `elevenlabs_tag` entsteht erst mit der ersten gesprochenen Szene.
  - **Nicht geprüft:** ein echter „Nur Ton neu“-Lauf und eine Aussprache-Regel am echten Video. Beides kostet einen ElevenLabs-Aufruf und braucht ein eigenes Ja des Betreibers.
- **PC-Betrieb** (`C:\Users\User\Desktop\Vibemind_V1\vibemind-os`, losgelöster HEAD, kein Zweig) steht heute auf `72755b52`.
  - Unter spaces/marketing entspricht das `bb6b46c9` plus zwei Abweichungen des Betriebs: die Start-Sperre im Startskript (80227cf3, mit `test_starter_sperre.py`) und `MARKETING_STIL_ABLAGE`.
  - Die Abweichungen sind gewollt und kein Fehler. Der Patch passt trotzdem: `git apply --check` für `bb6b46c9..ac38b227` (24 Dateien) lief bei der Koordination am 15.12. um 18:14 sauber durch, auch ohne `--3way`.
  - Fremde Änderungen im Checkout nicht anfassen.
- **Befehle**, wie bei 72755b52:
  ```
  git diff bb6b46c9 ac38b227 -- spaces/marketing > <scratchpad>\block1.patch
  git apply --check --3way <scratchpad>\block1.patch
  git apply --3way <scratchpad>\block1.patch
  ```
  Im Startskript den Wert der Tagesgrenze eintragen: `WERKBANK_ELEVENLABS_TAG = '100'` (beim Werkbank-Arbeiter, Wert vom Betreiber), siehe Punkt 4.
  ```
  git add -- spaces/marketing
  git commit -m "chore(betrieb): spaces/marketing Werkbank Ton Block 1 (cc/werkbank-ton-block1 ac38b227)"
  ```
  Arbeiter neu starten:
  - Prozesse mit `spaces.marketing.workers.werkbank_arbeiter` beenden.
  - Dann `marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter`.
- **Vorher prüfen:** Spricht oder rendert gerade nichts? Das heißt: keine Szene in `wird_erzeugt`, kein Render-Prozess, der Arbeiter meldet „wartet“. Video-Aufträge, die nur im Stand werkbank stehen und auf Durchsicht warten, stören nicht. Sonst warten.
- **Was er ändert:**
  - Mandantengrenze der Erklär-Marke. Startskript und Arbeiter gehen zusammen, weil die Kopplung in beide Richtungen gilt.
  - Tagesgrenze mit Zähler `%LOCALAPPDATA%\VibeMind\elevenlabs_tag\`.
  - Keine Ersatzstimme.
  - Layout-Versatz beim Rendern.
  - Aussprache je Firma beim Sprechen.
  - Thema und Stufe werden an der Wortgrenze gekürzt.
- **Erfolg:**
  - Genau ein Prozess-Paar des Arbeiters läuft, geprüft mit Python psutil.
  - `/healthz` auf Port 8155 meldet „wartet“.
  - Am Prozess gesetzt: `WERKBANK_ERKLAER_MARKEN` (mit 4. Feld), `WERKBANK_ELEVENLABS_TAG`, `MARKETING_STIL_ABLAGE`, `WERKBANK_STIMME`.
- **Ton-Dienst** (:8138): Er läuft am PC heute nicht, geprüft 15.12. Er wird nicht gebraucht, weil der Direktmodus läuft. Startet ihn später jemand, muss er auf demselben Stand sein wie der Arbeiter, weil `/satz` das Feld `aussprache` kennen muss.
- **Zurück:**
  - Den Betriebs-Commit zurücknehmen (`git revert`), damit gilt wieder 72755b52.
  - Den Arbeiter neu starten.
  - Der Zähler-Ordner darf liegen bleiben.

## 4. Was der Betreiber vorher festlegt

- `WERKBANK_ELEVENLABS_TAG`: Höchstzahl der Szenen am Tag über ElevenLabs. **Festgelegt vom Betreiber am 15.12.: 100.**
  - Der Wert steht nur im Startskript des PC-Betriebs. Im Zweig bleibt die Vorgabe im Code bei 40, ohne Eintrag gilt 40.
  - Ein Video mit 8 bis 15 Szenen braucht beim ersten Durchlauf so viele Plätze, wie es Szenen hat, und jedes „Nur Ton neu“ einen weiteren.
- Ob für Schritt B bis zum Merge `MARKETING_OS=` (leer) bei Sales-Läufen gelten soll.

## 5. Prüfung danach

**Ohne bezahlten Aufruf (gleich nach C):**
- Arbeiter: `/healthz` grün, ein Prozess-Paar, die Variablen sind gesetzt (nur ob gesetzt, ohne Werte für Schlüssel).
- Zähler: Der Ordner `elevenlabs_tag` wird beim ersten Sprechen angelegt. Vorher fehlt er, das ist richtig so.
- Prüfseite eines fertigen Videos:
  - Der Kasten folgt beim Abspielen.
  - Ein Klick in der Liste springt.
  - Bei Pause bleibt der Kasten stehen.
  - Die Aussprache-Zeile ist sichtbar.
  - Der Knopf „Nur Ton neu“ zeigt den Kostensatz.
- Aussprache: „Merken“ und danach „Entfernen“ an einem Probe-Wort. Die Datei entsteht und ist danach wieder leer. Es wird nichts gesprochen.
- Mandantengrenze, nur lesend (ohne Auftrag): `stil_mandant` und `fakten_mandant` liefern für ein fremdes Konzept den eigenen Mandanten.

**Erst mit einem bezahlten Aufruf** (ein „Nur Ton neu“ an einer Szene, eigenes Ja, kostet einen ElevenLabs-Aufruf und einen Platz der Tagesgrenze):
- Die Szene spricht neu, Text und Layout bleiben gleich, das Video wird neu zusammengesetzt.
- Eine Zeile `sprechen` erscheint im Zähler, ohne Text.
- Ein eingetragenes Aussprache-Wort klingt wie eingetragen, die Untertitel zeigen das Original.
- Ein zweiter Klick während des Laufs zeigt „läuft schon“ und erzeugt keinen zweiten Auftrag.
