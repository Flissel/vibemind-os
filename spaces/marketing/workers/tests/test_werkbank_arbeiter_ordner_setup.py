"""Werkbank-Arbeiter: die Ordner der Marke gelten (Video-Setup-Anschluss, Plan 2026-12-16, Teil 2).

Mit WERKBANK_ORDNER_AUS_SETUP=1 gelten nur die Ordner, die der Marke zugeteilt sind (Pruefen, Prompt, Rendern,
Kurzform, und vor dem Sprechen einer gespeicherten Szene fuer Bild und Code). Wurde der Marke nie etwas zugeteilt
(ordner_zugeteilt nicht True), gilt geschlossen die leere Menge, nie "alle Ordner"; hat dieser Rechner Ordner (dieselben
Funktionen wie Pruefen und Rendern: video_bild.wurzeln, video_code.wurzeln; oder liessen sie sich nicht lesen), wartet
das Werk vor Texten und Sprechen mit einem Hinweis. Zugeteilt, aber leer, heisst bewusst keine: kein Warten. Ohne
Schalter und ohne Setup alles wie bisher."""
from __future__ import annotations

import copy
from datetime import date

import pytest

from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers import werkbank_kurzform
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, BILD, KONTEXT, SATZ, F,  # noqa: F401
                                                                    GLIEDERUNG, Fragen, sprechen_fake, szene_dict,
                                                                    werk, wirft, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_figur import SETUP_PERSON, Render, SzenenApi, _reel_mit_ton
from spaces.marketing.workers.tests.test_werkbank_arbeiter_motive import bild_neu, ohne_schlaf, reel_szene  # noqa: F401
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import REEL, KurzApi
from spaces.marketing.workers.tests.test_werkbank_arbeiter_ordner import BILD_NAMEN, CODE_NAMEN, OrdnerApi, Quelle
from spaces.marketing.workers.werkbank_arbeiter import SATZ_ORDNER_NICHT_ZUGETEILT, ein_durchlauf

TAG = f"{date.today():%Y_%m_%d}"
SCHALTER = "WERKBANK_ORDNER_AUS_SETUP"
NIE_ZUGETEILT = {"bild_ordner": [], "code_ordner": [], "hinweise": [], "figuren_gesperrt": [],
                 "ordner_zugeteilt": False}
ZUGETEILT_A = {**NIE_ZUGETEILT, "bild_ordner": ["bilder_a"], "ordner_zugeteilt": True}
ZUGETEILT_LEER = {**NIE_ZUGETEILT, "ordner_zugeteilt": True}


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in (SCHALTER, "WERKBANK_ERKLAER", "WERKBANK_FIGUR", "WERKBANK_ERKLAER_MARKEN", "WERKBANK_STIMME_NUR_LOKAL",
                 "WERKBANK_STIMME", "WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN", "WERKBANK_LIPPEN_URL",
                 "WERKBANK_LIPPEN_MAX_S"):
        monkeypatch.delenv(name, raising=False)


class OrdnerSzenenApi(SzenenApi, OrdnerApi):
    """Wie der Server fuer eine Szene (SzenenApi), dazu die Meldung der Ordner."""


def _szenen_api(setup="fehlt"):
    """Ein Werk mit einer Szene, die arbeit() in text_ok zeigt und szene_nehmen in wird_erzeugt vergibt."""
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)
    w = werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok")
    if setup != "fehlt":
        w["setup"] = setup
    return OrdnerSzenenApi([w], nehmen={AID_A: z})


def _texte_api(setup="fehlt"):
    """Ein Werk, dessen Szene 1 noch ihren Text braucht (Gliederung angenommen, Szene geplant)."""
    w = werk(stand="text_ok", gliederung=GLIEDERUNG, szenen=[zeile(1)])
    if setup != "fehlt":
        w["setup"] = setup
    return OrdnerApi([w])


def _hinweise(api):
    return [(h["key"], h["satz"]) for h in api.rufe("hinweis")]


ORDNER_HINWEIS = (f"ordner_nicht_zugeteilt_{TAG}", SATZ_ORDNER_NICHT_ZUGETEILT)


@pytest.fixture
def bilder_am_rechner(tmp_path, monkeypatch):
    """Dieser Rechner hat einen Bildordner (WERKBANK_BILD_WURZELN, wie Pruefen und Rendern ihn lesen)."""
    (tmp_path / "am_rechner").mkdir()
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"am_rechner={tmp_path / 'am_rechner'}")


def test_schalter_werte(monkeypatch):
    assert wa.ordner_aus_setup() is False
    for wert, an in (("1", True), (" 1 ", True), ("0", False), ("", False), ("ja", False), ("true", False)):
        monkeypatch.setenv(SCHALTER, wert)
        assert wa.ordner_aus_setup() is an, wert


@pytest.mark.parametrize("setup", ["fehlt", NIE_ZUGETEILT, ZUGETEILT_A, ZUGETEILT_LEER])
def test_ohne_schalter_wie_bisher(F, setup):
    """Oberste Regel: ohne Schalter rendert jede Marke wie bisher (kein bild_ordner an der Szene, kein Warten)."""
    api, render = _szenen_api(setup), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **{**F, "rendern": render}) == "clip"
    assert "bild_ordner" not in render.aufrufe[0].szene and not _hinweise(api)
    assert wa._ordner_der_marke(api.werke[0]) == (None, None)


@pytest.mark.parametrize("setup", ["fehlt", NIE_ZUGETEILT, ZUGETEILT_A])
def test_ohne_schalter_texte_wie_bisher(F, setup):
    api = _texte_api(setup)
    assert ein_durchlauf(api, fragen=Fragen(), ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F) == "texte"
    assert not _hinweise(api)


def test_schalter_ohne_setup_wie_bisher(F, monkeypatch):
    """117 fehlt (kein Setup am Werk): auch mit Schalter alle Ordner, kein Warten."""
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _szenen_api(), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **{**F, "rendern": render}) == "clip"
    assert "bild_ordner" not in render.aufrufe[0].szene and not _hinweise(api)


def test_schalter_nie_zugeteilt_wartet_vor_dem_sprechen(F, monkeypatch, bilder_am_rechner):
    monkeypatch.setenv(SCHALTER, "1")
    api = _szenen_api(NIE_ZUGETEILT)
    kw = dict(ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F)
    assert ein_durchlauf(api, **kw) == "wartet"
    assert not sprechen_fake.gerufen and not api.rufe("szene_nehmen") and not api.rufe("szene_clip")
    assert _hinweise(api) == [ORDNER_HINWEIS]
    assert ein_durchlauf(api, **kw) == "wartet"                   # derselbe Tag: kein zweiter Hinweis
    assert len(api.rufe("hinweis")) == 1 and not sprechen_fake.gerufen


def test_schalter_nie_zugeteilt_wartet_nach_dem_nehmen(F, monkeypatch, bilder_am_rechner):
    """Ohne Kandidat vor dem Nehmen (die Szene steht im Werk noch nicht offen): auch danach nie gesprochen."""
    monkeypatch.setenv(SCHALTER, "1")
    api = _szenen_api(NIE_ZUGETEILT)
    api.werke[0]["szenen"][0]["stand"] = "wird_erzeugt"
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F) == "wartet"
    assert api.rufe("szene_nehmen") and not sprechen_fake.gerufen and not api.rufe("szene_clip")
    assert _hinweise(api) == [ORDNER_HINWEIS]


def test_schalter_nie_zugeteilt_wartet_vor_den_texten(F, monkeypatch, bilder_am_rechner):
    monkeypatch.setenv(SCHALTER, "1")
    api, fragen = _texte_api(NIE_ZUGETEILT), Fragen()
    assert ein_durchlauf(api, fragen=fragen, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F) == "wartet"
    assert not fragen.nachrichten and not api.rufe("szene_text") and not api.rufe("aufruf")
    assert _hinweise(api) == [ORDNER_HINWEIS]


@pytest.mark.parametrize("art", ["bild", "code"])
def test_schalter_nie_zugeteilt_ordner_nicht_lesbar_wartet(F, monkeypatch, art):
    """Lassen sich die Ordner dieses Rechners nicht lesen, ist offen, ob es welche gibt: das Werk wartet."""
    monkeypatch.setenv(SCHALTER, "1")

    def kaputt(*a, **kw):
        raise OSError("x")
    monkeypatch.setattr(getattr(wa, f"video_{art}"), "wurzeln", kaputt)
    api = _szenen_api(NIE_ZUGETEILT)
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **F) == "wartet"
    assert not sprechen_fake.gerufen and _hinweise(api) == [ORDNER_HINWEIS]


def test_schalter_nie_zugeteilt_nur_code_am_rechner_wartet(F, tmp_path, monkeypatch):
    monkeypatch.setenv(SCHALTER, "1")
    (tmp_path / "code_a").mkdir()
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code_a={tmp_path / 'code_a'}")
    api = _szenen_api(NIE_ZUGETEILT)
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **F) == "wartet"
    assert not sprechen_fake.gerufen and _hinweise(api) == [ORDNER_HINWEIS]


def test_schalter_nie_zugeteilt_entscheidet_nach_den_ordnern_von_pruefen_und_rendern(F, monkeypatch,
                                                                                       bilder_am_rechner):
    """Die Meldung der Ordner (ordner_lokal) sagt leer, Pruefen und Rendern saehen aber einen Ordner: das Werk
    wartet. Die Entscheidung kommt aus derselben Quelle wie die Stellen, die die Ordner benutzen."""
    monkeypatch.setenv(SCHALTER, "1")
    api = _szenen_api(NIE_ZUGETEILT)
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **F) == "wartet"
    assert not sprechen_fake.gerufen and _hinweise(api) == [ORDNER_HINWEIS]


def test_schalter_nie_zugeteilt_ohne_ordner_am_rechner_geschlossen(F, monkeypatch):
    """Ohne Ordner an diesem Rechner wartet das Werk nicht; es gilt trotzdem geschlossen die leere Menge, nie alle
    Ordner (auch wenn die Meldung der Ordner etwas anderes sagte)."""
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _szenen_api(NIE_ZUGETEILT), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **{**F, "rendern": render}) == "clip"
    assert not _hinweise(api) and len(sprechen_fake.gerufen) == 1
    assert render.aufrufe[0].szene["bild_ordner"] == []
    assert wa._ordner_der_marke(api.werke[0]) == (frozenset(), frozenset())


def test_schalter_nie_zugeteilt_nie_alle_ordner():
    """Mit Schalter, Setup und ohne Zuteilung nie None (= alle Ordner), auch ohne das Feld ordner_zugeteilt."""
    import os
    os.environ["WERKBANK_ORDNER_AUS_SETUP"] = "1"
    try:
        for setup in (NIE_ZUGETEILT, {k: v for k, v in NIE_ZUGETEILT.items() if k != "ordner_zugeteilt"},
                      {**NIE_ZUGETEILT, "ordner_zugeteilt": None}, {**NIE_ZUGETEILT, "bild_ordner": ["bilder_a"]}):
            assert wa._ordner_der_marke(werk(setup=setup)) == (frozenset(), frozenset()), setup
    finally:
        del os.environ["WERKBANK_ORDNER_AUS_SETUP"]


def test_schalter_zugeteilt_leer_heisst_keine(F, monkeypatch):
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _szenen_api(ZUGETEILT_LEER), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **{**F, "rendern": render}) == "clip"
    assert render.aufrufe[0].szene["bild_ordner"] == [] and not _hinweise(api)
    assert wa._ordner_der_marke(api.werke[0]) == (frozenset(), frozenset())


def test_schalter_zugeteilt_rendert_nur_diese(F, monkeypatch):
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _szenen_api(ZUGETEILT_A), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **{**F, "rendern": render}) == "clip"
    assert render.aufrufe[0].szene["bild_ordner"] == ["bilder_a"] and not _hinweise(api)


def test_schalter_setup_nicht_lesbar_bleibt_beim_eigenen_hinweis(F, monkeypatch):
    monkeypatch.setenv(SCHALTER, "1")
    api = _szenen_api({"nicht_lesbar": True})
    assert ein_durchlauf(api, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F) == "wartet"
    assert [k for k, _ in _hinweise(api)] == [f"setup_nicht_lesbar_{TAG}"]


def _zwei_bildordner(tmp_path, monkeypatch):
    for name in ("bilder_a", "bilder_b"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.png").write_bytes(b"\x89PNG-probe")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"bilder_a={tmp_path / 'bilder_a'};bilder_b={tmp_path / 'bilder_b'}")


def test_pruefung_nur_mit_zugeteilten(tmp_path, monkeypatch):
    _zwei_bildordner(tmp_path, monkeypatch)
    szene = szene_dict(1, bild={"schritte": [{"vorlage": "bildschirm", "ab_satz": 0, "datei": "bilder_b/x.png"}]})
    erwartet = wa.video_bild.aufloesen(szene, frozenset({"bilder_a"}))
    assert erwartet                                              # bilder_b ist nicht zugeteilt
    w = werk(setup=ZUGETEILT_A)
    ohne = wa._bewerten({}, dict(szene), "Auftrag", KONTEXT, werk=w)
    assert not set(erwartet) & set(ohne)                         # ohne Schalter: alle Ordner wie bisher
    monkeypatch.setenv(SCHALTER, "1")
    mit = wa._bewerten({}, dict(szene), "Auftrag", KONTEXT, werk=w)
    assert set(erwartet) <= set(mit)


def test_prompt_nennt_nur_zugeteilte(F, tmp_path, monkeypatch):
    _zwei_bildordner(tmp_path, monkeypatch)
    ohne = Fragen()
    ein_durchlauf(_texte_api(ZUGETEILT_A), fragen=ohne, ordner_namen=Quelle((["bilder_a", "bilder_b"], [])), **F)
    assert "bilder_b" in ohne.nachrichten[0] and "bilder_a" in ohne.nachrichten[0]
    monkeypatch.setenv(SCHALTER, "1")
    mit = Fragen()
    ein_durchlauf(_texte_api(ZUGETEILT_A), fragen=mit, ordner_namen=Quelle((["bilder_a", "bilder_b"], [])), **F)
    assert "bilder_a" in mit.nachrichten[0] and "bilder_b" not in mit.nachrichten[0]


def test_kurzform_pruefung_nur_mit_zugeteilten(tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)                        # Bildordner probe mit a.png bis n.png
    gross = lambda nr, anzahl: False                             # noqa: E731
    assert werkbank_kurzform.kurzform(AID_A, KONZEPT, gross) is not None
    assert werkbank_kurzform.kurzform(AID_A, KONZEPT, gross, bild_ordner=None) is not None
    assert werkbank_kurzform.kurzform(AID_A, KONZEPT, gross, bild_ordner=frozenset({"probe"})) is not None
    with pytest.raises(werkbank_kurzform.KurzformFehler):
        werkbank_kurzform.kurzform(AID_A, KONZEPT, gross, bild_ordner=frozenset())


@pytest.mark.parametrize("schalter, setup, ordner", [
    (False, ZUGETEILT_LEER, None), (True, "fehlt", None), (True, ZUGETEILT_LEER, frozenset()),
    (True, ZUGETEILT_A, frozenset({"bilder_a"}))])
def test_kurzform_bekommt_die_ordner_der_marke(F, tmp_path, monkeypatch, schalter, setup, ordner):
    bilder_anlegen(tmp_path, monkeypatch)
    if schalter:
        monkeypatch.setenv(SCHALTER, "1")
    gesehen = []
    echt = werkbank_kurzform.kurzform

    def kurzform(*a, **kw):
        gesehen.append(kw.get("bild_ordner", "fehlt"))
        return echt(*a, **{**kw, "bild_ordner": None})
    monkeypatch.setattr(wa.werkbank_kurzform, "kurzform", kurzform)
    w = werk(eingabe=REEL)
    if setup != "fehlt":
        w["setup"] = setup
    api = KurzApi([w])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), ordner_namen=Quelle(([], [])), **F) == "gliederung"
    assert gesehen == [ordner] and not _hinweise(api)


def test_kurzform_nie_zugeteilt_wartet(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    monkeypatch.setenv(SCHALTER, "1")
    api = KurzApi([werk(eingabe=REEL, setup=NIE_ZUGETEILT)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), ordner_namen=Quelle(([], [])), **F) == "wartet"
    assert not api.rufe("kurzform") and _hinweise(api) == [ORDNER_HINWEIS]


def test_behaltener_ton_nie_zugeteilt_wartet(bild_neu, tmp_path, monkeypatch, bilder_am_rechner):
    """Eine Szene aus dem behaltenen Ton (Bild neu eines Reels) wartet mit Schalter ebenso, solange nie zugeteilt
    ist: nichts genommen, nichts gesprochen; zugeteilt entsteht sie aus dem behaltenen Ton."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    F = bild_neu
    render = Render()
    F["rendern"] = render
    api, _, erzeugt = _reel_mit_ton(F, tmp_path, {**SETUP_PERSON, "ordner_zugeteilt": True})
    monkeypatch.setenv(SCHALTER, "1")
    nehmen_vorher = len(api.rufe("szene_nehmen"))
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(z2, {**SETUP_PERSON, "ordner_zugeteilt": False}) == "wartet"   # Ordner hier nicht gelesen
    assert len(F["sprechen"].gerufen) == 1 and len(render.aufrufe) == 1
    assert len(api.rufe("szene_nehmen")) == nehmen_vorher
    assert _hinweise(api) == [ORDNER_HINWEIS]
    assert erzeugt(z2, {**SETUP_PERSON, "ordner_zugeteilt": True}) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and render.aufrufe[1].szene["bild_ordner"] == []


# --- vor dem Sprechen: eine gespeicherte Szene passt nicht mehr zu den Ordnern der Marke ----------------------------
# Eine Szene, die vor der Zuteilung (oder vor dem Einschalten) geschrieben wurde, kann ein Bild oder Code aus einem
# Ordner nennen, der der Marke nicht zugeteilt ist. Mit Schalter scheitert sie vor dem Sprechen mit klarem Satz (wie
# andere Fehler vor dem Sprechen: szene_fehler, "Nochmal versuchen" auf der Pruefseite); nichts wird gesprochen,
# gebucht oder gerendert. Ohne Schalter rendert sie wie bisher. Gerendert wird mit Schalter genau der gepruefte Inhalt:
# die Code-Schritte frisch aus den Ordnern der Marke gelesen, nie die gespeicherten Zeilen.

def _code_ordner(tmp_path, monkeypatch):
    for name in ("code_a", "code_b"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.py").write_text("".join(f"zeile_{i} = {i}\n" for i in range(1, 9)), encoding="utf-8")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code_a={tmp_path / 'code_a'};code_b={tmp_path / 'code_b'}")


BILD_B = {"schritte": [{"vorlage": "bildschirm", "ab_satz": 0, "datei": "bilder_b/x.png"}]}
BILD_A = {"schritte": [{"vorlage": "bildschirm", "ab_satz": 0, "datei": "bilder_a/x.png"}]}
CODE_B = {"schritte": [{"vorlage": "code", "ab_satz": 0, "quelle": {"datei": "code_b/x.py", "von": 1, "bis": 4},
                        "zeilen": ["zeile_1 = 1"], "ab_zeile": 1, "datei": "x.py:1-4"}]}
CODE_A = {"schritte": [{"vorlage": "code", "ab_satz": 0, "quelle": {"datei": "code_a/x.py", "von": 1, "bis": 4},
                        "zeilen": ["zeile_1 = 1"], "ab_zeile": 1, "datei": "x.py:1-4"}]}
ZUGETEILT_A_CODE_A = {**ZUGETEILT_A, "code_ordner": ["code_a"]}


def _gespeicherte_szene_api(setup, bild):
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=bild)
    w = werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok", setup=setup)
    return OrdnerSzenenApi([w], nehmen={AID_A: z})


@pytest.mark.parametrize("bild", [BILD_B, CODE_B])
def test_gespeicherte_szene_aus_fremdem_ordner_scheitert_vor_dem_sprechen(F, tmp_path, monkeypatch, bild):
    _zwei_bildordner(tmp_path, monkeypatch)
    _code_ordner(tmp_path, monkeypatch)
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _gespeicherte_szene_api(ZUGETEILT_A_CODE_A, bild), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **{**F, "rendern": render}) == "fehler"
    assert not sprechen_fake.gerufen and not render.aufrufe and not api.rufe("szene_clip")
    assert [a["grund"] for a in api.rufe("szene_fehler")] == [wa.SATZ_SZENE_ORDNER]


@pytest.mark.parametrize("bild", [BILD_B, CODE_B])
def test_gespeicherte_szene_aus_fremdem_ordner_ohne_schalter_wie_bisher(F, tmp_path, monkeypatch, bild):
    """Oberste Regel: ohne Schalter keine neue Pruefung vor dem Sprechen."""
    _zwei_bildordner(tmp_path, monkeypatch)
    _code_ordner(tmp_path, monkeypatch)
    api, render = _gespeicherte_szene_api(ZUGETEILT_A_CODE_A, bild), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **{**F, "rendern": render}) == "clip"
    assert not api.rufe("szene_fehler") and len(sprechen_fake.gerufen) == 1


@pytest.mark.parametrize("bild", [BILD_A, CODE_A])
def test_gespeicherte_szene_aus_zugeteiltem_ordner_rendert(F, tmp_path, monkeypatch, bild):
    _zwei_bildordner(tmp_path, monkeypatch)
    _code_ordner(tmp_path, monkeypatch)
    monkeypatch.setenv(SCHALTER, "1")
    vorher = copy.deepcopy(bild)
    api, render = _gespeicherte_szene_api(ZUGETEILT_A_CODE_A, bild), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **{**F, "rendern": render}) == "clip"
    assert not api.rufe("szene_fehler") and render.aufrufe[0].szene["bild_ordner"] == ["bilder_a"]
    schritt = render.aufrufe[0].szene["bild"]["schritte"][0]
    if bild is CODE_A:                                            # frisch gelesen, nicht die gespeicherte Zeile
        assert schritt["zeilen"] == [f"zeile_{i} = {i}" for i in range(1, 5)]
    else:
        assert render.aufrufe[0].szene["bild"] == bild
    assert bild == vorher                                         # die gespeicherte Szene bleibt unveraendert


def _gleicher_pfad_in_zwei_ordnern(tmp_path, monkeypatch):
    """x.py liegt in code_a und code_b, mit verschiedenem Inhalt."""
    for name in ("code_a", "code_b"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.py").write_text("".join(f"{name}_{i} = {i}\n" for i in range(1, 9)), encoding="utf-8")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code_b={tmp_path / 'code_b'};code_a={tmp_path / 'code_a'}")


AUS_B = [f"code_b_{i} = {i}" for i in range(1, 5)]
AUS_A = [f"code_a_{i} = {i}" for i in range(1, 5)]


@pytest.mark.parametrize("verschachtelt", [False, True])
def test_gleicher_pfad_in_zwei_code_ordnern_rendert_nur_den_zugeteilten(F, tmp_path, monkeypatch, verschachtelt):
    """Die gespeicherte Szene traegt den Inhalt aus code_b (ohne Ordnernamen in der Quelle, vor dem Einschalten aus
    allen Ordnern gelesen); zugeteilt ist nur code_a. Gerendert wird der Inhalt aus code_a, wie geprueft."""
    _gleicher_pfad_in_zwei_ordnern(tmp_path, monkeypatch)
    schritt = {"vorlage": "code", "ab_satz": 0, "quelle": {"datei": "x.py", "von": 1, "bis": 4}}
    if verschachtelt:
        schritt["felder"] = {"zeilen": AUS_B, "ab_zeile": 1, "datei": "x.py:1-4"}
    else:
        schritt.update(zeilen=AUS_B, ab_zeile=1, datei="x.py:1-4")
    bild = {"schritte": [schritt]}
    monkeypatch.setenv(SCHALTER, "1")
    api, render = _gespeicherte_szene_api({**ZUGETEILT_A, "code_ordner": ["code_a"]}, bild), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **{**F, "rendern": render}) == "clip"
    gerendert = render.aufrufe[0].szene["bild"]["schritte"][0]
    assert gerendert["zeilen"] == AUS_A and "zeilen" not in (gerendert.get("felder") or {})
    assert "code_b" not in str(render.aufrufe[0].szene["bild"])


def test_gleicher_pfad_ohne_schalter_rendert_wie_gespeichert(F, tmp_path, monkeypatch):
    """Oberste Regel: ohne Schalter die gespeicherten Zeilen, wie bisher."""
    _gleicher_pfad_in_zwei_ordnern(tmp_path, monkeypatch)
    bild = {"schritte": [{"vorlage": "code", "ab_satz": 0, "quelle": {"datei": "x.py", "von": 1, "bis": 4},
                          "zeilen": AUS_B, "ab_zeile": 1, "datei": "x.py:1-4"}]}
    api, render = _gespeicherte_szene_api({**ZUGETEILT_A, "code_ordner": ["code_a"]}, bild), Render()
    assert ein_durchlauf(api, ordner_namen=Quelle(([], [])), **{**F, "rendern": render}) == "clip"
    assert render.aufrufe[0].szene["bild"] == bild
