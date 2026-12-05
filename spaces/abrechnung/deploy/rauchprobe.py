"""Rauchprobe der laufenden Abrechnung. Liest nur, aendert nichts.

Aufruf (im Container gegen 127.0.0.1 oder am PC ueber das private Netz):
    ABRECHNUNG_ADRESSE=<adresse> python -m spaces.abrechnung.deploy.rauchprobe [--mit-schluessel]

Ohne Zusatz prueft sie, was ohne Anmeldung sichtbar ist: der Dienst antwortet, ohne Anmeldung ist
alles zu (401), es gibt keine Selbstbeschreibung. Mit `--mit-schluessel` liest sie den
Dienst-Schluessel aus ABRECHNUNG_SCHLUESSEL_FILE und prueft dazu, dass er als Betreiber oeffnet,
die Kopfzeilen der Seiten und dass keine anderen Dateien ausgeliefert werden. Das geht nur auf den
Stufen `aus` und `melden`; auf `scharf` oeffnet der Schluessel nicht mehr. Die Adresse prueft
`einspielen.adresse_lesen` (https, oder http nur zum eigenen Rechner), Vorgabe http://127.0.0.1:8176.

Ausgabe je Pruefung nur `ok <name>` oder `FEHLER <name>`, nie Adresse, Schluessel oder Inhalte.
Exit 0, wenn alles ok ist, sonst 1; Exit 2, wenn eine Einstellung fehlt.
"""
from __future__ import annotations

import os
import sys
from typing import Callable, Mapping

import httpx

from spaces.abrechnung.deploy.einspielen import ZEITGRENZE_S, adresse_lesen, schluessel_lesen


def rauchprobe(client: httpx.Client, basis: str = "", schluessel: str | None = None) -> list[tuple[str, bool]]:
    ergebnis: list[tuple[str, bool]] = []

    def pruefen(name: str, tun: Callable[[], bool]) -> None:
        try:
            ergebnis.append((name, bool(tun())))
        except Exception:  # noqa: BLE001 - die Probe meldet nur ok oder FEHLER
            ergebnis.append((name, False))

    def hole(pfad: str, bearer: str | None = None) -> httpx.Response:
        kopf = {"Authorization": "Bearer " + bearer} if bearer else {}
        return client.get(basis + pfad, headers=kopf)

    def gesund() -> bool:
        antwort = hole("/gesund")
        return antwort.status_code == 200 and antwort.json() == {"gesund": True}

    def zu(pfad: str) -> bool:
        antwort = hole(pfad)
        return antwort.status_code == 401 and antwort.headers.get("www-authenticate", "").startswith("Bearer")

    def betreiber() -> bool:
        antwort = hole("/v1/ich", schluessel)
        daten = antwort.json()
        return antwort.status_code == 200 and daten["name"] == "Betreiber" and daten["art"] == "mensch"

    def seite(pfad: str) -> bool:
        antwort = hole(pfad, schluessel)
        richtlinie = antwort.headers.get("content-security-policy", "")
        return (antwort.status_code == 200 and antwort.headers.get("content-type", "").startswith("text/html")
                and "default-src 'none'" in richtlinie and "frame-ancestors 'none'" in richtlinie
                and "unsafe" not in richtlinie and antwort.headers.get("x-content-type-options") == "nosniff")

    pruefen("dienst antwortet", gesund)
    pruefen("ohne anmeldung abgelehnt", lambda: zu("/v1/ich"))
    pruefen("seiten ohne anmeldung zu", lambda: zu("/") and zu("/angebot") and zu("/pflege"))
    pruefen("keine selbstbeschreibung", lambda: hole("/openapi.json").status_code == 404
            and hole("/docs").status_code == 404)
    if schluessel is not None:
        pruefen("schluessel oeffnet als betreiber", betreiber)
        pruefen("startseite mit sicherheits-koepfen", lambda: seite("/"))
        pruefen("angebotsseite mit sicherheits-koepfen", lambda: seite("/angebot"))
        pruefen("pflegeseite mit sicherheits-koepfen", lambda: seite("/pflege"))
        pruefen("keine anderen dateien", lambda: hole("/web/dienst.py", schluessel).status_code == 404)
    return ergebnis


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    if argv not in ([], ["--mit-schluessel"]):
        print("Aufruf: python -m spaces.abrechnung.deploy.rauchprobe [--mit-schluessel]", file=sys.stderr)
        return 2
    try:
        basis = adresse_lesen(env)
        schluessel = schluessel_lesen(env) if argv else None
    except ValueError as fehler:     # nennt nur den Namen der Einstellung
        print(str(fehler), file=sys.stderr)
        return 2
    with httpx.Client(timeout=ZEITGRENZE_S, trust_env=False, follow_redirects=False) as client:
        ergebnis = rauchprobe(client, basis, schluessel)
    for name, ok in ergebnis:
        print(("ok " if ok else "FEHLER ") + name)
    return 0 if ergebnis and all(ok for _, ok in ergebnis) else 1


if __name__ == "__main__":
    raise SystemExit(main())
