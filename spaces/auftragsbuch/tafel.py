"""Auftraege-Tafel (A1) und Projekte von Hand (A2): eigene HTTP-Wege im Dienst des Auftragsbuchs.

Fuer die App (Reiter "Aufträge"), nicht fuer Agenten: Die Wege haengen nicht am MCP, sie haben einen
eigenen Bearer-Schluessel (AUFTRAGSBUCH_TAFEL_SCHLUESSEL_HASH_FILE) und rufen nur die Funktionen der Rolle
`auftraege_tafel` auf (Migration 103): `auftrag.tafel`, `auftrag.k1_tafel`, `auftrag.hand_projekt_anlegen`,
`auftrag.hand_aufgabe_anlegen`, `auftrag.hand_stand`. Nichts hier gibt frei, sendet oder vergibt Arbeit an
einen Agenten; Zeilen von Hand liegen bei von = an = 'hand'.

    GET  /tafel?tage=30          -> {"laden", "auftraege": [...], "k1": [...]}
    POST /tafel/projekt          {"titel", "ziel", "frist": "JJJJ-MM-TT", "kontakt"} -> {"id"}
    POST /tafel/aufgabe          {"eltern", "titel", "bereich", "frist"}            -> {"id"}
    POST /tafel/stand            {"id", "von", "nach"}                               -> {"geaendert"}

Laden und Mandant kommen aus der Konfiguration des Dienstes, nie vom Aufrufer. Fehler gehen als
{"fehler": <fester Text>} zurueck; je Aufruf eine INFO-Zeile mit Weg, Ergebnis und Dauer, nie Inhalte.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

import anyio
import psycopg.errors
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from spaces.auftragsbuch.db import Abgelehnt

log = logging.getLogger("auftragsbuch")

# Die festen Ablehnungstexte aus spaces/marketing/db/103_auftragsbuch_tafel_projekte.sql (RAISE EXCEPTION).
# test_migration_103 haelt diese Liste und die SQL-Datei im Gleichstand.
ABLEHNUNGSTEXTE = (
    "Auftrag braucht Laden und Mandant",
    "Titel fehlt oder ist laenger als 120 Zeichen",
    "Ziel ist laenger als 1000 Zeichen",
    "Kontakt ist laenger als 200 Zeichen",
    "Frist ausserhalb heute bis 365 Tage",
    "Unbekannter Bereich",
    "Unbekanntes oder abgeschlossenes Projekt",
    "Tiefe ueberschritten: Folgeauftraege gehen hoechstens zwei Ebenen tief",
    "Tagesgrenze erreicht: hoechstens 50 Auftraege von Hand pro Tag",
)
BEREICHE = ("sales", "marketing", "brain")
STAENDE_HAND = ("offen", "in_arbeit", "fertig", "abgebrochen")
TAGE_VORGABE = 30
ERGEBNIS_MAX = 600
EINGABE_MAX = 1000
VERLAUF_MAX = 30

_SCHLUESSEL_UNGUELTIG = "Schlüssel fehlt oder ist ungültig"
_HOST_UNGUELTIG = "Host nicht erlaubt"
_EINGABE_UNGUELTIG = "Eingabe ungueltig"
_INTERN = "interner Fehler"
_HASH = re.compile(r"[0-9a-f]{64}")


class EingabeFehler(ValueError):
    """Die Anfrage passt nicht (fester Text ohne Wert)."""


class TafelBuch(Protocol):
    def lesen(self, tage: int) -> dict: ...

    def projekt_anlegen(self, titel: str, ziel: str, frist: date, kontakt: str | None) -> str: ...

    def aufgabe_anlegen(self, eltern: str, titel: str, bereich: str | None, frist: date | None) -> str: ...

    def stand(self, auftrag_id: str, von: str, nach: str) -> bool: ...


# --- Zeilen fuer die Anzeige ---------------------------------------------------------


def _json_kurz(wert: Any, grenze: int) -> str:
    if wert in (None, {}, [], ""):
        return ""
    text = wert if isinstance(wert, str) else json.dumps(wert, ensure_ascii=False, default=str)
    return text if len(text) <= grenze else text[: grenze - 1] + "…"


def zeile_fuer_anzeige(zeile: dict) -> dict:
    """Kuerzt Ergebnis, Eingabe und Verlauf; laesst den Rest der Zeile wie aus `auftrag.tafel`."""
    aus = dict(zeile)
    aus["ergebnis"] = _json_kurz(zeile.get("ergebnis"), ERGEBNIS_MAX)
    eingabe = zeile.get("eingabe")
    if isinstance(eingabe, dict) and len(json.dumps(eingabe, ensure_ascii=False, default=str)) > EINGABE_MAX:
        eingabe = {k: eingabe[k] for k in ("titel", "bereich") if k in eingabe} | {"gekuerzt": True}
    aus["eingabe"] = eingabe if isinstance(eingabe, dict) else {}
    verlauf = zeile.get("verlauf")
    aus["verlauf"] = [v for v in verlauf if isinstance(v, dict)][-VERLAUF_MAX:] if isinstance(verlauf, list) else []
    return aus


class PgTafel:
    """`TafelBuch` ueber einen `psycopg_pool.ConnectionPool`; immer mit Abfrage-Parametern."""

    def __init__(self, pool: Any, laden: str, mandant: str) -> None:
        self._pool = pool
        self._laden = laden
        self._mandant = mandant

    def _eins(self, sql: str, werte: tuple) -> Any:
        try:
            with self._pool.connection() as conn:
                zeile = conn.execute(sql, werte).fetchone()
        except psycopg.errors.RaiseException as e:
            text = e.diag.message_primary
            if text in ABLEHNUNGSTEXTE:
                raise Abgelehnt(text) from None
            raise
        return zeile[0] if zeile else None

    def lesen(self, tage: int) -> dict:
        with self._pool.connection() as conn:
            auftraege = [z[0] for z in conn.execute("select auftrag.tafel(%s::int)", (tage,)).fetchall()]
            k1 = [z[0] for z in conn.execute("select auftrag.k1_tafel(%s::int)", (tage,)).fetchall()]
        return {"laden": self._laden,
                "auftraege": [zeile_fuer_anzeige(z) for z in auftraege if isinstance(z, dict)],
                "k1": [z for z in k1 if isinstance(z, dict)]}

    def projekt_anlegen(self, titel: str, ziel: str, frist: date, kontakt: str | None) -> str:
        return str(self._eins(
            "select auftrag.hand_projekt_anlegen(%s::text, %s::text, %s::text, %s::text, %s::date, %s::text)",
            (self._laden, self._mandant, titel, ziel, frist, kontakt)))

    def aufgabe_anlegen(self, eltern: str, titel: str, bereich: str | None, frist: date | None) -> str:
        return str(self._eins("select auftrag.hand_aufgabe_anlegen(%s::uuid, %s::text, %s::text, %s::date)",
                              (eltern, titel, bereich, frist)))

    def stand(self, auftrag_id: str, von: str, nach: str) -> bool:
        return bool(self._eins("select auftrag.hand_stand(%s::uuid, %s::text, %s::text)", (auftrag_id, von, nach)))


# --- Eingaben pruefen ----------------------------------------------------------------


def _text(daten: dict, name: str, grenze: int, pflicht: bool) -> str | None:
    wert = daten.get(name)
    if wert is None:
        wert = ""
    if not isinstance(wert, str):
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    wert = wert.strip()
    if pflicht and not wert:
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    if len(wert) > grenze:
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    return wert or None


def _datum(daten: dict, name: str, pflicht: bool) -> date | None:
    wert = daten.get(name)
    if wert in (None, "") and not pflicht:
        return None
    if not isinstance(wert, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", wert):
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    try:
        return date.fromisoformat(wert)
    except ValueError:
        raise EingabeFehler(_EINGABE_UNGUELTIG) from None


def _kennung(daten: dict, name: str) -> str:
    wert = daten.get(name)
    if not isinstance(wert, str):
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    try:
        return str(uuid.UUID(wert))
    except ValueError:
        raise EingabeFehler(_EINGABE_UNGUELTIG) from None


def projekt_eingabe(daten: dict) -> tuple[str, str, date, str | None]:
    frist = _datum(daten, "frist", True)
    if frist is None:
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    return (_text(daten, "titel", 120, True) or "", _text(daten, "ziel", 1000, False) or "",
            frist, _text(daten, "kontakt", 200, False))


def aufgabe_eingabe(daten: dict) -> tuple[str, str, str | None, date | None]:
    bereich = _text(daten, "bereich", 20, False)
    if bereich is not None and bereich not in BEREICHE:
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    return (_kennung(daten, "eltern"), _text(daten, "titel", 120, True) or "", bereich,
            _datum(daten, "frist", False))


def stand_eingabe(daten: dict) -> tuple[str, str, str]:
    von, nach = daten.get("von"), daten.get("nach")
    if von not in STAENDE_HAND or nach not in STAENDE_HAND:
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    return _kennung(daten, "id"), von, nach


def tage_aus(wert: str | None) -> int:
    if not wert:
        return TAGE_VORGABE
    if not re.fullmatch(r"\d{1,3}", wert):
        raise EingabeFehler(_EINGABE_UNGUELTIG)
    return min(max(int(wert), 1), 365)


# --- HTTP ----------------------------------------------------------------------------


def _host_erlaubt(host: str, erlaubt: Sequence[str]) -> bool:
    host = host.strip().lower()
    for muster in erlaubt:
        if muster.endswith(":*"):
            name = muster[:-2]
            if host == name or (host.startswith(name + ":") and host[len(name) + 1:].isdigit()):
                return True
        elif host == muster:
            return True
    return False


def routen(tafel: TafelBuch, schluessel_hash: str, erlaubte_hosts: Sequence[str]) -> list[Route]:
    """Die vier Wege; `schluessel_hash` ist der sha256-Hex des eigenen Bearer-Schluessels der Tafel."""
    soll_hash = schluessel_hash.strip().lower()
    if _HASH.fullmatch(soll_hash) is None:
        raise ValueError("Schluesselhash der Tafel ungueltig")
    soll = soll_hash.encode("ascii")

    def schluessel_gueltig(kopf: str | None) -> bool:
        teile = (kopf or "").strip().split(None, 1)
        if len(teile) != 2 or teile[0].lower() != "bearer" or not teile[1].strip():
            return False
        ist = hashlib.sha256(teile[1].strip().encode("utf-8")).hexdigest().encode("ascii")
        return hmac.compare_digest(ist, soll)

    def weg(name: str, arbeit: Any, lesend: bool) -> Any:
        async def endpunkt(anfrage: Request) -> JSONResponse:
            start = time.perf_counter()
            status, antwort, ergebnis = 200, {}, "ok"
            if not _host_erlaubt(anfrage.headers.get("host", ""), erlaubte_hosts):
                status, antwort, ergebnis = 421, {"fehler": _HOST_UNGUELTIG}, "host"
            elif not schluessel_gueltig(anfrage.headers.get("authorization")):
                status, antwort, ergebnis = 401, {"fehler": _SCHLUESSEL_UNGUELTIG}, "schluessel"
            else:
                try:
                    if lesend:
                        eingabe: Any = anfrage.query_params.get("tage")
                    else:
                        roh = await anfrage.body()
                        if len(roh) > 8192:
                            raise EingabeFehler(_EINGABE_UNGUELTIG)
                        try:
                            eingabe = json.loads(roh or b"{}")
                        except ValueError:
                            raise EingabeFehler(_EINGABE_UNGUELTIG) from None
                        if not isinstance(eingabe, dict):
                            raise EingabeFehler(_EINGABE_UNGUELTIG)
                    antwort = await anyio.to_thread.run_sync(arbeit, eingabe)
                except EingabeFehler as e:
                    status, antwort, ergebnis = 400, {"fehler": str(e)}, "eingabe"
                except Abgelehnt as e:
                    status, antwort, ergebnis = 400, {"fehler": str(e)}, "abgelehnt"
                except Exception as e:  # noqa: BLE001 - nie Inhalt, nur der Typname ins Log
                    status, antwort, ergebnis = 500, {"fehler": _INTERN}, f"intern fehlertyp={type(e).__name__}"
            log.info("tafel=%s ergebnis=%s dauer_ms=%d", name, ergebnis, int((time.perf_counter() - start) * 1000))
            kopf = {"WWW-Authenticate": 'Bearer realm="auftraege-tafel"'} if status == 401 else None
            return JSONResponse(antwort, status_code=status, headers=kopf)
        return endpunkt

    def lesen(tage: str | None) -> dict:
        return json.loads(json.dumps(tafel.lesen(tage_aus(tage)), ensure_ascii=False, default=str))

    def projekt(daten: dict) -> dict:
        return {"id": tafel.projekt_anlegen(*projekt_eingabe(daten))}

    def aufgabe(daten: dict) -> dict:
        return {"id": tafel.aufgabe_anlegen(*aufgabe_eingabe(daten))}

    def stand(daten: dict) -> dict:
        return {"geaendert": tafel.stand(*stand_eingabe(daten))}

    return [
        Route("/tafel", weg("lesen", lesen, True), methods=["GET"]),
        Route("/tafel/projekt", weg("projekt", projekt, False), methods=["POST"]),
        Route("/tafel/aufgabe", weg("aufgabe", aufgabe, False), methods=["POST"]),
        Route("/tafel/stand", weg("stand", stand, False), methods=["POST"]),
    ]
