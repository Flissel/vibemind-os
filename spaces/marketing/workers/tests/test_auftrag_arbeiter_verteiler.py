"""Verteiler und Kalender im Auftrags-Arbeiter (Kanaele beliefern, Stufe A) ohne Netz: Fake-API und Fake-Claude."""
import json
import logging

import pytest

from spaces.marketing.workers import auftrag_arbeiter as aa
from spaces.marketing.workers.bild_worker import ApiFehler

PID = "0123abcd-6666-6666-6666-666666666666"
LINK = "https://example.invalid/a"
KANAELE = [{"kanal": "bluesky_post", "mit_medium": False, "grenze": 300, "titel_max": 0, "markdown": False},
           {"kanal": "devto_post", "mit_medium": False, "grenze": 5000, "titel_max": 128, "markdown": True}]
STUECK = {"art": "textbeitrag", "kennung": PID, "marke": "marke-a", "titel": "Neues Angebot",
          "texte": {"titel": "Neues Angebot", "text_lang": "Ein langer Ausgangstext. " * 20,
                    "text_kurz": "Kurzer Ausgangstext."},
          "medium": None, "zeigt_person": False, "link": LINK, "schlagworte": ["#neu"], "kampagne": "Winter",
          "kanaele": KANAELE}
MODELL = json.dumps({"bluesky_post": {"nachricht": "Geheimer Modelltext Bluesky", "betreff": ""},
                     "devto_post": {"nachricht": "Geheimer Modelltext devto", "betreff": "Ein Titel"}})


@pytest.fixture(autouse=True)
def _frisches_gedaechtnis():
    aa.GEMERKT.clear()
    aa.GRENZE_ERREICHT.clear()
    yield
    aa.GEMERKT.clear()
    aa.GRENZE_ERREICHT.clear()


class Vapi:
    def __init__(self, stuecke=(), antworten=None, fehler=None, eintraege=(), kalender=None):
        self._stuecke = [dict(s) for s in stuecke]
        self.antworten = dict(antworten or {})       # kanal -> Antwort von abgeben
        self.fehler = fehler
        self._eintraege = list(eintraege)
        self.kalender = dict(kalender or {})          # Methode -> Antwort
        self.aufrufe = []

    def stuecke(self, limit=5):
        if self.fehler:
            raise self.fehler
        self.aufrufe.append(("stuecke", limit))
        return self._stuecke

    def abgeben(self, art, kennung, kanal, nachricht, betreff):
        self.aufrufe.append(("abgeben", kanal, nachricht, betreff))
        antwort = self.antworten.get(kanal, {"ok": True, "id": "x", "wiederholung": False})
        if isinstance(antwort, list):                 # der Reihe nach, die letzte bleibt
            antwort = antwort.pop(0) if len(antwort) > 1 else antwort[0]
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    def abgeschlossen(self, art, kennung):
        self.aufrufe.append(("abgeschlossen", art, kennung))
        return {"ok": True, "stand": "erledigt"}

    def faellig(self, limit=1):
        if self.fehler:
            raise self.fehler
        self.aufrufe.append(("faellig",))
        return self._eintraege

    def _kal(self, name, *args):
        self.aufrufe.append((name, *args))
        antwort = self.kalender.get(name, {"ok": True})
        if isinstance(antwort, Exception):
            raise antwort
        return antwort

    def bild(self, pid):
        return self._kal("bild", pid)

    def video(self, pid):
        return self._kal("video", pid)

    def newsletter(self, pid):
        return self._kal("newsletter", pid)

    def vermerk(self, pid, satz):
        return self._kal("vermerk", pid, satz)

    def einreichen(self):
        return self._kal("einreichen")

    def aufraeumen(self):
        return self._kal("aufraeumen")

    def namen(self):
        return [a[0] for a in self.aufrufe]

    def abgaben(self):
        return {a[1]: (a[2], a[3]) for a in self.aufrufe if a[0] == "abgeben"}


class Claude:
    def __init__(self, *antworten):
        self.antworten, self.fragen = list(antworten), []

    def __call__(self, system, nachricht):
        self.fragen.append((system, nachricht))
        antwort = self.antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


def runde(vapi, claude, pausen=None):
    return aa.verteiler_runde(vapi, claude, marke=lambda m, t: "Marke: Testmarke",
                              warte=(pausen if pausen is not None else []).append)


def test_verteiler_runde_leer():
    vapi, claude = Vapi(), Claude()
    assert runde(vapi, claude) == "leer"
    assert claude.fragen == [] and vapi.namen() == ["stuecke"]


def test_verteiler_runde_ein_modellaufruf_fuer_alle_kanaele():
    vapi, claude = Vapi([STUECK]), Claude(MODELL)
    assert runde(vapi, claude) == "verteilt"
    assert len(claude.fragen) == 1
    assert "bluesky_post" in claude.fragen[0][0] and "devto_post" in claude.fragen[0][0]
    abgaben = vapi.abgaben()
    assert abgaben["bluesky_post"][0].startswith("Geheimer Modelltext Bluesky")
    assert abgaben["bluesky_post"][1] == "Neues Angebot"          # Kanal ohne Titel: Thema = Titel des Stuecks
    assert abgaben["devto_post"][1] == "Ein Titel"


def test_verteiler_runde_unbrauchbar_fragt_einmal_neu():
    vapi, claude, pausen = Vapi([STUECK]), Claude("Muell", MODELL), []
    assert runde(vapi, claude, pausen) == "verteilt"
    assert len(claude.fragen) == 2 and pausen == [aa.NOCH_EINMAL_PAUSE_S]
    assert vapi.abgaben()["devto_post"][0].startswith("Geheimer Modelltext devto")


def test_verteiler_runde_zweimal_unbrauchbar_nimmt_ersatz():
    vapi, claude = Vapi([STUECK]), Claude("Muell", "noch mehr Muell")
    assert runde(vapi, claude) == "verteilt"
    assert len(claude.fragen) == 2
    assert vapi.abgaben()["bluesky_post"][0].startswith("Kurzer Ausgangstext.")


@pytest.mark.parametrize("fehler", [TimeoutError("weg"), OSError("Tuer zu"), RuntimeError("Budget")])
def test_verteiler_runde_ohne_modell_nimmt_ersatz(fehler):
    vapi, claude = Vapi([STUECK]), Claude(fehler)
    assert runde(vapi, claude) == "verteilt"
    abgaben = vapi.abgaben()
    assert set(abgaben) == {"bluesky_post", "devto_post"}
    assert abgaben["bluesky_post"][0].startswith("Kurzer Ausgangstext.")
    assert abgaben["devto_post"] == (abgaben["devto_post"][0], "Neues Angebot")
    assert abgaben["devto_post"][0].startswith("Ein langer Ausgangstext.")
    assert "abgeschlossen" in vapi.namen()


def test_verteiler_runde_teilweise_ersatz_nur_fuer_fehlende():
    teil = json.dumps({"devto_post": {"nachricht": "Geheimer Modelltext devto", "betreff": "Ein Titel"}})
    vapi = Vapi([STUECK])
    assert runde(vapi, Claude(teil)) == "verteilt"
    abgaben = vapi.abgaben()
    assert abgaben["devto_post"][0].startswith("Geheimer Modelltext devto")
    assert abgaben["bluesky_post"][0].startswith("Kurzer Ausgangstext.")


def test_verteiler_runde_haengt_link_und_ki_zeile_an():
    st = {**STUECK, "zeigt_person": True}
    vapi = Vapi([st])
    assert runde(vapi, Claude(TimeoutError())) == "verteilt"
    for kanal, (nachricht, _) in vapi.abgaben().items():
        assert nachricht.endswith(f"\n{LINK}\nKI-generiert"), kanal
        assert "#neu" in nachricht
        assert len(nachricht) <= {"bluesky_post": 300, "devto_post": 5000}[kanal]


def test_verteiler_runde_hausstil_auch_fuer_modelltext():
    antwort = json.dumps({"bluesky_post": {"nachricht": "Erst das \u2014 dann jenes."},
                          "devto_post": {"nachricht": "Text", "betreff": "Titel"}})
    vapi = Vapi([STUECK])
    runde(vapi, Claude(antwort))
    assert vapi.abgaben()["bluesky_post"][0].startswith("Erst das - dann jenes.")


def test_verteiler_runde_meldet_abgeschlossen_nach_allen_kanaelen():
    vapi = Vapi([STUECK])
    runde(vapi, Claude(MODELL))
    assert vapi.namen() == ["stuecke", "abgeben", "abgeben", "abgeschlossen"]
    assert vapi.aufrufe[-1] == ("abgeschlossen", "textbeitrag", PID)


def test_verteiler_runde_kanal_ohne_ausgangstext_wird_uebersprungen():
    st = {**STUECK, "texte": {"titel": "Neues Angebot", "text_lang": "Lang."}}      # kein text_kurz fuer Bluesky
    vapi = Vapi([st])
    assert runde(vapi, Claude(TimeoutError())) == "verteilt"
    assert set(vapi.abgaben()) == {"devto_post"}


def test_verteiler_runde_absage_der_db_wird_fuer_heute_gemerkt():
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": False, "grund": "Die Nachricht ist leer."}})
    assert runde(vapi, Claude(MODELL)) == "verteilt"
    zweite = Vapi([STUECK])
    assert runde(zweite, Claude(MODELL)) == "verteilt"
    assert set(zweite.abgaben()) == {"devto_post"}                # Bluesky wird nicht erneut versucht


def test_verteiler_runde_alle_kanaele_gemerkt_stueck_wird_uebersprungen():
    vapi = Vapi([STUECK], antworten={k["kanal"]: {"ok": False, "grund": "Die Nachricht ist leer."}
                                     for k in KANAELE})
    runde(vapi, Claude(MODELL))
    anderes = {**STUECK, "kennung": "0123abcd-6666-6666-6666-777777777777"}
    zweite = Vapi([STUECK, anderes])
    assert runde(zweite, Claude(MODELL)) == "verteilt"
    assert ("abgeschlossen", "textbeitrag", anderes["kennung"]) in zweite.aufrufe


def test_verteiler_runde_tagesgrenze_hoert_auf(monkeypatch):
    """Behebungsrunde 2: nach der Absage tagesgrenze merkt sich der Arbeiter die Marke bis zum Tageswechsel
    (Europe/Berlin) und fragt fuer sie das Modell nicht mehr; die Kanaele selbst merkt er nicht (morgen wieder)."""
    monkeypatch.setattr(aa, "_heute", lambda: "2026-12-25")
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": False, "grund": "tagesgrenze"}})
    claude = Claude(MODELL, MODELL)
    assert runde(vapi, claude) == "leer"
    assert vapi.namen() == ["stuecke", "abgeben"]
    assert aa.GEMERKT == set() and aa.GRENZE_ERREICHT == {("2026-12-25", "marke-a")}
    monkeypatch.setattr(aa, "_heute", lambda: "2026-12-26")
    vapi.aufrufe.clear()
    runde(vapi, claude)
    assert len(claude.fragen) == 2 and "abgeben" in vapi.namen()  # neuer Tag: wieder versucht


def test_verteiler_runde_an_der_tagesgrenze_fuenf_takte_ohne_modellaufruf(monkeypatch):
    monkeypatch.setattr(aa, "_heute", lambda: "2026-12-25")
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": False, "grund": "tagesgrenze"}})
    claude = Claude(*([MODELL] * 10))
    runde(vapi, claude)                                             # die erste Absage kostet den einen Aufruf
    vor = len(claude.fragen)
    vapi.aufrufe.clear()
    for _ in range(5):
        assert runde(vapi, claude) == "leer"
    assert len(claude.fragen) == vor and "abgeben" not in vapi.namen()
    andere = {**STUECK, "marke": "marke-b", "kennung": "0123abcd-5555-5555-5555-555555555555"}
    vapi._stuecke = [STUECK, andere]                                # eine andere Marke ist nicht betroffen
    vapi.antworten.clear()
    assert runde(vapi, claude) == "verteilt" and len(claude.fragen) == vor + 1


def test_heute_ist_der_tag_in_berlin(monkeypatch):
    import datetime as dt

    class Uhr(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 25, 23, 30, tzinfo=dt.timezone.utc).astimezone(tz)
    monkeypatch.setattr(aa._dt, "datetime", Uhr)
    assert aa._heute() == "2026-12-26"                              # 23:30 UTC ist in Berlin schon der 26.


def test_verteiler_runde_schon_da_ist_kein_fehler():
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": False, "grund": "schon_da"}})
    assert runde(vapi, Claude(MODELL)) == "verteilt"
    assert "abgeschlossen" in vapi.namen()


def test_verteiler_runde_422_eines_kanals_haelt_die_anderen_nicht_auf():
    vapi = Vapi([STUECK], antworten={"bluesky_post": ApiFehler(422, "nachricht: 1 bis 300 Zeichen")})
    assert runde(vapi, Claude(MODELL)) == "verteilt"
    assert "devto_post" in vapi.abgaben()


@pytest.mark.parametrize("fehler", [ApiFehler(503, "weg"), OSError("Netz"), ApiFehler(401, "Schluessel")])
def test_verteiler_runde_api_fehler_gibt_fehler(fehler):
    assert runde(Vapi(fehler=fehler), Claude()) == "fehler"
    vapi = Vapi([STUECK], antworten={"bluesky_post": ApiFehler(503, "weg")})
    assert runde(vapi, Claude(MODELL)) == "fehler"
    assert "abgeschlossen" not in vapi.namen()


def test_verteiler_runde_loggt_keine_texte(caplog):
    caplog.set_level(logging.DEBUG)
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": False, "grund": "Grund mit Geheimer Modelltext"}})
    runde(vapi, Claude(MODELL))
    runde(Vapi([STUECK]), Claude(TimeoutError("Geheimer Prompt")))
    protokoll = caplog.text
    assert "Geheimer" not in protokoll and "Ausgangstext" not in protokoll and "Neues Angebot" not in protokoll
    assert PID in protokoll and "bluesky_post" in protokoll


def test_takt_fehler_im_verteiler_laesst_auftrag_laufen(monkeypatch):
    class Api:
        def laufend(self):
            return []

        def naechster(self):
            return None

    def kaputt(*a, **kw):
        raise RuntimeError("weg")
    monkeypatch.setattr(aa, "verteiler_runde", kaputt)
    ergebnis = aa.takt(Api(), Vapi(), Claude())
    assert ergebnis["auftrag"] == "leer" and ergebnis["verteiler"] == "fehler: RuntimeError"


def test_takt_fehler_im_auftrag_laesst_verteiler_laufen():
    class Api:
        def laufend(self):
            raise ValueError("kaputt")
    vapi = Vapi([STUECK])
    ergebnis = aa.takt(Api(), vapi, Claude(MODELL), marke=lambda m, t: "", warte=lambda s: None)
    assert ergebnis["auftrag"] == "fehler: ValueError" and ergebnis["verteiler"] == "verteilt"


# ---------------------------------------------------------------- Kalender (Task 4: Bildbeitrag)

POST_BILD = {"id": PID, "marke": "marke-a", "datum": "2026-12-25", "art": "post", "titel": "Titel", "notiz": "",
             "kampagne": "Winter", "bild": "1:1"}
POST_OHNE = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000002", "bild": ""}


def test_kalender_runde_leer():
    vapi = Vapi()
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen() == ["faellig"]


def test_kalender_runde_marke_mit_bild_ruft_bild():
    vapi = Vapi(eintraege=[POST_BILD], kalender={"bild": {"ok": True, "inhalt": "x"}})
    assert aa.kalender_runde(vapi) == "bild"
    assert vapi.aufrufe == [("faellig",), ("bild", PID)]


def test_kalender_runde_marke_ohne_bild_ruft_nichts():
    """Dort wirkt der Textbeitrag aus Task 3 (die API liefert solche Eintraege gar nicht, der Arbeiter prueft mit)."""
    vapi = Vapi(eintraege=[POST_OHNE])
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen() == ["faellig"]


def test_kalender_runde_nicht_eingerichtet_vermerkt_und_bleibt_ruhig(caplog):
    vapi = Vapi(eintraege=[POST_BILD], kalender={"bild": {"ok": False, "grund": "nicht_eingerichtet"}})
    with caplog.at_level(logging.INFO, logger="auftrag_arbeiter"):
        assert aa.kalender_runde(vapi) == "vermerk"
    assert ("vermerk", PID, "bild_nicht_eingerichtet") in vapi.aufrufe
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    # fuer heute gemerkt: der naechste Takt fragt nicht noch einmal
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen().count("bild") == 1


def test_kalender_runde_hoechstens_ein_eintrag():
    zwei = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000003"}
    vapi = Vapi(eintraege=[POST_BILD, zwei], kalender={"bild": {"ok": True, "inhalt": "x"}})
    assert aa.kalender_runde(vapi) == "bild" and vapi.namen().count("bild") == 1


def test_kalender_runde_abgelehnter_eintrag_laesst_den_naechsten_dran():
    zwei = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000003"}
    vapi = Vapi(eintraege=[POST_BILD, zwei], kalender={"bild": ApiFehler(422, "Bildbeitrag: kaputt")})
    assert aa.kalender_runde(vapi) == "fehler"
    assert aa.kalender_runde(vapi) == "fehler"
    assert [a for a in vapi.aufrufe if a[0] == "bild"] == [("bild", PID), ("bild", zwei["id"])]


def test_kalender_runde_api_fehler_gibt_fehler():
    assert aa.kalender_runde(Vapi(fehler=ApiFehler(503, "weg"))) == "fehler"
    assert aa.kalender_runde(Vapi(eintraege=[POST_BILD], kalender={"bild": ApiFehler(503, "weg")})) == "fehler"


def test_kalender_runde_loggt_keine_titel(caplog):
    vapi = Vapi(eintraege=[{**POST_BILD, "titel": "Geheimer Titel", "notiz": "Geheime Notiz"}],
                kalender={"bild": {"ok": False, "grund": "Bildbeitrag: Geheimer Titel"}})
    with caplog.at_level(logging.INFO, logger="auftrag_arbeiter"):
        aa.kalender_runde(vapi)
    assert "Geheim" not in caplog.text


def test_takt_ruft_kalender_nach_verteiler(monkeypatch):
    folge = []
    monkeypatch.setattr(aa, "ein_durchlauf", lambda *a, **kw: folge.append("auftrag") or "leer")
    monkeypatch.setattr(aa, "verteiler_runde", lambda *a, **kw: folge.append("verteiler") or "leer")
    monkeypatch.setattr(aa, "aufraeumen_runde", lambda *a, **kw: "leer")
    monkeypatch.setattr(aa, "kalender_runde", lambda *a, **kw: folge.append("kalender") or "bild")
    monkeypatch.setattr(aa, "einreichen_runde", lambda *a, **kw: "leer")
    assert aa.takt(None, Vapi()) == {"auftrag": "leer", "verteiler": "leer", "aufraeumen": "leer", "kalender": "bild",
                                     "einreichen": "leer"}
    assert folge == ["auftrag", "verteiler", "kalender"]


def test_verteiler_api_kalender_pfade(monkeypatch):
    gesehen = []
    v = aa.VerteilerApi("https://example.invalid", "k")
    monkeypatch.setattr(v, "_anfrage", lambda m, p, d=None: gesehen.append((m, p, d)) or {"eintraege": [1]})
    assert v.faellig() == [1]
    v.bild(PID)
    v.video(PID)
    v.newsletter(PID)
    v.vermerk(PID, "kostenschalter")
    v.einreichen()
    assert gesehen == [("GET", "/kalender/faellig?limit=10", None), ("POST", f"/kalender/{PID}/bild", None),
                       ("POST", f"/kalender/{PID}/video", None), ("POST", f"/kalender/{PID}/newsletter", None),
                       ("POST", f"/kalender/{PID}/vermerk", {"satz": "kostenschalter"}),
                       ("POST", "/kalender/einreichen", None)]


# ---------------------------------------------------------------- Task 5: eigene Reel-Auftraege aufraeumen

def test_takt_raeumt_nach_dem_verteiler_auf(monkeypatch):
    folge = []
    monkeypatch.setattr(aa, "ein_durchlauf", lambda *a, **kw: folge.append("auftrag") or "leer")
    monkeypatch.setattr(aa, "verteiler_runde", lambda *a, **kw: folge.append("verteiler") or "leer")
    monkeypatch.setattr(aa, "aufraeumen_runde", lambda *a, **kw: folge.append("aufraeumen") or "leer")
    monkeypatch.setattr(aa, "kalender_runde", lambda *a, **kw: folge.append("kalender") or "leer")
    monkeypatch.setattr(aa, "einreichen_runde", lambda *a, **kw: folge.append("einreichen") or "leer")
    assert list(aa.takt(None, Vapi())) == ["auftrag", "verteiler", "aufraeumen", "kalender", "einreichen"]
    assert folge == ["auftrag", "verteiler", "aufraeumen", "kalender", "einreichen"]


@pytest.mark.parametrize("antwort, erwartet", [({"ok": True, "fertig": 2}, "fertig"), ({"ok": True, "fertig": 0}, "leer"),
                                               ({"ok": False, "grund": "aus"}, "leer")])
def test_aufraeumen_runde(antwort, erwartet):
    class A:
        def aufraeumen(self):
            return antwort
    assert aa.aufraeumen_runde(A()) == erwartet


def test_aufraeumen_runde_api_fehler_gibt_fehler():
    class A:
        def aufraeumen(self):
            raise aa.ApiFehler(503, "weg")
    assert aa.aufraeumen_runde(A()) == "fehler"


def test_verteiler_api_aufraeumen_pfad(monkeypatch):
    gesehen = []
    v = aa.VerteilerApi("https://example.invalid", "k")
    monkeypatch.setattr(v, "_anfrage", lambda m, p, d=None: gesehen.append((m, p, d)) or {"ok": True})
    v.aufraeumen()
    assert gesehen == [("POST", "/aufraeumen", None)]


# ---------------------------------------------------------------- Task 6: Video, Newsletter, Vermerke, Einreichen

VIDEO_E = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000011", "art": "video", "bild": "4:5"}
NL_E = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000012", "art": "newsletter"}
PODCAST_E = {**POST_BILD, "id": "0123abcd-6666-6666-6666-000000000013", "art": "podcast"}


def test_kalender_runde_video():
    vapi = Vapi(eintraege=[VIDEO_E], kalender={"video": {"ok": True, "auftrag": "a"}})
    assert aa.kalender_runde(vapi) == "video" and ("video", VIDEO_E["id"]) in vapi.aufrufe


def test_kalender_runde_video_kostenschalter_vermerkt():
    vapi = Vapi(eintraege=[VIDEO_E], kalender={"video": {"ok": False, "grund": "kostenschalter"}})
    assert aa.kalender_runde(vapi) == "vermerk"
    assert ("vermerk", VIDEO_E["id"], "kostenschalter") in vapi.aufrufe
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen().count("video") == 1     # heute gemerkt


def test_kalender_runde_newsletter():
    vapi = Vapi(eintraege=[NL_E], kalender={"newsletter": {"ok": True, "inhalt": "i"}})
    assert aa.kalender_runde(vapi) == "newsletter"


def test_kalender_runde_newsletter_ohne_vorlage_vermerkt():
    vapi = Vapi(eintraege=[NL_E], kalender={"newsletter": {"ok": False, "grund": "keine_vorlage"}})
    assert aa.kalender_runde(vapi) == "vermerk"
    assert ("vermerk", NL_E["id"], "keine_vorlage") in vapi.aufrufe


@pytest.mark.parametrize("art", ["podcast", "aktion", "sales", "sonstiges"])
def test_kalender_runde_podcast_nur_vermerk(art):
    vapi = Vapi(eintraege=[{**PODCAST_E, "art": art}])
    assert aa.kalender_runde(vapi) == "vermerk"
    assert vapi.namen() == ["faellig", "vermerk"] and vapi.aufrufe[1][2] == "nicht_automatisch"


def test_kalender_runde_vermerk_schon_da_gilt_als_vermerkt():
    vapi = Vapi(eintraege=[PODCAST_E], kalender={"vermerk": {"ok": False, "grund": "schon_da"}})
    assert aa.kalender_runde(vapi) == "vermerk"
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen().count("vermerk") == 1


def test_kalender_runde_hoechstens_ein_eintrag_ueber_arten():
    vapi = Vapi(eintraege=[PODCAST_E, VIDEO_E, NL_E], kalender={"video": {"ok": True, "auftrag": "a"}})
    assert aa.kalender_runde(vapi) == "vermerk" and vapi.namen() == ["faellig", "vermerk"]
    assert aa.kalender_runde(vapi) == "video" and vapi.namen().count("newsletter") == 0
    assert aa.kalender_runde(vapi) == "newsletter"


def test_kalender_runde_unbekannter_grund_merkt_ohne_vermerk(caplog):
    vapi = Vapi(eintraege=[VIDEO_E], kalender={"video": {"ok": False, "grund": "Tagesgrenze erreicht: geheim"}})
    with caplog.at_level(logging.INFO, logger="auftrag_arbeiter"):
        assert aa.kalender_runde(vapi) == "leer"
    assert "vermerk" not in vapi.namen() and "geheim" not in caplog.text
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen().count("video") == 1


def test_kalender_runde_aus_merkt_nicht():
    vapi = Vapi(eintraege=[VIDEO_E], kalender={"video": {"ok": False, "grund": "aus"}})
    assert aa.kalender_runde(vapi) == "leer"
    assert aa.kalender_runde(vapi) == "leer" and vapi.namen().count("video") == 2


def test_kalender_runde_api_fehler_beim_vermerk_gibt_fehler():
    vapi = Vapi(eintraege=[PODCAST_E], kalender={"vermerk": ApiFehler(503, "weg")})
    assert aa.kalender_runde(vapi) == "fehler"


@pytest.mark.parametrize("antwort, erwartet", [
    ({"ok": True, "inhalt": "i", "fassung": 2}, "eingereicht"), ({"ok": False, "grund": "nicht_faellig"}, "leer"),
    ({"ok": False, "grund": "schoenheit"}, "leer"), ({"ok": False, "grund": "aus"}, "leer"),
    (ApiFehler(503, "weg"), "fehler")])
def test_einreichen_runde(antwort, erwartet):
    assert aa.einreichen_runde(Vapi(kalender={"einreichen": antwort})) == erwartet


def test_verteiler_runde_fremder_link_im_modelltext_nimmt_ersatz():
    """Behebungsrunde 5: eine Modellantwort mit fremder URL oder @-Erwaehnung geht fuer diesen Kanal nie hinaus."""
    antwort = json.dumps({"bluesky_post": {"nachricht": "Hier: https://fremd.example.invalid/x", "betreff": ""},
                          "devto_post": {"nachricht": "Frag @jemand", "betreff": "Titel"}})
    vapi = Vapi([STUECK])
    assert runde(vapi, Claude(antwort, antwort)) == "verteilt"
    abgaben = vapi.abgaben()
    assert abgaben["bluesky_post"][0].startswith("Kurzer Ausgangstext.")
    assert abgaben["devto_post"][0].startswith("Ein langer Ausgangstext.")
    assert not any("fremd.example.invalid/x" in n or "@jemand" in n for n, _ in abgaben.values())


# ---------------------------------------------------------------- Behebungsrunde 8

def test_verteiler_runde_wiederholung_gilt_als_erledigt_bis_zum_tageswechsel(monkeypatch):
    """Ein Treffer der 24-Stunden-Wiederholung legt keinen Auftrag mit eigener quelle an. Der Arbeiter merkt sich den
    Kanal fuer das Stueck bis zum Tageswechsel (ohne neue Spalte geht es nicht anders) und fragt dafuer nicht neu."""
    monkeypatch.setattr(aa, "_heute", lambda: "2026-12-25")
    vapi = Vapi([STUECK], antworten={"bluesky_post": {"ok": True, "id": "x", "wiederholung": True}})
    claude = Claude(MODELL, MODELL)
    assert runde(vapi, claude) == "verteilt"
    assert ("2026-12-25", "textbeitrag", PID, "bluesky_post") in aa.GEMERKT
    assert ("2026-12-25", "textbeitrag", PID, "devto_post") not in aa.GEMERKT
    vapi.aufrufe.clear()
    vapi.antworten["devto_post"] = {"ok": False, "grund": "schon_da"}
    runde(vapi, claude)
    assert "bluesky_post" not in vapi.abgaben()                    # bis morgen nicht neu
    monkeypatch.setattr(aa, "_heute", lambda: "2026-12-26")
    vapi.aufrufe.clear()
    runde(vapi, claude)
    assert "bluesky_post" in vapi.abgaben()


# ---------------------------------------------------------------- Behebungsrunde 3: Gesundheitsport exklusiv

def _freier_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="nur unter Windows bindet SO_REUSEADDR doppelt")
def test_zweiter_arbeiter_bekommt_den_gesundheitsport_unter_windows_nicht():
    """Unter Windows laesst SO_REUSEADDR einen zweiten Prozess denselben Port binden - zwei Arbeiter liefen dann
    still nebeneinander. Der Gesundheitsserver bindet exklusiv; ein zweiter scheitert (hier im selben Prozess, ein
    echter zweiter Prozess bindet ueber denselben Socket-Aufruf)."""
    port = _freier_port()
    erster = aa.Gesundheitsserver(("127.0.0.1", port), aa._Gesundheit)
    try:
        with pytest.raises(OSError):
            aa.Gesundheitsserver(("127.0.0.1", port), aa._Gesundheit).server_close()
        from http.server import HTTPServer             # auch ein gewoehnlicher Server kommt nicht mehr dazwischen
        with pytest.raises(OSError):
            HTTPServer(("127.0.0.1", port), aa._Gesundheit).server_close()
    finally:
        erster.server_close()


def test_gesundheitsserver_nur_unter_windows_anders(monkeypatch):
    from http.server import HTTPServer
    assert issubclass(aa.Gesundheitsserver, HTTPServer)
    if __import__("sys").platform == "win32":
        assert aa.Gesundheitsserver.allow_reuse_address is False
    else:
        assert aa.Gesundheitsserver.allow_reuse_address == HTTPServer.allow_reuse_address


def test_main_startet_den_exklusiven_gesundheitsserver(monkeypatch):
    gebaut = []

    class Halt(Exception):
        pass
    monkeypatch.setattr(aa, "umgebung_laden", lambda: None)
    monkeypatch.setenv("MARKETING_BILD_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("MARKETING_BILD_KEY", "k")
    monkeypatch.setattr(aa, "Gesundheitsserver", lambda adresse, h: gebaut.append(adresse) or
                        type("S", (), {"serve_forever": lambda self: None})())
    monkeypatch.setattr(aa, "takt", lambda api, vapi: (_ for _ in ()).throw(Halt()))
    monkeypatch.setattr(aa.time, "sleep", lambda s: (_ for _ in ()).throw(Halt()))
    with pytest.raises(Halt):
        aa.main()
    assert gebaut == [("127.0.0.1", aa.PORT)]


def test_verteiler_runde_auftrag_ersatz_ist_modelltext_und_wird_geprueft():
    """Zweite Behebungsrunde: der Ersatz eines eigenen Reel-Auftrags stammt aus dessen Beitragstexten, also vom Modell.
    Er geht durch dieselbe Pruefung; faellt er durch, entsteht fuer den Kanal kein Auftrag (wie ohne Ausgangstext)."""
    kan = [{"kanal": "mastodon_post", "mit_medium": True, "grenze": 500, "titel_max": 0, "markdown": False},
           {"kanal": "linkedin_post", "mit_medium": True, "grenze": 3000, "titel_max": 0, "markdown": False}]
    st = {**STUECK, "art": "auftrag", "kanaele": kan,
          "texte": {"titel": "Reel", "text_kurz": "Schau mal t.me/kanal", "text_lang": "Ein ganz normaler Text."}}
    vapi = Vapi([st])
    assert runde(vapi, Claude(Exception("Tuer aus"))) == "verteilt"
    assert list(vapi.abgaben()) == ["linkedin_post"]               # mastodon nimmt text_kurz: fremd, also nichts


def test_verteiler_runde_ersatz_anderer_arten_bleibt_wie_er_ist():
    st = {**STUECK, "texte": {**STUECK["texte"], "text_kurz": "Mehr: t.me/kanal"}}
    vapi = Vapi([st])
    runde(vapi, Claude(Exception("Tuer aus")))
    assert "bluesky_post" in vapi.abgaben()                         # Kalender-Notiz eines Menschen, kein Modelltext


def test_stand_fragt_die_api_des_arbeiters(monkeypatch, capsys):
    """Zweite Behebungsrunde: `python -m spaces.marketing.workers.auftrag_arbeiter --stand` fragt mit Adresse und
    Schluessel des Arbeiters GET /stand und druckt nur, was die Route liefert (Namen und Zaehlungen)."""
    gefragt = []
    monkeypatch.setattr(aa, "umgebung_laden", lambda: None)
    monkeypatch.setenv("MARKETING_BILD_URL", "https://127.0.0.1:1")
    monkeypatch.setenv("MARKETING_BILD_KEY", "k")
    monkeypatch.setattr(aa.VerteilerApi, "_anfrage", lambda self, methode, pfad, rumpf=None:
                        gefragt.append((self.PRAEFIX + pfad, methode)) or {"verteiler": "aus", "marken": {}})
    assert aa.stand_zeigen() == 0
    assert gefragt == [("/api/verteiler/arbeiter/stand", "GET")]
    aus = capsys.readouterr().out
    assert '"verteiler": "aus"' in aus and "k" not in aus.replace("marken", "").replace("verteiler", "")


@pytest.mark.parametrize("grund", ["fremder_link", "ki_zeile_fehlt"])
def test_verteiler_runde_inhaltsabsage_merkt_den_kanal_ohne_neuen_modellaufruf(grund, caplog):
    """Haertung 1: die neue Absage der API wie die bestehenden - Kanal fuer heute gemerkt, kein Dauerversuch, kein
    Modellaufruf je Takt; im Protokoll das feste Wort, nicht "db"."""
    nein = {"ok": False, "grund": grund}
    vapi = Vapi([STUECK], antworten={k["kanal"]: nein for k in STUECK["kanaele"]})
    claude = Claude(MODELL)
    with caplog.at_level("WARNING"):
        runde(vapi, claude)
    assert f"({grund})" in caplog.text
    fragen = len(claude.fragen)
    assert runde(vapi, claude) == "leer" and len(claude.fragen) == fragen == 1


def test_verteiler_runde_trennt_punkt_vor_grossem_wort_vor_der_abgabe():
    """Haertung 2/1: "es.Info" waere am Server fremd. Der Arbeiter setzt ein Leerzeichen nach dem Punkt - im
    Modelltext und im Ersatz -, ausser in der eigenen Adresse."""
    modell = json.dumps({"bluesky_post": {"nachricht": "Das war es.Info folgt morgen.", "betreff": ""}})
    st = {**STUECK, "texte": {**STUECK["texte"], "text_lang": "Neu ist die App.Link und mehr."}}
    vapi = Vapi([st])
    runde(vapi, Claude(modell))
    abgaben = vapi.abgaben()
    assert abgaben["bluesky_post"][0].startswith("Das war es. Info folgt morgen.")
    assert all("es.Info" not in n and "App.Link" not in n for n, _ in abgaben.values())
    assert any("App. Link" in n for n, _ in abgaben.values())
    assert all(LINK in n for n, _ in abgaben.values())



# ---------------------------------------------------------------- Haertung 2: Absage wegen des Inhalts

EIN_KANAL = {**STUECK, "kanaele": [KANAELE[0]]}
FREMD = {"ok": False, "grund": "fremder_link"}


@pytest.mark.parametrize("grund", ["fremder_link", "ki_zeile_fehlt"])
def test_inhaltsabsage_einmal_mit_dem_festen_ersatztext(grund):
    """Lehnt der Server den Modelltext wegen des Inhalts ab, versucht der Arbeiter es in derselben Runde einmal mit
    dem festen Ersatztext - ohne neuen Modellaufruf."""
    vapi, claude = Vapi([EIN_KANAL], antworten={"bluesky_post": [{"ok": False, "grund": grund},
                                                                 {"ok": True, "id": "x", "wiederholung": False}]}), \
        Claude(MODELL)
    assert runde(vapi, claude) == "verteilt"
    versuche = [a for a in vapi.aufrufe if a[0] == "abgeben"]
    assert len(versuche) == 2 and len(claude.fragen) == 1
    assert versuche[0][2].startswith("Geheimer Modelltext") and "Geheimer Modelltext" not in versuche[1][2]
    assert aa.GEMERKT == set()


def test_inhaltsabsage_auch_fuer_den_ersatz_wird_vermerkt_und_nicht_wiederholt():
    """Faellt auch der Ersatz durch, vermerkt der Arbeiter den Kanal fuer heute und geht weiter: keine Schleife, kein
    Modellaufruf je Takt."""
    vapi, claude = Vapi([EIN_KANAL], antworten={"bluesky_post": FREMD}), Claude(MODELL)
    assert runde(vapi, claude) == "leer"
    assert [a[0] for a in vapi.aufrufe].count("abgeben") == 2
    assert vapi.namen()[-1] == "abgeschlossen"
    for _ in range(3):
        assert runde(vapi, claude) == "leer"
    assert [a[0] for a in vapi.aufrufe].count("abgeben") == 2 and len(claude.fragen) == 1


def test_inhaltsabsage_fuer_den_ersatz_selbst_versucht_nicht_noch_einmal():
    """War schon der erste Text der Ersatz (Modell unbrauchbar), gibt es keinen zweiten Versuch mit demselben Text."""
    vapi, claude = Vapi([EIN_KANAL], antworten={"bluesky_post": FREMD}), Claude("kein json", "kein json")
    assert runde(vapi, claude) == "leer"
    assert [a[0] for a in vapi.aufrufe].count("abgeben") == 1
    assert len(aa.GEMERKT) == 1


def test_andere_absage_versucht_keinen_ersatz():
    vapi, claude = Vapi([EIN_KANAL], antworten={"bluesky_post": {"ok": False, "grund": "zu_lang"}}), Claude(MODELL)
    runde(vapi, claude)
    assert [a[0] for a in vapi.aufrufe].count("abgeben") == 1 and len(aa.GEMERKT) == 1
