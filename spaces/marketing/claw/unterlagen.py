"""Text aus hochgeladenen Unterlagen (PDF, DOCX, PPTX, TXT, MD) fuer den Gestaltungs-Agenten.

Rein: kein Modell, kein Netz, keine Dateien. `text_aus` wirft nie; was nicht
lesbar ist (kaputt, verschluesselt, leer, fremde Endung), ergibt "".
Grosse Eingaben werden schon beim Lesen begrenzt, nicht erst danach.
"""
import html
import io
import os
import posixpath
import re
import zipfile

MAX_ZEICHEN = 20_000
# Beim Lesen wird weit ueber MAX_ZEICHEN hinaus nichts mehr gesammelt.
LESE_GRENZE = 4 * MAX_ZEICHEN
_MAX_SEITEN = 200
_VERMERK = " [gekürzt]"
_MIN_ANTEIL = 200
# Zip-Bomben-Schutz: python-docx parst word/document.xml komplett (~11 MB RAM je MB XML).
_MAX_DOCUMENT_XML = 20 * 1024 * 1024
_MAX_ENTPACKT = 60 * 1024 * 1024


def _normal(text: str) -> str:
    return " ".join(text.split())


def _pdf_text(roh: bytes) -> str:
    from pypdf import PdfReader

    leser = PdfReader(io.BytesIO(roh))
    if leser.is_encrypted and not leser.decrypt(""):
        return ""
    teile: list[str] = []
    laenge = 0
    for seite in leser.pages[:_MAX_SEITEN]:
        t = (seite.extract_text() or "")[: max(0, LESE_GRENZE - laenge)]
        teile.append(t)
        laenge += len(t)
        if laenge >= LESE_GRENZE:
            break
    return " ".join(teile)


def _docx_text(roh: bytes) -> str:
    from docx import Document

    with zipfile.ZipFile(io.BytesIO(roh)) as z:
        infos = z.infolist()
        if sum(i.file_size for i in infos) > _MAX_ENTPACKT:
            return ""
        if any(i.filename == "word/document.xml" and i.file_size > _MAX_DOCUMENT_XML for i in infos):
            return ""
    dok = Document(io.BytesIO(roh))
    teile: list[str] = []
    laenge = 0

    def sammeln(t: str) -> bool:
        nonlocal laenge
        teile.append(t)
        laenge += len(t)
        return laenge >= LESE_GRENZE

    for absatz in dok.paragraphs:
        if sammeln(absatz.text):
            return " ".join(teile)
    for tabelle in dok.tables:
        for zeile in tabelle.rows:
            for zelle in zeile.cells:
                if sammeln(zelle.text):
                    return " ".join(teile)
    return " ".join(teile)


# Folien (.pptx) ohne fremdes Paket: nur die XML-Teile, tolerant gegen Reihenfolge/Abstand der Attribute.
# Alle Muster bleiben linear: kein ".*?" ueber Tag-Grenzen, Tags enden spaetestens am naechsten "<".
_FOLIE = re.compile(r"ppt/slides/slide([0-9]{1,6})\.xml")
_FARBE = re.compile(r"<a:(srgbClr|sysClr)\b([^<>]*)>")
_FARBWERT = {"srgbClr": re.compile(r"\bval\s*=\s*[\"']([0-9A-Fa-f]{6})[\"']"),
             "sysClr": re.compile(r"\blastClr\s*=\s*[\"']([0-9A-Fa-f]{6})[\"']")}
_LATIN = re.compile(r"<a:latin\b[^<>]*?\btypeface\s*=\s*(?:\"([^\"<>]*)\"|'([^'<>]*)')")
# Text eines Laufs (XML-Text enthaelt kein rohes "<"), Zeilenumbruch, Anfang/Ende eines Feldes
_LAUF = re.compile(r"<a:t(?:\s[^<>]*)?>([^<]*)</a:t>|<a:(br|fld)\b[^<>]*?(/?)>|</a:(fld)>")
_BEZIEHUNG = re.compile(r"<Relationship\b[^<>]*>")
_ZIEL = re.compile(r"\bTarget\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_NOTIZ_TYP = re.compile(r"\bType\s*=\s*[\"'][^\"']*/notesSlide[\"']")
_NOTIZ_DATEI = re.compile(r"ppt/notesSlides/[^/]+\.xml")


class _BudgetAus(Exception):
    """Die Summe der gelesenen Teile erreichte _MAX_ENTPACKT: aufhoeren, Gelesenes behalten."""


class _ZipLeser:
    """Liest jeden Teil eines Archivs hoechstens einmal und haelt ein Byte-Budget fuer den ganzen Aufruf."""

    def __init__(self, z: zipfile.ZipFile, infos: dict):
        self.z, self.infos, self.gelesen, self.rest = z, infos, set(), _MAX_ENTPACKT

    def xml(self, name: str) -> str:
        """Inhalt des Teils; "" wenn er fehlt, schon gelesen ist, ueber _MAX_DOCUMENT_XML liegt oder kaputt ist."""
        info = self.infos.get(name)
        if info is None or name in self.gelesen or info.file_size > _MAX_DOCUMENT_XML:
            return ""
        if info.file_size > self.rest:
            raise _BudgetAus
        self.gelesen.add(name)
        self.rest -= info.file_size
        try:
            return self.z.read(info).decode("utf-8", "replace")   # zipfile liefert hoechstens file_size Bytes
        except Exception:  # kaputter oder verschluesselter Teil: nur diesen ueberspringen
            return ""


def _absaetze(xml: str) -> list[str]:
    """Je Absatz (</a:p>) eine Zeile aus den Laeufen, ohne Felder (Foliennummer, Datum); leere entfallen."""
    zeilen = []
    for absatz in xml.split("</a:p>"):
        teile: list[str] = []
        im_feld = False
        for m in _LAUF.finditer(absatz):
            text, tag, zu, _ = m.groups()
            if text is not None:
                if not im_feld:
                    teile.append(html.unescape(text))
            elif tag == "br":
                teile.append(" ")
            else:
                im_feld = tag == "fld" and not zu
        zeile = "".join(teile)
        if zeile.strip():
            zeilen.append(zeile)
    return zeilen


def _block(xml: str, tag: str) -> str:
    """Erstes <a:tag …>…</a:tag> per find (linear), sonst ""."""
    anfang = xml.find(f"<a:{tag}")
    ende = xml.find(f"</a:{tag}>", anfang) if anfang >= 0 else -1
    return xml[anfang:ende] if ende >= 0 else ""


def _thema_zeilen(xml: str) -> list[str]:
    zeilen = []
    farben: list[str] = []
    for art, attribute in _FARBE.findall(_block(xml, "clrScheme")):
        wert = _FARBWERT[art].search(attribute)
        if wert and "#" + wert.group(1).lower() not in farben:
            farben.append("#" + wert.group(1).lower())
    if farben:
        zeilen.append("Farben der Folienvorlage: " + ", ".join(farben))
    schriften = []
    for art, wort in (("majorFont", "Überschriften"), ("minorFont", "Text")):
        latin = _LATIN.search(_block(xml, art))
        name = html.unescape(latin.group(1) or latin.group(2) or "").strip() if latin else ""
        if name:
            schriften.append(f"{wort} {name}")
    if schriften:
        zeilen.append("Schriften der Folienvorlage: " + ", ".join(schriften))
    return zeilen


def _notiz_datei(leser: _ZipLeser, folie: str, n: int) -> str | None:
    """Teilname der Notizseite zu einer Folie: laut Beziehungen der Folie (Ziel wie geschrieben, relativ zu
    ppt/slides/ aufgeloest), ohne diese notesSlide<n>.xml; None, wenn die Folie keine Notizseite hat."""
    rels = posixpath.join("ppt/slides/_rels", posixpath.basename(folie) + ".rels")
    if rels not in leser.infos:
        return f"ppt/notesSlides/notesSlide{n}.xml"
    for tag in _BEZIEHUNG.findall(leser.xml(rels)):
        ziel = _ZIEL.search(tag)
        if ziel and _NOTIZ_TYP.search(tag):
            roh = html.unescape(ziel.group(1) if ziel.group(1) is not None else ziel.group(2)).strip()
            name = posixpath.normpath(roh.lstrip("/") if roh.startswith("/") else posixpath.join("ppt/slides", roh))
            return name if _NOTIZ_DATEI.fullmatch(name) else None
    return None


def _pptx_text(roh: bytes) -> str:
    """Thema (Farben, Schriften), dann je Folie Text und Notizen; "" wenn nichts lesbar. Wirft nie.
    Jeder Teil wird hoechstens einmal gelesen (eine Notizseite gehoert zur ersten Folie, die auf sie zeigt),
    und alle gelesenen Teile zusammen bleiben unter _MAX_ENTPACKT; ist das Budget aus, gilt das Gelesene."""
    zeilen: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(roh)) as z:
            liste = z.infolist()
            if sum(i.file_size for i in liste) > _MAX_ENTPACKT:
                return ""
            leser = _ZipLeser(z, {i.filename: i for i in liste})
            try:
                zeilen += _thema_zeilen(leser.xml("ppt/theme/theme1.xml"))
                laenge = sum(len(t) + 1 for t in zeilen)
                folien: dict[int, str] = {}
                for name in sorted(leser.infos):                   # je Nummer die erste nach Name
                    if (m := _FOLIE.fullmatch(name)):
                        folien.setdefault(int(m.group(1)), name)
                for n in sorted(folien)[:_MAX_SEITEN]:
                    if laenge >= LESE_GRENZE:
                        break
                    text = _absaetze(leser.xml(folien[n]))
                    notiz_name = _notiz_datei(leser, folien[n], n)
                    notiz = _absaetze(leser.xml(notiz_name)) if notiz_name else []
                    if notiz:
                        text.append("Notizen: " + "\n".join(notiz))
                    if text:
                        block = [f"Folie {n}:", *text]
                        zeilen += block
                        laenge += sum(len(t) + 1 for t in block)
            except _BudgetAus:
                pass
    except Exception:  # kein Zip, kaputtes Verzeichnis: nicht lesbar
        return ""
    return "\n".join(zeilen)[:LESE_GRENZE]


def _klartext(roh: bytes) -> str:
    roh = roh[: LESE_GRENZE * 4]
    if roh.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return roh.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        return roh.decode("latin-1")


_LESER = {
    ".pdf": _pdf_text,
    ".docx": _docx_text,
    ".txt": _klartext,
    ".md": _klartext,
    ".pptx": _pptx_text,
}


def text_aus(name: str, roh: bytes) -> str:
    """Lesbarer Text einer Unterlage, Whitespace normalisiert; "" wenn keiner. Wirft nie."""
    try:
        leser = _LESER.get(os.path.splitext(str(name))[1].lower())
        if leser is None:
            return ""
        return _normal(leser(roh))[:LESE_GRENZE]
    except Exception:  # Parser-Fehler jeder Art (pypdf, zipfile, XML) = nicht lesbar
        return ""


def unterlagen_text(
    dateien: list[tuple[str, bytes]], max_zeichen: int = MAX_ZEICHEN, titel: dict[str, str] | None = None
) -> tuple[str, list[str]]:
    """("Unterlage: a.pdf\\n…\\n\\nUnterlage: b.docx\\n…", hinweise).

    Ueberlange Summen werden anteilig gekuerzt, jede gekuerzte Unterlage endet auf
    "[gekürzt]". Dateien ohne Text erscheinen nur als Hinweis. titel (Name -> Titel, Unterlagen
    der Marke) ersetzt den Namen in Kopf und Hinweis; gelesen wird ueber den Namen.
    """
    gelesen: list[tuple[str, str]] = []
    hinweise: list[str] = []
    for name, roh in dateien:
        t = text_aus(name, roh)
        if t:
            gelesen.append(((titel or {}).get(name, name), t))
        else:
            hinweise.append(f"{(titel or {}).get(name, name)} hat keinen lesbaren Text")
    koepfe = [f"Unterlage: {name}\n" for name, _ in gelesen]
    frei = max_zeichen - sum(len(k) for k in koepfe) - 2 * max(0, len(gelesen) - 1)
    gesamt = sum(len(t) for _, t in gelesen)
    anteile = [len(t) for _, t in gelesen]
    if gesamt > frei:
        # Vermerk fuer jede Unterlage einplanen, Mindestanteil vorweg, Rest anteilig.
        budget = max(0, frei - len(_VERMERK) * len(gelesen))
        mind = min(_MIN_ANTEIL, budget // len(gelesen))
        basis = [min(n, mind) for n in anteile]
        rest = budget - sum(basis)
        offen = sum(n - b for n, b in zip(anteile, basis))
        anteile = [b + rest * (n - b) // offen if offen else b for n, b in zip(anteile, basis)]
    abschnitte: list[str] = []
    for (name, t), kopf, anteil in zip(gelesen, koepfe, anteile):
        if anteil < len(t):
            t = t[:anteil].rstrip() + _VERMERK
        abschnitte.append(kopf + t)
    return "\n\n".join(abschnitte), hinweise