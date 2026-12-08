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

ROWBOAT (zweite Quelle) ist ebenfalls gesperrt, solange nichts freigegeben ist: Dokumente kommen nur aus Rowboat-
Wissensquellen, deren NAME in der Umgebungsvariable WERKBANK_ROWBOAT_QUELLEN steht (kommagetrennt, genauer Name
ohne Rand-Leerraum, ohne Gross-/Kleinschreibung; Standard leer = nichts aus Rowboat). Die Variable wird bei jedem
Aufruf gelesen. Innerhalb einer freigegebenen Quelle sperrt `_GESPERRT` weiter (Quellen- und Dokumentnamen).
Nicht freigegebene Quellen stehen nur als Anzahl in `hinweise`, ohne Namen.

KONZEPTDATEI (vierte Quelle, `konzept_datei`): Gibt Rowboat einem Video-Auftrag eine Konzeptdatei mit
(eingabe.konzept.pfad, relativ zur Rowboat-Ablage = zwei Ebenen ueber dem Firmen-Wurzelordner), kommt sie als
Dokument "konzept-datei" vorn in den Kontext. Gelesen wird nur eine .html/.md-Datei bis 200 KB, die real (nach
Aufloesen von Verknuepfungen) unter <ablage>/knowledge/Konzepte/ liegt; absolute Pfade und `..` gelten nie.

Material fuer Videos kommt damit aus genau vier Stellen: Marke.md/Markenhandbuch.md/Newsletter/ der Firma,
`Video-Material/` im Firmenordner, die in WERKBANK_ROWBOAT_QUELLEN freigegebenen Rowboat-Quellen und die
Konzeptdatei des Auftrags unter knowledge/Konzepte/.
Kundennamen darf ein Video nur nennen, wenn sie im Auftrag stehen.

`holen` wirft nie. Rowboat ist fail-soft: ist es nicht erreichbar, steht das in `hinweise`.

ANGENOMMENE FELDNAMEN der Rowboat-Antworten (aus werkzeuge._rowboat, test_wissensbasis.py und
workers/bubble_rowboat_export.py; die Antwortform von `dokumente(id, True)` ist nicht live geprueft): Quellen =
Liste von {id, name}; Dokumente = Liste von {id, name, typ, content}. Tolerant gelesen werden zusaetzlich
sourceId/_id, title, inhalt/text/body und ein Umschlag {quellen|sources|items|dokumente|documents: [...]}.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from html.parser import HTMLParser

from spaces.marketing.claw import markenwissen, werkzeuge, wissen

BUDGET_VORGABE = 60_000
RESERVIERT = "konzept"           # Quellenname des Konzepts im Auftrag; kein Dokument darf so heissen
KONZEPT_DATEI = "konzept-datei"  # Dokumentname der Konzeptdatei aus Rowboat (eingabe.konzept.pfad)
KONZEPTE_REL = os.path.join("knowledge", "Konzepte")   # einziger Ordner der Ablage, aus dem sie gelesen wird
KONZEPT_ENDUNGEN = (".html", ".md")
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
    herkunft: str      # "marke" | "rowboat" | "rowboat-konzept"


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
        if text is None or markenwissen.ist_leer(text):
            continue
        grenze = markenwissen.MARKE_MAX if rel.casefold() == "marke.md" else DOKUMENT_MAX
        dokumente.append(Dokument(rel, _kappen(text, grenze), "marke"))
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
    """Sichtbarer Text eines HTML-Dokuments: ohne Tags, ohne script/style; Blockgrenzen werden Leerraum."""

    _UNSICHTBAR = frozenset({"script", "style", "head", "title", "noscript", "template", "svg"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self._tiefe = 0                  # > 0: innerhalb eines unsichtbaren Elements

    def handle_starttag(self, tag, attrs):
        if tag in self._UNSICHTBAR:
            self._tiefe += 1
        self.teile.append(" ")           # ein Tag trennt (Absatz, Zeile, Zelle); das Zusammenfassen raeumt auf

    def handle_endtag(self, tag):
        if tag in self._UNSICHTBAR and self._tiefe:
            self._tiefe -= 1
        self.teile.append(" ")

    def handle_data(self, data):
        if not self._tiefe:
            self.teile.append(data)


def _html_text(html: str) -> str:
    p = _HtmlText()
    p.feed(html)
    p.close()
    return " ".join("".join(p.teile).split())


def _konzepte_ordner() -> str:
    """<ablage>/knowledge/Konzepte/, die Ablage ist die Rowboat-Ablage ueber .../knowledge/companys."""
    ablage = os.path.dirname(os.path.dirname(os.path.normpath(markenwissen.wurzel())))
    return os.path.join(ablage, KONZEPTE_REL)


def konzept_datei(pfad: str | None) -> Dokument | None:
    """Die Konzeptdatei, die Rowboat mit dem Auftrag nennt (eingabe.konzept.pfad, relativ zur Ablage), als Dokument
    "konzept-datei". None, wenn der Pfad fehlt, nicht relativ ist, `..` enthaelt, real (Verknuepfungen aufgeloest)
    nicht unter <ablage>/knowledge/Konzepte/ liegt, keine .html/.md-Datei ist, groesser als 200 KB oder leer ist.
    Der Pfad kommt aus Auftragsdaten: er wird nie ausserhalb dieses Ordners gelesen. Wirft nie."""
    if not isinstance(pfad, str) or not pfad.strip():
        return None
    rel = pfad.strip().replace("\\", "/")
    if (rel.startswith("/") or os.path.isabs(rel) or os.path.splitdrive(rel)[0]
            or any(teil == ".." for teil in rel.split("/"))):
        return None
    if not rel.casefold().endswith(KONZEPT_ENDUNGEN):
        return None
    try:
        konzepte = _konzepte_ordner()
        ablage = os.path.dirname(os.path.dirname(konzepte))
        basis = os.path.normcase(os.path.realpath(konzepte))
        ziel = os.path.realpath(os.path.join(ablage, *rel.split("/")))     # Verknuepfungen aufgeloest
        ziel_n = os.path.normcase(ziel)
        if ziel_n == basis or os.path.commonpath([ziel_n, basis]) != basis:
            return None
        if not ziel.casefold().endswith(KONZEPT_ENDUNGEN) or not os.path.isfile(ziel):
            return None              # auch das reale Ziel einer Verknuepfung im Ordner muss .html/.md sein
        text = markenwissen._lesen(rel, ziel, [])      # utf-8/latin-1, None ueber 200 KB oder unlesbar
    except (OSError, ValueError):
        return None
    if text is None:
        return None
    if ziel.casefold().endswith(".html"):
        text = _html_text(text)
    text = text.strip()
    if not text:
        return None
    return Dokument(KONZEPT_DATEI, _kappen(text, DOKUMENT_MAX), "rowboat-konzept")


# --- Auswahl ----------------------------------------------------------------------------------

def holen(mandant: str, frage: str, budget: int = BUDGET_VORGABE,
          quellen=werkzeuge.wissensquellen, dokumente=werkzeuge.dokumente,
          konzept_pfad: str | None = None) -> Kontext:
    """Kontext zur Frage: die Konzeptdatei des Auftrags (falls `konzept_pfad`) vorn, Marke.md immer, alles andere
    nach Bezug zur Frage bis `budget` Zeichen; die Konzeptdatei zaehlt gegen das Budget. Wirft nie."""
    hinweise: list[str] = []
    vorn: list[Dokument] = []
    if konzept_pfad is not None:
        try:
            datei = konzept_datei(konzept_pfad)
        except Exception:  # noqa: BLE001 - die Konzeptdatei darf nie den Auftrag kippen
            datei = None
        if datei is not None:
            vorn.append(datei)
        elif str(konzept_pfad).strip():
            # ohne Pfadnamen: der Name koennte Personen nennen
            hinweise.append("Konzeptdatei des Auftrags nicht gelesen (nur .html/.md bis 200 KB unter "
                            "knowledge/Konzepte/)")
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
    rest = [d for d in einzig if d not in marke]
    stuecke = [{"quelle": mandant if d.herkunft == "marke" else d.name.split("/", 1)[0],
                "dokument": d.name, "text": d.text, "_d": d} for d in rest]
    platz = budget - sum(len(d.text) for d in vorn + marke)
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
    return Kontext(vorn + marke + gewaehlt, hinweise)
