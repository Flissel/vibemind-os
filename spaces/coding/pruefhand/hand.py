"""Die Hand des app-tester-Agenten: wenige, begrenzte Browser-Griffe ueber CDP.

Der Browser ist das Chromium der Sandbox (ueber den socat-Weiterleiter erreichbar). Die Hand
kann nur im Ursprung der generierten App oeffnen, hat kein ``evaluate`` und hoechstens
``grenze`` Aufrufe je Lauf. Jede Methode gibt ein ``dict`` zurueck; Fehler sind
``{"fehler": "<kennung>"}``, nie eine Ausnahme.

Die Logik (goto/click/fill/Konsole/Netz) stammt aus dem Playwright-Agenten der Engine, hier
auf das Noetigste und auf die Pruefung der App zugeschnitten. ``playwright`` wird erst beim
ersten echten Verbinden importiert.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit

logger = logging.getLogger(__name__)

GRENZE = 40
BEFUND_VERSUCHE = 5  # eigener kleiner Vorrat: der Befund laesst sich auch nach der Grenze noch abgeben
GRENZE_ANTWORT = {"fehler": "grenze_erreicht",
                  "hinweis": "Keine weiteren Aufrufe in diesem Lauf. Gib jetzt den Befund mit befund_abgeben ab; "
                             "das geht weiterhin. Was du nicht pruefen konntest, ist rot."}
MARKE = ".neu"  # legt pruefung._volumen_leeren vor jedem Lauf ab; die Hand beginnt dann frisch
# Teile von Fehlertexten (kleingeschrieben), die auf eine tote oder verlorene CDP-Verbindung deuten
VERBINDUNGSZEICHEN = ("has been closed", "target closed", "connection closed", "disconnected",
                      "econnrefused", "econnreset", "econnaborted", "ehostunreach", "enetunreach",
                      "connection refused", "connection reset", "socket hang up")
TEXT_MAX = 2000
ERGEBNISSE = {"bestanden", "rot", "nicht_gefunden"}
STANDARDPORT = {"http": 80, "https": 443}


def cdp_adresse(cdp_url: str, aufloesen: Callable[[str], str] = socket.gethostbyname) -> str:
    """Hostnamen in eine IP aufloesen: Chromium lehnt CDP-Anfragen ab, deren Host weder IP noch localhost ist."""
    teile = urlsplit(cdp_url)
    host = teile.hostname or ""
    try:
        ipaddress.ip_address(host)
        ip = host
    except ValueError:
        ip = aufloesen(host) if host else host
    netz = f"{ip}:{teile.port}" if teile.port else ip
    return urlunsplit((teile.scheme, netz, teile.path, teile.query, teile.fragment))


def _seitenfehler(fehler: Any) -> str:
    """Nicht abgefangene Ausnahme der Seite (``pageerror``) als Konsoleneintrag."""
    name = str(getattr(fehler, "name", "") or "")
    text = str(getattr(fehler, "message", "") or fehler)
    if name and not text.startswith(name):
        text = f"{name}: {text}"
    return f"pageerror: {text}"


def _verbindungsfehler(fehler: BaseException) -> bool:
    """Deutet die Ausnahme auf eine tote CDP-Verbindung (Browser/Ziel zu, getrennt, abgelehnt, zurueckgesetzt)?
    Playwright meldet das als ``TargetClosedError`` ("Target page, context or browser has been closed"),
    als "Connection closed"/"Browser has been closed" oder als Node-Fehler wie ``ECONNREFUSED``."""
    if isinstance(fehler, (ConnectionError, TimeoutError)) and not isinstance(fehler, TimeoutError):
        return True
    if type(fehler).__name__ == "TargetClosedError":
        return True
    # Nur die erste Zeile: darunter zitiert Playwright den Aufruf samt Selektor, und ein Selektor wie
    # "#disconnected" darf keinen Neuverbindungs-Versuch (und damit keinen doppelten Klick) ausloesen.
    text = (str(fehler).splitlines() or [""])[0].lower()
    return any(z in text for z in VERBINDUNGSZEICHEN)


class _Cdp:
    """Haelt das Playwright-Handle, damit es beim Neuverbinden und beim Lauf-Ende gestoppt werden kann
    (jedes ``sync_playwright().start()`` startet sonst einen Treiberprozess, der nie endet)."""

    def __init__(self) -> None:
        self._playwright: Any = None

    def verbinden(self, cdp_url: str) -> Any:
        """Per CDP an das laufende Chromium, erste Seite des ersten Kontexts. Die IP wird bei jedem
        Verbinden neu aufgeloest (die Sandbox bekommt je Auftrag einen neuen Container)."""
        from playwright.sync_api import sync_playwright  # spaet: Tests brauchen playwright nicht

        self.stoppen()
        self._playwright = sync_playwright().start()
        try:
            browser = self._playwright.chromium.connect_over_cdp(cdp_adresse(cdp_url))
            kontext = browser.contexts[0] if browser.contexts else browser.new_context()
            return kontext.pages[0] if kontext.pages else kontext.new_page()
        except Exception:
            self.stoppen()
            raise

    def stoppen(self) -> None:
        handle, self._playwright = self._playwright, None
        if handle is None:
            return
        try:
            handle.stop()
        except Exception as exc:  # noqa: BLE001 - ein totes Handle darf das Neuverbinden nicht verhindern
            logger.warning("Playwright liess sich nicht sauber stoppen: %s", type(exc).__name__)


def _herkunft(url: str) -> Optional[tuple]:
    teile = urlsplit(url)
    if not teile.scheme or not teile.hostname:
        return None
    try:
        port = teile.port or STANDARDPORT.get(teile.scheme)
    except ValueError:
        return None
    return (teile.scheme, teile.hostname.lower(), port)


class Hand:
    def __init__(self, cdp_url: str, ursprung: str, ablage: Path, grenze: int = GRENZE,
                 verbinden: Optional[Callable[[str], Any]] = None,
                 stoppen: Optional[Callable[[], None]] = None) -> None:
        self.cdp_url = cdp_url
        self.ursprung = ursprung.rstrip("/")
        self.ablage = Path(ablage)
        self.grenze = grenze
        if verbinden is None:
            cdp = _Cdp()
            verbinden, stoppen = cdp.verbinden, cdp.stoppen
        self._verbinden = verbinden
        self._stoppen = stoppen
        self._aufrufe = 0
        self._befunde = 0
        self._seite: Any = None
        self._konsole: List[str] = []
        self._netz: List[str] = []
        self._nummer = 0

    # -- Hilfen -------------------------------------------------------------------------
    def _trennen(self) -> None:
        """Verbindung sauber beenden und die Seite vergessen; das naechste ``_page`` verbindet neu."""
        self._seite = None
        if self._stoppen is not None:
            try:
                self._stoppen()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Trennen fehlgeschlagen: %s", type(exc).__name__)

    def _neuer_lauf(self) -> None:
        """Marke ``<ablage>/.neu`` da: neuer Testlauf. Alte Verbindung stoppen, Zaehler, Puffer und
        Screenshot-Nummer zuruecksetzen, Marke loeschen. Die Werkzeuge des Agenten legen die Marke nie an."""
        marke = self.ablage / MARKE
        try:
            if not marke.exists():
                return
        except OSError as exc:
            logger.warning("Marke nicht pruefbar: %s", type(exc).__name__)
            return
        self._trennen()
        self._aufrufe = 0
        self._befunde = 0
        self._konsole.clear()
        self._netz.clear()
        self._nummer = 0
        try:
            marke.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Marke nicht loeschbar: %s", type(exc).__name__)
        logger.info("Neuer Testlauf: Hand zurueckgesetzt")

    def _zaehlen(self) -> bool:
        """Beginn jedes Werkzeugaufrufs (zentral): erst ein neuer Lauf, dann die Grenze."""
        self._neuer_lauf()
        if self._aufrufe >= self.grenze:
            return False
        self._aufrufe += 1
        return True

    def _page(self) -> Any:
        if self._seite is not None and self._seite_zu(self._seite):
            logger.info("Seite ist geschlossen, verbinde neu")
            self._trennen()
        if self._seite is None:
            seite = self._verbinden(self.cdp_url)
            seite.on("console", lambda m: self._melden(seite, self._konsole, f"{m.type}: {m.text}"))
            seite.on("pageerror", lambda e: self._melden(seite, self._konsole, _seitenfehler(e)))
            seite.on("response", lambda r: self._antwort(seite, r))
            seite.on("requestfailed", lambda r: self._fehlgeschlagen(seite, r))
            self._seite = seite
        return self._seite

    @staticmethod
    def _seite_zu(seite: Any) -> bool:
        try:
            pruefen = getattr(seite, "is_closed", None)
            return bool(pruefen()) if callable(pruefen) else False
        except Exception:  # noqa: BLE001 - nicht pruefbar heisst: tot
            return True

    def _melden(self, seite: Any, puffer: List[str], eintrag: str) -> None:
        """Nur Meldungen, solange die Seite im Ursprung der App steht."""
        try:
            if self._im_ursprung(seite.url):
                puffer.append(eintrag)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Meldung verworfen: %s", exc)

    def _pfad(self, url: str, mit_abfrage: bool = False) -> str:
        """Pfad einer App-Anfrage; Ziele ausserhalb des Ursprungs nur als ``fremd`` (ohne Ort)."""
        if self._im_ursprung(url):
            teile = urlsplit(url)
            return teile.path + (f"?{teile.query}" if mit_abfrage and teile.query else "")
        return "fremd"

    def _antwort(self, seite: Any, antwort: Any) -> None:
        if antwort.status >= 400:
            self._melden(seite, self._netz, f"{antwort.status} {self._pfad(antwort.url, True)}")

    def _fehlgeschlagen(self, seite: Any, anfrage: Any) -> None:
        self._melden(seite, self._netz, f"fehlgeschlagen {self._pfad(anfrage.url)}")

    def _im_ursprung(self, url: str) -> bool:
        return url == "about:blank" or _herkunft(url) == _herkunft(self.ursprung)

    def _zurueck(self, seite: Any, fremd: str) -> Dict[str, Any]:
        """Seite ausserhalb des Ursprungs: zurueck zur Wurzel der App, nichts Fremdes weitergeben."""
        logger.warning("Seite verliess den Ursprung der App, zurueck zur Wurzel")
        try:
            seite.goto(self.ursprung + "/", wait_until="load", timeout=15000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Rueckkehr zum Ursprung fehlgeschlagen: %s", exc)
        return {"fehler": "fremder_ursprung", "adresse": fremd}

    def _lauf(self, f: Callable[[Any], Any]) -> Any:
        """Zaehlt genau einen Aufruf, verbindet bei Bedarf, haelt die Seite im Ursprung der App
        (vor und nach der Aktion) und macht aus jeder Ausnahme einen Fehler. Bricht die Verbindung
        ab (Sandbox neu gestartet), wird einmal neu verbunden und die Aktion einmal wiederholt."""
        if not self._zaehlen():
            return dict(GRENZE_ANTWORT)
        for versuch in (1, 2):
            try:
                seite = self._page()
            except Exception as exc:  # noqa: BLE001 - Verbindungsfehler gehen als Text an den Agenten
                logger.warning("Verbindung zum Browser fehlgeschlagen: %s", exc)
                return {"fehler": f"verbindung: {exc}"[:300]}
            ergebnis, tot = self._aktion(seite, f)
            if not tot:
                return ergebnis
            if versuch == 2:
                self._trennen()  # keine tote Verbindung (und keinen Treiber) liegen lassen
                return ergebnis
            logger.warning("Verbindung zum Browser verloren, verbinde neu und wiederhole einmal")
            self._trennen()
        return {"fehler": "verbindung"}  # unerreichbar

    def _aktion(self, seite: Any, f: Callable[[Any], Any]) -> tuple:
        """Fuehrt ``f`` aus. Gibt ``(ergebnis, verbindung_tot)`` zurueck."""
        try:
            if not self._im_ursprung(seite.url):
                return self._zurueck(seite, seite.url), False
            ergebnis = f(seite)
            if not self._im_ursprung(seite.url):
                return self._zurueck(seite, seite.url), False
            return ergebnis, False
        except Exception as exc:  # noqa: BLE001 - Zeitueberschreitung, Selektor nicht da usw.
            if _verbindungsfehler(exc) or self._seite_zu(seite):
                return {"fehler": f"verbindung: {exc}".splitlines()[0][:300]}, True
            try:
                if not self._im_ursprung(seite.url):
                    return self._zurueck(seite, seite.url), False
            except Exception:  # noqa: BLE001
                pass
            return {"fehler": str(exc).splitlines()[0][:300] if str(exc) else type(exc).__name__}, False

    # -- Werkzeuge ----------------------------------------------------------------------
    def oeffnen(self, pfad: str) -> Dict[str, Any]:
        ziel = urljoin(self.ursprung + "/", pfad) if "\\" not in pfad else ""

        def gehen(s: Any) -> Dict[str, Any]:
            if not ziel or _herkunft(ziel) != _herkunft(self.ursprung):
                return {"fehler": "fremder_ursprung"}
            s.goto(ziel, wait_until="load", timeout=15000)
            return {"ok": True, "url": s.url}

        return self._lauf(gehen)

    def klicken(self, selektor: str) -> Dict[str, Any]:
        return self._lauf(lambda s: (s.click(selektor, timeout=5000), {"ok": True})[1])

    def tippen(self, selektor: str, text: str) -> Dict[str, Any]:
        return self._lauf(lambda s: (s.fill(selektor, text, timeout=5000), {"ok": True})[1])

    def auswaehlen(self, selektor: str, wert: str) -> Dict[str, Any]:
        """Waehlt in einer Auswahlliste (select) den Eintrag mit diesem Wert oder dieser Beschriftung."""
        return self._lauf(lambda s: (s.select_option(selektor, wert, timeout=5000), {"ok": True})[1])

    def text(self, selektor: str) -> Dict[str, Any]:
        return self._lauf(lambda s: {"ok": True, "text": s.inner_text(selektor, timeout=5000)[:TEXT_MAX]})

    def warten(self, selektor: str, s: float = 5) -> Dict[str, Any]:
        ms = int(max(0.0, min(float(s), 30.0)) * 1000)
        return self._lauf(lambda seite: (seite.wait_for_selector(selektor, timeout=ms), {"ok": True})[1])

    def screenshot(self) -> Dict[str, Any]:
        def machen(seite: Any) -> Dict[str, Any]:
            self.ablage.mkdir(parents=True, exist_ok=True)
            name = f"{self._nummer + 1}.png"
            seite.screenshot(path=str(self.ablage / name), type="png", full_page=False)
            self._nummer += 1
            return {"ok": True, "datei": name}

        return self._lauf(machen)

    def konsole(self) -> Any:
        return self._lauf_liste(self._konsole)

    def netz(self) -> Any:
        return self._lauf_liste(self._netz)

    def _lauf_liste(self, puffer: List[str]) -> Any:
        def holen(_seite: Any) -> Any:
            meldungen = list(puffer)
            puffer.clear()
            return meldungen

        return self._lauf(holen)

    def seite(self) -> Dict[str, Any]:
        return self._lauf(lambda s: {"ok": True, "adresse": s.url, "titel": s.title(),
                                     "text": s.inner_text("body")[:TEXT_MAX]})

    def befund_abgeben(self, befund: Dict[str, Any]) -> Dict[str, Any]:
        # Zaehlt nicht gegen die Grenze der Werkzeuge: sonst geht ein Lauf, der sie ausschoepft, ohne Befund aus.
        self._neuer_lauf()
        if self._befunde >= BEFUND_VERSUCHE:
            return {"fehler": "grenze_erreicht"}
        self._befunde += 1
        fehler = _pruefe_befund(befund)
        if fehler:
            return {"fehler": fehler, "hinweis": BEFUND_FORM}
        self.ablage.mkdir(parents=True, exist_ok=True)
        (self.ablage / "befund.json").write_text(json.dumps(befund, ensure_ascii=False, indent=2),
                                                 encoding="utf-8")
        self._zur_startseite()
        return {"ok": True}

    def _zur_startseite(self) -> None:
        """Nach dem Befund: die App wieder auf ihrer Startseite zeigen. Der Browser ist derselbe, den der Mensch
        in der Vorschau sieht; ohne das bliebe dort die letzte Seite des Tests stehen (oft eine Fehlerseite)."""
        try:
            self._page().goto(self.ursprung + "/", wait_until="load", timeout=15000)
        except Exception as exc:  # noqa: BLE001 - der Befund ist abgegeben; das hier ist nur Aufraeumen
            logger.warning("Rueckkehr zur Startseite nach dem Befund fehlgeschlagen: %s", exc)


# Die Form, die _pruefe_befund verlangt - fuer den Agenten (Beschreibung des Werkzeugs und Hinweis bei Ablehnung).
BEFUND_FORM = (
    'Befund = {"gesamt": "gruen"|"rot", "funktionen": [Funktion, ...], "konsole": [str, ...], "netz": [str, ...]}. '
    'Funktion = {"name": str, "ergebnis": "bestanden"|"rot"|"nicht_gefunden", "schritte": [str, ...], '
    '"screenshot": str (Dateiname aus screenshot, z. B. "3.png"), "fehler": str ("" wenn bestanden)}. '
    'Alle Felder sind Pflicht. "bestanden" braucht mindestens einen Schritt und einen Screenshot. '
    '"gesamt" ist nur dann "gruen", wenn jede Funktion "bestanden" ist. "konsole"/"netz": Fehler aus den '
    'Werkzeugen konsole und netz, sonst [].'
)


def _pruefe_befund(befund: Any) -> str:
    """Form aus dem Entwurf (Abschnitt 3). Leer = gueltig, sonst die Kennung."""
    if not isinstance(befund, dict):
        return "befund_unvollstaendig"
    funktionen = befund.get("funktionen")
    if (not isinstance(funktionen, list) or not isinstance(befund.get("konsole"), list)
            or not isinstance(befund.get("netz"), list) or befund.get("gesamt") not in ("gruen", "rot")):
        return "befund_unvollstaendig"
    ohne_beleg = False
    alle_bestanden = True
    for f in funktionen:
        if (not isinstance(f, dict) or not isinstance(f.get("name"), str)
                or f.get("ergebnis") not in ERGEBNISSE or not isinstance(f.get("schritte"), list)
                or not isinstance(f.get("screenshot"), str) or not isinstance(f.get("fehler"), str)):
            return "befund_unvollstaendig"
        if f["ergebnis"] != "bestanden":
            alle_bestanden = False
        elif not f["schritte"] or not f["screenshot"]:
            ohne_beleg = True
    if befund["gesamt"] == "gruen" and not alle_bestanden:
        return "befund_unvollstaendig"
    return "bestanden_ohne_beleg" if ohne_beleg else ""
