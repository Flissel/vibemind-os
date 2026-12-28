"""Die Aussagenliste der Regie ohne Modell gegen die Fachquellen pruefen.

Das Modell schreibt je Aussage Quelle, Fundstelle und Wortlaut dazu; ``pruefen`` sieht nach, ob beides zeichengenau in
der genannten Quelle steht. Das beweist nicht, dass die Aussage aus der Stelle folgt, aber dass es die Stelle gibt und
ein Mensch sie in Sekunden findet.

- **Angeglichen** wird nur der Satzspiegel (``normal``), auf beiden Seiten gleich: Leerraum, Silbentrennung,
  unsichtbare Zeichen und die Zaunmarken, die das Modell nur maskiert sieht. Gross und Klein, Striche, Anfuehrungs-
  und Satzzeichen bleiben. Nur in ``aussage`` bekommen Tausender mit Leerzeichen einen Punkt ("10.000"): Aus ihr lesen
  Konzept und Szenen ihre Zahlen, und dort waere "10 000" eine 10 und eine 000.
- **Angeschnitten** gilt nicht: Ein Treffer beginnt und endet nie mitten in einem Wort oder einer Zahlenangabe. Dazu
  gehoeren Vorzeichen, Vergleichszeichen, Prozent- und Waehrungszeichen und beide Seiten einer Spanne. Im Zweifel wird
  abgelehnt; das kostet das Modell einen Versuch, ein falscher Beleg kostet mehr.
- **Die Abgabe ist fremde Eingabe:** Nichts darin loest eine Ausnahme aus, jeder Mangel ist ein Satz mit seinem Platz.
  Die Saetze gehen an das Modell zurueck und in den Halt; Fremdes steht darin gekuerzt und auf einer Zeile.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import pairwise

# Die Namen mit _ sind privat in video_texte: Zahlen werden hier gelesen wie in der Pruefung der Szenen.
from spaces.marketing.claw.video_texte import _rein, _zahl_text, _zahlen
from spaces.marketing.claw.werkbank_grenzen import BELEG_AUSSAGE_MAX
from spaces.video.regie.skills.freigabe import anzeige

ARTEN = ("direkt", "uebertrag", "luecke")
LUECKE = "luecke"
WORTLAUT_MIN, WORTLAUT_MAX, FUNDSTELLE_MAX = 15, 200, 120       # Zeichen nach dem Angleichen
AUSSAGEN_MAX, LERNZIELE_MAX, LERNZIEL_MAX = 60, 6, 200
ZITAT_MAX = 60                                                  # Zeichen fremder Text in einem Fehlersatz
_ZAHLEN_ZEIGEN = 5

AUSSAGEN_FORM = """{"lernziele": ["was die Zielgruppe danach weiß oder kann, 1 bis %d Sätze"],
 "aussagen": [{"aussage": "ein Satz, höchstens %d Zeichen", "quelle": "Name genau wie in der Zeile mit ###",
  "fundstelle": "Kapitel, Abschnitt oder Seite, wie es in der Quelle steht",
  "wortlaut": "die Stelle wörtlich und zusammenhängend, %d bis %d Zeichen",
  "art": "%s"}]}""" % (LERNZIELE_MAX, BELEG_AUSSAGE_MAX, WORTLAUT_MIN, WORTLAUT_MAX, "|".join(ARTEN))


# --- Wortlaut ------------------------------------------------------------------------------------------------------

_NULLBREITE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
_WEICH = re.compile("\u00ad(?:[ \\t]*\\r?\\n[ \\t]*)?")
_TRENNUNG = re.compile(r"(?<=[^\W\d_])-[ \t]*\r?\n[ \t]*(?=[a-zäöüß])(?!(?:und|oder|bzw|sowie|bis)\b)")

# Ein Wort samt Bindestrichen und Nummern wie "A.1", "1.a" und "15/Tag"; \u0300 bis \u036f sind Akzente ohne eigenes
# Zeichen. "Nicht-öffentlich" bleibt ganz, sonst belegte "öffentlich" das Gegenteil. Vor Satzzeichen und Ziffer
# steht nur ein einzelner Buchstabe: "Minuten.3" ist ein Satzende mit Fussnote, "mg/24" dagegen ein Wort.
_BUCHSTABE = "(?:[^\\W_]|[\u0300-\u036f])"
_WORT = re.compile(
    rf"{_BUCHSTABE}+(?:(?:[-\u2010\u2011]|(?<=\d)[.,:/'’]|(?:/|(?<![^\W_]{{2}})[.,:'’])(?=\d)){_BUCHSTABE}+)*")
# Eine Zahlenangabe: Vorzeichen oder Vergleich, Zahl, Zeichen dahinter, und das Ganze noch einmal als Spanne oder
# Produkt; vor "bis" darf eine Einheit stehen ("5 cm bis 10 cm"). Ein "- " mit Leerzeichen ist kein Vorzeichen, denn so
# beginnt auch ein Listenpunkt.
_VOR = "(?:[-+\u2010\u2011–—]|[\u2212±≈~≤≥€$£] ?|[<>]=? ?)?"
_TAUSEND = r"\d{1,3}(?: \d{3})+(?!\d)"
_NACH = "(?: ?[%‰°€$£])?"
_ZAHL = rf"(?:{_TAUSEND}|\d+)(?:[.,:/'’]\d+)*{_NACH}(?: ?[^\W\d_]{{1,15}}(?= bis \d))?"
_STRICH = "[-\u2010\u2011\u2212–—/x×]"
_BIS = f" ?(?:{_STRICH}|bis) ?"
_ANGABE = re.compile(f"{_VOR}{_ZAHL}(?:{_BIS}{_VOR}{_ZAHL})*")

_UEBERSCHRIFT = re.compile(r"\s*#{1,6}(?:\s|$)")
# Vor so einer Zeile endet ein Block, ausser ihre Nummer setzt die Zahlenangabe der Zeile davor fort: "5 bis" oder "≤"
# vor "10. Mai", "10" vor "000. Danach". Ein "<" oder ">" direkt hinter Text ist ein Tag, kein Vergleich.
_LISTENPUNKT = re.compile(r"\s*(?:[-*+–•]|(\d+)[.)])\s")
_ANGABE_OFFEN = re.compile(rf"(?:\bbis|\d{_NACH} ?{_STRICH}|[\u2212±≈~≤≥]|(?<![^\s(])[<>]=?)$")

# Fuer die Zahlenpruefung: _zahlen liest "10 000" sonst als 10 und 000. Zwischen den Gruppen steht genau ein Leerzeichen
# (auch ein geschuetztes oder schmales) oder ein Umbruch; Tabulator und mehrere Leerzeichen trennen Spalten.
_TAUSENDER = re.compile("(?<![\\w.,])\\d{1,3}(?:(?:[ \u00a0\u2009\u202f]|\\r?\\n)\\d{3})+(?!\\d)")


def _hat_inhalt(text: str) -> bool:
    return any(zeichen.isalnum() for zeichen in text)


def _ohne_trennung(text: str) -> str:
    """Alles aus ``normal`` ausser dem Leerraum: Die Umbrueche stehen noch da."""
    text = _WEICH.sub("", _NULLBREITE.sub("", text))
    text = unicodedata.normalize("NFC", text).replace("<<<", "‹‹‹").replace(">>>", "›››")
    return _TRENNUNG.sub("", text)


def _eine_zeile(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normal(text: str) -> str:
    """``text`` ohne Satzspiegel, auf einer Zeile und ohne Zaunmarken; zweimal angewandt aendert sich nichts mehr."""
    return _eine_zeile(_ohne_trennung(text))


def _block_endet(zeile: str, naechste: str) -> bool:
    """Endet zwischen den Zeilen ein Block? Bei einer Leerzeile, nach einer Ueberschrift, vor einem Listenpunkt und
    zwischen zwei Tabellenzeilen. Ein anderer Umbruch gehoert zum Satzspiegel."""
    if not zeile.strip() or not naechste.strip() or _UEBERSCHRIFT.match(zeile):
        return True
    if "|" in zeile and "|" in naechste:
        return True
    punkt = _LISTENPUNKT.match(naechste)
    if punkt is None or punkt[1] is None:
        return punkt is not None
    davor = _eine_zeile(zeile)
    return not (_ANGABE_OFFEN.search(davor) or (len(punkt[1]) == 3 and davor[-1:].isdigit()))


def _bloecke(text: str) -> list[str]:
    """Die Bloecke mit ihrem Leerraum und ohne leere; je auf einer Zeile (``_eine_zeile``) und mit Leerzeichen
    verbunden ergeben sie ``normal(text)``."""
    zeilen = _ohne_trennung(text).split("\n")
    bloecke = [[zeilen[0]]]
    for zeile, naechste in pairwise(zeilen):
        if _block_endet(zeile, naechste):
            bloecke.append([])
        bloecke[-1].append(naechste)
    return [block for block in ("\n".join(teile) for teile in bloecke) if block.strip()]


def _mit_tausenderpunkt(text: str, *, null_bleibt: bool) -> str:
    """"10 000" als "10.000". ``text`` hat noch seinen Leerraum, wie in ``_zahlen_in``. Mit ``null_bleibt`` bleiben
    Gruppen stehen, deren erste mit 0 beginnt ("030 123 456"): Das sind keine Tausender."""
    return _TAUSENDER.sub(
        lambda zahl: zahl[0] if null_bleibt and zahl[0][0] == "0" else re.sub(r"\s+", ".", zahl[0]), text)


def _zahlen_in(text: str) -> list[tuple[str, str]]:
    """Alle Zahlen, auch Gliederungsnummern; "10 000", "10.000" und "10000" sind dieselbe. ``text`` hat noch seinen
    Leerraum, denn daran haengt, ob zwei Zahlen zusammengehoeren."""
    verbunden = _TAUSENDER.sub(lambda zahl: re.sub(r"\s", "", zahl[0]), text)
    return _zahlen(_eine_zeile(verbunden), nummern_frei=False)


@dataclass(frozen=True)
class _Quelltext:
    """Ein angeglichener Text, die Stellen, an denen kein Treffer beginnen oder enden darf, und seine Zahlen. Woerter
    und Zahlenangaben reichen nie ueber einen Block hinaus: "Kapitel 1", Leerzeile, "120 Betriebe" ist nicht 1 120."""

    text: str
    innen: frozenset[int]
    zahlen: frozenset[tuple[str, str]]

    @classmethod
    def aus(cls, text: str) -> _Quelltext:
        roh = _bloecke(text)
        bloecke, innen, ab = [_eine_zeile(block) for block in roh], set(), 0
        for block in bloecke:
            for muster in (_WORT, _ANGABE):
                for treffer in muster.finditer(block):
                    innen.update(range(ab + treffer.start() + 1, ab + treffer.end()))
            ab += len(block) + 1
        return cls(" ".join(bloecke), frozenset(innen), frozenset(z for block in roh for z in _zahlen_in(block)))

    def enthaelt(self, stelle: str) -> bool:
        stelle = normal(stelle)
        if not _hat_inhalt(stelle):
            return False
        ort = self.text.find(stelle)
        while ort >= 0:
            if ort not in self.innen and ort + len(stelle) not in self.innen:
                return True
            ort = self.text.find(stelle, ort + 1)
        return False


def stellen_in(text: str) -> Callable[[str], bool]:
    """Eine Funktion, die fuer jede Stelle dasselbe sagt wie ``steht_in``; ``text`` wird dafuer nur einmal zerlegt."""
    return _Quelltext.aus(text).enthaelt


def steht_in(stelle: str, text: str) -> bool:
    """Steht ``stelle`` zeichengenau in ``text``, bis auf den Satzspiegel und ohne ein Wort oder eine Zahlenangabe
    anzuschneiden? Eine Stelle ohne Buchstabe und Ziffer steht nirgends."""
    return stellen_in(text)(stelle)


# --- Die Liste -----------------------------------------------------------------------------------------------------


def _zitat(text: str) -> str:
    text = anzeige(normal(text))
    return f"„{text if len(text) <= ZITAT_MAX else text[:ZITAT_MAX - 1] + '…'}“"


def _angabe(zeile: dict, feld: str) -> str:
    """Das Feld angeglichen; leer, wenn es fehlt oder kein Text ist."""
    wert = zeile.get(feld)
    return normal(wert) if isinstance(wert, str) else ""


def _satz(wert: object) -> str:
    """Ein eigener Satz des Modells, angeglichen und ohne Steuerzeichen; leer, wenn darin kein Buchstabe und keine
    Ziffer steht."""
    satz = normal(_rein(wert)) if isinstance(wert, str) else ""
    return satz if _hat_inhalt(satz) else ""


def _aussage(wert: object, *, null_bleibt: bool = True) -> str:
    """Der Satz wie in ``_satz``, seine Tausender mit Punkt; so wird er gespeichert. Mit ``null_bleibt=False`` ist es
    der Satz, dessen Zahlen ``_zahlen_fehler`` liest."""
    if not isinstance(wert, str):
        return ""
    return _satz(_mit_tausenderpunkt(_ohne_trennung(_rein(wert)), null_bleibt=null_bleibt))


def _lernziele(wert: object) -> tuple[list[str], list[str]]:
    if not isinstance(wert, list) or not 1 <= len(wert) <= LERNZIELE_MAX:
        return [], [f"Die Abgabe braucht 1 bis {LERNZIELE_MAX} Lernziele, als Liste von Sätzen."]
    ziele = [_satz(ziel) for ziel in wert]
    return ziele, [f"Lernziel {platz}: Es hat {len(ziel)} Zeichen, erlaubt sind 1 bis {LERNZIEL_MAX}."
                   for platz, ziel in enumerate(ziele, 1) if not 1 <= len(ziel) <= LERNZIEL_MAX]


def _aussage_fehler(aussage: str) -> list[str]:
    if not aussage:
        return ["Der Text der Aussage fehlt."]
    if len(aussage) > BELEG_AUSSAGE_MAX:
        return [f"Der Text der Aussage hat {len(aussage)} Zeichen, erlaubt sind höchstens {BELEG_AUSSAGE_MAX}."]
    return []


def _luecke_fehler(zeile: dict) -> list[str]:
    gefuellt = [feld for feld in ("quelle", "fundstelle", "wortlaut")
                if zeile.get(feld) is not None and (not isinstance(zeile[feld], str) or normal(zeile[feld]))]
    if not gefuellt:
        return []
    return [f"Bei der Art {LUECKE} bleiben quelle, fundstelle und wortlaut leer, gefüllt ist {', '.join(gefuellt)}."]


def _zahlen_fehler(aussage: str, quelle: _Quelltext) -> list[str]:
    """Jede Zahl, auch eine Gliederungsnummer: In einer Aussage ist „Stufe 3“ eine Angabe ueber die Quelle.
    ``aussage`` hat ueberall Tausenderpunkte, auch hinter einer Null wie in "0 500": Die Quelle liest ihre Gruppen
    genauso, und eine einzelne davon ist keine Zahl der Quelle."""
    zahlen = dict.fromkeys(_zahlen(aussage, nummern_frei=False))
    fehlt = [_zahl_text(zahl) for zahl in zahlen if zahl not in quelle.zahlen]
    if not fehlt:
        return []
    gezeigt = ", ".join(_zitat(zahl) for zahl in fehlt[:_ZAHLEN_ZEIGEN])
    if len(fehlt) > _ZAHLEN_ZEIGEN:
        gezeigt += f" und {len(fehlt) - _ZAHLEN_ZEIGEN} weitere"
    return [f"Nicht mit gleicher Einheit in der Quelle steht aus dem Text der Aussage: {gezeigt}. Nimm nur Zahlen, die "
            "dort wörtlich stehen."]


def _beleg_fehler(eintrag: dict, mit_punkten: str, quellen: Mapping[str, _Quelltext]) -> list[str]:
    """Quelle, Fundstelle, Wortlaut und die Zahlen aus ``mit_punkten`` (siehe ``_zahlen_fehler``). Ohne bekannte Quelle
    laesst sich nur die Laenge pruefen."""
    fehler = []
    quelle = quellen.get(eintrag["quelle"])
    if quelle is None:
        fehler.append(f"Die Quelle {_zitat(eintrag['quelle'])} gehört nicht zum Auftrag. Nenne einen Namen genau wie "
                      "in der Zeile mit ###.")
    for feld, name, minimum, maximum in (("fundstelle", "Die Fundstelle", 1, FUNDSTELLE_MAX),
                                         ("wortlaut", "Der Wortlaut", WORTLAUT_MIN, WORTLAUT_MAX)):
        stelle = eintrag[feld]
        if not stelle:
            fehler.append(f"{name} fehlt.")
        elif not minimum <= len(stelle) <= maximum:
            fehler.append(f"{name} hat {len(stelle)} Zeichen, erlaubt sind {minimum} bis {maximum}.")
        elif quelle is not None and not quelle.enthaelt(stelle):
            fehler.append(f"{name} {_zitat(stelle)} steht so nicht in der genannten Quelle. Schreibe die Stelle "
                          "zeichengenau ab, ohne Auslassung und mit ganzen Wörtern und Zahlenangaben.")
    if quelle is not None and len(eintrag["aussage"]) <= BELEG_AUSSAGE_MAX:
        fehler += _zahlen_fehler(mit_punkten, quelle)
    return fehler


def _zeile_pruefen(zeile: object, quellen: Mapping[str, _Quelltext]) -> tuple[dict, list[str]]:
    """Der Eintrag ohne ``nr`` und seine Fehlersaetze, noch ohne Platz."""
    if not isinstance(zeile, dict):
        return {}, ["Erwartet wird ein Objekt mit aussage, quelle, fundstelle, wortlaut und art."]
    quelle = zeile.get("quelle")
    eintrag = {"aussage": _aussage(zeile.get("aussage")), "quelle": quelle.strip() if isinstance(quelle, str) else "",
               "fundstelle": _angabe(zeile, "fundstelle"), "wortlaut": _angabe(zeile, "wortlaut"),
               "art": zeile.get("art")}
    fehler = _aussage_fehler(eintrag["aussage"])
    if eintrag["art"] not in ARTEN:
        fehler.append(f"Die Art ist {', '.join(ARTEN[:-1])} oder {ARTEN[-1]}, nichts anderes.")
    elif eintrag["art"] == LUECKE:
        fehler += _luecke_fehler(zeile)
        eintrag |= {"quelle": "", "fundstelle": "", "wortlaut": ""}
    else:
        fehler += _beleg_fehler(eintrag, _aussage(zeile.get("aussage"), null_bleibt=False), quellen)
    return eintrag, fehler


def _aussagen(wert: object, quellen: Mapping[str, str]) -> tuple[list[dict], list[str]]:
    if not isinstance(wert, list) or not wert:
        return [], [f"Aussage 1: Sie fehlt. aussagen ist eine Liste mit 1 bis {AUSSAGEN_MAX} Objekten."]
    if len(wert) > AUSSAGEN_MAX:
        return [], [f"Aussage {AUSSAGEN_MAX + 1}: Das ist zu viel, erlaubt sind höchstens {AUSSAGEN_MAX} Aussagen, "
                    f"abgegeben wurden {len(wert)}."]
    texte = {name: _Quelltext.aus(text) for name, text in quellen.items()}
    aussagen, fehler = [], []
    for platz, zeile in enumerate(wert, 1):
        eintrag, saetze = _zeile_pruefen(zeile, texte)
        aussagen.append({"nr": platz} | eintrag)
        fehler += [f"Aussage {platz}: {satz}" for satz in saetze]
    return aussagen, fehler


def pruefen(abgabe: object, quellen: Mapping[str, str]) -> tuple[dict | None, list[str]]:
    """Die Liste mit vom Programm vergebener ``nr`` (ab 1, in der Reihenfolge der Abgabe) oder ``None`` und je Mangel
    ein Satz. ``quellen`` sind Name und Text ohne Kopf. Unbekannte Felder fallen weg, auch eine ``nr`` des Modells."""
    felder = abgabe if isinstance(abgabe, dict) else {}
    aussagen, fehler = _aussagen(felder.get("aussagen"), quellen)
    lernziele, ziel_fehler = _lernziele(felder.get("lernziele"))
    if fehler or ziel_fehler:
        return None, fehler + ziel_fehler
    return {"lernziele": lernziele, "aussagen": aussagen}, []


def nur_luecken(liste: dict) -> bool:
    return all(aussage["art"] == LUECKE for aussage in liste["aussagen"])


def nach_nr(liste: dict) -> dict[int, dict]:
    return {aussage["nr"]: aussage for aussage in liste["aussagen"]}


def belegte_texte(liste: dict) -> list[str]:
    """Der Text jeder Aussage, die eine Quelle hat, also ohne die Luecken."""
    return [aussage["aussage"] for aussage in liste["aussagen"] if aussage["art"] != LUECKE]
