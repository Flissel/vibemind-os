"""Der Zugangsdienst als FastAPI-App: Auskunft, Anmelden, Verwaltung, Einladung.

Die Auskunft (`GET /v1/zugang`) ist die Nahtstelle fuer App und Dienste: Sie sagt zu einer
Anmeldung oder einem Schluessel, welche Organisation, wer, und welche Bereiche gelten. Die
Feldnamen der Antwort folgen dem Stand-Schema eines Modell-Gateways; `spaces` steht dort, wo
jenes seine Freigaben fuehrt.

Start: python -m spaces.zugang.dienst (liest die Umgebung, siehe einstellungen.py).
"""
from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from collections import OrderedDict, deque
from pathlib import Path
from typing import Callable, ClassVar

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationInfo, field_validator, model_validator

from spaces.zugang import kanaele as kanal_form
from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.anmeldung import AnmeldungUngueltig, Konto, Pruefer
from spaces.zugang.einstellungen import Einstellungen
from spaces.zugang.regeln import (
    Regel,
    Zugang,
    bereich_gueltig,
    wirksam,
    wirksam_mitglied_schluessel,
    wirksam_ueber,
)
from spaces.zugang.speicher import (MARKE_KURZNAME, TEAM_KURZNAME, Firmendaten, GibtEsSchon, KontoIstAdmin,
                                    KurznameUngueltig, Kanal, Mitglied, Org, Schluessel, Speicher, Team, kette_von)
from spaces.zugang.supabase_auth import (AnmeldungAbgelehnt, KontoGibtEsSchon, SupabaseAuth,
                                         SupabaseNichtErreichbar)

log = logging.getLogger("zugang")

WEB = Path(__file__).resolve().parent / "web"
EINLADUNG_GILT_SEKUNDEN = 48 * 3600
PASSWORT_MIN = 12
PASSWORT_MAX = 128
VERSUCHE_MAX = 5
VERSUCHE_FENSTER = 300
EINLADEN_MAX = 30
EINLADEN_FENSTER = 3600
TEAM_SCHLUESSEL_VERSUCHE_MAX = 30
TEAM_SCHLUESSEL_FENSTER = 3600
BEARER_MAX = 8192
_KURZNAME = re.compile(r"[a-z][a-z0-9-]{1,62}")
_KENNUNG = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_MAIL = re.compile(r"[^\s@\x00-\x1f\x7f]{1,64}@[^\s@\x00-\x1f\x7f]{1,255}")
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f]")
# Fuer Firmendaten, die gedruckt werden: dazu die Steuerzeichen \x80 bis \x9f und die Zeilentrenner von Unicode.
_STEUERZEICHEN_DRUCK = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_BEARER = re.compile(r"[\x21-\x7e]+")
# Kennung eines Custom Space (Coding-Dienst: custom_ablage.APP_ID, etwas strenger, und APP_ID_MAX). Eigene
# Kopie, denn der Zugangsdienst wird ohne den Coding-Dienst gebaut. Eingebaute Bereiche passen nie darauf.
_CUSTOM_KENNUNG = re.compile(r"custom-[a-z0-9-]+")
CUSTOM_KENNUNG_MAX = 40
# Wer einen dieser Bereiche hat, liest die Firmendaten der Organisation (GET /v1/firmendaten).
FIRMENDATEN_BEREICHE = frozenset({"abrechnung"})
_CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"

KEIN_ZUGANG = "Kein Zugang zu dieser Organisation"
KEINE_BEREICHE = "Ein Team-Schluessel hat keine Bereiche"
UNGUELTIG = "Anmeldung ungueltig"


class _Streng(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Felder, in denen ein Zeilenumbruch (nur \n) erlaubt ist.
    _MIT_ZEILEN: ClassVar[frozenset[str]] = frozenset()
    _VERBOTEN: ClassVar[re.Pattern[str]] = _STEUERZEICHEN

    @classmethod
    def _hat_steuerzeichen(cls, feld: str, text: str) -> bool:
        return cls._VERBOTEN.search(text.replace("\n", "") if feld in cls._MIT_ZEILEN else text) is not None

    @model_validator(mode="after")
    def _ohne_steuerzeichen(self):
        """Kein Text mit Steuerzeichen (auch NUL): Die Datenbank nimmt sie nicht, und Namen brauchen sie nicht."""
        for name in self.model_fields_set:
            wert = getattr(self, name)
            if name.startswith("passwort"):
                continue
            for text in (wert if isinstance(wert, list) else [wert]):
                if isinstance(text, str) and self._hat_steuerzeichen(name, text):
                    raise ValueError("Steuerzeichen sind nicht erlaubt")
        return self


class AnmeldenEin(_Streng):
    mail: str = Field(min_length=3, max_length=320)
    passwort: str = Field(min_length=1, max_length=1024)


class ErneuernEin(_Streng):
    refresh_token: str = Field(min_length=1, max_length=4096)


class PasswortEin(_Streng):
    passwort_alt: str = Field(min_length=1, max_length=1024)
    passwort_neu: str = Field(min_length=1, max_length=1024)


class EinladungEin(_Streng):
    wert: str = Field(min_length=1, max_length=200)
    passwort: str = Field(min_length=1, max_length=1024)


class MitgliedNeu(_Streng):
    mail: str = Field(min_length=3, max_length=320)
    admin: bool = False
    bereiche: list[str] | None = None


class MitgliedAendern(_Streng):
    admin: bool | None = None
    gesperrt: bool | None = None
    bereiche: list[str] | None = None
    meldung: str | None = Field(default=None, max_length=500)


class SchluesselNeu(_Streng):
    name: str = Field(min_length=1, max_length=200)
    konto: str | None = None
    bereiche: list[str] | None = None
    team_auskunft: str | None = Field(default=None, max_length=31)


class SchluesselAendern(_Streng):
    gesperrt: bool | None = None
    bereiche: list[str] | None = None
    meldung: str | None = Field(default=None, max_length=500)


class OrgNeu(_Streng):
    kurzname: str
    name: str = Field(min_length=1, max_length=200)
    bereiche: list[str] = []


class OrgAendern(_Streng):
    bereiche: list[str] | None = None
    gesperrt: bool | None = None
    meldung: str | None = Field(default=None, max_length=500)


class MarkeNeu(_Streng):
    kurzname: str = Field(max_length=63)
    name: str = Field(min_length=1, max_length=200)


class MitarbeitAendern(_Streng):
    ueber_mitarbeit: StrictBool


class TeamNeu(_Streng):
    kurzname: str = Field(max_length=31)
    name: str = Field(min_length=1, max_length=200)


class TeamAendern(_Streng):
    name: str = Field(min_length=1, max_length=200)


class WhatsappEin(_Streng):
    nummer: str = Field(min_length=1, max_length=40)


class TelegramEinloesen(_Streng):
    kennung: str = Field(min_length=1, max_length=16)
    code: str = Field(min_length=1, max_length=40)


class FirmendatenEin(_Streng):
    """Alle fuenf Felder, denn das Speichern ersetzt die ganze Zeile. Grenzen wie in db/004_firmendaten.sql."""

    _MIT_ZEILEN: ClassVar[frozenset[str]] = frozenset({"anschrift", "hinweis"})
    _VERBOTEN: ClassVar[re.Pattern[str]] = _STEUERZEICHEN_DRUCK

    firma: str = Field(min_length=1, max_length=200, repr=False)
    anschrift: str = Field(min_length=1, max_length=500, repr=False)
    mail: str = Field(max_length=200, repr=False)
    hinweis: str = Field(max_length=1000, repr=False)
    steuernummer: str = Field(max_length=50, repr=False)

    @field_validator("*", mode="before")
    @classmethod
    def _raender(cls, wert: object, info: ValidationInfo) -> object:
        """Vor den Grenzen: Zeilenenden aus Windows vereinheitlichen, Raender weg.

        Ein Text mit anderen Steuerzeichen bleibt, wie er ist: Sonst verschwaende ein Tabulator am Rand,
        statt abgelehnt zu werden.
        """
        if not isinstance(wert, str) or info.field_name is None:
            return wert
        text = wert.replace("\r\n", "\n") if info.field_name in cls._MIT_ZEILEN else wert
        return wert if cls._hat_steuerzeichen(info.field_name, text) else text.strip()

    @field_validator("firma", "anschrift")
    @classmethod
    def _sichtbar(cls, wert: str) -> str:
        """Mindestens ein sichtbares Zeichen: weder Zwischenraum (Z), Steuer- oder Formatzeichen (C) noch Akzent (M)."""
        if all(unicodedata.category(zeichen)[0] in "ZCM" for zeichen in wert):
            raise ValueError("Der Text ist leer")
        return wert


class Bremse:
    """Zaehlt Versuche je Schluessel in einem Zeitfenster. Nur im Speicher des Prozesses."""

    def __init__(self, uhr: Callable[[], float], hoechstens: int = VERSUCHE_MAX,
                 fenster: float = VERSUCHE_FENSTER, groesse: int = 10000) -> None:
        self._uhr, self._hoechstens, self._fenster, self._groesse = uhr, hoechstens, fenster, groesse
        self._versuche: OrderedDict[str, deque[float]] = OrderedDict()
        self._sperre = threading.Lock()

    def erlaubt(self, wer: str) -> bool:
        """Zaehlt den Versuch mit und sagt, ob er noch erlaubt ist."""
        jetzt = self._uhr()
        with self._sperre:
            zeiten = self._versuche.setdefault(wer, deque())
            self._versuche.move_to_end(wer)
            while zeiten and jetzt - zeiten[0] >= self._fenster:
                zeiten.popleft()
            if len(zeiten) >= self._hoechstens:
                return False
            zeiten.append(jetzt)
            while len(self._versuche) > self._groesse:
                self._versuche.popitem(last=False)
            return True

    def vergessen(self, wer: str) -> None:
        with self._sperre:
            self._versuche.pop(wer, None)


def _fehler(status: int, text: str) -> HTTPException:
    kopf = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return HTTPException(status_code=status, detail=text, headers=kopf)


def app_bauen(speicher: Speicher, pruefer: Pruefer, auth: SupabaseAuth, einstellungen: Einstellungen,
              uhr: Callable[[], float] = time.time) -> FastAPI:
    app = FastAPI(title="zugang", docs_url=None, redoc_url=None, openapi_url=None)
    bremse = Bremse(uhr)
    einladen_bremse = Bremse(uhr, EINLADEN_MAX, EINLADEN_FENSTER)
    team_schluessel_bremse = Bremse(uhr, TEAM_SCHLUESSEL_VERSUCHE_MAX, TEAM_SCHLUESSEL_FENSTER)
    vorsatz = einstellungen.schluessel_vorsatz

    @app.middleware("http")
    async def koepfe(request: Request, call_next):
        antwort = await call_next(request)
        antwort.headers["Cache-Control"] = "no-store"
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        antwort.headers["Referrer-Policy"] = "no-referrer"
        antwort.headers["Content-Security-Policy"] = _CSP
        return antwort

    @app.exception_handler(RequestValidationError)
    async def eingabe_ungueltig(request: Request, fehler: RequestValidationError):
        # Wie die Vorgabe von FastAPI, aber ohne "input" und "ctx": Dort stuende die Eingabe selbst, etwa
        # eine Nummer, eine Telegram-Kennung oder ein Code.
        return JSONResponse(status_code=422, content={"detail": [
            {"type": e.get("type"), "loc": list(e.get("loc", ())), "msg": e.get("msg")} for e in fehler.errors()]})

    @app.exception_handler(SupabaseNichtErreichbar)
    async def supabase_weg(request: Request, fehler: SupabaseNichtErreichbar):
        log.warning("Supabase-Anmeldung nicht erreichbar: %s", fehler)
        return JSONResponse(status_code=503, content={"detail": "Die Anmeldung ist gerade nicht erreichbar"})

    # --- Wer fragt? ---------------------------------------------------------------------------
    def bearer(request: Request) -> str:
        kopf = request.headers.get("authorization", "")
        art, _, wert = kopf.partition(" ")
        wert = wert.strip()
        # Nur druckbares ASCII: Alles andere kann keine Anmeldung und kein Schluessel sein, und der Wert
        # geht beim Abmelden als Kopfzeile weiter an die Supabase.
        if art.lower() != "bearer" or len(wert) > BEARER_MAX or not _BEARER.fullmatch(wert):
            raise _fehler(401, UNGUELTIG)
        return wert

    def wer_fragt(request: Request) -> Konto | Schluessel:
        wert = bearer(request)
        if wert.startswith(vorsatz):
            gefunden = (speicher.schluessel_nach_hash(schluessel_form.hash_von(wert))
                        if schluessel_form.form_gueltig(wert, vorsatz) else None)
            if gefunden is None:
                raise _fehler(401, UNGUELTIG)
            return gefunden
        try:
            return pruefer.pruefen(wert)
        except AnmeldungUngueltig:
            raise _fehler(401, UNGUELTIG) from None

    def konto_von(request: Request) -> Konto:
        wer = wer_fragt(request)
        if not isinstance(wer, Konto):
            raise _fehler(401, UNGUELTIG)
        return wer

    def ist_betreiber(konto: Konto) -> bool:
        return konto.kennung.lower() in einstellungen.betreiber

    def org_oder_403(kurzname: str) -> Org:
        org = speicher.organisation(kurzname) if _KURZNAME.fullmatch(kurzname or "") else None
        if org is None:
            raise _fehler(403, KEIN_ZUGANG)
        return org

    def ueber_fuer(org: Org) -> Org | None:
        """Die uebergeordnete Organisation, wenn ihre Mitglieder in dieser Marke mitarbeiten."""
        if org.art != "marke" or not org.ueber_mitarbeit:
            return None
        ueber = speicher.ueber_organisation()
        return ueber if ueber is not None and ueber.id != org.id else None

    def zugang_ueber(org: Org, ueber: Org, konto_kennung: str | None, schluessel_id: str | None) -> Zugang:
        """Zugang in der Marke `org` fuer ein Mitglied oder einen Schluessel der uebergeordneten."""
        kette = kette_von(speicher, ueber.id, konto_kennung, schluessel_id)
        return wirksam_ueber(speicher.regel(org.id, "organization", org.id), kette[0], kette[1:])

    def aktiver_admin(org: Org, mitglied: Mitglied | None) -> bool:
        """Ist dieses Mitglied von `org` Admin und weder selbst noch ueber die Organisation gesperrt?"""
        return (mitglied is not None and mitglied.admin
                and wirksam(kette_von(speicher, org.id, mitglied.konto_kennung, None)).gesperrt is None)

    def direkter_verwalter(request: Request, kurzname: str) -> tuple[Konto, Org]:
        """Nur ein nicht gesperrter Admin dieser Organisation selbst oder der Betreiber.

        Fuer Entscheidungen, die eine Marke ueber sich selbst trifft: Der Admin der uebergeordneten
        zaehlt hier nicht.
        """
        konto = konto_von(request)
        org = org_oder_403(kurzname)
        if not kann_admin_vergeben(konto, org):
            raise _fehler(403, KEIN_ZUGANG)
        return konto, org

    def kann_admin_vergeben(konto: Konto, org: Org) -> bool:
        """Der Kern von direkter_verwalter/darf_admin_vergeben: Betreiber oder aktiver direkter Admin."""
        return ist_betreiber(konto) or aktiver_admin(org, speicher.mitglied(org.id, konto.kennung))

    def darf_admin_vergeben(request: Request, kurzname: str) -> None:
        """403, wenn der Aufrufer die Admin-Rolle in dieser Organisation nicht vergeben oder nehmen darf.

        Das darf nur ein direkter Admin der Organisation oder der Betreiber. Ein Admin der
        uebergeordneten verwaltet in einer Marke nur gewoehnliche Mitglieder: Sonst setzte er dort einen
        eigenen Admin ein, der die abgeschaltete Mitarbeit wieder einschaltet.
        """
        direkter_verwalter(request, kurzname)

    def verwalter(request: Request, kurzname: str) -> tuple[Konto, Org]:
        """Admin dieser Organisation (nicht gesperrt) oder Betreiber.

        Bei einer Marke mit Mitarbeit auch ein nicht gesperrter Admin der uebergeordneten, aber nur,
        wenn er nicht selbst direkt Mitglied der Marke ist: Dann gilt allein die direkte Mitgliedschaft.
        """
        konto = konto_von(request)
        org = org_oder_403(kurzname)
        if not ist_verwalter(konto, org):
            raise _fehler(403, KEIN_ZUGANG)
        return konto, org

    def ist_verwalter(konto: Konto, org: Org) -> bool:
        """Der Kern von verwalter: Betreiber, aktiver Admin von `org` oder (Mitarbeit) der uebergeordneten."""
        if ist_betreiber(konto):
            return True
        mitglied = speicher.mitglied(org.id, konto.kennung)
        if mitglied is not None:
            return aktiver_admin(org, mitglied)
        ueber = ueber_fuer(org)
        ueber_mitglied = speicher.mitglied(ueber.id, konto.kennung) if ueber is not None else None
        if ueber is None or ueber_mitglied is None or not ueber_mitglied.admin:
            return False
        return zugang_ueber(org, ueber, konto.kennung, None).gesperrt is None

    def betreiber(request: Request) -> Konto:
        konto = konto_von(request)
        if not ist_betreiber(konto):
            raise _fehler(403, "Nur fuer den Betreiber")
        return konto

    # --- Hilfen fuer Regeln ---------------------------------------------------------------------
    def bereiche_der_org(org: Org) -> frozenset[str]:
        return speicher.regel(org.id, "organization", org.id).bereiche or frozenset()

    def bereiche_pruefen(werte: list[str] | None, erlaubt: frozenset[str] | None) -> None:
        if werte is None:
            return
        for wert in werte:
            if not bereich_gueltig(wert):
                raise _fehler(422, "Ungueltige Bereichs-Kennung")
            if erlaubt is not None and wert not in erlaubt:
                raise _fehler(422, "Diesen Bereich hat die Organisation nicht")

    def regel_aendern(org: Org, ebene: str, betrifft: str, ein: BaseModel) -> None:
        """Uebernimmt nur die Felder, die im Aufruf wirklich gesetzt sind."""
        alt = speicher.regel(org.id, ebene, betrifft)  # type: ignore[arg-type]
        gesetzt = ein.model_fields_set
        gesperrt = getattr(ein, "gesperrt") if "gesperrt" in gesetzt else alt.gesperrt
        bereiche = alt.bereiche
        if "bereiche" in gesetzt:
            neu = getattr(ein, "bereiche")
            bereiche = frozenset(neu) if neu is not None else None
        meldung = alt.meldung
        if "meldung" in gesetzt:
            meldung = getattr(ein, "meldung") or ""
        speicher.regel_setzen(org.id, ebene, betrifft, gesperrt,  # type: ignore[arg-type]
                              sorted(bereiche) if bereiche is not None else None, meldung)

    def regel_bild(regel: Regel) -> dict:
        return {"gesperrt": bool(regel.gesperrt),
                "bereiche": sorted(regel.bereiche) if regel.bereiche is not None else None,
                "meldung": regel.meldung}

    def mitglied_bild(org: Org, m: Mitglied) -> dict:
        kette = kette_von(speicher, org.id, m.konto_kennung, None)
        return {"konto": m.konto_kennung, "mail": m.mail, "admin": m.admin, "aktiviert": m.aktiviert,
                **regel_bild(kette[1]),
                "wirksam": list(wirksam(kette).bereiche)}

    def schluessel_bild(org: Org, s: Schluessel) -> dict:
        kette = kette_von(speicher, org.id, s.konto_kennung, s.id)
        return {"id": s.id, "name": s.name, "konto": s.konto_kennung, **regel_bild(kette[-1]),
                "wirksam": list(wirksam(kette).bereiche), "team_auskunft": s.team_auskunft}

    def org_bild(org: Org) -> dict:
        regel = speicher.regel(org.id, "organization", org.id)
        return {"id": org.id, "slug": org.kurzname, "name": org.name, "gesperrt": bool(regel.gesperrt),
                "meldung": regel.meldung, "bereiche": sorted(regel.bereiche or ()), "art": org.art,
                "ueber_mitarbeit": org.ueber_mitarbeit}

    def aktive_admins(org: Org) -> list[str]:
        return [m.konto_kennung for m in speicher.mitglieder(org.id)
                if m.admin and not speicher.regel(org.id, "member", m.konto_kennung).gesperrt]

    def letzter_admin_schuetzen(org: Org, konto_kennung: str) -> None:
        # Nicht gegen zwei gleichzeitige Aufrufe gesichert; der Betreiber kann einen Admin
        # jederzeit ueber `einrichten mitglied-anhaengen --admin` wieder einsetzen.
        if aktive_admins(org) == [konto_kennung]:
            raise _fehler(409, "Der letzte Admin der Organisation bleibt")

    def einladung_ausstellen(org: Org, konto_kennung: str, wer: Konto) -> dict:
        wert, hash_wert = schluessel_form.einladung_erzeugen()
        jetzt = uhr()
        bis = jetzt + EINLADUNG_GILT_SEKUNDEN
        # Wer keine Admin-Rolle vergeben darf, bekommt auch keinen Link fuer ein Admin-Konto: Der Speicher
        # prueft das unter der Sperre des Kontos noch einmal, gegen eine gleichzeitige Ernennung.
        try:
            speicher.einladung_anlegen(org.id, konto_kennung, hash_wert, bis, jetzt,
                                       nur_ohne_admin=not kann_admin_vergeben(wer, org))
        except KontoIstAdmin:
            raise _fehler(403, KEIN_ZUGANG) from None
        # Der Wert steht hinter dem #: Er erreicht den Server nicht als Pfad und steht in keinem Log.
        return {"link": f"{einstellungen.oeffentliche_adresse}/einladung#{wert}", "gueltig_bis": int(bis)}

    def name_von(wert: str) -> str:
        name = wert.strip()
        if not name:
            raise _fehler(422, "Der Name fehlt")
        return name

    def passwort_pruefen(passwort: str) -> None:
        if not PASSWORT_MIN <= len(passwort) <= PASSWORT_MAX:
            raise _fehler(422, f"Das Passwort braucht {PASSWORT_MIN} bis {PASSWORT_MAX} Zeichen")

    # --- Gesundheit und Auskunft --------------------------------------------------------------
    @app.get("/gesund")
    def gesund() -> dict:
        return {"gesund": True}

    def zugang_von(wer: Konto | Schluessel, org: Org) -> tuple[Zugang, dict]:
        """Der Zugang des Fragenden in `org` und sein `subject` in der Auskunft; ohne Weg dorthin 403.

        Eine Sperre ergibt hier kein 403, sie steht im Zugang.
        """
        # 1. Direkt: Schluessel oder Mitglied dieser Organisation. Dann gilt nur dieser Weg, auch gesperrt.
        # 2. Sonst bei einer Marke mit Mitarbeit: Schluessel oder Mitglied der uebergeordneten.
        ueber = ueber_fuer(org)
        if isinstance(wer, Schluessel):
            if wer.team_auskunft is not None:
                # Ein Team-Schluessel fragt nur /v1/team/... und bekommt hier nie 200: Der Einlass der Spaces
                # laesst bei einem Aufruf ohne Bereich jede 200 durch, auch mit leerer Liste.
                raise _fehler(403, KEIN_ZUGANG)
            if wer.org_id == org.id:
                zugang = wirksam(kette_von(speicher, org.id, wer.konto_kennung, wer.id))
                subjekt = {"kind": "key", "id": wer.id, "via": "mitglied"}
            elif ueber is not None and wer.org_id == ueber.id:
                if wer.konto_kennung is not None and speicher.mitglied(org.id, wer.konto_kennung) is not None:
                    # Der Schluessel folgt seinem Mitglied: Ist es direkt in der Marke, gilt dessen Kette, auch
                    # gesperrt. Die Regel des Schluessels in der uebergeordneten gilt weiter.
                    zugang = wirksam_mitglied_schluessel(
                        kette_von(speicher, org.id, wer.konto_kennung, None),
                        speicher.regel(ueber.id, "organization", ueber.id),
                        speicher.regel(ueber.id, "key", wer.id))
                    subjekt = {"kind": "key", "id": wer.id, "via": "mitglied"}
                else:
                    zugang = zugang_ueber(org, ueber, wer.konto_kennung, wer.id)
                    subjekt = {"kind": "key", "id": wer.id, "via": "ueber"}
            else:
                raise _fehler(403, KEIN_ZUGANG)
        else:
            mitglied = speicher.mitglied(org.id, wer.kennung)
            if mitglied is not None:
                zugang = wirksam(kette_von(speicher, org.id, wer.kennung, None))
                via = "mitglied"
            else:
                mitglied = speicher.mitglied(ueber.id, wer.kennung) if ueber is not None else None
                if ueber is None or mitglied is None:
                    raise _fehler(403, KEIN_ZUGANG)
                zugang = zugang_ueber(org, ueber, wer.kennung, None)
                via = "ueber"
            # Die hinterlegte Adresse, nicht die aus der Anmeldung: die kann der Mensch selbst aendern.
            subjekt = {"kind": "member", "id": wer.kennung, "mail": mitglied.mail, "via": via}
        return zugang, subjekt

    @app.get("/v1/zugang")
    def auskunft(request: Request, organization: str = Query(min_length=1, max_length=63)) -> dict:
        wer = wer_fragt(request)
        org = org_oder_403(organization)
        zugang, subjekt = zugang_von(wer, org)
        gesperrt = None
        if zugang.gesperrt is not None:
            gesperrt = {"reason": "blocked", "level": zugang.gesperrt.ebene, "message": zugang.gesperrt.meldung}
        organisation = {"id": org.id, "slug": org.kurzname, "art": org.art}
        if org.art == "marke":
            oben = speicher.ueber_organisation()
            if oben is not None:
                organisation["ueber"] = oben.kurzname
        return {"organization": organisation, "subject": subjekt,
                "access": {"blocked": gesperrt, "spaces": list(zugang.bereiche)}}

    def firmendaten_oeffentlich(f: Firmendaten) -> dict:
        """Was auf einem Schriftstueck der Organisation steht; die Steuernummer gehoert nicht dazu."""
        return {"firma": f.firma, "anschrift": f.anschrift, "mail": f.mail, "hinweis": f.hinweis}

    @app.get("/v1/firmendaten")
    def firmendaten_lesen(request: Request, organization: str = Query(min_length=1, max_length=63)) -> dict:
        """Die Firmendaten fuer andere Dienste, mit der Anmeldung oder dem Schluessel des Fragenden."""
        wer = wer_fragt(request)
        org = org_oder_403(organization)
        zugang, _ = zugang_von(wer, org)
        if zugang.gesperrt is not None or not FIRMENDATEN_BEREICHE & set(zugang.bereiche):
            raise _fehler(403, KEIN_ZUGANG)
        f = speicher.firmendaten(org.id)
        return {"organization": org.kurzname, "firmendaten": None if f is None else firmendaten_oeffentlich(f)}

    @app.get("/v1/organisationen")
    def meine_organisationen(request: Request) -> dict:
        konto = konto_von(request)
        direkt = speicher.organisationen_von(konto.kennung)
        zeilen = [{"id": o.id, "slug": o.kurzname, "name": o.name, "admin": admin, "art": o.art, "via": "mitglied"}
                  for o, admin in direkt]
        ueber = speicher.ueber_organisation()
        ueber_admin = next((admin for o, admin in direkt if ueber is not None and o.id == ueber.id), None)
        if ueber_admin is not None:
            schon = {o.id for o, _ in direkt}
            zeilen += [{"id": o.id, "slug": o.kurzname, "name": o.name, "admin": ueber_admin, "art": o.art,
                        "via": "ueber"}
                       for o in speicher.organisationen()
                       if o.id not in schon and o.art == "marke" and o.ueber_mitarbeit]
        return {"betreiber": ist_betreiber(konto), "organizations": sorted(zeilen, key=lambda z: z["slug"])}

    # --- Auskunft fuer Team-Dienste -------------------------------------------------------------
    def team_schluessel(request: Request, org: str, team: str) -> tuple[Schluessel, Org, Team]:
        """Nur ein Team-Schluessel genau dieses Teams. Jeder andere Fall ist 403 mit KEIN_ZUGANG.

        So erfaehrt niemand, welche Organisationen oder Teams es gibt. Ein unbekannter oder widerrufener
        Schluessel bleibt 401 wie ueberall. Eine gesperrte Organisation ergibt kein 403: Sie zeigt sich als
        Sperre jedes Mitglieds.
        """
        wer = wer_fragt(request)
        if not isinstance(wer, Schluessel) or wer.team_auskunft is None or wer.team_auskunft != team:
            raise _fehler(403, KEIN_ZUGANG)
        o = speicher.organisation(org) if _KURZNAME.fullmatch(org or "") else None
        if o is None or wer.org_id != o.id or not TEAM_KURZNAME.fullmatch(team or ""):
            raise _fehler(403, KEIN_ZUGANG)
        gefunden = speicher.team(o.id, team)
        if gefunden is None or speicher.regel(o.id, "key", wer.id).gesperrt:
            raise _fehler(403, KEIN_ZUGANG)
        return wer, o, gefunden

    def team_personen(o: Org, t: Team) -> list[Mitglied]:
        """Wer zum Team gehoert: direkte Mitglieder mit admin oder in team_mitglieder (nach Mail), danach
        die Admins der uebergeordneten Organisation, wenn sie in dieser Marke mitarbeiten.

        Die Mitglieder der uebergeordneten tragen deren org_id. Wer dort Admin und zugleich direkt Mitglied
        der Marke ist, zaehlt nur ueber die direkte Mitgliedschaft (wie bei verwalter).
        """
        zugeordnet = set(speicher.team_mitglieder(o.id, t.kurzname))
        direkt = speicher.mitglieder(o.id)
        personen = [m for m in direkt if m.admin or m.konto_kennung in zugeordnet]
        ueber = ueber_fuer(o)
        if ueber is not None:
            schon = {m.konto_kennung for m in direkt}
            personen += [m for m in speicher.mitglieder(ueber.id) if m.admin and m.konto_kennung not in schon]
        return personen

    def sperre_bild(zugang: Zugang) -> dict | None:
        if zugang.gesperrt is None:
            return None
        return {"reason": "blocked", "level": zugang.gesperrt.ebene, "message": zugang.gesperrt.meldung}

    @app.get("/v1/team/{org}/{team}")
    def team_auskunft(request: Request, org: str, team: str) -> dict:
        _, o, t = team_schluessel(request, org, team)
        ueber = ueber_fuer(o)
        kanaele_je_org: dict[str, list[Kanal]] = {}
        mitglieder = []
        for m in team_personen(o, t):
            if m.org_id == o.id:
                zugang = wirksam(kette_von(speicher, o.id, m.konto_kennung, None))
                admin = m.admin
            else:
                zugang = zugang_ueber(o, ueber, m.konto_kennung, None)  # type: ignore[arg-type]
                admin = True
            if m.org_id not in kanaele_je_org:
                kanaele_je_org[m.org_id] = speicher.kanaele(m.org_id)
            kanaele = [kanal_bild(k, True) for k in kanaele_je_org[m.org_id] if k.konto_kennung == m.konto_kennung]
            # name: die hinterlegte Mail; einen Anzeigenamen kennt der Zugangsdienst nicht.
            mitglieder.append({"konto": m.konto_kennung, "name": m.mail, "admin": admin, "kanaele": kanaele,
                               "blocked": sperre_bild(zugang)})
        return {"organization": {"id": o.id, "slug": o.kurzname},
                "team": {"kurzname": t.kurzname, "name": t.name}, "mitglieder": mitglieder}

    @app.post("/v1/team/{org}/{team}/telegram")
    def telegram_einloesen(request: Request, org: str, team: str, ein: TelegramEinloesen) -> dict:
        """Der Bot des Teams loest den Code eines Mitglieds ein; damit ist dessen Telegram-Konto verknuepft.

        Code und Kennung stehen in keinem Log und keiner Fehlermeldung. Gebremst je Telegram-Kennung
        (Raten ueber den Bot) und je Team-Schluessel (Raten mit wechselnden Kennungen).
        """
        s, o, t = team_schluessel(request, org, team)
        if not kanal_form.telegram_kennung_gueltig(ein.kennung):
            raise _fehler(422, "Ungueltige Telegram-Kennung")
        wer_tg = "telegram:" + ein.kennung
        if not bremse.erlaubt(wer_tg) or not team_schluessel_bremse.erlaubt("team-schluessel:" + s.id):
            raise _fehler(429, "Zu viele Versuche. Bitte in einigen Minuten erneut.")
        wert = kanal_form.code_normalisieren(ein.code)
        code = None
        if wert is not None:
            hash_wert = schluessel_form.hash_von(wert)
            code = speicher.kanal_code_nach_hash(o.id, hash_wert)
            ueber = ueber_fuer(o)
            if code is None and ueber is not None:
                # Die Kanaele der Admins der uebergeordneten pflegt die uebergeordnete: dort liegt ihr Code.
                code = speicher.kanal_code_nach_hash(ueber.id, hash_wert)
        # Erst die Person, dann der Zustand des Codes: Der Schluessel eines anderen Teams erfaehrt so nicht,
        # ob ein Code einer fremden Person abgelaufen oder verbraucht ist. Ein offener Code bleibt offen.
        person = None if code is None else next(
            (m for m in team_personen(o, t) if m.org_id == code.org_id and m.konto_kennung == code.konto_kennung),
            None)
        if code is None or person is None:
            raise _fehler(404, "Diesen Code gibt es nicht")
        jetzt = uhr()
        if code.verbraucht or code.gueltig_bis <= jetzt:
            raise _fehler(410, "Dieser Code gilt nicht mehr")
        try:
            verknuepft = speicher.telegram_verknuepfen(code.org_id, code.id, code.konto_kennung, ein.kennung, jetzt)
        except GibtEsSchon:
            raise _fehler(409, "Dieses Telegram-Konto ist schon einem anderen Konto zugeordnet") from None
        if not verknuepft:
            raise _fehler(410, "Dieser Code gilt nicht mehr")
        bremse.vergessen(wer_tg)
        log.info("Telegram verknuepft: org=%s team=%s konto=%s durch=schluessel:%s", o.kurzname, t.kurzname,
                 person.konto_kennung, s.id)
        return {"konto": person.konto_kennung, "name": person.mail}

    # --- Anmelden -------------------------------------------------------------------------------
    @app.post("/v1/anmelden")
    def anmelden(ein: AnmeldenEin) -> dict:
        mail = ein.mail.strip().lower()
        if not bremse.erlaubt("anmelden:" + mail):
            raise _fehler(429, "Zu viele Versuche. Bitte in einigen Minuten erneut.")
        try:
            sitzung = auth.anmelden(mail, ein.passwort)
        except AnmeldungAbgelehnt:
            raise _fehler(401, "Mail-Adresse oder Passwort stimmt nicht") from None
        bremse.vergessen("anmelden:" + mail)
        return {"access_token": sitzung.access_token, "refresh_token": sitzung.refresh_token,
                "expires_at": sitzung.expires_at}

    @app.post("/v1/erneuern")
    def erneuern(ein: ErneuernEin) -> dict:
        try:
            sitzung = auth.erneuern(ein.refresh_token)
        except AnmeldungAbgelehnt:
            raise _fehler(401, UNGUELTIG) from None
        return {"access_token": sitzung.access_token, "refresh_token": sitzung.refresh_token,
                "expires_at": sitzung.expires_at}

    @app.post("/v1/abmelden", status_code=204)
    def abmelden(request: Request) -> Response:
        auth.abmelden(bearer(request))
        return Response(status_code=204)

    @app.post("/v1/passwort", status_code=204)
    def passwort_aendern(request: Request, ein: PasswortEin) -> Response:
        konto = konto_von(request)
        if konto.mail is None:
            raise _fehler(422, "Zu dieser Anmeldung gibt es keine Mail-Adresse")
        passwort_pruefen(ein.passwort_neu)
        if not bremse.erlaubt("passwort:" + konto.kennung):
            raise _fehler(429, "Zu viele Versuche. Bitte in einigen Minuten erneut.")
        try:
            probe = auth.anmelden(konto.mail, ein.passwort_alt)
        except AnmeldungAbgelehnt:
            raise _fehler(401, "Das alte Passwort stimmt nicht") from None
        bremse.vergessen("passwort:" + konto.kennung)
        try:
            auth.passwort_setzen(konto.kennung, ein.passwort_neu)
        except AnmeldungAbgelehnt:
            raise _fehler(422, "Das neue Passwort wurde abgelehnt") from None
        finally:
            try:
                auth.abmelden(probe.access_token)   # die Probe-Anmeldung wieder schliessen
            except SupabaseNichtErreichbar:
                pass
        log.info("Passwort geaendert: konto=%s", konto.kennung)
        return Response(status_code=204)

    # --- Einladung ------------------------------------------------------------------------------
    @app.post("/v1/einladung", status_code=204)
    def einladung_einloesen(ein: EinladungEin) -> Response:
        if not schluessel_form.einladung_form_gueltig(ein.wert):
            raise _fehler(404, "Diese Einladung gibt es nicht")
        einladung = speicher.einladung_nach_hash(schluessel_form.hash_von(ein.wert))
        if einladung is None:
            raise _fehler(404, "Diese Einladung gibt es nicht")
        jetzt = uhr()
        if einladung.verbraucht or einladung.gueltig_bis <= jetzt:
            raise _fehler(410, "Diese Einladung gilt nicht mehr")
        passwort_pruefen(ein.passwort)
        # Vor dem Verbrauchen festhalten, ob das Konto schon Admin ist: Wird es waehrend des Einloesens
        # ernannt, geht der Link nach einem gescheiterten Passwort nicht wieder auf.
        admin_vorher = any(admin for _, admin in speicher.organisationen_von(einladung.konto_kennung))
        if not speicher.einladung_verbrauchen(einladung.id, jetzt):
            raise _fehler(410, "Diese Einladung gilt nicht mehr")
        # Zuerst merken, dass das Konto jetzt seinem Besitzer gehoert: Danach stellt kein Admin mehr
        # einen Link dafuer aus. Scheitert das Setzen des Passworts, bleibt das so (sichere Seite);
        # derselbe Link gilt dann weiter, ausser das Konto wurde inzwischen Admin.
        speicher.mitglied_aktivieren(einladung.konto_kennung)
        try:
            auth.passwort_setzen(einladung.konto_kennung, ein.passwort)
        except (AnmeldungAbgelehnt, SupabaseNichtErreichbar) as fehler:
            if not speicher.einladung_freigeben(einladung.id, admin_vorher):
                log.warning("Einladung bleibt verbraucht (inzwischen Admin): konto=%s", einladung.konto_kennung)
            if isinstance(fehler, SupabaseNichtErreichbar):
                raise
            raise _fehler(422, "Das Passwort wurde abgelehnt") from None
        log.info("Einladung eingeloest: konto=%s", einladung.konto_kennung)
        return Response(status_code=204)

    # --- Verwaltung: die Organisation selbst ----------------------------------------------------
    @app.patch("/v1/verwaltung/{org}")
    def organisation_einstellen(request: Request, org: str, ein: MitarbeitAendern) -> dict:
        # Ob die Mitglieder der uebergeordneten mitarbeiten, entscheidet die Marke selbst (oder der Betreiber).
        wer, o = direkter_verwalter(request, org)
        if o.art != "marke":
            raise _fehler(422, "Nur eine Marke hat die Mitarbeit der uebergeordneten Organisation")
        speicher.ueber_mitarbeit_setzen(o.id, ein.ueber_mitarbeit)
        neu = speicher.organisation(o.kurzname) or o
        log.info("Mitarbeit geaendert: org=%s an=%s durch=%s", o.kurzname, ein.ueber_mitarbeit, wer.kennung)
        return {"organization": org_bild(neu)}

    # --- Verwaltung: Firmendaten ----------------------------------------------------------------
    def firmendaten_bild(konto: Konto, o: Org) -> dict:
        # `aendern`: Der Admin der uebergeordneten sieht die Firmendaten der Marke, aendert sie aber nicht.
        f = speicher.firmendaten(o.id)
        return {"firmendaten": None if f is None else {
                    **firmendaten_oeffentlich(f), "steuernummer": f.steuernummer, "geaendert_am": int(f.geaendert_am)},
                "aendern": kann_admin_vergeben(konto, o)}

    @app.get("/v1/verwaltung/{org}/firmendaten")
    def firmendaten_ansehen(request: Request, org: str) -> dict:
        konto, o = verwalter(request, org)
        return firmendaten_bild(konto, o)

    @app.put("/v1/verwaltung/{org}/firmendaten")
    def firmendaten_setzen(request: Request, org: str, ein: FirmendatenEin) -> dict:
        # Unter welchem Namen eine Marke auftritt, entscheidet sie selbst (oder der Betreiber).
        wer, o = direkter_verwalter(request, org)
        speicher.firmendaten_setzen(o.id, ein.firma, ein.anschrift, ein.mail, ein.hinweis, ein.steuernummer,
                                    wer.kennung, uhr())
        log.info("Firmendaten geaendert: org=%s durch=%s", o.kurzname, wer.kennung)
        return firmendaten_bild(wer, o)

    # --- Verwaltung: Mitglieder -----------------------------------------------------------------
    @app.get("/v1/verwaltung/{org}/mitglieder")
    def mitglieder(request: Request, org: str) -> dict:
        _, o = verwalter(request, org)
        return {"organization": org_bild(o), "mitglieder": [mitglied_bild(o, m) for m in speicher.mitglieder(o.id)]}

    @app.post("/v1/verwaltung/{org}/mitglieder", status_code=201)
    def mitglied_anlegen(request: Request, org: str, ein: MitgliedNeu) -> dict:
        wer, o = verwalter(request, org)
        if ein.admin:
            darf_admin_vergeben(request, org)
        mail = ein.mail.strip().lower()
        if not _MAIL.fullmatch(mail):
            raise _fehler(422, "Das ist keine Mail-Adresse")
        bereiche_pruefen(ein.bereiche, bereiche_der_org(o))
        # Jeder Versuch legt ein Konto an oder verraet, dass es eins gibt: darum gebremst.
        if not einladen_bremse.erlaubt("einladen:" + wer.kennung):
            raise _fehler(429, "Zu viele Einladungen. Bitte spaeter erneut.")
        try:
            kennung = auth.konto_anlegen(mail)
        except KontoGibtEsSchon:
            # Bewusst kein Anhaengen: Wer das vorhandene Konto besitzt, ist nicht bewiesen.
            raise _fehler(409, "Zu dieser Adresse gibt es schon ein Konto. Der Betreiber kann es anhaengen.") from None
        except AnmeldungAbgelehnt:
            raise _fehler(422, "Die Mail-Adresse wurde abgelehnt") from None
        try:
            mitglied = speicher.mitglied_anlegen(o.id, kennung, mail, ein.admin, False)
            if ein.bereiche is not None:
                speicher.regel_setzen(o.id, "member", kennung, None, sorted(set(ein.bereiche)), "")
            einladung = einladung_ausstellen(o, kennung, wer)
        except Exception:
            try:
                speicher.mitglied_loeschen(o.id, kennung)
                auth.konto_loeschen(kennung)     # kein verwaistes Konto zuruecklassen
            except Exception:  # noqa: BLE001
                log.error("Aufraeumen nach gescheitertem Anlegen unvollstaendig: konto=%s", kennung)
            raise
        log.info("Mitglied angelegt: org=%s konto=%s durch=%s", o.kurzname, kennung, wer.kennung)
        return {"mitglied": mitglied_bild(o, mitglied), "einladung": einladung}

    def mitglied_oder_404(o: Org, konto: str) -> Mitglied:
        mitglied = speicher.mitglied(o.id, konto) if _KENNUNG.fullmatch(konto) else None
        if mitglied is None:
            raise _fehler(404, "Dieses Mitglied gibt es nicht")
        return mitglied

    @app.patch("/v1/verwaltung/{org}/mitglieder/{konto}")
    def mitglied_aendern(request: Request, org: str, konto: str, ein: MitgliedAendern) -> dict:
        wer, o = verwalter(request, org)
        mitglied = mitglied_oder_404(o, konto)
        gesetzt = ein.model_fields_set
        # Alles an einem Admin (Sperre, Bereiche, Meldung, Rolle) und jede Aenderung der Rolle: nur die
        # Organisation selbst. Gewoehnliche Mitglieder darf auch der Admin der uebergeordneten aendern.
        if mitglied.admin or ("admin" in gesetzt and ein.admin is not None and ein.admin != mitglied.admin):
            darf_admin_vergeben(request, org)
        bereiche_pruefen(ein.bereiche, bereiche_der_org(o))
        verliert_admin = "admin" in gesetzt and ein.admin is False and mitglied.admin
        wird_gesperrt = "gesperrt" in gesetzt and ein.gesperrt is True
        if verliert_admin or wird_gesperrt:
            letzter_admin_schuetzen(o, konto)
        if "admin" in gesetzt and ein.admin is not None:
            speicher.mitglied_admin_setzen(o.id, konto, ein.admin)
        regel_aendern(o, "member", konto, ein)
        log.info("Mitglied geaendert: org=%s konto=%s felder=%s durch=%s", o.kurzname, konto,
                 sorted(gesetzt), wer.kennung)
        return {"mitglied": mitglied_bild(o, mitglied_oder_404(o, konto))}

    @app.delete("/v1/verwaltung/{org}/mitglieder/{konto}", status_code=204)
    def mitglied_loeschen(request: Request, org: str, konto: str) -> Response:
        wer, o = verwalter(request, org)
        if mitglied_oder_404(o, konto).admin:
            darf_admin_vergeben(request, org)     # einen Admin nimmt nur die Organisation selbst heraus
        letzter_admin_schuetzen(o, konto)
        speicher.mitglied_loeschen(o.id, konto)
        log.info("Mitglied geloescht: org=%s konto=%s durch=%s", o.kurzname, konto, wer.kennung)
        return Response(status_code=204)

    @app.post("/v1/verwaltung/{org}/mitglieder/{konto}/einladung", status_code=201)
    def einladung_neu(request: Request, org: str, konto: str) -> dict:
        wer, o = verwalter(request, org)
        mitglied = mitglied_oder_404(o, konto)
        if mitglied.admin:
            darf_admin_vergeben(request, org)     # wer den Link oeffnet, uebernimmt ein Admin-Konto
        # Ein Link setzt das Passwort ohne Beweis, wem das Konto gehoert. Darum nur, solange das
        # eingeladene Mitglied sein Passwort noch nie selbst gesetzt hat, und nie fuer ein Konto, das
        # der Betreiber angehaengt hat, das noch woanders Mitglied ist oder das selbst Betreiber ist.
        if (mitglied.aktiviert or konto.lower() in einstellungen.betreiber
                or len(speicher.organisationen_von(konto)) != 1):
            raise _fehler(409, "Dieses Konto hat sein Passwort schon. Einen neuen Link stellt nur der Betreiber aus.")
        einladung = einladung_ausstellen(o, konto, wer)
        log.info("Einladung ausgestellt: org=%s konto=%s durch=%s", o.kurzname, konto, wer.kennung)
        return {"einladung": einladung}

    # --- Verwaltung: Schluessel -----------------------------------------------------------------
    @app.get("/v1/verwaltung/{org}/schluessel")
    def schluessel_liste(request: Request, org: str) -> dict:
        _, o = verwalter(request, org)
        return {"schluessel": [schluessel_bild(o, s) for s in speicher.schluessel_liste(o.id)]}

    @app.post("/v1/verwaltung/{org}/schluessel", status_code=201)
    def schluessel_anlegen(request: Request, org: str, ein: SchluesselNeu) -> dict:
        wer, o = verwalter(request, org)
        if ein.team_auskunft is not None:
            return team_schluessel_anlegen(request, wer, o, ein)
        if ein.konto is not None:
            if not _KENNUNG.fullmatch(ein.konto) or speicher.mitglied(o.id, ein.konto) is None:
                raise _fehler(422, "Dieses Mitglied gibt es nicht")
            schluessel_eines_admins_pruefen(request, o, ein.konto)
        bereiche_pruefen(ein.bereiche, bereiche_der_org(o))
        name = name_von(ein.name)
        klartext, hash_wert = schluessel_form.erzeugen(vorsatz)
        neu = speicher.schluessel_anlegen(o.id, name, hash_wert, ein.konto)
        if ein.bereiche is not None:
            speicher.regel_setzen(o.id, "key", neu.id, None, sorted(set(ein.bereiche)), "")
        log.info("Schluessel angelegt: org=%s id=%s durch=%s", o.kurzname, neu.id, wer.kennung)
        return {"schluessel": schluessel_bild(o, neu), "klartext": klartext}

    def team_schluessel_anlegen(request: Request, wer: Konto, o: Org, ein: SchluesselNeu) -> dict:
        """Schluessel mit dem Recht team_auskunft fuer genau ein Team: ohne Mitglied, ohne Bereiche.

        Nur ueber darf_admin_vergeben, denn die Team-Liste nennt Nummern der Admins. Die Regel mit leeren
        Bereichen ist die zweite Sicherung: /v1/zugang lehnt einen Team-Schluessel schon vorher mit 403 ab.
        """
        darf_admin_vergeben(request, o.kurzname)
        kurzname = ein.team_auskunft or ""
        if not TEAM_KURZNAME.fullmatch(kurzname) or speicher.team(o.id, kurzname) is None:
            raise _fehler(422, "Dieses Team gibt es nicht")
        if ein.konto is not None:
            raise _fehler(422, "Ein Team-Schluessel gehoert keinem Mitglied")
        if "bereiche" in ein.model_fields_set:
            raise _fehler(422, KEINE_BEREICHE)
        name = name_von(ein.name)
        klartext, hash_wert = schluessel_form.erzeugen(vorsatz)
        neu = speicher.schluessel_anlegen(o.id, name, hash_wert, None, kurzname)
        try:
            speicher.regel_setzen(o.id, "key", neu.id, None, [], "")
        except Exception:
            speicher.schluessel_widerrufen(o.id, neu.id)     # kein Team-Schluessel ohne seine leere Regel
            raise
        log.info("Team-Schluessel angelegt: org=%s team=%s id=%s durch=%s", o.kurzname, kurzname, neu.id,
                 wer.kennung)
        return {"schluessel": schluessel_bild(o, neu), "klartext": klartext}

    def schluessel_eines_admins_pruefen(request: Request, o: Org, konto_kennung: str | None) -> None:
        """Ein Schluessel, der an einen Admin gebunden ist (oder wuerde), gehoert zur Organisation selbst.

        Anlegen (der Klartext wuerde ausgegeben), Sperren, Bereiche und Widerrufen dann nur ueber
        darf_admin_vergeben. Freie Schluessel und die gewoehnlicher Mitglieder verwaltet jeder Verwalter.
        """
        mitglied = speicher.mitglied(o.id, konto_kennung) if konto_kennung is not None else None
        if mitglied is not None and mitglied.admin:
            darf_admin_vergeben(request, o.kurzname)

    def schluessel_oder_404(o: Org, schluessel_id: str) -> Schluessel:
        gefunden = speicher.schluessel_nach_id(o.id, schluessel_id) if _KENNUNG.fullmatch(schluessel_id) else None
        if gefunden is None:
            raise _fehler(404, "Diesen Schluessel gibt es nicht")
        return gefunden

    @app.patch("/v1/verwaltung/{org}/schluessel/{schluessel_id}")
    def schluessel_aendern(request: Request, org: str, schluessel_id: str, ein: SchluesselAendern) -> dict:
        wer, o = verwalter(request, org)
        gefunden = schluessel_oder_404(o, schluessel_id)
        schluessel_eines_admins_pruefen(request, o, gefunden.konto_kennung)
        if gefunden.team_auskunft is not None:
            darf_admin_vergeben(request, org)
            if "bereiche" in ein.model_fields_set:
                raise _fehler(422, KEINE_BEREICHE)
        bereiche_pruefen(ein.bereiche, bereiche_der_org(o))
        regel_aendern(o, "key", gefunden.id, ein)
        log.info("Schluessel geaendert: org=%s id=%s durch=%s", o.kurzname, gefunden.id, wer.kennung)
        return {"schluessel": schluessel_bild(o, gefunden)}

    @app.delete("/v1/verwaltung/{org}/schluessel/{schluessel_id}", status_code=204)
    def schluessel_widerrufen(request: Request, org: str, schluessel_id: str) -> Response:
        wer, o = verwalter(request, org)
        gefunden = schluessel_oder_404(o, schluessel_id)
        schluessel_eines_admins_pruefen(request, o, gefunden.konto_kennung)
        if gefunden.team_auskunft is not None:
            darf_admin_vergeben(request, org)
        speicher.schluessel_widerrufen(o.id, gefunden.id)
        log.info("Schluessel widerrufen: org=%s id=%s durch=%s", o.kurzname, gefunden.id, wer.kennung)
        return Response(status_code=204)

    # --- Verwaltung: Teams ----------------------------------------------------------------------
    def team_oder_404(o: Org, kurzname: str) -> Team:
        team = speicher.team(o.id, kurzname) if TEAM_KURZNAME.fullmatch(kurzname or "") else None
        if team is None:
            raise _fehler(404, "Dieses Team gibt es nicht")
        return team

    def team_bild(o: Org, t: Team) -> dict:
        # `mitglieder`: nur die zugeordneten, Admins stehen ohnehin in jedem Team. `personen`: so viele, wie die
        # Team-Liste nennt, samt den Admins der uebergeordneten bei Mitarbeit (die die Seite nicht kennt).
        return {"kurzname": t.kurzname, "name": t.name, "mitglieder": speicher.team_mitglieder(o.id, t.kurzname),
                "personen": len(team_personen(o, t))}

    def kanal_bild(k: Kanal, mit_kennung: bool) -> dict:
        return {"kanal": k.kanal, "kennung": k.kennung if mit_kennung else None, "bestaetigt_am": int(k.bestaetigt_am)}

    @app.get("/v1/verwaltung/{org}/teams")
    def teams(request: Request, org: str) -> dict:
        _, o = verwalter(request, org)
        # Die Telegram-Kennung braucht der Admin nicht: Sie steht hier nie, nur ob und seit wann verknuepft.
        return {"teams": [team_bild(o, t) for t in speicher.teams(o.id)],
                "kanaele": [{"konto": k.konto_kennung, **kanal_bild(k, k.kanal == "whatsapp")}
                            for k in speicher.kanaele(o.id)]}

    @app.post("/v1/verwaltung/{org}/teams", status_code=201)
    def team_anlegen(request: Request, org: str, ein: TeamNeu) -> dict:
        wer, o = verwalter(request, org)
        if not TEAM_KURZNAME.fullmatch(ein.kurzname):
            raise _fehler(422, "Ungueltiger Kurzname")
        name = name_von(ein.name)
        try:
            team = speicher.team_anlegen(o.id, ein.kurzname, name)
        except KurznameUngueltig:
            raise _fehler(422, "Ungueltiger Kurzname") from None
        except GibtEsSchon:
            raise _fehler(409, "Dieses Team gibt es schon") from None
        log.info("Team angelegt: org=%s team=%s durch=%s", o.kurzname, team.kurzname, wer.kennung)
        return {"team": team_bild(o, team)}

    @app.patch("/v1/verwaltung/{org}/teams/{team}")
    def team_umbenennen(request: Request, org: str, team: str, ein: TeamAendern) -> dict:
        wer, o = verwalter(request, org)
        gefunden = team_oder_404(o, team)
        speicher.team_umbenennen(o.id, gefunden.kurzname, name_von(ein.name))
        log.info("Team umbenannt: org=%s team=%s durch=%s", o.kurzname, gefunden.kurzname, wer.kennung)
        return {"team": team_bild(o, team_oder_404(o, gefunden.kurzname))}

    @app.delete("/v1/verwaltung/{org}/teams/{team}", status_code=204)
    def team_loeschen(request: Request, org: str, team: str) -> Response:
        # Das Loeschen nimmt die Team-Schluessel mit, und die gehoeren zur Organisation selbst.
        wer, o = verwalter(request, org)
        darf_admin_vergeben(request, org)
        gefunden = team_oder_404(o, team)
        speicher.team_loeschen(o.id, gefunden.kurzname)
        log.info("Team geloescht: org=%s team=%s durch=%s", o.kurzname, gefunden.kurzname, wer.kennung)
        return Response(status_code=204)

    def team_mitglied_pruefen(request: Request, org: str, team: str, konto: str) -> tuple[Konto, Org, Team, Mitglied]:
        """Verwalter, Team und Mitglied; ein Admin wird nur von der Organisation selbst zugeordnet."""
        wer, o = verwalter(request, org)
        gefunden = team_oder_404(o, team)
        mitglied = mitglied_oder_404(o, konto)
        if mitglied.admin:
            darf_admin_vergeben(request, org)
        return wer, o, gefunden, mitglied

    @app.put("/v1/verwaltung/{org}/teams/{team}/mitglieder/{konto}", status_code=204)
    def team_mitglied_setzen(request: Request, org: str, team: str, konto: str) -> Response:
        wer, o, gefunden, mitglied = team_mitglied_pruefen(request, org, team, konto)
        speicher.team_mitglied_setzen(o.id, gefunden.kurzname, mitglied.konto_kennung)
        log.info("Team-Mitglied gesetzt: org=%s team=%s konto=%s durch=%s", o.kurzname, gefunden.kurzname,
                 mitglied.konto_kennung, wer.kennung)
        return Response(status_code=204)

    @app.delete("/v1/verwaltung/{org}/teams/{team}/mitglieder/{konto}", status_code=204)
    def team_mitglied_entfernen(request: Request, org: str, team: str, konto: str) -> Response:
        wer, o, gefunden, mitglied = team_mitglied_pruefen(request, org, team, konto)
        speicher.team_mitglied_entfernen(o.id, gefunden.kurzname, mitglied.konto_kennung)
        log.info("Team-Mitglied entfernt: org=%s team=%s konto=%s durch=%s", o.kurzname, gefunden.kurzname,
                 mitglied.konto_kennung, wer.kennung)
        return Response(status_code=204)

    # --- Verwaltung: Kanaele --------------------------------------------------------------------
    # Nummern, Telegram-Kennungen und Codes stehen nie im Log und nie in einer Fehlermeldung.
    def kanal_mitglied(request: Request, org: str, konto: str) -> tuple[Konto, Org, Mitglied]:
        """Verwalter und Mitglied; die Kanaele eines Admins pflegt nur die Organisation selbst."""
        wer, o = verwalter(request, org)
        mitglied = mitglied_oder_404(o, konto)
        if mitglied.admin:
            darf_admin_vergeben(request, org)
        return wer, o, mitglied

    @app.put("/v1/verwaltung/{org}/mitglieder/{konto}/kanaele/whatsapp")
    def whatsapp_eintragen(request: Request, org: str, konto: str, ein: WhatsappEin) -> dict:
        wer, o, mitglied = kanal_mitglied(request, org, konto)
        try:
            nummer = kanal_form.nummer_normalisieren(ein.nummer)
        except kanal_form.NummerUngueltig:
            raise _fehler(422, "Das ist keine Telefonnummer in internationaler Schreibweise (+49...)") from None
        jetzt = uhr()
        try:
            speicher.kanal_setzen(o.id, mitglied.konto_kennung, "whatsapp", nummer, jetzt)
        except GibtEsSchon:
            raise _fehler(409, "Diese Nummer ist schon einem anderen Konto zugeordnet") from None
        log.info("Kanal eingetragen: org=%s konto=%s kanal=%s durch=%s", o.kurzname, mitglied.konto_kennung,
                 "whatsapp", wer.kennung)
        return {"kanal": kanal_bild(Kanal(o.id, mitglied.konto_kennung, "whatsapp", nummer, jetzt), True)}

    @app.delete("/v1/verwaltung/{org}/mitglieder/{konto}/kanaele/{kanal}", status_code=204)
    def kanal_entfernen(request: Request, org: str, konto: str, kanal: str) -> Response:
        wer, o, mitglied = kanal_mitglied(request, org, konto)
        if kanal not in kanal_form.KANAELE:
            raise _fehler(404, "Diesen Kanal gibt es nicht")
        speicher.kanal_entfernen(o.id, mitglied.konto_kennung, kanal)
        log.info("Kanal entfernt: org=%s konto=%s kanal=%s durch=%s", o.kurzname, mitglied.konto_kennung, kanal,
                 wer.kennung)
        return Response(status_code=204)

    @app.post("/v1/verwaltung/{org}/mitglieder/{konto}/kanaele/telegram/code", status_code=201)
    def telegram_code(request: Request, org: str, konto: str) -> dict:
        # Eine Telegram-Kennung traegt niemand von Hand ein: Das Mitglied schickt diesen Code an den Bot.
        wer, o, mitglied = kanal_mitglied(request, org, konto)
        code, hash_wert = kanal_form.code_erzeugen()
        jetzt = uhr()
        bis = jetzt + kanal_form.CODE_GILT_SEKUNDEN
        speicher.kanal_code_anlegen(o.id, mitglied.konto_kennung, hash_wert, bis, jetzt)
        log.info("Telegram-Code ausgestellt: org=%s konto=%s durch=%s", o.kurzname, mitglied.konto_kennung,
                 wer.kennung)
        return {"code": code, "gueltig_bis": int(bis)}

    # --- Verwaltung: Custom Spaces in den Bereichen einer Marke ---------------------------------
    def custom_bereich_pruefen(request: Request, kurzname: str, kennung: str) -> tuple[str, Org]:
        """Wer fragt, welche Marke, welche Kennung. Liefert (wer fuer das Log, Marke).

        401 ohne gueltige Anmeldung; 403 ohne Recht; 422 fuer eine Kennung, die keine Custom-Space-Kennung ist.
        Recht hat ein Verwalter der Marke oder ein Schluessel aus ZUGANG_CUSTOM_SCHLUESSEL, dessen Kette in
        seiner eigenen Organisation nicht gesperrt ist. Eine unbekannte Marke oder die uebergeordnete
        Organisation (deren Bereiche sind die eingebauten) ergibt 404 nur fuer die, die jede Marke aendern
        duerfen (Betreiber, Custom-Schluessel). Alle anderen bekommen 403 wie bei einer fremden Marke: So
        erfaehrt niemand, welche Kurznamen es gibt.
        """
        wer = wer_fragt(request)
        gefunden = speicher.organisation(kurzname) if MARKE_KURZNAME.fullmatch(kurzname or "") else None
        org = gefunden if gefunden is not None and gefunden.art == "marke" else None
        if isinstance(wer, Schluessel):
            jede_marke = (wer.id.lower() in einstellungen.custom_schluessel
                          and wirksam(kette_von(speicher, wer.org_id, wer.konto_kennung, wer.id)).gesperrt is None)
            durch = "schluessel:" + wer.id
        else:
            jede_marke = ist_betreiber(wer)
            durch = wer.kennung
        if org is None:
            raise _fehler(404, "Diese Marke gibt es nicht") if jede_marke else _fehler(403, KEIN_ZUGANG)
        if not jede_marke and (isinstance(wer, Schluessel) or not ist_verwalter(wer, org)):
            raise _fehler(403, KEIN_ZUGANG)
        if len(kennung) > CUSTOM_KENNUNG_MAX or not _CUSTOM_KENNUNG.fullmatch(kennung) or not bereich_gueltig(kennung):
            raise _fehler(422, "Das ist keine Kennung eines Custom Space")
        return durch, org

    def custom_bereich_antwort(bereiche: list[str] | None) -> dict:
        # null nur nach dem Entfernen: Die Marke hatte keine Bereichsliste (also keine Bereiche) und hat weiter keine.
        return {"bereiche": sorted(bereiche) if bereiche is not None else None}

    @app.post("/v1/verwaltung/{org}/bereiche/{kennung}")
    def custom_bereich_aufnehmen(request: Request, org: str, kennung: str) -> dict:
        durch, o = custom_bereich_pruefen(request, org, kennung)
        bereiche = speicher.org_bereich_aufnehmen(o.id, kennung)
        log.info("Bereich eingetragen: org=%s bereich=%s durch=%s", o.kurzname, kennung, durch)
        return custom_bereich_antwort(bereiche)

    @app.delete("/v1/verwaltung/{org}/bereiche/{kennung}")
    def custom_bereich_entfernen(request: Request, org: str, kennung: str) -> dict:
        durch, o = custom_bereich_pruefen(request, org, kennung)
        bereiche = speicher.org_bereich_entfernen(o.id, kennung)
        log.info("Bereich ausgetragen: org=%s bereich=%s durch=%s", o.kurzname, kennung, durch)
        return custom_bereich_antwort(bereiche)

    # --- Uebergeordnete Organisation: Marken anlegen ---------------------------------------------
    @app.post("/v1/ueber/marken", status_code=201)
    def marke_anlegen(request: Request, ein: MarkeNeu) -> dict:
        """Neue Marke ohne Mitglieder, mit den Bereichen der uebergeordneten. Betreiber oder deren Admin."""
        konto = konto_von(request)
        ueber = speicher.ueber_organisation()
        if not ist_betreiber(konto):
            if ueber is None or not aktiver_admin(ueber, speicher.mitglied(ueber.id, konto.kennung)):
                raise _fehler(403, KEIN_ZUGANG)
        if ueber is None:
            raise _fehler(409, "Es gibt keine uebergeordnete Organisation")
        bereiche = bereiche_der_org(ueber)
        if not bereiche:
            # Die Marke waere leer, und Einschraenkungen der uebergeordneten griffen in ihr nicht.
            raise _fehler(409, "Die uebergeordnete Organisation hat keine Bereiche")
        if not MARKE_KURZNAME.fullmatch(ein.kurzname):
            raise _fehler(422, "Ungueltiger Kurzname")
        name = name_von(ein.name)
        try:
            org = speicher.organisation_anlegen(ein.kurzname, name, "marke")
        except KurznameUngueltig:
            raise _fehler(422, "Ungueltiger Kurzname") from None
        except GibtEsSchon:
            raise _fehler(409, "Diesen Kurznamen gibt es schon") from None
        try:
            speicher.regel_setzen(org.id, "organization", org.id, None, sorted(bereiche), "")
        except Exception:
            speicher.organisation_loeschen(org.id)    # keine Marke ohne ihre Regel zuruecklassen
            raise
        log.info("Marke angelegt: org=%s durch=%s", org.kurzname, konto.kennung)
        return {"organization": org_bild(org)}

    # --- Betrieb: Organisationen ----------------------------------------------------------------
    @app.get("/v1/betrieb/organisationen")
    def organisationen(request: Request) -> dict:
        betreiber(request)
        return {"organizations": [org_bild(o) for o in speicher.organisationen()]}

    @app.post("/v1/betrieb/organisationen", status_code=201)
    def organisation_anlegen(request: Request, ein: OrgNeu) -> dict:
        wer = betreiber(request)
        # Hier entsteht eine Marke (art 'marke'): deren Kurzname ist strenger als der allgemeine.
        if not MARKE_KURZNAME.fullmatch(ein.kurzname):
            raise _fehler(422, "Ungueltiger Kurzname")
        bereiche_pruefen(ein.bereiche, None)
        name = name_von(ein.name)
        try:
            org = speicher.organisation_anlegen(ein.kurzname, name)
        except KurznameUngueltig:
            raise _fehler(422, "Ungueltiger Kurzname") from None
        except GibtEsSchon:
            raise _fehler(409, "Diesen Kurznamen gibt es schon") from None
        speicher.regel_setzen(org.id, "organization", org.id, None, sorted(set(ein.bereiche)), "")
        log.info("Organisation angelegt: org=%s durch=%s", org.kurzname, wer.kennung)
        return {"organization": org_bild(org)}

    @app.put("/v1/betrieb/organisationen/{org}")
    def organisation_aendern(request: Request, org: str, ein: OrgAendern) -> dict:
        wer = betreiber(request)
        o = speicher.organisation(org) if _KURZNAME.fullmatch(org) else None
        if o is None:
            raise _fehler(404, "Diese Organisation gibt es nicht")
        bereiche_pruefen(ein.bereiche, None)
        if "bereiche" in ein.model_fields_set and ein.bereiche is None:
            raise _fehler(422, "Die Bereiche einer Organisation sind eine Liste")
        regel_aendern(o, "organization", o.id, ein)
        log.info("Organisation geaendert: org=%s felder=%s durch=%s", o.kurzname,
                 sorted(ein.model_fields_set), wer.kennung)
        return {"organization": org_bild(o)}

    # --- Seiten ---------------------------------------------------------------------------------
    def seite(name: str, art: str) -> FileResponse:
        return FileResponse(WEB / name, media_type=art)

    @app.get("/verwaltung")
    def seite_verwaltung() -> FileResponse:
        return seite("verwaltung.html", "text/html; charset=utf-8")

    @app.get("/einladung")
    def seite_einladung() -> FileResponse:
        return seite("einladung.html", "text/html; charset=utf-8")

    @app.get("/web/{datei}")
    def seite_datei(datei: str) -> FileResponse:
        arten = {"verwaltung.js": "text/javascript; charset=utf-8", "einladung.js": "text/javascript; charset=utf-8",
                 "stil.css": "text/css; charset=utf-8"}
        if datei not in arten:
            raise _fehler(404, "Nicht gefunden")
        return seite(datei, arten[datei])

    return app


def main() -> None:
    import os

    import httpx
    import uvicorn
    from psycopg_pool import ConnectionPool

    from spaces.zugang.speicher import PgSpeicher

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    einstellungen = Einstellungen.aus_umgebung(os.environ)
    pool = ConnectionPool(einstellungen.dsn, min_size=1, max_size=4, open=True)
    auth = SupabaseAuth(einstellungen.supabase_url, einstellungen.supabase_schluessel, httpx.Client())
    pruefer = Pruefer(einstellungen.aussteller, einstellungen.zielgruppe, auth.schluessel_holen)
    app = app_bauen(PgSpeicher(pool), pruefer, auth, einstellungen)
    # Kein Zugriffs-Log: Es wuerde Pfade und Abfragen mitschreiben; die eigenen Log-Zeilen reichen.
    uvicorn.run(app, host=einstellungen.host, port=einstellungen.port, access_log=False)


if __name__ == "__main__":
    main()
