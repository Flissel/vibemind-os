# Vorbild-Übernahme Stufe 1 ausrollen (PC und Zentrale)

Entwurf: `docs/superpowers/specs/2026-12-25-vorbild-uebernahme-design.md`. Plan:
`docs/superpowers/plans/2026-12-25-vorbild-uebernahme-stufe-1.md`.

Was ausgerollt wird: Ein Arbeiter am PC lädt ein vom Betreiber ausgewähltes Vorbild (nur `reel`), vermisst es mit Laura,
löscht die Kopie, lässt das Modell über eine eigene Tür die Machart beschreiben und legt
`knowledge/Bauanleitungen/Vorbild-<kurzname>-<nr>.md` ab. Den Stand zeigt `knowledge/Vorbilder/Uebernahme-Stand.md`.
Erklärvideos (Stufe 2) bleiben mit dem Satz „Erklärvideos übernimmt erst Stufe 2.“ liegen.

Nichts davon ist bisher gelaufen: Alle Tests laufen gegen unechte Gegenstellen (Lade-Programm, Laura, Tür, CLI). Der
Test mit der echten CLI (`spaces/video/tests/test_regie_uebernahme_cli_probe.py`) läuft nur mit
`VORBILD_UEBERNAHME_CLI_PROBE=1` und ist noch nie gelaufen.

## Reihenfolge

Jeder Schritt mit **Wort** braucht das Wort des Betreibers, vorher geschieht er nicht.

### 1. Lade-Programm aus Lauras Umgebung

- Genutzt wird die Kopie von `yt-dlp`, die Lauras Umgebung schon mitbringt
  (`spaces\video\laura\services\local-api\.venv\Scripts\yt-dlp.exe` im Betriebs-Checkout). Es wird nichts
  eingerichtet (Entscheidung des Betreibers am 25.12.2026). Fassung beim Ausrollen: 2026.12.12.
- Nach jeder Aktualisierung von Lauras Umgebung mit `<umgebung>\Scripts\yt-dlp.exe --help` prüfen, dass die Fassung jedes Argument kennt, das `katalog/holer.py`
  übergibt (`--ignore-config`, `--no-playlist`, `--no-cookies`, `--no-cookies-from-browser`, `--no-cache-dir`,
  `--socket-timeout`, `--dump-json`, `--skip-download`, `--no-warnings`, `--no-progress`, `--no-write-subs`,
  `--no-write-auto-subs`, `--no-write-thumbnail`, `--no-write-info-json`, `--no-write-description`, `--no-mtime`,
  `--retries`, `--max-filesize`, `-f`, `-o`). Fehlt eines, nicht einschalten, sondern den Holer anpassen. Geprüft am
  25.12.2026 mit Fassung 2026.12.12: alle da.
- Nicht geprüft: ob die gewählte Fassung für YouTube zusätzlich ein Programm braucht. Das zeigt erst der erste Lauf.
- `VORBILD_LADEPROGRAMM` (siehe Schritt 4) zeigt auf die `.exe`. Ohne die Variable scheitert der Holer mit Satz,
  und die Auswahl wartet, ohne dass ein Versuch zählt.
- Format-Wahl: Der Holer verlangt eine fertige Datei, in der Bild und Ton schon zusammen liegen (`-f
  b[height<=720][ext=mp4]/b[height<=720]`). YouTube bietet so eine Datei in der Regel nur in kleiner Bildgröße an.
  Für das Vermessen genügt das: Schnitte, Szenenlängen, Sprechtempo und die Standbilder für die Kontaktbögen
  brauchen keine große Auflösung. Ein Zusammenfügen getrennter Bild- und Tonspuren ist bewusst nicht gebaut; es
  bräuchte ein weiteres Programm und mehr Speicher. Gibt es keine solche Datei, scheitert die Auswahl mit Satz.

### 2. Budget-Zeile (Wort)

In `config/agent_budget.yaml` des äußeren Repos:

```yaml
vorbild-uebernahme: {bereich: marketing-sales, klasse: auftrag, modell: sonnet, tagesgrenze: 30, wrapper: shim}
```

### 3. Laura prüfen (ohne Start eines Dienstes)

- Python der Laura-Umgebung: `spaces/video/laura/services/local-api/.venv/Scripts/python.exe` im Betriebs-Checkout.
- Aus einem fremden, leeren Ordner prüfen, dass `<python> -c "import laura.main"` geht. Der Arbeiter startet
  `-m laura.main` mit einem Wegwerf-Ordner als Arbeitsordner; geht der Import nur im Laura-Ordner, scheitert jeder Lauf
  mit „Laura ist beim Start beendet.“
- Laura liest `.env`-Dateien vom Arbeitsordner aufwärts. Der Arbeitsordner liegt unter `<Ablage>/uebernahme/`; liegt
  dort oder bis sechs Ebenen darüber eine `.env`, startet der Arbeiter Laura nicht (Satz in der Stand-Notiz). Den Inhalt
  einer solchen Datei nicht lesen, nur ihr Dasein prüfen.
- Das Modell der Spracherkennung muss im Zwischenspeicher liegen (`HF_HUB_OFFLINE=1`); sonst scheitert die Messung,
  und das zählt als Versuch.
- Werte, die der Arbeiter an Laura weiterreicht, nur aus seiner eigenen Umgebung: `LAURA_FFMPEG`, `LAURA_FFPROBE`,
  `LAURA_FONT`, `HF_HOME`. Schlüssel und fremde Dienste setzt er ausdrücklich leer, die Datenbank ist die SQLite im
  Wegwerf-Ordner.

### 4. Tür und Arbeiter ins Startskript (Wort)

Zwei Einträge in `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1`, nach dem Muster der Werkbank:

```powershell
@{
    Name = 'marketing_vorbild_shim'
    Port = 8160
    Args = @((Join-Path $SpaceRoot 'claw\shim\marketing_shim.py'),
             '--host', '127.0.0.1', '--port', '8160', '--timeout', '900')
    Cwd  = $Root
    Env  = @{
        VIBEMIND_AGENT              = 'vorbild-uebernahme'
        VIBEMIND_BUDGET_MODUL       = (Join-Path $Root 'scripts\claude_budget.py')
        ENABLE_CLAUDEAI_MCP_SERVERS = 'false'
    }
    Was  = 'Modell-Tuer :8160 nur fuer die Vorbild-Uebernahme (Budget vorbild-uebernahme)'
},
@{
    Name = 'marketing_vorbild_arbeiter'
    Port = 8166
    Args = @('-u', '-m', 'spaces.marketing.workers.vorbild_arbeiter')
    Cwd  = $OsRoot
    Env  = @{
        VORBILD_UEBERNAHME      = 'aus'          # Schritt 6 stellt auf 'an'
        VORBILD_LADEPROGRAMM    = (Join-Path $LauraVenv 'yt-dlp.exe')
        VORBILD_LAURA_PYTHON    = (Join-Path $LauraVenv 'python.exe')
        VORBILD_UEBERNAHME_TUER = 'http://127.0.0.1:8160'
        VIDEO_SKILL_ABLAGE      = '<Ablage der Regie>'
        VORBILD_WISSEN          = '<Wissensordner am PC, Vorgabe ~\.rowboat\knowledge>'
    }
    Was  = 'Vorbild-Uebernahme: laden, vermessen, Kopie loeschen, Bauanleitung (Gesundheit :8166)'
},
```

- Die Tür bekommt **kein** `SHIM_EXTRA_MCP_CONFIG` und **kein** `CAPTAIN_ARTIFACT_ROOT`. Jede Anfrage trägt
  `marketing_ohne_werkzeuge: true`; erreichbar ist nur das Lesen der Kontaktbögen.
- Der Marketing-Wächter kennt den Arbeiter ohne eigenen Eintrag (nur Port, nie wegen Stille beendet). Neustarts zählt
  er; die Ausroll-Runde am PC darum bündeln.
- Vor dem Eintragen mit der Skill `port-hygiene` prüfen, dass 8160 und 8166 frei sind (8162, die erste Wahl, trug am
  PC schon ein anderer Dienst).

### 5. Werkzeuge: Sperre in der Tür, Probe gegen die Tür (Pflicht vor Schritt 8)

Die eigentliche Sperre steht in der Tür: Mit `marketing_ohne_werkzeuge` gibt sie der CLI eine leere, strenge
Server-Liste und setzt `ENABLE_CLAUDEAI_MCP_SERVERS=false`, auch wenn ihr Prozess `CAPTAIN_ARTIFACT_ROOT` oder
`SHIM_EXTRA_MCP_CONFIG` erbt.

**Pflicht vor dem Einschalten:** die CLI-Probe in einer Shell mit genau der Umgebung der Tür (dieselben Variablen wie
im Eintrag `marketing_vorbild_shim`, dieselbe Claude-CLI, derselbe Benutzer):

```
VORBILD_UEBERNAHME_CLI_PROBE=echt python -m pytest spaces/video/tests/test_regie_uebernahme_cli_probe.py -q
```

Sie ruft dieselbe Messung wie der Arbeiter (`cli_messung.messen` mit `vorbild_arbeiter.tuer_befehl`), setzt dabei
absichtlich `CAPTAIN_ARTIFACT_ROOT` und `SHIM_EXTRA_MCP_CONFIG` und lässt die echte CLI gegen einen Platzhalter auf
127.0.0.1 laufen, nicht gegen das Abo. `=1` misst nur mit eigenem leerem `CLAUDE_CONFIG_DIR` wie der Arbeiter; `=echt`
misst zusätzlich mit der echten Konfiguration des Benutzers (ohne eigenes `CLAUDE_CONFIG_DIR`). Grün heißt: Beim Modell
kommen in diesem Aufbau nur `Read` und der harmlose Platzhalter `DeferredToolPlaceholder` an, kein `mcp__`, kein
`ToolSearch`. Nicht grün: nicht einschalten. Die Art `echt` legt, wie jeder Lauf der CLI mit der echten
Konfiguration, einen Sitzungsordner für den Wegwerf-Ordner unter `~/.claude/projects` an.

**Nach jeder neuen Fassung der CLI** die Probe von Hand mit `echt` wiederholen. Gemessen am 25.12.2026 mit 2.1.358:
beide Arten grün, je eine Anfrage mit genau `Read` und `DeferredToolPlaceholder`.

Dazu misst der Arbeiter vor jedem Laden und vor jedem Ansehen selbst dasselbe, immer mit leerer Konfiguration und ohne
Anmeldung; `mcp list` wird nicht mehr gefragt (es endet mit der strengen Liste mit 1 und listet ohne sie die
Konfiguration des Benutzers, sagt also nichts über die Argumente der Tür). Besteht die Messung nicht, wartet die
Übernahme mit einer Meldung; ein Bestehen gilt im laufenden Prozess 6 Stunden für dieselbe CLI-Datei (Pfad, Größe,
Änderungszeit). Was das nicht belegt: Die Messung zeigt, dass die Argumente der Tür bei dieser CLI-Fassung halten,
nicht, was ein angemeldetes Konto zusätzlich mitbrächte; dafür stehen `ENABLE_CLAUDEAI_MCP_SERVERS=false` in der Tür und
die Probe mit `echt`. Gebaut wird der Befehl in der Umgebung des Arbeiters; eine Variable, die nur im Eintrag der Tür
steht, sieht die Messung nicht.

### 6. Vorbilder-Dienst an der Zentrale neu bauen

- Neu gebaut wird nur `rowboat-vorbilder` (schreibt ab jetzt `herunterladen_erlaubt: true`; neue Sätze in Antwort und
  Beschreibung von `vorbild_waehlen`) und der Skill `vorbilder`. Ablauf wie in `spaces/rowboat/deploy/headless/README.md`
  für diesen Dienst.
- Alte Auswahl-Dateien behalten `false` und werden nie geladen; sie stehen als „bleibt liegen“ in der Stand-Notiz.
  Neu auswählen heißt: im Chat zurücknehmen und neu auswählen.

### 7. Spiegel-Rückweg beobachten

Eine Probe-Auswahl im Chat treffen (Schalter noch aus) und beobachten, dass sie am PC unter
`Vorbilder/Auswahl/` ankommt. Danach mit dem Schalter an: dass `stand: uebernommen` und `Vorbilder/Uebernahme-Stand.md`
an der Zentrale ankommen und `Bauanleitungen/Vorbild-…` dort von `kurzvideo-konzept` gelistet wird. Nicht geprüft:
ob der Spiegel eine am PC geänderte Auswahl-Datei zurückträgt, wenn die Zentrale sie zur selben Zeit ändert. Der
Arbeiter setzt `uebernommen` darum bei jedem Durchgang erneut, solange sein Zustand „fertig“ sagt.

### 8. Schalter an (Wort)

`VORBILD_UEBERNAHME = 'an'` im Eintrag des Arbeiters, dann nur diesen Arbeiter neu starten. Nur der genaue Wert `an`
schaltet ein.

Stand 26.12.2026: eingeschaltet. Die Anmeldung am PC steht, die Probe mit `VORBILD_UEBERNAHME_CLI_PROBE=echt` lief im angemeldeten
Zustand durch (CLI 2.1.358). Im Startskript steht der Schalter seitdem auf `an`; Schritt 5 oben zeigt den Eintrag, wie er
beim Einrichten war.

### 9. Erster echter Lauf (Wort)

- Vorher freien Speicher messen: mindestens 6 GB, sonst wartet der Arbeiter von selbst. Bildmodell und Stimm-Modell
  nicht gleichzeitig mit Laura laufen lassen.
- Eine Auswahl im Chat. Erwartet in dieser Reihenfolge in der Stand-Notiz: „wartet“ / „läuft“ / „fertig“ mit Verweis,
  dazu eine Meldung aufs Handy „Vorbild <kurzname> Nummer <n>: fertig.“
- Danach prüfen: keine Datei `video.*` im Katalog-Eintrag, kein Ordner `.laura-*` unter `<Ablage>/uebernahme/`, kein
  laufender Laura-Prozess; in `<Ablage>/uebernahme/<kurzname>-<n>/<zeit>/` liegen Anfrage (ohne Bilder), Antwort,
  Prüfung, Bögen, Messwerte und Ergebnis.

## Grenzen im Betrieb

Höchstens 3 Ladevorgänge am Tag, 2 Versuche je Auswahl, eine Übernahme zur selben Zeit (Sperre
des Betriebssystems auf `<Ablage>/uebernahme/sperre`; die Datei bleibt liegen, nicht löschen). Modell-Anfragen: höchstens 2 je Versuch des Ansehens, 2 solche Versuche und hart 4
Anfragen je Auswahl; jede Anfrage steht im Zustand, bevor sie hinausgeht. Weist die Tür wegen der Tagesgrenze ab,
wartet die Auswahl bis zum nächsten Tag und scheitert nach 7 solchen Abweisungen. 28 Tage nach jedem Ausgang (fertig,
gescheitert, zurückgenommen; eine Auswahl, die 28 Tage nach ihrem Beginn nicht abgeschlossen ist, wird mit Satz beendet) löscht der Arbeiter
Transkript, Standbilder und Fassungen außer `messwerte.json`; Messung, `quelle.json` und Bauanleitung bleiben. Bei
einer Zurücknahme geschieht das sofort, die Fassungen gehen ganz; eine Meldung aufs Handy gibt es dafür nicht.
Zurückgenommen ist eine Auswahl erst, wenn ihre Datei in zwei Durchgängen in Folge fehlt; fehlt sie mitten im Schritt,
wartet die Übernahme, ohne etwas zu löschen. Eine unlesbare oder halbe Datei heißt „wartet“. Die Stand-Notiz zeigt
eine zurückgenommene Auswahl 7 Tage lang.

## Rückweg

1. `VORBILD_UEBERNAHME = 'aus'`, Arbeiter neu starten. Er liest dann nichts im Wissen und lädt nichts mehr; nur
   das eigene Aufräumen läuft weiter (beim Start: eigene verwaiste Laura beenden, eigene Kopien löschen; einmal am
   Tag die 28-Tage-Frist), und nur, wenn es `<Ablage>/uebernahme/zustand.json` gibt.
2. Die beiden Einträge aus dem Startskript nehmen; die Budget-Zeile kann bleiben.
3. Vorbilder-Dienst an der Zentrale auf den vorigen Stand zurückbauen; dann schreibt er wieder `false`, und der
   Arbeiter lädt nichts, selbst wenn er liefe.
4. Abgelegte Bauanleitungen und Fassungen bleiben liegen. Löschen nur auf Wort des Betreibers.
