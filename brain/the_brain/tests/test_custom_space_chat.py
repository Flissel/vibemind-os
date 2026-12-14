"""Custom Spaces im Chat (Stufe 6, Aufgabe 7): ein getippter Satz fuer einen freien Custom Space
geht ueber die Weiche zum Agenten (custom_space_ziel.ablauf). Alles andere geht den normalen Weg.

Die Weiche rechnet mit einem Attrappen-Modell (Wortbeutel), der Ablauf ist eine Attrappe.
Alle Namen, Adressen und Saetze sind erfunden. Kein Netz, kein Modell.
"""
from __future__ import annotations

import copy
import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_space_ziel as zm  # noqa: E402
from core import custom_spaces as cs  # noqa: E402
from core import weiche as w  # noqa: E402
from web.routers import introspection as intro  # noqa: E402
from test_custom_spaces_freigabe import EINTRAG, ERGEBNIS, HOST, KENNUNG, _schreiben  # noqa: E402
from test_custom_space_weg import (  # noqa: E402,F401  (Fixtures aus demselben Ordner)
    _client_bauen, _eigene_ablagen, _frage, modell, netz_waechter)
from test_weiche import Wortbeutel  # noqa: E402

# Gemeinsamer Anfang der Saetze fuer den knappen Abstand (Review Focus 1).
_GEMEINSAM = "zeig mir bitte alle offenen Posten aus dem letzten Monat mit Datum"

# Eingebaute Karten der Weiche, erfunden: Saetze, die der normale Weg nicht kennt.
KARTEN = {
    "version": 1,
    "bereiche": {
        "ideas": {"name": "Ideen", "faehigkeiten": [
            {"id": "bubble_list", "beispiele": ["zeig mir die Kärtchen im Garten", _GEMEINSAM + " im Garten"]},
        ]},
        "sales": {"name": "Sales", "faehigkeiten": [
            {"id": "sales.termine_heute", "beispiele": ["wann kommt der Gärtner morgen"]},
        ]},
    },
    "nirgends": ["wie wird das wetter morgen"],
}

SATZ_CUSTOM = "zeig mir die Ausgaben der Reisekasse"         # genau ein Beispielsatz des Space
SATZ_EINGEBAUT = "zeig mir die Kärtchen im Garten"            # genau ein Satz der eingebauten Karten
SATZ_KNAPP = _GEMEINSAM + " Reisekasse Garten"                # Custom vorn, aber Abstand < Marge
ANTWORT_DES_AGENTEN = "Erfundene Antwort des Agenten: 17 Ausgaben im Oktober."


def _eintrag() -> dict:
    roh = copy.deepcopy(EINTRAG)
    roh["beispielsaetze"] = {"liste": [SATZ_CUSTOM, "was steht in der Reisekasse", _GEMEINSAM + " Reisekasse"]}
    return {"gehirn": [roh]}


class _ZaehlWeiche(w.Weiche):
    """Die echte Weiche mit Wortbeutel; merkt sich jede Bewertung (ohne Satz)."""

    def __init__(self, embedder) -> None:
        super().__init__(embedder=embedder, karten=w.Karten(KARTEN))
        self.ergebnisse: list = []

    def bewerten_mit(self, satz, zusatz):
        ergebnis = super().bewerten_mit(satz, zusatz)
        self.ergebnisse.append(ergebnis)
        return ergebnis


class _Kaputt(Wortbeutel):
    def encode(self, text):
        raise RuntimeError("einbetten gestoert")


@pytest.fixture
def ablauf(monkeypatch):
    """Attrappe fuer custom_space_ziel.ablauf: merkt sich jeden Aufruf."""
    aufrufe: list = []

    def attrappe(satz, space, vorschlag, *, trace_id):
        aufrufe.append({"satz": satz, "kennung": space.kennung, "vorschlag": vorschlag, "trace_id": trace_id})
        return {"ok": True, "final_text": ANTWORT_DES_AGENTEN, "weg": zm.WEG_AGENT, "space": space.id,
                "unabhaengig_bestaetigt": False, "daten": {"anzahl": 17}}

    monkeypatch.setattr(zm, "ablauf", attrappe)
    return aufrufe


@pytest.fixture
def weiche(monkeypatch):
    for name in ("WEICHE_SCHWELLE", "WEICHE_MARGE", "WEICHE_BONUS"):
        monkeypatch.delenv(name, raising=False)
    zw = _ZaehlWeiche(Wortbeutel())
    zw.aufwaermen()                    # warm wie nach dem Aufwaermen im Hintergrund (Befund 2)
    monkeypatch.setattr(w, "_CUSTOM_WEICHE", zw)
    return zw


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    zusatz, freigabe = tmp_path / "custom-spaces.json", tmp_path / "custom_freigabe.json"
    monkeypatch.setenv(cs.DATEI_ENV, str(zusatz))
    monkeypatch.setenv(cs.HOST_ENV, HOST)
    monkeypatch.setenv(cs.FREIGABE_ENV, str(freigabe))
    monkeypatch.setattr(cs, "_im_container", lambda: True)
    _schreiben(zusatz, _eintrag())
    cs.laden(neu=True)
    yield zusatz, freigabe
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


@pytest.fixture
def frei(umgebung, weiche):
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    assert [x.kennung for x in cs.freie_spaces("vibemind")] == [KENNUNG]
    weiche.einbetten_zusatz(cs.zusatzkarte(s))
    return s


@pytest.fixture
def client(monkeypatch, tmp_path, modell, netz_waechter, weiche, ablauf):
    return _client_bauen(monkeypatch, tmp_path, modell)


def _normal(r: dict) -> None:
    """Der normale Weg: kein Custom-Agent, die Antwort verraet keinen Custom Space."""
    assert r.get("weg") not in (zm.WEG_AGENT, "custom-hinweis", "custom-abgelehnt")
    text = json.dumps(r, ensure_ascii=False).lower()
    assert KENNUNG not in text and "custom" not in text and "daten" not in r


# ── Der Weg zum Agenten ─────────────────────────────────────────────────────────────────

def test_getippter_satz_fuer_freien_space_geht_zum_agenten(client, frei, ablauf, weiche, netz_waechter):
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    assert r["weg"] == "custom-agent" and r["ok"] is True
    assert r["final_text"] == ANTWORT_DES_AGENTEN and r["daten"] == {"anzahl": 17}
    assert r["space"] == "custom.reisekasse" and isinstance(r.get("trace_id"), str)
    assert len(ablauf) == 1
    assert ablauf[0]["vorschlag"] == weiche.ergebnisse[0]["faehigkeit"] == "liste"
    assert ablauf[0]["kennung"] == KENNUNG and ablauf[0]["satz"] == SATZ_CUSTOM
    assert ablauf[0]["trace_id"] == r["trace_id"]
    assert netz_waechter.anfragen == []


def test_im_planprotokoll_steht_kein_satz_des_agenten(client, frei, ablauf, tmp_path):
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    assert r["weg"] == "custom-agent" and len(ablauf) == 1
    recorder = client.app.state.plan_executor.recorder
    eintrag = recorder.get_by_trace(r["trace_id"])
    assert eintrag["routed_via"] == "custom-agent"
    assert eintrag["final_text"] == f"custom-agent: {KENNUNG}/liste ok"
    protokoll = (tmp_path / "plaene.jsonl").read_text(encoding="utf-8")
    assert ANTWORT_DES_AGENTEN not in protokoll and "17 Ausgaben" not in protokoll
    assert ANTWORT_DES_AGENTEN not in json.dumps(eintrag, ensure_ascii=False)
    # Spec 6.7: auch der getippte Satz steht nicht im Planprotokoll.
    assert SATZ_CUSTOM not in protokoll and "Reisekasse" not in protokoll
    assert eintrag["intent"] != SATZ_CUSTOM and SATZ_CUSTOM not in json.dumps(eintrag, ensure_ascii=False)


@pytest.mark.parametrize("ergebnis, ausgang", [
    ({"ok": True, "daten": {"anzahl": 17}}, "ok"),
    ({"ok": True}, "nicht-ok"),                                   # ok, aber ohne Daten (Warnsatz)
    ({"ok": False}, "nicht-ok"),
    ({"ok": True, "rueckfrage": True}, "rueckfrage"),
    ({"ok": True, "rueckfrage": True, "daten": {"x": 1}}, "rueckfrage"),   # Rueckfrage zuerst
])
def test_im_planprotokoll_steht_der_ausgang_ohne_inhalt(client, frei, monkeypatch, tmp_path, ergebnis, ausgang):
    def attrappe(satz, space, vorschlag, *, trace_id):
        return {"final_text": ANTWORT_DES_AGENTEN, "weg": zm.WEG_AGENT, "space": space.id,
                "unabhaengig_bestaetigt": False, **ergebnis}

    monkeypatch.setattr(zm, "ablauf", attrappe)
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    eintrag = client.app.state.plan_executor.recorder.get_by_trace(r["trace_id"])
    assert eintrag["final_text"] == f"custom-agent: {KENNUNG}/liste {ausgang}"
    protokoll = (tmp_path / "plaene.jsonl").read_text(encoding="utf-8")
    assert SATZ_CUSTOM not in protokoll and ANTWORT_DES_AGENTEN not in protokoll


@pytest.mark.parametrize("getippt", [True, False])
def test_ein_custom_satz_mit_angaben_steht_nicht_im_planprotokoll(client, frei, tmp_path, getippt):
    """Saetze der Form custom.x.y {...} koennen Angaben tragen: nichts davon ins Planprotokoll.
    Die Antwort bleibt der feste Satz wie bisher."""
    from core.herkunft import ABLEHNUNG

    satz = 'custom.reisekasse.eintragen {"betrag": 12}'
    r = _frage(client, satz, getippt=getippt)
    assert r["final_text"] == (cs.NORMALE_SAETZE if getippt else ABLEHNUNG)
    assert r["weg"] == ("custom-hinweis" if getippt else "custom-abgelehnt")
    eintrag = client.app.state.plan_executor.recorder.get_by_trace(r["trace_id"])
    assert eintrag is not None and eintrag["intent"] != satz
    protokoll = (tmp_path / "plaene.jsonl").read_text(encoding="utf-8")
    # Die 12 allein ist nicht pruefbar (Ziffern stehen in Zeitstempeln); "betrag" deckt die Angaben ab.
    for teil in ("custom.", "reisekasse", "eintragen", "betrag"):
        assert teil not in protokoll, teil


# ── Alles andere geht den normalen Weg ──────────────────────────────────────────────────

def test_ohne_beleg_geht_der_satz_den_normalen_weg(client, frei, ablauf, weiche):
    r = _frage(client, SATZ_CUSTOM)
    _normal(r)
    assert ablauf == [] and weiche.ergebnisse == []


def test_falscher_beleg_geht_den_normalen_weg(client, frei, ablauf, weiche):
    from core.desktop_tagesrest import KOPF_EINGABE

    r = client.post("/api/multihop/execute", headers={KOPF_EINGABE: "1700000000.falsch"},
                    json={"intent": SATZ_CUSTOM, "context": {"eingabe": "getippt"}}).json()
    _normal(r)
    assert ablauf == [] and weiche.ergebnisse == []


@pytest.mark.parametrize("freigabe_art", ["keine", "nicht_frei", "anderer_fingerabdruck"])
def test_nicht_freier_space_wird_nicht_erkannt(client, umgebung, ablauf, weiche, freigabe_art):
    _, freigabe = umgebung
    (s,) = cs.laden()
    if freigabe_art == "nicht_frei":
        cs.freigabe_setzen(s, {**ERGEBNIS, "frei": False})
    elif freigabe_art == "anderer_fingerabdruck":
        cs.freigabe_setzen(s, ERGEBNIS)
        daten = json.loads(freigabe.read_text(encoding="utf-8"))
        daten[KENNUNG]["fingerabdruck"] = "0" * 64
        _schreiben(freigabe, daten)
    assert cs.freie_spaces("vibemind") == ()
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    _normal(r)
    assert ablauf == [] and weiche.ergebnisse == []


def test_satz_eines_eingebauten_bereichs_geht_normal(client, frei, ablauf, weiche):
    r = _frage(client, SATZ_EINGEBAUT, getippt=True)
    assert weiche.ergebnisse and weiche.ergebnisse[0]["ergebnis"] == "waehlt"
    assert weiche.ergebnisse[0]["bereich"] == "ideas"
    _normal(r)
    assert ablauf == []


def test_knapper_abstand_geht_normal(client, frei, ablauf, weiche):
    """Review Focus 1: Custom liegt vorn, aber der Abstand zum eingebauten Bereich ist kleiner als
    die Marge. Die Weiche fragt zurueck; der Satz geht ohne Rueckfrage den normalen Weg."""
    r = _frage(client, SATZ_KNAPP, getippt=True)
    (e,) = weiche.ergebnisse
    assert e["ergebnis"] == "rueckfrage" and e["regel"] == "marge_zu_klein"
    assert e["kandidaten"][0]["bereich"] == "custom.reisekasse" and e["bereiche"][1]["bereich"] == "ideas"
    assert 0 < e["abstand"] < w.marge()
    _normal(r)
    assert ablauf == []


def test_satz_nirgends_geht_normal(client, frei, ablauf, weiche):
    r = _frage(client, "wie wird das wetter morgen", getippt=True)
    assert weiche.ergebnisse[0]["ergebnis"] == "nirgends"
    _normal(r)
    assert ablauf == []


@pytest.mark.parametrize("art", ["wirft", "langsam"])
def test_einbetten_gestoert_oder_langsam_geht_normal(client, frei, ablauf, weiche, monkeypatch, caplog, art):
    """Review Focus 4: Der Einbett-Dienst wirft oder braucht 4 s (Zeitgrenze hier kuerzer):
    kein Fehler, der Satz geht den normalen Weg, kein Satz im Log."""
    if art == "wirft":
        weiche._embedder = _Kaputt()
    else:
        weiche._embedder = Wortbeutel(warten_s=4.0)
        monkeypatch.setattr(intro, "CUSTOM_ERKENNEN_ZEIT_S", 0.2)
    with caplog.at_level(logging.DEBUG):
        antwort = client.post("/api/multihop/execute", json={"intent": SATZ_CUSTOM, "context": {"eingabe": "getippt"}},
                              headers=_kopf(SATZ_CUSTOM))
    assert antwort.status_code == 200
    r = antwort.json()
    _normal(r)
    assert ablauf == []
    if art == "wirft":
        assert weiche.ergebnisse == []
    # Die Stufe meldet den Abbruch nur mit Art und Zahl, nie mit dem Satz. (Der normale Weg danach
    # schreibt den Satz wie bisher in seine eigenen Zeilen; das ist nicht Teil dieser Stufe.)
    eigene = [rec.getMessage() for rec in caplog.records if "[custom-chat]" in rec.getMessage()]
    assert len(eigene) == 1
    assert SATZ_CUSTOM not in eigene[0] and "Reisekasse" not in eigene[0] and KENNUNG not in eigene[0]


def _kopf(satz: str) -> dict:
    import time

    from core.desktop_tagesrest import KOPF_EINGABE, eingabe_zeichen
    from test_custom_space_weg import _SCHLUESSEL

    return {KOPF_EINGABE: eingabe_zeichen(_SCHLUESSEL, satz, int(time.time()))}


@pytest.mark.parametrize("plan", [
    {},
    {"plan_id": "plan_abcdef12", "intent": "x", "rationale": "", "hops": [
        {"step_id": "s1", "description": "x", "capability": "custom.reisekasse.liste"}]},
])
def test_mitgebrachter_plan_erreicht_die_stufe_nie(client, frei, ablauf, weiche, plan):
    r = _frage(client, SATZ_CUSTOM, getippt=True, plan=plan)
    assert r.get("weg") != zm.WEG_AGENT and "daten" not in r
    assert ablauf == [] and weiche.ergebnisse == []


def test_ein_custom_satz_bekommt_weiter_den_hinweis(client, frei, ablauf, weiche):
    """Reihenfolge an der Stelle: (1) der genaue custom.-Satz vor der Weiche."""
    r = _frage(client, "custom.reisekasse.liste", getippt=True)
    assert r["final_text"] == cs.NORMALE_SAETZE
    assert ablauf == [] and weiche.ergebnisse == []


# ── Kalte Weiche (Befund 2): aufwaermen im Hintergrund, nie in der Zeitgrenze ──────────────

class _LangsamWarm(Wortbeutel):
    """Einbetten vieler Saetze (Aufwaermen) wartet auf ``los``; ein einzelner Satz ist schnell."""

    def __init__(self) -> None:
        super().__init__()
        import threading

        self.los = threading.Event()
        self.stapel = 0

    def encode_batch(self, texte: list) -> list:
        self.stapel += 1
        self.los.wait(5.0)
        return super().encode_batch(texte)


def _warm_warten() -> None:
    faden = w._CUSTOM_WARM_FADEN
    if faden is not None:
        faden.join(5.0)
        assert not faden.is_alive()


def test_kalte_weiche_waermt_auf_und_der_satz_geht_normal(client, umgebung, ablauf, monkeypatch, caplog):
    _warm_warten()
    modell = _LangsamWarm()
    kalt = _ZaehlWeiche(modell)
    monkeypatch.setattr(w, "_CUSTOM_WEICHE", kalt)
    monkeypatch.setattr(intro, "CUSTOM_ERKENNEN_ZEIT_S", 0.5)
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    try:
        with caplog.at_level(logging.INFO):
            for _ in range(2):
                r = _frage(client, SATZ_CUSTOM, getippt=True)
                _normal(r)
        assert ablauf == [] and kalt.ergebnisse == []          # nichts wurde in der Zeitgrenze bewertet
        assert w._CUSTOM_WARM_FADEN is not None and w._CUSTOM_WARM_FADEN.is_alive()
        assert modell.stapel == 1                               # das Aufwaermen lief genau einmal an
        assert not any("zu lange" in rec.getMessage() for rec in caplog.records)
    finally:
        modell.los.set()
    _warm_warten()
    assert kalt.ist_warm() and kalt.hat_zusatz(cs.zusatzkarte(s))
    r = _frage(client, SATZ_CUSTOM, getippt=True)                # jetzt warm: erkannt in der Zeitgrenze
    assert r["weg"] == "custom-agent" and len(ablauf) == 1
    assert modell.stapel == 2                                   # eingebaute Karten einmal, die Zusatzkarte einmal


# ── Karten aller geladenen Spaces, handeln nur fuer freie (wie beim Aufnehmen) ─────────────

ANDERE = "gartenbuch"
SATZ_ANDERER = "zeig mir die Beete im Gartenbuch"                 # Beispielsatz des nicht freien Space
SATZ_GEGEN = "was steht im Gartenbuch der Reisekasse"             # Gegenbeispiel der Reisekasse, beim Gartenbuch


def _gartenbuch() -> dict:
    """Ein zweiter, erfundener Space mit Agent-Teil; er wird geladen, aber nicht freigegeben."""
    roh = json.loads(json.dumps(EINTRAG).replace("reisekasse", ANDERE).replace("Reisekasse", "Gartenbuch"))
    roh["basis"] = "http://198.51.100.7:6202"
    roh["beispielsaetze"] = {"liste": [SATZ_ANDERER, SATZ_GEGEN]}
    roh["gegenbeispiele"] = ["wie wird das Wetter im Garten"]
    return roh


@pytest.fixture
def zwei(umgebung, weiche):
    """Reisekasse frei, Gartenbuch nur geladen. Beide Karten sind eingebettet (warm)."""
    zusatz, _ = umgebung
    roh = _eintrag()
    roh["gehirn"][0]["gegenbeispiele"] = list(roh["gehirn"][0]["gegenbeispiele"]) + [SATZ_GEGEN]
    roh["gehirn"].append(_gartenbuch())
    _schreiben(zusatz, roh)
    spaces = cs.laden()
    assert [s.kennung for s in spaces] == [KENNUNG, ANDERE] and all(s.agent is not None for s in spaces)
    cs.freigabe_setzen(spaces[0], ERGEBNIS)
    assert [s.kennung for s in cs.freie_spaces("vibemind")] == [KENNUNG]
    for s in spaces:
        weiche.einbetten_zusatz(cs.zusatzkarte(s))
    return spaces


@pytest.mark.parametrize("satz", [SATZ_ANDERER, SATZ_GEGEN])
def test_satz_naeher_am_nicht_freien_space_geht_normal(client, zwei, ablauf, weiche, satz):
    """Befund 3: der Chat vergleicht mit denselben Karten wie aufnehmen (alle geladenen Spaces mit
    Agent-Teil). Ein Gegenbeispiel der Reisekasse, das beim Gartenbuch landet, erreicht die Reisekasse
    nicht; ein Satz fuers Gartenbuch (nicht frei) geht den normalen Weg."""
    r = _frage(client, satz, getippt=True)
    (e,) = weiche.ergebnisse
    assert e["ergebnis"] == "waehlt" and e["bereich"] == f"custom.{ANDERE}"
    _normal(r)
    assert ANDERE not in json.dumps(r, ensure_ascii=False).lower()
    assert ablauf == []


def test_satz_fuer_den_freien_space_geht_weiter_zum_agenten(client, zwei, ablauf, weiche):
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    assert r["weg"] == "custom-agent" and len(ablauf) == 1 and ablauf[0]["kennung"] == KENNUNG
    assert {k["bereich"] for k in weiche.ergebnisse[0]["bereiche"]} >= {"custom.reisekasse", f"custom.{ANDERE}"}


# ── Entscheidungsgraph und Weiche im Schatten (Spec 6.7: nie Satz, Angaben oder Daten) ──────

@pytest.fixture
def graph(client, monkeypatch):
    """Attrappe statt Neo4j: merkt sich jeden Eintrag, den eintrag_bauen baut und melden meldet,
    und jeden Satz an die Weiche im Schatten."""
    from core import entscheidung_graph as eg

    spur = SimpleNamespace(gebaut=[], gemeldet=[], weiche=[])
    echt = eg.eintrag_bauen

    def bauen(daten, **kw):
        eintrag = echt(daten, **kw)
        spur.gebaut.append({"daten": copy.deepcopy(daten), "kw": dict(kw), "eintrag": eintrag})
        return eintrag

    monkeypatch.setenv("ENTSCHEIDUNG_GRAPH", "1")
    monkeypatch.setattr(eg, "eintrag_bauen", bauen)
    monkeypatch.setattr(eg, "melden", lambda g, eintrag: spur.gemeldet.append(eintrag) or True)
    monkeypatch.setattr(w, "an", lambda: True)
    monkeypatch.setattr(w, "melden", lambda satz, eintrag, **k: spur.weiche.append(satz) or True)
    client.app.state.decision_graph = object()
    return spur


def _nichts_davon(spur, verboten) -> None:
    text = json.dumps([{"daten": g["daten"], "kw": {k: v for k, v in g["kw"].items() if k != "ereignis"},
                        "eintrag": g["eintrag"]} for g in spur.gebaut] + spur.gemeldet,
                      ensure_ascii=False, default=str)
    for teil in verboten:
        assert teil not in text, teil


def test_custom_agent_satz_und_antwort_nicht_im_graphen(client, frei, ablauf, graph):
    r = _frage(client, SATZ_CUSTOM, getippt=True)
    assert r["weg"] == "custom-agent" and r["final_text"] == ANTWORT_DES_AGENTEN   # die Antwort selbst bleibt
    assert "custom_protokoll" not in r
    assert len(graph.gebaut) == 1 and len(graph.gemeldet) == 1
    (eintrag,) = graph.gemeldet
    assert eintrag["text"] == f"custom-agent: {KENNUNG}"
    assert eintrag["rueckmeldung"] == f"custom-agent: {KENNUNG}/liste ok"
    assert eintrag["weg"] == "custom-agent" and eintrag["ok"] is True
    _nichts_davon(graph, [SATZ_CUSTOM, "Ausgaben", ANTWORT_DES_AGENTEN, "17 Ausgaben", "anzahl"])
    assert graph.weiche == []


@pytest.mark.parametrize("getippt, weg", [(True, "custom-hinweis"), (False, "custom-abgelehnt")])
def test_custom_satz_mit_angaben_nicht_im_graphen(client, frei, graph, getippt, weg):
    from core.herkunft import ABLEHNUNG

    satz = 'custom.reisekasse.eintragen {"betrag": 12}'
    r = _frage(client, satz, getippt=getippt)
    assert r["weg"] == weg
    (eintrag,) = graph.gemeldet
    assert eintrag["text"] == "custom-satz"
    assert eintrag["rueckmeldung"] == (cs.NORMALE_SAETZE if getippt else ABLEHNUNG)
    _nichts_davon(graph, ["custom.reisekasse", "eintragen", "betrag"])
    assert graph.weiche == []


def test_ein_normaler_satz_kommt_unveraendert_in_den_graphen(client, frei, graph):
    satz = "erfundener gewöhnlicher Satz über Blumen"
    r = _frage(client, satz)
    assert r.get("weg") != "custom-agent"
    (eintrag,) = graph.gemeldet
    assert eintrag["text"] == satz and graph.gebaut[0]["kw"]["satz"] == satz
    assert eintrag["rueckmeldung"] == r["final_text"][:600]
    assert graph.weiche == [satz]
