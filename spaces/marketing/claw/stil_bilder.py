"""Bilder und Folienaufbau aus Unterlagen herausloesen, fuer das Stilprofil der Marke. Ohne Modell, ohne Netz.

`bilder_aus` holt die Bilder einer Unterlage (Folien, Dokument, PDF, Bilddatei), `auswahl` waehlt die
groessten zum Beschreiben, `folien_aufbau` fasst die Lage der Platzhalter je Folie als kurzen Text, darunter je
frei gesetzter Form (Textfeld, Bild, Balken, Linie, Flaeche; typisch fuer Canva-/Google-Exporte) eine Zeile.
Es gelten die Grenzen aus `unterlagen` (Byte-Budget je Archiv, hoechstens _MAX_SEITEN Folien/Seiten); dekodiert
werden je Unterlage hoechstens KANDIDATEN_MAX Bilder, nur in den Formaten, die genommen werden (_BILD_FORMATE).
Keine Funktion wirft; Unlesbares wird zum Hinweis (`bilder_aus`) oder zu "" (`folien_aufbau`).
pypdfium2 gibt es nur am PC: fehlt es, liefern PDFs einen Hinweis statt Bilder.
"""
from __future__ import annotations

import hashlib
import html
import io
import os
import posixpath
import re
import zipfile
from dataclasses import dataclass

from spaces.marketing.claw.pdf_bilder import _SPERRE   # pdfium ist nicht fadensicher: dieselbe Sperre
from spaces.marketing.claw.unterlagen import (_BEZIEHUNG, _FOLIE, _MAX_DOCUMENT_XML, _MAX_ENTPACKT, _MAX_SEITEN,
                                              _ZIEL, _block, _BudgetAus, _ZipLeser)

MIN_KANTE = 300
BESCHREIBEN_MAX = 18
KANDIDATEN_MAX = 60         # je Unterlage hoechstens so viele Bilder dekodiert (die ersten in Lesereihenfolge)
# Groesser wird kein Bild entpackt (rund 8000 x 5000), damit ein einzelnes Bild den Speicher nicht sprengt.
_MAX_PIXEL = 40_000_000
_IN_ARCHIVEN = {"png", "jpg", "jpeg", "jpe", "jfif", "bmp", "tif", "tiff"}   # emf, wmf, svg, gif u. a. nicht
_BILDDATEIEN = {".png", ".jpg", ".jpeg"}
_ALS_JPG = {"JPEG", "MPO"}
_ALS_PNG = {"PNG", "BMP", "TIFF"}
# Image.open nur mit diesen Decodern (_ALS_JPG | _ALS_PNG). MPO hat keinen eigenen Eintrag: Pillow oeffnet es ueber
# den JPEG-Decoder (Format danach "MPO"); ein "MPO" hier wirft KeyError.
_BILD_FORMATE = ("JPEG", "PNG", "BMP", "TIFF")
_PNG_MODI = {"1", "L", "LA", "P", "RGB", "RGBA", "I", "I;16"}
_TYP = re.compile(r"\bType\s*=\s*[\"']([^\"']*)[\"']")
_EXTERN = re.compile(r"\bTargetMode\s*=\s*[\"']External[\"']")


@dataclass(frozen=True)
class Bild:
    kennung: str      # sha256 von roh, erste 32 Hex
    endung: str       # "png" oder "jpg"
    roh: bytes
    breite: int
    hoehe: int
    herkunft: str     # "Folie 3", "Folien-Datei", "Dokument", "Seite 2", "Datei"


class _Leser(_ZipLeser):
    """_ZipLeser mit Rohbytes und Zwischenspeicher fuer XML-Teile, die mehrfach gebraucht werden (Layouts)."""

    def __init__(self, z: zipfile.ZipFile):
        super().__init__(z, {i.filename: i for i in z.infolist()})
        self.rest = _MAX_ENTPACKT
        self._xml: dict[str, str] = {}

    def teil(self, name: str) -> str:
        if name not in self._xml:
            self._xml[name] = self.xml(name)
        return self._xml[name]

    def roh(self, name: str) -> bytes:
        """Bytes des Teils; b"" wenn er fehlt, zu gross oder kaputt ist; _BudgetAus wenn das Budget aus ist."""
        info = self.infos.get(name)
        if info is None or name in self.gelesen or info.file_size > _MAX_DOCUMENT_XML:
            return b""
        if info.file_size > self.rest:
            raise _BudgetAus
        self.gelesen.add(name)
        self.rest -= info.file_size
        try:
            return self.z.read(info)
        except Exception:  # kaputter oder verschluesselter Teil: nur diesen ueberspringen
            return b""


class _Sammlung:
    """Bilder eines Aufrufs: doppelte Kennung einmal, alle zusammen hoechstens _MAX_ENTPACKT Bytes. `kandidat`
    zaehlt die Bilder, die dekodiert werden sollen: ab KANDIDATEN_MAX sagt es nein und merkt sich das."""

    def __init__(self):
        self.bilder: list[Bild] = []
        self._kennungen: set[str] = set()
        self._bytes = 0
        self._kandidaten = 0
        self.gekappt = False

    def kandidat(self) -> bool:
        if self._kandidaten >= KANDIDATEN_MAX:
            self.gekappt = True
            return False
        self._kandidaten += 1
        return True

    def dazu(self, bild: Bild | None) -> None:
        if bild is None or bild.kennung in self._kennungen:
            return
        if self._bytes + len(bild.roh) > _MAX_ENTPACKT:
            raise _BudgetAus
        self._kennungen.add(bild.kennung)
        self._bytes += len(bild.roh)
        self.bilder.append(bild)


def _neu(roh: bytes, endung: str, breite: int, hoehe: int, herkunft: str) -> Bild:
    return Bild(hashlib.sha256(roh).hexdigest()[:32], endung, roh, breite, hoehe, herkunft)


def _png(bild) -> bytes:
    if bild.mode not in _PNG_MODI:
        bild = bild.convert("RGBA" if "A" in bild.mode else "RGB")
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


def _passt(breite: int, hoehe: int) -> bool:
    return min(breite, hoehe) >= MIN_KANTE and breite * hoehe <= _MAX_PIXEL


def _bild(roh: bytes, herkunft: str) -> Bild | None:
    """Bild aus Dateibytes; None wenn Format oder Groesse nicht passen. Wirft, wenn die Bytes kein Bild sind."""
    from PIL import Image

    with Image.open(io.BytesIO(roh), formats=_BILD_FORMATE) as bild:
        art, (breite, hoehe) = bild.format, bild.size
        if (art not in _ALS_JPG and art not in _ALS_PNG) or not _passt(breite, hoehe):
            return None
        bild.load()                                         # prueft, dass das (erste) Bild ganz lesbar ist
        if art == "JPEG" or (art == "MPO" and _erstes_bild_ist_jpeg(roh)):
            return _neu(roh, "jpg", breite, hoehe, herkunft)
        return _neu(roh if art == "PNG" else _png(bild), "png", breite, hoehe, herkunft)


def _erstes_bild_ist_jpeg(roh: bytes) -> bool:
    """MPO (Handykamera, mehrere Bilder) ist vorne ein gewoehnliches JPEG; nur dann bleiben die Bytes."""
    from PIL import JpegImagePlugin

    try:
        with JpegImagePlugin.JpegImageFile(io.BytesIO(roh)) as jpeg:
            jpeg.load()
        return True
    except Exception:  # erstes Bild kein lesbares JPEG: wird PNG
        return False


def _beziehungen(leser: _Leser, teil: str) -> list[tuple[str, str]]:
    """(Typ, Teilname) aus den Beziehungen eines Teils, Ziele relativ zu dessen Ordner aufgeloest."""
    ordner, datei = posixpath.split(teil)
    ziele = []
    for tag in _BEZIEHUNG.findall(leser.teil(posixpath.join(ordner, "_rels", datei + ".rels"))):
        ziel, typ = _ZIEL.search(tag), _TYP.search(tag)
        if ziel is None or _EXTERN.search(tag):
            continue
        roh = html.unescape(ziel.group(1) if ziel.group(1) is not None else ziel.group(2)).strip()
        name = posixpath.normpath(roh.lstrip("/") if roh.startswith("/") else posixpath.join(ordner, roh))
        ziele.append((typ.group(1) if typ else "", name))
    return ziele


def _folien(leser: _Leser) -> list[tuple[int, str]]:
    """(Nummer, Teilname) der Folien nach Nummer, je Nummer der erste Name, hoechstens _MAX_SEITEN."""
    folien: dict[int, str] = {}
    for name in sorted(leser.infos):
        if (m := _FOLIE.fullmatch(name)):
            folien.setdefault(int(m.group(1)), name)
    return sorted(folien.items())[:_MAX_SEITEN]


def _endung(name: str) -> str:
    return posixpath.splitext(name)[1].lower().lstrip(".")


def _aus_archiv(leser: _Leser, sammlung: _Sammlung, ordner: str, herkunft: dict[str, str], sonst: str) -> None:
    medien = [n for n in leser.infos if n.startswith(ordner) and _endung(n) in _IN_ARCHIVEN]
    folge = {h: i for i, h in enumerate(dict.fromkeys(herkunft.values()))}
    for name in sorted(medien, key=lambda n: (folge.get(herkunft.get(n, sonst), len(folge)), n)):
        if not sammlung.kandidat():
            break
        roh = leser.roh(name)
        try:
            bild = _bild(roh, herkunft.get(name, sonst)) if roh else None
        except Exception:  # kaputtes Einzelbild: ueberspringen
            continue
        sammlung.dazu(bild)


def _pptx(roh: bytes, sammlung: _Sammlung) -> None:
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        leser = _Leser(z)
        herkunft: dict[str, str] = {}
        for n, folie in _folien(leser):
            for _, ziel in _beziehungen(leser, folie):
                if ziel.startswith("ppt/media/"):
                    herkunft.setdefault(ziel, f"Folie {n}")
        _aus_archiv(leser, sammlung, "ppt/media/", herkunft, "Folien-Datei")


def _docx(roh: bytes, sammlung: _Sammlung) -> None:
    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        _aus_archiv(_Leser(z), sammlung, "word/media/", {}, "Dokument")


class _KeinPdfium(Exception):
    pass


def _pdf(roh: bytes, sammlung: _Sammlung) -> None:
    """Eingebettete Bildobjekte je Seite als PNG, ohne die Seite zu rendern."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as pdfium_c
    except ImportError as e:
        raise _KeinPdfium from e
    with _SPERRE:
        pdf = pdfium.PdfDocument(bytes(roh))
        try:
            for i in range(min(len(pdf), _MAX_SEITEN)):
                seite = pdf[i]
                try:
                    for objekt in seite.get_objects(filter=(pdfium_c.FPDF_PAGEOBJ_IMAGE,)):
                        try:
                            breite, hoehe = objekt.get_px_size()
                            if not _passt(breite, hoehe):
                                continue
                            if not sammlung.kandidat():
                                return
                            pil = objekt.get_bitmap(render=False).to_pil()
                            sammlung.dazu(_neu(_png(pil), "png", pil.width, pil.height, f"Seite {i + 1}"))
                        except _BudgetAus:
                            raise
                        except Exception:  # einzelnes Bildobjekt nicht lesbar: ueberspringen
                            continue
                finally:
                    seite.close()
        finally:
            pdf.close()


def _datei(roh: bytes, sammlung: _Sammlung) -> None:
    sammlung.dazu(_bild(roh, "Datei"))


_LESER = {".pptx": _pptx, ".docx": _docx, ".pdf": _pdf, **{e: _datei for e in _BILDDATEIEN}}


def bilder_aus(name: str, roh: bytes) -> tuple[list[Bild], list[str]]:
    """(Bilder, Hinweise) einer Unterlage. Kante unter MIN_KANTE faellt weg, doppelte Bilder kommen einmal.
    Fremde Endungen ergeben ([], []). Wirft nie."""
    leser = _LESER.get(os.path.splitext(str(name))[1].lower())
    if leser is None:
        return [], []
    sammlung = _Sammlung()
    hinweise: list[str] = []
    try:
        leser(roh, sammlung)
    except _BudgetAus:
        hinweise.append(f"{name}: nicht alle Bilder gelesen (Größengrenze erreicht)")
    except _KeinPdfium:
        hinweise.append(f"{name}: Bilder aus PDF nicht verfügbar (pypdfium2 fehlt)")
    except Exception:  # kaputt, verschluesselt, kein Archiv, kein Bild
        hinweise.append(f"{name}: Bilder nicht lesbar")
    if sammlung.gekappt:
        hinweise.append(f"{name}: nur die ersten {KANDIDATEN_MAX} Bilder gelesen")
    return sammlung.bilder, hinweise


def auswahl(bilder: list[Bild], n: int = BESCHREIBEN_MAX) -> list[Bild]:
    """Die n groessten Bilder nach Flaeche; gleich grosse in ihrer Reihenfolge."""
    return sorted(bilder, key=lambda b: -(b.breite * b.hoehe))[:max(0, n)]


# --- Folienaufbau ------------------------------------------------------------------------------------------

_FOLIENGROESSE = re.compile(r"<p:sldSz\b[^<>]*>")
_FORM = re.compile(r"<p:(sp|pic)\b")
_MAX_FORMEN = 500                   # Formen je Teil (Folie, Layout, Master)
_MAX_FORM = 64 * 1024               # Zeichen je Form, in denen Platzhalter und Lage gesucht werden
_FREIE_MAX = 12                     # freie Formen (ohne Platzhalter) je Folie als Zeile, der Rest "+n weitere"
_KLEIN = 15                         # Bild schmaler als so viel Prozent der Folienbreite: "Bild klein"
_DUENN, _LANG, _HAARFEIN = 3, 10, 1  # Prozent der Folie: Balken, Linie (siehe _frei_zeile)
_RAND_MITTE = 10                    # Prozentpunkte: Raender links/rechts naeher beieinander = waagrecht "mitte"
_PLATZHALTER = re.compile(r"<p:ph\b[^<>]*>")
_OFF = re.compile(r"<a:off\b[^<>]*>")
_EXT = re.compile(r"<a:ext\b[^<>]*>")
_TEXTLAUF = re.compile(r"<a:t(?:\s[^<>]*)?>\s*[^\s<]")    # ein Lauf mit sichtbarem Text
_SCHRIFT = re.compile(r"<a:(?:rPr|defRPr)\b[^<>]*>")       # nicht endParaRPr: das Absatzende ist unsichtbar
_LINIE = re.compile(r"<a:ln\b")
_SRGB = re.compile(r"<a:srgbClr\b[^<>]*>")
_STANDARD_GROESSE = (12192000, 6858000)          # PowerPoint-Standard 16:9, falls presentation.xml fehlt
_EMU_JE_CM = 360000
_FORMATE = {"16:9": 16 / 9, "16:10": 16 / 10, "4:3": 4 / 3}


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf"\b{name}\s*=\s*[\"']([^\"'<>]*)[\"']", tag)
    return m.group(1) if m else None


def _zahl(tag: str, name: str) -> int | None:
    wert = _attr(tag, name)
    try:
        return int(wert) if wert is not None else None
    except ValueError:
        return None


def _foliengroesse(xml: str) -> tuple[int, int] | None:
    m = _FOLIENGROESSE.search(xml)
    if not m:
        return None
    breite, hoehe = _zahl(m.group(0), "cx"), _zahl(m.group(0), "cy")
    return (breite, hoehe) if breite and hoehe and breite > 0 and hoehe > 0 else None


def _format_zeile(breite: int, hoehe: int) -> str:
    verhaeltnis = breite / hoehe
    name = next((k for k, v in _FORMATE.items() if abs(verhaeltnis - v) / v < 0.02), None)
    cm = f"{breite / _EMU_JE_CM:.1f} × {hoehe / _EMU_JE_CM:.1f} cm".replace(".", ",")
    return f"Folienformat: {cm} ({name or 'Seitenverhältnis ' + f'{verhaeltnis:.2f}'.replace('.', ',')})"


Lage = tuple[int, int, int, int]                # x, y, Breite, Hoehe in EMU


def _lage(stueck: str) -> Lage | None:
    xfrm = _block(stueck, "xfrm")
    off, ext = _OFF.search(xfrm), _EXT.search(xfrm)
    if not (off and ext):
        return None
    werte = (_zahl(off.group(0), "x"), _zahl(off.group(0), "y"), _zahl(ext.group(0), "cx"), _zahl(ext.group(0), "cy"))
    return werte if None not in werte else None


def _pt(sz: int) -> str:
    return f"{sz / 100:g}".replace(".", ",")      # sz in Hundertstel Punkt


def _frei(art: str, stueck: str, lage: Lage) -> tuple[str, Lage, str]:
    """(Art, Lage, Zusatz) einer Form ohne Platzhalter. Art "Form" (ohne Text) wird erst mit der Foliengroesse
    Balken, Linie oder Flaeche. Nie der Textinhalt."""
    if art == "pic":
        return "Bild", lage, ""
    if _TEXTLAUF.search(stueck):
        groessen = [sz for m in _SCHRIFT.finditer(stueck) if (sz := _zahl(m.group(0), "sz")) and sz > 0]
        return "Textfeld", lage, f"Schrift bis {_pt(max(groessen))} pt" if groessen else ""
    anfang = stueck.find("<p:spPr")
    ende = stueck.find("</p:spPr>", anfang) if anfang >= 0 else -1
    form = stueck[anfang:ende] if ende >= 0 else ""
    if "<a:blipFill" in form:
        return "Bild", lage, ""
    linie = _LINIE.search(form)
    farbe = _SRGB.search(_block(form[:linie.start()] if linie else form, "solidFill"))
    wert = _attr(farbe.group(0), "val") if farbe else None
    return "Form", lage, f"Farbe #{wert.lower()}" if wert else ""


def _formen(xml: str, frei: bool = False) -> tuple[list, list[tuple[str, Lage, str]], int]:
    """(Platzhalter, freie Formen, weitere): je Form mit Platzhalter (Typ, idx, Lage oder None), in Reihenfolge;
    mit frei=True dazu die ersten _FREIE_MAX Formen ohne Platzhalter, aber mit Lage (`_frei`), und die Zahl der
    uebrigen. Linear: jede Form endet an ihrem Schluss-Tag, die Suche geht dahinter weiter (keine ueberlappenden
    Stuecke); fehlt der Schluss-Tag, endet die Suche. Hoechstens _MAX_FORMEN Formen, je _MAX_FORM Zeichen."""
    platzhalter, freie, weitere = [], [], 0
    pos = 0
    for _ in range(_MAX_FORMEN):
        m = _FORM.search(xml, pos)
        if not m:
            break
        schluss = f"</p:{m.group(1)}>"
        ende = xml.find(schluss, m.end())
        if ende < 0:
            break
        pos = ende + len(schluss)
        stueck = xml[m.start():min(ende, m.start() + _MAX_FORM)]
        ph = _PLATZHALTER.search(stueck)
        if ph:
            platzhalter.append((_attr(ph.group(0), "type"), _attr(ph.group(0), "idx"), _lage(stueck)))
        elif frei and (lage := _lage(stueck)):
            if len(freie) < _FREIE_MAX:
                freie.append(_frei(m.group(1), stueck, lage))
            else:
                weitere += 1
    return platzhalter, freie, weitere


def _platzhalter(xml: str) -> list[tuple[str | None, str | None, Lage | None]]:
    return _formen(xml)[0]


def _vorlage_finden(typ, idx, vorlagen):
    """Passende Form in Layout, dann Master: zuerst gleicher idx, sonst gleicher Typ (ohne Typ = body)."""
    for formen in vorlagen:
        treffer = ([f for f in formen if idx is not None and f[1] == idx]
                   or [f for f in formen if (f[0] or "body") == (typ or "body")])
        if treffer and treffer[0][2]:
            return treffer[0]
    return None


def _prozent(lage: Lage, groesse: tuple[int, int]) -> tuple[float, float, float, float]:
    return tuple(100 * w / g for w, g in zip(lage, (groesse[0], groesse[1], groesse[0], groesse[1])))


def _bereich(x: float, y: float, b: float, h: float) -> str:
    """Bereich der Form in Prozent der Folie: "oben links", "mitte rechts", "mitte" usw. Senkrecht das Drittel der
    Formmitte; waagrecht die Raender (links = x, rechts = 100 - x - Breite): unterscheiden sie sich um weniger als
    _RAND_MITTE Punkte "mitte", sonst die Seite mit dem kleineren Rand. So steht ein breites, linksbuendiges
    Titelfeld links, auch wenn seine Mitte weiter rechts liegt."""
    mitte = y + h / 2
    senkrecht = "oben" if mitte < 100 / 3 else "unten" if mitte > 200 / 3 else "mitte"
    links, rechts = x, 100 - (x + b)
    waagrecht = "mitte" if abs(links - rechts) < _RAND_MITTE else "links" if links < rechts else "rechts"
    return "mitte" if senkrecht == waagrecht == "mitte" else f"{senkrecht} {waagrecht}"


def _lage_text(lage: Lage, groesse: tuple[int, int]) -> str:
    x, y, b, h = _prozent(lage, groesse)
    return f"{_bereich(x, y, b, h)} (x {round(x)} %, y {round(y)} %, Breite {round(b)} %, Höhe {round(h)} %)"


def _frei_zeile(art: str, lage: Lage, zusatz: str, groesse: tuple[int, int]) -> str:
    """Eine eingerueckte Zeile je freier Form. Ohne Text: Balken (Hoehe unter _DUENN %, Breite ab _LANG %),
    Linie (senkrecht duenn: Breite unter _DUENN %, Hoehe ab _LANG %; oder unter _HAARFEIN %), sonst Flaeche.
    Bilder unter _KLEIN % der Folienbreite heissen "Bild klein"."""
    x, y, b, h = _prozent(lage, groesse)
    if art == "Form":
        art = ("Balken" if h < _DUENN and b >= _LANG
               else "Linie" if (b < _DUENN and h >= _LANG) or min(b, h) < _HAARFEIN else "Fläche")
    elif art == "Bild" and b < _KLEIN:
        art = "Bild klein"
    zeile = f"  - {art} {_bereich(x, y, b, h)} (x {round(x)} %, y {round(y)} %, Breite {round(b)} %)"
    return f"{zeile}, {zusatz}" if zusatz else zeile


def _hintergrund(xml: str) -> str:
    anfang = xml.find("<p:bg>")
    if anfang < 0:
        anfang = xml.find("<p:bg ")
    ende = xml.find("</p:bg>", anfang) if anfang >= 0 else -1
    if ende < 0:
        return ""
    grund = xml[anfang:ende]
    if "<a:blipFill" in grund:
        return "Hintergrund Bild"
    if "<a:gradFill" in grund:
        return "Hintergrund Verlauf"
    if (m := re.search(r"<a:srgbClr\b[^<>]*>", grund)) and (wert := _attr(m.group(0), "val")):
        return f"Hintergrund #{wert.lower()}"
    if (m := re.search(r"<a:schemeClr\b[^<>]*>", grund)) and (wert := _attr(m.group(0), "val")):
        return f"Hintergrund Themenfarbe {wert}"
    return "Hintergrund gesetzt"


def _folie_zeile(leser: _Leser, n: int, folie: str, groesse: tuple[int, int]) -> str:
    xml = leser.teil(folie)
    vorlagen = []
    layout = next((z for t, z in _beziehungen(leser, folie) if t.endswith("/slideLayout")), None)
    if layout:
        vorlagen.append(_platzhalter(leser.teil(layout)))
        master = next((z for t, z in _beziehungen(leser, layout) if t.endswith("/slideMaster")), None)
        if master:
            vorlagen.append(_platzhalter(leser.teil(master)))
    platzhalter, freie, weitere = _formen(xml, frei=True)
    teile = []
    for typ, idx, lage in platzhalter:
        if lage is None and (vorlage := _vorlage_finden(typ, idx, vorlagen)):
            typ, lage = typ or vorlage[0], vorlage[2]
        name = typ or "obj"
        teile.append(f"{name} {_lage_text(lage, groesse)}" if lage else f"{name} (Lage unbekannt)")
    if (grund := _hintergrund(xml)):
        teile.append(grund)
    zeilen = [f"Folie {n}: " + ("; ".join(teile) if teile else "keine Platzhalter")]
    zeilen += [_frei_zeile(*form, groesse) for form in freie]
    if weitere:
        zeilen.append(f"  - +{weitere} weitere Formen")
    return "\n".join(zeilen)


def folien_aufbau(roh: bytes, max_folien: int = 10) -> str:
    """Folienformat und je Folie (hoechstens max_folien) die Platzhalter mit Lage in Prozent der Folie,
    dazu der Hintergrund, falls die Folie einen setzt; darunter eingerueckt je freier Form mit Lage eine Zeile
    (`_frei_zeile`, hoechstens _FREIE_MAX je Folie). "" bei Fehlern oder ohne Folien."""
    try:
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            leser = _Leser(z)
            folien = _folien(leser)[:max(0, max_folien)]
            if not folien:
                return ""
            groesse = _foliengroesse(leser.teil("ppt/presentation.xml"))
            zeilen = [_format_zeile(*groesse)] if groesse else []
            try:
                for n, folie in folien:
                    zeilen.append(_folie_zeile(leser, n, folie, groesse or _STANDARD_GROESSE))
            except _BudgetAus:
                pass
            return "\n".join(zeilen)
    except Exception:  # kein Zip, kaputte Teile: kein Aufbau
        return ""
