"""Dienst-Anmeldung der VibeMind-App (POST /api/anmelden/vibemind).

Die Route meldet eine fest eingestellte Person (beim Betreiber: volle Rechte) ohne Formular
an. Darum streng: Schalter Vorgabe aus, Schluessel aus Datei mit mindestens 32 Zeichen,
Vergleich in konstanter Zeit, kein Aufruf aus einer Webseite, Fehlversuch-Sperre, jede
Nutzung im Protokoll ohne Schluessel. Alle Daten erfunden.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from spaces.event_management.system import api, zugang
from spaces.event_management.system.mailer import SpeicherMailer

BASIS = "https://events.example.org"
GEHEIM = b"dienst-testgeheimnis-0123456789abcdef"
SCHLUESSEL = "beispiel-dienstschluessel-0123456789-abcdef"
PFAD = "/api/anmelden/vibemind"
KOPF = "X-VibeMind-Dienst"


@pytest.fixture(autouse=True)
def _sperre_leeren() -> Iterator[None]:
    zugang._sperre_zuruecksetzen()
    yield
    zugang._sperre_zuruecksetzen()


def _person(admin: Any, mail: str, *, betreiber: bool = True, aktiv: bool = True) -> UUID:
    return admin.execute(
        "insert into event.person (mail, name, passwort_hash, betreiber, aktiv)"
        " values (%s, %s, null, %s, %s) returning id",
        (mail, "Beispiel Betreiber", betreiber, aktiv),
    ).fetchone()["id"]


def _app(app_dsn: str, person: UUID | None) -> Any:
    dienst = zugang.DienstAnmeldung(SCHLUESSEL.encode(), person) if person else None
    return api.erstelle_app(app_dsn, GEHEIM, SpeicherMailer(), BASIS, cookie_sicher=False,
                            dienst=dienst)


def _texte(caplog: pytest.LogCaptureFixture) -> str:
    return " | ".join(rec.getMessage() for rec in caplog.records)


def test_ohne_schalter_gibt_es_die_route_nicht(db_admin: Any, app_dsn: str) -> None:
    _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, None)) as c:
        r = c.post(PFAD, headers={KOPF: SCHLUESSEL})
    assert r.status_code in (404, 405)
    assert "set-cookie" not in r.headers


def test_richtiger_schluessel_gibt_das_normale_sitzungscookie(
    db_admin: Any, app_dsn: str, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        r = c.post(PFAD, headers={KOPF: SCHLUESSEL})
        assert r.status_code == 200, r.text
        kopf = r.headers["set-cookie"].lower()
        assert kopf.startswith("event_sitzung=")
        assert "max-age=43200" in kopf and "httponly" in kopf and "samesite=lax" in kopf
        daten = r.json()
        assert daten["person"]["id"] == str(p) and daten["betreiber"] is True
        assert c.get("/api/ich").status_code == 200  # das Cookie traegt
    texte = _texte(caplog)
    assert f"Dienst-Anmeldung: person_id={p}" in texte
    assert SCHLUESSEL not in texte


@pytest.mark.parametrize("kopf", [{}, {KOPF: ""}, {KOPF: "falsch"},
                                  {KOPF: SCHLUESSEL + "x"}, {KOPF: SCHLUESSEL[:-1]}])
def test_falscher_oder_fehlender_schluessel_401(db_admin: Any, app_dsn: str,
                                                kopf: dict[str, str]) -> None:
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        r = c.post(PFAD, headers=kopf)
    assert r.status_code == 401
    assert r.json() == {"detail": "Anmeldung fehlgeschlagen"}
    assert "set-cookie" not in r.headers


@pytest.mark.parametrize("kopf", [{"Origin": BASIS}, {"Origin": "null"},
                                  {"Sec-Fetch-Site": "same-origin"},
                                  {"Sec-Fetch-Site": "cross-site"}])
def test_aufruf_aus_einer_webseite_403_auch_mit_schluessel(
    db_admin: Any, app_dsn: str, kopf: dict[str, str], caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        r = c.post(PFAD, headers={KOPF: SCHLUESSEL, **kopf})
    assert r.status_code == 403
    assert "set-cookie" not in r.headers
    assert "Aufruf aus einer Webseite" in _texte(caplog)


def test_sperre_nach_fuenf_fehlversuchen_auch_fuer_den_richtigen(db_admin: Any,
                                                                  app_dsn: str) -> None:
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        for _ in range(5):
            assert c.post(PFAD, headers={KOPF: "falsch"}).status_code == 401
        assert c.post(PFAD, headers={KOPF: SCHLUESSEL}).status_code == 401
        zugang._sperre_zuruecksetzen()
        assert c.post(PFAD, headers={KOPF: SCHLUESSEL}).status_code == 200


def test_erfolg_setzt_die_fehlversuche_zurueck(db_admin: Any, app_dsn: str) -> None:
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        for _ in range(4):
            c.post(PFAD, headers={KOPF: "falsch"})
        assert c.post(PFAD, headers={KOPF: SCHLUESSEL}).status_code == 200
        for _ in range(4):
            c.post(PFAD, headers={KOPF: "falsch"})
        assert c.post(PFAD, headers={KOPF: SCHLUESSEL}).status_code == 200


def test_inaktive_oder_unbekannte_person_401(db_admin: Any, app_dsn: str) -> None:
    inaktiv = _person(db_admin, "ruhend@example.org", aktiv=False)
    for person in (inaktiv, uuid4()):
        with TestClient(_app(app_dsn, person)) as c:
            r = c.post(PFAD, headers={KOPF: SCHLUESSEL})
        assert r.status_code == 401 and "set-cookie" not in r.headers


def test_abmelden_ueberall_macht_auch_das_dienstcookie_ungueltig(db_admin: Any,
                                                                  app_dsn: str) -> None:
    p = _person(db_admin, "betrieb@example.org")
    with TestClient(_app(app_dsn, p)) as c:
        r = c.post(PFAD, headers={KOPF: SCHLUESSEL})
        alt = r.cookies.get("event_sitzung") or c.cookies.get("event_sitzung")
        assert c.post("/api/abmelden", headers={"X-CSRF": r.json()["csrf"]}).status_code == 200
        c.cookies.set("event_sitzung", alt)
        assert c.get("/api/ich").status_code == 401


def test_dienst_anmeldung_lehnt_kurze_schluessel_ab() -> None:
    with pytest.raises(ValueError, match="32"):
        zugang.DienstAnmeldung(b"x" * 31, uuid4())
    d = zugang.DienstAnmeldung(SCHLUESSEL.encode(), uuid4())
    assert SCHLUESSEL not in repr(d)


def test_konfiguration_schalter_vorgabe_aus(tmp_path: Path) -> None:
    datei = tmp_path / "schluessel"
    datei.write_text(SCHLUESSEL + "\r\n", encoding="utf-8")
    person = str(uuid4())
    voll = {"EVENT_VIBEMIND_SCHLUESSEL_FILE": str(datei), "EVENT_VIBEMIND_PERSON": person}
    # Ohne Schalter (oder mit anderem Wert als "1") bleibt die Route aus, auch mit Datei und Person.
    for schalter in ({}, {"EVENT_VIBEMIND_ANMELDUNG": "0"}, {"EVENT_VIBEMIND_ANMELDUNG": "true"}):
        assert api.dienst_konfiguration({**voll, **schalter}) is None
    an = {**voll, "EVENT_VIBEMIND_ANMELDUNG": "1"}
    d = api.dienst_konfiguration(an)
    assert d is not None and d.schluessel == SCHLUESSEL.encode() and str(d.person_id) == person


def test_konfiguration_mit_schalter_bricht_laut_ab(tmp_path: Path) -> None:
    kurz = tmp_path / "kurz"
    kurz.write_text("y" * 31, encoding="utf-8")
    gut = tmp_path / "gut"
    gut.write_text(SCHLUESSEL, encoding="utf-8")
    an = {"EVENT_VIBEMIND_ANMELDUNG": "1", "EVENT_VIBEMIND_PERSON": str(uuid4())}
    faelle = [
        ({**an}, "EVENT_VIBEMIND_SCHLUESSEL_FILE fehlt"),
        ({**an, "EVENT_VIBEMIND_SCHLUESSEL_FILE": str(tmp_path / "nicht-da")}, "nicht lesbar"),
        ({**an, "EVENT_VIBEMIND_SCHLUESSEL_FILE": str(kurz)}, "mindestens 32"),
        ({"EVENT_VIBEMIND_ANMELDUNG": "1", "EVENT_VIBEMIND_SCHLUESSEL_FILE": str(gut)},
         "EVENT_VIBEMIND_PERSON"),
        ({**an, "EVENT_VIBEMIND_SCHLUESSEL_FILE": str(gut), "EVENT_VIBEMIND_PERSON": "kein"},
         "EVENT_VIBEMIND_PERSON"),
    ]
    for env, text in faelle:
        with pytest.raises(ValueError, match=text) as e:
            api.dienst_konfiguration(env)
        assert SCHLUESSEL not in str(e.value) and "y" * 31 not in str(e.value)


def test_konfiguration_repr_ohne_schluessel(tmp_path: Path) -> None:
    dsn = tmp_path / "dsn"
    dsn.write_text("dbname=x", encoding="utf-8")
    geheim = tmp_path / "geheim"
    geheim.write_text("g" * 40, encoding="utf-8")
    schluessel = tmp_path / "schluessel"
    schluessel.write_text(SCHLUESSEL, encoding="utf-8")
    k = api.konfiguration({"EVENT_APP_DSN_FILE": str(dsn), "EVENT_SITZUNG_GEHEIMNIS_FILE": str(geheim),
                           "EVENT_BASIS_URL": BASIS, "EVENT_VIBEMIND_ANMELDUNG": "1",
                           "EVENT_VIBEMIND_SCHLUESSEL_FILE": str(schluessel),
                           "EVENT_VIBEMIND_PERSON": str(uuid4())})
    assert k.dienst is not None
    assert SCHLUESSEL not in repr(k) and "dienst=an" in repr(k)
