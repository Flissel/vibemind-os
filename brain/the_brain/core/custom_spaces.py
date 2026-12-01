"""Custom Spaces: befoerderte Projekte des Project Space, ueber das Gehirn erreichbar (Stufe 5).

Sie stehen NEBEN dem Verzeichnis der Bereiche (``config/space_agent_registry.yml``), nicht darin.
Stuende ein Custom Space dort, liefe sein Ereignis zu einem OpenFang-Agenten und damit durch ein
Modell (core/plan_executor.py, ``_canonical_space_event_agent``), der Routing-Kopf verwuerfe
seinen gelernten Stand (core/space_routing_head.py), und die Abschrift im Repo truege private
Namen. Deshalb: eine eigene Zusatzdatei, die der Coding-Dienst beim Befoerdern schreibt, und
dieses eine Modul, das sie liest und prueft.

Die Datei ist Ausgabe eines Dienstes, der erzeugten Code befoerdert. Das Gehirn prueft jeden
Eintrag selbst und uebernimmt nur, was hier steht: Kennung, Vorsilbe, Basis, und je Faehigkeit
Name, Methode, Pfad, ob sie schreibt, und ihre Parameter. NIE aus der Datei: Agentennamen,
MCP-Server, Werkzeug-Erlaubnisse, Systemtexte, Schluessel, Beschreibungen.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Collection, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_SPACES = 3
MAX_FAEHIGKEITEN = 30
MAX_PARAMETER = 10
MAX_TEXT = 500
MAX_PFAD = 200
PORTS = range(6201, 6204)          # 6201 bis 6203
LOKAL = "127.0.0.1"
METHODEN = ("GET", "POST", "PUT", "PATCH", "DELETE")
TYPEN = ("string", "integer", "number", "boolean")

_KENNUNG = re.compile(r"[a-z][a-z0-9_]{2,30}")
_PARAMETER_NAME = re.compile(r"[a-z][a-z0-9_]{0,30}")
_PFAD = re.compile(r"/api(?:/[a-z0-9_-]+|/\{[a-z][a-z0-9_]{0,30}\})+")
_PLATZHALTER = re.compile(r"\{([a-z][a-z0-9_]{0,30})\}")


@dataclass(frozen=True)
class Parameter:
    name: str
    typ: str
    pflicht: bool


@dataclass(frozen=True)
class Faehigkeit:
    name: str
    kennung: str
    space_id: str
    writes: bool
    methode: str
    pfad: str
    parameter: Tuple[Parameter, ...]


@dataclass(frozen=True)
class CustomSpace:
    id: str
    kennung: str
    prefix: str
    basis: str
    faehigkeiten: Tuple[Faehigkeit, ...]


# ── Pruefen (rein: kein Dateisystem, kein Netz) ───────────────────────────────────────────

def _basis(roh: Any, host: str, lokal_erlaubt: bool) -> Optional[str]:
    """``http://<host>:<port>`` neu zusammengesetzt, oder ``None``. Der Rohtext wird nie uebernommen."""
    if not isinstance(roh, str) or len(roh) > 300:
        return None
    try:
        teile = urllib.parse.urlsplit(roh)
        port = teile.port
        name = teile.hostname
    except ValueError:
        return None
    if teile.scheme != "http" or teile.username is not None or teile.password is not None:
        return None
    if teile.path not in ("",) or teile.query or teile.fragment:
        return None
    if not isinstance(port, int) or port not in PORTS or not isinstance(name, str) or not name:
        return None
    erlaubt = {host.lower()} if isinstance(host, str) and host else set()
    if lokal_erlaubt:
        erlaubt.add(LOKAL)
    if name.lower() not in erlaubt:
        return None
    return f"http://{name.lower()}:{port}"


def _parameter(roh: Any) -> Optional[Tuple[Parameter, ...]]:
    if roh is None:
        return ()
    if not isinstance(roh, list) or len(roh) > MAX_PARAMETER:
        return None
    out: List[Parameter] = []
    namen = set()
    for p in roh:
        if not isinstance(p, dict):
            return None
        name, typ, pflicht = p.get("name"), p.get("typ"), p.get("pflicht")
        if not isinstance(name, str) or not _PARAMETER_NAME.fullmatch(name) or name in namen:
            return None
        if typ not in TYPEN or not isinstance(pflicht, bool):
            return None
        namen.add(name)
        out.append(Parameter(name, typ, pflicht))
    return tuple(out)


def _faehigkeit(roh: Any, kennung: str, space_id: str, prefix: str) -> Optional[Faehigkeit]:
    if not isinstance(roh, dict):
        return None
    name, writes, methode, pfad = roh.get("name"), roh.get("writes"), roh.get("methode"), roh.get("pfad")
    if not isinstance(name, str) or not name.startswith(prefix) or len(name) > 120:
        return None
    if not _PARAMETER_NAME.fullmatch(name[len(prefix):]):
        return None
    if not isinstance(writes, bool) or methode not in METHODEN:
        return None
    if (methode == "GET") is writes:              # GET genau dann, wenn nicht geschrieben wird
        return None
    if not isinstance(pfad, str) or len(pfad) > MAX_PFAD or not _PFAD.fullmatch(pfad):
        return None
    parameter = _parameter(roh.get("parameter"))
    if parameter is None:
        return None
    je_name = {p.name: p for p in parameter}
    for platz in _PLATZHALTER.findall(pfad):
        p = je_name.get(platz)
        if p is None or not p.pflicht or p.typ not in ("string", "integer"):
            return None
    return Faehigkeit(name, kennung, space_id, writes, methode, pfad, parameter)


def _vergeben(namen: Tuple[str, ...], vergeben: Collection[str], prefix: str) -> bool:
    """Gibt es einen dieser Namen im Gehirn schon, oder kreuzen sich Vorsilben? Die Hauptdatei gewinnt."""
    for v in vergeben:
        if not isinstance(v, str) or not v:
            continue
        if v in namen or v.startswith(prefix):
            return True
        if v.endswith(".") and any(n.startswith(v) for n in namen):
            return True
    return False


def _eintrag(roh: Any, host: str, lokal_erlaubt: bool, vergeben: Collection[str]) -> Optional[CustomSpace]:
    if not isinstance(roh, dict):
        return None
    kennung = roh.get("kennung")
    if not isinstance(kennung, str) or not _KENNUNG.fullmatch(kennung):
        return None
    space_id, prefix = f"custom.{kennung}", f"custom.{kennung}."
    if roh.get("id") != space_id or roh.get("prefix") != prefix:
        return None
    basis = _basis(roh.get("basis"), host, lokal_erlaubt)
    if basis is None:
        return None
    faehigkeiten_roh = roh.get("capabilities")
    if not isinstance(faehigkeiten_roh, list) or not 1 <= len(faehigkeiten_roh) <= MAX_FAEHIGKEITEN:
        return None
    faehigkeiten: List[Faehigkeit] = []
    for f_roh in faehigkeiten_roh:
        f = _faehigkeit(f_roh, kennung, space_id, prefix)
        if f is None or any(f.name == x.name for x in faehigkeiten):
            return None                            # kein halber Space
        faehigkeiten.append(f)
    if _vergeben((space_id, prefix) + tuple(f.name for f in faehigkeiten), vergeben, prefix):
        return None
    return CustomSpace(space_id, kennung, prefix, basis, tuple(faehigkeiten))


def pruefen(roh: Any, *, host: str, lokal_erlaubt: bool,
            vergeben: Collection[str] = ()) -> Tuple[CustomSpace, ...]:
    """Die gueltigen Eintraege unter ``gehirn``, hoechstens ``MAX_SPACES``, in der Reihenfolge der
    Datei. ``host`` ist der einzige erlaubte Host der Basis; ``127.0.0.1`` gilt zusaetzlich nur mit
    ``lokal_erlaubt``. ``vergeben``: Namen, die es im Gehirn schon gibt. Wirft nie."""
    try:
        eintraege = roh.get("gehirn") if isinstance(roh, dict) else None
        if not isinstance(eintraege, list):
            return ()
        out: List[CustomSpace] = []
        for e in eintraege:
            space = _eintrag(e, host, lokal_erlaubt, tuple(vergeben))
            if space is None or any(space.kennung == x.kennung for x in out):
                continue
            out.append(space)
            if len(out) >= MAX_SPACES:
                break
        return tuple(out)
    except Exception as e:  # noqa: BLE001 - eine kaputte Datei darf das Gehirn nie stoeren
        logger.warning("[custom-spaces] Pruefung abgebrochen: %s", type(e).__name__)
        return ()


# ── Laden (einmal je Prozess) und nachschlagen ────────────────────────────────────────────

DATEI_ENV = "CUSTOM_SPACES_DATEI"      # Pfad der Zusatzdatei; ohne die Variable gibt es keine Custom Spaces
HOST_ENV = "CUSTOM_SPACES_HOST"        # der eine Host, unter dem das Gehirn die Custom Spaces erreicht
MAX_DATEI = 256 * 1024
ZIEL_ART = "custom"

_HOST_FORM = re.compile(r"[A-Za-z0-9.-]{1,253}")
_SPERRE = threading.Lock()
_GELADEN: Optional[Tuple[CustomSpace, ...]] = None
_JE_NAME: Dict[str, Faehigkeit] = {}


def _im_container() -> bool:
    """Im Container ist 127.0.0.1 der Container selbst; dort zaehlt nur der Host aus ``HOST_ENV``."""
    return Path("/.dockerenv").exists()


def _vergebene_namen() -> Optional[set]:
    """Was es im Verzeichnis der Bereiche schon gibt: Kennungen, andere Schreibweisen, Vorsilben,
    Ereignisse. ``None``, wenn das Verzeichnis nicht lesbar ist - dann gilt kein Custom Space."""
    try:
        from . import space_contract

        vertrag = space_contract.load_space_contract()
        namen = set(vertrag.spaces) | set(vertrag.event_space_map)
        namen |= set(getattr(space_contract, "CANONICAL_ALIASES", {}) or {})
        for meta in vertrag.spaces.values():
            if not isinstance(meta, dict):
                continue
            for feld in ("aliases", "prefixes"):
                namen |= {x for x in (meta.get(feld) or ()) if isinstance(x, str)}
        return {n for n in namen if isinstance(n, str) and n}
    except Exception as e:  # noqa: BLE001
        logger.warning("[custom-spaces] Verzeichnis der Bereiche nicht lesbar (%s): kein Custom Space gilt",
                       type(e).__name__)
        return None


def _lesen() -> Tuple[CustomSpace, ...]:
    pfad = os.environ.get(DATEI_ENV, "").strip()
    if not pfad:
        return ()
    try:
        datei = Path(pfad)
        if not datei.is_file() or datei.stat().st_size > MAX_DATEI:
            logger.warning("[custom-spaces] Zusatzdatei fehlt oder ist zu gross: kein Custom Space gilt")
            return ()
        roh = json.loads(datei.read_bytes().decode("utf-8"))
    except Exception as e:  # noqa: BLE001 - halb geschrieben, kein JSON, nicht lesbar
        logger.warning("[custom-spaces] Zusatzdatei nicht lesbar (%s): kein Custom Space gilt", type(e).__name__)
        return ()
    host = os.environ.get(HOST_ENV, "").strip()
    if host and not _HOST_FORM.fullmatch(host):
        logger.warning("[custom-spaces] %s hat die falsche Form und gilt nicht", HOST_ENV)
        host = ""
    vergeben = _vergebene_namen()
    if vergeben is None:
        return ()
    spaces = pruefen(roh, host=host, lokal_erlaubt=not _im_container(), vergeben=vergeben)
    eintraege = roh.get("gehirn") if isinstance(roh, dict) else None
    genannt = len(eintraege) if isinstance(eintraege, list) else 0
    if genannt != len(spaces):
        logger.warning("[custom-spaces] %d von %d Eintraegen gelten; die uebrigen verletzen eine Regel",
                       len(spaces), genannt)
    else:
        logger.info("[custom-spaces] %d Custom Spaces geladen", len(spaces))
    return spaces


def laden(*, neu: bool = False) -> Tuple[CustomSpace, ...]:
    """Die gueltigen Custom Spaces, gelesen einmal je Prozess: ein neuer Custom Space ist nach einem
    Neustart des Gehirns sichtbar. ``neu=True`` liest noch einmal (nur fuer Tests). Wirft nie."""
    global _GELADEN, _JE_NAME
    with _SPERRE:
        if _GELADEN is None or neu:
            try:
                spaces = _lesen()
            except Exception as e:  # noqa: BLE001
                logger.warning("[custom-spaces] Laden abgebrochen: %s", type(e).__name__)
                spaces = ()
            _GELADEN = spaces
            _JE_NAME = {f.name: f for s in spaces for f in s.faehigkeiten}
        return _GELADEN


def faehigkeit(name: Any) -> Optional[Faehigkeit]:
    """Die Faehigkeit mit genau diesem Namen, sonst ``None``."""
    if not isinstance(name, str) or not name:
        return None
    laden()
    return _JE_NAME.get(name)


def ziel(name: Any) -> Optional[str]:
    """Das Ausfuehrungsziel ``custom:<kennung>:<name>``. Das Ziel traegt keine Adresse.

    Das ist die EINE Stelle, die einem Namen sein Ziel gibt (ein Space Agent, Stufe 6, knuepft hier an).
    """
    f = faehigkeit(name)
    return f"{ZIEL_ART}:{f.kennung}:{f.name}" if f is not None else None


def aus_ziel(ziel_text: Any) -> Optional[Faehigkeit]:
    """Die Faehigkeit zu einem Ziel, das genau die Form von ``ziel()`` hat; sonst ``None``."""
    if not isinstance(ziel_text, str):
        return None
    teile = ziel_text.split(":")
    if len(teile) != 3 or teile[0] != ZIEL_ART:
        return None
    f = faehigkeit(teile[2])
    return f if f is not None and f.kennung == teile[1] else None


def space_von(name_oder_ziel: Any) -> Optional[str]:
    """``custom.<kennung>`` zu einem Namen oder einem Ziel, sonst ``None``."""
    f = faehigkeit(name_oder_ziel) or aus_ziel(name_oder_ziel)
    return f.space_id if f is not None else None


def basis_von(f: Faehigkeit) -> Optional[str]:
    """Die gepruefte Basis des Space dieser Faehigkeit."""
    for s in laden():
        if s.kennung == f.kennung:
            return s.basis
    return None


def sieht_aus_wie_custom(text: Any) -> bool:
    """Beginnt der Satz mit ``custom.``? Nur wahr, wenn ueberhaupt ein Custom Space geladen ist:
    ohne Zusatzdatei kennt das Gehirn das Wort nicht und behandelt den Satz wie jeden anderen."""
    return bool(laden()) and isinstance(text, str) and text.strip().startswith("custom.")
