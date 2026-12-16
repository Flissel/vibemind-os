"""Pruefung von ``stilblatt.css`` eines Video-Skills ohne Modell: Erlaubnisliste und Kontrast.

Das Stilblatt schreibt spaeter ein Modell, nachdem es ein fremdes Video gesehen hat; es ist deshalb fremde Eingabe.
Diese Pruefung ist das erste Tor: Es darf nie etwas laden, die Marke nicht umgestalten (Farbe, Schrift, Logo) und
Text nicht unlesbar machen. Entscheidung F6: das Stilblatt setzt keine Farbe, keine Schrift und kein Logo selbst, es
verweist nur auf Variablen; Groessen bleiben bei der Werkbank. Zerlegt wird mit einem eigenen kleinen Zerleger aus
der Standardbibliothek; was er nicht sicher versteht, lehnt er ab. Wo eine Luecke durch Rechnen oder durch Weglassen
zu schliessen war, ist das Mittel weggelassen (Entscheidung der Koordination); das gemessene zweite Tor sind die
Probe-Folien.

Regeln 1-7 des Bauplans, dazu engere Erlaubnisse aus Selbstpruefung und Review:

- Selektoren: jeder Teil hat ein Element oder eine Klasse, ``img`` nur mit Klasse. ``_MARKEN_RAHMEN`` (Kopfzeile mit
  Firma und Logo, Blende) steht nirgends; ``NUR_ALS_UMGEBUNG`` (Ebenen ueber dem Inhalt, Huellen der Szene) nur vor
  dem letzten Teil. Ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts und keinen Verbinder ``+``/``~``.
- Sichtbarkeit: ``opacity`` nur in Pseudo-Elementen und im ersten Keyframe-Schritt (``from``/``0%``); keine Richtung,
  keine Wiederholung (``reverse``, ``alternate``, ``infinite``, Zahl ausser 1), keine Kurven ausser den benannten.
- Farben: ``color`` ist genau ``var(<Textfarbe>)`` und nur an einem letzten Teil mit Klasse; Gruende, Rahmen- und
  Dekorfarben genau ``var(<Farbe>)``; keine Farbwoerter; ``--skill-…`` zeigt genau auf eine Farbe der Marke.
- Masse: px hoechstens ``_LAENGE_MAX_PX`` (Linien, Schatten ``_LINIE_MAX_PX``), Prozent nur in ``border-radius``, keine
  em/rem/deg; je ``transform`` hoechstens ein translate und ein scale (``_SKALA_MIN`` bis ``_SKALA_MAX``), in jedem
  Keyframe-Schritt; Schatten genau eine Ebene; ``text-decoration`` ohne Laengen; ``calc`` nur in ``animation-delay``.
- Zeiten: je Angabe zusammen hoechstens ``_ZEIT_MAX_S``; Variable in Zeiten nur einmal ``var(--d)``.
- Pseudo-Elemente mit ``position`` sind Balken oder Punkt (``width``/``height`` in px, schmal hoechstens
  ``_PSEUDO_SCHMAL_PX``).
- Kontrast: alle Farben einer Regel gegen alle ihre Gruende, innerer Schatten zaehlt als Grund, setzt eine Regel
  einen Grund, muessen auch die Textfarben der Werkbank darauf lesbar sein; ``_AKZENT_FLAECHEN`` stehen auf
  ``--akzent`` und tragen Text in ``--auf-akzent``.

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
# Klassen aus ERLAUBTE_KLASSEN, die nur vor dem letzten Teil eines Selektors stehen duerfen: Ebenen ueber dem Inhalt
# (z-index ab 5, reichen bis an Logo und Firma) mit allem darin, und die Huellen der Szene (Wurzel, Schritt).
NUR_ALS_UMGEBUNG = tuple("""
    schild stufen an leuchtlinie figur gross wippe m0 m1 m2 figurname popbild geht mehr fortschritt
    schritt clip bewegung zoom v0 v1 v2 t-titel t-stichpunkte t-zahl t-zitat t-vergleich t-agenda t-code t-ausgaenge
    t-bildschirm mit-bild mit-mehr wurzel erklaer figur-gross layout-v0 layout-v1 layout-v2 zahl-marker
""".split())

# Regel 1: auf dem ganzen Text, klein geschrieben, Kommentare eingeschlossen
_VERBOTEN = ("url(", "@import", "@font-face", "expression", "javascript:", "://", "www.", "data:", "\\", "<",
             "!important")
_LEER = " \t\n\r\f"                       # Leerraum, wie CSS ihn liest (nicht str.isspace)
_ELEMENTE = frozenset("h1 h2 h3 p ul ol li span b i img figure figcaption blockquote section div".split())
_PSEUDO_KLASSEN = frozenset({":first-child", ":last-child"})
_PSEUDO_ELEMENTE = ("::before", "::after")
_SEITEN = ("top", "right", "bottom", "left")
_LINIEN = frozenset({"border", "border-width", "box-shadow", "text-shadow", *(f"border-{s}" for s in _SEITEN),
                     *(f"border-{s}-width" for s in _SEITEN)})
_NUR_FARBE = frozenset({"background", "background-color", "border-color", "text-decoration-color",
                        *(f"border-{s}-color" for s in _SEITEN)})
_EIGENSCHAFTEN = frozenset({
    "color", "border-style", "border-radius", "font-style", "text-align", "text-decoration", "justify-content",
    "align-items", "animation", "font-family", "font-weight", *_LINIEN, *_NUR_FARBE,
    *(f"animation-{t}" for t in ("name", "duration", "delay", "timing-function", "fill-mode")),
})
_NUR_PSEUDO = frozenset({"content", "position", "top", "right", "bottom", "left", "inset", "width", "height",
                         "transform", "opacity"})
_KEYFRAME_EIGENSCHAFTEN = frozenset({"opacity", "transform"})
_FUNKTIONEN = frozenset("var calc translate translatex translatey scale scalex scaley".split())
_VERSCHIEBEN = frozenset({"translate", "translatex", "translatey"})
_SKALIEREN = frozenset({"scale", "scalex", "scaley"})
_WOERTER = frozenset("""
    none solid dashed dotted double inset normal italic left right center start end flex-start flex-end
    space-between stretch underline ease ease-in ease-out ease-in-out linear both forwards backwards absolute auto
""".split())
# Woerter je Eigenschaft, wo die allgemeine Liste zu weit waere (Farbe nur ueber var(), Schatten eine Ebene)
_WOERTER_JE = {
    **{n: frozenset({"solid", "dashed", "dotted", "double"}) for n in ("border", *(f"border-{s}" for s in _SEITEN))},
    "box-shadow": frozenset({"inset"}), "text-shadow": frozenset(),
    "text-decoration": frozenset({"underline", "none", "solid", "dashed", "dotted", "double"}),
}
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

_MARKEN_RAHMEN = frozenset({"kopfzeile", "firma", "blende", "ein", "aus"})
_FARBVARIABLEN = MARKEN_VARIABLEN[:8]
_TEXTFARBEN = ("--grund", "--text", "--leise", "--akzent", "--akzent-text", "--auf-akzent")
_WERKBANK_TEXTFARBEN = ("--text", "--leise", "--akzent-text")   # Farben, die die Werkbank selbst Text gibt
_AKZENT_FLAECHEN = frozenset({"deko", "nummer"})                # v2: Grund --akzent, Text --auf-akzent
_SKALA_MIN, _SKALA_MAX = 0.5, 1.5
_LAENGE_MAX_PX = 120.0
_LINIE_MAX_PX = 12.0
_PSEUDO_SCHMAL_PX = 16.0
_ZEIT_MAX_S = 2.0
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
_ZAHL = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?P<einheit>px|%|s|ms)?")
_SEL_TEIL = re.compile(r"""
    (?P<verbinder>[ \t\n\r\f]*[>+~][ \t\n\r\f]*|[ \t\n\r\f]+)
  | (?P<klasse>\.[A-Za-z0-9_-]+)
  | (?P<element>[A-Za-z][A-Za-z0-9]*)
  | (?P<pseudo>::?[A-Za-z-]+)
""", re.X)
_VERBINDER = re.compile(r"[ \t\n\r\f]*[>+~][ \t\n\r\f]*|[ \t\n\r\f]+")
_SCHRITT_AUSWAHL = re.compile(r"from|to|100%|[1-9]?[0-9]%")
_ERSTER_SCHRITT = frozenset({"from", "0%"})
_KLASSE_IM_SELEKTOR = re.compile(r"\.([A-Za-z0-9_-]+)")
_ERSTE_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)", re.I)
_NUR_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)[ \t\n\r\f]*\)", re.I)
_EINFACHE_ZAHL = re.compile(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+")
_PX_ODER_NULL = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)px|0")
_INSET = re.compile(r"(?<![A-Za-z0-9-])inset(?![A-Za-z0-9-])", re.I)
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
    funktionen: list[str] = field(default_factory=list)
    woerter: list[str] = field(default_factory=list)
    sekunden: float = 0.0
    zeiten: list[str] = field(default_factory=list)
    laengen: int = 0
    oberste_zahlen: list[str] = field(default_factory=list)   # ohne Einheit, ausserhalb jeder Funktion
    oberste_kommas: int = 0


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
        if not kopf:
            blatt.fehler.append("Stilblatt: eine Regel hat keinen Selektor.")
            continue
        selektor = _kurz(kopf, 60)
        if "{" in rumpf:
            blatt.fehler.append(f"Regel {selektor}: verschachtelte Regeln sind nicht erlaubt.")
            continue
        angaben, satz = _angaben(rumpf, f"Regel {selektor}")
        blatt.fehler += satz
        selektoren = [s.strip(_LEER) for s in kopf.split(",")]
        pseudo = all(s.endswith(_PSEUDO_ELEMENTE) for s in selektoren)
        blatt.regeln.append(_Regel(selektor, selektoren, angaben, pseudo))
    return blatt, []


def _at_regel(kopf: str, rumpf: str, blatt: _Blatt) -> None:
    """Regel 3: nur @keyframes skill-<name> mit Schritten from, to und ganzen Prozent."""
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
            if not _SCHRITT_AUSWAHL.fullmatch(a):
                blatt.fehler.append(f"{ort}: Schritt „{_kurz(a)}“ ist nicht erlaubt, nur from, to und ganze Prozent "
                                    "von 0% bis 100% (ohne Komma und ohne führende Null).")
        angaben, satz = _angaben(schritt_rumpf, ort)
        blatt.fehler += satz
        schritte.append(_Schritt(auswahl, angaben))
    blatt.keyframes.append(_Keyframes(kf_name, schritte))


# --- Selektoren -----------------------------------------------------------------------------


def _selektor_pruefen(selektor: str) -> list[str]:
    """Regel 4 und die engeren Erlaubnisse fuer Selektoren."""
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
    inhalt_davor = False                          # eine Klasse des Inhalts vor dem letzten Teil
    for nr, teil in enumerate(teile):
        letzter = nr == len(teile) - 1
        klassen = [s[1:] for a, s in teil if a == "klasse"]
        elemente = [s for a, s in teil if a == "element"]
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
                    fehler.append(f"{ort}: .{name} gehört zum Rahmen der Marke und wird nicht gestaltet.")
                elif letzter and name in NUR_ALS_UMGEBUNG:
                    fehler.append(f"{ort}: .{name} darf nur als Umgebung davor stehen, nicht als letzter Teil "
                                  "(Rahmen der Szene oder Ebene über dem Inhalt).")
                elif not letzter and name not in NUR_ALS_UMGEBUNG:
                    inhalt_davor = True
            elif stueck in _PSEUDO_ELEMENTE:
                if not (letzter and pos == len(teil) - 1):
                    fehler.append(f"{ort}: {stueck} darf nur ganz am Ende stehen.")
            elif stueck not in _PSEUDO_KLASSEN:
                fehler.append(f"{ort}: {_kurz(stueck)} ist nicht erlaubt.")
        if not klassen and not elemente:
            fehler.append(f"{ort}: jeder Teil braucht ein Element oder eine Klasse.")
        if "img" in elemente and not klassen:
            fehler.append(f"{ort}: img braucht eine Klasse.")
        if letzter and not klassen and (not inhalt_davor or verbinder[-1:] in (["+"], ["~"])):
            fehler.append(f"{ort}: ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts und keinen "
                          "Verbinder + oder ~.")
    if not any(a == "klasse" for teil in teile for a, _ in teil):
        fehler.append(f"{ort}: braucht mindestens eine Klasse.")
    return fehler


def _letzter_teil_mit_klasse(selektor: str) -> bool:
    return "." in _VERBINDER.split(selektor)[-1]


# --- Werte ----------------------------------------------------------------------------------


def _wert_pruefen(name: str, wert: str, ort: str) -> tuple[list[str], _Befund]:
    """Regel 6 und die Masse; Folgerungen aus dem Befund trifft der Aufrufer."""
    fehler: list[str] = []
    befund = _Befund()
    stapel: list[str] = []
    erwarte_variable = False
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
        if art == "funktion":
            funktion = stueck[:-1].lower()
            if funktion not in _FUNKTIONEN:
                fehler.append(f"{ort}: Funktion {_kurz(funktion)}( ist nicht erlaubt.")
            elif funktion == "calc" and name != "animation-delay":
                fehler.append(f"{ort}: calc( ist nur in animation-delay erlaubt, nicht in {name}.")
            if funktion == "var" and "var" in stapel:
                fehler.append(f"{ort}: var( in der Ersatzangabe eines var( ist nicht erlaubt.")
            stapel.append(funktion)
            befund.funktionen.append(funktion)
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
            fehler += _zahl_pruefen(name, stueck, ort, stapel, befund)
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
        elif stueck in "+-" and stapel and stapel[-1] in _SKALIEREN:
            fehler.append(f"{ort}: ein Vorzeichen in scale ist nicht erlaubt.")
        elif stueck == "," and not stapel:
            befund.oberste_kommas += 1
    if stapel or erwarte_variable:
        fehler.append(f"{ort}: in {name} sind Klammer ( und ) nicht paarig.")
    if befund.sekunden > _ZEIT_MAX_S:
        stuecke = _kurz(" + ".join(befund.zeiten))
        fehler.append(f"{ort}: {name} nennt zusammen {befund.sekunden:g} Sekunden ({stuecke}), erlaubt sind "
                      f"höchstens {_ZEIT_MAX_S:g} Sekunden.")
    for gruppe, wort in ((_VERSCHIEBEN, "translate"), (_SKALIEREN, "scale")):
        if sum(f in gruppe for f in befund.funktionen) > 1:
            fehler.append(f"{ort}: {name} darf höchstens ein {wort} enthalten.")
    return fehler, befund


def _zahl_pruefen(name: str, stueck: str, ort: str, stapel: list[str], befund: _Befund) -> list[str]:
    m = _ZAHL.fullmatch(stueck.lower())
    if m is None:
        return [f"{ort}: Zahl {_kurz(stueck)} ist nicht erlaubt (Einheiten px % s ms oder keine)."]
    wert, einheit = float(m.group("wert")), m.group("einheit") or ""
    if einheit == "%":
        return [] if name == "border-radius" else [f"{ort}: {stueck} in {name}: Prozent nur in border-radius."]
    if einheit == "px":
        befund.laengen += 1
        grenze = _LINIE_MAX_PX if name in _LINIEN else _LAENGE_MAX_PX
        return [f"{ort}: {stueck} in {name} ist mehr als {grenze:g}px."] if wert > grenze else []
    if einheit in ("s", "ms"):
        befund.sekunden += wert / 1000 if einheit == "ms" else wert
        befund.zeiten.append(stueck)
        return []
    if stapel and stapel[-1] in _SKALIEREN and not _SKALA_MIN <= wert <= _SKALA_MAX:
        return [f"{ort}: scale {stueck} liegt nicht zwischen {_SKALA_MIN:g} und {_SKALA_MAX:g}."]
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
    """Die Farbe der Marke, auf die ein --skill-… zeigt; None, wenn der Wert nicht genau var(<Farbe>) ist."""
    m = _NUR_VARIABLE.fullmatch(wert.strip(_LEER))
    return m.group(1) if m and m.group(1) in _FARBVARIABLEN else None


def _angabe_pruefen(regel: _Regel, angabe: _Angabe, eigene: dict[str, list[str]]) -> list[str]:
    """Regeln 5 bis 7 und die engeren Erlaubnisse fuer eine Angabe einer Regel."""
    ort = f"Regel {regel.selektor}"
    name, wert = angabe.name, angabe.wert
    if name.startswith("--"):
        if not EIGENE_VARIABLE.fullmatch(name):
            return [f"{ort}: {_kurz(name)} darf nicht gesetzt werden, nur eigene Variablen --skill-…."]
        if _farbe_der_eigenen(wert) is None:
            return [f"{ort}: {name} darf nur genau var(<Farbe der Marke>) sein ({', '.join(_FARBVARIABLEN)})."]
        return []
    if name in _NUR_PSEUDO and not regel.pseudo:
        return [f"{ort}: {name} ist nur in Regeln erlaubt, deren Selektoren alle auf ::before oder ::after enden."]
    if name not in _EIGENSCHAFTEN and name not in _NUR_PSEUDO:
        return [f"{ort}: Eigenschaft {_kurz(name)} ist nicht erlaubt."]
    if name in _GENAU:
        if _GENAU[name].fullmatch(wert):
            return []
        return [f"{ort}: {name} darf nur {_GENAU_SATZ[name]} sein, nicht „{_kurz(wert)}“."]

    fehler, befund = _wert_pruefen(name, wert, ort)
    if fehler:
        return fehler
    # Variablen: in animation-delay einmal --d, sonst nur Farben
    if name == "animation-delay":
        fremd = [v for v in befund.variablen if v != "--d"]
        if len(befund.variablen) > 1:
            fehler.append(f"{ort}: animation-delay darf höchstens einmal var(--d) nennen.")
    elif name.startswith("animation") or name == "opacity":
        fremd = list(befund.variablen)
    else:
        fremd = [v for v in befund.variablen if v not in _FARBVARIABLEN and not EIGENE_VARIABLE.fullmatch(v)]
    fehler += [f"{ort}: var({v}) ist in {name} nicht erlaubt." for v in dict.fromkeys(fremd)]
    if name == "animation":
        fehler += [f"{ort}: die Wiederholungszahl {z} ist nicht erlaubt, nur 1." for z in befund.oberste_zahlen
                   if z != "1"]
    elif name == "opacity" and (not _EINFACHE_ZAHL.fullmatch(wert) or float(wert) > 1):
        fehler.append(f"{ort}: opacity darf nur eine Zahl von 0 bis 1 sein, nicht „{_kurz(wert)}“.")
    elif name == "color":
        fehler += _textfarbe_pruefen(regel, wert, eigene)
    elif name in _NUR_FARBE and not _NUR_VARIABLE.fullmatch(wert):
        fehler.append(f"{ort}: {name} darf nur genau eine Farbe var(<Farbe der Marke>) sein, nicht „{_kurz(wert)}“.")
    elif name in _WOERTER_JE:
        fehler += _form_pruefen(ort, name, befund)
    return fehler


def _form_pruefen(ort: str, name: str, befund: _Befund) -> list[str]:
    """Rahmen, Schatten und text-decoration: eine Ebene, eine Farbe, nur die passenden Woerter."""
    fehler = [f"{ort}: Wort {w} ist in {name} nicht erlaubt." for w in dict.fromkeys(befund.woerter)
              if w not in _WOERTER_JE[name]]
    if befund.oberste_kommas:
        fehler.append(f"{ort}: {name} hat genau eine Ebene, ohne Komma.")
    if len(befund.variablen) > 1:
        fehler.append(f"{ort}: {name} nennt höchstens eine Farbe.")
    if name == "text-decoration" and (befund.laengen or befund.oberste_zahlen):
        fehler.append(f"{ort}: text-decoration ohne Längen und Zahlen.")
    return fehler


def _textfarbe_pruefen(regel: _Regel, wert: str, eigene: dict[str, list[str]]) -> list[str]:
    ort = f"Regel {regel.selektor}"
    fehler: list[str] = []
    if not all(_letzter_teil_mit_klasse(s) for s in regel.selektoren):
        fehler.append(f"{ort}: color nur in einer Regel, deren letzter Teil eine Klasse trägt.")
    m = _NUR_VARIABLE.fullmatch(wert)
    variable = m.group(1) if m else ""
    if EIGENE_VARIABLE.fullmatch(variable):
        ziele = [_farbe_der_eigenen(w) for w in eigene.get(variable, [])]
        if not ziele:
            fehler.append(f"{ort}: color nutzt {variable}, das nirgends gesetzt wird.")
        elif any(z not in _TEXTFARBEN for z in ziele):
            fehler.append(f"{ort}: color nutzt {variable}, das nicht überall auf eine Textfarbe der Marke zeigt "
                          f"({', '.join(_TEXTFARBEN)}).")
    elif variable not in _TEXTFARBEN:
        fehler.append(f"{ort}: color darf nur genau var(<Textfarbe der Marke>) sein ({', '.join(_TEXTFARBEN)}), "
                      f"nicht „{_kurz(wert)}“.")
    return fehler


def _pseudo_masse(regel: _Regel) -> list[str]:
    """Ein Pseudo-Element mit position ist ein Balken oder Punkt mit festen Massen."""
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


def _keyframes_pruefen(kf: _Keyframes) -> list[str]:
    """Regel 3 (Eigenschaften); gleiche Masse in jedem Schritt; opacity weicht nur im ersten Schritt von 1 ab."""
    ort = f"@keyframes {kf.name}"
    fehler: list[str] = []
    for schritt in kf.schritte:
        erster = set(schritt.auswahl) <= _ERSTER_SCHRITT
        for angabe in schritt.angaben:
            if angabe.name not in _KEYFRAME_EIGENSCHAFTEN:
                fehler.append(f"{ort}: Eigenschaft {_kurz(angabe.name)} ist in Keyframes nicht erlaubt, nur opacity "
                              "und transform.")
                continue
            satz, befund = _wert_pruefen(angabe.name, angabe.wert, ort)
            satz += [f"{ort}: var({v}) ist in Keyframes nicht erlaubt." for v in befund.variablen]
            if angabe.name == "opacity" and not satz:
                if not _EINFACHE_ZAHL.fullmatch(angabe.wert) or float(angabe.wert) > 1:
                    satz.append(f"{ort}: opacity darf nur eine Zahl von 0 bis 1 sein.")
                elif float(angabe.wert) != 1 and not erster:
                    satz.append(f"{ort}: opacity darf nur im ersten Schritt (from oder 0%) von 1 abweichen, nicht in "
                                f"{_kurz(', '.join(schritt.auswahl))}.")
            fehler += satz
    return fehler


def stilblatt_pruefen(css: str) -> list[str]:
    """Fehlersaetze zu ``stilblatt.css``; ``[]`` heisst: darf in eine Folie. Wirft nie."""
    blatt, fehler = _zerlegen(css)
    if blatt is None:
        return fehler
    fehler = list(blatt.fehler)
    eigene = _eigene_werte(blatt)
    for regel in blatt.regeln:
        for selektor in regel.selektoren:
            fehler += _selektor_pruefen(selektor)
        for angabe in regel.angaben:
            fehler += _angabe_pruefen(regel, angabe, eigene)
        if regel.pseudo:
            fehler += _pseudo_masse(regel)
    for kf in blatt.keyframes:
        fehler += _keyframes_pruefen(kf)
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


def _paare(regel: _Regel) -> tuple[list[str], list[str]]:
    """(Vordergruende, Gruende) einer Regel als Variablennamen."""
    vorder = [m.group(1) for a in regel.angaben if a.name == "color" for m in [_ERSTE_VARIABLE.search(a.wert)] if m]
    gruende = [m.group(1) for a in regel.angaben
               if a.name in ("background", "background-color") or (a.name == "box-shadow" and _INSET.search(a.wert))
               for m in [_ERSTE_VARIABLE.search(a.wert)] if m]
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
