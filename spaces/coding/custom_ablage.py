"""Zusatzdatei der Custom Spaces und ihre drei festen Plaetze.

Die Datei (``CODING_CUSTOM_DATEI``, Vorgabe ``%LOCALAPPDATA%\\VibeMind\\custom-spaces.json``) ist ein
JSON-Objekt ``{"version": 1, "spaces": [...], "app": [...], "gehirn": [...], "austragen": [...]}``: ``spaces``
haelt die vollen Eintraege des Dienstes, ``app`` die Liste fuer die Huelle (``fuer_app``: nur laufende Spaces mit
Adresse), ``gehirn`` die Liste fuer das Gehirn (``fuer_gehirn``: nur laufende Spaces mit gepruefter Vertragsliste
``vertrag``, in der Form, die ``brain/the_brain/core/custom_spaces.pruefen`` liest), ``austragen`` die Bereiche
entfernter Spaces, die der Zugangsdienst noch nicht ausgetragen hat (``{"org", "kennung"}``; fehlt, wenn leer). Ein
Eintrag hat ``kennung``, ``titel``, ``auftrag``, ``port``, ``url``, ``marke`` (die Fassung, z. B. ``v3``; nie die
Marke im Sinn einer Organisation), ``org`` (Kurzname der Marke, der der Space gehoert; fehlt bei altem Bestand, der
dann ``ORG_VORGABE`` gehoert; ein ungueltiger Wert laesst den Space in ``app`` und ``gehirn`` weg),
``bereich_offen`` (True, solange der Zugangsdienst den laufenden Space noch nicht in die Bereiche seiner Marke
aufgenommen hat; ``setzen`` entfernt es bei jedem Eintrag, der nicht ``laeuft``), ``zustand``, ``satz``, ``zeit``,
``vertrag`` (die geprueften Capabilities des Space, solange sie gueltig waren und er ``laeuft``; sonst fehlt
das Feld: ``setzen`` entfernt es bei jedem Eintrag, der nicht ``laeuft``; ebenso ``agent``, der Agent-Teil fuer
das Gehirn mit Werkzeugen, Beispielsaetzen, Gegenbeispielen und Prueffaellen, und ``gehirn_stand``; dazu
``anbindung``, das Ergebnis von OpenFang, das auch ohne ``laeuft`` bleibt; ein Geheimnis-Schluessel in diesen drei Feldern, auch
verschachtelt, lehnt ``setzen`` mit ``ValueError`` ab),
``neue_fassung`` (``wird_befoerdert`` oder ``wird_gestartet``, solange eine neue Fassung eines laufenden
Space in Arbeit ist; sonst leer) und ``aufraeumen_offen`` (True, solange ein Container noch stehen kann,
obwohl der Eintrag nicht ``laeuft``). Ein Geheimnis steht nie in der Datei; ``setzen`` lehnt Feldnamen mit
``token``, ``passwort``, ``password``, ``secret``, ``schluessel`` oder ``key`` und eine Adresse mit Zugangsdaten
ab. Schluessel der obersten Ebene, die das Modul nicht kennt, bleiben beim Schreiben stehen. Hoechstens
``MAX_GESCHEITERT`` gescheiterte Eintraege bleiben stehen (die aeltesten gehen zuerst, nie einer mit
``aufraeumen_offen``).

Es gibt genau drei Plaetze (Ports 6201 bis 6203). Ein gescheiterter Eintrag belegt keinen Platz, ausser
mit ``aufraeumen_offen``; "Space entfernen" auf ihm raeumt auf und gibt den Platz frei.
Jedes Lesen-Aendern-Schreiben laeuft unter einer Modul-Sperre; geschrieben wird atomar ueber eine
``.tmp``-Datei und ``os.replace``. ``satz`` und ``titel`` werden gekuerzt; eine Datei ueber 200 000 Bytes wird
nicht geschrieben (``ValueError``). Die Zeit setzt der Aufrufer (Feld ``zeit``), nicht dieses Modul. Ein Aendern liest
die Datei genau einmal (``_aenderbar``) und schreibt fremde Schluessel und ``austragen`` aus genau diesem Lesen
zurueck; ist sie kein JSON, wird nichts geschrieben.

Vergebene Kennungen stehen in einer eigenen Datei daneben (``vergeben_datei``: ``custom-spaces-vergeben.jsonl``), je
Zeile ``{"kennung", "org"}``: die Marke, der die Kennung fuer immer gehoert. Die Datei wird nur angehaengt (eine
Zeile, flush, fsync), nie neu geschrieben; die erste Zeile je Kennung gilt. Beim ersten Gebrauch wird sie einmal aus
der Zusatzdatei gefuellt (alter Schluessel ``vergeben``, Eintraege, ``austragen``). ``setzen`` haengt fuer einen neuen
Eintrag oder ein gesetztes ``org`` die Zeile an, bevor es den Eintrag schreibt. Gelesen wird streng (``vergeben``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from spaces.coding import space_form

PORTS = (6201, 6202, 6203)
ZUSTAENDE = ("wird_befoerdert", "laeuft", "gescheitert", "wird_entfernt")
VERSION = 1
# Ein Feldname mit einem dieser Teile (ohne Gross/Klein) gilt als Geheimnis.
GEHEIMNIS_FELDER = ("token", "passwort", "password", "secret", "schluessel", "key")
# Schluessel der obersten Ebene, die dieses Modul besitzt; alle anderen bleiben beim Schreiben stehen.
EIGENE_SCHLUESSEL = ("version", "spaces", "app", "gehirn", "austragen")
# Schluessel, die frueher hier standen und beim Schreiben wegfallen (``vergeben`` steht seit Fix-Runde 2 in
# ``vergeben_datei``; sie wird vor dem ersten Schreiben aus dem alten Schluessel gefuellt).
ABGELOESTE_SCHLUESSEL = ("vergeben",)
# Marke (Organisation) eines Eintrags: ohne Feld ``org`` gehoert er ``ORG_VORGABE`` (Bestand vor Welle 1).
ORG_VORGABE = "vibemind"
ORG = re.compile(r"[a-z][a-z0-9]{1,30}")
# Icon und Farbe kommen fest aus dem Platz.
PLATZ_AUSSEHEN = {
    6201: ("◆", "#7c3aed"),
    6202: ("●", "#0891b2"),
    6203: ("▲", "#c2410c"),
}
_WAHR = ("1", "true", "ja", "an")
# Regeln der App fuer ihre Liste; ohne Anker, immer mit ``fullmatch``.
APP_ID = re.compile(r"custom-[a-z0-9]+(-[a-z0-9]+)*")
APP_ID_MAX = 40
APP_URL = re.compile(r"http://[0-9.]+:(6201|6202|6203)/")
LABEL_MAX = 40
# Regeln des Gehirns fuer seine Liste (brain/the_brain/core/custom_spaces.py): hoechstens 3 Spaces.
GEHIRN_MAX = 3
GEHIRN_HOST = re.compile(r"[A-Za-z0-9.-]{1,253}")
SATZ_MAX = 300
TITEL_MAX = 80
MAX_GESCHEITERT = 10   # so viele gescheiterte Eintraege bleiben hoechstens stehen (die aeltesten gehen zuerst)
MAX_BYTES = 200_000   # unter der Grenze des Gehirns (256 KB); der Vertrag steht in spaces und gehirn

ERSETZEN_VERSUCHE = 5
ERSETZEN_PAUSE_S = 0.1

_sperre = threading.Lock()


def _pause() -> None:
    time.sleep(ERSETZEN_PAUSE_S)


def an() -> bool:
    """Ist der Schalter ``CODING_CUSTOM_AN`` gesetzt (1, true, ja, an)?"""
    return os.environ.get("CODING_CUSTOM_AN", "").strip().lower() in _WAHR


def datei() -> Path:
    """Pfad der Zusatzdatei."""
    eigen = os.environ.get("CODING_CUSTOM_DATEI")
    if eigen:
        return Path(eigen)
    basis = os.environ.get("LOCALAPPDATA") or Path.home()
    return Path(basis) / "VibeMind" / "custom-spaces.json"


def app_id(kennung: str) -> str:
    return "custom-" + kennung.replace("_", "-")


def org_von(e: Dict[str, Any]) -> Optional[str]:
    """Die Marke, der der Eintrag gehoert: ``org``, ohne Feld ``ORG_VORGABE``; ``None`` bei einem ungueltigen Wert
    (dann gehoert er fuer jede Anfrage einer anderen Marke)."""
    roh = e.get("org")
    if roh is None:
        return ORG_VORGABE
    return roh if isinstance(roh, str) and ORG.fullmatch(roh) else None


def _lesen_roh() -> Optional[List[Dict[str, Any]]]:
    """Liste unter ``spaces``; fehlt die Datei, ``[]``; ist der gelesene Inhalt ungueltig, ``None``.

    Ein Lesefehler (``OSError``, z. B. gesperrte Datei) wird nicht verschluckt, sondern weitergereicht."""
    try:
        text = datei().read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except UnicodeDecodeError:
        return None
    try:
        roh = json.loads(text)
    except ValueError:
        return None
    if not isinstance(roh, dict) or not isinstance(roh.get("spaces"), list):
        return None
    return [e for e in roh["spaces"] if isinstance(e, dict)]


def lesen() -> List[Dict[str, Any]]:
    """Alle Eintraege; fehlende, kaputte oder nicht lesbare Datei ergibt ``[]`` (nur zur Anzeige)."""
    try:
        return _lesen_roh() or []
    except OSError:
        return []


def lesen_streng() -> List[Dict[str, Any]]:
    """Alle Eintraege wie ``lesen``, aber ein Lesefehler (``OSError``) oder ungueltiger Inhalt
    (``ValueError``) wird nicht zu ``[]``; eine fehlende oder leere Datei ist eine leere Liste."""
    eintraege = _lesen_roh()
    if eintraege is None:
        if not datei().read_bytes().strip():
            return []
        raise ValueError("Die Zusatzdatei der Custom Spaces hat keinen gueltigen Inhalt.")
    return eintraege


def eintrag(kennung: str) -> Optional[Dict[str, Any]]:
    for e in lesen():
        if e.get("kennung") == kennung:
            return e
    return None


def freier_port(eintraege: List[Dict[str, Any]]) -> Optional[int]:
    """Der erste freie Platz; ein gescheiterter Eintrag belegt keinen, ausser sein Container kann noch
    stehen (``aufraeumen_offen``)."""
    belegt = {e.get("port") for e in eintraege
              if isinstance(e.get("port"), int)
              and (e.get("zustand") != "gescheitert" or e.get("aufraeumen_offen"))}
    for port in PORTS:
        if port not in belegt:
            return port
    return None


def _label(titel: Any, kennung: str) -> str:
    """Ohne Steuer- und Formatzeichen (Cc, Cf), Leerraum zusammengefasst, hoechstens ``LABEL_MAX`` Zeichen."""
    text = "".join(z for z in str(titel or "") if unicodedata.category(z) not in ("Cc", "Cf"))
    text = " ".join(text.split())[:LABEL_MAX].strip()
    return text or kennung


def fuer_app(eintraege: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Liste fuer die Huelle: nur laufende Eintraege mit Adresse, die die Regeln der App erfuellen
    (Kennung ``custom-...`` mit hoechstens 40 Zeichen, Adresse ``http://<IPv4>:<Platz>/``).

    ``fassung`` (die Marke, z. B. ``v3``; nur bei gueltiger Marke) sagt der Huelle, dass unter derselben Adresse
    eine neue Fassung laeuft: sie kann dann die Ansicht neu laden. ``org`` nennt die Marke (Organisation), der der
    Space gehoert (``org_von``; ein Eintrag mit ungueltigem ``org`` fehlt). Die Huelle liest sonst nur die fuenf
    Felder."""
    liste: List[Dict[str, str]] = []
    for e in eintraege:
        if e.get("zustand") != "laeuft" or not e.get("url"):
            continue
        kennung = str(e.get("kennung", ""))
        kennung_app = app_id(kennung)
        url = str(e["url"])
        org = org_von(e)
        if (len(kennung_app) > APP_ID_MAX or not APP_ID.fullmatch(kennung_app) or not APP_URL.fullmatch(url)
                or org is None):
            continue
        port = e.get("port")
        icon, farbe = PLATZ_AUSSEHEN.get(port, ("◆", "#7c3aed")) if isinstance(port, int) else ("◆", "#7c3aed")
        liste.append({
            "id": kennung_app,
            "label": _label(e.get("titel"), kennung),
            "icon": icon,
            "color": farbe,
            "url": url,
            "org": org,
        })
        marke = e.get("marke")
        if isinstance(marke, str) and space_form.MARKE_STRENG.fullmatch(marke):
            liste[-1]["fassung"] = marke
    return liste


def _basis(e: Dict[str, Any]) -> Optional[str]:
    """``http://<host>:<port>`` aus Adresse und Platz des Eintrags, oder ``None`` bei fehlenden oder
    ungueltigen Angaben."""
    port = e.get("port")
    if isinstance(port, bool) or port not in PORTS or not isinstance(e.get("url"), str):
        return None
    try:
        host = urllib.parse.urlsplit(e["url"]).hostname
    except ValueError:
        return None
    if not host or not GEHIRN_HOST.fullmatch(host):
        return None
    return f"http://{host}:{port}"


def _geheimnis_im_baum(wert: Any) -> bool:
    """True, wenn irgendwo in verschachtelten Dicts ein Schluessel einen Teil aus ``GEHEIMNIS_FELDER`` enthaelt."""
    if isinstance(wert, dict):
        return any((isinstance(k, str) and any(t in k.lower() for t in GEHEIMNIS_FELDER)) or _geheimnis_im_baum(v)
                   for k, v in wert.items())
    if isinstance(wert, list):
        return any(_geheimnis_im_baum(v) for v in wert)
    return False


def _agent_geheimnis(wert: Any) -> bool:
    """Wie ``_geheimnis_im_baum``, nur die Woerter (Schluessel) von ``beispielsaetze`` zaehlen nicht: das sind
    Werkzeugnamen des Space, keine Feldnamen des Moduls."""
    if isinstance(wert, dict) and isinstance(wert.get("beispielsaetze"), dict):
        wert = {k: v for k, v in wert.items() if k != "beispielsaetze"}
    return _geheimnis_im_baum(wert)


def _text_liste(wert: Any) -> bool:
    return isinstance(wert, list) and all(isinstance(t, str) for t in wert)


def _agent_teil(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Der Agent-Teil eines Eintrags fuer das Gehirn, oder ``None`` bei fehlenden oder ungueltigen Angaben."""
    agent = e.get("agent")
    if not isinstance(agent, dict) or _agent_geheimnis(agent):
        return None
    werkzeuge, beispiele = agent.get("werkzeuge"), agent.get("beispielsaetze")
    gegen, faelle = agent.get("gegenbeispiele"), agent.get("prueffaelle")
    if (not all(isinstance(agent.get(k), str) for k in ("name", "agent_name", "agent_id"))
            or not isinstance(werkzeuge, list) or not all(isinstance(w, dict) for w in werkzeuge)
            or not isinstance(beispiele, dict)
            or not all(isinstance(k, str) and _text_liste(v) for k, v in beispiele.items())
            or not _text_liste(gegen) or not isinstance(faelle, list)
            or not all(isinstance(f, dict) and isinstance(f.get("satz"), str) and isinstance(f.get("werkzeug"), str)
                       for f in faelle)):
        return None
    return {"agent": {"name": agent["name"], "agent_name": agent["agent_name"], "agent_id": agent["agent_id"],
                      "werkzeuge": [dict(w) for w in werkzeuge]},
            "beispielsaetze": {k: list(v) for k, v in beispiele.items()},
            "gegenbeispiele": list(gegen), "prueffaelle": [dict(f) for f in faelle]}


def fuer_gehirn(eintraege: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Liste fuer das Gehirn: nur laufende Eintraege mit gueltiger Kennung, Adresse, Platz und Vertragsliste,
    hoechstens ``GEHIRN_MAX``. Je Eintrag Kennung, id, prefix, basis, capabilities und ``org`` (wie in
    ``fuer_app``; ein Eintrag mit ungueltigem ``org`` fehlt); dazu ``agent``, ``beispielsaetze``, ``gegenbeispiele``
    und ``prueffaelle``, wenn der Eintrag einen gueltigen ``agent`` hat (sonst fehlt dieser Teil, der Eintrag
    bleibt)."""
    liste: List[Dict[str, Any]] = []
    for e in eintraege:
        kennung = e.get("kennung")
        vertrag = e.get("vertrag")
        if e.get("zustand") != "laeuft" or not isinstance(kennung, str) or not space_form.KENNUNG_STRENG.fullmatch(kennung):
            continue
        if not isinstance(vertrag, list) or not vertrag:
            continue
        basis = _basis(e)
        org = org_von(e)
        if basis is None or org is None:
            continue
        liste.append({"kennung": kennung, "id": "custom." + kennung, "prefix": "custom." + kennung + ".",
                      "basis": basis, "capabilities": [dict(c) for c in vertrag if isinstance(c, dict)],
                      "org": org})
        teil = _agent_teil(e)
        if teil is not None:
            liste[-1].update(teil)
        if len(liste) >= GEHIRN_MAX:
            break
    return liste


def _austragen_liste(roh: Any) -> List[Dict[str, str]]:
    """Die gueltigen Punkte von ``austragen`` (``{"org", "kennung"}``), ohne doppelte."""
    liste: List[Dict[str, str]] = []
    for punkt in roh if isinstance(roh, list) else []:
        if not isinstance(punkt, dict):
            continue
        org, kennung = punkt.get("org"), punkt.get("kennung")
        if (isinstance(org, str) and ORG.fullmatch(org) and isinstance(kennung, str)
                and space_form.KENNUNG_STRENG.fullmatch(kennung)):
            sauber = {"org": org, "kennung": kennung}
            if sauber not in liste:
                liste.append(sauber)
    return liste


def _text(roh: Dict[str, Any], eintraege: List[Dict[str, Any]],
          austragen: Optional[List[Dict[str, str]]] = None) -> str:
    """Der Inhalt der Datei fuer ``eintraege``. ``roh`` ist die oberste Ebene, wie ``_aenderbar`` sie gelesen hat
    (nie neu gelesen): ihre fremden Schluessel bleiben, ``austragen`` ``None`` behaelt ihre Liste. Der alte Schluessel
    ``vergeben`` (Fix-Runde 1) faellt weg; er steht seit Fix-Runde 2 in ``vergeben_datei``."""
    inhalt = {k: v for k, v in roh.items() if k not in EIGENE_SCHLUESSEL and k not in ABGELOESTE_SCHLUESSEL}
    offen = _austragen_liste(roh.get("austragen")) if austragen is None else austragen
    inhalt.update({"version": VERSION, "spaces": eintraege, "app": fuer_app(eintraege),
                   "gehirn": fuer_gehirn(eintraege)})
    if offen:
        inhalt["austragen"] = offen
    return json.dumps(inhalt, ensure_ascii=False, separators=(",", ":"))


def _schreiben(eintraege: List[Dict[str, Any]], roh: Dict[str, Any],
               austragen: Optional[List[Dict[str, str]]] = None) -> None:
    pfad = datei()
    text = _text(roh, eintraege, austragen)
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Die Liste der eigenen Spaces ist zu groß.")
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name(pfad.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as ziel:
            ziel.write(text)
            ziel.flush()
            os.fsync(ziel.fileno())   # erst auf den Datentraeger, dann ersetzen
        for versuch in range(ERSETZEN_VERSUCHE):
            try:
                os.replace(tmp, pfad)
                return
            except PermissionError:
                if versuch == ERSETZEN_VERSUCHE - 1:
                    raise
                _pause()
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _sicherung_pfad(pfad: Path) -> Path:
    """Erster freier Name: ``.kaputt``, ``.kaputt.1``, ``.kaputt.2`` ... (nie eine vorhandene Sicherung)."""
    ziel = pfad.with_name(pfad.name + ".kaputt")
    n = 0
    while ziel.exists():
        n += 1
        ziel = pfad.with_name("%s.kaputt.%d" % (pfad.name, n))
    return ziel


def _aenderbar(sichern: bool = True) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Eintraege und oberste Ebene fuer ein Aendern, aus genau einem Lesen der Datei (unter ``_sperre``).

    Fehlt die Datei oder ist sie leer: ``([], {})``. Ein Lesefehler bricht ab (``OSError``). Ist sie kein JSON, laesst
    sich nicht sagen, was in ``austragen`` stand: ``ValueError``, es wird nichts geschrieben (die Datei bleibt, wie sie
    ist). Ist sie JSON, aber ohne gueltige Liste ``spaces``, wird sie gesichert (``.kaputt``; scheitert das, bricht das
    Aendern ab) und ein Aendern beginnt ohne Eintraege, behaelt aber ``austragen`` und die fremden Schluessel. Mit
    ``sichern=False`` ist auch das ein ``ValueError``.

    Danach steht ``vergeben_datei`` sicher (beim ersten Mal aus dieser Datei gefuellt); geht das nicht, bricht das
    Aendern ab. Fehlt die Datei der Kennungen und ist diese Datei kaputt, ebenso: sonst fehlten Kennungen fuer immer."""
    pfad = datei()
    try:
        text = pfad.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    except UnicodeDecodeError:
        raise ValueError("Die Zusatzdatei der Custom Spaces ist kein lesbarer Text; geschrieben wird nichts.") from None
    if not text.strip():
        eintraege: List[Dict[str, Any]] = []
        roh: Dict[str, Any] = {}
        heil = True
    else:
        try:
            gelesen = json.loads(text)
        except ValueError:
            raise ValueError("Die Zusatzdatei der Custom Spaces ist kein JSON; geschrieben wird nichts.") from None
        heil = isinstance(gelesen, dict) and isinstance(gelesen.get("spaces"), list)
        if heil:
            roh = gelesen
            eintraege = [e for e in gelesen["spaces"] if isinstance(e, dict)]
        else:
            if not sichern:
                raise ValueError("Die Zusatzdatei der Custom Spaces hat keinen gueltigen Inhalt.")
            shutil.copyfile(pfad, _sicherung_pfad(pfad))
            roh = {k: v for k, v in gelesen.items() if k != "spaces"} if isinstance(gelesen, dict) else {}
            eintraege = []
    if not vergeben_datei().exists():
        if not heil:
            raise ValueError("Die Datei der vergebenen Kennungen fehlt und die Zusatzdatei ist kaputt; "
                             "geschrieben wird nichts.")
        _vergeben_anlegen(roh, eintraege)
    return eintraege, roh


# --- Vergebene Kennungen: eigene Datei, nur anhaengen -------------------------------------------------

def vergeben_datei() -> Path:
    """``custom-spaces-vergeben.jsonl`` neben der Zusatzdatei: je Zeile ``{"kennung", "org"}``, nur angehaengt."""
    pfad = datei()
    return pfad.with_name(pfad.stem + "-vergeben.jsonl")


def _zeile(kennung: str, org: str) -> str:
    return json.dumps({"kennung": kennung, "org": org}, ensure_ascii=False, separators=(",", ":")) + "\n"


def _vergeben_lesen() -> Dict[str, str]:
    """Streng: jede Zeile ein Objekt mit gueltiger Kennung und Marke, die Datei endet mit einem Zeilenende; sonst
    ``ValueError`` (ein Lesefehler ``OSError``). Kommt eine Kennung mehrfach vor, gilt die erste Zeile."""
    text = vergeben_datei().read_text(encoding="utf-8")
    if text and not text.endswith("\n"):
        raise ValueError("Die letzte Zeile der vergebenen Kennungen ist unvollstaendig.")
    karte: Dict[str, str] = {}
    for zeile in text.splitlines():
        punkt = json.loads(zeile)
        kennung = punkt.get("kennung") if isinstance(punkt, dict) else None
        org = punkt.get("org") if isinstance(punkt, dict) else None
        if not (isinstance(kennung, str) and space_form.KENNUNG_STRENG.fullmatch(kennung)
                and isinstance(org, str) and ORG.fullmatch(org)):
            raise ValueError("Eine Zeile der vergebenen Kennungen ist ungueltig.")
        karte.setdefault(kennung, org)
    return karte


def _vergeben_anlegen(roh: Dict[str, Any], eintraege: List[Dict[str, Any]]) -> None:
    """Legt ``vergeben_datei`` einmal an, gefuellt aus dem alten Schluessel ``vergeben`` (Fix-Runde 1), den Eintraegen
    und den offenen Austragungen (in dieser Reihenfolge; die erste Marke gilt). Nur unter ``_sperre``; danach wird die
    Datei nie mehr neu geschrieben, nur angehaengt."""
    karte: Dict[str, str] = {}
    alt = roh.get("vergeben")
    for kennung, org in (alt.items() if isinstance(alt, dict) else ()):
        if (isinstance(kennung, str) and space_form.KENNUNG_STRENG.fullmatch(kennung)
                and isinstance(org, str) and ORG.fullmatch(org)):
            karte.setdefault(kennung, org)
    for e in eintraege:
        kennung, org = e.get("kennung"), org_von(e)
        if isinstance(kennung, str) and space_form.KENNUNG_STRENG.fullmatch(kennung) and org is not None:
            karte.setdefault(kennung, org)
    for punkt in _austragen_liste(roh.get("austragen")):
        karte.setdefault(punkt["kennung"], punkt["org"])
    ziel = vergeben_datei()
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as datei_:
            datei_.write("".join(_zeile(k, o) for k, o in karte.items()))
            datei_.flush()
            os.fsync(datei_.fileno())
        if ziel.exists():   # nie ueberschreiben
            raise FileExistsError(str(ziel.name))
        os.replace(tmp, ziel)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _vergeben_sichern(kennung: str, org: str) -> None:
    """Haengt ``(kennung, org)`` an, wenn die Kennung noch keiner Marke gehoert (unter ``_sperre``; die Datei steht
    schon, siehe ``_aenderbar``). Ein Lese- oder Schreibfehler wird weitergereicht: ohne Zeile kein Eintrag."""
    if not space_form.KENNUNG_STRENG.fullmatch(kennung) or not ORG.fullmatch(org):
        return
    if kennung in _vergeben_lesen():
        return
    with open(vergeben_datei(), "a", encoding="utf-8") as datei_:
        datei_.write(_zeile(kennung, org))
        datei_.flush()
        os.fsync(datei_.fileno())


def vergeben() -> Dict[str, str]:
    """Kennung -> Marke, der die Kennung fuer immer gehoert (die erste Zeile je Kennung in ``vergeben_datei``). Gibt
    es die Datei noch nicht, wird sie einmal aus der Zusatzdatei gefuellt. Ein Lesefehler (``OSError``) oder eine
    ungueltige Zeile (``ValueError``) wird weitergereicht: ohne diese Liste darf niemand eine Kennung uebernehmen."""
    with _sperre:
        if not vergeben_datei().exists():
            _aenderbar(sichern=False)   # legt sie einmal an (aus der Zusatzdatei; ist die kaputt: ValueError)
        return _vergeben_lesen()


def _url_ohne_zugangsdaten(url: Any) -> None:
    """Eine Adresse mit Benutzerteil (``user:pass@host``) gehoert nicht in die Zusatzdatei."""
    if not isinstance(url, str) or not url:
        return
    try:
        teile = urllib.parse.urlsplit(url)
        zugangsdaten = "@" in teile.netloc or teile.username is not None or teile.password is not None
    except ValueError:
        zugangsdaten = True   # nicht zu zerlegen: lieber nicht schreiben
    if zugangsdaten:
        raise ValueError("Ein Geheimnis gehoert nicht in die Zusatzdatei (Adresse mit Zugangsdaten).")


def _gescheiterte_kappen(eintraege: List[Dict[str, Any]], behalten: str) -> None:
    """Haelt die Zahl der gescheiterten Eintraege unter ``MAX_GESCHEITERT``: die mit der aeltesten ``zeit`` gehen
    zuerst. Nie weg: laufende und in Arbeit stehende Eintraege, einer mit ``aufraeumen_offen`` (sein Container kann
    noch stehen) und der Eintrag ``behalten``."""
    gescheitert = [e for e in eintraege if e.get("zustand") == "gescheitert"]
    ueberzaehlig = len(gescheitert) - MAX_GESCHEITERT
    if ueberzaehlig <= 0:
        return

    def alter(e: Dict[str, Any]) -> float:
        zeit = e.get("zeit")
        return float(zeit) if isinstance(zeit, (int, float)) and not isinstance(zeit, bool) else 0.0

    kandidaten = sorted((e for e in gescheitert if not e.get("aufraeumen_offen") and e.get("kennung") != behalten),
                        key=alter)
    for e in kandidaten[:ueberzaehlig]:
        eintraege.remove(e)


def setzen(kennung: str, **felder: Any) -> Dict[str, Any]:
    """Legt einen Eintrag an oder ergaenzt ihn. Gibt den Eintrag zurueck."""
    for name in felder:
        if any(teil in name.lower() for teil in GEHEIMNIS_FELDER):
            raise ValueError("Ein Geheimnis gehoert nicht in die Zusatzdatei (Feld %r)." % name)
    # Auch verschachtelte Schluessel dieser Felder: ein Geheimnis wird abgelehnt.
    for name in ("agent", "anbindung", "gehirn_stand"):
        if _agent_geheimnis(felder.get(name)):
            raise ValueError("Ein Geheimnis gehoert nicht in die Zusatzdatei (Feld %r)." % name)
    nachholen = felder.get("nachholen")
    if isinstance(nachholen, dict) and (_agent_geheimnis(nachholen.get("agent"))
                                        or _geheimnis_im_baum({k: v for k, v in nachholen.items() if k != "agent"})):
        raise ValueError("Ein Geheimnis gehoert nicht in die Zusatzdatei (Feld 'nachholen').")
    _url_ohne_zugangsdaten(felder.get("url"))
    zustand = felder.get("zustand")
    if zustand is not None and zustand not in ZUSTAENDE:
        raise ValueError("Unbekannter Zustand %r." % (zustand,))
    for name, grenze in (("satz", SATZ_MAX), ("titel", TITEL_MAX)):
        if isinstance(felder.get(name), str):
            felder[name] = felder[name][:grenze]
    with _sperre:
        eintraege, roh = _aenderbar()
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
        neu = vorhanden is None
        if vorhanden is None:
            vorhanden = {"kennung": kennung}
            eintraege.append(vorhanden)
        vorhanden.update(felder)
        org = org_von(vorhanden)
        if (neu or "org" in felder) and org is not None:
            _vergeben_sichern(kennung, org)   # zuerst die Zeile: ohne sie kein Eintrag
        if "vertrag" in felder and felder["vertrag"] is None:
            vorhanden.pop("vertrag", None)     # ungueltig oder fehlend: kein Feld, auch kein altes
        if "agent" in felder and felder["agent"] is None:
            vorhanden.pop("agent", None)       # ohne Agent: kein Feld, auch kein altes
        if "gehirn_stand" in felder and felder["gehirn_stand"] is None:
            vorhanden.pop("gehirn_stand", None)
        if "nachholen" in felder and felder["nachholen"] is None:
            vorhanden.pop("nachholen", None)
        if "bereich_offen" in felder and not felder["bereich_offen"]:
            vorhanden.pop("bereich_offen", None)
        for e in eintraege:
            if e.get("zustand") != "laeuft":
                # Ein Vertrag gilt nur fuer einen laufenden Space; ein alter frisst sonst das Budget der Datei.
                e.pop("vertrag", None)
                e.pop("agent", None)   # gleiche Regel: der Agent-Teil gilt nur fuer einen laufenden Space
                e.pop("gehirn_stand", None)   # ebenso der Stand des Gehirns; ``anbindung`` bleibt (OpenFang)
                e.pop("nachholen", None)   # nachgeholt wird nur fuer einen laufenden Space
                e.pop("bereich_offen", None)   # ebenso das Eintragen in die Bereiche der Marke
        _gescheiterte_kappen(eintraege, kennung)
        _schreiben(eintraege, roh)
        return dict(vorhanden)


def passt(kennung: str, **felder: Any) -> bool:
    """Bliebe die Datei mit diesen Feldern im Eintrag ``kennung`` unter ``MAX_BYTES``? Schreibt nichts; eine
    nicht lesbare Datei gilt als passend (``setzen`` sagt dann selbst, was nicht geht)."""
    try:
        with _sperre:
            eintraege, roh = _aenderbar(sichern=False)
            vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
            if vorhanden is None:
                vorhanden = {"kennung": kennung}
                eintraege.append(vorhanden)
            vorhanden.update({k: v for k, v in felder.items() if v is not None})
            return len(_text(roh, eintraege).encode("utf-8")) <= MAX_BYTES
    except (OSError, ValueError, TypeError):
        return True


def loeschen(kennung: str) -> bool:
    """Entfernt den Eintrag; ``False``, wenn es ihn nicht gab."""
    with _sperre:
        eintraege, roh = _aenderbar()
        rest = [e for e in eintraege if e.get("kennung") != kennung]
        if len(rest) == len(eintraege):
            return False
        _schreiben(rest, roh)
        return True


# --- Offene Austragungen: Bereiche entfernter Spaces, die der Zugangsdienst noch hat ------------

def austragen_offen() -> List[Dict[str, str]]:
    """Die offenen Austragungen (``{"org", "kennung"}``); eine fehlende oder leere Datei ergibt ``[]``. Ein Lesefehler
    (``OSError``) oder ungueltiger Inhalt (``ValueError``) wird weitergereicht, nie still zu ``[]``."""
    with _sperre:
        _eintraege, roh = _aenderbar(sichern=False)
        return _austragen_liste(roh.get("austragen"))


def _austragen_aendern(org: str, kennung: str, dazu: bool) -> None:
    with _sperre:
        eintraege, roh = _aenderbar()
        vorher = _austragen_liste(roh.get("austragen"))
        offen = [p for p in vorher if p != {"org": org, "kennung": kennung}]
        if dazu:
            offen.append({"org": org, "kennung": kennung})
        if offen == vorher:
            return
        _schreiben(eintraege, roh, offen)


def austragen_vormerken(org: str, kennung: str) -> None:
    """Merkt vor, dass der Bereich ``kennung`` (Kennung des Space, nicht die der App) noch aus der Marke ``org``
    ausgetragen werden muss. Ein ungueltiger Wert wird abgelehnt (``ValueError``)."""
    if not ORG.fullmatch(org or "") or not space_form.KENNUNG_STRENG.fullmatch(kennung or ""):
        raise ValueError("Ungueltige Marke oder Kennung fuer das Austragen.")
    _austragen_aendern(org, kennung, True)


def austragen_erledigt(org: str, kennung: str) -> None:
    """Nimmt die offene Austragung ``(org, kennung)`` weg (gab es sie nicht, aendert sich nichts am Inhalt)."""
    _austragen_aendern(org, kennung, False)
