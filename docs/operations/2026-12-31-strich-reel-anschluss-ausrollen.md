# Strich-Reel (Strichmännchen) aus Rowboat: Ausroll-Liste

Diese Liste ist nur Dokumentation. Nichts davon ist gelaufen. **Jeder Schritt braucht sein eigenes Ja des Betreibers**,
auch die Rückwege.

Was dann geht: Der Betreiber sagt im Rowboat-Chat „Mach ein Strich-Reel über X“. Der Agent schreibt die Seite unter
`knowledge/Konzepte/Strich/` und bestellt sie gleich. Die Werkbank am PC spricht, zeichnet und legt das Video als Fassung
ab. In der Seite erscheint der Knopf „Video ansehen“. Veröffentlicht wird nichts; das bleibt hinter der Freigabe in Sales.

Keine Datenbank-Änderung, kein neuer Zugang, kein neuer Port, kein Eintrag in `mcp.json`.

**Reihenfolge: Werkbank-Arbeiter am PC, Sales, Dienst, Skill, Werkbank-Bote, dann einschalten.** Zurück in umgekehrter Reihenfolge.

**Voraussetzung: Kurzvideo Stufe 4** (`2026-12-31-kurzvideo-stufe-4-uebergabe-ausrollen.md`). Das Strich-Reel ist eine
Form des Kurzvideos und baut auf deren Zweigen auf (`cc/kurzvideo-uebergabe`, in Sales `cc/kurzvideo-annahme`). Stufe 4 muss
**vorher oder zusammen** hinaus. Zusammen heißt: jeden Schritt einmal, mit dem Stand dieser Liste. Die Migrationen 119
und 120 müssen stehen.

**`bauen.ps1` wird hier nicht benutzt**, aus demselben Grund wie bei Stufe 4.

Platzhalter: `<host>` ist der Rechner mit Rowboat-Server und Sales, `<Arbeitsordner>` der Arbeitsordner des
Rowboat-Servers (darin `skills/`), `<commit>` der Stand von vibemind-os mit diesem Zweig. Befehle am PC in Git Bash, im
Wurzelordner eines Checkouts auf `<commit>`.

## Die Schalter und Grenzen

| Wo | Variable | Vorgabe | Wirkung |
|---|---|---|---|
| Sales (`sales-ui` und `auftrag-bote`) | `STRICH_REEL_BESTELLEN` | leer = aus | nur `an` nimmt Bestellungen an |
| Sales (beide) | `STRICH_ZEICHEN` | 600 | gesprochene Zeichen je Reel |
| Werkbank-Arbeiter | `WERKBANK_STRICH` | leer = aus | nur `1` baut; sonst wartet das Reel mit Hinweis |
| Werkbank-Arbeiter | `WERKBANK_STRICH_ZEICHEN` | 600 | dieselbe Grenze, am PC noch einmal geprüft |
| Werkbank-Arbeiter | `WERKBANK_STRICH_TAG` | 2 | Strich-Reels am Tag, die gesprochen werden |
| Werkbank-Arbeiter | `WERKBANK_STRICH_EIGENE_STIMME` | leer | eigene Stimme des Betreibers: `konto:<Kennung>` oder ein eingetragener Name |
| Werkbank-Arbeiter | `WERKBANK_STRICH_STIMMEN` | leer | JSON: Figurenart zu `konto:<Kennung>` oder `eigene` |

Dazu gelten weiter: zwei Videos je Laden und Tag (lange, kurze und Strich-Reels zusammen) und `WERKBANK_ELEVENLABS_TAG`;
dort zählt jede Rolle eines Reels wie eine Szene, ein Reel mit sechs Rollen also sechs.

`MARKETING_BESTELLEN` wirkt auf diesem Weg **nicht**. Der Schalter gilt für Bestellungen bei Bild- und Video-Diensten; ein
Strich-Reel bestellt dort nichts, es kostet nur Stimme.

**Stimmen:** `tim` und `erster` spricht ohne Eintrag die eigene Stimme. Für `uwe`, `lisa`, `arzt` und `kind` braucht es je
einen Eintrag. Erlaubt sind dort nur fertige Stimmen des Anbieters (`premade`), die er für Deutsch ausweist; der Arbeiter
prüft das vor jedem Sprechen an der Liste des Kontos. Geklonte Stimmen anderer Menschen lehnt er ab. Kennungen gehören
in die Benutzer-Umgebung von Windows, nie in dieses Repo.

## Schritt 1: Werkbank-Arbeiter am PC

1. Vorher sehen, dass kein Video in Arbeit ist (Marketing → Lange Videos).
2. Diese Dateien unter `spaces/marketing/workers/` im PC-Betrieb auf `<commit>` bringen, auf dem dort üblichen Weg:
   neu `strich_lesen.py`, `strichfilm.py`, `strich_stimmen.py`, `werkbank_strich.py`; geändert `werkbank_arbeiter.py`,
   `werkbank_ablage.py`, `konto_stimmen.py`; dazu der Stand von Stufe 4 (`werkbank_kurzform.py`).
3. Den Prozess des Werkbank-Arbeiters beenden (der Starter startet nur fehlende Dienste), dann:

```
powershell -File spaces/marketing/claw/scripts/marketing-dienste-starten.ps1 -Nur marketing_werkbank_arbeiter
```

**Startet neu:** nur der Werkbank-Arbeiter. Der Marketing-Wächter zählt auch geplante
Neustarts; mit anderen Neustarts bündeln. **Prüfen:** `/healthz` des Arbeiters, Startzeit nach dem Umstellen. Der Schalter
`WERKBANK_STRICH` bleibt hier noch leer.

**Rückweg:** die vorigen Fassungen der Dateien, Arbeiter neu starten. Nur, solange kein Strich-Reel offen ist: Ein alter
Arbeiter gibt es auf.

## Schritt 2: Sales

Zweig `cc/strich-reel-annahme` im Sales-Repo zusammenführen (er enthält `cc/kurzvideo-annahme`) und auf dem üblichen Weg
ausrollen. Kein SQL. Den laufenden Stand notieren und das laufende Abbild mit einem eigenen Tag sichern. Vorher die
WhatsApp-Sitzung prüfen: Steht sie auf `failed`, wird die Abnahme rot und das Update nimmt sich zurück.

**Startet neu:** `sales-ui` und `auftrag-bote` brauchen den neuen Code **beide**. Das übliche Update stellt alle
Sales-Dienste neu und zieht Marketing auf demselben Rechner mit; das vorher wissen. `STRICH_REEL_BESTELLEN` bleibt leer.

**Prüfen** (legt nichts an, weil kein Schlüssel mitgeht), auf `<host>`:

```
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8791/api/auftraege/strich
```

Erwartung `401`. `303` oder `404` heißt: Der neue Code läuft nicht.

**Rückweg:** den gesicherten Stand und das gesicherte Abbild, dieselben Dienste neu erstellen. Vorher nachsehen, ob
Übergaben offen sind (`status = 'offen' and konzept ? 'kurzvideo'`); alter Code verwirft sie.

## Schritt 3: Dienst `rowboat-auftraege`

Nur nach Schritt 2. Altes Abbild und alte Dateien sichern, fünf Dateien kopieren, nur diesen einen Dienst bauen:

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:local rowboat-auftraege:vor-strich && cp -a auftraege auftraege.vor-strich'
(cd spaces/rowboat/deploy/headless/auftraege && scp Dockerfile server.py konzept_lesen.py kurzvideo_lesen.py strich_lesen.py <host>:rowboat-headless/auftraege/)
ssh <host> 'cd ~/rowboat-headless && docker compose --profile auftraege build rowboat-auftraege && docker compose --profile auftraege up -d --no-deps --no-build rowboat-auftraege'
```

**Startet neu:** nur `rowboat-auftraege`. **Prüfen:** `curl -s http://127.0.0.1:8156/health` auf `<host>` meldet `ok`; die
Werkzeugliste in Rowboat zeigt drei Werkzeuge.

**Rückweg:**

```
ssh <host> 'cd ~/rowboat-headless && docker tag rowboat-auftraege:vor-strich rowboat-auftraege:local && rm -r auftraege && mv auftraege.vor-strich auftraege && docker compose --profile auftraege up -d --no-deps --no-build --force-recreate rowboat-auftraege'
```

## Schritt 4: Skill `strich-reel`

Nur nach Schritt 3. Der Ordner ist neu, andere Skills bleiben unberührt:

```
ssh <host> 'mkdir -p <Arbeitsordner>/skills/strich-reel && cat > <Arbeitsordner>/skills/strich-reel/SKILL.md' < spaces/rowboat/deploy/headless/skills/strich-reel/SKILL.md
```

**Startet neu:** nichts. Das Protokoll des Rowboat-Servers meldet `[disk-skills] reloaded`.

**Rückweg:** `ssh <host> 'rm <Arbeitsordner>/skills/strich-reel/SKILL.md && rmdir <Arbeitsordner>/skills/strich-reel'`

## Schritt 5: Werkbank-Bote auf `<host>`

Er schreibt die Notiz mit dem Knopf „Video ansehen“. Ohne diesen Schritt wird das Reel gebaut, in Rowboat erscheint aber
nichts. Eine Datei: `spaces/marketing/workers/video_rueckweg.py` im Arbeitsordner des Boten auf `<commit>` bringen, auf dem
dort üblichen Weg (`2026-12-15-video-rueckweg-ausrollen.md`), die alte Fassung daneben sichern. Dann auf `<host>`:

```
sudo systemctl restart marketing-werkbank-bote.service
```

**Startet neu:** nur der Werkbank-Bote. **Prüfen:** Der Dienst ist `active`, sein Protokoll zeigt keinen Fehler.

**Beachten:** Damit bekommen auch schon fertige Kurzvideos aus Rowboat ihre Notiz. Vorher las die Abfrage nur den Pfad
langer Konzepte.

**Rückweg:** die gesicherte Fassung zurück, denselben Dienst neu starten. Geschriebene Notizen bleiben liegen.

## Schritt 6: Einschalten

Erst hier kann etwas Geld kosten. Mit eigenem Ja, in dieser Reihenfolge:

1. Am PC in der Benutzer-Umgebung von Windows die Stimmen eintragen (`WERKBANK_STRICH_EIGENE_STIMME`,
   `WERKBANK_STRICH_STIMMEN`), dann `WERKBANK_STRICH` auf `1`. Die Aufgabe, die den Arbeiter startet, muss die neue
   Umgebung sehen (neu anmelden oder die Werte im Aufruf setzen). Arbeiter neu starten.
2. In der Umgebungsdatei von Sales `STRICH_REEL_BESTELLEN=an`, dann `sales-ui` und `auftrag-bote` neu anlegen.

**Startet neu:** Werkbank-Arbeiter, `sales-ui`, `auftrag-bote`.

**Rückweg (Not-Aus):** `STRICH_REEL_BESTELLEN` leeren und beide Container neu anlegen: Es kommt nichts mehr an. `WERKBANK_STRICH`
leeren und den Arbeiter neu starten: Schon angelegte Reels warten, gesprochen wird nichts.

## Schritt 7: Probe

**Das legt einen echten Auftrag an, kostet Stimme (höchstens 600 Zeichen) und zählt zur Tagesgrenze.** Nur mit eigenem Ja.

Im Chat: „Mach ein Strich-Reel über Leute, die ihr Essen fotografieren.“ Erwartung: eine Seite unter
`knowledge/Konzepte/Strich/`, „Auftrag angelegt“, die richtige Marke. Das Protokoll des Dienstes zeigt `form=strich`. In
Marketing entstehen zwei Szenen und ein Video. Danach steht in der Seite der Knopf „Video ansehen“. Ob die App die Notiz
in dem Unterordner öffnet, ist noch nicht geprüft; hier ansehen.

## Wenn es klemmt

- **„Ein Teil dieses Reels ging schon zum Sprechen, die Aufnahme fehlt aber.“** Beim Sprechen brach etwas ab. Ob bezahlt
  wurde, ist offen; darum wird nichts wiederholt. Entweder das Konzept in einer neuen Seite mit kleiner Änderung neu
  bestellen, oder am PC unter `%LOCALAPPDATA%\VibeMind\werkbank\<Auftrag, 8 Zeichen>\strich\` den Ordner der Rolle mit
  `gesendet.txt` ohne `saetze.json` löschen und in Marketing „Nochmal versuchen“. Das zweite kann doppelt kosten.
- **Das Reel wartet:** Der Hinweis am Video nennt den Grund (Schalter, Stimme, Tagesgrenze, Zähler).
- **Der Ton bleibt liegen:** Der Ordner `strich` wird nie von selbst gelöscht, sonst würde ein Neubau noch einmal bezahlt.
