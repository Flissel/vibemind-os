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


# --- Clips (Vorlage clipszene, 22.12.2026): kurze Videos aus denselben freigegebenen Ordnern -------------

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


@pytest.fixture
def clips(ordner, tmp_path):
    (ordner / "kurz.mp4").write_bytes(MP4)
    (ordner / "unter" / "Zwei.MP4").write_bytes(MP4)
    (ordner / ".versteckt.mp4").write_bytes(MP4)
    (ordner / ".geheim" / "e.mp4").write_bytes(MP4)
    (ordner / "film.mov").write_bytes(MP4)
    (tmp_path / "draussen.mp4").write_bytes(MP4)
    return ordner


def test_clip_werte_aus_dem_plan():
    assert video_bild.CLIP_ENDUNGEN == (".mp4",)
    assert video_bild.CLIP_MAX_BYTES == 200 * 1024 * 1024
    assert video_bild.VORLAGEN_MIT_CLIP == ("clipszene",)


def test_finden_clip_gibt_den_pfad_unter_der_wurzel(clips):
    assert video_bild.finden_clip("test/kurz.mp4") == (clips / "kurz.mp4").resolve()
    assert video_bild.finden_clip("test/unter/Zwei.MP4") == (clips / "unter" / "Zwei.MP4").resolve()
    assert video_bild.finden_clip("test/kurz.mp4", frozenset({"test"})) == (clips / "kurz.mp4").resolve()


@pytest.mark.parametrize("datei", [
    "test/../draussen.mp4", "C:/draussen.mp4", "/draussen.mp4", "fremd/kurz.mp4", "test/.versteckt.mp4",
    "test/.geheim/e.mp4", "test/film.mov", "test/a.png", "test/fehlt.mp4", "kurz.mp4", "test", "", None, 5])
def test_finden_clip_lehnt_ausbruch_ab(clips, datei):
    assert video_bild.finden_clip(datei) is None


def test_finden_clip_mit_bild_ordner_der_den_namen_ausschliesst(clips):
    assert video_bild.finden_clip("test/kurz.mp4", frozenset({"andere"})) is None
    assert video_bild.finden_clip("test/kurz.mp4", frozenset()) is None


def test_finden_clip_ueber_der_groessengrenze(clips, monkeypatch):
    monkeypatch.setattr(video_bild, "CLIP_MAX_BYTES", len(MP4) - 1)
    assert video_bild.finden_clip("test/kurz.mp4") is None
    monkeypatch.setattr(video_bild, "CLIP_MAX_BYTES", len(MP4))
    assert video_bild.finden_clip("test/kurz.mp4") == (clips / "kurz.mp4").resolve()


def test_bild_und_clip_getrennt(clips):
    """`finden` findet keinen Clip, `liste` nennt keinen; `finden_clip` findet kein Bild."""
    assert video_bild.finden("test/kurz.mp4") is None
    assert video_bild.liste() == ["test/a.png", "test/unter/c.jpg"]
    assert video_bild.finden_clip("test/a.png") is None


def test_aufloesen_meldet_fehlende_clipdatei(clips):
    schritte = [{"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B"},
                {"vorlage": "clipszene", "ab_satz": 1, "datei": "test/kurz.mp4"},
                {"vorlage": "clipszene", "ab_satz": 2, "felder": {"datei": "test/erfunden.mp4" + "x" * 200}}]
    s = {"bild": {"schritte": schritte}}
    vorher = repr(s)
    assert video_bild.aufloesen(s) == [
        "Das Bild nennt eine Clipdatei, die es nicht gibt: " + ("test/erfunden.mp4" + "x" * 200)[:video_bild.DATEI_MAX]]
    assert repr(s) == vorher
    assert video_bild.aufloesen({"bild": {"schritte": schritte[:2]}}) == []
    # ein Bild als Clip zaehlt nicht
    falsch = [schritte[0], {"vorlage": "clipszene", "ab_satz": 1, "datei": "test/a.png"}]
    assert video_bild.aufloesen({"bild": {"schritte": falsch}}) == [
        "Das Bild nennt eine Clipdatei, die es nicht gibt: test/a.png"]


# --- Ordner des Auftrags (Stufe C, 23.12.2026) ------------------------------------------------------------------

JPEG_KLEIN = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def test_auftrag_nur_fuer_den_eigenen_auftrag(tmp_path, monkeypatch):
    a, b = tmp_path / "a" / "auftrag", tmp_path / "b" / "auftrag"
    a.mkdir(parents=True); b.mkdir(parents=True)
    (a / "m01-0-f1.jpg").write_bytes(JPEG_KLEIN)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"auftrag={a}")
    assert video_bild.finden("auftrag/m01-0-f1.jpg") is None                     # eingerichteter Ordner zaehlt nicht
    assert video_bild.finden("auftrag/m01-0-f1.jpg", auftrag_ordner=b) is None    # fremder Auftrag
    assert video_bild.finden("auftrag/m01-0-f1.jpg", auftrag_ordner=a) == (a / "m01-0-f1.jpg").resolve()
    assert video_bild.finden("auftrag/../a/auftrag/m01-0-f1.jpg", auftrag_ordner=b) is None
    assert "auftrag" not in video_bild.namen()


def test_auftrag_mit_denselben_regeln(tmp_path, monkeypatch):
    a = tmp_path / "a" / "auftrag"
    (a / "unter").mkdir(parents=True)
    (a / ".geheim").mkdir()
    for name in ("m01-0-f1.jpg", ".versteckt.jpg", "notiz.txt", "unter/m02-0-f1.jpg", ".geheim/m03-0-f1.jpg"):
        (a / name).write_bytes(JPEG_KLEIN)
    with open(a / "gross.jpg", "wb") as f:
        f.truncate(video_bild.BILD_MAX_BYTES + 1)
    (tmp_path / "a" / "draussen.jpg").write_bytes(JPEG_KLEIN)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")
    for datei in ("auftrag/.versteckt.jpg", "auftrag/notiz.txt", "auftrag/gross.jpg", "auftrag/.geheim/m03-0-f1.jpg",
                  "auftrag/../draussen.jpg", f"auftrag/{tmp_path / 'a' / 'draussen.jpg'}", "auftrag/",
                  "auftrag\\..\\draussen.jpg", "auftrag/./m01-0-f1.jpg"):
        assert video_bild.finden(datei, auftrag_ordner=a) is None, datei
    assert video_bild.finden("auftrag/unter/m02-0-f1.jpg", auftrag_ordner=a) == (a / "unter" / "m02-0-f1.jpg").resolve()
    # `erlaubt` gilt fuer den Auftrag nicht, Clips nur mit Clip-Endung, ein fehlender Ordner findet nichts
    assert video_bild.finden("auftrag/m01-0-f1.jpg", frozenset(), auftrag_ordner=a) == (a / "m01-0-f1.jpg").resolve()
    assert video_bild.finden_clip("auftrag/m01-0-f1.jpg", auftrag_ordner=a) is None
    assert video_bild.finden("auftrag/m01-0-f1.jpg", auftrag_ordner=tmp_path / "fehlt") is None


def test_auftrag_nie_in_namen_und_liste(tmp_path, monkeypatch):
    a = tmp_path / "auftrag"
    a.mkdir()
    (a / "m01-0-f1.jpg").write_bytes(JPEG_KLEIN)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"auftrag={a};test={a}")
    assert "auftrag" not in video_bild.wurzeln() and video_bild.namen() == ["test"]
    assert "auftrag" not in video_bild.wurzeln(frozenset({"auftrag", "test"}))
    assert video_bild.liste() == ["test/m01-0-f1.jpg"]
    assert video_bild.liste(frozenset({"auftrag"})) == []
    assert video_bild.finden("test/m01-0-f1.jpg") == (a / "m01-0-f1.jpg").resolve()     # andere Namen wie bisher


@pytest.mark.parametrize("erlaubt", [None, frozenset({"auftrag"}), ["auftrag", "test"]])
def test_eingerichteter_ordner_auftrag_zaehlt_nie(tmp_path, monkeypatch, erlaubt):
    """Ein eingerichteter Ordner, der woertlich `auftrag` heisst, liefert weder Bilder noch Clips, auch wenn
    `erlaubt` ihn nennt; ohne Ordner des Auftrags gibt es `auftrag/...` nicht."""
    a = tmp_path / "auftrag"
    a.mkdir()
    (a / "x.jpg").write_bytes(JPEG_KLEIN)
    (a / "x.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"auftrag={a}")
    assert video_bild.finden("auftrag/x.jpg", erlaubt) is None
    assert video_bild.finden_clip("auftrag/x.mp4", erlaubt) is None
    szene = {"bild": {"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "auftrag/x.jpg"},
                                   {"vorlage": "clipszene", "ab_satz": 1, "datei": "auftrag/x.mp4"}]}}
    assert len(video_bild.aufloesen(szene, erlaubt)) == 2
    assert video_bild.erlaubt(erlaubt) is False
    # mit dem Ordner des Auftrags (hier zufaellig derselbe) gibt es beide
    assert video_bild.finden("auftrag/x.jpg", erlaubt, auftrag_ordner=a) == (a / "x.jpg").resolve()
    assert video_bild.finden_clip("auftrag/x.mp4", erlaubt, auftrag_ordner=a) == (a / "x.mp4").resolve()


def test_aufloesen_mit_dem_ordner_des_auftrags(tmp_path, monkeypatch):
    a = tmp_path / "auftrag"
    a.mkdir()
    (a / "m01-0-f2.jpg").write_bytes(JPEG_KLEIN)
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", "")
    szene = {"bild": {"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "auftrag/m01-0-f2.jpg"}]}}
    assert video_bild.aufloesen(szene) == ["Das Bild nennt eine Bilddatei, die es nicht gibt: auftrag/m01-0-f2.jpg"]
    assert video_bild.aufloesen(szene, auftrag_ordner=a) == []
