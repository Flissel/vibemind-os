"""Das Werkbuch: was fruehere Laeufe einer Marke gelehrt haben, eine Datei je Marke in der Skill-Ablage.

``<Ablage>/werkbuch/<marke>.jsonl``, eine Zeile je Eintrag, nur angehaengt, in ASCII-sicherem JSON. Hinein kommen der
letzte Befund eines Laufs (``eintragen``, das macht das Programm) und das Wort des Betreibers (``urteil``). Die Regie
liest die neuesten Eintraege in ``texte.auftrag_lesen``.

Der Eintrag eines Bildfilms traegt zusaetzlich ``machart``. Ein Folienfilm bekommt ihn nie zu lesen, sonst aenderte
jeder Bildfilm der Marke, was die Regie der naechsten Folienfilme liest; ein Bildfilm liest alle.

Eintraege einer ``art``, die dieses Modul nicht kennt, ueberliest ``lesen``: Spaetere Quellen bringen eigene mit.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

# privat in messen.py; dieselbe Saeuberung fuer fremden Text wie im Katalog und in der Zuordnung
from spaces.video.regie.katalog.messen import _sauber
from spaces.video.regie.skills.ablage import ablage, werkbuch_ordner
from spaces.video.regie.skills.grenzen import MANDANT

from .lauf import FERTIG, WARTEN_S, ZUSAMMENFUEGEN, Lauf, LaufFehler, sperre
from .vorgaben import KEINE_ABLAGE, vorgaben

LAUF, URTEIL = "lauf", "urteil"
BILD = "bild"               # so heisst die Machart des Bildfilms
SATZ_MAX = 200
SAETZE_MAX = 3              # so viele Saetze haben offen und lehren, hier und im Befund
URTEIL_MAX = 500

NICHT_LESBAR = "Das Werkbuch der Marke ist nicht lesbar."
NICHT_GESCHRIEBEN = "Das Werkbuch der Marke ließ sich nicht schreiben."
BELEGT = "In das Werkbuch der Marke wird gerade geschrieben."

# Alle Felder eines Eintrags, in dieser Reihenfolge, mit den Typen, die ``lesen`` gelten laesst
FELDER: dict[str, tuple[type, ...]] = {
    "art": (str,), "zeit": (str,), "lauf": (str,), "skill": (str, type(None)), "probe": (bool,),
    "konzept": (str, type(None)), "skill_urteil": (str, type(None)), "aussehen": (str, type(None)),
    "offen": (list,), "lehren": (list,), "urteil": (str, type(None))}


# --- Schreiben -----------------------------------------------------------------------------------------------------


def eintragen(lauf: Lauf) -> bool:
    """Traegt den letzten Befund ein, mit den Lehren aller Befunde, einmal je Lauf. ``False``, wenn nichts dazukam:
    keine Ablage, noch ein Befund faellig, schon eingetragen, oder das Werkbuch liess sich nicht lesen oder schreiben.
    Das Letzte steht im Protokoll und haelt den Lauf nicht auf."""
    wurzel = ablage()
    if wurzel is None or lauf.schritt() not in (ZUSAMMENFUEGEN, FERTIG):
        return False
    befunde = lauf.stand()["befunde"]
    befund = befunde[-1]
    lehren = [satz for frueher in befunde[::-1] for satz in frueher["lehren"]]      # die des letzten zuerst
    eintrag = _eintrag(lauf, LAUF, konzept=befund["konzept"], skill_urteil=befund["skill"],
                       aussehen=befund["aussehen"], offen=_saetze(befund["offen"]), lehren=_saetze(lehren))
    try:
        return _anhaengen(wurzel, lauf.daten.mandant, eintrag)
    except LaufFehler:
        lauf.protokoll("werkbuch_nicht_geschrieben")
        return False


def urteil(lauf: Lauf, text: str) -> None:
    """Das Wort des Betreibers zu einem Lauf, auch zu einem angehaltenen und auch mehrmals. ``LaufFehler`` mit einem
    Satz, wenn es nicht ins Werkbuch kommt."""
    wort = _sauber(text, None)
    if not 1 <= len(wort) <= URTEIL_MAX:
        raise LaufFehler(f"Ein Urteil hat 1 bis {URTEIL_MAX} Zeichen.")
    wurzel = ablage()
    if wurzel is None:
        raise LaufFehler(KEINE_ABLAGE)
    _anhaengen(wurzel, lauf.daten.mandant, _eintrag(lauf, URTEIL, urteil=wort))


def _saetze(saetze: list[str]) -> list[str]:
    """Die ersten ``SAETZE_MAX`` verschiedenen Saetze, gesaeubert."""
    return list(dict.fromkeys(_sauber(satz, SATZ_MAX) for satz in saetze))[:SAETZE_MAX]


def _eintrag(lauf: Lauf, art: str, **felder: object) -> dict:
    daten = vorgaben(lauf)
    leer: dict = dict.fromkeys(FELDER) | {"offen": [], "lehren": []}
    return leer | {"art": art, "zeit": datetime.now().astimezone().isoformat(timespec="seconds"),
                   "lauf": lauf.kennung, "skill": None if daten["skill"] is None else daten["skill"]["name"],
                   "probe": daten["probe"]} | felder | ({"machart": BILD} if lauf.daten.machart == BILD else {})


def _anhaengen(wurzel: Path, mandant: str, eintrag: dict) -> bool:
    """Haengt den Eintrag als eine Zeile an; ``False``, wenn der Lauf seinen Eintrag schon hat."""
    datei = _datei(wurzel, mandant)
    try:
        datei.parent.mkdir(exist_ok=True)
    except OSError as ausnahme:
        raise LaufFehler(NICHT_GESCHRIEBEN) from ausnahme
    with sperre(datei.with_suffix(".sperre"), BELEGT, warten_s=WARTEN_S):
        roh = _roh(datei)
        if eintrag["art"] == LAUF and any(alt["art"] == LAUF and alt["lauf"] == eintrag["lauf"]
                                          for alt in _eintraege(roh)):
            return False
        zeile = json.dumps(eintrag).encode("ascii") + b"\n"
        if roh and not roh.endswith(b"\n"):     # Rest eines abgebrochenen Schreibens: Er bleibt eine Zeile fuer sich
            zeile = b"\n" + zeile
        try:
            with datei.open("ab") as strom:
                strom.write(zeile)
        except OSError as ausnahme:
            raise LaufFehler(NICHT_GESCHRIEBEN) from ausnahme
    return True


# --- Lesen ---------------------------------------------------------------------------------------------------------


def lesen(mandant: str, skill: str | None, hoechstens: int = 8, *, machart: str = "folien") -> list[dict]:
    """Die neuesten Eintraege dieser Marke zu diesem Skill oder ohne Skill, neueste zuerst; leer ohne Ablage oder
    Werkbuch. Die aus Bildfilmen gibt es nur fuer ``machart`` ``bild``, sonst zaehlen sie auch nicht mit. Laesst sich
    die Datei nicht lesen, ``LaufFehler``."""
    wurzel = ablage()
    if wurzel is None:
        return []
    passend = [eintrag for eintrag in _eintraege(_roh(_datei(wurzel, mandant)))
               if eintrag["skill"] in (None, skill) and (machart == BILD or eintrag.get("machart") != BILD)]
    return passend[::-1][:hoechstens]


def _datei(wurzel: Path, mandant: str) -> Path:
    if not MANDANT.fullmatch(mandant):
        raise LaufFehler("Die Marke des Werkbuchs ist keine gültige Kennung.")
    return werkbuch_ordner(wurzel) / f"{mandant}.jsonl"


def _roh(datei: Path) -> bytes:
    try:
        return datei.read_bytes()
    except FileNotFoundError:
        return b""
    except OSError as ausnahme:
        raise LaufFehler(NICHT_LESBAR) from ausnahme


def _eintraege(roh: bytes) -> list[dict]:
    """Die Eintraege in der Reihenfolge der Datei; kaputte Zeilen und unbekannte Arten fehlen."""
    eintraege = []
    for zeile in roh.split(b"\n"):
        try:
            eintrag = json.loads(zeile)
        except (ValueError, RecursionError):        # ValueError: kein JSON, oder kein UTF-8
            continue
        if _gueltig(eintrag):
            eintraege.append(eintrag)
    return eintraege


def _gueltig(eintrag: object) -> bool:
    return (isinstance(eintrag, dict) and eintrag.get("art") in (LAUF, URTEIL)
            and all(feld in eintrag and isinstance(eintrag[feld], typen) for feld, typen in FELDER.items())
            and all(isinstance(satz, str) for satz in (*eintrag["offen"], *eintrag["lehren"])))
