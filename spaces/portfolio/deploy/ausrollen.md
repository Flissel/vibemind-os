# Portfolio ausrollen

Schrittfolge mit Rückweg für den Dienst „Portfolio“ (Portfolio-Space, Stufe 3). Jeder Schritt, der auf dem Mini-PC,
am PC, an der Datenbank oder am Zugangsdienst etwas ändert, startet oder stoppt, trägt den Marker **Eigenes Ja des
Betreibers:** und braucht sein eigenes Ja. Das gilt auch für jede Aktion des Rückwegs. Ein Ja für eine Stufe oder für
einen anderen Schritt gilt nicht. Reine Lese- und Prüfschritte tragen keinen Marker; sie sagen das mit dem Satz
„Dieser Schritt liest nur und ändert nichts.“ Zwei Schritte gibt niemand aus der Hand: Sie tragen den Marker **Diesen
Schritt führt der Betreiber selbst aus:**, weil dabei ein Schlüssel oder eine eigene Anmeldung durch die Hände geht.

Das Repo ist öffentlich: Diese Anleitung nennt keine Adressen, Ports, Namen, Kennungen oder Schlüssel; sie stehen
nur auf den Rechnern selbst. Platzhalter stehen in `<…>`. Schlüssel, Passwörter und Anmeldungen stehen nie als
Argument auf einer Kommandozeile, nie in einer Ausgabe und in keinem Log.

Anders als die Abrechnung hat das Portfolio keinen Dienst-Schlüssel, keinen alten Weg und keine Preisliste. Es läuft
nur auf der Stufe `scharf` des Einlass; auf jeder anderen verweigert es den Start mit einem Satz. Darum startet der
Dienst erst in Stufe 5, wenn der Bereich `portfolio` bei der Organisation steht.

Beteiligte Orte:

- **Mini-PC** (kleiner Server): Supabase (PostgreSQL), der Zugangsdienst und später das Portfolio. Der Dienst wird in
  einem eigenen Ordner `~/portfolio-build` gebaut; alle Befehle dieser Anleitung für den Mini-PC laufen in
  `~/portfolio-build/spaces/portfolio`. Andere Checkouts auf dem Mini-PC werden nicht angefasst.
- **PC** (Desktop): Übertragen des Codes, der Shim des Abos (Weg zum Agenten, Stufe 4) und die Rauchprobe über das
  private Netz.
- Der Dienst läuft im Host-Netz und bindet nur `127.0.0.1:<Portfolio-Port>`. Nach außen geht er erst in Stufe 5,
  über `tailscale serve` als https („tailnet only“), wie Zugangsdienst und Abrechnung.

Platzhalter:

- `<Portfolio-Port>`: Port aus `vibemind.config.json`, Eintrag `portfolio`. Im Repo steht dafür keine Zahl; Compose
  liest ihn als `PORTFOLIO_PORT` aus `./.env` (Stufe 1) und bricht ohne ihn ab.
- `<Zugangs-Port>`: der Port des Zugangsdienstes, wie in `spaces/zugang/deploy/ausrollen.md`.
- `<mini-pc>`: ssh-Ziel des Mini-PC; `<name-des-mini-pc-im-tailnet>`: sein Name im Tailnet, klein geschrieben;
  `<name-des-pc-im-tailnet>`: der Name des PC im Tailnet.
- `<commit>`: der Commit von vibemind-os, der ausgerollt wird; `<Git-Kurz-SHA>` ist seine Kurzform.
- `<ZWEIG-CHECKOUT>`: ein Checkout von vibemind-os am PC auf `<commit>`, nicht der Betriebs-Checkout.
- `<db-container>`: der Container der Datenbank (PostgreSQL) der Supabase auf dem Mini-PC (`docker ps` zeigt ihn);
  `<db-name>`: der Name der Datenbank darin. Beide gelten ab Stufe 1, Schritt 2; erst Schritt 5 schreibt sie als
  `PORTFOLIO_DB_CONTAINER` und `PORTFOLIO_DB_NAME` in `laufzeit/werte.env`. `<psql>` steht für
  `docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>` auf dem Mini-PC; SQL
  kommt immer über stdin.
- `<rest-container>`: der Container der Daten-Schnittstelle der Supabase (`docker ps` zeigt ihn).
- `<kurzname>`: der Kurzname der Organisation beim Zugangsdienst.

Compose liest `PORTFOLIO_TAG` bei **jedem** Befehl; ohne Wert bricht schon `down` ab. Darum steht vor jedem
Compose-Befehl die Zuweisung `PORTFOLIO_TAG=<Tag>`: bei `build` der neue Tag (`<Git-Kurz-SHA>`), sonst der Tag des
gebauten oder laufenden Abbilds (`docker ps --filter name=portfolio --format '{{.Image}}'` zeigt ihn).
`PORTFOLIO_PORT` steht in `./.env` und gilt so für jeden Befehl.

Was nur auf dem Mini-PC liegt, im Ordner `laufzeit/` (git-ignoriert, nicht im Abbild, nur für den Besitzer lesbar):
`werte.env` (Einstellungen ohne Geheimnis), `dsn` (Zugang zur Datenbank) und `abo-schluessel` (Schlüssel des Shims,
leer ohne Weg zum Agenten). Dazu `./.env` mit UID, GID und Port für Compose.

Vorab, für alle Stufen: Claim in `002_Koordination_Live.md` (Mini-PC, Supabase, Schema `portfolio`,
`<Portfolio-Port>`, Weg zum Shim) und im `WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim
nichts anfassen und nachfragen.

## Stufe 1: Prüfen und Code übertragen

1. **Port frei?** Auf dem Mini-PC: `ss -ltnH 'sport = :<Portfolio-Port>'` gibt nichts aus. Lauscht dort schon etwas,
   anhalten. Dieser Schritt liest nur und ändert nichts.
2. **Schema und Rolle noch nicht da?**
   `printf '%s\n' "SELECT (SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'portfolio'), (SELECT count(*) FROM pg_roles WHERE rolname = 'portfolio_dienst');" | <psql> -At`
   liefert genau die Zeile `0|0`. Sonst anhalten und klären, woher Schema oder Rolle kommen. Dieser Schritt liest nur
   und ändert nichts.
3. **Daten-Schnittstelle:**
   `docker inspect <rest-container> --format '{{range .Config.Env}}{{println .}}{{end}}' | grep '^PGRST_DB_SCHEMAS='`
   nennt `portfolio` nicht, und das bleibt so. Dieser Schritt liest nur und ändert nichts.
4. **Eigenes Ja des Betreibers:** Code auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/coding/seite/vm-chat.js spaces/portfolio | ssh <mini-pc> 'mkdir -p ~/portfolio-build && tar -x -C ~/portfolio-build'`.
   Das legt nur den Ordner `~/portfolio-build` an oder überschreibt darin die Dateien des Dienstes; `laufzeit/` und
   `./.env` sind nicht Teil des Archivs und bleiben. Von außerhalb des Portfolios kommen nur der Einlass und das
   gemeinsame Chatfenster `spaces/coding/seite/vm-chat.js` mit.
5. **Eigenes Ja des Betreibers:** Einstellungen anlegen, auf dem Mini-PC, mit dem Port statt `<Portfolio-Port>`:
   `( umask 077; mkdir -p laufzeit; cp -n deploy/werte.beispiel.env laufzeit/werte.env; printf 'PORTFOLIO_UID=%s\nPORTFOLIO_GID=%s\nPORTFOLIO_PORT=%s\n' "$(id -u)" "$(id -g)" '<Portfolio-Port>' > .env )`,
   dann in `laufzeit/werte.env` jeden Platzhalter ersetzen: `VIBEMIND_ZUGANG_ORGANISATION` ist `<kurzname>`, die vier
   Werte `PORTFOLIO_DB_CONTAINER`, `PORTFOLIO_DB_HOST`, `PORTFOLIO_DB_PORT` und `PORTFOLIO_DB_NAME` beschreiben die
   Datenbank der Supabase (`PORTFOLIO_DB_CONTAINER` ist `<db-container>`, `PORTFOLIO_DB_NAME` ist `<db-name>`, Host
   `127.0.0.1`, weil der Dienst im Host-Netz läuft). `VIBEMIND_ZUGANG_STUFE_PORTFOLIO`
   bleibt auf `aus`, `VIBEMIND_ZUGANG_URL` und `PORTFOLIO_ABO_URL` bleiben leer.
6. **Eigenes Ja des Betreibers:** Abbild bauen, auf dem Mini-PC, während dort nichts anderes baut:
   `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose build portfolio`. Das legt nur das Abbild
   `portfolio/dienst:<Git-Kurz-SHA>` an. Fehlt `PORTFOLIO_PORT` in `./.env`, bricht der Bau ab.

## Stufe 2: Datenbank

Das Schema ist rein zusätzlich: dreiundzwanzig neue Tabellen in einem neuen Schema `portfolio` und eine neue Rolle
`portfolio_dienst` ohne Anmeldung. Bestehende Tabellen, Rechte und Rollen ändert es nicht; eine Sicherung fremder
Schemas ist darum nicht Teil dieser Stufe. `db/001_portfolio.sql` lässt sich nicht wiederholen: Ein zweiter Lauf
scheitert am vorhandenen Schema.

Was die Datenbank selbst sperrt, mit Triggern für jede Rolle, auch für den Verwalter: An `verlauf`, `org_verlauf`,
`zugriff`, `entscheidung`, `bewertung` und `gespraech_nachricht` wird nur angehängt (ändern, löschen und leeren
gesperrt). Aus allen anderen Tabellen wird nie gelöscht und keine wird geleert (TRUNCATE). Ein Anwärter entsteht nur
wartend und ändert sich danach genau einmal, auf `eingeordnet` oder `abgelehnt`. Höchstens ein wartender Anwärter je
Kennung, ein offener Prüfauftrag, ein aktives Vorziehen und ein entstehender oder offener Plan je Projekt; die
Tagesgrenze je Lauf hält die Datenbank selbst. Einen Verweis auf einen Vertrag, der wie eine Kontonummer aussieht,
lehnt sie ab. Dazu kommen die Rechte der Rolle `portfolio_dienst` (Schritt 3): Sie löscht nirgends und ändert nur, wo
der Kern ändert.

Was die Datenbank nicht prüft, nur der Dienst (Kern und Schnittstelle): die Rechte der Personen, die Wege zwischen
den Ständen von Projekten, Plänen und Gesprächen, Fristen, dass Namen von Abteilungen ohne Rücksicht auf Groß- und
Kleinschreibung einmalig sind und dass die Organisation nie ohne Geschäftsführung ist. Wer an der Schnittstelle
vorbei mit SQL schreibt, umgeht diese Regeln.

1. **Eigenes Ja des Betreibers:** Probelauf auf der echten Datenbank, in **einer** Transaktion mit `ROLLBACK`, auf dem
   Mini-PC:
   `( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/001_portfolio.sql; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, letzte Zeile `ROLLBACK`. Er hinterlässt nichts, auch keine Rolle, und sperrt keine
   bestehende Tabelle. Bei einem Fehler: anhalten, nichts einspielen.
2. **Eigenes Ja des Betreibers:** `db/001_portfolio.sql` einspielen, auf dem Mini-PC:
   `<psql> < db/001_portfolio.sql`.
3. **Rechte prüfen:**
   `printf '%s\n' "SELECT grantee, table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) FROM information_schema.role_table_grants WHERE table_schema = 'portfolio' GROUP BY 1, 2 ORDER BY 1, 2;" | <psql>`
   zeigt keine Zeile für `anon`, `authenticated` oder `PUBLIC`. Für `portfolio_dienst` steht dort genau:
   `abteilung`, `anwaerter`, `arbeitspaket`, `beleg`, `einreichung`, `gespraech`, `kapazitaet`, `lauf`, `mitglied`,
   `organisation`, `plan`, `plan_anteil`, `projekt`, `pruefauftrag`, `vorziehen` und `ziel` mit
   `INSERT,SELECT,UPDATE`, und `anteil`, `bewertung`, `entscheidung`, `gespraech_nachricht`, `org_verlauf`,
   `verlauf` und `zugriff` mit `INSERT,SELECT`. Zeilen für den Besitzer der Tabellen (den Benutzer, mit dem `<psql>`
   läuft) sind normal. Steht dort mehr, den Rückweg dieser Stufe gehen und klären. Dieser Schritt liest nur und
   ändert nichts.
4. **Eigenes Ja des Betreibers:** Datenbank-Zugang des Dienstes, auf dem Mini-PC: `bash deploy/db_portfolio.sh`. Das
   erlaubt der Rolle `portfolio_dienst` die Anmeldung, setzt ihr ein frisch erzeugtes Passwort und schreibt
   `laufzeit/dsn` (nur für den Besitzer lesbar). Das Passwort erscheint nirgends.

## Stufe 3: Schlüssel und Dienst

Einen Dienst-Schlüssel gibt es nicht; wer hinein will, meldet sich über den Zugangsdienst an. Compose hängt zwei
Dateien in den Container: `laufzeit/dsn` (Stufe 2) und `laufzeit/abo-schluessel`. Die zweite bleibt leer, bis es
einen Weg zum Agenten gibt (Stufe 4); gelesen wird sie nur, wenn `PORTFOLIO_ABO_URL` gesetzt ist. Beide liegen
bereit, bevor ein Container startet: Fehlt eine, legte Docker an ihrer Stelle einen Ordner an.

In dieser Stufe startet der Dienst nicht dauerhaft. Auf der Stufe `aus` verweigert er den Start; Schritt 4 zeigt
genau das.

1. **DSN da?** `stat -c '%a %s' laufzeit/dsn` zeigt den Modus `600` und eine Größe über null. Dieser Schritt liest
   nur und ändert nichts.
2. **Eigenes Ja des Betreibers:** leere Datei für den Schlüssel des Abos, auf dem Mini-PC:
   `( umask 077; touch laufzeit/abo-schluessel )`. Sie bleibt leer, solange der Dienst ohne Läufe des Agenten läuft.
3. **Eigenes Ja des Betreibers:** Probe des Speichers auf der echten Datenbank:
   `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps portfolio python -m spaces.portfolio.deploy.speicher_probe; echo "Rückgabe $?"`.
   Sie ruft jede lesende Abfrage des Dienstes für `<kurzname>` auf und versucht in einer Transaktion, die immer
   zurückgerollt wird, an jeder Tabelle, an die nur angehängt wird, einen Eintrag zu ändern und zu löschen und die
   Tabelle zu leeren. Sie schreibt nichts. Erwartung jetzt: siebenunddreißig Zeilen mit `ok`, sechs Zeilen mit
   `OFFEN` (noch kein Eintrag, an dem sich Ändern und Löschen prüfen ließen) und `Rückgabe 3`. Steht dort irgendein
   `FEHLER`: anhalten, den Dienst nicht starten und klären.
4. **Eigenes Ja des Betreibers:** Startsperre prüfen, auf dem Mini-PC:
   `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps portfolio; echo "Rückgabe $?"`. Erwartung: eine
   Zeile mit dem Satz „Der Portfolio-Space läuft nur auf der Stufe scharf.“ und `Rückgabe 2`. Der Container endet
   sofort und wird entfernt; er öffnet keinen Port.

## Stufe 4: Weg zum Agenten

Ohne diese Stufe läuft der Dienst ohne Läufe des Agenten: Es gibt keine Bewertung, kein Gespräch mit dem Agenten,
keine Plan-Vorschläge und keine Antworten unter „Fragen“. Seiten und Daten gehen trotzdem. Die Stufe lässt sich
auch später nachholen; der Dienst liest `PORTFOLIO_ABO_URL` und den Schlüssel nur beim Start.

Der Shim des Abos läuft am PC und lauscht dort nur auf `127.0.0.1`. Der Dienst erreicht ihn über eine Weiterleitung:
Am PC wird der Shim ins Tailnet gereicht, am Mini-PC hört eine lokale Weiterleitung auf `127.0.0.1` und reicht an den
PC weiter. `abo.py` erlaubt als Adresse weiter nur `http://127.0.0.1:<port>`. Ist der PC aus, scheitern die Läufe des
Agenten mit `nicht_erreichbar`; das zeigen die Seiten an. Seiten und Daten bleiben erreichbar.

Platzhalter dieser Stufe: `<Shim-Port>`: Port des Portfolio-Shims aus `vibemind.config.json`. Er ist am PC und am
Mini-PC derselbe.

1. **Eigenes Ja des Betreibers:** Shim ins Tailnet reichen, am PC:
   `tailscale serve --bg --tcp=<Shim-Port> tcp://127.0.0.1:<Shim-Port>`. Danach zeigt `tailscale serve status` den
   Eintrag neben den bisherigen Freigaben; die Freigaben der anderen Dienste bleiben, wie sie sind.
2. **Eigenes Ja des Betreibers:** lokale Weiterleitung am Mini-PC, die nur auf `127.0.0.1:<Shim-Port>` hört und an
   `<name-des-pc-im-tailnet>:<Shim-Port>` weiterreicht, etwa
   `socat TCP-LISTEN:<Shim-Port>,bind=127.0.0.1,reuseaddr,fork TCP:<name-des-pc-im-tailnet>:<Shim-Port>`, eingerichtet
   als dauerhafter Dienst des Betriebs, der einen Neustart des Mini-PC übersteht.
3. **Weg prüfen**, auf dem Mini-PC: `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:<Shim-Port>/` zeigt
   eine Antwort des Shims (einen Status über null, gleich welchen). Dieser Schritt liest nur und ändert nichts.
4. **Diesen Schritt führt der Betreiber selbst aus:** den Schlüssel des Shims ablegen, auf dem Mini-PC (bash):
   `( umask 077; IFS= read -rs w && printf '%s\n' "$w" > laufzeit/abo-schluessel; unset w )`, den Schlüssel als eine
   Zeile einfügen und mit Enter abschließen. `read -s` zeigt ihn beim Einfügen nicht an, `printf` ist in bash
   eingebaut (er steht in keiner Prozessliste). Scheitert `read` (abgebrochen, keine Zeile), läuft wegen `&&` nichts
   weiter, und keine leere Zeile überschreibt die Datei. Der Wert erscheint nirgends und gehört nie ins Repo.
   Er verlässt `laufzeit/` auf dem Mini-PC nie: Gelesen wird er nur im Container `portfolio` über `PORTFOLIO_ABO_SCHLUESSEL_FILE`.
5. **Eigenes Ja des Betreibers:** in `laufzeit/werte.env` `PORTFOLIO_ABO_URL=http://127.0.0.1:<Shim-Port>` eintragen.
   Das ändert nur die Datei; der Dienst liest sie beim Start in Stufe 5. Mit Adresse und ohne Schlüssel startet er
   nicht.

## Stufe 5: Bereich, Einlass und erste Geschäftsführung

Der Einlass fragt den Zugangsdienst, wer anfragt, und lässt nur hinein, wen er mit dem Bereich `portfolio` kennt.
Programm-Schlüssel bekommen 403. Die drei Einstellungen stehen in `laufzeit/werte.env`:

- `VIBEMIND_ZUGANG_URL`: die Adresse des Zugangsdienstes; https, oder http nur zum eigenen Rechner. Auf dem Mini-PC
  ist das `http://127.0.0.1:<Zugangs-Port>`. Ohne gültige Adresse startet der Dienst mit einer Warnung im Log und
  antwortet auf jede Anfrage mit 503.
- `VIBEMIND_ZUGANG_ORGANISATION`: `<kurzname>`, seit Stufe 1 gesetzt.
- `VIBEMIND_ZUGANG_STUFE_PORTFOLIO`: bis hier `aus`. Der Dienst startet nur auf `scharf`; eine Stufe `melden` gibt es
  für das Portfolio nicht.

Seit Welle 1a kommt eine vierte Einstellung dazu, die diese Stufe noch nicht braucht: `VIBEMIND_ZUGANG_UEBER`, der
Kurzname der übergeordneten Organisation. Nur mit ihr nimmt der Dienst Anfragen für eine andere Marke als `<kurzname>`
an (Kopf `X-VibeMind-Organisation`). Leer bekommt jede andere Marke 403. Eine andere Marke kann das Portfolio erst
nutzen, wenn `verwalten.py` mit `--organisation` ihre erste Geschäftsführung angelegt hat. Beides steht in der
Ausroll-Liste „Organisationen und Marken, Welle 1a“ unter `docs/operations/`, Schritt 3.

1. **Zugangsdienst da?** Auf dem Mini-PC: `curl -fsS http://127.0.0.1:<Zugangs-Port>/gesund` zeigt `{"gesund":true}`.
   Sonst zuerst den Zugangsdienst ausrollen (`spaces/zugang/deploy/ausrollen.md`). Dieser Schritt liest nur und
   ändert nichts.
2. **Eigenes Ja des Betreibers:** Bereich `portfolio` bei der Organisation eintragen: auf der Verwaltungsseite des
   Zugangsdienstes (`https://<name-des-mini-pc-im-tailnet>:<Zugangs-Port>/verwaltung`, als Betreiber angemeldet) in
   der Zeile der Organisation `<kurzname>` bei „Bereiche“ `portfolio` ergänzen und speichern. Mitglieder mit einer
   eigenen Liste von Bereichen brauchen `portfolio` auch dort.
3. **Eigenes Ja des Betreibers:** in `laufzeit/werte.env` `VIBEMIND_ZUGANG_URL=http://127.0.0.1:<Zugangs-Port>`
   eintragen. Die Stufe bleibt `aus`; das ändert nur die Datei.
4. **Einstellungen prüfen, bevor die Stufe wechselt:**
   `grep -E '^(VIBEMIND_ZUGANG_(URL|ORGANISATION|STUFE_PORTFOLIO)|PORTFOLIO_ABO_URL)=' laufzeit/werte.env` zeigt die
   Adresse mit `https://` oder `http://127.0.0.1` am Anfang, die Organisation `<kurzname>`, die Stufe `aus` und
   `PORTFOLIO_ABO_URL` leer oder wie in Stufe 4. Und
   `curl -fsS "$(grep -m1 '^VIBEMIND_ZUGANG_URL=' laufzeit/werte.env | cut -d= -f2-)/gesund"` zeigt
   `{"gesund":true}`. Sonst nicht wechseln. Dieser Schritt liest nur und ändert nichts.
5. **Eigenes Ja des Betreibers:** auf `scharf` wechseln: in `laufzeit/werte.env`
   `VIBEMIND_ZUGANG_STUFE_PORTFOLIO=scharf` setzen. Das ändert nur die Datei; es läuft noch kein Dienst, der sie
   liest. Rückweg: der dritte Punkt unter „Rückweg“ (die Stufe wieder auf `aus`).
6. **Eigenes Ja des Betreibers:** den Dienst starten:
   `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps portfolio`. Das startet nur den Container
   `portfolio`. Hinein kommt, wen der Zugangsdienst mit dem Bereich `portfolio` kennt; wer noch kein Mitglied ist,
   kann nur seinen Namen melden und wartet. Rückweg: der zweite Punkt unter „Rückweg“ (den Dienst stoppen).
7. **Läuft er?** `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose ps portfolio` zeigt `healthy`,
   `docker logs portfolio 2>&1 | grep 'Portfolio startet' | tail -n 1` nennt `mit dem Agenten` (oder
   `ohne Läufe des Agenten`, wenn Stufe 4 fehlt), `docker logs portfolio 2>&1 | grep -c 'ohne gültige VIBEMIND_ZUGANG_URL'`
   zeigt `0`, und `docker exec portfolio python -m spaces.portfolio.deploy.rauchprobe` zeigt vier Zeilen mit `ok`.
   Dieser Schritt liest nur und ändert nichts.
8. **Eigenes Ja des Betreibers:** die erste Geschäftsführung anlegen, auf dem Mini-PC:
   `docker exec portfolio python -m spaces.portfolio.verwalten erste-geschaeftsfuehrung --kennung <member:…> --name <Name> --abteilung <Abteilung>`.
   `<member:…>` ist die Kennung der Person beim Zugangsdienst, `<Name>` ihr Name im Portfolio und `<Abteilung>` die
   Abteilung, die dabei angelegt wird, falls es sie noch nicht gibt. Erwartung: „Erste Geschäftsführung angelegt: …“.
   Das geht nur, solange die Organisation kein Mitglied hat; jede weitere Person meldet sich im Dienst und wird dort
   eingeordnet.
9. **Eigenes Ja des Betreibers:** Netzweg öffnen, auf dem Mini-PC:
   `tailscale serve --bg --https=<Portfolio-Port> http://127.0.0.1:<Portfolio-Port>` (ggf. mit `sudo`). Danach zeigt
   `tailscale serve status` den Eintrag neben den bisherigen Freigaben; die Freigaben der anderen Dienste bleiben, wie
   sie sind. Wer vorher und nachher vergleicht, vergleicht sortiert.
10. **Rauchprobe über das private Netz**, am PC im `<ZWEIG-CHECKOUT>` (Python mit `httpx`):
    `PORTFOLIO_ADRESSE=https://<name-des-mini-pc-im-tailnet>:<Portfolio-Port> python -m spaces.portfolio.deploy.rauchprobe`.
    Erwartung: vier Zeilen mit `ok`. Dieser Schritt liest nur und ändert nichts.
11. **Diesen Schritt führt der Betreiber selbst aus:** Rauchprobe mit der eigenen Anmeldung, auf dem Mini-PC (bash):
    `( IFS= read -rs w && printf '%s\n' "$w" | docker exec -i portfolio python -m spaces.portfolio.deploy.rauchprobe --mit-anmeldung; unset w )`,
    dann den Wert einer eigenen Anmeldung beim Zugangsdienst (wie die App ihn als Bearer schickt) als eine Zeile
    einfügen und mit Enter abschließen. `read -s` zeigt ihn beim Einfügen nicht an; er steht in keinem Argument und in
    keiner Ausgabe. Erwartung: vierzehn Zeilen mit `ok`, darunter die Kopfzeilen jeder Seite
    (`frame-ancestors 'none'`, `nosniff`, `no-referrer`, `no-store`) und des Chatfensters. Die Probe ändert nichts.

## Rückweg

Von hinten nach vorn, jeder Punkt für sich. Ein Punkt, dessen Stufe nie erreicht wurde, entfällt.

- **Eigenes Ja des Betreibers:** Netzweg schließen, auf dem Mini-PC: `tailscale serve --https=<Portfolio-Port> off`.
  Das nimmt nur diese eine Freigabe weg.
- **Eigenes Ja des Betreibers:** den Dienst stoppen (Rückweg von Stufe 5, Schritt 6):
  `PORTFOLIO_TAG=<laufender-Tag> docker compose down`. Das betrifft nur den Container `portfolio`; Dateien unter
  `laufzeit/` und alle Daten bleiben.
- **Eigenes Ja des Betreibers:** die Stufe `scharf` zurücknehmen (Rückweg von Stufe 5, Schritt 5): in
  `laufzeit/werte.env` `VIBEMIND_ZUGANG_STUFE_PORTFOLIO=aus` setzen. Das ändert nur die Datei; auf `aus` startet der
  Dienst nicht mehr.
- **Eigenes Ja des Betreibers:** den Bereich `portfolio` auf der Verwaltungsseite des Zugangsdienstes wieder aus der
  Organisation `<kurzname>` nehmen (und aus eigenen Listen von Mitgliedern). Wer den Bereich verliert, kommt nicht
  mehr hinein; das Portfolio löscht niemanden.
- **Eigenes Ja des Betreibers:** Weg zum Agenten am Dienst zurücknehmen: in `laufzeit/werte.env`
  `PORTFOLIO_ABO_URL=` leeren und `truncate -s 0 laufzeit/abo-schluessel`. Wirkt beim nächsten Start.
- **Eigenes Ja des Betreibers:** die lokale Weiterleitung auf `127.0.0.1:<Shim-Port>` am Mini-PC beenden und als
  Dienst des Betriebs entfernen.
- **Eigenes Ja des Betreibers:** am PC den Shim aus dem Tailnet nehmen: `tailscale serve --tcp=<Shim-Port> off`. Das
  nimmt nur diese eine Freigabe weg.
- **Eigenes Ja des Betreibers:** der Rolle die Anmeldung wieder nehmen:
  `printf '%s\n' 'ALTER ROLE portfolio_dienst WITH NOLOGIN PASSWORD NULL;' | <psql>`, danach `rm laufzeit/dsn`.
- **Eigenes Ja des Betreibers:** Schema und Rolle entfernen: `<psql> < db/rueckweg/001_portfolio_zurueck.sql`. Das
  löscht **alle** Organisationen, Mitglieder, Projekte, Bewertungen, Gespräche, Pläne, Verläufe und das Protokoll der
  Zugriffe; die Sperren der Tabellen halten das Entfernen des Schemas nicht auf. Vorher klären, ob etwas davon
  anderswo festgehalten sein muss.
- **Eigenes Ja des Betreibers:** `rm laufzeit/abo-schluessel laufzeit/werte.env .env`, danach den Ordner
  `~/portfolio-build` und das Abbild `portfolio/dienst:<Tag>` entfernen.

## Nicht geprüft, offene Punkte

- Diese Anleitung ist noch nie gelaufen. Es wurde kein Abbild gebaut und kein Container gestartet; Dockerfile,
  Compose-Datei und Anleitung sind nur als Text geprüft (`tests/test_deploy.py`). Dass Docker das Build-Argument in
  `EXPOSE` einsetzt und der Bau ohne `PORTFOLIO_PORT` abbricht, ist nur so geschrieben, nicht gebaut.
- Das Schema lief nur in den Tests gegen ein reines PostgreSQL 17, nie gegen die Supabase des Mini-PC. Der Probelauf
  in Stufe 2 ist der erste Kontakt mit ihr, die Probe des Speichers in Stufe 3 der erste Lauf der Abfragen dort.
- Die Probe des Speichers prüft Ändern und Löschen nur an Tabellen, in denen für `<kurzname>` schon ein Eintrag
  steht; in Stufe 3 ist das noch keiner. Wiederholt im laufenden Container
  (`docker exec portfolio python -m spaces.portfolio.deploy.speicher_probe; echo "Rückgabe $?"`, eigenes Ja), sobald
  in allen sechs Tabellen etwas steht, zeigt sie neunundvierzig Zeilen mit `ok` und `Rückgabe 0`.
- Die Probe des Speichers prüft die Sperren als Rolle des Dienstes: „gesperrt“ zeigt dort nur, dass der Rolle die
  Rechte fehlen (ändern, löschen und leeren darf sie an diesen Tabellen nichts). Die Trigger selbst, die auch den
  Verwalter sperren, sind nur durch die Tests gegen PostgreSQL 17 belegt.
- Der Dienst gibt jeder Verbindung zur Datenbank Startoptionen mit (`lock_timeout` 5 s, `statement_timeout` 15 s),
  wie die Probe des Speichers und `verwalten.py`. Ob der Weg zur Datenbank auf dem Mini-PC Startoptionen annimmt (ein
  Pooler davor könnte sie ablehnen), ist ungeprüft; die Probe des Speichers in Stufe 3 zeigt es als Erste.
- Bei einem Fehler der Verbindung schreibt der Pool der Datenbank-Bibliothek ihren Text ins Log des Dienstes. Darin
  können Rechner, Port und Benutzer stehen, nie das Passwort. Probe und `verwalten.py` schreiben diese Zeilen nicht.
- Ohne gültige `VIBEMIND_ZUGANG_URL` startet der Dienst auf `scharf` trotzdem, warnt beim Start im Log (ohne Wert
  und ohne Pfad) und antwortet auf alles mit 503. Darum prüft Schritt 4 in Stufe 5 die Einstellung vor dem Wechsel.
- Der Weg zum Agenten ist nicht erprobt: weder `tailscale serve --tcp` am PC noch eine Weiterleitung am Mini-PC.
  Wie die Weiterleitung als dauerhafter Dienst eingerichtet wird, legt der Betrieb fest. Ist der PC aus, scheitern
  die Läufe mit `nicht_erreichbar`; das ist in den Tests belegt, nicht im Betrieb.
- Wie der Betreiber bequem an den Wert einer eigenen Anmeldung für die Rauchprobe mit `--mit-anmeldung` kommt und
  woher er die Kennung `<member:…>` für die erste Geschäftsführung liest, ist ungeprüft. Ohne die Rauchprobe mit
  Anmeldung sind die Kopfzeilen der Seiten nur in den Tests geprüft.
- Die App zeigt einen Reiter „Portfolio“ erst, wenn es ihn dort gibt; das ist nicht Teil dieser Anleitung.
- Der Dienst liest DSN, `PORTFOLIO_ABO_URL` und den Schlüssel des Abos nur beim Start. Nach
  `deploy/db_portfolio.sh` oder einer neuen Datei braucht er
  `PORTFOLIO_TAG=<laufender-Tag> docker compose up -d --no-deps portfolio` mit eigenem Ja.
