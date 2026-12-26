#!/bin/sh
# Bricht frueh und lesbar ab, wenn Datenordner oder Modell-Dateien fehlen. Gibt nie Inhalte aus.
set -eu
daten="${GEDAECHTNIS_DATEN:-/daten}"
if [ ! -w "$daten" ]; then
  echo "rowboat-gedaechtnis: Datenordner $daten fehlt oder ist nicht beschreibbar (~/rowboat-headless/gedaechtnis-daten, 0700)" >&2
  exit 78
fi
for datei in "${HINDSIGHT_API_EMBEDDINGS_ONNX_MODEL_PATH:-}" "${HINDSIGHT_API_RERANKER_ONNX_MODEL_PATH:-}"; do
  if [ -z "$datei" ] || [ ! -r "$datei" ]; then
    echo "rowboat-gedaechtnis: Modell-Datei fehlt: ${datei:-(nicht eingestellt)} (README 'Modell-Dateien')" >&2
    exit 78
  fi
done
# Alles Schreibbare liegt im Datenordner: Benutzerordner, Auspackort der Datenbank, Zwischenspeicher.
mkdir -p "$daten/home" "$daten/pg0"
export HOME="$daten/home" PG0_HOME="$daten/pg0" XDG_CACHE_HOME="$daten/home/.cache"
exec "$@"
