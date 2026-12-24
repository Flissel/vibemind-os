"""Welche App ein Desktop-Auftrag meint, als Schlüssel für den Starter des zweiten Ausführers.

Der Starter (``spaces/desktop/starter/zielapp.py``) kennt zu jedem Schlüssel das Programm; ein Test hält beide
Tabellen gleich. Geraten wird nie:

- Nennt der Satz Wörter zweier Apps, ist es keine, auch wenn eine davon nur im Text steht, der geschrieben werden soll.
  Ausgenommen ist, was in Anführungszeichen steht: Das ist sicher nur Text.
- Die eine App zählt nur, wo eine Anweisung am Anfang des Satzes sie nennt (``_ANWEISUNG``): eine Befehlsform („Öffne
  Word“, „In Excel schreibe …“), eine Bitte („bitte“, „kannst du“, „ich möchte“), „Word: …“ oder kurz „Word
  öffnen“ und „Word“. „Schreibe Hallo, die Zahlen stehen in Excel“ und „In Excel findest du die Zahlen“ erwähnen Excel
  nur. Was in keine dieser Formen passt, nennt keine App.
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
_BEGINN = r"(?:(?:bitte|mal|jetzt|nun|ok|okay|hey|du|please|now|,) )*"
_BITTE = r"(?:bitte|please|(?:kannst|könntest|würdest) du|ich (?:möchte|will)|(?:can|could|will) you)"
_SAGEN = (r"(?:(?:schreib|tipp|antwort|sag|send|schick|frag|teil|erzähl|erklär|meld|notier|diktier|such|find)\w*"
          r"|gib|type|write|answer|reply|tell|search)")
_AUSSAGE = (r"(?:ich|du|er|sie|es|wir|ihr|man|bin|bist|ist|sind|war|waren|steht|stehen|liegt|liegen|hat|habe|haben|gibt"
            r"|fehlt|fehlen)")
_NICHT = r"(?:nicht|nie|niemals|kein\w*|kann|können|not|never)"
_WORT = r"(?![,:] )[^ ]+"

# Befehlsformen, je Gruppe zuerst die eindeutigen, dann die, die auch ein Hauptwort sein können.
_SCHREIBEN = (r"(?:(?:schreib|trag|übertrag|füg|fueg|setz)e?|tippe|gib|type|write|put)", r"(?:tipp|enter|insert)")
_AENDERN = (r"(?:(?:lösch|loesch|entfern|markier|formatier|sortier|berechn|leg|erstell|kopier|verschieb|öffn|oeffn)e?"
            r"|speichere|ändere|aendere|create)", r"(?:speicher|delete|select|format|sort|save|copy|open)")
_NEHMEN = (r"(?:(?:öffn|oeffn|benutz|nutz|verwend|leg|erstell|mach|hol|bring|geh|schliess|bearbeit)e?"
           r"|starte|speichere|nimm|wechsle|create|make|go)",
           r"(?:start|speicher|wechsel|open|launch|use|save|switch|close|edit)")
_SUCHEN = r"(?:such|(?:find|ersetz|rechn|zähl|zeichn)e?|klicke)", r"(?:suche|klick|search|replace|click)"
_KLAR, _HAUPTWORT = ("(?:" + "|".join(teil) + ")" for teil in zip(_SCHREIBEN, _AENDERN, _NEHMEN, _SUCHEN))
# „Suche in Excel nach Müller“ ist ein Befehl, „Suche in Excel dauert lange“ nicht.
_WEITER = (r"(?= (?::|#|und|and|bitte|please|nach|for|unter|als|as|die|den|das|eine?n?|the|an?|\d[^ ]*)(?: |$)|$)")
_TUN = (r"(?:(?:ein|aus|an|hin|hinzu|rein)?(?:schreib|tipp|trag|füg|setz|geb|lösch|entfern|markier|formatier|sortier"
        r"|berechn|rechn|leg|erstell|kopier|verschieb|öffn|such|ersetz|zeichn|mach|schliess)en|speichern|ändern)")
_OEFFNEN = r"(?:öffnen|starten|nehmen|benutzen|anlegen|erstellen|speichern)"
_DAVOR_TUN = rf"(?:(?!(?:{_AUSSAGE}|{_NICHT}) ){_WORT} )"
_ENDE = r"(?= bitte$|$)"


def _befehl(verben: tuple[str, str], rest: str) -> str:
    klar, hauptwort = verben
    return rf"{klar} {rest}|{hauptwort} {rest}{_WEITER}"


_ANWEISUNG = re.compile(rf"{_BEGINN}(?:(?:{_BITTE} {_FUELL})?(?:" + "|".join((
    # „Schreibe im Editor …“, „Öffne Word …“, „Lege ein neues Word-Dokument an“
    _befehl((_KLAR, _HAUPTWORT), _FUELL + _ORT),
    _befehl(_NEHMEN, rf"{_FUELL}(?:(?:zu|zum|zur|nach|to) )?{_GENANNT}"),
    # „Schreibe Hallo in Word“: nur ein Wort oder ein Zitat, und danach kommt nichts mehr vom Text
    rf"(?:{'|'.join(_SCHREIBEN)}) {_FUELL}(?:(?:eine?|einen|an?) )?(?!{_AUSSAGE} ){_WORT} {_ORT}"
    r"(?= (?:ein|rein|hinein|bitte|und|and|please|,)(?: |$)|$)",
    # „Lösche die erste Zeile in Excel“: solche Verben haben keinen Text, der die App nur erwähnen könnte
    _befehl(_AENDERN, rf"(?:(?!(?:und|and|oder|or|in|im|ins|into|{_SAGEN}|{_AUSSAGE}) ){_WORT} ){{1,4}}{_ORT}"),
    # „Word: …“, „In Excel: …“ oder nur „Word“
    rf"{_ORT}(?= :)|{_GENANNT}(?= :|$)",
    # „In Excel schreibe …“, aber nicht „In Excel suche ich …“
    rf"{_ORT} (?!(?:{_WORT} )*ich(?: |$)){_FUELL}(?:{_KLAR}(?= )|{_HAUPTWORT}(?= ){_WEITER})",
    # „In Excel Summe berechnen“, „In Excel eine neue Tabelle anlegen“: Mehr Wörter nur nach „eine“, „die“ und so weiter,
    # sonst ist es vielleicht eine Aussage wie „In Excel lernt Erika Zeilen löschen“.
    rf"{_ORT} (?:{_DAVOR_TUN}?|(?=(?:eine?[nmrs]?|die|den|das|neue[nmrs]?|\d[^ ]*) ){_DAVOR_TUN}{{2,4}}){_TUN}{_ENDE}",
    rf"{_GENANNT} {_OEFFNEN}(?: und {_DAVOR_TUN}{{0,4}}{_TUN})?{_ENDE}",
)) + ")|" + "|".join((
    # „Kannst du in Excel …“, „In Word bitte …“, „Kannst du Word öffnen …“
    rf"(?:{_BITTE} {_FUELL}{_ORT}|{_ORT} (?:bitte|please))(?! {_AUSSAGE} )(?! ,)(?!(?: {_WORT})* (?:{_NICHT}|ich|du|man|you)(?: |$))",
    rf"{_BITTE} {_FUELL}{_GENANNT} {_OEFFNEN}(?= (?:und|and|bitte|,|:)(?: |$)|$)",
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
