from pathlib import Path
import json
import pytest
from spaces.coding import space_form

GUT = {"id": "notizen", "description": "Notizen anlegen und lesen", "prefixes": ["custom.notizen."],
       "capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /api/notizen"},
                        {"name": "custom.notizen.anlegen", "writes": True, "weg": "POST /api/notizen"},
                        {"name": "custom.notizen.zeigen", "writes": False, "weg": "GET /api/notizen/{id}"}]}


@pytest.mark.parametrize("titel,erwartet", [
    ("Notizen", "notizen"), ("Meine Übersicht 2", "meine_uebersicht_2"), ("3D Druck", "s_3d_druck"),
    ("!!!", "s_space"), ("Ä", "ae_space"), ("x" * 80, "x" * 31)])
def test_kennung_ist_immer_gueltig(titel: str, erwartet: str) -> None:
    assert space_form.kennung(titel) == erwartet
    assert space_form.KENNUNG.fullmatch(space_form.kennung(titel))


def test_strenge_muster_ohne_anker_und_ohne_zeilenumbruch() -> None:
    assert space_form.KENNUNG_STRENG.fullmatch("notizen") and space_form.MARKE_STRENG.fullmatch("v12")
    for falsch in ("notizen\n", "Notizen", "no", "1notizen", "n" * 32):
        assert space_form.KENNUNG_STRENG.fullmatch(falsch) is None, falsch
    for falsch in ("v1\n", "v12345", "latest", "V1"):
        assert space_form.MARKE_STRENG.fullmatch(falsch) is None, falsch
    assert not space_form.KENNUNG_STRENG.pattern.startswith("^") and not space_form.MARKE_STRENG.pattern.endswith("$")


def test_guter_vertrag_ist_gueltig() -> None:
    assert space_form.vertrag_pruefen(GUT, "notizen") == []
    assert space_form.lesende_wege(GUT) == ["/api/notizen"]  # der Weg mit {id} wird nicht aufgerufen


@pytest.mark.parametrize("aenderung,teil", [
    ({"id": "andere"}, "Kennung"),
    ({"prefixes": ["custom.notizen.", "x."]}, "genau einen Prefix"),
    ({"prefixes": ["notizen."]}, "custom.notizen."),
    ({"capabilities": []}, "mindestens eine"),
    ({"capabilities": [{"name": "custom.notizen.a", "writes": False, "weg": "GET /api/a"}] * 2}, "doppelt"),
    ({"capabilities": [{"name": "custom.notizen.a", "writes": False, "weg": "GET /api/a"},
                       {"name": "custom.notizen.b", "writes": False, "weg": "GET /api/a"}]}, "Weg GET /api/a steht doppelt"),
    ({"capabilities": [{"name": "andere.liste", "writes": False, "weg": "GET /api/a"}]}, "beginnt nicht"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": "nein", "weg": "GET /api/a"}]}, "writes"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "POST /api/a"}]}, "lesend"),
    ({"capabilities": [{"name": "custom.notizen.neu", "writes": True, "weg": "GET /api/a"}]}, "schreibend"),
    ({"capabilities": [{"name": "custom.notizen.liste", "writes": False, "weg": "GET /health"}]}, "Weg"),
    ({"description": ""}, "Beschreibung")])
def test_vertrag_wird_abgelehnt(aenderung: dict, teil: str) -> None:
    gruende = space_form.vertrag_pruefen({**GUT, **aenderung}, "notizen")
    assert gruende and teil in " ".join(gruende)


@pytest.mark.parametrize("daten", [None, [], "text", 7])
def test_vertrag_der_kein_objekt_ist(daten) -> None:
    assert space_form.vertrag_pruefen(daten, "notizen") == ["Der Vertrag ist kein JSON-Objekt"]


def test_mehr_als_30_capabilities_sind_zu_viele() -> None:
    viele = [{"name": f"custom.notizen.c{i}", "writes": False, "weg": f"GET /api/c{i}"} for i in range(31)]
    assert "höchstens 30" in " ".join(space_form.vertrag_pruefen({**GUT, "capabilities": viele}, "notizen"))


def test_vertrag_lesen_fehlt_kaputt_und_gut(tmp_path: Path) -> None:
    assert space_form.vertrag_lesen(tmp_path) == (None, ["Die Datei space.vertrag.json fehlt"])
    (tmp_path / "space.vertrag.json").write_text("{kaputt", encoding="utf-8")
    assert space_form.vertrag_lesen(tmp_path) == (None, ["space.vertrag.json ist kein gültiges JSON"])
    (tmp_path / "space.vertrag.json").write_text("[]", encoding="utf-8")
    assert space_form.vertrag_lesen(tmp_path) == (None, ["Der Vertrag ist kein JSON-Objekt"])
    (tmp_path / "space.vertrag.json").write_text(json.dumps(GUT), encoding="utf-8")
    assert space_form.vertrag_lesen(tmp_path) == (GUT, [])


def _seite(tmp_path: Path, html: str, server: str = "listen(port, process.env.HOST || '127.0.0.1')") -> Path:
    (tmp_path / "public").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "public" / "index.html").write_text(html, encoding="utf-8")
    (tmp_path / "src" / "server.js").write_text(server, encoding="utf-8")
    return tmp_path


def test_unlesbare_datei_wird_ein_grund_und_wirft_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _seite(tmp_path, "<title>Notizen</title>")
    (tmp_path / "public" / "app.js").write_text("var a = 1;", encoding="utf-8")
    echt = Path.read_text

    def lesen(self: Path, *args, **kwargs) -> str:
        if self.name == "app.js":
            raise OSError("gesperrt")
        return echt(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", lesen)
    assert space_form.seite_pruefen(tmp_path) == ["public/app.js ist nicht lesbar"]


def test_gute_seite(tmp_path: Path) -> None:
    assert space_form.seite_pruefen(_seite(tmp_path, "<html><head><title>Notizen</title></head></html>")) == []


@pytest.mark.parametrize("html,teil", [
    ("<html><head><title>  </title></head></html>", "Titel"),
    ("<html><head></head></html>", "Titel"),
    ("<title>N</title><script src=\"https://beispiel.invalid/x.js\"></script>", "fremde Adresse"),
    ("<title>N</title><link href='//beispiel.invalid/x.css'>", "fremde Adresse"),
    ("<title>N</title><script>fetch('http://beispiel.invalid/api')</script>", "fremde Adresse")])
def test_seite_wird_abgelehnt(tmp_path: Path, html: str, teil: str) -> None:
    gruende = space_form.seite_pruefen(_seite(tmp_path, html))
    assert gruende and teil in " ".join(gruende) and "public/index.html" in " ".join(gruende)


def test_seite_fehlt_und_server_ohne_host(tmp_path: Path) -> None:
    assert "public/index.html fehlt" in " ".join(space_form.seite_pruefen(tmp_path))
    gruende = space_form.seite_pruefen(_seite(tmp_path, "<title>N</title>", server="listen(port, '127.0.0.1')"))
    assert "process.env.HOST" in " ".join(gruende)
