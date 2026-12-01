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
