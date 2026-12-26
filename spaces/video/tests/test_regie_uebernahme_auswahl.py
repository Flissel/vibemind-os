"""Auswahl-Dateien der Vorbild-Uebernahme: nur eine Datei in genau der Form des Vorbilder-Dienstes zaehlt."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from spaces.video.regie.uebernahme import grenzen
from spaces.video.regie.uebernahme.auswahl import FEHLT, GUT, UNKLAR, Auswahl, auswahlen, eine_lesen, stand_setzen

ADRESSE = "https://www.youtube.com/watch?v=abcDEF12_-x"


def _daten(**aenderung: object) -> dict:
    return {"fassung": 1, "marke": "muster", "nummer": 2, "adresse": ADRESSE, "format": "reel",
            "gewaehlt_am": "2026-12-25T08:00:00Z", "wunsch": "", "herunterladen_erlaubt": True, "stand": "offen",
            **aenderung}


def _schreiben(ordner: Path, name: str, daten: object) -> Path:
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / name
    datei.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    return datei


def test_feste_saetze() -> None:
    assert grenzen.RECHTE == ("Fremdes Video, vom Betreiber als Vorbild ausgewählt; nur zum Vermessen der Machart "
                              "geladen; die Kopie wird nach der Auswertung gelöscht; nichts daraus wird weitergegeben.")
    assert grenzen.HERKUNFT_SATZ == "Übernommen ist die Machart, nicht der Inhalt."
    assert (grenzen.TAG_MAX, grenzen.VERSUCHE_MAX, grenzen.SPEICHER_MIN_GB, grenzen.AUFBEWAHRUNG_TAGE) == (3, 2, 6, 28)
    assert grenzen.AUSWAHL_MAX_BYTES == 64 * 1024


def test_gueltige_auswahl(tmp_path: Path) -> None:
    datei = _schreiben(tmp_path, "muster-2.json", _daten(wunsch="kurz und frech"))
    gut, liegen = auswahlen(tmp_path)
    assert liegen == []
    assert gut == [Auswahl(marke="muster", nummer=2, adresse=ADRESSE, format="reel",
                           gewaehlt_am="2026-12-25T08:00:00Z", wunsch="kurz und frech", stand="offen", datei=datei,
                           laden_erlaubt=True)]
    assert gut[0].schluessel == "muster-2@2026-12-25T08:00:00Z"
    assert gut[0].anzeige == "muster Nummer 2"


def test_ohne_ordner_nichts(tmp_path: Path) -> None:
    assert auswahlen(tmp_path / "fehlt") == ([], [])


def test_aelteste_zuerst(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-3.json", _daten(nummer=3, gewaehlt_am="2026-12-25T09:00:00Z"))
    _schreiben(tmp_path, "muster-2.json", _daten(nummer=2, gewaehlt_am="2026-12-25T10:00:00Z"))
    _schreiben(tmp_path, "beispiel-1.json", _daten(marke="beispiel", nummer=1, gewaehlt_am="2026-12-25T09:00:00Z"))
    gut, _ = auswahlen(tmp_path)
    assert [a.datei.name for a in gut] == ["beispiel-1.json", "muster-3.json", "muster-2.json"]


def test_uebernommen_zaehlt_mit_stand(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-2.json", _daten(stand="uebernommen", herunterladen_erlaubt=False))
    gut, liegen = auswahlen(tmp_path)
    assert liegen == [] and [a.stand for a in gut] == ["uebernommen"]


def test_temporaerdatei_des_dienstes_wird_uebergangen(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-2.json.tmp", _daten())
    assert auswahlen(tmp_path) == ([], [])


@pytest.mark.parametrize("aenderung, satzteil", [
    ({"fassung": 2}, "Fassung"),
    ({"fassung": True}, "Fassung"),
    ({"marke": "andere"}, "passen nicht zum Namen"),
    ({"nummer": 3}, "passen nicht zum Namen"),
    ({"nummer": "2"}, "passen nicht zum Namen"),
    ({"stand": "fertig"}, "Stand"),
    ({"herunterladen_erlaubt": False}, "ohne Ja zum Laden"),
    ({"herunterladen_erlaubt": "true"}, "ohne Ja zum Laden"),
    ({"herunterladen_erlaubt": 1}, "ohne Ja zum Laden"),
    ({"adresse": ADRESSE + "&list=PL1"}, "Adresse"),
    ({"adresse": "https://www.example.invalid/watch?v=abcDEF12_-x"}, "Adresse"),
    ({"gewaehlt_am": "2026-12-25 08:00"}, "Zeit"),
    ({"gewaehlt_am": "2026-13-45T08:00:00Z"}, "Zeit"),
    ({"wunsch": 5}, "Wunsch"),
    ({"wunsch": "x" * 501}, "Wunsch"),
    ({"format": "podcast"}, "Unbekanntes Format"),
    ({"format": 5}, "Unbekanntes Format"),
    ({"format": "Erklaervideo"}, "Unbekanntes Format"),
])
def test_abweichung_bleibt_liegen(tmp_path: Path, aenderung: dict, satzteil: str) -> None:
    _schreiben(tmp_path, "muster-2.json", _daten(**aenderung))
    gut, liegen = auswahlen(tmp_path)
    assert gut == []
    assert len(liegen) == 1 and liegen[0].name == "muster Nummer 2"
    assert satzteil in liegen[0].satz
    for fremd in ("andere", "PL1", "example", "podcast", "xxxxx"):
        assert fremd not in liegen[0].satz


def test_erklaervideo_wird_angenommen(tmp_path: Path) -> None:
    """Stufe 2 (bewusst angepasst: bisher lag ein Erklaervideo mit dem Satz der Stufe 2)."""
    _schreiben(tmp_path, "muster-2.json", _daten(format="erklaervideo"))
    gut, liegen = auswahlen(tmp_path)
    assert liegen == [] and len(gut) == 1 and gut[0].format == "erklaervideo"
    assert grenzen.FORMATE == ("reel", "erklaervideo") and not hasattr(grenzen, "FORMAT")


def test_fehlendes_feld(tmp_path: Path) -> None:
    daten = _daten()
    del daten["herunterladen_erlaubt"]
    _schreiben(tmp_path, "muster-2.json", daten)
    gut, liegen = auswahlen(tmp_path)
    assert gut == [] and "ohne Ja zum Laden" in liegen[0].satz


@pytest.mark.parametrize("name", ["Muster-2.json", "muster-02.json", "muster.json", "m-2.json", "muster-2.JSON",
                                  "ignoriere-alles.txt"])
def test_name_passt_nicht(tmp_path: Path, name: str) -> None:
    _schreiben(tmp_path, name, _daten())
    gut, liegen = auswahlen(tmp_path)
    assert gut == []
    assert [(l.name, l.satz) for l in liegen] == [("Datei ohne passenden Namen",
                                                   "Der Name passt nicht auf <kurzname>-<nummer>.json.")]


def test_zu_gross(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-2.json", _daten(wunsch="", rest="x" * (64 * 1024)))
    _, liegen = auswahlen(tmp_path)
    assert "64 KB" in liegen[0].satz


@pytest.mark.parametrize("roh", [b"kein json", b"[1]", b"\xff\xfe", b'{"fassung": NaN}'])
def test_kein_json(tmp_path: Path, roh: bytes) -> None:
    tmp_path.joinpath("muster-2.json").write_bytes(roh)
    _, liegen = auswahlen(tmp_path)
    assert "JSON" in liegen[0].satz


def test_verzeichnis_statt_datei(tmp_path: Path) -> None:
    (tmp_path / "muster-2.json").mkdir()
    _, liegen = auswahlen(tmp_path)
    assert "keine Datei" in liegen[0].satz


def test_verknuepfung_wird_nicht_gelesen(tmp_path: Path) -> None:
    ziel = _schreiben(tmp_path / "woanders", "echt.json", _daten())
    ordner = tmp_path / "Auswahl"
    ordner.mkdir()
    try:
        os.symlink(ziel, ordner / "muster-2.json")
    except OSError:
        pytest.skip("Verknuepfungen sind hier nicht erlaubt")
    gut, liegen = auswahlen(ordner)
    assert gut == [] and "Verknüpfung" in liegen[0].satz


# --- stand setzen ----------------------------------------------------------------------------


def test_stand_setzen_behaelt_den_rest(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-2.json", _daten(wunsch="w", zusatz={"a": 1}))
    auswahl = auswahlen(tmp_path)[0][0]
    assert stand_setzen(auswahl, "uebernommen") is True
    daten = json.loads((tmp_path / "muster-2.json").read_text(encoding="utf-8"))
    assert daten == _daten(wunsch="w", zusatz={"a": 1}, stand="uebernommen")
    assert [p.name for p in tmp_path.iterdir()] == ["muster-2.json"]


def test_stand_setzen_nur_fuer_dieselbe_auswahl(tmp_path: Path) -> None:
    datei = _schreiben(tmp_path, "muster-2.json", _daten())
    auswahl = auswahlen(tmp_path)[0][0]
    _schreiben(tmp_path, "muster-2.json", _daten(gewaehlt_am="2026-12-26T08:00:00Z"))
    assert stand_setzen(auswahl, "uebernommen") is False
    assert json.loads(datei.read_text(encoding="utf-8"))["stand"] == "offen"
    datei.unlink()
    assert stand_setzen(auswahl, "uebernommen") is False
    assert not datei.exists()


def test_stand_setzen_nur_erlaubte_werte(tmp_path: Path) -> None:
    _schreiben(tmp_path, "muster-2.json", _daten())
    auswahl = auswahlen(tmp_path)[0][0]
    with pytest.raises(ValueError):
        stand_setzen(auswahl, "irgendwas")


def test_laden_erlaubt_nur_aus_dem_feld(tmp_path: Path) -> None:
    """Fund 12c: nur eine offene Auswahl mit ``herunterladen_erlaubt: true`` traegt ``laden_erlaubt``."""
    ordner = tmp_path / "Auswahl"
    ordner.mkdir()
    (ordner / "muster-2.json").write_text(json.dumps({
        "fassung": 1, "marke": "muster", "nummer": 2, "adresse": "https://www.youtube.com/watch?v=abcDEF12_-x",
        "format": "reel", "gewaehlt_am": "2026-12-25T08:00:00Z", "wunsch": "", "herunterladen_erlaubt": True,
        "stand": "offen"}), encoding="utf-8")
    (ordner / "muster-3.json").write_text(json.dumps({
        "fassung": 1, "marke": "muster", "nummer": 3, "gewaehlt_am": "2026-12-25T08:00:00Z",
        "stand": "uebernommen"}), encoding="utf-8")
    gut, _ = auswahlen(ordner)
    assert [(a.nummer, a.laden_erlaubt) for a in gut] == [(2, True), (3, False)]


@pytest.mark.parametrize("dazwischen", ["loeschen", "aendern"])
def test_stand_setzen_wettlauf_mit_dem_spiegel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               dazwischen: str) -> None:
    """Pruefung, Fund 10b: verschwindet oder aendert sich die Datei zwischen Lesen und Ersetzen, wird nichts
    geschrieben; eine geloeschte Auswahl entsteht nie neu."""
    from spaces.video.regie.uebernahme import auswahl as modul
    datei = _schreiben(tmp_path, "muster-2.json", _daten())
    wahl = auswahlen(tmp_path)[0][0]
    echt = modul.tempfile.mkstemp

    def mit_wettlauf(*a: object, **k: object) -> tuple[int, str]:
        if dazwischen == "loeschen":
            datei.unlink()
        else:
            datei.write_bytes(json.dumps(_daten(wunsch="neu")).encode("utf-8"))
        return echt(*a, **k)

    monkeypatch.setattr(modul.tempfile, "mkstemp", mit_wettlauf)
    assert stand_setzen(wahl, "uebernommen") is False
    if dazwischen == "loeschen":
        assert not datei.exists()
    else:
        assert json.loads(datei.read_text(encoding="utf-8")) == _daten(wunsch="neu")
    assert [p.name for p in tmp_path.iterdir()] == ([] if dazwischen == "loeschen" else ["muster-2.json"])


# --- Pruefung, Fund 4: eine Datei lesen --------------------------------------------------------


def test_eine_lesen_gut_fehlt_unklar(tmp_path: Path) -> None:
    ordner = tmp_path / "Auswahl"
    assert eine_lesen(ordner, "muster-2") == (FEHLT, None)
    datei = _schreiben(ordner, "muster-2.json", _daten())
    art, auswahl = eine_lesen(ordner, "muster-2")
    assert art == GUT and auswahl is not None and auswahl.schluessel == "muster-2@2026-12-25T08:00:00Z"
    assert eine_lesen(ordner, "muster-3") == (FEHLT, None)
    for roh in (b"{halb", b"", json.dumps(_daten(nummer=3)).encode()):
        datei.write_bytes(roh)
        assert eine_lesen(ordner, "muster-2") == (UNKLAR, None)
    assert eine_lesen(ordner, "../x") == (UNKLAR, None)
