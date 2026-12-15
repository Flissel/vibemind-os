"""Rueckweg des fertigen Videos nach Rowboat: reine Funktionen (Konzeptname, Notiz, Verweis im Konzept).

Ohne Netz, ohne Datenbank, ohne echtes Rowboat.
"""
import html as html_mod
import json

import pytest

from spaces.marketing.workers import konzept_lesen
from spaces.marketing.workers import video_rueckweg as vr
from spaces.marketing.workers.video_rueckweg import Fertig, konzept_ergaenzen, konzept_name, notiz_pfad, notiz_text

AID = "50bbaab3-1111-4222-8333-444455556666"
NAME = "Technologie Probe LiteLLM kurz"
KASTEN_ID = 'id="rowboat-video-rueckweg"'


def fertig(fassung=1, **kw):
    werte = dict(auftrag_id=AID, konzept_pfad=f"knowledge/Konzepte/{NAME}.html",
                 datei=f"wb-50bbaab3-video-f{fassung}.mp4", fassung=fassung, dauer_s=187.4,
                 fertig_um="15.12.2026 17:05", fertig_ts=1_765_814_700.0)
    werte.update(kw)
    return Fertig(**werte)


BLOCK = """
{
  "art": "videokonzept",
  "titel": "Probe \\u00e4 <\\/b>",
  "bezuege": ["[[Marke/Marke]]"],
  "video": {"thema": "Technologie Probe", "auftrag": "50bbaab3", "minuten": 3,
            "stufen": [{"name": "A", "szenen": []}]},
  "zahl": 4.0
}
"""


def seite(block=BLOCK, koerper_ende="</body>"):
    return ("<!DOCTYPE html>\n<html lang=\"de\"><head><meta charset=\"utf-8\"><title>Konzept</title>\n"
            f'<script id="rowboat-konzept" type="application/json">{block}</script>\n'
            "</head>\n<body>\n<h1>Konzept</h1>\n<p>Text</p>\n" + koerper_ende + "\n</html>\n")


def kasten(h):
    a = h.find("<aside " + KASTEN_ID)
    assert a != -1, "kein Kasten"
    e = h.find("</aside>", a)
    assert e != -1
    return h[a:e + len("</aside>")]


def ohne_bezuege_wert(roh):
    """Blocktext mit herausgeschnittenem bezuege-Array (fuer den Zeichen-fuer-Zeichen-Vergleich)."""
    i = roh.index('"bezuege"')
    a = roh.index("[", i)
    e = -1
    tiefe = 0
    j = a
    in_text = False
    while j < len(roh):
        z = roh[j]
        if in_text:
            if z == "\\":
                j += 2
                continue
            if z == '"':
                in_text = False
        elif z == '"':
            in_text = True
        elif z == "[":
            tiefe += 1
        elif z == "]":
            tiefe -= 1
            if tiefe == 0:
                e = j
                break
        j += 1
    assert e != -1
    return roh[:a] + roh[e + 1:]


# --- konzept_name ---------------------------------------------------------------------------------------

def test_konzept_name_gueltig():
    assert konzept_name(f"knowledge/Konzepte/{NAME}.html") == NAME
    assert konzept_name("knowledge/Konzepte/Über Größe – Teil 2.html") == "Über Größe – Teil 2"


@pytest.mark.parametrize("pfad", [
    "knowledge/Konzepte/a/b.html",
    "knowledge/Kanal/x.html",
    "knowledge/Konzepte/.html",
    "knowledge/Konzepte/x.md",
    "knowledge/Konzepte/x.HTML",
    "../x.html",
    "knowledge/Konzepte/../x.html",
    "knowledge/Konzepte/a..b.html",
    "knowledge/Konzepte/a\\b.html",
    "knowledge/Konzepte/a:b.html",
    "knowledge/Konzepte/a\nb.html",
    "knowledge/Konzepte/a\x00b.html",
    "knowledge/Konzepte/a\x1fb.html",
    "knowledge/Konzepte/a\x7fb.html",
    "knowledge/Konzepte/a\ud800b.html",
    "knowledge/Konzepte/.versteckt.html",
    "/knowledge/Konzepte/x.html",
    "knowledge/Konzepte/x.html/",
    "Knowledge/Konzepte/x.html",
    "",
    "knowledge/Konzepte/" + "x" * (501 - len("knowledge/Konzepte/.html")) + ".html",
])
def test_konzept_name_ungueltig(pfad):
    assert konzept_name(pfad) is None


def test_konzept_name_laenge_grenze():
    rest = 500 - len("knowledge/Konzepte/.html")
    assert konzept_name("knowledge/Konzepte/" + "x" * rest + ".html") == "x" * rest
    assert konzept_name("knowledge/Konzepte/" + "x" * (rest + 1) + ".html") is None
    # Astralzeichen zaehlen wie in JavaScript doppelt
    assert konzept_name("knowledge/Konzepte/" + "x" * (rest - 1) + "\U0001F600.html") is None


@pytest.mark.parametrize("pfad", [None, 3, b"knowledge/Konzepte/x.html", ["knowledge/Konzepte/x.html"], {}])
def test_konzept_name_kein_string(pfad):
    assert konzept_name(pfad) is None


# --- notiz_pfad / notiz_text ----------------------------------------------------------------------------

def test_notiz_pfad():
    assert notiz_pfad("X") == "knowledge/Konzepte/X – Video.md"
    assert notiz_pfad(NAME) == f"knowledge/Konzepte/{NAME} – Video.md"


def test_notiz_text_inhalt():
    t = notiz_text(fertig(), NAME, "https://x.test")
    zeilen = t.splitlines()
    assert zeilen[0] == f"# Video: {NAME}"
    assert f"Konzept: [[Konzepte/{NAME}.html]]" in zeilen
    assert "Auftrag: 50bbaab3" in zeilen
    assert "Fassung: 1" in zeilen
    assert "Länge: 3:07" in zeilen
    assert "Fertig: 15.12.2026 17:05 (Ortszeit)" in zeilen
    assert any(z.startswith("Datei: media-erzeugt/wb-50bbaab3-video-f1.mp4") for z in zeilen)
    assert f"Ansehen: https://x.test/oberflaeche/werkbank/{AID}" in zeilen
    assert t.endswith("\n")


def test_notiz_text_url_mit_schraegstrich_am_ende():
    t = notiz_text(fertig(), NAME, "https://x.test/")
    assert f"Ansehen: https://x.test/oberflaeche/werkbank/{AID}" in t.splitlines()


@pytest.mark.parametrize("url", ["", None, "   ", "javascript:alert(1)", "ftp://x.test"])
def test_notiz_text_ohne_url_keine_ansehen_zeile(url):
    t = notiz_text(fertig(), NAME, url)
    assert "Ansehen" not in t
    assert "Auftrag: 50bbaab3" in t


def test_notiz_text_laenge_formate():
    assert "Länge: 0:59" in notiz_text(fertig(dauer_s=59.4), NAME, "")
    assert "Länge: 1:00" in notiz_text(fertig(dauer_s=59.6), NAME, "")
    assert "Länge: 10:00" in notiz_text(fertig(dauer_s=600), NAME, "")
    assert "Länge: 0:00" in notiz_text(fertig(dauer_s=float("nan")), NAME, "")
    assert "Länge: 0:00" in notiz_text(fertig(dauer_s=-5), NAME, "")


def test_notiz_text_kein_eingeschleuster_link():
    boese = "Probe](http://böse) [x](y)"
    t = notiz_text(fertig(), boese, "https://x.test")
    kopf = t.splitlines()[0]
    assert kopf == "# Video: Probehttp://böse xy"
    konzept = [z for z in t.splitlines() if z.startswith("Konzept: ")][0]
    assert konzept == "Konzept: [[Konzepte/Probehttp://böse xy.html]]"
    # ausser den eigenen [[...]] im Konzept-Verweis keine Klammern
    rest = t.replace(konzept, "")
    for z in "[]()":
        assert z not in rest.replace("(Ortszeit)", "").replace("(Mini-PC, ~/sales-claw)", "")


def test_notiz_text_zeilenumbruch_wird_leerzeichen():
    t = notiz_text(fertig(), "Zeile eins\nZeile\r\nzwei\tdrei\x00\x7f", "")
    assert t.splitlines()[0] == "# Video: Zeile eins Zeile zwei drei"


def test_notiz_text_werte_gekappt_und_einzeilig():
    t = notiz_text(fertig(datei="d" * 400 + "\n" + "e" * 10, auftrag_id="a\nb" * 100), "N" * 400, "https://x.test")
    zeilen = t.splitlines()
    assert zeilen[0] == "# Video: " + "N" * 160
    datei = [z for z in zeilen if z.startswith("Datei: ")][0]
    assert "\n" not in datei and "e" not in datei.split(" (")[0][-20:]
    assert all(len(z) < 400 for z in zeilen)
    assert len(zeilen) == 9


# --- konzept_ergaenzen ----------------------------------------------------------------------------------

def test_konzept_ergaenzen_grundfall():
    alt = seite()
    neu = konzept_ergaenzen(alt, NAME, fertig())
    assert neu is not None
    daten_alt, _ = konzept_lesen.lesen(alt)
    daten, fehler = konzept_lesen.lesen(neu)
    assert fehler is None and daten is not None
    assert daten["bezuege"] == [f"[[Konzepte/{NAME} – Video]]", "[[Marke/Marke]]"]
    assert daten["video"] == daten_alt["video"]
    k = kasten(neu)
    assert "Fassung 1" in k and "3:07" in k
    assert "rowboat:notiz-oeffnen" in k
    assert f'data-pfad="{html_mod.escape(notiz_pfad(NAME), quote=True)}"' in k
    assert "parent.postMessage({type:'rowboat:notiz-oeffnen',pfad:this.dataset.pfad},'*')" in k
    # Kasten direkt vor dem letzten </body>
    assert neu.index(k) + len(k) == neu.rindex("</body>")
    # Rest der Seite unveraendert: ohne Kasten und ohne Block gleich
    roh_alt = konzept_lesen._block_finden(alt)
    roh_neu = konzept_lesen._block_finden(neu)
    assert neu.replace(k, "").replace(roh_neu, "") == alt.replace(roh_alt, "")


def test_konzept_ergaenzen_block_zeichengleich_bis_auf_bezuege():
    alt = seite()
    neu = konzept_ergaenzen(alt, NAME, fertig())
    roh_alt = konzept_lesen._block_finden(alt)
    roh_neu = konzept_lesen._block_finden(neu)
    assert roh_neu != roh_alt
    assert ohne_bezuege_wert(roh_neu) == ohne_bezuege_wert(roh_alt)
    # alle anderen Schluessel gleich (auch die Zahl 4.0 bleibt als Text "4.0" stehen)
    assert '"zahl": 4.0' in roh_neu
    assert '"titel": "Probe \\u00e4 <\\/b>"' in roh_neu


def test_konzept_ergaenzen_zweite_fassung_ersetzt_kasten():
    eins = konzept_ergaenzen(seite(), NAME, fertig())
    zwei = konzept_ergaenzen(eins, NAME, fertig(fassung=2, dauer_s=200))
    assert zwei is not None
    assert zwei.count("<aside " + KASTEN_ID) == 1
    k = kasten(zwei)
    assert "Fassung 2" in k and "3:20" in k and "Fassung 1" not in k
    daten, _ = konzept_lesen.lesen(zwei)
    assert daten["bezuege"] == [f"[[Konzepte/{NAME} – Video]]", "[[Marke/Marke]]"]
    assert konzept_lesen._block_finden(zwei) == konzept_lesen._block_finden(eins)


def test_konzept_ergaenzen_gleiche_fassung_aendert_nichts():
    eins = konzept_ergaenzen(seite(), NAME, fertig())
    assert konzept_ergaenzen(eins, NAME, fertig()) == eins


def test_konzept_ergaenzen_leere_bezuege():
    block = '{"art": "videokonzept", "bezuege": [ ], "video": {"auftrag": null}}'
    neu = konzept_ergaenzen(seite(block), NAME, fertig())
    daten, _ = konzept_lesen.lesen(neu)
    assert daten["bezuege"] == [f"[[Konzepte/{NAME} – Video]]"]
    assert daten["video"] == {"auftrag": None}


def test_konzept_ergaenzen_eintrag_schon_da():
    eintrag = json.dumps(f"[[Konzepte/{NAME} – Video]]", ensure_ascii=True)   # anders geschrieben, gleicher Wert
    block = '{"art": "konzept", "bezuege": [' + eintrag + ', "[[Marke/Marke]]"]}'
    alt = seite(block)
    neu = konzept_ergaenzen(alt, NAME, fertig())
    assert konzept_lesen._block_finden(neu) == block
    assert "<aside " + KASTEN_ID in neu


def test_konzept_ergaenzen_sonderzeichen_im_namen():
    name = "Ein 'x' \"y\" </script><b>z & <!--<script>\nzwei"
    alt = seite()
    neu = konzept_ergaenzen(alt, name, fertig())
    assert neu is not None
    daten, fehler = konzept_lesen.lesen(neu)
    assert fehler is None
    assert daten["bezuege"] == [f"[[Konzepte/{name} – Video]]", "[[Marke/Marke]]"]
    roh = konzept_lesen._block_finden(neu)
    assert "</script" not in roh and "<!--" not in roh
    k = kasten(neu)
    assert "</script>" not in k and "<b>" not in k and "<!--" not in k
    assert "&lt;/script&gt;&lt;b&gt;z &amp; &lt;!--&lt;script&gt;" in k
    assert "&#x27;x&#x27; &quot;y&quot;" in k
    assert "pfad:'" not in k
    assert k.count("Konzepte/") == 1       # der Pfad nur im data-pfad-Attribut
    assert f'data-pfad="{html_mod.escape(notiz_pfad(name), quote=True)}"' in k
    # genau ein Kasten, genau ein Datenblock-Ende
    assert neu.count("<aside " + KASTEN_ID) == 1
    assert ohne_bezuege_wert(roh) == ohne_bezuege_wert(konzept_lesen._block_finden(alt))


@pytest.mark.parametrize("name", ["a]] [[Marke/Geheim", "a[b", "a]b"])
def test_konzept_ergaenzen_eckige_klammern_im_namen(name):
    assert konzept_ergaenzen(seite(), name, fertig()) is None


def test_konzept_ergaenzen_kein_block():
    h = "<html><body><p>ohne Block</p></body></html>"
    assert konzept_ergaenzen(h, NAME, fertig()) is None


@pytest.mark.parametrize("block", [
    "{kaputt",
    '{"art": "anders", "bezuege": []}',
    '{"art": "konzept", "bezuege": "x"}',
    '{"art": "konzept", "bezuege": [1]}',
    '{"art": "videokonzept", "bezuege": []}',
    "[]",
])
def test_konzept_ergaenzen_ungueltiger_block(block):
    assert konzept_ergaenzen(seite(block), NAME, fertig()) is None


def test_konzept_ergaenzen_bezuege_doppelt_auf_oberster_ebene():
    block = '{"art": "konzept", "bezuege": ["a"], "bezuege": ["[[Marke/Marke]]"]}'
    assert konzept_ergaenzen(seite(block), NAME, fertig()) is None


def test_konzept_ergaenzen_bezuege_tiefer_zaehlt_nicht():
    block = ('{"art": "videokonzept", "video": {"bezuege": ["innen"], "auftrag": null}, '
             '"x": "\\"bezuege\\": [", "bezuege": ["[[Marke/Marke]]"]}')
    neu = konzept_ergaenzen(seite(block), NAME, fertig())
    assert neu is not None
    daten, _ = konzept_lesen.lesen(neu)
    assert daten["bezuege"] == [f"[[Konzepte/{NAME} – Video]]", "[[Marke/Marke]]"]
    assert daten["video"] == {"bezuege": ["innen"], "auftrag": None}


def test_konzept_ergaenzen_schluessel_mit_escape():
    block = '{"art": "konzept", "bez\\u0075ege": ["[[Marke/Marke]]"]}'
    neu = konzept_ergaenzen(seite(block), NAME, fertig())
    assert neu is not None
    assert konzept_lesen.lesen(neu)[0]["bezuege"][0] == f"[[Konzepte/{NAME} – Video]]"


def test_konzept_ergaenzen_surrogat_im_namen():
    assert konzept_ergaenzen(seite(), "a\ud800b", fertig()) is None


def test_konzept_ergaenzen_kein_body_ende():
    assert konzept_ergaenzen(seite(koerper_ende=""), NAME, fertig()) is None


def test_konzept_ergaenzen_body_ende_gross_geschrieben():
    neu = konzept_ergaenzen(seite(koerper_ende="</BODY>"), NAME, fertig())
    assert neu is not None
    k = kasten(neu)
    assert neu.index(k) + len(k) == neu.rindex("</BODY>")


def test_konzept_ergaenzen_letztes_body_ende():
    alt = seite().replace("<p>Text</p>", "<pre>&lt;/body&gt;</pre><!-- </body> -->")
    neu = konzept_ergaenzen(alt, NAME, fertig())
    k = kasten(neu)
    assert neu.index(k) + len(k) == neu.rindex("</body>")


def test_konzept_ergaenzen_zwei_kaesten_fremd():
    alt = seite(koerper_ende=('<aside id="rowboat-video-rueckweg">a</aside>'
                              '<aside id="rowboat-video-rueckweg">b</aside></body>'))
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_kasten_ohne_ende():
    alt = seite(koerper_ende='<aside id="rowboat-video-rueckweg">a</body>')
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_block_zu_lang():
    fuell = "f" * (konzept_lesen.BLOCK_MAX - 60)
    block = '{"art": "konzept", "bezuege": [], "f": "' + fuell + '"}'
    assert len(block) <= konzept_lesen.BLOCK_MAX
    assert konzept_lesen.lesen(seite(block))[0] is not None
    assert konzept_ergaenzen(seite(block), NAME, fertig()) is None


def test_konzept_ergaenzen_block_text_zweimal_auf_der_seite():
    block = '{"art": "konzept", "bezuege": []}'
    alt = seite(block).replace("<p>Text</p>", "<p>" + block + "</p>")
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_kein_string():
    assert konzept_ergaenzen(None, NAME, fertig()) is None
    assert konzept_ergaenzen(seite(), None, fertig()) is None


def test_konzept_ergaenzen_fremder_kasten_vor_body_wird_ersetzt():
    alt = seite(koerper_ende='<aside id="rowboat-video-rueckweg"><p>alt</p></aside>\n</body>')
    neu = konzept_ergaenzen(alt, NAME, fertig())
    assert neu.count("<aside " + KASTEN_ID) == 1
    assert "<p>alt</p>" not in neu
    assert vr.KASTEN_ID == "rowboat-video-rueckweg"
