"""Werkbank-Arbeiter (Plan 2026-12-24, Aufgabe 9): Figur der Marke aus dem Setup, Warten auf eine Person, Lippen-Clips
beim Rendern, Hinweise, Aufraeumen der Personen und der Lippen-Clips. Wie test_werkbank_arbeiter: Fake-API, Sprechen und
Rendern sind Attrappen; kein Lauf der Lippen-Laufzeit, kein Netz."""
import logging
import os
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.workers import werkbank_ablage
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, BILD, SATZ, F, FakeApi, Fragen,  # noqa: F401
                                                                    sprechen_fake, werk, wirft, zeile)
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
    assert render.aufrufe[0].kw == {} and not api.rufe("hinweis") and len(sprechen_fake.gerufen) == 1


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
    assert (ordner / "index.html").is_file() and (ordner / "stimme.wav").is_file()   # der letzte Versuch bleibt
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
