"""Werkzeug-Server je Chat-Runde (Spec 2026-12-08-marketing-chat-gemeinsam-design.md Abschnitt 5 und 6).

Die Firma ist fest gebunden und fuer das Modell unsichtbar, der Server meldet nur den Satz eines Bereichs an, und
Schluessel stehen nie in einer Ausgabe. Alles mit erfundenen Werten (Firmen alpha/beta), ohne Netz und ohne Modell.
"""
from __future__ import annotations

import inspect
import io
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spaces.marketing.chat import arbeiter_api
from spaces.marketing.chat.arbeiter_api import ApiFehler, BittenApi
from spaces.marketing.claw import chat_werkzeuge
from spaces.marketing.chat.bereiche import BEREICHE, MARKE_HINWEIS
from spaces.marketing.claw.chat_werkzeuge import SERVER, UEBERGEBEN, gebunden, namen, werkzeuge

WURZEL = Path(__file__).resolve().parents[4]
SCHLUESSEL = "erfundener-schluessel-7f3a"
BITTE_ID = "00000000-0000-4000-8000-000000000001"
KEINE_ANTWORT = "Das Werkzeug hat gerade nicht geantwortet."


def _probe(firma: str, tage: int = 30) -> dict:
    """Liest etwas Erfundenes."""
    return {"ok": True, "firma": firma, "tage": tage}


MERKZETTEL_ID = "00000000-0000-4000-8000-000000000009"


class FalscheApi:
    """Steht fuer BittenApi; merkt sich jeden Aufruf. `schreibt_wirft` steht fuer einen Stopp des Betreibers oder
    eine abgelaufene Vergabe (die Route antwortet dann 409)."""

    def __init__(self, uebergeben_fehler: Exception | None = None, merkzettel_fehler: Exception | None = None):
        self.aufrufe: list[tuple] = []
        self.uebergeben_fehler = uebergeben_fehler
        self.merkzettel_fehler = merkzettel_fehler
        self.schreibt_wirft = False
        self.plan_aufrufe = 0

    def schreibt(self, bid) -> None:
        self.aufrufe.append(("schreibt", bid))
        if self.schreibt_wirft:
            raise ApiFehler(409, "Bitte ist gestoppt")

    def angelegt(self, bid, eintrag: dict) -> int:
        self.aufrufe.append(("angelegt", bid, eintrag))
        return 1

    def uebergeben(self, bid, bereich: str, bitte: str) -> str:
        self.aufrufe.append(("uebergeben", bid, bereich, bitte))
        if self.uebergeben_fehler is not None:
            raise self.uebergeben_fehler
        return "bitte:00000000-0000-4000-8000-000000000002"

    def merkzettel(self, bid, text: str) -> str:
        self.aufrufe.append(("merkzettel", bid, text))
        if self.merkzettel_fehler is not None:
            raise self.merkzettel_fehler
        return MERKZETTEL_ID


@pytest.fixture
def fake_api(monkeypatch) -> FalscheApi:
    """FalscheApi; dazu zaehlt sie die Aufrufe von claw.werkzeuge.plan_vorschlagen (kein Netz)."""
    from spaces.marketing.claw import werkzeuge as claw

    api = FalscheApi()

    def plan_vorschlagen(**kw) -> dict:
        api.plan_aufrufe += 1
        api.aufrufe.append(("plan_vorschlagen", kw.get("firma")))
        return {"ok": True, "id": "p1"}

    monkeypatch.setattr(claw, "plan_vorschlagen", plan_vorschlagen)
    return api


# ─── gebunden ───────────────────────────────────────────────────────────


def test_firma_ist_gebunden_und_unsichtbar():
    fn = gebunden(_probe, "alpha")
    assert fn.__name__ == "_probe" and fn.__doc__ == _probe.__doc__
    sig = inspect.signature(fn)
    assert list(sig.parameters) == ["tage"]
    assert sig.parameters["tage"].default == 30 and sig.parameters["tage"].annotation is int
    assert "firma" not in fn.__annotations__
    assert fn.__annotations__.get("return") is dict
    assert fn(tage=7) == {"ok": True, "firma": "alpha", "tage": 7}
    assert fn() == {"ok": True, "firma": "alpha", "tage": 30}
    # Das Modell kann die Firma nicht setzen: ein mitgegebenes `firma` ist kein Aufruf mit beta.
    falsch = fn(firma="beta", tage=7)
    assert falsch["ok"] is False and "beta" not in json.dumps(falsch)


def test_werkzeug_das_wirft_antwortet_ok_false(caplog):
    def wirft(firma: str) -> dict:
        """Wirft."""
        raise RuntimeError(f"Verbindung mit X-Bild-Key {SCHLUESSEL} gescheitert")

    def kein_objekt(firma: str) -> dict:
        """Liefert eine Liste."""
        return ["nicht", "ein", "objekt"]

    with caplog.at_level(logging.DEBUG):
        a = gebunden(wirft, "alpha")()
        b = gebunden(kein_objekt, "alpha")()
    assert a == {"ok": False, "fehler": KEINE_ANTWORT}
    assert b == {"ok": False, "fehler": KEINE_ANTWORT}
    assert SCHLUESSEL not in caplog.text
    assert "RuntimeError" in caplog.text


def test_angelegt_wird_gemeldet():
    eintrag = {"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"}, "titel": "Probe"}

    def legt_an(firma: str) -> dict:
        """Legt etwas an."""
        return {"ok": True, "angelegt": eintrag}

    def scheitert(firma: str) -> dict:
        """Legt nichts an."""
        return {"ok": False, "fehler": "nein", "angelegt": eintrag}

    gemeldet: list[dict] = []
    assert gebunden(legt_an, "alpha", gemeldet.append)() == {"ok": True, "angelegt": eintrag}
    assert gemeldet == [eintrag]
    gebunden(scheitert, "alpha", gemeldet.append)()
    assert gemeldet == [eintrag]          # ohne ok kein Melden

    def melden_wirft(_eintrag: dict) -> None:
        raise OSError(f"Netz weg {SCHLUESSEL}")

    assert gebunden(legt_an, "alpha", melden_wirft)() == {"ok": True, "angelegt": eintrag}


def test_angelegt_geht_ueber_die_api_zur_bitte(monkeypatch):
    from spaces.marketing.claw import werkzeuge as claw

    gesehen: dict = {}

    def plan_vorschlagen(**kw) -> dict:
        gesehen.update(kw)
        return {"ok": True, "id": "p1"}

    monkeypatch.setattr(claw, "plan_vorschlagen", plan_vorschlagen)
    api = FalscheApi()
    fns = {f.__name__: f for f in werkzeuge("alpha", "plan", BITTE_ID, "leiste", api)}
    antwort = fns["plan_vorschlagen"](datum="2027-05-03", art="post", titel="Probe")
    assert antwort["ok"] is True
    assert gesehen["firma"] == "alpha"
    assert api.aufrufe == [("schreibt", BITTE_ID),
                           ("angelegt", BITTE_ID, {"bereich": "plan",
                                                   "bezug": {"bereich": "plan", "monat": "2027-05"},
                                                   "titel": "Probe"})]


# ─── Schreiben nur angemeldet, Stopp ────────────────────────────────────


def test_gebunden_meldet_vor_dem_schreiben():
    reihe: list[str] = []

    def schreibt_etwas(firma: str, titel: str) -> dict:
        """Schreibt etwas."""
        reihe.append("fn")
        return {"ok": True}

    fn = gebunden(schreibt_etwas, "alpha", vor_schreiben=lambda: reihe.append("vor"))
    assert list(inspect.signature(fn).parameters) == ["titel"]
    assert fn(titel="x") == {"ok": True}
    assert reihe == ["vor", "fn"]


@pytest.mark.parametrize("fehler", [ApiFehler(409, "Bitte ist gestoppt"), OSError(f"Netz weg {SCHLUESSEL}")])
def test_gebunden_nach_stopp_ruft_fn_nicht(caplog, fehler):
    gerufen: list = []

    def schreibt_etwas(firma: str) -> dict:
        """Schreibt etwas."""
        gerufen.append(firma)
        return {"ok": True}

    def vor() -> None:
        raise fehler

    with caplog.at_level(logging.DEBUG):
        antwort = gebunden(schreibt_etwas, "alpha", vor_schreiben=vor)()
    assert antwort == {"ok": False, "fehler": chat_werkzeuge.GESTOPPT}
    assert gerufen == []
    assert SCHLUESSEL not in caplog.text


def test_gestoppt_wortlaut():
    assert chat_werkzeuge.GESTOPPT == "Die Bitte wurde gestoppt oder ist abgelaufen; es wurde nichts angelegt."
    assert chat_werkzeuge.SCHREIBEND == frozenset({"plan_vorschlagen", "video_wunsch_eintragen",
                                                   "video_ton_vormerken"})


def test_schreibend_nach_stopp_ruft_nichts(fake_api):
    fake_api.schreibt_wirft = True
    w = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "plan", BITTE_ID, "leiste", fake_api)}
    assert w["plan_vorschlagen"](datum="2027-01-05", art="post", titel="X") == \
        {"ok": False, "fehler": chat_werkzeuge.GESTOPPT}
    assert fake_api.plan_aufrufe == 0
    assert fake_api.aufrufe == [("schreibt", BITTE_ID)]          # kein angelegt


def test_schreibend_meldet_sich_vor_dem_schreiben(fake_api):
    w = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "plan", BITTE_ID, "leiste", fake_api)}
    assert w["plan_vorschlagen"](datum="2027-01-05", art="post", titel="X")["ok"] is True
    assert [a[0] for a in fake_api.aufrufe] == ["schreibt", "plan_vorschlagen", "angelegt"]
    assert fake_api.plan_aufrufe == 1


def test_lesende_werkzeuge_melden_kein_schreiben(monkeypatch, fake_api):
    _api_antwortet(monkeypatch, 200, json.dumps({"eintraege": []}))
    w = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "plan", BITTE_ID, "leiste", fake_api)}
    fake_api.schreibt_wirft = True                          # auch nach einem Stopp darf gelesen werden
    assert w["plan_lesen"](tage=7)["ok"] is True
    assert w["kampagnen_lesen"]()["ok"] is True
    assert fake_api.aufrufe == []
    assert not (chat_werkzeuge.SCHREIBEND & {"plan_lesen", "marke_lesen", "kampagnen_lesen", "merkzettel_lesen"})


def test_jedes_bereichswerkzeug_ist_schreibend_und_feste_nur_lesend():
    """Waechter fuer SCHREIBEND (feste Namensliste): ein Werkzeug, das spaeter in `Bereich.werkzeuge` dazukommt,
    muss hier eingetragen werden, sonst liefe es ohne Anmeldung des Schreibens. Die festen Werkzeuge (jede Seite)
    lesen nur: Name `*_lesen` oder `wartet_auf_dich`."""
    bereichs = {fn.__name__ for b in BEREICHE.values() for fn in b.werkzeuge}
    assert bereichs, "kein Bereich meldet ein eigenes Werkzeug an"
    assert bereichs <= chat_werkzeuge.SCHREIBEND, sorted(bereichs - chat_werkzeuge.SCHREIBEND)
    for b in BEREICHE.values():
        for fn in b.fest:
            assert fn.__name__.endswith("_lesen") or fn.__name__ == "wartet_auf_dich", (b.name, fn.__name__)
            assert fn.__name__ not in chat_werkzeuge.SCHREIBEND, fn.__name__


@pytest.mark.parametrize("ziel", ["allgemein", "plan", "marke", "merkzettel", "gibt-es-nicht"])
def test_uebergeben_an_falsches_ziel_meldet_kein_schreiben(fake_api, ziel):
    """Ein Ziel, das der Verteiler ablehnt (f_ziel), wird vor `schreibt` geprueft: die Bitte gilt danach nicht als
    geschrieben (sonst endete sie spaeter als "Unterbrochen, nachdem schon etwas angelegt wurde")."""
    ueb = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "plan", BITTE_ID, "leiste",
                                                           fake_api)}[UEBERGEBEN]
    assert ueb(bereich=ziel, bitte="Einen Post vorschlagen") == \
        {"ok": False, "fehler": "Dorthin kann diese Runde nicht übergeben"}
    assert fake_api.aufrufe == []                                # kein schreibt, kein uebergeben


@pytest.mark.parametrize("bitte,grund", [("   ", "f_leer"), ("x" * 2001, "f_zu_lang"), ("/hilfe", "f_befehl")],
                         ids=["leer", "zu_lang", "befehl"])
def test_uebergeben_ungueltiger_text_meldet_kein_schreiben(fake_api, bitte, grund):
    from spaces.marketing.api import chat_bitten
    ueb = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "allgemein", BITTE_ID, "leiste",
                                                           fake_api)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte=bitte) == {"ok": False, "fehler": chat_bitten.UEBERGABE_ABGELEHNT[grund]}
    assert fake_api.aufrufe == []


def test_uebergeben_aus_einer_uebergabe_meldet_kein_schreiben(fake_api):
    ueb = chat_werkzeuge._uebergeben_bauen("allgemein", BITTE_ID, fake_api, quelle="uebergabe")
    assert ueb(bereich="plan", bitte="Einen Post vorschlagen") == \
        {"ok": False, "fehler": "Aus einer Übergabe wird nicht weiter übergeben"}
    assert fake_api.aufrufe == []


def test_uebergeben_nach_stopp_legt_keine_kind_bitte_an(fake_api):
    fake_api.schreibt_wirft = True
    ueb = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "allgemein", BITTE_ID, "leiste",
                                                           fake_api)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="Einen Post vorschlagen") == {"ok": False, "fehler": chat_werkzeuge.GESTOPPT}
    assert fake_api.aufrufe == [("schreibt", BITTE_ID)]          # kein uebergeben


def test_uebergeben_meldet_sich_vor_der_uebergabe(fake_api):
    ueb = {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", "allgemein", BITTE_ID, "leiste",
                                                           fake_api)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="Einen Post vorschlagen")["ok"] is True
    assert [a[0] for a in fake_api.aufrufe] == ["schreibt", "uebergeben"]


# ─── merkzettel_vorschlagen ─────────────────────────────────────────────

MERKZETTEL_DOKU = ("Schlägt einen kurzen Eintrag für den Merkzettel der Firma vor (höchstens 300 Zeichen), etwa eine "
                   "Vorliebe des Betreibers. Er gilt erst, wenn der Betreiber ihn auf der Merkzettel-Seite annimmt.")


def _merkzettel(api, bereich: str = "plan", quelle: str = "leiste"):
    return {f.__name__: f for f in chat_werkzeuge.werkzeuge("firma-a", bereich, BITTE_ID, quelle,
                                                            api)}["merkzettel_vorschlagen"]


def test_merkzettel_vorschlagen_form():
    mz = _merkzettel(FalscheApi())
    assert list(inspect.signature(mz).parameters) == ["text"]
    assert inspect.signature(mz).parameters["text"].annotation in (str, "str")
    assert mz.__doc__ == MERKZETTEL_DOKU


def test_merkzettel_vorschlagen_meldet_angelegt(fake_api):
    text = "Der Betreiber mag kurze Betreffzeilen ohne Ausrufezeichen. " * 3
    antwort = _merkzettel(fake_api)(text=text)
    assert antwort["ok"] is True
    assert "Merkzettel" in antwort["hinweis"]
    assert fake_api.aufrufe == [
        ("merkzettel", BITTE_ID, text),
        ("angelegt", BITTE_ID, {"bereich": "merkzettel", "bezug": {"bereich": "merkzettel"},
                                "titel": text[:80]}),
    ]
    # die DB meldet die Bitte selbst als geschrieben (110): kein schreibt davor
    assert ("schreibt", BITTE_ID) not in fake_api.aufrufe


def test_merkzettel_vorschlagen_nach_stopp_gestoppt():
    api = FalscheApi(merkzettel_fehler=ApiFehler(409, "Bitte ist gestoppt"))
    assert _merkzettel(api)(text="Kurze Betreffzeilen") == {"ok": False, "fehler": chat_werkzeuge.GESTOPPT}
    assert [a[0] for a in api.aufrufe] == ["merkzettel"]          # nichts gemeldet


def test_merkzettel_vorschlagen_zu_lang_oder_voll_nennt_den_grund():
    for grund in ("Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen.", "Merkzettel: Höchstens 50 Einträge je Firma."):
        api = FalscheApi(merkzettel_fehler=ApiFehler(422, grund))
        assert _merkzettel(api)(text="x") == {"ok": False, "fehler": grund}
        assert [a[0] for a in api.aufrufe] == ["merkzettel"]


def test_merkzettel_vorschlagen_anderer_fehler_ohne_rohtext(caplog):
    api = FalscheApi(merkzettel_fehler=OSError(f"Netz weg {SCHLUESSEL}"))
    with caplog.at_level(logging.DEBUG):
        assert _merkzettel(api)(text="x") == {"ok": False, "fehler": KEINE_ANTWORT}
    assert SCHLUESSEL not in caplog.text
    api = FalscheApi(merkzettel_fehler=ApiFehler(500, ""))
    assert _merkzettel(api)(text="x") == {"ok": False, "fehler": KEINE_ANTWORT}


def test_merkzettel_vorschlagen_auch_in_der_uebergabe_runde(fake_api):
    assert _merkzettel(fake_api, "newsletter", "uebergabe")(text="Du statt Sie")["ok"] is True


def test_merkzettel_kein_uebergabeziel(fake_api):
    assert "merkzettel" not in chat_werkzeuge._uebergeben_bauen("plan", BITTE_ID, fake_api).__doc__
    assert "Merkzettel" not in chat_werkzeuge._uebergeben_bauen("allgemein", BITTE_ID, fake_api).__doc__


# ─── Rohtext der Marketing-API (M4) ─────────────────────────────────────


def _api_antwortet(monkeypatch, status: int | None, rumpf: str = "") -> list[dict]:
    """Ersetzt den einzigen Netzgriff von claw.werkzeuge; status None -> Netzfehler mit Rohtext."""
    from spaces.marketing.claw import werkzeuge as claw

    aufrufe: list[dict] = []

    def roh(url, daten, kopf):
        aufrufe.append({"url": url, "kopf": dict(kopf)})
        if status is None:
            raise OSError(f"Verbindung zu 10.0.0.9 verweigert {rumpf}")
        return status, rumpf
    monkeypatch.setattr(claw, "_roh_anfrage", roh)
    return aufrufe


def _plan_werkzeuge() -> dict:
    return {f.__name__: f for f in werkzeuge("alpha", "plan", BITTE_ID, "leiste", FalscheApi())}


ROHTEXT = "Traceback interner-pfad C:/dienst/geheim.py Zeile 42"


@pytest.mark.parametrize("status, rumpf", [
    (401, json.dumps({"detail": "X-Agent-Key fehlt oder falsch " + ROHTEXT})),
    (403, json.dumps({"detail": ROHTEXT})),
    (404, json.dumps({"detail": ROHTEXT})),        # plan_lesen ist eine Liste: 404 = Stoerung; Stueck siehe unten
    (500, "<html>" + ROHTEXT + "</html>"),
    (503, json.dumps({"detail": ROHTEXT})),
    (422, json.dumps({"detail": [{"loc": ["body"], "msg": ROHTEXT}]})),   # Liste der Bibliothek: kein Grund
    (422, '{"detail": "abgeschnitten ' + ROHTEXT),                           # kein JSON (gekuerzt)
    (None, ROHTEXT),                                                       # Netz weg
])
def test_rohtext_der_api_wird_ein_fester_satz(monkeypatch, caplog, status, rumpf):
    _api_antwortet(monkeypatch, status, rumpf)
    with caplog.at_level(logging.DEBUG):
        antwort = _plan_werkzeuge()["plan_lesen"](tage=7)
    assert antwort == {"ok": False, "fehler": KEINE_ANTWORT}
    assert ROHTEXT not in caplog.text and "10.0.0.9" not in caplog.text
    assert "plan_lesen" in caplog.text            # im Log nur Name und Art des Fehlers


STUECK_HUELLEN = {"kampagne_lesen": "kampagne", "entwurf_lesen": "entwurf", "reel_lesen": "reel",
                  "folge_lesen": "folge", "video_lesen": "video"}
STUECK_ID = "0b6c3f1e-9a4d-4c2e-8f10-1a2b3c4d5e6f"
NICHT_DA = "Das gibt es nicht oder nicht mehr unter den letzten Einträgen; nimm eine id aus der Liste."


@pytest.mark.parametrize("name, parameter", sorted(STUECK_HUELLEN.items()))
def test_stueck_nicht_da_ist_ein_fester_satz_keine_stoerung(monkeypatch, caplog, name, parameter):
    """Anders als oben (404 einer Liste = Stoerung): fehlt ein Stueck, sagt das Werkzeug "gibt es nicht", ohne den
    Rohtext des Grundes."""
    _api_antwortet(monkeypatch, 404, json.dumps({"detail": "Dieses Reel ist nicht unter den letzten " + ROHTEXT}))
    with caplog.at_level(logging.DEBUG):
        antwort = _plan_werkzeuge()[name](**{parameter: STUECK_ID})
    assert antwort == {"ok": False, "fehler": NICHT_DA}
    assert ROHTEXT not in caplog.text


@pytest.mark.parametrize("name, parameter", sorted(STUECK_HUELLEN.items()))
def test_stueck_andere_fehler_bleiben_stoerung(monkeypatch, name, parameter):
    _api_antwortet(monkeypatch, 500, "<html>" + ROHTEXT + "</html>")
    assert _plan_werkzeuge()[name](**{parameter: STUECK_ID}) == {"ok": False, "fehler": KEINE_ANTWORT}


@pytest.mark.parametrize("status", [400, 422])
def test_grund_einer_pruefung_bleibt_lesbar(monkeypatch, status):
    """Eine 4xx-Pruefung der API mit einem Satz in `detail` sagt dem Modell, was es am Aufruf aendern muss."""
    _api_antwortet(monkeypatch, status, json.dumps({"detail": "datum muss JJJJ-MM-TT sein"}))
    antwort = _plan_werkzeuge()["plan_vorschlagen"](datum="3. Mai", art="post", titel="Probe")
    assert antwort == {"ok": False, "fehler": "datum muss JJJJ-MM-TT sein"}


def test_grund_ohne_steuerzeichen_und_gekuerzt(monkeypatch):
    # Rumpf unter den 300 Zeichen, die claw.werkzeuge weitergibt, der Satz selbst ueber GRUND_MAX
    _api_antwortet(monkeypatch, 422, json.dumps({"detail": "titel:\x07 1 bis 120 Zeichen" + "x" * 230}))
    fehler = _plan_werkzeuge()["plan_vorschlagen"](datum="2027-05-03", art="post", titel="Probe")["fehler"]
    assert fehler.startswith("titel: 1 bis 120 Zeichen") and "\x07" not in fehler
    assert len(fehler) <= chat_werkzeuge.GRUND_MAX


def test_eigene_meldungen_der_werkzeuge_bleiben(monkeypatch):
    aufrufe = _api_antwortet(monkeypatch, 200, "{}")
    from spaces.marketing.chat import werkzeuge as chat

    assert gebunden(chat.plan_lesen, "")() == {"ok": False, "fehler": "Keine Firma gebunden."}
    assert _plan_werkzeuge()["plan_vorschlagen"](datum="2027-05-03", art="post", titel="  ") == \
        {"ok": False, "fehler": "Der Titel ist leer."}
    assert aufrufe == []                          # beides scheitert vor dem Netz


# ─── namen / werkzeuge ──────────────────────────────────────────────────


def test_nur_der_satz_des_bereichs():
    plan, reels = namen("plan"), namen("reels")
    assert "plan_vorschlagen" in plan and "plan_vorschlagen" not in reels
    for n in ("plan_lesen", "marke_lesen", UEBERGEBEN):
        assert n in plan and n in reels
    assert plan[-1] == UEBERGEBEN
    with pytest.raises(KeyError):
        namen("gibt_es_nicht")
    fns = werkzeuge("alpha", "plan", BITTE_ID, "leiste", FalscheApi())
    assert tuple(f.__name__ for f in fns) == plan
    for f in fns:
        assert "firma" not in inspect.signature(f).parameters


@pytest.mark.parametrize("quelle", ["leiste", "uebergabe"])
@pytest.mark.parametrize("bereich", sorted(BEREICHE))
def test_werkzeuge_jedes_bereichs_lassen_sich_bauen(bereich, quelle):
    """Nur bauen, kein Server: eine Anmerkung, die sich nicht aufloesen laesst (eval_str), faellt hier auf."""
    fns = werkzeuge("alpha", bereich, BITTE_ID, quelle, FalscheApi())
    assert tuple(f.__name__ for f in fns) == namen(bereich, quelle)
    for f in fns:
        sig = inspect.signature(f)
        assert "firma" not in sig.parameters and "firma" not in f.__annotations__


LESE_HUELLEN = ("kampagnen_lesen", "kampagne_lesen", "newsletter_lesen", "entwurf_lesen", "reels_lesen",
               "reel_lesen", "podcast_lesen", "folge_lesen", "videos_lesen", "video_lesen", "wartet_auf_dich",
               "merkzettel_lesen")


def test_lese_werkzeuge_auf_jeder_seite():
    for b in ("allgemein", "plan", "newsletter", "reels", "podcast", "werkbank", "merkzettel"):
        assert {"video_lesen", "wartet_auf_dich", "merkzettel_lesen", "folge_lesen"} <= set(chat_werkzeuge.namen(b))
        assert set(LESE_HUELLEN) <= set(chat_werkzeuge.namen(b)), b


def test_namen_reihenfolge_endet_mit_merkzettel_und_uebergeben():
    assert chat_werkzeuge.namen("plan")[-2:] == ("merkzettel_vorschlagen", "uebergeben")
    assert chat_werkzeuge.namen("plan", "uebergabe")[-1] == "merkzettel_vorschlagen"
    assert chat_werkzeuge.namen("plan") == ("plan_vorschlagen", *LESE_HUELLEN, "marke_lesen", "plan_lesen",
                                            "merkzettel_vorschlagen", "uebergeben")
    assert chat_werkzeuge.namen("reels", "uebergabe") == (*LESE_HUELLEN, "marke_lesen", "plan_lesen",
                                                          "merkzettel_vorschlagen")


def test_uebergabe_runde_kann_nicht_uebergeben():
    assert UEBERGEBEN not in namen("plan", "uebergabe")
    assert namen("plan", "uebergabe") == namen("plan")[:-1]
    assert namen("plan", "uebergabe")[-1] == "merkzettel_vorschlagen"
    fns = werkzeuge("alpha", "plan", BITTE_ID, "uebergabe", FalscheApi())
    assert UEBERGEBEN not in [f.__name__ for f in fns]


def test_uebergeben_ruft_die_api_mit_der_bitte():
    api = FalscheApi()
    fns = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", api)}
    ueb = fns[UEBERGEBEN]
    assert list(inspect.signature(ueb).parameters) == ["bereich", "bitte"]
    for name in ("plan", "reels", "podcast"):
        assert name in ueb.__doc__
    assert "höchstens einmal je Antwort" in ueb.__doc__
    antwort = ueb(bereich="plan", bitte="Einen Post zum Sommerfest vorschlagen")
    assert antwort["ok"] is True and "Vorschlag" in antwort["hinweis"]
    assert api.aufrufe == [("schreibt", BITTE_ID),
                           ("uebergeben", BITTE_ID, "plan", "Einen Post zum Sommerfest vorschlagen")]

    abgelehnt = FalscheApi(ApiFehler(422, "Dorthin kann diese Runde nicht übergeben"))
    ueb = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", abgelehnt)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="x") == {"ok": False, "fehler": "Dorthin kann diese Runde nicht übergeben"}

    kaputt = FalscheApi(OSError(f"Netz weg {SCHLUESSEL}"))
    ueb = {f.__name__: f for f in werkzeuge("alpha", "allgemein", BITTE_ID, "leiste", kaputt)}[UEBERGEBEN]
    assert ueb(bereich="plan", bitte="x") == {"ok": False, "fehler": KEINE_ANTWORT}


@pytest.mark.parametrize("eigener", sorted(n for n, b in BEREICHE.items() if b.platz != "marke"))
def test_uebergeben_nennt_die_marke_nicht_als_ziel(eigener):
    """Eine Uebergabe an die Marke kaeme beim Marken-Arbeiter als Worte des Betreibers an (Stufe 1: gesperrt).
    Die Beschreibung nennt sie nicht als Ziel und sagt dem Modell, was der Betreiber stattdessen tut."""
    ueb = {f.__name__: f for f in werkzeuge("alpha", eigener, BITTE_ID, "leiste", FalscheApi())}[UEBERGEBEN]
    ziele = ueb.__doc__.split("bereich: einer von ", 1)[1].split(".\n", 1)[0]
    for name, b in BEREICHE.items():
        if b.platz == "marke" or not b.uebergabe:
            assert f"{name} (" not in ziele, name
        elif name not in ("allgemein", eigener):
            assert f"{name} ({b.titel['de']})" in ziele, name
    assert MARKE_HINWEIS in ueb.__doc__
    assert MARKE_HINWEIS == ("Wünsche zur Marke sagt der Betreiber auf der Markenseite selbst; dorthin übergibst "
                             "du nichts.")


# ─── Werkzeuge fuer das offene Video ────────────────────────────────────

WERK = "0b6c3f1e-9a4d-4c2e-8f10-1a2b3c4d5e6f"
VIDEO_BEZUG = {"bereich": "werkbank", "werk": WERK}
VIDEO_WERKZEUGE = ("video_wunsch_eintragen", "video_ton_vormerken")
VIDEO_AUFRUFE = [("video_wunsch_eintragen", {"szenen": [3], "wunsch": "Kürzer"}),
                 ("video_ton_vormerken", {"szenen": [3]})]


def _video_werkzeuge(api=None) -> dict:
    return {f.__name__: f for f in werkzeuge("alpha", "werkbank", BITTE_ID, "leiste", api or FalscheApi(),
                                             VIDEO_BEZUG)}


def test_werkzeuge_nur_auf_der_pruefseite():
    ohne = namen("werkbank")
    assert namen("werkbank", "leiste", VIDEO_BEZUG) == (*VIDEO_WERKZEUGE, *ohne)
    assert not set(VIDEO_WERKZEUGE) & set(ohne)
    for bezug in (None, {}, "kaputt", {"bereich": "werkbank", "werk": "kein-uuid"},
                  {**VIDEO_BEZUG, "monat": "2027-05"}):
        assert namen("werkbank", "leiste", bezug) == ohne, bezug
        gebaut = werkzeuge("alpha", "werkbank", BITTE_ID, "leiste", FalscheApi(), bezug)
        assert tuple(f.__name__ for f in gebaut) == ohne, bezug
    assert namen("plan", "leiste", VIDEO_BEZUG) == namen("plan")
    assert namen("werkbank", "uebergabe", VIDEO_BEZUG) == namen("werkbank", "uebergabe")


def test_werk_und_firma_in_keinem_schema():
    pytest.importorskip("mcp")
    import anyio
    from mcp.server.fastmcp import FastMCP

    from spaces.marketing.claw.mcp_huelle import im_thread

    server = FastMCP("probe")
    for fn in _video_werkzeuge().values():
        server.tool()(im_thread(fn))
    schemata = {t.name: t.inputSchema for t in anyio.run(server.list_tools)}
    assert tuple(schemata) == namen("werkbank", "leiste", VIDEO_BEZUG)
    for name, schema in schemata.items():
        assert not {"firma", "werk"} & set(schema["properties"]), name
        assert "firma" not in json.dumps(schema) and WERK not in json.dumps(schema), name
    wunsch, ton = (schemata[n] for n in VIDEO_WERKZEUGE)
    assert list(wunsch["properties"]) == ["szenen", "wunsch", "ersetzen", "bisher"]
    assert wunsch["required"] == ["szenen", "wunsch"]
    assert wunsch["properties"]["szenen"]["items"] == {"type": "integer"}
    assert list(ton["properties"]) == ["szenen", "zuruecknehmen"] and ton["required"] == ["szenen"]


@pytest.mark.parametrize("name, kw", VIDEO_AUFRUFE)
def test_eigenes_werk_im_aufruf_abgewiesen(monkeypatch, name, kw):
    aufrufe, api = _api_antwortet(monkeypatch, 200, json.dumps({"ok": True, "szenen": [{"nr": 3}]})), FalscheApi()
    fn = _video_werkzeuge(api)[name]
    for eigenes in ({"werk": STUECK_ID}, {"firma": "beta"}):
        assert fn(**kw, **eigenes) == {"ok": False, "fehler": KEINE_ANTWORT}
    assert aufrufe == [] and api.aufrufe == []


@pytest.mark.parametrize("name, kw", VIDEO_AUFRUFE)
def test_eigenes_werk_faellt_im_protokoll_weg(monkeypatch, name, kw):
    """Ueber das Protokoll kommt es gar nicht erst an: der Aufruf laeuft am offenen Video der eigenen Firma."""
    pytest.importorskip("mcp")
    import anyio
    from mcp.server.fastmcp import FastMCP

    from spaces.marketing.claw.mcp_huelle import im_thread

    fremdes = "7d8e9f00-1122-4334-8556-778899aabbcc"
    aufrufe = _api_antwortet(monkeypatch, 200, json.dumps({"ok": True, "szenen": [{"nr": 3}]}))
    server = FastMCP("probe")
    for fn in _video_werkzeuge().values():
        server.tool()(im_thread(fn))
    anyio.run(server.call_tool, name, {**kw, "werk": fremdes, "firma": "beta"})
    (aufruf,) = aufrufe
    assert f"/api/agent/chat/werkbank/{WERK}/" in aufruf["url"] and aufruf["url"].endswith("?firma=alpha")
    assert fremdes not in json.dumps(aufruf) and "beta" not in json.dumps(aufruf)


@pytest.mark.parametrize("name, kw", VIDEO_AUFRUFE)
def test_video_werkzeug_schreibt_am_gebundenen_video(monkeypatch, name, kw):
    aufrufe, api = _api_antwortet(monkeypatch, 200, json.dumps({"ok": True, "szenen": [{"nr": 3}]})), FalscheApi()
    assert _video_werkzeuge(api)[name](**kw)["ok"] is True
    (aufruf,) = aufrufe
    assert f"/api/agent/chat/werkbank/{WERK}/" in aufruf["url"] and aufruf["url"].endswith("?firma=alpha")
    assert api.aufrufe == [("schreibt", BITTE_ID), ("angelegt", BITTE_ID, {
        "bereich": "werkbank", "bezug": VIDEO_BEZUG, "titel": "Szene 3"})]


@pytest.mark.parametrize("name, kw", VIDEO_AUFRUFE)
def test_nach_stopp_nichts_eingetragen(monkeypatch, name, kw):
    aufrufe, api = _api_antwortet(monkeypatch, 200, "{}"), FalscheApi()
    api.schreibt_wirft = True
    assert _video_werkzeuge(api)[name](**kw) == {"ok": False, "fehler": chat_werkzeuge.GESTOPPT}
    assert aufrufe == [] and api.aufrufe == [("schreibt", BITTE_ID)]


@pytest.mark.parametrize("name, kw", VIDEO_AUFRUFE)
def test_409_satz_kommt_beim_modell_an(monkeypatch, name, kw):
    from spaces.marketing.api import werkbank

    for satz in (werkbank.GESENDET_SATZ, werkbank.BEENDET_SATZ):
        api = FalscheApi()
        _api_antwortet(monkeypatch, 409, json.dumps({"detail": satz}, ensure_ascii=False))
        assert _video_werkzeuge(api)[name](**kw) == {"ok": False, "fehler": satz}
        assert [a[0] for a in api.aufrufe] == ["schreibt"]                    # nichts als angelegt gemeldet


def test_ablehnung_behaelt_den_ganzen_inhalt(monkeypatch):
    szenen = [{"nr": 3, "wunsch": "ü" * 2000}]
    _api_antwortet(monkeypatch, 200, json.dumps({"ok": False, "grund": "Nicht eingetragen.", "szenen": szenen}))
    api = FalscheApi()
    antwort = _video_werkzeuge(api)["video_wunsch_eintragen"](szenen=[3], wunsch="Neu", ersetzen=True, bisher="alt")
    assert antwort == {"ok": False, "fehler": "Nicht eingetragen.", "szenen": szenen}
    assert [a[0] for a in api.aufrufe] == ["schreibt"]


@pytest.mark.parametrize("rumpf", ["{}", "[]", "null", '{"ok": false}', '{"ok": true}'])
def test_unverstaendliche_antwort_ist_kein_erfolg(monkeypatch, rumpf):
    _api_antwortet(monkeypatch, 200, rumpf)
    api = FalscheApi()
    assert _video_werkzeuge(api)["video_ton_vormerken"](szenen=[3]) == {"ok": False, "fehler": KEINE_ANTWORT}
    assert [a[0] for a in api.aufrufe] == ["schreibt"]


def test_video_lesen_gibt_lange_entwuerfe_ganz_weiter(monkeypatch):
    werk = {"werk": {"szenen": [{"nr": n, "wunsch_entwurf": "ß" * 2000} for n in range(1, 16)]}, "gekuerzt": False}
    _api_antwortet(monkeypatch, 200, json.dumps(werk))
    assert _video_werkzeuge()["video_lesen"](video=WERK) == {"ok": True, "daten": werk}


# ─── main ───────────────────────────────────────────────────────────────

_VOLL = {"MK_CHAT_FIRMA": "alpha", "MK_CHAT_BEREICH": "plan", "MK_CHAT_BEZUG": '{"bereich": "plan"}',
         "MK_CHAT_BITTE": BITTE_ID}


@pytest.mark.parametrize("aenderung", [
    {"MK_CHAT_FIRMA": None}, {"MK_CHAT_BEREICH": None}, {"MK_CHAT_BEZUG": None}, {"MK_CHAT_BITTE": None},
    {"MK_CHAT_FIRMA": "  "}, {"MK_CHAT_BEREICH": "gibt_es_nicht"},
    {"MARKETING_BILD_URL": None}, {"MARKETING_BILD_KEY": None},
])
def test_main_ohne_angaben_endet_mit_2(monkeypatch, capsys, tmp_path, aenderung):
    monkeypatch.setattr(chat_werkzeuge, "umgebung_laden", lambda: None)
    monkeypatch.setattr(chat_werkzeuge, "ENV_DATEI", tmp_path / "gibt-es-nicht.env")   # nie die echte .env
    angemeldet: list = []
    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", lambda *a, **k: angemeldet.append(a) or [])
    umgebung = {**_VOLL, "MK_CHAT_QUELLE": None, "MARKETING_BILD_URL": "http://127.0.0.1:9",
                "MARKETING_BILD_KEY": SCHLUESSEL, **aenderung}
    for k, v in umgebung.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit) as ende:
        chat_werkzeuge.main()
    assert ende.value.code == 2
    assert angemeldet == []
    aus = capsys.readouterr()
    assert aus.out == ""
    assert len(aus.err.strip().splitlines()) == 1
    assert SCHLUESSEL not in aus.err


@pytest.mark.parametrize("bezug, da", [
    (json.dumps({"bereich": "werkbank", "werk": WERK, "szene": 3}), True),
    (json.dumps({"bereich": "werkbank"}), False), (json.dumps({"bereich": "werkbank", "werk": "kaputt"}), False),
    (json.dumps({"bereich": "werkbank", "werk": WERK, "monat": "2027-05"}), False),
    ("{kein json", False), ("[" * 5000, False), ("5", False)])
def test_main_nimmt_das_video_aus_dem_bezug(monkeypatch, tmp_path, bezug, da):
    """Ein unbrauchbarer Bezug kostet nur die Werkzeuge fuer das Video, der Server laeuft weiter."""
    monkeypatch.setattr(chat_werkzeuge, "umgebung_laden", lambda: None)
    monkeypatch.setattr(chat_werkzeuge, "ENV_DATEI", tmp_path / "gibt-es-nicht.env")
    for k, v in {**_VOLL, "MK_CHAT_BEREICH": "werkbank", "MK_CHAT_BEZUG": bezug, "MK_CHAT_QUELLE": "leiste",
                 "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": SCHLUESSEL}.items():
        monkeypatch.setenv(k, v)
    gebaut: list[list[str]] = []

    def merken(*a, **kw):
        gebaut.append([f.__name__ for f in werkzeuge(*a, **kw)])
        raise _Halt
    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", merken)
    with pytest.raises(_Halt):
        chat_werkzeuge.main()
    assert gebaut == [[*(VIDEO_WERKZEUGE if da else ()), *namen("werkbank")]]


API_WERTE = {"MARKETING_API_KEY": "api-erfunden-5e61b7", "MARKETING_AGENT_KEY": "agent-erfunden-2c84d0"}
# steht in der Datei, wird aber nicht geladen (claw/server.py laedt die Adresse auch nicht)
DATEI_URL = {"MARKETING_API_URL": "http://127.0.0.1:5999"}
VORGABE_URL = "http://127.0.0.1:5510"          # Vorgabe in claw/werkzeuge.py:_api


def _server_namen() -> tuple[str, ...]:
    """_ENV_KEYS aus claw/server.py, aus dem Quelltext gelesen (der Import haette Nebenwirkungen)."""
    import ast

    from spaces.marketing.claw import chat_werkzeuge as cw
    baum = ast.parse((Path(cw.__file__).parent / "server.py").read_text(encoding="utf-8"))
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign) and any(getattr(z, "id", "") == "_ENV_KEYS" for z in knoten.targets):
            return tuple(ast.literal_eval(knoten.value))
    raise AssertionError("_ENV_KEYS fehlt in claw/server.py")


def test_namen_wie_der_agenten_server():
    """Kein Name, den claw/server.py nicht auch laedt; die Adresse der API laedt keiner der beiden."""
    assert chat_werkzeuge.API_NAMEN == ("MARKETING_API_KEY", "MARKETING_AGENT_KEY")
    assert set(chat_werkzeuge.API_NAMEN) <= set(_server_namen())
    assert "MARKETING_API_URL" not in _server_namen()


def _ungesetzt(monkeypatch, *namen_: str) -> None:
    """Erst setzen, dann loeschen: so stellt monkeypatch am Ende auch einen vom Lader gesetzten Wert zurueck."""
    for n in namen_:
        monkeypatch.setenv(n, "vorher")
        monkeypatch.delenv(n)


def _env_datei(tmp_path: Path, werte: dict) -> Path:
    datei = tmp_path / "probe.env"
    datei.write_text("# erfunden\nANDERES=1\n" + "".join(f'{k}="{v}"\n' for k, v in werte.items()), encoding="utf-8")
    return datei


class _Halt(Exception):
    pass


def test_main_laedt_die_api_schluessel_vor_den_werkzeugen(monkeypatch, capsys, caplog, tmp_path):
    """Die Werkzeuge rufen claw.werkzeuge._api, das MARKETING_API_KEY/AGENT_KEY nur aus der Umgebung liest.
    main() laedt sie wie claw/server.py aus der .env (hier eine Temp-Datei), bevor die Werkzeuge entstehen. Die
    Adresse aus der Datei bleibt liegen: ohne Wert in der Umgebung gilt die Vorgabe, wie beim Agenten-Server."""
    from spaces.marketing.claw import werkzeuge as claw

    _ungesetzt(monkeypatch, *API_WERTE, *DATEI_URL)
    monkeypatch.setattr(chat_werkzeuge, "ENV_DATEI", _env_datei(tmp_path, {**DATEI_URL, **API_WERTE}))
    monkeypatch.setattr(chat_werkzeuge, "umgebung_laden", lambda: None)
    for k, v in {**_VOLL, "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": SCHLUESSEL}.items():
        monkeypatch.setenv(k, v)
    gesendet: list[tuple] = []
    monkeypatch.setattr(claw, "_roh_anfrage", lambda url, daten, kopf: gesendet.append((url, dict(kopf))) or
                        (200, json.dumps({"eintraege": []})))

    def werkzeuge_(*a, **kw):
        assert claw.plan_lesen(firma="alpha", tage=7) == {"ok": True, "daten": []}
        raise _Halt
    monkeypatch.setattr(chat_werkzeuge, "werkzeuge", werkzeuge_)
    with caplog.at_level(logging.DEBUG), pytest.raises(_Halt):
        chat_werkzeuge.main()
    (url, kopf), = gesendet
    assert url.startswith(VORGABE_URL + "/api/plan?")
    assert "MARKETING_API_URL" not in os.environ
    assert kopf == {"X-API-Key": API_WERTE["MARKETING_API_KEY"], "X-Agent-Key": API_WERTE["MARKETING_AGENT_KEY"]}
    aus = capsys.readouterr()
    for wert in API_WERTE.values():
        assert wert not in aus.out and wert not in aus.err and wert not in caplog.text


def test_schluessel_laden_ueberschreibt_nichts(monkeypatch, tmp_path):
    datei = _env_datei(tmp_path, {**DATEI_URL, **API_WERTE})
    _ungesetzt(monkeypatch, "MARKETING_API_URL", "MARKETING_AGENT_KEY")
    monkeypatch.setenv("MARKETING_API_KEY", "schon-gesetzt-erfunden")
    chat_werkzeuge.schluessel_laden(datei)
    assert os.environ["MARKETING_API_KEY"] == "schon-gesetzt-erfunden"
    assert os.environ["MARKETING_AGENT_KEY"] == API_WERTE["MARKETING_AGENT_KEY"]
    assert "MARKETING_API_URL" not in os.environ                  # die Zeile in der Datei wird nicht uebernommen
    # eine Adresse aus der Umgebung des Prozesses bleibt
    monkeypatch.setenv("MARKETING_API_URL", "http://127.0.0.1:5888")
    _ungesetzt(monkeypatch, "MARKETING_AGENT_KEY")
    chat_werkzeuge.schluessel_laden(datei)
    assert os.environ["MARKETING_API_URL"] == "http://127.0.0.1:5888"
    assert os.environ["MARKETING_AGENT_KEY"] == API_WERTE["MARKETING_AGENT_KEY"]


def test_schluessel_laden_ohne_datei_und_ohne_luecke_liest_nichts(monkeypatch, tmp_path):
    _ungesetzt(monkeypatch, *API_WERTE)
    chat_werkzeuge.schluessel_laden(tmp_path / "gibt-es-nicht.env")      # keine Datei: still, nichts gesetzt
    assert not any(os.environ.get(k) for k in API_WERTE)
    for k, v in API_WERTE.items():
        monkeypatch.setenv(k, v)
    gelesen: list = []
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **kw: gelesen.append(self) or "")
    chat_werkzeuge.schluessel_laden(_env_datei(tmp_path, {}))
    assert gelesen == [] and chat_werkzeuge.API_NAMEN == tuple(API_WERTE)


# ─── Server als eigener Prozess ─────────────────────────────────────────


@pytest.mark.parametrize("bezug", [{"bereich": "plan"}, VIDEO_BEZUG], ids=["plan", "video"])
def test_server_meldet_genau_die_namen(tmp_path, bezug):
    pytest.importorskip("mcp")
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    umgebung = {**_VOLL, "MK_CHAT_QUELLE": "leiste", "MK_CHAT_BEREICH": bezug["bereich"],
                "MK_CHAT_BEZUG": json.dumps(bezug),
                "MARKETING_BILD_URL": "http://127.0.0.1:9", "MARKETING_BILD_KEY": SCHLUESSEL,
                # alle Namen, die umgebung_laden und schluessel_laden suchen: dann liest der Prozess keine .env
                "FASTEMBED_CACHE_PATH": str(tmp_path), "MARKETING_BILDMODELL": "probe",
                "MARKETING_BILD_ZEITLIMIT_S": "60", **API_WERTE, **DATEI_URL, "PYTHONIOENCODING": "utf-8"}
    parameter = StdioServerParameters(command=sys.executable, args=["-m", "spaces.marketing.claw.chat_werkzeuge"],
                                      env=umgebung, cwd=str(WURZEL))
    fehlerlog = tmp_path / "stderr.txt"

    async def liste():
        with anyio.fail_after(90):      # ein haengender Kindprozess haelt die Suite nicht auf
            with fehlerlog.open("w", encoding="utf-8") as log:
                async with stdio_client(parameter, errlog=log) as (lesen, schreiben):
                    async with ClientSession(lesen, schreiben) as sitzung:
                        init = await sitzung.initialize()
                        return init, (await sitzung.list_tools()).tools

    init, tools = anyio.run(liste)
    assert init.serverInfo.name == SERVER
    assert tuple(t.name for t in tools) == namen(bezug["bereich"], "leiste", bezug)
    eigene = VIDEO_WERKZEUGE if "werk" in bezug else ("plan_vorschlagen",)
    assert {*LESE_HUELLEN, "plan_lesen", "marke_lesen", *eigene, "merkzettel_vorschlagen",
            UEBERGEBEN} == {t.name for t in tools}
    for t in tools:
        assert "firma" not in json.dumps(t.inputSchema), t.name
        assert "firma" not in (t.description or ""), t.name
    fehler = fehlerlog.read_text(encoding="utf-8")
    assert SCHLUESSEL not in fehler and not any(w in fehler for w in API_WERTE.values())
    assert set(chat_werkzeuge.API_NAMEN) <= set(umgebung)


# ─── BittenApi ──────────────────────────────────────────────────────────


class _Antwort(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_bitten_api_schickt_den_schluessel_nur_im_kopf(monkeypatch):
    gesendet: list[urllib.request.Request] = []
    antworten = {
        "/naechster": {"bitte": {"id": BITTE_ID, "mandant": "alpha"}},
        f"/{BITTE_ID}/weiter": {"ok": True, "stopp": True},
        f"/{BITTE_ID}/angelegt": {"n": 2},
        f"/{BITTE_ID}/uebergeben": {"kennung": "bitte:x"},
        f"/{BITTE_ID}/fertig": {"status": "fertig"},
        f"/{BITTE_ID}/zurueck": {"status": "offen"},
    }

    def urlopen(req, timeout=None, context=None):
        gesendet.append(req)
        pfad = req.full_url.split(BittenApi.PFAD, 1)[1]
        return _Antwort(json.dumps(antworten[pfad]).encode("utf-8"))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", urlopen)
    api = BittenApi("http://127.0.0.1:9/", SCHLUESSEL)
    assert api.naechster() == {"id": BITTE_ID, "mandant": "alpha"}
    assert api.weiter(BITTE_ID) is False                 # Stopp des Betreibers
    assert api.angelegt(BITTE_ID, {"bereich": "plan"}) == 2
    assert api.uebergeben(BITTE_ID, "plan", "Ein Wunsch") == "bitte:x"
    assert api.fertig(BITTE_ID, {"antwort": "a", "hinweise": [], "fremdtext": False}) == "fertig"
    assert api.zurueck(BITTE_ID, "nicht erreichbar") == "offen"

    koerper = [json.loads(r.data) if r.data else None for r in gesendet]
    assert koerper[2] == {"eintrag": {"bereich": "plan"}}
    assert koerper[3] == {"bereich": "plan", "bitte": "Ein Wunsch"}
    assert koerper[4] == {"antwort": "a", "hinweise": [], "fremdtext": False}
    assert koerper[5] == {"antwort": "nicht erreichbar"}
    for r in gesendet:
        assert r.get_method() == "POST"
        assert r.full_url.startswith("http://127.0.0.1:9/api/chat/arbeiter/bitten/")
        assert SCHLUESSEL not in r.full_url
        assert SCHLUESSEL not in (r.data or b"").decode("utf-8")
        assert r.get_header("X-bild-key") == SCHLUESSEL
        assert "X-bild-key" not in r.headers            # nicht weitergereicht bei einer Umleitung

    def abgelehnt(req, timeout=None, context=None):
        raise urllib.error.HTTPError(req.full_url, 422, "Unprocessable", {},
                                     io.BytesIO(json.dumps({"detail": "Grund der API"}).encode("utf-8")))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", abgelehnt)
    with pytest.raises(ApiFehler) as fehler:
        api.uebergeben(BITTE_ID, "plan", "x")
    assert fehler.value.code == 422 and fehler.value.grund == "Grund der API"
    assert SCHLUESSEL not in str(fehler.value)


def test_bitten_api_schreibt_und_merkzettel(monkeypatch):
    gesendet: list[urllib.request.Request] = []
    antworten = {
        ("POST", f"/{BITTE_ID}/schreibt"): {"ok": True},
        ("POST", f"/{BITTE_ID}/merkzettel"): {"id": MERKZETTEL_ID},
        ("GET", f"/{BITTE_ID}/merkzettel"): {"gilt": ["Du statt Sie", 7, None, "Kurze Betreffzeilen"]},
    }

    def urlopen(req, timeout=None, context=None):
        gesendet.append(req)
        pfad = req.full_url.split(BittenApi.PFAD, 1)[1]
        return _Antwort(json.dumps(antworten[(req.get_method(), pfad)]).encode("utf-8"))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", urlopen)
    api = BittenApi("http://127.0.0.1:9/", SCHLUESSEL)
    assert api.schreibt(BITTE_ID) is None
    assert api.merkzettel(BITTE_ID, "Du statt Sie") == MERKZETTEL_ID
    assert api.merkzettel_lesen(BITTE_ID) == ["Du statt Sie", "Kurze Betreffzeilen"]
    assert [r.get_method() for r in gesendet] == ["POST", "POST", "GET"]
    assert json.loads(gesendet[1].data) == {"text": "Du statt Sie"}
    assert gesendet[2].data is None
    for r in gesendet:
        assert r.full_url.startswith("http://127.0.0.1:9/api/chat/arbeiter/bitten/")
        assert SCHLUESSEL not in r.full_url
        assert r.get_header("X-bild-key") == SCHLUESSEL
        assert "X-bild-key" not in r.headers            # nicht weitergereicht bei einer Umleitung

    def gestoppt(req, timeout=None, context=None):
        raise urllib.error.HTTPError(req.full_url, 409, "Conflict", {},
                                     io.BytesIO(json.dumps({"detail": "Bitte ist gestoppt"}).encode("utf-8")))

    monkeypatch.setattr(arbeiter_api.urllib.request, "urlopen", gestoppt)
    for aufruf in (lambda: api.schreibt(BITTE_ID), lambda: api.merkzettel(BITTE_ID, "x"),
                   lambda: api.merkzettel_lesen(BITTE_ID)):
        with pytest.raises(ApiFehler) as fehler:
            aufruf()
        assert fehler.value.code == 409 and fehler.value.grund == "Bitte ist gestoppt"
