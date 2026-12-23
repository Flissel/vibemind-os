#!/bin/sh
# In der Distro als Benutzer `bau`: holt genau einen Commit und baut den Dienst ohne Weboberflaeche.
# Folgt deploy/Dockerfile der Quelle, ohne den Schritt fuer die Oberflaeche.
set -eu
. /usr/local/lib/vibemind/fassung.env
rm -rf "$HOME/ausgabe"
mkdir -p "$HOME/quelle" "$HOME/ausgabe/apps"
cd "$HOME/quelle"
if [ "$(git rev-parse HEAD 2>/dev/null)" = "$OD_COMMIT" ]; then
  git checkout -q -f HEAD
  git clean -fdxq   # abgebrochener Bau: Quelle behalten, Reste weg
else
  cd "$HOME"; rm -rf quelle; mkdir quelle; cd quelle
  git init -q .
  git remote add origin "$OD_QUELLE"
  git fetch -q --depth 1 origin "$OD_COMMIT"
  git -c advice.detachedHead=false checkout -q FETCH_HEAD
fi
[ "$(git rev-parse HEAD)" = "$OD_COMMIT" ] || { echo "falscher Commit" >&2; exit 1; }

export CI=true NODE_OPTIONS=--max-old-space-size=3072
export npm_config_manage_package_manager_versions=false npm_config_update_notifier=false
# Das Installations-Skript der Quelle baut mit; diese Liste beschraenkt es auf den Dienst und was er braucht.
export OPEN_DESIGN_POSTINSTALL_TARGETS='["apps/daemon"]'
pnpm install --frozen-lockfile --filter '@open-design/daemon...'
pnpm --filter @open-design/daemon deploy --legacy --prod "$HOME/ausgabe/apps/daemon"
for ordner in skills design-systems craft prompt-templates data assets/frames assets/community-pets plugins/_official; do
  mkdir -p "$HOME/ausgabe/$(dirname "$ordner")"
  cp -a "$ordner" "$HOME/ausgabe/$ordner"
done
cp LICENSE "$HOME/ausgabe/"
echo "$OD_COMMIT" > "$HOME/ausgabe/COMMIT"
cd "$HOME/ausgabe/apps/daemon"
node -e 'const D=require("better-sqlite3");new D(":memory:").exec("select 1")'
