"""Das Quellenblatt eines Laufs mit Fachquellen: ``quellenblatt.md`` fuer die Fachperson, nie fuer das Modell.

Es zeigt je Szene jeden Satz, jeden Text im Bild und das Motiv jedes erzeugten Bildes oder Clips, im Bildfilm das Bild
aus dem Bestand, darunter die Belege, jede Zeile mit einem leeren Feld zum Abzeichnen. Welcher Satz zu welchem Beleg
gehoert, steht nicht in den Daten; darum sind es zwei Tabellen.

Alles aus Quellen, Register und Modell ist fremder Text. Er steht nur in Tabellenzellen und nur durch ``_zelle``: So
wird aus ihm nie eine Spalte, Zeile, Ueberschrift, ein Verweis oder HTML, und was unsichtbar waere, ist zu sehen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from spaces.marketing.claw.video_saetze import saetze

# privat in video_texte: dieselben Texte, in denen auch die Zahlenregel sucht
from spaces.marketing.claw.video_texte import _bild_texte
from spaces.video.regie.skills.fachquelle import sichtbar

from . import bildfilm
from .aussagen import LUECKE, nach_nr
from .lauf import Lauf, LaufFehler
from .vorgaben import vorgaben

QUELLENBLATT = "quellenblatt.md"
NICHT_GESCHRIEBEN = "Das Quellenblatt ließ sich nicht schreiben."

_GEPRUEFT = ("Maschinell geprüft: Fundstelle und Wortlaut stehen in der genannten Quelle, die Zahlen einer Aussage "
             "auch. Sinn, Art, Einheiten und welcher Satz zu welchem Beleg gehört, prüft nur die Fachperson.")
_MUSTER = "Mustertexte, keine Prüfung möglich"
_OHNE_BELEG = "Diese Szene soll keine Sachaussage enthalten. Bitte prüfen."
_ARTEN = {"direkt": "steht so in der Quelle", "uebertrag": "**eigener Schluss**"}
_KOPF = {"titel": "Titel", "herausgeber": "Herausgeber", "jahr": "Jahr", "kennung": "Kennung", "adresse": "Adresse",
         "abgerufen_am": "Abgerufen am", "umfang": "Umfang"}
_ERZEUGT = {"bild": "Erzeugtes Bild", "clip": "Erzeugter Clip"}
_BELEG_SPALTEN = ("Nr", "Aussage", "Art", "Quelle", "Fundstelle", "Wortlaut", "Fachperson")


# --- Fremder Text --------------------------------------------------------------------------------------------------

_UMBRUCH = re.compile(r"[ \t]*(?:\r\n|[\r\n\t])[ \t]*")
# "&" nur vor einem Zeichenverweis, ":" und "." nur in Adressen, die mancher Leser von selbst verlinkt
_MARKDOWN = re.compile(r"&(?=#?\w+;)|[<>|\\`*_~$@\[\]]|:(?=//)|(?<=www)\.", re.IGNORECASE)
_VERWEISE = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "|": "&#124;"}      # wirken auch, wo ein Rueckstrich nicht reicht


def _zelle(text: object) -> str:
    """Fremder Text auf einer Zeile, der im Markdown genau so aussieht, wie er ist."""
    text = sichtbar(_UMBRUCH.sub(" ", str(text)))
    return _MARKDOWN.sub(lambda z: _VERWEISE.get(z[0]) or f"\\{z[0]}", text).strip()


def _zeile(*zellen: str) -> str:
    return f"| {' | '.join(zellen)} |"


def _tabelle(spalten: tuple[str, ...], zeilen: Iterable[tuple[str, ...]]) -> list[str]:
    """Die Zellen sind schon fertig: fremde durch ``_zelle``, eigene, wie sie sind."""
    return [_zeile(*spalten), _zeile(*["---"] * len(spalten)), *(_zeile(*zellen) for zellen in zeilen)]


# --- Abschnitte ----------------------------------------------------------------------------------------------------


def _quellen(quellen: list[dict[str, Any]]) -> list[str]:
    zeilen = ["## Quellen"]
    for platz, quelle in enumerate(quellen, 1):
        angaben = {"Name": quelle["name"]} | {name: quelle["kopf"][feld] for feld, name in _KOPF.items()} | {
            "Geprüft von": quelle["geprueft_von"], "Geprüft am": quelle["datum"], "Prüfsumme": quelle["pruefsumme"]}
        zeilen += ["", f"### Quelle {platz}", "",
                   *_tabelle(("Angabe", "Wert"), ((name, _zelle(wert)) for name, wert in angaben.items()))]
    return zeilen


def _belege(aussagen: list[dict[str, Any]]) -> list[str]:
    return _tabelle(_BELEG_SPALTEN, ((str(a["nr"]), _zelle(a["aussage"]), _ARTEN[a["art"]], _zelle(a["quelle"]),
                                      _zelle(a["fundstelle"]), _zelle(a["wortlaut"]), "") for a in aussagen))


def _folie(schritt: dict[str, Any]) -> list[tuple[str, str]]:
    """Was eine Folie zeigt: die Texte der Zahlenregel und was diese auslaesst, weil es dort keinen Beleg braucht. Das
    sind Dateiname und Zeilen des Codes, die ``video_code`` beim Annehmen in den Schritt geschrieben hat, und die
    Zeitmarke der Ausgaenge. Von einem Bild kennt das Blatt nur den Namen der Datei; ansehen muss es die Fachperson."""
    zeilen = [("Folie", text) for text in _bild_texte({"schritte": [schritt]})]
    if schritt["vorlage"] == "code":
        zeilen += [("Datei", schritt["datei"]),
                   *((f"Zeile {nr}", zeile) for nr, zeile in enumerate(schritt["zeilen"], schritt["ab_zeile"]))]
    elif schritt["vorlage"] == "bildschirm":
        zeilen.append(("Bild", schritt["datei"]))
    elif schritt["vorlage"] == "ausgaenge" and schritt.get("zurueck_bei"):
        zeilen.append(("Folie", f"ab {schritt['zurueck_bei']}"))         # so steht es auf der Karte
    return zeilen


def _einschub(einschub: dict[str, Any]) -> list[tuple[str, str]]:
    """Der Text eines Einschubs und bei Bild und Clip, was zu sehen sein soll; das Bild selbst kennt das Blatt nicht."""
    zeilen = [("Einschub", zeile) for zeile in (einschub.get("schlagwort"), einschub.get("unterzeile"))
              if zeile and zeile.strip()]
    if einschub["art"] in _ERZEUGT:
        zeilen.append((_ERZEUGT[einschub["art"]], f"Motiv: {einschub['motiv']}"))
    return zeilen


def _bildplan(plan: dict[str, Any], zeigt: dict[str, str]) -> list[tuple[str, str]]:
    """Die Einblendung und das Bild einer Szene im Bildfilm. Was darauf zu sehen ist, sagt nur der Betreiber."""
    name = plan["motiv"]["bestand"]
    return [*(("Einblendung", text) for text in bildfilm.einblendung_texte(plan)),
            ("Bild aus dem Bestand", f"{name}: {zeigt[name]} (vom Betreiber gestellt, bitte fachlich ansehen)")]


def _texte(szene: dict[str, Any], zeigt: dict[str, str]) -> list[tuple[str, str]]:
    """Was die Szene sagt und zeigt, je mit seinem Platz; ``zeigt`` nennt je Bild des Bestands seine Beschreibung."""
    text = szene["text"]
    gesprochen = [(str(nr), satz) for nr, satz in enumerate(saetze(text["sprechtext"]), 1)]
    if "bildplan" in text:                  # hier steht kein Schild im Bild
        return gesprochen + _bildplan(text["bildplan"], zeigt)
    return [("Schild", szene["stufe"]), *gesprochen,
            *((wo, zeile) for schritt in text["bild"]["schritte"] for wo, zeile in _folie(schritt) if zeile.strip()),
            *(zeile for einschub in text.get("mischung") or [] for zeile in _einschub(einschub))]


def _szene(szene: dict[str, Any], liste: dict[int, dict[str, Any]], zeigt: dict[str, str]) -> list[str]:
    kopf = ["", f"## Szene {szene['nr']}", ""]
    if szene["text"] is None:
        return [*kopf, "Diese Szene hat noch keinen Text."]
    nummern = dict.fromkeys(beleg["nr"] for beleg in szene["text"]["belege"])
    texte = _tabelle(("Satz", "Text", "Fachperson"), ((wo, _zelle(text), "") for wo, text in _texte(szene, zeigt)))
    return [*kopf, *texte, "",
            *(_belege([liste[nr] for nr in nummern]) if nummern else [_OHNE_BELEG])]


def _text(lauf: Lauf, stand: dict[str, Any]) -> str:
    aussagen, szenen, daten = stand["aussagen"]["aussagen"], stand["szenen"], vorgaben(lauf)
    zeigt = {bild["name"]: bild["zeigt"] for bild in daten.get("bestand", [])}
    verwendet = {beleg["nr"] for szene in szenen if szene["text"] is not None for beleg in szene["text"]["belege"]}
    uebrig = [a for a in aussagen if a["art"] != LUECKE and a["nr"] not in verwendet]
    luecken = [a for a in aussagen if a["art"] == LUECKE]
    angaben = [("Lauf", lauf.kennung, "–")]
    if stand["gliederung"] is not None:         # im Bild zeigt ihn nur eine Folie, veroeffentlicht wird er immer
        angaben.append(("Titel der Veröffentlichung (nicht im Bild)" if lauf.daten.machart == "bild"
                        else "Titel im Video", _zelle(stand["gliederung"]["titel"]), ""))
    liste = nach_nr(stand["aussagen"])
    zeilen = ["# Quellenblatt", "", *_tabelle(("Angabe", "Wert", "Fachperson"), angaben), "",
              f"{_MUSTER}." if stand.get("trocken") else _GEPRUEFT, "",
              *_quellen(daten["fachquellen"]), "", "## Lernziele", "",
              *_tabelle(("Nr", "Lernziel", "Fachperson"), ((str(nr), _zelle(ziel), "") for nr, ziel
                                                           in enumerate(stand["aussagen"]["lernziele"], 1))),
              *([] if szenen else ["", "Es gibt noch keine Szenen."]),
              *(zeile for szene in szenen for zeile in _szene(szene, liste, zeigt)),
              "", "## Nicht verwendet", "", *(_belege(uebrig) if uebrig else ["Keine."]),
              "", "## Lücken", "",
              *(_tabelle(("Nr", "Aussage", "Fachperson"), ((str(a["nr"]), _zelle(a["aussage"]), "") for a in luecken))
                if luecken else ["Keine."])]
    return "\n".join(zeilen) + "\n"


def schreiben(lauf: Lauf) -> None:
    """Legt das Blatt zum jetzigen Stand ab. Ohne Fachquellen oder vor der Annahme der Aussagenliste geschieht nichts.
    ``LaufFehler``, wenn sich die Datei nicht schreiben laesst."""
    if not lauf.daten.fachquellen:
        return
    stand = lauf.stand()
    if stand.get("aussagen") is None:
        return
    try:
        lauf.pfad(QUELLENBLATT).write_text(_text(lauf, stand), encoding="utf-8", newline="\n")
    except OSError as ausnahme:
        raise LaufFehler(NICHT_GESCHRIEBEN) from ausnahme
