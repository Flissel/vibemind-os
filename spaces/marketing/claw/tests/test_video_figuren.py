"""Zwischenspeicher fuer Figurbilder am PC und Schild der Figur im Erklaer-Rahmen (Video-Setup je Marke, Aufgabe 6).
Ohne Netz: die Bilder kommen aus einem nachgebauten `holen`."""
import hashlib
import os
import shutil
import time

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


# --- Personen: Clip, vorbereiteter Clip, Standbilder --------------------------------------------------------------

CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 64
FASSUNG = hashlib.sha256(CLIP).hexdigest()
CLIP_NEU = CLIP + b"\x02"
FASSUNG_NEU = hashlib.sha256(CLIP_NEU).hexdigest()
PERSON_SATZ = {"bereit": "bereit.mp4", "zu": "zu.png", "halb": "halb.png", "offen": "offen.png"}


def _vorbereiten(quelle, ordner, ausschnitt):
    (ordner / "bereit.mp4").write_bytes(b"bereit-" + ausschnitt.encode())
    for teil in ("zu", "halb", "offen"):
        (ordner / f"{teil}.png").write_bytes(video_figuren.PNG + b"x")
    return True


def nie(*a):
    raise AssertionError("nicht noch einmal")


def test_person_dateien_holt_und_bereitet_vor(ablage):
    gesehen = []

    def vorbereiten(quelle, ordner, ausschnitt):
        gesehen.append((quelle.name, quelle.read_bytes(), quelle.parent == ordner, ordner.parent))
        return _vorbereiten(quelle, ordner, ausschnitt)

    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "ende", lambda k: CLIP, vorbereiten)
    ordner = ablage / "sprecherin" / FASSUNG
    assert set(aus) == {"bereit", "zu", "halb", "offen"} and aus["bereit"] == ordner / "bereit.mp4"
    assert (ordner / "clip.mp4").read_bytes() == CLIP and aus["bereit"].read_bytes() == b"bereit-ende"
    assert aus == {k: ordner / n for k, n in PERSON_SATZ.items()}
    # vorbereitet wurde in einem eigenen Ordner neben dem Ziel, nicht im Ziel selbst
    assert gesehen == [("clip.mp4", CLIP, True, ablage / "sprecherin")]
    assert sorted(p.name for p in (ablage / "sprecherin").iterdir()) == [FASSUNG]           # nichts Temporaeres bleibt
    assert sorted(p.name for p in ordner.iterdir()) == sorted(["clip.mp4", "ausschnitt.txt", *PERSON_SATZ.values()])
    assert (ordner / video_figuren.AUSSCHNITT_DATEI).read_bytes() == b"ende"
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage) == aus
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage, ausschnitt="ende") == aus
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage, ausschnitt="mitte") == {}


def test_person_dateien_zweiter_aufruf_holt_nichts(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", nie, nie)


@pytest.mark.parametrize("roh", [None, b"", CLIP + b"anders", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64])
def test_person_dateien_falscher_clip(ablage, roh):
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: roh, _vorbereiten) == {}
    assert not (ablage / "sprecherin" / FASSUNG / "bereit.mp4").exists()


def test_person_dateien_clip_ohne_ftyp_oder_kein_bytes(ablage):
    ohne = b"\x00\x00\x00\x18moovmp42" + b"\x01" * 64              # passende Fassung, aber kein ftyp
    assert video_figuren.person_dateien("sprecherin", hashlib.sha256(ohne).hexdigest(), "mitte",
                                        lambda k: ohne, nie) == {}
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: bytearray(CLIP), nie) == {}
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", nie, nie) == {}      # holen wirft
    assert not (ablage / "sprecherin" / FASSUNG).exists()


def test_person_dateien_zu_gross(ablage):
    gross = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * (video_figuren.CLIP_BYTES_MAX + 1 - 12)
    assert len(gross) == video_figuren.CLIP_BYTES_MAX + 1
    assert video_figuren.person_dateien("sprecherin", hashlib.sha256(gross).hexdigest(), "mitte",
                                        lambda k: gross, nie) == {}
    assert not (ablage / "sprecherin").exists() or list((ablage / "sprecherin").rglob("*")) == []


@pytest.mark.parametrize("art", ["falsch", "wirft", "halb"])
def test_person_dateien_vorbereiten_scheitert(ablage, art):
    def vorbereiten(quelle, ordner, ausschnitt):
        (ordner / "bereit.mp4").write_bytes(b"bereit")
        (ordner / "zu.png").write_bytes(video_figuren.PNG)
        if art == "wirft":
            raise RuntimeError("kaputt")
        if art == "halb":                                         # sagt ja, aber der Satz ist nicht vollstaendig
            return True
        for teil in ("halb", "offen"):
            (ordner / f"{teil}.png").write_bytes(video_figuren.PNG)
        return False

    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, vorbereiten) == {}
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage) == {}
    assert not (ablage / "sprecherin" / FASSUNG).exists()
    assert [p.name for p in (ablage / "sprecherin").iterdir()] == []           # kein temporaerer Ordner bleibt
    # danach ein guter Lauf: alles da
    assert set(video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)) == set(
        PERSON_SATZ)


def test_person_dateien_standbild_kein_png(ablage):
    def vorbereiten(quelle, ordner, ausschnitt):
        _vorbereiten(quelle, ordner, ausschnitt)
        (ordner / "halb.png").write_bytes(b"GIF89a")
        return True

    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, vorbereiten) == {}
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage) == {}


def test_person_dateien_alte_fassung_geht(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    assert video_figuren.lippen_pfad("sprecherin", FASSUNG, "a" * 64, ablage) is not None   # alte hat lippen/
    (ablage / "sprecherin" / FASSUNG / "lippen" / ("a" * 64 + ".mp4")).write_bytes(b"lippen")
    video_figuren.person_dateien("redner", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    # ein Fehler beim neuen Satz raeumt die alte Fassung nicht
    assert video_figuren.person_dateien("sprecherin", FASSUNG_NEU, "mitte", lambda k: None, _vorbereiten) == {}
    assert sorted(p.name for p in (ablage / "sprecherin").iterdir()) == [FASSUNG]
    aus = video_figuren.person_dateien("sprecherin", FASSUNG_NEU, "mitte", lambda k: CLIP_NEU, _vorbereiten)
    assert set(aus) == set(PERSON_SATZ)
    assert sorted(p.name for p in (ablage / "sprecherin").iterdir()) == [FASSUNG_NEU]
    assert (ablage / "redner" / FASSUNG / "clip.mp4").is_file()                 # nur Fassungen derselben Kennung


def test_person_dateien_unvollstaendiges_ziel_wird_ersetzt(ablage):
    ordner = ablage / "sprecherin" / FASSUNG
    ordner.mkdir(parents=True)
    (ordner / "zu.png").write_bytes(b"alt")
    (ordner / "clip.mp4").write_bytes(b"verdorben")
    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "anfang", lambda k: CLIP, _vorbereiten)
    assert set(aus) == set(PERSON_SATZ)
    assert (ordner / "clip.mp4").read_bytes() == CLIP and (ordner / "zu.png").read_bytes() == video_figuren.PNG + b"x"


def test_person_dateien_verdorbener_clip_wird_neu_geholt(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    (ablage / "sprecherin" / FASSUNG / "clip.mp4").write_bytes(b"verdorben")
    geholt = []
    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: geholt.append(k) or CLIP,
                                       _vorbereiten)
    assert set(aus) == set(PERSON_SATZ) and geholt == ["sprecherin"]
    assert (ablage / "sprecherin" / FASSUNG / "clip.mp4").read_bytes() == CLIP


@pytest.mark.parametrize("kennung, fassung_", [("../sprecherin", FASSUNG), ("Sprecherin", FASSUNG), (None, FASSUNG),
                                               ("sprecherin", FASSUNG.upper()), ("sprecherin", "../x"),
                                               ("sprecherin", None)])
def test_person_dateien_ungueltig_holt_nicht(ablage, kennung, fassung_):
    assert video_figuren.person_dateien(kennung, fassung_, "mitte", nie, nie) == {}
    assert video_figuren.person_vorhandene(kennung, fassung_, ablage) == {}
    assert not ablage.exists() or list(ablage.rglob("*")) == []


# --- Personen: Ausschnitt -----------------------------------------------------------------------------------------

class Zaehler:
    """Zaehlt Aufrufe von holen_clip und vorbereiten; mit `scheitert` scheitert vorbereiten nach einem halben Satz."""

    def __init__(self, scheitert=False):
        self.geholt, self.vorbereitet, self.scheitert = [], [], scheitert

    def holen(self, kennung):
        self.geholt.append(kennung)
        return CLIP

    def vorbereiten(self, quelle, ordner, ausschnitt):
        self.vorbereitet.append(ausschnitt)
        assert quelle.read_bytes() == CLIP
        if self.scheitert:
            (ordner / "bereit.mp4").write_bytes(b"halb")
            return False
        return _vorbereiten(quelle, ordner, ausschnitt)


def lippen_clip(ablage, schluessel="e" * 64):
    pfad = video_figuren.lippen_pfad("sprecherin", FASSUNG, schluessel, ablage)
    pfad.write_bytes(b"lippen-alt")
    return pfad


def test_person_dateien_gleicher_ausschnitt_nur_einmal(ablage):
    z = Zaehler()
    erste = video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", z.holen, z.vorbereiten)
    clip = lippen_clip(ablage)
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", z.holen, z.vorbereiten) == erste != {}
    assert z.geholt == ["sprecherin"] and z.vorbereitet == ["mitte"] and clip.read_bytes() == b"lippen-alt"


def test_person_dateien_anderer_ausschnitt_neu_vorbereitet(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    alt = [lippen_clip(ablage, "e" * 64), lippen_clip(ablage, "f" * 64)]
    z = Zaehler()
    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "ende", z.holen, z.vorbereiten)
    assert set(aus) == set(PERSON_SATZ) and aus["bereit"].read_bytes() == b"bereit-ende"
    assert z.geholt == [] and z.vorbereitet == ["ende"]                          # aus dem Clip der Ablage
    ordner = ablage / "sprecherin" / FASSUNG
    assert (ordner / "ausschnitt.txt").read_bytes() == b"ende" and (ordner / "clip.mp4").read_bytes() == CLIP
    assert not any(p.exists() for p in alt) and list((ordner / "lippen").iterdir()) == []
    assert [p.name for p in (ablage / "sprecherin").iterdir()] == [FASSUNG]       # kein temporaerer Rest
    # und danach nicht noch einmal
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "ende", nie, nie) == aus


@pytest.mark.parametrize("marke", ["fehlt", "kaputt", "zu_lang", "ordner"])
def test_person_dateien_ausschnitt_marke_fehlt_oder_kaputt(ablage, marke):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    datei = ablage / "sprecherin" / FASSUNG / "ausschnitt.txt"
    datei.unlink()
    if marke == "kaputt":
        datei.write_bytes(b"\xffmitte")
    elif marke == "zu_lang":
        datei.write_bytes(b"mitte" + b" " * 100)
    elif marke == "ordner":
        datei.mkdir()
    lippen = lippen_clip(ablage)
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage, ausschnitt="mitte") == {}
    z = Zaehler()
    if marke == "ordner":                       # ein Ordner an der Stelle der Marke laesst sich nicht ersetzen
        assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", z.holen, z.vorbereiten) == {}
        assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage) == {}
        return
    assert set(video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", z.holen, z.vorbereiten)) == set(
        PERSON_SATZ)
    assert z.geholt == [] and z.vorbereitet == ["mitte"] and not lippen.exists()
    assert datei.read_bytes() == b"mitte"


def test_person_dateien_neue_vorbereitung_scheitert_gibt_nichts_altes(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    lippen = lippen_clip(ablage)
    z = Zaehler(scheitert=True)
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "ende", z.holen, z.vorbereiten) == {}
    assert z.geholt == [] and z.vorbereitet == ["ende"]
    for ausschnitt in (None, "mitte", "ende"):                           # kein altes Material wird mehr gefunden
        assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage, ausschnitt=ausschnitt) == {}
    ordner = ablage / "sprecherin" / FASSUNG
    assert sorted(p.name for p in ordner.iterdir()) == ["clip.mp4", "lippen"] and not lippen.exists()
    assert video_figuren.vorhandene("sprecherin", FASSUNG, ablage) == {}             # auch keine alten Standbilder
    assert [p.name for p in (ablage / "sprecherin").iterdir()] == [FASSUNG]
    # der alte Ausschnitt kommt so wenig zurueck wie der neue ohne Vorbereitung
    assert video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", nie, lambda *a: False) == {}
    # ein guter Lauf danach: aus dem Clip der Ablage, ohne Holen
    aus = video_figuren.person_dateien("sprecherin", FASSUNG, "ende", nie, _vorbereiten)
    assert aus["bereit"].read_bytes() == b"bereit-ende"


@pytest.mark.parametrize("ausschnitt", [None, "", "Mitte", "../x", "a" * 21, 5])
def test_person_dateien_ungueltiger_ausschnitt(ablage, ausschnitt):
    assert video_figuren.person_dateien("sprecherin", FASSUNG, ausschnitt, nie, nie) == {}
    assert not ablage.exists() or list(ablage.rglob("*")) == []


def test_person_vorhandene_nur_echte_dateien(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    ordner = ablage / "sprecherin" / FASSUNG
    (ordner / "bereit.mp4").unlink()
    (ordner / "bereit.mp4").mkdir()
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage) == {}
    assert video_figuren.person_vorhandene("sprecherin", FASSUNG, ablage / "fehlt") == {}


# --- Personen aufraeumen ------------------------------------------------------------------------------------------

def person_ordner(wurzel, kennung, fassung_, lippen=True):
    ordner = wurzel / kennung / fassung_
    ordner.mkdir(parents=True)
    (ordner / "clip.mp4").write_bytes(CLIP)
    for name in PERSON_SATZ.values():
        (ordner / name).write_bytes(b"x")
    if lippen:
        (ordner / "lippen").mkdir()
        (ordner / "lippen" / ("b" * 64 + ".mp4")).write_bytes(b"lippen")
    return ordner


def bild_ordner(wurzel, kennung, fassung_):
    ordner = wurzel / kennung / fassung_
    ordner.mkdir(parents=True)
    for t in TEILE:
        (ordner / f"{t}.png").write_bytes(SATZ_ALT[t])
    return ordner


def verknuepfen(ziel, link):
    """Verknuepfung auf einen Ordner: Symlink, auf Windows sonst Junction; geht beides nicht, wird uebersprungen."""
    try:
        os.symlink(ziel, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        try:
            _winapi.CreateJunction(str(ziel), str(link))
            return
        except OSError:
            pass
    pytest.skip("Verknuepfungen lassen sich hier nicht anlegen")


def test_aufraeumen_nur_personen(ablage):
    bleibt = person_ordner(ablage, "sprecherin", FASSUNG)
    weg = person_ordner(ablage, "redner", FASSUNG_NEU)
    bild = bild_ordner(ablage, "eule", ALT)
    vorher = {p: p.read_bytes() for p in ablage.rglob("*") if p.is_file() and weg not in p.parents}
    assert video_figuren.personen_aufraeumen(frozenset({("sprecherin", FASSUNG)}), ablage) == 1
    assert not weg.exists() and bleibt.is_dir() and bild.is_dir()
    assert {p: p.read_bytes() for p in ablage.rglob("*") if p.is_file()} == vorher
    assert (bleibt / "lippen" / ("b" * 64 + ".mp4")).is_file()


def test_aufraeumen_andere_fassung_derselben_kennung(ablage, monkeypatch):
    alt = person_ordner(ablage, "sprecherin", FASSUNG, lippen=False)
    neu = person_ordner(ablage, "sprecherin", FASSUNG_NEU)
    monkeypatch.setenv("WERKBANK_FIGUREN_ABLAGE", str(ablage))
    assert video_figuren.personen_aufraeumen(frozenset({("sprecherin", FASSUNG_NEU)})) == 1   # Vorgabe: ablage()
    assert not alt.exists() and neu.is_dir()


def test_aufraeumen_leere_liste_raeumt_alle_personen(ablage):
    person_ordner(ablage, "sprecherin", FASSUNG)
    person_ordner(ablage, "redner", FASSUNG_NEU, lippen=False)
    bild = bild_ordner(ablage, "eule", ALT)
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 2
    assert sorted(p.relative_to(ablage).as_posix() for p in ablage.rglob("*")) == sorted(
        ["eule", f"eule/{ALT}", *(f"eule/{ALT}/{t}.png" for t in TEILE)])
    assert bild.is_dir()


@pytest.mark.parametrize("gueltig", [None, [("sprecherin", FASSUNG)], {"sprecherin": FASSUNG},
                                     frozenset({("sprecherin",)}), frozenset({("sprecherin", FASSUNG, "x")}),
                                     frozenset({("sprecherin", None)}), frozenset({"sprecherin"}), "kaputt"],
                         ids=["none", "liste", "dict", "einzeln", "dreifach", "none_fassung", "text_element", "text"])
def test_aufraeumen_kaputte_liste_loescht_nichts(ablage, gueltig):
    person_ordner(ablage, "sprecherin", FASSUNG)
    person_ordner(ablage, "redner", FASSUNG_NEU)
    vorher = sorted(p.relative_to(ablage).as_posix() for p in ablage.rglob("*"))
    assert video_figuren.personen_aufraeumen(gueltig, ablage) == 0
    assert sorted(p.relative_to(ablage).as_posix() for p in ablage.rglob("*")) == vorher


def test_aufraeumen_ohne_ablage(tmp_path):
    assert video_figuren.personen_aufraeumen(frozenset(), tmp_path / "fehlt") == 0
    assert not (tmp_path / "fehlt").exists()


def test_aufraeumen_fremder_inhalt_bleibt(ablage):
    ordner = person_ordner(ablage, "redner", FASSUNG_NEU)
    (ordner / "notiz").mkdir()                                       # mehr als Dateien und lippen/: bleibt stehen
    kein_name = person_ordner(ablage, "sprecherin", "keine_fassung")
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert (ordner / "clip.mp4").is_file() and (kein_name / "clip.mp4").is_file()


@pytest.mark.parametrize("sperrt", ["bereit.mp4", "clip.mp4", "b" * 64 + ".mp4", "umbenennen"])
def test_aufraeumen_halb_geloescht_wird_wieder_versucht(ablage, monkeypatch, sperrt):
    weg = person_ordner(ablage, "redner", FASSUNG_NEU)
    bild = bild_ordner(ablage, "eule", ALT)
    echt_remove, echt_rename = os.remove, os.rename

    def remove(pfad, *a, **k):
        if os.path.basename(pfad) == sperrt:
            raise PermissionError("gesperrt")
        return echt_remove(pfad, *a, **k)

    def rename(quelle, ziel, *a, **k):
        if sperrt == "umbenennen":
            raise PermissionError("gesperrt")
        return echt_rename(quelle, ziel, *a, **k)

    monkeypatch.setattr(os, "remove", remove)
    monkeypatch.setattr(os, "rename", rename)
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    monkeypatch.undo()
    rest = [p for p in (ablage / "redner").iterdir()]
    assert len(rest) == 1 and rest[0].is_dir()                              # steht noch, unter welchem Namen auch immer
    assert rest[0].name == (FASSUNG_NEU if sperrt == "umbenennen" else ".weg-" + FASSUNG_NEU)
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 1     # zweiter Lauf: erkannt und entfernt
    assert not weg.exists() and not (ablage / "redner").exists()
    assert bild.is_dir() and sorted(p.name for p in bild.iterdir()) == ["halb.png", "offen.png", "zu.png"]


def test_aufraeumen_unvollstaendig_sagt_es(ablage, monkeypatch, caplog):
    person_ordner(ablage, "redner", FASSUNG_NEU)
    echt_remove = os.remove

    def remove(pfad, *a, **k):
        if os.path.basename(pfad) == "clip.mp4":
            raise PermissionError("gesperrt")
        return echt_remove(pfad, *a, **k)

    monkeypatch.setattr(os, "remove", remove)
    with caplog.at_level("WARNING", logger="video_figuren"):
        assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert "unvollstaendig" in caplog.text and "redner" not in caplog.text and FASSUNG_NEU not in caplog.text
    assert str(ablage) not in caplog.text


def rest_ordner(figur, alt: bool, clip=True):
    rest = figur / ".abc123.teil"
    rest.mkdir(parents=True)
    if clip:
        (rest / "clip.mp4").write_bytes(CLIP)
    (rest / "unter").mkdir()
    (rest / "unter" / "bild.png").write_bytes(b"x")
    datei = figur / ".clip-xyz.teil"
    datei.write_bytes(CLIP)
    if alt:
        zeit = time.time() - video_figuren.VORBEREITUNG_SEKUNDEN_MAX - 60
        for p in (rest / "unter", rest, datei):
            os.utime(p, (zeit, zeit))
    return rest, datei


def test_aufraeumen_rest_unter_widerrufener_person(ablage):
    person_ordner(ablage, "redner", FASSUNG_NEU)
    rest_ordner(ablage / "redner", alt=False)                                 # frisch, aber die Person ist widerrufen
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 1
    assert not (ablage / "redner").exists()


def test_aufraeumen_nur_rest_einer_widerrufenen_person(ablage):
    rest_ordner(ablage / "redner", alt=False)              # erste Vorbereitung abgebrochen, nie ein Fassungs-Ordner
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert not (ablage / "redner").exists()


def person_rest(figur, *namen):
    """Temporaerer Ordner von person_dateien (Praefix .person-) mit den genannten Dateien, frisch."""
    rest = figur / ".person-abc123.teil"
    rest.mkdir(parents=True)
    for name in namen:
        (rest / name).write_bytes(b"x")
    return rest


def test_aufraeumen_person_rest_nur_halber_clip(ablage):
    rest = person_rest(ablage / "redner", ".clip-x.teil")      # abgebrochen, bevor clip.mp4 lag
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert not rest.exists() and not (ablage / "redner").exists()


def test_aufraeumen_person_rest_ohne_clip_mit_satz(ablage):
    rest = person_rest(ablage / "redner", "bereit.mp4", "zu.png", "halb.png", "offen.png")
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert not rest.exists() and not (ablage / "redner").exists()


def test_aufraeumen_person_rest_halb_entfernt_wird_wieder_versucht(ablage, monkeypatch):
    rest = person_rest(ablage / "redner", "clip.mp4", "bereit.mp4", "zu.png", "halb.png", "offen.png")
    echt_remove = os.remove

    def remove(pfad, *a, **k):
        if os.path.basename(pfad) == "halb.png":          # gleich in welcher Reihenfolge: clip.mp4 ist schon weg
            clip = os.path.join(os.path.dirname(pfad), "clip.mp4")
            if os.path.exists(clip):
                echt_remove(clip)
            raise PermissionError("gesperrt")
        return echt_remove(pfad, *a, **k)

    monkeypatch.setattr(os, "remove", remove)
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    monkeypatch.undo()
    assert rest.is_dir() and "halb.png" in [p.name for p in rest.iterdir()]
    assert not (rest / "clip.mp4").exists()                       # kein clip.mp4 mehr: erkannt am Namen
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert not (ablage / "redner").exists()


def test_person_dateien_temporaerer_ordner_traegt_praefix(ablage):
    namen = []

    def vorbereiten(quelle, ordner, ausschnitt):
        namen.append(ordner.name)
        return _vorbereiten(quelle, ordner, ausschnitt)

    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, vorbereiten)
    assert len(namen) == 1 and video_figuren.PERSON_REST_MUSTER.fullmatch(namen[0])
    assert namen[0].startswith(video_figuren.PERSON_REST_PRAEFIX)


@pytest.mark.parametrize("alt", [False, True], ids=["frisch", "alt"])
def test_aufraeumen_rest_unter_gueltiger_person(ablage, alt):
    ordner = person_ordner(ablage, "sprecherin", FASSUNG)
    rest, datei = rest_ordner(ablage / "sprecherin", alt=alt)
    assert video_figuren.personen_aufraeumen(frozenset({("sprecherin", FASSUNG)}), ablage) == 0
    assert (ordner / "clip.mp4").is_file()
    assert rest.exists() == (not alt) and datei.exists() == (not alt)    # frisch: eine Vorbereitung kann laufen


def _lippen_rest(figur, alter_s: float):
    """Temporaerer Ordner eines Lippen-Laufs (Praefix LIPPEN_REST_PRAEFIX) mit Tonstueck, `alter_s` alt."""
    rest = figur / f"{video_figuren.LIPPEN_REST_PRAEFIX}abc123.teil"
    rest.mkdir(parents=True)
    (rest / "ton.wav").write_bytes(b"RIFF")
    zeit = time.time() - alter_s
    for p in (rest / "ton.wav", rest):
        os.utime(p, (zeit, zeit))
    return rest


def test_aufraeumen_lippen_rest_eigene_frist(ablage):
    """Schluss-Fix F7: ein Lippen-Lauf haelt seinen Ordner laenger als eine Vorbereitung (Warten auf die Sperre und
    der Lauf selbst); bei einer gueltigen Person bleibt er bis LIPPEN_REST_SEKUNDEN_MAX, eine andere Art Rest nicht."""
    assert video_figuren.LIPPEN_REST_SEKUNDEN_MAX > video_figuren.VORBEREITUNG_SEKUNDEN_MAX
    person_ordner(ablage, "sprecherin", FASSUNG)
    gueltig = frozenset({("sprecherin", FASSUNG)})
    laeuft = _lippen_rest(ablage / "sprecherin", video_figuren.VORBEREITUNG_SEKUNDEN_MAX + 60)
    rest, datei = rest_ordner(ablage / "sprecherin", alt=True)
    assert video_figuren.personen_aufraeumen(gueltig, ablage) == 0
    assert laeuft.is_dir() and (laeuft / "ton.wav").is_file()
    assert not rest.exists() and not datei.exists()                       # Vorbereitungen: wie bisher
    shutil.rmtree(laeuft)
    alt = _lippen_rest(ablage / "sprecherin", video_figuren.LIPPEN_REST_SEKUNDEN_MAX + 60)
    assert video_figuren.personen_aufraeumen(gueltig, ablage) == 0
    assert not alt.exists() and (ablage / "sprecherin" / FASSUNG / "clip.mp4").is_file()


def test_aufraeumen_lippen_rest_widerrufene_person_sofort(ablage):
    person_ordner(ablage, "redner", FASSUNG_NEU)
    _lippen_rest(ablage / "redner", 60)
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 1
    assert not (ablage / "redner").exists()


def test_aufraeumen_rest_unter_bildfigur_unberuehrt(ablage):
    bild = bild_ordner(ablage, "eule", ALT)
    rest, datei = rest_ordner(ablage / "eule", alt=True, clip=False)
    (bild / ".zu-abc.teil").write_bytes(b"x")
    vorher = sorted(p.relative_to(ablage).as_posix() for p in ablage.rglob("*"))
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert sorted(p.relative_to(ablage).as_posix() for p in ablage.rglob("*")) == vorher


def test_aufraeumen_rest_als_verknuepfung_unberuehrt(ablage, tmp_path):
    person_ordner(ablage, "redner", FASSUNG_NEU)
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (draussen / "clip.mp4").write_bytes(CLIP)
    verknuepfen(draussen, ablage / "redner" / ".abc.teil")
    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 1
    assert (draussen / "clip.mp4").read_bytes() == CLIP
    assert video_figuren.verknuepfung(ablage / "redner" / ".abc.teil")


def test_aufraeumen_folgt_keiner_verknuepfung(ablage, tmp_path):
    draussen = tmp_path / "draussen"
    person_ordner(draussen, "x", FASSUNG)                            # sieht aus wie eine Person, liegt aber draussen
    ablage.mkdir()
    verknuepfen(draussen / "x", ablage / "sprecherin")               # Ordner der Kennung ist eine Verknuepfung
    redner = ablage / "redner"
    redner.mkdir()
    verknuepfen(draussen / "x" / FASSUNG, redner / FASSUNG_NEU)      # Ordner der Fassung ist eine Verknuepfung
    lippen_draussen = tmp_path / "lippen_draussen"
    lippen_draussen.mkdir()
    (lippen_draussen / ("c" * 64 + ".mp4")).write_bytes(b"fremd")
    ordner = person_ordner(ablage, "sprecher", FASSUNG, lippen=False)
    verknuepfen(lippen_draussen, ordner / "lippen")                  # lippen/ ist eine Verknuepfung
    vorher = sorted(p.relative_to(tmp_path).as_posix() for p in draussen.rglob("*"))

    assert video_figuren.personen_aufraeumen(frozenset(), ablage) == 0
    assert video_figuren.verknuepfung(ablage / "sprecherin") and video_figuren.verknuepfung(redner / FASSUNG_NEU)
    assert sorted(p.relative_to(tmp_path).as_posix() for p in draussen.rglob("*")) == vorher
    assert (lippen_draussen / ("c" * 64 + ".mp4")).read_bytes() == b"fremd"
    assert (ordner / "clip.mp4").is_file() and video_figuren.verknuepfung(ordner / "lippen")


# --- Lippen-Clips -------------------------------------------------------------------------------------------------

SCHLUESSEL = "d" * 64


def test_lippen_pfad(ablage):
    video_figuren.person_dateien("sprecherin", FASSUNG, "mitte", lambda k: CLIP, _vorbereiten)
    ordner = ablage / "sprecherin" / FASSUNG
    assert not (ordner / "lippen").exists()
    pfad = video_figuren.lippen_pfad("sprecherin", FASSUNG, SCHLUESSEL, ablage)
    assert pfad == ordner / "lippen" / f"{SCHLUESSEL}.mp4" and (ordner / "lippen").is_dir() and not pfad.exists()
    assert video_figuren.lippen_pfad("sprecherin", FASSUNG, SCHLUESSEL, ablage) == pfad        # zweimal geht
    falsch = [("sprecherin", FASSUNG, "../x"), ("sprecherin", FASSUNG.upper(), SCHLUESSEL),
              ("sprecherin", FASSUNG_NEU, SCHLUESSEL), ("../sprecherin", FASSUNG, SCHLUESSEL),
              ("sprecherin", FASSUNG, SCHLUESSEL.upper()), ("sprecherin", FASSUNG, None),
              ("redner", FASSUNG, SCHLUESSEL)]
    for kennung, fassung_, schluessel in falsch:
        assert video_figuren.lippen_pfad(kennung, fassung_, schluessel, ablage) is None
    assert not (ablage / "sprecherin" / FASSUNG_NEU).exists() and not (ablage / "redner").exists()


def test_lippen_pfad_vorgabe_und_verknuepfung(ablage, tmp_path):
    ordner = person_ordner(ablage, "sprecherin", FASSUNG, lippen=False)
    assert video_figuren.lippen_pfad("sprecherin", FASSUNG, SCHLUESSEL) == ordner / "lippen" / f"{SCHLUESSEL}.mp4"
    (ordner / "lippen").rmdir()
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    verknuepfen(draussen, ordner / "lippen")
    assert video_figuren.lippen_pfad("sprecherin", FASSUNG, SCHLUESSEL, ablage) is None


def test_lippen_begrenzen(ablage):
    lippen = person_ordner(ablage, "sprecherin", FASSUNG, lippen=False) / "lippen"
    lippen.mkdir()
    namen = [f"{i:064x}.mp4" for i in range(43)]
    for i, name in enumerate(namen):
        (lippen / name).write_bytes(b"x")
        os.utime(lippen / name, (1_000_000 + i * 10, 1_000_000 + i * 10))
    zwischen = lippen / ".teil-1.mp4"                                 # wird gerade geschrieben: kein Lippen-Clip
    zwischen.write_bytes(b"x")
    os.utime(zwischen, (1, 1))
    assert video_figuren.lippen_begrenzen("sprecherin", FASSUNG, ablage) == 3
    assert sorted(p.name for p in lippen.iterdir()) == sorted(namen[3:] + [zwischen.name])
    assert video_figuren.LIPPEN_BEHALTEN == 40
    assert video_figuren.lippen_begrenzen("sprecherin", FASSUNG, ablage) == 0
    assert video_figuren.lippen_begrenzen("sprecherin", FASSUNG_NEU, ablage) == 0             # kein Ordner
    assert video_figuren.lippen_begrenzen("../sprecherin", FASSUNG, ablage) == 0


def test_personen_werte():
    assert (video_figuren.CLIP, video_figuren.BEREIT, video_figuren.LIPPEN_ORDNER, video_figuren.SPERRE) == (
        "clip.mp4", "bereit.mp4", "lippen", "lippen.sperre")
    assert video_figuren.CLIP_BYTES_MAX == 48 * 1024 * 1024
    assert video_figuren.SCHLUESSEL_MUSTER.fullmatch("0" * 64) and not video_figuren.SCHLUESSEL_MUSTER.fullmatch(
        "0" * 63)
