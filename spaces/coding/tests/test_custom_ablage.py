import json
from pathlib import Path
import pytest
from spaces.coding import custom_ablage as ablage


@pytest.fixture(autouse=True)
def _datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CODING_CUSTOM_DATEI", str(tmp_path / "custom-spaces.json"))
    return tmp_path / "custom-spaces.json"


def test_fehlende_leere_und_kaputte_datei(_datei: Path) -> None:
    assert ablage.lesen() == []
    _datei.write_text("", encoding="utf-8")
    assert ablage.lesen() == []
    _datei.write_text("{kaputt", encoding="utf-8")
    assert ablage.lesen() == []
    ablage.setzen("notizen", titel="Notizen", port=6201, zustand="wird_befoerdert")
    assert (_datei.parent / "custom-spaces.json.kaputt").read_text(encoding="utf-8") == "{kaputt"
    assert [e["kennung"] for e in ablage.lesen()] == ["notizen"]


def test_setzen_ergaenzt_und_schreibt_die_liste_fuer_die_app(_datei: Path) -> None:
    ablage.setzen("meine_notizen", titel="Meine Notizen", port=6201, zustand="wird_befoerdert")
    assert json.loads(_datei.read_text(encoding="utf-8"))["app"] == []          # noch nicht sichtbar
    ablage.setzen("meine_notizen", zustand="laeuft", url="http://100.64.0.1:6201/", marke="v1")
    roh = json.loads(_datei.read_text(encoding="utf-8"))
    assert roh["version"] == 1 and roh["spaces"][0]["titel"] == "Meine Notizen"
    assert roh["app"] == [{"id": "custom-meine-notizen", "label": "Meine Notizen", "icon": "◆",
                           "color": "#7c3aed", "url": "http://100.64.0.1:6201/"}]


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
        ablage.setzen("notizen", notiz="x" * 60_000)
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
    _datei.write_text("{eins", encoding="utf-8")
    ablage.setzen("a_space", titel="A")
    _datei.write_text("{zwei", encoding="utf-8")
    ablage.setzen("b_space", titel="B")
    _datei.write_text("[3]", encoding="utf-8")
    ablage.setzen("c_space", titel="C")
    ordner = _datei.parent
    assert (ordner / "custom-spaces.json.kaputt").read_text(encoding="utf-8") == "{eins"
    assert (ordner / "custom-spaces.json.kaputt.1").read_text(encoding="utf-8") == "{zwei"
    assert (ordner / "custom-spaces.json.kaputt.2").read_text(encoding="utf-8") == "[3]"


def test_ersetzen_wiederholt_bei_permissionerror(_datei: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    monkeypatch.setattr(ablage, "_pause", lambda: None)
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
