# Project Space: die entstehende App testet und repariert sich selbst

Stand 30.11.2026. Vom Betreiber freigegeben am 30.11.2026.

## Absicht

Der Betreiber will bei einer App aus dem Project Space nur noch der letzte End-zu-End-Tester sein.
Alles davor soll ohne ihn laufen: Die App wird gebaut, geprüft und benutzt. Gefundene Fehler werden
repariert, und erst am Ende kommt eine Meldung: „fertig zum Testen“ oder „endgültig gescheitert“.

Heute bleibt ein Lauf, der die Abnahme nicht besteht, still auf `fehlgeschlagen` stehen. Fehler der
laufenden App, etwa aus der Browser-Konsole oder Abstürze, sieht niemand. Nachbessern kann nur der
Betreiber selbst über den Vibe-Coder.

## Ziele

1. **Ein Agent benutzt die App wie ein Mensch.** Er klickt sich durch alle Funktionen, die der Auftrag
   und seine Arbeitspakete verlangen, und gibt je Funktion einen Befund ab: bestanden oder nicht, die
   Schritte, einen Screenshot und den Fehler.
2. **Die Fehler gehen in eine Reparaturschleife.** Gesammelt werden die roten Regeln der Abnahme, die
   roten Funktionen aus dem Befund und die Konsolen- und Netzwerkfehler. Daraus entsteht ein
   Fehlerbericht. Ein Agent bessert nach, als Commit, der sich zurücknehmen lässt. Danach wird neu
   geprüft. Höchstens **3 Reparaturrunden** je Lauf.
3. **Der Lauf meldet sich am Ende von selbst**, genau einmal: grün mit „fertig zum Testen“, oder nach
   der dritten Runde noch rot mit „endgültig gescheitert“ und den offenen Punkten.
4. **Alles ist sichtbar.** In der Live-Vorschau sieht man den Agenten klicken. Auf der Seite steht ein
   Prüfprotokoll mit Runde, Funktion, Ergebnis, Screenshot und Fehler.

## Nicht-Ziele

- Mehrere bauende Agenten gleichzeitig, also Rollen und Parallelität beim Bau. Das ist ein eigenes
  Vorhaben.
- Electron- und Mobil-Apps. Zuerst nur Web-Apps, die in der Sandbox im Browser laufen.
- Die App ausrollen oder veröffentlichen.
- Den End-zu-End-Test des Betreibers ersetzen. Er bleibt die letzte Instanz.

## Anti-Ziele

Das gilt als Fehlschlag, auch wenn es technisch läuft:

- **Eine Schleife, die das Abo leer brennt.** Die Grenzen unten sind hart, nicht nur Richtwerte.
- **„Bestanden“ ohne Beleg.** Jede bestandene Funktion braucht die Schritte und einen Screenshot. Ein
  Befund ohne Belege gilt als rot.
- **Ein Test-Agent, der mehr kann als die App bedienen.** Er darf keine Shell benutzen, keine fremden
  Seiten aufrufen und keine Nachrichten verschicken.
- **Vermischung mit anderen Bereichen.** Das OpenClaw des Sales und dessen WhatsApp-Kanal bleiben
  unberührt.

## Rahmenbedingungen

- **Abo-Aufrufe:** Erprobungsläufe mit Abo-Aufrufen brauchen die Freigabe des Betreibers in der Sitzung.
- **VM:**
  - Etwa 6,5 GB sind frei, gemessen am 30.11. Die Sandbox hat eine harte Grenze von 1,5 GB.
  - Dazu kommen höchstens etwa 1,2 GB: OpenClaw mit 1 GB Grenze und der Browser-MCP mit 256 MB Grenze.
    Zum Vergleich: Andere OpenClaw-Container auf der VM brauchen 0,3 bis 0,9 GB.
  - Jede Änderung auf der VM braucht einen Claim und das Ja des Betreibers.
- **Ports:** nur an 127.0.0.1 der VM, wie die Sandbox heute. Der Fernsteuer-Port des Browsers (CDP)
  wird nie veröffentlicht.
- **Engine:** Das Sandbox-Image (`coding-engine/infra/docker/`) liegt im Submodul. Eine Änderung dort
  ist ein eigener Zweig der Engine. Den Pin verschiebt die Koordination.
- **Öffentliche Repos:** vibemind-os und coding-engine sind öffentlich. Keine Rechnernamen, Adressen,
  Schlüssel und echten Titel.

## Wege, die erwogen wurden

| Weg | Was | Abwägung |
|---|---|---|
| A | Browser-Plugin von OpenClaw | Nirgends erprobt, auch im Sales aus. Braucht das große Image mit Browser. Man sieht nicht live zu. **Verworfen.** |
| **B** | **OpenClaw als Kopf, Playwright-Agent der Engine als Hand (MCP-Server), Playwright hängt sich per CDP an den Browser der Sandbox** | Folgt dem Muster des Sales (Agent plus MCP plus fester Funktionsaufruf). Man sieht live zu. Konsolen- und Netzwerklogs gibt es gratis dazu. Braucht eine kleine Änderung am Sandbox-Image. **Gewählt** (Betreiber, 30.11.). |
| C | Wie B, aber mit eigenem unsichtbarem Browser im MCP-Container | Ersatz, falls CDP in die Sandbox nicht geht. Man sieht dann nur Screenshots. |

Ein Weg ohne OpenClaw, etwa nur der Playwright-Agent mit Claude CLI, wurde nicht weiter verfolgt. Der
Betreiber will OpenClaw „wie beim Sales“.

## Wie es gebaut wird

### 1. Sandbox: Browser fernsteuerbar machen

- Heute startet `sandbox-entrypoint.sh` Chromium im Kiosk-Modus auf `:99` ohne Fernsteuer-Port.
- Neu: `--remote-debugging-port=9222`, nur an 127.0.0.1 im Container. Das gilt an allen Stellen, an
  denen das Skript Chromium startet, auch für den Neustart nach `pkill`.
- Auf welche Adresse Chromium den Port legt, bestimmt Chromium selbst; im sichtbaren Modus ist das
  127.0.0.1. Deshalb reicht ein Weiterleiter ihn nur ins interne Netz `coding-pruefung` weiter
  (siehe 7). Der Port wird nie veröffentlicht.

### 2. Browser-MCP: der Playwright-Agent als Hand

- **Herkunft:** Er wird aus `coding-engine/mcp_plugins/servers/grpc_host/agents/playwright_agent.py`
  übernommen. Er bekommt `connect_over_cdp("http://127.0.0.1:9222")` statt `launch()` und nimmt die
  vorhandene Seite des Kiosk-Fensters.
- **Container:** Er läuft als eigener Container im internen Netz `coding-pruefung` (siehe 7). Dort
  erreicht er den weitergereichten Port 9222 und die App der Sandbox, ohne dass ein Port nach außen
  geht.
- **Grenzen:** Speichergrenze 256 MB. Er bringt keinen Browser mit, nur das Python-Paket Playwright.
- **Werkzeuge,** sonst keine:

  | Werkzeug | Zweck |
  |---|---|
  | `oeffnen(pfad)` | Seite öffnen, nur Pfade unter dem Ursprung der App |
  | `klicken(selektor)` | klicken |
  | `tippen(selektor, text)` | Text eingeben |
  | `text(selektor)` | Text lesen |
  | `warten(selektor, s)` | warten |
  | `screenshot()` | Screenshot, landet unter dem Lauf-Ordner, siehe 4 |
  | `konsole()` | Konsolenmeldungen seit dem letzten Aufruf |
  | `netz()` | fehlgeschlagene Anfragen und Status ≥ 400 seit dem letzten Aufruf |
  | `seite()` | Adresse, Titel und eine gekürzte Textfassung der sichtbaren Seite, damit der Agent sich orientiert |
  | `befund_abgeben(befund)` | Befund speichern, der Dienst holt ihn ab (siehe 7) |

- **Sperren:** `evaluate` mit beliebigem JavaScript fällt weg. Fremde Ursprünge werden abgelehnt.

### 3. Eigenes OpenClaw für Coding (`coding-claw`)

- **Aufbau:** wie `sales-claw`, aber ein eigener Container auf der VM. Schlankes Image, Gateway nur
  an 127.0.0.1, Speichergrenze 1 GB.
- **Agent `app-tester`:**
  - Werkzeuge: nur die des Browser-MCP aus 2. Alles andere ist mit `deny` gesperrt.
  - Ergebnis: Er gibt es über das Werkzeug `befund_abgeben` zurück (siehe 7).
  - Aufruf: Er wird wie im Sales über das Gateway gestartet: Agent-Prüfung vorab (fehlt er, wird
    nicht aufgerufen) und Sitzungsschlüssel `agent:app-tester:<lauf>`. Anders als dort gibt es aber
    keinen erzwungenen Funktionsaufruf (siehe 7).
- **Modell:** das Abo-Modell (Sonnet), ohne freies Ersatzmodell. Der Inhalt der App geht nicht an
  fremde Modelle.
- **Grenzen je Testlauf:** höchstens 40 Werkzeugaufrufe und 10 Minuten. Danach gilt der Befund als
  „unvollständig“, also rot.
- **Eingabe:** Auftragstext, Arbeitspakete, Ursprung der App, und ab Runde 2 die Funktionen, die zuvor
  rot waren.
- **`befund_abgeben`:**
  ```json
  {"funktionen": [{"name": "...", "ergebnis": "bestanden|rot|nicht_gefunden",
                   "schritte": ["..."], "screenshot": "...", "fehler": "..."}],
   "konsole": ["..."], "netz": ["..."], "gesamt": "gruen|rot"}
  ```

### 4. Ablauf im Dienst (Aufsicht)

```
Engine fertig ─► Abnahme ─┬─ grün ─► Sandbox mit dem Lauf ─► app-tester ─► Befund
                          └─ rot ──────────────────────────────────────────┐
Befund grün und Abnahme grün ─► Meldung „fertig zum Testen“                 │
sonst ─► Fehlerbericht ─► Reparatur (vibe.zug) ─► Runde+1 ─► Abnahme ◄──────┘
Runde > 3 ─► Meldung „endgültig gescheitert“
```

- **Reparatur:** über den vorhandenen Vibe-Coder (`vibe.zug`). Statt eines Satzes des Betreibers geht
  der Fehlerbericht hinein. Jede Änderung ist ein Commit, der sich zurücknehmen lässt. Befehle laufen
  nur in der Sandbox.
- **Fehlerbericht:** Er ist kurz und benennt nur Belegtes: rote Abnahme-Regel mit Ausgabe, rote
  Funktion mit Schritten und Fehler, Konsolen- und Netzfehler. Er hat eine Längengrenze.
- **Ablage:** Runden, Befunde und Screenshots liegen im Lauf-Ordner unter `pruefung/`. Der Auftrag
  bekommt das Feld `pruefung` mit `runde`, `zustand` und Verweis.
- **Neue Zustände:** `in_pruefung`, `in_reparatur`, `fertig_zum_testen`. `fehlgeschlagen` heißt
  künftig: nach Runde 3 noch rot.
- **Schalter:** Ohne ihn läuft alles wie heute. Ohne `CODING_AUTOTEST_AN` gibt es keine Schleife und
  keinen Abo-Aufruf.

### 5. Meldung

- **Weg:** eine Nachricht aufs Handy, höchstens eine je Lauf, am Ende. Freigegeben vom Betreiber am
  30.11.; über welchen Kanal, steht unten.
- **Inhalt:** Titel des Auftrags, Ergebnis, Zahl der Runden, die offenen Punkte (höchstens 5) und ein
  Hinweis auf die Seite.
- **Kanal (Betreiber, 30.11.):** keine eigene WhatsApp-Kopplung und nicht der Kanal des Sales.
  - Die Meldung geht über den Ereignisweg der App (`pipeline._melde`, heute vorbereitet, aber nicht
    angeschlossen) an die VibeMind-App. Die leitet sie aufs Handy weiter.
  - Den Coding-Teil baut dieses Vorhaben: das Ereignis mit Ergebnis, Runden und offenen Punkten.
  - Die Weiterleitung in der VibeMind-App ist ein Vorschlag an die Koordination. Bis sie steht, ist
    die Meldung auf der Seite und im Ereignisweg sichtbar.
- **Abo-Zugang von `coding-claw` (Betreiber, 30.11.):**
  - Er bekommt einen eigenen Abo-Token, getrennt vom Sales. So lassen sich die Aufrufe getrennt
    zählen und getrennt sperren.
  - Der Betreiber legt den Token selbst ab. Code und Sitzungen kennen nur den Namen der Variable,
    nie den Wert.

### 6. Seite

- **Neuer Reiter „Prüfung“** in der Auftragsansicht:
  - Runden als Zeitleiste.
  - Je Runde die Funktionen mit ✓ oder ✗, Screenshot zum Aufklappen, Konsolen- und Netzfehler.
  - Was die Reparatur geändert hat, als Commit mit Rücknahme-Knopf wie im Vibe-Coder.
- **Zusammenfassung:** zeigt den neuen Zustand, etwa „Prüfung, Runde 2 von 3“.
- **Live-Vorschau:** Während `in_pruefung` zeigt sie den Agenten beim Klicken. Der Betreiber sieht
  nur zu; Eingaben dort stören den Test. Dazu steht ein Hinweis an der Karte.

### 7. Festlegungen nach der Prüfung des Entwurfs (Vorschläge, korrigierbar)

- **Nur mit der Sandbox auf der VM.** Ist `CODING_VORSCHAU_VM` nicht gesetzt, gibt es keinen
  Autotest. Die Seite sagt das, und der Lauf meldet sich wie heute.
- **Netz:** Es gibt ein eigenes internes Docker-Netz `coding-pruefung` ohne Ausgang nach außen. Darin
  hängen die Sandbox, der Browser-MCP und `coding-claw`.
  - Weil Chromium im sichtbaren Modus nur an 127.0.0.1 lauscht, reicht in der Sandbox ein kleiner
    Weiterleiter den Port 9222 nur in dieses Netz weiter, zum Beispiel socat. Das gehört zur
    Image-Änderung aus 1.
  - Der Browser-MCP ist damit ein eigener Container im Netz, nicht `--network container:`.
    `coding-claw` erreicht ihn über seinen Namen.
  - *Nachtrag nach Gesamtreview 30.11.:* `coding-claw` hängt nicht in `coding-pruefung`, sondern erreicht
    die Hand über das Compose-Netz. In `coding-pruefung` liegen nur Sandbox und Hand (die Hand muss das CDP
    der Sandbox anwählen). Zusätzlich verlangt der MCP-Endpunkt der Hand einen Bearer-Schlüssel
    (`CODING_PRUEFHAND_SCHLUESSEL`, nur in der `.env` der VM, von `saat.sh` in die Config gesät), damit die
    App unter Test den Befund nicht selbst abgeben kann. Je Lauf setzt die Marke `/pruefung/.neu` die Hand zurück.
  - Kein Port wird an der VM veröffentlicht, außer dem Gateway an 127.0.0.1. Der Dienst am PC ruft
    es über den vorhandenen ssh-Tunnel auf, mit einer weiteren `-L`-Weiterleitung.
- **Befund:** `befund_abgeben` ist ein Werkzeug des Browser-MCP, kein erzwungener Funktionsaufruf.
  - Der Agent wird ohne `tool_choice` aufgerufen.
  - Der MCP zählt die Werkzeugaufrufe und lehnt nach 40 ab. Er speichert den Befund, und der Dienst
    holt ihn danach ab.
  - Kommt nach 10 Minuten kein Befund, gilt er als „unvollständig“, also rot.
- **Ablage:** Screenshots liegen in einem eigenen Volume `project-space-pruefung`, nicht im Ordner
  der App. Der Dienst holt Befund und Screenshots per `docker cp` in den Lauf-Ordner am PC, so wie
  das Spiegeln heute, nur in die andere Richtung.
- **Sandbox belegt:**
  - Zeigt die Sandbox gerade einen anderen Lauf, wartet der Autotest in einer Schlange. Er übernimmt
    sie nie.
  - Liegt der freie Speicher unter der Grenze der Koordination, wartet er ebenfalls.
  - Nach 30 Minuten Warten meldet sich der Lauf als „nicht geprüft“.
- **Was in die Schleife geht:** nur echte Fehler der App, also rote Abnahme-Regeln und rote
  Befunde. Ein Infrastrukturfehler der Abnahme (`kaputt`) oder ein Engine-Lauf, der schon vor der
  Abnahme scheitert, wird nicht repariert, sondern sofort gemeldet.
- **Grenzen der Reparatur:**
  - Reparaturen brauchen nur `CODING_AUTOTEST_AN`. `CODING_VIBE_AN` bleibt der Schalter für den Chat
    des Betreibers.
  - Reparaturen zählen gegen die Tagesgrenze des Vibe-Coders. Dazu kommt eine Tagesgrenze für
    Testläufe, `CODING_AUTOTEST_TAGESGRENZE`, Vorgabe 10.
  - Ist eine Grenze erreicht, endet der Lauf als „gescheitert, Grenze erreicht“.

## Abschnitte zum Bauen

0. **Wegwerf-Versuch, eigene Freigabe.** In einer laufenden Sandbox ein zweites Chromium mit CDP per
   `docker exec` starten, noch ohne Image-Änderung. Der Playwright-Agent hängt sich an, und ein
   OpenClaw-Agent gibt für eine fertige App einen Befund ab. Damit wird geklärt, ob der Kopf mit der
   Hand zurechtkommt.
1. Sandbox-Image mit CDP (Zweig der Engine).
2. Browser-MCP.
3. `coding-claw` mit `app-tester`.
4. Schleife in der Aufsicht.
5. Meldung.
6. Seite.

Jeder Abschnitt hat eigene Tests. Die Schleife wird ohne Abo mit einem nachgemachten Tester und einer
nachgemachten Reparatur getestet.

## Dem Bauenden überlassen

- Wo der Browser-MCP im Repo liegt (Vorschlag: `spaces/coding/pruefhand/`) und sein Docker-Image.
- Die genaue Form des Fehlerberichts und der Text der Meldung.
- Wie die Zeitleiste auf der Seite aussieht, im bestehenden Stil der Seite.
