# Aufträge-Tafel und Projekte ausrollen (A1 + A2)

Was dazukommt:

- **Migration `103_auftragsbuch_tafel_projekte.sql`** (Schema `auftrag`): Spalten `projekt` und `lead_ref`,
  Absender und Empfänger `hand`, Arten `projekt` und `aufgabe` (nur bei `hand`), Lese-Funktionen `tafel` und
  `k1_tafel`, Schreib-Funktionen von Hand `hand_projekt_anlegen`, `hand_aufgabe_anlegen`, `hand_stand` und die Rolle
  `auftraege_tafel` (`NOLOGIN`). Keine neue Tabelle. Kein Bote und kein Agent holt Zeilen von `hand` ab.
- **Dienst `auftragsbuch`** (`tafel.py`): die Wege `GET /tafel`, `POST /tafel/projekt`, `POST /tafel/aufgabe`,
  `POST /tafel/stand` mit einem **eigenen** Schlüssel. Ohne `AUFTRAGSBUCH_TAFEL_SCHLUESSEL_HASH_FILE` gibt es sie
  nicht; das MCP und sein Schlüssel bleiben, wie sie sind.
- **App** (voice, Zweig `cc/auftraege-tafel`): Reiter „Aufträge“ mit den Ansichten „Tafel“ und „Projekte“; liest
  `AUFTRAGSBUCH_TAFEL_URL` und `AUFTRAGSBUCH_TAFEL_SCHLUESSEL` aus der Root-`.env` des PC.

Regeln wie in `ausrollen.md`: Jeder Schritt, der etwas ändert, trägt **Eigenes Ja des Betreibers:** und braucht sein
eigenes Ja. Vorher Claim im WORKBOARD und in `002_Koordination_Live.md` (Mini-PC, Supabase, Schema `auftrag`, Dienst
`auftragsbuch`, App), sofort committen. Platzhalter, `<psql>`, `<mini-pc>` und `<ZWEIG-CHECKOUT>` wie in
`ausrollen.md`. Voraussetzung: `096` bis `101` sind eingespielt, der Dienst läuft (Stufe 2) und ist über den
bestehenden Netzweg auf Port 8172 vom PC erreichbar.

## Stufe T1: Migration `103` einspielen

1. **Standard-Rechte prüfen:** `printf '%s\n' '\ddp' | <psql>` auf dem Mini-PC; wie bei `100`. Dieser Schritt liest
   nur und ändert nichts.
2. **Sicherung** des Schemas `auftrag`:
   `docker exec <db-container> pg_dump -U supabase_admin -d <db-name> -n auftrag > ~/backups/auftrag-vor-103-<datum>.sql`.
   Vom Ja zur Probe (Schritt 3) mit abgedeckt; dieses Ja wird darum vor der Sicherung eingeholt.
3. **Eigenes Ja des Betreibers:** Probe-Lauf auf der echten Datenbank, `103` und `verify_103` in **einer**
   Transaktion mit `ROLLBACK`, am PC im `<ZWEIG-CHECKOUT>`:
   `python -m spaces.marketing.scripts.migration_probe spaces/marketing/db/103_auftragsbuch_tafel_projekte.sql spaces/marketing/db/verify_103.sql`.
   Erwartung: `PROBE OK (zurueckgerollt)`. Für ihre Dauer hält sie eine ausschließende Sperre auf
   `auftrag.auftraege` (`lock_timeout` 5 s). `verify_103` legt einen Auftrag von `sales` an; liegt Sales an dem Tag
   nahe an seiner Grenze, scheitert die Probe aus fremdem Grund, dann später wiederholen.
4. **Eigenes Ja des Betreibers:** `103` einspielen:
   `ssh <mini-pc> '<psql>' < spaces/marketing/db/103_auftragsbuch_tafel_projekte.sql`.
5. **Prüfen:** `printf '%s\n' "SELECT rolcanlogin FROM pg_roles WHERE rolname = 'auftraege_tafel';" | <psql>` liefert
   `f`; `printf '%s\n' "SELECT count(*) FROM auftrag.auftraege WHERE von = 'hand';" | <psql>` liefert `0`. Der Bote
   und der Rowboat-Abholer laufen weiter, ihr Herzschlag ist frisch. Dieser Schritt liest nur und ändert nichts.

**Rückweg** (rein additiv, darum genügt meist, die Wege nicht einzuschalten):

- **Eigenes Ja des Betreibers:** Rechte entziehen:
  `printf '%s\n' 'REVOKE EXECUTE ON FUNCTION auftrag.tafel(int), auftrag.k1_tafel(int), auftrag.hand_projekt_anlegen(text, text, text, text, date, text), auftrag.hand_aufgabe_anlegen(uuid, text, text, date), auftrag.hand_stand(uuid, text, text) FROM auftraege_tafel; REVOKE USAGE ON SCHEMA auftrag FROM auftraege_tafel;' | <psql>`.
  Spalten, CHECK-Regeln und Zeilen von Hand bleiben; sie stören keinen anderen Weg.

## Stufe T2: Dienst mit den Wegen der Tafel

1. **Eigenes Ja des Betreibers:** Bau-Ordner auf dem Mini-PC mit dem Stand des Zweigs füllen, wie `ausrollen.md`
   Stufe 2, Schritt 1 (`git archive <commit> spaces/__init__.py spaces/auftragsbuch spaces/_contract | ssh … tar -x`).
2. **Eigenes Ja des Betreibers:** Die Anmelde-Rolle des Dienstes wird Mitglied von `auftraege_tafel`:
   `printf '%s\n' 'GRANT auftraege_tafel TO auftragsbuch_dienst;' | <psql>`. Danach darf der Dienst die fünf
   Funktionen aus `103`, sonst nichts Neues.
3. **Eigenes Ja des Betreibers:** Schlüssel der Tafel. Er entsteht am PC, auf den Mini-PC kommt nur sein Hash; er
   muss ein **anderer** sein als der Schlüssel des MCP (sonst startet der Dienst nicht). In Git Bash am PC:
   `TAFEL=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')`, dann
   `printf '%s' "$TAFEL" | python -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.read().strip().encode()).hexdigest())' | ssh <mini-pc> 'umask 077; cat > ~/auftragsbuch-build/spaces/auftragsbuch/laufzeit/tafel-schluessel-hash'`.
   Die Shell bleibt bis Stufe T3 offen.
4. **Eigenes Ja des Betreibers:** Image bauen und den Dienst neu starten, im Ordner des Dienstes:
   `AUFTRAGSBUCH_TAG=<Git-Kurz-SHA> docker compose -f docker-compose.yml -f docker-compose.tafel.yml build auftragsbuch`,
   dann `AUFTRAGSBUCH_TAG=<Git-Kurz-SHA> docker compose -f docker-compose.yml -f docker-compose.tafel.yml up -d --no-deps auftragsbuch`.
   Der Rowboat-Abholer wird nicht neu gestartet. Kurze Pause des MCP für das Gehirn (Sekunden).
5. **Rauchprobe auf dem Mini-PC:** `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8172/tafel` liefert
   `401`; `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8172/gesund` liefert `200`; die Logs nennen je
   Aufruf nur `tafel=<weg> ergebnis=<…> dauer_ms=<…>`. Dieser Schritt liest nur und ändert nichts.

**Rückweg:**

- **Eigenes Ja des Betreibers:** den Dienst ohne den Zusatz neu starten:
  `AUFTRAGSBUCH_TAG=<laufender Tag> docker compose up -d --no-deps auftragsbuch` (nur `docker-compose.yml`); die
  Wege sind dann weg (404). Danach `rm laufzeit/tafel-schluessel-hash` und
  `printf '%s\n' 'REVOKE auftraege_tafel FROM auftragsbuch_dienst;' | <psql>` (je eigenes Ja).

## Stufe T3: App am PC

1. **Eigenes Ja des Betreibers:** Adresse und Schlüssel in die Root-`.env` des PC, in der Shell aus T2, Schritt 3:
   `printf 'AUFTRAGSBUCH_TAFEL_URL=%s\nAUFTRAGSBUCH_TAFEL_SCHLUESSEL=%s\n' 'https://<name-des-mini-pc-im-privaten-netz>:8172/' "$TAFEL" | "<PFAD-ZUR-VENV>/Scripts/python.exe" "<ZWEIG-CHECKOUT>/spaces/auftragsbuch/deploy/pc_env_setzen.py" "<PFAD-ZUM-AEUSSEREN-REPO>/.env"`,
   danach `unset TAFEL`. Die Adresse ist die Basis des Dienstes **ohne** `/mcp`, mit Schrägstrich am Ende.
2. **Eigenes Ja des Betreibers:** voice-Zweig `cc/auftraege-tafel` in den Betriebs-Checkout der App bringen (Merge
   und Pin wie üblich) und die App neu starten.
3. **Prüfen in der App:** Reiter „Aufträge“ → „Tafel“ zeigt fünf Spalten mit den Aufträgen des Auftragsbuchs und den
   K1-Aufträgen (Quelle „K1“). Ohne die zwei Werte steht dort ruhig „Auftragsbuch nicht eingerichtet.“; bei einem
   falschen Schlüssel „Der Schlüssel für das Auftragsbuch passt nicht.“ Dann unter „Projekte“ ein Probeprojekt
   anlegen, einen Teilauftrag dazu, ihn auf „Erledigt“ setzen; Fortschritt und Zeitleiste ändern sich. Das
   Probeprojekt danach „Abbrechen“ (es bleibt als Zeile stehen; löschen gibt es von Hand nicht).

**Rückweg:** `pc_env_setzen.py … --entfernen AUFTRAGSBUCH_TAFEL_URL AUFTRAGSBUCH_TAFEL_SCHLUESSEL` (eigenes Ja); die
App zeigt dann wieder „Auftragsbuch nicht eingerichtet.“, die übrigen Ansichten des Reiters bleiben.

## Offen / später

- Node in der App prüft das Zertifikat des Dienstes mit seiner eigenen Liste; scheitert der Abruf in T3 mit
  „Auftragsbuch nicht erreichbar.“, zuerst das prüfen (die Brücke brauchte dafür `AUFTRAGSBUCH_CA_DATEI`).
- Teilaufträge entstehen nur von Hand. Aus dem Chat (C4) und das Abarbeiten durch Agenten (A5) kommen später; kein
  Weg hier gibt frei oder sendet.
- `lead_ref` ist ein freier Verweis (Name oder Kennung aus Sales); die Verknüpfung mit den Kontakten in sales-claw
  kommt mit A3/A4.
