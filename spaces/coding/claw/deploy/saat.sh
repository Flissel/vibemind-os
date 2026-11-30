#!/usr/bin/env bash
# deploy/saat.sh - legt config/openclaw.json ins Volumen coding-claw-state (wie sales-claw
# deploy/gateway-saat.sh). Ohne `_kommentar`-Schluessel und mit gateway.auth.token aus der .env
# neben docker-compose.yml (Name CODING_CLAW_GATEWAY_TOKEN). Das Token erscheint weder in der
# Ausgabe noch in einer Befehlszeile: Python liest es aus der .env und schreibt die Datei ueber stdin.
#
# Aufruf: deploy/saat.sh            Probelauf, schreibt nichts
#         deploy/saat.sh --wirklich schreibt, bricht ab, wenn im Volumen schon eine Config liegt
#         deploy/saat.sh --neu      ersetzt eine vorhandene Config bewusst
set -euo pipefail

WURZEL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SAAT="$WURZEL/config/openclaw.json"
ENV_DATEI="$WURZEL/.env"
VOLUMEN="coding-claw-state"
MODUS="${1:-}"

[ -f "$ENV_DATEI" ] || { echo "ABBRUCH: $ENV_DATEI fehlt (Vorlage .env.example)." >&2; exit 1; }
docker volume inspect "$VOLUMEN" >/dev/null 2>&1 \
  || { echo "ABBRUCH: Volumen $VOLUMEN fehlt - zuerst 'docker compose create'." >&2; exit 1; }

if docker run --rm -v "$VOLUMEN:/v" busybox test -f /v/openclaw.json 2>/dev/null \
   && [ "$MODUS" != "--neu" ]; then
  echo "ABBRUCH: $VOLUMEN hat bereits ein openclaw.json - nicht angefasst (--neu ersetzt es)." >&2
  exit 1
fi

ANGEPASST="$(python3 - "$SAAT" "$ENV_DATEI" <<'PYEOF'
import json, sys

def ohne_kommentare(o):
    if isinstance(o, dict):
        return {k: ohne_kommentare(v) for k, v in o.items() if not k.startswith("_kommentar")}
    if isinstance(o, list):
        return [ohne_kommentare(x) for x in o]
    return o

saat = ohne_kommentare(json.load(open(sys.argv[1], encoding="utf-8")))
token = ""
for zeile in open(sys.argv[2], encoding="utf-8"):
    zeile = zeile.strip()
    if zeile.startswith("CODING_CLAW_GATEWAY_TOKEN="):
        token = zeile.split("=", 1)[1].strip().strip('"').strip("'")
if not token:
    sys.exit("ABBRUCH: CODING_CLAW_GATEWAY_TOKEN ist in der .env leer.")
saat.setdefault("gateway", {}).setdefault("auth", {})["token"] = token
sys.stderr.write("  gateway.auth.token: aus der .env gesetzt (Wert nicht gezeigt)\n")
print(json.dumps(saat, ensure_ascii=False, indent=2))
PYEOF
)"

if [ "$MODUS" != "--wirklich" ] && [ "$MODUS" != "--neu" ]; then
  echo "== PROBELAUF - nichts geschrieben (mit --wirklich ausfuehren) =="
  echo "  Ziel: $VOLUMEN:/openclaw.json ($(printf '%s' "$ANGEPASST" | wc -c) Zeichen)"
  exit 0
fi

# uid 1000 = Benutzer node im OpenClaw-Image.
printf '%s\n' "$ANGEPASST" | docker run --rm -i -v "$VOLUMEN:/v" busybox \
  sh -c 'cat > /v/openclaw.json && chown 1000:1000 /v/openclaw.json && chmod 600 /v/openclaw.json'
echo "  gesaet: $VOLUMEN:/openclaw.json"
echo
echo "Noch ohne Abo-Anmeldung. Einmal, vom Betreiber:"
echo "  docker exec -it coding-claw openclaw models auth paste-token --provider anthropic"
