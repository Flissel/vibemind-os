"""Unechtes Lade-Programm fuer die Tests des Holers: verhaelt sich nach aussen wie das echte, laedt aber nichts.

Aufruf wie das echte Programm, nur mit dem Pfad eines Plans davor: ``python unechtes_ladeprogramm.py <plan.json>
<argumente des holers>``. Der Plan sagt, was es tun soll:

- ``protokoll``: Datei, an die je Aufruf eine Zeile JSON mit der Argumentliste und dem Arbeitsordner angehaengt wird;
- ``angaben``: Objekt, das bei ``--dump-json`` als eine Zeile JSON ausgegeben wird (``angaben_roh`` statt dessen:
  genau dieser Text), ``angaben_ende`` und ``angaben_fehler`` fuer Ende und Fehlerausgabe,
  ``angaben_schlafen`` (Sekunden vor der Ausgabe);
- ``laden``: ``dateien`` (Name -> Groesse in Bytes, angelegt im Arbeitsordner), ``ende``, ``fehler``, ``ausgabe``
  und ``schlafen`` (Sekunden vor dem Ende); ``kind``: Datei, in die ein gestartetes Kind (schlaeft 30 s, schreibt
  danach ``spaet.mp4`` in den Arbeitsordner) seine Prozessnummer schreibt.

Es oeffnet keine Verbindung und liest nichts ausser dem Plan.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main(argv: list[str]) -> int:
    plan = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    argumente = argv[1:]
    protokoll = plan.get("protokoll")
    if protokoll:
        with open(protokoll, "a", encoding="utf-8") as strom:
            strom.write(json.dumps({"argv": argumente, "cwd": os.getcwd(),
                                    "umgebung": sorted(os.environ)}) + "\n")
    if "--dump-json" in argumente:
        time.sleep(float(plan.get("angaben_schlafen", 0)))
        if "angaben_roh" in plan:
            sys.stdout.write(plan["angaben_roh"])
        elif "angaben" in plan:
            sys.stdout.write(json.dumps(plan["angaben"]) + "\n")
        sys.stderr.write(plan.get("angaben_fehler", ""))
        return int(plan.get("angaben_ende", 0))
    laden = plan.get("laden", {})
    if laden.get("kind"):
        import subprocess
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30); open('spaet.mp4', 'wb')"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Path(laden["kind"]).write_text(str(kind.pid), encoding="utf-8")
    time.sleep(float(laden.get("schlafen", 0)))
    for name, groesse in laden.get("dateien", {}).items():
        with open(name, "wb") as strom:
            strom.truncate(int(groesse))
    sys.stdout.write(laden.get("ausgabe", ""))
    sys.stderr.write(laden.get("fehler", ""))
    return int(laden.get("ende", 0))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
