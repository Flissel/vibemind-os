"""Messwerte eines Vorbild-Videos aus Lauras Schnitten und Transkript: reine Rechnung, kein Netz, keine Datei."""
from __future__ import annotations

import math

import pytest

from spaces.video.regie.katalog.messwerte import messwerte

SCHNITTE = [{"id": "s1", "src_in_frame": 0, "src_out_frame_exclusive": 90}, {"id": "s2", "src_in_frame": 90,
            "src_out_frame_exclusive": 240}, {"id": "s3", "src_in_frame": 240, "src_out_frame_exclusive": 300},
            {"id": "s4", "src_in_frame": 300, "src_out_frame_exclusive": 600}]
SEGMENTE = [
    {"start_frame": 0, "end_frame": 280, "text": " ".join(["wort"] * 20)},
    {"start_frame": 280, "end_frame": 600, "text": "  ".join(["satz"] * 30) + "\n"},
]
ABSCHNITTE = [{"name": "einstieg", "ab_s": 0}, {"name": "hauptteil", "ab_s": 5}, {"name": "schluss", "ab_s": 16}]


def _alle_zahlen(wert: object) -> list[float]:
    if isinstance(wert, dict):
        return [z for v in wert.values() for z in _alle_zahlen(v)]
    if isinstance(wert, list):
        return [z for v in wert for z in _alle_zahlen(v)]
    if isinstance(wert, (int, float)) and not isinstance(wert, bool):
        return [float(wert)]
    return []


def test_messwerte_synthetisch() -> None:
    ergebnis = messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=600)
    assert ergebnis == {
        "version": 1,
        "dauer_s": 20.0,
        "szenen": 4,
        "szene_s": {"mittel": 5.0, "min": 2.0, "max": 10.0},
        "schnitte_je_minute": 9.0,
        "woerter": 50,
        "woerter_je_minute": 150.0,
        "anteile": [],
    }
    assert all(math.isfinite(z) for z in _alle_zahlen(ergebnis))


def test_anteile_aus_abschnitten() -> None:
    ergebnis = messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=600, abschnitte=ABSCHNITTE)
    assert ergebnis["anteile"] == [{"name": "einstieg", "anteil": 0.25}, {"name": "hauptteil", "anteil": 0.55},
                                   {"name": "schluss", "anteil": 0.2}]


def test_leere_abschnitte_wie_keine() -> None:
    assert messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, abschnitte=[])["anteile"] == []


def test_reihenfolge_egal() -> None:
    vorwaerts = messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=600, abschnitte=ABSCHNITTE)
    rueckwaerts = messwerte(list(reversed(SCHNITTE)), list(reversed(SEGMENTE)), rate_num=30, rate_den=1,
                            dauer_frames=600, abschnitte=ABSCHNITTE)
    assert vorwaerts == rueckwaerts


def test_ntsc_rate() -> None:
    ergebnis = messwerte([{"src_in_frame": 0, "src_out_frame_exclusive": 3003}], [], rate_num=30000, rate_den=1001)
    assert ergebnis["szene_s"]["mittel"] == 100.2
    assert ergebnis["dauer_s"] == 100.2
    assert ergebnis["szenen"] == 1
    assert ergebnis["schnitte_je_minute"] == 0.0


def test_dauer_ohne_frames_aus_letztem_schnitt() -> None:
    ergebnis = messwerte(SCHNITTE[:3], SEGMENTE, rate_num=30, rate_den=1)
    assert ergebnis["dauer_s"] == 10.0
    assert ergebnis["woerter_je_minute"] == 300.0


def test_dauer_nie_kuerzer_als_die_schnitte() -> None:
    ergebnis = messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=100)
    assert ergebnis["dauer_s"] == 20.0
    assert ergebnis == messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=600)
    assert messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, dauer_frames=900)["dauer_s"] == 30.0


GROSS = 10 ** 400


def _eingaben(feld: str, wert: object) -> tuple[list[dict], dict[str, object]]:
    schnitte = [dict(s) for s in SCHNITTE]
    kwargs: dict[str, object] = {"rate_num": 30, "rate_den": 1, "dauer_frames": 600,
                                 "abschnitte": [dict(a) for a in ABSCHNITTE]}
    if feld in ("src_in_frame", "src_out_frame_exclusive"):
        schnitte[1][feld] = wert
    elif feld == "ab_s":
        kwargs["abschnitte"][-1]["ab_s"] = wert  # type: ignore[index]
    else:
        kwargs[feld] = wert
    return schnitte, kwargs


FELDER = ("rate_num", "rate_den", "dauer_frames", "src_in_frame", "src_out_frame_exclusive", "ab_s")
WERTE = {"riesig": GROSS, "riesig-negativ": -GROSS, "bool": True, "nan": float("nan"), "inf": float("inf"),
         "text": "30", "none": None}


# dauer_frames=None ist gueltig (die Dauer kommt dann aus den Schnitten) und fehlt deshalb hier.
@pytest.mark.parametrize("feld, wert", [pytest.param(f, w, id=f"{f}-{name}") for f in FELDER
                                        for name, w in WERTE.items() if not (f == "dauer_frames" and w is None)])
def test_jede_ungueltige_zahl_ist_value_error(feld: str, wert: object) -> None:
    schnitte, kwargs = _eingaben(feld, wert)
    with pytest.raises(ValueError) as fehler:
        messwerte(schnitte, SEGMENTE, **kwargs)  # type: ignore[arg-type]
    assert type(fehler.value) is ValueError
    assert 0 < len(str(fehler.value)) < 200


@pytest.mark.parametrize("abschnitte", [
    pytest.param([{"name": "a", "ab_s": GROSS}], id="erster-riesig"),
    pytest.param([{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": GROSS}], id="zweiter-riesig"),
    pytest.param([{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": 1e308}], id="zweiter-1e308"),
])
def test_riesige_startsekunde_ist_value_error(abschnitte: list[dict]) -> None:
    with pytest.raises(ValueError) as fehler:
        messwerte(SCHNITTE, SEGMENTE, rate_num=30, rate_den=1, abschnitte=abschnitte)
    assert type(fehler.value) is ValueError


def test_riesiger_schnitt_ist_value_error() -> None:
    schnitte = [{"src_in_frame": GROSS, "src_out_frame_exclusive": GROSS + 30}]
    with pytest.raises(ValueError) as fehler:
        messwerte(schnitte, [], rate_num=30, rate_den=1)
    assert type(fehler.value) is ValueError


def test_ueberlappende_schnitte_zaehlen_einzeln() -> None:
    schnitte = [{"src_in_frame": 0, "src_out_frame_exclusive": 60}, {"src_in_frame": 30,
                                                                      "src_out_frame_exclusive": 90}]
    ergebnis = messwerte(schnitte, [], rate_num=30, rate_den=1)
    assert ergebnis["szene_s"] == {"mittel": 2.0, "min": 2.0, "max": 2.0}
    assert ergebnis["dauer_s"] == 3.0


@pytest.mark.parametrize("segmente", [
    [{"start_frame": 0, "end_frame": 10}],
    [{"text": None}],
    [{"text": 42}],
    [{"text": ["zwei", "woerter"]}],
    ["nur ein text"],
    [None],
])
def test_segmente_ohne_text_zaehlen_null(segmente: list[object]) -> None:
    ergebnis = messwerte(SCHNITTE, segmente, rate_num=30, rate_den=1)  # type: ignore[arg-type]
    assert ergebnis["woerter"] == 0
    assert ergebnis["woerter_je_minute"] == 0.0


@pytest.mark.parametrize("rate_num, rate_den", [(1, 10 ** 400), (10 ** 400, 1)])
def test_riesige_zahlen_scheitern_statt_unendlich(rate_num: int, rate_den: int) -> None:
    with pytest.raises(ValueError):
        messwerte(SCHNITTE, SEGMENTE, rate_num=rate_num, rate_den=rate_den)


def test_grosse_rate_bleibt_endlich() -> None:
    ergebnis = messwerte(SCHNITTE, SEGMENTE, rate_num=10 ** 12, rate_den=10 ** 10)
    assert all(math.isfinite(z) for z in _alle_zahlen(ergebnis))
    assert ergebnis["dauer_s"] == 6.0


@pytest.mark.parametrize("schnitte, segmente, kwargs", [
    ([], SEGMENTE, {"rate_num": 30, "rate_den": 1}),
    (SCHNITTE, SEGMENTE, {"rate_num": 0, "rate_den": 1}),
    (SCHNITTE, SEGMENTE, {"rate_num": -30, "rate_den": 1}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 0}),
    (SCHNITTE, SEGMENTE, {"rate_num": 29.97, "rate_den": 1}),
    (SCHNITTE, SEGMENTE, {"rate_num": True, "rate_den": 1}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "dauer_frames": 0}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "dauer_frames": 600.0}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "abschnitte": [{"name": "a", "ab_s": 1}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1,
                          "abschnitte": [{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": 20}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1,
                          "abschnitte": [{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": 8},
                                         {"name": "c", "ab_s": 8}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1,
                          "abschnitte": [{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": float("nan")}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1,
                          "abschnitte": [{"name": "a", "ab_s": 0}, {"name": "b", "ab_s": float("inf")}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "abschnitte": [{"name": "a", "ab_s": False}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "abschnitte": [{"name": "", "ab_s": 0}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "abschnitte": [{"ab_s": 0}]}),
    (SCHNITTE, SEGMENTE, {"rate_num": 30, "rate_den": 1, "abschnitte": ["einstieg"]}),
    ([{"src_in_frame": 0.0, "src_out_frame_exclusive": 90}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": 0, "src_out_frame_exclusive": "90"}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": 90, "src_out_frame_exclusive": 90}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": 90, "src_out_frame_exclusive": 30}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": -30, "src_out_frame_exclusive": 30}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": False, "src_out_frame_exclusive": True}], [], {"rate_num": 30, "rate_den": 1}),
    ([{"src_in_frame": 0}], [], {"rate_num": 30, "rate_den": 1}),
    (["s1"], [], {"rate_num": 30, "rate_den": 1}),
    ("keine liste", [], {"rate_num": 30, "rate_den": 1}),
    (SCHNITTE, "keine liste", {"rate_num": 30, "rate_den": 1}),
])
def test_ungueltig(schnitte: object, segmente: object, kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError) as fehler:
        messwerte(schnitte, segmente, **kwargs)  # type: ignore[arg-type]
    assert 0 < len(str(fehler.value)) < 200
