"""Einstellungen des Sprachdienstes: jede Zeile der Tabelle mit gutem und schlechtem Wert."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from spaces.desktop.sprache.einstellungen import Einstellungen, EinstellungsFehler, laden

SCHLUESSEL = "k" * 31 + "Z"          # 32 Zeichen, gerade lang genug


def test_vorgaben_ohne_jede_angabe():
    assert laden({}) == Einstellungen(
        port=8182, brain_url="http://127.0.0.1:5000", modell="small", mikrofon=False,
        taste="f9", taste_code=0x78, bedenkzeit_s=1.5, schluessel="", sprache="de", protokoll=None, schnell="aus",
        geraet="prozessor")


def test_ohne_umgebung_gilt_die_des_prozesses(monkeypatch):
    monkeypatch.setenv("VIBEMIND_SPRACHE_PORT", "8190")
    monkeypatch.delenv("VIBEMIND_SPRACHE_SCHLUESSEL_FILE", raising=False)
    assert laden().port == 8190


def test_leere_angaben_sind_keine_angaben():
    namen = ("PORT", "BRAIN_URL", "MODELL", "MIKROFON", "TASTE", "BEDENKZEIT", "SCHLUESSEL", "SCHLUESSEL_FILE", "SPRACHE",
             "PROTOKOLL", "SCHNELL", "GERAET")
    assert laden({f"VIBEMIND_SPRACHE_{n}": " " for n in namen}) == laden({})


@pytest.mark.parametrize("wert, sprache", [("de", "de"), (" en ", "en"), ("raten", None)])
def test_bevorzugte_sprache(wert, sprache):
    assert laden({"VIBEMIND_SPRACHE_SPRACHE": wert}).sprache == sprache


@pytest.mark.parametrize("wert", ["deutsch", "DE", "xx", "de,en"])
def test_eine_unbekannte_sprache_ist_ein_fehler(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_SPRACHE"):
        laden({"VIBEMIND_SPRACHE_SPRACHE": wert})


@pytest.mark.parametrize("wert", ["prozessor", "grafikkarte", " automatisch "])
def test_geraet_gut(wert):
    assert laden({"VIBEMIND_SPRACHE_GERAET": wert}).geraet == wert.strip()


@pytest.mark.parametrize("wert", ["cuda", "Grafikkarte", "an", "1"])
def test_geraet_schlecht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_GERAET"):
        laden({"VIBEMIND_SPRACHE_GERAET": wert})


@pytest.mark.parametrize("wert, port", [("1024", 1024), ("8182", 8182), (" 9000 ", 9000), ("65535", 65535)])
def test_port_gut(wert, port):
    assert laden({"VIBEMIND_SPRACHE_PORT": wert}).port == port


@pytest.mark.parametrize("wert", ["1023", "65536", "8765", "8766", "0", "-8182", "abc", "81.82", "8_182", "²", "99999999"])
def test_port_schlecht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_PORT"):
        laden({"VIBEMIND_SPRACHE_PORT": wert})


@pytest.mark.parametrize("wert", ["http://127.0.0.1:5000", "http://localhost:5001", "http://[::1]:5000",
                                  "http://127.0.0.1"])
def test_brain_url_gut(wert):
    assert laden({"VIBEMIND_SPRACHE_BRAIN_URL": wert}).brain_url == wert


@pytest.mark.parametrize("wert", [
    "https://127.0.0.1:5000", "http://192.0.2.7:5000", "http://example.invalid", "127.0.0.1:5000",
    "http://127.0.0.1:5000/", "http://127.0.0.1:5000/api", "http://127.0.0.1:5000?a=1", "http://127.0.0.1:5000#a",
    "http://127.0.0.1@example.invalid", "http://nutzer:geheim@127.0.0.1:5000", "http://localhost.example.invalid",
    "http://127.0.0.1:0", "http://127.0.0.1:65536", "http://127.0.0.1:", "http://::1:5000", "http://127.0.0.1:5000\n/x",
])
def test_brain_url_schlecht_und_die_meldung_nennt_sie_nicht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_BRAIN_URL") as fehler:
        laden({"VIBEMIND_SPRACHE_BRAIN_URL": wert})
    assert "geheim" not in str(fehler.value)


@pytest.mark.parametrize("wert", ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"])
def test_modell_gut(wert):
    assert laden({"VIBEMIND_SPRACHE_MODELL": wert}).modell == wert


def test_modell_als_vorhandener_ordner(tmp_path):
    assert laden({"VIBEMIND_SPRACHE_MODELL": str(tmp_path)}).modell == str(tmp_path)


def test_modell_schlecht(tmp_path):
    datei = tmp_path / "modell.bin"
    datei.write_bytes(b"")
    for wert in ("riesig", "fremd/modell", str(tmp_path / "fehlt"), str(datei)):
        with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_MODELL"):
            laden({"VIBEMIND_SPRACHE_MODELL": wert})


@pytest.mark.parametrize("wert, an", [("1", True), ("0", False), ("true", False), ("ja", False), ("11", False)])
def test_nur_die_eins_schaltet_das_mikrofon_ein(wert, an):
    assert laden({"VIBEMIND_SPRACHE_MIKROFON": wert}).mikrofon is an


@pytest.mark.parametrize("wert, code", [("strg_rechts", 0xA3), ("pause", 0x13), ("f8", 0x77), ("f9", 0x78)])
def test_taste_gut(wert, code):
    e = laden({"VIBEMIND_SPRACHE_TASTE": wert})
    assert (e.taste, e.taste_code) == (wert, code)


def test_taste_schlecht():
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_TASTE"):
        laden({"VIBEMIND_SPRACHE_TASTE": "leertaste"})


@pytest.mark.parametrize("wert, sekunden", [("0", 0.0), ("1.5", 1.5), ("10", 10.0)])
def test_bedenkzeit_gut(wert, sekunden):
    assert laden({"VIBEMIND_SPRACHE_BEDENKZEIT": wert}).bedenkzeit_s == sekunden


@pytest.mark.parametrize("wert", ["-0.1", "10.1", "nan", "inf", "-inf", "1,5", "gleich"])
def test_bedenkzeit_schlecht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_BEDENKZEIT"):
        laden({"VIBEMIND_SPRACHE_BEDENKZEIT": wert})


def test_protokoll_liegt_ohne_angabe_bei_den_daten_des_benutzers(tmp_path):
    daten = {"LOCALAPPDATA": str(tmp_path)}
    ort = tmp_path / "VibeMind" / "desktop-sprache" / "protokoll.jsonl"
    assert laden(daten).protokoll == ort == laden({**daten, "VIBEMIND_SPRACHE_PROTOKOLL": " "}).protokoll
    assert list(tmp_path.iterdir()) == []           # Lesen legt nichts an


def test_protokoll_aus_oder_an_einem_anderen_ort(tmp_path):
    daten = {"LOCALAPPDATA": str(tmp_path / "a")}
    assert laden({**daten, "VIBEMIND_SPRACHE_PROTOKOLL": "aus"}).protokoll is None
    assert laden({**daten, "VIBEMIND_SPRACHE_PROTOKOLL": f" {tmp_path / 'b.jsonl'} "}).protokoll == tmp_path / "b.jsonl"
    assert isinstance(laden({"VIBEMIND_SPRACHE_PROTOKOLL": str(tmp_path / "b.jsonl")}).protokoll, Path)


@pytest.mark.parametrize("umgebung", [{}, {"LOCALAPPDATA": ""}, {"LOCALAPPDATA": " "}])
def test_ohne_ordner_des_benutzers_kein_protokoll(umgebung):
    assert laden(umgebung).protokoll is None


@pytest.mark.parametrize("wert", ["an", "AUS", "geheim.jsonl", "ordner/geheim.jsonl"])
def test_protokoll_schlecht_und_die_meldung_nennt_den_wert_nicht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_PROTOKOLL") as fehler:
        laden({"VIBEMIND_SPRACHE_PROTOKOLL": wert})
    assert "geheim" not in str(fehler.value)


@pytest.mark.parametrize("wert, schnell", [("aus", "aus"), ("trocken", "trocken"), (" an ", "an")])
def test_schnelle_spur(wert, schnell):
    assert laden({"VIBEMIND_SPRACHE_SCHNELL": wert}).schnell == schnell


@pytest.mark.parametrize("wert", ["1", "AN", "ja", "true", "geheim"])
def test_schnelle_spur_schlecht_und_die_meldung_nennt_den_wert_nicht(wert):
    with pytest.raises(EinstellungsFehler) as fehler:
        laden({"VIBEMIND_SPRACHE_SCHNELL": wert})
    assert str(fehler.value) == "VIBEMIND_SPRACHE_SCHNELL: erlaubt sind aus, trocken, an."


def test_schluessel_aus_der_umgebung():
    assert laden({"VIBEMIND_SPRACHE_SCHLUESSEL": f" {SCHLUESSEL}\n"}).schluessel == SCHLUESSEL


@pytest.mark.parametrize("vorsatz, warnungen", [
    (b"", []),
    (b"\xef\xbb\xbf", ["Schlüsseldatei beginnt mit einer Bytereihenfolge-Marke; das Gehirn liest sie mit. "
                       "Datei als UTF-8 ohne BOM speichern."]),
])
def test_schluesseldatei_geht_vor_und_eine_marke_am_anfang_wird_gemeldet(tmp_path, caplog, vorsatz, warnungen):
    """Das Brain liest die Marke als Teil des Schlüssels: Ohne Warnung schlüge jedes Zeichen still fehl."""
    datei = tmp_path / "schluessel"
    datei.write_bytes(vorsatz + SCHLUESSEL.encode() + b"\r\n")
    e = laden({"VIBEMIND_SPRACHE_SCHLUESSEL_FILE": str(datei), "VIBEMIND_SPRACHE_SCHLUESSEL": "u" * 40})
    assert e.schluessel == SCHLUESSEL
    assert [s.getMessage() for s in caplog.records if s.levelno == logging.WARNING] == warnungen


def test_unlesbare_schluesseldatei_heisst_kein_schluessel(tmp_path, caplog):
    """Nie still auf die Umgebung ausweichen: Dort könnte ein vergessener alter Wert stehen."""
    utf16 = tmp_path / "utf16"
    utf16.write_text(SCHLUESSEL, encoding="utf-16")
    for pfad in (tmp_path / "fehlt", tmp_path, utf16, "a\0b"):
        caplog.clear()
        e = laden({"VIBEMIND_SPRACHE_SCHLUESSEL_FILE": str(pfad), "VIBEMIND_SPRACHE_SCHLUESSEL": "u" * 40})
        assert e.schluessel == ""
        assert "VIBEMIND_SPRACHE_SCHLUESSEL_FILE" in caplog.text
        assert "u" * 40 not in caplog.text


@pytest.mark.parametrize("aus_datei, quelle", [
    (False, "VIBEMIND_SPRACHE_SCHLUESSEL "), (True, "VIBEMIND_SPRACHE_SCHLUESSEL_FILE ")])
def test_zu_kurzer_schluessel_zaehlt_nicht_und_nur_seine_quelle_steht_im_log(tmp_path, caplog, aus_datei, quelle):
    kurz = "geheim-und-zu-kurz-31-zeichen-x"
    assert len(kurz) == 31
    datei = tmp_path / "schluessel"
    datei.write_text(kurz, encoding="utf-8")
    umgebung = {"VIBEMIND_SPRACHE_SCHLUESSEL_FILE": str(datei)} if aus_datei else {"VIBEMIND_SPRACHE_SCHLUESSEL": kurz}
    with caplog.at_level(logging.DEBUG):
        assert laden(umgebung).schluessel == ""
    assert [s.levelno for s in caplog.records] == [logging.WARNING]
    assert quelle in caplog.text
    assert kurz not in caplog.text


def test_die_darstellung_zeigt_den_schluessel_nicht():
    e = laden({"VIBEMIND_SPRACHE_SCHLUESSEL": SCHLUESSEL})
    assert e.schluessel == SCHLUESSEL
    assert SCHLUESSEL not in repr(e) and SCHLUESSEL not in str(e)


# --- Erkennen über einen Dienst -------------------------------------------------------------

DIENST_URL = "http://127.0.0.1:8999/v1/sprache-zu-text"
ZUM_DIENST = {"VIBEMIND_SPRACHE_ERKENNUNG": "dienst", "VIBEMIND_SPRACHE_DIENST_URL": DIENST_URL,
              "VIBEMIND_SPRACHE_DIENST_MODELL": "modell-a"}


def test_vorgabe_ist_der_lokale_erkenner_ohne_dienst():
    e = laden({})
    assert (e.erkennung, e.dienst_url, e.dienst_modell, e.dienst_schluessel_datei, e.dienst_frist_s) == (
        "lokal", "", "", None, 3.0)


def test_leere_angaben_zum_dienst_sind_keine_angaben():
    namen = ("ERKENNUNG", "DIENST_URL", "DIENST_MODELL", "DIENST_SCHLUESSEL_FILE", "DIENST_FRIST")
    assert laden({f"VIBEMIND_SPRACHE_{n}": " " for n in namen}) == laden({})


def test_der_schalter_waehlt_den_dienst(tmp_path):
    datei = tmp_path / "schluessel"
    e = laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE": f" {datei} ",
               "VIBEMIND_SPRACHE_DIENST_FRIST": "2.5"})
    assert (e.erkennung, e.dienst_url, e.dienst_modell, e.dienst_schluessel_datei, e.dienst_frist_s) == (
        "dienst", DIENST_URL, "modell-a", datei, 2.5)
    assert list(tmp_path.iterdir()) == []           # gelesen wird die Datei erst beim Satz, und sie darf fehlen


@pytest.mark.parametrize("wert", ["Dienst", "an", "1", "lokal,dienst", "fern"])
def test_erkennung_schlecht_und_die_meldung_nennt_den_wert_nicht(wert):
    with pytest.raises(EinstellungsFehler) as fehler:
        laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_ERKENNUNG": wert})
    assert str(fehler.value) == "VIBEMIND_SPRACHE_ERKENNUNG: erlaubt sind lokal, dienst."


@pytest.mark.parametrize("wert", [
    "https://dienst.example.invalid/v1/sprache-zu-text", "https://dienst.example.invalid:8443/a", "https://203.0.113.1/a",
    "http://127.0.0.1:8999/v1/sprache-zu-text", "http://localhost:1/a", "http://[::1]:65535/a/b_c.d~e-f",
    "http://127.0.0.1/a",
])
def test_dienst_url_gut(wert):
    assert laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_URL": wert}).dienst_url == wert


@pytest.mark.parametrize("wert", [
    "http://dienst.example.invalid/a", "http://192.0.2.7/a", "ftp://dienst.example.invalid/a",
    "https://dienst.example.invalid", "https://dienst.example.invalid:8443", "dienst.example.invalid/a",
    "https://nutzer:geheim@dienst.example.invalid/a", "https://geheim@dienst.example.invalid/a",
    "https://dienst.example.invalid/a?geheim=1", "https://dienst.example.invalid/a#geheim",
    "https://dienst.example.invalid/a/geheim b", "https://dienst.example.invalid/geheim\n/x",
    "https://dienst.example.invalid:0/a", "https://dienst.example.invalid:65536/a", "https://dienst.example.invalid:/a",
    "https://-geheim.example.invalid/a", "https://dienst..invalid/geheim", "http://localhost.geheim.invalid/a",
    "https:///geheim", "HTTPS://dienst.example.invalid/geheim",
])
def test_dienst_url_schlecht_und_die_meldung_nennt_sie_nicht(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_DIENST_URL") as fehler:
        laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_URL": wert})
    assert "geheim" not in str(fehler.value) and "example" not in str(fehler.value)


def test_auch_beim_lokalen_erkenner_wird_eine_angegebene_adresse_geprueft():
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_DIENST_URL"):
        laden({"VIBEMIND_SPRACHE_DIENST_URL": "http://192.0.2.7/a"})
    assert laden({"VIBEMIND_SPRACHE_DIENST_URL": DIENST_URL}).erkennung == "lokal"


@pytest.mark.parametrize("wert", ["modell-a", "a", "Modell_2.5-b", "x" * 64])
def test_dienst_modell_gut(wert):
    assert laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_MODELL": wert}).dienst_modell == wert


@pytest.mark.parametrize("wert", ["-geheim", ".geheim", "geheim modell", "geheim/modell", "geheim?", "x" * 65,
                                  "geheim\nb", "gehéim"])
def test_dienst_modell_schlecht_und_die_meldung_nennt_es_nicht(wert):
    for umgebung in (ZUM_DIENST, {}):           # auch beim lokalen Erkenner, wenn angegeben
        with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_DIENST_MODELL") as fehler:
            laden({**umgebung, "VIBEMIND_SPRACHE_DIENST_MODELL": wert})
        assert "geheim" not in str(fehler.value) and "x" * 65 not in str(fehler.value)


@pytest.mark.parametrize("fehlt, name", [("VIBEMIND_SPRACHE_DIENST_URL", "VIBEMIND_SPRACHE_DIENST_URL"),
                                         ("VIBEMIND_SPRACHE_DIENST_MODELL", "VIBEMIND_SPRACHE_DIENST_MODELL")])
def test_mit_dienst_sind_adresse_und_modell_pflicht(fehlt, name):
    with pytest.raises(EinstellungsFehler, match=name):
        laden({k: w for k, w in ZUM_DIENST.items() if k != fehlt})


@pytest.mark.parametrize("wert", ["geheim.txt", "ordner/geheim.txt", "."])
def test_schluesseldatei_des_dienstes_nur_als_voller_pfad(wert):
    with pytest.raises(EinstellungsFehler, match="VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE") as fehler:
        laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE": wert})
    assert "geheim" not in str(fehler.value)


def test_schluesseldatei_des_dienstes_darf_fehlen(tmp_path):
    assert laden(ZUM_DIENST).dienst_schluessel_datei is None
    fehlt = tmp_path / "fehlt"
    assert laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE": str(fehlt)}).dienst_schluessel_datei == fehlt


def test_die_schluesseldatei_des_dienstes_wird_beim_lesen_nicht_geoeffnet(tmp_path, caplog):
    datei = tmp_path / "schluessel"
    datei.write_text("geheim-" + "s" * 40, encoding="utf-8")
    with caplog.at_level(logging.DEBUG):
        e = laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE": str(datei)})
    assert "geheim" not in repr(e) + str(e) + caplog.text


@pytest.mark.parametrize("wert, sekunden", [("0.5", 0.5), ("3", 3.0), (" 10 ", 10.0)])
def test_frist_des_dienstes_gut(wert, sekunden):
    assert laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_FRIST": wert}).dienst_frist_s == sekunden


@pytest.mark.parametrize("wert", ["0.4", "0", "10.1", "-1", "nan", "inf", "1,5", "lang"])
def test_frist_des_dienstes_schlecht(wert):
    with pytest.raises(EinstellungsFehler) as fehler:
        laden({**ZUM_DIENST, "VIBEMIND_SPRACHE_DIENST_FRIST": wert})
    assert str(fehler.value) == "VIBEMIND_SPRACHE_DIENST_FRIST: erlaubt sind 0.5 bis 10 Sekunden, etwa 3."
