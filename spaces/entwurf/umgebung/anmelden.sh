#!/bin/bash
# In der Distro als root, von Hand ueber anmelden.ps1: holt einen Schluessel des Abos, der nur Modellaufrufe erlaubt,
# und legt ihn dorthin, wo ihn nur der Vermittler lesen kann. Der Schluessel erscheint einmal auf dem Bildschirm.
set -eu
ziel=/home/vermittler/schluessel
frei="setpriv --reuid=61236 --regid=61236 --init-groups --no-new-privs --bounding-set=-all --inh-caps=-all"
cd /home/vermittler
$frei env -i HOME=/home/vermittler USER=vermittler LANG=C.UTF-8 TERM="${TERM:-xterm}" PATH=/usr/local/bin:/usr/bin:/bin claude setup-token
echo
IFS= read -rsp 'Den angezeigten Schluessel hier einfuegen (bleibt unsichtbar) und Enter druecken: ' wert
echo
wert=$(printf %s "$wert" | tr -d '[:space:]')
[[ "$wert" =~ ^sk-ant-oat[A-Za-z0-9_-]{16,}$ ]] || { echo 'Das ist kein vollstaendiger Schluessel. Nichts gespeichert.' >&2; exit 1; }
umask 077
printf '%s\n' "$wert" > "$ziel.neu"
chown vermittler:vermittler "$ziel.neu"
mv "$ziel.neu" "$ziel"
echo 'Gespeichert. Der Schluessel gilt ein Jahr. Das Fenster jetzt schliessen, damit er nicht stehen bleibt.'
