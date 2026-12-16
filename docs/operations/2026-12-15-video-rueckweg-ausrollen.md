# Rückweg des fertigen Videos nach Rowboat — Liste fürs Ausrollen

Stand: 2026-12-15, überarbeitet nach der Durchsicht der Koordination und dem Entscheid des Betreibers zum Erstlauf. Gebaut ist
der Zweig `cc/video-rueckweg` in vibemind-os; der Ausroll-Zweig `cc/video-rueckweg-ausrollen` liegt auf `origin` (siehe 0c).
Nichts ist zusammengeführt, nichts ausgerollt, nichts neu gestartet, kein Schlüssel angelegt. Diese Sitzung hat keine echte Datenbank und kein echtes Rowboat angefasst. Die Koordination
hat die Abfrage am 15.12. einmal lesend geprobt (siehe „Vor Schritt 3“).

Spec: `docs/superpowers/specs/2026-12-15-video-rueckweg-design.md` (Abschnitte „Ausrollen“, „Auflagen der
Koordination“, „Verweis im Konzept“).
Plan: `docs/superpowers/plans/2026-12-15-video-rueckweg.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja des Betreibers. Ein Ja gilt nur für diesen einen
Schritt, nicht für den nächsten. Schritte, die nur lesen, sind als solche markiert. Auch sie laufen erst nach einem
Ja, weil sie den Mini-PC, die Datenbank oder Rowboat berühren.

**Claims für jeden Schritt auf dem Mini-PC:** Vor dem Start wird der Schritt zweimal geclaimt: in `WORKBOARD.md` im Repo
Vibemind_V1 und im Vault in `C:\Users\User\Desktop\secondbrain\00_Meta\002_Koordination_Live.md`. Beide Claims
sofort committen. Im Vault nur `git add <Pfad>`, nie `commit -a`. Nach dem Schritt beide Claims freigeben und das
ebenso sofort committen. Steht dort ein fremder aktiver Claim auf dem Mini-PC oder auf `~/marketing-os`: nicht anfangen,
den Betreiber fragen.

## Was der Rückweg tut

Der Betreiber übergibt in Rowboat ein Videokonzept an die Werkbank. Ist das Video fertig, schreibt der Werkbank-Bote auf dem
Mini-PC spätestens einen Takt (60 s) später zwei Dinge nach Rowboat:

1. **Eine Notiz neben dem Konzept:** `knowledge/Konzepte/<Name> – Video.md` (Gedankenstrich, je ein Leerzeichen
   davor und danach). Bei einer neuen Fassung wird die Notiz ersetzt.
2. **Einen Verweis im Konzept** `knowledge/Konzepte/<Name>.html`:
   - im Datenblock (`<script id="rowboat-konzept" …>`) einen Eintrag `[[Konzepte/<Name> – Video]]` in `bezuege`,
     falls er fehlt. Sonst bleibt der Block Zeichen für Zeichen gleich.
   - am Ende der Seite einen kleinen Kasten mit `id="rowboat-video-rueckweg"`: „Video fertig (Fassung n, m:ss)“ und
     ein Knopf „Notiz zum Video öffnen“. Bei neuer Fassung wird nur dieser Kasten ersetzt.

Der Bote liest das Konzept zuerst. Erst danach schreibt er die Notiz und dann den Verweis. Fehlt die Konzept-Datei
(Betreiber, 15.12.), schreibt er nichts: keine Notiz, kein Verweis. Er merkt sich das für diesen Auftrag und diese
Fassung und liest das Konzept dafür nicht wieder. Ein neuer Auftrag oder eine neue Fassung prüft wieder.

Das Konzept wird mit `expectedEtag` geschrieben. Hat jemand die Seite inzwischen geändert, scheitert das Schreiben,
und der Bote versucht es im nächsten Takt mit dem neuen Stand. Ist der Datenblock kaputt oder fehlt `</body>`, bleibt
das Konzept unberührt, und nur die Notiz entsteht. Nach 10 gescheiterten Versuchen in Folge gibt der Bote den Verweis
für diese Fassung auf.

Der Bote liest die Datenbank nur (ein SELECT). Er spricht Rowboat nur über `workspace:readFile` und
`workspace:writeFile` an, mit einem eigenen, engen Schlüssel. Ein kleiner Merker auf dem Mini-PC hält fest, welche Fassung
schon geschrieben ist. So schreibt der Bote nur bei einer Änderung.

### Der Code

Zweig `cc/video-rueckweg` in vibemind-os, alle Commits ab `bb6b46c9`. Code und Tests:

| Datei | Was |
|---|---|
| `spaces/marketing/workers/konzept_lesen.py` | neu, byte-gleiche Kopie des Konzept-Prüfers aus Rowboat |
| `spaces/marketing/workers/video_rueckweg.py` | neu, Notiz, Verweis, Merker, ein Durchgang je Takt |
| `spaces/marketing/workers/werkbank_bote.py` | geändert, `rueckweg()` mit eigenem Schlüssel, `takt()` ruft ihn nach dem bisherigen Durchgang |
| `spaces/marketing/workers/tests/test_konzept_lesen_kopie.py` | neu |
| `spaces/marketing/workers/tests/test_video_rueckweg.py` | neu |
| `spaces/marketing/workers/tests/test_video_rueckweg_durchgang.py` | neu |
| `spaces/marketing/workers/tests/test_werkbank_bote.py` | erweitert |

Dazu drei Doku-Dateien (diese Liste, Spec, Plan). Die volle Liste der zehn Dateien steht in 0c.

Ein Fehler im Rückweg hält die bisherige Arbeit des Boten nie an. `takt()` fängt ihn ab und schreibt nur den Typnamen
ins Log. Keine der zehn Dateien wird von `marketing-api` geladen.

## Schritt 0 — Voraussetzungen (nur lesen)

**0a Pfadgrenze im Rowboat-Server (Pflicht).** Der Rowboat-Server muss enge Schlüssel auf einen Ordner begrenzen
können. Das ist im Rowboat-Fork auf dem Zweig `cc/haengender-lauf` gebaut, Commit `3ca180f0a`.
**Ausgerollt** als Rowboat-Paket Teil A am 15.12. um 19:23:04 (Container-Start): Fork-Stand `d4d2eeb37`, enthält `3ca180f0a` und `412897e13`, Bündel sha256 `e48a83cf…5c2902` (von der Koordination 19:27/19:29 gemessen).
**Ohne diese Grenze wird KEIN Schlüssel angelegt.** Das Ausrollen des Forks ist nicht Teil dieser Liste. Die
Prüfungen unten bleiben trotzdem Pflicht: Sie zeigen, dass am Tag des Ausrollens noch dieses Bündel läuft.

**Reihenfolge:** Der Rückweg kommt erst nach Teil A des Rowboat-Pakets (Pfadgrenze; Server-Prozess jünger als das
Bündel). Teil A ist seit 15.12. 19:23:04 ausgerollt.

Prüfen, ob die Grenze im Bündel steht UND der laufende Prozess dieses Bündel geladen hat (nur lesen, eigenes Ja des
Betreibers):
- `docker exec rowboat-headless-rowboat-server-1 grep -cF '[scoped-key] fatal:' rowboat-server.cjs` liefert
  mindestens `1`. Bei `0` anhalten: Ein altes Bündel kennt den Unterbefehl `scoped-key` nicht und startete stattdessen
  einen zweiten Rowboat-Server im laufenden Container.
- `docker exec rowboat-headless-rowboat-server-1 grep -cF 'limits the file channels' rowboat-server.cjs` liefert
  mindestens `1`. Der Satz steht nur in der Hilfe des neuen Bündels zu `--path`. Bei `0` anhalten: Die Pfadgrenze ist
  noch nicht ausgerollt.
- **Der laufende Prozess muss jünger sein als das Bündel.** Die beiden Prüfungen oben lesen nur die Datei. Ein
  Server, der noch mit einem alten Bündel läuft, liest `scoped-keys.json` bei jeder Anfrage neu und nähme den neuen
  Schlüssel OHNE Grenze an. `scoped-key list` startet dagegen einen frischen Prozess und zeigt `paths=` trotzdem an.
  Darum die Startzeit des Containers mit der Änderungszeit des Bündels vergleichen (beides als Sekundenzahl, so stört
  die Zeitzone nicht):

  ```
  start=$(date -d "$(docker inspect -f '{{.State.StartedAt}}' rowboat-headless-rowboat-server-1)" +%s)
  buendel=$(docker exec rowboat-headless-rowboat-server-1 stat -c %Y rowboat-server.cjs)
  [ "$start" -gt "$buendel" ] && echo "ok: Prozess nach dem Buendel gestartet" || echo "ANHALTEN: Prozess aelter als Buendel"
  ```

  Bei „ANHALTEN“ keinen Schlüssel anlegen. Erst den Server neu starten (eigenes Ja, gehört zum Ausrollen des Forks).
- `docker exec rowboat-headless-rowboat-server-1 grep -cF 'rowboat-video-rueckweg' rowboat-server.cjs` liefert
  mindestens `1`. Das ist der Nachweis für die Schutzregel aus 0b. Bei `0` kein Halt: Der Rückweg geht auch ohne sie,
  aber die Koordination wissen lassen.
- Die Prüfung von Ende zu Ende folgt in Schritt 1d, direkt nach dem Anlegen und vor jeder Einstellung am Boten.

**0b Schutzregel im Konzept-Skill.** Gleicher Fork-Zweig, Commit `412897e13`, seit 15.12. 19:23:04 mit Teil A
ausgerollt (Nachweis: letzte Prüfzeile in 0a).
Die Regel sagt den Rowboat-Agenten, dass sie den Kasten `rowboat-video-rueckweg` und den Eintrag „– Video“ in
`bezuege` beim Ändern eines Konzepts stehen lassen. Ohne sie kann ein Agent beides entfernen. Dann kommt es erst mit
der nächsten Fassung zurück. Die Notiz selbst bleibt davon unberührt. Die Regel kommt mit dem nächsten Rowboat-Bau aus
dem Fork; mit `d4d2eeb37` ist sie drin. Sie hindert den Rückweg nicht, er funktioniert auch ohne sie.

**0c Code-Stand für den Mini-PC: ein fester Stand, nicht master.** `~/marketing-os` auf dem Mini-PC folgt master nicht mehr.
Der Checkout steht losgelöst (detached) auf einem festen Commit, seit 15.12. 19:04 auf `82a9618a`.
Eine Sperre verbietet dort, master auszuchecken oder vorzuspulen. master enthält Arbeit, die noch nicht ausgerollt
ist. Darum kommt der Rückweg nicht über master auf den Mini-PC, sondern so:

1. Die Koordination nennt die Basis: den Commit, der dann in `~/marketing-os` läuft. Unten heißt er `<Basis>` (der
   Mini-PC-Stand). **Stand 15.12. 19:04:** `<Basis>` = `82a9618a`, `<Ausroll-Zweig>` = `cc/video-rueckweg-ausrollen`.
   Läuft am Mini-PC beim Ausrollen ein anderer Commit, baut die Rückweg-Sitzung den Zweig neu.
2. Erst danach baut die Rückweg-Sitzung auf Wort der Koordination einen eigenen Zweig `<Ausroll-Zweig>`: `<Basis>`
   plus nur die Rückweg-Commits (per cherry-pick oder rebase). Sie pusht ihn nach `origin`. Sein Kopf heißt unten
   `<neuer Stand>`. Wer ausrollt, baut diesen Zweig nicht selbst.
3. Vor jedem Schritt auf dem Mini-PC prüfen (nur lesen, im Checkout der Rückweg-Sitzung):

   ```
   git merge-base --is-ancestor <Basis> <neuer Stand> && echo "ok: baut auf der Basis auf"
   git diff --name-only <Basis> <neuer Stand>
   ```

   Die erste Zeile muss `ok` zeigen. Die zweite muss genau diese zehn Dateien zeigen und sonst nichts:

   ```
   docs/operations/2026-12-15-video-rueckweg-ausrollen.md
   docs/superpowers/plans/2026-12-15-video-rueckweg.md
   docs/superpowers/specs/2026-12-15-video-rueckweg-design.md
   spaces/marketing/workers/konzept_lesen.py
   spaces/marketing/workers/tests/test_konzept_lesen_kopie.py
   spaces/marketing/workers/tests/test_video_rueckweg.py
   spaces/marketing/workers/tests/test_video_rueckweg_durchgang.py
   spaces/marketing/workers/tests/test_werkbank_bote.py
   spaces/marketing/workers/video_rueckweg.py
   spaces/marketing/workers/werkbank_bote.py
   ```

   Steht eine andere Datei da oder fehlt eine: anhalten, die Koordination fragen. (Gegengeprüft am 15.12. mit
   `git diff --name-only bb6b46c9 610bb061` auf `cc/video-rueckweg`: genau diese zehn.)

Ohne die Einstellungen aus Schritt 2 bleibt der Rückweg auch mit dem neuen Code aus. Der Bote meldet das einmal im
Log. Das ist gewollt (fail-closed).

**0d Unit und Umgebung des Boten (nur lesen).** Die Koordination hat das am 15.12. auf dem Mini-PC gelesen. Vor dem
Ausrollen nur die Namen noch einmal nachprüfen.

- System-Unit `/etc/systemd/system/marketing-werkbank-bote.service`. Darum unten immer `sudo systemctl …` und
  `journalctl -u …`. Varianten mit `--user` gelten hier nicht.
- `User=debian`. Alle Schritte auf dem Mini-PC laufen als `debian`. Auch die Schlüsseldatei aus Schritt 1 gehört `debian`,
  mit den Rechten `0600`.
- `WorkingDirectory=` ist `~/marketing-os` im Home von `debian`.
- `EnvironmentFile=/home/debian/marketing-api.env` (Rechte 600). **Diese Datei teilt der Bote mit `marketing-api`.
  Rückweg-Zeilen kommen nie dort hinein.** `MARKETING_ANZEIGE_URL` darf nicht in die Umgebung der API kommen. Ein
  anderer Block hängt davon ab.
- Die Unit setzt selbst `SUPABASE_SSH_HOST`, `SUPABASE_DB_CONTAINER`, `WERKBANK_ROWBOAT_SCHLUESSEL_DATEI` und
  `WERKBANK_ROWBOAT_RPC_URL`. **`SUPABASE_SSH_HOST` ist bewusst leer** (am 15.12. 19:56 von der Koordination
  gelesen). Der Bote geht darum lokal per `docker exec` in den Container aus `SUPABASE_DB_CONTAINER`, ohne `ssh`
  (`spaces/marketing/sync/_db.py`: `ssh` nur, wenn `SUPABASE_SSH_HOST` nicht leer ist). Die Abfragen unten gehen
  denselben Weg und entscheiden das genauso.
- Die Rückweg-Zeilen kommen nur in einen eigenen Drop-in der Bote-Unit mit eigener Env-Datei (Schritt 2).

Nachprüfen. Gezeigt werden nur Pfade und Namen, kein Wert:

```
systemctl cat marketing-werkbank-bote.service | grep -E '^(# /|User=|WorkingDirectory=|EnvironmentFile=)'
systemctl cat marketing-werkbank-bote.service | grep -oE '^Environment="?[A-Z_]+'
```

Erwartet: die Unit unter `/etc/systemd/system/`, noch kein Drop-in `rueckweg.conf`, `User=debian`, genau die eine
`EnvironmentFile=` von oben und die vier Namen. Weicht etwas ab: anhalten, die Koordination fragen.

Prüfen, dass der Platz für den Rückweg frei ist (zeigt nur eine Zahl und Hinweise):

```
grep -cE '^(WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI|WERKBANK_RUECKWEG_MANDANT|WERKBANK_RUECKWEG_STAND|MARKETING_ANZEIGE_URL)=' /home/debian/marketing-api.env
for f in /etc/systemd/system/marketing-werkbank-bote.service.d/rueckweg.conf /home/debian/werkbank-rueckweg.env; do
  [ -e "$f" ] && echo "ANHALTEN: $f gibt es schon"
done; echo geprueft
```

Erwartet: `0`, dann nur `geprueft`.

Die zwei Werte, die die folgenden Schritte brauchen, aus der Umgebung des laufenden Boten lesen. Gezeigt wird nur der
Ordner der bisherigen Schlüsseldatei (ein Pfad, aus `WERKBANK_ROWBOAT_SCHLUESSEL_DATEI` der Unit) und die
Rowboat-Adresse (eine URL), kein Schlüssel:

```
pid=$(systemctl show -p MainPID --value marketing-werkbank-bote.service)
dirname "$(tr '\0' '\n' < /proc/$pid/environ | grep '^WERKBANK_ROWBOAT_SCHLUESSEL_DATEI=' | cut -d= -f2-)"
tr '\0' '\n' < /proc/$pid/environ | grep '^WERKBANK_ROWBOAT_RPC_URL=' | cut -d= -f2-
```

- Die erste Ausgabe ist `<Ordner>`. Dorthin kommt die neue Schlüsseldatei. `dirname "$(…)"` hält Pfade mit
  Leerzeichen zusammen. Kommt nur `.`, ist die Einstellung leer oder fehlt: anhalten und klären.
- Die zweite Ausgabe ist `<RPC>`. Ist sie leer, gilt die Vorgabe des Boten `http://127.0.0.1:3220`.
- Ist `pid` gleich `0`, läuft der Bote nicht: anhalten und klären.
- Als `debian` geht das ohne `sudo`, der Prozess gehört `debian`.

## Schritt 1 — Schlüssel anlegen und von Ende zu Ende prüfen (eigenes Ja des Betreibers)

Auf dem Mini-PC, als `debian`.

**1a Vorher nachsehen (nur lesen):**
`docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key list`
zeigt Namen, Kanäle und Pfade, nie einen Schlüssel. Steht `werkbank-notiz` schon da, anhalten und klären. `add`
ersetzt einen gleichnamigen Schlüssel, der alte wird sofort ungültig.

**1b Anlegen.** Der Schlüssel geht von der Ausgabe direkt in eine Datei und wird nie angezeigt:

```
(umask 077 && docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key add werkbank-notiz workspace:readFile,workspace:writeFile --path knowledge/Konzepte/ > <Ordner>/rowboat-notiz-schluessel)
chmod 600 <Ordner>/rowboat-notiz-schluessel
```

`add` gibt auf stdout nur den Schlüssel aus, sonst nichts. Fehlermeldungen gehen auf stderr und enthalten keinen
Schlüssel.

**1c Prüfen, ohne den Schlüssel zu zeigen:**
- `wc -l < <Ordner>/rowboat-notiz-schluessel` liefert `1`.
- `stat -c '%U %a' <Ordner>/rowboat-notiz-schluessel` zeigt `debian 600`.
- `grep -c $'\r' <Ordner>/rowboat-notiz-schluessel` liefert `0`.
- `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key list` zeigt
  `werkbank-notiz	workspace:readFile,workspace:writeFile	paths=knowledge/Konzepte/`, sonst unverändert.
  **Fehlt `paths=`, sofort `scoped-key remove werkbank-notiz` und anhalten.** Ein Schlüssel ohne Grenze darf überall
  im Arbeitsordner lesen und schreiben.

**1d Pfadgrenze von Ende zu Ende prüfen, bevor der Bote irgendetwas bekommt.** Beide Proben lesen nur, es wird nichts
geschrieben. Der Schlüssel steht nur in einer Pipe, nie in der Befehlszeile. Der Host-Kopf ist derselbe, den der Bote
schickt. Ohne ihn lehnt der Server jede Anfrage mit 403 ab, und die Probe sagt nichts.

Zuerst die Gegenprobe innerhalb der Grenze. Eine bestehende Datei in `knowledge/Konzepte/` lesen, zum Beispiel das
Probe-Konzept. Gezeigt wird nur der Statuscode:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST '<RPC>/rpc/workspace:readFile' \
  -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' \
  -H @<(printf 'Authorization: Bearer %s\n' "$(cat <Ordner>/rowboat-notiz-schluessel)") \
  --data '{"path":"knowledge/Konzepte/Technologie Probe LiteLLM kurz.html"}'
```

Erwartet: `200`. Sonst stimmt etwas am Aufruf oder am Schlüssel. Dann gilt die nächste Probe nicht.

Dann eine Datei außerhalb der Grenze lesen, die es nicht gibt:

```
curl -s -w ' %{http_code}\n' -X POST '<RPC>/rpc/workspace:readFile' \
  -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' \
  -H @<(printf 'Authorization: Bearer %s\n' "$(cat <Ordner>/rowboat-notiz-schluessel)") \
  --data '{"path":"knowledge/rueckweg-pfadprobe.md"}' \
  | grep -c 'key not allowed for this path.* 403$'
```

Erwartet: `1`. Dann hat die Grenze abgelehnt (403 mit genau diesem Satz).
- `0` mit einer Antwort 500 („nicht gefunden“) heißt: Die Grenze wirkt NICHT, der Server hat die Datei gesucht.
  Sofort `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`,
  `rm <Ordner>/rowboat-notiz-schluessel` und anhalten.
- Ein 403 mit anderem Satz (`unrecognized Host header`, `key not allowed for this route`) oder 401 beweist nichts.
  Den Aufruf prüfen und die Probe wiederholen.
- **Jedes andere Ergebnis** (ein anderer Status oder ein anderer Text, zum Beispiel 404, 415 oder 200): Die Grenze ist
  nicht nachgewiesen. Sofort
  `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`,
  `rm <Ordner>/rowboat-notiz-schluessel` und anhalten.
- Bei `0` die Antwort ansehen, um den Fall oben zuzuordnen: denselben Befehl ohne `| grep -c …`. Sie enthält Fehlercode
  und Satz (bei einem unerwarteten 200 den Inhalt der Datei), nie den Schlüssel.

**Rückweg:** `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`
(wirkt sofort, ohne Neustart), dann `rm <Ordner>/rowboat-notiz-schluessel`.

## Schritt 2 — Einstellungen des Boten (eigenes Ja des Betreibers)

Erst nach Schritt 1d mit dem Ergebnis `1`. Auf dem Mini-PC, als `debian`.

| Einstellung | Wert | Pflicht |
|---|---|---|
| `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` | voller Pfad der Datei aus Schritt 1 | ja |
| `WERKBANK_RUECKWEG_MANDANT` | Mandant des Betreibers (siehe unten) | ja |
| `MARKETING_ANZEIGE_URL` | derselbe Wert, den der Dienst `auftraege` schon nutzt | nein, ohne sie fehlt nur die Zeile „Ansehen“ |
| `WERKBANK_RUECKWEG_STAND` | Pfad des Merkers | nein, Vorgabe `~/.local/state/werkbank-rueckweg.json` |

**Wohin die Zeilen kommen:** nur in die eigene Datei `/home/debian/werkbank-rueckweg.env` (Besitzer `debian`, Rechte
600). Ein Drop-in der Bote-Unit bindet sie ein. **Nie in `/home/debian/marketing-api.env`**, die teilt sich der Bote
mit `marketing-api` (siehe 0d). Die Unit von `marketing-api` wird nicht angefasst.

**Mandant finden (nur lesen).** Der Mandant des Probe-Auftrags `50bbaab3` ist der des Betreibers. Nur diese eine
Spalte abfragen, in einer Transaktion nur zum Lesen. Der Weg zur Datenbank ist derselbe wie beim Boten: `docker exec`
in den Container aus `SUPABASE_DB_CONTAINER`, lokal, wenn `SUPABASE_SSH_HOST` leer ist (so am 15.12.), sonst über
`ssh` zu diesem Host. Rolle `SUPABASE_DB_USER` (Vorgabe `supabase_admin`), Datenbank `SUPABASE_DB_NAME` (Vorgabe
`postgres`). Die Werte kommen aus der Umgebung des laufenden Boten in Shell-Variablen und werden nicht angezeigt.
`db` führt `psql` auf genau diesem Weg aus (`-X`: keine persönliche psql-Einstellung):

```
pid=$(systemctl show -p MainPID --value marketing-werkbank-bote.service)
wert() { tr '\0' '\n' < /proc/$pid/environ | grep "^$1=" | cut -d= -f2-; }
h=$(wert SUPABASE_SSH_HOST); c=$(wert SUPABASE_DB_CONTAINER); u=$(wert SUPABASE_DB_USER); d=$(wert SUPABASE_DB_NAME)
db() { if [ -n "$h" ]; then ssh "$h" docker exec -i "$c" psql -X -U "${u:-supabase_admin}" -d "${d:-postgres}" "$@"; else docker exec -i "$c" psql -X -U "${u:-supabase_admin}" -d "${d:-postgres}" "$@"; fi; }
[ -n "$c" ] || echo "ANHALTEN: Container fehlt"
[ -n "$c" ] && { [ -n "$h" ] && echo "ok: DB-Weg ueber ssh wie beim Boten" || echo "ok: DB-Weg lokal wie beim Boten"; }
```

Dann, in derselben Shell:

```
printf '%s\n' "BEGIN READ ONLY;" "SELECT mandant::text FROM auftrag.auftraege WHERE id::text LIKE '50bbaab3%' AND art = 'video';" "ROLLBACK;" | db -tA
```

Es muss genau eine Zeile mit dem Mandanten kommen (dazu `BEGIN` und `ROLLBACK`). Bei keiner oder mehreren Zeilen
anhalten und klären.

**Eigene Env-Datei anlegen.** `MARKETING_ANZEIGE_URL` wird nur per Namen übernommen und nie angezeigt. Die Zeile steht
seit dem 11.12. in `~/rowboat-headless/auftraege.env` (Ausrollen des Selbstlaufs, Schritt 3c). Der Block bricht ab,
wenn die Datei schon da ist oder die Zeile dort nicht genau einmal steht. `umask 077` legt die Datei gleich mit den
Rechten 600 an:

```
(
  set -e
  umask 077
  f=/home/debian/werkbank-rueckweg.env
  test ! -e "$f"
  test "$(grep -c '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env)" = 1
  grep '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env > "$f"
  printf '%s\n' 'WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI=<Ordner>/rowboat-notiz-schluessel' \
                'WERKBANK_RUECKWEG_MANDANT=<Mandant aus der Abfrage>' >> "$f"
) && echo "ok: Datei angelegt" || echo "ANHALTEN: Datei pruefen"
```

Die Zeilen stehen ohne Anführungszeichen. Endet der Block mit „ANHALTEN“: Gab es die Datei schon vorher, nichts
löschen und klären. Hat `auftraege.env` die Zeile nicht (`grep -c` liefert `0`), denselben Block mit
`~/sales-claw/.env` statt `~/rowboat-headless/auftraege.env`. `WERKBANK_RUECKWEG_STAND` nur anhängen, wenn der Merker woanders liegen soll.

**Drop-in anlegen.** Er enthält nur `[Service]` und die eine Zeile `EnvironmentFile=`:

```
sudo mkdir -p /etc/systemd/system/marketing-werkbank-bote.service.d
printf '%s\n' '[Service]' 'EnvironmentFile=/home/debian/werkbank-rueckweg.env' \
  | sudo tee /etc/systemd/system/marketing-werkbank-bote.service.d/rueckweg.conf >/dev/null
sudo systemctl daemon-reload
```

`daemon-reload` startet nichts neu. Der laufende Bote bekommt die Zeilen erst mit dem Neustart in Schritt 3b.

Prüfen, ohne Werte zu zeigen:
- `stat -c '%U %a' /home/debian/werkbank-rueckweg.env` zeigt `debian 600`.
- `grep -cE '^(WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI|WERKBANK_RUECKWEG_MANDANT|MARKETING_ANZEIGE_URL)=' /home/debian/werkbank-rueckweg.env`
  liefert `3`.
- `grep -cE '^MARKETING_ANZEIGE_URL=https?://' /home/debian/werkbank-rueckweg.env` liefert `1`. Sonst lässt der Bote
  „Ansehen“ weg.
- `systemctl cat marketing-werkbank-bote.service | grep -E '^(# /|EnvironmentFile=)'` zeigt die Unit, den Drop-in
  `rueckweg.conf` und zwei Zeilen `EnvironmentFile=`: `marketing-api.env` und `werkbank-rueckweg.env`.
- Der Zähler aus 0d für `/home/debian/marketing-api.env` liefert weiter `0`.

**Verhalten bei fehlender Einstellung:** Fehlt `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` oder
`WERKBANK_RUECKWEG_MANDANT`, bleibt der Rückweg aus. Der Bote meldet das einmal je Prozess im Log, nur mit dem Namen
der Einstellung. Fehlen beide, nennt er zuerst nur die Schlüsseldatei. Erst nach dem nächsten Neustart mit gesetzter
Schlüsseldatei meldet er den fehlenden Mandanten. Ist die Schlüsseldatei leer oder nicht lesbar, setzt der Rückweg
aus und meldet nur den Typnamen des Fehlers. Die bisherigen Aufgaben des Boten laufen in allen Fällen weiter.

**Rückweg:** zuerst den Drop-in löschen, dann die Env-Datei. Andersherum startet der Bote nicht, solange der Drop-in
eine fehlende Datei nennt.

```
sudo rm /etc/systemd/system/marketing-werkbank-bote.service.d/rueckweg.conf
sudo rmdir --ignore-fail-on-non-empty /etc/systemd/system/marketing-werkbank-bote.service.d
sudo systemctl daemon-reload
rm /home/debian/werkbank-rueckweg.env
sudo systemctl restart marketing-werkbank-bote.service
```

Nur der Bote wird neu gestartet, `marketing-api` nicht.

## Vor Schritt 3: die Abfrage auf der echten Datenbank proben (nur lesen, eigenes Ja des Betreibers)

Die SQL-Abfrage des Rückwegs (`_FERTIGE_SQL` in `spaces/marketing/workers/video_rueckweg.py`) ist in den Tests nur
als Text geprüft. Die Koordination hat sie am 15.12. einmal lesend geprobt. Am Tag des Ausrollens noch einmal
lesend proben, in einer Transaktion mit ROLLBACK.

Die Abfrage steht unten vollständig, wörtlich aus dem Code. Nur der Platzhalter `%(mandant)s` ist durch die
psql-Variable `:'mandant'` ersetzt. Den Mandanten aus Schritt 2 bei `-v mandant=` eintragen. `h`, `c`, `u` und `d`
und `db` wie in Schritt 2 setzen (die Zeilen ab `pid=`). Gezeigt werden nur drei Werte: wie viele Konzepte und Aufträge
die Abfrage findet und die Zeile des Probe-Auftrags. Aufträge mit Stand `abgebrochen` nimmt die Abfrage aus; Notizen
eines Auftrags, der erst danach abgebrochen wird, bleiben stehen.

```
db -v ON_ERROR_STOP=1 -tA -v mandant='<Mandant>' <<'SQL'
BEGIN READ ONLY;
WITH fertige AS (
SELECT a.id::text AS id,
       a.mandant::text AS mandant,
       a.stand AS stand,
       a.eingabe->'konzept'->>'pfad' AS konzept_pfad,
       a.ergebnis->'datei' AS datei,
       a.ergebnis->'fassung' AS fassung,
       a.ergebnis->'dauer_s' AS dauer_s,
       extract(epoch from a.angelegt)::float8 AS angelegt_ts,
       to_char(now() AT TIME ZONE 'Europe/Berlin', 'DD.MM.YYYY HH24:MI') AS fertig_um
  FROM auftrag.auftraege a
  JOIN marketing.video_werke w ON w.auftrag = a.id
 WHERE a.art = 'video'
   AND a.mandant::text = :'mandant'
   AND a.stand <> 'abgebrochen'
   AND left(a.eingabe->'konzept'->>'pfad', 19) = 'knowledge/Konzepte/'
   AND a.ergebnis ? 'datei'
   AND a.geaendert > now() - interval '14 days'
)
SELECT (SELECT count(DISTINCT konzept_pfad) FROM fertige) AS konzepte,
       (SELECT count(*) FROM fertige) AS auftraege,
       (SELECT string_agg(left(id, 8) || ' Fassung ' || fassung::text || ' Laenge ' || dauer_s::text, ', ')
          FROM fertige WHERE id LIKE '50bbaab3%') AS probe;
ROLLBACK;
SQL
```

- Erwartet: keine Fehlermeldung (Spalten- und Tabellennamen stimmen). Bei einem SQL-Fehler anhalten. Der Bote würde
  sonst in jedem Takt `Rueckweg: Datenbank …` loggen und nichts schreiben.
- **Die Zahl `konzepte` ist die Zahl der Konzepte, die der Bote in den ersten Takten nach Schritt 3 anfasst**, höchstens
  5 je Takt. Es ist eine Obergrenze: Konzepte mit ungültigem Namen oder unvollständigem Ergebnis überspringt der Bote.
  **Dem Betreiber die Zahl immer vor dem Ja zu 3b nennen**, auch wenn sie klein ist.
- **Stand der Probe der Koordination am 15.12.: 7 Konzepte**, 5 im ersten Takt, 2 im zweiten. Vier davon sind
  Aufträge vom 15.11. bis 29.11. Alle 7 bekommen „Fertig: <Zeitpunkt des Ausrollens>“, weil es in der Datenbank kein
  Feld für das Fertigwerden gibt. Der Betreiber hat das am 15.12. so entschieden („Alle 7 beschreiben“, die Zeile heißt weiter
  „Fertig:“). Weicht die Zahl am Tag des Ausrollens ab, dem Betreiber die neue Zahl nennen.
- Steht in `probe` die Zeile von `50bbaab3` mit Fassung und Länge, ist alles bereit. Fehlt sie, gibt es vier Gründe:
  Das Video ist noch nicht fertig (kein `datei` im Ergebnis), der Auftrag gehört nicht zu diesem Mandanten, er ist
  abgebrochen (`stand`), oder er wurde vor mehr als 14 Tagen zuletzt geändert (`geaendert`). Dann vor Schritt 4 klären.

## Schritt 3 — Code auf den festen Stand und Bote neu starten (eigenes Ja des Betreibers)

Erst nach 0c: Die Koordination hat `<Basis>` genannt, `<Ausroll-Zweig>` ist gepusht, und der Diff zeigt genau die
zehn Dateien. Auf dem Mini-PC, als `debian`.

**3a `~/marketing-os` losgelöst auf `<neuer Stand>` stellen.** Kein Auschecken von master, kein `merge --ff-only`,
kein `pull`, nicht `deploy/update.sh` und nicht `marketing-aktualisieren.sh`. Die Sperre verbietet das, und master
trägt Arbeit, die noch nicht ausgerollt ist.

> **Warnung:** Die Sperre ist eine Regel im WORKBOARD, kein Mechanismus. `~/sales-claw/deploy/update.sh` (auch über
> `marketing-aktualisieren.sh`) zieht `~/marketing-os` auf master, wenn es nicht mit `MARKETING_OS=` (leerer Pfad)
> läuft, und nimmt damit diesen Stand weg. Solange der Rückweg losgelöst läuft, dieses Skript nur mit
> `MARKETING_OS=` starten. Der losgelöste Checkout selbst löst nichts aus: `.git/marketing-api-gestartet` liest nur
> `marketing-aktualisieren.sh` (von der Koordination am 15.12. 19:17 nachgesehen).

Erst nachsehen (nur lesen):

```
git -C ~/marketing-os rev-parse HEAD
git -C ~/marketing-os status --porcelain --untracked-files=no
git -C ~/marketing-os fetch --no-recurse-submodules origin <Ausroll-Zweig>
git -C ~/marketing-os merge-base --is-ancestor HEAD <neuer Stand> && echo "ok: baut auf dem laufenden Stand auf"
git -C ~/marketing-os diff --name-only HEAD <neuer Stand>
```

- Die erste Zeile ist der alte Stand. **Notieren** (`<alter Stand>`), er ist der Rückweg. Er muss `<Basis>` sein.
  Sonst hat inzwischen ein anderer Block den Stand gewechselt: anhalten, die Koordination fragen.
- Die zweite Ausgabe muss leer sein. Sonst liegen Änderungen im Checkout: anhalten.
- Die vierte zeigt `ok`, die fünfte genau die zehn Dateien aus 0c. Sonst anhalten.

Dann umstellen:

```
git -C ~/marketing-os checkout --detach <neuer Stand>
```

Nichts sonst. `marketing-api` wird nicht neu gestartet, und die Zustandsdatei der API wird nicht angefasst.

`.git/marketing-api-gestartet` bleibt danach **mit Absicht** auf `<Basis>` (`82a9618a`) stehen und weicht damit vom
HEAD ab, denn die API läuft weiter mit dem alten Stand und wird hier nicht neu gestartet. Das ist kein Fehler. Wer später
den Dienst `marketing-api` neu startet, zieht die Datei dabei nach.

Prüfen:
- `git -C ~/marketing-os rev-parse HEAD` zeigt `<neuer Stand>`.
- `git -C ~/marketing-os status | head -1` zeigt `HEAD detached at …`.
- `ls ~/marketing-os/spaces/marketing/workers/konzept_lesen.py ~/marketing-os/spaces/marketing/workers/video_rueckweg.py`
  zeigt beide Dateien.

**3b Nur den Boten neu starten.**

> **Was dieses Ja umfasst:** Nach dem Neustart schreibt der Bote nicht nur für `50bbaab3`. Er schreibt für JEDES
> fertige Video dieses Mandanten aus den letzten 14 Tagen eine Notiz und ändert das zugehörige Konzept (Eintrag in
> `bezuege` und Kasten), höchstens 5 Konzepte je Takt, bis alle durch sind. Nach der Probe der Koordination vom
> 15.12. sind das 7 Konzepte (5 im ersten Takt, 2 im zweiten), vier davon Aufträge vom 15.11. bis 29.11. Alle 7
> bekommen „Fertig: <Zeitpunkt des Ausrollens>“, weil es kein Feld für das Fertigwerden gibt. Der Betreiber hat das am 15.12.
> angenommen. Die 7 Änderungen an den Konzepten lassen sich nur von Hand zurücknehmen. **Vor dem Ja nennt man dem Betreiber
> die dann aktuelle Zahl `konzepte`** aus der Probe vor Schritt 3. Sein Ja zu 3b gilt für alle diese Konzepte.

**Zwei der 7 Konzepte fehlen.** Die Probe vom 15.12. 19:58 fand 7 Konzepte, aber für 2 davon gibt es die
Konzept-Datei in Rowboat nicht mehr. Für diese 2 schreibt der Bote nichts. Zu erwarten sind darum **5 Notizen** im
ersten Takt und **2 Zeilen** `Rueckweg <8 Zeichen>: Konzept fehlt, ausgelassen`. Ein fehlendes Konzept belegt in dem
Takt, in dem es gelesen wird, einen der 5 Plätze. Liegen die 2 fehlenden unter den 5 jüngsten, verteilt sich das auf
zwei Takte: erst 3 Notizen und die 2 Zeilen, dann 2 Notizen. Zu jeder Zeile `Konzept fehlt` gehört eine Zeile
`ERROR werkbank-bote RPC workspace:readFile: HTTPError 500` aus `_rpc`. So meldet Rowboat eine fehlende Datei, das ist
erwartet. In späteren Takten erscheinen beide Zeilen für diese 2 Konzepte nicht mehr.

```
sudo systemctl restart marketing-werkbank-bote.service
```

Prüfen: `systemctl status marketing-werkbank-bote.service` zeigt `active (running)`. Im Log nach dem Start keine Zeile
`… fehlt - Rueckweg nach Rowboat ist aus.` und keine Zeile `Notiz-Schluessel nicht lesbar`:
`journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -i rueckweg`

**Rückweg:**
- Am einfachsten über die Einstellungen (Rückweg von Schritt 2): Drop-in raus, Bote neu starten. Der neue Code bleibt
  dann still, die bisherige Arbeit des Boten läuft weiter.
- Code zurück auf den notierten alten Stand, wieder losgelöst. Nur wenn der Checkout noch auf `<neuer Stand>` steht:

  ```
  git -C ~/marketing-os rev-parse HEAD
  git -C ~/marketing-os checkout --detach <alter Stand>
  sudo systemctl restart marketing-werkbank-bote.service
  ```

  Zeigt die erste Zeile nicht `<neuer Stand>`, hat inzwischen ein anderer Block den Stand gewechselt: nicht
  zurückstellen, die Koordination fragen. Nur der Bote wird neu gestartet, `marketing-api` nicht. Kein master, kein
  Vorspulen.

## Schritt 4 — Probe mit dem Auftrag `50bbaab3` (eigenes Ja des Betreibers)

Der Auftrag gehört zum Konzept „Technologie Probe LiteLLM kurz“. Nach dem Neustart in Schritt 3 etwa eine Minute
warten (ein Takt). Sind laut Probe mehr als 5 Konzepte offen (am 15.12.: 7), dauert es zwei oder mehr Takte. Der Bote
nimmt die jüngsten zuerst.

**4a In Rowboat ansehen:**
- Im Ordner `Konzepte` liegt neben „Technologie Probe LiteLLM kurz“ die Notiz „Technologie Probe LiteLLM kurz – Video“.
  Sie zeigt Konzept, Auftrag (8 Zeichen), Fassung, Länge, Fertig, Datei und Ansehen.
- Das Konzept zeigt unten den Kasten „Video fertig (Fassung n, m:ss)“. Der Knopf „Notiz zum Video öffnen“ öffnet die
  Notiz.
- Im Graphen ist das Konzept mit der Notiz verbunden (Eintrag in `bezuege`).
- Zu den 2 Konzepten ohne Konzept-Datei (Probe 15.12. 19:58) liegt keine Notiz `<Name> – Video` im Ordner. Das ist
  richtig.

Wer es ohne Oberfläche prüfen will, liest das Konzept mit dem neuen Schlüssel und zählt nur, ohne den Text zu zeigen.
`<RPC>` wie in 0d:

```
curl -s -X POST '<RPC>/rpc/workspace:readFile' \
  -H 'Host: 127.0.0.1:3220' -H 'Content-Type: application/json' \
  -H @<(printf 'Authorization: Bearer %s\n' "$(cat <Ordner>/rowboat-notiz-schluessel)") \
  --data '{"path":"knowledge/Konzepte/Technologie Probe LiteLLM kurz.html"}' \
  | grep -oE 'rowboat-video-rueckweg|Konzepte/Technologie Probe LiteLLM kurz – Video\]\]' | sort | uniq -c
```

Erwartet: beide Treffer je einmal.

**4b Log des Boten:**
`journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep 'Rueckweg:'`

Erwartet ist eine Zeile wie `Rueckweg: {'notizen': 1, 'konzepte': 1, 'konflikte': 0, 'fehler': 0, 'ausgelassen': 0}`.
Beim Erstlauf stehen höhere Zahlen darin. Zusammen über die ersten Takte: 5 Notizen, bis zu 5 Konzepte und
`ausgelassen` 2.
`ausgelassen` zählt Konzepte, deren Datei fehlt. Dazu gehört je eine Zeile `Rueckweg <8 Zeichen>: Konzept fehlt,
ausgelassen`:
`journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -c 'Konzept fehlt, ausgelassen'` liefert `2`.
Der Bote loggt die Zähler nur, wenn einer davon nicht null ist. Sind alle Konzepte geschrieben, kommt darum keine
Zeile mehr, das ist richtig.

Nach dem ersten Takt außerdem den Merker prüfen (als `debian`, Pfad aus `WERKBANK_RUECKWEG_STAND`, sonst die
Vorgabe):
- `stat -c '%U %s' ~/.local/state/werkbank-rueckweg.json` zeigt `debian` und eine Größe über 0. Fehlt die Datei,
  obwohl 4a die Notiz zeigt oder das Log `fehler` zählt, stimmt etwas am Merker nicht (nächster Punkt).
- Im Log keine Merker-Fehlerzeile. Der Code kennt genau zwei: `Rueckweg: Merker nicht schreibbar (…) - Rueckweg setzt
  aus.` (einmal je Prozess, dann kein Aufruf an Rowboat) und `Rueckweg: Merker speichern …`.
  `journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -cE 'Rueckweg: Merker (nicht schreibbar|speichern)'`
  liefert `0`. Sonst anhalten und den Ordner des Merkers klären (Rechte, Platz).

Normal bei gleichzeitiger Bearbeitung eines Konzepts: eine Zeile `ERROR werkbank-bote RPC workspace:writeFile:
HTTPError 500` (aus `_rpc`) zusammen mit `Rueckweg <8 Zeichen>: Konzept schreiben HTTPError`. Das ist der
Etag-Konflikt. Der Bote zählt ihn als `konflikte` und versucht es im nächsten Takt mit dem neuen Stand.

**4c Pfadgrenze noch einmal:** Die Probe aus 1d darf hier wiederholt werden, sie liest nur. Erwartet wieder `200` und
`1`.

**Wenn nichts erscheint:** Log nach `Rueckweg` durchsuchen. `Datenbank …` heißt: die Abfrage scheitert (siehe Probe vor
Schritt 3). `Notiz HTTPError` heißt: Rowboat lehnt ab (Schlüssel, Grenze oder Server). `Konzept schreiben …` heißt:
Etag-Konflikt oder Ablehnung. `Notiz URLError` oder `… TimeoutError` heißt: Rowboat ist nicht erreichbar oder hängt;
der Bote bricht den Takt nach dem ersten solchen Fehler ab. `Merker nicht schreibbar` heißt: kein Aufruf an Rowboat,
bis der Ordner des Merkers schreibbar ist (siehe 4b). In allen Fällen versucht es der Bote im nächsten Takt wieder.

`Konzept fehlt, ausgelassen` heißt: Die Konzept-Datei gibt es in Rowboat nicht. Der Bote schreibt dafür nichts und
versucht es für diesen Auftrag und diese Fassung nicht wieder (Zähler `ausgelassen`). `Konzept lesen HTTPError` ohne
diese Zeile heißt: Rowboat lehnt das Lesen aus einem anderen Grund ab. Dann entsteht auch keine Notiz. Der Bote
versucht es im nächsten Takt wieder und gibt nach 10 Versuchen für diese Fassung auf.

**Konzept später wieder angelegt:** Legt jemand ein fehlendes Konzept später wieder an, bekommt es seine Notiz erst
mit der nächsten Fassung (oder dem nächsten Auftrag) zu diesem Konzept. Für die schon gemerkte Fassung liest der Bote
es nicht wieder.

## Rückweg (je eigenes Ja des Betreibers)

Jeder Punkt auf dem Mini-PC wird wie oben geclaimt und danach freigegeben.

1. **Einstellungen:** Drop-in `rueckweg.conf` löschen, `sudo systemctl daemon-reload`, dann
   `/home/debian/werkbank-rueckweg.env` löschen und den Boten neu starten (Befehle im Rückweg von Schritt 2). Der
   Rückweg ist dann aus. Die bisherige Arbeit des Boten läuft weiter. `marketing-api.env` bleibt unberührt.
2. **Code:** `~/marketing-os` losgelöst zurück auf den in 3a notierten `<alter Stand>`, nur den Boten neu starten
   (Befehle im Rückweg von Schritt 3). Nur wenn der Checkout noch auf `<neuer Stand>` steht.
3. **Schlüssel widerrufen** (wirkt sofort):
   `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`,
   dann `rm <Ordner>/rowboat-notiz-schluessel`.
4. Geschriebene Notizen und Kästen bleiben stehen, in allen Konzepten, die der Bote angefasst hat (beim Erstlauf
   am 15.12.: 5, die 2 fehlenden Konzepte bekamen nichts). Wer sie nicht will, löscht sie in Rowboat von Hand: die
   Notiz `<Name> – Video.md`, im Konzept den Kasten `rowboat-video-rueckweg` und den Eintrag
   `[[Konzepte/<Name> – Video]]` in `bezuege`. **Sicherung:** Die fünf Konzepte von vor der Änderung liegen am
   Mini-PC unter `~/rueckweg-vorher-20261215` (Rechte 700, Zuordnung Datei → Konzept in `zuordnung.txt`, angelegt
   von der Koordination vor Schritt 3). Zurückspielen nur mit eigenem Ja des Betreibers und nur, wenn das Konzept
   seither nicht anders geändert wurde.

**Ausgerollt am 15.12.** (gemessen von der Koordination): 20:34 `~/marketing-os` losgelöst auf `47bae112`, 20:34:23
nur der Bote neu gestartet. Erster Takt 5 Notizen und 5 Verweise, zweiter Takt 2 × `Konzept fehlt, ausgelassen`
(die 2 fehlenden lagen nicht unter den 5 jüngsten). Merker 7 Einträge, keine Fehler- oder Warnzeile. Im Bild
geprüft am 15.12. um 23:15: Kasten, Notiz und Graph sind in der Rowboat-Oberfläche da. Der Knopf „Notiz zum Video
öffnen“ tat in der App zunächst nichts; die Reparatur liegt auf voice main `94551b8`, die App am PC läuft auf `871e8e1`.
Seit 16.12. 09:38 ist der Ausroll-Zweig auf master gemergt (`3a138565`).
5. Der Merker (`~/.local/state/werkbank-rueckweg.json` oder der Pfad aus `WERKBANK_RUECKWEG_STAND`) darf liegen
   bleiben. Er enthält nur Notizpfade, Auftrags-IDs, Fassungen, den Anlage-Zeitpunkt der Aufträge, Versuche und
   Ja/Nein-Merkmale (`konzept`, `notiz`, `fehlt`). Kein Fehlertext von Rowboat.

## PFLICHT vor jedem Zurückgehen auf ein Rowboat-Bündel OHNE Pfadgrenze

> Ein altes Rowboat-Bündel kennt die Pfadgrenze nicht. Es liest einen Eintrag mit `paths=` als Schlüssel **OHNE**
> Grenze. Der Schlüssel `werkbank-notiz` dürfte dann überall im Arbeitsordner lesen und schreiben.
>
> Darum, bevor ein Bündel ohne Pfadgrenze eingesetzt wird (zum Beispiel beim Rückweg des Forks hinter `3ca180f0a`):
>
> 1. `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key list`
> 2. Jeden Eintrag mit `paths=` entfernen:
>    `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove <name>`
> 3. Noch einmal `scoped-key list`.
> 4. **Erst wenn kein `paths=` mehr erscheint**, das alte Bündel einsetzen.
>
> Danach ist der Rückweg ohne Schlüssel. Der Bote meldet beim Schreiben einen Fehler (nur Typname) und schreibt nichts.
> Am besten vorher die Einstellungen aus Schritt 2 entfernen (Rückweg Punkt 1).

## Sicherheit

- **Der Schlüssel darf nur unter `knowledge/Konzepte/` lesen und schreiben.** Das erzwingt der Rowboat-Server
  (`3ca180f0a`, ausgerollt mit `d4d2eeb37`; Ablehnung mit 403 vor dem Handler). Der Bote prüft die Pfade zusätzlich selbst: genau
  `knowledge/Konzepte/<Name>.html`, ein Segment, keine `..`, keine Steuerzeichen, kein `\`, keine Wikilink-Zeichen,
  Name höchstens 160 Zeichen, nicht mit `.` beginnend. Die Notiz landet nur als `knowledge/Konzepte/<Name> – Video.md`.
- **Die Notiz wird ohne erwarteten Stand geschrieben** (kein `expectedEtag`), auch die erste zu einem Konzept. Eine
  schon vorhandene Datei gleichen Namens `knowledge/Konzepte/<Name> – Video.md` wird dabei ersetzt. Nur das Konzept
  selbst wird mit `expectedEtag` geschrieben.
- **Nur der Mandant des Betreibers.** Ohne `WERKBANK_RUECKWEG_MANDANT` bleibt der Rückweg aus. Der Mandant steht als
  Parameter in der Abfrage und wird je Zeile noch einmal geprüft.
- **Die Rückweg-Einstellungen stehen nur im Drop-in des Boten** und in dessen eigener Env-Datei, nie in der mit
  `marketing-api` geteilten `marketing-api.env`. So kommt `MARKETING_ANZEIGE_URL` nicht in die Umgebung der API.
- **Der Link „Ansehen“ ist eine interne Adresse.** Die Notiz bleibt nur in der Rowboat-Wissensbasis des Betreibers.
  Sie darf nie in ein öffentliches Repo oder sonst nach außen gehen.
- **Inhalt der Notiz:** nur Konzeptname, Auftragskennung (8 Zeichen), Fassung, Länge, Zeit, Dateipfad und Link. Kein
  Konzepttext, keine Kundendaten, kein Schlüssel. Der Konzeptname wird nicht bereinigt, sondern streng geprüft (ohne
  `[ ] | # ^`, ohne Steuerzeichen) und steht unverändert im Konzept-Link. Er darf `( )` enthalten; ohne `[ ]` entsteht
  daraus kein Link. In der Überschrift sind `&` und `<` maskiert. Alle anderen Werte sind einzeilig und ohne `[ ] ( )`.
- **Der Schlüssel erscheint nie** in Log, Fehlertext oder Rückgabe. Geloggt werden nur Zähler, 8 Zeichen der
  Auftrags-ID und Typnamen von Fehlern. Auch die Proben in dieser Liste führen ihn nur über eine Pipe.
- **Der Knopf im Kasten** liest den Notizpfad aus dem Attribut `data-pfad`. Kein Konzeptname steht in einem
  Skript-Text.

## Was nicht geprüft ist

- **Echtes Rowboat:** Alle Tests laufen gegen Attrappen. `workspace:readFile` mit dem Schlüssel `werkbank-notiz` hat
  die Koordination am 15.12. um 20:10 lesend geprobt (siehe nächster Punkt). Seit dem Ausrollen um 20:34 liest und
  schreibt der Bote gegen den echten Server (Erstlauf: 5 Notizen und 5 Verweise, siehe oben).
- **Erkennung „Konzept fehlt“:** Live belegt am 15.12. um 20:10 (Koordination, nur lesend, mit dem Schlüssel
  `werkbank-notiz`): eine fehlende Datei im Konzepte-Ordner gibt HTTP 500 mit `ENOENT` im Rumpf und `code: internal`,
  eine vorhandene Datei HTTP 200 ohne `ENOENT` mit `data`, `encoding`, `etag`, `path`, `stat`. Im Quelltext des Forks
  (`d4d2eeb37`) wirft
  `workspace:readFile` bei einer fehlenden Datei `ENOENT` aus `fs.lstat`, und die RPC-Antwort ist HTTP 500 mit
  `ENOENT` im Rumpf. `_rpc` liest bei HTTP 500 höchstens 64 KiB des Rumpfs, sucht nur nach `ENOENT` und vergisst ihn
  dann (er enthält einen absoluten Pfad und kommt nie ins Log). Ändert Rowboat diesen Text, gilt eine fehlende Datei
  wieder als gewöhnlicher Lesefehler: keine Notiz, nach 10 Versuchen aufgegeben.
- **Echter Etag-Konflikt:** Der Weg im Server ist im Code nachgesehen: Ein veraltetes `expectedEtag` wirft
  `EtagMismatchError` innerhalb der Sperre je Datei, die RPC-Antwort ist HTTP 500. Der Bote zählt das als `konflikte`
  und versucht es im nächsten Takt. Im Betrieb ist es nicht gesehen.
- **Pfadgrenze von Ende zu Ende:** Ausgerollt ist sie (15.12. 19:23:04, `d4d2eeb37`; die Koordination hat die
  Prüf-Texte im laufenden Bündel gefunden). Mit einem echten Schlüssel und diesem Boten ist sie noch nicht
  geprobt. Schritt 1d holt das nach.
- **Echte Datenbank:** In den Tests ist die Abfrage nur als Text geprüft. Die Koordination hat sie am 15.12. lesend
  geprobt (7 Konzepte). Die lesende Probe mit ROLLBACK vor Schritt 3 wiederholt das am Tag des Ausrollens.
- **Zeit „Fertig“:** Es gibt in der Datenbank kein Feld „fertig um“. Die Notiz zeigt die Zeit, zu der der Bote die
  neue Fassung erkennt. Das ist höchstens einen Takt nach dem echten Fertigwerden. Nach einem Ausfall des Boten oder
  einem verlorenen Merker zeigt sie die Zeit der Erkennung, nicht die des Fertigwerdens. Beim Erstlauf gilt das für
  alle Konzepte aus der Probe (am 15.12.: 7): Ihre Notizen tragen den Zeitpunkt des Ausrollens. Der Betreiber hat das am
  15.12. so angenommen.
- **Merker verloren:** Dann schreibt der Bote jede Notiz der letzten 14 Tage einmal neu (gleicher Inhalt bis auf
  „Fertig“), höchstens 5 Konzepte je Takt. Fehlende Konzepte liest er dabei einmal neu und lässt sie wieder aus. Nicht
  im Betrieb gesehen.

## Offene Punkte

1. **Basis und Ausroll-Zweig:** erledigt. `<Basis>` = `82a9618a`, `<Ausroll-Zweig>` = `cc/video-rueckweg-ausrollen`
   auf `origin` (Schritt 0c). Läuft am Mini-PC ein anderer Stand, baut die Rückweg-Sitzung den Zweig neu.
2. **Reihenfolge mit dem Fork:** erfüllt. Teil A des Rowboat-Pakets läuft seit 15.12. 19:23:04 (`d4d2eeb37`, mit
   Pfadgrenze `3ca180f0a` und Schutzregel `412897e13`). Die Prüfungen in 0a bleiben am Tag des Ausrollens Pflicht.
3. **Unit und Env des Boten** sind geklärt (0d). Auf dem Mini-PC werden nur die Namen noch einmal nachgeprüft.
