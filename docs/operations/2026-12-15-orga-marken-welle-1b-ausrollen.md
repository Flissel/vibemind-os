# Organisationen und Marken, Welle 1b: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. Jeder Schritt, der etwas ändert, startet oder stoppt,
braucht sein eigenes Ja des Betreibers, auch jeder Rückweg. Ein Ja für einen Schritt gilt nicht für einen anderen.
Schritte, die nur lesen, sagen das ausdrücklich. Was mit einem Schlüssel zu tun hat, macht der Betreiber selbst; diese
Schritte sagen das ebenfalls ausdrücklich.

Welle 1b bringt die Marketing-Oberfläche samt „Lange Videos“, Reels, Podcast, Chat-Leiste und der Ansicht „Aus dem
Marketing“ im Video Studio dazu, der aktiven Marke zu folgen (Plan
`docs/superpowers/plans/2026-12-15-orga-marken-welle-1b.md`). Beteiligt sind die Datenbank (Migration 114 im Schema
`marketing`), die `marketing-api` am PC und auf der VM und die App. Der Zugangsdienst ändert sich in 1b nicht; die
Marketing-API braucht nur den neuen Stand seiner Bibliothek `spaces/zugang/einlass.py` in ihrem eigenen Checkout.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Adressen, Kennungen oder Schlüssel. Platzhalter stehen in
`<…>`. Schlüssel und Passwörter stehen nie auf einer Kommandozeile, nie in einer Ausgabe und in keinem Log. Die
Platzhalter `<mini-pc>`, `<psql>`, `<db-container>`, `<db-name>`, `<Git-Kurz-SHA>` (hier der Kurz-SHA von
`<commit>`) und `<kurzname-plattform>` bedeuten dasselbe wie in der Ausroll-Liste von Welle 0
(`docs/operations/2026-12-14-orga-marken-welle-0-ausrollen.md`). `<psql>` steht für
`docker exec -i <db-container> psql -X -v ON_ERROR_STOP=1 -U supabase_admin -d <db-name>`, SQL kommt immer über stdin.
Wie Welle 0, Schritt 5 nimmt diese Liste an, dass die Schemas `zugang` und `marketing` in derselben Datenbank
liegen. Sonst meldet der Abgleich in Schritt 3, dass eine Tabelle fehlt: dann anhalten.

Zusätzliche Platzhalter:

- `<commit>`: der gemergte Stand von vibemind-os mit Welle 1b auf master.
- `<voice-commit>`: der gemergte Stand von voice mit Welle 1b (`marketing` in `MARKENFAEHIG`).
- `<ZWEIG-CHECKOUT>`: ein Checkout von vibemind-os am PC auf `<commit>`, nicht ein Betriebs-Checkout.
- `<marketing-checkout-pc>`: der Checkout von vibemind-os am PC, aus dem die `marketing-api` läuft.
- `<marketing-umgebung-pc>`, `<marketing-umgebung-vm>`: die Datei mit Zeilen `NAME=WERT`, aus der die
  `marketing-api` am PC bzw. auf der VM ihre Umgebung liest (auf der VM zeigt `systemctl cat marketing-api`, welche).
- `<vm>`: ssh-Ziel der VM, auf der die zweite `marketing-api` (`marketing-api.service`, schlanker Checkout
  `~/marketing-os`) läuft.
- `<python>`: das Python der Projektumgebung am PC.
- `<vorher>`: der Commit, auf dem ein Checkout vor dem Schritt stand (`git rev-parse --short HEAD`, vorher notieren).
- `<marke-b>`: eine zweite Marke aus Welle 0, Schritt 5 (in den Tests `markeb`).

Vorab: Claim in `002_Koordination_Live.md` (Mini-PC: Datenbank, Schema `marketing`; VM: `marketing-api`; PC:
`marketing-api`, Betriebs-voice) und im `WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim nichts
anfassen und nachfragen.

**Reihenfolge in einem Satz:** erst Welle 0 und Welle 1a, dann 114 proben und einspielen, dann der Abgleich, dann die
`marketing-api` auf PC und VM, dann die Prüfung, zuletzt die App. **Die neue App nie vor Schritt 4 auf beiden
Rechnern:** Der alte Stand von Marketing kennt den Kopf `X-VibeMind-Organisation` nicht. Er zeigt dann still die Marke
aus dem Cookie `mk_firma`, auch wenn in der App eine andere Marke aktiv ist. Die alte App darf dagegen jederzeit neu
starten; sie schickt Marketing keinen Kopf.

**Gepusht wird in zwei Teilen**, nur auf `origin`. Nach Schritt 2 nur vibemind-os: Die VM holt Marketing von
GitHub. voice, der Pin `voice` in vibemind-os und der Pin `vibemind-os` im äußeren Repo erst in Schritt 6, damit die
neue App nie aufgegriffen wird, bevor beide `marketing-api` auf dem neuen Stand sind. Bis Schritt 4 läuft auf der VM
kein `marketing-aktualisieren.sh`, auch nicht über das Update von Sales (`deploy/update.sh` ruft es auf).

**Zurück geht es in umgekehrter Reihenfolge:** erst der Rückweg von Schritt 6, dann 4, zuletzt 2. Schritt 3 und 5
hinterlassen nichts. Schritt 1 lässt nichts in der Datenbank, aber auf dem Mini-PC den Ordner `~/marketing-1b` mit
den vier SQL-Dateien und der Sicherung `vor-114.sql`. Er bleibt, solange der Rückweg von Schritt 2 gebraucht werden
kann; aufgeräumt wird er wie am Ende von Schritt 2 beschrieben, nach einem vollständigen Rückweg ebenso (eigenes Ja).
Der Rückweg von Schritt 2 nie, solange irgendwo der neue Stand der `marketing-api` läuft: Er ruft die neue Form
`pult_mandant_einrichten(name, von, kennung)`, die der Rückweg entfernt.

## Schritt 1: Voraussetzungen und Probe auf der echten Datenbank

**a) Welle 0 und Welle 1a sind ausgerollt.** Dieser Schritt liest nur und ändert nichts. Beide Listen sind noch nicht
gelaufen; 1b kommt erst nach ihnen, zuerst `docs/operations/2026-12-14-orga-marken-welle-0-ausrollen.md` bis
Schritt 7, dann `docs/operations/2026-12-14-orga-marken-welle-1a-ausrollen.md` bis Schritt 7. Auf dem Mini-PC:

```
printf '%s\n' "SELECT kurzname, art FROM zugang.organisation ORDER BY art, kurzname;" | <psql>
grep -c '^VIBEMIND_ZUGANG_UEBER=' ~/abrechnung-build/spaces/abrechnung/laufzeit/werte.env
```

Erwartung: genau eine Zeile mit Art `ueber` (`<kurzname-plattform>`), `vibemind` mit Art `marke`, und `1` (die
Abrechnung hat ihre Einstellung aus 1a, Schritt 3). Die App zeigt den Umschalter der Marke, und Abrechnung, Portfolio
und Custom Spaces folgen ihm. Sonst **anhalten**.

**b) Stufe von Marketing lesen.** Dieser Schritt liest nur und ändert nichts. Nur diese Namen zeigen, nie die ganze
Datei (darin steht `MARKETING_UI_KEY`). Am PC:

```
Select-String -LiteralPath <marketing-umgebung-pc> -Pattern '^VIBEMIND_ZUGANG_(URL|ORGANISATION|STUFE_MARKETING|UEBER)='
```

Auf der VM: `ssh <vm> "grep -E '^VIBEMIND_ZUGANG_(URL|ORGANISATION|STUFE_MARKETING|UEBER)=' <marketing-umgebung-vm>"`.
Die Stufe notieren (fehlt die Zeile, gilt `aus`). Diese Liste ändert sie nicht. Auf `aus` öffnet nur der feste
Schlüssel, und nie für eine andere Marke als `vibemind`: In der App bekommt jede andere Marke im Marketing eine Absage
(403, schickt die App die Anmeldung, schon heute 401). Andere Marken bedient Marketing erst ab `melden`, nach
`spaces/zugang/deploy/einlass.md`, „Reihenfolge beim Einschalten“ (eigene Liste, eigenes Ja je Schritt). Das darf vor
oder nach dieser Liste geschehen.

**c) Dateien auf den Mini-PC.** Eigenes Ja des Betreibers. Am PC im `<ZWEIG-CHECKOUT>`:

```
git archive --format=tar <commit> spaces/marketing/db/114_marke_kennung.sql spaces/marketing/db/verify_114.sql spaces/marketing/db/rueckweg/114_marke_kennung_zurueck.sql spaces/marketing/db/pruefen_marken_abgleich.sql | ssh <mini-pc> 'mkdir -p ~/marketing-1b && tar -x -C ~/marketing-1b'
```

Das legt nur diese vier Dateien unter `~/marketing-1b` ab. Alle Befehle auf dem Mini-PC unten laufen dort.

**d) Heutigen Stand lesen und sichern.** Dieser Schritt liest nur und ändert nichts an der Datenbank:

```
printf '%s\n' "SELECT to_regprocedure('marketing.pult_mandant_einrichten(text, text, text)') IS NULL AS ohne_drei, marketing._mandant_id_aus_name('Marke B') AS regel;" | <psql>
printf '%s\n' "SELECT pg_get_functiondef('marketing._mandant_id_aus_name(text)'::regprocedure);" "SELECT pg_get_functiondef('marketing.pult_mandant_einrichten(text, text)'::regprocedure);" | <psql> -At > ~/marketing-1b/vor-114.sql
```

Erwartung: `ohne_drei` ist `t`, `regel` ist `marke_b` (Stand von 086). Die Sicherung `vor-114.sql` liegt außerhalb
jedes Repos. Der Rückweg von 114 stellt beide Funktionen wörtlich wie in 086 her. Weicht die gesicherte Fassung
inhaltlich von 086 ab (etwa durch eine Änderung von Hand), **anhalten**: Der Rückweg würde diese Änderung verlieren.

**e) Probe mit `ROLLBACK`.** Eigenes Ja des Betreibers. Eine grüne Wegwerf-Datenbank heißt nicht, dass die echte
passt. Darum laufen 114, `verify_114` und der Rückweg einmal auf der echten Datenbank, in **einer** Transaktion, die
immer zurückgerollt wird (dasselbe wie `spaces/marketing/scripts/migration_probe.py`, nur über `<psql>`):

```
( printf 'BEGIN;\n'; grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/114_marke_kennung.sql; \
  grep -v -x -e 'BEGIN;' -e 'ROLLBACK;' spaces/marketing/db/verify_114.sql; \
  grep -v -x -e 'BEGIN;' -e 'COMMIT;' spaces/marketing/db/rueckweg/114_marke_kennung_zurueck.sql; \
  printf "SELECT to_regprocedure('marketing.pult_mandant_einrichten(text, text, text)') IS NULL AS ohne_drei, marketing._mandant_id_aus_name('Marke B') AS regel;\n"; \
  printf 'ROLLBACK;\n' ) | <psql>
```

**Prüfen:** kein Fehler; die Zeile `NOTICE:  verify_114 ok`; nach dem Rückweg `ohne_drei` gleich `t` und `regel`
gleich `marke_b`; letzte Zeile `ROLLBACK`. Danach die erste Abfrage aus d) noch einmal: dasselbe wie vorher. Die
Probe legt nur Probe-Marken `probe114…` an, und auch die nur innerhalb der zurückgerollten Transaktion.

Nur `verify_114` gilt. `verify_086` und `verify_091` hier nicht gegen 114 laufen lassen, sie werden rot (siehe
Schritt 2).

**Rückweg:** In der Datenbank hinterlässt der Lauf nichts. Auf dem Mini-PC bleibt `~/marketing-1b` mit den vier
SQL-Dateien aus c) und der Sicherung `vor-114.sql` aus d); er wird erst nach Schritt 6 aufgeräumt (Ende von
Schritt 2). Bei einem Fehler: anhalten, nichts einspielen, die echte Datenbank nicht still „reparieren“, sondern den
Befund der Bau-Sitzung geben.

Nur mit eigenem Ja des Betreibers.

## Schritt 2: 114 einspielen

**Was:** 114 ersetzt `marketing._mandant_id_aus_name` und `marketing.pult_mandant_einrichten(name, von)` und legt
`marketing.pult_mandant_einrichten(name, von, kennung)` neu an. Neue Kennungen aus einem Namen entstehen ab jetzt
ohne `_` (aus „Marke B“ wird `markeb`, eine Kollision bekommt `2`, `3`, … ohne `_`). Mit der neuen Form gibt die
Marketing-API einer Marke ihren Kurznamen als Kennung vor. Keine Zeile ändert sich: Bestehende Kennungen bleiben, wie
sie sind. Die Rechte der neuen Form sind dieselben wie die der Form mit zwei Argumenten, ohne `PUBLIC`. Der laufende,
noch alte Stand der `marketing-api` ruft nur die Form mit zwei Argumenten; seine „Neue Marke“ bekommt ab jetzt
Kennungen ohne `_`.

**Befehl,** auf dem Mini-PC in `~/marketing-1b` (eine Transaktion, `lock_timeout` 5 s, wiederholbar):

```
<psql> < spaces/marketing/db/114_marke_kennung.sql
<psql> < spaces/marketing/db/verify_114.sql
```

**Prüfen:** kein Fehler; `verify_114` endet mit `NOTICE:  verify_114 ok` und `ROLLBACK` (es klammert sich selbst und
ändert nichts). Die erste Abfrage aus Schritt 1 d) zeigt jetzt `ohne_drei` gleich `f` und `regel` gleich `markeb`.
Danach (eigenes Ja) nur vibemind-os `master` pushen, nur auf `origin`. Sein Pin `voice` zeigt dabei noch nicht auf
`<voice-commit>` (sonst zeigte ein Pin auf einen Stand, den GitHub noch nicht hat). voice und beide Pins folgen in
Schritt 6.

**Bekannt rot nach 114, kein Grund für den Rückweg.** Zwei ältere Prüfdateien erwarten Kennungen mit `_`:

- `verify_086` bricht in Fall (b) ab, mit der Meldung `verify_086: Müller & Söhne GmbH -> muellersoehnegmbh`.
  Ließe man (b) aus, wären auch (c) und (d) rot (`einrichten gab {"id": "probe086a", …}`,
  `(d) erste id {"id": "probe086d", …}`), ebenso die späteren Fälle, die eine Probe-Marke über
  `pult_mandant_einrichten` anlegen und dann `probe_086_…` erwarten.
- `verify_091` besteht (a) bis (d) und bricht in (e) ab: 114 legt die Probe-Marke als `probe091e` an, der Fall
  schreibt dann einen Auftrag für `probe_091_e`, und der Fremdschlüssel von `marketing.marken_auftraege` auf
  `marketing.mandanten` lehnt ab. Fall (f) erwartet ebenso `probe_091_l`.

Beide gelten für 086 und 091 ohne 114. Nach 114 prüft `verify_114`. Wer sie trotzdem laufen lässt, dann nur über
die Probe mit `ROLLBACK` wie in Schritt 1 e): Anders als `verify_114` klammern sie sich nicht selbst und ließen sonst
ihre Probe-Marken stehen.

**Regel ab jetzt:** 086 nie erneut einspielen ohne danach 114 (086 schreibt die alte Regel mit `_` zurück). Nach
einem erneuten Einspielen von 064, 066, 078 oder 086 gilt wie bisher „danach 091“, dann 114 und `verify_114`.

**Rückweg** (erst nach dem Rückweg von Schritt 4, siehe oben), eigenes Ja, auf dem Mini-PC in `~/marketing-1b`:

```
<psql> < spaces/marketing/db/rueckweg/114_marke_kennung_zurueck.sql
```

Er entfernt die Form mit drei Argumenten und stellt die beiden anderen Funktionen wörtlich wie in 086 her. Er fasst
keine Zeile an: Marken, die mit 114 entstanden sind, behalten ihre Kennung ohne `_`. Danach zeigt die erste Abfrage
aus Schritt 1 d) wieder `t` und `marke_b`, und `verify_086` gilt wieder.

**Aufräumen** (eigenes Ja, auf dem Mini-PC): `~/marketing-1b` bleibt stehen, solange dieser Rückweg gebraucht werden
kann, denn dort liegen die Rückweg-Datei, der Abgleich für Schritt 3 und die Sicherung `vor-114.sql`. Erst wenn der
Betreiber Welle 1b nach Schritt 6 als bleibend erklärt oder dieser Rückweg gegangen ist: `rm -r ~/marketing-1b`.

Nur mit eigenem Ja des Betreibers.

## Schritt 3: Abgleich der Marken

**Was:** Ab der App aus Schritt 6 ist die Marke im Marketing die aktive Organisation, und ihr Kurzname ist die
Kennung der Zeile in `marketing.mandanten`. Der Abgleich zeigt, wo beide Seiten nicht zusammenpassen. Dieser Schritt
liest nur und ändert nichts: Die Datei läuft in einer Transaktion `READ ONLY` und endet mit `ROLLBACK`.

**Befehl,** auf dem Mini-PC in `~/marketing-1b`:

```
<psql> < spaces/marketing/db/pruefen_marken_abgleich.sql
```

**Ergebnis:** `(0 rows)` (deutsch `(0 Zeilen)`) heißt: keine Abweichung, weiter mit Schritt 4. Sonst steht je
Abweichung eine Zeile mit `befund`, `kennung`, `name`, `aktiv` und `einrichtung`. Die Liste geht an den Betreiber; er
entscheidet je Zeile:

- `kennung_ungueltig`: Die Kennung passt nicht auf `^[a-z][a-z0-9]{1,30}$` (etwa mit `_`). Diese Marke kann nie eine
  Organisation werden. In der App ist sie nach Schritt 6 nicht mehr erreichbar, außerhalb der App nur über den
  Cookie-Weg, solange Marketing nicht auf `scharf` steht. Ein Umbenennen ist eine eigene Entscheidung, nicht Teil
  dieser Liste. Dieselben Marken nennt die `marketing-api` nach Schritt 4 beim Start im Log
  („Marke <id> kann keine Organisation werden“).
- `ohne_organisation`: Die Kennung ist gültig, aber es gibt keine Organisation der Art `marke` mit diesem Kurznamen.
  In der App ist sie erst erreichbar, wenn sie nach Welle 0, Schritt 5 als Marke angelegt ist (eigenes Ja je Marke,
  Rückweg dort). Danach den Abgleich wiederholen.
- `ohne_marketing`: Eine Marke im Zugangsdienst hat noch keine Zeile in Marketing. Das ist keine Störung: Beim ersten
  Aufruf in der App führt Marketing in die Einrichtung, mit dem Kurznamen als Kennung.

Weiter erst, wenn der Betreiber jede Zeile gelöst oder bewusst so gelassen hat.

**Rückweg:** Es gibt nichts zurückzugehen, der Abgleich hinterlässt nichts. Wer nach Welle 0, Schritt 5 eine Marke
anlegt, geht deren Rückweg dort.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas umgestellt wird.

## Schritt 4: `marketing-api` am PC und auf der VM mit `VIBEMIND_ZUGANG_UEBER`

**Was:** Beide `marketing-api` bekommen den neuen Stand und `VIBEMIND_ZUGANG_UEBER=<kurzname-plattform>`. Nur dann
nimmt Marketing eine Anfrage für eine andere Marke an, die der Zugangsdienst erlaubt hat. Ohne Kopf arbeitet
Marketing wie bisher (Cookie, Umschalter, „Neue Marke“). Die Stufe aus Schritt 1 b) bleibt unverändert. Beide Rechner
müssen auf den neuen Stand, denn die App kann auf jede der beiden zeigen (`MARKETING_UI_URL`).

Der neue Stand braucht in seinem Checkout auch `spaces/zugang/einlass.py` mit `organisation_der_anfrage` (1a) und
`marke_kurzname_ok` (1b). Fehlt `marke_kurzname_ok`, startet die `marketing-api` nicht (Fehler beim Import, der
Editor holt sie beim Laden). Fehlt `organisation_der_anfrage`, startet sie zwar, aber jede Anfrage an die
Oberfläche mit dem Kopf `X-VibeMind-Organisation` (auf `scharf` jede Anfrage) scheitert mit einem Fehler. Darum
prüft Punkt 2 beide.

**a) PC,** je mit eigenem Ja:

1. Im `<marketing-checkout-pc>` zuerst `git status`: Vorbestehende Arbeit dort gehört nicht dieser Liste und wird
   nicht verworfen. `<vorher>` notieren. Erst lesen: `git diff --stat <vorher> <commit> -- spaces/marketing spaces/zugang`.
   Steht dort auf master noch nicht ausgelieferte Arbeit außer Welle 1b: **anhalten und den Betreiber fragen.** Sonst
   `spaces/marketing` und `spaces/zugang` auf `<commit>` bringen, wie bisher als Betriebs-Commit
   („spaces/marketing und spaces/zugang auf master …“).
2. Prüfen, liest nur:
   `Select-String -LiteralPath <marketing-checkout-pc>\spaces\zugang\einlass.py -Pattern '^def organisation_der_anfrage', '^def marke_kurzname_ok'`
   findet zwei Zeilen. Sonst anhalten.
3. In `<marketing-umgebung-pc>` die Zeile `VIBEMIND_ZUGANG_UEBER=<kurzname-plattform>` ergänzen, nach der Anleitung
   des PC-Betriebs. Das ändert nur die Konfiguration; die laufende API liest sie erst beim Start.
4. Die laufende `marketing-api` neu starten, nach der Anleitung des PC-Betriebs. Den Prozess nie über den Port
   suchen: `Get-NetTCPConnection -State Listen` liefert auf diesem Rechner für lauschende Ports nichts
   (`marketing-dienste-starten.ps1`, Kommentar bei `Test-Port`). Gibt die Anleitung keinen Weg vor, so:
   - Die Prozesse über ihre Kommandozeile finden, liest nur:
     `$p = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'spaces\.marketing\.api\.server' }); $p | Select-Object ProcessId, ParentProcessId, ExecutablePath; $p | Where-Object { $_.ParentProcessId -notin $p.ProcessId } | ForEach-Object { "Wurzel: $($_.ProcessId)" }`.
     Erwartung: genau zwei Zeilen und genau eine `Wurzel`. Der PC startet die API über `.venv\Scripts\python.exe`
     (`marketing-dienste-starten.ps1`, `$Venv`). Das ist ein Starter, der den eigentlichen Python als Kind mit
     derselben Kommandozeile startet. Die Wurzel ist der Treffer, dessen `ParentProcessId` keine `ProcessId` eines
     anderen Treffers ist; die zweite Zeile ist ihr Kind (ihre `ParentProcessId` ist die `ProcessId` der Wurzel).
     Sieht es anders aus (keine Zeile, eine, mehr als zwei, mehr als eine Wurzel oder zwei Zeilen, die nicht Wurzel
     und Kind sind): anhalten, der Betreiber entscheidet.
   - Die Wurzel samt Kind beenden: `taskkill /T /F /PID <ProcessId der Wurzel>`. Danach dieselbe Abfrage: keine
     Zeile mehr. Steht noch eine da: anhalten, nicht neu starten, der Betreiber entscheidet.
   - Neu starten lässt die API der Marketing-Wächter, losgelöst von jeder Shell (geplante Aufgabe „VibeMind Marketing
     (Waechter)“, alle 5 Minuten; er startet über `marketing-dienste-starten.ps1 -Nur`). Sofort statt in bis zu
     5 Minuten: `Start-ScheduledTask -TaskName 'VibeMind Marketing (Waechter)'`. Nicht `powershell -File …` aus
     einer offenen Shell: Was daraus startet, hängt an dieser Sitzung. Ist der Wächter abgeschaltet
     (`logs\marketing\waechter.aus`) oder die Aufgabe nicht angelegt: anhalten und die Anleitung des PC-Betriebs
     fragen.

**Prüfen** (liest nur):

- `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:5510/api/health` zeigt `200`, und die Abfrage der
  Kommandozeile aus 4 zeigt wieder das Paar aus Starter und Python: zwei Zeilen, eine `Wurzel` und ihr Kind, beide
  mit neuer `ProcessId`.
- **Nur der neue Stand besteht:** der Ausschnitt aus Schritt 5 (führt der Betreiber selbst aus) zeigt `markeb 403`
  und bei `vibemind` `kein Umschalter`. Der alte Stand kennt den Kopf nicht und antwortet beide Male wie ohne Kopf
  (`200`). Auf Stufe `scharf` öffnet der Schlüssel allein nichts (`401` für alle drei): Dann belegen die neue
  `ProcessId` nach dem Neustart aus dem geprüften Checkout (Punkt 2) den Stand, und den Unterschied zeigt erst die
  App in Schritt 6.
- Das Log der API liegt in `logs\marketing` im Ordner über `<marketing-checkout-pc>` (so setzt es
  `marketing-dienste-starten.ps1`): `marketing_api.err.log` (Python-Log, Warnungen) und `marketing_api.log`; der Lauf
  vor dem Neustart liegt in `marketing_api.prev.log` bzw. `marketing_api.err.prev.log`. Darin kein Fehler beim
  Import. Beim Start erlaubt und erwartet sind nur diese Zeilen von Welle 1b:
  - „Marke <id> kann keine Organisation werden“, für genau die Marken `kennung_ungueltig` aus Schritt 3;
  - „Kurznamen der Marken beim Start nicht prüfbar (<Fehlerart>), es geht weiter“, wenn die Datenbank beim Start
    nicht lesbar war (harmlos, der Start läuft weiter; die Prüfung ist dann nur nicht geschehen).
  Keine dieser Zeilen heißt nicht „alter Stand“: Ohne ungültige Kennung und mit lesbarer Datenbank schreibt der neue
  Stand nichts. Darum zählt der Ausschnitt oben.

**Rückweg:** Im `<marketing-checkout-pc>` `spaces/marketing` und `spaces/zugang` auf `<vorher>`, die API wie in 4 neu
starten. Die Zeile `VIBEMIND_ZUGANG_UEBER` darf stehen bleiben: Der alte Stand reicht keinen Kopf an den Einlass
weiter.

**b) VM,** je mit eigenem Ja, erst nach dem Push aus Schritt 2:

1. Prüfen, liest nur: `ssh <vm> "git -C ~/marketing-os sparse-checkout list; git -C ~/marketing-os rev-parse --short HEAD"`.
   Die Liste muss `spaces/zugang` abdecken (oder ein Ordner darüber). Sonst anhalten: Ein anderer Ausschnitt ist
   eine eigene Entscheidung. Den Commit als `<vorher>` notieren.
2. In `<marketing-umgebung-vm>` die Einstellung setzen (ändert nur die Datei; mit `sudo`, wenn sie dem Dienst gehört):
   `( sed -i '/^VIBEMIND_ZUGANG_UEBER=/d' <marketing-umgebung-vm>; [ -z "$(tail -c1 <marketing-umgebung-vm>)" ] || echo >> <marketing-umgebung-vm>; printf 'VIBEMIND_ZUGANG_UEBER=%s\n' '<kurzname-plattform>' >> <marketing-umgebung-vm> )`.
3. Neuer Stand und Neustart: `bash ~/sales-claw/deploy/marketing-aktualisieren.sh`. Das Skript zieht den schlanken
   Checkout nach und startet `marketing-api` selbst neu, wenn sich unter `spaces/marketing` etwas geändert hat. Steht
   der Checkout schon auf `<commit>`, startet es nicht neu: dann `sudo systemctl restart marketing-api`.

**Prüfen** (liest nur): `git -C ~/marketing-os rev-parse --short HEAD` zeigt `<Git-Kurz-SHA>`;
`grep -c -e '^def organisation_der_anfrage' -e '^def marke_kurzname_ok' ~/marketing-os/spaces/zugang/einlass.py`
zeigt `2`; `systemctl is-active marketing-api` zeigt `active`; `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5510/api/health`
zeigt `200`; `journalctl -u marketing-api -n 200` zeigt keinen Fehler beim Import und höchstens dieselben Zeilen
„Marke <id> kann keine Organisation werden“ wie am PC, gegebenenfalls „Kurznamen der Marken beim Start nicht prüfbar
…“. **Nur der neue Stand besteht:** der Ausschnitt aus Schritt 5 auf der VM (führt der Betreiber selbst aus) zeigt
`markeb 403` und bei `vibemind` `kein Umschalter`; der alte Stand antwortete wie ohne Kopf.

**Rückweg:** `git -C ~/marketing-os checkout --detach <vorher>` und `sudo systemctl restart marketing-api`. Solange
der Rückweg gilt, kein `marketing-aktualisieren.sh`: Es holte master wieder. Dauerhaft zurück geht es nur mit einem
Revert auf master (eigenes Ja, nie Force-Push). Die Zeile `VIBEMIND_ZUGANG_UEBER` darf stehen bleiben.

Nur mit eigenem Ja des Betreibers.

## Schritt 5: Prüfen, ohne Kopf wie bisher, mit Kopf `vibemind` dieselbe Seite

Dieser Schritt liest nur und ändert nichts. **Diesen Schritt führt der Betreiber selbst aus,** weil der Ausschnitt
den Wert von `MARKETING_UI_KEY` aus der Umgebungsdatei liest. Er zeigt ihn nie, er sagt nur, ob er gesetzt ist. Der
Ausschnitt fragt `/oberflaeche/newsletter` dreimal: ohne Kopf, mit Kopf `vibemind` und mit Kopf `markeb` (eine
andere Marke; ob es sie gibt, ist hier gleich).

```
import re, sys, urllib.error, urllib.request
werte = {}
for z in open(sys.argv[1], encoding='utf-8').read().splitlines():
    z = z.strip()
    if z and not z.startswith('#') and '=' in z:
        n, w = z.split('=', 1)
        werte[n.strip().removeprefix('export ').strip()] = w.strip().strip('"').strip("'")
k = werte.get('MARKETING_UI_KEY', '')
print('Schluessel gesetzt:', bool(k))
for kopf in (None, 'vibemind', 'markeb'):
    r = urllib.request.Request('http://127.0.0.1:5510/oberflaeche/newsletter', headers={'Authorization': 'Bearer ' + k})
    if kopf:
        r.add_header('X-VibeMind-Organisation', kopf)
    try:
        with urllib.request.urlopen(r, timeout=15) as a:
            status, text = a.status, a.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as f:
        status, text = f.code, ''
    h1 = re.search(r'<h1>(.*?)</h1>', text)
    print(kopf or 'ohne Kopf', status, 'Umschalter' if 'umschalter firmen' in text else 'kein Umschalter',
          h1.group(1) if h1 else '-')
```

Am PC in PowerShell 7: den Ausschnitt zwischen `@'` und `'@` (das schließende `'@` ganz am Anfang seiner Zeile) mit
`| <python> - <marketing-umgebung-pc>` übergeben. Auf der VM: `python3 - <marketing-umgebung-vm> <<'PY'`, der
Ausschnitt, dann eine Zeile `PY`; als Benutzer, der die Datei lesen darf.

**Erwartung** auf `aus` und `melden`, auf beiden Rechnern:

- `Schluessel gesetzt: True`.
- `ohne Kopf 200`, mit Umschalter, wenn es mindestens zwei aktive Marken gibt, sonst ohne. Wie vor Schritt 4.
- `vibemind 200`, `kein Umschalter`, dieselbe Überschrift wie ohne Kopf: Die Marke steht fest.
- `markeb 403`: Über den festen Schlüssel kommt nie eine andere Marke als `vibemind` hinein.

Auf `melden` steht danach im Log eine gebündelte Zeile mit `art=alter_schluessel` und `ueber=alt`; das ist erwartet.
Auf `scharf` öffnet der Schlüssel allein nichts (`401` für alle drei): Dann gilt die Prüfung in der App in Schritt 6.

Dazu in der laufenden, noch alten App: Der Marketing-Reiter sieht aus wie vorher, mit Umschalter der Firmen.

Bei Abweichung: anhalten, den Rückweg von Schritt 4 gehen.

**Rückweg:** Es gibt nichts zurückzugehen, die Prüfung hinterlässt nichts.

Nur mit eigenem Ja des Betreibers, soweit dabei etwas umgestellt wird.

## Schritt 6: Erst dann die App mit `marketing` in `MARKENFAEHIG`

**Vorher prüfen.** Dieser Schritt liest nur und ändert nichts. Alle Punkte müssen stimmen, sonst nicht weiter:

1. Schritt 2 bis 5 sind durch, auf PC **und** VM.
2. Jede Zeile aus dem Abgleich (Schritt 3) ist gelöst oder bewusst so gelassen. Eine Marke ohne Organisation ist in
   der App ab jetzt nicht mehr im Marketing erreichbar.
3. Die Stufe aus Schritt 1 b) ist bekannt. Auf `aus` bekommt jede andere Marke als `vibemind` im Marketing eine
   Absage.

**Was:** Die App schickt die aktive Marke im Kopf `X-VibeMind-Organisation` an den Marketing-Reiter und an die
Ansicht „Aus dem Marketing“ im Video Studio. Ein Wechsel der Marke lädt beide neu. Im Marketing-Reiter steht die
Marke dann fest: kein Umschalter der Firmen, die Liste der Marken zeigt nur die aktive, und „Neue Marke“ gibt es in
der App nicht mehr. Eine neue Marke entsteht als Organisation (Welle 0, Schritt 5); ihre erste Seite im Marketing
ist die Einrichtung („Diese Marke ist in Marketing noch nicht eingerichtet.“).

**Befehl:** Erst jetzt (eigenes Ja) pushen, nur auf `origin`, in dieser Reihenfolge: voice (`<voice-commit>`), dann
vibemind-os mit dem Pin `voice` auf `<voice-commit>`, zuletzt das äußere Repo mit dem Pin `vibemind-os`. So zeigt
nie ein Pin auf einen Stand, den GitHub noch nicht hat. Dann Betriebs-voice nach seiner eigenen Anleitung auf
`<voice-commit>` bringen (im Betriebs-Checkout, nicht im Arbeitsbaum; vorher `git status`). Dann die App **einmal**
neu starten. Der Neustart unterbricht laufende Sitzungen und braucht den Moment, den der Betreiber nennt.

**Prüfen** (liest nur):

1. In `vibemind` zeigt der Marketing-Reiter dieselben Inhalte wie vorher, ohne Umschalter der Firmen. „Aus dem
   Marketing“ im Video Studio zeigt die Reels von `vibemind`.
2. Wechsel auf `<marke-b>` ohne Neustart. Auf `aus`: der Marketing-Reiter zeigt eine Absage (403, mit Anmeldung
   401), nie Daten von `vibemind`. Ab `melden`: die eigenen Inhalte von `<marke-b>` oder, ohne Zeile in Marketing,
   die Einrichtung mit der Kennung `<marke-b>`. „Aus dem Marketing“ lädt neu und zeigt kein Bild von `vibemind`.
3. Wechsel zurück auf `vibemind`: alles wie in 1.

Eine Einrichtung nur für eine Marke starten, die Marketing wirklich nutzen soll: Sie legt eine Zeile in
`marketing.mandanten` an (eigenes Ja). Abbrechen lässt die Zeile mit `einrichtung = abgebrochen` stehen.

Bei Abweichung: anhalten, den Rückweg dieses Schritts gehen.

**Rückweg:** Betriebs-voice auf den vorherigen Commit und die App neu starten. Die gepushten Stände bleiben; ein
Revert ist eine eigene Entscheidung (nie Force-Push). Die `marketing-api` darf auf dem neuen
Stand bleiben: Ohne Kopf arbeitet sie wie bisher.

Nur mit eigenem Ja des Betreibers.

## Bekannte Grenzen

- Pult-, Agent- und Arbeiterwege (`/api/pult/*`, `/api/agent/*`, `/api/*/arbeiter/*`) vertrauen dem mitgegebenen
  `mandant` (Sales-Oberfläche, Agenten). Das ändert 1c bzw. `scharf`.
- Der Telegram-Bot des Betreibers wählt die Firma selbst.
- `POST /api/pult/marke/chat` beachtet jetzt `kontext["kennung"]`: Wer einen Pult-Schlüssel hat (Sales, Agenten,
  Telegram-Bot), kann die Kennung einer neuen Marke wählen. Das ist nicht mehr, als ein Pult-Schlüssel ohnehin
  erlaubt.
- Die Arbeiter bearbeiten alle Marken.
- `WERKBANK_ERKLAER_MARKEN` zeigt absichtlich eine fremde Marke.
- Das Laura-Material ist eine gemeinsame Liste für alle Marken.
- `video_werke.mandant` hat keinen Fremdschlüssel auf `marketing.mandanten`.
- Außerhalb der App bleibt der Cookie-Weg (Umschalter, „Neue Marke“), bis Marketing auf `scharf` steht.
- Mit fester Marke kann die Bildzuordnung im Editor ein geteiltes Bild der eigenen Marke zuordnen; die anderen Marken
  verlieren es dann. Vor Mitgliedern nur einer Marke klären.
- Die Prüfung im Editor, ob ein Inhalt der Marke gehört, prüft nicht ihren Zustand (`ABGESCHALTET`,
  `EINRICHTUNG_FEHLT`).
- In der App lässt sich die eigene letzte aktive Marke nicht löschen: Die Liste zeigt nur sie.
- Vorschau-Adressen der Editor-Bilder, die vor dem Umschalten auf `scharf` ausgestellt wurden, gelten auf dem alten
  offenen Weg `/oberflaeche/editor/bild/<token>/<name>` noch bis zu 15 Minuten.
