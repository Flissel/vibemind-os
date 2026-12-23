"""Bild-Arbeiter: Bilder aus Motiven fuer Kurzvideos (Plan 2026-12-23-kurzvideo-bilder-aus-motiven, Task 4).
Nur Fakes - keine echte Bilderzeugung, keine echte API."""
import io
import json

import pytest
from PIL import Image

from spaces.marketing.claw import bild_comfy, bild_prompt
from spaces.marketing.tests.test_bild_worker import (AUFTRAG, IDEEN_AUFTRAG, REEL_BILD, Api, Comfy, ReelApi,
                                                     ReelPrompt, _nie)
from spaces.marketing.workers import bild_worker as bw

MID = "7e57f00d-0000-0000-0000-000000000000"
MOTIV = {"id": MID, "auftrag": "a11ce000-0000-0000-0000-000000000000", "abschnitt": 3, "bild": 1,
         "motiv": "Hände kneten Teig auf einem Holztisch.", "fassung": 2, "versuch": 1}


@pytest.fixture(autouse=True)
def _start_zustand(monkeypatch):
    monkeypatch.setattr(bw, "START", {"arbeiter": None, "dienste": None})
    monkeypatch.setattr(bw, "ZULETZT", {"art": None})
    monkeypatch.delenv("MARKETING_BILDMODELL", raising=False)
    monkeypatch.delenv("MARKETING_BILD_ZEITLIMIT_S", raising=False)
    monkeypatch.delenv("BILD_SELBSTPRUEFUNG", raising=False)


class MotivPrompt(ReelPrompt):
    """Der echte motiv_prompt (reine Zeichenkette), Selbstpruefung ueber die Urteile des Fakes."""
    def __init__(self, urteile=None):
        super().__init__(urteile)
        self.motive = []

    def motiv_prompt(self, motiv):
        self.motive.append(motiv)
        return bild_prompt.motiv_prompt(motiv)


class MotivApi:
    """Fake der Arbeiter-Routen /api/werkbank/arbeiter/motiv/... (mid = Motiv-ID bei weiter/bild/fehler)."""
    def __init__(self, motiv=None):
        self.motiv, self.log = motiv, []
        self.weiter_fehler, self.hochladen_fehler = None, None

    def naechster(self):
        m, self.motiv = self.motiv, None
        self.log.append(("naechster",))
        return m

    def weiter(self, mid):
        self.log.append(("weiter", mid))
        if self.weiter_fehler:
            raise self.weiter_fehler
        return True

    def bild(self, mid, platz, daten, format="jpg"):
        if self.hochladen_fehler:
            raise self.hochladen_fehler
        with Image.open(io.BytesIO(daten)) as b:
            self.log.append(("bild", mid, platz, b.format, b.size, len(daten)))
        return f"m03-1-2-{len(self.log)}.jpg"

    def fehler(self, mid, befund):
        self.log.append(("fehler", mid, list(befund)))
        return {"ok": True}


def _durchlauf(api=None, reel=None, motiv=None, comfy=None, prompt=None, **mehr):
    return bw.ein_durchlauf(api or Api(None), comfy or Comfy(), prompt or MotivPrompt(), starten=lambda: None,
                            reel=reel, motiv=motiv, **mehr)


def test_prompt_ohne_markenstil():
    p = bild_prompt.motiv_prompt("  Hände kneten Teig.  ")
    assert p == ("Hände kneten Teig. natürliches Foto, natürliches Licht, echte Farben, "
                 "editorial quality, high detail, no text, no letters, no words, no logos, no watermark")
    assert "Bildstil" not in p and bild_prompt.BILDSTIL_STANDARD not in p
    assert bild_prompt.MOTIV_STIL == "natürliches Foto, natürliches Licht, echte Farben"


def test_prompt_kuerzt_lange_motive():
    p = bild_prompt.motiv_prompt("x" * 900 + ".")
    assert p.startswith("x" * bild_prompt.REEL_IDEE_MAX + ". ") and "x" * (bild_prompt.REEL_IDEE_MAX + 1) not in p


def test_reihenfolge_der_drei_arten(monkeypatch):
    monkeypatch.setattr(bw, "_bildstil", lambda auftrag: "")
    api, comfy, prompt = Api(dict(AUFTRAG)), Comfy(), MotivPrompt()
    reel, motiv = ReelApi(bild=dict(REEL_BILD)), MotivApi(dict(MOTIV))
    lauf = dict(comfy=comfy, prompt=prompt, api=api, reel=reel, motiv=motiv)
    # Newsletter da -> Newsletter; weder Reel noch Motiv werden gefragt
    assert _durchlauf(**lauf) == "fertig"
    assert reel.log == [] and motiv.log == []
    # Newsletter leer, Reel-Bild da -> Reel; Motiv nie gefragt
    assert _durchlauf(**lauf) == "reel_bild"
    assert motiv.log == []
    # beide leer, Motiv da -> Motiv
    assert _durchlauf(**lauf) == "motiv_bild"
    assert motiv.log[0] == ("naechster",)
    # alles leer
    assert _durchlauf(**lauf) == "leer"
    assert motiv.log[-1] == ("naechster",)
    # ohne motiv= -> "leer" wie bisher
    assert _durchlauf(api=Api(None), reel=ReelApi()) == "leer"
    assert _durchlauf() == "leer"


def test_reel_ideen_vor_motiv(monkeypatch):
    monkeypatch.setattr(bw, "_bildstil", lambda auftrag: "")
    monkeypatch.setattr(bw.reel_ideen, "shim_fragen", lambda s, n: json.dumps(["eins", "zwei", "drei"]))
    monkeypatch.setattr(bw.reel_ideen, "ollama_fragen", _nie)
    motiv = MotivApi(dict(MOTIV))
    assert _durchlauf(reel=ReelApi(ideen_auftrag=dict(IDEEN_AUFTRAG)), motiv=motiv) == "ideen"
    assert motiv.log == []


def test_ohne_reel_api_kommt_das_motiv_nach_dem_newsletter(monkeypatch):
    motiv = MotivApi(dict(MOTIV))
    assert _durchlauf(api=Api(dict(AUFTRAG)), motiv=motiv) == "fertig"
    assert motiv.log == []
    monkeypatch.setattr(bw, "_bildstil", _nie)                      # das Motiv fragt nie den Bildstil der Marke
    assert _durchlauf(motiv=motiv) == "motiv_bild"


def test_motiv_864_x_1536_und_hochgeladen(monkeypatch):
    monkeypatch.setattr(bw, "_bildstil", _nie)                      # kein Bildstil der Marke
    motiv, comfy, prompt = MotivApi(dict(MOTIV)), Comfy(), MotivPrompt()
    assert _durchlauf(motiv=motiv, comfy=comfy, prompt=prompt) == "motiv_bild"
    assert comfy.masse == [(864, 1536)]
    assert comfy.flux2 == [(bild_prompt.motiv_prompt(MOTIV["motiv"]), [])]   # Vorgabemodell, ohne Referenzen
    assert prompt.motive == [MOTIV["motiv"]] and prompt.reel == []
    hoch = [e for e in motiv.log if e[0] == "bild"]
    assert len(hoch) == 1
    _, mid, platz, fmt, groesse, laenge = hoch[0]
    assert (mid, platz, fmt, groesse) == (MID, "m031", "JPEG", (864, 1536)) and laenge <= 1024 * 1024
    i_bild = motiv.log.index(hoch[0])
    assert motiv.log[i_bild - 1] == ("weiter", MID)                  # Vergabe vor dem Hochladen verlaengert
    assert motiv.log[1] == ("weiter", MID)                           # und vor dem Erzeugen
    assert not any(e[0] == "fehler" for e in motiv.log)


def test_motiv_platz_traegt_motiv_als_alt(monkeypatch):
    monkeypatch.setattr(bw, "_bildstil", _nie)
    gesehen = []
    echt = bw._bilder

    def bilder(api, aid, arbeit, *rest):
        gesehen.extend(arbeit)
        return echt(api, aid, arbeit, *rest)
    monkeypatch.setattr(bw, "_bilder", bilder)
    lang = {**MOTIV, "motiv": "y" * 300, "abschnitt": 12, "bild": 0}
    assert _durchlauf(motiv=MotivApi(lang)) == "motiv_bild"
    platz = gesehen[0][0]
    assert platz.id == "m120" and platz.alt == "y" * 200 and platz.verhaeltnis == "9:16"
    masse = (platz.anzeige_breite, platz.anzeige_hoehe, platz.erzeug_breite, platz.erzeug_hoehe)
    assert masse == (864, 1536, 864, 1536)


def test_motiv_verlaengert_die_frist_waehrend_der_erzeugung(monkeypatch):
    import time as _zeit
    monkeypatch.setattr(bw, "HALTEN_TAKT_S", 0.01)

    class Langsam(Comfy):
        def erzeugen(self, prompt, b, h, seed, zeitlimit_s=300):
            _zeit.sleep(0.1)
            return super().erzeugen(prompt, b, h, seed, zeitlimit_s=zeitlimit_s)
    motiv = MotivApi(dict(MOTIV))
    assert _durchlauf(motiv=motiv, comfy=Langsam()) == "motiv_bild"
    assert len([e for e in motiv.log if e == ("weiter", MID)]) >= 3


def test_motiv_ohne_bild_meldet_fehler():
    motiv, comfy = MotivApi(dict(MOTIV)), Comfy()
    urteile = [(False, "Schrift im Bild")] * bw.VERSUCHE_JE_PLATZ
    assert _durchlauf(motiv=motiv, comfy=comfy, prompt=MotivPrompt(urteile)) == "motiv_fehler"
    assert len(comfy.masse) == bw.VERSUCHE_JE_PLATZ                  # gleiche Zahl der Versuche wie beim Reel
    assert motiv.log[-1] == ("fehler", MID, ["m031: Schrift im Bild"])
    assert not any(e[0] == "bild" for e in motiv.log)


def test_motiv_endgueltiger_comfy_fehler_im_wortlaut():
    motiv = MotivApi(dict(MOTIV))
    comfy = Comfy(fehler=bild_comfy.ComfyFehler(bild_comfy.MODELL_FEHLT))
    assert _durchlauf(motiv=motiv, comfy=comfy) == "motiv_fehler"
    assert motiv.log[-1] == ("fehler", MID, [bild_comfy.MODELL_FEHLT])


def test_motiv_hochladen_422_ist_fehler_mit_grund():
    motiv = MotivApi(dict(MOTIV))
    motiv.hochladen_fehler = bw.ApiFehler(422, "Kein gueltiges JPEG")
    assert _durchlauf(motiv=motiv) == "motiv_fehler"
    assert motiv.log[-1] == ("fehler", MID, ["m031: Kein gueltiges JPEG"])


@pytest.mark.parametrize("stelle", ["weiter", "hochladen"])
@pytest.mark.parametrize("code,erwartet", [(409, "verworfen"), (404, "verworfen"), (503, "frist"), (500, "frist")])
def test_motiv_api_409_verworfen_500_frist(stelle, code, erwartet):
    motiv = MotivApi(dict(MOTIV))
    fehler = bw.ApiFehler(code, "Motiv nimmt nichts")
    if stelle == "weiter":
        motiv.weiter_fehler = fehler
    else:
        motiv.hochladen_fehler = fehler
    assert _durchlauf(motiv=motiv) == erwartet
    assert not any(e[0] == "fehler" for e in motiv.log)


def test_motiv_voruebergehend_wartet_auf_die_frist():
    motiv = MotivApi(dict(MOTIV))
    assert _durchlauf(motiv=motiv, comfy=Comfy(fehler=bild_comfy.ComfyVoruebergehend("Zeitlimit"))) == "frist"
    assert not any(e[0] == "fehler" for e in motiv.log)


@pytest.mark.parametrize("kaputt", [{"motiv": "   "}, {"motiv": None}, {"abschnitt": None}, {"bild": "x"}])
def test_motiv_ohne_text_oder_nummer_ist_fehler_ohne_erzeugung(kaputt):
    motiv, comfy = MotivApi({**MOTIV, **kaputt}), Comfy()
    assert _durchlauf(motiv=motiv, comfy=comfy) == "motiv_fehler"
    assert comfy.masse == [] and comfy.flux2 == []
    art, mid, befund = motiv.log[-1]
    assert (art, mid) == ("fehler", MID) and len(befund) == 1 and befund[0]


def _lauf(art, motiv):
    """Ein Takt mit frischen Fakes; art: newsletter, ideen, reel oder leer."""
    bw.ZULETZT["art"] = None
    bw.START.update({"arbeiter": None, "dienste": None})
    api = Api(dict(AUFTRAG) if art == "newsletter" else None)
    reel = ReelApi(ideen_auftrag=dict(IDEEN_AUFTRAG) if art == "ideen" else None,
                   bild=dict(REEL_BILD) if art == "reel" else None)
    comfy = Comfy()
    kw = {} if motiv is None else {"motiv": motiv}
    erg = bw.ein_durchlauf(api, comfy, MotivPrompt(), starten=lambda: None, reel=reel, **kw)
    return erg, api.log, reel.log, comfy.masse, comfy.flux2, comfy.frei


@pytest.mark.parametrize("art", ["newsletter", "ideen", "reel", "leer"])
def test_ohne_motiv_ein_durchlauf_wie_bisher(monkeypatch, art):
    monkeypatch.setattr(bw, "_bildstil", lambda auftrag: "")
    monkeypatch.setattr(bw.reel_ideen, "shim_fragen", lambda s, n: json.dumps(["eins", "zwei", "drei"]))
    monkeypatch.setattr(bw.reel_ideen, "ollama_fragen", _nie)
    ohne = _lauf(art, None)
    assert ohne[0] == {"newsletter": "fertig", "ideen": "ideen", "reel": "reel_bild", "leer": "leer"}[art]
    # leere Motiv-Warteschlange: Newsletter und Reel sehen genau dieselben Aufrufe, das Ergebnis bleibt
    leer = MotivApi(None)
    assert _lauf(art, leer) == ohne
    assert leer.log == ([("naechster",)] if art == "leer" else [])


def test_motiv_api_routen(monkeypatch):
    echt = bw.MotivApi("https://vm.example/", "k")
    assert isinstance(echt, bw.ArbeiterApi)
    assert echt.basis + echt.PRAEFIX == "https://vm.example/api/werkbank/arbeiter/motiv"
    assert echt.quelle is None and echt.vorlage is None and echt.fertig is None and echt.zurueck is None
    rufe = []
    antworten = {"/naechster": {"motiv": {"id": MID}}, f"/{MID}/weiter": {"ok": True},
                 f"/{MID}": {"name": "m03-1-2-1.jpg"}, f"/{MID}/fehler": {"ok": True}}

    def post(pfad, daten=None, roh=None, typ="application/json"):
        rufe.append((pfad, daten, roh, typ))
        return antworten[pfad]
    monkeypatch.setattr(echt, "_post", post)
    assert echt.naechster() == {"id": MID}
    assert echt.weiter(MID) is True
    assert echt.bild(MID, "m031", b"\xff\xd8\xff") == "m03-1-2-1.jpg"
    echt.fehler(MID, ["Schrift im Bild", "z" * 900])
    assert rufe[1][0] == f"/{MID}/weiter"
    assert rufe[2] == (f"/{MID}", None, b"\xff\xd8\xff", "image/jpeg")
    assert rufe[3][0] == f"/{MID}/fehler" and rufe[3][1] == {"befund": ["Schrift im Bild", "z" * 500]}
    antworten["/naechster"] = {"motiv": None}
    assert echt.naechster() is None


def test_main_baut_die_motiv_api(monkeypatch):
    class Halt(BaseException):
        pass
    gesehen = {}

    def durchlauf(api, **kw):
        gesehen.update(api=api, **kw)
        raise Halt

    class KeinServer:
        def __init__(self, *_a):
            pass

        def serve_forever(self):
            pass
    monkeypatch.setattr(bw, "umgebung_laden", lambda: None)
    monkeypatch.setattr(bw, "HTTPServer", KeinServer)              # nie den Gesundheits-Port belegen
    monkeypatch.setattr(bw, "ein_durchlauf", durchlauf)
    monkeypatch.setenv("MARKETING_BILD_URL", "https://vm.example")
    monkeypatch.setenv("MARKETING_BILD_KEY", "test-schluessel")
    with pytest.raises(Halt):
        bw.main()
    motiv, reel = gesehen["motiv"], gesehen["reel"]
    assert type(motiv) is bw.MotivApi and type(reel) is bw.ReelApi and type(gesehen["api"]) is bw.ArbeiterApi
    assert (motiv.basis, motiv.schluessel) == (reel.basis, reel.schluessel) == ("https://vm.example", "test-schluessel")
