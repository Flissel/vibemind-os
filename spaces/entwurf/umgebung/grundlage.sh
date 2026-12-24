#!/bin/sh
# In der Distro als root: Pakete, Benutzer, Abschottung der Distro selbst.
set -eu
apk update -q
# Betrieb: Node, die CLI (bash, libgcc, libstdc++, ripgrep), das Netz-Abteil (slirp4netns, nftables, util-linux).
apk add -q nodejs bash git curl ca-certificates libgcc libstdc++ ripgrep poppler-utils \
  slirp4netns nftables socat setpriv util-linux-misc python3
# Eigene Benutzer-IDs: alle WSL-Distros teilen einen Kernel, Prozessgrenzen zaehlen je ID ueber alle Distros.
id entwurf >/dev/null 2>&1 || adduser -D -u 61235 -h /home/entwurf -s /bin/bash entwurf
id bau >/dev/null 2>&1 || adduser -D -u 61240 -h /home/bau -s /bin/sh bau
# Kennt als Einziger die Anmeldung am Abo und darf als Einziger ins Internet (netz.nft).
id vermittler >/dev/null 2>&1 || adduser -D -u 61236 -h /home/vermittler -s /bin/sh vermittler
chmod 700 /home/entwurf /home/bau /home/vermittler
cat > /etc/wsl.conf <<EOF
[automount]
enabled = false
mountFsTab = false
[interop]
enabled = false
appendWindowsPath = false
[user]
default = entwurf
[network]
generateHosts = false
EOF
mkdir -p /usr/local/lib/vibemind /opt/open-design /opt/claude
