"""Eine Sitzung der Regie oder des Pruefers mit Hermes: Vorabpruefung, eigener Heimordner, Aufruf, Zaehlung.

``ablauf.fahren`` ruft jede Sitzung als ``sitzung(lauf, rolle, max_turns)`` und bekommt ``Sitzung`` zurueck; der
Trockenlauf (``trocken.sitzung``) hat dieselbe Form. Was eine Sitzung geschafft hat, steht im Stand des Laufs, nie in
ihrer Ausgabe.

Gezaehlt wird, was das Budget-Skript fuer den Agenten der Rolle gebucht hat (``verbrauch``). Laesst sich das nicht
feststellen, zaehlt die Sitzung mit allem, was sie durfte.

Solange eine Sitzung laeuft, steht sie als ``sitzung_offen`` im Stand. Stirbt dieses Programm, laeuft Hermes weiter; am
Vermerk erkennt der naechste Start den Prozess (``laufende``) und kann seine Aufrufe nachzaehlen. Loeschen darf ihn nur,
wer im selben Zug die Aufrufe bucht.
"""

from __future__ import annotations

import itertools
import logging
import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePath
from typing import Any

import psutil

# Die Namen mit _ sind privat in probe/lauf.py: derselbe Weg zu Hermes, den Stufe 0 erprobt hat
from spaces.video.regie.probe.lauf import (Abrufen, Starten, _abbruch_grund, _baum_beenden, _hermes_lauf, _kuerzen,
                                           buchungen, mcp_bereit, vorab)

from .heim import heim_bauen
from .lauf import Lauf
from .server import ROLLEN, SERVER_NAME

LOG = logging.getLogger(__name__)

AGENTEN = {"regie": "video-regie", "pruefer": "video-pruefer"}
ZEITLIMIT_S = 5400
SERVER_LADEN_S = 120.0              # allein der Werkzeug-Server laedt auf einem vollen Rechner rund zehn
FRAGEN = {
    "regie": "Lies mit auftrag_lesen den Auftrag und arbeite ihn mit deinen Werkzeugen ab, bis für dich nichts mehr "
             "offen ist. Ende dann mit einem Satz.",
    "pruefer": "Lies mit pruefstoff_lesen den Prüfstoff, prüfe das Video und gib genau einen Befund mit befund_abgeben "
               "ab. Ende dann mit einem Satz.",
}
LESEN_PAUSEN_S = (0.5, 1.0, 2.0)    # zwischen den Versuchen, den Budgetstand zu lesen
BEENDEN_VERSUCHE = 10
# Schluessel, die dieses Programm selbst aus .env laedt (Setup, Stimme): Hermes braucht sie nie
_NIE_AN_HERMES = ("MARKETING_BILD_KEY", "ELEVENLABS_API_KEY")

SATZ_BUDGET = "Der Zugang lehnt weitere Aufrufe ab, das Budget für heute ist wohl verbraucht."
SATZ_ANMELDUNG = "Der Zugang zum Modell ist nicht angemeldet."
SATZ_KEIN_HERMES = "Das Programm hermes ist nicht zu finden. Mit --hermes lässt es sich angeben."
SATZ_ZAEHLT_NICHT = ("Die Sitzung lief, aber im Budget ist für {agent} nichts gebucht. Bitte prüfen, ob der Zugang zu "
                     "diesem Agenten gehört.")
SATZ_KEIN_STAND = "Der Budgetstand für {agent} ist nicht lesbar. Ohne ihn wird nichts gezählt, darum beginnt keine Sitzung."
SATZ_KEIN_ZUGANG = "Der Zugang für {agent} antwortet nicht. Läuft er?"
SATZ_LAEUFT_NOCH = ("Eine frühere Sitzung von Hermes läuft noch (PID {pid}). Es wurde nichts gestartet. Bitte warten, "
                    "bis sie endet, oder sie selbst beenden.")

Tagesstand = Callable[..., dict[str, Any]]


@dataclass
class Sitzung:
    """Ergebnis einer Sitzung. ``aufrufe`` zaehlt gegen den Deckel; ``abbruch`` ist der Satz, mit dem der Lauf haelt,
    ``None``, wenn die Sitzung von selbst zu Ende ging. ``geschaetzt``: ``aufrufe`` ist eine Obergrenze und darf den
    Lauf nur bis zum Deckel fuellen. ``offen``: Hermes lebt noch, der Vermerk im Stand muss bleiben."""

    aufrufe: int
    ausgabe: str
    abbruch: str | None
    geschaetzt: bool = False
    offen: bool = False


# --- Zaehlen -------------------------------------------------------------------------------------------------------


def budget_lesen(tagesstand: Tagesstand, agent: str, *, tag: str | None = None) -> tuple[Any, int] | None:
    """Datum und Buchungen des Agenten, mit ``tag`` die eines frueheren Tages. ``None``, wenn der Stand auch nach
    mehreren Versuchen nicht zu lesen ist oder den Agenten nicht nennt."""
    for pause in (*(LESEN_PAUSEN_S if tag is None else ()), None):
        try:
            stand = tagesstand() if tag is None else tagesstand(jetzt=datetime.fromisoformat(f"{tag}T23:59:59"))
            datum = stand.get("datum")
            if any(eintrag.get("agent") == agent for eintrag in stand["agenten"]) and tag in (None, datum):
                return datum, buchungen(agent, stand)
        except Exception as fehler:  # noqa: BLE001 - ein fremdes Skript; jeder Fehler heisst: nicht lesbar
            LOG.warning("Budgetstand nicht lesbar (%s)", type(fehler).__name__)
        if pause is not None:
            time.sleep(pause)
    return None


def verbrauch(tagesstand: Tagesstand, offen: dict[str, Any]) -> tuple[int, bool]:
    """Aufrufe der Sitzung aus dem Vermerk ``offen`` und ob die Zahl geschaetzt ist.

    Der Zaehler beginnt jeden Tag neu. Lag Mitternacht dazwischen, zaehlen der neue Tag und, was vom alten noch zu
    lesen ist, mindestens 1 und hoechstens, was die Sitzung durfte."""
    agent, hoechstens = AGENTEN[offen["rolle"]], offen["max_turns"]
    nachher = budget_lesen(tagesstand, agent)
    if nachher is None:
        return hoechstens, True
    datum, heute = nachher
    if datum == offen["datum"]:
        return (heute - offen["vorher"], False) if heute >= offen["vorher"] else (hoechstens, True)
    alt = budget_lesen(tagesstand, agent, tag=offen["datum"])
    gestern = 0 if alt is None else max(0, alt[1] - offen["vorher"])
    return min(max(1, gestern + heute), hoechstens), True


# --- Prozesse ------------------------------------------------------------------------------------------------------


def _startzeit(pid: int) -> float | None:
    """Mit der PID zusammen eindeutig; ``None``, wenn es den Prozess nicht (mehr) gibt."""
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, ValueError):
        return None


def laufende(offen: dict[str, Any]) -> int | None:
    """PID der Sitzung aus dem Vermerk ``offen``, falls sie noch laeuft: der vermerkte Prozess oder ein Hermes mit
    ihrem Heimordner. Den erben alle Nachfahren, also zaehlt auch einer, dessen Eltern schon weg sind (``ppid`` je
    Prozess zu fragen dauert auf einem vollen Rechner eine halbe Minute). Beendet nie etwas."""
    if offen["pid"] is not None and offen["gestartet"] is not None and _startzeit(offen["pid"]) == offen["gestartet"]:
        return offen["pid"]
    return next((prozess.pid for prozess in psutil.process_iter(["cmdline"]) if _gehoert_dazu(prozess, offen)), None)


def _nach_dem_beenden(offen: dict[str, Any]) -> int | None:
    """Wie ``laufende``, laesst einem eben beendeten Prozessbaum aber einen Moment, um zu verschwinden."""
    for _ in range(BEENDEN_VERSUCHE):
        pid = laufende(offen)
        if pid is None:
            break
        time.sleep(0.5)
    return pid


def _gehoert_dazu(prozess: psutil.Process, offen: dict[str, Any]) -> bool:
    """Ein Hermes mit dem Heimordner dieser Sitzung? Eine Startdatei von Hermes reicht ihre Argumente weiter; der
    Werkzeug-Server darunter ist kein Hermes. Darf seine Umgebung niemand lesen, zaehlt er, wenn die Argumente genau
    die dieser Sitzung sind: lieber einmal zu viel warten als zwei Sitzungen zugleich."""
    befehl, ende = prozess.info["cmdline"] or [], _argumente(offen["rolle"], offen["max_turns"])
    genau = befehl[-len(ende):] == ende
    if not genau and not any("hermes" in PurePath(teil).name.lower() for teil in befehl):
        return False
    try:
        return prozess.environ().get("HERMES_HOME") == offen["heim"]
    except psutil.NoSuchProcess:
        return False
    except (psutil.AccessDenied, OSError):
        return genau


def _argumente(rolle: str, max_turns: int) -> list[str]:
    return ["chat", "-q", FRAGEN[rolle], "-Q", "--max-turns", str(max_turns)]


# --- Sitzung mit Hermes --------------------------------------------------------------------------------------------


@dataclass
class HermesSitzung:
    """Startet je Aufruf ein frisches Hermes. ``zugaenge`` nennt je Rolle die Adresse, ``python`` startet den
    Werkzeug-Server, ``paket_ordner`` kommt nur fuer Hermes vor ``PYTHONPATH`` (z. B. ein Ordner mit dem Paket
    ``mcp``), ``tagesstand`` kommt aus dem Budget-Skript."""

    zugaenge: dict[str, str]
    hermes: str | None
    python: str
    paket_ordner: Path | None
    tagesstand: Tagesstand
    starten: Starten = subprocess.Popen
    abrufen: Abrufen | None = None
    _server_laedt: bool = field(default=False, init=False)      # einmal je Programmlauf geprueft

    def hindernis(self) -> str | None:
        """Was sich ohne Kosten vorher sagen laesst, fuer beide Rollen: Hermes, Zugaenge, Zeilen im Budget."""
        if self.hermes is None:
            return SATZ_KEIN_HERMES
        for rolle, agent in AGENTEN.items():
            if vorab(self.zugaenge[rolle], self.hermes, abrufen=self.abrufen):
                return SATZ_KEIN_ZUGANG.format(agent=agent)
            if budget_lesen(self.tagesstand, agent) is None:
                return SATZ_KEIN_STAND.format(agent=agent)
        return None

    def __call__(self, lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        agent = AGENTEN[rolle]
        if vorab(self.zugaenge[rolle], self.hermes, abrufen=self.abrufen):      # seit dem Start kann Zeit vergangen sein
            return Sitzung(0, "", SATZ_KEIN_ZUGANG.format(agent=agent))
        heim = self._heim(lauf, rolle, max_turns)
        satz = self._server_pruefen(lauf, rolle, heim)
        if satz is not None:
            return Sitzung(0, "", satz)
        vorher = budget_lesen(self.tagesstand, agent)
        if vorher is None:
            return Sitzung(0, "", SATZ_KEIN_STAND.format(agent=agent))
        offen = {"rolle": rolle, "vorher": vorher[1], "datum": vorher[0], "max_turns": max_turns, "heim": str(heim),
                 "pid": None, "gestartet": None}
        lauf.aendern(lambda stand: stand.update(sitzung_offen=offen))

        def starten(argumente: list[str], **angaben: Any) -> Any:
            prozess = self._ohne_schluessel(argumente, **angaben)
            try:
                offen.update(pid=prozess.pid, gestartet=_startzeit(prozess.pid))
                lauf.aendern(lambda stand: stand.update(sitzung_offen=offen))
            except BaseException:       # ohne Vermerk liefe Hermes unbemerkt weiter
                _baum_beenden(prozess.pid)
                raise
            return prozess

        try:
            ergebnis = _hermes_lauf(heim, [str(self.hermes), *_argumente(rolle, max_turns)], ZEITLIMIT_S, starten,
                                    self.paket_ordner)
        except KeyboardInterrupt:       # der Prozessbaum ist da schon beendet
            ergebnis = None
        if (ergebnis is None or ergebnis["haengt"]) and (pid := _nach_dem_beenden(offen)) is not None:
            return Sitzung(0, "", SATZ_LAEUFT_NOCH.format(pid=pid), offen=True)
        aufrufe, geschaetzt = verbrauch(self.tagesstand, offen)
        if ergebnis is None:
            return Sitzung(aufrufe, "", f"Die Sitzung von {agent} wurde mit Strg+C beendet.", geschaetzt)
        ausgabe = _kuerzen(str(ergebnis["ausgabe"]))
        lauf.protokoll("hermes", rolle=rolle, dauer_s=ergebnis["sekunden"], code=ergebnis["code"],
                       haengt=ergebnis["haengt"], aufrufe=aufrufe, geschaetzt=geschaetzt, ausgabe=ausgabe)
        return Sitzung(aufrufe, ausgabe, _abbruch(ergebnis, agent, aufrufe), geschaetzt)

    def _heim(self, lauf: Lauf, rolle: str, max_turns: int) -> Path:
        """Der naechste freie Ordner ``heim/<rolle>-<n>``: Jede Sitzung ist ein neues Gespraech."""
        for n in itertools.count(1):
            ziel = lauf.pfad("heim", f"{rolle}-{n}")
            if ziel.exists():
                continue
            try:
                return heim_bauen(ziel, rolle=rolle, lauf=lauf, zugang_url=self.zugaenge[rolle], python=self.python,
                                  max_turns=max_turns, umgebung=os.environ)
            except FileExistsError:     # eben entstanden, dann ist es nicht unserer
                continue
        raise AssertionError("unerreichbar")

    def _server_pruefen(self, lauf: Lauf, rolle: str, heim: Path) -> str | None:
        """Laedt Hermes den Werkzeug-Server? Ohne Modell; ein Satz, wenn nicht."""
        if self._server_laedt:
            return None
        bereit = mcp_bereit(heim, hermes=str(self.hermes), paket_ordner=self.paket_ordner,
                            zeitlimit_s=SERVER_LADEN_S, starten=self._ohne_schluessel, server=SERVER_NAME,
                            werkzeug=ROLLEN[rolle][0])
        if bereit["ok"]:
            self._server_laedt = True
            return None
        lauf.protokoll("server_laedt_nicht", grund=bereit["grund"], ausgabe=bereit["ausgabe"])
        if bereit["grund"] == "mcp-paket fehlt":
            return "Hermes fehlt das Paket mcp. Mit --paket-ordner lässt sich ein Ordner angeben, in dem es liegt."
        return "Hermes kann den Werkzeug-Server nicht laden, darum beginnt keine Sitzung."

    def _ohne_schluessel(self, argumente: list[str], **angaben: Any) -> Any:
        angaben["env"] = {name: wert for name, wert in angaben["env"].items() if name.upper() not in _NIE_AN_HERMES}
        return self.starten(argumente, **angaben)


def _abbruch(ergebnis: dict[str, Any], agent: str, aufrufe: int) -> str | None:
    """Der Satz zu einer Sitzung, nach der keine weitere beginnen soll. Der Text von Hermes geht nie hinein."""
    if ergebnis["haengt"]:
        return f"Die Sitzung von {agent} hat das Zeitlimit von {ZEITLIMIT_S // 60} Minuten überschritten."
    grund = _abbruch_grund(str(ergebnis["ausgabe"]))
    if grund is not None:
        return SATZ_BUDGET if grund.startswith("budget") else SATZ_ANMELDUNG
    if ergebnis["code"] is None:
        return "Hermes ließ sich nicht starten."
    if ergebnis["code"] != 0:
        return f"Hermes endete mit Fehlercode {ergebnis['code']}. Was schon abgegeben ist, bleibt erhalten."
    if aufrufe == 0:
        return SATZ_ZAEHLT_NICHT.format(agent=agent)
    return None
