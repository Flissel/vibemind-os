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

Zweig `cc/video-rueckweg` in vibemind-os, Code und Tests in `55b35019..7b0f36d7` (sechs Commits):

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

## Schritt 0 — Voraussetzungen (nur prüfen)

**0a Pfadgrenze im Rowboat-Server (Pflicht).** Der Rowboat-Server muss enge Schlüssel auf einen Ordner begrenzen
können. Das ist im Rowboat-Fork auf dem Zweig `cc/haengender-lauf` gebaut, Commit `3ca180f0a` (eine andere Sitzung,
noch nicht ausgerollt; heutiger Zweig-Kopf `d4d2eeb37` mit weiteren Tests dazu). **Ohne diese Grenze wird KEIN
Schlüssel angelegt.** Das Ausrollen des Forks ist nicht Teil dieser Liste. Es braucht sein eigenes Ja.

Prüfen, ob der laufende Server die Grenze kennt (nur lesen, eigenes Ja von Felix):
- `docker exec rowboat-headless-rowboat-server-1 grep -cF '[scoped-key] fatal:' rowboat-server.cjs` liefert
  mindestens `1`. Bei `0` anhalten: Ein altes Bündel kennt den Unterbefehl `scoped-key` nicht und startete stattdessen
  einen zweiten Rowboat-Server im laufenden Container.
- `docker exec rowboat-headless-rowboat-server-1 grep -cF 'limits the file channels' rowboat-server.cjs` liefert
  mindestens `1`. Der Satz steht nur in der Hilfe des neuen Bündels zu `--path`. Bei `0` anhalten: Die Pfadgrenze ist
  noch nicht ausgerollt.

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

## Schritt 1 — Schlüssel anlegen (eigenes Ja von Felix)

Auf der VM, als der Benutzer, unter dem der Bote läuft (siehe 2a).

**1a Vorher nachsehen (nur lesen):**
`docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key list`
zeigt Namen, Kanäle und Pfade, nie einen Schlüssel. Steht `werkbank-notiz` schon da, anhalten und klären. `add`
ersetzt einen gleichnamigen Schlüssel, der alte wird sofort ungültig.

**1b Anlegen.** Der Schlüssel geht von der Ausgabe direkt in eine Datei und wird nie angezeigt. Die Datei kommt in
denselben Ordner wie die bisherige Schlüsseldatei des Boten (der Ordner steht in `WERKBANK_ROWBOAT_SCHLUESSEL_DATEI`).
`<Ordner>` unten ist dieser Ordner:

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

**Rückweg:** `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`
(wirkt sofort, ohne Neustart), dann `rm <Ordner>/rowboat-notiz-schluessel`.

## Schritt 2 — Einstellungen des Boten (eigenes Ja von Felix)

**2a Wo der Bote seine Umgebung herbekommt (nur lesen). Offener Punkt:** Die Unit
`marketing-werkbank-bote.service` und ihre Env-Datei liegen nicht im Repo. Ich habe sie nicht gefunden (gesucht in
`spaces/marketing`, `deploy`, `docs`). Darum zuerst auf der VM nachsehen, ohne Werte zu zeigen:

```
systemctl cat marketing-werkbank-bote.service | grep -E '^(User|EnvironmentFile|WorkingDirectory|ExecStart)='
systemctl cat marketing-werkbank-bote.service | grep -oE '^Environment="?[A-Z_]+'
```

Ist es eine Unit des Benutzers, dasselbe mit `systemctl --user`. Daraus folgen der Benutzer des Boten (für Schritt 1)
und der Ort für die neuen Zeilen:
- Hat die Unit eine `EnvironmentFile=`, kommen die Zeilen dort hinein.
- Sonst einen Drop-in anlegen (`systemctl edit marketing-werkbank-bote.service`) mit einer eigenen
  `EnvironmentFile=` für die Rückweg-Zeilen. Das macht den Rückweg leicht.

`<Env-Datei>` unten ist dieser Ort.

**2b Die vier Einstellungen:**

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

**`MARKETING_ANZEIGE_URL` nur per Namen übernehmen, nie anzeigen.** Der Wert steht in `~/rowboat-headless/auftraege.env`
(eingetragen beim Ausrollen des Selbstlaufs, Schritt 3c). Erst zählen, dann übernehmen:

```
grep -c '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env      # muss 1 sein
grep '^MARKETING_ANZEIGE_URL=' ~/rowboat-headless/auftraege.env >> <Env-Datei>
```

Liefert der erste Befehl `0`, denselben Weg mit `~/sales-claw/.env` gehen. Der Wert muss mit `http://` oder
`https://` beginnen, sonst lässt der Bote „Ansehen“ weg.

Die übrigen Zeilen in `<Env-Datei>` (ohne Anführungszeichen):

```
WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI=<Ordner>/rowboat-notiz-schluessel
WERKBANK_RUECKWEG_MANDANT=<Mandant aus der Abfrage>
```

`WERKBANK_RUECKWEG_STAND` nur setzen, wenn der Merker woanders liegen soll.

Prüfen, ohne Werte zu zeigen:
`grep -cE '^(WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI|WERKBANK_RUECKWEG_MANDANT|MARKETING_ANZEIGE_URL)=' <Env-Datei>`
liefert `3`.

**Verhalten bei fehlender Einstellung:** Fehlt `WERKBANK_ROWBOAT_NOTIZ_SCHLUESSEL_DATEI` oder
`WERKBANK_RUECKWEG_MANDANT`, bleibt der Rückweg aus. Der Bote meldet das einmal je Prozess im Log, nur mit dem Namen
der Einstellung. Fehlen beide, nennt er zuerst nur die Schlüsseldatei. Erst nach dem nächsten Neustart mit gesetzter
Schlüsseldatei meldet er den fehlenden Mandanten. Ist die Schlüsseldatei leer oder nicht lesbar, setzt der Rückweg
aus und meldet nur den Typnamen des Fehlers. Die bisherigen Aufgaben des Boten laufen in allen Fällen weiter.

**Rückweg:** die Zeilen wieder entfernen (oder den Drop-in löschen) und `systemctl daemon-reload`. Wirkt erst mit dem
Neustart in Schritt 3.

## Vor Schritt 3: die Abfrage auf der echten Datenbank proben (nur lesen, eigenes Ja von Felix)

Die SQL-Abfrage des Rückwegs (`_FERTIGE_SQL` in `video_rueckweg.py`) ist nur als Text getestet, nie gegen die echte
Datenbank. Darum vorher einmal lesend proben, in einer Transaktion mit ROLLBACK:

- Den Text der Abfrage aus `~/marketing-os/spaces/marketing/workers/video_rueckweg.py` nehmen und `%(mandant)s` durch
  den Mandanten in einfachen Anführungszeichen ersetzen.
- So aufrufen, dass nur eine Zahl und die Zeile des Probe-Auftrags erscheinen:
  `BEGIN READ ONLY;`, dann `SELECT count(*) FROM (<Abfrage>) t;`, dann
  `SELECT id, fassung, dauer_s FROM (<Abfrage>) t WHERE id LIKE '50bbaab3%';`, dann `ROLLBACK;`
  (über denselben `docker exec … psql`-Weg wie oben).
- Erwartet: keine Fehlermeldung (Spalten- und Tabellennamen stimmen). Ist `50bbaab3` schon fertig, steht seine Zeile
  mit Fassung und Länge da. Fehlt sie, ist das Video noch nicht fertig, oder der Auftrag gehört nicht zu diesem
  Mandanten. Dann vor Schritt 4 klären.
- Bei einem SQL-Fehler anhalten. Der Bote würde sonst in jedem Takt `Rueckweg: Datenbank …` loggen und nichts
  schreiben.

## Schritt 3 — Code nachziehen und Bote neu starten (eigenes Ja von Felix)

**3a `~/marketing-os` nachziehen.** Erst nachsehen, was mitkommt (nur lesen):

```
git -C ~/marketing-os fetch --no-recurse-submodules origin master
git -C ~/marketing-os log --oneline HEAD..origin/master -- spaces/marketing
```

Steht dort fremde Arbeit, die noch nicht ausgerollt sein soll, das Felix vor dem Ja nennen. Dann vorspulen:
`git -C ~/marketing-os merge --ff-only origin/master`.

Hinweis: `bash ~/sales-claw/deploy/marketing-aktualisieren.sh` macht dasselbe Vorspulen, startet aber auch
`marketing-api` neu, wenn sich unter `spaces/marketing` etwas geändert hat. Für diesen Schritt reicht das Vorspulen
von Hand.

Prüfen: Beide neuen Dateien liegen da.
`ls ~/marketing-os/spaces/marketing/workers/konzept_lesen.py ~/marketing-os/spaces/marketing/workers/video_rueckweg.py`

**3b Bote neu starten:** `sudo systemctl restart marketing-werkbank-bote.service` (bei einer Unit des Benutzers
`systemctl --user restart …`).

Prüfen: `systemctl status marketing-werkbank-bote.service` zeigt `active (running)`. Im Log nach dem Start keine
Zeile `… fehlt - Rueckweg nach Rowboat ist aus.` und keine Zeile `Notiz-Schluessel nicht lesbar`:
`journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep -i rueckweg`

**Rückweg:** `git -C ~/marketing-os` auf den vorigen Stand zurück (vorher `git -C ~/marketing-os rev-parse HEAD`
notieren), Bote neu starten. Der alte Code kennt die neuen Einstellungen nicht und lässt sie liegen. Einfacher ist
meist der Rückweg ganz unten: Einstellungen raus, neu starten, der neue Code bleibt dann still.

## Schritt 4 — Probe mit dem Auftrag `50bbaab3` (eigenes Ja von Felix)

Der Auftrag gehört zum Konzept „Technologie Probe LiteLLM kurz“. Nach dem Neustart in Schritt 3 etwa eine Minute
warten (ein Takt).

**4a In Rowboat ansehen:**
- Im Ordner `Konzepte` liegt neben „Technologie Probe LiteLLM kurz“ die Notiz „Technologie Probe LiteLLM kurz – Video“.
  Sie zeigt Konzept, Auftrag (8 Zeichen), Fassung, Länge, Fertig, Datei und Ansehen.
- Das Konzept zeigt unten den Kasten „Video fertig (Fassung n, m:ss)“. Der Knopf „Notiz zum Video öffnen“ öffnet die
  Notiz.
- Im Graphen ist das Konzept mit der Notiz verbunden (Eintrag in `bezuege`).

Wer es ohne Oberfläche prüfen will, liest das Konzept mit dem neuen Schlüssel und zählt nur, ohne den Text zu zeigen.
`<RPC>` ist die Adresse wie beim Boten (`WERKBANK_ROWBOAT_RPC_URL`, Vorgabe `http://127.0.0.1:3220`):

```
curl -s -X POST '<RPC>/rpc/workspace:readFile' -H 'Content-Type: application/json' \
  -H @<(printf 'Authorization: Bearer %s\n' "$(cat <Ordner>/rowboat-notiz-schluessel)") \
  --data '{"path":"knowledge/Konzepte/Technologie Probe LiteLLM kurz.html"}' \
  | grep -oE 'rowboat-video-rueckweg|Konzepte/Technologie Probe LiteLLM kurz – Video\]\]' | sort | uniq -c
```

Erwartet: beide Treffer je einmal. Der Schlüssel steht dabei nur in einer Pipe, nie in der Befehlszeile.

**4b Log des Boten:** `journalctl -u marketing-werkbank-bote.service --since '5 min ago' | grep 'Rueckweg:'` zeigt
eine Zeile wie `Rueckweg: {'notizen': 1, 'konzepte': 1, 'konflikte': 0, 'fehler': 0}`. Der Bote loggt die Zähler nur,
wenn einer davon nicht null ist. Im nächsten Takt kommt darum keine Zeile mehr, das ist richtig.

**4c Pfadgrenze prüfen:** Ein Schreibversuch mit dem neuen Schlüssel außerhalb von `knowledge/Konzepte/` muss
abgelehnt werden. Es wird nur der Statuscode gezeigt:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST '<RPC>/rpc/workspace:writeFile' -H 'Content-Type: application/json' \
  -H @<(printf 'Authorization: Bearer %s\n' "$(cat <Ordner>/rowboat-notiz-schluessel)") \
  --data '{"path":"knowledge/rueckweg-pfadprobe.md","data":"probe","opts":{"encoding":"utf8"}}'
```

Erwartet: `403`. Kommt etwas anderes, sofort `scoped-key remove werkbank-notiz`, die Datei
`knowledge/rueckweg-pfadprobe.md` in Rowboat von Hand löschen, falls sie entstanden ist, und anhalten.

**Wenn nichts erscheint:** Log nach `Rueckweg` durchsuchen. `Datenbank …` heißt: die Abfrage scheitert (siehe Probe vor
Schritt 3). `Notiz HTTPError` heißt: Rowboat lehnt ab (Schlüssel, Grenze oder Server). `Konzept schreiben …` heißt:
Etag-Konflikt oder Ablehnung. Dann versucht es der Bote im nächsten Takt wieder.

## Rückweg (je eigenes Ja von Felix)

1. Die Rückweg-Zeilen aus `<Env-Datei>` entfernen (oder den Drop-in löschen), `systemctl daemon-reload`, Bote neu
   starten. Der Rückweg ist dann aus. Die bisherige Arbeit des Boten läuft weiter.
2. Schlüssel widerrufen (wirkt sofort):
   `docker exec rowboat-headless-rowboat-server-1 node rowboat-server.cjs scoped-key remove werkbank-notiz`,
   dann `rm <Ordner>/rowboat-notiz-schluessel`.
3. Geschriebene Notizen und Kästen bleiben stehen. Wer sie nicht will, löscht sie in Rowboat von Hand: die Notiz
   `<Name> – Video.md`, im Konzept den Kasten `rowboat-video-rueckweg` und den Eintrag `[[Konzepte/<Name> – Video]]`
   in `bezuege`.
4. Der Merker (`~/.local/state/werkbank-rueckweg.json` oder der Pfad aus `WERKBANK_RUECKWEG_STAND`) darf liegen
   bleiben. Er enthält nur Notizpfade, Auftrags-IDs und Fassungen.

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
  Konzepttext, keine Kundendaten, kein Schlüssel. Jeder Wert ist einzeilig und ohne `[ ] ( )`.
- **Der Schlüssel erscheint nie** in Log, Fehlertext oder Rückgabe. Geloggt werden nur Zähler, 8 Zeichen der
  Auftrags-ID und Typnamen von Fehlern.
- **Der Knopf im Kasten** liest den Notizpfad aus dem Attribut `data-pfad`. Kein Konzeptname steht in einem
  Skript-Text.

## Was nicht geprüft ist

- **Echtes Rowboat:** Alle Tests laufen gegen Attrappen. Weder `workspace:readFile` noch `workspace:writeFile` lief
  gegen einen echten Server.
- **Echter Etag-Konflikt:** Wie der echte Server auf ein veraltetes `expectedEtag` antwortet, ist nicht gesehen. Der
  Bote behandelt jeden Fehler beim Schreiben des Konzepts gleich (Zähler `konflikte`, nächster Takt).
- **Pfadgrenze von Ende zu Ende:** nur in den Tests des Forks geprüft, nicht mit diesem Boten. Schritt 4c holt das nach.
- **Echte Datenbank:** Die Abfrage ist nur als Text getestet. Darum die lesende Probe mit ROLLBACK vor Schritt 3.
- **Zeit „Fertig“:** Es gibt in der Datenbank kein Feld „fertig um“. Die Notiz zeigt die Zeit, zu der der Bote die
  neue Fassung erkennt. Das ist höchstens einen Takt nach dem echten Fertigwerden. Nach einem Ausfall des Boten oder
  einem verlorenen Merker zeigt sie die Zeit der Erkennung, nicht die des Fertigwerdens.
- **Merker verloren:** Dann schreibt der Bote jede Notiz der letzten 14 Tage einmal neu (gleicher Inhalt bis auf
  „Fertig“), höchstens 5 Konzepte je Takt. Nicht im Betrieb gesehen.

## Offene Punkte

1. **Unit und Env-Datei des Boten** sind nicht im Repo. Ort, Benutzer und Art (System- oder Benutzer-Unit) erst in
   Schritt 2a auf der VM nachsehen.
2. **Reihenfolge mit dem Fork:** Pfadgrenze (`3ca180f0a`) und Schutzregel (`412897e13`) liegen auf demselben
   Fork-Zweig wie andere, noch nicht ausgerollte Arbeit (`cc/haengender-lauf`). Wann der Fork ausgerollt wird,
   entscheidet die Sitzung am Rowboat-Fork mit Felix.
3. **Zusammenführen nach master** entscheidet die Koordination (Schritt 0c).
