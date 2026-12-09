"""Marketing-Oberflaeche, gemeinsamer Chat (Stufe 1, 08.12.2026): eine Leiste mit dem gemeinsamen Chatfenster
<vm-chat> auf jeder Seite mit Firma, ein Verlauf je Firma. Ohne Datenbank und ohne Modell: daten.* sind Attrappen,
Firmen und Saetze sind erfunden; es entsteht keine Runde und nichts geht hinaus. Die Bitte laeuft durch den echten
Verteiler (chat.verteiler), nur das Anlegen in der Datenbank ist ersetzt.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Eine Seite ohne Leiste oder mit zwei Leisten; Skript auf einer Seite ohne Firma oder auf einer Fehlerseite;
Inline-Skript; eine Kopie von vm-chat.js statt der gemeinsamen Datei; eine Bitte ohne CSRF, ohne Schluessel oder
von fremder Seite; eine Firma aus dem Koerper statt aus dem Cookie; ein Seitenbezug aus dem Browser, der
ungeprueft durchgeht; ein Befehl, der ueber die Leiste durchgeht; ein Datenbankzugriff beim Bauen der Seite;
ein Knopf mit einem Ziel ausserhalb der Oberflaeche; ein Schluessel in der Seite.
"""
from __future__ import annotations

import json
import re

import pytest
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import assistent, daten, huelle, sprache
from spaces.marketing.chat import verteiler

KEY = "test-ui-schluessel-leiste"
H = {"Authorization": f"Bearer {KEY}"}
FIRMEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True}, {"id": "beta", "name": "Beta KG", "aktiv": True}]
NEU = "neu-1234"
OFFEN = [{"id": NEU, "name": "Beispiel Werkstatt", "aktiv": False, "einrichtung": "laeuft"}]
R1 = "aaaaaaaa-1111-4111-8111-111111111111"
B1 = "bbbbbbbb-2222-4222-8222-222222222222"
K1 = "cccccccc-3333-4333-8333-333333333333"
SEITEN = ("/oberflaeche/newsletter", "/oberflaeche/plan", "/oberflaeche/marke", "/oberflaeche/reels",
          "/oberflaeche/podcast", "/oberflaeche/werkbank")
LEER_DE = ("Sag, was du brauchst. Ich arbeite mit dem, was auf dieser Seite offen ist, und gebe an den passenden "
           "Bereich weiter.")

VERLAUF = [
    {"kennung": f"marke:{R1}", "bereich": "marke", "bezug": {}, "quelle": "leiste", "nachricht": "Wärmer bitte",
     "antwort": "Vorschlag liegt oben.", "hinweise": ["Kontrast geprüft"], "status": "fertig", "angelegt": [],
     "eltern": None, "kann": ["rueckgaengig"], "erstellt_am": "2026-12-08T10:00:00+00:00"},
    {"kennung": "bitte:b2", "bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05", "titel": "Mai 2027"},
     "quelle": "leiste", "nachricht": "Was steht im Mai an?", "antwort": None, "hinweise": [], "status": "wartet",
     "angelegt": None, "eltern": None, "kann": ["stoppen"], "erstellt_am": "2026-12-08T10:01:00+00:00"},
    {"kennung": "bitte:b3", "bereich": "plan", "bezug": {"bereich": "plan"}, "quelle": "uebergabe",
     "nachricht": "Termin für den Mai-Newsletter", "antwort": "Termin vorgeschlagen.", "hinweise": [],
     "status": "fertig", "eltern": "bitte:b0", "kann": [], "erstellt_am": "2026-12-08T10:02:00+00:00",
     "angelegt": [{"bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"}, "titel": "Mai-Newsletter"},
                  {"bereich": "marke", "bezug": {"bereich": "marke"}}]},
]


def _marke_stand(m):
    if m == NEU:
        return {"name": "Beispiel Werkstatt", "laeuft": True, "einrichtung": "laeuft", "einrichtung_stand": {},
                "vorschlag": None, "auftraege": [
                    {"id": K1, "art": "chat", "nachricht": "Wir heißen Beispiel", "antwort": "Notiert.",
                     "hinweise": [], "status": "fertig"},
                    {"id": "x", "art": "bearbeitung", "nachricht": "Formular", "status": "fertig"}]}
    return {"name": "Alpha", "laeuft": False, "auftraege": []}


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    gerufen = {"verlauf": [], "bitten": [], "marke": [], "marke_chat": [], "stopps": []}
    werte = {"verlauf": [dict(z) for z in VERLAUF], "firmen": FIRMEN}

    def _verlauf(m, limit=40):
        gerufen["verlauf"].append((m, limit))
        return werte["verlauf"]

    def _anlegen(felder):
        gerufen["bitten"].append(felder)
        return {"id": B1, "status": "offen", "weitergereicht": None}

    def _bitte(m, bezug, nachricht, quelle="leiste"):
        return verteiler.annehmen(_anlegen, m, bezug, nachricht, quelle=quelle)

    def _marke(m):
        gerufen["marke"].append(m)
        return _marke_stand(m)

    def _marke_chat(m, n):
        gerufen["marke_chat"].append((m, n))
        return R1

    def _stoppen(m, bid):
        gerufen["stopps"].append((m, bid))
        if bid != B1:                                   # nur B1 gehoert der Firma (wie WHERE mandant = p_mandant)
            raise daten.DatenFehler("abgelehnt", "Unbekannte Bitte")
        return "in_arbeit"

    monkeypatch.setattr(daten, "firmen", lambda: werte["firmen"])
    monkeypatch.setattr(daten, "chat_bitte_stoppen", _stoppen, raising=False)
    monkeypatch.setattr(daten, "chat_verlauf", _verlauf, raising=False)
    monkeypatch.setattr(daten, "chat_bitte", _bitte, raising=False)
    monkeypatch.setattr(daten, "marke", _marke)
    monkeypatch.setattr(daten, "marke_chat", _marke_chat)
    monkeypatch.setattr(daten, "einrichtungen", lambda: OFFEN)
    # Was die Seiten selbst lesen: leer, damit jede Seite heil baut
    for name, wert in (("newsletter", []), ("plan", []), ("kampagnen", []), ("reels", []), ("podcast", []),
                       ("geteilt", []), ("bilder", []), ("material", {}), ("werke", []),
                       ("uebergaben", {"uebergaben": []})):
        monkeypatch.setattr(daten, name, lambda *_w, _x=wert: _x)
    monkeypatch.setattr(daten, "reels_bleiben_bei_sales", lambda *_w: set())
    gerufen["werte"] = werte
    return gerufen


async def _probe_bauen(k):
    k.chat = {"bereich": "plan", "monat": "2027-05", "titel": "Mai <b>2027</b>", "fremd": "weg"}
    return "Probe", "<p>Probe</p>"


async def _probe_kaputt(k):
    k.chat = {"bereich": "plan", "monat": "2027-05", "kampagne": B1}     # zwei Stuecke: Seite bleibt heil
    return "Probe", "<p>Probe</p>"


async def _probe_editor(k):
    return "Editor", "<p>Editor</p>"


async def _probe_still(k):
    # wie die Pruefseite der Werkbank (Lange Videos 08.12.): eigenes Skript von hier, das nichts abruft
    k.skript_still = True
    return "Still", '<p>Still</p><script src="/oberflaeche/werkbank/pruefen.js" defer></script>'


@pytest.fixture
def c():
    app = FastAPI()
    probe = APIRouter()             # vor dem Router: /editor/{iid} finge die Probe unter /oberflaeche/editor/ sonst ab
    probe.add_api_route("/oberflaeche/probe", huelle.seiten_route("/plan", _probe_bauen), methods=["GET"])
    probe.add_api_route("/oberflaeche/probe-kaputt", huelle.seiten_route("/plan", _probe_kaputt), methods=["GET"])
    probe.add_api_route("/oberflaeche/editor-probe/x", huelle.seiten_route("/editor", _probe_editor), methods=["GET"])
    probe.add_api_route("/oberflaeche/editor/probe", huelle.seiten_route("/editor", _probe_editor), methods=["GET"])
    probe.add_api_route("/oberflaeche/still-probe", huelle.seiten_route("/werkbank", _probe_still), methods=["GET"])
    app.include_router(probe)
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _attr(text: str, name: str) -> str:
    m = re.search(rf'<vm-chat [^>]*\b{name}=(["\'])(.*?)\1', text, re.S)
    assert m, name
    return m.group(2)


def _bezug(text: str) -> dict:
    import html
    return json.loads(html.unescape(_attr(text, "data-bezug")))


def _senden(c, text, bezug=None, csrf=True, pfad="/oberflaeche/chat", extra=None, kopf=None):
    k = {**H, **({"X-CSRF": huelle.csrf_marke()} if csrf else {}), **(kopf or {})}
    koerper = {"nachricht": text, **({"bezug": bezug} if bezug is not None else {}), **(extra or {})}
    return c.post(pfad, headers=k, content=json.dumps(koerper))


def _skripte_nur_von_hier(text: str) -> None:
    tags = re.findall(r"<script\b[^>]*>", text, re.I)
    assert tags == ['<script src="/oberflaeche/chat/vm-chat.js" defer>',
                    '<script src="/oberflaeche/chat/leiste.js" defer>'], tags


# --- Seiten -------------------------------------------------------------------------------------

@pytest.mark.parametrize("pfad", SEITEN)
def test_jede_seite_mit_firma_hat_die_leiste(c, d, pfad):
    r = c.get(pfad, headers=H)
    assert r.status_code == 200
    assert r.text.count("<vm-chat") == 1 and r.text.count('class="chat-leiste"') == 1
    assert 'data-stand="/oberflaeche/chat.json"' in r.text and 'data-senden="/oberflaeche/chat"' in r.text
    assert f'data-csrf="{huelle.csrf_marke()}"' in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1] and "unsafe-eval" not in csp
    _skripte_nur_von_hier(r.text)
    assert KEY not in r.text
    assert r.text.count('class="mit-chat') == 1 and '<div class="haupt"><header class="kopf">' in r.text
    assert d["verlauf"] == [] and d["bitten"] == []          # beim Bauen der Seite kein Datenbankzugriff


@pytest.mark.parametrize("pfad, bereich", [("/oberflaeche/newsletter", "newsletter"), ("/oberflaeche/plan", "plan"),
                                           ("/oberflaeche/reels", "reels"), ("/oberflaeche/podcast", "podcast"),
                                           ("/oberflaeche/werkbank", "werkbank")])
def test_menuepunkt_gibt_den_bereich(c, d, pfad, bereich):
    bezug = _bezug(c.get(pfad, headers=H).text)
    assert bezug["bereich"] == bereich
    # die Planseite setzt seit Kampagnenplan Stufe 1 ihren eigenen Bezug (gezeigter Monat), die anderen nicht
    assert bezug == {"bereich": bereich} or (bereich == "plan" and set(bezug) == {"bereich", "titel", "monat"})


def test_menue_bereich_kennt_jede_seite():
    for pfad, _ in oberflaeche.SEITEN:
        assert pfad in assistent.MENUE_BEREICH, pfad
    for pfad, _ in huelle.MENUE:
        assert assistent.MENUE_BEREICH[pfad] in ("newsletter", "plan", "marke", "reels", "podcast", "werkbank")


def test_hier_zeile_folgt_der_seite(c, d):
    r = c.get("/oberflaeche/plan?monat=2026-12", headers=H)
    assert _attr(r.text, "titel") == "Hier: Kampagnenplan · Dezember 2026"
    assert _attr(r.text, "leer") == LEER_DE
    c.cookies.set(sprache.COOKIE, "en")
    r = c.get("/oberflaeche/plan?monat=2026-12", headers=H)
    assert _attr(r.text, "titel") == "Here: Campaign plan · December 2026"
    r = c.get("/oberflaeche/reels", headers=H)              # ohne eigenen Bezug: nur der Bereich des Menuepunkts
    assert _attr(r.text, "titel") == "Here: Reels"
    assert _attr(r.text, "data-t-einklappen") == assistent.TEXTE["en"]["einklappen"]


def test_seitenbezug_der_seite_steht_im_titel_und_in_data_bezug(c, d):
    r = c.get("/oberflaeche/probe", headers=H)
    assert r.status_code == 200 and r.text.count("<vm-chat") == 1
    assert _attr(r.text, "titel") == "Hier: Kampagnenplan · Mai &lt;b&gt;2027&lt;/b&gt;"
    assert "<b>2027</b>" not in r.text
    assert _bezug(r.text) == {"bereich": "plan", "titel": "Mai <b>2027</b>", "monat": "2027-05"}
    # ein kaputter Bezug der Seite kostet nie die Seite: dann gilt der Menuepunkt
    r = c.get("/oberflaeche/probe-kaputt", headers=H)
    assert r.status_code == 200 and _bezug(r.text) == {"bereich": "plan"}


def test_markenseite_hat_genau_eine_leiste_mit_bereich_marke(c, d):
    r = c.get("/oberflaeche/marke", headers=H)
    assert r.status_code == 200
    assert r.text.count("<vm-chat") == 1 and r.text.count('class="mit-chat') == 1
    assert r.text.count('<div class="haupt">') == 1
    assert _bezug(r.text) == {"bereich": "marke"} and _attr(r.text, "titel") == "Hier: Marke"
    _skripte_nur_von_hier(r.text)
    haupt, _ = _eine_leiste_ohne_alten_rahmen(r.text)       # Reiter (Markenseite Stufe 1) im Hauptteil
    assert haupt.index('<div class="haupt">') < haupt.index('<div class="marke-reiter">')
    # "Von Hand ändern" (?aendern=<gruppe>): das Formular der Gruppe steht im Hauptteil, die Leiste bleibt eine
    r = c.get("/oberflaeche/marke?aendern=auftritt", headers=H)
    haupt, _ = _eine_leiste_ohne_alten_rahmen(r.text)
    assert r.status_code == 200 and "<form" in haupt and _bezug(r.text) == {"bereich": "marke"}


MARKEN = [{"id": "alpha", "name": "Alpha GmbH", "aktiv": True, "einrichtung": None, "profil": None, "pflichtteil": {}},
          {"id": "beta", "name": "Beta KG", "aktiv": True, "einrichtung": None, "profil": None, "pflichtteil": {}}]
ALLE = "/oberflaeche/marke?ansicht=alle"


@pytest.fixture
def marken(d, monkeypatch):
    """Reiter "Alle Marken" und Loeschen (Markenseite Stufe 1): erfundene Marken, die Vorschau nur lesend, das
    Loeschen wird nur gemerkt (nie echt)."""
    d["geloescht"] = []
    monkeypatch.setattr(daten, "marken_alle", lambda: [dict(m) for m in MARKEN])
    monkeypatch.setattr(daten, "marke_loeschen_vorschau", lambda mid: {
        "mandant": mid, "name": next(m["name"] for m in MARKEN if m["id"] == mid), "aktiv": True, "verteiler": False,
        "laeuft": False, "zahlen": {"inhalte": 1, "plan": 0, "kampagnen": 0, "reels": 0, "folgen": 0,
                                    "lange_videos": 0, "vorlagen": 0, "unterlagen": 0, "auftraege_offen": 0}})
    monkeypatch.setattr(daten, "marke_loeschen", lambda mid, von: d["geloescht"].append(mid))
    return d


def _eine_leiste_ohne_alten_rahmen(text: str) -> tuple[str, str]:
    """Genau eine Leiste (die gemeinsame aus huelle.seite), kein zweiter Rahmen; gibt (Hauptteil, Leiste)."""
    assert text.count("<vm-chat") == 1 and text.count('class="chat-leiste"') == 1
    assert text.count('class="mit-chat') == 1 and text.count('<div class="haupt">') == 1
    _skripte_nur_von_hier(text)
    haupt, leiste = text.split('<aside class="chat-leiste"', 1)
    assert "</aside>" not in haupt and "<form" not in leiste.split("</aside>", 1)[0]
    return haupt, leiste


def test_alle_marken_hat_genau_eine_leiste_mit_bereich_marke(c, marken):
    r = c.get(ALLE, headers=H)
    assert r.status_code == 200
    haupt, _ = _eine_leiste_ohne_alten_rahmen(r.text)
    assert '<div class="marke-reiter">' in haupt and '<ul class="marken-liste">' in haupt
    assert haupt.index('<div class="haupt">') < haupt.index('<div class="marke-reiter">')    # Reiter im Hauptteil
    assert _bezug(r.text) == {"bereich": "marke"} and _attr(r.text, "titel") == "Hier: Marke"
    assert 'data-stand="/oberflaeche/chat.json"' in r.text and 'data-senden="/oberflaeche/chat"' in r.text


def test_loeschen_bestaetigung_hat_die_leiste_und_ihr_formular_bleibt(c, marken):
    """Die Bestaetigung (GET ?ansicht=alle&loeschen=<id>) und ihre Wiederholung nach einem falschen Namen (422):
    eine Leiste daneben, das Formular mit CSRF, Kennung, Namensfeld und Knopf steht ganz im Hauptteil."""
    for r in (c.get(f"{ALLE}&loeschen=beta", headers=H),
              c.post("/oberflaeche/marke/loeschen", headers=H, follow_redirects=False,
                     data={"id": "beta", "name": "falsch", "csrf": huelle.csrf_marke()})):
        assert r.status_code in (200, 422)
        haupt, _ = _eine_leiste_ohne_alten_rahmen(r.text)
        form = haupt.split('<form method="post" action="/oberflaeche/marke/loeschen"', 1)[1].split("</form>", 1)[0]
        assert f'name="csrf" value="{huelle.csrf_marke()}"' in form and 'name="id" value="beta"' in form
        assert '<input type="text" name="name"' in form and '<button type="submit" class="gefahr">' in form
        assert "vm-chat" not in form and _bezug(r.text) == {"bereich": "marke"}
    assert r.status_code == 422 and marken["geloescht"] == []


def test_einrichtung_zeigt_nur_ihren_faden(c, d):
    r = c.get(f"/oberflaeche/marke?einrichtung={NEU}", headers=H)
    assert r.status_code == 200 and r.text.count("<vm-chat") == 1
    _eine_leiste_ohne_alten_rahmen(r.text)
    stand, senden = _attr(r.text, "data-stand"), _attr(r.text, "data-senden")
    assert stand.endswith(f"?einrichtung={NEU}") and senden.endswith(f"?einrichtung={NEU}")
    assert _attr(r.text, "titel") == assistent.TEXTE["de"]["leiste_einrichtung"]
    assert _attr(r.text, "leer") == assistent.TEXTE["de"]["leiste_einrichtung_leer"]
    # der Stand der Einrichtung kommt nur aus ihren Chat-Runden, nicht aus dem Verlauf der Firma
    for weg in (stand, f"/oberflaeche/chat.json?einrichtung={NEU}"):
        j = c.get(weg, headers=H).json()
        assert j["laeuft"] is True and [z["satz"] for z in j["verlauf"]] == ["Wir heißen Beispiel"]
        assert j["verlauf"][0] == {"kennung": f"marke:{K1}", "satz": "Wir heißen Beispiel", "text": "Notiert.",
                                   "status": "fertig", "etikett": "Marke", "kind": False, "knopf": None,
                                   "kann": []}
    assert d["verlauf"] == [] and d["marke"][-1] == NEU
    r = c.post(senden, headers={**H, "X-CSRF": huelle.csrf_marke()}, content=json.dumps({"nachricht": "Hallo"}))
    assert r.status_code == 200 and r.json() == {"kennung": f"marke:{R1}"}
    assert d["marke_chat"] == [(NEU, "Hallo")] and d["bitten"] == []
    assert c.get("/oberflaeche/chat.json?einrichtung=fremd", headers=H).status_code == 422


def test_eingeklappt_per_cookie(c, d):
    r = c.get("/oberflaeche/plan", headers=H)
    assert 'class="mit-chat"' in r.text and 'aria-expanded="true"' in r.text
    assert 'aria-controls="mk-chat"' in r.text and '<vm-chat id="mk-chat"' in r.text
    assert '<span class="chat-punkt" hidden></span>' in r.text
    c.cookies.set(assistent.COOKIE_LEISTE, "zu")
    r = c.get("/oberflaeche/plan", headers=H)
    assert 'class="mit-chat zu"' in r.text and 'aria-expanded="false"' in r.text
    assert r.text.count("<vm-chat") == 1


def test_seite_ohne_firma_und_fehlerseite_ohne_leiste(c, d, monkeypatch):
    d["werte"]["firmen"] = [{"id": "ruhend", "name": "Ruhend", "aktiv": False}]
    r = c.get("/oberflaeche/plan", headers=H)
    assert r.status_code == 200 and "<vm-chat" not in r.text and "mit-chat" not in r.text
    assert "<script" not in r.text and "script-src" not in r.headers["content-security-policy"]
    d["werte"]["firmen"] = FIRMEN
    for r in (c.get("/oberflaeche/plan"), c.get("/oberflaeche/gibt-es-nicht", headers=H)):
        assert "<vm-chat" not in r.text and "<script" not in r.text
    def _kaputt(*_w):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "newsletter", _kaputt)
    r = c.get("/oberflaeche/newsletter", headers=H)
    assert r.status_code == 503 and "<vm-chat" not in r.text and "<script" not in r.text
    assert "script-src" not in r.headers["content-security-policy"]


def test_eigenes_stilles_skript_und_leiste_ein_script_src(c, d):
    """Seite mit eigenem Skript ohne Abrufe (k.skript_still, Pruefseite der Werkbank) und der Leiste: genau eine
    script-src und eine connect-src, beide nur 'self' (zwei script-src liesse der Browser die zweite fallen)."""
    r = c.get("/oberflaeche/still-probe", headers=H)
    csp = r.headers["content-security-policy"]
    assert r.status_code == 200 and r.text.count("<vm-chat") == 1 and r.text.count("<script") == 3
    assert csp == huelle.CSP + "; script-src 'self'; connect-src 'self'"
    assert csp.count("script-src") == 1 and csp.count("connect-src") == 1
    # ohne Firma keine Leiste: dann bleibt es beim stillen Skript, ohne connect-src
    from starlette.requests import Request
    anfrage = Request({"type": "http", "method": "GET", "path": "/oberflaeche/still-probe", "query_string": b"",
                       "headers": [], "scheme": "http", "server": ("test", 80)})
    k = huelle.Kontext(request=anfrage, sprache="de", firma=None, skript_still=True)
    assert huelle.seite(k, "/werkbank", "Still", "<p>x</p>").headers["content-security-policy"] == \
        huelle.CSP + "; script-src 'self'"


def test_editorseite_bleibt_ohne_leiste(c, d):
    # Stufe 3: der Newsletter-Editor bekommt die Leiste erst mit eigenem Platz
    r = c.get("/oberflaeche/editor/probe", headers=H)
    assert r.status_code == 200 and "<vm-chat" not in r.text and "<script" not in r.text
    assert "script-src" not in r.headers["content-security-policy"]
    k = huelle.Kontext(request=None, sprache="de", firma="alpha")
    assert assistent.leiste_fuer(k, "/editor") == "" and k.skript is False
    # die Regel ist der Pfad des Editors, nicht der Inhalt der Seite: derselbe Bau daneben hat die Leiste
    assert c.get("/oberflaeche/editor-probe/x", headers=H).text.count("<vm-chat") == 1


def test_ohne_gemeinsame_datei_bleibt_die_seite_ohne_leiste(c, d, monkeypatch, tmp_path):
    # Schlanker Checkout (nur spaces/marketing): keine Leiste, kein Skript, Seite bleibt heil
    monkeypatch.setattr(assistent, "VM_CHAT", tmp_path / "fehlt.js")
    for pfad in ("/oberflaeche/marke", "/oberflaeche/plan"):
        r = c.get(pfad, headers=H)
        assert r.status_code == 200
        assert "<vm-chat" not in r.text and "mit-chat" not in r.text and "<script" not in r.text
        assert "script-src" not in r.headers.get("content-security-policy", "")


def test_skripte_sind_die_gemeinsame_datei(c, d):
    r = c.get("/oberflaeche/chat/vm-chat.js", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    assert r.content == assistent.VM_CHAT.read_bytes()
    assert assistent.VM_CHAT.as_posix().endswith("spaces/coding/seite/vm-chat.js")
    assert c.get("/oberflaeche/chat/leiste.js", headers=H).status_code == 200
    assert c.get("/oberflaeche/chat/andere.js", headers=H).status_code == 404
    assert c.get("/oberflaeche/chat/vm-chat.js").status_code == 401


# --- Stand --------------------------------------------------------------------------------------

def test_stand_form_etikett_kind_knopf(c, d):
    r = c.get("/oberflaeche/chat.json", headers=H)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    j = r.json()
    assert j["laeuft"] is True
    assert j["verlauf"] == [
        {"kennung": f"marke:{R1}", "satz": "Wärmer bitte", "text": "Vorschlag liegt oben.\nKontrast geprüft",
         "status": "fertig", "etikett": "Marke", "kind": False, "knopf": None, "kann": ["rueckgaengig"]},
        {"kennung": "bitte:b2", "satz": "Was steht im Mai an?", "text": "In der Warteschlange.", "status": "wartet",
         "etikett": "Kampagnenplan · Mai 2027", "kind": False, "knopf": None, "kann": ["stoppen"]},
        {"kennung": "bitte:b3", "satz": "Termin für den Mai-Newsletter", "text": "Termin vorgeschlagen.",
         "status": "fertig", "etikett": "Kampagnenplan", "kind": True,
         "knopf": {"text": "In Kampagnenplan ansehen", "ziel": "/oberflaeche/plan?monat=2027-05"}, "kann": []}]
    assert d["verlauf"] == [("alpha", 40)]
    c.cookies.set(sprache.COOKIE, "en")
    v = c.get("/oberflaeche/chat.json", headers=H).json()["verlauf"]
    assert v[1]["etikett"] == "Campaign plan · Mai 2027" and v[1]["text"] == assistent.TEXTE["en"]["wartet"]
    assert v[2]["knopf"]["text"] == "View in Campaign plan"


def test_stand_laeuft_hoechstens_vierzig_und_knopf_nur_mit_ziel(c, d):
    d["werte"]["verlauf"] = [{**VERLAUF[0], "kennung": f"bitte:{n}", "status": "fertig"} for n in range(50)]
    d["werte"]["verlauf"][-1]["angelegt"] = [{"bereich": "allgemein", "bezug": {}},
                                             {"bereich": "plan", "bezug": {"monat": "2027-05"}}]
    j = c.get("/oberflaeche/chat.json", headers=H).json()
    assert len(j["verlauf"]) == 40 and j["verlauf"][0]["kennung"] == "bitte:10" and j["laeuft"] is False
    assert j["verlauf"][-1]["knopf"] is None             # nur der erste Eintrag zaehlt; allgemein hat keine Seite
    for st in ("offen", "in_arbeit"):
        d["werte"]["verlauf"] = [{**VERLAUF[0], "status": st}]
        assert c.get("/oberflaeche/chat.json", headers=H).json()["laeuft"] is True


def test_stand_ohne_zugang_oder_daten(c, d, monkeypatch):
    assert c.get("/oberflaeche/chat.json").status_code == 401
    def _kaputt(*_w, **_k):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "chat_verlauf", _kaputt)
    r = c.get("/oberflaeche/chat.json", headers=H)
    assert r.status_code == 503 and r.json()["grund"] == assistent.TEXTE["de"]["f_nicht_lesbar"]


def test_stand_und_senden_folgen_der_firma_im_cookie(c, d):
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    assert c.get("/oberflaeche/chat.json?mandant=alpha&firma=alpha", headers=H).status_code == 200
    assert d["verlauf"] == [("beta", 40)]
    r = _senden(c, "Hallo", {"bereich": "plan", "mandant": "alpha", "firma": "alpha"},
                extra={"mandant": "alpha", "firma": "alpha"})
    assert r.status_code == 200 and d["bitten"][0]["mandant"] == "beta"
    c.cookies.set(huelle.COOKIE_FIRMA, "gibt-es-nicht")
    c.get("/oberflaeche/chat.json", headers=H)
    assert d["verlauf"][-1] == ("alpha", 40)


# --- Senden -------------------------------------------------------------------------------------

def test_senden_nur_mit_csrf(c, d):
    assert _senden(c, "Hallo", csrf=False).status_code == 403
    assert c.post("/oberflaeche/chat", headers={**H, "X-CSRF": "falsch"},
                  content='{"nachricht": "x"}').status_code == 403
    assert _senden(c, "Hallo", kopf={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/oberflaeche/chat", headers={"X-CSRF": huelle.csrf_marke()},
                  content='{"nachricht": "x"}').status_code == 401
    assert d["bitten"] == [] and d["marke_chat"] == []


def test_senden_legt_bitte_mit_bezug_an(c, d):
    r = _senden(c, "  Was steht im Mai an?  ", {"bereich": "plan", "monat": "2027-05", "titel": "Mai 2027"})
    assert r.status_code == 200 and r.json() == {"kennung": f"bitte:{B1}"}
    assert d["bitten"] == [{"mandant": "alpha", "bereich": "plan",
                            "bezug": {"bereich": "plan", "titel": "Mai 2027", "monat": "2027-05"},
                            "quelle": "leiste", "nachricht": "Was steht im Mai an?", "eltern": None, "ziel": "",
                            "fremdtext": False}]
    assert _senden(c, "Wärmer bitte", {"bereich": "marke"}).status_code == 200
    assert d["bitten"][-1]["bereich"] == "marke" and d["bitten"][-1]["ziel"] == "marke"
    assert _senden(c, "Ohne Bezug").status_code == 200 and d["bitten"][-1]["bereich"] == "allgemein"


def test_senden_mit_verbogenem_bezug(c, d):
    r = _senden(c, "Hallo", {"bereich": "<script>alert(1)</script>", "titel": "<b>" + "x" * 200, "inhalt": "kein"})
    assert r.status_code == 200
    bezug = d["bitten"][-1]["bezug"]
    assert d["bitten"][-1]["bereich"] == "allgemein" and bezug["bereich"] == "allgemein"
    assert len(bezug["titel"]) == 80 and "inhalt" not in bezug
    n = len(d["bitten"])
    text_bezug = assistent.TEXTE["de"]["f_bezug"]
    for verbogen in ({"bereich": "plan", "monat": "2027-05", "kampagne": B1}, {"bereich": "plan", "titel": "x" * 3000}):
        r = _senden(c, "Hallo", verbogen)
        assert r.status_code == 422 and r.json()["grund"] == text_bezug
    assert len(d["bitten"]) == n


@pytest.mark.parametrize("text,teil", [("/marke_neu Neue Firma", "Befehle"), ("", "Ohne Bitte"),
                                       ("   ", "Ohne Bitte"), ("x" * 2001, "zu lang")],
                         ids=["befehl", "leer", "nur_leerzeichen", "zu_lang"])
def test_senden_lehnt_befehle_und_unsinn_ab(c, d, text, teil):
    r = _senden(c, text, {"bereich": "plan"})
    assert r.status_code == 422 and teil in r.json()["grund"] and d["bitten"] == []


@pytest.mark.parametrize("koerper", ["kein json", "[1, 2]", json.dumps({"nachricht": "x" * 9000})],
                         ids=["kein_json", "liste", "ueber_8kb"])
def test_senden_lehnt_kaputten_koerper_ab(c, d, koerper):
    r = c.post("/oberflaeche/chat", headers={**H, "X-CSRF": huelle.csrf_marke()}, content=koerper)
    assert r.status_code == 422 and d["bitten"] == []


def test_senden_abgelehnt_zeigt_grund(c, d, monkeypatch):
    def _abgelehnt(*_w, **_k):
        raise daten.DatenFehler("abgelehnt", "Es warten schon fünf Bitten")
    monkeypatch.setattr(daten, "chat_bitte", _abgelehnt)
    r = _senden(c, "Noch was", {"bereich": "plan"})
    assert r.status_code == 422 and r.json()["grund"] == "Es warten schon fünf Bitten"

    def _weg(*_w, **_k):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "chat_bitte", _weg)
    r = _senden(c, "Noch was", {"bereich": "plan"})
    assert r.status_code == 503 and r.json()["grund"] == assistent.TEXTE["de"]["js_nicht_angekommen"]


# --- Stoppen (Stufe 2, Task 7) ------------------------------------------------------------------

def test_zeile_reicht_kann_durch(c, d):
    """kann aus chat_verlauf geht als Liste von Texten in den Stand (den Knopf baut chat_leiste.js); alles andere
    wird zu [] bzw. faellt weg."""
    d["werte"]["verlauf"] = [
        {**VERLAUF[1], "kennung": "bitte:x1", "status": "in_arbeit", "kann": ["stoppen"]},
        {**VERLAUF[1], "kennung": "newsletter:x2", "status": "in_arbeit", "kann": ["stoppen"]},
        {**VERLAUF[1], "kennung": "bitte:x3", "kann": ["stoppen", 7, None, {"a": 1}]},
        {**VERLAUF[1], "kennung": "bitte:x4", "kann": "stoppen"},
        {**{k: v for k, v in VERLAUF[1].items() if k != "kann"}, "kennung": "bitte:x5"}]
    v = c.get("/oberflaeche/chat.json", headers=H).json()["verlauf"]
    assert [z["kann"] for z in v] == [["stoppen"], ["stoppen"], ["stoppen"], [], []]
    assert assistent._zeile({"kennung": "bitte:x", "kann": ["stoppen"]}, "de")["kann"] == ["stoppen"]


def test_leiste_hat_stopp_attribute(c, d):
    text = c.get("/oberflaeche/plan", headers=H).text
    assert _attr(text, "data-stoppen") == "/oberflaeche/chat/stoppen"
    assert _attr(text, "data-t-stoppen") == "Stoppen"
    c.cookies.set(sprache.COOKIE, "en")
    assert _attr(c.get("/oberflaeche/plan", headers=H).text, "data-t-stoppen") == "Stop"
    assert assistent.TEXTE["de"]["stoppen"] == "Stoppen" and assistent.TEXTE["en"]["stoppen"] == "Stop"


def _stoppen(c, kennung, csrf=True, kopf=None, koerper=None):
    k = {**H, "Content-Type": "application/x-www-form-urlencoded",
         **({"X-CSRF": huelle.csrf_marke()} if csrf else {}), **(kopf or {})}
    return c.post("/oberflaeche/chat/stoppen", headers=k,
                  content=koerper if koerper is not None else f"kennung={kennung}")


def test_oberflaeche_stoppen_braucht_csrf(c, d):
    kennung = f"bitte:{B1}"
    assert _stoppen(c, kennung, csrf=False).status_code == 403
    assert _stoppen(c, kennung, csrf=False, kopf={"X-CSRF": "falsch"}).status_code == 403
    assert _stoppen(c, kennung, kopf={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/oberflaeche/chat/stoppen", headers={"X-CSRF": huelle.csrf_marke()},
                  content=f"kennung={kennung}").status_code == 401
    # Ein Formularfeld csrf ersetzt den Kopf nicht
    assert _stoppen(c, kennung, csrf=False, koerper=f"kennung={kennung}&csrf={huelle.csrf_marke()}"
                    ).status_code == 403
    assert d["stopps"] == []
    # Mit Kopf: die eigene Bitte, Firma aus dem Cookie (nicht aus dem Koerper)
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    r = _stoppen(c, kennung, koerper=f"kennung=bitte%3A{B1}&mandant=alpha&firma=alpha")
    assert r.status_code == 200 and r.json() == {"status": "in_arbeit"}
    assert d["stopps"] == [("beta", B1)]
    # Fremde oder unbekannte Bitte: 404
    r = _stoppen(c, f"bitte:{R1}")
    assert r.status_code == 404 and r.json()["grund"] == assistent.TEXTE["de"]["f_auftrag"]
    assert d["stopps"][-1] == ("beta", R1)
    # Nur Bitten: andere Kennungen, kaputte Kennungen und zu grosse Koerper ohne Aufruf 422
    n = len(d["stopps"])
    for falsch in (f"newsletter:{B1}", f"marke:{B1}", "bitte:kein-uuid", "", f"bitte:{B1}&kennung=bitte:{R1}"):
        assert _stoppen(c, falsch).status_code == 422, falsch
    assert _stoppen(c, "", koerper=f"kennung=bitte:{B1}&rest=" + "x" * 2000).status_code == 422
    assert len(d["stopps"]) == n


def test_oberflaeche_stoppen_daten_weg_503(c, d, monkeypatch):
    def _weg(*_w, **_k):
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "chat_bitte_stoppen", _weg)
    r = _stoppen(c, f"bitte:{B1}")
    assert r.status_code == 503 and r.json()["grund"] == assistent.TEXTE["de"]["f_stoppen"]


def test_daten_chat_bitte_stoppen_ruft_den_pult_weg(monkeypatch):
    from spaces.marketing.api import chat_bitten
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-schluessel")
    gesehen = []

    def _pult(bid, mandant=None, x_pult_key=None):
        gesehen.append((bid, mandant, x_pult_key))
        return {"status": "in_arbeit"}

    monkeypatch.setattr(chat_bitten, "bitte_stoppen", _pult)
    assert daten.chat_bitte_stoppen("beta", B1) == "in_arbeit"
    assert gesehen == [(B1, "beta", "test-pult-schluessel")]

    def _fremd(bid, mandant=None, x_pult_key=None):
        raise HTTPException(404, "Unbekannte Bitte")
    monkeypatch.setattr(chat_bitten, "bitte_stoppen", _fremd)
    with pytest.raises(daten.DatenFehler) as fehler:
        daten.chat_bitte_stoppen("beta", B1)
    assert fehler.value.art == "abgelehnt"


# --- Alte Wege ----------------------------------------------------------------------------------

def test_alte_wege_leiten_weiter(c, d):
    r = c.get("/oberflaeche/chat/marke.json", headers=H)
    assert r.status_code == 200 and r.json()["verlauf"][0]["etikett"] == "Marke"
    r = _senden(c, "Wärmer bitte", {"bereich": "plan", "monat": "2027-05"}, pfad="/oberflaeche/chat/marke")
    assert r.status_code == 200 and r.json() == {"kennung": f"bitte:{B1}"}
    assert d["bitten"][-1]["bezug"] == {"bereich": "marke"} and d["bitten"][-1]["ziel"] == "marke"
    assert c.get("/oberflaeche/chat/unbekannt.json", headers=H).status_code == 404
    assert _senden(c, "Hallo", pfad="/oberflaeche/chat/unbekannt").status_code == 404
    assert c.get("/oberflaeche/chat/marke.json").status_code == 401
    assert _senden(c, "Hallo", csrf=False, pfad="/oberflaeche/chat/marke").status_code == 403
    assert len(d["bitten"]) == 1


# --- Datenzugang --------------------------------------------------------------------------------

def test_daten_chat_bitte_ruft_den_pult_weg(monkeypatch):
    from spaces.marketing.api import chat_bitten
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-schluessel")
    gesehen = []

    def _pult(payload, x_pult_key=None):
        gesehen.append((payload, x_pult_key))
        return {"id": B1, "status": "offen", "weitergereicht": None, "kennung": f"bitte:{B1}"}

    monkeypatch.setattr(chat_bitten, "bitte_anlegen", _pult)
    assert daten.chat_bitte("alpha", {"bereich": "plan", "monat": "2027-05"}, " Hallo ") == f"bitte:{B1}"
    ((payload, schluessel),) = gesehen
    assert schluessel == "test-pult-schluessel"
    assert payload == {"mandant": "alpha", "bereich": "plan", "bezug": {"bereich": "plan", "monat": "2027-05"},
                       "quelle": "leiste", "nachricht": "Hallo", "eltern": None, "ziel": "", "fremdtext": False}
    with pytest.raises(verteiler.Abgelehnt) as fehler:
        daten.chat_bitte("alpha", {}, "/befehl")
    assert fehler.value.grund == "f_befehl" and len(gesehen) == 1

    def _voll(payload, x_pult_key=None):
        raise HTTPException(422, "Es warten schon fünf Bitten")
    monkeypatch.setattr(chat_bitten, "bitte_anlegen", _voll)
    with pytest.raises(daten.DatenFehler) as fehler:
        daten.chat_bitte("alpha", {}, "Hallo")
    assert fehler.value.art == "abgelehnt" and fehler.value.grund == "Es warten schon fünf Bitten"


def test_daten_chat_verlauf_ruft_den_pult_weg(monkeypatch):
    from spaces.marketing.api import chat_bitten
    gesehen = []

    def _pult(mandant=None, limit=40, x_pult_key=None):
        gesehen.append((mandant, limit))
        return {"verlauf": [{"kennung": "bitte:1"}, "kaputt"]}

    monkeypatch.setattr(chat_bitten, "verlauf", _pult)
    assert daten.chat_verlauf("beta") == [{"kennung": "bitte:1"}]
    assert gesehen == [("beta", 40)]


def test_texte_beider_sprachen():
    de, en = assistent.TEXTE["de"], assistent.TEXTE["en"]
    assert set(de) == set(en)
    neu = ("hier", "leiste_titel", "leiste_leer", "ansehen", "wartet", "einklappen", "ausklappen", "f_bezug",
           "js_nicht_lesbar", "js_nicht_angekommen")
    assert all(s in de and de[s].strip() and en[s].strip() for s in neu)
    assert de["hier"] == "Hier: {ort}" and en["hier"] == "Here: {ort}"
    assert de["leiste_leer"] == LEER_DE
    assert de["ansehen"] == "In {bereich} ansehen" and en["ansehen"] == "View in {bereich}"
    assert de["wartet"] == "In der Warteschlange."
    for alt in ("leiste_marke", "leiste_einrichtung", "leiste_einrichtung_leer", "f_befehl", "f_firma"):
        assert alt in de


def _regel(block: str, auswahl: str) -> str:
    """Rumpf der ersten Regel, deren Auswahl genau `auswahl` ist (ohne @media)."""
    treffer = re.search(r"(?m)^" + re.escape(auswahl) + r" \{([^}]*)\}", block)
    assert treffer, auswahl
    return treffer.group(1)


def test_stil_knopf_und_etikett_der_leiste():
    """Knopf "In ... ansehen" (button.vm-chat-knopf in div.vm-chat-antwort, neben span.vm-chat-marke) und Etikett
    (span.mk-etikett in p.vm-chat-satz, das monospace setzt) haben Regeln im eigenen Block am Ende von STIL; aeltere
    Regeln bleiben unberuehrt, und es kommt keine neue Farbe dazu (nur die Variablen des Stils)."""
    stil = huelle.STIL
    anfang = stil.index("/* Gemeinsame Chat-Leiste (08.12.)")
    alt, block = stil[:anfang], stil[anfang:]
    assert "vm-chat-knopf" not in alt and "mk-etikett" not in alt
    knopf = _regel(block, ".vm-chat-knopf")
    for teil in ("font: inherit", "background: transparent", "color: var(--text)", "border: 1px solid var(--linie)",
                 "border-radius: 10px", "cursor: pointer", "margin: 6px 8px 0 0"):
        assert teil in knopf, teil
    assert "border-color: var(--akzent)" in _regel(block, ".vm-chat-knopf:hover")
    assert "opacity: .45" in _regel(block, ".vm-chat-knopf:disabled")
    etikett = _regel(block, ".vm-chat-satz .mk-etikett")
    assert '"Segoe UI"' in etikett and "monospace" not in etikett
    neu = block[block.index(".vm-chat-knopf {"):]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(\d", neu), "neue Farbe"


def test_breite_regeln_nach_dem_leistenkommentar_und_nur_breit():
    stil = huelle.STIL
    block = stil[stil.index("/* Gemeinsame Chat-Leiste (08.12.)"):]
    breit = block[block.index("@media (min-width: 1101px)"):]
    assert "main:has(> .mit-chat) { max-width: none;" in breit
    assert "clamp(22rem, 25vw, 36rem)" in breit
    assert ".pruefen .spieler video { max-height: calc(100vh - 8rem); }" in breit
    assert (".pruefen button.sprung { font-size: .95rem; font-weight: 600; text-align: left;"
            " max-height: calc(3em + 12px);") in stil
    assert "line-clamp" not in stil                     # wirkt in Chromium nicht auf <button>
    assert ".pruefen button.sprung:focus-visible { -webkit-mask-image: none; mask-image: none; }" in stil
    assert "main { flex: 1 1 auto; min-width: 0; max-width: 80rem;" in stil   # Seiten ohne Leiste unveraendert
