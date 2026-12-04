"""Tests fuer supabase_auth.py mit httpx.MockTransport (kein Netz)."""
from __future__ import annotations

import json

import httpx
import pytest

from spaces.zugang.supabase_auth import (AnmeldungAbgelehnt, KontoGibtEsSchon, Sitzung,
                                         SupabaseAuth, SupabaseNichtErreichbar)

BASIS = "http://supabase.example.invalid:8000"
SCHLUESSEL = "dienst-schluessel-nur-im-test"
SITZUNG = {"access_token": "zugang-abc", "refresh_token": "erneuern-abc", "expires_at": 1_900_003_600}


def auth_mit(antworten) -> tuple[SupabaseAuth, list[httpx.Request]]:
    """`antworten`: Funktion Request -> Response oder eine feste Response."""
    gesehen: list[httpx.Request] = []

    def handler(anfrage: httpx.Request) -> httpx.Response:
        gesehen.append(anfrage)
        return antworten(anfrage) if callable(antworten) else antworten

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return SupabaseAuth(BASIS + "/", SCHLUESSEL, client), gesehen


def test_anmelden():
    auth, gesehen = auth_mit(httpx.Response(200, json=SITZUNG))
    assert auth.anmelden("a@example.invalid", "passwort-123456") == Sitzung("zugang-abc", "erneuern-abc", 1_900_003_600)
    a = gesehen[0]
    assert a.method == "POST"
    assert a.url.path == "/auth/v1/token" and a.url.params["grant_type"] == "password"
    assert a.headers["apikey"] == SCHLUESSEL
    assert "authorization" not in a.headers
    assert json.loads(a.content) == {"email": "a@example.invalid", "password": "passwort-123456"}


def test_anmelden_rechnet_ablauf_aus_expires_in():
    auth, _ = auth_mit(httpx.Response(200, json={"access_token": "z", "refresh_token": "e", "expires_in": 3600}))
    assert auth.anmelden("a@example.invalid", "p" * 12).expires_at > 1_700_000_000


def test_erneuern():
    auth, gesehen = auth_mit(httpx.Response(200, json=SITZUNG))
    assert auth.erneuern("erneuern-alt").access_token == "zugang-abc"
    a = gesehen[0]
    assert a.url.params["grant_type"] == "refresh_token"
    assert json.loads(a.content) == {"refresh_token": "erneuern-alt"}


@pytest.mark.parametrize("status", [400, 401, 403, 422, 429])
def test_anmelden_abgelehnt(status):
    auth, _ = auth_mit(httpx.Response(status, json={"msg": "Invalid login credentials"}))
    with pytest.raises(AnmeldungAbgelehnt):
        auth.anmelden("a@example.invalid", "falsch-falsch")


def test_abmelden():
    auth, gesehen = auth_mit(httpx.Response(204))
    auth.abmelden("zugang-abc")
    a = gesehen[0]
    assert a.method == "POST" and a.url.path == "/auth/v1/logout" and a.url.params["scope"] == "local"
    assert a.headers["authorization"] == "Bearer zugang-abc"
    assert a.headers["apikey"] == SCHLUESSEL


def test_abmelden_mit_schon_ungueltiger_anmeldung_wirft_nicht():
    auth, _ = auth_mit(httpx.Response(401, json={"msg": "invalid JWT"}))
    auth.abmelden("alt")


def test_konto_anlegen():
    auth, gesehen = auth_mit(httpx.Response(200, json={"id": "33333333-3333-4333-8333-333333333333"}))
    assert auth.konto_anlegen("neu@example.invalid") == "33333333-3333-4333-8333-333333333333"
    a = gesehen[0]
    assert a.method == "POST" and a.url.path == "/auth/v1/admin/users"
    assert a.headers["authorization"] == "Bearer " + SCHLUESSEL
    koerper = json.loads(a.content)
    assert koerper["email"] == "neu@example.invalid" and koerper["email_confirm"] is True
    assert len(koerper["password"]) >= 40


@pytest.mark.parametrize("antwort", [
    httpx.Response(422, json={"code": 422, "error_code": "email_exists", "msg": "already registered"}),
    httpx.Response(422, json={"msg": "A user with this email address has already been registered"}),
    httpx.Response(409, json={}),
    httpx.Response(422, text="kein json"),
])
def test_konto_gibt_es_schon(antwort):
    auth, _ = auth_mit(antwort)
    with pytest.raises(KontoGibtEsSchon):
        auth.konto_anlegen("da@example.invalid")


def test_konto_anlegen_ungueltige_adresse_ist_kein_vorhandenes_konto():
    auth, _ = auth_mit(httpx.Response(422, json={"error_code": "validation_failed"}))
    with pytest.raises(AnmeldungAbgelehnt):
        auth.konto_anlegen("kaputt")


def test_passwort_setzen_und_loeschen():
    auth, gesehen = auth_mit(httpx.Response(200, json={"id": "x"}))
    auth.passwort_setzen("33333333-3333-4333-8333-333333333333", "neues-passwort-1")
    auth.konto_loeschen("33333333-3333-4333-8333-333333333333")
    assert gesehen[0].method == "PUT"
    assert gesehen[0].url.path == "/auth/v1/admin/users/33333333-3333-4333-8333-333333333333"
    assert json.loads(gesehen[0].content) == {"password": "neues-passwort-1"}
    assert gesehen[1].method == "DELETE"
    assert all(a.headers["authorization"] == "Bearer " + SCHLUESSEL for a in gesehen)


def test_schluessel_holen():
    auth, gesehen = auth_mit(httpx.Response(200, json={"keys": []}))
    assert auth.schluessel_holen() == {"keys": []}
    assert gesehen[0].url.path == "/auth/v1/.well-known/jwks.json"
    assert gesehen[0].headers["apikey"] == SCHLUESSEL


RUFE = [
    lambda a: a.anmelden("a@example.invalid", "geheimes-passwort"),
    lambda a: a.erneuern("erneuern-geheim"),
    lambda a: a.abmelden("zugang-geheim"),
    lambda a: a.konto_anlegen("a@example.invalid"),
    lambda a: a.passwort_setzen("33333333-3333-4333-8333-333333333333", "geheimes-passwort"),
    lambda a: a.konto_loeschen("33333333-3333-4333-8333-333333333333"),
    lambda a: a.schluessel_holen(),
]
GEHEIM = ("geheimes-passwort", "erneuern-geheim", "zugang-geheim", SCHLUESSEL, "supabase.example.invalid")


@pytest.mark.parametrize("ruf", RUFE)
def test_5xx_und_netzfehler_heissen_nicht_erreichbar(ruf):
    def netz_weg(anfrage: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("verbindung zu supabase.example.invalid abgelehnt", request=anfrage)

    for antworten in (httpx.Response(502, text="bad gateway"), netz_weg):
        auth, _ = auth_mit(antworten)
        with pytest.raises(SupabaseNichtErreichbar) as info:
            ruf(auth)
        assert not any(g in str(info.value) for g in GEHEIM)


@pytest.mark.parametrize("ruf", RUFE[3:6])
def test_verwaltung_mit_falschem_schluessel(ruf):
    auth, _ = auth_mit(httpx.Response(401, json={"msg": "invalid api key"}))
    with pytest.raises(SupabaseNichtErreichbar):
        ruf(auth)


def test_antwort_in_falscher_form():
    for antwort in (httpx.Response(200, text="<html>"), httpx.Response(200, json=[1]),
                    httpx.Response(200, json={"access_token": 5})):
        auth, _ = auth_mit(antwort)
        with pytest.raises(SupabaseNichtErreichbar):
            auth.anmelden("a@example.invalid", "p" * 12)
