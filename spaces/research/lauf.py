"""Recherche-Lauf nach dem Rueckweg-Muster (24.11.2026): der Server holt, der Agent liest.

Hintergrund: Der Recherche-Agent laeuft auf dem Claude-Abo (provider claude-code). Der
claude-code-Treiber von OpenFang reicht keine MCP-Werkzeuge an das Modell weiter und liefert
``tool_calls`` immer leer (openfang-runtime drivers/claude_code.rs). Ein Agent auf diesem Weg
kann also weder ``fetch`` aufrufen noch eine Datei schreiben. Darum:

1. Modell-Lauf 1 (Quellen): Der Agent nennt hoechstens ``MAX_SEITEN`` Webadressen zum Auftrag.
2. Dieser Prozess holt die Seiten selbst (nur http/https, keine privaten oder lokalen Adressen,
   Groessen- und Zeitgrenze), als festen Aufruf ohne Modell.
3. Modell-Lauf 2 (Bericht): Der Agent bekommt Auftrag und Seitentexte und antwortet mit dem
   Bericht. Dieser Prozess schreibt ihn an den Pfad des Auftrags.

Grenzen je Recherche: hoechstens ``MAX_MODELL_LAEUFE`` Modell-Laeufe und ``MAX_SEITEN`` Seiten.
Vor jedem Modell-Lauf fragt der Prozess den Budget-Waechter (Modul aus
``VIBEMIND_BUDGET_MODUL``), bucht aber nicht: das tut der Wrapper des Agenten, durch den
jeder Lauf geht. Ohne Waechter laeuft nichts (fail-closed).

Den Agenten findet der Prozess ueber seinen Namen (``GET /api/agents``), nie ueber eine feste
Kennung: ein neu erzeugter Agent bekommt eine neue.

Jeder Abbruch landet als Grund im spawn.log; ``research_status`` meldet dann ``failed``. Ein
Bericht, der keine der geholten Seiten nennt, wird nicht geschrieben.

Aufruf (vom Recherche-Server): ``python lauf.py <report_pfad> <request_datei>``.
Nur Standardbibliothek: der Prozess laeuft ohne Paketpfad.
"""
from __future__ import annotations

import html.parser
import http.client
import importlib.util
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

AGENT_NAME = "brain-researcher"
MAX_SEITEN = 5
MAX_MODELL_LAEUFE = 2
SEITE_MAX_BYTES = 2_000_000
SEITE_MAX_ZEICHEN = 12_000
SEITE_TIMEOUT_S = 20
MODELL_TIMEOUT_S = 1800
LISTE_TIMEOUT_S = 15
MAX_UMLEITUNGEN = 3

_URL_RE = re.compile(r"https?://[^\s<>()\]\[\"'`]+")


class LaufFehler(Exception):
    """Abbruch mit Grund fuer das spawn.log."""


# ── Agent ueber den Namen ────────────────────────────────────────────────────

def agent_id_aufloesen(agenten: Any, name: str = AGENT_NAME) -> str:
    """Kennung des einen Agenten mit diesem Namen; sonst ``LaufFehler`` (nie raten)."""
    if isinstance(agenten, dict):
        agenten = agenten.get("agents")
    if not isinstance(agenten, list):
        raise LaufFehler("agentenliste_ungueltig")
    treffer = [a for a in agenten
               if isinstance(a, dict) and str(a.get("name") or "").lower() == name.lower()]
    if not treffer:
        raise LaufFehler(f"agent_nicht_gefunden: {name}")
    if len(treffer) > 1:
        raise LaufFehler(f"agent_mehrdeutig: {len(treffer)} Agenten heissen {name}")
    kennung = treffer[0].get("id") or treffer[0].get("agent_id")
    if not isinstance(kennung, str) or not kennung.strip():
        raise LaufFehler(f"agent_ohne_kennung: {name}")
    return kennung.strip()


# ── Budget-Waechter ──────────────────────────────────────────────────────────

class Waechter:
    """Budget-Waechter (claude_budget: ``pruefen(agent)``), hier nur zum Fragen.

    Gebucht wird nicht hier: Jeder Modell-Lauf geht ueber den Wrapper des Agenten
    (scripts/agents/<agent>.cmd), der selbst vor dem Lauf prueft und danach bucht.
    Eine zweite Buchung hier zaehlte jeden Lauf doppelt gegen die Tagesgrenze.
    Die Frage hier stoppt den Lauf schon vor dem ersten Auftrag an OpenFang.
    """

    def __init__(self, modul: Any, agent: str = AGENT_NAME) -> None:
        self.modul = modul
        self.agent = agent

    @classmethod
    def laden(cls, pfad: str, agent: str = AGENT_NAME) -> "Waechter":
        pfad = (pfad or "").strip()
        if not pfad:
            raise LaufFehler("budget_ohne_waechter: VIBEMIND_BUDGET_MODUL fehlt, ohne Waechter kein Lauf")
        spec = importlib.util.spec_from_file_location("claude_budget_ext", pfad)
        if spec is None or spec.loader is None:
            raise LaufFehler("budget_waechter_nicht_ladbar")
        modul = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = modul  # @dataclass sucht das Modul in sys.modules
        try:
            spec.loader.exec_module(modul)
        except Exception as exc:  # noqa: BLE001 - fail-closed
            sys.modules.pop(spec.name, None)
            raise LaufFehler(f"budget_waechter_nicht_ladbar: {type(exc).__name__}") from exc
        return cls(modul, agent)

    def pruefen(self) -> None:
        try:
            entscheidung = self.modul.pruefen(self.agent)
        except Exception as exc:  # noqa: BLE001 - fail-closed
            raise LaufFehler(f"budget_waechter_fehler: {type(exc).__name__}") from exc
        if not getattr(entscheidung, "erlaubt", False):
            raise LaufFehler(f"budget_abgelehnt: {getattr(entscheidung, 'grund', 'unbekannt')}")


# ── Seiten holen (fester Aufruf, kein Modell) ────────────────────────────────

def _adresse_erlaubt(host: str, aufloesen: Callable[..., Any] = socket.getaddrinfo) -> bool:
    """Nur oeffentliche Adressen: kein localhost, keine privaten, lokalen oder reservierten Netze."""
    if not host:
        return False
    try:
        eintraege = aufloesen(host, None)
    except OSError:
        return False
    if not eintraege:
        return False
    for eintrag in eintraege:
        try:
            ip = ipaddress.ip_address(eintrag[4][0].split("%", 1)[0])
        except (ValueError, IndexError, TypeError):
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def url_erlaubt(url: str, aufloesen: Callable[..., Any] = socket.getaddrinfo) -> bool:
    try:
        teile = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if teile.scheme not in ("http", "https") or teile.username or teile.password:
        return False
    return _adresse_erlaubt(teile.hostname or "", aufloesen)


# Adressen des Modells sind nicht vertrauenswuerdig (Sicherheitspruefung 24.11.2026): Der Auftrag
# enthaelt die Notizen der Bubble, und das Modell waehlt Wirt und Pfad frei. Jede Adresse koennte
# Teile der Notizen an einen fremden Server tragen. Erste Sperre: Lauf 1 sieht die Notizen gar nicht
# (auftrag_aus_brief). Zweite Sperre, feste Regeln statt einer zweiten Rueckfrage:
URL_MAX_ZEICHEN = 120          # Gesamtlaenge (vorher 200)
MAX_JE_DOMAIN = 2              # hoechstens 2 Seiten je Domain (eTLD+1), insgesamt MAX_SEITEN
TOKEN_MAX_ZEICHEN = 40         # laengeres Stueck ohne Trenner: undurchsichtig
ZIFFERN_MAX = 12               # laengere reine Ziffernfolge: koennte kodierter Text sein
WORTFOLGE = 3                  # so viele Woerter am Stueck aus dem Auftrag: verworfen
ZEICHENFOLGE = 20              # so viele Zeichen am Stueck aus dem Auftrag: verworfen
_TRENNER = re.compile(r"[-_.~+%,;:=@!$&'()*]+")
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _woerter(text: str) -> list[str]:
    """Kleingeschrieben, Umlaute ausgeschrieben, nur Buchstaben und Ziffern."""
    return re.findall(r"[a-z0-9]+", urllib.parse.unquote(text or "").lower().translate(_UMLAUTE))


def _undurchsichtig(token: str) -> bool:
    """base64-, hex- oder ziffernartige Stuecke, die Text kodiert tragen koennten."""
    if len(token) > TOKEN_MAX_ZEICHEN:
        return True
    if token.isdigit():
        return len(token) > ZIFFERN_MAX
    if len(token) < 16:
        return False
    ziffern = sum(c.isdigit() for c in token)
    gross = any(c.isupper() for c in token) and any(c.islower() for c in token)
    return ziffern >= 3 or (gross and ziffern >= 1) or bool(re.fullmatch(r"[0-9a-fA-F]+", token))


class _Auftragstext:
    """Wortfolgen und Zeichenfolgen des Auftrags (Brief mit Notizen), einmal vorberechnet."""

    def __init__(self, brief: str) -> None:
        woerter = _woerter(brief)
        self.folgen = {tuple(woerter[i:i + WORTFOLGE]) for i in range(len(woerter) - WORTFOLGE + 1)}
        self.zeichen = "".join(woerter)

    def enthaelt(self, stueck: str) -> bool:
        woerter = _woerter(stueck)
        if any(tuple(woerter[i:i + WORTFOLGE]) in self.folgen
               for i in range(len(woerter) - WORTFOLGE + 1)):
            return True
        kompakt = "".join(woerter)
        return any(kompakt[i:i + ZEICHENFOLGE] in self.zeichen
                   for i in range(len(kompakt) - ZEICHENFOLGE + 1))


def adresse_pruefen(url: str, auftrag: "_Auftragstext") -> str | None:
    """Grund, warum die Adresse nicht geholt wird, oder ``None``.

    Geprueft wird jedes Pfadsegment und jeder Teil des Wirts (ohne Endung): kein Stueck darf eine
    Wortfolge von ``WORTFOLGE`` Woertern oder ``ZEICHENFOLGE`` Zeichen am Stueck aus dem Auftrag
    tragen, und kein Stueck darf undurchsichtig sein. Auch der Wirt, denn ein Name wie
    ``notiztext.fremd.example`` traegt Text genauso wie ein Pfad.
    """
    teile = urllib.parse.urlsplit(url)
    stuecke = [s for s in urllib.parse.unquote(teile.path).split("/") if s]
    stuecke += (teile.hostname or "").split(".")[:-1]
    for stueck in stuecke:
        if any(_undurchsichtig(t) for t in _TRENNER.split(stueck) if t):
            return "undurchsichtig"
        if auftrag.enthaelt(stueck):
            return "text_aus_dem_auftrag"
    if auftrag.enthaelt(" ".join(stuecke)):
        return "text_aus_dem_auftrag"  # ueber Segmentgrenzen verteilt
    return None


def url_bereinigen(roh: str) -> str | None:
    """Nur https, ohne Zugangsdaten, Query und Fragment, hoechstens ``URL_MAX_ZEICHEN`` Zeichen."""
    try:
        teile = urllib.parse.urlsplit(roh)
        port = teile.port
    except ValueError:
        return None
    if teile.scheme != "https" or not teile.hostname or teile.username or teile.password:
        return None
    if port not in (None, 443):
        return None
    url = urllib.parse.urlunsplit(("https", teile.hostname, teile.path or "/", "", ""))
    return url if len(url) <= URL_MAX_ZEICHEN else None


# Zweite Ebene unter Laenderendungen (co.uk, com.au, ...): dann zaehlen drei Teile als Domain.
_ZWEITE_EBENE = frozenset({"co", "com", "org", "net", "gov", "ac", "edu", "or", "ne", "go"})


def registrierbare_domain(wirt: str) -> str:
    """Naeherung an eTLD+1 ohne Liste: a.fremd.example und b.fremd.example zaehlen gemeinsam.

    Sonst umgingen beliebig viele Unterdomains derselben Gegenstelle die Grenze je Domain.
    """
    teile = [t for t in (wirt or "").lower().rstrip(".").split(".") if t]
    if len(teile) >= 3 and len(teile[-1]) == 2 and teile[-2] in _ZWEITE_EBENE:
        return ".".join(teile[-3:])
    return ".".join(teile[-2:])


def wirt_und_pfad(url: str) -> str:
    """So zeigt der Auftragsstand und der Bericht eine Adresse: ohne Schema, ohne Query."""
    teile = urllib.parse.urlsplit(url)
    return f"{teile.hostname}{teile.path or '/'}"


def quellen_aus_antwort(text: Any, grenze: int = MAX_SEITEN, brief: str = "",
                        verworfen: dict[str, int] | None = None) -> list[str]:
    """Hoechstens ``grenze`` Adressen, je Domain ``MAX_JE_DOMAIN``, in der Reihenfolge der Antwort.

    Jede verworfene Adresse zaehlt unter ihrem Grund in ``verworfen`` (ohne die Adresse selbst:
    sie koennte gerade den Text tragen, der nicht hinaus soll).
    """
    auftrag = _Auftragstext(brief)
    zaehler = verworfen if verworfen is not None else {}
    gefunden: list[str] = []
    je_domain: dict[str, int] = {}
    for roh in _URL_RE.findall(text if isinstance(text, str) else ""):
        url = url_bereinigen(roh.rstrip(".,;:!?*_"))
        grund = "form" if url is None else adresse_pruefen(url, auftrag)
        if url is not None and grund is None and url in gefunden:
            continue
        domain = registrierbare_domain(urllib.parse.urlsplit(url).hostname or "") if url else ""
        if grund is None and je_domain.get(domain, 0) >= MAX_JE_DOMAIN:
            grund = "zu_viele_je_domain"
        if grund is not None:
            zaehler[grund] = zaehler.get(grund, 0) + 1
            continue
        gefunden.append(url)
        je_domain[domain] = je_domain.get(domain, 0) + 1
        if len(gefunden) >= grenze:
            break
    return gefunden


class _Text(html.parser.HTMLParser):
    _AUS = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.teile: list[str] = []
        self._tiefe_aus = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._AUS:
            self._tiefe_aus += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._AUS and self._tiefe_aus:
            self._tiefe_aus -= 1

    def handle_data(self, data: str) -> None:
        if not self._tiefe_aus and data.strip():
            self.teile.append(data.strip())


def text_aus_html(roh: str) -> str:
    leser = _Text()
    try:
        leser.feed(roh)
        leser.close()
    except Exception:  # noqa: BLE001 - kaputtes HTML liefert, was bis dahin lesbar war
        pass
    return re.sub(r"\s+", " ", " ".join(leser.teile)).strip()


class _Umleitung(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_UMLEITUNGEN

    def __init__(self, aufloesen: Callable[..., Any]) -> None:
        self.aufloesen = aufloesen

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if not url_erlaubt(newurl, self.aufloesen):
            raise urllib.error.URLError("umleitung_nicht_erlaubt")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def gegenstelle_pruefen(sock: Any) -> None:
    """Nach dem Verbinden: die tatsaechliche Gegenstelle muss oeffentlich sein.

    Die Pruefung vor dem Holen loest den Namen einmal auf; die Verbindung loest ihn erneut auf.
    Ein Name, der dazwischen auf eine interne Adresse wechselt (DNS-Rebinding), faellt hier auf.
    Gilt fuer jede Verbindung, also auch fuer jeden Umleitungsschritt.
    """
    try:
        ip = ipaddress.ip_address(str(sock.getpeername()[0]).split("%", 1)[0])
    except (OSError, ValueError, IndexError, TypeError) as exc:
        raise OSError("gegenstelle_unbekannt") from exc
    if not ip.is_global or ip.is_multicast:
        sock.close()
        raise OSError("gegenstelle_nicht_oeffentlich")


class _GepruefteHTTPVerbindung(http.client.HTTPConnection):
    def connect(self) -> None:
        super().connect()
        gegenstelle_pruefen(self.sock)


class _GepruefteHTTPSVerbindung(http.client.HTTPSConnection):
    def connect(self) -> None:
        # Erst TCP verbinden und pruefen, dann TLS (SNI und Host bleiben der Name).
        http.client.HTTPConnection.connect(self)
        gegenstelle_pruefen(self.sock)
        kontext = getattr(self, "_context", None) or ssl.create_default_context()
        self.sock = kontext.wrap_socket(self.sock, server_hostname=self.host)


class _GeprueftHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):  # noqa: ANN001
        return self.do_open(_GepruefteHTTPVerbindung, req)


class _GeprueftHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):  # noqa: ANN001
        return self.do_open(_GepruefteHTTPSVerbindung, req)


def _oeffner(aufloesen: Callable[..., Any]) -> Any:
    """Ohne Umgebungs-Proxy, mit Pruefung der Gegenstelle bei jeder Verbindung."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _GeprueftHTTP(),
                                       _GeprueftHTTPS(), _Umleitung(aufloesen))


def seite_holen(url: str, *, aufloesen: Callable[..., Any] = socket.getaddrinfo,
                oeffner: Any = None) -> str | None:
    """Text einer oeffentlichen Seite (gekuerzt) oder ``None``. Wirft nie."""
    if not url_erlaubt(url, aufloesen):
        return None
    oeffner = oeffner or _oeffner(aufloesen)
    anfrage = urllib.request.Request(url, headers={"User-Agent": "vibemind-recherche/1.0",
                                                   "Accept": "text/html,text/plain"})
    try:
        with oeffner.open(anfrage, timeout=SEITE_TIMEOUT_S) as antwort:
            art = str(antwort.headers.get("Content-Type") or "").lower()
            if art and not (art.startswith("text/html") or art.startswith("text/plain")
                            or art.startswith("application/xhtml")):
                return None
            roh = antwort.read(SEITE_MAX_BYTES + 1)[:SEITE_MAX_BYTES]
            zeichensatz = antwort.headers.get_content_charset() or "utf-8"
    except Exception:  # noqa: BLE001 - eine nicht holbare Seite faellt weg
        return None
    text = roh.decode(zeichensatz, errors="replace")
    if "html" in art or "<html" in text[:2000].lower():
        text = text_aus_html(text)
    text = text.strip()
    return text[:SEITE_MAX_ZEICHEN] if text else None


# ── Auftraege an das Modell ──────────────────────────────────────────────────

TITEL_MAX_ZEICHEN = 200
AUFTRAG_MAX_ZEICHEN = 2000


def lauf1_pruefen(titel: Any, auftrag: Any) -> tuple[str, str]:
    """Titel und Auftrag der Bubble fuer Lauf 1, als eigene Felder der Anfrage (nie aus dem Brief).

    Lauf 1 waehlt die Adressen, die der Server danach nach draussen holt. Was dieser Lauf nicht
    sieht, kann er nicht in eine Adresse schreiben (Sicherheitspruefung 24.11.2026). Die Notizen
    gehen nur in Lauf 2, der keinen Weg nach draussen hat. Frueher wurde der Abschnitt [Auftrag]
    aus dem zusammengesetzten Brief gelesen; eine Notiz mit einer Zeile "[Auftrag]" haette sich
    so in Lauf 1 schmuggeln koennen. Jetzt schreibt der Server beide Felder getrennt.
    """
    if not isinstance(titel, str) or not isinstance(auftrag, str) or not auftrag.strip():
        raise LaufFehler("auftrag_fehlt: die Anfrage hat keinen Auftrag fuer Lauf 1, ohne ihn keine Adresswahl")
    titel, auftrag = titel.strip(), auftrag.strip()
    if len(titel) > TITEL_MAX_ZEICHEN or len(auftrag) > AUFTRAG_MAX_ZEICHEN:
        raise LaufFehler("auftrag_zu_lang: Titel oder Auftrag fuer Lauf 1 ist zu lang")
    return titel, auftrag


def quellen_auftrag(titel: str, auftrag: str) -> str:
    """Auftrag fuer Lauf 1: nur Titel und Auftrag der Bubble, keine Notizen."""
    return (
        f"Du bereitest eine Recherche vor. Du hast keine Werkzeuge; die Seiten holt der "
        f"Recherche-Server selbst. Nenne hoechstens {MAX_SEITEN} vollstaendige Webadressen "
        f"(nur https://...), hoechstens {MAX_JE_DOMAIN} je Website, die fuer diesen Auftrag "
        f"verlaessliche Quellen sind und die es sicher gibt. Adressen mit Text aus dem Auftrag "
        f"im Pfad werden nicht geholt. Antworte nur mit den Adressen, eine pro Zeile, ohne "
        f"weiteren Text.\n\nThema: {titel}\nAuftrag: {auftrag}"
    )


def bericht_auftrag(brief: str, seiten: Mapping[str, str]) -> str:
    bloecke = "\n\n".join(f"[Seite {i}] {url}\n{text}" for i, (url, text) in enumerate(seiten.items(), 1))
    return (
        f"{brief}\n\n[Geholte Seiten - nur darauf darf sich der Report stuetzen]\n{bloecke}\n\n"
        "Schreibe jetzt den vollstaendigen Report. Nenne jede verwendete Seite mit ihrer URL. "
        "Antworte nur mit dem Report."
    )


def zitierte_seiten(bericht: str, seiten: Mapping[str, str]) -> list[str]:
    return [url for url in seiten if url in (bericht or "")]


# ── Ablauf ───────────────────────────────────────────────────────────────────

Senden = Callable[[str], str]


def adressen_abschnitt(geholt: list[str]) -> str:
    """Am Ende des Berichts: was der Server wirklich geholt hat, als Wirt und Pfad.

    Ohne Schema, damit die Liste nicht als Quelle zaehlt (count_citations zaehlt https-Adressen).
    """
    zeilen = "\n".join(f"- {wirt_und_pfad(url)}" for url in geholt)
    return f"\n\n## Vom Recherche-Server geholte Adressen\n{zeilen}\n"


def laufen(brief: str, *, titel: str, auftrag: str, senden: Senden, waechter: Waechter,
           holen: Callable[[str], str | None] | None = None,
           protokoll: dict[str, Any] | None = None) -> tuple[str, list[str]]:
    """Beide Modell-Laeufe und das Holen. Rueckgabe: (Bericht, zitierte Seiten). Wirft ``LaufFehler``.

    Lauf 1 (Adressen waehlen) sieht nur ``titel`` und ``auftrag``; den ganzen ``brief`` mit den
    Notizen sieht nur Lauf 2. Die Adressen werden zusaetzlich gegen den ganzen Brief geprueft.

    ``protokoll`` bekommt die gewaehlten und die geholten Adressen (Wirt und Pfad) und die Zahl
    der verworfenen je Grund, auch wenn der Lauf danach scheitert.
    """
    titel, auftrag = lauf1_pruefen(titel, auftrag)
    holen = holen or seite_holen
    protokoll = protokoll if protokoll is not None else {}
    laeufe = 0

    def modell(auftrag: str) -> str:
        nonlocal laeufe
        if laeufe >= MAX_MODELL_LAEUFE:
            raise LaufFehler(f"grenze_modell_laeufe: hoechstens {MAX_MODELL_LAEUFE}")
        waechter.pruefen()  # nur fragen; gebucht wird im Wrapper des Agenten
        laeufe += 1
        try:
            return senden(auftrag)
        except Exception as exc:
            raise LaufFehler(f"agent_lauf_fehlgeschlagen: {type(exc).__name__}: {exc}") from exc

    verworfen: dict[str, int] = {}
    adressen = quellen_aus_antwort(modell(quellen_auftrag(titel, auftrag)),
                                   brief=f"{titel}\n{auftrag}\n{brief}", verworfen=verworfen)
    protokoll.update({"gewaehlt": [wirt_und_pfad(u) for u in adressen], "verworfen": verworfen,
                      "geholt": []})
    if not adressen:
        raise LaufFehler(f"keine_quellen: keine zulaessige Webadresse (verworfen: {verworfen or 'keine'})")
    seiten: dict[str, str] = {}
    for url in adressen[:MAX_SEITEN]:
        text = holen(url)
        if text:
            seiten[url] = text
            protokoll["geholt"].append(wirt_und_pfad(url))
    if not seiten:
        raise LaufFehler(f"keine_seite_holbar: {len(adressen)} Adressen, keine lesbar")
    bericht = (modell(bericht_auftrag(brief, seiten)) or "").strip()
    zitiert = zitierte_seiten(bericht, seiten)
    if not zitiert:
        raise LaufFehler("no citation found in report: der Bericht nennt keine geholte Seite")
    return bericht + adressen_abschnitt(list(seiten)), zitiert


def _openfang(basis: str, schluessel: str) -> tuple[Callable[[str], Any], Callable[[str, str], str]]:
    kopf = {"Content-Type": "application/json"}
    if schluessel:
        kopf["Authorization"] = "Bearer " + schluessel

    def liste(pfad: str) -> Any:
        anfrage = urllib.request.Request(basis + pfad, headers=kopf, method="GET")
        with urllib.request.urlopen(anfrage, timeout=LISTE_TIMEOUT_S) as antwort:
            return json.loads(antwort.read().decode("utf-8"))

    def senden(kennung: str, text: str) -> str:
        daten = json.dumps({"message": text}, ensure_ascii=False).encode("utf-8")
        anfrage = urllib.request.Request(f"{basis}/api/agents/{kennung}/message",
                                         data=daten, headers=kopf, method="POST")
        with urllib.request.urlopen(anfrage, timeout=MODELL_TIMEOUT_S) as antwort:
            roh = antwort.read().decode("utf-8", errors="replace")
        try:
            inhalt = json.loads(roh)
        except ValueError:
            return roh
        if isinstance(inhalt, dict):
            return str(inhalt.get("response") or inhalt.get("text") or "")
        return ""

    return liste, senden


def main(argv: list[str], umgebung: Mapping[str, str] | None = None) -> int:
    umgebung = os.environ if umgebung is None else umgebung
    if len(argv) != 2:
        sys.stderr.write("aufruf: lauf.py <report_pfad> <request_datei>\n")
        return 2
    bericht_pfad, anfrage_pfad = Path(argv[0]), Path(argv[1])
    protokoll: dict[str, Any] = {}
    try:
        return _main(bericht_pfad, anfrage_pfad, umgebung, protokoll)
    finally:
        if protokoll:
            # Auftragsstand: research_status zeigt, welche Adressen gewaehlt und geholt wurden.
            try:
                adressen_pfad(bericht_pfad).write_text(
                    json.dumps(protokoll, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError as exc:
                sys.stderr.write(f"adressen_nicht_geschrieben: {type(exc).__name__}\n")


def adressen_pfad(bericht_pfad: Path) -> Path:
    """research_<job>.md -> research_<job>.adressen.json (liest research_status)."""
    return bericht_pfad.with_suffix(".adressen.json")


def _main(bericht_pfad: Path, anfrage_pfad: Path, umgebung: Mapping[str, str],
          protokoll: dict[str, Any]) -> int:
    try:
        anfrage = json.loads(anfrage_pfad.read_text(encoding="utf-8"))
        brief = anfrage["message"]
        lauf1 = anfrage.get("lauf1") if isinstance(anfrage.get("lauf1"), dict) else {}
        titel, auftrag = lauf1_pruefen(lauf1.get("titel"), lauf1.get("auftrag"))
        waechter = Waechter.laden(umgebung.get("VIBEMIND_BUDGET_MODUL", ""))
        basis = (umgebung.get("OPENFANG_URL") or "http://127.0.0.1:4200").rstrip("/")
        liste, senden = _openfang(basis, umgebung.get("OPENFANG_API_KEY", "").strip())
        kennung = agent_id_aufloesen(liste("/api/agents"))
        bericht, _ = laufen(brief, titel=titel, auftrag=auftrag, senden=lambda text: senden(kennung, text),
                            waechter=waechter, protokoll=protokoll)
        zwischen = bericht_pfad.with_suffix(".teil")
        zwischen.write_text(bericht, encoding="utf-8")
        zwischen.replace(bericht_pfad)  # research_status sieht nie einen halben Bericht
        return 0
    except LaufFehler as exc:
        sys.stderr.write(f"recherche_lauf_abgebrochen: {exc}\n")
        return 1
    except Exception as exc:  # noqa: BLE001 - jeder Abbruch braucht einen Grund im spawn.log
        sys.stderr.write(f"recherche_lauf_abgebrochen: {type(exc).__name__}: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
