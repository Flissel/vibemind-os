"""Abnahme: ein Durchgang durch die ganze Kette ueber die Vorschau, mit fester Uhr.

Agent entwirft aus dem Paket, darf nicht senden; Mensch sendet, druckt und nimmt an; danach
stehen Preisliste und Verlauf so, wie es die Spec verlangt.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from spaces.abrechnung.geld import euro
from spaces.abrechnung.tests.vorschau import vorschau_app

T = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def test_abnahme():
    c = TestClient(vorschau_app(T))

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
