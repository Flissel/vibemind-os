"""Der Bildfilm der Video-Regie: ein Film aus Bildern mit Einblendungen, neben dem Folienfilm die zweite Machart.

Hier stehen die Grenzen beider Macharten, damit jede Pruefung sie an einer Stelle nachschlaegt. Die Minuten gehoeren
zum Auftrag und kommen aus ``lauf``; ``lauf`` importiert dieses Modul nicht.

Dazu der Bildplan, den jede Szene des Bildfilms statt Folien traegt: ein Bild aus dem Bestand, eine Bewegung und
hoechstens eine Einblendung. Dieses Modul liest und prueft ihn, sagt, wann welche Stufe der Einblendung zu sehen ist,
und haelt die Regeltexte fuer das Modell. Rein: keine Datei, keine Uhr.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from spaces.marketing.claw import video_saetze, video_texte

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


BEWEGUNGEN = ("zoom",)
SPAETER = {"bildpaar": 3, "clip": 4}        # kennt der Entwurf schon, gibt es aber erst ab dieser Stufe des Ausbaus
_BESTELLEN_AB = 3                           # ab hier entstehen neue Bilder, auch nach dem Vorbild eines frueheren
EINBLENDUNGEN = ("titel", "wortreihe", "tafel")
TITEL_MAX, UNTERZEILE_MAX, WORT_MAX, UEBERSCHRIFT_MAX, PUNKT_MAX = 60, 90, 24, 40, 60
WOERTER_REIHE = (2, 4)
PUNKTE_MAX = 3
_ZIEL_WOERTER = (30, 70)                    # mit Abstand zu BILD.woerter: ein paar Woerter daneben schaden nicht

TITEL_AB_S, TITEL_BIS_S = 0.4, 3.0          # so lange steht der Titel mindestens, auch bei kurzem erstem Satz
SCHLUSS_S = 0.4                             # so viel vor dem Ende der Szene geht jede Einblendung
REIHE_SCHLUSS_S = 1.0                       # so viel davor wird das letzte Wort hell, wenn sich die Reihe verteilt
STUFE_MIN_S = 0.2                           # kuerzer ist eine Stufe nur ein Flackern

_FELDER = {"titel": ("titel", "unterzeile"), "wortreihe": ("ab_satz", "woerter"),
           "tafel": ("ab_satz", "ueberschrift", "punkte")}


# --- Texte fuer das Modell -----------------------------------------------------------------------------------------

KONZEPT_FORM = """{"thema": "3 bis 300 Zeichen", "hook": "ein Satz", "kernaussage": "ein bis zwei Sätze",
 "stufen": [{"name": "Einstieg", "szenen": [{"kurz": "worum es in der Szene geht, höchstens 300 Zeichen",
  "notiz": "freiwillig: was gesagt und gezeigt wird"}]}],
 "abschluss": "womit das Video endet"}"""

_BELEG = '{"aussage": "Satz aus der Quelle, mit ihrer Zahl", "quelle": "Dokumentname oder auftrag"}'
SZENEN_FORM = f"""{{"szenen": [{{"nr": 2, "sprechtext": "{BILD.saetze[0]} bis {BILD.saetze[1]} Sätze, \
{BILD.woerter[0]} bis {BILD.woerter[1]} Wörter",
 "bildplan": {{"motiv": {{"bestand": "name eines Bildes aus regeln.bestand"}}, "bewegung": "{'|'.join(BEWEGUNGEN)}", \
"einblendung": null}},
 "belege": [{_BELEG}],
 "ohne_sachaussage": false, "aendert_text": true}}]}}
einblendung ist null oder genau eines von diesen:
{{"art": "titel", "titel": "1 bis {TITEL_MAX} Zeichen", "unterzeile": "freiwillig, höchstens {UNTERZEILE_MAX} Zeichen"}}
{{"art": "wortreihe", "ab_satz": 0, "woerter": ["{WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Einträge", \
"je 1 bis {WORT_MAX} Zeichen"]}}
{{"art": "tafel", "ab_satz": 0, "ueberschrift": "1 bis {UEBERSCHRIFT_MAX} Zeichen", "punkte": \
["1 bis {PUNKTE_MAX} Einträge", "je 1 bis {PUNKT_MAX} Zeichen"]}}"""
# Fuer einen Lauf mit Fachquellen: Ein Beleg nennt nur die Nummer seiner Aussage
SZENEN_FORM_LISTE = SZENEN_FORM.replace(_BELEG, '{"nr": 3}')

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

PRUEF_BILDER_REGEL = ("Die Bilder selbst siehst du in diesem Lauf nicht, nur unter bild ihre Beschreibung. aussehen "
                      "ist nicht_geprueft.")


def stufen_regel(name_max: int) -> str:
    """Die Regel zu den Namen der Stufen; ``name_max`` ist ihre groesste Laenge."""
    return (f"Der Name einer Stufe hat höchstens {name_max} Zeichen und keine Nummer. Er ordnet den Film und steht nie "
            "im Bild. Zähle auch in Sprechtext und Einblendungen nicht mit „Stufe 1“, sondern mit „zuerst“, „dann“ und "
            "„zuletzt“.")


# Nennt alles, was ``bildplan_fehler`` ablehnt. Der erste Absatz hebt auf, was die Schreibvorgabe des Hauses, die fuer
# den Folienfilm geschrieben ist, anders sagt.
REGEL = (
    f"Dieses Video ist ein Bildfilm: {BILD.minuten[0]} bis {BILD.minuten[1]} Minuten, jede Szene ein einziges Bild, "
    "das die ganze Fläche füllt und langsam größer wird. Es gibt keine Folien, keine Agenda, keinen Sprecher im Bild "
    "und keine Wahl von Bildart oder Übergang; was die schreibvorgabe dazu, zu Bildschritten und zu Längen sagt, gilt "
    f"hier nicht. Eine Szene hat {BILD.saetze[0]} bis {BILD.saetze[1]} Sätze und {BILD.woerter[0]} bis "
    f"{BILD.woerter[1]} Wörter. Steht im Konzept oder in der Gliederung eine bildart, hat sie das Programm gesetzt; "
    "gib selbst keine an.\n"
    "Statt bild trägt jede Szene das Feld bildplan in der Form aus formen.szenen. motiv nennt mit bestand ein Bild aus "
    "regeln.bestand, den name genau wie dort. zeigt sagt, was darauf zu sehen ist: Wähle das Bild, das zum "
    "gesprochenen Text passt, und behaupte nichts über das Bild, was dort nicht steht. Andere Bilder gibt es nicht, "
    "beschreibe also keins. Ein Bild darf im Film wiederkehren, aber zwei Szenen nacheinander zeigen nie dasselbe; "
    "gibt es nur zwei Bilder, wechseln sie sich darum von Szene zu Szene ab. Das Bild einer schon angenommenen Szene "
    "steht unter szenen bei ihrer nr als bestand. "
    f"bewegung ist immer {BEWEGUNGEN[0]}.\n"
    "einblendung ist der einzige Text im Bild, höchstens eine je Szene. Das Bild soll wirken: Nimm sie nur, wo sie "
    "beim Verstehen hilft, sonst null.\n"
    f"titel steht nur in Szene 1: titel mit höchstens {TITEL_MAX} Zeichen, dazu freiwillig unterzeile mit höchstens "
    f"{UNTERZEILE_MAX}.\n"
    f"wortreihe zeigt unten {WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Wörter mit je höchstens {WORT_MAX} Zeichen. "
    "Jedes wird hell, wenn es gesprochen wird. Schreib sie darum genau so, wie sie ab dem Satz ab_satz im Sprechtext "
    "stehen, und in derselben Reihenfolge.\n"
    f"tafel zeigt über dem abgedunkelten, unscharfen Bild eine ueberschrift mit höchstens {UEBERSCHRIFT_MAX} Zeichen "
    f"und 1 bis {PUNKTE_MAX} Punkte mit je höchstens {PUNKT_MAX} Zeichen. Die Überschrift kommt mit dem Satz ab_satz, "
    "jeder Punkt mit einem der folgenden Sätze: Lass nach ab_satz mindestens so viele Sätze folgen, wie es Punkte "
    "gibt, und sprich in jedem über seinen Punkt.\n"
    "ab_satz ist die Nummer eines Satzes der Szene, der erste ist 0. Jeder Text einer Einblendung ist eine Zeile ohne "
    "Umbruch und ohne <<< oder >>>. Für ihn gilt dasselbe wie für den Sprechtext: Jede Zahl steht als Ziffer da und "
    "braucht einen Beleg derselben Szene, und er sagt nichts, was nicht auch gesprochen wird.")

PRUEF_REGEL = (
    "Dieses Video ist ein Bildfilm. Folien gibt es nicht, darum sind folien und folienfolge leer; verlange nie eine. "
    "Jede Szene zeigt ein einziges Bild, das langsam größer wird. bild nennt seinen name und unter zeigt, was darauf "
    "zu sehen ist: Prüf, ob das zum gesprochenen Text passt. Die Bilder kommen aus dem Bestand des Betreibers, neue "
    "gibt es nicht. Passt eines nicht, verlange ein anderes aus dem Bestand oder einen Text, der zum Bild passt; "
    "beschreibe kein neues, und verlange weder Clips noch eine andere Bewegung. Ein Bild darf im Film wiederkehren, "
    "nur nicht in zwei Szenen nacheinander. Was die Anleitung eines Skills zu Bauplan, Folien und Bildarten sagt, gilt "
    "hier nicht; miss das Video an ihrem Aufbau und ihrem Ton.\n"
    "einblendung ist der einzige Text im Bild, null heißt: keiner, und das ist kein Mangel. titel gibt es nur in Szene "
    f"1. wortreihe zeigt {WOERTER_REIHE[0]} bis {WOERTER_REIHE[1]} Wörter, die beim Sprechen nacheinander hell werden. "
    f"tafel zeigt eine Überschrift und 1 bis {PUNKTE_MAX} Punkte, die mit den Sätzen nach ab_satz erscheinen. Prüf, ob "
    "sie beim Verstehen hilft und sagt, was gerade gesprochen wird. Was die Regel zu Zahlen über Folien sagt, gilt "
    "für Einblendungen.")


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


def bildplan_lesen(roh: object) -> dict | None:
    """Der Bildplan des Modells mit nur den bekannten Schluesseln, Texte ohne Leerraum am Rand; ``None``, wenn er kein
    Objekt ist. ``einblendung`` ist immer da, ``unterzeile`` bei jedem Titel. Falsche Werte bleiben stehen, ebenso
    ``bezug_auf_szene`` und ein Motiv als Text: ``bildplan_fehler`` nennt sie beim Namen."""
    if not isinstance(roh, dict):
        return None
    plan = {"einblendung": None} | _nur(roh, ("motiv", "bewegung", "einblendung", "bezug_auf_szene"))
    if isinstance(plan.get("motiv"), dict):
        plan["motiv"] = _nur(plan["motiv"], ("bestand", "text"))
    if isinstance(plan["einblendung"], dict):
        plan["einblendung"] = _einblendung_lesen(plan["einblendung"])
    return plan


# --- Bildplan pruefen ----------------------------------------------------------------------------------------------


def _motiv_fehler(motiv: object, bestand: Collection[str]) -> list[str]:
    if isinstance(motiv, str) or isinstance(motiv, Mapping) and "text" in motiv:
        return [f"Ein Motiv als Text gibt es erst ab Stufe {_BESTELLEN_AB} des Ausbaus. Nenne ein Bild aus "
                "regeln.bestand mit {\"bestand\": \"<name>\"}."]
    name = motiv.get("bestand") if isinstance(motiv, Mapping) else None
    if not isinstance(name, str) or name not in bestand:        # der Satz wiederholt den Namen nicht, er ist fremd
        return [f"motiv nennt kein Bild aus dem Bestand. Es gibt nur: {', '.join(sorted(bestand))}."]
    return []


def _bewegung_fehler(bewegung: object) -> list[str]:
    if isinstance(bewegung, str) and bewegung in SPAETER:
        return [f"Die Bewegung {bewegung} gibt es erst ab Stufe {SPAETER[bewegung]} des Ausbaus. Nimm {BEWEGUNGEN[0]}."]
    return [] if bewegung in BEWEGUNGEN else [f"bewegung ist immer {BEWEGUNGEN[0]}."]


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
        return [f"art ist {', '.join(EINBLENDUNGEN[:-1])} oder {EINBLENDUNGEN[-1]}."]
    if "ab_satz" in _FELDER[art]:
        ab = einblendung.get("ab_satz")
        if type(ab) is not int or not 0 <= ab < max(saetze, 1):
            fehler.append(f"ab_satz ist die Nummer eines Satzes, von 0 bis {max(saetze - 1, 0)}.")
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


def bildplan_fehler(szene: Mapping[str, Any], bestand: Collection[str]) -> list[str]:
    """Jeder Verstoss im Bildplan einer Szene als Satz fuer den Agenten, alle auf einmal; leer heisst gut. Der Plan ist
    fremde Eingabe: Unsinn ist ein Satz, nie ein Absturz. Zahlen ohne Beleg prueft ``video_texte.szene_pruefen``."""
    plan, text = szene.get("bildplan"), szene.get("sprechtext")
    if not isinstance(plan, Mapping):
        return ["Bildplan: Er fehlt oder ist kein Objekt in der Form aus formen.szenen."]
    saetze = len(video_saetze.saetze(text)) if isinstance(text, str) else 0
    fehler = _motiv_fehler(plan.get("motiv"), bestand) + _bewegung_fehler(plan.get("bewegung"))
    if plan.get("bezug_auf_szene") is not None:
        fehler.append(f"bezug_auf_szene gibt es erst ab Stufe {_BESTELLEN_AB} des Ausbaus. Lass es weg.")
    fehler += _einblendung_fehler(plan.get("einblendung"), szene.get("nr"), saetze)
    return [f"Bildplan: {satz}" for satz in fehler]


def _bestandsbild(szene: Mapping[str, Any]) -> str | None:
    plan = szene.get("bildplan")
    motiv = plan.get("motiv") if isinstance(plan, Mapping) else None
    name = motiv.get("bestand") if isinstance(motiv, Mapping) else None
    return name if isinstance(name, str) and name else None


def neben_fehler(szene: Mapping[str, Any], davor: Mapping[str, Any] | None) -> list[str]:
    """Zeigt ``szene`` dasselbe Bild wie ihre Nachbarin? Der Satz passt auch fuer die Szene danach."""
    bild = _bestandsbild(szene)
    if davor is None or bild is None or bild != _bestandsbild(davor):
        return []
    return [f"Bildplan: Szene {szene.get('nr')} zeigt dasselbe Bild wie Szene {davor.get('nr')}. Zwei Szenen "
            "nacheinander zeigen nie dasselbe; nimm ein anderes aus dem Bestand."]


def wechsel_fehler(szene: Mapping[str, Any], angenommen: Mapping[int, Mapping[str, Any]],
                   bestand: Collection[str]) -> list[str]:
    """Mit genau zwei Bildern legt jede angenommene Szene alle anderen fest: Bei geradem Abstand der Nummern ist es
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
