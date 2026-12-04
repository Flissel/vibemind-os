"""Die Marketing-Oberflaeche am Einlass: die drei Stufen (aus, melden, scharf).

Auf `aus` bleibt alles beim festen Schluessel. Auf `melden` gilt er weiter und eine gueltige Anmeldung
zusaetzlich. Auf `scharf` oeffnet nur noch die Anmeldung mit dem Bereich `marketing`."""
from __future__ import annotations

import json
import logging

import pytest

from spaces.marketing.api.oberflaeche import huelle
from spaces.marketing.tests.test_oberflaeche import H, KEY, a, c  # noqa: F401 - Fixtures
from spaces.zugang import einlass

SEITE = "/oberflaeche/newsletter"
ADA = "anmeldung-ada"        # hat den Bereich marketing
OHNE = "anmeldung-ohne"      # Mitglied ohne den Bereich
GESPERRT = "anmeldung-gesperrt"


def kopf(wert: str) -> dict:
    return {"Authorization": f"Bearer {wert}"}


class Auskunft:
    """Nachgestellte Auskunft des Zugangsdienstes."""

    def __init__(self) -> None:
        self.rufe = 0
        self.weg = False

    def __call__(self, _adresse: str, organisation: str, wert: str):
        self.rufe += 1
        if self.weg:
            raise OSError("nicht erreichbar")
        bereiche = {ADA: ["ideas", "marketing"], OHNE: ["ideas"], GESPERRT: ["marketing"]}.get(wert)
        if bereiche is None:
            return 401, b"{}"
        gesperrt = {"reason": "blocked", "level": "member", "message": ""} if wert == GESPERRT else None
        return 200, json.dumps({"organization": {"id": "o", "slug": organisation},
                                "subject": {"kind": "member", "id": "m"},
                                "access": {"blocked": gesperrt, "spaces": bereiche}}).encode()


@pytest.fixture
def auskunft():
    stueck = Auskunft()
    yield stueck
    huelle.einlass_setzen(None)


def stufe(name: str, auskunft: Auskunft, vollstaendig: bool = True) -> None:
    e = einlass.Einstellungen("marketing", name, "https://zugang.example.invalid" if vollstaendig else "",
                              "acme" if vollstaendig else "")
    huelle.einlass_setzen(einlass.Einlass(e, holen=auskunft, melder=lambda _zeile: None))


def test_aus_wie_bisher(c, a, auskunft):
    stufe("aus", auskunft)
    assert c.get(SEITE, headers=H).status_code == 200
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 401
    assert c.get(SEITE).status_code == 401
    assert auskunft.rufe == 0


def test_ohne_einstellung_gilt_aus(c, a, auskunft, monkeypatch):
    for name in ("VIBEMIND_ZUGANG_URL", "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_STUFE_MARKETING"):
        monkeypatch.delenv(name, raising=False)
    huelle.einlass_setzen(None)
    assert c.get(SEITE, headers=H).status_code == 200
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 401


def test_stufe_kommt_aus_der_umgebung(c, a, auskunft, monkeypatch):
    monkeypatch.setenv("VIBEMIND_ZUGANG_STUFE_MARKETING", "scharf")
    monkeypatch.delenv("VIBEMIND_ZUGANG_URL", raising=False)
    monkeypatch.delenv("VIBEMIND_ZUGANG_ORGANISATION", raising=False)
    huelle.einlass_setzen(None)
    r = c.get(SEITE, headers=H)
    assert r.status_code == 503, "scharf ohne Adresse und Organisation ist zu"
    assert a.aufrufe == []


def test_melden_schluessel_und_anmeldung(c, a, auskunft):
    stufe("melden", auskunft)
    assert c.get(SEITE, headers=H).status_code == 200
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 200
    assert c.get(SEITE, headers=kopf(OHNE)).status_code == 401
    assert c.get(SEITE).status_code == 401


def test_scharf_nur_anmeldung(c, a, auskunft):
    stufe("scharf", auskunft)
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 200
    r = c.get(SEITE, headers=H)
    assert r.status_code == 401 and r.headers["WWW-Authenticate"].startswith("Bearer")
    r = c.get(SEITE, headers=kopf(OHNE))
    assert r.status_code == 403
    assert huelle.t("de", "f_bereich_titel") in r.text
    assert c.get(SEITE, headers=kopf(GESPERRT)).status_code == 403
    assert c.get(SEITE).status_code == 401


def test_scharf_abgelehnt_liest_keine_daten(c, a, auskunft):
    stufe("scharf", auskunft)
    for kopfzeile in (H, kopf(OHNE), {}):
        c.get(SEITE, headers=kopfzeile)
    assert a.aufrufe == []


def test_scharf_zugangsdienst_weg(c, a, auskunft):
    stufe("scharf", auskunft)
    auskunft.weg = True
    r = c.get(SEITE, headers=kopf(ADA))
    assert r.status_code == 503
    assert huelle.t("de", "f_pruefbar_titel") in r.text
    assert a.aufrufe == []


def test_melden_zugangsdienst_weg_schluessel_gilt(c, a, auskunft):
    stufe("melden", auskunft)
    auskunft.weg = True
    assert c.get(SEITE, headers=H).status_code == 200
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 401


@pytest.mark.parametrize("name", ["aus", "melden", "scharf"])
def test_ohne_ui_schluessel_immer_zu(c, a, auskunft, monkeypatch, name):
    stufe(name, auskunft)
    monkeypatch.delenv(huelle.SCHLUESSEL_ENV)
    for kopfzeile in (H, kopf(ADA)):
        r = c.get(SEITE, headers=kopfzeile)
        assert r.status_code == 503
        assert huelle.t("de", "f_zu_titel") in r.text
    assert auskunft.rufe == 0


def test_post_folgt_dem_einlass(c, a, auskunft):
    stufe("scharf", auskunft)
    assert c.post("/oberflaeche/sprache", headers=H, data={"sprache": "en"}).status_code == 401
    assert c.post("/oberflaeche/sprache", headers=kopf(OHNE), data={"sprache": "en"}).status_code == 403
    # mit Anmeldung, aber ohne Formularmarke: die Pruefung des Zugangs ist bestanden, die Marke fehlt
    assert c.post("/oberflaeche/sprache", headers=kopf(ADA), data={"sprache": "en"}).status_code == 403
    marke = huelle.csrf_marke()
    r = c.post("/oberflaeche/sprache", headers=kopf(ADA), data={"sprache": "en", "csrf": marke},
               follow_redirects=False)
    assert r.status_code == 303


def test_json_wege_folgen_dem_einlass(c, a, auskunft):
    stufe("scharf", auskunft)
    weg = "/oberflaeche/chat/marke.json"
    assert c.get(weg, headers=H).status_code == 401
    assert c.get(weg, headers=kopf(OHNE)).status_code == 403
    assert c.get(weg, headers=kopf(ADA)).status_code not in (401, 403)


def test_editor_wege_folgen_dem_einlass(c, a, auskunft):
    stufe("scharf", auskunft)
    weg = "/oberflaeche/editor/schriften.css"
    assert c.get(weg, headers=H).status_code == 401
    assert c.get(weg, headers=kopf(OHNE)).status_code == 403
    assert c.get(weg, headers=kopf(ADA)).status_code not in (401, 403)


def test_eine_seite_fragt_die_auskunft_einmal(c, a, auskunft):
    stufe("scharf", auskunft)
    for _ in range(5):
        assert c.get(SEITE, headers=kopf(ADA)).status_code == 200
    assert auskunft.rufe == 1


def test_wert_nicht_in_antwort_und_log(c, a, auskunft, caplog):
    caplog.set_level(logging.DEBUG)
    stufe("scharf", auskunft)
    texte = [c.get(SEITE, headers=kopf(wert)).text for wert in (ADA, OHNE, "anmeldung-unbekannt")]
    for text in texte + [caplog.text]:
        for wert in (ADA, OHNE, "anmeldung-unbekannt", KEY, "zugang.example.invalid"):
            assert wert not in text
