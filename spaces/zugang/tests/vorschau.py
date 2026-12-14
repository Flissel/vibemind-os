"""Der Zugangsdienst mit nachgestellten Daten: zum Ansehen und fuer den Beweis der App.

Kein Supabase, keine Datenbank. Konten, Organisationen und Regeln stehen im Gedaechtnis
(hilfen.py) und sind nach dem Ende weg. Bindet nur 127.0.0.1. Die Datei steht bei den Tests und
kommt damit nicht ins Abbild.

    python -m spaces.zugang.tests.vorschau --port 8179

Konten (Passwort: Welt.PASSWORT):
    ada@example.invalid   acme (Admin)            ideas, marketing, sales
    ben@example.invalid   acme                    ideas, marketing, sales
    cas@example.invalid   andere (Admin)          ideas
    dan@example.invalid   acme und andere         waehlt beim Anmelden die Organisation
    vorschau@example.invalid
                          plattform (uebergeordnet, Admin), vibemind (Marke, direkt Admin),
                          markeb (Marke, ueber plattform)

Organisationen: plattform (art 'ueber'; ideas, marketing, sales), die Marken vibemind (ideas,
marketing, sales) und markeb (ideas, sales) mit Mitarbeit der uebergeordneten, dazu acme und andere
ohne diese Mitarbeit (die alten Konten sehen dieselbe Welt wie bisher).

Befehle auf der Standardeingabe, je eine Zeile, Antwort je eine Zeile ("ok ..." oder "fehler ..."):
    bereiche <organisation> <mail> <bereich,bereich|->   "-" hebt die Einschraenkung der Person auf
    sperren <organisation> <mail> [meldung]
    entsperren <organisation> <mail>
    ende
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import replace

from spaces.zugang.regeln import bereich_gueltig
from spaces.zugang.tests.hilfen import Welt

HOST = "127.0.0.1"
PORT = 8179
DAN = "dan@example.invalid"
VORSCHAU = "vorschau@example.invalid"


def welt_bauen() -> Welt:
    """Die Welt der Tests, dazu ein Konto in zwei Organisationen und die uebergeordnete mit zwei Marken."""
    welt = Welt()
    s = welt.speicher
    dan = welt.auth.konto(DAN, Welt.PASSWORT)
    s.mitglied_anlegen(welt.acme.id, dan, DAN, False, True)
    s.mitglied_anlegen(welt.andere.id, dan, DAN, False, True)
    # acme und andere bleiben fuer sich: Der Admin der uebergeordneten sieht nur die beiden Marken.
    for alt in (welt.acme, welt.andere):
        s.ueber_mitarbeit_setzen(alt.id, False)
    plattform = s.organisation_anlegen("plattform", "Plattform", "ueber")
    s.regel_setzen(plattform.id, "organization", plattform.id, None, ["ideas", "marketing", "sales"], "")
    vibemind = s.organisation_anlegen("vibemind", "VibeMind")
    s.regel_setzen(vibemind.id, "organization", vibemind.id, None, ["ideas", "marketing", "sales"], "")
    markeb = s.organisation_anlegen("markeb", "Marke B")
    s.regel_setzen(markeb.id, "organization", markeb.id, None, ["ideas", "sales"], "")
    konto = welt.auth.konto(VORSCHAU, Welt.PASSWORT)
    s.mitglied_anlegen(plattform.id, konto, VORSCHAU, True, True)
    s.mitglied_anlegen(vibemind.id, konto, VORSCHAU, True, True)
    return welt


def _mitglied(welt: Welt, kurzname: str, mail: str):
    org = welt.speicher.organisation(kurzname)
    konto = welt.auth.konten.get(mail)
    if org is None or konto is None or welt.speicher.mitglied(org.id, konto) is None:
        return None, None
    return org, konto


def befehl(welt: Welt, zeile: str) -> str:
    """Fuehrt eine Befehlszeile aus. Antwort: "ok ...", "fehler ..." oder "ende"."""
    teile = zeile.split()
    if not teile:
        return ""
    if teile[0] == "ende":
        return "ende"
    if teile[0] not in ("bereiche", "sperren", "entsperren") or len(teile) < 3:
        return "fehler unbekannter Befehl"
    org, konto = _mitglied(welt, teile[1], teile[2])
    if org is None:
        return "fehler kein Mitglied dieser Organisation"
    alt = welt.speicher.regel(org.id, "member", konto)
    if teile[0] == "bereiche":
        if len(teile) != 4:
            return "fehler bereiche <organisation> <mail> <bereich,bereich|->"
        bereiche = None if teile[3] == "-" else [b for b in teile[3].split(",") if b]
        if bereiche is not None and not all(bereich_gueltig(b) for b in bereiche):
            return "fehler ungueltiger Bereich"
        welt.speicher.regel_setzen(org.id, "member", konto, alt.gesperrt, bereiche, alt.meldung)
        return "ok bereiche " + (",".join(sorted(bereiche)) if bereiche is not None else "-")
    if teile[0] == "sperren":
        welt.speicher.regel_setzen(org.id, "member", konto, True, alt.bereiche, " ".join(teile[3:]))
        return "ok gesperrt"
    welt.speicher.regel_setzen(org.id, "member", konto, None, alt.bereiche, "")
    return "ok entsperrt"


def parser_bauen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Zugangsdienst mit nachgestellten Daten, nur auf 127.0.0.1")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--ende-bei-eof", action="store_true",
                        help="beendet den Dienst, sobald die Standardeingabe schliesst")
    return parser


def server_bauen(welt: Welt, port: int):
    import uvicorn

    from spaces.zugang.dienst import app_bauen

    einstellungen = replace(welt.einstellungen, host=HOST, port=port, oeffentliche_adresse=f"http://{HOST}:{port}")
    app = app_bauen(welt.speicher, welt.pruefer, welt.auth, einstellungen, uhr=time.time)
    return uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, access_log=False, log_level="warning"))


def _eingabe(welt: Welt, server, ende_bei_eof: bool) -> None:
    for zeile in sys.stdin:
        antwort = befehl(welt, zeile)
        if antwort == "ende":
            server.should_exit = True
            return
        if antwort:
            print(antwort, flush=True)
    if ende_bei_eof:
        server.should_exit = True


def main(argv: list[str] | None = None) -> None:
    wahl = parser_bauen().parse_args(argv)
    welt = welt_bauen()
    server = server_bauen(welt, wahl.port)
    threading.Thread(target=_eingabe, args=(welt, server, wahl.ende_bei_eof), daemon=True).start()
    print(f"vorschau http://{HOST}:{wahl.port}", flush=True)
    server.run()


if __name__ == "__main__":
    main()
