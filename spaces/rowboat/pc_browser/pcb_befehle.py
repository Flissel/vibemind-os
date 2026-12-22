"""Browser-Brücke am PC: Befehle einordnen und Ergebnisse säubern (nur Standardbibliothek, kein I/O).

``einordnen`` prüft, was über die Brücke kommt (Form, Grenzen, erlaubte Befehle, Ziel von ``goto``) und
ordnet jeden Befehl einer Klasse zu. Ob Befehle der Klasse ``handeln`` laufen dürfen, entscheidet der Dienst
selbst, nicht dieses Modul. ``ausblenden`` ersetzt Werte, die wie ein Schlüssel aussehen, durch
``[ausgeblendet]``; ``kuerzen`` begrenzt die Länge eines Ergebnisses.
"""
from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_BEFEHLE = 10
MAX_BEFEHL_ZEICHEN = 2000
MAX_ZWECK_ZEICHEN = 200
MAX_ERGEBNIS_ZEICHEN = 20_000
MAX_AUFRUF_ZEICHEN = 60_000
MAX_ROH_ZEICHEN = 200_000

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


# Cc Steuerzeichen, Cf Formatzeichen (Bidi, Nullbreite), Zl/Zp Zeilen- und Absatztrenner.
_VERBOTENE_KATEGORIEN = frozenset({"Cc", "Cf", "Zl", "Zp"})


def _hat_unsichtbare_zeichen(text: str) -> bool:
    return any(unicodedata.category(z) in _VERBOTENE_KATEGORIEN for z in text)


_LDH_TEIL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ZAHL_TEIL = re.compile(r"(?:0x[0-9a-f]*|[0-9]+)")


def _rechner_pruefen(rechner: str) -> tuple[str, str]:
    """Gibt (Rechner für ``ziel``, Rechner für die Adresse) zurück oder wirft ``Abgelehnt``."""
    rechner = rechner.lower()
    if rechner.startswith("["):
        if not rechner.endswith("]") or "%" in rechner:
            raise Abgelehnt("goto: Der Rechnername ist ungültig.")
        try:
            v6 = str(ipaddress.IPv6Address(rechner[1:-1]))
        except ValueError:
            raise Abgelehnt("goto: Der Rechnername ist ungültig.") from None
        return v6, f"[{v6}]"
    teile = rechner.split(".")
    if not rechner or len(rechner) > 253:
        raise Abgelehnt("goto: Der Rechnername ist ungültig.")
    # Endet der Name auf eine Zahl, lesen Browser ihn als IPv4 (auch 127.1 oder 0x7f.1): dann nur volle Schreibweise.
    if _ZAHL_TEIL.fullmatch(teile[-1]):
        try:
            v4 = str(ipaddress.IPv4Address(rechner))
        except ValueError:
            raise Abgelehnt("goto: Der Rechnername ist ungültig.") from None
        return v4, v4
    if not all(_LDH_TEIL.fullmatch(teil) for teil in teile):
        raise Abgelehnt("goto: Der Rechnername ist ungültig.")
    return rechner, rechner


def _goto_pruefen(text: str) -> tuple[str, str]:
    """Prüft ``goto <adresse>``; gibt (Rechner, neu gebauter Befehl) zurück, damit nur Geprüftes weitergeht."""
    # Genau ein Wort nach ``goto``: sonst könnten weitere Wörter am Klassen-Check vorbei zum Browser gelangen.
    teile = text.split()
    if len(teile) < 2:
        raise Abgelehnt("goto braucht eine Adresse.")
    if len(teile) > 2:
        raise Abgelehnt("goto erlaubt genau eine Adresse ohne Leerraum.")
    adresse = teile[1]
    if not adresse.isascii() or "\\" in adresse or any(z.isspace() for z in adresse):
        raise Abgelehnt("goto: Die Adresse enthält unerlaubte Zeichen.")
    try:
        url = urlsplit(adresse)
    except ValueError:
        raise Abgelehnt("goto: Die Adresse lässt sich nicht lesen.") from None
    schema = url.scheme.lower()
    if schema not in ("http", "https"):
        raise Abgelehnt("goto erlaubt nur Adressen mit http oder https.")
    if "@" in url.netloc:
        raise Abgelehnt("goto: Die Adresse darf keine Zugangsdaten enthalten.")
    if not url.netloc:
        raise Abgelehnt("goto: Die Adresse nennt keinen Rechner.")
    if url.netloc.startswith("["):
        ende = url.netloc.find("]")
        rechner_roh, rest = url.netloc[: ende + 1], url.netloc[ende + 1:]
        if ende < 0 or (rest and not rest.startswith(":")):
            raise Abgelehnt("goto: Der Rechnername ist ungültig.")
        port_roh = rest[1:] if rest else None
    else:
        rechner_roh, trenner, port_text = url.netloc.partition(":")
        port_roh = port_text if trenner else None
    ziel, rechner_adresse = _rechner_pruefen(rechner_roh)
    netzort = rechner_adresse
    if port_roh is not None:
        if not port_roh.isdigit() or not 1 <= int(port_roh) <= 65535:
            raise Abgelehnt("goto: Der Port muss zwischen 1 und 65535 liegen.")
        netzort += f":{int(port_roh)}"
    neu = f"{schema}://{netzort}{url.path}"
    if url.query:
        neu += f"?{url.query}"
    if url.fragment:
        neu += f"#{url.fragment}"
    return ziel, f"goto {neu}"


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
        if _hat_unsichtbare_zeichen(eintrag):
            raise Abgelehnt("Ein Befehl enthält ein Steuer- oder unsichtbares Zeichen.")
        text = eintrag.strip()
        if not text:
            raise Abgelehnt("Ein Befehl ist leer.")
        texte.append(text)

    if not isinstance(zweck, str) or not zweck.strip():
        raise Abgelehnt("Der Zweck muss ein nicht leerer Text sein.")
    if _hat_unsichtbare_zeichen(zweck):
        raise Abgelehnt("Der Zweck enthält ein Steuer- oder unsichtbares Zeichen.")
    zweck_text = zweck.strip()
    if len(zweck_text) > MAX_ZWECK_ZEICHEN:
        raise Abgelehnt(f"Der Zweck darf höchstens {MAX_ZWECK_ZEICHEN} Zeichen haben.")

    ergebnis: list[Befehl] = []
    for text in texte:
        wort = text.split()[0].lower()
        klasse = KLASSEN.get(wort, "unbekannt")
        if klasse in ("gesperrt", "unbekannt"):
            raise Abgelehnt(f"Dieser Befehl ist über die Brücke nicht erlaubt: {wort}.")
        ziel = None
        if klasse == "oeffnen":
            ziel, text = _goto_pruefen(text)
        ergebnis.append(Befehl(text=text, wort=wort, klasse=klasse, ziel=ziel))
    return ergebnis, zweck_text


# Alle Muster beginnen nur am Anfang eines Laufs (Rückblick) und haben begrenzte Wiederholungen vor jedem
# Fehlschlag, damit beliebiger Seitentext in linearer Zeit durchläuft.
_ANFANG = r"(?<![A-Za-z0-9_\-])"

# Bekannte Formen von Schlüsseln; der ganze Treffer wird ersetzt.
_BEKANNTE_FORMEN = [
    re.compile(r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]{0,40}PRIVATE KEY-----|\Z)",
               re.DOTALL),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(_ANFANG + r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{10,}"),
    re.compile(_ANFANG + r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(_ANFANG + r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(_ANFANG + r"glpat-[A-Za-z0-9_\-]{20,}"),
    re.compile(_ANFANG + r"xox[A-Za-z]-[A-Za-z0-9\-]{10,}"),
    re.compile(_ANFANG + r"AKIA[0-9A-Z]{16}(?![0-9A-Z])"),
    re.compile(_ANFANG + r"AIza[0-9A-Za-z_\-]{30,}"),
    # JWT: drei base64url-Teile mit Punkten, der Kopf beginnt mit ``eyJ``.
    re.compile(_ANFANG + r"eyJ[A-Za-z0-9_\-]{2,}\.[A-Za-z0-9_\-]{2,}\.[A-Za-z0-9_\-]*"),
]
# ``Bearer <wert>``: Wert direkt nach „Bearer “; der Rückblick verbraucht „Bearer“ nicht, so bleibt
# „Bearer Bearer <wert>“ kein Schlupfloch. Der Wert braucht eine Ziffer, damit „Bearer authentication“ bleibt.
_BEARER = re.compile(r"(?i)(?<=\bbearer[ \t])([ \t]{0,15})([A-Za-z0-9_\-+/=.~]+)")
_URL_ZUGANG = re.compile(r"(?<![A-Za-z0-9+.\-])([A-Za-z][A-Za-z0-9+.\-]{0,30}://)[^/\s@:]{1,256}:[^/\s@]{1,256}@")

_WERT_ZEICHEN = r"A-Za-z0-9_\-+/=."
# Ein ganzer Lauf aus Wert-Zeichen, mindestens 24 lang.
_WERT_LAUF = re.compile(rf"(?<![{_WERT_ZEICHEN}])[{_WERT_ZEICHEN}]{{24,}}")
_BESCHRIFTUNG = re.compile(r"(?i)key|token|secret|passw|schlüssel|schluessel")
# Eine Beschriftung gilt für ihre Zeile und die zwei Zeilen danach.
_BESCHRIFTUNG_REICHWEITE = 2


def _hat_buchstabe_und_ziffer(wert: str) -> bool:
    return any(z.isalpha() for z in wert) and any(z.isdigit() for z in wert)


def _bearer_ersetzen(treffer: re.Match[str]) -> str:
    wert = treffer.group(2)
    if len(wert) >= 8 and any(z.isdigit() for z in wert):
        return treffer.group(1) + AUSGEBLENDET
    return treffer.group(0)


def _wert_ersetzen(treffer: re.Match[str]) -> str:
    return AUSGEBLENDET if _hat_buchstabe_und_ziffer(treffer.group(0)) else treffer.group(0)


def ausblenden(text: str) -> str:
    """Ersetzt nur Werte, die wie ein Schlüssel aussehen, durch ``[ausgeblendet]``; der Rest der Zeile bleibt.

    Der Text wird vorher auf ``MAX_ROH_ZEICHEN`` gekürzt, damit beliebiger Seitentext schnell durchläuft.
    """
    text = text[:MAX_ROH_ZEICHEN]
    for form in _BEKANNTE_FORMEN:
        text = form.sub(AUSGEBLENDET, text)
    text = _BEARER.sub(_bearer_ersetzen, text)
    text = _URL_ZUGANG.sub(lambda t: t.group(1) + AUSGEBLENDET + "@", text)

    zeilen = text.split("\n")
    umfeld: set[int] = set()
    for i, zeile in enumerate(zeilen):
        if _BESCHRIFTUNG.search(zeile):
            umfeld.update(range(i, min(i + _BESCHRIFTUNG_REICHWEITE + 1, len(zeilen))))
    for i in sorted(umfeld):
        zeilen[i] = _WERT_LAUF.sub(_wert_ersetzen, zeilen[i])
    return "\n".join(zeilen)


def kuerzen(text: str, grenze: int) -> tuple[str, bool]:
    """Schneidet ``text`` auf ``grenze`` Zeichen; der zweite Wert sagt, ob gekürzt wurde."""
    if len(text) <= grenze:
        return text, False
    return text[:grenze], True
