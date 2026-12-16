"""Zwischenspeicher fuer Figurbilder am PC und Schild der Figur im Erklaer-Rahmen (Video-Setup je Marke, Aufgabe 6).
Ohne Netz: die Bilder kommen aus einem nachgebauten `holen`."""
import os

import pytest

from spaces.marketing.claw import video_figuren, video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S

PNG = b"\x89PNG\r\n\x1a\n"
ALT, NEU = "a" * 64, "b" * 64


def bild(teil: str) -> bytes:
    return PNG + teil.encode() * 8


class Holen:
    """Nachgebautes holen(kennung, bild) -> bytes; zaehlt die Aufrufe."""

    def __init__(self, antworten: dict | None = None):
        self.antworten = antworten or {}
        self.aufrufe: list[tuple[str, str]] = []

    def __call__(self, kennung, teil):
        self.aufrufe.append((kennung, teil))
        wert = self.antworten.get(teil, bild(teil))
        if isinstance(wert, Exception):
            raise wert
        return wert


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    ort = tmp_path / "figuren"
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(ort))
    return ort


# --- Ablage -------------------------------------------------------------------------------------------------------

def test_ablage_reihenfolge(tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(tmp_path / "eigen"))
    monkeypatch.setenv("MARKETING_STIL_ABLAGE", str(tmp_path / "stil"))
    assert video_figuren.ablage() == tmp_path / "eigen"
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", "  ")
    assert video_figuren.ablage() == tmp_path / "stil" / "_figuren"
    monkeypatch.delenv("WERKBANK_FIGUREN_ABLAGE")
    monkeypatch.delenv("MARKETING_STIL_ABLAGE")
    ort = video_figuren.ablage()
    assert ort.is_absolute() and "vibemind-os" not in ort.parts


# --- dateien ------------------------------------------------------------------------------------------------------

def test_figuren_holt_und_legt_ab(ablage):
    holen = Holen()
    dateien = video_figuren.dateien("eule", ALT, holen)
    assert sorted(holen.aufrufe) == [("eule", "halb"), ("eule", "offen"), ("eule", "zu")]
    assert set(dateien) == {"zu", "halb", "offen"}
    for teil, pfad in dateien.items():
        assert pfad == ablage / "eule" / ALT / f"{teil}.png" and pfad.read_bytes() == bild(teil)
    assert sorted(p.name for p in (ablage / "eule" / ALT).iterdir()) == ["halb.png", "offen.png", "zu.png"]


def test_figuren_zweiter_aufruf_holt_nicht(ablage):
    erste = video_figuren.dateien("eule", ALT, Holen())
    holen = Holen()
    assert video_figuren.dateien("eule", ALT, holen) == erste and holen.aufrufe == []


def test_figuren_neue_fassung_raeumt_alte(ablage):
    video_figuren.dateien("eule", ALT, Holen())
    video_figuren.dateien("fuchs", ALT, Holen())
    fremd = ablage / "eule" / "notiz"            # kein Name einer Fassung: bleibt liegen
    fremd.mkdir()
    dateien = video_figuren.dateien("eule", NEU, Holen())
    assert set(dateien) == {"zu", "halb", "offen"}
    assert sorted(p.name for p in (ablage / "eule").iterdir()) == [NEU, "notiz"]
    assert (ablage / "fuchs" / ALT / "zu.png").is_file()        # nur Fassungen derselben Kennung


def test_figuren_kein_png_leer(ablage):
    assert video_figuren.dateien("eule", ALT, Holen({"halb": b"GIF89a kein png"})) == {}
    assert not (ablage / "eule" / ALT).exists()                 # nichts Halbes bleibt liegen
    # danach ein guter Abruf: alles da
    assert set(video_figuren.dateien("eule", ALT, Holen())) == {"zu", "halb", "offen"}


@pytest.mark.parametrize("antwort", [None, b"", PNG + b"\x00" * (4 * 1024 * 1024), "text",
                                     OSError("weg"), RuntimeError("kaputt")],
                         ids=["none", "leer", "zu_gross", "text", "oserror", "fehler"])
def test_figuren_fehlendes_bild_leer(ablage, antwort):
    assert video_figuren.dateien("eule", ALT, Holen({"offen": antwort})) == {}
    assert not (ablage / "eule" / ALT).exists()


def test_figuren_fehler_raeumt_alte_nicht(ablage):
    video_figuren.dateien("eule", ALT, Holen())
    assert video_figuren.dateien("eule", NEU, Holen({"zu": None})) == {}
    assert sorted(p.name for p in (ablage / "eule").iterdir()) == [ALT]


@pytest.mark.parametrize("kennung, fassung", [("../eule", ALT), ("Eule", ALT), ("", ALT), (None, ALT),
                                              ("eule", "../" + ALT[3:]), ("eule", ALT.upper()), ("eule", "a" * 63),
                                              ("eule", ""), ("eule", None)])
def test_figuren_ungueltig_holt_nicht(ablage, kennung, fassung):
    holen = Holen()
    assert video_figuren.dateien(kennung, fassung, holen) == {} and holen.aufrufe == []
    assert not ablage.exists() or list(ablage.rglob("*")) == []


def test_figuren_halber_ordner_wird_nachgeholt(ablage):
    ordner = ablage / "eule" / ALT
    ordner.mkdir(parents=True)
    (ordner / "zu.png").write_bytes(bild("zu"))
    holen = Holen()
    assert set(video_figuren.dateien("eule", ALT, holen)) == {"zu", "halb", "offen"}
    assert len(holen.aufrufe) == 3


def test_figuren_ordner_als_verknuepfung_wird_nicht_benutzt(ablage, tmp_path):
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    ablage.mkdir()
    try:
        os.symlink(draussen, ablage / "eule", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Verknuepfungen lassen sich hier nicht anlegen")
    assert video_figuren.dateien("eule", ALT, Holen()) == {}
    assert list(draussen.iterdir()) == []


# --- video_slides: Figur in der Ablage ----------------------------------------------------------------------------

def test_slides_findet_figur_in_ablage(ablage):
    assert video_slides.figur_dateien("eule", ablage) == {}
    video_figuren.dateien("eule", ALT, Holen())
    gefunden = video_slides.figur_dateien("eule", ablage)
    assert gefunden == {f"figur_{t}.png": ablage / "eule" / ALT / f"{t}.png" for t in ("zu", "halb", "offen")}
    assert video_slides.figur_dateien("eule") == {}                     # ohne Ablage wie heute: nur das Repository
    # das Repository geht vor: tux kommt nie aus der Ablage
    (ablage / "tux" / ALT).mkdir(parents=True)
    assert video_slides.figur_dateien("tux", ablage) == video_slides.figur_dateien("tux")
    for falsch in ("../eule", "Eule", None, 5):
        assert video_slides.figur_dateien(falsch, ablage) == {}


def test_slides_ablage_unvollstaendig_oder_fremd(ablage):
    halb = ablage / "eule" / ALT
    halb.mkdir(parents=True)
    (halb / "zu.png").write_bytes(bild("zu"))
    assert video_slides.figur_dateien("eule", ablage) == {}
    kein_name = ablage / "fuchs" / "keine_fassung"
    kein_name.mkdir(parents=True)
    for t in ("zu", "halb", "offen"):
        (kein_name / f"{t}.png").write_bytes(bild(t))
    assert video_slides.figur_dateien("fuchs", ablage) == {}


# --- Schild im Erklaer-Rahmen -------------------------------------------------------------------------------------

ERKLAER = {"firma": "Acme", "titel": "Thema", "stufe": "Eins", "stufe_nr": 1, "stufen": 2, "figur": "tux",
           "figur_name": "Tux"}


def rahmen(**anders) -> str:
    plan = video_slides.zeitplan({"schritte": [S("titel", 0), S("zahl", 2)]}, SAETZE_1_2_3, 6.0)
    return video_slides.komposition({"variante": 0}, plan, {}, "ton.wav", 6.0, erklaer={**ERKLAER, **anders})


def test_schild_eigen():
    assert "Tux · <b>KI-Figur</b>" in rahmen()                          # ohne Feld die Vorgabe wie heute
    html = rahmen(schild="Maskottchen")
    assert "Tux · <b>Maskottchen</b>" in html and "KI-Figur" not in html


def test_schild_leer_kein_zusatz():
    for leer in ("", None):
        html = rahmen(schild=leer)
        assert '<div class="figurname">Tux</div>' in html and " · <b>" not in html and "KI-Figur" not in html


def test_schild_maskiert():
    html = rahmen(schild="<b>laut</b>", figur_name="<i>Tux</i>")
    assert "&lt;b&gt;laut&lt;/b&gt;" in html and "<b>laut</b>" not in html
    assert "&lt;i&gt;Tux&lt;/i&gt; · <b>&lt;b&gt;laut&lt;/b&gt;</b>" in html
