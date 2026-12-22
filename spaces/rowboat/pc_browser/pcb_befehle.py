"""Browser-Brücke am PC: Befehle einordnen und Ergebnisse säubern (nur Standardbibliothek, kein I/O).

``einordnen`` prüft, was über die Brücke kommt (Form, Grenzen, erlaubte Befehle, Ziel von ``goto``) und
ordnet jeden Befehl einer Klasse zu. Ob Befehle der Klasse ``handeln`` laufen dürfen, entscheidet der Dienst
selbst, nicht dieses Modul. ``ausblenden`` ersetzt Werte, die wie ein Schlüssel aussehen, durch
``[ausgeblendet]``; ``kuerzen`` begrenzt die Länge eines Ergebnisses.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_BEFEHLE = 10
MAX_BEFEHL_ZEICHEN = 2000
MAX_ZWECK_ZEICHEN = 200
MAX_ERGEBNIS_ZEICHEN = 20_000
MAX_AUFRUF_ZEICHEN = 60_000

KLASSEN: dict[str, str] = {
    "snapshot": "lesen",
    "find": "lesen",
    "get": "lesen",
    "goto": "oeffnen",
    "click": "handeln",
    "fill": "handeln",
    "type": "handeln",
    "press": "handeln",
    "dialog": "handeln",
    "eval": "gesperrt",
    "upload": "gesperrt",
    "download": "gesperrt",
    "pdf": "gesperrt",
    "screenshot": "gesperrt",
    "console": "gesperrt",
    "requests": "gesperrt",
    "tab": "gesperrt",
    "browser": "gesperrt",
}

AUSGEBLENDET = "[ausgeblendet]"


@dataclass(frozen=True)
class Befehl:
    text: str
    wort: str
    klasse: str
    ziel: str | None


class Abgelehnt(ValueError):
    """Anfrage passt nicht zu den Regeln der Brücke; ``meldung`` ist für Menschen und enthält nie einen Wert."""

    def __init__(self, meldung: str) -> None:
        super().__init__(meldung)
        self.meldung = meldung


def _hat_steuerzeichen(text: str) -> bool:
    return any(ord(z) < 0x20 or ord(z) == 0x7F for z in text)


def _ziel_von_goto(text: str) -> str:
    # Genau ein Wort nach ``goto``: sonst könnten weitere Wörter am Klassen-Check vorbei zum Browser gelangen.
    teile = text.split()
    if len(teile) < 2:
        raise Abgelehnt("goto braucht eine Adresse.")
    if len(teile) > 2:
        raise Abgelehnt("goto erlaubt genau eine Adresse ohne Leerraum.")
    adresse = teile[1]
    try:
        url = urlsplit(adresse)
        rechner = url.hostname
    except ValueError:
        raise Abgelehnt("goto: Die Adresse lässt sich nicht lesen.") from None
    if url.scheme.lower() not in ("http", "https"):
        raise Abgelehnt("goto erlaubt nur Adressen mit http oder https.")
    if "@" in url.netloc:
        raise Abgelehnt("goto: Die Adresse darf keine Zugangsdaten enthalten.")
    if not rechner:
        raise Abgelehnt("goto: Die Adresse nennt keinen Rechner.")
    return rechner.lower()


def einordnen(befehle: object, zweck: object) -> tuple[list[Befehl], str]:
    """Prüft Befehle und Zweck; gibt die eingeordneten Befehle und den bereinigten Zweck zurück."""
    if not isinstance(befehle, list) or not befehle:
        raise Abgelehnt("Die Befehle müssen eine nicht leere Liste sein.")
    if len(befehle) > MAX_BEFEHLE:
        raise Abgelehnt(f"Höchstens {MAX_BEFEHLE} Befehle je Aufruf.")
    texte: list[str] = []
    for eintrag in befehle:
        if not isinstance(eintrag, str):
            raise Abgelehnt("Jeder Befehl muss ein Text sein.")
        if len(eintrag) > MAX_BEFEHL_ZEICHEN:
            raise Abgelehnt(f"Ein Befehl darf höchstens {MAX_BEFEHL_ZEICHEN} Zeichen haben.")
        if _hat_steuerzeichen(eintrag):
            raise Abgelehnt("Ein Befehl enthält ein Steuerzeichen.")
        text = eintrag.strip()
        if not text:
            raise Abgelehnt("Ein Befehl ist leer.")
        texte.append(text)

    if not isinstance(zweck, str) or not zweck.strip():
        raise Abgelehnt("Der Zweck muss ein nicht leerer Text sein.")
    zweck_text = zweck.strip()
    if len(zweck_text) > MAX_ZWECK_ZEICHEN:
        raise Abgelehnt(f"Der Zweck darf höchstens {MAX_ZWECK_ZEICHEN} Zeichen haben.")

    ergebnis: list[Befehl] = []
    for text in texte:
        wort = text.split()[0].lower()
        klasse = KLASSEN.get(wort, "unbekannt")
        if klasse in ("gesperrt", "unbekannt"):
            raise Abgelehnt(f"Dieser Befehl ist über die Brücke nicht erlaubt: {wort}.")
        ziel = _ziel_von_goto(text) if klasse == "oeffnen" else None
        ergebnis.append(Befehl(text=text, wort=wort, klasse=klasse, ziel=ziel))
    return ergebnis, zweck_text


# Bekannte Formen von Schlüsseln; der ganze Treffer wird ersetzt.
_BEKANNTE_FORMEN = [
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.DOTALL),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])xox[A-Za-z]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![0-9A-Z])"),
    re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{30,}"),
]
# ``Bearer <wert>``: der Wert braucht mindestens eine Ziffer, damit Fließtext wie „Bearer authentication“ bleibt.
_BEARER = re.compile(r"(?i)(\bBearer\s+)(?=[A-Za-z0-9_\-+/=.~]*[0-9])[A-Za-z0-9_\-+/=.~]{8,}")
_URL_ZUGANG = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*://)[^/\s@:]+:[^/\s@]+@")

_WERT_ZEICHEN = r"A-Za-z0-9_\-+/=."
_WERT = re.compile(rf"[{_WERT_ZEICHEN}]{{24,}}")
_BESCHRIFTUNGS_WOERTER = r"key|token|secret|passw|schlüssel|schluessel"
_BESCHRIFTUNG = re.compile(rf"(?i){_BESCHRIFTUNGS_WOERTER}")
# Beschriftung, dann bis zu 40 Zeichen ohne Trenner, dann ``:`` oder ``=``, dann der Wert.
_BESCHRIFTET = re.compile(
    rf"(?i)((?:{_BESCHRIFTUNGS_WOERTER})[^:=\n]{{0,40}}[:=]\s*[\"']?)([{_WERT_ZEICHEN}]{{24,}})"
    rf"(?![{_WERT_ZEICHEN}])"
)


def _ist_wert(kandidat: str) -> bool:
    return (_WERT.fullmatch(kandidat) is not None and any(z.isalpha() for z in kandidat)
            and any(z.isdigit() for z in kandidat))


def _beschriftet_ersetzen(treffer: re.Match[str]) -> str:
    if _ist_wert(treffer.group(2)):
        return treffer.group(1) + AUSGEBLENDET
    return treffer.group(0)


def ausblenden(text: str) -> str:
    """Ersetzt nur Werte, die wie ein Schlüssel aussehen, durch ``[ausgeblendet]``; der Rest der Zeile bleibt."""
    for form in _BEKANNTE_FORMEN:
        text = form.sub(AUSGEBLENDET, text)
    text = _BEARER.sub(lambda t: t.group(1) + AUSGEBLENDET, text)
    text = _URL_ZUGANG.sub(lambda t: t.group(1) + AUSGEBLENDET + "@", text)

    zeilen = text.split("\n")
    for i, zeile in enumerate(zeilen):
        zeilen[i] = _BESCHRIFTET.sub(_beschriftet_ersetzen, zeile)
        # Wert allein in der Zeile direkt unter einer Beschriftung (mit oder ohne ``:``/``=``).
        if i > 0 and _BESCHRIFTUNG.search(zeilen[i - 1]):
            kandidat = zeilen[i].strip()
            if _ist_wert(kandidat):
                zeilen[i] = zeilen[i].replace(kandidat, AUSGEBLENDET, 1)
    return "\n".join(zeilen)


def kuerzen(text: str, grenze: int) -> tuple[str, bool]:
    """Schneidet ``text`` auf ``grenze`` Zeichen; der zweite Wert sagt, ob gekürzt wurde."""
    if len(text) <= grenze:
        return text, False
    return text[:grenze], True
