"""Anrede im Sprechtext der Video-Werkbank (27.12.2026): passt sie zur Video-Vorgabe `anrede` (du oder sie)?
Mechanisch, nur Standardbibliothek, kein Modell und kein Log.

Gezaehlt wird nur Eindeutiges: ein uebersehener Fall ist billiger als ein Fehlalarm, denn der kostet eine zweite
Frage an das Modell und endet in einem Hinweis, mit dem der Betreiber nichts anfangen kann. Darum zaehlen nicht:
Text in Anfuehrungszeichen (woertliche Rede; ein fehlendes Schlusszeichen reicht bis zum Textende), "Sie" und "Ihr"
dort, wo ein Satz beginnen kann (dort sind sie auch dritte Person), feste Wendungen wie "per Du" und "das Du" als
Hauptwort.
"""
from __future__ import annotations

import re

ANFANG = "Die Anrede passt nicht:"
TEXT_MAX = 5000      # laenger ist kein Sprechtext (hoechstens 110 Woerter); die Laenge meldet eine andere Regel

_REDE = re.compile(
    r"„[^“”\"]*(?:[“”\"]|\Z)|“[^“”\"]*(?:[“”\"]|\Z)|[»«][^«»]*(?:[«»]|\Z)|[›‹][^‹›]*(?:[‹›]|\Z)"
    r"|(?<!\d)\"[^\"]*(?:\"|\Z)"                       # nicht das Zollzeichen in 27"
    r"|‚.*?(?:[‘’'](?!\w)|\Z)|(?<!\w)‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)", re.DOTALL)
_WENDUNG = re.compile(r"\b[Aa]uf [Dd]u und [Dd]u\b|\b[Mm]ein und Dein\b"
                      r"|\b(?:[Pp]er|[Bb]eim|[Zz]um|[Vv]om) (?:[Dd]u|Sie)\b"
                      r"|\b[Kk]?[Ee]in(?:em|es)? (?:Du|Sie)\b(?!-)")
# "das Du" als Hauptwort ("dem Team das Du anbieten"). Mit Komma davor ist es ein Nebensatz und damit Anrede ("das
# Programm, das Du nutzt", "der Plan, mit dem Sie starten"): dann ist die erste Gruppe gefuellt.
_HAUPTWORT = re.compile(r"(,\s*(?:(?:an|auf|aus|bei|für|gegen|hinter|in|mit|nach|neben|über|um|unter|von|vor|zu"
                        r"|zwischen)\s+)?)?\b(?:[Dd]as|[Dd]em)\s+(?:Du|Sie)\b(?!-)")
_LUECKE = "…"      # steht fuer Herausgenommenes; danach kann ein Satz beginnen

# Ganze Woerter, nicht als Teil von Adressen und Zusammensetzungen (dein-konto.de, Du-Form)
_GRENZE_VOR, _GRENZE_NACH = r"(?<![\w@/.#-])", r"(?![\w@]|[-.]\w)"
_DU = re.compile(_GRENZE_VOR + r"(?:[Dd]u|[Dd]ich|[Dd]ir|[Dd]ein(?:e[mnrs]?|s|erseits|etwegen|esgleichen)?"
                 r"|[Ee]uch|[Ee]uer(?:e[mnrs]?|s)?|[Ee]ure(?:[mnrs]|rseits|twegen|sgleichen)?)" + _GRENZE_NACH)
_SIE = re.compile(_GRENZE_VOR + r"(?:Sie|Ihnen|Ihr(?:e[mnrs]?|erseits|etwegen|esgleichen|ige[mnrs]?)?)" + _GRENZE_NACH)

_SATZANFANG = re.compile(r"(?:\A|[.!?:;…\n()\[\]]|\s[-–—](?=\s))\W*\Z")
# Abkuerzungen, nach denen der Satz sicher weitergeht (anders als usw. oder u. a.)
_ABKUERZUNG = re.compile(r"(?<!\w)(?:z\.\s?B|d\.\s?h|bzw|ggf|inkl|evtl|bspw)\.\s*\Z", re.IGNORECASE)
_WORT_DAVOR = re.compile(r"(?<!\w)[^\W\d_]\w*\s\Z")


def _am_satzanfang(davor: str) -> bool:
    """Kann nach `davor` ein Satz beginnen? Im Zweifel ja."""
    return bool(_SATZANFANG.search(davor)) and not _ABKUERZUNG.search(davor)


def _im_namen(davor: str, danach: str) -> bool:
    """Steht ein kleines "du" zwischen zwei grossen Woertern mitten im Satz (Café du Nord)?"""
    wort = _WORT_DAVOR.search(davor)
    return bool(wort and wort[0][0].isupper() and danach[:1] == " " and danach[1:2].isupper()
                and not _am_satzanfang(davor[:wort.start()]))


def _eindeutig(wort: str, davor: str, danach: str) -> bool:
    """Ist `wort` an dieser Stelle sicher eine Anrede?"""
    if wort == "du":
        return not _im_namen(davor, danach)
    if _SIE.fullmatch(wort):
        return not _am_satzanfang(davor)
    return True


def anrede_fehler(sprechtext: str, anrede: str) -> list[str]:
    """Hoechstens ein Fehlersatz (beginnt mit ANFANG) mit dem ersten Wort der falschen Anrede und der verlangten Form;
    leer, wenn nichts Eindeutiges da ist, der Text laenger als TEXT_MAX oder `anrede` weder du noch sie ist. Wirft
    nie."""
    if not isinstance(sprechtext, str) or len(sprechtext) > TEXT_MAX or anrede not in ("du", "sie"):
        return []
    text = _WENDUNG.sub(_LUECKE, _REDE.sub(_LUECKE, sprechtext))
    text = _HAUPTWORT.sub(lambda m: m[0] if m[1] else _LUECKE, text)
    falsch, form = (_DU, "Sie, Ihnen und Ihr") if anrede == "sie" else (_SIE, "du, dich, dir und dein")
    for m in falsch.finditer(text):
        if _eindeutig(m[0], text[:m.start()], text[m.end():]):
            return [f"{ANFANG} Im Sprechtext steht „{m[0]}“. Sprich den Zuschauer nur mit {form} an. "
                    "Wörtliche Rede gehört in Anführungszeichen."]
    return []


_Z = "[\"„“”»«‚‘’']?"      # ein Anfuehrungszeichen um das Wort
_W = rf"{_Z}\b(?:du|dich|dir|dein|sie|ihnen)\b{_Z}"
# Grosszuegig: ein Treffer zu viel laesst nur eine Pruefung aus, einer zu wenig verwirft, was der Betreiber wollte.
_WUNSCH = re.compile("|".join((
    r"\b(?:ge)?(?:duz|siez)(?:e|en|t|est|end|form)?\b",
    r"\banrede",
    r"\b(?:du|sie|ihr)[-‐‑–]?(?:form|ansprache)\b",
    r"(?:\A\W*|\b(?:in|der|die|bitte)\s+)(?:du|sie|ihr)\s+form\b",
    rf"\b(?:per|beim|zum|vom|in|im|ins|mit|kein)\s+{_Z}(?:du|sie)\b",        # "mit Sie": sonst hiesse es "mit Ihnen"
    r"\bmit\s+(?:euch|ihr|ihnen)\s+an(?:zu)?(?:sprechen|reden)\b",
    rf"\bauf\s+{_Z}(?:du\b|sie\b{_Z}\s+(?:um|wechseln|ändern))",
    # "du und nicht Sie", "lieber Sie als du", "Du bitte statt Sie"
    rf"{_W}[\s,]+(?:bitte\s+)?(?:(?:und|aber)\s+)?(?:nicht|statt|anstatt|anstelle\s+von|als|oder|sondern)\s+{_W}",
    # "Bitte überall Sie verwenden", "Das Du ist gewollt"
    rf"(?:\A\W*|\b(?:bitte|überall|hier|das|lieber|immer|nur)\s+){_W}\s+"
    r"(?:verwenden|benutzen|nehmen|sagen|lassen|beibehalten|ist|bleibt|passt)\b",
    rf"\b(?:bitte|überall|hier|lieber|immer|nur)\s+{_W}\s+nutzen\b",      # nicht "das Bild, das Sie nutzen"
    rf"\b(?:nutze|benutze|verwende|nimm)\s+(?:(?:bitte|überall|hier|lieber|das)\s+)*{_Z}(?:du|(?-i:Sie))\b",
    r"\bstatt\s+(?:du|sie)\b\W+(?:\w+\W+)?(?:du|sie)\b",
    "[\"„“»‚‘'](?:du|dich|dir|deine?|sie|ihnen|ihre?|euch|euer)[\"“”«‘’']",
    r"\A\W*(?:(?:bitte|lieber|besser|nur|immer|überall)\W+)*(?:du|sie)(?:\W+bitte)?\W*\Z",
)), re.IGNORECASE)


def wunsch_nennt_anrede(wunsch: str) -> bool:
    """Sagt der Wunsch des Betreibers etwas zur Anrede ("bitte duzen", "per Sie", "Du-Form")? Dann geht er der Vorgabe
    vor. Ein Wunsch, der selbst nur in Du- oder Sie-Form geschrieben ist ("mach du das kürzer"), zaehlt nicht."""
    return isinstance(wunsch, str) and bool(_WUNSCH.search(wunsch))
