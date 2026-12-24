#!/bin/sh
# In der Distro als root: zeigt, wohin aus dem Abteil etwas gesendet wird, auch gesperrte Versuche.
# Vor dem Start von Open Design aufrufen, dann ist auch der Start dabei. Aufruf: verkehr.sh <sekunden>
# Gibt Namen, Adressen und Zaehler aus, keine Inhalte. Am Ende eine Gegenprobe: sie muss in beiden Messungen auftauchen.
set -eu
command -v tcpdump >/dev/null || apk add -q --virtual messzeug tcpdump
n=0
until dienst=$(pgrep -u entwurf -f 'apps/daemon/dist/cli.js' | head -1) && [ -n "$dienst" ]; do
  n=$((n + 1)); [ $n -lt 1200 ] || { echo "Open Design laeuft nicht" >&2; exit 1; }; sleep 0.05
done
datei=$(mktemp)
nsenter -t "$dienst" -n tcpdump -i tap0 -nn -l \
  'udp dst port 53 or (tcp[tcpflags] & (tcp-syn|tcp-ack) == tcp-syn and src host 10.0.2.100)' > "$datei" 2>/dev/null &
mitschnitt=$!
trap 'kill $mitschnitt 2>/dev/null || true; rm -f "$datei"' EXIT
stand() {
  echo "$1"
  sed -nE 's/.*(AAAA|A)\? ([^ ]+).*/  Name \2/p; s/.*> ([0-9.]+): Flags \[S\].*/  Verbindung \1/p' "$datei" | sort | uniq -c
  nsenter -t "$dienst" -n nft list chain inet abteil ausgehend | awk '/counter packets/ {
    anzahl = $0; sub(/.*packets /, "", anzahl); sub(/ .*/, "", anzahl)
    name = /udp dport 53/ ? "Namensaufloesung" : /tcp dport 53/ ? "Namensaufloesung (TCP)" : /tcp dport 443/ ? "HTTPS ins Internet" : /l4proto/ ? "Nachbarsuche des Kernels, verworfen" : /daddr/ ? "privates Netz, abgelehnt" : "alles andere, abgelehnt"
    print "  Pakete " name ": " anzahl }'
}
sleep "$1"
stand "Open Design in $1 Sekunden:"
for ziel in https://example.com/ http://example.com/ http://192.168.1.1/; do
  nsenter -t "$dienst" -n -m -S 61236 -G 61236 timeout 5 wget -q -O /dev/null "$ziel" 2>/dev/null || true
done
sleep 1
stand "nach der Gegenprobe (example.com verschluesselt, unverschluesselt, eine Adresse im Heimnetz):"
