# coding-claw

OpenClaw-Container mit dem Agenten `app-tester` (Kopf) und der `pruefhand` (Hand, MCP-Server,
Port 8790, Pfad `/mcp`). Der Agent bedient die erzeugte Web-App in der Sandbox
`project-space-vorschau` ueber deren Chromium (CDP) und gibt einen Befund ab.

## Betrieb (nur mit Claim und Ja des Betreibers)

1. `deploy/netz-anlegen.sh` - legt das interne Netz `coding-pruefung` an (idempotent). Sind die
   Standard-Adressbereiche von Docker erschoepft, vorher `CODING_PRUEFNETZ_SUBNETZ` auf ein freies kleines
   Subnetz setzen und dem Compose-Netz `default` per Override-Datei ebenfalls ein freies Subnetz geben
   (`networks.default.ipam.config[].subnet`).
2. `.env.example` nach `.env` kopieren und `CODING_CLAW_GATEWAY_TOKEN` sowie `CODING_PRUEFHAND_SCHLUESSEL`
   (Zufallswert, z. B. `openssl rand -hex 32`) setzen. Ohne Schluessel startet die pruefhand nicht.
3. `docker compose create` in diesem Ordner (legt das Volumen `coding-claw-state` an).
4. `deploy/saat.sh` (Probelauf), dann `deploy/saat.sh --wirklich` - legt `config/openclaw.json` ohne
   `_kommentar`-Schluessel, mit `gateway.auth.token` und `mcp.servers.pruefhand.headers.Authorization`
   (`Bearer <Schluessel>`) aus der `.env` ins Volumen. Bricht ab bei leerem Wert oder wenn dort
   schon eine Config liegt (die gehoert dann dem Volumen; mit `--neu` bewusst ersetzen).
5. `docker compose up -d --build`, dann einmal die Abo-Anmeldung (Betreiber, Wert nie ins Repo):
   `docker exec -it coding-claw openclaw models auth paste-token --provider anthropic`.
6. Vor dem ersten Lauf pruefen: `GET http://127.0.0.1:18990/v1/models` nennt `openclaw/app-tester`,
   und der Agent sieht nur die elf `pruefhand__*`-Werkzeuge (eine Frage nach seinen Werkzeugen).
   Sieht er mehr: nicht freischalten, Befund melden.
7. Am PC: `CODING_AUTOTEST_AN=1` (zusammen mit `CODING_VORSCHAU_VM`). Dann startet die Sandbox mit
   `ENABLE_CDP=true`, tritt dem Netz `coding-pruefung` bei, und der ssh-Tunnel leitet
   `127.0.0.1:18990` zum Gateway weiter. Ohne den Schalter aendert sich nichts.

Anfrage: `POST http://127.0.0.1:18990/v1/chat/completions` mit `model: "openclaw/app-tester"` und
`Authorization: Bearer <Gateway-Token>`.

## OpenClaw aktualisieren (nur mit Claim und Ja des Betreibers)

1. Vorher sichern: das Volumen `coding-claw-state` (z. B. als tar) und `docker-compose.yml`.
2. Image-Version in `docker-compose.yml` anheben; ab 2026.12.1 `mem_limit: 2g`.
   Aeltere Versionen schicken bei `claude-sonnet-5-5` `thinking: disabled`, das die Schnittstelle mit 400 ablehnt.
3. Nur `coding-claw` neu anlegen: `docker compose up -d --no-deps coding-claw` (mit denselben Override-Dateien
   wie bisher), warten bis `healthy`. Die neue Version migriert den Zustand beim ersten Start selbst.
4. **Fester Schritt direkt danach, vor jedem Abo-Aufruf:**
   - `docker exec coding-claw openclaw cron list --all` aufrufen. Alles, was die Migration neu angelegt hat
     (z. B. „Memory Dreaming“, aus Heartbeats migrierte „Proactive check“), mit
     `docker exec coding-claw openclaw cron disable <id>` abschalten. Danach darf keine Automation aktiv sein.
   - `thinkingDefault` je Agent ausdruecklich auf `adaptive` setzen
     (`openclaw config set "agents.entries.<agent>.thinkingDefault" adaptive`), statt sich auf den
     Standard der Version zu verlassen.
5. Erst danach der erste Abo-Aufruf: eine kurze Testfrage an `openclaw/app-tester` (ohne Werkzeug).
   Scheitert sie, wiederholt OpenClaw intern bis zu acht Mal - danach anhalten, nicht weiter probieren.
6. Zurueck: alte Image-Version und das gesicherte Volumen einspielen (der migrierte Zustand ist mit der
   alten Version nicht lesbar).

## Variablen (nur Namen)

- `CODING_CLAW_GATEWAY_TOKEN` - Bearer-Token des Gateways (in `.env` auf der VM, am PC fuer den Dienst).
- `CODING_PRUEFHAND_SCHLUESSEL` - Bearer-Schluessel des MCP-Endpunkts der pruefhand (Compose gibt ihn nur an
  die pruefhand, `saat.sh` traegt ihn in die Config von coding-claw).
- Abo-Token: keine Variable; per `paste-token` ins Volumen (Schritt 5), erzeugt mit `claude setup-token`.

**Eigener Token:** das Abo-Token gehoert nur coding-claw. Nicht den Token anderer Laeden
wiederverwenden (getrennte Nutzung, einzeln widerrufbar). Werte stehen nie im Repo.

## Grenzen

- `app-tester` darf nur die elf Werkzeuge der pruefhand; kein Fallback-Modell.
- Das Gateway ist nur an `127.0.0.1` der VM gebunden; `pruefhand` hat keine veroeffentlichten Ports.
- Nur `pruefhand` haengt im Netz `coding-pruefung` (dort sind auch die Sandbox und damit die App unter Test);
  `coding-claw` erreicht sie ueber das Compose-Netz. Der MCP-Endpunkt verlangt zusaetzlich den Bearer-Schluessel.
- Je Testlauf beginnt die pruefhand frisch: `pruefung.py` legt beim Leeren des Volumens die Marke
  `/pruefung/.neu` ab; beim naechsten Aufruf setzt sie Zaehler (60), Puffer und Screenshot-Nummern zurueck.
- Speicher: `coding-claw` 2 GB (ab OpenClaw 2026.12.1; mit 1 GB bleibt der Gateway nach der Migration
  ungesund), `pruefhand` 256 MB.
- Vor dem Einschalten von `CODING_AUTOTEST_AN` pruefen, dass Port 18990 am PC frei ist: ist er belegt, scheitert `ExitOnForwardFailure` und der ganze Vorschau-Tunnel (auch noVNC und App) kommt nicht zustande.
