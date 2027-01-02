"""Vertrag fuer spaces/rowboat/deploy/headless (Rowboat-Server ohne Oberflaeche auf dem Mini-PC)."""
import json
import re
from pathlib import Path

import pytest
import yaml

HEADLESS = Path(__file__).resolve().parents[1] / "deploy" / "headless"
GEHEIM = re.compile(r"(key|token|secret|passw|geheim)", re.IGNORECASE)


def dienst(name: str = "rowboat-server") -> dict:
    compose = yaml.safe_load((HEADLESS / "compose.yml").read_text(encoding="utf-8"))
    assert sorted(compose["services"]) == ["rowboat-auftraege", "rowboat-gedaechtnis", "rowboat-gedaechtnis-shim",
                                        "rowboat-server", "rowboat-shim", "rowboat-vorbilder", "rowboat-werkzeuge",
                                        "rowboat-wissen", "rowboat-zahlen"]
    return compose["services"][name]


def umgebung(svc: dict) -> dict[str, str]:
    env = svc["environment"]
    if isinstance(env, list):
        env = dict(e.split("=", 1) for e in env)
    return {k: str(v) for k, v in env.items()}


def test_compose_vertrag():
    svc = dienst()
    env = umgebung(svc)
    # Host-Netz: die Host-Pruefung des Servers (server.ts buildAllowedHosts) kennt nur eigene
    # Schnittstellen; im Bridge-Netz fehlt die Tailscale-IP -> 403.
    assert svc["network_mode"] == "host"
    assert "ports" not in svc
    assert svc["restart"] == "unless-stopped"
    assert env["ROWBOAT_WORKDIR"] == "/data"
    assert env["ROWBOAT_SERVER_PORT"] == "3220"
    # Lange Form ohne create_host_path: fehlt der Ordner, legt Docker ihn NICHT als root an.
    assert svc["volumes"] == [{"type": "bind", "source": "/home/debian/rowboat-data", "target": "/data",
                               "bind": {"create_host_path": False}}]
    assert svc["mem_limit"] == "3g"
    assert env["NODE_OPTIONS"] == "--max-old-space-size=2048"
    probe = " ".join(svc["healthcheck"]["test"]) if isinstance(svc["healthcheck"]["test"], list) \
        else svc["healthcheck"]["test"]
    assert "http://127.0.0.1:3220/health" in probe
    assert "curl" not in probe and "wget" not in probe   # node:22-bookworm-Laufzeit ohne curl verlassen wir nicht
    assert "node" in probe


def test_compose_telemetrie_aus():
    env = umgebung(dienst())
    assert env["ROWBOAT_TELEMETRY_DISABLED"] == "1"  # core/src/analytics/posthog.ts
    assert env["DO_NOT_TRACK"] == "1"


# GITHUB_BESITZER nennt nur Besitzer und Variablennamen (die Werte stehen in werkzeuge.env)
NUR_NAMEN = re.compile(r"^[A-Za-z0-9-]+=[A-Z0-9_]+(,[A-Za-z0-9-]+=[A-Z0-9_]+)*$")


def _env_dateien(svc: dict) -> list[str]:
    roh = svc.get("env_file")
    if roh is None:
        return []
    eintraege = roh if isinstance(roh, list) else [roh]
    return [e["path"] if isinstance(e, dict) else e for e in eintraege]


def test_compose_ohne_geheimnis():
    for dienstname in ("rowboat-server", "rowboat-shim", "rowboat-wissen", "rowboat-werkzeuge", "rowboat-auftraege",
                       "rowboat-vorbilder", "rowboat-zahlen"):
        svc = dienst(dienstname)
        for name, wert in umgebung(svc).items():
            assert not GEHEIM.search(name), f"Geheimnis-artiger Name in environment: {name}"
            if name == "GITHUB_BESITZER":
                assert NUR_NAMEN.match(wert), wert
                continue
            assert len(wert) < 40, f"verdaechtig langer Wert in environment: {name}"
    assert _env_dateien(dienst("rowboat-server")) == []
    assert _env_dateien(dienst("rowboat-wissen")) == []
    assert _env_dateien(dienst("rowboat-shim")) == ["./claude-token"]
    assert _env_dateien(dienst("rowboat-werkzeuge")) == ["./werkzeuge.env"]
    assert _env_dateien(dienst("rowboat-auftraege")) == ["./auftraege.env"]
    assert _env_dateien(dienst("rowboat-vorbilder")) == ["./vorbilder.env"]


def test_dockerfile_node22():
    zeilen = (HEADLESS / "Dockerfile").read_text(encoding="utf-8").splitlines()
    assert zeilen[0] == "FROM node:22-bookworm"
    text = "\n".join(zeilen)
    assert "npm install --omit=dev" in text
    assert 'CMD ["node", "rowboat-server.cjs"]' in text or 'CMD ["node","rowboat-server.cjs"]' in text


def test_start_schaltet_lan_ein_ohne_vorhandenes_zu_ueberschreiben():
    # Ohne lanEnabled bindet der Server nur 127.0.0.1 (server.ts) und waere ueber Tailscale tot.
    start = (HEADLESS / "start.sh").read_text(encoding="utf-8")
    assert '"lanEnabled": true' in start
    assert "if [ ! -e" in start          # vorhandene server.json bleibt unangetastet
    assert 'exec "$@"' in start
    assert b"\r\n" not in (HEADLESS / "start.sh").read_bytes()


def test_bauen_loescht_nichts_auf_der_vm():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    for param in ("NurBauen", "Quelle", "Ziel"):
        assert f"${param}" in skript
    assert "offload-vm:~/rowboat-headless/app/" in skript
    assert "build:headless" in skript and "run deps" in skript
    code = re.sub(r"<#.*?#>", "", skript, flags=re.DOTALL)
    code = "\n".join(z for z in code.splitlines() if not z.lstrip().startswith("#"))
    assert not re.search(r"\brm\s|Remove-Item|rmdir|--delete|\bdel\s", code), "bauen.ps1 darf nichts loeschen"


def test_bauen_verweigert_den_arbeitsordner_als_ziel():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert re.search(r"if \(\$Ziel -match 'rowboat-data'\) \{ throw", skript)


def test_bauen_kopiert_relative_namen_aus_dist_headless():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    zeile = next(z for z in skript.splitlines() if "scp" in z and "$namen" in z)
    assert zeile.lstrip().startswith("Invoke-Schritt $dist ")   # Push-Location in dist-headless und zurueck
    assert "FullName" not in skript
    assert re.search(r"\$namen = @\(Get-ChildItem -LiteralPath \$dist -Name\)", skript)


def test_dockerignore_ohne_node_modules():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    assert "app/node_modules" in zeilen


def test_firewall_nur_loopback_und_tailnet():
    regel = (HEADLESS / "rowboat-firewall.nft").read_text(encoding="utf-8")
    flach = " ".join(regel.split())
    assert "table inet rowboat {" in flach
    assert "type filter hook input priority -10; policy accept;" in flach
    accept = flach.index('iifname { "lo", "tailscale0" } tcp dport 3220-3229 accept')
    drop = flach.index("tcp dport 3220-3229 drop")
    assert accept < drop
    assert "flush ruleset" not in flach   # Dockers Tabellen bleiben unberuehrt
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    assert "## Firewall (vor dem ersten Start)" in readme
    assert "sudo nft -f" in readme and "enable --now rowboat-firewall" in readme and "NICHT `nftables.service`" in readme
    assert "port 3220 is taken" in readme


# --- Task 4: Claude-Shim mit Budget-Huelle -------------------------------------------------------

SHIM = HEADLESS / "shim"
SHIM_DATEIEN = ("claude_code_openai_shim.py", "claude_code_openai_tools.py", "claude_budget.py",
                "agent_budget.yaml", "rowboat_shim_huelle.py")


def _befehl(svc: dict) -> str:
    cmd = svc.get("command", "")
    return " ".join(cmd) if isinstance(cmd, list) else str(cmd)


def test_shim_nur_loopback():
    svc = dienst("rowboat-shim")
    assert svc["network_mode"] == "host"          # Rowboat (Host-Netz) erreicht 127.0.0.1:8121
    assert "ports" not in svc
    befehl = _befehl(svc)
    assert "--host 127.0.0.1" in befehl and "--port 8121" in befehl
    assert "0.0.0.0" not in befehl
    assert "rowboat_shim_huelle.py" in befehl     # nie den Shim ohne Budget-Huelle starten
    env = umgebung(svc)
    assert env["SHIM_TOOL_CALLS"] == "1"
    # Die Faehigkeit "konzept" ist ueber 20.000 Zeichen lang; die Uebergabe steht hinten.
    assert int(env["SHIM_RESULT_LIMIT"]) >= 60000
    assert env["VIBEMIND_AGENT"] == "rowboat-server"
    assert env["VIBEMIND_BUDGET_DIR"] == "/budget"
    probe = " ".join(svc["healthcheck"]["test"])
    assert "127.0.0.1:8121/v1/models" in probe


def test_shim_token_nur_aus_datei():
    svc = dienst("rowboat-shim")
    assert svc["env_file"] in ("./claude-token", ["./claude-token"])
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in umgebung(svc)
    for datei in ("Dockerfile", "start.sh", "rowboat_shim_huelle.py"):
        text = (SHIM / datei).read_text(encoding="utf-8")
        assert not re.search(r"sk-ant-|CLAUDE_CODE_OAUTH_TOKEN\s*=\s*\S", text), datei
    assert "sk-ant-" not in (HEADLESS / "compose.yml").read_text(encoding="utf-8")
    # start.sh prueft nur, dass der Token da ist, und gibt ihn nie aus.
    start = (SHIM / "start.sh").read_text(encoding="utf-8")
    assert '[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]' in start
    assert not re.search(r"(echo|printf)[^\n]*\$\{?CLAUDE_CODE_OAUTH_TOKEN", start)
    assert b"\r\n" not in (SHIM / "start.sh").read_bytes()


def test_shim_budget_volume():
    svc = dienst("rowboat-shim")
    # Lange Form ohne create_host_path: fehlt ./budget, legt Docker ihn NICHT als root an.
    assert svc["volumes"] == [{"type": "bind", "source": "./budget", "target": "/budget",
                               "bind": {"create_host_path": False}}]


def test_shim_dockerfile():
    zeilen = (SHIM / "Dockerfile").read_text(encoding="utf-8").splitlines()
    assert zeilen[0] == "FROM node:22-bookworm-slim"
    text = "\n".join(zeilen)
    assert re.search(r"npm install -g @anthropic-ai/claude-code@\d+\.\d+\.\d+", text)   # gepinnt
    assert "python3-yaml" in text                  # claude_budget braucht pyyaml
    for datei in SHIM_DATEIEN:
        assert datei in text
    assert "USER node" in text
    assert "VIBEMIND_BUDGET_CONFIG=/opt/shim/agent_budget.yaml" in text


def test_bauen_kopiert_shim_kontext():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    for datei in SHIM_DATEIEN:
        assert datei in skript
    assert "rowboat-server:" in skript              # bricht ab, wenn der Budget-Eintrag fehlt
    assert "mkdir -p -m 0700 $basis/budget" in skript


def _budget_yaml() -> Path | None:
    for ort in HEADLESS.parents:
        kandidat = ort / "config" / "agent_budget.yaml"
        if kandidat.is_file():
            return kandidat
    return None


def test_budget_eintrag_rowboat_server():
    pfad = _budget_yaml()
    if pfad is None:
        pytest.skip("aeusseres Repo mit config/agent_budget.yaml nicht vorhanden (CI ohne Vibemind_V1)")
    eintrag = yaml.safe_load(pfad.read_text(encoding="utf-8"))["agenten"]["rowboat-server"]
    assert eintrag == {"bereich": "wissen", "klasse": "auftrag", "modell": "sonnet",
                       "tagesgrenze": 300, "wrapper": "shim"}   # D6 (26.10.): Berechtigungspruefung je Werkzeugaufruf


def test_dockerignore_haelt_token_und_budget_aus_dem_build():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    assert "claude-token" in zeilen and "budget/" in zeilen


def test_server_wartet_auf_gesunde_shim():
    import yaml
    dienste = yaml.safe_load((HEADLESS / "compose.yml").read_text(encoding="utf-8"))["services"]
    assert dienste["rowboat-server"]["depends_on"] == {"rowboat-shim": {"condition": "service_healthy"}}


def test_firewall_einheit_ohne_nftables_conf():
    einheit = (HEADLESS / "rowboat-firewall.service").read_text(encoding="utf-8")
    assert "Before=network-pre.target docker.service" in einheit
    assert "ExecStart=/usr/sbin/nft -f /etc/nftables.d/rowboat-firewall.nft" in einheit
    assert "flush ruleset" not in einheit.replace('"flush ruleset"', "")
    bauen = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "'rowboat-firewall.service'" in bauen


WISSEN = HEADLESS / "wissen"


def test_wissen_dienst_vertrag():
    svc = dienst("rowboat-wissen")
    env = umgebung(svc)
    assert svc["build"] == "./wissen"
    assert svc["network_mode"] == "host"
    assert "ports" not in svc
    assert "depends_on" not in svc                   # unabhaengig vom Rowboat-Server
    assert svc["restart"] == "unless-stopped"
    assert svc["mem_limit"] == "512m"
    # Ein verwaister `docker exec`-Prozess (2026-10-26: Endlos-Glob durch /sys) darf nur einen Kern belegen.
    assert svc["cpus"] == "1.0"
    assert svc["user"] == "1000:1000"
    assert svc["volumes"] == [
        {"type": "bind", "source": "/home/debian/rowboat-data/knowledge", "target": "/wissen",
         "read_only": True, "bind": {"create_host_path": False}},
        {"type": "bind", "source": "./wissen-index", "target": "/index",
         "bind": {"create_host_path": False}},
    ]
    assert all(v["bind"]["create_host_path"] is False for v in svc["volumes"])
    assert env["WISSEN_PORT"] == "3240"
    assert env["WISSEN_ORDNER"] == "/wissen"
    assert env["WISSEN_INDEX"] == "/index/wissen.sqlite"
    assert env["OLLAMA_URL"] == "http://100.84.127.84:11435"
    assert env["EMBED_MODELL"] == "qwen3-embedding:0.6b"
    assert env["EMBED_DIM"] == "1024" and env["EMBED_NUM_CTX"] == "4096"
    assert env["INDEX_INTERVALL_S"] == "600"
    probe = " ".join(svc["healthcheck"]["test"])
    assert "http://127.0.0.1:3240/gesund" in probe


def test_wissen_dockerfile():
    text = (WISSEN / "Dockerfile").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "FROM python:3.11-slim"
    assert "pip install --no-cache-dir -r requirements.txt" in text
    assert "COPY wissen_suche/ /opt/wissen_suche/" in text
    assert 'CMD ["python", "-m", "wissen_suche.server"]' in text
    zeilen = (WISSEN / "requirements.txt").read_text(encoding="utf-8").splitlines()
    anforderungen = [z for z in zeilen if z.strip() and not z.startswith("#")]
    # pydantic gepinnt: mcp 1.9.4 importiert nicht mehr mit pydantic >= 2.12
    # onnxruntime und tokenizers: Laufzeit fuer die lokalen Modelle (wissen_suche/lokal.py). Die Modelle
    # selbst kommen nie ins Image.
    assert anforderungen == ["mcp==1.9.4", "numpy==2.1.3", "pydantic==2.11.7",
                             "onnxruntime==1.24.4", "tokenizers==0.21.4"]


def test_kein_modell_im_image():
    # Betreiber 25.12.2026: die zwei kleinen Hilfsmodelle (Einbetter, Nachsortierer) duerfen auf dem Mini-PC
    # rechnen. Ins Image kommt dafuer nur die Laufzeit onnxruntime; Modell-Dateien und Sprachmodelle nie.
    verboten = re.compile(r"torch|sentence-transformers|transformers|llama|ollama/ollama|vllm|\.onnx|huggingface"
                          r"|fastembed|ctranslate2|\.gguf|COPY\s+modell",
                          re.IGNORECASE)
    for datei in ("requirements.txt", "Dockerfile"):
        text = (WISSEN / datei).read_text(encoding="utf-8")
        assert not verboten.search(text), datei
        zeilen = [z for z in text.splitlines() if "onnx" in z.lower() and not z.lstrip().startswith("#")]
        assert zeilen == (["onnxruntime==1.24.4"] if datei == "requirements.txt" else []), datei


def test_bauen_kopiert_wissen_kontext():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "wissen_suche" in skript
    assert "requirements.txt" in skript
    assert "mkdir -p -m 0700 $basis/wissen-index" in skript
    assert "$basis/wissen/wissen_suche" in skript


def test_dockerignore_haelt_wissen_aus_dem_server_build():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    assert "wissen/" in zeilen and "wissen-index/" in zeilen


def test_readme_bedeutungssuche():
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    assert "## Bedeutungssuche" in readme
    assert "3240" in readme and "/gesund" in readme


# --- Teil D: Werkzeug-Container vibemind-werkzeuge ----------------------------------------------

WERKZEUGE = HEADLESS / "werkzeuge"


def test_werkzeuge_dienst_vertrag():
    svc = dienst("rowboat-werkzeuge")
    env = umgebung(svc)
    assert svc["build"] == "./werkzeuge"
    assert svc["image"] == "rowboat-werkzeuge:local"
    assert svc["network_mode"] == "host"
    assert "ports" not in svc
    assert svc["restart"] == "unless-stopped"
    assert svc["mem_limit"] == "256m"
    assert "depends_on" not in svc
    assert "volumes" not in svc                       # sieht nichts von /data (rowboat-data)
    # Fehlt werkzeuge.env, startet der Stack trotzdem (die Werkzeuge melden "nicht eingerichtet")
    assert svc["env_file"] == [{"path": "./werkzeuge.env", "required": False}]
    assert env["WERKZEUGE_PORT"] == "8150"
    assert env["PC_SUCHE_URL"] == "http://100.84.127.84:8149"
    assert env["GITHUB_BESITZER"] == "Flissel=GITHUB_LESEN_FLISSEL,Vibemind-LAB=GITHUB_LESEN_VIBEMIND_LAB"
    assert env["GITEA_URL"] == "http://127.0.0.1:3002"   # Loopback: Host-Netz, Gitea-Port der VM
    probe = " ".join(svc["healthcheck"]["test"])
    assert "http://127.0.0.1:8150/health" in probe and "python3" in probe
    # Der Rowboat-Server haengt nicht vom Werkzeug-Container ab
    assert "rowboat-werkzeuge" not in dienst("rowboat-server")["depends_on"]


def test_mcp_eintrag_ohne_geheimnis():
    e = json.loads((HEADLESS / "mcp-eintrag.json").read_text(encoding="utf-8"))
    # OHNE Schraegstrich: mcp 1.27 bedient /mcp und leitet /mcp/ per 307 um (rowboat-wissen mit
    # mcp 1.9.4 ist umgekehrt und braucht /mcp/, Teil C 231107b6) - am 26.10. mit TestClient geprueft.
    # rowboat-auftraege und rowboat-vorbilder: der Bearer-Kopf ist nur ein Platzhalter; den Wert traegt der Betreiber
    # auf der VM aus der genannten Datei ein (README "Auftraege" und "Vorbilder").
    # vibemind-werkzeuge: ebenso nur ein Platzhalter; den Wert traegt werkzeuge-dienstschluessel.sh aus der Zeile
    # WERKZEUGE_ZUGANG in werkzeuge.env ein (README "Dienstschlüssel einrichten").
    assert e == {"vibemind-werkzeuge": {"type": "http", "url": "http://127.0.0.1:8150/mcp",
                                        "headers": {"Authorization": "Bearer <AUS-UMGEBUNG WERKZEUGE_ZUGANG>"}},
                 "rowboat-auftraege": {"type": "http", "url": "http://127.0.0.1:8156/mcp",
                                       "headers": {"Authorization": "Bearer <AUS-DATEI auftraege-zugang>"}},
                 "rowboat-vorbilder": {"type": "http", "url": "http://127.0.0.1:8161/mcp",
                                       "headers": {"Authorization": "Bearer <AUS-DATEI vorbilder-zugang>"}}}


def test_compose_kennt_den_dienstschluessel_nicht():
    """Der Dienstschluessel kommt nur ueber env_file (werkzeuge.env); compose.yml bleibt dafuer unveraendert und
    nennt ihn nicht. Der Healthcheck bleibt auf GET /health, das ohne Schluessel offen ist."""
    compose = (HEADLESS / "compose.yml").read_text(encoding="utf-8")
    assert "WERKZEUGE_ZUGANG" not in compose
    svc = dienst("rowboat-werkzeuge")
    assert svc["env_file"] == [{"path": "./werkzeuge.env", "required": False}]
    assert "http://127.0.0.1:8150/health" in " ".join(svc["healthcheck"]["test"])
    assert "WERKZEUGE_ZUGANG" not in umgebung(svc)


def test_dockerignore_haelt_werkzeuge_env_fern():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    assert "werkzeuge.env*" in zeilen and ".werkzeuge.env.neu.*" in zeilen and "werkzeuge/" in zeilen


def _flach(text: str) -> str:
    return " ".join(text.split())


def _readme_werkzeuge() -> str:
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    assert "## Werkzeuge `rowboat-werkzeuge`" in readme
    return _flach(readme.split("## Werkzeuge `rowboat-werkzeuge`", 1)[1].split("\n## ", 1)[0])


def test_readme_werkzeuge_mit_dienstschluessel_nur_lokal():
    """Seit dem Dienstschluessel ist der Endpunkt nicht mehr ohne Anmeldung (frueher hielt dieser Test das fest)."""
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    teil = _readme_werkzeuge()
    assert "127.0.0.1:8150/mcp" in teil
    assert "ohne Anmeldung" not in readme and "keine eigene Anmeldung" not in readme
    for wort in ("Dienstschlüssel", "`Authorization: Bearer …`", "`GET /health`", "503", "`werkzeuge.env`",
                 "`config/mcp.json`"):
        assert wort in teil, wort
    assert "noch nicht gebaut" not in readme and "Entscheidung des Betreibers steht aus" not in readme


def test_readme_dienstschluessel_einrichten_in_der_reihenfolge_ohne_luecke():
    """Runde 1 (R1): Rowboat liest mcp.json bei jedem Aufruf neu; der Server muss dafuer nicht neu starten. Erst die
    Dateien, dann das Skript, dann das alte Abbild festhalten und den Dienst neu erzeugen, dann pruefen."""
    teil = _readme_werkzeuge()
    assert "### Dienstschlüssel einrichten" in teil
    abschnitt = teil.split("### Dienstschlüssel einrichten", 1)[1]
    schritte = ["0. ", "`bauen.ps1` überträgt nur die Dateien", "503",
                "1. ", "`bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh`", "bei jedem Aufruf neu",
                "2. ", "`docker tag rowboat-werkzeuge:local rowboat-werkzeuge:vor-dienstschluessel`",
                "`docker compose up -d --build --no-deps rowboat-werkzeuge`",
                "3. ", '`"zugang": "gesetzt"`', "401", "Rowboat-Server einmal neu starten",
                "Rückweg:", "`docker tag rowboat-werkzeuge:vor-dienstschluessel rowboat-werkzeuge:local`",
                "`docker compose up -d --no-build --force-recreate --no-deps rowboat-werkzeuge`",
                "`bash ~/rowboat-headless/werkzeuge-dienstschluessel.sh --neu`",
                "`docker compose up -d --force-recreate --no-deps rowboat-werkzeuge`"]
    orte = [abschnitt.find(s) for s in schritte]
    assert -1 not in orte and orte == sorted(orte), dict(zip(schritte, orte))
    assert "Dazwischen scheitern Aufrufe mit 401, und zwar gleich nach dem Skript." in abschnitt
    # Runde 2: der Tag gilt nur beim ersten Mal und steht in Schritt 2.
    satz = ("Bei einem späteren Neubau den Tag nicht noch einmal setzen, sonst zeigt der Rückweg auf das schon neue "
            "Abbild.")
    assert orte[schritte.index("2. ")] < abschnitt.find(satz) < orte[schritte.index("3. ")]
    assert ("Zwei Läufe des Skripts gleichzeitig und Änderungen an den MCP-Servern über Rowboats Oberfläche während "
            "eines Laufs vermeiden (das Skript sperrt die Dateien nicht).") in abschnitt
    assert "Rechner der Zentrale" in abschnitt


def test_readme_kein_neustart_damit_mcp_json_gelesen_wird():
    readme = _flach((HEADLESS / "README.md").read_text(encoding="utf-8"))
    skript = (HEADLESS / "werkzeuge-dienstschluessel.sh").read_text(encoding="utf-8")
    bauen = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    for name, text in (("README.md", readme), ("Skript", skript), ("bauen.ps1", bauen)):
        assert "damit er `mcp.json` liest" not in text and "damit er mcp.json liest" not in text, name
    # Der erste Codeblock mit dem Bau-Befehl verweist auf die Reihenfolge.
    teil = _readme_werkzeuge()
    hinweis = teil.find("Beim ersten Ausrollen mit Dienstschlüssel gilt die Reihenfolge aus „Dienstschlüssel "
                        "einrichten“")
    assert -1 < hinweis < teil.find("docker compose up -d --build rowboat-werkzeuge # nur mit Betreiber-OK")


def test_bauen_hinweis_dienstschluessel_vor_dem_start():
    """bauen.ps1 baut den Dienst nicht selbst; die Start-Hinweise sagen, dass rowboat-werkzeuge erst nach dem
    Einrichte-Skript neu gebaut wird (sonst lehnt der neue Dienst ohne Schluessel alles mit 503 ab)."""
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    zeilen = [z for z in skript.splitlines() if z.lstrip().startswith("Write-Host") and "bertragen nach" in z]
    werkzeuge = [z for z in zeilen if "Werkzeuge uebertragen" in z]
    ende = [z for z in zeilen if "Uebertragen nach" in z]
    assert len(werkzeuge) == 1 and len(ende) == 1
    for zeile in (werkzeuge[0], ende[0]):
        assert "werkzeuge-dienstschluessel.sh" in zeile and "Dienstschluessel einrichten" in zeile, zeile
        assert zeile.index("werkzeuge-dienstschluessel.sh") < zeile.index("Start:"), zeile
    # Runde 2: der Befehl am Ende baut alle Dienste, also auch rowboat-werkzeuge.
    hinweis = ("Beim ersten Ausrollen mit Dienstschluessel zuerst werkzeuge-dienstschluessel.sh laufen lassen, dann "
               "erst bauen (README 'Dienstschluessel einrichten'); der Befehl baut auch rowboat-werkzeuge.")
    assert hinweis in ende[0] and ende[0].index(hinweis) < ende[0].index("Start:"), ende[0]


def test_readme_nennt_die_grenze_des_schluessels():
    teil = _readme_werkzeuge()
    assert "Der Schlüssel schützt nur gegen Aufrufer, die ihn nicht kennen." in teil
    assert "`docs/superpowers/specs/2026-12-22-werkzeug-dienst-umweg-befund.md`" in teil


def test_bauen_mkdir_mit_leerzeichen():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert not re.search(r"\S&&|&&\S", skript)


def test_werkzeuge_dockerfile_pinnt_mcp():
    text = (WERKZEUGE / "Dockerfile").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "FROM python:3.12-slim"
    assert "pip install --no-cache-dir mcp==1.27.0" in text
    for datei in ("server.py", "github_lesen.py", "gitea_lesen.py", "pc_suche_relay.py", "pc_browser_relay.py"):
        assert datei in text
    assert "USER 1000:1000" in text
    assert 'CMD ["python3", "/opt/werkzeuge/server.py"]' in text
    assert not re.search(r"(?i)werkzeuge\.env|token\s*=", text)


def test_bauen_kopiert_werkzeuge_kontext():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "[switch]$NurWerkzeuge" in skript
    for datei in ("github_lesen.py", "gitea_lesen.py", "pc_suche_relay.py", "server.py", "werkzeuge-zugang-eintragen.sh",
                  "mcp-eintrag.json", "pc_browser_relay.py", "werkzeuge-dienstschluessel.sh"):
        assert datei in skript
    assert "$basis/werkzeuge" in skript
    # Das Einrichte-Skript des Dienstschluessels geht denselben Weg wie werkzeuge-zugang-eintragen.sh.
    oben = re.search(r"\$werkzeugeOben = @\(([^)]*)\)", skript)
    assert oben is not None
    assert {"'werkzeuge-zugang-eintragen.sh'", "'werkzeuge-dienstschluessel.sh'", "'mcp-eintrag.json'"} <= \
        {t.strip() for t in oben.group(1).split(",")}
    assert (HEADLESS / "werkzeuge-dienstschluessel.sh").is_file()
    # werkzeuge.env wird hier nie angelegt oder kopiert (kommt nur per rowboat-zugang ueber ssh-stdin)
    code = re.sub(r"<#.*?#>", "", skript, flags=re.DOTALL)
    code = "\n".join(z for z in code.splitlines() if not z.lstrip().startswith("#"))
    assert "werkzeuge.env" not in code


def test_bauen_nur_werkzeuge_ueberspringt_den_server_bau():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    zweig = skript.index("if ($NurWerkzeuge)")
    assert zweig < skript.index("Invoke-Schritt $Quelle @('npm', 'run', 'deps')")


# --- Teil B der Konzept-Flaeche: Auftraege-Container rowboat-auftraege -----------------------------------

AUFTRAEGE = HEADLESS / "auftraege"
WISSEN_NUR_LESEND = {"type": "bind", "source": "/home/debian/rowboat-data/knowledge", "target": "/wissen",
                     "read_only": True, "bind": {"create_host_path": False}}


def test_auftraege_dienst_vertrag():
    svc = dienst("rowboat-auftraege")
    env = umgebung(svc)
    assert svc["build"] == "./auftraege"
    assert svc["image"] == "rowboat-auftraege:local"
    # Host-Netz ohne ports: der Dienst bindet nur 127.0.0.1 (server.HOST), nur Prozesse auf der VM erreichen ihn.
    assert svc["network_mode"] == "host"
    assert "ports" not in svc
    assert svc["restart"] == "unless-stopped"
    assert svc["mem_limit"] == "256m"
    assert svc["cpus"] == "0.5"
    assert svc["user"] == "1000:1000"
    assert "depends_on" not in svc
    assert env["AUFTRAEGE_PORT"] == "8156"
    assert env["WISSEN_ORDNER"] == "/wissen"
    assert env["SALES_UI_URL"] == "http://127.0.0.1:8791"
    assert env["AUFTRAEGE_ZUGANG_DATEI"] == "/schluessel/auftraege-zugang"
    assert env["SALES_SCHLUESSEL_DATEI"] == "/schluessel/sales-schluessel"
    assert env["AUFTRAEGE_LOG"] == "/log/auftraege.log"
    # Laden-Anzeige ist kein Geheimnis, aber je Ausrollen verschieden: aus auftraege.env; fehlt sie, startet der
    # Dienst nicht (server.StartFehler), die anderen Dienste bleiben davon unberuehrt.
    assert svc["env_file"] == [{"path": "./auftraege.env", "required": False}]
    probe = " ".join(svc["healthcheck"]["test"])
    assert "http://127.0.0.1:8156/health" in probe and "python3" in probe
    assert "rowboat-auftraege" not in dienst("rowboat-server")["depends_on"]


def test_auftraege_nur_im_eigenen_profil():
    # I1: ein "docker compose up -d" fuer den ganzen Stapel darf nicht an fehlenden Schluesseldateien scheitern.
    compose = yaml.safe_load((HEADLESS / "compose.yml").read_text(encoding="utf-8"))
    for name, svc in compose["services"].items():
        assert "rowboat-auftraege" not in (svc.get("depends_on") or []), name
        if name == "rowboat-auftraege":
            assert svc["profiles"] == ["auftraege"]
        elif name not in ("rowboat-vorbilder", "rowboat-gedaechtnis", "rowboat-gedaechtnis-shim",
                          "rowboat-zahlen"):                          # eigene Profile, siehe unten
            assert "profiles" not in svc, name


def test_auftraege_container_gehaertet():
    svc = dienst("rowboat-auftraege")
    assert svc["read_only"] is True
    assert svc["tmpfs"] == ["/tmp"]
    assert svc["cap_drop"] == ["ALL"]
    assert "cap_add" not in svc and "privileged" not in svc
    assert svc["security_opt"] == ["no-new-privileges:true"]
    assert svc["pids_limit"] == 64
    assert svc["user"] == "1000:1000"
    # Schreibbar ist nur das Protokoll (eigener Mount); alles andere nur lesend.
    schreibbar = [v["target"] for v in svc["volumes"] if not v.get("read_only")]
    assert schreibbar == ["/log"]


def test_andere_dienste_ohne_auftraege_haertung_unveraendert():
    # Die Haertung gilt nur fuer rowboat-auftraege; die anderen Dienste bleiben wie sie waren.
    for name in ("rowboat-server", "rowboat-shim", "rowboat-werkzeuge", "rowboat-wissen"):
        svc = dienst(name)
        for schluessel in ("profiles", "read_only", "cap_drop", "security_opt", "pids_limit", "tmpfs"):
            assert schluessel not in svc, (name, schluessel)


def test_auftraege_wissen_nur_lesend_und_schluessel_pflicht():
    volumes = dienst("rowboat-auftraege")["volumes"]
    assert volumes[0] == WISSEN_NUR_LESEND
    # Schluesseldateien als nur lesende Datei-Mounts ohne create_host_path: fehlt eine, legt compose den Container
    # nicht an (und erfindet keinen root-Ordner an ihrer Stelle); ist sie leer, verweigert server.py den Start.
    assert volumes[1:3] == [
        {"type": "bind", "source": "./auftraege-zugang", "target": "/schluessel/auftraege-zugang", "read_only": True,
         "bind": {"create_host_path": False}},
        {"type": "bind", "source": "./sales-schluessel", "target": "/schluessel/sales-schluessel", "read_only": True,
         "bind": {"create_host_path": False}},
    ]
    assert volumes[3] == {"type": "bind", "source": "./auftraege-log", "target": "/log",
                          "bind": {"create_host_path": False}}
    assert len(volumes) == 4
    assert all(v["read_only"] for v in volumes if v["target"] != "/log")


def test_auftraege_ports_stimmen_mit_dem_dienst():
    import importlib.util
    import sys
    sys.path.insert(0, str(AUFTRAEGE))
    spec = importlib.util.spec_from_file_location("auftraege_server_deploy", AUFTRAEGE / "server.py")
    modul = importlib.util.module_from_spec(spec)
    sys.modules["auftraege_server_deploy"] = modul          # dataclass loest Annotationen ueber sys.modules auf
    spec.loader.exec_module(modul)
    assert modul.HOST == "127.0.0.1" and modul.PORT_VORGABE == 8156
    assert modul.SALES_URL_VORGABE == umgebung(dienst("rowboat-auftraege"))["SALES_UI_URL"]


def test_auftraege_dockerfile():
    text = (AUFTRAEGE / "Dockerfile").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "FROM python:3.12-slim"
    assert "pip install --no-cache-dir mcp==1.27.0" in text
    assert "COPY server.py konzept_lesen.py kurzvideo_lesen.py strich_lesen.py song_lesen.py /opt/auftraege/" in text
    assert "USER 1000:1000" in text
    assert 'CMD ["python3", "/opt/auftraege/server.py"]' in text
    befehle = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))
    assert not re.search(r"(?i)auftraege-zugang|sales-schluessel|auftraege\.env|token\s*=", befehle)


def test_auftraege_eigene_module_sind_im_image_und_im_kontext():
    # Fehlt eines, startet der Container nicht (ImportError), und die Suite hier merkt es sonst nicht.
    quelle = (AUFTRAEGE / "server.py").read_text(encoding="utf-8")
    module = {p.name for p in AUFTRAEGE.glob("*.py") if re.search(rf"^import {p.stem}\b", quelle, re.M)}
    assert module == {"konzept_lesen.py", "kurzvideo_lesen.py", "strich_lesen.py", "song_lesen.py"}
    dockerfile = (AUFTRAEGE / "Dockerfile").read_text(encoding="utf-8")
    kopiert = next(z for z in dockerfile.splitlines() if z.startswith("COPY ")).split()
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    dateien = re.search(r"^\$auftraegeDateien = @\((.*)\)$", skript, re.M).group(1)
    for name in module | {"server.py"}:
        assert name in kopiert and f"'{name}'" in dateien, name


def test_kurzvideo_stufe_4_ausrollen_ohne_shim_und_ohne_adressen():
    datei = HEADLESS.parents[3] / "docs" / "operations" / "2026-12-31-kurzvideo-stufe-4-uebergabe-ausrollen.md"
    text = datei.read_text(encoding="utf-8")
    schritte = [text.index(f"## Schritt {n}: {name}") for n, name in
                ((1, "Werkbank"), (2, "Sales"), (3, "Dienst"), (4, "Skill"))]
    assert schritte == sorted(schritte)
    for i, start in enumerate(schritte):
        teil = text[start:(schritte + [text.index("## Schritt 5")])[i + 1]]
        assert "**Rückweg:**" in teil and "**Startet neu:**" in teil, teil[:40]
    befehle = "\n".join(re.findall(r"```\n(.*?)```", text, re.S))
    assert "bauen.ps1" not in befehle and "shim" not in befehle.lower() and "budget" not in befehle.lower()
    for zeile in befehle.splitlines():
        for teil in zeile.split("&&"):
            if "docker compose" in teil:
                assert "--profile auftraege" in teil and "rowboat-auftraege" in teil, teil
    kopiert = next(z for z in befehle.splitlines() if "scp " in z)
    for name in ("Dockerfile", "server.py", "konzept_lesen.py", "kurzvideo_lesen.py"):
        assert name in kopiert
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text) and "@" not in text


def test_dockerignore_haelt_auftraege_schluessel_fern():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    for muster in ("auftraege/", "auftraege.env", "auftraege-zugang", "sales-schluessel", "auftraege-log/"):
        assert muster in zeilen, muster


def test_bauen_kopiert_auftraege_kontext():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "[switch]$NurAuftraege" in skript
    assert ("$auftraegeDateien = @('Dockerfile', 'server.py', 'konzept_lesen.py', 'kurzvideo_lesen.py', 'strich_lesen.py', "
            "'song_lesen.py')") in skript
    assert "$basis/auftraege" in skript and "mkdir -p -m 0700 $basis/auftraege-log" in skript
    zweig = skript.index("if ($NurAuftraege)")
    assert zweig < skript.index("Invoke-Schritt $Quelle @('npm', 'run', 'deps')")
    # Schluesseldateien und Einstellungen legt das Skript nie an und kopiert sie nie (nur der Betreiber auf der VM).
    code = re.sub(r"<#.*?#>", "", skript, flags=re.DOTALL)
    code = "\n".join(z for z in code.splitlines() if not z.lstrip().startswith("#"))
    for name in ("auftraege-zugang", "sales-schluessel", "auftraege.env"):
        assert name not in code, name
    # Gedruckte Startbefehle fuer den Auftraege-Dienst nennen das Profil (sonst startet compose ihn nicht).
    for zeile in skript.splitlines():
        if "up -d" in zeile and "rowboat-auftraege" in zeile:
            assert "--profile auftraege" in zeile, zeile


def test_readme_auftraege():
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    teil = readme.split("## Aufträge `rowboat-auftraege` (127.0.0.1:8156)", 1)[1].split("\n## ", 1)[0]
    for wort in ("127.0.0.1:8156/mcp", "`video_auftrag_aus_konzept(", "`kurzvideo_auftrag_aus_konzept(",
                 "`strich_auftrag_aus_konzept(", "`song_auftrag_aus_konzept(", "auftraege-zugang",
                 "sales-schluessel",
                 "AUFTRAEGE_LADEN_ANZEIGE", "SALES_UI_ANZEIGE_URL", "umask 077", "stty -echo", "mcp.json", "Rückweg",
                 "/health", "401", "readOnlyMcpTools", "auftraege.log", "Neustart", "--profile auftraege",
                 "vorbereitet", "500 Zeichen", "O_EXCL"):
        assert wort in teil, wort
    assert "read -rs" not in teil and "`stand`" not in teil and "pfad, stand" not in teil
    for zeile in teil.splitlines():
        if "docker compose" in zeile and "up" in zeile and "rowboat-auftraege" in zeile:
            assert "--profile auftraege" in zeile, zeile
    # Kein Befehl gibt einen Schluessel aus: kein cat der Schluesseldateien, echo/printf nur in eine Datei.
    for zeile in teil.splitlines():
        if "auftraege-zugang" in zeile or "sales-schluessel" in zeile:
            assert not re.search(r"\bcat\b", zeile), zeile
            assert not re.search(r"\b(echo|printf)\b", zeile) or ">" in zeile, zeile


def test_auftraege_readme_nennt_reihenfolge_und_einheitliche_dateinamen():
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    abschnitt = readme[readme.index("## Aufträge `rowboat-auftraege`"):]
    for muster in ("Reihenfolge beim Ausrollen", "SQL in Sales zuerst", "--profile auftraege", "UI_BASIS_URL",
                   "SALES_UI_ANZEIGE_URL", "ss -ltn | grep ':8156 '", "03_RUNBOOK.md", "Rückweg"):
        assert muster in abschnitt, muster
    assert abschnitt.index("SQL in Sales zuerst") < abschnitt.index("Zuletzt der Eintrag in `mcp.json`")
    # Dieselben zwei Dateinamen wie compose.yml und mcp-eintrag.json
    compose = (HEADLESS / "compose.yml").read_text(encoding="utf-8")
    eintrag = (HEADLESS / "mcp-eintrag.json").read_text(encoding="utf-8")
    for name in ("auftraege-zugang", "sales-schluessel"):
        assert name in compose and name in abschnitt
    assert "auftraege-zugang" in eintrag
    assert "auftraege-sales-schluessel" not in compose + eintrag
    assert "auftraege-sales-schluessel" not in abschnitt.replace("(`auftraege-sales-schluessel`)", "")


# --- Vorbilder-Suche: Container rowboat-vorbilder --------------------------------------------------------

VORBILDER = HEADLESS / "vorbilder"
VORBILDER_MODULE = ["server.py", "vorbilder_ablage.py", "vorbilder_seite.py", "vorbilder_themen.py",
                    "vorbilder_youtube.py", "youtube_zahlen.py"]
VORBILDER_NUR_AM_ZIEL = ("vorbilder-zugang", "youtube-schluessel", "vorbilder.env")


def _einhaengung(quelle: str, ziel: str, nur_lesend: bool) -> dict:
    return {"type": "bind", "source": quelle, "target": ziel, **({"read_only": True} if nur_lesend else {}),
            "bind": {"create_host_path": False}}


def _vorbilder_server():
    import importlib.util
    import sys
    sys.path.insert(0, str(VORBILDER))
    spec = importlib.util.spec_from_file_location("vorbilder_server_deploy", VORBILDER / "server.py")
    modul = importlib.util.module_from_spec(spec)
    sys.modules["vorbilder_server_deploy"] = modul          # dataclass loest Annotationen ueber sys.modules auf
    spec.loader.exec_module(modul)
    return modul


def test_vorbilder_dienst_vertrag():
    svc = dienst("rowboat-vorbilder")
    assert svc["build"] == "./vorbilder"
    assert svc["image"] == "rowboat-vorbilder:local"
    assert svc["network_mode"] == "host"             # der Dienst bindet nur 127.0.0.1 (server.HOST)
    assert "ports" not in svc
    assert svc["restart"] == "unless-stopped"
    assert svc["mem_limit"] == "256m"
    assert svc["cpus"] == "0.5"
    assert svc["env_file"] == [{"path": "./vorbilder.env", "required": False}]
    probe = " ".join(svc["healthcheck"]["test"])
    assert "http://127.0.0.1:8161/health" in probe and "python3" in probe


def test_vorbilder_nur_im_eigenen_profil():
    compose = yaml.safe_load((HEADLESS / "compose.yml").read_text(encoding="utf-8"))
    assert compose["services"]["rowboat-vorbilder"]["profiles"] == ["vorbilder"]
    assert "depends_on" not in compose["services"]["rowboat-vorbilder"]
    for name, svc in compose["services"].items():
        assert "rowboat-vorbilder" not in (svc.get("depends_on") or []), name


def test_vorbilder_container_gehaertet():
    svc = dienst("rowboat-vorbilder")
    assert svc["user"] == "1000:1000"
    assert svc["read_only"] is True
    assert svc["cap_drop"] == ["ALL"]
    assert "cap_add" not in svc and "privileged" not in svc
    assert svc["security_opt"] == ["no-new-privileges:true"]
    assert svc["pids_limit"] == 64


def test_vorbilder_einhaengungen():
    # Vom Wissensordner sieht der Dienst nur die Firmenprofile (lesend) und seinen eigenen Ordner.
    wissen = "/home/debian/rowboat-data/knowledge"
    assert dienst("rowboat-vorbilder")["volumes"] == [
        _einhaengung(f"{wissen}/companys", "/firmen", nur_lesend=True),
        _einhaengung(f"{wissen}/Vorbilder", "/seiten", nur_lesend=False),
        _einhaengung("./vorbilder-daten", "/ablage", nur_lesend=False),
        _einhaengung("./vorbilder-zugang", "/schluessel/vorbilder-zugang", nur_lesend=True),
        _einhaengung("./youtube-schluessel", "/schluessel/youtube-schluessel", nur_lesend=True),
    ]


def test_vorbilder_umgebung_passt_zum_dienst(tmp_path):
    """Die Umgebung aus compose.yml, mit den Einhaengungen auf Wegwerf-Ordner umgelegt, versteht der Dienst so."""
    svc, server = dienst("rowboat-vorbilder"), _vorbilder_server()
    env = umgebung(svc)
    ziele = {v["target"]: tmp_path / v["target"].strip("/") for v in svc["volumes"]}
    for ziel, ort in ziele.items():
        if ziel.startswith("/schluessel/"):
            ort.parent.mkdir(exist_ok=True)
            ort.write_text(f"wert-{ort.name}\n", encoding="utf-8")
        else:
            ort.mkdir()
    e = server.einstellungen_aus({n: str(ziele.get(w, w)) for n, w in env.items()}
                                 | {"VORBILDER_MARKEN": "radhaus=Radhaus"})
    assert (e.firmen, e.seiten, e.ablage) == (ziele["/firmen"], ziele["/seiten"], ziele["/ablage"])
    assert (e.zugang, e.youtube_schluessel) == ("wert-vorbilder-zugang", "wert-youtube-schluessel")
    assert env["VORBILDER_PORT"] == "8161" and e.port == server.PORT_VORGABE == 8161
    assert server.HOST == "127.0.0.1"
    # Die Marken stehen nur am Mini-PC: Dieses Repository ist oeffentlich. Auch welche Marke Erklaervideos sucht.
    assert "VORBILDER_MARKEN" not in env and "VORBILDER_ERKLAER" not in env
    assert e.erklaer == frozenset()
    kommentar = (HEADLESS / "compose.yml").read_text(encoding="utf-8").split("  rowboat-vorbilder:\n", 1)[0]
    assert "VORBILDER_ERKLAER" in kommentar.rsplit("# Vorbilder-Suche", 1)[1]


def test_vorbilder_dockerfile():
    text = (VORBILDER / "Dockerfile").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "FROM python:3.12-slim"
    # tzdata: Dem schlanken Image fehlen Zeitzonendaten, ZoneInfo("Europe/Berlin") scheiterte schon beim Import.
    assert re.search(r"^RUN pip install --no-cache-dir mcp==1\.27\.0 tzdata==\d{4}\.\d+$", text, re.M)
    kopiert = re.findall(r"^COPY (.+) /opt/vorbilder/$", text, re.M)
    assert [k.split() for k in kopiert] == [VORBILDER_MODULE]
    assert sorted(p.name for p in VORBILDER.glob("*.py")) == VORBILDER_MODULE
    assert "USER 1000:1000" in text
    assert 'CMD ["python3", "/opt/vorbilder/server.py"]' in text
    befehle = "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))
    assert not re.search(r"(?i)torch|onnx|transformers|llama|ollama|vllm|anthropic|openai", befehle)
    assert not re.search(r"(?i)zugang|schluessel|\.env|token\s*=", befehle)


def test_dockerignore_haelt_vorbilder_schluessel_fern():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    for muster in ("vorbilder/", "vorbilder.env", "vorbilder-zugang", "youtube-schluessel", "vorbilder-daten/"):
        assert muster in zeilen, muster


def test_bauen_kopiert_vorbilder_kontext_und_skill():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "[switch]$NurVorbilder" in skript
    liste = re.search(r"^\$vorbilderDateien = @\((.+)\)$", skript, re.M).group(1)
    assert [d.strip(" '") for d in liste.split(",")] == ["Dockerfile", *VORBILDER_MODULE]
    assert skript.index("if ($NurVorbilder)") < skript.index("Invoke-Schritt $Quelle @('npm', 'run', 'deps')")
    code = re.sub(r"<#.*?#>", "", skript, flags=re.DOTALL)
    zeilen = [z.strip() for z in code.splitlines() if not z.lstrip().startswith("#")]
    # Beide Wege (nur Vorbilder, ganzer Server) uebertragen dieselben Dateien und den Skill.
    kontext = "Invoke-Schritt $vorbilderOrdner (@('scp', '-q') + $vorbilderDateien + @(\"${vmHost}:$basis/vorbilder/\"))"
    skill = "Invoke-Schritt $vorbilderSkillOrdner @('scp', '-q', 'SKILL.md', \"${vmHost}:$vorbilderSkillZiel/\")"
    assert zeilen.count(kontext) == 2 and zeilen.count(skill) == 2
    assert "$vorbilderSkillOrdner = Join-Path $PSScriptRoot 'skills/vorbilder'" in zeilen
    assert "$vorbilderSkillZiel = '~/rowboat-data/skills/vorbilder'" in zeilen
    anlegen = [z for z in zeilen if "'ssh'" in z and "$basis/vorbilder" in z]
    assert len(anlegen) == 2
    for zeile in anlegen:
        assert "mkdir -p -m 0700 $basis/vorbilder-daten $basis/zahlen-daten" in zeile and "$vorbilderSkillZiel" in zeile
    # Schluessel, Einstellungen und die Aufgabe legt nur der Betreiber am Mini-PC an.
    for name in (*VORBILDER_NUR_AM_ZIEL, "aufgabe.yaml"):
        assert not any(name in z for z in zeilen), name
    for zeile in skript.splitlines():
        if "up -d" in zeile and "rowboat-vorbilder" in zeile:
            assert "--profile vorbilder" in zeile, zeile


# --- Zahlen-Tafel: Container rowboat-zahlen ----------------------------------------------------------------

def test_zahlen_dienst_vertrag():
    svc = dienst("rowboat-zahlen")
    assert svc["profiles"] == ["zahlen"] and "depends_on" not in svc
    assert svc["build"] == "./vorbilder"
    assert svc["image"] == "rowboat-zahlen:local"        # nie das Abbild des laufenden rowboat-vorbilder tauschen
    assert svc["command"] == ["python3", "/opt/vorbilder/youtube_zahlen.py"]
    assert svc["network_mode"] == "host" and "ports" not in svc and "env_file" not in svc
    assert svc["healthcheck"]["test"] == ["CMD", *svc["command"], "--gesund"]
    assert svc["restart"] == "unless-stopped" and svc["mem_limit"] == "128m"
    assert svc["user"] == "1000:1000" and svc["read_only"] is True and svc["tmpfs"] == ["/tmp"]
    assert svc["cap_drop"] == ["ALL"] and svc["security_opt"] == ["no-new-privileges:true"]


def test_zahlen_einhaengungen():
    # Der Ordner der Seite kann einen Namen enthalten: nur ueber ./.env am Mini-PC, nie in diesem Repository.
    svc = dienst("rowboat-zahlen")
    assert svc["volumes"] == [
        _einhaengung("./zahlen-daten", "/daten", nur_lesend=False),
        _einhaengung("${ZAHLEN_SEITE_ORDNER:-./zahlen-seite}", "/seite", nur_lesend=False),
        _einhaengung("./youtube-schluessel", "/schluessel/youtube-schluessel", nur_lesend=True),
    ]
    env = umgebung(svc)
    assert (env["DATEN_ORDNER"], env["SEITE_ORDNER"]) == ("/daten", "/seite")
    assert env["YOUTUBE_SCHLUESSEL_DATEI"] == "/schluessel/youtube-schluessel"
    assert "zahlen-daten/" in (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()


def test_readme_zahlen():
    teil = (HEADLESS / "README.md").read_text(encoding="utf-8").split("## Zahlen-Tafel `rowboat-zahlen`", 1)[1]
    for wort in ("liste.json", "verlauf.json", "ZAHLEN_SEITE_ORDNER", "--profile zahlen up -d --build rowboat-zahlen",
                 "abschalten", "30 Tage", "Rückweg"):
        assert wort in teil, wort


def test_readme_vorbilder():
    readme = (HEADLESS / "README.md").read_text(encoding="utf-8")
    teil = readme.split("## Vorbilder `rowboat-vorbilder` (127.0.0.1:8161)", 1)[1]
    teil = re.split(r"\n## (?!Themen\n)", teil)[0]           # "## Themen" steht dort als Beispiel im Codeblock
    for wort in ("127.0.0.1:8161/mcp", "knowledge/Vorbilder", "vorbilder-daten", "vorbilder-zugang",
                 "youtube-schluessel", "vorbilder.env", "VORBILDER_MARKEN", "--profile vorbilder", ".gitignore",
                 "`Vorbilder/`", "außerhalb", "umask 077", "/health", "401", "ss -ltn | grep ':8161 '", "O_EXCL",
                 "bg-tasks/vorbilder-suche/task.yaml", "active: false", "Rückweg", "zustand.json.beschaedigt-",
                 "readOnlyMcpTools", *(f"`{w}`" for w in ("vorbilder_suchen", "vorbilder_eintragen", "vorbilder_liste",
                                                          "vorbild_waehlen", "vorbild_abwaehlen"))):
        assert wort in teil, wort
    # Der Ordner darf erst entstehen, wenn die Versionierung ihn auslaesst; eingeschaltet wird zuletzt.
    assert teil.index("`Vorbilder/`") < teil.index("mkdir -p") < teil.index("up -d") < teil.index("task.yaml")
    # Erst sichern und vergleichen, dann ueberschreiben: compose.yml und mcp-eintrag.json gehoeren allen Diensten.
    for wort in ("origin/master...HEAD", "cp -p compose.yml mcp-eintrag.json", "diff --strip-trailing-cr"):
        assert teil.index(wort) < teil.index("bauen.ps1 -NurVorbilder"), wort
    assert teil.index("Fehlt die Datei oder kommt nicht 2 heraus: anhalten") < teil.index(">> .gitignore")
    assert teil.index("```markdown\n## Themen\n") < teil.index("task.yaml") < teil.index("Erster Lauf von Hand")
    assert 'mkdir -p "$b" && mkdir "$b/vorbilder-suche"' in teil
    # Zweite Klasse: je Marke einschalten, und wer eine Marke entfernt, nimmt sie auch dort heraus.
    assert "VORBILDER_ERKLAER" in teil and "Erklärvideo" in teil
    entfernen = teil.split("### Marke entfernen oder umbenennen", 1)[1]
    assert "VORBILDER_ERKLAER" in entfernen
    for wort in ("### Marke entfernen oder umbenennen", "### Aufgabe abgeschaltet", "nach 60 Sekunden", "`$`",
                 "Spätestens 30 Tage nach dem Schaden", "Mehr als sechs Marken", "sucht nicht neu", "Basis-Ablage",
                 "Suchindex"):
        assert wort in teil, wort
    for zeile in teil.splitlines():
        if re.search(r"docker compose.*\b(up|stop|rm)\b", zeile) and "rowboat-vorbilder" in zeile:
            assert "--profile vorbilder" in zeile, zeile
        if "vorbilder-zugang" in zeile or "youtube-schluessel" in zeile:
            assert not re.search(r"\bcat\b(?! >)", zeile), zeile
            assert not re.search(r"\b(echo|printf)\b", zeile) or ">" in zeile, zeile


# -- Gedaechtnis (Hindsight) mit eigenem Abo-Zugang: gebaut, nur im eigenen Profil ---------------

GEDAECHTNIS = HEADLESS / "gedaechtnis"
OHNE_ORDNER = {"create_host_path": False}


def test_gedaechtnis_dienste_nur_im_eigenen_profil():
    # Ein "docker compose up -d" fuer den ganzen Stapel startet weder Hindsight noch dessen Abo-Zugang.
    assert dienst("rowboat-gedaechtnis")["profiles"] == ["gedaechtnis"]
    assert dienst("rowboat-gedaechtnis-shim")["profiles"] == ["gedaechtnis"]
    compose = (HEADLESS / "compose.yml").read_text(encoding="utf-8")
    assert "docker compose --profile gedaechtnis up -d rowboat-gedaechtnis-shim rowboat-gedaechtnis" in compose


def test_gedaechtnis_zugang_eigenes_budget_und_nur_haiku():
    svc = dienst("rowboat-gedaechtnis-shim")
    env = umgebung(svc)
    assert svc["build"] == "./shim"
    # Eigener Abbild-Name: ein Neubau fuer das Gedaechtnis tauscht nicht das Abbild unter dem laufenden rowboat-shim.
    assert svc["image"] == "rowboat-gedaechtnis-shim:local" != dienst("rowboat-shim")["image"]
    assert svc["network_mode"] == "host" and "ports" not in svc
    befehl = _befehl(svc)
    assert "--host 127.0.0.1" in befehl and "--port 8192" in befehl and "0.0.0.0" not in befehl
    assert "rowboat_shim_huelle.py" in befehl            # nie ohne Budget-Huelle
    assert env["VIBEMIND_AGENT"] == "rowboat-gedaechtnis" != umgebung(dienst("rowboat-shim"))["VIBEMIND_AGENT"]
    assert env["VIBEMIND_BUDGET_DIR"] == "/budget"
    assert env["SHIM_NUR_MODELL"] == "claude-code-haiku"
    # Notiztext geht mit: die CLI darf in dem Container mit dem Abo-Token nichts lesen, schreiben oder ausfuehren.
    assert env["SHIM_OHNE_WERKZEUGE"] == "1"
    assert svc["cap_drop"] == ["ALL"] and svc["security_opt"] == ["no-new-privileges:true"]
    assert svc["pids_limit"] == 128
    assert "SHIM_TOOL_CALLS" not in env                   # Hindsight ruft keine Werkzeuge ueber den Zugang
    assert svc["env_file"] in ("./claude-token", ["./claude-token"])
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
    assert svc["volumes"] == [{"type": "bind", "source": "./budget", "target": "/budget", "bind": OHNE_ORDNER}]
    assert svc["mem_limit"] == "768m"
    assert "127.0.0.1:8192/v1/models" in " ".join(svc["healthcheck"]["test"])


def test_gedaechtnis_dienst_vertrag():
    svc = dienst("rowboat-gedaechtnis")
    env = umgebung(svc)
    assert svc["build"] == "./gedaechtnis" and svc["image"] == "rowboat-gedaechtnis:local"
    assert svc["network_mode"] == "host" and "ports" not in svc
    assert svc["restart"] == "unless-stopped"
    assert svc["user"] == "1000:1000"
    assert svc["mem_limit"] == "1536m" and svc["cpus"] == "2.0" and svc["pids_limit"] == 256
    assert svc["cap_drop"] == ["ALL"] and svc["security_opt"] == ["no-new-privileges:true"]
    assert svc["depends_on"] == {"rowboat-gedaechtnis-shim": {"condition": "service_healthy"}}
    # Nur auf dem eigenen Rechner: Hindsight hat keine Anmeldung.
    assert env["HINDSIGHT_API_HOST"] == "127.0.0.1" and env["HINDSIGHT_API_PORT"] == "8190"
    assert env["HINDSIGHT_API_DATABASE_URL"] == "pg0://vibemind:8191?data_dir=/daten/pgdata"
    # Sprachmodell nur ueber den eigenen Abo-Zugang, nur Haiku, hoechstens zwei Aufrufe zugleich.
    assert env["HINDSIGHT_API_LLM_PROVIDER"] == "openai"
    assert env["HINDSIGHT_API_LLM_BASE_URL"] == "http://127.0.0.1:8192/v1"
    assert env["HINDSIGHT_API_LLM_MODEL"] == "claude-code-haiku"
    assert env["HINDSIGHT_API_LLM_MAX_CONCURRENT"] == "2"
    # Fester Arbeiter-Name: sonst nimmt Hindsight den Rechnernamen und laesst nach einem Namenswechsel Aufgaben liegen.
    assert env["HINDSIGHT_API_WORKER_ID"] == "rowboat-gedaechtnis"
    assert env["HINDSIGHT_API_EMBEDDINGS_PROVIDER"] == "onnx" and env["HINDSIGHT_API_RERANKER_PROVIDER"] == "onnx"
    assert env["HINDSIGHT_API_EMBEDDINGS_ONNX_DIMENSIONS"] == "384"
    for name in ("HINDSIGHT_API_EMBEDDINGS_ONNX_MODEL_PATH", "HINDSIGHT_API_EMBEDDINGS_ONNX_TOKENIZER_NAME_OR_PATH",
                 "HINDSIGHT_API_RERANKER_ONNX_MODEL_PATH", "HINDSIGHT_API_RERANKER_ONNX_TOKENIZER_NAME_OR_PATH"):
        assert env[name].startswith("/modelle/"), name
    # Nichts geht nach aussen: keine Telemetrie, kein Nachladen von Modellen, jeder Weg ins Netz endet am toten Port 9.
    assert env["HF_HUB_OFFLINE"] == "1" and env["TRANSFORMERS_OFFLINE"] == "1"
    assert env["OTEL_SDK_DISABLED"] == "true" and env["LITELLM_TELEMETRY"] == "False"
    assert env["HTTPS_PROXY"] == env["HTTP_PROXY"] == "http://127.0.0.1:9"
    assert env["NO_PROXY"] == "127.0.0.1,localhost"
    # Der Dienst sieht den Wissensordner nie: Notizen bekommt er nur einzeln von rowboat-wissen, nach der Pruefung.
    assert svc["volumes"] == [
        {"type": "bind", "source": "./gedaechtnis-daten", "target": "/daten", "bind": OHNE_ORDNER},
        {"type": "bind", "source": "./wissen-modelle", "target": "/modelle", "read_only": True, "bind": OHNE_ORDNER},
    ]
    assert "rowboat-data" not in json.dumps(svc)
    assert "env_file" not in svc                          # kein Token, kein Schluessel in diesem Container
    assert not [k for k in env if GEHEIM.search(k.replace("TOKENIZER", "")) and k != "HINDSIGHT_API_LLM_API_KEY"]
    assert env["HINDSIGHT_API_LLM_API_KEY"] == "lokal-kein-schluessel"      # Platzhalter, der Zugang prueft ihn nicht
    assert "http://127.0.0.1:8190/health" in " ".join(svc["healthcheck"]["test"])


def test_gedaechtnis_dockerfile():
    text = (GEDAECHTNIS / "Dockerfile").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "FROM python:3.12-slim"          # wie die Probe am PC
    assert "pip install --no-cache-dir -r requirements.txt -c constraints.txt" in text
    assert "USER 1000:1000" in text
    # Probe am Mini-PC 26.12.2026: initdb der eingebauten Datenbank bricht ab, wenn es zur Nummer 1000 keinen
    # Benutzer-Eintrag gibt ("could not look up effective user ID 1000"). Der Eintrag muss VOR dem Wechsel stehen.
    anlegen = re.search(r"^RUN .*useradd .*--uid 1000\b.*$", text, re.M)
    assert anlegen and "--gid 1000" in anlegen.group(0) and "groupadd --gid 1000" in anlegen.group(0)
    assert text.index(anlegen.group(0)) < text.index("USER 1000:1000")
    # Ebenfalls 26.12.2026: das Hilfsprogramm der eingebauten Datenbank (pg0 0.18.1) erkennt seinen Server unter Linux
    # ueber "ps -p <pid> -o comm=". Ohne ps im Abbild gilt der laufende Server als gestoppt und Hindsight startet nicht.
    assert re.search(r"^RUN apt-get update && apt-get install -y --no-install-recommends procps && rm -rf /var/lib/apt/lists/\*$",
                     text, re.M)
    assert 'ENTRYPOINT ["/usr/local/bin/gedaechtnis-start"]' in text and 'CMD ["hindsight-api"]' in text
    zeilen = (GEDAECHTNIS / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert [z for z in zeilen if z.strip() and not z.startswith("#")] == [
        "hindsight-api-slim==1.4.1", "pg0-embedded==0.18.1", "onnxruntime==1.32.0", "transformers==5.27.1",
        "tokenizers==0.23.3"]
    staende = [z for z in (GEDAECHTNIS / "constraints.txt").read_text(encoding="utf-8").splitlines()
               if z.strip() and not z.startswith("#")]
    assert len(staende) > 150 and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.+!\-]+", z) for z in staende)
    assert {"hindsight-api-slim==1.4.1", "pg0-embedded==0.18.1", "litellm==1.115.1"} <= set(staende)
    assert not [z for z in staende if re.match(r"(pywin32|winloop|torch|sentence-transformers)==", z, re.I)]
    for datei in ("Dockerfile", "requirements.txt"):                # kein Modell und kein torch im Image
        assert not re.search(r"torch|sentence-transformers|\.onnx|\.gguf|llama|COPY\s+modell",
                             (GEDAECHTNIS / datei).read_text(encoding="utf-8"), re.I), datei


def test_gedaechtnis_start_prueft_ordner_und_modelle():
    roh = (GEDAECHTNIS / "start.sh").read_bytes()
    assert b"\r\n" not in roh
    start = roh.decode("utf-8")
    assert "exit 78" in start and 'exec "$@"' in start
    assert "HINDSIGHT_API_EMBEDDINGS_ONNX_MODEL_PATH" in start and "HINDSIGHT_API_RERANKER_ONNX_MODEL_PATH" in start
    assert 'PG0_HOME="$daten/pg0"' in start and 'HOME="$daten/home"' in start


def test_zusatzdatei_stellt_nur_rowboat_wissen_um():
    zusatz = yaml.safe_load((HEADLESS / "compose.gedaechtnis.yml").read_text(encoding="utf-8"))
    assert list(zusatz["services"]) == ["rowboat-wissen"]
    svc = zusatz["services"]["rowboat-wissen"]
    env = umgebung(svc)
    assert svc["mem_limit"] == "1536m"                    # gemessen 0,85 bis 1,26 GB mit beiden Modellen
    assert env["EINBETTER_ART"] == "onnx" and env["EMBED_DIM"] == "384"
    # Eigener Name und eigene Index-Datei: der alte Index bleibt liegen, zurueck geht ohne Neuaufbau.
    assert env["EMBED_MODELL"] != umgebung(dienst("rowboat-wissen"))["EMBED_MODELL"]
    assert env["WISSEN_INDEX"] == "/index/wissen-e5.sqlite" != umgebung(dienst("rowboat-wissen"))["WISSEN_INDEX"]
    assert env["ERINNERN_ORDNER"] == "Doku/"              # nur dieser Ordner; Kundennotizen nie
    assert env["HINDSIGHT_URL"] == "http://127.0.0.1:8190"
    assert env["SPERRLISTE_DATEI"] == "/geheim/sperrliste.txt"
    # Langsam fuellen: vier Notizen je Stunde, eine nach der anderen.
    # Abstand ist von aussen stellbar: 0 in der Datei .env haelt die Aufnahme an, ohne die Zusatzdatei zu aendern.
    assert (env["AUFNAHME_ABSTAND_S"], env["AUFNAHME_HOECHSTENS"], env["AUFNAHME_PARALLEL"]) == (
        "${ROWBOAT_AUFNAHME_ABSTAND_S:-3600}", "4", "1")
    assert "ERINNERN_PORT" not in env                     # zweiter Anschluss: gebaut, nicht verdrahtet
    for name in ("ONNX_EMBED_MODELL", "ONNX_EMBED_TOKENIZER", "SORTIER_MODELL", "SORTIER_TOKENIZER"):
        assert env[name].startswith("/modelle/"), name
    assert svc["volumes"] == [
        {"type": "bind", "source": "./wissen-modelle", "target": "/modelle", "read_only": True, "bind": OHNE_ORDNER},
        {"type": "bind", "source": "./wissen-geheim", "target": "/geheim", "read_only": True, "bind": OHNE_ORDNER},
    ]
    # Dieselben Modell-Dateien wie Hindsight (ein Ordner, zwei Leser).
    hs = umgebung(dienst("rowboat-gedaechtnis"))
    assert env["ONNX_EMBED_MODELL"] == hs["HINDSIGHT_API_EMBEDDINGS_ONNX_MODEL_PATH"]
    assert env["SORTIER_MODELL"] == hs["HINDSIGHT_API_RERANKER_ONNX_MODEL_PATH"]


def test_laufender_wissensdienst_bleibt_ohne_zusatzdatei_wie_er_ist():
    env = umgebung(dienst("rowboat-wissen"))
    for name in ("EINBETTER_ART", "ERINNERN_ORDNER", "HINDSIGHT_URL", "SPERRLISTE_DATEI", "ERINNERN_PORT"):
        assert name not in env, name
    assert dienst("rowboat-wissen")["mem_limit"] == "512m"


def test_bauen_kopiert_gedaechtnis_kontext():
    skript = (HEADLESS / "bauen.ps1").read_text(encoding="utf-8")
    assert "[switch]$NurGedaechtnis" in skript
    for datei in ("constraints.txt", "compose.gedaechtnis.yml"):
        assert datei in skript, datei
    for ordner in ("gedaechtnis-daten", "wissen-modelle", "wissen-geheim"):
        assert f"mkdir -p -m 0700 $basis/{ordner}" in skript, ordner
    assert "rowboat-gedaechtnis:" in skript               # bricht ab, wenn der Budget-Eintrag fehlt


def test_dockerignore_haelt_gedaechtnis_aus_dem_server_build():
    zeilen = (HEADLESS / ".dockerignore").read_text(encoding="utf-8").split()
    for eintrag in ("gedaechtnis/", "gedaechtnis-daten/", "wissen-modelle/", "wissen-geheim/"):
        assert eintrag in zeilen, eintrag


def test_budget_eintrag_rowboat_gedaechtnis():
    pfad = _budget_yaml()
    if pfad is None:
        pytest.skip("aeusseres Repo mit config/agent_budget.yaml nicht vorhanden (CI ohne Vibemind_V1)")
    eintrag = yaml.safe_load(pfad.read_text(encoding="utf-8"))["agenten"]["rowboat-gedaechtnis"]
    assert eintrag == {"bereich": "wissen", "klasse": "auftrag", "modell": "haiku",
                       "tagesgrenze": 200, "wrapper": "shim"}   # Betreiber 26.12.2026: eigener Deckel, 200 am Tag
