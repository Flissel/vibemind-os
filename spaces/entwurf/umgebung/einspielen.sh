#!/bin/sh
# In der Distro als root: Bau nach /opt uebernehmen (gehoert root, fuer `entwurf` nur lesbar) und den Bauplatz leeren.
set -eu
. /usr/local/lib/vibemind/fassung.env
quelle=/home/bau/ausgabe
[ "$(cat $quelle/COMMIT)" = "$OD_COMMIT" ] || { echo "Bau passt nicht zur Fassung" >&2; exit 1; }
ziel="/opt/open-design/$OD_COMMIT"
rm -rf "$ziel.neu" "$ziel"
cp -a "$quelle" "$ziel.neu"
chown -R root:root "$ziel.neu"
chmod -R u=rwX,go=rX "$ziel.neu"
mv "$ziel.neu" "$ziel"
ln -sfn "$ziel" /opt/open-design/aktuell
# Bauwerkzeug und Zwischenstaende werden im Betrieb nicht gebraucht.
rm -rf /home/bau/quelle /home/bau/ausgabe /home/bau/.cache /home/bau/.local /home/bau/.npm /home/bau/.config
apk del -q bauzeug
