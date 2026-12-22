"""Zwischenspeicher fuer Figurbilder am PC und Schild der Figur im Erklaer-Rahmen (Video-Setup je Marke, Aufgabe 6).
Ohne Netz: die Bilder kommen aus einem nachgebauten `holen`."""
import hashlib
import os

import pytest

from spaces.marketing.claw import video_figuren, video_slides
from spaces.marketing.claw.tests.slide_hilfen import SAETZE_1_2_3, S

PNG = b"\x89PNG\r\n\x1a\n"
TEILE = ("zu", "halb", "offen")


def satz(art: str) -> dict[str, bytes]:
    return {t: PNG + f"{art}-{t}".encode() * 8 for t in TEILE}


def fassung(s: dict[str, bytes]) -> str:
    """Wie api/video_setup.figur_anlegen: SHA-256 ueber zu, halb, offen in dieser Reihenfolge."""
    return hashlib.sha256(s["zu"] + s["halb"] + s["offen"]).hexdigest()


SATZ_ALT, SATZ_NEU = satz("alt"), satz("neu")
ALT, NEU = fassung(SATZ_ALT), fassung(SATZ_NEU)


class Holen:
    """Nachgebautes holen(kennung, bild) -> bytes aus einem Satz; `anders` ersetzt einzelne Antworten."""

    def __init__(self, s: dict[str, bytes] | None = None, anders: dict | None = None):
        self.satz, self.anders = s or SATZ_ALT, anders or {}
        self.aufrufe: list[tuple[str, str]] = []

    def __call__(self, kennung, teil):
        self.aufrufe.append((kennung, teil))
        wert = self.anders.get(teil, self.satz[teil])
        if isinstance(wert, Exception):
            raise wert
        return wert


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    ort = tmp_path / "figuren"
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(ort))
    return ort


def inhalt(ordner) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(ordner.iterdir())}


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


def test_pruefsumme_wie_die_api():
    assert video_figuren.pruefsumme(SATZ_ALT) == ALT
    ein_bild = {t: SATZ_ALT["zu"] for t in TEILE}             # Figur aus einem Bild: drei gleiche Dateien
    assert video_figuren.pruefsumme(ein_bild) == hashlib.sha256(SATZ_ALT["zu"] * 3).hexdigest()


# --- dateien ------------------------------------------------------------------------------------------------------

def test_figuren_holt_und_legt_ab(ablage):
    holen = Holen()
    dateien = video_figuren.dateien("eule", ALT, holen)
    assert sorted(holen.aufrufe) == [("eule", "halb"), ("eule", "offen"), ("eule", "zu")]
    assert set(dateien) == set(TEILE)
    for teil, pfad in dateien.items():
        assert pfad == ablage / "eule" / ALT / f"{teil}.png" and pfad.read_bytes() == SATZ_ALT[teil]
    assert sorted(p.name for p in (ablage / "eule" / ALT).iterdir()) == ["halb.png", "offen.png", "zu.png"]


def test_figuren_aus_einem_bild(ablage):
    ein_bild = {t: SATZ_ALT["zu"] for t in TEILE}
    assert set(video_figuren.dateien("eule", fassung(ein_bild), Holen(ein_bild))) == set(TEILE)


def test_figuren_zweiter_aufruf_holt_nicht(ablage):
    erste = video_figuren.dateien("eule", ALT, Holen())
    holen = Holen()
    assert video_figuren.dateien("eule", ALT, holen) == erste and holen.aufrufe == []


def test_figuren_neue_fassung_raeumt_alte(ablage):
    video_figuren.dateien("eule", ALT, Holen())
    video_figuren.dateien("fuchs", ALT, Holen())
    fremd = ablage / "eule" / "notiz"            # kein Name einer Fassung: bleibt liegen
    fremd.mkdir()
    dateien = video_figuren.dateien("eule", NEU, Holen(SATZ_NEU))
    assert set(dateien) == set(TEILE)
    assert sorted(p.name for p in (ablage / "eule").iterdir()) == sorted([NEU, "notiz"])
    assert (ablage / "fuchs" / ALT / "zu.png").is_file()        # nur Fassungen derselben Kennung


def test_figuren_kein_png_leer(ablage):
    assert video_figuren.dateien("eule", ALT, Holen(anders={"halb": b"GIF89a kein png"})) == {}
    assert not (ablage / "eule" / ALT).exists()                 # nichts Halbes bleibt liegen
    # danach ein guter Abruf: alles da
    assert set(video_figuren.dateien("eule", ALT, Holen())) == set(TEILE)


@pytest.mark.parametrize("antwort", [None, b"", PNG + b"\x00" * (4 * 1024 * 1024), "text",
                                     OSError("weg"), RuntimeError("kaputt")],
                         ids=["none", "leer", "zu_gross", "text", "oserror", "fehler"])
def test_figuren_fehlendes_bild_leer(ablage, antwort):
    assert video_figuren.dateien("eule", ALT, Holen(anders={"offen": antwort})) == {}
    assert not (ablage / "eule" / ALT).exists()


def test_figuren_inhalt_passt_nicht_zur_fassung(ablage, caplog):
    # gueltige PNG, aber ein anderer Satz als die verlangte Fassung
    assert video_figuren.dateien("eule", NEU, Holen(SATZ_ALT)) == {}
    assert not (ablage / "eule" / NEU).exists()
    assert video_figuren.vorhandene("eule", NEU, ablage) == {}
    assert "Fassung" in caplog.text and "eule" not in caplog.text
    # ein einzelnes vertauschtes Bild reicht schon
    assert video_figuren.dateien("eule", NEU, Holen(SATZ_NEU, anders={"halb": SATZ_ALT["halb"]})) == {}
    assert not (ablage / "eule" / NEU).exists()


def test_figuren_fehler_raeumt_alte_nicht(ablage):
    video_figuren.dateien("eule", ALT, Holen())
    assert video_figuren.dateien("eule", NEU, Holen(SATZ_NEU, anders={"zu": None})) == {}
    assert sorted(p.name for p in (ablage / "eule").iterdir()) == [ALT]


def test_figuren_scheiternder_aufruf_laesst_vollstaendigen_satz(ablage):
    video_figuren.dateien("eule", ALT, Holen())
    vorher = inhalt(ablage / "eule" / ALT)
    # dieselbe Fassung liegt vollstaendig da: ein Abruf, der scheitern wuerde, findet gar nicht statt
    holen = Holen(anders={t: OSError("weg") for t in TEILE})
    assert set(video_figuren.dateien("eule", ALT, holen)) == set(TEILE) and holen.aufrufe == []
    # derselbe Ordner mit verdorbenem Inhalt: neu holen scheitert, der Ordner bleibt so stehen
    (ablage / "eule" / ALT / "halb.png").write_bytes(SATZ_NEU["halb"])
    verdorben = inhalt(ablage / "eule" / ALT)
    assert video_figuren.dateien("eule", ALT, holen) == {}
    assert inhalt(ablage / "eule" / ALT) == verdorben != vorher
    # und ein guter Abruf heilt ihn
    assert set(video_figuren.dateien("eule", ALT, Holen())) == set(TEILE)
    assert inhalt(ablage / "eule" / ALT) == vorher


def test_figuren_halber_ordner_wird_nachgeholt(ablage):
    ordner = ablage / "eule" / ALT
    ordner.mkdir(parents=True)
    (ordner / "zu.png").write_bytes(SATZ_ALT["zu"])
    holen = Holen()
    assert set(video_figuren.dateien("eule", ALT, holen)) == set(TEILE)
    assert len(holen.aufrufe) == 3


def test_figuren_halber_ordner_bleibt_bei_fehler(ablage):
    ordner = ablage / "eule" / ALT
    ordner.mkdir(parents=True)
    (ordner / "zu.png").write_bytes(SATZ_ALT["zu"])
    assert video_figuren.dateien("eule", ALT, Holen(anders={"offen": None})) == {}
    assert [p.name for p in ordner.iterdir()] == ["zu.png"]               # nichts weg, nichts dazu
    assert video_figuren.vorhandene("eule", ALT, ablage) == {}              # halb gilt nie als vollstaendig


@pytest.mark.parametrize("kennung, fassung_", [("../eule", ALT), ("Eule", ALT), ("", ALT), (None, ALT),
                                               ("eule", "../" + ALT[3:]), ("eule", ALT.upper()), ("eule", "a" * 63),
                                               ("eule", ""), ("eule", None)])
def test_figuren_ungueltig_holt_nicht(ablage, kennung, fassung_):
    holen = Holen()
    assert video_figuren.dateien(kennung, fassung_, holen) == {} and holen.aufrufe == []
    assert not ablage.exists() or list(ablage.rglob("*")) == []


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


# --- vorhandene: die Fassung bindet -------------------------------------------------------------------------------

def zwei_fassungen(ablage):
    """Beide Fassungen vollstaendig in der Ablage (etwa weil das Raeumen scheiterte); NEU ist die juengere."""
    for s, f in ((SATZ_ALT, ALT), (SATZ_NEU, NEU)):
        ordner = ablage / "eule" / f
        ordner.mkdir(parents=True)
        for t in TEILE:
            (ordner / f"{t}.png").write_bytes(s[t])
    os.utime(ablage / "eule" / ALT, (1_000_000, 1_000_000))


def test_zwei_fassungen_nur_die_verlangte(ablage):
    zwei_fassungen(ablage)
    for f in (ALT, NEU):                               # gleich welche juenger ist
        assert video_figuren.vorhandene("eule", f, ablage) == {t: ablage / "eule" / f / f"{t}.png" for t in TEILE}
        assert set(video_slides.figur_dateien("eule", ablage, f).values()) == {
            ablage / "eule" / f / f"{t}.png" for t in TEILE}


def test_befund_alte_fassung_kommt_nicht_zurueck(ablage):
    # Marke X hatte eule in Fassung ALT; die Kennung gehoert jetzt Marke Y mit Fassung NEU, das Holen scheitert
    video_figuren.dateien("eule", ALT, Holen())
    assert video_figuren.dateien("eule", NEU, Holen(SATZ_NEU, anders={"halb": OSError("weg")})) == {}
    assert video_figuren.vorhandene("eule", NEU, ablage) == {}
    assert video_slides.figur_dateien("eule", ablage, NEU) == {}
    assert (ablage / "eule" / ALT / "zu.png").is_file()           # liegt noch da, wird aber nicht genommen


# --- video_slides: Figur in der Ablage ----------------------------------------------------------------------------

def test_slides_findet_figur_in_ablage(ablage):
    assert video_slides.figur_dateien("eule", ablage, ALT) == {}
    video_figuren.dateien("eule", ALT, Holen())
    gefunden = video_slides.figur_dateien("eule", ablage, ALT)
    assert gefunden == {f"figur_{t}.png": ablage / "eule" / ALT / f"{t}.png" for t in TEILE}
    assert video_slides.figur_dateien("eule") == {}                     # ohne Ablage wie heute: nur das Repository
    for falsch in ("../eule", "Eule", None, 5):
        assert video_slides.figur_dateien(falsch, ablage, ALT) == {}


def test_slides_ablage_ohne_fassung_wird_nicht_gefragt(ablage, monkeypatch):
    video_figuren.dateien("eule", ALT, Holen())
    gefragt = []
    monkeypatch.setattr(video_figuren, "vorhandene", lambda *a: gefragt.append(a) or {})
    for fassung_ in (None, "", "kurz", ALT.upper()):
        assert video_slides.figur_dateien("eule", ablage, fassung_) == {}
        assert video_slides.figur_dateien("tux", ablage, fassung_) == video_slides.figur_dateien("tux") != {}
    assert video_slides.figur_dateien("eule", None, ALT) == {}
    assert gefragt == []


def test_slides_mit_ablage_und_fassung_kein_ersatz_aus_dem_repository(ablage):
    # tux liegt im Repository; mit Ablage und Fassung zaehlt allein die Ablage
    assert video_slides.figur_dateien("tux", ablage, ALT) == {}


def test_slides_ablage_unvollstaendig_oder_fremd(ablage):
    halb = ablage / "eule" / ALT
    halb.mkdir(parents=True)
    (halb / "zu.png").write_bytes(SATZ_ALT["zu"])
    assert video_slides.figur_dateien("eule", ablage, ALT) == {}
    kein_name = ablage / "fuchs" / "keine_fassung"
    kein_name.mkdir(parents=True)
    for t in TEILE:
        (kein_name / f"{t}.png").write_bytes(SATZ_ALT[t])
    assert video_slides.figur_dateien("fuchs", ablage, "keine_fassung") == {}
    assert video_slides.figur_dateien("fuchs", ablage, ALT) == {}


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


@pytest.mark.parametrize("leer", ["", None, "   ", " \t "])
def test_schild_leer_kein_zusatz(leer):
    html = rahmen(schild=leer)
    assert '<div class="figurname">Tux</div>' in html and " · <b>" not in html and "KI-Figur" not in html


def test_schild_maskiert():
    html = rahmen(schild="<b>laut</b>", figur_name="<i>Tux</i>")
    assert "&lt;b&gt;laut&lt;/b&gt;" in html and "<b>laut</b>" not in html
    assert "&lt;i&gt;Tux&lt;/i&gt; · <b>&lt;b&gt;laut&lt;/b&gt;</b>" in html
