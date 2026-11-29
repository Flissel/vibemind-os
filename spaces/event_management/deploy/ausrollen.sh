#!/usr/bin/env bash
# deploy/ausrollen.sh -- Ausrollen des Event-Systems (Etappe 4, Teil B) in Phasen, jede mit
# eigenem OK und eigenem Rueckweg. Anleitung, OK-Punkte, Abbruchkriterien: deploy/ausrollen.md.
#
#   bash deploy/ausrollen.sh --ich-habe-ok <phase> [argument]
#   bash deploy/ausrollen.sh --ich-habe-ok zurueck <phase> [argument]
#
# OHNE --ich-habe-ok TUT DAS SKRIPT NICHTS: Es prueft nur seine Argumente (Shell-Builtins)
# und endet mit 2, bevor irgendein Programm laeuft. Den Schalter setzt nur, wer Felix' OK
# fuer genau diese Phase und den Claim (WORKBOARD bzw. maschinenweite Koordination) hat.
#
# Phasen in dieser Reihenfolge (Abschluss-Review F-3). Jede erfolgreiche Phase schreibt
# laufzeit/ausrollen/<phase>.ok; ohne die Stempel aller Vorphasen bricht eine Phase mit dem
# Namen der fehlenden ab. Die beiden bauen-Varianten verlangen nur `pruefen` und sind
# voneinander unabhaengig; alle spaeteren Phasen verlangen beide.
#   pruefen        Vorbedingungen messen, nichts aendern (PG >= 15, Images, werte.local.json,
#                  laufzeit/-Dateien 0600, Claim, .14 frei, Python-Umgebung, Repo-Pfad der Units).
#   bauen system   genau EIN Image je Aufruf, gedeckelt (klassischer Builder, --memory).
#   bauen web      dito. Danach misst Task 7 (deploy/messen.md, braucht tags.env und das
#                  System-Image), erst dann geht es weiter.
#   sichern        pg_dump -n event und openclaw.json des Claw nach laufzeit/sicherung/.
#   migrieren      db/anwenden.py als supabase_admin (DSN nur aus EVENT_ADMIN_DSN_FILE).
#   shim           Shim-Image mit dem neuen claude_budget.py (80-%-Warnung) aus
#                  EVENT_SHIM_BAUKONTEXT bauen (Pflicht, Rezept in ausrollen.md; ohne ihn
#                  Abbruch); nur den Shim neu anlegen. Rueckweg: vorheriges Image.
#   dienste        compose --profile event-system up -d event-api event-mcp event-web.
#   tailnet        tailscale serve fuer event-web (danach: Schluessel, erster Betreiber,
#                  Firma und Legacy-Eintrag, siehe ausrollen.md).
#   anbinden       Hinweis, dann deploy/anbinden.sh; die 7 Zeilen kommen ueber stdin. Stoppt
#                  vorher bereitstellung.timer (der Arbeiter schreibt openclaw.json);
#                  `timer` startet ihn wieder.
#   timer          bereitstellung und nachrichten als systemd-Timer installieren, starten.
#   zurueck <phase>  Rueckweg der Phase (nur, wenn keine spaetere Phase mehr gestempelt ist).
#
# Tags: EVENT_SYSTEM_TAG und EVENT_WEB_TAG verlangt das Compose bei JEDEM Aufruf. Ort: die
# nicht geheime Datei laufzeit/ausrollen/tags.env. `bauen` legt sie an (Git-Kurz-SHA,
# oder die beiden Variablen aus der Umgebung); alle anderen Phasen lesen sie und exportieren
# die Variablen an ihre Kinder. Weicht eine gesetzte Variable davon ab: Abbruch.
#
# Werte (Schluessel, Tokens, DSN) nur ueber stdin oder 0600-Dateien, nie als Argument, nie
# in einer Ausgabe. Ausgaben nennen nur Namen und Zustaende.
set -eu
umask 077

# --- 0. Schalter: nur Builtins, vor allem anderen ----------------------------------
OK=nein
ARGUMENTE=()
for a in "$@"; do
  case "$a" in
    --ich-habe-ok) OK=ja ;;
    *) ARGUMENTE+=("$a") ;;
  esac
done
if [ "$OK" != ja ]; then
  echo "ausrollen.sh tut ohne --ich-habe-ok nichts (Ausrollen nur mit Felix' OK je Phase)." >&2
  echo "Erst OK und Claim, dann: bash deploy/ausrollen.sh --ich-habe-ok <phase>" >&2
  echo "Anleitung: deploy/ausrollen.md" >&2
  exit 2
fi
set -- "${ARGUMENTE[@]+"${ARGUMENTE[@]}"}"
set -o pipefail

# --- 1. Feste Ziele ---------------------------------------------------------------------
cd "$(dirname "$0")/.."
SPACE=$(pwd)
REPO=$(cd ../.. && pwd)
PYTHONPATH="$REPO"
export PYTHONPATH

CLAW=event-management-claw
SHIM=event-management-shim
SHIM_E=event-management-shim-empfang  # eigener Shim (eigenes Budget) nur fuer den Empfang main
PROJEKT=event-management             # Compose-Projekt (name: in docker-compose.yml) = Live-Stack
NETZ=${PROJEKT}_event-agent          # Compose setzt den Projektnamen vor den Netznamen
MCP_IP=10.250.10.14
LZ=laufzeit
ST=$LZ/ausrollen
SICH=$LZ/sicherung
ADMIN_DSN_DATEI=${EVENT_ADMIN_DSN_FILE:-$LZ/admin-dsn}
BAU_SPEICHER=${AUSROLLEN_BAU_SPEICHER:-4g}
MEMINFO=${AUSROLLEN_MEMINFO:-/proc/meminfo}
ETC=${AUSROLLEN_ETC:-/etc/event-management}
# Python der Host-Schritte und der Units: eigene Umgebung des Space (Debian-Python ist
# "externally managed" und hat kein pip). Anlegen: ausrollen.md, Abschnitt "Vorher".
PY_SOLL=$SPACE/.venv/bin/python
PY=${AUSROLLEN_PYTHON:-$PY_SOLL}
SYSTEMD=${AUSROLLEN_SYSTEMD:-/etc/systemd/system}
TAILNET_PORT=${AUSROLLEN_TAILNET_PORT:-3170}
PHASEN="pruefen bauen-system bauen-web sichern migrieren shim dienste tailnet anbinden timer"
PGENV=$ST/pg.env
# psql/pg_dump: vom Host oder aus einem Postgres-Image (--network host), wenn der Host keine
# passenden Werkzeuge hat (pg_dump muss mindestens die Hauptversion des Servers haben).
# Image aus EVENT_PG_IMAGE oder aus der nicht geheimen Datei laufzeit/ausrollen/pg-image.
PG_IMAGE=${EVENT_PG_IMAGE:-}
if [ -z "$PG_IMAGE" ] && [ -f "$ST/pg-image" ]; then PG_IMAGE=$(tr -d '[:space:]' < "$ST/pg-image"); fi
STAT=${AUSROLLEN_STAT:-stat}   # Messprogramme (nur Tests ersetzen sie)
CURL=${AUSROLLEN_CURL:-curl}
FLOCK=${AUSROLLEN_FLOCK:-flock}
GESUND_VERSUCHE=${AUSROLLEN_GESUND_VERSUCHE:-75}   # je 2 s: 150 s
case "$GESUND_VERSUCHE" in
  ''|*[!0-9]*) echo "ABBRUCH: AUSROLLEN_GESUND_VERSUCHE muss eine Zahl sein." >&2; exit 1 ;;
esac

# Test-Haken (Pfade/Programme ersetzbar): laut melden, nur Namen. BAU_SPEICHER und
# TAILNET_PORT sind Einstellungen, keine Haken.
HAKEN=""
for _v in $(compgen -v AUSROLLEN_); do
  case "$_v" in
    AUSROLLEN_BAU_SPEICHER|AUSROLLEN_TAILNET_PORT) ;;
    *) HAKEN="$HAKEN $_v" ;;
  esac
done
if [ -n "$HAKEN" ]; then
  echo "ACHTUNG: Test-Haken gesetzt:$HAKEN (im Betrieb nie setzen)" >&2
fi
# Speicherdeckel: Zahl + m|g, hoechstens 8g.
if [[ "$BAU_SPEICHER" =~ ^[1-9][0-9]*[mg]$ ]]; then
  _n=${BAU_SPEICHER%[mg]}
  if [ "${BAU_SPEICHER: -1}" = g ]; then _n=$((_n * 1024)); fi
  [ "$_n" -le 8192 ] || { echo "ABBRUCH: AUSROLLEN_BAU_SPEICHER darf hoechstens 8g sein." >&2; exit 1; }
else
  echo "ABBRUCH: AUSROLLEN_BAU_SPEICHER muss Zahl plus m oder g sein (z. B. 4g, hoechstens 8g)." >&2
  exit 1
fi

modus_von() { "$STAT" -c %a "$1"; }
abbruch() { echo "ABBRUCH: $*" >&2; exit 1; }
info() { echo "$*"; }
pgenv_weg() { rm -f "${PGENV:?}" "${PGENV:?}.docker" "${PGENV:?}.docker.pgpass"; }
trap pgenv_weg EXIT

# Compose-Projekt und -Dienst eines Containers (Labels) als "<projekt>/<dienst>"; Exit != 0,
# wenn es den Container nicht gibt.
compose_projekt_von() {
  docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}/{{index .Config.Labels "com.docker.compose.service"}}' "$1" 2>/dev/null
}
# Je vorhandenem Container (Claw, beide Shims), der NICHT Dienst <container> im Projekt
# $PROJEKT ist (Dienst- = Containername in docker-compose.yml), eine Zeile
# "<container> <projekt>/<dienst>". Sonst haenge Compose die Container nicht um, sondern
# scheiterte an den Namen und Netzen des Live-Stacks oder legte leere Volumes an.
fremde_projekte() {
  local c p
  for c in "$CLAW" "$SHIM" "$SHIM_E"; do
    p=$(compose_projekt_von "$c") || continue
    [ "$p" = "$PROJEKT/$c" ] || echo "$c ${p:-ohne-projekt}"
  done
}
# Kopie der openclaw.json des Claw aus `sichern` (nur .json, nicht die Marke .keine).
neueste_claw_json() { ls -1 "$SICH"/openclaw-*.json 2>/dev/null | sort | tail -1 || true; }
# App (laufzeit/event-telegram-token) und Claw muessen denselben Bot nutzen, sonst schickt die
# App ueber einen anderen Bot, als der Claw liest. 0 gleich, 1 ungleich, 2 fehlt/keine Kopie.
bot_vergleich() {
  local j rc=0
  j=$(neueste_claw_json)
  [ -n "$j" ] || return 2
  "$PY" deploy/pg_hilfe.py bot-gleich "$LZ/event-telegram-token" "$j" </dev/null >/dev/null 2>&1 || rc=$?
  return "$rc"
}

projekt_verlangen() {
  local f
  f=$(fremde_projekte)
  [ -z "$f" ] || abbruch "Compose-Projekt: $(printf '%s' "$f" | tr '\n' ';' | sed 's/;$//') statt $PROJEKT (Umzug des Live-Stacks: ausrollen.md)"
}

shim_image() { grep -m1 -o 'event-management/shim:[A-Za-z0-9_.-]*' docker-compose.yml; }
claw_image() { grep -m1 -o 'ghcr.io/openclaw/openclaw:[A-Za-z0-9_.-]*' docker-compose.yml; }

# --- 2. Stempel und Reihenfolge ---------------------------------------------------------
stempel() { printf '%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$ST/$1.ok"; }
stempel_weg() { rm -f "${ST:?}/${1:?}.ok"; }
# Die jeweils andere bauen-Variante (F-3: beide sind voneinander unabhaengig).
geschwister() {
  case "$1" in
    bauen-system) echo bauen-web ;;
    bauen-web) echo bauen-system ;;
  esac
}

# Ruling T6-a: jede Phase loescht vor ihrer Arbeit den eigenen Stempel und die aller
# spaeteren Phasen; ein gescheiterter Wiederholungslauf hinterlaesst so keinen alten Stempel.
# Ausnahme (F-3): ein Neubau laesst den Stempel der anderen bauen-Variante stehen.
eigene_und_spaetere_stempel_weg() {
  local q ab=0 andere
  andere=$(geschwister "$1")
  for q in $PHASEN; do
    [ "$q" = "$1" ] && ab=1
    [ -n "$andere" ] && [ "$q" = "$andere" ] && continue
    if [ "$ab" = 1 ]; then stempel_weg "$q"; fi
  done
}

vorphasen() {
  local p out="" andere
  andere=$(geschwister "$1")
  for p in $PHASEN; do
    [ "$p" = "$1" ] && break
    [ -n "$andere" ] && [ "$p" = "$andere" ] && continue
    out="$out $p"
  done
  echo "$out"
}

verlange_vorphasen() {
  local p
  for p in $(vorphasen "$1"); do
    [ -f "$ST/$p.ok" ] || abbruch "Vorphase $p fehlt (laufzeit/ausrollen/$p.ok). Erst: --ich-habe-ok ${p/-/ }"
  done
}

# --- 3. Tags ------------------------------------------------------------------------------
tags_pruefen() {
  local k v
  for k in EVENT_SYSTEM_TAG EVENT_WEB_TAG; do
    v=${!k:-}
    [[ "$v" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || abbruch "$k fehlt oder ist ungueltig (laufzeit/ausrollen/tags.env, erst 'bauen')"
  done
}

tags_laden() {
  local f="$ST/tags.env" k v cur
  if [ -f "$f" ]; then
    while IFS='=' read -r k v || [ -n "$k" ]; do
      v=${v%$'\r'}
      case "$k" in
        EVENT_SYSTEM_TAG|EVENT_WEB_TAG)
          cur=${!k:-}
          if [ -n "$cur" ] && [ "$cur" != "$v" ]; then abbruch "$k in der Umgebung weicht von $f ab"; fi
          printf -v "$k" '%s' "$v"
          export "$k" ;;
      esac
    done < "$f"
  fi
  tags_pruefen
  export EVENT_SYSTEM_TAG EVENT_WEB_TAG
}

tags_anlegen() {
  local t=""
  if [ ! -f "$ST/tags.env" ]; then
    t=$(git -C "$REPO" rev-parse --short=8 HEAD 2>/dev/null) || t=""
    : "${EVENT_SYSTEM_TAG:=$t}"
    : "${EVENT_WEB_TAG:=$t}"
    tags_pruefen
    printf 'EVENT_SYSTEM_TAG=%s\nEVENT_WEB_TAG=%s\n' "$EVENT_SYSTEM_TAG" "$EVENT_WEB_TAG" > "$ST/tags.env"
    info "tags.env: angelegt (Tags nur Namen, kein Geheimnis)"
  fi
  tags_laden
}

# --- 4. Datenbank-Zugang ohne Geheimnis im Argument -----------------------------------------
pg_bereit() {
  "$PY" deploy/pg_hilfe.py env "$ADMIN_DSN_DATEI" "$PGENV" >/dev/null || return 1
  if [ -n "$PG_IMAGE" ]; then
    "$PY" deploy/pg_hilfe.py env "$ADMIN_DSN_DATEI" "$PGENV.docker" --docker >/dev/null || return 1
  fi
}
# pg_mit <programm> <argumente>: psql/pg_dump mit dem Zugang aus der Env-Datei (nie im Argument).
pg_mit() {
  if [ -n "$PG_IMAGE" ]; then
    local prog=$1; shift
    # Passwort nur als schreibgeschuetzt eingehaengte pgpass-Datei, nie in der Container-Umgebung;
    # --pull never: ein fehlendes Image wird nie still nachgeladen (fail-closed).
    docker run --rm -i --pull never --network host --env-file "./$PGENV.docker" \
      -v "$SPACE/$PGENV.docker.pgpass:/run/pgpass:ro" --entrypoint "$prog" "$PG_IMAGE" "$@"
  else
    ( set -a; . "./$PGENV"; set +a; "$@" )
  fi
}
pg_version_num() { pg_mit psql -Atq -c 'show server_version_num' </dev/null 2>/dev/null || echo 0; }
pg_dump_haupt() { { pg_mit pg_dump --version </dev/null 2>/dev/null || true; } | sed -n 's/.*(PostgreSQL) \([0-9]*\).*/\1/p' | head -1; }

# --- 5. Phasen ----------------------------------------------------------------------------------

phase_pruefen() {
  local FEHLER=0 k f
  ok() { echo "ok     $1"; }
  fehlt() { echo "FEHLT  $1"; FEHLER=$((FEHLER + 1)); }

  if [ -s "$ST/claim" ]; then ok "Claim gesetzt (laufzeit/ausrollen/claim)"
  else fehlt "Claim (WORKBOARD/Koordination eintragen, dann Verweis in laufzeit/ausrollen/claim)"; fi

  # werte.local.json: jeder Schluessel der Vorlage mit nicht leerem Textwert
  if [ -f werte.local.json ]; then
    local leer=0
    for k in $(sed -n 's/^[[:space:]]*"\([A-Z_][A-Z_]*\)"[[:space:]]*:.*/\1/p' werte.beispiel.json); do
      if ! grep -Eq "\"$k\"[[:space:]]*:[[:space:]]*\"[^\"]+\"" werte.local.json; then
        fehlt "werte.local.json: Wert fuer $k"; leer=1
      fi
    done
    [ "$leer" = 0 ] && ok "werte.local.json vollstaendig"
  else
    fehlt "werte.local.json"
  fi

  # laufzeit/-Dateien: da und 0600
  for f in "$ADMIN_DSN_DATEI" "$LZ/event-app-dsn" "$LZ/event-sitzung-geheimnis" \
           "$LZ/event-telegram-token" "$LZ/event-smtp-passwort" "$LZ/event-app.env" \
           "$LZ/event-vibemind-schluessel" "$LZ/claude-token"; do
    if [ ! -f "$f" ]; then fehlt "$f fehlt"
    elif [ "$(modus_von "$f")" != 600 ]; then fehlt "$f hat nicht 0600"
    else ok "$f (0600)"; fi
  done

  # Images: Shim und Claw muessen da sein; system/web baut `bauen`
  for k in "$(shim_image)" "$(claw_image)"; do
    if docker image inspect "$k" >/dev/null 2>&1; then ok "Image $k"; else fehlt "Image $k"; fi
  done
  if [ -f "$ST/tags.env" ]; then
    tags_laden
    for k in "event-management/system:$EVENT_SYSTEM_TAG" "event-management/web:$EVENT_WEB_TAG"; do
      if docker image inspect "$k" >/dev/null 2>&1; then ok "Image $k"; else info "offen  Image $k (kommt mit 'bauen')"; fi
    done
  else
    info "offen  Images system/web (kommen mit 'bauen')"
  fi

  # Vorhandene Container gehoeren zum Compose-Projekt des Repos (Live-Stack, Umzug)
  local fremd
  fremd=$(fremde_projekte)
  if [ -z "$fremd" ]; then ok "Compose-Projekt $PROJEKT (vorhandene Container passen)"
  else
    while read -r k f; do
      fehlt "Container $k ist Compose-Projekt/Dienst $f, erwartet $PROJEKT/$k (Umzug: ausrollen.md)"
    done <<EOF
$fremd
EOF
  fi

  # Derselbe Bot fuer App und Claw (Vergleich mit der Kopie aus `sichern`)
  local brc=0
  bot_vergleich || brc=$?
  case "$brc" in
    0) ok "Bot von event-telegram-token = Bot des Claw" ;;
    1) fehlt "Bot von $LZ/event-telegram-token ist nicht der Bot des Claw (Umzug: ausrollen.md)" ;;
    *) if [ -n "$(neueste_claw_json)" ]; then fehlt "Bot-Vergleich: Token oder botToken in der Sicherung fehlt"
       else info "offen  Bot-Vergleich (nach sichern)"; fi ;;
  esac

  # .14 im Netz event-agent frei (nur Lesen)
  local belegt
  if belegt=$(docker network inspect "$NETZ" -f '{{range .Containers}}{{.Name}} {{.IPv4Address}}{{"\n"}}{{end}}' 2>/dev/null); then
    if printf '%s\n' "$belegt" | grep -F "$MCP_IP/" | grep -qv '^event-mcp '; then
      fehlt "Adresse $MCP_IP im Netz $NETZ ist von einem anderen Container belegt (Container neu starten)"
    else
      ok "Adresse $MCP_IP im Netz $NETZ frei"
    fi
  else
    ok "Netz $NETZ noch nicht angelegt ($MCP_IP frei)"
  fi

  # Datenbank-Werkzeuge: Image oder Host
  if [ -n "$PG_IMAGE" ]; then
    if docker image inspect "$PG_IMAGE" >/dev/null 2>&1; then ok "Postgres-Werkzeuge aus Image $PG_IMAGE"
    else fehlt "Image $PG_IMAGE fuer psql/pg_dump fehlt"; fi
  elif command -v psql >/dev/null 2>&1 && command -v pg_dump >/dev/null 2>&1; then
    ok "psql und pg_dump auf dem Host"
  else
    fehlt "psql/pg_dump fehlen auf dem Host (Image in laufzeit/ausrollen/pg-image eintragen, siehe ausrollen.md)"
  fi

  # Datenbank: PG >= 15, pg_dump mindestens so neu wie der Server
  if pg_bereit; then
    local nr haupt
    nr=$(pg_version_num)
    case "$nr" in ''|*[!0-9]*) nr=0 ;; esac
    haupt=$(pg_dump_haupt)
    case "$haupt" in ''|*[!0-9]*) haupt=0 ;; esac
    if [ "$nr" -gt 0 ] && [ "$haupt" -ge $((nr / 10000)) ]; then ok "pg_dump $haupt passt zum Server"
    else fehlt "pg_dump $haupt ist aelter als der Server ($((nr / 10000)))"; fi
    if [ "$nr" -ge 150000 ]; then ok "PostgreSQL >= 15"; else fehlt "PostgreSQL >= 15 (gemessen: $((nr / 10000)))"; fi
  else
    fehlt "Datenbank-Zugang (DSN-Datei lesbar, psycopg auf dem Host?)"
  fi
  pgenv_weg

  # Host-Units (bereitstellung, nachrichten): Python-Abhaengigkeiten, Repo-Pfad, Env-Dateien
  local fehlende
  if [ ! -x "$PY" ]; then
    fehlt "Python-Umgebung fehlt: $PY (anlegen: ausrollen.md, Abschnitt Vorher)"
  elif fehlende=$("$PY" deploy/pg_hilfe.py deps requirements.txt 2>/dev/null); then
    if [ -z "$fehlende" ]; then ok "Python-Umgebung hat die Abhaengigkeiten aus requirements.txt"
    else fehlt "Python-Umgebung ohne Module: $(printf '%s' "$fehlende" | tr '\n' ' ')"; fi
  else
    fehlt "Python-Umgebung (deps) nicht pruefbar"
  fi
  for f in bereitstellung nachrichten; do
    local wd
    wd=$(sed -n 's/^WorkingDirectory=//p' "deploy/$f.service" | head -1)
    if [ "$wd" = "$REPO" ]; then ok "Repo liegt unter $wd (von $f.service erwartet)"
    else fehlt "$f.service erwartet das Repo unter $wd (hier: $REPO)"; fi
    local exe
    exe=$(sed -n 's/^ExecStart=\([^ ]*\).*/\1/p' "deploy/$f.service" | head -1)
    if [ "$exe" = "$PY_SOLL" ]; then ok "$f.service nutzt die Python-Umgebung des Space"
    else fehlt "$f.service startet $exe statt $PY_SOLL"; fi
    if [ ! -f "$ETC/$f.env" ]; then fehlt "$ETC/$f.env fehlt"
    elif [ "$(modus_von "$ETC/$f.env")" != 600 ]; then fehlt "$ETC/$f.env hat nicht 0600"
    else ok "$ETC/$f.env (0600)"; fi
  done

  if [ "$FEHLER" -gt 0 ]; then
    echo "pruefen: $FEHLER Punkt(e) offen." >&2
    exit 1
  fi
  stempel pruefen
  info "pruefen: alles in Ordnung."
}

phase_sichern() {
  mkdir -p "$SICH"
  local ts
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  pg_bereit || abbruch "Datenbank-Zugang nicht lesbar"
  # Ruling T6-b: gibt es das Schema event noch nicht (erster Lauf), gibt es nichts zu sichern.
  local schema
  schema=$(pg_mit psql -Atq -c "select 1 from pg_namespace where nspname='event'" </dev/null)     || abbruch "Schema-Pruefung fehlgeschlagen"
  if [ -z "$schema" ]; then
    pgenv_weg
    : > "$SICH/event-$ts.keine-schema"
    info "Schema event existiert noch nicht: nichts zu sichern (Marke event-$ts.keine-schema)"
  else
    pg_mit pg_dump -n event -Fc </dev/null > "$SICH/event-$ts.dump" || abbruch "pg_dump fehlgeschlagen"
    pgenv_weg
    [ -s "$SICH/event-$ts.dump" ] || abbruch "Sicherung ist leer"
    info "Sicherung: $SICH/event-$ts.dump"
  fi
  if docker container inspect "$CLAW" >/dev/null 2>&1; then
    docker cp "$CLAW:/home/node/.openclaw/openclaw.json" "$SICH/openclaw-$ts.json" >/dev/null \
      || abbruch "openclaw.json nicht kopierbar"
    chmod 600 "$SICH/openclaw-$ts.json"
    info "Sicherung: $SICH/openclaw-$ts.json (mit Schluesseln, 0600)"
  else
    : > "$SICH/openclaw-$ts.keine"
    info "Kein Claw-Container: nichts zu sichern (Marke openclaw-$ts.keine)"
  fi
  stempel sichern
}

phase_migrieren() {
  pg_bereit || abbruch "Datenbank-Zugang nicht lesbar"
  ( . "./$PGENV"; [ "${PGUSER:-}" = supabase_admin ] ) || abbruch "Die DSN muss die Rolle supabase_admin nutzen"
  local nr
  nr=$(pg_version_num)
  pgenv_weg
  case "$nr" in ''|*[!0-9]*) nr=0 ;; esac
  [ "$nr" -ge 150000 ] || abbruch "PostgreSQL ist aelter als 15"
  EVENT_ADMIN_DSN_FILE="$ADMIN_DSN_DATEI" "$PY" -m spaces.event_management.db.anwenden </dev/null \
    || abbruch "Migration fehlgeschlagen (Sicherung: $SICH)"
  # Login-Rolle der App (event_app ist NOLOGIN): Name und Passwort aus laufzeit/event-app-dsn.
  "$PY" deploy/pg_hilfe.py app-rolle "$ADMIN_DSN_DATEI" "$LZ/event-app-dsn" </dev/null     || abbruch "Login-Rolle der App nicht angelegt (Rueckweg: siehe ausrollen.md, migrieren)"
  stempel migrieren
}

bau_speicher_pruefen() {
  [ -r "$MEMINFO" ] || abbruch "$MEMINFO nicht lesbar: ohne Speichermessung wird nicht gebaut"
  local kb
  kb=$(awk '/^MemAvailable:/ {print $2}' "$MEMINFO")
  case "$kb" in ''|*[!0-9]*) abbruch "MemAvailable nicht lesbar" ;; esac
  [ "$kb" -ge 1572864 ] || abbruch "Nur $((kb / 1024)) MiB frei (MemAvailable), gebaut wird ab 1,5 GiB"
}

phase_bauen() {
  local was=${1:-}
  case "$was" in
    system|web) ;;
    *) abbruch "bauen braucht genau ein Argument: system oder web (ein Image je Aufruf)" ;;
  esac
  [ "$#" -le 1 ] || abbruch "bauen baut genau ein Image je Aufruf"
  tags_anlegen
  bau_speicher_pruefen
  # Klassischer Builder: nur er nimmt --memory (BuildKit ohne Deckel trieb die VM in Swap-Not).
  export DOCKER_BUILDKIT=0
  if [ "$was" = system ]; then
    docker build --memory="$BAU_SPEICHER" --memory-swap="$BAU_SPEICHER" \
      -f Dockerfile.system -t "event-management/system:$EVENT_SYSTEM_TAG" . </dev/null \
      || abbruch "Build system fehlgeschlagen"
  else
    docker build --memory="$BAU_SPEICHER" --memory-swap="$BAU_SPEICHER" \
      --build-arg EVENT_API_URL=http://event-api:8170 \
      -t "event-management/web:$EVENT_WEB_TAG" web/ </dev/null \
      || abbruch "Build web fehlgeschlagen"
  fi
  stempel "bauen-$was"
}

shim_gesund() {
  local name=$1 i s
  for i in $(seq 1 "$GESUND_VERSUCHE"); do
    s=$(docker inspect -f '{{.State.Health.Status}}' "$name" 2>/dev/null || true)
    [ "$s" = healthy ] && return 0
    sleep 2
  done
  return 1
}

# Beide Shims (Gruppen und Empfang) teilen Image und claude-token: immer zusammen neu anlegen.
shims_neu_anlegen() {
  local s
  docker compose up -d --no-deps --force-recreate "$SHIM" "$SHIM_E" || abbruch "Shims nicht neu angelegt"
  for s in "$SHIM" "$SHIM_E"; do
    shim_gesund "$s" || abbruch "$s wird nicht gesund (docker logs $s ansehen, Rueckweg: zurueck shim)"
  done
}

phase_shim() {
  tags_laden
  projekt_verlangen
  [ -f "$LZ/claude-token" ] || abbruch "$LZ/claude-token fehlt (Umzug aus dem Live-Stack: ausrollen.md)"
  # Laeuft schon ein Shim, gehoert sein Tagesprotokoll mit: ein leerer Ordner setzte die
  # Zaehler still zurueck. Auf einer frischen VM legt die Phase ihn an.
  if [ ! -d "$LZ/shim-budget" ]; then
    if compose_projekt_von "$SHIM" >/dev/null; then
      abbruch "$LZ/shim-budget fehlt, obwohl $SHIM laeuft (Tagesprotokoll aus dem Live-Stack holen: ausrollen.md, Umzug)"
    fi
    mkdir -p "$LZ/shim-budget"
  fi
  local img k f
  img=$(shim_image)
  # Das Image backt claude_budget.py ein (bewerbung: deploy/bot/shim/Dockerfile). Ohne
  # Neubau bliebe die alte Fassung ohne 80-%-Warnung im Shim; darum ist der Baukontext Pflicht
  # (Abschluss-Review F-5). Er liegt nicht in diesem Repo; das Rezept steht in ausrollen.md.
  k=${EVENT_SHIM_BAUKONTEXT:-}
  [ -n "$k" ] || abbruch "EVENT_SHIM_BAUKONTEXT fehlt: ohne Neubau bleibt claude_budget.py alt (keine 80-%-Warnung). Baukontext nach ausrollen.md (Phase shim) zusammenstellen"
  # R-3: Die Shim-Module sind privat, das Repo ist oeffentlich: Kontext nie im Repo.
  local k_echt repo_echt
  k_echt=$(cd "$k" 2>/dev/null && pwd -P) || abbruch "Baukontext $k nicht lesbar"
  repo_echt=$(cd "$REPO" && pwd -P)
  case "$k_echt/" in
    "$repo_echt/"*) abbruch "Baukontext liegt im Repo: private Shim-Module gehoeren nicht ins oeffentliche Repo (Ordner ausserhalb anlegen, ausrollen.md Phase shim)" ;;
  esac
  for f in Dockerfile start.sh shim_huelle.py claude_code_openai_shim.py            claude_code_openai_tools.py claude_budget.py agent_budget.yaml; do
    [ -f "$k/$f" ] || abbruch "Baukontext unvollstaendig: $f fehlt (Rezept: ausrollen.md, Phase shim)"
  done
  grep -q '^def budget_warnung' "$k/claude_budget.py"     || abbruch "claude_budget.py im Baukontext ist alt (kein budget_warnung); das aus dem aeusseren Repo nehmen"
  # Basis ist die Huelle aus bewerbung (15.11.): nur sie schaltet die eingebauten
  # CLI-Werkzeuge ab und raeumt die Transkripte im tmpfs-HOME auf; auf ihr `umhuellen` setzt
  # deploy/shim/event_shim_huelle.py (die freundliche Budget-Antwort) auf.
  for f in eingebaute_werkzeuge_aus transkripte_aufraeumen umhuellen; do
    grep -q "^def $f(" "$k/shim_huelle.py" \
      || abbruch "shim_huelle.py im Baukontext ohne $f: nicht die Basis-Huelle aus bewerbung (deploy/bot/shim)"
  done
  [ -f deploy/shim/event_shim_huelle.py ] \
    || abbruch "deploy/shim/event_shim_huelle.py fehlt (Compose haengt sie in beide Shims ein)"
  # Gebaut wird mit dem Legacy-Builder (unten): der kennt keine benannten Kontexte.
  if grep -Eq '^[[:space:]]*COPY[[:space:]]+--from=fremd' "$k/Dockerfile"; then
    abbruch "Dockerfile im Baukontext nutzt --from=fremd: der Legacy-Builder kennt keine benannten Kontexte (COPY flach machen, ausrollen.md Phase shim)"
  fi
  # Compose-Healthcheck und SHIM_URL des Claw erwarten 0.0.0.0:8125 (Compose startet zwar die
  # Event-Huelle per command, die CMD bleibt aber der Rueckfall).
  grep -Eq '^CMD .*"--host", *"0\.0\.0\.0", *"--port", *"8125"' "$k/Dockerfile"     || abbruch "Dockerfile im Baukontext startet den Shim nicht auf 0.0.0.0:8125 (CMD nach ausrollen.md anpassen)"
  docker image inspect "$img" >/dev/null 2>&1 || abbruch "Image $img fehlt (Quelle: bewerbung-bot, siehe ausrollen.md)"
  bau_speicher_pruefen
  # Ruling T6-c: den Rueckweg nur setzen, wenn es noch keinen gibt oder der letzte Shim-Lauf
  # gelang; nach einem gescheiterten Lauf zeigt `vorher` weiter auf das Original.
  if [ ! -f "$ST/shim.vorher" ] || [ "${SHIM_OK_VORHER:-nein}" = ja ]; then
    docker tag "$img" "${img%:*}:vorher" || abbruch "Rueckweg-Tag nicht setzbar"
    docker image inspect -f '{{.Id}}' "$img" > "$ST/shim.vorher"
  fi
  export DOCKER_BUILDKIT=0
  docker build --memory="$BAU_SPEICHER" --memory-swap="$BAU_SPEICHER" -t "$img" "$k" </dev/null     || abbruch "Build shim fehlgeschlagen (Rueckweg: zurueck shim)"
  shims_neu_anlegen
  info "$SHIM, $SHIM_E: neu angelegt, gesund"
  stempel shim
}

probe() {
  local name=$1 url=$2 genau=$3 i code
  for i in $(seq 1 30); do
    code=$("$CURL" -s -o /dev/null -w '%{http_code}' --max-time 5 "$url" 2>/dev/null || true)
    case "$code" in
      200) info "$name: 200"; return 0 ;;
      ''|000) ;;
      *) if [ "$genau" = nein ] && [ "$code" -lt 500 ]; then info "$name: $code (lebt)"; return 0; fi ;;
    esac
    sleep 2
  done
  abbruch "$name antwortet nicht (docker logs ansehen, Rueckweg: zurueck dienste)"
}

phase_dienste() {
  tags_laden
  projekt_verlangen
  local brc=0
  bot_vergleich || brc=$?
  case "$brc" in
    0) ;;
    1) abbruch "Bot von $LZ/event-telegram-token ist nicht der Bot des Claw: die App schickte ueber einen anderen Bot (Umzug: ausrollen.md)" ;;
    *) abbruch "Bot-Vergleich nicht moeglich: Kopie der openclaw.json aus 'sichern' oder Token fehlt" ;;
  esac
  # event-api/event-mcp lesen die Secret-Dateien unter laufzeit/ (0600, dieser Nutzer).
  EVENT_UID=$(id -u); EVENT_GID=$(id -g); export EVENT_UID EVENT_GID
  docker compose --profile event-system up -d event-api event-mcp event-web </dev/null \
    || abbruch "Dienste nicht gestartet (Rueckweg: zurueck dienste)"
  probe event-mcp http://127.0.0.1:8171/gesund ja
  probe event-api http://127.0.0.1:8170/api/ich nein
  probe event-web http://127.0.0.1:3170/ nein
  stempel dienste
}

phase_anbinden() {
  tags_laden
  projekt_verlangen
  if [ -t 0 ]; then
    abbruch "anbinden liest die 7 Zeilen von stdin (Gateway, Telegram, Event-App, CC, melden, bn-lesen, bn-auftrag), nicht vom Terminal"
  fi
  [ -f "$ST/workspace-geprueft" ] || abbruch "Erst den Live-Arbeitsbereich pruefen: anbinden.sh ueberschreibt SOUL.md, AGENTS.md und skills je Arbeitsbereich. workspace-legacy im Claw-Volume mit config/workspace-legacy vergleichen (ausrollen.md, Schritt vor anbinden); danach: touch $ST/workspace-geprueft"
  info "Hinweis: anbinden.sh ueberschreibt die Arbeitsbereiche bei JEDEM Lauf (Vergleich: ausrollen.md)."
  # Abschluss-Review F-5: Der Bereitstellungs-Arbeiter schreibt openclaw.json, anbinden.sh
  # auch. Laeuft der Timer schon (erneutes anbinden nach `timer`), erst stoppen; ein gerade
  # laufender Arbeiter muss fertig sein. Wieder an: `--ich-habe-ok timer` (dessen Stempel hat
  # dieser Lauf nach T6-a schon geloescht). Alle systemctl-Aufrufe ohne stdin: die 7 Zeilen
  # gehoeren anbinden.sh.
  if systemctl is-active --quiet bereitstellung.timer </dev/null; then
    sudo systemctl stop bereitstellung.timer </dev/null || abbruch "bereitstellung.timer nicht gestoppt"
    info "bereitstellung.timer gestoppt (Arbeiter schreibt openclaw.json)."
  fi
  if systemctl is-active --quiet bereitstellung.service </dev/null; then
    abbruch "bereitstellung.service laeuft gerade (schreibt openclaw.json). Warten, bis er fertig ist, dann anbinden erneut; der Timer bleibt gestoppt"
  fi
  "$PY" deploy/fuellen.py werte.local.json build/ </dev/null || abbruch "fuellen.py fehlgeschlagen"
  bash deploy/anbinden.sh || abbruch "anbinden.sh fehlgeschlagen (Rueckweg: zurueck anbinden)"
  stempel anbinden
  info "Weiter mit: --ich-habe-ok timer (installiert und startet bereitstellung.timer und nachrichten.timer)."
}

phase_timer() {
  local u
  for u in bereitstellung nachrichten; do
    [ -f "$ETC/$u.env" ] || abbruch "$ETC/$u.env fehlt"
    sudo cp "deploy/$u.service" "deploy/$u.timer" "$SYSTEMD/" || abbruch "Units nicht installiert"
  done
  # 80-%-Meldung an Felix: nur wenn ihre Einstellungen da sind (Bot und Chat waehlt Felix).
  local timer="bereitstellung.timer nachrichten.timer"
  if [ -f "$ETC/budget-melden.env" ]; then
    sudo cp deploy/budget-melden.service deploy/budget-melden.timer "$SYSTEMD/" || abbruch "Units nicht installiert"
    timer="$timer budget-melden.timer"
  else
    info "budget-melden.timer nicht eingerichtet ($ETC/budget-melden.env fehlt; ausrollen.md, Phase timer)"
  fi
  sudo systemctl daemon-reload
  # shellcheck disable=SC2086
  sudo systemctl enable --now $timer || abbruch "Timer nicht gestartet (Rueckweg: zurueck timer)"
  # shellcheck disable=SC2086
  systemctl is-active $timer >/dev/null || abbruch "Timer laufen nicht"
  info "Timer aktiv: $timer"
  stempel timer
}

phase_tailnet() {
  # Ohne Operator verweigert tailscaled `serve` fuer normale Benutzer; den Operator setzen
  # wir nicht (maschinenweit), sondern rufen wie bei den Units sudo.
  sudo tailscale serve --bg --https="$TAILNET_PORT" "http://127.0.0.1:3170" </dev/null \
    || abbruch "tailscale serve fehlgeschlagen"
  tailscale serve status || true
  stempel tailnet
}

# --- 6. Rueckweg --------------------------------------------------------------------------------

neueste_sicherung() { ls -1 "$SICH"/openclaw-* 2>/dev/null | sort | tail -1 || true; }

phase_zurueck() {
  local p=${1:-}
  case "$p" in
    pruefen|bauen|sichern|migrieren|shim|dienste|tailnet|anbinden|timer) ;;
    *) abbruch "zurueck braucht eine Phase: pruefen bauen sichern migrieren shim dienste tailnet anbinden timer" ;;
  esac
  if [ "$p" = bauen ]; then
    case "${2:-}" in system|web) p="bauen-$2" ;; *) abbruch "zurueck bauen system|web" ;; esac
  fi
  # Nur rueckwaerts: spaetere Phasen zuerst zuruecknehmen (die andere bauen-Variante zaehlt
  # nicht als spaeter, F-3).
  local q spaeter=0 andere
  andere=$(geschwister "$p")
  for q in $PHASEN; do
    if [ -n "$andere" ] && [ "$q" = "$andere" ]; then continue; fi
    if [ "$spaeter" = 1 ] && [ -f "$ST/$q.ok" ]; then
      abbruch "Phase $q ist noch gestempelt: erst 'zurueck ${q/-/ }'"
    fi
    [ "$q" = "$p" ] && spaeter=1
  done
  case "$p" in
    pruefen|sichern)
      info "$p: nur der Stempel faellt (Sicherungen in $SICH bleiben liegen)." ;;
    migrieren)
      info "migrieren: kein automatischer Rueckweg (Schema event ist neu, ein Loeschen ist destruktiv)."
      info "Von Hand mit eigenem OK: DROP SCHEMA event CASCADE; danach bei Bedarf pg_restore aus $SICH/event-*.dump."
      info "Erst danach den Stempel $ST/migrieren.ok entfernen."
      return 0 ;;
    bauen-system)
      tags_laden
      docker rmi "event-management/system:$EVENT_SYSTEM_TAG" || abbruch "Image wird noch benutzt (erst zurueck dienste)" ;;
    bauen-web)
      tags_laden
      docker rmi "event-management/web:$EVENT_WEB_TAG" || abbruch "Image wird noch benutzt (erst zurueck dienste)" ;;
    shim)
      tags_laden
      if [ -f "$ST/shim.vorher" ]; then
        docker tag "$(cat "$ST/shim.vorher")" "$(shim_image)" || abbruch "vorheriges Image nicht mehr da"
        shims_neu_anlegen
        rm -f "${ST:?}/shim.vorher"
      else
        info "shim: es wurde nichts gebaut, nur neu angelegt; kein Image zurueckzusetzen."
      fi ;;
    dienste)
      tags_laden
      docker compose --profile event-system stop event-web event-mcp event-api ;;
    anbinden)
      tags_laden
      local s
      s=$(neueste_sicherung)
      [ -n "$s" ] || abbruch "keine Sicherung von openclaw.json in $SICH"
      case "$s" in
        *.json)
          docker cp "$s" "$CLAW:/home/node/.openclaw/openclaw.json" || abbruch "Zurueckspielen fehlgeschlagen"
          docker compose restart "$CLAW"
          info "openclaw.json aus der Sicherung zurueckgespielt, Claw neu gestartet." ;;
        *)
          docker compose stop "$CLAW"
          info "Frisches Volume vor dem Ausrollen: Claw gestoppt, Volume bleibt (nichts geloescht)." ;;
      esac
      info "Schluessel dieses Laufs von Hand widerrufen: system.schluessel widerrufen <id> (ausrollen.md)." ;;
    timer)
      sudo systemctl disable --now bereitstellung.timer nachrichten.timer || true
      sudo systemctl disable --now budget-melden.timer 2>/dev/null || true
      sudo rm -f "${SYSTEMD:?}/bereitstellung.service" "${SYSTEMD:?}/bereitstellung.timer" \
                 "${SYSTEMD:?}/nachrichten.service" "${SYSTEMD:?}/nachrichten.timer" \
                 "${SYSTEMD:?}/budget-melden.service" "${SYSTEMD:?}/budget-melden.timer"
      sudo systemctl daemon-reload ;;
    tailnet)
      sudo tailscale serve --https="$TAILNET_PORT" off </dev/null ;;
  esac
  stempel_weg "$p"
  info "zurueck $p: erledigt."
}

# --- 7. Aufruf -------------------------------------------------------------------------------------

PHASE=${1:-}
[ "$#" -gt 0 ] && shift
case "$PHASE" in
  pruefen|bauen|sichern|migrieren|shim|dienste|tailnet|anbinden|timer|zurueck) ;;
  *)
    echo "Phase unbekannt oder fehlt. Phasen: pruefen bauen(system|web) sichern migrieren shim dienste tailnet anbinden timer, dazu zurueck <phase>" >&2
    exit 64 ;;
esac
mkdir -p "$ST"
# Nie zwei Laeufe zugleich (auch zurueck): nicht blockierende Sperre.
if ! type -P "$FLOCK" >/dev/null 2>&1 && [ ! -x "$FLOCK" ]; then
  abbruch "flock fehlt (util-linux), ohne Sperre wird nicht ausgerollt"
fi
exec 9>"$ST/lock"
"$FLOCK" -n 9 || abbruch "Ein anderer Lauf haelt laufzeit/ausrollen/lock; nie parallel ausrollen."
if [ "$PHASE" = zurueck ]; then
  phase_zurueck "$@"
  exit 0
fi
# Stand des letzten Shim-Laufs merken, bevor Ruling T6-a den Stempel loescht.
SHIM_OK_VORHER=nein
[ -f "$ST/shim.ok" ] && SHIM_OK_VORHER=ja
if [ "$PHASE" = bauen ]; then
  case "${1:-}" in
    system|web) verlange_vorphasen "bauen-$1"; eigene_und_spaetere_stempel_weg "bauen-$1" ;;
  esac
  phase_bauen "$@"
else
  [ "$#" -eq 0 ] || abbruch "Phase $PHASE nimmt kein Argument"
  verlange_vorphasen "$PHASE"
  eigene_und_spaetere_stempel_weg "$PHASE"
  "phase_$PHASE"
fi
