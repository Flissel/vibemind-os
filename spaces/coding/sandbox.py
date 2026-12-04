"""Befehle nur in der Sandbox (P4 b): nie am Rechner, nur im Vorschau-Container des Auftrags.

Der Vibe-Coder (Claude-Code-CLI) bekommt keine Shell. Will er einen Befehl (Tests, npm),
schreibt er ihn in seine Antwort, und der Dienst fuehrt ihn hier aus:

    docker exec -w /workspace/app project-space-vorschau timeout -k 5 <s> sh -lc "<befehl>"

- Nur, wenn der Container laeuft und sein Label ``vibemind.auftrag`` genau diesen Auftrag
  nennt (dann ist genau dessen Ordner ``out`` als ``/workspace/app`` eingehaengt).
- Zeitgrenze im Container (``timeout``), damit nichts weiterlaeuft, wenn der Aufruf endet.
- Keine Umgebungsvariablen vom Rechner (``docker exec`` ohne ``-e``), Ausgabe gekuerzt.
- Der Container hat keinen Docker-Socket und eine Speichergrenze (``vorschau.befehl``).
- Auf der VM (``vorschau.auf_vm``) laeuft ``docker`` dort; vor jedem Befehl wird der Ordner des
  Auftrags in die Sandbox gespiegelt, sonst laeuft der Befehl nicht.
"""

from __future__ import annotations

import subprocess
from typing import Any, Callable, Dict

from spaces.coding import vorschau
from spaces.coding import prozess as prozesse

AUSGABE_MAX = 20_000
ZEIT_S = 120
BEFEHL_MAX = 500


def _kurz(text: str) -> str:
    if len(text) <= AUSGABE_MAX:
        return text
    return f"… ({len(text) - AUSGABE_MAX} Zeichen ausgelassen)\n" + text[-AUSGABE_MAX:]


def bereit(auftrag_id: str, ausfuehren: Callable[..., Any] = prozesse.run) -> Dict[str, Any]:
    """Laeuft die Sandbox, und ist genau dieser Auftrag eingehaengt?"""
    try:
        r = vorschau._docker(["docker", "inspect", "-f",
                              "{{.State.Running}} {{index .Config.Labels \"" + vorschau.LABEL + "\"}}", vorschau.NAME],
                             ausfuehren, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as fehler:
        return {"bereit": False, "grund": f"docker liess sich nicht fragen ({fehler})"}
    if r.returncode != 0:
        return {"bereit": False, "grund": "Die Sandbox läuft nicht."}
    teile = (r.stdout or "").split()
    if not teile or teile[0] != "true":
        return {"bereit": False, "grund": "Die Sandbox läuft nicht."}
    if len(teile) < 2 or teile[1] != auftrag_id:
        return {"bereit": False, "grund": "In der Sandbox ist gerade ein anderer Auftrag eingehängt."}
    return {"bereit": True}


def befehl(auftrag_id: str, text: str, zeit_s: int = ZEIT_S,
           ausfuehren: Callable[..., Any] = prozesse.run) -> Dict[str, Any]:
    """Fuehrt einen Befehl in der Sandbox dieses Auftrags aus. Wirft nie."""
    text = (text or "").strip()
    if not text or len(text) > BEFEHL_MAX or "\n" in text or "\x00" in text:
        return {"befehl": text[:BEFEHL_MAX], "ausgefuehrt": False, "grund": "Der Befehl ist leer, zu lang oder mehrzeilig."}
    lage = bereit(auftrag_id, ausfuehren)
    if not lage["bereit"]:
        return {"befehl": text, "ausgefuehrt": False, "grund": lage["grund"]}
    if vorschau.auf_vm():
        spiegel = vorschau.spiegeln(auftrag_id, ausfuehren=ausfuehren)
        if not spiegel["gespiegelt"]:
            return {"befehl": text, "ausgefuehrt": False, "grund": f"Nicht gespiegelt: {spiegel['grund']}"}
    zeit_s = max(5, min(int(zeit_s), 600))
    argv = ["docker", "exec", "-w", "/workspace/app", vorschau.NAME,
            "timeout", "-k", "5", str(zeit_s), "sh", "-lc", text]
    try:
        r = vorschau._docker(argv, ausfuehren, capture_output=True, text=True, timeout=zeit_s + 30, encoding="utf-8",
                             errors="replace")
    except subprocess.TimeoutExpired:
        return {"befehl": text, "ausgefuehrt": True, "code": 124, "ausgabe": "", "grund": "Zeitgrenze überschritten."}
    except (OSError, subprocess.SubprocessError) as fehler:
        return {"befehl": text, "ausgefuehrt": False, "grund": f"docker liess sich nicht ausfuehren ({fehler})"}
    ausgabe = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
    ergebnis = {"befehl": text, "ausgefuehrt": True, "code": r.returncode, "ausgabe": _kurz(ausgabe)}
    if r.returncode == 124:
        ergebnis["grund"] = "Zeitgrenze überschritten."
    return ergebnis


def app_neu_starten(auftrag_id: str, ausfuehren: Callable[..., Any] = prozesse.run) -> Dict[str, Any]:
    """Nach einer Aenderung an einer App mit Server: Container neu starten (Ordner bleibt eingehaengt)."""
    lage = bereit(auftrag_id, ausfuehren)
    if not lage["bereit"]:
        return {"neu_gestartet": False, "grund": lage["grund"]}
    try:
        r = vorschau._docker(["docker", "restart", "-t", "5", vorschau.NAME], ausfuehren, capture_output=True, text=True,
                             timeout=90)
    except (OSError, subprocess.SubprocessError) as fehler:
        return {"neu_gestartet": False, "grund": f"docker liess sich nicht ausfuehren ({fehler})"}
    return {"neu_gestartet": r.returncode == 0, "grund": None if r.returncode == 0 else (r.stderr or "")[:300]}
