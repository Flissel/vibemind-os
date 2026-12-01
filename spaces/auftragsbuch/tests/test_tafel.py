"""Wege der Auftraege-Tafel (A1/A2) ueber den echten HTTP-Weg des Dienstes (Starlette-TestClient)."""
from __future__ import annotations

import hashlib
import io
import logging
import uuid
from datetime import date
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from spaces.auftragsbuch import mcp_server, tafel
from spaces.auftragsbuch.db import Abgelehnt
from spaces.auftragsbuch.vertrag import lade_auftragsarten

ARTEN = lade_auftragsarten(Path(__file__).resolve().parents[2] / "_contract")
MCP_SCHLUESSEL = "mcp-geheim"
TAFEL_SCHLUESSEL = "tafel-geheim"
MCP_HASH = hashlib.sha256(MCP_SCHLUESSEL.encode()).hexdigest()
TAFEL_HASH = hashlib.sha256(TAFEL_SCHLUESSEL.encode()).hexdigest()
BASIS = "http://127.0.0.1:8172"
KOPF = {"Authorization": f"Bearer {TAFEL_SCHLUESSEL}"}
PROJEKT = "6f1c2a4e-0000-4000-8000-000000000001"


class LeeresBuch:
    def anlegen(self, *a):
        raise AssertionError("MCP-Weg nicht erwartet")

    def lesen(self, auftrag_id):
        raise AssertionError("MCP-Weg nicht erwartet")

    def probe_erledigen(self, auftrag_id):
        raise AssertionError("MCP-Weg nicht erwartet")


class FalscheTafel:
    def __init__(self) -> None:
        self.aufrufe: list[tuple] = []
        self.fehler: Exception | None = None

    def _merken(self, *eintrag):
        self.aufrufe.append(eintrag)
        if self.fehler is not None:
            raise self.fehler

    def lesen(self, tage):
        self._merken("lesen", tage)
        return {"laden": "laden-a", "auftraege": [{"id": PROJEKT, "angelegt": date(2026, 12, 1)}], "k1": []}

    def projekt_anlegen(self, titel, ziel, frist, kontakt):
        self._merken("projekt", titel, ziel, frist, kontakt)
        return PROJEKT

    def aufgabe_anlegen(self, eltern, titel, bereich, frist):
        self._merken("aufgabe", eltern, titel, bereich, frist)
        return str(uuid.uuid4())

    def stand(self, auftrag_id, von, nach):
        self._merken("stand", auftrag_id, von, nach)
        return True


@pytest.fixture
def falsch() -> FalscheTafel:
    return FalscheTafel()


@pytest.fixture
def client(falsch):
    app = mcp_server.app_bauen(LeeresBuch(), ARTEN, MCP_HASH, [], None, (falsch, TAFEL_HASH))
    with TestClient(app, base_url=BASIS) as c:
        yield c


def test_ohne_tafel_gibt_es_die_wege_nicht():
    with TestClient(mcp_server.app_bauen(LeeresBuch(), ARTEN, MCP_HASH, []), base_url=BASIS) as c:
        assert c.get("/tafel", headers=KOPF).status_code == 404


def test_tafel_braucht_eigenen_schluessel():
    with pytest.raises(ValueError, match="eigenen Schluessel"):
        mcp_server.app_bauen(LeeresBuch(), ARTEN, MCP_HASH, [], None, (FalscheTafel(), MCP_HASH))
    with pytest.raises(ValueError, match="ungueltig"):
        mcp_server.app_bauen(LeeresBuch(), ARTEN, MCP_HASH, [], None, (FalscheTafel(), "kein-hash"))


@pytest.mark.parametrize("kopf", [None, "Bearer falsch", f"Bearer {MCP_SCHLUESSEL}", f"Basic {TAFEL_SCHLUESSEL}"])
def test_ohne_gueltigen_tafel_schluessel_401(client, falsch, kopf):
    antwort = client.get("/tafel", headers={"Authorization": kopf} if kopf else {})
    assert antwort.status_code == 401
    assert antwort.json() == {"fehler": "Schlüssel fehlt oder ist ungültig"}
    assert falsch.aufrufe == []


def test_tafel_schluessel_oeffnet_nicht_das_mcp(client):
    antwort = client.post("/mcp", headers={**KOPF, "Accept": "application/json, text/event-stream",
                                           "Content-Type": "application/json"},
                          content='{"jsonrpc":"2.0","id":1,"method":"tools/list"}')
    assert antwort.status_code == 401


def test_fremder_host_421(client, falsch):
    antwort = client.get("/tafel", headers={**KOPF, "Host": "boese.example"})
    assert antwort.status_code == 421
    assert falsch.aufrufe == []


def test_lesen_mit_tagen_und_vorgabe(client, falsch):
    antwort = client.get("/tafel?tage=7", headers=KOPF)
    assert antwort.status_code == 200
    assert antwort.json()["auftraege"][0] == {"id": PROJEKT, "angelegt": "2026-12-01"}
    client.get("/tafel", headers=KOPF)
    client.get("/tafel?tage=999", headers=KOPF)
    assert falsch.aufrufe == [("lesen", 7), ("lesen", 30), ("lesen", 365)]
    assert client.get("/tafel?tage=-1", headers=KOPF).status_code == 400


def test_projekt_anlegen(client, falsch):
    antwort = client.post("/tafel/projekt", headers=KOPF,
                          json={"titel": " Website neu ", "ziel": "online", "frist": "2026-12-24", "kontakt": ""})
    assert antwort.status_code == 200 and antwort.json() == {"id": PROJEKT}
    assert falsch.aufrufe == [("projekt", "Website neu", "online", date(2026, 12, 24), None)]


@pytest.mark.parametrize("daten", [
    {"ziel": "x", "frist": "2026-12-24"},
    {"titel": "x" * 121, "frist": "2026-12-24"},
    {"titel": "x", "frist": "24.12.2026"},
    {"titel": "x", "frist": "2026-02-30"},
    {"titel": "x"},
    {"titel": 5, "frist": "2026-12-24"},
    {"titel": "x", "frist": "2026-12-24", "kontakt": "k" * 201},
])
def test_projekt_eingabe_ungueltig(client, falsch, daten):
    antwort = client.post("/tafel/projekt", headers=KOPF, json=daten)
    assert antwort.status_code == 400 and antwort.json() == {"fehler": "Eingabe ungueltig"}
    assert falsch.aufrufe == []


def test_kein_json_oder_zu_gross(client, falsch):
    assert client.post("/tafel/projekt", headers=KOPF, content=b"[1]").status_code == 400
    assert client.post("/tafel/projekt", headers=KOPF, content=b"{kaputt").status_code == 400
    assert client.post("/tafel/projekt", headers=KOPF, content=b"{" + b" " * 9000 + b"}").status_code == 400
    assert falsch.aufrufe == []


def test_aufgabe_anlegen(client, falsch):
    antwort = client.post("/tafel/aufgabe", headers=KOPF,
                          json={"eltern": PROJEKT.upper(), "titel": "Texte", "bereich": "marketing"})
    assert antwort.status_code == 200
    assert falsch.aufrufe == [("aufgabe", PROJEKT, "Texte", "marketing", None)]


@pytest.mark.parametrize("daten", [
    {"eltern": "nicht-uuid", "titel": "x"},
    {"titel": "x"},
    {"eltern": PROJEKT, "titel": "x", "bereich": "rowboat"},
    {"eltern": PROJEKT, "titel": ""},
])
def test_aufgabe_eingabe_ungueltig(client, falsch, daten):
    assert client.post("/tafel/aufgabe", headers=KOPF, json=daten).status_code == 400
    assert falsch.aufrufe == []


def test_stand_nur_staende_von_hand(client, falsch):
    ok = client.post("/tafel/stand", headers=KOPF, json={"id": PROJEKT, "von": "offen", "nach": "fertig"})
    assert ok.status_code == 200 and ok.json() == {"geaendert": True}
    for nach in ("wartet_freigabe", "erzeugt", "fehler"):
        antwort = client.post("/tafel/stand", headers=KOPF, json={"id": PROJEKT, "von": "offen", "nach": nach})
        assert antwort.status_code == 400
    assert falsch.aufrufe == [("stand", PROJEKT, "offen", "fertig")]


def test_ablehnung_der_datenbank_wortgleich(client, falsch):
    falsch.fehler = Abgelehnt("Tagesgrenze erreicht: hoechstens 50 Auftraege von Hand pro Tag")
    antwort = client.post("/tafel/projekt", headers=KOPF, json={"titel": "x", "frist": "2026-12-24"})
    assert antwort.status_code == 400
    assert antwort.json() == {"fehler": "Tagesgrenze erreicht: hoechstens 50 Auftraege von Hand pro Tag"}


def test_interner_fehler_ohne_inhalt_und_log_ohne_werte(client, falsch):
    strom = io.StringIO()
    from spaces.auftragsbuch.protokoll import log_einrichten
    log_einrichten(strom)
    falsch.fehler = RuntimeError("postgresql://geheim@db/x")
    antwort = client.post("/tafel/projekt", headers=KOPF, json={"titel": "Geheimprojekt", "frist": "2026-12-24"})
    assert antwort.status_code == 500 and antwort.json() == {"fehler": "interner Fehler"}
    text = strom.getvalue()
    assert "tafel=projekt ergebnis=intern fehlertyp=RuntimeError" in text
    assert "geheim" not in text.lower() and "Geheimprojekt" not in text and TAFEL_SCHLUESSEL not in text
    logging.getLogger("auftragsbuch").handlers[:] = []


def test_zeile_fuer_anzeige_kuerzt():
    zeile = {"id": PROJEKT, "ergebnis": {"text": "x" * 2000}, "eingabe": {"titel": "T", "lang": "y" * 2000},
             "verlauf": [{"stand": "offen"}] * 40 + ["kaputt"]}
    aus = tafel.zeile_fuer_anzeige(zeile)
    assert len(aus["ergebnis"]) == tafel.ERGEBNIS_MAX and aus["ergebnis"].endswith("…")
    assert aus["eingabe"] == {"titel": "T", "gekuerzt": True}
    assert len(aus["verlauf"]) == tafel.VERLAUF_MAX
    assert tafel.zeile_fuer_anzeige({"ergebnis": {}, "eingabe": None})["ergebnis"] == ""


class FalscherPool:
    def __init__(self, antworten):
        self.sql: list[tuple] = []
        self._antworten = list(antworten)

    def connection(self):
        pool = self

        class Verbindung:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, werte):
                pool.sql.append((sql, werte))
                antwort = pool._antworten.pop(0)

                class Ergebnis:
                    def fetchall(self):
                        return antwort

                    def fetchone(self):
                        return antwort[0] if antwort else None
                return Ergebnis()
        return Verbindung()


def test_pg_tafel_ruft_nur_die_funktionen_der_rolle_und_setzt_den_laden():
    pool = FalscherPool([[({"id": "a", "ergebnis": {}},), ("kein dict",)], [({"id": "k"},)], [(PROJEKT,)],
                         [(PROJEKT,)], [(True,)]])
    t = tafel.PgTafel(pool, "laden-a", "mandant-a")
    gelesen = t.lesen(30)
    assert gelesen["laden"] == "laden-a" and len(gelesen["auftraege"]) == 1 and gelesen["k1"] == [{"id": "k"}]
    t.projekt_anlegen("T", "Z", date(2026, 12, 24), None)
    t.aufgabe_anlegen(PROJEKT, "A", None, None)
    assert t.stand(PROJEKT, "offen", "fertig") is True
    aufrufe = [s for s, _ in pool.sql]
    assert aufrufe[0] == "select auftrag.tafel(%s::int)"
    assert aufrufe[1] == "select auftrag.k1_tafel(%s::int)"
    assert aufrufe[2].startswith("select auftrag.hand_projekt_anlegen(")
    assert pool.sql[2][1][:2] == ("laden-a", "mandant-a")
    assert aufrufe[3].startswith("select auftrag.hand_aufgabe_anlegen(")
    assert aufrufe[4].startswith("select auftrag.hand_stand(")
    assert all("%s" in s and "{" not in s for s in aufrufe)


def test_konfiguration_liest_tafel_hash_freiwillig(tmp_path):
    dsn = tmp_path / "dsn"
    dsn.write_text("postgresql://x")
    h = tmp_path / "hash"
    h.write_text(MCP_HASH)
    basis = {"AUFTRAGSBUCH_DSN_FILE": str(dsn), "AUFTRAGSBUCH_SCHLUESSEL_HASH_FILE": str(h),
             "AUFTRAGSBUCH_LADEN": "l", "AUFTRAGSBUCH_MANDANT": "m", "AUFTRAGSBUCH_VERTRAG_ORDNER": str(tmp_path)}
    assert mcp_server.konfiguration(basis).tafel_schluessel_hash == ""
    th = tmp_path / "tafel"
    th.write_text(TAFEL_HASH.upper())
    assert mcp_server.konfiguration({**basis, "AUFTRAGSBUCH_TAFEL_SCHLUESSEL_HASH_FILE": str(th)}) \
        .tafel_schluessel_hash == TAFEL_HASH
    th.write_text(MCP_HASH)
    with pytest.raises(ValueError, match="AUFTRAGSBUCH_TAFEL_SCHLUESSEL_HASH_FILE ungueltig"):
        mcp_server.konfiguration({**basis, "AUFTRAGSBUCH_TAFEL_SCHLUESSEL_HASH_FILE": str(th)})
