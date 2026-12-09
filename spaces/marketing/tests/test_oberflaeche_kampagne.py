"""Marketing-Oberflaeche, Kampagnenplan Stufe 1: eigene Seite je Kampagne mit einem Ja, Ablehnen und Neu planen
lassen. Ohne Datenbank: daten.* wird durch Attrappen ersetzt, der Datenzugang gegen gefaelschte Pult-Funktionen
geprueft. Firmen, Kampagnen und Zahlen sind erfunden; in keinem Test wird etwas versendet oder bestellt."""
from __future__ import annotations

import copy
import hashlib
import hmac
import html
import re
import urllib.parse
import uuid
from datetime import date

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import daten, huelle, kampagne, plan

KEY = "test-ui-schluessel"
H = {"Authorization": f"Bearer {KEY}"}
EN = {**H, "Accept-Language": "en"}
FIRMEN = [{"id": "probe_103", "name": "Probe 103", "aktiv": True},
          {"id": "beispiel", "name": "Beispiel", "aktiv": True}]
K1 = "22222222-2222-4333-8444-555555555555"
KB = "44444444-2222-4333-8444-555555555555"      # gehoert der Firma beispiel
FREMD = "55555555-2222-4333-8444-555555555555"   # gibt es nirgends
B1 = "66666666-2222-4333-8444-555555555551"
B2 = "66666666-2222-4333-8444-555555555552"
B3 = "66666666-2222-4333-8444-555555555553"
PLAN = "/oberflaeche/plan"
SEITE = f"{PLAN}/kampagne/{K1}"
SCHREIBEND = ("kampagne_aendern", "kampagne_entscheiden", "kampagne_beitrag", "plan_aendern", "kampagne_status")


def _beitrag(bid: str, datum: str, art: str, titel: str, notiz: str, status: str = "vorschlag") -> dict:
    return {"id": bid, "kampagne": K1, "datum": datum, "art": art, "titel": titel, "notiz": notiz,
            "status": status, "inhalt": None, "inhalt_status": None}


def winteraktion(status: str = "vorschlag", **mehr) -> dict:
    """Die Kampagne aus dem Bild des Entwurfs."""
    return {"id": K1, "mandant": "probe_103", "name": "Winteraktion", "ziel": "Mehr Vorbestellungen",
            "zielgruppe": "sales", "filter": {"stufen": ["contacted", "replied"], "art": "alle"},
            "von": "2026-12-01", "bis": "2026-12-24", "status": status, "angelegt_von": "agent",
            "erstellt_am": "2026-11-30T10:00:00+00:00",
            "kernbotschaft": "Jetzt vorbestellen, an den Feiertagen entspannt abholen.", "anlass": "Feiertage",
            "kanaele": ["newsletter", "video", "sales"], "wunsch": "",
            "beitraege": [_beitrag(B1, "2026-12-03", "newsletter", "Adventsbrief", "Gutschein fürs Frühstück"),
                          _beitrag(B2, "2026-12-10", "sales", "Persönlich ansprechen",
                                   "die 33 ohne Einwilligung anrufen"),
                          _beitrag(B3, "2026-12-16", "video", "Kurzfilm aus der Backstube",
                                   "30 Sekunden, hochkant")],
            **mehr}


class Attrappe:
    def __init__(self):
        self.aufrufe: list[tuple] = []
        self.kp = winteraktion()
        self.fremd = {**winteraktion(), "id": KB, "mandant": "beispiel", "name": "Fremde Aktion"}
        self.zahlen: dict | None = {"kontakte": 84, "newsletter_hoechstens": 51, "ohne_einwilligung": 33}
        self.entscheide: list[dict] = []
        self.fehler: dict[str, daten.DatenFehler] = {}

    def _eine(self, mandant: str, kid: str) -> dict | None:
        for kp in (self.kp, self.fremd):
            if kp["id"] == kid and kp["mandant"] == mandant:
                return copy.deepcopy(kp)
        return None

    def _entscheiden(self, *_w) -> dict:
        if self.entscheide:
            return self.entscheide.pop(0)
        return {"status": "geplant", "bestaetigt": 3, "abgesagt": 0}

    def einsetzen(self, monkeypatch):
        def mach(name, holen):
            def f(*werte):
                self.aufrufe.append((name, *werte))
                if name in self.fehler:
                    raise self.fehler[name]
                return holen(*werte)
            monkeypatch.setattr(daten, name, f)
        mach("firmen", lambda: FIRMEN)
        mach("plan", lambda m, von, bis: [b for b in self.kp["beitraege"]
                                          if m == self.kp["mandant"] and von <= b["datum"] <= bis])
        mach("kampagnen", lambda m: [copy.deepcopy(k) for k in (self.kp, self.fremd) if k["mandant"] == m])
        mach("plan_aendern", lambda pid, aenderung: aenderung.get("status", "geplant"))
        mach("kampagne_status", lambda kid, status: None)
        mach("kampagne", self._eine)
        mach("kampagne_aendern", lambda m, kid, felder: "vorschlag")
        mach("kampagne_entscheiden", self._entscheiden)
        mach("kampagne_beitrag", lambda *w: B1)
        mach("zielgruppe_zahlen", lambda m, stufen, art: copy.deepcopy(self.zahlen))

    def namen(self) -> list[str]:
        return [x[0] for x in self.aufrufe]

    def aufruf(self, name: str) -> tuple:
        return next(x for x in self.aufrufe if x[0] == name)

    def nichts_geschrieben(self) -> bool:
        return not any(n in SCHREIBEND for n in self.namen())


@pytest.fixture
def a(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    attrappe = Attrappe()
    attrappe.einsetzen(monkeypatch)
    return attrappe


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _csrf() -> dict:
    return {"csrf": huelle.csrf_marke()}


def _post(c, pfad: str, daten_: dict, **mehr):
    return c.post(pfad, headers={**H, **mehr.pop("headers", {})}, data=daten_, follow_redirects=False, **mehr)


def formulare(text: str, action: str) -> list[dict]:
    """Alle Formulare mit dieser action, wie ein Browser sie (ohne Knopf) schicken wuerde: Ankreuzfelder nur,
    wenn angekreuzt."""
    aus = []
    for teil in text.split(f'action="{action}"')[1:]:
        teil = teil.split("</form>", 1)[0]
        werte: dict = {}
        for feld in re.findall(r"<input[^>]*>", teil):
            name, wert = re.search(r' name="([^"]+)"', feld), re.search(r' value="([^"]*)"', feld)
            if name is None or ('type="checkbox"' in feld and " checked" not in feld):
                continue
            werte[html.unescape(name.group(1))] = html.unescape(wert.group(1)) if wert else ""
        for n, v in re.findall(r'<textarea name="([^"]+)"[^>]*>(.*?)</textarea>', teil, flags=re.S):
            werte[html.unescape(n)] = html.unescape(v)
        for n, auswahl in re.findall(r'<select name="([^"]+)">(.*?)</select>', teil, flags=re.S):
            gewaehlt = re.search(r'<option value="([^"]*)" selected>', auswahl)
            werte[n] = html.unescape(gewaehlt.group(1)) if gewaehlt else ""
        aus.append(werte)
    return aus


def _knoepfe(text: str) -> str:
    """Nur der Inhalt unter dem Kopf (ohne Sprach- und Firmenumschalter)."""
    return text.split("</header>", 1)[1]


# --- Seite in jedem Stand ------------------------------------------------------------------------

def test_seite_vorschlag_wie_im_bild(c, a):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    t = r.text
    assert "<h1>Winteraktion</h1>" in t
    assert '<span class="chip akzent">wartet auf dein Ja</span>' in t
    assert "01.12.2026 bis 24.12.2026" in t
    assert "‹ Zurück zum Plan" in t and f'href="{PLAN}"' in t
    for zeile in ("Kernbotschaft", "Jetzt vorbestellen, an den Feiertagen entspannt abholen.", "Anlass", "Feiertage",
                  "Ziel", "Mehr Vorbestellungen", "Zielgruppe",
                  "Kontakte aus Sales: kontaktiert, geantwortet (alle Arten)", "Kanäle",
                  "Newsletter · Video · Sales"):
        assert html.escape(zeile, quote=False) in t, zeile
    assert "Kontakte: 84 · mit Newsletter-Einwilligung: 51 · ohne: 33" in t
    assert a.aufruf("zielgruppe_zahlen") == ("zielgruppe_zahlen", "probe_103", ["contacted", "replied"], "alle")
    assert 'value="bestaetigen">Kampagne bestätigen</button>' in t
    assert 'value="ablehnen" class="leise">Ablehnen</button>' in t
    assert "Neu planen lassen" in t and "Was soll anders werden?" in t
    assert "Bestätigen versendet nichts und bestellt nichts." in t
    assert "Der Agent plant gerade." not in t and "Dein Wunsch" not in t
    assert "Beiträge (3)" in t and t.count("sagt:") == 3
    assert "Do 03.12.2026" in t and "Gutschein fürs Frühstück" in t
    streichen = [f for f in formulare(t, f"{PLAN}/aendern") if f.get("status") == "abgesagt"]
    assert [f["id"] for f in streichen] == [B1, B2, B3]
    assert all(f["zurueck_kampagne"] == K1 and f["csrf"] == huelle.csrf_marke() for f in streichen)
    assert [f["alt"] for f in streichen] == ["2026-12-03", "2026-12-10", "2026-12-16"]
    assert t.count(">Streichen</button>") == 3
    assert "Beitrag hinzufügen" in t and "Kampagne bearbeiten" in t
    assert a.nichts_geschrieben()


def test_bearbeiten_je_beitrag_fuehrt_zurueck(c, a):
    t = c.get(SEITE, headers=H).text
    bearbeiten = [f for f in formulare(t, f"{PLAN}/aendern") if "status" not in f]
    assert [f["id"] for f in bearbeiten] == [B1, B2, B3]
    assert bearbeiten[1] == {"csrf": huelle.csrf_marke(), "id": B2, "alt": "2026-12-10", "zurueck_kampagne": K1,
                             "datum": "2026-12-10", "titel": "Persönlich ansprechen",
                             "notiz": "die 33 ohne Einwilligung anrufen"}


def test_seite_in_planung(c, a):
    a.kp = winteraktion("in_planung")
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert "Der Agent plant gerade." in t
    assert "Neu planen lassen" not in t and "Kampagne bestätigen" not in t
    assert 'value="bestaetigen" class="leise">Nicht warten: so bestätigen</button>' in t
    assert 'value="ablehnen" class="leise">Ablehnen</button>' in t
    assert "in Planung" in t


def test_seite_geplant(c, a):
    a.kp = winteraktion("geplant")
    for b in a.kp["beitraege"]:
        b["status"] = "geplant"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    status = formulare(t, f"{PLAN}/kampagne/status")
    assert status == [{"csrf": huelle.csrf_marke(), "id": K1, "status": "laeuft", "zurueck_kampagne": K1}]
    assert ">Läuft jetzt</button>" in t and "Neu planen lassen" in t
    # drei bestaetigte Beitraege: Absagen fragt erst nach (Nachtrag 09.12.)
    assert 'value="ablehnen" class="leise">Absagen</button>' not in t
    assert '<details class="aufklapp"><summary>Absagen</summary>' in t
    assert "Das sagt auch die schon bestätigten Beiträge ab: 3. Erledigte Beiträge bleiben stehen." in t
    assert "Offene Vorschläge bestätigen" not in t and "Kampagne bestätigen" not in t
    assert len(formulare(t, f"{SEITE}/entscheiden")) == 2        # Rueckfrage und Neu planen, kein leeres Formular


def test_seite_geplant_mit_nachgereichtem_vorschlag(c, a):
    a.kp = winteraktion("geplant")
    for b in a.kp["beitraege"][1:]:
        b["status"] = "geplant"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert 'value="bestaetigen">Offene Vorschläge bestätigen (1)</button>' in t


def test_seite_laeuft(c, a):
    a.kp = winteraktion("laeuft")
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert [f["status"] for f in formulare(t, f"{PLAN}/kampagne/status")] == ["abgeschlossen"]
    assert ">Abschließen</button>" in t and ">Läuft jetzt</button>" not in t
    assert "Neu planen lassen" in t and ">Absagen</button>" in t
    assert "Offene Vorschläge bestätigen (3)" in t


@pytest.mark.parametrize("status", ["abgeschlossen", "abgesagt"])
def test_seite_vorbei_ohne_knoepfe(c, a, status):
    a.kp = winteraktion(status)
    r = c.get(SEITE, headers=H)
    t = _knoepfe(r.text)
    assert "<button" not in t.split('<aside class="chat-leiste"', 1)[0] and "<form" not in t
    assert "Beitrag hinzufügen" not in t and "Kampagne bearbeiten" not in t
    assert "<h1>Winteraktion</h1>" in r.text and t.count("sagt:") == 3


def test_abgesagte_beitraege_ausgegraut_am_ende(c, a):
    a.kp["beitraege"][0]["status"] = "abgesagt"
    t = c.get(SEITE, headers=H).text
    assert "Beiträge (2)" in t
    assert t.index("Persönlich ansprechen") < t.index("Kurzfilm aus der Backstube") < t.index("Adventsbrief")
    assert 'class="kp-beitrag kp-abgesagt"' in t
    streichen = [f["id"] for f in formulare(t, f"{PLAN}/aendern") if f.get("status") == "abgesagt"]
    assert streichen == [B2, B3]


def test_wunsch_steht_im_steckbrief(c, a):
    a.kp["wunsch"] = "Mehr für Familien"
    t = c.get(SEITE, headers=H).text
    assert "Dein Wunsch" in t and "Mehr für Familien" in t


# --- Altbestand und Zahlen (Review Focus 2 und 5) -----------------------------------------------

@pytest.mark.parametrize("filt", [{"beziehung": "kunde"}, {}, None, "kaputt"])
def test_altbestand_steht_noch_nicht_fest_alle_stufen(c, a, filt):
    a.kp = winteraktion(kernbotschaft="", anlass="", ziel="", kanaele=[], beitraege=[])
    a.kp["filter"] = filt
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    assert r.text.count("steht noch nicht fest") == 4
    assert "Kontakte aus Sales: alle Stufen (alle Arten)" in r.text
    assert a.aufruf("zielgruppe_zahlen") == ("zielgruppe_zahlen", "probe_103", [], "alle")
    assert "Noch keine Beiträge." in r.text


@pytest.mark.parametrize("zahlen", [None, {"kontakte": "<b>84</b>", "newsletter_hoechstens": 1, "ohne_einwilligung": 1},
                                    {"kontakte": 84}])
def test_zahlen_nicht_lesbar(c, a, zahlen):
    a.zahlen = zahlen
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    assert "Für diese Firma liegen keine Zahlen aus Sales vor." in r.text
    assert "mit Newsletter-Einwilligung" not in r.text


def test_zielgruppe_oeffentlich_ohne_zahlen(c, a):
    a.kp = winteraktion(zielgruppe="oeffentlich", filter={})
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and "öffentlich" in r.text
    assert "zielgruppe_zahlen" not in a.namen() and "Kontakte aus Sales" not in r.text


def test_art_der_kontakte_in_worten(c, a):
    a.kp["filter"] = {"stufen": ["meeting", "new"], "art": "firma", "beziehung": "kunde"}
    t = c.get(SEITE, headers=H).text
    assert "Kontakte aus Sales: neu, Termin (nur Firmen)" in t
    assert a.aufruf("zielgruppe_zahlen") == ("zielgruppe_zahlen", "probe_103", ["new", "meeting"], "firma")


@pytest.mark.parametrize("kid", [FREMD, KB, "kein-uuid"])
def test_unbekannte_fremde_kaputte_kennung_404(c, a, kid):
    r = c.get(f"{PLAN}/kampagne/{kid}", headers=H)
    assert r.status_code == 404 and "Diese Kampagne gibt es bei dieser Firma nicht." in r.text
    for weg, werte in (("entscheiden", {"wahl": "bestaetigen"}), ("aendern", {"name": "X"}),
                       ("beitrag", {"datum": "2026-12-05", "art": "post", "titel": "T"})):
        r = _post(c, f"{PLAN}/kampagne/{kid}/{weg}", {**_csrf(), **werte})
        assert r.status_code == 404, weg
    assert a.nichts_geschrieben()


def test_kampagne_einer_anderen_firma_ueber_cookie(c, a):
    c.cookies.set(huelle.COOKIE_FIRMA, "beispiel")
    assert c.get(SEITE, headers=H).status_code == 404
    assert _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"}).status_code == 404
    assert a.nichts_geschrieben()
    assert c.get(f"{PLAN}/kampagne/{KB}", headers=H).status_code == 200


@pytest.mark.parametrize("mandant", [None, "", "beispiel"])
def test_kampagne_ohne_passende_firma_404(c, a, monkeypatch, mandant):
    """Fail closed: eine Kampagne ohne (oder mit fremdem) mandant gehoert niemandem, auch wenn die Daten sie liefern."""
    kp = {**winteraktion(), "mandant": mandant}
    if mandant is None:
        kp.pop("mandant")
    monkeypatch.setattr(daten, "kampagne", lambda m, kid: copy.deepcopy(kp))
    assert c.get(SEITE, headers=H).status_code == 404
    assert _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"}).status_code == 404
    assert a.nichts_geschrieben()
    assert not kampagne._gehoert({"mandant": None}, "probe_103")


def test_datenbank_weg_ist_keine_404(c, a):
    a.fehler["kampagne"] = daten.DatenFehler("nicht_erreichbar")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 503 and "Die Datenbank antwortet nicht." in r.text


# --- Seitenbezug fuer den gemeinsamen Chat -------------------------------------------------------

def _kontexte(monkeypatch) -> list:
    """Jeder Kontext, den die Huelle fuer eine Seite anlegt, auch wenn die Seite danach scheitert."""
    gesehen: list = []

    class Kontext(huelle.Kontext):
        def __init__(self, *w, **kw):
            super().__init__(*w, **kw)
            gesehen.append(self)
    monkeypatch.setattr(huelle, "Kontext", Kontext)
    return gesehen


def _chat_bezug_ok(chat) -> None:
    assert isinstance(chat, dict) and chat["bereich"] == "plan"
    (stueck,) = set(chat) - {"bereich", "titel"}
    assert stueck == "kampagne" and chat["kampagne"] == str(uuid.UUID(chat["kampagne"])) == K1
    assert 0 < len(chat["titel"]) <= 80 and not re.search(r"[\x00-\x1f\x7f-\x9f]", chat["titel"])


@pytest.mark.parametrize("name, titel", [
    ("Winteraktion", "Winteraktion"),
    ("W" * 120, "W" * 80),
    ("Winter\naktion\t2026\r\n", "Winter aktion 2026"),
])
def test_chat_bezug_der_kampagnenseite(c, a, monkeypatch, name, titel):
    a.kp["name"] = name
    gesehen = _kontexte(monkeypatch)
    assert c.get(SEITE, headers=H).status_code == 200
    (k,) = gesehen
    _chat_bezug_ok(k.chat)
    assert k.chat["titel"] == titel


@pytest.mark.parametrize("kid", [FREMD, KB, "kein-uuid"])
def test_chat_bezug_nicht_fuer_unbekannte_oder_fremde_kampagne(c, a, monkeypatch, kid):
    gesehen = _kontexte(monkeypatch)
    assert c.get(f"{PLAN}/kampagne/{kid}", headers=H).status_code == 404
    assert gesehen and all("kampagne" not in (getattr(k, "chat", None) or {}) for k in gesehen)


def test_status_route_bleibt_erreichbar(c, a):
    a.kp = winteraktion("geplant")          # nur geplant -> laeuft und laeuft -> abgeschlossen (A3)
    r = _post(c, f"{PLAN}/kampagne/status", {**_csrf(), "id": K1, "status": "laeuft"})
    assert r.status_code == 303 and a.aufruf("kampagne_status") == ("kampagne_status", K1, "laeuft")


# --- Entscheiden ---------------------------------------------------------------------------------

@pytest.mark.parametrize("wahl, meldung", [("bestaetigen", "bestaetigt"), ("ablehnen", "abgelehnt"),
                                           ("neu_planen", "neu_planen")])
def test_entscheiden(c, a, wahl, meldung):
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": wahl, "wunsch": "Mehr Video"})
    assert r.status_code == 303 and r.headers["location"].startswith(kampagne.pfad(K1) + "?")
    assert f"ok={meldung}" in r.headers["location"]
    wunsch = "Mehr Video" if wahl == "neu_planen" else ""
    assert a.aufruf("kampagne_entscheiden") == ("kampagne_entscheiden", "probe_103", K1, wahl, wunsch)


def test_neu_planen_formular(c, a):
    t = c.get(SEITE, headers=H).text
    neu = [f for f in formulare(t, f"{SEITE}/entscheiden") if f.get("wahl") == "neu_planen"]
    assert len(neu) == 1 and neu[0]["wunsch"] == "" and neu[0]["csrf"] == huelle.csrf_marke()
    r = _post(c, f"{SEITE}/entscheiden", {**neu[0], "wunsch": "  Mehr\r\nVideo  "})
    assert r.status_code == 303 and a.aufruf("kampagne_entscheiden")[4] == "Mehr\nVideo"


def test_neu_planen_wunsch_zu_lang(c, a):
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "neu_planen", "wunsch": "x" * 1001})
    assert r.status_code == 303 and "kampagne_entscheiden" not in a.namen()
    assert "höchstens 1000 Zeichen" in c.get(r.headers["location"], headers=H).text


def test_entscheiden_unbekannte_wahl(c, a):
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "loeschen"})
    assert r.status_code == 303 and r.headers["location"].startswith(kampagne.pfad(K1) + "?")
    assert "kampagne_entscheiden" not in a.namen()
    seite = c.get(r.headers["location"], headers=H)
    assert seite.status_code == 200 and "Diese Wahl gibt es nicht." in seite.text


def test_entscheiden_ohne_csrf(c, a):
    assert _post(c, f"{SEITE}/entscheiden", {"wahl": "bestaetigen"}).status_code == 403
    assert c.post(f"{SEITE}/entscheiden", data={**_csrf(), "wahl": "bestaetigen"},
                  follow_redirects=False).status_code == 401
    assert "kampagne_entscheiden" not in a.namen() and "kampagne" not in a.namen()


def test_zweimal_bestaetigen(c, a):
    """Review Focus 1: der zweite Klick meldet 0 bestaetigte Beitraege, keine Fehlerseite."""
    a.entscheide = [{"status": "geplant", "bestaetigt": 3, "abgesagt": 0},
                    {"status": "geplant", "bestaetigt": 0, "abgesagt": 0}]
    erst = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"})
    zweit = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"})
    assert erst.status_code == zweit.status_code == 303
    assert "Neu fest geplante Beiträge: 3." in c.get(erst.headers["location"], headers=H).text
    seite = c.get(zweit.headers["location"], headers=H)
    assert seite.status_code == 200 and "Neu fest geplante Beiträge: 0." in seite.text
    assert a.namen().count("kampagne_entscheiden") == 2


@pytest.mark.parametrize("antwort", [{}, {"bestaetigt": "drei"}, {"bestaetigt": True}, {"bestaetigt": -1}])
def test_bestaetigt_nur_als_zahl(c, a, antwort):
    a.entscheide = [antwort]
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"})
    assert r.status_code == 303 and "n=0" in r.headers["location"]


def test_entscheiden_stand_satz_als_meldung(c, a):
    a.fehler["kampagne_entscheiden"] = daten.DatenFehler("abgelehnt", "Kampagne ist abgeschlossen oder abgesagt")
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "neu_planen"})
    assert r.status_code == 303 and r.headers["location"].startswith(kampagne.pfad(K1) + "?")
    seite = c.get(r.headers["location"], headers=H)
    assert seite.status_code == 200
    assert '<p class="fehler">Diese Kampagne ist schon abgeschlossen oder abgesagt.</p>' in seite.text
    assert "Kampagne ist abgeschlossen oder abgesagt" not in seite.text


def test_entscheiden_anderer_satz_der_api_laeuft_signiert_durch(c, a):
    a.fehler["kampagne_entscheiden"] = daten.DatenFehler("abgelehnt", "Wunsch zu lang")
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "neu_planen"})
    assert "satz=" in r.headers["location"] and "marke=" in r.headers["location"]
    assert '<p class="fehler">Wunsch zu lang</p>' in c.get(r.headers["location"], headers=H).text


@pytest.mark.parametrize("weg, werte, satz, de, en", [
    ("aendern", {"bis": "2026-12-05"}, "Zeitraum schliesst Beitraege aus",
     "Im neuen Zeitraum haben nicht alle Beiträge Platz. Verschieb oder streich sie zuerst.",
     "Not all items fit into the new period. Move or remove them first."),
    ("beitrag", {"datum": "2026-12-12", "art": "post", "titel": "Gut"}, "Kampagne ist abgeschlossen oder abgesagt",
     "Diese Kampagne ist schon abgeschlossen oder abgesagt.", "This campaign is already finished or cancelled."),
    ("entscheiden", {"wahl": "bestaetigen"}, "Kampagne ist nicht in Planung",
     "Diese Kampagne wird gerade nicht geplant.", "This campaign is not being planned right now."),
    ("beitrag", {"datum": "2026-12-12", "art": "post", "titel": "Gut"}, "Datum liegt in der Vergangenheit",
     "Das Datum liegt in der Vergangenheit.", "The date is in the past."),
])
def test_saetze_der_datenbank_in_eigenen_worten(c, a, weg, werte, satz, de, en):
    """B6: Saetze, die eine Person wirklich erreicht, stehen in TEXTE (beide Sprachen) und gehen als fester
    Schluessel durch die Adresse, nicht als freier Satz."""
    funktion = {"aendern": "kampagne_aendern", "beitrag": "kampagne_beitrag", "entscheiden": "kampagne_entscheiden"}
    a.fehler[funktion[weg]] = daten.DatenFehler("abgelehnt", satz)
    form = {**_bearbeiten(c), **werte} if weg == "aendern" else {**_csrf(), **werte}
    r = _post(c, f"{SEITE}/{weg}", form)
    ort = r.headers["location"]
    assert r.status_code == 303 and ort.startswith(kampagne.pfad(K1) + "?fehler=")
    assert "satz=" not in ort and "marke=" not in ort
    assert f'<p class="fehler">{html.escape(de, quote=False)}</p>' in c.get(ort, headers=H).text
    englisch = _knoepfe(c.get(ort, headers=EN).text)
    assert f'<p class="fehler">{html.escape(en, quote=False)}</p>' in englisch and satz not in englisch


@pytest.mark.parametrize("schluessel", ["egal", "<b>", "weg", "f_db_vorbei"])
def test_unbekannter_fehler_schluessel_zeigt_nichts(c, a, schluessel):
    t = _knoepfe(c.get(f"{SEITE}?{urllib.parse.urlencode({'fehler': schluessel})}", headers=H).text)
    assert 'class="fehler"' not in t


def test_ablehnen_einer_schon_abgesagten_kampagne_ist_erfolg(c, a):
    """B3: der zweite Klick auf Ablehnen/Absagen zeigt die Absage, keine rote Zeile, und ruft nichts."""
    a.kp = winteraktion("abgesagt")
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "ablehnen"})
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=abgelehnt&n=0"
    assert "kampagne_entscheiden" not in a.namen()
    t = _knoepfe(c.get(r.headers["location"], headers=H).text)
    assert '<p class="erfolg">Kampagne abgesagt. Abgesagte Beiträge: 0.' in t and 'class="fehler"' not in t
    for wahl in ("bestaetigen", "neu_planen"):          # nur Ablehnen ist schon getan
        _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": wahl})
    assert a.namen().count("kampagne_entscheiden") == 2


def test_absage_meldung_nennt_die_zahl_aus_der_antwort(c, a):
    """Nachtrag 09.12.: Absagen sagt auch bestaetigte Beitraege ab; die Meldung nennt die Zahl der Datenbank."""
    a.entscheide = [{"status": "abgesagt", "bestaetigt": 0, "abgesagt": 4}]
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "ablehnen"})
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=abgelehnt&n=4"
    t = c.get(r.headers["location"], headers=H).text
    assert ('<p class="erfolg">Kampagne abgesagt. Abgesagte Beiträge: 4. Erledigte Beiträge bleiben stehen.</p>'
            in t) and "stehen weiter im Kalender" not in t
    t = c.get(r.headers["location"], headers=EN).text
    assert '<p class="erfolg">Campaign cancelled. Cancelled items: 4. Completed items stay.</p>' in t


@pytest.mark.parametrize("antwort", [{}, {"abgesagt": "drei"}, {"abgesagt": True}, {"abgesagt": -1}])
def test_abgesagt_nur_als_zahl(c, a, antwort):
    a.entscheide = [antwort]
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "ablehnen"})
    assert r.status_code == 303 and r.headers["location"].endswith("?ok=abgelehnt&n=0")


@pytest.mark.parametrize("status", ["vorschlag", "in_planung", "geplant", "laeuft"])
@pytest.mark.parametrize("staende, m", [(("geplant", "verschoben", "vorschlag"), 2), (("geplant", "erledigt",
                                                                                         "abgesagt"), 1)])
def test_absagen_fragt_nach_wenn_bestaetigte_beitraege_da_sind(c, a, status, staende, m):
    a.kp = winteraktion(status)
    for b, st in zip(a.kp["beitraege"], staende):
        b["status"] = st
    wort = "Absagen" if status in ("geplant", "laeuft") else "Ablehnen"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert f'value="ablehnen" class="leise">{wort}</button>' not in t
    assert f'<details class="aufklapp"><summary>{wort}</summary>' in t
    assert f"Das sagt auch die schon bestätigten Beiträge ab: {m}. Erledigte Beiträge bleiben stehen." in t
    assert t.count('name="wahl" value="ablehnen"') == 1 and 'value="ablehnen">Ja, Kampagne absagen</button>' in t
    assert all(f["csrf"] == huelle.csrf_marke() for f in formulare(t, f"{SEITE}/entscheiden"))
    assert "Bestätigen versendet nichts und bestellt nichts." in t
    t = _knoepfe(c.get(SEITE, headers=EN).text)
    wort_en = "Cancel campaign" if status in ("geplant", "laeuft") else "Decline"
    assert f'<details class="aufklapp"><summary>{wort_en}</summary>' in t
    assert f"This also cancels the items you already confirmed: {m}. Completed items stay." in t
    assert 'value="ablehnen">Yes, cancel campaign</button>' in t
    assert a.nichts_geschrieben()


@pytest.mark.parametrize("status", ["vorschlag", "in_planung", "geplant", "laeuft"])
@pytest.mark.parametrize("beitrag", ["vorschlag", "erledigt", "abgesagt"])
def test_ohne_bestaetigte_beitraege_der_einfache_knopf(c, a, status, beitrag):
    a.kp = winteraktion(status)
    for b in a.kp["beitraege"]:
        b["status"] = beitrag
    wort = "Absagen" if status in ("geplant", "laeuft") else "Ablehnen"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert f'value="ablehnen" class="leise">{wort}</button>' in t
    assert "Das sagt auch die schon bestätigten Beiträge ab" not in t and "Ja, Kampagne absagen" not in t


def test_rueckfrage_schickt_ablehnen(c, a):
    a.kp["beitraege"][0]["status"] = "geplant"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    rueckfrage = t.split('<details class="aufklapp"><summary>Ablehnen</summary>', 1)[1].split("</details>", 1)[0]
    assert f'action="{SEITE}/entscheiden"' in rueckfrage and "<textarea" not in rueckfrage
    a.entscheide = [{"status": "abgesagt", "bestaetigt": 0, "abgesagt": 3}]
    r = _post(c, f"{SEITE}/entscheiden", {**formulare(rueckfrage, f"{SEITE}/entscheiden")[0], "wahl": "ablehnen"})
    assert r.status_code == 303 and r.headers["location"].endswith("?ok=abgelehnt&n=3")
    assert a.aufruf("kampagne_entscheiden") == ("kampagne_entscheiden", "probe_103", K1, "ablehnen", "")


def test_abgesagte_kampagne_nennt_bestaetigte_beitraege(c, a):
    """A2: dauerhaft, nicht nur als Meldung; mit Verweis auf den Monat des ersten solchen Beitrags."""
    a.kp = winteraktion("abgesagt")
    a.kp["beitraege"][0]["status"] = "abgesagt"
    a.kp["beitraege"][1]["status"] = "verschoben"
    a.kp["beitraege"][2]["status"] = "geplant"
    a.kp["beitraege"][2]["datum"] = "2027-01-08"
    t = _knoepfe(c.get(SEITE, headers=H).text)
    assert "Bestätigte Beiträge stehen noch im Kalender: 2. Dort kannst du sie einzeln absagen." in t
    assert f'<a href="{PLAN}?monat=2026-12">Zum Kalender</a>' in t
    assert "<form" not in t and "<button" not in t.split('<aside class="chat-leiste"', 1)[0]
    t = _knoepfe(c.get(SEITE, headers=EN).text)
    assert "Confirmed items still in the calendar: 2. You can cancel them there one by one." in t
    assert ">Go to the calendar</a>" in t


@pytest.mark.parametrize("status, beitrag", [("abgesagt", "vorschlag"), ("abgesagt", "erledigt"),
                                             ("abgeschlossen", "geplant"), ("geplant", "geplant")])
def test_ohne_bestaetigte_beitraege_einer_abgesagten_kampagne_kein_hinweis(c, a, status, beitrag):
    a.kp = winteraktion(status)
    for b in a.kp["beitraege"]:
        b["status"] = beitrag
    t = c.get(SEITE, headers=H).text
    assert "stehen noch im Kalender" not in t and "Zum Kalender" not in t


def test_entscheiden_datenbank_weg(c, a):
    a.fehler["kampagne_entscheiden"] = daten.DatenFehler("nicht_erreichbar")
    r = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"})
    assert r.status_code == 503


def test_meldung_nur_mit_echter_marke(c, a):
    """Ein Satz in der Adresse erscheint nur, wenn die Seite ihn selbst dorthin gelegt hat."""
    a.fehler["kampagne_entscheiden"] = daten.DatenFehler("abgelehnt", "Das Ende liegt vor dem Beginn")
    ort = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"}).headers["location"]
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(ort).query))
    gefaelscht = {**q, "satz": "Ruf diese Nummer an"}
    t = _knoepfe(c.get(f"{SEITE}?{urllib.parse.urlencode(gefaelscht)}", headers=H).text)
    assert "Ruf diese Nummer an" not in t and 'class="fehler"' not in t
    t = _knoepfe(c.get(f"{SEITE}?satz=Hallo", headers=H).text)
    assert "Hallo" not in t and 'class="fehler"' not in t
    t = _knoepfe(c.get(ort, headers=H).text)
    assert '<p class="fehler">Das Ende liegt vor dem Beginn</p>' in t


def test_marke_aus_der_formularmarke_gilt_nicht(c, a):
    """Die CSRF-Marke steht in jedem Formular; wer sie kennt, kann damit keinen Satz auf die Seite legen."""
    satz = "Ruf diese Nummer an"
    schluessel = huelle.csrf_marke().encode("utf-8")
    assert f'value="{huelle.csrf_marke()}"' in c.get(SEITE, headers=H).text      # sie ist oeffentlich
    for inhalt in ("kampagne/meldung/" + satz, satz, f"{K1}\n{satz}", f"{K1}\x00{satz}", f"{len(K1)}:{K1}{satz}"):
        voll = hmac.new(schluessel, inhalt.encode("utf-8"), hashlib.sha256).hexdigest()
        for marke in (voll, voll[:32]):
            t = _knoepfe(c.get(f"{SEITE}?{urllib.parse.urlencode({'satz': satz, 'marke': marke})}", headers=H).text)
            assert satz not in t and 'class="fehler"' not in t, inhalt


def test_echter_satz_gilt_nur_fuer_seine_kampagne(c, a):
    a.fehler["kampagne_entscheiden"] = daten.DatenFehler("abgelehnt", "Das Ende liegt vor dem Beginn")
    ort = _post(c, f"{SEITE}/entscheiden", {**_csrf(), "wahl": "bestaetigen"}).headers["location"]
    abfrage = urllib.parse.urlsplit(ort).query
    assert "Das Ende liegt vor dem Beginn" in _knoepfe(c.get(ort, headers=H).text)
    c.cookies.set(huelle.COOKIE_FIRMA, "beispiel")
    r = c.get(f"{PLAN}/kampagne/{KB}?{abfrage}", headers=H)
    assert r.status_code == 200 and "Fremde Aktion" in r.text
    assert "Das Ende liegt vor dem Beginn" not in _knoepfe(r.text) and 'class="fehler"' not in _knoepfe(r.text)


@pytest.mark.parametrize("ok, text", [("gespeichert", "Kampagne gespeichert."), ("unveraendert", "Nichts geändert."),
                                      ("beitrag", "Beitrag hinzugefügt."), ("geaendert", "Beitrag geändert."),
                                      ("k_geaendert", "Stand der Kampagne gesetzt."),
                                      ("abgelehnt", "Kampagne abgesagt.")])
def test_meldungen(c, a, ok, text):
    t = c.get(f"{SEITE}?ok={ok}", headers=H).text
    assert f'<p class="erfolg">{html.escape(text, quote=False)}' in t


# --- Kampagne aendern ----------------------------------------------------------------------------

def _bearbeiten(c) -> dict:
    t = c.get(SEITE, headers=H).text
    (form,) = formulare(t, f"{SEITE}/aendern")
    return form


def test_bearbeiten_formular_zeigt_den_stand(c, a):
    form = _bearbeiten(c)
    assert form["name"] == "Winteraktion" and form["ziel"] == "Mehr Vorbestellungen"
    assert form["kernbotschaft"].startswith("Jetzt vorbestellen") and form["anlass"] == "Feiertage"
    assert {n for n in form if n.startswith("kanal_")} == {"kanal_newsletter", "kanal_video", "kanal_sales"}
    assert {n for n in form if n.startswith("stufe_")} == {"stufe_contacted", "stufe_replied"}
    assert form["zielgruppe"] == "sales" and form["art"] == "alle"
    assert form["von"] == "2026-12-01" and form["bis"] == "2026-12-24"
    assert "Stufen und Art gelten nur für die Zielgruppe" in c.get(SEITE, headers=H).text


def test_bearbeiten_unveraendert_schickt_nichts(c, a):
    r = _post(c, f"{SEITE}/aendern", _bearbeiten(c))
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=unveraendert"
    assert "kampagne_aendern" not in a.namen()


def test_bearbeiten_schickt_nur_geaendertes(c, a):
    form = _bearbeiten(c)
    form.pop("kanal_sales")
    form.pop("stufe_replied")
    form.update({"kernbotschaft": "  Neu gesagt  ", "art": "firma", "stufe_won": "1"})
    r = _post(c, f"{SEITE}/aendern", form)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=gespeichert"
    assert a.aufruf("kampagne_aendern") == ("kampagne_aendern", "probe_103", K1, {
        "kernbotschaft": "Neu gesagt", "kanaele": ["newsletter", "video"], "stufen": ["contacted", "won"],
        "art": "firma"})


def test_bearbeiten_geleertes_feld_leert(c, a):
    form = {**_bearbeiten(c), "anlass": "", "ziel": "  "}
    for n in [n for n in form if n.startswith("kanal_")]:
        form.pop(n)
    _post(c, f"{SEITE}/aendern", form)
    assert a.aufruf("kampagne_aendern")[3] == {"anlass": "", "ziel": "", "kanaele": []}


def test_bearbeiten_fehlende_felder_bleiben(c, a):
    _post(c, f"{SEITE}/aendern", {**_csrf(), "ziel": "Mehr Abholungen"})
    assert a.aufruf("kampagne_aendern")[3] == {"ziel": "Mehr Abholungen"}


def test_bearbeiten_stufen_nur_bei_sales(c, a):
    form = {**_bearbeiten(c), "zielgruppe": "oeffentlich", "art": "person", "stufe_won": "1"}
    _post(c, f"{SEITE}/aendern", form)
    assert a.aufruf("kampagne_aendern")[3] == {"zielgruppe": "oeffentlich"}


def test_bearbeiten_altbestand_behaelt_fremde_schluessel(c, a):
    """Review Focus 2: beim Speichern anderer Felder geht kein Filter mit (die fremden Schluessel bleiben)."""
    a.kp = winteraktion(kernbotschaft="", filter={"beziehung": "kunde"})
    form = {**_bearbeiten(c), "kernbotschaft": "Jetzt vorbestellen"}
    assert not any(n.startswith("stufe_") for n in form) and form["art"] == "alle"
    _post(c, f"{SEITE}/aendern", form)
    assert a.aufruf("kampagne_aendern")[3] == {"kernbotschaft": "Jetzt vorbestellen"}


@pytest.mark.parametrize("aenderung, text", [
    ({"bis": "2026-11-30"}, "„Bis“ darf nicht vor „Von“ liegen."),
    ({"von": "kaputt"}, "Das Datum fehlt oder ist ungültig."),
    ({"name": " "}, "Der Name braucht 1 bis 120 Zeichen."),
    ({"kernbotschaft": "x" * 501}, "Die Kernbotschaft darf höchstens 500 Zeichen haben."),
    ({"anlass": "x" * 301}, "Der Anlass darf höchstens 300 Zeichen haben."),
    ({"zielgruppe": "alle"}, "Bitte eine Zielgruppe wählen."),
    ({"art": "verein"}, "Bitte eine Art der Kontakte wählen."),
])
def test_bearbeiten_abgewiesen(c, a, aenderung, text):
    r = _post(c, f"{SEITE}/aendern", {**_bearbeiten(c), **aenderung})
    assert r.status_code == 303 and "kampagne_aendern" not in a.namen()
    assert html.escape(text, quote=False) in c.get(r.headers["location"], headers=H).text


def test_bearbeiten_zeitraum_von_der_db_abgelehnt(c, a):
    a.fehler["kampagne_aendern"] = daten.DatenFehler("abgelehnt", "Zeitraum schliesst Beitraege aus")
    r = _post(c, f"{SEITE}/aendern", {**_bearbeiten(c), "bis": "2026-12-05"})
    assert r.status_code == 303 and a.aufruf("kampagne_aendern")[3] == {"bis": "2026-12-05"}
    t = c.get(r.headers["location"], headers=H).text
    assert '<p class="fehler">Im neuen Zeitraum haben nicht alle Beiträge Platz.' in t
    assert "Zeitraum schliesst Beitraege aus" not in t


def test_bearbeiten_langes_ziel_mit_umlauten(c, a):
    """B1: das Formular schickt alle vorbefuellten Felder; mit 2000 Zeichen Umlauten ist es ueber 4 KiB."""
    form = {**_bearbeiten(c), "ziel": "ä" * 2000}
    assert len(urllib.parse.urlencode(form)) > huelle.FORM_MAX
    r = _post(c, f"{SEITE}/aendern", form)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=gespeichert"
    assert a.aufruf("kampagne_aendern")[3] == {"ziel": "ä" * 2000}


def test_bearbeiten_schlimmster_fall_alle_felder_voll_umlaute(c, a):
    """Jedes Textfeld in voller Laenge aus Umlauten, jeder Kanal und jede Stufe angekreuzt: ueber 16 KiB,
    wird trotzdem gespeichert (FORM_GRENZE 32 KiB)."""
    voll = {"name": "ä" * plan.NAME_MAX, "ziel": "ä" * plan.ZIEL_MAX,
            "kernbotschaft": "ä" * kampagne.KERN_MAX, "anlass": "ä" * kampagne.ANLASS_MAX}
    form = {**_bearbeiten(c), **voll, **{f"kanal_{x}": "1" for x in plan.ARTEN},
            **{f"stufe_{x}": "1" for x in kampagne.STUFEN}}
    assert 16 * 1024 < len(urllib.parse.urlencode(form)) <= kampagne.FORM_GRENZE
    r = _post(c, f"{SEITE}/aendern", form)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=gespeichert"
    felder = a.aufruf("kampagne_aendern")[3]
    assert {n: felder[n] for n in voll} == voll
    assert kampagne.FORM_GRENZE == 32 * 1024


# --- Beitrag hinzufuegen -------------------------------------------------------------------------

def test_beitrag_hinzufuegen(c, a):
    t = c.get(SEITE, headers=H).text
    (form,) = formulare(t, f"{SEITE}/beitrag")
    heute = date.today().isoformat()
    assert form["datum"] == (heute if "2026-12-01" <= heute <= "2026-12-24" else "2026-12-01")
    assert form["art"] == "newsletter"
    teil = t.split(f'action="{SEITE}/beitrag"')[1].split("</form>")[0]
    assert 'min="2026-12-01" max="2026-12-24"' in teil
    assert re.findall(r'<option value="([^"]+)"', teil) == list(plan.ARTEN) and len(plan.ARTEN) == 7
    werte = {**form, "datum": "2026-12-12", "art": "sales", "titel": " Nachfassen ", "notiz": "die 51 anschreiben"}
    r = _post(c, f"{SEITE}/beitrag", werte)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=beitrag"
    assert a.aufruf("kampagne_beitrag") == ("kampagne_beitrag", "probe_103", K1, "2026-12-12", "sales",
                                            "Nachfassen", "die 51 anschreiben")


@pytest.mark.parametrize("aenderung, text", [
    ({"art": "werbung"}, "Bitte eine Art wählen."),
    ({"titel": "  "}, "Der Titel braucht 1 bis 120 Zeichen."),
    ({"datum": "2027-01-05"}, "Das Datum liegt nicht im Zeitraum der Kampagne."),
    ({"datum": "kaputt"}, "Das Datum fehlt oder ist ungültig."),
])
def test_beitrag_abgewiesen(c, a, aenderung, text):
    werte = {**_csrf(), "datum": "2026-12-12", "art": "post", "titel": "Gut", **aenderung}
    r = _post(c, f"{SEITE}/beitrag", werte)
    assert r.status_code == 303 and "kampagne_beitrag" not in a.namen()
    assert html.escape(text, quote=False) in c.get(r.headers["location"], headers=H).text


def test_beitrag_db_lehnt_ab(c, a):
    a.fehler["kampagne_beitrag"] = daten.DatenFehler("abgelehnt", "Kampagne ist abgeschlossen oder abgesagt")
    r = _post(c, f"{SEITE}/beitrag", {**_csrf(), "datum": "2026-12-12", "art": "post", "titel": "Gut"})
    assert r.status_code == 303
    assert "Diese Kampagne ist schon abgeschlossen oder abgesagt." in c.get(r.headers["location"], headers=H).text


# --- Rueckweg ueber plan.aendern und plan.kampagne_status -----------------------------------------

def test_streichen_fuehrt_auf_die_kampagne(c, a):
    t = c.get(SEITE, headers=H).text
    streichen = [f for f in formulare(t, f"{PLAN}/aendern") if f.get("status") == "abgesagt"][1]
    r = _post(c, f"{PLAN}/aendern", streichen)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=geaendert"
    assert a.aufruf("plan_aendern") == ("plan_aendern", B2, {"status": "abgesagt"})


@pytest.mark.parametrize("zurueck", ["../x", "http://böse", "", f"{K1}/../x"])
def test_ungueltiger_rueckweg_fuehrt_auf_den_plan(c, a, zurueck):
    werte = {**_csrf(), "monat": "2026-12", "id": B2, "alt": "2026-12-10", "status": "abgesagt",
             "zurueck_kampagne": zurueck}
    r = _post(c, f"{PLAN}/aendern", werte)
    assert r.status_code == 303 and r.headers["location"] == f"{PLAN}?monat=2026-12&geaendert=1"


def test_bearbeiten_ohne_aenderung_fuehrt_zurueck(c, a):
    t = c.get(SEITE, headers=H).text
    bearbeiten = [f for f in formulare(t, f"{PLAN}/aendern") if "status" not in f][0]
    r = _post(c, f"{PLAN}/aendern", bearbeiten)
    assert r.headers["location"] == f"{kampagne.pfad(K1)}?ok=unveraendert" and "plan_aendern" not in a.namen()


def test_status_knopf_fuehrt_auf_die_kampagne(c, a):
    a.kp = winteraktion("geplant")
    (form,) = formulare(c.get(SEITE, headers=H).text, f"{PLAN}/kampagne/status")
    r = _post(c, f"{PLAN}/kampagne/status", form)
    assert r.status_code == 303 and r.headers["location"] == f"{kampagne.pfad(K1)}?ok=k_geaendert"
    assert a.aufruf("kampagne_status") == ("kampagne_status", K1, "laeuft")
    r = _post(c, f"{PLAN}/kampagne/status", {**form, "zurueck_kampagne": "../x", "monat": "2026-12"})
    assert r.headers["location"] == f"{PLAN}?monat=2026-12&k_geaendert=1"


# --- Sprache, Maskieren, Woerterbuch -------------------------------------------------------------

def test_englisch(c, a):
    t = _knoepfe(c.get(SEITE, headers=EN).text)
    assert "waiting for your yes" in t and "Confirm campaign" in t and "Have it planned again" in t
    assert "Confirming sends nothing and orders nothing." in t and "says:" in t
    assert "Contacts: 84 · with newsletter consent: 51 · without: 33" in t
    assert "Contacts from Sales: contacted, replied (all kinds)" in t and "Thu 3 Dec 2026" in t
    for deutsch in ("Kampagne bestätigen", "Ablehnen", "Neu planen lassen", "Streichen", "sagt:", "Zurück zum Plan",
                    "Beitrag hinzufügen", "Kampagne bearbeiten"):
        assert deutsch not in t, deutsch


def test_englisch_statusknoepfe_und_leere_felder(c, a):
    a.kp = winteraktion("geplant", anlass="")
    t = _knoepfe(c.get(SEITE, headers=EN).text)
    assert ">Mark as running</button>" in t and "It's running now" not in t
    assert "not filled in yet" in t and "not written out yet" not in t
    assert ">Läuft jetzt</button>" in _knoepfe(c.get(SEITE, headers=H).text)


def test_nichts_eingeschleust(c, a):
    a.kp = winteraktion(name="<b>x</b>", wunsch='Bitte "mehr" <i>Video</i>')
    t = c.get(SEITE, headers=H).text
    assert "<b>x</b>" not in t and "&lt;b&gt;x&lt;/b&gt;" in t
    assert '"mehr"' not in t and "&quot;mehr&quot;" in t and "<i>Video</i>" not in t


def test_woerterbuch():
    assert kampagne in oberflaeche.MODULE_MIT_TEXTEN
    de, en = kampagne.TEXTE["de"], kampagne.TEXTE["en"]
    fest = {"wartet_ja": ("wartet auf dein Ja", "waiting for your yes"),
            "agent_plant": ("Der Agent plant gerade.", "The agent is planning right now."),
            "bestaetigen": ("Kampagne bestätigen", "Confirm campaign"), "ablehnen": ("Ablehnen", "Decline"),
            "neu_planen": ("Neu planen lassen", "Have it planned again"), "absagen": ("Absagen", "Cancel campaign"),
            "nichts_raus": ("Bestätigen versendet nichts und bestellt nichts.",
                            "Confirming sends nothing and orders nothing."),
            "was_anders": ("Was soll anders werden?", "What should change?"),
            "nicht_ausgeschrieben": ("steht noch nicht fest", "not filled in yet"),
            "laeuft": ("Läuft jetzt", "Mark as running"),
            "zahlen": ("Kontakte: {k} · mit Newsletter-Einwilligung: {n} · ohne: {o}",
                       "Contacts: {k} · with newsletter consent: {n} · without: {o}"),
            "m_bestaetigt": ("Kampagne bestätigt. Neu fest geplante Beiträge: {n}.",
                             "Campaign confirmed. Newly planned items: {n}."),
            "keine_zahlen": ("Für diese Firma liegen keine Zahlen aus Sales vor.",
                             "There are no numbers from Sales for this company."),
            "sagt": ("sagt:", "says:"), "streichen": ("Streichen", "Remove"),
            "offene_bestaetigen": ("Offene Vorschläge bestätigen ({n})", "Confirm open suggestions ({n})"),
            "dein_wunsch": ("Dein Wunsch", "Your wish"),
            "nicht_warten": ("Nicht warten: so bestätigen", "Don't wait: confirm as is"),
            "m_abgelehnt": ("Kampagne abgesagt. Abgesagte Beiträge: {n}. Erledigte Beiträge bleiben stehen.",
                            "Campaign cancelled. Cancelled items: {n}. Completed items stay."),
            "rueckfrage_absagen": ("Das sagt auch die schon bestätigten Beiträge ab: {m}. Erledigte Beiträge "
                                   "bleiben stehen.",
                                   "This also cancels the items you already confirmed: {m}. Completed items stay."),
            "ja_absagen": ("Ja, Kampagne absagen", "Yes, cancel campaign")}
    for schluessel, (d, e_) in fest.items():
        assert (de[schluessel], en[schluessel]) == (d, e_), schluessel
    worte_de = ["neu", "recherchiert", "qualifiziert", "kontaktiert", "geantwortet", "Termin", "gewonnen", "verloren"]
    worte_en = ["new", "researched", "qualified", "contacted", "replied", "meeting", "won", "lost"]
    from spaces.marketing.api import fakten
    assert list(kampagne.STUFEN_NAMEN) == list(fakten.STUFEN)
    assert [de[kampagne.STUFEN_NAMEN[s]] for s in fakten.STUFEN] == worte_de
    assert [en[kampagne.STUFEN_NAMEN[s]] for s in fakten.STUFEN] == worte_en


def test_grenzen_wie_die_api():
    from spaces.marketing.api import fakten
    from spaces.marketing.api import kampagnen as api_kampagnen
    assert kampagne.WAHLEN == api_kampagnen.WAHLEN
    assert (kampagne.KERN_MAX, kampagne.ANLASS_MAX, kampagne.WUNSCH_MAX) == (
        api_kampagnen.KERN_MAX, api_kampagnen.ANLASS_MAX, api_kampagnen.WUNSCH_MAX)
    assert kampagne.STUFEN == fakten.STUFEN and kampagne.ARTEN_KONTAKT == fakten.ARTEN_KONTAKT


def test_pfad_und_seite():
    assert kampagne.pfad(K1) == f"/oberflaeche/plan/kampagne/{K1}" and kampagne.SEITE == "/plan"


def test_menuepunkt_bleibt_aktiv(c, a):
    t = c.get(SEITE, headers=H).text
    assert '<a href="/oberflaeche/plan" class="aktiv" aria-current="page">' in t


def test_server_haengt_die_wege_ein():
    from spaces.marketing.api import server
    pfade = {getattr(r, "path", "") for r in server.app.routes}
    for pfad in ("/oberflaeche/plan/kampagne/{kid}", "/oberflaeche/plan/kampagne/{kid}/entscheiden",
                 "/oberflaeche/plan/kampagne/{kid}/aendern", "/oberflaeche/plan/kampagne/{kid}/beitrag",
                 "/oberflaeche/plan/kampagne/status"):
        assert pfad in pfade


# --- Datenzugang ---------------------------------------------------------------------------------

class FalscheRoute:
    def __init__(self, antwort=None, fehler=None):
        self.antwort, self.fehler, self.werte = antwort, fehler, None

    def __call__(self, **werte):
        self.werte = werte
        if self.fehler:
            raise self.fehler
        return self.antwort


def test_daten_kampagne(monkeypatch):
    from spaces.marketing.api import kampagnen as api_kampagnen
    monkeypatch.setenv(daten.PULT_ENV, "pult-test")
    eine = FalscheRoute({"kampagne": winteraktion()})
    monkeypatch.setattr(api_kampagnen, "pult_eine", eine)
    assert daten.kampagne("probe_103", K1)["name"] == "Winteraktion"
    assert eine.werte == {"kid": K1, "mandant": "probe_103", "x_pult_key": "pult-test"}
    eine.werte = None
    assert daten.kampagne("probe_103", "kein-uuid") is None and eine.werte is None
    monkeypatch.setattr(api_kampagnen, "pult_eine", FalscheRoute(fehler=HTTPException(404, "weg")))
    assert daten.kampagne("probe_103", K1) is None
    monkeypatch.setattr(api_kampagnen, "pult_eine", FalscheRoute(fehler=HTTPException(503, "db weg")))
    with pytest.raises(daten.DatenFehler) as f:
        daten.kampagne("probe_103", K1)
    assert f.value.art == "nicht_erreichbar"
    monkeypatch.setattr(api_kampagnen, "pult_eine", FalscheRoute(fehler=HTTPException(401, "key")))
    with pytest.raises(daten.DatenFehler) as f:
        daten.kampagne("probe_103", K1)
    assert f.value.art == "nicht_verbunden"
    monkeypatch.setattr(api_kampagnen, "pult_eine", FalscheRoute({"kampagne": "kaputt"}))
    with pytest.raises(daten.DatenFehler):
        daten.kampagne("probe_103", K1)


def test_daten_schreiben(monkeypatch):
    from spaces.marketing.api import kampagnen as api_kampagnen
    from spaces.marketing.api import plan as api_plan
    monkeypatch.setenv(daten.PULT_ENV, "pult-test")
    aendern, entscheiden = FalscheRoute({"status": "vorschlag"}), FalscheRoute(
        {"status": "geplant", "bestaetigt": 2, "abgesagt": 0})
    anlegen = FalscheRoute({"id": B1})
    monkeypatch.setattr(api_kampagnen, "pult_aendern", aendern)
    monkeypatch.setattr(api_kampagnen, "pult_entscheiden", entscheiden)
    monkeypatch.setattr(api_plan, "pult_anlegen", anlegen)
    assert daten.kampagne_aendern("probe_103", K1, {"anlass": "", "kanaele": [], "fremd": 1}) == "vorschlag"
    assert aendern.werte == {"kid": K1, "x_pult_key": "pult-test",
                             "payload": {"anlass": "", "kanaele": [], "mandant": "probe_103"}}
    assert daten.kampagne_entscheiden("probe_103", K1, "bestaetigen", "egal") == {
        "status": "geplant", "bestaetigt": 2, "abgesagt": 0}
    assert entscheiden.werte["payload"] == {"mandant": "probe_103", "wahl": "bestaetigen"}
    daten.kampagne_entscheiden("probe_103", K1, "neu_planen", "Mehr Video")
    assert entscheiden.werte["payload"] == {"mandant": "probe_103", "wahl": "neu_planen", "wunsch": "Mehr Video"}
    assert daten.kampagne_beitrag("probe_103", K1, "2026-12-12", "sales", "T", "N") == B1
    assert anlegen.werte["payload"] == {"mandant": "probe_103", "datum": "2026-12-12", "art": "sales", "titel": "T",
                                        "notiz": "N", "kampagne": K1}
    monkeypatch.setattr(api_kampagnen, "pult_entscheiden",
                        FalscheRoute(fehler=HTTPException(409, "Kampagne ist abgeschlossen oder abgesagt")))
    with pytest.raises(daten.DatenFehler) as f:
        daten.kampagne_entscheiden("probe_103", K1, "bestaetigen")
    assert f.value.art == "abgelehnt" and f.value.grund == "Kampagne ist abgeschlossen oder abgesagt"
    monkeypatch.setattr(api_kampagnen, "pult_aendern",            # B7: aendern gibt den Stand jetzt als 409
                        FalscheRoute(fehler=HTTPException(409, "Kampagne ist abgeschlossen oder abgesagt")))
    with pytest.raises(daten.DatenFehler) as f:
        daten.kampagne_aendern("probe_103", K1, {"anlass": "Neu"})
    assert f.value.art == "abgelehnt" and f.value.grund == "Kampagne ist abgeschlossen oder abgesagt"
    monkeypatch.setattr(api_plan, "pult_anlegen", FalscheRoute({}))
    with pytest.raises(daten.DatenFehler):
        daten.kampagne_beitrag("probe_103", K1, "2026-12-12", "sales", "T", "N")


def test_daten_zielgruppe_zahlen(monkeypatch):
    from spaces.marketing.api import kampagnen as api_kampagnen
    monkeypatch.setenv(daten.PULT_ENV, "pult-test")
    zahlen = FalscheRoute({"kontakte": 84, "newsletter_hoechstens": 51, "ohne_einwilligung": 33, "name": "x"})
    monkeypatch.setattr(api_kampagnen, "pult_zielgruppe", zahlen)
    assert daten.zielgruppe_zahlen("probe_103", ["contacted", "replied"], "alle") == {
        "kontakte": 84, "newsletter_hoechstens": 51, "ohne_einwilligung": 33}
    assert zahlen.werte == {"mandant": "probe_103", "stufen": "contacted,replied", "art": "alle",
                            "x_pult_key": "pult-test"}
    for fehler in (HTTPException(404, "kein Laden"), HTTPException(503, "db weg"), HTTPException(401, "key"),
                   RuntimeError("roh")):
        monkeypatch.setattr(api_kampagnen, "pult_zielgruppe", FalscheRoute(fehler=fehler))
        assert daten.zielgruppe_zahlen("probe_103", [], "alle") is None
    for kaputt in ({"kontakte": "84", "newsletter_hoechstens": 1, "ohne_einwilligung": 1},
                   {"kontakte": True, "newsletter_hoechstens": 1, "ohne_einwilligung": 1}, {}, None):
        monkeypatch.setattr(api_kampagnen, "pult_zielgruppe", FalscheRoute(kaputt))
        assert daten.zielgruppe_zahlen("probe_103", [], "alle") is None
