"""Custom Spaces gehoeren einer Marke (Organisationen und Marken, Welle 1a, Aufgabe 6).

Ein Eintrag der Zusatzdatei traegt ``org``; ohne Feld ist es ``vibemind``, ein ungueltiger Wert verwirft
den Eintrag. Eine Anfrage erreicht nur die Custom Spaces ihrer Marke: Kopf ``X-VibeMind-Organisation``,
ohne Kopf ``vibemind``, ein ungueltiger Kopf: keine Custom Spaces. Ein Space einer anderen Marke ist fuer
die Anfrage nicht vorhanden, genau wie ein fehlender.

Alle Namen, Adressen und Saetze sind erfunden. Kein Netz, kein Modell.
"""
from __future__ import annotations

import asyncio
import contextvars
import copy
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402
from core.desktop_tagesrest import KOPF_EINGABE, eingabe_zeichen  # noqa: E402
from core.herkunft import ABLEHNUNG  # noqa: E402
from core.step_space import space_for_step  # noqa: E402
from web.routers import introspection as intro  # noqa: E402
from web.routers import routing  # noqa: E402
from test_custom_spaces_freigabe import EINTRAG, ERGEBNIS, HOST, KENNUNG, _schreiben  # noqa: E402
from test_custom_space_chat import (  # noqa: E402,F401  (Fixtures aus demselben Ordner)
    ANDERE, SATZ_ANDERER, SATZ_CUSTOM, SATZ_GEGEN, _eintrag, _gartenbuch, _normal, ablauf, client, umgebung,
    weiche)
from test_custom_space_weg import (  # noqa: E402,F401
    _SCHLUESSEL, _eigene_ablagen, modell, netz_waechter)

MARKEB = "markeb"


# ── Der Eintrag ─────────────────────────────────────────────────────────────────────────

def _pruefen(*eintraege):
    return cs.pruefen({"gehirn": [copy.deepcopy(e) for e in eintraege]}, host=HOST, lokal_erlaubt=False)


def test_eintrag_ohne_org_ist_vibemind():
    (ohne,) = _pruefen(EINTRAG)
    (leer,) = _pruefen({**EINTRAG, "org": None})
    (b,) = _pruefen({**EINTRAG, "org": MARKEB})
    assert ohne.org == leer.org == cs.ORG_VORGABE == "vibemind"
    assert b.org == MARKEB


@pytest.mark.parametrize("org", ["Marke B", "markeB", "m", "1marke", "marke-b", "marke_b", "", " markeb",
                                 "markeb\n", "a" * 32, 7, True, ["markeb"], {"org": "markeb"}])
def test_eintrag_mit_ungueltiger_org_verworfen(org):
    assert _pruefen({**EINTRAG, "org": org}) == ()


def test_muster_wie_im_coding_dienst(monkeypatch):
    """Das Gehirn importiert den Coding-Dienst nicht; dieselbe Regel steht dort (custom_ablage.ORG)."""
    wurzel = str(Path(__file__).resolve().parents[3])
    monkeypatch.setattr(sys, "path", sys.path + [wurzel])      # hinten: nichts im Gehirn wird verdeckt
    ablage = pytest.importorskip("spaces.coding.custom_ablage")
    assert cs.ORG.pattern == ablage.ORG.pattern
    assert cs.ORG_VORGABE == ablage.ORG_VORGABE


def test_fingerabdruck_vibemind_wie_bisher_fremde_marke_anders():
    """Bestehende Freigaben (alle vibemind) bleiben gueltig; eine andere Marke ist eine andere Fassung,
    denn beim Aufnehmen zaehlen dann andere Karten mit."""
    (ohne,) = _pruefen(EINTRAG)
    (mit,) = _pruefen({**EINTRAG, "org": "vibemind"})
    (b,) = _pruefen({**EINTRAG, "org": MARKEB})
    assert cs.fingerabdruck(ohne) == cs.fingerabdruck(mit) != cs.fingerabdruck(b)


# ── Zwei Marken in der Zusatzdatei ─────────────────────────────────────────────────────

def _garten(org=MARKEB) -> dict:
    roh = _gartenbuch()
    roh["org"] = org
    roh["beispielsaetze"] = {"liste": [SATZ_ANDERER, "was steht im Gartenbuch", "zeig mir das Gartenbuch"]}
    return roh


@pytest.fixture
def marken(umgebung, weiche):
    """Reisekasse (ohne org, also vibemind) und Gartenbuch (markeb): beide frei, beide Karten warm."""
    zusatz, _ = umgebung
    roh = _eintrag()
    roh["gehirn"].append(_garten())
    _schreiben(zusatz, roh)
    spaces = cs.laden()
    assert [(s.kennung, s.org) for s in spaces] == [(KENNUNG, "vibemind"), (ANDERE, MARKEB)]
    for s in spaces:
        cs.freigabe_setzen(s, ERGEBNIS)
        weiche.einbetten_zusatz(cs.zusatzkarte(s))
    return spaces


def _frage(client, satz, kopf=None, *, getippt=True, koepfe=None, **mehr):
    """Ein Satz an den Eingang, mit dem Beleg der App und, wenn genannt, der Marke im Kopf."""
    koerper = {"intent": satz, **mehr}
    liste = list(koepfe or [])
    if getippt:
        koerper["context"] = {"eingabe": "getippt"}
        liste.append((KOPF_EINGABE, eingabe_zeichen(_SCHLUESSEL, satz, int(time.time()))))
    if kopf is not None:
        liste.append((cs.KOPF_ORGANISATION, kopf))
    return client.post("/api/multihop/execute", json=koerper, headers=liste).json()


def _bewertete_bereiche(weiche) -> set:
    return {b["bereich"] for e in weiche.ergebnisse for b in e.get("bereiche", [])}


def test_freie_spaces_filtert_nach_org(marken):
    assert [s.kennung for s in cs.freie_spaces("vibemind")] == [KENNUNG]
    assert [s.kennung for s in cs.freie_spaces(MARKEB)] == [ANDERE]
    assert cs.freie_spaces("acme") == ()
    assert cs.freie_spaces(None) == () and cs.freie_spaces("Marke B") == ()
    # Gefiltert wird nach dem Laden: der Zwischenspeicher kennt weiter beide.
    assert [s.kennung for s in cs.laden()] == [KENNUNG, ANDERE]


def test_anfrage_ohne_kopf_erreicht_nur_vibemind_spaces(client, marken, ablauf, weiche):
    r = _frage(client, SATZ_ANDERER)
    _normal(r)
    assert ANDERE not in json.dumps(r, ensure_ascii=False).lower()
    assert ablauf == []
    # Die Karte der fremden Marke war nicht einmal im Vergleich.
    assert weiche.ergebnisse and f"custom.{ANDERE}" not in _bewertete_bereiche(weiche)

    r = _frage(client, SATZ_CUSTOM)
    assert r["weg"] == "custom-agent" and [a["kennung"] for a in ablauf] == [KENNUNG]


def test_kopf_vibemind_wie_ohne_kopf(client, marken, ablauf, weiche):
    r = _frage(client, SATZ_CUSTOM, "vibemind")
    assert r["weg"] == "custom-agent" and [a["kennung"] for a in ablauf] == [KENNUNG]


def test_anfrage_mit_kopf_markeb_erreicht_markeb_space(client, marken, ablauf, weiche):
    r = _frage(client, SATZ_ANDERER, MARKEB)
    assert r["weg"] == "custom-agent" and [a["kennung"] for a in ablauf] == [ANDERE]
    assert f"custom.{KENNUNG}" not in _bewertete_bereiche(weiche)

    r = _frage(client, SATZ_CUSTOM, MARKEB)                       # der Satz der vibemind-Reisekasse
    _normal(r)
    assert [a["kennung"] for a in ablauf] == [ANDERE]


@pytest.mark.parametrize("kopf", ["Marke B", "", "markeb-x", "m", "MARKEB", "a" * 32])
@pytest.mark.parametrize("satz", [SATZ_CUSTOM, SATZ_ANDERER])
def test_ungueltiger_kopf_keine_custom_spaces(client, marken, ablauf, weiche, kopf, satz):
    r = _frage(client, satz, kopf)
    _normal(r)
    assert ANDERE not in json.dumps(r, ensure_ascii=False).lower()
    assert ablauf == [] and weiche.ergebnisse == []                # die Weiche wird gar nicht gefragt


def test_kopf_doppelt_keine_custom_spaces(client, marken, ablauf, weiche):
    r = _frage(client, SATZ_CUSTOM, koepfe=[(cs.KOPF_ORGANISATION, "vibemind"), (cs.KOPF_ORGANISATION, MARKEB)])
    _normal(r)
    assert ablauf == [] and weiche.ergebnisse == []


def test_marke_ohne_spaces_keine_custom_spaces(client, marken, ablauf, weiche):
    r = _frage(client, SATZ_CUSTOM, "acme")
    _normal(r)
    assert ablauf == [] and weiche.ergebnisse == []


# ── Gegenbeispiele: nur die Karten der eigenen Marke zaehlen mit ─────────────────────────

@pytest.mark.parametrize("org, gegen", [("vibemind", 0), (MARKEB, 1)])
def test_gegenbeispiele_fremder_marke_zaehlen_nicht(client, umgebung, weiche, ablauf, org, gegen):
    """Ein Gegenbeispiel der Reisekasse liegt beim Gartenbuch. Gehoert das Gartenbuch derselben Marke,
    zaehlt seine Karte beim Aufnehmen mit (wie im Chat dieser Marke), und das Gegenbeispiel landet dort.
    Gehoert es einer anderen Marke, fehlt seine Karte im Chat der Reisekasse; dann darf sie auch beim
    Aufnehmen nicht zaehlen, sonst waere die Reisekasse frei und bekaeme das Gegenbeispiel im Chat."""
    zusatz, _ = umgebung
    roh = _eintrag()
    roh["gehirn"][0]["gegenbeispiele"] = list(roh["gehirn"][0]["gegenbeispiele"]) + [SATZ_GEGEN]
    garten = _garten(org)
    garten["beispielsaetze"] = {"liste": [SATZ_ANDERER, SATZ_GEGEN]}
    roh["gehirn"].append(garten)
    _schreiben(zusatz, roh)
    assert [s.org for s in cs.laden()] == ["vibemind", org]

    ergebnis = routing._custom_aufnehmen(KENNUNG, threading.Event(), {})
    assert ergebnis["gegen_treffer"] == gegen
    if gegen:
        assert ergebnis["frei"] is False and cs.freie_spaces("vibemind") == ()
        r = _frage(client, SATZ_GEGEN)                             # im Chat erreicht es die Reisekasse nicht
        _normal(r)
        assert ablauf == []


def test_auswerten_ohne_karten_fremder_marke(umgebung, weiche):
    """Auch wer ``auswerten`` alle geladenen Spaces als ``andere`` gibt: es zaehlen nur die der Marke."""
    zusatz, _ = umgebung
    roh = _eintrag()
    roh["gehirn"][0]["gegenbeispiele"] = list(roh["gehirn"][0]["gegenbeispiele"]) + [SATZ_GEGEN]
    garten = _garten(MARKEB)
    garten["beispielsaetze"] = {"liste": [SATZ_ANDERER, SATZ_GEGEN]}
    roh["gehirn"].append(garten)
    _schreiben(zusatz, roh)
    reise, fremd = cs.laden()
    weiche.ergebnisse.clear()
    assert cs.auswerten(reise, weiche, [fremd])["gegen_treffer"] == 1


# ── Getippte Saetze mit custom. ─────────────────────────────────────────────────────────

@pytest.fixture
def nur_markeb(umgebung, weiche):
    zusatz, _ = umgebung
    _schreiben(zusatz, {"gehirn": [_garten()]})
    (s,) = cs.laden()
    assert s.org == MARKEB
    cs.freigabe_setzen(s, ERGEBNIS)
    weiche.einbetten_zusatz(cs.zusatzkarte(s))
    return s


@pytest.mark.parametrize("getippt", [True, False])
def test_getippter_custom_satz_fremder_marke_nicht_erkannt(client, nur_markeb, ablauf, weiche, getippt):
    """Nur Spaces einer anderen Marke geladen: fuer die Anfrage gibt es keine Custom Spaces, der Satz
    laeuft wie ohne Zusatzdatei (kein Hinweis, keine Ablehnung)."""
    r = _frage(client, f"custom.{ANDERE}.liste", getippt=getippt)
    assert r.get("weg") not in ("custom-agent", "custom-hinweis", "custom-abgelehnt") and "daten" not in r
    assert r.get("final_text") not in (cs.NORMALE_SAETZE, ABLEHNUNG)
    assert ablauf == []


def test_getippter_custom_satz_eigener_marke_bekommt_den_hinweis(client, nur_markeb, ablauf, weiche):
    r = _frage(client, f"custom.{ANDERE}.liste", MARKEB)
    assert r["final_text"] == cs.NORMALE_SAETZE and ablauf == []


def test_fremder_custom_name_wie_ein_unbekannter(client, marken, ablauf, weiche):
    """Beide Marken geladen: der Name des fremden Space bekommt dieselbe Antwort wie ein erfundener."""
    fremd = _frage(client, f"custom.{ANDERE}.liste")
    unbekannt = _frage(client, "custom.gibtsnicht.liste")
    assert (fremd["weg"], fremd["final_text"]) == (unbekannt["weg"], unbekannt["final_text"])
    assert fremd["final_text"] == cs.NORMALE_SAETZE and ablauf == []


# ── Der Space eines Schritts (Ereignisse der App) ───────────────────────────────────────

def test_schritt_nennt_keinen_space_fremder_marke(marken):
    assert space_for_step(f"custom.{KENNUNG}.liste", "") == f"custom.{KENNUNG}"      # ohne Anfrage: vibemind
    assert space_for_step(f"custom.{ANDERE}.liste", "") is None
    assert cs.space_von(f"custom.{ANDERE}.liste") is None

    def als_markeb():
        cs.anfrage_org_setzen(MARKEB)
        return space_for_step(f"custom.{ANDERE}.liste", ""), space_for_step(f"custom.{KENNUNG}.liste", "")

    assert contextvars.copy_context().run(als_markeb) == (f"custom.{ANDERE}", None)

    def ungueltig():
        cs.anfrage_org_setzen(None)
        return space_for_step(f"custom.{KENNUNG}.liste", "")

    assert contextvars.copy_context().run(ungueltig) is None
    # Die Sperre im Plan-Ausfuehrer kennt weiter alle Marken.
    assert cs.faehigkeit(f"custom.{ANDERE}.liste") is not None


@pytest.mark.parametrize("kopf, erwartet", [(None, "vibemind"), (MARKEB, MARKEB), ("Marke B", None)])
def test_eingang_setzt_die_marke_auch_fuer_den_ausfuehrer(client, marken, monkeypatch, kopf, erwartet):
    """Der Eingang setzt die Marke der Anfrage; ein Faden aus ``asyncio.to_thread`` (so laeuft der
    Plan-Ausfuehrer) sieht sie, und damit nennt ``space_for_step`` dort nur Spaces dieser Marke."""
    gesehen: list = []

    async def stufe(request, pe, trace_id, intent, body):
        gesehen.append(await asyncio.to_thread(
            lambda: (cs.anfrage_org(), space_for_step(f"custom.{ANDERE}.liste", ""))))
        return None

    monkeypatch.setattr(intro, "_custom_space_stufe", stufe)
    _frage(client, "erfundener gewöhnlicher Satz", kopf, getippt=False)
    assert gesehen == [(erwartet, f"custom.{ANDERE}" if erwartet == MARKEB else None)]
    assert cs.anfrage_org() == "vibemind"                         # ausserhalb der Anfrage unveraendert
