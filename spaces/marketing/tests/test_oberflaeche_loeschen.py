"""Marketing-Oberflaeche, Loeschen (105): Reels und Podcast-Folgen endgueltig loeschen, einzeln mit Rueckfrage
und alle fehlgeschlagenen auf einmal. Loeschen kostet nichts und steht darum NICHT hinter dem Kosten-Schalter.
Ohne Datenbank: daten.* sind Attrappen, die Datenwege werden gegen gefaelschte Pult-Funktionen geprueft. Alle
Firmen, Titel und Texte sind erfunden; geloescht wird in keinem Test etwas."""
from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import loeschen as api_loeschen
from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import bestellen, daten, huelle, loeschen

KEY = "test-ui-schluessel"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha", "aktiv": True}]
R_OFFEN, R_ARBEIT, R_FERTIG = ("aaaaaaaa-1111-4111-8111-111111111111", "aaaaaaaa-2222-4222-8222-222222222222",
                               "aaaaaaaa-3333-4333-8333-333333333333")
R_FEHLER, R_ABGEBROCHEN, R_ARCHIV = ("aaaaaaaa-4444-4444-8444-444444444444", "aaaaaaaa-5555-4555-8555-555555555555",
                                     "aaaaaaaa-6666-4666-8666-666666666666")
F_OFFEN, F_ARBEIT, F_FERTIG = ("bbbbbbbb-1111-4111-8111-111111111111", "bbbbbbbb-2222-4222-8222-222222222222",
                               "bbbbbbbb-3333-4333-8333-333333333333")
F_FEHLER, F_ABGEBROCHEN = "bbbbbbbb-4444-4444-8444-444444444444", "bbbbbbbb-5555-4555-8555-555555555555"
ALPHA = {"mk_firma": "alpha"}
EN = {"mk_firma": "alpha", "sprache": "en"}


class Attrappe:
    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.fehler: dict[str, daten.DatenFehler] = {}
        self.firmen = list(FIRMEN)
        self.antwort: dict = {"ok": True, "grund": "", "dateien_entfernt": 2, "sales_behaelt": False}
        self.anzahl = 3
        self.stand: list[dict] = []
        self.bei_sales: set[str] = set()      # Reels, deren Datei bei Sales bleibt (video_sales_behaelt)
        self.beim_nochmal = None              # laeuft im Augenblick von reel_nochmal ("gleichzeitig" geloescht)
        self.nochmal_fehler: daten.DatenFehler | None = None
        self.archiv_fehler: daten.DatenFehler | None = None   # nur das Lesen des Archivs scheitert
        self.reels = [
            {"id": R_OFFEN, "titel": "Probe-Reel offen", "status": "offen", "art": "bilder", "briefing": {}},
            {"id": R_ARBEIT, "titel": "Probe-Reel in Arbeit", "status": "in_arbeit", "art": "bilder", "briefing": {}},
            {"id": R_FERTIG, "titel": "Probe-Reel", "status": "fertig", "art": "bilder", "briefing": {},
             "datei": "vid-0123abcd-probe.mp4"},
            {"id": R_FEHLER, "titel": "Probe-Reel Fehler", "status": "fehler", "art": "bilder", "briefing": {},
             "befund_text": "Der Bau hat zu lange gedauert."},
            {"id": R_ABGEBROCHEN, "titel": "Probe-Reel abgebrochen", "status": "abgebrochen", "art": "bilder",
             "briefing": {}}]
        self.archiv = [{"id": R_ARCHIV, "titel": "Probe-Reel alt", "status": "fertig", "art": "bilder",
                        "briefing": {}, "archiviert": True}]
        self.folgen = [
            {"id": F_OFFEN, "titel": "Probe-Folge offen", "status": "offen"},
            {"id": F_ARBEIT, "titel": "Probe-Folge in Arbeit", "status": "in_arbeit"},
            {"id": F_FERTIG, "titel": "Probe-Folge", "status": "fertig", "datei": "pod-0123abcd-probe.mp3"},
            {"id": F_FEHLER, "titel": "Probe-Folge Fehler", "status": "fehler", "befund": "Stimme fehlt."},
            {"id": F_ABGEBROCHEN, "titel": "Probe-Folge abgebrochen", "status": "abgebrochen"}]

    def einsetzen(self, monkeypatch):
        def mach(name, holen):
            def f(*werte):
                self.aufrufe.append((name, *werte))
                if name in self.fehler:
                    raise self.fehler[name]
                return holen(*werte)
            monkeypatch.setattr(daten, name, f)
        mach("firmen", lambda: self.firmen)
        mach("uebergaben", lambda m: {"uebergaben": [], "ohne_firma": 0, "nicht_eingerichtet": 0})
        mach("bilder", lambda m: [])
        mach("material", lambda: {"videos": []})
        mach("reels", self._reels)
        mach("podcast", lambda m: self.folgen)
        mach("geteilt", lambda m, art: self.stand)
        mach("reel_loeschen", lambda m, aid: self.antwort)
        mach("folge_loeschen", lambda m, aid: self.antwort)
        mach("reels_aufraeumen", lambda m: self.anzahl)
        mach("folgen_aufraeumen", lambda m: self.anzahl)
        mach("reels_bleiben_bei_sales", lambda m: set(self.bei_sales))
        mach("reel_nochmal", self._nochmal)

    def _reels(self, m, archiv):
        if archiv and self.archiv_fehler is not None:
            raise self.archiv_fehler
        return self.archiv if archiv else self.reels

    def _nochmal(self, m, aid, wunsch):
        if self.beim_nochmal is not None:
            self.beim_nochmal()
        if self.nochmal_fehler is not None:
            raise self.nochmal_fehler
        return "cccccccc-1111-4111-8111-111111111111"

    def namen(self) -> list[str]:
        return [x[0] for x in self.aufrufe]

    def von(self, name: str) -> list[tuple]:
        return [x[1:] for x in self.aufrufe if x[0] == name]


@pytest.fixture
def a(monkeypatch):
    """Kosten-Schalter AUS (Vorgabe): Loeschen muss trotzdem gehen."""
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.delenv(bestellen.SCHALTER_ENV, raising=False)
    attrappe = Attrappe()
    attrappe.einsetzen(monkeypatch)
    return attrappe


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, werte, cookies=None, csrf=True, **kopf):
    formular = {"csrf": huelle.csrf_marke(), **werte} if csrf else dict(werte)
    return c.post(pfad, headers={**H, "cookie": _keks(cookies), **kopf}, data=formular, follow_redirects=False)


def _keks(cookies: dict | None) -> str:
    return "; ".join(f"{n}={w}" for n, w in (cookies or ALPHA).items())


def _seite(c, pfad, cookies=None) -> str:
    r = c.get(pfad, headers={**H, "cookie": _keks(cookies)})
    assert r.status_code == 200
    return r.text


def _bloecke(html: str) -> list[str]:
    """Die Loeschen-Aufklapper der Seite (einzeln und Sammelknopf)."""
    return re.findall(r'<details class="aufklapp loeschen[^"]*">.*?</details>', html, re.S)


def _ziel(aid: str, art: str = "reels") -> str:
    return f'action="/oberflaeche/{art}/{aid}/loeschen"'


# --- Reels: Knopf je Karte --------------------------------------------------------------------------

def test_reels_loeschen_nur_bei_nicht_laufenden(c, a):
    fertig = _seite(c, "/oberflaeche/reels?reiter=fertig")
    assert _ziel(R_FERTIG) in fertig
    fehler = _seite(c, "/oberflaeche/reels?reiter=fehler")
    assert _ziel(R_FEHLER) in fehler and _ziel(R_ABGEBROCHEN) in fehler
    arbeit = _seite(c, "/oberflaeche/reels?reiter=arbeit")
    assert _ziel(R_OFFEN) not in arbeit and _ziel(R_ARBEIT) not in arbeit
    # laufende behalten nur Abbrechen
    assert f'action="/oberflaeche/reels/{R_OFFEN}/abbrechen"' in arbeit
    assert not _bloecke(arbeit)


def test_reels_archiviertes_fertiges_hat_loeschen(c, a):
    archiv = _seite(c, "/oberflaeche/reels?reiter=archiv")
    assert _ziel(R_ARCHIV) in archiv
    assert re.search(_ziel(R_ARCHIV) + r'[^>]*>.*?name="reiter" value="archiv"', archiv, re.S)


def test_reels_formular_traegt_den_reiter(c, a):
    fehler = _seite(c, "/oberflaeche/reels?reiter=fehler")
    assert re.search(_ziel(R_FEHLER) + r'[^>]*>.*?name="reiter" value="fehler".*?</form>', fehler, re.S)
    fertig = _seite(c, "/oberflaeche/reels?reiter=fertig")
    assert re.search(_ziel(R_FERTIG) + r'[^>]*>.*?name="reiter" value="fertig".*?</form>', fertig, re.S)


def test_reels_loeschen_ist_bei_schalter_aus_nicht_gesperrt(c, a):
    seite = _seite(c, "/oberflaeche/reels?reiter=fertig")
    (block,) = _bloecke(seite)
    assert "<summary>Löschen</summary>" in block and "Wirklich löschen?" in block
    assert '<button type="submit" class="gefahr">Endgültig löschen</button>' in block
    assert "disabled" not in block and "Kosten-Schalter" not in block
    assert 'name="csrf"' in block


@pytest.mark.parametrize("status, hinweis", [("offen", True), ("angenommen", True), ("abgelehnt", False)])
def test_hinweis_sales_nur_bei_laufendem_teilen(c, a, status, hinweis):
    a.stand = [{"auftrag": R_FERTIG, "kanal": "email", "status": status, "angelegt": "2026-11-20"}]
    (block,) = _bloecke(_seite(c, "/oberflaeche/reels?reiter=fertig"))
    assert ("Die Datei bei Sales bleibt" in block) is hinweis


def test_hinweis_sales_nur_fuer_die_eigene_id(c, a):
    a.stand = [{"auftrag": R_ARCHIV, "kanal": "email", "status": "offen", "angelegt": "2026-11-20"}]
    (block,) = _bloecke(_seite(c, "/oberflaeche/reels?reiter=fertig"))
    assert "Die Datei bei Sales bleibt" not in block


# --- Reels: POST einzeln ----------------------------------------------------------------------------

def test_reel_loeschen_schuetzt_wie_die_anderen_formulare(c, a):
    pfad = f"/oberflaeche/reels/{R_FEHLER}/loeschen"
    assert c.post(pfad, data={"csrf": huelle.csrf_marke()}, follow_redirects=False).status_code == 401
    assert _post(c, pfad, {"reiter": "fehler"}, csrf=False).status_code == 403
    assert _post(c, pfad, {"reiter": "fehler"}, **{"Sec-Fetch-Site": "cross-site"}).status_code == 403
    a.firmen = []
    assert _post(c, pfad, {"reiter": "fehler"}).status_code == 422
    assert "reel_loeschen" not in a.namen()


def test_reel_loeschen_mit_allem(c, a):
    r = _post(c, f"/oberflaeche/reels/{R_FEHLER}/loeschen", {"reiter": "fehler"})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/reels?reiter=fehler&geloescht=1"
    assert a.von("reel_loeschen") == [("alpha", R_FEHLER)]


@pytest.mark.parametrize("reiter, erwartet", [("archiv", "archiv"), ("fertig", "fertig"), ("arbeit", "arbeit"),
                                              ("<b>", "fertig"), ("", "fertig"), (None, "fertig")])
def test_reel_loeschen_leitet_auf_den_reiter(c, a, reiter, erwartet):
    r = _post(c, f"/oberflaeche/reels/{R_FERTIG}/loeschen", {} if reiter is None else {"reiter": reiter})
    assert r.status_code == 303
    assert r.headers["location"] == f"/oberflaeche/reels?reiter={erwartet}&geloescht=1"


def test_reel_loeschen_geht_ohne_kosten_schalter(c, a):
    assert not bestellen.an()
    assert _post(c, f"/oberflaeche/reels/{R_FERTIG}/loeschen", {"reiter": "fertig"}).status_code == 303


@pytest.mark.parametrize("aid", ["kein-auftrag", "aaaaaaaa333343338333333333333333", "1234"])
def test_reel_loeschen_kaputte_id(c, a, aid):
    r = _post(c, f"/oberflaeche/reels/{aid}/loeschen", {"reiter": "fertig"})
    assert r.status_code == 422 and "Diesen Eintrag gibt es bei dieser Firma nicht mehr." in r.text
    assert "reel_loeschen" not in a.namen()


GRUENDE = [
    ("unbekannt", "Diesen Eintrag gibt es bei dieser Firma nicht mehr.",
     "This item no longer exists for this company."),
    ("laeuft", "Der Auftrag läuft noch. Bitte erst abbrechen.", "This job is still running. Please cancel it first."),
    ("neubau", "Für dieses Reel läuft gerade ein neuer Bau. Danach lässt es sich löschen.",
     "A rebuild of this reel is in progress. You can delete it afterwards."),
    ("auftrag", "Das Reel gehört zu einem laufenden Auftrag aus Sales. Danach lässt es sich löschen.",
     "This reel belongs to a running Sales job. You can delete it afterwards."),
    ("etwas_neues", "Das Löschen hat nicht geklappt. Bitte noch einmal versuchen.",
     "Deleting didn&#x27;t work. Please try again."),
    ("", "Das Löschen hat nicht geklappt. Bitte noch einmal versuchen.",
     "Deleting didn&#x27;t work. Please try again."),
]


@pytest.mark.parametrize("grund, de, en", GRUENDE)
def test_reel_loeschen_absage_zeigt_den_grund(c, a, grund, de, en):
    a.antwort = {"ok": False, "grund": grund}
    r = _post(c, f"/oberflaeche/reels/{R_FEHLER}/loeschen", {"reiter": "fehler"})
    assert r.status_code == 422 and de in r.text
    r = _post(c, f"/oberflaeche/reels/{R_FEHLER}/loeschen", {"reiter": "fehler"}, cookies=EN)
    assert r.status_code == 422 and en in r.text and '<html lang="en">' in r.text


def test_reel_loeschen_daten_fehler_zeigt_fehlerseite(c, a):
    a.fehler["reel_loeschen"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, f"/oberflaeche/reels/{R_FEHLER}/loeschen", {"reiter": "fehler"})
    assert r.status_code == 503 and "location" not in r.headers


# --- Reels: alle fehlgeschlagenen ---------------------------------------------------------------------

def test_reels_sammelknopf_nur_im_reiter_fehler_mit_zahl(c, a):
    fehler = _seite(c, "/oberflaeche/reels?reiter=fehler")
    assert 'action="/oberflaeche/reels/aufraeumen"' in fehler
    sammel = [b for b in _bloecke(fehler) if "aufraeumen" in b]
    assert len(sammel) == 1 and 'class="aufklapp loeschen alle"' in sammel[0]
    assert "<summary>Alle fehlgeschlagenen löschen</summary>" in sammel[0]
    assert "2 fehlgeschlagene und abgebrochene Einträge löschen?" in sammel[0]
    assert '<button type="submit" class="gefahr">Alle 2 endgültig löschen</button>' in sammel[0]
    # direkt nach den Reitern
    assert re.search(r'</nav><details class="aufklapp loeschen alle">', fehler)
    for reiter in ("fertig", "arbeit", "archiv"):
        assert "/oberflaeche/reels/aufraeumen" not in _seite(c, f"/oberflaeche/reels?reiter={reiter}")


def test_reels_ohne_fehlgeschlagene_kein_sammelknopf(c, a):
    a.reels = [r for r in a.reels if r["status"] not in ("fehler", "abgebrochen")]
    assert "/oberflaeche/reels/aufraeumen" not in _seite(c, "/oberflaeche/reels?reiter=fehler")


def test_reels_aufraeumen(c, a):
    a.anzahl = 12
    r = _post(c, "/oberflaeche/reels/aufraeumen", {"firma": "alpha"})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/reels?reiter=fehler&aufgeraeumt=12"
    assert a.von("reels_aufraeumen") == [("alpha",)]


def test_reels_aufraeumen_schutz_und_fehler(c, a):
    assert _post(c, "/oberflaeche/reels/aufraeumen", {"firma": "alpha"}, csrf=False).status_code == 403
    assert c.post("/oberflaeche/reels/aufraeumen", data={"csrf": huelle.csrf_marke(), "firma": "alpha"},
                  follow_redirects=False).status_code == 401
    assert "reels_aufraeumen" not in a.namen()
    a.fehler["reels_aufraeumen"] = daten.DatenFehler("nicht_erreichbar")
    assert _post(c, "/oberflaeche/reels/aufraeumen", {"firma": "alpha"}).status_code == 503


# Sammelknopf an die Firma gebunden, fuer die die Rueckfrage gezeigt wurde (Firma in einem anderen Tab gewechselt)
FIRMA_GEWECHSELT = ("Die Firma wurde inzwischen gewechselt. Bitte die Seite neu laden und noch einmal bestätigen.",
                    "The company was switched in the meantime. Please reload the page and confirm again.")
ZWEI_FIRMEN = [{"id": "alpha", "name": "Alpha", "aktiv": True}, {"id": "beta", "name": "Beta", "aktiv": True}]
SAMMELWEGE = [("/oberflaeche/reels/aufraeumen", "reels_aufraeumen"),
              ("/oberflaeche/podcast/aufraeumen", "folgen_aufraeumen")]


@pytest.mark.parametrize("pfad, art", [("/oberflaeche/reels?reiter=fehler", "reels"),
                                       ("/oberflaeche/podcast", "podcast")])
@pytest.mark.parametrize("firma", ["alpha", "beta"])
def test_sammelknopf_traegt_die_firma_der_seite(c, a, pfad, art, firma):
    a.firmen = ZWEI_FIRMEN
    seite = _seite(c, pfad, cookies={"mk_firma": firma})
    (block,) = [b for b in _bloecke(seite) if f"/oberflaeche/{art}/aufraeumen" in b]
    assert re.search(rf'<form method="post" action="/oberflaeche/{art}/aufraeumen"[^>]*>.*?'
                     rf'<input type="hidden" name="firma" value="{firma}">.*?</form>', block, re.S)
    # die Einzelknoepfe bleiben ohne Firmenfeld (die id bindet sie)
    assert all('name="firma"' not in b for b in _bloecke(seite) if "/aufraeumen" not in b)


def test_sammelknopf_firma_maskiert(a):
    k = huelle.Kontext(request=None, sprache="de", firma='a"><script>')
    html = loeschen.sammel(k, "reel", 2)
    assert "<script" not in html and 'name="firma" value="a&quot;&gt;&lt;script&gt;"' in html


@pytest.mark.parametrize("pfad, name", SAMMELWEGE)
def test_sammelweg_mit_passender_firma(c, a, pfad, name):
    a.firmen = ZWEI_FIRMEN
    r = _post(c, pfad, {"firma": "beta"}, cookies={"mk_firma": "beta"})
    assert r.status_code == 303 and a.von(name) == [("beta",)]


@pytest.mark.parametrize("pfad, name", SAMMELWEGE)
@pytest.mark.parametrize("werte", [{"firma": "beta"}, {"firma": ""}, {}, {"firma": "Alpha"}])
@pytest.mark.parametrize("cookies, text", [(ALPHA, FIRMA_GEWECHSELT[0]), (EN, FIRMA_GEWECHSELT[1])],
                         ids=["de", "en"])
def test_sammelweg_andere_firma_wird_abgelehnt(c, a, pfad, name, werte, cookies, text):
    # Rueckfrage im alten Tab fuer beta gezeigt, inzwischen alpha gewaehlt (oder Feld leer/fehlt): nichts loeschen
    a.firmen = ZWEI_FIRMEN
    r = _post(c, pfad, werte, cookies=cookies)
    assert r.status_code == 422 and text in r.text and "location" not in r.headers
    assert name not in a.namen()


@pytest.mark.parametrize("abfrage, satz", [("aufgeraeumt=0", "Es gab nichts zu löschen."),
                                           ("aufgeraeumt=1", "1 Eintrag gelöscht."),
                                           ("aufgeraeumt=12", "12 Einträge gelöscht."),
                                           ("geloescht=1", "Gelöscht.")])
def test_reels_meldungen(c, a, abfrage, satz):
    assert f'<p class="erfolg">{satz}</p>' in _seite(c, f"/oberflaeche/reels?reiter=fehler&{abfrage}")


@pytest.mark.parametrize("abfrage", ["aufgeraeumt=abc", "aufgeraeumt=12345", "aufgeraeumt=-1", "aufgeraeumt=",
                                     "geloescht=0", "aufgeraeumt=%C2%B2"])
def test_reels_keine_meldung_bei_unsinn(c, a, abfrage):
    assert '<p class="erfolg">' not in _seite(c, f"/oberflaeche/reels?reiter=fehler&{abfrage}")


# --- Podcast -------------------------------------------------------------------------------------------

def test_podcast_loeschen_nur_bei_nicht_laufenden(c, a):
    seite = _seite(c, "/oberflaeche/podcast")
    for aid in (F_FERTIG, F_FEHLER, F_ABGEBROCHEN):
        assert _ziel(aid, "podcast") in seite
    for aid in (F_OFFEN, F_ARBEIT):
        assert _ziel(aid, "podcast") not in seite
        assert f'action="/oberflaeche/podcast/{aid}/abbrechen"' in seite
    assert 'name="reiter"' not in "".join(_bloecke(seite))


def test_podcast_sammelknopf_nach_der_ueberschrift(c, a):
    seite = _seite(c, "/oberflaeche/podcast")
    assert re.search(r'<h2>Folgen</h2><details class="aufklapp loeschen alle"><summary>Alle fehlgeschlagenen '
                     r'löschen</summary><form method="post" action="/oberflaeche/podcast/aufraeumen"', seite)
    assert "Alle 2 endgültig löschen" in seite
    a.folgen = [f for f in a.folgen if f["status"] not in ("fehler", "abgebrochen")]
    assert "/oberflaeche/podcast/aufraeumen" not in _seite(c, "/oberflaeche/podcast")


def test_podcast_hinweis_sales(c, a):
    a.stand = [{"auftrag": F_FERTIG, "kanal": "email", "status": "angenommen", "angelegt": "2026-11-20"}]
    seite = _seite(c, "/oberflaeche/podcast")
    (block,) = [b for b in _bloecke(seite) if F_FERTIG in b]
    assert "Die Datei bei Sales bleibt" in block
    assert all("Die Datei bei Sales bleibt" not in b for b in _bloecke(seite) if F_FERTIG not in b)


def test_folge_loeschen(c, a):
    r = _post(c, f"/oberflaeche/podcast/{F_FEHLER}/loeschen", {})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/podcast?geloescht=1"
    assert a.von("folge_loeschen") == [("alpha", F_FEHLER)]


def test_folge_loeschen_schutz_und_kaputte_id(c, a):
    pfad = f"/oberflaeche/podcast/{F_FEHLER}/loeschen"
    assert c.post(pfad, data={"csrf": huelle.csrf_marke()}, follow_redirects=False).status_code == 401
    assert _post(c, pfad, {}, csrf=False).status_code == 403
    r = _post(c, "/oberflaeche/podcast/kein-auftrag/loeschen", {})
    assert r.status_code == 422 and "Diesen Eintrag gibt es bei dieser Firma nicht mehr." in r.text
    a.firmen = []
    assert _post(c, pfad, {}).status_code == 422
    assert "folge_loeschen" not in a.namen()


@pytest.mark.parametrize("grund, de, en", GRUENDE)
def test_folge_loeschen_absage(c, a, grund, de, en):
    a.antwort = {"ok": False, "grund": grund}
    r = _post(c, f"/oberflaeche/podcast/{F_FERTIG}/loeschen", {})
    assert r.status_code == 422 and de in r.text
    r = _post(c, f"/oberflaeche/podcast/{F_FERTIG}/loeschen", {}, cookies=EN)
    assert r.status_code == 422 and en in r.text


def test_folge_loeschen_daten_fehler(c, a):
    a.fehler["folge_loeschen"] = daten.DatenFehler("nicht_verbunden")
    assert _post(c, f"/oberflaeche/podcast/{F_FERTIG}/loeschen", {}).status_code == 503


@pytest.mark.parametrize("n", [0, 1, 12])
def test_folgen_aufraeumen_und_meldung(c, a, n):
    a.anzahl = n
    r = _post(c, "/oberflaeche/podcast/aufraeumen", {"firma": "alpha"})
    assert r.status_code == 303 and r.headers["location"] == f"/oberflaeche/podcast?aufgeraeumt={n}"
    assert a.von("folgen_aufraeumen") == [("alpha",)]
    satz = {0: "Es gab nichts zu löschen.", 1: "1 Eintrag gelöscht.", 12: "12 Einträge gelöscht."}[n]
    assert f'<p class="erfolg">{satz}</p>' in _seite(c, r.headers["location"])


def test_podcast_meldung_geloescht_und_unsinn(c, a):
    assert '<p class="erfolg">Gelöscht.</p>' in _seite(c, "/oberflaeche/podcast?geloescht=1")
    assert '<p class="erfolg">' not in _seite(c, "/oberflaeche/podcast?aufgeraeumt=abc")


# --- Sprache, Maskierung, kein Skript ---------------------------------------------------------------------

def test_englische_seite_zeigt_englische_texte(c, a):
    seite = _seite(c, "/oberflaeche/reels?reiter=fehler&aufgeraeumt=12", cookies=EN)
    bloecke = "".join(_bloecke(seite))
    assert "<summary>Delete</summary>" in bloecke and "Really delete? This can&#x27;t be undone." in bloecke
    assert ">Delete for good</button>" in bloecke and "<summary>Delete all failed</summary>" in bloecke
    assert "Delete 2 failed and cancelled items?" in bloecke and ">Delete all 2 for good</button>" in bloecke
    assert "12 items deleted." in seite and "Löschen" not in bloecke
    podcast = _seite(c, "/oberflaeche/podcast?geloescht=1", cookies=EN)
    assert '<p class="erfolg">Deleted.</p>' in podcast and "<summary>Delete</summary>" in podcast


def test_neues_html_ohne_skript(c, a):
    a.stand = [{"auftrag": R_FERTIG, "kanal": "email", "status": "offen", "angelegt": "2026-11-20"}]
    for pfad in ("/oberflaeche/reels?reiter=fertig", "/oberflaeche/reels?reiter=fehler", "/oberflaeche/podcast"):
        for block in _bloecke(_seite(c, pfad)):
            assert "<script" not in block.lower() and "onclick" not in block.lower()


def test_knopf_maskiert_und_prueft(a):
    k = huelle.Kontext(request=None, sprache="de")
    assert loeschen.knopf(k, "reel", {"id": "kein-auftrag", "status": "fertig"}) == ""
    for st in ("offen", "in_arbeit", "ideen", "bilder_laufen", "bilder_pruefen", "", None):
        assert loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": st}) == ""
    html = loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": "fertig", "titel": "<b>Probe</b>"},
                          reiter='"><script>')
    assert html and 'name="reiter"' not in html and "<script" not in html and "<b>" not in html
    assert 'name="reiter" value="archiv"' in loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": "fehler"},
                                                            reiter="archiv")
    assert 'name="reiter"' not in loeschen.knopf(k, "folge", {"id": F_FERTIG, "status": "fertig"}, reiter="fertig")
    assert loeschen.sammel(k, "reel", 0) == "" and loeschen.sammel(k, "folge", -1) == ""


def test_loeschen_steht_im_sprachtest():
    assert loeschen in oberflaeche.MODULE_MIT_TEXTEN
    assert set(loeschen.TEXTE["de"]) == set(loeschen.TEXTE["en"])


# --- Rueckfrage: die Datei bleibt bei Sales auch bei einem Sales-Auftrag (video_sales_behaelt) ---------------

SALES_SATZ = {"de": "Die Datei bei Sales bleibt, damit der Entwurf dort weiter geht.",
              "en": "The file at Sales stays so the draft there keeps working."}


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_knopf_bei_sales_zeigt_den_satz(a, sprache):
    k = huelle.Kontext(request=None, sprache=sprache)
    for st in loeschen.LOESCHBAR:
        html = loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": st}, bei_sales=frozenset({R_FERTIG}))
        assert html and SALES_SATZ[sprache] in html


def test_knopf_ohne_sales_und_ohne_teilen_kein_satz(a):
    k = huelle.Kontext(request=None, sprache="de")
    html = loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": "fertig"}, bei_sales=frozenset({R_FEHLER}))
    assert html and SALES_SATZ["de"] not in html
    assert SALES_SATZ["de"] not in loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": "fertig"})
    # geteilt allein reicht weiter
    stand = {R_FERTIG: [{"status": "offen"}]}
    assert SALES_SATZ["de"] in loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": "fertig"}, stand)


def test_knopf_unbekannte_menge_kein_knopf_fuer_reels(a):
    # Datenbank gab keine Auskunft: niemand loescht endgueltig, ohne zu wissen, was liegen bleibt
    k = huelle.Kontext(request=None, sprache="de")
    for st in loeschen.LOESCHBAR:
        assert loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": st}, None, "fertig", None) == ""
        assert loeschen.knopf(k, "reel", {"id": R_FERTIG, "status": st}, bei_sales=None) == ""


def test_knopf_folgen_unveraendert(a):
    k = huelle.Kontext(request=None, sprache="de")
    html = loeschen.knopf(k, "folge", {"id": F_FERTIG, "status": "fertig"})
    assert _ziel(F_FERTIG, "podcast") in html and SALES_SATZ["de"] not in html
    assert SALES_SATZ["de"] in loeschen.knopf(k, "folge", {"id": F_FERTIG, "status": "fertig"},
                                              {F_FERTIG: [{"status": "angenommen"}]})


@pytest.mark.parametrize("cookies, sprache", [(ALPHA, "de"), (EN, "en")], ids=["de", "en"])
def test_seite_reel_aus_sales_auftrag_zeigt_den_satz(c, a, cookies, sprache):
    a.bei_sales = {R_FERTIG}
    (block,) = _bloecke(_seite(c, "/oberflaeche/reels?reiter=fertig", cookies=cookies))
    assert SALES_SATZ[sprache] in block
    assert a.von("reels_bleiben_bei_sales") == [("alpha",)]


def test_seite_satz_nur_fuer_die_reels_in_der_menge(c, a):
    a.bei_sales = {R_FEHLER, R_ARCHIV}
    seite = _seite(c, "/oberflaeche/reels?reiter=fehler")
    (fehler,) = [b for b in _bloecke(seite) if _ziel(R_FEHLER) in b]
    (abgebrochen,) = [b for b in _bloecke(seite) if _ziel(R_ABGEBROCHEN) in b]
    assert SALES_SATZ["de"] in fehler and SALES_SATZ["de"] not in abgebrochen
    archiv = _seite(c, "/oberflaeche/reels?reiter=archiv")
    (block,) = [b for b in _bloecke(archiv) if _ziel(R_ARCHIV) in b]
    assert SALES_SATZ["de"] in block


def test_seite_menge_nur_bei_loeschbaren_karten(c, a):
    _seite(c, "/oberflaeche/reels?reiter=arbeit")
    assert "reels_bleiben_bei_sales" not in a.namen()
    a.reels = [r for r in a.reels if r["status"] not in ("fehler", "abgebrochen")]
    _seite(c, "/oberflaeche/reels?reiter=fehler")
    assert "reels_bleiben_bei_sales" not in a.namen()
    _seite(c, "/oberflaeche/reels?reiter=fertig")
    assert a.von("reels_bleiben_bei_sales") == [("alpha",)]


REITER_KARTEN = (("fertig", (R_FERTIG,)), ("fehler", (R_FEHLER, R_ABGEBROCHEN)), ("archiv", (R_ARCHIV,)))


@pytest.mark.parametrize("art", ["nicht_erreichbar", "nicht_verbunden", "abgelehnt"])
@pytest.mark.parametrize("reiter, aids", REITER_KARTEN, ids=[r for r, _ in REITER_KARTEN])
def test_seite_ohne_auskunft_keine_knoepfe_aber_200(c, a, art, reiter, aids):
    pfad = f"/oberflaeche/reels?reiter={reiter}"
    # mit Auskunft zeigt dieselbe Seite die Knoepfe (der Vergleich belegt, dass die Auskunft sie wegnimmt)
    mit = _seite(c, pfad)
    assert len(_bloecke(mit)) == len(aids) + (reiter == "fehler")
    for aid in aids:
        assert _ziel(aid) in mit
    a.fehler["reels_bleiben_bei_sales"] = daten.DatenFehler(art)
    ohne = _seite(c, pfad)                                         # _seite prueft 200
    assert _bloecke(ohne) == [] and "/aufraeumen" not in ohne
    for aid in aids:
        assert _ziel(aid) not in ohne
    titel = {R_FERTIG: "Probe-Reel", R_FEHLER: "Probe-Reel Fehler", R_ABGEBROCHEN: "Probe-Reel abgebrochen",
             R_ARCHIV: "Probe-Reel alt"}
    assert all(f'<p class="titel">{titel[aid]}</p>' in ohne for aid in aids)   # die Karten selbst bleiben


# --- Sammelknopf: nennt Sales, ohne Auskunft keiner -------------------------------------------------------------

ALLE_SALES = {"de": "Dateien, die Sales noch braucht, bleiben dort.", "en": "Files that Sales still needs stay there."}


def _sammel_block(seite: str) -> str:
    (block,) = [b for b in _bloecke(seite) if "/aufraeumen" in b]
    return block


@pytest.mark.parametrize("cookies, sprache", [(ALPHA, "de"), (EN, "en")], ids=["de", "en"])
@pytest.mark.parametrize("menge", [{R_FEHLER}, {R_ABGEBROCHEN}, {R_FEHLER, R_FERTIG}])
def test_sammelknopf_nennt_sales(c, a, cookies, sprache, menge):
    a.bei_sales = menge
    block = _sammel_block(_seite(c, "/oberflaeche/reels?reiter=fehler", cookies=cookies))
    assert f'<p class="meta">{ALLE_SALES[sprache]}</p>' in block
    assert block.index("<p class=\"meta\">") < block.index('<button type="submit"')


@pytest.mark.parametrize("menge", [set(), {R_FERTIG}, {R_ARCHIV}])
def test_sammelknopf_ohne_sales_kein_satz(c, a, menge):
    a.bei_sales = menge
    block = _sammel_block(_seite(c, "/oberflaeche/reels?reiter=fehler"))
    assert ALLE_SALES["de"] not in block and ALLE_SALES["en"] not in block


def test_sammel_regel_direkt(a):
    k = huelle.Kontext(request=None, sprache="de")
    assert loeschen.sammel(k, "reel", 2, None) == ""
    assert ALLE_SALES["de"] in loeschen.sammel(k, "reel", 2, True)
    assert ALLE_SALES["de"] not in loeschen.sammel(k, "reel", 2, False)
    assert ALLE_SALES["de"] not in loeschen.sammel(k, "reel", 2)
    assert loeschen.sammel(k, "reel", 0, True) == ""


def test_podcast_sammelknopf_unveraendert(c, a):
    a.bei_sales = {F_FEHLER, F_ABGEBROCHEN}
    block = _sammel_block(_seite(c, "/oberflaeche/podcast"))
    assert ALLE_SALES["de"] not in block and "Alle 2 endgültig löschen" in block
    assert "reels_bleiben_bei_sales" not in a.namen()


# --- Neu bauen gegen gleichzeitiges Loeschen (bestellen.reel_nochmal) ----------------------------------------

ROH = "insert or update on table video_auftraege violates foreign key constraint probe_vorgaenger_fkey"
REEL_WEG = {"de": "Dieses Reel wurde gerade gelöscht. Es wurde nichts neu gebaut.",
            "en": "This reel was just deleted. Nothing was rebuilt."}
FASSUNG_WEG = {"de": "Die frühere Fassung dieses Reels wurde gerade gelöscht. Es wurde nichts neu gebaut.",
               "en": "The earlier version of this reel was just deleted. Nothing was rebuilt."}
VORGAENGER = "aaaaaaaa-7777-4777-8777-777777777777"


@pytest.fixture
def an(a, monkeypatch):
    """Neu bauen kostet: nur hier im Test eingeschaltet."""
    monkeypatch.setenv(bestellen.SCHALTER_ENV, "an")
    return a


def _nochmal(c, aid=R_FERTIG, cookies=None):
    return _post(c, f"/oberflaeche/reels/{aid}/nochmal", {"wunsch": "Bitte heller"}, cookies=cookies)


def _ohne(an, aid):
    an.reels = [r for r in an.reels if r["id"] != aid]


@pytest.mark.parametrize("cookies, sprache", [(ALPHA, "de"), (EN, "en")], ids=["de", "en"])
def test_nochmal_reel_gerade_geloescht(c, an, cookies, sprache):
    an.beim_nochmal = lambda: _ohne(an, R_FERTIG)
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _nochmal(c, cookies=cookies)
    assert r.status_code == 422 and REEL_WEG[sprache] in r.text and "location" not in r.headers
    assert ROH not in r.text and "fkey" not in r.text
    # nicht mehr in der Liste ohne Archiv, und auch nicht im Archiv
    assert an.von("reels") == [("alpha", False), ("alpha", False), ("alpha", True)]


def test_nochmal_im_selben_augenblick_archiviert_ist_nicht_geloescht(c, an):
    def archivieren():
        (reel,) = [r for r in an.reels if r["id"] == R_FERTIG]
        _ohne(an, R_FERTIG)
        an.archiv = an.archiv + [dict(reel, archiviert=True)]
    an.beim_nochmal = archivieren
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _nochmal(c)
    # die bisherige Seite: Ablehnung mit dem Grund, kein "gerade geloescht"
    assert r.status_code == 422 and ROH in r.text
    assert REEL_WEG["de"] not in r.text and FASSUNG_WEG["de"] not in r.text
    assert an.von("reels") == [("alpha", False), ("alpha", False), ("alpha", True)]


def test_nochmal_archiv_lesen_scheitert_wie_bisher(c, an):
    an.beim_nochmal = lambda: _ohne(an, R_FERTIG)
    an.archiv_fehler = daten.DatenFehler("nicht_erreichbar")
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _nochmal(c)
    assert r.status_code == 422 and ROH in r.text and REEL_WEG["de"] not in r.text
    assert an.von("reels") == [("alpha", False), ("alpha", False), ("alpha", True)]


def test_nochmal_reel_noch_da_liest_kein_archiv(c, an):
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _nochmal(c)
    assert r.status_code == 422 and ROH in r.text
    assert an.von("reels") == [("alpha", False), ("alpha", False)]


@pytest.mark.parametrize("cookies, sprache", [(ALPHA, "de"), (EN, "en")], ids=["de", "en"])
def test_nochmal_fruehere_fassung_gerade_geloescht(c, an, cookies, sprache):
    # "Neu versuchen" eines fehlgeschlagenen Reels: im selben Augenblick wird sein Vorgaenger geloescht
    an.reels = [dict(r, vorgaenger=VORGAENGER) if r["id"] == R_FEHLER else r for r in an.reels]
    an.beim_nochmal = lambda: setattr(an, "reels", [dict(r, vorgaenger=None) if r["id"] == R_FEHLER else r
                                                    for r in an.reels])
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _post(c, f"/oberflaeche/reels/{R_FEHLER}/nochmal", {}, cookies=cookies)
    assert r.status_code == 422 and FASSUNG_WEG[sprache] in r.text and REEL_WEG[sprache] not in r.text
    assert ROH not in r.text


@pytest.mark.parametrize("vorgaenger", [None, VORGAENGER])
def test_nochmal_andere_ablehnung_wie_bisher(c, an, vorgaenger):
    grund = "Es läuft schon ein neuer Bau für dieses Reel"
    an.reels = [dict(r, vorgaenger=vorgaenger) for r in an.reels]
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", grund)
    r = _nochmal(c)
    assert r.status_code == 422 and grund in r.text
    assert REEL_WEG["de"] not in r.text and FASSUNG_WEG["de"] not in r.text


def test_nochmal_nachlesen_scheitert_wie_bisher(c, an):
    an.beim_nochmal = lambda: an.fehler.__setitem__("reels", daten.DatenFehler("nicht_erreichbar"))
    an.nochmal_fehler = daten.DatenFehler("abgelehnt", ROH)
    r = _nochmal(c)
    assert r.status_code == 422 and ROH in r.text and REEL_WEG["de"] not in r.text


@pytest.mark.parametrize("art, code", [("nicht_erreichbar", 503), ("nicht_verbunden", 503)])
def test_nochmal_nicht_erreichbar_ohne_zweites_lesen(c, an, art, code):
    an.beim_nochmal = lambda: _ohne(an, R_FERTIG)
    an.nochmal_fehler = daten.DatenFehler(art)
    r = _nochmal(c)
    assert r.status_code == code and REEL_WEG["de"] not in r.text
    assert an.von("reels") == [("alpha", False)]


def test_nochmal_erstes_lesen_scheitert_wie_bisher(c, an):
    an.fehler["reels"] = daten.DatenFehler("abgelehnt", "Unbekannter Mandant")
    r = _nochmal(c)
    assert r.status_code == 422 and "Unbekannter Mandant" in r.text
    assert an.von("reels") == [("alpha", False)] and "reel_nochmal" not in an.namen()


def test_nochmal_ohne_wettlauf_leitet_weiter(c, an):
    r = _nochmal(c)
    assert r.status_code == 303 and an.von("reel_nochmal") == [("alpha", R_FERTIG, "Bitte heller")]
    assert an.von("reels") == [("alpha", False)]


def test_neue_saetze_im_sprachtest():
    assert bestellen in oberflaeche.MODULE_MIT_TEXTEN
    for s in ("de", "en"):
        assert bestellen.TEXTE[s]["f_reel_geloescht"] == REEL_WEG[s]
        assert bestellen.TEXTE[s]["f_fassung_geloescht"] == FASSUNG_WEG[s]
    assert set(bestellen.TEXTE["de"]) == set(bestellen.TEXTE["en"])


# --- Datenwege gegen gefaelschte Pult-Funktionen ------------------------------------------------------------

@pytest.fixture
def pult(monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-schluessel")
    gesehen: list[tuple] = []

    def einzeln(name):
        def f(aid, payload, x_pult_key):
            gesehen.append((name, aid, payload, x_pult_key))
            return {"ok": True, "grund": "", "dateien_entfernt": 1, "sales_behaelt": True}
        return f

    def alle(name):
        def f(payload, x_pult_key):
            gesehen.append((name, payload, x_pult_key))
            return {"anzahl": 4, "dateien_entfernt": 7}
        return f
    for name in ("pult_reel_loeschen", "pult_folge_loeschen"):
        monkeypatch.setattr(api_loeschen, name, einzeln(name))
    for name in ("pult_reels_aufraeumen", "pult_folgen_aufraeumen"):
        monkeypatch.setattr(api_loeschen, name, alle(name))
    return gesehen


def test_daten_loeschen_ruft_die_pult_wege(pult):
    assert daten.reel_loeschen("alpha", R_FERTIG)["ok"] is True
    assert daten.folge_loeschen("alpha", F_FERTIG)["sales_behaelt"] is True
    assert daten.reels_aufraeumen("alpha") == 4 and daten.folgen_aufraeumen("alpha") == 4
    assert pult == [
        ("pult_reel_loeschen", R_FERTIG, {"mandant": "alpha"}, "test-pult-schluessel"),
        ("pult_folge_loeschen", F_FERTIG, {"mandant": "alpha"}, "test-pult-schluessel"),
        ("pult_reels_aufraeumen", {"mandant": "alpha"}, "test-pult-schluessel"),
        ("pult_folgen_aufraeumen", {"mandant": "alpha"}, "test-pult-schluessel")]


def test_daten_loeschen_absage_bleibt_antwort(monkeypatch):
    monkeypatch.setattr(api_loeschen, "pult_reel_loeschen", lambda aid, payload, x_pult_key: {"ok": False,
                                                                                            "grund": "laeuft"})
    assert daten.reel_loeschen("alpha", R_FERTIG) == {"ok": False, "grund": "laeuft"}
    monkeypatch.setattr(api_loeschen, "pult_folge_loeschen", lambda aid, payload, x_pult_key: None)
    assert daten.folge_loeschen("alpha", F_FERTIG) == {"ok": False, "grund": ""}


def test_daten_bleiben_bei_sales_ruft_den_pult_weg(monkeypatch):
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-schluessel")
    gesehen = []

    def weg(mandant, x_pult_key):
        gesehen.append((mandant, x_pult_key))
        return {"ids": [R_FERTIG, R_FEHLER]}
    monkeypatch.setattr(api_loeschen, "pult_reels_bleiben_bei_sales", weg)
    assert daten.reels_bleiben_bei_sales("alpha") == {R_FERTIG, R_FEHLER}
    assert gesehen == [("alpha", "test-pult-schluessel")]


@pytest.mark.parametrize("antwort", [None, {}, {"ids": None}, {"ids": "x"}, {"ids": [R_FERTIG, 7]}, [R_FERTIG]])
def test_daten_bleiben_bei_sales_unbrauchbar(monkeypatch, antwort):
    monkeypatch.setattr(api_loeschen, "pult_reels_bleiben_bei_sales", lambda mandant, x_pult_key: antwort)
    with pytest.raises(daten.DatenFehler) as fehler:
        daten.reels_bleiben_bei_sales("alpha")
    assert fehler.value.art == "nicht_erreichbar"


@pytest.mark.parametrize("antwort", [{"anzahl": True}, {"anzahl": -1}, {"anzahl": "3"}, {}, None, [3]])
def test_daten_aufraeumen_unklare_anzahl(monkeypatch, antwort):
    for name in ("pult_reels_aufraeumen", "pult_folgen_aufraeumen"):
        monkeypatch.setattr(api_loeschen, name, lambda payload, x_pult_key: antwort)
    for f in (daten.reels_aufraeumen, daten.folgen_aufraeumen):
        with pytest.raises(daten.DatenFehler) as fehler:
            f("alpha")
        assert fehler.value.art == "nicht_erreichbar"
