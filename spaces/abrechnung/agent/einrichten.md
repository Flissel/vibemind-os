# Abrechnungs-Agent am PC einrichten

Schrittfolge mit Rückweg für den Abrechnungs-Agenten (`abrechnung`): ein Programm-Schlüssel beim Zugangsdienst, zwei
bis drei Zeilen in der Root-`.env` des äußeren Repos, der OpenFang-Agent aus `agent/openfang-agent.beispiel.toml` und
der Chat im Reiter „Abrechnung“ der App. Die Abrechnung selbst rollt `deploy/ausrollen.md` aus; diese Anleitung setzt
sie voraus. Die Schritte des Einrichtens und ihr Rückweg ändern am Mini-PC nichts, vom Anlegen und Widerrufen des
Schlüssels beim Zugangsdienst abgesehen, und bewegen den Betriebs-Checkout nicht; die Ausnahme ist der Abschnitt
„Umstellen auf den Verwaltungs-Agenten“: Er ersetzt den Dienst auf dem Mini-PC und bewegt den Betriebs-Checkout.

Kennzeichen wie in `deploy/ausrollen.md`: Jeder Schritt, der etwas ändert, startet oder einen Abo-Aufruf kostet, trägt
**Eigenes Ja des Betreibers:** und braucht sein eigenes Ja. Das gilt auch für jede Aktion des Rückwegs. Reine
Lese- und Prüfschritte sagen das mit dem Satz „Dieser Schritt liest nur und ändert nichts.“ Einen Schritt gibt
niemand aus der Hand, weil dabei der Schlüssel entsteht: **Diesen Schritt führt der Betreiber selbst aus:**.

Das Repo ist öffentlich: Diese Anleitung nennt keine Adressen, Namen, Kennungen oder Schlüssel; sie stehen nur auf
den Rechnern selbst. Platzhalter stehen in `<…>`. Der Programm-Schlüssel steht nie als Argument auf einer
Kommandozeile, nie in einer Ausgabe, in keinem Log und nie im Repo. In der Root-`.env` steht nur der Pfad seiner
Datei, denn die App und andere Programme lesen die Root-`.env`; den Schlüssel liest nur der Server des Agenten.

Platzhalter:

- `<PFAD-ZUM-AEUSSEREN-REPO>`: der Checkout des äußeren Repos am PC, in der Vorlage mit Schrägstrichen geschrieben.
- `<betriebs-checkout>`: der Betriebs-Checkout von vibemind-os am PC (das Submodul im äußeren Repo), aus dem der
  Server des Agenten läuft.
- `<name-des-mini-pc-im-tailnet>`: Name des Mini-PC im Tailnet, klein geschrieben.
- `<kurzname>`: der Kurzname der Organisation beim Zugangsdienst.
- `<pfad-der-datei>`: der volle Pfad der Schlüssel-Datei aus Schritt 3.
- `<agent-id>`: die Kennung, die OpenFang dem Agenten in Schritt 7 gibt.

Vorab: Claim in `002_Koordination_Live.md` (OpenFang am PC, Root-`.env`; für das Umstellen mehr, siehe dort) und
im `WORKBOARD.md` setzen und sofort committen; bei fremdem aktivem Claim nichts anfassen und nachfragen. Befehle am
PC laufen in PowerShell im Ordner `<PFAD-ZUM-AEUSSEREN-REPO>`, wenn nichts anderes dabeisteht.

## Schritte

1. **Vorbedingungen prüfen:** Die Abrechnung steht auf `melden` oder `scharf`, Migration 002 und die Lesewege
   (Teil B) sind nach `deploy/ausrollen.md` ausgerollt, und der Dienst läuft auf einem Stand mit dem Weg
   `GET /v1/quellen/projekte`. Ohne ihn antwortet das achte Werkzeug mit einem Fehler, obwohl die Probe in Schritt 5
   `ok werkzeuge 8` zeigt; auch die Rauchprobe prüft ihn nicht. Am PC in Git Bash im `<betriebs-checkout>`:
   `ABRECHNUNG_ADRESSE=https://<name-des-mini-pc-im-tailnet>:8176 python -m spaces.abrechnung.deploy.rauchprobe`
   (`python` mit `httpx`, etwa das des äußeren Repos) zeigt nur Zeilen mit `ok`. Fehlt etwas davon, anhalten und zuerst ausrollen. Dieser Schritt liest nur und ändert
   nichts.
2. **Code des Agenten im Betriebs-Checkout prüfen:**
   `Test-Path <betriebs-checkout>\spaces\abrechnung\agent\server.py` zeigt `True`. Zeigt es `False`: anhalten. Das
   Einrichten bewegt den Betriebs-Checkout nicht; ihn und den Gitlink im äußeren Repo nachzuziehen ist ein eigener
   Schritt des Ausrollens mit eigenem Ja. Dieser Schritt liest nur und ändert nichts.
3. **Diesen Schritt führt der Betreiber selbst aus:** Programm-Schlüssel anlegen, auf der Verwaltungsseite des
   Zugangsdienstes (`https://<name-des-mini-pc-im-tailnet>:8173/verwaltung`, als Betreiber angemeldet) in der
   Organisation `<kurzname>`: Name `abrechnung-agent`, ohne Mitglied, Bereiche nur `abrechnung`. Den einmal
   gezeigten Klartext in die Zwischenablage kopieren und in PowerShell in die Datei
   `%LOCALAPPDATA%\VibeMind\geheim\abrechnung-agent.schluessel` legen:
   `$datei = "$env:LOCALAPPDATA\VibeMind\geheim\abrechnung-agent.schluessel"`, dann
   `New-Item -ItemType Directory -Force (Split-Path $datei) | Out-Null`, dann
   `Get-Clipboard | Set-Content -NoNewline -Encoding ascii $datei`. Danach die Datei auf den eigenen Benutzer
   beschränken: `icacls $datei /inheritance:r /grant:r "${env:USERNAME}:(R)"` (mit geschweiften Klammern; ohne sie
   macht PowerShell aus dem Doppelpunkt einen Teil des Namens). Zum Schluss die Zwischenablage leeren
   (`Set-Clipboard -Value ' '`). Das leert nicht den Verlauf der Zwischenablage (Win+V): Den Eintrag dort
   löschen. Ist der Cloud-Abgleich der Zwischenablage an, den Schlüssel nicht über die Zwischenablage kopieren,
   sondern abtippen oder den Abgleich vorher ausschalten. Der Klartext erscheint dabei in keiner Ausgabe; die Datei
   liegt nie im Repo.
4. **Eigenes Ja des Betreibers:** Root-`.env` des äußeren Repos ergänzen. Vorher die Sicherung:
   `Copy-Item .env .env.vor-abrechnung-agent`. Dann mit einem Editor je eine Zeile ohne Anführungszeichen eintragen:
   `ABRECHNUNG_AGENT_URL=https://<name-des-mini-pc-im-tailnet>:8176` und
   `ABRECHNUNG_AGENT_SCHLUESSEL_DATEI=<pfad-der-datei>`, nur wenn der Mini-PC ein eigenes Zertifikat zeigt auch
   `ABRECHNUNG_AGENT_CA_DATEI=<pfad>` (eine PEM-Datei). Hinter der letzten Zeile steht ein Zeilenende. Der Schlüssel
   selbst kommt nicht in die `.env`.
5. **Probe des Agenten:**
   `.venv\Scripts\python.exe scripts\mcp_mit_env.py --env ABRECHNUNG_AGENT_URL --env ABRECHNUNG_AGENT_SCHLUESSEL_DATEI --env ABRECHNUNG_AGENT_CA_DATEI --set PYTHONPATH=<betriebs-checkout> -- -m spaces.abrechnung.agent.probe`
   zeigt drei Zeilen: `ok ich agent`, `ok werkzeuge 8`, `ok preisliste`. Steht dort `FEHLER <schritt>: <Text>`,
   anhalten und den Text lesen; bei `FEHLER ich` gehört der Schlüssel keinem Agenten oder die Datei fehlt. Die Probe
   fragt nur `GET /v1/ich` und `GET /v1/preisliste`. Dieser Schritt liest nur und ändert nichts.
6. **Starter prüfen:** `.venv\Scripts\python.exe scripts\agent_wrapper_erzeugen.py --pruefen` zeigt `ok`, und
   `Test-Path scripts\agents\abrechnung.cmd, config\claude_mcp\abrechnung.json` zeigt zweimal `True`. Sonst
   anhalten: Der Stand des äußeren Repos kennt den Agenten noch nicht. Dieser Schritt liest nur und ändert nichts.
7. **Eigenes Ja des Betreibers:** OpenFang-Agent anlegen. Zuerst prüfen, dass es noch keinen gibt (Befehl wie in
   Schritt 8; nennt er `abrechnung` schon, anhalten). Dann die Vorlage mit ersetztem Pfad ablegen:
   `$ziel = "$env:USERPROFILE\.openfang\agents\abrechnung\agent.toml"`,
   `New-Item -ItemType Directory -Force (Split-Path $ziel) | Out-Null`,
   `$inhalt = [IO.File]::ReadAllText("<betriebs-checkout>\spaces\abrechnung\agent\openfang-agent.beispiel.toml").Replace('<PFAD-ZUM-AEUSSEREN-REPO>', '<pfad-mit-schraegstrichen>')`
   (`<pfad-mit-schraegstrichen>` ist `<PFAD-ZUM-AEUSSEREN-REPO>` mit `/` statt `\`), `[IO.File]::WriteAllText($ziel, $inhalt)` (UTF-8
   ohne BOM). Den Schlüssel von OpenFang liest PowerShell in eine Variable, er steht nicht auf der Kommandozeile:
   `$of = ((Get-Content .env | Where-Object { $_ -like 'OPENFANG_API_KEY=*' } | Select-Object -First 1) -replace '^OPENFANG_API_KEY=', '').Trim()`.
   Dann anlegen:
   `Invoke-RestMethod -Method Post -Uri http://127.0.0.1:4200/api/agents -Headers @{ Authorization = "Bearer $of" } -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes((@{ manifest_toml = $inhalt } | ConvertTo-Json -Compress)))`.
   Die Antwort nennt die Kennung des Agenten; sie ist `<agent-id>` für den Rückweg. Kein `PATCH` auf den Agenten: Es
   ersetzt den ganzen Block `[model]` und verwirft die Systemanweisung. Ändern heißt Rückweg (erster Punkt) und neu
   anlegen.
8. **Agent prüfen:** `$of` wie in Schritt 7 lesen, dann
   `Invoke-RestMethod -Uri http://127.0.0.1:4200/api/agents -Headers @{ Authorization = "Bearer $of" } | ConvertTo-Json -Depth 3 | Select-String abrechnung`
   nennt `abrechnung`. Danach `Remove-Variable of`. Dieser Schritt liest nur und ändert nichts.
9. **Eigenes Ja des Betreibers:** (erst nach Aufgabe 8, der Chat-Spalte in der App) die App auf einem Stand mit
   der Chat-Spalte im Reiter „Abrechnung“ neu starten, über die Desktop-Verknüpfung. Läuft die App noch auf einem
   Stand ohne die Spalte, ist ihr Ausrollen ein eigener Schritt mit eigenem Ja. Bis dahin endet die Einrichtung mit
   Schritt 8 und der Probe aus Schritt 5 (`python -m spaces.abrechnung.agent.probe`) als Zwischenprobe.
10. **Eigenes Ja des Betreibers:** (erst nach Aufgabe 8, der Chat-Spalte in der App) (ein Abo-Aufruf) im Reiter
    „Abrechnung“ in der Chat-Spalte fragen: „Lies die Preisliste und nenne die Pakete.“ Erwartet: die Pakete aus der
    Preisliste, und im Verlauf der Abrechnung kein neuer Eintrag (der Agent hat nur gelesen). Bis dahin gelten
    Schritt 8 und die Probe `python -m spaces.abrechnung.agent.probe` (Schritt 5) als Zwischenprobe.

## Rückweg

Von hinten nach vorn, jeder Punkt für sich; ein Punkt, dessen Schritt nie lief, entfällt. `$of` wie in Schritt 7
lesen und danach mit `Remove-Variable of` wieder entfernen.

- **Eigenes Ja des Betreibers:** den Agenten in OpenFang löschen:
  `Invoke-RestMethod -Method Delete -Uri http://127.0.0.1:4200/api/agents/<agent-id> -Headers @{ Authorization = "Bearer $of" }`,
  dann den Vorlage-Ordner entfernen: `Remove-Item -Recurse "$env:USERPROFILE\.openfang\agents\abrechnung"`. Ohne
  das Entfernen legt OpenFang den Agenten beim nächsten Start aus der Vorlage wieder an.
- **Eigenes Ja des Betreibers:** den Programm-Schlüssel `abrechnung-agent` auf der Verwaltungsseite des
  Zugangsdienstes widerrufen. Danach antwortet jedes Werkzeug des Agenten mit „Die Abrechnung lehnt den Schlüssel
  ab.“
- **Eigenes Ja des Betreibers:** die zwei bis drei Zeilen `ABRECHNUNG_AGENT_URL`, `ABRECHNUNG_AGENT_SCHLUESSEL_DATEI`
  und, falls gesetzt, `ABRECHNUNG_AGENT_CA_DATEI` mit einem Editor aus der Root-`.env` nehmen. Die Sicherung
  `.env.vor-abrechnung-agent` nur zurückspielen, wenn sich die `.env` seit Schritt 4 sonst nicht geändert hat.
- **Eigenes Ja des Betreibers:** die Schlüssel-Datei löschen:
  `Remove-Item "$env:LOCALAPPDATA\VibeMind\geheim\abrechnung-agent.schluessel"`.

## Umstellen auf den Verwaltungs-Agenten

Dieser Abschnitt gilt, wenn der Agent `abrechnung` schon mit der früheren Vorlage läuft (Abrechnungs-Agent, sieben
Werkzeuge). Bei einem neuen Einrichten entfällt er, denn Schritt 7 nimmt gleich die neue Vorlage. Als
Verwaltungs-Agent bekommt er eine neue Anleitung und das achte Werkzeug `projekte_auflisten`; Name, Starter,
Programm-Schlüssel und Root-`.env` bleiben. Jeder Schritt läuft nur mit Ja des Betreibers, ebenso jede Aktion des
Rückwegs, und zwar in dieser Reihenfolge. Der Claim von oben gilt auch hier und umfasst dazu den Dienst auf dem
Mini-PC mit seinem Port 8176 und den Betriebs-Checkout am PC. „Schritt 5“ bis „Schritt 8“ meinen die Schritte des
Einrichtens.

Platzhalter dieses Abschnitts:

- `<voriger-commit>`: der Commit, auf dem der `<betriebs-checkout>` vor dem Umstellen steht
  (`git -C <betriebs-checkout> rev-parse HEAD`). Vor dem zweiten Schritt notieren.
- `<alte-vorlage>`: voller Pfad einer Datei außerhalb der Repos für die Vorlage aus `<voriger-commit>`, nur für den
  Rückweg; mit Laufwerk und Schrägstrichen geschrieben, so lesen ihn Git Bash und PowerShell.

Die Schritte:

1. **Eigenes Ja des Betreibers:** zuerst der Dienst: die Abrechnung auf dem Mini-PC auf einen Stand mit dem Weg
   `GET /v1/quellen/projekte` bringen, wie in `deploy/ausrollen.md`, Abschnitt „Teil E: Druck für Sales“, Schritte 1
   bis 3 (Code, Abbild, Container; jeder dort mit eigenem Ja). Erste Voraussetzung: Die Datenbank steht schon auf
   dem Stand des Codes, also mit `db/004_aussteller_abbild.sql`. Fehlt 004, zuerst `deploy/ausrollen.md`, Abschnitt
   „Migration 004“ gehen, denn der neue Stand des Dienstes braucht sie; ist es unklar, anhalten und klären. Der Weg
   selbst braucht keine Migration. Zweite Voraussetzung, aus dem Abschnitt „Stufe 3: Aussteller, Schlüssel und Dienst“ dort:
   Der Zugangsdienst steht schon auf dem Stand mit Firmendaten, und die Firmendaten der anderen Marken sind
   eingetragen. Sonst antwortet der neue Stand auf Drucken und Senden eines Entwurfs mit 503 (Firmendaten nicht
   lesbar) oder 409 (für eine andere Marke keine eingetragen). Ohne den Weg meldet das achte Werkzeug nur einen
   Fehler; darum beginnt der zweite Schritt erst danach.
2. **Eigenes Ja des Betreibers:** dann im selben Schritt der Code des Agenten und die Tabelle des Wächters: den
   Betriebs-Checkout auf den Stand mit acht Werkzeugen bringen und das äußere Repo auf den Stand, in dem
   `AGENT_AUSSTATTUNG` (`scripts/claude_subscription_policy.py`) dieselben acht nennt. Beide Listen müssen gleich
   sein, sonst fehlt dem Agenten das Werkzeug. Danach zeigt die Probe aus Schritt 5 `ok werkzeuge 8`, und der
   Starter besteht die Prüfung aus Schritt 6.
3. **Eigenes Ja des Betreibers:** dann den Agenten in OpenFang neu anlegen, nicht ändern: den alten löschen, samt
   Vorlage-Ordner, wie im ersten Punkt des Rückwegs oben, dann Schritt 7 mit der neuen Vorlage und Schritt 8. Kein
   `PATCH`: Es verwirft die Systemanweisung. Die Antwort nennt eine neue `<agent-id>`; die alte gilt nicht mehr.
   Dieses eine Ja gilt für Löschen und Neuanlegen zusammen, weil es den Agenten dazwischen nicht gibt; der bisherige
   Gesprächsverlauf geht dabei voraussichtlich verloren (in OpenFang nicht geprüft).
4. **Eigenes Ja des Betreibers:** (ein Abo-Aufruf) der erste echte Satz an den neuen Agenten gehört dem Betreiber
   selbst: Er schreibt ihn in der Chat-Spalte der App. Vorher schickt niemand einen Satz, auch nicht zur Probe.

Rückweg der Umstellung:

- **Eigenes Ja des Betreibers:** die alte Vorlage aus dem vorigen Commit ablegen, in Git Bash:
  `git -C <betriebs-checkout> cat-file blob <voriger-commit>:spaces/abrechnung/agent/openfang-agent.beispiel.toml > <alte-vorlage>`.
- **Eigenes Ja des Betreibers:** den neuen Agenten löschen, samt Vorlage-Ordner, wie im ersten Punkt des Rückwegs
  oben.
- **Eigenes Ja des Betreibers:** den Agenten mit der alten Vorlage neu anlegen: Schritt 7, dabei in `ReadAllText` den
  Pfad `<alte-vorlage>` einsetzen. Danach prüfen wie in Schritt 8.

Der Dienst, der Code des Agenten und die Tabelle des Wächters können stehen bleiben: Der neue Weg liest nur, und die
alte Anleitung nennt das achte Werkzeug nicht.

## Nicht geprüft, offene Punkte

- Diese Anleitung ist noch nie gelaufen. Geprüft sind nur ihr Text, die Vorlage und die Probe
  (`tests/test_agent_einrichten.py`); kein OpenFang-Agent wurde angelegt, kein Abo-Aufruf gemacht.
- Die Form der Antworten von `POST` und `GET /api/agents` ist hier nicht festgehalten; Schritt 8 sucht darum nur
  nach dem Namen.
- Läuft OpenFang ohne eigenen Schlüssel, bleibt `$of` leer und der Kopf `Authorization` wirkt nicht; das schadet
  nicht.
