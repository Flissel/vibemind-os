# Coding-Engine: Analyse für das Gespräch mit dem Nutzer

Stand 23.11.2026, Engine-Zweig `cc/space-coding` (Kopf `bc7fd87`). Nur gelesen: nichts gelöscht, nichts umgebaut,
kein Lauf. Vorlage zum Bereden, keine Entscheidung.

**Messweg.** Statischer Importgraph über alle 1.778 Python-Dateien (AST, auch Importe in Funktionen, relative Importe,
`sys.path`-Ordnerimporte, `importlib`-Aufrufe und Zeichenketten, die wie Modulpfade aussehen, z. B. das
Agenten-Register der SoM-Brücke). Dazu Verweise aus Docker-, Compose-, Shell-, YAML-, TOML- und JSON-Dateien. Zeilen sind
Zeilenumbrüche je Datei aus `git ls-files`. Der Graph schätzt Benutzung eher zu hoch, nie zu niedrig: Was hier tot heißt,
hat keinen gefundenen Verweis.

**Der belegte Weg** (Lauf `probe4`, 23.11.: Entwurf mit drei Paketen → `brain-coder` über OpenFang → 15/15 Tests):
`run_generation.py --no-som --no-loop --skip-task-gen` mit `LLM_BACKEND=openfang` → `EpicOrchestrator`
(`mcp_plugins/servers/grpc_host/epic_orchestrator.py`) → `TaskExecutor` (`task_executor.py`) →
`ClaudeCodeTool._execute_via_openfang` (`src/tools/claude_code_tool.py`) → OpenFang `127.0.0.1:4200`.

## 1. Gesamtzahlen

| Menge | Dateien | Zeilen | Anteil am Code ohne Tests |
|---|---:|---:|---:|
| Alles im Repo (git) | 2.245 | 729.542 | |
| Python | 1.778 | 606.835 | |
| davon Tests | 457 | 127.278 | |
| **Python ohne Tests** | **1.321** | **479.557** | 100 % |
| Kern des belegten Wegs (auf Modulebene geladen) | 21 | 17.818 | **3,7 %** |
| Von `run_generation` statisch erreichbar, auch hinter abgeschalteten Schaltern | 154 | 98.386 | 20,5 % |
| Von irgendeinem echten Einstieg erreichbar (21 Einstiege: Wurzelskripte, `src/api/main.py`, CLI, Worker, Konfig-Verweise) | 269 | 138.418 | 28,9 % |
| (a) nie importiert, kein Einstieg, kein Konfig-Verweis | 121 | 34.044 | 7,1 % |
| (b1) nur von Tests erreicht | 677 | 200.121 | 41,7 % |
| (b2) nur von anderem totem Code erreicht | 254 | 106.974 | 22,3 % |
| **(a) + (b) zusammen** | **1.052** | **341.139** | **71,1 %** |

Dazu kommt (c): Von den 98.386 erreichbaren Zeilen liegt der größte Teil hinter Schaltern, die im belegten Betrieb aus
sind (Abschnitt 3). Wenn man (c) mitzählt, sind über 90 % des Python-Codes im heutigen Betrieb nicht in Gebrauch.

Nicht in Python: `dashboard-app` (Electron, 115 Dateien, 50.662 Zeilen), `web-app/front` (Vite), `docs` (11.455 Zeilen),
`.claude/skills` (10.346 Zeilen). Keiner dieser Teile liegt auf dem belegten Weg.

Unsicher: 740 Module (262.121 Zeilen) haben einen eigenen `if __name__ == "__main__"`-Block. Fast alle sind
Vorführ- oder Selbsttests in Bibliotheksmodulen. Ich zähle sie nicht als Einstieg, darum stehen sie in (a) oder (b).
Wer eines davon von Hand startet, findet es lebendig.

## 2. Landkarte

„Belegt“ heißt: auf dem Weg von `probe4` geladen und benutzt, gezeigt am Aufrufweg, nicht am Namen.

| Ordner | Zweck | Dateien | Zeilen | Belegt | Anmerkung |
|---|---|---:|---:|---|---|
| `src/services` | 668 von Vorlage erzeugte Speicher-Stubs (`pipeline_*` 357, `agent_*` 311, aus `gen_phase.py`) und 56 echte Dienste | 722 | 209.251 | nein | 552 Dateien nur von Tests erreicht. 8 Dienste (Fungus, Qdrant-Suche, Supermemory) sind erreichbar, im OpenFang-Betrieb aber aus |
| `mcp_plugins/servers/grpc_host` | EpicOrchestrator, TaskExecutor, Aufgaben-Erzeuger, Parser, SoM-Brücke | 72 | 41.716 | **ja, Kern** | 7 Module (≈9.000 Zeilen) sind belegt. Darin 10 nie importierte und 20 nur von totem Code erreichte Module |
| `mcp_plugins/servers` (übrige 28) | je ein AutoGen-Werkzeug-Adapter (Dateisystem, Playwright, Docker, Redis …) | 93 | ≈23.850 | nein | 7× `agent.py.backup`, 3× `agent_new.py`. Nur `automation_ui_bridge.py` und `nemoclaw_bridge.py` werden geladen, beide hinter Schaltern aus |
| `src/agents` | 51 Unterklassen von `AutonomousAgent` (Society of Mind) | 88 | 55.841 | nein | 32 Module sind über das Register der SoM-Brücke erreichbar. `--no-som` schaltet sie ab |
| `src/mind` | EventBus, SharedState, Konvergenz-Orchestrator | 19 | 18.609 | nein | nur über die SoM-Brücke |
| `src/engine` | HybridPipeline, Slicer, Merger, MasterOrchestrator (Minibook/Ollama), alte Job-Queue | 58 | 22.541 | nein | Die Einstiege `run_hybrid.py` und `run_society_hybrid.py` sind seit 15.03. gelöscht |
| `src/tools` | Claude-Code-Werkzeug, OpenFang-Schalter, Sandbox, Deploy, Ollama, Kilo | 31 | 19.668 | **ja, 2 Dateien** | `claude_code_tool.py` (2.690) und `openfang_only.py` (25) |
| `src/autogen` | CLI-Wrapper (Claude/Kilo), TaskEnricher, ContextInjector, alte AutoGen-0.2-Agenten | 9 | 6.479 | **ja, 3 Dateien** | TaskEnricher und ContextInjector laufen immer. `cli_wrapper` wird geladen, aber nicht benutzt |
| `src/api` | FastAPI: alte Job-API, Dashboard-Routen (allein 5.419 Zeilen), Vision, Colony | 26 | 12.870 | nein | Die Job-API `POST /api/v1/jobs` schreibt nie Dateien (Abschnitt 3) |
| `src/teams` | EventFixTeam (AutoGen) | 14 | 9.108 | nein | nur Tests und tote Skripte |
| `src/colony`, `cell_cli`, `infra/control_server` | Kubernetes-„Zellen“, CLI dazu, Vorschau-Server | 20 | 9.866 | nein | nie in eine Erzeugung eingebunden |
| `src/security` | Prompt-Injection, Lieferkette, Vault | 4 | 3.484 | nein | nur Tests. Laut CLAUDE.md „geplant, nicht aktiv“ |
| `src/validators`, `src/monitoring`, `src/scaffolding`, `src/models`, `src/registry`, `src/mcp`, `src/skills`, `src/utils`, sonstige | Prüfer, Überwachung, Gerüst, DB-Modelle, Dokument-Register, Planer, Skills | 64 | ≈24.000 | teilweise | Belegt geladen: `skill.py`, `complexity_detector`, `token_estimator`, `cli_tracker`, `src/config.py`, Dokument-Register (lokal) |
| `web-app/backend-app` | eigenes FastAPI-Projekt | 92 | 19.034 | nein | **Doppelt abgelegt**: 56 von 57 Dateien unter `app/` sind byteweise gleich mit den Ordnern daneben |
| `web-app/front`, `dashboard-app` | zwei Oberflächen, beide auf Port 8000 | 220 | ≈70.000 | nein | Der Project Space hat eine eigene Seite |
| `tests` und `test_*.py` in der Wurzel | Tests | 457 | 127.278 | nur `tests/tools/test_openfang_backend.py` | Ein Teil scheitert schon beim Sammeln an fehlenden Modulen |
| Wurzelskripte | `run_generation` (belegt), `run_engine`, `run_pipeline`, `gen_phase`, `gen_agents`, `run_clean`, `check_compile_all` | 8 | 2.479 | 1 von 8 | |

## 3. Toter Code in drei Klassen

> **Berichtigung 25.11.2026:** Die Einstufung als „tot“ in diesem Abschnitt und in Abschnitt 6 stimmt für
> `web-app`, `dashboard-app`, `src/api`/`workers`, die SoM-Brücke, `src/mind` und `src/agents` nicht. Diese Teile
> werden benutzt (VNC-Ansicht beim Bauen, Vibe-Coder, Frontend der Engine). Die Löschung ist zurückgenommen,
> siehe `TOTER_CODE.md`.

**(a) Nie importiert:** 121 Module, 34.044 Zeilen. Die größten Blöcke:

| Block | Zeilen | Beleg |
|---|---:|---|
| `web-app/backend-app` (die doppelte Hälfte) | 10.809 | kein Import, byteweise Kopie von `app/` |
| `mcp_plugins/servers/*` (Backups, `agent_new.py`, alte Server) | 8.522 | kein Import, kein Eintrag in `servers.json` |
| `src/agents` (9 Klassen, z. B. DevContainer) | 4.765 | weder im SoM-Register noch in einem Import |
| `src/tools` (u. a. `kilo_code_tool.py`, doppelt zu `kilo_cli_wrapper`) | 2.591 | kein Import |
| `src/engine` (12 Module) | 1.840 | kein Import |

**(b) Nur von Tests oder nur von totem Code benutzt:** 931 Module, 307.095 Zeilen. Davon `src/services` allein
199.764 Zeilen (Stubs: Jede Datei hat ihren eigenen Test, kein Produktivcode ruft sie). Dazu `src/agents` 24.585,
`src/teams` 9.108, `src/mind` 7.114, `src/security` 3.484, `src/scaffolding` 2.488 und `src/monitoring` 2.417.

**(c) Erreichbar, aber hinter Schaltern, die im Betrieb aus sind oder auf fehlende Dienste zeigen:**

| Block | Schalter | Im OpenFang-Betrieb | ≈Zeilen |
|---|---|---|---:|
| SoM-Brücke mit Agenten, EventBus, Docker-Sandbox, VNC | `run_generation.py:112-117`, `epic_orchestrator.py:272` | aus | ≈34.500 |
| Konvergenzschleife und E2E-Auslöser (Automation-UI auf :8007) | `epic_orchestrator.py:370` | aus | ≈200 |
| AutoGen-Orchestrator (EventFixOrchestrator) | `epic_orchestrator.py:197` | aus. **Ohne OpenFang, nur mit `--no-som`, ist er an** (`society_defaults.json:90`) | ≈2.000 |
| Kontext-Lader: Supermemory, Fungus/Qdrant/HF-Embeddings, Redis | `claude_code_tool.py:348/443/780` | aus (seit 23.11.) | ≈3.400 |
| Weitere Modellwege: Router, Kilo, OpenRouter, Agent-SDK, Claude-CLI | `claude_code_tool.py:356-428, 1273` | aus. `cli_wrapper` wird trotzdem geladen | ≈4.000 |
| Live-DB-Sync (Postgres oder POST an :8000), NemoClaw-Browserprüfung, `npx tsc` zwischen Epics, Anthropic-Planung | `epic_orchestrator.py:206/1859`, `task_executor.py:553/619/820` | aus | ≈1.300 |
| Auto-Fix zwischen Epics, Postgen, Abschluss-Meldungen an :8000 | `run_generation.py:280-340/453` | aus. **`src.postgen` fehlt im Repo**, der Import würde scheitern | ≈200 |
| Fixall-Schleife (`POST :8000/api/v1/dashboard/fixall`) | `run_generation.py:567-581` | **nicht geschützt**. Nur `--no-loop` verhindert sie; der Dienst setzt das | ≈15 |
| Dev-Server, `npx prisma`, BashExecutor (npm, tsc, Playwright), DockerAgent | `epic_orchestrator.py:503-645`, `task_executor.py:1029/1315` | **nicht geschützt**. Läuft, sobald eine Aufgabe von dieser Art ist; Space-Aufgaben sind es nicht | ≈265 |
| Alte Job-API `POST /api/v1/jobs` → Postgres und Redis-Queue → `workers/agent_worker.py` mit direktem Anthropic-Client | `src/api/routes/jobs.py:66` | erreichbar, aber **schreibt nie Dateien** (Ergebnis nur als JSON in der DB) | ≈1.500 |
| `/api/preview` | nur `infra/control_server/server.py:69`, nicht in `src/api` | Dienst gibt es nicht | ≈520 |
| Gehirn-Verzeichnis `code.*` (in vibemind-os) | `config/space_agent_registry.yml:120-130` | `code.generate/modify/status/show/list/cancel` zeigen auf die Job-API oben; `code.preview.*` auf `/api/preview`, das es nicht gibt | — |

Unsicher:
1. `cell_cli.*`, `web-app.*` und `grpc_host.main/server` erscheinen im erreichbaren Satz von `run_generation`. Das ist
   vermutlich eine Fehlauflösung von bloßen Importen wie `import main` oder `import config`. Ein echter Aufruf wurde
   nicht gefunden.
2. TaskEnricher, ContextInjector und das Dokument-Register laufen immer. Die Suche fand darin kein HTTP und keinen
   Unterprozess; ganz gelesen habe ich sie nicht.
3. Ob die Dashboard-Routen `run_generation.py` noch als Unterprozess starten (`dashboard.py:934`) und das jemand benutzt,
   lässt sich am Code allein nicht sagen.

## 4. Doppeltes und Überholtes

| Thema | Wege nebeneinander | Gebraucht | Urteil |
|---|---|---|---|
| Orchestrierung | EpicOrchestrator · Society of Mind (Einstiege gelöscht 15.03.) · MasterOrchestrator mit Minibook und Ollama (`run_engine.py`) · „Pipeline v2“ (`run_pipeline.py`) · zwei AutoGen-Orchestratoren · EventFixTeam · Colony · Job-Queue mit Worker | nur EpicOrchestrator | 7 überholte Generationen |
| Agentenbasis | `AutonomousAgent` (51 Unterklassen) · `BaseAgent` (6, nur Worker) · `MinibookAgentBase` (10) · AutoGen 0.4 in den MCP-Servern · AutoGen 0.2 (`src/autogen/agents.py`) | keine davon; der belegte Weg ruft das Werkzeug direkt | 5 Rahmen, keiner im Betrieb |
| Modellzugang | OpenFang · Claude-CLI (`cli_wrapper`, 1.405) · Kilo (zwei Fassungen: 1.204 und 514) · Agent-SDK (861) · Ollama (zwei Fassungen) · Anthropic-SDK direkt in 9 Dateien · OpenAI | nur OpenFang | 7 Wege, einer gebraucht |
| Vorschau und Sandbox | `preview_monitor` · `live_preview` (1.486) · Docker-`sandbox_tool` (1.448) · DevContainer · `infra`-Vorschau-Server · VNC in 22 Dateien | keiner | Der Project Space hat keine Vorschau |
| Speicher und Vektoren | Supermemory · Fungus · Qdrant mit embeddinggemma · sentence_transformers · Postgres/SQLAlchemy · Redis-Streams | keiner | im OpenFang-Betrieb alle aus |
| Oberflächen | `dashboard-app` (Electron) · `web-app/front` · `web-app/backend-app` (doppelt abgelegt) · Seite des Project Space | Seite des Project Space | 3 alte Oberflächen |
| Aufgaben-Erzeugung | `epic_task_generator` (2.078, braucht `user_stories.md` und Doku) · `TaskEnricher` · `src/mcp/planner` · `engine_aufgaben.py` im Space | im belegten Lauf `engine_aufgaben.py` (`--skip-task-gen`) | Die eigene Planung der Engine ist für unseren Weg nicht belegt |
| Doku | `CLAUDE.md` der Engine beschreibt die Society of Mind mit gelöschten Einstiegen als Hauptweg | — | irreführend für jeden neuen Leser |

## 5. Wo die Kette heute abbricht

In der Reihenfolge der Kette, gestützt auf die Läufe `probe` bis `probe4` vom 23.11.

| # | Glied | Stand | Beleg |
|---|---|---|---|
| 1 | Anforderung → Entwurf | **offen.** Noch kein echter Entwurf von Software-Design. Ein getippter Satz wird ein Entwurf mit einem einzigen Paket | Der Entwurf von `probe4` ist von Hand geschrieben und sehr genau |
| 2 | Entwurf → Aufgaben | geht, aber **außerhalb der Engine** (`engine_aufgaben.py`). Die eigene Planung der Engine wird übersprungen | `probe` brach ohne `user_stories/user_stories.md` ab |
| 3 | Aufgabe → Code | **geht für Kleines**: eine JS-Datei, drei Pakete, 6 Aufrufe, 82 s. Je Aufgabe genau eine kurze Anfrage, Zeitgrenze 120 s | `probe2` lief mit Anfragen von ≈6.500 Zeichen in die Zeitgrenze. Mehrere Dateien, Frontend mit Backend und Datenbank: nie versucht |
| 4 | Abhängigkeiten und Bau (npm, Prisma, tsc) | **nie gelaufen** (Weg A). Die Bauprüfung ist aus. Die Wege dafür (BashExecutor, Dev-Server) sind ungeschützt und ungeprüft | `probe3` startete ungefragt `npx tsc`; seit `660503c` aus |
| 5 | Prüfung | nur `node --test` je Paket. Die Prüfbefehle der Engine sind fest auf Node gebaut. Ob die App läuft (Start, E2E, Vorschau), prüft niemand: Das ist alles SoM oder Playwright und aus | `probe4`: 15/15 Tests |
| 6 | Fehler → Reparatur | **fehlt.** Auto-Fix, Fixall und EventFix hängen an der API auf :8000, am Claude-CLI oder an AutoGen. Im OpenFang-Betrieb bleibt ein gescheitertes Paket gescheitert | `run_generation.py:340/453/567` |
| 7 | Ergebnis → Nutzer | Der Dienst des Space ist gebaut, hat den echten Erzeuger aber nie gestartet. Das Gehirn kann für `http:`-Ziele keinen Kopf mitschicken. `code.*` zeigt auf die tote Job-API | Übergabe vom 23.11. |

Kurz: Die Erzeugung einzelner kleiner Dateien läuft. Eine „fertige App“ scheitert an den Gliedern 4 bis 6: kein Bau,
keine Laufprüfung, keine Reparaturschleife, die ohne Fremddienste auskommt.

## 6. Vorschlag zum Bereden (keine Entscheidung)

Aufwand grob: S = Stunden, M = ein bis zwei Tage, L = eine Woche und mehr.

| Block | Vorschlag | Begründung | Risiko | Aufwand |
|---|---|---|---|---|
| Kern: `run_generation`, EpicOrchestrator, TaskExecutor, ClaudeCodeTool, `openfang_only` | **behalten** und verschlanken | einziger belegter Weg | gering | M (Teile der 2.690 und 2.688 Zeilen sind abgeschaltete Zweige) |
| `src/services`-Stubs (668 Dateien, ≈200.000 Zeilen) und ihre Tests | **entfernen** | erzeugte Vorlagen ohne Aufrufer | gering; die 8 echten Dienste vorher heraustrennen | S |
| `web-app/backend-app`-Doppel, `agent.py.backup`, `agent_new.py` | **entfernen** | byteweise Kopien und Sicherungen | sehr gering | S |
| Society of Mind (`src/agents`, `src/mind`, SoM-Brücke, `src/teams`, `src/engine/hybrid_pipeline`) | **stilllegen** (Archivzweig), später entfernen | Einstiege seit März gelöscht; im Betrieb aus | mittel: enthält Ideen für Glied 5 und 6 (Prüfer, Reparatur) | M |
| Weitere Modellwege (Kilo, CLI, SDK, Ollama, Anthropic, OpenAI, OpenRouter) | **entfernen**, wenn OpenFang der einzige Zugang bleibt | Abo statt API-Budget; sieben Wege für einen | mittel: Frage 2 | M |
| MasterOrchestrator mit Minibook/Ollama, „Pipeline v2“, Colony, Job-Queue mit Worker, `cell_cli`, `infra/control_server` | **stilllegen**, dann entfernen | alte Generationen, nicht eingebunden | gering | S–M |
| Alte Job-API und `code.*`-Einträge im Gehirn-Verzeichnis | **ersetzen** durch `coding.*` auf den Dienst des Space | schreibt nie Dateien; `/api/preview` gibt es nicht | gering; Änderung im Gehirn liegt bei der Koordination | S |
| `dashboard-app`, `web-app/front` | **stilllegen** | Der Project Space hat seine eigene Seite | gering, wenn niemand sie benutzt (Frage 4; berichtigt 25.11.: benutzt, bleibt) | S |
| Ungeschützte Wege (Fixall-POST, npm/Docker/Dev-Server-Aufgaben, `--db-schema`) | **hinter den OpenFang-Schalter legen** | sonst Fremdzugriffe, sobald eine Aufgabe so heißt | gering | S |
| Glied 4 bis 6: Bau, Laufprüfung, Reparatur | **neu bauen**, schmal: npm-Bau in einem abgeschotteten Ordner, Start-und-Antwort-Prüfung, Reparatur als zweite OpenFang-Anfrage mit der Fehlermeldung | Ohne das kommt keine fertige App heraus | mittel: npm geht ins Netz, Speicher am Rechner knapp | L |
| `CLAUDE.md` der Engine | **neu schreiben** | beschreibt einen Weg, den es nicht mehr gibt | keins | S |

Reihenfolge, falls gewünscht: zuerst die beiden reinen Entfernungen (Stubs, Kopien): risikoarm, etwa 210.000 Zeilen.
Dann Stilllegen auf einen Archivzweig. Dann die Glieder 4 bis 6.

## 7. Fragen, die nur der Nutzer beantworten kann

1. **Was ist die „fertige App“ als erstes Ziel?** Ein Node-Paket mit Tests, eine Web-App mit Oberfläche, oder Frontend,
   Backend und Datenbank? Davon hängt ab, ob npm, Prisma, Docker und Vorschau überhaupt gebraucht werden.
2. **Bleibt OpenFang mit dem Abo der einzige Modellzugang?** Dann können die sechs anderen Wege weg. Sollen
   Rückfallwege bleiben, dann welche?
3. **Ist die Society of Mind (Agentenschwarm mit EventBus) noch Ziel**, oder darf sie in ein Archiv? Sie ist mit Abstand
   der größte Block, der nicht läuft.
4. **Benutzt noch jemand `dashboard-app` oder `web-app`?** Oder ersetzt die Seite des Project Space beide?
   *Antwort 25.11.: Ja, beide werden benutzt, dazu die VNC-Ansicht. Die Seite des Project Space ersetzt sie nicht, sie
   kommt hinzu.*
5. **Wie wird entfernt?** Löschen auf dem Hauptzweig (die Geschichte bleibt in git), oder erst ein Archivzweig oder Tag
   im öffentlichen Repo der Engine?
