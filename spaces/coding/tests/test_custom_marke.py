"""Custom Spaces gehoeren der Marke, die sie uebernimmt (Welle 1a, Aufgabe 5).

Kein Gitea, keine VM, kein OpenFang: die Schritte sind nachgemacht. Der Zugangsdienst ist ein lokaler Ersatz-Server,
die Auskunft des Einlasses ist nachgestellt. Alle Werte sind erfunden.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pytest

from spaces.coding import abnahme, custom_ablage, custom_space, dienst, engine_huelle, pipeline, zugang_bereiche
from spaces.zugang import einlass as einlass_modul

ADRESSE_AUSKUNFT = "https://zugang.example.invalid"
HEIM = "vibemind"
UEBER = "plattform"
WERT = "vmk_anmeldung" + "x" * 30
SCHLUESSEL = "vmk_coding" + "s" * 33
SATZ_FREMD = "Dieser Space gehört einer anderen Marke."


# --- Ersatz des Zugangsdienstes (Bereiche) ----------------------------------------------------------

class Zugang:
    """Lokaler Ersatz fuer POST/DELETE /v1/verwaltung/{org}/bereiche/{kennung}: fuehrt je Marke eine Liste."""

    def __init__(self) -> None:
        self.anfragen: List[Tuple[str, str]] = []
        self.bereiche: Dict[str, List[str]] = {}
        self.status = 200
        ersatz = self

        class Behandler(BaseHTTPRequestHandler):
            def _antworten(self) -> None:
                ersatz.anfragen.append((self.command, self.path))
                teile = self.path.strip("/").split("/")   # v1 verwaltung <org> bereiche <kennung>
                liste = ersatz.bereiche.setdefault(teile[2], [])
                if ersatz.status == 200:
                    if self.command == "POST" and teile[4] not in liste:
                        liste.append(teile[4])
                    if self.command == "DELETE" and teile[4] in liste:
                        liste.remove(teile[4])
                roh = json.dumps({"bereiche": liste} if ersatz.status == 200 else {"detail": "nein"}).encode()
                self.send_response(ersatz.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            do_POST = do_DELETE = _antworten  # noqa: N815

            def log_message(self, *_a: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Behandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.adresse = f"http://127.0.0.1:{self.server.server_address[1]}"


@pytest.fixture(autouse=True)
def _umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODING_PIPELINE_DIR", str(tmp_path / "auftraege"))
    monkeypatch.setenv("CODING_WORKSPACE_ROOT", str(tmp_path / "arbeit"))
    monkeypatch.setenv("CODING_CUSTOM_AN", "1")
    monkeypatch.setenv("CODING_CUSTOM_ADRESSE", "100.64.0.1")
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    for name in ("VIBEMIND_ZUGANG_STUFE_CODING", "VIBEMIND_ZUGANG_ORGANISATION", "VIBEMIND_ZUGANG_UEBER",
                 "CODING_DIENST_SCHLUESSEL"):
        monkeypatch.delenv(name, raising=False)
    datei = tmp_path / "coding-zugang.schluessel"
    datei.write_text(SCHLUESSEL, encoding="utf-8")
    monkeypatch.setenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL, str(datei))


@pytest.fixture
def zugang(monkeypatch: pytest.MonkeyPatch) -> Iterator[Zugang]:
    z = Zugang()
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", z.adresse)
    yield z
    z.server.shutdown()
    z.server.server_close()


class Schritte(custom_space.Schritte):
    """Gitea, VM, OpenFang und Gehirn nachgemacht; die Bereiche gehen echt an den Ersatz des Zugangsdienstes."""

    def __init__(self) -> None:
        super().__init__()
        self.gesehen: List[str] = []
        self.repo_sichern = lambda kennung, titel: self.gesehen.append("repo_sichern")
        self.naechste_marke = lambda kennung: "v1"
        self.hochladen = lambda ziel, kennung, marke, auftrag_id: "abc123"
        self.bauen = lambda ziel, kennung, marke: self.gesehen.append("bauen")
        self.starten = lambda kennung, marke, adresse, port: self.gesehen.append("starten")
        self.antwortet = lambda adresse, port: None
        self.entfernen = lambda kennung: self.gesehen.append("entfernen")
        self.anbinden = lambda *a: {"integration": "x", "agent": "y", "agent_id": "z"}
        self.abbinden = lambda kennung: None
        self.gehirn_aufnehmen = lambda kennung: {"frei": True, "treffer": 1}
        self.gehirn_entfernen = lambda kennung: None


@pytest.fixture
def schritte() -> Schritte:
    return Schritte()


def _auftrag(auftrag_id: str = "c-marke-0001", kennung: str = "leseliste", titel: str = "Leseliste",
             org: Optional[str] = None) -> str:
    """Ein fertiger, gepruefter Auftrag der Form Space; ``org`` die Marke, der er gehoert (ohne: vibemind)."""
    projekt = pipeline.arbeitswurzel() / auftrag_id
    out = projekt / "out"
    out.mkdir(parents=True, exist_ok=True)
    (out / engine_huelle.STATUS_DATEI).write_bytes(b'{"status": "completed"}')
    (projekt / "tasks").mkdir(exist_ok=True)
    (projekt / "tasks" / "e1-tasks.json").write_text(json.dumps({"tasks": [
        {"type": "build", "status": "completed"}, {"type": "verify", "status": "completed"}]}), encoding="utf-8")
    daten = {
        "id": auftrag_id, "art": "engine", "titel": titel, "herkunft": "test", "angelegt": 1.0,
        "zustand": pipeline.FERTIG, "stufe": "abschluss", "projektordner": str(projekt), "zielordner": str(out),
        "pakete": [{"paket": "P1", "titel": "Anlegen", "epic": "E1"}],
        "abnahme_noetig": True, "abnahme": abnahme.urteil([], "gruen", [], "space-form"),
        "form": "space", "space_kennung": kennung,
        "pruefung": {"zustand": "fertig_zum_testen", "runde": 1, "runden": [], "satz": ""},
    }
    if org is not None:
        daten["org"] = org
    pipeline.auftragsordner().mkdir(parents=True, exist_ok=True)
    (pipeline.auftragsordner() / f"{auftrag_id}.json").write_text(json.dumps(daten), encoding="utf-8")
    return auftrag_id


def _laeuft(kennung: str, org: Optional[str], port: int = 6201, **mehr: Any) -> None:
    felder: Dict[str, Any] = dict(titel=kennung.capitalize(), port=port, zustand="laeuft", marke="v1",
                                  url=f"http://100.64.0.1:{port}/", auftrag="c-alt-0001")
    if org is not None:
        felder["org"] = org
    felder.update(mehr)
    custom_ablage.setzen(kennung, **felder)


# --- Dienst: Einlass mit Marke ---------------------------------------------------------------------

def _auskunft(slug: str) -> Tuple[int, bytes]:
    return 200, json.dumps({"organization": {"id": "o-" + slug, "slug": slug, "art": "marke", "ueber": UEBER},
                            "subject": {"kind": "member", "id": "m-1"},
                            "access": {"spaces": ["projects"], "blocked": None}}).encode()


def _einlass(stufe: str, organisation: str = HEIM, **antworten: Tuple[int, bytes]) -> None:
    def holen(_adresse: str, org: str, _wert: str) -> Tuple[int, bytes]:
        return antworten.get(org, (403, b"{}"))

    dienst.einlass_setzen(einlass_modul.Einlass(
        einlass_modul.Einstellungen("coding", stufe, ADRESSE_AUSKUNFT, organisation, UEBER), holen=holen))


@pytest.fixture
def laufend() -> Iterator[str]:
    server = dienst.server(0, dienst.Aufsicht())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    yield url
    server.shutdown()
    server.server_close()
    dienst.einlass_setzen(None)


def _frage(url: str, daten: Optional[Dict[str, Any]] = None, marke: Optional[str] = None,
           seite: bool = False) -> Tuple[int, Any]:
    koepfe = {"Authorization": "Bearer " + WERT}
    if marke is not None:
        koepfe[einlass_modul.KOPF_ORGANISATION] = marke
    if seite:
        koepfe.update({"Origin": url.split("/seite")[0], dienst.KOPF_SEITE: dienst.SEITEN_ZUFALL,
                       "Sec-Fetch-Site": "same-origin"})
    koerper = json.dumps(daten).encode() if daten is not None else None
    if koerper is not None:
        koepfe["Content-Type"] = "application/json"
    anfrage = urllib.request.Request(url, data=koerper, headers=koepfe, method="POST" if koerper else "GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=10) as antwort:  # noqa: S310 - lokale Adresse
            return antwort.status, json.loads(antwort.read() or b"null")
    except urllib.error.HTTPError as fehler:
        return fehler.code, json.loads(fehler.read() or b"null")


@pytest.fixture
def synchron(monkeypatch: pytest.MonkeyPatch, schritte: Schritte) -> None:
    """Der Dienst ruft die echten Ablaeufe, aber im Vordergrund und mit den nachgemachten Schritten."""
    echt_b, echt_e = custom_space.befoerdern, custom_space.entfernen
    monkeypatch.setattr(dienst.custom_space, "befoerdern",
                        lambda auftrag, **kw: echt_b(auftrag, im_hintergrund=False, schritte=schritte, **kw))
    monkeypatch.setattr(dienst.custom_space, "entfernen",
                        lambda kennung, **kw: echt_e(kennung, im_hintergrund=False, schritte=schritte, **kw))


def test_uebernehmen_mit_kopf_markeb_setzt_org(laufend: str, zugang: Zugang, synchron: None) -> None:
    _einlass("scharf", vibemind=_auskunft(HEIM), markeb=_auskunft("markeb"))
    auftrag = _auftrag(org="markeb")
    status, antwort = _frage(laufend + "/seite/custom/befoerdern", {"auftrag": auftrag}, marke="markeb", seite=True)
    assert status == 202 and antwort["zustand"] == "laeuft" and antwort["org"] == "markeb"
    assert custom_ablage.eintrag("leseliste")["org"] == "markeb"
    assert zugang.anfragen == [("POST", "/v1/verwaltung/markeb/bereiche/custom-leseliste")]


def test_uebernehmen_ohne_kopf_setzt_vibemind(laufend: str, zugang: Zugang, synchron: None) -> None:
    _einlass("scharf", vibemind=_auskunft(HEIM))
    status, antwort = _frage(laufend + "/seite/custom/befoerdern", {"auftrag": _auftrag()}, seite=True)
    assert status == 202 and antwort["org"] == HEIM
    assert zugang.anfragen == [("POST", "/v1/verwaltung/vibemind/bereiche/custom-leseliste")]


def test_ohne_eingestellte_organisation_gilt_vibemind(laufend: str, zugang: Zugang, synchron: None) -> None:
    """Festlegung: ist die Organisation des Coding-Dienstes leer, gehoert ein neuer Space der Marke vibemind."""
    _einlass("aus", organisation="")
    status, antwort = _frage(laufend + "/seite/custom/befoerdern", {"auftrag": _auftrag()}, seite=True)
    assert status == 202 and antwort["org"] == HEIM
    assert _frage(laufend + "/api/custom", marke=HEIM)[0] == 200


def test_neue_fassung_aus_anderer_marke_409(laufend: str, zugang: Zugang, synchron: None,
                                           schritte: Schritte, tmp_path: Path) -> None:
    _einlass("scharf", vibemind=_auskunft(HEIM), markeb=_auskunft("markeb"))
    auftrag = _auftrag(org="markeb")    # ein eigener Auftrag von markeb, mit der Kennung eines Space von vibemind
    _laeuft("leseliste", HEIM)
    vorher = (tmp_path / "custom-spaces.json").read_bytes()
    status, antwort = _frage(laufend + "/seite/custom/befoerdern", {"auftrag": auftrag}, marke="markeb", seite=True)
    assert status == 409 and antwort == {"error": "custom", "satz": SATZ_FREMD}
    assert (tmp_path / "custom-spaces.json").read_bytes() == vorher
    assert schritte.gesehen == [] and zugang.anfragen == []


@pytest.mark.parametrize("org", [None, HEIM])
def test_neue_fassung_eines_eintrags_ohne_org_gehoert_vibemind(org: Optional[str], zugang: Zugang,
                                                              schritte: Schritte) -> None:
    """Bestand ohne ``org`` ist ein Space von vibemind: vibemind darf eine neue Fassung bringen, markeb nicht (auch
    nicht mit einem eigenen Auftrag derselben Kennung)."""
    auftrag = _auftrag()
    von_b = _auftrag("c-marke-0002", org="markeb")
    _laeuft("leseliste", org)
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")
    eintrag = custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte, org=HEIM)
    assert eintrag["zustand"] == "laeuft" and eintrag["org"] == HEIM


def test_fremde_marke_uebernimmt_auch_keinen_gescheiterten_eintrag(zugang: Zugang, schritte: Schritte) -> None:
    auftrag = _auftrag(org="markeb")
    custom_ablage.setzen("leseliste", titel="L", port=6201, zustand="gescheitert", org=HEIM, satz="x")
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(auftrag, im_hintergrund=False, schritte=schritte, org="markeb")
    assert custom_ablage.eintrag("leseliste")["satz"] == "x"


def test_entfernen_aus_anderer_marke_404(laufend: str, zugang: Zugang, synchron: None, schritte: Schritte,
                                        tmp_path: Path) -> None:
    _einlass("scharf", vibemind=_auskunft(HEIM), markeb=_auskunft("markeb"))
    _laeuft("leseliste", HEIM)
    vorher = (tmp_path / "custom-spaces.json").read_bytes()
    status, antwort = _frage(laufend + "/seite/custom/entfernen", {"kennung": "leseliste"}, marke="markeb",
                             seite=True)
    assert status == 404 and antwort == {"error": "custom", "satz": "Den Space leseliste gibt es nicht."}
    assert (tmp_path / "custom-spaces.json").read_bytes() == vorher
    assert schritte.gesehen == [] and zugang.anfragen == []
    # einen Space, den es gar nicht gibt, sieht die Anfrage genauso
    status, antwort = _frage(laufend + "/seite/custom/entfernen", {"kennung": "gibtsnicht"}, marke="markeb",
                             seite=True)
    assert status == 404 and antwort["satz"] == "Den Space gibtsnicht gibt es nicht."


def test_custom_liste_zeigt_nur_spaces_der_eigenen_marke(laufend: str, zugang: Zugang) -> None:
    """Der einzige lesende Custom-Weg der Seite ist ``/api/custom``: ein Space einer anderen Marke steht dort nicht
    (fuer die Anfrage gibt es ihn nicht), ein Eintrag ohne ``org`` nur fuer vibemind."""
    _einlass("scharf", vibemind=_auskunft(HEIM), markeb=_auskunft("markeb"))
    _laeuft("leseliste", "markeb", 6201)
    _laeuft("altbestand", None, 6202)
    _laeuft("kaputtemarke", "Marke B", 6203)
    status, antwort = _frage(laufend + "/api/custom", marke="markeb")
    assert status == 200 and [e["kennung"] for e in antwort["spaces"]] == ["leseliste"]
    status, antwort = _frage(laufend + "/api/custom")
    assert status == 200 and [e["kennung"] for e in antwort["spaces"]] == ["altbestand"]
    assert custom_space.liste("andere") == []


@pytest.mark.parametrize("stufe", ["aus", "melden"])
def test_fremde_marke_ohne_erlaubnis_403(laufend: str, zugang: Zugang, monkeypatch: pytest.MonkeyPatch,
                                        stufe: str) -> None:
    """Ohne Auskunft fuer genau diese Marke (aus: keine Auskunft; melden: nur der bisherige Weg) nie die Daten
    der eingestellten Marke, sondern 403."""
    _einlass(stufe, vibemind=_auskunft(HEIM))
    _laeuft("leseliste", HEIM)
    monkeypatch.setattr(dienst.custom_space, "befoerdern", lambda *a, **k: pytest.fail("darf nicht laufen"))
    monkeypatch.setattr(dienst.custom_space, "entfernen", lambda *a, **k: pytest.fail("darf nicht laufen"))
    status, antwort = _frage(laufend + "/api/custom", marke="markeb")
    assert status == 403 and antwort == {"error": "kein_zugang"}
    assert _frage(laufend + "/seite/custom/befoerdern", {"auftrag": "c"}, marke="markeb", seite=True)[0] == 403
    assert _frage(laufend + "/seite/custom/entfernen", {"kennung": "leseliste"}, marke="markeb", seite=True)[0] == 403
    assert _frage(laufend + "/api/custom", marke="Marke B")[0] == 403      # ungueltiger Kopf
    assert _frage(laufend + "/api/custom")[0] == 200                       # ohne Kopf wie bisher
    assert zugang.anfragen == []


def test_zugang_gibt_die_organisation_der_anfrage() -> None:
    _einlass("scharf", vibemind=_auskunft(HEIM), markeb=_auskunft("markeb"))
    assert dienst.zugang("/api/custom", "Bearer " + WERT, seite=False) == (None, HEIM)
    assert dienst.zugang("/api/custom", "Bearer " + WERT, seite=False, org_kopf="markeb") == (None, "markeb")
    abgelehnt, org = dienst.zugang("/api/custom", "Bearer " + WERT, seite=False, org_kopf="andere")
    assert org is None and abgelehnt is not None and abgelehnt[0] == 403
    abgelehnt, org = dienst.zugang("/", "Bearer " + WERT, seite=True, org_kopf="andere")
    assert org is None and abgelehnt is not None and abgelehnt[0] == 403 and "text/html" in abgelehnt[1]
    dienst.einlass_setzen(None)


# --- Die Listen fuer App und Gehirn ---------------------------------------------------------------

def test_fuer_app_und_gehirn_tragen_org() -> None:
    vertrag = [{"name": "custom.leseliste.liste", "writes": False, "methode": "GET", "pfad": "/api/x",
                "parameter": []}]
    eintraege = [
        {"kennung": "leseliste", "titel": "L", "port": 6201, "zustand": "laeuft", "url": "http://100.64.0.1:6201/",
         "org": "markeb", "vertrag": vertrag},
        {"kennung": "altbestand", "titel": "A", "port": 6202, "zustand": "laeuft", "url": "http://100.64.0.1:6202/",
         "vertrag": vertrag},
        {"kennung": "kaputt", "titel": "K", "port": 6203, "zustand": "laeuft", "url": "http://100.64.0.1:6203/",
         "org": "Marke B", "vertrag": vertrag},
    ]
    assert [(e["id"], e["org"]) for e in custom_ablage.fuer_app(eintraege)] == [
        ("custom-leseliste", "markeb"), ("custom-altbestand", HEIM)]
    assert [(e["kennung"], e["org"]) for e in custom_ablage.fuer_gehirn(eintraege)] == [
        ("leseliste", "markeb"), ("altbestand", HEIM)]


# --- Bereiche im Zugangsdienst ----------------------------------------------------------------------

def test_laufender_space_wird_eingetragen(zugang: Zugang, schritte: Schritte) -> None:
    eintrag = custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert eintrag["zustand"] == "laeuft" and "bereich_offen" not in eintrag
    assert zugang.anfragen == [("POST", "/v1/verwaltung/markeb/bereiche/custom-leseliste")]
    assert zugang.bereiche == {"markeb": ["custom-leseliste"]}


def test_eingetragen_wird_erst_wenn_der_space_laeuft(zugang: Zugang, schritte: Schritte) -> None:
    schritte.antwortet = lambda adresse, port: "Keine Antwort von /health."
    eintrag = custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert eintrag["zustand"] == "gescheitert" and zugang.anfragen == []


def test_entfernen_traegt_aus(zugang: Zugang, schritte: Schritte) -> None:
    custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org="markeb")
    assert zugang.anfragen[-1] == ("DELETE", "/v1/verwaltung/markeb/bereiche/custom-leseliste")
    assert zugang.bereiche == {"markeb": []} and custom_ablage.eintrag("leseliste") is None
    assert custom_ablage.austragen_offen() == []


def test_zugang_nicht_erreichbar_markiert_bereich_offen(zugang: Zugang, schritte: Schritte,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIBEMIND_ZUGANG_URL", "http://127.0.0.1:9")   # niemand antwortet
    eintrag = custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert eintrag["zustand"] == "laeuft" and eintrag["bereich_offen"] is True
    assert custom_ablage.fuer_app(custom_ablage.lesen())[0]["id"] == "custom-leseliste"


@pytest.mark.parametrize("status", [404, 500])
def test_ablehnung_des_zugangs_markiert_bereich_offen(zugang: Zugang, schritte: Schritte, status: int) -> None:
    zugang.status = status
    eintrag = custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert eintrag["zustand"] == "laeuft" and eintrag["bereich_offen"] is True


def test_ohne_schluesseldatei_bereich_offen_ohne_aufruf(zugang: Zugang, schritte: Schritte,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(zugang_bereiche.EINSTELLUNG_SCHLUESSEL)
    eintrag = custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert eintrag["zustand"] == "laeuft" and eintrag["bereich_offen"] is True and zugang.anfragen == []


def test_start_holt_offene_bereiche_nach(zugang: Zugang, schritte: Schritte) -> None:
    _laeuft("leseliste", "markeb", bereich_offen=True)
    _laeuft("altbestand", None, 6202, bereich_offen=True)
    custom_ablage.setzen("gescheitert", titel="G", port=6203, zustand="gescheitert", org="markeb")
    halt = threading.Event()
    halt.set()   # nur der erste Durchgang beim Start
    custom_space.nachholen_wache(halt, schritte=schritte)
    assert sorted(zugang.anfragen) == [("POST", "/v1/verwaltung/markeb/bereiche/custom-leseliste"),
                                       ("POST", "/v1/verwaltung/vibemind/bereiche/custom-altbestand")]
    assert "bereich_offen" not in custom_ablage.eintrag("leseliste")
    assert "bereich_offen" not in custom_ablage.eintrag("altbestand")


def test_nachholen_bleibt_offen_solange_der_zugang_nein_sagt(zugang: Zugang, schritte: Schritte) -> None:
    _laeuft("leseliste", "markeb", bereich_offen=True)
    zugang.status = 503
    assert custom_space.bereiche_nachholen(schritte=schritte) == []
    assert custom_ablage.eintrag("leseliste")["bereich_offen"] is True
    zugang.status = 200
    assert custom_space.bereiche_nachholen(schritte=schritte) == ["leseliste"]
    assert "bereich_offen" not in custom_ablage.eintrag("leseliste")


def test_nachholen_nicht_waehrend_eines_ablaufs(zugang: Zugang, schritte: Schritte) -> None:
    _laeuft("leseliste", "markeb", bereich_offen=True)
    with custom_space.als_laufend("leseliste"):
        assert custom_space.bereiche_nachholen(schritte=schritte) == []
    assert zugang.anfragen == []


def test_austragen_scheitert_wird_nachgeholt(zugang: Zugang, schritte: Schritte) -> None:
    custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    zugang.status = 503
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org="markeb")
    assert custom_ablage.eintrag("leseliste") is None              # der Space ist trotzdem weg
    assert custom_ablage.austragen_offen() == [{"org": "markeb", "kennung": "leseliste"}]
    zugang.status = 200
    assert custom_space.bereiche_nachholen(schritte=schritte) == ["leseliste"]
    assert zugang.bereiche == {"markeb": []} and custom_ablage.austragen_offen() == []


def test_neu_uebernommen_hebt_das_offene_austragen_auf(zugang: Zugang, schritte: Schritte) -> None:
    custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    zugang.status = 503
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org="markeb")
    zugang.status = 200
    custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    assert custom_ablage.austragen_offen() == []
    assert custom_space.bereiche_nachholen(schritte=schritte) == []
    assert zugang.bereiche == {"markeb": ["custom-leseliste"]}


def test_offenes_austragen_bleibt_beim_schreiben_der_liste_stehen(zugang: Zugang, schritte: Schritte) -> None:
    custom_ablage.austragen_vormerken("markeb", "leseliste")
    _laeuft("andere", HEIM)
    custom_ablage.loeschen("andere")
    assert custom_ablage.austragen_offen() == [{"org": "markeb", "kennung": "leseliste"}]


# --- Fix-Runde 1: Kennung, Absturz, Bestand, Austragen -------------------------------------------------------

def test_kennung_gehoert_fuer_immer_der_ersten_marke(zugang: Zugang, schritte: Schritte, tmp_path: Path) -> None:
    """Nach dem Entfernen ist der Eintrag weg, ``vergeben`` bleibt: markeb bekommt die Kennung von vibemind nie."""
    custom_space.befoerdern(_auftrag(), im_hintergrund=False, schritte=schritte, org=HEIM)
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org=HEIM)
    assert custom_ablage.eintrag("leseliste") is None
    assert custom_ablage.vergeben() == {"leseliste": HEIM}
    vorher = (tmp_path / "custom-spaces.json").read_bytes()
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(_auftrag("c-marke-0002", org="markeb"), im_hintergrund=False, schritte=schritte,
                                org="markeb")
    assert (tmp_path / "custom-spaces.json").read_bytes() == vorher
    # die erste Marke darf die Kennung wieder nehmen
    assert custom_space.befoerdern(_auftrag(), im_hintergrund=False, schritte=schritte, org=HEIM)["org"] == HEIM


def _vergeben_zeilen(tmp_path: Path) -> str:
    return (tmp_path / "custom-spaces-vergeben.jsonl").read_text(encoding="utf-8")


def test_vergeben_wird_einmal_aus_dem_bestand_angelegt_und_nur_angehaengt(tmp_path: Path) -> None:
    """Bestand (auch im Format von Fix-Runde 1 mit ``vergeben`` in der Zusatzdatei) fuellt die eigene Datei einmal:
    alter Schluessel zuerst, dann die Eintraege, dann ``austragen``. Danach wird nur angehaengt, nie ueberschrieben;
    der alte Schluessel verschwindet aus der Zusatzdatei."""
    datei = tmp_path / "custom-spaces.json"
    datei.write_text(json.dumps({"version": 1, "vergeben": {"frueher": "markc", "leseliste": "markd", "Boese": "x"},
                                 "austragen": [{"org": "marke", "kennung": "entfernt"}], "spaces": [
        {"kennung": "altbestand", "titel": "A", "port": 6201, "zustand": "laeuft", "url": "http://100.64.0.1:6201/"},
        {"kennung": "leseliste", "titel": "L", "port": 6202, "zustand": "gescheitert", "org": "markeb"},
        {"kennung": "kaputt", "titel": "K", "port": 6203, "zustand": "gescheitert", "org": "Marke B"}]}),
        encoding="utf-8")
    erwartet = {"frueher": "markc", "leseliste": "markd", "altbestand": HEIM, "entfernt": "marke"}
    assert custom_ablage.vergeben() == erwartet
    angelegt = _vergeben_zeilen(tmp_path)
    custom_ablage.loeschen("leseliste")
    assert "vergeben" not in json.loads(datei.read_text(encoding="utf-8"))
    custom_ablage.setzen("leseliste", titel="L", zustand="gescheitert", org=HEIM)   # ueberschreibt nichts
    custom_ablage.setzen("neu_space", titel="N", zustand="gescheitert", org="markeb")
    assert _vergeben_zeilen(tmp_path) == angelegt + '{"kennung":"neu_space","org":"markeb"}\n'   # nur angehaengt
    assert custom_ablage.vergeben() == {**erwartet, "neu_space": "markeb"}


def test_bei_doppelter_kennung_gilt_die_erste_zeile(tmp_path: Path) -> None:
    (tmp_path / "custom-spaces-vergeben.jsonl").write_text(
        '{"kennung":"leseliste","org":"vibemind"}\n{"kennung":"leseliste","org":"markeb"}\n', encoding="utf-8")
    assert custom_ablage.vergeben() == {"leseliste": HEIM}


@pytest.mark.parametrize("inhalt", ['{"kennung":"leseliste","org":"vibemind"}\n{kaputt\n',
                                    '{"kennung":"leseliste","org":"vibemind"}\n{"kennung":"x","org":"markeb"}\n',
                                    '{"kennung":"leseliste","org":"vibemind"}'])
def test_ungueltige_zeile_wird_nicht_ueberlesen(tmp_path: Path, inhalt: str) -> None:
    (tmp_path / "custom-spaces-vergeben.jsonl").write_text(inhalt, encoding="utf-8")
    with pytest.raises(ValueError):
        custom_ablage.vergeben()


def test_kaputte_zusatzdatei_verliert_keine_vergebene_kennung(zugang: Zugang, schritte: Schritte,
                                                                tmp_path: Path) -> None:
    """Fehlerweg 1: die Zusatzdatei ist kaputt und wird danach neu geschrieben (gesichert, leer begonnen). Die
    Kennung von vibemind bleibt fuer markeb gesperrt, auch wenn die Zusatzdatei ganz fehlt."""
    custom_space.befoerdern(_auftrag(), im_hintergrund=False, schritte=schritte, org=HEIM)
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org=HEIM)
    datei = tmp_path / "custom-spaces.json"
    datei.write_text('{"spaces": "kaputt"}', encoding="utf-8")
    custom_ablage.setzen("anderer", titel="A", zustand="gescheitert", org="markeb")   # Schreiben nach dem Fehler
    assert (tmp_path / "custom-spaces.json.kaputt").exists()
    von_b = _auftrag("c-marke-0002", org="markeb")
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")
    datei.unlink()
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")
    assert custom_ablage.eintrag("leseliste") is None


def test_lesefehler_der_kennungen_sperrt_befoerdern(zugang: Zugang, schritte: Schritte, tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Fehlerweg 2: die Datei der Kennungen ist nicht lesbar (Lesefehler oder kaputte Zeile). Befoerdern lehnt ab
    (``GRUND_LESEN``), nichts wird geschrieben, keine Kennung vergeben; danach gilt die alte Zeile weiter."""
    custom_space.befoerdern(_auftrag(), im_hintergrund=False, schritte=schritte, org=HEIM)
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org=HEIM)
    zeilen = tmp_path / "custom-spaces-vergeben.jsonl"
    vorher, zeilen_vorher = (tmp_path / "custom-spaces.json").read_bytes(), zeilen.read_bytes()
    von_b = _auftrag("c-marke-0002", org="markeb")
    echt = Path.read_text

    def gesperrt(self: Path, *a: Any, **k: Any) -> str:
        if self.name == zeilen.name:
            raise PermissionError("geteilt")
        return echt(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", gesperrt)
    schritte.gesehen.clear()
    with pytest.raises(custom_space.CustomFehler, match="nicht lesbar"):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")
    monkeypatch.setattr(Path, "read_text", echt)
    zeilen.write_bytes(zeilen_vorher + b"{kaputt\n")
    with pytest.raises(custom_space.CustomFehler, match="nicht lesbar"):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")
    assert (tmp_path / "custom-spaces.json").read_bytes() == vorher and schritte.gesehen == []
    zeilen.write_bytes(zeilen_vorher)
    with pytest.raises(custom_space.CustomFehler, match=SATZ_FREMD):
        custom_space.befoerdern(von_b, im_hintergrund=False, schritte=schritte, org="markeb")


def test_absturz_nach_laeuft_laesst_bereich_offen_stehen(zugang: Zugang, schritte: Schritte,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """``laeuft`` und ``bereich_offen`` kommen in einem Schreiben: stirbt der Dienst davor, holt der Start es nach."""
    def absturz(*_a: Any) -> bool:
        raise SystemExit("Absturz zwischen laeuft und Bereich")

    echt = custom_space._bereich_eintragen
    monkeypatch.setattr(custom_space, "_bereich_eintragen", absturz)
    with pytest.raises(SystemExit):
        custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    eintrag = custom_ablage.eintrag("leseliste")
    assert eintrag["zustand"] == "laeuft" and eintrag["bereich_offen"] is True and zugang.anfragen == []
    monkeypatch.setattr(custom_space, "_bereich_eintragen", echt)
    custom_space._aktiv.pop("leseliste", None)    # der abgestuerzte Prozess haette keine Marke hinterlassen
    assert custom_space.bereiche_nachholen(schritte=Schritte()) == ["leseliste"]
    assert zugang.bereiche == {"markeb": ["custom-leseliste"]}


def test_start_traegt_einmal_jeden_laufenden_space_ein(zugang: Zugang, schritte: Schritte,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Bestand von vor den Bereichen (ohne ``bereich_offen``) kommt beim ersten Durchgang hinein, danach nur Offenes."""
    _laeuft("leseliste", "markeb", 6201)
    _laeuft("altbestand", None, 6202)
    custom_ablage.setzen("gescheitert", titel="G", port=6203, zustand="gescheitert", org="markeb")
    zugang.bereiche = {"markeb": ["custom-leseliste"]}     # schon drin: wiederholbar, bleibt einmal drin
    halt = threading.Event()
    runden = iter([False, True])
    monkeypatch.setattr(halt, "wait", lambda _t: next(runden))
    custom_space.nachholen_wache(halt, takt=0, schritte=schritte, bereiche_takt=0)
    posts = [a for a in zugang.anfragen if a[0] == "POST"]
    assert sorted(posts) == [("POST", "/v1/verwaltung/markeb/bereiche/custom-leseliste"),
                             ("POST", "/v1/verwaltung/vibemind/bereiche/custom-altbestand")]   # nur im ersten
    assert zugang.bereiche == {"markeb": ["custom-leseliste"], "vibemind": ["custom-altbestand"]}


def test_start_wiederholt_den_bestand_wenn_die_liste_nicht_lesbar_war(zugang: Zugang, schritte: Schritte,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    _laeuft("altbestand", None, 6201)
    echt = custom_ablage.austragen_offen
    versuche = iter([OSError("gesperrt")])

    def offen() -> List[Dict[str, str]]:
        fehler = next(versuche, None)
        if fehler is not None:
            raise fehler
        return echt()

    monkeypatch.setattr(custom_ablage, "austragen_offen", offen)
    halt = threading.Event()
    runden = iter([False, True])
    monkeypatch.setattr(halt, "wait", lambda _t: next(runden))
    custom_space.nachholen_wache(halt, takt=0, schritte=schritte, bereiche_takt=0)
    assert zugang.anfragen == [("POST", "/v1/verwaltung/vibemind/bereiche/custom-altbestand")]   # im zweiten


def test_austragen_nicht_vormerkbar_behaelt_den_eintrag(zugang: Zugang, schritte: Schritte,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """S2: weder ausgetragen noch vorgemerkt: der Eintrag bleibt (gescheitert, ``aufraeumen_offen``) und haelt die
    Austragung fest; ein neues "Space entfernen" holt sie nach."""
    custom_space.befoerdern(_auftrag(org="markeb"), im_hintergrund=False, schritte=schritte, org="markeb")
    zugang.status = 503

    def voll(org: str, kennung: str) -> None:
        raise OSError("Datentraeger voll")

    monkeypatch.setattr(custom_ablage, "austragen_vormerken", voll)
    with pytest.raises(custom_space.CustomFehler, match="noch in ihren Bereichen"):
        custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org="markeb")
    eintrag = custom_ablage.eintrag("leseliste")
    assert eintrag["zustand"] == "gescheitert" and eintrag["aufraeumen_offen"] is True
    assert custom_ablage.austragen_offen() == [] and zugang.bereiche == {"markeb": ["custom-leseliste"]}
    zugang.status = 200
    custom_space.entfernen("leseliste", im_hintergrund=False, schritte=schritte, org="markeb")
    assert custom_ablage.eintrag("leseliste") is None and zugang.bereiche == {"markeb": []}


def test_offene_austragung_faellt_nur_fuer_einen_laufenden_space_derselben_marke(zugang: Zugang,
                                                                                schritte: Schritte) -> None:
    custom_ablage.austragen_vormerken("markeb", "leseliste")
    zugang.bereiche = {"markeb": ["custom-leseliste"]}
    custom_ablage.setzen("leseliste", titel="L", port=6201, zustand="gescheitert", org="markeb",
                         aufraeumen_offen=True)
    assert custom_space.bereiche_nachholen(schritte=schritte) == ["leseliste"]   # gescheitert: wird ausgetragen
    assert zugang.bereiche == {"markeb": []} and custom_ablage.austragen_offen() == []
    custom_ablage.austragen_vormerken("markeb", "leseliste")
    _laeuft("leseliste", "markeb", 6201)
    zugang.anfragen.clear()
    assert custom_space.bereiche_nachholen(schritte=schritte) == []              # laeuft: nur verworfen
    assert custom_ablage.austragen_offen() == [] and zugang.anfragen == []


# --- Grenze -----------------------------------------------------------------------------------------

def test_grenze_drei_bleibt_ueber_alle_marken(zugang: Zugang, schritte: Schritte) -> None:
    _laeuft("erster", HEIM, 6201)
    _laeuft("zweiter", HEIM, 6202)
    _laeuft("dritter", "markeb", 6203)
    with pytest.raises(custom_space.CustomFehler, match="Es laufen schon 3 eigene Spaces"):
        custom_space.befoerdern(_auftrag(org="markc"), im_hintergrund=False, schritte=schritte, org="markc")
    assert custom_ablage.eintrag("leseliste") is None and schritte.gesehen == []
