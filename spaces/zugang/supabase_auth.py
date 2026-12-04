"""Die Aufrufe an die Supabase-Anmeldung (GoTrue hinter dem Gateway der Supabase).

Der Zugangsdienst ist die einzige Stelle, die mit der Supabase-Anmeldung spricht. Passwoerter
werden durchgereicht und nie gespeichert; kein Wert daraus steht in einer Fehlermeldung.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass

import httpx

_ZEITGRENZE = 10.0
# Fehlercodes der Supabase, die bei 422 NICHT "Konto gibt es schon" bedeuten.
_ANDERE_422 = {"validation_failed", "weak_password", "email_address_invalid", "bad_json"}


class AnmeldungAbgelehnt(Exception):
    """Die Supabase hat die Eingabe abgelehnt (falsches Passwort, unbekanntes Konto, ...)."""


class KontoGibtEsSchon(Exception):
    """Zu dieser Mail-Adresse gibt es schon ein Konto."""


class SupabaseNichtErreichbar(Exception):
    """Netzfehler, Zeitueberschreitung, 5xx oder eine Antwort in unerwarteter Form."""


@dataclass(frozen=True)
class Sitzung:
    access_token: str
    refresh_token: str
    expires_at: int


class SupabaseAuth:
    def __init__(self, basis_url: str, dienst_schluessel: str, client: httpx.Client) -> None:
        self._basis = basis_url.rstrip("/")
        self._schluessel = dienst_schluessel
        self._client = client

    def _ruf(self, methode: str, pfad: str, *, bearer: str | None = None,
             json: dict | None = None, params: dict | None = None) -> httpx.Response:
        kopf = {"apikey": self._schluessel}
        if bearer is not None:
            kopf["Authorization"] = "Bearer " + bearer
        try:
            antwort = self._client.request(methode, self._basis + pfad, headers=kopf, json=json,
                                           params=params, timeout=_ZEITGRENZE)
        except httpx.HTTPError:
            raise SupabaseNichtErreichbar("Supabase-Anmeldung nicht erreichbar") from None
        if antwort.status_code >= 500:
            raise SupabaseNichtErreichbar(f"Supabase-Anmeldung antwortet mit {antwort.status_code}")
        return antwort

    @staticmethod
    def _json(antwort: httpx.Response) -> dict:
        try:
            daten = antwort.json()
        except ValueError:
            raise SupabaseNichtErreichbar("Antwort der Supabase-Anmeldung ist kein JSON") from None
        if not isinstance(daten, dict):
            raise SupabaseNichtErreichbar("Antwort der Supabase-Anmeldung hat eine unerwartete Form")
        return daten

    def _sitzung(self, antwort: httpx.Response) -> Sitzung:
        if antwort.status_code in (400, 401, 403, 422, 429):
            raise AnmeldungAbgelehnt("Anmeldung abgelehnt")
        if antwort.status_code != 200:
            raise SupabaseNichtErreichbar(f"Supabase-Anmeldung antwortet mit {antwort.status_code}")
        daten = self._json(antwort)
        zugang, erneuern = daten.get("access_token"), daten.get("refresh_token")
        ablauf = daten.get("expires_at")
        if not isinstance(ablauf, int) and isinstance(daten.get("expires_in"), int):
            ablauf = int(time.time()) + daten["expires_in"]
        if not isinstance(zugang, str) or not isinstance(erneuern, str) or not isinstance(ablauf, int):
            raise SupabaseNichtErreichbar("Antwort der Supabase-Anmeldung hat eine unerwartete Form")
        return Sitzung(zugang, erneuern, ablauf)

    def anmelden(self, mail: str, passwort: str) -> Sitzung:
        return self._sitzung(self._ruf("POST", "/auth/v1/token", params={"grant_type": "password"},
                                       json={"email": mail, "password": passwort}))

    def erneuern(self, refresh_token: str) -> Sitzung:
        return self._sitzung(self._ruf("POST", "/auth/v1/token", params={"grant_type": "refresh_token"},
                                       json={"refresh_token": refresh_token}))

    def abmelden(self, access_token: str) -> None:
        # Eine schon ungueltige Anmeldung ist abgemeldet: 401, 403 und 404 sind kein Fehler.
        self._ruf("POST", "/auth/v1/logout", bearer=access_token, params={"scope": "local"})

    def _verwaltung(self, methode: str, pfad: str, json: dict | None = None) -> httpx.Response:
        antwort = self._ruf(methode, pfad, bearer=self._schluessel, json=json)
        if antwort.status_code in (401, 403):
            raise SupabaseNichtErreichbar("Supabase lehnt den Verwaltungs-Aufruf ab")
        return antwort

    def konto_anlegen(self, mail: str) -> str:
        """Legt ein bestaetigtes Konto mit einem Zufallspasswort an und liefert seine Kennung."""
        antwort = self._verwaltung("POST", "/auth/v1/admin/users", {
            "email": mail, "password": secrets.token_urlsafe(32), "email_confirm": True,
        })
        if antwort.status_code in (409, 422):
            try:
                code = antwort.json().get("error_code")
            except (ValueError, AttributeError):
                code = None
            if code in _ANDERE_422:
                raise AnmeldungAbgelehnt("Mail-Adresse abgelehnt")
            raise KontoGibtEsSchon("Zu dieser Adresse gibt es schon ein Konto")
        if antwort.status_code not in (200, 201):
            raise AnmeldungAbgelehnt("Konto wurde nicht angelegt")
        kennung = self._json(antwort).get("id")
        if not isinstance(kennung, str) or not kennung:
            raise SupabaseNichtErreichbar("Antwort der Supabase-Anmeldung hat eine unerwartete Form")
        return kennung

    def passwort_setzen(self, kennung: str, passwort: str) -> None:
        antwort = self._verwaltung("PUT", "/auth/v1/admin/users/" + kennung, {"password": passwort})
        if antwort.status_code != 200:
            raise AnmeldungAbgelehnt("Passwort wurde nicht gesetzt")

    def konto_loeschen(self, kennung: str) -> None:
        antwort = self._verwaltung("DELETE", "/auth/v1/admin/users/" + kennung)
        if antwort.status_code not in (200, 204, 404):
            raise AnmeldungAbgelehnt("Konto wurde nicht geloescht")

    def schluessel_holen(self) -> dict:
        antwort = self._ruf("GET", "/auth/v1/.well-known/jwks.json")
        if antwort.status_code != 200:
            raise SupabaseNichtErreichbar(f"Supabase-Anmeldung antwortet mit {antwort.status_code}")
        return self._json(antwort)
