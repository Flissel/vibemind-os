"""Die schnelle Spur: führt einen schon verstandenen Befehl direkt am PC aus und bucht ihn im Aufgabenbuch.

Das Buch ist dasselbe wie beim Werkzeug-Dienst: Läuft dort etwas, startet hier nichts, und umgekehrt. Der Not-Aus gilt
auch hier. Gebucht wird vor dem Start, geschlossen in jedem Fall.

Je Befehl ein Faden. ``beginne`` und ``halte_an`` nehmen nur kurz die Sperre; unter ihr wird nie auf Buch, Fenster oder
``fertig`` gewartet. Ein neuer Befehl löst alle früheren ab: Wer noch nicht gestartet hat, startet nicht mehr; wer auf
sein Fenster wartet, hört damit auf, und sein Programm geht trotzdem auf.

Der gesprochene Satz kommt hier nie an. Im Log steht nur ein Code oder der Name der Ausnahme, denn in ihrem Text kann
ein Pfad stehen.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from spaces.desktop import app_start, aufgaben

from .befehle import Befehl

LOG = logging.getLogger("desktop.sprache.schnell")

ABLOESEN_S = 2.0                # so lange wartet ein neuer Befehl auf das Ende seiner Vorgänger
SCHLIESSEN_VERSUCHE = 5
SCHLIESSEN_TAKT_S = 0.2

NOT_AUS = "Der Not-Aus ist gesetzt. Nichts gestartet. Zum Weitermachen die Datei STOP im Aufgaben-Ordner löschen."
_BELEGT = "Es läuft gerade eine andere Desktop-Aufgabe. Anhalten: zweimal Esc."
_VERDECKT = " Ein anderes Fenster liegt darüber."
_NICHT_VORN = " Das Fenster kam nicht nach vorn."
_ABGELOEST_IM_BUCH = "Ein neuer Befehl hat diesen abgelöst."

_BUCH = "Das Aufgabenbuch lässt sich gerade nicht lesen oder schreiben."
_WINDOWS = "Windows hat das Programm nicht gestartet."
_UNERWARTET = "Es gab einen unerwarteten Fehler."
_TUN = {"oeffnen": "öffnen", "vorholen": "nach vorn holen"}
_APP_GRUENDE = {
    "programm_fehlt": "Es ist auf diesem Rechner nicht installiert.",
    "fenster_unlesbar": "Die Liste der offenen Fenster ist gerade nicht lesbar.",
}


@dataclass(frozen=True)
class Ausgang:
    code: str                           # einer aus protokoll.AUSGAENGE
    art: str                            # Art der Meldung: "hinweis" oder "fehler"
    text: str                           # leer bei "abgeloest": Da gibt es nichts zu melden
    wartezeit_ms: int | None = None     # von beginne() bis direkt vor dem Programmstart; None: nichts gestartet


@dataclass(frozen=True)
class _Ende:
    """Ausgang samt dem, was im Buch am Schritt steht."""

    ausgang: Ausgang
    ok: bool = False
    echt: bool = False                  # Windows kann gehandelt haben
    meldung: str = ""                   # leer: wie im Ausgang

    @property
    def text(self) -> str:
        return self.ausgang.text or _ABGELOEST_IM_BUCH

    @property
    def zustand(self) -> str:
        if self.ausgang.code == "gescheitert":
            return "fehlgeschlagen"
        return "fertig" if self.ok and self.ausgang.code != "abgebrochen" else "abgebrochen"


class _Lauf:
    """Ein Befehl von ``beginne`` bis zu seinem Ausgang. ``grund`` und ``vorbei`` nur unter der Sperre setzen."""

    def __init__(self, befehl: Befehl, fertig: Callable[[Ausgang], None], vorgaenger: tuple[_Lauf, ...]) -> None:
        self.befehl, self.fertig, self.vorgaenger = befehl, fertig, vorgaenger
        self.seit = time.monotonic()
        self.grund: str | None = None   # "abgebrochen" oder "abgeloest", sobald er aufhören soll; der erste gilt
        self.vorbei = False


class SchnelleSpur:
    """Darf aus jedem Faden kommen, auch aus ``fertig``."""

    def __init__(self, *, trocken: bool, starten: Callable[..., Mapping[str, Any]] = app_start.ausfuehren) -> None:
        self._trocken, self._starten = trocken, starten
        self._lage = threading.Condition()          # die Sperre; meldet, wenn sich an einem Lauf etwas ändert
        self._laeufe: list[_Lauf] = []
        self._faeden: set[threading.Thread] = set()     # auch die, die gerade noch ``fertig`` rufen
        self._zu = False

    def beginne(self, befehl: Befehl, fertig: Callable[[Ausgang], None]) -> None:
        """Kehrt sofort zurück und löst ab, was noch läuft.

        ``fertig`` kommt genau einmal, immer aus einem eigenen Faden und ohne Sperre; ``laeuft`` zählt den Befehl dann
        nicht mehr. Nur wenn kein Faden startet, kommt es nicht: Dann wirft ``beginne`` RuntimeError, und alles bleibt,
        wie es war. Nach ``schliessen`` startet nichts mehr, der Ausgang ist dann ``abgebrochen``.
        """
        with self._lage:
            lauf = _Lauf(befehl, fertig, tuple(self._laeufe))
            faden = threading.Thread(target=self._fuehre, args=(lauf,), name="sprache-schnell", daemon=True)
            faden.start()       # er kommt erst weiter, wenn diese Sperre frei ist
            self._faeden.add(faden)
            self._beende_laeufe("abgeloest")
            self._laeufe.append(lauf)
            if self._zu:
                lauf.grund = "abgebrochen"

    def laeuft(self) -> bool:
        with self._lage:
            return bool(self._laeufe)

    def halte_an(self) -> bool:
        """Kehrt sofort zurück. ``True``, wenn etwas lief; was daraus wurde, sagt ``fertig``."""
        with self._lage:
            self._beende_laeufe("abgebrochen")
            return bool(self._laeufe)

    def schliessen(self, sekunden: float) -> None:
        """Hält an und wartet höchstens so lange, bis alles gebucht und gemeldet ist."""
        with self._lage:
            self._zu = True
            self._beende_laeufe("abgebrochen")
            faeden = self._faeden - {threading.current_thread()}
        ende = time.monotonic() + sekunden
        for faden in faeden:
            faden.join(max(0.0, ende - time.monotonic()))

    def _beende_laeufe(self, grund: str) -> None:
        """Nur unter der Sperre."""
        for lauf in self._laeufe:
            lauf.grund = lauf.grund or grund
        self._lage.notify_all()

    # --- Im Faden des Befehls ---------------------------------------------------------------

    def _fuehre(self, lauf: _Lauf) -> None:
        with self._lage:        # erst wenn ``beginne`` ihn eingetragen hat
            pass
        ausgang = Ausgang("gescheitert", "fehler", "Der Befehl ließ sich nicht ausführen: " + _UNERWARTET)
        try:
            ausgang = self._ausgang(lauf)
        except Exception as fehler:
            LOG.warning("Schnelle Spur gescheitert (%s)", _code(fehler))
        finally:
            with self._lage:
                lauf.vorbei = True
                self._laeufe.remove(lauf)
                self._lage.notify_all()
            try:
                lauf.fertig(ausgang)
            except Exception as fehler:
                LOG.warning("Ausgang nicht angenommen (%s)", _code(fehler))
            finally:
                with self._lage:
                    self._faeden.discard(threading.current_thread())

    def _ausgang(self, lauf: _Lauf) -> Ausgang:
        befehl = lauf.befehl
        if befehl.programm not in app_start.PROGRAMME or befehl.modus not in app_start.MODI:
            return Ausgang("gescheitert", "fehler", "Dieses Programm kann ich nicht öffnen.")
        with self._lage:
            frei = self._lage.wait_for(
                lambda: lauf.grund is not None or all(v.vorbei for v in lauf.vorgaenger), ABLOESEN_S)
            if lauf.grund is not None:
                return _aufgehoert(lauf.grund)
        if not frei:
            return Ausgang("belegt", "hinweis", _BELEGT)
        try:
            kennung = aufgaben.beginnen(f"Sprache: {_vorhaben(befehl)}", trocken=self._trocken)["id"]
        except Exception as fehler:
            return _nicht_gestartet(lauf, fehler)
        ende = self._schritt(lauf, kennung)
        _schliesse("Aufgabe", lambda: aufgaben.beenden(kennung, zustand=ende.zustand, ergebnis=ende.text))
        return ende.ausgang

    def _schritt(self, lauf: _Lauf, kennung: str) -> _Ende:
        """Bucht den Schritt, startet und trägt nach. Wirft nie, denn danach muss die Aufgabe geschlossen werden."""
        befehl, anfang = lauf.befehl, time.monotonic()
        try:
            _, schritt = aufgaben.schritt_beginnen(
                kennung, art="app", angaben={"programm": befehl.programm, "modus": befehl.modus}, braucht_blick=False)
        except Exception as fehler:
            return _Ende(_nicht_gestartet(lauf, fehler))
        ende = self._starte(lauf, kennung)
        dauer_ms = int((time.monotonic() - anfang) * 1000)
        _schliesse("Schritt", lambda: aufgaben.schritt_abschliessen(
            kennung, schritt["nr"], ok=ende.ok, echt=ende.echt, meldung=ende.meldung or ende.text, dauer_ms=dauer_ms))
        return ende

    def _starte(self, lauf: _Lauf, kennung: str) -> _Ende:
        befehl = lauf.befehl
        try:
            aufgaben.noch_erlaubt(kennung)
        except Exception as fehler:
            return _Ende(_nicht_gestartet(lauf, fehler))
        with self._lage:        # zuletzt, denn das Buch kann gehangen haben; was ab jetzt kommt, kam nach dem Start
            if lauf.grund is not None:
                return _Ende(_aufgehoert(lauf.grund))
        if self._trocken:
            text = f"Trockenlauf: {_vorhaben(befehl)}. Nichts ausgeführt."
            return _Ende(Ausgang("trocken", "hinweis", text), ok=True)
        wartezeit_ms = int((time.monotonic() - lauf.seit) * 1000)
        try:
            ergebnis = self._starten(befehl.programm, befehl.modus,
                                     darf=lambda: _spricht_dagegen(lauf, kennung) is None)
            return self._gestartet(lauf, kennung, ergebnis, wartezeit_ms)
        except app_start.AppFehler as fehler:
            grund = _APP_GRUENDE.get(_code(fehler), _UNERWARTET)
        except OSError:
            grund = _WINDOWS
        except Exception as fehler:
            LOG.warning("Start gescheitert (%s)", _code(fehler))
            grund = _UNERWARTET
        return _Ende(_gescheitert(befehl, grund), echt=True)

    def _gestartet(self, lauf: _Lauf, kennung: str, ergebnis: Mapping[str, Any], wartezeit_ms: int) -> _Ende:
        """Übersetzt das Ergebnis von ``app_start.ausfuehren``."""
        name, getan = _name(lauf.befehl), ergebnis["getan"]
        if getan == "nicht_offen":
            return _Ende(Ausgang("gescheitert", "fehler", f"{name} ist nicht offen."), echt=True)
        if getan == "nicht_vorn":
            return _Ende(Ausgang("gescheitert", "fehler", f"{name} ist offen, kam aber nicht nach vorn."), echt=True)
        if getan not in ("vorgeholt", "gestartet"):
            raise ValueError("unbekanntes Ergebnis")
        # Nur nach einem Start wurde gewartet. Ein unlesbares Buch beendet das Warten, angehalten hat aber niemand.
        grund = _spricht_dagegen(lauf, kennung) if getan == "gestartet" else None
        darueber = _VERDECKT if ergebnis.get("verdeckt_von") else ""
        if grund in ("abgebrochen", "abgeloest"):
            ausgang = _aufgehoert(grund, wartezeit_ms)
        elif getan == "vorgeholt":
            ausgang = Ausgang("vorgeholt", "hinweis", f"{name} ist vorn.{darueber}", wartezeit_ms)
        elif not ergebnis["fenster_da"]:
            ausgang = Ausgang("gestartet_ohne_fenster", "hinweis",
                              f"{name} ist gestartet, das Fenster ist noch nicht zu sehen.", wartezeit_ms)
        else:
            ausgang = Ausgang("geoeffnet", "hinweis",
                              f"{name} ist offen.{darueber if ergebnis['vorn'] else _NICHT_VORN}", wartezeit_ms)
        return _Ende(ausgang, ok=True, echt=True, meldung=app_start.meldung(ergebnis))


# ─── Hilfen ──────────────────────────────────────────────────────────────────


def _name(befehl: Befehl) -> str:
    return app_start.PROGRAMME[befehl.programm]["name"]


def _vorhaben(befehl: Befehl) -> str:
    return f"{_name(befehl)} {_TUN[befehl.modus]}"


def _code(fehler: Exception) -> str:
    """Der feste Code vor dem Doppelpunkt, sonst der Name der Ausnahme. Beides darf ins Log."""
    if isinstance(fehler, (aufgaben.AufgabenFehler, app_start.AppFehler)):
        code, trenner, _ = str(fehler).partition(":")
        if trenner:
            return code
    return type(fehler).__name__


def _aufgehoert(grund: str, wartezeit_ms: int | None = None) -> Ausgang:
    return Ausgang(grund, "hinweis", "Angehalten." if grund == "abgebrochen" else "", wartezeit_ms)


def _gescheitert(befehl: Befehl, grund: str) -> Ausgang:
    return Ausgang("gescheitert", "fehler", f"{_name(befehl)} ließ sich nicht {_TUN[befehl.modus]}: {grund}")


def _nicht_gestartet(lauf: _Lauf, fehler: Exception) -> Ausgang:
    """Das Buch hat vor dem Start abgelehnt oder hakt. Wer da schon aufhören sollte, meldet nur noch das."""
    if lauf.grund is not None:
        return _aufgehoert(lauf.grund)
    code = _code(fehler)
    if code == "not_aus":
        return Ausgang("not_aus", "fehler", NOT_AUS)
    if code == "aufgabe_laeuft":
        return Ausgang("belegt", "hinweis", _BELEGT)
    if code == "aufgabe_beendet":       # jemand hat sie von außen beendet
        return _aufgehoert("abgebrochen")
    LOG.warning("Nichts gestartet (%s)", code)
    return _gescheitert(lauf.befehl, _BUCH if isinstance(fehler, (aufgaben.AufgabenFehler, OSError)) else _UNERWARTET)


def _spricht_dagegen(lauf: _Lauf, kennung: str) -> str | None:
    """Warum das Warten auf das Fenster enden muss: ``abgebrochen``, ``abgeloest``, ``unlesbar`` oder ``None``."""
    if lauf.grund is None:
        try:
            aufgaben.noch_erlaubt(kennung)
        except Exception as fehler:
            return lauf.grund or ("abgebrochen" if _code(fehler) in ("not_aus", "aufgabe_beendet") else "unlesbar")
    return lauf.grund


def _schliesse(was: str, tun: Callable[[], object]) -> None:
    """Mehrere Versuche, solange jemand die Datei hält. Wirft nie: Der Ausgang steht schon fest.

    Bliebe die Aufgabe offen, nähme das Buch bis zu zehn Minuten lang keine neue an.
    """
    code = ""
    for versuch in range(SCHLIESSEN_VERSUCHE):
        if versuch:
            time.sleep(SCHLIESSEN_TAKT_S)
        try:
            tun()
            return
        except Exception as fehler:
            code = _code(fehler)
            if code == "aufgabe_beendet":       # von außen beendet: Dessen Eintrag gilt
                return
            if isinstance(fehler, aufgaben.AufgabenFehler) and code != "aufgabenbuch_unlesbar":
                break                           # das ändert auch ein weiterer Versuch nicht
    LOG.warning("%s nicht geschlossen (%s)", was, code)
