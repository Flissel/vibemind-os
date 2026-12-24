"""Der wirkliche Starter als eigener Prozess, nur seine Ränder sind Attrappen (test_desktop_freefall_kette.py).

Aufruf aus der Wurzel des Repos: ``python starter_fuer_die_kette.py <ordner> [<sekunden>]``. Es läuft
``dienst.main`` mit den Einstellungen aus der Umgebung, dahinter der wirkliche Lauf und das wirkliche ``Programm`` samt
Job. Ersetzt sind:

- das fremde Programm: ``stellvertreter_freefall.py`` mit ``angabe.json``; jeder Start steht in ``starts.jsonl``
- die Fensterliste: ``fenster.json``
- der Start der Ziel-App: trägt ihr Fenster dort ein und ihren Namen in ``apps.jsonl``
- die Auskunft des Abo-Zugangs: immer gesund
"""
from __future__ import annotations

import json
import os
import sys
import threading
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT)]

from spaces.desktop import app_start, blick  # noqa: E402
from spaces.desktop.starter import dienst, zielapp  # noqa: E402
from spaces.desktop.starter.lauf import Starter  # noqa: E402
from spaces.desktop.starter.prozess import Programm  # noqa: E402

STELLVERTRETER = ROOT / "spaces/desktop/tests/stellvertreter_freefall.py"
HOECHSTENS_S = 120.0             # Sicherheitsnetz: Kein Starter überlebt einen abgestürzten Test lange


def verboten(*_, **__) -> None:
    print("Attrappe umgangen", file=sys.stderr, flush=True)
    os._exit(99)


def main(ort: Path, hoechstens_s: float = HOECHSTENS_S) -> int:
    def merken(datei: str, wert) -> None:
        with (ort / datei).open("a", encoding="utf-8") as f:
            f.write(json.dumps(wert) + "\n")

    def programm(befehl, umgebung, ordner, *, gehirn_port):
        merken("starts.jsonl", befehl)
        return Programm([sys._base_executable, str(STELLVERTRETER), str(ort / "angabe.json"), *befehl[1:]], umgebung,
                        ordner, gehirn_port=gehirn_port)

    def liste():
        return json.loads((ort / "fenster.json").read_text("utf-8"))

    def starten(pfad):
        merken("apps.jsonl", pfad.name)
        (ort / "fenster.json").write_text(json.dumps([*liste(), {"programm": pfad.stem, "titel": "Neu"}]), "utf-8")

    app_start.starten = app_start.fensterklasse = blick.sichtbare_fenster = verboten
    zielapp.programmdatei = lambda name: Path(f"C:/erfunden/{name}.exe")
    dienst.Starter = partial(Starter, programm=programm, abo_da=lambda _: True,
                             vorbereiten=partial(zielapp.vorbereiten, liste=liste, starten=starten),
                             nachsehen=partial(zielapp.nachsehen, liste=liste))
    netz = threading.Timer(hoechstens_s, os._exit, [98])      # hart: Sein Programm endet mit dem Job
    netz.daemon = True
    netz.start()
    return dienst.main([])


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), *map(float, sys.argv[2:3])))
