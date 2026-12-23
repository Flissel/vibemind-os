"""Kurzform (Stufe B): ein Reel aus dem Konzept in einem Aufruf an die Werkbank-API, ohne Modell."""
from copy import deepcopy

from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers import werkbank_kurzform
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, F, FakeApi, Fragen,  # noqa: F401 - Fixture
                                                                   rendern_fake, sprechen_fake, werk, wirft, zeile)
from spaces.marketing.workers.werkbank_api import WerkbankApi
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf
from spaces.marketing.workers.werkbank_kurzform import SATZ_LAENGE, SATZ_UNBAUBAR, hinweis_fehlend

AID = "0123abcd-1111-4222-8333-444455556666"
REEL = {"thema": "Sauerteig", "kurzvideo": KONZEPT}


class KurzApi(FakeApi):
    """Wie FakeApi, dazu die Route der Kurzform: zeichnet auf und gibt die Zahl der Szenen zurueck. Mit `fehler`
    wirft sie diese Ausnahme (wie der Client bei einer Fehlerantwort der API)."""

    fehler = None

    def kurzform(self, aid, gliederung, szenen):
        self._("kurzform", aid=aid, gliederung=gliederung, szenen=szenen)
        if self.fehler is not None:
            raise self.fehler
        return len(szenen)


def test_client_kurzform_schickt_gliederung_und_szenen_in_einem_aufruf():
    api = WerkbankApi("https://vm", "k")
    gerufen = []

    def anfrage(methode, pfad, daten=None):
        gerufen.append((methode, pfad, daten))
        return {"szenen": 2}

    api._anfrage = anfrage
    g = {"titel": "T", "stufen": [{"name": "Kurzvideo", "szenen": [{"kurz": "a"}, {"kurz": "b"}]}]}
    s = [{"kurz": "a", "sprechtext": "Eins.", "bild": {"schritte": []}, "vorgabe": []}] * 2
    assert api.kurzform(AID, g, s) == 2
    assert gerufen == [("POST", f"/{AID}/kurzform", {"gliederung": g, "szenen": s})]


# --- Verzweigung im Arbeiter ------------------------------------------------------------------------------------

def test_ist_reel_nur_mit_kurzvideo_in_der_eingabe():
    assert wa._ist_reel(werk(eingabe=REEL)) is True
    assert wa._ist_reel(werk(eingabe={"thema": "T", "kurzvideo": None})) is True     # die Pruefung meldet es dann
    assert wa._ist_reel(werk()) is False
    assert wa._ist_reel(werk(eingabe=None)) is False
    assert wa._ist_reel(werk(eingabe=["kurzvideo"])) is False


def test_figur_gross_wie_beim_render(monkeypatch):
    # ohne Erklaer-Rahmen nie gross; mit Rahmen (und vorhandenen Figurbildern) die erste und letzte Szene
    assert [wa._figur_gross_fuer(werk(eingabe=REEL))(nr, 3) for nr in (1, 2, 3)] == [False, False, False]
    monkeypatch.setattr(wa.video_slides, "figur_dateien", lambda figur: True)
    w = werk(eingabe={**REEL, "stil": "erklaer"})
    assert [wa._figur_gross_fuer(w)(nr, 3) for nr in (1, 2, 3)] == [True, False, True]


def test_reel_ruft_nie_das_modell(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    modell = wirft(AssertionError("Modellweg beruehrt"))
    F["kontext"] = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Kontext beruehrt"))
    api = KurzApi([werk(eingabe=REEL)])
    assert ein_durchlauf(api, fragen=modell, **F) == "gliederung"
    (aufruf,) = api.rufe("kurzform")
    assert len(aufruf["szenen"]) == 2 and api.zaehlt("aufruf") == 0 and api.zaehlt("gliederung") == 0
    assert aufruf["aid"] == AID_A and aufruf["gliederung"]["stufen"][0]["name"] == "Kurzvideo"
    namen = [n for n, _ in api.log]
    assert "weiter" in namen[:namen.index("kurzform")] and "selbst" in namen[namen.index("kurzform"):]
    assert api.rufe("hinweis") == []                    # alle Bilder da: kein Hinweis
    # zweiter Durchlauf: Werk text_ok, Szene 2 faellt nach geplant -> aufgegeben mit REEL_SATZ, Modell nie
    api.werke = [werk(eingabe=REEL, stand="text_ok", szenen=[zeile(1, stand="fertig"), zeile(2)])]
    assert ein_durchlauf(api, fragen=modell, **F) != "fehler"   # _schritt faengt Ausnahmen: ein Modellruf hiesse "fehler"
    assert [a["grund"] for a in api.rufe("szene_aufgegeben")] == [REEL_SATZ] and api.zaehlt("aufruf") == 0
    # dritter Durchlauf: die Szene ist aufgegeben, sie wird nicht noch einmal gemeldet
    ein_durchlauf(api, fragen=modell, **F)
    assert api.zaehlt("szene_aufgegeben") == 1 and api.zaehlt("aufruf") == 0


def test_reel_szene_einmal_aufgegeben_auch_wenn_die_meldung_scheitert(F):
    class Scheitert(KurzApi):
        def szene_aufgegeben(self, sid, grund, wunsch):
            self._("szene_aufgegeben", sid=sid, grund=grund, wunsch=wunsch)
            raise ApiFehler(404, "weg")                 # endgueltig: wird nicht nachgemeldet
    api = Scheitert([werk(eingabe=REEL, stand="text_ok", szenen=[zeile(1, stand="fertig"), zeile(2)])])
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)
    assert [a["grund"] for a in api.rufe("szene_aufgegeben")] == [REEL_SATZ] and api.zaehlt("aufruf") == 0


def test_reel_vor_budget_und_deckel(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL, aufrufe=999)])               # am Deckel
    wa._gedaechtnis(api)["budget_bis"] = float("inf")              # in der Budget-Pause
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)
    assert api.zaehlt("kurzform") == 1 and api.zaehlt("frist") == 0 and api.rufe("hinweis") == []


def test_reel_fehler_haelt_die_gliederung_an(F, tmp_path, monkeypatch):
    (bilder_anlegen(tmp_path, monkeypatch) / "c.png").unlink()
    api = KurzApi([werk(eingabe=REEL)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == ["Abschnitt 2: Das Bild probe/c.png gibt es nicht."]
    assert api.rufe("kurzform") == []
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)          # geparkt: kein zweiter Versuch
    assert api.zaehlt("gliederung_aufgegeben") == 1


def test_reel_unbaubar_wird_aufgegeben_statt_abzubrechen(F, tmp_path, monkeypatch):
    # Pruefung und Bildfolge widersprechen sich (bauen wirft ValueError): neutraler Satz, kein Absturz des Durchlaufs
    bilder_anlegen(tmp_path, monkeypatch)

    def bauen(auftrag, kurzvideo):
        raise ValueError("Abschnitt 1: interner Text")
    monkeypatch.setattr(werkbank_kurzform, "bauen", bauen)
    api = KurzApi([werk(eingabe=REEL)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == [SATZ_UNBAUBAR]
    assert SATZ_UNBAUBAR == "Das Konzept lässt sich nicht bauen."
    assert api.rufe("kurzform") == [] and api.zaehlt("aufruf") == 0


def test_reel_motive_ersatzbild_und_hinweis(F, tmp_path, monkeypatch):
    # Abschnitt 1 erstes Bild und Abschnitt 2 Bild d als motiv -> hinweis kurzform_bilder_fehlen, n=2
    bilder_anlegen(tmp_path, monkeypatch)
    konzept = deepcopy(KONZEPT)
    a1, a2 = konzept["abschnitte"][0], konzept["abschnitte"][1]
    del a1["datei"]
    a1["motiv"] = "Ein Teig ruht in einer Schuessel auf dem Tisch."
    del a2["weitere"][0]["datei"]
    a2["weitere"][0]["motiv"] = "Ein frisches Brot liegt auf einem Brett."
    api = KurzApi([werk(eingabe={**REEL, "kurzvideo": konzept})])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "gliederung"
    (aufruf,) = api.rufe("kurzform")
    schritte = aufruf["szenen"][0]["bild"]["schritte"]
    assert schritte[0]["vorlage"] == "avatar" and "probe/d.png" not in [s.get("datei") for s in schritte]
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen",
                                    "satz": hinweis_fehlend(2)}]


def test_hinweis_fehlend_einzahl_und_mehrzahl():
    assert hinweis_fehlend(1) == ("1 Bild aus einem Motiv fehlt. An seiner Stelle spricht die Figur, oder das Bild "
                                  "davor bleibt stehen.")
    assert hinweis_fehlend(3) == ("3 Bilder aus Motiven fehlen. An ihrer Stelle spricht die Figur, oder das Bild "
                                  "davor bleibt stehen.")


def test_reel_api_409_wartet_422_gibt_auf(F, tmp_path, monkeypatch):   # KurzApi.kurzform wirft ApiFehler
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL)])
    api.fehler = ApiFehler(409, "nicht dran")
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "wartet"
    assert api.zaehlt("kurzform") == 1 and api.rufe("gliederung_aufgegeben") == [] and api.zaehlt("selbst") == 1
    api.fehler = ApiFehler(422, "Szene 2: zu viele Schritte.")
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == [
        "Die Werkbank nahm die Szene nicht an: Szene 2: zu viele Schritte."]
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)          # geparkt: kein dritter Versuch
    assert api.zaehlt("kurzform") == 2 and api.zaehlt("aufruf") == 0 and api.rufe("hinweis") == []


def test_reel_api_5xx_ist_ein_fehler_des_schritts(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL)])
    api.fehler = ApiFehler(503, "kurz weg")
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert api.rufe("gliederung_aufgegeben") == []                  # voruebergehend: der naechste Durchlauf versucht es
    api.fehler = None
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "gliederung"


def test_auftrag_ohne_kurzvideo_wie_bisher(F):
    api = KurzApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    assert api.rufe("kurzform") == [] and api.zaehlt("gliederung") == 1


def test_ton_neu_eines_reels_spricht_im_takt(F):
    gerufen = []
    F["sprechen"] = lambda text, stimme, ordner, **kw: gerufen.append(kw) or sprechen_fake(text, stimme, ordner)
    z = zeile(2, stand="wird_erzeugt", format="hoch", sprechtext="Eins zwei drei.", variante=1,
              layout_versatz=-1, vorgabe=[{"nr": 1}],
              bild={"schritte": [{"vorlage": "bildszene", "datei": "probe/a.png", "ab_satz": 0}]})
    api = KurzApi([werk(eingabe=REEL, stand="text_ok", szenen=[zeile(1, stand="fertig"), z])],
                  nehmen={AID_A: z})
    gerendert = []
    F["rendern"] = lambda szene, *a: gerendert.append(szene) or rendern_fake(szene, *a)
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "clip"
    assert gerufen[0]["takt"] is True and gerendert[0]["format"] == "hoch" and gerendert[0]["variante"] == 0
    assert api.zaehlt("szene_aufgegeben") == 0 and api.zaehlt("aufruf") == 0


def _laenge(F, *dauern):
    """Ein fertiges Reel mit Szenen dieser Dauern einmal zusammenfuegen; gibt die Hinweise und die Zahl der
    Aufrufe von fertigstellen zurueck."""
    zusammen = []
    F["fertigstellen"] = lambda api, w: zusammen.append(w) or "video"
    szenen = [zeile(i, stand="fertig", dauer_s=d) for i, d in enumerate(dauern, start=1)]
    api = KurzApi([werk(eingabe=REEL, stand="text_ok", szenen=szenen, alle_fertig=True)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "video"
    return api.rufe("hinweis"), len(zusammen)


def test_reel_laenge_weicht_ab_hinweis(F):   # alle_fertig, fertigstellen=lambda api, w: "video"
    hinweise, zusammen = _laenge(F, 25, 25)     # 50 s bei 30 s im Konzept -> Hinweis, kein Neubau
    assert hinweise == [{"aid": AID_A, "key": "kurzform_laenge", "satz": SATZ_LAENGE.format(ist=50, soll=30)}]
    assert zusammen == 1
    assert _laenge(F, 15, 15) == ([], 1)        # genau 30 s: kein Hinweis
    assert _laenge(F, 18.4, 18.4) == ([], 1)    # 36,8 s: weniger als ein Viertel daneben
    hinweise, _ = _laenge(F, 10.6, 10.6)        # 21,2 s: mehr als ein Viertel zu kurz
    assert [h["satz"] for h in hinweise] == [SATZ_LAENGE.format(ist=21, soll=30)]


def test_laenge_ohne_kurzvideo_kein_hinweis(F):
    F["fertigstellen"] = lambda api, w: "video"
    szenen = [zeile(i, stand="fertig", dauer_s=99) for i in (1, 2)]
    api = KurzApi([werk(stand="text_ok", szenen=szenen, alle_fertig=True)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "video"
    assert api.rufe("hinweis") == []
