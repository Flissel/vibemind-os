"""Der Anschluss des zweiten Ausführers an den Starter am PC (``spaces/desktop/starter``), je Auftrag einer.

Der Starter fährt das fremde Programm; hier wird nur gerufen: ``POST /lauf``, ``GET /stand``, ``POST /stopp``. Der
Schlüssel geht nie über die Leitung, jeder Ruf trägt ein Zeichen über Zeit, Methode, Weg und Körper. Die Formel steht
ein zweites Mal in ``starter/dienst.py``, denn das Gehirn im Container hat jenen Ordner nicht. Derselbe feste Wert in
den Tests beider Seiten hält sie gleich.

**Nie doppelt, nie still weiter.** Der Start geht genau einmal hinaus, unter einer Kennung, die nur dieser Anschluss
kennt. ``auftrag`` kehrt nur zurück, wenn danach nichts mehr von ihm läuft:

- der Start ging nicht hinaus, wurde abgewiesen oder vom Starter abgelehnt,
- der Starter meldet den Lauf als beendet; das tut er erst, wenn das Programm samt Kindprozessen weg ist,
- der Starter kennt den Lauf nicht mehr. Mit dem alten Starter ist auch sein Programm zu Ende.

Ging die Antwort auf den Start verloren, entscheidet ``/stand``. Kennt der Starter die Kennung nicht, wird sie erst
gesperrt: Danach beginnt auch ein verspäteter Start nichts mehr. In jedem anderen Fall wirft ``auftrag``, und die Fahrt
(``desktop_ausfuehrer``) ruft ``stopp``, bis das ohne Fehler zurückkehrt. Bleibt auch das aus, beendet der Starter den
Lauf selbst, wenn ihn eine Weile niemand nach dem Stand fragt.

**Weg ist der Starter nur, wenn er abweist.** Dann nimmt niemand mehr Rufe an, und sein Programm ist mit ihm zu Ende.
Ein Name kann mehrere Adressen haben: Im Container führt zur zweiten oft kein Weg, das spricht nicht dagegen. Jeder
andere Fehler, auch jeder nach dem Verbinden, lässt offen, ob noch etwas läuft.

Fremder Text und der Auftrag stehen in keinem Log und in keinem Fehler.
"""
from __future__ import annotations

import errno
import hashlib
import hmac
import http.client
import json
import socket
import threading
import time
import uuid
from collections import deque
from functools import partial
from typing import Any, Callable, Mapping, Optional

from .desktop_ausfuehrer import GRUENDE_DES_ZWEITEN
from .desktop_schleife import ZEITGRENZE_SEKUNDEN
from .desktop_tagesrest import SCHLUESSEL_MINDESTLAENGE
from .desktop_zielapp import ziel_app

KOPF = "X-Vibemind-Starter"
BEREIT_S = 4.0                  # vor dem Start sieht noch kein Wächter nach Halt oder Zeitgrenze
ZEIT_S = 5.0                    # je Ruf; auf einen Stopp antwortet der Starter spätestens nach 4 s
TAKT_S = 1.0
MELDEN_S = 15
STILLE_S = 20.0                 # so lange darf der Starter schweigen; nach 30 s ohne Frage beendet er den Lauf selbst
HOECHSTENS_BYTES = 64 * 1024

# So sagt der Starter, dass schon der Aufruf nicht stimmte. Alle fünf fallen, bevor ein Lauf beginnen kann.
_FALSCH_GERUFEN = frozenset({"nur_lokal", "unbekannt", "falsche_methode", "zu_gross", "zweiter_aufruf_falsch"})

# Zu dieser Adresse führt kein Weg. Die Zahlen sind dieselben Fehler unter Windows.
_KEIN_WEG = frozenset({errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT,
                       10051, 10065, 10049, 10047})

# (methode, weg, koerper, koepfe, zeit_s) -> (status, inhalt). ``ConnectionRefusedError`` heißt: Es kam nichts an.
Senden = Callable[[str, str, bytes, "dict[str, str]", float], "tuple[int, bytes]"]


class StarterFehler(Exception):
    """Ob noch etwas läuft, ist offen. ``grund`` steht im Bericht, wenn die Fahrt daran endet."""

    grund = "zweiter_abgebrochen"


def zeichen(schluessel: str, methode: str, weg: str, koerper: bytes, zeit: int) -> str:
    """Belegt genau diese Anfrage. Der Vorsatz trennt es von den Zeichen des Sprachdienstes."""
    stoff = f"starter-v1\n{zeit}\n{methode} {weg}\n{hashlib.sha256(koerper).hexdigest()}"
    return f"{zeit}." + hmac.new(schluessel.encode("utf-8"), stoff.encode("utf-8"), hashlib.sha256).hexdigest()


def _verbinden(ziel: tuple[str, int], bis: float) -> socket.socket:
    """Wie ``socket.create_connection``, das aber nur den Fehler der letzten Adresse nennt.

    ``ConnectionRefusedError`` nur, wenn eine Adresse abwies und zu jeder anderen, die nicht abwies, kein Weg führt.
    Jede Adresse bekommt ihren Teil der Zeit bis ``bis``, damit eine stumme die nächste nicht aushungert.
    """
    adressen, fehler = socket.getaddrinfo(*ziel, type=socket.SOCK_STREAM), []
    for nummer, (familie, art, protokoll, _, adresse) in enumerate(adressen):
        rest = bis - time.monotonic()
        if rest <= 0:
            raise TimeoutError
        leitung = None
        try:
            leitung = socket.socket(familie, art, protokoll)
            leitung.settimeout(rest / (len(adressen) - nummer))
            leitung.connect(adresse)
            return leitung
        except OSError as einer:
            fehler.append(einer)
            if leitung is not None:
                leitung.close()
    abgewiesen = [einer for einer in fehler if isinstance(einer, ConnectionRefusedError)]
    if abgewiesen and all(einer in abgewiesen or einer.errno in _KEIN_WEG for einer in fehler):
        raise ConnectionRefusedError
    raise OSError("keine Verbindung")


def _senden(ziel: tuple[str, int], methode: str, weg: str, koerper: bytes, koepfe: dict[str, str],
            zeit_s: float) -> tuple[int, bytes]:
    """Eine Anfrage ohne Proxy und ohne Weiterleitung (``http.client`` kennt beides nicht).

    Im eigenen Faden: ``timeout`` gilt dort je Lesen und für die Namensauflösung gar nicht, ``zeit_s`` für alles.
    """
    aufgegeben, leitungen, ergebnis = threading.Event(), [], []
    bis = time.monotonic() + zeit_s

    def rufen() -> None:
        verbindung = http.client.HTTPConnection(*ziel)
        verbindung.auto_open = 0                      # verbunden wird nur hier, und nur einmal
        try:
            verbindung.sock = _verbinden(ziel, bis)
            leitungen.append(verbindung.sock)
            verbindung.sock.settimeout(zeit_s)
            verbindung.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)     # wie ``connect`` es täte
            if aufgegeben.is_set():
                return                            # nichts Verspätetes mehr hinausschicken
            verbindung.request(methode, weg, body=koerper or None, headers=koepfe)
            antwort = verbindung.getresponse()
            ergebnis.append((antwort.status, antwort.read(HOECHSTENS_BYTES + 1)))
        except Exception as fehler:  # noqa: BLE001 - wirft der Aufrufer weiter
            spaet = leitungen and isinstance(fehler, ConnectionRefusedError)
            ergebnis.append(ConnectionAbortedError() if spaet else fehler)      # verbunden: Es kann etwas ankommen
        finally:
            verbindung.close()

    faden = threading.Thread(target=rufen, name="desktop-starter-ruf", daemon=True)
    faden.start()
    faden.join(zeit_s)
    if not ergebnis:
        aufgegeben.set()
        for leitung in leitungen:
            try:
                leitung.shutdown(socket.SHUT_RDWR)    # weckt den Faden, der noch liest
            except OSError:
                pass
        raise TimeoutError
    if isinstance(ergebnis[0], Exception):
        raise ergebnis[0]
    return ergebnis[0]


class StarterAnschluss:
    """Die ``verbindung`` für ``ZweiterAusfuehrer``. Fährt genau einen Auftrag; ``stopp`` geht aus jedem Faden."""

    kann_trocken = True

    def __init__(self, ziel: tuple[str, int], *, schluessel: Callable[[], str], senden: Optional[Senden] = None,
                 schlafen: Optional[Callable[[float], Any]] = None, uhr: Callable[[], float] = time.monotonic,
                 wanduhr: Callable[[], float] = time.time) -> None:
        self._kennung = uuid.uuid4().hex
        self._schluessel = schluessel
        self._senden = senden or partial(_senden, ziel)
        self._uhr, self._wanduhr = uhr, wanduhr
        self._sperre = threading.Lock()
        self._benutzt: deque[str] = deque(maxlen=100)
        self._gerufen = False                     # ``auftrag`` gilt einmal
        self._stopp_gewollt = False
        self._steht = threading.Event()           # ein ``stopp`` ist gelungen
        self._schlafen = schlafen or self._steht.wait     # ein gelungener Stopp beendet die Pause

    def bereit(self) -> Optional[str]:
        """``None``, wenn ein Lauf beginnen könnte. Wirft nie: Die Fahrt verlöre sonst den Namen des Ausführers."""
        try:
            status, antwort = self._rufe("GET", "/stand", zeit_s=BEREIT_S)
            if status == 200 and antwort.get("ok") is True and "grund" in antwort:
                grund = antwort["grund"]
                return None if grund is None else _bekannt(grund) or "zweiter_nicht_erreichbar"
            sonst = "zweiter_schluessel" if status == 403 else "zweiter_nicht_erreichbar"
            return _ablehnung(status, antwort) or sonst
        except Exception:  # noqa: BLE001 - was auch immer es ist: Er lässt sich nicht fragen
            return "zweiter_nicht_erreichbar"

    def auftrag(self, text: str, melden: Callable[[str], None], halt: threading.Event, *,
                trocken: bool = True) -> dict[str, Any]:
        """Fährt den Auftrag zu Ende. Wann es zurückkehrt und wann es wirft, steht im Modulkopf."""
        app = ziel_app(text)
        if app is None:
            return _ende("keine_ziel_app")
        with self._sperre:
            if self._gerufen:
                raise StarterFehler("Dieser Anschluss hat seinen Auftrag schon.")
            self._gerufen = True
        if halt.is_set() or self._stopp_gewollt:
            return _ende("gestoppt")
        beginn = self._uhr()
        try:
            status, antwort = self._rufe("POST", "/lauf", {
                "id": self._kennung, "auftrag": text, "app": app, "trocken": trocken is not False,
                "grenze_s": ZEITGRENZE_SEKUNDEN})
        except UnicodeEncodeError:                # ein halbes Zeichen im Satz; es ging nichts hinaus
            return _ende("zweiter_aufruf_falsch")
        except ConnectionRefusedError:
            return _ende("zweiter_nicht_erreichbar")
        except Exception:  # noqa: BLE001 - ob er angekommen ist, sagt gleich ``/stand``
            status, antwort = 0, {}
        grund = _ablehnung(status, antwort)
        if grund is not None:
            return _ende(grund)
        return self._begleiten(status == 200 and antwort.get("ok") is True, beginn, melden)

    def stopp(self) -> None:
        """Hält den eigenen Lauf an und sperrt seine Kennung. Ohne Fehler nur, wenn danach nichts mehr läuft."""
        self._stopp_gewollt = True
        try:
            status, antwort = self._rufe("POST", "/stopp", {"id": self._kennung})
            steht = status == 200 and antwort.get("ok") is True
        except ConnectionRefusedError:
            steht = True                          # Der Starter ist weg und mit ihm alles, was er gestartet hat.
        except Exception:  # noqa: BLE001 - was auch immer es ist: Bestätigt ist nichts
            steht = False
        if not steht:                             # erst hier, sonst hinge der fremde Fehler samt Text daran
            raise StarterFehler("Der Starter hat das Anhalten nicht bestätigt.")
        self._steht.set()

    def rest_anhalten(self) -> Optional[bool]:
        """Hält an, was beim Starter noch läuft, gleich wer es begann. ``None``: Dort läuft nichts, oder er ist weg.
        ``False``: Ob noch etwas läuft, ist offen."""
        try:
            da, lauf = self._stand_fragen()
            if da and (lauf is None or lauf["zustand"] == "beendet"):
                return None
            if not da:
                return False
            self._kennung = lauf["id"]
            self.stopp()
            return True
        except ConnectionRefusedError:
            return None
        except Exception:  # noqa: BLE001 - was auch immer es ist: Bestätigt ist nichts
            return False

    def _begleiten(self, begonnen: bool, beginn: float, melden: Callable[[str], None]) -> dict[str, Any]:
        """Fragt nach dem Stand, bis nichts mehr läuft. ``begonnen``: Der Starter hat den Lauf zugesagt."""
        geantwortet, naechste = beginn, MELDEN_S
        while True:
            stand_schon = self._steht.is_set()
            da, lauf = self._stand()
            jetzt = self._uhr()
            if not da:
                if self._steht.is_set() or jetzt - geantwortet >= STILLE_S:
                    raise StarterFehler("Der Starter antwortet nicht.")
            elif lauf is None or lauf["id"] != self._kennung:
                if not begonnen:
                    self.stopp()                  # sperrt die Kennung; der verlorene Start kann noch kommen
                return _ende("zweiter_abgebrochen")
            elif lauf["zustand"] == "beendet":
                return _ergebnis(lauf.get("ergebnis"))
            else:
                begonnen, geantwortet = True, jetzt
                if stand_schon:
                    self._steht.clear()           # Er läuft doch noch: Die Pause soll wieder eine sein.
                seit = int(jetzt - beginn)
                if seit >= naechste:
                    melden(f"läuft seit {seit} s")
                    naechste = seit - seit % MELDEN_S + MELDEN_S
            self._schlafen(TAKT_S)

    def _stand(self) -> tuple[bool, Optional[Mapping[str, Any]]]:
        """Wie ``_stand_fragen``, aber jeder Fehler zählt als Schweigen."""
        try:
            return self._stand_fragen()
        except Exception:  # noqa: BLE001
            return False, None

    def _stand_fragen(self) -> tuple[bool, Optional[Mapping[str, Any]]]:
        """Ob der Starter brauchbar geantwortet hat, und sein letzter Lauf."""
        status, antwort = self._rufe("GET", "/stand")
        lauf = antwort.get("lauf", "fehlt")
        if status != 200 or antwort.get("ok") is not True:
            return False, None
        if lauf is None:
            return True, None
        lesbar = (isinstance(lauf, dict) and isinstance(lauf.get("id"), str) and isinstance(lauf.get("zustand"), str))
        return (True, lauf) if lesbar else (False, None)

    def _rufe(self, methode: str, weg: str, daten: Optional[dict[str, Any]] = None,
              zeit_s: Optional[float] = None) -> tuple[int, dict[str, Any]]:
        """Status und gelesenes JSON; ein leeres ``dict``, wenn es keins ist."""
        # Nicht ``\uXXXX``: Ein langer Satz aus Emojis wäre sonst größer, als der Starter annimmt.
        koerper = b"" if daten is None else json.dumps(daten, ensure_ascii=False).encode("utf-8")
        schluessel = self._schluessel()
        if len(schluessel) < SCHLUESSEL_MINDESTLAENGE:
            return 403, {"ok": False, "grund": "zweiter_schluessel"}      # dasselbe sagte der Starter auch
        koepfe = {KOPF: self._frisches_zeichen(schluessel, methode, weg, koerper), "Accept": "application/json"}
        if koerper:
            koepfe["Content-Type"] = "application/json"
        status, inhalt = self._senden(methode, weg, koerper, koepfe, ZEIT_S if zeit_s is None else zeit_s)
        try:
            antwort = json.loads(inhalt) if len(inhalt) <= HOECHSTENS_BYTES else None
        except (ValueError, RecursionError):
            antwort = None
        return status, antwort if isinstance(antwort, dict) else {}

    def _frisches_zeichen(self, schluessel: str, methode: str, weg: str, koerper: bytes) -> str:
        """Bei POST gilt ein Zeichen einmal. Derselbe Ruf in derselben Sekunde bekommt darum die nächste."""
        zeit = int(self._wanduhr())
        with self._sperre:
            while (eins := zeichen(schluessel, methode, weg, koerper, zeit)) in self._benutzt:
                zeit += 1
            if methode == "POST":
                self._benutzt.append(eins)
        return eins


def _bekannt(grund: Any) -> Optional[str]:
    return grund if isinstance(grund, str) and grund in GRUENDE_DES_ZWEITEN else None


def _ablehnung(status: int, antwort: Mapping[str, Any]) -> Optional[str]:
    """Der Grund, wenn der Starter selbst nein gesagt hat, so wie ihn der Bericht kennt; sonst ``None``."""
    grund = antwort.get("grund")
    if not 400 <= status < 500 or antwort.get("ok") is not False or not isinstance(grund, str):
        return None
    return "zweiter_aufruf_falsch" if grund in _FALSCH_GERUFEN else _bekannt(grund)


def _ende(grund: str) -> dict[str, Any]:
    zustand = "abgebrochen" if grund in ("gestoppt", "not_aus") else "fehlgeschlagen"
    return {"zustand": zustand, "grund": grund, "ergebnis": ""}


def _ergebnis(angabe: Any) -> dict[str, Any]:
    """Was der Starter über den beendeten Lauf sagt. Geprüft werden die Werte in ``desktop_ausfuehrer``."""
    if not isinstance(angabe, dict):
        return _ende("zweiter_abgebrochen")
    schritte = angabe.get("schritte")
    return {"zustand": angabe.get("zustand"), "grund": angabe.get("grund"), "ergebnis": angabe.get("ergebnis"),
            "schritte": schritte if type(schritte) is int and schritte >= 0 else 0}
