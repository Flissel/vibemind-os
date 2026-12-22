"""Eine Sitzung der Regie oder des Pruefers mit Hermes: Vorabpruefung, eigener Heimordner, Aufruf, Zaehlung.

``ablauf.fahren`` ruft jede Sitzung als ``sitzung(lauf, rolle, max_turns)`` und bekommt ``Sitzung`` zurueck; der
Trockenlauf (``trocken.sitzung``) hat dieselbe Form. Was eine Sitzung geschafft hat, steht im Stand des Laufs, nie in
ihrer Ausgabe.

Gezaehlt wird, was das Budget-Skript fuer den Agenten der Rolle gebucht hat. Laesst sich das nicht feststellen, zaehlt
die Sitzung mit allem, was sie durfte: lieber ein Halt zu frueh als ein Deckel, der nicht haelt.
"""

from __future__ import annotations

import itertools
import logging
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Die Namen mit _ sind privat in probe/lauf.py: derselbe Weg zu Hermes, den Stufe 0 erprobt hat
from spaces.video.regie.probe.lauf import (Abrufen, Starten, _abbruch_grund, _hermes_lauf, _kuerzen, buchungen,
                                           mcp_bereit, vorab)

from .heim import SERVER_NAME, heim_bauen
from .lauf import Lauf
from .server import ROLLEN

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
# Schluessel, die dieses Programm selbst aus .env laedt (Setup, Stimme): Hermes braucht sie nie
_NIE_AN_HERMES = ("MARKETING_BILD_KEY", "ELEVENLABS_API_KEY")

SATZ_BUDGET = "Der Zugang lehnt weitere Aufrufe ab, das Budget für heute ist wohl verbraucht."
SATZ_ANMELDUNG = "Der Zugang zum Modell ist nicht angemeldet."
SATZ_KEIN_HERMES = "Das Programm hermes ist nicht zu finden. Mit --hermes lässt es sich angeben."
SATZ_ZAEHLT_NICHT = ("Die Sitzung lief, aber im Budget ist für {agent} nichts gebucht. Bitte prüfen, ob der Zugang zu "
                     "diesem Agenten gehört.")


@dataclass
class Sitzung:
    """Ergebnis einer Sitzung. ``aufrufe`` zaehlt gegen den Deckel; ``abbruch`` ist der Satz, mit dem der Lauf haelt,
    ``None``, wenn die Sitzung von selbst zu Ende ging."""

    aufrufe: int
    ausgabe: str
    abbruch: str | None


def gebucht(tagesstand: Callable[[], dict[str, Any]], agent: str) -> int | None:
    """Heutige Buchungen des Agenten; ``None``, wenn sie nicht zu lesen sind oder das Skript ihn nicht kennt."""
    try:
        stand = tagesstand()
        bekannt = any(eintrag.get("agent") == agent for eintrag in stand["agenten"])
        return buchungen(agent, stand) if bekannt else None
    except Exception as fehler:  # noqa: BLE001 - ein fremdes Skript; jeder Fehler heisst: nicht lesbar
        LOG.warning("Budgetstand nicht lesbar (%s)", type(fehler).__name__)
        return None


@dataclass
class HermesSitzung:
    """Startet je Aufruf ein frisches Hermes. ``zugaenge`` nennt je Rolle die Adresse, ``python`` startet den
    Werkzeug-Server, ``paket_ordner`` kommt nur fuer Hermes vor ``PYTHONPATH`` (z. B. ein Ordner mit dem Paket
    ``mcp``), ``tagesstand`` kommt aus dem Budget-Skript."""

    zugaenge: dict[str, str]
    hermes: str | None
    python: str
    paket_ordner: Path | None
    tagesstand: Callable[[], dict[str, Any]]
    starten: Starten = subprocess.Popen
    abrufen: Abrufen | None = None
    _server_laedt: bool = field(default=False, init=False)      # einmal je Programmlauf geprueft

    def __call__(self, lauf: Lauf, rolle: str, max_turns: int) -> Sitzung:
        if self.hermes is None:
            return Sitzung(0, "", SATZ_KEIN_HERMES)
        if vorab(self.zugaenge[rolle], self.hermes, abrufen=self.abrufen):
            return Sitzung(0, "", f"Der Zugang für {AGENTEN[rolle]} antwortet nicht. Läuft er?")
        heim = self._heim(lauf, rolle, max_turns)
        satz = self._server_pruefen(lauf, rolle, heim)
        if satz is not None:
            return Sitzung(0, "", satz)
        vorher = gebucht(self.tagesstand, AGENTEN[rolle])
        befehl = [self.hermes, "chat", "-q", FRAGEN[rolle], "-Q", "--max-turns", str(max_turns)]
        ergebnis = _hermes_lauf(heim, befehl, ZEITLIMIT_S, self._ohne_schluessel, self.paket_ordner)
        nachher = gebucht(self.tagesstand, AGENTEN[rolle])
        ausgabe = _kuerzen(str(ergebnis["ausgabe"]))
        lauf.protokoll("hermes", rolle=rolle, dauer_s=ergebnis["sekunden"], code=ergebnis["code"],
                       haengt=ergebnis["haengt"], gebucht_vorher=vorher, gebucht_nachher=nachher, ausgabe=ausgabe)
        unklar = vorher is None or nachher is None or nachher < vorher      # kleiner: Mitternacht lag dazwischen
        aufrufe = max_turns if unklar else nachher - vorher
        return Sitzung(aufrufe, ausgabe, _abbruch(ergebnis, AGENTEN[rolle], aufrufe))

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
    if ergebnis["code"] == 0 and aufrufe == 0:
        return SATZ_ZAEHLT_NICHT.format(agent=agent)
    return None
