from pathlib import Path
import json
import pytest
from spaces.coding import space_form

GUT = {"id": "notizen", "description": "Notizen anlegen und lesen", "prefixes": ["custom.notizen."],
       "capabilities": [
           {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen",
            "parameter": [{"name": "limit", "typ": "integer", "pflicht": False}]},
           {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
            "parameter": [{"name": "text", "typ": "string", "pflicht": True}]},
           {"name": "custom.notizen.zeigen", "writes": False, "methode": "GET", "pfad": "/api/notizen/{id}",
            "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]}]}


def _cap(**felder) -> dict:
    cap = {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/a"}
    cap.update(felder)
    return cap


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
    ({"capabilities": [_cap(), _cap(pfad="/api/b")]}, "doppelt"),
    ({"capabilities": [_cap(name="custom.notizen.ab"), _cap(name="custom.notizen.bc")]}, "Weg GET /api/a steht doppelt"),
    ({"capabilities": [_cap(name="andere.liste")]}, "beginnt nicht"),
    ({"capabilities": [_cap(writes="nein")]}, "writes"),
    ({"capabilities": [_cap(methode="POST")]}, "lesend"),
    ({"capabilities": [_cap(writes=True)]}, "schreibend"),
    ({"capabilities": [_cap(methode="TRACE")]}, "methode"),
    ({"capabilities": [_cap(methode="get")]}, "methode"),
    ({"capabilities": [_cap(pfad="/health")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/Notizen")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/a.b")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/a/../b")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/a?x=1")]}, "pfad"),
    ({"capabilities": [_cap(pfad="/api/" + "a" * 200)]}, "pfad"),
    ({"capabilities": [_cap(pfad=None)]}, "pfad"),
    ({"capabilities": [_cap(name="custom.notizen.a")]}, "Wort"),
    ({"capabilities": [_cap(name="custom.notizen.A1")]}, "Wort"),
    ({"capabilities": [_cap(name="custom.notizen.1ab")]}, "Wort"),
    ({"capabilities": [_cap(name="custom.notizen." + "a" * 32)]}, "Wort"),
    ({"description": ""}, "Beschreibung")])
def test_vertrag_wird_abgelehnt(aenderung: dict, teil: str) -> None:
    gruende = space_form.vertrag_pruefen({**GUT, **aenderung}, "notizen")
    assert gruende and teil in " ".join(gruende)


@pytest.mark.parametrize("wort", ["ab", "a" + "b" * 30, "liste_2", "a_"])
def test_wort_der_capability_gueltig(wort: str) -> None:
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap(name="custom.notizen." + wort)]}, "notizen") == []


@pytest.mark.parametrize("methode,writes", [("GET", False), ("POST", True), ("PUT", True), ("PATCH", True), ("DELETE", True)])
def test_alle_fuenf_methoden(methode: str, writes: bool) -> None:
    cap = _cap(methode=methode, writes=writes)
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [cap]}, "notizen") == []


def test_pfad_mit_200_zeichen_geht_und_mit_201_nicht() -> None:
    gut = "/api/" + "a" * 195
    assert len(gut) == 200
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap(pfad=gut)]}, "notizen") == []
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap(pfad=gut + "a")]}, "notizen")


def test_alter_weg_wird_mit_einem_klaren_satz_abgelehnt() -> None:
    alt = {"name": "custom.notizen.liste", "writes": False, "weg": "GET /api/notizen"}
    gruende = space_form.vertrag_pruefen({**GUT, "capabilities": [alt]}, "notizen")
    assert len(gruende) == 1 and "methode und pfad statt weg" in gruende[0]


@pytest.mark.parametrize("cap,teil", [
    (_cap(pfad="/api/n/{id}"), "fehlt ein Parameter"),
    (_cap(pfad="/api/n/{id}", parameter=[{"name": "id", "typ": "integer", "pflicht": False}]), "pflicht true"),
    (_cap(pfad="/api/n/{id}", parameter=[{"name": "id", "typ": "boolean", "pflicht": True}]), "string oder integer"),
    (_cap(pfad="/api/n/{id}", parameter=[{"name": "id", "typ": "number", "pflicht": True}]), "string oder integer"),
    (_cap(pfad="/api/n/{id}/m/{id}", parameter=[{"name": "id", "typ": "string", "pflicht": True}]), "mehrfach"),
    (_cap(pfad="/api/n/{Id}", parameter=[{"name": "Id", "typ": "string", "pflicht": True}]), "pfad"),
    (_cap(parameter="x"), "Liste"),
    (_cap(parameter=["x"]), "kein Objekt"),
    (_cap(parameter=[{"name": "Gross", "typ": "string", "pflicht": True}]), "Parametername"),
    (_cap(parameter=[{"name": "a" * 32, "typ": "string", "pflicht": True}]), "Parametername"),
    (_cap(parameter=[{"name": "a", "typ": "string", "pflicht": True}] * 2), "doppelt"),
    (_cap(parameter=[{"name": "a", "typ": "list", "pflicht": True}]), "typ"),
    (_cap(parameter=[{"name": "a", "typ": "string", "pflicht": "ja"}]), "pflicht"),
    (_cap(parameter=[{"name": "a", "typ": "string"}]), "pflicht"),
    (_cap(parameter=[{"name": f"p{i}", "typ": "string", "pflicht": False} for i in range(11)]), "höchstens 10")])
def test_parameter_regeln_werden_verletzt(cap: dict, teil: str) -> None:
    gruende = space_form.vertrag_pruefen({**GUT, "capabilities": [cap]}, "notizen")
    assert gruende and teil in " ".join(gruende)


def test_parameter_sind_optional_und_alle_typen_gehen() -> None:
    typen = [{"name": f"p{i}", "typ": t, "pflicht": i % 2 == 0} for i, t in enumerate(space_form.TYPEN)]
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap()]}, "notizen") == []
    zehn = [{"name": f"p{i}", "typ": "string", "pflicht": False} for i in range(10)]
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap(parameter=zehn)]}, "notizen") == []
    assert space_form.vertrag_pruefen({**GUT, "capabilities": [_cap(parameter=typen)]}, "notizen") == []


def test_gleicher_pfad_mit_anderer_methode_ist_erlaubt() -> None:
    caps = [_cap(), _cap(name="custom.notizen.neu", writes=True, methode="POST"),
            _cap(name="custom.notizen.weg", writes=True, methode="DELETE")]
    assert space_form.vertrag_pruefen({**GUT, "capabilities": caps}, "notizen") == []


def test_normalisiert_hat_nur_die_erlaubten_felder() -> None:
    gut = {**GUT, "capabilities": [_cap(extra="x", parameter=[{"name": "a", "typ": "string", "pflicht": True, "z": 1}])]}
    assert space_form.faehigkeiten_normalisiert(gut) == [
        {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/a",
         "parameter": [{"name": "a", "typ": "string", "pflicht": True}]}]
    assert space_form.faehigkeiten_normalisiert({**GUT, "capabilities": [_cap()]})[0]["parameter"] == []


@pytest.mark.parametrize("daten", [None, [], "text", 7])
def test_vertrag_der_kein_objekt_ist(daten) -> None:
    assert space_form.vertrag_pruefen(daten, "notizen") == ["Der Vertrag ist kein JSON-Objekt"]


def test_mehr_als_30_capabilities_sind_zu_viele() -> None:
    viele = [{"name": f"custom.notizen.c{i}", "writes": False, "methode": "GET", "pfad": f"/api/c{i}"} for i in range(31)]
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
