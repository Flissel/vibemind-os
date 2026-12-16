"""Pruefung von ``stilblatt.css`` eines Video-Skills ohne Modell: Erlaubnisliste und Kontrast.

Das Stilblatt schreibt spaeter ein Modell, nachdem es ein fremdes Video gesehen hat; es ist deshalb fremde Eingabe.
Diese Pruefung entscheidet, ob es in eine Folie darf. Es darf nie etwas laden, die Marke nicht umgestalten (Farbe,
Schrift, Logo) und Text nicht unlesbar machen. Entscheidung F6: das Stilblatt setzt keine Farbe, keine Schrift und
kein Logo selbst, es verweist nur auf Variablen; Groessen bleiben bei der Werkbank. Zerlegt wird mit einem eigenen
kleinen Zerleger aus der Standardbibliothek; was er nicht sicher versteht, lehnt er ab.

Regeln 1-7 des Bauplans, dazu Schliessungen aus der Selbstpruefung (S1-S8), weil die Regeln allein Umwege liessen:

- S1 Selektoren: jeder Teil hat ein Element oder eine Klasse, ``img`` nur mit Klasse; Klassen aus ``_MARKEN_RAHMEN``
  (Kopfzeile mit Firma und Logo, Blende ueber der ganzen Szene) nirgends, aus ``_SZENEN_HUELLEN`` (Wurzel) nicht im
  letzten Teil; ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts und keinen Verbinder ``+``/``~``.
- S2 Text bleibt sichtbar: ``opacity`` ausserhalb von Keyframes und Pseudo-Elementen mindestens ``_OPAZITAET_MIN``;
  der letzte Schritt einer ``@keyframes`` versteckt nichts; blendet eine ``@keyframes`` aus, gibt es im ganzen Blatt
  kein ``reverse``, ``alternate``, ``infinite`` und keine Wiederholungszahl.
- S3 Farben laufen durch die Kontrastpruefung: ``color`` ist genau ``var(<Textfarbe>)``, ``--skill-…`` enthaelt nur
  ``var(<Farbe der Marke>)`` oder ``transparent``, kein ``var(`` in einer Ersatzangabe.
- S4 Masse: px hoechstens ``_LAENGE_MAX_PX`` (Linien und Schatten ``_LINIE_MAX_PX``, dort nur px), em/rem hoechstens 1,
  Prozent nur in ``border-radius``, Winkel hoechstens ``_WINKEL_MAX_GRAD``, scale hoechstens ``_SKALA_MAX``; kein ``*``,
  ``/`` nur in ``border-radius``, Rechenfunktionen nur in ``animation-delay``.
- S5 Zeiten: je Angabe zusammen hoechstens ``_ZEIT_MAX_S``; Variablen in Zeiten nur einmal ``var(--d)``.
- S6 Variablen: ausser in ``animation-delay`` nur Farben der Marke und ``--skill-…``.
- S7 Pseudo-Elemente mit ``position`` setzen ``width`` und ``height`` als Balken oder Punkt (hoechstens
  ``_PSEUDO_SCHMAL_PX`` schmal); in ihnen und im letzten Keyframe-Schritt keine negativen Laengen.
- S8 Kontrast: alle Farben einer Regel gegen alle ihre Gruende (spaetere Angabe gilt), innerer Schatten zaehlt als
  Grund, setzt eine Regel einen Grund, muessen auch die Textfarben der Werkbank darauf lesbar sein; Schild, Karte
  "Mehr dazu" und Akzentflaeche (``_AKZENT_FLAECHEN``) stehen auf ``--akzent`` und tragen Text in ``--auf-akzent``.

Jeder Fehler ist ein Satz: ``Stilblatt:`` fuer das ganze Blatt, ``Selektor <s>:``, ``Regel <selektor>:`` oder
``@keyframes <name>:``. Saetze nennen das verletzende Stueck, gekuerzt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from spaces.marketing.claw import video_slides

STILBLATT_MAX = 20_000
KONTRAST_MIN = 4.5
# die zwoelf, die video_slides.komposition an :root setzt
MARKEN_VARIABLEN = ("--grund", "--text", "--leise", "--akzent", "--akzent-text", "--auf-akzent", "--linie",
                    "--linie-stark", "--schrift-anzeige", "--schrift-text", "--gewicht-anzeige", "--gewicht-text")
LESBARE_VARIABLEN = MARKEN_VARIABLEN + ("--s", "--k", "--d", "--r", "--weg", "--zoom-dauer", "--zeichen", "--datei",
                                        "--code-px")
EIGENE_VARIABLE = re.compile(r"--skill-[a-z0-9-]{1,30}")
ERLAUBTE_KLASSEN = tuple("""
    inhalt kopf rein unter mittel punkte marke zahlzeile zahl einheit zitat von spalten spalte links rechts
    spaltentitel agenda nr aktiv erledigt codekarte datei codezeilen markiert text ausgaenge ausgang tiefer seitlich
    zurueck richtung pfeil ziel bei bildschirm bildschirm-bild unterschrift clip schritt v0 v1 v2 t-titel
    t-stichpunkte t-zahl t-zitat t-vergleich t-agenda t-code t-ausgaenge t-bildschirm mit-bild mit-mehr deko nummer
    bewegung zoom mehr popbild geht wurzel erklaer figur-gross layout-v0 layout-v1 layout-v2 zahl-marker fortschritt
    blende ein aus kopfzeile firma schild stufen an leuchtlinie figur gross wippe m0 m1 m2 figurname
""".split())

# Regel 1: auf dem ganzen Text, klein geschrieben, Kommentare eingeschlossen
_VERBOTEN = ("url(", "@import", "@font-face", "expression", "javascript:", "://", "www.", "data:", "\\", "<",
             "!important")
_LEER = " \t\n\r\f"                       # Leerraum, wie CSS ihn liest (nicht str.isspace)
_ELEMENTE = frozenset("h1 h2 h3 p ul ol li span b i img figure figcaption blockquote section div".split())
_PSEUDO_KLASSEN = frozenset({":first-child", ":last-child"})
_PSEUDO_ELEMENTE = frozenset({"::before", "::after"})
_SEITEN = ("top", "right", "bottom", "left")
_LINIEN = frozenset({"border", "border-width", "box-shadow", "text-shadow", *(f"border-{s}" for s in _SEITEN),
                     *(f"border-{s}-width" for s in _SEITEN)})
_EIGENSCHAFTEN = frozenset({
    "color", "background", "background-color", "border-color", "border-style", "border-radius",
    "opacity", "font-style", "text-align", "text-decoration", "text-decoration-color", "justify-content",
    "align-items", "animation", "font-family", "font-weight", *_LINIEN, *(f"border-{s}-color" for s in _SEITEN),
    *(f"animation-{t}" for t in ("name", "duration", "delay", "timing-function", "fill-mode", "iteration-count",
                                  "direction")),
})
_NUR_PSEUDO = frozenset({"content", "position", "top", "right", "bottom", "left", "inset", "width", "height",
                         "transform"})
_KEYFRAME_EIGENSCHAFTEN = frozenset({"opacity", "transform"})
_FUNKTIONEN = frozenset("var calc min max clamp translate translatex translatey scale scalex scaley rotate "
                        "cubic-bezier steps".split())
_RECHNEN = frozenset({"calc", "min", "max", "clamp"})
_SKALIEREN = frozenset({"scale", "scalex", "scaley"})
_WOERTER = frozenset("""
    transparent currentcolor inherit initial unset none solid dashed dotted double inset normal italic left right
    center start end flex-start flex-end space-between stretch underline ease ease-in ease-out ease-in-out linear both
    forwards backwards infinite alternate reverse absolute auto
""".split())
_EIGENER_NAME = re.compile(r"skill-[a-z0-9-]{1,30}")
_GENAU = {
    "font-family": re.compile(r"var\([ \t\n\r\f]*--schrift-(anzeige|text)[ \t\n\r\f]*\)"),
    "font-weight": re.compile(r"var\([ \t\n\r\f]*--gewicht-(anzeige|text)[ \t\n\r\f]*\)"),
    "content": re.compile(r'""'),
    "position": re.compile(r"absolute"),
}
_GENAU_SATZ = {"font-family": "var(--schrift-anzeige) oder var(--schrift-text)",
               "font-weight": "var(--gewicht-anzeige) oder var(--gewicht-text)",
               "content": '""', "position": "absolute"}

# Schliessungen (siehe Kopf)
_MARKEN_RAHMEN = frozenset({"kopfzeile", "firma", "blende", "ein", "aus"})
_SZENEN_HUELLEN = frozenset({"wurzel", "erklaer", "figur-gross", "layout-v0", "layout-v1", "layout-v2",
                             "zahl-marker"})
_FARBVARIABLEN = MARKEN_VARIABLEN[:8]
_TEXTFARBEN = ("--grund", "--text", "--leise", "--akzent", "--akzent-text", "--auf-akzent")
_WERKBANK_TEXTFARBEN = ("--text", "--leise", "--akzent-text")   # Farben, die die Werkbank selbst Text gibt
_AKZENT_FLAECHEN = frozenset({"schild", "mehr", "deko"})        # Werkbank: Grund --akzent, Text --auf-akzent
_OPAZITAET_MIN = 0.6
_SKALA_MIN, _SKALA_MAX = 0.5, 1.5
_LAENGE_MAX_PX, _LAENGE_MAX_EM = 120.0, 1.0
_LINIE_MAX_PX = 12.0
_PSEUDO_SCHMAL_PX = 16.0
_WINKEL_MAX_GRAD = 30.0
_ZEIT_MAX_S = 2.0
_AUSBLEND_WOERTER = ("reverse", "alternate", "infinite")
_KURZ = 40

_WERT_TEIL = re.compile(r"""
    (?P<leer>[ \t\n\r\f]+)
  | (?P<funktion>[A-Za-z][A-Za-z0-9-]*\()
  | (?P<variable>--[A-Za-z0-9_-]*)
  | (?P<zahl>(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)[A-Za-z0-9%.]*)
  | (?P<wort>[A-Za-z][A-Za-z0-9-]*)
  | (?P<kette>"[^"]*"?|'[^']*'?)
  | (?P<zeichen>[(),/*+-])
""", re.X)
_ZAHL = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?P<einheit>px|em|rem|%|s|ms|deg)?")
_SEL_TEIL = re.compile(r"""
    (?P<verbinder>[ \t\n\r\f]*[>+~][ \t\n\r\f]*|[ \t\n\r\f]+)
  | (?P<klasse>\.[A-Za-z0-9_-]+)
  | (?P<element>[A-Za-z][A-Za-z0-9]*)
  | (?P<pseudo>::?[A-Za-z-]+)
""", re.X)
_BILD_AUSWAHL = re.compile(r"from|to|(?:100|[1-9]?[0-9])(?:\.[0-9]+)?%")
_KLASSE_IM_SELEKTOR = re.compile(r"\.([A-Za-z0-9_-]+)")
_ERSTE_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)", re.I)
_NUR_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)[ \t\n\r\f]*\)", re.I)
_EINFACHE_ZAHL = re.compile(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+")
_PX_ODER_NULL = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)px|0")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
_WURZEL_ZEILE = re.compile(r"^:root \{ (.*) \}$", re.M)
_WURZEL_VARIABLE = re.compile(r"(--[a-z-]+):[ ]*([^;]*);")


@dataclass
class _Angabe:
    name: str
    wert: str


@dataclass
class _Regel:
    selektor: str                     # fuer Saetze: Leerraum zusammengezogen, gekuerzt
    selektoren: list[str]
    angaben: list[_Angabe]
    pseudo: bool                      # jeder Selektor endet auf ::before oder ::after


@dataclass
class _Schritt:                       # ein Schritt einer @keyframes
    auswahl: list[str]
    angaben: list[_Angabe]


@dataclass
class _Keyframes:
    name: str
    schritte: list[_Schritt]


@dataclass
class _Blatt:
    regeln: list[_Regel] = field(default_factory=list)
    keyframes: list[_Keyframes] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)


@dataclass
class _Befund:
    """Was die Zerlegung eines Werts gefunden hat (fuer Regeln, die mehr als ein Stueck sehen)."""
    variablen: list[str] = field(default_factory=list)
    sekunden: float = 0.0
    zeiten: list[str] = field(default_factory=list)
    skalen: list[float] = field(default_factory=list)
    oberste_zahlen: list[str] = field(default_factory=list)   # ohne Einheit, ausserhalb jeder Funktion
    woerter: list[str] = field(default_factory=list)


def _kurz(text: str, grenze: int = _KURZ) -> str:
    """Stueck fuer einen Satz: Leerraum zusammengezogen, nicht druckbare Zeichen als U+XXXX, gekuerzt."""
    roh = text[:grenze * 2]
    zeichen = "".join(z if z.isascii() and z.isprintable() else (" " if z in _LEER else f"U+{ord(z):04X}")
                      for z in roh)
    zeichen = " ".join(zeichen.split())
    if len(zeichen) > grenze or len(text) > len(roh):
        return zeichen[:grenze - 1] + "…"
    return zeichen


def _leer(text: str) -> bool:
    return not text.strip(_LEER)


# --- Zerlegen -------------------------------------------------------------------------------


def _bloecke(text: str) -> tuple[list[tuple[str, str]], str]:
    """(Kopf, Rumpf) je Block auf einer Ebene und der Text ausserhalb aller Bloecke. Klammern sind paarig."""
    bloecke: list[tuple[str, str]] = []
    rest: list[str] = []
    i = 0
    while i < len(text):
        auf = text.find("{", i)
        if auf < 0:
            rest.append(text[i:])
            break
        tiefe, j = 0, auf
        while True:
            if text[j] == "{":
                tiefe += 1
            elif text[j] == "}":
                tiefe -= 1
                if tiefe == 0:
                    break
            j += 1
        bloecke.append((text[i:auf].strip(_LEER), text[auf + 1:j]))
        i = j + 1
    return bloecke, "".join(rest)


def _angaben(rumpf: str, ort: str) -> tuple[list[_Angabe], list[str]]:
    angaben: list[_Angabe] = []
    fehler: list[str] = []
    for teil in rumpf.split(";"):
        if _leer(teil):
            continue
        name, doppelpunkt, wert = teil.partition(":")
        name, wert = name.strip(_LEER), wert.strip(_LEER)
        if not doppelpunkt or not name or not wert:
            fehler.append(f"{ort}: Angabe „{_kurz(teil.strip(_LEER))}“ braucht die Form name: wert.")
            continue
        angaben.append(_Angabe(name, wert))
    return angaben, fehler


def _zerlegen(css: object) -> tuple[_Blatt | None, list[str]]:
    """Regeln 1 und 2 und der Aufbau aus Regeln und @keyframes. Ohne Blatt (None) gibt es nur die Fehler."""
    if not isinstance(css, str):
        return None, ["Stilblatt: ist kein Text."]
    fehler: list[str] = []
    if len(css) > STILBLATT_MAX:
        fehler.append(f"Stilblatt: hat {len(css)} Zeichen, erlaubt sind höchstens {STILBLATT_MAX}.")
    klein = css.lower()
    fehler += [f"Stilblatt: „{stueck}“ ist nicht erlaubt." for stueck in _VERBOTEN if stueck in klein]
    if fehler:
        return None, fehler
    # Kommentare werden zu Leerraum: u/**/rl( bleibt so zwei Stuecke, wie CSS es liest
    text = re.sub(r"/\*.*?\*/", " ", css, flags=re.S)
    if "/*" in text:
        return None, ["Stilblatt: ein Kommentar /* wird nicht mit */ geschlossen."]
    tiefe = tiefste = 0
    for zeichen in text:
        if zeichen == "{":
            tiefe += 1
            tiefste = max(tiefste, tiefe)
        elif zeichen == "}":
            tiefe -= 1
            if tiefe < 0:
                break
    if tiefe != 0:
        return None, ["Stilblatt: Klammer { und } sind nicht paarig."]
    if tiefste > 2:
        return None, ["Stilblatt: Klammern sind höchstens zwei Ebenen tief erlaubt."]

    blatt = _Blatt()
    bloecke, rest = _bloecke(text)
    if not _leer(rest):
        blatt.fehler.append(f"Stilblatt: Text außerhalb einer Regel: „{_kurz(rest.strip(_LEER))}“.")
    for kopf, rumpf in bloecke:
        if kopf.startswith("@"):
            _at_regel(kopf, rumpf, blatt)
            continue
        selektor = _kurz(kopf, 60)
        ort = f"Regel {selektor}"
        if not kopf:
            blatt.fehler.append("Stilblatt: eine Regel hat keinen Selektor.")
            continue
        if "{" in rumpf:
            blatt.fehler.append(f"{ort}: verschachtelte Regeln sind nicht erlaubt.")
            continue
        angaben, satz = _angaben(rumpf, ort)
        blatt.fehler += satz
        selektoren = [s.strip(_LEER) for s in kopf.split(",")]
        pseudo = all(s.endswith(tuple(_PSEUDO_ELEMENTE)) for s in selektoren)
        blatt.regeln.append(_Regel(selektor, selektoren, angaben, pseudo))
    return blatt, []


def _at_regel(kopf: str, rumpf: str, blatt: _Blatt) -> None:
    """Regel 3: nur @keyframes skill-<name> mit Schritten from, to, <zahl>%."""
    m = re.match(r"@[A-Za-z0-9_-]*", kopf)
    name = m.group() if m else "@"
    if name != "@keyframes":
        blatt.fehler.append(f"Stilblatt: At-Regel {_kurz(name)} ist nicht erlaubt, nur @keyframes skill-<name>.")
        return
    kf_name = kopf[len(name):].strip(_LEER)
    if not _EIGENER_NAME.fullmatch(kf_name):
        blatt.fehler.append(f"Stilblatt: @keyframes {_kurz(kf_name)}: der Name muss skill-[a-z0-9-] heißen "
                            "(höchstens 30 Zeichen nach skill-).")
        return
    ort = f"@keyframes {kf_name}"
    bloecke, rest = _bloecke(rumpf)
    if not _leer(rest):
        blatt.fehler.append(f"{ort}: Text außerhalb eines Schritts: „{_kurz(rest.strip(_LEER))}“.")
    schritte: list[_Schritt] = []
    for auswahl_text, schritt_rumpf in bloecke:
        auswahl = [a.strip(_LEER) for a in auswahl_text.split(",")]
        for a in auswahl:
            if not _BILD_AUSWAHL.fullmatch(a):
                blatt.fehler.append(f"{ort}: Schritt „{_kurz(a)}“ ist nicht erlaubt, nur from, to und 0% bis 100%.")
        angaben, satz = _angaben(schritt_rumpf, ort)
        blatt.fehler += satz
        schritte.append(_Schritt(auswahl, angaben))
    blatt.keyframes.append(_Keyframes(kf_name, schritte))


# --- Selektoren -----------------------------------------------------------------------------


def _selektor_pruefen(selektor: str) -> list[str]:
    """Regel 4 und S1."""
    ort = f"Selektor {_kurz(selektor, 60)}"
    if not selektor:
        return [f"{ort}: ist leer."]
    teile: list[list[tuple[str, str]]] = [[]]
    verbinder: list[str] = []
    i = 0
    while i < len(selektor):
        m = _SEL_TEIL.match(selektor, i)
        if m is None:
            return [f"{ort}: Zeichen „{_kurz(selektor[i])}“ ist nicht erlaubt."]
        art, stueck = m.lastgroup or "", m.group()
        if art == "verbinder":
            if not teile[-1]:
                return [f"{ort}: ein Verbinder steht ohne Teil davor."]
            teile.append([])
            verbinder.append(stueck.strip(_LEER) or " ")
        else:
            teile[-1].append((art, stueck))
        i = m.end()
    if not teile[-1]:
        return [f"{ort}: endet mit einem Verbinder."]

    fehler: list[str] = []
    klassen_alle: list[str] = []
    for nr, teil in enumerate(teile):
        letzter = nr == len(teile) - 1
        klassen = [s[1:] for a, s in teil if a == "klasse"]
        elemente = [s for a, s in teil if a == "element"]
        klassen_alle += klassen
        for pos, (art, stueck) in enumerate(teil):
            if art == "element":
                if pos > 0:
                    fehler.append(f"{ort}: das Element {_kurz(stueck)} muss vorn im Teil stehen.")
                elif stueck not in _ELEMENTE:
                    fehler.append(f"{ort}: Element {_kurz(stueck)} ist nicht erlaubt.")
            elif art == "klasse":
                name = stueck[1:]
                if name == "logo":
                    fehler.append(f"{ort}: .logo ist nicht erlaubt, das Logo gehört der Marke.")
                elif name not in ERLAUBTE_KLASSEN:
                    fehler.append(f"{ort}: Klasse .{_kurz(name)} ist nicht erlaubt.")
                elif name in _MARKEN_RAHMEN:
                    fehler.append(f"{ort}: .{name} gehört zum Rahmen der Marke und der Szene und wird nicht gestaltet.")
            elif stueck in _PSEUDO_ELEMENTE:
                if not (letzter and pos == len(teil) - 1):
                    fehler.append(f"{ort}: {stueck} darf nur ganz am Ende stehen.")
            elif stueck not in _PSEUDO_KLASSEN:
                fehler.append(f"{ort}: {_kurz(stueck)} ist nicht erlaubt.")
        if not klassen and not elemente:
            fehler.append(f"{ort}: jeder Teil braucht ein Element oder eine Klasse.")
        if "img" in elemente and not klassen:
            fehler.append(f"{ort}: img braucht eine Klasse.")
        if letzter:
            for name in klassen:
                if name in _SZENEN_HUELLEN:
                    fehler.append(f"{ort}: .{name} gehört zum Rahmen der Marke und der Szene und wird nicht "
                                  "selbst gestaltet, nur als Umgebung davor.")
            if not klassen:
                inhalt = any(k not in _SZENEN_HUELLEN for t in teile[:-1] for a, s in t if a == "klasse"
                             for k in [s[1:]])
                if not inhalt or verbinder[-1:] in (["+"], ["~"]):
                    fehler.append(f"{ort}: ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts "
                                  "und keinen Verbinder + oder ~.")
    if not klassen_alle:
        fehler.append(f"{ort}: braucht mindestens eine Klasse.")
    return fehler


# --- Werte ----------------------------------------------------------------------------------


def _wert_pruefen(name: str, wert: str, ort: str, *, pseudo: bool = False, letzter_schritt: bool = False
                  ) -> tuple[list[str], _Befund]:
    """Regel 6 und die Masse aus S4/S5. ``pseudo``: Regel nur mit Pseudo-Elementen; ``letzter_schritt``: to/100%."""
    fehler: list[str] = []
    befund = _Befund()
    stapel: list[str] = []
    erwarte_variable = False
    vorzeichen = False
    i = 0
    while i < len(wert):
        m = _WERT_TEIL.match(wert, i)
        if m is None:
            lauf = re.split(r"[ \t\n\r\f]", wert[i:], maxsplit=1)[0]
            fehler.append(f"{ort}: {name} enthält das Zeichen „{_kurz(wert[i])}“ (in „{_kurz(lauf)}“), das ist "
                          "nicht erlaubt.")
            return fehler, befund
        art, stueck = m.lastgroup or "", m.group()
        i = m.end()
        if art == "leer":
            continue
        if erwarte_variable and art != "variable":
            fehler.append(f"{ort}: in {name} steht nach var( keine Variable.")
            erwarte_variable = False
        negativ, vorzeichen = vorzeichen, art == "zeichen" and stueck == "-"
        if art == "funktion":
            funktion = stueck[:-1].lower()
            if funktion not in _FUNKTIONEN:
                fehler.append(f"{ort}: Funktion {_kurz(funktion)}( ist nicht erlaubt.")
            elif funktion in _RECHNEN and name != "animation-delay":
                fehler.append(f"{ort}: {funktion}( ist nur in animation-delay erlaubt, nicht in {name}.")
            if funktion == "var" and "var" in stapel:
                fehler.append(f"{ort}: var( in der Ersatzangabe eines var( ist nicht erlaubt.")
            stapel.append(funktion)
            erwarte_variable = funktion == "var"
        elif art == "variable":
            if not erwarte_variable:
                fehler.append(f"{ort}: {_kurz(stueck)} darf nur direkt nach var( stehen.")
            elif stueck not in LESBARE_VARIABLEN and not EIGENE_VARIABLE.fullmatch(stueck):
                fehler.append(f"{ort}: Variable {_kurz(stueck)} ist nicht erlaubt.")
            else:
                befund.variablen.append(stueck)
            erwarte_variable = False
        elif art == "zahl":
            fehler += _zahl_pruefen(name, stueck, ort, stapel, befund, negativ=negativ,
                                    keine_negative=pseudo or letzter_schritt)
        elif art == "wort":
            wort = stueck.lower()
            if wort not in _WOERTER and not _EIGENER_NAME.fullmatch(wort):
                fehler.append(f"{ort}: Wort {_kurz(stueck)} ist in {name} nicht erlaubt.")
            else:
                befund.woerter.append(wort)
        elif art == "kette":
            if stueck != '""':
                fehler.append(f"{ort}: Zeichenkette {_kurz(stueck)} ist nicht erlaubt, nur \"\".")
        elif stueck == "(":
            stapel.append("(")
        elif stueck == ")":
            if not stapel:
                fehler.append(f"{ort}: in {name} sind Klammer ( und ) nicht paarig.")
                return fehler, befund
            stapel.pop()
        elif stueck == "*":
            fehler.append(f"{ort}: * ist in {name} nicht erlaubt (Größen und Zeiten werden nicht vervielfacht).")
        elif stueck == "/" and name != "border-radius":
            fehler.append(f"{ort}: / ist nur in border-radius erlaubt, nicht in {name}.")
    if stapel or erwarte_variable:
        fehler.append(f"{ort}: in {name} sind Klammer ( und ) nicht paarig.")
    if befund.sekunden > _ZEIT_MAX_S:
        stuecke = _kurz(" + ".join(befund.zeiten))
        fehler.append(f"{ort}: {name} nennt zusammen {befund.sekunden:g} Sekunden ({stuecke}), erlaubt sind "
                      f"höchstens {_ZEIT_MAX_S:g} Sekunden.")
    return fehler, befund


def _zahl_pruefen(name: str, stueck: str, ort: str, stapel: list[str], befund: _Befund, *, negativ: bool,
                  keine_negative: bool) -> list[str]:
    m = _ZAHL.fullmatch(stueck.lower())
    if m is None:
        return [f"{ort}: Zahl {_kurz(stueck)} ist nicht erlaubt (Einheiten px em rem % s ms deg oder keine)."]
    wert, einheit = float(m.group("wert")), m.group("einheit") or ""
    if einheit in ("px", "em", "rem") and negativ and keine_negative and wert:
        return [f"{ort}: negative Länge -{stueck} ist hier nicht erlaubt."]
    if einheit == "%":
        return [] if name == "border-radius" else [f"{ort}: {stueck} in {name}: Prozent nur in border-radius."]
    if einheit == "px":
        grenze = _LINIE_MAX_PX if name in _LINIEN else _LAENGE_MAX_PX
        return [f"{ort}: {stueck} in {name} ist mehr als {grenze:g}px."] if wert > grenze else []
    if einheit in ("em", "rem"):
        if name in _LINIEN:
            return [f"{ort}: {stueck} in {name}: in Linien und Schatten nur px."]
        if wert > _LAENGE_MAX_EM:
            return [f"{ort}: {stueck} in {name} ist mehr als {_LAENGE_MAX_EM:g}{einheit}."]
        return []
    if einheit == "deg":
        return [f"{ort}: {stueck} ist mehr als {_WINKEL_MAX_GRAD:g}deg."] if wert > _WINKEL_MAX_GRAD else []
    if einheit in ("s", "ms"):
        befund.sekunden += wert / 1000 if einheit == "ms" else wert
        befund.zeiten.append(stueck)
        return []
    if stapel and stapel[-1] in _SKALIEREN:
        befund.skalen.append(-wert if negativ else wert)
        return [f"{ort}: scale {stueck} ist mehr als {_SKALA_MAX:g}."] if wert > _SKALA_MAX else []
    if not stapel:
        befund.oberste_zahlen.append(stueck)
    return []


# --- Regeln ---------------------------------------------------------------------------------


def _eigene_werte(blatt: _Blatt) -> dict[str, list[str]]:
    eigene: dict[str, list[str]] = {}
    for regel in blatt.regeln:
        for angabe in regel.angaben:
            if EIGENE_VARIABLE.fullmatch(angabe.name):
                eigene.setdefault(angabe.name, []).append(angabe.wert)
    return eigene


def _farbe_der_eigenen(wert: str) -> str | None:
    """Die Farbe der Marke, auf die ein --skill-… zeigt; 'transparent'; None, wenn der Wert keins davon ist."""
    if wert.strip(_LEER).lower() == "transparent":
        return "transparent"
    m = _NUR_VARIABLE.fullmatch(wert.strip(_LEER))
    return m.group(1) if m and m.group(1) in _FARBVARIABLEN else None


def _angabe_pruefen(regel: _Regel, angabe: _Angabe, eigene: dict[str, list[str]]
                    ) -> tuple[list[str], _Befund | None]:
    """Regeln 5 bis 7 und S2-S6 fuer eine Angabe einer Regel."""
    ort = f"Regel {regel.selektor}"
    name, wert = angabe.name, angabe.wert
    if name.startswith("--"):
        if not EIGENE_VARIABLE.fullmatch(name):
            return [f"{ort}: {_kurz(name)} darf nicht gesetzt werden, nur eigene Variablen --skill-…."], None
        if _farbe_der_eigenen(wert) is None:
            return [f"{ort}: {name} darf nur var(<Farbe der Marke>) oder transparent sein "
                    f"({', '.join(_FARBVARIABLEN)})."], None
        return [], None
    if name in _NUR_PSEUDO and not regel.pseudo:
        return [f"{ort}: {name} ist nur in Regeln erlaubt, deren Selektoren alle auf ::before oder ::after "
                "enden."], None
    if name not in _EIGENSCHAFTEN and name not in _NUR_PSEUDO:
        return [f"{ort}: Eigenschaft {_kurz(name)} ist nicht erlaubt."], None
    if name in _GENAU:
        if _GENAU[name].fullmatch(wert):
            return [], None
        return [f"{ort}: {name} darf nur {_GENAU_SATZ[name]} sein, nicht „{_kurz(wert)}“."], None

    fehler, befund = _wert_pruefen(name, wert, ort, pseudo=regel.pseudo)
    if fehler:
        return fehler, befund
    # S6: welche Variablen wo
    if name == "animation-delay":
        fremd = [v for v in befund.variablen if v != "--d"]
        if len(befund.variablen) > 1:
            fehler.append(f"{ort}: animation-delay darf höchstens einmal var(--d) nennen.")
    elif name.startswith("animation") or name == "opacity":
        fremd = list(befund.variablen)
    else:
        fremd = [v for v in befund.variablen if v not in _FARBVARIABLEN and not EIGENE_VARIABLE.fullmatch(v)]
    fehler += [f"{ort}: var({v}) ist in {name} nicht erlaubt." for v in dict.fromkeys(fremd)]
    # S2: Text bleibt sichtbar
    if name == "opacity":
        untere = 0.0 if regel.pseudo else _OPAZITAET_MIN
        if not _EINFACHE_ZAHL.fullmatch(wert) or not untere <= float(wert) <= 1:
            fehler.append(f"{ort}: opacity darf nur eine Zahl von {untere:g} bis 1 sein, nicht „{_kurz(wert)}“.")
    # S3: Textfarbe genau eine Farbe der Marke
    if name == "color":
        m = _NUR_VARIABLE.fullmatch(wert)
        variable = m.group(1) if m else ""
        if variable in _TEXTFARBEN:
            pass
        elif EIGENE_VARIABLE.fullmatch(variable):
            ziele = [_farbe_der_eigenen(w) for w in eigene.get(variable, [])]
            if not ziele:
                fehler.append(f"{ort}: color nutzt {variable}, das nirgends gesetzt wird.")
            elif any(z not in _TEXTFARBEN for z in ziele):
                fehler.append(f"{ort}: color nutzt {variable}, das nicht überall auf eine Textfarbe der Marke zeigt "
                              f"({', '.join(_TEXTFARBEN)}).")
        else:
            fehler.append(f"{ort}: color darf nur genau var(<Textfarbe der Marke>) sein ({', '.join(_TEXTFARBEN)}), "
                          f"nicht „{_kurz(wert)}“.")
    return fehler, befund


def _pseudo_masse(regel: _Regel) -> list[str]:
    """S7: ein Pseudo-Element mit position ist ein Balken oder Punkt mit festen Massen."""
    werte = {a.name: a.wert for a in regel.angaben}
    if "position" not in werte:
        return []
    ort = f"Regel {regel.selektor}"
    if "width" not in werte or "height" not in werte:
        return [f"{ort}: ein Pseudo-Element mit position braucht width und height."]
    masse: list[float] = []
    for name in ("width", "height"):
        m = _PX_ODER_NULL.fullmatch(werte[name])
        if m is None:
            return [f"{ort}: {name} muss eine Länge in px sein."]
        masse.append(float(m.group("wert") or 0))
    if min(masse) > _PSEUDO_SCHMAL_PX:
        return [f"{ort}: ein Pseudo-Element ist ein Balken oder Punkt, höchstens {_PSEUDO_SCHMAL_PX:g}px schmal "
                f"(hier {masse[0]:g} mal {masse[1]:g}px)."]
    return []


def _keyframes_pruefen(kf: _Keyframes) -> tuple[list[str], bool]:
    """Regel 3 (Eigenschaften) und S2. Zweiter Wert: blendet diese @keyframes Text aus (in irgendeinem Schritt)?"""
    ort = f"@keyframes {kf.name}"
    fehler: list[str] = []
    blendet_aus = False
    for schritt in kf.schritte:
        letzter = any(a in ("to", "100%") for a in schritt.auswahl)
        for angabe in schritt.angaben:
            if angabe.name not in _KEYFRAME_EIGENSCHAFTEN:
                fehler.append(f"{ort}: Eigenschaft {_kurz(angabe.name)} ist in Keyframes nicht erlaubt, nur opacity "
                              "und transform.")
                continue
            satz, befund = _wert_pruefen(angabe.name, angabe.wert, ort, letzter_schritt=letzter)
            satz += [f"{ort}: var({v}) ist in Keyframes nicht erlaubt." for v in befund.variablen]
            if angabe.name == "opacity" and not satz:
                if not _EINFACHE_ZAHL.fullmatch(angabe.wert) or float(angabe.wert) > 1:
                    satz.append(f"{ort}: opacity darf nur eine Zahl von 0 bis 1 sein.")
                elif float(angabe.wert) < _OPAZITAET_MIN:
                    blendet_aus = True
                    if letzter:
                        satz.append(f"{ort}: der letzte Schritt setzt opacity {angabe.wert}, Text bliebe versteckt "
                                    f"(mindestens {_OPAZITAET_MIN:g}).")
            if any(s < _SKALA_MIN for s in befund.skalen):
                blendet_aus = True
                if letzter:
                    satz.append(f"{ort}: der letzte Schritt setzt scale unter {_SKALA_MIN:g}, Text bliebe versteckt.")
            fehler += satz
    return fehler, blendet_aus


def stilblatt_pruefen(css: str) -> list[str]:
    """Fehlersaetze zu ``stilblatt.css``; ``[]`` heisst: darf in eine Folie. Wirft nie."""
    blatt, fehler = _zerlegen(css)
    if blatt is None:
        return fehler
    fehler = list(blatt.fehler)
    eigene = _eigene_werte(blatt)
    befunde: list[tuple[_Regel, _Angabe, _Befund | None]] = []
    for regel in blatt.regeln:
        for selektor in regel.selektoren:
            fehler += _selektor_pruefen(selektor)
        for angabe in regel.angaben:
            satz, befund = _angabe_pruefen(regel, angabe, eigene)
            fehler += satz
            befunde.append((regel, angabe, befund))
        if regel.pseudo:
            fehler += _pseudo_masse(regel)
    blendet_aus = False
    for kf in blatt.keyframes:
        satz, aus = _keyframes_pruefen(kf)
        fehler += satz
        blendet_aus = blendet_aus or aus
    if blendet_aus:   # S2: eine ausblendende Animation darf nicht rueckwaerts, im Wechsel oder ohne Ende laufen
        grund = "solange eine @keyframes Text ausblendet (er bliebe versteckt oder blinkte)"
        for regel, angabe, befund in befunde:
            ort = f"Regel {regel.selektor}"
            if angabe.name in ("animation-iteration-count", "animation-direction"):
                fehler.append(f"{ort}: {angabe.name} ist nicht erlaubt, {grund}.")
            if befund is None:
                continue
            fehler += [f"{ort}: {w} ist nicht erlaubt, {grund}." for w in _AUSBLEND_WOERTER if w in befund.woerter]
            if angabe.name == "animation":
                fehler += [f"{ort}: die Wiederholungszahl {z} ist nicht erlaubt, {grund}."
                           for z in befund.oberste_zahlen]
    return list(dict.fromkeys(fehler))


# --- Kontrast -------------------------------------------------------------------------------


@lru_cache(maxsize=32)
def _farbwerte(grund_art: str, akzent: str) -> tuple[tuple[str, str], ...]:
    html = video_slides.komposition({}, [], {"akzent": akzent, "grund_art": grund_art}, "ton.wav", 1.0)
    zeile = _WURZEL_ZEILE.search(html)
    if zeile is None:
        raise ValueError("komposition setzt keine Zeile :root { … }")
    return tuple((n, w.strip()) for n, w in _WURZEL_VARIABLE.findall(zeile.group(1)))


def farbwerte(grund_art: str, akzent: str) -> dict[str, str]:
    """Die Variablen, die ``video_slides.komposition`` fuer diesen Grund und Akzent an ``:root`` setzt."""
    return dict(_farbwerte(grund_art, akzent))


def _leuchtdichte(farbe: str) -> float:
    if not isinstance(farbe, str) or not _HEX.fullmatch(farbe):
        raise ValueError(f"keine Farbe #RRGGBB: {farbe!r}")
    kanaele = []
    for k in (farbe[1:3], farbe[3:5], farbe[5:7]):
        c = int(k, 16) / 255
        kanaele.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = kanaele
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a: str, b: str) -> float:
    """Kontrast nach WCAG zwischen zwei Farben ``#RRGGBB`` (1 bis 21); ``ValueError`` bei anderer Form."""
    hell, dunkel = sorted((_leuchtdichte(a), _leuchtdichte(b)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def _oben_teilen(wert: str) -> list[str]:
    """Wert an Kommas ausserhalb von Klammern teilen (Schatten-Ebenen)."""
    teile, tiefe, anfang = [], 0, 0
    for i, z in enumerate(wert):
        if z == "(":
            tiefe += 1
        elif z == ")":
            tiefe -= 1
        elif z == "," and tiefe == 0:
            teile.append(wert[anfang:i])
            anfang = i + 1
    return teile + [wert[anfang:]]


def _paare(regel: _Regel) -> tuple[list[str], list[str]]:
    """(Vordergruende, Gruende) einer Regel als Variablennamen (S8)."""
    vorder = [m.group(1) for a in regel.angaben if a.name == "color" for m in [_ERSTE_VARIABLE.search(a.wert)] if m]
    gruende = [m.group(1) for a in regel.angaben if a.name in ("background", "background-color")
               for m in [_ERSTE_VARIABLE.search(a.wert)] if m]
    for angabe in regel.angaben:
        if angabe.name == "box-shadow":
            for ebene in _oben_teilen(angabe.wert):
                if re.search(r"(?<![A-Za-z0-9-])inset(?![A-Za-z0-9-])", ebene, re.I):
                    gruende += _ERSTE_VARIABLE.findall(ebene)
    auf_akzent = any(k in _AKZENT_FLAECHEN for s in regel.selektoren for k in _KLASSE_IM_SELEKTOR.findall(s))
    if gruende:
        werkbank = list(_WERKBANK_TEXTFARBEN) + (["--auf-akzent"] if auf_akzent else [])
        return list(dict.fromkeys(vorder + werkbank)), list(dict.fromkeys(gruende))
    return vorder, ([("--akzent" if auf_akzent else "--grund")] if vorder else [])


def kontrast_pruefen(css: str, aussehen: dict) -> list[str]:
    """Kontrast je Regel auf hellem und dunklem Grund, mit dem Akzent des Skills und der Vorgabe der Werkbank.

    Paare, deren Werte nicht beide ``#RRGGBB`` sind (etwa ``--linie``), entfallen; Pseudo-Elemente tragen keinen
    Text (``content: ""``) und entfallen. Ein Blatt, das schon an Regel 1 oder 2 scheitert, ergibt ``[]``: das meldet
    ``stilblatt_pruefen``. Wirft nie bei kaputter Eingabe."""
    blatt, _ = _zerlegen(css)
    if blatt is None:
        return []
    akzent = aussehen.get("akzent") if isinstance(aussehen, dict) else None
    akzent = akzent.get("wert") if isinstance(akzent, dict) else None
    akzente = [a for a in dict.fromkeys((akzent, video_slides.VORGABE_AKZENT))
               if isinstance(a, str) and _HEX.fullmatch(a)]
    eigene = {name: [z for w in werte if (z := _farbe_der_eigenen(w))] for name, werte in _eigene_werte(blatt).items()}

    def aufloesen(name: str) -> list[str]:          # --skill-x: var(--y) wird eine Stufe aufgeloest
        return eigene.get(name, []) if EIGENE_VARIABLE.fullmatch(name) else [name]

    fehler: list[str] = []
    for regel in blatt.regeln:
        if regel.pseudo:
            continue
        vorder, gruende = _paare(regel)
        for grund_art in ("dunkel", "hell"):
            for akz in akzente:
                werte = farbwerte(grund_art, akz)
                kleinster: float | None = None
                for v in (z for n in vorder for z in aufloesen(n)):
                    for g in (z for n in gruende for z in aufloesen(n)):
                        a, b = werte.get(v, ""), werte.get(g, "")
                        if _HEX.fullmatch(a) and _HEX.fullmatch(b):
                            k = kontrast(a, b)
                            if k < KONTRAST_MIN and (kleinster is None or k < kleinster):
                                kleinster = k
                if kleinster is not None:
                    wort = "hellem" if grund_art == "hell" else "dunklem"
                    fehler.append(f"Regel {regel.selektor}: Kontrast {kleinster:.1f} auf {wort} Grund mit Akzent "
                                  f"{akz}, mindestens {KONTRAST_MIN}.")
    return list(dict.fromkeys(fehler))
