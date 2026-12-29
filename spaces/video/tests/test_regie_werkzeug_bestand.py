"""Bestand eines Bildfilms: Liste und Bilder aus dem Ordner des Betreibers, gemalt unter ``tmp_path``."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import struct
import warnings
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from spaces.video.regie.werkzeuge import bestand
from spaces.video.regie.werkzeuge.lauf import LaufFehler
from spaces.video.regie.werkzeuge.sichtpruefung import bild_zurichten
from spaces.video.regie.werkzeuge.vorgaben import vorgaben
from spaces.video.tests.regie_werkzeug_hilfe import bestand_ordner, bildlauf, malen


def _liste(ordner: Path) -> dict[str, Any]:
    return json.loads((ordner / "bestand.json").read_text(encoding="utf-8"))


def _schreiben(ordner: Path, daten: object) -> None:
    (ordner / "bestand.json").write_text(json.dumps(daten), encoding="utf-8")


def _eintrag_aendern(ordner: Path, nr: int, **felder: Any) -> None:
    """Den Eintrag ``nr`` (ab 0) der Liste aendern."""
    daten = _liste(ordner)
    daten["bilder"][nr] |= felder
    _schreiben(ordner, daten)


def _satz(ordner: Path) -> str:
    """Der Satz, mit dem ``lesen`` ablehnt; nie mit dem Ort des Ordners."""
    with pytest.raises(LaufFehler) as fehler:
        bestand.lesen(str(ordner))
    satz = str(fehler.value)
    assert str(ordner) not in satz and ordner.as_posix() not in satz
    return satz


# --- gueltig ---------------------------------------------------------------------------------


def test_bilder_in_der_reihenfolge_der_liste_mit_ihrer_pruefsumme(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    daten = _liste(ordner)
    daten["bilder"].reverse()
    _schreiben(ordner, daten)
    bilder = bestand.lesen(str(ordner))
    assert [bild.name for bild in bilder] == ["regal", "werkbank-nah", "werkbank-weit"]
    assert [bild.zeigt for bild in bilder] == [eintrag["zeigt"] for eintrag in daten["bilder"]]
    for bild in bilder:
        roh = (ordner / f"{bild.name}.jpg").read_bytes()
        assert Path(bild.quelle) == ordner / f"{bild.name}.jpg" and Path(bild.quelle).is_absolute()
        assert bild.pruefsumme == hashlib.sha256(roh).hexdigest()
        assert bestand.roh(dataclasses.asdict(bild)) == roh


def test_was_gilt_nimmt_auch_die_zurichtung_an(tmp_path: Path) -> None:
    """Sonst hielte der Lauf erst beim Bauen: PNG, grosse Endung, gedrehte Aufnahme und die schmalste Breite."""
    ordner = bestand_ordner(tmp_path, namen=("a", "b", "c", "d"))
    malen(ordner / "b.png", 1920, 1080)
    (ordner / "c.jpg").unlink()
    malen(ordner / "c.JPG", 1280, 720)
    with Image.open(ordner / "d.jpg") as quer:
        hochkant = quer.transpose(Image.Transpose.ROTATE_90)
    drehung = Image.Exif()
    drehung[0x0112] = 6
    hochkant.save(ordner / "d.jpg", exif=drehung)
    _eintrag_aendern(ordner, 1, datei="b.png")
    _eintrag_aendern(ordner, 2, datei="c.JPG", zeigt=f"  {'x' * bestand.ZEIGT_MAX} ")
    bilder = bestand.lesen(str(ordner))
    assert len(bilder) == 4 and bilder[2].zeigt == "x" * 300
    for bild in bilder:
        assert bild_zurichten(bestand.roh(dataclasses.asdict(bild)), tmp_path / "fertig.jpg") is None


def test_liste_mit_bom_gilt(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    datei = ordner / "bestand.json"
    datei.write_bytes(b"\xef\xbb\xbf" + datei.read_bytes())
    assert len(bestand.lesen(str(ordner))) == 3


# --- Liste -----------------------------------------------------------------------------------


def test_ohne_ordner_und_ohne_liste(tmp_path: Path) -> None:
    assert _satz(tmp_path / "fehlt") == "Den Ordner des Bestands gibt es nicht."
    ordner = bestand_ordner(tmp_path)
    (ordner / "bestand.json").unlink()
    assert _satz(ordner) == "bestand.json: die Datei fehlt im Ordner."


@pytest.mark.parametrize("roh", [
    b"{", b"", b'{"version": 1, "bilder": "\xff"}', b'{"version": NaN, "bilder": []}', b"[" * 20_000,
    b'{"version": 1, "bilder": [], "bilder": []}',      # die erste Liste fiele sonst still weg
], ids=["halb", "leer", "kein-utf8", "nan", "tief", "doppelt"])
def test_liste_ohne_gueltiges_json(tmp_path: Path, roh: bytes) -> None:
    ordner = bestand_ordner(tmp_path)
    (ordner / "bestand.json").write_bytes(roh)
    assert _satz(ordner) == "bestand.json: kein gültiges JSON in UTF-8, oder ein Schlüssel steht doppelt."


@pytest.mark.parametrize(("daten", "teil"), [
    ([], "muss ein Objekt mit version und bilder sein"),
    ({"version": 1}, "muss ein Objekt mit version und bilder sein"),
    ({"version": 2, "bilder": []}, "version muss 1 sein"),
    ({"version": True, "bilder": []}, "version muss 1 sein"),
    ({"version": 1, "bilder": {}}, "bilder muss eine Liste sein"),
    ({"version": 1, "bilder": [], "notiz": ""}, "Schlüssel 'notiz' ist nicht erlaubt"),
])
def test_liste_mit_falscher_form(tmp_path: Path, daten: object, teil: str) -> None:
    ordner = bestand_ordner(tmp_path)
    _schreiben(ordner, daten)
    satz = _satz(ordner)
    assert satz.startswith("bestand.json") and teil in satz


def test_zu_grosse_liste(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ordner = bestand_ordner(tmp_path)
    monkeypatch.setattr(bestand, "LISTE_MAX", 10)
    assert _satz(ordner).startswith("bestand.json: die Datei ist größer als")


@pytest.mark.parametrize("anzahl", [0, 1, 25])
def test_zu_wenige_und_zu_viele_bilder(tmp_path: Path, anzahl: int) -> None:
    ordner = bestand_ordner(tmp_path)
    daten = _liste(ordner)
    vorlage = daten["bilder"][0]
    daten["bilder"] = [vorlage | {"name": f"bild-{nr}"} for nr in range(anzahl)]
    _schreiben(ordner, daten)
    assert _satz(ordner) == f"Ein Bestand hat 2 bis 24 Bilder, in bestand.json stehen {anzahl}."


def test_vierundzwanzig_bilder_gelten(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    daten = _liste(ordner)
    daten["bilder"] = [daten["bilder"][0] | {"name": f"bild-{nr}"} for nr in range(24)]
    _schreiben(ordner, daten)
    assert len(bestand.lesen(str(ordner))) == 24


# --- Eintraege -------------------------------------------------------------------------------


def test_jeder_mangel_wird_genannt_und_kein_bild_faellt_still_weg(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path, namen=("gut", "quadrat", "klein"))
    malen(ordner / "quadrat.jpg", 1000, 1000)
    malen(ordner / "klein.jpg", 800, 450)
    with pytest.raises(LaufFehler) as fehler:
        bestand.lesen(str(ordner))
    assert "quadrat" in str(fehler.value) and "klein" in str(fehler.value) and "gut" not in str(fehler.value)
    assert str(fehler.value) == ("Bild quadrat: kein Querformat nahe 16:9; schmaler als 1280 Punkte. "
                                 "Bild klein: schmaler als 1280 Punkte.")


NAME_FALSCH = ("Bild Nr. 2: name darf nur Kleinbuchstaben von a bis z, Ziffern und Bindestriche haben, höchstens "
               "40 Zeichen und keinen Bindestrich am Anfang.")
DATEI_FALSCH = "Bild werkbank-nah: datei muss ein Dateiname ohne Ordner sein."
ENDUNG_FALSCH = "Bild werkbank-nah: datei muss auf .jpg, .jpeg oder .png enden."


@pytest.mark.parametrize(("felder", "satz"), [
    *(({"name": name}, NAME_FALSCH) for name in ("Regal", "möbel", "", "-a", "a b", "../x", "a\n", "a" * 41, 7, None)),
    ({"name": "werkbank-weit"}, "Bild werkbank-weit: name steht doppelt in der Liste, auch als Nr. 2."),
    *(({"datei": datei}, DATEI_FALSCH) for datei in (
        "sub/regal.jpg", "sub\\regal.jpg", "../regal.jpg", "..", "C:\\regal.jpg", "C:regal.jpg", "regal.jpg:a.jpg",
        "/regal.jpg", "a..b.jpg", "regal\0.jpg", "", 7, None)),
    *(({"datei": datei}, ENDUNG_FALSCH) for datei in ("regal.gif", "regal", "bestand.json", "regal.jpg.exe")),
    ({"datei": "fehlt.jpg"}, "Bild werkbank-nah: die Datei fehlt im Ordner."),
    *(({"zeigt": zeigt}, "Bild werkbank-nah: zeigt ist leer.") for zeigt in ("", "  ")),
    *(({"zeigt": zeigt}, "Bild werkbank-nah: zeigt muss ein Text sein.") for zeigt in (7, None)),
    ({"zeigt": "x" * 301}, "Bild werkbank-nah: zeigt hat 301 Zeichen, erlaubt sind höchstens 300."),
    *(({"zeigt": zeigt}, "Bild werkbank-nah: zeigt muss eine Zeile ohne Steuerzeichen sein.")
      for zeigt in ("eins\nzwei", "eins\u2028zwei", "eins\x1bzwei", "eins\ud800")),
    ({"quelle": "x"}, "Bild werkbank-nah: Schlüssel 'quelle' ist nicht erlaubt."),
])
def test_eintrag_mit_einem_mangel(tmp_path: Path, felder: dict[str, Any], satz: str) -> None:
    ordner = bestand_ordner(tmp_path)
    _eintrag_aendern(ordner, 1, **felder)
    assert _satz(ordner) == satz


def test_eintrag_ohne_feld_und_ohne_objekt(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    daten = _liste(ordner)
    del daten["bilder"][0]["zeigt"]
    daten["bilder"][1] = {}
    daten["bilder"][2] = "regal.jpg"
    _schreiben(ordner, daten)
    assert _satz(ordner) == ("Bild werkbank-weit: zeigt fehlt. Bild Nr. 2: name fehlt; datei fehlt; zeigt fehlt. "
                             "Bild Nr. 3: der Eintrag ist kein Objekt.")


# --- Dateien ---------------------------------------------------------------------------------


def _png_mit_kopf(breite: int, hoehe: int) -> bytes:
    """Ein PNG, dessen Kopf mehr Punkte verspricht, als seine Daten tragen."""
    def stueck(art: bytes, inhalt: bytes) -> bytes:
        return struct.pack(">I", len(inhalt)) + art + inhalt + struct.pack(">I", zlib.crc32(art + inhalt))

    kopf = struct.pack(">IIBBBBB", breite, hoehe, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + stueck(b"IHDR", kopf) + stueck(b"IDAT", zlib.compress(b"\0")) + stueck(b"IEND", b"")


UNLESBAR = "Bild werkbank-nah: nicht als JPEG oder PNG lesbar."


def _gekuerzt(datei: Path) -> bytes:
    return datei.read_bytes()[:-2000]


def _als_gif(datei: Path) -> bytes:
    with Image.open(datei) as bild:
        bild.save(datei.with_suffix(".gif"))
    return datei.with_suffix(".gif").read_bytes()


@pytest.mark.parametrize(("inhalt", "satz"), [
    (lambda _: b"Das ist nur ein Text.", UNLESBAR),
    (lambda _: b"", UNLESBAR),
    (_gekuerzt, UNLESBAR),
    (_als_gif, UNLESBAR),
    (lambda _: _png_mit_kopf(12_800, 7_200), "Bild werkbank-nah: zu viele Punkte."),     # Pillow warnt nur
    (lambda _: _png_mit_kopf(32_000, 18_000), "Bild werkbank-nah: zu viele Punkte."),    # Pillow wirft
])
def test_kaputte_und_uebergrosse_bilder(tmp_path: Path, inhalt: Callable[[Path], bytes], satz: str) -> None:
    ordner = bestand_ordner(tmp_path)
    datei = ordner / "werkbank-nah.jpg"
    datei.write_bytes(inhalt(datei))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _satz(ordner) == satz


def test_zu_grosse_datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert bestand.DATEI_MAX == 20 * 1024 * 1024
    ordner = bestand_ordner(tmp_path)
    groesse = max(datei.stat().st_size for datei in ordner.glob("*.jpg"))
    with (ordner / "werkbank-nah.jpg").open("ab") as strom:
        strom.write(b"\0" * groesse)
    monkeypatch.setattr(bestand, "DATEI_MAX", groesse)
    assert _satz(ordner).startswith("Bild werkbank-nah: die Datei ist größer als")


def test_ordner_mit_bildnamen_ist_keine_datei(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    (ordner / "werkbank-nah.jpg").unlink()
    (ordner / "werkbank-nah.jpg").mkdir()
    assert _satz(ordner) == "Bild werkbank-nah: unter diesem Namen liegt keine Datei."


@pytest.mark.parametrize("name", ["werkbank-nah.jpg", "bestand.json"])
def test_verknuepfung_statt_datei(tmp_path: Path, name: str) -> None:
    """Auch wenn das Ziel taugt; das Bild selbst laege sonst ausserhalb des Ordners."""
    ordner = bestand_ordner(tmp_path)
    draussen = tmp_path / name
    os.replace(ordner / name, draussen)
    try:
        (ordner / name).symlink_to(draussen)
    except OSError:
        pytest.skip("Das System lässt hier keine Verknüpfung anlegen.")
    wer = "bestand.json" if name == "bestand.json" else "Bild werkbank-nah"
    assert _satz(ordner) == f"{wer}: die Datei ist eine Verknüpfung, gelesen wird nur eine echte."


# --- feste Vorlage ---------------------------------------------------------------------------


def _vorlage(tmp_path: Path, name: str = "vorlage.jpg", breite: int = 1920, hoehe: int = 1080) -> Path:
    datei = tmp_path / name
    malen(datei, breite, hoehe)
    return datei


def _vorlagensatz(datei: Path) -> str:
    """Der Satz, mit dem ``vorlage_lesen`` ablehnt; nie mit dem Ort oder dem Namen der Datei."""
    with pytest.raises(LaufFehler) as fehler:
        bestand.vorlage_lesen(str(datei))
    satz = str(fehler.value)
    assert datei.name not in satz and str(datei.parent) not in satz and datei.parent.as_posix() not in satz
    return satz


@pytest.mark.parametrize("name", ["vorlage.jpg", "vorlage.png"])
def test_vorlage_mit_pfad_und_pruefsumme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    datei = _vorlage(tmp_path, name)
    monkeypatch.chdir(tmp_path)
    for angabe in (str(datei), name):
        bild = bestand.vorlage_lesen(angabe)
        assert (bild.name, bild.quelle) == ("vorlage", str(datei))
        assert bild.pruefsumme == hashlib.sha256(datei.read_bytes()).hexdigest()
        assert bestand.roh(dataclasses.asdict(bild)) == datei.read_bytes()


def test_vorlage_hat_dieselbe_form_wie_ein_bild_des_bestands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = tmp_path / "text.jpg"
    text.write_text("Das ist nur ein Text.", encoding="utf-8")
    assert _vorlagensatz(text) == "Vorlage: nicht als JPEG oder PNG lesbar."
    assert _vorlagensatz(_vorlage(tmp_path, breite=1080, hoehe=1920)) == (
        "Vorlage: kein Querformat nahe 16:9; schmaler als 1280 Punkte.")
    assert _vorlagensatz(_vorlage(tmp_path, breite=800, hoehe=450)) == "Vorlage: schmaler als 1280 Punkte."
    assert _vorlagensatz(tmp_path / "fehlt.jpg") == "Vorlage: die Datei fehlt im Ordner."
    assert _vorlagensatz(tmp_path / "weg" / "fehlt.jpg") == "Vorlage: die Datei fehlt im Ordner."
    (tmp_path / "ordner.jpg").mkdir()
    assert _vorlagensatz(tmp_path / "ordner.jpg") == "Vorlage: unter diesem Namen liegt keine Datei."
    datei = _vorlage(tmp_path)
    monkeypatch.setattr(bestand, "DATEI_MAX", datei.stat().st_size - 1)
    assert _vorlagensatz(datei).startswith("Vorlage: die Datei ist größer als")


def test_vorlage_ist_keine_verknuepfung(tmp_path: Path) -> None:
    link = tmp_path / "link.jpg"
    try:
        link.symlink_to(_vorlage(tmp_path))
    except OSError:
        pytest.skip("Das System lässt hier keine Verknüpfung anlegen.")
    assert _vorlagensatz(link) == "Vorlage: die Datei ist eine Verknüpfung, gelesen wird nur eine echte."


# --- noch einmal lesen -----------------------------------------------------------------------


def test_ein_geaendertes_bild_wird_beim_erneuten_lesen_erkannt(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    bild = dataclasses.asdict(bestand.lesen(str(ordner))[0])
    malen(ordner / "werkbank-weit.jpg", 1920, 1080, farbe=(9, 9, 9))
    with pytest.raises(LaufFehler, match="werkbank-weit"):
        bestand.roh(bild)


def test_roh_haelt_bei_einem_byte_und_bei_fehlender_datei(tmp_path: Path) -> None:
    ordner = bestand_ordner(tmp_path)
    bild = dataclasses.asdict(bestand.lesen(str(ordner))[0])
    datei = ordner / "werkbank-weit.jpg"
    inhalt = datei.read_bytes()
    for stoeren in (lambda: datei.write_bytes(inhalt + b"\0"), datei.unlink):
        stoeren()
        with pytest.raises(LaufFehler) as fehler:
            bestand.roh(bild)
        assert "werkbank-weit" in str(fehler.value) and str(ordner) not in str(fehler.value)
    datei.write_bytes(inhalt)
    assert bestand.roh(bild) == inhalt


def test_roh_liest_die_bilder_aus_den_vorgaben(tmp_path: Path) -> None:
    lauf = bildlauf(tmp_path)
    assert [bestand.roh(bild) for bild in vorgaben(lauf)["bestand"]] == [
        (tmp_path / "bestand" / f"{name}.jpg").read_bytes() for name in ("werkbank-weit", "werkbank-nah", "regal")]
