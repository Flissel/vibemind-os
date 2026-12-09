"""unterlagen: Folien (.pptx) ohne fremdes Paket lesen.

Die Dateien baut jeder Test selbst mit zipfile; alle Texte sind erfunden.
"""
import io
import time
import zipfile

from spaces.marketing.claw import unterlagen
from spaces.marketing.claw.unterlagen import _pptx_text, text_aus

_NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')

THEMA = (
    f'<?xml version="1.0" encoding="UTF-8"?><a:theme {_NS} name="Erfunden"><a:themeElements>'
    '<a:clrScheme name="Beispiel">'
    '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
    '<a:lt1><a:sysClr lastClr="FFFFFF"  val="window" /></a:lt1>'
    '<a:dk2><a:srgbClr val="2F7D5B"/></a:dk2>'
    '<a:lt2><a:srgbClr  val = "F4EDE4" ></a:srgbClr></a:lt2>'
    '<a:accent1><a:srgbClr val="2f7d5b"/></a:accent1>'
    '</a:clrScheme>'
    '<a:fontScheme name="Beispiel">'
    '<a:majorFont><a:latin typeface="Playfair Display" panose="00000000000000000000"/><a:ea typeface=""/></a:majorFont>'
    '<a:minorFont><a:latin panose="020B0604020202020204"  typeface="Source Sans 3"/></a:minorFont>'
    '</a:fontScheme>'
    '<a:fmtScheme name="x"><a:srgbClr val="ABCDEF"/></a:fmtScheme>'
    '</a:themeElements></a:theme>'
)


def _absatz(*laeufe: str) -> str:
    return "<a:p>" + "".join(f"<a:r><a:rPr lang=\"de-DE\"/><a:t>{t}</a:t></a:r>" for t in laeufe) + "</a:p>"


def _folie(*absaetze: str) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><p:sld {_NS}><p:cSld><p:spTree>'
            f'<p:sp><p:txBody>{"".join(absaetze)}</p:txBody></p:sp>'
            '</p:spTree></p:cSld></p:sld>')


def _notiz(*absaetze: str) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><p:notes {_NS}><p:cSld><p:spTree>'
            '<p:sp><p:nvSpPr><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr><p:txBody><a:p>'
            '<a:fld id="{1}" type="slidenum"><a:t>7</a:t></a:fld></a:p></p:txBody></p:sp>'
            f'<p:sp><p:txBody>{"".join(absaetze)}</p:txBody></p:sp>'
            '</p:spTree></p:cSld></p:notes>')


def _pptx(folien: dict[int, str], notizen: dict[int, str] | None = None, thema: str | None = None,
          extra: dict[str, str] | None = None) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        if thema is not None:
            z.writestr("ppt/theme/theme1.xml", thema)
        for n, xml in folien.items():
            z.writestr(f"ppt/slides/slide{n}.xml", xml)
        for n, xml in (notizen or {}).items():
            z.writestr(f"ppt/notesSlides/notesSlide{n}.xml", xml)
        for name, inhalt in (extra or {}).items():
            z.writestr(name, inhalt)
    return puffer.getvalue()


def test_folien_und_notizen_in_reihenfolge():
    roh = _pptx(
        {10: _folie(_absatz("Zehn")), 2: _folie(_absatz("Beispiel ", "Blumenladen"), _absatz(""),
                                              _absatz("Frische Sträusse"))},
        notizen={2: _notiz(_absatz("Lächeln"), _absatz("nicht vergessen"))},
    )
    assert _pptx_text(roh) == ("Folie 2:\nBeispiel Blumenladen\nFrische Sträusse\n"
                               "Notizen: Lächeln\nnicht vergessen\n"
                               "Folie 10:\nZehn")


def test_notizen_folgen_der_beziehung_der_folie():
    # Folie 1 ohne Notizen, Folie 2 mit: PowerPoint nennt deren Notiz notesSlide1.xml
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="x">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            '<Relationship Target="../notesSlides/notesSlide1.xml" Id="rId2" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"/>'
            '</Relationships>')
    leer = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="x"></Relationships>'
    roh = _pptx({1: _folie(_absatz("Eins")), 2: _folie(_absatz("Zwei"))},
                notizen={1: _notiz(_absatz("gehört zu zwei"))},
                extra={"ppt/slides/_rels/slide1.xml.rels": leer, "ppt/slides/_rels/slide2.xml.rels": rels})
    assert _pptx_text(roh) == "Folie 1:\nEins\nFolie 2:\nZwei\nNotizen: gehört zu zwei"


def _rels_auf(ziel: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="x">'
            f'<Relationship Id="rId2" Target="{ziel}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"/>'
            '</Relationships>')


def _lesen_zaehlen(monkeypatch) -> dict[str, list[int]]:
    """Name -> Groessen je tatsaechlichem Lesen eines Mitglieds."""
    gelesen: dict[str, list[int]] = {}
    echt = zipfile.ZipFile.read

    def zaehlen(self, name, pwd=None):
        daten = echt(self, name, pwd)
        gelesen.setdefault(getattr(name, "filename", name), []).append(len(daten))
        return daten

    monkeypatch.setattr(zipfile.ZipFile, "read", zaehlen)
    return gelesen


def test_gemeinsame_grosse_notiz_wird_nur_einmal_gelesen(monkeypatch):
    # 200 Folien, deren Beziehungen alle auf dieselbe grosse Notizseite ohne Text zeigen
    notiz = _notiz(_absatz("")).replace("</p:spTree>", "<p:sp>" + "<a:p></a:p>" * 150_000 + "</p:sp></p:spTree>")
    folien = {n: _folie(_absatz(f"Text {n}")) for n in range(1, 201)}
    extra = {f"ppt/slides/_rels/slide{n}.xml.rels": _rels_auf("../notesSlides/notesSlide1.xml") for n in folien}
    roh = _pptx(folien, notizen={1: notiz}, extra=extra)
    assert len(roh) < 200_000
    gelesen = _lesen_zaehlen(monkeypatch)
    beginn = time.perf_counter()
    assert _pptx_text(roh) == "\n".join(f"Folie {n}:\nText {n}" for n in range(1, 201))
    assert time.perf_counter() - beginn < 3
    assert max(len(v) for v in gelesen.values()) == 1
    assert sum(sum(v) for v in gelesen.values()) <= unterlagen._MAX_ENTPACKT


def test_gemeinsame_notiz_nur_bei_der_ersten_folie():
    extra = {f"ppt/slides/_rels/slide{n}.xml.rels": _rels_auf("../notesSlides/notesSlide1.xml") for n in (1, 2)}
    roh = _pptx({1: _folie(_absatz("Eins")), 2: _folie(_absatz("Zwei"))},
                notizen={1: _notiz(_absatz("Frische Sträusse"))}, extra=extra)
    assert _pptx_text(roh) == "Folie 1:\nEins\nNotizen: Frische Sträusse\nFolie 2:\nZwei"


def test_byte_budget_aus_haelt_an_und_behaelt_das_gelesene(monkeypatch):
    # Vorab-Pruefung und Budget nutzen dieselbe Grenze; ohne Mehrfachlesen wird das Budget daher nie
    # erreicht. Hier startet der Leser mit kleinerem Budget: Thema und Folie 1 passen, Folie 2 nicht mehr.
    folien = {n: _folie(_absatz(f"Text {n}")) for n in range(1, 4)}
    roh = _pptx(folien, thema=THEMA)
    knapp = len(THEMA.encode()) + len(folien[1].encode())

    class KnapperLeser(unterlagen._ZipLeser):
        def __init__(self, z, infos):
            super().__init__(z, infos)
            self.rest = knapp

    monkeypatch.setattr(unterlagen, "_ZipLeser", KnapperLeser)
    zeilen = _pptx_text(roh).split("\n")
    assert zeilen[0].startswith("Farben der Folienvorlage: ") and zeilen[2:] == ["Folie 1:", "Text 1"]


def test_doppelte_foliennummer_nur_einmal():
    roh = _pptx({}, extra={"ppt/slides/slide0001.xml": _folie(_absatz("Erste")),
                           "ppt/slides/slide1.xml": _folie(_absatz("Zweite"))})
    assert _pptx_text(roh) == "Folie 1:\nErste"


def test_notiz_ziel_wie_im_verweis_geschrieben():
    roh = _pptx({1: _folie(_absatz("Eins"))},
                extra={"ppt/notesSlides/notesSlide007.xml": _notiz(_absatz("Sieben")),
                       "ppt/notesSlides/notesSlide7.xml": _notiz(_absatz("Falsch")),
                       "ppt/slides/_rels/slide1.xml.rels": _rels_auf("../notesSlides/notesSlide007.xml")})
    assert _pptx_text(roh) == "Folie 1:\nEins\nNotizen: Sieben"


def test_notiz_ziel_ausserhalb_der_notizen_zaehlt_nicht():
    roh = _pptx({1: _folie(_absatz("Eins")), 2: _folie(_absatz("Zwei"))},
                extra={"ppt/slides/_rels/slide1.xml.rels": _rels_auf("slide2.xml")})
    assert _pptx_text(roh) == "Folie 1:\nEins\nFolie 2:\nZwei"


def test_farben_und_schriften_aus_dem_thema():
    zeilen = _pptx_text(_pptx({1: _folie(_absatz("Hallo"))}, thema=THEMA)).split("\n")
    assert zeilen[0] == "Farben der Folienvorlage: #000000, #ffffff, #2f7d5b, #f4ede4"
    assert zeilen[1] == "Schriften der Folienvorlage: Überschriften Playfair Display, Text Source Sans 3"
    assert zeilen[2:] == ["Folie 1:", "Hallo"]


def test_leere_schrift_wird_weggelassen():
    thema = THEMA.replace('typeface="Source Sans 3"', 'typeface=""')
    zeilen = _pptx_text(_pptx({}, thema=thema)).split("\n")
    assert zeilen[1] == "Schriften der Folienvorlage: Überschriften Playfair Display"


def test_ohne_thema_nur_text():
    assert _pptx_text(_pptx({1: _folie(_absatz("Frische Sträusse"))})) == "Folie 1:\nFrische Sträusse"


def test_fremde_foliendateien_werden_ignoriert():
    roh = _pptx({1: _folie(_absatz("Eins"))},
                extra={"ppt/slides/slide1.xml.bak": _folie(_absatz("Alt")),
                       "ppt/slides/slideX.xml": _folie(_absatz("Fremd")),
                       "ppt/slides/sub/slide3.xml": _folie(_absatz("Tief")),
                       "ppt/slideLayouts/slideLayout1.xml": _folie(_absatz("Vorlage"))})
    assert _pptx_text(roh) == "Folie 1:\nEins"


def test_folie_ohne_text_entfaellt():
    roh = _pptx({1: _folie(), 2: _folie(_absatz("Zwei"))})
    assert _pptx_text(roh) == "Folie 2:\nZwei"


def test_kein_zip_ergibt_leer():
    for roh in (b"kein zip", b"PK\x03\x04 kaputt", b""):
        assert _pptx_text(roh) == ""
        assert text_aus("a.pptx", roh) == ""


def test_zip_ohne_ppt_inhalt_ergibt_leer():
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("word/document.xml", "<w:document/>")
    assert _pptx_text(puffer.getvalue()) == ""


def test_zu_gross_entpackt_ergibt_leer(monkeypatch):
    roh = _pptx({1: _folie(_absatz("Hallo"))}, thema=THEMA)
    monkeypatch.setattr(unterlagen, "_MAX_ENTPACKT", 100)
    assert _pptx_text(roh) == ""
    assert text_aus("a.pptx", roh) == ""


def test_zu_grosse_einzeldatei_wird_uebersprungen(monkeypatch):
    gross = _folie(_absatz("x" * 5000))
    roh = _pptx({1: gross, 2: _folie(_absatz("Klein"))})
    monkeypatch.setattr(unterlagen, "_MAX_DOCUMENT_XML", 1000)
    assert _pptx_text(roh) == "Folie 2:\nKlein"


def test_zu_grosses_thema_wird_uebersprungen(monkeypatch):
    thema = THEMA.replace("</a:theme>", "<a:extLst>" + " " * 2000 + "</a:extLst></a:theme>")
    roh = _pptx({1: _folie(_absatz("Hallo"))}, thema=thema)
    monkeypatch.setattr(unterlagen, "_MAX_DOCUMENT_XML", 1000)
    assert _pptx_text(roh) == "Folie 1:\nHallo"


def test_kaputte_einzeldatei_wird_uebersprungen():
    roh = bytearray(_pptx({1: _folie(_absatz("Eins")), 2: _folie(_absatz("Zwei"))}))
    # Pruefsumme von slide1.xml im lokalen Kopf und im Verzeichnis verfaelschen
    with zipfile.ZipFile(io.BytesIO(bytes(roh))) as z:
        crc = z.getinfo("ppt/slides/slide1.xml").CRC.to_bytes(4, "little")
    roh = bytes(roh).replace(crc, b"\x00\x00\x00\x00")
    assert _pptx_text(roh) == "Folie 2:\nZwei"


def test_hoechstens_max_seiten_folien(monkeypatch):
    roh = _pptx({n: _folie(_absatz(f"Text {n}")) for n in range(1, 6)})
    monkeypatch.setattr(unterlagen, "_MAX_SEITEN", 3)
    assert _pptx_text(roh) == "Folie 1:\nText 1\nFolie 2:\nText 2\nFolie 3:\nText 3"


def test_grenze_schneidet(monkeypatch):
    roh = _pptx({n: _folie(_absatz("w" * 40)) for n in range(1, 30)}, thema=THEMA)
    monkeypatch.setattr(unterlagen, "LESE_GRENZE", 50)
    assert 0 < len(_pptx_text(roh)) <= 50
    assert 0 < len(text_aus("a.pptx", roh)) <= 50


def test_grenze_schneidet_echte_grenze():
    roh = _pptx({n: _folie(_absatz("w" * 4000)) for n in range(1, 40)})
    assert len(_pptx_text(roh)) <= unterlagen.LESE_GRENZE


def test_viele_offene_tags_bleiben_schnell():
    # ohne lineare Muster liefe jede offene Stelle bis ans Dateiende (quadratisch, Minuten)
    folie = "<a:p>" + "<a:t>" * 100_000 + "<a:fld x" * 50_000 + "<a:br" * 50_000 + "</a:p>" + _absatz("Ende")
    thema = "<a:clrScheme>" * 50_000 + "<a:majorFont><a:latin typeface=\"" * 20_000
    roh = _pptx({1: folie}, thema=thema)
    beginn = time.perf_counter()
    assert _pptx_text(roh) == "Folie 1:\nEnde"
    assert time.perf_counter() - beginn < 5


def test_feld_mitten_im_absatz_faellt_weg():
    xml = _folie('<a:p><a:r><a:t>Seite </a:t></a:r><a:fld id="{2}" type="slidenum"><a:rPr/><a:t>4</a:t></a:fld>'
                 '<a:r><a:t> von Beispiel</a:t></a:r><a:br/><a:r><a:t>Zeile</a:t></a:r></a:p>')
    assert _pptx_text(_pptx({1: xml})) == "Folie 1:\nSeite  von Beispiel Zeile"


def test_xml_zeichen_zurueck():
    roh = _pptx({1: _folie(_absatz("Blumen &amp; Sträusse &lt;frisch&gt; "), _absatz("&#228;&#x2013;&quot;"))})
    assert _pptx_text(roh) == 'Folie 1:\nBlumen & Sträusse <frisch> \nä–"'


def test_text_aus_waehlt_den_leser():
    roh = _pptx({1: _folie(_absatz("Beispiel Blumenladen"))},
                notizen={1: _notiz(_absatz("Frische Sträusse"))}, thema=THEMA)
    t = text_aus("Vortrag.PPTX", roh)
    assert t.startswith("Farben der Folienvorlage: #000000")
    # Zeilen werden wie bei allen Unterlagen zu Leerzeichen; das Foliennummer-Feld der Notizseite ist kein Text
    assert t.endswith("Folie 1: Beispiel Blumenladen Notizen: Frische Sträusse")
