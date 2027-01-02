"""Kurzform der Werkbank (Stufe B, 23.12.2026): Szenen und Schritte aus einem geprueften Kurzvideo-Konzept, ohne
Modell. Alle Konzepte hier sind erfunden (``kurzform_hilfen.KONZEPT`` und Abwandlungen davon)."""
from copy import deepcopy

import pytest

from spaces.marketing.claw import video_saetze
from spaces.marketing.workers import kurzvideo_lesen, werkbank_kurzform
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.werkbank_kurzform import (KurzformFehler, bauen, bewegungen, kurzform, stelle,
                                                        szenen_packen)


@pytest.fixture(autouse=True)
def _lokaler_datenordner(tmp_path, monkeypatch):
    """Kein Test dieser Datei liest den echten lokalen Datenordner (``motiv_datei`` sucht seit Stufe C dort)."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal"))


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


def test_motiv_datei_ist_die_naht(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))                  # leerer lokaler Datenordner (Stufe C)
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


# --- kurzform: Pruefungen vor dem Bau ----------------------------------------------------------------------

def _stichpunkte(sagt: str, n: int) -> dict:
    """Ein Abschnitt als Folie ``stichpunkte`` mit ``n`` kurzen Punkten."""
    return {"sagt": sagt, "bild": "folie", "folie": "stichpunkte",
            "felder": {"ueberschrift": "Was der Teig braucht", "punkte": [f"Punkt {i}" for i in range(1, n + 1)]}}


def test_kurzform_gueltig(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    gefragt = []
    k = kurzform("aid", KONZEPT, lambda nr, n: gefragt.append((nr, n)) or False)
    assert len(k.szenen) == 2 and gefragt == [(1, 2), (2, 2)]
    assert k == bauen("aid", KONZEPT)


def test_uebergabe_felder_stoeren_nicht(tmp_path, monkeypatch):
    # Sales legt eingabe.kurzvideo samt pfad, name und marke an (Uebergabe aus Rowboat, Stufe 4).
    bilder_anlegen(tmp_path, monkeypatch)
    uebergeben = {**deepcopy(KONZEPT), "pfad": "knowledge/Konzepte/Brot.html", "name": "Brot", "marke": "markea"}
    vorher = deepcopy(uebergeben)
    assert kurzform("aid", uebergeben, lambda nr, n: False) == kurzform("aid", deepcopy(KONZEPT), lambda nr, n: False)
    assert uebergeben == vorher


def test_andere_unbekannte_felder_bleiben_ein_fehler(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    with pytest.raises(KurzformFehler) as e:
        kurzform("aid", {**deepcopy(KONZEPT), "pfad": "x", "firma": "markea"}, lambda nr, n: False)
    assert e.value.satz == 'Unbekanntes Feld "firma" im Kurzvideo-Konzept.'


def test_alte_version_erster_satz(tmp_path, monkeypatch):
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", {**KONZEPT, "version": 1}, lambda nr, n: False)
    assert f.value.satz == "Dieses Konzept hat die alte Form (Version 1). Lass es neu schreiben."


def test_satzgrenze_abkuerzung_scheitert(tmp_path, monkeypatch):
    # Abschnitt 4: "Ein Rezept hilft nichts, dann bleibt der Teig flach usw."
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = _mit(4, sagt="Ein Rezept hilft nichts, dann bleibt der Teig flach usw.")
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 4 endet nicht an einer Satzgrenze."


def test_satzgrenze_ordnungszahl_scheitert(tmp_path, monkeypatch):
    # Abschnitt 6 endet auf einer Ordnungszahl ("am 2."), Abschnitt 7 beginnt gross: der Satztrenner trennt dort nicht
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = _mit(6, sagt="Kein Kneten mehr am 2.")
    assert video_saetze.saetze(konzept["abschnitte"][5]["sagt"]) == ["Kein Kneten mehr am 2."]
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 6 endet nicht an einer Satzgrenze."


def test_satz_worte_weichen_ab(tmp_path, monkeypatch):
    # Teilt der Satztrenner ein Wort (hier mit kuenstlich kleiner Satzlaenge), zaehlt die Werkbank andere Woerter
    bilder_anlegen(tmp_path, monkeypatch)
    monkeypatch.setattr(video_saetze, "TEXT_MAX", 5)
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 1: Die Werkbank zählt in \"sagt\" andere Wörter als das Konzept."


def test_datei_fehlt(tmp_path, monkeypatch):
    (bilder_anlegen(tmp_path, monkeypatch) / "c.png").unlink()
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 2: Das Bild probe/c.png gibt es nicht."
    # Pfad nach oben ("probe/../c.png") faellt ebenso durch, schon in der Pruefung des Konzepts (Schritt 1)
    konzept = deepcopy(KONZEPT)
    konzept["abschnitte"][1]["datei"] = "probe/../c.png"
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: False)
    assert f.value.satz.startswith('Abschnitt 2: "datei" muss die Form <ordner>/<pfad> haben')


def test_weiteres_bild_fehlt_und_reihenfolge(tmp_path, monkeypatch):
    # erst das erste Bild, dann die weiteren; Abschnitt 3 vor Abschnitt 5
    ordner = bilder_anlegen(tmp_path, monkeypatch)
    for x in "gj":
        (ordner / f"{x}.png").unlink()
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 3: Das Bild probe/g.png gibt es nicht."


def test_ordner_nicht_freigegeben(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 1: Das Bild probe/a.png gibt es nicht."


def test_clip_ueber_finden_clip(tmp_path, monkeypatch):
    ordner = bilder_anlegen(tmp_path, monkeypatch)
    konzept = _mit(6, bild="clip", datei="probe/k.mp4")
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 6: Den Clip probe/k.mp4 gibt es nicht."
    (ordner / "k.mp4").write_bytes(b"mp4-probe")
    assert kurzform("aid", konzept, lambda nr, n: False).szenen[1]["bild"]["schritte"][1]["vorlage"] == "clipszene"
    # ein Clip mit bewegung hat ein Startbild: das geht ueber finden (probe/k.png gibt es)
    assert kurzform("aid", _mit(6, bild="clip", bewegung="Dampf steigt auf"), lambda nr, n: False).fehlend == 0


def test_folie_zu_eng_neben_grosser_figur(tmp_path, monkeypatch):
    # Abschnitt 3 als stichpunkte mit 4 Punkten; figur_gross immer True (hochkant gross: hoechstens 3 Punkte)
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = _abgewandelt(3, _stichpunkte("Mehl, Wasser, Salz.", 4))
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: True)
    assert f.value.satz.startswith("Abschnitt 3: Die Folie passt nicht ins Hochformat (")
    assert f.value.satz == ("Abschnitt 3: Die Folie passt nicht ins Hochformat (stichpunkte: neben der grossen Figur "
                            "passt hochkant weniger Text, hoechstens 3 Punkte (statt 4); fasse Punkte zusammen oder "
                            "lass welche weg).")
    # dieselbe Folie mit figur_gross False: gueltig
    assert len(kurzform("aid", konzept, lambda nr, n: False).szenen) == 2


def test_folie_zu_eng_in_der_zweiten_szene(tmp_path, monkeypatch):
    # Abschnitt 6 (zweiter Abschnitt der zweiten Szene, dort Schritt 2) als stichpunkte mit 4 Punkten; nur Szene 2
    # zeigt die grosse Figur
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = _abgewandelt(6, _stichpunkte("Kein Kneten mehr am Morgen.", 4))
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", konzept, lambda nr, n: nr == 2)
    assert f.value.satz.startswith("Abschnitt 6: Die Folie passt nicht ins Hochformat (stichpunkte: ")
    assert len(kurzform("aid", konzept, lambda nr, n: nr == 1).szenen) == 2


def test_hochformat_ohne_schrittnummer_erster_abschnitt_der_szene(tmp_path, monkeypatch):
    # Ein Satz ohne "Schritt i" (hier: zu wenige Schritte) gehoert zum ersten Abschnitt der Szene
    bilder_anlegen(tmp_path, monkeypatch)
    echt = werkbank_kurzform.bauen

    def bauen_mit_einem_schritt(auftrag, kurzvideo):
        k = echt(auftrag, kurzvideo)
        k.szenen[1]["bild"]["schritte"] = k.szenen[1]["bild"]["schritte"][:1]
        return k

    monkeypatch.setattr(werkbank_kurzform, "bauen", bauen_mit_einem_schritt)
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 5: Die Folie passt nicht ins Hochformat (Ein Bild braucht 2 bis 16 Schritte)."
    assert ".)." not in f.value.satz


def test_nichts_entsteht_vor_den_pruefungen(tmp_path, monkeypatch):
    gebaut = []
    monkeypatch.setattr(werkbank_kurzform, "bauen", lambda *a: gebaut.append(a))
    # Datei fehlt -> KurzformFehler, bauen nie gerufen
    (bilder_anlegen(tmp_path, monkeypatch) / "n.png").unlink()
    with pytest.raises(KurzformFehler) as f:
        kurzform("aid", KONZEPT, lambda nr, n: False)
    assert f.value.satz == "Abschnitt 8: Das Bild probe/n.png gibt es nicht."
    assert gebaut == []


def test_kurzform_aendert_die_eingabe_nicht(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = deepcopy(KONZEPT)
    kurzform("aid", konzept, lambda nr, n: False)
    assert konzept == KONZEPT
