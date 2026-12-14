# Organisationen und Marken, Welle 1a: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Schritte, die nur lesen, sagen das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht der Betreiber selbst; diese
Schritte sagen das ebenfalls ausdrücklich.

Welle 1a bringt Abrechnung, Portfolio und Custom Spaces dazu, der aktiven Marke zu folgen (Plan
`docs/superpowers/plans/2026-12-14-orga-marken-welle-1a.md`). Beteiligt sind der Zugangsdienst, die Abrechnung und das
Portfolio auf dem Mini-PC, der Coding-Dienst am PC, das Gehirn (brain-core) und die App. Eine Migration der Datenbank
gibt es in 1a nicht. Neu sind Abfragen, ein Weg im Zugangsdienst und Einstellungen an den Diensten.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Platzhalter stehen in
`<…>`. Schlüssel und Passwörter stehen nie auf einer Kommandozeile, nie in einer Ausgabe und in keinem Log. Die
Platzhalter `<mini-pc>`, `<psql>`, `<db-container>`, `<db-name>`, `<commit>`, `<Git-Kurz-SHA>`, `ZUGANG_TAG`,
`<kurzname-plattform>`, `<marke-kennung>` und `<marke-name>` bedeuten dasselbe wie in der Ausroll-Liste von Welle 0
(`docs/operations/2026-12-14-orga-marken-welle-0-ausrollen.md`). `<psql>` steht für
`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`, SQL kommt immer über stdin.

Zusätzliche Platzhalter:

- `<ZWEIG-CHECKOUT>`: ein Checkout von vibemind-os am PC auf `<commit>`, nicht der Betriebs-Checkout.
- `<betriebs-checkout>`: der Checkout von vibemind-os, aus dem der PC-Betrieb den Coding-Dienst startet.
- `<python>`: das Python der Projektumgebung am PC.
- `<alter-Tag>`: der Tag des Abbilds, das vor dem Schritt lief (`docker ps --format '{{.Names}} {{.Image}}'` zeigt
  ihn).
- `<name-des-mini-pc-im-tailnet>`: der Name des Mini-PC im Tailnet, klein geschrieben.
- `<vm>`: ssh-Ziel der VM, dasselbe wie `CODING_VORSCHAU_VM`.
- `<gitea-org>`: die Organisation in Gitea für Custom Spaces, dieselbe wie `CODING_GITEA_ORG`.
- `<zusatzdatei>`: die Zusatzdatei der Custom Spaces, `CODING_CUSTOM_DATEI` des Coding-Dienstes, sonst
  `%LOCALAPPDATA%\VibeMind\custom-spaces.json` des Benutzers, unter dem der Dienst läuft. `<vergeben-datei>` liegt im
  selben Ordner und heißt `custom-spaces-vergeben.jsonl`.
- `<schluessel-org>`, `<schluessel-name>`: Organisation und Name des Programm-Schlüssels für den Coding-Dienst;
  `<schluessel-kennung>`: seine Kennung (eine uuid, kein Geheimnis, sie steht trotzdem nur auf den Rechnern).
- `<schluesseldatei>`: die Datei am PC, in der der Wert dieses Schlüssels liegt, außerhalb jedes Repos.
- `<wegwerf-port>`, `<dsn-datei>`: ein freier Port am PC und eine Datei im Temp-Ordner für die Wegwerf-Datenbank.
- `<voice-commit>`: der gemergte Stand von voice mit Welle 1a.
- `<marke-b>`: die zweite Marke für die Prüfung in Schritt 7 (in den Tests `markeb`).
- `<db-verwalter>`: der Verwalter-Benutzer der Datenbank `custom-spaces-db` auf der VM (Einrichtung der VM in
  `docs/superpowers/plans/2026-12-01-custom-space-stufe3-4.md`).

Vorab: Claim in `002_Koordination_Live.md` (Mini-PC: Zugangsdienst, Abrechnung, Portfolio, Supabase; PC:
Coding-Dienst, brain-core, Betriebs-voice; VM nur lesend) und im `WORKBOARD.md` setzen und sofort committen; bei
fremdem aktivem Claim nichts anfassen und nachfragen.

Die Reihenfolge in einem Satz: erst Welle 0 und die Proben, dann der Zugangsdienst, dann Abrechnung, Portfolio und
Coding, dann das Gehirn, zuletzt die App. **Zwischen Schritt 2 und Schritt 6 wird die App nicht neu gestartet.** Die
App liest Bereiche und Custom Spaces beim Start. Sie soll sie erst lesen, wenn alle Dienste auf dem neuen Stand sind
und der Coding-Dienst die bisherigen Spaces in die Bereiche von `vibemind` eingetragen hat (Schritt 4). Ist die App
doch neu gestartet worden: nichts zurückdrehen, nach Schritt 4 die Prüfung dort machen und in Schritt 6 wie geplant
neu starten.

**Zurück geht es in umgekehrter Reihenfolge:** erst der Rückweg von Schritt 7, dann 6, 5, 4, 3 und zuletzt 2. Der
Rückweg von Schritt 2 (Zugangsdienst) nie, solange der neue Coding-Dienst aus Schritt 4 läuft: Er trägt Spaces über
die Bereiche-Wege des neuen Zugangsdienstes ein und aus. Gegen den alten Stand scheitert jeder solche Aufruf, der
Space bleibt `bereich_offen`, und ein entfernter Space bliebe in den Bereichen seiner Marke stehen. Also erst den
Rückweg von Schritt 4, dann den von Schritt 2.

## Schritt 1: Voraussetzungen und Proben

**a) Welle 0 ist ausgerollt.** Dieser Schritt liest nur und ändert nichts:

```
printf '%s\n' "SELECT kurzname, art FROM zugang.organisation ORDER BY art, kurzname;" | <psql>
```

Erwartung: genau eine Zeile mit Art `ueber` (`<kurzname-plattform>`), `vibemind` mit Art `marke`. Die App zeigt den
Umschalter der Marke. Sonst **anhalten**: Welle 1a kommt nach Welle 0, zuerst deren Liste bis Schritt 7.

**b) Proben gegen eine Wegwerf-Datenbank am PC.** Was: Die Tests gegen PostgreSQL 17 sind bisher nur mit Speicher im
Gedächtnis gelaufen. Hier laufen die Varianten gegen Postgres: Abrechnung (`organisationen`), Portfolio
(`eingerichtet`) und die Probe des Speichers des Zugangsdienstes (Bereiche eintragen und austragen). Eigenes Ja, weil
ein Container startet. PowerShell im `<ZWEIG-CHECKOUT>`:

1. Wegwerf-Datenbank starten, nur an `127.0.0.1`, ohne Passwort, sie verschwindet beim Stoppen:
   `docker run -d --rm --name orga1a-wegwerf -p 127.0.0.1:<wegwerf-port>:5432 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17-alpine`
2. Probe des Zugangsdienstes (vor den Tests, denn die Tests legen die Rollen `anon` und `authenticated` selbst an und
   räumen sie wieder weg):

   ```
   "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE DATABASE zugang_probe;" | docker exec -i orga1a-wegwerf psql -X -v ON_ERROR_STOP=1 -U postgres
   Get-Content -Raw spaces/zugang/db/001_zugang.sql | docker exec -i orga1a-wegwerf psql -X -v ON_ERROR_STOP=1 -U postgres -d zugang_probe
   Get-Content -Raw spaces/zugang/db/002_ueber_marke.sql | docker exec -i orga1a-wegwerf psql -X -v ON_ERROR_STOP=1 -U postgres -d zugang_probe
   Set-Content -LiteralPath <dsn-datei> -Value 'postgresql://postgres@127.0.0.1:<wegwerf-port>/zugang_probe'
   $env:ZUGANG_DSN_FILE = '<dsn-datei>'
   <python> -m spaces.zugang.deploy.speicher_probe; "Rückgabe $LASTEXITCODE"
   ```

   Erwartung: nur Zeilen mit `ok`, darunter `ok bereich eintragen`, `ok bereich doppelt eintragen: einmal drin`,
   `ok bereich entfernen`, `ok aus null entfernen bleibt null` und `ok in null eintragen ergibt genau die kennung`,
   dazu `Rückgabe 0`.
3. Tests von Abrechnung und Portfolio gegen dieselbe Datenbank:

   ```
   $env:ABRECHNUNG_TEST_DSN = 'postgresql://postgres@127.0.0.1:<wegwerf-port>/postgres'
   $env:PORTFOLIO_TEST_DSN = 'postgresql://postgres@127.0.0.1:<wegwerf-port>/postgres'
   <python> -m pytest spaces/abrechnung/tests spaces/portfolio/tests -q -p no:cacheprovider -rs
   ```

   Erwartung: kein Fehler, und die Liste der übersprungenen Tests (`-rs`) nennt weder `ABRECHNUNG_TEST_DSN` noch
   `PORTFOLIO_TEST_DSN`. Darunter laufen `test_organisationen_mit_angebot_oder_vertrag` (Abrechnung) und
   `test_nur_verwalten_richtet_eine_neue_marke_ein` (Portfolio) in der Art `pg`.
4. Wegräumen: `docker stop orga1a-wegwerf` (mit `--rm` verschwindet der Container samt Daten),
   `Remove-Item -LiteralPath <dsn-datei>` und
   `Remove-Item Env:ZUGANG_DSN_FILE, Env:ABRECHNUNG_TEST_DSN, Env:PORTFOLIO_TEST_DSN`.

**Prüfen:** wie bei 2 und 3. Ein Fehler heißt: anhalten, nichts ausrollen, den Befund der Bau-Sitzung geben.

**Rückweg:** Punkt 4. Sonst bleibt nichts zurück.

**c) Probe auf der echten Datenbank, je in einer Transaktion mit `ROLLBACK`.** Was: Eine grüne Wegwerf-Datenbank heißt
nicht, dass die echte passt (ihr Schema kann vom Repo abweichen). Die neuen Anweisungen laufen darum einmal auf der
echten Datenbank, als Rolle des jeweiligen Dienstes, in Transaktionen, die immer zurückgerollt werden. Eigenes Ja des
Betreibers, auf dem Mini-PC. Liegen die drei Schemas in verschiedenen Datenbanken, läuft jeder Block mit dem
passenden `-d`.

Vorher lesen (ändert nichts), um es mit dem Stand danach zu vergleichen:

```
printf '%s\n' "SELECT array_to_string(r.bereiche, ',') FROM zugang.regel r JOIN zugang.organisation o ON o.id = r.org_id WHERE o.kurzname = 'vibemind' AND r.ebene = 'org' AND r.betrifft = o.id::text;" | <psql> -At
```

Dann die Probe:

```
<psql> <<'SQL'
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL ROLE abrechnung_dienst;
SELECT count(*) AS organisationen FROM (SELECT org FROM abrechnung.angebot UNION SELECT org FROM abrechnung.vertrag) t;
ROLLBACK;
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL ROLE portfolio_dienst;
SELECT count(*) AS eingerichtet FROM portfolio.organisation WHERE org = 'vibemind';
ROLLBACK;
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL ROLE zugang_dienst;
INSERT INTO zugang.regel (org_id, ebene, betrifft, gesperrt, bereiche, meldung)
  SELECT id, 'org', id::text, NULL, ARRAY['custom-probe'], '' FROM zugang.organisation WHERE kurzname = 'vibemind'
  ON CONFLICT (org_id, ebene, betrifft) DO UPDATE SET bereiche = CASE
    WHEN 'custom-probe' = ANY(regel.bereiche) THEN regel.bereiche
    ELSE array_append(coalesce(regel.bereiche, '{}'), 'custom-probe') END
  RETURNING 'custom-probe' = ANY(bereiche) AS eingetragen;
UPDATE zugang.regel SET bereiche = array_remove(bereiche, 'custom-probe')
  WHERE org_id = (SELECT id FROM zugang.organisation WHERE kurzname = 'vibemind')
    AND ebene = 'org' AND betrifft = org_id::text
  RETURNING NOT ('custom-probe' = ANY(coalesce(bereiche, '{}'))) AS ausgetragen;
ROLLBACK;
SQL
```

**Prüfen:** kein Fehler; eine Zahl für `organisationen`; `eingerichtet` ist `1` (Portfolio läuft für `vibemind`;
heißt seine eingestellte Organisation anders, steht dort `0`, dann mit deren Kurznamen wiederholen); `eingetragen` und
`ausgetragen` sind je `t`; die letzte Zeile ist `ROLLBACK`. Danach die Abfrage von oben noch einmal: dieselbe Liste
wie vorher, ohne `custom-probe`.

**Rückweg:** Es gibt nichts zurückzugehen, der Lauf hinterlässt nichts. Bei einem Fehler: anhalten, nichts ausrollen,
die echte Datenbank nicht still „reparieren“, sondern den Befund der Bau-Sitzung geben.

Nur mit eigenem Ja des Betreibers.

## Schritt 2: Zugangsdienst neu

**Was:** Der Zugangsdienst bekommt die Wege, über die die Kennung eines Custom Space in die Bereiche einer Marke kommt
und wieder hinaus (`POST` und `DELETE` auf `/v1/verwaltung/<marke>/bereiche/<kennung>`). Rufen dürfen sie der
Betreiber, ein Admin der Marke und jeder Schlüssel, dessen Kennung in der Einstellung `ZUGANG_CUSTOM_SCHLUESSEL`
steht. Diese Einstellung bekommt die Kennung des Schlüssels für den Coding-Dienst. Die Kennung wird erst hier gelesen
und nie ins Repo geschrieben.

**a) Schlüssel anlegen. Diesen Schritt führt der Betreiber selbst aus.** Er legt über die App (Reiter Verwaltung) in
`<schluessel-org>` einen Programm-Schlüssel `<schluessel-name>` an. Den einmal gezeigten Wert legt er selbst in
`<schluesseldatei>` am PC: nur der Wert (`vmk_…`), eine Zeile, lesbar nur für den Benutzer, unter dem der Coding-Dienst
läuft. Der Wert erscheint nie im Chat, in einem Log, einer Ausgabe oder einer Kommandozeile. Für die Bereiche-Wege
braucht der Schlüssel keinen Bereich, seine Regel darf aber nicht gesperrt sein.

**b) Kennung lesen und eintragen.** Erst lesen (ändert nichts):

```
printf '%s\n' "SELECT s.id FROM zugang.schluessel s JOIN zugang.organisation o ON o.id = s.org_id WHERE o.kurzname = '<schluessel-org>' AND s.name = '<schluessel-name>' AND s.widerrufen_am IS NULL;" | <psql> -At
```

Erwartung: genau eine Zeile, eine uuid. Das ist `<schluessel-kennung>`. Keine oder mehrere Zeilen: anhalten.

Dann trägt sie der Betreiber selbst ein, auf dem Mini-PC in `~/zugang-build/spaces/zugang`:

```
( umask 077; sed -i '/^ZUGANG_CUSTOM_SCHLUESSEL=/d' laufzeit/werte.env; [ -z "$(tail -c1 laufzeit/werte.env)" ] || echo >> laufzeit/werte.env; printf 'ZUGANG_CUSTOM_SCHLUESSEL=%s\n' '<schluessel-kennung>' >> laufzeit/werte.env )
```

Das ändert nur die Datei. Der laufende, noch alte Dienst liest die Zeile nicht. Vorlage und Bedeutung:
`spaces/zugang/deploy/werte.beispiel.env`.

**c) Code, Abbild, Probe, Dienst.** Wie Welle 0, Schritt 3, mit dem neuen `<commit>`, je mit eigenem Ja:

1. Code übertragen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang | ssh <mini-pc> 'mkdir -p ~/zugang-build && tar -x -C ~/zugang-build'`.
   `laufzeit/` bleibt.
2. Abbild bauen: `ZUGANG_TAG=<Git-Kurz-SHA> docker compose build zugang`
3. Probe des Speichers, **vor** dem neuen Dienst:
   `ZUGANG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps zugang python -m spaces.zugang.deploy.speicher_probe`.
   Erwartung: nur Zeilen mit `ok`, darunter die neuen Zeilen aus Schritt 1 b). Sie arbeitet nur in ihrer eigenen
   Probe-Organisation. Reste der Probe wie in Welle 0, Schritt 3, „Reste der Probe“. Bei `FEHLER` den Dienst nicht
   neu erzeugen.
4. Dienst neu erzeugen: `ZUGANG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps zugang`

**Prüfen** (liest nur): `ZUGANG_TAG=<Git-Kurz-SHA> docker compose ps zugang` zeigt `healthy`;
`docker exec -e ZUGANG_ADRESSE=http://127.0.0.1:8173 zugang python -m spaces.zugang.deploy.rauchprobe` zeigt nur `ok`.
Den neuen Weg gibt es:
`curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8173/v1/verwaltung/vibemind/bereiche/custom-probe`
zeigt `401` (ohne Anmeldung, es ändert sich nichts; der alte Stand antwortet mit `404` oder `405`). Startet der Dienst
nicht und nennt das Log `ZUGANG_CUSTOM_SCHLUESSEL`, ist die eingetragene Kennung keine uuid: b) wiederholen.

**Rückweg** (erst nach dem Rückweg von Schritt 4, siehe oben):
`ZUGANG_TAG=<alter-Tag> docker compose up -d --no-deps zugang`. Die Zeile `ZUGANG_CUSTOM_SCHLUESSEL`
darf stehen bleiben, der alte Stand liest sie nicht. Wird der Schlüssel nicht mehr gebraucht, widerruft ihn der
Betreiber selbst in der Verwaltung.

**Ab hier bis Schritt 6 die App nicht neu starten.**

Nur mit eigenem Ja des Betreibers.

## Schritt 3: Abrechnung, Portfolio und Coding-Dienst mit `VIBEMIND_ZUGANG_UEBER`

**Was:** Jeder der drei Dienste bekommt den neuen Stand und `VIBEMIND_ZUGANG_UEBER=<kurzname-plattform>`. Nur dann
nimmt er eine Anfrage für eine andere Marke an, die der Zugangsdienst erlaubt hat (Kopf `X-VibeMind-Organisation`).
Ohne die Einstellung bekommt jede andere Marke 403, und es gilt nur die eingestellte Organisation. Ohne Kopf arbeitet
jeder Dienst wie bisher.

Jeder Dienst muss außerdem auf Stufe `melden` oder `scharf` stehen. Auf `aus` fragt der Einlass die Auskunft nicht,
und der Dienst lehnt jede Anfrage einer fremden Marke ab. Die App schickt den Kopf erst ab Schritt 6. Steht ein
Dienst noch auf `aus`, gilt zuerst seine eigene Anleitung zum Einlass, dann geht es hier weiter.

**a) Abrechnung,** auf dem Mini-PC in `~/abrechnung-build/spaces/abrechnung`.

Erledigt im Code von 1a: Jede Antwort der Abrechnung trägt `Cache-Control: no-store` (wenn sie nichts Eigenes sagt)
und `Vary: X-VibeMind-Organisation`. Die App speichert Antworten nach der Adresse und setzt den Kopf der Marke erst
danach. Ohne diese Köpfe könnte nach einem Wechsel der Marke eine gespeicherte Antwort der alten Marke erscheinen.

1. Stufe prüfen. Dieser Schritt liest nur und ändert nichts:
   `grep -E '^VIBEMIND_ZUGANG_(URL|ORGANISATION|STUFE_ABRECHNUNG|UEBER)=' laufzeit/werte.env` und
   `docker logs abrechnung 2>&1 | grep 'Abrechnung startet' | tail -n 1`. Erwartung: `Stufe melden` oder
   `Stufe scharf`. Bei `aus`: anhalten, erst `spaces/abrechnung/deploy/ausrollen.md`, Stufe 5.
2. Code übertragen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/abrechnung | ssh <mini-pc> 'mkdir -p ~/abrechnung-build && tar -x -C ~/abrechnung-build'`.
3. Einstellung setzen:
   `( sed -i '/^VIBEMIND_ZUGANG_UEBER=/d' laufzeit/werte.env; [ -z "$(tail -c1 laufzeit/werte.env)" ] || echo >> laufzeit/werte.env; printf 'VIBEMIND_ZUGANG_UEBER=%s\n' '<kurzname-plattform>' >> laufzeit/werte.env )`.
   Das ändert nur die Datei.
4. Abbild bauen: `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose build abrechnung`
5. Probe des Speichers mit dem neuen Abbild:
   `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps abrechnung python -m spaces.abrechnung.deploy.speicher_probe; echo "Rückgabe $?"`.
   Sie schreibt nichts. Erwartung wie in `spaces/abrechnung/deploy/ausrollen.md` (die Zahlen dort gelten schon für
   1a, die neue Zeile ist mitgezählt), darunter neu `ok organisationen lesen`. Bei `FEHLER` nicht weiter. Fehlt der
   Datenbank die Tabelle `vertrag` (Migration 002 der Abrechnung nicht eingespielt), steht dort
   `FEHLER organisationen lesen: Gestoert`, zusammen mit `FEHLER schema_002 eingespielt` und
   `FEHLER vertraege lesen: Gestoert`: dann zuerst die Anleitung der Abrechnung, nicht 1a.
6. Dienst neu erzeugen: `ABRECHNUNG_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps abrechnung`

**Prüfen** (liest nur): Die letzte Zeile `Abrechnung startet` nennt dieselbe Stufe wie in 1;
`docker logs abrechnung 2>&1 | grep -c 'ohne gültige VIBEMIND_ZUGANG_URL'` zeigt `0`; die Rauchprobe wie in der
Anleitung der Abrechnung (Stufe 5, Schritt 6 auf `melden`, Schritt 12 auf `scharf`) zeigt nur `ok`;
`docker exec abrechnung python -c "import urllib.request as u; r = u.urlopen('http://127.0.0.1:8176/gesund', timeout=4); print(r.headers['Cache-Control'], '|', r.headers['Vary'])"`
zeigt `no-store | X-VibeMind-Organisation` (der alte Stand zeigt `None | None`).

**Rückweg:** `ABRECHNUNG_TAG=<alter-Tag> docker compose up -d --no-deps abrechnung`. Die Zeile
`VIBEMIND_ZUGANG_UEBER` darf stehen bleiben: Der alte Stand reicht keinen Kopf an den Einlass weiter.

**b) Portfolio,** auf dem Mini-PC in `~/portfolio-build/spaces/portfolio`.

Erledigt im Code von 1a, wie bei der Abrechnung: Jede Antwort des Portfolios, auch jede unter `/v1`, trägt
`Cache-Control: no-store` (wenn sie nichts Eigenes sagt) und `Vary: X-VibeMind-Organisation`. Bisher trugen nur die
Seiten und ihre Dateien `no-store`.

1. Stufe prüfen. Dieser Schritt liest nur und ändert nichts: `grep '^VIBEMIND_ZUGANG_STUFE_PORTFOLIO=' laufzeit/werte.env`
   zeigt `scharf`, und `PORTFOLIO_TAG=<alter-Tag> docker compose ps portfolio` zeigt `healthy`. Das Portfolio läuft nur
   auf `scharf`. Läuft es nicht: anhalten, erst `spaces/portfolio/deploy/ausrollen.md`.
2. Code übertragen, am PC im `<ZWEIG-CHECKOUT>`:
   `git archive --format=tar <commit> spaces/__init__.py spaces/zugang/__init__.py spaces/zugang/einlass.py spaces/zugang/vertrauen.py spaces/coding/seite/vm-chat.js spaces/portfolio | ssh <mini-pc> 'mkdir -p ~/portfolio-build && tar -x -C ~/portfolio-build'`.
3. Einstellung setzen, wie bei der Abrechnung:
   `( sed -i '/^VIBEMIND_ZUGANG_UEBER=/d' laufzeit/werte.env; [ -z "$(tail -c1 laufzeit/werte.env)" ] || echo >> laufzeit/werte.env; printf 'VIBEMIND_ZUGANG_UEBER=%s\n' '<kurzname-plattform>' >> laufzeit/werte.env )`.
4. Abbild bauen: `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose build portfolio`
5. Probe des Speichers mit dem neuen Abbild:
   `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose run --rm --no-deps portfolio python -m spaces.portfolio.deploy.speicher_probe; echo "Rückgabe $?"`.
   Sie schreibt nichts. Erwartung wie in `spaces/portfolio/deploy/ausrollen.md`, darunter neu `ok eingerichtet lesen`.
   Bei `FEHLER` nicht weiter.
6. Dienst neu erzeugen: `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose up -d --no-deps portfolio`

**Prüfen** (liest nur): `PORTFOLIO_TAG=<Git-Kurz-SHA> docker compose ps portfolio` zeigt `healthy`,
`docker logs portfolio 2>&1 | grep -c 'ohne gültige VIBEMIND_ZUGANG_URL'` zeigt `0`, und
`docker exec portfolio python -m spaces.portfolio.deploy.rauchprobe` zeigt vier Zeilen mit `ok`, und
`docker exec portfolio python -c "import os, urllib.request as u; r = u.urlopen('http://127.0.0.1:' + os.environ['PORTFOLIO_PORT'] + '/gesund', timeout=4); print(r.headers['Cache-Control'], '|', r.headers['Vary'])"`
zeigt `no-store | X-VibeMind-Organisation` (der alte Stand zeigt `None | None`).

**Rückweg:** `PORTFOLIO_TAG=<alter-Tag> docker compose up -d --no-deps portfolio`. Die Zeile `VIBEMIND_ZUGANG_UEBER`
darf stehen bleiben.

**c) Portfolio je Marke einrichten.** Eine andere Marke kann das Portfolio erst nutzen, wenn ein Betreiber sie einmal
mit `verwalten` einrichtet. Eine Anfrage legt nie eine Organisation an. Bis dahin sieht die Marke den Satz „Das
Portfolio ist für diese Marke noch nicht eingerichtet.“ Das geht jederzeit nach b), je Marke, die das Portfolio
wirklich nutzen soll. Auf dem Mini-PC:

```
docker exec portfolio python -m spaces.portfolio.verwalten erste-geschaeftsfuehrung --kennung <member:…> --name <Name> --abteilung <Abteilung> --organisation <marke-kennung>
```

`<member:…>` ist die Kennung der Person beim Zugangsdienst, `<Name>` ihr Name im Portfolio, `<Abteilung>` die erste
Abteilung. Erwartung: „Erste Geschäftsführung angelegt: …“. Ein zweiter Aufruf endet mit einem Satz und Rückgabe 1.
Prüfen (liest nur):
`printf '%s\n' "SELECT count(*) FROM portfolio.organisation WHERE org = '<marke-kennung>';" | <psql> -At` zeigt `1`.

**Rückweg:** Diese Liste hat keinen Weg, eine Marke im Portfolio wieder zu entfernen. Darum nur Marken einrichten,
die das Portfolio nutzen sollen.

**d) Coding-Dienst vorbereiten,** am PC. Der Coding-Dienst bekommt hier nur die Einstellung. Er startet erst in
Schritt 4 neu, zusammen mit dem Schlüssel: So läuft sein erster Durchgang durch die Bereiche gleich mit Schlüssel.

1. Stufe prüfen. Dieser Schritt liest nur und ändert nichts. In der Startumgebung des Dienstes (nach der Anleitung des
   PC-Betriebs) stehen `VIBEMIND_ZUGANG_STUFE_CODING=melden` oder `scharf`,
   `VIBEMIND_ZUGANG_URL=https://<name-des-mini-pc-im-tailnet>:8173` und `VIBEMIND_ZUGANG_ORGANISATION=vibemind`.
   Gegenprobe am laufenden Dienst: `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8163/api/liste` zeigt auf
   `scharf` `401`. Auf `melden` zeigt sie `200`, und bald danach steht in `logs\project-space\dienst.err.log` eine
   Zeile `zugang-einlass dienst=coding stufe=melden …`. Auf `aus` zeigt sie `200` ohne solche Zeile: anhalten, erst
   `spaces/coding/BETRIEB.md`, Abschnitt „Anmeldung“ (Bereich `projects` bei der Organisation, Adresse, Stufe
   `melden`).
2. In der Startumgebung `VIBEMIND_ZUGANG_UEBER=<kurzname-plattform>` ergänzen. Das ändert nur die Konfiguration. Der
   laufende Dienst liest sie erst beim Start in Schritt 4.

**Rückweg:** die Zeile wieder entfernen.

Nur mit eigenem Ja des Betreibers.

## Schritt 4: Coding-Dienst mit `CODING_ZUGANG_SCHLUESSEL_FILE`

**Was:** Der Coding-Dienst kommt auf den neuen Stand. Jeder Custom Space und jeder Auftrag gehört dann einer Marke.
Läuft ein Space, trägt der Dienst seine App-Kennung mit dem Schlüssel aus Schritt 2 in die Bereiche seiner Marke ein.
Beim ersten Start trägt er jeden laufenden Space ein, also den ganzen Bestand von `vibemind`. Das geschieht nur mit
`CODING_CUSTOM_AN`; ohne den Schalter gibt es keine eigenen Spaces und Punkt 4 bis 6 entfallen.

Vorher bekommt die Datei der vergebenen Kennungen alle Kennungen, die schon vor Welle 1a entfernt wurden. Die Datei
legt der Dienst nur aus der Zusatzdatei an (Einträge und offene Austragungen). Eine früher entfernte Kennung steht
dort nicht mehr. Ohne diesen Schritt könnte eine andere Marke sie übernehmen und bekäme Volume, Schema und Repository
von `vibemind`. Vor Welle 1a gab es nur die Marke `vibemind`, also gehört jeder solche Rest ihr. Das muss vor
Schritt 6 geschehen, denn erst ab dann kann eine andere Marke einen Space bauen.

Am PC, je mit eigenem Ja:

1. Den Coding-Dienst nach der Anleitung des PC-Betriebs anhalten, auch seinen Wächter, damit er ihn in dieser Zeit
   nicht neu startet. Prüfen: `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:8163/health` zeigt `000`.
2. Den `<betriebs-checkout>` nach der Anleitung des PC-Betriebs auf `<commit>` bringen. Vorher `git status`:
   Vorbestehende Arbeit dort gehört nicht dieser Liste und wird nicht verworfen.
3. **Diesen Schritt führt der Betreiber selbst aus:** In der Startumgebung
   `CODING_ZUGANG_SCHLUESSEL_FILE=<schluesseldatei>` setzen (den Pfad, nie den Wert). Prüfen, ohne den Wert zu zeigen:
   `(Get-Item -LiteralPath <schluesseldatei>).Length` ist größer als `0`.
4. Die Datei der vergebenen Kennungen anlegen und lesen, im `<betriebs-checkout>`, als derselbe Benutzer, unter dem
   der Dienst läuft. Setzt der Dienst `CODING_CUSTOM_DATEI`, dann vorher denselben Wert mit
   `$env:CODING_CUSTOM_DATEI = '<zusatzdatei>'`:

   ```
   <python> -c "from spaces.coding import custom_ablage as a; print(a.vergeben_datei()); print(sorted(a.vergeben().items()))"
   ```

   Das legt `<vergeben-datei>` einmal aus der Zusatzdatei an (Einträge ohne `org` gehören `vibemind`) und zeigt Pfad
   und Kennungen mit ihrer Marke. Gibt es die Datei schon, liest es nur. Bei einem Fehler (Zusatzdatei kein JSON, Zeile
   ungültig): anhalten.
5. Reste suchen. Dieser Schritt liest nur und ändert nichts:
   - Volumes auf der VM: `ssh <vm> "docker volume ls --format '{{.Name}}'"`. Ein Volume `custom-<kennung>-daten`
     nennt eine Kennung.
   - Abbilder auf der VM: `ssh <vm> "docker image ls --format '{{.Repository}}'"`. Ein Abbild
     `custom-space/<kennung>` nennt eine Kennung.
   - Repositories in Gitea: in der Oberfläche die Repositories der Organisation `<gitea-org>` ansehen. Ein Repository
     mit Marken `v1`, `v2`, … gehört zu einem Custom Space, sein Name ist die Kennung.
   - Schemas und Rollen in der Datenbank der Custom Spaces auf der VM (Container `custom-spaces-db`; `<db-verwalter>`
     ist der Verwalter-Benutzer dort, nach der Einrichtung der VM), in PowerShell 7:

     ```
     @'
     SELECT 'schema ' || nspname FROM pg_namespace WHERE nspname LIKE 'custom\_%'
     UNION ALL SELECT 'rolle ' || rolname FROM pg_roles WHERE rolname LIKE 'custom\_%' ORDER BY 1;
     '@ | ssh <vm> "docker exec -i custom-spaces-db psql -X -At -U <db-verwalter> -d postgres"
     ```

     Das schließende `'@` steht ganz am Anfang seiner Zeile, ohne Einrückung. Liegen die Schemas in einer anderen Datenbank als `postgres`, dieselbe Abfrage mit deren `-d`. Ein Schema oder
     eine Rolle `custom_<kennung>` nennt eine Kennung. `space-db` legt beide an, „Space entfernen“ sperrt nur die Rolle
     und lässt beide stehen.
   - Zugangsdateien auf der VM: `ssh <vm> "ls -1 /home/debian/custom-spaces"`. Eine Datei `<kennung>.env` nennt eine
     Kennung. `db.env` gehört der Datenbank selbst, `bin` und `sicherung` sind Ordner; beide nennen keine Kennung.
     Nur die Namen ansehen, nie den Inhalt: Dort stehen Passwörter.

   Jede Kennung aus diesen Quellen, die in der Ausgabe von Punkt 4 fehlt, ist ein Rest von `vibemind`. Sie muss
   `^[a-z][a-z0-9_]{2,30}$` erfüllen. Eine Kennung, die das nicht tut, nicht eintragen: Eine ungültige Zeile sperrt
   jedes Befördern. Solche Kennungen notieren, der Dienst vergibt sie ohnehin nicht.
6. Reste nachtragen. Erst eine Kopie:
   `Copy-Item -LiteralPath <vergeben-datei> -Destination <vergeben-datei>.vor-1a`. Dann je Kennung, in PowerShell 7:

   ```
   Add-Content -LiteralPath <vergeben-datei> -Value '{"kennung":"<kennung>","org":"vibemind"}' -Encoding utf8NoBOM
   ```

   Das Zeilenformat ist genau `{"kennung":"<kennung>","org":"vibemind"}`: ein JSON-Objekt je Zeile, ohne Leerzeichen,
   mit Zeilenende, UTF-8 ohne BOM. So schreibt es auch der Dienst. Windows PowerShell 5 kennt `utf8NoBOM` nicht und
   bricht ab; das ist gewollt, ein BOM machte die erste Zeile ungültig. Bestehende Zeilen nie ändern oder löschen, nur
   anhängen. Dann Punkt 4 wiederholen: Jede nachgetragene Kennung steht mit `vibemind` da, und es gibt keinen Fehler.
7. Den Coding-Dienst nach der Anleitung des PC-Betriebs starten, den Wächter wieder einschalten.

**Prüfen** (liest nur, nach einigen Minuten):

- Der Dienst meldet `coding-dienst bereit auf http://127.0.0.1:8163`, und `/health` antwortet mit `200`.
- Auf dem Mini-PC: `docker logs zugang 2>&1 | grep 'Bereich eingetragen: org=vibemind'` zeigt je laufendem Space
  eine Zeile mit `durch=schluessel:<schluessel-kennung>`.
- Die Abfrage der Bereiche von `vibemind` aus Schritt 1 c) zeigt die bisherige Liste und dazu je laufendem Space
  `custom-<kennung>` (mit `-` statt `_`).
- `Select-String -LiteralPath <zusatzdatei> -Pattern 'bereich_offen'` findet nichts. Findet es etwas, nennt
  `logs\project-space\dienst.err.log` den Grund (`kein Aufruf`, `nicht erreicht` oder `gescheitert`): Schlüssel,
  Datei oder Adresse prüfen. Der Dienst versucht es alle 5 Minuten erneut.
- Eingeschränkte Mitglieder und Schlüssel von `vibemind`. Der Coding-Dienst trägt einen Space nur in die Regel der
  Organisation ein. Hat ein Mitglied oder ein Schlüssel eine eigene Liste von Bereichen, gilt für ihn nur die
  Schnittmenge (`spaces/zugang/regeln.py`, `wirksam`). Ein Custom Space, der nicht auf seiner Liste steht, fehlt ihm
  dann in der App. Hat ein Mitglied Schlüssel, gilt das auch für sie. Diese Abfrage listet jeden solchen Fall, mit
  den fehlenden Spaces:

  ```
  <psql> -At <<'SQL'
  SELECT r.ebene, coalesce(m.mail, 'schluessel ' || s.name) AS wer,
         array_to_string(ARRAY(SELECT b FROM unnest(o.bereiche) b
                               WHERE b LIKE 'custom-%' AND NOT b = ANY(r.bereiche) ORDER BY b), ',') AS fehlt
  FROM zugang.organisation g
  JOIN zugang.regel o ON o.org_id = g.id AND o.ebene = 'org' AND o.betrifft = g.id::text
  JOIN zugang.regel r ON r.org_id = g.id AND r.ebene IN ('member', 'key') AND r.bereiche IS NOT NULL
  LEFT JOIN zugang.mitglied m ON r.ebene = 'member' AND m.org_id = g.id AND m.konto_kennung::text = r.betrifft
  LEFT JOIN zugang.schluessel s ON r.ebene = 'key' AND s.org_id = g.id AND s.id::text = r.betrifft
  WHERE g.kurzname = 'vibemind' AND s.widerrufen_am IS NULL
    AND EXISTS (SELECT 1 FROM unnest(o.bereiche) b WHERE b LIKE 'custom-%' AND NOT b = ANY(r.bereiche))
  ORDER BY 1, 2;
  SQL
  ```

  Keine Zeile: Niemandem fehlt ein Custom Space. Sonst steht je Zeile die Ebene, die Mail oder der Name des Schlüssels und die
  fehlenden Spaces. Mit Schritt 6 verliert niemand etwas: Die App vor 1a rechnete dieselbe Schnittmenge, ein solcher
  Space fehlte also schon vorher. Neu ist, dass jeder später gebaute Space nur in die Regel der Organisation kommt,
  also nie von selbst zu einer solchen Person, auch nicht zu der, die ihn gebaut hat. Ob ein Space auf ihre Liste
  kommt, entscheidet der Betreiber je Person in der Verwaltung (eigenes Ja, das ist eine Änderung). Die Abfrage ändert
  nichts. Die Ausgabe enthält Mail-Adressen: nicht ins Repo und nicht in den Chat.
- Ob die Spaces von `vibemind` in der App sichtbar bleiben, zeigt sich erst nach dem Neustart in Schritt 6 (Prüfung
  dort und in Schritt 7).

**Rückweg:** Dienst anhalten, `<betriebs-checkout>` auf den vorherigen Commit, `CODING_ZUGANG_SCHLUESSEL_FILE` und
`VIBEMIND_ZUGANG_UEBER` aus der Startumgebung nehmen, Dienst starten. `<vergeben-datei>` bleibt; der alte Stand liest
sie nicht. Die Einträge in den Bereichen von `vibemind` bleiben ebenfalls, sie nennen nur deren eigene Spaces. Die
Kopie aus Punkt 6 gilt nur, solange der neue Dienst noch nicht gelaufen ist: Dann darf sie mit
`Copy-Item -LiteralPath <vergeben-datei>.vor-1a -Destination <vergeben-datei> -Force` zurück. Später nie, denn danach
kann der Dienst schon Zeilen angehängt haben.

Nur mit eigenem Ja des Betreibers.

## Schritt 5: Gehirn neu

**Was:** brain-core kommt auf den Stand, in dem jeder Custom Space einer Marke gehört (`org`, ohne Feld `vibemind`).
Eine Anfrage sieht nur die Spaces ihrer Marke, gewählt über den Kopf `X-VibeMind-Organisation`; ohne Kopf gilt
`vibemind`. Die App schickt dem Gehirn diesen Kopf noch nicht (erst Welle 3). Bis dahin spricht das Gehirn nur Custom
Spaces von `vibemind` an. Bestehende Freigaben bleiben gültig: Der Fingerabdruck eines Space rechnet die Marke
`vibemind` nicht ein.

**Befehl:** brain-core nur über sein Ausrollskript im äußeren Repo (`infra/swarm/brain-core-ausrollen.ps1`), nach der
Anleitung dort: erst mit `-NurPruefen`, dann ausrollen. Das äußere Repo pinnt dafür vibemind-os auf `<commit>`. Nie von
Hand mit `docker stack deploy` oder `docker service update`.

**Prüfen:** wie das Skript es verlangt. Dazu im Container die Länge der erwarteten Werte messen, nie die Werte selbst
zeigen, und `/api/health` abfragen.

**Rückweg:** das Ausrollskript mit dem vorherigen Pin von vibemind-os noch einmal laufen lassen.

Nur mit eigenem Ja des Betreibers.

## Schritt 6: Erst danach die App

**Vorher prüfen.** Dieser Schritt liest nur und ändert nichts. Alle Punkte müssen stimmen, sonst nicht weiter:

1. Schritt 2 bis 5 sind durch. Abrechnung und Coding stehen auf `melden` oder `scharf`, das Portfolio läuft (also
   `scharf`), und alle drei haben `VIBEMIND_ZUGANG_UEBER` (Schritt 3). Ein Dienst auf `aus` oder ohne die Einstellung
   lehnt jede Anfrage einer fremden Marke ab, sobald die App sie schickt.
2. Jeder Punkt unter „Prüfen“ von Schritt 4 ist grün, jetzt noch einmal gelesen.
3. Die Abfrage der Bereiche von `vibemind` aus Schritt 1 c) nennt jeden laufenden Custom Space. Die laufenden zeigt
   `ssh <vm> "docker ps --format '{{.Names}}'"`: jeder Name `custom-<kennung>`, dessen `<kennung>` in `<zusatzdatei>`
   steht (also nicht `custom-spaces-db`). Zu jedem
   muss in der Liste `custom-<kennung>` stehen, mit `-` statt `_`. Vor 1a gab es nur `vibemind`, also gehört jeder
   laufende Space ihr. Fehlt einer, sieht ihn mit Anmeldung niemand in `vibemind`: zurück zu den Prüfungen in
   Schritt 4.
4. `Select-String -LiteralPath <zusatzdatei> -Pattern 'bereich_offen'` findet nichts.
5. Die Abfrage der eingeschränkten Mitglieder und Schlüssel aus Schritt 4 ist durchgesehen. Der Betreiber hat jede
   Zeile in der Verwaltung gelöst oder bewusst so gelassen.

**Was:** Die App schickt die aktive Marke im Kopf `X-VibeMind-Organisation` an Abrechnung, Portfolio und die
Coding-Seite. Sie zeigt einen Custom Space nur in seiner Marke. Ein Wechsel der Marke lädt diese Seiten neu und
schließt einen offenen Custom Space der alten Marke. Die Chat-Spalte der Abrechnung gibt es nur in der Heim-Marke.

**Befehl:** Betriebs-voice nach seiner eigenen Anleitung auf `<voice-commit>` bringen (im Betriebs-Checkout, nicht im
Arbeitsbaum). Dann die App **einmal** neu starten. Der Neustart unterbricht laufende Sitzungen und braucht den
Moment, den der Betreiber nennt.

**Prüfen:** Die App startet und meldet sich an. In `vibemind` zeigen Abrechnung, Portfolio und die Coding-Seite
dieselben Daten wie vorher. Die Custom Spaces von `vibemind` sind da und öffnen sich.

**Rückweg:** Betriebs-voice auf den vorherigen Commit und die App neu starten. Die Dienste dürfen auf dem neuen Stand
bleiben: Ohne Kopf arbeiten sie wie bisher.

Nur mit eigenem Ja des Betreibers.

## Schritt 7: Prüfung mit einer zweiten Marke

`<marke-b>` ist eine Marke aus Welle 0, Schritt 5, oder eine Prüfmarke `markeb`, angelegt wie dort (Rückweg ebenfalls
dort). Ein in `<marke-b>` eingerichtetes Portfolio (Schritt 3 c) bleibt; das lässt sich nicht zurücknehmen.

Alle Punkte lesen nur und ändern nichts:

1. In `vibemind` ist alles wie vorher (Schritt 6).
2. Wechsel auf `<marke-b>` ohne Neustart. Die Abrechnung zeigt keine Angebote, Kunden oder Verträge von `vibemind`,
   und es gibt keine Chat-Spalte. pm-claw und Sales fragt sie für `<marke-b>` nie. Ein Angebot an ein Projekt lässt
   sich trotzdem anlegen. Beim Senden versucht die Seite, den Empfänger aus Sales und Aufträgen vorauszufüllen. Sie
   bekommt „nicht gefunden“ und zeigt „Vorausfüllen nicht möglich: Dieses Projekt gibt es in Aufträge nicht.“, mit
   Sales-Kontakt dazu „Diesen Sales-Kontakt gibt es nicht.“ Die Felder bleiben leer und lassen sich von Hand füllen.
   Das ist so erwartet und kein Fehler.
3. Das Portfolio in `<marke-b>`: ohne Schritt 3 c) der Satz „Das Portfolio ist für diese Marke noch nicht
   eingerichtet.“, mit Schritt 3 c) eigene, leere Listen ohne ein Vorhaben von `vibemind`.
4. Die Coding-Seite in `<marke-b>` zeigt keinen Auftrag von `vibemind`.
5. Custom Spaces. In 1a baut kein Teil des Produkts einen Custom Space für eine andere Marke als `vibemind`
   (Bekannte Grenzen). Darum entsteht hier keiner, auch nicht von Hand. Prüfen:
   - In `<marke-b>` zeigt die App keinen Reiter eines Custom Space von `vibemind`. Eine offene Ansicht eines solchen
     Space hat sich beim Wechsel geschlossen.
   - Wechsel zurück auf `vibemind`: Die Custom Spaces von `vibemind` sind wieder da und öffnen sich.
   - Die Abfrage der Bereiche von `vibemind` aus Schritt 1 c) nennt weiter jeden laufenden Custom Space, wie in
     Schritt 6, Punkt 3.
   - `Select-String -LiteralPath <vergeben-datei> -Pattern '"org":"<marke-b>"'` findet nichts.

Bei einer Abweichung: anhalten, den Rückweg des letzten Schritts gehen.

**Bevor `<marke-b>` echte Nutzer bekommt:** Diese Prüfung trennt nur, solange alle beteiligten Dienste auf `scharf`
stehen. Auf `melden` kommt auch hinein, wer keine gültige Anmeldung hat, und arbeitet dann in `vibemind` (Bekannte
Grenzen). Darum, bevor jemand außer dem Betreiber in `<marke-b>` arbeitet: Abrechnung und Coding nach ihren
Anleitungen auf `scharf` stellen (eigenes Ja je Dienst; das Portfolio läuft ohnehin nur auf `scharf`) und Punkt 1 bis
4 noch einmal prüfen. Zusätzlich auf `scharf`, liest nur: Ohne Anmeldung antwortet jeder der drei Dienste mit `401`,
nie mit Daten. Für die Coding-Seite steht die Gegenprobe in Schritt 3 d), Punkt 1; für Abrechnung und Portfolio die
Rauchprobe nach ihrer Anleitung auf `scharf`. Erst wenn das hält, bekommt `<marke-b>` echte Nutzer.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas umgestellt wird.

## Bekannte Grenzen

- Marketing samt Video Studio folgt der Marke erst mit 1b. Der Weg Konzept → Rowboat-Aufträge → Sales folgt mit 1c,
  Event-Management und Auftragsbuch folgen mit 1d.
- Echte Trennung zwischen Marken gibt es erst mit Einlass-Stufe `scharf`. Auf `melden` kommt weiter hinein, wer
  keine gültige Anmeldung hat, und arbeitet dann in der eingestellten Marke. Die App schickt die aktive Marke auch
  ohne gültige Anmeldung mit (etwa wenn die Anmeldung abgelaufen oder der Zugangsdienst nicht erreichbar ist). Ist
  dann eine andere Marke aktiv, lehnt der Dienst mit 403 ab und zeigt nie die Daten der eingestellten Marke.
- Auf den Stufen `aus` und `melden` bekommt eine nicht erlaubte fremde Marke teils 401 statt 403. Das ist Verhalten
  des Einlasses; Daten der eingestellten Marke fließen dabei nie.
- In 1a legt kein Teil des Produkts einen Coding-Auftrag und damit einen Custom Space für eine andere Marke als
  `vibemind` an. `code.build` des Gehirns schickt dem Coding-Dienst keinen Kopf der Marke, der Weg über Werkbank und
  Rowboat folgt mit 1c, und die App schickt dem Gehirn den Kopf erst ab Welle 3. Custom Spaces anderer Marken gibt es
  also frühestens mit 1c oder Welle 3.
- Das Gehirn spricht bis Welle 3 nur Custom Spaces von `vibemind` an, auch wenn in der App eine andere Marke aktiv
  ist: Die App schickt dem Gehirn keinen Kopf der Marke. Ist etwa `<marke-b>` aktiv, erreicht der Chat trotzdem die
  Custom Spaces von `vibemind`, obwohl ihre Reiter in `<marke-b>` fehlen. Den Kopf der Marke prüft das Gehirn nicht, es
  hat keinen Einlass: Wer das Gehirn erreicht, kann eine Marke nennen. Erreicht wird ein Space trotzdem nur mit dem
  Beleg „getippt“ der App. Ab Welle 3 muss jeder Einstieg in `pe.execute` die Marke setzen (`anfrage_org_setzen`);
  außerhalb einer Anfrage gilt sonst `vibemind`.
- Die Sperre im Plan des Gehirns gilt für jeden Custom Space aller Marken. Darum verrät sie einer Marke, dass es
  überhaupt Custom Spaces gibt.
- Die Seite eines Custom Space läuft direkt auf seinem Port der VM und hat kein Marken-Tor. Wer die Adresse im
  Tailnet erreicht, sieht sie, gleich welcher Marke der Space gehört.
- Der OpenFang-Agent eines Space (`space-<kennung>`) ist global, nicht je Marke.
- Die Sandbox der Vorschau und ihr noVNC sind für alle Marken dieselben. Sie können die App einer anderen Marke zeigen.
- Der Coding-Dienst trägt einen Custom Space nur in die Regel der Organisation seiner Marke ein. Ein Mitglied oder
  ein Schlüssel mit eigener Liste von Bereichen bekommt ihn nicht von selbst, auch nicht, wer ihn gebaut hat; er muss
  in der Verwaltung auf dessen Liste. Welche Personen das betrifft, zeigt die Abfrage in Schritt 4 unter „Prüfen“.
  Für Mitglieder von `<kurzname-plattform>`, die in einer anderen Marke arbeiten, gilt das nicht: Was die Marke über
  die Bereiche der übergeordneten Organisation hinaus hat, bleibt ihnen (`wirksam_ueber`).
- Die drei Plätze für Custom Spaces gelten für alle Marken zusammen. Kennungen sind ein gemeinsamer Raum: Eine Marke
  erfährt, dass eine Kennung vergeben ist (409), und schon ein Versuch kann eine freie Kennung für eine Marke
  besetzen.
- Ist `custom-spaces.json` kein JSON, schreibt der Coding-Dienst nichts mehr hinein (kein Befördern, kein Entfernen),
  bis jemand sie repariert. Ist `custom-spaces-vergeben.jsonl` nicht lesbar oder eine Zeile ungültig, lehnt er jedes
  Befördern ab.
- Die Kommandozeile der Pipeline des Coding-Dienstes kennt keine Marke und sieht alle Aufträge. Sie ist nur für den
  Betreiber.
- Fehlt beim Coding-Dienst `VIBEMIND_ZUGANG_ORGANISATION`, gilt `vibemind`.
- `vibemind` ist an mehreren Stellen fest als Heim-Marke eingetragen: in der App (`HEIM_MARKE`, auch für die
  Chat-Spalte der Abrechnung), im Gehirn (`ORG_VORGABE`) und im Coding-Dienst als Rückfall. Abrechnung und Portfolio
  nehmen dagegen die eingestellte Organisation. Alles passt nur zusammen, solange überall
  `VIBEMIND_ZUGANG_ORGANISATION=vibemind` gilt.
- pm-claw, Sales und die Chat-Spalte der Abrechnung gehören bis 1c oder später nur der Heim-Marke (der eingestellten
  Organisation). Verträge anderer Marken erreichen pm-claw erst mit 1c; der Nachholer zählt sie bis dahin bei jedem
  Lauf als offen.
- Der Dienst-Schlüssel der Abrechnung und damit das Einspielen einer Preisliste per Datei gelten nur für die
  Heim-Marke. Eine andere Marke beginnt ohne Preisliste und Kunden.
- Der Briefkopf (`Aussteller`) der Abrechnung gilt je Prozess, nicht je Marke: Jedes Angebot jeder Marke trägt
  denselben Aussteller. Marken-Stammdaten kommen frühestens mit 1b.
- Das Tagesbudget der Agenten-Läufe im Portfolio gilt je Marke. Jede eingerichtete Marke kann es also voll nutzen.
- Ein Schlüssel, der zu einer fremden Marke gehört, bekommt im Portfolio nur den allgemeinen Satz, keinen eigenen.
- Am Bereiche-Weg des Zugangsdienstes bekommt ein Admin bei einem Tippfehler im Kurznamen 403 statt 404. So erfährt
  niemand, welche Kurznamen es gibt.
- Beim Wechsel der Marke kann die Seite der alten Marke bis zu 5 Sekunden sichtbar bleiben, während die App die neue
  vorprüft. Verborgene Ansichten von Custom Spaces der alten Marke bleiben im Hintergrund geladen.
