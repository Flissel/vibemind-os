"""Marketing, Unterlagen je Marke auf der Platte (api/unterlagen_ablage.py): pruefen, benennen, atomar ablegen,
entfernen. Nur erfundene Marken und Dateien unter tmp_path."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import struct
import zipfile

import pytest

from spaces.marketing.api import unterlagen_ablage as ua

PDF = b"%PDF-1.4\n% erfundene Probe\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def _zip(*namen: str) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for n in namen:
            z.writestr(n, "<probe/>")
    return puffer.getvalue()


DOCX = _zip("[Content_Types].xml", "word/document.xml")
PPTX = _zip("[Content_Types].xml", "ppt/presentation.xml")


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    wurzel = tmp_path / "ablage"
    wurzel.mkdir()
    monkeypatch.setenv("MARKETING_FIRMEN_ABLAGE", str(wurzel))
    monkeypatch.delenv("MARKETING_MEDIEN_ORDNER", raising=False)
    monkeypatch.delenv("MARKETING_BILD_ORDNER", raising=False)
    return wurzel


def _grund(name: str, roh: bytes) -> str:
    with pytest.raises(ua.Abgelehnt) as fehler:
        ua.pruefen(name, roh)
    return fehler.value.grund


def _link(ziel, link) -> None:
    try:
        os.symlink(ziel, link)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks hier nicht moeglich")


# --- pruefen ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name, roh, art, endung", [
    ("leitfaden.pdf", PDF, "pdf", ".pdf"),
    ("LEITFADEN.PDF", PDF, "pdf", ".pdf"),
    ("profil.docx", DOCX, "word", ".docx"),
    ("vortrag.pptx", PPTX, "folien", ".pptx"),
    ("notiz.txt", "Grüße aus der Werkstatt".encode(), "text", ".txt"),
    ("notiz.txt", b"\xef\xbb\xbfmit BOM", "text", ".txt"),
    ("liesmich.md", b"# Titel\n", "text", ".md"),
    ("logo.png", PNG, "bild", ".png"),
    ("foto.jpg", JPG, "bild", ".jpg"),
    ("ordner/unter/leitfaden.pdf", PDF, "pdf", ".pdf"),
])
def test_gueltig_je_art(name, roh, art, endung):
    assert ua.pruefen(name, roh) == (art, endung)


def test_jpeg_wird_jpg():
    assert ua.pruefen("foto.jpeg", JPG) == ("bild", ".jpg")
    assert ua.pruefen("FOTO.JPEG", JPG) == ("bild", ".jpg")
    assert ua.plattenname(JPG, ".jpeg").endswith(".jpg")


@pytest.mark.parametrize("name, roh", [
    ("leitfaden.pdf", PNG),
    ("profil.docx", _zip("ppt/presentation.xml")),
    ("vortrag.pptx", DOCX),
    ("profil.docx", b"PK\x03\x04 kaputt"),
    ("logo.png", JPG),
    ("foto.jpg", PNG),
    ("notiz.txt", b"a\x00b"),
    ("notiz.md", b"\xff\xfe kein utf-8"),
])
def test_endung_passt_nicht_zum_inhalt(name, roh):
    assert _grund(name, roh) == "inhalt"


@pytest.mark.parametrize("roh", [
    b"PK\x03\x04" + b"\xff" * 40,
    b"PK\x03\x04\x14\x00\x00\x00\x08\x00" + b"\x00" * 3,
    DOCX[: len(DOCX) // 2],
    DOCX[:-10],
    b"PK\x05\x06" + b"\x00" * 18,
    b"PK\x05\x06" + b"\xff" * 18,
])
def test_kaputtes_zip_ist_inhalt(roh):
    assert _grund("profil.docx", roh) == "inhalt"
    assert _grund("vortrag.pptx", roh) == "inhalt"


@pytest.mark.parametrize("fehler", [struct.error, OverflowError, NotImplementedError, KeyError, MemoryError])
def test_jeder_zipfehler_ist_inhalt(monkeypatch, fehler):
    def kaputt(*_a, **_k):
        raise fehler("probe")
    monkeypatch.setattr(ua.zipfile, "ZipFile", kaputt)
    assert _grund("profil.docx", DOCX) == "inhalt"


@pytest.mark.parametrize("roh", ["%PDF-text", None, 123, ["x"]])
def test_kein_bytes_ist_inhalt(roh):
    assert _grund("leitfaden.pdf", roh) == "inhalt"


def test_leer_und_zu_gross():
    assert _grund("leitfaden.pdf", b"") == "leer"
    assert _grund("schad.exe", b"") == "leer"
    gross = PDF + b"0" * (ua.GROESSE_MAX - len(PDF) + 1)
    assert _grund("leitfaden.pdf", gross) == "zu_gross"
    assert _grund("schad.exe", gross) == "zu_gross"
    genau = PDF + b"0" * (ua.GROESSE_MAX - len(PDF))
    assert ua.pruefen("leitfaden.pdf", genau) == ("pdf", ".pdf")


@pytest.mark.parametrize("name", ["schad.exe", "bild.svg", "tabelle.xlsx", "alt.doc", "ohne_endung", "leitfaden.pdf.exe"])
def test_fremde_endung(name):
    assert _grund(name, PDF) == "art"


def test_abgelehnt_traegt_nur_den_grund():
    fehler = ua.Abgelehnt("inhalt")
    assert fehler.grund == "inhalt" and str(fehler) == "inhalt"


def test_feste_werte():
    assert ua.GROESSE_MAX == 10 * 1024 * 1024
    assert ua.TEXT_MAX == 200_000
    assert ua.JE_MARKE_MAX == 50


# --- Namen -----------------------------------------------------------------------------------------------------

def test_plattenname_ist_hash_und_passt_zur_regel():
    name = ua.plattenname(PDF, ".pdf")
    assert name == "unt-" + hashlib.sha256(PDF).hexdigest()[:32] + ".pdf"
    assert ua.NAME.fullmatch(name)
    assert ua.plattenname(PDF, ".pdf") == name
    assert ua.plattenname(PDF + b"x", ".pdf") != name
    for endung in (".docx", ".pptx", ".txt", ".md", ".png", ".jpg"):
        assert ua.NAME.fullmatch(ua.plattenname(PDF, endung))
    for falsch in ("unt-" + "0" * 32 + ".exe", "unt-" + "A" * 32 + ".pdf", "../unt-" + "0" * 32 + ".pdf",
                   "unt-" + "0" * 31 + ".pdf", "unt-" + "0" * 32 + ".jpeg"):
        assert not ua.NAME.fullmatch(falsch)


def test_anzeigename_ohne_pfad_und_steuerzeichen():
    assert ua.anzeigename("..\\x\\a.pdf") == "a.pdf"
    assert ua.anzeigename("../../etc/a.pdf") == "a.pdf"
    assert ua.anzeigename("a\x00b.pdf") == "ab.pdf"
    assert ua.anzeigename("a\x1fb\x7f.pdf") == "ab.pdf"
    assert ua.anzeigename("  Leitfaden 2026.pdf \n") == "Leitfaden 2026.pdf"
    lang = ua.anzeigename("x" * 300 + ".pdf")
    assert len(lang) == 200 and lang == "x" * 200
    assert ua.anzeigename("") == "Unterlage"
    assert ua.anzeigename("   ") == "Unterlage"
    assert ua.anzeigename("ordner/") == "Unterlage"
    assert ua.anzeigename("\x00\x01") == "Unterlage"


# --- Platte ----------------------------------------------------------------------------------------------------

def test_ohne_ablage(tmp_path, monkeypatch):
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE", raising=False)
    assert ua.eingerichtet() is False
    assert ua.ordner("blumen") is None
    assert ua.ordner("blumen", anlegen=True) is None
    name = ua.plattenname(PDF, ".pdf")
    assert _nicht_ablegbar("blumen", name) == "keine_ablage"
    assert ua.pfad("blumen", name) is None
    assert ua.entfernen("blumen", name) is False                # ohne Ablage kein "weg"
    assert ua.alles_entfernen("blumen") == 0


def _nicht_ablegbar(mandant, dateiname, roh=PDF) -> str:
    with pytest.raises(ua.NichtAblegbar) as fehler:
        ua.ablegen(mandant, dateiname, roh)
    assert isinstance(fehler.value, OSError)
    assert str(fehler.value) == fehler.value.grund               # nur der Grund, kein Name, kein Pfad
    return fehler.value.grund


def test_nicht_ablegbar_je_grund(ablage, tmp_path, monkeypatch):
    name = ua.plattenname(PDF, ".pdf")
    assert _nicht_ablegbar("../x", name) == "marke"
    assert _nicht_ablegbar("blumen", "leitfaden.pdf") == "name"
    with monkeypatch.context() as m:
        m.delenv("MARKETING_FIRMEN_ABLAGE")
        assert _nicht_ablegbar("blumen", name) == "keine_ablage"
    assert not (ablage / "blumen").exists()
    draussen = tmp_path / "draussen"                            # zuletzt: ohne Symlinks wird nur dieser Teil uebersprungen
    draussen.mkdir()
    _link(draussen, ablage / "werkstatt")
    assert _nicht_ablegbar("werkstatt", name) == "ordner"
    assert os.listdir(draussen) == []


def test_ablage_gleich_flachem_medienordner_gilt_als_nicht_eingerichtet(ablage, monkeypatch):
    monkeypatch.setenv("MARKETING_MEDIEN_ORDNER", str(ablage))
    assert ua.eingerichtet() is False
    assert ua.ordner("blumen", anlegen=True) is None
    assert _nicht_ablegbar("blumen", ua.plattenname(PDF, ".pdf")) == "keine_ablage"
    assert ua.entfernen("blumen", ua.plattenname(PDF, ".pdf")) is False


def test_ordner_anlegen(ablage):
    assert ua.eingerichtet() is True
    assert ua.ordner("blumen") is None
    assert not (ablage / "blumen").exists()
    o = ua.ordner("blumen", anlegen=True)
    assert o is not None and os.path.samefile(o, ablage / "blumen" / "unterlagen")
    assert ua.ordner("blumen") == o
    if os.name == "posix":
        assert (ablage / "blumen").stat().st_mode & 0o777 == 0o755 & ~_umask()
        assert (ablage / "blumen" / "unterlagen").stat().st_mode & 0o777 == 0o755 & ~_umask()


def _umask() -> int:
    alt = os.umask(0)
    os.umask(alt)
    return alt


def test_ablegen_zweimal(ablage):
    name = ua.plattenname(PDF, ".pdf")
    assert ua.ablegen("blumen", name, PDF) is True
    assert ua.ablegen("blumen", name, PDF) is False
    unterlagen = ablage / "blumen" / "unterlagen"
    assert sorted(os.listdir(unterlagen)) == [name]
    assert (unterlagen / name).read_bytes() == PDF
    p = ua.pfad("blumen", name)
    assert p is not None and os.path.samefile(p, unterlagen / name)
    if os.name == "posix":
        assert (unterlagen / name).stat().st_mode & 0o777 == 0o644


def test_ablegen_fehler_laesst_keine_zwischendatei(ablage, monkeypatch):
    name = ua.plattenname(PDF, ".pdf")

    def kaputt(*_a, **_k):
        raise PermissionError("probe")
    with monkeypatch.context() as m:
        m.setattr(ua.os, "replace", kaputt)
        with pytest.raises(OSError) as fehler:
            ua.ablegen("blumen", name, PDF)
        assert not isinstance(fehler.value, ua.NichtAblegbar)   # echter Schreibfehler geht durch
    assert os.listdir(ablage / "blumen" / "unterlagen") == []


def test_pfad_kein_link_nicht_ausserhalb(ablage, tmp_path):
    name = ua.plattenname(PDF, ".pdf")
    unterlagen = ablage / "blumen" / "unterlagen"
    unterlagen.mkdir(parents=True)
    assert ua.pfad("blumen", name) is None                      # fehlt
    (unterlagen / name).mkdir()
    assert ua.pfad("blumen", name) is None                      # Ordner statt Datei
    (unterlagen / name).rmdir()
    assert ua.pfad("blumen", "../" + name) is None
    assert ua.pfad("blumen", "leitfaden.pdf") is None
    draussen = tmp_path / "draussen.pdf"
    draussen.write_bytes(PDF)
    _link(draussen, unterlagen / name)
    assert ua.pfad("blumen", name) is None                      # Link auf eine Datei draussen
    assert ua.entfernen("blumen", name) is False                # Link bleibt, Ziel bleibt
    assert ua.ablegen("blumen", name, PDF) is True              # ersetzt den Link, nicht das Ziel
    assert draussen.read_bytes() == PDF and not os.path.islink(unterlagen / name)


def test_unterlagen_ordner_als_link_gilt_nicht(ablage, tmp_path):
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    fremd = draussen / ua.plattenname(PDF, ".pdf")
    fremd.write_bytes(PDF)
    (ablage / "blumen").mkdir()
    _link(draussen, ablage / "blumen" / "unterlagen")
    assert ua.ordner("blumen") is None
    assert ua.pfad("blumen", fremd.name) is None
    assert ua.entfernen("blumen", fremd.name) is False
    assert ua.alles_entfernen("blumen") == 0
    assert _nicht_ablegbar("blumen", fremd.name) == "ordner"
    assert fremd.is_file()


def test_markenordner_als_link_bekommt_nichts(ablage, tmp_path):
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    _link(draussen, ablage / "blumen")
    assert ua.ordner("blumen", anlegen=True) is None
    assert _nicht_ablegbar("blumen", ua.plattenname(PDF, ".pdf")) == "ordner"
    assert ua.entfernen("blumen", ua.plattenname(PDF, ".pdf")) is False
    assert os.listdir(draussen) == []


@pytest.mark.parametrize("mandant", ["../x", "A", "", "blumen/..", None])
def test_fremder_mandant_name(ablage, mandant):
    name = ua.plattenname(PDF, ".pdf")
    assert ua.ordner(mandant) is None
    assert ua.ordner(mandant, anlegen=True) is None
    assert ua.pfad(mandant, name) is None
    assert _nicht_ablegbar(mandant, name) == "marke"
    assert ua.entfernen(mandant, name) is False
    assert ua.alles_entfernen(mandant) == 0
    assert os.listdir(ablage) == []


@pytest.mark.parametrize("dateiname", ["leitfaden.pdf", "../unt-" + "0" * 32 + ".pdf", "unt-" + "0" * 32 + ".exe",
                                       None])
def test_fremder_dateiname(ablage, dateiname):
    assert _nicht_ablegbar("blumen", dateiname) == "name"
    assert ua.pfad("blumen", dateiname) is None
    assert ua.entfernen("blumen", dateiname) is False


def test_entfernen_fehlende_datei_ist_true(ablage):
    name = ua.plattenname(PDF, ".pdf")
    assert ua.entfernen("blumen", name) is True                 # weder Markenordner noch Datei
    (ablage / "blumen").mkdir()
    assert ua.entfernen("blumen", name) is True                 # Markenordner ohne unterlagen/
    ua.ordner("blumen", anlegen=True)
    assert ua.entfernen("blumen", name) is True
    assert ua.ablegen("blumen", name, PDF) is True
    assert ua.entfernen("blumen", name) is True
    assert ua.pfad("blumen", name) is None


def test_entfernen_ohne_ablage_ist_false(ablage, monkeypatch):
    name = ua.plattenname(PDF, ".pdf")
    assert ua.ablegen("blumen", name, PDF) is True
    monkeypatch.delenv("MARKETING_FIRMEN_ABLAGE")
    assert ua.entfernen("blumen", name) is False
    assert (ablage / "blumen" / "unterlagen" / name).is_file()


def test_entfernen_ordner_an_der_stelle_ist_false(ablage):
    name = ua.plattenname(PDF, ".pdf")
    unterlagen = ablage / "blumen" / "unterlagen"
    (unterlagen / name).mkdir(parents=True)
    assert ua.entfernen("blumen", name) is False
    assert (unterlagen / name).is_dir()


def test_zwischendatei_wird_uebergangen_und_aufgeraeumt(ablage):
    name = ua.plattenname(PDF, ".pdf")
    unterlagen = ablage / "blumen" / "unterlagen"
    unterlagen.mkdir(parents=True)
    rest = name + ".0123456789abcdef.teil"
    (unterlagen / rest).write_bytes(PDF[:5])
    assert ua.pfad("blumen", name) is None
    assert ua.pfad("blumen", rest) is None
    assert ua.entfernen("blumen", rest) is False                # kein gueltiger Name
    assert (unterlagen / rest).is_file()
    assert ua.entfernen("blumen", name) is True                 # die Unterlage selbst fehlt
    assert ua.ablegen("blumen", name, PDF) is True              # Rest stoert das Ablegen nicht
    assert ua.alles_entfernen("blumen") == 2
    assert not unterlagen.exists()


def test_alles_entfernen_laesst_den_markenordner_stehen(ablage):
    marke = ablage / "werkstatt"
    for roh, endung in ((PDF, ".pdf"), (PNG, ".png")):
        assert ua.ablegen("werkstatt", ua.plattenname(roh, endung), roh) is True
    (marke / "vid-0123abcd-probe.mp4").write_bytes(b"probe")
    (marke / "anderes").mkdir()
    (marke / "anderes" / "bleibt.txt").write_bytes(b"probe")
    ua.ablegen("blumen", ua.plattenname(PDF, ".pdf"), PDF)
    assert ua.alles_entfernen("werkstatt") == 2
    assert not (marke / "unterlagen").exists()
    assert (marke / "vid-0123abcd-probe.mp4").is_file()
    assert (marke / "anderes" / "bleibt.txt").is_file()
    assert ua.pfad("blumen", ua.plattenname(PDF, ".pdf")) is not None
    assert ua.alles_entfernen("werkstatt") == 0                 # zweimal ist kein Fehler


def test_alles_entfernen_folgt_keinem_link(ablage, tmp_path):
    draussen = tmp_path / "draussen.pdf"
    draussen.write_bytes(PDF)
    ua.ablegen("werkstatt", ua.plattenname(PDF, ".pdf"), PDF)
    unterlagen = ablage / "werkstatt" / "unterlagen"
    _link(draussen, unterlagen / ua.plattenname(PNG, ".png"))
    assert ua.alles_entfernen("werkstatt") == 1
    assert draussen.read_bytes() == PDF


def test_keine_namen_im_protokoll(ablage, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    name = ua.plattenname(PDF, ".pdf")
    assert ua.ablegen("blumen", name, PDF) is True

    def kaputt(*_a, **_k):
        raise PermissionError("probe")
    with monkeypatch.context() as m:
        m.setattr(ua.os, "remove", kaputt)
        m.setattr(ua.os, "unlink", kaputt)
        assert ua.entfernen("blumen", name) is False
        assert ua.alles_entfernen("blumen") == 0
    assert caplog.records, "Fehler sollen protokolliert werden"
    text = caplog.text + " ".join(str(r.args) for r in caplog.records)
    for geheim in ("blumen", name, name[4:20], "leitfaden", str(ablage)):
        assert geheim not in text
    assert "PermissionError" in text
