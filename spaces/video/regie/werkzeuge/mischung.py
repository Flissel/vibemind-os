"""Einschuebe: Bilder, Clips und die grosse Figur als zweite Schicht ueber den Folien einer Szene.

Der Folienplan ``bild`` bleibt, wie er ist; das Feld ``mischung`` legt sich darueber. Ein Einschub gilt ab seinem Satz
bis zum naechsten Schritt, Folie oder Einschub. Fehlt sein Medium, laeuft die Folie darunter weiter. ``pruefen`` geht
davon aus, dass alle Medien da sind. Rein: keine Datei, keine Uhr.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Collection

from spaces.marketing.claw import video_slides
from spaces.marketing.claw.video_saetze import saetze

# privat in messen.py; dieselbe Saeuberung fuer fremden Text wie im Befund
from spaces.video.regie.katalog.messen import _sauber

from .lauf import _einzeilig

ARTEN = ("bild", "clip", "figur")
EINSCHUEBE_MAX, CLIPS_MAX = 3, 2        # je Szene, je Video
FOLIEN_ANTEIL_MAX = 0.55
SCHRITT_WOERTER_MIN, CLIP_WOERTER_MAX = 5, 18
FIGUR_WOERTER_MAX = 18                  # die Figur steht still: laenger waere sie die Folie unter anderem Namen
MOTIV_MIN, MOTIV_MAX, BEWEGUNG_MIN, BEWEGUNG_MAX = 20, 400, 10, 300
_ANTEIL = f"{round(FOLIEN_ANTEIL_MAX * 100)} %"
_NAMEN_MAX, _NAME_MAX = 5, 40           # so viele unbekannte Felder nennt ein Satz, so lang ist jedes hoechstens

_FELDER = {"bild": ("ab_satz", "art", "motiv", "schlagwort", "unterzeile"),
           "clip": ("ab_satz", "art", "motiv", "bewegung", "schlagwort", "unterzeile"),
           "figur": ("ab_satz", "art", "schlagwort", "unterzeile")}

MISCHUNG_FORM = f"""[{{"ab_satz": 0, "art": "{'|'.join(ARTEN)}",
 "motiv": "nur bild und clip, englisch, {MOTIV_MIN} bis {MOTIV_MAX} Zeichen",
 "bewegung": "nur clip, englisch: was sich bewegt, {BEWEGUNG_MIN} bis {BEWEGUNG_MAX} Zeichen",
 "schlagwort": "1 bis {video_slides.SCHLAGWORT_MAX} Zeichen, ohne Ziffern",
 "unterzeile": "freiwillig, höchstens {video_slides.ZEILE_MAX} Zeichen, ohne Ziffern"}}]"""

_BEISPIEL = """[{"ab_satz": 0, "art": "bild", "motiv": "a tired nurse reading a handwritten note in an empty corridor \
at dawn", "schlagwort": "Wer weiß Bescheid?"}, {"ab_satz": 2, "art": "bild", "motiv": "two colleagues talking calmly \
over a cup of coffee", "schlagwort": "Kurz reden hilft"}]"""


# --- Regeltext -----------------------------------------------------------------------------------------------------


def regel(mit_figur: bool, clip_szenen: list[int] | None) -> str:
    """Die Regeln fuer den Agenten. ``clip_szenen`` nennt die Szenen, die einen Clip haben duerfen, ``None``: alle."""
    if clip_szenen == []:
        clips = "In diesem Video gibt es keine Clips."
    else:
        wo = "" if clip_szenen is None else f", nur in diesen Szenen: {', '.join(map(str, clip_szenen))}"
        clips = (f"Im Video gibt es höchstens {CLIPS_MAX} Clips, je Szene höchstens einen{wo}. Ein Clip trägt "
                 f"höchstens {CLIP_WOERTER_MAX} Wörter.")
    figur = (f"figur zeigt die Figur der Marke groß, höchstens einmal je Szene. Sie steht still und trägt darum "
             f"höchstens {FIGUR_WOERTER_MAX} Wörter: Setz sie auf den letzten Satz oder lass gleich danach ein bild "
             "oder eine Folie beginnen." if mit_figur else
             "Diese Marke hat keine Figur, also gibt es die art figur nicht.")
    return (
        f"Jede Szene trägt neben bild das Feld mischung: eine Liste mit 1 bis {EINSCHUEBE_MAX} Einschüben in der Form "
        "formen.mischung. Ein Einschub füllt das ganze Bild ab seinem ab_satz, bis der nächste Schritt beginnt, Folie "
        "oder Einschub; an seinem Satz verdeckt er die Folie. bild bleibt trotzdem vollständig: Wird ein Bild nicht "
        "fertig, läuft die Folie darunter weiter.\n"
        "motiv beschreibt auf Englisch ein Foto: wer oder was, wo, was gerade geschieht. Zeig, wovon der Satz gerade "
        "spricht, oder ein klares Vergleichsbild dafür: Menschen, Hände, Dinge, Orte. Nie Schilder, "
        "Logos oder Diagramme; ein Bildschirm ist aus oder von der Kamera abgewandt. "
        "Kein Motiv kommt im Video zweimal vor. Vergeben sind die "
        "Motive und Clips der angenommenen Szenen (einschuebe) und die der früheren Fassung (bisher) jeder anderen "
        "offenen Szene. Schreibst du eine Szene neu, behalte "
        "passende Einschübe wörtlich, art, motiv und bewegung: Was du daran änderst, wird neu gemacht.\n"
        "schlagwort und unterzeile stehen groß im Bild. Zahlen gehören mit Beleg auf eine Folie, nie in einen "
        "Einschub.\n"
        f"Folien tragen höchstens {_ANTEIL} der Wörter einer Szene, mindestens eine bleibt sichtbar. "
        f"Folien und Einschübe ergeben zusammen höchstens {video_slides.SCHRITTE_MAX} Schritte, jeder mit mindestens "
        f"{SCHRITT_WOERTER_MIN} Wörtern. Szene 1 beginnt bei Satz 0 mit einem bild oder clip. {clips} {figur}\n"
        f"Beispiel für vier etwa gleich lange Sätze mit Folien ab Satz 0 und 1: {_BEISPIEL}")


# --- Pruefen -------------------------------------------------------------------------------------------------------


def _einheitlich(text: object) -> str:
    return " ".join(str(text or "").split())


def satzende(motiv: object) -> str:
    """So steht ein Motiv im Auftragstext: mit oder ohne Punkt am Ende wird es dasselbe Bild."""
    text = _einheitlich(motiv)
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _vergleichbar(motiv: object) -> str:
    return satzende(motiv).casefold()


def _text_fehler(name: str, wert: object, kleinste: int, groesste: int, *, ziffern: bool = True) -> list[str]:
    if not isinstance(wert, str) or not wert.strip():
        return [f"{name} fehlt oder ist kein Text."]
    fehler, laenge = [], len(wert.strip())
    if not kleinste <= laenge <= groesste:
        fehler.append(f"{name} hat {laenge} Zeichen, erlaubt sind {kleinste} bis {groesste}.")
    if not _einzeilig(wert):
        fehler.append(f"{name} enthält einen Umbruch oder ein Steuerzeichen.")
    if not ziffern and any(zeichen.isnumeric() for zeichen in wert):
        fehler.append(f"{name} enthält eine Ziffer. Zahlen gehören mit Beleg auf eine Folie.")
    return fehler


def _satz_gilt(einschub: object, anzahl: int) -> bool:
    ab = einschub.get("ab_satz") if isinstance(einschub, dict) else None
    return type(ab) is int and 0 <= ab < anzahl


def _einschub_fehler(einschub: object, anzahl: int, mit_figur: bool, clip_erlaubt: bool) -> list[str]:
    """Was sich an einem Einschub fuer sich feststellen laesst."""
    if not isinstance(einschub, dict):
        return ["Ein Einschub ist ein Objekt in der Form formen.mischung."]
    fehler, art = [], einschub.get("art")
    if not _satz_gilt(einschub, anzahl):
        fehler.append(f"ab_satz ist die Nummer eines Satzes, von 0 bis {max(anzahl - 1, 0)}.")
    if art not in ARTEN:
        return [*fehler, f"art ist {', '.join(ARTEN[:-1])} oder {ARTEN[-1]}."]
    if art == "figur" and not mit_figur:
        fehler.append("Diese Marke hat keine Figur. Nimm ein bild.")
    if art == "clip" and not clip_erlaubt:
        fehler.append("In dieser Szene gibt es keinen Clip. Nimm ein bild.")
    fremd = [name for name in einschub if name not in _FELDER[art]]
    if fremd:
        fehler.append(f"Unbekannte Angabe: {', '.join(_sauber(name, _NAME_MAX) for name in fremd[:_NAMEN_MAX])}. Bei "
                      f"{art} gibt es nur {', '.join(_FELDER[art])}.")
    if art != "figur":
        fehler += _text_fehler("motiv", einschub.get("motiv"), MOTIV_MIN, MOTIV_MAX)
    if art == "clip":
        fehler += _text_fehler("bewegung", einschub.get("bewegung"), BEWEGUNG_MIN, BEWEGUNG_MAX)
    fehler += _text_fehler("schlagwort", einschub.get("schlagwort"), 1, video_slides.SCHLAGWORT_MAX, ziffern=False)
    unterzeile = einschub.get("unterzeile")
    if unterzeile is not None and (not isinstance(unterzeile, str) or unterzeile.strip()):    # leer heisst: keine
        fehler += _text_fehler("unterzeile", unterzeile, 1, video_slides.ZEILE_MAX, ziffern=False)
    return fehler


def _zusammen_fehler(nr: object, mischung: list[dict]) -> list[str]:
    """Die Einschuebe einer Szene untereinander; jeder hat einen gueltigen Satz und eine gueltige Art."""
    arten = [einschub["art"] for einschub in mischung]
    motive = [_vergleichbar(e["motiv"]) for e in mischung if e["art"] != "figur" and e.get("motiv")]
    fehler = []
    if arten.count("figur") > 1:
        fehler.append("Je Szene gibt es höchstens eine Figur.")
    if arten.count("clip") > 1:
        fehler.append("Je Szene ist höchstens ein Clip erlaubt.")
    if len(set(motive)) < len(motive):
        fehler.append("Zwei Einschübe haben dasselbe Motiv. Nimm zwei verschiedene.")
    if nr == 1 and not any(e["ab_satz"] == 0 and e["art"] != "figur" for e in mischung):
        fehler.append("Szene 1 beginnt bei Satz 0 mit einem bild oder clip: Der Einstieg entscheidet.")
    return fehler


def _plan_fehler(bild: dict, mischung: list[dict], woerter: list[int]) -> list[str]:
    """Wie sich die Woerter der Saetze auf Folien und Einschuebe verteilen; ``bild`` ist schon geprueft."""
    plan = {schritt["ab_satz"]: "folie" for schritt in bild["schritte"]} | {e["ab_satz"]: e["art"] for e in mischung}
    beginne = sorted(plan)
    traegt = {ab: sum(woerter[ab:bis]) for ab, bis in zip(beginne, [*beginne[1:], len(woerter)], strict=True)}
    folien = sum(anzahl for ab, anzahl in traegt.items() if plan[ab] == "folie")
    fehler = []
    if len(plan) > video_slides.SCHRITTE_MAX:
        fehler.append(f"Folien und Einschübe ergeben zusammen {len(plan)} Schritte, höchstens "
                      f"{video_slides.SCHRITTE_MAX} sind erlaubt.")
    if "folie" not in plan.values():
        fehler.append("Die Einschübe verdecken alles. Mindestens eine Folie muss sichtbar bleiben.")
    elif folien / sum(woerter) > FOLIEN_ANTEIL_MAX:
        fehler.append(f"Die Folien tragen {folien} von {sum(woerter)} Wörtern, erlaubt sind höchstens {_ANTEIL}. Lass "
                      "einen Einschub früher beginnen oder nimm einen dazu.")
    for ab, anzahl in traegt.items():
        if anzahl < SCHRITT_WOERTER_MIN:
            fehler.append(f"Der Schritt ab Satz {ab} trägt nur {anzahl} Wörter, nötig sind mindestens "
                          f"{SCHRITT_WOERTER_MIN}.")
        if plan[ab] == "clip" and anzahl > CLIP_WOERTER_MAX:
            fehler.append(f"Der Clip ab Satz {ab} trägt {anzahl} Wörter, erlaubt sind höchstens {CLIP_WOERTER_MAX}.")
        if plan[ab] == "figur" and anzahl > FIGUR_WOERTER_MAX:
            fehler.append(f"Die Figur ab Satz {ab} trägt {anzahl} Wörter, erlaubt sind höchstens {FIGUR_WOERTER_MAX}. "
                          "Lass früher ein bild oder eine Folie beginnen oder setz sie auf einen kurzen Satz.")
    return fehler


def _bild_fehler(bild: object, anzahl: int) -> list[str]:
    try:
        return video_slides.bild_pruefen(bild, anzahl)
    except Exception:  # noqa: BLE001 - Muell im Bildplan ist ein Satz, kein Absturz (wie in video_texte)
        return ["Der Bildplan ist nicht lesbar: `bild` ist {\"schritte\": [...]} mit Objekten je Schritt."]


def pruefen(szene: dict, *, mit_figur: bool, clip_erlaubt: bool) -> list[str]:
    """Jeder Verstoss einer Szene als Satz fuer den Agenten, so viele wie moeglich auf einmal; leer heisst gut. Die
    Szene ist fremde Eingabe: Unsinn ist ein Satz, nie ein Absturz."""
    szene = szene if isinstance(szene, dict) else {}
    mischung, bild, text = szene.get("mischung"), szene.get("bild"), szene.get("sprechtext")
    if not isinstance(mischung, list) or not 1 <= len(mischung) <= EINSCHUEBE_MAX:
        return [f"mischung ist eine Liste mit 1 bis {EINSCHUEBE_MAX} Einschüben in der Form formen.mischung."]
    woerter = [len(satz.split()) for satz in saetze(text if isinstance(text, str) else "")]
    fehler = [f"Einschub {i}: {satz}" for i, einschub in enumerate(mischung, 1)
              for satz in _einschub_fehler(einschub, len(woerter), mit_figur, clip_erlaubt)]
    folien_fehler = _bild_fehler(bild, len(woerter))
    fehler += folien_fehler
    if not all(_satz_gilt(einschub, len(woerter)) and einschub.get("art") in ARTEN for einschub in mischung):
        return fehler
    fehler += _zusammen_fehler(szene.get("nr"), mischung)
    if len({einschub["ab_satz"] for einschub in mischung}) < len(mischung):
        return [*fehler, "Zwei Einschübe beginnen am selben Satz."]
    if not folien_fehler:
        fehler += _plan_fehler(bild, mischung, woerter)
    if not fehler:
        medien = {motiv_schluessel(e): ("clipszene" if e["art"] == "clip" else "bildszene", "x") for e in mischung}
        fehler = [f"Mit den Einschüben: {satz}" for satz in _bild_fehler(mischen(bild, mischung, medien), len(woerter))]
    return fehler


def _bilder(szene: dict) -> list[tuple[int, str, str]]:
    """Nummer, Art und vereinheitlichtes Motiv der Einschuebe, die ein Bild oder einen Clip brauchen; Unsinn faellt
    weg, den meldet ``pruefen``."""
    mischung = szene.get("mischung")
    return [(i, e["art"], _vergleichbar(e["motiv"]))
            for i, e in enumerate(mischung if isinstance(mischung, list) else [], 1)
            if isinstance(e, dict) and e.get("art") in ("bild", "clip") and isinstance(e.get("motiv"), str)]


def neben_fehler(szene: dict, andere: dict[int, dict]) -> list[str]:
    """Was in ``szene`` neben den anderen Szenen des Videos nicht geht: ein Motiv, das es dort schon gibt (gross und
    klein, mit und ohne Schlusspunkt gleich), und ein Clip ueber ``CLIPS_MAX`` hinaus."""
    vergeben = {nr: _bilder(text) for nr, text in sorted(andere.items())}
    motive: dict[str, int] = {}
    for nr, bilder in vergeben.items():
        for _, _, motiv in bilder:
            motive.setdefault(motiv, nr)
    clips = [str(nr) for nr, bilder in vergeben.items() for _, art, _ in bilder if art == "clip"]
    fehler = []
    for i, art, motiv in _bilder(szene):
        if motiv in motive:
            fehler.append(f"Einschub {i}: Das Motiv gibt es schon in Szene {motive[motiv]}. Nimm ein anderes.")
        if art == "clip" and len(clips) >= CLIPS_MAX:
            fehler.append(f"Einschub {i}: Clips gibt es schon in den Szenen {', '.join(clips)}, und im ganzen Video "
                          f"sind höchstens {CLIPS_MAX} Clips erlaubt. Nimm hier ein bild.")
    return fehler


def video_fehler(szenen: dict[int, dict], zuerst: Collection[int] = ()) -> dict[int, list[str]]:
    """``neben_fehler`` ueber alle Szenen, je Nummer der spaeteren. Szenen in ``zuerst`` stehen fest: Ein Verstoss
    trifft nach Moeglichkeit eine andere."""
    fehler: dict[int, list[str]] = {}
    davor: dict[int, dict] = {}
    for nr in sorted(szenen, key=lambda nr: (nr not in zuerst, nr)):
        saetze = neben_fehler(szenen[nr], davor)
        if saetze:
            fehler[nr] = saetze
        davor[nr] = szenen[nr]
    return fehler


# --- Mischen -------------------------------------------------------------------------------------------------------


def motiv_schluessel(einschub: dict) -> str:
    """Woran ein Medium wiedererkannt wird: Art, Motiv und Bewegung, nicht Satz oder Schlagwort."""
    teile = [einschub["art"], *(_einheitlich(einschub.get(feld)) for feld in ("motiv", "bewegung"))]
    return hashlib.sha256(json.dumps(teile).encode("ascii")).hexdigest()[:16]


def bild_schluessel(einschub: dict) -> str:
    """Woran ein Bild wiedererkannt wird, auch das Startbild eines Clips: nur am Motiv."""
    return motiv_schluessel({"art": "bild", "motiv": einschub["motiv"]})


def mischen(bild: dict, mischung: list[dict], medien: dict[str, tuple[str, str]]) -> dict:
    """Der Bildplan mit den Einschueben, deren Medium da ist; ``medien`` nennt je ``motiv_schluessel`` Vorlage und
    Datei. ``figur`` braucht keines. Die Eingaben bleiben, wie sie sind."""
    gemischt = copy.deepcopy(bild)
    plan = {schritt["ab_satz"]: schritt for schritt in gemischt["schritte"]}
    for einschub in mischung:
        if einschub["art"] == "figur":
            schritt = {"vorlage": "avatar", "ab_satz": einschub["ab_satz"]}
        elif (medium := medien.get(motiv_schluessel(einschub))) is not None:
            schritt = {"vorlage": medium[0], "ab_satz": einschub["ab_satz"], "datei": medium[1]}
        else:
            continue
        plan[einschub["ab_satz"]] = schritt | {feld: text for feld in ("schlagwort", "unterzeile")
                                               if (text := (einschub.get(feld) or "").strip())}
    gemischt["schritte"] = [plan[ab] for ab in sorted(plan)]
    return gemischt
