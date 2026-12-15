# Ausroll-Liste Stimmwahl, Block 2 (15.12.2026)

Zweig `cc/stil-werkbank` im Repo vibemind-os. Diese Liste wird nur gelesen. **Nichts davon ist ausgeführt.**
Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Merge auf master braucht ebenfalls ein eigenes Ja.

## 1. Fester Stand und Voraussetzung

- **Fester Stand:** `82a9618a` auf `cc/stil-werkbank`. Die Koordination hat ihn am 15.12. um 18:33 durchgesehen, bestanden. Er umfasst Block 1 (`ac38b227`, per Merge `9dd69323`), die
  Stimmwahl mit Migration 116 (`749aa7cb`, `18d7495e`) und die Nacharbeiten N1 und K1 (`82a9618a`).
- **Voraussetzung:** Block 1 ist vollständig ausgerollt (siehe `2026-12-15-werkbank-ton-block1-ausrollen.md`).
  - Migration 115 ist eingespielt (erledigt 15.12. 18:39:58). `verify_116` braucht `video_szene_ton_neu`.
  - Erledigt am 15.12. um 18:51:59: Der Mini-PC steht losgelöst auf `ac38b227`. Der PC-Betrieb trägt den Patch `bb6b46c9..ac38b227` als Betriebs-Commit **`cca2991d`** (Elter `72755b52`).
  - Ausgangsstand am PC für Block 2 ist also `cca2991d`. Der Patch `ac38b227..82a9618a -- spaces/marketing` (21 Dateien) geht dort sauber durch `git apply --check`, auch ohne `--3way`. Geprüft am 15.12. um 18:53 in einem Wegwerf-Arbeitsbaum. Keine der 21 Dateien weicht in `cca2991d` von `ac38b227` ab.
- `82a9618a` ist ein Nachfahre von `ac38b227`. Der losgelöste Checkout am Mini-PC geht also wie in Block 1.
- Alle Änderungen liegen unter `spaces/marketing/`. Neue Abhängigkeiten gibt es nicht.

| Teil | Commits |
|---|---|
| Migration 116: Spalten `stimme_wahl` an Werk und Szene, zwei Setz-Funktionen | 749aa7cb |
| API, Arbeiter, Prüfseite | 18d7495e |
| Wahl immer zurücksetzbar (N1), erst Mandant, dann Name (K1) | `82a9618a` |

## 2. Bedingungen (vor dem ersten Schritt prüfen)

1. **Nur mit dem direkten Weg.** Am PC muss `WERKBANK_STIMME=elevenlabs` gelten.
   - Grund: Der Sprech-Dienst (Port 8138) fällt bei einem Namen ohne Eintrag still auf `standard` zurück.
   - Solange das so ist, wird die Stimmwahl nicht über den Sprech-Dienst ausgerollt.
2. **Dieselbe API für Meldung und Prüfseite.** `MARKETING_BILD_URL` (Arbeiter am PC), `MARKETING_UI_URL` (App am PC)
   und `MARKETING_ANZEIGE_URL` (Sales und Rowboat-Dienst `auftraege` am Mini-PC) müssen auf denselben Host und Port zeigen.
   - Stand 15.12. 18:23: Alle drei zeigen auf die Tailscale-Adresse des Mini-PC, Port 8446. `tailscale serve` leitet
     dort weiter an `127.0.0.1:5510`, die Marketing-API.
   - Die Liste der Namen liegt nur im Speicher der API, an die der Arbeiter meldet. Die Marketing-API am PC (auch 5510)
     bekommt keine Meldung. Öffnet man die Prüfseite dort direkt, gibt es keine Auswahl.
3. **Mindestens zwei Stimmen am PC.** Mit nur einer eingetragenen Stimme zeigt die Seite keine Auswahl.
   - Stimmen trägt nur der Betreiber ein (`TON_ELEVENLABS_STIMMEN`, nur über die App, Klartext ungesehen).
   - Die Liste nennt nur Namen. IDs stehen nie im Code, in Tests oder in dieser Liste.

## 3. Schritte (Reihenfolge Pflicht: 116, API, Arbeiter)

**Vor jedem Schritt:**
- Einen Claim im WORKBOARD eintragen und sofort committen.
- Auch einen Claim im Vault eintragen (`secondbrain\00_Meta\002_Koordination_Live.md`) und sofort committen.
- Die Koordination führt aus, Schritt für Schritt, nach dem jeweiligen Ja des Betreibers.

### Schritt A: Migration 116 auf der echten Datenbank

- **ERLEDIGT 15.12. 19:01:08** durch die Koordination, Ja des Betreibers 19:00 („Ja, einspielen“).
  - Claim cc-koordination-stimmwahl-a in WORKBOARD und Vault, 19:00 eingetragen, 19:01 geschlossen.
  - Vorab lesend 19:00:28: keine Spalte `stimme_wahl`, keine Setz-Funktion, 115 da, 72 Szenen fertig, 8 Werke, keine
    exklusive Sperre, keine lange Transaktion, API health 200 auf `ac38b227`, Arbeiter „wartet“. Der Blob von 116 ist
    in `82a9618a` und `749aa7cb` derselbe (`3baf7723a3`).
  - Probe mit ROLLBACK 19:00:59 über migration_probe: „PROBE OK (zurueckgerollt)“, exit 0, danach nichts übrig.
  - Eingespielt 19:01:08 aus dem Blob, exit 0. Danach `verify_116 ok` aus dem Blob.
  - Lesend danach 19:01:22: `stimme_wahl` text, nullbar, ohne Vorgabe an `video_werke` und `video_szenen`. Beide
    Setz-Funktionen geben boolean, PUBLIC darf sie nicht ausführen. 0 von 8 Werken und 0 von 72 Szenen haben eine
    Wahl, 72 Szenen fertig, Aufträge unverändert, keine Probe-Reste, API health 200 ohne 5xx, Arbeiter „wartet“.
  - **Stand jetzt:** Die Spalten sind leer, der laufende Code nutzt sie nicht, also noch keine Wirkung. Schritt B und C
    brauchen je ein eigenes Ja.
- **Probe auf der echten Datenbank: GRÜN 15.12. 18:40:53** (Koordination, aus ihrem Arbeitsbaum auf `82a9618a`,
  116 plus verify_116 über migration_probe): „PROBE OK (zurueckgerollt)“, exit 0. Lesend danach keine Spalte
  `stimme_wahl`, keine Setz-Funktion, kein Probe-Auftrag übrig. 115 war zu dem Zeitpunkt eingespielt (18:39:58).
- **Probe zuerst** (Koordination, erst nachdem 115 eingespielt ist): `116_video_stimmwahl.sql` und `verify_116.sql`
  in einer Transaktion mit ROLLBACK, mit `spaces/marketing/scripts/migration_probe.py`. Erwartet: „verify_116 ok“ und
  „PROBE OK (zurueckgerollt)“.
- **Befehl** am Mini-PC, an den Commit gebunden und ohne Wagenrückläufe:
  ```
  git cat-file blob 82a9618a:spaces/marketing/db/116_video_stimmwahl.sql | tr -d '\r' | ssh offload-vm "docker exec -i debian-supabase-db-1 psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d postgres"
  ```
  Danach `verify_116.sql` allein laufen lassen, ebenfalls aus dem Blob.
- **Was sie ändert:** Spalten `video_werke.stimme_wahl` und `video_szenen.stimme_wahl` (text, ohne Vorgabe,
  NULL = „wie Firma“ bzw. „wie das Video“). Neue Funktionen `video_werk_stimme_setzen(uuid, text)` und
  `video_szene_stimme_setzen(uuid, text)`. Keine bestehende Funktion wird ersetzt.
- `ADD COLUMN` ohne Vorgabe ändert nur Metadaten, nimmt aber kurz eine exklusive Sperre. `lock_timeout` bricht nach
  5 s ab, dann wiederholen.
- **Erfolg:** `verify_116` meldet ok. In der DB steht keine Szene in `wird_erzeugt`, die hängen bleibt.
- **Mischstand:** Ohne neuen Code bleiben die Spalten leer. Keine Wirkung.

### Schritt B: Marketing-API am Mini-PC

- **ERLEDIGT 15.12. 19:04:15** durch die Koordination, Ja des Betreibers 19:03 („Ja, umstellen“).
  - Claim cc-koordination-stimmwahl-b in WORKBOARD und Vault, um 19:04 eingetragen und geschlossen. Die Sperre gegen
    `git checkout master` steht dort jetzt mit dem neuen Stand.
  - Vorab lesend 19:03:39: `~/marketing-os` sauber auf `ac38b227`, API aktiv, health 200. `ac38b227..82a9618a`
    hat 22 Dateien, davon eine außerhalb von spaces/marketing (die Ausroll-Liste von Block 1). Keine Abhängigkeit ist
    geändert, nichts davon lädt der Bote. 72 Szenen fertig, 116 da, Arbeiter „wartet“.
  - Bedingung 2 von der Koordination geprüft: `MARKETING_BILD_URL` und `MARKETING_UI_URL` (PC) und
    `MARKETING_ANZEIGE_URL` (Mini-PC, auftraege.env und Sales) zeigen auf denselben Host und Port 8446, der am Mini-PC
    auf 5510 führt.
  - 19:04:10 fetch, losgelöster Checkout `82a9618a`, Baum sauber. Neustart: health 200, aktiv seit 19:04:15,
    Standdatei `82a9618a`, kein Traceback und kein 5xx.
  - Routen ohne Schlüssel: `…/stimme`, `…/szene/1/stimme`, `…/szene/1/ton-neu`, `…/aussprache` und
    `arbeiter/stimmen` antworten 401, eine erfundene Route 404.
  - Arbeiter am PC durchgehend „wartet“ (19:03:52, 19:04:24), Fehler-Log leer, an der API nur 200. Szenen und
    Aufträge unverändert, keine Wahl gesetzt.
  - **Stand jetzt:** Mischstand neue API und alter Arbeiter. Es gibt keine Auswahl, weil der alte Arbeiter keine Namen
    meldet. Schritt C braucht ein eigenes Ja.
- Losgelöster Checkout von `~/marketing-os` auf `82a9618a`, wie in Block 1. Die Sperre gegen `git checkout master`
  aus Block 1 gilt weiter.
- Danach die Marketing-API neu starten und die Gesundheitsprobe abwarten.
- **Erfolg:** Gesundheitsprobe 200. Bis der Arbeiter meldet, ist die Namensliste leer, und es gibt keine Auswahl.
- **Mischstand:** Der alte Arbeiter meldet keine Namen. Gewählt werden kann nichts, die Markenstimme spricht wie heute.

### Schritt C: Werkbank-Arbeiter am PC

- **ERLEDIGT 15.12. 19:12:52** durch die Koordination, Ja des Betreibers 19:05 („Ja, mit Tux“). **Damit ist Block 2
  ganz ausgerollt, Tux im selben Neustart.**
  - Claim cc-koordination-stimmwahl-c-tux in WORKBOARD und Vault, 19:06 eingetragen, 19:14 geschlossen.
  - Vorab lesend 19:06: PC-Betrieb `cca2991d`, unter spaces/marketing sauber, 10 fremde Änderungen außerhalb. Der Patch
    hat 21 Dateien, ohne Startskript, `test_starter_sperre.py` und Tux-Dateien. `git apply --check --3way` exit 0.
  - 19:06:37 eingespielt, 0 Konflikte. Tests im Checkout: 1370 grün. Betriebs-Commit **`8d22782f`** (Elter
    `cca2991d`, 21 Dateien). Gegen `82a9618a` weichen nur das Startskript und `test_starter_sperre.py` ab.
  - Tux als eigener Betriebs-Commit **`d6711ded`** (6 Dateien, gleich `49891ae4`). Gemeinsamer Lauf beider Pakete: 1522 grün.
  - Vor dem Neustart (19:11:51, 19:12:40): 72 Szenen fertig, Arbeiter „wartet“, kein Render-Prozess. Altes Paar per PID
    beendet 19:12:41, Start mit `-Nur marketing_werkbank_arbeiter`: „0 liefen, 1 gestartet“, neues Paar seit 19:12:52.
  - Danach: `/healthz` „wartet“ (19:12:55, 19:13:27), Fehler-Log leer, TAG 100, STIMME elevenlabs. `POST
    arbeiter/stimmen` 200 um 19:12:53 und 19:13:25, alle Arbeiter-Wege 200, kein Fehler im API-Log. Keine Wahl
    gesetzt, Aufträge unverändert.
  - **Stand jetzt:** Am PC ist genau eine Stimme eingetragen. Die Auswahl erscheint deshalb noch nicht (Bedingung 3).
    Die zweite Stimme trägt nur der Betreiber ein.
  - **Nicht geprüft:** die Prüfseite selbst (hinter der Anmeldung) und ein echter Lauf mit gewählter Stimme (bezahlter
    Aufruf, eigenes Ja).
- **Neuer Rückweg-Stand am PC:** Code zurück heißt jetzt auf `cca2991d` (vor Block 2) oder, nur ohne Tux, auf `8d22782f`.
- **Vorher prüfen:** Spricht oder rendert gerade nichts? Das heißt: keine Szene in `wird_erzeugt`, kein Render-Prozess, der Arbeiter meldet „wartet“. Video-Aufträge, die nur im Stand werkbank stehen, stören nicht. Sonst warten, wie in Block 1.
- Patch für den PC-Betrieb: `git diff ac38b227 82a9618a -- spaces/marketing`, dann `git apply --3way`, ein
  „chore(betrieb)“-Commit und ein Neustart mit `marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter`.
  Der Patch berührt 21 Dateien unter `spaces/marketing`, weder das Startskript noch `test_starter_sperre.py` und keine
  Datei des Tux-Pakets (Koordination, 15.12.).
- **Reihenfolge mit Tux:** Tux und Block 2 berühren verschiedene Dateien, die Reihenfolge am PC ist frei.
  `git apply --check` wird aber jeweils gegen den dann laufenden Betriebsstand neu gemacht.
- **Erfolg:** Spätestens 30 s nach dem Start steht die Namensliste in der API. Auf der Prüfseite, über die App
  geöffnet, erscheint die Auswahl „Stimme“, sofern Bedingung 3 erfüllt ist.
- **Mischstand:** Arbeiter vor der API ginge auch. Das Melden gibt dann 404 und wird mit einer Logzeile geschluckt.

## 4. Rückweg

1. **Pflicht, in dieser Reihenfolge: erst den Arbeiter anhalten, dann alle Wahlen auf NULL, dann den Code zurück.**
   - Ohne Zurücksetzen übergeht der alte Arbeiter eine gesetzte Wahl und spricht still die Markenstimme.
   - Ohne Anhalten spricht der noch laufende neue Arbeiter wartende Szenen sofort mit der Markenstimme, bevor jemand
     hinsieht.
   ```sql
   BEGIN;
   UPDATE marketing.video_szenen SET stimme_wahl = NULL WHERE stimme_wahl IS NOT NULL;
   UPDATE marketing.video_werke SET stimme_wahl = NULL WHERE stimme_wahl IS NOT NULL;
   COMMIT;
   ```
2. Arbeiter am PC und API am Mini-PC auf `ac38b227` zurück und beide neu starten.
3. **116 zurücknehmen**, erst nach Punkt 2, sonst bekommt die neue API 503 auf den Setz-Routen:
   ```sql
   BEGIN;
   SET LOCAL lock_timeout = '5s';
   DROP FUNCTION IF EXISTS marketing.video_szene_stimme_setzen(uuid, text);
   DROP FUNCTION IF EXISTS marketing.video_werk_stimme_setzen(uuid, text);
   ALTER TABLE marketing.video_szenen DROP COLUMN IF EXISTS stimme_wahl;
   ALTER TABLE marketing.video_werke DROP COLUMN IF EXISTS stimme_wahl;
   COMMIT;
   ```

## 5. Was der Betreiber danach sieht

- Im Kopf der Prüfseite die Auswahl „Stimme“ für das ganze Video, mit „wie Firma“ als leerem Eintrag.
- An jeder Szene eine eigene Auswahl. Der leere Eintrag heißt dort „wie das Video“, sobald das Video eine eigene Wahl hat.
- Die neue Stimme gilt beim nächsten Sprechen. Sie öffnet keine Szene und spricht nichts von selbst.
- Ist eine gewählte Stimme am PC nicht (mehr) eingetragen, wartet die Szene. Das Werk bekommt einmal je Tag den Hinweis
  „Die Stimme ‚name‘ ist am Sprech-Rechner nicht eingetragen. Die Szene wartet.“ Die Wahl lässt sich auf der Seite
  immer zurücksetzen (N1).
- Wartet die Szene mit der kleinsten Nummer, bleiben die späteren Szenen dieses Videos liegen (dieselbe Regel wie 099).
