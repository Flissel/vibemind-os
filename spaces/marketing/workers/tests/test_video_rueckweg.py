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
                 fertig_um="15.12.2026 17:05", angelegt_ts=1_765_814_700.0)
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


def test_konzept_name_im_unterordner_strich():
    assert konzept_name("knowledge/Konzepte/Strich/Folge 3.html") == "Strich/Folge 3"
    assert notiz_pfad("Strich/Folge 3") == "knowledge/Konzepte/Strich/Folge 3 \u2013 Video.md"
    assert "Konzept: [[Konzepte/Strich/Folge 3.html]]" in notiz_text(fertig(), "Strich/Folge 3", "https://x.test")
    for pfad in ("knowledge/Konzepte/Spass/x.html", "knowledge/Konzepte/Strich/a/b.html",
                 "knowledge/Konzepte/Strich/../x.html", "knowledge/Konzepte/Strich/.html",
                 "knowledge/Konzepte/Strich/.x.html", "knowledge/Strich/x.html", "knowledge/Konzepte/Strich/a|b.html"):
        assert konzept_name(pfad) is None, pfad


def test_konzept_ergaenzen_seite_eines_strich_reels():
    block = '{"art": "konzept", "bezuege": [], "strich": {"titel": "Folge 3", "sketche": []}}'
    neu = konzept_ergaenzen(seite(block), "Strich/Folge 3", fertig())
    assert neu is not None and '"bezuege": ["[[Konzepte/Strich/Folge 3 \u2013 Video]]"]' in neu
    assert 'data-pfad="knowledge/Konzepte/Strich/Folge 3 \u2013 Video.md"' in kasten(neu)
    assert '"strich": {"titel": "Folge 3", "sketche": []}' in neu


def test_konzept_name_laenge_grenze():
    assert konzept_name("knowledge/Konzepte/" + "x" * 160 + ".html") == "x" * 160
    assert konzept_name("knowledge/Konzepte/" + "x" * 161 + ".html") is None


@pytest.mark.parametrize("name", ["a[b", "a]b", "a|b", "a#b", "a^b", "Folge #3", "x]] [[Marke/Geheim"])
def test_konzept_name_wikilink_zeichen(name):
    assert konzept_name(f"knowledge/Konzepte/{name}.html") is None


def test_konzept_name_klammern_erlaubt():
    assert konzept_name("knowledge/Konzepte/Probe (kurz).html") == "Probe (kurz)"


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
    assert f"[Video ansehen](https://x.test/oberflaeche/werkbank/{AID})" in zeilen
    assert t.endswith("\n")


def test_notiz_text_url_mit_schraegstrich_am_ende():
    t = notiz_text(fertig(), NAME, "https://x.test/")
    assert f"[Video ansehen](https://x.test/oberflaeche/werkbank/{AID})" in t.splitlines()


@pytest.mark.parametrize("url", ["", None, "   ", "javascript:alert(1)", "ftp://x.test"])
def test_notiz_text_ohne_url_keine_ansehen_zeile(url):
    t = notiz_text(fertig(), NAME, url)
    assert "ansehen" not in t.lower()
    assert "Auftrag: 50bbaab3" in t


def test_notiz_text_laenge_formate():
    assert "Länge: 0:59" in notiz_text(fertig(dauer_s=59.4), NAME, "")
    assert "Länge: 1:00" in notiz_text(fertig(dauer_s=59.6), NAME, "")
    assert "Länge: 10:00" in notiz_text(fertig(dauer_s=600), NAME, "")
    assert "Länge: 0:00" in notiz_text(fertig(dauer_s=float("nan")), NAME, "")
    assert "Länge: 0:00" in notiz_text(fertig(dauer_s=-5), NAME, "")


def test_notiz_text_name_unveraendert_mit_klammern():
    t = notiz_text(fertig(), "Probe (kurz)", "https://x.test")
    zeilen = t.splitlines()
    assert zeilen[0] == "# Video: Probe (kurz)"
    assert "Konzept: [[Konzepte/Probe (kurz).html]]" in zeilen


@pytest.mark.parametrize("name, kopf", [
    ("<img src=x onerror=1>", "# Video: &lt;img src=x onerror=1>"),
    ("Tom & Jerry", "# Video: Tom &amp; Jerry"),
    ("a &lt; b", "# Video: a &amp;lt; b"),
])
def test_notiz_text_kopf_maskiert_link_exakt(name, kopf):
    """Nur die Ueberschrift maskiert & und <; der Konzept-Link bleibt der exakte Name (Ruling 6)."""
    zeilen = notiz_text(fertig(), name, "https://x.test").splitlines()
    assert zeilen[0] == kopf
    assert f"Konzept: [[Konzepte/{name}.html]]" in zeilen


def test_notiz_text_langer_name_ungekappt():
    name = "N" * 160
    t = notiz_text(fertig(), name, "")
    assert f"Konzept: [[Konzepte/{name}.html]]" in t.splitlines()
    assert t.splitlines()[0] == "# Video: " + name


@pytest.mark.parametrize("name", ["Probe](http://böse) [x](y)", "Zeile eins\nzwei", "N" * 161, "a/b", "", "a|b"])
def test_notiz_text_ungueltiger_name(name):
    with pytest.raises(ValueError):
        notiz_text(fertig(), name, "https://x.test")


def test_notiz_text_werte_gekappt_und_einzeilig():
    t = notiz_text(fertig(datei="d" * 400 + "\n" + "e(x)" * 10, fertig_um="15.12.\n[2026]"), NAME, "https://x.test")
    zeilen = t.splitlines()
    datei = [z for z in zeilen if z.startswith("Datei: ")][0]
    assert datei == "Datei: media-erzeugt/" + "d" * 160 + " (Mini-PC, ~/sales-claw)"
    assert "Fertig: 15.12. 2026 (Ortszeit)" in zeilen
    assert len(zeilen) == 9


def test_notiz_text_auftrag_einzeilig_ohne_klammern():
    t = notiz_text(fertig(auftrag_id="(a\nb]cdefghij"), NAME, "")
    assert "Auftrag: a bcdefg" in t.splitlines()


def test_notiz_text_ansehen_nicht_gekappt():
    basis = "https://x.test/" + "p" * 200
    t = notiz_text(fertig(), NAME, basis)
    assert f"[Video ansehen]({basis}/oberflaeche/werkbank/{AID})" in t.splitlines()


def test_notiz_text_ansehen_hoechstens_500():
    rest = f"/oberflaeche/werkbank/{AID}"
    basis500 = "https://x.test/" + "p" * (500 - len("https://x.test/") - len(rest))
    assert len(basis500 + rest) == 500
    assert f"[Video ansehen]({basis500}{rest})" in notiz_text(fertig(), NAME, basis500).splitlines()
    t = notiz_text(fertig(), NAME, basis500 + "p")
    assert "ansehen" not in t.lower()
    assert len(t.splitlines()) == 8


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


def test_konzept_ergaenzen_name_mit_schraegstrich_oder_umbruch():
    # "</script>" geht als Name gar nicht (Schraegstrich), Zeilenumbruch auch nicht
    assert konzept_ergaenzen(seite(), "Ein 'x' \"y\" </script><b>z & <!--<script>\nzwei", fertig()) is None
    assert konzept_ergaenzen(seite(), "Zeile\nzwei", fertig()) is None


def test_konzept_ergaenzen_sonderzeichen_im_namen():
    name = "Ein 'x' \"y\" <b>z & <!--<script> zwei (kurz)"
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
    assert f"{html_mod.escape(name, quote=True)}</p>" in k
    assert "&lt;b&gt;z &amp; &lt;!--&lt;script&gt; zwei (kurz)" in k
    assert "&#x27;x&#x27; &quot;y&quot;" in k
    assert "pfad:'" not in k
    assert k.count("Konzepte/") == 1       # der Pfad nur im data-pfad-Attribut
    assert f'data-pfad="{html_mod.escape(notiz_pfad(name), quote=True)}"' in k
    # genau ein Kasten, genau ein Datenblock-Ende
    assert neu.count("<aside " + KASTEN_ID) == 1
    assert ohne_bezuege_wert(roh) == ohne_bezuege_wert(konzept_lesen._block_finden(alt))


@pytest.mark.parametrize("name", ["a]] [[Marke/Geheim", "a[b", "a]b", "a|b", "a#b", "a^b", "N" * 161, "a\nb",
                                  ".x", "a:b", "a/b", ""])
def test_konzept_ergaenzen_ungueltiger_name(name):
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


def test_konzept_ergaenzen_kasten_in_head_kommentar():
    alt = seite().replace("</head>", '<!-- <aside id="rowboat-video-rueckweg">alt</aside> -->\n</head>')
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_kasten_aber_kein_body_ende():
    alt = seite(koerper_ende='<aside id="rowboat-video-rueckweg"><p>alt</p></aside>')
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_kasten_mitten_im_body_wird_verschoben():
    alt = seite().replace("<h1>Konzept</h1>", '<h1>Konzept</h1><aside id="rowboat-video-rueckweg"><p>alt</p></aside>')
    neu = konzept_ergaenzen(alt, NAME, fertig())
    assert neu is not None
    assert neu.count(KASTEN_ID) == 1
    assert "<p>alt</p>" not in neu
    k = kasten(neu)
    assert neu.index(k) + len(k) == neu.rindex("</body>")
    assert "<h1>Konzept</h1>\n<p>Text</p>" in neu


@pytest.mark.parametrize("fremd", [
    "<ASIDE id='rowboat-video-rueckweg'>handgeschrieben</ASIDE>",
    '<aside id="rowboat-video-rueckweg" class="x">a</aside>',
    "<p>ROWBOAT-VIDEO-RUECKWEG</p>",
    '<div id="rowboat-video-rueckweg-2"></div>',
])
def test_konzept_ergaenzen_fremde_markierung(fremd):
    alt = seite().replace("<p>Text</p>", "<p>Text</p>" + fremd)
    assert konzept_ergaenzen(alt, NAME, fertig()) is None


def test_konzept_ergaenzen_eigener_kasten_plus_fremde_markierung():
    eins = konzept_ergaenzen(seite(), NAME, fertig())
    zwei = eins.replace("<p>Text</p>", "<p>Text rowboat-video-rueckweg</p>")
    assert konzept_ergaenzen(zwei, NAME, fertig(fassung=2)) is None


def test_konzept_ergaenzen_fremder_kasten_vor_body_wird_ersetzt():
    alt = seite(koerper_ende='<aside id="rowboat-video-rueckweg"><p>alt</p></aside>\n</body>')
    neu = konzept_ergaenzen(alt, NAME, fertig())
    assert neu.count("<aside " + KASTEN_ID) == 1
    assert "<p>alt</p>" not in neu
    assert vr.KASTEN_ID == "rowboat-video-rueckweg"


def test_konzept_name_im_unterordner_song():
    assert konzept_name("knowledge/Konzepte/Song/Ampellied.html") == "Song/Ampellied"
    assert notiz_pfad("Song/Ampellied") == "knowledge/Konzepte/Song/Ampellied \u2013 Video.md"
    for pfad in ("knowledge/Konzepte/Song/a/b.html", "knowledge/Konzepte/Song/../x.html", "knowledge/Konzepte/song/x.html"):
        assert konzept_name(pfad) is None, pfad
    block = '{"art": "konzept", "bezuege": [], "song": {"titel": "AMPELLIED"}}'
    neu = konzept_ergaenzen(seite(block), "Song/Ampellied", fertig())
    assert neu is not None and '"song": {"titel": "AMPELLIED"}' in neu
    assert '"bezuege": ["[[Konzepte/Song/Ampellied \u2013 Video]]"]' in neu
