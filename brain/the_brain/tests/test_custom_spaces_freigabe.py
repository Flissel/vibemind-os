"""Custom Spaces im Gehirn (Stufe 6): Neu lesen bei Aenderung und die Freigabe-Datei.

Alle Namen, Adressen und Inhalte sind erfunden. Kein Netz.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402

HOST = "198.51.100.7"
KENNUNG = "reisekasse"

EINTRAG = {
    "id": "custom.reisekasse", "kennung": KENNUNG, "prefix": "custom.reisekasse.",
    "basis": "http://198.51.100.7:6201",
    "capabilities": [
        {"name": "custom.reisekasse.liste", "writes": False, "methode": "GET", "pfad": "/api/ausgaben",
         "parameter": []},
    ],
    "agent": {
        "name": "Reisekasse-Helfer", "agent_name": "space-reisekasse", "agent_id": "00000000-0000-0000-0000-000000000000",
        "werkzeuge": [
            {"name": "liste", "voller_name": "mcp_custom_reisekasse_liste", "schreibt": False,
             "beschreibung": "Zeigt die erfassten Ausgaben.", "parameter": []},
        ],
    },
    "beispielsaetze": {"liste": [f"zeig mir die Ausgaben Nummer {i}" for i in range(3)]},
    "gegenbeispiele": [f"wie wird das Wetter an Tag {i}" for i in range(3)],
    "prueffaelle": [{"satz": "welche Ausgaben gibt es", "werkzeug": "liste"}],
}

ERGEBNIS = {"frei": True, "treffer": 4, "faelle": 4, "gegen_treffer": 0}


def _schreiben(pfad: Path, inhalt, *, text: bool = False) -> None:
    """Schreibt und rueckt die Aenderungszeit vor: unter Windows ist sie sonst zu grob."""
    alt = pfad.stat().st_mtime_ns if pfad.exists() else 0
    pfad.write_text(inhalt if text else json.dumps(inhalt), encoding="utf-8")
    neu = max(alt, pfad.stat().st_mtime_ns) + 2_000_000_000
    os.utime(pfad, ns=(neu, neu))


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    zusatz, freigabe = tmp_path / "custom-spaces.json", tmp_path / "custom_freigabe.json"
    monkeypatch.setenv(cs.DATEI_ENV, str(zusatz))
    monkeypatch.setenv(cs.HOST_ENV, HOST)
    monkeypatch.setenv(cs.FREIGABE_ENV, str(freigabe))
    monkeypatch.setattr(cs, "_im_container", lambda: True)
    cs.laden(neu=True)
    yield zusatz, freigabe
    monkeypatch.delenv(cs.DATEI_ENV, raising=False)
    cs.laden(neu=True)


def _eintrag(mit_agent: bool = True, **aenderung):
    roh = copy.deepcopy(EINTRAG)
    if not mit_agent:
        for feld in ("agent", "beispielsaetze", "gegenbeispiele", "prueffaelle"):
            roh.pop(feld)
    roh.update(aenderung)
    return {"gehirn": [roh]}


def test_neue_datei_wird_ohne_neustart_gelesen(umgebung):
    zusatz, _ = umgebung
    assert cs.laden() == ()                                   # die Datei fehlt noch
    _schreiben(zusatz, _eintrag())
    assert [s.kennung for s in cs.laden()] == [KENNUNG]       # ohne neu=True
    assert cs.faehigkeit("custom.reisekasse.liste") is not None


def test_geaenderte_datei_wird_neu_gelesen_und_entfernte_verschwindet(umgebung):
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    assert len(cs.laden()) == 1
    _schreiben(zusatz, {"gehirn": []})
    assert cs.laden() == () and cs.faehigkeit("custom.reisekasse.liste") is None
    zusatz.unlink()
    assert cs.laden() == ()


def test_unveraenderte_datei_wird_nicht_noch_einmal_gelesen(umgebung, monkeypatch):
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    cs.laden()
    aufrufe = []
    echt = cs._lesen
    monkeypatch.setattr(cs, "_lesen", lambda: aufrufe.append(1) or echt())
    for _ in range(3):
        cs.laden()
    assert aufrufe == []


def test_space_nachschlagen(umgebung):
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    assert cs.space(KENNUNG).id == "custom.reisekasse"
    assert cs.space("gibts_nicht") is None and cs.space(None) is None and cs.space(7) is None


def test_frei_nur_mit_freigabe_und_gleichem_fingerabdruck(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    assert cs.freie_spaces("vibemind") == ()                             # keine Freigabe-Datei
    cs.freigabe_setzen(s, {**ERGEBNIS, "frei": False})
    assert cs.freie_spaces("vibemind") == ()                             # Freigabe verweigert
    cs.freigabe_setzen(s, ERGEBNIS)
    assert [x.kennung for x in cs.freie_spaces("vibemind")] == [KENNUNG]
    eintrag = json.loads(freigabe.read_text(encoding="utf-8"))[KENNUNG]
    assert set(eintrag) == {"fingerabdruck", "frei", "treffer", "faelle", "gegen_treffer", "zeit"}
    assert eintrag["fingerabdruck"] == cs.fingerabdruck(s) and eintrag["frei"] is True
    assert (eintrag["treffer"], eintrag["faelle"], eintrag["gegen_treffer"]) == (4, 4, 0)
    # falscher Fingerabdruck in der Datei
    daten = json.loads(freigabe.read_text(encoding="utf-8"))
    daten[KENNUNG]["fingerabdruck"] = "0" * 64
    _schreiben(freigabe, daten)
    assert cs.freie_spaces("vibemind") == ()


@pytest.mark.parametrize("frei", ["true", 1, "ja", None, [True]])
def test_nur_ein_echtes_true_gilt_als_frei(umgebung, frei):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    _schreiben(freigabe, {KENNUNG: {"fingerabdruck": cs.fingerabdruck(s), "frei": frei}})
    assert cs.freie_spaces("vibemind") == ()


def test_neue_fassung_ohne_aufnehmen_ist_nicht_frei(umgebung):
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    assert len(cs.freie_spaces("vibemind")) == 1
    neu = _eintrag()
    neu["gehirn"][0]["beispielsaetze"]["liste"][0] = "zeig mir bitte alle Ausgaben"
    _schreiben(zusatz, neu)
    assert cs.freie_spaces("vibemind") == ()                             # kein aufnehmen dazwischen
    assert len(cs.laden()) == 1                                # der Space selbst gilt weiter
    cs.freigabe_setzen(cs.laden()[0], ERGEBNIS)
    assert len(cs.freie_spaces("vibemind")) == 1                         # nach aufnehmen wieder frei


def test_freigabe_aus_anderem_prozess_wird_gesehen(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    _schreiben(freigabe, {KENNUNG: {"fingerabdruck": cs.fingerabdruck(s), "frei": False,
                                    "treffer": 1, "faelle": 4, "gegen_treffer": 0, "zeit": 1.0}})
    assert cs.freie_spaces("vibemind") == ()                             # Stand in diesem Prozess gemerkt
    # Prozess B schreibt von Hand: nur Aenderungszeit und Inhalt aendern sich
    _schreiben(freigabe, {KENNUNG: {"fingerabdruck": cs.fingerabdruck(s), "frei": True,
                                    "treffer": 4, "faelle": 4, "gegen_treffer": 0, "zeit": 2.0}})
    assert [x.kennung for x in cs.freie_spaces("vibemind")] == [KENNUNG]


def test_entfernen_nimmt_die_freigabe_weg(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    assert len(cs.freie_spaces("vibemind")) == 1
    cs.freigabe_loeschen(KENNUNG)
    assert cs.freie_spaces("vibemind") == ()
    assert KENNUNG not in json.loads(freigabe.read_text(encoding="utf-8"))


def test_entfernen_eines_unbekannten_ist_kein_fehler(umgebung):
    zusatz, freigabe = umgebung
    cs.freigabe_loeschen("gibts_nicht")                        # keine Datei
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    cs.freigabe_loeschen("gibts_nicht")                        # Datei, anderer Eintrag
    assert len(cs.freie_spaces("vibemind")) == 1
    _schreiben(freigabe, "{", text=True)
    cs.freigabe_loeschen(KENNUNG)                              # kaputte Datei: kein Fehler


def test_kaputte_freigabe_datei_heisst_nichts_ist_frei(umgebung, caplog):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    cs.freigabe_setzen(s, ERGEBNIS)
    assert len(cs.freie_spaces("vibemind")) == 1
    for inhalt in ("{", "", "[1,2]", '{"reisekasse": 5}', "\x00\x01"):
        caplog.clear()
        _schreiben(freigabe, inhalt, text=True)
        with caplog.at_level(logging.WARNING, logger=cs.logger.name):
            assert cs.freie_spaces("vibemind") == ()                     # wirft nicht
            assert cs.freie_spaces("vibemind") == ()
        warnungen = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnungen) <= 1                             # hoechstens eine je Aenderung
        text = " ".join(r.getMessage() for r in caplog.records)
        assert "Ausgaben" not in text and "Wetter" not in text


def test_kaputte_freigabe_datei_wird_einmal_gemeldet(umgebung, caplog):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    cs.laden()
    _schreiben(freigabe, "{", text=True)
    with caplog.at_level(logging.WARNING, logger=cs.logger.name):
        for _ in range(4):
            assert cs.freie_spaces("vibemind") == ()
    assert len([r for r in caplog.records if r.levelno >= logging.WARNING]) == 1


def test_freigabe_ohne_agent_teil_ist_nie_frei(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag(mit_agent=False))
    (s,) = cs.laden()
    assert s.agent is None
    cs.freigabe_setzen(s, ERGEBNIS)
    assert cs.freie_spaces("vibemind") == ()


def test_freigabe_setzen_schreibt_atomar_und_behaelt_andere_eintraege(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    _schreiben(freigabe, {"anderer": {"fingerabdruck": "x", "frei": True}})
    cs.freigabe_setzen(s, ERGEBNIS)
    daten = json.loads(freigabe.read_text(encoding="utf-8"))
    assert set(daten) == {"anderer", KENNUNG}
    assert [p.name for p in freigabe.parent.iterdir() if p.name.endswith(".tmp")] == []


def test_freigabe_setzen_wirft_oserror_nach_oben(umgebung, tmp_path, monkeypatch):
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    blocker = tmp_path / "datei"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv(cs.FREIGABE_ENV, str(blocker / "unter" / "freigabe.json"))
    with pytest.raises(OSError):
        cs.freigabe_setzen(s, ERGEBNIS)


def test_freigabe_setzen_aus_mehreren_threads_verliert_nichts(umgebung):
    zusatz, freigabe = umgebung
    _schreiben(zusatz, _eintrag())
    (s,) = cs.laden()
    fehler = []

    def lauf(i):
        try:
            cs.freigabe_setzen(s, ERGEBNIS)
            cs.freigabe_loeschen(f"fremd{i}")
        except Exception as e:  # noqa: BLE001
            fehler.append(e)

    threads = [threading.Thread(target=lauf, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert fehler == []
    assert json.loads(freigabe.read_text(encoding="utf-8"))[KENNUNG]["frei"] is True


def test_ohne_variable_gilt_die_vorgabe_im_datenverzeichnis(monkeypatch):
    monkeypatch.delenv(cs.FREIGABE_ENV, raising=False)
    pfad = cs._freigabe_pfad()
    assert pfad.name == "custom_freigabe.json" and pfad.parent.name == "data"
    assert pfad.parent == Path(cs.__file__).resolve().parent.parent / "data"


def test_freie_spaces_prueft_den_fingerabdruck_der_gelesenen_fassung(umgebung, monkeypatch):
    """Befund 5: Spaces und Fingerabdruecke kamen aus zwei getrennten Griffen an die Sperre. Liest
    dazwischen ein anderer Faden neu, passte der Fingerabdruck nicht zur Fassung in der Hand. Jetzt
    zaehlt nur der Fingerabdruck der Fassung, die freie_spaces tatsaechlich prueft."""
    zusatz, _ = umgebung
    _schreiben(zusatz, _eintrag())
    (a,) = cs.laden()
    cs.freigabe_setzen(a, ERGEBNIS)
    b_roh = _eintrag(gegenbeispiele=["ein ganz anderes erfundenes Gegenbeispiel"])
    _schreiben(zusatz, b_roh)
    (b,) = cs.laden()                                         # der Zustand im Modul ist jetzt Fassung B
    assert cs.fingerabdruck(b) != cs.fingerabdruck(a)
    monkeypatch.setattr(cs, "laden", lambda **k: (a,))        # ... die Hand haelt noch Fassung A
    assert [s.kennung for s in cs.freie_spaces("vibemind")] == [KENNUNG]
    monkeypatch.setattr(cs, "laden", lambda **k: (b,))        # Fassung B ist nicht aufgenommen
    assert cs.freie_spaces("vibemind") == ()
