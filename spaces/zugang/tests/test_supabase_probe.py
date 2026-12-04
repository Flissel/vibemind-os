"""Tests fuer deploy/supabase_probe.py mit einer nachgestellten Supabase-Anmeldung."""
from __future__ import annotations

import json

import httpx

from spaces.zugang.deploy.supabase_probe import probe
from spaces.zugang.tests.hilfen import Schluesselpaar

BASIS = "http://supabase.example.invalid:8000"
SCHLUESSEL = "dienst-schluessel-nur-im-test"
KENNUNG = "44444444-4444-4444-8444-444444444444"


class FalscheSupabase:
    def __init__(self, scheitert_bei: str | None = None) -> None:
        self.paar = Schluesselpaar()
        self.scheitert_bei = scheitert_bei
        self.rufe: list[str] = []
        self.mail = ""
        self.token = ""

    def __call__(self, anfrage: httpx.Request) -> httpx.Response:
        pfad = anfrage.url.path
        art = anfrage.url.params.get("grant_type", "")
        name = f"{anfrage.method} {pfad}" + (f"?grant_type={art}" if art else "")
        self.rufe.append(name)
        if self.scheitert_bei and self.scheitert_bei in name:
            return httpx.Response(500)
        if name == "POST /auth/v1/admin/users":
            self.mail = json.loads(anfrage.content)["email"]
            return httpx.Response(200, json={"id": KENNUNG})
        if anfrage.method == "PUT":
            return httpx.Response(200, json={"id": KENNUNG})
        if pfad == "/auth/v1/token":
            self.token = self.paar.token(KENNUNG)
            return httpx.Response(200, json={"access_token": self.token, "refresh_token": "erneuern-x",
                                             "expires_in": 3600})
        if pfad.endswith("jwks.json"):
            return httpx.Response(200, json=self.paar.jwks)
        if pfad == "/auth/v1/logout":
            return httpx.Response(204)
        if anfrage.method == "DELETE":
            return httpx.Response(200, json={})
        return httpx.Response(404)


def lauf(supabase: FalscheSupabase) -> dict:
    return probe(BASIS, SCHLUESSEL, httpx.Client(transport=httpx.MockTransport(supabase)))


def test_probe_reihenfolge_und_ergebnis():
    supabase = FalscheSupabase()
    ergebnis = lauf(supabase)
    assert supabase.rufe == [
        "POST /auth/v1/admin/users",
        f"PUT /auth/v1/admin/users/{KENNUNG}",
        "POST /auth/v1/token?grant_type=password",
        "GET /auth/v1/.well-known/jwks.json",
        "POST /auth/v1/token?grant_type=refresh_token",
        "POST /auth/v1/logout",
        f"DELETE /auth/v1/admin/users/{KENNUNG}",
    ]
    assert ergebnis["alg"] == "ES256"
    assert {"sub", "iss", "aud", "exp"} <= set(ergebnis["claims"])
    assert ergebnis["aussteller_form"] == "https"
    for feld in ("konto_angelegt", "anmelden_ok", "unterschrift_ok", "erneuern_ok", "abmelden_ok", "konto_geloescht"):
        assert ergebnis[feld] is True
    assert ergebnis["fehler"] == ""


def test_probe_gibt_nichts_geheimes_zurueck():
    supabase = FalscheSupabase()
    text = json.dumps(lauf(supabase))
    for geheim in (SCHLUESSEL, supabase.token, supabase.mail, "erneuern-x", "example.invalid", KENNUNG):
        assert geheim and geheim not in text


def test_probe_loescht_das_konto_auch_nach_einem_fehler():
    for stelle in ("grant_type=password", "jwks.json", "grant_type=refresh_token", "logout"):
        supabase = FalscheSupabase(scheitert_bei=stelle)
        ergebnis = lauf(supabase)
        assert supabase.rufe[-1] == f"DELETE /auth/v1/admin/users/{KENNUNG}", stelle
        assert ergebnis["konto_geloescht"] is True


def test_probe_ohne_konto_loescht_nichts():
    supabase = FalscheSupabase(scheitert_bei="POST /auth/v1/admin/users")
    ergebnis = lauf(supabase)
    assert supabase.rufe == ["POST /auth/v1/admin/users"]
    assert ergebnis["konto_angelegt"] is False and ergebnis["fehler"] == "SupabaseNichtErreichbar"
