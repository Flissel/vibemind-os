# Coding-Engine: toter Code zum Ankreuzen

Stand 23.11.2026, gemessen am Engine-Zweig `cc/space-coding`, Kopf `20ab0f4`. Grundlage ist
`ANALYSE.md`, Abschnitte 3, 4 und 6. Hier ist nichts gelöscht.

Felix sagt je Posten **ja** (entfernen), **nein** (behalten) oder **Archiv** (auf einen Archivzweig,
dann entfernen). Wie entfernt wird, ist Frage 5 in `ANALYSE.md`: Hauptzweig oder Archivzweig/Tag.

**Entscheidung 24.11.2026: Felix hat alle 16 Posten mit Ja beantwortet.** Umgesetzt auf dem lokalen
Engine-Zweig `cc/toter-code-ja` (ab `20ab0f4`, nicht gepusht, nicht gemergt): je Posten ein Commit,
dazu ein Commit für drei Skripte, die danach ins Leere importierten (`gen_agents.py`,
`run_clean.py`, `src/autogen/orchestrator.py`). Zusammen 1.609 Dateien, 493.043 Zeilen weniger.
`src/engine/async_gates.py` bleibt. In `epic_orchestrator.py` startet `enable_som` nichts mehr,
sondern meldet eine Warnung. Danach: 37 Tests des belegten Wegs grün; alle übrigen Tests (701)
lassen sich ohne Fehler sammeln (vorher 3 Fehler). Der alte Stand bleibt über `20ab0f4` erreichbar.

**Messweg.**
- Zeilen: Zeilenumbrüche der Dateien aus `git ls-files`.
- „Importiert von“: jede Python-Datei außerhalb des Postens mit `import …` oder `from …` auf ein
  Modul des Postens, auch Importe innerhalb von Funktionen.
- „Genannt in“: Konfig-, Skript- und Doku-Dateien, die den Ordner nennen.
- Der belegte Weg ist `run_generation.py --no-som --no-loop --skip-task-gen` mit OpenFang: zuletzt
  der Lauf „Leseliste“ vom 23.11., 7 Pakete, alle Prüfungen bestanden.

**Zur Spalte „Was bricht“.** Wo dort „belegter Weg: nichts“ steht, läuft jeder Import aus dem
belegten Weg in einen abgeschalteten Zweig oder steht in `try/except ImportError`. Die Tests, die
den Posten importieren, gehören mit weg; sonst scheitern sie beim Sammeln.

## Reine Entfernungen (Kopien, Sicherungen, erzeugte Vorlagen)

| # | Posten und Pfad | Dateien / Zeilen | Beleg, warum tot | Was beim Entfernen bricht | Vorschlag | Felix |
|---|---|---:|---|---|---|---|
| 1 | Speicher-Stubs `src/services/pipeline_*.py`, `src/services/agent_*.py` | 668 / 173.332 | Von `gen_phase.py` aus einer Vorlage erzeugt; kein Produktivcode importiert sie, keine Konfig nennt sie | Belegter Weg: nichts. 257 Testdateien importieren sie (Posten 2). Die 56 echten Dienste in `src/services` sind nicht betroffen | ja | ☒ ja ☐ nein |
| 2 | Tests der Stubs `tests/**/test_pipeline_*.py`, `tests/**/test_agent_*.py` | 269 / 58.258 | Prüfen nur Posten 1 | nichts, wenn Posten 1 auch geht. Allein entfernt: nichts | ja, mit 1 | ☒ ja ☐ nein |
| 3 | Sicherungen `mcp_plugins/servers/*/agent.py.backup`, `agent_new.py` | 10 / 4.495 | `.backup` ist kein Python-Modul; `agent_new.py` wird nirgends importiert und steht nicht in `servers.json` | nichts | ja | ☒ ja ☐ nein |
| 4 | Doppel in `web-app/backend-app`: die Ordner `agents, api, core, db, models, schemas, services, templates, utils` und `main.py` neben `app/` | 57 / 9.817 | Byteweise gleich mit `web-app/backend-app/app/…` (57 von 58 Dateien); nur `services/engine_service.py` nennt einen solchen Pfad, und das ist selbst eine der Kopien | nichts innerhalb der Engine | ja (unabhängig von Posten 14) | ☒ ja ☐ nein |
| 5 | AutoGen-0.2-Agenten `src/autogen/agents.py` | 1 / 277 | kein Import, keine Nennung | nichts | ja | ☒ ja ☐ nein |
| 6 | Alte Wurzelskripte `run_engine.py`, `run_pipeline.py` | 2 / 170 | Einstiege des MasterOrchestrators und der „Pipeline v2“; kein Aufrufer, keine Konfig | nichts. Sie selbst importieren `src/engine` (Posten 10) | ja | ☒ ja ☐ nein |

Zusammen Posten 1–6: 997 Dateien, 246.349 Zeilen.

## Alte Generationen (Felix-Fragen 2, 3 und 4)

| # | Posten und Pfad | Dateien / Zeilen | Beleg, warum tot | Was beim Entfernen bricht | Vorschlag | Felix |
|---|---|---:|---|---|---|---|
| 7 | Society of Mind, Agenten `src/agents/` | 89 / 56.228 | Die Einstiege `run_society_hybrid.py` und `run_hybrid.py` sind seit 15.03. gelöscht; `--no-som` schaltet die SoM-Brücke ab | Belegter Weg: nichts. Der Import in `src/tools/claude_code_tool.py:165` (Fungus-Kontext) ist seit 23.11. abgeschaltet und steht in `try`. 7 Code-Dateien importieren ihn, alle selbst tot oder abgeschaltet (`hybrid_pipeline`, `agent_worker`, `preview_service` …). 36 Testdateien | Archiv, zusammen mit 8, 9 und `som_bridge.py` | ☒ ja ☐ nein ☐ Archiv |
| 8 | Society of Mind, Kern `src/mind/` (EventBus, SharedState, Orchestrator) | 19 / 18.609 | nur über die SoM-Brücke | Belegter Weg: nichts. `epic_orchestrator.py:1561/1691/1715` und `task_executor.py:2674` importieren `src.mind` nur innerhalb von `if self.som_bridge …`. Beim Entfernen diese Zweige und `som_bridge.py` mit herausnehmen, sonst bleibt toter Code mit kaputtem Import. 51 Code-Dateien, fast alle in `src/agents`; 43 Testdateien | Archiv, mit 7 | ☒ ja ☐ nein ☐ Archiv |
| 9 | EventFixTeam `src/teams/` | 21 / 11.933 | kein Import aus Code | 1 Testdatei | Archiv, mit 7 | ☒ ja ☐ nein ☐ Archiv |
| 10 | `src/engine/` (HybridPipeline, Slicer, Merger, MasterOrchestrator, Job-Queue) **ohne `async_gates.py`** | 57 / 21.822 | Einstiege gelöscht (s. 7) oder Posten 6 | **`src/engine/async_gates.py` bleibt**: `claude_code_tool.py:437` legt beim Start damit die Parallel-Gates an. Übrige Importe: aus `gen_agents.py`, `run_clean.py`, Posten 6, 7 und 11; 17 Testdateien | Archiv, `async_gates.py` behalten | ☒ ja ☐ nein ☐ Archiv |
| 11 | Alte Job-API und Worker `src/api/`, `workers/` | 27 / 13.181 | `POST /api/v1/jobs` schreibt nie Dateien (Ergebnis nur in Postgres); im OpenFang-Betrieb ruft nichts den Dienst auf :8000 | Belegter Weg: nichts (die Rückmeldungen an :8000 in `run_generation.py` sind aus). Es brechen: `docker-compose.yml` (Dienste api und worker), `config/worker_config.json`, die Oberflächen 14 und 15 (sprechen mit :8000), Verweise in 6 Skills unter `.claude/skills`. Im Gehirn zeigen `code.*` hierher; Ersatz steht in `spaces/coding/ABSICHTEN.md` | ja, nachdem `code.*` im Gehirn ersetzt ist | ☒ ja ☐ nein ☐ Archiv |
| 12 | Colony, `cell_cli`, `infra/control_server` | 20 / 9.866 | nie in eine Erzeugung eingebunden; `/api/preview` gibt es nur hier | `src/api/routes/colony.py` (Posten 11), `src/services/cell_import_service.py`; `infra/Dockerfile`; 10 Testdateien | ja | ☒ ja ☐ nein ☐ Archiv |
| 13 | `src/security/` | 4 / 3.484 | laut CLAUDE.md der Engine „geplant, nicht aktiv“ | nur `src/colony/security_gateway.py` (Posten 12) und `src/services/cell_security_scanner.py`; 5 Testdateien | Archiv (Idee für später) | ☒ ja ☐ nein ☐ Archiv |
| 14 | `dashboard-app/` (Electron) | 115 / 50.662 | kein Python-Code ruft sie; der Project Space hat seine eigene Seite | `setup.sh`, README, CONTRIBUTING, CLAUDE.md und Pläne nennen sie | Felix-Frage 4 | ☒ ja ☐ nein ☐ Archiv |
| 15 | `web-app/front` (Vite) und der Rest von `web-app/backend-app` | 167 / 34.620 | wie 14 | `docker-compose.yml`, `.claude/launch.json`, `dashboard-app/package.json`, ein Testfixture | Felix-Frage 4 | ☒ ja ☐ nein ☐ Archiv |
| 16 | Kilo-Werkzeuge `src/tools/kilo_code_tool.py`, `src/autogen/kilo_cli_wrapper.py` | 2 / 1.718 | zwei Fassungen desselben Zugangs; im Betrieb nur OpenFang | Belegter Weg: nichts. `claude_code_tool.py:41` lädt Kilo in `try/except ImportError` und bekommt dann `None`. Außerdem `src/api/routes/dashboard.py` (Posten 11) und `src/engine/ab_generator.py` (Posten 10) | Felix-Frage 2 | ☒ ja ☐ nein |

## Nicht in dieser Liste

- Der Kern des belegten Wegs: `run_generation.py`, EpicOrchestrator, TaskExecutor,
  `claude_code_tool.py`, `openfang_only.py`, `src/engine/async_gates.py`, TaskEnricher,
  ContextInjector, Dokument-Register.
- Abgeschaltete Zweige innerhalb dieser Dateien (ANALYSE.md, Abschnitt 3c). Die sind
  Verschlanken, nicht Löschen ganzer Dateien.
- Die übrigen Modellwege (Claude-CLI, Agent-SDK, Ollama, Anthropic direkt) stecken in denselben
  Dateien wie der Kern. Sie lassen sich erst nach Felix-Frage 2 als eigene Posten schneiden.

## Was ein Ja auslöst

Je angekreuztem Posten ein Commit auf einem eigenen Zweig der Engine. Danach laufen:

1. die Tests des belegten Wegs (`tests/tools/test_epic_pool.py`, `test_app_path.py`,
   `test_fresh_checkout.py`, `test_openfang_backend.py`), heute 37 grün;
2. der Test über einen frischen Checkout.

Ein echter Lauf mit Modellaufrufen folgt nur nach Freigabe. Gepusht wird nichts ohne Felix.
