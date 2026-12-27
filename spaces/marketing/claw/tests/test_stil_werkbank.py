import json
import re

import pytest

from spaces.marketing.claw import stil_werkbank, stilprofil

M = "probe-marke"


def _ablage(tmp_path, monkeypatch, teile=None, roh: bytes | None = None):
    ordner = tmp_path / M
    ordner.mkdir(parents=True, exist_ok=True)
    daten = roh if roh is not None else json.dumps({"fassung": 1, "teile": teile or {}}).encode("utf-8")
    (ordner / stilprofil.DATEI).write_bytes(daten)
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))


def _teil(grund="", beschreibung="", saetze=(), hooks=(), fakten=()):
    return {"folien": {"grund_art": grund} if grund else {},
            "ton": {"beschreibung": beschreibung, "saetze": list(saetze)},
            "hooks": list(hooks), "fakten": list(fakten)}


# --- ohne Profil ----------------------------------------------------------------------------------------------

def test_ohne_ablage_leer(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV, raising=False)
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_ohne_profil_leer(tmp_path, monkeypatch):
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_kaputtes_json_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, roh=b"{kaputt")
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_leere_teile_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil()})
    assert stil_werkbank.schreibvorgabe(M) == ""


def test_lesefehler_wirft_nicht(monkeypatch):
    monkeypatch.setenv(stilprofil.ENV, "x")
    monkeypatch.setattr(stilprofil, "lesen", lambda *a: (_ for _ in ()).throw(RuntimeError("kaputt")))
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


# --- Ton und Hooks --------------------------------------------------------------------------------------------

def test_schreibvorgabe_mit_ton_und_hooks(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(
        beschreibung="Nahbar und direkt, duzt die Leser.",
        saetze=["Wir packen das gemeinsam an, Schritt für Schritt.", "Bei uns zählt jeder Handgriff im Alltag."],
        hooks=["Was wäre, wenn dein Montag ganz anders beginnt?"])})
    text = stil_werkbank.schreibvorgabe(M)
    assert text.startswith("## Ton der Firma (aus ihren Unterlagen)")
    assert "Nahbar und direkt" in text
    assert "Wir packen das gemeinsam an" in text
    assert "Was wäre, wenn dein Montag" in text
    assert "keine Belege" in text and "nichts daraus erfinden" in text


def test_schreibvorgabe_begrenzt(tmp_path, monkeypatch):
    saetze = [f"Das ist Beispielsatz Nummer {i} aus der Unterlage." for i in range(10)]
    hooks = [f"Hook Nummer {i}: wusstest du das schon?" for i in range(10)]
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(saetze=saetze[:5], hooks=hooks[:5]),
                                    "unt-b.pdf": _teil(saetze=saetze[5:], hooks=hooks[5:])})
    text = stil_werkbank.schreibvorgabe(M)
    assert sum(f"Beispielsatz Nummer {i} " in text for i in range(10)) == stil_werkbank.BEISPIELE_MAX
    assert sum(f"Hook Nummer {i}:" in text for i in range(10)) == stil_werkbank.HOOKS_MAX
    assert len(text) <= stil_werkbank.ABSCHNITT_MAX


def test_schreibvorgabe_zeichengrenze(tmp_path, monkeypatch):
    lang = "wort " * 60
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(beschreibung="kurz und klar",
                                                       saetze=[lang + str(i) for i in range(6)],
                                                       hooks=[lang + "h" + str(i) for i in range(5)])})
    text = stil_werkbank.schreibvorgabe(M)
    assert 0 < len(text) <= stil_werkbank.ABSCHNITT_MAX
    assert "kurz und klar" in text


# --- Grund ----------------------------------------------------------------------------------------------------

def test_grund_art_letzte_unterlage_mit_angabe(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(grund="dunkel"), "unt-b.pdf": _teil(grund="hell"),
                                    "unt-c.pdf": _teil()})
    assert stil_werkbank.grund_art(M) == "hell"


def test_grund_art_ungueltig_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": {"folien": {"grund_art": "bunt"}}})
    assert stil_werkbank.grund_art(M) == ""


@pytest.mark.parametrize("mandant", ["", "../weg", "Gross"])
def test_ungueltiger_mandant_leer(tmp_path, monkeypatch, mandant):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(grund="hell", hooks=["Ein Hook mit genug Wörtern drin."])})
    assert stil_werkbank.schreibvorgabe(mandant) == ""
    assert stil_werkbank.grund_art(mandant) == ""


# --- Folien: heller Grund -------------------------------------------------------------------------------------

from spaces.marketing.claw import video_slides  # noqa: E402
from spaces.marketing.claw.tests.slide_hilfen import szene  # noqa: E402
from spaces.marketing.claw.video_slides import Schritt, komposition  # noqa: E402

PLAN = [Schritt("titel", {"zeile": "Titel", "unterzeile": "Unter"}, 0.0, 3.0, [])]
ERKLAER = {"firma": "Probe", "titel": "Titel", "stufe": "Start", "stufe_nr": 1, "stufen": 3, "figur": "",
           "figur_name": "", "figur_gross": False}


def _var(html, name):
    return re.search(rf"--{name}: ([^;]+);", html).group(1)


@pytest.mark.parametrize("grund", ["dunkel", ""])
def test_dunkel_oder_leer_byte_gleich(grund):
    heute = komposition(szene(), PLAN, {"akzent": "#E8A33D"}, "ton.wav", 3.0)
    assert komposition(szene(), PLAN, {"akzent": "#E8A33D", "grund_art": grund}, "ton.wav", 3.0) == heute
    assert video_slides.HELL_CSS not in heute


@pytest.mark.parametrize("akzent", ["#E8A33D", "#FFE600", "#4C8DFF", "#0D1117", "#FFFFFF"])
def test_hell_palette_lesbar(akzent):
    html = komposition(szene(), PLAN, {"akzent": akzent, "grund_art": "hell"}, "ton.wav", 3.0)
    grund = video_slides._farbe(_var(html, "grund"))
    assert _var(html, "grund") == video_slides.HELL_GRUND
    assert _var(html, "text") == video_slides.HELL_TEXT
    assert video_slides._kontrast(video_slides._farbe(_var(html, "text")), grund) >= 4.5
    assert video_slides._kontrast(video_slides._farbe(_var(html, "akzent-text")), grund) >= 4.5
    assert video_slides._kontrast(video_slides._farbe(_var(html, "auf-akzent")),
                                  video_slides._farbe(_var(html, "akzent"))) >= 3.0
    assert "rgba(0,0,0,.12)" in html and "rgba(255,255,255,.12)" not in _var(html, "linie")


def test_hell_logo_auf_plakette_folie_und_kopfzeile(tmp_path):
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG")
    marke = {"logo": str(logo), "grund_art": "hell"}
    folie = komposition(szene(), PLAN, marke, "ton.wav", 3.0)
    rahmen = komposition(szene(), PLAN, marke, "ton.wav", 3.0, erklaer=ERKLAER)
    for html in (folie, rahmen):
        assert video_slides.HELL_CSS in html
        assert '<img class="logo" src="logo.png"' in html
    assert ".erklaer .kopfzeile .logo { background: #14181F" in video_slides.HELL_CSS
    assert ".logo, " in video_slides.HELL_CSS
    dunkel = komposition(szene(), PLAN, {"logo": str(logo)}, "ton.wav", 3.0, erklaer=ERKLAER)
    assert video_slides.HELL_CSS not in dunkel and "#14181F" not in dunkel


def test_marke_fuer_nimmt_grund_aus_dem_stilprofil(tmp_path, monkeypatch):
    stil = tmp_path / "stil"
    stil.mkdir()
    _ablage(stil, monkeypatch, {"unt-a.pdf": _teil(grund="hell")})
    m = video_slides.marke_fuer(M, wurzel=str(tmp_path / "leer"))
    assert m["grund_art"] == "hell"
    monkeypatch.delenv(stilprofil.ENV)
    assert "grund_art" not in video_slides.marke_fuer(M, wurzel=str(tmp_path / "leer"))

# --- Fakten als Quelle ----------------------------------------------------------------------------------------

from spaces.marketing.claw import video_kontext, video_texte  # noqa: E402

FAKT = {"aussage": "Die Firma betreut 240 Kunden in der Region.",
        "zitat": "Heute betreuen wir 240 Kunden in der ganzen Region."}


def test_fakten_dokument(tmp_path, monkeypatch):
    fakten = [FAKT] + [{"aussage": f"Aussage {i}", "zitat": f"Zitat Nummer {i} aus dem Prospekt"} for i in range(30)]
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(fakten=fakten[:10]), "unt-b.pdf": _teil(fakten=fakten[10:])})
    d = stil_werkbank.fakten_dokument(M)
    assert isinstance(d, video_kontext.Dokument)
    assert d.name == "Unterlagen der Firma (Auszug)" and d.herkunft == "stil"
    zeilen = d.text.split("\n")
    assert len(zeilen) == stil_werkbank.FAKTEN_MAX
    assert zeilen[0] == "- Die Firma betreut 240 Kunden in der Region. (wörtlich: „Heute betreuen wir 240 Kunden in der ganzen Region.“)"


def test_fakten_dokument_leer(tmp_path, monkeypatch):
    monkeypatch.delenv(stilprofil.ENV, raising=False)
    assert stil_werkbank.fakten_dokument(M) is None
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(fakten=[{"aussage": "", "zitat": "x"}, "kaputt"])})
    assert stil_werkbank.fakten_dokument(M) is None


def test_holen_haengt_fakten_hinter_marke_und_pruefung_findet_zahl(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(fakten=[FAKT])})
    marke = video_kontext.Dokument("Marke.md", "Wir sind die Probe.", "marke")
    monkeypatch.setattr(video_kontext, "_marke", lambda m, h: [marke])
    k = video_kontext.holen(M, "Kunden", quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    assert [d.name for d in k.dokumente][:2] == ["Marke.md", stil_werkbank.FAKTEN_NAME]
    szene = {"sprechtext": "Wir betreuen 240 Kunden.", "belege": [{"quelle": stil_werkbank.FAKTEN_NAME,
                                                                  "aussage": "Die Firma betreut 240 Kunden."}]}
    fehler = video_texte.szene_pruefen(szene, "Auftrag", k)
    assert not any("240" in f or "nicht geholt" in f for f in fehler), fehler
    # Budget: das Fakten-Dokument zaehlt mit, wie Marke.md
    klein = video_kontext.holen(M, "Kunden", budget=len(marke.text) + len(k.dokumente[1].text),
                                quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    assert [d.name for d in klein.dokumente] == ["Marke.md", stil_werkbank.FAKTEN_NAME]


def test_holen_ohne_stilprofil_wie_vorher(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV, raising=False)
    monkeypatch.setattr(video_kontext, "_marke", lambda m, h: [video_kontext.Dokument("Marke.md", "x", "marke")])
    k = video_kontext.holen(M, "Kunden", quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    assert [d.name for d in k.dokumente] == ["Marke.md"]

# --- Nachtrag 15.12.: Anrede, hat_profil, Fakten der Erklaer-Marke ------------------------------------------------

def test_schreibvorgabe_nennt_die_anrede_aus_auftrag_und_konzept(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(saetze=["Du schaffst das."])})
    assert ("Die Anrede (du oder Sie) richtet sich nach Auftrag und Konzept, nicht nach diesen Beispielen."
            in stil_werkbank.schreibvorgabe(M))


def test_hat_profil(tmp_path, monkeypatch):
    monkeypatch.delenv(stilprofil.ENV, raising=False)
    assert stil_werkbank.hat_profil(M) is False
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(grund="hell")})
    assert stil_werkbank.hat_profil(M) is True
    assert stil_werkbank.hat_profil("andere-marke") is False
    assert stil_werkbank.hat_profil("") is False


def test_holen_nimmt_fakten_des_stil_mandanten(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(fakten=[{"aussage": "Die Firma hat 40 Leute.",
                                                                "zitat": "40 Mitarbeitende"}])})
    leer = dict(quellen=lambda: {"ok": False}, dokumente=lambda *a: {})
    k = video_kontext.holen("werk-mandant", "Kunden", stil_mandant=M, **leer)
    assert stil_werkbank.FAKTEN_NAME in [d.name for d in k.dokumente]
    ohne = video_kontext.holen("werk-mandant", "Kunden", **leer)
    assert stil_werkbank.FAKTEN_NAME not in [d.name for d in ohne.dokumente]


# --- mit Video-Steuerung (27.12.) -----------------------------------------------------------------------------------

from spaces.marketing.claw.video_steuerung import GRUNDSATZ, WERTE  # noqa: E402

ANREDE_SATZ = "Die Anrede (du oder Sie) richtet sich nach Auftrag und Konzept"
VORRANG_SATZ = "Ton und Anrede der Video-Vorgaben gelten vor dieser Beschreibung und diesen Beispielen."


@pytest.mark.parametrize("ziel", WERTE["ziel"])
def test_mit_steuerung_gelten_die_video_vorgaben_vor_den_beispielen(tmp_path, monkeypatch, ziel):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(beschreibung="Nahbar.", saetze=["Du schaffst das."],
                                                       hooks=["Was wäre, wenn?"])})
    ohne = stil_werkbank.schreibvorgabe(M)
    assert stil_werkbank.schreibvorgabe(M, None) == ohne
    assert ANREDE_SATZ in ohne and VORRANG_SATZ not in ohne and "Was wäre, wenn?" in ohne
    mit = stil_werkbank.schreibvorgabe(M, {**GRUNDSATZ, "ziel": ziel})
    assert mit.startswith("## Ton der Firma (aus ihren Unterlagen)") and "keine Belege" in mit
    assert VORRANG_SATZ in mit and ANREDE_SATZ not in mit
    assert "Nahbar." in mit and "Du schaffst das." in mit
    assert ("Was wäre, wenn?" in mit) is (ziel in ("neugier", "handeln"))


def test_mit_steuerung_nur_hooks_ohne_passendes_ziel_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(hooks=["Was wäre, wenn?"])})
    assert stil_werkbank.schreibvorgabe(M, {**GRUNDSATZ, "ziel": "lernen"}) == ""
    assert "Was wäre, wenn?" in stil_werkbank.schreibvorgabe(M, {**GRUNDSATZ, "ziel": "handeln"})
