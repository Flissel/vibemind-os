"""Kurzform (Stufe B): ein Reel aus dem Konzept in einem Aufruf an die Werkbank-API, ohne Modell."""
import io
import wave
from copy import deepcopy
from datetime import date

import pytest

from spaces.marketing.claw import ton_dienst
from spaces.marketing.claw.werkbank_grenzen import REEL_SATZ
from spaces.marketing.workers import kurzform_probe, video_stimme
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers import werkbank_kurzform
from spaces.marketing.workers.video_stimme import StimmeFehler, Stimmen, ZaehlerFehler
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

    # Bildauftraege (Stufe C): hier entsteht nie ein Bild; jedes bestellte Motiv ist gescheitert
    motiv_zeilen = ()

    def motive_anlegen(self, aid, motive):
        self._("motive_anlegen", aid=aid, motive=motive)
        self.motiv_zeilen = [{**m, "id": f"m{m['abschnitt']}-{m['bild']}", "stand": "gescheitert"} for m in motive]
        return len(motive)

    def motive(self, aid):
        self._("motive", aid=aid)
        return {"motive": list(self.motiv_zeilen), "frist_abgelaufen": True, "vergeben": True}

    def motive_erledigt(self, aid, ids):
        self._("motive_erledigt", aid=aid, ids=list(ids))
        return len(ids)

    def motiv_holen(self, aid, name, ziel):
        raise AssertionError("kein fertiges Bild")

    def motive_abschliessen(self, aid):
        raise AssertionError("nichts offen")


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

def test_nach_der_kurzform_wird_im_selben_durchlauf_keine_szene_genommen(F, tmp_path, monkeypatch):
    """Befund aus dem echten Nachweis: im Durchlauf, der die Szenen anlegt, kennt der Stand des Werks noch keine
    Szene. Wurde dort schon Szene 1 genommen, hielt _takt_fuer sie fuer die letzte (ENDHALT_S mitten im Reel). Der
    Stand ist nach der Kurzform veraltet; erst der naechste Durchlauf liest ihn neu."""
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL)], nehmen={AID_A: zeile(1, stand="text_ok")})
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "gliederung"
    assert api.zaehlt("kurzform") == 1
    assert api.zaehlt("szene_nehmen") == 0 and api.zaehlt("szene_clip") == 0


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
        "Die Werkbank nahm das Reel nicht an: Szene 2: zu viele Schritte."]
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


def test_saetze_der_kurzform_route_wortgleich():
    assert wa.SATZ_KURZFORM_ABGELEHNT == "Die Werkbank nahm das Reel nicht an: {grund}"
    assert wa.SATZ_KURZFORM_DATENBANK == ("Die Datenbank nimmt das Reel gerade nicht an. Die Werkbank versucht es "
                                          "weiter.")


def test_reel_api_422_ohne_grund_endet_sauber(F, tmp_path, monkeypatch):
    bilder_anlegen(tmp_path, monkeypatch)
    api = KurzApi([werk(eingabe=REEL)])
    api.fehler = ApiFehler(422, None)
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == ["Die Werkbank nahm das Reel nicht an:"]


def test_reel_api_503_parkt_nichts_ein_hinweis_je_auftrag(F, tmp_path, monkeypatch):
    """Die Route antwortet bei einem Fehler der Datenbank 503 (KURZFORM_DB_FEHLER): nichts geparkt, der naechste
    Durchlauf versucht es wieder; einmal je Auftrag der Hinweis kurzform_datenbank, damit es nicht still bleibt. Ein
    zweites Werk im selben Durchlauf laeuft weiter."""
    bilder_anlegen(tmp_path, monkeypatch)
    aid_b = "0123abcd-2222-4222-8333-444455556666"
    api = KurzApi([werk(eingabe=REEL), werk(aid=aid_b, stand="text_ok", szenen=[zeile(1, stand="clip_wartet")])])
    api.fehler = ApiFehler(503, "Die Datenbank hat das Reel gerade nicht angenommen.")
    for _ in range(2):
        ein_durchlauf(api, fragen=wirft(AssertionError()), **F)
    assert api.zaehlt("kurzform") == 2                                   # jeder Durchlauf versucht es
    assert api.rufe("gliederung_aufgegeben") == [] and api.rufe("szene_aufgegeben") == []
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_datenbank", "satz": wa.SATZ_KURZFORM_DATENBANK}]
    arbeit_b = [n for n, a in api.log if isinstance(a, dict) and a.get("aid") == aid_b]
    assert len(arbeit_b) >= 2                                            # das zweite Werk lief in beiden Durchlaeufen
    api.fehler = None
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "gliederung"
    assert api.zaehlt("hinweis") == 1


LANGFORM_AUFRUFE = ["arbeit", "selbst", "weiter", "naechster", "arbeit", "weiter", "aufruf", "weiter", "gliederung",
                    "selbst", "szene_nehmen"]


def test_auftrag_ohne_kurzvideo_wie_bisher(F):
    # dieselbe Aufzeichnung wie die Tests der Langform (FakeApi): jeder zusaetzliche Aufruf faellt hier auf
    api = KurzApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    lang = FakeApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(lang, fragen=Fragen(), **F) == "gliederung"
    assert [n for n, _ in api.log] == LANGFORM_AUFRUFE
    assert api.log == lang.log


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


def test_reel_laenge_ganze_sekunden_ohne_komma(F, monkeypatch):
    # sekunden als 30.0 im Konzept: im Hinweis steht "30", nicht "30.0"; ein Bruchteil bleibt stehen
    monkeypatch.setitem(REEL, "kurzvideo", {**KONZEPT, "sekunden": 30.0})
    (h,), _ = _laenge(F, 25, 25)
    assert h["satz"] == "Das Video ist 50 Sekunden lang, das Konzept nennt 30. Neu gebaut wird es deshalb nicht."
    monkeypatch.setitem(REEL, "kurzvideo", {**KONZEPT, "sekunden": 30.5})
    (h,), _ = _laenge(F, 25, 25)
    assert "das Konzept nennt 30.5." in h["satz"]


# --- Schalter "nur lokal" fuer die Stimme (WERKBANK_STIMME_NUR_LOKAL) ---------------------------------------------

TEIG = "Der Teig ruht ueber Nacht. Am Morgen wird er geformt."
LOKAL = "http://127.0.0.1:8138"


@pytest.fixture
def ohne_stimm_umgebung(monkeypatch):
    for name in ("WERKBANK_STIMME_NUR_LOKAL", "WERKBANK_STIMME", "WERKBANK_ELEVENLABS_TAG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(video_stimme, "DIENST", LOKAL)


def _szene():
    """Ein Werk mit einer Szene, die jetzt gesprochen wuerde (vor dem Nehmen text_ok, genommen wird_erzeugt)."""
    z = zeile(3, stand="wird_erzeugt", sprechtext=TEIG, bild={"schritte": [{"vorlage": "titel", "ab_satz": 0,
                                                                           "zeile": "Brot", "unterzeile": "Teig"}]})
    return z, FakeApi([werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok")], nehmen={AID_A: z})


class Zaehler:
    """Tageszaehler-Fake: `stand` wie angegeben (Vorgabe: heute nichts gezaehlt), mit `kaputt` werfen Lesen und
    Pruefen ZaehlerFehler; jedes Lesen und jede Buchung wird aufgezeichnet."""

    def __init__(self, stand=(0, False), kaputt=False):
        self._stand, self.kaputt, self.gebucht, self.gelesen = stand, kaputt, [], []

    def stand(self):
        self.gelesen.append("stand")
        if self.kaputt:
            raise ZaehlerFehler("kaputt")
        return self._stand

    def schreibbar(self):
        self.gelesen.append("schreibbar")
        if self.kaputt:
            raise ZaehlerFehler("kaputt")

    def buchen(self, *a):
        self.gebucht.append(a)


TAG = date(2026, 12, 23)
SCHLUESSEL_NUR_LOKAL = "stimme_nur_lokal_2026_12_23"


def _aufzeichnend(gerufen):
    def sprechen(text, stimme, ordner, **kw):
        gerufen.append(kw)
        return sprechen_fake(text, stimme, ordner)
    return sprechen


def test_nur_lokal_liest_den_schalter_bei_jedem_aufruf(monkeypatch):
    assert wa.NUR_LOKAL_ENV == "WERKBANK_STIMME_NUR_LOKAL"
    monkeypatch.delenv(wa.NUR_LOKAL_ENV, raising=False)
    assert wa.nur_lokal() is False
    for wert, an in ((" 1 ", True), ("1", True), ("0", False), ("ja", False), ("", False), ("11", False)):
        monkeypatch.setenv(wa.NUR_LOKAL_ENV, wert)
        assert wa.nur_lokal() is an, wert


def test_ohne_schalter_kein_senden(F, ohne_stimm_umgebung):
    gerufen = []
    F["sprechen"] = _aufzeichnend(gerufen)
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "clip"
    assert gerufen == [{"aussprache": {}}]                     # wortgleich wie bisher: kein senden
    assert api.rufe("hinweis") == []


def test_schalter_an_lokal_senden(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    gerufen = []
    F["sprechen"] = _aufzeichnend(gerufen)
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "clip"
    assert gerufen[0]["senden"] is kurzform_probe.lokal_senden
    assert gerufen == [{"aussprache": {}, "senden": kurzform_probe.lokal_senden}]
    assert api.zaehlt("szene_clip") == 1 and api.rufe("hinweis") == []


def _wartet_ohne_nehmen(F, zaehler=None):
    gerufen = []
    F["sprechen"] = _aufzeichnend(gerufen)
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), tageszaehler=zaehler, heute=lambda: TAG, **F) == "wartet"
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": SCHLUESSEL_NUR_LOKAL, "satz": wa.SATZ_NUR_LOKAL}]
    assert api.rufe("szene_nehmen") == [] and gerufen == [] and api.rufe("szene_fehler") == []
    return api


def test_satz_nur_lokal_wortgleich():
    assert wa.SATZ_NUR_LOKAL == ("Die Werkbank soll nur lokal sprechen, aber der Sprech-Dienst liegt nicht auf diesem "
                                 "Rechner oder die bezahlte Stimme ist direkt eingestellt. Gesprochen wird nichts.")


def test_schalter_an_dienst_nicht_lokal_wartet(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    api = _wartet_ohne_nehmen(F)
    ein_durchlauf(api, fragen=wirft(AssertionError()), heute=lambda: TAG, **F)    # derselbe Tag: kein zweiter Hinweis
    assert api.zaehlt("hinweis") == 1 and api.rufe("szene_nehmen") == []
    ein_durchlauf(api, fragen=wirft(AssertionError()), heute=lambda: date(2026, 12, 24), **F)   # naechster Tag: wieder
    assert [h["key"] for h in api.rufe("hinweis")] == [SCHLUESSEL_NUR_LOKAL, "stimme_nur_lokal_2026_12_24"]
    assert api.rufe("szene_nehmen") == []


def test_schalter_an_dienst_nicht_lokal_fragt_den_dienst_nie(F, ohne_stimm_umgebung, monkeypatch):
    """Schalter an, Sprech-Dienst nicht auf diesem Rechner: die Sperre kommt vor der Bereitschaftspruefung, also geht
    keine Anfrage hinaus (die eingespritzte Pruefung zeichnet auf). Mit lokalem Dienst wird sie wie bisher gefragt."""
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    gefragt = []
    _wartet_ohne_nehmen(dict(F, stimme_bereit=lambda: gefragt.append("bereit") or True))
    assert gefragt == []
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()),
                         stimme_bereit=lambda: gefragt.append("bereit") or True, **F) == "clip"
    assert gefragt == ["bereit"]


def test_schalter_an_bezahlte_stimme_direkt_wartet(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(wa, "direkt_elevenlabs", lambda: True)
    zaehler = Zaehler()
    _wartet_ohne_nehmen(F, zaehler)
    assert zaehler.gebucht == []                                     # auch kein "begonnen" des direkten Wegs


def test_schalter_an_direkt_ueber_die_umgebung_wartet(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setenv("WERKBANK_STIMME", "elevenlabs")
    zaehler = Zaehler()
    _wartet_ohne_nehmen(F, zaehler)
    assert zaehler.gebucht == []


def test_schalter_an_ohne_wartende_szene_kein_hinweis(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    api = FakeApi([werk(stand="text_ok", szenen=[zeile(1, stand="fertig"), zeile(2, stand="clip_wartet")])])
    ein_durchlauf(api, fragen=wirft(AssertionError()), **F)
    assert api.rufe("hinweis") == [] and api.rufe("szene_nehmen") == []


def test_schalter_an_fremde_stimme_bricht_ab(F, ohne_stimm_umgebung, monkeypatch):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    gesendet = []
    monkeypatch.setattr(video_stimme, "_post",
                        lambda n, url=None: gesendet.append(n) or (200, {"X-Ton-Engine": "fremd"}, b""))
    F["sprechen"] = lambda text, stimme, ordner, senden=None, **kw: senden({"text": text})
    zaehler = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), tageszaehler=zaehler, **F) == "fehler"
    assert gesendet == [{"text": TEIG, "engine": "chatterbox"}]      # ueber lokal_senden, nicht an senden=None
    assert api.rufe("szene_fehler") == [{"sid": z["id"], "grund": "Die Szene ließ sich nicht sprechen (StimmeFehler)."}]
    assert api.rufe("szene_clip") == [] and api.rufe("hochladen") == [] and zaehler.gebucht == []


def _wav() -> bytes:
    puffer = io.BytesIO()
    with wave.open(puffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 2400)
    return puffer.getvalue()


@pytest.fixture
def bezahlt_verboten(monkeypatch):
    """Jeder bezahlte Sprechweg wirft (und zeichnet auf); die gemeinsame Aussprache-Liste ist leer."""
    beruehrt = []

    def bezahlt(*a, **k):
        beruehrt.append(a)
        raise AssertionError("bezahlte Stimme beruehrt")
    monkeypatch.setattr(video_stimme, "_post_elevenlabs", bezahlt)
    monkeypatch.setattr(ton_dienst, "sprechen_elevenlabs", bezahlt)
    monkeypatch.setattr(ton_dienst, "aussprache_laden", lambda: {})
    return beruehrt


def _echt(F, zaehler):
    """Ein Durchlauf mit dem echten szene_sprechen (Sendeweg gefaelscht), ohne Netz und ohne Dienstpruefung."""
    return dict(F, sprechen=wa.szene_sprechen, stimme_bereit=lambda: True, tageszaehler=zaehler,
                stimmen=lambda: Stimmen(None, False))


def test_schalter_an_echtes_sprechen_erreicht_die_bezahlte_stimme_nie(F, ohne_stimm_umgebung, monkeypatch,
                                                                       bezahlt_verboten):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    gesendet = []
    monkeypatch.setattr(video_stimme, "_post",
                        lambda n, url=None: gesendet.append(n) or (200, {"X-Ton-Engine": "chatterbox"}, _wav()))
    zaehler = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **_echt(F, zaehler)) == "clip"
    assert len(gesendet) == 2 and {n["engine"] for n in gesendet} == {"chatterbox"}
    assert bezahlt_verboten == [] and zaehler.gebucht == []
    assert api.rufe("szene_clip")[0]["engine"] == "chatterbox"


def test_schalter_an_ausfall_meldung_des_dienstes_bucht_nichts(F, ohne_stimm_umgebung, monkeypatch,
                                                                bezahlt_verboten):
    # der Dienst meldet den Ausfall der bezahlten Stimme (502): ohne Schalter wird das gebucht, mit Schalter nicht
    monkeypatch.setattr(video_stimme, "_post",
                        lambda n, url=None: (502, {"X-Ton-Engine-Fehler": "aus"}, b""))
    ohne = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **_echt(F, ohne)) == "fehler"
    assert [b[0] for b in ohne.gebucht] == ["sprechen"]                     # so war es bisher
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    mit = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **_echt(F, mit)) == "fehler"
    assert mit.gebucht == [] and bezahlt_verboten == [] and api.zaehlt("szene_fehler") == 1
    assert api.rufe("szene_clip") == [] and api.rufe("hochladen") == []


# --- Fix-Runde 1: kein Zaehler der bezahlten Stimme mit Schalter; ein trotzdem bezahlter Satz wird gebucht -----------

@pytest.mark.parametrize("an", [False, True])
def test_tagesgrenze_der_bezahlten_stimme_haelt_lokales_sprechen_nicht_an(F, ohne_stimm_umgebung, monkeypatch, an):
    if an:
        monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    gerufen = []
    F["sprechen"] = _aufzeichnend(gerufen)
    zaehler = Zaehler(stand=(40, True))                    # der Dienst sprach heute schon 40 Saetze bezahlt
    z, api = _szene()
    ergebnis = ein_durchlauf(api, fragen=wirft(AssertionError()), tageszaehler=zaehler, heute=lambda: TAG, **F)
    if an:
        assert ergebnis == "clip" and len(gerufen) == 1 and api.zaehlt("szene_clip") == 1
        assert zaehler.gelesen == [] and zaehler.gebucht == [] and api.rufe("hinweis") == []
    else:                                                  # wie bisher
        assert ergebnis == "tagesgrenze" and gerufen == [] and api.rufe("szene_nehmen") == []
        assert api.rufe("hinweis") == [{"aid": AID_A, "key": "elevenlabs_tag_2026_12_23_g40",
                                        "satz": wa.SATZ_TAGESGRENZE.format(n=40)}]


@pytest.mark.parametrize("an", [False, True])
def test_kaputter_zaehler_haelt_lokales_sprechen_nicht_an(F, ohne_stimm_umgebung, monkeypatch, an):
    if an:
        monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    gerufen = []
    F["sprechen"] = _aufzeichnend(gerufen)
    zaehler = Zaehler(kaputt=True)
    z, api = _szene()
    ergebnis = ein_durchlauf(api, fragen=wirft(AssertionError()), tageszaehler=zaehler, heute=lambda: TAG, **F)
    if an:
        assert ergebnis == "clip" and len(gerufen) == 1 and zaehler.gelesen == [] and api.rufe("hinweis") == []
    else:                                                  # wie bisher: die Szene wartet mit dem Zaehler-Hinweis
        assert ergebnis == "wartet" and gerufen == [] and api.rufe("szene_nehmen") == []
        assert api.rufe("hinweis") == [{"aid": AID_A, "key": "elevenlabs_zaehler_2026_12_23",
                                        "satz": wa.SATZ_ZAEHLER}]


def test_lokal_senden_markiert_nur_den_bezahlt_gesprochenen_satz(monkeypatch):
    # Merkmal fuer den Arbeiter; was die Probe sieht (Satz, elevenlabs), bleibt gleich
    for engine, bezahlt in (("elevenlabs", True), ("fremd", False), ("", False)):
        monkeypatch.setattr(video_stimme, "_post", lambda n, url=None, e=engine: (200, {"X-Ton-Engine": e}, b""))
        with pytest.raises(StimmeFehler) as fehler:
            kurzform_probe.lokal_senden({"text": TEIG})
        assert getattr(fehler.value, kurzform_probe.BEZAHLT_GESPROCHEN) is bezahlt
        assert fehler.value.grund == kurzform_probe.SATZ_FREMDE_STIMME and fehler.value.elevenlabs is bezahlt
    monkeypatch.setattr(video_stimme, "_post", lambda n, url=None: (502, {"X-Ton-Engine-Fehler": "aus"}, b""))
    assert kurzform_probe.lokal_senden({"text": TEIG})[0] == 502                    # Ausfall: kein Merkmal, kein Wurf


def test_schalter_an_bezahlter_satz_wird_gebucht_und_benannt(F, ohne_stimm_umgebung, monkeypatch, bezahlt_verboten):
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    gesendet = []
    monkeypatch.setattr(video_stimme, "_post",
                        lambda n, url=None: gesendet.append(n) or (200, {"X-Ton-Engine": "elevenlabs"}, _wav()))
    zaehler = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **_echt(F, zaehler)) == "fehler"
    assert len(gesendet) == 1 and gesendet[0]["engine"] == "chatterbox"      # kein zweiter Satz
    assert zaehler.gebucht == [("sprechen", "0123abcd", 3, "dienst", "fehler")] and zaehler.gelesen == []
    assert api.rufe("szene_fehler") == [{"sid": z["id"], "grund": wa.SATZ_BEZAHLT_TROTZ_SCHALTER}]
    assert wa.SATZ_BEZAHLT_TROTZ_SCHALTER == ("Der Sprech-Dienst hat trotz Schalter mit der bezahlten Stimme "
                                              "gesprochen. Die Szene ist angehalten.")
    assert api.rufe("szene_clip") == [] and api.rufe("hochladen") == [] and bezahlt_verboten == []


def test_ohne_schalter_merkmal_wie_bisher(F, ohne_stimm_umgebung):
    # ohne Schalter zaehlt das Merkmal nicht: allgemeiner Satz, Buchung wie jeder Ausfall ueber den Dienst
    fehler = StimmeFehler("x", elevenlabs=True)
    setattr(fehler, kurzform_probe.BEZAHLT_GESPROCHEN, True)

    def scheitert(text, stimme, ordner, **_):
        raise fehler
    zaehler = Zaehler()
    z, api = _szene()
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), tageszaehler=zaehler, heute=lambda: TAG,
                         **{**F, "sprechen": scheitert}) == "fehler"
    assert api.rufe("szene_fehler") == [{"sid": z["id"], "grund": "Die Szene ließ sich nicht sprechen (StimmeFehler)."}]
    assert zaehler.gebucht == [("sprechen", "0123abcd", 3, "dienst", "fehler")]


def test_laenge_ohne_kurzvideo_kein_hinweis(F):
    F["fertigstellen"] = lambda api, w: "video"
    szenen = [zeile(i, stand="fertig", dauer_s=99) for i in (1, 2)]
    api = KurzApi([werk(stand="text_ok", szenen=szenen, alle_fertig=True)])
    assert ein_durchlauf(api, fragen=wirft(AssertionError()), **F) == "video"
    assert api.rufe("hinweis") == []
