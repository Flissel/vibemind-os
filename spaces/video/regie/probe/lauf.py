"""Probe-Programm der Regie-Probe (Stufe 0): fragt einmal und vergleicht drei unabhaengige Belege.

Belege je Fall: die Zufallskennung steht in der Antwort, das Probe-Werkzeug hat eine Zeile in sein Protokoll
geschrieben, und das Budget hat mindestens einen Aufruf des Agenten gebucht. Gruen nur, wenn alle drei stimmen.

Faelle:
- ``hermes``: ``hermes chat -q`` in einem Wegwerf-Heimordner; das Werkzeug kommt ueber den Abo-Zugang mit
  Werkzeugaufrufen (``--zugang``).
- ``cli``: ein ``POST /v1/chat/completions`` ohne ``tools`` an den zweiten Zugang (``--zugang-cli``), der das
  Werkzeug ueber die MCP-Datei (``--mcp-datei``) in der Schleife der Claude-CLI laufen laesst.
- ``bild``: Hermes mit einem einfarbigen Bild; nur ein Hinweis, ob Bilder beim Modell ankommen.

Vor ``hermes`` und ``bild`` prueft ``hermes mcp test probe`` ohne Modell, ob Hermes den Probe-Server laden kann
(fehlt das Paket ``mcp``, sieht das Modell nie ein Werkzeug). Ist das nicht so, laufen beide Faelle nicht.
``--paket-ordner`` stellt nur den Hermes-Prozessen einen Ordner vor ``PYTHONPATH``.

Aufruf (aus dem Repo-Wurzelordner):
    python -m spaces.video.regie.probe.lauf --bericht <pfad.json> --budget-skript <claude_budget.py> [--nur hermes]

Der Bericht enthaelt keine Schluessel; jede Modellausgabe wird geschwaerzt und auf 400 Zeichen gekuerzt.
"""

from __future__ import annotations

import argparse
import http.client
import importlib.util
import json
import logging
import os
import re
import secrets
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, cast
from urllib.parse import urlsplit

from .hermes_heim import ERLAUBTER_HOST, MAX_RUNDEN, MODELL, SERVER_NAME, heim_bauen
from .werkzeug_server import KENNUNG_VAR, PROTOKOLL_VAR, WERKZEUG

LOG = logging.getLogger(__name__)

SERVER = Path(__file__).resolve().parent / "werkzeug_server.py"
FRAGE = 'Rufe das Werkzeug probe_echo mit dem Text "hallo" auf. Nenne mir danach nur die Kennung aus dem Ergebnis.'
FARBFRAGE = "Welche Farbe hat das Bild? Antworte mit genau einem Wort aus: rot, gruen, blau, gelb, schwarz, weiss."
FARBEN: dict[str, tuple[int, int, int]] = {
    "rot": (220, 30, 30), "gruen": (30, 160, 60), "blau": (30, 60, 220),
    "gelb": (240, 210, 30), "schwarz": (0, 0, 0), "weiss": (255, 255, 255),
}
FAELLE = ("hermes", "cli", "bild")
AUSGABE_MAX = 400
VORAB_ZEITLIMIT_S = 5.0
# Ablehnungen, nach denen weitere Faelle nur dieselbe Antwort bekaemen (Budget-Waechter, Anmeldung der CLI).
ABBRUCH_MUSTER = ("budget: abgelehnt", "not logged in", "please run /login", "invalid api key",
                  "authentication_error")
_SCHLUESSEL_MUSTER = re.compile(
    r"sk-[A-Za-z0-9_\-]{8,}"
    r"|bearer\s+\S+"
    r"|(?:api[_-]?key|secret|passwor[dt])\s*[=:]\s*\S+",  # ohne "token": die Kennung bleibt lesbar
    re.IGNORECASE,
)

Starten = Callable[..., Any]
Senden = Callable[[str, dict[str, Any], float], tuple[int, str]]
Abrufen = Callable[[str, float], int]


# -- Vorabpruefung -----------------------------------------------------------------------------------------------


# Ohne Proxy: der Zugang ist lokal, und ein gesetztes HTTP_PROXY darf die Anfrage nicht umleiten.
_OEFFNER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_abrufen(url: str, zeitlimit_s: float) -> int:
    with _OEFFNER.open(url, timeout=zeitlimit_s) as antwort:  # Host ist vorher geprueft
        return int(antwort.status)


def _zugang_hindernisse(zugang_url: str, abrufen: Abrufen | None = None) -> list[str]:
    host = urlsplit(zugang_url).hostname
    if host != ERLAUBTER_HOST:
        return [f"zugang {zugang_url}: Host muss {ERLAUBTER_HOST} sein, nicht {host!r}"]
    url = zugang_url.rstrip("/") + "/models"
    try:
        status = (abrufen or _http_abrufen)(url, VORAB_ZEITLIMIT_S)
    except (OSError, ValueError) as exc:  # URLError, HTTPError und Zeitablauf sind OSError
        return [f"zugang {zugang_url}: GET /models antwortet nicht ({type(exc).__name__})"]
    if status != 200:
        return [f"zugang {zugang_url}: GET /models antwortet mit {status}"]
    return []


def vorab(zugang_url: str, hermes: str | None, *, abrufen: Abrufen | None = None) -> list[str]:
    """Hindernisse vor dem Start; leer heisst startklar. Ein fremder Host wird gar nicht erst angefragt."""
    hindernisse = _zugang_hindernisse(zugang_url, abrufen)
    if not hermes:
        hindernisse.append("hermes: Programm nicht gefunden")
    return hindernisse


# -- Hermes-Faelle -----------------------------------------------------------------------------------------------


def _baum_beenden(pid: int) -> None:
    """Beendet den Kindprozess samt Unterprozessen, nur ueber die PID (nie per Namens- oder Befehlsmuster)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30)
        else:
            os.killpg(pid, signal.SIGKILL)  # eigene Sitzung (start_new_session): Gruppe = Kindbaum
    except (OSError, subprocess.SubprocessError) as exc:
        LOG.warning("Prozessbaum liess sich nicht beenden (%s)", type(exc).__name__)


def _hermes_lauf(heim: Path, argumente: list[str], zeitlimit_s: float, starten: Starten,
                 paket_ordner: Path | None = None) -> dict[str, Any]:
    """Startet Hermes mit ``HERMES_HOME=heim`` und Arbeitsordner ``heim`` (nie in einem Git-Ordner).

    Ausgabe geht in eine Temp-Datei statt in eine Pipe: Enkelprozesse (MCP-Server) erben sonst die Pipe, und das
    Lesen endet erst, wenn auch sie fertig sind. ``paket_ordner`` kommt nur fuer diesen Prozess vor ``PYTHONPATH``
    (z. B. ein Ordner mit dem Paket ``mcp``, ohne die Hermes-Einrichtung zu aendern).
    """
    env = {**os.environ, "HERMES_HOME": str(heim), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    if paket_ordner is not None:
        bisher = os.environ.get("PYTHONPATH")
        env["PYTHONPATH"] = str(paket_ordner) + (os.pathsep + bisher if bisher else "")
    flags: dict[str, Any]
    if os.name == "nt":
        flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        flags = {"start_new_session": True}
    haengt = False
    with tempfile.TemporaryFile() as log:
        beginn = time.monotonic()
        try:
            prozess = starten(argumente, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                              cwd=str(heim), env=env, **flags)
        except OSError as exc:
            return {"sekunden": 0.0, "ausgabe": f"start fehlgeschlagen ({type(exc).__name__})", "code": None,
                    "haengt": False}
        try:
            code = prozess.wait(timeout=zeitlimit_s)
        except subprocess.TimeoutExpired:
            haengt = True
            _baum_beenden(prozess.pid)
            try:
                code = prozess.wait(timeout=30)
            except subprocess.TimeoutExpired:
                code = None
        except BaseException:
            _baum_beenden(prozess.pid)  # jeder andere Abbruch (z. B. Strg+C) raeumt ebenfalls auf
            raise
        sekunden = round(time.monotonic() - beginn, 2)
        log.seek(0)
        ausgabe = log.read().decode("utf-8", errors="replace")
    return {"sekunden": sekunden, "ausgabe": ausgabe, "code": code, "haengt": haengt}


def _hermes_befehl(hermes: str, frage: str) -> list[str]:
    return [hermes, "chat", "-q", frage, "-Q", "--max-turns", str(MAX_RUNDEN)]


def mcp_bereit(heim: Path, *, hermes: str, paket_ordner: Path | None = None, zeitlimit_s: float = 60,
               starten: Starten = subprocess.Popen, server: str = SERVER_NAME,
               werkzeug: str = WERKZEUG) -> dict[str, Any]:
    """``hermes mcp test <server>`` ohne Modell: kann Hermes den Server laden und sieht es ``werkzeug``? Vorgabe sind
    der Probe-Server und ``probe_echo``.

    Rueckgabe ``{"ok", "grund", "dauer_s", "ausgabe"}``; ``ok`` nur bei Code 0 und ``werkzeug`` in der Ausgabe.
    """
    test = _hermes_lauf(heim, [hermes, "mcp", "test", server], zeitlimit_s, starten, paket_ordner)
    ausgabe = str(test["ausgabe"])
    ok = test["code"] == 0 and not test["haengt"] and werkzeug in ausgabe
    if ok:
        grund = ""
    elif "not installed" in ausgabe.lower():
        grund = "mcp-paket fehlt"
    elif test["haengt"]:
        grund = "zeit"
    else:
        grund = "unbekannt"
    return {"ok": ok, "grund": grund, "dauer_s": float(test["sekunden"]), "ausgabe": _kuerzen(ausgabe)}


def fall_hermes(heim: Path, frage: str, *, zeitlimit_s: float = 300, starten: Starten = subprocess.Popen,
                hermes: str = "hermes", paket_ordner: Path | None = None) -> dict[str, Any]:
    """``hermes chat -q <frage> -Q --max-turns 4``; Rueckgabe ``{"sekunden", "ausgabe", "code", "haengt"}``."""
    return _hermes_lauf(heim, _hermes_befehl(hermes, frage), zeitlimit_s, starten, paket_ordner)


def fall_bild(heim: Path, bild: Path, *, zeitlimit_s: float = 300, starten: Starten = subprocess.Popen,
              hermes: str = "hermes", paket_ordner: Path | None = None) -> dict[str, Any]:
    """Wie ``fall_hermes``, mit ``--image <bild>`` und der Farbfrage."""
    argumente = [*_hermes_befehl(hermes, FARBFRAGE), "--image", str(bild)]
    return _hermes_lauf(heim, argumente, zeitlimit_s, starten, paket_ordner)


def farbbild(ziel: Path, farbe: str) -> Path:
    """Schreibt ein einfarbiges PNG (64x64, RGB, 8 Bit) und gibt ``ziel`` zurueck."""
    breite = hoehe = 64
    zeile = b"\x00" + bytes(FARBEN[farbe]) * breite  # Filter 0 vor jeder Zeile

    def block(art: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten))

    png = (b"\x89PNG\r\n\x1a\n"
           + block(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, 8, 2, 0, 0, 0))
           + block(b"IDAT", zlib.compress(zeile * hoehe))
           + block(b"IEND", b""))
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(png)
    return ziel


def _farbe_genannt(ausgabe: str, farbe: str) -> bool:
    """Wahr, wenn die Ausgabe genau diese eine Farbe nennt (Umlaute und ss werden angeglichen)."""
    text = ausgabe.lower().replace("ß", "ss").replace("ü", "ue")
    genannt = {wort for wort in re.findall(r"[a-z]+", text) if wort in FARBEN}
    return genannt == {farbe}


# -- CLI-Fall ----------------------------------------------------------------------------------------------------


def _http_senden(url: str, nutzlast: dict[str, Any], zeitlimit_s: float) -> tuple[int, str]:
    anfrage = urllib.request.Request(url, data=json.dumps(nutzlast).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with _OEFFNER.open(anfrage, timeout=zeitlimit_s) as antwort:  # Host ist vorher geprueft
            return int(antwort.status), antwort.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _antwort_text(status: int, rumpf: str) -> str:
    try:
        daten = json.loads(rumpf)
        if status == 200:
            return str(daten["choices"][0]["message"]["content"])
        return str(daten["error"]["message"])
    except (ValueError, KeyError, IndexError, TypeError):
        return rumpf


def fall_cli(zugang_url: str, frage: str, *, senden: Senden | None = None,
             zeitlimit_s: float = 300) -> dict[str, Any]:
    """Ein ``POST /chat/completions`` ohne ``tools``; Rueckgabe ``{"sekunden", "ausgabe", "status"}``."""
    host = urlsplit(zugang_url).hostname
    if host != ERLAUBTER_HOST:
        raise ValueError(f"zugang_url muss auf {ERLAUBTER_HOST} zeigen, nicht auf {host!r}")
    nutzlast = {"model": MODELL, "messages": [{"role": "user", "content": frage}], "stream": False}
    beginn = time.monotonic()
    try:
        status, rumpf = (senden or _http_senden)(zugang_url.rstrip("/") + "/chat/completions", nutzlast, zeitlimit_s)
        ausgabe = _antwort_text(status, rumpf)
    except (OSError, http.client.HTTPException) as exc:  # keine Verbindung, Zeitablauf, abgebrochene Antwort
        status, ausgabe = 0, f"verbindung: {type(exc).__name__}"
    return {"sekunden": round(time.monotonic() - beginn, 2), "ausgabe": ausgabe, "status": status}


# -- Belege ------------------------------------------------------------------------------------------------------


def protokoll_lesen(pfad: Path) -> list[dict[str, Any]]:
    """Zeilen des Werkzeug-Protokolls; fehlende Datei = leer, defekte Zeilen werden uebersprungen."""
    if not pfad.exists():
        return []
    zeilen: list[dict[str, Any]] = []
    for roh in pfad.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            eintrag = json.loads(roh)
        except ValueError:
            continue
        if isinstance(eintrag, dict):
            zeilen.append(eintrag)
    return zeilen


def buchungen(agent: str, stand: dict[str, Any]) -> int:
    """Heutige Aufrufe des Agenten laut ``claude_budget.tagesstand()``; fehlt der Agent: 0."""
    for eintrag in stand.get("agenten", []):
        if eintrag.get("agent") == agent:
            return int(eintrag.get("heute", 0))
    return 0


def auswerten(*, kennung: str, ausgabe: str, protokoll: list[dict[str, Any]], vorher: int,
              nachher: int) -> dict[str, Any]:
    werkzeug_gelaufen = any(zeile.get("werkzeug") == WERKZEUG for zeile in protokoll)
    kennung_in_antwort = bool(kennung) and kennung in ausgabe
    gebucht = nachher - vorher
    return {
        "werkzeug_gelaufen": werkzeug_gelaufen,
        "kennung_in_antwort": kennung_in_antwort,
        "gebucht": gebucht,
        "gruen": werkzeug_gelaufen and kennung_in_antwort and gebucht >= 1,
    }


# -- Bericht und Ablauf ------------------------------------------------------------------------------------------


def _kuerzen(text: str, laenge: int = AUSGABE_MAX) -> str:
    """Schwaerzt schluesselartige Stellen und kuerzt auf ``laenge`` Zeichen."""
    return _SCHLUESSEL_MUSTER.sub("[geschwaerzt]", text)[:laenge]


def _abbruch_grund(ausgabe: str) -> str | None:
    klein = ausgabe.lower()
    for muster in ABBRUCH_MUSTER:
        if muster in klein:
            return muster
    return None


def _budget_laden(pfad: Path) -> Callable[[], dict[str, Any]]:
    """Laedt ``tagesstand`` aus dem Budget-Skript (Pfad als Argument, nie fest im Code)."""
    name = "_video_regie_probe_budget"
    spec = importlib.util.spec_from_file_location(name, pfad)
    if spec is None or spec.loader is None:
        raise ValueError(f"budget-skript nicht ladbar: {pfad}")
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul  # dataclasses im Skript suchen ihr Modul hier
    spec.loader.exec_module(modul)
    tagesstand = getattr(modul, "tagesstand", None)
    if not callable(tagesstand):
        raise ValueError("budget-skript hat keine aufrufbare Funktion tagesstand")
    return cast(Callable[[], dict[str, Any]], tagesstand)


def _mcp_datei_schreiben(ziel: Path, *, python: str, kennung: str, protokoll: Path) -> None:
    """Die Datei, die der CLI-Zugang bei jeder Anfrage liest; ``allowedTools`` reicht er als ``--allowedTools``
    an die CLI weiter, sonst lehnt die CLI den Werkzeugaufruf ab."""
    inhalt = {
        "mcpServers": {SERVER_NAME: {
            "command": python, "args": [str(SERVER)], "env": {KENNUNG_VAR: kennung, PROTOKOLL_VAR: str(protokoll)},
        }},
        "allowedTools": [f"mcp__{SERVER_NAME}__{WERKZEUG}"],
    }
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2), encoding="utf-8")


def _bericht_schreiben(pfad: Path, bericht: dict[str, Any]) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(bericht, ensure_ascii=False, indent=2), encoding="utf-8")


def _standard_mcp_datei() -> Path | None:
    basis = os.environ.get("LOCALAPPDATA")
    return Path(basis) / "VibeMind" / "video-regie" / "probe" / "mcp.json" if basis else None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Regie-Probe Stufe 0: Hermes, Werkzeug und Budget.")
    parser.add_argument("--zugang", default="http://127.0.0.1:8156/v1", help="Zugang mit Werkzeugaufrufen (Hermes)")
    parser.add_argument("--zugang-cli", default="http://127.0.0.1:8157/v1", help="Zugang mit Werkzeug in der CLI")
    parser.add_argument("--agent", default="video-regie-probe", help="Agentenname im Budget")
    parser.add_argument("--bericht", required=True, type=Path, help="Zielpfad des JSON-Berichts")
    parser.add_argument("--budget-skript", required=True, type=Path, help="Pfad zu claude_budget.py")
    parser.add_argument("--nur", choices=FAELLE, help="nur diesen Fall fahren")
    parser.add_argument("--hermes", help="Hermes-Programm (Standard: hermes aus dem PATH)")
    parser.add_argument("--python", help="Python fuer den Werkzeug-Server (Standard: dieses Python)")
    parser.add_argument("--mcp-datei", type=Path, default=_standard_mcp_datei(),
                        help="MCP-Datei, die der CLI-Zugang liest (Standard: %%LOCALAPPDATA%%\\VibeMind\\...)")
    parser.add_argument("--paket-ordner", type=Path,
                        help="Ordner, der nur fuer die Hermes-Prozesse vor PYTHONPATH kommt (z. B. mit dem Paket mcp)")
    return parser


def main(argv: list[str] | None = None, *, starten: Starten = subprocess.Popen, senden: Senden | None = None,
         abrufen: Abrufen | None = None) -> int:
    """Faehrt die Faelle und schreibt den Bericht. 0, wenn Fall ``hermes`` gruen ist, sonst 1.

    Der Bericht entsteht auch, wenn mitten im Lauf etwas wirft: dann mit allem bis dahin und ``abbruch``.
    """
    args = _parser().parse_args(argv)
    faelle = [args.nur] if args.nur else list(FAELLE)
    hermes = shutil.which(args.hermes or "hermes")
    bericht: dict[str, Any] = {
        "zeit": datetime.now(timezone.utc).isoformat(), "agent": args.agent, "modell": MODELL,
        "zugang": args.zugang, "zugang_cli": args.zugang_cli, "faelle_geplant": faelle,
        "vorab": [], "kennung": None, "arbeitsordner": None, "faelle": {}, "abgebrochen": None, "abbruch": None,
    }
    hindernisse: list[str] = []
    tagesstand: Callable[[], dict[str, Any]] | None = None
    if not args.budget_skript.is_file():
        hindernisse.append(f"budget-skript: Datei fehlt ({args.budget_skript})")
    else:
        try:
            tagesstand = _budget_laden(args.budget_skript)
        except Exception as exc:  # noqa: BLE001 - jedes Ladeproblem ist ein Hindernis, kein Absturz
            hindernisse.append(_kuerzen(f"budget-skript: nicht ladbar oder ohne tagesstand ({exc})", 200))
    if {"hermes", "bild"} & set(faelle):
        hindernisse += vorab(args.zugang, hermes, abrufen=abrufen)
    if "cli" in faelle:
        hindernisse += _zugang_hindernisse(args.zugang_cli, abrufen)
        if args.mcp_datei is None:
            hindernisse.append("mcp-datei: weder --mcp-datei noch LOCALAPPDATA gesetzt")
    bericht["vorab"] = hindernisse
    if hindernisse or tagesstand is None:
        _bericht_schreiben(args.bericht, bericht)
        return 1

    try:
        _faelle_fahren(args, bericht, faelle=faelle, hermes=hermes or "hermes", tagesstand=tagesstand,
                       starten=starten, senden=senden)
    except Exception as exc:  # noqa: BLE001 - der Bericht muss jeden Abbruch ueberleben
        bericht["abbruch"] = _kuerzen(f"{type(exc).__name__}: {exc}", 200)
    _bericht_schreiben(args.bericht, bericht)
    if bericht["abbruch"] is not None:
        return 1
    return 0 if bericht["faelle"].get("hermes", {}).get("gruen") is True else 1


def _faelle_fahren(args: argparse.Namespace, bericht: dict[str, Any], *, faelle: list[str], hermes: str,
                   tagesstand: Callable[[], dict[str, Any]], starten: Starten, senden: Senden | None) -> None:
    """Faehrt die Faelle und traegt alles sofort in ``bericht`` ein (damit ein Abbruch nichts verliert)."""
    python = args.python or sys.executable
    arbeit = Path(tempfile.mkdtemp(prefix="video-regie-probe-"))
    kennung = secrets.token_hex(16)
    protokoll = arbeit / "protokoll.jsonl"
    bericht.update(kennung=kennung, arbeitsordner=str(arbeit))
    heim = arbeit / "heim"
    uebersprungen: str | None = None
    if {"hermes", "bild"} & set(faelle):
        heim_bauen(heim, zugang_url=args.zugang, python=python, server=SERVER, kennung=kennung, protokoll=protokoll)
        bereit = mcp_bereit(heim, hermes=hermes, paket_ordner=args.paket_ordner, starten=starten)
        bericht["mcp_bereit"] = bereit
        if not bereit["ok"]:
            uebersprungen = f"mcp nicht bereit: {bereit['grund']}"  # kein bezahlter Lauf, der nicht gehen kann

    for fall in faelle:
        if fall != "cli" and uebersprungen is not None:
            bericht["faelle"][fall] = {"uebersprungen": uebersprungen}
            continue
        vorher = buchungen(args.agent, tagesstand())
        zeilen_vorher = len(protokoll_lesen(protokoll))
        farbe = ""
        if fall == "hermes":
            ergebnis = fall_hermes(heim, FRAGE, starten=starten, hermes=hermes, paket_ordner=args.paket_ordner)
        elif fall == "cli":
            _mcp_datei_schreiben(args.mcp_datei, python=python, kennung=kennung, protokoll=protokoll)
            ergebnis = fall_cli(args.zugang_cli, FRAGE, senden=senden)
        else:
            farbe = secrets.choice(list(FARBEN))
            bild = farbbild(arbeit / "bild.png", farbe)
            ergebnis = fall_bild(heim, bild, starten=starten, hermes=hermes, paket_ordner=args.paket_ordner)
        nachher = buchungen(args.agent, tagesstand())
        ausgabe = str(ergebnis["ausgabe"])
        eintrag = {**ergebnis, "ausgabe": _kuerzen(ausgabe)}
        if fall == "bild":
            eintrag.update(farbe_erwartet=farbe, farbe_genannt=_farbe_genannt(ausgabe, farbe),
                           gebucht=nachher - vorher)
        else:
            neue_zeilen = protokoll_lesen(protokoll)[zeilen_vorher:]  # nur die Zeilen dieses Falls
            eintrag.update(auswerten(kennung=kennung, ausgabe=ausgabe, protokoll=neue_zeilen, vorher=vorher,
                                     nachher=nachher))
        bericht["faelle"][fall] = eintrag
        grund = _abbruch_grund(ausgabe)
        if grund is not None:
            bericht["abgebrochen"] = f"{fall}: {grund}"
            break


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
