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


# --- Wunsch des Betreibers ------------------------------------------------------------------------------------------
# Grosszuegig: ein Treffer zu viel laesst nur eine Pruefung aus, einer zu wenig verwirft, was der Betreiber wollte.
# Gelesen wird aber auch die Beschreibung eines Auftrags: ein laengerer Text, der oft selbst in Du- oder Sie-Form
# steht. Darum zaehlt ein blosses "du" oder "Sie" nur dort, wo es keine gewoehnliche Anrede sein kann. Vor einem
# Satzende ist das nach einer Aufforderung wie "sag" oder "schreib" so; ein kleines "sie" ist dort die Szene oder Figur.

_Z = "[\"„“”»«‚‘’']?"      # ein Anfuehrungszeichen um das Wort
_DU_WORT, _SIE_WORT = rf"{_Z}\b(?:du|dich|dir|dein)\b{_Z}", rf"{_Z}\b(?:sie|ihnen)\b{_Z}"
_DU_SIE, _DU_SIE_KLEIN = rf"{_Z}\b(?:du|(?-i:Sie))\b{_Z}", rf"{_Z}\b(?:du|sie)\b{_Z}"
_BEGINN = r"(?:\A|[.!?:;,\n(–—])\W{0,4}"            # Beginn eines Satzes oder Satzteils
_ENDE = r"(?=\s*(?:[^\w\s]|\Z))"                     # sein Ende
_FUELL = r"(?:(?:bitte|überall|hier|lieber|eher|besser|gern|gerne|immer|nur|doch|einfach|durchgehend|das|ein)\s+)*"
_NUTZEN = r"(?:verwenden|benutzen|nehmen|sagen|schreiben|lassen|beibehalten)"
_GILT = r"(?:ist|bleibt|passt|wäre|geht|klingt|wirkt|reicht|soll)"


def _beide(davor: str, mitte: str) -> tuple[str, str]:
    """Du-Form und Sie-Form nebeneinander, in beiden Reihenfolgen."""
    return tuple(rf"{davor}{a}{mitte}{b}" for a, b in ((_DU_WORT, _SIE_WORT), (_SIE_WORT, _DU_WORT)))


_BENANNT = (                                          # "bitte duzen", "die Anrede ändern", "Du-Form", "„dir“ ist gut"
    r"\b(?:ge)?(?:duz|siez)(?:e|en|t|est|end|form)?\b",
    r"\banrede",
    r"\b(?:du|sie|ihr)[-‐‑–]?(?:form|ansprache)\b",
    r"(?:\A\W*|\b(?:in|der|die|bitte)\s+)(?:du|sie|ihr)\s+form\b",
    "[\"„“»‚‘'](?:du|dich|dir|deine?|sie|ihnen|ihre?|euch|euer)[\"“”«‘’']",
)
_NUR_DAS_WORT = (                                     # der ganze Wunsch ("lieber Du") oder ein Satzteil ("eher du")
    r"\A\W*(?:(?:bitte|lieber|besser|nur|immer|überall)\W+)*(?:du|sie)(?:\W+bitte)?\W*\Z",
    rf"\b(?:bitte|lieber|eher|besser|überall|durchgehend)\s+{_DU_SIE}{_ENDE}",
)
_NACH_VERHAELTNISWORT = (                             # "per Sie", "bei Du bleiben", "zu Sie ändern"; sonst hiesse es
    rf"\b(?:per|beim|bei|zum|zu|vom|von|im|ins|mit|kein)\s+{_Z}(?:du|sie)\b",      # "mit Ihnen", "zu dir"
    rf"\b(?:in|ein|einem|eines)\s+{_Z}du\b",
    rf"\bein(?:em|es)?\s+{_Z}(?-i:Sie)\b",
    rf"\b(?:schreib|sprich|text|formulier)\w*\s+{_FUELL}in\s+{_DU_SIE}",             # nicht "Wir investieren in Sie"
    rf"\bauf\s+{_Z}(?:du\b|sie\b{_Z}\s+(?:um|wechseln|ändern))",
    r"\bmit\s+(?:euch|ihr|ihnen|dir)\s+an(?:zu)?(?:sprechen|reden)\b",
    rf"\b(?:sprich|sprecht|rede|redet)\b[^.!?\n]*\bmit\s+{_Z}(?:euch|ihr|ihnen|dir)\b{_Z}\s+an\b{_ENDE}",
)
_GEGENUEBER = (                                       # "du und nicht Sie", "Sie durch du ersetzen", "statt Du bitte Sie"
    *_beide("", r"[\s,]+(?:bitte\s+)?(?:(?:und|aber)\s+)?"
                r"(?:nicht|kein|statt|anstatt|anstelle\s+von|als|oder|sondern|durch|gegen)\s+"),
    *_beide(r"\bstatt\s+", r"\W+(?:\w+\W+)?"),
)
_MIT_VERB = (                                         # "Sag bitte Sie", "Wir wollen Du", "Du ist okay", "Bitte Sie sagen"
    rf"\b(?:sage?|sagt|schreibe?|schreibt|benutze?|nutze?|verwende|nimm|nehmt|wähle?)\s+{_FUELL}{_DU_SIE}"
    rf"(?:{_ENDE}|(?=\s+(?:statt|anstatt|und\s+nicht|überall|durchgehend|zum|zu\s+den)\b))",
    rf"\b(?:wir|ich)\s+(?:wollen|will|möchten?|hätten?|nehmen?|bevorzugen?)\s+{_FUELL}{_DU_SIE}{_ENDE}",
    rf"(?<!\bwie )(?<!\bals ){_Z}\bdu\b{_Z}\s+{_GILT}\b",
    rf"(?<!, )\b(?:bitte|überall|hier|das|lieber)\s+{_DU_SIE_KLEIN}\s+{_GILT}\b",       # nicht ", das Sie passt"
    rf"{_BEGINN}{_DU_SIE_KLEIN}\s+(?:ist|wäre)\s+(?:okay|ok|in\s+ordnung|gewollt|erlaubt|pflicht)\b",
    rf"\b(?:bitte|überall|hier|lieber|eher|besser|nicht)\s+{_DU_SIE_KLEIN}\s+(?:{_NUTZEN}|nutzen)\b",
    # ohne "nutzen" und nicht nach einem Komma: "das Bild, das Sie verwenden"
    rf"(?<!, )\bdas\s+{_DU_SIE_KLEIN}\s+{_NUTZEN}\b",
    # nur als ganzer Satz, nicht "was immer Sie sagen" oder "Sie sagen: Das geht nicht"
    rf"{_BEGINN}(?:(?:immer|nur)\s+)?{_DU_SIE_KLEIN}\s+(?:{_NUTZEN}|nutzen)\s*(?:[.!]|\Z)",
)
_WUNSCH = re.compile("|".join(_BENANNT + _NUR_DAS_WORT + _NACH_VERHAELTNISWORT + _GEGENUEBER + _MIT_VERB),
                     re.IGNORECASE)


def wunsch_nennt_anrede(wunsch: str) -> bool:
    """Sagt der Betreiber etwas zur Anrede ("bitte duzen", "per Sie", "Sag Du")? Dann geht das der Vorgabe vor. Ein
    Text, der selbst nur in Du- oder Sie-Form geschrieben ist ("mach du das kürzer"), zaehlt nicht, auch kein
    laengerer wie die Beschreibung eines Auftrags."""
    return isinstance(wunsch, str) and bool(_WUNSCH.search(wunsch))
