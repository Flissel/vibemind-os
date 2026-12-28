"""Zahlen-Tafel fuer eigene YouTube-Videos (deploy/headless/vorbilder/youtube_zahlen.py).

Alle Antworten sind erfunden, nichts geht an YouTube.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "deploy" / "headless" / "vorbilder"
sys.path.insert(0, str(ORDNER))

import youtube_zahlen as yz  # noqa: E402
from vorbilder_youtube import YouTubeFehler  # noqa: E402

A, B = "aaaaaaaaaa1", "bbbbbbbbbb2"
JETZT = datetime(2026, 12, 28, 13, 5, tzinfo=UTC)


class Antwort:
    def __init__(self, aufrufe, likes=0, kommentare=0):
        self.aufrufe, self.likes, self.kommentare = aufrufe, likes, kommentare


class FakeYouTube:
    def __init__(self, **werte):
        self.werte, self.fehler, self.gefragt = werte, None, []

    def einzelheiten(self, ids):
        self.gefragt.append(list(ids))
        if self.fehler:
            raise self.fehler
        return {k: v for k, v in self.werte.items() if k in ids}


@pytest.fixture
def ort(tmp_path):
    (tmp_path / "daten").mkdir()
    (tmp_path / "seite").mkdir()
    liste(tmp_path)
    return tmp_path


def liste(ort, **anders):
    daten = {"titel": "Zahlen", "videos": [{"id": A, "name": "Rad im Winter"}, {"id": B, "name": "Kette ölen"}]} | anders
    (ort / "daten" / "liste.json").write_text(json.dumps(daten), encoding="utf-8")


def lauf(ort, youtube, jetzt=JETZT):
    ergebnis = yz.lauf(ort / "daten", ort / "seite", youtube, jetzt)
    return ergebnis, (ort / "seite" / "index.md").read_text(encoding="utf-8")


def zeile(seite, name):
    treffer = [z for z in seite.splitlines() if z.startswith("|") and name in z]
    assert len(treffer) == 1, seite
    return [f.strip() for f in treffer[0].strip("|").split("|")]


def test_erste_messung(ort):
    youtube = FakeYouTube(**{A: Antwort(8, 1, 2), B: Antwort(1234)})
    ergebnis, seite = lauf(ort, youtube)
    assert ergebnis is True and youtube.gefragt == [[A, B]]
    assert seite.startswith("# Zahlen\n")
    assert zeile(seite, "Rad im Winter") == [f"[Rad im Winter](https://www.youtube.com/watch?v={A})", "8", "–",
                                             "28.12.2026 14:05"]
    assert zeile(seite, "Kette ölen")[1] == "1.234"
    assert "Rad im Winter: 1 Likes, 2 Kommentare" in seite
    assert "⚠" not in seite


def test_delta_gegen_den_letzten_lauf(ort):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    lauf(ort, FakeYouTube(**{A: Antwort(20), B: Antwort(5)}), JETZT + timedelta(hours=1))
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(23), B: Antwort(4)}), JETZT + timedelta(hours=2))
    assert zeile(seite, "Rad im Winter")[1:3] == ["23", "+3"]
    assert zeile(seite, "Kette ölen")[1:3] == ["4", "-1"]           # YouTube zieht Aufrufe auch wieder ab
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(23), B: Antwort(4)}), JETZT + timedelta(hours=3))
    assert zeile(seite, "Rad im Winter")[2] == "+0"


def test_verlauf_ein_wert_je_tag_hoechstens_fuenf(ort):
    for tag in range(7):
        for stunde in (0, 1):
            seite = lauf(ort, FakeYouTube(**{A: Antwort(tag * 10 + stunde), B: Antwort(1)}),
                         JETZT + timedelta(days=tag, hours=stunde))[1]
    assert "- Rad im Winter: 21 (30.12.) → 31 (31.12.) → 41 (01.01.) → 51 (02.01.) → 61 (03.01.)" in seite


def test_tag_zaehlt_nach_deutscher_zeit(ort):
    lauf(ort, FakeYouTube(**{A: Antwort(1), B: Antwort(1)}), datetime(2026, 12, 28, 22, 59, tzinfo=UTC))
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(2), B: Antwort(1)}), datetime(2026, 12, 28, 23, 1, tzinfo=UTC))
    assert "- Rad im Winter: 1 (28.12.) → 2 (29.12.)" in seite


def test_stoerung_laesst_zahlen_stehen_und_steht_oben(ort):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    kaputt = FakeYouTube()
    kaputt.fehler = YouTubeFehler("tagesmenge")
    ergebnis, seite = lauf(ort, kaputt, JETZT + timedelta(hours=1))
    assert ergebnis is False
    assert seite.splitlines()[2] == ("⚠ 28.12.2026 15:05: YouTube hat abgelehnt: Tagesmenge erreicht. "
                                     "Die Zahlen unten sind vom letzten gelungenen Abruf.")
    assert zeile(seite, "Rad im Winter")[1:] == ["8", "–", "28.12.2026 14:05"]
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(9), B: Antwort(5)}), JETZT + timedelta(hours=2))
    assert "⚠" not in seite and zeile(seite, "Rad im Winter")[2] == "+1"


def test_ohne_schluessel_steht_das_auf_der_seite(ort):
    ergebnis, seite = lauf(ort, None)
    assert ergebnis is False and "Der YouTube-Schlüssel ist nicht eingerichtet." in seite
    assert zeile(seite, "Rad im Winter")[1:] == ["–", "–", "–"]


@pytest.mark.parametrize("antwort", [{}, {B: Antwort(None)}])
def test_fehlendes_video_oder_fehlende_zahl(ort, antwort):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    ergebnis, seite = lauf(ort, FakeYouTube(**({A: Antwort(9)} | antwort)), JETZT + timedelta(hours=1))
    assert ergebnis is True
    assert zeile(seite, "Rad im Winter")[1:3] == ["9", "+1"]
    assert zeile(seite, "Kette ölen")[1:] == ["5", "–", "28.12.2026 14:05"]
    assert "⚠ YouTube liefert gerade keine Zahl für: Kette ölen." in seite


def test_liste_ist_sofort_wirksam_und_alte_videos_fallen_weg(ort):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    liste(ort, videos=[{"id": A, "name": "Neuer Name"}])
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(9)}), JETZT + timedelta(hours=1))
    assert zeile(seite, "Neuer Name")[2] == "+1" and "Kette" not in seite
    assert list(json.loads((ort / "daten" / "verlauf.json").read_text(encoding="utf-8"))["videos"]) == [A]


def test_nichts_wird_aelter_als_30_tage(ort):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    kaputt = FakeYouTube()
    kaputt.fehler = YouTubeFehler("nicht_erreichbar")
    _, seite = lauf(ort, kaputt, JETZT + timedelta(days=29))
    assert zeile(seite, "Rad im Winter")[1] == "8"
    _, seite = lauf(ort, kaputt, JETZT + timedelta(days=30, minutes=1))
    assert zeile(seite, "Rad im Winter")[1:] == ["–", "–", "–"] and "(28.12.)" not in seite
    assert "8" not in json.dumps(json.loads((ort / "daten" / "verlauf.json").read_text())["videos"].get(A, {}))


@pytest.mark.parametrize("inhalt", ["", "{", "[]", '{"titel": "x", "videos": []}',
                                    '{"titel": "x", "videos": [{"id": "zu-kurz", "name": "n"}]}',
                                    '{"titel": "x", "videos": [{"id": "aaaaaaaaaa1", "name": ""}]}',
                                    '{"titel": "x", "videos": [{"id": "aaaaaaaaaa1", "name": "n"}, '
                                    '{"id": "aaaaaaaaaa1", "name": "m"}]}'])
def test_kaputte_liste_ueberschreibt_die_seite_nicht(ort, inhalt):
    lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
    vorher = (ort / "seite" / "index.md").read_bytes()
    (ort / "daten" / "liste.json").write_text(inhalt, encoding="utf-8")
    youtube = FakeYouTube()
    with pytest.raises(yz.ListeFehler):
        yz.lauf(ort / "daten", ort / "seite", youtube, JETZT)
    assert youtube.gefragt == [] and (ort / "seite" / "index.md").read_bytes() == vorher


def test_kaputter_verlauf_wird_beiseite_gelegt(ort):
    verlauf = ort / "daten" / "verlauf.json"
    for inhalt in ("{kaputt", '{"videos": {"%s": {"aufrufe": "viele"}}}' % A):
        verlauf.write_text(inhalt, encoding="utf-8")
        ergebnis, seite = lauf(ort, FakeYouTube(**{A: Antwort(8), B: Antwort(5)}))
        assert ergebnis is True and zeile(seite, "Rad im Winter")[1:3] == ["8", "–"]
        assert (ort / "daten" / "verlauf.json.beschaedigt").read_text(encoding="utf-8") == inhalt


def test_namen_koennen_die_tabelle_nicht_zerlegen(ort):
    liste(ort, videos=[{"id": A, "name": "a | b [c](d)\n# e"}])
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(8)}))
    zeilen = [z for z in seite.splitlines() if A in z]
    assert len(zeilen) == 1 and zeilen[0].count(" | ") == 3
    assert "\n# e" not in seite


def test_startwerte_aus_frueheren_messungen(ort):
    """So sieht ``verlauf.json`` aus, wenn der Betreiber alte Werte mitnimmt (README)."""
    alt = {"zeit": "2026-12-24T14:17:00Z", "aufrufe": 8, "likes": 0, "kommentare": None, "delta": None,
           "tage": {"2026-12-24": 8}}
    (ort / "daten" / "verlauf.json").write_text(json.dumps({"videos": {A: alt}}), encoding="utf-8")
    _, seite = lauf(ort, FakeYouTube(**{A: Antwort(43), B: Antwort(1)}))
    assert zeile(seite, "Rad im Winter")[1:3] == ["43", "+35"]
    assert "- Rad im Winter: 8 (24.12.) → 43 (28.12.)" in seite


# --- Dienst -------------------------------------------------------------------------------------------------

def test_schleife_laeuft_nach_fehlern_weiter_und_meldet_sich_gesund(ort, tmp_path):
    ende, zaehler, puls = threading.Event(), [], tmp_path / "puls"

    def einmal():
        zaehler.append(1)
        if len(zaehler) == 3:
            ende.set()
        raise RuntimeError("kaputt")

    yz.schleife(einmal, 0.001, ende, puls)
    assert len(zaehler) == 3 and puls.exists()


def test_gesund(tmp_path):
    puls = tmp_path / "puls"
    assert yz.gesund(puls, 3600) is False
    puls.touch()
    assert yz.gesund(puls, 3600) is True
    alt = puls.stat().st_mtime - 3600 * 2 - 60
    os.utime(puls, (alt, alt))
    assert yz.gesund(puls, 3600) is False


@pytest.mark.parametrize("wert,erwartet", [(None, 3600), ("900", 900), ("5", 3600), ("x", 3600), ("999999", 3600)])
def test_abstand_hat_grenzen(wert, erwartet):
    assert yz.abstand_aus({} if wert is None else {"ZAHLEN_ABSTAND_S": wert}) == erwartet
