"""Die Person einer Marke als Figur im Film: wer sie ist, ob die Lippen-Laufzeit bereit ist und ihre Laeufe.

Nur mit ``WERKBANK_LIPPEN_URL`` (``lippen.adresse``) und wenn die Marke beim Anlegen des Laufs eine eigene Figur hatte
(der Hinweis ``EIGENE_FIGUR`` in den Vorgaben). Sonst fragt hier nichts nach, und der Film entsteht wie ohne sie.

Welche Person die Marke zeigen darf, steht allein in ihrem Video-Setup; es wird vor jeder Szene und vor dem
Zusammenfuegen frisch gelesen. Die erste Szene legt sie in ``person.json`` fest: Aendert sie sich danach oder ist sie
nicht mehr freigegeben, haelt der Lauf. Ein Lauf, der ohne sie begann, bleibt ohne sie.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from spaces.marketing.claw import video_setup
from spaces.marketing.workers import lippen, werkbank_arbeiter

from . import vorgaben
from .lauf import Lauf, LaufFehler

PERSON_DATEI = "person.json"
RAHMEN_FELDER = ("figur", "figur_ablage", "figur_fassung", "figur_art", "kennzeichen")  # ohne Name und Schild
_MERKMALE = ("figur", "figur_fassung", "figur_ausschnitt")

SATZ_SETUP = "Das Video-Setup der Marke ist gerade nicht lesbar. Der Lauf wartet und lässt sich später fortsetzen."
SATZ_PERSON = ("Der Clip der Figur lässt sich gerade nicht holen oder nicht vorbereiten. Der Lauf wartet und lässt "
               "sich später fortsetzen.")
SATZ_GEAENDERT = ("Die Figur der Marke hat sich seit Beginn des Laufs geändert oder ist nicht mehr freigegeben. Bitte "
                  "einen neuen Lauf anlegen.")
SATZ_LIPPEN = ("Die Lippen-Bewegung für die Figur der Marke läuft gerade nicht. Der Lauf wartet vor dem Sprechen und "
               "lässt sich später fortsetzen.")


@dataclass
class Personen:
    """``felder(mandant)``: ``{}`` ohne Person, mit ``grund``, wenn sie nicht bereit ist, sonst die Felder aus
    ``lippen.figur_felder`` und ``figur_ausschnitt``. ``laeuft()``: antwortet die Laufzeit? ``laeufe(felder)``: ein
    ``lippen.Lippen`` fuer eine Szene."""

    felder: Callable[[str], dict]
    laeuft: Callable[[], bool]
    laeufe: Callable[[dict], lippen.Lippen]

    @classmethod
    def echt(cls) -> Personen:
        # _lippen_fuer ist privat im Arbeiter; Adresse, Ablage und Obergrenze sollen hier dieselben sein
        return cls(felder=_felder, laeuft=werkbank_arbeiter.lippen_laufzeit_bereit,
                   laeufe=werkbank_arbeiter._lippen_fuer)


def _felder(mandant: str) -> dict:
    setup = vorgaben._setup_holen(mandant)              # laedt auch die Umgebung der Marketing-API
    werte = video_setup.werte({"setup": setup})
    if video_setup.SETUP_NICHT_LESBAR in werte.hinweise:
        raise LaufFehler(SATZ_SETUP)
    if werte.figur is None or werte.figur_art != "person":
        return {}
    zugang = os.environ.get("MARKETING_BILD_URL", ""), os.environ.get("MARKETING_BILD_KEY", "")
    felder = lippen.figur_felder(werte, lambda kennung, bild: video_setup.figur_bild_holen(*zugang, kennung, bild),
                                 lambda kennung: video_setup.figur_clip_holen(*zugang, kennung))
    return felder | {"figur_ausschnitt": werte.figur_ausschnitt}


def person_des_laufs(lauf: Lauf, personen: Personen) -> dict:
    """Die Felder der Person fuer den naechsten Schritt, ``{}`` ohne Person; ``LaufFehler``, wenn der Lauf warten muss
    oder so nicht weitergeht."""
    gemerkt = lauf.lesen_json(PERSON_DATEI)
    if gemerkt is None:
        ohne_sie_begonnen = any(szene["clip"] is not None for szene in lauf.stand()["szenen"])
        eigene_figur = vorgaben.EIGENE_FIGUR in vorgaben.vorgaben(lauf)["hinweise"]
        if lippen.adresse() is None or not eigene_figur or ohne_sie_begonnen:
            return {}
    felder = personen.felder(lauf.daten.mandant)
    if "grund" in felder:
        raise LaufFehler(SATZ_PERSON)
    merkmale = {name: felder[name] for name in _MERKMALE} if felder else {}
    if gemerkt is not None and merkmale != {name: gemerkt.get(name) for name in _MERKMALE}:
        raise LaufFehler(SATZ_GEAENDERT)
    if gemerkt is None and felder:
        lauf.schreiben_json(PERSON_DATEI, merkmale)
    return felder


def lippen_bereit(lauf: Lauf, personen: Personen, jetzt: datetime) -> bool:
    """Darf jetzt gesprochen werden? Nicht ohne Laufzeit und nicht in der Pause nach ``pause_merken``."""
    pause = (lauf.lesen_json(PERSON_DATEI) or {}).get("pause_bis")
    if pause is not None and jetzt < datetime.fromisoformat(pause):
        return False
    return lippen.adresse() is not None and personen.laeuft()


def pause_merken(lauf: Lauf, jetzt: datetime) -> None:
    """Nach einem Zeitlimit rechnet die Laufzeit vielleicht noch: Bis ihre Sperre verfaellt, wird nichts gesprochen,
    was danach nur stillstaende."""
    bis = jetzt + timedelta(seconds=lippen.SPERRE_S)
    lauf.schreiben_json(PERSON_DATEI, (lauf.lesen_json(PERSON_DATEI) or {}) | {"pause_bis": bis.isoformat()})
