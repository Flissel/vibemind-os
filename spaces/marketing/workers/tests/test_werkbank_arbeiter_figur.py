"""Werkbank-Arbeiter (Plan 2026-12-24, Aufgabe 9): Figur der Marke aus dem Setup, Warten auf eine Person, Lippen-Clips
beim Rendern, Hinweise, Aufraeumen der Personen und der Lippen-Clips. Wie test_werkbank_arbeiter: Fake-API, Sprechen und
Rendern sind Attrappen; kein Lauf der Lippen-Laufzeit, kein Netz."""
import logging
import os
import time
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.workers import video_rendern, video_zusammen, werkbank_ablage
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, AID_B, BILD, SATZ, F,  # noqa: F401
                                                                    FakeApi, Fragen, sprechen_fake, werk, wirft, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import KurzApi
from spaces.marketing.workers.tests.test_werkbank_arbeiter_motive import (ALLE_ERLEDIGT, REEL_MOTIVE,  # noqa: F401
                                                                          BildNeuApi, bild_neu, ohne_schlaf, reel_szene)
from spaces.marketing.workers.werkbank_arbeiter import (PERSONEN_ABSTAND_S, PERSONEN_FEHLER_ABSTAND_S,
                                                        SATZ_LIPPEN_AUSGEFALLEN, SATZ_LIPPEN_GEKAPPT,
                                                        SATZ_LIPPEN_WARTET, SATZ_PERSON_NICHT_BEREIT,
                                                        SATZ_SETUP_NICHT_LESBAR, ein_durchlauf)

KENNUNG = "figur_probe_x1"                    # nie in einer Logzeile
NAME = "Figurname Probe"                      # nie in einer Logzeile
FASSUNG = "c" * 64
TAG = f"{date.today():%Y_%m_%d}"
ERKLAER = {"thema": "Thema", "beschreibung": "Text", "stil": "erklaer"}
REEL_KURZ = {"thema": "Sauerteig", "kurzvideo": KONZEPT}
SETUP_PERSON = {"figur": {"kennung": KENNUNG, "name": NAME, "schild": "KI-generiert", "fassung": FASSUNG,
                          "quelle": "ablage", "art": "person", "ausschnitt": "mitte"}, "figuren_gesperrt": []}
SETUP_ABLAGE = {"figur": {"kennung": "eule", "name": "Eule", "schild": "Maskottchen", "fassung": "b" * 64,
                          "quelle": "ablage", "art": "mundbilder"}, "figuren_gesperrt": []}


def person_felder(ablage: Path) -> dict:
    """Wie lippen.figur_felder fuer eine bereite Person."""
    return {"figur": KENNUNG, "figur_name": NAME, "schild": "KI-generiert", "figur_art": "person",
            "figur_ablage": str(ablage), "figur_fassung": FASSUNG,
            "figur_bereit": str(ablage / KENNUNG / FASSUNG / "bereit.mp4"), "kennzeichen": "KI-generiert"}


class Felder:
    """Attrappe fuer lippen.figur_felder: merkt die Werte jedes Aufrufs; eine Ausnahme als Antwort wird geworfen."""

    def __init__(self, antwort):
        self.antwort, self.werte = antwort, []

    def __call__(self, w, holen_bild, holen_clip):
        self.werte.append(w)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return dict(self.antwort)


class Render:
    """Attrappe fuer szene_rendern: merkt jeden Aufruf mit allen Schluesselwoertern. `lippen_rufe` ruft das uebergebene
    lippen(wav, ab_s, dauer_s) wie der Renderer; `dateien` legt es in den Ordner der Szene; `fehler` wird danach
    geworfen."""

    def __init__(self, lippen_rufe=(), dateien=(), fehler=None):
        self.lippen_rufe, self.dateien, self.fehler = list(lippen_rufe), list(dateien), fehler
        self.aufrufe, self.antworten = [], []

    def __call__(self, szene, gesprochen, marke, ordner, ziel, *rest, **kw):
        self.aufrufe.append(SimpleNamespace(szene=szene, kw=kw, rest=rest, ordner=Path(ordner)))
        for ab_s, dauer_s in self.lippen_rufe:
            self.antworten.append(kw["lippen"](gesprochen.wav, ab_s, dauer_s))
        for name in self.dateien:
            (Path(ordner) / name).write_bytes(b"lippen")
        if self.fehler is not None:
            raise self.fehler
        Path(ziel).write_bytes(b"mp4")
        return 12.04


class SzenenApi(FakeApi):
    """Wie der Server: eine gemeldete Szene steht danach auf clip und wird nicht mehr vergeben."""

    clip_fehler = None

    def szene_clip(self, sid, variante, datei, dauer_s, stimme, engine):
        ergebnis = super().szene_clip(sid, variante, datei, dauer_s, stimme, engine)
        if self.clip_fehler is not None:
            raise self.clip_fehler
        self.nehmen.clear()
        for w in self.werke:
            for s in w["szenen"]:
                if s["id"] == sid:
                    s["stand"] = "clip"
        return ergebnis


def _api(setup="fehlt", eingabe=ERKLAER, **kw):
    """Ein Werk mit einer Szene, die arbeit() in text_ok zeigt und szene_nehmen in wird_erzeugt vergibt."""
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, **kw)
    w = werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok", eingabe=dict(eingabe))
    if setup != "fehlt":
        w["setup"] = setup
    return SzenenApi([w], nehmen={AID_A: z})


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    # die Spiegel des Renderers: conftest.py lenkt wa.SPIEGEL_WURZEL in einen Testordner
    for name in ("WERKBANK_ERKLAER", "WERKBANK_FIGUR", "WERKBANK_ERKLAER_MARKEN", "WERKBANK_LIPPEN_URL",
                 "WERKBANK_LIPPEN_MAX_S", "WERKBANK_STIMME_NUR_LOKAL", "WERKBANK_STIMME"):
        monkeypatch.delenv(name, raising=False)


def _hinweise(api):
    return [(h["key"], h["satz"]) for h in api.rufe("hinweis")]


def _ohne_lippen_clips(ordner: Path) -> bool:
    return not list(Path(ordner).glob("lippen-*.mp4"))


# --- Figur aus dem Setup ------------------------------------------------------------------------------------------

def test_ohne_setup_wie_heute(F):
    api, felder, render = _api(), Felder({}), Render()
    assert ein_durchlauf(api, figur_felder=felder, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert felder.werte == []
    aufruf = render.aufrufe[0]
    assert aufruf.szene["erklaer"] == {"firma": "VibeMind", "titel": "Thema", "stufe": "Einstieg", "stufe_nr": None,
                                       "stufen": 0, "figur": "tux", "figur_name": "Tux", "figur_gross": True}
    assert aufruf.kw == {} and aufruf.rest == ()


def test_figur_aus_dem_setup(F, tmp_path):
    felder = Felder({"figur": "eule", "figur_name": "Eule", "schild": "Maskottchen", "figur_art": "mundbilder",
                     "figur_ablage": str(tmp_path / "ablage"), "figur_fassung": "b" * 64})
    api, render = _api(SETUP_ABLAGE), Render()
    assert ein_durchlauf(api, figur_felder=felder, personen=lambda: None, **{**F, "rendern": render}) == "clip"
    assert [w.figur for w in felder.werte] == ["eule"] and felder.werte[0].figur_quelle == "ablage"
    erklaer = render.aufrufe[0].szene["erklaer"]
    assert (erklaer["figur"], erklaer["figur_name"], erklaer["schild"]) == ("eule", "Eule", "Maskottchen")
    assert erklaer["figur_ablage"] == str(tmp_path / "ablage") and erklaer["figur_fassung"] == "b" * 64
    assert "kennzeichen" not in erklaer and "lippen" not in render.aufrufe[0].kw


def test_ohne_figur_im_setup(F):
    api, render = _api({"ohne_figur": True, "figuren_gesperrt": []}), Render()
    assert ein_durchlauf(api, personen=lambda: None, **{**F, "rendern": render}) == "clip"   # echte figur_felder
    erklaer = render.aufrufe[0].szene["erklaer"]
    assert erklaer["figur"] is None and not wa.video_slides.figur_von(erklaer)
    assert render.aufrufe[0].kw == {} and api.rufe("szene_clip")


def test_figur_einmal_je_werk_und_durchlauf(F):
    z = [zeile(n, format="hoch") for n in (1, 2)]
    api = FakeApi([werk(stand="text_ok", szenen=z, eingabe=dict(ERKLAER), setup=SETUP_ABLAGE)])
    felder = Felder({"figur": "eule", "figur_name": "Eule", "schild": "", "figur_art": "mundbilder"})
    ein_durchlauf(api, fragen=Fragen(), figur_felder=felder, personen=lambda: None, **F)
    assert len(felder.werte) == 1                    # zwei Szenen in der Pruefung, eine Feststellung
    ein_durchlauf(api, fragen=Fragen(), figur_felder=felder, personen=lambda: None, **F)
    assert len(felder.werte) == 2                    # der naechste Durchlauf stellt sie neu fest


def test_setup_nicht_lesbar_bleibt(F):
    api, felder = _api({"nicht_lesbar": True}), Felder(person_felder(Path("x")))
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, **F) == "wartet"
    assert felder.werte == [] and not sprechen_fake.gerufen
    assert _hinweise(api) == [(f"setup_nicht_lesbar_{TAG}", SATZ_SETUP_NICHT_LESBAR)]


# --- Person: warten vor dem Sprechen ------------------------------------------------------------------------------

def test_person_wartet_ohne_laufzeit(F, tmp_path):
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path))
    bereit = []

    def lippen_bereit():
        bereit.append(1)
        return False
    kw = dict(figur_felder=felder, lippen_bereit=lippen_bereit, personen=lambda: None, **F)
    assert ein_durchlauf(api, **kw) == "wartet"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert _hinweise(api) == [(f"lippen_wartet_{TAG}", SATZ_LIPPEN_WARTET)]
    assert len(bereit) == 1                           # einmal je Durchlauf gefragt
    assert ein_durchlauf(api, **kw) == "wartet"       # derselbe Tag: kein zweiter Hinweis
    assert len(api.rufe("hinweis")) == 1 and not sprechen_fake.gerufen


def test_person_wartet_nach_dem_nehmen(F, tmp_path):
    """Ohne Kandidat vor dem Nehmen (die Szene steht im Werk noch nicht offen): auch nach dem Nehmen nie gesprochen."""
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path))
    api.werke[0]["szenen"][0]["stand"] = "wird_erzeugt"
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: False, personen=lambda: None, **F) == "wartet"
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_clip")
    assert _hinweise(api) == [(f"lippen_wartet_{TAG}", SATZ_LIPPEN_WARTET)]


def test_person_wartet_ohne_clip(F):
    api, felder = _api(SETUP_PERSON), Felder({"grund": "person_nicht_bereit"})
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, **F) == "wartet"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen")
    assert _hinweise(api) == [(f"person_nicht_bereit_{TAG}", SATZ_PERSON_NICHT_BEREIT)]


def test_bildfigur_nicht_bereit_baut_ohne_figur(F):
    api, felder, render = _api(SETUP_ABLAGE), Felder({"grund": "figur_nicht_bereit"}), Render()
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: False, personen=lambda: None,
                         **{**F, "rendern": render}) == "clip"
    erklaer = render.aufrufe[0].szene["erklaer"]
    assert erklaer["figur"] is None and not wa.video_slides.figur_von(erklaer)
    assert render.aufrufe[0].kw == {} and len(sprechen_fake.gerufen) == 1
    # Schluss-Fix F5: das Werk bekommt einen Hinweis, dass dieses Video ohne die Figur entsteht
    assert _hinweise(api) == [(f"figur_nicht_bereit_{TAG}", wa.SATZ_FIGUR_NICHT_BEREIT)]


# --- Person: bauen mit Lippen ---------------------------------------------------------------------------------------

def test_person_baut_mit_lippen(F, tmp_path):
    api, felder, render = _api(SETUP_PERSON), Felder(person_felder(tmp_path)), Render()
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "clip"
    aufruf = render.aufrufe[0]
    assert callable(aufruf.kw["lippen"]) and set(aufruf.kw) == {"lippen"}
    erklaer = aufruf.szene["erklaer"]
    assert erklaer["kennzeichen"] == "KI-generiert" and erklaer["figur_art"] == "person"
    assert erklaer["figur"] == KENNUNG and erklaer["figur_fassung"] == FASSUNG
    assert erklaer["figur_ablage"] == str(tmp_path) and not api.rufe("hinweis")


def test_ausfall_nach_dem_sprechen(F, tmp_path):
    """Review Focus 1: der Ton ist gesprochen, der Lippen-Lauf scheitert. Die Szene entsteht mit dem Standbild, das
    Werk bekommt einen Hinweis, und es wird nie ein zweites Mal gesprochen."""
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path))
    render = Render(lippen_rufe=[(0.0, 2.0)])          # ohne erlaubte Adresse: None und ein Ausfall
    kw = dict(figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, **{**F, "rendern": render})
    assert ein_durchlauf(api, **kw) == "clip"
    assert render.antworten == [None] and len(sprechen_fake.gerufen) == 1
    assert len(api.rufe("szene_clip")) == 1 and not api.rufe("szene_fehler")
    assert _hinweise(api) == [(f"lippen_ausgefallen_{TAG}", SATZ_LIPPEN_AUSGEFALLEN)]
    ein_durchlauf(api, **kw)
    assert len(sprechen_fake.gerufen) == 1 and len(api.rufe("szene_clip")) == 1 and len(render.aufrufe) == 1


def test_gekappt_meldet_hinweis(F, tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_LIPPEN_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("WERKBANK_LIPPEN_MAX_S", "1")
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path))
    render = Render(lippen_rufe=[(0.0, 5.0)])          # ueber der Obergrenze: gekappt, ohne Lauf
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "clip"
    assert render.antworten == [None] and api.rufe("szene_clip")
    assert _hinweise(api) == [(f"lippen_gekappt_{TAG}", SATZ_LIPPEN_GEKAPPT)]


def test_behaltener_ton_ohne_laufzeit(bild_neu, tmp_path, monkeypatch):
    """Ein Reel mit Person nach "Bild neu": die Szene kommt aus dem behaltenen Ton. Die Laufzeit ist nicht bereit, aber
    es wird weder gewartet noch gesprochen; der Renderer bekommt lippen=. Kein Lippen-Clip landet im behaltenen Ton."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render(dateien=["lippen-0.mp4"])
    F["rendern"] = render
    felder = Felder(person_felder(tmp_path / "ablage"))
    api = BildNeuApi(motive=ALLE_ERLEDIGT)

    def erzeugt(z, bereit):
        api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=[{**z, "stand": "text_ok"}],
                          setup=SETUP_PERSON)]
        api.nehmen[AID_A] = z
        return ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder,
                             lippen_bereit=lambda: bereit, personen=lambda: None, **F)

    assert erzeugt(reel_szene(), True) == "clip" and len(F["sprechen"].gerufen) == 1
    ton = werkbank_ablage.ton_ordner(AID_A, 1)
    assert ton.is_dir() and _ohne_lippen_clips(ton)
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(z2, False) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and len(render.aufrufe) == 2
    zweiter = render.aufrufe[1]
    assert callable(zweiter.kw["lippen"]) and zweiter.rest == (werkbank_ablage.auftrag_ordner(AID_A),)
    assert not [k for k, _ in _hinweise(api) if k.startswith(("lippen_wartet", "person_nicht_bereit"))]
    assert _ohne_lippen_clips(ton)


# --- Lippen-Clips sind Daten einer Person: sie gehen auf jedem Weg aus dem Ordner der Szene -------------------------

def test_lippen_clips_weg_nach_renderfehler(F, tmp_path):
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path / "ablage"))
    render = Render(dateien=["lippen-0.mp4", "lippen-2.mp4", "index.html"], fehler=RuntimeError("kaputt"))
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "fehler"
    ordner = tmp_path / "0123abcd" / "s3"
    assert not (ordner / "index.html").exists() and (ordner / "stimme.wav").is_file()   # der Ton bleibt
    assert _ohne_lippen_clips(ordner) and api.rufe("szene_fehler")


def test_lippen_clips_weg_wenn_melden_scheitert(F, tmp_path):
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path / "ablage"))
    api.clip_fehler = ApiFehler(503, "nicht erreichbar")
    render = Render(dateien=["lippen-0.mp4"])
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "fehler"
    ordner = tmp_path / "0123abcd" / "s3"
    assert ordner.is_dir() and _ohne_lippen_clips(ordner) and (ordner / "stimme.wav").is_file()


def test_lippen_clips_weg_nach_einer_ausnahme_beim_melden(F, tmp_path):
    api, felder = _api(SETUP_PERSON), Felder(person_felder(tmp_path / "ablage"))
    api.clip_fehler = KeyError("x")
    render = Render(dateien=["lippen-1.mp4"])
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "fehler"
    assert _ohne_lippen_clips(tmp_path / "0123abcd" / "s3")


# --- Fix-Runde 1, Punkt 1: nichts, was die Person zeigt, bleibt im Ordner einer gescheiterten Szene ----------------

RENDER_DATEIEN = ["figur_zu.png", "figur_halb.png", "figur_offen.png", "index.html", "roh.mp4", "lippen-0.mp4"]


class HochladenApi(SzenenApi):
    hochladen_fehler = None

    def hochladen(self, aid, name, pfad):
        super().hochladen(aid, name, pfad)
        if self.hochladen_fehler is not None:
            raise self.hochladen_fehler


def _scheitern(fall: str, setup: dict, felder: Felder, F) -> tuple[HochladenApi, Path]:
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    w = werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok", eingabe=dict(ERKLAER), setup=setup)
    api = HochladenApi([w], nehmen={AID_A: z})
    render = Render(dateien=RENDER_DATEIEN, fehler=RuntimeError("kaputt") if fall == "rendern" else None)
    if fall == "hochladen":
        api.hochladen_fehler = ApiFehler(503, "nicht erreichbar")
    if fall == "melden":
        api.clip_fehler = ApiFehler(503, "nicht erreichbar")
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": render}) == "fehler"
    assert len(render.aufrufe) == 1 and api.rufe("szene_fehler")
    return api, tmp_ordner(F)


def tmp_ordner(F) -> Path:
    return Path(F["ordner"]("0123abcd", 3))


@pytest.mark.parametrize("fall", ["rendern", "hochladen", "melden"])
def test_person_scheitert_ordner_ohne_bilder_und_videos(F, tmp_path, fall):
    _, ordner = _scheitern(fall, SETUP_PERSON, Felder(person_felder(tmp_path / "ablage")), F)
    assert sorted(p.name for p in ordner.iterdir()) == ["stimme.wav"]     # nur der Ton der Szene
    assert not (ordner / wa.PERSON_MARKE).exists()


@pytest.mark.parametrize("fall", ["rendern", "hochladen", "melden"])
def test_bildfigur_scheitert_ordner_wie_bisher(F, tmp_path, fall):
    felder = Felder({"figur": "eule", "figur_name": "Eule", "schild": "Maskottchen", "figur_art": "mundbilder",
                     "figur_ablage": str(tmp_path / "ablage"), "figur_fassung": "b" * 64})
    _, ordner = _scheitern(fall, SETUP_ABLAGE, felder, F)
    namen = sorted(p.name for p in ordner.iterdir())
    erwartet = sorted({*RENDER_DATEIEN, "stimme.wav"} - {"lippen-0.mp4"})     # nur Lippen-Clips gehen (Regel 2)
    videos = [n for n in namen if n.endswith(".mp4") and n not in RENDER_DATEIEN]
    assert [n for n in namen if n not in videos] == erwartet
    assert len(videos) == (0 if fall == "rendern" else 1)                  # das fertige Video der Szene bleibt


def test_person_marke_vor_dem_rendern(F, tmp_path):
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel, *rest, **kw):
        pfad = Path(ordner) / wa.PERSON_MARKE
        gesehen.append((pfad.is_file(), pfad.read_bytes() if pfad.is_file() else None))
        Path(ziel).write_bytes(b"mp4")
        return 12.0
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": rendern}) == "clip"
    assert gesehen == [(True, b"")]                     # fester Name, leer: nichts, was jemanden kennzeichnet
    api2 = _api(SETUP_ABLAGE)
    gesehen.clear()
    ein_durchlauf(api2, figur_felder=Felder({"figur": "eule", "figur_name": "Eule", "figur_art": "mundbilder"}),
                  personen=lambda: None, **{**F, "rendern": rendern})
    assert gesehen == [(False, None)]                   # eine Bildfigur bekommt keine Marke


def _marke(szene: Path, mtime: float) -> None:
    szene.mkdir(parents=True, exist_ok=True)
    (szene / wa.PERSON_MARKE).write_bytes(b"")
    os.utime(szene / wa.PERSON_MARKE, (mtime, mtime))


def _dateien(szene: Path, mtime: float, namen=("figur_zu.png", "index.html", "szene-3-v1.mp4", "stimme.wav",
                                                    "ablauf.json")) -> None:
    szene.mkdir(parents=True, exist_ok=True)
    for name in namen:
        (szene / name).write_bytes(b"x")
        os.utime(szene / name, (mtime, mtime))


def test_aufraeumen_leert_alten_markierten_ordner(tmp_path):
    jetzt = 100000.0
    alt, frisch, ohne = (tmp_path / "0123abcd" / "s1", tmp_path / "0123abcd" / "s2", tmp_path / "0123abcd" / "s3")
    for szene in (alt, frisch, ohne):
        _dateien(szene, jetzt - 7200)
    _marke(alt, jetzt - 3601)
    _marke(frisch, jetzt - 60)
    (alt / "schriften").mkdir()
    assert wa._lippen_reste_aufraeumen(tmp_path, jetzt) == 4             # figur_zu, index, Video, dann die Marke
    assert sorted(p.name for p in alt.iterdir()) == ["ablauf.json", "schriften", "stimme.wav"]
    voll = ["ablauf.json", "figur_zu.png", "index.html", "stimme.wav", "szene-3-v1.mp4"]
    assert sorted(p.name for p in frisch.iterdir()) == sorted([*voll, wa.PERSON_MARKE])
    assert sorted(p.name for p in ohne.iterdir()) == voll                 # ohne Marke: nur die Lippen-Regel


@pytest.mark.parametrize("datei_s", [-60, +600])          # vor einer Minute geschrieben; Zeitstempel in der Zukunft
def test_alte_marke_mit_frischer_datei_bleibt(tmp_path, datei_s):
    """Fix-Runde 3, Punkt 1: alt ist ein markierter Ordner nur, wenn die Marke UND jede Datei darin aelter als eine
    Stunde sind (ein laufender Render schreibt noch). Eine Datei in der Zukunft haelt den Ordner ebenso."""
    jetzt = 100000.0
    szene = tmp_path / "0123abcd" / "s1"
    _dateien(szene, jetzt - 7200)
    _marke(szene, jetzt - 7200)
    (szene / "roh.mp4").write_bytes(b"x")
    os.utime(szene / "roh.mp4", (jetzt + datei_s, jetzt + datei_s))
    vorher = sorted(p.name for p in szene.iterdir())
    assert wa._lippen_reste_aufraeumen(tmp_path, jetzt) == 0
    assert sorted(p.name for p in szene.iterdir()) == vorher
    spaeter = jetzt + max(datei_s, 0) + 3601                              # jetzt ist auch diese Datei alt
    assert wa._lippen_reste_aufraeumen(tmp_path, spaeter) == 5
    assert sorted(p.name for p in szene.iterdir()) == ["ablauf.json", "stimme.wav"]


def test_alter_spiegel_mit_frischer_datei_bleibt():
    alt = _spiegel(7200)
    (alt / "roh.mp4").write_bytes(b"x")                                   # der Render schreibt noch
    assert wa._spiegel_aufraeumen(time.time()) == 0 and (alt / "figur_zu.png").is_file()


def test_aufraeumen_marke_in_der_zukunft_und_als_ordner(tmp_path):
    jetzt = 100000.0
    zukunft, als_ordner = tmp_path / "0123abcd" / "s1", tmp_path / "0123abcd" / "s2"
    for szene in (zukunft, als_ordner):
        _dateien(szene, jetzt - 7200)
    _marke(zukunft, jetzt + 3600)
    (als_ordner / wa.PERSON_MARKE).mkdir()
    assert wa._lippen_reste_aufraeumen(tmp_path, jetzt) == 0
    assert (zukunft / "figur_zu.png").is_file() and (als_ordner / "figur_zu.png").is_file()


def test_aufraeumen_markierter_ordner_hinter_verknuepfung(tmp_path, tmp_path_factory):
    jetzt = time.time()
    aussen = tmp_path_factory.mktemp("aussen_marke")
    _dateien(aussen, jetzt - 7200)
    _marke(aussen, jetzt - 7200)
    (tmp_path / "0123abcd").mkdir()
    link = tmp_path / "0123abcd" / "s5"
    _verbinden(link, aussen)
    try:
        assert wa._lippen_reste_aufraeumen(tmp_path, jetzt) == 0
        assert (aussen / "figur_zu.png").is_file() and (aussen / wa.PERSON_MARKE).is_file()
    finally:
        os.rmdir(link)


def test_aufraeumen_markierter_ordner_im_durchlauf(F, tmp_path, monkeypatch):
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: 0)
    szene = tmp_path / "0123abcd" / "s3"
    _dateien(szene, time.time() - 7200)
    _marke(szene, time.time() - 7200)
    assert ein_durchlauf(FakeApi([]), personen=lambda: None, **F) == "leer"
    assert sorted(p.name for p in szene.iterdir()) == ["ablauf.json", "stimme.wav"]


def test_neuer_versuch_aus_behaltenem_ton_spricht_nicht_noch_einmal(bild_neu, tmp_path, monkeypatch):
    """Nach "Bild neu" scheitert das Rendern aus dem behaltenen Ton; der Ordner der Szene wird geleert. Der naechste
    Versuch liest den Ton aus der Ablage (nicht aus dem Ordner der Szene) und spricht nicht noch einmal."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render(dateien=RENDER_DATEIEN)
    F["rendern"] = render
    felder = Felder(person_felder(tmp_path / "ablage"))
    api = BildNeuApi(motive=ALLE_ERLEDIGT)

    def erzeugt(z):
        api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=[{**z, "stand": "text_ok"}],
                          setup=SETUP_PERSON)]
        api.nehmen[AID_A] = z
        return ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder,
                             lippen_bereit=lambda: True, personen=lambda: None, **F)

    assert erzeugt(reel_szene()) == "clip" and len(F["sprechen"].gerufen) == 1
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    render.fehler = RuntimeError("kaputt")
    assert erzeugt(z2) == "fehler"
    ordner = Path(F["ordner"](AID_A[:8], 1))
    assert not [p.name for p in ordner.iterdir() if p.suffix in (".png", ".mp4", ".html")]
    render.fehler = None
    assert erzeugt(z2) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and len(render.aufrufe) == 3


# --- Fix-Runde 2, Punkt 2: die Marke geht zuletzt, und nur, wenn nichts von der Person blieb -----------------------

def _sperren(monkeypatch, gesperrt: set[str]) -> None:
    """os.remove scheitert fuer die genannten Dateinamen (wie eine gesperrte Datei); sonst wie immer."""
    echt = os.remove

    def remove(pfad, *a, **k):
        if Path(pfad).name in gesperrt:
            raise PermissionError(13, "gesperrt")
        return echt(pfad, *a, **k)
    monkeypatch.setattr(wa.os, "remove", remove)


def test_marke_bleibt_wenn_eine_datei_nicht_weg_geht(tmp_path, monkeypatch):
    ordner = tmp_path / "0123abcd" / "s3"
    _dateien(ordner, time.time() - 7200)
    _marke(ordner, time.time() - 7200)
    gesperrt = {"figur_zu.png"}
    _sperren(monkeypatch, gesperrt)
    wa._szene_leeren(ordner)
    assert sorted(p.name for p in ordner.iterdir()) == ["ablauf.json", "figur_zu.png", wa.PERSON_MARKE, "stimme.wav"]
    gesperrt.clear()                                     # das Hindernis ist weg
    assert wa._szene_leeren(ordner) == 2                 # erst die Datei, dann die Marke
    assert sorted(p.name for p in ordner.iterdir()) == ["ablauf.json", "stimme.wav"]


def test_marke_bleibt_beim_stuendlichen_aufraeumen(tmp_path, monkeypatch):
    jetzt = 100000.0
    ordner = tmp_path / "0123abcd" / "s1"
    _dateien(ordner, jetzt - 7200)
    _marke(ordner, jetzt - 7200)
    gesperrt = {"index.html"}
    _sperren(monkeypatch, gesperrt)
    assert wa._lippen_reste_aufraeumen(tmp_path, jetzt) == 2             # figur_zu, Video; nicht die Marke
    assert (ordner / wa.PERSON_MARKE).is_file() and (ordner / "index.html").is_file()
    gesperrt.clear()
    assert wa._lippen_reste_aufraeumen(tmp_path, jetzt + 3600) == 2      # die naechste Stunde: index, dann Marke
    assert sorted(p.name for p in ordner.iterdir()) == ["ablauf.json", "stimme.wav"]


def test_marke_bleibt_wenn_die_gescheiterte_szene_nicht_leer_wird(F, tmp_path, monkeypatch):
    _sperren(monkeypatch, {"figur_halb.png"})
    _, ordner = _scheitern("rendern", SETUP_PERSON, Felder(person_felder(tmp_path / "ablage")), F)
    assert sorted(p.name for p in ordner.iterdir()) == ["figur_halb.png", wa.PERSON_MARKE, "stimme.wav"]


# --- Fix-Runde 2, Punkt 1: Spiegel des Renderers -------------------------------------------------------------------

def _spiegel(alter_s: float | None, name: str | None = None) -> Path:
    """Ein Spiegel wie video_rendern.szene_rendern ihn anlegt (Kopie des Ordners der Szene), mit Marke des Alters
    `alter_s` (None: ohne Marke)."""
    pfad = wa.SPIEGEL_WURZEL /(name or video_rendern.SPIEGEL_NAME.format(uuid.uuid4().hex))
    _dateien(pfad, time.time() - 7200)
    (pfad / "schriften").mkdir()
    (pfad / "schriften" / "a.woff2").write_bytes(b"x")
    if alter_s is not None:
        _marke(pfad, time.time() - alter_s)
    return pfad


def test_spiegel_name_kommt_aus_dem_renderer():
    name = video_rendern.SPIEGEL_NAME.format(uuid.uuid4().hex)
    pfad = wa.SPIEGEL_WURZEL /name
    ort, muster = wa._spiegel_ort()
    assert pfad.parent == ort and muster.fullmatch(pfad.name)
    assert not muster.fullmatch(pfad.name + "0") and not muster.fullmatch(pfad.name[:-1])


def test_spiegel_wurzel_im_test_umgelenkt_sonst_die_des_renderers(monkeypatch):
    """Fix-Runde 3, Punkt 3: conftest.py lenkt die Wurzel in einen Testordner; ohne Vorgabe gilt die des Renderers."""
    assert wa.SPIEGEL_WURZEL is not None and Path(wa.SPIEGEL_WURZEL) != video_rendern.WERKBANK
    assert Path(wa.SPIEGEL_WURZEL).is_dir()
    monkeypatch.setattr(wa, "SPIEGEL_WURZEL", None)
    ort, _ = wa._spiegel_ort()
    assert ort == video_rendern.WERKBANK / Path(video_rendern.SPIEGEL_NAME.format("")).parent


def test_alter_markierter_spiegel_geht_ganz(tmp_path):
    alt, frisch, ohne = _spiegel(7200), _spiegel(60), _spiegel(None)
    zukunft = _spiegel(-3600)
    assert wa._spiegel_aufraeumen(time.time()) == 1
    assert not alt.exists()
    assert frisch.is_dir() and ohne.is_dir() and zukunft.is_dir()
    assert (frisch / "figur_zu.png").is_file() and (ohne / "figur_zu.png").is_file()


def test_spiegel_nur_mit_passendem_namen(tmp_path):
    echt = video_rendern.SPIEGEL_NAME.format(uuid.uuid4().hex)
    eltern = Path(echt).parent
    fremd = [_spiegel(7200, str(eltern / n)) for n in ("anders-0123abcd", Path(echt).name + "x",
                                                         Path(echt).name.upper())]
    assert wa._spiegel_aufraeumen(time.time()) == 0
    assert all(p.is_dir() and (p / "figur_zu.png").is_file() for p in fremd)


def test_spiegel_verknuepfung_wird_nicht_betreten(tmp_path, tmp_path_factory):
    aussen = tmp_path_factory.mktemp("aussen_spiegel")
    _dateien(aussen, time.time() - 7200)
    _marke(aussen, time.time() - 7200)
    link = wa.SPIEGEL_WURZEL /video_rendern.SPIEGEL_NAME.format(uuid.uuid4().hex)
    link.parent.mkdir(parents=True, exist_ok=True)
    _verbinden(link, aussen)
    try:
        assert wa._spiegel_aufraeumen(time.time()) == 0
        assert (aussen / "figur_zu.png").is_file() and (aussen / wa.PERSON_MARKE).is_file()
    finally:
        os.rmdir(link)


def test_spiegel_entfernen_scheitert_wird_gemeldet(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    alt = _spiegel(7200)
    _sperren(monkeypatch, {"figur_zu.png"})
    assert wa._spiegel_aufraeumen(time.time()) == 0
    assert (alt / "figur_zu.png").is_file() and (alt / wa.PERSON_MARKE).is_file()   # die Marke bleibt fuer spaeter
    assert "PermissionError" in caplog.text and str(alt) not in caplog.text and alt.name not in caplog.text


def test_spiegel_ohne_ordner_wirft_nie():
    assert not (wa.SPIEGEL_WURZEL /video_rendern.SPIEGEL_NAME.format("")).parent.exists()
    assert wa._spiegel_aufraeumen(time.time()) == 0


def test_spiegel_im_stuendlichen_aufraeumen(F, monkeypatch):
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: 0)
    alt, frisch = _spiegel(7200), _spiegel(60)
    assert ein_durchlauf(FakeApi([]), personen=lambda: None, **F) == "leer"
    assert not alt.exists() and frisch.is_dir()


# --- Fix-Runde 1, Punkt 2: behaltener Ton und eine Person, deren Clip nicht bereit ist -----------------------------

def test_behaltener_ton_person_nicht_bereit_wartet(bild_neu, tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render()
    F["rendern"] = render
    uhr = F["jetzt"] = Uhr()             # Schluss-Fix F1: "nicht bereit" gilt PERSON_NICHT_BEREIT_S lang
    felder = Felder(person_felder(tmp_path / "ablage"))
    api = BildNeuApi(motive=ALLE_ERLEDIGT)

    def erzeugt(z):
        api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=[{**z, "stand": "text_ok"}],
                          setup=SETUP_PERSON)]
        api.nehmen[AID_A] = z
        return ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder,
                             lippen_bereit=lambda: True, personen=lambda: None, **F)

    assert erzeugt(reel_szene()) == "clip" and len(F["sprechen"].gerufen) == 1
    ton = werkbank_ablage.ton_ordner(AID_A, 1)
    vorher = sorted(p.name for p in ton.iterdir())
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    felder.antwort = {"grund": "person_nicht_bereit"}
    nehmen_vorher = len(api.rufe("szene_nehmen"))
    assert erzeugt(z2) == "wartet"
    assert len(F["sprechen"].gerufen) == 1 and len(render.aufrufe) == 1
    assert len(api.rufe("szene_nehmen")) == nehmen_vorher                 # keine Leihe
    assert sorted(p.name for p in ton.iterdir()) == vorher                # der behaltene Ton bleibt
    assert [k for k, _ in _hinweise(api) if k.startswith("person_nicht_bereit")] == [f"person_nicht_bereit_{TAG}"]
    assert (f"person_nicht_bereit_{TAG}", SATZ_PERSON_NICHT_BEREIT) in _hinweise(api)
    felder.antwort = person_felder(tmp_path / "ablage")
    uhr.t += wa.PERSON_NICHT_BEREIT_S
    assert erzeugt(z2) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and callable(render.aufrufe[1].kw["lippen"])


# --- Fix-Runde 2, Punkt 3: Warten aus dem behaltenen Ton (Setup nicht lesbar, Person nicht bereit) --------------

TAG_S = 24 * 3600


def _reel_mit_ton(F, tmp_path, setup):
    """Ein Reel mit Person, dessen Szene 1 einmal gesprochen und behalten ist; gibt (api, felder, erzeugt)."""
    felder = Felder(person_felder(tmp_path / "ablage"))
    api = BildNeuApi(motive=ALLE_ERLEDIGT)

    def erzeugt(z, setup_jetzt):
        api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=[{**z, "stand": "text_ok"}],
                          setup=setup_jetzt)]
        api.nehmen[AID_A] = z
        return ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder,
                             lippen_bereit=lambda: True, personen=lambda: None, **F)
    assert erzeugt(reel_szene(), setup) == "clip" and len(F["sprechen"].gerufen) == 1
    return api, felder, erzeugt


def test_behaltener_ton_setup_nicht_lesbar_wartet(bild_neu, tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render()
    F["rendern"] = render
    api, felder, erzeugt = _reel_mit_ton(F, tmp_path, SETUP_PERSON)
    ton = werkbank_ablage.ton_ordner(AID_A, 1)
    vorher = sorted(p.name for p in ton.iterdir())
    nehmen_vorher = len(api.rufe("szene_nehmen"))
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(z2, {"nicht_lesbar": True}) == "wartet"
    assert len(F["sprechen"].gerufen) == 1 and len(render.aufrufe) == 1
    assert len(api.rufe("szene_nehmen")) == nehmen_vorher
    assert sorted(p.name for p in ton.iterdir()) == vorher
    assert _hinweise(api) == [(f"setup_nicht_lesbar_{TAG}", SATZ_SETUP_NICHT_LESBAR)]
    assert erzeugt(z2, SETUP_PERSON) == "clip"                      # wieder lesbar: aus dem behaltenen Ton
    assert len(F["sprechen"].gerufen) == 1 and callable(render.aufrufe[1].kw["lippen"])


@pytest.mark.parametrize("fall", ["setup", "person", "ohne_warten"])
def test_warten_aus_behaltenem_ton_frischt_sein_alter_auf(bild_neu, tmp_path, monkeypatch, fall):
    """Behalten vor 14 Tagen, gewartet jetzt: das taegliche Aufraeumen einen Tag spaeter (15 Tage nach dem Behalten,
    1 Tag nach dem Warten) laesst den Ton liegen. Ohne Warten waere er weg."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    F["rendern"] = Render()
    api, felder, erzeugt = _reel_mit_ton(F, tmp_path, SETUP_PERSON)
    ton = werkbank_ablage.ton_ordner(AID_A, 1)
    vor_14_tagen = time.time() - 14 * TAG_S
    for p in [ton.parent, *ton.parent.rglob("*")]:
        os.utime(p, (vor_14_tagen, vor_14_tagen))
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    if fall == "setup":
        assert erzeugt(z2, {"nicht_lesbar": True}) == "wartet"
    elif fall == "person":
        felder.antwort = {"grund": "person_nicht_bereit"}
        assert erzeugt(z2, SETUP_PERSON) == "wartet"
    geloescht = werkbank_ablage.aufraeumen(time.time() + TAG_S)
    assert (geloescht, ton.is_dir()) == ((1, False) if fall == "ohne_warten" else (0, True))
    assert len(F["sprechen"].gerufen) == 1


def test_auffrischen_wirft_nie_und_legt_nichts_an(bild_neu, tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    F["rendern"] = Render()
    api, felder, erzeugt = _reel_mit_ton(F, tmp_path, SETUP_PERSON)

    def kaputt(*a, **k):
        raise RuntimeError("kaputt")
    monkeypatch.setattr(wa.werkbank_ablage, "ton_benutzt", kaputt)
    felder.antwort = {"grund": "person_nicht_bereit"}
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(z2, SETUP_PERSON) == "wartet" and len(F["sprechen"].gerufen) == 1


# --- Fix-Runde 3, Punkt 1: die Marke bleibt frisch, solange die Szene arbeitet -------------------------------------

def _marke_alt_machen(ordner: Path) -> None:
    t = time.time() - 7200
    os.utime(Path(ordner) / wa.PERSON_MARKE, (t, t))


def _marke_frisch(ordner: Path) -> bool:
    return time.time() - (Path(ordner) / wa.PERSON_MARKE).stat().st_mtime < 60


def test_marke_frisch_vor_dem_rendern_nach_langem_sprechen(F, tmp_path):
    """Das Sprechen dauert (hier: die Marke wird dabei alt gemacht); direkt vor dem Rendern ist sie wieder frisch."""
    gesehen = []

    def sprechen(text, stimme, ordner, **kw):
        ergebnis = sprechen_fake(text, stimme, ordner, **kw)
        _marke_alt_machen(ordner)
        return ergebnis

    def rendern(szene, gesprochen, marke, ordner, ziel, *rest, **kw):
        gesehen.append(_marke_frisch(ordner))
        Path(ziel).write_bytes(b"mp4")
        return 12.0
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "sprechen": sprechen, "rendern": rendern}) == "clip"
    assert gesehen == [True]


def test_marke_frisch_nach_jedem_lippen_lauf(F, tmp_path):
    """Jeder Lippen-Lauf (auch einer, der nichts liefert) frischt die Marke danach auf; die Zaehler erreichen die
    Hinweise wie bisher."""
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel, *rest, **kw):
        for ab_s in (0.0, 2.0):
            _marke_alt_machen(ordner)
            antwort = kw["lippen"](gesprochen.wav, ab_s, 2.0)            # ohne erlaubte Adresse: None, ein Ausfall
            gesehen.append((antwort, _marke_frisch(ordner)))
        Path(ziel).write_bytes(b"mp4")
        return 12.0
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": rendern}) == "clip"
    assert gesehen == [(None, True), (None, True)]
    assert _hinweise(api) == [(f"lippen_ausgefallen_{TAG}", SATZ_LIPPEN_AUSGEFALLEN)]


def test_lippen_huelle_wirft_nie_und_zaehlt(tmp_path):
    ordner = tmp_path / "s1"
    ordner.mkdir()
    (ordner / wa.PERSON_MARKE).write_bytes(b"")
    _marke_alt_machen(ordner)

    class Wirft:
        ausfaelle, gekappt = 0, 0

        def clip(self, wav, ab_s, dauer_s):
            raise RuntimeError("kaputt")
    lp = Wirft()
    huelle = wa._LippenMitMarke(lp, ordner)
    assert huelle(ordner / "a.wav", 0.0, 1.0) is None and _marke_frisch(ordner)
    assert lp.ausfaelle == 1 and (huelle.ausfaelle, huelle.gekappt) == (1, 0)


# --- Fix-Runde 3, Punkt 4: die Marke vor dem Sprechen; laesst sie sich nicht schreiben, wird nicht gesprochen --------

def test_marke_liegt_vor_dem_sprechen(F, tmp_path):
    gesehen = []

    def sprechen(text, stimme, ordner, **kw):
        gesehen.append((Path(ordner) / wa.PERSON_MARKE).is_file())
        return sprechen_fake(text, stimme, ordner, **kw)
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "sprechen": sprechen, "rendern": Render()}) == "clip"
    assert gesehen == [True]


def test_marke_nicht_schreibbar_kein_sprechen(F, tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)

    def kaputt(ordner):
        raise PermissionError(13, "gesperrt")
    monkeypatch.setattr(wa, "_person_marke_setzen", kaputt)
    api, render = _api(SETUP_PERSON), Render()
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": render}) == "fehler"
    assert not sprechen_fake.gerufen and not render.aufrufe and api.rufe("szene_fehler")
    assert "PermissionError" in caplog.text and KENNUNG not in caplog.text


# --- Fix-Runde 3, Punkt 5: bestellte Motive werden weiter verfolgt, waehrend die Person nicht bereit ist ----------

class OffeneMotiveApi(KurzApi):
    """Motive sind schon bestellt (eines offen), die Frist ist um: abschliessen beendet die offenen."""

    def __init__(self, werke, zeilen):
        super().__init__(werke)
        self.motiv_zeilen = [dict(z) for z in zeilen]

    def motive(self, aid):
        self._("motive", aid=aid)
        return {"motive": [dict(z) for z in self.motiv_zeilen], "frist_abgelaufen": True, "vergeben": True}

    def motive_abschliessen(self, aid):
        self._("motive_abschliessen", aid=aid)
        self.motiv_zeilen = [{**z, "stand": "gescheitert"} for z in self.motiv_zeilen]


@pytest.mark.parametrize("bestellt", [True, False])
def test_reel_motive_laufen_weiter_ohne_bereite_person(F, tmp_path, monkeypatch, bestellt):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    zeilen = [{"id": "m1-0", "abschnitt": 1, "bild": 0, "stand": "offen"}] if bestellt else []
    api = OffeneMotiveApi([werk(eingabe=REEL_MOTIVE, setup=SETUP_PERSON)], zeilen)
    ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=Felder(
        {"grund": "person_nicht_bereit"}), lippen_bereit=lambda: True, personen=lambda: None, **F)
    assert api.zaehlt("motive_anlegen") == 0 and api.zaehlt("kurzform") == 0   # nichts Neues bestellt, kein Plan
    assert api.zaehlt("motive_abschliessen") == (1 if bestellt else 0)        # die Frist ist um: beendet
    assert api.zaehlt("motive") == (2 if bestellt else 1)                      # gelesen; nach dem Beenden neu


# --- Fix-Runde 3, Punkt 6: Warten frischt behaltenen Ton UND den Ordner des Auftrags auf --------------------------

@pytest.mark.parametrize("fall", ["wieder_setup", "wieder_person", "vorab_setup", "nach_dem_nehmen_setup",
                                  "ohne_warten"])
def test_warten_frischt_ton_und_auftrag_auf(bild_neu, tmp_path, monkeypatch, fall):
    """Behalten vor 14 Tagen; das taegliche Aufraeumen einen Tag nach dem Warten (eingespritzte Uhr) laesst den Ton
    und den Ordner des Auftrags liegen. Ohne Warten waeren beide weg."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    F["rendern"] = Render()
    api, felder, erzeugt = _reel_mit_ton(F, tmp_path, SETUP_PERSON)
    ton, auftrag = werkbank_ablage.ton_ordner(AID_A, 1), werkbank_ablage.auftrag_ordner(AID_A)
    if not auftrag.is_dir():
        auftrag.mkdir(parents=True)
        (auftrag / "m01-0-1-1.jpg").write_bytes(b"x")
    vor_14_tagen = time.time() - 14 * TAG_S
    for wurzel in (ton.parent, auftrag):
        for p in [wurzel, *wurzel.rglob("*")]:
            os.utime(p, (vor_14_tagen, vor_14_tagen))
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    if fall == "wieder_setup":
        assert erzeugt(z2, {"nicht_lesbar": True}) == "wartet"
    elif fall == "wieder_person":
        felder.antwort = {"grund": "person_nicht_bereit"}
        assert erzeugt(z2, SETUP_PERSON) == "wartet"
    elif fall == "vorab_setup":                     # der Ton passt gerade nicht (z.B. Stimme aus dem Setup)
        monkeypatch.setattr(wa, "_ton_vorab", lambda *a: False)
        assert erzeugt(z2, {"nicht_lesbar": True}) == "wartet"
    elif fall == "nach_dem_nehmen_setup":           # vor dem Nehmen sichtbar war keine Szene
        api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=[{**z2, "stand": "wird_erzeugt"}],
                          setup={"nicht_lesbar": True})]
        api.nehmen[AID_A] = z2
        assert ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder,
                             lippen_bereit=lambda: True, personen=lambda: None, **F) == "wartet"
    geloescht = werkbank_ablage.aufraeumen(time.time() + TAG_S)
    erwartet = (2, False, False) if fall == "ohne_warten" else (0, True, True)
    assert (geloescht, ton.is_dir(), auftrag.is_dir()) == erwartet
    assert len(F["sprechen"].gerufen) == 1


# --- Fix-Runde 1, Punkt 3: Texte und Reel-Plan warten auf die Person ------------------------------------------------

def test_texte_warten_auf_person(F, tmp_path):
    z = [zeile(n, format="hoch") for n in (1, 2)]
    api = FakeApi([werk(stand="text_ok", szenen=z, eingabe=dict(ERKLAER), setup=SETUP_PERSON)])
    felder, fragen, uhr = Felder({"grund": "person_nicht_bereit"}), Fragen(), Uhr()
    kw = dict(fragen=fragen, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, jetzt=uhr, **F)
    ein_durchlauf(api, **kw)
    assert fragen.nachrichten == [] and api.zaehlt("aufruf") == 0
    assert not [k for k, _ in _hinweise(api) if not k.startswith("person_nicht_bereit")]   # kein eigener Hinweis
    felder.antwort = person_felder(tmp_path)
    uhr.t += wa.PERSON_NICHT_BEREIT_S                    # Schluss-Fix F1: so lange gilt "nicht bereit"
    ein_durchlauf(api, **kw)
    assert fragen.nachrichten                            # der naechste Durchlauf prueft gegen die Person


def test_reel_plan_wartet_auf_person(F, tmp_path, monkeypatch):
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL_KURZ, setup=SETUP_PERSON)])
    felder, uhr = Felder({"grund": "person_nicht_bereit"}), Uhr()
    kw = dict(fragen=wirft(AssertionError("Modell beruehrt")), figur_felder=felder, lippen_bereit=lambda: True,
              personen=lambda: None, jetzt=uhr, **F)
    assert ein_durchlauf(api, **kw) != "fehler"
    assert api.zaehlt("kurzform") == 0 and not api.rufe("gliederung_aufgegeben")
    assert not [k for k, _ in _hinweise(api) if not k.startswith("person_nicht_bereit")]
    felder.antwort = person_felder(tmp_path / "ablage")
    uhr.t += wa.PERSON_NICHT_BEREIT_S                    # Schluss-Fix F1: so lange gilt "nicht bereit"
    assert ein_durchlauf(api, **kw) == "gliederung" and api.zaehlt("kurzform") == 1


# --- Aufraeumen -----------------------------------------------------------------------------------------------------

def test_aufraeumen_stuendlich(F, monkeypatch):
    """Review Focus 2: eine gelesene Liste raeumt beim ersten Durchlauf und dann erst nach PERSONEN_ABSTAND_S wieder;
    eine nicht lesbare (None) raeumt nichts, neuer Versuch nach PERSONEN_FEHLER_ABSTAND_S."""
    assert (PERSONEN_ABSTAND_S, PERSONEN_FEHLER_ABSTAND_S) == (3600, 600)
    geraeumt = []
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: geraeumt.append(gueltig))
    gueltig = frozenset({(KENNUNG, FASSUNG)})
    zeit = [0.0]
    api = FakeApi([])
    for t in (0.0, 10.0, 3599.0):
        zeit[0] = t
        ein_durchlauf(api, personen=lambda: gueltig, jetzt=lambda: zeit[0], **F)
    assert geraeumt == [gueltig]
    zeit[0] = 3600.0
    ein_durchlauf(api, personen=lambda: gueltig, jetzt=lambda: zeit[0], **F)
    assert geraeumt == [gueltig, gueltig]


@pytest.mark.parametrize("antwort", [None, RecursionError("tief"), ValueError("kaputt"), {("a", "b")}])
def test_aufraeumen_liste_nicht_lesbar(F, monkeypatch, antwort):
    """Regel 1: None, jede Ausnahme und alles, was keine frozenset ist, heisst nicht lesbar: nichts geloescht."""
    geraeumt, gelesen, zeit = [], [], [0.0]
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: geraeumt.append(gueltig))

    def personen():
        gelesen.append(zeit[0])
        if isinstance(antwort, Exception):
            raise antwort
        return antwort
    api = FakeApi([])
    for t in (0.0, 599.0, 600.0):
        zeit[0] = t
        assert ein_durchlauf(api, personen=personen, jetzt=lambda: zeit[0], **F) == "leer"
    assert geraeumt == [] and gelesen == [0.0, 600.0]


def test_aufraeumen_wirft_nie(F, monkeypatch):
    def wirft_(gueltig, wurzel=None):
        raise OSError("voll")
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", wirft_)
    assert ein_durchlauf(FakeApi([]), personen=lambda: frozenset(), **F) == "leer"


def _alt(pfad: Path, alter_s: float) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(b"x")
    t = time.time() - alter_s
    os.utime(pfad, (t, t))
    return pfad


def _verbinden(link: Path, ziel: Path) -> None:
    """Junction (Windows) oder Symlink; ohne beides wird der Test uebersprungen."""
    try:
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))
    except (ImportError, AttributeError, OSError):
        try:
            os.symlink(ziel, link, target_is_directory=True)
        except OSError:
            pytest.skip("weder Junction noch Symlink moeglich")


def test_alte_lippen_clips_weg_beim_aufraeumen(F, tmp_path, tmp_path_factory, monkeypatch):
    """Regel 3: Reste nach einem Absturz. Nur lippen-*.mp4 aelter als eine Stunde in den Szenen-Ordnern unter der
    Wurzel der Arbeitsordner; eine frische bleibt, eine andere Datei bleibt, nichts hinter einer Verknuepfung."""
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: 0)
    szene = tmp_path / "0123abcd" / "s3"
    alt = _alt(szene / "lippen-0.mp4", 7200)
    frisch = _alt(szene / "lippen-1.mp4", 60)
    andere = _alt(szene / "ton.wav", 7200)
    fremd_ort = _alt(tmp_path / "anderes" / "s1" / "lippen-0.mp4", 7200)       # kein Ordner eines Auftrags
    aussen = tmp_path_factory.mktemp("aussen")
    hinter_link = _alt(aussen / "lippen-0.mp4", 7200)
    hinter_wurzel_link = _alt(aussen / "s1" / "lippen-0.mp4", 7200)
    links = [tmp_path / "0123abcd" / "s4", tmp_path / "feedbeef"]
    _verbinden(links[0], aussen)
    _verbinden(links[1], aussen)
    try:
        assert ein_durchlauf(FakeApi([]), personen=lambda: None, **F) == "leer"
        assert not alt.exists()
        assert frisch.is_file() and andere.is_file() and fremd_ort.is_file()
        assert hinter_link.is_file() and hinter_wurzel_link.is_file()
    finally:
        for link in links:
            os.rmdir(link)                              # entfernt nur die Verknuepfung


def test_lippen_reste_mit_eingespritzter_uhr(tmp_path):
    szene = tmp_path / "0123abcd" / "s1"
    szene.mkdir(parents=True)
    for name in ("lippen-0.mp4", "lippen-5.mp4", "bild1.png"):
        (szene / name).write_bytes(b"x")
    os.utime(szene / "lippen-0.mp4", (1000.0, 1000.0))
    os.utime(szene / "lippen-5.mp4", (4000.0, 4000.0))
    os.utime(szene / "bild1.png", (1000.0, 1000.0))
    assert wa._lippen_reste_aufraeumen(tmp_path, 4601.0) == 1
    assert sorted(p.name for p in szene.iterdir()) == ["bild1.png", "lippen-5.mp4"]
    assert wa._lippen_reste_aufraeumen(tmp_path / "fehlt", 4601.0) == 0                 # wirft nie


# --- Logzeilen ------------------------------------------------------------------------------------------------------

def test_logzeilen_ohne_kennung(F, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    kw = dict(personen=lambda: None, **F)
    ein_durchlauf(_api(SETUP_PERSON), figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: False, **kw)
    ein_durchlauf(_api(SETUP_PERSON), figur_felder=Felder({"grund": "person_nicht_bereit"}),
                  lippen_bereit=lambda: True, **kw)
    ein_durchlauf(_api(SETUP_PERSON), figur_felder=Felder(ValueError(f"{KENNUNG} {NAME}")),
                  lippen_bereit=lambda: True, **kw)
    ein_durchlauf(_api(SETUP_PERSON), figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                  **{**kw, "rendern": Render(lippen_rufe=[(0.0, 2.0)])})
    ein_durchlauf(_api(SETUP_PERSON), figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                  **{**kw, "rendern": Render(fehler=RuntimeError(f"{KENNUNG} {NAME}"))})
    assert caplog.records
    assert KENNUNG not in caplog.text and NAME not in caplog.text and "figurname" not in caplog.text.lower()


# --- Schluss-Fix F1: ein Clip, der sich nicht vorbereiten laesst, wird nicht in jedem Durchlauf neu geholt ----------

class Uhr:
    """Eingespritzte Uhr fuer `jetzt` (wie time.monotonic)."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_person_nicht_bereit_wird_gemerkt(F):
    assert wa.PERSON_NICHT_BEREIT_S == 600
    api, felder, uhr = _api(SETUP_PERSON), Felder({"grund": "person_nicht_bereit"}), Uhr()
    kw = dict(figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, jetzt=uhr, **F)
    assert ein_durchlauf(api, **kw) == "wartet" and len(felder.werte) == 1
    uhr.t += wa.PERSON_NICHT_BEREIT_S - 1
    assert ein_durchlauf(api, **kw) == "wartet" and len(felder.werte) == 1      # gemerkt: nichts geholt
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen")
    assert _hinweise(api) == [(f"person_nicht_bereit_{TAG}", SATZ_PERSON_NICHT_BEREIT)]
    uhr.t += 1
    assert ein_durchlauf(api, **kw) == "wartet" and len(felder.werte) == 2      # nach 600 s ein neuer Versuch
    api.werke[0]["setup"] = {**SETUP_PERSON, "figur": {**SETUP_PERSON["figur"], "fassung": "d" * 64}}
    assert ein_durchlauf(api, **kw) == "wartet" and len(felder.werte) == 3      # neue Fassung: sofort versucht
    api.werke[0]["setup"] = {**SETUP_PERSON, "figur": {**SETUP_PERSON["figur"], "ausschnitt": "ende"}}
    assert ein_durchlauf(api, **kw) == "wartet" and len(felder.werte) == 4      # neuer Ausschnitt ebenso
    assert not sprechen_fake.gerufen


def test_person_nicht_bereit_nach_einer_ausnahme_gemerkt(F):
    api, felder, uhr = _api(SETUP_PERSON), Felder(RuntimeError("kaputt")), Uhr()
    kw = dict(figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None, jetzt=uhr, **F)
    assert ein_durchlauf(api, **kw) == "wartet" and ein_durchlauf(api, **kw) == "wartet"
    assert len(felder.werte) == 1 and not sprechen_fake.gerufen


def test_bereite_person_je_durchlauf_einmal_fuer_alle_werke(F, tmp_path):
    """Zwei Werke derselben Marke mit derselben Person: im Durchlauf eine Feststellung (der Clip wird nicht je Werk
    geprueft); der naechste Durchlauf stellt sie neu fest."""
    werke = [werk(aid=aid, stand="text_ok", szenen=[zeile(3, aid=aid, stand="text_ok", sprechtext=SATZ, bild=BILD)],
                  eingabe=dict(ERKLAER), setup=SETUP_PERSON) for aid in (AID_A, AID_B)]
    api, felder = FakeApi(werke), Felder(person_felder(tmp_path))
    kw = dict(figur_felder=felder, lippen_bereit=lambda: False, personen=lambda: None, **F)
    assert ein_durchlauf(api, **kw) == "wartet"
    assert len(felder.werte) == 1
    assert sorted(h["aid"] for h in api.rufe("hinweis")) == sorted([AID_A, AID_B])     # beide warten
    ein_durchlauf(api, **kw)
    assert len(felder.werte) == 2 and not sprechen_fake.gerufen


# --- Schluss-Fix F2: nach einem Zeitlimit warten Personen eine Sperrfrist lang vor dem Sprechen ---------------------

class LippenAttrappe:
    """Wie lippen.Lippen fuer eine Szene: jedes Fenster ein Ausfall; `eingestellt` wie nach einem Zeitlimit."""

    def __init__(self, eingestellt: bool):
        self.ausfaelle, self.gekappt, self._eingestellt = 0, 0, eingestellt

    @property
    def eingestellt(self) -> bool:
        return self._eingestellt

    def clip(self, wav, ab_s, dauer_s):
        self.ausfaelle += 1
        return None


def _neue_szene(api, nr: int, aid: str = AID_A) -> None:
    z = zeile(nr, aid=aid, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    for w in api.werke:
        if w["auftrag"] == aid:
            w["szenen"] = [{**z, "stand": "text_ok"}]
    api.nehmen[aid] = z


@pytest.mark.parametrize("eingestellt", [True, False])
def test_zeitlimit_laesst_personen_warten(F, tmp_path, monkeypatch, eingestellt):
    monkeypatch.setattr(wa, "_lippen_fuer", lambda figur: LippenAttrappe(eingestellt))
    api, uhr, gefragt = _api(SETUP_PERSON), Uhr(), []

    def lippen_bereit():
        gefragt.append(uhr.t)
        return True
    kw = dict(figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lippen_bereit, personen=lambda: None,
              jetzt=uhr, **{**F, "rendern": Render(lippen_rufe=[(0.0, 2.0)])})
    assert ein_durchlauf(api, **kw) == "clip" and len(sprechen_fake.gerufen) == 1
    _neue_szene(api, 4)
    uhr.t += wa.lippen.SPERRE_S - 1
    if not eingestellt:                               # nur gescheitert: keine Pause
        assert ein_durchlauf(api, **kw) == "clip" and len(sprechen_fake.gerufen) == 2
        return
    assert ein_durchlauf(api, **kw) == "wartet"
    assert len(sprechen_fake.gerufen) == 1 and len(gefragt) == 1          # in der Pause nicht gefragt
    assert (f"lippen_wartet_{TAG}", SATZ_LIPPEN_WARTET) in _hinweise(api)
    uhr.t += 1
    assert ein_durchlauf(api, **kw) == "clip" and len(sprechen_fake.gerufen) == 2


def test_zeitlimit_pausiert_auch_das_naechste_werk_im_selben_durchlauf(F, tmp_path, monkeypatch):
    monkeypatch.setattr(wa, "_lippen_fuer", lambda figur: LippenAttrappe(True))
    zeilen = {aid: zeile(3, aid=aid, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD) for aid in (AID_A, AID_B)}
    werke = [werk(aid=aid, stand="text_ok", szenen=[{**z, "stand": "text_ok"}], eingabe=dict(ERKLAER),
                  setup=SETUP_PERSON) for aid, z in zeilen.items()]
    api = FakeApi(werke, nehmen=zeilen)           # vergibt beide Szenen (SzenenApi leerte nach dem ersten Clip)
    render = Render(lippen_rufe=[(0.0, 2.0)])
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": render}) == "wartet"
    assert len(sprechen_fake.gerufen) == 1 and len(render.aufrufe) == 1
    assert [h["aid"] for h in api.rufe("hinweis") if h["key"].startswith("lippen_wartet")] == [AID_B]


def test_behaltener_ton_rendert_auch_in_der_pause(bild_neu, tmp_path, monkeypatch):
    """Die Ausnahme fuer eine Szene aus dem behaltenen Ton bleibt: sie prueft die Lippen-Laufzeit nicht."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render()
    F["rendern"] = render
    api, felder, erzeugt = _reel_mit_ton(F, tmp_path, SETUP_PERSON)
    wa._gedaechtnis(api)["lippen_pause_bis"] = time.monotonic() + 3600       # wie nach einem Zeitlimit
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(z2, SETUP_PERSON) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and callable(render.aufrufe[1].kw["lippen"])


# --- Schluss-Fix F5: eine Bildfigur, die sich nicht holen laesst, bekommt einen Hinweis -----------------------------

def test_bildfigur_nicht_bereit_hinweis_einmal_je_tag(F):
    api, felder, render = _api(SETUP_ABLAGE), Felder({"grund": "figur_nicht_bereit"}), Render()
    kw = dict(figur_felder=felder, lippen_bereit=lambda: False, personen=lambda: None, **{**F, "rendern": render})
    assert ein_durchlauf(api, **kw) == "clip"
    assert _hinweise(api) == [(f"figur_nicht_bereit_{TAG}", wa.SATZ_FIGUR_NICHT_BEREIT)]
    _neue_szene(api, 4)
    assert ein_durchlauf(api, **kw) == "clip" and len(render.aufrufe) == 2
    assert len(api.rufe("hinweis")) == 1                                   # derselbe Tag: kein zweiter Hinweis
    assert len(sprechen_fake.gerufen) == 2


def test_bildfigur_nicht_feststellbar_hinweis(F):
    api, render = _api(SETUP_ABLAGE), Render()
    assert ein_durchlauf(api, figur_felder=Felder(RuntimeError("kaputt")), personen=lambda: None,
                         **{**F, "rendern": render}) == "clip"
    assert _hinweise(api) == [(f"figur_nicht_bereit_{TAG}", wa.SATZ_FIGUR_NICHT_BEREIT)]
    assert render.aufrufe[0].szene["erklaer"]["figur"] is None


# --- Schluss-Fix F10: bleibt nach dem Leeren die Marke, bleibt der Ordner fuer das stuendliche Aufraeumen ----------

def _sperren_auch_unlink(monkeypatch, gesperrt: set[str]) -> None:
    """Wie eine gesperrte Datei: os.remove und os.unlink scheitern fuer die genannten Namen."""
    _sperren(monkeypatch, gesperrt)
    echt = os.unlink

    def unlink(pfad, *a, **k):
        if Path(pfad).name in gesperrt:
            raise PermissionError(13, "gesperrt")
        return echt(pfad, *a, **k)
    monkeypatch.setattr(wa.os, "unlink", unlink)


def test_fertige_szene_mit_gesperrter_datei_behaelt_marke(F, tmp_path, monkeypatch):
    gesperrt = {"figur_halb.png"}
    _sperren_auch_unlink(monkeypatch, gesperrt)
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path / "ablage")), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": Render(dateien=RENDER_DATEIEN)}) == "clip"
    ordner = tmp_ordner(F)
    assert sorted(p.name for p in ordner.iterdir()) == ["figur_halb.png", wa.PERSON_MARKE, "stimme.wav"]
    gesperrt.clear()                                     # das Hindernis ist weg: das stuendliche Aufraeumen findet ihn
    assert wa._lippen_reste_aufraeumen(tmp_path, time.time() + 2 * wa.LIPPEN_RESTE_S) == 2   # Datei, dann Marke
    assert sorted(p.name for p in ordner.iterdir()) == ["stimme.wav"]


def test_veralteter_clip_mit_gesperrter_datei_behaelt_marke(F, tmp_path, monkeypatch):
    _sperren_auch_unlink(monkeypatch, {"figur_halb.png"})
    api = _api(SETUP_PERSON)          # 409 "nimmt keinen Clip mehr an": wie heute ohne Fehler, aber die Marke bleibt
    api.clip_fehler = ApiFehler(409, f"Die Szene nimmt {wa.STALE_CLIP} mehr an")
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path / "ablage")), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": Render(dateien=RENDER_DATEIEN)}) is not None
    assert not api.rufe("szene_fehler")
    ordner = tmp_ordner(F)
    assert sorted(p.name for p in ordner.iterdir()) == ["figur_halb.png", wa.PERSON_MARKE, "stimme.wav"]


def test_fertige_szene_ohne_hindernis_ordner_weg(F, tmp_path):
    api = _api(SETUP_PERSON)
    assert ein_durchlauf(api, figur_felder=Felder(person_felder(tmp_path / "ablage")), lippen_bereit=lambda: True,
                         personen=lambda: None, **{**F, "rendern": Render(dateien=RENDER_DATEIEN)}) == "clip"
    assert not tmp_ordner(F).exists()


# --- Schluss-Fix F6: Ordner zum Zusammenfuegen nach einem Absturz ----------------------------------------------------

def _zusammen(wurzel: Path, aid8: str, alter_s: float, namen=("01.mp4", "02.mp4.teil")) -> Path:
    ordner = wurzel / aid8 / wa.ZUSAMMEN_ORDNER
    ordner.mkdir(parents=True, exist_ok=True)
    t = time.time() - alter_s
    for name in namen:
        (ordner / name).write_bytes(b"x")
        os.utime(ordner / name, (t, t))
    return ordner


def test_zusammen_ordner_name_wie_video_zusammen():
    ordner = video_zusammen.arbeitsordner("0123abcd")
    assert wa.ZUSAMMEN_ORDNER == ordner.name and ordner.parent.name == "0123abcd"
    assert ordner.parent.parent == wa.arbeitsordner("0123abcd", 1).parent.parent     # dieselbe Wurzel
    assert wa.ZUSAMMEN_RESTE_S == 24 * 3600


def test_zusammen_reste_nach_einem_tag(tmp_path):
    jetzt = time.time()
    alt = _zusammen(tmp_path, "0123abcd", wa.ZUSAMMEN_RESTE_S + 60)
    frisch = _zusammen(tmp_path, "feedbeef", wa.ZUSAMMEN_RESTE_S - 600)
    gemischt = _zusammen(tmp_path, "abcdef01", wa.ZUSAMMEN_RESTE_S + 60)
    _zusammen(tmp_path, "abcdef01", 60, namen=("03.mp4",))                    # die neueste Datei zaehlt
    mit_unterordner = _zusammen(tmp_path, "abcdef02", wa.ZUSAMMEN_RESTE_S + 60)
    (mit_unterordner / "unter").mkdir()
    (mit_unterordner / "unter" / "x.mp4").write_bytes(b"x")
    fremd = _zusammen(tmp_path / "anderes", "0123abcd", wa.ZUSAMMEN_RESTE_S + 60)   # tiefer: kein Auftrag
    anders_benannt = tmp_path / "abcdef03" / "videos"
    anders_benannt.mkdir(parents=True)
    _alt(anders_benannt / "01.mp4", wa.ZUSAMMEN_RESTE_S + 60)
    szene = _alt(tmp_path / "abcdef04" / "s1" / "roh.mp4", wa.ZUSAMMEN_RESTE_S + 60)
    assert wa._zusammen_reste_aufraeumen(tmp_path, jetzt) == 4                # zwei je alter Ordner
    assert not alt.exists() and (tmp_path / "0123abcd").is_dir()
    assert sorted(p.name for p in frisch.iterdir()) == ["01.mp4", "02.mp4.teil"]
    assert sorted(p.name for p in gemischt.iterdir()) == ["01.mp4", "02.mp4.teil", "03.mp4"]
    assert [p.name for p in mit_unterordner.iterdir()] == ["unter"] and (mit_unterordner / "unter" / "x.mp4").is_file()
    assert sorted(p.name for p in fremd.iterdir()) == ["01.mp4", "02.mp4.teil"]
    assert (anders_benannt / "01.mp4").is_file() and szene.is_file()


def test_zusammen_reste_datei_in_der_zukunft_haelt(tmp_path):
    jetzt = time.time()
    ordner = _zusammen(tmp_path, "0123abcd", wa.ZUSAMMEN_RESTE_S + 60)
    _zusammen(tmp_path, "0123abcd", -3600, namen=("zukunft.mp4",))
    assert wa._zusammen_reste_aufraeumen(tmp_path, jetzt) == 0
    assert sorted(p.name for p in ordner.iterdir()) == ["01.mp4", "02.mp4.teil", "zukunft.mp4"]


def test_zusammen_reste_leerer_ordner_bleibt(tmp_path):
    leer = tmp_path / "0123abcd" / wa.ZUSAMMEN_ORDNER
    leer.mkdir(parents=True)
    assert wa._zusammen_reste_aufraeumen(tmp_path, time.time()) == 0 and leer.is_dir()


def test_zusammen_reste_hinter_verknuepfung(tmp_path, tmp_path_factory):
    jetzt = time.time()
    aussen = tmp_path_factory.mktemp("aussen_zusammen")
    _alt(aussen / "01.mp4", wa.ZUSAMMEN_RESTE_S + 60)
    _alt(aussen / wa.ZUSAMMEN_ORDNER / "01.mp4", wa.ZUSAMMEN_RESTE_S + 60)
    (tmp_path / "0123abcd").mkdir()
    links = [tmp_path / "0123abcd" / wa.ZUSAMMEN_ORDNER, tmp_path / "feedbeef"]
    _verbinden(links[0], aussen)
    _verbinden(links[1], aussen)
    try:
        assert wa._zusammen_reste_aufraeumen(tmp_path, jetzt) == 0
        assert (aussen / "01.mp4").is_file() and (aussen / wa.ZUSAMMEN_ORDNER / "01.mp4").is_file()
    finally:
        for link in links:
            os.rmdir(link)


def test_zusammen_reste_wirft_nie(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    ordner = _zusammen(tmp_path, "0123abcd", wa.ZUSAMMEN_RESTE_S + 60)
    _sperren(monkeypatch, {"01.mp4"})
    assert wa._zusammen_reste_aufraeumen(tmp_path, time.time()) == 1
    assert sorted(p.name for p in ordner.iterdir()) == ["01.mp4"]
    assert "PermissionError" in caplog.text and str(ordner) not in caplog.text and "0123abcd" not in caplog.text
    assert wa._zusammen_reste_aufraeumen(tmp_path / "fehlt", time.time()) == 0


def test_zusammen_reste_im_stuendlichen_aufraeumen_ohne_liste(F, tmp_path, monkeypatch):
    """Wie die beiden anderen Ordner-Aufraeumer: auch wenn die Liste der Personen nicht lesbar ist."""
    monkeypatch.setattr(wa.video_figuren, "personen_aufraeumen", lambda gueltig, wurzel=None: 0)
    ordner = _zusammen(tmp_path, "0123abcd", wa.ZUSAMMEN_RESTE_S + 60)
    assert ein_durchlauf(FakeApi([]), personen=lambda: None, **F) == "leer"
    assert not ordner.exists()


# --- Schluss-Fix F8: die Stunde fuer markierte Ordner liegt klar ueber einem Lippen-Lauf -----------------------------

def test_lippen_lauf_klar_unter_der_frist_markierter_ordner():
    """Ein Lippen-Lauf haelt die Marke hoechstens WARTEN_MAX_S + ZEIT_S lang ohne Auffrischen; die Frist der
    markierten Ordner (LIPPEN_RESTE_S) liegt mindestens zehn Minuten darueber."""
    assert wa.lippen.WARTEN_MAX_S + wa.lippen.ZEIT_S + 600 <= wa.LIPPEN_RESTE_S


# --- Addendum A2 (F19): Vermerk der Personen je Auftrag und Hinweis am fertigen Video ------------------------------

def _person_szene_fertig(F, tmp_path, api=None, **mehr):
    """Eine Szene mit Person bis zur Meldung des Clips (Render-Attrappe, Lippen bereit)."""
    api = api or _api(SETUP_PERSON)
    kw = dict(figur_felder=Felder(person_felder(tmp_path)), lippen_bereit=lambda: True, personen=lambda: None,
              **{**F, "rendern": Render(), **mehr})
    return api, ein_durchlauf(api, **kw)


class VermerkBeimMelden(SzenenApi):
    """Merkt beim Melden des Clips, was der Vermerk der Personen da schon sagt."""

    vermerk_beim_melden = "nie gemeldet"

    def szene_clip(self, sid, variante, datei, dauer_s, stimme, engine):
        self.vermerk_beim_melden = werkbank_ablage.personen_vermerkt(AID_A)
        return super().szene_clip(sid, variante, datei, dauer_s, stimme, engine)


def _vermerk_api() -> VermerkBeimMelden:
    vorlage = _api(SETUP_PERSON)
    return VermerkBeimMelden(vorlage.werke, nehmen=vorlage.nehmen)


def test_vermerk_vor_der_meldung_des_clips(F, tmp_path):
    """Schluss-Fix B3: der Vermerk steht, bevor der Clip gemeldet wird."""
    api, ergebnis = _person_szene_fertig(F, tmp_path, api=_vermerk_api())
    assert ergebnis == "clip" and api.zaehlt("szene_clip") == 1
    assert api.vermerk_beim_melden == frozenset({(KENNUNG, FASSUNG)})
    inhalt = werkbank_ablage.personen_datei(AID_A).read_text(encoding="utf-8")
    assert NAME not in inhalt and "/" not in inhalt and "\\" not in inhalt     # nur Kennung und Fassung, kein Pfad


def test_vermerk_auch_wenn_die_antwort_verloren_geht(F, tmp_path):
    """Der Server nahm den Clip, die Antwort ging verloren: die Person steht trotzdem im Vermerk."""
    api = _vermerk_api()
    api.clip_fehler = ApiFehler(500, "kaputt")
    _person_szene_fertig(F, tmp_path, api=api)
    assert api.zaehlt("szene_clip") == 1
    assert werkbank_ablage.personen_vermerkt(AID_A) == frozenset({(KENNUNG, FASSUNG)})
    assert len(sprechen_fake.gerufen) == 1                                 # nichts neu gesprochen


@pytest.mark.parametrize("setup", ["fehlt", SETUP_ABLAGE])
def test_kein_vermerk_ohne_person(F, tmp_path, setup):
    api = _api(setup)
    felder = Felder({} if setup == "fehlt" else {"figur": "eule", "figur_name": "Eule", "schild": "Maskottchen",
                                                  "figur_art": "mundbilder"})
    assert ein_durchlauf(api, figur_felder=felder, lippen_bereit=lambda: True, personen=lambda: None,
                         **{**F, "rendern": Render()}) == "clip"
    assert werkbank_ablage.personen_vermerkt(AID_A) is None


@pytest.mark.parametrize("scheitert", ["wirft", "false"])
def test_vermerk_scheitert_szene_kommt_und_video_bekommt_ungeprueft(F, tmp_path, monkeypatch, scheitert):
    """Schluss-Fix B3: laesst sich die Person nicht vermerken, wird die Szene trotzdem gemeldet (Ton bezahlt, nichts
    neu gesprochen), und das Gedaechtnis merkt den Auftrag; beim Zusammenfuegen kommt person_ungeprueft."""
    def vermerken(*a, **k):
        if scheitert == "wirft":
            raise OSError("voll")
        return False
    monkeypatch.setattr(wa.werkbank_ablage, "person_vermerken", vermerken)
    api, ergebnis = _person_szene_fertig(F, tmp_path)
    assert ergebnis == "clip" and api.zaehlt("szene_clip") == 1 and len(sprechen_fake.gerufen) == 1
    assert AID_A in wa._gedaechtnis(api)["vermerk_unvollstaendig"]
    assert werkbank_ablage.personen_vermerkt(AID_A) is None
    api.werke = [_fertiges_werk()]                                       # dieselbe API: dasselbe Gedaechtnis
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset({(KENNUNG, FASSUNG)}), api=api)
    erwartet = [("person_ungeprueft_f1", wa.SATZ_PERSON_UNGEPRUEFT)]
    assert r == "video" and zusammen.hinweise_vorher == erwartet and _hinweise(api) == erwartet


def test_unvollstaendig_mit_widerrufener_person_sagt_widerrufen(F, monkeypatch):
    """Steht im lesbaren Vermerk eine widerrufene Person, kommt dieser Hinweis, auch wenn eine fehlen kann."""
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api = FakeApi([_fertiges_werk()])
    wa._gedaechtnis(api)["vermerk_unvollstaendig"].add(AID_A)
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset(), api=api)
    assert r == "video" and [k for k, _ in _hinweise(api)] == ["person_widerrufen_f1"]


class Zusammen:
    """Attrappe fuer fertigstellen: merkt, welche Hinweise an der Fake-API beim Aufruf schon gemeldet waren."""

    def __init__(self, api):
        self.api, self.hinweise_vorher, self.gerufen = api, None, 0

    def __call__(self, melde_api, werk_):
        self.gerufen += 1
        self.hinweise_vorher = _hinweise(self.api)
        return "video"


def _fertiges_werk(fassung=0):
    # video_veraltet: auch eine spaetere Fassung wird zusammengefuegt (sonst nur die erste)
    return werk(AID_A, "text_ok", alle_fertig=True, video_fassung=fassung, video_veraltet=fassung != 0,
                szenen=[zeile(1, stand="fertig", variante=0, clip_datei="wb-0123abcd-s01-f0.mp4")])


def _zusammen_lauf(F, monkeypatch, personen, fassung=0, api=None):
    api = api or FakeApi([_fertiges_werk(fassung)])
    zusammen = Zusammen(api)
    r = ein_durchlauf(api, fertigstellen=zusammen, personen=personen, **F)
    assert zusammen.gerufen == 1                                          # das Video wird immer zusammengefuegt
    return api, zusammen, r


def test_widerrufene_person_hinweis_vor_dem_video(F, monkeypatch):
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset({("andere", "e" * 64)}), fassung=1)
    assert r == "video"                                                   # das Video wird trotzdem gemeldet
    erwartet = [("person_widerrufen_f2", wa.SATZ_PERSON_WIDERRUFEN)]
    assert zusammen.hinweise_vorher == erwartet and _hinweise(api) == erwartet
    assert KENNUNG not in wa.SATZ_PERSON_WIDERRUFEN and NAME not in wa.SATZ_PERSON_WIDERRUFEN


def test_andere_fassung_derselben_person_gilt_als_widerrufen(F, monkeypatch):
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset({(KENNUNG, "e" * 64)}))
    assert r == "video" and [k for k, _ in _hinweise(api)] == ["person_widerrufen_f1"]


def test_gueltige_person_kein_hinweis(F, monkeypatch):
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset({(KENNUNG, FASSUNG), ("andere", "e" * 64)}))
    assert r == "video" and _hinweise(api) == [] and zusammen.hinweise_vorher == []


@pytest.mark.parametrize("antwort", [None, [("x", "y")], RuntimeError("weg"), RecursionError()])
def test_nicht_lesbare_liste_anderer_hinweis(F, monkeypatch, antwort):
    """Dieselbe Regel wie das stuendliche Aufraeumen: nur eine frozenset ist lesbar; None, alles andere und jede
    Ausnahme heissen nicht lesbar."""
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True

    def personen():
        if isinstance(antwort, BaseException):
            raise antwort
        return antwort
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, personen)
    erwartet = [("person_ungeprueft_f1", wa.SATZ_PERSON_UNGEPRUEFT)]
    assert r == "video" and zusammen.hinweise_vorher == erwartet and _hinweise(api) == erwartet


def test_ohne_vermerk_kein_hinweis(F, monkeypatch):
    gefragt = []
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: gefragt.append(1) or frozenset())
    assert r == "video" and _hinweise(api) == [] and len(gefragt) == 1   # nur das stuendliche Aufraeumen fragte


@pytest.mark.parametrize("art", ["leer", "kaputt", "falsches_paar", "zu_gross", "ordner"])
def test_unlesbarer_vermerk_gibt_ungeprueft(F, monkeypatch, art):
    """Schluss-Fix B2: einen Vermerk gibt es, er laesst sich aber nicht lesen - das ist nicht "keiner". Hinweis
    person_ungeprueft, nie person_widerrufen (niemand weiss, wer darin stand); das Video kommt."""
    datei = werkbank_ablage.personen_datei(AID_A)
    datei.parent.mkdir(parents=True, exist_ok=True)
    if art == "ordner":
        datei.mkdir()
    else:
        datei.write_bytes({"leer": b"", "kaputt": b"kaputt", "falsches_paar": b"[[1, 2]]",
                           "zu_gross": b"[" + b" " * (64 * 1024) + b"]"}[art])
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset())
    erwartet = [("person_ungeprueft_f1", wa.SATZ_PERSON_UNGEPRUEFT)]
    assert r == "video" and zusammen.hinweise_vorher == erwartet and _hinweise(api) == erwartet


def test_pruefung_wirft_nie(F, monkeypatch):
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True

    def wirft_(*a, **k):
        raise OSError("weg")
    monkeypatch.setattr(wa.werkbank_ablage, "vermerk_lesen", wirft_)
    api, zusammen, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset())
    assert r == "video" and _hinweise(api) == []


def test_hinweis_scheitert_video_kommt_trotzdem(F, monkeypatch):
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api = FakeApi([_fertiges_werk()])

    def hinweis(aid, key, satz):
        raise ApiFehler(500, "kaputt")
    api.hinweis = hinweis
    _, _, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset(), api=api)
    assert r == "video"


@pytest.mark.parametrize("fehler", [ApiFehler(503, "weg"), ApiFehler(500, "kaputt"), TimeoutError()])
def test_gescheiterter_hinweis_wird_nachgeholt(F, monkeypatch, fehler):
    """Schluss-Fix B4: ein Hinweis am Video, der nicht ankam, geht in die Meldungen zum Nachholen (N1) und wird in
    den naechsten Durchlaeufen neu geschickt, bis der Server ihn nimmt. Das Video kommt trotzdem."""
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api = FakeApi([_fertiges_werk()])
    versuche = []

    def hinweis(aid, key, satz):
        versuche.append(key)
        if len(versuche) <= 2:
            raise fehler
        return FakeApi.hinweis(api, aid, key, satz)
    api.hinweis = hinweis
    _, _, r = _zusammen_lauf(F, monkeypatch, lambda: frozenset(), api=api)
    assert r == "video" and versuche == ["person_widerrufen_f1"] and _hinweise(api) == []
    assert ("hinweis", AID_A, "person_widerrufen_f1") in wa._gedaechtnis(api)["meldungen_offen"]
    api.werke[0]["video_fassung"] = 1                                     # das Video ist gemeldet
    ein_durchlauf(api, personen=lambda: frozenset(), **F)                # zweiter Versuch scheitert auch
    assert len(versuche) == 2 and _hinweise(api) == []
    ein_durchlauf(api, personen=lambda: frozenset(), **F)
    assert _hinweise(api) == [("person_widerrufen_f1", wa.SATZ_PERSON_WIDERRUFEN)]
    assert wa._gedaechtnis(api)["meldungen_offen"] == {}
    ein_durchlauf(api, personen=lambda: frozenset(), **F)
    assert len(versuche) == 3                                             # angekommen: nicht noch einmal


def test_abgelehnter_hinweis_wird_nicht_nachgeholt(F, monkeypatch):
    """Eine Ablehnung (4xx) aendert sich durch Wiederholen nicht: nur im Log, nicht in den Meldungen zum Nachholen."""
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    api = FakeApi([_fertiges_werk()])

    def hinweis(aid, key, satz):
        raise ApiFehler(404, "weg")
    api.hinweis = hinweis
    _, _, r = _zusammen_lauf(F, monkeypatch, lambda: None, api=api)
    assert r == "video" and wa._gedaechtnis(api)["meldungen_offen"] == {}


def test_vermerk_bleibt_solange_der_auftrag_in_arbeit_ist(F, monkeypatch):
    """Schluss-Fix B1: jeder Durchlauf frischt den Vermerk der Auftraege auf, die er bearbeitet (arbeit()). Ein offener
    Auftrag, gestern bearbeitet, behaelt seinen Vermerk, auch wenn er vor mehr als 15 Tagen entstand; einer, den 15
    Tage niemand bearbeitet hat, verliert ihn im taeglichen Aufraeumen (eingespritzte Uhr: jetzt)."""
    jetzt = time.time()
    for aid in (AID_A, AID_B):
        assert werkbank_ablage.person_vermerken(aid, KENNUNG, FASSUNG) is True
        os.utime(werkbank_ablage.personen_datei(aid), (jetzt - 20 * 86400, jetzt - 20 * 86400))
    os.utime(werkbank_ablage.personen_datei(AID_B), (jetzt - 15 * 86400, jetzt - 15 * 86400))
    inhalt = werkbank_ablage.personen_datei(AID_A).read_bytes()
    api = FakeApi([werk(AID_A, "text_ok")])                               # nur A ist in Arbeit
    ein_durchlauf(api, personen=lambda: None, **F)                       # "gestern" bearbeitet
    monkeypatch.setitem(wa._AUFGERAEUMT, "tag", None)
    wa._taeglich_aufraeumen(date.today(), jetzt + 86400)                 # heute aufgeraeumt
    assert werkbank_ablage.personen_vermerkt(AID_A) == frozenset({(KENNUNG, FASSUNG)})
    assert werkbank_ablage.personen_datei(AID_A).read_bytes() == inhalt
    assert not werkbank_ablage.personen_datei(AID_B).exists()


def test_auffrischen_legt_keinen_vermerk_an(F):
    api = FakeApi([werk(AID_A, "text_ok")])
    ein_durchlauf(api, personen=lambda: None, **F)
    assert not werkbank_ablage.personen_datei(AID_A).exists()


def test_hinweis_am_video_erscheint_auf_der_pruefseite(F, monkeypatch):
    """Die Schluessel, die der Arbeiter schreibt, zeigt die Pruefseite, sobald das Video gemeldet ist (Fassung n)."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen
    assert werkbank_ablage.person_vermerken(AID_A, KENNUNG, FASSUNG) is True
    for personen, satz in ((lambda: frozenset(), wa.SATZ_PERSON_WIDERRUFEN), (lambda: None, wa.SATZ_PERSON_UNGEPRUEFT)):
        api, _, r = _zusammen_lauf(F, monkeypatch, personen, fassung=1)
        hinweise = [{"key": k, "satz": s} for k, s in _hinweise(api)]
        vorher = {"werk": {"video_fassung": 1, "szenen": []}, "werkbank": {"hinweise": hinweise}}
        nachher = {"werk": {"video_fassung": 2, "szenen": []}, "werkbank": {"hinweise": hinweise}}
        assert werkbank_pruefen.gespeicherte_hinweise(vorher) == []          # noch nicht gemeldet
        assert werkbank_pruefen.gespeicherte_hinweise(nachher) == [satz]


def test_hinweise_der_figur_erscheinen_auf_der_pruefseite():
    """Die Schluessel der Hinweise zu Lippen, Person und Bildfigur (mit Tag) kennt die Pruefseite."""
    from spaces.marketing.api.oberflaeche import werkbank_pruefen
    for vorsilbe in ("lippen_wartet", "person_nicht_bereit", "lippen_ausgefallen", "lippen_gekappt",
                     "figur_nicht_bereit"):
        key = f"{vorsilbe}_{date.today():%Y_%m_%d}"
        d = {"werk": {"szenen": [{"nr": 1, "stand": "text_ok"}]},
             "werkbank": {"hinweise": [{"key": key, "satz": "S."}]}}
        assert werkbank_pruefen.gespeicherte_hinweise(d) == ["S."], key


# --- Addendum A3: kein Aufraeumen sieht einen Ordner ausserhalb der Testordner ------------------------------------

def test_aufraeumen_wie_im_betrieb_sieht_nur_testordner(F, monkeypatch, tmp_path_factory):
    """Das stuendliche Aufraeumen so gerufen wie im Durchlauf, ohne eingespritztes `ordner` und ohne einen Pfad dieses
    Tests: jeder Ordner, den es ansieht, liegt unter dem Testordner (conftest lenkt LOCALAPPDATA,
    WERKBANK_FIGUREN_ABLAGE und die Spiegel dorthin)."""
    basis = tmp_path_factory.getbasetemp().resolve()
    gesehen, an = [], [False]
    echt_scandir, echt_iterdir, echt_listdir = os.scandir, Path.iterdir, os.listdir

    def scandir(pfad="."):
        if an[0]:
            gesehen.append(Path(pfad))
        return echt_scandir(pfad)

    def iterdir(self):
        if an[0]:
            gesehen.append(Path(self))
        return echt_iterdir(self)

    def listdir(pfad="."):
        if an[0]:
            gesehen.append(Path(pfad))
        return echt_listdir(pfad)
    monkeypatch.setattr(os, "scandir", scandir)
    monkeypatch.setattr(Path, "iterdir", iterdir)
    monkeypatch.setattr(os, "listdir", listdir)
    echt_aufraeumen = wa._personen_aufraeumen

    def beobachtet(c):
        an[0] = True
        try:
            echt_aufraeumen(c)
        finally:
            an[0] = False
    monkeypatch.setattr(wa, "_personen_aufraeumen", beobachtet)
    ohne_ordner = {k: v for k, v in F.items() if k != "ordner"}
    for o in (wa.arbeitsordner("0123abcd", 1).parent.parent, wa.video_figuren.ablage()):
        o.mkdir(parents=True, exist_ok=True)                           # damit die Aufraeumer hineinsehen
    assert ein_durchlauf(FakeApi([]), personen=lambda: frozenset(), **ohne_ordner) == "leer"
    wurzeln = {wa.arbeitsordner("0123abcd", 1).parent.parent.resolve(), wa.video_figuren.ablage().resolve()}
    assert wurzeln <= {p.resolve() for p in gesehen}                    # alle Aufraeumer liefen
    draussen = [p for p in gesehen if not p.resolve().is_relative_to(basis)]
    assert draussen == []
