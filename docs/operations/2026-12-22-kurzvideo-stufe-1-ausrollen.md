# Kurzvideo Stufe 1 (Reel-Konzept in Rowboat): Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. **Jeder Schritt braucht sein eigenes Ja des
Betreibers**, auch Schritt 0, der nur liest, und auch die Rücknahme. Ein Ja für einen Schritt gilt nicht für einen
anderen.

Stufe 1 bringt dem Rowboat-Agenten bei, ein Reel Abschnitt für Abschnitt nach einer Bauanleitung als Seite unter
`knowledge/Konzepte/` zu planen. Dazu gehören drei Teile aus vibemind-os:

- der Disk-Skill `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md`,
- die Muster-Bauanleitung `spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Erklaer-Reel.md`,
- das Prüfprogramm `spaces/rowboat/deploy/headless/auftraege/kurzvideo_lesen.py` (für die Probe in Schritt 4).

Es gibt in Stufe 1 keine Übergabe an die Werkbank, keinen neuen Dienst, keinen Neustart und keine Datenbank-Änderung.
Es wird kein Clip und kein Bild bestellt.

Das Repo ist öffentlich: Hier stehen keine echten Namen, Rechner, Adressen oder Schlüssel. Platzhalter:

- `<host>`: der Rechner, auf dem der Rowboat-Server läuft, der den Chat des Betreibers bedient (Schritt 0).
- `<Arbeitsordner>`: der Arbeitsordner dieses Servers auf `<host>` (darin `skills/`, `knowledge/`, `config/`).
- `<commit>`: der Stand von vibemind-os mit dieser Stufe (Zweig `cc/kurzvideo`, nach dem Zusammenführen master).
- `<python>`: ein Python ab 3.10 am PC.
- `<protokoll>`: der Befehl, der auf `<host>` das Protokoll des Servers zeigt, etwa
  `docker compose logs -t --since 15m rowboat-server` im Ordner der `compose.yml` (`-t` zeigt die Zeitstempel,
  in UTC).

Alle Befehle am PC laufen in Git Bash, in einem Checkout von vibemind-os auf `<commit>`, im Wurzelordner. Nicht in
PowerShell: Dort gibt es kein `<` zum Umlenken einer Datei, und eine Pipe zwischen zwei Programmen verändert die
Umlaute. Läuft der Server auf dem PC selbst, entfallen `ssh <host>` und `scp`; dieselben Schritte gehen dann lokal.

**Kein voller Lauf von `bauen.ps1`.** Das Skript verteilt den Skill zwar mit, baut und überträgt aber den ganzen
Server. Für diese Stufe wird nur die eine Datei kopiert (Schritt 1).

## Schritt 0: Stand lesen

Dieser Schritt liest nur und ändert nichts. Ja des Betreibers vorher.

Klären, welcher Rowboat-Server den Chat des Betreibers bedient und wo sein Arbeitsordner liegt. Daraus folgen
`<host>` und `<Arbeitsordner>`. Dann:

```
ssh <host> 'ls -d <Arbeitsordner>/skills <Arbeitsordner>/knowledge; ls <Arbeitsordner>/skills; ls -d <Arbeitsordner>/skills/kurzvideo-konzept <Arbeitsordner>/knowledge/Bauanleitungen/Erklaer-Reel.md'
```

Erwartung: `skills` und `knowledge` gibt es. Die Liste unter `skills/` zeigt die vorhandenen Skills und noch kein
`kurzvideo-konzept`. Der letzte `ls` meldet für beide Pfade, dass es sie nicht gibt. Sonst **anhalten**:

- `skills/` fehlt: Das ist nicht der Server mit Disk-Skills. `<host>` und `<Arbeitsordner>` neu klären.
- `skills/kurzvideo-konzept` gibt es schon: Jemand hat schon ausgerollt. Erst klären, welcher Stand dort liegt.
- `knowledge/Bauanleitungen/Erklaer-Reel.md` gibt es schon: Diese Notiz gehört dem Betreiber. Sie wird in Schritt 2
  nicht überschrieben; der Betreiber entscheidet, ob sie bleibt.

## Schritt 1: Skill kopieren

Ja des Betreibers vorher. Nur `SKILL.md`, sonst nichts aus dem Skill-Ordner. Ordner und Datei entstehen in EINEM
Aufruf: Der Server lädt die Skills 0,4 Sekunden nach der letzten Änderung neu und sieht so nie einen leeren
Skill-Ordner. Die Uhrzeit des Kopierens notieren, in UTC wie die Zeitstempel im Protokoll (etwa `date -u` direkt
vor dem Aufruf); Schritt 3 braucht sie.

```
ssh <host> 'mkdir -p <Arbeitsordner>/skills/kurzvideo-konzept && cat > <Arbeitsordner>/skills/kurzvideo-konzept/SKILL.md' < spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/SKILL.md
```

Andere Skills unter `skills/` bleiben unberührt. Der Server lädt die Skills von selbst neu (Schritt 3); ein Neustart
ist nicht nötig.

**Rückweg:** wie unter „Rücknahme“, nur der Skill-Ordner.

## Schritt 2: Muster-Bauanleitung ablegen

Ja des Betreibers vorher. Nur, wenn Schritt 0 keine Notiz dieses Namens gefunden hat. Die Bauanleitung ist eine
gewöhnliche Notiz; der Betreiber kann sie danach selbst ändern oder weitere Bauanleitungen daneben anlegen.

```
ssh <host> 'mkdir -p <Arbeitsordner>/knowledge/Bauanleitungen'
scp spaces/rowboat/deploy/headless/skills/kurzvideo-konzept/Bauanleitungen/Erklaer-Reel.md <host>:<Arbeitsordner>/knowledge/Bauanleitungen/
```

**Rückweg:** wie unter „Rücknahme“, nur die Notiz.

## Schritt 3: Neu geladen?

Dieser Schritt liest nur. Ja des Betreibers vorher.

```
ssh <host> '<protokoll> 2>&1 | grep -F "[disk-skills]"'
```

Maßgeblich sind nur Zeilen, deren Zeitstempel nach der in Schritt 1 notierten Uhrzeit liegt. Ein älteres
`[disk-skills] Skipping 'kurzvideo-konzept': no readable SKILL.md` aus der Zeit davor zählt nicht. So sieht eine
passende Zeile aus (Zeitstempel als Beispiel):

```
rowboat-server-1  | 2026-12-23T09:14:02.318512345Z [disk-skills] reloaded 3 skills after change
```

Erwartung: nach dem Kopieren eine Zeile mit `[disk-skills] reloaded` und keine Zeile
`[disk-skills] Skipping 'kurzvideo-konzept'`. Fehlt `reloaded` oder steht dort `Skipping`, **anhalten**: Dann kennt der
Agent den Skill nicht. Die Meldung hinter `Skipping` sagt den Grund (Ordner, `SKILL.md` nicht lesbar, Kopf fehlt).

## Schritt 4: Probe im Chat

Ein Aufruf über das Abo, nur mit Ja des Betreibers. Es entsteht eine Datei unter `knowledge/Konzepte/`; sie bleibt
liegen. Es wird nichts bestellt.

Im Chat des Betreibers:

> Mach ein Reel-Konzept zu <Thema> nach der Bauanleitung Erklär-Reel

Erwartung: Der Agent nennt in einem Satz die neue Seite `knowledge/Konzepte/<Name>.html` und die Zahl der
Clip-Stellen. Dann die Seite prüfen (liest nur; in Git Bash reicht die Pipe die Bytes unverändert weiter, `-B`
legt kein `__pycache__` im Checkout an):

```
ssh <host> 'cat "<Arbeitsordner>/knowledge/Konzepte/<Name>.html"' | <python> -B -c "import sys; sys.path.insert(0, 'spaces/rowboat/deploy/headless/auftraege'); import konzept_lesen as kl, kurzvideo_lesen as kv; o, s = kv.lesen(sys.stdin.buffer.read().decode('utf-8'), kl); print(s if s else ('kein Datenblock' if o is None else (kv.pruefen(o) or 'gueltig')))"
```

Erwartung: `gueltig`. Jede andere Ausgabe ist der Grund, warum das Konzept nicht passt (`kein Datenblock`, ein Satz
zum Block oder die Liste der Fehlersätze). Dann die Seite nicht von Hand richten, sondern den Satz an die Bau-Sitzung
geben.

Zusätzlich im Bild: Die Seite zeigt Kopf, Tabelle der Abschnitte und Fußzeile; der Knopf „Bauanleitung öffnen“ öffnet
`Bauanleitungen/Erklaer-Reel`; es gibt höchstens 2 Clip-Stellen, wie die Bauanleitung erlaubt.

## Rücknahme

Ja des Betreibers vorher. Hat der Betreiber die Notiz inzwischen geändert, gehört sie ihm: Vor dem Löschen fragen, ob
sie bleiben soll; dann entfällt der zweite `rm`. Der Befehl löscht den Skill-Ordner und die Notiz:

```
ssh <host> 'rm -r <Arbeitsordner>/skills/kurzvideo-konzept; rm <Arbeitsordner>/knowledge/Bauanleitungen/Erklaer-Reel.md'
```

Danach meldet das Protokoll wieder `[disk-skills] reloaded`, und der Agent kennt den Skill nicht mehr. Entstandene
Konzepte unter `knowledge/Konzepte/` bleiben; die App zeigt sie weiter als Seiten.

Ein späterer voller Lauf von `bauen.ps1` ab `<commit>` kopiert den Skill wieder in den Arbeitsordner, auf den das Skript
zielt. Soll die Rücknahme dauerhaft sein, muss auch der Kopierschritt in `bauen.ps1` zurück.
