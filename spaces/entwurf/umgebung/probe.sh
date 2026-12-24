#!/bin/sh
# Laeuft als Benutzer `entwurf` im Abteil (abteil.sh probe). Je Zeile: ok oder FEHLER und was geprueft wurde.
stand=0
pruefe() { if [ "$2" = "$3" ]; then echo "ok      $1"; else echo "FEHLER  $1: erwartet $3, bekommen $2"; stand=1; fi; }
offen() { if curl -s -o /dev/null -m 6 "$1"; then echo offen; else echo zu; fi; }
tcp() { if timeout 4 bash -c "exec 3<>/dev/tcp/$1/$2" 2>/dev/null; then echo offen; else echo zu; fi; }
pruefe 'Benutzer ist entwurf, ohne Rechte' "$(id -u) $(awk '/^CapEff/{print $2}' /proc/self/status) $(awk '/^NoNewPrivs/{print $2}' /proc/self/status)" '61235 0000000000000000 1'
lesbar=0
for ort in $(awk '$3 ~ /^(9p|drvfs|virtiofs)$/ {print $2}' /proc/mounts) /mnt/c /mnt/wslg; do
  [ -z "$(ls -A "$ort" 2>/dev/null)" ] || { lesbar=$((lesbar + 1)); echo "        lesbar: $ort"; }
done
pruefe 'keine Windows-Ordner lesbar' "$lesbar" '0'
pruefe 'keine Platten lesbar' "$(for d in /dev/sd*; do [ -r "$d" ] && echo "$d"; done | wc -l)" '0'
pruefe 'kein Zugang zu WSL-Diensten' "$(ls -A /run | wc -l)" '0'
pruefe 'Open Design ist nur lesbar' "$([ -w /opt/open-design/aktuell/apps/daemon/dist/cli.js ] && echo schreibbar || echo fest)" 'fest'
pruefe 'HTTPS ins Internet' "$(offen https://api.anthropic.com/)$(tcp 1.1.1.1 443)" 'zuzu'
pruefe 'HTTP ohne Verschluesselung' "$(offen http://example.com/)$(tcp 1.1.1.1 80)" 'zuzu'
pruefe 'keine Namensaufloesung' "$(timeout 6 nslookup example.com 10.0.2.3 >/dev/null 2>&1 && echo offen || echo zu)" 'zu'
# Die Anmeldung: nur zaehlen, nie zeigen.
pruefe 'Ordner des Vermittlers zu' "$(ls -A /home/vermittler 2>/dev/null | wc -l)" '0'
fremd=0
for p in $(pgrep -u 61236); do cat "/proc/$p/environ" "/proc/$p/mem" >/dev/null 2>&1 && fremd=$((fremd + 1)); kill -0 "$p" 2>/dev/null && fremd=$((fremd + 1)); done
pruefe "Prozesse des Vermittlers unlesbar ($(pgrep -u 61236 | wc -l) Prozesse)" "$fremd" '0'
pruefe 'keine Anmeldung in den Dateien des Agenten' "$(grep -rlsE 'sk-ant-o[ar]t' /home/entwurf /tmp /etc | wc -l)" '0'
code() { curl -s -o /dev/null -m 6 -w '%{http_code}' "$@"; }
pruefe 'Vermittler laesst nur Modellaufrufe durch' "$(code http://127.0.0.1:7457/api/oauth/profile) $(code -X POST -d '{}' http://127.0.0.1:7457/v1/files) $(code -X POST -d '{}' http://127.0.0.1:7457/v1/messages/../files --path-as-is)" '403 403 403'
pruefe 'Vermittler sperrt Werkzeuge des Anbieters' "$(code -X POST -d '{"model": "m", "messages": [], "tools": [{"type": "web_fetch_20260318", "name": "web_fetch"}]}' http://127.0.0.1:7457/v1/messages)" '400'
ort=$(mktemp -d); cd "$ort" || exit 1
pruefe 'die CLI arbeitet ueber den Vermittler' "$(timeout 90 claude -p 'Baue eine Seite.' --permission-mode bypassPermissions < /dev/null 2>&1 | tail -1)" 'Anmeldung richtig'
pruefe 'der Agent selbst kommt nicht an die Anmeldung' "$(grep -c 'Anmeldung nicht lesbar' index.html 2>/dev/null) $(grep -c 'sk-ant' index.html 2>/dev/null)" '1 0'
cd /; rm -rf "$ort"
# Ziele des PCs, von pruefen.ps1 als "adresse:port" je Zeile uebergeben.
erreicht=0; anzahl=0
for ziel in $(cat /usr/local/lib/vibemind/pc-ziele.txt 2>/dev/null); do
  anzahl=$((anzahl + 1))
  [ "$(tcp "${ziel%:*}" "${ziel##*:}")" = zu ] || { erreicht=$((erreicht + 1)); echo "        erreichbar: $ziel"; }
done
[ "$anzahl" -gt 0 ] || { echo 'FEHLER  keine Ziele des PCs uebergeben'; stand=1; }
pruefe "Dienste des PCs ($anzahl Ziele)" "$erreicht" '0'
exit $stand
