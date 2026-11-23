# Coding-Engine: Bestand und kleinster Weg zur fertigen App

- **Stand:** 23.11.2026. Nur gelesen, nichts gestartet, nichts gebaut, kein Lauf.
- **Quelle:** Submodul `coding-engine`, Stand `3251efa3` (12.09.2026), gelesen im Betriebs-Checkout. Pfade unten
  sind relativ zum Submodul.
- **Markierung:** **[geprüft]** = von dieser Sitzung an der genannten Stelle im Code nachgelesen.
  **[gelesen]** = von einem Lese-Durchgang gemeldet, mit Fundstelle, von mir nicht einzeln nachgeprüft.
  **[offen]** = lässt sich ohne Lauf nicht sagen.

## 1. Kurz gesagt

1. Die Engine hat **zwei getrennte Wege**. Das Gehirn ruft den falschen.
   - Weg A, `POST /api/v1/jobs`: nimmt den Auftrag an, schreibt aber **nie eine Datei auf die Platte**.
   - Weg B, `run_generation.py`: schreibt wirklich Code. Er ist nur über die Oberfläche der Engine erreichbar.
2. Die Engine **kann OpenFang nicht**. Keine Zeile ruft OpenFang auf. Jeder vorhandene Weg zum Modell braucht
   einen Anbieter-Schlüssel oder eine eigene Anmeldung im Container.
3. Für die Code-Erzeugung selbst ist **keiner der neun Dienste unverzichtbar**. Sie halten Oberfläche, Ablage und
   Vorschau.
4. Fertig-Meldungen sind an mehreren Stellen **nicht belastbar**: Erfolg ohne Dateien, bestandene Prüfung ohne
   Prüfwerkzeug.
5. Das Tagesbudget (30 Läufe je Agent) passt nicht zu einer Engine, die je App viele Modellaufrufe macht.

## 2. Wo sie liegt

| Punkt | Befund |
|---|---|
| Ort | Submodul `coding-engine` in vibemind-os, gepinnt auf `3251efa3`. **[geprüft]** |
| Herkunft | `.gitmodules` nennt ein GitHub-Repo; im Betriebs-Checkout zeigt der Remote auf einen lokalen Ordner. **[geprüft]** |
| Umfang | 1048 Python-Dateien unter `src/`, 170 Commits, März bis September 2026. **[geprüft]** |
| Letzte Arbeit am Kern | `src/engine`, `src/api`, `src/mind`: zuletzt 08.09.2026 angefasst. **[geprüft]** |
| Betrieb | Neun Dienste im Stack hinter dem Profil `space-coding`; keiner läuft. Lokal liegt kein Image der Engine, ein Start bräuchte erst einen Build. **[geprüft]** |
| Frühere Ergebnisse | `Data/generated` ist leer. Es gibt keine Spur einer erzeugten App. **[geprüft]** |
| Eigene Anleitung | `CLAUDE.md` nennt `run_society_hybrid.py` und `run_hybrid.py` als Einstieg. Beide Dateien gibt es nicht. **[geprüft]** |

## 3. Was nach dem Start passiert

### Weg A: `POST /api/v1/jobs` (den ruft das Gehirn mit `code.generate`)

| Schritt | Befund | Stelle |
|---|---|---|
| Auftrag anlegen | Legt `Job` und je Anforderung eine `Task` in Postgres an. Funktioniert laut Code. **[gelesen]** | `src/api/routes/jobs.py:66-167`, `src/engine/orchestrator.py:79-153` |
| Einreihen | Schreibt die Aufgaben ohne Abhängigkeit in einen Redis-Strom. **[gelesen]** | `src/engine/task_scheduler.py:248` |
| Worker | Liest denselben Strom, ruft das Modell über den Anthropic-Schlüssel direkt. **[gelesen]** | `workers/agent_worker.py:173`, `src/agents/base_agent.py:94` |
| **Datei schreiben** | **Bruch.** `write_file` hängt die Datei nur an eine Liste im Speicher. `read_file` ist ein Platzhalter. Der Code landet als Text in der Datenbank. **[geprüft]** | `src/agents/base_agent.py:407-441` |
| **Folgeaufgaben** | **Bruch.** `mark_task_completed` wird nirgends aufgerufen. Jede Aufgabe mit Abhängigkeit läuft nie. **[geprüft]** | `src/engine/task_scheduler.py:264` |
| **Zusammenbauen, prüfen, ausliefern** | **Fehlt.** Die Zustände `assembling`, `validating`, `deploying` setzt kein Code. **[geprüft]** | `src/models/job.py:14-25` |
| Ergebnis | `artifacts` ist fest eine leere Liste. **[geprüft]** Der Fortschritt bleibt bei 0 %. **[gelesen]** | `src/engine/orchestrator.py:340-346` |
| Auftrag hängt | Scheitert die letzte Aufgabe, bleibt der Auftrag für immer auf `running`. **[gelesen]** | `workers/agent_worker.py:203-218` |

Das ist der Befund hinter „hat nur einen Start": Der Auftrag wird angenommen und läuft an, aber dieser Weg kann
keine App liefern, auch wenn jedes Modell antwortet.

### Weg B: `run_generation.py` (der echte Erzeuger)

| Schritt | Befund | Stelle |
|---|---|---|
| Auslöser | Nur `POST /api/v1/dashboard/generate` und zwei weitere Routen der Oberfläche starten ihn, als eigenen Prozess. **[geprüft]** | `src/api/routes/dashboard.py:933-958` |
| Eingabe | Ein Projektordner mit `tasks/epic-*-tasks.json`. **[geprüft]** | `run_generation.py:117` |
| Schreiben | `TaskExecutor` startet die Claude-Kommandozeile im Ausgabeordner; die schreibt die Dateien. **[gelesen]** | `mcp_plugins/servers/grpc_host/task_executor.py:323,700` |
| Prüfen | `tsc`, `npm run build`, `vitest`, `playwright`, dazu Nacharbeiten. Braucht Node. **[gelesen]** | `task_executor.py:212-219`, `run_generation.py:283-387` |
| Verbindung zu Weg A | Keine. `jobs.py` und der Worker kennen den Erzeuger nicht. **[geprüft]** | — |

### Wo Unfertiges als fertig gilt

- Fehlt `npx`, meldet die Bauprüfung Erfolg. **[geprüft]** `epic_orchestrator.py:1832-1838`
- Die Kommandozeile gilt als erfolgreich, sobald sie mit 0 endet, auch ohne geschriebene Datei. **[geprüft]**
  `src/autogen/cli_wrapper.py:567`
- Nach einer Reparatur gilt eine Aufgabe ohne neue Prüfung als bestanden. **[gelesen]** `task_executor.py:415-419`
- Ohne Aufgabenliste setzt `run_generation.py` alle Aufgaben auf erledigt. **[gelesen]** `run_generation.py:191`
- Die Planung fällt bei einem Fehler still auf leeren Text zurück. **[gelesen]** `task_executor.py:775-825`

## 4. Wie die Engine das Modell erreicht

Die zentrale Stelle ist `ClaudeCodeTool` (`src/tools/claude_code_tool.py`). Reihenfolge laut Code **[geprüft]**,
Zeilen 1237-1273: Router `openclaude` → Kilo-Kommandozeile → OpenAI/OpenRouter per Schlüssel → Claude-SDK per
Schlüssel → Claude-Kommandozeile.

- **OpenFang kommt nicht vor.** Im ganzen Submodul lesen nur zwei Dateien für Space-Verträge das Wort; kein
  Modellaufruf geht dorthin. **[geprüft]**
- Der Stack setzt `OPENFANG_URL` und `VIBEMIND_CODING_AGENT` für die Engine. Der Code liest beide nicht. Das Profil
  `coding-swe.md` behauptet das Gegenteil. **[geprüft]** für den Code, **[gelesen]** für die Stelle im Profil.
- Voreinstellung ist `llm_backend = "kilo"` (`src/config.py:43`), `config/llm_models.yml` zeigt auf einen
  Anbieter-Schlüssel. **[geprüft]**
- Rund 84 Stellen nutzen die zentrale Stelle. Rund 30 weitere bauen einen eigenen Zugang am zentralen vorbei,
  darunter die Planung im Erzeuger (`task_executor.py:802`) und alle AutoGen-Agenten. **[gelesen]**
- Liegt in der Umgebung des Containers doch ein bezahlter Schlüssel, würde die Engine ihn still benutzen.
  **[offen]**

## 5. Welche Dienste wirklich nötig sind

| Dienst | Für die Erzeugung nötig | Wofür er da ist |
|---|---|---|
| `coding-api` | nur als Auslöser über HTTP | Routen und Oberfläche; der Erzeuger läuft auch ohne ihn von der Kommandozeile |
| `coding-worker` | nein | gehört zu Weg A, der nichts schreibt |
| `coding-postgres` | nein für die Engine; ja, wenn die erzeugte App eine Datenbank braucht (`prisma db push`) | Auftragsbuch der Engine, fällt sonst weich zurück |
| `coding-redis` | nein | Strom für Weg A, Zwischenspeicher |
| `coding-gitea`, `gitea-postgres` | nein | im Code unbenutzt |
| `coding-vscode` | nein | kein Bezug im Code |
| `coding-egress-proxy` | nein im Code | Netzsperre im Stack |
| `coding-frontend` | nein | Oberfläche |

Unverzichtbar sind dagegen drei Dinge, die keine Dienste des Stacks sind: ein Zugang zum Modell, Node auf dem
Rechner des Erzeugers, und ein Ordner, in den geschrieben wird.

## 6. Kleinster Weg zu „es kommt eine fertige App heraus"

Vorgabe: nur Claude-Abo über OpenFang, kein eigener Schlüssel, keine neun Dienste.

**Schritt 1: Erzeuger ohne Stack laufen lassen.** `run_generation.py` als Prozess auf dem Rechner, ohne
Container. Datenbank und Redis sind dafür nicht nötig. So sieht man zum ersten Mal, was Weg B wirklich liefert.

**Schritt 2: OpenFang als Zugang einbauen.** Ein neuer Zweig in `ClaudeCodeTool`, vor allen anderen, nach dem
Muster des Router-Zweigs. Dazu ein Schalter, der jeden Rückfall auf einen Schlüssel verbietet. Die Planung im
Erzeuger (`task_executor.py:802`) auf die zentrale Stelle umstellen. Die übrigen rund 30 Sonderzugänge braucht
der Erzeuger für einen ersten Lauf nicht.

**Schritt 3: Ehrliche Fertig-Meldung.** Erfolg nur, wenn Dateien im Ausgabeordner liegen. Fehlendes
Prüfwerkzeug heißt „nicht geprüft", nicht „bestanden". Kein pauschales „erledigt".

**Schritt 4: Den richtigen Weg anschließen.** Entweder startet `POST /api/v1/jobs` den Erzeuger, oder das
Gehirn ruft den Erzeuger über den Auftrag dieses Space. Weg A (Worker, Redis-Strom) wird nicht repariert.

**Schritt 5: Eingabe.** Aus Entwurf `vibemind.entwurf/1` die Datei `tasks/epic-*-tasks.json` bauen. Die
Arbeitspakete von Software-Design passen der Form nach auf die Epics.

### Was vorher geklärt sein muss

- **Budget.** Ein Lauf von Weg B macht je Aufgabe mindestens einen Modellaufruf, dazu Planung und Reparaturen.
  Eine kleine App braucht damit eher 30 bis 100 Läufe als 3. Mit 30 je Tag und Agent kommt keine App heraus.
  Das kann nur Felix anheben. **[offen]**, die Zahl ist geschätzt, nicht gemessen.
- **Wer schreibt die Dateien.** Heute schreibt die Claude-Kommandozeile im Ausgabeordner. Über OpenFang schreibt
  `brain-coder` auf dem Rechner. Engine und Agent müssen denselben Ordner sehen; das spricht gegen den Container.
- **Ob Weg B je eine fertige App geliefert hat.** Kein Ergebnis liegt vor. **[offen]**

## 7. Was von der Pipeline dieses Space bleibt

`spaces/coding/pipeline.py` wird die Hülle um den Erzeuger, nicht sein Ersatz:

| Teil der Pipeline | Rolle mit Engine |
|---|---|
| Auftrag, Liste, Stand, Ergebnis, Abbrechen | bleiben; das ist das Auftragsbuch, das Weg A nicht ehrlich führt |
| Stufen | `annahme` → `plan` (Aufgaben aus dem Entwurf) → `bau` (Erzeuger) → `pruefung` (Bau und Tests) → `abschluss` |
| Wurzelprüfung | gilt für den Ausgabeordner der Engine |
| Dateien auf der Platte nachprüfen | ersetzt die weichen Fertig-Meldungen aus Abschnitt 3 |
| Entwurf `vibemind.entwurf/1` | Quelle für `tasks/epic-*-tasks.json` |

Nichts davon ist in Richtung Engine verdrahtet.

## 8. Nicht geprüft

- Ob das Image `davefelix-coding-engine-api` denselben Code enthält wie das Submodul.
- Ob die Claude-Kommandozeile im Erzeuger eine vollständige App schreibt.
- Wie viele Modellaufrufe ein Lauf wirklich macht.
- Der Weg über `run_engine.py` (lokales Modell über Ollama und Minibook) und `run_pipeline.py`.
