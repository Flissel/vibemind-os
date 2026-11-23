# Agenten-Verzeichnis für Rowboat (Schaufenster)

Je aktivem Space mit Agent liegt hier genau ein Eintrag `vibemind-<space>.md` im Agenten-Format von
Rowboat. Erzeugt wird er von `spaces/rowboat/scripts/agenten_verzeichnis.py` aus
`config/space_agent_registry.yml`. Die Beispielsätze kommen aus `brain/the_brain/data/capabilities.yaml`,
zugeordnet über `core.step_space.space_for_step`. Von Hand nichts ändern; nach einer Änderung an der Registry
oder an den Fähigkeiten:

    python spaces/rowboat/scripts/agenten_verzeichnis.py            # neu schreiben
    python spaces/rowboat/scripts/agenten_verzeichnis.py --pruefen  # Exit 1, wenn veraltet

Test: `spaces/rowboat/tests/test_agenten_verzeichnis.py`. Er prüft:

- Jeder aktive Space mit Agent hat genau einen Eintrag, und es gibt keinen Eintrag ohne Space.
- Der Ordner ist aktuell.
- Im Kopf stehen nur `name` und `description`.
- Es gibt keine Adressen und keine Schlüssel.

Hinweis: Mit pytest lässt sich die Datei in diesem Stand nicht sammeln, weil `spaces/rowboat/__init__.py` das
fehlende `.config` importiert. Das gilt für alle Tests unter `spaces/rowboat/tests` und war schon vorher so.

## Was ein Eintrag ist und was nicht

- Format: wie in Rowboat unter `WorkDir/agents/*.md`. Der YAML-Kopf enthält `name` und `description`, der
  Text wird zu `instructions`. Schema: `apps/x/packages/shared/src/agent.ts`. Eingelesen wird er von
  `FSAgentsRepo` in `apps/x/packages/core/src/runtime/assembly/repo.ts`.
- Kein `tools`, kein `provider` oder `model`, keine Schlüssel. Ausgeführt wird über OpenFang durch das
  Gehirn. Der Text sagt einem Modell, das ihn doch als Agent lädt, dass es nichts ausführen soll und auf den
  VibeMind-Chat verweisen soll.

## Wie die Einträge nach Rowboat kämen (nicht ausgeführt)

Belegter Stand im Fork:

1. Für `WorkDir/agents/` gibt es in der Oberfläche keine Liste. `FSAgentsRepo.list()` hat keinen
   IPC-Kanal (`agents:*` fehlt). Rowboat lädt einen Agenten nur über `fetch(id)`, und zwar wenn ein Lauf ihn
   mit Namen anfordert. Eine Kopie dorthin macht die Einträge also **nicht sichtbar**. Sie macht sie nur per
   Kennung als Agent startbar, und dann ohne Werkzeuge mit dem Hinweis oben.
2. „Background agents“ in der Oberfläche sind Hintergrundaufgaben unter `WorkDir/bg-tasks/<slug>/task.yaml`
   (name, instructions, active, triggers). Sie wären sichtbar, aber einschaltbar. Eingeschaltet würden sie
   Modellläufe in Rowboat auslösen, also einen eigenen Ausführungsweg. Deshalb **nicht** dorthin.
3. „Spaces“ in der Oberfläche sind Team-Chat-Organisationen von Harbor (`WorkDir/config/spaces_orgs.json`)
   und nicht die Spaces des Gehirns. Die Agenten von Harbor (`/v1/agents`) sind auslösbare Mitglieder mit
   Schlüsseln, also auch **nicht** dorthin.

Wohin dann? Die Zentrale (rowboat-headless auf dem Mini-PC) liest ihren **eigenen** WorkDir, nicht
`~/.rowboat` am PC. Die PC-App ist im Fernbetrieb nur Client. `agents/` und `bg-tasks/` wurden einmal mit
`scripts/rowboat_umzug.py` übertragen. Der Wissens-Spiegel (`scripts/wissens_spiegel.py`) gleicht nur
`knowledge/` ab. Eine Kopie nach `~/.rowboat/agents` am PC hätte darum im Fernbetrieb keine Wirkung.

Vorschlag in drei Stufen, auszuführen von der Koordination bzw. Felix:

- **Stufe 1 (Ablage, ohne Code in Rowboat):** Die Dateien nach `<WorkDir der Zentrale>/agents/vibemind/`
  kopieren. Sie sind dann per Kennung ladbar, in der Oberfläche aber unsichtbar. Abnahmepunkt 5 ist damit
  formal erfüllt, aber nicht sichtbar. Für die Zentrale heißt das nur einen neuen Ordner. Es gibt keinen
  Dienst-Neustart, weil `fetch` bei jedem Aufruf frisch liest, und keine Schlüssel.
- **Stufe 2 (sichtbar, empfohlen):** Eine kleine Lese-Ansicht im Fork. Ein IPC-Kanal `agents:list` liest nur
  `agents/vibemind/*.md` und zeigt eine Liste „VibeMind-Spaces“ mit Rolle, Beispielsätzen und Absichten. Es
  gibt keinen Start-Knopf. Das ist ein Umbau am Fork mit eigenem Bau der App.
- **Abgleich:** Wenn die Registry sich ändert, den Erzeuger hier laufen lassen und den Ordner erneut
  übertragen. Das geht von Hand oder als zweiter Pfad im Spiegel; der müsste dafür neben `knowledge/` auch
  `agents/vibemind/` kennen, mit Besitzer `pc`. Für die Zentrale wäre das ein schreibender Abgleich mehr.

## Lücken aus dem Rundgang (nur Liste mit Vorschlag, nicht gebaut)

Spaces, die in der Oberfläche vorkommen, aber keinen Eintrag in `config/space_agent_registry.yml` haben:

| Space | Was es ist (Beleg) | Vorschlag |
|---|---|---|
| swedesign | Darstellungsname des Space `bubbles` (`spaces/_navigator/registry.py`, `renderer_id`) | Kein eigener Eintrag; im Rundgang als `bubbles` zählen. Der Eintrag `vibemind-bubbles` deckt ihn ab. |
| thebrain | Darstellungsname des Navigator-Space `brain` (Denkzustand, Diagnose) | Entweder Registry-Eintrag `brain` ohne Agent (nur Anzeige, `generate_agent: false`) oder im Rundgang als „kein Space, Ansicht des Gehirns“ führen. |
| clawport | Oberflächen-Overlay der Electron-App (`clawport-manager.js`); in diesem Repo gibt es keine Space-Quelle | Klären, ob es ein Space ist. Falls ja: Registry-Eintrag mit OpenClaw-Bezug, sonst aus der Space-Liste nehmen. |
| marketing | Eigener Ordner `spaces/marketing` (Werkbank, Bubble-Klassifizierer, Versand) | Registry-Eintrag mit eigenem Agenten (z. B. `brain-marketing`) und Absichten für Werkbank und Auftrag. Versand nur mit Bestätigung. |
| orders | In diesem Repo gibt es keinen Space-Ordner; am nächsten liegt `spaces/auftragsbuch`, das in der Registry unter `sales` hängt | Klären, ob „orders“ das Auftragsbuch meint. Dann als Darstellungsname von `sales` führen, sonst eigener Eintrag. |

Spaces ohne Agent (bewusst, laut Registry):

| Space | Stand | Vorschlag |
|---|---|---|
| agentfarm | `agent: null`; Captain Cook ist die Laufzeit (Entscheidung 2026-08-18) | Kein OpenFang-Agent. Für das Schaufenster einen Eintrag ohne Agent zulassen, mit dem Hinweis „ausgeführt über Captain Cook“. Dafür müsste der Erzeuger eine zweite Art Eintrag kennen. |
| event-management | `agent: null`; der Event-Bot (OpenClaw-Gateway) ist der Agent (Weg B, 2026-11-12) | Genauso: Eintrag mit „ausgeführt über den Event-Bot“. Beide nur, wenn die Abnahme auch Spaces ohne OpenFang-Agent im Verzeichnis sehen will. |

Spaces mit Agent, aber ohne Beispielsätze (der Eintrag sagt das ehrlich):

| Space | Stand | Vorschlag |
|---|---|---|
| learning | `brain-learning` steht als Vorlage im Betriebsstand, aber keine Fähigkeit in `capabilities.yaml` führt zu `learning`; die Rolle in OpenFang wird also nie gewählt | Fähigkeiten mit deutschen `anchor_phrases` für Kurs anlegen, Üben und Fortschritt, mit `execution_target` auf den MCP-Server `spaces-learning`. |
| n8n, sales | Keine Fähigkeit führt dorthin; `sales` ist laut Registry in Stufe 1 bewusst nicht aus Sätzen erreichbar | n8n: Fähigkeiten nachziehen. sales: so lassen. |
| minibook, schedule, mirofish | Fähigkeiten vorhanden, aber ohne `anchor_phrases` | Je drei bis sechs deutsche Beispielsätze ergänzen. |
| research | Die Beispielsätze sind Ereignis-Kennungen mit Adresse (`research.web …`) und werden darum gefiltert | Durch Sätze ersetzen, die Menschen sagen. |
