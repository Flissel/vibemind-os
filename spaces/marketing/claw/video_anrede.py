"""Anrede im Sprechtext der Video-Werkbank (27.12.2026): passt sie zur Video-Vorgabe `anrede` (du oder sie)?
Mechanisch, nur Standardbibliothek, kein Modell und kein Log.

Gezaehlt wird nur Eindeutiges: ein uebersehener Fall ist billiger als ein Fehlalarm, denn der kostet eine zweite
Frage an das Modell und endet in einem Hinweis, mit dem der Betreiber nichts anfangen kann. Darum zaehlen nicht:
Text in Anfuehrungszeichen (woertliche Rede; ein fehlendes Schlusszeichen reicht bis zum Textende), "Sie" und "Ihr"
dort, wo ein Satz beginnen kann (dort sind sie auch dritte Person), und feste Wendungen wie "per Du".
"""
from __future__ import annotations

import re

ANFANG = "Die Anrede passt nicht:"

_REDE = re.compile(
    r"„[^“”\"]*(?:[“”\"]|\Z)|“[^“”\"]*(?:[“”\"]|\Z)|[»«][^«»]*(?:[«»]|\Z)|[›‹][^‹›]*(?:[‹›]|\Z)"
    r"|(?<!\d)\"[^\"]*(?:\"|\Z)"                       # nicht das Zollzeichen in 27"
    r"|‚.*?(?:[‘’'](?!\w)|\Z)|(?<!\w)‘.+?’(?!\w)|(?<!\w)'.+?'(?!\w)", re.DOTALL)
_WENDUNG = re.compile(r"\b[Aa]uf [Dd]u und [Dd]u\b|\b[Mm]ein und Dein\b"
                      r"|\b(?:[Pp]er|[Bb]eim|[Zz]um|[Vv]om) (?:[Dd]u|Sie)\b")
_LUECKE = "…"      # steht fuer Herausgenommenes; danach kann ein Satz beginnen

# Ganze Woerter, nicht als Teil von Adressen und Zusammensetzungen (dein-konto.de, Du-Form)
_GRENZE_VOR, _GRENZE_NACH = r"(?<![\w@/.#-])", r"(?![\w@]|[-.]\w)"
_DU = re.compile(_GRENZE_VOR + r"(?:[Dd]u|[Dd]ich|[Dd]ir|[Dd]ein(?:e[mnrs]?|s|erseits|etwegen|esgleichen)?"
                 r"|[Ee]uch|[Ee]uer(?:e[mnrs]?|s)?|[Ee]ure(?:[mnrs]|rseits|twegen|sgleichen)?)" + _GRENZE_NACH)
_SIE = re.compile(_GRENZE_VOR + r"(?:Sie|Ihnen|Ihr(?:e[mnrs]?|erseits|etwegen|esgleichen|ige[mnrs]?)?)" + _GRENZE_NACH)

_SATZANFANG = re.compile(r"(?:\A|[.!?:…\n()\[\]])\W*\Z")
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


def anrede_fehler(sprechtext: str, anrede: str) -> list[str]:
    """Hoechstens ein Fehlersatz (beginnt mit ANFANG) mit dem ersten Wort der falschen Anrede und der verlangten Form;
    leer, wenn nichts Eindeutiges da ist oder `anrede` weder du noch sie ist. Wirft nie."""
    if not isinstance(sprechtext, str) or anrede not in ("du", "sie"):
        return []
    text = _WENDUNG.sub(_LUECKE, _REDE.sub(_LUECKE, sprechtext))
    for m in (_DU if anrede == "sie" else _SIE).finditer(text):
        davor = text[max(0, m.start() - 200):m.start()]      # reicht fuer beide Fragen, auch bei sehr langem Muell
        if _im_namen(davor, text[m.end():]) if m[0] == "du" else anrede == "du" and _am_satzanfang(davor):
            continue
        form = "Sie, Ihnen und Ihr" if anrede == "sie" else "du, dich, dir und dein"
        return [f"{ANFANG} Im Sprechtext steht „{m[0]}“. Sprich den Zuschauer nur mit {form} an."]
    return []


_Z = "[\"„“”»«‚‘’']?"      # ein Anfuehrungszeichen um das Wort
_WUNSCH = re.compile("|".join((
    r"\b(?:ge)?(?:duz|siez)(?:e|en|t|est|end|form)?\b",
    r"\banrede",
    r"\b(?:du|sie|ihr)[-‐‑–]?(?:form|ansprache)\b",
    r"(?:\A\W*|\b(?:in|der|die|bitte)\s+)(?:du|sie|ihr)\s+form\b",
    rf"\b(?:per|beim|zum|vom|im|ins|mit|kein)\s+{_Z}(?:du|sie)\b",        # "mit Sie": sonst hiesse es "mit Ihnen"
    r"\bmit\s+(?:euch|ihr|ihnen)\s+an(?:zu)?(?:sprechen|reden)\b",
    rf"\bauf\s+{_Z}(?:du\b|sie\b{_Z}\s+(?:um|wechseln|ändern))",
    r"\b(?:du|sie)(?:\s+(?:statt|anstatt|anstelle von)\s+|\s*,\s*nicht\s+)(?:du|sie)\b",
    r"\bstatt\s+(?:du|sie)\b\W+(?:\w+\W+)?(?:du|sie)\b",
    "[\"„“»‚‘'](?:du|sie|ihr)[\"“”«‘’']",
    r"\A\W*(?:(?:bitte|lieber|besser|nur|immer|überall)\W+)*(?:du|sie)(?:\W+bitte)?\W*\Z",
)), re.IGNORECASE)


def wunsch_nennt_anrede(wunsch: str) -> bool:
    """Sagt der Wunsch des Betreibers etwas zur Anrede ("bitte duzen", "per Sie", "Du-Form")? Dann geht er der Vorgabe
    vor. Ein Wunsch, der selbst nur in Du- oder Sie-Form geschrieben ist ("mach du das kürzer"), zaehlt nicht."""
    return isinstance(wunsch, str) and bool(_WUNSCH.search(wunsch))
