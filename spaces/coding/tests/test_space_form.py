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


HINTERGRUND = "<style>body{background:#0b1020}</style>"


def _seite(tmp_path: Path, html: str, server: str = "listen(port, process.env.HOST || '127.0.0.1')") -> Path:
    (tmp_path / "public").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "public" / "index.html").write_text(html, encoding="utf-8")
    (tmp_path / "src" / "server.js").write_text(server, encoding="utf-8")
    return tmp_path


def test_unlesbare_datei_wird_ein_grund_und_wirft_nicht(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _seite(tmp_path, "<title>Notizen</title>" + HINTERGRUND)
    (tmp_path / "public" / "app.js").write_text("var a = 1;", encoding="utf-8")
    echt = Path.read_text

    def lesen(self: Path, *args, **kwargs) -> str:
        if self.name == "app.js":
            raise OSError("gesperrt")
        return echt(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", lesen)
    assert space_form.seite_pruefen(tmp_path) == ["public/app.js ist nicht lesbar"]


def test_gute_seite(tmp_path: Path) -> None:
    assert space_form.seite_pruefen(_seite(tmp_path, "<html><head><title>Notizen</title>" + HINTERGRUND
                                           + "</head></html>")) == []


HG_GRUND = "Die Seite setzt keinen deckenden Hintergrund auf html oder body"


def _hg(tmp_path: Path, css: str, kopf: str = "<html>", body: str = "<body>") -> list:
    tmp_path.mkdir(parents=True, exist_ok=True)
    html = f"{kopf}<head><title>N</title><style>{css}</style></head>{body}</body></html>"
    return [g for g in space_form.seite_pruefen(_seite(tmp_path, html)) if "Hintergrund" in g]


def test_seite_hintergrund_deckend_gruen(tmp_path: Path) -> None:
    for i, css in enumerate(["body { background: #0b1020; }", "html, body { background-color: rgb(10, 16, 32); }",
                             "html,body{background:navy}", "body{background-color:rgba(1,2,3,1)}",
                             "body{background:#0b1020ff}", "body{background:hsl(220 40% 10%)}",
                             "body { color: white; background: linear-gradient(#000,#111) #0b1020; }",
                             "body{background-image:linear-gradient(#000,#111);background-color:#001}",
                             ":root{--bg:#0b1020} body{background:var(--bg)}",
                             "body{background:url(x) #000}", "body{background-color:rebeccapurple}",
                             "body{background:url(data:image/png;base64,AAA) #012}",
                             "body{background:#fff;background:#000}",
                             "body{background:-moz-linear-gradient(red,transparent) #000}"]):
        assert _hg(tmp_path / str(i), css) == [], css
    assert _hg(tmp_path / "attr", "", body='<body style="background: #123">') == []
    assert _hg(tmp_path / "attr2", "", kopf='<html style="background-color:black">') == []
    assert _hg(tmp_path / "kommentar", "/* body{background:#000} */ body{background:#012}") == []


def test_seite_ohne_hintergrund_rot(tmp_path: Path) -> None:
    gruende = space_form.seite_pruefen(_seite(tmp_path, "<html><head><title>N</title></head><body></body></html>"))
    assert len(gruende) == 1 and gruende[0].startswith(HG_GRUND) and "CSS-Farbname" in gruende[0]
    assert _hg(tmp_path / "a", "body.x { background: #000 } .body { background: #000 } div{background:#000}") != []
    assert _hg(tmp_path / "b", "/* body{background:#000} */ p{color:red}") != []


@pytest.mark.parametrize("css", [
    "body { background: transparent; }", "body{background-color:inherit}", "body{background:initial}",
    "body{background:unset}", "body{background:currentColor}", "body{background:none}",
    "body{background:#0000}", "body{background:#12345680}", "body{background:hsla(0,0%,0%,0.5)}",
    "body{background:var(--x)}", ":root{--x:rgba(0,0,0,.5)} body{background:var(--x)}"])
def test_seite_hintergrund_transparent_rot(tmp_path: Path, css: str) -> None:
    assert _hg(tmp_path, css) != []


@pytest.mark.parametrize("css", [
    "body { background: rgba(0, 0, 0, 0.5); }", "html{background-color:rgba(0,0,0,.5)}",
    "body{background:rgb(0 0 0 / 50%)}"])
def test_seite_hintergrund_rgba_halb_rot(tmp_path: Path, css: str) -> None:
    assert _hg(tmp_path, css) != []


@pytest.mark.parametrize("css", [
    "body { background: linear-gradient(#000, #111); }", "body{background-image:linear-gradient(#000,#111)}",
    "body{background:radial-gradient(circle,#000,#111)}"])
def test_seite_nur_verlauf_rot(tmp_path: Path, css: str) -> None:
    assert _hg(tmp_path, css) != []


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


# --- Agenten-Datei ---------------------------------------------------------------------------------------

def _agent(**aenderung) -> dict:
    """Eine gueltige Agenten-Datei zum Vertrag GUT (Werkzeuge liste, anlegen, zeigen)."""
    daten = {
        "name": "Notizen", "auftrag": "Hilft beim Anlegen und Lesen von Notizen.",
        "werkzeuge": ["liste", "anlegen", "zeigen"],
        "beispielsaetze": {w: [f"{w} Satz {i}" for i in range(5)] for w in ("liste", "anlegen", "zeigen")},
        "gegenbeispiele": [f"Gegen {i}" for i in range(5)],
        "prueffaelle": [{"satz": f"Pruefe {w} {i}", "werkzeug": w}
                        for w in ("liste", "anlegen", "zeigen") for i in range(2)]}
    daten.update(aenderung)
    return daten


def _gruende(daten) -> str:
    return " ".join(space_form.agent_pruefen(daten, GUT))


def test_agent_pruefen_gueltig_leer() -> None:
    assert space_form.agent_pruefen(_agent(), GUT) == []
    assert space_form.AGENT_DATEI == "space.agent.json" and space_form.MCP_WEG == "/mcp"


@pytest.mark.parametrize("daten", [[], "x", None, 3])
def test_agent_pruefen_kein_objekt(daten) -> None:
    assert space_form.agent_pruefen(daten, GUT) == ["Die Agenten-Datei ist kein JSON-Objekt"]


def test_agent_pruefen_werkzeuge_muessen_vertrag_gleichen() -> None:
    fehlt = _agent(werkzeuge=["liste", "anlegen"])
    gruende = space_form.agent_pruefen(fehlt, GUT)
    assert len([g for g in gruende if "zeigen" in g]) == 1 and "fehlt" in " ".join(gruende)
    fremd = _agent(werkzeuge=["liste", "anlegen", "zeigen", "loeschen"])
    gruende = space_form.agent_pruefen(fremd, GUT)
    assert len([g for g in gruende if "loeschen" in g]) >= 1
    assert space_form.agent_pruefen(_agent(werkzeuge="liste"), GUT)
    assert "doppelt" in _gruende(_agent(werkzeuge=["liste", "liste", "anlegen", "zeigen"]))


def test_agent_pruefen_mindestzahlen() -> None:
    beispiele = _agent()["beispielsaetze"]
    beispiele["liste"] = beispiele["liste"][:4]
    gruende = space_form.agent_pruefen(_agent(beispielsaetze=beispiele), GUT)
    assert len(gruende) == 1 and "liste" in gruende[0] and "5" in gruende[0]
    gruende = space_form.agent_pruefen(_agent(gegenbeispiele=["a", "b", "c", "d"]), GUT)
    assert len(gruende) == 1 and "Gegenbeispiele" in gruende[0] and "5" in gruende[0]
    faelle = [f for f in _agent()["prueffaelle"] if f != {"satz": "Pruefe anlegen 1", "werkzeug": "anlegen"}]
    gruende = space_form.agent_pruefen(_agent(prueffaelle=faelle), GUT)
    assert len(gruende) == 1 and "anlegen" in gruende[0] and "2" in gruende[0]


def test_agent_pruefen_prueffall_nicht_gleich_beispielsatz() -> None:
    faelle = _agent()["prueffaelle"]
    faelle[0] = {"satz": "  LISTE satz 0 ", "werkzeug": "liste"}
    gruende = space_form.agent_pruefen(_agent(prueffaelle=faelle), GUT)
    assert len(gruende) == 1 and "Beispielsatz" in gruende[0]
    faelle[0] = {"satz": "Pruefe liste 0", "werkzeug": "unbekannt"}
    assert "unbekannt" in _gruende(_agent(prueffaelle=faelle))


def test_agent_pruefen_gegenbeispiel_gleich_beispielsatz_rot() -> None:
    gegen = [" Anlegen SATZ 1"] + [f"Gegen {i}" for i in range(4)]
    gruende = space_form.agent_pruefen(_agent(gegenbeispiele=gegen), GUT)
    assert len(gruende) == 1 and "Gegenbeispiel" in gruende[0] and "Beispielsatz" in gruende[0]


def test_agent_pruefen_grenzen() -> None:
    beispiele = _agent()["beispielsaetze"]
    beispiele["liste"][0] = "x" * 201
    assert "200" in _gruende(_agent(beispielsaetze=beispiele))
    beispiele["liste"][0] = "x" * 200
    assert space_form.agent_pruefen(_agent(beispielsaetze=beispiele), GUT) == []
    viele = _agent()["beispielsaetze"]
    viele["liste"] = [f"s{i}" for i in range(21)]
    assert "20" in _gruende(_agent(beispielsaetze=viele))
    assert "40" in _gruende(_agent(name="n" * 41))
    assert space_form.agent_pruefen(_agent(name="n" * 40), GUT) == []
    assert "400" in _gruende(_agent(auftrag="a" * 401))
    assert space_form.agent_pruefen(_agent(auftrag="a" * 400), GUT) == []
    kaputt = _agent()["beispielsaetze"]
    kaputt["liste"][0] = 7
    assert space_form.agent_pruefen(_agent(beispielsaetze=kaputt), GUT)
    assert space_form.agent_pruefen(_agent(gegenbeispiele=[1, 2, 3, 4, 5]), GUT)
    assert space_form.agent_pruefen(_agent(prueffaelle=[{"satz": 1, "werkzeug": "liste"}]), GUT)
    assert space_form.agent_pruefen(_agent(name=""), GUT) and space_form.agent_pruefen(_agent(auftrag=3), GUT)


def test_agent_pruefen_beispielsaetze_schluessel() -> None:
    beispiele = _agent()["beispielsaetze"]
    beispiele["fremd"] = ["a"] * 5
    assert "fremd" in _gruende(_agent(beispielsaetze=beispiele))
    del beispiele["fremd"], beispiele["zeigen"]
    assert "zeigen" in _gruende(_agent(beispielsaetze=beispiele))
    assert space_form.agent_pruefen(_agent(beispielsaetze=[]), GUT)


def test_werkzeuge_aus_vertrag() -> None:
    liste = space_form.werkzeuge(GUT)
    assert [w["name"] for w in liste] == ["liste", "anlegen", "zeigen"]
    assert [w["schreibt"] for w in liste] == [False, True, False]
    assert liste[2]["methode"] == "GET" and liste[2]["pfad"] == "/api/notizen/{id}"
    assert liste[0]["parameter"] == [{"name": "limit", "typ": "integer", "pflicht": False}]
    assert isinstance(liste[0]["beschreibung"], str)


def test_agent_vorschau_name_auftrag_werkzeuge_mit_beschreibung() -> None:
    assert space_form.agent_vorschau(_agent(), GUT) == {
        "name": "Notizen", "auftrag": "Hilft beim Anlegen und Lesen von Notizen.",
        "werkzeuge": [{"name": "liste", "schreibt": False, "beschreibung": "GET /api/notizen"},
                      {"name": "anlegen", "schreibt": True, "beschreibung": "POST /api/notizen"},
                      {"name": "zeigen", "schreibt": False, "beschreibung": "GET /api/notizen/{id}"}]}
    mit = json.loads(json.dumps(GUT))
    mit["capabilities"][1]["description"] = "Legt eine neue Notiz an."
    assert space_form.agent_vorschau(_agent(), mit)["werkzeuge"][1]["beschreibung"] == "Legt eine neue Notiz an."


def test_agent_lesen_fehlt_und_kaputt(tmp_path: Path) -> None:
    assert space_form.agent_lesen(tmp_path) == (None, ["space.agent.json fehlt"])
    (tmp_path / "space.agent.json").write_text("{nein", encoding="utf-8")
    assert space_form.agent_lesen(tmp_path) == (None, ["space.agent.json ist kein gültiges JSON"])
    (tmp_path / "space.agent.json").write_text("[1]", encoding="utf-8")
    assert space_form.agent_lesen(tmp_path)[0] is None
    (tmp_path / "space.agent.json").write_text(json.dumps(_agent()), encoding="utf-8")
    assert space_form.agent_lesen(tmp_path) == (_agent(), [])


def test_agent_fingerabdruck(tmp_path: Path) -> None:
    import hashlib
    assert space_form.agent_fingerabdruck(tmp_path) is None
    (tmp_path / "space.vertrag.json").write_bytes(b'{"v": 1}')
    assert space_form.agent_fingerabdruck(tmp_path) is None          # ohne Agenten-Datei nie ein Fingerabdruck
    (tmp_path / "space.vertrag.json").unlink()
    (tmp_path / "space.agent.json").write_bytes(b'{"a": 1}')
    assert space_form.agent_fingerabdruck(tmp_path) == hashlib.sha256(b'{"a": 1}').hexdigest()


def test_agent_fingerabdruck_deckt_den_vertrag_mit_ab(tmp_path: Path) -> None:
    # "(schreibt)" und die Beschreibungen der Werkzeuge kommen aus dem Vertrag: er gehoert zur Bestaetigung.
    (tmp_path / "space.agent.json").write_bytes(b'{"a": 1}')
    nur_agent = space_form.agent_fingerabdruck(tmp_path)
    (tmp_path / "space.vertrag.json").write_bytes(b'{"v": 1}')
    mit_vertrag = space_form.agent_fingerabdruck(tmp_path)
    assert isinstance(mit_vertrag, str) and len(mit_vertrag) == 64 and mit_vertrag != nur_agent
    assert space_form.agent_fingerabdruck(tmp_path) == mit_vertrag     # gleich bleibt gleich
    (tmp_path / "space.vertrag.json").write_bytes(b'{"v": 2}')
    assert space_form.agent_fingerabdruck(tmp_path) not in (mit_vertrag, nur_agent)
    # Die Grenze zwischen den Dateien zaehlt: Bytes vom Agenten in den Vertrag schieben aendert den Abdruck
    (tmp_path / "space.agent.json").write_bytes(b'{"a": 1}{')
    (tmp_path / "space.vertrag.json").write_bytes(b'"v": 2}')
    verschoben = space_form.agent_fingerabdruck(tmp_path)
    (tmp_path / "space.agent.json").write_bytes(b'{"a": 1}')
    (tmp_path / "space.vertrag.json").write_bytes(b'{"v": 2}')
    assert verschoben != space_form.agent_fingerabdruck(tmp_path)


@pytest.mark.parametrize("css", [
    "body{background:linear-gradient(135deg,color-mix(in srgb,var(--a) 50%,black),#000)}",
    "body{background:url(data:image/png;base64,AAA)}", "body{background:revert-layer}", "body{background:foo}",
    "body{background-color:color-mix(in srgb,red,blue)}", "body{background:#000;background:transparent}",
    "body{background:url(x) no-repeat}", "body{background:#12}"])
def test_seite_hintergrund_kein_falsches_gruen(tmp_path: Path, css: str) -> None:
    assert _hg(tmp_path, css) != []


def test_seite_lange_stile_ohne_klammern_sind_schnell(tmp_path: Path) -> None:
    import time
    css = "a " * 100_000
    start = time.monotonic()
    assert _hg(tmp_path, css) != []
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("css", [
    "body{background:-webkit-linear-gradient(red,transparent)}",
    "body{background:-webkit-image-set(url(a.png) 1x)}", "body{background:-foo-bar(red)}"])
def test_seite_hintergrund_herstellerfunktion_rot(tmp_path: Path, css: str) -> None:
    assert _hg(tmp_path, css) != []


def test_seite_viele_bindestriche_sind_schnell(tmp_path: Path) -> None:
    import time
    start = time.monotonic()
    assert _hg(tmp_path, "-" * 200_000) != []
    assert time.monotonic() - start < 2
