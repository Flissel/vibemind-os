"""Rauchprobe des laufenden Zugangsdienstes. Liest nur, aendert nichts.

Aufruf (vom PC ueber das private Netz oder auf dem Mini-PC gegen 127.0.0.1):
    ZUGANG_ADRESSE=<adresse> python -m spaces.zugang.deploy.rauchprobe

Optional prueft sie die Auskunft mit einem echten Schluessel, ohne ihn je zu zeigen:
    ZUGANG_PROBE_SCHLUESSEL_DATEI=<datei> ZUGANG_PROBE_ORGANISATION=<kurzname>

Ausgabe je Pruefung nur `ok <name>` oder `FEHLER <name>`, nie Adresse, Schluessel oder Inhalte.
Exit 0, wenn alles ok ist, sonst 1; Exit 2, wenn eine Einstellung fehlt.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

_FALSCHER_SCHLUESSEL = "vmk_" + "A" * 43


def rauchprobe(client: httpx.Client, basis: str = "", schluessel: str | None = None,
               organisation: str | None = None) -> list[tuple[str, bool]]:
    ergebnis: list[tuple[str, bool]] = []

    def pruefen(name: str, tun) -> None:
        try:
            ergebnis.append((name, bool(tun())))
        except Exception:  # noqa: BLE001 - die Probe meldet nur ok oder FEHLER
            ergebnis.append((name, False))

    def hole(pfad: str, bearer: str | None = None, **params: str) -> httpx.Response:
        kopf = {"Authorization": "Bearer " + bearer} if bearer else {}
        return client.get(basis + pfad, headers=kopf, params=params or None)

    def gesund() -> bool:
        antwort = hole("/gesund")
        return antwort.status_code == 200 and antwort.json() == {"gesund": True}

    def seite(pfad: str) -> bool:
        antwort = hole(pfad)
        richtlinie = antwort.headers.get("content-security-policy", "")
        return (antwort.status_code == 200 and "default-src 'self'" in richtlinie and "unsafe" not in richtlinie
                and antwort.headers.get("cache-control") == "no-store")

    def auskunft() -> bool:
        antwort = hole("/v1/zugang", schluessel, organization=organisation or "")
        daten = antwort.json()
        return (antwort.status_code == 200 and daten["organization"]["slug"] == organisation
                and daten["subject"]["kind"] == "key" and isinstance(daten["access"]["spaces"], list))

    pruefen("dienst antwortet", gesund)
    pruefen("auskunft ohne anmeldung abgelehnt", lambda: hole("/v1/zugang", organization="probe").status_code == 401)
    pruefen("auskunft mit falschem schluessel abgelehnt",
            lambda: hole("/v1/zugang", _FALSCHER_SCHLUESSEL, organization="probe").status_code == 401)
    pruefen("verwaltung ohne anmeldung abgelehnt", lambda: hole("/v1/betrieb/organisationen").status_code == 401)
    pruefen("verwaltungsseite mit sicherheits-koepfen", lambda: seite("/verwaltung"))
    pruefen("einladungsseite mit sicherheits-koepfen", lambda: seite("/einladung"))
    pruefen("keine anderen dateien", lambda: hole("/web/dienst.py").status_code == 404)
    pruefen("keine selbstbeschreibung", lambda: hole("/openapi.json").status_code == 404)
    if schluessel is not None:
        pruefen("auskunft mit echtem schluessel", auskunft)
    return ergebnis


def main() -> int:
    adresse = os.environ.get("ZUGANG_ADRESSE", "").strip().rstrip("/")
    if not adresse:
        print("ZUGANG_ADRESSE fehlt", file=sys.stderr)
        return 2
    schluessel = organisation = None
    datei = os.environ.get("ZUGANG_PROBE_SCHLUESSEL_DATEI", "").strip()
    if datei:
        schluessel = Path(datei).read_text(encoding="utf-8").strip()
        organisation = os.environ.get("ZUGANG_PROBE_ORGANISATION", "").strip()
        if not schluessel or not organisation:
            print("Schluessel-Datei leer oder ZUGANG_PROBE_ORGANISATION fehlt", file=sys.stderr)
            return 2
    with httpx.Client(timeout=10) as client:
        ergebnis = rauchprobe(client, adresse, schluessel, organisation)
    for name, ok in ergebnis:
        print(("ok " if ok else "FEHLER ") + name)
    return 0 if all(ok for _, ok in ergebnis) else 1


if __name__ == "__main__":
    raise SystemExit(main())
