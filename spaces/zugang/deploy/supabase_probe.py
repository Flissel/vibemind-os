"""Probe gegen die echte Supabase-Anmeldung: stimmen die Annahmen des Zugangsdienstes?

Legt ein Wegwerf-Konto an, meldet es an, prueft die Unterschrift, erneuert, meldet ab und loescht
das Konto wieder, auch wenn ein Schritt dazwischen scheitert. Ausgegeben wird nur das Ergebnis:
keine Adresse, kein Schluessel, kein Token, keine Mail-Adresse.

Aufruf (auf dem Rechner, der die Supabase erreicht; aendert die Datenbank der Anmeldung kurz):
    ZUGANG_SUPABASE_URL=<adresse> python -m spaces.zugang.deploy.supabase_probe <datei-mit-schluessel>
"""
from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

import httpx
import jwt

from spaces.zugang.anmeldung import AnmeldungUngueltig, Pruefer
from spaces.zugang.supabase_auth import SupabaseAuth


def probe(basis_url: str, dienst_schluessel: str, client: httpx.Client,
          domain: str = "example.invalid") -> dict:
    auth = SupabaseAuth(basis_url, dienst_schluessel, client)
    ergebnis: dict = {
        "konto_angelegt": False, "anmelden_ok": False, "alg": "", "claims": [], "aussteller_form": "",
        "unterschrift_ok": False, "erneuern_ok": False, "abmelden_ok": False, "konto_geloescht": False,
        "fehler": "",
    }
    mail = f"probe-{secrets.token_hex(6)}@{domain}"
    passwort = secrets.token_urlsafe(24)
    kennung: str | None = None
    try:
        kennung = auth.konto_anlegen(mail)
        ergebnis["konto_angelegt"] = True
        auth.passwort_setzen(kennung, passwort)
        sitzung = auth.anmelden(mail, passwort)
        ergebnis["anmelden_ok"] = True
        ergebnis["alg"] = str(jwt.get_unverified_header(sitzung.access_token).get("alg", ""))
        angaben = jwt.decode(sitzung.access_token, options={"verify_signature": False})
        ergebnis["claims"] = sorted(angaben)
        aussteller = str(angaben.get("iss", ""))
        ergebnis["aussteller_form"] = aussteller.split("://", 1)[0] if "://" in aussteller else ""
        zielgruppe = angaben.get("aud")
        zielgruppe = zielgruppe if isinstance(zielgruppe, str) else "authenticated"
        try:
            Pruefer(aussteller, zielgruppe, auth.schluessel_holen).pruefen(sitzung.access_token)
            ergebnis["unterschrift_ok"] = True
        except AnmeldungUngueltig:
            pass
        neu = auth.erneuern(sitzung.refresh_token)
        ergebnis["erneuern_ok"] = True
        auth.abmelden(neu.access_token)
        ergebnis["abmelden_ok"] = True
    except Exception as fehler:  # noqa: BLE001 - die Probe meldet nur die Art des Fehlers
        ergebnis["fehler"] = type(fehler).__name__
    finally:
        if kennung is not None:
            try:
                auth.konto_loeschen(kennung)
                ergebnis["konto_geloescht"] = True
            except Exception:  # noqa: BLE001
                ergebnis["konto_geloescht"] = False
        else:
            ergebnis["konto_geloescht"] = True  # es gab keins
    return ergebnis


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Aufruf: python -m spaces.zugang.deploy.supabase_probe <datei-mit-schluessel>", file=sys.stderr)
        return 2
    basis = os.environ.get("ZUGANG_SUPABASE_URL", "").strip()
    schluessel = Path(argv[1]).read_text(encoding="utf-8").strip()
    if not basis or not schluessel:
        print("ZUGANG_SUPABASE_URL oder Schluessel-Datei leer", file=sys.stderr)
        return 2
    domain = os.environ.get("ZUGANG_PROBE_DOMAIN", "example.invalid").strip()
    with httpx.Client() as client:
        ergebnis = probe(basis, schluessel, client, domain)
    print(json.dumps(ergebnis, ensure_ascii=False, indent=1))
    gut = all(ergebnis[k] for k in ("anmelden_ok", "unterschrift_ok", "erneuern_ok", "abmelden_ok", "konto_geloescht"))
    return 0 if gut and ergebnis["alg"] == "ES256" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
