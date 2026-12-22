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
FREMD = "anmeldung-fremd"    # gehoert zu einer anderen Organisation


def kopf(wert: str) -> dict:
    return {"Authorization": f"Bearer {wert}"}


class Auskunft:
    """Nachgestellte Auskunft des Zugangsdienstes; merkt sich jeden Wert, mit dem sie gefragt wird."""

    def __init__(self) -> None:
        self.rufe = 0
        self.weg = False
        self.werte: list[str] = []

    def __call__(self, _adresse: str, organisation: str, wert: str):
        self.rufe += 1
        self.werte.append(wert)
        if self.weg:
            raise OSError("nicht erreichbar")
        if wert == FREMD:
            return 403, b"{}"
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


# --- Abschluss: alter Schluessel, Pruefung nur wo noetig, Texte, Log ----------------------------------

import asyncio  # noqa: E402
import inspect  # noqa: E402
import re  # noqa: E402

from spaces.marketing.api import oberflaeche  # noqa: E402
from spaces.marketing.api.oberflaeche import daten, editor  # noqa: E402

STIL = "/oberflaeche/stil.css"


@pytest.mark.parametrize("name, status", [("melden", 200), ("scharf", 401)])
def test_ui_schluessel_geht_nie_an_die_auskunft(c, a, auskunft, name, status):
    stufe(name, auskunft)
    assert c.get(SEITE, headers=H).status_code == status
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 200
    assert KEY not in auskunft.werte
    assert auskunft.werte == [ADA]


def test_stil_auf_scharf_wie_auf_aus(c, a, auskunft):
    stufe("aus", auskunft)
    bisher = c.get(STIL)
    stufe("scharf", auskunft)
    for kopfzeile in ({}, H, kopf(ADA), kopf(OHNE)):
        r = c.get(STIL, headers=kopfzeile)
        assert (r.status_code, r.text, r.headers.get("cache-control")) == (
            bisher.status_code, bisher.text, bisher.headers.get("cache-control"))
    assert bisher.status_code == 200
    assert auskunft.rufe == 0


def _pfad(route) -> str:
    return re.sub(r"\{[^}]+\}", "x1", route.path)


def test_jeder_pruefende_weg_ist_auf_scharf_zu(c, a, auskunft, monkeypatch):
    stufe("scharf", auskunft)
    gerufen: list[str] = []
    for name, f in list(vars(daten).items()):
        if inspect.isfunction(f) and f.__module__ == daten.__name__ and not name.startswith("_"):
            monkeypatch.setattr(daten, name, lambda *_w, _n=name, **_k: gerufen.append(_n))

    async def pult(*_w, **_k):
        gerufen.append("pult")

    monkeypatch.setattr(editor, "pult", pult)
    geprueft = 0
    for route in oberflaeche.router.routes:
        if route.endpoint in oberflaeche.OHNE_PRUEFUNG:
            continue
        for methode in sorted(route.methods):
            r = c.request(methode, _pfad(route), follow_redirects=False)
            assert r.status_code == 401, (methode, route.path, r.status_code)
            geprueft += 1
    assert geprueft > 50
    assert gerufen == [] and a.aufrufe == []
    assert auskunft.rufe == 0


def test_ohne_pruefung_nur_was_nie_prueft():
    namen = {f"{f.__module__.rsplit('.', 1)[-1]}.{f.__name__}" for f in oberflaeche.OHNE_PRUEFUNG}
    assert namen == {"huelle.stil", "oberflaeche._start", "medien.abrufen", "medien.bild_abrufen",
                     "vorlagen.vorschau_vorlage", "vorlagen.vorschau_entwurf", "editor.vorschau_bild",
                     "editor.vorschau_bild_marke",
                     "marke_video.stimmprobe"}      # Hoerprobe im <audio>: signierte Adresse wie medien.abrufen


def test_vorab_rechnet_ausserhalb_der_schleife(c, a, auskunft, monkeypatch):
    stufe("scharf", auskunft)
    # die eingestellte Marke braucht eine aktive Zeile, sonst leitet die Seite in ihre Einrichtung um (Welle 1b,
    # Aufgabe 3) und die Umleitung zaehlte als weitere Anfrage
    a.firmen = [*a.firmen, {"id": "acme", "name": "Acme", "aktiv": True}]
    echt = huelle._zugang_rechnen
    in_schleife: list[bool] = []

    def beobachtet(request):
        try:
            asyncio.get_running_loop()
            in_schleife.append(True)
        except RuntimeError:
            in_schleife.append(False)
        return echt(request)

    monkeypatch.setattr(huelle, "_zugang_rechnen", beobachtet)
    wege = ((SEITE, "GET"), ("/oberflaeche/chat/marke.json", "GET"), ("/oberflaeche/sprache", "POST"),
            ("/oberflaeche/editor/schriften.css", "GET"))
    for weg, methode in wege:
        c.request(methode, weg, headers=kopf(ADA))
    assert in_schleife == [False] * len(wege), "die Pruefung laeuft vorab im Threadpool, nicht in der Schleife"


@pytest.mark.parametrize("wert", [OHNE, GESPERRT, FREMD])
def test_bereich_text_passt_fuer_jede_ablehnung(c, a, auskunft, wert):
    stufe("scharf", auskunft)
    r = c.get(SEITE, headers=kopf(wert))
    assert r.status_code == 403
    assert "Mit dieser Anmeldung gibt es keinen Zugang zum Bereich Marketing." in r.text
    assert huelle.t("de", "f_bereich_titel") in r.text
    r = c.get(SEITE, headers={**kopf(wert), "Accept-Language": "en"})
    assert "This sign-in has no access to the Marketing section." in r.text


def test_zugang_kurztext(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    assert huelle.zugang_kurztext(401) == "Anmeldung fehlt"
    assert huelle.zugang_kurztext(403) == "Kein Zugang zu Marketing"
    assert huelle.zugang_kurztext(503) == "Anmeldung gerade nicht prüfbar"
    monkeypatch.delenv(huelle.SCHLUESSEL_ENV)
    assert huelle.zugang_kurztext(503) == "Marketing-Oberfläche nicht eingerichtet"


@pytest.mark.parametrize("weg", ["editor", "skript"])
def test_kurztexte_je_status(c, a, auskunft, monkeypatch, weg):
    pfad = {"editor": "/oberflaeche/editor/schriften.css", "skript": "/oberflaeche/chat/vm-chat.js"}[weg]

    def ergebnis(r):
        if weg == "skript":
            assert r.headers["content-type"].startswith("text/plain")
            return r.status_code, r.text
        return r.status_code, r.json()["grund"]

    stufe("scharf", auskunft)
    assert ergebnis(c.get(pfad)) == (401, "Anmeldung fehlt")
    assert ergebnis(c.get(pfad, headers=kopf(OHNE))) == (403, "Kein Zugang zu Marketing")
    auskunft.weg = True
    assert ergebnis(c.get(pfad, headers=kopf(ADA))) == (503, "Anmeldung gerade nicht prüfbar")
    monkeypatch.delenv(huelle.SCHLUESSEL_ENV)
    assert ergebnis(c.get(pfad, headers=kopf(ADA))) == (503, "Marketing-Oberfläche nicht eingerichtet")


ZEILE = "Marketing-Oberflaeche: Schluessel fehlt oder falsch"


@pytest.mark.parametrize("name", ["melden", "scharf"])
def test_anmeldung_schreibt_keine_schluesselzeile(c, a, auskunft, caplog, name):
    caplog.set_level(logging.INFO)
    stufe(name, auskunft)
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 200
    assert ZEILE not in caplog.text


def test_aus_schreibt_die_schluesselzeile_wie_bisher(c, a, auskunft, caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    stufe("aus", auskunft)
    assert c.get(SEITE, headers=kopf(ADA)).status_code == 401
    assert [r.getMessage() for r in caplog.records if r.name == huelle.log.name] == [
        f"{ZEILE} (GET {SEITE})"]
    caplog.clear()
    monkeypatch.delenv(huelle.SCHLUESSEL_ENV)
    assert c.get(SEITE, headers=H).status_code == 503
    assert [(r.levelname, r.getMessage()) for r in caplog.records if r.name == huelle.log.name] == [
        ("WARNING", f"Marketing-Oberflaeche zu: {huelle.SCHLUESSEL_ENV} ist nicht gesetzt")]
