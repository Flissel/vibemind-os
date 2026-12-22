#!/usr/bin/env bash
# Richtet den Dienstschluessel des Werkzeug-Dienstes (rowboat-werkzeuge) ein: erzeugt ihn auf dem Rechner der
# Zentrale (nicht am PC, nicht aus dem Tresor) und traegt ihn an beiden Stellen ein:
#   * ~/rowboat-headless/werkzeuge.env    Zeile WERKZEUGE_ZUGANG=<schluessel> (env_file des Dienstes)
#   * ~/rowboat-data/config/mcp.json      mcpServers.vibemind-werkzeuge.headers.Authorization = "Bearer <schluessel>"
# Startet NICHTS neu. Rowboat liest mcp.json bei jedem Aufruf neu und sendet die Kopfzeile ab dem naechsten Aufruf;
# danach fehlt nur noch, den Dienst rowboat-werkzeuge neu zu erzeugen (README "Dienstschluessel einrichten").
#
#   bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh          einrichten; ein selbst erzeugter Wert bleibt
#   bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh --neu    neuen Schluessel erzeugen und ueberall ersetzen
#
# Pfade fuer Tests uebersteuerbar: WERKZEUGE_ENV, ROWBOAT_MCP_JSON.
#
# Sicherheit:
# * Der Schluessel wird nie ausgegeben, auch nicht teilweise; Ablaufverfolgung bleibt aus.
# * Er geht nie als Argument an ein Programm (Prozessliste), an python3 nur ueber die Umgebung.
# * Weiterverwendet wird nur ein Wert, den dieses Skript erzeugt haben kann (genau 64 Hex-Kleinbuchstaben). Alles
#   andere wird ersetzt: compose wertet in env_file Anfuehrungszeichen und $ aus, in mcp.json stuende der Wert
#   woertlich.
# * Nur der Eintrag unter mcpServers zaehlt (nur den liest Rowboat).
# * Gehoert mcp.json oder eine vorhandene werkzeuge.env einem anderen Benutzer: Abbruch (das Ersetzen legt die Datei
#   mit 0600 fuer den Aufrufer neu an, der andere koennte sie danach nicht mehr lesen).
# * Erst wenn beide neuen Inhalte fertig berechnet sind, wird geschrieben, und nur die Datei, die sich aendert:
#   umask 077; Env-Datei mit Sicherung (600), neue Datei im selben Ordner (600), mv darueber, nur die juengste
#   Sicherung bleibt (wie werkzeuge-zugang-eintragen.sh); mcp.json ueber .mcp.json.neu (Rest erst loeschen, dann mit
#   O_EXCL und 0600 anlegen), dann ersetzen. Nur die Zeile WERKZEUGE_ZUGANG= bzw. nur der Eintrag vibemind-werkzeuge
#   aendert sich.
# * Das Skript sperrt die Dateien nicht: nicht zweimal gleichzeitig laufen lassen und waehrenddessen die MCP-Server
#   nicht ueber Rowboats Oberflaeche aendern.
set +x
set -euo pipefail
umask 077

ENV_DATEI="${WERKZEUGE_ENV:-$HOME/rowboat-headless/werkzeuge.env}"
MCP_JSON="${ROWBOAT_MCP_JSON:-$HOME/rowboat-data/config/mcp.json}"
PROJEKT="$(dirname "$ENV_DATEI")"
MCP_ORDNER="$(dirname "$MCP_JSON")"
NEU_JSON="$MCP_ORDNER/.mcp.json.neu"

neu=0
if [ "$#" -eq 1 ] && [ "$1" = "--neu" ]; then
  neu=1
elif [ "$#" -ne 0 ]; then
  echo "Aufruf: bash $0 [--neu]  (ohne Angabe: einrichten, wenn noch keiner da ist; --neu: neuen Schlüssel erzeugen und überall ersetzen)" >&2
  exit 2
fi

# Hilfsprogramm fuer python3; Werte nur ueber die Umgebung (MODUS, ENV_DATEI, NEU_ENV, MCP_JSON, NEU_JSON, SCHLUESSEL).
# Exit 3: mcp.json nicht lesbar oder kein JSON, 4: Eintrag vibemind-werkzeuge unter mcpServers fehlt, 5: sonst.
read -r -d '' PY <<'PY' || true
import json, os, re, sys

NAME = b"WERKZEUGE_ZUGANG="
EINTRAG = "vibemind-werkzeuge"


def env_zeilen():
    try:
        with open(os.environ["ENV_DATEI"], "rb") as f:
            return f.read().splitlines(keepends=True)
    except FileNotFoundError:
        return []


def eintrag_suchen():
    try:
        with open(os.environ["MCP_JSON"], encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        sys.exit(3)
    server = cfg.get("mcpServers") if isinstance(cfg, dict) else None
    if not isinstance(server, dict) or not isinstance(server.get(EINTRAG), dict):
        sys.exit(4)          # nur mcpServers zaehlt; ein Eintrag auf oberster Ebene wird von Rowboat ignoriert
    return cfg, server[EINTRAG]


def main():
    modus = os.environ["MODUS"]
    if modus == "pruefen":
        eintrag_suchen()
    elif modus == "alt":
        # Der zuletzt stehende Wert gilt (wie beim Lesen von env_file); nur ein selbst erzeugter bleibt.
        werte = [z[len(NAME):] for z in env_zeilen() if z.startswith(NAME)]
        if werte:
            try:
                w = werte[-1].decode("ascii").strip()
            except UnicodeDecodeError:
                w = ""
            if re.fullmatch(r"[0-9a-f]{64}", w):
                sys.stdout.write(w)
    elif modus == "env":
        neue = NAME + os.environ["SCHLUESSEL"].encode("ascii") + b"\n"
        aus, ersetzt = [], False
        for z in env_zeilen():
            if z.startswith(NAME):
                if not ersetzt:
                    aus.append(neue)
                    ersetzt = True
                continue
            aus.append(z)
        if not ersetzt:
            if aus and not aus[-1].endswith((b"\n", b"\r")):
                aus.append(b"\n")
            aus.append(neue)
        with open(os.environ["NEU_ENV"], "wb") as f:
            f.write(b"".join(aus))
            f.flush()
            os.fsync(f.fileno())
    elif modus == "json":
        cfg, eintrag = eintrag_suchen()
        kopf = eintrag.get("headers")
        if not isinstance(kopf, dict):
            kopf = eintrag["headers"] = {}
        for name in [n for n in kopf if isinstance(n, str) and n.lower() == "authorization"]:
            del kopf[name]
        kopf["Authorization"] = "Bearer " + os.environ["SCHLUESSEL"]
        neu = os.environ["NEU_JSON"]
        try:
            os.unlink(neu)
        except FileNotFoundError:
            pass
        with os.fdopen(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8",
                       newline="\n") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
    else:
        sys.exit(5)


try:
    main()
except SystemExit:
    raise
except BaseException:
    sys.exit(5)          # keine Ablaufmeldung: sie koennte Inhalte zeigen
PY

hilfe() {
  MCP_JSON="$MCP_JSON" ENV_DATEI="$ENV_DATEI" NEU_JSON="$NEU_JSON" python3 -c "$PY"
}

# 1) Voraussetzungen. Fehlt etwas, wird nichts geaendert.
if [ ! -d "$PROJEKT" ]; then
  echo "Ordner $PROJEKT fehlt – abgebrochen, nichts geändert." >&2
  exit 1
fi
if [ ! -f "$MCP_JSON" ]; then
  echo "$MCP_JSON fehlt – abgebrochen, nichts geändert." >&2
  exit 1
fi
if [ ! -O "$MCP_JSON" ]; then
  echo "$MCP_JSON gehört einem anderen Benutzer – abgebrochen, nichts geändert." >&2
  exit 1
fi
if [ -e "$ENV_DATEI" ] && [ ! -O "$ENV_DATEI" ]; then
  echo "$ENV_DATEI gehört einem anderen Benutzer – abgebrochen, nichts geändert." >&2
  exit 1
fi
rc=0
MODUS=pruefen hilfe || rc=$?
case "$rc" in
  0) ;;
  4) echo "In $MCP_JSON fehlt der Eintrag vibemind-werkzeuge unter mcpServers – abgebrochen, nichts geändert." >&2; exit 1 ;;
  3) echo "$MCP_JSON lässt sich nicht lesen oder ist kein gültiges JSON – abgebrochen, nichts geändert." >&2; exit 1 ;;
  *) echo "$MCP_JSON ließ sich nicht prüfen – abgebrochen, nichts geändert." >&2; exit 1 ;;
esac

# 2) Schluessel: einen selbst erzeugten vorhandenen weiterverwenden (ausser mit --neu), sonst einen neuen erzeugen.
schluessel=""
if [ "$neu" = 0 ]; then
  schluessel="$(MODUS=alt hilfe)" || schluessel=""
fi
if [ -z "$schluessel" ]; then
  schluessel="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" || schluessel=""
  schluessel="${schluessel%$'\r'}"
  if ! [[ $schluessel =~ ^[0-9a-f]{64}$ ]]; then
    echo "Der Schlüssel ließ sich nicht erzeugen (python3) – abgebrochen, nichts geändert." >&2
    exit 1
  fi
fi

# 3) Beide neuen Inhalte berechnen (Zwischendateien mit 0600), noch nichts ersetzen. HALB: eine Sicherung, deren
#    werkzeuge.env noch nicht ersetzt ist; bricht cp ab oder scheitert mv, raeumt der trap sie weg.
HALB=""
NEU_ENV="$(mktemp "$PROJEKT/.werkzeuge.env.neu.XXXXXX")"
trap 'rm -f -- "$NEU_ENV" "$NEU_JSON" ${HALB:+"$HALB"}' EXIT
if ! MODUS=env NEU_ENV="$NEU_ENV" SCHLUESSEL="$schluessel" hilfe \
    || ! MODUS=json SCHLUESSEL="$schluessel" hilfe; then
  echo "Die neuen Inhalte ließen sich nicht berechnen – abgebrochen, nichts geändert." >&2
  exit 1
fi
unset schluessel
chmod 600 "$NEU_ENV" "$NEU_JSON"

# 4) Nur ersetzen, was sich aendert.
env_anders=1
if [ -f "$ENV_DATEI" ] && cmp -s "$NEU_ENV" "$ENV_DATEI"; then
  env_anders=0
fi
json_anders=1
if cmp -s "$NEU_JSON" "$MCP_JSON"; then
  json_anders=0
fi

if [ "$env_anders" = 1 ]; then
  SICHERUNG=""
  if [ -f "$ENV_DATEI" ]; then
    stempel="$(date +%Y%m%d-%H%M%S)"
    SICHERUNG="$ENV_DATEI.vor-dienstschluessel-$stempel"
    [ -e "$SICHERUNG" ] && SICHERUNG="$SICHERUNG-$$"
    # HALB bleibt gesetzt, bis werkzeuge.env ersetzt ist: bricht cp ab oder scheitert mv, loescht der trap die
    # Sicherung (sonst laege eine weitere Kopie der Schluessel herum, obwohl sich nichts geaendert hat).
    HALB="$SICHERUNG"
    cp "$ENV_DATEI" "$SICHERUNG"
    chmod 600 "$SICHERUNG"
  fi
  if ! mv -f "$NEU_ENV" "$ENV_DATEI"; then
    echo "werkzeuge.env ließ sich nicht ersetzen – abgebrochen, werkzeuge.env und mcp.json sind unverändert." >&2
    exit 1
  fi
  HALB=""
  # Nur die juengste Sicherung behalten (jede alte Sicherung ist eine weitere Kopie der Schluessel).
  if [ -n "$SICHERUNG" ]; then
    for alt in "$ENV_DATEI".vor-*; do
      if [ -f "$alt" ] && [ "$alt" != "$SICHERUNG" ]; then
        rm -f -- "$alt"
      fi
    done
  fi
fi
if [ "$json_anders" = 1 ] && ! mv -f "$NEU_JSON" "$MCP_JSON"; then
  if [ "$env_anders" = 1 ]; then
    echo "werkzeuge.env ist schon ersetzt, aber mcp.json ließ sich nicht schreiben. Bitte das Skript noch einmal ohne --neu laufen lassen: es verwendet den Schlüssel aus werkzeuge.env weiter." >&2
  else
    echo "mcp.json ließ sich nicht schreiben – abgebrochen, werkzeuge.env war schon richtig und ist unverändert." >&2
  fi
  exit 1
fi

if [ "$env_anders" = 0 ] && [ "$json_anders" = 0 ]; then
  echo "Dienstschlüssel war schon eingetragen: werkzeuge.env und mcp.json unverändert."
else
  echo "Dienstschlüssel eingetragen: werkzeuge.env und mcp.json."
fi
echo "Noch nichts neu gestartet. Es fehlt ein Schritt, nur mit Ja des Betreibers:"
echo "den Dienst rowboat-werkzeuge neu erzeugen (README „Dienstschlüssel einrichten“)."
