"""Der Bildfilm der Video-Regie: ein Film aus Bildern mit Einblendungen, neben dem Folienfilm die zweite Machart.

Hier stehen die Grenzen beider Macharten, damit jede Pruefung sie an einer Stelle nachschlaegt. Die Minuten gehoeren
zum Auftrag und kommen aus ``lauf``; ``lauf`` importiert dieses Modul nicht.

Dazu der Bildplan, den jede Szene des Bildfilms statt Folien traegt: ein Motiv (ein Bild aus dem Bestand oder, wenn
der Lauf bestellen kann, ein Text), eine Bewegung und hoechstens eine Einblendung. ``bezug_auf_szene`` nennt eine
fruehere Szene, deren Bild abgewandelt wird oder mit dem ein Bildpaar beginnt. Dieses Modul liest und prueft ihn, sagt,
wann welche Stufe der Einblendung und des Bildpaars beginnt, und haelt die Regeltexte fuer das Modell. Rein: keine
Datei, keine Uhr.
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from spaces.marketing.claw import video_saetze, video_texte

# Die Namen mit _ sind privat in mischung: Ein Motiv als Text folgt denselben Regeln wie im Folienfilm
from . import mischung

# _einzeilig ist privat in lauf.py; was als Steuerzeichen gilt, ist so ueberall gleich
from .lauf import MINUTEN_BILD, MINUTEN_MAX, MINUTEN_MIN, _einzeilig


@dataclass(frozen=True)
class Grenzen:
    """Was eine Machart erlaubt, Spannen immer mit beiden Enden. ``woerter`` und ``saetze`` gelten je Szene;
    ``flaeche`` ist das Wort fuer das, was Text ins Bild bringt."""

    minuten: tuple[int, int]
    szenen: tuple[int, int]
    woerter: tuple[int, int]
    saetze: tuple[int, int]
    bildarten: tuple[str, ...]
    flaeche: str


FOLIEN = Grenzen((MINUTEN_MIN, MINUTEN_MAX), (video_texte.SZENEN_MIN, video_texte.SZENEN_MAX),
                 (video_texte.WOERTER_MIN, video_texte.WOERTER_MAX), (video_texte.SAETZE_MIN, video_texte.SAETZE_MAX),
                 video_texte.BILDARTEN, "Folie")
BILD = Grenzen(MINUTEN_BILD, (6, 12), (25, 80), (2, 8), ("bild",), "Einblendung")
_JE_MACHART = {"folien": FOLIEN, "bild": BILD}


def grenzen(machart: str) -> Grenzen:
    """Die Grenzen einer Machart aus ``lauf.MACHARTEN``."""
    return _JE_MACHART[machart]


BEWEGUNGEN = ("zoom", "bildpaar")
SPAETER = {"clip": 4}                       # kennt der Entwurf schon, gibt es aber erst ab dieser Stufe des Ausbaus
PAAR_FORMEN = ("erscheinen", "ausbreiten")
STELLEN = (1, 6)
FOLGEN = ("staerke", "links", "oben")
RICHTUNGEN = ("links", "rechts", "oben", "unten")
VON = ("punkt", *RICHTUNGEN)
EINBLENDUNGEN = ("titel", "wortreihe", "tafel")
TITEL_MAX, UNTERZEILE_MAX, WORT_MAX, UEBERSCHRIFT_MAX, PUNKT_MAX = 60, 90, 24, 40, 60
WOERTER_REIHE = (2, 4)
PUNKTE_MAX = 3
_ZIEL_WOERTER = (30, 70)                    # mit Abstand zu BILD.woerter: ein paar Woerter daneben schaden nicht
ZIEL_ANTEIL_MAX = 1.2                       # hoechstens so viel vom Ziel, sonst wird der Film laenger als bestellt

TITEL_AB_S, TITEL_BIS_S = 0.4, 3.0          # so lange steht der Titel mindestens, auch bei kurzem erstem Satz
SCHLUSS_S = 0.4                             # so viel vor dem Ende der Szene geht jede Einblendung
REIHE_SCHLUSS_S = 1.0                       # so viel davor wird das letzte Wort hell, wenn sich die Reihe verteilt
STUFE_MIN_S = 0.2                           # kuerzer ist eine Stufe nur ein Flackern
PAAR_SCHLUSS_S = 1.2                        # so viel vor dem Ende geht das Bildpaar ganz in sein zweites Bild ueber

_FELDER = {"titel": ("titel", "unterzeile"), "wortreihe": ("ab_satz", "woerter"),
           "tafel": ("ab_satz", "ueberschrift", "punkte")}
_PAAR_FELDER = {"erscheinen": ("ab_satz", "stellen", "folge"), "ausbreiten": ("ab_satz", "von", "dann", "licht")}


# --- Texte fuer das Modell -----------------------------------------------------------------------------------------

KONZEPT_FORM = """{"thema": "3 bis 300 Zeichen", "hook": "ein Satz", "kernaussage": "ein bis zwei Sätze",
 "stufen": [{"name": "Einstieg", "szenen": [{"kurz": "worum es in der Szene geht, höchstens 300 Zeichen",
  "notiz": "freiwillig: was gesagt und gezeigt wird"}]}],
 "abschluss": "womit das Video endet"}"""

_MOTIV_BESTAND = '{"bestand": "name eines Bildes aus regeln.bestand"}'
_MOTIV_TEXT = f'{{"text": "englisch, eine Zeile, {mischung.MOTIV_MIN} bis {mischung.MOTIV_MAX} Zeichen"}}'
_BELEG = '{"aussage": "Satz aus der Quelle, mit ihrer Zahl", "quelle": "Dokumentname oder auftrag"}'
SZENEN_FORM = f"""{{"szenen": [{{"nr": 2, "sprechtext": "{BILD.saetze[0]} bis {BILD.saetze[1]} Sätze, \
{BILD.woerter[0]} bis {BILD.woerter[1]} Wörter",
 "bildplan": {{"motiv": {_MOTIV_BESTAND}, "bewegung": "{'|'.join(BEWEGUNGEN)}", \
"einblendung": null}},
 "belege": [{_BELEG}],
 "ohne_sachaussage": false, "aendert_text": true}}]}}
einblendung ist null oder genau eines von diesen:
{{"art": "titel", "titel": "1 bis {TITEL_MAX} Zeichen", "unterzeile": "freiwillig, höchstens {UNTERZEILE_MAX} Zeichen"}}
{{"art": "wortreihe", "ab_satz": 0, "woerter": ["{WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Einträge", \
"je 1 bis {WORT_MAX} Zeichen"]}}
{{"art": "tafel", "ab_satz": 0, "ueberschrift": "1 bis {UEBERSCHRIFT_MAX} Zeichen", "punkte": \
["1 bis {PUNKTE_MAX} Einträge", "je 1 bis {PUNKT_MAX} Zeichen"]}}
Bei bewegung bildpaar stehen im bildplan auch bezug_auf_szene, die Nummer einer früheren Szene als ganze Zahl, und \
paar, genau eines von diesen:
{{"form": "erscheinen", "ab_satz": 0, "stellen": 3, "folge": "{'|'.join(FOLGEN)}"}}
{{"form": "ausbreiten", "ab_satz": 0, "von": "{'|'.join(VON)}", "dann": "freiwillig, nur bei von punkt: \
{'|'.join(RICHTUNGEN)}", "licht": true}}"""
# Fuer einen Lauf mit Fachquellen: Ein Beleg nennt nur die Nummer seiner Aussage
SZENEN_FORM_LISTE = SZENEN_FORM.replace(_BELEG, '{"nr": 3}')


def szenen_form(mit_liste: bool, *, bestellen: bool = False, bestand: bool = True) -> str:
    """Die Form einer Szene fuer diesen Lauf. ``mit_liste``: Belege nennen nur eine Nummer. ``bestellen``: Ein Motiv
    darf ein Text sein, ohne ``bestand`` ist es immer einer."""
    form = SZENEN_FORM_LISTE if mit_liste else SZENEN_FORM
    if not bestellen:
        return form
    form += "\nIst motiv ein text, darf bezug_auf_szene auch bei bewegung zoom stehen."
    if not bestand:
        return form.replace(_MOTIV_BESTAND, _MOTIV_TEXT)
    return f"{form}\nStatt bestand geht als motiv auch text: {_MOTIV_TEXT}"


# ``gliederung_lesen`` verlangt eine Bildart; im Bildfilm setzt sie das Programm
GLIEDERUNG_FORM = video_texte.GLIEDERUNG_FORM.replace(f'"bildart": "{"|".join(video_texte.BILDARTEN)}", ', "")

UMFANG = (f"{BILD.szenen[0]} bis {BILD.szenen[1]} Szenen über alle Stufen. Jede Szene der Gliederung schreibst du "
          "genau einmal, keine kommt dazu.")
WERKBUCH_ZUSATZ = ("Einträge zu Folien, Vorlagen und Bildarten stammen aus Folienfilmen und gelten in diesem Bildfilm "
                   "nicht.")

# Steht vor der Schreibvorgabe. Sie ist fuer den Folienfilm geschrieben und redet von Folien, Bildarten und Laengen.
SCHREIBVORGABE_VORWEG = (
    "Aus dieser Schreibvorgabe gilt hier, was sie zu Erzählweise, Aufbau und Sprache sagt. Sie ist für Videos aus "
    "Folien geschrieben: Was darin zu Folien, Vorlagen, Agenda, Bildarten, Sprecher im Bild, Bildschritten, Übergängen "
    "und Längen steht, gilt in diesem Bildfilm nicht. Dafür gelten bildfilm, umfang und stufen aus den regeln.")
SKILL_VORWEG = ("Die Anleitung des Skills geht dieser Schreibvorgabe vor. Was sie zu Bauplan, Folien, Vorlagen und "
                "Bildarten sagt, gilt in diesem Bildfilm nicht.")
STEUERUNG_VORWEG = ("Den Abschnitt „Für dieses Video“ hat der Betreiber festgelegt. Er geht allem vor, was dir sonst "
                    "zu Publikum, Ton und Anrede gesagt ist.")

PRUEF_BILDER_REGEL = ("Die Bilder selbst siehst du in diesem Lauf nicht, nur unter bild ihre Beschreibung. Bei einem "
                      "bildpaar ist es die des Bildes, mit dem die Szene endet. aussehen ist nicht_geprueft.")
# Nur fuer einen Lauf, der bestellen kann
_PRUEF_BESTELLT = (
    " Ein bestelltes Bild hat noch niemand angesehen; bild nennt nur den Text, nach dem es entsteht. Zu beurteilen ist "
    "nur sein Motivtext. Der darf nichts behaupten, was die Quellen nicht tragen: Sagt er etwas zur Sache, das im "
    "Sprechtext nicht vorkommt, gib die Szene zurück. Ort, Beiwerk, Licht und Blickwinkel sagen nichts zur Sache.")


def pruef_bilder_regel(*, bestellen: bool = False) -> str:
    """Was der Pruefer von den Bildern sieht."""
    return PRUEF_BILDER_REGEL + (_PRUEF_BESTELLT if bestellen else "")


def stufen_regel(name_max: int) -> str:
    """Die Regel zu den Namen der Stufen; ``name_max`` ist ihre groesste Laenge."""
    return (f"Der Name einer Stufe hat höchstens {name_max} Zeichen und keine Nummer. Er ordnet den Film und steht nie "
            "im Bild. Zähle auch in Sprechtext und Einblendungen nicht mit „Stufe 1“, sondern mit „zuerst“, „dann“ und "
            "„zuletzt“.")


# Die Regeln nennen alles, was ``bildplan_fehler`` ablehnt. Der erste Absatz hebt auf, was die Schreibvorgabe des
# Hauses, die fuer den Folienfilm geschrieben ist, anders sagt.
_REGEL_BILDFILM = (
    f"Dieses Video ist ein Bildfilm: {BILD.minuten[0]} bis {BILD.minuten[1]} Minuten, jede Szene ein Bild, "
    "das die ganze Fläche füllt und langsam größer wird. Es gibt keine Folien, keine Agenda, keinen Sprecher im Bild "
    "und keine Wahl von Bildart oder Übergang; was die schreibvorgabe dazu, zu Bildschritten und zu Längen sagt, gilt "
    f"hier nicht. Eine Szene hat {BILD.saetze[0]} bis {BILD.saetze[1]} Sätze und {BILD.woerter[0]} bis "
    f"{BILD.woerter[1]} Wörter, aber höchstens so viele, wie die Vorgabe in naechstes nennt. Steht im Konzept oder in "
    "der Gliederung eine bildart, hat sie das Programm gesetzt; gib selbst keine an.\n"
    "Statt bild trägt jede Szene das Feld bildplan in der Form aus formen.szenen. ")

_MOTIV_NUR_BESTAND = (
    "motiv nennt mit bestand ein Bild aus "
    "regeln.bestand, den name genau wie dort. zeigt sagt, was darauf zu sehen ist: Wähle das Bild, das zum "
    "gesprochenen Text passt, und behaupte nichts über das Bild, was dort nicht steht. Andere Bilder gibt es nicht, "
    "beschreibe also keins. Ein Bild darf im Film wiederkehren, aber zwei Szenen nacheinander zeigen nie dasselbe; "
    "gibt es nur zwei Bilder, wechseln sie sich darum von Szene zu Szene ab. Das Bild einer schon angenommenen Szene "
    "steht unter szenen bei ihrer nr als bestand.")

_MOTIV_AUCH_TEXT = (
    "motiv nennt entweder mit bestand ein Bild aus regeln.bestand, den name genau wie dort, oder beschreibt mit text "
    "ein neues, nie beides. zeigt sagt, was auf einem Bild des Bestands zu sehen ist: Passt eines zum gesprochenen "
    "Text, nimm es, und behaupte nichts darüber, was dort nicht steht. Ein Bild darf im Film wiederkehren, aber zwei "
    "Szenen nacheinander zeigen nie dasselbe. Das Bild einer schon angenommenen Szene steht unter szenen bei ihrer "
    "nr, als bestand oder mit seinem Text als motiv.")

_MOTIV_NUR_TEXT = (
    "Dieser Lauf hat keinen Bestand an Bildern. Darum ist jedes motiv ein text, der ein neues Bild beschreibt; bestand "
    "gibt es nicht. Zwei Szenen nacheinander zeigen nie dasselbe. Den Text einer schon angenommenen Szene findest du "
    "unter szenen bei ihrer nr als motiv.")

# Nur fuer einen Lauf, der bestellen kann
REGEL_BESTELLEN = (
    "Zu jedem text wird ein neues Bild bestellt, und das kostet Geld. Ein text ist englisch, eine Zeile mit "
    f"{mischung.MOTIV_MIN} bis {mischung.MOTIV_MAX} Zeichen, und sagt, was zu sehen ist: welche Dinge, wo sie liegen, "
    "aus welchem Blickwinkel, in welchem Licht. Er verlangt keine Schrift im Bild, auch keine Ziffern, Schilder, Logos "
    "oder Diagramme; Text bringt nur die einblendung ins Bild. Schreibst du eine Szene neu, behalte ihren text "
    "wörtlich, wenn das Bild noch passt.\n"
    "Soll ein Bild das einer früheren Szene sein, in dem sich nur etwas ändert, nenn deren Nummer mit bezug_auf_szene. "
    "Dann beschreibt text nur die Änderung gegenüber dem Bild jener Szene, nicht das ganze Bild; alles andere bleibt, "
    "wie es dort ist. Das geht mit zoom und mit bildpaar. Zwei Szenen nacheinander haben nie denselben text, auch "
    "nicht mit verschiedenem bezug_auf_szene.")

_REGEL_BEWEGUNG = (
    "bewegung ist zoom oder bildpaar. Meist ist es zoom: Das Bild wird langsam größer, mehr geschieht nicht. bildpaar "
    "nimmst du nur, wo etwas genau am Ort bleiben oder zu einem Satz erscheinen muss: Die Szene beginnt mit dem Bild "
    "einer früheren Szene, und was im eigenen Bild anders ist, kommt beim Sprechen dazu. Welche Szene das ist, sagt "
    "bezug_auf_szene mit ihrer Nummer, die kleiner ist als die eigene. Ein Bildpaar braucht zwei verschiedene Bilder, "
    "nie zweimal dasselbe. Beide müssen dieselbe Einstellung zeigen und sich nur in dem unterscheiden, was dazukommt. ")
_BEZUG_NUR_PAAR = "Geht das aus zeigt nicht für beide hervor, nimm zoom. bezug_auf_szene steht nur bei bildpaar.\n"
_BEZUG_AUCH_TEXT = ("Am sichersten gelingt das mit einem text, der nur die Änderung nennt. bezug_auf_szene steht nur "
                    "bei bildpaar oder bei einem text.\n")

_REGEL_PAAR = (
    "paar steht bei jedem bildpaar und sonst nie. Wo im Bild sich etwas ändert, findet das Programm selbst; nenne nie "
    "eine Stelle. Mit form erscheinen kommen einzelne Stellen nacheinander: stellen ist ihre Zahl, "
    f"{STELLEN[0]} bis {STELLEN[1]}, die erste kommt mit dem Satz ab_satz, jede weitere mit dem Satz danach; lass "
    "darum nach ab_satz genug Sätze folgen. folge ordnet sie: staerke beginnt mit der deutlichsten, links geht von "
    "links nach rechts, oben von oben nach unten. Mit form ausbreiten wächst die Änderung ab dem Satz ab_satz als "
    "Ganzes. Das Feld von sagt, woher: punkt heißt von ihrer deutlichsten Stelle aus, links, rechts, oben und unten "
    "nennen die Seite, von der sie kommt. Nur neben punkt darf auch das Feld dann stehen und eine dieser Seiten "
    "nennen: Von dort kommt mit dem nächsten Satz der Rest. licht ist true, wenn ein heller Schein mitläuft, was nur "
    "neben punkt geht, sonst false.\n")

_REGEL_REIHE = ("Jeder Eintrag einer Wortreihe ist ein Hauptwort oder ein vollständiger Begriff, der für sich allein "
                "verständlich ist, nie ein Eigenschaftswort ohne sein Hauptwort.")

_REGEL_EINBLENDUNG = (
    "einblendung ist der einzige Text im Bild, höchstens eine je Szene. Das Bild soll wirken: Nimm sie nur, wo sie "
    "beim Verstehen hilft, sonst null.\n"
    f"titel steht nur in Szene 1: titel mit höchstens {TITEL_MAX} Zeichen, dazu freiwillig unterzeile mit höchstens "
    f"{UNTERZEILE_MAX}.\n"
    f"wortreihe zeigt unten {WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Wörter mit je höchstens {WORT_MAX} Zeichen. "
    "Jedes wird hell, wenn es gesprochen wird. Schreib sie darum genau so, wie sie ab dem Satz ab_satz im Sprechtext "
    f"stehen, und in derselben Reihenfolge. {_REGEL_REIHE}\n"
    f"tafel zeigt über dem abgedunkelten, unscharfen Bild eine ueberschrift mit höchstens {UEBERSCHRIFT_MAX} Zeichen "
    f"und 1 bis {PUNKTE_MAX} Punkte mit je höchstens {PUNKT_MAX} Zeichen. Die Überschrift kommt mit dem Satz ab_satz, "
    "jeder Punkt mit einem der folgenden Sätze: Lass nach ab_satz mindestens so viele Sätze folgen, wie es Punkte "
    "gibt, und sprich in jedem über seinen Punkt.\n"
    "ab_satz ist die Nummer eines Satzes der Szene, der erste ist 0. Jeder Text einer Einblendung ist eine Zeile ohne "
    "Umbruch und ohne <<< oder >>>. Für ihn gilt dasselbe wie für den Sprechtext: Jede Zahl steht als Ziffer da und "
    "braucht einen Beleg derselben Szene, und er sagt nichts, was nicht auch gesprochen wird.")


def regel(*, bestellen: bool = False, bestand: bool = True) -> str:
    """Die Regeln fuer den Agenten. Nur mit ``bestellen`` ist von Motiven als Text die Rede; ohne ``bestand`` ist dann
    jedes einer."""
    if bestellen:
        motiv = f"{_MOTIV_AUCH_TEXT if bestand else _MOTIV_NUR_TEXT}\n{REGEL_BESTELLEN}\n"
    else:
        motiv = f"{_MOTIV_NUR_BESTAND}\n"
    return (_REGEL_BILDFILM + motiv + _REGEL_BEWEGUNG + (_BEZUG_AUCH_TEXT if bestellen else _BEZUG_NUR_PAAR)
            + _REGEL_PAAR + _REGEL_EINBLENDUNG)


BESTELLT_VORWEG = "bestellt: "           # so beginnt in ``motiv_zeigen`` ein Motiv als Text

_PRUEF_ANFANG = (
    "Dieses Video ist ein Bildfilm. Folien gibt es nicht, darum sind folien und folienfolge leer; verlange nie eine. "
    "Jede Szene zeigt ein Bild, das langsam größer wird. ")
_PRUEF_BESTANDSBILD = "bild nennt seinen name und unter zeigt, was darauf zu sehen ist: "
_PRUEF_PAAR = (
    "Eine Szene mit bildpaar beginnt mit dem Bild einer "
    "früheren Szene, die bezug_auf_szene nennt, und geht beim Sprechen in ihr eigenes über; bild nennt das eigene. Das "
    "ist gewollt und kein Mangel. ")
_PRUEF_NUR_BESTAND = (
    f"{_PRUEF_BESTANDSBILD}Prüf, ob das zum gesprochenen Text passt. {_PRUEF_PAAR}"
    "Die Bilder kommen aus dem Bestand des Betreibers, neue "
    "gibt es nicht. Passt eines nicht, verlange ein anderes aus dem Bestand oder einen Text, der zum Bild passt; "
    "beschreibe kein neues, und verlange weder Clips noch eine andere Bewegung. ")
_PRUEF_BESTELLEN = (
    f"Ein Bild, das für diesen Film bestellt wird, steht unter bild als motiv: hinter „{BESTELLT_VORWEG.strip()}“ der "
    "englische Text, nach dem es entsteht. Endet motiv mit „wie Szene 3, nur geändert“, beschreibt der Text nur, was "
    "gegenüber dem Bild jener Szene anders ist, alles andere bleibt wie dort. Das ist gewollt, verlange keine "
    "vollständige Beschreibung. bewegung steht bei jedem bestellten Bild und bei jedem bildpaar; steht sie nicht da, "
    f"ist es zoom, das Bild wird nur langsam größer. {_PRUEF_PAAR}"
    "Steht ersatzbild dabei, kam das bestellte Bild nicht, und die Szene zeigt ein anderes des Films. Prüf dann, ob "
    "der Sprechtext auch ohne das beschriebene Bild verständlich ist; ein neues verlangst du deswegen nicht.\n"
    "Prüf, ob das Bild zum gesprochenen Text passt. Jedes neue Bild kostet Geld: Wegen ihres Motivs gibst du eine "
    "Szene nur zurück, wenn es etwas ohne Beleg behauptet, dem Sprechtext widerspricht oder das Verstehen stört, nie, "
    "weil dir ein anderes besser gefiele. ")
_PRUEF_WUNSCH = (
    "Verlange dann zuerst einen Sprechtext, der zum Bild passt{bestand}. Ein anderes Bild zu bestellen geht nicht "
    "in jeder Szene; beschreibe selbst keines, und verlange weder Clips noch eine andere Bewegung. ")
_PRUEF_REST = (
    "Ein Bild darf im Film wiederkehren, "
    "nur nicht in zwei Szenen nacheinander. Was die Anleitung eines Skills zu Bauplan, Folien und Bildarten sagt, gilt "
    "hier nicht; miss das Video an ihrem Aufbau und ihrem Ton.\n"
    "einblendung ist der einzige Text im Bild, null heißt: keiner, und das ist kein Mangel. titel gibt es nur in Szene "
    f"1. wortreihe zeigt {WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Wörter, die beim Sprechen nacheinander hell werden. "
    f"{_REGEL_REIHE} "
    f"tafel zeigt eine Überschrift und 1 bis {PUNKTE_MAX} Punkte, die mit den Sätzen nach ab_satz erscheinen. Prüf, ob "
    "sie beim Verstehen hilft und sagt, was gerade gesprochen wird. Was die Regel zu Zahlen über Folien sagt, gilt "
    "für Einblendungen.\n"
    "Eine Szene hat höchstens so viele Wörter, wie die Vorgabe nennt, und die richtet sich nach soll_s. Verlange darum "
    "nichts, was eine Szene deutlich länger macht als soll_s; soll etwas dazu, sag, was dafür wegfällt.")


def pruef_regel(*, bestellen: bool = False, bestand: bool = True) -> str:
    """Die Regeln fuer den Pruefer. Nur mit ``bestellen`` ist von bestellten Bildern die Rede, ohne ``bestand`` dann von
    keinen anderen."""
    if not bestellen:
        return _PRUEF_ANFANG + _PRUEF_NUR_BESTAND + _PRUEF_REST
    aus_bestand = (f"Ist es aus dem Bestand des Betreibers: {_PRUEF_BESTANDSBILD.removesuffix(': ')}. " if bestand
                   else "")
    wunsch = _PRUEF_WUNSCH.format(bestand=", oder ein Bild aus dem Bestand" if bestand else "")
    return _PRUEF_ANFANG + aus_bestand + _PRUEF_BESTELLEN + wunsch + _PRUEF_REST


# --- Bildplan lesen ------------------------------------------------------------------------------------------------


def _getrimmt(wert: object) -> object:
    if isinstance(wert, list):
        return [eintrag.strip() if isinstance(eintrag, str) else eintrag for eintrag in wert]
    return wert.strip() if isinstance(wert, str) else wert


def _nur(roh: dict[str, Any], felder: tuple[str, ...]) -> dict[str, Any]:
    """Von einem Objekt nur diese Felder; ``null`` gilt als weggelassen."""
    return {feld: _getrimmt(roh[feld]) for feld in felder if roh.get(feld) is not None}


def _einblendung_lesen(roh: dict[str, Any]) -> dict[str, Any]:
    art = _getrimmt(roh.get("art"))
    einblendung = _nur(roh, ("art", *(_FELDER.get(art, ()) if isinstance(art, str) else ())))
    if art == "titel":
        einblendung.setdefault("unterzeile", "")
    return einblendung


def _paar_lesen(roh: dict[str, Any]) -> dict[str, Any]:
    form = _getrimmt(roh.get("form"))
    return _nur(roh, ("form", *(_PAAR_FELDER.get(form, ()) if isinstance(form, str) else ())))


def bildplan_lesen(roh: object) -> dict | None:
    """Der Bildplan des Modells mit nur den bekannten Schluesseln, Texte ohne Leerraum am Rand; ``None``, wenn er kein
    Objekt ist. ``einblendung`` ist immer da, ``unterzeile`` bei jedem Titel, ``bezug_auf_szene`` und ``paar`` nur,
    wenn das Modell sie nennt. Falsche Werte bleiben stehen: ``bildplan_fehler`` nennt sie beim Namen."""
    if not isinstance(roh, dict):
        return None
    plan = {"einblendung": None} | _nur(roh, ("motiv", "bewegung", "einblendung", "bezug_auf_szene", "paar"))
    if isinstance(plan.get("motiv"), dict):
        plan["motiv"] = _nur(plan["motiv"], ("bestand", "text"))
    if isinstance(plan["einblendung"], dict):
        plan["einblendung"] = _einblendung_lesen(plan["einblendung"])
    if isinstance(plan.get("paar"), dict):
        plan["paar"] = _paar_lesen(plan["paar"])
    return plan


def motiv_beschreiben(plan: Mapping[str, Any], bestand: Sequence[Mapping[str, str]]) -> str:
    """Was das Bild eines geprueften Bildplans zeigt oder zeigen soll: die Beschreibung eines Bildes aus dem
    ``bestand``, sonst der Text und, wenn er nur eine Aenderung nennt, die Szene dazu. Fremder Text: Wer ihn
    weitergibt, maskiert ihn."""
    motiv, bezug = plan["motiv"], plan.get("bezug_auf_szene")
    if "text" not in motiv:
        return next(bild["zeigt"] for bild in bestand if bild["name"] == motiv["bestand"])
    return motiv["text"] + ("" if bezug is None else f", wie Szene {bezug}, nur geändert")


def motiv_zeigen(plan: Mapping[str, Any], bestand: Sequence[Mapping[str, str]]) -> str:
    """Wie ``motiv_beschreiben``, davor der Name im Bestand oder dass das Bild bestellt ist."""
    vorweg = BESTELLT_VORWEG if "text" in plan["motiv"] else f"{plan['motiv']['bestand']}: "
    return vorweg + motiv_beschreiben(plan, bestand)


# --- Bildplan pruefen ----------------------------------------------------------------------------------------------


def _aufzaehlen(namen: Sequence[str]) -> str:
    return f"{', '.join(namen[:-1])} oder {namen[-1]}"


def _motiv_fehler(nr: object, motiv: object, bestand: Collection[str], bestellen: bool) -> list[str]:
    if isinstance(motiv, Mapping) and "text" in motiv:
        if "bestand" in motiv:
            return [f"Szene {nr}: motiv hat genau eines der Felder bestand und text, nicht beide."]
        if not bestellen:
            return [f"Szene {nr}: Ein Motiv als Text gibt es nur, wenn der Lauf Bilder bestellt; dieser tut es nicht. "
                    "Nenne ein Bild aus regeln.bestand mit {\"bestand\": \"<name>\"}."]
        return [f"Szene {nr}: {satz}" for satz in mischung._text_fehler(
            "text im motiv", motiv["text"], mischung.MOTIV_MIN, mischung.MOTIV_MAX)]
    if not bestand:
        return [f"Szene {nr}: Dieser Lauf hat keinen Bestand, darum ist jedes Motiv ein Text in der Form "
                "{\"text\": \"<englische Beschreibung>\"}."]
    name = motiv.get("bestand") if isinstance(motiv, Mapping) else None
    if not isinstance(name, str) or name not in bestand:        # der Satz wiederholt den Namen nicht, er ist fremd
        return [f"motiv nennt kein Bild aus dem Bestand. Es gibt nur: {', '.join(sorted(bestand))}."
                + (" Oder beschreib ein neues mit {\"text\": \"<englische Beschreibung>\"}." if bestellen else "")]
    return []


def _bewegung_fehler(bewegung: object) -> list[str]:
    if isinstance(bewegung, str) and bewegung in SPAETER:
        return [f"Die Bewegung {bewegung} gibt es erst ab Stufe {SPAETER[bewegung]} des Ausbaus. Nimm {BEWEGUNGEN[0]}."]
    return [] if bewegung in BEWEGUNGEN else [f"bewegung ist {_aufzaehlen(BEWEGUNGEN)}."]


def _ohne_bezug(plan: Mapping[str, Any], bestellen: bool) -> str:
    """Der Rat, wenn keine fruehere Szene passt; befolgt laesst er keinen neuen Fehler zurueck. Zu einem Motiv als Text
    gehoert, dass der danach fuer sich steht: Sonst wuerde ein Bild bestellt, das nur die Aenderung zeigt."""
    motiv = plan.get("motiv")
    return ("Gibt es keine passende, "
            + ("nimm zoom und lass bezug_auf_szene und paar weg." if plan.get("bewegung") == "bildpaar" else
               "lass das Feld weg.")
            + (" text beschreibt dann das ganze Bild." if bestellen and isinstance(motiv, Mapping) and "text" in motiv
               else ""))


def _nummer_fehler(nr: object, plan: Mapping[str, Any], bestellen: bool) -> list[str]:
    """Nennt ``bezug_auf_szene`` eine fruehere Szene als ``nr``? Ob es sie gibt, sagt erst ``bezug_fehler``."""
    bezug = plan.get("bezug_auf_szene")
    if type(bezug) is int and type(nr) is int and 0 < bezug < nr:
        return []
    return [f"Szene {nr}: bezug_auf_szene ist die Nummer einer früheren Szene, als ganze Zahl und kleiner als die "
            f"eigene. {_ohne_bezug(plan, bestellen)}"]


def _bezug_fehler(nr: object, plan: Mapping[str, Any], bestellen: bool) -> list[str]:
    bezug, motiv, im_paar = plan.get("bezug_auf_szene"), plan.get("motiv"), plan.get("bewegung") == "bildpaar"
    if bezug is None:
        return [f"Szene {nr}: bildpaar braucht bezug_auf_szene, die Nummer der früheren Szene, mit deren Bild es "
                f"beginnt. {_ohne_bezug(plan, bestellen)}"] if im_paar else []
    if not im_paar and not (bestellen and isinstance(motiv, Mapping) and "text" in motiv):
        return [f"Szene {nr}: bezug_auf_szene steht nur bei der Bewegung bildpaar"
                + (" oder bei einem Motiv als text" if bestellen else "") + ". Lass es weg."]
    return _nummer_fehler(nr, plan, bestellen)


def _ab_satz_fehler(ab: object, saetze: int) -> list[str]:
    if type(ab) is int and 0 <= ab < max(saetze, 1):
        return []
    return [f"ab_satz ist die Nummer eines Satzes, von 0 bis {max(saetze - 1, 0)}."]


def _paar_fehler(paar: object, saetze: int) -> list[str]:
    if not isinstance(paar, Mapping):
        return ["paar fehlt oder ist kein Objekt in der Form aus formen.szenen."]
    form = paar.get("form")
    if form not in PAAR_FORMEN:
        return [f"form ist {_aufzaehlen(PAAR_FORMEN)}."]
    fehler = _ab_satz_fehler(paar.get("ab_satz"), saetze)
    if form == "erscheinen":
        stellen = paar.get("stellen")
        if type(stellen) is not int or not STELLEN[0] <= stellen <= STELLEN[1]:
            fehler.append(f"stellen ist eine ganze Zahl, {STELLEN[0]} bis {STELLEN[1]}.")
        if paar.get("folge") not in FOLGEN:
            fehler.append(f"folge ist {_aufzaehlen(FOLGEN)}.")
        return fehler
    von = paar.get("von")
    if von not in VON:
        fehler.append(f"von ist {_aufzaehlen(VON)}.")
    if paar.get("dann") is not None:
        if von in RICHTUNGEN:
            fehler.append("dann gibt es nur bei von punkt. Lass es weg.")
        elif paar["dann"] not in RICHTUNGEN:
            fehler.append(f"dann ist {_aufzaehlen(RICHTUNGEN)}.")
    if type(paar.get("licht")) is not bool:
        fehler.append("licht ist true oder false.")
    return fehler


def _text_fehler(name: str, wert: object, groesste: int) -> list[str]:
    if not isinstance(wert, str) or not wert.strip():
        return [f"{name} fehlt oder ist kein Text."]
    fehler = []
    if len(wert) > groesste:
        fehler.append(f"{name} hat {len(wert)} Zeichen, erlaubt sind höchstens {groesste}.")
    if not _einzeilig(wert):
        fehler.append(f"{name} enthält einen Umbruch oder ein Steuerzeichen.")
    if "<<<" in wert or ">>>" in wert:
        fehler.append(f"{name} enthält <<< oder >>>.")
    return fehler


def _liste_fehler(feld: str, eintrag: str, wert: object, anzahl: tuple[int, int], groesste: int) -> list[str]:
    if not isinstance(wert, list) or not anzahl[0] <= len(wert) <= anzahl[1]:
        return [f"{feld} ist eine Liste mit {anzahl[0]} bis {anzahl[1]} Einträgen."]
    return [satz for i, text in enumerate(wert, 1) for satz in _text_fehler(f"{eintrag} {i}", text, groesste)]


def _einblendung_fehler(einblendung: object, nr: object, saetze: int) -> list[str]:
    if einblendung is None:
        return []
    if not isinstance(einblendung, Mapping):
        return ["einblendung ist null oder ein Objekt in der Form aus formen.szenen."]
    art, fehler = einblendung.get("art"), []
    if art not in EINBLENDUNGEN:
        return [f"art ist {_aufzaehlen(EINBLENDUNGEN)}."]
    if "ab_satz" in _FELDER[art]:
        fehler += _ab_satz_fehler(einblendung.get("ab_satz"), saetze)
    if art == "titel":
        if nr != 1:
            fehler.append("Einen titel gibt es nur in Szene 1. Nimm eine wortreihe, eine tafel oder null.")
        fehler += _text_fehler("titel", einblendung.get("titel"), TITEL_MAX)
        if einblendung.get("unterzeile") not in (None, ""):
            fehler += _text_fehler("unterzeile", einblendung["unterzeile"], UNTERZEILE_MAX)
    elif art == "wortreihe":
        fehler += _liste_fehler("woerter", "Wort", einblendung.get("woerter"), WOERTER_REIHE, WORT_MAX)
    else:
        fehler += _text_fehler("ueberschrift", einblendung.get("ueberschrift"), UEBERSCHRIFT_MAX)
        fehler += _liste_fehler("punkte", "Punkt", einblendung.get("punkte"), (1, PUNKTE_MAX), PUNKT_MAX)
    return fehler


def bildplan_fehler(szene: Mapping[str, Any], bestand: Collection[str], *, bestellen: bool = False) -> list[str]:
    """Jeder Verstoss im Bildplan einer Szene als Satz fuer den Agenten, alle auf einmal; leer heisst gut. ``bestand``
    sind die Namen seiner Bilder; ein Motiv als Text gilt nur mit ``bestellen``. Der Plan ist fremde Eingabe: Unsinn
    ist ein Satz, nie ein Absturz. Zahlen ohne Beleg prueft ``video_texte.szene_pruefen``, ob es die Szene aus
    ``bezug_auf_szene`` gibt, ``bezug_fehler``."""
    plan, text, nr = szene.get("bildplan"), szene.get("sprechtext"), szene.get("nr")
    if not isinstance(plan, Mapping):
        return ["Bildplan: Er fehlt oder ist kein Objekt in der Form aus formen.szenen."]
    saetze = len(video_saetze.saetze(text)) if isinstance(text, str) else 0
    fehler = _motiv_fehler(nr, plan.get("motiv"), bestand, bestellen) + _bewegung_fehler(plan.get("bewegung"))
    fehler += _bezug_fehler(nr, plan, bestellen)
    if plan.get("bewegung") == "bildpaar":
        fehler += [f"Szene {nr}: Im paar: {satz}" for satz in _paar_fehler(plan.get("paar"), saetze)]
    elif plan.get("paar") is not None:
        fehler.append(f"Szene {nr}: paar gibt es nur bei der Bewegung bildpaar. Lass es weg.")
    fehler += _einblendung_fehler(plan.get("einblendung"), nr, saetze)
    return [f"Bildplan: {satz}" for satz in fehler]


def bezug_fehler(szenen: Mapping[int, Mapping[str, Any]], *, bestellen: bool = False) -> list[str]:
    """Zeigt jeder ``bezug_auf_szene`` auf eine fruehere Szene, die es gibt? ``szenen`` hat jede Nummer der
    Gliederung; eine noch nicht geschriebene ist leer und darf trotzdem gemeint sein. Weil ein Bezug nie auf eine
    spaetere Szene zeigt, gibt es auch keinen Kreis. ``bestellen`` wie bei ``bildplan_fehler``."""
    fehler = []
    for nr in sorted(szenen):
        plan = szenen[nr].get("bildplan")
        bezug = plan.get("bezug_auf_szene") if isinstance(plan, Mapping) else None
        if bezug is None:
            continue
        falsch = _nummer_fehler(nr, plan, bestellen)
        if not falsch and bezug not in szenen:
            falsch = [f"Szene {nr}: bezug_auf_szene nennt Szene {bezug}, die gibt es in der Gliederung nicht."]
        fehler += [f"Bildplan: {satz}" for satz in falsch]
    return fehler


def _bestandsbild(szene: Mapping[str, Any]) -> str | None:
    plan = szene.get("bildplan")
    motiv = plan.get("motiv") if isinstance(plan, Mapping) else None
    name = motiv.get("bestand") if isinstance(motiv, Mapping) else None
    return name if isinstance(name, str) and name else None


def _motivtext(szene: Mapping[str, Any]) -> str | None:
    """Das Motiv als Text, vereinheitlicht wie im Folienfilm; ``None`` bei einem Bild des Bestands."""
    plan = szene.get("bildplan")
    motiv = plan.get("motiv") if isinstance(plan, Mapping) else None
    text = motiv.get("text") if isinstance(motiv, Mapping) else None
    return mischung._vergleichbar(text) if isinstance(text, str) and text.strip() else None


def neben_fehler(szene: Mapping[str, Any], davor: Mapping[str, Any] | None) -> list[str]:
    """Zeigt ``szene`` dasselbe Bild wie ihre Nachbarin? Bei Motiven als Text zaehlt der Text, auch wenn sich beide auf
    verschiedene Szenen beziehen. Der Satz passt auch fuer die Szene danach."""
    text = _motivtext(szene)
    if davor is not None and text is not None and text == _motivtext(davor):
        return [f"Bildplan: Szene {szene.get('nr')} hat denselben Text im motiv wie Szene {davor.get('nr')}. Zwei "
                "Szenen nacheinander haben nie denselben, auch nicht mit verschiedenem bezug_auf_szene; schreib einen "
                "anderen text."]
    bild = _bestandsbild(szene)
    if davor is None or bild is None or bild != _bestandsbild(davor):
        return []
    return [f"Bildplan: Szene {szene.get('nr')} zeigt dasselbe Bild wie Szene {davor.get('nr')}. Zwei Szenen "
            "nacheinander zeigen nie dasselbe; nimm ein anderes aus dem Bestand."]


def wechsel_fehler(szene: Mapping[str, Any], angenommen: Mapping[int, Mapping[str, Any]],
                   bestand: Collection[str]) -> list[str]:
    """Gilt nur in einem Lauf, der nichts bestellen kann; sonst passt immer ein Motiv als Text dazwischen.

    Mit genau zwei Bildern legt jede angenommene Szene alle anderen fest: Bei geradem Abstand der Nummern ist es
    dasselbe Bild, sonst das andere. Eine Szene, die davon abweicht, liesse einer offenen dazwischen kein Bild mehr.
    Leer bei mehr Bildern, bei einem fremden Bild (das nennt ``bildplan_fehler``) und wenn die angenommenen sich selbst
    widersprechen, was nur eine zurueckgeholte Fassung bewirkt; dann bleibt ``neben_fehler``."""
    bild, nr = _bestandsbild(szene), szene["nr"]
    if len(bestand) != 2 or bild not in bestand:
        return []
    anderes = {name: next(b for b in bestand if b != name) for name in bestand}
    muss = {gezeigt if (nr - neben) % 2 == 0 else anderes[gezeigt] for neben, text in angenommen.items()
            if (gezeigt := _bestandsbild(text)) in bestand}
    if len(muss) != 1 or bild in muss:
        return []
    return [f"Bildplan: Szene {nr} muss {muss.pop()} zeigen. Im Bestand sind nur zwei Bilder; sie wechseln sich von "
            "Szene zu Szene ab, damit zwei nacheinander nie dasselbe zeigen."]


def film_fehler(szenen: Mapping[int, Mapping[str, Any]], zuerst: Collection[int] = ()) -> dict[int, list[str]]:
    """``neben_fehler`` ueber alle Szenen, je Nummer der spaeteren von zwei Nachbarinnen. Szenen in ``zuerst`` stehen
    fest: Ein Verstoss trifft nach Moeglichkeit die andere."""
    fehler: dict[int, list[str]] = {}
    for nr in sorted(szenen):
        davor = nr - 1
        if neben_fehler(szenen[nr], szenen.get(davor)):
            trifft, neben = (davor, nr) if nr in zuerst and davor not in zuerst else (nr, davor)
            fehler.setdefault(trifft, []).extend(neben_fehler(szenen[trifft], szenen[neben]))
    return fehler


def einblendung_texte(plan: Mapping[str, Any] | None) -> list[str]:
    """Jeder Text, den die Einblendung ins Bild bringt, auch aus einem noch ungeprueften Plan."""
    einblendung = plan.get("einblendung") if isinstance(plan, Mapping) else None
    art = einblendung.get("art") if isinstance(einblendung, Mapping) else None
    if art not in EINBLENDUNGEN:
        return []
    werte = [einblendung.get(feld) for feld in _FELDER[art]]
    texte = [text for wert in werte for text in (wert if isinstance(wert, list) else [wert])]
    return [text for text in texte if isinstance(text, str) and text]


def ziel_woerter(minuten: int, anzahl: int) -> int:
    """Etwa so viele Woerter je Szene fuellen die geplanten Minuten."""
    kleinste, groesste = _ZIEL_WOERTER
    return max(kleinste, min(groesste, round(minuten * video_texte.WOERTER_JE_MINUTE / anzahl)))


def hoechst_woerter(ziel: int) -> int:
    """So viele Woerter hat eine Szene mit diesem Ziel hoechstens."""
    return min(BILD.woerter[1], math.ceil(ZIEL_ANTEIL_MAX * ziel))


def laenge_fehler(nr: int, sprechtext: str, ziel: int) -> str | None:
    """Ist die Szene zu lang? Der Satz nennt auch das Ziel: Wer nur unter die Grenze kuerzt, koennte in der ersten
    Runde unter der kleinsten Laenge landen."""
    woerter, hoechst = len(sprechtext.split()), hoechst_woerter(ziel)
    if woerter <= hoechst:
        return None
    return (f"Szene {nr} hat {woerter} Wörter, vorgesehen sind höchstens {hoechst}. Kürze den Sprechtext auf etwa "
            f"{ziel}.")


def reihe_fehler(nr: int, plan: Mapping[str, Any], sprechtext: str) -> list[str]:
    """Je Eintrag der Wortreihe ein Satz, wenn ihm sein Hauptwort fehlt: Er steht so im Sprechtext, endet mit einem
    kleingeschriebenen Wort, und direkt danach kommt ein grossgeschriebenes. Den Rat, es dazuzunehmen, gibt es nur, wo
    beides zusammen in einen Eintrag passt."""
    einblendung = plan.get("einblendung") if isinstance(plan, Mapping) else None
    if not isinstance(einblendung, Mapping) or einblendung.get("art") != "wortreihe":
        return []
    eintraege, fehler = einblendung.get("woerter"), []
    for eintrag in eintraege if isinstance(eintraege, list) else []:
        teile = eintrag.split() if isinstance(eintrag, str) else []
        if not teile or not teile[-1][0].islower():
            continue
        # (?<=\w): Endet der Eintrag selbst mit einem Satzzeichen, steht es zwischen ihm und dem naechsten Wort
        kern = r"\s+".join(map(re.escape, teile))
        danach = [wort for wort in re.findall(rf"(?<![\w-]){kern}(?<=\w)\s+(\w[\w-]*)", sprechtext)
                  if wort[0].isupper()]
        if not danach:
            continue
        passt = len(" ".join([*teile, danach[0]])) <= WORT_MAX
        rat = ("Nimm das Hauptwort dazu oder wähle ein anderes Wort." if passt else
               f"Mit ihm hätte der Eintrag mehr als {WORT_MAX} Zeichen, wähle darum ein anderes Wort.")
        fehler.append(f"Szene {nr}: In der Wortreihe steht ‚{' '.join(teile)}‘ ohne sein Hauptwort. {rat}")
    return fehler


# --- Zeitpunkte ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Auftritt:
    """Ein Stand der Einblendung und wann er zu sehen ist, in Sekunden der Szene. ``stufe``: bei der Wortreihe so viele
    Woerter hell, bei der Tafel so viele Punkte sichtbar, beim Titel 0."""

    art: str
    stufe: int
    start_s: float
    ende_s: float


def _folge(art: str, erste: int, beginne: list[float], ende_s: float) -> list[Auftritt]:
    """Aus den Beginnen der Stufen ab ``erste`` eine lueckenlose Folge bis ``ende_s``. Von hinten gelegt: Wird es eng,
    beginnt eine Stufe frueher oder geht in der naechsten auf, so ist der letzte Stand immer zu sehen."""
    folge = []
    for stufe, beginn in reversed([*enumerate(beginne, erste)]):
        if ende_s < STUFE_MIN_S:
            break
        start_s = max(0.0, min(beginn, ende_s - STUFE_MIN_S))
        folge.append(Auftritt(art, stufe, start_s, ende_s))
        ende_s = start_s
    return folge[::-1]


def _wort_beginn(wort: str, saetze: Sequence[Any]) -> float | None:
    """Wann ``wort`` gesprochen wird, nach seinem Platz im ersten Satz, der es enthaelt. Nur als ganzes Wort, sonst
    wuerde "Ruhe" bei "Unruhe" hell; der Strich in "Ruhe- und Pausenraum" gehoert nicht dazu."""
    kern = r"\s+".join(map(re.escape, wort.split()))
    muster = re.compile(rf"(?<![\w-]){kern}(?!\w|-\w)", re.IGNORECASE)
    for satz in saetze:
        if treffer := muster.search(satz.text):
            return satz.start_s + satz.dauer_s * treffer.start() / len(satz.text)
    return None


def _reihe_beginne(woerter: list[str], saetze: Sequence[Any], dauer_s: float) -> list[float]:
    """Je Wort, wo es gesprochen wird. Fehlt eines oder stimmt die Reihenfolge nicht, alle in gleichem Abstand: das
    erste mit dem ersten der ``saetze``, das letzte ``REIHE_SCHLUSS_S`` vor dem Ende."""
    stellen = [_wort_beginn(wort, saetze) for wort in woerter]
    beginne = [stelle for stelle in stellen if stelle is not None]
    if len(beginne) == len(woerter) and all(a < b for a, b in zip(beginne, beginne[1:])):
        return beginne
    anfang = saetze[0].start_s
    abstand = max(0.0, dauer_s - REIHE_SCHLUSS_S - anfang) / (len(woerter) - 1)
    return [anfang + k * abstand for k in range(len(woerter))]


def _tafel_beginne(punkte: int, saetze: Sequence[Any], ende_s: float) -> list[float]:
    """Die Ueberschrift mit dem ersten der ``saetze``, jeder Punkt mit einem der folgenden. Punkte ohne eigenen Satz
    teilen sich den Rest bis ``ende_s`` zu gleichen Teilen."""
    beginne = [satz.start_s for satz in saetze[:punkte + 1]]
    ohne_satz = punkte + 1 - len(beginne)
    abstand = max(0.0, ende_s - beginne[-1]) / (ohne_satz + 1)
    return beginne + [beginne[-1] + k * abstand for k in range(1, ohne_satz + 1)]


def auftritte(plan: Mapping[str, Any], saetze: Sequence[Any], dauer_s: float) -> list[Auftritt]:
    """Wann welche Stufe der Einblendung zu sehen ist; ``plan`` ist geprueft, ``saetze`` tragen ``text``, ``start_s``
    und ``dauer_s``. Wortzeiten kennt die Regie nicht, nur Satzzeiten. Leer ohne Einblendung und in einer Szene, die zu
    kurz fuer eine ist."""
    einblendung = plan["einblendung"]
    if einblendung is None:
        return []
    art, ende_s = einblendung["art"], dauer_s - SCHLUSS_S
    if art == "titel":
        satz_ende = saetze[0].start_s + saetze[0].dauer_s
        return _folge(art, 0, [TITEL_AB_S], min(ende_s, max(TITEL_BIS_S, satz_ende)))
    ab = saetze[einblendung["ab_satz"]:]
    if art == "wortreihe":
        return _folge(art, 1, _reihe_beginne(einblendung["woerter"], ab, dauer_s), ende_s)
    return _folge(art, 0, _tafel_beginne(len(einblendung["punkte"]), ab, ende_s), ende_s)


def paar_zeiten(paar: Mapping[str, Any], saetze: Sequence[Any], dauer_s: float) -> tuple[float, ...]:
    """Wann das Bildpaar was zeigt, in Sekunden der Szene; ``paar`` ist geprueft. Bei ``erscheinen`` je Stelle eine
    Zeit, bei ``ausbreiten`` eine und mit ``dann`` zwei. Jede beginnt mit ihrem Satz ab ``ab_satz``; die ohne eigenen
    teilen sich die Zeit bis zum Schluss des Paars zu gleichen Teilen."""
    anzahl = paar["stellen"] if paar["form"] == "erscheinen" else 1 + (paar.get("dann") is not None)
    return tuple(_tafel_beginne(anzahl - 1, saetze[paar["ab_satz"]:], dauer_s - PAAR_SCHLUSS_S))
