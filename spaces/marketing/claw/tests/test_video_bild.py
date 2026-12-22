"""Echte Bilder auf der Folie (Vorlage `bildschirm`): Bilder kommen nur aus freigegebenen Ordnern."""
import pytest

from spaces.marketing.claw import video_bild

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    wurzel = tmp_path / "bilder"
    (wurzel / "unter").mkdir(parents=True)
    (wurzel / ".geheim").mkdir()
    (wurzel / "a.png").write_bytes(PNG)
    (wurzel / ".versteckt.png").write_bytes(PNG)
    (wurzel / "b.txt").write_text("kein Bild", encoding="utf-8")
    (wurzel / "unter" / "c.jpg").write_bytes(PNG)
    (wurzel / ".geheim" / "d.png").write_bytes(PNG)
    with open(wurzel / "gross.png", "wb") as f:                  # eine Datei ueber der Grenze, ohne viel zu schreiben
        f.truncate(video_bild.BILD_MAX_BYTES + 1)
    (tmp_path / "x.png").write_bytes(PNG)                         # liegt ausserhalb der Wurzel
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"test={wurzel}; gibtsnicht={tmp_path / 'fehlt'}")
    return wurzel


def test_werte_aus_dem_plan():
    assert video_bild.ENDUNGEN == (".png", ".jpg", ".jpeg", ".webp")
    assert video_bild.BILD_MAX_BYTES == 8 * 1024 * 1024
    assert (video_bild.LISTE_MAX, video_bild.DATEI_MAX) == (40, 120)


def test_wurzeln_nur_vorhandene_ordner(ordner):
    assert video_bild.wurzeln() == {"test": ordner.resolve()} and video_bild.erlaubt()


def test_liste_nur_erlaubte_bilder(ordner):
    assert video_bild.liste() == ["test/a.png", "test/unter/c.jpg"]


def test_liste_hoechstens_liste_max(ordner):
    for i in range(video_bild.LISTE_MAX + 5):
        (ordner / f"z{i:03d}.png").write_bytes(PNG)
    liste = video_bild.liste()
    assert len(liste) == video_bild.LISTE_MAX and liste == sorted(liste)


def test_finden_gibt_den_pfad_unter_der_wurzel(ordner):
    assert video_bild.finden("test/a.png") == (ordner / "a.png").resolve()
    assert video_bild.finden("test/unter/c.jpg") == (ordner / "unter" / "c.jpg").resolve()


@pytest.mark.parametrize("datei", [
    "test/../x.png", "C:/x.png", "/x.png", "fremd/a.png", "test/.versteckt.png", "test/.geheim/d.png", "test/b.txt",
    "test/gross.png", "test/fehlt.png", "a.png", "test", "", None, 5, "gibtsnicht/a.png"])
def test_finden_lehnt_ausbruch_ab(ordner, datei):
    assert video_bild.finden(datei) is None


def test_ohne_wurzeln_nicht_erlaubt(ordner, monkeypatch):
    monkeypatch.delenv("WERKBANK_BILD_WURZELN")
    assert video_bild.erlaubt() is False and video_bild.liste() == [] and video_bild.finden("test/a.png") is None
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")
    assert video_bild.erlaubt() is False and video_bild.liste() == []


def _szene(*dateien):
    schritte = [{"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B"}]
    schritte += [{"vorlage": "bildschirm", "ab_satz": i + 1, "datei": d, "unterschrift": "So sieht es aus"}
                 for i, d in enumerate(dateien)]
    return {"bild": {"schritte": schritte}}


def test_aufloesen_meldet_fehlende_datei(ordner):
    s = _szene("test/a.png", "test/erfunden.png")
    vorher = repr(s)
    assert video_bild.aufloesen(s) == ["Das Bild nennt eine Bilddatei, die es nicht gibt: test/erfunden.png"]
    assert repr(s) == vorher                                       # die Szene bleibt, wie sie war
    assert video_bild.aufloesen(_szene("test/a.png", "test/unter/c.jpg")) == []


def test_aufloesen_ohne_bildschirm_und_bei_muell(ordner):
    assert video_bild.aufloesen({"bild": {"schritte": [{"vorlage": "titel", "ab_satz": 0}]}}) == []
    assert video_bild.aufloesen({}) == [] and video_bild.aufloesen({"bild": "x"}) == [] and video_bild.aufloesen(None) == []


def test_aufloesen_prueft_auch_die_bildszene(ordner):
    """Die Bildszene nennt ihr Bild wie die Bildschirm-Folie (`datei`); aufloesen prueft es genauso."""
    schritte = [{"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B"},
                {"vorlage": "bildszene", "ab_satz": 1, "datei": "test/a.png", "schlagwort": "Eins"},
                {"vorlage": "bildszene", "ab_satz": 2, "felder": {"datei": "test/erfunden.png", "schlagwort": "Zwei"}}]
    s = {"bild": {"schritte": schritte}}
    vorher = repr(s)
    assert video_bild.aufloesen(s) == ["Das Bild nennt eine Bilddatei, die es nicht gibt: test/erfunden.png"]
    assert repr(s) == vorher
    assert video_bild.aufloesen({"bild": {"schritte": schritte[:2]}}) == []
