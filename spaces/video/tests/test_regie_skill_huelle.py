"""Stilblatt-Huelle um ``video_slides.komposition``: Marke gewinnt, Stilblatt kodiert an #szene und zur Laufzeit
eingesetzt (Lade-Skript), ohne Skill nichts.

Kein Modell, kein Netz, kein Rendern: ``komposition`` baut nur Text.
"""
from __future__ import annotations

import base64
import copy
import dataclasses
import re
from pathlib import Path
from typing import Any

import pytest

from spaces.marketing.claw import video_slides
from spaces.video.regie.skills import huelle
from spaces.video.regie.skills.bildpruefung import SKILL_STIL_ATTRIBUT, SKILL_STIL_ID
from spaces.video.regie.skills.huelle import marke_mit_skill, stil_lader, stilblatt_einsetzen, szene_html
from spaces.video.regie.skills.skill import MUSTER_SKILL, Skill, SkillFehler, skill_laden
from spaces.video.tests.regie_skill_hilfe import B1, B2, B4, B5, MUSTER_KOPF, MUSTER_STILBLATT, skill_kopieren

_FELDER: dict[str, dict[str, Any]] = {
    "titel": {"zeile": "Musterfirma erklärt", "unterzeile": "Ein erfundenes Beispiel"},
    "stichpunkte": {"ueberschrift": "Drei Schritte", "punkte": ["Erstens", "Zweitens", "Drittens"]},
    "zahl": {"zahl": "42", "einheit": "Prozent", "erklaerung": "Ein erfundener Wert"},
    "zitat": {"zitat": "Ein ruhiger Satz.", "von": "Musterfirma"},
    "vergleich": {"links": {"titel": "Vorher", "punkte": ["Langsam"]},
                  "rechts": {"titel": "Nachher", "punkte": ["Schnell"]}},
    "agenda": {"punkte": ["Start", "Mitte", "Ende"], "aktiv": 2},
}
_ERKLAER = {"firma": "Musterfirma", "titel": "Ein Thema", "stufe": "Stufe", "stufe_nr": 2, "stufen": 3,
            "figur": "tux", "figur_name": "Figur", "figur_gross": True}
# je Fall: (szene, Vorlagen, marke, erklaer, mund_css)
_FAELLE: dict[str, tuple[dict, list[str], dict, dict | None, str]] = {
    "dunkel_ohne_rahmen": ({"nr": 1}, ["titel", "stichpunkte"], {}, None, ""),
    "hell_mit_akzent": ({"nr": 2}, ["zahl", "zitat"], {"akzent": "#FFE14D", "grund_art": "hell"}, None, ""),
    "erklaer_nr2_blende": ({"nr": 2, "uebergang": "blende"}, ["vergleich", "agenda"],
                           {"akzent": "#00C2A8", "schrift_anzeige": "playfair"}, _ERKLAER,
                           "@keyframes mund { from { opacity: 0; } to { opacity: 1; } }"),
}
_VOLLE_MARKE = {"akzent": "#123456", "grund_art": "hell", "schrift_anzeige": "montserrat", "schrift_text": "dm-sans"}


def _plan(vorlagen: list[str]) -> list[video_slides.Schritt]:
    return [video_slides.Schritt(v, _FELDER[v], 3.0 * i, 3.0, [3.0 * i + 1.0]) for i, v in enumerate(vorlagen)]


def _muster() -> Skill:
    return skill_laden(MUSTER_SKILL)


def _kopie(tmp_path: Path, **anpassung: str) -> Skill:
    return skill_laden(skill_kopieren(tmp_path, "huelle-probe", **anpassung))


def _html(marke: dict, skill: Skill | None, fall: str = "dunkel_ohne_rahmen") -> str:
    szene, vorlagen, _, erklaer, mund_css = _FAELLE[fall]
    return szene_html(szene, _plan(vorlagen), marke, "ton.wav", 6.0, skill, erklaer=erklaer, mund_css=mund_css)


def _wurzel(html: str) -> str:
    return next(z for z in html.splitlines() if z.startswith(":root { "))


def _block(skill: Skill) -> str:
    return f"\n/* skill: {skill.name} */\n{skill.stilblatt}\n"


# --- ohne Skill unsichtbar -------------------------------------------------------------------


@pytest.mark.parametrize("fall", ["dunkel_ohne_rahmen", "hell_mit_akzent", "erklaer_nr2_blende"])
def test_ohne_skill_byte_gleich(fall: str) -> None:
    szene, vorlagen, marke, erklaer, mund_css = _FAELLE[fall]
    erwartet = video_slides.komposition(szene, _plan(vorlagen), marke, "ton.wav", 6.0, erklaer=erklaer,
                                        mund_css=mund_css)
    assert szene_html(szene, _plan(vorlagen), marke, "ton.wav", 6.0, None, erklaer=erklaer,
                      mund_css=mund_css) == erwartet


def test_ohne_skill_stilblatt_einsetzen_unveraendert() -> None:
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    assert stilblatt_einsetzen(html, None) is html


def test_ohne_skill_kopie_der_marke() -> None:
    marke = {"akzent": "#123456", "logo": "logo.png", "frei": "bleibt"}
    ergebnis = marke_mit_skill(marke, None)
    assert ergebnis == marke and ergebnis is not marke


# --- Stil des Skills kodiert an #szene, zur Laufzeit eingesetzt (Weg A, Pruef-Version 7) -------

_SZENE = '<div id="szene" '
_KODIERT = re.compile(rf'<div id="szene" {SKILL_STIL_ATTRIBUT}="([^"]*)" ')
_BASE64 = re.compile(r"[A-Za-z0-9+/]*={0,2}")
_STIL = re.compile(r"<style([^>]*)>(.*?)</style>", re.S)


def _kodiert(html: str) -> str:
    (wert,) = _KODIERT.findall(html)
    return wert


def _mit_skill(html: str, s: Skill) -> str:
    """Was die Huelle aus dem HTML der Werkbank macht: Datenattribut an #szene, Lade-Skript vor ``</body>``."""
    kodiert = base64.b64encode(_block(s).encode("utf-8")).decode("ascii")
    return (html.replace(_SZENE, f'{_SZENE}{SKILL_STIL_ATTRIBUT}="{kodiert}" ', 1)
            .replace("</body>", stil_lader() + "\n</body>", 1))


def test_stilblatt_steht_nur_kodiert_an_szene() -> None:
    s = _muster()
    html = _html({}, s)
    wert = _kodiert(html)
    assert _BASE64.fullmatch(wert) and len(wert) % 4 == 0
    assert base64.b64decode(wert, validate=True).decode("utf-8") == _block(s)
    assert html.count(f'{SKILL_STIL_ATTRIBUT}="') == 1 and html.count(_SZENE) == 1
    assert "/* skill:" not in html and "skill-auf" not in html                      # nichts im Klartext
    assert html.count("</style>") == 1 and html.count("<style") == 1                 # nur der Stil der Werkbank
    assert f'id="{SKILL_STIL_ID}"' not in html


def test_text_des_stils_der_werkbank_bleibt_ohne_skill_block() -> None:
    s = _muster()
    werkbank = video_slides.komposition({"nr": 1}, _plan(["titel", "stichpunkte"]), marke_mit_skill({}, s),
                                        "ton.wav", 6.0)
    assert _STIL.findall(_html({}, s)) == _STIL.findall(werkbank)


def test_lade_skript_direkt_vor_body_ende() -> None:
    html = _html({}, _muster())
    lader = stil_lader()
    assert html.count(lader) == 1 and html.count("</body>") == 1
    assert html.index(lader) + len(lader) + 1 == html.index("</body>")
    assert html.index(_SZENE) < html.index(lader)


def test_lade_skript_ist_fester_text() -> None:
    lader = stil_lader()
    assert lader == stil_lader() and lader.startswith("<script>\n") and lader.endswith("\n</script>")
    innen = lader[len("<script>"):-len("</script>")]
    assert "<" not in innen and "__" not in innen
    assert f'"{SKILL_STIL_ATTRIBUT}"' in innen and f'"{SKILL_STIL_ID}"' in innen
    assert 'document.getElementById("szene")' in innen and "getAttribute(" in innen
    assert "/^[A-Za-z0-9+\\/]*={0,2}$/" in innen and "atob(" in innen and "TextDecoder" in innen
    assert 'createElement("style")' in innen and ".id = " in innen and "document.head.appendChild(" in innen
    assert innen.count("throw new Error(") == 2 and '"use strict"' in innen     # Attribut ungueltig; schon da
    # fail-closed: leeres Attribut (M1) und ein schon vorhandener Block (I1 b) werfen, vor dem Anlegen
    assert "wert.length === 0" in innen
    doppelt = innen.index("document.getElementById(ID) !== null")
    assert doppelt < innen.index('createElement("style")') and "throw new Error(" in innen[doppelt:doppelt + 120]
    for verboten in ("http", "://", "url(", "@import", "eval(", "innerHTML", "Function(", "insertBefore",
                     "styleSheets", ".disabled"):
        assert verboten not in innen, verboten


def test_lade_skript_ohne_werte_aus_dem_skill(tmp_path: Path) -> None:
    a, b = _muster(), _kopie(tmp_path, akzent="#22AA66")
    b = dataclasses.replace(b, stilblatt=".rein { animation-name: none; }")
    for s in (a, b):
        html = _html({}, s)
        assert html.count(stil_lader()) == 1                    # dasselbe Lade-Skript fuer jeden Skill
        assert s.stilblatt not in html and s.name not in html   # Name und Stilblatt nur kodiert
    assert _kodiert(_html({}, a)) != _kodiert(_html({}, b))


@pytest.mark.parametrize("fall", ["dunkel_ohne_rahmen", "hell_mit_akzent", "erklaer_nr2_blende"])
def test_mit_voller_marke_sind_attribut_und_lade_skript_der_einzige_unterschied(fall: str) -> None:
    s = _muster()
    szene, vorlagen, _, erklaer, mund_css = _FAELLE[fall]
    ohne = video_slides.komposition(szene, _plan(vorlagen), _VOLLE_MARKE, "ton.wav", 6.0, erklaer=erklaer,
                                    mund_css=mund_css)
    mit = _html(_VOLLE_MARKE, s, fall)
    assert mit == _mit_skill(ohne, s)


def test_hell_bleibt_die_helle_regel_im_stil_der_werkbank() -> None:
    s = _muster()
    html = _html({"grund_art": "hell"}, s)
    ((_, css),) = _STIL.findall(html)
    assert video_slides.HELL_CSS in css and "/* skill:" not in css
    assert base64.b64decode(_kodiert(html)).decode("utf-8") == _block(s)


@pytest.mark.parametrize("leer", ["", " \n", "\n\t  \n"])
@pytest.mark.parametrize("fall", ["dunkel_ohne_rahmen", "hell_mit_akzent", "erklaer_nr2_blende"])
def test_stilblatt_nur_leerraum_byte_gleich(fall: str, leer: str) -> None:
    s = dataclasses.replace(_muster(), stilblatt=leer)
    szene, vorlagen, marke, erklaer, mund_css = _FAELLE[fall]
    erwartet = video_slides.komposition(szene, _plan(vorlagen), marke_mit_skill(marke, s), "ton.wav", 6.0,
                                        erklaer=erklaer, mund_css=mund_css)
    html = _html(marke, s, fall)
    assert html == erwartet
    assert SKILL_STIL_ATTRIBUT not in html and stil_lader() not in html


# --- die Marke gewinnt ------------------------------------------------------------------------


def test_akzent_der_marke_gewinnt(tmp_path: Path) -> None:
    s = _kopie(tmp_path, akzent="#22AA66")
    assert "--akzent: #22AA66;" in _wurzel(_html({}, s))
    assert "--akzent: #123456;" in _wurzel(_html({"akzent": "#123456"}, s))
    assert "--akzent: #22AA66;" in _wurzel(_html({"akzent": "blau"}, s))      # ungueltig: Ersatz des Skills
    assert marke_mit_skill({"akzent": ""}, s)["akzent"] == "#22AA66"


def test_grund_der_marke_gewinnt(tmp_path: Path) -> None:
    dunkel = _kopie(tmp_path / "a", grund="dunkel")
    hell = _kopie(tmp_path / "b", grund="hell")
    assert "--grund: #F7F5F0;" in _wurzel(_html({"grund_art": "hell"}, dunkel))
    assert "--grund: #F7F5F0;" in _wurzel(_html({}, hell))
    assert "--grund: #0D1117;" in _wurzel(_html({"grund_art": "dunkel"}, hell))
    assert "--grund: #F7F5F0;" in _wurzel(_html({"grund_art": "grau"}, hell))   # ungueltig: Ersatz des Skills


def test_schrift_der_marke_gewinnt() -> None:
    s = _muster()
    stil = copy.deepcopy(s.stil)
    stil["aussehen"]["schrift_anzeige"]["wert"] = "playfair"
    stil["aussehen"]["schrift_text"]["wert"] = "playfair"
    serif = dataclasses.replace(s, stil=stil)
    nur_skill = _html({}, serif)
    assert "schriften/playfair-" in nur_skill and "schriften/manrope-" not in nur_skill
    marke = _html({"schrift_anzeige": "montserrat", "schrift_text": "dm-sans"}, serif)
    assert "schriften/montserrat-" in marke and "schriften/dm-sans-" in marke and "playfair" not in marke
    gemischt = marke_mit_skill({"schrift_anzeige": "gibt-es-nicht", "schrift_text": "dm-sans"}, serif)
    assert (gemischt["schrift_anzeige"], gemischt["schrift_text"]) == ("playfair", "dm-sans")


def test_logo_nie_aus_dem_skill() -> None:
    s = _muster()
    assert marke_mit_skill({}, s).get("logo", "") == ""
    assert marke_mit_skill({"logo": "marke/logo.png"}, s)["logo"] == "marke/logo.png"


def test_andere_schluessel_der_marke_bleiben() -> None:
    marke = {"akzent": "#123456", "frei": ["bleibt"]}
    assert marke_mit_skill(marke, _muster())["frei"] == ["bleibt"]


def test_argumente_bleiben_unveraendert() -> None:
    s = _muster()
    marke = {"akzent": "falsch", "grund_art": "", "logo": "marke/logo.png"}
    marke_vorher, stil_vorher = copy.deepcopy(marke), copy.deepcopy(s.stil)
    ergebnis = marke_mit_skill(marke, s)
    _html(marke, s)
    assert marke == marke_vorher and s.stil == stil_vorher
    ergebnis["akzent"] = "#000000"
    assert marke == marke_vorher and s.stil == stil_vorher


# --- Fehler -----------------------------------------------------------------------------------


def test_ungueltiges_stilblatt_wird_nicht_eingesetzt() -> None:
    kaputt = dataclasses.replace(_muster(), stilblatt="@import 'a';")
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    with pytest.raises(SkillFehler):
        stilblatt_einsetzen(html, kaputt)
    with pytest.raises(SkillFehler):
        _html({}, kaputt)


def test_zwei_style_enden() -> None:
    s = _muster()
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    with pytest.raises(ValueError):
        stilblatt_einsetzen(html.replace("</style>", "</style><style></style>"), s)
    with pytest.raises(ValueError):
        stilblatt_einsetzen(html.replace("</style>", ""), s)


def test_marke_none_ohne_skill_byte_gleich() -> None:
    erwartet = video_slides.komposition({"nr": 1}, _plan(["titel"]), None, "ton.wav", 3.0)   # type: ignore[arg-type]
    assert szene_html({"nr": 1}, _plan(["titel"]), None, "ton.wav", 3.0, None) == erwartet   # type: ignore[arg-type]
    assert marke_mit_skill(None, None) == {}                                                  # type: ignore[arg-type]


def test_marke_none_mit_skill_gibt_ersatzwerte(tmp_path: Path) -> None:
    s = _kopie(tmp_path, akzent="#22AA66", grund="hell")
    assert marke_mit_skill(None, s) == {"akzent": "#22AA66", "schrift_anzeige": "manrope",   # type: ignore[arg-type]
                                        "schrift_text": "manrope", "grund_art": "hell"}
    wurzel = _wurzel(_html(None, s))                                                          # type: ignore[arg-type]
    assert "--akzent: #22AA66;" in wurzel and "--grund: #F7F5F0;" in wurzel


@pytest.mark.parametrize("name", ["Muster", "a */ b", "", "-vorne"])
def test_name_ausserhalb_des_musters_wird_nicht_eingesetzt(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(huelle, "stilblatt_pruefen", lambda css: [])
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    with pytest.raises(SkillFehler, match="Skill-Name"):
        stilblatt_einsetzen(html, dataclasses.replace(_muster(), name=name))


def test_spitze_klammer_wird_nie_eingesetzt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(huelle, "stilblatt_pruefen", lambda css: [])      # auch wenn die Pruefung sie durchliesse
    monkeypatch.setattr(huelle, "kontrast_pruefen", lambda css, aussehen: [])
    s = dataclasses.replace(_muster(), stilblatt=".rein { opacity: 1; } </style><script></script>")
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    with pytest.raises(SkillFehler, match="enthält <"):
        stilblatt_einsetzen(html, s)


@pytest.mark.parametrize("stilblatt", [".rein { opacity: 1; } </script", ".rein { opacity: 1; } </style",
                                       ".rein { opacity: 1; } </template", ".rein { opacity: 1; } <",
                                       "</SCRIPT><script>", ".a::after { content: '<' }"])
def test_kein_ausbruch_aus_dem_behaelter(stilblatt: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(huelle, "stilblatt_pruefen", lambda css: [])
    monkeypatch.setattr(huelle, "kontrast_pruefen", lambda css, aussehen: [])
    s = dataclasses.replace(_muster(), stilblatt=stilblatt)
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    with pytest.raises(SkillFehler, match="enthält <"):
        stilblatt_einsetzen(html, s)


@pytest.mark.parametrize("kaputt", [
    lambda h: h.replace("</body>", ""),
    lambda h: h.replace("</body>", "</body></body>"),
    lambda h: h.replace('<div id="szene" ', '<div id="buehne" '),
    lambda h: h.replace('<div id="szene" ', '<div id="szene" ><div id="szene" ', 1),
], ids=["ohne-body-ende", "zwei-body-enden", "ohne-szene", "zwei-szenen"])
def test_body_ende_und_szene_genau_einmal(kaputt: Any) -> None:
    html = kaputt(video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0))
    with pytest.raises(ValueError):
        stilblatt_einsetzen(html, _muster())


@pytest.mark.parametrize("stilblatt", [None, " \n"], ids=["muster", "nur-leerraum"])
@pytest.mark.parametrize("vorher", ["eingesetzt", "nur-attribut", "nur-lade-skript", "attributname"])
def test_doppelter_stil_wird_nie_eingesetzt(vorher: str, stilblatt: str | None) -> None:
    """I1 (a): traegt die Seite schon das Datenattribut oder das Lade-Skript, ist das ein ValueError (fail-closed);
    sonst entstuenden zwei Bloecke mit derselben id."""
    s = _muster()
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    seite = {"eingesetzt": stilblatt_einsetzen(html, s),
             "nur-attribut": html.replace(_SZENE, f'{_SZENE}{SKILL_STIL_ATTRIBUT}="QQ==" ', 1),
             "nur-lade-skript": html.replace("</body>", stil_lader() + "\n</body>", 1),
             "attributname": html.replace("</body>", f"<!-- {SKILL_STIL_ATTRIBUT} -->\n</body>", 1)}[vorher]
    zweiter = s if stilblatt is None else dataclasses.replace(s, stilblatt=stilblatt)
    with pytest.raises(ValueError, match="schon"):
        stilblatt_einsetzen(seite, zweiter)


@pytest.mark.parametrize("ersatz", ["", ":root { --grund: #0D1117; }", ":root { --akzent: blau; --grund: #0D1117; }"])
def test_ohne_lesbare_wurzel_kein_einsetzen(ersatz: str) -> None:
    html = video_slides.komposition({"nr": 1}, _plan(["titel"]), {}, "ton.wav", 3.0)
    kaputt = re.sub(r"^:root \{ .* \}$", ersatz, html, count=1, flags=re.M)
    assert kaputt != html
    with pytest.raises(ValueError, match=":root"):
        stilblatt_einsetzen(kaputt, _muster())


def test_kontrast_mit_den_wirksamen_farben(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    s = _kopie(tmp_path, akzent="#22AA66", grund="dunkel")
    gesehen: list[dict] = []

    def kontrast(css: str, aussehen: dict) -> list[str]:
        assert css == s.stilblatt
        gesehen.append(aussehen)
        return []

    monkeypatch.setattr(huelle, "kontrast_pruefen", kontrast)
    _html({"akzent": "#123456", "grund_art": "hell"}, s)
    _html({}, s)
    assert [(a["akzent"]["wert"], a["grund"]["wert"]) for a in gesehen] == [("#123456", "hell"),
                                                                            ("#22AA66", "dunkel")]
    assert all(a["schrift_anzeige"] == s.stil["aussehen"]["schrift_anzeige"] for a in gesehen)


def test_kontrastsatz_ist_ein_fehler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(huelle, "kontrast_pruefen", lambda css, aussehen: ["Regel .x: Kontrast 2.0."])
    with pytest.raises(SkillFehler, match="Kontrast 2.0"):
        _html({"akzent": "#123456"}, _muster())


# --- Abnahme Lauf 3: die Gegenproben woertlich durch die Textpruefung der Huelle (ohne Umgehung) -------------------


@pytest.mark.parametrize("basis", [MUSTER_KOPF, MUSTER_STILBLATT], ids=["kopf", "ganzes-muster"])
@pytest.mark.parametrize("probe, eigenschaften", [(B1, ["box-shadow"]), (B2, ["border-top", "border-bottom"]),
                                                  (B4, ["font-family", "font-weight"])], ids=["b1", "b2", "b4"])
def test_textpruefung_weist_b1_b2_b4_woertlich_ab(basis: str, probe: str, eigenschaften: list[str],
                                                   tmp_path: Path) -> None:
    """B1, B2 und B4, woertlich unter dem Kopf des Muster-Stilblatts (oder dem ganzen Muster): huelle.stilblatt_pruefen
    nennt jede verbotene Eigenschaft, und die Huelle setzt das Stilblatt nicht ein (SkillFehler)."""
    stilblatt = basis + probe
    saetze = huelle.stilblatt_pruefen(stilblatt)
    for name in eigenschaften:
        assert any(f"Eigenschaft {name} ist nicht erlaubt." in satz for satz in saetze), (name, saetze)
    ordner = skill_kopieren(tmp_path / "ablage", "gegenprobe", bild=False)
    s = skill_laden(ordner)
    with pytest.raises(SkillFehler):
        stilblatt_einsetzen(szene_html({"nr": 1}, [], {}, "ton.wav", 1.0, None),
                            dataclasses.replace(s, stilblatt=stilblatt))


def test_b5_besteht_die_textpruefung_ohne_umgehung(tmp_path: Path) -> None:
    """B5 (nur Textfarbe und Schriftstil) besteht huelle.stilblatt_pruefen und den Kontrast, laedt als Skill und wird
    eingesetzt."""
    stilblatt = MUSTER_STILBLATT + B5
    assert huelle.stilblatt_pruefen(stilblatt) == []
    ordner = skill_kopieren(tmp_path / "ablage", "gegenprobe", bild=False)
    (ordner / "stilblatt.css").write_text(stilblatt, encoding="utf-8", newline="\n")
    s = skill_laden(ordner)
    assert huelle.kontrast_pruefen(stilblatt, s.stil["aussehen"]) == []
    html = stilblatt_einsetzen(szene_html({"nr": 1}, [], {}, "ton.wav", 1.0, None), s)
    assert SKILL_STIL_ATTRIBUT in html
