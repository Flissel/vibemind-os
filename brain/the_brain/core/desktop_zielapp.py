"""Welche App ein Desktop-Auftrag meint, als Schlüssel für den Starter des zweiten Ausführers.

Der Starter (``spaces/desktop/starter/zielapp.py``) kennt zu jedem Schlüssel das Programm; ein Test hält beide
Tabellen gleich. Geraten wird nie:

- Nennt der Satz Wörter zweier Apps, ist es keine, auch wenn eine davon nur im Text steht, der geschrieben werden soll.
  Ausgenommen ist, was in Anführungszeichen steht: Das ist sicher nur Text.
- Die eine App zählt nur, wo die Anweisung am Anfang des Satzes sie nennt (``_ANWEISUNG``). „Schreibe Hallo, die Zahlen
  stehen in Excel“ erwähnt Excel nur. Was in keine dieser Formen passt, nennt keine App.
"""
from __future__ import annotations

import re
import unicodedata

WOERTER: dict[str, tuple[str, ...]] = {
    "textverarbeitung": ("word", "winword", "textverarbeitung", "word-dokument", "word-datei"),
    "tabellenkalkulation": ("excel", "tabellenkalkulation", "excel-tabelle", "excel-datei"),
    "editor": ("editor", "texteditor", "text-editor", "notepad", "windows-editor"),
}

_APP = {wort: app for app, woerter in WOERTER.items() for wort in woerter}
_ZITAT = re.compile(r'„([^„“”"]*)[“”"]|“([^“”]*)”|"([^"]*)"|»([^»«]*)«|«([^»«]*)»')
# Was durch solche Zeichen verbunden ist, bleibt ein Wort: „Video-Editor“ und „editor.example.com“ sind kein Editor.
_TEIL = re.compile(r"\w+(?:[-./\\:@]+\w+)*|[#:,;.!?]")
_ENGLISCHES_WORT = re.compile(r"\b(?:the|a|my|your|this|that|last|first|next|one|each|every|any|no) word\b"
                              r"(?! (?:document|file))")

# Der Satz, wie ihn die Muster unten sehen: Wörter mit einem Leerzeichen dazwischen, ``@`` die App, ``#`` ein Zitat,
# ``:`` ein Doppelpunkt, ``,`` jedes andere Satzzeichen.
_DATEI = r"(?:dokument|datei|tabelle|mappe|document|file|sheet)"
_DAVOR = (r"(?:(?:der|die|das|dem|den|ein|eine[mnrs]?|meine?[mnrs]?|neue[mnrs]?|offene[mnrs]?|leere[mnrs]?|the|an?|my|new"
          r"|geöffnete[mnrs]?|open|empty|programm|microsoft|ms) ){0,4}")
_GENANNT = rf"{_DAVOR}@(?: {_DATEI})?(?= |$)"
_ORT = rf"(?:in|im|ins|into) {_GENANNT}"
_FUELL = r"(?:(?:bitte|mal|mir|jetzt|nun|please|now) )*"
_BEGINN = (r"(?:(?:bitte|mal|jetzt|nun|ok|okay|hey|please|now|kannst|könntest|würdest|du|ich|möchte|will|can|could|you"
           r"|mir|,) )*")
_SCHREIBEN = r"(?:(?:schreib|tipp|trag|übertrag|füg|fueg|setz)(?:en?)?|gib|geben|type|write|enter|insert|put)"
_AENDERN = (r"(?:(?:lösch|loesch|entfern|markier|formatier|sortier|berechn|leg|erstell|speicher|kopier|verschieb"
            r"|öffn|oeffn)(?:en?)?|änder[en]|aendere|delete|select|format|sort|create|save|copy|open)")
_NEHMEN = (r"(?:(?:öffn|oeffn|start|benutz|nutz|verwend|speicher|leg|erstell|mach|hol|bring|geh|schliess|bearbeit)(?:en?)?"
           r"|nimm|wechsel|wechsle|open|launch|start|use|save|create|make|switch|go|close|edit)")
_SUCHEN = r"(?:(?:such|find|ersetz|rechn|zähl|zeichn)(?:en?)?|klicke?|search|replace|click)"
_SAGEN = (r"(?:(?:schreib|tipp|antwort|sag|send|schick|frag|teil|erzähl|erklär|meld|notier|diktier|such|find)\w*"
          r"|gib|type|write|answer|reply|tell|search)")
_AUSSAGE = (r"(?:ich|du|er|sie|es|wir|ihr|man|bin|bist|ist|sind|war|waren|steht|stehen|liegt|liegen|hat|habe|haben|gibt"
            r"|fehlt|fehlen)")
_WORT = r"(?![,:] )[^ ]+"
_ANWEISUNG = re.compile(rf"{_BEGINN}(?:" + "|".join((
    # „In Excel …“, „Schreibe im Editor …“: der Ort gleich am Anfang oder gleich hinter dem Verb
    rf"(?:{_SCHREIBEN}|{_AENDERN}|{_NEHMEN}|{_SUCHEN}) {_FUELL}{_ORT}",
    rf"{_ORT}(?! {_AUSSAGE} )",
    # „Öffne Word …“, „Lege ein neues Word-Dokument an“
    rf"{_NEHMEN} {_FUELL}(?:(?:zu|zum|zur|nach|to) )?{_GENANNT}",
    # „Word: …“, „Word öffnen …“
    rf"{_GENANNT}(?= :| (?:öffnen|starten|nehmen|benutzen|anlegen|erstellen|speichern)(?: |$)|$)",
    # „Schreibe Hallo in Word“: nur ein Wort oder ein Zitat, und danach kommt nichts mehr vom Text
    rf"{_SCHREIBEN} {_FUELL}(?:(?:eine?|einen|an?) )?(?!{_AUSSAGE} ){_WORT} {_ORT}"
    r"(?= (?:ein|rein|hinein|bitte|und|and|please|,)(?: |$)|$)",
    # „Lösche die erste Zeile in Excel“: solche Verben haben keinen Text, der die App nur erwähnen könnte
    rf"{_AENDERN} (?:(?!(?:und|and|oder|or|in|im|ins|into|{_SAGEN}|{_AUSSAGE}) ){_WORT} ){{1,4}}{_ORT}",
)) + ")")


def ziel_app(auftrag: str) -> str | None:
    """Der Schlüssel der einen App, die der Satz als Ziel nennt, sonst ``None``."""
    text = unicodedata.normalize("NFKC", auftrag).replace("\u2010", "-").casefold()
    text = re.sub(r"(?<=\d),(?=\d)", ".", _ZITAT.sub(_ohne_zitat, text.replace("#", " ")))
    text = _ENGLISCHES_WORT.sub("wort", text)
    genannt: set[str] = set()
    in_zusammensetzungen: set[str] = set()      # benennen keine App, sprechen aber gegen eine andere
    satz: list[str] = []
    for teil in _TEIL.findall(text):
        if teil in _APP:
            genannt.add(_APP[teil])
            satz.append("@")
            continue
        in_zusammensetzungen.update(_APP[stueck] for stueck in re.split(r"\W+", teil) if stueck in _APP)
        satz.append("," if teil in (";", ".", "!", "?") else teil)
    while satz and satz[-1] == ",":
        satz.pop()
    if len(genannt) != 1 or not in_zusammensetzungen <= genannt or not _ANWEISUNG.match(" ".join(satz)):
        return None
    return genannt.pop()


def _ohne_zitat(treffer: re.Match[str]) -> str:
    """Ein Zitat ist nur Text, es sei denn, es besteht allein aus dem Namen der App."""
    inhalt = " ".join(teil for teil in treffer.groups() if teil).strip()
    return f" {inhalt} " if inhalt in _APP else " # "
