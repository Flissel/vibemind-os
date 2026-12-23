"""Wort-Zeiten der Video-Werkbank: Zuordnung einer Erkennung auf den eigenen Text, Schaetzung und Einrasten am Ton."""
import sys

import pytest

from spaces.marketing.workers import video_worte as vw
from spaces.marketing.workers.tests.ton_helfer import stille, ton

R = 24000


def _satz(*teile):            # zugeschnittener Satz: 0,04 Rand, Teile, 0,06 Rand
    return stille(0.04) + b"".join(teile) + stille(0.06)


def test_zuordnen_legt_erkannte_zeiten_auf_eigene_woerter():
    zeiten, anteil = vw.zuordnen(["Null", "Server", "stehen."],
                                 [("null", 0.1, 0.4), ("Server", 0.4, 0.9), ("stehen", 0.9, 1.4)])
    assert [tuple(round(x, 6) for x in z) for z in zeiten] == [(0.1, 0.4), (0.4, 0.9), (0.9, 1.4)] and anteil == 1.0


def test_zuordnen_ueberlebt_andere_schreibung_und_fehlendes_wort():
    zeiten, anteil = vw.zuordnen(["Seit", "2026", "gilt", "das."], [("seit", 0.0, 0.3), ("das", 1.2, 1.5)])
    assert zeiten[1] is None and zeiten[2] is None
    assert [round(x, 6) for x in zeiten[0]] == [0.0, 0.3] and [round(x, 6) for x in zeiten[3]] == [1.2, 1.5]
    assert 0.3 < anteil < 0.7


def test_satz_worte_wort_beginnt_nach_der_sprechpause():
    # die Erkennung schlaegt die Pause dem zweiten Wort zu (Anfang 0,54 statt 0,84)
    daten = _satz(ton(0.50), stille(0.30), ton(0.50))
    worte, quelle = vw.satz_worte("Eins zwei.", daten, R, [("Eins", 0.04, 0.54), ("zwei", 0.54, 1.34)])
    assert quelle == "erkannt" and round(worte[1].start_s, 2) == 0.84 and round(worte[0].ende_s, 2) == 0.54
    assert round(worte[0].start_s, 2) == 0.04 and round(worte[-1].ende_s, 2) == 1.34


def test_ohne_erkennung_geschaetzt_und_trotzdem_eingerastet():
    daten = _satz(ton(0.50), stille(0.30), ton(0.50))
    worte, quelle = vw.satz_worte("Eins zwei.", daten, R, None)
    assert quelle == "geschaetzt" and [w.text for w in worte] == ["Eins", "zwei."]
    assert round(worte[1].start_s, 2) == 0.84


def test_zu_wenig_zugeordnet_gilt_als_geschaetzt():
    _, quelle = vw.satz_worte("Eins zwei drei vier.", _satz(ton(1.0)), R, [("uff", 0.1, 0.2)])
    assert quelle == "geschaetzt"


@pytest.mark.parametrize("text", ["2026.", "Nein!", "KI"])
def test_ein_wort_hat_positive_dauer(text):
    worte, _ = vw.satz_worte(text, _satz(ton(0.4)), R, None)
    assert len(worte) == 1 and worte[0].ende_s > worte[0].start_s


def test_wortfolge_steigt_auch_bei_wirrer_erkennung():
    worte, _ = vw.satz_worte("Eins zwei drei.", _satz(ton(1.2)), R,
                             [("drei", 0.1, 0.3), ("eins", 0.9, 1.0), ("zwei", 0.2, 0.25)])
    assert all(a.start_s < a.ende_s <= b.start_s + 1e-9 for a, b in zip(worte, worte[1:]))
    assert all(0 <= w.start_s and w.ende_s <= 1.30 + 1e-9 for w in worte)


def test_erkennung_mit_mehr_woertern_als_der_text():
    worte, quelle = vw.satz_worte("Null Server.", _satz(ton(1.0)), R,
                                  [("aeh", 0.05, 0.2), ("null", 0.2, 0.5), ("die", 0.5, 0.6), ("Server", 0.6, 1.0)])
    assert quelle == "erkannt" and [w.text for w in worte] == ["Null", "Server."]
    assert all(a.start_s < a.ende_s <= b.start_s + 1e-9 for a, b in zip(worte, worte[1:]))
    assert round(worte[1].start_s, 6) == 0.6 and worte[-1].ende_s > worte[-1].start_s


def test_erkennen_ohne_bibliothek_gibt_none(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)      # Import scheitert
    monkeypatch.setattr(vw, "_modell", None, raising=False)
    assert vw.erkennen(tmp_path / "satz.wav") is None
