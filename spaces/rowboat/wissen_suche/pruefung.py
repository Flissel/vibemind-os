"""Datenschutz-Pruefung vor der Aufnahme einer Notiz ins Gedaechtnis.

Eine Notiz geht nur dann an ein Sprachmodell, wenn diese Pruefung nichts findet. Sie sucht nach
Adressen (IP, Mail, Rechnernamen, Post), Telefon- und Registernummern, Schluesseln, zufaellig
aussehenden Zeichenketten, Schlagworten zu Aemtern, Gesundheit und Geld sowie nach den Eintraegen
der Sperrliste (Namen von Personen und Kunden). Zurueck kommen nur Stichworte fuer den Grund, nie der
gefundene Wert.

Die Sperrliste liegt NICHT im Repo (es ist oeffentlich), sondern als Datei beim Dienst: ein Eintrag
je Zeile, ``#`` leitet einen Kommentar ein. Verglichen wird ohne Gross-/Kleinschreibung, ohne Akzente
und mit Umschrift (ä = ae). Ein einzelnes Wort trifft als ganzes Wort, als Teil eines
zusammengesetzten Bezeichners (``kundeNameId``), mit Genitiv-s und, ab sechs Buchstaben, auch mitten
in einem Wort. Ein Eintrag aus mehreren Teilen (``Erika Muster``, ``mueller-luedenscheidt``,
``beispiel.de``) trifft als Wortfolge, auch umgekehrt. Projektnamen, die wie Vornamen aussehen,
stehen einfach nicht in der Liste.

Grundsatz: im Zweifel ausschliessen. Nicht gesperrt wird, was nichts ueber Rechner oder Personen
sagt: Adressen des eigenen Rechners (127.x, 0.0.0.0, ``localhost``, ``::1``), ``host.docker.internal``
und die Kopfzeilen des Doku-Generators. Die Pruefung ist kein Beweis: was sie nicht kennt (etwa eine
Anschrift ohne Postleitzahl und ohne "…straße/…weg", ein Passwort mitten im Satz), findet sie nicht. Deshalb gehoeren Namen in die Sperrliste und
Kundennotizen gar nicht erst in einen freigegebenen Ordner.
"""
from __future__ import annotations

import functools
import hashlib
import re
import unicodedata
from pathlib import Path

# Bei jeder Aenderung der Regeln hochzaehlen: die Aufnahme prueft dann alle Notizen neu.
REGEL_FASSUNG = "2"


class SperrlisteFehlt(RuntimeError):
    """Die Datei mit den gesperrten Namen fehlt: ohne sie wird nichts aufgenommen."""


_IP = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)"          # auch am Satzende (Punkt danach)
                 r"|(?<!\d)(?:\d{1,3}_){3}\d{1,3}(?!\d)"                   # in Variablennamen
                 r"|`\.\d{1,3}`")                                           # abgekuerztes letztes Oktett
_IPV6 = re.compile(
    r"(?<![\w:])(?:[0-9A-Fa-f]{1,4}:){4,7}[0-9A-Fa-f]{1,4}(?![\w:])"
    r"|(?<![\w:])(?:[0-9A-Fa-f]{1,4}:){1,7}:(?:[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{1,4}){0,6})?(?![\w:])")
_TELEFON = re.compile(r"(?<![\w.\-/:])(?:\+\d{1,3}[ \-/]?(?:\(0\)[ \-/]?)?\(?\d{2,5}\)?|\(?0\d{2,5}\)?)"
                      r"(?:[ \-/]\d{2,}){1,6}(?!\w)")
_UNC = r"\\\\[A-Za-z0-9\-]{2,}\\[A-Za-z0-9$\-]"

RX = {
    "email": re.compile(
        r"[\w.%+\-]{1,64}@[\w.\-]{1,255}\.[A-Za-z]{2,}"
        r"|(?i:[\w.%+\-]{1,64}\s?[(\[]\s?at\s?[)\]]\s?[\w.\-]{1,255}\.[a-z]{2,})"
        r"|(?<![\w.])@[A-Za-z0-9\-]{1,63}\.(?:de|com|net|org|io|ai|dev|app|eu|ch|at|info|me|co|space|cloud|online"
        r"|shop|tech|xyz)\b"),
    "hostname": re.compile(
        r"(?i:\.ts\.net\b|\btail[0-9a-f]{4,}\b"
        r"|(?<![.\w/\-])(?!host\.docker\.internal\b)[a-z0-9\-]{1,63}\."
        r"(?:lan|local|intern|internal|fritz\.box|home\.arpa)\b(?!\.[a-z]))"
        r"|\b(?:DESKTOP|LAPTOP|WIN)-[A-Z0-9]{5,}\b"
        r"|" + _UNC),
    "schluessel": re.compile(
        r"\beyJ[A-Za-z0-9_\-]{10,}"
        r"|\b(?:sk|pk|rk|ghp|gho|ghs|xox[abprs]|glpat|AKIA|AIza)[-_]?[A-Za-z0-9_\-]{12,}"
        r"|-----BEGIN [A-Z ]*KEY-----"
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bBearer\s+[A-Za-z0-9._\-]{8,}"
        r"|(?i:\b(?:passwor[dt]|kennwort|secret|token|api[_-]?key|pwd?)\s*[=:]\s*[\"']?"
        r"(?:[A-Za-z0-9+/_\-]{8,}|(?=\S{0,40}[\d!#$%&*+@^])\S{6,}))"),
    "anschrift": re.compile(
        r"(?<!Port )\b\d{5}[ \t]+(?!(?:Zeichen|Bytes?|Tokens?|Zeilen|Dateien|Notizen|Aufrufe|Abschnitte|Eintr\w+"
        r"|Sekunden|Millisekunden|Euro|Schritte|Tests?|Stellen|Vektoren|Dimensionen|Anfragen|Nachrichten"
        r"|Datens\w+|Kilobyte|Megabyte|Punkte|Mal)\b)[A-ZÄÖÜ][a-zäöüß]{2,}"
        r"|(?i:(?<![a-zäöüß\-])[a-zäöüß\-]{3,40}(?:straße|strasse|str\.|allee|gasse|weg)[ \t]+\d+)"),
    "nummer": re.compile(
        # ausgenommen: Unix-Zeit in Sekunden (10 Ziffern) und Millisekunden (13), Zeitstempel JJJJMMTThhmmss
        r"(?<!\d)(?!1[5-9]\d{8}(?!\d))(?!1[5-9]\d{11}(?!\d))(?!20\d\d[01]\d[0-3]\d[0-2]\d[0-5]\d[0-5]\d(?!\d))"
        r"\d{9,}(?!\d)"
        r"|\b(?:HRB|HRA)\s*\d+"
        r"|\b(?:\d{4}[ \-]){3}\d{4}\b"                                     # Kartennummer
        r"|(?i:\b(?:kunden|steuer|vertrags|versicherungs|sozialversicherungs|akten|mitglieds|bg"
        r"|bedarfsgemeinschafts)[\- ]?(?:nummer|nr\.?|id)\s*[:=]?\s*(?=[A-Z0-9\-/ ]{0,20}\d)[A-Z0-9][A-Z0-9\-/ ]{4,})"
        r"|\b[A-Z]{2}\d{2}(?: ?\d{4}){3,}"),                               # IBAN
    "persoenlich": re.compile(
        r"(?i)\b(?:jobcenter|arbeitsagentur|agentur für arbeit|finanzamt|krankenkasse|krankschreib\w*"
        r"|krankenhaus\w*|(?:haus|zahn|fach|not|kinder|frauen|augen|haut|tier|betriebs|amts)?"
        r"(?:arzt|ärztin|ärzte)\w*|psychotherap\w*|therapie\w*"
        r"|bürgergeld|einstiegsgeld|arbeitslos\w*|steuererklär\w*|kontostand|(?<!technische )schulden"
        r"|insolvenz\w*|inkasso\w*"
        r"|schufa|kredit\w*|gehalt|gehalts\w*|lohn|lohnabrechnung\w*|rentenversicherung"
        r"|bewerbung\w*|lebenslauf\w*)\b"
        r"|(?i:\bgeb(?:\.|oren)\s*(?:am\s*)?\d{1,2}\.\d{1,2}\.\d{2,4})"),
}

_EIGENER_RECHNER = re.compile(r"127\.\d{1,3}\.\d{1,3}\.\d{1,3}|0\.0\.0\.0|127_\d{1,3}_\d{1,3}_\d{1,3}")
_KOPF_ZEILE = re.compile(r'^(?:commit|grundlage): "[0-9a-f]{16,40}"[ \t]*\r?\n', re.M)
_KOPF_ENDE = re.compile(r"^---[ \t]*\r?$", re.M)


def ohne_kopf(text: str) -> str:
    """Entfernt die Zeilen ``commit:``/``grundlage:`` des Doku-Generators aus dem Kopf (Frontmatter).

    Das sind Git-Commit und Inhalts-Hash der Grundlage, keine Geheimnisse. Ohne diesen Schritt bliebe
    jede Doku-Notiz als "zufallswert" draussen, und jede neue Fassung der Doku kostete eine neue
    Aufnahme. Dieselben Zeilen weiter unten im Text bleiben stehen und werden geprueft.
    """
    if not text.startswith("---"):
        return text
    ende = _KOPF_ENDE.search(text, 3)
    if ende is None:
        return text
    return _KOPF_ZEILE.sub("", text[:ende.start()]) + text[ende.start():]


def _zufall(text: str) -> bool:
    """Lange, nach Zufall aussehende Zeichenkette (Schluessel, Kennung)?"""
    for s in re.findall(r"[A-Za-z0-9+]{16,}", text):
        ziffern = sum(c.isdigit() for c in s)
        gross = sum(c.isupper() for c in s)
        klein = sum(c.islower() for c in s)
        if len(s) >= 24 and re.fullmatch(r"[0-9a-fA-F]+", s):
            return True
        if ziffern >= 3 and (gross + klein) >= 3:
            return True
        if len(s) >= 24 and ziffern >= 1 and gross >= 3 and klein >= 3:
            return True
    return False


_UMSCHRIFT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _falten(text: str) -> str:
    """Klein, mit Umschrift, ohne Akzente: ``Müller``, ``Mueller`` und ``MÜLLER`` werden gleich."""
    text = unicodedata.normalize("NFC", text).lower().translate(_UMSCHRIFT)
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def _teile(eintrag: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", _falten(eintrag)))


@functools.lru_cache(maxsize=8)
def _eintraege(sperrwoerter: frozenset[str]) -> tuple[tuple[str, ...], ...]:
    return tuple(sorted({t for t in map(_teile, sperrwoerter) if t}))


def _hat_namen(text: str, sperrwoerter: frozenset[str]) -> bool:
    eintraege = _eintraege(sperrwoerter)
    if not eintraege:
        return False
    text = unicodedata.normalize("NFC", text)
    folge = [_falten(w) for w in re.findall(r"[^\W_]+", text)]
    woerter = set(folge)
    for w in re.findall(r"[^\W\d_]+", text):                # Teile zusammengesetzter Bezeichner
        woerter.update(_falten(t) for t in re.findall(r"[A-ZÄÖÜ][a-zäöüß]+|[a-zäöüß]+|[A-ZÄÖÜ]+(?![a-zäöüß])", w))
    woerter |= {w[:-1] for w in woerter if w.endswith("s") and len(w) > 3}

    def passt(wort: str, teil: str) -> bool:
        return wort == teil or wort == teil + "s"

    for eintrag in eintraege:
        if len(eintrag) == 1:
            teil = eintrag[0]
            if teil in woerter or (len(teil) >= 6 and any(teil in w for w in woerter)):
                return True
            continue
        n = len(eintrag)
        for richtung in (eintrag, eintrag[::-1]):
            for i in range(len(folge) - n + 1):
                if all(passt(folge[i + k], richtung[k]) for k in range(n)):
                    return True
    return False


def gruende(text: str, sperrwoerter: frozenset[str] = frozenset()) -> list[str]:
    """Stichworte, aus denen der Text draussen bleiben muss; leer = sauber."""
    text = ohne_kopf(text)
    gefunden = []
    if any(not _EIGENER_RECHNER.fullmatch(m.group(0)) for m in _IP.finditer(text)):
        gefunden.append("ip")
    if any(m.group(0) != "::1" for m in _IPV6.finditer(text)):
        gefunden.append("ipv6")
    if any(sum(c.isdigit() for c in m.group(0)) >= 8 for m in _TELEFON.finditer(text)):
        gefunden.append("telefon")
    gefunden += [name for name, rx in RX.items() if rx.search(text)]
    if _zufall(text):
        gefunden.append("zufallswert")
    if _hat_namen(text, sperrwoerter):
        gefunden.append("name")
    return gefunden


def sperrliste_laden(datei: str | Path) -> frozenset[str]:
    """Die Eintraege der Sperrliste, gefaltet (klein, Umschrift, ohne Akzente, Teile durch ein Leerzeichen)."""
    if not str(datei or "").strip():
        raise SperrlisteFehlt("SPERRLISTE_DATEI ist nicht gesetzt")
    try:
        zeilen = Path(datei).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as exc:
        raise SperrlisteFehlt(f"SPERRLISTE_DATEI {datei} nicht lesbar ({type(exc).__name__})") from None
    eintraege = (" ".join(_teile(z.split("#", 1)[0])) for z in zeilen)
    return frozenset(e for e in eintraege if e)


def regel_stand(sperrwoerter: frozenset[str]) -> str:
    """Kennung fuer Regeln + Sperrliste: aendert sie sich, wird jede Notiz neu geprueft."""
    roh = REGEL_FASSUNG + "\n" + "\n".join(" ".join(e) for e in _eintraege(sperrwoerter))
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:16]


def inhalts_summe(text: str) -> str:
    """Pruefsumme des Inhalts ohne die Kopfzeilen des Doku-Generators."""
    return hashlib.sha256(ohne_kopf(text).encode("utf-8", errors="replace")).hexdigest()
