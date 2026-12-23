"""Kurzform der Werkbank (Stufe B, 23.12.2026): Szenen und Schritte aus einem geprueften Kurzvideo-Konzept, ohne
Modell. Alle Konzepte hier sind erfunden (``kurzform_hilfen.KONZEPT`` und Abwandlungen davon)."""
from copy import deepcopy

import pytest

from spaces.marketing.workers import kurzvideo_lesen, werkbank_kurzform
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT
from spaces.marketing.workers.werkbank_kurzform import bauen, bewegungen, stelle, szenen_packen


def _abgewandelt(nr: int, abschnitt: dict) -> dict:
    """``deepcopy(KONZEPT)`` mit Abschnitt ``nr`` (ab 1) ersetzt; das Ergebnis besteht die Pruefung."""
    k = deepcopy(KONZEPT)
    k["abschnitte"][nr - 1] = abschnitt
    assert kurzvideo_lesen.pruefen(k) == []
    return k


def _mit(nr: int, **aenderung) -> dict:
    """``deepcopy(KONZEPT)`` mit geaenderten Feldern in Abschnitt ``nr`` (ab 1); ``None`` entfernt ein Feld."""
    a = deepcopy(KONZEPT["abschnitte"][nr - 1])
    for k, w in aenderung.items():
        if w is None:
            a.pop(k, None)
        else:
            a[k] = w
    return _abgewandelt(nr, a)


def test_konzept_ist_gueltig():
    assert kurzvideo_lesen.pruefen(KONZEPT) == []


@pytest.mark.parametrize("n, erwartet", [
    (6, [[0, 1, 2], [3, 4, 5]]), (7, [[0, 1, 2, 3], [4, 5, 6]]), (8, [[0, 1, 2, 3], [4, 5, 6, 7]]),
    (13, [[0, 1, 2, 3], [4, 5, 6], [7, 8, 9], [10, 11, 12]]), (24, [list(range(i, i + 4)) for i in range(0, 24, 4)])])
def test_szenen_packen(n, erwartet):
    assert szenen_packen(n) == erwartet == szenen_packen(n)


def test_stelle():
    assert [stelle([3, 4], w) for w in (0, 2, 3, 5)] == [(0, 0), (0, 2), (1, 0), (1, 2)]


def test_muster_reel_kamerafahrten():
    k = bauen("aid", KONZEPT)
    ist = [[(s["datei"][6], s["ab_satz"], s.get("ab_wort"), s["bewegung"]) for s in sz["bild"]["schritte"]]
           for sz in k.szenen]
    assert ist == [[("a", 0, None, "rein"), ("b", 0, 5, "nah"), ("c", 1, None, "raus"), ("d", 1, 6, "rein"),
                    ("e", 2, None, "nah"), ("f", 2, 1, "nah"), ("g", 2, 2, "nah"), ("h", 3, None, "raus"),
                    ("i", 3, 4, "rein")],
                   [("j", 0, None, "raus"), ("k", 1, None, "rein"), ("l", 2, None, "raus"), ("m", 2, 5, "rein"),
                    ("n", 3, None, "raus")]]
    assert k.fehlend == 0 and k.szenen[1]["bild"]["schritte"][0]["schlagwort"] == "Zeit statt Hefe"
    assert "schlagwort" not in k.szenen[1]["bild"]["schritte"][1]


def test_bewegungen_wechsel_ueber_das_ganze_video():
    assert bewegungen([[5], [5]]) == [["rein"], ["raus"]]
    assert bewegungen([[5], [1], [5]]) == [["rein"], ["nah"], ["raus"]]                 # nah zaehlt nicht mit
    assert bewegungen([[5, None], [None], [5]]) == [["rein", None], [None], ["raus"]]   # andere Vorlagen auch nicht
    assert bewegungen([[3], [2]]) == [["rein"], ["nah"]]                                # 3 Woerter sind nicht nah


def test_bildfolge_ueber_zwei_saetze():
    # Abschnitt 2 als zwei Saetze (3 + 6 Woerter): "am Ende" ist Wort 3 im zweiten Satz, "Wird" dessen Anfang
    k = bauen("aid", _mit(2, sagt="Mit wenig Hefe. Wird das Brot am Ende luftig."))
    d, e = k.szenen[0]["bild"]["schritte"][3:5]
    assert d == {"vorlage": "bildszene", "datei": "probe/d.png", "ab_satz": 2, "ab_wort": 3, "bewegung": "rein"}
    assert e["ab_satz"] == 3                      # alles danach rueckt um einen Satz
    # mit bei "Wird": ab_satz 2 und kein ab_wort
    konzept = _mit(2, sagt="Mit wenig Hefe. Wird das Brot am Ende luftig.",
                   weitere=[{"bild": "bild", "datei": "probe/d.png", "bei": "Wird"}])
    d = bauen("aid", konzept).szenen[0]["bild"]["schritte"][3]
    assert d["datei"] == "probe/d.png" and d["ab_satz"] == 2 and "ab_wort" not in d


def test_ersatzbild_1_erstes_bild_wird_avatar_mit_schlagwort():
    # Abschnitt 1: erstes Bild {"bild": "bild", "motiv": "...", }, "schlagwort": "Über Nacht"
    k = bauen("aid", _mit(1, datei=None, motiv="Ein Teig ruht in einer Schuessel auf dem Tisch.",
                          schlagwort="Über Nacht"))
    schritte = k.szenen[0]["bild"]["schritte"]
    assert schritte[0] == {"vorlage": "avatar", "ab_satz": 0, "schlagwort": "Über Nacht"} and k.fehlend == 1
    assert [s.get("datei") for s in schritte[:3]] == [None, "probe/b.png", "probe/c.png"]


def test_ersatzbild_1_weitere_entfaellt_fahrt_neu():
    # Abschnitt 3: Bilder f und g als Motiv -> entfallen; e steht jetzt 3 Woerter statt 1
    motive = [{"bild": "bild", "motiv": "Eine Schale mit Mehl auf dem Tisch."},
              {"bild": "bild", "motiv": "Ein Glas Wasser neben der Schale."}]
    k = bauen("aid", _mit(3, weitere=motive))
    assert [s["datei"][6] for s in k.szenen[0]["bild"]["schritte"]] == ["a", "b", "c", "d", "e", "h", "i"]
    assert [s["bewegung"] for s in k.szenen[0]["bild"]["schritte"]][4:] == ["raus", "rein", "raus"]  # e nicht mehr nah
    assert k.fehlend == 2


def test_ersatzbild_2_clip_mit_bewegung():
    # {"bild": "clip", "datei": "probe/k.png", "bewegung": "Dampf steigt auf"} -> bildszene probe/k.png mit Fahrt
    k = bauen("aid", _mit(6, bild="clip", bewegung="Dampf steigt auf"))
    assert k.szenen[1]["bild"]["schritte"][1] == {"vorlage": "bildszene", "datei": "probe/k.png", "ab_satz": 1,
                                                  "bewegung": "rein"}
    assert k.fehlend == 0
    # {"bild": "clip", "motiv": "...", "bewegung": "..."} als erstes Bild -> avatar, fehlend 1
    k = bauen("aid", _mit(6, bild="clip", datei=None, motiv="Ein Brot liegt frisch auf dem Brett.",
                          bewegung="Dampf steigt auf"))
    assert k.szenen[1]["bild"]["schritte"][1] == {"vorlage": "avatar", "ab_satz": 1} and k.fehlend == 1
    # {"bild": "clip", "datei": "probe/k.mp4"} -> {"vorlage": "clipszene", "datei": "probe/k.mp4", ...} ohne bewegung
    k = bauen("aid", _mit(6, bild="clip", datei="probe/k.mp4"))
    schritte = k.szenen[1]["bild"]["schritte"]
    assert schritte[1] == {"vorlage": "clipszene", "datei": "probe/k.mp4", "ab_satz": 1} and k.fehlend == 0
    assert [s.get("bewegung") for s in schritte] == ["raus", None, "rein", "raus", "rein"]   # der Clip zaehlt nicht


def test_folie_mit_feldern():
    # Abschnitt 3 als {"bild": "folie", "folie": "zahl", "felder": {"zahl": "3", "einheit": "Zutaten", ...}}
    felder = {"zahl": "3", "einheit": "Zutaten", "erklaerung": "Mehr braucht ein gutes Brot nicht."}
    k = bauen("aid", _abgewandelt(3, {"sagt": "Mehl, Wasser, Salz.", "bild": "folie", "folie": "zahl",
                                      "felder": felder}))
    schritt = k.szenen[0]["bild"]["schritte"][4]
    assert schritt == {"vorlage": "zahl", "ab_satz": 2, "zahl": "3", "einheit": "Zutaten",
                       "erklaerung": "Mehr braucht ein gutes Brot nicht."}


def test_motiv_datei_ist_die_naht(monkeypatch):
    assert werkbank_kurzform.motiv_datei("aid", 1, 0) is None
    monkeypatch.setattr(werkbank_kurzform, "motiv_datei", lambda a, n, b: f"auftrag/m{n}-{b}.png")
    # Motiv im ersten Bild -> bildszene auftrag/m1-0.png, fehlend 0
    k = bauen("aid", _mit(1, datei=None, motiv="Ein Teig ruht in einer Schuessel auf dem Tisch."))
    assert k.szenen[0]["bild"]["schritte"][0] == {"vorlage": "bildszene", "datei": "auftrag/m1-0.png", "ab_satz": 0,
                                                  "bewegung": "rein"}
    assert k.fehlend == 0


def test_gliederung_vorgabe_und_text():
    k = bauen("aid", KONZEPT)
    assert k.szenen[0]["sprechtext"] == " ".join(a["sagt"] for a in KONZEPT["abschnitte"][:4])
    assert [v["nr"] for v in k.szenen[1]["vorgabe"]] == [5, 6, 7, 8]
    assert k.gliederung["stufen"][0]["szenen"] == [{"kurz": "Der Teig ruht heute Nacht, lange.", "bildart": "slide"},
                                                  {"kurz": "Die Lösung: viel Zeit im Kühlschrank, über Nacht.", "bildart": "slide"}]


# --- ueber den Entwurf hinaus: Avatar, Unterzeile, kurz, reine Funktion, Fehler des Aufrufers ---------------

def test_avatar_mit_unterzeile_auch_als_weiteres_bild():
    # Abschnitt 4: erstes Bild Avatar mit Unterzeile, das zweite ein Avatar aus "weitere"; beide ohne Fahrt
    k = bauen("aid", _mit(4, bild="avatar", datei=None, unterzeile="Ohne Zeit kein Brot",
                          weitere=[{"bild": "avatar", "bei": "dann bleibt"}]))
    schritte = k.szenen[0]["bild"]["schritte"]
    assert schritte[-2:] == [{"vorlage": "avatar", "ab_satz": 3, "unterzeile": "Ohne Zeit kein Brot"},
                             {"vorlage": "avatar", "ab_satz": 3, "ab_wort": 4}]
    assert [s.get("bewegung") for s in schritte] == ["rein", "nah", "raus", "rein", "nah", "nah", "nah", None, None]
    assert [s["bewegung"] for s in k.szenen[1]["bild"]["schritte"]] == ["raus", "rein", "raus", "rein", "raus"]


def test_kurz_sind_die_ersten_acht_woerter():
    k = bauen("aid", _mit(5, sagt="Die Lösung: viel Zeit im Kühlschrank, über Nacht, ganz ohne Mühe."))
    assert k.szenen[1]["kurz"] == "Die Lösung: viel Zeit im Kühlschrank, über Nacht,"
    assert k.gliederung["stufen"][0]["szenen"][1] == {"kurz": k.szenen[1]["kurz"], "bildart": "slide"}


def test_bauen_aendert_die_eingabe_nicht():
    konzept = deepcopy(KONZEPT)
    k = bauen("aid", konzept)
    assert konzept == KONZEPT
    k.szenen[0]["vorgabe"][0]["weitere"][0]["datei"] = "probe/x.png"     # die Vorgabe ist eine tiefe Kopie
    assert konzept == KONZEPT
    assert k.gliederung == {"titel": KONZEPT["thema"], "hook": KONZEPT["hook"],
                            "stufen": [{"name": "Kurzvideo", "szenen": k.gliederung["stufen"][0]["szenen"]}],
                            "fehlt": []}
    erstes = KONZEPT["abschnitte"][0]
    assert k.szenen[0]["vorgabe"][0] == {"nr": 1, **erstes,
                                         "weitere": [{**erstes["weitere"][0], "datei": "probe/x.png"}]}


def test_bauen_wirft_bei_ungeprueftem_konzept():
    konzept = deepcopy(KONZEPT)
    konzept["abschnitte"][0]["weitere"][0]["bei"] = "gibt es nicht"
    with pytest.raises(ValueError):
        bauen("aid", konzept)
