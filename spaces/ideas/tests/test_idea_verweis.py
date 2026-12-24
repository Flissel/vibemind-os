"""idea_verweis: Karten "konzept" und "video", die auf ein Ergebnis in einem anderen Dienst zeigen.

Nur erfundene Testdaten (Stadtfest), keine echte Datenbank.
"""
from __future__ import annotations

import datetime
import importlib.util
import json
import uuid
from pathlib import Path

import pytest

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
BUBBLE = "b0b1e001"
PFAD = "knowledge/Marketing/Stadtfest/konzept.html"
AUFTRAG = "abcdef12"
DAMALS = "2026-12-01T09:00:00+00:00"
TEXTE = {"konzept": "HTML-Konzept in Rowboat zu dieser Idee.", "video": "Video-Auftrag der Werkbank zu dieser Idee."}


def kennung_der_karte(art="konzept", kennung=PFAD):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"vibemind:verweis:{BUBBLE}:{art}:{kennung}").hex


KARTE = kennung_der_karte()


def verweis(stand="laeuft", stand_am=DAMALS, **metadata):
    return {"id": KARTE, "node_type": "dokument", "title": "Konzept Stadtfest", "content": TEXTE["konzept"],
            "summary": None, "content_json": None, "linked_idea_id": BUBBLE, "updated_at": "zeit-0",
            "metadata": {"width": 320.0, "height": 220.0, "art": "konzept", "dienst": "rowboat", "kennung": PFAD,
                         "stand": stand, "stand_am": stand_am, **metadata}}


class Datenbank:
    """Haelt Karten wie PostgREST: nur die Spalten aus `select`, jeder Filter gilt, `updated_at` zaehlt hoch."""

    def __init__(self, server, *karten):
        self.server = server
        self.bubbles = [BUBBLE]
        self.karten = {k["id"]: k for k in karten}
        self.rufe = []
        self.vor_dem_schreiben = lambda: None  # was andere zwischen Lesen und Schreiben tun
        self.zeit = 0

    @property
    def geschrieben(self):
        return [(methode, params, body) for methode, params, body in self.rufe if methode != "GET"]

    def aendern(self, karte, **felder):
        self.zeit += 1
        karte.update(felder, updated_at=f"zeit-{self.zeit}")

    def __call__(self, method, path, *, params=None, body=None):
        params = params or {}
        self.rufe.append((method, params, body))
        if path == "ideas":
            assert method == "GET" and params["parent_id"] == "is.null"
            return [{"id": b} for b in self.bubbles if params["id"] == f"eq.{b}"]
        assert path == "canvas_nodes"
        if method != "GET":
            body = json.loads(json.dumps(body))
            self.vor_dem_schreiben()
        if method == "POST":
            if body["id"] in self.karten:
                raise self.server.ToolError("supabase_http_error: status=409")
            karte = self.karten[body["id"]] = {"summary": None, "content_json": None, **body}
            self.aendern(karte)
            return [karte]
        filter_ = {feld: wert for feld, wert in params.items() if feld not in ("select", "limit")}
        assert "id" in filter_
        treffer = [k for k in self.karten.values() if all(
            k.get(feld) is None if wert == "is.null" else wert == f"eq.{k.get(feld)}"
            for feld, wert in filter_.items())]
        if method == "PATCH":
            for karte in treffer:
                self.aendern(karte, **body)
            return treffer
        assert method == "GET"
        return [json.loads(json.dumps({feld: k.get(feld) for feld in params["select"].split(",")})) for k in treffer]


@pytest.fixture
def server():
    spec = importlib.util.spec_from_file_location("spaces_ideas_mcp_server_idea_verweis", SERVER_PATH)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def mit(server, monkeypatch):
    def setzen(*karten):
        db = Datenbank(server, *karten)
        monkeypatch.setattr(server, "_request", db)
        return db
    return setzen


def rufen(server, **argumente):
    return server.call_tool("idea_verweis", {
        "bubble_id": BUBBLE, "art": "konzept", "dienst": "rowboat", "kennung": PFAD, "stand": "laeuft",
        "titel": "Konzept Stadtfest", **argumente})


def quittung(stand, *, angelegt=False, geschrieben=False, karte=KARTE, art="konzept"):
    return {"bubble_id": BUBBLE, "karte": karte, "art": art, "stand": stand,
            "angelegt": angelegt, "geschrieben": geschrieben}


def ist_jetzt(zeit):
    wann = datetime.datetime.fromisoformat(zeit)
    assert wann.utcoffset() == datetime.timedelta(0)
    return abs((datetime.datetime.now(datetime.timezone.utc) - wann).total_seconds()) < 60


# --- Anlegen ---

@pytest.mark.parametrize("art, dienst, kennung, x", [
    ("konzept", "rowboat", PFAD, 720), ("video", "werkbank", AUFTRAG, 1080)])
def test_anlegen(server, mit, art, dienst, kennung, x):
    db = mit()
    antwort = rufen(server, art=art, dienst=dienst, kennung=kennung)
    karten_id = kennung_der_karte(art, kennung)
    assert antwort == quittung("laeuft", angelegt=True, geschrieben=True, karte=karten_id, art=art)
    [(methode, _, karte)] = db.geschrieben
    assert methode == "POST"
    assert ist_jetzt(karte["metadata"].pop("stand_am"))
    assert karte == {
        "id": karten_id, "node_type": "dokument", "title": "Konzept Stadtfest", "content": TEXTE[art],
        "x": x, "y": -300, "linked_idea_id": BUBBLE,
        "metadata": {"width": 320.0, "height": 220.0, "art": art, "dienst": dienst, "kennung": kennung,
                     "stand": "laeuft"}}


def test_anlegen_mit_fassung_und_unbekanntem_stand(server, mit):
    db = mit()
    rufen(server, stand="unbekannt", fassung=2)
    metadata = db.karten[KARTE]["metadata"]
    assert (metadata["stand"], metadata["stand_am"], metadata["fassung"]) == ("unbekannt", None, 2)


def test_anlegen_braucht_die_idee(server, mit):
    db = mit()
    db.bubbles = []
    with pytest.raises(server.ToolError, match="^bubble_not_found$"):
        rufen(server)
    assert db.geschrieben == []


def test_andere_kennung_ist_eine_andere_karte(server, mit):
    db = mit()
    rufen(server)
    rufen(server, kennung="knowledge/Marketing/zweites.html")
    assert len(db.karten) == 2


def test_anlegen_ohne_rueckgabe_ist_ein_fehler(server, mit, monkeypatch):
    db = mit()
    monkeypatch.setattr(server, "_request", lambda method, path, **kw: {"ok": True} if method == "POST"
                        else db(method, path, **kw))
    with pytest.raises(server.ToolError, match="^idea_verweis_not_written$"):
        rufen(server)


def test_karte_entsteht_waehrend_des_anlegens(server, mit):
    db = mit()
    db.vor_dem_schreiben = lambda: db.karten.setdefault(KARTE, verweis("wartet"))
    assert rufen(server, stand="fertig") == quittung("fertig", geschrieben=True)
    assert [methode for methode, _, _ in db.geschrieben] == ["POST", "PATCH"]
    assert db.karten[KARTE]["metadata"]["stand"] == "fertig"


@pytest.mark.parametrize("status", [409, 500])
def test_gescheitertes_anlegen_bleibt_ein_fehler(server, mit, status):
    """409 kommt auch, wenn die Idee inzwischen weg ist (Fremdschluessel)."""
    db = mit()

    def stoeren():
        raise server.ToolError(f"supabase_http_error: status={status}")
    db.vor_dem_schreiben = stoeren
    with pytest.raises(server.ToolError, match=f"^supabase_http_error: status={status}$"):
        rufen(server)


# --- Auffrischen ---

def test_gleicher_aufruf_schreibt_nicht_noch_einmal(server, mit):
    db = mit()
    rufen(server, fassung=1)
    for argumente in ({"fassung": 1}, {}, {"titel": "Anderer Titel"}):
        assert rufen(server, **argumente) == quittung("laeuft")
    assert len(db.geschrieben) == 1


def test_standwechsel_schreibt_nur_metadata(server, mit):
    db = mit(verweis(bewertung={"wert": 80}, width=500.0))
    vorher = json.loads(json.dumps(db.karten[KARTE]))
    kartenstand = server._kartenregeln().kartenstand([vorher], [])
    assert rufen(server, stand="fertig", titel="Anderer Titel") == quittung("fertig", geschrieben=True)
    [(methode, params, body)] = db.geschrieben
    assert (methode, params) == ("PATCH", {"id": f"eq.{KARTE}", "updated_at": "eq.zeit-0"})
    assert set(body) == {"metadata"}
    karte = db.karten[KARTE]
    assert (karte["title"], karte["content"]) == (vorher["title"], vorher["content"])
    assert server._kartenregeln().kartenstand([karte], []) == kartenstand
    assert ist_jetzt(karte["metadata"].pop("stand_am"))
    del vorher["metadata"]["stand_am"]
    assert karte["metadata"] == {**vorher["metadata"], "stand": "fertig"}


def test_neue_fassung_zaehlt_wie_ein_standwechsel(server, mit):
    db = mit(verweis("fertig", fassung=1))
    assert rufen(server, stand="fertig", fassung=2)["geschrieben"] is True
    metadata = db.karten[KARTE]["metadata"]
    assert metadata["fassung"] == 2 and ist_jetzt(metadata["stand_am"])
    rufen(server, stand="laeuft")  # ohne Angabe bleibt die Fassung
    assert db.karten[KARTE]["metadata"]["fassung"] == 2


@pytest.mark.parametrize("alt", [DAMALS, None])
def test_unbekannt_laesst_stand_am(server, mit, alt):
    db = mit(verweis("fertig", stand_am=alt))
    assert rufen(server, stand="unbekannt") == quittung("unbekannt", geschrieben=True)
    assert db.karten[KARTE]["metadata"]["stand"] == "unbekannt"
    assert db.karten[KARTE]["metadata"]["stand_am"] == alt
    rufen(server, stand="fertig")
    assert ist_jetzt(db.karten[KARTE]["metadata"]["stand_am"])


def test_ohne_updated_at_filtert_auf_null(server, mit):
    db = mit({**verweis(), "updated_at": None})
    assert rufen(server, stand="fertig")["geschrieben"] is True
    assert db.geschrieben[0][1]["updated_at"] == "is.null"


# --- Gleichzeitiges Schreiben ---

def test_zwischenzeitliche_aenderung_ueberlebt(server, mit):
    db = mit(verweis())
    karte = db.karten[KARTE]

    def bewerten():
        if "bewertung" not in karte["metadata"]:
            db.aendern(karte, metadata={**karte["metadata"], "bewertung": {"wert": 70}})
    db.vor_dem_schreiben = bewerten
    assert rufen(server, stand="fertig") == quittung("fertig", geschrieben=True)
    assert (karte["metadata"]["stand"], karte["metadata"]["bewertung"]) == ("fertig", {"wert": 70})
    assert len(db.geschrieben) == 2


def test_anderer_schreibt_denselben_stand(server, mit):
    db = mit(verweis())
    karte = db.karten[KARTE]
    db.vor_dem_schreiben = lambda: db.aendern(karte, metadata={**karte["metadata"], "stand": "fertig"})
    assert rufen(server, stand="fertig") == quittung("fertig")
    assert len(db.geschrieben) == 1


def test_staendige_aenderung_ist_ein_konflikt(server, mit):
    db = mit(verweis())
    karte = db.karten[KARTE]
    db.vor_dem_schreiben = lambda: db.aendern(karte)
    with pytest.raises(server.ToolError, match="^idea_verweis_conflict"):
        rufen(server, stand="fertig")
    assert len(db.geschrieben) == 2
    assert karte["metadata"]["stand"] == "laeuft"


def test_karte_verschwindet_waehrenddessen(server, mit):
    db = mit(verweis())
    db.vor_dem_schreiben = db.karten.clear
    with pytest.raises(server.ToolError, match="^idea_verweis_conflict"):
        rufen(server, stand="fertig")
    assert db.karten == {}


@pytest.mark.parametrize("felder", [
    {"node_type": "note"}, {"linked_idea_id": "b0b1e002"}, {"linked_idea_id": None}, {"metadata": None},
    *({"metadata": {"art": art, "stand": "laeuft"}} for art in ("video", "prototyp", "white_paper", ["konzept"])),
])
def test_fremde_karte_unter_der_kennung(server, mit, felder):
    db = mit({**verweis(), **felder})
    with pytest.raises(server.ToolError, match="^idea_verweis_conflict"):
        rufen(server, stand="fertig")
    assert db.geschrieben == []


# --- Pruefung der Angaben ---

@pytest.mark.parametrize("argumente", [
    {"art": "prototyp", "dienst": "entwurf"}, {"art": "folien"}, {"art": ["konzept"]}, {"art": None},
    {"dienst": "werkbank"}, {"art": "video", "kennung": AUFTRAG}, {"dienst": None},
    {"stand": "baut"}, {"stand": ""}, {"stand": ["fertig"]},
    *({"kennung": k} for k in (
        "knowledge/../x.html", "knowledge/a%2e.html", "http://127.0.0.1/x.html", "knowledge/x.md",
        "knowledge//x.html", "knowledge/.x/a.html", "knowledge/.html", "/knowledge/x.html", "x.html",
        "knowledge\\x.html", "Knowledge/x.html", "knowledge/x.html\n", "knowledge/a\x00.html",
        "knowledge/a\u202eb.html", "knowledge/a\u200fb.html", "knowledge/a\u2066b.html", "knowledge/a\ud800.html",
        "knowledge/x.html/", "knowledge/" + "x" * 386 + ".html", "", None, 7,
        *(f"knowledge/a{z}b.html" for z in '\\:*?"<>|%'))),
    *({"art": "video", "dienst": "werkbank", "kennung": k} for k in (
        "ABCDEF12", "abcdef1", "abcdef123", "abcdefg1", "abcdef12\n", PFAD, None)),
    *({"fassung": f} for f in (True, 0, -1, 10_000, 1.0, "1", None)),
    *({"titel": t} for t in ("", " \n", None, 7, "x" * 201)),
    {"bubble_id": "b0b1 e001"}, {"bubble_id": None}, {"adresse": "x"},
])
def test_abgelehnt_ohne_jeden_aufruf(server, mit, argumente):
    db = mit()
    with pytest.raises(server.ToolError, match="^invalid_arguments: "):
        rufen(server, **argumente)
    assert db.rufe == []


@pytest.mark.parametrize("kennung", [
    "knowledge/x.html", "knowledge/Größe & Maß/Idee 1 (neu).v2.html", "knowledge/a..b/x.html",
    "knowledge/" + "x" * 385 + ".html"])
def test_erlaubte_pfade(server, mit, kennung):
    db = mit()
    rufen(server, kennung=kennung)
    [karte] = db.karten.values()
    assert karte["metadata"]["kennung"] == kennung


def test_keine_adresse_auf_der_karte(server, mit):
    db = mit()
    rufen(server, titel="Siehe\n http://127.0.0.1:8181/abc")
    [karte] = db.karten.values()
    assert karte["title"] == "Siehe …"
    alles = json.dumps(karte)
    assert "://" not in alles and "127.0.0.1" not in alles


# --- Andere Werkzeuge und Regeln ---

@pytest.mark.parametrize("art", ["konzept", "video"])
def test_idea_document_ueberschreibt_keine_verweise(server, mit, art):
    db = mit({**verweis(), "metadata": {"art": art}})
    with pytest.raises(server.ToolError, match="^idea_document_conflict$"):
        server.call_tool("idea_document", {"id": KARTE, "bubble_id": BUBBLE, "title": "Neu", "art": "white_paper",
                                           "content": "# Neu"})
    assert db.geschrieben == []


def test_beschreibung_fuer_den_prototyp_laesst_verweise_aus(server, monkeypatch):
    papier = {"id": "a0000004", "node_type": "dokument", "title": "White Paper", "content": "Sponsoren.",
              "metadata": {"art": "white_paper"}}
    text, ausgelassen = server._prototyp_beschreibung("Stadtfest", papier, [papier, verweis()])
    assert (text, ausgelassen) == ("# Stadtfest\n\n## White Paper\n\nSponsoren.", 0)
    monkeypatch.setattr(server, "PROTOTYP_BESCHREIBUNG_ZEICHEN", 45)
    assert server._prototyp_beschreibung("Stadtfest", papier, [papier, verweis()])[1] == 0


def test_verweis_zaehlt_beim_befoerdern_nicht_als_white_paper(server):
    regeln = server._kartenregeln()
    notizen = [{"id": f"a{n}", "node_type": "note", "title": f"Notiz {n}", "metadata": {},
                "content": "Die Druckerei liefert Plakate bis Freitag."} for n in (1, 2)]
    kanten = [{"from_node_id": "a1", "to_node_id": "a2", "edge_type": "related"}]
    assert not regeln.ist_white_paper(verweis())
    assert regeln.sinnpruefung([*notizen, verweis()], kanten, {"score": 70})["gruende"] == ["kein_white_paper"]
    assert server._art(regeln, verweis()) == "dokument"


# --- Anzeige ---

@pytest.mark.parametrize("art, name", [
    ("konzept", "Konzept"), ("video", "Video"), ("prototyp", "Prototyp"),
    ("folien", "Dokument"), ("dokument", "Dokument"), (["konzept"], "Dokument"), (None, "White Paper")])
def test_namen_der_arten(server, art, name):
    karte = {**verweis(), "metadata": {"art": art} if art else {}}
    assert server._card_short(karte)["art"] == name
    assert server._card_read(karte, [], {})["art"] == name


@pytest.mark.parametrize("metadata, umfang", [
    ({"stand": "laeuft"}, "läuft"), ({"stand": "baut"}, "läuft"), ({"stand": "wartet"}, "wartet"),
    ({"stand": "fertig"}, "fertig"), ({"stand": "abgebrochen"}, "abgebrochen"), ({"stand": "fehler"}, "Fehler"),
    ({"stand": "unbekannt"}, "unbekannt"), ({}, "unbekannt"), ({"stand": 3}, "unbekannt"),
    ({"stand": ["fertig"]}, "unbekannt"), ({"stand": "Fertig"}, "unbekannt"),
    ({"stand": "fertig", "fassung": 2}, "fertig · Fassung 2"),
    *(({"stand": "fertig", "fassung": f}, "fertig") for f in (0, True, "2", 2.5, None, -1)),
])
@pytest.mark.parametrize("art", ["konzept", "video", "prototyp"])
def test_umfang_ist_der_stand(server, art, metadata, umfang):
    karte = {**verweis(), "metadata": {"art": art, **metadata}}
    assert server._card_short(karte)["umfang"] == umfang
    assert server._card_read(karte, [], {})["umfang"] == umfang
    assert server._card_short(karte)["zeilen"] == [TEXTE["konzept"]]


def test_nur_dokument_karten_zeigen_einen_stand(server):
    notiz = {**verweis(), "node_type": "note"}
    assert (server._card_short(notiz)["art"], server._card_short(notiz)["umfang"]) == ("Notiz", None)
    papier = {**verweis(), "metadata": {"art": "white_paper", "stand": "fertig"}}
    assert server._card_short(papier)["umfang"] is None


# --- Werkzeugliste ---

def test_werkzeug_ist_beschrieben_und_schreibt_unter_einer_aenderung(server, mit):
    werkzeug = next(t for t in server.TOOLS if t["name"] == "idea_verweis")
    schema = werkzeug["inputSchema"]
    assert schema["required"] == ["bubble_id", "art", "dienst", "kennung", "stand", "titel"]
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {*schema["required"], "fassung", "aenderung_id"}
    assert schema["properties"]["art"]["enum"] == ["konzept", "video"]
    assert tuple(schema["properties"]["stand"]["enum"]) == server.REFERENCE_STATES
    assert server.REFERENCE_KINDS == {"konzept": "rowboat", "video": "werkbank"}
    assert server.SERVER_VERSION == "1.4.0"
    mit()
    assert rufen(server, aenderung_id="plan-1")["angelegt"] is True
