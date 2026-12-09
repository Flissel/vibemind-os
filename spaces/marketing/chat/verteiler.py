"""Verteiler des gemeinsamen Chats (Stufe 1): nimmt eine Bitte an und legt sie ueber `anlegen` an.

`anlegen` ist die Funktion, die eine Zeile in `marketing.chat_bitten` anlegt (in der API `chat_bitte_anlegen`);
sie bekommt genau die acht Felder unten und antwortet mit `id` und gegebenenfalls `weitergereicht`. Der Verteiler
selbst kennt weder Datenbank noch Netz. Die Firma kommt immer vom Aufrufer (Server), nie aus der Nachricht.
Ablehnungen tragen in `grund` einen Schluessel, zu dem die Oberflaeche ihren Text hat.
"""
from __future__ import annotations

from typing import Callable

from spaces.marketing.chat.bereiche import BEREICHE, BezugFehler, bezug_pruefen

NACHRICHT_MAX = 2000
# Saetze zu den Ablehnungen einer Uebergabe (Abgelehnt.grund); die API (chat_bitten.UEBERGABE_ABGELEHNT) und der
# Werkzeug-Server (Vorpruefung vor der Anmeldung des Schreibens) nehmen beide diese eine Liste.
UEBERGABE_SAETZE = {
    "f_leer": "Ohne Text gibt es keine Übergabe",
    "f_zu_lang": f"Die Bitte ist zu lang (höchstens {NACHRICHT_MAX} Zeichen)",
    "f_befehl": "Befehle mit / gibt es bei einer Übergabe nicht",
    "f_bezug": "Der Bezug der Übergabe ist ungültig",
    "f_ziel": "Dorthin kann diese Runde nicht übergeben",
    "f_weiter": "Aus einer Übergabe wird nicht weiter übergeben",
}


class Abgelehnt(ValueError):
    """Bitte nicht angenommen; `grund` ist der Schluessel fuer den Text der Oberflaeche."""

    def __init__(self, grund: str):
        super().__init__(grund)
        self.grund = grund


def _nachricht_sauber(nachricht: object) -> str:
    if not isinstance(nachricht, str):
        return ""
    return nachricht.replace("\r\n", "\n").replace("\r", "\n").strip()


def annehmen(anlegen: Callable[[dict], dict], firma: str, bezug: object, nachricht: str, quelle: str = "leiste",
             anhaenge: tuple = (), eltern: str | None = None, fremdtext: bool = False) -> str:
    """Bitte pruefen und anlegen; gibt die Kennung der Runde zurueck (`weitergereicht` oder "bitte:<id>").

    `anhaenge` nimmt Stufe 1 noch nicht entgegen (Dateien kommen in Stufe 2); sie werden nicht weitergegeben.
    """
    text = _nachricht_sauber(nachricht)
    if not text:
        raise Abgelehnt("f_leer")
    if len(text) > NACHRICHT_MAX:
        raise Abgelehnt("f_zu_lang")
    if text.startswith("/"):
        raise Abgelehnt("f_befehl")
    try:
        geprueft = bezug_pruefen(bezug)
    except BezugFehler as e:
        raise Abgelehnt("f_bezug") from e
    bereich = geprueft["bereich"]
    antwort = anlegen({
        "mandant": firma,
        "bereich": bereich,
        "bezug": geprueft,
        "quelle": quelle,
        "nachricht": text,
        "eltern": eltern,
        "ziel": "marke" if BEREICHE[bereich].platz == "marke" else "",
        "fremdtext": bool(fremdtext),
    })
    weitergereicht = antwort.get("weitergereicht")
    if weitergereicht:
        return str(weitergereicht)
    return "bitte:" + str(antwort["id"])


def uebergeben(anlegen: Callable[[dict], dict], eltern: dict, bereich: str, bitte: str) -> str:
    """Laufende Bitte `eltern` (id, bereich, quelle, fremdtext, mandant) gibt einen Wunsch an `bereich` weiter.

    Nie an `allgemein`, nie an den eigenen Bereich, nie an einen Bereich mit platz "marke" (Stufe 1: dort gilt die
    Nachricht als Worte des Betreibers, siehe bereiche.MARKE_HINWEIS), nie an einen Bereich ohne `uebergabe` (der
    Merkzettel: dorthin schlaegt nur `merkzettel_vorschlagen` vor), nie aus einer Runde, die selbst eine
    Uebergabe ist. Die Zielrunde erbt Firma und `fremdtext` und bekommt als Bezug nur den Bereich.
    """
    if not isinstance(bereich, str) or bereich not in BEREICHE or bereich == "allgemein" \
            or bereich == eltern.get("bereich") or BEREICHE[bereich].platz == "marke" \
            or not BEREICHE[bereich].uebergabe:
        raise Abgelehnt("f_ziel")
    if eltern.get("quelle") == "uebergabe":
        raise Abgelehnt("f_weiter")
    return annehmen(anlegen, eltern["mandant"], {"bereich": bereich}, bitte, quelle="uebergabe",
                    eltern="bitte:" + str(eltern["id"]), fremdtext=bool(eltern.get("fremdtext")))
