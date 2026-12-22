"""Erlaubte Ordner je Video (Video-Setup je Marke, Task 5): die Lesestellen der Werkbank lesen nur Bild- und
Code-Ordner, deren Name erlaubt ist. Ohne den Parameter bleibt alles wie heute (alle Ordner der Umgebung)."""
import logging
from pathlib import Path

import pytest

from spaces.marketing.claw import video_bild, video_code, video_texte
from spaces.marketing.claw.video_kontext import Dokument, Kontext
from spaces.marketing.workers import video_rendern

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
CODE = "\n".join(f"zeile {i}" for i in range(1, 21)) + "\n"


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    """Zwei Bildordner (app, andere) und zwei Code-Ordner (app_code, andere_code)."""
    for name, datei in (("app", "start.png"), ("andere", "fremd.png")):
        (tmp_path / "bilder" / name).mkdir(parents=True)
        (tmp_path / "bilder" / name / datei).write_bytes(PNG)
    for name, datei in (("app_code", "eigen.py"), ("andere_code", "fremd.py")):
        (tmp_path / "code" / name / "src").mkdir(parents=True)
        (tmp_path / "code" / name / "src" / datei).write_text(CODE, encoding="utf-8")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN",
                       f"app={tmp_path / 'bilder' / 'app'};andere={tmp_path / 'bilder' / 'andere'}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN",
                       f"app_code={tmp_path / 'code' / 'app_code'};andere_code={tmp_path / 'code' / 'andere_code'}")
    return tmp_path


def _code_szene(datei):
    return {"bild": {"schritte": [{"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B"},
                                  {"vorlage": "code", "ab_satz": 1, "ueberschrift": "So sieht es aus",
                                   "quelle": {"datei": datei, "von": 1, "bis": 3}}]}}


def _bild_szene(datei):
    return {"bild": {"schritte": [{"vorlage": "titel", "ab_satz": 0, "zeile": "A", "unterzeile": "B"},
                                  {"vorlage": "bildschirm", "ab_satz": 1, "datei": datei, "unterschrift": "So"}]}}


def test_ohne_parameter_wie_heute(ordner):
    assert set(video_bild.wurzeln()) == {"app", "andere"} and video_bild.wurzeln(None) == video_bild.wurzeln()
    assert video_bild.erlaubt() and video_bild.erlaubt(None)
    assert video_bild.liste() == ["andere/fremd.png", "app/start.png"] == video_bild.liste(None)
    assert video_bild.finden("andere/fremd.png") == (ordner / "bilder" / "andere" / "fremd.png").resolve()
    assert video_bild.aufloesen(_bild_szene("andere/fremd.png")) == []
    assert set(video_code.wurzeln()) == {"app_code", "andere_code"} and video_code.erlaubt()
    assert video_code.aufloesen(_code_szene("src/fremd.py")) == []
    assert isinstance(video_code.zeilen_lesen("andere_code/src/fremd.py", 1, 3), tuple)
    regeln = video_texte._bildregeln()
    assert "app/start.png" in regeln and "andere/fremd.png" in regeln
    assert "Code-Ordner: andere_code, app_code." in regeln


def test_nur_erlaubte_ordner(ordner):
    nur_app = frozenset({"app"})
    assert set(video_bild.wurzeln(nur_app)) == {"app"} and video_bild.erlaubt(nur_app)
    assert video_bild.liste(nur_app) == ["app/start.png"]
    assert video_bild.finden("app/start.png", nur_app) == (ordner / "bilder" / "app" / "start.png").resolve()
    assert video_bild.finden("andere/fremd.png", nur_app) is None
    assert video_bild.aufloesen(_bild_szene("andere/fremd.png"), nur_app) == [
        "Das Bild nennt eine Bilddatei, die es nicht gibt: andere/fremd.png"]
    nur_code = frozenset({"app_code"})
    assert set(video_code.wurzeln(nur_code)) == {"app_code"} and video_code.erlaubt(nur_code)
    assert video_code.aufloesen(_code_szene("src/eigen.py"), nur_code) == []
    for datei in ("src/fremd.py", "andere_code/src/fremd.py"):     # auch ohne Ordnername davor nicht aus dem fremden
        fehler = video_code.aufloesen(_code_szene(datei), nur_code)
        assert len(fehler) == 1 and "gibt es in den erlaubten Code-Ordnern nicht" in fehler[0]
    assert video_code.zeilen_lesen("src/fremd.py", 1, 3, nur_code) == \
        "code: die Datei gibt es in den erlaubten Code-Ordnern nicht"


def test_leere_menge_nichts(ordner):
    leer = frozenset()
    assert video_bild.wurzeln(leer) == {} and video_bild.erlaubt(leer) is False
    assert video_bild.liste(leer) == [] and video_bild.finden("app/start.png", leer) is None
    assert video_bild.aufloesen(_bild_szene("app/start.png"), leer) != []
    assert video_code.wurzeln(leer) == {} and video_code.erlaubt(leer) is False
    fehler = video_code.aufloesen(_code_szene("src/eigen.py"), leer)
    assert len(fehler) == 1 and "nicht eingerichtet" in fehler[0]


def test_unbekannter_name_zaehlt_nicht(ordner):
    assert video_bild.wurzeln(frozenset({"gibtsnicht"})) == {} and video_bild.liste(frozenset({"gibtsnicht"})) == []
    assert video_bild.finden("gibtsnicht/start.png", frozenset({"gibtsnicht"})) is None
    assert set(video_bild.wurzeln(frozenset({"app", "gibtsnicht"}))) == {"app"}
    assert video_code.erlaubt(frozenset({"gibtsnicht"})) is False
    assert set(video_code.wurzeln(frozenset({"app_code", "gibtsnicht"}))) == {"app_code"}


def test_zeichenkette_ist_kein_ordner(ordner):
    """Z1: eine Zeichenkette statt einer Menge, die einen Ordnernamen als Teil enthaelt, gibt keinen Ordner frei
    (kein Teilstring-Vergleich); ebenso jede andere Form. Liste und Tupel wirken wie die Menge."""
    for falsch in ("app_und_andere", "app", "andere_code_app_code", 5, {"app": True, "app_code": True}, b"app",
                   object()):
        assert video_bild.wurzeln(falsch) == {} and video_bild.erlaubt(falsch) is False, falsch
        assert video_bild.liste(falsch) == [] and video_bild.finden("app/start.png", falsch) is None
        assert video_bild.aufloesen(_bild_szene("app/start.png"), falsch) != []
        assert video_code.wurzeln(falsch) == {} and video_code.erlaubt(falsch) is False, falsch
        assert isinstance(video_code.zeilen_lesen("src/eigen.py", 1, 3, falsch), str)
        assert len(video_code.aufloesen(_code_szene("src/eigen.py"), falsch)) == 1
    regeln = video_texte._bildregeln(bild_ordner="app_und_andere", code_ordner="app_code_und_andere_code")
    assert "app/start.png" not in regeln and "app_code" not in regeln and "- code:" not in regeln
    for form in (["app", "app_code"], ("app", "app_code"), {"app", "app_code"}, frozenset({"app", "app_code"})):
        assert set(video_bild.wurzeln(form)) == {"app"} and video_bild.liste(form) == ["app/start.png"]
        assert set(video_code.wurzeln(form)) == {"app_code"}
        assert video_code.aufloesen(_code_szene("src/eigen.py"), form) == []
    # nur ganze Namen, keine Teile; andere Eintraege in der Liste zaehlen nicht
    assert video_bild.wurzeln(["ap", "pp", 5, None]) == {} and video_code.wurzeln(("app_cod", b"app_code")) == {}
    assert set(video_bild.wurzeln(None)) == {"app", "andere"} and set(video_code.wurzeln(None)) == {"app_code",
                                                                                                     "andere_code"}


def test_pfad_mit_punktpunkt_nichts(ordner):
    nur_app = frozenset({"app"})
    for datei in ("app/../andere/fremd.png", "app/../../bilder/andere/fremd.png", "app/./start.png"):
        assert video_bild.finden(datei, nur_app) is None
    nur_code = frozenset({"app_code"})
    for datei in ("app_code/../andere_code/src/fremd.py", "../andere_code/src/fremd.py", "src/../../andere_code/src/fremd.py"):
        assert isinstance(video_code.zeilen_lesen(datei, 1, 3, nur_code), str)


@pytest.mark.parametrize("modul, variable", [(video_bild, "WERKBANK_BILD_WURZELN"),
                                             (video_code, "WERKBANK_CODE_WURZELN")])
def test_namen_nur_nach_muster(tmp_path, monkeypatch, caplog, modul, variable):
    (tmp_path / "o").mkdir()
    falsch = f"Gross-{modul.__name__[-4:]}"                     # je Modul ein eigener falscher Name
    lang = "x" * 31
    monkeypatch.setenv(variable, f"b_1={tmp_path / 'o'};a={tmp_path / 'o'};{falsch}={tmp_path / 'o'};"
                                 f"{lang}={tmp_path / 'o'};weg={tmp_path / 'fehlt'}")
    with caplog.at_level(logging.WARNING):
        assert modul.namen() == ["a", "b_1"]
        assert modul.namen() == ["a", "b_1"]                     # zweiter Aufruf: keine neue Warnzeile
    warnungen = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert sum(falsch in w for w in warnungen) == 1 and sum("x" * 30 in w for w in warnungen) == 1
    assert not any(lang in w for w in warnungen)               # der Name hoechstens gekuerzt
    assert not any(str(tmp_path) in w or "\\" in w or "/" in w for w in warnungen)   # kein Pfad
    assert set(modul.wurzeln()) == {"a", "b_1", falsch, lang}  # ohne Parameter liest es weiter alle wie heute


def test_texte_bieten_nur_erlaubte_bilder_an(ordner):
    regeln = video_texte._bildregeln(bild_ordner=frozenset({"app"}), code_ordner=frozenset({"app_code"}))
    assert "app/start.png" in regeln and "andere/fremd.png" not in regeln
    assert "Code-Ordner: app_code." in regeln and "andere_code" not in regeln
    leer = video_texte._bildregeln(bild_ordner=frozenset(), code_ordner=frozenset())
    assert "- bildschirm:" not in leer and "- code:" not in leer
    assert leer == video_texte._bildregeln(bild_ordner=frozenset({"gibtsnicht"}), code_ordner=frozenset({"gibtsnicht"}))
    # derselbe Weg ueber den Prompt der Szenen
    gliederung = {"titel": "T", "hook": "H", "stufen": [{"name": "Einstieg", "szenen": [
        {"kurz": f"S{i}", "bildart": "slide", "quellen": []} for i in range(3)]}], "fehlt": []}
    kontext = Kontext([Dokument("Marke.md", "Wir sind eine Marke.", "marke")], [])
    eingabe = {"thema": "Thema", "beschreibung": "Text", "minuten": 4, "zielgruppe": "Teams"}
    szenen = video_texte.szenen_liste(gliederung)
    _, mit = video_texte.szenen_prompt(eingabe, gliederung, szenen, kontext, "Brief", bild_ordner=frozenset({"app"}),
                                       code_ordner=frozenset({"app_code"}))
    assert "\n  app/start.png\n" in mit and "andere/fremd.png" not in mit and "andere_code" not in mit
    _, heute = video_texte.szenen_prompt(eingabe, gliederung, szenen, kontext, "Brief")
    assert "andere/fremd.png" in heute and "andere_code" in heute


def _rendern_ohne_renderer(monkeypatch):
    monkeypatch.setattr(video_rendern, "rendern", lambda k, z, ton=None, zeitlimit_s=900: Path(z).write_bytes(b"x"))
    monkeypatch.setattr(video_rendern, "_lauf", lambda args, *a, **k: (Path(args[-1]).write_bytes(b"x"), 0)[1])
    monkeypatch.setattr(video_rendern, "pruefen", lambda p: {"dauer_s": 9.0})


def _render_szene(datei, **extra):
    from spaces.marketing.claw.tests.slide_hilfen import S
    return {"bild": {"schritte": [S("titel", 0), S("bildschirm", 1, datei=datei)]}, **extra}


def _sprache(tmp_path):
    from spaces.marketing.scripts.slide_muster import stille_sprache
    return stille_sprache(tmp_path / "sprache", (2.0, 2.0, 2.0))


def test_rendern_findet_kein_bild_aus_fremdem_ordner(ordner, monkeypatch, tmp_path):
    _rendern_ohne_renderer(monkeypatch)
    szene = _render_szene("andere/fremd.png", bild_ordner=frozenset({"app"}))
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei"):
        video_rendern.szene_rendern(szene, _sprache(tmp_path), {}, tmp_path / "o1", tmp_path / "z1.mp4")
    assert not (tmp_path / "o1" / "bild2.png").exists()
    # aus dem erlaubten Ordner kopiert es wie heute; ohne Feld (wie heute) auch aus dem anderen
    for i, szene in enumerate([_render_szene("app/start.png", bild_ordner=frozenset({"app"})),
                               _render_szene("andere/fremd.png")], 2):
        with pytest.raises(video_rendern.RenderFehler, match="nicht so lang"):
            video_rendern.szene_rendern(szene, _sprache(tmp_path), {}, tmp_path / f"o{i}", tmp_path / f"z{i}.mp4")
        assert (tmp_path / f"o{i}" / "bild2.png").read_bytes() == PNG
    # leere Menge: kein Bild, auch aus dem erlaubten Ordner nicht
    with pytest.raises(video_rendern.RenderFehler, match="Bilddatei"):
        video_rendern.szene_rendern(_render_szene("app/start.png", bild_ordner=frozenset()), _sprache(tmp_path), {},
                                    tmp_path / "o4", tmp_path / "z4.mp4")


def test_rendern_feld_bild_ordner_lesen():
    assert video_rendern._bild_ordner({}) is None and video_rendern._bild_ordner({"bild_ordner": None}) is None
    assert video_rendern._bild_ordner({"bild_ordner": ["app", 5]}) == frozenset({"app"})
    assert video_rendern._bild_ordner({"bild_ordner": "app"}) == frozenset()          # anderes: keiner (fail-closed)
