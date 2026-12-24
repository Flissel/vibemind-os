"""idea_prototyp: bestellt beim Entwurfsdienst und haelt eine Karte je Idee aktuell.

Nur erfundene Testdaten (Stadtfest). Datenbank und Entwurfsdienst sind Attrappen; ein Test geht den
ganzen Weg ueber den echten Dienst mit einem Platzhalter des Entwurfswerkzeugs, auf freien Ports.
"""
from __future__ import annotations

import datetime
import http.client
import importlib.util
import json
import re
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SERVER_PATH = Path(__file__).resolve().parents[1] / "mcp_server.py"
BUBBLE = "b0b1e001"
KARTE = uuid.uuid5(uuid.NAMESPACE_URL, "vibemind:prototyp:" + BUBBLE).hex
SCHLUESSEL = "probe-schluessel-stadtfest"
EINS, ZWEI = "abcdefgh12345678", "zyxwvuts87654321"
PAPIERTEXT = "Das Stadtfest braucht einen Bühnenplan und Sponsoren."
SATZ = "Klickbarer Entwurf, beim Entwurfsdienst bestellt aus dem White Paper und den Karten dieser Idee."
KARTENTEXT = f"Prototyp zu „Stadtfest“\n{SATZ}"
ALTER_TEXT = "Von Hand geändert"
KENNT_NICHT = "Der Entwurfsdienst kennt diesen Auftrag nicht mehr"
UNBEKANNT = "entwurfsdienst_unbekannter_auftrag"
GRENZE = 300_000
DAMALS = "2026-11-24T08:00:00+00:00"


def _karte(kennung, titel, inhalt, *, node_type="note", metadata=None, am="2026-11-20T10:00:00+00:00", **mehr):
    return {"id": kennung, "node_type": node_type, "title": titel, "content": inhalt, "summary": None,
            "content_json": None, "metadata": metadata or {}, "updated_at": am, "linked_idea_id": BUBBLE, **mehr}


def papier(text=PAPIERTEXT, kennung="a0000004", am="2026-11-22T08:30:00+00:00"):
    return _karte(kennung, "White Paper", text, node_type="dokument", metadata={"art": "white_paper"}, am=am)


def notizen():
    return [_karte("a0000001", "Sponsoren", "", metadata={"gruppen_kopf": True}),
            _karte("a0000002", "Druckerei", "Die Druckerei liefert Plakate bis Freitag."),
            _karte("a0000003", "Bühnenplan", "", content_json={"type": "swot", "text": "Samstag steht fest."})]


def prototyp(stand="wartet", auftrag=EINS, **metadata):
    return _karte(KARTE, "Prototyp: Stadtfest", KARTENTEXT, node_type="dokument",
                  metadata={"width": 320.0, "height": 220.0, "art": "prototyp", "auftrag": auftrag, "stand": stand,
                            "ohne_markenaussehen": False, "fehler": "", "stand_am": DAMALS, "fassung": 0, **metadata})


def ist_jetzt(zeit):
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", zeit)  # UTC, auf die Sekunde
    wann = datetime.datetime.fromisoformat(zeit)
    return abs((datetime.datetime.now(datetime.timezone.utc) - wann).total_seconds()) < 60


class Datenbank:
    """Haelt Karten wie PostgREST: nur die Spalten aus `select`, Filter auf Kennung, Bubble und `updated_at`.

    Jede Aenderung einer Karte, auch eine des Tests, setzt `updated_at` neu, wie der Ausloeser der Datenbank.
    """

    def __init__(self, *karten, titel="Stadtfest"):
        self.bubble = {"id": BUBBLE, "title": titel, "metadata": {}}
        self.karten = {k["id"]: k for k in karten}
        self.geschrieben = []  # was wirklich in der Datenbank ankam
        self.stoerung = None  # wird statt des Schreibens gerufen
        self.zeit = 0
        self.bekannt = {}
        self.ausloeser()

    def ausloeser(self):
        for kennung, karte in self.karten.items():
            inhalt = json.dumps({feld: wert for feld, wert in karte.items() if feld != "updated_at"})
            if self.bekannt.setdefault(kennung, inhalt) != inhalt:
                self.zeit += 1
                karte["updated_at"], self.bekannt[kennung] = f"zeit-{self.zeit}", inhalt

    def __call__(self, method, path, *, params=None, body=None):
        params = params or {}
        if path == "ideas":
            assert method == "GET" and params["parent_id"] == "is.null"
            return [self.bubble] if self.bubble and params["id"] == f"eq.{BUBBLE}" else []
        assert path == "canvas_nodes"
        if method != "GET":
            json.dumps(body, ensure_ascii=False).encode("utf-8")  # so schickt es der Server
            if self.stoerung is not None:
                return self.stoerung(method, params, body)
        return self.ausfuehren(method, params, body)

    def ausfuehren(self, method, params, body):
        self.ausloeser()
        if method == "POST":
            self.geschrieben.append((method, body))
            self.karten[body["id"]] = {"summary": None, "content_json": None, "updated_at": "2026-12-01", **body}
            return [self.karten[body["id"]]]
        treffer = [k for k in self.karten.values()
                   if params.get("id") in (None, f"eq.{k['id']}")
                   and params.get("linked_idea_id") in (None, f"eq.{k['linked_idea_id']}")
                   and params.get("updated_at") in (None, f"eq.{k['updated_at']}")]
        if method == "PATCH":
            self.geschrieben += [(method, body) for _ in treffer]
            for karte in treffer:
                karte.update(json.loads(json.dumps(body)))
            self.ausloeser()
            return treffer
        assert method == "GET"
        return [json.loads(json.dumps({feld: k.get(feld) for feld in params["select"].split(",")})) for k in treffer]


class Entwurf:
    """Attrappe von `_entwurf`: antwortet je Weg mit dem, was der Test vorgibt; Ausnahmen werden geworfen."""

    def __init__(self):
        self.rufe = []
        self.bestellt = {"auftrag": EINS, "stand": "wartet", "schon_bestellt": False}
        self.gezeigt = {}
        self.abbruch = {"auftrag": EINS, "stand": "abgebrochen"}
        self.waehrenddessen = lambda: None  # was andere tun, solange der Dienst antwortet

    def stand(self, stand, auftrag=EINS, **mehr):
        self.gezeigt = {"auftrag": auftrag, "titel": "Stadtfest", "stand": stand, "fassung": 0, "dauer_s": 1,
                        "fehler": "", "ohne_markenaussehen": False, "vermerke": [], **mehr}

    def __call__(self, method, path, body=None):
        self.rufe.append((method, path, body))
        self.waehrenddessen()
        if path == "/auftraege":
            antwort = self.bestellt
        else:
            antwort = self.abbruch if path.endswith("/abbrechen") else self.gezeigt
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    @property
    def wege(self):
        return [(method, path) for method, path, _ in self.rufe]


BESTELLT = ("POST", "/auftraege")
ABGEBROCHEN = ("POST", f"/auftraege/{EINS}/abbrechen")


def gezeigt(auftrag=EINS):
    return "GET", f"/auftraege/{auftrag}"


@pytest.fixture
def server():
    spec = importlib.util.spec_from_file_location("spaces_ideas_mcp_server_idea_prototyp", SERVER_PATH)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def entwurf(server, monkeypatch):
    attrappe = Entwurf()
    monkeypatch.setattr(server, "_entwurf", attrappe)
    return attrappe


@pytest.fixture
def mit(server, monkeypatch):
    def setzen(*karten, **mehr):
        db = Datenbank(*karten, **mehr)
        monkeypatch.setattr(server, "_request", db)
        return db
    return setzen


AENDERUNG = "ideen_1795000000000"
BELEG_SCHLUESSEL = "testschluessel-stadtfest"


@pytest.fixture(autouse=True)
def beleg_schluessel(monkeypatch):
    monkeypatch.delenv("VIBEMIND_RUECKWEG_SECRET_FILE", raising=False)
    monkeypatch.setenv("VIBEMIND_RUECKWEG_SECRET", BELEG_SCHLUESSEL)


def belegt(server, aenderung_id=AENDERUNG, **argumente):
    """Die Argumente, wie das Gehirn sie schickt: mit Kennung der Aenderung und Herkunftsbeleg."""
    argumente = {"bubble_id": BUBBLE, **argumente}
    beleg = server._kartenregeln().beleg_bauen(BELEG_SCHLUESSEL, "idea_prototyp", argumente, aenderung_id,
                                               int(time.time()) + 120)
    return {**argumente, "aenderung_id": aenderung_id, "beleg": beleg}


def rufen(server, **argumente):
    return server.call_tool("idea_prototyp", belegt(server, **argumente))


# --- Herkunft: bestellt wird nur mit dem Beleg des Gehirns ---

@pytest.mark.parametrize("aendern, grund", [
    (lambda a: a.pop("beleg"), "beleg_fehlt"),
    (lambda a: a.update(beleg="v1.kaputt"), "beleg_form"),
    (lambda a: a.update(marke="stadtfest"), "beleg_falsch"),          # nach dem Beleg geaendert
    (lambda a: a.update(bubble_id="b0b1e002"), "beleg_falsch"),
    (lambda a: a.update(aenderung_id="ideen_1795000000001"), "beleg_falsch"),
])
def test_ohne_gueltigen_beleg_wird_weder_gelesen_noch_bestellt(server, entwurf, mit, monkeypatch, aendern, grund):
    mit(papier())
    monkeypatch.setattr(server, "_request", lambda *a, **k: pytest.fail("gelesen"))
    argumente = belegt(server)
    aendern(argumente)
    with pytest.raises(server.ToolError, match=f"^herkunft_unbelegt: {grund}$"):
        server.call_tool("idea_prototyp", argumente)
    assert entwurf.rufe == []


def test_ohne_schluessel_auf_dem_ideen_dienst_wird_nicht_bestellt(server, entwurf, mit, monkeypatch):
    mit(papier())
    argumente = belegt(server)
    monkeypatch.delenv("VIBEMIND_RUECKWEG_SECRET")
    with pytest.raises(server.ToolError, match="^herkunft_unbelegt: schluessel_fehlt$"):
        server.call_tool("idea_prototyp", argumente)
    assert entwurf.rufe == []


# --- Bestellen ---

def test_erste_bestellung(server, entwurf, mit):
    db = mit(*notizen(), papier())  # ohne Bewertung und ohne Verbindungen: beides ist nicht verlangt
    quittung = rufen(server)

    [(_, _, bestellung)] = entwurf.rufe
    assert bestellung == {
        "titel": "Stadtfest", "herkunft": {"art": "ideen", "kennung": BUBBLE},
        "beschreibung": f"# Stadtfest\n\n## White Paper\n\n{PAPIERTEXT}\n\n## Weitere Karten"
                        "\n\n### Druckerei\n\nDie Druckerei liefert Plakate bis Freitag."
                        "\n\n### Bühnenplan\n\nSamstag steht fest."}
    [(methode, karte)] = db.geschrieben
    assert methode == "POST"
    assert ist_jetzt(karte["metadata"].pop("stand_am"))
    assert karte == {
        "id": KARTE, "node_type": "dokument", "title": "Prototyp: Stadtfest", "x": 360, "y": -300,
        "linked_idea_id": BUBBLE, "content": KARTENTEXT,
        "metadata": {"width": 320.0, "height": 220.0, "art": "prototyp", "auftrag": EINS, "stand": "wartet",
                     "ohne_markenaussehen": False, "fehler": "", "fassung": 0}}
    assert quittung == {"bubble_id": BUBBLE, "karte": KARTE, "auftrag": EINS, "stand": "wartet", "fehler": "",
                        "ohne_markenaussehen": False, "neu_bestellt": True, "ausgelassene_karten": 0,
                        "hinweise": 0, "bewertung_veraltet": True}
    for teil in (karte, quittung):
        assert not re.search(r"http|127\.0\.0\.1|localhost", json.dumps(teil))
    assert server._card_short(karte)["art"] == "Prototyp"


@pytest.mark.parametrize("karten", [
    [], notizen(), [papier("")], [papier("  \n")], [papier(None)],
    [_karte("a0000005", "Zusammenfassung", "Kurz gesagt.", node_type="dokument", metadata={"art": "zusammenfassung"})],
])
def test_ohne_white_paper_keine_bestellung(server, entwurf, mit, karten):
    db = mit(*karten)
    with pytest.raises(server.ToolError, match="^prototyp_kein_white_paper: "):
        rufen(server)
    assert (entwurf.rufe, db.geschrieben) == ([], [])


def test_unbekannte_bubble(server, entwurf, mit):
    mit(papier()).bubble = None
    with pytest.raises(server.ToolError, match="^bubble_not_found$"):
        rufen(server)
    assert entwurf.rufe == []


def test_neuestes_white_paper_mit_text_gilt(server, entwurf, mit):
    mit(papier("Alter Stand.", "a0000005", "2026-11-01"), papier("Neuer Stand.", "a0000006", "2026-11-30"),
        papier("", "a0000007", "2026-12-01"))
    rufen(server)
    beschreibung = entwurf.rufe[0][2]["beschreibung"]
    assert beschreibung.startswith("# Stadtfest\n\n## White Paper\n\nNeuer Stand.\n")
    assert beschreibung.count("Neuer Stand.") == 1


def test_marke(server, entwurf, mit):
    mit(papier())
    rufen(server, marke="stadtfest_1-a")
    assert entwurf.rufe[0][2]["marke"] == "stadtfest_1-a"


@pytest.mark.parametrize("argumente", [
    *({"marke": wert} for wert in ("A B", "", "-fest", "fest\n", "a" * 65, None, 7)),
    {"bubble_id": "b0b1 e001"}, {"bubble_id": "b0b1e001)"}, {"bubble_id": None}, {"wunsch": "bunter"},
])
def test_unbrauchbare_argumente(server, entwurf, mit, argumente):
    db = mit(papier())
    with pytest.raises(server.ToolError, match="^invalid_arguments: "):
        rufen(server, **argumente)
    assert (entwurf.rufe, db.geschrieben) == ([], [])


@pytest.mark.parametrize("roh, titel", [
    ("Stadt\nfest\t\x00 \x85 2027\u2028", "Stadt fest 2027"), ("Stadt\ud800fest", "Stadt fest"),
    ("x" * 500, "x" * 200), ("  ", "Ohne Titel"), (None, "Ohne Titel"),
], ids=["steuerzeichen", "surrogat", "lang", "leer", "null"])
def test_titel_wird_eine_brauchbare_zeile(server, entwurf, mit, roh, titel):
    db = mit(papier(), titel=roh)
    rufen(server)
    assert entwurf.rufe[0][2]["titel"] == titel
    [(_, karte)] = db.geschrieben
    assert karte["title"] == f"Prototyp: {titel}"[:200]
    assert karte["content"] == f"Prototyp zu „{titel}“\n{SATZ}"


def test_einzelne_surrogate_verlassen_den_server_nicht(server, entwurf, mit):
    mit(papier("Bühne \udc00 Nord"), _karte("a0000002", "Dru\ud83dck\nerei", "Die Plakate \ud800 kommen Freitag."))
    rufen(server)
    beschreibung = entwurf.rufe[0][2]["beschreibung"]
    beschreibung.encode("utf-8")
    assert "Bühne \ufffd Nord" in beschreibung
    assert "\n\n### Dru ck erei\n\nDie Plakate \ufffd kommen Freitag." in beschreibung


def test_beschreibung_laesst_leere_karten_und_prototypen_weg(server):
    karten = [_karte("a1", "", ""), _karte("a2", "Nur Titel", None), _karte("a3", "", "Nur ein Text steht hier."),
              prototyp(), papier()]
    text, ausgelassen = server._prototyp_beschreibung("Stadtfest", karten[-1], karten)
    assert text.partition("## Weitere Karten")[2] == "\n\n### Nur Titel\n\n### Ohne Titel\n\nNur ein Text steht hier."
    assert ausgelassen == 0
    text, _ = server._prototyp_beschreibung("Stadtfest", papier(), [papier(), prototyp()])
    assert text == f"# Stadtfest\n\n## White Paper\n\n{PAPIERTEXT}"


def test_beschreibung_ueber_der_grenze(server, entwurf, mit):
    lang = [_karte(f"b{n}", f"Karte {n}", f"Satz {n} hat Inhalt. " + "x" * 90_000) for n in range(5)]
    mit(papier("P" * 100_000), *lang)
    quittung = rufen(server)
    beschreibung = entwurf.rufe[0][2]["beschreibung"]
    assert len(beschreibung) <= GRENZE and "P" * 100_000 in beschreibung
    assert re.findall(r"### Karte (\d)", beschreibung) == ["0", "1"]
    assert beschreibung.endswith("x" * 90_000)  # nur ganze Karten
    assert quittung["ausgelassene_karten"] == 3


def test_beschreibung_genau_an_der_grenze(server):
    kopf = len("# Stadtfest\n\n## White Paper\n\n")
    notiz = _karte("a2", "Druckerei", "Die Plakate kommen Freitag.")
    rest = len("\n\n## Weitere Karten\n\n### Druckerei\n\nDie Plakate kommen Freitag.")
    passend = papier("P" * (GRENZE - kopf - rest))
    text, ausgelassen = server._prototyp_beschreibung("Stadtfest", passend, [passend, notiz])
    assert (len(text), ausgelassen) == (GRENZE, 0)
    zu_lang = papier("P" * (GRENZE - kopf - rest + 1))
    text, ausgelassen = server._prototyp_beschreibung("Stadtfest", zu_lang, [zu_lang, notiz])
    assert ausgelassen == 1 and text.endswith("P")
    riesig = papier("P" * (2 * GRENZE))
    text, ausgelassen = server._prototyp_beschreibung("Stadtfest", riesig, [riesig, notiz])
    assert (len(text), ausgelassen) == (GRENZE, 1)


# --- Auffrischen ---

def test_nur_das_anlegen_der_karte_macht_eine_bewertung_veraltet(server, entwurf, mit):
    db = mit(*notizen(), papier())
    regeln = server._kartenregeln()
    ohne_karte = regeln.kartenstand(list(db.karten.values()), [])
    assert rufen(server)["bewertung_veraltet"] is True
    vorher = regeln.kartenstand(list(db.karten.values()), [])
    assert vorher != ohne_karte

    entwurf.stand("baut", ohne_markenaussehen=True)
    quittung = rufen(server)
    assert (quittung["stand"], quittung["ohne_markenaussehen"], quittung["neu_bestellt"]) == ("baut", True, False)
    assert quittung["bewertung_veraltet"] is False  # nur metadata hat sich geaendert
    karte = db.karten[KARTE]
    assert (karte["metadata"]["stand"], karte["metadata"]["ohne_markenaussehen"]) == ("baut", True)
    assert karte["content"] == KARTENTEXT
    assert regeln.kartenstand(list(db.karten.values()), []) == vorher

    entwurf.stand("fertig")
    quittung = rufen(server)
    assert (quittung["stand"], quittung["bewertung_veraltet"]) == ("fertig", False)
    assert (karte["metadata"]["stand"], karte["content"]) == ("fertig", KARTENTEXT)
    assert regeln.kartenstand(list(db.karten.values()), []) == vorher

    assert len(db.geschrieben) == 3
    quittung = rufen(server)
    assert (quittung["stand"], quittung["bewertung_veraltet"]) == ("fertig", False)
    assert len(db.geschrieben) == 3
    assert regeln.kartenstand(list(db.karten.values()), []) == vorher
    assert entwurf.wege == [BESTELLT, gezeigt(), gezeigt(), gezeigt()]


@pytest.mark.parametrize("stand, fassung", [("fertig", 0), ("baut", 1), ("fertig", 1)])
def test_neuer_stand_oder_neue_fassung_setzt_den_zeitpunkt(server, entwurf, mit, stand, fassung):
    db = mit(prototyp("baut"))
    entwurf.stand(stand, fassung=fassung)
    assert rufen(server)["bewertung_veraltet"] is False
    [(methode, _)] = db.geschrieben
    metadata = db.karten[KARTE]["metadata"]
    assert (methode, metadata["stand"], metadata["fassung"]) == ("PATCH", stand, fassung)
    assert ist_jetzt(metadata["stand_am"])


def test_nachsehen_ohne_aenderung_schreibt_auch_spaeter_nichts(server, entwurf, mit):
    db = mit(prototyp("fertig", fassung=2))
    entwurf.stand("fertig", fassung=2)
    for _ in range(2):
        assert rufen(server)["bewertung_veraltet"] is False
    assert db.geschrieben == []
    assert db.karten[KARTE]["metadata"]["stand_am"] == DAMALS


@pytest.mark.parametrize("titel, antwort", [
    ("Herbstfest", {}), ("Stadtfest", {"ohne_markenaussehen": True}), ("Stadtfest", {"fehler": "Tagesgrenze erreicht"}),
], ids=["titel", "marke", "fehlertext"])
def test_andere_aenderungen_lassen_den_zeitpunkt(server, entwurf, mit, titel, antwort):
    db = mit(prototyp("baut", fassung=1), titel=titel)
    entwurf.stand("baut", fassung=1, **antwort)
    rufen(server)
    assert len(db.geschrieben) == 1
    assert db.karten[KARTE]["metadata"]["stand_am"] == DAMALS


@pytest.mark.parametrize("fehlt", [("stand_am", "fassung"), ("stand_am",), ("fassung",)])
def test_karte_von_frueher_bekommt_zeitpunkt_und_fassung(server, entwurf, mit, fehlt):
    alt = prototyp("fertig", fassung=1)
    for feld in fehlt:
        del alt["metadata"][feld]
    db = mit(alt)
    entwurf.stand("fertig", fassung=1)
    for _ in range(2):
        assert rufen(server)["bewertung_veraltet"] is False
    assert len(db.geschrieben) == 1
    metadata = db.karten[KARTE]["metadata"]
    assert metadata["fassung"] == 1 and ist_jetzt(metadata["stand_am"])


@pytest.mark.parametrize("stand, fehler, ohne, satz", [
    ("fertig", "", True, ""),
    ("fehler", "Tagesgrenze erreicht", False, "Tagesgrenze erreicht"),
    ("fehler", "", True, ""),
    ("fehler", "Zeile\neins \ud800 siehe http://127.0.0.1:8181/x", False, "Zeile eins siehe …"),
    ("abgebrochen", "", False, ""),
], ids=["fertig-ohne-marke", "fehler", "ohne-satz", "unsauber", "abgebrochen"])
def test_ende_steht_nur_in_den_kartendaten(server, entwurf, mit, stand, fehler, ohne, satz):
    db = mit(papier(), prototyp("baut"))
    entwurf.stand(stand, fehler=fehler, ohne_markenaussehen=ohne)
    quittung = rufen(server)
    karte = db.karten[KARTE]
    assert karte["content"] == KARTENTEXT and quittung["bewertung_veraltet"] is False
    assert {feld: karte["metadata"][feld] for feld in ("stand", "fehler", "ohne_markenaussehen")} == {
        "stand": stand, "fehler": satz, "ohne_markenaussehen": ohne}
    assert (quittung["stand"], quittung["fehler"]) == (stand, satz)
    assert "http" not in json.dumps([quittung, karte])
    assert entwurf.wege == [gezeigt()]  # ein eben gemeldeter Fehlschlag bestellt noch nicht neu


def test_umbenannte_idee_aendert_den_text(server, entwurf, mit):
    db = mit(papier(), prototyp("fertig"), titel="Herbstfest")
    entwurf.stand("fertig")
    assert rufen(server)["bewertung_veraltet"] is True
    assert db.karten[KARTE]["content"] == f"Prototyp zu „Herbstfest“\n{SATZ}"


@pytest.mark.parametrize("vermerke, zahl", [([], 0), (["Versteckte Datei: 1 Datei (.env)", "Losbude"], 2)])
def test_hinweise_sind_nur_eine_zahl(server, entwurf, mit, vermerke, zahl):
    db = mit(prototyp("baut"))
    entwurf.stand("fertig", vermerke=vermerke)
    quittung = rufen(server)
    assert quittung["hinweise"] == zahl and type(quittung["hinweise"]) is int
    assert not re.search(r"Losbude|\.env", json.dumps([quittung, db.karten[KARTE]]))


def test_verloren_gegangener_auftrag_hat_keine_hinweise(server, entwurf, mit):
    mit(prototyp("baut"))
    entwurf.gezeigt = server.ToolError(UNBEKANNT)
    quittung = rufen(server)
    assert (quittung["hinweise"], quittung["bewertung_veraltet"]) == (0, False)


def test_verloren_gegangener_auftrag_hat_keine_fassung(server, entwurf, mit):
    db = mit(prototyp("fertig", fassung=2))
    entwurf.gezeigt = server.ToolError(UNBEKANNT)
    rufen(server)
    metadata = db.karten[KARTE]["metadata"]
    assert metadata["fassung"] == 0 and ist_jetzt(metadata["stand_am"])  # beim Dienst laesst sich nichts mehr oeffnen


@pytest.mark.parametrize("inhalt, veraltet", [(ALTER_TEXT, True), (KARTENTEXT, False)])
def test_neue_bestellung_auf_der_karte_macht_nur_mit_neuem_text_veraltet(server, entwurf, mit, inhalt, veraltet):
    db = mit(papier(), {**prototyp("fehler", ZWEI, fehler="Tagesgrenze erreicht"), "content": inhalt})
    quittung = rufen(server)
    assert (quittung["neu_bestellt"], quittung["bewertung_veraltet"]) == (True, veraltet)
    assert db.karten[KARTE]["content"] == KARTENTEXT
    assert db.karten[KARTE]["metadata"]["fehler"] == ""  # der alte Fehlschlag gehoert nicht zum neuen Auftrag


@pytest.mark.parametrize("fehler", ["x" * 40_000, "x" * 40_000 + "://", "a b " * 10_000],
                         ids=["ohne-leerzeichen", "adresse-am-ende", "worte"])
def test_langer_fehlertext_wird_gekuerzt(server, entwurf, mit, fehler):
    db = mit(prototyp("baut"))
    entwurf.stand("fehler", fehler=fehler)
    beginn = time.monotonic()
    quittung = rufen(server)
    assert time.monotonic() - beginn < 1
    assert 0 < len(quittung["fehler"]) <= 300
    assert db.karten[KARTE]["metadata"]["fehler"] == quittung["fehler"]


def test_auffrischen_braucht_kein_white_paper_und_laesst_fremde_angaben_stehen(server, entwurf, mit):
    db = mit(prototyp("baut", width=500.0, bewertung={"wert": 70}))
    db.karten[KARTE]["title"] = "Mein Entwurf"
    entwurf.stand("fertig")
    rufen(server)
    karte = db.karten[KARTE]
    assert (karte["metadata"]["width"], karte["metadata"]["bewertung"]) == (500.0, {"wert": 70})
    assert (karte["title"], karte["metadata"]["stand"]) == ("Mein Entwurf", "fertig")


@pytest.mark.parametrize("stand", ["fehler", "abgebrochen"])
def test_nach_fehlschlag_neue_bestellung_auf_derselben_karte(server, entwurf, mit, stand):
    db = mit(papier(), prototyp(stand, ohne_markenaussehen=True, fassung=2))
    entwurf.bestellt["auftrag"] = ZWEI
    quittung = rufen(server)
    assert entwurf.wege == [BESTELLT]
    assert [methode for methode, _ in db.geschrieben] == ["PATCH"]
    assert (quittung["karte"], quittung["auftrag"], quittung["neu_bestellt"]) == (KARTE, ZWEI, True)
    karte = db.karten[KARTE]
    assert (karte["metadata"]["auftrag"], karte["metadata"]["stand"]) == (ZWEI, "wartet")
    assert karte["metadata"]["ohne_markenaussehen"] is False
    assert karte["metadata"]["fassung"] == 0 and ist_jetzt(karte["metadata"]["stand_am"])
    assert karte["content"] == KARTENTEXT
    assert "Prototyp" not in entwurf.rufe[0][2]["beschreibung"]


def test_neuer_auftrag_allein_setzt_den_zeitpunkt(server, entwurf, mit):
    db = mit(papier(), prototyp("fehler", ZWEI))
    entwurf.waehrenddessen = lambda: db.karten.update({KARTE: prototyp("wartet", ZWEI)})
    rufen(server)
    metadata = db.karten[KARTE]["metadata"]
    assert (metadata["auftrag"], metadata["stand"]) == (EINS, "wartet") and ist_jetzt(metadata["stand_am"])


def test_offener_auftrag_wird_uebernommen(server, entwurf, mit):
    db = mit(papier(), prototyp("fehler"))
    entwurf.bestellt = {"auftrag": ZWEI, "stand": "baut", "schon_bestellt": True}
    quittung = rufen(server)
    assert (quittung["auftrag"], quittung["stand"], quittung["neu_bestellt"]) == (ZWEI, "baut", False)
    assert db.karten[KARTE]["metadata"]["auftrag"] == ZWEI


@pytest.mark.parametrize("auftrag, wege", [(EINS, [gezeigt()]), ("../health", []), (None, [])])
def test_auftrag_unbekannt(server, entwurf, mit, auftrag, wege):
    db = mit(papier(), prototyp("baut", auftrag=auftrag))
    entwurf.gezeigt = server.ToolError(UNBEKANNT)
    quittung = rufen(server)
    assert entwurf.wege == wege
    assert (quittung["stand"], quittung["fehler"], quittung["neu_bestellt"]) == ("fehler", KENNT_NICHT, False)
    assert (db.karten[KARTE]["metadata"]["fehler"], db.karten[KARTE]["content"]) == (KENNT_NICHT, KARTENTEXT)
    entwurf.bestellt["auftrag"] = ZWEI
    assert rufen(server)["auftrag"] == ZWEI


@pytest.mark.parametrize("karten", [[papier()], [papier(), prototyp("baut")], [papier(), prototyp("fehler")]])
def test_dienst_nicht_erreichbar_schreibt_nichts(server, entwurf, mit, karten):
    db = mit(*karten)
    entwurf.bestellt = entwurf.gezeigt = server.ToolError("entwurfsdienst_unreachable")
    with pytest.raises(server.ToolError, match="^entwurfsdienst_unreachable$"):
        rufen(server)
    assert db.geschrieben == []


# --- Antworten des Dienstes ---

@pytest.mark.parametrize("falsch", [
    {"auftrag": "ABCDEFGH12345678"}, {"auftrag": EINS + "\n"}, {"auftrag": None}, {"stand": "unterwegs"},
    {"stand": ["wartet"]}, {"stand": None}, {"schon_bestellt": 1}, {"schon_bestellt": None},
])
def test_unbrauchbare_antwort_auf_die_bestellung(server, entwurf, mit, falsch):
    db = mit(papier())
    entwurf.bestellt |= falsch
    with pytest.raises(server.ToolError, match="^entwurfsdienst_invalid_response$"):
        rufen(server)
    assert db.geschrieben == []


@pytest.mark.parametrize("falsch", [
    {"auftrag": ZWEI}, {"stand": "unterwegs"}, {"stand": {}}, {"fehler": None}, {"ohne_markenaussehen": "nein"},
    {"vermerke": None}, {"vermerke": "Losbude"}, {"vermerke": 2}, {"vermerke": ["Losbude", 7]},
    *({"fassung": wert} for wert in (None, True, False, -1, 1.0, "1")),
])
def test_unbrauchbare_antwort_auf_die_frage_nach_dem_stand(server, entwurf, mit, falsch):
    db = mit(papier(), prototyp("baut"))
    entwurf.stand("fertig")
    entwurf.gezeigt |= falsch
    with pytest.raises(server.ToolError, match="^entwurfsdienst_invalid_response$"):
        rufen(server)
    assert db.geschrieben == []


# --- Karte und Auftrag gehoeren zusammen ---

@pytest.mark.parametrize("aenderung", [
    {"node_type": "note"}, {"metadata": {"art": "white_paper"}}, {"metadata": None},
    {"node_type": "note", "content_json": {"type": "prototyp"}},
    {"linked_idea_id": "b0b1e002"}, {"linked_idea_id": None},
])
def test_belegte_kennung_wird_vor_dem_bestellen_erkannt(server, entwurf, mit, aenderung):
    db = mit(papier(), {**prototyp("fehler"), **aenderung})
    with pytest.raises(server.ToolError, match="^idea_prototyp_conflict: "):
        rufen(server)
    assert (entwurf.rufe, db.geschrieben) == ([], [])


def test_prototyp_einer_anderen_idee_zaehlt_nicht(server, entwurf, mit):
    """Eine Karte, die aus einer anderen Bubble hierher geschoben wurde, gehoert zu deren Auftrag."""
    db = mit(papier(), {**prototyp("fertig", ZWEI), "id": "a0000009"})
    assert rufen(server)["karte"] == KARTE
    assert entwurf.wege == [BESTELLT]
    assert db.karten["a0000009"]["metadata"]["auftrag"] == ZWEI


def werfen(fehler):
    def stoerung(*_):
        raise fehler
    return stoerung


@pytest.mark.parametrize("vorhanden", [False, True], ids=["neue-karte", "alte-karte"])
@pytest.mark.parametrize("art", ["fehler", "leer", "unerwartet"])
def test_ohne_karte_wird_der_auftrag_abgebrochen(server, entwurf, mit, vorhanden, art):
    db = mit(papier(), *([prototyp("fehler", ZWEI)] if vorhanden else []))
    db.stoerung, erwartet, text = {
        "fehler": (werfen(server.ToolError("supabase_unreachable")), server.ToolError, "^supabase_unreachable$"),
        "leer": (lambda *_: [], server.ToolError, "^idea_prototyp_not_written$"),
        "unerwartet": (werfen(http.client.IncompleteRead(b"")), http.client.IncompleteRead, None),
    }[art]
    with pytest.raises(erwartet, match=text):
        rufen(server)
    assert entwurf.wege == [BESTELLT, ABGEBROCHEN]


def test_schon_bestellter_auftrag_wird_nicht_abgebrochen(server, entwurf, mit):
    mit(papier()).stoerung = werfen(server.ToolError("supabase_unreachable"))
    entwurf.bestellt["schon_bestellt"] = True
    with pytest.raises(server.ToolError, match="^idea_prototyp_order_open: supabase_unreachable$"):
        rufen(server)
    assert entwurf.wege == [BESTELLT]


def test_abbruch_scheitert_auch(server, entwurf, mit):
    mit(papier()).stoerung = werfen(server.ToolError("supabase_unreachable"))
    entwurf.abbruch = server.ToolError("entwurfsdienst_unreachable")
    with pytest.raises(server.ToolError) as fehler:
        rufen(server)
    assert str(fehler.value) == (
        "idea_prototyp_order_open: supabase_unreachable; compensation_failed: entwurfsdienst_unreachable")


def test_schon_beendeter_auftrag_ist_kein_gescheiterter_abbruch(server, entwurf, mit):
    mit(papier()).stoerung = werfen(server.ToolError("supabase_unreachable"))
    entwurf.abbruch = server.ToolError("entwurfsdienst_error: status=409")
    with pytest.raises(server.ToolError, match="^supabase_unreachable$"):
        rufen(server)
    assert entwurf.wege == [BESTELLT, ABGEBROCHEN]


@pytest.mark.parametrize("vorhanden", [False, True], ids=["neue-karte", "alte-karte"])
def test_karte_steht_trotz_fehler_da(server, entwurf, mit, vorhanden):
    db = mit(papier(), *([prototyp("fehler", ZWEI)] if vorhanden else []))

    def geschrieben_aber_antwort_verloren(*anfrage):
        db.ausfuehren(*anfrage)
        raise server.ToolError("supabase_unreachable")

    db.stoerung = geschrieben_aber_antwort_verloren
    if vorhanden:
        db.karten[KARTE]["content"] = ALTER_TEXT
    quittung = rufen(server)
    assert (quittung["auftrag"], quittung["bewertung_veraltet"]) == (EINS, True)
    assert entwurf.wege == [BESTELLT]
    assert db.karten[KARTE]["metadata"]["auftrag"] == EINS


@pytest.mark.parametrize("stand", ["baut", "fehler"])
def test_aenderungen_waehrend_der_anfrage_bleiben_erhalten(server, entwurf, mit, stand):
    db = mit(papier(), prototyp(stand, ZWEI if stand == "fehler" else EINS))
    entwurf.stand("fertig")

    def groesser_und_bewertet():
        karte = db.karten[KARTE]
        karte["metadata"] = {**karte["metadata"], "width": 640.0, "bewertung": {"wert": 80}}

    entwurf.waehrenddessen = groesser_und_bewertet
    ergebnis = rufen(server)["stand"]
    metadata = db.karten[KARTE]["metadata"]
    assert (metadata["width"], metadata["bewertung"]) == (640.0, {"wert": 80})
    assert (metadata["stand"], metadata["auftrag"]) == (ergebnis, EINS)


@pytest.mark.parametrize("stand, wege", [("baut", [gezeigt()]), ("fehler", [BESTELLT, ABGEBROCHEN])])
@pytest.mark.parametrize("aenderung", [None, {"node_type": "note"}, {"metadata": {}}, {"linked_idea_id": "b0b1e002"}],
                         ids=["geloescht", "notiz", "ohne-art", "verschoben"])
def test_karte_verschwindet_waehrend_der_anfrage(server, entwurf, mit, stand, wege, aenderung):
    db = mit(papier(), prototyp(stand, ZWEI if stand == "fehler" else EINS))
    entwurf.stand("fertig")

    def verschwinden():
        if aenderung is None:
            db.karten.pop(KARTE, None)
        else:
            db.karten[KARTE].update(aenderung)

    entwurf.waehrenddessen = verschwinden
    with pytest.raises(server.ToolError, match="^idea_prototyp_conflict: "):
        rufen(server)
    assert db.geschrieben == []
    assert entwurf.wege == wege


def test_neuer_auftrag_auf_der_karte_wird_nicht_ueberschrieben(server, entwurf, mit):
    db = mit(papier(), prototyp("baut"))
    entwurf.stand("fertig")
    entwurf.waehrenddessen = lambda: db.karten.update({KARTE: prototyp("wartet", ZWEI)})
    with pytest.raises(server.ToolError, match="^idea_prototyp_conflict: "):
        rufen(server)
    assert db.geschrieben == []


def test_kein_schreiben_wenn_ein_anderer_schneller_war(server, entwurf, mit):
    db = mit(papier(), prototyp("baut"))
    entwurf.stand("fertig")
    entwurf.waehrenddessen = lambda: db.karten.update({KARTE: prototyp("fertig")})
    quittung = rufen(server)
    assert (quittung["stand"], quittung["bewertung_veraltet"]) == ("fertig", False)
    assert db.geschrieben == []
    assert db.karten[KARTE]["metadata"]["stand_am"] == DAMALS


# --- Gleichzeitiges Schreiben ---

def dazwischen(db, aenderung, *, immer=False):
    """`aenderung` trifft die Karte genau zwischen dem Lesen und dem Schreiben des Werkzeugs."""
    offen = [aenderung]

    def stoerung(*anfrage):
        if offen:
            (offen[0] if immer else offen.pop())(db.karten[KARTE])
        return db.ausfuehren(*anfrage)

    db.stoerung = stoerung


def bewerten(karte):
    wert = karte["metadata"].get("bewertung", {}).get("wert", 0)
    karte["metadata"] = {**karte["metadata"], "bewertung": {"wert": wert + 1}}


def test_aeltere_antwort_ueberschreibt_keine_neuere(server, entwurf, mit):
    """Zwei Aufrufe: Dieser bekommt noch "wartet", der andere schon "fertig" und schreibt zuerst."""
    db = mit(prototyp("baut"))
    andere = prototyp("fertig", fassung=1)["metadata"]

    def antworten():
        if len(entwurf.rufe) == 1:
            entwurf.stand("wartet")
            db.karten[KARTE]["metadata"] = andere
        else:
            entwurf.stand("fertig", fassung=1)

    entwurf.waehrenddessen = antworten
    quittung = rufen(server)
    assert db.karten[KARTE]["metadata"] == andere
    assert (quittung["stand"], quittung["bewertung_veraltet"]) == ("fertig", False)
    assert entwurf.wege == [gezeigt(), gezeigt()]  # neu gefragt statt das Alte noch einmal geschrieben
    assert db.geschrieben == []


@pytest.mark.parametrize("stand, wege", [("baut", [gezeigt(), gezeigt()]), ("fehler", [BESTELLT])])
def test_bewertung_im_letzten_augenblick_bleibt(server, entwurf, mit, stand, wege):
    db = mit(papier(), prototyp(stand, ZWEI if stand == "fehler" else EINS))
    entwurf.stand("fertig", fassung=1)
    dazwischen(db, bewerten)
    quittung = rufen(server)
    metadata = db.karten[KARTE]["metadata"]
    assert metadata["bewertung"] == {"wert": 1}
    assert (metadata["stand"], metadata["auftrag"]) == (quittung["stand"], EINS)
    assert entwurf.wege == wege
    assert len(db.geschrieben) == 1


@pytest.mark.parametrize("stand, schon_bestellt, wege, fehler", [
    ("baut", False, [gezeigt(), gezeigt()], "^idea_prototyp_conflict: "),
    ("fehler", False, [BESTELLT, ABGEBROCHEN], "^idea_prototyp_not_written$"),
    ("fehler", True, [BESTELLT], "^idea_prototyp_order_open: idea_prototyp_not_written$")])
def test_staendige_aenderung_schreibt_nichts(server, entwurf, mit, stand, schon_bestellt, wege, fehler):
    db = mit(papier(), prototyp(stand, ZWEI if stand == "fehler" else EINS))
    entwurf.stand("fertig")
    entwurf.bestellt["schon_bestellt"] = schon_bestellt
    dazwischen(db, bewerten, immer=True)
    with pytest.raises(server.ToolError, match=fehler):
        rufen(server)
    assert entwurf.wege == wege  # nie zweimal bestellt, ein neuer Auftrag ohne Karte wird abgebrochen
    assert db.geschrieben == []
    assert db.karten[KARTE]["metadata"]["bewertung"] == {"wert": 2}


@pytest.mark.parametrize("wann", ["waehrend-der-bestellung", "vor-dem-schreiben"])
@pytest.mark.parametrize("alter_auftrag", [ZWEI, EINS])
def test_derselbe_auftrag_steht_schon_mit_neuerem_stand_auf_der_karte(server, entwurf, mit, wann, alter_auftrag):
    db = mit(papier(), prototyp("fehler", alter_auftrag))
    neuer = prototyp("baut", EINS, fassung=1)["metadata"]

    def anderer_aufruf(*_):
        db.karten[KARTE]["metadata"] = neuer

    if wann == "vor-dem-schreiben":
        dazwischen(db, anderer_aufruf)
    else:
        entwurf.waehrenddessen = anderer_aufruf
    quittung = rufen(server)
    assert db.karten[KARTE]["metadata"] == neuer
    assert (quittung["auftrag"], quittung["bewertung_veraltet"]) == (EINS, False)
    assert entwurf.wege == [BESTELLT]
    assert db.geschrieben == []


@pytest.mark.parametrize("wann", ["waehrend-der-bestellung", "vor-dem-schreiben"])
def test_anderer_neuer_auftrag_auf_der_karte_verliert_sie_nicht(server, entwurf, mit, wann):
    db = mit(papier(), prototyp("fehler", ZWEI))
    anderer = prototyp("wartet", "drittes012345678")["metadata"]

    def anderer_aufruf(*_):
        db.karten[KARTE]["metadata"] = anderer

    if wann == "vor-dem-schreiben":
        dazwischen(db, anderer_aufruf)
    else:
        entwurf.waehrenddessen = anderer_aufruf
    with pytest.raises(server.ToolError, match="^idea_prototyp_conflict: "):
        rufen(server)
    assert db.karten[KARTE]["metadata"] == anderer
    assert entwurf.wege == [BESTELLT, ABGEBROCHEN]


def test_verlorene_kennung_auf_der_karte_ist_kein_anderer_auftrag(server, entwurf, mit):
    db = mit(papier(), prototyp("fehler", ZWEI))
    entwurf.waehrenddessen = lambda: db.karten[KARTE]["metadata"].pop("auftrag", None)
    assert rufen(server)["auftrag"] == EINS
    assert db.karten[KARTE]["metadata"]["auftrag"] == EINS
    assert entwurf.wege == [BESTELLT]


# --- Nur nachsehen (beim Öffnen der Idee) ---

def nachsehen(server, kennung=KARTE):
    return server.call_tool("idea_prototyp_stand", {"id": kennung})


@pytest.mark.parametrize("vorher", ["wartet", "baut", "unbekannt"])
def test_nachsehen_holt_den_stand_und_laesst_den_rest(server, entwurf, mit, vorher):
    db = mit(prototyp(vorher, bewertung={"wert": 7}))
    db.karten[KARTE]["content"] = ALTER_TEXT  # der Text gehört nicht zum Stand, auch ein alter bleibt
    entwurf.stand("fertig", fassung=1)
    quittung = nachsehen(server)
    metadata = db.karten[KARTE]["metadata"]
    assert entwurf.wege == [gezeigt()]
    assert quittung == {"karte": KARTE, "stand": "fertig", "stand_am": metadata["stand_am"], "geschrieben": True}
    assert (metadata["stand"], metadata["fassung"], metadata["auftrag"]) == ("fertig", 1, EINS)
    assert metadata["bewertung"] == {"wert": 7} and ist_jetzt(metadata["stand_am"])
    assert db.karten[KARTE]["content"] == ALTER_TEXT
    assert [set(body) for _, body in db.geschrieben] == [{"metadata"}]


def test_nachsehen_ohne_neues_schreibt_nichts(server, entwurf, mit):
    db = mit(prototyp("baut"))
    entwurf.stand("baut")
    assert nachsehen(server) == {"karte": KARTE, "stand": "baut", "stand_am": DAMALS, "geschrieben": False}
    assert db.geschrieben == []


@pytest.mark.parametrize("antwort", [
    "entwurfsdienst_unreachable", "entwurfsdienst_invalid_response", "entwurfsdienst_error: status=500"])
def test_dienst_antwortet_nicht_dann_unbekannt_mit_altem_zeitpunkt(server, entwurf, mit, antwort):
    db = mit(prototyp("fertig", fassung=1))
    vorher = dict(db.karten[KARTE]["metadata"])
    entwurf.gezeigt = server.ToolError(antwort)
    assert nachsehen(server) == {"karte": KARTE, "stand": "unbekannt", "stand_am": DAMALS, "geschrieben": True}
    assert db.karten[KARTE]["metadata"] == {**vorher, "stand": "unbekannt"}
    assert nachsehen(server)["geschrieben"] is False  # weiter stumm: nichts Neues
    assert len(db.geschrieben) == 1
    entwurf.stand("fertig", fassung=1)
    assert nachsehen(server)["stand"] == "fertig"
    assert ABGEBROCHEN not in entwurf.wege and BESTELLT not in entwurf.wege


def test_fehlende_einstellung_ist_kein_stand(server, entwurf, mit):
    db = mit(prototyp("baut"))
    entwurf.gezeigt = server.ToolError("configuration_error: ENTWURF_SCHLUESSEL must be set")
    with pytest.raises(server.ToolError, match="^configuration_error"):
        nachsehen(server)
    assert db.geschrieben == []


@pytest.mark.parametrize("stand", ["fehler", "abgebrochen"])
def test_nachsehen_bestellt_nie_neu(server, entwurf, mit, stand):
    """Beide Enden sind endgültig. `idea_prototyp` bestellt dort neu, das Nachsehen fragt nicht einmal."""
    db = mit(papier(), prototyp(stand))
    assert nachsehen(server) == {"karte": KARTE, "stand": stand, "stand_am": DAMALS, "geschrieben": False}
    assert entwurf.wege == [] and db.geschrieben == []


@pytest.mark.parametrize("auftrag, wege", [(EINS, [gezeigt()]), ("../health", []), (None, [])])
def test_nachsehen_bei_verlorenem_auftrag(server, entwurf, mit, auftrag, wege):
    db = mit(papier(), prototyp("baut", auftrag=auftrag))
    entwurf.gezeigt = server.ToolError(UNBEKANNT)
    assert nachsehen(server)["stand"] == "fehler"
    assert db.karten[KARTE]["metadata"]["fehler"] == KENNT_NICHT
    assert entwurf.wege == wege


def test_nach_unbekannt_bestellt_auch_idea_prototyp_nicht_neu(server, entwurf, mit):
    mit(papier(), prototyp("unbekannt"))
    entwurf.stand("baut")
    assert rufen(server)["neu_bestellt"] is False
    assert entwurf.wege == [gezeigt()]


@pytest.mark.parametrize("karten, fehler", [
    ([], "^idea_not_found$"), ([_karte(KARTE, "Notiz", "Text")], "^idea_not_a_prototype$")])
def test_nachsehen_nur_an_einer_prototyp_karte(server, entwurf, mit, karten, fehler):
    db = mit(*karten)
    with pytest.raises(server.ToolError, match=fehler):
        nachsehen(server)
    assert entwurf.wege == [] and db.geschrieben == []


@pytest.mark.parametrize("argumente", [{}, {"id": ""}, {"id": "a b"}, {"id": KARTE, "bubble_id": BUBBLE}])
def test_nachsehen_unbrauchbare_argumente(server, entwurf, mit, argumente):
    db = mit(prototyp())
    with pytest.raises(server.ToolError, match="^invalid_arguments"):
        server.call_tool("idea_prototyp_stand", argumente)
    assert entwurf.wege == [] and db.geschrieben == []


def test_nachsehen_ueberschreibt_keinen_neueren_stand(server, entwurf, mit):
    db = mit(prototyp("baut"))
    andere = prototyp("fertig", fassung=1)["metadata"]

    def antworten():
        if len(entwurf.rufe) == 1:
            entwurf.gezeigt = server.ToolError("entwurfsdienst_unreachable")
            db.karten[KARTE]["metadata"] = andere
        else:
            entwurf.stand("fertig", fassung=1)

    entwurf.waehrenddessen = antworten
    assert nachsehen(server)["stand"] == "fertig"
    assert db.karten[KARTE]["metadata"] == andere and db.geschrieben == []


def test_nachsehen_laesst_einen_neuen_auftrag_in_ruhe(server, entwurf, mit):
    db = mit(prototyp("baut"))
    entwurf.stand("fertig", fassung=1)
    neu = prototyp("wartet", ZWEI)["metadata"]
    entwurf.waehrenddessen = lambda: db.karten[KARTE].update(metadata=neu)
    with pytest.raises(server.ToolError, match="^idea_prototyp_conflict: "):
        nachsehen(server)
    assert db.karten[KARTE]["metadata"] == neu


# --- Werkzeugliste ---

def test_nachsehen_ist_angemeldet_aber_keine_aenderung(server):
    """Ohne Kennung der Änderung: sonst nähme „Zurück“ den geholten Stand zurück statt der letzten Tat."""
    assert "idea_prototyp_stand" not in server.CHANGE_WRITE_TOOLS
    [werkzeug] = [t for t in server.TOOLS if t["name"] == "idea_prototyp_stand"]
    assert set(werkzeug["inputSchema"]["properties"]) == {"id"} == set(werkzeug["inputSchema"]["required"])
    assert werkzeug["inputSchema"]["additionalProperties"] is False


def test_werkzeug_ist_angemeldet(server):
    assert "idea_prototyp" in server.CHANGE_WRITE_TOOLS
    [werkzeug] = [t for t in server.TOOLS if t["name"] == "idea_prototyp"]
    schema = werkzeug["inputSchema"]
    assert schema["required"] == ["bubble_id"] and schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"bubble_id", "marke", "beleg", "aenderung_id"}
    assert schema["properties"]["marke"]["pattern"] == "^[a-z0-9][a-z0-9_-]{0,63}$"
    assert all(wort in werkzeug["description"] for wort in ("white paper", "bewertung_veraltet", "hinweise"))


# --- Ueber HTTP ---

@pytest.fixture
def umgebung(monkeypatch):
    for name in ("ENTWURF_DIENST_URL", "ENTWURF_SCHLUESSEL", "ENTWURF_SCHLUESSEL_FILE"):
        monkeypatch.delenv(name, raising=False)

    def setzen(**werte):
        for name, wert in werte.items():
            monkeypatch.setenv(name, str(wert))
    setzen(ENTWURF_SCHLUESSEL=SCHLUESSEL)
    return setzen


class Gegenstelle:
    """Kleiner HTTP-Server, der jede Anfrage merkt und mit `status`, `koepfe` und `inhalt` antwortet."""

    def __init__(self):
        self.status, self.koepfe, self.inhalt = 200, {}, b"{}"
        self.anfragen = []
        stelle = self

        class Griff(BaseHTTPRequestHandler):
            def antworten(self):
                roh = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                stelle.anfragen.append((self.command, self.path, self.headers, roh))
                self.send_response(stelle.status)
                for name, wert in (stelle.koepfe or {"Content-Length": str(len(stelle.inhalt))}).items():
                    self.send_header(name, wert)
                self.end_headers()
                self.wfile.write(stelle.inhalt)

            do_GET = do_POST = do_PATCH = antworten

            def handle(self):
                try:
                    super().handle()
                except ConnectionError:  # der Client bricht zu grosse Antworten ab
                    pass

            def log_message(self, *_):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Griff)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.faden = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.faden.start()

    def schliessen(self):
        self.server.shutdown()
        self.server.server_close()
        self.faden.join()


@pytest.fixture
def gegenstelle():
    stelle = Gegenstelle()
    yield stelle
    stelle.schliessen()


def scheitert(server, *aufruf):
    with pytest.raises(server.ToolError) as fehler:
        server._entwurf(*(aufruf or ("GET", "/health")))
    assert SCHLUESSEL not in str(fehler.value) and "Losbude" not in str(fehler.value)
    return str(fehler.value)


@pytest.mark.parametrize("rechner", ["127.0.0.1", "localhost"])
def test_anfrage_traegt_schluessel_und_json(server, umgebung, gegenstelle, rechner):
    umgebung(ENTWURF_DIENST_URL=gegenstelle.url.replace("127.0.0.1", rechner) + "/")
    gegenstelle.inhalt = b'{"auftrag": "x"}'
    assert server._entwurf("POST", "/auftraege", {"titel": "Bühne \U0001f3aa"}) == {"auftrag": "x"}
    [(methode, weg, koepfe, roh)] = gegenstelle.anfragen
    assert (methode, weg, json.loads(roh)) == ("POST", "/auftraege", {"titel": "Bühne \U0001f3aa"})
    assert (koepfe["X-Entwurf-Key"], koepfe["Content-Type"]) == (SCHLUESSEL, "application/json")
    assert koepfe["Host"] == gegenstelle.url.removeprefix("http://")


@pytest.mark.parametrize("url", [
    "http://example.org", "http://example.org:8180", "https://127.0.0.1:8180", "http://127.0.0.1", "127.0.0.1:8180",
    "http://127.0.0.1:8180@example.org", "http://127.0.0.1:0", "http://127.0.0.1:70000", "http://127.0.0.1:8180/x",
])
def test_nur_dieser_rechner(server, umgebung, monkeypatch, url):
    umgebung(ENTWURF_DIENST_URL=url)
    monkeypatch.setattr(server, "_ENTWURF_OEFFNER", None)  # ein Versuch, etwas zu schicken, faellt auf
    assert scheitert(server).startswith("configuration_error: ENTWURF_DIENST_URL ")


def test_vorgabe_der_adresse(server, umgebung, monkeypatch):
    ziele = []

    class Oeffner:
        def open(self, anfrage, timeout):
            ziele.append(anfrage.full_url)
            raise ConnectionRefusedError

    monkeypatch.setattr(server, "_ENTWURF_OEFFNER", Oeffner())
    assert scheitert(server) == "entwurfsdienst_unreachable"
    umgebung(ENTWURF_DIENST_URL=" ")
    assert scheitert(server) == "entwurfsdienst_unreachable"
    assert ziele == ["http://127.0.0.1:8180/health"] * 2


def test_kein_proxy_und_keine_umleitung(umgebung, monkeypatch, gegenstelle, request):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("no_proxy", "")
    server = request.getfixturevalue("server")  # erst jetzt laden: der Oeffner entsteht beim Laden
    umgebung(ENTWURF_DIENST_URL=gegenstelle.url)
    assert server._entwurf("GET", "/health") == {}
    gegenstelle.status, gegenstelle.koepfe = 302, {"Location": gegenstelle.url + "/fremd", "Content-Length": "2"}
    assert scheitert(server) == "entwurfsdienst_error: status=302"
    assert [weg for _, weg, _, _ in gegenstelle.anfragen] == ["/health", "/health"]


GESTUECKELT = {"Transfer-Encoding": "chunked"}


@pytest.mark.parametrize("status, inhalt, koepfe, erwartet", [
    (404, b'{"fehler": "Losbude"}', {}, UNBEKANNT),
    *((404, fremd, {}, "entwurfsdienst_error: status=404") for fremd in (
        b"", b"{}", b"Losbude", b'["fehler"]', b'{"fehler": 1}', b"\xff", b'{"fehler": "' + b"x" * 1_100_000 + b'"}')),
    (404, b"zz\r\n{}\r\n", GESTUECKELT, "entwurfsdienst_error: status=404"),
    (401, b'{"fehler": "Losbude"}', {}, "entwurfsdienst_error: status=401"),
    (500, b"Losbude", {}, "entwurfsdienst_error: status=500"),
    (200, b"Losbude", {}, "entwurfsdienst_invalid_response"),
    (200, b"[]", {}, "entwurfsdienst_invalid_response"),
    (200, b"\xff{}", {}, "entwurfsdienst_invalid_response"),
    (200, b"[" * 100_000, {}, "entwurfsdienst_invalid_response"),
    (200, b'{"a": "' + b"x" * 1_100_000 + b'"}', {}, "entwurfsdienst_invalid_response"),
    (200, b"-1\r\n{}\r\n", GESTUECKELT, "entwurfsdienst_invalid_response"),
    (200, b"zz\r\n{}\r\n", GESTUECKELT, "entwurfsdienst_invalid_response"),
], ids=["404", *(f"404-fremd-{n}" for n in range(8)), "401", "500", "text", "liste", "kein-utf8", "tief",
        "gross", "negativ", "kaputt"])
def test_antworten_werden_zu_fehlercodes(server, umgebung, gegenstelle, status, inhalt, koepfe, erwartet):
    umgebung(ENTWURF_DIENST_URL=gegenstelle.url)
    gegenstelle.status, gegenstelle.inhalt, gegenstelle.koepfe = status, inhalt, koepfe
    assert scheitert(server, "POST", "/auftraege", {"beschreibung": "Losbude"}) == erwartet


@pytest.mark.parametrize("wert", ["", "  "])
def test_schluessel_fehlt(server, umgebung, wert):
    umgebung(ENTWURF_SCHLUESSEL=wert)
    assert scheitert(server) == "configuration_error: ENTWURF_SCHLUESSEL must be set"


@pytest.mark.parametrize("wert", [
    "zu-kurz", "mit leerzeichen darin", "zwei-zeilen-text\nzwei-zeilen-text", "schlüssel-mit-umlaut"])
def test_unbrauchbarer_schluessel_steht_nicht_im_fehler(server, umgebung, wert):
    umgebung(ENTWURF_SCHLUESSEL=wert)
    meldung = scheitert(server)
    assert meldung.startswith("configuration_error: ENTWURF_SCHLUESSEL ") and wert not in meldung


def test_schluessel_aus_datei_geht_vor(server, umgebung, gegenstelle, tmp_path):
    datei = tmp_path / "geheim.txt"
    datei.write_bytes(b"\xef\xbb\xbf  schluessel-aus-der-datei\r\n")
    umgebung(ENTWURF_DIENST_URL=gegenstelle.url, ENTWURF_SCHLUESSEL_FILE=datei)
    server._entwurf("GET", "/health")
    assert gegenstelle.anfragen[0][2]["X-Entwurf-Key"] == "schluessel-aus-der-datei"


@pytest.mark.parametrize("inhalt", [None, b"", b"\r\n", "schluessel-aus-der-datei".encode("utf-16")],
                         ids=["fehlt", "leer", "zeilenende", "utf16"])
def test_unbrauchbare_schluesseldatei(server, umgebung, tmp_path, inhalt):
    datei = tmp_path / "geheim.txt"
    if inhalt is not None:
        datei.write_bytes(inhalt)
    umgebung(ENTWURF_SCHLUESSEL_FILE=datei)  # ENTWURF_SCHLUESSEL ist gesetzt und gilt trotzdem nicht
    meldung = scheitert(server)
    assert meldung.startswith("configuration_error: ENTWURF_SCHLUESSEL_FILE ") and "geheim.txt" not in meldung


def test_aenderung_id_reist_als_kopf_zur_datenbank(server, entwurf, gegenstelle, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", gegenstelle.url)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "probe")
    karte = prototyp("fehler")
    antworten = iter([[{"id": BUBBLE, "title": "Stadtfest"}], [papier(), karte], [karte], [karte]])
    echt = server._request

    def request(*args, **kwargs):
        gegenstelle.inhalt = json.dumps(next(antworten)).encode()
        return echt(*args, **kwargs)

    monkeypatch.setattr(server, "_request", request)
    rufen(server, aenderung_id="plan_7")
    assert [(methode, koepfe["X-Aenderung-Id"]) for methode, _, koepfe, _ in gegenstelle.anfragen] == [
        ("GET", None), ("GET", None), ("GET", None), ("PATCH", "plan_7")]
    assert "plan_7" not in json.dumps(entwurf.rufe)


ZAEHLER = '''
class Entscheidung:
    erlaubt, grund = True, "ok"

def pruefen(agent, **_):
    return Entscheidung()

def buchen(agent, ergebnis, dauer_s, **_):
    pass
'''


def test_ganzer_weg_mit_echtem_dienst(server, mit, umgebung, monkeypatch, tmp_path):
    from spaces.entwurf.dienst import Dienst
    from spaces.entwurf.einstellungen import Einstellungen
    from spaces.entwurf.tests.platzhalter import Platzhalter

    zaehler, schluessel = tmp_path / "ersatz_zaehler.py", tmp_path / "schluessel.txt"
    zaehler.write_text(ZAEHLER, encoding="utf-8")
    schluessel.write_text(SCHLUESSEL, encoding="utf-8")
    monkeypatch.setenv("VIBEMIND_BUDGET_MODUL", str(zaehler))
    db = mit(*notizen(), papier())
    with Platzhalter() as werkzeug:
        werkzeug.ergebnis[".claude/settings.json"] = b"{}"
        dienst = Dienst(Einstellungen(
            schluessel=SCHLUESSEL, werkzeug_token=werkzeug.token, werkzeug_url=werkzeug.url, daten=tmp_path / "daten",
            port_steuerung=0, port_auslieferung=0, marke="", marketing_url="http://127.0.0.1:9",
            aussehen_schluessel=""), pause_s=0.01)
        try:
            dienst.starten()
            umgebung(ENTWURF_DIENST_URL=f"http://127.0.0.1:{dienst.ports[0]}", ENTWURF_SCHLUESSEL_FILE=schluessel)
            bestellt = rufen(server)
            assert bestellt["neu_bestellt"] is True
            assert db.karten[KARTE]["content"] == KARTENTEXT

            ende = time.monotonic() + 15
            while server._entwurf(*gezeigt(bestellt["auftrag"]))["stand"] in ("wartet", "baut"):
                assert time.monotonic() < ende, "nicht rechtzeitig fertig"
                time.sleep(0.01)
            fertig = rufen(server)
            assert (fertig["auftrag"], fertig["stand"]) == (bestellt["auftrag"], "fertig")
            assert (fertig["hinweise"], fertig["bewertung_veraltet"]) == (1, False)
            karte = db.karten[KARTE]
            assert karte["content"] == KARTENTEXT
            assert (karte["metadata"]["stand"], karte["metadata"]["ohne_markenaussehen"]) == ("fertig", True)
            assert karte["metadata"]["fassung"] == 1 and ist_jetzt(karte["metadata"]["stand_am"])
            assert [methode for methode, _ in db.geschrieben] == ["POST", "PATCH"]

            anfrage = urllib.request.Request(f"http://127.0.0.1:{dienst.ports[1]}/{karte['metadata']['auftrag']}/",
                                             headers={"Sec-Fetch-Dest": "iframe"})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(anfrage, timeout=10) as antwort:
                assert antwort.read() == werkzeug.ergebnis["index.html"]
            assert PAPIERTEXT in werkzeug.laeufe["lauf-1"]["text"]
            assert scheitert(server, *gezeigt(ZWEI)) == UNBEKANNT

            laeufe = len(werkzeug.laeufe)
            karte["metadata"] = {**karte["metadata"], "stand": "baut", "fassung": 0}  # wie seit dem Bestellen
            assert nachsehen(server)["stand"] == "fertig"
            assert db.karten[KARTE]["metadata"]["fassung"] == 1
            assert len(werkzeug.laeufe) == laeufe  # nachgesehen, nicht gebaut
        finally:
            dienst.beenden()
        zuletzt = db.karten[KARTE]["metadata"]["stand_am"]
        assert nachsehen(server) == {"karte": KARTE, "stand": "unbekannt", "stand_am": zuletzt, "geschrieben": True}
