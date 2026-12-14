import json
import sys
from pathlib import Path
import pytest
from spaces.coding import custom_ablage as ablage, space_form


@pytest.fixture(autouse=True)
def _datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    return tmp_path / "custom-spaces.json"


def test_fehlende_leere_und_kaputte_datei(_datei: Path) -> None:
    assert ablage.lesen() == []
    _datei.write_text("", encoding="utf-8")
    assert ablage.lesen() == []
    ablage.vergeben()                                    # die Datei der Kennungen steht (leer)
    _datei.write_text("{kaputt", encoding="utf-8")
    assert ablage.lesen() == []
    # kein JSON: was in ``austragen`` stand, laesst sich nicht sagen; geschrieben wird nichts
    with pytest.raises(ValueError, match="kein JSON"):
        ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    assert _datei.read_text(encoding="utf-8") == "{kaputt" and not list(_datei.parent.glob("*.kaputt*"))
    # JSON ohne gueltige Liste: gesichert, ``austragen`` und fremde Schluessel bleiben
    alt = json.dumps({"spaces": 7, "austragen": [{"org": "markeb", "kennung": "alt_space"}], "fremd": 1})
    _datei.write_text(alt, encoding="utf-8")
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    assert (_datei.parent / "custom-spaces.json.kaputt").read_text(encoding="utf-8") == alt
    assert [e["kennung"] for e in ablage.lesen()] == ["notizen"]
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["austragen"] == [{"org": "markeb", "kennung": "alt_space"}] and roh["fremd"] == 1


def test_setzen_ergaenzt_und_schreibt_die_liste_fuer_die_app(_datei: Path) -> None:
    ablage.setzen("meine_notizen", titel="Meine Notizen", port=6201, zustand="wird_befoerdert")
    assert json.loads(_datei.read_text(encoding="utf-8"))["app"] == []          # noch nicht sichtbar
    ablage.setzen("meine_notizen", zustand="laeuft", url="http://100.64.0.1:6201/", marke="v1")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["version"] == 1 and roh["spaces"][0]["titel"] == "Meine Notizen"
    assert roh["app"] == [{"id": "custom-meine-notizen", "label": "Meine Notizen", "icon": "◆",
                           "color": "#7c3aed", "url": "http://100.64.0.1:6201/", "org": "vibemind",
                           "fassung": "v1"}]


def test_plaetze(_datei: Path) -> None:
    assert ablage.freier_port([]) == 6201
    for n, k in enumerate(("a_space", "b_space", "c_space")):
        ablage.setzen(k, titel=k, port=ablage.PORTS[n], zustand="laeuft")
    assert ablage.freier_port(ablage.lesen()) is None
    ablage.setzen("b_space", zustand="gescheitert")
    assert ablage.freier_port(ablage.lesen()) == 6202
    assert ablage.loeschen("a_space") is True and ablage.loeschen("a_space") is False


def _laeuft(kennung: str = "notizen", **felder: object) -> dict:
    eintrag = {"kennung": kennung, "titel": "Notizen", "port": 6201, "zustand": "laeuft",
               "url": "http://100.64.0.1:6201/"}
    eintrag.update(felder)
    return eintrag


def test_label_ohne_steuerzeichen_gekuerzt_und_sonst_die_kennung() -> None:
    titel = "Notizen​" + "a" * 20 + "  \t\n b" + "c" * 26          # 60 Zeichen mit Null-Breite-Leerzeichen
    assert len(titel) == 60
    label = ablage.fuer_app([_laeuft(titel=titel)])[0]["label"]
    assert label == ("Notizen" + "a" * 20 + " b" + "c" * 26)[:40] and len(label) == 40 and "​" not in label
    for leer in ("‎‏­", "  \x07 ", ""):
        assert ablage.fuer_app([_laeuft(titel=leer)])[0]["label"] == "notizen"


def test_app_liste_laesst_ungueltige_kennung_und_adresse_weg() -> None:
    assert ablage.fuer_app([_laeuft("a__b")]) == []
    assert ablage.fuer_app([_laeuft("n" * 34)]) == []                      # custom- plus 34 Zeichen sind 41
    assert [e["id"] for e in ablage.fuer_app([_laeuft("n" * 33)])] == ["custom-" + "n" * 33]
    for url in ("http://beispiel.invalid:6201/", "http://100.64.0.1:6204/", "https://100.64.0.1:6201/",
                "http://100.64.0.1:6201/x", "http://100.64.0.1:6201/\n", "javascript:alert(1)"):
        assert ablage.fuer_app([_laeuft(url=url)]) == [], url


def test_setzen_kuerzt_satz_und_titel(_datei: Path) -> None:
    e = ablage.setzen("notizen", titel="T" * 200, satz="S" * 500)
    assert e["titel"] == "T" * 80 and e["satz"] == "S" * 300
    gespeichert = ablage.eintrag("notizen")
    assert gespeichert["titel"] == "T" * 80 and gespeichert["satz"] == "S" * 300


def test_zu_grosse_liste_wird_nicht_geschrieben(_datei: Path) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft")
    alt = _datei.read_bytes()
    with pytest.raises(ValueError, match="^Die Liste der eigenen Spaces ist zu groß.$"):
        ablage.setzen("notizen", notiz="x" * 200_000)
    assert _datei.read_bytes() == alt and not list(_datei.parent.glob("*.tmp"))


def test_gescheitert_mit_offenem_aufraeumen_belegt_seinen_platz(_datei: Path) -> None:
    ablage.setzen("a_space", titel="A", port=6201, zustand="gescheitert", aufraeumen_offen=True)
    ablage.setzen("b_space", titel="B", port=6202, zustand="gescheitert", aufraeumen_offen=False)
    assert ablage.freier_port(ablage.lesen()) == 6202
    ablage.setzen("a_space", aufraeumen_offen=False)
    assert ablage.freier_port(ablage.lesen()) == 6201


@pytest.mark.parametrize("feld", ["token", "passwort", "password", "secret", "schluessel"])
def test_kein_geheimnis_in_der_datei(feld: str) -> None:
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", **{feld: "x"})


def test_unbekannter_zustand_und_schalter(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Zustand"):
        ablage.setzen("notizen", zustand="fertig")
    monkeypatch.delenv("CODING_CUSTOM_AN", raising=False)
    assert ablage.an() is False
    monkeypatch.setenv("CODING_CUSTOM_AN", "ja")
    assert ablage.an() is True


def test_lesefehler_bricht_das_aendern_ab_und_laesst_die_datei(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft")
    alt = _datei.read_text(encoding="utf-8")
    echt = Path.read_text

    def gesperrt(self: Path, *a: object, **k: object) -> str:
        if self == _datei:
            raise PermissionError("geteilt")
        return echt(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", gesperrt)
    assert ablage.lesen() == []
    with pytest.raises(OSError):
        ablage.setzen("zweiter", titel="Zwei")
    with pytest.raises(OSError):
        ablage.loeschen("notizen")
    monkeypatch.setattr(Path, "read_text", echt)
    assert _datei.read_text(encoding="utf-8") == alt
    assert not list(_datei.parent.glob("*.kaputt*"))


def test_sicherung_wird_nie_ueberschrieben(_datei: Path) -> None:
    ablage.vergeben()                                    # die Datei der Kennungen steht schon
    _datei.write_text('{"spaces": 1}', encoding="utf-8")
    ablage.setzen("a_space", titel="A")
    _datei.write_text('{"spaces": "zwei"}', encoding="utf-8")
    ablage.setzen("b_space", titel="B")
    _datei.write_text("[3]", encoding="utf-8")
    ablage.setzen("c_space", titel="C")
    ordner = _datei.parent
    assert (ordner / "custom-spaces.json.kaputt").read_text(encoding="utf-8") == '{"spaces": 1}'
    assert (ordner / "custom-spaces.json.kaputt.1").read_text(encoding="utf-8") == '{"spaces": "zwei"}'
    assert (ordner / "custom-spaces.json.kaputt.2").read_text(encoding="utf-8") == "[3]"
    assert set(ablage.vergeben()) == {"a_space", "b_space", "c_space"}   # die Kennungen bleiben vergeben


def test_ersetzen_wiederholt_bei_permissionerror(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    monkeypatch.setattr(ablage, "_pause", lambda: None)
    ablage.vergeben()                                    # die Datei der Kennungen steht schon (eigenes os.replace)
    echt = os.replace
    aufrufe = []

    def zweimal_fehl(a: object, b: object) -> None:
        aufrufe.append(1)
        if len(aufrufe) <= 2:
            raise PermissionError("offen")
        echt(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(ablage.os, "replace", zweimal_fehl)
    ablage.setzen("notizen", titel="Notizen")
    assert len(aufrufe) == 3
    assert [e["kennung"] for e in ablage.lesen()] == ["notizen"]
    assert not list(_datei.parent.glob("*.tmp"))


def test_ersetzen_scheitert_ohne_tmp_zu_hinterlassen(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ablage, "_pause", lambda: None)

    def immer_fehl(a: object, b: object) -> None:
        raise PermissionError("offen")

    monkeypatch.setattr(ablage.os, "replace", immer_fehl)
    with pytest.raises(PermissionError):
        ablage.setzen("notizen", titel="Notizen")
    assert not list(_datei.parent.glob("*.tmp"))


def test_lesen_streng_fehlend_leer_und_gueltig(_datei: Path) -> None:
    assert ablage.lesen_streng() == []
    _datei.write_text("", encoding="utf-8")
    assert ablage.lesen_streng() == []
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft")
    assert [e["kennung"] for e in ablage.lesen_streng()] == ["notizen"]


def test_lesen_streng_kaputter_inhalt_ist_valueerror(_datei: Path) -> None:
    _datei.write_text("{kaputt", encoding="utf-8")
    with pytest.raises(ValueError):
        ablage.lesen_streng()
    _datei.write_text(json.dumps({"version": 1, "spaces": "nein"}), encoding="utf-8")
    with pytest.raises(ValueError):
        ablage.lesen_streng()


def test_lesen_streng_lesefehler_ist_oserror(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft")
    echt = Path.read_text

    def gesperrt(self: Path, *a: object, **k: object) -> str:
        if self == _datei:
            raise PermissionError("geteilt")
        return echt(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", gesperrt)
    assert ablage.lesen() == []
    with pytest.raises(OSError):
        ablage.lesen_streng()


# ── Liste fuer das Gehirn (Schluessel ``gehirn``) ─────────────────────────

HOST = "spaces.beispiel"
FAEHIGKEITEN = [
    {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen",
     "parameter": [{"name": "limit", "typ": "integer", "pflicht": False}]},
    {"name": "custom.notizen.zeigen", "writes": False, "methode": "GET", "pfad": "/api/notizen/{id}",
     "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]},
    {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
     "parameter": [{"name": "text", "typ": "string", "pflicht": True},
                   {"name": "fertig", "typ": "boolean", "pflicht": False},
                   {"name": "gewicht", "typ": "number", "pflicht": False}]},
    {"name": "custom.notizen.weg", "writes": True, "methode": "DELETE", "pfad": "/api/notizen/{id}",
     "parameter": [{"name": "id", "typ": "string", "pflicht": True}]},
    {"name": "custom.notizen.ohne", "writes": True, "methode": "PUT", "pfad": "/api/ohne", "parameter": []},
]


def _gehirn_eintrag(kennung: str = "notizen", port: int = 6201, **felder: object) -> dict:
    eintrag = {"kennung": kennung, "titel": kennung, "port": port, "zustand": "laeuft",
               "url": f"http://{HOST}:{port}/", "vertrag": FAEHIGKEITEN}
    eintrag.update(felder)
    return eintrag


def _brain_modul():
    """Das echte Pruefmodul des Gehirns. Das Paket ``brain.the_brain.core`` laesst sich hier nicht
    importieren (sein ``__init__`` holt Module aus dem Gehirn-Prozess); das Modul selbst ist rein und wird
    deshalb aus seiner Datei geladen."""
    import importlib
    import importlib.util
    try:
        return importlib.import_module("brain.the_brain.core.custom_spaces")
    except Exception:  # noqa: BLE001
        datei = Path(__file__).resolve().parents[3] / "brain" / "the_brain" / "core" / "custom_spaces.py"
        spec = importlib.util.spec_from_file_location("brain_custom_spaces_fuer_test", datei)
        modul = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = modul          # noetig fuer die Dataclasses des Moduls
        spec.loader.exec_module(modul)
        return modul


def test_gehirn_liste_hat_die_form_des_gehirns(_datei: Path) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN)
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["version"] == 1 and roh["spaces"][0]["vertrag"] == FAEHIGKEITEN and len(roh["app"]) == 0
    assert roh["gehirn"] == [{"kennung": "notizen", "id": "custom.notizen", "prefix": "custom.notizen.",
                              "basis": f"http://{HOST}:6201", "capabilities": FAEHIGKEITEN, "org": "vibemind"}]


def test_gehirn_liste_besteht_die_echte_pruefung_des_gehirns(_datei: Path) -> None:
    brain = _brain_modul()
    vertrag = {"id": "notizen", "description": "Notizen anlegen und lesen", "prefixes": ["custom.notizen."],
               "capabilities": [
                   {"name": "custom.notizen.liste", "writes": False, "methode": "GET", "pfad": "/api/notizen",
                    "parameter": [{"name": "limit", "typ": "integer", "pflicht": False}]},
                   {"name": "custom.notizen.zeigen", "writes": False, "methode": "GET", "pfad": "/api/notizen/{id}",
                    "parameter": [{"name": "id", "typ": "integer", "pflicht": True}]},
                   {"name": "custom.notizen.anlegen", "writes": True, "methode": "POST", "pfad": "/api/notizen",
                    "parameter": [{"name": "text", "typ": "string", "pflicht": True},
                                  {"name": "gewicht", "typ": "number", "pflicht": False}], "extra": "faellt weg"}]}
    assert space_form.vertrag_pruefen(vertrag, "notizen") == []
    faehigkeiten = space_form.faehigkeiten_normalisiert(vertrag)
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=faehigkeiten)
    ablage.setzen("zweiter", titel="Zwei", port=6202, zustand="laeuft", url=f"http://{HOST}:6202/",
                  vertrag=[faehigkeiten[0] | {"name": "custom.zweiter.liste"}])
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    spaces = brain.pruefen(roh, host=HOST, lokal_erlaubt=False)
    assert [s.kennung for s in spaces] == ["notizen", "zweiter"]
    notizen = spaces[0]
    assert notizen.id == "custom.notizen" and notizen.prefix == "custom.notizen." and notizen.basis == f"http://{HOST}:6201"
    assert [f.name for f in notizen.faehigkeiten] == [c["name"] for c in vertrag["capabilities"]]
    for f, c in zip(notizen.faehigkeiten, vertrag["capabilities"]):
        assert (f.writes, f.methode, f.pfad) == (c["writes"], c["methode"], c["pfad"])
        assert [(p.name, p.typ, p.pflicht) for p in f.parameter] == [(p["name"], p["typ"], p["pflicht"]) for p in c["parameter"]]
    assert len(brain.pruefen(roh, host="anders.beispiel", lokal_erlaubt=False)) == 0   # der Host zaehlt


def _grosser_vertrag(kennung: str) -> list:
    """Wirklich das Hoechste, was space_form durchlaesst: 30 Capabilities, Wort nach dem Prefix 31 Zeichen,
    pfad 200 Zeichen, die laengste Methode, je 10 Parameter mit 31 Zeichen langem Namen und typ integer."""
    return [{"name": f"custom.{kennung}.c{n:02d}" + "x" * 28, "writes": True, "methode": "DELETE",
             "pfad": f"/api/p{n:02d}" + "p" * 192,
             "parameter": [{"name": f"p{i}" + "q" * 29, "typ": "integer", "pflicht": False} for i in range(10)]}
            for n in range(30)]


GROSSE_KENNUNGEN = tuple(b * 30 + "1" for b in "abc")   # je 31 Zeichen, die laengste erlaubte Kennung


def test_drei_grosse_vertraege_passen_in_die_datei_und_ins_gehirn(_datei: Path) -> None:
    brain = _brain_modul()
    for n, k in enumerate(GROSSE_KENNUNGEN):
        assert len(k) == 31 and space_form.KENNUNG_STRENG.fullmatch(k)
        faehigkeiten = _grosser_vertrag(k)
        for c in faehigkeiten:
            assert len(c["name"]) - len(f"custom.{k}.") == 31 and len(c["pfad"]) == 200
            assert space_form._PFAD.fullmatch(c["pfad"]) and all(len(p["name"]) == 31 for p in c["parameter"])
        vertrag = {"id": k, "description": "x", "prefixes": [f"custom.{k}."], "capabilities": faehigkeiten}
        assert space_form.vertrag_pruefen(vertrag, k) == []
        ablage.setzen(k, titel="T" * ablage.TITEL_MAX, port=ablage.PORTS[n], zustand="laeuft",
                      url=f"http://{HOST}:{ablage.PORTS[n]}/", vertrag=space_form.faehigkeiten_normalisiert(vertrag))
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert [e["kennung"] for e in roh["gehirn"]] == list(GROSSE_KENNUNGEN)   # mit ihren Eintraegen fuers Gehirn
    groesse = _datei.stat().st_size
    assert groesse <= ablage.MAX_BYTES and b"\n  " not in _datei.read_bytes()      # kompakt
    spaces = brain.pruefen(json.loads(_datei.read_text(encoding="utf-8")), host=HOST, lokal_erlaubt=False)
    assert [len(s.faehigkeiten) for s in spaces] == [30, 30, 30]


def test_nur_laufende_mit_vertrag_stehen_im_gehirn() -> None:
    liste = ablage.fuer_gehirn([
        _gehirn_eintrag("a_space"),
        _gehirn_eintrag("b_space", 6202, zustand="gescheitert"),
        _gehirn_eintrag("c_space", 6203, zustand="wird_befoerdert"),
        _gehirn_eintrag("d_space", 6201, vertrag=None),
        _gehirn_eintrag("e_space", 6201, vertrag=[]),
        {"kennung": "f_space", "port": 6201, "zustand": "laeuft", "url": f"http://{HOST}:6201/"}])
    assert [e["kennung"] for e in liste] == ["a_space"]


@pytest.mark.parametrize("felder", [
    {"url": ""}, {"url": None}, {"url": "nicht-eine-adresse"}, {"url": "http://:6201/"}, {"url": "http://[::1]:6201/"},
    {"url": "http://[kaputt/"}, {"url": "http://bei spiel:6201/"},
    {"port": None}, {"port": 6204}, {"port": 6200}, {"port": "6201"}, {"port": True}])
def test_ohne_gueltige_adresse_oder_platz_kein_eintrag_im_gehirn(felder: dict) -> None:
    assert ablage.fuer_gehirn([_gehirn_eintrag(**felder)]) == []


def test_gehirn_nimmt_host_aus_der_url_und_port_aus_dem_eintrag() -> None:
    liste = ablage.fuer_gehirn([_gehirn_eintrag(url="http://Spaces.Beispiel:9999/x")])
    assert liste[0]["basis"] == "http://spaces.beispiel:6201"


def test_hoechstens_drei_eintraege_im_gehirn() -> None:
    eintraege = [_gehirn_eintrag(k, p) for k, p in (("a_space", 6201), ("b_space", 6202), ("c_space", 6203),
                                                    ("d_space", 6201))]
    assert [e["kennung"] for e in ablage.fuer_gehirn(eintraege)] == ["a_space", "b_space", "c_space"]


def test_ungueltige_kennung_kommt_nicht_ins_gehirn() -> None:
    assert ablage.fuer_gehirn([_gehirn_eintrag("Notizen"), _gehirn_eintrag("no"), _gehirn_eintrag("n" * 32)]) == []


def test_leser_nehmen_die_datei_mit_dem_neuen_schluessel(_datei: Path) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft", url="http://100.64.0.1:6201/",
                  marke="v1", vertrag=FAEHIGKEITEN)
    assert "gehirn" in json.loads(_datei.read_text(encoding="utf-8"))
    for leser in (ablage.lesen, ablage.lesen_streng, ablage._lesen_roh):
        assert [e["kennung"] for e in leser()] == ["notizen"]
    assert ablage.eintrag("notizen")["vertrag"] == FAEHIGKEITEN
    assert ablage.fuer_app(ablage.lesen())[0]["id"] == "custom-notizen"
    # nichts geht beim Umschreiben verloren: ein weiteres Aendern behaelt Vertrag und Liste
    ablage.setzen("notizen", satz="x")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["spaces"][0]["vertrag"] == FAEHIGKEITEN and roh["spaces"][0]["marke"] == "v1"
    assert roh["gehirn"][0]["capabilities"] == FAEHIGKEITEN and len(roh["app"]) == 1


def test_altdatei_ohne_gehirn_wird_gelesen_und_ergaenzt(_datei: Path) -> None:
    _datei.write_text(json.dumps({"version": 1, "spaces": [_gehirn_eintrag()], "app": []}), encoding="utf-8")
    assert [e["kennung"] for e in ablage.lesen_streng()] == ["notizen"]
    ablage.setzen("notizen", satz="y")
    assert json.loads(_datei.read_text(encoding="utf-8"))["gehirn"][0]["kennung"] == "notizen"


def test_vertrag_none_entfernt_das_feld(_datei: Path) -> None:
    ablage.setzen("notizen", titel="N", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/", vertrag=FAEHIGKEITEN)
    ablage.setzen("notizen", vertrag=None)
    assert "vertrag" not in ablage.eintrag("notizen")
    assert json.loads(_datei.read_text(encoding="utf-8"))["gehirn"] == []


@pytest.mark.parametrize("feld", ["api_key", "GitToken", "mein_Passwort", "client_secret", "SchluesselWert", "KEY"])
def test_geheimnis_gilt_auch_fuer_teile_des_feldnamens(feld: str) -> None:
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", **{feld: "x"})


@pytest.mark.parametrize("url", ["http://nutzer:pass@100.64.0.1:6201/", "http://nutzer@100.64.0.1:6201/", "http://[::1/"])
def test_adresse_mit_zugangsdaten_wird_abgelehnt(_datei: Path, url: str) -> None:
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", url=url)
    assert not _datei.exists()
    ablage.setzen("notizen", url="http://100.64.0.1:6201/")
    ablage.setzen("notizen", url="")
    assert ablage.eintrag("notizen")["url"] == ""


def test_unbekannte_schluessel_der_obersten_ebene_bleiben_stehen(_datei: Path) -> None:
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    roh["zusatz"] = {"a": 1}
    roh["version"] = 99
    _datei.write_text(json.dumps(roh), encoding="utf-8")
    ablage.setzen("notizen", satz="ok")
    ablage.loeschen("notizen")
    neu = json.loads(_datei.read_text(encoding="utf-8"))
    assert neu["zusatz"] == {"a": 1}
    assert neu["version"] == 1 and neu["spaces"] == [] and neu["app"] == [] and neu["gehirn"] == []


def test_tmp_wird_vor_dem_ersetzen_auf_den_datentraeger_geschrieben(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.vergeben()                                    # die Datei der Kennungen steht schon
    ereignisse = []
    echt_fsync, echt_replace = ablage.os.fsync, ablage.os.replace
    monkeypatch.setattr(ablage.os, "fsync", lambda fd: (ereignisse.append("fsync"), echt_fsync(fd))[1])
    monkeypatch.setattr(ablage.os, "replace", lambda a, b: (ereignisse.append("replace"), echt_replace(a, b))[1])
    ablage.setzen("notizen", titel="Notizen")
    assert ereignisse == ["fsync", "fsync", "replace"]   # erst die angehaengte Kennung, dann die Zusatzdatei


def test_schreibfehler_der_tmp_datei_raeumt_auf_und_laesst_die_datei(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.setzen("notizen", titel="Notizen")
    alt = _datei.read_bytes()

    def voll(fd: int) -> None:
        raise OSError("Datentraeger voll")

    monkeypatch.setattr(ablage.os, "fsync", voll)
    with pytest.raises(OSError):
        ablage.setzen("zweiter", titel="Zwei")
    assert _datei.read_bytes() == alt and not list(_datei.parent.glob("*.tmp"))


def test_scheitert_die_sicherung_wird_nichts_geschrieben(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.vergeben()
    _datei.write_text('{"spaces": 1}', encoding="utf-8")

    def keine_sicherung(*a: object, **k: object) -> None:
        raise OSError("kein Platz")

    monkeypatch.setattr(ablage.shutil, "copyfile", keine_sicherung)
    with pytest.raises(OSError):
        ablage.setzen("notizen", titel="Notizen")
    assert _datei.read_text(encoding="utf-8") == '{"spaces": 1}'
    assert not list(_datei.parent.glob("*.tmp")) and not list(_datei.parent.glob("*.kaputt*"))


def test_freier_port_vergibt_keinen_platz_den_ein_anderer_eintrag_noch_haelt(_datei: Path) -> None:
    ablage.setzen("a_space", port=6201, zustand="gescheitert", aufraeumen_offen=True)   # Entfernen scheiterte
    ablage.setzen("b_space", port=6202, zustand="wird_entfernt")
    ablage.setzen("c_space", port=6203, zustand="gescheitert", aufraeumen_offen=False)   # Container sicher weg
    assert ablage.freier_port(ablage.lesen()) == 6203
    ablage.setzen("c_space", aufraeumen_offen=True)
    assert ablage.freier_port(ablage.lesen()) is None
    assert ablage.freier_port([{"kennung": "x", "port": [6201], "zustand": "laeuft"}]) == 6201   # kaputter Port stoert nicht


def test_gescheiterte_eintraege_sind_nach_oben_begrenzt(_datei: Path) -> None:
    ablage.setzen("laufend", port=6201, zustand="laeuft", zeit=1.0)
    ablage.setzen("offen", port=6202, zustand="gescheitert", aufraeumen_offen=True, zeit=2.0)
    ablage.setzen("in_arbeit", port=6203, zustand="wird_befoerdert", zeit=3.0)
    for n in range(ablage.MAX_GESCHEITERT + 5):
        ablage.setzen("fehl_%02d" % n, zustand="gescheitert", zeit=100.0 + n)
    kennungen = [e["kennung"] for e in ablage.lesen()]
    gescheitert = [e["kennung"] for e in ablage.lesen() if e["zustand"] == "gescheitert"]
    assert len(gescheitert) == ablage.MAX_GESCHEITERT
    assert {"laufend", "offen", "in_arbeit"} <= set(kennungen)
    assert "fehl_00" not in kennungen and "fehl_%02d" % (ablage.MAX_GESCHEITERT + 4) in kennungen


def _laufend_mit_vertrag(kennung: str = "notizen", port: int = 6201) -> None:
    ablage.setzen(kennung, titel=kennung, port=port, zustand="laeuft", url=f"http://{HOST}:{port}/",
                  vertrag=FAEHIGKEITEN)
    assert ablage.eintrag(kennung)["vertrag"] == FAEHIGKEITEN


@pytest.mark.parametrize("zustand", ["gescheitert", "wird_entfernt", "wird_befoerdert"])
def test_ohne_laeuft_faellt_der_vertrag_weg(_datei: Path, zustand: str) -> None:
    _laufend_mit_vertrag()
    ablage.setzen("notizen", zustand=zustand, url="", satz="Weg.")
    assert "vertrag" not in ablage.eintrag("notizen")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert all("vertrag" not in e for e in roh["spaces"]) and roh["gehirn"] == []


def test_vertrag_bleibt_nur_mit_laeuft(_datei: Path) -> None:
    _laufend_mit_vertrag()
    ablage.setzen("notizen", satz="Eine neue Fassung wird befördert.", neue_fassung="wird_befoerdert")
    assert ablage.eintrag("notizen")["vertrag"] == FAEHIGKEITEN          # laeuft weiter: der Vertrag gilt
    ablage.setzen("zweiter", titel="Z", port=6202, zustand="wird_befoerdert", vertrag=FAEHIGKEITEN)
    assert "vertrag" not in ablage.eintrag("zweiter")                    # nur zusammen mit laeuft


def test_alter_vertrag_eines_gescheiterten_eintrags_wird_beim_naechsten_setzen_entfernt(_datei: Path) -> None:
    eintraege = [_gehirn_eintrag("alt_space", zustand="gescheitert", url="")]
    _datei.write_text(json.dumps({"version": 1, "spaces": eintraege, "app": [], "gehirn": []}), encoding="utf-8")
    ablage.setzen("notizen", titel="N", port=6202, zustand="wird_befoerdert")
    assert "vertrag" not in ablage.eintrag("alt_space")


def test_gescheiterte_mit_grossem_vertrag_fressen_das_budget_nicht(_datei: Path) -> None:
    for runde in range(3):   # dreimal drei grosse Spaces, die danach scheitern
        for n, k in enumerate(("a_space", "b_space", "c_space")):
            kennung = f"{k}{runde}"
            vertrag = {"id": kennung, "description": "x", "prefixes": [f"custom.{kennung}."],
                       "capabilities": _grosser_vertrag(kennung)}
            ablage.setzen(kennung, titel=kennung, port=ablage.PORTS[n], zustand="laeuft",
                          url=f"http://{HOST}:{ablage.PORTS[n]}/", vertrag=space_form.faehigkeiten_normalisiert(vertrag))
            ablage.setzen(kennung, zustand="gescheitert", url="", satz="Gescheitert.")
    assert _datei.stat().st_size < ablage.MAX_BYTES // 10


# --- Agent-Teil fuer das Gehirn ---

AGENT = {"name": "Notizen", "auftrag": "Notizen verwalten", "agent_name": "space-notizen", "agent_id": "a1b2",
         "werkzeuge": [{"name": "liste", "voller_name": "mcp_custom_notizen_liste", "schreibt": False,
                        "beschreibung": "Listet Notizen", "parameter": []}],
         "beispielsaetze": {"liste": ["zeig meine notizen"]}, "gegenbeispiele": ["wie wird das wetter"],
         "prueffaelle": [{"satz": "zeig meine notizen", "werkzeug": "liste"}]}
OHNE_AGENT = {"kennung", "id", "prefix", "basis", "capabilities", "org"}


def test_fuer_gehirn_mit_agent_teil() -> None:
    [g] = ablage.fuer_gehirn([_gehirn_eintrag(agent=AGENT)])
    assert g["agent"] == {"name": "Notizen", "agent_name": "space-notizen", "agent_id": "a1b2",
                          "werkzeuge": AGENT["werkzeuge"]}
    assert g["beispielsaetze"] == AGENT["beispielsaetze"] and g["gegenbeispiele"] == AGENT["gegenbeispiele"]
    assert g["prueffaelle"] == AGENT["prueffaelle"]
    assert g["capabilities"] == FAEHIGKEITEN


def test_fuer_gehirn_ohne_agent_wie_bisher() -> None:
    [g] = ablage.fuer_gehirn([_gehirn_eintrag()])
    assert set(g) == OHNE_AGENT


@pytest.mark.parametrize("schlecht", ["x", [], {"werkzeuge": "x"}, {**AGENT, "beispielsaetze": []},
                                      {**AGENT, "gegenbeispiele": "x"}, {**AGENT, "prueffaelle": [1]},
                                      {**AGENT, "werkzeuge": [1]}, {**AGENT, "agent_id": 5}])
def test_fuer_gehirn_falscher_agent_teil_wird_weggelassen(schlecht: object) -> None:
    [g] = ablage.fuer_gehirn([_gehirn_eintrag(agent=schlecht)])
    assert set(g) == OHNE_AGENT


def test_setzen_neue_felder(_datei: Path) -> None:
    stand = {"frei": True, "treffer": 3, "faelle": 2, "gegen_treffer": 0, "satz": "ok"}
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN, agent=AGENT,
                  anbindung={"openfang": "angebunden", "satz": "ok"}, gehirn_stand=stand)
    e = ablage.eintrag("notizen")
    assert e["agent"] == AGENT and e["anbindung"]["openfang"] == "angebunden" and e["gehirn_stand"] == stand
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["gehirn"][0]["agent"]["agent_name"] == "space-notizen"


def test_agent_faellt_ohne_laeuft_weg() -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN, agent=AGENT)
    ablage.setzen("notizen", zustand="wird_entfernt")
    assert "agent" not in ablage.eintrag("notizen")


def test_gehirn_stand_faellt_ohne_laeuft_weg_anbindung_bleibt() -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN, agent=AGENT, anbindung={"openfang": "angebunden", "satz": ""},
                  gehirn_stand={"frei": True, "satz": "ok"})
    ablage.setzen("notizen", zustand="gescheitert", url="")
    e = ablage.eintrag("notizen")
    assert "gehirn_stand" not in e and "agent" not in e
    assert e["anbindung"] == {"openfang": "angebunden", "satz": ""}   # sie sagt, ob OpenFang noch etwas hat


def test_fuer_gehirn_keine_geheimnis_felder() -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN, agent=AGENT)
    schlecht = {**AGENT, "werkzeuge": [{**AGENT["werkzeuge"][0], "api_token": "x"}]}
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", agent=schlecht)
    schlecht2 = {**AGENT, "prueffaelle": [{"satz": "s", "werkzeug": "liste", "Passwort": "x"}]}
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", agent=schlecht2)
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", gehirn_stand={"secret": 1})
    assert ablage.eintrag("notizen")["agent"] == AGENT
    [g] = ablage.fuer_gehirn([_gehirn_eintrag(agent=schlecht)])   # Altdaten: Agent-Teil faellt weg
    assert set(g) == OHNE_AGENT


def test_agent_none_entfernt_das_feld() -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN, agent=AGENT)
    ablage.setzen("notizen", agent=None)
    assert "agent" not in ablage.eintrag("notizen") and ablage.eintrag("notizen")["vertrag"] == FAEHIGKEITEN


def test_gehirn_stand_none_entfernt_das_feld() -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", gehirn_stand={"frei": True, "satz": "ok"})
    ablage.setzen("notizen", gehirn_stand=None)
    assert "gehirn_stand" not in ablage.eintrag("notizen")


def test_passt_schreibt_nichts_und_misst_mit_den_neuen_feldern(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ablage.setzen("notizen", titel="n", port=6201, zustand="laeuft", url=f"http://{HOST}:6201/",
                  vertrag=FAEHIGKEITEN)
    vorher = _datei.read_bytes()
    assert ablage.passt("notizen", agent=AGENT) is True
    groesse = len(vorher)
    monkeypatch.setattr(ablage, "MAX_BYTES", groesse + 50)   # Platz fuer einen kurzen Satz, nicht fuer den Agenten
    assert ablage.passt("notizen", satz="kurz") is True
    assert ablage.passt("notizen", agent=AGENT) is False
    assert _datei.read_bytes() == vorher


def test_app_liste_nennt_die_fassung_nur_bei_gueltiger_marke() -> None:
    assert ablage.fuer_app([_laeuft(marke="v3")])[0]["fassung"] == "v3"
    for marke in (None, "", "v", "3", "v12345", "v1\n", 7):
        assert "fassung" not in ablage.fuer_app([_laeuft(marke=marke)])[0], marke


def test_nachholen_gilt_nur_fuer_einen_laufenden_space(_datei: Path) -> None:
    feld = {"teil": "gehirn", "marke": "v1", "versuche": 1, "aufgegeben": False, "naechster": 1.0, "satz": "x"}
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="laeuft", url="http://100.64.0.1:6201/",
                  marke="v1", nachholen=feld)
    assert ablage.eintrag("notizen")["nachholen"] == feld
    ablage.setzen("notizen", nachholen=None)
    assert "nachholen" not in ablage.eintrag("notizen")
    ablage.setzen("notizen", nachholen=feld)
    ablage.setzen("notizen", zustand="gescheitert")
    assert "nachholen" not in ablage.eintrag("notizen")


def test_nachholen_ohne_geheimnis(_datei: Path) -> None:
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", nachholen={"teil": "openfang", "token": "x"})
    with pytest.raises(ValueError, match="Geheimnis"):
        ablage.setzen("notizen", nachholen={"teil": "openfang", "agent": {"name": "a", "api_key": "x"}})
    # Woerter in ``beispielsaetze`` sind Werkzeugnamen, keine Feldnamen
    ablage.setzen("notizen", nachholen={"teil": "openfang", "agent": {"beispielsaetze": {"key_liste": ["a"]}}})
