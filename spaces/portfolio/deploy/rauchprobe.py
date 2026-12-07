"""Rauchprobe des laufenden Portfolio-Dienstes. Liest nur, aendert nichts.

Muster: spaces/abrechnung/deploy/rauchprobe.py, ohne Dienst-Schluessel (das Portfolio hat keinen). Aufruf im
Container gegen 127.0.0.1 oder am PC ueber das private Netz:

    [PORTFOLIO_ADRESSE=<adresse>] python -m spaces.portfolio.deploy.rauchprobe [--mit-anmeldung]

Ohne Zusatz prueft sie, was ohne Anmeldung sichtbar ist: Der Dienst antwortet, ohne Anmeldung sind die
Schnittstelle und jede Seite zu (401 mit `WWW-Authenticate: Bearer`), es gibt keine Selbstbeschreibung. Die Seiten
verlangen im Betrieb eine Anmeldung; ihre Kopfzeilen sieht die Probe darum nur mit `--mit-anmeldung`. Dann liest
sie eine Zeile von stdin: den Wert einer eigenen Anmeldung beim Zugangsdienst (wie die App ihn als Bearer schickt),
nie ein Argument, nie eine Umgebungsvariable. Damit prueft sie dazu, dass die Anmeldung gilt, die Kopfzeilen jeder
Seite und des Chatfensters und dass keine anderen Dateien ausgeliefert werden.

Die Adresse: `PORTFOLIO_ADRESSE` (https, oder http nur zum eigenen Rechner); ohne sie
`http://127.0.0.1:<PORTFOLIO_PORT>`, so wie der Dienst im Container bindet.

Ausgabe je Pruefung nur `ok <name>` oder `FEHLER <name>`, nie Adresse, Anmeldung oder Inhalte. Exit 0, wenn alles
ok ist, sonst 1; Exit 2 bei falschem Aufruf oder wenn eine Einstellung fehlt.
"""
from __future__ import annotations

import os
import re
import sys
import urllib.parse
from collections.abc import Callable, Mapping
from typing import TextIO

import httpx

ZEITGRENZE_S = 10.0
EIGENER_RECHNER = frozenset({"127.0.0.1", "localhost", "::1"})
_SICHTBAR = re.compile(r"[\x21-\x7e]+")      # ein Bearer-Wert hat kein Leerzeichen

# Die Seiten des Dienstes (dienst.py) und das gemeinsame Chatfenster, je mit dem Namen ihrer Pruefung.
SEITEN = (("startseite", "/"), ("projekt", "/projekt"), ("eingang", "/eingang"), ("rangfolge", "/rangfolge"),
          ("hinweise", "/hinweise"), ("fragen", "/fragen"), ("verwaltung", "/verwaltung"))
CHATFENSTER = "/web/vm-chat.js"
PRUEFUNGEN_OHNE_ANMELDUNG = ("dienst antwortet", "ohne anmeldung abgelehnt", "seiten ohne anmeldung zu",
                             "keine selbstbeschreibung")
PRUEFUNGEN_MIT_ANMELDUNG = ("anmeldung gilt", *(f"{name} mit sicherheits-koepfen" for name, _ in SEITEN),
                            "chatfenster mit sicherheits-koepfen", "keine anderen dateien")
# Was jede Seite in ihrer Content-Security-Policy tragen muss (dienst._SEITEN_KOEPFE).
RICHTLINIE = ("default-src 'self'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'")


def rauchprobe(client: httpx.Client, basis: str = "", anmeldung: str | None = None) -> list[tuple[str, bool]]:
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

    def gilt() -> bool:
        antwort = hole("/v1/ich", anmeldung)
        return antwort.status_code == 200 and isinstance(antwort.json().get("eingeordnet"), bool)

    def koepfe(pfad: str, art: str) -> bool:
        antwort = hole(pfad, anmeldung)
        richtlinie = antwort.headers.get("content-security-policy", "")
        return (antwort.status_code == 200 and antwort.headers.get("content-type", "").startswith(art)
                and all(teil in richtlinie for teil in RICHTLINIE) and "unsafe" not in richtlinie
                and antwort.headers.get("x-content-type-options") == "nosniff"
                and antwort.headers.get("referrer-policy") == "no-referrer"
                and antwort.headers.get("cache-control") == "no-store")

    pruefen("dienst antwortet", gesund)
    pruefen("ohne anmeldung abgelehnt", lambda: zu("/v1/ich") and zu("/v1/abteilungen"))
    pruefen("seiten ohne anmeldung zu", lambda: all([zu(pfad) for _, pfad in SEITEN] + [zu(CHATFENSTER)]))
    pruefen("keine selbstbeschreibung", lambda: all(hole(p).status_code == 404
                                                    for p in ("/openapi.json", "/docs", "/redoc")))
    if anmeldung is not None:
        pruefen("anmeldung gilt", gilt)
        for name, pfad in SEITEN:
            pruefen(f"{name} mit sicherheits-koepfen", lambda pfad=pfad: koepfe(pfad, "text/html"))
        pruefen("chatfenster mit sicherheits-koepfen", lambda: koepfe(CHATFENSTER, "text/javascript"))
        pruefen("keine anderen dateien", lambda: hole("/web/dienst.py", anmeldung).status_code == 404
                and hole("/web/..%2Fdienst.py", anmeldung).status_code == 404)
    return ergebnis


def adresse_lesen(env: Mapping[str, str]) -> str:
    """Die Adresse des Dienstes ohne Schraegstrich am Ende: aus `PORTFOLIO_ADRESSE` (https, oder http nur zum eigenen
    Rechner), sonst `http://127.0.0.1:<PORTFOLIO_PORT>`. Sonst `ValueError`; die Meldung nennt nur Namen."""
    falsch = ValueError("PORTFOLIO_ADRESSE: nur https oder http zum eigenen Rechner (127.0.0.1, localhost, ::1), "
                        "ohne Benutzer, Abfrage oder Anker; ohne sie PORTFOLIO_PORT als Zahl von 1 bis 65535")
    roh = (env.get("PORTFOLIO_ADRESSE") or "").strip()
    if not roh:
        port = (env.get("PORTFOLIO_PORT") or "").strip()
        if not (port.isascii() and port.isdigit() and len(port) <= 5 and 1 <= int(port) <= 65535):
            raise falsch
        return f"http://127.0.0.1:{int(port)}"
    try:
        teile = urllib.parse.urlsplit(roh)
        host = teile.hostname or ""
        teile.port      # wirft bei einem Port, der keine Zahl ist
    except ValueError:
        raise falsch from None
    if (not host or teile.username is not None or teile.password is not None or teile.query or teile.fragment
            or "?" in roh or "#" in roh):
        raise falsch
    if teile.scheme != "https" and not (teile.scheme == "http" and host in EIGENER_RECHNER):
        raise falsch
    return urllib.parse.urlunsplit((teile.scheme, teile.netloc, teile.path.rstrip("/"), "", ""))


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, eingabe: TextIO | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    ein = sys.stdin if eingabe is None else eingabe
    if argv not in ([], ["--mit-anmeldung"]):
        print("Aufruf: python -m spaces.portfolio.deploy.rauchprobe [--mit-anmeldung]; "
              "die Anmeldung kommt von stdin", file=sys.stderr)
        return 2
    try:
        basis = adresse_lesen(env)
    except ValueError as fehler:     # nennt nur den Namen der Einstellung
        print(str(fehler), file=sys.stderr)
        return 2
    anmeldung = None
    if argv:
        anmeldung = ein.readline().strip()
        if not _SICHTBAR.fullmatch(anmeldung):
            print("Anmeldung von stdin fehlt oder ist kein Bearer-Wert", file=sys.stderr)
            return 2
    with httpx.Client(timeout=ZEITGRENZE_S, trust_env=False, follow_redirects=False) as client:
        ergebnis = rauchprobe(client, basis, anmeldung)
    for name, ok in ergebnis:
        print(("ok " if ok else "FEHLER ") + name)
    return 0 if ergebnis and all(ok for _, ok in ergebnis) else 1


if __name__ == "__main__":
    raise SystemExit(main())
