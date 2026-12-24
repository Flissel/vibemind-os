"""Ablage des Werkbank-Arbeiters (Stufe C, 23.12.2026): Ordner des Auftrags, behaltener Ton je Reel-Szene,
Aufraeumen; dazu die Bilder aus Motiven in der Kurzform und der Ordner des Auftrags im Renderer. Alle Texte sind
erfunden; geschrieben wird nur in Testordner (``LOCALAPPDATA`` zeigt auf ``tmp_path``)."""
import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

from spaces.marketing.claw import video_bild
from spaces.marketing.workers import video_rendern, werkbank_ablage, werkbank_kurzform
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT
from spaces.marketing.workers.video_stimme import Gesprochen, Satz
from spaces.marketing.workers.video_worte import Wort

AID = "1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f809"
AID8 = "1a2b3c4d"
TAG = 24 * 3600


@pytest.fixture(autouse=True)
def lokal(tmp_path, monkeypatch):
    """Jeder Test schreibt nur unter ``tmp_path/lokal``, nie unter den echten lokalen Datenordner."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal"))
    return tmp_path / "lokal"


# --- Pfade ------------------------------------------------------------------------------------------------------

def test_pfade_unter_dem_lokalen_datenordner(lokal):
    basis = lokal / "VibeMind" / "werkbank"
    assert werkbank_ablage.wurzel() == basis
    assert werkbank_ablage.auftrag_ordner(AID) == basis / AID8 / "auftrag"
    assert werkbank_ablage.ton_ordner(AID, 3) == basis / AID8 / "ton" / "s03"
    assert werkbank_ablage.TON_DATEI == "ton.json"


def test_wurzel_wird_zur_laufzeit_gelesen(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "anders"))
    assert werkbank_ablage.wurzel() == tmp_path / "anders" / "VibeMind" / "werkbank"


def test_gleiche_basis_wie_der_arbeitsordner(lokal):
    from spaces.marketing.workers import werkbank_arbeiter
    assert werkbank_arbeiter.arbeitsordner(AID8, 2).parent == werkbank_ablage.wurzel() / AID8


@pytest.mark.parametrize("aid", ["", "../x", "a/b", "..", "a\\b", "c:x"])
def test_ungueltige_auftragskennung(aid):
    with pytest.raises(ValueError):
        werkbank_ablage.auftrag_ordner(aid)
    with pytest.raises(ValueError):
        werkbank_ablage.ton_ordner(aid, 1)


# --- behaltener Ton ---------------------------------------------------------------------------------------------

def _szene(ordner: Path) -> Gesprochen:
    ordner.mkdir(parents=True, exist_ok=True)
    for name in ("satz-01.wav", "satz-02.wav", "stimme.wav"):
        (ordner / name).write_bytes(b"RIFF-" + name.encode())
    (ordner / "ablauf.json").write_text('{"takt": true}', encoding="utf-8")
    (ordner / "index.html").write_text("<html></html>", encoding="utf-8")     # bleibt liegen, wird nicht gesichert
    saetze = [
        Satz("Der Teig ruht.", 0.25, 1.125, worte=[Wort("Der", 0.25, 0.4), Wort("Teig", 0.4, 0.8),
                                                    Wort("ruht.", 0.8, 1.3)],
             aufnahme="satz-01.wav", schnitt=(0.031, 1.187)),
        Satz("Morgen backt er.", 1.6, 1.0 / 3, worte=[Wort("Morgen", 1.6, 1.9), Wort("backt", 1.9, 2.2),
                                                       Wort("er.", 2.2, 2.5)],
             aufnahme="satz-02.wav", schnitt=(0.0, 0.9)),
    ]
    return Gesprochen(saetze=saetze, engine="chatterbox", rueckfall=False, wav=ordner / "stimme.wav", dauer_s=2.85,
                      takt=True, worte_quelle="erkannt")


def test_ton_sichern_und_laden(tmp_path):
    alt, neu = tmp_path / "alt", tmp_path / "neu"
    gesprochen = _szene(alt)
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    meta = {"sprechtext": "Der Teig ruht. Morgen backt er.", "stimme": "erfunden", "zahl": 2}
    werkbank_ablage.ton_sichern(alt, ziel, gesprochen, meta)
    assert sorted(p.name for p in ziel.iterdir()) == ["ablauf.json", "satz-01.wav", "satz-02.wav", "stimme.wav",
                                                      "ton.json"]
    assert not ziel.with_name(ziel.name + ".teil").exists()
    daten = json.loads((ziel / "ton.json").read_text(encoding="utf-8"))
    assert set(daten) == {"meta", "gesprochen"} and daten["meta"] == meta
    assert daten["gesprochen"]["wav"] == "stimme.wav"                             # nur der Name, nie ein Pfad

    geladen = werkbank_ablage.ton_laden(ziel, neu)
    assert geladen is not None
    m, g = geladen
    assert m == meta
    assert g == Gesprochen(saetze=gesprochen.saetze, engine="chatterbox", rueckfall=False, wav=neu / "stimme.wav",
                           dauer_s=2.85, takt=True, worte_quelle="erkannt")
    assert isinstance(g.wav, Path) and isinstance(g.saetze[0].schnitt, tuple)
    assert isinstance(g.saetze[0].worte[0], Wort)
    for name in ("satz-01.wav", "satz-02.wav", "stimme.wav"):
        assert (neu / name).read_bytes() == (alt / name).read_bytes()
    assert not (neu / "ablauf.json").exists() and (ziel / "ablauf.json").is_file()


def test_ton_ohne_takt_und_ohne_ablauf(tmp_path):
    alt = tmp_path / "alt"
    alt.mkdir()
    (alt / "stimme.wav").write_bytes(b"RIFF-quer")
    g = Gesprochen(saetze=[Satz("Eins.", 0.0, 1.5)], engine="elevenlabs", rueckfall=False, wav=alt / "stimme.wav",
                   dauer_s=1.5)
    ziel = werkbank_ablage.ton_ordner(AID, 2)
    werkbank_ablage.ton_sichern(alt, ziel, g, {})
    assert sorted(p.name for p in ziel.iterdir()) == ["stimme.wav", "ton.json"]
    m, h = werkbank_ablage.ton_laden(ziel, tmp_path / "neu")
    assert m == {} and h == Gesprochen(saetze=[Satz("Eins.", 0.0, 1.5)], engine="elevenlabs", rueckfall=False,
                                       wav=tmp_path / "neu" / "stimme.wav", dauer_s=1.5)


def test_ton_sichern_ersetzt_den_alten_inhalt(tmp_path):
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {"lauf": 1})
    (ziel / "alt.wav").write_bytes(b"RIFF-alt")
    b = tmp_path / "b"
    b.mkdir()
    (b / "stimme.wav").write_bytes(b"RIFF-neu")
    g = Gesprochen(saetze=[Satz("Neu.", 0.0, 1.0)], engine="chatterbox", rueckfall=False, wav=b / "stimme.wav",
                   dauer_s=1.0)
    werkbank_ablage.ton_sichern(b, ziel, g, {"lauf": 2})
    assert sorted(p.name for p in ziel.iterdir()) == ["stimme.wav", "ton.json"]
    assert sorted(p.name for p in ziel.parent.iterdir()) == ["s01"]               # nichts Halbes, nichts Altes
    m, h = werkbank_ablage.ton_laden(ziel, tmp_path / "neu")
    assert m == {"lauf": 2} and (tmp_path / "neu" / "stimme.wav").read_bytes() == b"RIFF-neu"


def test_ton_sichern_ohne_die_wav_der_szene_wirft_und_laesst_nichts_halbes(tmp_path):
    a = tmp_path / "a"
    g = _szene(a)
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    werkbank_ablage.ton_sichern(a, ziel, g, {"lauf": 1})
    (a / "stimme.wav").unlink()
    with pytest.raises(OSError):
        werkbank_ablage.ton_sichern(a, ziel, g, {"lauf": 2})
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "neu")[0] == {"lauf": 1}    # der alte Stand bleibt ganz


def test_ton_laden_ohne_wav_none(tmp_path):
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {})
    (ziel / "stimme.wav").unlink()
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "neu") is None
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {})
    (ziel / "satz-02.wav").unlink()                                               # Aufnahme eines Satzes fehlt
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "neu2") is None


def test_ton_laden_ohne_datei_oder_kaputt_none(tmp_path):
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "neu") is None              # kein Ordner
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {})
    gut = json.loads((ziel / "ton.json").read_text(encoding="utf-8"))
    kaputt = []
    for aendern in (
        lambda d: d.pop("meta"),
        lambda d: d.__setitem__("meta", []),
        lambda d: d["gesprochen"].__setitem__("wav", "../stimme.wav"),
        lambda d: d["gesprochen"].__setitem__("wav", str(tmp_path / "a" / "stimme.wav")),
        lambda d: d["gesprochen"].__setitem__("wav", ".stimme.wav"),
        lambda d: d["gesprochen"].__setitem__("dauer_s", "lang"),
        lambda d: d["gesprochen"].__setitem__("takt", "ja"),
        lambda d: d["gesprochen"]["saetze"][0].__setitem__("worte", [["Der", 0.1]]),
        lambda d: d["gesprochen"]["saetze"][0].__setitem__("schnitt", [1.0]),
        lambda d: d["gesprochen"]["saetze"][1].__setitem__("aufnahme", "../satz-02.wav"),
        lambda d: d["gesprochen"]["saetze"][1].pop("text"),
        lambda d: d["gesprochen"].__setitem__("saetze", {}),
    ):
        d = deepcopy(gut)
        aendern(d)
        kaputt.append(json.dumps(d))
    kaputt += ["{", "[]", "null", ""]
    for i, text in enumerate(kaputt):
        (ziel / "ton.json").write_text(text, encoding="utf-8")
        assert werkbank_ablage.ton_laden(ziel, tmp_path / f"n{i}") is None, text
    (ziel / "ton.json").write_bytes(b"\xff\xfe\x00")                              # kein UTF-8
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "nx") is None
    (ziel / "ton.json").unlink()
    assert werkbank_ablage.ton_laden(ziel, tmp_path / "ny") is None


# --- Aufraeumen -------------------------------------------------------------------------------------------------

def _alt_machen(ordner: Path, zeit: float) -> None:
    for p in [ordner, *ordner.rglob("*")]:
        os.utime(p, (zeit, zeit))


def test_aufraeumen_nur_alt_und_nur_ton_und_auftrag(tmp_path):
    jetzt = 2_000_000_000.0
    basis = werkbank_ablage.wurzel()
    alt_ton = basis / "aaaa1111" / "ton" / "s01"
    alt_auftrag = basis / "aaaa1111" / "auftrag"
    arbeit = basis / "aaaa1111" / "s1"                                            # Arbeitsordner einer Szene
    frisch_ton = basis / "bbbb2222" / "ton" / "s01"
    gemischt = basis / "cccc3333" / "auftrag"                                     # alte Datei und eine frische
    fremd = basis / "dddd4444" / "anderes"
    for o in (alt_ton, alt_auftrag, arbeit, frisch_ton, gemischt, fremd):
        o.mkdir(parents=True)
        (o / "datei.bin").write_bytes(b"x")
    (gemischt / "neu.jpg").write_bytes(b"x")
    for o in (alt_ton.parent, alt_auftrag, arbeit, gemischt, fremd):
        _alt_machen(o, jetzt - 15 * TAG)
    os.utime(gemischt / "neu.jpg", (jetzt - 2 * TAG, jetzt - 2 * TAG))
    _alt_machen(frisch_ton.parent, jetzt - 13 * TAG)
    (basis / "lose.txt").write_text("x", encoding="utf-8")                        # eine Datei direkt unter der Basis

    assert werkbank_ablage.aufraeumen(jetzt) == 2
    assert not alt_ton.parent.exists() and not alt_auftrag.exists()
    assert arbeit.is_dir() and frisch_ton.is_dir() and gemischt.is_dir() and fremd.is_dir()
    assert (basis / "lose.txt").is_file()
    assert werkbank_ablage.aufraeumen(jetzt) == 0
    assert werkbank_ablage.aufraeumen(jetzt, tage=1) == 2                         # mit kuerzerer Frist auch die anderen
    assert not frisch_ton.parent.exists() and not gemischt.exists() and arbeit.is_dir() and fremd.is_dir()


def test_aufraeumen_ohne_basis(tmp_path):
    assert werkbank_ablage.aufraeumen(2_000_000_000.0) == 0


# --- Vermerk der Personen eines Auftrags (Schlusswelle F19) ------------------------------------------------------

KENNUNG_P = "sprecherin"
FASSUNG_P = "d" * 64


def test_person_vermerken_und_lesen(lokal):
    assert werkbank_ablage.personen_vermerkt(AID) is None                           # noch kein Vermerk
    assert werkbank_ablage.person_vermerken(AID, KENNUNG_P, FASSUNG_P) is True
    assert werkbank_ablage.person_vermerken(AID, KENNUNG_P, FASSUNG_P) is True       # doppelt: einmal vermerkt
    assert werkbank_ablage.person_vermerken(AID, "zweite", "e" * 64) is True
    datei = lokal / "VibeMind" / "werkbank" / AID8 / werkbank_ablage.PERSONEN_DATEI
    assert werkbank_ablage.personen_datei(AID) == datei
    assert json.loads(datei.read_text(encoding="utf-8")) == [["sprecherin", FASSUNG_P], ["zweite", "e" * 64]]
    assert werkbank_ablage.personen_vermerkt(AID) == frozenset({(KENNUNG_P, FASSUNG_P), ("zweite", "e" * 64)})
    assert [p.name for p in datei.parent.iterdir()] == [werkbank_ablage.PERSONEN_DATEI]   # kein Rest daneben


@pytest.mark.parametrize("kennung, fassung", [("", FASSUNG_P), ("A b", FASSUNG_P), ("../x", FASSUNG_P),
                                              (KENNUNG_P, "x" * 64), (KENNUNG_P, "d" * 63), (None, FASSUNG_P),
                                              (KENNUNG_P, None)])
def test_person_vermerken_nur_kennung_und_fassung(lokal, kennung, fassung):
    assert werkbank_ablage.person_vermerken(AID, kennung, fassung) is False
    assert not werkbank_ablage.personen_datei(AID).exists()


def test_kein_vermerk_heisst_fehlt(lokal):
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_FEHLT, frozenset())
    werkbank_ablage.personen_datei(AID).parent.mkdir(parents=True)                # Ordner da, Vermerk nicht
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_FEHLT, frozenset())
    datei = werkbank_ablage.personen_datei(AID)
    datei.write_text("[]", encoding="utf-8")
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_DA, frozenset())


@pytest.mark.parametrize("inhalt", [b"", b"kaputt", b"{}", b"[[\"sprecherin\"]]", b"[[\"sprecherin\", 3]]",
                                    b"[[\"Sprecherin x\", \"" + b"d" * 64 + b"\"]]", b"\xff\xfe",
                                    pytest.param(b"[" + b" " * (64 * 1024) + b"]", id="zu_gross")])
def test_kaputter_vermerk_heisst_unlesbar_und_bleibt(lokal, inhalt):
    """Schluss-Fix B2: ein Vermerk, den es gibt, der sich aber nicht lesen laesst, ist nicht "keiner". Er wird auch
    nicht ersetzt: sonst waeren die Personen vergessen, die er nannte."""
    datei = werkbank_ablage.personen_datei(AID)
    datei.parent.mkdir(parents=True)
    datei.write_bytes(inhalt)
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_UNLESBAR, frozenset())
    assert werkbank_ablage.personen_vermerkt(AID) is None
    assert werkbank_ablage.person_vermerken(AID, KENNUNG_P, FASSUNG_P) is False
    assert datei.read_bytes() == inhalt


def test_ordner_an_stelle_des_vermerks_heisst_unlesbar(lokal):
    ordner = werkbank_ablage.personen_datei(AID)
    ordner.mkdir(parents=True)
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_UNLESBAR, frozenset())
    assert werkbank_ablage.person_vermerken(AID, KENNUNG_P, FASSUNG_P) is False
    assert werkbank_ablage.personen_benutzt(AID) is False and ordner.is_dir()


def test_vermerk_hinter_verknuepfung_wird_nie_geschrieben_noch_gelesen(lokal, tmp_path):
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / werkbank_ablage.PERSONEN_DATEI).write_text(json.dumps([[KENNUNG_P, FASSUNG_P]]), encoding="utf-8")
    basis = werkbank_ablage.wurzel()
    basis.mkdir(parents=True)
    try:
        os.symlink(fremd, basis / AID8, target_is_directory=True)
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    assert werkbank_ablage.personen_vermerkt(AID) is None
    assert werkbank_ablage.vermerk_lesen(AID) == (werkbank_ablage.VERMERK_UNLESBAR, frozenset())
    assert werkbank_ablage.person_vermerken(AID, "zweite", "e" * 64) is False
    assert werkbank_ablage.personen_benutzt(AID, 1_000.0) is False
    assert json.loads((fremd / werkbank_ablage.PERSONEN_DATEI).read_text(encoding="utf-8")) == [[KENNUNG_P,
                                                                                                FASSUNG_P]]
    assert os.stat(fremd / werkbank_ablage.PERSONEN_DATEI).st_mtime != 1_000.0


def test_vermerk_ungueltige_kennung_des_auftrags():
    assert werkbank_ablage.personen_vermerkt("../x") is None
    assert werkbank_ablage.vermerk_lesen("../x") == (werkbank_ablage.VERMERK_FEHLT, frozenset())
    assert werkbank_ablage.person_vermerken("../x", KENNUNG_P, FASSUNG_P) is False
    assert werkbank_ablage.personen_benutzt("../x") is False


def test_personen_benutzt_legt_nichts_an_und_setzt_nur_die_zeit(lokal):
    assert werkbank_ablage.personen_benutzt(AID, 1_000.0) is False
    assert not (werkbank_ablage.wurzel() / AID8).exists()
    assert werkbank_ablage.person_vermerken(AID, KENNUNG_P, FASSUNG_P) is True
    datei = werkbank_ablage.personen_datei(AID)
    inhalt = datei.read_bytes()
    assert werkbank_ablage.personen_benutzt(AID, 1_000.0) is True
    assert datei.stat().st_mtime == 1_000.0 and datei.read_bytes() == inhalt
    assert werkbank_ablage.personen_benutzt(AID, float("nan")) is False


def test_aufraeumen_nimmt_den_vermerk_mit_dem_behaltenen_material():
    """Der Vermerk geht im taeglichen Aufraeumen nach derselben Frist wie Ton und Ordner des Auftrags; ein junger
    oder einer in der Zukunft bleibt. Nicht mitgezaehlt (die Zahl nennt Ordner)."""
    jetzt = 2_000_000_000.0
    basis = werkbank_ablage.wurzel()
    alt = "aaaa1111-0000-0000-0000-000000000000"
    jung = "bbbb2222-0000-0000-0000-000000000000"
    zukunft = "cccc3333-0000-0000-0000-000000000000"
    for aid in (alt, jung, zukunft):
        assert werkbank_ablage.person_vermerken(aid, KENNUNG_P, FASSUNG_P) is True
    (basis / "aaaa1111" / "ton" / "s01").mkdir(parents=True)
    (basis / "aaaa1111" / "ton" / "s01" / "ton.json").write_text("{}", encoding="utf-8")
    _alt_machen(basis / "aaaa1111", jetzt - 15 * TAG)
    _alt_machen(basis / "bbbb2222", jetzt - 13 * TAG)
    os.utime(werkbank_ablage.personen_datei(zukunft), (jetzt + TAG, jetzt + TAG))
    assert werkbank_ablage.aufraeumen(jetzt) == 1                                   # nur der Ordner ton
    assert not werkbank_ablage.personen_datei(alt).exists()
    assert werkbank_ablage.personen_vermerkt(jung) is not None
    assert werkbank_ablage.personen_vermerkt(zukunft) is not None


def test_aufraeumen_laesst_vermerk_hinter_verknuepfung(tmp_path):
    jetzt = 2_000_000_000.0
    fremd = tmp_path / "fremd_vermerk"
    fremd.write_text("[]", encoding="utf-8")
    os.utime(fremd, (jetzt - 30 * TAG, jetzt - 30 * TAG))
    ordner = werkbank_ablage.wurzel() / AID8
    ordner.mkdir(parents=True)
    try:
        os.symlink(fremd, ordner / werkbank_ablage.PERSONEN_DATEI)
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    werkbank_ablage.aufraeumen(jetzt)
    assert fremd.is_file() and os.path.lexists(ordner / werkbank_ablage.PERSONEN_DATEI)


def test_ton_benutzt_zaehlt_die_frist_ab_jetzt(tmp_path):
    jetzt = 2_000_000_000.0
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {"lauf": 1})
    inhalt = {p.name: p.read_bytes() for p in ziel.iterdir()}
    _alt_machen(ziel.parent, jetzt - 15 * TAG)                                   # behalten vor 15 Tagen
    assert werkbank_ablage.ton_benutzt(ziel, jetzt - TAG) is True                 # gewartet vor einem Tag
    assert werkbank_ablage.aufraeumen(jetzt) == 0 and ziel.is_dir()
    assert {p.name: p.read_bytes() for p in ziel.iterdir()} == inhalt            # nur die Zeit, nie der Inhalt
    assert werkbank_ablage.aufraeumen(jetzt + 14 * TAG) == 1                      # 15 Tage nach dem Warten


def test_ton_benutzt_ohne_zeit_nimmt_die_uhr(tmp_path):
    import time
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    werkbank_ablage.ton_sichern(tmp_path / "a", ziel, _szene(tmp_path / "a"), {})
    _alt_machen(ziel.parent, time.time() - 15 * TAG)
    assert werkbank_ablage.ton_benutzt(ziel) is True
    assert werkbank_ablage.aufraeumen(time.time() + TAG) == 0


def test_ton_benutzt_legt_nichts_an(tmp_path, lokal):
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    assert werkbank_ablage.ton_benutzt(ziel, 1.0) is False                        # kein Ordner
    assert not lokal.exists()
    ziel.mkdir(parents=True)
    (ziel / "stimme.wav").write_bytes(b"RIFF")
    assert werkbank_ablage.ton_benutzt(ziel, 1.0) is False                        # ohne ton.json kein behaltener Ton
    assert sorted(p.name for p in ziel.iterdir()) == ["stimme.wav"]
    (ziel / "ton.json").mkdir()
    assert werkbank_ablage.ton_benutzt(ziel, 1.0) is False                        # keine Datei
    assert werkbank_ablage.ton_benutzt(None, 1.0) is False                        # wirft nie
    (ziel / "ton.json").rmdir()
    (ziel / "ton.json").write_text("{}", encoding="utf-8")
    assert werkbank_ablage.ton_benutzt(ziel, "spaet") is False                    # keine Zeit: nichts geaendert


def test_auftrag_benutzt_zaehlt_die_frist_ab_jetzt():
    jetzt = 2_000_000_000.0
    ordner = werkbank_ablage.auftrag_ordner(AID)
    ordner.mkdir(parents=True)
    for name in ("m01-0-1-1.jpg", "m02-1-1-1.jpg"):
        (ordner / name).write_bytes(b"jpg-" + name.encode())
    inhalt = {p.name: p.read_bytes() for p in ordner.iterdir()}
    _alt_machen(ordner, jetzt - 15 * TAG)
    assert werkbank_ablage.auftrag_benutzt(AID, jetzt - TAG) is True
    assert werkbank_ablage.aufraeumen(jetzt) == 0 and ordner.is_dir()
    assert {p.name: p.read_bytes() for p in ordner.iterdir()} == inhalt
    assert werkbank_ablage.aufraeumen(jetzt + 14 * TAG) == 1


def test_auftrag_benutzt_leerer_ordner_zaehlt_den_ordner():
    jetzt = 2_000_000_000.0
    ordner = werkbank_ablage.auftrag_ordner(AID)
    ordner.mkdir(parents=True)
    _alt_machen(ordner, jetzt - 15 * TAG)
    assert werkbank_ablage.auftrag_benutzt(AID, jetzt - TAG) is True
    assert werkbank_ablage.aufraeumen(jetzt) == 0 and list(ordner.iterdir()) == []


def test_auftrag_benutzt_legt_nichts_an_und_wirft_nie(tmp_path, lokal):
    assert werkbank_ablage.auftrag_benutzt(AID, 1.0) is False                    # kein Ordner
    assert not lokal.exists()
    assert werkbank_ablage.auftrag_benutzt("../x", 1.0) is False                 # ungueltige Kennung
    assert werkbank_ablage.auftrag_benutzt(None, 1.0) is False
    ordner = werkbank_ablage.auftrag_ordner(AID)
    ordner.mkdir(parents=True)
    assert werkbank_ablage.auftrag_benutzt(AID, "spaet") is False
    assert list(ordner.iterdir()) == []


def test_auftrag_benutzt_folgt_keiner_verknuepfung(tmp_path):
    aussen = tmp_path / "aussen"
    aussen.mkdir()
    (aussen / "m01-0-1-1.jpg").write_bytes(b"x")
    os.utime(aussen / "m01-0-1-1.jpg", (1000.0, 1000.0))
    os.utime(aussen, (1000.0, 1000.0))
    ordner = werkbank_ablage.auftrag_ordner(AID)
    ordner.parent.mkdir(parents=True)
    try:
        import _winapi
        _winapi.CreateJunction(str(aussen), str(ordner))
    except (ImportError, AttributeError, OSError):
        try:
            os.symlink(aussen, ordner, target_is_directory=True)
        except OSError:
            pytest.skip("weder Junction noch Symlink moeglich")
    try:
        assert werkbank_ablage.auftrag_benutzt(AID, 2_000_000_000.0) is False
        assert (aussen / "m01-0-1-1.jpg").stat().st_mtime == 1000.0
    finally:
        os.rmdir(ordner)


def test_ton_benutzt_folgt_keiner_verknuepfung(tmp_path):
    aussen = tmp_path / "aussen"
    werkbank_ablage.ton_sichern(tmp_path / "a", aussen, _szene(tmp_path / "a"), {})
    os.utime(aussen / "ton.json", (1000.0, 1000.0))
    ziel = werkbank_ablage.ton_ordner(AID, 1)
    ziel.parent.mkdir(parents=True)
    try:
        import _winapi
        _winapi.CreateJunction(str(aussen), str(ziel))
    except (ImportError, AttributeError, OSError):
        try:
            os.symlink(aussen, ziel, target_is_directory=True)
        except OSError:
            pytest.skip("weder Junction noch Symlink moeglich")
    try:
        assert werkbank_ablage.ton_benutzt(ziel, 2_000_000_000.0) is False
        assert (aussen / "ton.json").stat().st_mtime == 1000.0
    finally:
        os.rmdir(ziel)


# --- Bilder aus Motiven -----------------------------------------------------------------------------------------

def test_motiv_datei_hoechste_fassung(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    o = werkbank_ablage.auftrag_ordner(AID); o.mkdir(parents=True)
    for f in (1, 3, 2): (o / f"m02-1-f{f}.jpg").write_bytes(b"x")
    assert werkbank_kurzform.motiv_datei(AID, 2, 1) == "auftrag/m02-1-f3.jpg"
    assert werkbank_kurzform.motiv_datei(AID, 2, 0) is None


def test_motiv_datei_zaehlt_die_fassung_als_zahl_und_nur_passende_namen(lokal):
    o = werkbank_ablage.auftrag_ordner(AID)
    o.mkdir(parents=True)
    for name in ("m02-1-f9.jpg", "m02-1-f10.jpg", "m02-1-f11.png", "m02-1-fx.jpg", "m12-1-f99.jpg", "m02-11-f50.jpg",
                 "xm02-1-f60.jpg", "m02-1-f70.jpg.teil"):
        (o / name).write_bytes(b"x")
    (o / "m02-1-f80.jpg").mkdir()                                                 # ein Ordner ist kein Bild
    assert werkbank_kurzform.motiv_datei(AID, 2, 1) == "auftrag/m02-1-f10.jpg"
    assert werkbank_kurzform.motiv_name(2, 1, 10) == "m02-1-f10.jpg"
    assert werkbank_kurzform.motiv_name(12, 0, 1) == "m12-0-f1.jpg"


def test_motiv_datei_ohne_ordner_oder_mit_ungueltiger_kennung(lokal):
    assert werkbank_kurzform.motiv_datei(AID, 1, 0) is None
    assert werkbank_kurzform.motiv_datei("../x", 1, 0) is None


def test_motive_aus_reihenfolge_und_hoechstens_20():
    k = deepcopy(KONZEPT)
    ab = k["abschnitte"]
    ab[0].pop("datei"); ab[0]["motiv"] = "Ein Teig ruht in einer Schuessel."
    ab[2]["weitere"][1].pop("datei"); ab[2]["weitere"][1]["motiv"] = "Drei Zutaten auf einem Brett."
    ab[3] = {**ab[3], "bild": "clip", "motiv": "Ein flacher Teig auf dem Blech.", "bewegung": "Teig sinkt ein"}
    ab[3].pop("datei")
    vorher = deepcopy(k)
    assert werkbank_kurzform.motive_aus(k) == [
        {"abschnitt": 1, "bild": 0, "motiv": "Ein Teig ruht in einer Schuessel."},
        {"abschnitt": 3, "bild": 2, "motiv": "Drei Zutaten auf einem Brett."},
        {"abschnitt": 4, "bild": 0, "motiv": "Ein flacher Teig auf dem Blech."},
    ]
    assert k == vorher                                                            # die Eingabe bleibt unveraendert
    viele = {"abschnitte": [{"sagt": "Eins.", "bild": "bild", "motiv": f"Motiv {i}.",
                             "weitere": [{"bild": "bild", "motiv": f"Motiv {i} weiter."}]} for i in range(1, 13)]}
    aus = werkbank_kurzform.motive_aus(viele)
    assert len(aus) == 20
    assert aus[:3] == [{"abschnitt": 1, "bild": 0, "motiv": "Motiv 1."},
                       {"abschnitt": 1, "bild": 1, "motiv": "Motiv 1 weiter."},
                       {"abschnitt": 2, "bild": 0, "motiv": "Motiv 2."}]
    assert aus[-1] == {"abschnitt": 10, "bild": 1, "motiv": "Motiv 10 weiter."}
    assert werkbank_kurzform.motive_aus(KONZEPT) == []


def test_motive_aus_und_bauen_zaehlen_dieselben_bilder(monkeypatch):
    """Ein Bild mit ``motiv`` und ``datei: None`` oder ``""`` nennt ``motive_aus`` genau dann, wenn ``bauen`` es aus
    dem Motiv baut (``motiv_datei`` fragt); ein Clip ohne ``bewegung`` ist nie ein Motiv."""
    k = deepcopy(KONZEPT)
    ab = k["abschnitte"]
    ab[0]["datei"] = None; ab[0]["motiv"] = "Ein Teig ruht in einer Schuessel."
    ab[1]["weitere"][0]["datei"] = ""; ab[1]["weitere"][0]["motiv"] = "Ein luftiges Brot."
    ab[2]["weitere"][1].pop("datei"); ab[2]["weitere"][1]["motiv"] = "Drei Zutaten auf einem Brett."
    ab[3] = {**ab[3], "bild": "clip", "motiv": "Ein flacher Teig.", "bewegung": "Teig sinkt ein"}
    ab[5] = {**ab[5], "bild": "clip", "datei": "probe/k.mp4", "motiv": "Kein Motiv, eigener Clip."}
    gefragt = []
    monkeypatch.setattr(werkbank_kurzform, "motiv_datei", lambda a, n, b: gefragt.append((n, b)) or None)
    werkbank_kurzform.bauen("aid", k)
    assert [(m["abschnitt"], m["bild"]) for m in werkbank_kurzform.motive_aus(k)] == gefragt == [
        (1, 0), (2, 1), (3, 2), (4, 0)]


# --- Renderer -----------------------------------------------------------------------------------------------------

def test_rendern_reicht_den_ordner_weiter(tmp_path, monkeypatch):
    from spaces.marketing.claw.tests.slide_hilfen import S
    from spaces.marketing.scripts.slide_muster import stille_sprache
    bild_datei = tmp_path / "bild.jpg"
    bild_datei.write_bytes(b"\xff\xd8motiv")
    aufrufe = []

    def finden(datei, erlaubt=None, auftrag_ordner=None):
        aufrufe.append((datei, erlaubt, auftrag_ordner))
        return bild_datei

    monkeypatch.setattr(video_bild, "finden", finden)
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    sprache = stille_sprache(tmp_path / "sprache", (1.0, 1.0))
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": sprache.dauer_s})
    szene = {"bild": {"schritte": [S("titel", 0), S("bildszene", 1, datei="auftrag/m01-0-f1.jpg")]}}
    auftrag = tmp_path / "auftrag"
    video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o1", tmp_path / "z1.mp4", auftrag_ordner=auftrag)
    video_rendern.szene_rendern(szene, sprache, {}, tmp_path / "o2", tmp_path / "z2.mp4")
    assert aufrufe == [("auftrag/m01-0-f1.jpg", None, auftrag), ("auftrag/m01-0-f1.jpg", None, None)]
    assert (tmp_path / "o1" / "bild2.jpg").read_bytes() == b"\xff\xd8motiv"
