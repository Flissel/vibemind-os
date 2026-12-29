"""Was der Pruefer zu lesen bekommt, und sein Befund: annehmen oder ablehnen.

Der Agent ``video-pruefer`` sieht in einem frischen Gespraech, was gebaut ist, und gibt genau einen Befund in fester
Form ab (``BEFUND_FORM``). Im ersten Befund (Runde 0) oeffnet ``nachbessern`` eine Szene, dann schreibt die Regie sie
neu, und es folgt der zweite. Der zweite oeffnet nichts mehr, sonst ginge eine ungepruefte Fassung ins Video; seine
Gruende bleiben als offene Punkte stehen.

Nach ``VERSUCHE_BEFUND`` unbrauchbaren Befunden haelt der Lauf (``befund_versuche`` im Stand). Texte aus dem Befund
kommen nur gesaeubert in den Stand, und was die Agenten geschrieben haben, geht nur im Zaun an den Pruefer.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from spaces.marketing.claw import video_slides, video_texte

# Die Namen mit _ sind privat in video_texte; so sieht der Pruefer Konzept und JSON in derselben Form wie die Regie
from spaces.marketing.claw.video_texte import KONZEPT_ZAUN, _json_zeile, _vorlage_text

# privat in messen.py; dieselbe Saeuberung fuer fremden Text wie im Katalog und im Werkbuch
from spaces.video.regie.katalog.messen import _sauber
from spaces.video.regie.skills.grenzen import WOERTER_JE_MINUTE, runden

from . import bildfilm
from .bauen import STANDBILDER_MAX, gezeigt
from .lauf import PRUEFUNG, Abgelehnt, Lauf, kann_bestellen
from .medien import gebaute_bilder

# privat in texte.py; so rechnet der Pruefer mit genau dem Laengenziel, das die Regie bekam
from .texte import _ziel_woerter, halt_pruefen, im_zaun, versuche_verbraucht
from .vorgaben import skill_des_laufs, vorgaben
from .werkbuch import SAETZE_MAX

VERSUCHE_BEFUND = 3
GRUND_MAX = 300
NAMEN_MAX, NAME_MAX = 5, 40         # so viele Angaben nennt ein Satz, so lang ist jede hoechstens

OHNE_SKILL, NICHT_GEPRUEFT, NACHBESSERN = "ohne_skill", "nicht_geprueft", "nachbessern"
TREFFER = ("getroffen", "teilweise", "verfehlt")
AUSSEHEN = ("passt", "weicht_ab", NICHT_GEPRUEFT)
SZENE = ("gut", NACHBESSERN)
FELDER = ("konzept", "skill", "aussehen", "szenen", "offen", "lehren")

BEFUND_FORM = f"""{{"konzept": "{'|'.join(TREFFER)}", "skill": "{'|'.join((*TREFFER, OHNE_SKILL))}",
 "aussehen": "{'|'.join(AUSSEHEN)}",
 "szenen": [{{"nr": 1, "urteil": "{'|'.join(SZENE)}", "grund": "bei {NACHBESSERN} Pflicht: was anders werden soll, \
höchstens {GRUND_MAX} Zeichen"}}],
 "offen": ["ein Satz je offenem Punkt, höchstens {SAETZE_MAX}"],
 "lehren": ["ein Satz je Lehre für das nächste Video dieser Marke, höchstens {SAETZE_MAX}"]}}"""
UMFANG = (f"Alle Felder sind Pflicht. In szenen steht jede Szene genau einmal. {OHNE_SKILL} gilt genau dann, wenn "
          "skill null ist.")
EINSCHUEBE_REGEL = ("Ein Einschub aus einschuebe verdeckt ab seinem ab_satz die Folie, bis der nächste Schritt "
                    "beginnt, Folie oder Einschub. Die Folie darunter ist nur die Rückfallebene, falls sein Bild "
                    "fehlt. motiv beschreibt das Bild: Prüf, ob es zum gesprochenen Satz passt. im_video sagt, ob das "
                    "Video den Einschub zeigt. Steht dort false, kam sein Bild nicht zustande, und es läuft die "
                    "Folie; laste das nie der Szene an. Über das Aussehen der Bilder urteilst du nicht.")
KEINE_BILDER = "nicht verfügbar"
ZAHLEN_REGEL = ("Jede Ziffer in Sprechtext und Folie braucht eine Quelle, in der sie wörtlich steht; das prüft ein "
                "Programm. Verlange darum nie eine Zahl, die noch nicht im Video steht. Stört eine Zahl, verlange "
                "Worte an ihrer Stelle. Schreibt der Bauplan dort eine Zahlfolie vor, bleibt ihre Zahl, und du "
                "verlangst, dass der Satz sie erklärt.")
# Nur in einem Lauf mit Fachquellen. Die Aussagen sieht der Pruefer nicht, also auch nicht, was sie hergeben.
FACHQUELLEN_REGEL = ("Dieses Video darf nur sagen, was seine geprüften Aussagen hergeben; du siehst sie nicht. "
                     "Verlange darum nie eine Tatsache, die noch nicht im Video steht, auch keinen Grund, kein "
                     "Beispiel und nichts, was nur im Konzept steht. Ist etwas unklar oder zu viel, verlange "
                     "einfachere Worte oder dass es wegfällt.")

_NICHTS = "Es gibt gerade nichts zu prüfen. Beende deine Antwort."


def _bereit(lauf: Lauf, stand: dict) -> None:
    """Wie ``texte._bereit``, mit einem Satz fuer den Pruefer. Liest nur, darf also in ``aendern`` stehen."""
    halt_pruefen(stand)
    if lauf.schritt() != PRUEFUNG:
        raise Abgelehnt(_NICHTS)


# --- Pruefstoff ----------------------------------------------------------------------------------------------------


def _folie(schritt: dict) -> dict:
    """Was von einem Bildschritt auf der Folie zu lesen ist. ``datei`` und ``quelle`` fehlen: Darin stehen Pfade."""
    felder = ("vorlage", "ab_satz", *video_slides.FELDER.get(schritt["vorlage"], ()), "mehr")
    return {feld: schritt[feld] for feld in felder if feld in schritt and feld != "datei"}


def _einschuebe(zeile: dict) -> dict[str, str]:
    """Das Feld ``einschuebe`` einer gebauten Szene; ohne Mischung gibt es keins."""
    if "mischung" not in zeile["text"]:
        return {}
    felder = ("ab_satz", "art", "schlagwort", "unterzeile", "motiv")
    return {"einschuebe": im_zaun(_json_zeile([{feld: e[feld] for feld in felder if feld in e}
                                               | {"im_video": gezeigt(zeile, e) is not None}
                                               for e in zeile["text"]["mischung"]], True))}


def _bild(zeile: dict, bestand: list[dict]) -> dict:
    """``bild`` und ``einblendung`` einer gebauten Szene des Bildfilms, sonst nichts. Ein bestelltes Bild steht mit
    seinem Motivtext da, nie mit seiner Datei. ``bewegung`` und ``bezug_auf_szene`` nur, wo sie mehr sagen als der
    Zoom ueber ein Bild des Bestands."""
    if "bildplan" not in zeile["text"]:
        return {}
    plan = zeile["text"]["bildplan"]
    motiv, einblendung = plan["motiv"], plan["einblendung"]
    bild = {"motiv": im_zaun(bildfilm.motiv_zeigen(plan, bestand))} if "text" in motiv else {
        "name": motiv["bestand"], "zeigt": im_zaun(bildfilm.motiv_beschreiben(plan, bestand))}
    felder = ("bewegung", "bezug_auf_szene") if "text" in motiv or plan["bewegung"] == "bildpaar" else ()
    return {"bild": bild, "einblendung": None if einblendung is None else im_zaun(_json_zeile(einblendung, True))} | {
        feld: plan[feld] for feld in felder if feld in plan}


def _soll_dauern(lauf: Lauf, daten: dict, anzahl: int) -> dict[int, int]:
    """Je Nummer die geplanten Sekunden: aus dem Bauplan, ohne ihn aus dem Laengenziel, das auch die Regie bekam."""
    if daten["bauplan"] is not None:
        return {platz["nr"]: platz["dauer_s"] for platz in daten["bauplan"]["szenen"]}
    woerter = _ziel_woerter(lauf)
    if woerter is None:
        return {}
    return dict.fromkeys(range(1, anzahl + 1), runden(woerter * 60 / WOERTER_JE_MINUTE))


def _bilder_regel(bilder: bool) -> str:
    if not bilder:
        return f"Bilder gibt es in diesem Lauf nicht. aussehen ist {NICHT_GEPRUEFT}."
    return (f"Mit bild_ansehen siehst du je Szene bis zu {STANDBILDER_MAX} Bilder. Über aussehen urteilst du nur nach "
            f"Bildern, die du gesehen hast; ohne ein Bild ist aussehen {NICHT_GEPRUEFT}.")


def pruefstoff_lesen(lauf: Lauf) -> dict:
    """Alles, was der Pruefer braucht, in einem Aufruf, ohne Pfade und ohne die Stimme. ``bilder`` ist die Hoechstzahl
    je Szene oder ``KEINE_BILDER``. ``LaufFehler``, wenn der Skill des Laufs nicht mehr derselbe ist."""
    stand, im_bildfilm = lauf.stand(), lauf.daten.machart == "bild"
    _bereit(lauf, stand)
    skill, daten, bilder = skill_des_laufs(lauf), vorgaben(lauf), lauf.daten.bildweg == "mcp"
    soll = _soll_dauern(lauf, daten, len(stand["szenen"]))
    bestand, bestellen = daten.get("bestand", []), kann_bestellen(lauf.daten)
    ersatz = {nr for nr, bild in gebaute_bilder(lauf).items() if bild.art == "ersatz"} if im_bildfilm else set()
    befunde = [{feld: wert for feld, wert in befund.items() if feld != "fassungen"} for befund in stand["befunde"]]
    return {
        "konzept": _vorlage_text(stand["konzept"]),         # traegt seinen Zaun selbst
        "skill": None if skill is None else {"name": skill.name, "anleitung": skill.anleitung},
        "bauplan": daten["bauplan"],
        "szenen": [{"nr": zeile["nr"], "sprechtext": im_zaun(zeile["text"]["sprechtext"]),
                    "folienfolge": video_texte.vorlagen_folge(zeile["text"]),
                    "folien": im_zaun(_json_zeile([_folie(s) for s in zeile["text"]["bild"]["schritte"]], True)),
                    "soll_s": soll.get(zeile["nr"]), "ist_s": round(zeile["clip"]["dauer_s"], 1),
                    "woerter": len(zeile["text"]["sprechtext"].split())} | _einschuebe(zeile)
                   | _bild(zeile, bestand) | ({"ersatzbild": True} if zeile["nr"] in ersatz else {})
                   for zeile in stand["szenen"]],
        "befunde": im_zaun(_json_zeile(befunde, True)) if befunde else None,
        "bilder": STANDBILDER_MAX if bilder else KEINE_BILDER,
        "regeln": {"zaun": KONZEPT_ZAUN,
                   "bilder": bildfilm.pruef_bilder_regel(bestellen=bestellen) if im_bildfilm else _bilder_regel(bilder),
                   "umfang": UMFANG, "zahlen": ZAHLEN_REGEL, "form": BEFUND_FORM}
                  | ({"einschuebe": EINSCHUEBE_REGEL} if lauf.daten.mischung else {})
                  | ({"fachquellen": FACHQUELLEN_REGEL} if lauf.daten.fachquellen else {})
                  | ({"bildfilm": bildfilm.pruef_regel(bestellen=bestellen, bestand=bool(bestand))} if im_bildfilm
                     else {}),
        "naechstes": "Prüfe jede Szene und gib dann genau einen Befund mit befund_abgeben ab.",
    }


# --- Befund --------------------------------------------------------------------------------------------------------


def felder_fehler(objekt: dict, felder: Iterable[str], pflicht: Iterable[str]) -> list[str]:
    """Je ein Satz zu Angaben, die es nicht gibt, und zu fehlenden; beide nennen hoechstens ``NAMEN_MAX`` Namen."""
    fremd = [name for name in objekt if name not in felder]
    fehlt = [name for name in pflicht if name not in objekt]
    return [f"{was}: {', '.join(_sauber(name, NAME_MAX) for name in namen[:NAMEN_MAX])}"
            f"{' und weitere' if len(namen) > NAMEN_MAX else ''}."
            for was, namen in (("Unbekannte Angabe", fremd), ("Es fehlt", fehlt)) if namen]


def _werte_fehler(befund: dict, mit_skill: bool, gesehen: bool) -> list[str]:
    """Die drei Urteile ueber das Ganze; was fehlt, ist schon gemeldet."""
    fehler = []
    if "konzept" in befund and befund["konzept"] not in TREFFER:
        fehler.append(f"konzept ist {', '.join(TREFFER[:-1])} oder {TREFFER[-1]}.")
    if "skill" in befund and mit_skill and befund["skill"] not in TREFFER:
        fehler.append(f"skill ist {', '.join(TREFFER[:-1])} oder {TREFFER[-1]}; {OHNE_SKILL} gilt nur für einen Lauf "
                      "ohne Skill.")
    if "skill" in befund and not mit_skill and befund["skill"] != OHNE_SKILL:
        fehler.append(f"Dieser Lauf hat keinen Skill, also ist skill {OHNE_SKILL}.")
    if "aussehen" in befund and befund["aussehen"] not in AUSSEHEN:
        fehler.append(f"aussehen ist {', '.join(AUSSEHEN[:-1])} oder {AUSSEHEN[-1]}.")
    elif "aussehen" in befund and befund["aussehen"] != NICHT_GEPRUEFT and not gesehen:
        fehler.append(f"Du hast kein Bild gesehen, also ist aussehen {NICHT_GEPRUEFT}.")
    return fehler


def _szenen_fehler(szenen: object, anzahl: int) -> list[str]:
    nummern = [szene.get("nr") if isinstance(szene, dict) else None
               for szene in (szenen if isinstance(szenen, list) else [])]
    if any(type(nr) is not int for nr in nummern) or sorted(nummern) != list(range(1, anzahl + 1)):
        return [f"szenen nennt jede Szene genau einmal, mit den Nummern 1 bis {anzahl}."]
    fehler = []
    for szene in szenen:
        saetze = felder_fehler(szene, ("nr", "urteil", "grund"), ("urteil",))
        grund = szene.get("grund")
        if "urteil" in szene and szene["urteil"] not in SZENE:
            saetze.append(f"urteil ist {SZENE[0]} oder {SZENE[1]}.")
        if grund is not None and not isinstance(grund, str):
            saetze.append("grund ist ein Text.")
        elif len(_sauber(grund, None)) > GRUND_MAX:
            saetze.append(f"grund hat höchstens {GRUND_MAX} Zeichen.")
        elif szene.get("urteil") == NACHBESSERN and not _sauber(grund):
            saetze.append(f"{NACHBESSERN} braucht einen grund, der sagt, was anders werden soll.")
        fehler += [f"Szene {szene['nr']}: {satz}" for satz in saetze]
    return fehler


def _fehler(befund: object, stand: dict, mit_skill: bool) -> list[str]:
    """Jeder Verstoss gegen die Form als Satz fuer den Pruefer; leer heisst brauchbar."""
    if not isinstance(befund, dict):
        return ["Ein Befund ist ein Objekt in der Form aus pruefstoff_lesen."]
    fehler = felder_fehler(befund, FELDER, FELDER) + _werte_fehler(befund, mit_skill, bool(stand["bilder_pruefer"]))
    if "szenen" in befund:
        fehler += _szenen_fehler(befund["szenen"], len(stand["szenen"]))
    for feld in ("offen", "lehren"):
        saetze = befund.get(feld, [])
        if not isinstance(saetze, list) or len(saetze) > SAETZE_MAX or not all(isinstance(s, str) for s in saetze):
            fehler.append(f"{feld} ist eine Liste mit höchstens {SAETZE_MAX} Sätzen.")
    return fehler


def _gesaeubert(befund: dict) -> dict:
    """Der gepruefte Befund, seine Szenen nach Nummer und alle Texte sauber; leere Saetze fallen weg."""
    return {"konzept": befund["konzept"], "skill": befund["skill"], "aussehen": befund["aussehen"],
            "szenen": [{"nr": szene["nr"], "urteil": szene["urteil"], "grund": _sauber(szene.get("grund"), GRUND_MAX)}
                       for szene in sorted(befund["szenen"], key=lambda s: s["nr"])],
            **{feld: [satz for satz in (_sauber(roh, GRUND_MAX) for roh in befund[feld]) if satz]
               for feld in ("offen", "lehren")}}


def _fassung(text: dict) -> str:
    """Pruefsumme des Szenentexts: Daran ist zu erkennen, ob ein gesehenes Bild noch die jetzige Szene zeigt."""
    return hashlib.sha256(json.dumps(text, sort_keys=True).encode("ascii")).hexdigest()


def _annehmen(stand: dict, befund: dict) -> None:
    """Traegt den Befund in den Stand ein und oeffnet, was die Regie noch einmal schreibt. In ``offen`` stehen die
    Gruende je Szene vorn: Das Werkbuch behaelt nur die ersten Saetze."""
    runde, gesehen = len(stand["befunde"]), sorted(set(stand["bilder_pruefer"]))
    neu, zeilen = _gesaeubert(befund), {zeile["nr"]: zeile for zeile in stand["szenen"]}
    fassungen = {str(nr): _fassung(zeilen[nr]["text"]) for nr in gesehen}       # vor dem Oeffnen, das leert den Text
    gruende: list[str] = []
    for szene in neu["szenen"]:
        zeile = zeilen[szene["nr"]]
        if szene["urteil"] != NACHBESSERN:
            continue
        if runde == 0:
            zeile.update(runde=1, versuche=0, bisher=zeile["text"], wunsch=szene["grund"], text=None, clip=None,
                         ersatz=zeile["text"])
        else:
            gruende.append(f"Szene {szene['nr']}: {szene['grund']}")
    gruende += [f"Szene {nr}: Die Nachbesserung gelang nicht, im Video steht die frühere Fassung. {zeile['gescheitert']}"
                for nr, zeile in zeilen.items() if "gescheitert" in zeile]
    neu["offen"] = gruende + neu["offen"]
    # Was die erste Runde gesehen hat, gilt nur fuer dieselbe Fassung. ``runde`` reicht dafuer nicht: Auch die
    # Schlusspruefung in ``texte`` laesst Szenen neu schreiben.
    noch = {nr for alt in stand["befunde"] for nr in alt["bilder"]
            if alt["fassungen"][str(nr)] == _fassung(zeilen[nr]["text"])}
    geprueft = len(noch.union(gesehen))
    if neu["aussehen"] != NICHT_GEPRUEFT and geprueft < len(zeilen):
        neu["offen"].append(f"Bilder geprüft: {geprueft} von {len(zeilen)} Szenen.")
    stand["befunde"].append(neu | {"runde": runde, "bilder": gesehen, "fassungen": fassungen})
    stand.update(befund_versuche=0, bilder_pruefer=[])
    for zeile in zeilen.values():
        zeile["bilder_gezeigt"] = 0


def befund_abgeben(lauf: Lauf, befund: dict) -> dict:
    """Nimmt den Befund an; ``zurueck`` nennt die Szenen, die die Regie noch einmal schreibt. Passt die Form nicht,
    ``Abgelehnt`` mit allen Saetzen; der dritte unbrauchbare Befund haelt den Lauf."""
    def eintragen(stand: dict) -> tuple[list[str], dict]:
        _bereit(lauf, stand)
        fehler = _fehler(befund, stand, vorgaben(lauf)["skill"] is not None)
        if fehler:
            stand["befund_versuche"] = stand.get("befund_versuche", 0) + 1
        else:
            _annehmen(stand, befund)
        return fehler, stand

    fehler, stand = lauf.aendern(eintragen)
    if fehler:
        if stand["befund_versuche"] >= VERSUCHE_BEFUND:
            versuche_verbraucht(lauf, "Der Befund wurde dreimal", fehler[0], grund="befund")
        raise Abgelehnt(fehler)
    zurueck = [zeile["nr"] for zeile in stand["szenen"] if zeile["text"] is None]
    lauf.protokoll("befund", runde=stand["befunde"][-1]["runde"], zurueck=zurueck)
    return {"angenommen": True, "zurueck": zurueck, "naechstes": "Der Befund ist angenommen. Beende deine Antwort."}
