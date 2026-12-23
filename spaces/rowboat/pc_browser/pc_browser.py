"""Browser-Brücke am PC: der Dienst, der Befehle der Zentrale annimmt, am PC bestätigen lässt und ausführt.

Aufbau wie ``pc_suche.py`` (nur Standardbibliothek): lauscht nur auf der Tailnet-Adresse des PCs (Port 8159) und
beantwortet nur Anfragen der VM mit passender Kopfzeile ``X-PC-Browser-Key`` (Schlüssel aus dem Tresor,
``ROWBOAT_PC_BROWSER_KEY``). ``POST /befehle`` mit ``{"befehle": [...], "zweck": "..."}`` läuft so: Befehle
einordnen (``pcb_befehle``), Ziele von ``goto`` auflösen, am PC bestätigen lassen (``pcb_erlaubnis``), im eigenen
Arbeits-Tab über den Kindprozess ausführen (``pcb_kind``), Ergebnisse ausblenden und kürzen. Immer nur ein Aufruf
zugleich. Das Log nennt je Aufruf nur Zahl, Klassen, Rechnernamen und Ausgang, nie Befehle, Zweck oder Ergebnisse.

Als Datei starten (nicht per ``-m``: ``spaces/rowboat/__init__.py`` bricht den Paket-Import ab):
    pythonw spaces/rowboat/pc_browser/pc_browser.py --log <VIBEMIND_ROOT>/logs/rowboat/pc_browser.log
Aufgabe anlegen: ``pc_browser_aufgabe.ps1 -Install`` (nur nach Betreiber-OK).
"""
from __future__ import annotations

import argparse
import functools
import hmac
import ipaddress
import json
import logging
import os
import socket
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

_HIER = Path(__file__).resolve().parent
if str(_HIER) not in sys.path:
    sys.path.insert(0, str(_HIER))
# Nachbar ``pc_suche`` nur lesend: Vorgaben für Adresse und Absender, Zugriff auf den Tresor.
if str(_HIER.parent / "pc_suche") not in sys.path:
    sys.path.append(str(_HIER.parent / "pc_suche"))

import pc_suche  # noqa: E402
from pcb_befehle import (  # noqa: E402
    MAX_AUFRUF_ZEICHEN,
    MAX_ERGEBNIS_ZEICHEN,
    Abgelehnt,
    Befehl,
    ausblenden,
    einordnen,
    ip_ist_lokal,
    kuerzen,
)
from pcb_erlaubnis import Erlaubnis, einstellung_handeln, fragen_im_prozess  # noqa: E402
from pcb_kind import Kind, KindFehler  # noqa: E402

PORT = 8159
KOPFZEILE = "X-PC-Browser-Key"
TRESOR_NAME = "PC_BROWSER_KEY"
# Fristen: Rowboat bricht einen MCP-Aufruf nach 60 s ab, die Weiterleitung der Zentrale wartet 55 s. Darum hat jeder
# Aufruf hier EINE Frist von 50 s ab Eintritt in ``Dienst.ausfuehren``; jede Namensauflösung und jeder Befehl bekommt
# höchstens den Rest. Das Fenster (30 s) samt Nachlauf (5 s) und eine Auflösung (5 s) lassen davon noch 10 s übrig.
AUFRUF_BUDGET_S = 50.0
BEFEHL_ZEITLIMIT_S = 20.0
AUFLOESEN_ZEITLIMIT_S = 5.0
# 10 Befehle zu 2000 Zeichen und 200 Zeichen Zweck brauchen als JSON mit ``\uXXXX``-Schreibung rund 121 300 Bytes.
MAX_KOERPER = 130_000
HANDLER_TIMEOUT_S = 15     # Lese-Zeitlimit je Verbindung (langsame oder hängende Absender)
# Werkzeugname, Argument und Befehl für den eigenen Tab: alle drei laut Doku von Browser MCP; in Schritt 2 am
# Programm selbst zu prüfen.
WERKZEUG = "browser"
ARGUMENT = "command"
TAB_NEU = "tab new"

# Ungelesene Körper werden bis zu dieser Größe verworfen, damit Windows die Verbindung nicht per RST abbricht.
_VERWERFEN_HOECHSTENS = 4 * MAX_KOERPER

_BESCHAEFTIGT = "Der Browser ist beschäftigt – gleich noch einmal versuchen."
_NICHT_EINGERICHTET = "Browser MCP ist am PC nicht eingerichtet."
_ADRESSE_NICHT_ERLAUBT = "Diese Adresse ist über die Brücke nicht erlaubt."
_CHROME_NICHT_VERBUNDEN = "Chrome am PC ist nicht verbunden. Chrome öffnen und die Erweiterung verbinden."
_ZEIT_UM = "Die Zeit für diesen Aufruf ist um. Weniger Befehle in einen Aufruf legen."
_UNLESBAR = {"ok": False, "meldung": "Anfrage nicht lesbar"}

log = logging.getLogger("pc_browser")


@dataclass(frozen=True)
class Einstellungen:
    host: str
    vm_ip: str
    port: int = PORT


def einstellungen_vorgabe() -> Einstellungen:
    """Adresse des PCs und Absender (VM) wie bei der PC-Suche."""
    nachbar = pc_suche.Einstellungen(wurzeln=())
    return Einstellungen(host=nachbar.host, vm_ip=nachbar.vm_ip)


def adressen_von(rechner: str) -> list[str]:
    """IP-Adressen von ``rechner`` als Text, ohne Doppelte und ohne Zonen-Anhang ``%…``."""
    adressen = [str(info[4][0]).split("%", 1)[0] for info in socket.getaddrinfo(rechner, None)]
    return list(dict.fromkeys(adressen))


def _aus(art: str, meldung: str, **weiter: Any) -> dict:
    return {"ok": False, "art": art, "meldung": meldung, **weiter}


def _ist_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _ergebnisse(gelesen: list[tuple[Befehl, str]]) -> list[dict]:
    """Ausblenden, dann je Befehl auf ``MAX_ERGEBNIS_ZEICHEN`` kürzen und die Summe auf ``MAX_AUFRUF_ZEICHEN``."""
    rest = MAX_AUFRUF_ZEICHEN
    aus: list[dict] = []
    for befehl, roh in gelesen:
        text, abgeschnitten = kuerzen(ausblenden(roh), MAX_ERGEBNIS_ZEICHEN)
        if len(text) > rest:
            text, _ = kuerzen(text, rest)
            abgeschnitten = True
        rest -= len(text)
        aus.append({"befehl": befehl.text, "text": text, "abgeschnitten": abgeschnitten})
    return aus


class _ZeitUm(Exception):
    """Die Frist des Aufrufs ist vor dem nächsten Schritt abgelaufen; der Schritt wird nicht mehr gesendet."""


class Dienst:
    """Führt Aufrufe aus, immer nur einen zugleich; hält fest, ob der eigene Arbeits-Tab offen ist."""

    def __init__(self, *, erlaubnis: Erlaubnis, kind: Kind | None, log: logging.Logger,
                 befehl_zeitlimit_s: float = BEFEHL_ZEITLIMIT_S,
                 aufloesen: Callable[[str], list[str]] | None = None,
                 aufloesen_zeitlimit_s: float = AUFLOESEN_ZEITLIMIT_S,
                 uhr: Callable[[], float] = time.monotonic) -> None:
        self._erlaubnis = erlaubnis
        self._kind = kind
        self._log = log
        self._befehl_zeitlimit_s = befehl_zeitlimit_s
        self._aufloesen = aufloesen or adressen_von
        self._aufloesen_zeitlimit_s = aufloesen_zeitlimit_s
        self._uhr = uhr
        self._sperre = threading.Lock()
        self._tab_offen = False
        self._tab_start = 0      # ``kind.starts`` der Instanz, in der der Arbeits-Tab offen ist
        self._seit_tab_neu = 0   # Befehle, die seit ``TAB_NEU`` an das Kind gingen

    @property
    def eingerichtet(self) -> bool:
        return self._kind is not None

    def ausfuehren(self, befehle: object, zweck: object) -> dict:
        """Führt einen Aufruf aus; jeder Ausstieg ist ``{"ok": False, "art": …, "meldung": …}``.

        Erfolg: ``{"ok": True, "ergebnisse": [{"befehl", "text", "abgeschnitten"}, …], "abgeschnitten": …}``. Das
        obere ``abgeschnitten`` ist wahr, sobald irgendein Text gekürzt wurde, je Befehl oder wegen der Summe.
        Der ganze Aufruf hat höchstens ``AUFRUF_BUDGET_S`` ab hier; ist die Zeit vor einem Schritt um, endet er mit
        ``art`` ``zeit_um`` und den bis dahin gelesenen Ergebnissen.
        """
        ende = self._uhr() + AUFRUF_BUDGET_S
        anzahl = len(befehle) if isinstance(befehle, list) else 0
        # Regel 1: nie zwei Aufrufe zugleich, auch nicht, während einer am Fenster wartet (nie zwei Fenster).
        if not self._sperre.acquire(blocking=False):
            self._protokollieren(anzahl, [], "beschaeftigt")
            return _aus("beschaeftigt", _BESCHAEFTIGT)
        eingeordnet: list[Befehl] = []
        try:
            ergebnis = self._ablauf(befehle, zweck, eingeordnet, ende)
        except Exception as e:  # noqa: BLE001 - nur der Typ, nie Inhalte
            self._tab_unbekannt()
            ergebnis = _aus("fehler", f"Interner Fehler im Dienst: {type(e).__name__}.")
        finally:
            self._sperre.release()
        self._protokollieren(anzahl, eingeordnet, "erlaubt" if ergebnis["ok"] else ergebnis["art"])
        return ergebnis

    def stoppen(self) -> None:
        if self._kind is not None:
            self._kind.stoppen()
        self._tab_offen = False

    # --- intern -------------------------------------------------------------------------------------------

    def _ablauf(self, befehle: object, zweck: object, eingeordnet: list[Befehl], ende: float) -> dict:
        gelesen: list[tuple[Befehl, str]] = []
        try:
            return self._schritte(befehle, zweck, eingeordnet, ende, gelesen)
        except _ZeitUm:
            # Der nächste Schritt ging nicht mehr hinaus; der Tab bleibt, wo er ist, das Kind läuft weiter.
            return _aus("zeit_um", _ZEIT_UM, ergebnisse=_ergebnisse(gelesen))

    def _rest(self, ende: float) -> float:
        """Rest der Frist dieses Aufrufs; ist er aufgebraucht, endet der Aufruf vor dem nächsten Schritt."""
        rest = ende - self._uhr()
        if rest <= 0:
            raise _ZeitUm
        return rest

    def _schritte(self, befehle: object, zweck: object, eingeordnet: list[Befehl], ende: float,
                  gelesen: list[tuple[Befehl, str]]) -> dict:
        try:
            liste, zweck_text = einordnen(befehle, zweck)
        except Abgelehnt as e:
            return _aus("nicht_erlaubt", e.meldung)
        eingeordnet.extend(liste)

        if not self._ziele_oeffentlich(liste, ende):
            return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT)

        kind = self._kind
        if kind is None:
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET)

        # Ist der Arbeits-Tab mit seinem Kindprozess seit dem letzten Aufruf verschwunden, erfährt das die
        # Erlaubnis-Stelle VOR der Entscheidung: sonst gälte eine Freigabe für einen Ort, an dem kein Tab mehr steht.
        if self._tab_offen and not (kind.laeuft() and kind.starts == self._tab_start):
            self._tab_offen = False
            self._tab_unbekannt()

        # Die Bestätigung wird nicht verkürzt (das Fenster hat seine eigene Frist); der Rest wird danach geprüft.
        entscheid = self._erlaubnis.entscheiden(liste, zweck_text)
        if not entscheid.erlaubt:
            return _aus(entscheid.art, entscheid.meldung)

        wort_jetzt = TAB_NEU.split()[0]
        chrome_frage = True   # Zeitablauf bei ``TAB_NEU`` oder dem ersten Befehl danach heißt: Chrome fehlt.
        try:
            # Arbeits-Tab: gehört zu genau einer Instanz des Kindprozesses. Neu, wenn noch keiner offen ist oder der
            # Kindprozess seither beendet oder neu gestartet wurde. Nur dieser Ruf darf das Kind starten; danach
            # merkt sich der Dienst ``kind.starts``. Der Agent selbst kann ``tab …`` nie senden (Klasse gesperrt).
            if not (self._tab_offen and kind.laeuft() and kind.starts == self._tab_start):
                rest = self._rest(ende)
                self._tab_offen = False
                self._erlaubnis.tab_unbekannt()
                kind.rufen(WERKZEUG, {ARGUMENT: TAB_NEU}, min(self._befehl_zeitlimit_s, rest), neu_starten=True)
                self._tab_start = kind.starts
                self._tab_offen = True
                self._seit_tab_neu = 0
            for befehl in liste:
                wort_jetzt = befehl.wort
                self._rest(ende)
                if befehl.klasse == "oeffnen" and befehl.ziel and not _ist_ip(befehl.ziel):
                    # Zweite Prüfung direkt vor dem Senden: die Bestätigung kann bis zu 35 s gedauert haben.
                    if not self._rechner_oeffentlich(befehl.ziel, ende):
                        self._tab_unbekannt()
                        return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT, ergebnisse=_ergebnisse(gelesen))
                rest = self._rest(ende)
                # Kein Befehl an eine andere Instanz als die des Arbeits-Tabs, und nie ein stiller Neustart.
                if kind.starts != self._tab_start:
                    raise KindFehler("beendet")
                chrome_frage = self._seit_tab_neu == 0
                self._seit_tab_neu += 1
                text = kind.rufen(WERKZEUG, {ARGUMENT: befehl.text}, min(self._befehl_zeitlimit_s, rest),
                                  neu_starten=False)
                gelesen.append((befehl, text))
                if befehl.klasse == "oeffnen" and befehl.ziel:
                    self._erlaubnis.tab_gesetzt(befehl.ziel)
                elif befehl.klasse == "handeln":
                    self._erlaubnis.tab_unbekannt()
        except KindFehler as e:
            self._tab_unbekannt()
            if not kind.laeuft() or kind.starts != self._tab_start:
                self._tab_offen = False
            return self._kindfehler(e.art, wort_jetzt, chrome_frage, _ergebnisse(gelesen))
        ergebnisse = _ergebnisse(gelesen)
        return {"ok": True, "ergebnisse": ergebnisse, "abgeschnitten": any(x["abgeschnitten"] for x in ergebnisse)}

    @staticmethod
    def _kindfehler(art: str, wort: str, chrome_frage: bool, ergebnisse: list[dict]) -> dict:
        """``zeit`` bei ``TAB_NEU`` oder beim ersten Befehl danach: Chrome fehlt; später: die Seite war zu langsam."""
        if art == "start":
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET, ergebnisse=ergebnisse)
        if art == "zeit" and chrome_frage:
            return _aus("chrome_nicht_verbunden", _CHROME_NICHT_VERBUNDEN, ergebnisse=ergebnisse)
        if art == "zeit":
            return _aus("fehler", f"Die Seite hat zu lange gebraucht bei: {wort}.", ergebnisse=ergebnisse)
        return _aus("fehler", f"Der Browser meldet einen Fehler bei: {wort}.", ergebnisse=ergebnisse)

    def _ziele_oeffentlich(self, liste: list[Befehl], ende: float) -> bool:
        """Erste Prüfung vor der Bestätigung: jeder Rechnername der ``goto``-Befehle einmal je Aufruf.

        Grenze: Der Browser löst den Namen selbst noch einmal auf und folgt Weiterleitungen der Seite; beides sieht
        der Dienst nicht. Die Prüfung hält versehentliche und einfache Fälle ab, die Bestätigung am PC bleibt die
        eigentliche Sicherung. Die zweite Prüfung direkt vor jedem ``goto`` verkleinert das Zeitfenster, schließt es
        aber nicht, denn der Browser löst den Namen selbst auf; nur ein filternder Proxy würde die Verbindung an die
        geprüfte Adresse binden, und der gehört nicht zu diesem Schritt.
        """
        namen = dict.fromkeys(b.ziel for b in liste if b.klasse == "oeffnen" and b.ziel and not _ist_ip(b.ziel))
        return all(self._rechner_oeffentlich(rechner, ende) for rechner in namen)

    def _rechner_oeffentlich(self, rechner: str, ende: float) -> bool:
        """Löst ``rechner`` auf (mit Frist); wahr nur, wenn es Adressen gibt und jede öffentlich ist."""
        adressen = self._aufgeloest(rechner, min(self._aufloesen_zeitlimit_s, self._rest(ende)))
        return bool(adressen) and not any(ip_ist_lokal(a) for a in adressen)

    def _aufgeloest(self, rechner: str, frist_s: float) -> list | None:
        """Ruft den Auflöser in einem eigenen Thread mit Frist; Ausnahme, Frist oder kein Ergebnis: ``None``."""
        fund: list[list] = []

        def laufen() -> None:
            try:
                fund.append(list(self._aufloesen(rechner)))
            except Exception:  # noqa: BLE001 - jede Störung heißt: nicht erlaubt
                pass

        faden = threading.Thread(target=laufen, name="pcb-aufloesen", daemon=True)
        faden.start()
        faden.join(frist_s)
        if faden.is_alive() or not fund:
            return None
        return fund[0]

    def _tab_unbekannt(self) -> None:
        try:
            self._erlaubnis.tab_unbekannt()
        except Exception as e:  # noqa: BLE001 - nur der Typ
            self._log.warning("Erlaubnis-Stelle: tab_unbekannt fehlgeschlagen (%s)", type(e).__name__)

    def _protokollieren(self, anzahl: int, eingeordnet: list[Befehl], ausgang: str) -> None:
        klassen = ",".join(dict.fromkeys(b.klasse for b in eingeordnet)) or "-"
        ziele = ",".join(dict.fromkeys(b.ziel for b in eingeordnet if b.ziel)) or "-"
        self._log.info("Aufruf: %d Befehle, Klassen %s, Ziele %s, Ausgang %s", anzahl, klassen, ziele, ausgang)


def handler_bauen(einst: Einstellungen, schluessel: str, dienst: Dienst) -> type[BaseHTTPRequestHandler]:
    erwartet = schluessel.encode("utf-8")

    class PcBrowserHandler(BaseHTTPRequestHandler):
        server_version = "pc-browser"
        sys_version = ""
        timeout = HANDLER_TIMEOUT_S

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - kein Zugriffslog
            pass

        def _antworten(self, status: int, daten: Any = None) -> None:
            roh = b"" if daten is None else json.dumps(daten, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if roh:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            if roh:
                self.wfile.write(roh)

        def _zugelassen(self) -> bool:
            if self.client_address[0] != einst.vm_ip:
                return False
            gegeben = (self.headers.get(KOPFZEILE) or "").encode("utf-8")
            return bool(gegeben) and hmac.compare_digest(gegeben, erwartet)

        def _koerper_verwerfen(self) -> None:
            # Ungelesener Körper im Empfangspuffer lässt Windows die Verbindung beim Schließen per RST abbrechen
            # (WinError 10053): der Absender sähe dann „PC ist aus“ statt der Antwort.
            try:
                laenge = min(int(self.headers.get("Content-Length") or "0"), _VERWERFEN_HOECHSTENS)
            except ValueError:
                laenge = 0
            while laenge > 0:
                try:
                    stueck = self.rfile.read(min(laenge, 65536))
                except OSError:
                    return
                if not stueck:
                    return
                laenge -= len(stueck)

        def _abweisen(self) -> bool:
            if not self._zugelassen():
                self._koerper_verwerfen()
                self.close_connection = True
                self._antworten(403)
                return True
            return False

        def do_GET(self) -> None:  # noqa: N802
            if self._abweisen():
                return
            if self.path == "/health":
                self._antworten(200, {"status": "ok", "eingerichtet": dienst.eingerichtet})
            else:
                self._antworten(405)

        def do_POST(self) -> None:  # noqa: N802
            if self._abweisen():
                return
            if self.path != "/befehle":
                self._koerper_verwerfen()
                self._antworten(405)
                return
            try:
                laenge = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                laenge = 0
            if not 0 < laenge <= MAX_KOERPER:
                self._koerper_verwerfen()
                self.close_connection = True
                self._antworten(400, _UNLESBAR)
                return
            try:
                koerper = json.loads(self.rfile.read(laenge).decode("utf-8"))
                if not isinstance(koerper, dict):
                    raise ValueError("kein Objekt")
            except (ValueError, UnicodeDecodeError, RecursionError):
                self._antworten(400, _UNLESBAR)
                return
            ergebnis = dienst.ausfuehren(koerper.get("befehle"), koerper.get("zweck"))
            self._antworten(503 if ergebnis.get("art") == "beschaeftigt" else 200, ergebnis)

        def _nicht_erlaubt(self) -> None:
            if self._abweisen():
                return
            self._koerper_verwerfen()
            self._antworten(405)

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _nicht_erlaubt  # noqa: N815

    return PcBrowserHandler


def _log_einrichten(datei: str | None) -> None:
    if datei:
        Path(datei).parent.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.FileHandler(datei, encoding="utf-8")
    else:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    for alt in list(log.handlers):
        log.removeHandler(alt)
        alt.close()
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def _einstellungsdatei() -> Path:
    """Schalter für ``handeln`` im Benutzerordner des PCs, außerhalb von Repo und Suchwurzeln."""
    lokal = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(lokal) / "VibeMind" / "pc-browser" / "einstellungen.json"


def main(argv: list[str] | None = None, *, tresor: Callable[[str], str | None] | None = None,
         schlafen: Callable[[float], None] = time.sleep, server_klasse: Any = ThreadingHTTPServer) -> int:
    parser = argparse.ArgumentParser(prog="pc_browser", description="Browser-Brücke für Rowboat am PC")
    parser.add_argument("--log", help="Logdatei (Start, Stopp, Fehlertyp, je Aufruf eine Zeile ohne Inhalte)")
    args = parser.parse_args(argv)
    _log_einrichten(args.log)
    einst = einstellungen_vorgabe()
    try:
        holen = tresor or pc_suche._tresor_laden()
    except Exception as e:  # noqa: BLE001
        log.error("Tresor-Zugriff nicht ladbar: %s", type(e).__name__)
        return 2
    # OpenFang startet bei der Anmeldung evtl. später: bis zu 10 Versuche im Abstand von 30 s.
    schluessel = None
    for versuch in range(10):
        schluessel = (holen(TRESOR_NAME) or "").strip() or None
        if schluessel:
            break
        if versuch < 9:
            schlafen(30)
    if not schluessel:
        log.error("Schlüssel fehlt im Tresor (ROWBOAT_PC_BROWSER_KEY) – beendet.")
        return 2
    einstellung = _einstellungsdatei()
    fenster = [sys.executable, str(_HIER / "pcb_fenster.py")]
    erlaubnis = Erlaubnis(functools.partial(fragen_im_prozess, befehl=fenster),
                          handeln_an=functools.partial(einstellung_handeln, einstellung))
    # Schritt 1: Browser MCP ist noch nicht eingerichtet, also kein Kindprozess.
    dienst = Dienst(erlaubnis=erlaubnis, kind=None, log=log)
    handler = handler_bauen(einst, schluessel, dienst)
    del schluessel
    # Tailscale kann bei der Anmeldung später kommen als dieser Dienst: Bindung bis zu 1 h wiederholen.
    server = None
    for versuch in range(120):
        try:
            server = server_klasse((einst.host, einst.port), handler)
            break
        except OSError as e:
            if versuch == 0:
                log.warning("Bindung an %s:%d noch nicht möglich (%s), versuche weiter", einst.host, einst.port,
                            type(e).__name__)
            schlafen(30)
    if server is None:
        log.error("Bindung an %s:%d gescheitert – beendet.", einst.host, einst.port)
        return 3
    log.info("PC-Browser gestartet auf %s:%d (nur von %s), Browser MCP eingerichtet: %s", einst.host, einst.port,
             einst.vm_ip, "ja" if dienst.eingerichtet else "nein")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        dienst.stoppen()
        log.info("PC-Browser beendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
