"""Versteht ohne Modell die Sätze, die nur ein Programm öffnen oder nach vorn holen.

Der Satz muss ganz aus Höflichkeit, Verb, Artikel und Programm bestehen. Alles andere ist ``None`` und geht ans Gehirn:
Ein übersehener Befehl kostet nur Zeit, ein falsch verstandener öffnet das falsche Programm oder verschluckt den Rest.

Namen und Satzmuster entstehen aus ``brain/the_brain/core/desktop_app.py``. Importieren geht nicht, das Gehirn läuft im
Container; ``test_versteht_alles_was_das_gehirn_versteht`` hält beide zusammen.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field

from .erkenner import FLOSKELN

HOECHSTENS_ZEICHEN = 120        # für den Satz, der zählt; wie im Gehirn

NAMEN = {
    "editor": ("editor", "texteditor", "text-editor", "notepad", "windows-editor"),
    "chrome": ("chrome", "google chrome", "chrome-browser", "google-chrome"),
    "explorer": ("explorer", "datei-explorer", "dateiexplorer", "windows-explorer", "file explorer"),
    "word": ("word", "microsoft word", "ms word"),
    "excel": ("excel", "microsoft excel", "ms excel"),
    "powerpoint": ("powerpoint", "power point", "microsoft powerpoint", "ms powerpoint"),
}
# So kommt „Word“ auch an. „Wörter“ klingt nach der Kölner Phonetik nicht mehr gleich.
_VERHOERT = {"wort": "word", "wörter": "word", "woerter": "word"}
_GENAU = _VERHOERT | {name: programm for programm, namen in NAMEN.items() for name in namen}


@dataclass(frozen=True)
class Befehl:
    programm: str       # Schlüssel aus app_start.PROGRAMME
    modus: str          # "oeffnen" oder "vorholen"


@dataclass(frozen=True)
class Unbekannt:
    """Ein klarer Befehl zum Öffnen, aber dieses Programm kennt die schnelle Spur nicht."""
    wort: str = field(repr=False)       # aus dem Satz, darum nie im Log


# ─── Sätze ───────────────────────────────────────────────────────────────────

_SATZENDE = ".!?…;"
_RAND = _SATZENDE + ",„“”‚‘’\"'»«"

# Ein Auftrag vor dem letzten Satz. Mehr Verben als nötig schaden nicht: Der Text geht dann ans Gehirn.
_AUFTRAGSVERB = re.compile(
    r"(?:ab|an|auf|aus|be|durch|ein|fest|her|herunter|hin|hoch|los|nach|raus|rein|runter|um|unter|ver|vor|weg|weiter"
    r"|zu|zurück|zusammen)?(?:ge|zu)?"
    r"(?:(?:öffn|oeffn|start|hol|schreib|schrieb|tipp|such|klick|geh|gang|erstell|speicher|lösch|loesch|schliess"
    r"|schloss|send|sand|mach|leg|füg|fueg|trag|kopier|gib|geb|drück|drueck|druck|wähl|waehl|nimm|nehm|zeig|stell"
    r"|setz|ruf|schick|bring|wechsel|wechsl|beend|lad|lies|les|spiel|änder|sag|merk|notier|stopp|brech|brich|halt"
    r"|wart|vergiss)(?:e|st|est|t|et|en|n|te|ten|end)?"
    r"|(?:open|launch|get|fetch|writ|typ|enter|press|search|click|go|creat|mak|add|copy|sav|delet|remov|clos|switch"
    r"|stop|cancel)(?:e|s|es|d|ed|ing|ting|ping)?)")
# Der Erkenner setzt einen Punkt, wo jemand nur Luft holt: „Bitte nicht. Word öffnen.“
_VERNEINUNG = re.compile(r"nein|nee|no|nope|nichts?|nie|niemals|kein\w*|not|never|dont|\w+n['’]t")


def _saetze(text: str) -> Iterator[str]:
    """Ohne Satzzeichen und Anführungszeichen am Rand der Wörter. Ein Punkt im Wort trennt nicht („word.docx“)."""
    satz: list[str] = []
    for roh in text.split():
        wort = roh.strip(_RAND)
        if wort:
            satz.append(wort)
        ende = roh[len(roh.rstrip(_RAND)):] if wort else roh
        if satz and any(zeichen in _SATZENDE for zeichen in ende):
            yield " ".join(satz)
            satz = []
    if satz:
        yield " ".join(satz)


def _floskel(satz: str) -> bool:
    return " ".join(re.findall(r"\w+", satz.casefold())) in FLOSKELN


def _macht_unklar(satz: str) -> bool:
    return any(_AUFTRAGSVERB.fullmatch(wort) or _VERNEINUNG.fullmatch(wort)
               for wort in re.findall(r"[\w'’]+", satz.casefold()))


# ─── Satzmuster ──────────────────────────────────────────────────────────────

# Zwischen zwei Wörtern steht genau ein Leerzeichen. Zwei Wiederholungen stehen nie direkt nebeneinander: So bleibt das
# Zurückverfolgen auch bei langen Eingaben klein.
_HOEFLICH = r"(?:(?:bitte|für mich|mal|einmal|doch|kurz|schnell|mir|jetzt|okay|ok|hey|also|ja|please|now) )*"
_DANACH = r"(?: (?:bitte|für mich|mal|schnell|jetzt|danke|please|for me|now|thanks))*"
_FRAGE = (r"(?:(?:kannst|könntest|koenntest|würdest|wuerdest) du|(?:können|könnten|koennen|koennten) sie"
          r"|(?:can|could|would) you|ich (?:möchte|moechte|will)) " + _HOEFLICH)
_ZIEL = (r"(?:(?:den|das|die|dem|the|my|meinen?) )?(?:(?:programm|app) )?(?P<programm>"
         + "|".join(re.escape(name) for name in sorted(_GENAU, key=len, reverse=True)) + r"|\w+(?:-\w+)*)")
_ORT = r"(?P<ort> (?:auf|am) (?:dem |meinem )?desktop)?"
_HINTEN = rf"{_ZIEL} {_HOEFLICH}(?:öffnen|oeffnen|starten|aufmachen){_ORT}{_DANACH}"

# (Muster, Modus, ob ein fremdes Wort darin ein unbekanntes Programm ist)
_MUSTER = tuple((re.compile(_HOEFLICH + muster, re.IGNORECASE), modus, klar) for muster, modus, klar in (
    (rf"(?:{_FRAGE})?(?:öffne|oeffne|starte|start|open(?: up)?|launch) {_HOEFLICH}{_ZIEL}{_ORT}{_DANACH}",
     "oeffnen", True),
    (rf"mache? {_HOEFLICH}{_ZIEL} {_HOEFLICH}auf{_ORT}{_DANACH}", "oeffnen", True),
    (_FRAGE + _HINTEN, "oeffnen", True),
    (_HINTEN, "oeffnen", False),        # „Wir öffnen“, „Neu starten“
    (rf"(?:hole?|bringe?) {_HOEFLICH}{_ZIEL}(?:-?fenster)?{_ORT} (?:nach vorne?|in den vordergrund){_DANACH}",
     "vorholen", False),
    (rf"(?:wechs(?:le|el)|gehe?) {_HOEFLICH}(?:zu|zum|in den|ins) {_ZIEL}(?:-?fenster)?{_DANACH}", "vorholen", False),
))

# Steht so ein Wort an der Stelle des Programms, ist kein Programm gemeint oder nur das Gehirn weiß, welches.
_KEIN_PROGRAMM = frozenset((
    "ich du er sie es wir ihr mich mir dich dir ihn ihm ihnen uns euch sich man wer was "
    "der die das den dem des ein eine einen einem einer eins dies diese diesen diesem dieser dieses jene jenen jenes "
    "mein meine meinen meins dein deine deinen deins sein seine seinen unser unsere unseren "
    "alles alle allen beide beides etwas irgendwas nichts nicht nie niemals kein keine keinen keins keinesfalls "
    "mal einmal nochmal nochmals noch wieder erneut neu neue neuen neues bitte danke doch kurz schnell jetzt sofort "
    "gleich später morgen heute okay ok hey also ja nein nee stopp halt hier da dort dann danach so nur auch "
    "weiter los auf zu selbst automatisch letzte letzten letztes andere anderen anderes "
    "und oder aber als wie wo wenn ob für mit von vom bei im in ins am an aus zum zur nach vorn vorne kann kannst "
    "können will "
    # Anfänge mehrteiliger Namen: Da fehlt eher ein Stück, als dass das Programm unbekannt wäre.
    "google microsoft windows power "
    "programm programme app apps anwendung anwendungen software browser internet netz desktop startmenü menü "
    "papierkorb einstellungen einstellung downloads computer rechner pc musik video film bild bilder foto fotos "
    "lied aufnahme mail mails email emails post brief text link tab reiter tür licht "
    "it this that these those them him her everything anything something nothing all both not never one up again here "
    "there new now please thanks okay the my me a an you we i and or but for with to of in on off out can could would "
    "file files folder folders window windows document documents page "
    "program programs application website settings mailbox computer music picture pictures door").split())
_KEIN_PROGRAMM_ENDE = ("datei", "dateien", "ordner", "ordners", "fenster", "dokument", "dokumente", "seite", "seiten",
                       "tabelle", "tabellen", "mappe", "liste")


def verstehe(text: str) -> Befehl | Unbekannt | None:
    """``None``: kein klarer Befehl, also Sache des Gehirns."""
    saetze = [satz for satz in _saetze(text) if not _floskel(satz)]
    if not saetze or len(saetze[-1]) > HOECHSTENS_ZEICHEN or any(map(_macht_unklar, saetze[:-1])):
        return None
    for muster, modus, klar in _MUSTER:
        treffer = muster.fullmatch(saetze[-1])
        if treffer:
            wort = treffer["programm"]
            # Auf dem Desktop liegen auch Dateien: Dort zählt nur ein genauer Name.
            nur_genau = treffer.groupdict().get("ort") is not None
            programm = _GENAU.get(wort.lower())
            if programm is None and not nur_genau and _kann_programm_sein(wort):
                programm = _nach_klang(wort)
                if programm is None and klar and wort.isalpha():
                    return Unbekannt(wort)
            return None if programm is None else Befehl(programm, modus)
    return None


def _kann_programm_sein(wort: str) -> bool:
    klein = wort.casefold()
    return (len(wort) > 2 and wort.replace("-", "").isalpha() and klein not in _KEIN_PROGRAMM
            and not klein.endswith(_KEIN_PROGRAMM_ENDE) and not _AUFTRAGSVERB.fullmatch(klein))


# ─── Klang ───────────────────────────────────────────────────────────────────

_ZIFFERN = {buchstabe: ziffer for buchstaben, ziffer in (
    ("aeijouy", "0"), ("bp", "1"), ("dt", "2"), ("fvw", "3"), ("gkq", "4"), ("l", "5"), ("mn", "6"), ("r", "7"),
    ("szß", "8"),
) for buchstabe in buchstaben}


def klang(wort: str) -> str:
    """Kölner Phonetik: Was auf Deutsch gleich klingt, hat dieselben Ziffern. Andere Zeichen zählen nicht."""
    # NFKD trennt die Punkte vom Umlaut und den Akzent vom Buchstaben.
    laute = re.sub("[^a-zß]", "", unicodedata.normalize("NFKD", wort.lower()))
    ziffern = ""
    for stelle, laut in enumerate(laute):
        davor = laute[stelle - 1] if stelle else ""
        danach = laute[stelle + 1] if stelle + 1 < len(laute) else " "
        if laut == "h":
            continue
        if laut == "c":
            if stelle:
                neu = "4" if danach in "ahkoqux" and davor not in "sz" else "8"
            else:
                neu = "4" if danach in "ahkloqrux" else "8"
        elif laut == "x":
            neu = "8" if stelle and davor in "ckq" else "48"
        elif laut == "p" and danach == "h":
            neu = "3"
        elif laut in "dt" and danach in "csz":
            neu = "8"
        else:
            neu = _ZIFFERN[laut]
        for ziffer in neu:
            if not ziffern.endswith(ziffer):
                ziffern += ziffer
    return ziffern[:1] + ziffern[1:].replace("0", "")


_KLAENGE: dict[str, set[str]] = {}
for _programm, _namen in NAMEN.items():
    for _name in _namen:
        if " " not in _name:
            _KLAENGE.setdefault(klang(_name), set()).add(_programm)


def _nach_klang(wort: str) -> str | None:
    """Nur wenn genau ein Programm so klingt, und nie bei weniger als drei Ziffern: So kurz klingt vieles gleich."""
    ziffern = klang(wort)
    programme = _KLAENGE.get(ziffern, set())
    return next(iter(programme)) if len(ziffern) >= 3 and len(programme) == 1 else None
