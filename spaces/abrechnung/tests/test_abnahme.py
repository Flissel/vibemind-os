"""Abnahme: ein Durchgang durch die ganze Kette ueber die Vorschau, mit fester Uhr, in beiden
Speichern (im Gedaechtnis und in Postgres; `pg` braucht ABRECHNUNG_TEST_DSN, siehe tests/pg.py).

Agent entwirft aus dem Paket, darf nicht senden; Mensch sendet, druckt und nimmt an; danach
stehen Preisliste und Verlauf so, wie es die Spec verlangt. Dazu: Die Vorschau fuellt einen
leeren Speicher genau einmal, sagt deutlich, wenn das Fuellen abgebrochen ist, und behaelt in
Postgres alles ueber einen Neustart von App und Pool.

Dazu Felix' Entscheidungen vom 05.12. in einem Durchgang (`_entscheidungen`): Mensch ersetzt die
kommende Fassung, legt ein Paket neu an und blendet das alte aus; Agent entwirft aus dem neuen,
Mensch sendet und zieht zurueck; ein zweites Angebot wird nach Ablauf mit Bestaetigung angenommen
und auf abgelehnt berichtigt. Jeder neue Weg ist fuer den Agenten 403. Der Durchgang laeuft am
heutigen Tag der echten Uhr (nicht vor `T`): Postgres verwirft nur eine Fassung, die nach seiner
eigenen Uhr noch nicht gilt.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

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
    assert gesendet.json()["nummer"] == "AN-2026-0006"     # 0001 bis 0005 tragen die Beispielangebote

    # (4) Das Druckblatt nennt Nummer, Kunde (als Text geschuetzt) und Summe.
    blatt = c.get(f"/v1/angebote/{angebot}/druck").text
    assert "AN-2026-0006" in blatt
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

@pytest.mark.parametrize("ersetzte_fassung", [False, True])
def test_vorschau_fuellt_einen_leeren_speicher_genau_einmal(speicher, ersetzte_fassung):
    vorschau_app(T, speicher, ersetzte_fassung)
    vorher = (speicher.verlauf(ORG, ALLE), speicher.angebote(ORG), speicher.kunden(ORG), speicher.fassungen(ORG))
    assert len(vorher[1]) == 6 and len(vorher[3]) == 1 + 2 * ersetzte_fassung
    vorschau_app(T + timedelta(days=1), speicher, ersetzte_fassung)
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
        assert len(nachher["liste"]) == 7
        a = c.get(f"/v1/angebote/{angebot}").json()
        assert (a["nummer"], a["stand"]) == ("AN-2026-0006", "angenommen")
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
        assert gesendet.json()["nummer"] == "AN-2026-0007"


# --- Felix' Entscheidungen vom 05.12. -------------------------------------------------------------

SPAETER = timedelta(days=20)        # nach dem Ablauf des zweiten Angebots (14 Tage gueltig)


def _heute() -> datetime:
    """Nicht vor `T`, aber am heutigen Tag der echten Uhr; siehe oben."""
    return max(T, datetime.now(timezone.utc))


def _als(c: TestClient, art: str) -> TestClient:
    c.get(f"/sicht/{art}")
    assert c.get("/v1/ich").json()["art"] == art
    return c


def _agent_darf_nicht(c: TestClient, weg: str, rumpf: dict[str, object]) -> None:
    """Als Agent 403, und nichts im Verlauf; danach wieder als Mensch."""
    vorher = _als(c, "agent").get("/v1/verlauf").json()
    r = c.post(weg, json=rumpf)
    assert (r.status_code, r.json()) == (403, {"fehler": "Das ist nicht erlaubt."}), weg
    assert c.get("/v1/verlauf").json() == vorher
    _als(c, "mensch")


def _tag(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def _entscheidungen(speicher: Speicher, jetzt: datetime) -> dict[str, str]:
    """Der Durchgang durch die Entscheidungen; gibt die Kennungen zurueck. Schritte (6) bis (9)
    laufen auf einer App `SPAETER` nach `jetzt`, auf demselben Speicher."""
    c = _als(TestClient(vorschau_app(jetzt, speicher, ersetzte_fassung=True)), "mensch")

    # (1) Die kommende Fassung ersetzen: Agent darf nicht, Mensch schon; die alte bleibt verworfen.
    preisliste = c.get("/v1/preisliste").json()
    [kommend] = preisliste["kommende"]
    assert len(preisliste["verworfene"]) == 1
    positionen = [{k: p[k] for k in ("schluessel", "name", "einheit", "preis_cent", "text")}
                  for p in kommend["positionen"]]
    for p in positionen:
        if p["schluessel"] == "beratung":
            p["preis_cent"] = 13000
    rumpf = {"gueltig_ab": kommend["gueltig_ab"], "ersetzt": kommend["id"], "positionen": positionen}
    _agent_darf_nicht(c, "/v1/preisliste/fassungen", rumpf)
    ersatz = c.post("/v1/preisliste/fassungen", json=rumpf)
    assert ersatz.status_code == 201
    preisliste = c.get("/v1/preisliste").json()
    assert [f["id"] for f in preisliste["kommende"]] == [ersatz.json()["id"]]
    assert kommend["id"] in [f["id"] for f in preisliste["verworfene"]] and len(preisliste["verworfene"]) == 2
    assert preisliste["fassung"]["gueltig_ab"] == "2026-01-01"
    nochmal = c.post("/v1/preisliste/fassungen", json=rumpf)
    assert (nochmal.status_code, nochmal.json()) == (409, {"fehler": "Diese Fassung ist schon verworfen."})

    # (2) Ein Paket aendert sich nicht: Mensch legt ein neues an und blendet das alte aus.
    einstieg = next(p["id"] for p in preisliste["pakete"] if p["name"] == "Einstieg")
    neu = c.post("/v1/pakete", json={"name": "Einstieg mit Beratung", "zeilen": [
        {"schluessel": "einrichtung", "menge_hundertstel": 100}, {"schluessel": "betrieb", "menge_hundertstel": 300},
        {"schluessel": "beratung", "menge_hundertstel": 200}]})
    assert neu.status_code == 201
    _agent_darf_nicht(c, f"/v1/pakete/{einstieg}/ausblenden", {})
    ausgeblendet = c.post(f"/v1/pakete/{einstieg}/ausblenden", json={})
    assert (ausgeblendet.status_code, ausgeblendet.json()["ausgeblendet"]) == (200, True)

    # (3) Agent: aus dem ausgeblendeten Paket nicht, aus dem neuen schon, zum geltenden Listenpreis.
    _als(c, "agent")
    kunde = next(k for k in c.get("/v1/kunden").json() if k["rechnungsname"] == "Muster & Söhne")
    alt = c.post("/v1/angebote", json={"kunde_id": kunde["id"], "paket_id": einstieg})
    assert (alt.status_code, alt.json()) == (409, {"fehler": "Dieses Paket ist ausgeblendet."})
    angelegt = c.post("/v1/angebote", json={"kunde_id": kunde["id"], "paket_id": neu.json()["id"]})
    assert (angelegt.status_code, angelegt.json()["summe_cent"]) == (201, 90000 + 3 * 15000 + 2 * 12000)
    erstes = angelegt.json()["id"]

    # (4) Mensch sendet und zieht zurueck; danach ist es endgueltig.
    _als(c, "mensch")
    gesendet = c.post(f"/v1/angebote/{erstes}/senden",
                      json={"version": angelegt.json()["version"], "kunde_version": kunde["version"]})
    assert (gesendet.status_code, gesendet.json()["stand"]) == (200, "gesendet")
    grund = "Der Kunde möchte zuerst nur die Einrichtung."
    _agent_darf_nicht(c, f"/v1/angebote/{erstes}/zurueckziehen", {"grund": grund})
    zurueck = c.post(f"/v1/angebote/{erstes}/zurueckziehen", json={"grund": grund})
    assert zurueck.status_code == 200
    assert (zurueck.json()["stand"], zurueck.json()["rueckzug_grund"], zurueck.json()["nummer"]) == (
        "zurueckgezogen", grund, gesendet.json()["nummer"])
    vorher = c.get("/v1/verlauf").json()
    assert c.post(f"/v1/angebote/{erstes}/entscheidung", json={"stand": "angenommen"}).status_code == 409
    assert c.post(f"/v1/angebote/{erstes}/berichtigen", json={"stand": "angenommen", "grund": "x"}).status_code == 409
    assert c.get("/v1/verlauf").json() == vorher

    # (5) Ein zweites Angebot, 14 Tage gueltig, gesendet.
    gmbh = next(k for k in c.get("/v1/kunden").json() if k["rechnungsname"] == "Beispiel GmbH")
    zweites = c.post("/v1/angebote", json={"kunde_id": gmbh["id"], "gueltig_tage": 14,
                                           "zeilen": [{"schluessel": "beratung", "menge_hundertstel": 300}]}).json()
    assert c.post(f"/v1/angebote/{zweites['id']}/senden",
                  json={"version": zweites["version"], "kunde_version": gmbh["version"]}).status_code == 200

    # (6) Nach Ablauf: Annehmen nur mit Bestaetigung; der Verlauf haelt es fest.
    c = _als(TestClient(vorschau_app(jetzt + SPAETER, speicher, ersetzte_fassung=True)), "mensch")
    a = c.get(f"/v1/angebote/{zweites['id']}").json()
    assert a["anzeige_stand"] == "abgelaufen"
    seit = _tag((date.fromisoformat(a["gueltig_bis"]) + timedelta(days=1)).isoformat())
    ohne = c.post(f"/v1/angebote/{zweites['id']}/entscheidung", json={"stand": "angenommen"})
    assert (ohne.status_code, ohne.json()) == (
        409, {"fehler": f"Das Angebot ist seit dem {seit} abgelaufen. Annehmen nur nach Bestätigung."})
    _agent_darf_nicht(c, f"/v1/angebote/{zweites['id']}/entscheidung",
                      {"stand": "angenommen", "ablauf_bestaetigt": True})
    mit = c.post(f"/v1/angebote/{zweites['id']}/entscheidung", json={"stand": "angenommen", "ablauf_bestaetigt": True})
    assert (mit.status_code, mit.json()["stand"]) == (200, "angenommen")

    # (7) Die Entscheidung auf abgelehnt berichtigen: Agent nicht, Mensch mit Grund.
    absage = "Der Kunde hat per Mail abgesagt."
    _agent_darf_nicht(c, f"/v1/angebote/{zweites['id']}/berichtigen", {"stand": "abgelehnt", "grund": absage})
    berichtigt = c.post(f"/v1/angebote/{zweites['id']}/berichtigen", json={"stand": "abgelehnt", "grund": absage})
    assert berichtigt.status_code == 200
    assert {k: berichtigt.json()[k] for k in ("stand", "absage_grund", "berichtigung_grund")} == {
        "stand": "abgelehnt", "absage_grund": absage, "berichtigung_grund": absage}

    # (8) Der Verlauf nennt jeden Schritt mit dem, der ihn getan hat, die juengsten zuerst.
    juengste = [(e["art"], e["urheber"], e["bezug"], e["neu"]) for e in c.get("/v1/verlauf").json()[:10]]
    bis = _tag(a["gueltig_bis"])
    assert juengste == [
        ("angebot_berichtigt", "Fenja", zweites["id"], f"abgelehnt: {absage}"),
        ("angebot_entschieden", "Fenja", zweites["id"], f"angenommen nach Ablauf (gültig bis {bis})"),
        ("angebot_gesendet", "Fenja", zweites["id"], a["nummer"]),
        ("angebot_angelegt", "Fenja", zweites["id"], euro(3 * 12000)),
        ("angebot_zurueckgezogen", "Fenja", erstes, f"zurückgezogen: {grund}"),
        ("angebot_gesendet", "Fenja", erstes, gesendet.json()["nummer"]),
        ("angebot_angelegt", "Agent", erstes, euro(159000)),
        ("paket_ausgeblendet", "Fenja", einstieg, "Einstieg"),
        ("paket_angelegt", "Fenja", neu.json()["id"], "Einstieg mit Beratung"),
        ("fassung_ersetzt", "Fenja", ersatz.json()["id"], kommend["gueltig_ab"]),
    ]

    # (9) Belege (Entscheidung 4): Zurueckgezogen zaehlt als angeboten, berichtigt zaehlt das Neue.
    heute = {p["schluessel"]: p for p in c.get("/v1/preisliste").json()["fassung"]["positionen"]}
    beratung = next(b for b in heute["beratung"]["belege"] if b["preis_cent"] == 12000)
    assert (beratung["angeboten"], beratung["angenommen"], beratung["abgelehnt"], beratung["gruende"]) == (
        3, 1, 1, [absage])
    einrichtung = next(b for b in heute["einrichtung"]["belege"] if b["preis_cent"] == 90000)
    assert (einrichtung["angeboten"], einrichtung["angenommen"], einrichtung["abgelehnt"]) == (2, 0, 0)
    return {"zurueckgezogen": erstes, "berichtigt": zweites["id"], "verworfen": kommend["id"],
            "ersatz": ersatz.json()["id"], "ausgeblendet": einstieg}


def test_abnahme_der_entscheidungen(speicher):
    _entscheidungen(speicher, _heute())


def test_neustart_behaelt_die_entscheidungen(datenbank):
    _, dienst = datenbank
    jetzt = _heute()
    with pool_fuer(dienst) as pool:
        ids = _entscheidungen(PgSpeicher(pool), jetzt)
        vorher = _stand(TestClient(vorschau_app(jetzt + SPAETER, PgSpeicher(pool), ersetzte_fassung=True)))
    assert pool.closed

    with pool_fuer(dienst) as neuer_pool:
        assert neuer_pool is not pool and not neuer_pool.closed
        c = TestClient(vorschau_app(jetzt + SPAETER, PgSpeicher(neuer_pool), ersetzte_fassung=True))
        assert _stand(c) == vorher
        z = c.get(f"/v1/angebote/{ids['zurueckgezogen']}").json()
        b = c.get(f"/v1/angebote/{ids['berichtigt']}").json()
        assert (z["stand"], b["stand"], b["berichtigung_grund"]) == (
            "zurueckgezogen", "abgelehnt", "Der Kunde hat per Mail abgesagt.")
        preisliste = c.get("/v1/preisliste").json()
        assert [f["id"] for f in preisliste["kommende"]] == [ids["ersatz"]]
        assert ids["verworfen"] in [f["id"] for f in preisliste["verworfene"]]
        assert next(p for p in preisliste["pakete"] if p["id"] == ids["ausgeblendet"])["ausgeblendet"] is True
        # Auch nach dem Neustart: ein zurueckgezogenes bleibt endgueltig, eine verworfene Fassung verworfen.
        assert c.post(f"/v1/angebote/{ids['zurueckgezogen']}/entscheidung",
                      json={"stand": "abgelehnt", "grund": "x"}).status_code == 409
        assert c.post("/v1/preisliste/fassungen", json={
            "gueltig_ab": preisliste["kommende"][0]["gueltig_ab"], "ersetzt": ids["verworfen"],
            "positionen": [{"schluessel": "beratung", "name": "Beratung", "einheit": "stunde", "preis_cent": 1,
                            "text": ""}]}).status_code == 409
        assert _stand(c) == vorher
