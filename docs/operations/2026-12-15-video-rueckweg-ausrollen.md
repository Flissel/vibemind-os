# Rückweg des fertigen Videos nach Rowboat — Liste fürs Ausrollen

Stand: 2026-12-15. Gebaut ist nur der Zweig `cc/video-rueckweg` in vibemind-os. Nichts ist zusammengeführt, nichts
gepusht, nichts neu gestartet, kein Schlüssel angelegt, keine echte Datenbank und kein echtes Rowboat angefasst.

Spec: `docs/superpowers/specs/2026-12-15-video-rueckweg-design.md` (Abschnitte „Ausrollen“, „Auflagen der
Koordination“, „Verweis im Konzept“).
Plan: `docs/superpowers/plans/2026-12-15-video-rueckweg.md`.

**Regel für jeden Schritt unten:** Jeder Schritt braucht ein eigenes Ja von Felix. Ein Ja gilt nur für diesen einen
Schritt, nicht für den nächsten. Schritte, die nur lesen, sind als solche markiert. Auch sie laufen erst nach einem
Ja, weil sie die VM, die Datenbank oder Rowboat berühren.

## Was der Rückweg tut

Felix übergibt in Rowboat ein Videokonzept an die Werkbank. Ist das Video fertig, schreibt der Werkbank-Bote auf der
VM spätestens einen Takt (60 s) später zwei Dinge nach Rowboat:

1. **Eine Notiz neben dem Konzept:** `knowledge/Konzepte/<Name> – Video.md` (Gedankenstrich, je ein Leerzeichen
   davor und danach). Bei einer neuen Fassung wird die Notiz ersetzt.
2. **Einen Verweis im Konzept** `knowledge/Konzepte/<Name>.html`:
   - im Datenblock (`<script id="rowboat-konzept" …>`) einen Eintrag `[[Konzepte/<Name> – Video]]` in `bezuege`,
     falls er fehlt. Sonst bleibt der Block Zeichen für Zeichen gleich.
   - am Ende der Seite einen kleinen Kasten mit `id="rowboat-video-rueckweg"`: „Video fertig (Fassung n, m:ss)“ und
     ein Knopf „Notiz zum Video öffnen“. Bei neuer Fassung wird nur dieser Kasten ersetzt.

Das Konzept wird mit `expectedEtag` geschrieben. Hat jemand die Seite inzwischen geändert, scheitert das Schreiben,
und der Bote versucht es im nächsten Takt mit dem neuen Stand. Ist der Datenblock kaputt oder fehlt `</body>`, bleibt
das Konzept unberührt, und nur die Notiz entsteht. Nach 10 gescheiterten Versuchen in Folge gibt der Bote den Verweis
für diese Fassung auf.

Der Bote liest die Datenbank nur (ein SELECT). Er spricht Rowboat nur über `workspace:readFile` und
`workspace:writeFile` an, mit einem eigenen, engen Schlüssel. Ein kleiner Merker auf der VM hält fest, welche Fassung
schon geschrieben ist. So schreibt der Bote nur bei einer Änderung.

### Der Code

Zweig `cc/video-rueckweg` in vibemind-os, Code und Tests in `55b35019..7b0f36d7` (sechs Commits) und der
Nachbesserung `9bb1c8ed`:

| Datei | Was |
|---|---|
| `spaces/marketing/workers/konzept_lesen.py` | neu, byte-gleiche Kopie des Konzept-Prüfers aus Rowboat |
| `spaces/marketing/workers/video_rueckweg.py` | neu, Notiz, Verweis, Merker, ein Durchgang je Takt |
| `spaces/marketing/workers/werkbank_bote.py` | geändert, `rueckweg()` mit eigenem Schlüssel, `takt()` ruft ihn nach dem bisherigen Durchgang |
| `spaces/marketing/workers/tests/test_konzept_lesen_kopie.py` | neu |
| `spaces/marketing/workers/tests/test_video_rueckweg.py` | neu |
| `spaces/marketing/workers/tests/test_video_rueckweg_durchgang.py` | neu |
| `spaces/marketing/workers/tests/test_werkbank_bote.py` | erweitert |

Ein Fehler im Rückweg hält die bisherige Arbeit des Boten nie an. `takt()` fängt ihn ab und schreibt nur den Typnamen
ins Log.

## Schritt 0 — Voraussetzungen (nur lesen)

**0a Pfadgrenze im Rowboat-Server (Pflicht).** Der Rowboat-Server muss enge Schlüssel auf einen Ordner begrenzen
können. Das ist im Rowboat-Fork auf dem Zweig `cc/haengender-lauf` gebaut, Commit `3ca180f0a` (eine andere Sitzung,
noch nicht ausgerollt; heutiger Zweig-Kopf `d4d2eeb37` mit weiteren Tests dazu). **Ohne diese Grenze wird KEIN
Schlüssel angelegt.** Das Ausrollen des Forks ist nicht Teil dieser Liste. Es braucht sein eigenes Ja.

Prüfen, ob die Grenze im Bündel steht UND der laufende Prozess dieses Bündel geladen hat (nur lesen, eigenes Ja von
Felix):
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
- Die Prüfung von Ende zu Ende folgt in Schritt 1d, direkt nach dem Anlegen und vor jeder Einstellung am Boten.

**0b Schutzregel im Konzept-Skill (sollte vorher oder zugleich kommen).** Gleicher Fork-Zweig, Commit `412897e13`.
Die Regel sagt den Rowboat-Agenten, dass sie den Kasten `rowboat-video-rueckweg` und den Eintrag „– Video“ in
`bezuege` beim Ändern eines Konzepts stehen lassen. Ohne sie kann ein Agent beides entfernen. Dann kommt es erst mit
der nächsten Fassung zurück. Die Notiz selbst bleibt davon unberührt. Die Regel kommt mit dem nächsten Rowboat-Bau aus
dem Fork. Sie hindert den Rückweg nicht, er funktioniert auch ohne sie.

**0c Code auf master.** Der Zweig `cc/video-rueckweg` muss nach vibemind-os `master` zusammengeführt und gepusht sein.
Ob und wann, entscheidet die Koordination. Das ist nicht Teil dieser Liste. Gut zu wissen: Ein normales Sales-Update
(`deploy/update.sh`) spult `~/marketing-os` danach von selbst auf den neuen master-Stand vor. Der laufende Bote merkt
davon nichts, erst bei seinem nächsten Neustart läuft der neue Code. Auch dann bleibt der Rückweg aus, solange die
Einstellungen aus Schritt 2 fehlen (er meldet das einmal im Log). Das ist gewollt (fail-closed).

**0d Wo der Bote läuft und woher er seine Umgebung hat (nur lesen). Offener Punkt:** Die Unit
`marketing-werkbank-bote.service` und ihre Env-Datei liegen nicht im Repo. Ich habe sie nicht gefunden (gesucht in
`spaces/marketing`, `deploy`, `docs`). Darum auf der VM nachsehen. Gezeigt werden nur Namen, Pfade und die Adresse,
nie ein anderer Wert.

Erst die Art der Unit klären: `systemctl cat marketing-werkbank-bote.service` (System-Unit) oder
`systemctl --user cat marketing-werkbank-bote.service` (Unit des Benutzers). Unten steht `systemctl` für die Variante,
die antwortet. Bei einer Unit des Benutzers also überall `systemctl --user` und `journalctl --user -u …`.

```
systemctl cat marketing-werkbank-bote.service | grep -E '^(User|EnvironmentFile|WorkingDirectory|ExecStart)='
systemctl cat marketing-werkbank-bote.service | grep -oE '^Environment="?[A-Z_]+'
```

- **Benutzer des Boten:** die Zeile `User=`. Fehlt sie bei einer Unit des Benutzers, ist es der angemeldete Benutzer.
  Schritt 1 läuft als dieser Benutzer.
- **Ort für die neuen Zeilen (`<Env-Datei>`):** Hat die Unit eine `EnvironmentFile=`, kommen die Zeilen dort hinein.
  Sonst einen Drop-in anlegen (`systemctl edit marketing-werkbank-bote.service`, eigenes Ja in Schritt 2) mit einer
  eigenen `EnvironmentFile=` für die Rückweg-Zeilen. Das macht den Rückweg leicht.

Die zwei Werte, die die folgenden Schritte brauchen, aus der Umgebung des laufenden Boten lesen. Das deckt
`Environment=` und `EnvironmentFile=` zugleich ab. Gezeigt wird nur der Ordner der bisherigen Schlüsseldatei (ein Pfad)
und die Rowboat-Adresse (eine URL), kein Schlüssel:

```
pid=$(systemctl show -p MainPID --value marketing-werkbank-bote.service)
dirname "$(sudo cat /proc/$pid/environ | tr '\0' '\n' | grep '^WERKBANK_ROWBOAT_SCHLUESSEL_DATEI=' | cut -d= -f2-)"
sudo cat /proc/$pid/environ | tr '\0' '\n' | grep '^WERKBANK_ROWBOAT_RPC_URL=' | cut -d= -f2-
```

- Die erste Ausgabe ist `<Ordner>`. Dorthin kommt die neue Schlüsseldatei. `dirname "$(…)"` hält Pfade mit
  Leerzeichen zusammen. Kommt nur `.`, ist die Einstellung leer oder fehlt: anhalten und klären.
- Die zweite Ausgabe ist `<RPC>`. Ist sie leer, gilt die Vorgabe des Boten `http://127.0.0.1:3220`.
- `sudo` ist nur nötig, wenn man nicht selbst der Benutzer des Boten ist.

## Schritt 1 — Schlüssel anlegen und von Ende zu Ende prüfen (eigenes Ja von Felix)

Auf der VM, als der Benutzer des Boten (aus 0d).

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
- `stat -c '%U %a' <Ordner>/rowboat-notiz-schluessel` zeigt den Benutzer des Boten und `600`.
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

## Schritt 2 — Einstellungen des Boten (eigenes Ja von Felix)

Erst nach Schritt 1d mit dem Ergebnis `1`.

| Einstellung | Wert | Pflicht |
|---|---|---|
| `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` | voller Pfad der Datei aus Schritt 1 | ja |
| `WERKBANK_RUECKWEG_MANDANT` | Mandant des Betreibers (siehe unten) | ja |
| `MARKETING_ANZEIGE_URL` | derselbe Wert, den der Dienst `auftraege` schon nutzt | nein, ohne sie fehlt nur die Zeile „Ansehen“ |
| `WERKBANK_RUECKWEG_STAND` | Pfad des Merkers | nein, Vorgabe `~/.local/state/werkbank-rueckweg.json` |

**Mandant finden (nur lesen).** Der Mandant des Probe-Auftrags `50bbaab3` ist der des Betreibers. Nur diese eine
Spalte abfragen, in einer Transaktion nur zum Lesen. Container, Rolle und Datenbank wie beim Boten
(`SUPABASE_DB_CONTAINER`, `SUPABASE_DB_USER` mit Vorgabe `supabase_admin`, `SUPABASE_DB_NAME` mit Vorgabe
`postgres`):

```
printf '%s\n' "BEGIN READ ONLY;" "SELECT mandant::text FROM auftrag.auftraege WHERE id::text LIKE '50bbaab3%' AND art = 'video';" "ROLLBACK;" | docker exec -i <DB-Container> psql -U <Rolle> -d <Datenbank> -tA
```

Es muss genau eine Zeile mit dem Mandanten kommen (dazu `BEGIN` und `ROLLBACK`). Bei keiner oder mehreren Zeilen
anhalten und klären.

**`MARKETING_ANZEIGE_URL` nur per Namen übernehmen, nie anzeigen.** Die Zeile steht seit dem 11.12. in
`~/rowboat-headless/auftraege.env` (Ausrollen des Selbstlaufs, Schritt 3c). Erst zählen, dann anhängen. `sudo tee -a`
geht auch, wenn die Env-Datei root gehört, und zeigt den Wert nicht:

```
grep -c '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env      # muss 1 sein
grep '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env | sudo tee -a <Env-Datei> >/dev/null
```

Nur falls der erste Befehl doch `0` liefert: derselbe Weg mit `~/sales-claw/.env`. Der Wert muss mit `http://` oder
`https://` beginnen, sonst lässt der Bote „Ansehen“ weg.

Die übrigen Zeilen in `<Env-Datei>` (ohne Anführungszeichen):

```
WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI=<Ordner>/rowboat-notiz-schluessel
WERKBANK_RUECKWEG_MANDANT=<Mandant aus der Abfrage>
```

`WERKBANK_RUECKWEG_STAND` nur setzen, wenn der Merker woanders liegen soll.

Prüfen, ohne Werte zu zeigen:
`grep -cE '^(WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI|WERKBANK_RUECKWEG_MANDANT|MARKETING_ANZEIGE_URL)=' <Env-Datei>`
liefert `3`, oder `2`, wenn die freiwillige `MARKETING_ANZEIGE_URL` nicht gesetzt ist.

**Verhalten bei fehlender Einstellung:** Fehlt `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` oder
`WERKBANK_RUECKWEG_MANDANT`, bleibt der Rückweg aus. Der Bote meldet das einmal je Prozess im Log, nur mit dem Namen
der Einstellung. Fehlen beide, nennt er zuerst nur die Schlüsseldatei. Erst nach dem nächsten Neustart mit gesetzter
Schlüsseldatei meldet er den fehlenden Mandanten. Ist die Schlüsseldatei leer oder nicht lesbar, setzt der Rückweg
aus und meldet nur den Typnamen des Fehlers. Die bisherigen Aufgaben des Boten laufen in allen Fällen weiter.

**Rückweg:** die Zeilen wieder entfernen (oder den Drop-in löschen) und `systemctl daemon-reload`. Wirkt erst mit dem
Neustart in Schritt 3.

## Vor Schritt 3: die Abfrage auf der echten Datenbank proben (nur lesen, eigenes Ja von Felix)

Die SQL-Abfrage des Rückwegs (`_FERTIGE_SQL` in `spaces/marketing/workers/video_rueckweg.py`) ist nur als Text
getestet, nie gegen die echte Datenbank. Darum vorher einmal lesend proben, in einer Transaktion mit ROLLBACK.

Die Abfrage steht unten vollständig, wörtlich aus dem Code. Nur der Platzhalter `%(mandant)s` ist durch die
psql-Variable `:'mandant'` ersetzt. Den Mandanten aus Schritt 2 bei `-v mandant=` eintragen. Gezeigt werden nur drei
Werte: wie viele Konzepte und Aufträge die Abfrage findet und die Zeile des Probe-Auftrags. Aufträge mit Stand
`abgebrochen` nimmt die Abfrage aus; Notizen eines Auftrags, der erst danach abgebrochen wird, bleiben stehen.

```
docker exec -i <DB-Container> psql -U <Rolle> -d <Datenbank> -v ON_ERROR_STOP=1 -tA -v mandant='<Mandant>' <<'SQL'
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
  **Felix die Zahl immer vor dem Ja zu 3b nennen**, auch wenn sie klein ist.
- Steht in `probe` die Zeile von `50bbaab3` mit Fassung und Länge, ist alles bereit. Fehlt sie, gibt es vier Gründe:
  Das Video ist noch nicht fertig (kein `datei` im Ergebnis), der Auftrag gehört nicht zu diesem Mandanten, er ist
  abgebrochen (`stand`), oder er wurde vor mehr als 14 Tagen zuletzt geändert (`geaendert`). Dann vor Schritt 4 klären.

## Schritt 3 — Code nachziehen und Bote neu starten (eigenes Ja von Felix)

**3a `~/marketing-os` nachziehen.** Erst nachsehen, was mitkommt (nur lesen):

```
git -C ~/marketing-os rev-parse HEAD
git -C ~/marketing-os fetch --no-recurse-submodules origin master
git -C ~/marketing-os log --oneline HEAD..origin/master -- spaces/marketing
```

Den alten Stand (erste Zeile) notieren. Steht in der Liste fremde Arbeit, die noch nicht ausgerollt sein soll, das
Felix vor dem Ja nennen. Dann vorspulen: `git -C ~/marketing-os merge --ff-only origin/master`.

Hinweis: `bash ~/sales-claw/deploy/marketing-aktualisieren.sh` macht dasselbe Vorspulen, startet aber auch
`marketing-api` neu, wenn sich unter `spaces/marketing` etwas geändert hat. Für diesen Schritt reicht das Vorspulen
von Hand.

Prüfen: Beide neuen Dateien liegen da.
`ls ~/marketing-os/spaces/marketing/workers/konzept_lesen.py ~/marketing-os/spaces/marketing/workers/video_rueckweg.py`

**3b Bote neu starten.**

> **Was dieses Ja umfasst:** Nach dem Neustart schreibt der Bote nicht nur für `50bbaab3`. Er schreibt für JEDES
> fertige Video dieses Mandanten aus den letzten 14 Tagen eine Notiz und ändert das zugehörige Konzept (Eintrag in
> `bezuege` und Kasten), höchstens 5 Konzepte je Takt, bis alle durch sind. Wie viele es sind, zeigt die Zahl
> `konzepte` aus der Probe vor Schritt 3. Felix' Ja zu 3b gilt für alle diese Konzepte. Die Änderungen an den
> Konzepten lassen sich nur von Hand zurücknehmen.

- System-Unit: `sudo systemctl restart marketing-werkbank-bote.service`
- Unit des Benutzers: `systemctl --user restart marketing-werkbank-bote.service`

Prüfen: `systemctl status marketing-werkbank-bote.service` (bzw. mit `--user`) zeigt `active (running)`. Im Log nach
dem Start keine Zeile `… fehlt - Rueckweg nach Rowboat ist aus.` und keine Zeile `Notiz-Schluessel nicht lesbar`:
- System-Unit: `journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -i rueckweg`
- Unit des Benutzers: `journalctl --user -u marketing-werkbank-bote.service --since '5 min ago' | grep -i rueckweg`

**Rückweg:** der Weg über die Einstellungen (Rückweg Punkt 1 ganz unten): Zeilen raus, neu starten. Der neue Code
bleibt dann still, die bisherige Arbeit des Boten läuft weiter. `~/marketing-os` NICHT zurücksetzen. Der Checkout wird
auch von `marketing-api` und von Sales-`update.sh` benutzt. Ein Zurücksetzen dort ist zerstörerisch für fremde Stände
und braucht ein eigenes Ja mit eigener Planung. Darum steht hier kein Befehl dafür.

## Schritt 4 — Probe mit dem Auftrag `50bbaab3` (eigenes Ja von Felix)

Der Auftrag gehört zum Konzept „Technologie Probe LiteLLM kurz“. Nach dem Neustart in Schritt 3 etwa eine Minute
warten (ein Takt). Sind laut Probe mehr als 5 Konzepte offen, kann es einige Takte dauern. Der Bote nimmt die jüngsten
zuerst.

**4a In Rowboat ansehen:**
- Im Ordner `Konzepte` liegt neben „Technologie Probe LiteLLM kurz“ die Notiz „Technologie Probe LiteLLM kurz – Video“.
  Sie zeigt Konzept, Auftrag (8 Zeichen), Fassung, Länge, Fertig, Datei und Ansehen.
- Das Konzept zeigt unten den Kasten „Video fertig (Fassung n, m:ss)“. Der Knopf „Notiz zum Video öffnen“ öffnet die
  Notiz.
- Im Graphen ist das Konzept mit der Notiz verbunden (Eintrag in `bezuege`).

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
- System-Unit: `journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep 'Rueckweg:'`
- Unit des Benutzers: `journalctl --user -u marketing-werkbank-bote.service --since '5 min ago' | grep 'Rueckweg:'`

Erwartet ist eine Zeile wie `Rueckweg: {'notizen': 1, 'konzepte': 1, 'konflikte': 0, 'fehler': 0}` (bei mehreren
offenen Konzepten höhere Zahlen). Der Bote loggt die Zähler nur, wenn einer davon nicht null ist. Sind alle Konzepte
geschrieben, kommt darum keine Zeile mehr, das ist richtig.

Nach dem ersten Takt außerdem den Merker prüfen (als Benutzer des Boten, Pfad aus `WERKBANK_RUECKWEG_STAND`, sonst die
Vorgabe):
- `stat -c '%U %s' ~/.local/state/werkbank-rueckweg.json` zeigt den Benutzer des Boten und eine Größe über 0. Fehlt
  die Datei, obwohl 4a die Notiz zeigt oder das Log `fehler` zählt, stimmt etwas am Merker nicht (nächster Punkt).
- Im Log keine Merker-Fehlerzeile. Der Code kennt genau zwei: `Rueckweg: Merker nicht schreibbar (…) - Rueckweg setzt
  aus.` (einmal je Prozess, dann kein Aufruf an Rowboat) und `Rueckweg: Merker speichern …`.
  `journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -cE 'Rueckweg: Merker (nicht schreibbar|speichern)'`
  (bzw. mit `--user`) liefert `0`. Sonst anhalten und den Ordner des Merkers klären (Rechte, Platz).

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

## Rückweg (je eigenes Ja von Felix)

1. Die Rückweg-Zeilen aus `<Env-Datei>` entfernen (oder den Drop-in löschen), `systemctl daemon-reload`, Bote neu
   starten. Der Rückweg ist dann aus. Die bisherige Arbeit des Boten läuft weiter.
2. Schlüssel widerrufen (wirkt sofort):
   `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`,
   dann `rm <Ordner>/rowboat-notiz-schluessel`.
3. Geschriebene Notizen und Kästen bleiben stehen, in allen Konzepten, die der Bote angefasst hat. Wer sie nicht will,
   löscht sie in Rowboat von Hand: die Notiz `<Name> – Video.md`, im Konzept den Kasten `rowboat-video-rueckweg` und
   den Eintrag `[[Konzepte/<Name> – Video]]` in `bezuege`.
4. Der Merker (`~/.local/state/werkbank-rueckweg.json` oder der Pfad aus `WERKBANK_RUECKWEG_STAND`) darf liegen
   bleiben. Er enthält nur Notizpfade, Auftrags-IDs, Fassungen und den Anlage-Zeitpunkt der Aufträge.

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
  (`3ca180f0a`, Ablehnung mit 403 vor dem Handler). Der Bote prüft die Pfade zusätzlich selbst: genau
  `knowledge/Konzepte/<Name>.html`, ein Segment, keine `..`, keine Steuerzeichen, kein `\`, keine Wikilink-Zeichen,
  Name höchstens 160 Zeichen, nicht mit `.` beginnend. Die Notiz landet nur als `knowledge/Konzepte/<Name> – Video.md`.
- **Nur der Mandant des Betreibers.** Ohne `WERKBANK_RUECKWEG_MANDANT` bleibt der Rückweg aus. Der Mandant steht als
  Parameter in der Abfrage und wird je Zeile noch einmal geprüft.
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

- **Echtes Rowboat:** Alle Tests laufen gegen Attrappen. Weder `workspace:readFile` noch `workspace:writeFile` lief
  gegen einen echten Server.
- **Echter Etag-Konflikt:** Der Weg im Server ist im Code nachgesehen: Ein veraltetes `expectedEtag` wirft
  `EtagMismatchError` innerhalb der Sperre je Datei, die RPC-Antwort ist HTTP 500. Der Bote zählt das als `konflikte`
  und versucht es im nächsten Takt. Im Betrieb ist es nicht gesehen.
- **Pfadgrenze von Ende zu Ende:** nur in den Tests des Forks geprüft, nicht mit diesem Boten. Schritt 1d holt das nach.
- **Echte Datenbank:** Die Abfrage ist nur als Text getestet. Darum die lesende Probe mit ROLLBACK vor Schritt 3.
- **Zeit „Fertig“:** Es gibt in der Datenbank kein Feld „fertig um“. Die Notiz zeigt die Zeit, zu der der Bote die
  neue Fassung erkennt. Das ist höchstens einen Takt nach dem echten Fertigwerden. Nach einem Ausfall des Boten oder
  einem verlorenen Merker zeigt sie die Zeit der Erkennung, nicht die des Fertigwerdens. Beim ersten Start gilt das
  für alle Konzepte aus der Probe: Ihre Notizen tragen die Zeit des ersten Durchgangs.
- **Merker verloren:** Dann schreibt der Bote jede Notiz der letzten 14 Tage einmal neu (gleicher Inhalt bis auf
  „Fertig“), höchstens 5 Konzepte je Takt. Nicht im Betrieb gesehen.

## Offene Punkte

1. **Unit und Env-Datei des Boten** sind nicht im Repo. Ort, Benutzer und Art (System- oder Benutzer-Unit) werden in
   Schritt 0d auf der VM nachgesehen.
2. **Reihenfolge mit dem Fork:** Pfadgrenze (`3ca180f0a`) und Schutzregel (`412897e13`) liegen auf demselben
   Fork-Zweig wie andere, noch nicht ausgerollte Arbeit (`cc/haengender-lauf`). Wann der Fork ausgerollt wird,
   entscheidet die Sitzung am Rowboat-Fork mit Felix.
3. **Zusammenführen nach master** entscheidet die Koordination (Schritt 0c).
