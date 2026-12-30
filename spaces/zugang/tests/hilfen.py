"""Gemeinsame Hilfen der Tests: Test-Schluesselpaar, Token bauen, Speicher im Gedaechtnis."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

AUSSTELLER = "https://anmeldung.example.invalid/auth/v1"
ZIELGRUPPE = "authenticated"
KID = "test-kid-1"


class Schluesselpaar:
    """Ein P-256-Paar samt JWKS, wie es die Supabase veroeffentlicht."""

    def __init__(self, kid: str = KID) -> None:
        self.kid = kid
        self.privat = ec.generate_private_key(ec.SECP256R1())
        jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(self.privat.public_key()))
        jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
        self.jwks = {"keys": [jwk]}
        self.oeffentlich_pem = self.privat.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def token(self, sub: str = "11111111-1111-4111-8111-111111111111", *, ablauf_in: float = 3600,
              jetzt: float | None = None, kid: str | None = None, weglassen: tuple[str, ...] = (),
              **angaben: object) -> str:
        jetzt = time.time() if jetzt is None else jetzt
        inhalt: dict = {"sub": sub, "iss": AUSSTELLER, "aud": ZIELGRUPPE, "exp": int(jetzt + ablauf_in),
                        "email": "person@example.invalid", "role": "authenticated"}
        inhalt.update(angaben)
        for name in weglassen:
            inhalt.pop(name, None)
        return jwt.encode(inhalt, self.privat, algorithm="ES256", headers={"kid": kid or self.kid})


def _b64(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode("ascii")


def roh_token(kopf: dict, inhalt: dict, geheimnis: bytes | None) -> str:
    """Baut ein Token von Hand: mit HMAC-SHA256 ueber `geheimnis` oder ohne Unterschrift."""
    teil = _b64(json.dumps(kopf).encode()) + "." + _b64(json.dumps(inhalt).encode())
    if geheimnis is None:
        return teil + "."
    return teil + "." + _b64(hmac.new(geheimnis, teil.encode("ascii"), hashlib.sha256).digest())


def gueltiger_inhalt(sub: str = "11111111-1111-4111-8111-111111111111") -> dict:
    return {"sub": sub, "iss": AUSSTELLER, "aud": ZIELGRUPPE, "exp": int(time.time()) + 3600}


# --- Speicher im Gedaechtnis ---------------------------------------------------------------------

import uuid  # noqa: E402
from dataclasses import replace  # noqa: E402

from spaces.zugang.regeln import Regel  # noqa: E402
from spaces.zugang.speicher import (Einladung, Firmendaten, GibtEsSchon, Kanal, KanalCode,  # noqa: E402
                                    KontoIstAdmin, Mitglied, Org, Schluessel, Team, art_pruefen, kanal_pruefen,
                                    kurzname_pruefen, team_kurzname_pruefen)
from spaces.zugang.supabase_auth import (AnmeldungAbgelehnt, KontoGibtEsSchon, Sitzung,  # noqa: E402
                                         SupabaseNichtErreichbar)


class SpeicherImGedaechtnis:
    """Dieselben Methoden und dasselbe Verhalten wie PgSpeicher, ohne Datenbank."""

    def __init__(self) -> None:
        self.orgs: dict[str, Org] = {}
        self._mitglieder: dict[tuple[str, str], Mitglied] = {}
        self._schluessel: dict[str, tuple[Schluessel, str, bool]] = {}      # id -> (Zeile, Hash, widerrufen)
        self._regeln: dict[tuple[str, str, str], Regel] = {}
        self._einladungen: dict[str, tuple[Einladung, str]] = {}           # id -> (Zeile, Hash)
        self._teams: dict[tuple[str, str], Team] = {}                      # (org, kurzname) -> Team
        self._team_mitglieder: set[tuple[str, str, str]] = set()           # (org, team, konto)
        self._kanaele: dict[tuple[str, str, str], Kanal] = {}              # (org, konto, kanal) -> Kanal
        self._kanal_codes: dict[str, tuple[KanalCode, str]] = {}           # id -> (Zeile, Hash)
        self._firmendaten: dict[str, Firmendaten] = {}                     # org -> Zeile

    def organisation(self, kurzname):
        return next((o for o in self.orgs.values() if o.kurzname == kurzname), None)

    def organisationen(self):
        return sorted(self.orgs.values(), key=lambda o: o.kurzname)

    def organisationen_von(self, konto_kennung):
        return sorted(((self.orgs[m.org_id], m.admin) for m in self._mitglieder.values()
                       if m.konto_kennung == konto_kennung), key=lambda p: p[0].kurzname)

    def organisation_anlegen(self, kurzname, name, art="marke"):
        art_pruefen(art)
        # Wie in der Datenbank: Kurzname passend zur Art (Pruefungen in db/001 und db/002) und
        # eindeutig, und hoechstens eine 'ueber' (Teilindex).
        kurzname_pruefen(kurzname, art)
        if self.organisation(kurzname) is not None or (art == "ueber" and self.ueber_organisation() is not None):
            raise GibtEsSchon()
        org = Org(str(uuid.uuid4()), kurzname, name, art)
        self.orgs[org.id] = org
        return org

    def organisation_loeschen(self, org_id):
        self.orgs.pop(org_id, None)
        for sammlung in (self._mitglieder, self._regeln):
            for schluessel in [k for k in sammlung if k[0] == org_id]:
                del sammlung[schluessel]
        self._schluessel = {k: v for k, v in self._schluessel.items() if v[0].org_id != org_id}
        self._einladungen = {k: v for k, v in self._einladungen.items() if v[0].org_id != org_id}
        # Wie die Kaskaden in db/003: Teams, Zuordnungen, Kanaele und Codes fallen mit der Organisation.
        self._teams = {k: v for k, v in self._teams.items() if k[0] != org_id}
        self._team_mitglieder = {z for z in self._team_mitglieder if z[0] != org_id}
        self._kanaele = {k: v for k, v in self._kanaele.items() if k[0] != org_id}
        self._kanal_codes = {k: v for k, v in self._kanal_codes.items() if v[0].org_id != org_id}
        self._firmendaten.pop(org_id, None)         # wie die Kaskade in db/004

    def ueber_organisation(self):
        return next((o for o in self.orgs.values() if o.art == "ueber"), None)

    def ueber_mitarbeit_setzen(self, org_id, an):
        alt = self.orgs.get(org_id)
        if alt is not None:
            self.orgs[org_id] = replace(alt, ueber_mitarbeit=an)

    def mitglied(self, org_id, konto_kennung):
        return self._mitglieder.get((org_id, konto_kennung))

    def mitglieder(self, org_id):
        return sorted((m for m in self._mitglieder.values() if m.org_id == org_id), key=lambda m: m.mail)

    def mitglied_anlegen(self, org_id, konto_kennung, mail, admin, aktiviert):
        if (org_id, konto_kennung) in self._mitglieder:
            raise GibtEsSchon()
        self._mitglieder[(org_id, konto_kennung)] = Mitglied(org_id, konto_kennung, mail, admin, aktiviert)
        if admin:
            self._einladungen_entwerten(konto_kennung)
        return self._mitglieder[(org_id, konto_kennung)]

    def _einladungen_entwerten(self, konto_kennung):
        """Wie PgSpeicher: Wird ein Konto Admin, verfaellt jede offene Einladung des Kontos (jede Organisation)."""
        for eid, (zeile, h) in list(self._einladungen.items()):
            if zeile.konto_kennung == konto_kennung and not zeile.verbraucht:
                self._einladungen[eid] = (replace(zeile, verbraucht=True), h)

    def mitglied_aktivieren(self, konto_kennung):
        for ort, alt in list(self._mitglieder.items()):
            if alt.konto_kennung == konto_kennung:
                self._mitglieder[ort] = replace(alt, aktiviert=True)

    def mitglied_admin_setzen(self, org_id, konto_kennung, admin):
        alt = self._mitglieder.get((org_id, konto_kennung))
        if alt is not None and alt.admin != admin:
            self._mitglieder[(org_id, konto_kennung)] = replace(alt, admin=admin)
            if admin:
                self._einladungen_entwerten(konto_kennung)

    def mitglied_loeschen(self, org_id, konto_kennung):
        for sid, (zeile, _, _) in list(self._schluessel.items()):
            if zeile.org_id == org_id and zeile.konto_kennung == konto_kennung:
                self._regeln.pop((org_id, "key", sid), None)
                del self._schluessel[sid]
        self._regeln.pop((org_id, "member", konto_kennung), None)
        self._einladungen = {k: v for k, v in self._einladungen.items()
                             if not (v[0].org_id == org_id and v[0].konto_kennung == konto_kennung)}
        # Wie die Fremdschluessel in db/003: Team-Zuordnungen, Kanaele und Codes des Mitglieds fallen mit.
        self._team_mitglieder = {z for z in self._team_mitglieder if not (z[0] == org_id and z[2] == konto_kennung)}
        self._kanaele = {k: v for k, v in self._kanaele.items() if not (k[0] == org_id and k[1] == konto_kennung)}
        self._kanal_codes = {k: v for k, v in self._kanal_codes.items()
                             if not (v[0].org_id == org_id and v[0].konto_kennung == konto_kennung)}
        self._mitglieder.pop((org_id, konto_kennung), None)

    def schluessel_nach_hash(self, sha256):
        return next((z for z, h, weg in self._schluessel.values() if h == sha256 and not weg), None)

    def schluessel_nach_id(self, org_id, schluessel_id):
        eintrag = self._schluessel.get(schluessel_id)
        return eintrag[0] if eintrag and eintrag[0].org_id == org_id and not eintrag[2] else None

    def schluessel_liste(self, org_id):
        return [z for z, _, weg in self._schluessel.values() if z.org_id == org_id and not weg]

    def schluessel_anlegen(self, org_id, name, sha256, konto_kennung, team_auskunft=None):
        if any(h == sha256 for _, h, _ in self._schluessel.values()):
            raise GibtEsSchon()
        if team_auskunft is not None and (org_id, team_auskunft) not in self._teams:
            raise ValueError("Team fehlt")      # wie der Fremdschluessel schluessel_team_auskunft
        zeile = Schluessel(str(uuid.uuid4()), org_id, name, konto_kennung, team_auskunft)
        self._schluessel[zeile.id] = (zeile, sha256, False)
        return zeile

    def schluessel_widerrufen(self, org_id, schluessel_id):
        eintrag = self._schluessel.get(schluessel_id)
        if eintrag and eintrag[0].org_id == org_id:
            self._schluessel[schluessel_id] = (eintrag[0], eintrag[1], True)

    def regel(self, org_id, ebene, betrifft):
        return self._regeln.get((org_id, ebene, betrifft), Regel(ebene))

    def regel_setzen(self, org_id, ebene, betrifft, gesperrt, bereiche, meldung):
        self._regeln[(org_id, ebene, betrifft)] = Regel(
            ebene, gesperrt, frozenset(bereiche) if bereiche is not None else None, meldung)

    def org_bereich_aufnehmen(self, org_id, kennung):
        """Wie PgSpeicher: null oder keine Regel heisst keine Bereiche; dann entsteht genau [kennung]."""
        alt = self._regeln.get((org_id, "organization", org_id), Regel("organization", None, None, ""))
        neu = (alt.bereiche or frozenset()) | {kennung}
        self._regeln[(org_id, "organization", org_id)] = replace(alt, bereiche=neu)
        return sorted(neu)

    def org_bereich_entfernen(self, org_id, kennung):
        """Wie PgSpeicher: aus null oder einer fehlenden Regel wird nichts entfernt (None)."""
        alt = self._regeln.get((org_id, "organization", org_id))
        if alt is None or alt.bereiche is None:
            return None
        neu = alt.bereiche - {kennung}
        self._regeln[(org_id, "organization", org_id)] = replace(alt, bereiche=neu)
        return sorted(neu)

    def einladung_nach_hash(self, sha256):
        return next((z for z, h in self._einladungen.values() if h == sha256), None)

    def _irgendwo_admin(self, konto_kennung):
        # Gegenstueck zu PgSpeicher._konto_sperren; im Gedaechtnis laeuft ohnehin alles nacheinander.
        return any(m.admin for m in self._mitglieder.values() if m.konto_kennung == konto_kennung)

    def einladung_anlegen(self, org_id, konto_kennung, sha256, gueltig_bis, jetzt, nur_ohne_admin=False):
        if nur_ohne_admin and self._irgendwo_admin(konto_kennung):
            raise KontoIstAdmin()
        for eid, (zeile, h) in list(self._einladungen.items()):
            if zeile.org_id == org_id and zeile.konto_kennung == konto_kennung and not zeile.verbraucht:
                self._einladungen[eid] = (replace(zeile, verbraucht=True), h)
        zeile = Einladung(str(uuid.uuid4()), org_id, konto_kennung, gueltig_bis, False)
        self._einladungen[zeile.id] = (zeile, sha256)

    def einladung_verbrauchen(self, einladung_id, jetzt):
        eintrag = self._einladungen.get(einladung_id)
        if not eintrag or eintrag[0].verbraucht or eintrag[0].gueltig_bis <= jetzt:
            return False
        self._einladungen[einladung_id] = (replace(eintrag[0], verbraucht=True), eintrag[1])
        return True

    def einladung_freigeben(self, einladung_id, admin_vorher):
        eintrag = self._einladungen.get(einladung_id)
        if not eintrag or (self._irgendwo_admin(eintrag[0].konto_kennung) and not admin_vorher):
            return False
        self._einladungen[einladung_id] = (replace(eintrag[0], verbraucht=False), eintrag[1])
        return True

    # --- Teams, Kanaele, Codes (db/003) ---------------------------------------------------------
    def _mitglied_da(self, org_id, konto_kennung):
        # Gegenstueck zu den Fremdschluesseln auf zugang.mitglied: ohne Mitglied keine Zeile.
        if (org_id, konto_kennung) not in self._mitglieder:
            raise ValueError("Mitglied fehlt")

    def team(self, org_id, kurzname):
        return self._teams.get((org_id, kurzname))

    def teams(self, org_id):
        return sorted((t for t in self._teams.values() if t.org_id == org_id), key=lambda t: t.kurzname)

    def team_anlegen(self, org_id, kurzname, name):
        team_kurzname_pruefen(kurzname)
        if (org_id, kurzname) in self._teams:
            raise GibtEsSchon()
        self._teams[(org_id, kurzname)] = Team(org_id, kurzname, name)
        return self._teams[(org_id, kurzname)]

    def team_umbenennen(self, org_id, kurzname, name):
        alt = self._teams.get((org_id, kurzname))
        if alt is not None:
            self._teams[(org_id, kurzname)] = replace(alt, name=name)

    def team_loeschen(self, org_id, kurzname):
        # Wie PgSpeicher: Regeln der Team-Schluessel, dann das Team; Zuordnungen und Team-Schluessel fallen mit.
        for sid, (zeile, _, _) in list(self._schluessel.items()):
            if zeile.org_id == org_id and zeile.team_auskunft == kurzname:
                self._regeln.pop((org_id, "key", sid), None)
                del self._schluessel[sid]
        self._team_mitglieder = {z for z in self._team_mitglieder if not (z[0] == org_id and z[1] == kurzname)}
        self._teams.pop((org_id, kurzname), None)

    def team_mitglieder(self, org_id, kurzname):
        return sorted(k for o, t, k in self._team_mitglieder if o == org_id and t == kurzname)

    def team_mitglied_setzen(self, org_id, kurzname, konto_kennung):
        self._mitglied_da(org_id, konto_kennung)
        if (org_id, kurzname) not in self._teams:
            raise ValueError("Team fehlt")
        self._team_mitglieder.add((org_id, kurzname, konto_kennung))

    def team_mitglied_entfernen(self, org_id, kurzname, konto_kennung):
        self._team_mitglieder.discard((org_id, kurzname, konto_kennung))

    def kanaele(self, org_id):
        return sorted((k for k in self._kanaele.values() if k.org_id == org_id),
                      key=lambda k: (k.konto_kennung, k.kanal))

    def _kennung_vergeben(self, org_id, konto_kennung, kanal, kennung):
        """Wie UNIQUE (kanal, kennung) ueber alle Organisationen: gehoert sie einer anderen Zeile?"""
        return any(k.kanal == kanal and k.kennung == kennung and (o, konto) != (org_id, konto_kennung)
                   for (o, konto, _), k in self._kanaele.items())

    def kanal_setzen(self, org_id, konto_kennung, kanal, kennung, jetzt):
        kanal_pruefen(kanal, kennung)
        self._mitglied_da(org_id, konto_kennung)
        if self._kennung_vergeben(org_id, konto_kennung, kanal, kennung):
            raise GibtEsSchon()
        self._kanaele[(org_id, konto_kennung, kanal)] = Kanal(org_id, konto_kennung, kanal, kennung, jetzt)

    def kanal_entfernen(self, org_id, konto_kennung, kanal):
        self._kanaele.pop((org_id, konto_kennung, kanal), None)

    def kanal_code_anlegen(self, org_id, konto_kennung, sha256, gueltig_bis, jetzt):
        self._mitglied_da(org_id, konto_kennung)
        if any(h == sha256 for _, h in self._kanal_codes.values()):
            raise GibtEsSchon()
        for cid, (zeile, h) in list(self._kanal_codes.items()):
            if zeile.org_id == org_id and zeile.konto_kennung == konto_kennung and not zeile.verbraucht:
                self._kanal_codes[cid] = (replace(zeile, verbraucht=True), h)
        zeile = KanalCode(str(uuid.uuid4()), org_id, konto_kennung, gueltig_bis, False)
        self._kanal_codes[zeile.id] = (zeile, sha256)

    def kanal_code_nach_hash(self, org_id, sha256):
        return next((z for z, h in self._kanal_codes.values() if h == sha256 and z.org_id == org_id), None)

    def telegram_verknuepfen(self, org_id, code_id, konto_kennung, kennung, jetzt):
        kanal_pruefen("telegram", kennung)
        eintrag = self._kanal_codes.get(code_id)
        if (eintrag is None or eintrag[0].org_id != org_id or eintrag[0].konto_kennung != konto_kennung
                or eintrag[0].verbraucht or eintrag[0].gueltig_bis <= jetzt):
            return False
        # Wie die eine Transaktion in PgSpeicher: ist die Kennung vergeben, bleibt auch der Code offen.
        if self._kennung_vergeben(org_id, konto_kennung, "telegram", kennung):
            raise GibtEsSchon()
        self._kanal_codes[code_id] = (replace(eintrag[0], verbraucht=True), eintrag[1])
        self._kanaele[(org_id, konto_kennung, "telegram")] = Kanal(org_id, konto_kennung, "telegram", kennung, jetzt)
        return True

    # --- Firmendaten (db/004) -------------------------------------------------------------------
    def firmendaten(self, org_id):
        return self._firmendaten.get(org_id)

    def firmendaten_setzen(self, org_id, firma, anschrift, mail, hinweis, steuernummer, konto_kennung, jetzt):
        if org_id not in self.orgs:
            raise ValueError("Organisation fehlt")      # wie der Fremdschluessel auf zugang.organisation
        self._firmendaten[org_id] = Firmendaten(org_id, firma, anschrift, mail, hinweis, steuernummer, jetzt)


class FalscheAuth:
    """Stellt die Supabase-Anmeldung nach: Konten, Passwoerter, Anmeldungen mit echtem Test-Schluesselpaar."""

    def __init__(self, paar: Schluesselpaar) -> None:
        self.paar = paar
        self.konten: dict[str, str] = {}            # Mail -> Kennung
        self.passwoerter: dict[str, str] = {}       # Kennung -> Passwort
        self.rufe: list[tuple] = []
        self.weg = False
        self.jwks_weg = False

    def konto(self, mail: str, passwort: str | None = None) -> str:
        """Legt im Test ein Konto direkt an und liefert seine Kennung."""
        kennung = str(uuid.uuid4())
        self.konten[mail] = kennung
        if passwort is not None:
            self.passwoerter[kennung] = passwort
        return kennung

    def _da(self) -> None:
        if self.weg:
            raise SupabaseNichtErreichbar("Supabase-Anmeldung nicht erreichbar")

    def _sitzung(self, kennung: str, mail: str) -> Sitzung:
        return Sitzung(self.paar.token(kennung, email=mail), "erneuern-" + kennung, int(time.time()) + 3600)

    def anmelden(self, mail, passwort):
        self.rufe.append(("anmelden", mail))
        self._da()
        kennung = self.konten.get(mail)
        if kennung is None or self.passwoerter.get(kennung) != passwort:
            raise AnmeldungAbgelehnt("Anmeldung abgelehnt")
        return self._sitzung(kennung, mail)

    def erneuern(self, refresh_token):
        self.rufe.append(("erneuern",))
        self._da()
        kennung = refresh_token.removeprefix("erneuern-")
        mail = next((m for m, k in self.konten.items() if k == kennung), None)
        if mail is None:
            raise AnmeldungAbgelehnt("Anmeldung abgelehnt")
        return self._sitzung(kennung, mail)

    def abmelden(self, access_token):
        self.rufe.append(("abmelden",))
        self._da()

    def konto_anlegen(self, mail):
        self.rufe.append(("konto_anlegen", mail))
        self._da()
        if mail in self.konten:
            raise KontoGibtEsSchon("Zu dieser Adresse gibt es schon ein Konto")
        return self.konto(mail)

    def passwort_setzen(self, kennung, passwort):
        self.rufe.append(("passwort_setzen", kennung))
        self._da()
        self.passwoerter[kennung] = passwort

    def konto_loeschen(self, kennung):
        self.rufe.append(("konto_loeschen", kennung))
        self._da()
        self.konten = {m: k for m, k in self.konten.items() if k != kennung}

    def schluessel_holen(self):
        if self.weg or self.jwks_weg:
            raise SupabaseNichtErreichbar("Supabase-Anmeldung nicht erreichbar")
        return self.paar.jwks


class Welt:
    """Ein fertig verdrahteter Dienst mit zwei Organisationen fuer die Tests.

    acme: Bereiche ideas, marketing, sales; ada (Admin), ben (Mitglied).
    andere: Bereiche ideas; cas (Admin). opa ist Betreiber und nirgends Mitglied.
    """

    PASSWORT = "ein-langes-passwort"

    def __init__(self) -> None:
        from fastapi.testclient import TestClient

        from spaces.zugang.anmeldung import Pruefer
        from spaces.zugang.dienst import app_bauen
        from spaces.zugang.einstellungen import Einstellungen

        self.zeit = [time.time()]
        self.paar = Schluesselpaar()
        self.auth = FalscheAuth(self.paar)
        self.speicher = SpeicherImGedaechtnis()
        self.ada = self.auth.konto("ada@example.invalid", self.PASSWORT)
        self.ben = self.auth.konto("ben@example.invalid", self.PASSWORT)
        self.cas = self.auth.konto("cas@example.invalid", self.PASSWORT)
        self.opa = self.auth.konto("opa@example.invalid", self.PASSWORT)
        self.einstellungen = Einstellungen(
            host="127.0.0.1", port=8173, dsn="unbenutzt", supabase_url="http://supabase.example.invalid",
            supabase_schluessel="unbenutzt", aussteller=AUSSTELLER, zielgruppe=ZIELGRUPPE,
            oeffentliche_adresse="https://zugang.example.invalid", schluessel_vorsatz="vmk_",
            betreiber=frozenset({self.opa}))
        self.acme = self.speicher.organisation_anlegen("acme", "Acme")
        self.speicher.regel_setzen(self.acme.id, "organization", self.acme.id, None,
                                   ["ideas", "marketing", "sales"], "")
        self.speicher.mitglied_anlegen(self.acme.id, self.ada, "ada@example.invalid", True, True)
        self.speicher.mitglied_anlegen(self.acme.id, self.ben, "ben@example.invalid", False, True)
        self.andere = self.speicher.organisation_anlegen("andere", "Andere")
        self.speicher.regel_setzen(self.andere.id, "organization", self.andere.id, None, ["ideas"], "")
        self.speicher.mitglied_anlegen(self.andere.id, self.cas, "cas@example.invalid", True, True)
        self.pruefer = Pruefer(AUSSTELLER, ZIELGRUPPE, self.auth.schluessel_holen)
        self.app = app_bauen(self.speicher, self.pruefer, self.auth, self.einstellungen, uhr=lambda: self.zeit[0])
        self.client = TestClient(self.app)

    def als(self, kennung: str) -> dict:
        mail = next(m for m, k in self.auth.konten.items() if k == kennung)
        return {"Authorization": "Bearer " + self.paar.token(kennung, email=mail)}

    def mit(self, wert: str) -> dict:
        return {"Authorization": "Bearer " + wert}


class UeberWelt(Welt):
    """Welt plus uebergeordnete Organisation `plattform` und die Marken `markeb` und `markec`.

    plattform (art 'ueber', Bereiche ideas, marketing, sales), ben Admin dort; Marke markeb
    (ideas, sales) mit Mitarbeit; Marke markec (ideas) ohne Mitarbeit der uebergeordneten.
    """

    def __init__(self) -> None:
        super().__init__()
        s = self.speicher
        self.plattform: Org = s.organisation_anlegen("plattform", "Plattform", "ueber")
        s.regel_setzen(self.plattform.id, "organization", self.plattform.id, None,
                       ["ideas", "marketing", "sales"], "")
        s.mitglied_anlegen(self.plattform.id, self.ben, "ben@example.invalid", True, True)
        self.markeb: Org = s.organisation_anlegen("markeb", "Marke B")
        s.regel_setzen(self.markeb.id, "organization", self.markeb.id, None, ["ideas", "sales"], "")
        markec = s.organisation_anlegen("markec", "Marke C")
        s.regel_setzen(markec.id, "organization", markec.id, None, ["ideas"], "")
        s.ueber_mitarbeit_setzen(markec.id, False)
        neu = s.organisation("markec")
        assert neu is not None
        self.markec: Org = neu
