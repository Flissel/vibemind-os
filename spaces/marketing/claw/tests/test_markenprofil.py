"""markenprofil: Marke.md (Kopfteil + Abschnitte) und Logo lesen, schreiben, spiegeln.

Alle Tests arbeiten nur in tmp_path, nie in der echten ~/.rowboat-Ablage.
"""
import base64
import datetime
import io
import os
import pathlib
import subprocess
import sys

import pytest
from PIL import Image

from spaces.marketing.claw import markenprofil as mp

JETZT = datetime.datetime(2026, 10, 7, 14, 5)
WERTE = {"akzent": "#C8102E", "zweitfarbe": "#F4EFE6", "grund": "#FFFFFF", "text": "#222222",
         "schrift_anzeige": "playfair", "schrift_text": "dm-sans"}
ABSCHNITTE = {"Wer wir sind": "Wir bauen Werkzeuge.", "Ton": "Locker, Du-Form."}


def _bild(format_, groesse=(40, 30), modus="RGB", rauschen=False):
    if rauschen:
        img = Image.frombytes(modus, groesse, os.urandom(groesse[0] * groesse[1] * len(modus)))
    else:
        img = Image.new(modus, groesse, (200, 16, 46, 128)[:len(modus)])
    buf = io.BytesIO()
    img.save(buf, format_)
    return buf.getvalue()


PNG = _bild("PNG")
JPG = _bild("JPEG")


def _junction(link, ziel):
    if sys.platform != "win32":
        pytest.skip("Junctions gibt es nur unter Windows")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(ziel)],
                   check=True, capture_output=True)


@pytest.fixture
def wurzel(tmp_path):
    w = tmp_path / "companys"
    w.mkdir()
    return str(w)


def _marke(wurzel, text, ordner="VibeMind"):
    os.makedirs(os.path.join(wurzel, ordner), exist_ok=True)
    with open(os.path.join(wurzel, ordner, "Marke.md"), "w", encoding="utf-8") as f:
        f.write(text)


# --- lesen ----------------------------------------------------------------------

def test_lesen_ohne_ordner_ist_leeres_profil(wurzel):
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert (p.werte, p.abschnitte, p.ordner, p.logo_pfad) == ({}, {}, None, None)


def test_lesen_ohne_marke_md_hat_ordner_aber_nichts(wurzel):
    os.makedirs(os.path.join(wurzel, "VibeMind"))
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.ordner and p.werte == {} and p.abschnitte == {}


def test_lesen_gueltiger_kopfteil_und_abschnitte(wurzel):
    _marke(wurzel, "---\nakzent: #C8102E\nzweitfarbe: #F4EFE6\nschrift_anzeige: playfair\n"
                   "stand: 2026-10-07 14:05 von Felix\n---\n\n# VibeMind\n\n## Wer wir sind\nWir bauen.\n\n"
                   "## Ton\nLocker.\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == {"akzent": "#C8102E", "zweitfarbe": "#F4EFE6", "schrift_anzeige": "playfair",
                       "stand": "2026-10-07 14:05 von Felix"}
    assert p.abschnitte == {"Wer wir sind": "Wir bauen.", "Ton": "Locker."}
    assert p.hinweise == []


def test_lesen_kaputte_farbe_verworfen_rest_gueltig(wurzel):
    _marke(wurzel, "---\nakzent: #12\ngrund: #FFFFFF\n---\n## Ton\nLocker.\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert "akzent" not in p.werte and p.werte["grund"] == "#FFFFFF"
    assert "Marke.md: akzent ungültig" in p.hinweise
    assert p.abschnitte == {"Ton": "Locker."}


def test_lesen_unbekannte_schrift_verworfen(wurzel):
    _marke(wurzel, "---\nschrift_anzeige: comic-sans\nschrift_text: dm-sans\n---\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == {"schrift_text": "dm-sans"}
    assert "Marke.md: schrift_anzeige ungültig" in p.hinweise


def test_lesen_ohne_kopfteil_gilt_nur_der_textteil(wurzel):
    _marke(wurzel, "# VibeMind\n<!-- Hilfe -->\n\n## Wer wir sind\nWir bauen.\n\n## Ton\n<!-- leer -->\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == {} and p.hinweise == []
    assert p.abschnitte == {"Wer wir sind": "Wir bauen."}


def test_lesen_unbekannte_kopfschluessel_und_ungeschlossener_kopf(wurzel):
    _marke(wurzel, "---\nfoo: bar\nakzent: #C8102E\n")  # nie geschlossen: kein Kopfteil
    assert mp.lesen(wurzel, "m1", "VibeMind").werte == {}
    _marke(wurzel, "---\nfoo: bar\nakzent: #C8102E\n---\n")
    assert mp.lesen(wurzel, "m1", "VibeMind").werte == {"akzent": "#C8102E"}


def test_lesen_logo_vorhanden_und_fehlend(wurzel):
    _marke(wurzel, "---\nlogo: logo.png\n---\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.logo_pfad is None and "Marke.md: logo ungültig" in p.hinweise
    with open(os.path.join(wurzel, "VibeMind", "logo.png"), "wb") as f:
        f.write(PNG)
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.logo_pfad == os.path.join(wurzel, "VibeMind", "logo.png") and p.hinweise == []


def test_lesen_logo_name_mit_pfad_ungueltig(wurzel):
    _marke(wurzel, "---\nlogo: ../x.png\n---\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert "logo" not in p.werte and "Marke.md: logo ungültig" in p.hinweise


def test_lesen_wirft_nie(wurzel):
    os.makedirs(os.path.join(wurzel, "VibeMind", "Marke.md"))  # Ordner statt Datei
    assert mp.lesen(wurzel, "m1", "VibeMind").werte == {}
    assert mp.lesen(os.path.join(wurzel, "gibtsnicht"), "m1", "X").ordner is None


def test_lesen_marke_md_als_symlink_wird_nicht_gelesen(wurzel, tmp_path):
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / "Marke.md").write_text("---\nakzent: #000000\n---\n", encoding="utf-8")
    os.makedirs(os.path.join(wurzel, "VibeMind"))
    try:
        os.symlink(fremd / "Marke.md", os.path.join(wurzel, "VibeMind", "Marke.md"))
    except OSError:
        pytest.skip("Symlinks nicht erlaubt")
    assert mp.lesen(wurzel, "m1", "VibeMind").werte == {}


# --- schreiben ------------------------------------------------------------------

def test_schreiben_legt_ordner_an_und_rundlauf(wurzel):
    pfad = mp.schreiben(wurzel, "m1", "VibeMind", WERTE, ABSCHNITTE, (PNG, "image/png"), "Felix", JETZT)
    assert pfad == os.path.join(wurzel, "VibeMind", "Marke.md")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == dict(WERTE, logo="logo.png", stand="2026-10-07 14:05 von Felix")
    assert p.abschnitte == ABSCHNITTE and p.hinweise == []
    assert open(p.logo_pfad, "rb").read() == PNG


def test_schreiben_bisherige_marke_kommt_in_den_verlauf(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, ABSCHNITTE, None, "Felix", JETZT)
    alt = open(os.path.join(wurzel, "VibeMind", "Marke.md"), encoding="utf-8").read()
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, akzent="#000000"), ABSCHNITTE, None, "Felix", JETZT)
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, akzent="#111111"), ABSCHNITTE, None, "Felix", JETZT)
    verlauf = os.path.join(wurzel, "VibeMind", "Marke-Verlauf")
    assert sorted(os.listdir(verlauf)) == ["2026-10-07-1405-2.md", "2026-10-07-1405.md"]
    assert open(os.path.join(verlauf, "2026-10-07-1405.md"), encoding="utf-8").read() == alt
    assert mp.lesen(wurzel, "m1", "VibeMind").werte["akzent"] == "#111111"
    assert not [n for n in os.listdir(os.path.join(wurzel, "VibeMind")) if ".tmp" in n]


def test_schreiben_erstes_mal_kein_verlauf(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, None, "Felix", JETZT)
    assert not os.path.exists(os.path.join(wurzel, "VibeMind", "Marke-Verlauf"))


def test_schreiben_ersetzt_altes_logo(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (PNG, "image/png"), "F", JETZT)
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (JPG, "image/jpeg"), "F", JETZT)
    ordner = os.path.join(wurzel, "VibeMind")
    assert os.path.exists(os.path.join(ordner, "logo.jpg"))
    assert not os.path.exists(os.path.join(ordner, "logo.png"))
    assert mp.lesen(wurzel, "m1", "VibeMind").werte["logo"] == "logo.jpg"


def test_schreiben_ohne_neues_logo_behaelt_vorhandenes(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (JPG, "image/jpeg"), "F", JETZT)
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, logo="logo.jpg"), {}, None, "F", JETZT)
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.logo_pfad and p.logo_pfad.endswith("logo.jpg")


def test_schreiben_nutzt_vorhandenen_ordner_per_id_oder_name(wurzel):
    os.makedirs(os.path.join(wurzel, "vibemind"))
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, None, "F", JETZT)
    assert os.listdir(wurzel) == ["vibemind"]


def test_schreiben_firmenordner_als_junction_ist_fehler(wurzel, tmp_path):
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    _junction(os.path.join(wurzel, "VibeMind"), fremd)
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", WERTE, ABSCHNITTE, None, "F", JETZT)
    assert os.listdir(fremd) == []


def test_schreiben_verlauf_als_junction_ist_fehler(wurzel, tmp_path):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, None, "F", JETZT)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    _junction(os.path.join(wurzel, "VibeMind", "Marke-Verlauf"), fremd)
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, None, "F", JETZT)
    assert os.listdir(fremd) == []


def test_schreiben_logo_zu_gross_oder_kein_bild(wurzel):
    gross = PNG + b"\0" * (2 * 1024 * 1024)
    for logo in ((gross, "image/png"), (b"GIF89a....", "image/gif"), (b"", "image/png")):
        with pytest.raises(mp.MarkenFehler):
            mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, logo, "F", JETZT)
    assert not os.path.exists(os.path.join(wurzel, "VibeMind", "Marke.md"))


def test_schreiben_ungueltiger_wert_ist_fehler(wurzel):
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", {"akzent": "rot"}, {}, None, "F", JETZT)
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", {"schrift_text": "comic-sans"}, {}, None, "F", JETZT)


def test_schreiben_name_darf_kein_pfad_sein(wurzel):
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "../x", WERTE, {}, None, "F", JETZT)


# --- text / fuer_prompt ---------------------------------------------------------

def test_text_hat_kopfteil_und_abschnitte():
    t = mp.text({"akzent": "#C8102E"}, {"Ton": "Locker."})
    assert t.startswith("---\nakzent: #C8102E\n---\n") and "## Ton\nLocker." in t


def test_fuer_prompt_nennt_farben_schriften_und_abschnitte(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, ABSCHNITTE, (PNG, "image/png"), "F", JETZT)
    s = mp.fuer_prompt(mp.lesen(wurzel, "m1", "VibeMind"))
    assert "Akzentfarbe #C8102E" in s and "Zweitfarbe #F4EFE6" in s
    assert "Playfair Display" in s and "DM Sans" in s
    assert "## Wer wir sind\nWir bauen Werkzeuge." in s


# --- gestalt --------------------------------------------------------------------

def test_gestalt_schluessel_und_werte():
    g = mp.gestalt(WERTE, PNG, "image/png")
    assert g["akzent"] == "#C8102E" and g["flaeche"] == "#F4EFE6"
    assert g["schriften"] == {"anzeige": "playfair", "text": "dm-sans"}
    assert g["logo"].startswith("data:image/")
    assert set(g) == {"akzent", "flaeche", "logo", "logo_dunkel", "schriften"} and g["logo_dunkel"] is None


def test_gestalt_laesst_ungueltiges_weg():
    assert mp.gestalt({"akzent": "#12", "schrift_anzeige": "x"}, None, None) == {}
    assert mp.gestalt({"akzent": "#C8102E"}, b"kein bild", "image/png") == {"akzent": "#C8102E"}
    assert mp.gestalt({"schrift_text": "dm-sans"}, None, None) == {}      # I2: nur als Paar


def _daten(url):
    kopf, _, b64 = url.partition(",")
    return kopf, base64.b64decode(b64)


def test_gestalt_logo_wird_verkleinert_png_behaelt_alpha():
    gross = _bild("PNG", (640, 640), "RGBA", rauschen=True)
    assert 600 * 1024 < len(gross) <= 2 * 1024 * 1024
    url = mp.gestalt({}, gross, "image/png")["logo"]
    kopf, roh = _daten(url)
    assert kopf == "data:image/png;base64" and len(url) <= 140 * 1024
    img = Image.open(io.BytesIO(roh))
    assert max(img.size) <= 600 and img.mode == "RGBA"


def test_gestalt_jpeg_bleibt_jpeg_und_klein():
    gross = _bild("JPEG", (1000, 800), "RGB", rauschen=True)
    assert 140 * 1024 < len(gross) <= 2 * 1024 * 1024
    url = mp.gestalt({}, gross, "image/jpeg")["logo"]
    kopf, roh = _daten(url)
    assert kopf == "data:image/jpeg;base64" and len(url) <= 140 * 1024
    assert max(Image.open(io.BytesIO(roh)).size) <= 600


def test_gestalt_png_ohne_alpha_wird_jpeg():
    url = mp.gestalt({}, _bild("PNG", (100, 100), "RGB"), "image/png")["logo"]
    assert url.startswith("data:image/jpeg;base64,")


def test_gestalt_kleines_logo_wird_nicht_vergroessert():
    _, roh = _daten(mp.gestalt({}, PNG, "image/png")["logo"])
    assert Image.open(io.BytesIO(roh)).size[0] <= 40


# --- Fix-Runde 1 ----------------------------------------------------------------

def test_schreiben_fehlschlag_laesst_profil_unveraendert(wurzel, tmp_path):
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (PNG, "image/png"), "F", JETZT)
    ordner = os.path.join(wurzel, "VibeMind")
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    _junction(os.path.join(ordner, "Marke-Verlauf"), fremd)
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (JPG, "image/jpeg"), "F", JETZT)
    assert os.path.exists(os.path.join(ordner, "logo.png"))
    assert not os.path.exists(os.path.join(ordner, "logo.jpg"))
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.hinweise == [] and p.werte["logo"] == "logo.png"
    assert not [n for n in os.listdir(ordner) if n.startswith(".tmp-")]


def test_schreiben_signatur_aber_nicht_dekodierbar(wurzel):
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", WERTE, {}, (b"\x89PNG\r\n\x1a\nmuell", "image/png"), "F", JETZT)


def test_gestalt_ueber_pixelgrenze_ohne_logo():
    buf = io.BytesIO()
    Image.new("1", (7000, 7000)).save(buf, "PNG")  # 49 MP, winzige Datei
    assert "logo" not in mp.gestalt({"akzent": "#C8102E"}, buf.getvalue(), "image/png")
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben("x", "m", "N", {}, {}, (buf.getvalue(), "image/png"), "F", JETZT)


def test_schreiben_firmenordner_als_symlink_ist_fehler(wurzel, tmp_path):
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    try:
        os.symlink(fremd, os.path.join(wurzel, "VibeMind"), target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks nicht erlaubt")
    with pytest.raises(mp.MarkenFehler):
        mp.schreiben(wurzel, "m1", "VibeMind", WERTE, ABSCHNITTE, None, "F", JETZT)
    assert os.listdir(fremd) == []


def test_ueberschrift_im_abschnittstext_ueberlebt_rundlauf(wurzel):
    abschnitte = {"Ton": "Vorher\n## Falsche Ueberschrift\n# Titel\nNachher"}
    mp.schreiben(wurzel, "m1", "VibeMind", WERTE, abschnitte, None, "F", JETZT)
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert list(p.abschnitte) == ["Ton"]
    assert p.abschnitte["Ton"] == "Vorher\n ## Falsche Ueberschrift\n # Titel\nNachher"


def test_i2_schriften_nur_als_vollstaendiges_paar():
    """Ein kaputter Schriftwert darf den ganzen Spiegel nicht blockieren: ohne Paar keine schriften,
    die uebrigen gueltigen Werte bleiben."""
    g = mp.gestalt({"akzent": "#C8102E", "zweitfarbe": "#3b2f2f", "schrift_anzeige": "playfair",
                    "schrift_text": "comic"}, None, None)
    assert g == {"akzent": "#C8102E", "flaeche": "#3b2f2f"}
    assert mp.gestalt({"schrift_anzeige": "playfair", "schrift_text": "manrope"}, None, None) == \
        {"schriften": {"anzeige": "playfair", "text": "manrope"}}


PNG_ALPHA = _bild("PNG", modus="RGBA")


@pytest.mark.parametrize("wert,gueltig", [
    ("https://radhaus.example/", True), ("https://radhaus.example/ueber-uns?x=1", True),
    ("http://radhaus.example/", False), ("https://anna:geheim@radhaus.example/", False),
    ("https://", False), ("https://radhaus.example/ mit leer", False), ("https://" + "a" * 300 + ".de", False),
    (None, False), ("", False)])
def test_webseite_gueltig(wert, gueltig):
    assert mp.webseite_gueltig(wert) is gueltig


def test_logo_dunkel_und_webseite_hin_und_zurueck(wurzel):
    werte = {**WERTE, "webseite": "https://radhaus.example/"}
    pfad = mp.schreiben(str(wurzel), "radhaus", "Radhaus", werte, ABSCHNITTE, (PNG, "image/png"), "Anna", JETZT,
                        logo_dunkel=(PNG_ALPHA, "image/png"))
    text = open(pfad, encoding="utf-8").read()
    kopf = text.split("---")[1]
    assert kopf.index("logo: logo.png") < kopf.index("logo_dunkel: logo-dunkel.png") < kopf.index("webseite: https://radhaus.example/")
    p = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert p.werte["logo_dunkel"] == "logo-dunkel.png" and p.logo_dunkel_pfad.endswith("logo-dunkel.png")
    assert p.werte["webseite"] == "https://radhaus.example/" and p.hinweise == []
    prompt = mp.fuer_prompt(p)
    assert "- Logo für dunkle Flächen: vorhanden" in prompt and "- Webseite: https://radhaus.example/" in prompt


def test_neues_logo_ohne_dunkle_fassung_entfernt_die_alte_kopfzeile(wurzel):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", WERTE, ABSCHNITTE, (PNG, "image/png"), "Anna", JETZT,
                 logo_dunkel=(PNG_ALPHA, "image/png"))
    alt = mp.lesen(str(wurzel), "radhaus", "Radhaus").werte
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", {k: v for k, v in alt.items() if k != "stand"}, ABSCHNITTE,
                 (JPG, "image/jpeg"), "Anna", JETZT)
    p = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert "logo_dunkel" not in p.werte and p.logo_dunkel_pfad is None and p.werte["logo"] == "logo.jpg"


def test_ohne_neues_logo_bleibt_die_dunkle_fassung(wurzel):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", WERTE, ABSCHNITTE, (PNG, "image/png"), "Anna", JETZT,
                 logo_dunkel=(PNG_ALPHA, "image/png"))
    alt = mp.lesen(str(wurzel), "radhaus", "Radhaus").werte
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", {k: v for k, v in alt.items() if k != "stand"}, ABSCHNITTE,
                 None, "Anna", JETZT)
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["logo_dunkel"] == "logo-dunkel.png"


@pytest.mark.parametrize("zeile", ["webseite: http://radhaus.example/", "webseite: https://a:b@radhaus.example/",
                                   "logo_dunkel: ../geheim.png"])
def test_ungueltige_neue_kopfwerte_werden_hinweis(wurzel, zeile):
    ordner = pathlib.Path(wurzel) / "Radhaus"
    ordner.mkdir()
    (ordner / "Marke.md").write_text(f"---\nakzent: #C8102E\n{zeile}\n---\n## Ton\nLocker\n", encoding="utf-8")
    p = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    schluessel = zeile.split(":", 1)[0]
    assert f"Marke.md: {schluessel} ungültig" in p.hinweise and schluessel not in p.werte


def test_dunkles_logo_kaputt_schreibt_nichts(wurzel):
    with pytest.raises(mp.MarkenFehler, match="dunkle Logo"):
        mp.schreiben(str(wurzel), "radhaus", "Radhaus", WERTE, ABSCHNITTE, (PNG, "image/png"), "Anna", JETZT,
                     logo_dunkel=(b"kein bild", "image/png"))
    assert not (pathlib.Path(wurzel) / "Radhaus" / "Marke.md").exists()


def test_gestalt_mit_logo_dunkel():
    g = mp.gestalt(WERTE, PNG, None, PNG_ALPHA)
    assert g["logo"].startswith("data:image/") and g["logo_dunkel"].startswith("data:image/png;base64,")
    gross = _bild("PNG", groesse=(640, 640), modus="RGBA", rauschen=True)
    g = mp.gestalt(WERTE, PNG, None, gross)
    roh = base64.b64decode(g["logo_dunkel"].split(",", 1)[1])
    assert len(g["logo_dunkel"]) <= mp.SPIEGEL_MAX_CHARS and max(Image.open(io.BytesIO(roh)).size) <= 600
    assert mp.gestalt(WERTE, PNG, None)["logo_dunkel"] is None          # neues Logo ohne dunkle Fassung
    assert "logo_dunkel" not in mp.gestalt(WERTE, None, None, PNG_ALPHA)  # ohne Logo keine dunkle Fassung


def test_reihenfolge_vierzehn_abschnitte():
    assert mp.ABSCHNITT_REIHENFOLGE == ("Kurz gesagt", "Wer wir sind", "Menschen", "Zielgruppe", "Ton", "Wörter", "Angebote", "Abgrenzung", "Do & Don'ts", "Fakten und Zahlen", "Bildstil", "Kanäle", "Kontakt und Impressum", "Stimme")


def test_altes_profil_behaelt_unbekannte_abschnitte():
    alt = "\n\n".join(["# Firma", "## Bildstil\nWarm.", "## Fakten und Zahlen\n20 Jahre.", "## Do & Don'ts\nNie Spam.",
                       "## Angebote\nRäder.", "## Ton\nLocker.", "## Zielgruppe\nFamilien.",
                       "## Wer wir sind\nWerkstatt.", "## Notizen\nMerke dir das."])
    p = mp.aus_text(alt)
    neu = mp.text({}, p.abschnitte)
    kopfe = [z[3:] for z in neu.split("\n") if z.startswith("## ")]
    assert kopfe == ["Wer wir sind", "Zielgruppe", "Ton", "Angebote", "Do & Don'ts", "Fakten und Zahlen",
                     "Bildstil", "Notizen"]
    assert "Merke dir das." in neu


# --- Markenstimme (Reels Stufe 1, E2) ----------------------------------------------

def test_stimme_im_kopf_gelesen_und_geschrieben(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, stimme="eigene-a"), ABSCHNITTE, None, "Felix", JETZT)
    datei = os.path.join(wurzel, "VibeMind", "Marke.md")
    kopf = open(datei, encoding="utf-8").read().split("---")[1].splitlines()
    assert kopf.index("stimme: eigene-a") == kopf.index("schrift_text: dm-sans") + 1       # nach schrift_text
    assert mp.lesen(wurzel, "m1", "VibeMind").werte["stimme"] == "eigene-a"
    # leer = entfernen: die Zeile verschwindet
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, stimme=""), ABSCHNITTE, None, "Felix", JETZT)
    assert "stimme" not in mp.lesen(wurzel, "m1", "VibeMind").werte
    assert "stimme" not in open(datei, encoding="utf-8").read()
    # schreiben ist streng
    with pytest.raises(mp.MarkenFehler, match="stimme"):
        mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, stimme="Böse Stimme!"), ABSCHNITTE, None, "Felix", JETZT)


def test_ungueltige_stimme_wird_mit_hinweis_verworfen(wurzel):
    ordner = os.path.join(wurzel, "VibeMind")
    os.makedirs(ordner)
    with open(os.path.join(ordner, "Marke.md"), "w", encoding="utf-8") as f:
        f.write("---\nakzent: #C8102E\nstimme: ../geheim\n---\n## Ton\nLocker.\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert "stimme" not in p.werte and p.werte["akzent"] == "#C8102E"
    assert "Marke.md: stimme ungültig" in p.hinweise


def test_stimme_steht_im_prompt_nicht_in_der_gestalt():
    p = mp.aus_text("---\nstimme: eigene-b\n---\n")
    assert "eigene-b" in mp.fuer_prompt(p)
    assert "stimme" not in mp.gestalt(dict(WERTE, stimme="eigene-b"), None, None)


# --- Video-Vorgaben (Konzept-Steuerung Stufe 1) -------------------------------------

VIDEO_ZEILEN = ["video_buendel: fortbildung", "video_vorwissen: laie", "video_ziel: neugier", "video_ton: locker",
                "video_anrede: du", "video_humor: leicht", "video_spannung: mittel",
                "video_erzaehlform: frage_antwort", "video_belege: unterlagen"]


def test_video_werte_werden_gelesen_und_ungueltige_verworfen(wurzel):
    _marke(wurzel, "---\nakzent: #C8102E\nvideo_buendel: fortbildung\nvideo_ton: locker\n---\n## Ton\nLocker.\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == {"akzent": "#C8102E", "video_buendel": "fortbildung", "video_ton": "locker"}
    assert p.hinweise == []
    _marke(wurzel, "---\nakzent: #C8102E\nvideo_buendel: fortbildung\nvideo_ton: lustig\nvideo_anrede: du\n---\n")
    p = mp.lesen(wurzel, "m1", "VibeMind")
    assert p.werte == {"akzent": "#C8102E", "video_buendel": "fortbildung", "video_anrede": "du"}
    assert p.hinweise == ["Marke.md: video_ton ungültig"]


def test_video_werte_schreiben_reihenfolge_erhalten_und_entfernen(wurzel):
    video = dict(z.split(": ") for z in reversed(VIDEO_ZEILEN))
    werte = dict(WERTE, webseite="https://muster.example/", **video)
    mp.schreiben(wurzel, "m1", "VibeMind", werte, ABSCHNITTE, None, "Betreiber", JETZT)
    datei = os.path.join(wurzel, "VibeMind", "Marke.md")
    with open(datei, encoding="utf-8") as f:
        kopf = f.read().split("---")[1].strip().splitlines()
    assert kopf[-11:-1] == ["webseite: https://muster.example/", *VIDEO_ZEILEN] and kopf[-1].startswith("stand: ")
    gelesen = mp.lesen(wurzel, "m1", "VibeMind").werte
    assert {k: gelesen[k] for k in video} == video
    mp.schreiben(wurzel, "m1", "VibeMind", dict(gelesen, video_ton=""), ABSCHNITTE, None, "Betreiber", JETZT)
    with open(datei, encoding="utf-8") as f:
        text = f.read()
    assert "video_ton" not in text and "video_anrede: du" in text


@pytest.mark.parametrize("schluessel, wert", [("video_ton", "lustig"), ("video_buendel", "gibt_es_nicht"),
                                              ("video_anrede", 5)])
def test_video_wert_ungueltig_wird_nicht_geschrieben(wurzel, schluessel, wert):
    with pytest.raises(mp.MarkenFehler, match=schluessel):
        mp.schreiben(wurzel, "m1", "VibeMind", {**WERTE, schluessel: wert}, ABSCHNITTE, None, "Betreiber", JETZT)
    assert not os.path.exists(os.path.join(wurzel, "VibeMind"))


def test_marke_ohne_video_werte_wird_byte_gleich_geschrieben(wurzel):
    mp.schreiben(wurzel, "m1", "VibeMind", dict(WERTE, webseite="https://muster.example/"), ABSCHNITTE, None, "Betreiber",
                 JETZT)
    with open(os.path.join(wurzel, "VibeMind", "Marke.md"), "rb") as f:
        assert f.read().decode("utf-8") == (
            "---\nakzent: #C8102E\nzweitfarbe: #F4EFE6\ngrund: #FFFFFF\ntext: #222222\nschrift_anzeige: playfair\n"
            "schrift_text: dm-sans\nwebseite: https://muster.example/\nstand: 2026-10-07 14:05 von Betreiber\n---\n\n"
            "## Wer wir sind\nWir bauen Werkzeuge.\n\n## Ton\nLocker, Du-Form.\n")


def test_video_werte_stehen_nie_im_prompt_und_nicht_in_der_gestalt():
    kopf = "---\nakzent: #C8102E\n"
    ohne = mp.aus_text(kopf + "---\n## Ton\nLocker.\n")
    mit = mp.aus_text(kopf + "\n".join(VIDEO_ZEILEN) + "\n---\n## Ton\nLocker.\n")
    assert len(mit.werte) == 10 and mp.fuer_prompt(mit) == mp.fuer_prompt(ohne)
    assert mp.gestalt(mit.werte, None, None) == mp.gestalt(ohne.werte, None, None)
