"""Kontext fuer den Video-Agenten (11.11.2026): Markenwissen der Firma plus Rowboat-Dokumente, nach Bezug zur
Frage ausgewaehlt, als Liste benannter Dokumente. Die Namen sind die Quellenangaben, auf die sich Gliederung und
Belege spaeter beziehen (`video_texte.szene_pruefen` vergleicht Zahlen woertlich gegen genau diese Texte).

DATENSCHUTZ. Keine personenbezogenen Kundendaten im Kontext. Ein Dokument, das der Sammler nicht einordnen kann,
bleibt draussen, statt aufgenommen zu werden.

ERLAUBT-LISTE (Markenwissen, `_ERLAUBT_DATEIEN` und `_ERLAUBT_ORDNER`, nur hier erweitern): Aus dem Firmenordner
(~/.rowboat/knowledge/companys/<Firma>/) kommen nur
  - die Dateien Marke.md und Markenhandbuch.md direkt im Firmenordner,
  - alles unter Newsletter/ (bereits veroeffentlichte Texte),
  - alles unter Video-Material/ (hier legt der Betreiber bewusst Material fuer Videos ab).
Verglichen wird das erste Pfadsegment, ohne Gross-/Kleinschreibung, mit genauem Namen (kein Teilstring). Alles
andere (Termine/, Bereiche/, Wochenbild/, Agent-Notizen/, Kontakte, unbekannte Ordner) wird nicht gelesen.
Innerhalb der erlaubten Menge sperrt die Wortliste `_GESPERRT` weiter (Video-Material/Kontakte.md bleibt draussen).
Eine Datei muss real im Firmenordner liegen; eine Verknuepfung nach aussen wird ignoriert. Ausgelassene Dateien
stehen nur als Anzahl in `hinweise`, ohne Dateinamen (Namen koennen Personennamen sein).
Aus dem Kopfteil von Marke.md fallen die Video-Vorgaben (`video_*`) weg, auch bei einem Bezug: sie steuern die
Schreibvorgabe, und ein Konzept kann sie ueberstimmen. Das Modell darf sie nicht daneben als Material lesen.

ROWBOAT (zweite Quelle) ist ebenfalls gesperrt, solange nichts freigegeben ist: Dokumente kommen nur aus Rowboat-
Wissensquellen, deren NAME in der Umgebungsvariable WERKBANK_ROWBOAT_QUELLEN steht (kommagetrennt, genauer Name
ohne Rand-Leerraum, ohne Gross-/Kleinschreibung; Standard leer = nichts aus Rowboat). Die Variable wird bei jedem
Aufruf gelesen. Innerhalb einer freigegebenen Quelle sperrt `_GESPERRT` weiter (Quellen- und Dokumentnamen).
Nicht freigegebene Quellen stehen nur als Anzahl in `hinweise`, ohne Namen.

KONZEPTDATEI (vierte Quelle, `konzept_datei`): Gibt Rowboat einem Video-Auftrag eine Konzeptdatei mit
(eingabe.konzept.pfad, relativ zur Rowboat-Ablage = zwei Ebenen ueber dem Firmen-Wurzelordner), kommt sie als
Dokument "konzept-datei" vorn in den Kontext. Gelesen wird nur eine .html/.md-Datei bis 200 KB, die real (nach
Aufloesen von Verknuepfungen) unter <ablage>/knowledge/Konzepte/ liegt; absolute Pfade und `..` gelten nie.
Rowboat schreibt das Konzept als JSON-Block <script type="application/json" id="rowboat-konzept"> in den <head>
(der Koerper wird per JavaScript gefuellt); traegt der Block ein Videokonzept, wird er als lesbarer Text gelesen.

BEZUEGE (fuenfte Quelle, `konzept_bezuege`): Die Links "bezuege" dieses Blocks ([[pfad]] oder [[pfad|Alias]],
relativ zu <ablage>/knowledge/, erst wie angegeben, dann mit ".md") kommen als Dokumente "bezug/<pfad>" nach
Marke.md in den Kontext, hoechstens drei, mit denselben Grenzen wie die Konzeptdatei (real unter knowledge/) und
den Datenschutz-Regeln oben (`_GESPERRT`; aus companys/<Firma>/ nur die Erlaubt-Liste). Erlaubt sind nur die Ordner
knowledge/Konzepte/ und knowledge/companys/ (`_BEZUG_ORDNER`); alles andere (People/, Diary/, Voice Memos/,
Agent Notes/, ...) wird still uebersprungen, ohne Hinweis. Aus companys/ nur der Ordner des eigenen Mandanten
(real aufgeloest, wie beim Markenwissen ueber `markenwissen.ordner_finden`); ein fremder Mandant oder kein
Mandantenordner: still uebersprungen. Sie zaehlen gegen das Budget.

Material fuer Videos kommt damit aus genau sechs Stellen (15.12.: dazu die Fakten aus dem Stilprofil der Marke): Marke.md/Markenhandbuch.md/Newsletter/ der Firma,
`Video-Material/` im Firmenordner, die in WERKBANK_ROWBOAT_QUELLEN freigegebenen Rowboat-Quellen, die
Konzeptdatei des Auftrags unter knowledge/Konzepte/, deren Bezuege unter knowledge/ und das Dokument
"Unterlagen der Firma (Auszug)" aus `stil_werkbank.fakten_dokument` (PC-Ablage MARKETING_STIL_ABLAGE).
Kundennamen darf ein Video nur nennen, wenn sie im Auftrag stehen.

`holen` wirft nie. Rowboat ist fail-soft: ist es nicht erreichbar, steht das in `hinweise`.

ANGENOMMENE FELDNAMEN der Rowboat-Antworten (aus werkzeuge._rowboat, test_wissensbasis.py und
workers/bubble_rowboat_export.py; die Antwortform von `dokumente(id, True)` ist nicht live geprueft): Quellen =
Liste von {id, name}; Dokumente = Liste von {id, name, typ, content}. Tolerant gelesen werden zusaetzlich
sourceId/_id, title, inhalt/text/body und ein Umschlag {quellen|sources|items|dokumente|documents: [...]}.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from spaces.marketing.claw import markenwissen, werkzeuge, wissen
from spaces.marketing.claw.video_steuerung import marke_ohne_video

BUDGET_VORGABE = 60_000
RESERVIERT = "konzept"           # Quellenname des Konzepts im Auftrag; kein Dokument darf so heissen
KONZEPT_DATEI = "konzept-datei"  # Dokumentname der Konzeptdatei aus Rowboat (eingabe.konzept.pfad)
KONZEPTE_REL = os.path.join("knowledge", "Konzepte")   # einziger Ordner der Ablage, aus dem sie gelesen wird
KONZEPT_ENDUNGEN = (".html", ".md")
KNOWLEDGE_REL = "knowledge"      # Wurzel der Bezuege einer Konzeptdatei ([[pfad]] ist relativ dazu)
BEZUG = "rowboat-bezug"          # Herkunft der Bezugs-Dokumente
BEZUG_PRAEFIX = "bezug/"         # Dokumentname eines Bezugs: "bezug/<pfad unter knowledge/>"
BEZUEGE_MAX = 3                  # so viele Bezuege kommen hoechstens in den Kontext
_BEZUEGE_ANSEHEN = 20            # so viele Eintraege von "bezuege" werden hoechstens angesehen
_BEZUG_ORDNER = ("konzepte", "companys")   # einzige Ordner unter knowledge/, aus denen Bezuege kommen (casefold)
_KONZEPT_JSON = re.compile(r"""<script\b[^>]*\bid\s*=\s*["']rowboat-konzept["'][^>]*>(.*?)</script\s*>""",
                           re.S | re.I)
LOG = logging.getLogger("video_kontext")
DOKUMENT_MAX = 20_000            # Obergrenze je Dokument (Zeichen)
_VERMERK = " … (gekürzt)"
# Erlaubt-Liste fuer Markenwissen (Firmenordner): Dateien direkt im Ordner / Ordner der obersten Ebene
_ERLAUBT_DATEIEN = ("marke.md", "markenhandbuch.md")
_ERLAUBT_ORDNER = ("newsletter", "video-material")
_ERLAUBT_TEXT = "Marke.md, Markenhandbuch.md, Newsletter/, Video-Material/"
# Ordner-/Dateiteile, die nie in den Kontext kommen (Kontakte, Agent-Notizen, Sicherungen/Verlauf)
_GESPERRT = ("kontakt", "notiz", "verlauf")
_ID = ("id", "_id", "sourceId")
_NAME = ("name", "title", "titel", "filename")
_TEXT = ("content", "inhalt", "text", "body")
_LISTEN = ("quellen", "sources", "items", "dokumente", "documents", "daten")


@dataclass
class Dokument:
    name: str
    text: str
    herkunft: str      # "marke" | "rowboat" | "rowboat-konzept" | "rowboat-bezug" | "stil"
    pfad: str = field(default="", repr=False, compare=False)   # realer Dateipfad, nur zum Erkennen von Doppeln


@dataclass
class Kontext:
    dokumente: list[Dokument] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)


def _gesperrt(pfad: str) -> bool:
    """Enthaelt ein Teil des Pfads (Ordner oder Datei) Kontakte, Notizen oder Verlauf?"""
    return any(w in teil.casefold() for teil in pfad.replace("\\", "/").split("/") for w in _GESPERRT)


def _erlaubt(rel: str) -> bool:
    """Liegt der relative Pfad in der Erlaubt-Liste (erstes Segment, exakter Name, ohne Gross/Klein)?"""
    teile = rel.replace("\\", "/").split("/")
    if len(teile) == 1:
        return teile[0].casefold() in _ERLAUBT_DATEIEN
    return teile[0].casefold() in _ERLAUBT_ORDNER


def _im_ordner(pfad: str, ordner: str) -> bool:
    """Liegt die aufgeloeste Datei wirklich unter dem aufgeloesten Firmenordner?"""
    try:
        basis = os.path.normcase(os.path.realpath(ordner))
        real = os.path.normcase(os.path.realpath(pfad))
        return os.path.commonpath([real, basis]) == basis
    except (OSError, ValueError):
        return False


def _erstes(eintrag: dict, schluessel: tuple[str, ...]) -> str:
    for s in schluessel:
        wert = eintrag.get(s)
        if isinstance(wert, str) and wert.strip():
            return wert.strip()
        if isinstance(wert, int) and not isinstance(wert, bool) and s in _ID:
            return str(wert)
    return ""


def _liste(daten: object) -> list[dict]:
    """Eintraege einer Rowboat-Antwort: Liste oder Umschlag-Objekt mit einer Liste."""
    if isinstance(daten, dict):
        daten = next((daten[k] for k in _LISTEN if isinstance(daten.get(k), list)), [])
    return [e for e in daten if isinstance(e, dict)] if isinstance(daten, list) else []


def _kappen(text: str, grenze: int) -> str:
    return text if len(text) <= grenze else text[:grenze] + _VERMERK


# --- Markenwissen -----------------------------------------------------------------------------

def _marke(mandant: str, hinweise: list[str]) -> list[Dokument]:
    ordner = markenwissen.ordner_finden(markenwissen.wurzel(), mandant, mandant)
    if ordner is None:
        hinweise.append(f"Kein Markenwissen für {mandant} gefunden")
        return []
    intern: list[str] = []      # Hinweise von markenwissen: Verknuepfungen, Dateien zu gross, nicht lesbar
    dokumente: list[Dokument] = []
    ausserhalb = gesperrt = 0
    for rel, pfad in markenwissen._dateien(ordner, intern):
        if not _erlaubt(rel) or not _im_ordner(pfad, ordner):
            ausserhalb += 1
            continue
        if _gesperrt(rel):
            gesperrt += 1
            continue
        text = markenwissen._lesen(rel, pfad, intern)
        ist_marke = rel.casefold() == "marke.md"
        if text is not None and ist_marke:
            text = marke_ohne_video(text)
        if text is None or markenwissen.ist_leer(text):
            continue
        grenze = markenwissen.MARKE_MAX if ist_marke else DOKUMENT_MAX
        dokumente.append(Dokument(rel, _kappen(text, grenze), "marke", pfad=pfad))
    # interne Hinweise nennen Dateinamen: nur die zu erlaubten Dateien bleiben, der Rest zaehlt nur als Anzahl
    for h in intern:
        if _erlaubt(h.split(" übersprungen")[0]):
            hinweise.append(h)
        else:
            ausserhalb += 1
    if ausserhalb:
        hinweise.append(f"{ausserhalb} Datei(en) außerhalb der erlaubten Ordner nicht gelesen "
                        f"(erlaubt: {_ERLAUBT_TEXT})")
    if gesperrt:
        hinweise.append(f"{gesperrt} Datei(en) mit Kontakten, Notizen oder Verlauf nicht gelesen")
    return dokumente


# --- Rowboat ----------------------------------------------------------------------------------

def _freigegeben() -> set[str]:
    """Namen der fuer Videos freigegebenen Rowboat-Quellen (WERKBANK_ROWBOAT_QUELLEN), klein geschrieben."""
    roh = os.environ.get("WERKBANK_ROWBOAT_QUELLEN") or ""
    return {t.strip().casefold() for t in roh.split(",") if t.strip()}


def _rowboat(quellen, dokumente, hinweise: list[str]) -> list[Dokument]:
    frei = _freigegeben()
    if not frei:
        hinweise.append("Aus Rowboat wird nichts gelesen: keine Wissensquelle für Videos freigegeben "
                        "(WERKBANK_ROWBOAT_QUELLEN).")
        return []
    r = quellen()
    if not isinstance(r, dict) or not r.get("ok"):
        hinweise.append("Rowboat nicht erreichbar, es gilt nur das Markenwissen")
        return []
    ergebnis: list[Dokument] = []
    unlesbar = leer = fremd = 0
    for quelle in _liste(r.get("daten")):
        qid, qname = _erstes(quelle, _ID), _erstes(quelle, _NAME)
        if not qid or not qname:
            continue
        if qname.strip().casefold() not in frei:
            fremd += 1
            continue
        if _gesperrt(qname):
            continue
        d = dokumente(qid, True)
        if not isinstance(d, dict) or not d.get("ok"):
            unlesbar += 1
            continue
        for eintrag in _liste(d.get("daten")):
            dname, text = _erstes(eintrag, _NAME), _erstes(eintrag, _TEXT)
            if dname and _gesperrt(dname):
                continue
            if not dname or not text or markenwissen.ist_leer(text):
                leer += 1      # ohne Namen oder Inhalt nicht einzuordnen: bleibt draussen
                continue
            ergebnis.append(Dokument(f"{qname}/{dname}", _kappen(text, DOKUMENT_MAX), "rowboat"))
    if fremd:
        hinweise.append(f"{fremd} Wissensquelle(n) nicht freigegeben und nicht gelesen")
    if unlesbar:
        hinweise.append(f"{unlesbar} Rowboat-Quelle(n) nicht lesbar")
    if leer:
        hinweise.append(f"{leer} Dokumente ohne Text übersprungen")
    return ergebnis


# --- Konzeptdatei aus Rowboat -----------------------------------------------------------------

class _HtmlText(HTMLParser):
    """Sichtbarer Text eines HTML-Dokuments: ohne Tags, ohne script/style/title; Blockgrenzen werden Leerraum.
    <head> ist nur unsichtbar, solange er offen ist: wie im Browser endet er bei </head>, <body>, dem ersten
    Inhalts-Element oder sichtbarem Text. Eine Datei ohne </head> bleibt so nicht leer."""

    _UNSICHTBAR = frozenset({"script", "style", "title", "noscript", "template", "svg"})
    _IM_KOPF = frozenset({"html", "head", "title", "meta", "link", "base", "style", "script", "noscript", "template"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self._tiefe = 0                  # > 0: innerhalb eines unsichtbaren Elements
        self._kopf = False               # True: innerhalb eines offenen <head>

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self._kopf = True
        elif self._kopf and not self._tiefe and tag not in self._IM_KOPF:
            self._kopf = False           # <body> oder ein Inhalts-Element: der Kopf ist zu Ende
        if tag in self._UNSICHTBAR:
            self._tiefe += 1
        self.teile.append(" ")           # ein Tag trennt (Absatz, Zeile, Zelle); das Zusammenfassen raeumt auf

    def handle_endtag(self, tag):
        if tag == "head":
            self._kopf = False
        if tag in self._UNSICHTBAR and self._tiefe:
            self._tiefe -= 1
        self.teile.append(" ")

    def handle_data(self, data):
        if self._tiefe:
            return
        if self._kopf:
            if not data.strip():
                return
            self._kopf = False           # sichtbarer Text beendet den Kopf (wie im Browser)
        self.teile.append(data)


def _html_text(html: str) -> str:
    p = _HtmlText()
    p.feed(html)
    p.close()
    return " ".join("".join(p.teile).split())


def _konzept_daten(html: str) -> dict | None:
    """Der JSON-Block <script type="application/json" id="rowboat-konzept"> einer Rowboat-Konzeptdatei, falls er da
    ist und ein Objekt enthaelt; sonst None."""
    m = _KONZEPT_JSON.search(html)
    if m is None:
        return None
    try:
        daten = json.loads(m.group(1))
    except (ValueError, RecursionError):
        return None
    return daten if isinstance(daten, dict) else None


def _wert(x: object) -> str:
    return " ".join(x.split()) if isinstance(x, str) else ""


def _konzept_text(daten: dict | None) -> str:
    """Lesbarer Text aus dem Videokonzept des JSON-Blocks: Thema, Zielgruppe, Hook, Kernaussage, je Stufe ihre
    Szenen (kurz: notiz) und der Abschluss. Leer, wenn der Block kein Videokonzept traegt. Es kommen keine Zahlen
    dazu, die nicht im Konzept stehen (szene_pruefen vergleicht Zahlen woertlich gegen diesen Text)."""
    video = daten.get("video") if isinstance(daten, dict) else None
    if not isinstance(video, dict):
        return ""
    zeilen = [f"{titel}: {w}" for titel, schluessel in (("Thema", "thema"), ("Zielgruppe", "zielgruppe"),
                                                         ("Hook", "hook"), ("Kernaussage", "kernaussage"))
              if (w := _wert(video.get(schluessel)))]
    stufen = video.get("stufen")
    for stufe in stufen if isinstance(stufen, list) else []:
        if not isinstance(stufe, dict):
            continue
        szenen = stufe.get("szenen")
        unter = []
        for szene in szenen if isinstance(szenen, list) else []:
            if not isinstance(szene, dict):
                continue
            kurz, notiz = _wert(szene.get("kurz")), _wert(szene.get("notiz"))
            if kurz and notiz:
                unter.append(f"- {kurz}{' ' if kurz[-1] in '.!?:;' else ': '}{notiz}")
            elif kurz or notiz:
                unter.append(f"- {kurz or notiz}")
        name = _wert(stufe.get("name"))
        if name or unter:
            zeilen.append(f"Stufe: {name}" if name else "Stufe:")
            zeilen += unter
    if abschluss := _wert(video.get("abschluss")):
        zeilen.append(f"Abschluss: {abschluss}")
    return "\n".join(zeilen)


def _datei_text(roh: str, ist_html: bool) -> tuple[str, dict | None]:
    """(Text, JSON-Block) einer gelesenen Datei: HTML mit Videokonzept-Block ergibt dessen lesbaren Text, sonst den
    sichtbaren HTML-Text; Markdown bleibt, wie es ist."""
    if not ist_html:
        return roh.strip(), None
    daten = _konzept_daten(roh)
    return (_konzept_text(daten) or _html_text(roh)).strip(), daten


def _ablage() -> str:
    """Die Rowboat-Ablage: zwei Ebenen ueber dem Firmen-Wurzelordner (.../knowledge/companys)."""
    return os.path.dirname(os.path.dirname(os.path.normpath(markenwissen.wurzel())))


def _konzepte_ordner() -> str:
    """<ablage>/knowledge/Konzepte/, die Ablage ist die Rowboat-Ablage ueber .../knowledge/companys."""
    return os.path.join(_ablage(), KONZEPTE_REL)


def _aufloesen(start: str, basis: str, rel: str) -> str | None:
    """Realer Pfad (Verknuepfungen aufgeloest) von `start`/`rel`, wenn das eine .html/.md-Datei echt unter `basis`
    ist. None fuer absolute Pfade, Laufwerke, `..`, falsche Endungen, Ordner und alles ausserhalb. Wirft nie."""
    if (not rel or rel.startswith("/") or os.path.isabs(rel) or os.path.splitdrive(rel)[0]
            or any(teil == ".." for teil in rel.split("/")) or not rel.casefold().endswith(KONZEPT_ENDUNGEN)):
        return None
    try:
        basis_n = os.path.normcase(os.path.realpath(basis))
        ziel = os.path.realpath(os.path.join(start, *rel.split("/")))
        ziel_n = os.path.normcase(ziel)
        if ziel_n == basis_n or os.path.commonpath([ziel_n, basis_n]) != basis_n:
            return None
        if not ziel.casefold().endswith(KONZEPT_ENDUNGEN) or not os.path.isfile(ziel):
            return None              # auch das reale Ziel einer Verknuepfung muss .html/.md sein
    except (OSError, ValueError):
        return None
    return ziel


def _konzept_lesen(pfad: object) -> tuple[Dokument | None, dict | None, str | None]:
    """(Dokument "konzept-datei", JSON-Block, realer Pfad) der Konzeptdatei; was fehlt, ist None. Wirft nie."""
    if not isinstance(pfad, str) or not pfad.strip():
        return None, None, None
    rel = pfad.strip().replace("\\", "/")
    try:
        ziel = _aufloesen(_ablage(), _konzepte_ordner(), rel)
        roh = markenwissen._lesen(rel, ziel, []) if ziel else None   # utf-8/latin-1, None ueber 200 KB
    except (OSError, ValueError):
        return None, None, None
    if ziel is None or roh is None:
        return None, None, None
    text, daten = _datei_text(roh, ziel.casefold().endswith(".html"))
    datei = Dokument(KONZEPT_DATEI, _kappen(text, DOKUMENT_MAX), "rowboat-konzept", pfad=ziel) if text else None
    return datei, daten, ziel


def konzept_datei(pfad: str | None) -> Dokument | None:
    """Die Konzeptdatei, die Rowboat mit dem Auftrag nennt (eingabe.konzept.pfad, relativ zur Ablage), als Dokument
    "konzept-datei". Traegt sie den JSON-Block "rowboat-konzept" mit einem Videokonzept (so schreibt Rowboat sie: der
    Koerper ist leer und wird per JavaScript gefuellt), ist der Text dessen lesbare Fassung; sonst der sichtbare
    HTML-Text. None, wenn der Pfad fehlt, nicht relativ ist, `..` enthaelt, real (Verknuepfungen aufgeloest) nicht
    unter <ablage>/knowledge/Konzepte/ liegt, keine .html/.md-Datei ist, groesser als 200 KB oder leer ist.
    Der Pfad kommt aus Auftragsdaten: er wird nie ausserhalb dieses Ordners gelesen. Wirft nie."""
    return _konzept_lesen(pfad)[0]


def _bezug_pfad(eintrag: object) -> str:
    """"[[pfad]]" oder "[[pfad|Alias]]" -> "pfad" (Schraegstriche vereinheitlicht); "" fuer alles andere."""
    if not isinstance(eintrag, str):
        return ""
    t = eintrag.strip()
    if t.startswith("[[") and t.endswith("]]"):
        t = t[2:-2]
    return t.split("|", 1)[0].strip().replace("\\", "/")


def _bezug_ordner(rel: str) -> bool:
    """Liegt der Bezug in einem der erlaubten Ordner unter knowledge/ (Konzepte/, companys/)?"""
    return rel.replace("\\", "/").split("/")[0].casefold() in _BEZUG_ORDNER


def _bezug_erlaubt(rel: str) -> bool:
    """Die Datenschutz-Regeln des Moduls gelten auch fuer Bezuege: nur aus Konzepte/ und companys/, nichts mit
    Kontakten, Notizen oder Verlauf im Pfad, und aus einem Firmenordner (companys/<Firma>/...) nur die Erlaubt-Liste
    des Markenwissens."""
    if not _bezug_ordner(rel) or _gesperrt(rel):
        return False
    teile = rel.split("/")
    if teile[0].casefold() == "companys":
        return len(teile) >= 3 and _erlaubt("/".join(teile[2:]))
    return True


def _mandant_ordner(mandant: str | None) -> str | None:
    """Firmenordner des Mandanten, gefunden wie beim Markenwissen (`_marke`); None ohne Mandant oder Ordner."""
    if not isinstance(mandant, str) or not mandant.strip():
        return None
    try:
        return markenwissen.ordner_finden(markenwissen.wurzel(), mandant, mandant)
    except (OSError, ValueError):
        return None


def _bezuege(daten: dict | None, selbst: str | None, mandant: str | None = None) -> tuple[list[Dokument], int]:
    """Die Bezuege des JSON-Blocks ("bezuege": ["[[pfad]]", ...], pfad relativ zu <ablage>/knowledge/, erst wie
    angegeben, dann mit ".md") als Dokumente "bezug/<pfad>" (Herkunft "rowboat-bezug"), hoechstens BEZUEGE_MAX,
    ohne die Konzeptdatei selbst und ohne Doppel. Es gelten dieselben Grenzen wie fuer die Konzeptdatei (nur
    .html/.md bis 200 KB, real unter knowledge/, keine Verknuepfung nach aussen) und die Datenschutz-Regeln
    (`_bezug_erlaubt`). Aus companys/ nur, was real im Ordner von `mandant` liegt (`_mandant_ordner`); ohne
    Mandantenordner gar nichts aus companys/. Liefert (Dokumente, Anzahl nicht lesbarer Bezuege). Wirft nie."""
    roh = daten.get("bezuege") if isinstance(daten, dict) else None
    if not isinstance(roh, list):
        return [], 0
    try:
        knowledge = os.path.join(_ablage(), KNOWLEDGE_REL)
        basis = os.path.realpath(knowledge)
    except (OSError, ValueError):
        return [], 0
    firma = _mandant_ordner(mandant)
    gesehen = {os.path.normcase(selbst)} if selbst else set()
    ergebnis: list[Dokument] = []
    fehlt = 0
    for eintrag in roh[:_BEZUEGE_ANSEHEN]:
        if len(ergebnis) >= BEZUEGE_MAX:
            break
        try:
            rel = _bezug_pfad(eintrag)
            if not _bezug_ordner(rel):
                continue                 # People/, Diary/, ...: still uebersprungen, kein Hinweis
            ziel = None
            for kandidat in (rel, rel + ".md"):
                if _bezug_erlaubt(kandidat) and (ziel := _aufloesen(knowledge, knowledge, kandidat)):
                    rel = kandidat
                    break
            if ziel is None:
                fehlt += 1
                continue
            if os.path.normcase(ziel) in gesehen:
                continue                 # die Konzeptdatei selbst oder ein Doppel
            echt = os.path.relpath(ziel, basis).replace("\\", "/")
            if not _bezug_ordner(echt):
                continue                 # eine Verknuepfung in einen nicht erlaubten Ordner: still
            if echt.split("/")[0].casefold() == "companys" and not (firma and _im_ordner(ziel, firma)):
                continue                 # anderer Mandant oder kein Mandantenordner: still
            if not _bezug_erlaubt(echt):
                fehlt += 1               # eine Verknuepfung in einen gesperrten Ordner
                continue
            text = markenwissen._lesen(rel, ziel, [])
            if text is not None and os.path.basename(ziel).casefold() == "marke.md":
                text = marke_ohne_video(text)
            text = _datei_text(text, ziel.casefold().endswith(".html"))[0] if text is not None else ""
            if not text:
                fehlt += 1
                continue
            gesehen.add(os.path.normcase(ziel))
            ergebnis.append(Dokument(BEZUG_PRAEFIX + rel, _kappen(text, DOKUMENT_MAX), BEZUG, pfad=ziel))
        except Exception:  # noqa: BLE001 - ein kaputter Bezug darf nie den Auftrag kippen
            fehlt += 1
    return ergebnis, fehlt


def konzept_bezuege(pfad: str | None, mandant: str | None = None) -> list[Dokument]:
    """Die Bezuege der Konzeptdatei `pfad` fuer `mandant` (siehe `_bezuege`); [] ohne lesbare Datei oder ohne
    JSON-Block. Ohne Mandant kommt nichts aus companys/."""
    _, daten, selbst = _konzept_lesen(pfad)
    return _bezuege(daten, selbst, mandant)[0]


# --- Auswahl ----------------------------------------------------------------------------------

def _datei_schluessel(d: Dokument) -> str:
    """Vergleichbarer realer Pfad eines Dokuments aus einer Datei ("" ohne Datei oder bei einem Fehler)."""
    if not d.pfad:
        return ""
    try:
        return os.path.normcase(os.path.realpath(d.pfad))
    except (OSError, ValueError):
        return ""


def _stil_fakten(mandant: str, einzig: list[Dokument]) -> list[Dokument]:
    """Das Fakten-Dokument aus dem Stilprofil (stil_werkbank) oder []; ein gleichnamiges anderes Dokument geht vor,
    gekappt wie andere Dokumente. Wirft nie."""
    try:
        from spaces.marketing.claw import stil_werkbank
        d = stil_werkbank.fakten_dokument(mandant)
    except Exception:  # noqa: BLE001 - ohne Stilprofil geht es weiter
        return []
    if d is None or any(e.name == d.name for e in einzig):
        return []
    return [Dokument(d.name, _kappen(d.text, DOKUMENT_MAX), d.herkunft)]

def holen(mandant: str, frage: str, budget: int = BUDGET_VORGABE,
          quellen=werkzeuge.wissensquellen, dokumente=werkzeuge.dokumente,
          konzept_pfad: str | None = None, stil_mandant: str | None = None) -> Kontext:
    """Kontext zur Frage: die Konzeptdatei des Auftrags (falls `konzept_pfad`) vorn, Marke.md immer, dann die
    Bezuege der Konzeptdatei, solange sie ins Budget passen, alles andere nach Bezug zur Frage bis `budget` Zeichen;
    Konzeptdatei und Bezuege zaehlen gegen das Budget. Wirft nie."""
    hinweise: list[str] = []
    vorn: list[Dokument] = []
    bezuege: list[Dokument] = []
    if konzept_pfad is not None:
        try:
            datei, daten, selbst = _konzept_lesen(konzept_pfad)
            bezuege, fehlt = _bezuege(daten, selbst, mandant)
        except Exception:  # noqa: BLE001 - die Konzeptdatei darf nie den Auftrag kippen
            datei, bezuege, fehlt = None, [], 0
        if datei is not None:
            vorn.append(datei)
        elif str(konzept_pfad).strip():
            # ohne Pfadnamen: der Name koennte Personen nennen
            hinweise.append("Konzeptdatei des Auftrags nicht gelesen (nur .html/.md bis 200 KB unter "
                            "knowledge/Konzepte/)")
        if fehlt:
            hinweise.append(f"{fehlt} Bezug/Bezüge des Konzepts nicht gelesen")
    alle: list[Dokument] = []
    try:
        alle += _marke(mandant, hinweise)
    except Exception:  # noqa: BLE001 - ohne Markenwissen geht es weiter
        hinweise.append("Markenwissen nicht lesbar")
    try:
        alle += _rowboat(quellen, dokumente, hinweise)
    except Exception:  # noqa: BLE001 - Rowboat darf nie den Auftrag kippen
        hinweise.append("Rowboat nicht erreichbar, es gilt nur das Markenwissen")

    reserviert = [d for d in alle if d.name.strip().casefold() == RESERVIERT]
    if reserviert:                 # "konzept" ist die Quelle des Konzepts im Auftrag, kein Dokument darf so heissen
        LOG.warning("%d Dokument(e) mit dem reservierten Namen \"%s\" abgelehnt", len(reserviert), RESERVIERT)
        hinweise.append(f"{len(reserviert)} Dokument(e) mit dem reservierten Namen \"{RESERVIERT}\" nicht gelesen")
        alle = [d for d in alle if d not in reserviert]
    gesehen: set[str] = set()
    einzig = []
    for d in alle:               # Rowboat legt gleichnamige Dokumente doppelt an: der Name zaehlt einmal
        if d.name not in gesehen and not (vorn and d.name == KONZEPT_DATEI):
            gesehen.add(d.name)
            einzig.append(d)

    marke = [d for d in einzig if d.herkunft == "marke" and d.name.casefold() == "marke.md"]
    # Fakten aus den Unterlagen der Firma: fest hinter Marke.md. stil_mandant = Mandant, dessen Fakten gelten duerfen;
    # der Arbeiter gibt hier nur mit "+fakten" in der Liste der Erklaer-Marke einen anderen als `mandant` (Brief 3)
    marke += _stil_fakten(stil_mandant or mandant, einzig)
    platz = budget - sum(len(d.text) for d in vorn + marke)
    # Bezuege: Marke.md ist immer da und kommt nicht doppelt; die anderen der Reihe nach, solange sie passen
    marke_pfade = {_datei_schluessel(d) for d in marke} - {""}
    bezuege = [b for b in bezuege if _datei_schluessel(b) not in marke_pfade]
    genommen_b: list[Dokument] = []
    for b in bezuege:
        if len(b.text) <= platz:
            genommen_b.append(b)
            platz -= len(b.text)
    if len(genommen_b) < len(bezuege):
        hinweise.append(f"{len(bezuege) - len(genommen_b)} Bezug/Bezüge des Konzepts passen nicht ins Budget "
                        "und fehlen")
    schon_da = {_datei_schluessel(b) for b in genommen_b} - {""}
    namen_b = {b.name for b in genommen_b}
    rest = [d for d in einzig if d not in marke and _datei_schluessel(d) not in schon_da and d.name not in namen_b]
    stuecke = [{"quelle": mandant if d.herkunft == "marke" else d.name.split("/", 1)[0],
                "dokument": d.name, "text": d.text, "_d": d} for d in rest]
    try:
        gewaehlt = [s["_d"] for s in wissen.auswaehlen(frage, stuecke, budget=max(platz, 0))] if stuecke else []
    except Exception:  # noqa: BLE001
        gewaehlt = []
        hinweise.append("Auswahl des Materials fehlgeschlagen")
    genommen, verbraucht = [], 0           # das Budget gilt hart; auswaehlen laesst das beste Stueck immer durch
    for d in gewaehlt:
        if verbraucht + len(d.text) <= platz:
            genommen.append(d)
            verbraucht += len(d.text)
    if len(genommen) < len(gewaehlt):
        hinweise.append(f"{len(gewaehlt) - len(genommen)} Dokument(e) passen nicht ins Budget und fehlen")
    gewaehlt = genommen
    if stuecke and not gewaehlt and not any("Budget" in h for h in hinweise):
        hinweise.append("Kein Material mit Bezug zum Thema gefunden")
    return Kontext(vorn + marke + genommen_b + gewaehlt, hinweise)
