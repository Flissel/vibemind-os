# coding-claw

OpenClaw-Container mit dem Agenten `app-tester` (Kopf) und der `pruefhand` (Hand, MCP-Server,
Port 8790, Pfad `/mcp`). Der Agent bedient die erzeugte Web-App in der Sandbox
`project-space-vorschau` ueber deren Chromium (CDP) und gibt einen Befund ab.

## Betrieb (nur mit Claim und Ja des Betreibers)

1. `deploy/netz-anlegen.sh` - legt das interne Netz `coding-pruefung` an (idempotent).
2. `.env.example` nach `.env` kopieren und die Werte setzen (siehe unten).
3. `docker compose up -d --build` in diesem Ordner.
4. Am PC: `CODING_AUTOTEST_AN=1` (zusammen mit `CODING_VORSCHAU_VM`). Dann startet die Sandbox mit
   `ENABLE_CDP=true`, tritt dem Netz `coding-pruefung` bei, und der ssh-Tunnel leitet
   `127.0.0.1:18990` zum Gateway weiter. Ohne den Schalter aendert sich nichts.

Anfrage: `POST http://127.0.0.1:18990/v1/chat/completions` mit `model: "openclaw/app-tester"` und
`Authorization: Bearer <Gateway-Token>`.

## Variablen (nur Namen)

- `CODING_CLAW_ABO_TOKEN` - Abo-Token, erzeugt mit `claude setup-token`.
- `CODING_CLAW_GATEWAY_TOKEN` - Bearer-Token des Gateways.

**Eigener Token:** `CODING_CLAW_ABO_TOKEN` gehoert nur coding-claw. Nicht den Token anderer Laeden
wiederverwenden (getrennte Nutzung, einzeln widerrufbar). Werte stehen nie im Repo.

## Grenzen

- `app-tester` darf nur die zehn Werkzeuge der pruefhand; kein Fallback-Modell.
- Das Gateway ist nur an `127.0.0.1` der VM gebunden; `pruefhand` hat keine veroeffentlichten Ports.
- Speicher: `coding-claw` 1 GB, `pruefhand` 256 MB.
