"""Marketing-Oberflaeche, Kurzform (23.12.2026): die Pruefseite eines Reels. Ein Reel entsteht in einem Stueck aus
dem Konzept und laesst sich nicht Szene fuer Szene aendern: die Seite zeigt je Szene, was das Konzept vorgab, und
statt Wunsch, eigenem Text, Verbessern und Ganz neu den Satz, dass ein Reel im Konzept geaendert wird. Die kleinen
Formulare (Nur Ton neu, Stimme, Aussprache, An Sales) bleiben. Ohne Datenbank: daten.* sind die Attrappen aus
test_oberflaeche_werkbank. Alle Firmen, Videos und Texte sind erfunden; ausgeloest oder versendet wird nichts."""
from __future__ import annotations

import pytest

from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import daten, huelle, werkbank, werkbank_pruefen
from spaces.marketing.api.oberflaeche.werkbank_pruefen import BEI_SALES
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.tests.test_oberflaeche_werkbank import (  # noqa: F401 (Fixtures a, c)
    AID, H, _get, _post, a, c)

EN = {**H, "cookie": "mk_firma=alpha; sprache=en"}
MID = "dddddddd-4444-4444-8444-444444444444"
VORGABE = [{"nr": 1, "sagt": "Der Teig ruht heute Nacht, lange.", "bild": "avatar", "schlagwort": "Über Nacht"},
           {"nr": 2, "sagt": "Mit wenig Hefe wird das Brot luftig.", "bild": "bild", "datei": "probe/c.png",
            "weitere": [{"bild": "bild", "motiv": "Brot auf dem Tisch", "bei": "luftig"}]}]


@pytest.fixture
def feste_uhr(monkeypatch):
    """Fuer Tests, die zwei Seitenaufbauten Zeichen fuer Zeichen vergleichen: die signierten Medienadressen tragen
    int(time.time()) + Gueltigkeit; ueber eine Sekundengrenze hinweg wuerden sie sich unterscheiden. Die Uhr des
    Moduls medien steht still (nur dort, nicht die Uhr des ganzen Prozesses)."""
    import time
    import types
    from spaces.marketing.api.oberflaeche import medien
    jetzt = float(int(time.time()))
    monkeypatch.setattr(medien, "time", types.SimpleNamespace(time=lambda: jetzt))
    return jetzt


def _seite(c) -> str:
    r = _get(c, f"/oberflaeche/werkbank/{AID}")
    assert r.status_code == 200
    return r.text


def test_reel_zeigt_vorgabe_und_satz_statt_verbessern(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.werk["szenen"][2].pop("fehler")                     # fertig ohne Fehler: Nur Ton neu ist erlaubt
    t = _seite(c)
    assert REEL_SATZ in t and 'value="verbessern"' not in t and 'id="wb-ganz-neu"' not in t
    assert 'name="w-3"' not in t and "Figur spricht" in t and "Bild probe/c.png" in t
    assert "Motiv: Brot auf dem Tisch" in t and "Schlagwort: Über Nacht" in t
    assert 'id="wb-ton-3"' in t                           # Nur Ton neu bleibt


def test_ohne_reel_alles_wie_bisher(c, a):
    assert 'value="verbessern"' in _seite(c) and REEL_SATZ not in _seite(c)


def test_reel_ohne_felder_und_marken_der_szenen(c, a):
    """Kein Wunsch, kein eigener Text und keine versteckten Felder f-, v-, ws- an den Szenen; kein grosses Formular."""
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.werk["szenen"][2].update({"sprechtext": "Der Teig ruht heute Nacht, lange.", "text_selbst_fassung": None})
    a.werk["szenen"][2].pop("fehler")
    t = _seite(c)
    for nr in (1, 2, 3):
        assert f'name="w-{nr}"' not in t and f'name="t-{nr}"' not in t
        assert f'name="f-{nr}"' not in t and f'name="v-{nr}"' not in t and f'name="ws-{nr}"' not in t
    assert 'id="wb-abgabe"' not in t and '<div class="reel">' in t
    assert "Vorgabe aus dem Konzept" in t and '<p class="lesetext">Mit wenig Hefe wird das Brot luftig.</p>' in t


def test_reel_bilder_in_reihenfolge(c, a):
    """Erstes Bild, dann weitere; datei vor motiv; Folie mit Art; Clip mit Datei."""
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = [
        *VORGABE,
        {"nr": 3, "sagt": "Eine Zahl zum Merken hier.", "bild": "folie", "folie": "zahl",
         "felder": {"zahl": "12", "einheit": "Stunden"}},
        {"nr": 4, "sagt": "Zum Schluss der Anschnitt am Tisch.", "bild": "clip", "datei": "probe/d.mp4",
         "weitere": [{"bild": "avatar", "bei": "Tisch"}]}]
    t = _seite(c)
    bild, motiv = t.index("Bild probe/c.png"), t.index("Motiv: Brot auf dem Tisch")
    folie, clip = t.index("Folie Zahl"), t.index("Clip probe/d.mp4")
    assert t.index("Figur spricht") < bild < motiv < folie < clip < t.rindex("Figur spricht")


def test_reel_vorgabe_wird_escaped(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = [
        {"nr": 1, "sagt": "Der <b>Teig</b> ruht.", "bild": "bild", "datei": "probe/<i>.png",
         "schlagwort": "<script>x</script>",
         "weitere": [{"bild": "bild", "motiv": "Brot & <u>Tisch</u>"}]},
        {"nr": 2, "sagt": "Noch ein Satz.", "bild": "folie", "folie": "<s>"}]
    t = _seite(c)
    assert "Der &lt;b&gt;Teig&lt;/b&gt; ruht." in t and "<b>Teig" not in t
    assert "probe/&lt;i&gt;.png" in t and "&lt;script&gt;x&lt;/script&gt;" in t and "<script>x" not in t
    assert "Brot &amp; &lt;u&gt;Tisch&lt;/u&gt;" in t and "Folie &lt;s&gt;" in t


def test_reel_ohne_vorgabe_leer(c, a):
    """Eine Szene ohne (oder mit kaputter) Vorgabe zeigt keinen Vorgabe-Teil; die Seite steht trotzdem."""
    a.reel = True
    a.werk["szenen"][0]["vorgabe"] = "kaputt"
    a.werk["szenen"][1]["vorgabe"] = [None, 3, {"nr": 1}]
    a.werk["szenen"][2]["vorgabe"] = None
    t = _seite(c)
    assert "Vorgabe aus dem Konzept" not in t and REEL_SATZ in t
    a.werk["szenen"][2]["vorgabe"] = {"nr": 1, "sagt": "Als Objekt statt als Liste.", "bild": "avatar"}
    t = _seite(c)
    assert "Vorgabe aus dem Konzept" not in t and "Als Objekt statt als Liste." not in t


def test_reel_vorgabe_mit_falschen_typen(c, a):
    """weitere als Text und sagt ohne Text: was lesbar ist, steht da, der Rest faellt weg; die Seite steht."""
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = [
        {"nr": 1, "sagt": "Erst ein ganz normaler Satz.", "bild": "bild", "datei": "probe/e.png",
         "weitere": "probe/f.png"},
        {"nr": 2, "sagt": 42, "bild": "bild", "motiv": "Ein Korb mit Broetchen"},
        {"nr": 3, "sagt": ["kein", "Text"], "bild": "avatar"}]
    t = _seite(c)
    assert "Bild probe/e.png" in t and "probe/f.png" not in t
    assert "Motiv: Ein Korb mit Broetchen" in t and '<p class="lesetext">42</p>' not in t
    assert "Figur spricht" in t and "kein" not in t.split("Vorgabe aus dem Konzept", 1)[1].split("</ol>", 1)[0]


def test_reel_hinweis_oben_ist_der_satz(c, a):
    """Offenes Reel: oben steht der Satz des Reels (einmal auf der Seite) statt "Wunsch aufschreiben, Verbessern"."""
    a.reel = True
    t = _seite(c)
    assert werkbank_pruefen.TEXTE["de"]["hinweis"] not in t
    assert f'<p class="untertitel">{REEL_SATZ}</p>' in t and t.count(REEL_SATZ) == 1
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    satz = werkbank_pruefen.TEXTE["en"]["reel_satz"]
    assert werkbank_pruefen.TEXTE["en"]["hinweis"] not in t
    assert f'<p class="untertitel">{satz}</p>' in t and t.count(satz) == 1


def test_reel_beendet_nicht_gesendet_hinweis_ist_der_satz(c, a):
    """Beendet, aber nicht gesendet (nur lesen): auch dann steht oben der Satz des Reels, einmal, ohne Wunsch-Hinweis;
    die lange Form zeigt im selben Stand wie bisher ihren Hinweis."""
    for stand in ("abgebrochen", "fertig"):
        a.stand, a.reel = stand, None
        lang = _seite(c)
        assert f'<p class="untertitel">{werkbank_pruefen.TEXTE["de"]["hinweis"]}</p>' in lang and REEL_SATZ not in lang
        a.reel = True
        t = _seite(c)
        assert '<div class="nur-lesen">' in t
        assert werkbank_pruefen.TEXTE["de"]["hinweis"] not in t
        assert f'<p class="untertitel">{REEL_SATZ}</p>' in t and t.count(REEL_SATZ) == 1
        t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
        satz = werkbank_pruefen.TEXTE["en"]["reel_satz"]
        assert werkbank_pruefen.TEXTE["en"]["hinweis"] not in t and t.count(satz) == 1


def test_reel_gesendet_hinweis_gesendet(c, a):
    a.reel, a.gesendet = True, True
    t = _seite(c)
    assert f'<p class="untertitel">{werkbank_pruefen.TEXTE["de"]["hinweis_gesendet"]}</p>' in t
    assert REEL_SATZ not in t and werkbank_pruefen.TEXTE["de"]["hinweis"] not in t


def test_lange_form_hinweis_unveraendert(c, a):
    t = _seite(c)
    assert f'<p class="untertitel">{werkbank_pruefen.TEXTE["de"]["hinweis"]}</p>' in t and REEL_SATZ not in t
    a.reel = False
    assert f'<p class="untertitel">{werkbank_pruefen.TEXTE["de"]["hinweis"]}</p>' in _seite(c)


def test_reel_ohne_chip_braucht_wunsch(c, a):
    """Szene 2 der Attrappe ist aufgegeben: die lange Form zeigt den Chip, ein Reel nur die rote Zeile mit dem Grund."""
    assert "braucht deinen Wunsch" in _seite(c)
    a.reel = True
    t = _seite(c)
    assert "braucht deinen Wunsch" not in t and '<p class="fehler">Zweimal durchgefallen.</p>' in t


def test_reel_kleine_knoepfe_wie_lange_form(c, a):
    """Gleicher Stand: Nur Ton neu und Fertig, an Sales stehen beim Reel genau dort, wo die lange Form sie zeigt;
    Wuensche speichern gibt es beim Reel nicht."""
    a.werk.update({"alle_fertig": True, "video_fassung": 2})
    a.werk["szenen"][2].pop("fehler")
    a.werk["szenen"][0]["stand"] = "fertig"
    lang = _seite(c)
    a.reel = True
    reel = _seite(c)
    knopf = f'formaction="/oberflaeche/werkbank/{AID}/wuensche" class="leise">Wünsche speichern</button>'
    assert knopf in lang and knopf not in reel and f"/oberflaeche/werkbank/{AID}/wuensche" not in reel
    for nr in (1, 2, 3):
        assert (f'form="wb-ton-{nr}"' in lang) == (f'form="wb-ton-{nr}"' in reel)
        assert (f'id="wb-ton-{nr}"' in lang) == (f'id="wb-ton-{nr}"' in reel)
    assert 'form="wb-ton-1"' in reel and 'form="wb-ton-3"' in reel and "Nur Ton neu" in reel
    assert 'form="wb-an-sales"' in lang and 'form="wb-an-sales"' in reel and 'id="wb-an-sales"' in reel
    assert "Fertig, an Sales" in reel


def test_reel_fertig_an_sales_bleibt(c, a):
    a.reel = True
    a.werk.update({"alle_fertig": True, "video_fassung": 2})
    a.werk["szenen"][2].pop("fehler")
    t = _seite(c)
    assert 'form="wb-an-sales"' in t and 'id="wb-an-sales"' in t and "Fertig, an Sales" in t
    assert 'value="verbessern"' not in t


def test_reel_gesendet_nur_lesen_mit_vorgabe(c, a):
    a.reel = True
    a.gesendet = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    t = _seite(c)
    assert '<div class="nur-lesen">' in t and "Bild probe/c.png" in t
    assert '<div class="reel">' not in t and 'id="wb-an-sales"' not in t


def test_reel_nur_bei_true(c, a):
    """Nur reel is True gilt; ein anderer Wert (auch "true" als Text) laesst die Seite wie bisher."""
    for wert in (False, "true", 1):
        a.reel = wert
        t = _seite(c)
        assert 'value="verbessern"' in t and REEL_SATZ not in t


def test_anzeigenamen_der_hochformat_vorlagen():
    assert {"bildszene", "avatar", "clipszene"} <= set(werkbank.VORLAGEN)
    for s in ("de", "en"):
        assert all(werkbank.TEXTE[s][f"v_{v}"] for v in ("bildszene", "avatar", "clipszene"))
    assert [werkbank.TEXTE["de"][f"v_{v}"] for v in ("bildszene", "avatar", "clipszene")] == [
        "Bild", "Figur spricht", "Clip"]
    assert [werkbank.TEXTE["en"][f"v_{v}"] for v in ("bildszene", "avatar", "clipszene")] == [
        "Image", "Presenter speaks", "Clip"]


def _motiv(**mehr) -> dict:
    """Stand der Bildauftraege, wie pult_werk ihn beim Reel unter motive meldet (video_motive, 120)."""
    zeile = {"id": MID, "abschnitt": 2, "bild": 1, "stand": "fertig", "fassung": 1, "motiv": "Brot auf dem Tisch",
             "fehler": None, "erledigt": True, **mehr}
    return {"motive": [zeile], "frist_abgelaufen": False, "vergeben": True}


def _reel_mit_motiv(a, **mehr):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.motive = _motiv(**mehr)


def test_reel_motiv_stand_und_bild_neu(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.motive = {"motive": [{"id": MID, "abschnitt": 2, "bild": 1, "stand": "fertig", "fassung": 1,
                            "motiv": "Brot auf dem Tisch", "fehler": None, "erledigt": True}],
                "frist_abgelaufen": False, "vergeben": True}
    t = _seite(c)
    assert "erzeugt" in t and 'form="wb-motiv-2-1"' in t and 'id="wb-motiv-2-1"' in t
    assert "ohne neues Sprechen" in t
    # Stand direkt unter der Motiv-Zeile, dann Knopf und Satz; das Formular nach dem grossen mit Marke und Weg
    motiv = t.index("Motiv: Brot auf dem Tisch")
    assert t.index('<p class="meta">erzeugt</p>', motiv) < t.index('form="wb-motiv-2-1"', motiv)
    assert (f'<form id="wb-motiv-2-1" method="post" action="/oberflaeche/werkbank/{AID}/motiv/2/1/neu">'
            f'<input type="hidden" name="csrf" value="{huelle.csrf_marke()}">'
            f'<input type="hidden" name="v" value="{werkbank_pruefen.video_marke(a.werk)}"></form>') in t
    assert ('<button type="submit" form="wb-motiv-2-1" class="leise">Bild neu</button>' in t
            and werkbank_pruefen.TEXTE["de"]["motiv_neu_satz"] in t)


def test_bild_neu_nicht_waehrend_es_entsteht(c, a):
    for stand, text in (("in_arbeit", "entsteht gerade"), ("offen", "wartet auf die Bilderzeugung")):
        _reel_mit_motiv(a, stand=stand, erledigt=False)
        t = _seite(c)
        assert f'<p class="meta">{text}</p>' in t
        assert 'form="wb-motiv-2-1"' not in t and 'id="wb-motiv-2-1"' not in t and "Bild neu" not in t


def test_bild_neu_gescheitert_zeigt_grund_escaped(c, a):
    _reel_mit_motiv(a, stand="gescheitert", fehler="<b>x")
    t = _seite(c)
    assert "nicht gelungen: &lt;b&gt;x" in t and "<b>x" not in t
    assert 'form="wb-motiv-2-1"' in t and 'id="wb-motiv-2-1"' in t
    _reel_mit_motiv(a, stand="gescheitert", fehler=None)          # ohne Grund: nur "nicht gelungen"
    t = _seite(c)
    assert '<p class="meta">nicht gelungen</p>' in t and 'form="wb-motiv-2-1"' in t


def test_bild_neu_nur_wo_die_api_es_nimmt(c, a):
    """Kein Knopf: gesendet, beendet, anderer Auftragsstand, Gliederung geplant, unbekannter Stand. Der Stand steht
    trotzdem da (gesendet und beendet: nur lesen)."""
    for aendern in ({"gesendet": True}, {"stand": "abgebrochen"}, {"stand": "offen"}, {"stand": "in_arbeit"}):
        a.gesendet, a.stand = False, "werkbank"
        _reel_mit_motiv(a)
        for name, wert in aendern.items():
            setattr(a, name, wert)
        t = _seite(c)
        assert 'form="wb-motiv-2-1"' not in t and 'id="wb-motiv-2-1"' not in t, aendern
        assert '<p class="meta">erzeugt</p>' in t, aendern
    a.gesendet, a.stand = False, "werkbank"
    for stand in BEI_SALES:                                       # bei Sales: der Knopf holt es zurueck (wie 120)
        a.stand = stand
        assert 'id="wb-motiv-2-1"' in _seite(c)
    a.stand = "werkbank"
    a.werk["gliederung_stand"] = "geplant"
    assert 'id="wb-motiv-2-1"' not in _seite(c)
    a.werk["gliederung_stand"] = "text_ok"
    _reel_mit_motiv(a, stand="verloren")
    t = _seite(c)
    assert 'id="wb-motiv-2-1"' not in t and "verloren" not in t


def test_motiv_ohne_passendes_bild_zeigt_nichts(c, a):
    """Ein Bildauftrag zu einem Bild, das die Vorgabe nicht hat (oder ohne Motiv-Zeile), bekommt weder Stand noch
    Knopf; kaputte Eintraege fallen weg."""
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    a.motive = {"motive": [{"abschnitt": 2, "bild": 0, "stand": "fertig"},          # Bild 0 hat nur datei
                           {"abschnitt": 9, "bild": 1, "stand": "fertig"},          # kein Abschnitt 9
                           {"abschnitt": "2", "bild": 1, "stand": "fertig"}, None, "x"],
                "frist_abgelaufen": False, "vergeben": False}
    t = _seite(c)
    assert "wb-motiv-" not in t and '<p class="meta">erzeugt</p>' not in t
    a.motive = {"motive": "kaputt"}
    assert "wb-motiv-" not in _seite(c)


def test_reel_ohne_motive_wie_bisher(c, a, feste_uhr):
    """Ein Reel ohne Bildauftraege (leerer Stand, kaputter Stand oder kein Schluessel) zeigt genau dieselbe Seite."""
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    vorher = _seite(c)
    for motive in ({"motive": [], "frist_abgelaufen": False, "vergeben": False}, {}, {"motive": None}):
        a.motive = motive
        assert _seite(c) == vorher


def test_bild_neu_post_ruft_den_pult_weg(c, a):
    _reel_mit_motiv(a)
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 303
    assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=motiv_neu&s=3#szene-3"
    assert a.von("werk_motiv_neu") == [("alpha", AID, 2, 1)] and a.schreibend() == {"werk_motiv_neu"}
    t = _get(c, r.headers["location"]).text
    assert '<p class="meldung">Das Bild wird neu erzeugt.</p>' in t


def test_bild_neu_alte_marke_ruft_nichts(c, a):
    _reel_mit_motiv(a)
    for v in ("alt", ""):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": v})
        assert r.status_code == 303 and "m=entschieden" in r.headers["location"]
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)}, csrf=False)
    assert r.status_code in (401, 403, 422) and a.schreibend() == set()


def test_bild_neu_falsche_zahlen_ruft_nichts(c, a):
    _reel_mit_motiv(a)
    v = werkbank_pruefen.video_marke(a.werk)
    for abschnitt, bild in (("0", "1"), ("01", "1"), ("100", "1"), ("2", "10"), ("2", "x"), ("2", "-1")):
        r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/{abschnitt}/{bild}/neu", {"v": v})
        assert r.status_code in (404, 422), (abschnitt, bild)
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/0/neu", {"v": v})      # Paar ohne Knopf auf der Seite
    assert r.status_code == 422 and "Das Bild kann gerade nicht neu erzeugt werden." in r.text
    assert a.schreibend() == set()


def test_bild_neu_doppelklick_meldet_dass_es_entsteht(c, a):
    """Doppelt gedrueckt: der erste Klick hat das Bild auf offen gesetzt (die Marke des Videos bleibt gleich). Der
    zweite endet nicht auf der Absage, sondern auf derselben Meldung wie der erste, und schickt nichts."""
    for stand in ("offen", "in_arbeit"):
        _reel_mit_motiv(a, stand=stand, erledigt=False)
        r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
        assert r.status_code == 303, stand
        assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=motiv_neu&s=3#szene-3"
        assert '<p class="meldung">Das Bild wird neu erzeugt.</p>' in _get(c, r.headers["location"]).text
    a.werk["szenen"][2]["vorgabe"] = None                 # Szene im frischen Stand nicht zu finden: die Seite selbst
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=motiv_neu"
    assert a.schreibend() == set()


def test_motiv_text_feindlich_mit_stand_und_knopf(c, a):
    """Feindlicher Text im Motiv eines Bildes mit Stand und Knopf: escaped, nie roh."""
    _reel_mit_motiv(a)
    a.werk["szenen"][2]["vorgabe"] = [VORGABE[0], {**VORGABE[1], "weitere": [
        {"bild": "bild", "motiv": '<i>"x', "bei": "luftig"}]}]
    t = _seite(c)
    assert "Motiv: &lt;i&gt;&quot;x" in t and '<i>"x' not in t and "<i>" not in t
    teil = t[t.index("Motiv: &lt;i&gt;&quot;x"):]
    assert teil.index('<p class="meta">erzeugt</p>') < teil.index('form="wb-motiv-2-1"')


def test_bild_neu_doppelklick_echt_mit_zwei_klicks(c, a):
    """Erster Klick ruft den Pult-Weg (die Attrappe setzt danach offen wie video_motiv_neu), der zweite nicht."""
    _reel_mit_motiv(a)
    v = werkbank_pruefen.video_marke(a.werk)
    assert _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": v}).status_code == 303
    a.motive = _motiv(stand="offen", erledigt=False, fassung=2)
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": v})
    assert r.status_code == 303 and "m=motiv_neu" in r.headers["location"]
    assert a.von("werk_motiv_neu") == [("alpha", AID, 2, 1)]


def test_bild_neu_frischer_stand_ohne_knopf_ruft_nichts(c, a):
    """Das Video ist gesendet, es ist kein Reel, das Paar gibt es nicht oder die Gliederung ist geplant: die Seite mit
    dem Satz, ohne Aufruf; auch wenn das Bild dabei offen oder in Arbeit waere (gesendet, kein Reel)."""
    for aendern in ({"gesendet": True}, {"reel": None}, {"gesendet": True, "motive": _motiv(stand="in_arbeit")},
                    {"reel": None, "motive": _motiv(stand="offen")}, {"motive": _motiv(bild=2)}):
        _reel_mit_motiv(a)
        a.gesendet = False
        for name, wert in aendern.items():
            setattr(a, name, wert)
        r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
        assert r.status_code == 422 and "Das Bild kann gerade nicht neu erzeugt werden." in r.text, aendern
        assert f'href="/oberflaeche/werkbank/{AID}"' in r.text
    assert a.schreibend() == set()


def test_bild_neu_abgelehnt_zeigt_den_satz(c, a):
    _reel_mit_motiv(a)
    a.ok = False
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 422 and "Das Bild kann gerade nicht neu erzeugt werden." in r.text
    a.ok = True
    a.fehler["werk_motiv_neu"] = daten.DatenFehler("abgelehnt", "Das Bild kann gerade nicht neu erzeugt werden", 409)
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 422 and "Das Bild kann gerade nicht neu erzeugt werden." in r.text
    a.fehler["werk_motiv_neu"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 503
    r = c.post(f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", follow_redirects=False,
               headers={**H, "cookie": "mk_firma=alpha; sprache=en"},
               data={"csrf": huelle.csrf_marke(), "v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 503
    a.fehler.pop("werk_motiv_neu")
    a.ok = False
    r = c.post(f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", follow_redirects=False,
               headers={**H, "cookie": "mk_firma=alpha; sprache=en"},
               data={"csrf": huelle.csrf_marke(), "v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 422 and "The image cannot be generated again right now." in r.text


def test_ohne_reel_kein_motivknopf(c, a, feste_uhr):
    """Lange Form: die Seite bleibt Zeichen fuer Zeichen dieselbe, auch wenn (unerwartet) motive dabei waere; der Weg
    ruft nichts."""
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    vorher = _seite(c)
    a.motive = _motiv()
    t = _seite(c)
    assert t == vorher and "wb-motiv-" not in t and "Bild neu" not in t
    r = _post(c, f"/oberflaeche/werkbank/{AID}/motiv/2/1/neu", {"v": werkbank_pruefen.video_marke(a.werk)})
    assert r.status_code == 422 and a.schreibend() == set()


def test_bild_neu_englisch(c, a):
    _reel_mit_motiv(a)
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert '<p class="meta">generated</p>' in t and ">New image</button>" in t
    assert werkbank_pruefen.TEXTE["en"]["motiv_neu_satz"] in t
    _reel_mit_motiv(a, stand="gescheitert", fehler="Zu dunkel")
    assert "failed: Zu dunkel" in c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text


def test_texte_bild_neu():
    for s in ("de", "en"):
        assert all(werkbank_pruefen.TEXTE[s][k] for k in ("motiv_neu", "motiv_neu_satz", "m_motiv_neu", "mo_offen",
                                                          "mo_in_arbeit", "mo_fertig", "mo_gescheitert"))
    de = werkbank_pruefen.TEXTE["de"]
    assert (de["motiv_neu"], de["m_motiv_neu"], de["mo_gescheitert"]) == (
        "Bild neu", "Das Bild wird neu erzeugt.", "nicht gelungen: {fehler}")
    assert de["motiv_neu_satz"] == ("Erzeugt dieses Bild neu, auf diesem Rechner. Danach wird die Szene ohne neues "
                                    "Sprechen neu gebaut.")


def test_motiv_neu_erlaubt():
    erlaubt = werkbank_pruefen.motiv_neu_erlaubt
    for stand in ("fertig", "gescheitert"):
        assert erlaubt({"stand": stand}, "werkbank", True)
        assert not erlaubt({"stand": stand}, "werkbank", False)
        assert not erlaubt({"stand": stand}, "abgebrochen", True)
    for stand in ("offen", "in_arbeit", None, "x"):
        assert not erlaubt({"stand": stand}, "werkbank", True)


def test_daten_motiv_neu_bis_zur_funktion(monkeypatch):
    """daten.werk_motiv_neu ruft den Pult-Weg aus der API mit den Zahlen als Text; false -> abgelehnt (409)."""
    monkeypatch.setenv(daten.PULT_ENV, "pult")
    sql, gepruefte = [], []
    monkeypatch.setattr(werkbank_api, "_pult_werk",
                        lambda a_, m: gepruefte.append(("mandant", a_, m)) or {"mandant": m, "form": "kurz"})
    monkeypatch.setattr(werkbank_api, "_gesendet", lambda a_: gepruefte.append(("gesendet", a_)) or False)
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: sql.append(f()) or {"ok": True})
    assert daten.werk_motiv_neu("alpha", AID, 2, 1) is True
    assert sql == [f"SELECT marketing.video_motiv_neu('{AID}'::uuid, 2, 1) AS ok"]
    assert gepruefte == [("mandant", AID, "alpha"), ("gesendet", AID)]
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: {"ok": False})
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_motiv_neu("alpha", AID, 2, 1)
    assert f.value.art == "abgelehnt" and f.value.status == 409


def test_reel_englisch(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert "You change a reel in its concept and hand it to the workbench again." in t
    assert "Brief from the concept" in t and "Presenter speaks" in t and "Image probe/c.png" in t
    assert "Motif: Brot auf dem Tisch" in t and "Keyword: Über Nacht" in t


# --- Hinweise des Reel-Wegs (Schlusswelle Plan B): der gespeicherte Satz steht escaped unter der Leiste ----------
# Der Arbeiter meldet sie mit c.hinweis (werkbank_arbeiter): kurzform_bilder_fehlen, kurzform_motive_bestellen,
# kurzform_bilderzeugung, kurzform_laenge, kurzform_datenbank, motiv_neu_<8 hex>_f<Fassung>,
# motiv_fehlt_<8 hex>_f<Fassung> und stimme_nur_lokal_<JJJJ_MM_TT>. Die Attrappe hat Szenen und keinen Stand der
# Bildauftraege: kurzform_datenbank (nur ohne Szenen) steht darum in einem eigenen Test.

REEL_HINWEISE = [
    ("kurzform_bilder_fehlen", "Es fehlen 2 Bilder <b>jetzt</b>."),
    ("kurzform_motive_bestellen", "Die Werkbank konnte die Bilder nicht bestellen & so."),
    ("kurzform_bilderzeugung", "Die Bilderzeugung lief nicht. „Bild neu“ <i>hilft</i>."),
    ("kurzform_laenge", "Das Video ist 41 Sekunden lang, das Konzept nennt <30>."),
    ("motiv_neu_dddddddd_f2", "Das neue Bild für Abschnitt 2 <s>ist</s> nicht gelungen."),
    ("motiv_fehlt_dddddddd_f1", "1 Bild aus einem Motiv <em>fehlt</em>."),
    ("stimme_nur_lokal_2026_12_15", "Die Werkbank soll nur lokal sprechen <u>hier</u>."),
]


def _hinweis_zeile(satz: str) -> str:
    return f'<p class="hinweis">{huelle.e(satz)}</p>'


def test_reel_hinweise_zeigen_den_gespeicherten_satz_escaped(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    a.reel = True
    a.zaehler = {"hinweise": [{"key": k, "satz": s} for k, s in REEL_HINWEISE]}
    t = _seite(c)
    for _key, satz in REEL_HINWEISE:
        assert _hinweis_zeile(satz) in t, satz
        assert satz not in t                                   # nie roh
    # in der Reihenfolge der Ablage
    stellen = [t.index(_hinweis_zeile(s)) for _k, s in REEL_HINWEISE]
    assert stellen == sorted(stellen)


def test_reel_hinweis_nur_lokal_nur_von_heute(c, a, monkeypatch):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    a.reel = True
    satz = "Die Werkbank soll nur lokal sprechen."
    a.zaehler = {"hinweise": [{"key": "stimme_nur_lokal_2026_12_14", "satz": satz}]}
    assert satz not in _seite(c)
    a.zaehler = {"hinweise": [{"key": "stimme_nur_lokal_2026_12_15", "satz": satz}]}
    assert _hinweis_zeile(satz) in _seite(c)


@pytest.mark.parametrize("key", ["kurzformx", "kurzform", "motiv_neu_dddddddd", "motiv_neu_DDDDDDDD_f1",
                                 "motiv_neu_ddddddd_f1", "motiv_neu_dddddddd_f1_x", "stimme_nur_lokal_2026_12_15x",
                                 "motiv_fehlt_dddddddd", "motiv_fehlt_DDDDDDDD_f1", "motiv_weg_dddddddd_f1",
                                 "stimme_nur_lokal", "gliederung_f1", "budget_2026_12_15", "szene_s1_f1"])
def test_fremde_schluessel_zeigen_keinen_satz(c, a, monkeypatch, key):
    from datetime import date
    monkeypatch.setattr(werkbank_pruefen, "_heute", lambda: date(2026, 12, 15))
    a.reel = True
    a.zaehler = {"hinweise": [{"key": key, "satz": "Ein fremder Satz."}]}
    assert "Ein fremder Satz." not in _seite(c)


def test_reel_hinweis_ohne_satz_oder_kaputt_zeigt_nichts(c, a):
    a.reel = True
    leer = _seite(c)
    for zaehler in ({"hinweise": [{"key": "kurzform_laenge"}]},
                    {"hinweise": [{"key": "kurzform_laenge", "satz": "  "}]},
                    {"hinweise": [{"key": "kurzform_laenge", "satz": 42}]}, {"hinweise": [None, "x", 3]},
                    {"hinweise": "kaputt"}):
        a.zaehler = zaehler
        assert _seite(c).count('class="hinweis"') == leer.count('class="hinweis"')


def test_reel_hinweis_doppelt_nur_einmal_und_nicht_wenn_gesendet(c, a):
    a.reel = True
    satz = "Das Video ist 41 Sekunden lang, das Konzept nennt 30."
    a.zaehler = {"hinweise": [{"key": "kurzform_laenge", "satz": satz}, {"key": "kurzform_laenge", "satz": satz}]}
    assert _seite(c).count(satz) == 1
    a.gesendet = True
    assert satz not in _seite(c)


def test_bezahlt_trotz_schalter_steht_als_fehler_der_szene(c, a):
    """Der Satz "bezahlt trotz Schalter" ist kein Hinweis des Werks: der Arbeiter meldet ihn als Fehler der Szene
    (szene_fehler), und die Seite zeigt ihn dort escaped, beim Reel wie bei der langen Form."""
    satz = ("Der Sprech-Dienst hat trotz Schalter mit der bezahlten Stimme gesprochen. Die Szene ist "
            "angehalten.")
    a.reel = True
    a.werk["szenen"][2]["fehler"] = satz
    assert huelle.e(satz) in _seite(c)


def test_lange_form_ohne_diese_schluessel_wie_bisher(c, a, feste_uhr):
    """Lange Form mit bekannten und fremden Schluesseln: die Seite ist dieselbe wie ohne die fremden."""
    alt = [{"key": "budget_2026_12_15", "satz": "x"}, {"key": "gliederung_f1", "satz": "Gliederung kam nicht."},
           {"key": "szene_s1_f1", "satz": "Szene 1 kam nicht."}]
    a.zaehler = {"hinweise": []}
    ohne = _seite(c)
    a.zaehler = {"hinweise": alt}
    assert _seite(c) == ohne


FEHLEN = "2 Bilder aus Motiven fehlen. An ihrer Stelle spricht die Figur, oder das Bild davor bleibt stehen."


def test_bilder_fehlen_nur_solange_ein_bild_nicht_fertig_ist(c, a):
    """kurzform_bilder_fehlen gilt, solange im Stand der Bildauftraege ein Bild nicht fertig ist; ohne Stand wie
    gespeichert. Hat "Bild neu" alle Bilder ersetzt, verschwindet der Hinweis; andere Hinweise bleiben."""
    hinweise = {"hinweise": [{"key": "kurzform_bilder_fehlen", "satz": FEHLEN},
                             {"key": "kurzform_laenge", "satz": "Das Video ist 41 Sekunden lang."}]}
    a.reel, a.zaehler = True, hinweise
    assert _hinweis_zeile(FEHLEN) in _seite(c)                              # ohne Stand: wie gespeichert
    for stand in ("gescheitert", "offen", "in_arbeit"):
        _reel_mit_motiv(a, stand=stand, erledigt=False)
        assert _hinweis_zeile(FEHLEN) in _seite(c), stand
    _reel_mit_motiv(a)                                                      # alle fertig
    t = _seite(c)
    assert FEHLEN not in t and _hinweis_zeile("Das Video ist 41 Sekunden lang.") in t
    zweites = {"id": "eeeeeeee-5555-4555-8555-555555555555", "abschnitt": 1, "bild": 0, "stand": "gescheitert",
               "fassung": 1, "motiv": "Ofen", "fehler": None, "erledigt": True}
    a.motive["motive"].append(zweites)                                      # eines von zweien fehlt noch
    assert _hinweis_zeile(FEHLEN) in _seite(c)


NEU = "Das neue Bild für Abschnitt 2 ist nicht gelungen. Das bisherige bleibt."
FEHLT = "1 Bild aus einem Motiv fehlt. An seiner Stelle spricht die Figur, oder das Bild davor bleibt stehen."


@pytest.mark.parametrize("art, satz", [("neu", NEU), ("fehlt", FEHLT)])
def test_motiv_hinweis_nur_solange_seine_fassung_gilt(c, a, art, satz):
    """motiv_(neu|fehlt)_<id8>_f<n> gilt, solange das Motiv mit dieser Kennung im Stand noch Fassung n hat. Steht es
    auf einer hoeheren Fassung (Bild neu noch einmal gedrueckt), verschwindet der Hinweis. Ohne Stand, oder wenn die
    Kennung im Stand fehlt, wie gespeichert."""
    a.reel = True
    a.zaehler = {"hinweise": [{"key": f"motiv_{art}_dddddddd_f2", "satz": satz}]}
    assert _hinweis_zeile(satz) in _seite(c)                               # ohne Stand
    _reel_mit_motiv(a, fassung=2)
    assert _hinweis_zeile(satz) in _seite(c)                               # dieselbe Fassung
    _reel_mit_motiv(a, fassung=3)
    assert satz not in _seite(c)                                           # hoehere Fassung: vorbei
    _reel_mit_motiv(a, fassung=3, id="eeeeeeee-5555-4555-8555-555555555555")
    assert _hinweis_zeile(satz) in _seite(c)                               # Kennung nicht im Stand
    _reel_mit_motiv(a, fassung=3, id="DDDDDDDD-4444-4444-8444-444444444444")
    assert satz not in _seite(c)                                           # Kennung ohne Ruecksicht auf Gross/klein


def test_kurzform_datenbank_nur_ohne_szenen(c, a):
    """Der Hinweis "versucht es weiter" gilt, solange das Werk keine Szenen hat; hat die Datenbank das Reel
    angenommen, verschwindet er."""
    satz = "Die Datenbank nimmt das Reel <gerade> nicht an. Die Werkbank versucht es weiter."
    a.reel = True
    a.zaehler = {"hinweise": [{"key": "kurzform_datenbank", "satz": satz}]}
    a.werk["szenen"] = []
    assert _hinweis_zeile(satz) in _seite(c)
    a.werk.pop("szenen")
    assert _hinweis_zeile(satz) in _seite(c)
    a.werk["szenen"] = [{"nr": 1, "stand": "geplant", "kurz": "Eins"}]
    assert huelle.e(satz) not in _seite(c)


# --- Schlusswelle Plan C: keine Weitergabe, solange ein Bild aussteht; Datenbank-Hinweis der Bildauftraege -------
# Dieselbe Regel wie die API (claw.werkbank_grenzen.bild_kommt): offen, in Arbeit, oder fertig und nicht eingesetzt.

from spaces.marketing.claw.werkbank_grenzen import SATZ_BILD_KOMMT  # noqa: E402


def _fertiges_reel(a, **motiv):
    _reel_mit_motiv(a, **motiv)
    a.werk.update({"alle_fertig": True, "video_fassung": 2})
    a.werk["szenen"][2].pop("fehler", None)


@pytest.mark.parametrize("motiv", [{"stand": "offen", "erledigt": False}, {"stand": "in_arbeit", "erledigt": False},
                                   {"stand": "fertig", "erledigt": False}, {"stand": "fertig", "erledigt": None}],
                         ids=["offen", "in_arbeit", "fertig_ungesehen", "fertig_ohne_wert"])
def test_reel_bild_kommt_keine_weitergabe_und_der_satz(c, a, motiv):
    _fertiges_reel(a, fassung=2, **motiv)
    t = _seite(c)
    assert 'form="wb-an-sales"' not in t and 'id="wb-an-sales"' not in t and "Fertig, an Sales" not in t
    assert _hinweis_zeile(SATZ_BILD_KOMMT) in t and t.count(SATZ_BILD_KOMMT) == 1
    assert werkbank_pruefen.TEXTE["de"]["bild_kommt"] == SATZ_BILD_KOMMT
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert werkbank_pruefen.TEXTE["en"]["bild_kommt"] in t and SATZ_BILD_KOMMT not in t


@pytest.mark.parametrize("motiv", [{}, {"stand": "gescheitert", "erledigt": True},
                                   {"stand": "gescheitert", "erledigt": False}],
                         ids=["fertig_eingesetzt", "gescheitert_gesehen", "gescheitert_ungesehen"])
def test_reel_ohne_wartendes_bild_gibt_weiter(c, a, motiv):
    _fertiges_reel(a, **motiv)
    t = _seite(c)
    assert 'form="wb-an-sales"' in t and 'id="wb-an-sales"' in t and SATZ_BILD_KOMMT not in t


def test_reel_bild_kommt_satz_nur_solange_offen(c, a):
    """Gesendet oder beendet: kein Satz (nur lesen); waehrend der ersten Gliederung (geplant) auch nicht, dort ist
    noch kein Video zum Weitergeben."""
    _fertiges_reel(a, stand="offen", erledigt=False)
    a.gesendet = True
    assert SATZ_BILD_KOMMT not in _seite(c)
    a.gesendet = False
    for stand in ("fertig", "abgebrochen"):
        a.stand = stand
        assert SATZ_BILD_KOMMT not in _seite(c), stand
    a.stand = "werkbank"
    a.werk["gliederung_stand"] = "geplant"
    t = _seite(c)
    assert SATZ_BILD_KOMMT not in t and 'id="wb-an-sales"' not in t


def test_fertig_erlaubt_beim_reel_mit_wartendem_bild():
    werk = {"alle_fertig": True, "video_fassung": 3}
    d = {"stand": "werkbank", "reel": True, "motive": {"motive": [{"abschnitt": 1, "bild": 0, "stand": "offen"}]}}
    assert werkbank_pruefen.fertig_erlaubt(d, werk, False) is None
    d["motive"]["motive"][0].update(stand="fertig", erledigt=True)
    assert werkbank_pruefen.fertig_erlaubt(d, werk, False) == 3
    # lange Form: ein Stand der Bildauftraege zaehlt nicht (es gibt keinen)
    lang = {"stand": "werkbank", "motive": {"motive": [{"abschnitt": 1, "bild": 0, "stand": "offen"}]}}
    assert werkbank_pruefen.fertig_erlaubt(lang, werk, False) == 3


MOTIVE_DB = "Die Datenbank nimmt die Bilder <gerade> nicht an. Die Werkbank versucht es weiter."


def test_motive_datenbank_hinweis_nur_solange_ein_motiv_nicht_erledigt_ist(c, a):
    a.reel = True
    a.zaehler = {"hinweise": [{"key": "kurzform_motive_datenbank", "satz": MOTIVE_DB}]}
    assert _hinweis_zeile(MOTIVE_DB) in _seite(c)                           # ohne Stand: wie gespeichert
    for motiv in ({"stand": "offen", "erledigt": False}, {"stand": "fertig", "erledigt": False},
                  {"stand": "gescheitert", "erledigt": False}):
        _reel_mit_motiv(a, **motiv)
        assert _hinweis_zeile(MOTIVE_DB) in _seite(c), motiv
    for motiv in ({}, {"stand": "gescheitert", "erledigt": True}):         # alle erledigt: vorbei
        _reel_mit_motiv(a, **motiv)
        assert huelle.e(MOTIVE_DB) not in _seite(c), motiv
    a.gesendet = True
    _reel_mit_motiv(a, stand="offen", erledigt=False)
    assert huelle.e(MOTIVE_DB) not in _seite(c)


def test_lange_form_ohne_bild_kommt(c, a, feste_uhr):
    """Lange Form mit fertigem Video: Fertig, an Sales wie bisher, kein Satz; ein (unmoeglicher) Stand der
    Bildauftraege aendert daran nichts."""
    a.werk.update({"alle_fertig": True, "video_fassung": 2})
    a.werk["szenen"][2].pop("fehler")
    vorher = _seite(c)
    assert 'id="wb-an-sales"' in vorher and SATZ_BILD_KOMMT not in vorher
    a.motive = _motiv(stand="offen", erledigt=False)
    assert _seite(c) == vorher
