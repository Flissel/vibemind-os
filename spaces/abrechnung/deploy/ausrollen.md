# Abrechnung ausrollen

Schrittfolge mit Rückweg für den Dienst „Abrechnung“ (Preisliste und Angebot). Jeder Schritt, der auf dem Mini-PC, an
der Datenbank oder am Zugangsdienst etwas ändert, startet oder stoppt, trägt den Marker **Eigenes Ja des
Betreibers:** und braucht sein eigenes Ja. Das gilt auch für jede Aktion des Rückwegs. Ein Ja für eine Stufe oder für
einen anderen Schritt gilt nicht. Reine Lese- und Prüfschritte tragen keinen Marker; sie sagen das mit dem Satz
„Dieser Schritt liest nur und ändert nichts.“ Vier Schritte gibt niemand aus der Hand: Sie tragen den Marker **Diesen
Schritt führt der Betreiber selbst aus:**, weil dabei ein Schlüssel entsteht oder Angaben des Betriebs abgelegt
werden, die nur der Betreiber kennt.

Das Repo ist öffentlich: Diese Anleitung nennt keine Adressen, Namen, Kennungen, Preise oder Schlüssel; sie stehen nur
auf den Rechnern selbst. Platzhalter stehen in `<…>`. Schlüssel und Passwörter stehen nie als Argument auf einer
Kommandozeile, nie in einer Ausgabe und in keinem Log.

Beteiligte Orte:

- **Mini-PC** (kleiner Server): Supabase (PostgreSQL), der Zugangsdienst und später die Abrechnung. Der Dienst wird in
  einem eigenen Ordner `~/abrechnung-build` gebaut; alle Befehle dieser Anleitung für den Mini-PC laufen in
  `~/abrechnung-build/spaces/abrechnung`. Andere Checkouts auf dem Mini-PC werden nicht angefasst.
- **PC** (Desktop): nur für das Übertragen des Codes und die Rauchprobe über das private Netz. Den
  Abrechnungs-Agenten am PC richtet `agent/einrichten.md` ein.
- Der Dienst läuft im Host-Netz und bindet nur `127.0.0.1:8176`. Nach außen geht er erst in Stufe 5, über
  `tailscale serve` als https auf Port 8176 („tailnet only“), wie der Zugangsdienst auf 8173
  (`spaces/zugang/deploy/ausrollen.md`).

Platzhalter:

- `<mini-pc>`: ssh-Ziel des Mini-PC; `<name-des-mini-pc-im-tailnet>`: sein Name im Tailnet, klein geschrieben.
- `<commit>`: der Commit von vibemind-os, der ausgerollt wird; `<Git-Kurz-SHA>` ist seine Kurzform.
- `<ZWEIG-CHECKOUT>`: ein Checkout von vibemind-os am PC auf `<commit>`, nicht der Betriebs-Checkout.
- `<db-container>`, `<db-name>`: dieselben Werte wie `ABRECHNUNG_DB_CONTAINER` und `ABRECHNUNG_DB_NAME` in
  `laufzeit/werte.env`. `<psql>` steht für
  `docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>` auf dem Mini-PC; SQL
  kommt immer über stdin.
- `<rest-container>`: der Container der Daten-Schnittstelle der Supabase (`docker ps` zeigt ihn).
- `<kurzname>`: der Kurzname der Organisation beim Zugangsdienst.

Compose liest `ABRECHNUNG_TAG` bei **jedem** Befehl; ohne Wert bricht schon `down` ab. Darum steht vor jedem
Compose-Befehl die Zuweisung `ABRECHNUNG_TAG=<Tag>`: bei `build` der neue Tag (`<Git-Kurz-SHA>`), sonst der Tag des
gebauten oder laufenden Abbilds (`docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'` zeigt ihn).

Was nur auf dem Mini-PC liegt, im Ordner `laufzeit/` (git-ignoriert, nicht im Abbild, Modus 600): `werte.env`
(Einstellungen ohne Geheimnis), `dsn` (Zugang zur Datenbank), `schluessel` (Dienst-Schlüssel), `aussteller.json`
(wer das Angebot macht) und `preisliste.json` (die echten Preise), mit den Lesewegen dazu `pm-token` (das Token
der pm-Rolle `abrechnung`).

Vorab, für alle Stufen: Claim in `002_Koordination_Live.md` (Mini-PC, Supabase, Schema `abrechnung`, Port 8176) und
im `WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim nichts anfassen und nachfragen.

## Stufe 1: Prüfen und Code übertragen

1. **Port frei?** Auf dem Mini-PC: `ss -ltnH 'sport = :8176'` gibt nichts aus. Lauscht dort schon etwas, anhalten.
   Dieser Schritt liest nur und ändert nichts.
2. **Schema und Rolle noch nicht da?**
   `printf '%s\n' "SELECT (SELECT count(*) FROM information_schema.schemata WHERE schema_name = 'abrechnung'), (SELECT count(*) FROM pg_roles WHERE rolname = 'abrechnung_dienst');" | <psql> -At`
   liefert genau die Zeile `0|0`. Sonst anhalten und klären, woher Schema oder Rolle kommen. Dieser Schritt liest nur und ändert
   nichts.
3. **Daten-Schnittstelle:**
   `docker inspect <rest-container> --format '{{range .Config.Env}}{{println .}}{{end}}' | grep '^PGRST_DB_SCHEMAS='`
   nennt `abrechnung` nicht, und das bleibt so. (Im Container selbst gibt es kein `printenv`; der Befehl zeigt nur
   diese eine Zeile.) Dieser Schritt liest nur und ändert nichts.
4. **Eigenes Ja des Betreibers:** Code auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/abrechnung | ssh <mini-pc> 'mkdir -p ~/abrechnung-build && tar -x -C ~/abrechnung-build'`.
   Das legt nur den Ordner `~/abrechnung-build` an oder überschreibt darin die Dateien des Dienstes; `laufzeit/` ist
   nicht Teil des Archivs und bleibt. Aus dem Zugangsdienst kommt nur der Einlass mit.
5. **Eigenes Ja des Betreibers:** Einstellungen anlegen, auf dem Mini-PC:
   `( umask 077; mkdir -p laufzeit; cp -n deploy/werte.beispiel.env laufzeit/werte.env; touch .env; sed -i '/^ABRECHNUNG_[UG]ID=/d' .env; [ -z "$(tail -c1 .env)" ] || echo >> .env; printf 'ABRECHNUNG_UID=%s\nABRECHNUNG_GID=%s\n' "$(id -u)" "$(id -g)" >> .env )`.
   Das ersetzt in `.env` nur die beiden eigenen Zeilen und hängt sie an; eine schon gesetzte Kennung von Sales
   („Migration 003 und Sales-Anbindung“, Schritt 9) bleibt, auch wenn dieser Schritt wiederholt wird. Dann in
   `laufzeit/werte.env` jeden Platzhalter ersetzen: `VIBEMIND_ZUGANG_ORGANISATION` ist `<kurzname>`, die vier Werte
   `ABRECHNUNG_DB_CONTAINER`, `ABRECHNUNG_DB_HOST`, `ABRECHNUNG_DB_PORT` und `ABRECHNUNG_DB_NAME` beschreiben die
   Datenbank der Supabase (Host `127.0.0.1`, weil der Dienst im Host-Netz läuft). `VIBEMIND_ZUGANG_STUFE_ABRECHNUNG` bleibt auf `aus` und `VIBEMIND_ZUGANG_URL` leer, bis Stufe 5.
6. **Eigenes Ja des Betreibers:** Abbild bauen, auf dem Mini-PC, während dort nichts anderes baut:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`. Das legt nur das Abbild
   `abrechnung/dienst:<Git-Kurz-SHA>` an.

## Stufe 2: Datenbank

Das Schema ist rein zusätzlich: elf neue Tabellen in einem neuen Schema `abrechnung` und eine neue Rolle
`abrechnung_dienst` ohne Anmeldung. `db/002_projekt_und_vertrag.sql` setzt darauf auf: eine weitere Tabelle
`vertrag`, am Angebot Projekt und Sales-Kontakt (der Kunde darf dort leer sein) und am Kunden die Steuernummer.
`db/003_vertrag_weitergabe.sql` setzt auf 002 auf: Am Vertrag lässt sich danach genau einmal eintragen, ob Aufträge
ihn angenommen oder abgelehnt hat (die Weitergabe), und die Rolle `abrechnung_dienst` darf genau diese drei Spalten
schreiben. `db/004_aussteller_abbild.sql` setzt auf 003 auf: Das Angebot bekommt vier Spalten, in denen beim Senden
der Aussteller festgehalten wird; neue Rechte vergibt es nicht. Bestehende Tabellen, Rechte und Rollen außerhalb des
Schemas `abrechnung` ändern alle vier nicht; eine Sicherung fremder Schemas ist darum nicht Teil dieser Stufe. Keine
der vier Dateien lässt sich wiederholen: Ein zweiter Lauf von `db/001_abrechnung.sql` scheitert am vorhandenen Schema,
einer der drei anderen bricht mit „schon eingespielt“ ab, ehe er etwas ändert. Diese Stufe gilt für ein neues
Ausrollen. Läuft die Abrechnung schon mit 001, bringt der Abschnitt „Migration 002“ sie auf den neuen Stand; läuft
sie mit 002, der Abschnitt „Migration 003 und Sales-Anbindung“; läuft sie mit 003, der Abschnitt „Migration 004“.

Was die Datenbank selbst sperrt, mit Triggern für jede Rolle, auch für den Verwalter: Der Verlauf wird nur angehängt.
Fassungen und ihre Positionen ändern sich nie und lassen sich nicht löschen; eine Position entsteht nur in der
Transaktion, die ihre Fassung anlegt, eine bestehende Fassung bekommt also keine dazu. Eine Fassung, die noch nicht
gilt, lässt sich durch eine neue ersetzen: Die alte bleibt als verworfen stehen, in `fassung_verworfen`, und zwar nur
in der Transaktion, die die ersetzende anlegt, und nur, solange sie nach der Uhr der Datenbank noch nicht gilt; eine
neue ersetzt höchstens eine. Unter den nicht verworfenen Fassungen kommt jeder Tag höchstens einmal vor, und eine neue
gilt nach allen anderen; das prüft die Datenbank beim Festschreiben, und zwar nur in READ COMMITTED. Das Anlegen einer
Fassung stellt READ COMMITTED darum selbst ein, gleich was Rolle oder Datenbank als
`default_transaction_isolation` vorgeben; ebenso „Vertrag unterschrieben“ und das Berichtigen eines Angebots, die
nach der Sperre des Angebots den Stand danach sehen müssen. Die übrigen schreibenden Wege des Dienstes übernehmen die
Vorgabe und sind für READ COMMITTED gebaut, die Vorgabe von PostgreSQL; unter REPEATABLE READ oder SERIALIZABLE
scheitern gleichzeitige Änderungen dort öfter mit „Bitte noch einmal versuchen“ (die Probe des Speichers in Stufe 3
prüft die Vorgabe). Ein
Paket und seine Zeilen ändern sich nie und lassen sich nicht löschen; ausgeblendet wird ein Paket nur durch eine Zeile
in `paket_ausgeblendet`. An diese beiden Tabellen wird nur angehängt. Ein Angebot entsteht nur als Entwurf in Version
1, ohne Nummer und ohne Felder des Sendens; danach ändert es sich nur auf den Wegen des Kerns (Entwurf bearbeiten,
senden, verwerfen; ein gesendetes nur noch annehmen, ablehnen oder zurückziehen; eine Entscheidung wird nur mit Grund
berichtigt; ein zurückgezogenes ändert sich nie mehr), und seine Zeilen ändern sich nur, solange es ein Entwurf ist.
Absage-, Rückzugs- und Berichtigungsgrund stehen ohne Leerzeichen am Rand. Mit 002 kommt dazu: Ein Vertrag entsteht
nur zu einem angenommenen Angebot und nur für den Kunden, der dazu gehört; er wird nie geändert oder gelöscht, nur
die Weitergabe aus 003 lässt sich an ihm einmal eintragen. Ein
Angebot mit Vertrag ändert sich nicht mehr, auch nicht durch Berichtigen. Ein Entwurf darf zwischen Kunde und Projekt
wechseln; ab dem Senden stehen Projekt und Sales-Kontakt fest wie der Kunde. Mit 004 kommt dazu: Die vier Spalten des
Ausstellers lassen sich nur beim Senden füllen, alle vier oder keine; danach ändern sie sich auf keinem Weg mehr.
Leeren (TRUNCATE) ist bei Verlauf, Fassung, Position, Paket, Paketzeile, verworfenen Fassungen, ausgeblendeten
Paketen, Angebot, Angebotszeilen und Vertrag gesperrt. Dazu kommen die Rechte der Rolle `abrechnung_dienst` (Schritt
4): Sie ändert nur Kunden, Angebote und den Zähler, legt Verträge nur an (und trägt an ihnen nur die Weitergabe ein)
und löscht nur Zeilen eines Entwurfs.

Was die Datenbank nicht prüft, nur der Dienst (Kern und Schnittstelle): wer welchen Weg gehen darf (Mensch oder
Agent), die Bestätigung beim Annehmen eines abgelaufenen Angebots (die Datenbank nimmt `angenommen` auch nach
`gueltig_bis` an, mit oder ohne Bestätigung), dass kein Angebot aus einem ausgeblendeten Paket entsteht (ein Angebot
kennt sein Paket nicht, seine Zeilen sind Abschriften), die Preise einer Zeile gegen die Preisliste und dass ein
Angebot beim Senden seinen Aussteller festhält (die Datenbank nimmt es auch ohne an). Wer an der
Schnittstelle vorbei mit SQL schreibt, umgeht diese Regeln.

1. **Eigenes Ja des Betreibers:** Probelauf auf der echten Datenbank, in **einer** Transaktion mit `ROLLBACK`, auf dem
   Mini-PC:
   `( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' db/001_abrechnung.sql; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, letzte Zeile `ROLLBACK`. Er hinterlässt nichts, auch keine Rolle, und sperrt keine
   bestehende Tabelle. Bei einem Fehler: anhalten, nichts einspielen.
2. **Eigenes Ja des Betreibers:** `db/001_abrechnung.sql` einspielen, auf dem Mini-PC:
   `<psql> < db/001_abrechnung.sql`.
3. **Eigenes Ja des Betreibers:** `db/002_projekt_und_vertrag.sql`, danach `db/003_vertrag_weitergabe.sql` und zuletzt
   `db/004_aussteller_abbild.sql` einspielen, auf dem Mini-PC: `<psql> < db/002_projekt_und_vertrag.sql`, dann
   `<psql> < db/003_vertrag_weitergabe.sql`, dann `<psql> < db/004_aussteller_abbild.sql`. Erwartung je Datei: kein
   Fehler, letzte Zeile `COMMIT`. Jede Datei ist eine Transaktion: Bricht sie ab, hat sie nichts geändert. Dann
   anhalten, klären und die folgenden nicht einspielen. Ohne 003 und 004 läuft der Dienst dieses Stands nicht:
   Verträge und Angebote lesen und schreiben scheitert dann mit „gestört“.
4. **Rechte prüfen:**
   `printf '%s\n' "SELECT grantee, table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) FROM information_schema.role_table_grants WHERE table_schema = 'abrechnung' GROUP BY 1, 2 ORDER BY 1, 2;" | <psql>`
   zeigt keine Zeile für `anon`, `authenticated` oder `PUBLIC`. Für `abrechnung_dienst` steht dort genau:
   `angebot` mit `INSERT,SELECT,UPDATE`, `angebot_zeile` mit `DELETE,INSERT,SELECT`, `kunde` und `zaehler` mit
   `INSERT,SELECT,UPDATE`, und `fassung`, `fassung_verworfen`, `paket`, `paket_ausgeblendet`, `paket_zeile`,
   `position`, `verlauf` und `vertrag` mit `INSERT,SELECT`. Zeilen
   für den Besitzer der Tabellen (den Benutzer, mit dem `<psql>` läuft) sind normal. Steht dort mehr, den Rückweg
   dieser Stufe gehen und klären. Die Rechte aus 003 gelten nur für Spalten und stehen darum nicht in dieser Liste;
   sie prüft die Probe des Speichers in Stufe 3. Dieser Schritt liest nur und ändert nichts.
5. **Eigenes Ja des Betreibers:** Datenbank-Zugang des Dienstes, auf dem Mini-PC: `bash deploy/db_abrechnung.sh`. Das
   erlaubt der Rolle `abrechnung_dienst` die Anmeldung, setzt ihr ein frisch erzeugtes Passwort und schreibt
   `laufzeit/dsn` (Modus 600). Das Passwort erscheint nirgends.

## Stufe 3: Aussteller, Schlüssel und Dienst

Compose hängt drei Dateien in den Container: `laufzeit/dsn` (Stufe 2), `laufzeit/aussteller.json` und
`laufzeit/schluessel`. Alle drei liegen bereit, bevor in dieser Stufe ein Container startet; fehlt eine, bricht der
Dienst den Start ab und nennt den Namen der Einstellung.

Wer auf einem Angebot als Aussteller steht: Druckt oder sendet jemand mit Anmeldung einen Entwurf, liest der Dienst
die Firmendaten der Organisation beim Zugangsdienst (`GET /v1/firmendaten`). Hat `<kurzname>` dort keine, gilt
`laufzeit/aussteller.json`; für den Dienst-Schlüssel gilt sie immer. Jede andere Marke braucht eigene Firmendaten,
bevor sie druckt oder sendet: Ein Admin trägt sie auf der Verwaltungsseite des Zugangsdienstes ein, sonst antwortet
der Dienst mit 409 und einem Satz dazu. Darum zuerst den Zugangsdienst auf den Stand mit Firmendaten bringen
(`spaces/zugang/deploy/ausrollen.md`, „Ergänzung 004: Firmendaten“), dann die Firmendaten der anderen Marken
eintragen lassen, dann diesen Stand der Abrechnung starten. Sind die Firmendaten nicht lesbar, antwortet er auf
Drucken und Senden eines Entwurfs mit 503. Ein gesendetes Angebot behält den Aussteller, mit dem es gesendet wurde;
eines ohne festgehaltenen Aussteller druckt `laufzeit/aussteller.json`.

1. **Diesen Schritt führt der Betreiber selbst aus:** die Angaben des Ausstellers ablegen, auf dem Mini-PC:
   `( umask 077; cp -n deploy/aussteller.beispiel.json laufzeit/aussteller.json )`, dann in
   `laufzeit/aussteller.json` die vier Felder mit den echten Angaben füllen: `name` (nicht leer), `anschrift`
   (Zeilen mit `\n` getrennt), `mail` (darf leer sein) und `hinweis` (der Satz zur Umsatzsteuer). Die Datei
   `laufzeit/aussteller.json` kommt vom Betreiber und gehört nie ins Repo; wann sie auf einem Angebot steht,
   sagt der Absatz oben. Zum Senden gelten Grenzen: `name` höchstens 300 Zeichen, `anschrift` 1000, `mail` 300 und
   `hinweis` 2000, dazu keine Tabulatoren und keine anderen Steuerzeichen; Zeilenumbrüche sind in Ordnung. Was darüber
   liegt, druckt der Dienst im Entwurf, das Senden lehnt er mit einer Meldung ab. Liegt die Datei schon, prüft der
   Betreiber sie daran, bevor der neue Stand startet. Dieser Befehl nennt je Feld nur `ok` oder `passt nicht`, nie den
   Inhalt:
   `python3 -c "import json, re; d = json.load(open('laufzeit/aussteller.json', encoding='utf-8')); [print(f, 'ok' if len(d[f].strip()) <= n and not re.search(r'[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f]', d[f].strip()) else 'passt nicht') for f, n in (('name', 300), ('anschrift', 1000), ('mail', 300), ('hinweis', 2000))]"`.
2. **Diesen Schritt führt der Betreiber selbst aus:** den Dienst-Schlüssel erzeugen, auf dem Mini-PC:
   `( umask 077; openssl rand -hex 32 > laufzeit/schluessel )`. Der Wert erscheint nirgends. Danach zeigt
   `stat -c '%a %s' laufzeit/schluessel` den Modus `600` und die Größe `65`. Der Schlüssel öffnet den Dienst auf den
   Stufen `aus` und `melden` als „Betreiber“, auf `scharf` nicht mehr. Er verlässt `laufzeit/` auf dem Mini-PC nie:
   Gelesen wird er nur im Container `abrechnung` (Dienst, Einspielen, Rauchprobe mit `--mit-schluessel`). Er wird nie
   in der App gesetzt und nie in eine Umgebungsdatei geschrieben, die andere Programme lesen, auch keine, die Agenten
   lesen. Der Reiter der App arbeitet ohne ihn, nur mit der Anmeldung der App (Stufe 5).
3. **Eigenes Ja des Betreibers:** Probe des Speichers auf der echten Datenbank:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo "Rückgabe $?"`.
   Sie ruft jede lesende Abfrage des Dienstes für `<kurzname>` auf, fragt als Rolle des Dienstes
   `show default_transaction_isolation` ab, prüft, ob 002, 003 und 004 eingespielt sind, fragt die Rechte der Rolle an
   den Spalten des Vertrags ab und versucht in einer Transaktion, die immer zurückgerollt wird, Verlauf, Fassung und
   Vertrag zu ändern (am Vertrag den Namen und den Kunden) und zu löschen und `paket`, `paket_zeile`,
   `fassung_verworfen`, `paket_ausgeblendet` und `vertrag` zu leeren. Sie schreibt nichts. Erwartung jetzt:
   zweiundzwanzig Zeilen mit `ok`, drei Zeilen mit `OFFEN` (noch kein Verlauf, keine Fassung und kein Vertrag, also nichts, woran
   sich Ändern und Löschen prüfen ließen) und `Rückgabe 3`. Eine der Zeilen mit `ok` ist `ok schema_002 eingespielt`;
   steht dort `FEHLER schema_002 eingespielt`, fehlt Schritt 3 von Stufe 2. Ebenso `ok schema_003 eingespielt`;
   `FEHLER schema_003 eingespielt` heißt, 003 aus Schritt 3 von Stufe 2 fehlt. Dasselbe gilt für
   `ok schema_004 eingespielt`, `FEHLER schema_004 eingespielt` und 004. Eine andere ist
   `ok isolation read committed`: Die Rolle beginnt jede Transaktion in READ COMMITTED, wofür die
   schreibenden Wege des Dienstes gebaut sind. Steht dort `FEHLER isolation read committed`, stellen Rolle oder
   Datenbank REPEATABLE READ oder SERIALIZABLE ein; das Anlegen einer Fassung gelänge trotzdem (es stellt READ
   COMMITTED selbst ein), aber gleichzeitige Änderungen an Angeboten, Kunden und Paketen scheiterten öfter. Steht dort
   irgendein `FEHLER`: anhalten, den Dienst nicht starten und klären; für die Isolation zeigt
   `printf '%s\n' "SELECT setdatabase, setrole, setconfig FROM pg_db_role_setting;" | <psql>`, wo sie gesetzt ist.
   Eine Änderung daran braucht ein eigenes Ja.
4. **Eigenes Ja des Betreibers:** Dienst starten, auf dem Mini-PC:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Das startet nur den Container
   `abrechnung`, auf der Stufe `aus`: Nur der Dienst-Schlüssel öffnet.
5. **Läuft er?** `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose ps abrechnung` zeigt `healthy`,
   `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` nennt `Stufe aus`, und
   `docker exec abrechnung python -m spaces.abrechnung.deploy.rauchprobe --mit-schluessel` zeigt neun Zeilen mit
   `ok` (darunter die Kopfzeilen der Seiten `/`, `/angebot` und `/pflege`). Dieser Schritt liest nur und ändert
   nichts.

## Stufe 4: Preisliste einspielen

Die erste Preisliste kommt per Datei, mit dem Dienst-Schlüssel, über `deploy/einspielen.py`. Der Schlüssel öffnet
nur auf den Stufen `aus` und `melden`; darum steht diese Stufe vor dem Wechsel auf `scharf`. Danach geht die Pflege
über die Seite `/pflege` (im Reiter der App, sobald dort Menschen über den Zugangsdienst hineinkommen, also ab
Stufe 5): Kunden anlegen und ändern, Pakete anlegen (ein Paket ändert sich nicht; statt es zu ändern, wird ein neues
angelegt und das alte ausgeblendet) und neue Fassungen der Preisliste. Pflegen dürfen dort nur Menschen; ein Agent
sieht die Seite nur lesend. Eine Fassung lässt sich weder ändern noch löschen, auch nicht vom Betreiber: Eine, die
noch nicht gilt, wird auf der Seite durch eine neue ersetzt (die alte bleibt als verworfen stehen); ein falscher
Preis in einer schon geltenden wird nur durch eine neue Fassung mit einem späteren `gueltig_ab` abgelöst.

1. **Diesen Schritt führt der Betreiber selbst aus:** die Preisliste ablegen, auf dem Mini-PC:
   `( umask 077; cp -n deploy/preisliste.beispiel.json laufzeit/preisliste.json )`, dann in
   `laufzeit/preisliste.json` die erfundenen Einträge durch die echten ersetzen. Die Datei `laufzeit/preisliste.json`
   kommt vom Betreiber und gehört nie ins Repo. Form: `gueltig_ab` als `JJJJ-MM-TT` (heute oder früher, sobald Pakete
   dabei sind), je Position `schluessel` (a–z, 0–9 und `_`), `name`, `einheit` (`stunde`, `einmalig` oder
   `monat`), `preis_cent` in ganzen Cent und `text`; je Paket `name` und `zeilen` mit `schluessel` und
   `menge_hundertstel` (100 ist eins). Nirgends eine Kommazahl.
2. **Eigenes Ja des Betreibers:** einspielen, auf dem Mini-PC, im laufenden Container:
   `docker exec -i abrechnung python -m spaces.abrechnung.deploy.einspielen preisliste /dev/stdin < laufzeit/preisliste.json`.
   Die Datei kommt über stdin in den Container und wird dort nicht abgelegt; Adresse (`127.0.0.1:8176`, die
   Vorgabe) und Dienst-Schlüssel (`ABRECHNUNG_SCHLUESSEL_FILE`) hat der Container schon. Das prüft erst die ganze
   Datei und schickt dann die Fassung und danach jedes Paket an den laufenden Dienst.
   Erwartung: „Fassung ab … angelegt“, je Paket „angelegt“, zuletzt „Fertig“. Was die Ausgabe sonst sagt:
   „Nichts gesendet“ heißt, Datei oder Einstellung passen nicht (die Meldung nennt Eintrag und Feld); angelegt ist
   nichts, also die Datei berichtigen und diesen Schritt wiederholen (eigenes Ja). „Fassung … nicht angelegt“ heißt
   ebenso, dass nichts angelegt ist. „Fassung … nicht bestätigt“ heißt, die Anfrage ging hinaus, aber keine Antwort
   kam zurück: Ob die Fassung steht, ist offen; die Ausgabe sagt, wie man es prüft (diesen Schritt wiederholen, eigenes
   Ja; steht die Fassung schon, lehnt der Dienst eine zweite ab). Scheitert ein Paket, steht die Fassung schon und
   bleibt; die Ausgabe nennt die angelegten und die fehlenden Pakete. Dann die Ursache beheben (ein falsches Paket in
   der Datei berichtigen) und nur die fehlenden Pakete nachholen (eigenes Ja):
   `docker exec -i abrechnung python -m spaces.abrechnung.deploy.einspielen pakete /dev/stdin < laufzeit/preisliste.json`.
   Das legt nur Pakete an, die es unter ihrem Namen (ohne Unterschied von Groß- und Kleinschreibung) noch nicht gibt,
   und lässt die Fassung, wie sie ist.
3. **Eigenes Ja des Betreibers:** die Probe des Speichers wiederholen, jetzt mit Verlauf und Fassung, im laufenden
   Container: `docker exec abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo "Rückgabe $?"`.
   Erwartung: sechsundzwanzig Zeilen mit `ok`, darunter `isolation read committed`, `schema_002 eingespielt`,
   `schema_003 eingespielt`, `schema_004 eingespielt`,
   `verlauf aendern gesperrt`, `verlauf loeschen gesperrt`, `fassung aendern gesperrt`, `fassung loeschen gesperrt`,
   `fassung_verworfen leeren gesperrt`, `paket_ausgeblendet leeren gesperrt`, `paket leeren gesperrt`,
   `paket_zeile leeren gesperrt` und `vertrag leeren gesperrt`, dazu genau eine Zeile
   `OFFEN nicht pruefbar: vertrag aendern und loeschen (noch kein Eintrag)`, denn einen Vertrag gibt es noch nicht,
   und `Rückgabe 3`. Steht dort ein `FEHLER`, anhalten und nicht weiterschalten.

## Stufe 5: Bereich und Einlass

Bis hier öffnet nur der Dienst-Schlüssel. In dieser Stufe kommt der Einlass dazu: Der Dienst fragt den
Zugangsdienst, wer anfragt, und lässt nur hinein, wer den Bereich `abrechnung` hat. Die drei Einstellungen stehen in
`laufzeit/werte.env`:

- `VIBEMIND_ZUGANG_URL`: die Adresse des Zugangsdienstes; https, oder http nur zum eigenen Rechner. Auf dem Mini-PC
  ist das `http://127.0.0.1:8173` (besser `127.0.0.1` als `localhost`). Eine andere Adresse gilt als leer.
- `VIBEMIND_ZUGANG_ORGANISATION`: `<kurzname>`, seit Stufe 1 gesetzt.
- `VIBEMIND_ZUGANG_STUFE_ABRECHNUNG`: `aus`, `melden` oder `scharf`. Fehlt sie, gilt `aus`; jeder unbekannte Wert gilt
  als `scharf`.

Seit Welle 1a kommt eine vierte Einstellung dazu, die diese Stufe noch nicht braucht: `VIBEMIND_ZUGANG_UEBER`, der
Kurzname der übergeordneten Organisation. Nur mit ihr nimmt der Dienst Anfragen für eine andere Marke als `<kurzname>`
an (Kopf `X-VibeMind-Organisation`, nur auf `melden` und `scharf`). Leer bekommt jede andere Marke 403. Gesetzt wird
sie nach der Ausroll-Liste von Welle 1a (`docs/operations/2026-12-14-orga-marken-welle-1a-ausrollen.md`, Schritt 3).

Was die Stufen tun: Auf `aus` öffnet nur der Dienst-Schlüssel. Auf `melden` öffnet er weiter, und dazu kommt hinein,
wen der Zugangsdienst mit dem Bereich `abrechnung` kennt; was `scharf` ablehnen würde, steht gebündelt im Log. Auf
`scharf` kommt nur hinein, wen der Zugangsdienst erlaubt; der Dienst-Schlüssel öffnet nicht mehr. Jeder Wechsel
braucht ein eigenes Ja und hat einen Rückweg (unten).

1. **Zugangsdienst da?** Auf dem Mini-PC: `curl -fsS http://127.0.0.1:8173/gesund` zeigt `{"gesund":true}`. Sonst
   zuerst den Zugangsdienst ausrollen (`spaces/zugang/deploy/ausrollen.md`). Dieser Schritt liest nur und ändert
   nichts.
2. **Eigenes Ja des Betreibers:** Bereich `abrechnung` bei der Organisation eintragen: auf der Verwaltungsseite des
   Zugangsdienstes (`https://<name-des-mini-pc-im-tailnet>:8173/verwaltung`, als Betreiber angemeldet) in der Zeile
   der Organisation `<kurzname>` bei „Bereiche“ `abrechnung` ergänzen und speichern. Mitglieder oder Schlüssel mit
   einer eigenen Liste von Bereichen brauchen `abrechnung` auch dort.
3. **Eigenes Ja des Betreibers:** in `laufzeit/werte.env` `VIBEMIND_ZUGANG_URL=http://127.0.0.1:8173` und
   `VIBEMIND_ZUGANG_STUFE_ABRECHNUNG=melden` eintragen. Das ändert nur die Datei; der laufende Dienst liest sie erst
   beim nächsten Start.
4. **Einstellungen prüfen, bevor die Stufe wechselt:**
   `grep -E '^VIBEMIND_ZUGANG_(URL|ORGANISATION|STUFE_ABRECHNUNG)=' laufzeit/werte.env` zeigt genau drei Zeilen: die
   Adresse beginnt mit `https://` oder `http://127.0.0.1`, die Organisation ist `<kurzname>`, die Stufe ist `melden`.
   Und `curl -fsS "$(grep -m1 '^VIBEMIND_ZUGANG_URL=' laufzeit/werte.env | cut -d= -f2-)/gesund"` zeigt
   `{"gesund":true}`. Fehlt die Adresse oder gilt sie nicht, startet der Dienst trotzdem, nur mit einer Warnung im
   Log; auf `melden` kommt dann keine Anmeldung durch, auf `scharf` antwortet er auf jede Anfrage mit 503. Dieser
   Schritt liest nur und ändert nichts.
5. **Eigenes Ja des Betreibers:** Dienst mit der neuen Stufe neu erzeugen:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`.
6. **Läuft er auf `melden`?** `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` nennt
   `Stufe melden`, `docker logs abrechnung 2>&1 | grep -c 'ohne gültige VIBEMIND_ZUGANG_URL'` zeigt `0` (der neu
   erzeugte Container hat ein frisches Log), und `docker exec abrechnung python -m spaces.abrechnung.deploy.rauchprobe --mit-schluessel` zeigt
   neun Zeilen mit `ok`. Dieser Schritt liest nur und ändert nichts.
7. **Eigenes Ja des Betreibers:** Netzweg öffnen, auf dem Mini-PC:
   `tailscale serve --bg --https=8176 http://127.0.0.1:8176` (ggf. mit `sudo`). Danach zeigt `tailscale serve status`
   8176 neben den bisherigen Freigaben. Die Freigaben der anderen Dienste bleiben, wie sie sind. Wer das vorher und
   nachher vergleicht, vergleicht sortiert: `tailscale serve status` gibt einen Teil seiner Liste bei jedem Aufruf in
   anderer Reihenfolge aus.
8. **Rauchprobe über das private Netz**, am PC im `<ZWEIG-CHECKOUT>` (Python mit `httpx`):
   `ABRECHNUNG_ADRESSE=https://<name-des-mini-pc-im-tailnet>:8176 python -m spaces.abrechnung.deploy.rauchprobe`.
   Erwartung: vier Zeilen mit `ok`. Ohne `--mit-schluessel` verlässt der Dienst-Schlüssel den Mini-PC nicht. Dieser
   Schritt liest nur und ändert nichts.
9. **Einige Tage beobachten:** `docker logs abrechnung 2>&1 | grep 'zugang-einlass dienst=abrechnung'`. Jede Zeile
   hat die Form `zugang-einlass dienst=abrechnung stufe=melden art=<art> ueber=<alt|-> anzahl=<n>`. `ueber=alt` heißt:
   Die Anfrage kam nur mit dem Dienst-Schlüssel hinein (`art=alter_schluessel`), `scharf` würde sie ablehnen.
   Außer den eigenen Läufen von Rauchprobe und Einspielen soll es solche Zeilen nicht geben. `art=bereich_fehlt`
   heißt, jemandem fehlt der Bereich `abrechnung`; `art=nicht_erreichbar`, der Zugangsdienst hat nicht geantwortet
   (auf `scharf` wäre das ein 503). Dieser Schritt liest nur und ändert nichts.
10. **Adresse noch einmal prüfen, bevor `scharf` gilt:** Ohne gültige Adresse antwortet der Dienst auf `scharf` auf
    jede Anfrage mit 503. `grep -E '^VIBEMIND_ZUGANG_(URL|STUFE_ABRECHNUNG)=' laufzeit/werte.env` zeigt die Adresse
    mit `https://` oder `http://127.0.0.1` am Anfang und die Stufe `melden`, und
    `curl -fsS "$(grep -m1 '^VIBEMIND_ZUGANG_URL=' laufzeit/werte.env | cut -d= -f2-)/gesund"` zeigt
    `{"gesund":true}`. Sonst nicht wechseln. Dieser Schritt liest nur und ändert nichts.
11. **Eigenes Ja des Betreibers:** auf `scharf` wechseln: in `laufzeit/werte.env`
    `VIBEMIND_ZUGANG_STUFE_ABRECHNUNG=scharf` setzen und den Dienst neu erzeugen:
    `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Danach öffnet der Dienst-Schlüssel
    nicht mehr. Kunden, Pakete und neue Fassungen pflegen angemeldete Menschen dann über die Seite `/pflege`; nur
    eine Preisliste per Datei (`deploy/einspielen.py`) braucht den Rückweg auf `melden`.
12. **Abschluss prüfen:** `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` nennt `Stufe scharf`,
    `docker logs abrechnung 2>&1 | grep -c 'ohne gültige VIBEMIND_ZUGANG_URL'` zeigt `0`, und `docker exec abrechnung python -m spaces.abrechnung.deploy.rauchprobe` zeigt vier Zeilen mit `ok`. Dieser
    Schritt liest nur und ändert nichts.

## Migration 002

Dieser Abschnitt bringt eine Abrechnung, die mit 001 schon läuft (Stufe 1 bis 5), auf
`db/002_projekt_und_vertrag.sql`: Angebote an ein Projekt, die Steuernummer am Kunden und den Vertrag. Was die
Datenbank daran sperrt, steht in Stufe 2. Bei einem neuen Ausrollen gehört 002 schon zu Stufe 2 (Schritt 3), und
dieser Abschnitt entfällt. Der Claim von oben gilt auch hier (Mini-PC, Supabase, Schema `abrechnung`, Port 8176). Von
Schritt 2 bis Schritt 7 ist die Abrechnung nicht erreichbar. Die Datei 002 prüft zuerst und bricht ab, ehe sie etwas
ändert, wenn 002 schon eingespielt ist oder ein Sales-Kontakt in einer Organisation bei zwei Kunden steht. Der Weg
zurück steht unter „Rückweg“ (der vierte bis sechste Punkt). Das Abbild dieses Stands braucht auch 003: Schritt 4
spielt darum nach 002 gleich `db/003_vertrag_weitergabe.sql` ein; der Rückweg von 003 geht dann vor dem von 002.
Ebenso braucht es 004, das in Schritt 4 zuletzt kommt; dessen Rückweg („Migration 004“) geht vor beiden. Die
Weitergabe an Aufträge beginnt, sobald dieses Abbild läuft und die Lesewege `ABRECHNUNG_PM_URL` gesetzt haben: Dann
startet der Nachholer. Solange pm-claw den Stand aus „Migration 003 und Sales-Anbindung“, Schritt 1 noch nicht hat,
bleibt jede Weitergabe offen und hinterlässt nur eine Zeile im Log; das ist harmlos, endgültig abgelehnt wird so nichts.
Gleich nach jenem Schritt 1 meldet der Nachholer den ganzen Rückstand nach, also jeden Vertrag zu einem Angebot an ein
Projekt, mit je einem Telegram aus pm-claw. Sales kommt erst mit „Migration 003 und Sales-Anbindung“ ab Schritt 8.

1. **Eigenes Ja des Betreibers:** Code des neuen Stands auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>` auf dem
   neuen `<commit>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/abrechnung | ssh <mini-pc> 'mkdir -p ~/abrechnung-build && tar -x -C ~/abrechnung-build'`.
   Wie in Stufe 1 überschreibt das nur die Dateien des Dienstes; `laufzeit/` bleibt. Der laufende Container merkt
   davon nichts, er läuft aus seinem Abbild.
2. **Eigenes Ja des Betreibers:** Dienst anhalten, denn 002 verlangt das, und zwar vor der Sicherung: Dann schreibt
   zwischen Sicherung und 002 niemand mehr. Auf dem Mini-PC zuerst den laufenden Tag notieren:
   `docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'` zeigt ihn hinter dem Doppelpunkt (der Filter trifft
   genau den Container `abrechnung`), er ist `<voriger-Tag>` für den Rückweg. Dann
   `ABRECHNUNG_TAG=<voriger-Tag> docker compose stop abrechnung`. Das hält nur den Container `abrechnung` an.
3. **Eigenes Ja des Betreibers:** Sicherung des Schemas, auf dem Mini-PC:
   `( umask 077; docker exec <db-container> pg_dump -U supabase_admin -d <db-name> --schema=abrechnung > laufzeit/sicherung-abrechnung-$(date +%F).sql ); echo "Rückgabe $?"`.
   Erwartung: `Rückgabe 0`, und `ls -l laufzeit/sicherung-abrechnung-*.sql` zeigt eine Datei mit dem Datum im Namen,
   Modus `-rw-------` und mehr als null Bytes. Die Datei enthält Kunden und Angebote: Sie bleibt in `laufzeit/` auf dem
   Mini-PC und gehört nie ins Repo. Scheitert die Sicherung, anhalten und den Dienst mit `<voriger-Tag>` wieder starten
   (Rückweg, sechster Punkt).
4. **Eigenes Ja des Betreibers:** 002 einspielen, auf dem Mini-PC: `<psql> < db/002_projekt_und_vertrag.sql`, also
   `docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>` mit der Datei auf
   stdin. Erwartung: kein Fehler, letzte Zeile `COMMIT`. Die Datei ist eine Transaktion: Bricht sie ab, hat sie nichts
   geändert. Meldet sie „schon eingespielt“, ist 002 schon da. Meldet sie „doppelte Sales-Kontakte“, steht in einer
   Organisation ein Sales-Kontakt bei zwei Kunden. In beiden Fällen anhalten, klären und den Dienst mit
   `<voriger-Tag>` wieder starten (Rückweg, sechster Punkt). Steht 002, danach ebenso
   `<psql> < db/003_vertrag_weitergabe.sql`, mit derselben Erwartung. Bricht 003 ab, hat es nichts geändert; dann
   ebenso anhalten, klären und den Dienst mit `<voriger-Tag>` wieder starten (Rückweg, sechster Punkt). 002 bleibt
   dabei eingespielt; soll es zurück, gilt der fünfte Punkt unter „Rückweg“. Steht auch 003, zuletzt ebenso
   `<psql> < db/004_aussteller_abbild.sql`, mit derselben Erwartung. Bricht 004 ab, hat es nichts geändert; dann
   ebenso anhalten, klären und den Dienst mit `<voriger-Tag>` wieder starten (Rückweg, sechster Punkt). 002 und 003
   bleiben dabei eingespielt.
5. **Rechte prüfen:** der Befehl aus Stufe 2, Schritt 4. Erwartung genau wie dort, also für `abrechnung_dienst` neu
   `vertrag` mit `INSERT,SELECT` und keine Zeile für `anon`, `authenticated` oder `PUBLIC`. Steht dort mehr,
   anhalten und klären. Dieser Schritt liest nur und ändert nichts.
6. **Eigenes Ja des Betreibers:** Abbild mit dem neuen Stand bauen, auf dem Mini-PC, während dort nichts anderes baut:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`. Das legt nur das Abbild
   `abrechnung/dienst:<Git-Kurz-SHA>` an; das Abbild mit `<voriger-Tag>` bleibt für den Rückweg. Bevor Schritt 7 es
   startet, muss gelten, was Stufe 3 oben zum Aussteller sagt.
7. **Eigenes Ja des Betreibers:** Container mit dem neuen Abbild neu erzeugen:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Stufe und Einstellungen in
   `laufzeit/werte.env` bleiben, wie sie sind.
8. **Eigenes Ja des Betreibers:** Probe des Speichers im laufenden Container:
   `docker exec abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo "Rückgabe $?"`. Erwartung: nur
   Zeilen mit `ok`, darunter `ok schema_002 eingespielt`, `ok schema_003 eingespielt`,
   `ok schema_004 eingespielt`, `ok vertraege lesen` und `ok vertrag leeren gesperrt`, außer
   `OFFEN nicht pruefbar: vertrag aendern und loeschen (noch kein Eintrag)`,
   solange es keinen Vertrag gibt. Nach Stufe 4 und ohne Vertrag sind das sechsundzwanzig Zeilen mit `ok`, diese eine
   Zeile mit `OFFEN` und `Rückgabe 3`; sobald es einen Vertrag gibt, neunundzwanzig Zeilen mit `ok` und
   `Rückgabe 0`. Steht dort irgendein `FEHLER`: anhalten und klären. `FEHLER schema_002 eingespielt` heißt, Schritt 4
   hat 002 nicht eingespielt, `FEHLER schema_003 eingespielt`, er hat 003 nicht eingespielt,
   `FEHLER schema_004 eingespielt`, er hat 004 nicht eingespielt. Führt das Klären nicht
   weiter, zuerst, falls 004 eingespielt ist, die ersten beiden Punkte des Rückwegs unter „Migration 004“; ist 003
   eingespielt, danach unter „Rückweg der Migration 003 und der Sales-Anbindung“ die beiden Punkte, die den Dienst
   anhalten und 003 zurücknehmen; die Datei 002 verweigert sich sonst. Danach gelten unter
   „Rückweg“ die drei Punkte der Migration 002 (vierter bis sechster): Dienst anhalten (steht er schon, entfällt das),
   002 zurücknehmen, vorigen Stand starten. Bei `FEHLER schema_003 eingespielt` entfällt der Rückweg von 003, es
   bleiben diese drei Punkte; bei `FEHLER schema_002 eingespielt` nur der vierte und der sechste, denn dann gibt es
   weder 002 noch 003 zurückzunehmen.
9. **Eigenes Ja des Betreibers:** Rauchprobe im laufenden Container:
   `docker exec abrechnung python -m spaces.abrechnung.deploy.rauchprobe` zeigt vier Zeilen mit `ok`. Auf den Stufen
   `aus` und `melden` zeigt `docker exec abrechnung python -m spaces.abrechnung.deploy.rauchprobe --mit-schluessel`
   neun Zeilen mit `ok`. `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` nennt dieselbe Stufe
   wie vorher.

## Lesewege

Dieser Abschnitt schließt die Abrechnung lesend an Aufträge (pm-claw, über pm-mcp mit der Rolle `abrechnung`) und an
Sales an (zwei Lesefunktionen in Sales, die nur `abrechnung_dienst` ausführen darf). Die Abrechnung schreibt dabei
nichts in pm-claw oder Sales. Vorher muss die Abrechnung mit Migration 002 laufen; bei einem neuen Ausrollen folgt
dieser Abschnitt nach Stufe 5. Der Claim von oben gilt auch hier, dazu für pm-claw (`<pm-claw-ordner>`) und das
Schema `<sales-schema>`. Das Skript `db/abrechnung-bruecke.sql` und die Rauchprobe `smoke.sh` gehören zu sales-claw
und pm-claw, nicht zu diesem Repo. Der Weg zurück steht unter „Rückweg“ (die ersten drei Punkte).

Voraussetzung für pm-claw: Der Checkout `<pm-claw-ordner>` auf dem Mini-PC steht auf einem Stand mit der Rolle
`abrechnung` (pm-claw `main` nach dem Merge von Teil B). Erst dieser Stand kennt die Rolle und reicht
`PM_TOKEN_ABRECHNUNG` aus seiner `.env` an pm-mcp weiter; ein älterer Stand lässt das Token draußen, auch wenn es in
der `.env` steht. pm-mcp wird aus diesem Stand gebaut (Schritt 7); Schritt 5 prüft den Stand, bevor ein Token
entsteht. Den Checkout bringt diese Anleitung nicht auf den neuen Stand. Wer ihn bewegt, notiert vorher den Stand, aus
dem das laufende pm-mcp gebaut ist (`<voriger-pm-claw-stand>`).

Platzhalter dieses Abschnitts:

- `<sales-schema>`: das Schema von Sales, `sales` oder `sales_` mit Kleinbuchstaben, Ziffern und `_`.
- `<post-besitzer>`: der Besitzer der Post in Sales, dessen eingegangene Mails die Abrechnung sehen darf (die Spalte
  `besitzer` in `post_mails`). Das Skript nimmt dafür nur Buchstaben ohne Umlaute, Ziffern, Punkt, Unterstrich, Plus,
  Bindestrich und das At-Zeichen an, ohne Leerzeichen.
- `<SALES-CHECKOUT>`: ein Checkout von sales-claw am PC, nicht der Betriebs-Checkout; `<sales-commit>`: der Commit von
  sales-claw, dessen Skript eingespielt wird.
- `<pm-claw-ordner>`: der Ordner von pm-claw auf dem Mini-PC (dort liegen seine Compose-Datei und seine `.env`);
  `<pm-mcp-port>`: der Port, auf dem pm-mcp an `127.0.0.1` lauscht.
- `<voriger-pm-claw-stand>`: der Commit von pm-claw, aus dem das laufende pm-mcp vor diesem Abschnitt gebaut war.
- `<bekannter-projekt-slug>`: der Slug eines Projekts in pm-claw, zu dem es in der Abrechnung schon einen Entwurf
  an ein Projekt mit Sales-Kontakt gibt (die Spalte `projekt_ref` des Angebots).

1. **Gleiche Datenbank?**
   `printf '%s\n' "SELECT string_agg(nspname, ',' ORDER BY nspname) FROM pg_namespace WHERE nspname IN ('abrechnung', '<sales-schema>');" | <psql> -At`
   liefert genau `abrechnung,<sales-schema>`. Sonst anhalten: Sales liegt in einer anderen Datenbank als die
   Abrechnung, und der Leseweg zu Sales (S3) trägt dann nicht. Dieser Schritt liest nur und ändert nichts.
2. **Rolle da?** `printf '%s\n' "SELECT count(*) FROM pg_roles WHERE rolname = 'abrechnung_dienst';" | <psql> -At`
   liefert `1`. Sonst anhalten: Die Rolle entsteht mit `db/001_abrechnung.sql`. Dieser Schritt liest nur und ändert
   nichts.
3. **Eigenes Ja des Betreibers:** das Skript aus sales-claw einspielen, am PC:
   `git -C <SALES-CHECKOUT> cat-file blob <sales-commit>:db/abrechnung-bruecke.sql | ssh <mini-pc> 'docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name> -v schema=<sales-schema> -v besitzer=<post-besitzer>'`.
   `cat-file blob` statt `show`, weil `show` die Zeilenenden nach autocrlf umwandeln kann; `cat-file` gibt die Datei so,
   wie sie im Commit steht. Das Skript legt in `<sales-schema>` die beiden Funktionen `lead_fuer_abrechnung` und
   `mails_fuer_abrechnung` an (oder ersetzt sie) und erlaubt nur `abrechnung_dienst`, sie auszuführen. Es ist eine
   Transaktion: Bricht es ab, hat es nichts geändert. Erwartung: kein Fehler, letzte Zeile `COMMIT`. Jede Meldung des
   Skripts beginnt mit „abrechnung-bruecke:“; jede davon heißt anhalten und klären. Es prüft zuerst und legt erst
   danach etwas an: „Rolle abrechnung_dienst fehlt“ (zuerst die Abrechnung einspielen), „-v besitzer=<Post-Besitzer>
   fehlt“, „-v besitzer= enthaelt unzulaessige Zeichen“ (erlaubt sind nur die Zeichen, die oben bei `<post-besitzer>`
   stehen), „-v schema= ist kein zulaessiger Schemaname“, „<sales-schema>.leads fehlt“ und
   „<sales-schema>.post_mails fehlt oder ist alt“ (dann fehlt in Sales der Stand der Post-Sammelstelle mit
   `richtung`).
4. **Rechte prüfen:**
   - `printf '%s\n' "SELECT has_function_privilege('abrechnung_dienst', '<sales-schema>.lead_fuer_abrechnung(uuid)', 'EXECUTE'), has_function_privilege('sales_app', '<sales-schema>.lead_fuer_abrechnung(uuid)', 'EXECUTE'); SELECT has_function_privilege('abrechnung_dienst', '<sales-schema>.mails_fuer_abrechnung(uuid, integer)', 'EXECUTE'), has_function_privilege('sales_app', '<sales-schema>.mails_fuer_abrechnung(uuid, integer)', 'EXECUTE');" | <psql> -At`
     liefert für beide Funktionen je eine Zeile `t|f`: Die Abrechnung darf sie ausführen, die Rolle von Sales nicht.
   - `printf '%s\n' "SELECT has_table_privilege('abrechnung_dienst', '<sales-schema>.leads', 'SELECT');" | <psql> -At`
     liefert `f`: Die Abrechnung liest die Tabellen von Sales nie direkt.
   - `printf '%s\n' "SELECT routine_name, grantee FROM information_schema.routine_privileges WHERE routine_schema = '<sales-schema>' AND routine_name IN ('lead_fuer_abrechnung', 'mails_fuer_abrechnung') ORDER BY 1, 2;" | <psql> -At`
     nennt für beide Funktionen nur `abrechnung_dienst` und den Eigentümer (den Benutzer, mit dem `<psql>` läuft),
     keine Zeile für `PUBLIC`, `anon`, `authenticated`, `service_role` oder `sales_app`.

   Weicht etwas ab, anhalten und den zweiten Punkt des Rückwegs (`REVOKE`) erwägen. Dieser Schritt liest nur und
   ändert nichts.
5. **Stand von pm-claw?** `grep -c '^ *PM_TOKEN_ABRECHNUNG:' <pm-claw-ordner>/docker-compose.yml` liefert `1`: Die
   Compose-Datei von pm-claw reicht das Token an pm-mcp weiter. Liefert es `0`, ist der Stand von pm-claw zu alt
   (siehe Voraussetzung oben): anhalten, noch kein Token anlegen. Dieser Schritt liest nur und ändert nichts.
6. **Diesen Schritt führt der Betreiber selbst aus:** das Token der pm-Rolle `abrechnung`, auf dem Mini-PC. Zuerst
   zeigt `grep -c '^PM_TOKEN_ABRECHNUNG=' <pm-claw-ordner>/.env` die Zahl `0`; sonst steht dort schon ein Token, dann
   anhalten und klären. Ist `laufzeit/pm-token` ein leeres Verzeichnis (Docker legt es an, solange die Datei fehlt,
   siehe „Nicht geprüft, offene Punkte“), es zuerst mit `rmdir` entfernen. Dann
   `( umask 077; openssl rand -hex 32 > laufzeit/pm-token )`, danach
   `[ -z "$(tail -c1 <pm-claw-ordner>/.env)" ] || echo >> <pm-claw-ordner>/.env; printf 'PM_TOKEN_ABRECHNUNG=%s\n' "$(cat laufzeit/pm-token)" >> <pm-claw-ordner>/.env`.
   Der erste Teil setzt ein Zeilenende, falls die `.env` ohne eines endet; sonst klebte das Token an der letzten
   Zeile. Nichts davon erscheint in einer Ausgabe. Das Token steht nur in diesen beiden Dateien; `laufzeit/pm-token`
   gehört nie ins Repo.
7. **Eigenes Ja des Betreibers:** pm-mcp aus dem Stand von pm-claw bauen und mit dem neuen Token neu erzeugen, auf
   dem Mini-PC, während dort nichts anderes baut: zuerst `cd <pm-claw-ordner> && docker compose build pm-mcp`, danach
   `cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp`. **Reihenfolge:** pm-mcp aus `main` von pm-claw
   erst neu erzeugen, wenn der Ablauf in pm-claw `docs/ausrollen-pipeline-teil-f.md` fertig ist (dort bis
   Schritt 3), also wenn die Spalte aus Teil D in der Datenbank steht. Die Rolle `abrechnung` (Teil B) kommt in
   `main` nur zusammen mit Teil D bis F, und der Server aus Teil D liest diese Spalte. Davor bricht der Betrieb.
   Ohne den Bau startete `up` nur das alte Abbild, und das kennt die Rolle `abrechnung` nicht. Der Bau ersetzt nur das Abbild von pm-mcp; `up` erzeugt nur dessen
   Container neu, die übrigen Dienste von pm-claw laufen weiter. Danach die Rauchprobe von pm-claw (`smoke.sh` aus
   pm-claw, in dessen Ordner). Steht dort ein `FEHLER`, anhalten und klären. Rückweg dafür, mit eigenem Ja:
   `<pm-claw-ordner>` zurück auf `<voriger-pm-claw-stand>` bringen und mit denselben beiden Befehlen bauen und neu
   erzeugen.
8. **pm-mcp antwortet am eigenen Rechner?**
   `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:<pm-mcp-port>/mcp` liefert `401` (ohne Token kommt
   niemand hinein). Liefert es etwas anderes oder nichts, läuft pm-mcp nicht auf diesem Rechner oder nicht auf diesem
   Port: anhalten. Eine Adresse zu einem anderen Rechner bräuchte https und ist nicht Teil dieser Anleitung. Dieser
   Schritt liest nur und ändert nichts.
9. **Eigenes Ja des Betreibers:** in `laufzeit/werte.env` eintragen:
   `ABRECHNUNG_PM_URL=http://127.0.0.1:<pm-mcp-port>/mcp`. `ABRECHNUNG_SALES_SCHEMA=<sales-schema>` nur, wenn das
   Schema nicht `sales` ist. Das ändert nur die Datei; der laufende Dienst liest sie erst beim nächsten Start.
10. **Eigenes Ja des Betreibers:** Code des neuen Stands auf den Mini-PC bringen, wie Migration 002, Schritt 1. Der
    laufende Container merkt davon nichts.
11. **Eigenes Ja des Betreibers:** Abbild bauen, auf dem Mini-PC, während dort nichts anderes baut:
    `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`. Das legt nur das Abbild
    `abrechnung/dienst:<Git-Kurz-SHA>` an.
12. **Eigenes Ja des Betreibers:** Container neu erzeugen:
    `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Der Dienst liest jetzt die Adresse von
    pm-mcp und das Token. Ist eines davon falsch (Adresse ungültig, Token-Datei fehlt, ist leer oder kürzer als 32
    Zeichen), startet er nicht und nennt nur den Namen der Einstellung. Stufe und übrige Einstellungen bleiben.
13. **Probe der Quellen:**
    `docker exec abrechnung python -m spaces.abrechnung.deploy.quellen_probe; echo "Rückgabe $?"`. Sie fragt pm-claw
    nach `digest` und ruft beide Funktionen in Sales mit einer zufälligen Kennung auf, als Rolle des Dienstes, und gibt
    nie einen Wert aus. Erwartet sind drei Zeilen mit `ok` (`ok pm-claw digest`, `ok sales kontakt lesen`,
    `ok sales mails lesen`) und `Rückgabe 0`. `AUS pm-claw nicht eingerichtet` mit `Rückgabe 3` heißt, der Container
    kennt `ABRECHNUNG_PM_URL` nicht (Schritt 9 oder 12 fehlt). `FEHLER pm-claw digest` heißt, pm-mcp antwortet nicht
    oder nimmt das Token nicht an: Token oder Adresse (Schritt 6, 8 und 9), oder pm-mcp läuft nicht aus dem Stand von
    pm-claw mit der Rolle `abrechnung` (Voraussetzung oben, Schritt 5 und 7: Stand zu alt oder nicht neu gebaut).
    `FEHLER sales kontakt lesen` oder `FEHLER sales mails lesen` heißt, Funktion, Schema oder Recht fehlen (Schritt 3
    und 4) oder die Datenbank antwortet nicht. Dazu nennt
    `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` am Ende `Aufträge an`. Steht dort `AUS` oder
    `FEHLER`: anhalten und klären; führt das nicht weiter, gelten unter „Rückweg“ die ersten drei Punkte. Dieser
    Schritt liest nur und ändert nichts.
14. **Vorausfüllen in der Seite:** Die Probe der Quellen fragt pm-claw nur nach `digest`; ob die Seite Kontakt und
    Projekt wirklich liest, zeigt erst ein Angebot. Der Betreiber öffnet von Hand in der Abrechnung, angemeldet als
    Mitglied, das Angebote senden darf, einen vorhandenen Entwurf mit Sales-Kontakt an das Projekt
    `<bekannter-projekt-slug>` (in der Liste „Projekt `<bekannter-projekt-slug>`“). Erwartet: Unter den Feldern steht
    „Vorausgefüllt aus Sales und Aufträge. Bitte prüfen.“, der Name des Empfängers ist gefüllt (aus dem Sales-Kontakt),
    und die Anschrift trägt die Rechnungsadresse des Projekts aus Aufträgen (K3, wenn sie dort beantwortet ist). Nicht
    auf „Senden“ klicken und nichts speichern; die Seite danach ohne Speichern verlassen. Steht dort „Vorausfüllen
    nicht möglich“ oder „Teilweise vorausgefüllt“, nennt der Hinweis den Satz des Dienstes: anhalten und mit den
    Hinweisen zu den `FEHLER`-Zeilen aus Schritt 13 klären. Gibt es keinen solchen Entwurf, entfällt dieser Schritt;
    ein Entwurf wird dafür nicht angelegt. Dieser Schritt liest nur und ändert nichts.
15. **Eigenes Ja des Betreibers:** Rauchprobe wie Migration 002, Schritt 9. Der Dienst nennt dieselbe Stufe wie
    vorher.

## Migration 003 und Sales-Anbindung

Dieser Abschnitt bringt eine Abrechnung, die mit Migration 002 und den Lesewegen läuft, auf
`db/003_vertrag_weitergabe.sql` und schließt Sales an: Sales ruft die Abrechnung mit einem eigenen Schlüssel des
Zugangsdienstes über das private Netz (`https://<TAILNET-NAME>:8176`, der Netzweg aus Stufe 5), trägt dort „Vertrag
unterschrieben“ ein, und die Abrechnung gibt den Vertrag an Aufträge (pm-claw) weiter. Der Schlüssel von Sales öffnet
nur die Wege unter `/v1/sales/`, keinen anderen und keine Seite. Jeder Schritt ändert etwas im Betrieb und braucht
sein eigenes Ja; das gilt auch für jeden Punkt des Rückwegs. Der Claim von oben gilt auch hier, dazu für pm-claw
(`<pm-claw-ordner>`), sales-claw und die App. Von Schritt 3 bis Schritt 6 ist die Abrechnung nicht erreichbar. Wer
003 schon mit Stufe 2 oder Migration 002 eingespielt hat, lässt Schritt 2 bis 7 aus; der Nachholer meldet dann gleich
nach Schritt 1 den Rückstand an Aufträge, mit je einem Telegram aus pm-claw (siehe Schritt 6). Der Weg zurück steht unter
„Rückweg der Migration 003 und der Sales-Anbindung“.

Platzhalter dieses Abschnitts:

- `<TAILNET-NAME>`: der Name des Mini-PC im Tailnet, also dasselbe wie `<name-des-mini-pc-im-tailnet>`.
- `<pfad>`: der Pfad der Schlüsseldatei von Sales auf dem Rechner von sales-claw, außerhalb jedes Checkouts.
- `<sales-ui-container>`: der Container sales-ui auf dem Rechner von sales-claw (`docker ps` zeigt ihn);
  `<sales-ui-uid>`: die UID, unter der er läuft (`docker exec <sales-ui-container> id -u`).
- `<kennung>`: die Kennung des Schlüssels von Sales beim Zugangsdienst, ohne `key:`. Sie ist kein Geheimnis.
- `<erfundene-uuid>`: eine frisch erzeugte Kennung, die zu keinem Kontakt gehört
  (`cat /proc/sys/kernel/random/uuid`).

1. **Eigenes Ja des Betreibers:** pm-claw zuerst. Der Checkout `<pm-claw-ordner>` auf dem Mini-PC kommt auf einen
   Stand mit Teil D **und** Teil F; die Teile von pm-claw aus beiden werden zusammen ausgerollt, nach der Anleitung
   von Teil F im Repo pm-claw. In Kürze: `provision.sql` zuerst auf `pm_test` einspielen und die Tests von pm-claw
   laufen lassen, dann auf `pm`; danach pm-mcp aus diesem Stand bauen und neu erzeugen:
   `cd <pm-claw-ordner> && docker compose build pm-mcp`, dann
   `cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp`. Vorher den Stand notieren, aus dem das laufende
   pm-mcp gebaut ist (`<voriger-pm-claw-stand>`). Dazu prüfen, dass das Token der pm-Rolle `abrechnung` aus den
   Lesewegen gesetzt ist, ohne den Wert zu zeigen: `grep -c '^PM_TOKEN_ABRECHNUNG=.\+' <pm-claw-ordner>/.env`
   liefert `1`. Liefert es `0`, anhalten: Dann fehlt Lesewege, Schritt 6. Die neue Spalte in pm-claw ist rein
   zusätzlich; solange die Abrechnung nichts meldet, bleibt sie leer.
2. **Eigenes Ja des Betreibers:** Code des neuen Stands auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>` auf dem
   neuen `<commit>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/abrechnung | ssh <mini-pc> 'mkdir -p ~/abrechnung-build && tar -x -C ~/abrechnung-build'`.
   Wie in Stufe 1 überschreibt das nur die Dateien des Dienstes; `laufzeit/` und `.env` bleiben. Der laufende
   Container merkt davon nichts, er läuft aus seinem Abbild.
3. **Eigenes Ja des Betreibers:** Dienst anhalten, und zwar vor der Sicherung: 003 verlangt es, und dann schreibt
   zwischen Sicherung und 003 niemand mehr. Auf dem Mini-PC zuerst den laufenden Tag notieren:
   `docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'` zeigt ihn hinter dem Doppelpunkt, er ist
   `<voriger-Tag>` für den Rückweg. Dann `ABRECHNUNG_TAG=<voriger-Tag> docker compose stop abrechnung`. Das hält nur
   den Container `abrechnung` an.
4. **Eigenes Ja des Betreibers:** Sicherung des Schemas, auf dem Mini-PC:
   `( umask 077; docker exec <db-container> pg_dump -U supabase_admin -d <db-name> --schema=abrechnung > laufzeit/sicherung-abrechnung-003-$(date +%F).sql ); echo "Rückgabe $?"`.
   Erwartung wie in Migration 002, Schritt 3: `Rückgabe 0` und eine Datei mit dem Datum im Namen, Modus
   `-rw-------` und mehr als null Bytes. Die Datei enthält Kunden, Angebote und Verträge: Sie bleibt in `laufzeit/`
   auf dem Mini-PC und gehört nie ins Repo. Scheitert die Sicherung, anhalten und den Dienst wieder starten:
   `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`.
5. **Eigenes Ja des Betreibers:** 003 einspielen, auf dem Mini-PC: `<psql> < db/003_vertrag_weitergabe.sql`, also
   `docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>` mit der Datei auf
   stdin. Erwartung: kein Fehler, letzte Zeile `COMMIT`. Die Datei ist eine Transaktion: Bricht sie ab, hat sie
   nichts geändert. Meldet sie „schon eingespielt“, ist 003 schon da; meldet sie „zuerst 002 einspielen“, fehlt
   Migration 002. In beiden Fällen anhalten, klären und den Dienst mit `<voriger-Tag>` wieder starten (wie in
   Schritt 4). Danach die Rechte prüfen wie bei 002: Der Befehl aus Stufe 2, Schritt 4 zeigt genau dasselbe wie dort,
   denn 003 vergibt nur Rechte an Spalten. Diese prüft
   `printf '%s\n' "SELECT has_column_privilege('abrechnung_dienst', 'abrechnung.vertrag', 'weitergegeben_am', 'UPDATE'), has_column_privilege('abrechnung_dienst', 'abrechnung.vertrag', 'weitergabe_abgelehnt_am', 'UPDATE'), has_column_privilege('abrechnung_dienst', 'abrechnung.vertrag', 'weitergabe_abgelehnt_grund', 'UPDATE'), has_column_privilege('abrechnung_dienst', 'abrechnung.vertrag', 'kunde_id', 'UPDATE');" | <psql> -At` liefert `t|t|t|f`:
   Die Rolle des Dienstes darf genau die drei Spalten der Weitergabe schreiben, den Kunden nicht. Weicht etwas ab,
   anhalten und klären. Das Abbild dieses Stands braucht auch 004: Danach ebenso
   `<psql> < db/004_aussteller_abbild.sql`, wieder mit `COMMIT` als letzter Zeile. Bricht es ab, hat es nichts
   geändert; dann ebenso anhalten, klären und den Dienst mit `<voriger-Tag>` wieder starten (wie in Schritt 4). 003
   bleibt dabei eingespielt. Der Rückweg von 004 steht unter „Migration 004“.
6. **Eigenes Ja des Betreibers:** Abbild mit dem neuen Stand bauen und den Container damit neu erzeugen, auf dem
   Mini-PC, während dort nichts anderes baut: `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`,
   danach `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Das Abbild mit `<voriger-Tag>`
   bleibt für den Rückweg. Bevor es startet, muss gelten, was Stufe 3 oben zum Aussteller sagt. Ohne 003 liefe das
   neue Abbild nicht: Verträge lesen und schreiben scheiterte dann mit
   „gestört“. Weil `ABRECHNUNG_PM_URL` gesetzt ist, startet jetzt auch der Nachholer: Er gibt alle fünf Minuten
   jeden noch offenen Vertrag zu einem Angebot an ein Projekt an Aufträge weiter, das erste Mal eine Minute nach dem
   Start. Verträge, die vor 003 entstanden sind, meldet er dabei alle, mit je einem Telegram aus pm-claw.
   `docker logs abrechnung 2>&1 | grep 'Sales-Schlüssel' | tail -n 1` nennt noch `Sales-Schlüssel: aus …`, denn die
   Kennung fehlt bis Schritt 9.
7. **Eigenes Ja des Betreibers:** Probe des Speichers im laufenden Container:
   `docker exec abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo "Rückgabe $?"`. Erwartung: nur
   Zeilen mit `ok`, darunter `ok schema_003 eingespielt`, `ok schema_004 eingespielt`,
   `ok recht weitergegeben_am schreiben`,
   `ok recht weitergabe_abgelehnt_am schreiben`, `ok recht weitergabe_abgelehnt_grund schreiben`,
   `ok kein recht kunde_id schreiben` und, sobald es einen Vertrag gibt, `ok vertrag kunde aendern gesperrt`; außer
   `OFFEN nicht pruefbar: vertrag aendern und loeschen (noch kein Eintrag)`, solange es keinen Vertrag gibt. Ohne
   Vertrag sind das sechsundzwanzig Zeilen mit `ok`, diese eine Zeile mit `OFFEN` und `Rückgabe 3`; mit Vertrag
   neunundzwanzig Zeilen mit `ok` und `Rückgabe 0`. Steht dort irgendein `FEHLER`: anhalten und klären.
   `FEHLER schema_003 eingespielt` heißt, Schritt 5 hat 003 nicht eingespielt, `FEHLER schema_004 eingespielt`,
   er hat 004 nicht eingespielt. Führt das Klären nicht weiter, gilt
   „Rückweg der Migration 003 und der Sales-Anbindung“ ab dem Punkt, der den Dienst anhält.
8. **Eigenes Ja des Betreibers:** den Programm-Schlüssel für Sales anlegen. Den legt der Betreiber selbst an und gibt
   ihn nicht aus der Hand. Auf der Verwaltungsseite des Zugangsdienstes
   (`https://<TAILNET-NAME>:8173/verwaltung`, als Betreiber angemeldet) in der Organisation `<kurzname>` unter
   „Schlüssel“ mit „+ Schlüssel anlegen“ einen Schlüssel „Sales“ ohne Mitglied anlegen und danach in seiner Zeile
   als eigene Bereiche nur `abrechnung` wählen und speichern. Der Klartext erscheint nur einmal. Er geht direkt als
   Datei auf den Rechner von sales-claw und nie in ein Log, ein Ticket, einen Chat, auf eine Kommandozeile oder in den
   Scrollback des Terminals. Dort zuerst `sudo -v` (damit keine Frage nach dem Passwort dazwischenkommt), dann
   `read -rs schluessel && printf '%s' "$schluessel" | sudo sh -c 'umask 377; cat > <pfad>' && sudo chown <sales-ui-uid> <pfad>; unset schluessel`:
   `read -rs` zeigt den eingefügten Klartext nicht an, Eingabe mit der Eingabetaste abschließen; `printf` ist in die
   Shell eingebaut, der Wert steht so auf keiner Kommandozeile; `unset` löscht ihn danach. Die Datei hat dann Modus 400 und gehört der UID des Containers sales-ui:
   `sudo stat -c '%a %u %s' <pfad>` zeigt `400`, `<sales-ui-uid>` und mehr als null Bytes. Den angezeigten Klartext
   danach schließen; gespeichert ist beim Zugangsdienst nur sein Fingerabdruck.
9. **Eigenes Ja des Betreibers:** die Kennung des Schlüssels in der Abrechnung eintragen. Die Kennung ist das Feld
   `id` des Schlüssels „Sales“ in der Antwort von `GET /v1/verwaltung/<kurzname>/schluessel` des Zugangsdienstes
   (die Verwaltungsseite zeigt sie nicht als Text; diese Antwort enthält keinen Klartext). Sie gehört als Zeile
   `ABRECHNUNG_SALES_KENNUNG=<kennung>` in die Datei `.env` im Ordner des Dienstes, neben `ABRECHNUNG_UID`, nicht in
   `laufzeit/werte.env`: Compose setzt den Wert aus `.env` und überdeckt damit jeden Eintrag in
   `laufzeit/werte.env`. Auf dem Mini-PC:
   `( umask 077; touch .env; sed -i '/^ABRECHNUNG_SALES_KENNUNG=/d' .env; [ -z "$(tail -c1 .env)" ] || echo >> .env; printf 'ABRECHNUNG_SALES_KENNUNG=%s\n' '<kennung>' >> .env )`.
   Das ersetzt nur diese eine Zeile; `ABRECHNUNG_UID` und `ABRECHNUNG_GID` bleiben. Prüfen, ohne den Wert zu zeigen:
   `grep -c '^ABRECHNUNG_SALES_KENNUNG=.\+' .env` liefert `1`. Dann den Container neu erzeugen:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Danach nennt
   `docker logs abrechnung 2>&1 | grep 'Sales-Schlüssel' | tail -n 1` die Startzeile
   `Sales-Schlüssel: an (Kennung gesetzt)`. Steht dort `aus`, kommt die Kennung nicht im Container an: die Zeile in
   `.env` prüfen. Rauchprobe auf dem Rechner von sales-claw, mit dem Schlüssel aus `<pfad>`, der dabei auf keiner
   Kommandozeile steht:
   `printf 'header = "Authorization: Bearer %s"\n' "$(sudo cat <pfad>)" | curl -sS -K - -w ' %{http_code}\n' https://<TAILNET-NAME>:8176<weg>`.
   Erwartet für `GET /v1/sales/kontakte/<erfundene-uuid>/angebote` (`<weg>` ist dieser Pfad): der Rumpf
   `{"angebote":[]}` und der Status `200`. Für `GET /v1/ich` mit demselben Schlüssel: der Status `403`, denn der
   Schlüssel von Sales öffnet nur die Sales-Wege. Kommt dort etwas anderes, anhalten und klären.
10. **Eigenes Ja des Betreibers:** sales-claw anschließen, auf dem Rechner von sales-claw, in der `.env` des
    Basis-Ladens (nie in der Datei eines einzelnen Ladens): `ABRECHNUNG_URL=https://<TAILNET-NAME>:8176` und
    `ABRECHNUNG_SCHLUESSEL_HOST=<pfad>` eintragen, je eine Zeile; eine vorhandene Zeile desselben Namens ersetzen,
    nicht doppeln. sales-ui bekommt die Datei schreibgeschützt eingehängt; ohne die Einstellung hängt es eine leere
    Datei ein, und Sales bleibt ohne Abrechnung. Dann nur den Container sales-ui nach der Anleitung von sales-claw neu
    erzeugen. Prüfen: Bei einem Kontakt erscheint der Reiter „Angebote“ und zeigt die Angebote mit Nummer zu diesem
    Kontakt. Erscheint er nicht, anhalten und klären; Schlüssel und Kennung stehen in keinem Log.
11. **Eigenes Ja des Betreibers:** die App (voice) nach ihrer eigenen Anleitung auf den neuen Stand bringen. Erst
    dieser Stand zeigt unter „Heute“ den Hinweis „Vertrag unterschrieben“ mit der nächsten Phase; die Phase setzt der
    Mensch weiter selbst. Ohne ihn läuft alles andere, nur der Hinweis fehlt.

## Rückweg der Migration 003 und der Sales-Anbindung

Von hinten nach vorn, jeder Punkt für sich und jeder mit eigenem Ja. Ein Punkt, dessen Schritt nie erreicht wurde,
entfällt; kam 003 mit Stufe 2 oder Migration 002 und wurde Sales nie angeschlossen, entfallen die ersten beiden.
Diese Punkte kommen vor denen unter „Rückweg“: Der Rückweg von 002 weigert sich, solange 003 eingespielt ist. Ist 004
eingespielt, kommt dessen Rückweg noch davor („Migration 004“). Wer nur Sales trennen will, geht die ersten beiden
Punkte; 003 und die Weitergabe an Aufträge bleiben dann, und der Dienst läuft weiter.

- **Eigenes Ja des Betreibers:** Sales trennen, auf dem Rechner von sales-claw: in der `.env` des Basis-Ladens die
  Zeilen `ABRECHNUNG_URL=` und `ABRECHNUNG_SCHLUESSEL_HOST=` entfernen und den Container sales-ui nach der Anleitung
  von sales-claw neu erzeugen. Der Reiter „Angebote“ verschwindet. Danach die Schlüsseldatei mit `sudo rm <pfad>`
  löschen.
- **Eigenes Ja des Betreibers:** Schlüssel widerrufen und Kennung leeren: zuerst auf der Verwaltungsseite des
  Zugangsdienstes den Schlüssel „Sales“ widerrufen (ohne Kennung gälte ein noch gültiger Schlüssel von Sales wie
  jeder Agent). Dann auf dem Mini-PC `sed -i '/^ABRECHNUNG_SALES_KENNUNG=/d' .env` und
  `ABRECHNUNG_TAG=<laufender-Tag> docker compose up -d --no-deps abrechnung`; die Startzeile nennt danach
  `Sales-Schlüssel: aus …`.
- **Eigenes Ja des Betreibers:** Rückweg von 003, zuerst den Dienst anhalten:
  `ABRECHNUNG_TAG=<laufender-Tag> docker compose stop abrechnung`. Erst danach 003 zurücknehmen: Das neue Abbild
  liefe ohne 003 nicht, Verträge lesen und schreiben scheiterte mit „gestört“.
- **Eigenes Ja des Betreibers:** 003 zurücknehmen, auf dem Mini-PC:
  `<psql> < db/rueckweg/003_vertrag_weitergabe_zurueck.sql`. Er entfernt die Weitergabe am Vertrag auch mit Daten:
  Eine Meldung nennt, wie viele Verträge eine Weitergabe oder eine abgelehnte Weitergabe hatten; beide Marken gehen
  verloren, die Verträge selbst bleiben. Die Marken lassen sich wiederherstellen: Nach erneutem Einspielen von 003
  meldet der Nachholer alle Verträge zu Angeboten an ein Projekt noch einmal, und Aufträge antwortet bei gleicher
  Nummer mit `neu: false`, ohne neue Aktivität und ohne Telegram. Ein Rückweg, der sich wie der von 002 weigerte,
  wäre nach der ersten Weitergabe unbrauchbar. Die Sicherung aus „Migration 003 und Sales-Anbindung“, Schritt 4
  (oder, kam 003 mit Migration 002, die aus Migration 002, Schritt 3) bleibt liegen.
- **Eigenes Ja des Betreibers:** Abbild des vorigen Stands starten:
  `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung` (`<voriger-Tag>` aus „Migration 003 und
  Sales-Anbindung“, Schritt 3, oder, kam 003 mit Migration 002, aus Migration 002, Schritt 2). Danach mit der Rauchprobe wie in Migration 002, Schritt 9 prüfen, ob er läuft.
- **Eigenes Ja des Betreibers:** pm-claw: Die Spalte bleibt, ebenso das Werkzeug, das die Abrechnung ruft; ohne die
  Abrechnung sind beide harmlos (die Spalte bleibt leer, das Werkzeug ruft niemand). Nur wer pm-mcp trotzdem auf den
  vorigen Stand bringen will: `<pm-claw-ordner>` zurück auf `<voriger-pm-claw-stand>` bringen und mit
  `cd <pm-claw-ordner> && docker compose build pm-mcp` und
  `cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp` bauen und neu erzeugen. Das nimmt auch Teil F
  zurück.

## Migration 004

Dieser Abschnitt bringt eine Abrechnung, die mit 003 läuft, auf `db/004_aussteller_abbild.sql`: Das Angebot bekommt
vier leere Spalten für den Aussteller (Name, Anschrift, Mail, Hinweis), die sich nur beim Senden füllen lassen. Kein
vorhandenes Angebot ändert sich, und nachtragen lässt sich dort nichts. Neue Rechte vergibt 004 nicht. Der Claim von
oben gilt auch hier. Von Schritt 2 bis Schritt 7 ist die Abrechnung nicht erreichbar. Der vorige Stand des Dienstes
läuft mit 004 weiter, auch das Senden: Schritt 7 startet ihn wieder. Den neuen Stand bringen danach Bauen und Starten
wie in Migration 002, Schritt 6 und 7, jeder Schritt mit eigenem Ja; er braucht 004. Vorher prüft der Betreiber die
vorhandene `laufzeit/aussteller.json` an den Grenzen aus Stufe 3, Schritt 1, und es muss gelten, was Stufe 3 oben zum
Aussteller sagt (zuerst der Zugangsdienst, dann die Firmendaten der anderen Marken). Wer 004 schon mit Stufe 2,
Migration 002 oder Migration 003 eingespielt hat, lässt diesen Abschnitt aus. Der Weg zurück steht am Ende dieses
Abschnitts.

1. **Eigenes Ja des Betreibers:** Code des neuen Stands auf den Mini-PC bringen, wie Migration 002, Schritt 1, auf dem
   neuen `<commit>`. Der laufende Container merkt davon nichts, er läuft aus seinem Abbild.
2. **Eigenes Ja des Betreibers:** Dienst anhalten, und zwar vor der Sicherung: 004 verlangt es, und dann schreibt
   zwischen Sicherung und 004 niemand mehr. Auf dem Mini-PC zuerst den laufenden Tag notieren:
   `docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'` zeigt ihn hinter dem Doppelpunkt, er ist
   `<voriger-Tag>`. Dann `ABRECHNUNG_TAG=<voriger-Tag> docker compose stop abrechnung`. Das hält nur den Container
   `abrechnung` an.
3. **Eigenes Ja des Betreibers:** Sicherung des Schemas, auf dem Mini-PC:
   `( umask 077; docker exec <db-container> pg_dump -U supabase_admin -d <db-name> --schema=abrechnung > laufzeit/sicherung-abrechnung-004-$(date +%F).sql ); echo "Rückgabe $?"`.
   Erwartung wie in Migration 002, Schritt 3: `Rückgabe 0` und eine Datei mit dem Datum im Namen, Modus
   `-rw-------` und mehr als null Bytes. Die Datei enthält Kunden, Angebote und Verträge: Sie bleibt in `laufzeit/`
   auf dem Mini-PC und gehört nie ins Repo. Scheitert die Sicherung, anhalten und den Dienst wieder starten
   (Schritt 7).
4. **Eigenes Ja des Betreibers:** Probe auf der echten Datenbank: Migration, Prüfung und Rückweg in **einer**
   Transaktion, die ganz zurückgenommen wird, auf dem Mini-PC:
   `( printf 'BEGIN;\n'; cat db/004_aussteller_abbild.sql db/verify_004.sql db/rueckweg/004_aussteller_abbild_zurueck.sql | tr -d '\r' | grep -v -x -e 'BEGIN;' -e 'COMMIT;' -e 'ROLLBACK;'; printf 'ROLLBACK;\n' ) | <psql>`.
   Erwartung: kein Fehler, in der Ausgabe steht `verify_004 ok`, letzte Zeile `ROLLBACK`. Eine Angebotsnummer
   verbraucht die Probe nicht; nur die innere Reihenfolge der Tabellen überspringt ein paar Zahlen. Auf eine Sperre
   wartet sie höchstens fünf Sekunden und bricht dann ab. Bei einem Fehler: anhalten, nichts einspielen und den Dienst
   wieder starten (Schritt 7).
5. **Eigenes Ja des Betreibers:** 004 einspielen, auf dem Mini-PC: `<psql> < db/004_aussteller_abbild.sql`. Erwartung:
   kein Fehler, letzte Zeile `COMMIT`. Die Datei ist eine Transaktion: Bricht sie ab, hat sie nichts geändert. Meldet
   sie „schon eingespielt“, ist 004 schon da; meldet sie „zuerst 003 einspielen“, fehlt Migration 003. In beiden
   Fällen anhalten, klären und den Dienst wieder starten (Schritt 7).
6. **Eigenes Ja des Betreibers:** Prüfung auf der echten Datenbank, auf dem Mini-PC: `<psql> < db/verify_004.sql`. Sie
   prüft Spalten und Rechte, legt als `abrechnung_dienst` unter einer erfundenen Organisation einen Kunden und zwei
   Entwürfe an, sendet einen mit und einen ohne Aussteller, versucht jede verbotene Änderung und nimmt alles in
   derselben Transaktion zurück. Erwartung: kein Fehler, in der Ausgabe steht `verify_004 ok`, letzte Zeile
   `ROLLBACK`. Bei einem Fehler: anhalten, klären und den Rückweg unten gehen.
7. **Eigenes Ja des Betreibers:** Dienst wieder starten, noch mit dem vorigen Stand:
   `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`. Danach die Rauchprobe wie in Migration
   002, Schritt 9.

Rückweg, jeder Punkt für sich und mit eigenem Ja. Er kommt vor dem Rückweg von 003 und dem von 002; der von 002 weigert
sich, solange 004 eingespielt ist:

- **Eigenes Ja des Betreibers:** Dienst anhalten: `ABRECHNUNG_TAG=<laufender-Tag> docker compose stop abrechnung`. Das
  kommt zuerst, denn der neue Stand liest die vier Spalten und liefe ohne sie nicht.
- **Eigenes Ja des Betreibers:** 004 zurücknehmen, auf dem Mini-PC:
  `<psql> < db/rueckweg/004_aussteller_abbild_zurueck.sql`. Das entfernt die vier Spalten und stellt die Sperren des
  Angebots wieder her; die Angebote bleiben. Die Datei weigert sich, ehe sie etwas ändert, sobald ein Angebot mit
  Aussteller gesendet ist: Diese Angaben stehen nirgends sonst. Dann bleibt 004 eingespielt, und nur der nächste Punkt
  gilt; der vorige Stand läuft auch mit 004. Die vier Spalten liest er nicht, also zeigt er den festgehaltenen
  Aussteller nicht: Bis der neue Stand wieder läuft, keine Druckansicht eines gesendeten Angebots weitergeben. Die
  Sicherung aus Schritt 3 bleibt liegen.
- **Eigenes Ja des Betreibers:** Abbild des vorigen Stands starten:
  `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung` (`<voriger-Tag>` aus Schritt 2 oder, kam 004
  mit Migration 002 oder 003, aus dem Schritt dort, der den Dienst anhält). Danach die Rauchprobe wie in Migration 002,
  Schritt 9. Soll auch 003 zurück, entfällt dieser Punkt, und es geht unter „Rückweg der Migration 003 und der
  Sales-Anbindung“ weiter.

## Rückweg

Von hinten nach vorn, jeder Punkt für sich. Ein Punkt, dessen Stufe nie erreicht wurde, entfällt. Läuft schon 004,
kommt zuerst der Rückweg unter „Migration 004“; läuft schon 003, danach die Punkte unter „Rückweg der Migration 003
und der Sales-Anbindung“. Ohne sie weigert sich der Rückweg von 002. Die ersten drei
Punkte nehmen nur die Lesewege zurück, die nächsten drei nur die Migration 002. Wer ganz zurück will, geht die drei der
Lesewege trotzdem, denn die Rolle `abrechnung_dienst` lässt sich erst entfernen, wenn sie in Sales keine Rechte mehr
hat. Die drei der Migration 002 braucht er nicht: Der Rückweg von 001 (weiter unten) entfernt das ganze Schema samt
`vertrag`.

- **Eigenes Ja des Betreibers:** Rückweg der Lesewege, zuerst pm-claw aus: in `laufzeit/werte.env` den Wert hinter
  `ABRECHNUNG_PM_URL=` leeren und den Container neu erzeugen:
  `ABRECHNUNG_TAG=<laufender-Tag> docker compose up -d --no-deps abrechnung`. Danach antworten die Projekte aus
  Aufträgen mit 503; der Rest der Abrechnung läuft weiter.
- **Eigenes Ja des Betreibers:** die Rechte in Sales zurücknehmen, auf dem Mini-PC:
  `printf '%s\n' 'REVOKE EXECUTE ON FUNCTION <sales-schema>.lead_fuer_abrechnung(uuid), <sales-schema>.mails_fuer_abrechnung(uuid, integer) FROM abrechnung_dienst; REVOKE USAGE ON SCHEMA <sales-schema> FROM abrechnung_dienst;' | <psql>`.
  Die beiden Funktionen bleiben in Sales stehen, nur `abrechnung_dienst` darf sie nicht mehr ausführen; die
  Sales-Kontakte antworten in der Abrechnung dann mit 503.
- **Eigenes Ja des Betreibers:** das Token zurücknehmen: in pm-claw die Zeile `PM_TOKEN_ABRECHNUNG` aus
  `<pm-claw-ordner>/.env` nehmen (`sed -i '/^PM_TOKEN_ABRECHNUNG=/d' <pm-claw-ordner>/.env`) und pm-mcp neu erzeugen:
  `cd <pm-claw-ordner> && docker compose up -d --no-deps pm-mcp`. Danach `rm laufzeit/pm-token`. Ohne das Token
  nimmt pm-mcp die Rolle `abrechnung` nicht mehr an, auch im neuen Stand von pm-claw; den Bau aus Lesewege, Schritt 7
  nimmt dieser Punkt darum nicht zurück (dessen eigener Rückweg steht dort).
- **Eigenes Ja des Betreibers:** Rückweg der Migration 002, zuerst den Dienst anhalten:
  `ABRECHNUNG_TAG=<laufender-Tag> docker compose stop abrechnung`.
- **Eigenes Ja des Betreibers:** 002 zurücknehmen, auf dem Mini-PC:
  `<psql> < db/rueckweg/002_projekt_und_vertrag_zurueck.sql`. Das entfernt `vertrag`, Projekt und Sales-Kontakt am
  Angebot und die Steuernummer am Kunden; die Daten aus der Zeit von 001 bleiben. Die Datei weigert sich, ehe sie etwas
  ändert, wenn es schon einen Vertrag, ein Angebot an ein Projekt oder einen Kunden mit Steuernummer gibt. Ein Angebot
  an ein Projekt zählt in jedem Stand, auch ein verworfener Entwurf, der sich nicht löschen lässt: Das Fenster für
  diesen Punkt schließt sich mit dem ersten Angebot an ein Projekt. Weigert sie sich, anhalten und klären, ob diese
  Daten anderswo festgehalten sind. Die Sicherung aus Migration 002, Schritt 3 bleibt liegen.
- **Eigenes Ja des Betreibers:** Abbild des vorigen Stands starten:
  `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung` (`<voriger-Tag>` aus Migration 002,
  Schritt 2). Danach mit der Rauchprobe wie in Migration 002, Schritt 9 prüfen, ob er läuft.

- **Eigenes Ja des Betreibers:** eine Stufe zurück: in `laufzeit/werte.env` von `scharf` auf
  `VIBEMIND_ZUGANG_STUFE_ABRECHNUNG=melden` oder von `melden` auf `aus` stellen, dann
  `ABRECHNUNG_TAG=<laufender-Tag> docker compose up -d --no-deps abrechnung`. Auf `melden` öffnet der
  Dienst-Schlüssel wieder, auf `aus` nur noch er.
- **Eigenes Ja des Betreibers:** Netzweg schließen, auf dem Mini-PC: `tailscale serve --https=8176 off`. Das nimmt
  nur diese eine Freigabe weg.
- **Eigenes Ja des Betreibers:** den Bereich `abrechnung` auf der Verwaltungsseite des Zugangsdienstes wieder aus der
  Organisation `<kurzname>` nehmen (und aus eigenen Listen von Mitgliedern oder Schlüsseln).
- **Eigenes Ja des Betreibers:** Dienst stoppen und entfernen: `ABRECHNUNG_TAG=<laufender-Tag> docker compose down`.
  Das betrifft nur den Container `abrechnung`; Dateien unter `laufzeit/` bleiben.
- **Eigenes Ja des Betreibers:** der Rolle die Anmeldung wieder nehmen:
  `printf '%s\n' 'ALTER ROLE abrechnung_dienst WITH NOLOGIN PASSWORD NULL;' | <psql>`, danach `rm laufzeit/dsn`.
- **Eigenes Ja des Betreibers:** Schema und Rolle entfernen: `<psql> < db/rueckweg/001_abrechnung_zurueck.sql`. Das
  löscht **alle** Fassungen, Pakete, Kunden, Angebote und den ganzen Verlauf; die Sperren der Tabellen halten das
  Entfernen des Schemas nicht auf. Ist schon ein Angebot gesendet, vorher klären, ob es anderswo festgehalten ist.
- **Eigenes Ja des Betreibers:** `rm laufzeit/schluessel laufzeit/aussteller.json laufzeit/preisliste.json`, danach
  den Ordner `~/abrechnung-build` und das Abbild `abrechnung/dienst:<Tag>` entfernen.

## Teil E: Druck für Sales

Dieser Abschnitt ist der Anteil der Abrechnung an Pipeline Teil E („Angebot per Mail“). Teil E hat in der Abrechnung
**keine Migration**; es kommt nur ein neuer Weg dazu: `GET /v1/sales/angebote/<angebot-id>/druck?kontakt_ref=<lead>`.
Er liefert das Druck-Blatt eines gesendeten Angebots als HTML, damit Sales daraus das PDF für die Mail erzeugt. Er ist
wie jeder Weg unter `/v1/sales/` nur mit dem Schlüssel von Sales erreichbar. Vorher müssen Migration 003 und die
Sales-Anbindung ausgerollt sein (Schlüssel und Kennung von Sales). Die Reihenfolge über alle Repos steht im Runbook
von sales-claw, `docs/03_RUNBOOK.md`, Abschnitt „Angebot per Mail (Pipeline Teil E)“; dieser Abschnitt hier ist
Schritt 1 davon. Jeder Schritt ändert etwas im Betrieb und braucht sein eigenes Ja, ebenso jeder Punkt des Rückwegs.
Der Claim von oben gilt auch hier. Die Platzhalter sind die der Abschnitte davor (`<pfad>`, `<TAILNET-NAME>`,
`<erfundene-uuid>`, `<voriger-Tag>`, `<Git-Kurz-SHA>`, `<commit>`, `<ZWEIG-CHECKOUT>`, `<mini-pc>`), dazu:

- `<angebot-id>`: die Kennung eines gesendeten Angebots, das zum Testkontakt gehört; `<lead>`: die Kennung dieses
  Kontakts in Sales. Beide stammen aus einem Probe-Angebot, nie aus echten Daten.

1. **Eigenes Ja des Betreibers:** Code des neuen Stands auf den Mini-PC bringen, am PC im `<ZWEIG-CHECKOUT>` auf dem
   neuen `<commit>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/abrechnung | ssh <mini-pc> 'mkdir -p ~/abrechnung-build && tar -x -C ~/abrechnung-build'`.
   Wie in Stufe 1 überschreibt das nur die Dateien des Dienstes; `laufzeit/` und `.env` bleiben. Vorher den laufenden
   Tag notieren (`docker ps --filter 'name=^abrechnung$' --format '{{.Image}}'`); er ist `<voriger-Tag>` für den
   Rückweg.
2. **Eigenes Ja des Betreibers:** Abbild bauen, auf dem Mini-PC, während dort nichts anderes baut:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`. Das legt nur das Abbild
   `abrechnung/dienst:<Git-Kurz-SHA>` an; das Abbild von `<voriger-Tag>` bleibt für den Rückweg.
3. **Eigenes Ja des Betreibers:** Container neu erzeugen:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`. Das betrifft nur den Container
   `abrechnung`; kurz ist die Abrechnung nicht erreichbar. Danach die Rauchprobe wie in Migration 002, Schritt 9
   (`rauchprobe` und `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1` nennen dieselbe Stufe wie
   vorher).
4. **Eigenes Ja des Betreibers:** Rauchprobe des neuen Wegs, auf dem Rechner von sales-claw, mit dem Schlüssel aus
   `<pfad>`, der dabei auf keiner Kommandozeile steht, mit einem gesendeten Probe-Angebot:
   `printf 'header = "Authorization: Bearer %s"\n' "$(sudo cat <pfad>)" | curl -sS -K - -o /dev/null -w '%{http_code}\n' 'https://<TAILNET-NAME>:8176/v1/sales/angebote/<angebot-id>/druck?kontakt_ref=<lead>'`.
   Erwartet: der Status `200`. Mit `<erfundene-uuid>` als `<angebot-id>`: `404`; derselbe Status gilt für ein
   Angebot eines anderen Kontakts, damit Sales nichts über fremde Angebote erfährt. Ein Angebot im Stand Entwurf
   oder verworfen gibt `409`, denn ein Angebot ohne Nummer gibt es für Sales nicht als Druck. Ohne Schlüssel kommt
   `401`, mit der Anmeldung eines Menschen `403`. Kommt etwas anderes, anhalten und klären.
5. **Eigenes Ja des Betreibers:** die übrigen Repos nach dem Runbook von sales-claw (Abschnitt „Angebot per Mail
   (Pipeline Teil E)“): pm-claw, die Datenbank und die Abbilder von sales-claw, die Anbindung an pm-mcp, die
   Rauchprobe von sales-claw, die Probe von Hand und zuletzt die App. Jeder dieser Schritte hat dort sein eigenes Ja.
   Zwischen den Abbildern und der Anbindung enthält das Runbook dort auch das Kopieren von `config/workspace/AGENTS.md`
   ins laufende Volume von sales-claw (mit Prüfung per `md5sum`), sonst bekommt der Agent das neue Werkzeug, aber
   nicht seine Regeln; der Rückweg dort legt die vorige Datei zurück.

Rückweg, jeder Punkt für sich und mit eigenem Ja:

- **Eigenes Ja des Betreibers:** Abbild des vorigen Stands starten:
  `ABRECHNUNG_TAG=<voriger-Tag> docker compose up -d --no-deps abrechnung`. Danach die Rauchprobe wie in
  Migration 002, Schritt 9. Der Weg `…/druck` entfällt damit; Sales kann dann keine Angebots-Mail mehr
  vorbereiten, alles andere läuft weiter.
- Die Datenbank bleibt, wie sie ist: Teil E hat in der Abrechnung nichts eingespielt und braucht keinen Rückweg dafür.
- Den Rückweg der übrigen Repos nennt das Runbook von sales-claw.

## Nicht geprüft, offene Punkte

- Diese Anleitung ist noch nie gelaufen. Es wurde kein Abbild gebaut und kein Container gestartet; Dockerfile,
  Compose-Datei und Anleitung sind nur als Text geprüft (`tests/test_deploy.py`).
- Das Schema lief nur in den Tests gegen ein reines PostgreSQL 17, nie gegen die Supabase des Mini-PC. Der Probelauf
  in Stufe 2 ist der erste Kontakt mit ihr, die Probe des Speichers in Stufe 3 der erste Lauf der Abfragen dort.
- Bei einem Fehler der Verbindung schreibt der Pool der Datenbank-Bibliothek ihren Text ins Log des Dienstes. Darin
  können Rechner, Port und Benutzer stehen, nie das Passwort. Die Probe des Speichers schreibt diese Zeilen nicht.
- Auf `melden` oder `scharf` ohne gültige `VIBEMIND_ZUGANG_URL` startet der Dienst trotzdem und warnt beim Start im
  Log (ohne Wert und ohne Pfad); auf `scharf` antwortet er dann auf alles mit 503 (zu), auf `melden` lässt er nur den
  Dienst-Schlüssel hinein. Darum prüfen Schritt 4 und Schritt 10 in Stufe 5 die Einstellung, bevor die Stufe wechselt.
- Die App zeigt den Reiter „Abrechnung“ erst, wenn sie auf einem Stand mit diesem Reiter läuft und
  `ABRECHNUNG_UI_URL` gesetzt ist (`https://<name-des-mini-pc-im-tailnet>:8176`). Der Reiter arbeitet nur mit
  eingeschalteter Anmeldung der App (`VIBEMIND_ANMELDUNG=an`) und nur auf den Stufen `melden` und `scharf`; auf `aus`
  gar nicht, denn dort öffnet nur der Dienst-Schlüssel, und der kommt nie in die App. Ohne Anmeldung schickt die App
  der Abrechnung nichts mit.
- Der Dienst-Schlüssel verlässt `laufzeit/` auf dem Mini-PC nie. Er wird nie in der App oder in einer
  Umgebungsdatei gesetzt, die andere Programme lesen; wer von außen in den Dienst will, meldet sich über den
  Zugangsdienst an.
- Der Dienst gibt jeder Verbindung zur Datenbank Startoptionen mit (`lock_timeout` 5 s, `statement_timeout` 15 s),
  wie die Probe des Speichers. Ob der Weg zur Datenbank auf dem Mini-PC Startoptionen annimmt (ein Pooler davor könnte
  sie ablehnen), ist ungeprüft; die Probe des Speichers in Stufe 3 zeigt es als Erste.
- Einspielen und die zweite Probe des Speichers laufen per `docker exec` im laufenden Container; nur die erste Probe
  (Stufe 3, Schritt 3, noch ohne laufenden Dienst) läuft über den Compose-Befehl `run`. Beides ist nur als Text
  geprüft.
- Auf `scharf` öffnet der Dienst-Schlüssel nicht mehr. Kunden, Pakete und neue Fassungen pflegen dann angemeldete
  Menschen über die Seite `/pflege`; eine Preisliste per Datei geht nur über den Rückweg auf `melden`, Stufe 4 und
  wieder `scharf`, jeder Schritt mit eigenem Ja. Die Seite `/pflege` ist nur in den Tests im Browser gelaufen, nie
  über den Reiter der App.
- Die Probe des Speichers prüft die Sperren nur an Verlauf, Fassung und Vertrag (ändern, löschen) und an `paket`,
  `paket_zeile`, `fassung_verworfen`, `paket_ausgeblendet` und `vertrag` (leeren), und das als Rolle des Dienstes:
  „gesperrt“ zeigt dort nur, dass der Rolle die Rechte fehlen (ändern, löschen und leeren darf sie dort nichts). Die
  Trigger selbst, die auch den Verwalter sperren, sind nur durch die Tests gegen PostgreSQL 17 belegt, ebenso die
  Sperren beim Einfügen (Positionen nur mit ihrer Fassung, Angebote nur als Entwurf, verworfen nur eine Fassung, die
  noch nicht gilt, je neue Fassung nur eine, ein Vertrag nur zu einem angenommenen Angebot), die Prüfung der Fassungen
  beim Festschreiben und die Sperren gesendeter, entschiedener, zurückgezogener Angebote und solcher mit Vertrag.
- Migration 002 lief nur in den Tests gegen PostgreSQL 17, auch auf einer Datenbank mit Daten aus 001, nie gegen die
  Supabase des Mini-PC. Die Sicherung per `pg_dump` aus Migration 002, Schritt 3 ist nie zurückgespielt worden; wie
  sie zurückkäme, beschreibt diese Anleitung nicht. Das bräuchte eine Klärung und ein eigenes Ja.
- Migration 004 lief nur in den Tests gegen PostgreSQL 17, allein und in der Probe in einer Transaktion, auch auf einer
  Datenbank mit gesendeten Angeboten, nie gegen die Supabase des Mini-PC. Die Probe in Migration 004, Schritt 4 ist der
  erste Kontakt mit ihr.
- Ob Rolle oder Datenbank auf der Supabase des Mini-PC eine andere `default_transaction_isolation` als READ
  COMMITTED einstellen, ist ungeprüft. Die Probe des Speichers in Stufe 3 fragt das als Rolle des Dienstes ab, bevor
  der Dienst startet. Das Anlegen einer Fassung hängt nicht davon ab; es stellt READ COMMITTED selbst ein.
- Der Dienst liest DSN, Dienst-Schlüssel und Aussteller nur beim Start. Nach `deploy/db_abrechnung.sh` oder einer
  neuen Datei braucht er `up -d --no-deps abrechnung` mit eigenem Ja.
- Der Weg lief noch nie gegen pm-mcp und Sales auf dem Mini-PC. Lesewege, Probe der Quellen und das Skript aus
  sales-claw liefen nur in den Tests (gegen eine Attrappe von pm-mcp und ein reines PostgreSQL), nie gegen die
  Supabase des Mini-PC. Ob pm-mcp dort an `127.0.0.1` lauscht (Lesewege, Schritt 8), ist ungeprüft.
- Fehlt `laufzeit/pm-token`, legt Docker beim Erzeugen des Containers dort ein Verzeichnis an, denn Compose hängt die
  Datei immer ein. Das schadet nicht, solange `ABRECHNUNG_PM_URL` leer ist: Dann liest der Dienst das Token nicht. Mit
  gesetzter Adresse bricht der Start ab und nennt `ABRECHNUNG_PM_TOKEN_FILE`. Vor Lesewege, Schritt 6 muss ein
  solches leeres Verzeichnis weg.
- `post_mails` braucht den Stand von `post-sammelstelle.sql` mit `richtung` (24.11.2026). Fehlt er, bricht das Skript
  aus sales-claw ab, ehe es etwas anlegt.
- Sales-Mails sieht die Abrechnung nur vom `<post-besitzer>`: nur eingegangene, nicht sensible Business-Mails, nie
  gelöschte, und den Text nur, wenn die Mail geprüft ist und keine Anweisung an eine KI enthält. Für einen unklaren
  Absender (mehrere Adressen, eine Adresse im Anzeigenamen vor der echten, Gruppen) ordnet Sales die Mail keinem
  Kontakt zu; solche Mails zeigt die Abrechnung nicht.
- Private Sales-Kontakte füllt die Abrechnung nicht vor: Für einen als privat markierten Kontakt, ebenso für einen mit
  Löschantrag, liefern die Funktionen nichts, und die Abrechnung behandelt ihn wie einen unbekannten.
- Bei einem neuen Ausrollen folgt „Lesewege“ nach Stufe 5; Stufe 1 bis 5 richten die Lesewege nicht ein.
- Migration 003 und die Sales-Anbindung liefen nur in den Tests (gegen PostgreSQL 17, eine Attrappe von pm-mcp und
  ohne sales-claw), nie gegen den Mini-PC, pm-claw oder sales-claw im Betrieb. Ob sales-ui die Abrechnung über
  `https://<TAILNET-NAME>:8176` erreicht, zeigt erst der Reiter „Angebote“.
- Die Verwaltungsseite des Zugangsdienstes zeigt die Kennung eines Schlüssels nicht als Text; sie steht nur im Feld
  `id` der Liste der Schlüssel (Migration 003 und Sales-Anbindung, Schritt 9).
- Beim ersten Lauf nach 003 meldet der Nachholer jeden Vertrag zu einem Angebot an ein Projekt, der vor 003 entstand,
  an Aufträge, mit je einem Telegram aus pm-claw.
