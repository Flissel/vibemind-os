"""Zusatzdatei der Custom Spaces und ihre drei festen Plaetze.

Die Datei (``CODING_CUSTOM_DATEI``, Vorgabe ``%LOCALAPPDATA%\\VibeMind\\custom-spaces.json``) ist ein
JSON-Objekt ``{"version": 1, "spaces": [...], "app": [...]}``: ``spaces`` haelt die vollen Eintraege des
Dienstes, ``app`` die Liste fuer die Huelle (``fuer_app``: nur laufende Spaces mit Adresse). Ein Eintrag
hat ``kennung``, ``titel``, ``auftrag``, ``port``, ``url``, ``marke``, ``zustand``, ``satz``, ``zeit``,
``neue_fassung`` (``wird_befoerdert`` oder ``wird_gestartet``, solange eine neue Fassung eines laufenden
Space in Arbeit ist; sonst leer) und ``aufraeumen_offen`` (True, solange ein Container noch stehen kann,
obwohl der Eintrag nicht ``laeuft``). Ein Geheimnis steht nie in der Datei; ``setzen`` lehnt solche
Feldnamen ab.

Es gibt genau drei Plaetze (Ports 6201 bis 6203). Ein gescheiterter Eintrag belegt keinen Platz, ausser
mit ``aufraeumen_offen``; "Space entfernen" auf ihm raeumt auf und gibt den Platz frei.
Jedes Lesen-Aendern-Schreiben laeuft unter einer Modul-Sperre; geschrieben wird atomar ueber eine
``.tmp``-Datei und ``os.replace``. Die Zeit setzt der Aufrufer (Feld ``zeit``), nicht dieses Modul.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

PORTS = (6201, 6202, 6203)
ZUSTAENDE = ("wird_befoerdert", "laeuft", "gescheitert", "wird_entfernt")
VERSION = 1
GEHEIMNIS_FELDER = ("token", "passwort", "password", "secret", "schluessel")
# Icon und Farbe kommen fest aus dem Platz.
PLATZ_AUSSEHEN = {
    6201: ("◆", "#7c3aed"),
    6202: ("●", "#0891b2"),
    6203: ("▲", "#c2410c"),
}
_WAHR = ("1", "true", "ja", "an")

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
              if e.get("zustand") != "gescheitert" or e.get("aufraeumen_offen")}
    for port in PORTS:
        if port not in belegt:
            return port
    return None


def fuer_app(eintraege: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Liste fuer die Huelle: nur laufende Eintraege mit Adresse."""
    liste: List[Dict[str, str]] = []
    for e in eintraege:
        if e.get("zustand") != "laeuft" or not e.get("url"):
            continue
        kennung = str(e.get("kennung", ""))
        icon, farbe = PLATZ_AUSSEHEN.get(e.get("port"), ("◆", "#7c3aed"))  # type: ignore[arg-type]
        liste.append({
            "id": app_id(kennung),
            "label": str(e.get("titel") or kennung),
            "icon": icon,
            "color": farbe,
            "url": str(e["url"]),
        })
    return liste


def _schreiben(eintraege: List[Dict[str, Any]]) -> None:
    pfad = datei()
    pfad.parent.mkdir(parents=True, exist_ok=True)
    inhalt = {"version": VERSION, "spaces": eintraege, "app": fuer_app(eintraege)}
    tmp = pfad.with_name(pfad.name + ".tmp")
    tmp.write_text(json.dumps(inhalt, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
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


def _aenderbar() -> List[Dict[str, Any]]:
    """Eintraege fuer ein Aendern. Ein Lesefehler bricht ab (``OSError``). Nur gelesener, ungueltiger
    Inhalt wird vorher gesichert; scheitert die Sicherung, bricht das Aendern ebenfalls ab."""
    eintraege = _lesen_roh()
    if eintraege is not None:
        return eintraege
    pfad = datei()
    if pfad.read_bytes().strip():
        shutil.copyfile(pfad, _sicherung_pfad(pfad))
    return []


def setzen(kennung: str, **felder: Any) -> Dict[str, Any]:
    """Legt einen Eintrag an oder ergaenzt ihn. Gibt den Eintrag zurueck."""
    for name in felder:
        if name.lower() in GEHEIMNIS_FELDER:
            raise ValueError("Ein Geheimnis gehoert nicht in die Zusatzdatei (Feld %r)." % name)
    zustand = felder.get("zustand")
    if zustand is not None and zustand not in ZUSTAENDE:
        raise ValueError("Unbekannter Zustand %r." % (zustand,))
    with _sperre:
        eintraege = _aenderbar()
        vorhanden = next((e for e in eintraege if e.get("kennung") == kennung), None)
        if vorhanden is None:
            vorhanden = {"kennung": kennung}
            eintraege.append(vorhanden)
        vorhanden.update(felder)
        _schreiben(eintraege)
        return dict(vorhanden)


def loeschen(kennung: str) -> bool:
    """Entfernt den Eintrag; ``False``, wenn es ihn nicht gab."""
    with _sperre:
        eintraege = _aenderbar()
        rest = [e for e in eintraege if e.get("kennung") != kennung]
        if len(rest) == len(eintraege):
            return False
        _schreiben(rest)
        return True
