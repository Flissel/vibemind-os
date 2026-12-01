"""Die Bereichs-Spur: was der Agent des angesprochenen Bereichs aus einem Satz gemacht hat
(Entwurf 01.12.2026, Abschnitt 5.5, Baustufe B).

Alle Namen, Meldungen und Ergebnisse sind erfunden. Kein Netz, kein Neo4j.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import bereichs_spur as bs  # noqa: E402

SCHLUESSEL = {"auftrag_id", "bereich", "agent", "stand", "quelle", "begonnen", "beendet", "ergebnis",
              "ergebnis_laenge", "schritte", "schritte_gesamt"}


# ── Das Format ───────────────────────────────────────────────────────────────────────────

def test_spur_hat_genau_die_vereinbarten_schluessel():
    s = bs.spur(auftrag_id="a-1", bereich="coding", agent="coding-agent", stand="laeuft", quelle="coding_dienst")
    assert set(s) == SCHLUESSEL
    assert s["schritte"] is None and s["schritte_gesamt"] is None
    assert (s["ergebnis"], s["ergebnis_laenge"]) == (None, None)


def test_schritt_hat_genau_die_vereinbarten_schluessel():
    assert bs.schritt(1, "klick", zeit=101.0, ok=True, dauer_ms=90, meldung="erfundene Meldung") == {
        "nr": 1, "zeit": 101.0, "art": "klick", "ok": True, "dauer_ms": 90, "meldung": "erfundene Meldung"}
    assert bs.schritt(2, "tippen") == {"nr": 2, "zeit": None, "art": "tippen", "ok": None, "dauer_ms": None,
                                       "meldung": None}


@pytest.mark.parametrize("status, stand", [
    ("offen", "offen"), ("laeuft", "laeuft"), ("fertig", "fertig"), ("fehler", "gescheitert"),
    ("abgelehnt", "gescheitert"), ("abgelaufen", "gescheitert"), ("unsinn", "offen"), (None, "offen"),
])
def test_stand_aus_dem_status_der_auftragstabelle(status, stand):
    assert bs.stand_aus_auftrag(status) == stand


def test_unbekannter_stand_wird_offen():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="erledigt", quelle="auftragstabelle")
    assert s["stand"] == "offen"


def test_schritte_ergebnis_und_meldung_werden_begrenzt_und_die_echten_zahlen_bleiben():
    viele = [bs.schritt(i, "klick", ok=True, dauer_ms=10, meldung="m" * 500) for i in range(1, 101)]
    s = bs.spur(auftrag_id="a", bereich="desktop", agent="x", stand="fertig", quelle="desktop_aufgabenbuch",
                ergebnis="e" * 2000, schritte=viele)
    assert len(s["schritte"]) == bs.MAX_SCHRITTE == 60 and s["schritte_gesamt"] == 100
    assert len(s["schritte"][0]["meldung"]) == bs.MAX_MELDUNG == 200
    assert len(s["ergebnis"]) == bs.MAX_ERGEBNIS == 600 and s["ergebnis_laenge"] == 2000


def test_leere_liste_ist_etwas_anderes_als_nicht_gemeldet():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle", schritte=[])
    assert s["schritte"] == [] and s["schritte_gesamt"] == 0


def test_zeit_aus_zahl_und_iso_text():
    assert bs.sekunden(1700000000) == 1700000000.0
    assert bs.sekunden("2026-12-01T12:00:00+00:00") == 1796126400.0
    assert bs.sekunden("2026-12-01T12:00:00Z") == 1796126400.0
    assert bs.sekunden("unsinn") is None and bs.sekunden(None) is None and bs.sekunden(True) is None


def test_zeiten_der_spur_sind_sekunden():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle",
                begonnen="2026-12-01T12:00:00+00:00", beendet=1796126460)
    assert s["beendet"] - s["begonnen"] == 60.0


def test_unbrauchbare_schritte_fallen_weg_und_nichts_wirft():
    s = bs.spur(auftrag_id="a", bereich="b", agent="c", stand="fertig", quelle="auftragstabelle",
                schritte=[None, "x", {"nr": 1, "art": "klick"}, bs.schritt(2, "tippen"), {"art": ""}, {"nr": "k"}])
    assert [x["nr"] for x in s["schritte"]] == [1, 2]
    assert set(s["schritte"][0]) == {"nr", "zeit", "art", "ok", "dauer_ms", "meldung"}


def test_kennungen_werden_getrimmt_und_begrenzt_und_fremde_felder_fallen_weg():
    s = bs.spur(auftrag_id="  a-1  ", bereich="x" * 200, agent=None, stand="fertig", quelle="unbekannte_quelle",
                schritte=[{"nr": 1, "art": "  klick ", "angaben": {"x": 1}, "ok": "ja", "dauer_ms": "viel",
                           "meldung": 7}])
    assert s["auftrag_id"] == "a-1" and len(s["bereich"]) == 80 and s["agent"] == ""
    assert s["quelle"] == "auftragstabelle"                      # unbekannte Quelle: die allgemeine
    (schritt,) = s["schritte"]
    assert schritt == {"nr": 1, "zeit": None, "art": "klick", "ok": None, "dauer_ms": None, "meldung": None}
    assert "angaben" not in json.dumps(s)


def test_spur_wirft_nie():
    s = bs.spur(auftrag_id=object(), bereich=3, agent=[], stand=None, quelle=None, begonnen="x", beendet={},
                ergebnis=5, schritte="kaputt")
    assert set(s) == SCHLUESSEL and s["schritte"] is None and s["ergebnis"] is None
