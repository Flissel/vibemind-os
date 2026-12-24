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
pruefe 'Namensaufloesung und HTTPS ins Internet' "$(offen https://api.anthropic.com/)" 'offen'
pruefe 'HTTP ohne Verschluesselung' "$(offen http://example.com/)" 'zu'
# Ziele des PCs, von pruefen.ps1 als "adresse:port" je Zeile uebergeben.
erreicht=0; anzahl=0
for ziel in $(cat /usr/local/lib/vibemind/pc-ziele.txt 2>/dev/null); do
  anzahl=$((anzahl + 1))
  [ "$(tcp "${ziel%:*}" "${ziel##*:}")" = zu ] || { erreicht=$((erreicht + 1)); echo "        erreichbar: $ziel"; }
done
[ "$anzahl" -gt 0 ] || { echo 'FEHLER  keine Ziele des PCs uebergeben'; stand=1; }
pruefe "Dienste des PCs ($anzahl Ziele)" "$erreicht" '0'
exit $stand
