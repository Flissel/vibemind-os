#!/bin/sh
# In der Distro als root: startet Open Design in einem eigenen Netz-, Prozess- und Einhaenge-Abteil.
#
# Warum: Open Design verlangt OD_API_TOKEN nicht von Anfragen, die ueber Loopback kommen, und WSL teilt sein Loopback
# mit dem PC. Ohne Abteil waere Port 7456 fuer jedes Programm am PC ohne Schluessel offen, und der Agent erreichte
# umgekehrt jeden Dienst auf 127.0.0.1 des PCs. Im Abteil kommt der PC als 10.0.2.2 an, also mit Schluesselpflicht,
# und 127.0.0.1 ist nur das Abteil selbst.
#
# Der Agent kennt die Anmeldung am Abo nicht: vermittler.py laeuft daneben unter eigenem Benutzer und setzt sie ein.
#
# Aufruf: abteil.sh dienst          (Schluessel als erste Zeile auf der Standardeingabe)
#         abteil.sh dienst attrappe (dasselbe, aber mit einer Attrappe an der Stelle des Modells, ohne Anmeldung)
#         abteil.sh probe <datei>   (fuehrt eine Datei als Benutzer `entwurf` im Abteil aus, fuer pruefen.ps1;
#                                    ebenfalls mit der Attrappe)
set -eu
lib=/usr/local/lib/vibemind
art="${1:?dienst oder probe}"

if [ "$art" = innen ]; then
  shift
  # Alles, was andere Distros oder Windows hier hineinreichen, verdecken.
  for ort in /mnt /run /usr/lib/wsl /tmp/.X11-unix; do
    if [ -d "$ort" ]; then mount -t tmpfs -o mode=755,size=1m tmpfs "$ort"; fi
  done
  mount -t tmpfs -o mode=1777,size=1g tmpfs /tmp
  if [ -L /etc/resolv.conf ]; then
    ziel=$(readlink /etc/resolv.conf); mkdir -p "$(dirname "$ziel")"; echo 'nameserver 10.0.2.3' > "$ziel"; chmod 644 "$ziel"
  else
    echo 'nameserver 10.0.2.3' > /tmp/resolv.conf; chmod 644 /tmp/resolv.conf; mount --bind /tmp/resolv.conf /etc/resolv.conf
  fi
  n=0
  until ip addr show tap0 2>/dev/null | grep -q 10.0.2.100; do
    n=$((n + 1)); [ $n -lt 100 ] || { echo "Netz des Abteils kommt nicht hoch" >&2; exit 1; }; sleep 0.1
  done
  ip link set lo up
  nft -f "$lib/netz.nft"
  cd /home/entwurf
  # Eine Anmeldung, die noch beim Agenten liegt, verdecken. Die Datei selbst bleibt unveraendert.
  alt=/home/entwurf/.claude/.credentials.json
  if [ -e "$alt" ]; then mount --bind /dev/null "$alt"; fi

  rechte="--init-groups --no-new-privs --bounding-set=-all --inh-caps=-all"
  vermittler="setpriv --reuid=61236 --regid=61236 $rechte env -i HOME=/home/vermittler LANG=C.UTF-8 PATH=/usr/bin:/bin"
  if [ "$1" = probe ] || [ "${2:-}" = attrappe ]; then
    schluessel=/home/vermittler/schluessel-attrappe
    (umask 077; echo "sk-ant-oat-attrappe-$(tr -dc a-f0-9 < /dev/urandom | head -c 32)" > "$schluessel")
    chown vermittler:vermittler "$schluessel"
    $vermittler python3 -I "$lib/attrappe.py" "$schluessel" &
    $vermittler python3 -I "$lib/vermittler.py" --schluessel "$schluessel" --ziel http://127.0.0.1:7458 &
  else
    $vermittler python3 -I "$lib/vermittler.py" --schluessel /home/vermittler/schluessel &
  fi
  n=0
  until nc -z 127.0.0.1 7457 2>/dev/null; do
    kill -0 $! 2>/dev/null || exit 2   # der Vermittler hat den Grund schon genannt
    n=$((n + 1)); [ $n -lt 100 ] || { echo "Vermittler kommt nicht hoch" >&2; exit 1; }; sleep 0.1
  done

  frei="setpriv --reuid=61235 --regid=61235 $rechte"
  umgebung="HOME=/home/entwurf USER=entwurf LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin"
  if [ "$1" = probe ]; then
    # Gegenprobe: Wer hinaus darf, kommt auch hinaus. Eine Anfrage ohne Anmeldung, kein Modellaufruf.
    if $vermittler curl -s -o /dev/null -m 10 https://api.anthropic.com/; then echo 'ok      der Vermittler erreicht das Modell'
    else echo 'FEHLER  der Vermittler erreicht das Modell nicht'; fi
    exec $frei env -i $umgebung "$2"
  fi
  # OD_NEXT_STRATEGY_ROLLOUT=off: Sonst plant der erste Lauf nur, und Open Design startet den Bau von selbst als
  # zweiten Lauf, von dem der Entwurfsdienst nichts weiss.
  # Keine Ziele fuer Nutzungsdaten setzen: ohne POSTHOG_KEY, LANGFUSE_* und OPEN_DESIGN_*_RELAY_URL sendet der Dienst
  # nichts. `env -i` stellt sicher, dass auch keine geerbt werden.
  exec $frei env -i $umgebung \
    NODE_ENV=production NODE_OPTIONS=--max-old-space-size=1024 \
    OD_BIND_HOST=0.0.0.0 OD_PORT=7456 OD_DATA_DIR=/home/entwurf/daten OD_API_TOKEN="$OD_API_TOKEN" \
    OD_NEXT_STRATEGY_ROLLOUT=off \
    DISABLE_TELEMETRY=1 DISABLE_ERROR_REPORTING=1 DISABLE_UPDATES=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    node /opt/open-design/aktuell/apps/daemon/dist/cli.js --no-open
fi

if [ "$art" = dienst ]; then
  IFS= read -r OD_API_TOKEN || true
  OD_API_TOKEN=$(printf %s "$OD_API_TOKEN" | tr -d '\r')
  [ "${#OD_API_TOKEN}" -ge 16 ] || { echo "OD_API_TOKEN fehlt oder ist kuerzer als 16 Zeichen" >&2; exit 2; }
  export OD_API_TOKEN
  # Zusaetzlich zur leeren Umgebung: die Einstellung der App selbst. Ohne Datei stuende sie auf "an".
  su -s /bin/sh entwurf -c "umask 077; mkdir -p /home/entwurf/daten; [ -f /home/entwurf/daten/app-config.json ] || cp $lib/app-config.json /home/entwurf/daten/app-config.json"
fi

lauf=$(mktemp -d /run/entwurf-abteil.XXXXXX)
abteil=''; netz=''
aufraeumen() { kill $abteil $netz 2>/dev/null || true; rm -rf "$lauf"; }
trap aufraeumen EXIT
trap 'exit 143' INT TERM HUP

unshare --net --mount --pid --fork --kill-child --mount-proc --propagation private "$0" innen "$@" < /dev/null &
abteil=$!
n=0
while [ "$(readlink /proc/$abteil/ns/net)" = "$(readlink /proc/self/ns/net)" ]; do
  n=$((n + 1)); [ $n -lt 100 ] || { echo "Abteil kommt nicht hoch" >&2; exit 1; }; sleep 0.05
done
slirp4netns --configure --mtu=65520 --disable-host-loopback --api-socket "$lauf/api" "$abteil" tap0 > "$lauf/netz.log" 2>&1 &
netz=$!
if [ "$art" = dienst ]; then
  n=0
  until [ -S "$lauf/api" ]; do n=$((n + 1)); [ $n -lt 100 ] || { cat "$lauf/netz.log" >&2; exit 1; }; sleep 0.05; done
  antwort=$(printf '{"execute":"add_hostfwd","arguments":{"proto":"tcp","host_addr":"127.0.0.1","host_port":7456,"guest_port":7456}}' \
    | socat -t 5 - "UNIX-CONNECT:$lauf/api")
  case "$antwort" in *'"return"'*) ;; *) echo "Port 7456 laesst sich nicht oeffnen: $antwort" >&2; exit 1 ;; esac
fi
stand=0
wait "$abteil" || stand=$?
exit "$stand"
