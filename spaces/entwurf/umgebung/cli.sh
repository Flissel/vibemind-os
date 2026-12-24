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
# Mit einer Abo-Anmeldung laedt die CLI sonst die Konnektoren des Kontos (Post, Ablage, Kalender), und der Agent
# arbeitet ohne Rueckfragen. Eine leere Liste an dieser Stelle schaltet alle MCP-Server ab. Die Datei gehoert root,
# der Agent kann sie nicht aendern. Der Schalter in der Huelle ist die zweite Sperre.
mkdir -p /etc/claude-code
echo '{"mcpServers": {}}' > /etc/claude-code/managed-mcp.json
chmod 755 /etc/claude-code
chmod 644 /etc/claude-code/managed-mcp.json
# Die Huelle setzt die Schalter bei jedem Aufruf, auch bei der Anmeldung von Hand.
cat > /usr/local/bin/claude <<EOF
#!/bin/sh
export DISABLE_TELEMETRY=1 DISABLE_ERROR_REPORTING=1 DISABLE_FEEDBACK_COMMAND=1 DISABLE_UPDATES=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 USE_BUILTIN_RIPGREP=0
export ENABLE_CLAUDEAI_MCP_SERVERS=false
# Der Agent bekommt nur einen Platzhalter; die echte Anmeldung setzt der Vermittler ein.
if [ "\$(id -u)" = 61235 ]; then
  unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
  export ANTHROPIC_BASE_URL=http://127.0.0.1:7457 CLAUDE_CODE_OAUTH_TOKEN=platzhalter-ohne-wert
fi
exec $ziel "\$@"
EOF
chmod 755 /usr/local/bin/claude
