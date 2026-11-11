# Merge-Checkliste: Umgebung vor dem Merge von `fix/public-hygiene`

Dieser Branch hat feste Adressen, Schluessel und Projekt-IDs aus dem Code entfernt. Die Dienste lesen sie jetzt aus der Umgebung. Vor dem Merge bzw. Rollout muss jede Variable unten auf dem richtigen Rechner gesetzt sein, sonst fallen Dienste aus oder laufen gegen `localhost`.

Diese Datei nennt nur Namen. Werte stehen nie im Repo.

## Wo setzen

- **PC:** Die PC-Dienste laufen als geplante Aufgaben (z. B. `pc_suche`, Wissens-Spiegel, Marketing-Dienste) und lesen keine `.env`. Dort gehoert jede Variable als dauerhafte Benutzer-Umgebungsvariable gesetzt:
  `setx NAME "<wert>"`. Danach die geplante Aufgabe neu starten, weil laufende Prozesse die neue Umgebung nicht sehen.
- **VM:** Dienste mit `docker compose` lesen die `.env` neben der compose-Datei. Unter Swarm (`docker stack deploy`) gilt das nicht. `env_file` wirkt dort nicht fuer die `${VAR:?}`-Interpolation in der compose-Datei. Die Variable muss deshalb in der Shell gesetzt sein, die `docker stack deploy` aufruft (`export NAME=...` direkt davor).

## Variablen

| Variable | wer liest sie (Datei) | wo setzen | was passiert, wenn sie fehlt |
|---|---|---|---|
| `VIBEMIND_PC_HOST` (Tailnet-IP des PCs) | `spaces/rowboat/pc_suche/pc_suche.py` (Bindeadresse), `spaces/marketing/claw/scripts/marketing-dienste-starten.ps1` (`TON_DIENST_ADRESSEN`) | PC (`setx`) | `pc_suche` bindet nur an 127.0.0.1, der Ton-Dienst nur an Loopback. Die VM erreicht beide nicht. |
| `VIBEMIND_PC_HOST` | `spaces/rowboat/deploy/headless/compose.yml` (`OLLAMA_URL`, `PC_SUCHE_URL`) | VM (`.env` neben `compose.yml` oder Shell vor `docker compose up`) | `docker compose` bricht ab (`:?`), Rowboat-Headless startet nicht. |
| `VIBEMIND_VM_IP` (Tailnet-IP der VM) | `spaces/rowboat/pc_suche/pc_suche.py` (einziger erlaubter Aufrufer), `marketing-dienste-starten.ps1` (`TON_DIENST_ERLAUBT`) | PC (`setx`) | `pc_suche` schreibt einen Fehler ins Log und endet mit Exit 2. Der Ton-Dienst laesst niemanden zu. |
| `VIBEMIND_VM_SSH` (SSH-Ziel der VM, darf ein ssh-config-Alias sein) | `spaces/rowboat/deploy/headless/bauen.ps1`, `spaces/rowboat/scripts/rowboat_umzug.py`, `spaces/rowboat/scripts/wissens_spiegel.py` (geplante Aufgabe) | PC (`setx`) | Rueckfall auf `VIBEMIND_VM_HOST`. Fehlen beide: `bauen.ps1` bricht mit Meldung ab, `rowboat_umzug.py` endet mit Exit 2, der Wissens-Spiegel schreibt einen Fehler ins Log und endet mit Exit 2. |
| `VIBEMIND_VM_HOST` (HTTP-Host bzw. IP der VM, kein ssh-Alias) | `brain/the_brain/docker-compose.brain-core.yml` (`SUPABASE_URL` fuer `brain-core` und `brain-api`) | VM (Deploy-Shell bei `docker stack deploy`; bei `docker compose` auch `.env`) | Deploy bricht ab (`:?`). Ein ssh-config-Alias loest im Container nicht auf, deshalb hier die echte Adresse eintragen. |
| `VIBEMIND_VM_HOST` | `scripts/space_reachability.py` (Supabase-Pruefung, wenn `SUPABASE_URL` fehlt) | PC (`setx`) | Faellt still auf `localhost` zurueck. Die Pruefung meldet dann den falschen Rechner. |
| `VIBEMIND_VM_NAME` + `VIBEMIND_TAILNET_DOMAIN` (oder statt beider `SALES_UI_URL`) | `spaces/rowboat/geschaeftsdaten/termine.py`, `post.py` (Links zur sales-ui) | VM (Umgebung des Timers `rowboat-geschaeftsdaten`) | Links zeigen auf `http://127.0.0.1` und laufen damit ins Leere. |
| Meta-Tag `vibemind-tailnet-domain` (**kein Env-Wert**) | `spaces/marketing/mockup/schalter.js` | Von Hand in die ausgelieferte `index.html` eintragen: `<meta name="vibemind-tailnet-domain" content="<tailnet>.ts.net">` (oder `window.VIBEMIND_TAILNET_DOMAIN` vor dem Script setzen) | Der Rueckweg-Schalter bleibt aus. |
| `LAURA_API_URL` | `spaces/marketing/claw/shim/marketing-mcp.json`, `spaces/marketing/claw/laura.py`, `spaces/marketing/video_claw/laura_api.py`, `spaces/marketing/workers/laura_rowboat_export.py`, `spaces/video/tools/video_tools.py` | Rechner mit dem Marketing-Shim bzw. den Marketing-Workern: PC (`setx`), auf der VM `.env` | Vorgabe `http://127.0.0.1:8765`. Laeuft Laura auf der VM, sind Laura-Aufrufe vom PC aus nicht erreichbar. |
| `ROWBOAT_API_KEY` (Rueckfall `ROWBOAT_BEARER_TOKEN`) | `spaces/marketing/tools/rowboat_client.py`, `spaces/marketing/claw/werkzeuge.py`, `spaces/marketing/workers/bubble_rowboat_export.py`, `laura_rowboat_export.py`, `spaces/plugin-setup/werkzeuge.py`, `spaces/rowboat/tools/roarboot_client.py` | Jeder Rechner, auf dem diese Dienste laufen: PC (`setx` bzw. Tresor) und VM (`.env` des Dienstes) | `rowboat_client` meldet `is_configured() == False`, direkte Aufrufe werfen `RuntimeError`. Die Rowboat-Anbindung ist aus. |
| `ROWBOAT_PROJECT_ID` | `spaces/marketing/tools/rowboat_client.py`, `spaces/marketing/claw/werkzeuge.py`, `spaces/marketing/workers/bubble_rowboat_export.py`, `brain/brain_seeder.py`, `spaces/rowboat/tools/roarboot_client.py` | wie `ROWBOAT_API_KEY` | `is_configured()` liefert False, `_project_id()` wirft `RuntimeError`. Die Werkzeuge melden die Variable als fehlend. |
| `MINIBOOK_BRAINTEST_API_KEY` | `brain/the_brain/core/config_loader.py` (setzt `minibook.api_key`) | VM (Umgebung von `brain-api`; unter Swarm in der Deploy-Shell; die Compose-Datei muss ihn an `brain-api` durchreichen) | `minibook.api_key` bleibt leer, ohne Warnung. Minibook-Aufrufe scheitern an der Anmeldung. |
| `VIBEMIND_PRIVATE_TERMS_FILE` (optional) | `scripts/public_export/public_export.py` | Rechner, auf dem der Export laeuft (PC, `setx`) | Vorgabe-Pfad, siehe unten. Fehlt auch dort die Datei, endet der Export mit Exit 1. |

## Begriffsdatei des Export-Gates (R15)

Die Datei `private_terms.sha256` enthaelt sha256-Werte interner Namen (Hostnamen u. ae.). Sie liegt **nicht** im Repo, denn ungesalzene Hashes kurzer Begriffe lassen sich zurueckrechnen.

- Das Gate sucht die Datei in dieser Reihenfolge:
  1. `--terms <pfad>`
  2. Env `VIBEMIND_PRIVATE_TERMS_FILE`
  3. `%USERPROFILE%/.config/vibemind/private_terms.sha256`
- Das Gate ist fail-closed (R16). Es endet mit Exit 1, wenn die Begriffsdatei oder `deny.txt` fehlt oder leer ist, oder wenn `allow.txt` einen Eintrag ohne Regel enthaelt.
- `.gitignore` schliesst `private_terms.sha256` aus. Zusaetzlich nennt `deny.txt` den alten Pfad `scripts/public_export/private_terms.sha256`, damit die Datei nie in einen Snapshot kommt.
- Neue Begriffe als eine Zeile `sha256(kleingeschriebener Begriff)` eintragen, nie im Klartext.

## Push und Merge (R19)

Die Branch-Historie von `fix/public-hygiene` enthaelt in einzelnen Commits interne Hostnamen im Klartext und die Begriffs-Hashes. Diese Historie wird nicht umgeschrieben. Deshalb:

- Den Branch erst pushen bzw. mergen, wenn das Ziel-Repo **privat** ist,
- oder ihn nur als **Squash-Merge** uebernehmen, damit die Zwischen-Commits nicht im Ziel landen.
- Der oeffentliche Snapshot (`public_export.py --source ... --out ...`) ist davon nicht betroffen, weil er ohne Historie exportiert.
