"""Pruefprogramm fuer Strich-Reels (deploy/headless/auftraege/strich_lesen.py): lesen, pruefen, Auskunft."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "auftraege"


def _laden(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_strich", ORDNER / f"{name}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl, sl = _laden("konzept_lesen"), _laden("strich_lesen")

STRICH = {
    "titel": "PROBE", "thema": "Handy am Esstisch",
    "rollen": {"TIM": {"art": "tim", "farbe": [24, 24, 28]}, "UWE": {"art": "uwe", "farbe": [30, 84, 176], "ton": -1},
               "ERSTER": {"art": "erster", "farbe": [212, 30, 30], "tempo": 1.08}},
    "sketche": [
        {"szene": "tisch", "figuren": {"TIM": {"x": 260, "pose": "handy"}, "UWE": {"x": 900}},
         "ablauf": [{"wer": "UWE", "text": "Dein Essen wird kalt."}, {"wer": "TIM", "text": "Gleich. Erst ein Foto."},
                    {"tafel": "Später.", "dauer": 0.5}, {"stille": 0.2}]},
        {"figuren": {"UWE": {"x": 700}},
         "ablauf": [{"wer": "UWE", "text": "Hochkant oder quer?"}, {"knall": "BUMM", "dauer": 0.4, "sfx": "bumm"},
                    {"wer": "ERSTER", "text": "Erster!"}]}],
    "schluss": {"gross": "Das waren {s} Sekunden.", "danach": "Gern.", "frage": "Und jetzt?", "klein": "Ende."},
}


def seite(block) -> str:
    roh = block if isinstance(block, str) else json.dumps(block, ensure_ascii=False)
    return f'<title>x</title><script type="application/json" id="rowboat-konzept">{roh}</script>'


def geaendert(pfad: tuple, wert) -> dict:
    a = copy.deepcopy(STRICH)
    ziel = a
    for k in pfad[:-1]:
        ziel = ziel[k]
    if wert is ...:
        del ziel[pfad[-1]]
    else:
        ziel[pfad[-1]] = wert
    return a


def test_lesen():
    assert sl.lesen(seite({"art": "konzept", "bezuege": [], "strich": STRICH}), kl) == (STRICH, None)
    assert sl.lesen("<p>nichts</p>", kl) == (None, None)
    for block, teil in (("{kaputt", "kein gültiges JSON"), ("[1]", "JSON-Objekt"), ({"art": "x"}, '"art"'),
                        ({"art": "konzept", "bezuege": "x"}, "bezuege"),
                        ({"art": "konzept", "bezuege": []}, 'fehlt das Objekt "strich"'),
                        ({"art": "konzept", "bezuege": [], "strich": [1]}, 'fehlt das Objekt "strich"')):
        daten, satz = sl.lesen(seite(block), kl)
        assert daten is None and teil in satz


def test_gueltig_und_auskunft():
    assert sl.pruefen(STRICH) == []
    assert sl.sprecher_texte(STRICH) == {"UWE": "Dein Essen wird kalt. Hochkant oder quer?",
                                         "TIM": "Gleich. Erst ein Foto.", "ERSTER": "Erster!"}
    assert sl.zeichen(STRICH) == 41 + 22 + 7
    assert sl.pruefen(STRICH, 70) == []
    assert sl.pruefen(STRICH, 69) == ["Der gesprochene Text hat 70 Zeichen; erlaubt sind 69."]


ABLAUF = ("sketche", 0, "ablauf")


@pytest.mark.parametrize("pfad, wert, teil", [
    (("fremd",), 1, "kein Feld"),
    (("titel",), "ab", '"titel"'),
    (("ziel",), "../x.mp4", "ohne Ordner"),
    (("rollen", "TIM", "art"), "hund", '"art" muss einer von'),
    (("rollen", "TIM", "stimme"), "konto:x", "kein Feld"),            # eine Stimme steht nie in der Datei
    (("rollen", "TIM", "farbe"), [1, 2, 300], '"farbe"'),
    (("rollen", "UWE", "art"), "erster", "höchstens einmal"),
    (("sketche",), [STRICH["sketche"][0]], "2 bis 7"),
    (("sketche", 0, "szene"), "mond", "Sketch 1: \"szene\""),
    (("sketche", 0, "figuren", "TIM", "x"), 5000, '"x"'),
    (("sketche", 0, "figuren", "TIM", "pose"), "tanzt", '"pose"'),
    (("sketche", 0, "figuren", "ERSTER"), {"x": 300}, "springt"),
    ((*ABLAUF, 0, "wer"), "ANNA", '"rollen"'),
    ((*ABLAUF, 0, "text"), "Das hier sind leider viel zu viele Wörter.", "8 Wörtern"),
    ((*ABLAUF, 0, "text"), "Ohne Punkt", "enden"),
    ((*ABLAUF, 0, "text"), "[lacht] Kalt.", "keine Klammern"),
    ((*ABLAUF, 0, "text"), "Um 5. Geht.", "Abkürzungen"),
    ((*ABLAUF, 0, "text"), "klein geschrieben.", "Großbuchstaben"),
    ((*ABLAUF, 0, "tafel"), "Zu viel", "genau eines"),
    ((*ABLAUF, 0, "posen"), {"TIM": "tanzt"}, '"posen"'),
    ((*ABLAUF, 0, "blick"), {"TIM": 0}, '"blick"'),
    ((*ABLAUF, 0, "sfx"), "hupe", '"sfx"'),
    ((*ABLAUF, 2, "dauer"), 99, '"dauer"'),
    ((*ABLAUF, 3, "stille"), True, '"stille"'),
    (("sketche", 1, "ablauf", 2, "wer"), "UWE", "Nach \"knall\""),
    (("schluss", "gross"), "x" * 27, '"gross"'),
    (("schluss", "danach"), "{s}", "geschweiften"),
    (("schluss",), ..., '"schluss"'),
])
def test_streng(pfad, wert, teil):
    saetze = sl.pruefen(geaendert(pfad, wert))
    assert saetze and teil in saetze[0], saetze


@pytest.mark.parametrize("muell", [None, [], "x", {}, {"rollen": 3}, {**STRICH, "sketche": [None, 7]},
                                   {**STRICH, "rollen": {"TIM": None}}, {**STRICH, "schluss": []}])
def test_wirft_nie(muell):
    assert sl.pruefen(muell)


def im_spiel() -> dict:
    a = copy.deepcopy(STRICH)
    a["rollen"]["TIM"].update(hut="helm", waffe="schwert", schild="Tim · Stufe 60")
    a["sketche"].append({
        "spiel": True, "szene": "mine", "leben": {"TIM": 0.03}, "chat": ["[System] Du baust Erz ab."],
        "figuren": {"TIM": {"x": 660, "pose": "hacken", "waffe": "hacke"}, "UWE": {"x": 170, "hut": "spitzhut"}},
        "ablauf": [{"wer": "TIM", "text": "Bin schon Meister.", "schweb": {"TIM": "MEISTER!"}, "leben": {"TIM": 1},
                    "chat": "[System] Tim ist jetzt Meister im Bergbau."}]})
    return a


def test_sketch_im_spiel_ist_gueltig():
    assert sl.pruefen(im_spiel()) == []
    assert "Meister im Bergbau" not in " ".join(sl.sprecher_texte(im_spiel()).values())      # der Chat kostet nichts


@pytest.mark.parametrize("pfad, wert, teil", [
    (("rollen", "TIM", "hut"), "krone", '"hut"'),
    (("rollen", "TIM", "schild"), "x" * 19, '"schild"'),
    (("sketche", 2, "spiel"), ..., 'gibt es nur in einem Sketch mit "spiel"'),
    (("sketche", 2, "spiel"), "ja", "true oder false"),
    (("sketche", 2, "leben"), {"TIM": 1.5}, '"leben"'),
    (("sketche", 2, "leben"), {"ERSTER": 1}, '"leben" nennt'),
    (("sketche", 2, "chat"), "eine Zeile", '"chat" muss eine Liste'),
    (("sketche", 2, "chat"), ["x"] * 5, '"chat" muss eine Liste'),
    (("sketche", 2, "chat"), ["x" * 49], "48 Zeichen"),
    (("sketche", 2, "figuren", "TIM", "waffe"), "axt", '"waffe"'),
    (("sketche", 2, "figuren", "TIM", "schild"), "x", "kein Feld"),
    (("sketche", 2, "ablauf", 0, "chat"), ["x"], '"chat"'),
    (("sketche", 2, "ablauf", 0, "schweb"), {"TIM": "x" * 11}, '"schweb"'),
    (("sketche", 2, "ablauf", 0, "leben"), {"TIM": True}, '"leben"'),
])
def test_spielfelder_streng(pfad, wert, teil):
    a = im_spiel()
    ziel = a
    for k in pfad[:-1]:
        ziel = ziel[k]
    if wert is ...:
        del ziel[pfad[-1]]
    else:
        ziel[pfad[-1]] = wert
    saetze = sl.pruefen(a)
    assert saetze and teil in saetze[0], saetze
