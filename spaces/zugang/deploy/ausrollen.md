# Zugangsdienst ausrollen

Schrittfolge mit Rückweg. Jeder Schritt, der auf dem Mini-PC, an der Datenbank oder an der Anmeldung der Supabase
etwas ändert, startet oder stoppt, trägt den Marker **Eigenes Ja des Betreibers:** und braucht sein eigenes Ja. Das
gilt auch für jede Aktion des Rückwegs. Ein Ja für eine Stufe oder für einen anderen Schritt gilt nicht. Reine Lese-
und Prüfschritte tragen keinen Marker; sie sagen das mit dem Satz „Dieser Schritt liest nur und ändert nichts.“
Zwei Schritte gibt niemand aus der Hand: Sie tragen den Marker **Diesen Schritt führt der Betreiber selbst aus:**,
weil dabei ein Schlüssel abgelegt wird oder ein Einladungs-Link erscheint.

Das Repo ist öffentlich: Diese Anleitung nennt keine Adressen, Namen, Kennungen oder Schlüssel; sie stehen nur auf den
Rechnern selbst. Platzhalter stehen in `<…>`. Schlüssel und Passwörter stehen nie als Argument auf einer
Kommandozeile, nie in einer Ausgabe und in keinem Log.

Beteiligte Orte:

- **Mini-PC** (kleiner Server): Supabase (Anmeldung und PostgreSQL), später der Dienst. Der Dienst wird in einem
  eigenen Ordner `~/zugang-build` gebaut; alle Befehle dieser Anleitung für den Mini-PC laufen in
  `~/zugang-build/spaces/zugang`. Andere Checkouts auf dem Mini-PC werden nicht angefasst.
- **PC** (Desktop): nur für das Übertragen des Codes und die Rauchprobe über das private Netz.
- Der Weg PC → Mini-PC ist ein privates Netz: `tailscale serve` veröffentlicht den Dienst als https auf Port 8173
  („tailnet only“), mit Weiterleitung auf `http://127.0.0.1:8173`, wie beim Auftragsbuch auf 8172.

Platzhalter:

- `<mini-pc>`: ssh-Ziel des Mini-PC; `<name-des-mini-pc-im-tailnet>`: sein Name im Tailnet, klein geschrieben.
- `<commit>`: der Commit von vibemind-os, der ausgerollt wird; `<Git-Kurz-SHA>` ist seine Kurzform.
- `<ZWEIG-CHECKOUT>`: ein Checkout von vibemind-os am PC auf `<commit>`, nicht der Betriebs-Checkout.
- `<db-container>`, `<db-name>`: dieselben Werte wie `ZUGANG_DB_CONTAINER` und `ZUGANG_DB_NAME` in
  `laufzeit/werte.env`. `<psql>` steht für
  `docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>` auf dem Mini-PC; SQL
  kommt immer über stdin.
- `<rest-container>`: der Container der Daten-Schnittstelle der Supabase (`docker ps` zeigt ihn).
- `<supabase-ordner>`: der Ordner der Supabase auf dem Mini-PC, in dem ihre `.env` liegt.

Compose liest `ZUGANG_TAG` bei **jedem** Befehl; ohne Wert bricht schon `down` ab. Darum steht vor jedem
Compose-Befehl die Zuweisung `ZUGANG_TAG=<Tag>`: bei `build` und `up` der neue Tag (`<Git-Kurz-SHA>`), sonst der
laufende (`docker ps --filter name=zugang --format '{{.Image}}'` zeigt ihn).

Vorab, für alle Stufen: Claim in `002_Koordination_Live.md` (Mini-PC, Supabase, Schema `zugang`, Port 8173) und im
`WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim nichts anfassen und nachfragen.

## Stufe 1: Prüfen, Code übertragen, Probe gegen die Anmeldung

1. **Port frei?** Auf dem Mini-PC: `ss -ltnH 'sport = :8173'` gibt nichts aus. Lauscht dort schon etwas, anhalten.
   Dieser Schritt liest nur und ändert nichts.
2. **Schema noch nicht da?** `printf '%s\n' "SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'zugang';" | <psql>`
   liefert `0`. Dieser Schritt liest nur und ändert nichts.
3. **Daten-Schnittstelle:**
   `docker inspect <rest-container> --format '{{range .Config.Env}}{{println .}}{{end}}' | grep '^PGRST_DB_SCHEMAS='`
   nennt `zugang` nicht, und das bleibt so. (Im Container selbst gibt es kein `printenv`; der Befehl zeigt nur diese
   eine Zeile.) Dieser Schritt liest nur und ändert nichts.
4. **Rechte des allgemeinen Schlüssels zählen:**
   `printf '%s\n' "SELECT privilege_type, count(*) FROM information_schema.role_table_grants WHERE grantee = 'anon' AND table_schema = 'public' GROUP BY 1 ORDER BY 1;" | <psql>`.
   Das Ergebnis notieren. Stehen dort Schreibrechte, bestätigt das, warum die App sich über diesen Dienst anmeldet
   und den allgemeinen Schlüssel nicht bekommt; aufgeräumt wird das getrennt. Dieser Schritt liest nur und ändert
   nichts.
5. **Eigenes Ja des Betreibers:** Code auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang | ssh <mini-pc> 'mkdir -p ~/zugang-build && tar -x -C ~/zugang-build'`.
   Das legt nur den Ordner `~/zugang-build` an oder überschreibt darin die Dateien des Dienstes; `laufzeit/` ist nicht
   Teil des Archivs und bleibt.
6. **Eigenes Ja des Betreibers:** Einstellungen anlegen, auf dem Mini-PC:
   `( umask 077; mkdir -p laufzeit; cp -n deploy/werte.beispiel.env laufzeit/werte.env; printf 'ZUGANG_UID=%s\nZUGANG_GID=%s\n' "$(id -u)" "$(id -g)" > .env )`,
   dann in `laufzeit/werte.env` jeden Platzhalter ersetzen. Die Zeile `ZUGANG_AUSSTELLER` bleibt bis Schritt 9 mit
   `#` auskommentiert, `ZUGANG_BETREIBER` bleibt bis Stufe 4 leer. `ZUGANG_OEFFENTLICHE_ADRESSE` ist
   `https://<name-des-mini-pc-im-tailnet>:8173`.
7. **Diesen Schritt führt der Betreiber selbst aus:** den Verwaltungs-Schlüssel der Supabase ablegen, auf dem Mini-PC:
   `( umask 077; grep -m1 '^<NAME-DES-SCHLUESSELS>=' <supabase-ordner>/.env | cut -d= -f2- > laufzeit/supabase-schluessel )`.
   `<NAME-DES-SCHLUESSELS>` ist der Name der Zeile mit dem Verwaltungs-Schlüssel in der `.env` der Supabase (üblich
   `SERVICE_ROLE_KEY`, je nach Aufstellung auch `SUPABASE_SERVICE_ROLE_KEY`; nur die Namen zeigt
   `grep -oE '^[A-Z_]*SERVICE[A-Z_]*=' <supabase-ordner>/.env`). Der Wert geht durch die Pipe in die Datei und erscheint
   nirgends. Danach zeigt
   `stat -c '%a %s' laufzeit/supabase-schluessel` den Modus `600` und eine Größe über null.
8. **Eigenes Ja des Betreibers:** Abbild bauen, auf dem Mini-PC, während dort nichts anderes baut:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose build zugang`. Das legt nur das Abbild `zugang/dienst:<Git-Kurz-SHA>` an.
9. **Eigenes Ja des Betreibers:** Probe gegen die Anmeldung der Supabase. Sie legt ein Wegwerf-Konto an, meldet es
   an, prüft die Unterschrift, erneuert, meldet ab und löscht das Konto wieder, auch nach einem Fehler:
   `docker run --rm --network host --user "$(id -u):$(id -g)" --env-file laufzeit/werte.env -v "$PWD/laufzeit/supabase-schluessel:/run/secrets/s:ro" zugang/dienst:<Git-Kurz-SHA> python -m spaces.zugang.deploy.supabase_probe /run/secrets/s --aussteller-zeigen`.
   Erwartung: `alg` ist `ES256`, alle Felder mit `_ok` und `konto_geloescht` sind `true`, `fehler` ist leer. Sonst
   anhalten und nichts weiter ausrollen; steht `konto_geloescht` auf `false`, das Konto mit der Adresse `probe-…` in
   der Verwaltung der Supabase von Hand löschen. Lehnt die Supabase die Adresse der Probe ab, den Lauf mit
   `-e ZUGANG_PROBE_DOMAIN=<eigene-domain>` wiederholen (eigenes Ja). Die letzte Zeile der Ausgabe nennt den
   Aussteller: diesen Wert in `laufzeit/werte.env` bei `ZUGANG_AUSSTELLER` eintragen und das `#` entfernen.

## Stufe 2: Datenbank

Das Schema ist rein zusätzlich: fünf neue Tabellen in einem neuen Schema und eine neue Rolle. Bestehende Tabellen,
Rechte und Rollen ändert es nicht; eine Sicherung fremder Schemas ist darum nicht Teil dieser Stufe.

1. **Eigenes Ja des Betreibers:** Probe-Lauf auf der echten Datenbank, in **einer** Transaktion mit `ROLLBACK`, auf
   dem Mini-PC:
   `( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/001_zugang.sql; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, letzte Zeile `ROLLBACK`. Er hinterlässt nichts und sperrt keine bestehende Tabelle. Bei
   einem Fehler: anhalten, nichts einspielen.
2. **Eigenes Ja des Betreibers:** `db/001_zugang.sql` einspielen, auf dem Mini-PC: `<psql> < db/001_zugang.sql`.
3. **Rechte prüfen:**
   `printf '%s\n' "SELECT grantee, string_agg(DISTINCT privilege_type, ',') FROM information_schema.role_table_grants WHERE table_schema = 'zugang' GROUP BY 1 ORDER BY 1;" | <psql>`
   zeigt keine Zeile für `anon`, `authenticated` oder `PUBLIC`, und für `zugang_dienst` genau
   `DELETE,INSERT,SELECT,UPDATE`. Steht dort mehr, den Rückweg dieser Stufe gehen und klären. Dieser Schritt liest
   nur und ändert nichts.
4. **Eigenes Ja des Betreibers:** Datenbank-Zugang des Dienstes, auf dem Mini-PC: `bash deploy/db_zugang.sh`. Das
   erlaubt der Rolle `zugang_dienst` die Anmeldung, setzt ihr ein frisch erzeugtes Passwort und schreibt
   `laufzeit/dsn` (Modus 600). Das Passwort erscheint nirgends.
5. **Eigenes Ja des Betreibers:** Probe des Speichers auf der echten Datenbank. Sie spielt jede Abfrage des Dienstes
   in einer eigenen Probe-Organisation durch und löscht sie wieder, auch nach einem Fehler:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps zugang python -m spaces.zugang.deploy.speicher_probe`.
   Erwartung: nur Zeilen mit `ok`. Bei `FEHLER`: anhalten, den Dienst nicht starten. Nennt die Ausgabe
   `aufraeumen` als Fehler, die Organisation mit dem Kurznamen `probe-…` von Hand löschen
   (`DELETE FROM zugang.organisation WHERE kurzname LIKE 'probe-%'`, eigenes Ja).

## Stufe 3: Dienst starten und erreichbar machen

1. **Eigenes Ja des Betreibers:** Dienst starten, auf dem Mini-PC:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang`. Das startet nur den Container `zugang`.
2. **Läuft er?** `ZUGANG_TAG=<Git-Kurz-SHA> docker compose ps zugang` zeigt `healthy`, und
   `docker exec -e ZUGANG_ADRESSE=http://127.0.0.1:8173 zugang python -m spaces.zugang.deploy.rauchprobe` zeigt nur
   Zeilen mit `ok`. Dieser Schritt liest nur und ändert nichts.
3. **Eigenes Ja des Betreibers:** Netzweg öffnen, auf dem Mini-PC:
   `tailscale serve --bg --https=8173 http://127.0.0.1:8173` (ggf. mit `sudo`). Danach zeigt `tailscale serve status`
   8173 neben den bisherigen Freigaben. Die Freigaben der anderen Dienste bleiben, wie sie sind. Wer das vorher und
   nachher vergleicht, vergleicht sortiert: `tailscale serve status` gibt einen Teil seiner Liste bei jedem Aufruf in
   anderer Reihenfolge aus.
4. **Rauchprobe über das private Netz**, am PC im `<ZWEIG-CHECKOUT>` (Python mit `httpx`):
   `ZUGANG_ADRESSE=https://<name-des-mini-pc-im-tailnet>:8173 python -m spaces.zugang.deploy.rauchprobe`. Erwartung:
   nur Zeilen mit `ok`. Dieser Schritt liest nur und ändert nichts.

## Stufe 4: Erste Organisation und Betreiber

1. **Diesen Schritt führt der Betreiber selbst aus:** die erste Organisation mit ihrem ersten Admin anlegen, auf dem
   Mini-PC: `docker exec -it zugang python -m spaces.zugang.einrichten organisation --kurzname <kurzname> --name '<Name>' --bereiche <bereich,bereich> --admin-mail <mail>`.
   Das legt ein Konto in der Anmeldung der Supabase, die Organisation, ihre Bereiche und den Admin an. Die Ausgabe
   endet mit dem Einladungs-Link; er gilt einmal und 48 Stunden und erscheint nur hier. Den Link im Browser öffnen
   und das Passwort setzen. Die Bereiche sind die Kennungen der Spaces, die diese Organisation bekommen soll.
2. **Eigene Konto-Kennung nachschlagen:**
   `printf '%s\n' "SELECT konto_kennung FROM zugang.mitglied WHERE admin ORDER BY angelegt_am LIMIT 1;" | <psql>`.
   Dieser Schritt liest nur und ändert nichts.
3. **Eigenes Ja des Betreibers:** die Kennung aus Schritt 2 in `laufzeit/werte.env` bei `ZUGANG_BETREIBER` eintragen
   und den Dienst neu erzeugen: `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang`.
4. **Abschluss prüfen:** `https://<name-des-mini-pc-im-tailnet>:8173/verwaltung` öffnen und anmelden. Neben der
   Mail-Adresse steht „(Betreiber)“, die Organisation steht in der Auswahl, die Liste der Mitglieder zeigt den Admin.
   Dieser Schritt liest nur und ändert nichts.

## Ergänzung 003: Teams und Kanäle

Nur für einen Dienst, der schon nach Stufe 1 bis 4 läuft. `db/003_teams.sql` ist rein zusätzlich: vier neue Tabellen
(`team`, `team_mitglied`, `mitglied_kanal`, `kanal_code`) und eine neue Spalte `team_auskunft` an `zugang.schluessel`;
bestehende Zeilen ändert es nicht. Erst 003 einspielen, dann den neuen Stand des Dienstes starten: Der alte Stand
stört sich an den neuen Tabellen nicht, der neue braucht sie.

1. **Eigenes Ja des Betreibers:** Probe-Lauf auf der echten Datenbank, in **einer** Transaktion mit `ROLLBACK`, auf
   dem Mini-PC:
   `( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/003_teams.sql; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, letzte Zeile `ROLLBACK`. Bei einem Fehler: anhalten, nichts einspielen.
2. **Eigenes Ja des Betreibers:** `db/003_teams.sql` einspielen, auf dem Mini-PC: `<psql> < db/003_teams.sql`,
   **bevor** der neue Stand des Dienstes startet.
3. **Rechte prüfen:** derselbe Befehl wie in Stufe 2 Schritt 3 zeigt weiter keine Zeile für `anon`, `authenticated`
   oder `PUBLIC`. Dazu zeigt
   `printf '%s\n' "SELECT table_name, grantee, string_agg(DISTINCT privilege_type, ',') FROM information_schema.role_table_grants WHERE table_schema = 'zugang' AND table_name IN ('team', 'team_mitglied', 'mitglied_kanal', 'kanal_code') GROUP BY 1, 2 ORDER BY 1, 2;" | <psql>`
   für jede der vier Tabellen `zugang_dienst` mit genau `DELETE,INSERT,SELECT,UPDATE` und keine Zeile für `anon`,
   `authenticated` oder `PUBLIC`. Steht dort mehr, den Rückweg der Ergänzung gehen und klären. Dieser Schritt liest
   nur und ändert nichts.
4. **Eigenes Ja des Betreibers:** neuen Stand bauen und starten: den Code des neuen `<commit>` übertragen wie in
   Stufe 1 Schritt 5, dann auf dem Mini-PC `ZUGANG_TAG=<Git-Kurz-SHA> docker compose build zugang` (wie Stufe 1
   Schritt 8) und `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang` (wie Stufe 3 Schritt 1). Den
   bisherigen Tag vorher notieren: Der Rückweg braucht ihn. Danach wie Stufe 3 Schritt 2 prüfen.
5. **Eigenes Ja des Betreibers:** Probe des Speichers wie in Stufe 2 Schritt 5:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps zugang python -m spaces.zugang.deploy.speicher_probe`.
   Sie spielt jetzt auch Teams, Kanäle, Codes und Team-Schlüssel mit erfundenen Werten durch. Erwartung: nur Zeilen
   mit `ok`. Bei `FEHLER`: anhalten und den Rückweg der Ergänzung klären.
6. **Diesen Schritt führt der Betreiber selbst aus:** je Team in der Verwaltung einen Schlüssel mit
   „Team-Auskunft“ für genau dieses Team anlegen (ohne Mitglied, ohne Bereiche). Der Klartext erscheint einmal und
   geht direkt in die Geheimnis-Datei des Ladens, nie in Chat, Log oder Repo.

## Ergänzung 004: Firmendaten

Nur für einen Dienst, der schon mit 003 läuft. `db/004_firmendaten.sql` ist rein zusätzlich: eine neue Tabelle
`firmendaten` mit höchstens einer Zeile je Organisation; bestehende Tabellen und Zeilen ändert es nicht. Erst 004
einspielen, dann den neuen Stand des Dienstes starten: Der alte Stand stört sich an der neuen Tabelle nicht, der neue
braucht sie.

1. **Eigenes Ja des Betreibers:** Probe auf der echten Datenbank: Migration, Prüfung und Rückweg in **einer**
   Transaktion, die ganz zurückgenommen wird, auf dem Mini-PC:
   `( printf 'BEGIN;\n'; cat db/004_firmendaten.sql db/verify_004.sql db/rueckweg/004_firmendaten_zurueck.sql | tr -d '\r' | grep -v -x -e 'BEGIN;' -e 'COMMIT;' -e 'ROLLBACK;'; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, in der Ausgabe steht `verify_004 ok`, letzte Zeile `ROLLBACK`. Die Probe sperrt kurz auch
   `zugang.organisation`; so lange warten Anfragen an den Dienst. Auf eine Sperre wartet sie höchstens fünf Sekunden
   und bricht dann ab. Bei einem Fehler: anhalten, nichts einspielen.
2. **Eigenes Ja des Betreibers:** `db/004_firmendaten.sql` einspielen, auf dem Mini-PC:
   `<psql> < db/004_firmendaten.sql`, **bevor** der neue Stand des Dienstes startet.
3. **Eigenes Ja des Betreibers:** Nachweise auf der echten Datenbank: `<psql> < db/verify_004.sql`. Das prüft Spalten
   und Rechte (für `anon` und `authenticated` keine, für `zugang_dienst` genau Lesen, Anlegen und Ändern), legt dann
   als `zugang_dienst` eine Probe-Organisation samt Zeile an, prüft die Grenzen und nimmt alles in derselben
   Transaktion zurück. Erwartung: kein Fehler, in der Ausgabe steht `verify_004 ok`, letzte Zeile `ROLLBACK`. Bei
   einem Fehler: den Rückweg der Ergänzung gehen und klären.
4. **Eigenes Ja des Betreibers:** neuen Stand bauen und starten: den Code des neuen `<commit>` übertragen wie in
   Stufe 1 Schritt 5, dann auf dem Mini-PC `ZUGANG_TAG=<Git-Kurz-SHA> docker compose build zugang` (wie Stufe 1
   Schritt 8) und `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang` (wie Stufe 3 Schritt 1). Den
   bisherigen Tag vorher notieren: Der Rückweg braucht ihn. Danach wie Stufe 3 Schritt 2 prüfen.
5. **Eigenes Ja des Betreibers:** Probe des Speichers wie in Stufe 2 Schritt 5:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps zugang python -m spaces.zugang.deploy.speicher_probe`.
   Sie legt jetzt auch erfundene Firmendaten an ihrer Probe-Organisation an und liest sie; mit der Organisation
   fallen sie wieder weg. Erwartung: nur Zeilen mit `ok`. Bei `FEHLER`: anhalten und den Rückweg der Ergänzung klären.

## Rückweg

Von hinten nach vorn, jeder Punkt für sich. Ein Punkt, dessen Stufe nie erreicht wurde, entfällt.

- **Eigenes Ja des Betreibers:** Ergänzung 004 zurücknehmen, in dieser Reihenfolge. Liest die laufende Abrechnung
  Firmendaten, geht zuerst sie auf ihren vorigen Stand (`spaces/abrechnung/deploy/ausrollen.md`, „Migration 004“,
  Rückweg), denn ohne `/v1/firmendaten` antwortet sie auf Drucken und Senden eines Entwurfs mit 503. Danach den Dienst
  auf den Stand vor 004 setzen, auf dem Mini-PC `ZUGANG_TAG=<Tag-vor-004> docker compose up -d --no-deps zugang`, dann
  `<psql> < db/rueckweg/004_firmendaten_zurueck.sql`. Das entfernt nur die Tabelle `firmendaten`, und es verweigert,
  solange dort eine Zeile steht. Dann bleibt die Tabelle einfach stehen: Der alte Stand stört sich nicht an ihr. Wer
  sie trotzdem entfernen will, sichert die Zeilen vorher und nimmt sie von Hand heraus (eigenes Ja).
- **Eigenes Ja des Betreibers:** Ergänzung 003 zurücknehmen, in dieser Reihenfolge. Zuerst nur die Team-Schlüssel
  widerrufen:
  `printf '%s\n' 'UPDATE zugang.schluessel SET widerrufen_am = now() WHERE team_auskunft IS NOT NULL AND widerrufen_am IS NULL;' | <psql>`.
  Dann den Dienst auf den Stand vor 003 setzen, auf dem Mini-PC
  `ZUGANG_TAG=<Tag-vor-003> docker compose up -d --no-deps zugang`, dann
  `<psql> < db/rueckweg/003_teams_zurueck.sql`. Das löscht alle Teams, Team-Zuordnungen, Kanäle und Codes. Das
  Widerrufen kommt zuerst, weil der alte Dienst die Spalte `team_auskunft` nicht kennt und einen noch gültigen
  Team-Schlüssel bis zum Rückweg der Datenbank wie einen gewöhnlichen Schlüssel der Organisation an der Auskunft
  durchließe.

- **Eigenes Ja des Betreibers:** Netzweg schließen, auf dem Mini-PC: `tailscale serve --https=8173 off`. Das nimmt
  nur diese eine Freigabe weg.
- **Eigenes Ja des Betreibers:** Dienst stoppen und entfernen: `ZUGANG_TAG=<laufender-Tag> docker compose down`. Das
  betrifft nur den Container `zugang`; Dateien unter `laufzeit/` bleiben.
- **Eigenes Ja des Betreibers:** der Rolle die Anmeldung wieder nehmen:
  `printf '%s\n' 'ALTER ROLE zugang_dienst WITH NOLOGIN PASSWORD NULL;' | <psql>`, danach `rm laufzeit/dsn`.
- **Eigenes Ja des Betreibers:** Schema und Rolle entfernen: `<psql> < db/rueckweg/001_zugang_zurueck.sql`. Das
  löscht **alle** Organisationen, Mitglieder, Schlüssel, Regeln, Einladungen und Firmendaten. Ist schon jemand
  eingeladen oder hängt eine App an der Auskunft, vorher klären.
- **Eigenes Ja des Betreibers:** Konten entfernen, die über diesen Dienst in der Anmeldung der Supabase entstanden
  sind (in ihrer Verwaltung, einzeln). Konten, die es vorher gab, bleiben.
- **Eigenes Ja des Betreibers:** `rm laufzeit/supabase-schluessel`, danach den Ordner `~/zugang-build` und das Abbild
  `zugang/dienst:<Tag>` entfernen.

## Nicht geprüft, offene Punkte

- Diese Anleitung ist noch nie gelaufen. Die Probe in Stufe 1 ist der erste Kontakt mit der echten Anmeldung, die
  Probe in Stufe 2 der erste Lauf des SQL auf der echten Datenbank.
- 003 ist nie auf der echten Datenbank gelaufen.
- 004 ist nie auf der echten Datenbank gelaufen.
- Die Anmelde-Bremse (fünf Versuche in fünf Minuten je Adresse) lebt im Speicher des Dienstes und beginnt nach einem
  Neustart von vorn.
- Der Dienst liest DSN und Verwaltungs-Schlüssel nur beim Start. Nach `deploy/db_zugang.sh` oder einem neuen
  Schlüssel braucht er `up -d --no-deps zugang` mit eigenem Ja.
- Einladungen verschickt niemand automatisch: Der Link erscheint einmal auf der Verwaltungsseite und wird von Hand
  weitergegeben.
- Ein Link setzt ein Passwort ohne Beweis, wem das Konto gehört. Darum stellt die Verwaltungsseite einen neuen Link
  nur aus, solange das eingeladene Mitglied sein Passwort noch nie gesetzt hat. Wer sein Passwort vergessen hat,
  bekommt den Link nur vom Betreiber, auf dem Mini-PC:
  `docker exec -it zugang python -m spaces.zugang.einrichten einladung-neu --kurzname <kurzname> --konto-kennung <kennung>`.
  Offene Anmeldungen des Kontos enden dabei nicht sofort, sondern laufen aus.
- Wer ein eingeladenes Mitglied entfernt, lässt dessen Konto in der Anmeldung der Supabase stehen. Dieselbe Adresse
  kann danach nur der Betreiber wieder anhängen (`einrichten mitglied-anhaengen`). Dasselbe gilt, wenn die Supabase
  beim Anlegen eines Kontos nicht rechtzeitig antwortet.
- Ein Admin erfährt beim Einladen, ob es zu einer Adresse schon ein Konto gibt (Antwort „gibt es schon“), und er kann
  für eine fremde Adresse ein Konto anlegen. Beides ist auf 30 Einladungen je Stunde und Admin gebremst. An dieser
  Supabase kann sich ohnehin jeder mit jeder Adresse selbst registrieren; wer das nicht will, schließt dort die
  Selbst-Registrierung.
- Der Schutz des letzten Admins gilt nicht gegen zwei gleichzeitige Änderungen. Steht eine Organisation ohne Admin
  da, setzt der Betreiber einen ein: `einrichten mitglied-anhaengen … --admin`.
- Die App (Abschnitt 2) und die Prüfung in den Diensten (Abschnitt 3) fragen die Auskunft erst nach ihrem eigenen
  Plan; bis dahin ändert dieser Dienst am Verhalten von VibeMind nichts.
