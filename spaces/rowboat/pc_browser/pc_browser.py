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
BEFEHL_ZEITLIMIT_S = 30.0
AUFLOESEN_ZEITLIMIT_S = 5.0
MAX_KOERPER = 40_000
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


class Dienst:
    """Führt Aufrufe aus, immer nur einen zugleich; hält fest, ob der eigene Arbeits-Tab offen ist."""

    def __init__(self, *, erlaubnis: Erlaubnis, kind: Kind | None, log: logging.Logger,
                 befehl_zeitlimit_s: float = BEFEHL_ZEITLIMIT_S,
                 aufloesen: Callable[[str], list[str]] | None = None,
                 aufloesen_zeitlimit_s: float = AUFLOESEN_ZEITLIMIT_S) -> None:
        self._erlaubnis = erlaubnis
        self._kind = kind
        self._log = log
        self._befehl_zeitlimit_s = befehl_zeitlimit_s
        self._aufloesen = aufloesen or adressen_von
        self._aufloesen_zeitlimit_s = aufloesen_zeitlimit_s
        self._sperre = threading.Lock()
        self._tab_offen = False
        self._tab_start = 0      # ``kind.starts`` der Instanz, in der der Arbeits-Tab offen ist

    @property
    def eingerichtet(self) -> bool:
        return self._kind is not None

    def ausfuehren(self, befehle: object, zweck: object) -> dict:
        """Führt einen Aufruf aus; jeder Ausstieg ist ``{"ok": False, "art": …, "meldung": …}``.

        Erfolg: ``{"ok": True, "ergebnisse": [{"befehl", "text", "abgeschnitten"}, …], "abgeschnitten": …}``. Das
        obere ``abgeschnitten`` ist wahr, sobald irgendein Text gekürzt wurde, je Befehl oder wegen der Summe.
        """
        anzahl = len(befehle) if isinstance(befehle, list) else 0
        # Regel 1: nie zwei Aufrufe zugleich, auch nicht, während einer am Fenster wartet (nie zwei Fenster).
        if not self._sperre.acquire(blocking=False):
            self._protokollieren(anzahl, [], "beschaeftigt")
            return _aus("beschaeftigt", _BESCHAEFTIGT)
        eingeordnet: list[Befehl] = []
        try:
            ergebnis = self._ablauf(befehle, zweck, eingeordnet)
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

    def _ablauf(self, befehle: object, zweck: object, eingeordnet: list[Befehl]) -> dict:
        try:
            liste, zweck_text = einordnen(befehle, zweck)
        except Abgelehnt as e:
            return _aus("nicht_erlaubt", e.meldung)
        eingeordnet.extend(liste)

        if not self._ziele_oeffentlich(liste):
            return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT)

        kind = self._kind
        if kind is None:
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET)

        entscheid = self._erlaubnis.entscheiden(liste, zweck_text)
        if not entscheid.erlaubt:
            return _aus(entscheid.art, entscheid.meldung)

        gelesen: list[tuple[Befehl, str]] = []
        wort_jetzt = TAB_NEU.split()[0]
        try:
            # Arbeits-Tab: gehört zu genau einer Instanz des Kindprozesses. Neu, wenn noch keiner offen ist oder der
            # Kindprozess seither beendet oder neu gestartet wurde. Nur dieser Ruf darf das Kind starten; danach
            # merkt sich der Dienst ``kind.starts``. Der Agent selbst kann ``tab …`` nie senden (Klasse gesperrt).
            if not (self._tab_offen and kind.laeuft() and kind.starts == self._tab_start):
                self._tab_offen = False
                self._erlaubnis.tab_unbekannt()
                kind.rufen(WERKZEUG, {ARGUMENT: TAB_NEU}, self._befehl_zeitlimit_s, neu_starten=True)
                self._tab_start = kind.starts
                self._tab_offen = True
            for befehl in liste:
                wort_jetzt = befehl.wort
                if befehl.klasse == "oeffnen" and befehl.ziel and not _ist_ip(befehl.ziel):
                    # Zweite Prüfung direkt vor dem Senden: die Bestätigung kann bis zu 60 s gedauert haben.
                    if not self._rechner_oeffentlich(befehl.ziel):
                        self._tab_unbekannt()
                        return _aus("nicht_erlaubt", _ADRESSE_NICHT_ERLAUBT, ergebnisse=_ergebnisse(gelesen))
                # Kein Befehl an eine andere Instanz als die des Arbeits-Tabs, und nie ein stiller Neustart.
                if kind.starts != self._tab_start:
                    raise KindFehler("beendet")
                text = kind.rufen(WERKZEUG, {ARGUMENT: befehl.text}, self._befehl_zeitlimit_s, neu_starten=False)
                gelesen.append((befehl, text))
                if befehl.klasse == "oeffnen" and befehl.ziel:
                    self._erlaubnis.tab_gesetzt(befehl.ziel)
                elif befehl.klasse == "handeln":
                    self._erlaubnis.tab_unbekannt()
        except KindFehler as e:
            self._tab_unbekannt()
            if not kind.laeuft() or kind.starts != self._tab_start:
                self._tab_offen = False
            return self._kindfehler(e.art, wort_jetzt, _ergebnisse(gelesen))
        ergebnisse = _ergebnisse(gelesen)
        return {"ok": True, "ergebnisse": ergebnisse, "abgeschnitten": any(x["abgeschnitten"] for x in ergebnisse)}

    @staticmethod
    def _kindfehler(art: str, wort: str, ergebnisse: list[dict]) -> dict:
        if art == "start":
            return _aus("nicht_eingerichtet", _NICHT_EINGERICHTET, ergebnisse=ergebnisse)
        if art == "zeit":
            return _aus("chrome_nicht_verbunden", _CHROME_NICHT_VERBUNDEN, ergebnisse=ergebnisse)
        return _aus("fehler", f"Der Browser meldet einen Fehler bei: {wort}.", ergebnisse=ergebnisse)

    def _ziele_oeffentlich(self, liste: list[Befehl]) -> bool:
        """Erste Prüfung vor der Bestätigung: jeder Rechnername der ``goto``-Befehle einmal je Aufruf.

        Grenze: Der Browser löst den Namen selbst noch einmal auf und folgt Weiterleitungen der Seite; beides sieht
        der Dienst nicht. Die Prüfung hält versehentliche und einfache Fälle ab, die Bestätigung am PC bleibt die
        eigentliche Sicherung. Die zweite Prüfung direkt vor jedem ``goto`` verkleinert das Zeitfenster, schließt es
        aber nicht, denn der Browser löst den Namen selbst auf; nur ein filternder Proxy würde die Verbindung an die
        geprüfte Adresse binden, und der gehört nicht zu diesem Schritt.
        """
        namen = dict.fromkeys(b.ziel for b in liste if b.klasse == "oeffnen" and b.ziel and not _ist_ip(b.ziel))
        return all(self._rechner_oeffentlich(rechner) for rechner in namen)

    def _rechner_oeffentlich(self, rechner: str) -> bool:
        """Löst ``rechner`` auf (mit Frist); wahr nur, wenn es Adressen gibt und jede öffentlich ist."""
        adressen = self._aufgeloest(rechner)
        return bool(adressen) and not any(ip_ist_lokal(a) for a in adressen)

    def _aufgeloest(self, rechner: str) -> list | None:
        """Ruft den Auflöser in einem eigenen Thread mit Frist; Ausnahme, Frist oder kein Ergebnis: ``None``."""
        fund: list[list] = []

        def laufen() -> None:
            try:
                fund.append(list(self._aufloesen(rechner)))
            except Exception:  # noqa: BLE001 - jede Störung heißt: nicht erlaubt
                pass

        faden = threading.Thread(target=laufen, name="pcb-aufloesen", daemon=True)
        faden.start()
        faden.join(self._aufloesen_zeitlimit_s)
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
