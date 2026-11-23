# SWE Design (Ordner `shuttles`)

Der Space macht aus einer Anforderung einen Entwurf: Requirements Engineering und Software-Design in
sechs Stufen. In der App heißt er „SWE Design" (Kennung `swedesign`). Der Ordner heißt aus der
Vorgeschichte `shuttles`.

Stand 23.11.2026.

## Was hier liegt

| Datei | Zweck | Stand |
|---|---|---|
| `mcp_server.py` | Werkzeug-Dienst `spaces-swedesign`: Stufenlauf, Prüfungen, Entwurf. Kein Modell. | neu, getestet, noch nicht in OpenFang eingetragen |
| `tests/test_mcp_server.py` | Vertragstests ohne Netz | 11 grün |
| `ANZEIGE.md` | Was der Space in der App zeigt | Vorlage für Felix |
| `ENTWURF_FORMAT.md` | Format des fertigen Entwurfs für Coding | Vorschlag, noch nicht abgestimmt |
| `wizard_handler.py` | Schrittfolge des alten Shuttle-Wizards in der App | läuft nur im voice-Backend, siehe unten |
| `swe_desgine/` | Untermodul `vibemind-software-design-space` (RE-Dienst) | siehe unten |

## Der Stufenlauf

`anforderung` → `klaerung` → `requirements` → `architektur` → `arbeitspakete` → `entwurf`

Der Agent des Space denkt, der Dienst führt Buch. Der Agent ruft `design_start`, erarbeitet je Stufe
ein Ergebnis und gibt es mit `design_stufe_abgeben` ab. Der Dienst prüft die Form, vergibt Kennungen,
speichert und schaltet weiter. Nach `arbeitspakete` baut er den Entwurf ohne Modell zusammen.

| Werkzeug | Pflichtangaben | Modell nötig |
|---|---|---|
| `design_start` | `anforderung` | nein |
| `design_status` | keine (`run_id` wahlweise) | nein |
| `design_liste` | keine | nein |
| `design_stufe_lesen` | `run_id`, `stufe` | nein |
| `design_stufe_abgeben` | `run_id`, `stufe`, `ergebnis` | ja, für das Ergebnis |
| `design_abbrechen` | `run_id` | nein |
| `design_entwurf_lesen` | `run_id` | nein |

Der Zustand liegt in den vorhandenen Tabellen `swe_design_runs` und `swe_design_artifacts`. Eine neue
Migration braucht es nicht. Läufe dieses Dienstes tragen `manifest.format = vibemind.entwurfslauf/1`
und mischen sich nicht mit den Läufen der alten Pipeline.

Umgebung: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`. Ohne beide lehnt jedes Werkzeug ab.

Tests: `python -m pytest spaces/shuttles/tests`

## Bestandsaufnahme: was läuft, was nicht

**Läuft**

- Die Seite des RE-Dienstes (`swe_desgine/start_dashboard.py`). Die App startet sie selbst und lädt sie
  im Reiter „SWE Design". Lesend geprüft: Seite und `/api/pipeline/status` antworten.
- Die Wizard-Seite darin lädt (`/wizard`). Auslesen und Prüfen von Anforderungen brauchen aber den
  zweiten Dienst `external/arch_team`; der antwortete am 23.11. nicht. Der Wizard ist damit sichtbar,
  aber nicht benutzbar, bis dieser Dienst läuft. Sitzungen landen in `swe_design_wizard_sessions`.
- `wizard_handler.py`: wird vom voice-Backend über sieben Nachrichten `wizard_*` aufgerufen. Er braucht
  dessen Module (`data`, `publishing`, `llm_config`) und das Untermodul; in vibemind-os allein lässt
  er sich nicht laden.

**Läuft sehr wahrscheinlich nicht**

- Die volle RE-Pipeline (15 gezählte Schritte, von Discovery bis Selbstkritik). Sie ruft Modelle über
  einen eigenen Anbieter-Schlüssel mit fest eingetragener Adresse. Das widerspricht der Regel „kein
  eigenes API-Budget". Ein fertiger Lauf liegt nirgends im Baum. Nicht ausgeführt, nur gelesen.
- Die Stufen-Ereignisse der Pipeline (`stage_started` und weitere) sind definiert, werden aber nie
  gesendet. Die App bekommt nur einen Zähler „Schritt x von 15".

**Tot oder veraltet**

- Die alte Beschreibung dieses Ordners (Shuttle-Pipeline „Evaluate → Requirements → Design → Promote"
  über den Bubbles-Agenten, Dateien unter `python/…`).
- Im Untermodul: `launch_scientist_bfts.py`, `run_writeup_only.py`, `bfts_config.yaml` und die
  Schreib-Skripte unter `ai_scientist/` stammen aus dem Ursprungsprojekt. Der Rest von `ai_scientist/`
  wird von der Pipeline noch geladen. `README.md` dort ist die des Ursprungsprojekts,
  `INTEGRATION.md` nennt falsche Ports und ein Eingabeformat, das kein Importer liest.
- `spaces/__init__.py` führt `SWE_DESIGN` als „SWE Design Factory"; `data/space_capabilities/shuttles.yml`
  ist leer.

**Im Verzeichnis des Gehirns**

- `shuttles` ist dort ein Alias von `bubbles`; der Navigator zeigt für `bubbles` auf die Szene
  `swedesign`. Einen eigenen Space, Agenten oder Absichten für Software-Design gibt es nicht.

## Warum ein neuer Dienst und nicht die alte Pipeline

Die Regel lautet: jeder Schritt über OpenFang im Namen eines Agenten, ein Modell nur, wo ein Modell
entscheiden muss, und nur das Claude-Abo. Die alte Pipeline ruft Modelle selbst und an OpenFang vorbei.
Der neue Dienst hält nur den Ablauf und die Prüfungen; das Denken macht der Agent. Der Wizard bleibt
als Werkzeug zum Auslesen von Dokumenten bestehen.

## Im Untermodul liegt

`swe_desgine/` ist in einem frischen Arbeitsordner leer, bis es geholt wird
(`git submodule update --init spaces/shuttles/swe_desgine`). Der neue Dienst braucht es nicht.
