"""Der Weg eines Auftrags: HTTP, Leitstelle, Plan-Ausführer, Schleife, Aufgabenbuch.

Oben die Wege mit einer Leitstelle aus Attrappen, unten die Bindung an den echten Plan-Ausführer und
den echten Werkzeug-Dienst (Aufbau und OpenFang aus test_desktop_schleife). Kein Agentenlauf, kein
Klick. Alle Sätze und Schlüssel sind erfunden.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import desktop_leitstelle, desktop_sprache
from core.capability_router import CapabilityRouter
from core.desktop_freigabe import GESPROCHEN, GETIPPT, NUR_GETIPPT, RUECKFRAGE
from core.desktop_leitstelle import (
    PROZESSE, Auftrag, Leitstelle, anhalten, ende_melden, leitstelle, starten_ueber,
)
from core.desktop_schleife import laufende_aufgabe, laufende_schleife
from core.desktop_sprache import KOPF_SPRACHE, lese_zeichen, sprach_zeichen
from core.desktop_tagesrest import KOPF_EINGABE, eingabe_zeichen
from core.plan_executor import PlanExecutor, PlanRecorder
from test_desktop_schleife import (  # noqa: F401 - Vorrichtungen
    AUFTRAG, ROOT, _kein_test_leert_einen_echten_verlauf, echt, j, openfang,
)
from web.routers import desktop_leitstelle as route

SPRACHE = "erfundener-schluessel-der-sprache-0123456789"
APP = "erfundener-schluessel-der-app-0123456789-abc"


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in (RUECKFRAGE, NUR_GETIPPT, PROZESSE, "VIBEMIND_SPRACHE_SCHLUESSEL_FILE", "VIBEMIND_EINGABE_SCHLUESSEL_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VIBEMIND_SPRACHE_SCHLUESSEL", SPRACHE)
    monkeypatch.setenv("VIBEMIND_EINGABE_SCHLUESSEL", APP)
    monkeypatch.setattr(desktop_sprache, "_VERBRAUCHT", {})


def streng(monkeypatch):
    monkeypatch.setenv(RUECKFRAGE, "1")
    monkeypatch.setenv(NUR_GETIPPT, "1")


def jetzt() -> int:
    return int(time.time())


def gesprochen(satz):
    return {KOPF_SPRACHE: sprach_zeichen(SPRACHE, satz, jetzt())}


def getippt(satz):
    return {KOPF_EINGABE: eingabe_zeichen(APP, satz, jetzt())}


def lesend():
    return {KOPF_SPRACHE: lese_zeichen(SPRACHE, jetzt())}


def client_fuer(plan_ausfuehrer) -> TestClient:
    app = FastAPI()
    app.include_router(route.router)
    app.state.plan_executor = plan_ausfuehrer
    return TestClient(app, base_url="http://127.0.0.1:5000")


# --- Wege mit Attrappen ---------------------------------------------------------------------


@pytest.fixture
def ls(monkeypatch):
    """Eine Leitstelle ohne Faden: Nichts startet, solange der Test nicht ``schritt`` ruft."""
    halter = Leitstelle(starten=lambda a: {"ok": True, "task_id": "dt-1"}, anhalten=lambda t: False,
                        laufende=lambda: None, mit_faden=False)
    monkeypatch.setattr(desktop_leitstelle, "_EINZIGE", halter)
    return halter


@pytest.fixture
def client(ls):
    return client_fuer(object())


def bestellen(client, koerper, koepfe=None):
    antwort = client.post("/api/desktop/auftrag", json=koerper, headers=koepfe or {})
    return antwort.status_code, antwort.json()


def herkunft(ls):
    return [a.herkunft for a in ls._wartend]


def test_ein_auftrag_wird_angenommen_und_sein_stand_ist_lesbar(client):
    status, daten = bestellen(client, {"text": "  Öffne   den Editor ", "antwortweg": "app"})
    assert status == 202
    assert daten == {"ok": True, "id": daten["id"], "zustand": "wartet", "platz": 1}
    stand = client.get(f"/api/desktop/auftrag/{daten['id']}")
    assert stand.status_code == 200
    assert (stand.json()["text"], stand.json()["zustand"]) == ("Öffne den Editor", "wartet")


def test_ein_unbekannter_auftrag_ist_404(client):
    antwort = client.get("/api/desktop/auftrag/da-gibt-es-nicht")
    assert (antwort.status_code, antwort.json()) == (404, {"ok": False, "grund": "unbekannt"})


@pytest.mark.parametrize(("koerper", "grund"), [
    ([1], "eingabe_ungueltig"), ("x", "eingabe_ungueltig"), ({}, "eingabe_ungueltig"),
    ({"text": 5}, "eingabe_ungueltig"), ({"text": None}, "eingabe_ungueltig"),
    ({"text": "A", "herkunft": "getippt"}, "eingabe_ungueltig"),
    ({"text": "A", "antwortweg": "telegram"}, "eingabe_ungueltig"),
    ({"text": "A", "antwortweg": None}, "eingabe_ungueltig"),
    ({"text": "A", "antwortweg": ["api"]}, "eingabe_ungueltig"),
    ({"text": "Öffne \ud800"}, "eingabe_ungueltig"),       # einzelnes Surrogat: nicht als UTF-8 darstellbar
    ({"text": " \n "}, "leer"), ({"text": "x" * 501}, "zu_lang"),
    ({"text": "A", "ausfuehrer": "drittes"}, "ausfuehrer_unbekannt"),
    ({"text": "A", "ausfuehrer": None}, "ausfuehrer_unbekannt"),
    ({"text": "A", "ausfuehrer": ["zweiter"]}, "ausfuehrer_unbekannt"),
])
def test_unbrauchbare_eingaben(client, ls, koerper, grund):
    antwort = client.post("/api/desktop/auftrag", content=json.dumps(koerper))     # ASCII, Surrogat als \ud800
    assert (antwort.status_code, antwort.json()) == (400, {"ok": False, "grund": grund})
    assert ls._wartend == []


def test_kein_json(client):
    assert client.post("/api/desktop/auftrag", content=b"{").status_code == 400


@pytest.mark.parametrize("kopf", [KOPF_SPRACHE, KOPF_EINGABE])
def test_ein_surrogat_mit_zeichen_ist_auch_kein_500(client, kopf):
    antwort = client.post("/api/desktop/auftrag", content=json.dumps({"text": "Öffne \ud800"}),
                          headers={kopf: f"{jetzt()}.abc"})
    assert antwort.status_code == 400


def test_die_volle_reihe_ist_429(client):
    for _ in range(5):
        assert bestellen(client, {"text": "A"})[0] == 202
    assert bestellen(client, {"text": "A"}) == (429, {"ok": False, "grund": "voll"})


def test_ohne_plan_ausfuehrer_503_und_das_zeichen_bleibt_gueltig(ls):
    koepfe = gesprochen("A")
    assert bestellen(client_fuer(None), {"text": "A"}, koepfe) == (503, {"ok": False, "grund": "kein_ausfuehrer"})
    assert bestellen(client_fuer(object()), {"text": "A"}, koepfe)[0] == 202


def test_eine_geschlossene_leitstelle_ist_503(client, ls):
    ls.schliessen()
    assert bestellen(client, {"text": "A"}) == (503, {"ok": False, "grund": "geschlossen"})


def test_ein_unbekannter_ausfuehrer_verbraucht_das_zeichen_nicht(client, ls):
    koepfe = gesprochen("A")
    assert bestellen(client, {"text": "A", "ausfuehrer": "drittes"}, koepfe) == (
        400, {"ok": False, "grund": "ausfuehrer_unbekannt"})
    assert bestellen(client, {"text": "A", "ausfuehrer": "zweiter"}, koepfe)[0] == 202
    assert bestellen(client, {"text": "A", "ausfuehrer": "schleife"})[0] == 202
    assert bestellen(client, {"text": "A"})[0] == 202
    assert [a.ausfuehrer for a in ls._wartend] == ["zweiter", "schleife", None]


def test_mit_mehreren_prozessen_kein_auftrag_und_das_zeichen_bleibt_gueltig(client, monkeypatch):
    koepfe = gesprochen("A")
    monkeypatch.setenv(PROZESSE, "2")
    assert bestellen(client, {"text": "A"}, koepfe) == (503, {"ok": False, "grund": "mehrere_prozesse"})
    monkeypatch.setenv(PROZESSE, "1")                      # gelesen wird bei jedem Aufruf neu
    assert bestellen(client, {"text": "A"}, koepfe)[0] == 202


def test_ein_neuer_ablehnungsgrund_ist_400_und_kein_500(client, ls, monkeypatch):
    monkeypatch.setattr(ls, "annehmen", lambda *a, **k: {"ok": False, "grund": "etwas_neues"})
    assert bestellen(client, {"text": "A"}) == (400, {"ok": False, "grund": "etwas_neues"})


def test_die_herkunft_kommt_aus_dem_zeichen(client, ls):
    satz = "Öffne  den Editor"                             # gezeichnet wird der Text genau wie im Körper
    assert bestellen(client, {"text": satz}, gesprochen(satz))[0] == 202
    assert bestellen(client, {"text": satz}, getippt(satz))[0] == 202
    assert bestellen(client, {"text": satz})[0] == 202
    assert bestellen(client, {"text": satz}, {**gesprochen(satz + "!"), **getippt(satz)})[0] == 403
    assert herkunft(ls) == [GESPROCHEN, GETIPPT, None]


def test_ein_falsches_zeichen_wird_nie_zu_frei(client, ls):
    nein = (403, {"ok": False, "grund": "nicht_belegt"})
    for koepfe in (gesprochen("B"), getippt("B"), lesend(), {KOPF_SPRACHE: ""}, {KOPF_EINGABE: ""},
                   {KOPF_SPRACHE: "²1.ü".encode("latin-1")}, {KOPF_EINGABE: "²1.ü".encode("latin-1")},
                   {KOPF_EINGABE: f"{jetzt()}.ü".encode("latin-1")},
                   {KOPF_EINGABE: gesprochen("A")[KOPF_SPRACHE]}):
        assert bestellen(client, {"text": "A"}, koepfe) == nein, koepfe
    einmal = gesprochen("A")
    assert bestellen(client, {"text": "A"}, einmal)[0] == 202
    assert bestellen(client, {"text": "A"}, einmal) == nein
    assert len(ls._wartend) == 1


def test_ohne_zeichen_entscheiden_die_schalter(client, monkeypatch):
    streng(monkeypatch)
    assert bestellen(client, {"text": "A"}) == (403, {"ok": False, "grund": "herkunft"})


def test_stopp_antwortet_mit_200_auch_wenn_es_nicht_klappt(client, ls):
    bestellen(client, {"text": "A"})
    bestellen(client, {"text": "B"})
    ls.schritt()                                           # A läuft; das Anhalten der Attrappe scheitert
    antwort = client.post("/api/desktop/stopp")
    assert antwort.status_code == 200
    assert antwort.json() == {"ok": False, "angehalten": None, "verworfen": 1,
                              "text": "Das Anhalten hat nicht geklappt. 1 wartender Auftrag verworfen."}


def test_den_bericht_gibt_es_nur_mit_lesezeichen(client):
    bestellen(client, {"text": "Geheimer Satz"})
    for koepfe in ({}, gesprochen("bericht"), {KOPF_SPRACHE: "ü".encode("latin-1")}, getippt("bericht")):
        antwort = client.get("/api/desktop/bericht", headers=koepfe)
        assert (antwort.status_code, antwort.json()) == (403, {"ok": False, "grund": "nicht_belegt"})
    antwort = client.get("/api/desktop/bericht", headers=lesend())
    assert antwort.status_code == 200
    assert antwort.json() == {"text": "Offen (1)\n- Geheimer Satz (wartet)", "offen": 1, "beendet": 0}


WEGE = [("POST", "/api/desktop/auftrag"), ("GET", "/api/desktop/auftrag/{id}"), ("POST", "/api/desktop/stopp"),
        ("GET", "/api/desktop/bericht")]


@pytest.mark.parametrize(("methode", "weg"), WEGE)
def test_fremder_host_und_webseite_werden_abgewiesen(client, ls, methode, weg):
    kennung = bestellen(client, {"text": "A"})[1]["id"]

    def ruf(koepfe):
        zeichen = lesend() if weg.endswith("bericht") else gesprochen("B") if weg.endswith("auftrag") else {}
        antwort = client.request(methode, weg.format(id=kennung), headers={**zeichen, **koepfe},
                                 json={"text": "B"} if weg.endswith("auftrag") else None)
        return antwort.status_code, antwort.json().get("grund")

    for koepfe in ({"Host": "boese.example"}, {"Origin": "http://boese.example"}, {"Origin": "null"},
                   {"Sec-Fetch-Site": "cross-site"}):
        assert ruf(koepfe) == (403, "nur_lokal"), koepfe
    status, _ = ruf({"Sec-Fetch-Site": "same-origin"})     # Lesen darf der eigene Ursprung, handeln nie
    assert status == (200 if methode == "GET" else 403)
    assert ls.stand(kennung)["zustand"] == "wartet" and len(ls._wartend) == 1


# --- Bindung mit Attrappen ------------------------------------------------------------------


class Ausfuehrer:
    """Merkt sich die Pläne und antwortet wie ``PlanExecutor.execute``."""

    def __init__(self, antwort):
        self.antwort, self.aufrufe = antwort, []

    def execute(self, plan, **angaben):
        self.aufrufe.append((plan, angaben))
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return self.antwort


def auftrag(text="Öffne den Editor", herkunft=GESPROCHEN, ausfuehrer=None):
    return Auftrag(id="da-1", text=text, herkunft=herkunft, antwortweg="sprache", ausfuehrer=ausfuehrer, eingang=0.0)


def schritt(ok, ergebnis=None, fehler=None, **mehr):
    return {"ok": ok, "executed": {"s1": {"ok": ok, "result": ergebnis, "error": fehler, **mehr}}}


def test_der_plan_hat_einen_festen_schritt_und_eine_eigene_kennung(monkeypatch):
    monkeypatch.setattr(desktop_leitstelle.time, "time", lambda: 1_800_000_000.0)
    pe = Ausfuehrer(schritt(True, {"task_id": "dt-1", "zustand": "laeuft"}))
    starten = starten_ueber(pe)
    assert starten(auftrag()) == starten(auftrag(herkunft=None)) == {"ok": True, "task_id": "dt-1"}
    (erster, angaben), (zweiter, ohne) = pe.aufrufe
    assert angaben == {"antwortkanal": {"art": "api"}, "eingabe_herkunft": GESPROCHEN}
    assert ohne["eingabe_herkunft"] is None
    # dieselbe Form, die /api/multihop/execute vergibt
    assert re.fullmatch(r"tr_[0-9a-f]{12}", erster.trace_id) and erster.trace_id != zweiter.trace_id
    assert erster.plan_id.startswith("shortcut_18000000") and erster.plan_id != zweiter.plan_id
    assert erster.intent == "Desktop-Aufgabe: Öffne den Editor"
    [hop] = erster.hops
    assert (hop.step_id, hop.capability, hop.arg_kwarg, hop.arg_template) == (
        "s1", "desktop_task_start", "task", "Öffne den Editor")


def test_nur_ein_ausdruecklicher_wunsch_geht_an_den_plan_ausfuehrer():
    pe = Ausfuehrer(schritt(True, {"task_id": "dt-1", "zustand": "laeuft"}))
    starten_ueber(pe)(auftrag(ausfuehrer="zweiter"))
    starten_ueber(pe)(auftrag())
    assert [a.get("desktop_ausfuehrer", "fehlt") for _, a in pe.aufrufe] == ["zweiter", "fehlt"]


@pytest.mark.parametrize(("antwort", "erwartet"), [
    ({"ok": False, "busy": True, "error": "cap"}, {"grund": "beschaeftigt"}),
    ({**schritt(False, pending=True, fehler="runtime authority approval pending"), "pending": True},
     {"grund": "freigabe_ausstehend"}),
    (schritt(False, {"task_id": "dt-9", "zustand": "abgebrochen", "grund": "schon_eine_aufgabe"}, "desktop.task: x"),
     {"grund": "schon_eine_aufgabe", "task_id": "dt-9"}),
    (schritt(False, {"task_id": "dt-9", "zustand": "abgebrochen", "grund": "maus_nicht_frei"}, "desktop.task: x"),
     {"grund": "maus_nicht_frei", "task_id": "dt-9"}),
    (schritt(False, {"task_id": "dt-9", "zustand": "laeuft"}, "validator blocked: x"),
     {"grund": "start_fehler", "task_id": "dt-9"}),
    (schritt(False, None, "RuntimeError: not_aus"), {"grund": "not_aus"}),
    (schritt(False, None, "not_aus: die Datei STOP liegt im Aufgaben-Ordner"), {"grund": "not_aus"}),
    (schritt(False, None, "RuntimeError: aufgabe_laeuft"), {"grund": "schon_eine_aufgabe"}),
    (schritt(False, None, "RuntimeError: dienst_nicht_erreichbar"), {"grund": "dienst_nicht_erreichbar"}),
    (schritt(False, None, "RuntimeError: nur_getippt"), {"grund": "nur_getippt"}),
    (schritt(False, None, "desktop.task: nur aus getippter Eingabe"), {"grund": "herkunft"}),
    (schritt(False, None, "ConnectionError: http://127.0.0.1:4200/mcp geheim_er Satz"), {"grund": "start_fehler"}),
    (schritt(False, None, "OpenFangUnavailable: OpenFang unavailable at http://127.0.0.1:4200/mcp after 1 attempt(s)"),
     {"grund": "start_zu_spaet"}),
    (schritt(False, None, "RuntimeError: start_zu_spaet: niemand wartet mehr"), {"grund": "start_zu_spaet"}),
    (schritt(False, {"task_id": "dt-9"}, "OpenFangUnavailable: x"), {"grund": "start_fehler", "task_id": "dt-9"}),
    (schritt(True, {"zustand": "laeuft"}), {"grund": "start_fehler"}),
    ({"ok": False, "executed": {}}, {"grund": "start_fehler"}),
    (RuntimeError("geheimer Satz"), {"grund": "start_fehler"}),
    (None, {"grund": "start_fehler"}),
])
def test_aus_der_antwort_wird_ein_grund_und_die_kennung_geht_nie_verloren(antwort, erwartet, caplog):
    caplog.set_level(logging.DEBUG)
    assert starten_ueber(Ausfuehrer(antwort))(auftrag()) == {"ok": False, **erwartet}
    assert "geheim" not in caplog.text and "Editor" not in caplog.text


def test_es_gibt_genau_eine_leitstelle_auch_aus_vielen_faeden():
    schranke = threading.Barrier(8)
    gesehen = []

    def holen():
        schranke.wait(5)
        gesehen.append(leitstelle())

    faeden = [threading.Thread(target=holen) for _ in range(8)]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join(5)
    assert len(gesehen) == 8 and len({id(eine) for eine in gesehen}) == 1


def test_ein_ende_vor_dem_ersten_auftrag_legt_die_leitstelle_an():
    ende_melden({"task_id": "dt-1", "zustand": "fertig", "aufgabe": {"id": "dt-1", "aufgabe": "Getippter Satz"}})
    assert "Getippter Satz" in leitstelle().bericht()["text"]
    pe = Ausfuehrer(schritt(False, None, "RuntimeError: not_aus"))
    ls = leitstelle(pe)                                    # der Ausführer kommt erst jetzt dazu
    kennung = ls.annehmen("A", herkunft=GETIPPT)["id"]
    warte_bis(lambda: ls.stand(kennung)["fertig"])
    assert "Not-Aus" in ls.stand(kennung)["bericht"] and len(pe.aufrufe) == 1


@pytest.mark.parametrize("abschluss", [None, "kaputt", {}])
def test_ende_melden_wirft_nie(abschluss):
    ende_melden(abschluss)


def test_ein_kaputtes_melden_haelt_den_plan_ausfuehrer_nicht_auf(monkeypatch):
    def kaputt(_):
        raise RuntimeError("x")

    monkeypatch.setattr(desktop_leitstelle, "ende_melden", kaputt)
    gesendet = []
    pe = PlanExecutor.__new__(PlanExecutor)
    pe._publish = lambda art, nutzlast: gesendet.append(art)
    PlanExecutor._desktop_ende(pe, {"plan_id": "p1"}, None)({"task_id": "dt-1", "zustand": "fertig"})
    assert gesendet == ["plan_completed"]


def test_auch_ohne_plan_kennung_kommt_das_ende_an():
    PlanExecutor._desktop_ende(PlanExecutor.__new__(PlanExecutor), {}, None)({"task_id": "dt-1", "zustand": "fertig"})
    assert leitstelle().bericht()["beendet"] == 1


# --- Bindung an Plan-Ausführer, Schleife und Werkzeug-Dienst ---------------------------------


def warte_bis(bedingung):
    frist = time.monotonic() + 15
    while not bedingung():
        assert time.monotonic() < frist, "Zeit abgelaufen"
        time.sleep(0.02)


@pytest.fixture
def pe(echt, openfang, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr("core.plan_critic.critique", lambda *a, **k: {})       # kein Modell
    monkeypatch.setattr("core.plan_executor.PlanExecutor._capture_kg_hits", lambda *a: [])
    monkeypatch.setattr("core.plan_executor._desktop_tagesrest", lambda: 5)
    yield PlanExecutor(capability_router=CapabilityRouter(ROOT / "brain/the_brain/data/capabilities.yaml"),
                       recorder=PlanRecorder(path=tmp_path / "verlauf.jsonl"))
    faden = laufende_schleife()                            # sonst meldete sie ihr Ende in den nächsten Test
    if faden is not None:
        faden.join(15)
        assert not faden.is_alive()


@pytest.fixture
def brain(pe):
    return client_fuer(pe)


@pytest.fixture
def agent_wartet(openfang, monkeypatch):  # noqa: F811
    """Der Agent antwortet erst, wenn ``weiter`` gesetzt ist: So lange läuft die Aufgabe."""
    gefragt, weiter = threading.Event(), threading.Event()
    antworten = openfang._agent_strom

    def strom(nachricht):
        gefragt.set()
        weiter.wait(10)
        return antworten(nachricht)

    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    monkeypatch.setattr(openfang, "_agent_strom", strom)
    yield gefragt, weiter
    weiter.set()


def buecher(aufbau):
    return [aufbau.buch(p.stem) for p in sorted(aufbau.ordner.glob("dt-*.json"))]


def test_gesprochen_mit_nachweis_startet_trotz_beider_strenger_schalter(brain, echt, openfang, monkeypatch):  # noqa: F811
    streng(monkeypatch)
    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    status, daten = bestellen(brain, {"text": AUFTRAG, "antwortweg": "sprache"}, gesprochen(AUFTRAG))
    assert status == 202

    def stand():
        return brain.get(f"/api/desktop/auftrag/{daten['id']}").json()

    warte_bis(lambda: stand()["fertig"])
    [buch] = buecher(echt)
    assert (buch["aufgabe"], buch["zustand"]) == (AUFTRAG, "fertig")
    assert (stand()["zustand"], stand()["task_id"]) == ("fertig", buch["id"])
    assert (stand()["trocken"], stand()["ausfuehrer"]) == (buch["trocken"], "schleife")
    assert stand()["bericht"].startswith(f"Erledigt: {AUFTRAG}. Editor ist offen.")


def test_ohne_nachweis_bleibt_gesprochenes_bei_strengen_schaltern_blockiert(brain, echt, openfang, monkeypatch):  # noqa: F811
    streng(monkeypatch)
    assert bestellen(brain, {"text": AUFTRAG, "antwortweg": "sprache"}) == (403, {"ok": False, "grund": "herkunft"})
    assert buecher(echt) == [] and openfang.werkzeuge == []


def test_stopp_schliesst_die_laufende_aufgabe_im_buch(brain, echt, agent_wartet):  # noqa: F811
    gefragt, weiter = agent_wartet
    kennung = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    assert gefragt.wait(10)
    warte_bis(lambda: leitstelle().stand(kennung)["zustand"] == "laeuft")
    [buch] = buecher(echt)
    assert laufende_aufgabe() == buch["id"]
    for _ in range(2):                                     # auch der zweite Stopp gilt als angehalten
        antwort = brain.post("/api/desktop/stopp").json()
        assert (antwort["ok"], antwort["angehalten"]) == (True, buch["id"])
    [buch] = buecher(echt)
    assert (buch["zustand"], buch["ergebnis"]) == ("abgebrochen", "Vom Betreiber angehalten.")
    weiter.set()
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    warte_bis(lambda: laufende_aufgabe() is None)
    assert leitstelle().stand(kennung)["zustand"] == "abgebrochen"
    assert "Angehalten: " in brain.get("/api/desktop/bericht", headers=lesend()).json()["text"]
    assert echt.dienst_aufrufe == []


def test_anhalten_mit_eigener_plan_kennung_je_aufruf(echt, openfang, monkeypatch):  # noqa: F811
    monkeypatch.setattr(desktop_leitstelle.time, "time", lambda: 1_800_000_000.0)
    kennung = echt.start()
    assert anhalten(kennung) is True
    assert anhalten(kennung) is True                       # aufgabe_beendet: nichts läuft mehr
    plaene = [z["plan_id"] for z in openfang.zulassungen]
    assert len(set(plaene)) == 2 and all(p.startswith("stopp_18000000") for p in plaene)
    assert openfang.werkzeuge == ["desktop_task_finish"] * 2


def test_bei_mehreren_prozessen_sagt_eine_beendete_aufgabe_nichts_ueber_die_anderen(echt, openfang, monkeypatch):  # noqa: F811
    monkeypatch.setenv(PROZESSE, "2")
    kennung = echt.start()
    assert anhalten(kennung) is True                       # selbst geschlossen: Es gab nur diese eine
    assert anhalten(kennung) is False                      # schon zu: Woanders kann eine neue laufen


def test_anhalten_ohne_bestaetigung_ist_keins(echt, openfang, caplog):  # noqa: F811
    assert anhalten("dt-20260101-000000-abcdef") is False  # steht nicht im Buch
    kennung = echt.start()
    openfang.freigabe = "pending_approval"
    assert anhalten(kennung) is False
    assert echt.buch(kennung)["zustand"] == "laeuft"
    assert "aufgabe_unbekannt" in caplog.text and "freigabe_ausstehend" in caplog.text


def test_jede_aktion_steht_in_der_spur_des_auftrags(brain, pe, openfang):  # noqa: F811
    openfang.agent_antworten = [j(aktion="click", x=100, y=200, ziel="Editor", warum="öffnen"),
                                j(aktion="fertig", ergebnis="Editor ist offen.")]
    kennung = bestellen(brain, {"text": AUFTRAG}, gesprochen(AUFTRAG))[1]["id"]
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    [spur] = [s for t, s in pe.recorder._by_trace.items() if t.startswith("tr_")]
    [zeile] = [s["outcome"] for s in spur["stages"] if s["stage"] == "desktop"]
    assert "ziel=click 'Editor' @100,200" in zeile and "herkunft=gesprochen_belegt" in zeile


def test_not_aus_lehnt_den_auftrag_mit_grund_ab(brain, echt, openfang):  # noqa: F811
    (echt.ordner / "STOP").write_text("", encoding="utf-8")
    kennung = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    warte_bis(lambda: leitstelle().stand(kennung)["fertig"])
    assert leitstelle().stand(kennung)["zustand"] == "abgelehnt"
    assert "Not-Aus" in leitstelle().stand(kennung)["bericht"]


def test_das_ende_der_schleife_kommt_bei_der_leitstelle_an(brain, agent_wartet, caplog):
    caplog.set_level(logging.INFO, logger="core.desktop_leitstelle")
    gefragt, weiter = agent_wartet
    erster = bestellen(brain, {"text": AUFTRAG})[1]["id"]
    zweiter = bestellen(brain, {"text": "Hol den Editor nach vorn"})[1]["id"]
    assert gefragt.wait(10)
    warte_bis(lambda: leitstelle().stand(erster)["zustand"] == "laeuft")
    assert leitstelle().stand(zweiter)["zustand"] == "wartet"
    brain.post("/api/desktop/stopp")                       # der zweite soll hier nicht mehr starten
    weiter.set()
    warte_bis(lambda: leitstelle().stand(erster)["fertig"])
    assert leitstelle().bericht()["beendet"] == 2          # kein doppelter Eintrag für dieselbe Aufgabe
    assert leitstelle().stand(erster)["task_id"] and "Editor" not in caplog.text


def test_eine_getippte_aufgabe_steht_im_bericht(brain, pe, openfang):  # noqa: F811
    from core.plan_schema import HopSpec, Plan
    openfang.agent_antworten = [j(aktion="fertig", ergebnis="Editor ist offen.")]
    satz = f"Desktop-Aufgabe: {AUFTRAG}"                   # wie die Abkürzung im Chat, an der Leitstelle vorbei
    pe.execute(Plan("shortcut_1", satz, "", [HopSpec(step_id="s1", description="x", capability="desktop_task_start",
                                                     arg_kwarg="task", arg_template=AUFTRAG)]),
               eingabe_herkunft=GETIPPT)
    warte_bis(lambda: laufende_aufgabe() is None)
    text = brain.get("/api/desktop/bericht", headers=lesend()).json()["text"]
    assert text.startswith(f"Erledigt (1)\n- {AUFTRAG}. Editor ist offen.")
