"""Pruefung von ``stilblatt.css`` eines Video-Skills ohne Modell: Erlaubnisliste und Kontrast.

Das Stilblatt schreibt spaeter ein Modell, nachdem es ein fremdes Video gesehen hat; es ist deshalb fremde Eingabe.
Diese Pruefung ist das erste Tor: Es darf nie etwas laden, die Marke nicht umgestalten (Farbe, Schrift, Logo) und
Text nicht verbergen oder unlesbar machen. Entscheidung F6: das Stilblatt setzt keine Farbe, keine Schrift und kein
Logo selbst, es verweist nur auf Variablen; Groessen bleiben bei der Werkbank. Zerlegt wird mit einem eigenen kleinen
Zerleger aus der Standardbibliothek; was er nicht sicher versteht, lehnt er ab. Wo eine Luecke durch Rechnen oder
durch Weglassen zu schliessen war, ist das Mittel weggelassen (Entscheidung der Koordination); was nur das fertige
Bild beurteilen kann, prueft das zweite Tor auf den Probe-Folien.

Regeln 1-7 des Bauplans, dazu engere Erlaubnisse aus Selbstpruefung und Review:

- Selektoren: jeder Teil hat ein Element oder eine Klasse, ``img`` nur mit Klasse; Verbinder nur Leerraum und ``>``;
  Pseudoklassen nur ``:first-child`` und ``:last-child``, keine Pseudo-Elemente. ``_MARKEN_RAHMEN`` steht nirgends,
  ``NUR_ALS_UMGEBUNG`` nur vor dem letzten Teil; ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts.
- Farben nur als genau ``var(--x)`` ohne Ersatzwert: Text und Gruende (``background``) aus ``_HEX_FARBEN``,
  Rahmenfarben und Unterstreichung aus ``_FARBVARIABLEN``; ``color`` nur an einem letzten Teil mit Klasse;
  ``--skill-…`` zeigt auf eine Farbe. Keine Schatten, keine Rahmenbreite (``border-style`` nur ``none``), keine Schrift.
- Masse: px hoechstens ``_LAENGE_MAX_PX``, Prozent nur in ``border-radius``; ``text-decoration`` ohne Laengen; nie
  ein Komma auf oberster Ebene (also auch keine Liste von Animationen); kein ``calc(``.
- Keine Ausrichtung (``text-align``, ``justify-content``, ``align-items``): kein erlaubtes Stilblatt verschiebt Text
  in Ruhe. Wohin er dann rueckte (unter die Karte "Mehr dazu", unter das Logo), zeigt keine Probe-Folie.
- Bewegung: ``@keyframes skill-…`` mit genau einem Schritt ``from`` (oder ``0%``), darin nur ``opacity`` und ein
  ``transform`` aus hoechstens einem translate und einem scale; das Ende ist immer der normale Zustand. Der Anfang
  ist unsichtbar: jeder Block traegt in ``from`` genau ein ``opacity`` mit dem Wert 0, denn ein Element, das auf
  seinen Takt wartet, zeigt den Anfang (Regel N). Diesen Anfang haelt das Element nur mit der Fuelle ``both`` oder
  ``backwards``: ``animation-fill-mode`` nur diese beiden, die Kurzform ``animation`` (ausser genau ``none``) nennt
  genau eines davon, und eine Regel, die ``animation-name`` auf ``skill-…`` setzt, setzt selbst die Fuelle (Regel O).
  Einmal, vorwaerts, benannte Kurven. Zeiten nur im Takt der Werkbank, denn das Messskript sieht keine Zeit: Dauer eine
  Zahl in ``s`` oder ``ms`` bis ``_DAUER_MAX_S`` (die Einblendung ``.rein``), ohne ``var(``, und eine Regel, die
  ``animation-name`` auf ``skill-…`` setzt, setzt selbst auch die Dauer (Regel Q; sonst gaelte die einer Regel der
  Werkbank, ``.marke`` dauert laenger); Verzoegerung ``0s``,
  ``0ms`` oder, nur in ``animation-delay``, genau ``var(--d)`` oder ``var(--d, 0s)``. In der Kurzform
  ``animation`` hoechstens zwei Zeiten (Dauer, dann Verzoegerung) und keine Variable.
- Kontrast: alle Farben einer Regel gegen alle ihre Gruende; setzt eine Regel einen
  Grund, muessen auch die Textfarben der Werkbank darauf lesbar sein; ``_AKZENT_FLAECHEN`` stehen auf ``--akzent``
  und tragen Text in ``--auf-akzent``. Eine Farbe, die nicht sicher ``#RRGGBB`` ist, gilt als durchgefallen.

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
_SEITEN = ("top", "right", "bottom", "left")
_GRUENDE = frozenset({"background", "background-color"})
_FARBE_GENAU = frozenset({"color", "background", "background-color", "border-color", "text-decoration-color",
                          *(f"border-{s}-color" for s in _SEITEN)})
_FARB_EIGENSCHAFTEN = _FARBE_GENAU | {"text-decoration"}
_EIGENSCHAFTEN = frozenset({
    "border-style", "border-radius", "font-style", "animation",
    *_FARB_EIGENSCHAFTEN,
    *(f"animation-{t}" for t in ("name", "duration", "delay", "timing-function", "fill-mode")),
})
_FUNKTIONEN = frozenset("var translate translatex translatey scale scalex scaley".split())
_VERSCHIEBEN = frozenset({"translate", "translatex", "translatey"})
_SKALIEREN = frozenset({"scale", "scalex", "scaley"})
_WOERTER = frozenset("""
    none solid dashed dotted double normal italic underline ease ease-in ease-out ease-in-out linear both forwards
    backwards
""".split())
# Woerter je Eigenschaft, wo die allgemeine Liste zu weit waere
_WOERTER_JE = {"border-style": frozenset({"none"}),
               "text-decoration": frozenset({"underline", "none", "solid", "dashed", "dotted", "double"})}
_EIGENER_NAME = re.compile(r"skill-[a-z0-9-]{1,30}")
# Regel O: nur diese Fuellen halten den Schritt from, solange ein Element auf seinen Takt wartet
_HALTENDE_FUELLE = frozenset({"both", "backwards"})
_FUELLE_WOERTER = frozenset({"both", "backwards", "forwards", "none"})
_FUELLE_GRUND = ("Ein Element, das auf seinen Takt wartet, muss den unsichtbaren Anfang halten; das tun nur both und "
                 "backwards.")

_MARKEN_RAHMEN = frozenset({"kopfzeile", "firma", "blende", "ein", "aus"})
_FARBVARIABLEN = MARKEN_VARIABLEN[:8]
_HEX_FARBEN = MARKEN_VARIABLEN[:6]                              # die Farben, die die Werkbank als #RRGGBB setzt
_WERKBANK_TEXTFARBEN = ("--text", "--leise", "--akzent-text")   # Farben, die die Werkbank selbst Text gibt
_AKZENT_FLAECHEN = frozenset({"deko", "nummer"})                # v2: Grund --akzent, Text --auf-akzent
_SKALA_MIN, _SKALA_MAX = 0.5, 1.5
_LAENGE_MAX_PX = 120.0
_DAUER_MAX_S = 0.4                       # .rein der Werkbank: animation: rein .4s (vorlagen/stil.css, Zeile 13)
_KURZ = 40

_WERT_TEIL = re.compile(r"""
    (?P<leer>[ \t\n\r\f]+)
  | (?P<funktion>[A-Za-z][A-Za-z0-9-]*\()
  | (?P<variable>--[A-Za-z0-9_-]*)
  | (?P<zahl>(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)[A-Za-z0-9%.]*)
  | (?P<wort>[A-Za-z][A-Za-z0-9-]*)
  | (?P<zeichen>[(),/*+-])
""", re.X)
_ZAHL = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?P<einheit>px|%|s|ms)?")
_SEL_TEIL = re.compile(r"""
    (?P<verbinder>[ \t\n\r\f]*>[ \t\n\r\f]*|[ \t\n\r\f]+)
  | (?P<klasse>\.[A-Za-z0-9_-]+)
  | (?P<element>[A-Za-z][A-Za-z0-9]*)
  | (?P<pseudo>::?[A-Za-z-]+)
""", re.X)
_VERBINDER = re.compile(r"[ \t\n\r\f]*>[ \t\n\r\f]*|[ \t\n\r\f]+")
_ERSTER_SCHRITT = ("from", "0%")
_KLASSE_IM_SELEKTOR = re.compile(r"\.([A-Za-z0-9_-]+)")
_ERSTE_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)", re.I)
_NUR_VARIABLE = re.compile(r"var\([ \t\n\r\f]*(--[A-Za-z0-9_-]+)[ \t\n\r\f]*\)", re.I)
_EINFACHE_ZAHL = re.compile(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+")
_DAUER = re.compile(r"(?P<wert>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?P<einheit>s|ms)")
# Verzoegerung: null, oder genau der Takt, den die Werkbank je Element setzt (--d), hoechstens mit Ersatz 0s
_VERZOEGERUNG = re.compile(r"0s|0ms")
_VERZOEGERUNG_TAKT = re.compile(r"var\([ \t\n\r\f]*--d[ \t\n\r\f]*(?:,[ \t\n\r\f]*0s[ \t\n\r\f]*)?\)")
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


@dataclass
class _Keyframes:                     # genau ein Schritt from (oder 0%)
    name: str
    angaben: list[_Angabe]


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
    zeiten: list[str] = field(default_factory=list)           # Zahlen mit s oder ms, wie geschrieben
    laengen: int = 0
    oberste_zahlen: list[str] = field(default_factory=list)   # ohne Einheit, ausserhalb jeder Funktion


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
        blatt.regeln.append(_Regel(selektor, [s.strip(_LEER) for s in kopf.split(",")], angaben))
    return blatt, []


def _at_regel(kopf: str, rumpf: str, blatt: _Blatt) -> None:
    """Regel 3: nur @keyframes skill-<name> mit genau einem Schritt from (oder 0%)."""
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
    if len(bloecke) != 1 or bloecke[0][0] not in _ERSTER_SCHRITT:
        schritte = ", ".join(k for k, _ in bloecke) or "keiner"
        blatt.fehler.append(f"{ort}: erlaubt ist genau ein Schritt from (oder 0%), hier: „{_kurz(schritte)}“. "
                            "Das Ende ist immer der normale Zustand.")
        return
    angaben, satz = _angaben(bloecke[0][1], ort)
    blatt.fehler += satz
    blatt.keyframes.append(_Keyframes(kf_name, angaben))


# --- Selektoren -----------------------------------------------------------------------------


def _selektor_pruefen(selektor: str) -> list[str]:
    """Regel 4 und die engeren Erlaubnisse fuer Selektoren."""
    ort = f"Selektor {_kurz(selektor, 60)}"
    if not selektor:
        return [f"{ort}: ist leer."]
    teile: list[list[tuple[str, str]]] = [[]]
    i = 0
    while i < len(selektor):
        m = _SEL_TEIL.match(selektor, i)
        if m is None:
            return [f"{ort}: Zeichen „{_kurz(selektor[i])}“ ist nicht erlaubt (Verbinder nur Leerraum und >)."]
        art, stueck = m.lastgroup or "", m.group()
        if art == "verbinder":
            if not teile[-1]:
                return [f"{ort}: ein Verbinder steht ohne Teil davor."]
            teile.append([])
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
            elif stueck not in _PSEUDO_KLASSEN:
                fehler.append(f"{ort}: {_kurz(stueck)} ist nicht erlaubt (nur :first-child und :last-child).")
        if not klassen and not elemente:
            fehler.append(f"{ort}: jeder Teil braucht ein Element oder eine Klasse.")
        if "img" in elemente and not klassen:
            fehler.append(f"{ort}: img braucht eine Klasse.")
        if letzter and not klassen and not inhalt_davor:
            fehler.append(f"{ort}: ein letzter Teil ohne Klasse braucht davor eine Klasse des Inhalts.")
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
            fehler.append(f"{ort}: {name} hat genau einen Wert, ohne Komma (keine Liste, keine zweite Ebene).")
        elif stueck == "," and stapel[-1] == "var" and name != "animation-delay":
            fehler.append(f"{ort}: ein Ersatzwert in var( ist in {name} nicht erlaubt.")
    if stapel or erwarte_variable:
        fehler.append(f"{ort}: in {name} sind Klammer ( und ) nicht paarig.")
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
        return [f"{ort}: {stueck} in {name} ist mehr als {_LAENGE_MAX_PX:g}px."] if wert > _LAENGE_MAX_PX else []
    if einheit in ("s", "ms"):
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
    if name not in _EIGENSCHAFTEN:
        return [f"{ort}: Eigenschaft {_kurz(name)} ist nicht erlaubt."]

    fehler, befund = _wert_pruefen(name, wert, ort)
    if fehler:
        return fehler
    if name == "animation-duration":
        fehler += _dauer_pruefen(ort, name, wert)
    elif name == "animation-delay":
        fehler += _verzoegerung_pruefen(ort, name, wert)
    elif name in _FARB_EIGENSCHAFTEN:
        fehler += _farben_pruefen(regel, name, wert, befund, eigene)
    elif befund.variablen:
        fehler.append(f"{ort}: var( ist in {name} nicht erlaubt.")
    if name == "animation":
        fehler += [f"{ort}: die Wiederholungszahl {z} ist nicht erlaubt, nur 1." for z in befund.oberste_zahlen
                   if z != "1"]
        fehler += _kurzform_zeiten_pruefen(ort, befund.zeiten)
        if wert.lower() != "none":
            fuelle = [w for w in befund.woerter if w in _FUELLE_WOERTER]
            if len(fuelle) != 1 or fuelle[0] not in _HALTENDE_FUELLE:
                fehler.append(_fuelle_satz(ort, name, ", ".join(fuelle) or "keine"))
    elif name == "animation-fill-mode" and wert.lower() not in _HALTENDE_FUELLE:
        fehler.append(_fuelle_satz(ort, name, wert))
    elif name in _WOERTER_JE:
        fehler += [f"{ort}: Wort {w} ist in {name} nicht erlaubt." for w in dict.fromkeys(befund.woerter)
                   if w not in _WOERTER_JE[name]]
        if name == "text-decoration" and (befund.laengen or befund.oberste_zahlen):
            fehler.append(f"{ort}: text-decoration ohne Längen und Zahlen.")
    return fehler


def _fuelle_satz(ort: str, name: str, gefunden: str) -> str:
    """Regel O1 und O2: die Fuelle ist genau both oder backwards."""
    return f"{ort}: {name} braucht als Fülle genau both oder backwards, hier: „{_kurz(gefunden)}“. {_FUELLE_GRUND}"


def _fuelle_der_regel_pruefen(regel: _Regel) -> list[str]:
    """Regel O3: nennt animation-name zuletzt eine Einblendung skill-…, setzt dieselbe Regel die Fuelle selbst.

    Angaben gelten der Reihe nach wie im Browser: die Kurzform setzt Name und Fuelle neu (genau ``none`` beides auf
    none). Eine falsche Fuelle meldet schon O1 oder O2; hier zaehlt nur, ob ueberhaupt eine gesetzt ist. Eine Fuelle
    in einer anderen Regel desselben Selektors zaehlt nicht.
    """
    name_offen = False
    fuelle: str | None = None
    for angabe in regel.angaben:
        wert = angabe.wert.lower()
        if angabe.name == "animation-name":
            name_offen = bool(_EIGENER_NAME.fullmatch(wert))
        elif angabe.name == "animation-fill-mode":
            fuelle = wert
        elif angabe.name == "animation":
            name_offen = False
            fuelle = next((w for w in re.split(f"[{_LEER}]+", wert) if w in _HALTENDE_FUELLE | {"forwards"}), None)
    if not name_offen or fuelle is not None:
        return []
    return [f"Regel {regel.selektor}: animation-name nennt eine Einblendung, aber die Regel setzt selbst keine Fülle "
            "(animation-fill-mode both oder backwards, oder die Kurzform mit both oder backwards) nach dem letzten "
            "animation: none. Ohne sie gälte none, und ein Element, das auf seinen Takt wartet, zeigte nicht den "
            "unsichtbaren Anfang."]


def _dauer_der_regel_pruefen(regel: _Regel) -> list[str]:
    """Regel Q: nennt animation-name zuletzt eine Einblendung skill-…, setzt dieselbe Regel auch die Dauer.

    Sonst gaelte die Dauer einer Regel der Werkbank fuer dasselbe Element (``.marke`` dauert 0,7 s), und die Grenze
    ``_DAUER_MAX_S`` haelte nicht. Als gesetzt zaehlt ``animation-duration`` (vor oder nach dem Namen; ihren Wert
    prueft ``_dauer_pruefen``) und jede Kurzform ``animation``, denn sie setzt die Dauer neu (ohne Zeit auf 0s). Eine
    Dauer in einer anderen Regel desselben Selektors zaehlt nicht.
    """
    name_offen = False
    dauer = False
    for angabe in regel.angaben:
        if angabe.name == "animation-name":
            name_offen = bool(_EIGENER_NAME.fullmatch(angabe.wert.lower()))
        elif angabe.name in ("animation-duration", "animation"):
            dauer = True
            if angabe.name == "animation":
                name_offen = False
    if not name_offen or dauer:
        return []
    return [f"Regel {regel.selektor}: animation-name nennt eine Einblendung, aber die Regel setzt selbst keine Dauer "
            f"(animation-duration bis {_DAUER_MAX_S:g} s oder die Kurzform animation). Ohne sie gälte die Dauer "
            "einer Regel der Werkbank, und die Einblendung dauerte länger als erlaubt."]


def _farben_pruefen(regel: _Regel, name: str, wert: str, befund: _Befund, eigene: dict[str, list[str]]) -> list[str]:
    """Farben nur als var(): Text und Gruende aus _HEX_FARBEN, Linien aus _FARBVARIABLEN, --skill eine Stufe."""
    ort = f"Regel {regel.selektor}"
    if name in _FARBE_GENAU and not _NUR_VARIABLE.fullmatch(wert):
        return [f"{ort}: {name} darf nur genau var(<Farbe der Marke>) sein, nicht „{_kurz(wert)}“."]
    fehler: list[str] = []
    if len(befund.variablen) > 1:
        fehler.append(f"{ort}: {name} nennt höchstens eine Farbe.")
    if name == "color" and not all(_letzter_teil_mit_klasse(s) for s in regel.selektoren):
        fehler.append(f"{ort}: color nur in einer Regel, deren letzter Teil eine Klasse trägt.")
    erlaubt = _HEX_FARBEN if name in _GRUENDE or name == "color" else _FARBVARIABLEN
    for v in befund.variablen:
        ziele = [_farbe_der_eigenen(w) for w in eigene.get(v, [])] if EIGENE_VARIABLE.fullmatch(v) else [v]
        if not ziele:
            fehler.append(f"{ort}: {name} nutzt {v}, das nirgends gesetzt wird.")
        elif any(z not in erlaubt for z in ziele):
            fehler.append(f"{ort}: {name} darf nur auf {', '.join(erlaubt)} zeigen, {v} tut das nicht überall.")
    return fehler


def _keyframes_pruefen(kf: _Keyframes) -> list[str]:
    """Regel 3 und Regel N: im Schritt from nur opacity und transform, ohne Variablen; opacity genau einmal und
    mit dem Wert 0, denn ein Element, das auf seinen Takt wartet, zeigt diesen Anfang. Wie lange der Block laeuft,
    steht nicht hier: die Dauer setzt die Regel, die ihn nennt (``_dauer_pruefen``, Regel Q in
    ``_dauer_der_regel_pruefen``)."""
    ort = f"@keyframes {kf.name}"
    fehler: list[str] = []
    for angabe in kf.angaben:
        if angabe.name not in ("opacity", "transform"):
            fehler.append(f"{ort}: Eigenschaft {_kurz(angabe.name)} ist in Keyframes nicht erlaubt, nur opacity "
                          "und transform.")
            continue
        satz, befund = _wert_pruefen(angabe.name, angabe.wert, ort)
        satz += [f"{ort}: var({v}) ist in Keyframes nicht erlaubt." for v in befund.variablen]
        if angabe.name == "opacity" and not satz and (not _EINFACHE_ZAHL.fullmatch(angabe.wert)
                                                      or float(angabe.wert) > 1):
            satz.append(f"{ort}: opacity darf nur eine Zahl von 0 bis 1 sein.")
        elif angabe.name == "transform" and not satz and (befund.woerter or befund.oberste_zahlen):
            satz.append(f"{ort}: transform enthält nur translate und scale.")
        fehler += satz
    deckkraft = [a.wert for a in kf.angaben if a.name.lower() == "opacity"]
    if len(deckkraft) != 1 or not _EINFACHE_ZAHL.fullmatch(deckkraft[0]) or float(deckkraft[0]) != 0:
        fehler.append(f"{ort}: der Schritt from (oder 0%) braucht genau ein opacity mit dem Wert 0. Solange ein "
                      "Element auf seinen Takt wartet, zeigt es diesen Anfangszustand; er muss unsichtbar sein.")
    return fehler


def _dauer_pruefen(ort: str, name: str, wert: str) -> list[str]:
    """Dauer (animation-duration, erste Zeit der Kurzform): genau eine Zahl in s oder ms bis _DAUER_MAX_S."""
    m = _DAUER.fullmatch(wert)
    if m and float(m.group("wert")) / (1000 if m.group("einheit") == "ms" else 1) <= _DAUER_MAX_S:
        return []
    return [f"{ort}: {name} hat die Dauer „{_kurz(wert)}“; erlaubt ist nur eine Zahl in s oder ms bis "
            f"{_DAUER_MAX_S:g} s (die Einblendung .rein der Werkbank), ohne var( und calc(."]


def _verzoegerung_pruefen(ort: str, name: str, wert: str) -> list[str]:
    """Verzoegerung: 0s oder 0ms; in animation-delay auch genau var(--d) oder var(--d, 0s)."""
    if _VERZOEGERUNG.fullmatch(wert) or (name == "animation-delay" and _VERZOEGERUNG_TAKT.fullmatch(wert)):
        return []
    return [f"{ort}: {name} hat die Verzögerung „{_kurz(wert)}“; erlaubt sind nur 0s und 0ms, in animation-delay "
            "auch genau var(--d) oder var(--d, 0s) (der Takt der Werkbank)."]


def _kurzform_zeiten_pruefen(ort: str, zeiten: list[str]) -> list[str]:
    """Zeiten der Kurzform animation: hoechstens zwei, die erste ist die Dauer, die zweite die Verzoegerung."""
    if len(zeiten) > 2:
        return [f"{ort}: animation nennt {len(zeiten)} Zeiten („{_kurz(' '.join(zeiten))}“), erlaubt sind "
                "höchstens zwei: die Dauer, dann die Verzögerung."]
    fehler = _dauer_pruefen(ort, "animation", zeiten[0]) if zeiten else []
    if len(zeiten) == 2:
        fehler += _verzoegerung_pruefen(ort, "animation", zeiten[1])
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
        fehler += _fuelle_der_regel_pruefen(regel)
        fehler += _dauer_der_regel_pruefen(regel)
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
    gruende = [m.group(1) for a in regel.angaben if a.name in _GRUENDE for m in [_ERSTE_VARIABLE.search(a.wert)] if m]
    auf_akzent = any(k in _AKZENT_FLAECHEN for s in regel.selektoren for k in _KLASSE_IM_SELEKTOR.findall(s))
    if gruende:
        werkbank = list(_WERKBANK_TEXTFARBEN) + (["--auf-akzent"] if auf_akzent else [])
        return list(dict.fromkeys(vorder + werkbank)), list(dict.fromkeys(gruende))
    return vorder, ([("--akzent" if auf_akzent else "--grund")] if vorder else [])


def kontrast_pruefen(css: str, aussehen: dict) -> list[str]:
    """Kontrast je Regel auf hellem und dunklem Grund, mit dem Akzent des Skills und der Vorgabe der Werkbank.

    Eine Farbe oder ein Grund, der sich nicht sicher zu ``#RRGGBB`` aufloest (unbekannt, nicht gesetzt, mit
    Durchsicht wie ``--linie``), ist ein Fehlersatz. Ein Blatt, das schon an Regel 1 oder 2 scheitert, ergibt ``[]``:
    das meldet ``stilblatt_pruefen``. Wirft nie bei kaputter Eingabe."""
    blatt, _ = _zerlegen(css)
    if blatt is None:
        return []
    akzent = aussehen.get("akzent") if isinstance(aussehen, dict) else None
    akzent = akzent.get("wert") if isinstance(akzent, dict) else None
    akzente = [a for a in dict.fromkeys((akzent, video_slides.VORGABE_AKZENT))
               if isinstance(a, str) and _HEX.fullmatch(a)]
    eigene = {name: [z or "" for w in werte for z in [_farbe_der_eigenen(w)]]
              for name, werte in _eigene_werte(blatt).items()}

    fehler: list[str] = []
    for regel in blatt.regeln:
        vorder, gruende = _paare(regel)
        for grund_art in ("dunkel", "hell"):
            for akz in akzente:
                werte = farbwerte(grund_art, akz)
                hex_je: dict[str, list[str]] = {}
                for n in dict.fromkeys(vorder + gruende):
                    ziele = eigene.get(n, []) if EIGENE_VARIABLE.fullmatch(n) else [n]
                    hex_je[n] = [werte.get(z, "") for z in ziele]
                    if not ziele or not all(_HEX.fullmatch(h) for h in hex_je[n]):
                        fehler.append(f"Regel {regel.selektor}: Farbe var({n}) ist nicht sicher als #RRGGBB "
                                      "bestimmbar, das zählt als zu wenig Kontrast.")
                paare = [(a, b) for v in vorder for g in gruende for a in hex_je[v] for b in hex_je[g]
                         if _HEX.fullmatch(a) and _HEX.fullmatch(b)]
                kleinster = min((kontrast(a, b) for a, b in paare), default=KONTRAST_MIN)
                if kleinster < KONTRAST_MIN:
                    wort = "hellem" if grund_art == "hell" else "dunklem"
                    fehler.append(f"Regel {regel.selektor}: Kontrast {kleinster:.1f} auf {wort} Grund mit Akzent "
                                  f"{akz}, mindestens {KONTRAST_MIN}.")
    return list(dict.fromkeys(fehler))
