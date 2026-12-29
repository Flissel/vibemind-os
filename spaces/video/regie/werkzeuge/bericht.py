"""Der Bericht eines fertigen Laufs: ``bericht.md`` fuer den Betreiber, ``bericht.json`` mit denselben Angaben.

Das Ergebnis steht vorn, dann Skill, Befund, Mischung, Aufrufe, Dauer, Stimme und Hinweise. Alles kommt aus dem Ordner
des Laufs; nur was der ganze Film gekostet hat, steht auch in den Bestellbuechern seiner anderen Fassungen.
"""

from __future__ import annotations

import json
from itertools import accumulate, pairwise
from typing import Any

from spaces.marketing.claw import video_slides

# privat in messen.py; dieselbe Saeuberung fuer fremden Text wie im Befund und im Werkbuch
from spaces.video.regie.katalog.messen import _sauber

from . import medien
from .bauen import ENGINE_NAMEN, PAARE_DATEI, _ton_lesen, gebauter_plan, gezeigt
from .befund import NICHT_GEPRUEFT, OHNE_SKILL
from .lauf import (AUSSAGEN, BAUEN, GLIEDERUNG, KONZEPT, PROTOKOLL_DATEI, PRUEFUNG, SZENEN, VERTONT_VON, ZUSAMMENFUEGEN,
                   Lauf, LaufFehler, kann_bestellen)
from .mischung import motiv_schluessel
from .vorgaben import material, vorgaben

BERICHT_TEXT, BERICHT_DATEN = "bericht.md", "bericht.json"
WORTLAUT = "Der Wortlaut ist nicht deterministisch, Aufbau und Aussehen kommen aus dem Skill."
WORTLAUT_OHNE_SKILL = "Der Wortlaut ist nicht deterministisch, und ohne Skill ist es auch der Aufbau nicht."
# Im Bildfilm gilt kein Bauplan: Mit Skill ist der Aufbau so offen wie ohne.
WORTLAUT_BILDFILM_OHNE_SKILL = "Wortlaut und Aufbau sind nicht deterministisch."
WORTLAUT_BILDFILM = f"{WORTLAUT_BILDFILM_OHNE_SKILL} Vom Skill kommt nur die Anleitung, Aufbau und Aussehen nicht."

_SCHRITTE = {AUSSAGEN: "Aussagenliste", KONZEPT: "Schreiben", GLIEDERUNG: "Schreiben", SZENEN: "Schreiben",
             BAUEN: "Bauen", PRUEFUNG: "Prüfen", ZUSAMMENFUEGEN: "Zusammenfügen"}
_ANTEILE = {"bildszene": "Bilder", "clipszene": "Clips", "avatar": "Figur"}         # alles andere sind Folien
_HERKUNFT = {"bezahlt": "bezahlt", "lokal": "am PC erzeugt", "muster": "Muster",
             medien.BESTAND: "aus dem Bestand"}
_URTEILE = {NICHT_GEPRUEFT: "nicht geprüft", OHNE_SKILL: "ohne Skill"}


def schreiben(lauf: Lauf) -> None:
    """Legt beide Dateien ab. ``LaufFehler``, wenn der Lauf noch kein Video hat oder sie sich nicht schreiben
    lassen."""
    daten = _daten(lauf)
    lauf.schreiben_json(BERICHT_DATEN, daten)
    try:
        lauf.pfad(BERICHT_TEXT).write_text(_text(daten), encoding="utf-8", newline="\n")
    except OSError as ausnahme:
        raise LaufFehler("Der Bericht ließ sich nicht schreiben.") from ausnahme


def aufrufe_satz(aufrufe: dict[str, int]) -> str:
    """Verbrauchte Aufrufe je Konto; die Aussagenliste nur, wenn der Lauf eine hat."""
    satz = f"Aufrufe: Regie {aufrufe['regie']}, Prüfer {aufrufe['pruefer']}"
    return f"{satz}, Aussagenliste {aufrufe[AUSSAGEN]}" if AUSSAGEN in aufrufe else satz


def _dauer_je_schritt(lauf: Lauf) -> dict[str, float]:
    """Sekunden je Schritt aus dem Protokoll, ueber alle Starts zusammen."""
    try:
        zeilen = lauf.pfad(PROTOKOLL_DATEI).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return {}
    dauer: dict[str, float] = {}
    for zeile in zeilen:
        try:
            eintrag = json.loads(zeile)
            if eintrag["art"] == "schritt":
                name = _SCHRITTE[eintrag["schritt"]]
                dauer[name] = round(dauer.get(name, 0.0) + eintrag["dauer_s"], 1)
        except (ValueError, KeyError, TypeError):       # leer oder abgerissen
            continue
    return dauer


# --- Mischung ------------------------------------------------------------------------------------------------------


def _anteile(lauf: Lauf, stand: dict[str, Any], dauer_s: float) -> dict[str, float] | None:
    """Sekunden je Art, zusammen genau ``dauer_s``, die Dauer des Videos ohne Quellenkarte; ``None``, wenn die
    Satzzeiten einer Szene fehlen."""
    sekunden = dict.fromkeys(("Folien", *_ANTEILE.values()), 0.0)
    for szene in stand["szenen"]:
        gesprochen = _ton_lesen(lauf, szene)
        if gesprochen is None:
            return None
        for schritt in video_slides.zeitplan(gebauter_plan(szene), gesprochen.saetze, gesprochen.dauer_s):
            sekunden[_ANTEILE.get(schritt.vorlage, "Folien")] += schritt.dauer_s
    alle = sum(sekunden.values())
    marken = [0.0, *(round(bis * dauer_s / alle, 1) for bis in accumulate(sekunden.values()))]
    return {name: round(bis - von, 1) for name, (von, bis) in zip(sekunden, pairwise(marken), strict=True)}


def _entfallen(szenen: list[dict[str, Any]], lauf: Lauf, je_motiv: dict[str, str]) -> list[str]:
    """Je Einschub, den das Video nicht so zeigt, wie er gedacht war, ein Satz. Was das Video zeigt, sagt der gebaute
    Plan; das Bestellbuch kennt auch, was erst danach kam."""
    da, saetze = medien.fertige(lauf), []
    for szene in szenen:
        for einschub in szene["text"].get("mischung") or []:
            if einschub["art"] == "figur":
                continue
            motiv, vorlage = motiv_schluessel(einschub), gezeigt(szene, einschub)
            if vorlage == ("clipszene" if einschub["art"] == "clip" else "bildszene"):
                continue
            if motiv in je_motiv and vorlage == da.get(motiv, (None,))[0]:
                saetze.append(je_motiv[motiv])
            else:
                was = "Der Einschub entfällt." if vorlage is None else "Statt des Clips steht dort sein Startbild."
                medium = "Der Clip" if einschub["art"] == "clip" else "Das Bild"
                saetze.append(f"{medien.einschub_name(szene['nr'], einschub)} {was} {medium} ließ sich nicht einbauen.")
    return saetze


def _mischung(lauf: Lauf, stand: dict[str, Any], dauer_s: float) -> dict[str, Any] | None:
    """Was das Video zeigt und was es gekostet hat; ``None`` in einem Lauf ohne Mischung."""
    if not lauf.daten.mischung:
        return None
    buch, bestellt = medien.zusammenfassung(lauf), medien.bestellungen(lauf)
    eintrag_zu = {eintrag["datei"]: eintrag for eintrag in bestellt}
    dateien = [schritt["datei"] for szene in stand["szenen"] for schritt in gebauter_plan(szene)["schritte"]
               if schritt["vorlage"] in ("bildszene", "clipszene")]
    zahlen: dict[str, dict[str, int]] = {"bild": {}, "clip": {}}
    for datei in dateien:
        herkunft = _HERKUNFT.get(eintrag_zu.get(datei, {}).get("weg"), "unbekannter Herkunft")
        je_weg = zahlen["clip" if datei.endswith(".mp4") else "bild"]
        je_weg[herkunft] = je_weg.get(herkunft, 0) + 1
    clips = [e for szene in stand["szenen"] for e in szene["text"].get("mischung") or []
             if e["art"] == "clip" and gezeigt(szene, e) == "clipszene"]
    fehlt = [e for e in bestellt if e["weg"] == "bezahlt" and e["datei"] not in dateien
             and not ((e["zustand"] == medien.BESTANDEN or e.get("war_bestanden"))
                      and any(medien.gehoert_zu(e, clip) for clip in clips))]
    # das Startbild steckt im Clip, auch wenn seine Datei gerade neu geladen wird
    return {"anteile": _anteile(lauf, stand, dauer_s), "bilder": zahlen["bild"], "clips": zahlen["clip"],
            "credits": buch["credits"], "credits_film": buch["film"], "sperre": buch["sperre"],
            "grenze": buch["grenze"], "nicht_im_video": _bezahlt_satz(fehlt),
            "entfallen": _entfallen(stand["szenen"], lauf, buch["je_motiv"])}


def _bezahlt_satz(eintraege: list[dict[str, Any]]) -> str:
    if not eintraege:
        return ""
    teile = [f"{zahl} {eins if zahl == 1 else viele}" for art, eins, viele in (("bild", "Bild", "Bilder"),
                                                                              ("clip", "Clip", "Clips"))
             if (zahl := sum(e["art"] == art for e in eintraege))]
    return f"{' und '.join(teile)}, zusammen {_zahl(sum(e['preis'] for e in eintraege))} Credits"


def _zahl(wert: float) -> str:
    return f"{wert:g}".replace(".", ",")


def _credits_satz(mischung: dict[str, Any], vertont: bool) -> str:
    """Die Obergrenze gilt fuer den ganzen Film: Gab er mehr aus als dieser Lauf, steht beides da."""
    lauf, film, grenze = (None if wert is None else _zahl(wert)
                          for wert in (mischung["credits"], mischung["credits_film"], mischung["grenze"]))
    if film is None:
        return f"{lauf} in diesem Lauf, höchstens {grenze}; was die anderen Fassungen ausgaben, ist offen"
    if film != lauf:
        return f"{lauf} in diesem Lauf, {film} mit allen Fassungen dieses Films, höchstens {grenze}"
    return f"{lauf} von höchstens {grenze} ausgegeben" + (", mit denen des stummen Laufs" if vertont else "")


def _mischung_text(mischung: dict[str, Any], vertont: bool) -> list[str]:
    zeilen = []
    if mischung["anteile"] is not None:
        alle = sum(mischung["anteile"].values())
        zeilen = [f"- {name}: {_zahl(sekunden)} Sekunden ({round(100 * sekunden / alle)} %)"
                  for name, sekunden in mischung["anteile"].items()]
    zeilen = ["Anteile am Video:", "", *(zeilen or ["- nicht messbar, die Satzzeiten einer Szene fehlen"]), "",
              "Bilder und Clips:", ""]
    for name, feld in (("Bilder", "bilder"), ("Clips", "clips")):
        zeilen.append(f"- {name}: " + (", ".join(f"{zahl} {weg}" for weg, zahl in mischung[feld].items()) or "keine"))
    zeilen.append(f"- Credits: {_credits_satz(mischung, vertont)}")
    if mischung["nicht_im_video"]:
        zeilen.append(f"- Bezahlt, aber nicht im Video: {mischung['nicht_im_video']}")
    if mischung["entfallen"]:
        zeilen += ["", "Entfallene Einschübe:", "", *_punkte(mischung["entfallen"])]
    return ["", "## Mischung", "", *([mischung["sperre"], ""] if mischung["sperre"] else []), *zeilen]


# --- Bildfilm ------------------------------------------------------------------------------------------------------


def _bildfilm(lauf: Lauf, stand: dict[str, Any]) -> dict[str, Any]:
    """Machart und Zahl der verschiedenen Bilder, die der Film zeigt; leer im Folienfilm. ``bestellt`` gibt es nur, wenn
    der Film etwas bestellt hat, bestellen wollte oder ein Bildpaar hat."""
    if lauf.daten.machart != "bild":
        return {}
    plaene = {szene["nr"]: szene["text"]["bildplan"] for szene in stand["szenen"]}
    trocken = bool(stand.get("trocken"))
    daten = {"machart": "bild", "bilder_bestand": len({plan["motiv"]["bestand"] for plan in plaene.values()
                                                       if "bestand" in plan["motiv"]})}
    credits = medien.ausgegeben(lauf) if kann_bestellen(lauf.daten) and not trocken else 0
    paare = [nr for nr, plan in plaene.items() if plan["bewegung"] == "bildpaar"]
    if not credits and not paare and not any("text" in plan["motiv"] for plan in plaene.values()):
        return daten
    bilder = medien.gebaute_bilder(lauf)
    zahl, bezahlt = len(_dateien(bilder, "bestellt")), _bezahlte(lauf, bilder)
    return daten | {"bestellt": {
        "bilder": 0 if trocken else zahl, "muster": zahl if trocken else 0, "credits": credits,
        "credits_film": medien.film_ausgegeben(lauf) if kann_bestellen(lauf.daten) and not trocken else 0,
        "credits_im_film": sum(e["preis"] for e in bezahlt.pop("im_film")),
        **{wo: _bezahlt_satz(eintraege) for wo, eintraege in bezahlt.items()},
        "ersatz": [{"nr": nr, "grund": bild.grund} for nr, bild in bilder.items() if bild.art == "ersatz"],
        "bildpaare": _bildpaare(lauf, paare)}}


def _dateien(bilder: dict[int, medien.Szenenbild], art: str) -> set[str | None]:
    return {bild.datei for bild in bilder.values() if bild.art == art}


def _bezahlte(lauf: Lauf, bilder: dict[int, medien.Szenenbild]) -> dict[str, list[dict[str, Any]]]:
    """Alle bezahlten Bestellungen, jede einmal, nach dem, was aus ihr wurde. ``offen`` ist, von der niemand weiss, ob
    sie ankam oder ankommt; ein Bild, das bestanden hatte, ist es auch dann nicht, wenn es gerade neu geladen wird."""
    im_film, als_ersatz = _dateien(bilder, "bestellt"), _dateien(bilder, "ersatz")
    vorlage = medien.vorlage(lauf) or {}
    teile: dict[str, list[dict[str, Any]]] = {"im_film": [], "nur_ersatz": [], "nicht_im_video": [], "offen": []}
    for e in medien.bestellungen(lauf):
        if e["weg"] != "bezahlt":
            continue
        bestanden = e["zustand"] == medien.BESTANDEN or bool(e.get("war_bestanden"))
        # die Vorlage kann auch als Kopie unter eigenem Namen im Film sein
        dateien = {e["datei"], medien.VORLAGE_DATEI if bestanden and e["motiv"] == vorlage.get("motiv") else e["datei"]}
        wo = ("im_film" if dateien & im_film else "nur_ersatz" if dateien & als_ersatz
              else "offen" if e["zustand"] == medien.BESTELLT and not bestanden else "nicht_im_video")
        teile[wo].append(e)
    return teile


def _bildpaare(lauf: Lauf, nummern: list[int]) -> list[dict[str, Any]]:
    """Je Bildpaar, ob es gerechnet wurde, und sonst der Grund; ``gerechnet`` ist ``None``, wenn die Datei des Baus es
    nicht sagt. Sie kann fehlen, unlesbar sein oder Szenen nennen, die kein Bildpaar mehr sind."""
    try:
        alle = lauf.lesen_json(PAARE_DATEI) or {}
    except LaufFehler:
        alle = {}
    paare = []
    for nr in nummern:
        eintrag = alle.get(str(nr))
        gerechnet = eintrag.get("gerechnet") if isinstance(eintrag, dict) else None
        paare.append({"nr": nr, "gerechnet": gerechnet if isinstance(gerechnet, bool) else None,
                      "grund": _sauber(eintrag.get("rueckfall")) if gerechnet is False else ""})
    return paare


def _bestellt_satz(bestellt: dict[str, Any], vertont: bool) -> str:
    """Die Credits der Bilder, die der Film zeigt, und die aller Fassungen, wenn sie mehr ausgaben als dieser Lauf. Was
    er sonst bezahlt hat, steht in eigenen Zeilen. Eine Vertonung bringt das Bestellbuch des stummen Laufs mit; ihr Satz
    sagt darum nie, sie haette bestellt."""
    if bestellt["muster"]:
        return f"{_anzahl(bestellt['muster'], 'Musterbild', 'Musterbilder')}, nichts bestellt"
    zahl, lauf, film = bestellt["bilder"], bestellt["credits"], bestellt["credits_film"]
    if not zahl and not lauf:
        satz = "nichts bestellt"
    elif not zahl:
        satz = "bestellte nur als Ersatz" if bestellt["nur_ersatz"] else "kein bestelltes im Film"
    else:
        im_film = _zahl(bestellt["credits_im_film"])
        satz = (f"{zahl} für den Film bestellt, {im_film} Credits" + (" mit denen des stummen Laufs" if lauf else "")
                if vertont else f"{zahl} bestellt für {im_film} Credits")
    if film is None:
        return f"{satz}; was die anderen Fassungen ausgaben, ist offen"
    return satz if film == lauf else f"{satz}, {_zahl(film)} Credits mit allen Fassungen dieses Films"


def _anzahl(zahl: int, eins: str, viele: str) -> str:
    return f"{zahl} {eins if zahl == 1 else viele}"


def _bildfilm_text(daten: dict[str, Any]) -> list[str]:
    anfang = f"Machart: Bildfilm. {_anzahl(daten['bilder_bestand'], 'Bild', 'Bilder')} aus dem Bestand"
    if "bestellt" not in daten:
        return [f"- {anfang}, nichts bestellt."]
    bestellt = daten["bestellt"]
    gerechnet = sum(paar["gerechnet"] is True for paar in bestellt["bildpaare"])
    saetze = [f"{anfang}, {_bestellt_satz(bestellt, daten['vertont_von'] is not None)}."
              + (f" {_anzahl(gerechnet, 'Bildpaar', 'Bildpaare')} gerechnet." if gerechnet else "")]
    saetze += [f"{anfang}: {bestellt[feld]}." for anfang, feld in (
        ("Bezahlt und nur als Ersatzbild im Video", "nur_ersatz"), ("Bezahlt, aber nicht im Video", "nicht_im_video"),
        ("Bestellt, Ausgang offen", "offen")) if bestellt[feld]]
    for paar in bestellt["bildpaare"]:
        if paar["gerechnet"] is False:
            saetze.append(f"Szene {paar['nr']}: Bildpaar nicht gerechnet. {paar['grund']}")
        elif paar["gerechnet"] is None:
            saetze.append(f"Szene {paar['nr']}: Ob das Bildpaar gerechnet wurde, ist nicht vermerkt.")
    return _punkte(saetze + [f"Szene {ersatz['nr']}: Ersatzbild. {ersatz['grund']}" for ersatz in bestellt["ersatz"]])


# --- Bericht -------------------------------------------------------------------------------------------------------


def _daten(lauf: Lauf) -> dict[str, Any]:
    video, stand, vorgabe = lauf.lesen_json("video.json"), lauf.stand(), vorgaben(lauf)
    if video is None or not stand["befunde"]:
        raise LaufFehler("Für einen Bericht fehlt noch das Video.")
    befund = stand["befunde"][-1]
    engines = {ENGINE_NAMEN.get(szene["clip"]["engine"], szene["clip"]["engine"]) for szene in stand["szenen"]}
    return {
        "lauf": lauf.kennung, "marke": lauf.daten.mandant, "trocken": bool(stand.get("trocken")), "video": video,
        "vertont_von": stand.get(VERTONT_VON),
        "skill": vorgabe["skill"],
        "befund": {feld: befund[feld] for feld in ("konzept", "skill", "aussehen", "offen")},
        "mischung": _mischung(lauf, stand, video["dauer_s"] - video.get("karte_s", 0.0)),
        "nachgebessert": [szene["nr"] for szene in stand["szenen"] if szene["runde"] == 1],
        "szenen": len(stand["szenen"]), "aufrufe": stand["aufrufe"], "dauer_je_schritt": _dauer_je_schritt(lauf),
        "stimme": "stumm" if lauf.daten.stimme == "stumm" else f"{vorgabe['stimme']} ({', '.join(sorted(engines))})",
        "hinweise": list(dict.fromkeys(vorgabe["hinweise"] + material(lauf).hinweise + video["hinweise"])),
    } | _bildfilm(lauf, stand)


def _zeit(sekunden: float) -> str:
    minuten, rest = divmod(round(sekunden), 60)
    return f"{minuten}:{rest:02d} Minuten"


def _punkte(saetze: list[str]) -> list[str]:
    """Je Satz eine Zeile; auch ein Satz des Modells kann so keine Ueberschrift werden."""
    return [f"- {' '.join(satz.split())}" for satz in saetze]


def _text(daten: dict[str, Any]) -> str:
    video, skill, befund = daten["video"], daten["skill"], daten["befund"]
    if daten["trocken"]:
        kopf = ["# Trockenlauf", "", "Die Texte sind Muster, kein Modell hat geschrieben oder geprüft.", ""]
    else:
        kopf = ["# Video fertig", ""]
    kopf += [f"- Datei: {video['datei']}", f"- Dauer: {_zeit(video['dauer_s'])}, {daten['szenen']} Szenen",
             f"- Probe: {'ja, nicht zum Veröffentlichen' if video['probe'] else 'nein'}",
             f"- Lauf: {daten['lauf']}, Marke {daten['marke']}"]
    if "machart" in daten:
        kopf += _bildfilm_text(daten)
    if "aufdruck" in video:
        kopf.append(f"- Aufdruck: „{video['aufdruck']}“, am Ende {_zahl(video['karte_s'])} Sekunden Quellenkarte")
    if daten["vertont_von"] is not None:
        kopf.append(f"- Vertonte Fassung von Lauf {daten['vertont_von']}: Texte und Befund stammen von dort")
    mit, ohne = ((WORTLAUT_BILDFILM, WORTLAUT_BILDFILM_OHNE_SKILL) if "machart" in daten
                 else (WORTLAUT, WORTLAUT_OHNE_SKILL))
    if skill is None:
        wahl = ["Kein Video-Skill.", "", ohne]
    else:
        wahl = [f"{skill['name']}, Stufe {skill['stufe']} der Zuordnung: {skill['grund']}", "", mit]
    urteil = [f"- {name}: {_URTEILE.get(befund[feld], befund[feld])}"
              for name, feld in (("Konzept", "konzept"), ("Video-Skill", "skill"), ("Aussehen", "aussehen"))]
    if daten["nachgebessert"]:
        urteil.append(f"- Nachgebessert: Szene {', '.join(map(str, daten['nachgebessert']))}")
    offen = _punkte(befund["offen"]) or ["Nichts offen."]
    dauer = [f"- {name}: {_zeit(sekunden)}" for name, sekunden in daten["dauer_je_schritt"].items()]
    gemischt = ([] if daten["mischung"] is None
                else _mischung_text(daten["mischung"], daten["vertont_von"] is not None))
    zeilen = [*kopf, "", "## Skill", "", *wahl, "", "## Befund", "", *urteil, "", "Offene Punkte:", "", *offen,
              *gemischt, "", "## Aufwand", "",
              f"- {aufrufe_satz(daten['aufrufe'])}",
              *dauer, f"- Stimme: {daten['stimme']}"]
    if daten["hinweise"]:
        zeilen += ["", "## Hinweise", "", *_punkte(daten["hinweise"])]
    return "\n".join(zeilen) + "\n"
