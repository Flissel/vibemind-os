"""Fremde Adressen in Texten erkennen, die nach aussen gehen (Kanaele beliefern). Ohne I/O ausser dem Lesen der
Endungsliste beim Import, ohne Netz.

Fremd ist alles, was eine Plattform verlinken oder als Kontakt deuten koennte und nicht der Link der Marke ist:
Adressen mit Schema, protokoll-relativ, mit www., ohne Schema (nackter Host), Markdown-Linkziele, mailto:/tel:,
E-Mail-Adressen und @-Erwaehnungen. Ohne Link der Marke ist jede Adresse fremd. Im Zweifel fremd.

Vor der Pruefung wird der Text vereinheitlicht (NFKC, Unicode-Punkte wie "\u3002" werden ".", unsichtbare Zeichen
fallen weg). Jedes "@" ist fremd, auch mit dem Host der Marke (E-Mail-Adresse, Nutzerteil).

Bekannte Grenzen (bewusst nicht abgedeckt):
- Adressen mit Leerraum im Host ("fremd .com", "fremd.\ncom") und entschaerfte Schreibweisen ("fremd[.]com",
  "hxxps://") gelten nicht als Adresse; Plattformen verlinken sie nicht.
- Nackte IP-Adressen in Kurzform ohne Schema ("127.1/x", "3232235777/x") und nackte IPv6-Adressen ("[::1]/x");
  mit Schema oder "//" sind sie immer fremd.
- Ein einzelner Name mit einer der DATEI_ENDUNGEN ("notes.md") gilt als Dateiname, obwohl es dieselbe Endung als
  Adresse gibt; mit Port, Pfad, "?" oder "#" ist er eine Adresse.
- Versionen der Form "1.2.final" gelten nicht als Adresse, obwohl "final" eine Endung ist (VERSIONSWOERTER).
- Mehrfach kodierte Prozentzeichen werden nur dreimal dekodiert; was danach noch "%" im Host hat, ist fremd.
- Kombinierende Zeichen in der Endung ("co\u0301m") machen daraus keine bekannte Endung."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

ENDUNGSDATEI = Path(__file__).with_name("endungen.txt")
# Vollstaendige Liste der Endungen (Haertung 2/3), internationalisierte in Punycode
ENDUNGEN = frozenset(z.strip() for z in ENDUNGSDATEI.read_text(encoding="ascii").splitlines()
                     if z.strip() and not z.startswith("#"))

_ZEICHEN = r"[^\s<>\"'()\[\]]"
# Schema ueberall, auch direkt hinter einem Wortzeichen ("unterhttps://", "Mehr_https://") - Haertung 2/2
_SCHEMA = re.compile(rf"[a-z][a-z0-9+.-]*://{_ZEICHEN}*", re.IGNORECASE)
_SCHEMA_OHNE = re.compile(r"\b(?:mailto|tel):", re.IGNORECASE)
# Schemata ohne "//" ("https:/x", "https:x", "javascript:x"): ausserhalb der eigenen Treffer immer fremd
_SCHEMA_LOSE = re.compile(r"(?:https?|ftps?|wss?|file|javascript|vbscript|data|blob):(?=\S)", re.IGNORECASE)
_RELATIV = re.compile(r"(?<![\w:/])//[^\s<>\"'()]+")
_WWW = re.compile(rf"\bwww\.{_ZEICHEN}+", re.IGNORECASE)
_MD_ZIEL = re.compile(r"\]\(\s*<?([^)\s>]*)")
# Nackter Host: an jedem neuen Wort (Haertung 3/4, auch direkt nach "/" oder "."), Stufen mit Punkt, danach
# wahlweise :Port und ein Rest ab /, ? oder #. Der Rest verbraucht die Pfade der eigenen Adresse.
_NACKT = re.compile(rf"(?<![\w-])((?:[\w-]+\.)+[\w-]+)((?::\d+)?(?:[/?#]{_ZEICHEN}*)?)")
# Namen mit Punkt, die wie ein Host aussehen (nur ohne Port und Rest)
AUSNAHMEN = frozenset({"asp.net", "vb.net", "ado.net", "co.kg"})
# Einzelne Dateinamen (genau ein Name vor der Endung, ohne Port und Rest). zip und mov nur mit Unterstrich im Namen:
# so einen Namen vergibt keine Stelle als Adresse ("mein_bericht.zip"), "daten.zip" bleibt eine Adresse.
DATEI_ENDUNGEN = frozenset({"md", "py", "rs", "sh", "java"})
DATEI_ENDUNGEN_MIT_UNTERSTRICH = frozenset({"zip", "mov"})
# Versionen "1.2.final" (nur ohne Port und Rest); alle anderen Endungen hinter Ziffern sind Adressen ("1.2.com")
VERSIONSWOERTER = frozenset({"final"})
_ZAHL = r"(?:0x[0-9a-f]+|\d+)"
_IPV4 = re.compile(rf"{_ZAHL}(?:\.{_ZAHL}){{3}}", re.IGNORECASE)
_RAND = ".,;:!?)]}"
_PUNKTE = str.maketrans({"\u3002": ".", "\uff0e": ".", "\uff61": "."})


def vereinheitlichen(text: str) -> str:
    """NFKC, Unicode-Punkte als ".", ohne unsichtbare Zeichen (Kategorie Cf) - so liest auch ein Browser."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNKTE)
    return "".join(z for z in text if unicodedata.category(z) != "Cf")


def ist_endung(stufe: str) -> bool:
    """Die letzte Stufe eines Hosts ist eine bekannte Endung (Gross/Klein egal, Unicode ueber Punycode)."""
    s = stufe.lower()
    if s in ENDUNGEN:
        return True
    if s.isascii():
        return False
    try:
        return s.encode("idna").decode("ascii") in ENDUNGEN
    except UnicodeError:
        return False


def _zerlegen(adresse: str) -> tuple[str, str, int, str] | None:
    """(schema, host, port, pfad) einer Adresse mit oder ohne Schema; Host klein und ohne www., Port bei https und
    ohne Schema 443, wenn keiner dasteht. None, wenn sie sich nicht lesen laesst."""
    adresse = adresse.strip().rstrip(_RAND)
    m = re.match(r"([a-z][a-z0-9+.-]*)://", adresse, re.IGNORECASE)
    schema = m.group(1).lower() if m else ""
    if not m and not adresse.startswith("//"):
        adresse = "//" + adresse
    try:
        teile = urlsplit(adresse)
        host, port = (teile.hostname or "").rstrip(".").lower(), teile.port
    except ValueError:
        return None
    host = host[4:] if host.startswith("www.") else host
    if port is None and schema in ("", "https"):
        port = 443
    return schema, host, port or 0, teile.path


def _unsicher(adresse: str) -> bool:
    """Haertung 3/1: fail-closed vor jedem Vergleich - Rueckstrich, "@", "//" hinter dem Host (auch als
    Weiterleitung im Rest) oder ein Pfadsegment "." / "..", jeweils auch prozentkodiert."""
    dek = adresse
    for _ in range(3):
        dek = unquote(dek)
    if "\\" in dek or "@" in dek:
        return True
    hinten = re.sub(r"^(?:[a-z][a-z0-9+.-]*:)?//", "", dek, flags=re.IGNORECASE)
    if "//" in hinten:
        return True
    pfad = re.split(r"[?#]", hinten, maxsplit=1)[0].partition("/")[2]
    return any(seg in (".", "..") for seg in pfad.split("/"))


def _erlaubt(adresse: str, eigen: tuple[str, str, int, str] | None) -> bool:
    """Haertung 2/4: Schema https oder keines, Host gleich, Port gleich. Hat der Link der Marke einen Pfad ausser /,
    muss die Adresse mit diesem Pfad beginnen (Grenze am Pfadsegment), der nackte Host allein ist dann fremd. Ohne
    Pfad sind alle Pfade des Hosts erlaubt."""
    if eigen is None or not eigen[1] or _unsicher(adresse):
        return False
    z = _zerlegen(adresse)
    if z is None:
        return False
    schema, host, port, pfad = z
    if schema not in ("", "https") or host != eigen[1] or port != eigen[2]:
        return False
    basis = eigen[3].rstrip("/")
    return not basis or pfad == basis or pfad.startswith(basis + "/")


def _nackter_host(host: str, rest: str) -> bool:
    """Ist das Wort mit Punkt ein Host? "_" und "-" am Rand des Wortes fallen weg, im Wort sind sie Host-Zeichen
    (Haertung 3/2). IPv4 ist immer ein Host. Mit Port oder Rest (/, ?, #) genuegt eine Endung aus Buchstaben;
    Namen auf .js ausgenommen (keine Endung). Ohne Rest: eine bekannte Endung, ausser Ausnahmen, einzelnen
    Dateinamen und Versionen (Haertung 3/3)."""
    host = host.strip("_-")
    stufen = host.split(".")
    endung, klein = stufen[-1].lower(), host.lower()
    if len(stufen) < 2:
        return False
    if _IPV4.fullmatch(host):
        return True
    if rest:
        if klein.endswith(".js"):
            return False
        return ist_endung(endung) or bool(re.fullmatch(r"[^\W\d_]{2,}|xn--[a-z0-9-]+", endung, re.IGNORECASE))
    if klein in AUSNAHMEN:
        return False
    if len(stufen) == 2 and (endung in DATEI_ENDUNGEN or (endung in DATEI_ENDUNGEN_MIT_UNTERSTRICH
                                                          and "_" in stufen[0])):
        return False
    if endung in VERSIONSWOERTER and re.fullmatch(r"v?\d+", stufen[0], re.IGNORECASE) and all(
            s.isdigit() for s in stufen[1:-1]):
        return False
    # Haertung 2/1: die Schreibweise der Endung ist keine Ausnahme ("fremd.Com"); "es.Info" trennt der Arbeiter
    return ist_endung(endung)


_PUNKT_VOR_WORT = re.compile(r"(?<=[^\s.])\.(?=[A-Z\u00c4\u00d6\u00dc][a-z\u00e4\u00f6\u00fc\u00df])")


def punkt_trennen(text: str, link: str = "") -> str:
    """Fuer den Arbeiter vor der Abgabe (Haertung 2/1): ein Leerzeichen nach einem Punkt, auf den ohne Leerraum ein
    gross geschriebenes Wort folgt ("es.Info" -> "es. Info") - ausser in der eigenen Adresse. Was so hinausgeht,
    kann keine Plattform mehr als Adresse verlinken, und der Server, der streng prueft, laesst es durch. Namen ganz
    in Grossbuchstaben ("ASP.NET", "Co.KG") und "Node.js" bleiben, wie sie sind."""
    if not text:
        return text
    eigen = _zerlegen(link) if link else None
    if eigen is not None and eigen[0] != "https":
        eigen = None
    geschuetzt: list[tuple[int, int]] = []
    for muster, gruppe in ((_MD_ZIEL, 1), (_SCHEMA, 0), (_RELATIV, 0), (_WWW, 0), (_NACKT, 0)):
        for m in muster.finditer(text):
            if _erlaubt(m.group(gruppe), eigen):
                geschuetzt.append(m.span(gruppe))
    teile, pos = [], 0
    for anfang, ende in sorted(geschuetzt):
        if anfang < pos:
            continue
        teile.append(_PUNKT_VOR_WORT.sub(". ", text[pos:anfang]))
        teile.append(text[anfang:ende])
        pos = ende
    teile.append(_PUNKT_VOR_WORT.sub(". ", text[pos:]))
    return "".join(teile)


def fremd(text: str, link: str = "") -> bool:
    """Wahr, wenn der Text eine Adresse enthaelt, deren Host nicht der des Marken-Links ist, mailto:/tel:, eine
    E-Mail-Adresse oder eine @-Erwaehnung. So etwas schleust das Modell nie ein."""
    if not text:
        return False
    text, link = vereinheitlichen(text), vereinheitlichen(link or "")
    if "@" in text:                # Haertung 3/4: jedes @ (Erwaehnung, E-Mail-Adresse, Nutzerteil) ist fremd
        return True
    if _SCHEMA_OHNE.search(text):
        return True
    eigen = _zerlegen(link) if link else None
    if eigen is not None and eigen[0] != "https":
        eigen = None

    def anders(adresse: str) -> bool:
        return not _erlaubt(adresse, eigen)

    if any(anders(ziel) for ziel in _MD_ZIEL.findall(text)):
        return True
    rest = text
    if any(anders(u) for u in _SCHEMA.findall(rest)):
        return True
    rest = _SCHEMA.sub(" ", rest)
    if "://" in rest or _SCHEMA_LOSE.search(rest):   # fail-closed: jedes uebrige :// oder Schema ist fremd
        return True
    for muster in (_RELATIV, _WWW):
        if any(anders(u) for u in muster.findall(rest)):
            return True
        rest = muster.sub(" ", rest)
    for m in _NACKT.finditer(rest):
        host, schwanz = m.group(1).strip("_-"), m.group(2).rstrip(_RAND)
        gleich = eigen is not None and _zerlegen(host) is not None and _zerlegen(host)[1] == eigen[1]
        # ungekuerzt auf Punkt-Segmente pruefen: das Satzzeichen-Kuerzen machte aus "/a/.." sonst "/a"
        if (gleich or _nackter_host(host, schwanz)) and (anders(host + schwanz) or _unsicher(host + m.group(2))):
            return True
    return False
