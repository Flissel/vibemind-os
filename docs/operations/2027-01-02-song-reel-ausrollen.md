# Song-Reel (Musikvideo zum eigenen Song) aus Rowboat: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. **Jeder Schritt braucht sein eigenes Ja des Betreibers**,
auch die Rückwege.

Was dann geht: Der Betreiber sagt im Rowboat-Chat „Mach ein Song-Reel zu X“ und nennt Textzeilen und Figuren. Der Agent
schreibt den Szenenplan als Seite unter `knowledge/Konzepte/Song/`, zeigt ihn und bestellt nach dem Ja. Die Werkbank am PC holt
die Song-Daten vom Musik-Dienst, zeichnet und legt das Video als Fassung ab. In der Seite erscheint der Knopf „Video
ansehen“. Veröffentlicht wird nichts; das bleibt hinter der Freigabe in Sales.

Keine Datenbank-Änderung, kein neuer Zugang, kein neuer Port, kein Eintrag in `mcp.json`. Der Musik-Dienst bleibt auf
`127.0.0.1`.

**Reihenfolge: Musik-Dienst, Werkbank-Arbeiter, Sales, Dienst, Skill, Werkbank-Bote, dann einschalten.** Zurück in
umgekehrter Reihenfolge. Schritt 9 (Song-Notizen im Wissen) ist eine Zugabe: Ohne ihn fügt der Betreiber die Textzeilen wie bisher
selbst ein.

**Voraussetzung:** zuerst Kurzvideo Stufe 4 (`2026-12-31-kurzvideo-stufe-4-uebergabe-ausrollen.md`), dann der
Strich-Reel-Anschluss (`2026-12-31-strich-reel-anschluss-ausrollen.md`), dann diese Liste. Die Zweige bauen aufeinander auf:
`cc/song-reel` (vibemind-os) und `cc/song-reel-annahme` (Sales) enthalten beide Vorgänger. Alles zusammen geht auch: dann
jeden Schritt einmal, mit dem Stand dieser Liste. Das Strich-Reel kann dabei ausgeschaltet bleiben.

**`bauen.ps1` wird hier nicht benutzt**, aus demselben Grund wie bei Stufe 4.

Platzhalter: `<host>` ist der Rechner mit Rowboat-Server und Sales, `<Arbeitsordner>` der Arbeitsordner des
Rowboat-Servers (darin `skills/`), `<commit>` der Stand von vibemind-os mit diesem Zweig. Befehle am PC in Git Bash, im
Wurzelordner eines Checkouts auf `<commit>`.

## Die Schalter

| Wo | Variable | Vorgabe | Wirkung |
|---|---|---|---|
| Sales (`sales-ui` und `auftrag-bote`) | `SONG_REEL_BESTELLEN` | leer = aus | nur `an` nimmt Bestellungen an |
| Werkbank-Arbeiter | `WERKBANK_SONG` | leer = aus | nur `1` baut; sonst wartet das Reel mit Hinweis |
| Werkbank-Arbeiter | `MARKETING_SONG_FIGUREN_ORDNER` | leer | Ordner mit `figuren/` und `orte/`; leer heißt gezeichneter Ersatz |
| Werkbank-Arbeiter | `MUSIK_STUDIO_URL` | `http://127.0.0.1:8148` | Musik-Dienst; nur setzen, wenn er woanders lauscht |
| Musik-Dienst | `MUSIK_SONG_NOTIZEN_ORDNER` | leer = aus | Wissensordner am PC, den der Wissens-Spiegel abgleicht; gesetzt schreibt der Dienst je Song eine Notiz (Schritt 9) |

Aufbau des Figuren-Ordners: `spaces/marketing/docs/SONG-REEL.md`. Bilder und Ordnerpfad gehören nie in dieses Repo.

Ein Song-Reel spricht nichts und bestellt nichts bei Bild- oder Video-Diensten, es kostet also kein Geld. Es zählt zu den Videos
des Tages (Tagesgrenze in Sales).

## Schritt 1: Musik-Dienst am PC

1. Vorher sehen, dass der Musik-Dienst keinen Auftrag bearbeitet. Den Ordner mit dem Bestand (`MUSIK_DATEN`) sichern.
2. `spaces/musik/` im PC-Betrieb auf `<commit>` bringen, auf dem dort üblichen Weg.
3. Den Prozess des Musik-Dienstes beenden, falls er läuft. **Erst danach** in der Umgebung des Studios das Extra `woerter` und
   das Modell holen (lädt aus dem Netz, vorher Platz prüfen). Läuft der Dienst dabei, bricht pip mitten im Umbau ab
   (`WinError 32` an `musik-dienst.exe`), und `dj-set.exe` fehlt danach; dann den Dienst beenden und den Befehl wiederholen.

```
cd spaces/musik/studio
.venv/Scripts/python -m pip install -e ".[woerter]"
.venv/Scripts/python -c "import faster_whisper; faster_whisper.download_model('small')"
```

   Das Extra hält `av` unter 16 fest: Mit `av` 19 scheitert das Messen („unexpected keyword argument 'metadata_errors'“).

4. Den Musik-Dienst starten (der Starter startet nur fehlende Dienste):

```
powershell -NoProfile -File spaces/musik/studio/scripts/musik-dienste-starten.ps1 -Nur musik_dienst
```

5. Je Song, der ein Video bekommen soll: Songtext und Sprache nachtragen, dann messen
   (`spaces/musik/docs/SONG-FUER-VIDEO.md`, „Was fehlt, nachholen“). Das rechnet Minuten auf der CPU.

**Startet neu:** der Musik-Dienst. Damit die Musik-Claw die neuen Werkzeuge nutzt, auch `musik_shim` und `musik_telegram`. Ohne
sie kann der Betreiber die Textzeilen nicht im Telegram-Chat abfragen.

**Prüfen:** `curl -s http://127.0.0.1:8148/health` antwortet. `curl -s http://127.0.0.1:8148/songs/<id>/video` zeigt für einen
gemessenen Song `"ok": true` und `"fehlt": []`. In Telegram zeigt die Musik-Claw die Textzeilen mit Nummern ab 0.

**Rückweg:** den vorigen Stand von `spaces/musik/`, Dienste neu starten. Der alte Code kennt die neuen Felder nicht. Ändert er
einen Song, gehen dessen Text und Zeiten verloren; dafür ist die Sicherung aus Punkt 1. Extra und Modell dürfen bleiben.

## Schritt 2: Werkbank-Arbeiter am PC

1. Vorher sehen, dass kein Video in Arbeit ist (Marketing → Lange Videos).
2. Diese Dateien unter `spaces/marketing/` im PC-Betrieb auf `<commit>` bringen, auf dem dort üblichen Weg: in `workers/` neu
   `song_lesen.py`, `songfiguren.py`, `songfilm.py`, `werkbank_song.py`; geändert `strichfilm.py`, `video_zusammen.py`,
   `werkbank_ablage.py`, `werkbank_arbeiter.py`; in `video_claw/` geändert `musik_studio.py`. Dazu der Stand des
   Strich-Reels, falls er noch nicht dort ist.
3. Den Figuren-Ordner anlegen und füllen (kann auch später geschehen).
4. Den Prozess des Werkbank-Arbeiters beenden, dann:

```
powershell -File spaces/marketing/claw/scripts/marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter
```

**Startet neu:** nur der Werkbank-Arbeiter. Der Marketing-Wächter zählt auch geplante Neustarts; mit anderen Neustarts
bündeln. `WERKBANK_SONG` bleibt hier noch leer.

**Prüfen:** Der Prozess ist nach dem Umstellen gestartet, sein Protokoll zeigt keinen Importfehler. Ohne Werkbank lässt sich ein
Zeitplan so ansehen (baut nichts; `song.json` ist die Antwort aus Schritt 1, `auftrag.json` das Objekt `song` einer Seite):

```
python -m spaces.marketing.workers.songfilm auftrag.json song.json
```

**Rückweg:** die vorigen Fassungen der Dateien, Arbeiter neu starten. Nur, solange kein Song-Reel offen ist: Ein alter Arbeiter
kennt die Form nicht.

## Schritt 3: Sales

Zweig `cc/song-reel-annahme` im Sales-Repo zusammenführen und auf dem üblichen Weg ausrollen. Den laufenden Stand notieren und
das laufende Abbild mit einem eigenen Tag sichern. Vorher die WhatsApp-Sitzung prüfen: Steht sie auf `failed`, wird die
Abnahme rot und das Update nimmt sich zurück. Der Zweig war beim Schreiben dieser Liste noch in Arbeit; seine eigenen
Hinweise gehen vor.

**Startet neu:** `sales-ui` und `auftrag-bote` brauchen den neuen Code **beide**. Das übliche Update stellt alle
Sales-Dienste neu und zieht Marketing auf demselben Rechner mit; das vorher wissen. `SONG_REEL_BESTELLEN` bleibt leer.

**Prüfen** (legt nichts an, weil kein Schlüssel mitgeht), auf `<host>`:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8791/api/auftraege/song
```

Erwartung `401`. `303` oder `404` heißt: Der neue Code läuft nicht.

**Rückweg:** den gesicherten Stand und das gesicherte Abbild, dieselben Dienste neu erstellen. Vorher nachsehen, ob Übergaben
offen sind (`status = 'offen' and konzept ? 'kurzvideo'`); alter Code verwirft sie.

## Schritt 4: Dienst `rowboat-auftraege`

Nur nach Schritt 3. Altes Abbild und alte Dateien sichern, sechs Dateien kopieren, nur diesen einen Dienst bauen:

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:local rowboat-auftraege:vor-song && cp -a auftraege auftraege.vor-song'
(cd spaces/rowboat/deploy/headless/auftraege && scp Dockerfile server.py konzept_lesen.py kurzvideo_lesen.py strich_lesen.py song_lesen.py <host>:rowboat-headless/auftraege/)
ssh <host> 'cd ~/rowboat-headless && docker compose --profile auftraege build rowboat-auftraege && docker compose --profile auftraege up -d --no-deps --no-build rowboat-auftraege'
```

**Startet neu:** nur `rowboat-auftraege`. **Prüfen:** `curl -s http://127.0.0.1:8156/health` auf `<host>` meldet `ok`; die
Werkzeugliste in Rowboat zeigt vier Werkzeuge.

**Rückweg:**

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:vor-song rowboat-auftraege:local && rm -r auftraege && mv auftraege.vor-song auftraege && docker compose --profile auftraege up -d --no-deps --no-build --force-recreate rowboat-auftraege'
```

## Schritt 5: Skill `song-reel`

Nur nach Schritt 4. Der Ordner ist neu, andere Skills bleiben unberührt:

```
ssh <host> 'mkdir -p <Arbeitsordner>/skills/song-reel && cat > <Arbeitsordner>/skills/song-reel/SKILL.md' < spaces/rowboat/deploy/headless/skills/song-reel/SKILL.md
```

**Startet neu:** nichts. **Prüfen:** Das Protokoll des Rowboat-Servers meldet `[disk-skills] reloaded`.

**Rückweg:** `ssh <host> 'rm <Arbeitsordner>/skills/song-reel/SKILL.md && rmdir <Arbeitsordner>/skills/song-reel'`

## Schritt 6: Werkbank-Bote auf `<host>`

Er schreibt die Notiz mit dem Knopf „Video ansehen“. Ohne diesen Schritt wird das Reel gebaut, in Rowboat erscheint aber
nichts. Eine Datei: `spaces/marketing/workers/video_rueckweg.py` im Arbeitsordner des Boten auf `<commit>` bringen, auf dem
dort üblichen Weg (`2026-12-15-video-rueckweg-ausrollen.md`), die alte Fassung daneben sichern. Dann auf `<host>`:

```
sudo systemctl restart marketing-werkbank-bote.service
```

**Startet neu:** nur der Werkbank-Bote. **Prüfen:** Der Dienst ist `active`, sein Protokoll zeigt keinen Fehler.

**Rückweg:** die gesicherte Fassung zurück, denselben Dienst neu starten. Geschriebene Notizen bleiben liegen.

## Schritt 7: Einschalten

Mit eigenem Ja, in dieser Reihenfolge:

1. Am PC in der Benutzer-Umgebung von Windows `MARKETING_SONG_FIGUREN_ORDNER` eintragen und `WERKBANK_SONG` auf `1` setzen.
   Die Aufgabe, die den Arbeiter startet, muss die neue Umgebung sehen (neu anmelden oder die Werte im Aufruf setzen).
   Arbeiter neu starten.
2. In der Umgebungsdatei von Sales `SONG_REEL_BESTELLEN=an`, dann `sales-ui` und `auftrag-bote` neu anlegen.

**Startet neu:** Werkbank-Arbeiter, `sales-ui`, `auftrag-bote`.

**Prüfen:** Alle drei laufen, ihre Protokolle zeigen keinen Fehler. Ob die Schalter wirken, zeigt erst die Probe.

**Rückweg (Not-Aus):** `SONG_REEL_BESTELLEN` leeren und beide Container neu anlegen: Es kommt nichts mehr an. `WERKBANK_SONG`
leeren und den Arbeiter neu starten: Schon angelegte Reels warten mit Hinweis.

## Schritt 8: Probe

**Das legt einen echten Auftrag an** und zählt zur Tagesgrenze. Nur mit eigenem Ja.

1. In Telegram bei der Musik-Claw Kennung und Textzeilen eines gemessenen Songs abfragen.
2. Im Rowboat-Chat: „Mach ein Song-Reel zu <Titel>“, die Zeilen einfügen, Figuren nennen. Erwartung: eine Seite unter
   `knowledge/Konzepte/Song/`, der Plan im Chat, die Frage nach dem Ja. **Vor dem Ja darf nichts bestellt sein.**
3. Ja sagen. Erwartung: „Auftrag angelegt“, die richtige Marke; das Protokoll des Dienstes zeigt `form=song`.
4. In Marketing entstehen zwei bis sechs Szenen und ein Video, danach steht in der Seite der Knopf „Video ansehen“.
5. In Sales nachsehen, dass nichts veröffentlicht ist und die Freigabe noch aussteht.

## Schritt 9: Song-Notizen im Wissen

Der Musik-Dienst schreibt je Song eine Notiz nach `<Wissensordner>/Musik/Songs/<Kennung>.md`, mit Kennung, Textzeilen und dem, was
fehlt. Der Wissens-Spiegel bringt sie auf die Zentrale, der Skill liest sie zuerst. Dann muss der Betreiber die Zeilen nicht
mehr aus Telegram einfügen. Geht nur nach Schritt 1 und 5. `<Wissensordner>` ist der Ordner `knowledge` am PC, den der
Wissens-Spiegel abgleicht.

**Das vorher wissen, es braucht ein eigenes Ja:**

- **Mit dem Schalter liegen Songtitel und Songtexte auch auf der Zentrale**, und zwar von allen Songs im Bestand, nicht nur von
  denen für ein Video. Rowboat führt dort eine eigene Historie des Wissensordners; gelöschte Notizen können darin stehen
  bleiben.
- Der Ordner `Musik` gehört nach der Besitzer-Regel des Spiegels der Zentrale. **Löschen wirkt nur von dort.** Eine am PC
  gelöschte Notiz spielt der Spiegel zurück.

Einschalten:

1. Zuerst zählen, das schreibt nichts:

```
cd spaces/musik/studio
.venv/Scripts/dj-set song-notizen --daten <Datenordner> --ordner <Wissensordner> --trocken
```

2. In der Benutzer-Umgebung von Windows `MUSIK_SONG_NOTIZEN_ORDNER` auf `<Wissensordner>` setzen. Aus der `.env` liest der Dienst
   ihn nicht. Der Ordner muss schon bestehen, der Dienst legt ihn nie an.
3. Den Prozess des Musik-Dienstes beenden und neu starten wie in Schritt 1, Punkt 4. Die startende Sitzung muss die neue Umgebung
   sehen. Ab jetzt schreibt jede Änderung an einem Song (Aufnehmen, Songtext, Messen) dessen Notiz.
4. Einmal nachfüllen: der Befehl aus Punkt 1 ohne `--trocken`.

`<Datenordner>` ist der Bestand (`MUSIK_DATEN`).

**Startet neu:** nur der Musik-Dienst.

**Prüfen:** `dj-set song-notizen` meldet `0 gescheitert`, ein zweiter Lauf `0 geschrieben`. Nach dem nächsten Lauf des Spiegels (alle
fünf Minuten) liegen die Notizen unter `knowledge/Musik/Songs/` auf der Zentrale. Im Rowboat-Chat nennt „Welche Zeilen hat
<Titel>?“ die Zeilen mit Nummern, ohne nach Telegram zu fragen.

**Rückweg:** `MUSIK_SONG_NOTIZEN_ORDNER` leeren und den Musik-Dienst neu starten: Es kommen keine Notizen mehr dazu. Die vorhandenen
bleiben liegen und veralten. Sollen sie weg, den Ordner `Musik/Songs` mit eigenem Ja **auf der Zentrale** löschen; der Spiegel
räumt den PC nach. Ab 21 Dateien auf einmal hält ihn seine Löschgrenze an, dann in kleineren Gruppen löschen. Der Skill fragt
ohne Notiz wieder den Betreiber.

## Wenn es klemmt

- **Das Reel wartet:** Der Hinweis am Video nennt den Grund (Schalter aus oder Musik-Dienst antwortet nicht).
- **„Der Musik-Space kennt diesen Song nicht …“:** Die Kennung in der Seite stimmt nicht. Neue Seite, neu bestellen.
- **„Zu diesem Song fehlen …“:** Songtext nachtragen oder messen lassen (Schritt 1, Punkt 5).
- **„Der Auftrag nennt Zeile …“:** Die Nummern der Seite passen nicht zum Song. Zeilen neu abfragen, neue Seite.
- **Der Agent kennt einen Song nicht oder nennt alte Zeilen:** Die Notiz fehlt oder ist alt. Nachfüllen (Schritt 9, Punkt 4), fünf
  Minuten warten. Bis dahin die Zeilen aus Telegram einfügen.
- **Eine Figur sieht schlicht aus:** Ihr Bild fehlt im Figuren-Ordner; der Hinweis am Video nennt sie.
