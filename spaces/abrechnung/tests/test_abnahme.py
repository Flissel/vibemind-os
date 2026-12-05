"""Abnahme: ein Durchgang durch die ganze Kette ueber die Vorschau, mit fester Uhr, in beiden
Speichern (im Gedaechtnis und in Postgres; `pg` braucht ABRECHNUNG_TEST_DSN, siehe tests/pg.py).

Agent entwirft aus dem Paket, darf nicht senden; Mensch sendet, druckt und nimmt an; danach
stehen Preisliste und Verlauf so, wie es die Spec verlangt. Dazu: Die Vorschau fuellt einen
leeren Speicher genau einmal, sagt deutlich, wenn das Fuellen abgebrochen ist, und behaelt in
Postgres alles ueber einen Neustart von App und Pool.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from spaces.abrechnung.beispiel import AGENT, ORG
from spaces.abrechnung.geld import euro
from spaces.abrechnung.pg_speicher import PgSpeicher
from spaces.abrechnung.speicher import GESTOERT, Gestoert, Speicher
from spaces.abrechnung.tests.hilfen import pool_fuer
from spaces.abrechnung.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.abrechnung.tests.test_speicher import speicher  # noqa: F401  (Fixture: beide Arten)
from spaces.abrechnung.tests.vorschau import Unvollstaendig, vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)
ALLE = 500


def test_abnahme(speicher):
    c = TestClient(vorschau_app(T, speicher))

    # (1) Als Agent ein Angebot fuer „Muster & Soehne“ aus dem Paket „Einstieg“ anlegen.
    c.get("/sicht/agent")
    assert c.get("/v1/ich").json()["art"] == "agent"
    kunde = next(k for k in c.get("/v1/kunden").json() if k["rechnungsname"] == "Muster & Söhne")
    paket = next(p["id"] for p in c.get("/v1/preisliste").json()["pakete"] if p["name"] == "Einstieg")
    angelegt = c.post("/v1/angebote", json={"kunde_id": kunde["id"], "paket_id": paket})
    assert angelegt.status_code == 201
    assert angelegt.json()["summe_cent"] == 135000
    assert (angelegt.json()["stand"], angelegt.json()["nummer"]) == ("entwurf", None)
    assert angelegt.json()["angelegt_von"] == {"name": "Agent", "art": "agent"}
    angebot = angelegt.json()["id"]

    # (2) Als Agent senden ist verboten.
    assert c.post(f"/v1/angebote/{angebot}/senden", json={"version": 1, "kunde_version": 1}).status_code == 403

    # (3) Als Mensch senden gibt die naechste Nummer.
    c.get("/sicht/mensch")
    assert c.get("/v1/ich").json()["art"] == "mensch"
    gesendet = c.post(f"/v1/angebote/{angebot}/senden",
                      json={"version": angelegt.json()["version"], "kunde_version": kunde["version"]})
    assert gesendet.status_code == 200
    assert gesendet.json()["nummer"] == "AN-2026-0004"

    # (4) Das Druckblatt nennt Nummer, Kunde (als Text geschuetzt) und Summe.
    blatt = c.get(f"/v1/angebote/{angebot}/druck").text
    assert "AN-2026-0004" in blatt
    assert "Muster &amp; Söhne" in blatt
    assert euro(135000) in blatt

    # (5) Als Mensch annehmen.
    entschieden = c.post(f"/v1/angebote/{angebot}/entscheidung", json={"stand": "angenommen"})
    assert entschieden.status_code == 200
    assert entschieden.json()["stand"] == "angenommen"

    # (6) Die Einrichtung ist jetzt zum Listenpreis angenommen und zweimal angeboten.
    positionen = c.get("/v1/preisliste").json()["fassung"]["positionen"]
    einrichtung = next(p for p in positionen if p["schluessel"] == "einrichtung")
    assert einrichtung["stand"] == "angenommen"
    zum_listenpreis = next(b for b in einrichtung["belege"] if b["preis_cent"] == einrichtung["preis_cent"])
    assert zum_listenpreis["angeboten"] == 2

    # (7) Der Verlauf nennt die drei juengsten Schritte mit dem, der sie getan hat.
    juengste = [(e["art"], e["urheber"], e["bezug"]) for e in c.get("/v1/verlauf").json()[:3]]
    assert juengste == [
        ("angebot_entschieden", "Fenja", angebot),
        ("angebot_gesendet", "Fenja", angebot),
        ("angebot_angelegt", "Agent", angebot),
    ]


# --- Fuellen und Neustart --------------------------------------------------------------------

def test_vorschau_fuellt_einen_leeren_speicher_genau_einmal(speicher):
    vorschau_app(T, speicher)
    vorher = (speicher.verlauf(ORG, ALLE), speicher.angebote(ORG), speicher.kunden(ORG), speicher.fassungen(ORG))
    assert len(vorher[1]) == 4
    vorschau_app(T + timedelta(days=1), speicher)
    assert (speicher.verlauf(ORG, ALLE), speicher.angebote(ORG), speicher.kunden(ORG),
            speicher.fassungen(ORG)) == vorher


class _BrichtAb:
    """Reicht alles an den Speicher weiter, faellt aber beim Entwurf des Agenten aus: wie eine
    Datenbank, die mitten im Fuellen wegbricht."""

    def __init__(self, s: Speicher) -> None:
        self._s = s

    def __getattr__(self, name: str) -> object:
        return getattr(self._s, name)

    def angebot_speichern(self, *werte: object) -> object:
        if AGENT in werte:
            raise Gestoert(GESTOERT)
        return self._s.angebot_speichern(*werte)


def test_abgebrochenes_fuellen_meldet_unvollstaendige_daten_und_fuellt_nicht_nach(speicher):
    with pytest.raises(Gestoert):
        vorschau_app(T, _BrichtAb(speicher))
    vorher = speicher.verlauf(ORG, ALLE)
    assert vorher
    with pytest.raises(Unvollstaendig, match="unvollständig"):
        vorschau_app(T, speicher)
    assert speicher.verlauf(ORG, ALLE) == vorher


def _durchgang(c: TestClient) -> str:
    """Agent legt aus dem Paket an, Mensch sendet und nimmt an. Gibt die Kennung zurueck."""
    c.get("/sicht/agent")
    kunde = next(k for k in c.get("/v1/kunden").json() if k["rechnungsname"] == "Muster & Söhne")
    paket = next(p["id"] for p in c.get("/v1/preisliste").json()["pakete"] if p["name"] == "Einstieg")
    angelegt = c.post("/v1/angebote", json={"kunde_id": kunde["id"], "paket_id": paket}).json()
    c.get("/sicht/mensch")
    gesendet = c.post(f"/v1/angebote/{angelegt['id']}/senden",
                      json={"version": angelegt["version"], "kunde_version": kunde["version"]})
    assert gesendet.status_code == 200
    assert c.post(f"/v1/angebote/{angelegt['id']}/entscheidung", json={"stand": "angenommen"}).status_code == 200
    return str(angelegt["id"])


def _stand(c: TestClient) -> dict[str, object]:
    """Alles, was die Schnittstelle zeigt und ein Neustart nicht aendern darf."""
    liste = c.get("/v1/angebote").json()
    return {
        "liste": liste,
        "angebote": [c.get(f"/v1/angebote/{a['id']}").json() for a in liste],
        "kunden": c.get("/v1/kunden").json(),
        "preisliste": c.get("/v1/preisliste").json(),
        "verlauf": c.get("/v1/verlauf").json(),
    }


def test_neustart_behaelt_alles(datenbank):
    _, dienst = datenbank
    with pool_fuer(dienst) as pool:
        c = TestClient(vorschau_app(T, PgSpeicher(pool)))
        angebot = _durchgang(c)
        vorher = _stand(c)
    assert pool.closed

    with pool_fuer(dienst) as neuer_pool:
        assert neuer_pool is not pool and not neuer_pool.closed
        c = TestClient(vorschau_app(T + timedelta(hours=1), PgSpeicher(neuer_pool)))
        nachher = _stand(c)
        assert nachher == vorher

        # Liste, Nummer, Stand, Zaehlung der Preisliste und Verlauf im Einzelnen.
        assert len(nachher["liste"]) == 5
        a = c.get(f"/v1/angebote/{angebot}").json()
        assert (a["nummer"], a["stand"]) == ("AN-2026-0004", "angenommen")
        positionen = c.get("/v1/preisliste").json()["fassung"]["positionen"]
        einrichtung = next(p for p in positionen if p["schluessel"] == "einrichtung")
        assert [b["angeboten"] for b in einrichtung["belege"]] == [2]
        assert [e["art"] for e in c.get("/v1/verlauf").json()[:3]] == [
            "angebot_entschieden", "angebot_gesendet", "angebot_angelegt"]

        # Das naechste Senden bekommt die naechste Nummer.
        kunde = next(k for k in c.get("/v1/kunden").json() if k["rechnungsname"] == "Beispiel GmbH")
        neu = c.post("/v1/angebote", json={"kunde_id": kunde["id"],
                                           "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 100}]})
        assert neu.status_code == 201
        gesendet = c.post(f"/v1/angebote/{neu.json()['id']}/senden",
                          json={"version": neu.json()["version"], "kunde_version": kunde["version"]})
        assert gesendet.json()["nummer"] == "AN-2026-0005"
