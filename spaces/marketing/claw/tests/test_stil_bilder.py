"""stil_bilder: Bilder und Folienaufbau aus Unterlagen herausloesen, ohne Modell.

Alle Dateien baut jeder Test selbst (zipfile + Pillow); Inhalte sind erfunden.
"""
import hashlib
import io
import sys
import time
import zipfile

import pytest
from PIL import Image

from spaces.marketing.claw import stil_bilder
from spaces.marketing.claw.stil_bilder import (BESCHREIBEN_MAX, MIN_KANTE, Bild, auswahl, bilder_aus,
                                               folien_aufbau)

_NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
_BILD_TYP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
_LAYOUT_TYP = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"


def _bild(breite, hoehe, format_="PNG", farbe=(40, 120, 200)) -> bytes:
    puffer = io.BytesIO()
    modus = "P" if format_ == "GIF" else "RGB"
    Image.new(modus, (breite, hoehe), 3 if modus == "P" else farbe).save(puffer, format_)
    return puffer.getvalue()


def _rels(*beziehungen: tuple[str, str]) -> str:
    teile = "".join(f'<Relationship Id="rId{i}" Type="{typ}" Target="{ziel}"/>'
                    for i, (typ, ziel) in enumerate(beziehungen, 1))
    return f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="x">{teile}</Relationships>'


def _zip(teile: dict[str, bytes | str]) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for name, inhalt in teile.items():
            z.writestr(name, inhalt)
    return puffer.getvalue()


def _kennung(roh: bytes) -> str:
    return hashlib.sha256(roh).hexdigest()[:32]


# --- Bilder ----------------------------------------------------------------------------------------------

def test_pptx_bild_mit_folie():
    png = _bild(400, 300)
    jpg = _bild(640, 480, "JPEG")
    bmp = _bild(500, 400, "BMP", (200, 10, 10))
    roh = _zip({
        "ppt/slides/slide1.xml": "<p:sld/>",
        "ppt/slides/slide2.xml": "<p:sld/>",
        "ppt/slides/slide3.xml": "<p:sld/>",
        "ppt/slides/_rels/slide2.xml.rels": _rels((_BILD_TYP, "../media/image1.png")),
        "ppt/slides/_rels/slide3.xml.rels": _rels((_BILD_TYP, "../media/image1.png"),
                                                  (_BILD_TYP, "/ppt/media/image3.bmp")),
        "ppt/media/image1.png": png,
        "ppt/media/image2.jpeg": jpg,       # nur im Folienmaster, keine Folie zeigt darauf
        "ppt/media/image3.bmp": bmp,
    })
    bilder, hinweise = bilder_aus("vortrag.pptx", roh)
    assert hinweise == []
    nach_herkunft = {b.herkunft: b for b in bilder}
    assert set(nach_herkunft) == {"Folie 2", "Folie 3", "Folien-Datei"}
    erstes = nach_herkunft["Folie 2"]
    assert (erstes.endung, erstes.breite, erstes.hoehe, erstes.roh) == ("png", 400, 300, png)
    assert erstes.kennung == _kennung(png) and len(erstes.kennung) == 32
    foto = nach_herkunft["Folien-Datei"]
    assert (foto.endung, foto.roh, foto.breite, foto.hoehe) == ("jpg", jpg, 640, 480)   # JPEG bleibt unveraendert
    umgewandelt = nach_herkunft["Folie 3"]
    assert umgewandelt.endung == "png" and umgewandelt.roh.startswith(b"\x89PNG")
    assert Image.open(io.BytesIO(umgewandelt.roh)).size == (500, 400)
    assert umgewandelt.kennung == _kennung(umgewandelt.roh)
    assert [b.herkunft for b in bilder] == ["Folie 2", "Folie 3", "Folien-Datei"]   # Folienreihenfolge zuerst


def test_kleine_bilder_fallen_weg():
    roh = _zip({
        "word/document.xml": "<w:document/>",
        "word/media/image1.png": _bild(299, 800),
        "word/media/image2.png": _bild(800, 299),
        "word/media/image3.png": _bild(300, 300),
    })
    bilder, hinweise = bilder_aus("angebot.docx", roh)
    assert MIN_KANTE == 300
    assert [(b.breite, b.hoehe, b.herkunft) for b in bilder] == [(300, 300, "Dokument")]
    assert hinweise == []


def test_doppelte_bilder_einmal():
    png = _bild(400, 400)
    roh = _zip({
        "ppt/slides/slide1.xml": "<p:sld/>",
        "ppt/slides/_rels/slide1.xml.rels": _rels((_BILD_TYP, "../media/image1.png")),
        "ppt/media/image1.png": png,
        "ppt/media/image2.png": png,
    })
    bilder, _ = bilder_aus("vortrag.pptx", roh)
    assert len(bilder) == 1 and bilder[0].herkunft == "Folie 1"


def test_pdf_eingebettetes_bild():
    pytest.importorskip("pypdfium2")
    seiten = [Image.new("RGB", (400, 320), (10, 90, 160)), Image.new("RGB", (200, 150), (1, 2, 3)),
              Image.new("RGB", (360, 500), (200, 60, 30))]
    puffer = io.BytesIO()
    seiten[0].save(puffer, "PDF", save_all=True, append_images=seiten[1:])
    bilder, hinweise = bilder_aus("broschuere.pdf", puffer.getvalue())
    assert hinweise == []
    assert [(b.herkunft, b.breite, b.hoehe, b.endung) for b in bilder] == [
        ("Seite 1", 400, 320, "png"), ("Seite 3", 360, 500, "png")]
    for b in bilder:
        assert b.roh.startswith(b"\x89PNG") and Image.open(io.BytesIO(b.roh)).size == (b.breite, b.hoehe)


def test_pdf_ohne_pypdfium2_gibt_hinweis(monkeypatch):
    monkeypatch.setitem(sys.modules, "pypdfium2", None)        # import schlaegt fehl wie auf dem Mini-PC
    bilder, hinweise = bilder_aus("broschuere.pdf", b"%PDF-1.4 egal")
    assert bilder == []
    assert len(hinweise) == 1 and "broschuere.pdf" in hinweise[0] and "pypdfium2" in hinweise[0]


def test_png_datei_selbst():
    png = _bild(800, 600)
    jpg = _bild(1024, 768, "JPEG")
    bilder, hinweise = bilder_aus("logo.png", png)
    assert hinweise == []
    assert [(b.herkunft, b.endung, b.roh, b.breite, b.hoehe) for b in bilder] == [("Datei", "png", png, 800, 600)]
    bilder, _ = bilder_aus("FOTO.JPG", jpg)
    assert [(b.herkunft, b.endung, b.roh) for b in bilder] == [("Datei", "jpg", jpg)]
    assert bilder_aus("klein.png", _bild(120, 120)) == ([], [])


def _mpo(breite, hoehe) -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", (breite, hoehe), (30, 60, 90)).save(
        puffer, "MPO", save_all=True, append_images=[Image.new("RGB", (breite, hoehe), (90, 60, 30))])
    return puffer.getvalue()


def test_mpo_bleibt_jpg():
    mpo = _mpo(640, 480)
    assert Image.open(io.BytesIO(mpo)).format == "MPO"
    bilder, hinweise = bilder_aus("handyfoto.jpg", mpo)
    assert hinweise == []
    assert [(b.endung, b.roh, b.breite, b.hoehe) for b in bilder] == [("jpg", mpo, 640, 480)]


def test_mpo_ohne_lesbares_erstes_jpeg_wird_png(monkeypatch):
    monkeypatch.setattr(stil_bilder, "_erstes_bild_ist_jpeg", lambda roh: False)
    bilder, _ = bilder_aus("handyfoto.jpg", _mpo(640, 480))
    assert [(b.endung, b.breite, b.hoehe) for b in bilder] == [("png", 640, 480)]
    assert bilder[0].roh.startswith(b"\x89PNG")


@pytest.mark.parametrize("name", ["kaputt.pptx", "kaputt.docx", "kaputt.pdf", "kaputt.png", "kaputt.jpg"])
def test_kaputte_datei_hinweis_kein_fehler(name):
    bilder, hinweise = bilder_aus(name, b"das ist keine echte Datei")
    assert bilder == []
    assert len(hinweise) == 1 and name in hinweise[0]


def test_kaputtes_bild_im_archiv_wird_uebersprungen():
    png = _bild(400, 400)
    roh = _zip({"word/media/image1.png": b"\x89PNG kaputt", "word/media/image2.png": png})
    bilder, hinweise = bilder_aus("angebot.docx", roh)
    assert [b.roh for b in bilder] == [png] and hinweise == []


def test_fremde_endung_ohne_bilder_und_ohne_hinweis():
    assert bilder_aus("notizen.txt", b"Text") == ([], [])
    assert bilder_aus(None, b"") == ([], [])


def test_emf_uebersprungen():
    roh = _zip({
        "ppt/slides/slide1.xml": "<p:sld/>",
        "ppt/slides/_rels/slide1.xml.rels": _rels(*[(_BILD_TYP, f"../media/image{i}.{e}")
                                                    for i, e in enumerate(["emf", "wmf", "svg", "gif"], 1)]),
        "ppt/media/image1.emf": b"\x01\x00\x00\x00" + b"\x00" * 200,
        "ppt/media/image2.wmf": b"\xd7\xcd\xc6\x9a" + b"\x00" * 200,
        "ppt/media/image3.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900"/>',
        "ppt/media/image4.gif": _bild(500, 500, "GIF"),    # lesbar, aber gif wird nicht genommen
        "ppt/media/media5.mp4": b"\x00" * 64,
    })
    assert bilder_aus("vortrag.pptx", roh) == ([], [])


def test_grenze_des_archivs_gilt(monkeypatch):
    erstes, zweites = _bild(400, 400, farbe=(1, 1, 1)), _bild(400, 400, farbe=(2, 2, 2))
    roh = _zip({"word/media/image1.png": erstes, "word/media/image2.png": zweites})
    monkeypatch.setattr(stil_bilder, "_MAX_ENTPACKT", len(erstes) + len(zweites) // 2)
    bilder, hinweise = bilder_aus("angebot.docx", roh)
    assert [b.roh for b in bilder] == [erstes]
    assert len(hinweise) == 1 and "angebot.docx" in hinweise[0]


def _gezaehlt(monkeypatch) -> list[dict]:
    """Zeichnet die Schluesselwoerter jedes Image.open waehrend des Tests auf (ohne es zu aendern)."""
    aufrufe, original = [], Image.open

    def open_(*a, **kw):
        aufrufe.append(kw)
        return original(*a, **kw)
    monkeypatch.setattr(Image, "open", open_)
    return aufrufe


def test_hoechstens_kandidaten_max_bilder_je_unterlage(monkeypatch):
    """Vor der Auswahl wird nicht jedes Bild dekodiert: je Unterlage hoechstens KANDIDATEN_MAX Kandidaten (die
    ersten in Lesereihenfolge), der Rest wird ein Hinweis."""
    assert stil_bilder.KANDIDATEN_MAX == 60
    monkeypatch.setattr(stil_bilder, "KANDIDATEN_MAX", 3)
    pngs = [_bild(400, 400, farbe=(i, i, i)) for i in range(1, 6)]
    roh = _zip({f"word/media/image{i}.png": png for i, png in enumerate(pngs, 1)})
    aufrufe = _gezaehlt(monkeypatch)
    bilder, hinweise = bilder_aus("angebot.docx", roh)
    assert [b.roh for b in bilder] == pngs[:3]
    assert len(aufrufe) == 3
    assert hinweise == ["angebot.docx: nur die ersten 3 Bilder gelesen"]
    monkeypatch.setattr(stil_bilder, "KANDIDATEN_MAX", 5)
    bilder, hinweise = bilder_aus("angebot.docx", roh)
    assert len(bilder) == 5 and hinweise == []                    # genau KANDIDATEN_MAX: kein Hinweis


def test_pdf_hoechstens_kandidaten_max_bilder(monkeypatch):
    pytest.importorskip("pypdfium2")
    monkeypatch.setattr(stil_bilder, "KANDIDATEN_MAX", 1)
    seiten = [Image.new("RGB", (400, 320), (10, 90, 160)), Image.new("RGB", (360, 500), (200, 60, 30))]
    puffer = io.BytesIO()
    seiten[0].save(puffer, "PDF", save_all=True, append_images=seiten[1:])
    bilder, hinweise = bilder_aus("broschuere.pdf", puffer.getvalue())
    assert [b.herkunft for b in bilder] == ["Seite 1"]
    assert hinweise == ["broschuere.pdf: nur die ersten 1 Bilder gelesen"]


def test_bilder_nur_mit_erlaubten_formaten_geoeffnet(monkeypatch):
    """Image.open nur mit formats= (keine fremden Decoder fuer fremde Bytes): dieselben Formate, die genommen
    werden. MPO laeuft ueber den JPEG-Decoder und bleibt lesbar."""
    assert set(stil_bilder._BILD_FORMATE) == (stil_bilder._ALS_JPG | stil_bilder._ALS_PNG) - {"MPO"}
    aufrufe = _gezaehlt(monkeypatch)
    roh = _zip({"word/media/image1.png": _bild(400, 400), "word/media/image2.png": _bild(500, 500, "GIF")})
    bilder, _ = bilder_aus("angebot.docx", roh)
    assert len(bilder) == 1
    bilder, _ = bilder_aus("handyfoto.jpg", _mpo(640, 480))
    assert [b.endung for b in bilder] == ["jpg"]
    assert aufrufe and all(kw.get("formats") == stil_bilder._BILD_FORMATE for kw in aufrufe)


def test_auswahl_groesste_zuerst():
    def b(name, breite, hoehe):
        return Bild(kennung=name, endung="png", roh=b"", breite=breite, hoehe=hoehe, herkunft="Datei")

    bilder = [b("a", 400, 400), b("b", 1000, 800), b("c", 800, 1000), b("d", 300, 300), b("e", 850, 900)]
    assert [x.kennung for x in auswahl(bilder, 3)] == ["b", "c", "e"]            # b und c gleich gross: stabil
    viele = [b(str(i), 300 + i, 300) for i in range(BESCHREIBEN_MAX + 5)]
    assert BESCHREIBEN_MAX == 18
    assert [x.kennung for x in auswahl(viele)] == [str(i) for i in range(BESCHREIBEN_MAX + 4, 4, -1)]
    assert auswahl(bilder, 0) == [] and auswahl([], 5) == []


# --- Folienaufbau ----------------------------------------------------------------------------------------

_BREITE, _HOEHE = 12192000, 6858000


def _form(typ: str | None, x=None, y=None, cx=None, cy=None, idx=None) -> str:
    ph_attr = (f' type="{typ}"' if typ else "") + (f' idx="{idx}"' if idx is not None else "")
    lage = ""
    if x is not None:
        lage = (f'<a:xfrm><a:off x="{int(_BREITE * x)}" y="{int(_HOEHE * y)}"/>'
                f'<a:ext cx="{int(_BREITE * cx)}" cy="{int(_HOEHE * cy)}"/></a:xfrm>')
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Form"/><p:cNvSpPr/><p:nvPr><p:ph{ph_attr}/></p:nvPr>'
            f'</p:nvSpPr><p:spPr>{lage}</p:spPr><p:txBody><a:p><a:r><a:t>Text</a:t></a:r></a:p></p:txBody>'
            '<p:extLst><p:ext uri="{X}"/></p:extLst></p:sp>')


def _folie(*formen: str, grund: str = "") -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><p:sld {_NS}><p:cSld>{grund}<p:spTree>'
            f'<p:nvGrpSpPr/><p:grpSpPr/>{"".join(formen)}</p:spTree></p:cSld></p:sld>')


_PRAESENTATION = (f'<?xml version="1.0" encoding="UTF-8"?><p:presentation {_NS}>'
                  f'<p:sldSz cx="{_BREITE}" cy="{_HOEHE}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')


def test_folien_aufbau_titel_oben_links():
    grund = '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="1A2B3C"/></a:solidFill></p:bgPr></p:bg>'
    roh = _zip({
        "ppt/presentation.xml": _PRAESENTATION,
        "ppt/slides/slide1.xml": _folie(_form("title", 0.05, 0.04, 0.40, 0.12),
                                        _form(None, 0.05, 0.30, 0.90, 0.60, idx=1), grund=grund),
    })
    text = folien_aufbau(roh)
    assert "16:9" in text
    zeilen = text.splitlines()
    folie = next(z for z in zeilen if z.startswith("Folie 1"))
    assert "title" in folie and "oben" in folie and "links" in folie
    assert "x 5 %" in folie and "y 4 %" in folie
    assert "#1a2b3c" in folie


def test_folien_aufbau_lage_aus_dem_layout():
    layout = _folie(_form("title", 0.30, 0.45, 0.40, 0.10), _form("body", 0.05, 0.70, 0.90, 0.25, idx=1))
    roh = _zip({
        "ppt/presentation.xml": _PRAESENTATION,
        "ppt/slides/slide1.xml": _folie(_form("title"), _form(None, idx=1)),
        "ppt/slides/slide2.xml": _folie(_form("title")),
        "ppt/slides/_rels/slide1.xml.rels": _rels((_LAYOUT_TYP, "../slideLayouts/slideLayout1.xml")),
        "ppt/slides/_rels/slide2.xml.rels": _rels((_LAYOUT_TYP, "../slideLayouts/slideLayout1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": layout,
    })
    zeilen = folien_aufbau(roh).splitlines()
    eins = next(z for z in zeilen if z.startswith("Folie 1"))
    zwei = next(z for z in zeilen if z.startswith("Folie 2"))
    assert "title mitte (x 30 %, y 45 %" in eins and "unten" in eins     # idx 1 aus dem Layout: body unten
    assert "title mitte (x 30 %, y 45 %" in zwei                         # Layout zweimal genutzt


def test_folien_aufbau_hoechstens_max_folien():
    roh = _zip({f"ppt/slides/slide{n}.xml": _folie(_form("title", 0.05, 0.04, 0.4, 0.1)) for n in range(1, 13)})
    zeilen = [z for z in folien_aufbau(roh, max_folien=10).splitlines() if z.startswith("Folie ")]
    assert [z.split(":")[0] for z in zeilen] == [f"Folie {n}" for n in range(1, 11)]


def test_folien_aufbau_offene_formen_bleiben_linear():
    offen = '<p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:pic>' * 200_000   # ~16 MB
    roh = _zip({"ppt/slides/slide1.xml": _folie(offen), "ppt/slides/slide2.xml": _folie(offen + "</p:pic>")})
    start = time.perf_counter()
    text = folien_aufbau(roh)
    assert time.perf_counter() - start < 5     # quadratisch waeren es Stunden
    assert "Folie 1: keine Platzhalter" in text and "Folie 2:" in text


def test_folien_aufbau_hoechstens_500_formen_je_teil():
    roh = _zip({"ppt/slides/slide1.xml": _folie(*[_form("body", 0.05, 0.3, 0.9, 0.6, idx=i) for i in range(600)])})
    folie = next(z for z in folien_aufbau(roh).splitlines() if z.startswith("Folie 1"))
    assert folie.count("body ") == 500


def _xfrm(x, y, cx, cy) -> str:
    return (f'<a:xfrm><a:off x="{int(_BREITE * x)}" y="{int(_HOEHE * y)}"/>'
            f'<a:ext cx="{int(_BREITE * cx)}" cy="{int(_HOEHE * cy)}"/></a:xfrm>')


def _textfeld(x, y, cx, cy, text="Erfundener Text", sz=None) -> str:
    """Frei gesetztes Textfeld ohne Platzhalter, wie Canva oder Google es exportieren."""
    rpr = f'<a:rPr lang="de-DE" sz="{sz}"/>' if sz else '<a:rPr lang="de-DE"/>'
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="TextBox"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr>{_xfrm(x, y, cx, cy)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>{rpr}<a:t>{text}</a:t></a:r>'
            '<a:endParaRPr lang="de-DE" sz="9900"/></a:p></p:txBody></p:sp>')


def _flaeche(x, y, cx, cy, farbe=None, fuellung="") -> str:
    """Form ohne Text (leerer Absatz wie bei PowerPoint), Linienfarbe darf nicht als Fuellung gelten."""
    fill = f'<a:solidFill><a:srgbClr val="{farbe}"/></a:solidFill>' if farbe else fuellung
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="4" name="Rechteck"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr>{_xfrm(x, y, cx, cy)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill}'
            '<a:ln><a:solidFill><a:srgbClr val="000000"/></a:solidFill></a:ln></p:spPr>'
            '<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr algn="ctr"/><a:r><a:t> </a:t></a:r></a:p></p:txBody>'
            '</p:sp>')


def _pic(x, y, cx, cy) -> str:
    return ('<p:pic><p:nvPicPr><p:cNvPr id="5" name="Bild"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
            '</p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/>'
            f'</a:stretch></p:blipFill><p:spPr>{_xfrm(x, y, cx, cy)}<a:prstGeom prst="rect"><a:avLst/>'
            '</a:prstGeom></p:spPr></p:pic>')


def _freie_zeilen(text: str, n: int) -> list[str]:
    """Die eingerueckten Zeilen unter der Zeile "Folie n: ..." bis zur naechsten Folie."""
    zeilen = text.splitlines()
    start = next(i for i, z in enumerate(zeilen) if z.startswith(f"Folie {n}:"))
    folgende = []
    for z in zeilen[start + 1:]:
        if not z.startswith("  "):
            break
        folgende.append(z)
    return folgende


def test_folien_aufbau_nennt_freie_formen():
    """Ein Deck ohne Platzhalter (Canva-/Google-Export): Titel-Textfeld oben links, Balken darunter, Fliesstext
    links, Bild rechts, Logo klein unten rechts. Je Form eine Zeile mit Art, Bereich der Formmitte, Lage und
    Breite in Prozent, groesster Schrift oder Fuellfarbe; nie der Textinhalt."""
    grund = '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFF8E6"/></a:solidFill></p:bgPr></p:bg>'
    bildflaeche = '<a:blipFill><a:blip r:embed="rId3"/></a:blipFill>'
    roh = _zip({
        "ppt/presentation.xml": _PRAESENTATION,
        "ppt/slides/slide1.xml": _folie(
            _textfeld(0.05, 0.05, 0.40, 0.12, "Geheimer Titeltext", sz=4000),
            _flaeche(0.05, 0.20, 0.25, 0.016, farbe="E8A020"),
            _textfeld(0.05, 0.30, 0.45, 0.60, "Geheimer Fliesstext"),
            _pic(0.57, 0.27, 0.39, 0.46),
            _pic(0.89, 0.84, 0.075, 0.13),
            _flaeche(0.97, 0.10, 0.01, 0.80, farbe="112233"),         # duenn senkrecht: Linie
            _flaeche(0.40, 0.40, 0.20, 0.20),                         # ohne eigene Fuellfarbe: Flaeche
            _flaeche(0.70, 0.05, 0.20, 0.20, fuellung=bildflaeche),   # Bild als Fuellung einer Form
            '<p:sp><p:nvSpPr><p:cNvPr id="9" name="ohne Lage"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/></p:sp>',
            grund=grund),
    })
    text = folien_aufbau(roh)
    assert "Folie 1: Hintergrund #fff8e6" in text.splitlines()          # die Folienzeile bleibt wie bisher
    assert _freie_zeilen(text, 1) == [
        "  - Textfeld oben links (x 5 %, y 5 %, Breite 40 %), Schrift bis 40 pt",
        "  - Balken oben links (x 5 %, y 20 %, Breite 25 %), Farbe #e8a020",
        "  - Textfeld mitte links (x 5 %, y 30 %, Breite 45 %)",
        "  - Bild mitte rechts (x 57 %, y 27 %, Breite 39 %)",
        "  - Bild klein unten rechts (x 89 %, y 84 %, Breite 8 %)",
        "  - Linie mitte rechts (x 97 %, y 10 %, Breite 1 %), Farbe #112233",
        "  - Fläche mitte (x 40 %, y 40 %, Breite 20 %)",
        "  - Bild oben rechts (x 70 %, y 5 %, Breite 20 %)",
    ]
    assert "Geheim" not in text


@pytest.mark.parametrize("x, breite, waagrecht", [
    (0.10, 0.80, "mitte"),       # zentriert: Raender 10 / 10
    (0.05, 0.68, "links"),       # breit linksbuendig wie im Probelauf: Raender 5 / 27, Mitte bei 39 %
    (0.27, 0.68, "rechts"),      # breit rechtsbuendig: Raender 27 / 5, Mitte bei 61 %
    (0.20, 0.65, "mitte"),       # Raender 20 / 15: Unterschied unter 10 Punkten
    (0.89, 0.075, "rechts"),     # kleines Logo
])
def test_folien_aufbau_waagrecht_nach_den_raendern(x, breite, waagrecht):
    """Links/mitte/rechts entscheiden die Raender (links = x, rechts = 100 - x - Breite, in Prozent der
    Folienbreite): Unterschied unter 10 Punkten "mitte", sonst die Seite mit dem kleineren Rand. Gilt fuer freie
    Formen und Platzhalter gleich; senkrecht zaehlt weiter die Formmitte."""
    roh = _zip({"ppt/slides/slide1.xml": _folie(_form("title", x, 0.05, breite, 0.12),
                                                _textfeld(x, 0.05, breite, 0.12, sz=4000))})
    text = folien_aufbau(roh)
    assert text.splitlines()[0].startswith(f"Folie 1: title oben {waagrecht} (")
    assert _freie_zeilen(text, 1)[0].startswith(f"  - Textfeld oben {waagrecht} (")


def test_folien_aufbau_platzhalter_und_freie_formen_zusammen():
    roh = _zip({"ppt/slides/slide1.xml": _folie(_form("title", 0.05, 0.04, 0.40, 0.12), _pic(0.85, 0.85, 0.1, 0.1)),
                "ppt/slides/slide2.xml": _folie(_form("title", 0.05, 0.04, 0.40, 0.12))})
    text = folien_aufbau(roh)
    zeilen = text.splitlines()
    assert zeilen[0].startswith("Folie 1: title oben links (x 5 %, y 4 %")
    assert _freie_zeilen(text, 1) == ["  - Bild klein unten rechts (x 85 %, y 85 %, Breite 10 %)"]
    assert _freie_zeilen(text, 2) == []


def test_folien_aufbau_freie_formen_hoechstens_zwoelf_je_folie():
    """Je Folie hoechstens _FREIE_MAX Zeilen, der Rest als "+n weitere"; gezaehlt wird nur innerhalb der
    _MAX_FORMEN Formen des linearen Durchlaufs."""
    assert stil_bilder._FREIE_MAX == 12
    roh = _zip({"ppt/slides/slide1.xml": _folie(*[_pic(0.1, 0.1, 0.2, 0.2) for _ in range(15)]),
                "ppt/slides/slide2.xml": _folie(*[_pic(0.1, 0.1, 0.2, 0.2) for _ in range(600)])})
    text = folien_aufbau(roh)
    eins, zwei = _freie_zeilen(text, 1), _freie_zeilen(text, 2)
    assert len(eins) == 13 and eins[-1] == "  - +3 weitere Formen"
    assert len(zwei) == 13 and zwei[-1] == f"  - +{stil_bilder._MAX_FORMEN - 12} weitere Formen"


def test_folien_aufbau_freie_formen_bleiben_linear():
    offen = '<p:sp><p:spPr><a:xfrm><a:off x="1" y="1"/><a:ext cx="9" cy="9"/></a:xfrm></p:spPr>' * 200_000
    roh = _zip({"ppt/slides/slide1.xml": _folie(offen), "ppt/slides/slide2.xml": _folie(offen + "</p:sp>")})
    start = time.perf_counter()
    text = folien_aufbau(roh)
    assert time.perf_counter() - start < 5
    assert "Folie 1: keine Platzhalter" in text and "Folie 2:" in text


@pytest.mark.parametrize("roh", [b"", b"kein zip", _zip({"word/document.xml": "<w:document/>"})])
def test_folien_aufbau_leer_bei_fehlern(roh):
    assert folien_aufbau(roh) == ""
