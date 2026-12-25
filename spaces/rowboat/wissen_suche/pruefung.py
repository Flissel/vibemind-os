"""Datenschutz-Pruefung vor der Aufnahme einer Notiz ins Gedaechtnis.

Eine Notiz geht nur dann an ein Sprachmodell, wenn diese Pruefung nichts findet. Sie sucht nach
Adressen (IP, Mail, Rechnernamen, Post), Telefon- und Registernummern, Schluesseln, zufaellig
aussehenden Zeichenketten, Schlagworten zu Aemtern, Gesundheit und Geld sowie nach den Woertern der
Sperrliste (Namen von Personen und Kunden). Zurueck kommen nur Stichworte fuer den Grund, nie der
gefundene Wert.

Die Sperrliste liegt NICHT im Repo (es ist oeffentlich), sondern als Datei beim Dienst: ein Eintrag
je Zeile, ``#`` leitet einen Kommentar ein. Ein einzelnes Wort trifft als ganzes Wort, als Teil eines
zusammengesetzten Bezeichners (``kundeNameId``) und mit Genitiv-s; ein Eintrag aus mehreren Woertern
trifft als Wortfolge. Projektnamen, die wie Vornamen aussehen, stehen einfach nicht in der Liste.

Die Regeln sind die aus der Messung vom 25.12.2026: im Zweifel ausschliessen.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

# Bei jeder Aenderung der Regeln hochzaehlen: die Aufnahme prueft dann alle Notizen neu.
REGEL_FASSUNG = "1"


class SperrlisteFehlt(RuntimeError):
    """Die Datei mit den gesperrten Namen fehlt: ohne sie wird nichts aufgenommen."""


RX = {
    "ip": re.compile(
        r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)"          # auch am Satzende (Punkt danach)
        r"|(?<!\d)(?:\d{1,3}_){3}\d{1,3}(?!\d)"
        r"|`\.\d{1,3}`"),
    "ipv6": re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){4,7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])"
                       r"|(?<![\w:])::1(?![\w:])"),
    "email": re.compile(
        r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
        r"|(?<![\w.])@[A-Za-z0-9\-]+\.(?:de|com|net|org|io|ai|dev|app|eu|ch|at|info|me|co|space|cloud|online"
        r"|shop|tech|xyz)\b"),
    "hostname": re.compile(
        # host.docker.internal ist ein allgemeiner Name von Docker und sagt nichts ueber diesen Rechner.
        r"(?i:\.ts\.net\b|\btail[0-9a-f]{4,}\b|\b(?!host\.docker\.internal\b)[a-z0-9\-]+\."
        r"(?:lan|local|fritz\.box|(?<!host\.docker\.)internal)\b|\blocalhost\b)"
        r"|\b(?:DESKTOP|LAPTOP|WIN)-[A-Z0-9]{5,}\b"),
    "telefon": re.compile(r"(?<![\w.\-/:])(?:\+\d{1,3}[ \-/]?\(?\d{2,5}\)?|\(?0\d{2,5}\)?)[ \-/]\d{3,}"
                          r"(?:[ \-/]?\d{2,})*(?!\w)"),
    "schluessel": re.compile(
        r"\beyJ[A-Za-z0-9_\-]{10,}"
        r"|\b(?:sk|pk|rk|ghp|gho|ghs|xox[abprs]|glpat|AKIA|AIza)[-_]?[A-Za-z0-9_\-]{12,}"
        r"|-----BEGIN [A-Z ]*KEY-----"
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|(?i:passwor[dt]|kennwort|secret|token|api[_-]?key)\s*[=:]\s*[\"']?[A-Za-z0-9+/_\-]{8,}"),
    "anschrift": re.compile(r"\b\d{5}[ \t]+[A-ZÄÖÜ][a-zäöüß]{2,}"
                            r"|(?i:[A-Za-zäöüß\-]{3,}(?:straße|strasse|str\.|allee|gasse)[ \t]+\d+)"),
    "nummer": re.compile(
        r"(?<!\d)(?!1[5-9]\d{11}(?!\d))(?!20\d\d[01]\d[0-3]\d[0-2]\d[0-5]\d[0-5]\d(?!\d))\d{9,}(?!\d)"
        r"|\b(?:HRB|HRA)\s*\d+"
        r"|(?i:\b(?:kunden|steuer|vertrags|versicherungs|sozialversicherungs|akten|mitglieds|bg"
        r"|bedarfsgemeinschafts)[\- ]?(?:nummer|nr\.?)\s*[:=]?\s*[A-Z0-9][A-Z0-9\-/ ]{4,})"
        r"|\b[A-Z]{2}\d{2}(?: ?\d{4}){3,}"),
    "persoenlich": re.compile(
        r"(?i)\b(?:jobcenter|arbeitsagentur|agentur für arbeit|finanzamt|krankenkasse|krankschreib\w*|arzt\w*"
        r"|ärzt\w*|bürgergeld|einstiegsgeld|arbeitslos\w*|steuererklär\w*|kontostand|schulden|insolvenz\w*"
        r"|gehalt|gehalts\w*|rentenversicherung|therapie\w*|bewerbung\w*|lebenslauf\w*)\b"),
}


# Zeilen des Doku-Generators im Kopf einer Notiz: Git-Commit bzw. Inhalts-Hash der Grundlage. Keine
# Geheimnisse; sie werden vor der Pruefung entfernt (sonst bliebe jede Doku-Notiz draussen).
_KOPF = re.compile(r'^(?:commit|grundlage): "[0-9a-f]{16,40}"[ \t]*$', re.M)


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


def _woerter(text: str) -> set[str]:
    woerter: set[str] = set()
    for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", text):
        woerter.add(w.lower())
        for teil in re.findall(r"[A-ZÄÖÜ][a-zäöüß]+|[a-zäöüß]+|[A-ZÄÖÜ]+(?![a-zäöüß])", w):
            woerter.add(teil.lower())
    return woerter | {w[:-1] for w in woerter if w.endswith("s") and len(w) > 3}


def _hat_namen(text: str, sperrwoerter: frozenset[str]) -> bool:
    if not sperrwoerter:
        return False
    if _woerter(text) & sperrwoerter:
        return True
    folgen = [s for s in sperrwoerter if " " in s]
    if not folgen:
        return False
    flach = " " + " ".join(re.findall(r"[a-zäöüß0-9]+", text.lower())) + " "
    return any(" " + " ".join(s.split()) + " " in flach for s in folgen)


def gruende(text: str, sperrwoerter: frozenset[str] = frozenset()) -> list[str]:
    """Stichworte, aus denen der Text draussen bleiben muss; leer = sauber."""
    text = _KOPF.sub("", text)
    gefunden = [name for name, rx in RX.items() if rx.search(text)]
    if _zufall(text):
        gefunden.append("zufallswert")
    if _hat_namen(text, sperrwoerter):
        gefunden.append("name")
    return gefunden


def sperrliste_laden(datei: str | Path) -> frozenset[str]:
    try:
        zeilen = Path(datei).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SperrlisteFehlt(f"Sperrliste {datei} nicht lesbar ({type(exc).__name__})") from None
    eintraege = (" ".join(z.split("#", 1)[0].lower().split()) for z in zeilen)
    return frozenset(e for e in eintraege if e)


def regel_stand(sperrwoerter: frozenset[str]) -> str:
    """Kennung fuer Regeln + Sperrliste: aendert sie sich, wird jede Notiz neu geprueft."""
    roh = REGEL_FASSUNG + "\n" + "\n".join(sorted(sperrwoerter))
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:16]
