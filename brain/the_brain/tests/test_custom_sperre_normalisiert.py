"""Die Plan-Sperre fuer Agent und Werkzeuge eines Custom Space normalisiert wie die Ausfuehrer.

McpExecutor bildet den Werkzeugnamen ``mcp_<server>_<tool>`` mit lower und ``-`` -> ``_``;
OpenFangExecutor vergleicht den Agentennamen ohne Leerraum am Rand und ohne Gross/klein; build_executor
liest die Zielart klein. Die Sperre muss jede Schreibweise ablehnen, die bei einem Custom Space ankaeme.
"""
import pytest

from core.plan_executor import _nennt_custom_agent_oder_werkzeug as sperre


@pytest.mark.parametrize("ziel", [
    # MCP: Server eines Custom Space in jeder Schreibweise
    "mcp:x:custom-abc:werkzeug",
    "mcp:x:CUSTOM_abc:werkzeug",
    "mcp:x: custom-abc :werkzeug",
    "mcp:x:Custom_abc:werkzeug",
    "MCP:x:custom-abc:werkzeug",
    " mcp : x : custom-abc : werkzeug ",
    # MCP: Agent eines Custom Space als Aufrufer
    "mcp:space-abc:openfang:liste",
    "mcp: SPACE_abc :irgendwas:liste",
    # OpenFang: Agent eines Custom Space
    "openfang: space-abc",
    "openfang:SPACE_abc",
    "openfang:space_abc",
    "OPENFANG:Space-abc",
    "  openfang :  space-abc  ",
    # Rohtext: voller Werkzeugname
    "mcp_custom_abc_liste",
    "irgendwas MCP_CUSTOM_abc_liste",
    "mcp:x:openfang:mcp_custom_abc_liste",
])
def test_jede_schreibweise_eines_custom_ziels_wird_abgelehnt(ziel):
    assert sperre(ziel) is True


@pytest.mark.parametrize("ziel", [
    "mcp:brain-desktop:n8n:list_workflows",
    "mcp:assistent:customer-db:lesen",          # Server beginnt nicht mit custom_
    "openfang:assistent",
    "openfang:spacer",                          # kein space_ / space-
    "http://127.0.0.1:9/x",
    "brain:zaehlen",
    "",
])
def test_normale_ziele_gehen_durch(ziel):
    assert sperre(ziel) is False


def test_wirft_nie_und_prueft_alle_texte():
    assert sperre(None, 3, {"a": 1}) is False
    assert sperre("openfang:assistent", "mcp:x:custom-abc:t") is True
