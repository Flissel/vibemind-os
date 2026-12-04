"""Custom Spaces: befoerderte Projekte des Project Space, ueber das Gehirn erreichbar (Stufe 5).

Sie stehen NEBEN dem Verzeichnis der Bereiche (``config/space_agent_registry.yml``), nicht darin.
Stuende ein Custom Space dort, liefe sein Ereignis zu einem OpenFang-Agenten und damit durch ein
Modell (core/plan_executor.py, ``_canonical_space_event_agent``), der Routing-Kopf verwuerfe
seinen gelernten Stand (core/space_routing_head.py), und die Abschrift im Repo truege private
Namen. Deshalb: eine eigene Zusatzdatei, die der Coding-Dienst beim Befoerdern schreibt, und
dieses eine Modul, das sie liest und prueft.

Die Datei ist Ausgabe eines Dienstes, der erzeugten Code befoerdert. Das Gehirn prueft jeden
Eintrag selbst und uebernimmt nur, was hier steht: Kennung, Vorsilbe, Basis, und je Faehigkeit
Name, Methode, Pfad, ob sie schreibt, und ihre Parameter.

Stufe 6 nimmt dazu den Agent-Teil (``agent``, ``beispielsaetze``, ``gegenbeispiele``,
``prueffaelle``), aber nur gegen den Vertrag geprueft: der Agentenname gilt nur, wenn er genau der
eigene ist (``space-<kennung>``), Werkzeuge nur, wenn sie eine Faehigkeit desselben Space sind
(Schreiben, Parameter und voller Name stimmen), Beschreibungen nur die, die beim Befoerdern
bestaetigt wurden (gekuerzt, ohne Steuerzeichen). ``agent_id`` aus der Datei gilt nie. NIE aus der
Datei: MCP-Server, Werkzeug-Erlaubnisse, Systemtexte, Schluessel. Ein ungueltiger Agent-Teil
laesst den Space ohne Agent; der Rest des Eintrags gilt.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.parse
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Collection, Dict, List, Mapping, Optional, Tuple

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
MAX_BEISPIELE_JE_WERKZEUG = 20
MAX_BEISPIEL_SATZ = 200
MAX_GEGENBEISPIELE = 200
MAX_PRUEFFAELLE = 300
MAX_BESCHREIBUNG = 300
MAX_TITEL = 80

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
class Werkzeug:
    """Ein Werkzeug des Agenten: ein Wort, der volle OpenFang-Name, die Faehigkeit dahinter."""
    wort: str
    voller_name: str
    faehigkeit: Faehigkeit
    beschreibung: str

    @property
    def schreibt(self) -> bool:
        return self.faehigkeit.writes


@dataclass(frozen=True)
class AgentTeil:
    """Der gepruefte Agent-Teil eines Eintrags. Die ``agent_id`` aus der Datei steht hier nie."""
    agent_name: str
    werkzeuge: Tuple[Werkzeug, ...]
    beispielsaetze: Tuple[Tuple[str, str], ...]     # (Wort, Satz)
    gegenbeispiele: Tuple[str, ...]
    prueffaelle: Tuple[Tuple[str, str], ...]        # (Satz, Wort)


@dataclass(frozen=True)
class CustomSpace:
    id: str
    kennung: str
    prefix: str
    basis: str
    faehigkeiten: Tuple[Faehigkeit, ...]
    titel: str = ""                                  # nur fuer feste Saetze des Gehirns
    agent: Optional[AgentTeil] = None

    def werkzeug(self, wort_oder_voller_name: Any) -> Optional[Werkzeug]:
        """Das Werkzeug zu einem Wort oder dem vollen Namen, sonst ``None``."""
        if not isinstance(wort_oder_voller_name, str) or self.agent is None:
            return None
        for w in self.agent.werkzeuge:
            if wort_oder_voller_name in (w.wort, w.voller_name):
                return w
        return None


def agent_name(kennung: str) -> str:
    """Der Agentenname in OpenFang: ``space-<kennung>`` (der Unterstrich bleibt)."""
    return f"space-{kennung}"


def voller_name(kennung: str, wort: str) -> str:
    """Voller Werkzeugname: ``mcp_custom_<kennung>_<wort>``, klein, ``-`` wird ``_``."""
    return f"mcp_custom_{kennung}_{wort}".lower().replace("-", "_")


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
    plaetze = _PLATZHALTER.findall(pfad)
    if len(plaetze) != len(set(plaetze)):          # derselbe Platzhalter zweimal im Pfad
        return None
    for platz in plaetze:
        p = je_name.get(platz)
        if p is None or not p.pflicht or p.typ not in ("string", "integer"):
            return None
    return Faehigkeit(name, kennung, space_id, writes, methode, pfad, parameter)


# ── Der Agent-Teil (Stufe 6) ──────────────────────────────────────────────────────────────

def _ohne_steuerzeichen(text: str, ersatz: str) -> str:
    """Steuer-, Format-, Ersatz- (Cs) und Zeilen-/Absatztrenner (Zl, Zp) werden durch ``ersatz`` ersetzt."""
    return "".join(ersatz if unicodedata.category(z) in ("Cc", "Cf", "Cs", "Zl", "Zp") else z for z in text)


def _utf8(text: str) -> bool:
    """Laesst sich der Text als UTF-8 senden? Ein halbes Ersatzzeichen aus JSON laesst sich nicht senden."""
    try:
        text.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _titel(agent: Any) -> str:
    """Der Name des Agenten fuer feste Saetze: ohne Steuerzeichen, hoechstens ``MAX_TITEL`` Zeichen."""
    name = agent.get("name") if isinstance(agent, dict) else None
    if not isinstance(name, str):
        return ""
    return " ".join(_ohne_steuerzeichen(name, "").split())[:MAX_TITEL]


def _satz_liste(roh: Any, grenze: int) -> Optional[Tuple[str, ...]]:
    if not isinstance(roh, list) or len(roh) > grenze:
        return None
    if not all(isinstance(t, str) and t.strip() and len(t) <= MAX_BEISPIEL_SATZ and _utf8(t) for t in roh):
        return None
    return tuple(roh)


def _werkzeug(roh: Any, space: CustomSpace) -> Optional[Werkzeug]:
    if not isinstance(roh, dict):
        return None
    wort, voll, schreibt = roh.get("name"), roh.get("voller_name"), roh.get("schreibt")
    beschreibung, parameter = roh.get("beschreibung"), roh.get("parameter")
    if not isinstance(wort, str) or not _PARAMETER_NAME.fullmatch(wort) or not isinstance(beschreibung, str):
        return None
    f = next((x for x in space.faehigkeiten if x.name == space.prefix + wort), None)
    if f is None or schreibt is not f.writes or voll != voller_name(space.kennung, wort):
        return None
    if _parameter(parameter) != f.parameter:
        return None
    return Werkzeug(wort, voll, f, _ohne_steuerzeichen(beschreibung, " ")[:MAX_BESCHREIBUNG])


def agent_teil(roh: Any, space: CustomSpace) -> Optional[AgentTeil]:
    """Der gepruefte Agent-Teil eines Eintrags, oder ``None``. Alles wird gegen den Vertrag des
    ``space`` gehalten; die ``agent_id`` der Datei wird nie uebernommen. Wirft nie."""
    try:
        if not isinstance(roh, dict) or not isinstance(roh.get("agent"), dict):
            return None
        agent = roh["agent"]
        if agent.get("agent_name") != agent_name(space.kennung) or not isinstance(agent.get("name"), str):
            return None
        werkzeuge_roh = agent.get("werkzeuge")
        if not isinstance(werkzeuge_roh, list) or not 1 <= len(werkzeuge_roh) <= MAX_FAEHIGKEITEN:
            return None
        werkzeuge: List[Werkzeug] = []
        for w_roh in werkzeuge_roh:
            w = _werkzeug(w_roh, space)
            if w is None or any(w.wort == x.wort for x in werkzeuge):
                return None
            werkzeuge.append(w)
        woerter = {w.wort for w in werkzeuge}

        beispiele_roh = roh.get("beispielsaetze")
        if not isinstance(beispiele_roh, dict):
            return None
        beispiele: List[Tuple[str, str]] = []
        for wort, saetze_roh in beispiele_roh.items():
            saetze = _satz_liste(saetze_roh, MAX_BEISPIELE_JE_WERKZEUG)
            if not isinstance(wort, str) or wort not in woerter or saetze is None:
                return None
            beispiele.extend((wort, s) for s in saetze)

        gegen = _satz_liste(roh.get("gegenbeispiele"), MAX_GEGENBEISPIELE)
        faelle_roh = roh.get("prueffaelle")
        if gegen is None or not isinstance(faelle_roh, list) or len(faelle_roh) > MAX_PRUEFFAELLE:
            return None
        faelle: List[Tuple[str, str]] = []
        for f in faelle_roh:
            if not isinstance(f, dict):
                return None
            satz, wort = f.get("satz"), f.get("werkzeug")
            if (not isinstance(satz, str) or not satz.strip() or len(satz) > MAX_BEISPIEL_SATZ
                    or not _utf8(satz) or not isinstance(wort, str) or wort not in woerter):
                return None
            faelle.append((satz, wort))
        return AgentTeil(agent_name(space.kennung), tuple(werkzeuge), tuple(beispiele), gegen, tuple(faelle))
    except Exception as e:  # noqa: BLE001 - ein kaputter Agent-Teil darf den Eintrag nie stoeren
        logger.warning("[custom-spaces] Pruefung des Agent-Teils abgebrochen: %s", type(e).__name__)
        return None


def fingerabdruck(space: CustomSpace) -> str:
    """SHA-256 (hex) ueber die gepruefte Fassung von Faehigkeiten und Agent-Teil. ``agent_id`` und
    ``basis`` gehen nicht ein: sie aendern nichts daran, was der Space tut oder wie er erkannt wird.
    ``titel`` fehlt absichtlich: er ist nur Anzeige fuer feste Saetze und aendert nichts an Erkennung oder Vertrag."""
    inhalt: Dict[str, Any] = {
        "kennung": space.kennung,
        "faehigkeiten": [
            {"name": f.name, "writes": f.writes, "methode": f.methode, "pfad": f.pfad,
             "parameter": [[p.name, p.typ, p.pflicht] for p in f.parameter]}
            for f in space.faehigkeiten],
        "agent": None,
    }
    a = space.agent
    if a is not None:
        inhalt["agent"] = {
            "agent_name": a.agent_name,
            "werkzeuge": [[w.wort, w.voller_name, w.beschreibung] for w in a.werkzeuge],
            "beispielsaetze": [list(b) for b in a.beispielsaetze],
            "gegenbeispiele": list(a.gegenbeispiele),
            "prueffaelle": [list(p) for p in a.prueffaelle],
        }
    text = json.dumps(inhalt, sort_keys=True)   # ensure_ascii: auch ein halbes Ersatzzeichen laesst sich kodieren
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def zusatzkarte(space: CustomSpace) -> Any:
    """Die Karte der Weiche zu einem Space mit Agent-Teil: Bereich ``space.id``, Faehigkeit = Werkzeug-Wort."""
    from core.weiche import Zusatzkarte

    if space.agent is None:
        raise ValueError("Space ohne Agent-Teil hat keine Zusatzkarte")
    return Zusatzkarte(bereich=space.id, saetze=tuple(space.agent.beispielsaetze),
                       schluessel=fingerabdruck(space))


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
    space = CustomSpace(space_id, kennung, prefix, basis, tuple(faehigkeiten))
    teil = agent_teil(roh, space)
    if teil is None:
        return space
    return replace(space, agent=teil, titel=_titel(roh.get("agent")))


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


# ── Laden (bei Aenderung der Datei neu) und nachschlagen ────────────────────────────────────────────

DATEI_ENV = "CUSTOM_SPACES_DATEI"      # Pfad der Zusatzdatei; ohne die Variable gibt es keine Custom Spaces
HOST_ENV = "CUSTOM_SPACES_HOST"        # der eine Host, unter dem das Gehirn die Custom Spaces erreicht
MAX_DATEI = 256 * 1024
ZIEL_ART = "custom"

_HOST_FORM = re.compile(r"[A-Za-z0-9.-]{1,253}")
_SPERRE = threading.Lock()
_GELADEN: Optional[Tuple[CustomSpace, ...]] = None
_JE_NAME: Dict[str, Faehigkeit] = {}
_FINGER: Dict[str, str] = {}                       # kennung -> fingerabdruck, einmal je Lesen berechnet
_GELADEN_STAND: Optional[Tuple[Any, ...]] = None   # woran erkannt wird, dass sich die Zusatzdatei geaendert hat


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


def _stand(pfad: str) -> Tuple[Any, ...]:
    """Woran sich die Zusatzdatei als geaendert erkennen laesst: Pfad, Host und ``(st_mtime_ns, st_size)``.
    Eine fehlende oder nicht lesbare Datei hat das Merkmal ``None``. Das ist ein einziges ``stat``."""
    try:
        st = os.stat(pfad) if pfad else None
        merkmal: Any = (st.st_mtime_ns, st.st_size) if st is not None else None
    except OSError:
        merkmal = None
    return (pfad, os.environ.get(HOST_ENV, ""), merkmal)


def laden(*, neu: bool = False) -> Tuple[CustomSpace, ...]:
    """Die gueltigen Custom Spaces. Gelesen wird neu, sobald sich ``(st_mtime_ns, st_size)`` der
    Zusatzdatei aendert oder die Datei neu entsteht oder verschwindet: ein neuer Custom Space ist ohne
    Neustart sichtbar, in jedem Prozess. ``neu=True`` liest in jedem Fall (fuer Tests). Wirft nie."""
    global _GELADEN, _JE_NAME, _FINGER, _GELADEN_STAND
    pfad = os.environ.get(DATEI_ENV, "").strip()
    stand = _stand(pfad)                 # VOR dem Lesen: eine Aenderung dazwischen faellt beim naechsten Mal auf
    with _SPERRE:
        if _GELADEN is None or neu or stand != _GELADEN_STAND:
            try:
                spaces = _lesen()
                finger = {s.kennung: fingerabdruck(s) for s in spaces}
            except Exception as e:  # noqa: BLE001
                logger.warning("[custom-spaces] Laden abgebrochen: %s", type(e).__name__)
                spaces, finger = (), {}
            _GELADEN, _FINGER, _GELADEN_STAND = spaces, finger, stand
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


def ist_adresse_eines_custom_space(adresse: Any) -> bool:
    """Zeigt diese Adresse auf einen Port der Custom Spaces (6201 bis 6203), gleich auf welchem Host?

    Das allgemeine HTTP-Ziel des Gehirns (``http:<METHODE>:<adresse>``) ruft solche Adressen nicht,
    sobald Custom Spaces geladen sind, und folgt keiner Umleitung dorthin
    (core/capability_targets.HttpExecutor). Sonst erreichte ein mitgebrachter Plan einen Custom
    Space ohne Beleg, und dessen Antwort ginge in Protokoll und Synthese.

    Gezaehlt wird der Port, nicht der Name: Ein anderer Name, eine andere Schreibweise der Adresse
    oder eine umgebogene Namensaufloesung fuer denselben Rechner oeffnet so nichts. Zerlegt wird
    mit demselben Werkzeug wie beim Senden (urllib3), damit Pruefen und Rufen dieselbe Adresse
    sehen. Eine Adresse, die sich nicht zerlegen laesst, gilt als gesperrt; die Bibliothek koennte
    sie ohnehin nicht rufen. Ohne geladene Custom Spaces immer ``False``."""
    try:
        if not laden() or not isinstance(adresse, str) or not adresse.strip():
            return False
        text = adresse.strip()
        if "://" not in text:
            text = "http://" + text.lstrip("/")
        try:
            from urllib3.util import parse_url

            teile = parse_url(text)
            port = teile.port
            schema = (teile.scheme or "http").lower()
        except Exception:  # noqa: BLE001 - nicht zerlegbar: geschlossen
            return True
        if port is None:
            port = 443 if schema == "https" else 80
        return int(port) in PORTS
    except Exception:  # noqa: BLE001
        return False


def sieht_aus_wie_custom(text: Any) -> bool:
    """Beginnt der Satz mit ``custom.``? Nur wahr, wenn ueberhaupt ein Custom Space geladen ist:
    ohne Zusatzdatei kennt das Gehirn das Wort nicht und behandelt den Satz wie jeden anderen."""
    return bool(laden()) and isinstance(text, str) and text.strip().startswith("custom.")


def space(kennung: Any) -> Optional[CustomSpace]:
    """Der geladene Custom Space mit dieser Kennung (der blosse Name, ohne ``custom.``), sonst ``None``."""
    if not isinstance(kennung, str) or not kennung:
        return None
    return next((s for s in laden() if s.kennung == kennung), None)


# ── Freigabe: welcher Space im Chat erreichbar ist (eine Datei, von jedem Prozess bei Aenderung gelesen) ──
#
# Das Gehirn kann mit mehreren Prozessen laufen. ``aufnehmen`` landet in einem, der Chat in einem
# anderen; deshalb steht die Freigabe nicht im Speicher, sondern in einer Datei, die jeder Prozess
# neu liest, sobald sich ``(st_mtime_ns, st_size)`` aendert. Frei ist ein Space nur mit gueltigem
# Agent-Teil, ``frei is True`` und demselben Fingerabdruck wie die geladene Fassung: eine neue Fassung
# ist bis zum naechsten ``aufnehmen`` gesperrt. Logs nennen nie Saetze, nur Kennung und Zahlen.

FREIGABE_ENV = "CUSTOM_FREIGABE_DATEI"
MAX_FREIGABE_DATEI = 256 * 1024

_FREIGABE_SPERRE = threading.Lock()
_FREIGABE_STAND: Optional[Tuple[Any, ...]] = None
_FREIGABE: Optional[Dict[str, Any]] = {}


def _freigabe_pfad() -> Path:
    roh = os.environ.get(FREIGABE_ENV, "").strip()
    return Path(roh) if roh else Path(__file__).resolve().parent.parent / "data" / "custom_freigabe.json"


def _freigabe_stand(pfad: Path) -> Tuple[Any, ...]:
    try:
        st = os.stat(pfad)
        return (str(pfad), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(pfad), None)


def _freigabe_roh(pfad: Path) -> Optional[Dict[str, Any]]:
    """Die Datei als Objekt: ``{}`` ohne Datei, ``None``, wenn sie kaputt ist. Wirft nie."""
    try:
        if not pfad.is_file():
            return {}
        if pfad.stat().st_size > MAX_FREIGABE_DATEI:
            return None
        roh = json.loads(pfad.read_bytes().decode("utf-8"))
    except Exception:  # noqa: BLE001 - halb geschrieben, kein JSON, nicht lesbar
        return None
    if not isinstance(roh, dict) or not all(isinstance(v, dict) for v in roh.values()):
        return None
    return roh


def _freigabe_lesen() -> Optional[Dict[str, Any]]:
    """Der Stand der Freigabe-Datei, bei Aenderung neu gelesen; ``None``, wenn sie kaputt ist (dann ist
    nichts frei, mit einer Warnung je Aenderung). Wirft nie."""
    global _FREIGABE_STAND, _FREIGABE
    pfad = _freigabe_pfad()
    stand = _freigabe_stand(pfad)                    # VOR dem Lesen, wie bei der Zusatzdatei
    with _FREIGABE_SPERRE:
        if stand != _FREIGABE_STAND:
            roh = _freigabe_roh(pfad)
            if roh is None:
                logger.warning("[custom-spaces] Freigabe-Datei nicht lesbar: kein Custom Space ist frei")
            _FREIGABE, _FREIGABE_STAND = roh, stand
        return _FREIGABE


def freie_spaces() -> Tuple[CustomSpace, ...]:
    """Die geladenen Spaces mit Agent-Teil, deren Freigabe ``frei is True`` ist und deren Fingerabdruck
    zur geladenen Fassung passt. Ist die Freigabe-Datei kaputt, ist nichts frei. Wirft nie."""
    try:
        spaces = laden()
        if not spaces:
            return ()
        freigabe = _freigabe_lesen()
        if not freigabe:
            return ()
        with _SPERRE:
            finger = dict(_FINGER)
        out: List[CustomSpace] = []
        for s in spaces:
            eintrag = freigabe.get(s.kennung)
            if (s.agent is not None and isinstance(eintrag, dict) and eintrag.get("frei") is True
                    and eintrag.get("fingerabdruck") == finger.get(s.kennung)):
                out.append(s)
        return tuple(out)
    except Exception as e:  # noqa: BLE001
        logger.warning("[custom-spaces] Freigabe nicht pruefbar (%s): kein Custom Space ist frei", type(e).__name__)
        return ()


def _zahl(wert: Any) -> int:
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 0 else 0


def _freigabe_schreiben(pfad: Path, daten: Dict[str, Any]) -> None:
    """Atomar: erst eine ``.tmp``-Datei, dann ``os.replace``. Ein Leser sieht nie eine halbe Datei.
    Aufrufer halten ``_FREIGABE_SPERRE``."""
    global _FREIGABE_STAND
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name(f"{pfad.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(daten, sort_keys=True), encoding="utf-8")
        os.replace(tmp, pfad)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    _FREIGABE_STAND = None                           # der naechste Leser liest sicher neu


def freigabe_setzen(space: CustomSpace, ergebnis: Mapping[str, Any]) -> None:
    """Schreibt das Ergebnis von ``aufnehmen`` fuer diese Fassung des Space in die Freigabe-Datei.
    ``frei`` gilt nur bei einem echten ``True``. Wirft ``OSError``, wenn nicht geschrieben werden kann."""
    eintrag = {
        "fingerabdruck": fingerabdruck(space),
        "frei": ergebnis.get("frei") is True,
        "treffer": _zahl(ergebnis.get("treffer")),
        "faelle": _zahl(ergebnis.get("faelle")),
        "gegen_treffer": _zahl(ergebnis.get("gegen_treffer")),
        "zeit": time.time(),
    }
    pfad = _freigabe_pfad()
    with _FREIGABE_SPERRE:
        daten = _freigabe_roh(pfad) or {}            # eine kaputte Datei wird durch einen sauberen Stand ersetzt
        daten[space.kennung] = eintrag
        _freigabe_schreiben(pfad, daten)


def freigabe_loeschen(kennung: str) -> None:
    """Nimmt die Freigabe dieses Space weg. Ein fehlender Eintrag oder eine fehlende Datei ist kein Fehler."""
    pfad = _freigabe_pfad()
    with _FREIGABE_SPERRE:
        daten = _freigabe_roh(pfad)
        if not daten or kennung not in daten:
            return
        del daten[kennung]
        _freigabe_schreiben(pfad, daten)


# ── Den Satz erkennen und die Angaben pruefen ─────────────────────────────────────────────

MAX_SATZ = 4000
MAX_PFADWERT = 100
KEIN_OBJEKT = "Die Angaben sind kein JSON-Objekt."


class AngabeFehler(ValueError):
    """Die Angaben passen nicht zur Faehigkeit. ``grund`` ist ein fester Satz ohne den Wert."""

    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


@dataclass(frozen=True)
class Aufruf:
    methode: str
    adresse: str
    abfrage: Dict[str, str]
    koerper: Optional[Dict[str, Any]]


def aus_satz(satz: Any) -> Optional[Tuple[str, Any]]:
    """Ist der Satz genau der Name einer Faehigkeit, allein oder gefolgt von einem JSON-Objekt?

    ``(name, angaben)`` mit einem Objekt (leer, wenn nichts folgt); ``(name, None)``, wenn etwas
    anderes als ein JSON-Objekt folgt; ``None`` fuer jeden anderen Satz. Gross- und Kleinschreibung
    zaehlt. Keine Muster, keine Aehnlichkeit: das Gehirn raet hier nichts. Wirft nie."""
    if not isinstance(satz, str):
        return None
    text = satz.strip()
    if not text:
        return None
    teile = text.split(None, 1)
    name = teile[0]
    if faehigkeit(name) is None:
        return None
    if len(teile) == 1:
        return name, {}
    if len(text) > MAX_SATZ:
        return name, None
    try:
        angaben = json.loads(teile[1])
    except Exception:  # noqa: BLE001 - kein JSON, zu tief verschachtelt
        return name, None
    return name, (angaben if isinstance(angaben, dict) else None)


def _wert(p: Parameter, wert: Any) -> Any:
    """Der gepruefte Wert eines Parameters; wirft AngabeFehler bei falscher Form."""
    falsch = AngabeFehler(f"Angabe hat die falsche Form: {p.name}.")
    if p.typ == "string":
        if not isinstance(wert, str) or len(wert) > MAX_TEXT:
            raise falsch
        try:
            wert.encode("utf-8")                       # ein halbes Ersatzzeichen laesst sich nicht senden
        except UnicodeError:
            raise falsch from None
    elif p.typ == "boolean":
        if not isinstance(wert, bool):
            raise falsch
    elif p.typ == "integer":
        if not isinstance(wert, int) or isinstance(wert, bool):
            raise falsch
    else:                                               # number
        if isinstance(wert, bool) or not isinstance(wert, (int, float)):
            raise falsch
        if isinstance(wert, float) and (wert != wert or wert in (float("inf"), float("-inf"))):
            raise falsch
    return wert


def _als_text(wert: Any) -> str:
    if isinstance(wert, bool):
        return "true" if wert else "false"
    return str(wert)


def angaben_werte(f: Faehigkeit, angaben: Any) -> Dict[str, Any]:
    """Die geprueften Angaben zu einer Faehigkeit: nur Namen aus der Liste der Parameter (alles
    andere faellt weg), Pflicht und Typ geprueft, Werte fuer Platzhalter im Pfad zusaetzlich nach
    den Regeln fuer Pfadwerte. Wirft AngabeFehler (fester Satz ohne den Wert)."""
    if not isinstance(angaben, dict):
        raise AngabeFehler(KEIN_OBJEKT)
    werte: Dict[str, Any] = {}
    for p in f.parameter:
        roh = angaben.get(p.name)
        if roh is None:
            if p.pflicht:
                raise AngabeFehler(f"Angabe fehlt: {p.name}.")
            continue
        werte[p.name] = _wert(p, roh)

    for platz in _PLATZHALTER.findall(f.pfad):
        if platz not in werte:                     # Platzhalter sind immer Pflicht; nur zur Sicherheit
            raise AngabeFehler(f"Angabe fehlt: {platz}.")
        text = _als_text(werte[platz])
        if not text or len(text) > MAX_PFADWERT or not text.strip(".") or text != text.strip():
            raise AngabeFehler(f"Angabe hat die falsche Form: {platz}.")
        if "/" in text or "\\" in text:
            # Kodiert kaeme er als %2F an. Ein Space, der vor dem Zuordnen dekodiert, saehe dann
            # einen anderen Pfad; deshalb gar nicht erst.
            raise AngabeFehler(f"Angabe hat die falsche Form: {platz}.")
        try:
            urllib.parse.quote(text, safe="")
        except UnicodeError:                       # ein halbes Ersatzzeichen laesst sich nicht kodieren
            raise AngabeFehler(f"Angabe hat die falsche Form: {platz}.") from None
    return werte


def aufruf(f: Faehigkeit, basis: str, angaben: Any) -> Aufruf:
    """Der eine HTTP-Aufruf zu einer Faehigkeit: Adresse nur aus der geprueften Basis und dem
    geprueften Pfad, Angaben nur aus der Liste der Parameter. Was dort nicht steht, faellt weg.
    Platzhalter im Pfad werden kodiert und koennen die Route nicht aendern. Wirft AngabeFehler."""
    werte = angaben_werte(f, angaben)

    pfad = f.pfad
    for platz in _PLATZHALTER.findall(f.pfad):
        text = _als_text(werte.pop(platz))
        try:
            kodiert = urllib.parse.quote(text, safe="").replace(".", "%2E")
        except UnicodeError:                       # schon in angaben_werte geprueft; nur zur Sicherheit
            raise AngabeFehler(f"Angabe hat die falsche Form: {platz}.") from None
        pfad = pfad.replace("{" + platz + "}", kodiert)

    if f.methode in ("GET", "DELETE"):
        return Aufruf(f.methode, basis + pfad, {k: _als_text(v) for k, v in werte.items()}, None)
    return Aufruf(f.methode, basis + pfad, {}, dict(werte))


# ── Der feste Weg: Plaene und Belege, die nur der Eingang ausstellt ───────────────────────
#
# Der Eingang stellt je Satz einen geheimen, einmaligen Beleg aus und haengt ihn an den Schritt
# (ein Attribut des Objekts, das Plan.to_dict nicht schreibt und Plan.from_dict nicht liest).
# Der Ausfuehrer selbst loest ihn ein (core/custom_space_ziel.py) und nimmt Faehigkeit, Angaben
# und Herkunft aus dem Beleg, nie vom Aufrufer. So ist der Ausfuehrer das Tor, gleich wer ihn
# baut: der Plan-Ausfuehrer, das Register der Faehigkeiten, eine Hintergrundschleife. Die
# Kennung eines Plans steht in der Antwort an den Aufrufer und oeffnet deshalb nichts.

NUR_FESTER_WEG = "custom: nur über den festen Weg im Gehirn, nie per Plan"
AUSGESTELLT_MAX = 64
AUSGESTELLT_S = 120.0
BELEG_FELD = "_custom_beleg"


@dataclass(frozen=True)
class Beleg:
    name: str
    angaben: Dict[str, Any]
    getippt: bool
    zeit: float


_AUSGESTELLT: "OrderedDict[str, Beleg]" = OrderedDict()
_AUSGESTELLT_SPERRE = threading.Lock()


def plan_ausstellen(satz: str, name: str, angaben: Dict[str, Any], *, getippt: bool) -> Any:
    """Ein-Schritt-Plan fuer genau diesen Satz und diese Faehigkeit, mit einem Beleg am Schritt.
    ``getippt``: Die App hat fuer genau diesen Satz belegt, dass der Betreiber ihn getippt hat."""
    import secrets

    from .plan_schema import HopSpec, Plan

    beleg = secrets.token_hex(16)
    with _AUSGESTELLT_SPERRE:
        _AUSGESTELLT[beleg] = Beleg(name, dict(angaben or {}), getippt is True, time.monotonic())
        while len(_AUSGESTELLT) > AUSGESTELLT_MAX:
            _AUSGESTELLT.popitem(last=False)
    schritt = HopSpec(step_id="s1", description=f"{name} über den festen Weg", capability=name,
                      execution_target=ziel(name), arg_template="", retries=1)
    setattr(schritt, BELEG_FELD, beleg)
    return Plan(
        plan_id=f"custom_{int(time.time() * 1000)}_{secrets.token_hex(4)}", intent=satz,
        rationale=f"Custom Space: {name}", hops=[schritt],
        final_synthesis_prompt="", estimated_cost_usd=0.0,
    )


def beleg_von(schritt: Any) -> Optional[str]:
    """Der Beleg am Schritt eines ausgestellten Plans, sonst ``None``."""
    wert = getattr(schritt, BELEG_FELD, None)
    return wert if isinstance(wert, str) and wert else None


def einloesen(beleg: Any, name: Any) -> Optional[Beleg]:
    """Loest einen Beleg ein: genau einmal, hoechstens ``AUSGESTELLT_S`` alt, nur fuer die
    Faehigkeit, fuer die er ausgestellt wurde. Auch ein gescheiterter Versuch verbraucht ihn."""
    if not isinstance(beleg, str) or not beleg:
        return None
    with _AUSGESTELLT_SPERRE:
        eintrag = _AUSGESTELLT.pop(beleg, None)
    if eintrag is None or eintrag.name != name or time.monotonic() - eintrag.zeit > AUSGESTELLT_S:
        return None
    return eintrag


# ── Die feste Antwort: ein Satz des Gehirns, die Daten des Space daneben ──────────────────

UNBEKANNT = "Diesen Custom Space oder diese Fähigkeit kenne ich nicht."
KEINE_ANGABEN = "Die Angaben hinter dem Namen müssen ein JSON-Objekt sein."
BELEGT = "Das Gehirn ist gerade belegt. Es wurde nichts ausgeführt; bitte gleich noch einmal."
NICHT_WEITERGEBBAR = ("Custom Space: Die Antwort ließ sich nicht weitergeben. "
                      "Bitte im Space nachsehen, bevor du etwas wiederholst.")
WEG = "custom"


def _feld(schritt: Any, name: str) -> Any:
    return schritt.get(name) if isinstance(schritt, dict) else getattr(schritt, name, None)


def antwort(plan: Any, exec_result: Any) -> Dict[str, Any]:
    """Die Antwort an den Aufrufer fuer einen ausgestellten Plan: ein fester Satz, den das Gehirn
    selbst bildet, und bei Erfolg die Daten des Space im Feld ``daten``. Nichts, was der Space
    geantwortet hat, steht im Satz. Ein Schreiben gilt nie als bestaetigt; ging es hinaus und die
    Antwort war nicht lesbar, sagt der Satz, dass der Ausgang unbekannt ist. Wirft nie."""
    name, schritt, hop = "", None, None
    try:
        hop = plan.hops[0]
        name = str(hop.capability or "")
        ausgefuehrt = exec_result.get("executed") if isinstance(exec_result, dict) else None
        schritt = (ausgefuehrt or {}).get(hop.step_id)
    except Exception:  # noqa: BLE001
        schritt = None
    teile = name.split(".")
    kennung, kurz = (teile[1], teile[2]) if len(teile) == 3 else ("", name)
    kopf = f"Custom Space {kennung}: {kurz}"
    out: Dict[str, Any] = {"weg": WEG, "space": f"custom.{kennung}" if kennung else None,
                           "unabhaengig_bestaetigt": False}
    if isinstance(exec_result, dict) and exec_result.get("busy") is True:
        return {**out, "final_text": BELEGT, "ok": False}
    ergebnis = _feld(schritt, "result") if schritt is not None else None
    ergebnis = ergebnis if isinstance(ergebnis, dict) else {}
    if schritt is not None and _feld(schritt, "ok") is True:
        from . import custom_space_ziel

        out["daten"] = custom_space_ziel.daten_abholen(beleg_von(hop))
        if ergebnis.get("writes") is True:
            satz = f"{kopf} ausgeführt, nicht unabhängig bestätigt."
        elif ergebnis.get("form") == "liste" and isinstance(ergebnis.get("anzahl"), int):
            n = ergebnis["anzahl"]
            satz = f"{kopf} gelesen ({n} {'Eintrag' if n == 1 else 'Einträge'})."
        elif ergebnis.get("form") == "objekt":
            satz = f"{kopf} gelesen (ein Objekt)."
        else:
            satz = f"{kopf} gelesen."
        return {**out, "final_text": satz, "ok": True}
    grund = _feld(schritt, "error") if schritt is not None else None
    grund = grund if isinstance(grund, str) and grund else "nicht erreichbar"
    try:
        from .herkunft import ABLEHNUNG
    except Exception:  # noqa: BLE001
        ABLEHNUNG = ""
    if grund in (ABLEHNUNG, NUR_FESTER_WEG):
        return {**out, "final_text": grund, "ok": False}
    if ergebnis.get("writes") is True and ergebnis.get("gesendet") is True:
        return {**out, "ok": False, "final_text": (
            f"{kopf} gesendet, Ausgang unbekannt ({grund}). "
            "Bitte im Space nachsehen, bevor du es wiederholst.")}
    return {**out, "final_text": f"{kopf} ist gescheitert ({grund}).", "ok": False}


# ── Auswertung beim Aufnehmen (Stufe 6) ──────────────────────────────────────────────────
#
# Jeder Pruefsatz laeuft durch genau die Bewertung, die der Chat-Weg benutzt (alle eingebauten Karten,
# alle anderen Custom Spaces, ohne Reiter). Kein Werkzeugaufruf, kein Modell, kein Abo. Antworten und
# Logs nennen nur Kennung, Zahlen und feste Saetze, nie einen Satz oder eine Angabe des Space.

AUFNEHMEN_ZEIT_S = 15.0
MIN_TREFFER_PROZENT = 90

SATZ_NICHT_IN_LISTE = "Gehirn: Space nicht in der Liste."
SATZ_KEIN_AGENT = "Gehirn: kein gültiger Agent-Teil."
SATZ_KEINE_PRUEFFAELLE = "Gehirn: keine Prüffälle."
SATZ_ZU_LANGE = "Gehirn: Auswertung dauerte zu lange."
SATZ_EINBETTEN = "Gehirn: Einbetten nicht erreichbar."
SATZ_FEHLGESCHLAGEN = "Gehirn: Auswertung fehlgeschlagen."
SATZ_FREIGABE_NICHT_GESCHRIEBEN = "Gehirn: Freigabe nicht geschrieben."


def _ergebnis(frei: bool, treffer: int, faelle: int, gegen: int, satz: str) -> Dict[str, Any]:
    return {"frei": frei, "treffer": treffer, "faelle": faelle, "gegen_treffer": gegen, "satz": satz}


class _EinbettenFehler(Exception):
    """Nur der Name der urspruenglichen Ausnahme; nie ihr Text."""


def ohne_treffer(satz: str) -> Dict[str, Any]:
    """Eine Antwort mit ``frei: False`` und Nullen, nur mit einem festen Satz."""
    return _ergebnis(False, 0, 0, 0, satz)


def auswerten(space: CustomSpace, weiche: Any, andere: Any) -> Dict[str, Any]:
    """Wertet die Pruefsaetze und Gegenbeispiele eines Space mit der Weiche aus.

    ``andere``: die uebrigen geladenen Spaces mit Agent-Teil; ihre Karten zaehlen im Vergleich mit.
    Ergebnis genau ``{frei, treffer, faelle, gegen_treffer, satz}``. Nur ein Fehler beim Einbetten
    (Aufrufe der Weiche) gibt ``SATZ_EINBETTEN``; jeder andere Fehler wirft weiter (der Aufrufer meldet ihn).
    """
    if space.agent is None:
        return ohne_treffer(SATZ_KEIN_AGENT)
    agent = space.agent
    if not agent.prueffaelle:
        return ohne_treffer(SATZ_KEINE_PRUEFFAELLE)
    karten = [zusatzkarte(space)] + [zusatzkarte(a) for a in andere
                                     if a.agent is not None and a.kennung != space.kennung]

    def waehlt(satz: str) -> Tuple[Optional[str], Optional[str]]:
        try:
            v = weiche.bewerten_mit(satz, karten)
        except Exception as e:  # noqa: BLE001 - der Text der Ausnahme koennte Saetze enthalten
            raise _EinbettenFehler(type(e).__name__) from None
        if v.get("ergebnis") != "waehlt":
            return None, None
        return v.get("bereich"), v.get("faehigkeit")

    try:
        try:
            weiche.einbetten_zusatz(karten[0])
        except Exception as e:  # noqa: BLE001
            raise _EinbettenFehler(type(e).__name__) from None

        treffer, lesend_ok = 0, True
        for satz, wort in agent.prueffaelle:
            if waehlt(satz) == (space.id, wort):
                treffer += 1
                continue
            wz = space.werkzeug(wort)
            if wz is None or not wz.schreibt:            # ein unbekanntes Werkzeug zaehlt vorsichtig als lesend
                lesend_ok = False
        gegen = sum(1 for satz in agent.gegenbeispiele if waehlt(satz)[0] == space.id)
    except _EinbettenFehler as e:
        logger.warning("[custom-spaces] Auswertung von %s abgebrochen: %s", space.kennung, e)
        return ohne_treffer(SATZ_EINBETTEN)

    faelle = len(agent.prueffaelle)
    frei = lesend_ok and treffer * 100 >= MIN_TREFFER_PROZENT * faelle and gegen == 0
    if frei:
        satz_text = f"Gehirn: frei ({treffer} von {faelle} Prüffällen, kein Gegenbeispiel)."
    else:
        grund = ""
        if not lesend_ok:
            grund += "; lesende Werkzeuge nicht alle getroffen"
        if gegen:
            grund += f"; {gegen} Gegenbeispiele landen beim Space"
        satz_text = f"Gehirn: nicht frei ({treffer} von {faelle} Prüffällen{grund})."
    logger.info("[custom-spaces] Auswertung %s: frei=%s treffer=%d faelle=%d gegen=%d",
                space.kennung, frei, treffer, faelle, gegen)
    return _ergebnis(frei, treffer, faelle, gegen, satz_text)
