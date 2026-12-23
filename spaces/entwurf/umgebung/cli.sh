#!/bin/sh
# In der Distro als root: die Agenten-CLI in fester Fassung, Pruefsumme aus fassung.env. Meldet nichts an.
set -eu
. /usr/local/lib/vibemind/fassung.env
ziel="/opt/claude/$CLI_FASSUNG/claude"
if [ ! -x "$ziel" ] || ! echo "$CLI_SHA256  $ziel" | sha256sum -c -s; then
  mkdir -p "/opt/claude/$CLI_FASSUNG"
  curl -fsSL --retry 3 -o "$ziel.teil" \
    "https://downloads.claude.ai/claude-code-releases/$CLI_FASSUNG/linux-x64-musl/claude"
  echo "$CLI_SHA256  $ziel.teil" | sha256sum -c -s || { rm -f "$ziel.teil"; echo "Pruefsumme der CLI stimmt nicht" >&2; exit 1; }
  chmod 755 "$ziel.teil"
  mv "$ziel.teil" "$ziel"
fi
# Die Huelle setzt die Schalter bei jedem Aufruf, auch bei der Anmeldung von Hand.
cat > /usr/local/bin/claude <<EOF
#!/bin/sh
export DISABLE_TELEMETRY=1 DISABLE_ERROR_REPORTING=1 DISABLE_FEEDBACK_COMMAND=1 DISABLE_UPDATES=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 USE_BUILTIN_RIPGREP=0
exec $ziel "\$@"
EOF
chmod 755 /usr/local/bin/claude
