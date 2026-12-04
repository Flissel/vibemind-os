"""Tests fuer openfang_anbindung: Integration und Agent eines Space in OpenFang - das Netz ist nachgemacht."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

from spaces.coding import openfang_anbindung as oa

MODELL = '[model]\nprovider = "beispiel"\nmodel = "beispiel-modell"\nbase_url = "http://127.0.0.1:9/v1"\n'
VORSCHAU = {"name": "Notizen", "auftrag": "Hilft bei Notizen.\nZweite \"Zeile\".",
            "werkzeuge": [{"name": "notiz-liste", "schreibt": False}, {"name": "notiz_neu", "schreibt": True}]}
SCHLUESSEL = "geheim-schluessel-xyz"


class Fake:
    """Nachgemachtes ``senden``: Antworten je (Methode, Pfad) aus ``antworten``; jeder Aufruf wird gemerkt."""

    def __init__(self, antworten: Optional[Dict[Tuple[str, str], Any]] = None) -> None:
        self.aufrufe: List[Tuple[str, str, Any]] = []
        self.antworten = antworten or {}

    def __call__(self, methode: str, pfad: str, koerper: Any = None) -> Tuple[Optional[int], str]:
        self.aufrufe.append((methode, pfad, koerper))
        antwort = self.antworten.get((methode, pfad))
        if isinstance(antwort, list):
            antwort = antwort.pop(0) if len(antwort) > 1 else antwort[0]
        if antwort is None:
            antwort = {("POST", "/api/agents"): (201, json.dumps({"agent_id": "a-123", "name": "space-notizen"})),
                       ("GET", "/api/agents"): (200, "[]"),
                       ("POST", "/api/integrations/add"): (201, "{}"),
                       ("POST", "/api/integrations/reload"): (200, "{}")}.get((methode, pfad), (200, "{}"))
        return antwort

    def schritte(self) -> List[Tuple[str, str]]:
        return [(m, p) for m, p, _ in self.aufrufe]


@pytest.fixture
def umgebung(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    vorlagen = tmp_path / "vorlagen"
    vorlagen.mkdir()
    modell = tmp_path / "modell.toml"
    modell.write_text(MODELL, encoding="utf-8")
    monkeypatch.setenv("CODING_OPENFANG_VORLAGEN", str(vorlagen))
    monkeypatch.setenv("CODING_SPACE_AGENT_MODELL", str(modell))
    monkeypatch.delenv("OPENFANG_URL", raising=False)
    monkeypatch.delenv("OPENFANG_API_KEY", raising=False)
    return vorlagen


def test_namen() -> None:
    assert oa.integration_id("notizen") == "custom-notizen"
    assert oa.agent_name("notizen") == "space-notizen"
    assert oa.voller_name("notizen", "Notiz-Liste") == "mcp_custom_notizen_notiz_liste"
    # OpenFang erlaubt in Vorlagen-Kennungen nur a-z, 0-9 und "-"; der Unterstrich der Kennung wird zu "-"
    assert oa.integration_id("meine_notizen") == "custom-meine-notizen"
    assert oa.voller_name("meine_notizen", "liste") == "mcp_custom_meine_notizen_liste"
    with pytest.raises(oa.AnbindungFehler):
        oa.integration_id("Ungueltig!")


def test_vorlage_text_admitted_http_url() -> None:
    daten = tomllib.loads(oa.vorlage_text("notizen", "Notizen", "http://100.64.0.10:6201/mcp"))
    assert daten["id"] == "custom-notizen"
    assert daten["name"] == "Notizen"
    assert daten["description"]
    assert daten["category"] == oa.KATEGORIE
    assert daten["transport"] == {"type": "http", "url": "http://100.64.0.10:6201/mcp"}
    assert daten["catalog"]["admission"] == "admitted"


def test_vorlage_lehnt_fremde_adressen_ab() -> None:
    for url in ('http://100.64.0.10"\nx = 1', "ftp://100.64.0.10/mcp", "http://100.64.0.10:6201/mcp x"):
        with pytest.raises(oa.AnbindungFehler):
            oa.vorlage_text("notizen", "Notizen", url)


def test_vorlage_titel_maskiert_oder_kennung() -> None:
    # Satzzeichen im Titel sind kein Grund, nie anzubinden: _toml_text maskiert sie.
    for titel in ("Belege & Kosten", "Peters' Liste", "Notizen – Archiv!", 'Not"izen', "a\\b"):
        daten = tomllib.loads(oa.vorlage_text("notizen", titel, "http://100.64.0.10:6201/mcp"))
        assert daten["name"] == titel and set(daten) == {"id", "name", "description", "category", "transport",
                                                          "catalog"}
    # Steuerzeichen, leer oder zu lang: der Titel weicht der Kennung, statt die Anbindung zu verhindern.
    for titel in ("Notizen\nx = 1", "", "x" * 81, "a\ud83db", 5):
        daten = tomllib.loads(oa.vorlage_text("notizen", titel, "http://100.64.0.10:6201/mcp"))  # type: ignore[arg-type]
        assert daten["name"] == "notizen" and "x" not in daten


def test_manifest_volle_werkzeugnamen_und_server() -> None:
    daten = tomllib.loads(oa.manifest_text("notizen", VORSCHAU, MODELL))
    assert daten["name"] == "space-notizen"
    assert daten["description"] == VORSCHAU["auftrag"]
    assert daten["module"] == "builtin:chat"
    assert daten["tags"] == ["vibemind", "brain-routed", "space:custom.notizen"]
    assert daten["mcp_servers"] == ["custom-notizen"]
    assert daten["model"]["provider"] == "beispiel"
    assert daten["capabilities"]["tools"] == ["mcp_custom_notizen_notiz_liste", "mcp_custom_notizen_notiz_neu"]
    assert daten["capabilities"]["network"] == []


def test_manifest_lehnt_schluessel_im_modellblock_ab() -> None:
    for modell in (MODELL + 'api_key = "x"\n', "provider = \"a\"\n", MODELL + "[capabilities]\ntools = []\n", ""):
        with pytest.raises(oa.AnbindungFehler):
            oa.manifest_text("notizen", VORSCHAU, modell)


def test_anbinden_reihenfolge(umgebung: Path) -> None:
    fake = Fake()
    ergebnis = oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ergebnis == {"integration": "custom-notizen", "agent": "space-notizen", "agent_id": "a-123"}
    assert fake.schritte() == [("POST", "/api/integrations/reload"), ("POST", "/api/integrations/add"),
                               ("GET", "/api/agents"), ("POST", "/api/agents")]
    assert fake.aufrufe[1][2] == {"id": "custom-notizen"}
    assert "manifest_toml" in fake.aufrufe[3][2]
    assert tomllib.loads(fake.aufrufe[3][2]["manifest_toml"])["name"] == "space-notizen"
    datei = umgebung / "custom-notizen.toml"
    assert datei.is_file() and tomllib.loads(datei.read_text(encoding="utf-8"))["id"] == "custom-notizen"
    assert [p.name for p in umgebung.iterdir()] == ["custom-notizen.toml"]   # keine Temp-Datei uebrig


def test_anbinden_ersetzt_alten_agenten(umgebung: Path) -> None:
    liste = json.dumps([{"id": "alt-1", "name": "space-notizen"}, {"id": "x-2", "name": "anderer"}])
    fake = Fake({("GET", "/api/agents"): (200, liste)})
    ergebnis = oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ("DELETE", "/api/agents/alt-1") in fake.schritte()
    assert ("DELETE", "/api/agents/x-2") not in fake.schritte()
    assert fake.schritte().index(("DELETE", "/api/agents/alt-1")) < fake.schritte().index(("POST", "/api/agents"))
    assert ergebnis["agent_id"] == "a-123"


def test_anbinden_liste_als_objekt_mit_agents(umgebung: Path) -> None:
    liste = json.dumps({"agents": [{"id": "alt-1", "name": "space-notizen"}]})
    fake = Fake({("GET", "/api/agents"): (200, liste)})
    oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ("DELETE", "/api/agents/alt-1") in fake.schritte()


RECONNECT = ("POST", "/api/integrations/custom-notizen/reconnect")


def test_anbinden_integration_schon_da_verbindet_neu(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (409, json.dumps({"error": "Integration 'custom-notizen' already installed"})),
                 RECONNECT: (200, json.dumps({"status": "connected", "tool_count": 2}))})
    ergebnis = oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    schritte = fake.schritte()
    assert ("POST", "/api/integrations/reload") in schritte
    assert schritte.index(("POST", "/api/integrations/add")) < schritte.index(RECONNECT) < schritte.index(("POST", "/api/agents"))
    assert ergebnis["agent"] == "space-notizen"


def test_anbinden_neue_integration_verbindet_nicht_neu(umgebung: Path) -> None:
    fake = Fake()   # add -> 201
    oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert RECONNECT not in fake.schritte()


def test_anbinden_reconnect_fehler_ist_fehler(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (409, "{}"), RECONNECT: (500, json.dumps({"error": "x"}))})
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ("POST", "/api/agents") not in fake.schritte()


def test_nicht_verbunden_ist_fehler_ohne_agent(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (201, json.dumps({"connected": False}))})
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert str(fehler.value) == "OpenFang erreicht den MCP-Weg des Space nicht."
    assert ("POST", "/api/agents") not in fake.schritte()
    # Was OpenFang schon hat, wird wieder abgeraeumt: Integration und Vorlage
    assert ("DELETE", "/api/integrations/custom-notizen") in fake.schritte()
    assert not (umgebung / "custom-notizen.toml").exists()


def test_neu_verbunden_mit_falscher_werkzeugzahl_ist_fehler(umgebung: Path) -> None:
    for zahl in (0, 1, 3):
        fake = Fake({("POST", "/api/integrations/add"): (409, "{}"),
                     RECONNECT: (200, json.dumps({"status": "connected", "tool_count": zahl}))})
        with pytest.raises(oa.AnbindungFehler) as fehler:
            oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
        assert str(fehler.value) == "OpenFang erreicht den MCP-Weg des Space nicht."
        assert ("POST", "/api/agents") not in fake.schritte()


def test_neu_verbunden_ohne_zahl_und_verbunden_sind_gut(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (409, "{}"), RECONNECT: (200, json.dumps({"status": "connected"}))})
    assert oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)["agent_id"] == "a-123"
    fake = Fake({("POST", "/api/integrations/add"): (201, json.dumps({"connected": True}))})
    assert oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)["agent_id"] == "a-123"


def test_abraeumen_nach_fehler_verdeckt_den_grund_nicht(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (201, json.dumps({"connected": False})),
                 ("DELETE", "/api/integrations/custom-notizen"): (None, "")})
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert str(fehler.value) == "OpenFang erreicht den MCP-Weg des Space nicht."


def test_einzelnes_surrogat_wird_ersetzt() -> None:
    text = oa.manifest_text("notizen", dict(VORSCHAU, auftrag="a\ud83db"), MODELL)
    assert "ud83d" not in text.lower()
    assert tomllib.loads(text)["description"] == "a�b"


def test_sender_faengt_http_ausnahmen(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.client

    class Opener:
        def open(self, *a: Any, **k: Any) -> Any:
            raise http.client.BadStatusLine("x")

    monkeypatch.setenv("OPENFANG_URL", "http://127.0.0.1:4200")
    monkeypatch.setenv("OPENFANG_API_KEY", SCHLUESSEL)
    monkeypatch.setattr(oa.urllib.request, "build_opener", lambda *a: Opener())
    assert oa._standard_senden()("GET", "/api/agents", None) == (None, "")


def test_anbinden_nicht_zugelassen_ist_fehler(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (409, json.dumps({"error": "integration_not_admitted"}))})
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ("POST", "/api/agents") not in fake.schritte()


def test_anbinden_401_fehler_ohne_schluessel_im_satz(umgebung: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENFANG_API_KEY", SCHLUESSEL)
    fake = Fake({("POST", "/api/integrations/reload"): (401, json.dumps({"error": f"bad {SCHLUESSEL}"}))})
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert SCHLUESSEL not in str(fehler.value)
    assert "OPENFANG_API_KEY" in str(fehler.value)


def test_anbinden_nicht_erreichbar_und_agent_fehler(umgebung: Path) -> None:
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU,
                    senden=Fake({("POST", "/api/integrations/reload"): (None, "")}))
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU,
                    senden=Fake({("POST", "/api/agents"): (400, "{}")}))
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU,
                    senden=Fake({("POST", "/api/agents"): (201, "kein json")}))


def test_anbinden_prueft_kennung_und_umgebung(umgebung: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(oa.AnbindungFehler):
        oa.anbinden("../x", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=Fake())
    monkeypatch.setenv("CODING_OPENFANG_VORLAGEN", str(umgebung / "gibt-es-nicht"))
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=Fake())
    assert "CODING_OPENFANG_VORLAGEN" in str(fehler.value) and "gibt-es-nicht" not in str(fehler.value)
    monkeypatch.delenv("CODING_OPENFANG_VORLAGEN")
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=Fake())
    assert "CODING_OPENFANG_VORLAGEN" in str(fehler.value)


def test_abbinden_fehlendes_ist_gut(umgebung: Path) -> None:
    fake = Fake({("DELETE", "/api/integrations/custom-notizen"): (404, "{}")})
    oa.abbinden("notizen", senden=fake)   # weder Agent noch Integration noch Vorlage da: kein Fehler
    assert ("DELETE", "/api/integrations/custom-notizen") in fake.schritte()


def test_abbinden_entfernt_alles(umgebung: Path) -> None:
    (umgebung / "custom-notizen.toml").write_text("id = 'custom-notizen'\n", encoding="utf-8")
    liste = json.dumps([{"id": "alt-1", "name": "space-notizen"}])
    fake = Fake({("GET", "/api/agents"): (200, liste)})
    oa.abbinden("notizen", senden=fake)
    assert fake.schritte() == [("GET", "/api/agents"), ("DELETE", "/api/agents/alt-1"),
                               ("DELETE", "/api/integrations/custom-notizen")]
    assert not (umgebung / "custom-notizen.toml").exists()


def test_abbinden_401_ist_fehler(umgebung: Path) -> None:
    with pytest.raises(oa.AnbindungFehler):
        oa.abbinden("notizen", senden=Fake({("GET", "/api/agents"): (401, "{}")}))


def test_konfiguration_fehlt_nennt_nur_namen() -> None:
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.konfiguration({})
    assert str(fehler.value) == "OPENFANG_API_KEY fehlt."
    with pytest.raises(oa.AnbindungFehler) as fehler:
        oa.konfiguration({"OPENFANG_URL": "http://127.0.0.1:4200"})
    assert "OPENFANG_API_KEY" in str(fehler.value)


@pytest.mark.parametrize("umgebung", [{"OPENFANG_API_KEY": "k"}, {"OPENFANG_URL": "  ", "OPENFANG_API_KEY": "k"}])
def test_ohne_adresse_gilt_die_vorgabe_des_dienstes(umgebung: dict) -> None:
    # Der Dienst startet ohne OPENFANG_URL (project_space_dienst.ps1 setzt sie nicht) und nimmt sonst ueberall
    # http://127.0.0.1:4200; die Anbindung scheiterte deshalb mit "OPENFANG_URL fehlt.".
    assert oa.konfiguration(umgebung) == ("http://127.0.0.1:4200", "k")
    assert oa.OPENFANG_VORGABE == "http://127.0.0.1:4200"
    assert oa.konfiguration({"OPENFANG_URL": "http://127.0.0.1:4200/", "OPENFANG_API_KEY": " k "}) == (
        "http://127.0.0.1:4200", "k")


def test_url_nur_lokal() -> None:
    for adresse in ("http://100.64.0.10:4200", "http://127.0.0.1:4200/api", "ftp://127.0.0.1", "http://evil.example",
                    "http://user:pw@127.0.0.1:4200", "http://127.0.0.1:99999", "http://127.0.0.1:4200?x=1"):
        with pytest.raises(oa.AnbindungFehler) as fehler:
            oa.konfiguration({"OPENFANG_URL": adresse, "OPENFANG_API_KEY": SCHLUESSEL})
        assert SCHLUESSEL not in str(fehler.value) and adresse not in str(fehler.value)
    assert oa.konfiguration({"OPENFANG_URL": "http://localhost", "OPENFANG_API_KEY": "k"})[0] == "http://localhost"


# --- Neuladen ohne Antwort (ein fremder MCP-Server haengt beim Verbinden) -------------------------

VERFUEGBAR = ("GET", "/api/integrations/available")
INSTALLIERT = ("GET", "/api/integrations")


def test_neuladen_ohne_antwort_aber_vorlage_geladen_bindet_an(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/reload"): (None, ""),
                 VERFUEGBAR: (200, json.dumps({"integrations": [{"id": "anderes"}, {"id": "custom-notizen"}]}))})
    ergebnis = oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ergebnis["agent_id"] == "a-123"
    assert fake.schritte()[:3] == [("POST", "/api/integrations/reload"), VERFUEGBAR, ("POST", "/api/integrations/add")]


@pytest.mark.parametrize("antwort", [(200, json.dumps({"integrations": [{"id": "anderes"}]})), (None, ""),
                                     (500, "{}"), (200, "kein json"), (200, json.dumps({"integrations": "x"}))])
def test_neuladen_ohne_antwort_und_vorlage_unbekannt_scheitert(umgebung: Path, antwort) -> None:
    fake = Fake({("POST", "/api/integrations/reload"): (None, ""), VERFUEGBAR: antwort})
    with pytest.raises(oa.AnbindungFehler, match="nicht erreichbar"):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ("POST", "/api/integrations/add") not in fake.schritte()


def test_neuladen_mit_fehlerstatus_fragt_nicht_nach(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/reload"): (500, "{}"),
                 VERFUEGBAR: (200, json.dumps({"integrations": [{"id": "custom-notizen"}]}))})
    with pytest.raises(oa.AnbindungFehler, match="Status 500"):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert VERFUEGBAR not in fake.schritte()


def test_anlegen_ohne_antwort_aber_installiert_verbindet_nur_diese_integration(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (None, ""),
                 INSTALLIERT: (200, json.dumps({"installed": [{"id": "custom-notizen"}]})),
                 RECONNECT: (200, json.dumps({"status": "connected", "tool_count": 2}))})
    ergebnis = oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert ergebnis["agent_id"] == "a-123"
    schritte = fake.schritte()
    assert schritte.index(("POST", "/api/integrations/add")) < schritte.index(INSTALLIERT) < schritte.index(RECONNECT)


def test_anlegen_ohne_antwort_und_nicht_installiert_scheitert(umgebung: Path) -> None:
    fake = Fake({("POST", "/api/integrations/add"): (None, ""),
                 INSTALLIERT: (200, json.dumps({"installed": []}))})
    with pytest.raises(oa.AnbindungFehler, match="Integration anlegen"):
        oa.anbinden("notizen", "Notizen", "http://100.64.0.10:6201/mcp", VORSCHAU, senden=fake)
    assert RECONNECT not in fake.schritte() and ("POST", "/api/agents") not in fake.schritte()
