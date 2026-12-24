"""Die Umgebung des Entwurfswerkzeugs: feste Fassungen und das Mess-Skript. Startet weder WSL noch das Werkzeug."""
from __future__ import annotations

import http.server
import re
import socket
import threading
from pathlib import Path

import pytest

from spaces.entwurf.umgebung import dienste_messen

UMGEBUNG = Path(dienste_messen.__file__).parent
SKRIPTE = sorted(p for p in UMGEBUNG.iterdir() if p.suffix in {".sh", ".ps1"})


def _fassung() -> dict[str, str]:
    zeilen = (UMGEBUNG / "fassung.env").read_text(encoding="utf-8").splitlines()
    return dict(z.split("=", 1) for z in zeilen if z and not z.startswith("#"))


def test_alles_geladene_ist_auf_eine_fassung_festgelegt():
    f = _fassung()
    assert re.fullmatch(r"[0-9a-f]{40}", f["OD_COMMIT"])
    assert re.fullmatch(r"[0-9a-f]{64}", f["ALPINE_SHA256"])
    assert re.fullmatch(r"[0-9a-f]{64}", f["CLI_SHA256"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", f["CLI_FASSUNG"])
    assert f["OD_QUELLE"] == "https://github.com/nexu-io/open-design.git"


@pytest.mark.parametrize("skript", SKRIPTE, ids=lambda p: p.name)
def test_skripte_lassen_andere_distros_und_die_wsl_einstellung_in_ruhe(skript):
    code = "\n".join(z for z in skript.read_text(encoding="utf-8").splitlines() if not z.lstrip().startswith("#"))
    assert "--shutdown" not in code
    assert ".wslconfig" not in code
    assert "docker" not in code.lower()
    assert "auth login" not in code


def test_abteil_laesst_kein_privates_netz_zu():
    regeln = (UMGEBUNG / "netz.nft").read_text(encoding="utf-8")
    assert "policy drop" in regeln
    for netz in ("10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"):
        assert netz in regeln
    assert "--disable-host-loopback" in (UMGEBUNG / "abteil.sh").read_text(encoding="utf-8")


def test_open_design_baut_in_einem_lauf():
    """Sonst plant der erste Lauf nur, und der Dienst haelt dessen Ende fuer das Ende des Auftrags."""
    skript = (UMGEBUNG / "abteil.sh").read_text(encoding="utf-8").replace("\\\n", " ")
    [start] = [zeile for zeile in skript.splitlines() if zeile.endswith("--no-open")]
    umgebung, node, _ = start.partition(" node ")
    assert node and "#" not in start
    assert "OD_NEXT_STRATEGY_ROLLOUT=off" in umgebung.split()


def test_cli_laedt_keine_konnektoren_des_kontos():
    skript = (UMGEBUNG / "cli.sh").read_text(encoding="utf-8")
    huelle = skript.partition("cat > /usr/local/bin/claude")[2].partition("\nEOF")[0]
    assert "ENABLE_CLAUDEAI_MCP_SERVERS=false" in huelle
    assert """echo '{"mcpServers": {}}' > /etc/claude-code/managed-mcp.json""" in skript


def test_nur_der_vermittler_darf_ins_internet():
    regeln = (UMGEBUNG / "netz.nft").read_text(encoding="utf-8")
    kette = regeln.partition("chain ausgehend {")[2].partition("}\n  chain")[0]
    erlaubt = [z.strip() for z in kette.splitlines() if z.strip().endswith("accept")]
    assert erlaubt[:2] == ['oifname "lo" accept', "ct state established,related accept"]
    assert len(erlaubt) == 5 and all(z.startswith("meta skuid 61236 ") for z in erlaubt[2:])


def test_agent_bekommt_nur_einen_platzhalter_als_anmeldung():
    skript = (UMGEBUNG / "cli.sh").read_text(encoding="utf-8")
    huelle = skript.partition("cat > /usr/local/bin/claude")[2].partition("\nEOF")[0]
    agent = huelle.partition('"\\$(id -u)" = 61235')[2].partition("\nfi")[0]
    assert "ANTHROPIC_BASE_URL=http://127.0.0.1:7457" in agent
    assert "CLAUDE_CODE_OAUTH_TOKEN=platzhalter-ohne-wert" in agent
    abteil = (UMGEBUNG / "abteil.sh").read_text(encoding="utf-8")
    assert 'mount --bind /dev/null "$alt"' in abteil
    assert "alt=/home/entwurf/.claude/.credentials.json" in abteil


def test_name_aus_titel_und_schnittstelle():
    assert dienste_messen.name_aus(b"<html><title> Bilder </title>") == "Bilder"
    assert dienste_messen.name_aus(b'{"info":{"title":"API"},"paths":{"/a":{},"/b":{}}}') == "API (2 Wege)"
    assert dienste_messen.name_aus(b'{"geheim": "wert"}') == ""


@pytest.mark.parametrize("antworten, erwartet", [
    ([{"pfad": "/", "status": 200}], "offen"),
    ([{"pfad": "/", "status": 404}, {"pfad": "/health", "status": 200}], "nur Lebenszeichen"),
    ([{"pfad": "/", "status": 401}, {"pfad": "/health", "status": 200}], "schluessel"),
    ([{"pfad": "/", "status": 401}, {"pfad": "/openapi.json", "status": 200}], "offen"),
    ([{"pfad": "/", "status": 404}], "unklar"),
])
def test_urteil(antworten, erwartet):
    assert dienste_messen.urteil(antworten) == erwartet


def test_messe_gegen_einen_echten_kleinen_dienst_gibt_keinen_inhalt_aus():
    class Dienst(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            rumpf = b"<title>Probe</title>vertraulich"
            self.send_response(200 if self.path == "/" else 404)
            self.send_header("Content-Length", str(len(rumpf)))
            self.end_headers()
            self.wfile.write(rumpf)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dienst)
    faden = threading.Thread(target=server.serve_forever)
    faden.start()
    try:
        ergebnis = dienste_messen.messe(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()
        faden.join()
    assert ergebnis["urteil"] == "offen"
    assert ergebnis["antworten"][0]["name"] == "Probe"
    assert "vertraulich" not in repr(ergebnis)


def test_messe_stummer_dienst_gilt_nicht_als_harmlos(monkeypatch):
    monkeypatch.setattr(dienste_messen, "FRIST", 0.3)
    with socket.create_server(("127.0.0.1", 0)) as stumm:
        assert dienste_messen.messe(stumm.getsockname()[1])["urteil"] == "antwortet nicht"


def test_messe_freier_port_ist_nicht_erreichbar():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert dienste_messen.messe(port)["urteil"] == "nicht erreichbar"
