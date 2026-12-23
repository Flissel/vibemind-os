"""Marketing-Oberflaeche, Kurzform (23.12.2026): die Pruefseite eines Reels. Ein Reel entsteht in einem Stueck aus
dem Konzept und laesst sich nicht Szene fuer Szene aendern: die Seite zeigt je Szene, was das Konzept vorgab, und
statt Wunsch, eigenem Text, Verbessern und Ganz neu den Satz, dass ein Reel im Konzept geaendert wird. Die kleinen
Formulare (Nur Ton neu, Stimme, Aussprache, An Sales) bleiben. Ohne Datenbank: daten.* sind die Attrappen aus
test_oberflaeche_werkbank. Alle Firmen, Videos und Texte sind erfunden; ausgeloest oder versendet wird nichts."""
from __future__ import annotations

from spaces.marketing.api.oberflaeche import werkbank, werkbank_pruefen
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.tests.test_oberflaeche_werkbank import (  # noqa: F401 (Fixtures a, c)
    AID, H, _get, a, c)

EN = {**H, "cookie": "mk_firma=alpha; sprache=en"}
VORGABE = [{"nr": 1, "sagt": "Der Teig ruht heute Nacht, lange.", "bild": "avatar", "schlagwort": "Über Nacht"},
           {"nr": 2, "sagt": "Mit wenig Hefe wird das Brot luftig.", "bild": "bild", "datei": "probe/c.png",
            "weitere": [{"bild": "bild", "motiv": "Brot auf dem Tisch", "bei": "luftig"}]}]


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


def test_reel_englisch(c, a):
    a.reel = True
    a.werk["szenen"][2]["vorgabe"] = VORGABE
    t = c.get(f"/oberflaeche/werkbank/{AID}", headers=EN).text
    assert "You change a reel in its concept and hand it to the workbench again." in t
    assert "Brief from the concept" in t and "Presenter speaks" in t and "Image probe/c.png" in t
    assert "Motif: Brot auf dem Tisch" in t and "Keyword: Über Nacht" in t
