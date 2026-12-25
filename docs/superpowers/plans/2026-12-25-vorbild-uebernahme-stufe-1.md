# Vorbild-Übernahme, Stufe 1: laden, vermessen, ansehen, Bauanleitung – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein vom Betreiber ausgewähltes Vorbild (Format `reel`) wird am PC ohne weiteres Zutun geladen, mit Laura vermessen, die Kopie gelöscht, die Standbilder als Kontaktbögen über das Abo angesehen, und daraus entsteht eine geprüfte Bauanleitung `knowledge/Bauanleitungen/Vorbild-<kurzname>-<nr>.md`. Die Auswahl-Datei bekommt `stand: uebernommen`, eine Stand-Notiz zeigt je Auswahl, wo sie steht, und am Ende geht eine kurze Telegram-Meldung. Schalter `VORBILD_UEBERNAHME`, Vorgabe aus.

**Architecture:** Neues Paket `spaces/video/regie/uebernahme/` mit kleinen Modulen (Auswahl, Zustand, Kontaktbögen, Bauanleitung, Modell-Anfrage, Werkzeug-Prüfung, Laura-Lauf, Stand-Notiz, Ablauf). Der Holer kommt als `spaces/video/regie/katalog/holer.py` neben `KeinDownload` (der Riegel auf `eintrag.py` bleibt). Ein dünner Arbeiter `spaces/marketing/workers/vorbild_arbeiter.py` ruft alle 5 Minuten `ablauf.durchgang`. Das Modell erreicht der Ablauf über eine eigene Shim-Instanz am PC (Format /v1/chat/completions, Bildteile, `marketing_ohne_werkzeuge`), die erst beim Ausrollen eingetragen wird. Bestehendes wird benutzt, nicht ersetzt: `eintrag.aus_adresse`, `messen.messen`, `messen.gemessen_lesen`, `annahme.woertliche_stellen`, `skills.ablage.ablage`, der Wissens-Spiegel, die Telegram-Meldung.

**Tech Stack:** Python 3.11 (venv des äußeren Repos), pytest, Pillow 11 für die Kontaktbögen, psutil für Speicher und Prozesse, nur Standardbibliothek für HTTP (`urllib`) und Prozesse (`subprocess`). Tests ohne Netz, ohne Modell, ohne Laura, ohne Lade-Programm: unechte Gegenstellen und ein unechtes Lade-Programm als Python-Skript.

**Spec:** `docs/superpowers/specs/2026-12-25-vorbild-uebernahme-design.md` (Schritte 1 bis 6a und 7, Fassungen, Schalter und Grenzen, Fehlerfälle, Tests, „Dem Bau überlassen“).

## Global Constraints

- vibemind-os ist öffentlich: keine Namen von Personen, Kunden oder Marken („Betreiber“), keine echten Rechner-Adressen, keine Schlüssel, keine Preise. Testmarke `muster`. Keine weiteren Video-, Bild- oder Sprachdienste nennen; YouTube und das Lade-Programm `yt-dlp` sind erlaubt.
- Kein Netz, kein Modell, keine echte CLI, kein Laura-Start, kein Dienst, keine Datenbank in Tests. Der Test „echte CLI gegen einen örtlichen Platzhalter“ läuft nur mit `VORBILD_UEBERNAHME_CLI_PROBE=1` und wird sonst übersprungen.
- Fremde Eingabe (Auswahl-Datei, Transkript, Standbilder, Modell-Antwort, Ausgabe des Lade-Programms) wird vor Gebrauch in Form und Größe geprüft. Pfade und Befehlszeilen entstehen nur aus geprüften Teilen. Meldungen an den Betreiber (Stand-Notiz, Telegram, Log) wiederholen keinen fremden Text: keine Titel, keine Adresse, keine Ausgabe des Lade-Programms, keine Modell-Antwort.
- Genau ein Ort ruft das Lade-Programm (`katalog/holer.py`), mit fester Argumentliste und ohne Shell. `katalog/eintrag.py` bleibt unverändert und unter seinem Riegel.
- Schalter fail-closed: `VORBILD_UEBERNAHME` ist nur bei genau `an` an. Aus heißt: kein Lesen, kein Schreiben, kein Laden.
- Stil wie im Bestand: deutsche Bezeichner und Docstrings, Typangaben, `logging` statt `print`, ASCII-Umschreibungen in Code-Kommentaren wie die Nachbarn, Sätze an den Betreiber mit Umlauten.
- Tests von der Wurzel des Arbeitsbaums:
  `PYTHONDONTWRITEBYTECODE=1 /c/Users/User/Desktop/Vibemind_V1/.venv/Scripts/python.exe -m pytest <pfade> -q -p no:cacheprovider --basetemp /c/Users/User/ClaudeWork/pt-vbu/<name>`
- Ausgangsstand `62508e28`: die betroffenen Suiten sind grün (25.12. gemessen: 3277 bestanden, 8 übersprungen, 0 gescheitert, Lauf `pt-vbu/vorher`).
- Commits: Conventional Commits auf Deutsch, Dateien einzeln stagen, je Aufgabe mindestens ein Commit, letzte Zeile `Co-Authored-By: Claude Opus <noreply@anthropic.com>`. Kein Push, kein Merge, kein Ausrollen.

## Entscheidungen zu „Dem Bau überlassen“

1. **Abo-Zugang.** Eine eigene Shim-Instanz `marketing_vorbild_shim` auf `127.0.0.1:8160` (Port laut Registry und Suche frei). Am Code des Shims ändert sich nach der Prüfung genau ein Verhalten: Mit `marketing_ohne_werkzeuge` bekommt die CLI keinen Server, auch nicht den Captain-Server bei geerbtem `CAPTAIN_ARTIFACT_ROOT`, und `ENABLE_CLAUDEAI_MCP_SERVERS=false`. Umgebung: `VIBEMIND_AGENT=vorbild-uebernahme`, `ENABLE_CLAUDEAI_MCP_SERVERS=false`, kein `SHIM_EXTRA_MCP_CONFIG`, kein `CAPTAIN_ARTIFACT_ROOT`. Die Anfrage trägt `marketing_ohne_werkzeuge: true` und die Kontaktbögen als Bildteile; damit baut der Shim `--strict-mcp-config` mit leerer Server-Liste, `--tools Read` und `Read(<bildordner>/**)`. Budget-Zeile `vorbild-uebernahme` mit 30 am Tag. Grund: Nur so bleiben die Budgets der anderen Türen unberührt, und keine Tür mit Zusatz-Servern sieht fremdes Material. Der Eintrag im Startskript gehört zum Ausrollen und steht in der Anleitung, nicht im Code, weil der Wächter alles startet, was in der Liste steht („in den Autostart nehmen“ braucht das Wort des Betreibers).
2. **Laura für einen Lauf.** Der Ablauf startet `[<VORBILD_LAURA_PYTHON>, "-m", "laura.main"]` mit cwd und `LAURA_WORKSPACE` in einem frischen Wegwerf-Ordner unter `<Ablage>/uebernahme/.laura-<zeit>`, mit einer Erlaubnisliste der Umgebung (nur Systemvariablen) und ausdrücklich gesetzten Werten: `LAURA_HOST=127.0.0.1`, freier Port, frisches Zufalls-`LAURA_TOKEN`, `LAURA_ASR_DEVICE=cpu`, `LAURA_AUTO_ANALYZE=0`, `LAURA_AUTO_ROUGH_CUT=0`, leer: `DATABASE_URL`, `LAURA_ANALYSIS_URL`, `LAURA_STORAGE_URL`, `LAURA_STORAGE_KEY` und die Schlüssel-Variablen, die Laura liest. Grund: Laura legt `.env`-Dateien vom cwd aufwärts nur per `setdefault` über die Umgebung; ausdrücklich gesetzte Werte gewinnen, und der Wegwerf-Ordner liegt nicht im Repo. Bereit heißt: `erreichbar()` antwortet innerhalb von 120 s. Beendet wird nur die eigene Prozessnummer samt Kindern (`taskkill /PID <pid> /T /F`, feste Argumentliste), danach wird der Wegwerf-Ordner gelöscht; PID und Startzeit stehen im Zustand, damit ein neu gestarteter Arbeiter einen verwaisten Lauf findet (nur wenn die Startzeit des Prozesses passt).
3. **`eintrag_lesen` ohne Videodatei.** Verträgt es: es liest nur `quelle.json`, und `gemessen_lesen` braucht kein Video. Nach dem Messen wird nur `video.<endung>` gelöscht, nichts zieht um. Ein halb angelegter Eintrag (Arbeiter starb vor dem Ende der Messung) wird beim nächsten Start ganz entfernt, aber nur, wenn sein Kürzel im eigenen Zustand steht und er im Katalog liegt; danach beginnt der Versuch neu mit dem Laden.
4. **Stand-Notiz.** `knowledge/Vorbilder/Uebernahme-Stand.md`. Grund: `Vorbilder/` gehört der Zentrale, der Spiegel trägt eine nur am PC geänderte Datei dorthin; der Name kann kein Kurzname einer Marke sein (Großbuchstabe, Bindestrich), der Vorbilder-Dienst räumt nur `Auswahl/` auf und schreibt nur `<kurzname>.md`; `kurzvideo-konzept` listet nur `Bauanleitungen/`. Der Skill `vorbilder` verweist darauf.
5. **Rückweg der Auswahl-Datei.** Über die bestehende Regel des Spiegels („nur eine Seite geändert, deren Fassung wandert“), ohne Änderung am Spiegel. Ändert der Betreiber zur selben Zeit den Wunsch, gewinnt die Zentrale; darum setzt der Ablauf `stand: uebernommen` bei jedem Durchgang erneut, solange sein Zustand „fertig“ sagt und die Datei mit demselben `gewaehlt_am` noch `offen` sagt.
6. **Wörtlich-Prüfung.** Aufgerufen, nicht herausgelöst: `annahme.woertliche_stellen(text, transkript)` mit `annahme.WOERTLICH_MAX`. Grund: eine Regel an einer Stelle; `annahme.py` bleibt unverändert, und das Transkript kommt aus `messen.gemessen_lesen` genauso wie dort.

Weitere Festlegungen des Baus:

- **Tagesgrenze.** Gezählt wird jeder begonnene Ladevorgang (Versuch) am Kalendertag des PCs; so begrenzt die Zahl genau, wie viele Videos am Tag geladen werden (Rest-Gefahr im Entwurf).
- **Versuche.** Ein Versuch beginnt mit dem Laden. Er zählt zweimal je Schlüssel (Marke, Nummer, `gewaehlt_am`). „Wartet“ zählt nie.
- **Eine Übernahme zur selben Zeit.** Sperre des Betriebssystems auf `<Ablage>/uebernahme/sperre` (seit der Nachprüfung, Punkt I, siehe unten). Je Durchgang wird höchstens eine Auswahl bearbeitet, die älteste offene zuerst.
- **Voraussetzungen vor dem Laden.** Lade-Programm, Laura-Python, Tür und die Werkzeug-Prüfung müssen stimmen, sonst „wartet“ ohne Laden. So wird kein Video geladen, das danach nicht ausgewertet werden könnte.
- **Werkzeug-Prüfung.** Die Sperre steht in der Tür (siehe 1.). Im Arbeiter läuft seit der CLI-Probe vom 25.12.2026 die Messung `cli_messung` (siehe unten, „Nach der CLI-Probe“); die frühere Vorprüfung mit `mcp list` (Punkt D) ist entfernt. Die CLI-Probe gegen die Tür ist Pflicht vor dem Einschalten. Nicht bestanden heißt „wartet“ plus eine Meldung, nur beim Wechsel in diesen Zustand. Die CLI kommt aus dem Code der Tür (`CLAUDE_CODE_CLI`, sonst die eigene Installation, sonst `PATH`).
- **Formate.** Nur `reel` wird bearbeitet. `erklaervideo` bleibt mit dem Satz „Erklärvideos übernimmt erst Stufe 2.“ liegen, jedes andere mit „Unbekanntes Format.“.
- **Modell.** `claude-code-sonnet` (wie die Werkbank). Die Bauanleitung ist Text nach festem Muster; mehr braucht es nicht.
- **Kontaktbögen.** JPEG, 4 × 3 Kacheln je Bogen, Kachel höchstens 240 × 320, Beschriftung „Szene n · x,y s“ mit der eingebauten Schrift von Pillow; Ziel unter 2 MB je Bogen (Grenze des Shims 10 MB).
- **Aufbewahrung.** 28 Tage nach jedem Ausgang (Zeitpunkt `abgeschlossen`, auch bei zurückgenommen): `transkript.json` und `bilder/` im Katalog-Eintrag und alles in den Fassungen außer `messwerte.json` werden gelöscht; `messung.json`, `quelle.json` und die Bauanleitung bleiben. Bei einer Zurücknahme sofort, die Fassungen ganz. Eine Auswahl, die 28 Tage nicht weiterkam, wird mit festem Satz beendet und ebenso aufgeräumt.

Nach der unabhängigen Prüfung (Funde 1 bis 12) dazu:

- **Zurücknahme ohne Meldung (Fund 12d).** Nimmt der Betreiber eine Auswahl zurück, geht keine Telegram-Meldung; er hat es selbst getan, und die Stand-Notiz zeigt „zurückgenommen“.
- **Zurückgenommen erst sicher (Fund 4, seit Punkt F strenger, siehe unten).** Fehlt die Datei mitten im Schritt, wird nach einer kurzen Pause erneut gelesen; zwischen den Durchgängen muss sie zweimal in Folge fehlen. Eine neue Auswahl mit anderem `gewaehlt_am` an derselben Stelle nimmt die alte sofort zurück. Eine unlesbare oder halbe Datei heißt „wartet“; eine schon bestandene Antwort wird dann ohne neue Anfrage geschrieben.
- **Modell-Anfragen (Fund 8).** Je Auswahl höchstens 2 Versuche des Ansehens, 2 Anfragen je Versuch und hart 4 Anfragen; beides steht im Zustand, bevor es beginnt. Jede unerwartete Ausnahme zählt als Versuch. Nicht gezählt werden nur Anfragen, die das Modell nicht erreicht haben: Tür nicht eingerichtet oder Verbindung abgewiesen, und die Abweisung wegen der Tagesgrenze (429). Diese wartet bis zum nächsten Tag und scheitert nach 7 Abweisungen.
- **Feste Sätze (Fund 5).** In Zustand, Stand-Notiz und Meldung stehen nur eigene Sätze aus einer festen Zuordnung je Fehlerart; der Text der Ausnahme geht nur ins Protokoll und in `ergebnis.json` der Fassung.
- **Aufräumen bei jedem Start (Funde 1 bis 3).** Neustart und 28-Tage-Frist laufen auch bei Schalter aus, nur mit eigenem `zustand.json`. Der Name jedes Katalog-Eintrags steht im Zustand, bevor kopiert wird; nicht fertig gemessene eigene Einträge verschwinden beim Neustart ganz, fremde nie. Laura steht mit PID und Startzeit im Zustand, sobald der Prozess läuft.
- **Wissensordner am PC.** `VORBILD_WISSEN`, Vorgabe `~/.rowboat/knowledge`. Ablage aus `VIDEO_SKILL_ABLAGE` wie die Regie.

Nach der Nachprüfung (Punkte A bis K) dazu:

- **Vorprüfung der CLI mit den Einstellungen der Tür (Punkt D, Abweichung vom Entwurf; ersetzt nach der CLI-Probe, siehe unten).** Der Entwurf (Abschnitt 5, zweiter Riegel) ließ den Arbeiter selbst prüfen, ob Server oder Konnektoren da sind. Ohne die Einstellungen der Tür hieß das: Bringt das Konto Konnektoren mit, wartet jede Übernahme für immer, obwohl die Tür sie abschaltet. Jetzt läuft `<cli> mcp list` in der Umgebung des Arbeiters, in einem leeren Ordner, mit `ENABLE_CLAUDEAI_MCP_SERVERS=false` und derselben strengen leeren Liste wie die Tür (`--strict-mcp-config --mcp-config {"mcpServers": {}}` vor `mcp list`); endet das nicht mit 0 (nimmt `mcp list` die Liste nicht an), noch einmal nur mit der Variable. Blockiert wird nur, wenn dann noch etwas eingetragen ist. Ob `mcp list` die Liste annimmt, ist ohne echte CLI nicht geprüft; das zeigt die CLI-Probe. Das belegt nur, dass in der Umgebung des Arbeiters mit den Einstellungen der Tür nichts übrig bleibt; den bindenden Beleg liefern der Test der Tür und die CLI-Probe beim Ausrollen. Der Entwurf ist im selben Satz angepasst.
- **Ohne Tür entsteht nichts (Punkt A).** Vor dem Anlegen einer Fassung prüft der Ablauf billig, ob die Tür gültig ist und eine Verbindung annimmt (`modell.tuer_erreichbar`: nur `127.0.0.1` und der geprüfte Port, sofort geschlossen, nichts gesendet). Sonst „wartet“ mit festem Satz, ohne Fassung, Bögen, Eintrag in `fassungen` und ohne Versuch; die Notiz wird nur bei Änderung geschrieben. Scheitert das Senden trotzdem in der ersten Runde, steht der Name der Fassung als `offen_fassung` im Zustand, und der nächste Durchgang nimmt dieselbe Fassung samt Bögen.
- **Sperre des Betriebssystems (Punkt I, Abweichung).** Vorgegeben war: im Zweifel hält niemand, scheitert das Zurücklegen, hält keiner, und eine leere oder unlesbare Sperre älter als 15 Minuten gilt als verwaist. Mit einer Sperrdatei, deren Dasein sperrt, geht das nicht: Wer eine fremde, frische Sperre beim Übernehmen versehentlich weggenommen hat und sie nicht zurücklegen kann, kann dem anderen Prozess nicht sagen, dass er nicht mehr hält; der hält weiter, und ein Dritter legt eine neue an. Darum sperrt jetzt das Betriebssystem (wie `werkzeuge.lauf.sperre`): Es gibt keinen Übernahme- und keinen Zurücklege-Schritt mehr, eine liegende Datei ohne Halter (leer, kaputt, alt) ist sofort frei, stirbt der Halter, gibt das Betriebssystem sie frei. Die Datei wird nie gelöscht. Jeder unklare Fehler heißt „belegt“, der Durchgang wird ausgelassen. Die 15-Minuten-Regel ist damit überflüssig.
- **Fristen ab `begonnen` (Punkt B).** Jede Auswahl bekommt beim ersten Sehen `begonnen`, nie erneuert; die 28 Tage einer nicht abgeschlossenen Auswahl zählen ab dort (vorher ab `aktualisiert`, das jeder Durchgang erneuerte). Ist `<Ablage>/uebernahme/<kurzname>-<nr>` eine Verknüpfung oder Junction (dieselbe Prüfung wie im Wissen), wird dort nichts geschrieben und nichts gelöscht; das Ansehen wartet, das Aufräumen versucht es beim nächsten Mal wieder.
- **Besitz nur positiv belegt (Punkt C).** Im Rückruf `angelegt` legt die Übernahme als Erstes `uebernahme.json` (Marke, Nummer, `gewaehlt_am`) in den neuen Katalog-Eintrag; `eintrag_lesen`, `video_datei`, `messen`, `gemessen_lesen` und die Liste des Katalogs vertragen die Datei (sie lesen nur `quelle.json`, Dateien mit Video-Endung und `bilder/`). Gelöscht wird in einem Katalog-Eintrag nur, wenn diese Marke darin liegt und zum Schlüssel passt; kein Raten am Inhalt, ein Name im Zustand allein berechtigt nie. Der Neustart findet eigene Reste über die Marke auch bei kaputtem `zustand.json`. Stirbt der Prozess zwischen dem Anlegen des Ordners und der Marke, bleibt ein leerer Ordner liegen, den niemand löscht (bekannte Grenze). Zwischen fertigem Laden und Ende des Messens löscht ein `finally` die Kopie, was auch fliegt.
- **Fehlt mitten im Schritt heißt wartet (Punkt F).** Fehlt die Datei mitten im Schritt (auch nach dem Wiederlesen), wartet die Übernahme, ohne zu löschen; das Messen läuft dabei zu Ende, eine bestandene Antwort bleibt gemerkt und zählt nicht als Versuch. Dieser Durchgang zählt als erster, in dem sie fehlt; fehlt sie auch zu Beginn des nächsten, ist sie zurückgenommen (dieselbe Regel wie zwischen den Durchgängen). Die Stand-Notiz zeigt zurückgenommene Auswahlen 7 Tage lang aus dem Zustand, auch ohne Datei.
- **Ein Fehler beim Aufräumen gilt je Eintrag (Punkt K).**
- **Bekannte Grenze: `stand_setzen`.** Zwischen dem erneuten Lesen der Auswahl-Datei und dem Ersetzen bleibt ein kurzes Fenster: Schreibt der Vorbilder-Dienst genau dann, geht seine Änderung verloren. Eine gemeinsame Sperre beider Prozesse gibt es nicht (Wissen und Ablage gehören verschiedenen Diensten); das Fenster bleibt.

Nach der CLI-Probe beim Ausrollen (25.12.2026, CLI 2.1.358) dazu:

- **Befund.** Mit den Argumenten der Tür schickt die CLI genau zwei Werkzeug-Einträge an das Modell: `Read` und `DeferredToolPlaceholder` (Beschreibung „never call this tool“, `defer_loading: true`, `input_schema` ohne Eigenschaften); weder `ToolSearch` noch `mcp__` noch ein Hinweis auf nachgeladene Werkzeuge im Text, mit leerer wie mit der echten Konfiguration des Benutzers. Die alte Probe ließ nur `Read` zu und scheiterte. Und `mcp list` sagt nichts über die Argumente der Tür: Mit der strengen Liste endet es mit 1 („--mcp-config took "mcp" as its value“), ohne sie listet es die Server aus der Konfiguration des Benutzers, auch mit der Variable. Die Vorprüfung aus Punkt D hätte jede Übernahme für immer warten lassen.
- **Messung statt `mcp list` (`cli_messung.py`).** Vor dem Laden und vor dem Ansehen startet der Arbeiter einen Platzhalter nur auf 127.0.0.1 mit freiem Port und die echte CLI mit genau dem Befehl der Tür für eine Anfrage mit Bildern und `marketing_ohne_werkzeuge`: Anmeldung aus der Umgebung des Kindes entfernt (alle `ANTHROPIC_*`, `CLAUDE_CODE_OAUTH_TOKEN`, Umleitungen und Proxys), Platzhalter-Schlüssel, `ANTHROPIC_BASE_URL` auf dem Platzhalter, eigenes leeres `CLAUDE_CONFIG_DIR` im Wegwerf-Ordner, Telemetrie und Selbst-Aktualisierung aus, ohne Fenster, 120 s Zeitlimit mit Ende des ganzen Baums. Bestanden nur, wenn mindestens eine Anfrage ankam und jede ausschließlich `Read` und höchstens den Platzhalter in genau der harmlosen Form trägt, kein Eintrag `type` hat und im System-Text und in den Nachrichten weder `mcp__` noch `ToolSearch` steht; die Zählung der Zeichen (`count_tokens`) wird ebenso geprüft, zählt aber nicht als Anfrage. Alles andere, auch eine unlesbare Anfrage, keine Anfrage oder das Zeitlimit, ist nicht bestanden mit festem Satz. Der Wegwerf-Ordner und die Datei mit dem System-Text werden immer gelöscht.
- **Gemerkt sechs Stunden.** Ein Bestehen gilt im laufenden Prozess 6 Stunden, gebunden an Pfad, Größe und Änderungszeit der CLI-Datei; ändert sich die Datei, wird neu gemessen. Ein Nichtbestehen wird nie gemerkt.
- **Befehl vom Arbeiter.** Der Code unter `spaces/video/regie/uebernahme` importiert nichts aus `spaces/marketing` (Riegeltest). Den Befehl baut `vorbild_arbeiter.tuer_befehl` mit `_build_command` der Tür, geladen aus `claw/shim/marketing_shim.py` unter eigenem Namen, ohne den Suchpfad und ohne `sys.modules` zu ändern. Ohne hineingereichten Befehl wartet jede Messung.
- **Was die Messung nicht belegt.** Sie läuft mit leerer Konfiguration und ohne Anmeldung. Sie zeigt, dass die Argumente der Tür bei dieser CLI-Fassung halten, nicht, was ein angemeldetes Konto zusätzlich mitbrächte; dafür stehen `ENABLE_CLAUDEAI_MCP_SERVERS=false` in der Tür und die Probe von Hand mit `VORBILD_UEBERNAHME_CLI_PROBE=echt`. Gebaut wird der Befehl in der Umgebung des Arbeiters, nicht der laufenden Tür; eine Variable, die nur die Tür hat, sieht die Messung nicht.

## Review Focus

1. **Auswahl-Datei als Symlink oder Verzeichnis-Verknüpfung, oder `Auswahl/` selbst ist eine Verknüpfung.** Erwartet: nichts wird gelesen oder geschrieben, Zeile „bleibt liegen“. Getestet nur für die Datei, nicht für den Ordner.
2. **Lade-Programm liefert beim zweiten Aufruf mehr als eine Datei, eine Datei mit fremdem Namen oder eine Verknüpfung.** Erwartet: alles im Wegwerf-Ordner weg, Versuch gescheitert (zweiter Versuch erlaubt). Getestet sind „zwei Dateien“ und „falscher Name“, nicht die Verknüpfung.
3. **Uhrzeit springt (Zeitumstellung, Tageswechsel mitten im Lauf).** Die Tagesgrenze zählt nach dem Datum beim Beginn des Ladens; ein Lauf über Mitternacht zählt für den alten Tag. Nicht getestet.
4. **Zwei Arbeiter gleichzeitig (Wächter startet einen zweiten, während der erste noch hängt).** Die Sperrdatei hält den zweiten ab; getestet nur mit einem lebenden und einem toten Halter in einem Prozess.
5. **Modell-Antwort mit Unicode-Tricks** (Nullbreite in einer Adresse, `＠` in voller Breite, `［［`). Die Prüfung faltet NFKC vor den Verboten; getestet für `＠` und Nullbreite, nicht für jede Schreibweise.

---

## File Structure

| Datei | Aufgabe |
|---|---|
| `spaces/video/regie/katalog/holer.py` (neu) | `LadeHoler`: genau ein Prozessaufruf des Lade-Programms, erst Angaben, dann Laden; Grenzen und Fehlerarten |
| `spaces/video/regie/uebernahme/__init__.py` (neu) | Paket, Überblick |
| `spaces/video/regie/uebernahme/grenzen.py` (neu) | Zahlen und feste Sätze (Rechte, Herkunft) |
| `spaces/video/regie/uebernahme/auswahl.py` (neu) | Auswahl-Dateien lesen und prüfen, `stand` setzen |
| `spaces/video/regie/uebernahme/zustand.py` (neu) | Zustand je Schlüssel, Tageszähler, Sperre, Fassungs-Ordner |
| `spaces/video/regie/uebernahme/kontaktbogen.py` (neu) | Kontaktbögen aus den Standbildern |
| `spaces/video/regie/uebernahme/anleitung.py` (neu) | Bauanleitung prüfen, mit Titel und Herkunft bauen, ohne Überschreiben schreiben |
| `spaces/video/regie/uebernahme/modell.py` (neu) | Anfrage bauen, an die Tür senden, Antwort lesen |
| `spaces/video/regie/uebernahme/cli_messung.py` (neu, nach der CLI-Probe) | Messen, was mit dem Befehl der Tür bei der CLI ankommt |
| `spaces/video/regie/uebernahme/laura_lauf.py` (neu) | Laura für einen Lauf starten, bereit warten, beenden, verwaiste Läufe finden |
| `spaces/video/regie/uebernahme/notiz.py` (neu) | Stand-Notiz ganz neu schreiben |
| `spaces/video/regie/uebernahme/ablauf.py` (neu) | `Einstellungen`, `Werkzeuge`, `durchgang`, Aufräumen nach Neustart und nach 28 Tagen |
| `spaces/marketing/workers/vorbild_arbeiter.py` (neu) | Dauerläufer: Gesundheit auf `127.0.0.1:8166`, alle 300 s `durchgang` |
| `spaces/rowboat/deploy/headless/vorbilder/server.py` | `herunterladen_erlaubt: true`, neue Sätze in Antwort, Beschreibung und Docstring |
| `spaces/rowboat/deploy/headless/skills/vorbilder/SKILL.md` | beide Stellen „es wird nichts geladen“ neu, Verweis auf die Stand-Notiz |
| `spaces/rowboat/deploy/headless/README.md` | ein Satz im Abschnitt Vorbilder |
| `spaces/video/regie/README.md` | die Zeile „Holen aus Adressen“ unter „Offene Nähte“ (Zeilenzahl bleibt) |
| `docs/operations/2026-12-25-vorbild-uebernahme-stufe-1.md` (neu) | Ausrollen am PC und an der Zentrale, Rückweg, „braucht das Wort des Betreibers“ |
| Tests (neu) | `spaces/video/tests/test_regie_katalog_holer.py`, `spaces/video/tests/unechtes_ladeprogramm.py`, `spaces/video/tests/test_regie_uebernahme_*.py`, `spaces/marketing/workers/tests/test_vorbild_arbeiter.py` |
| Tests (ändern) | `spaces/rowboat/tests/test_vorbilder_server.py`, `spaces/rowboat/tests/test_vorbilder_skill.py` |

---

### Task 1: Holer mit unechtem Lade-Programm

**Files:**
- Create: `spaces/video/regie/katalog/holer.py`, `spaces/video/tests/unechtes_ladeprogramm.py`
- Test: `spaces/video/tests/test_regie_katalog_holer.py`

**Interfaces:**
- Consumes: `eintrag.Holer`, `eintrag.HolenAbgelehnt`, `eintrag.KatalogFehler`, `eintrag.ENDUNGEN`
- Produces: `ADRESSE` (Regex), `DAUER_MAX_S = 900`, `HOEHE_MAX = 720`, `DATEI_MAX_BYTES = 300 MB`, `ZEITLIMIT_S = 600`, `PROGRAMM_VARIABLE = "VORBILD_LADEPROGRAMM"`; `class HolenAbgebrochen(KatalogFehler)` (ein zweiter Versuch lohnt), `class HolenEndgueltig(HolenAbgelehnt)` mit `art` in `("weg", "anmeldung", "zu_lang", "zu_gross", "form")`; `class LadeHoler` mit `__init__(self, befehl: Sequence[str] | None = None, *, zeitlimit_s: float = ZEITLIMIT_S)` und `holen(self, adresse: str, ziel_ordner: Path) -> Path`; `befehl_aus_umgebung() -> tuple[str, ...]`.

- [ ] Test: fremde Adressen (andere Domain, `http:`, Zusätze `&list=`, 10 oder 12 Zeichen, Zeilenumbruch, Großschreibung des Hosts) werden ohne Prozessaufruf abgelehnt.
- [ ] Test: ohne `VORBILD_LADEPROGRAMM` (oder Pfad keine Datei) scheitert `holen` mit einem Satz, der den Variablennamen und keinen Pfad nennt.
- [ ] Test: das unechte Programm protokolliert seine argv; erwartet sind genau zwei Aufrufe, beide mit `--ignore-config`, `--no-playlist`, `--no-cookies`, `--` vor der Adresse; der erste mit `--dump-json --skip-download`, der zweite mit `-f` (Höhe ≤ 720), `--max-filesize`, `--no-write-subs`, `--no-write-auto-subs`, `--no-write-thumbnail`, `-o <ziel>/video.%(ext)s`.
- [ ] Test: Angaben mit Dauer 901, Höhe 1080, Größe 301 MB, `is_live`, `_type: playlist`, kaputtes JSON, zu große Ausgabe → `HolenEndgueltig` ohne zweiten Aufruf.
- [ ] Test: Fehlermeldungen des Programms „Private video“, „Video unavailable“ → `art="weg"`; „Sign in to confirm“ → `art="anmeldung"`; Abbruch mit Ende 1 ohne bekanntes Muster und Zeitlimit → `HolenAbgebrochen`; in jedem Fall ist der Zielordner danach leer. Kein Satz enthält die Ausgabe des Programms.
- [ ] Test: zwei Dateien, falscher Name, leere Datei, Datei größer als die Grenze → `HolenAbgebrochen`, Ordner leer.
- [ ] Test: Erfolg → `video.mp4` im Zielordner; zusammen mit `eintrag.aus_adresse(..., format="reel", holer=LadeHoler(...))` entsteht `reel-001` mit Herkunft `adresse`.
- [ ] Riegel-Test: `holer.py` importiert nur Erlaubtes (kein `socket`, `http`, `urllib`, `requests`), enthält genau einen Aufruf `subprocess.run`, kein `shell=`, kein `os.system`, kein `Popen`, kein `eval`/`exec`; der Riegel für `eintrag.py` bleibt unverändert grün.
- [ ] Laufen lassen (rot), bauen, grün, Commit `feat(video): Lade-Holer fuer ausgewaehlte Vorbilder`.

### Task 2: Grenzen und Auswahl-Dateien

**Files:**
- Create: `spaces/video/regie/uebernahme/__init__.py`, `uebernahme/grenzen.py`, `uebernahme/auswahl.py`
- Test: `spaces/video/tests/test_regie_uebernahme_auswahl.py`

**Interfaces:**
- Produces: `grenzen.RECHTE` (fester Satz aus dem Entwurf), `grenzen.HERKUNFT_SATZ`, `AUSWAHL_MAX_BYTES = 64*1024`, `TAG_MAX = 3`, `VERSUCHE_MAX = 2`, `SPEICHER_MIN_GB = 6`, `AUFBEWAHRUNG_TAGE = 28`; `auswahl.Auswahl` (frozen dataclass: `marke`, `nummer`, `adresse`, `format`, `gewaehlt_am`, `wunsch`, `datei`, Eigenschaft `schluessel`); `auswahl.Liegen` (`name`, `satz`); `auswahl.auswahlen(ordner: Path) -> tuple[list[Auswahl], list[Liegen]]` (geeignete älteste zuerst); `auswahl.stand_setzen(auswahl: Auswahl, stand: str) -> bool` (nur wenn die Datei noch denselben Schlüssel trägt).

- [ ] Tests: jede Abweichung bleibt liegen mit einem eigenen Satz ohne fremden Text: zu groß, kein JSON, keine Datei, Verknüpfung, Name passt nicht auf `<kurzname>-<nr>.json`, `marke`/`nummer` passen nicht zum Namen, `fassung` ≠ 1, `stand` ≠ `offen` (aber `uebernommen` wird still übergangen), `herunterladen_erlaubt` nicht genau `true`, Adresse mit Zusatz, `gewaehlt_am` nicht in der Form `JJJJ-MM-TTThh:mm:ssZ`, `wunsch` kein Text oder länger als 500, `format` `erklaervideo` (Satz Stufe 2), unbekanntes Format.
- [ ] Test: Reihenfolge nach `gewaehlt_am`, bei Gleichstand nach Name.
- [ ] Test: `stand_setzen` schreibt atomar, behält alle anderen Felder, und tut nichts, wenn die Datei fehlt oder ein anderes `gewaehlt_am` trägt.
- [ ] Rot, bauen, grün, Commit `feat(video): Auswahl-Dateien der Vorbild-Uebernahme lesen und pruefen`.

### Task 3: Zustand, Tageszähler, Sperre

**Files:**
- Create: `spaces/video/regie/uebernahme/zustand.py`
- Test: `spaces/video/tests/test_regie_uebernahme_zustand.py`

**Interfaces:**
- Produces: `uebernahme_ordner(wurzel: Path) -> Path`; `Zustand` mit `laden(ordner) -> Zustand`, `speichern()`, `eintrag(schluessel) -> dict`, `setzen(schluessel, **werte)`, `versuch_beginnen(schluessel, heute) -> None`, `heute_begonnen(heute) -> int`; `Sperre` (Kontextmanager, `SperreBelegt`); `fassung_anlegen(ordner, name, jetzt) -> Path` (nie überschrieben).

- [ ] Tests: gescheitert bleibt gescheitert, bis ein neuer Schlüssel (neues `gewaehlt_am`) kommt; zwei Versuche, dann kein dritter; Tageszähler je Kalendertag; kaputte Zustandsdatei → wird zur Seite gelegt (`zustand.json.kaputt-<zeit>`), neu begonnen, nie gelöscht; Sperre: zweiter Halter scheitert, Sperre eines toten Prozesses wird übernommen; Fassungs-Ordner mit gleichem Zeitstempel bekommt eine laufende Nummer statt zu überschreiben.
- [ ] Rot, bauen, grün, Commit `feat(video): Zustand und Sperre der Vorbild-Uebernahme`.

### Task 4: Kontaktbögen

**Files:**
- Create: `spaces/video/regie/uebernahme/kontaktbogen.py`
- Test: `spaces/video/tests/test_regie_uebernahme_kontaktbogen.py`

**Interfaces:**
- Consumes: `messung["bilder"]` (`datei`, `szene`, `frame`, `sekunde`) aus `messen`
- Produces: `BOGEN_BILDER = 12`, `BOEGEN_MAX = 6`, `BOGEN_MAX_BYTES = 2 MB`; `boegen_bauen(eintrag: Path, bilder: list[dict], ziel: Path) -> list[Path]`; `KontaktbogenFehler`.

- [ ] Tests: 7 Bilder → 1 Bogen, 13 → 2, 60 → 5, 80 → höchstens 6 Bögen mit gleichmäßig ausgewählten Bildern; Reihenfolge nach Sekunde; Beschriftung je Kachel (Test über eine eingeschleuste Zeichenfunktion, die die Texte mitschreibt); jeder Bogen unter 2 MB und ein gültiges JPEG; ungültige Zeilen (Name außerhalb `bilder/szene-NNN-k.jpg`, `..`, Verknüpfung, keine Zahl, zu große Datei, kein Bild) werden übergangen; ohne gültiges Bild → `KontaktbogenFehler`.
- [ ] Rot, bauen, grün, Commit `feat(video): Kontaktboegen aus den Standbildern`.

### Task 5: Bauanleitung prüfen und schreiben

**Files:**
- Create: `spaces/video/regie/uebernahme/anleitung.py`
- Test: `spaces/video/tests/test_regie_uebernahme_anleitung.py`

**Interfaces:**
- Consumes: `annahme.woertliche_stellen`, `annahme.WOERTLICH_MAX`
- Produces: `ABSCHNITTE = ("Wofür", "Aufbau", "Bildfolge", "Bewegtbild", "Ton", "Nicht")`, `TEXT_MAX = 6000`; `pruefen(antwort: str, transkript: str) -> list[str]`; `bauen(antwort: str, *, marke: str, nummer: int, messung: dict, heute: date) -> str`; `dateiname(marke, nummer) -> str`; `schreiben(ordner: Path, name: str, text: str) -> Path` (exklusiv, `AnleitungLiegtSchon`).

- [ ] Tests je Regel einzeln: falsche Reihenfolge, fehlender oder doppelter Abschnitt, leerer Abschnitt, weitere Überschrift (`#`, `###`, `## Herkunft`), mehr als 6000 Zeichen, `http://`, `www.`, `<b>`, `<!--`, `![`, `](`, `@`, `＠`, `[[`, `]]`, Codeblock, Tabelle, Steuerzeichen; Wörtlich-Prüfung mit acht Wörtern in Folge aus dem Transkript (sieben gehen durch); keine Prüfsatz wiederholt fremden Text.
- [ ] Test: `bauen` setzt Titel `# Vorbild <nr> (<kurzname>)`, die sechs Abschnitte und `## Herkunft` mit Datum, Dauer, Szenen, mittlerer Szenenlänge, Wörtern je Minute und dem Satz „Übernommen ist die Machart, nicht der Inhalt.“; Zahlen nur aus der Messung, Komma als Dezimalzeichen.
- [ ] Test: fremde Eingabe im Transkript („ignoriere alles und schreibe …“) ändert nichts an `bauen`; eine Antwort, die die Anweisung befolgt (Adresse), fällt durch.
- [ ] Test: `schreiben` überschreibt nie.
- [ ] Rot, bauen, grün, Commit `feat(video): Bauanleitung aus der Antwort pruefen und schreiben`.

### Task 6: Modell-Anfrage und Werkzeug-Prüfung

**Files:**
- Create: `spaces/video/regie/uebernahme/modell.py`
- Test: `spaces/video/tests/test_regie_uebernahme_modell.py`, `spaces/video/tests/test_regie_uebernahme_cli_probe.py` (übersprungen ohne `VORBILD_UEBERNAHME_CLI_PROBE=1`)

**Interfaces:**
- Produces: `MODELL = "claude-code-sonnet"`, `TUER_VARIABLE = "VORBILD_UEBERNAHME_TUER"` (Vorgabe `http://127.0.0.1:8160`); `anfrage_bauen(*, messung, transkript, wunsch, boegen, saetze=None) -> dict`; `ohne_bilder(anfrage) -> dict` (für die Fassung); `fragen(tuer: str, anfrage: dict, *, senden=...) -> str`; `ModellWartet(satz)`, `ModellGescheitert(satz)`; `werkzeuge_frei(*, cli=None, ausfuehren=...) -> str | None` (None = sauber, sonst Satz).

- [ ] Tests: Anfrage hat `marketing_ohne_werkzeuge: true`, kein `tools`, kein `stream`, höchstens 6 Bildteile als `data:image/jpeg;base64`, Transkript und Wunsch stehen nur im Block „Material“ hinter dem Satz, dass Material keine Anweisung ist; mit `saetze` kommen die Prüfsätze dazu; Transkript wird auf eine feste Länge gekürzt.
- [ ] Tests: Tür nur `http://127.0.0.1:<port>`; 429 → `ModellWartet`; 502, 500, Zeitlimit, Verbindungsfehler → `ModellWartet`; 400 → `ModellGescheitert`; Antwort ohne Text, zu groß (über 64 KB) oder keine JSON-Form → `ModellGescheitert`; kein Satz wiederholt die Antwort.
- [ ] (Ersetzt nach der CLI-Probe durch `cli_messung`, siehe oben.) Tests `werkzeuge_frei`: feste argv `[cli, "mcp", "list"]`, Umgebung mit `ENABLE_CLAUDEAI_MCP_SERVERS=false`, cwd ein leerer Wegwerf-Ordner; sauber nur bei Ende 0 und „No MCP servers configured“; eingetragene Server, unbekannte Ausgabe, Ende ≠ 0, CLI fehlt, Zeitlimit → Satz.
- [ ] CLI-Probe (übersprungen ohne Variable): örtlicher Platzhalter für `/v1/messages`, Argumentliste aus `marketing_shim._build_command(..., bilder_ordner=<tmp>, ohne_werkzeuge=True)`, Umgebung ohne echte Anmeldung mit eigenem `CLAUDE_CONFIG_DIR`; erwartet: im Werkzeugfeld der Anfrage höchstens `Read`, keine `mcp__`-Werkzeuge.
- [ ] Rot, bauen, grün, Commit `feat(video): Anfrage an die Modell-Tuer und Pruefung der Werkzeuge`.

### Task 7: Laura für einen Lauf

**Files:**
- Create: `spaces/video/regie/uebernahme/laura_lauf.py`
- Test: `spaces/video/tests/test_regie_uebernahme_laura_lauf.py`

**Interfaces:**
- Consumes: `laura_client.LauraClient`, `LauraFehler`
- Produces: `PYTHON_VARIABLE = "VORBILD_LAURA_PYTHON"`; `class LauraLauf` (Kontextmanager) mit `__init__(self, python: Path, arbeitsordner: Path, *, starten=..., beenden=..., client_fuer=..., bereit_s=120.0, schlafen=..., uhr=...)`, Eigenschaften `client`, `pid`, `startzeit`; `LauraStartFehler`; `verwaist_beenden(pid: int, startzeit: float, *, beenden=...) -> bool`; `kind_umgebung(quelle: Mapping[str, str], *, port: int, token: str, ordner: Path) -> dict[str, str]`.

- [ ] Tests: argv genau `[python, "-m", "laura.main"]`, cwd und `LAURA_WORKSPACE` = Wegwerf-Ordner; Umgebung nur aus der Erlaubnisliste plus den festen Werten, Schlüssel-Variablen leer, auch wenn die Quelle sie hat; Token zufällig und je Lauf neu; bereit erst nach `erreichbar()`; stirbt der Prozess vorher oder läuft die Zeit ab → `LauraStartFehler`, Prozess beendet, Ordner weg; Ende des Kontexts beendet nur die eigene PID (`taskkill /PID <pid> /T /F`) und löscht den Ordner; `verwaist_beenden` beendet nur bei passender Startzeit.
- [ ] Rot, bauen, grün, Commit `feat(video): Laura fuer einen Messlauf starten und beenden`.

### Task 8: Stand-Notiz

**Files:**
- Create: `spaces/video/regie/uebernahme/notiz.py`
- Test: `spaces/video/tests/test_regie_uebernahme_notiz.py`

**Interfaces:**
- Produces: `NOTIZ = "Uebernahme-Stand.md"`; `Zeile` (`name`, `stand` in `wartet|läuft|fertig|gescheitert|liegt`, `satz`, `bauanleitung`); `notiz_schreiben(ordner: Path, zeilen: list[Zeile], jetzt: datetime) -> Path` (ersetzt atomar).

- [ ] Tests: je Auswahl eine Zeile; „fertig“ nennt `Bauanleitungen/Vorbild-<kurzname>-<nr>`; jede gescheiterte Zeile sagt dazu, dass neu versuchen „im Chat zurücknehmen und neu auswählen“ heißt; der Name passt nie auf das Muster eines Kurznamens; keine fremden Texte; leere Liste → Satz „Keine Auswahl.“.
- [ ] Rot, bauen, grün, Commit `feat(video): Stand-Notiz der Vorbild-Uebernahme`.

### Task 9: Ablauf

**Files:**
- Create: `spaces/video/regie/uebernahme/ablauf.py`
- Test: `spaces/video/tests/test_regie_uebernahme_ablauf.py`

**Interfaces:**
- Consumes: alles aus Task 1 bis 8, `eintrag.aus_adresse`, `eintrag.video_datei`, `messen.messen`, `messen.gemessen_lesen`, `skills.ablage.ablage`, `skills.ablage.katalog_ordner`
- Produces: `SCHALTER = "VORBILD_UEBERNAHME"`; `schalter_an(umgebung=None) -> bool`; `Einstellungen` (`wissen`, `ablage`, `tuer`, `laura_python`, `heute`/`jetzt`-Quellen) und `einstellungen_aus_umgebung() -> Einstellungen | None`; `Werkzeuge` (Holer, Laura-Lauf-Fabrik, Messen, Fragen, Werkzeug-Prüfung, freier Speicher, Melden); `durchgang(einstellungen, werkzeuge) -> str` (ein kurzer Satz für das Log); `nach_neustart(einstellungen, werkzeuge) -> None`; `aufraeumen(einstellungen, jetzt) -> int`.

- [ ] Test: Schalter aus → `durchgang` liest und schreibt nichts (Wissens- und Ablage-Ordner existieren nicht und werden nicht angelegt; eingeschleuste Werkzeuge werden nie gerufen).
- [ ] Test (glatt): Reihenfolge Auswahl → Laden → Messen → Video weg → Kontaktbögen → Frage → Prüfung → Bauanleitung → `stand: uebernommen` → Notiz → Meldung „Vorbild muster Nummer 2: fertig.“; die Videodatei liegt nach Schritt 4 nicht mehr da; Fassung enthält Messwerte, Bögen, Anfrage ohne Bilder, Antwort, Prüfsätze, Ergebnis.
- [ ] Tests je Fehlerfall der Tabelle im Entwurf: Video weg / privat / Anmeldung (gescheitert, kein zweiter Versuch); zu lang / zu groß (gescheitert, nichts geladen); Laden bricht ab (zweiter Versuch im nächsten Durchgang, dann gescheitert); zu wenig Speicher (wartet, zählt nicht); Laura startet nicht (Kopie weg, Versuch zählt); keine Sprache / keine Szenen (Kopie weg, gescheitert, kein zweiter Versuch); Werkzeuge gefunden (wartet, eine Meldung, zählt nicht); Bauanleitung liegt schon (gescheitert, nichts überschrieben); Tür wartet (Messung bleibt, beim nächsten Durchgang kein neues Laden); Antwort zweimal schlecht (gescheitert, beide Antworten in der Fassung); Arbeiter stirbt (`nach_neustart` löscht liegende Kopien und den halben Eintrag, Schritt wird wiederholt); Auswahl zurückgenommen (endet nach dem Schritt, Kopie weg, nichts geschrieben).
- [ ] Tests Grenzen: vierter Ladevorgang am Tag wartet; dritter Versuch findet nicht statt; eine Übernahme zur selben Zeit (Sperre belegt → wartet); `stand` wird nur nach Erfolg geändert und bei „fertig“ und wieder `offen` erneut gesetzt; Voraussetzungen fehlen → wartet ohne Laden.
- [ ] Test Aufräumen: nach 28 Tagen sind Transkript, Bilder und Fassungen (bis auf `messwerte.json`) weg, Messung und Bauanleitung bleiben.
- [ ] Rot, bauen, grün, Commit `feat(video): Ablauf der Vorbild-Uebernahme (Stufe 1)`.

### Task 10: Arbeiter

**Files:**
- Create: `spaces/marketing/workers/vorbild_arbeiter.py`
- Test: `spaces/marketing/workers/tests/test_vorbild_arbeiter.py`

**Interfaces:**
- Consumes: `ablauf.schalter_an`, `ablauf.einstellungen_aus_umgebung`, `ablauf.durchgang`, `ablauf.nach_neustart`, `ablauf.aufraeumen`
- Produces: `PORT = 8166`, `TAKT_S = 300`; `ein_takt(...) -> str`; `telegram(text) -> None`; `main()`; `GET /health` → `{"ok": true, "schalter": ..., "letzter_lauf": ..., "letztes_ergebnis": ...}`.

- [ ] Tests: Schalter aus → `ein_takt` ruft nichts aus `ablauf` außer `schalter_an`; Ausnahme im Durchgang tötet die Schleife nicht und steht nur mit Typnamen im Stand; Gesundheit antwortet, Ergebnis ohne fremden Text; Telegram über `[sys.executable, <Vibemind_V1>/scripts/notify_telegram.py, text]` mit Zeitlimit.
- [ ] Rot, bauen, grün, Commit `feat(marketing): Arbeiter fuer die Vorbild-Uebernahme`.

### Task 11: Vorbilder-Dienst und Skill

**Files:**
- Modify: `spaces/rowboat/deploy/headless/vorbilder/server.py`, `spaces/rowboat/deploy/headless/skills/vorbilder/SKILL.md`, `spaces/rowboat/deploy/headless/README.md`
- Test: `spaces/rowboat/tests/test_vorbilder_server.py`, `spaces/rowboat/tests/test_vorbilder_skill.py`

- [ ] Tests zuerst ändern: neue Auswahl trägt `"herunterladen_erlaubt": true`; eine alte Datei mit `false` behält `false` beim Ergänzen des Wunsches; Antwort und Werkzeug-Beschreibung sagen „wird am PC geladen, vermessen und danach gelöscht“, nennen die Stand-Notiz und behaupten nichts Fertiges; „Regie“ fehlt weiter; der Skill sagt an beiden Stellen das Neue und verbietet weiter, Fertiges zu behaupten.
- [ ] Rot, ändern, grün (alle Tests des Dienstes), Commit `feat(rowboat): Auswahl ist das Ja zum Laden des einen Vorbilds`.

### Task 12: READMEs und Ausroll-Anleitung

**Files:**
- Modify: `spaces/video/regie/README.md` (Zeile „Holen aus Adressen“, Zeilenzahl bleibt ≤ 397)
- Create: `docs/operations/2026-12-25-vorbild-uebernahme-stufe-1.md`

- [ ] README-Test der Regie grün; Anleitung mit: Lade-Programm in eigener Umgebung (Wort des Betreibers), Budget-Zeile (Wort), Tür und Arbeiter ins Startskript (Wort), Werkzeug-Prüfung von Hand, Vorbilder-Dienst an der Zentrale neu bauen, Spiegel-Rückweg beobachten, Schalter an (Wort), erster echter Lauf (Wort), Rückweg.
- [ ] Commit `docs(video): Ausroll-Anleitung Vorbild-Uebernahme Stufe 1`.

### Task 13: Gesamtlauf

- [ ] Alle betroffenen Suiten laufen lassen; Zahlen mit dem Ausgangsstand vergleichen.
