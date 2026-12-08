"""Marketing-Oberflaeche, Stufe B Punkt 3: Werkbank (lange Videos Szene fuer Szene abnehmen). Lesen geht immer,
Abnahme nur mit dem Kosten-Schalter (MARKETING_BESTELLEN=an), Wunsch speichern immer. Ohne Datenbank: daten.* sind
Attrappen, die Datenwege und die neue Pult-Liste werden gegen Faelschungen geprueft. Alle Firmen, Videos und
Texte sind erfunden; ausgeloest oder versendet wird in keinem Test etwas."""
from __future__ import annotations

import copy

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from spaces.marketing.api import medienablage, oberflaeche
from spaces.marketing.api import werkbank as werkbank_api
from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, werkbank

KEY = "test-ui-schluessel"
H = {"Authorization": f"Bearer {KEY}"}
C = {"cookie": "mk_firma=alpha"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}]
AID = "aaaaaaaa-1111-4111-8111-111111111111"
FREMD = "ffffffff-6666-4666-8666-666666666666"
KENNUNG = "wb-abcdefghij"
CLIP = "wb-aaaaaaaa-s01-f1.mp4"
VIDEO = "wb-aaaaaaaa-video-f2.mp4"
WERK = {
    "gliederung_stand": "text_wartet", "gliederung_wunsch": "",
    "gliederung": {"titel": "Warum Sauerteig", "hook": "Brot braucht Zeit.",
                   "stufen": [{"name": "Einstieg", "szenen": [{"kurz": "Der Teig ruht",
                                                                "quellen": [{"titel": "Backbuch"}]}]}],
                   "fehlt": ["Eine Zahl zur Ruhezeit"]},
    "quellen": [{"titel": "Backbuch", "stelle": "S. 12"}],
    "szenen": [{"nr": 1, "kurz": "Der Teig ruht", "stand": "clip_wartet", "clip_datei": CLIP},
               {"nr": 2, "kurz": "Das Brot im Ofen", "stand": "geplant", "aufgegeben": "Zweimal durchgefallen."},
               {"nr": 3, "kurz": "Anschnitt", "stand": "fertig", "fehler": "Clip zu kurz"}],
    "alle_fertig": False, "video_fehler": None}
SZENE = {"nr": 1, "kurz": "Der Teig ruht", "stufe": "Einstieg", "stand": "clip_wartet", "clip_datei": CLIP,
         "dauer_s": 42, "sprechtext": "Der Teig ruht zwölf Stunden.", "bildart": "slide",
         "bild": {"schritte": [{"vorlage": "zahl", "zahl": "12", "text": "Stunden Ruhe"},
                               {"vorlage": "titel", "titel": "Geduld"}]},
         "uebergang": "blende", "belege": [{"aussage": "12 Stunden Ruhe", "quelle": {"titel": "Backbuch"}}],
         "quellen": [{"titel": "Backbuch"}], "wuensche": [{"text": "etwas ruhiger sprechen"}], "wunsch": ""}


class Attrappe:
    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.fehler: dict[str, Exception] = {}
        self.werk = copy.deepcopy(WERK)
        self.szene = copy.deepcopy(SZENE)
        self.kennung: str | None = KENNUNG
        self.kennungen: dict = {"1": KENNUNG}
        self.ok = True
        self.liste = [{"id": AID, "stand": "werkbank", "thema": "Sauerteig erklärt", "angelegt": "2026-11-24T09:00:00",
                       "werkbank": {"wartet": 1}},
                      {"id": "bbbbbbbb-2222-4222-8222-222222222222", "stand": "erzeugt", "thema": "",
                       "titel": "Wochenmarkt", "angelegt": "2026-11-20T09:00:00", "datei": VIDEO}]
        self.uebergaben = {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 0}

    def einsetzen(self, monkeypatch):
        def mach(name, holen):
            def f(*werte):
                self.aufrufe.append((name, *werte))
                if name in self.fehler:
                    raise self.fehler[name]
                return holen(*werte)
            monkeypatch.setattr(daten, name, f)
        mach("firmen", lambda: FIRMEN)
        mach("werke", lambda m: self.liste)
        mach("uebergaben", lambda m: self.uebergaben)
        mach("werk", lambda m, a: {"werk": self.werk, "gliederung_kennung": self.kennung,
                                   "kennungen": self.kennungen})
        mach("werk_szene", lambda m, a, n: {"szene": self.szene, "kennung": self.kennung})
        for name in ("werk_wunsch", "werk_urteil", "werk_szene_nochmal", "werk_szene_oeffnen", "werk_neu_schreiben",
                     "werk_neu_bauen", "werk_text_selbst"):
            mach(name, lambda *w: self.ok)

    def von(self, name: str) -> list[tuple]:
        return [x[1:] for x in self.aufrufe if x[0] == name]

    def schreibend(self) -> set[str]:
        return {x[0] for x in self.aufrufe} - {"firmen", "werke", "werk", "werk_szene", "uebergaben"}


@pytest.fixture
def a(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.delenv(bestellen.SCHALTER_ENV, raising=False)
    attrappe = Attrappe()
    attrappe.einsetzen(monkeypatch)
    return attrappe


@pytest.fixture
def an(monkeypatch, a):
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    return a


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _get(c, pfad):
    return c.get(pfad, headers={**H, **C})


def _post(c, pfad, werte, csrf=True):
    daten_ = {**({"csrf": huelle.csrf_marke()} if csrf else {}), **werte}
    return c.post(pfad, headers={**H, **C}, data=daten_, follow_redirects=False)


# --- Lesen ---------------------------------------------------------------------------------------

def test_menue_und_liste(c, a):
    r = _get(c, "/oberflaeche/werkbank")
    assert r.status_code == 200 and "Lange Videos" in r.text
    assert f'href="/oberflaeche/werkbank/{AID}"' in r.text and "Sauerteig erklärt" in r.text
    assert "1 warten auf dich" in r.text and "Wochenmarkt" in r.text and "Video ist fertig" in r.text


def test_liste_leer(c, a):
    a.liste = []
    assert "Noch kein langes Video" in _get(c, "/oberflaeche/werkbank").text


def test_medienablage_kennt_werkbank_namen():
    for gut in (CLIP, VIDEO, "wb-0123abcd-s123-f12.mp4"):
        assert medienablage.name_ok(gut)
    for schlecht in ("wb-0123abcd-s1-f1.mp4", "wb-0123abcd-video-f1.mov", "wb-xyz-s01-f1.mp4", "../" + CLIP):
        assert not medienablage.name_ok(schlecht)


# --- Kosten-Schalter -----------------------------------------------------------------------------

@pytest.mark.parametrize("pfad, werte", [
    ("urteil", {"kennung": KENNUNG, "urteil": "passt"}), ("szene/1/nochmal", {}),
    ("szene/3/oeffnen", {"wunsch": "heller"}), ("neu-schreiben", {"wunsch": "kürzer", "nr": "2"}),
    ("neu-bauen", {})])
def test_aus_lehnt_jede_abnahme_ab(c, a, pfad, werte):
    r = _post(c, f"/oberflaeche/werkbank/{AID}/{pfad}", werte)
    assert r.status_code == 422 and "Kosten-Schalter" in r.text and not a.schreibend()


def test_aus_wunsch_speichern_geht(c, a):
    r = _post(c, f"/oberflaeche/werkbank/{AID}/wunsch", {"kennung": KENNUNG, "wunsch": "ruhiger", "nr": "1"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=gespeichert&s=1#szene-1"
    assert a.von("werk_wunsch") == [("alpha", KENNUNG, "ruhiger")]


# --- Abnahme mit Schalter an -------------------------------------------------------------------

def test_urteil_passt_und_nochmal(c, an):
    r = _post(c, f"/oberflaeche/werkbank/{AID}/urteil", {"kennung": KENNUNG, "urteil": "passt", "nr": "1"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=passt&s=1#szene-1"
    r = _post(c, f"/oberflaeche/werkbank/{AID}/urteil", {"kennung": KENNUNG, "urteil": "nochmal", "wunsch": "mehr Zahl"})
    assert r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=nochmal"
    assert an.von("werk_urteil") == [("alpha", KENNUNG, "passt", ""), ("alpha", KENNUNG, "nochmal", "mehr Zahl")]


@pytest.mark.parametrize("werte", [{"kennung": "wb-x", "urteil": "passt"}, {"kennung": KENNUNG, "urteil": "egal"},
                                   {"kennung": KENNUNG, "urteil": "passt", "wunsch": "x" * 2001},
                                   {"kennung": KENNUNG, "urteil": "passt", "nr": "0"}])
def test_urteil_falsche_eingaben(c, an, werte):
    assert _post(c, f"/oberflaeche/werkbank/{AID}/urteil", werte).status_code == 422 and not an.schreibend()


def test_schon_entschieden_ohne_und_mit_wunsch(c, an):
    an.fehler["werk_urteil"] = daten.DatenFehler("abgelehnt", "Der Vorschlag ist nicht mehr aktuell")
    r = _post(c, f"/oberflaeche/werkbank/{AID}/urteil", {"kennung": KENNUNG, "urteil": "passt", "nr": "1"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=1#szene-1"
    r = _post(c, f"/oberflaeche/werkbank/{AID}/urteil", {"kennung": KENNUNG, "urteil": "nochmal", "wunsch": "Mein Text"})
    assert r.status_code == 409 and "Mein Text" in r.text and "Seite neu laden" in r.text


def test_ok_false_heisst_schon_entschieden(c, an):
    an.ok = False
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/nochmal", {})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/werkbank/{AID}?m=entschieden&s=3#szene-3"


def test_nicht_erreichbar_zeigt_fehlerseite(c, an):
    an.fehler["werk_neu_bauen"] = daten.DatenFehler("nicht_erreichbar")
    assert _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {}).status_code == 503


def test_oeffnen_braucht_wunsch(c, an):
    assert _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/oeffnen", {"wunsch": " "}).status_code == 422
    r = _post(c, f"/oberflaeche/werkbank/{AID}/szene/3/oeffnen", {"wunsch": "heller"})
    assert r.status_code == 303 and an.von("werk_szene_oeffnen") == [("alpha", AID, 3, "heller")]


def test_neu_schreiben_szene_und_gliederung(c, an):
    _post(c, f"/oberflaeche/werkbank/{AID}/neu-schreiben", {"wunsch": "kürzer", "nr": "2"})
    _post(c, f"/oberflaeche/werkbank/{AID}/neu-schreiben", {"wunsch": "eine Szene weniger"})
    assert an.von("werk_neu_schreiben") == [("alpha", AID, 2, "kürzer"), ("alpha", AID, None, "eine Szene weniger")]


def test_ohne_schluessel_oder_marke(c, an):
    assert c.post(f"/oberflaeche/werkbank/{AID}/neu-bauen", headers=C, data={"csrf": huelle.csrf_marke()},
                  follow_redirects=False).status_code == 401
    assert _post(c, f"/oberflaeche/werkbank/{AID}/neu-bauen", {}, csrf=False).status_code == 403
    assert _post(c, "/oberflaeche/werkbank/kein-auftrag/neu-bauen", {}).status_code == 422
    assert not an.schreibend()


# --- Datenwege und Pult-Liste --------------------------------------------------------------------

def test_daten_wege_rufen_die_pult_routen(monkeypatch):
    gesehen = []

    def falsch(name):
        def f(**werte):
            gesehen.append((name, werte))
            return {"ok": True}
        return f
    for name in ("pult_wunsch", "pult_urteil", "pult_nochmal", "pult_oeffnen", "pult_szene_wunsch",
                 "pult_gliederung_wunsch", "pult_neu_bauen"):
        monkeypatch.setattr(werkbank_api, name, falsch(name))
    assert daten.werk_urteil("alpha", KENNUNG, "passt", "") is True
    daten.werk_neu_schreiben("alpha", AID, None, "w")
    daten.werk_neu_schreiben("alpha", AID, 2, "w")
    daten.werk_neu_bauen("alpha", AID)
    namen = [g[0] for g in gesehen]
    assert namen == ["pult_urteil", "pult_gliederung_wunsch", "pult_szene_wunsch", "pult_neu_bauen"]
    assert gesehen[0][1]["payload"] == {"mandant": "alpha", "von": "marketing-oberflaeche", "urteil": "passt",
                                        "wunsch": None}
    assert gesehen[2][1]["nr"] == 2


def test_daten_ok_false_und_409(monkeypatch):
    monkeypatch.setattr(werkbank_api, "pult_wunsch", lambda **w: {"ok": False})
    assert daten.werk_wunsch("alpha", KENNUNG, "w") is False

    def besetzt(**w):
        raise HTTPException(409, "Das Video kann gerade nicht neu zusammengefügt werden")
    monkeypatch.setattr(werkbank_api, "pult_neu_bauen", besetzt)
    with pytest.raises(daten.DatenFehler) as f:
        daten.werk_neu_bauen("alpha", AID)
    assert f.value.art == "abgelehnt"


def test_pult_liste_nur_die_firma_und_nur_lesend(monkeypatch):
    sql = []
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult")
    monkeypatch.setattr(werkbank_api, "_lesen", lambda f: sql.append(f()) or [{"id": AID}, "kaputt"])
    monkeypatch.setattr(werkbank_api, "_schreiben", lambda f: pytest.fail("die Liste schreibt nie"))
    antwort = werkbank_api.pult_liste(mandant="alpha", limit=5, x_pult_key="pult")
    assert antwort == {"werke": [{"id": AID}]}
    assert "mandant = 'alpha'" in sql[0] and "an = 'marketing'" in sql[0] and "art = 'video'" in sql[0]
    assert sql[0].lstrip().upper().startswith("SELECT") and "LIMIT 5" in sql[0]
    with pytest.raises(HTTPException) as f:
        werkbank_api.pult_liste(mandant="alpha", limit=5, x_pult_key="falsch")
    assert f.value.status_code in (401, 403)


# --- Uebergaben aus Sales (Plan 04.12.): nur lesen, entschieden wird in Sales --------------------------------

UID = "0123abcd-7777-4777-8777-777777777777"
SALES = "https://laden.example"


def _ue(**anders):
    z = {"id": UID, "erstellt_am": "2026-12-04T10:00:00+00:00", "alter_s": 1800, "thema": "Brot backen erklärt",
         "minuten": "8", "stufen": 3, "szenen": 9, "fehler": None, "schon_uebergeben": False}
    z.update(anders)
    return z


def test_uebergaben_karte_mit_link_nach_sales(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES + "/")
    a.uebergaben = {"uebergaben": [_ue()], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "Warten in Sales auf dein Ja" in t and "Brot backen erklärt" in t
    assert "8 Minuten" in t and "3 Stufen" in t and "9 Szenen" in t
    assert f'href="{SALES}/freigaben?tab=marketing&amp;art=uebergaben#u-0123abcd"' in t
    assert ("uebergaben", "alpha") in a.aufrufe


def test_uebergaben_ohne_formular_und_ohne_post(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES)
    a.uebergaben = {"uebergaben": [_ue()], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    abschnitt = t[t.index('id="uebergaben"'):]
    abschnitt = abschnitt[:abschnitt.index("</section>")]
    assert "<form" not in abschnitt and "<button" not in abschnitt
    for r in oberflaeche.router.routes:
        if "uebergab" in getattr(r, "path", ""):
            assert getattr(r, "methods", set()) <= {"GET", "HEAD"}, r.path


def test_uebergaben_ohne_sales_adresse_nur_satz(c, a, monkeypatch):
    monkeypatch.delenv(werkbank.SALES_URL_ENV, raising=False)
    a.uebergaben = {"uebergaben": [_ue()], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "freigaben?tab=marketing" not in t and "in Sales unter Freigaben" in t


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://laden.example", "https://laden.example/\"><x"])
def test_uebergaben_ungueltige_sales_adresse_kein_link(c, a, monkeypatch, url):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, url)
    a.uebergaben = {"uebergaben": [_ue()], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "freigaben?tab=marketing" not in t and "javascript:" not in t and "<x" not in t


def test_uebergaben_text_maskiert_und_unsichtbares_sichtbar(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES)
    a.uebergaben = {"uebergaben": [_ue(thema="<b>Fett</b>​mit‮umkehr", minuten="<i>")],
                    "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "<b>Fett" not in t and "&lt;b&gt;Fett" in t and "&lt;i&gt;" in t
    assert "​" not in t and "‮" not in t and "[U+200B]" in t and "[U+202E]" in t


def test_uebergaben_fremde_kennung_kein_sprungziel(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES)
    a.uebergaben = {"uebergaben": [_ue(id="kaputt\"><x")], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "kaputt" not in t and "#u-" not in t and "freigaben?tab=marketing&amp;art=uebergaben\"" in t


def test_uebergaben_nicht_eingerichtet_und_ohne_firma(c, a):
    a.uebergaben = {"uebergaben": [], "ohne_firma": 2, "nicht_eingerichtet": 1}
    t = _get(c, "/oberflaeche/werkbank").text
    assert "noch nicht eingerichtet" in t and "2 Übergaben ohne Firma" in t


def test_uebergaben_leer_kein_abschnitt(c, a):
    t = _get(c, "/oberflaeche/werkbank").text
    assert 'id="uebergaben"' not in t


def test_uebergaben_nicht_lesbar_liste_bleibt(c, a):
    a.fehler["uebergaben"] = daten.DatenFehler("nicht_erreichbar")
    r = _get(c, "/oberflaeche/werkbank")
    assert r.status_code == 200 and "Sauerteig erklärt" in r.text and "gerade nicht lesbar" in r.text


def test_uebergaben_englisch(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES)
    a.uebergaben = {"uebergaben": [_ue(schon_uebergeben=True)], "ohne_firma": 0, "nicht_eingerichtet": 0}
    t = c.get("/oberflaeche/werkbank", headers={**H, "cookie": "mk_firma=alpha; sprache=en"}).text
    assert "Waiting for your yes in Sales" in t and "8 minutes" in t and "already handed over once" in t


def test_uebergaben_csp_unveraendert(c, a, monkeypatch):
    monkeypatch.setenv(werkbank.SALES_URL_ENV, SALES)
    a.uebergaben = {"uebergaben": [_ue()], "ohne_firma": 0, "nicht_eingerichtet": 0}
    assert _get(c, "/oberflaeche/werkbank").headers["content-security-policy"] == huelle.CSP


def test_menue_zahl_an_lange_videos(c, a):
    a.uebergaben = {"uebergaben": [_ue(), _ue(id="0123abcd-8888-4888-8888-888888888888")], "ohne_firma": 0,
                    "nicht_eingerichtet": 0}
    t = _get(c, "/oberflaeche/werkbank").text
    assert 'href="/oberflaeche/werkbank" class="aktiv" aria-current="page">Lange Videos <span class="zahl"' in t
    assert ">2</span>" in t
    assert len(a.von("uebergaben")) == 1   # einmal je Seite, Menue und Abschnitt teilen sich das Ergebnis


def test_menue_ohne_zahl_wenn_nicht_lesbar(c, a):
    a.fehler["uebergaben"] = daten.DatenFehler("nicht_erreichbar")
    t = _get(c, "/oberflaeche/werkbank").text
    assert 'aria-current="page">Lange Videos</a>' in t


def test_daten_uebergaben_ruft_die_pult_route(monkeypatch):
    monkeypatch.undo()   # die Attrappe aus conftest weg: hier zaehlt der echte Datenweg
    gesehen = []
    monkeypatch.setattr(werkbank_api, "pult_uebergaben",
                        lambda **w: gesehen.append(w) or {"uebergaben": [{"id": UID}, "kaputt"], "ohne_firma": "x"})
    d = daten.uebergaben("alpha")
    assert d == {"uebergaben": [{"id": UID}], "ohne_firma": 0, "nicht_eingerichtet": 0}
    assert gesehen[0]["mandant"] == "alpha"
