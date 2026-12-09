"""Marketing-Oberflaeche: Merkzettel je Firma (Projektleiter Stufe 2, Task 8). Der Betreiber sieht die Vorschlaege
des Assistenten und die geltenden Eintraege seiner Firma, nimmt an, verwirft, aendert, loescht und legt an.

Ohne Datenbank und ohne Modell: daten.merkzettel und daten.merkzettel_aendern sind eine Attrappe mit den Regeln
aus 110 (je Firma, 1 bis 300 Zeichen, hoechstens 50, nur ein Vorschlag laesst sich annehmen oder verwerfen); die
Pult-Wege laufen gegen FalscheDB. Testfirmen firma-a und firma-b, alle Texte erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Eine Seite, die Eintraege einer anderen Firma zeigt oder eine Firma aus Adresse oder Formular nimmt (etwa
?einrichtung=); Annehmen, das nichts aendert; Verwerfen, das einen geltenden Eintrag loescht; ein zu langer Text, der
als 500 oder still endet; ein Formular ohne CSRF; eigenes Skript oder style= auf der Seite; eine Seite nur auf
Deutsch; ein Pult-Weg ohne Schluessel oder mit fremder Firma als 422 statt 404.
"""
from __future__ import annotations

import re
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche, server
from spaces.marketing.api.oberflaeche import assistent, daten, huelle
from spaces.marketing.tests.test_pult_api import FalscheDB

KEY = "test-ui-schluessel-merkzettel"
H = {"Authorization": f"Bearer {KEY}"}
SEITE = "/oberflaeche/merkzettel"
FIRMEN = [{"id": "firma-a", "name": "Firma A", "aktiv": True}, {"id": "firma-b", "name": "Firma B", "aktiv": True}]
ZU_LANG = "Merkzettel: Ein Eintrag hat 1 bis 300 Zeichen."
VOLL = "Merkzettel: Höchstens 50 Einträge je Firma."
UNBEKANNT = "Unbekannter Merkzettel-Eintrag"
KEIN_VORSCHLAG = "Nur ein Vorschlag lässt sich annehmen oder verwerfen"

A_VORSCHLAG = "11111111-1111-4111-8111-111111111111"
A_GILT = "22222222-2222-4222-8222-222222222222"
B_VORSCHLAG = "33333333-3333-4333-8333-333333333333"
B_GILT = "44444444-4444-4444-8444-444444444444"


class Zettel:
    """Attrappe der Pult-Funktionen aus 110: eine Tabelle, je Firma gefiltert, dieselben Saetze bei Ablehnung."""

    def __init__(self):
        self.zeilen = [
            {"id": A_VORSCHLAG, "mandant": "firma-a", "text": "Kurze Betreffzeilen", "stand": "vorschlag"},
            {"id": A_GILT, "mandant": "firma-a", "text": "Du statt Sie", "stand": "gilt"},
            {"id": B_VORSCHLAG, "mandant": "firma-b", "text": "Nur montags senden", "stand": "vorschlag"},
            {"id": B_GILT, "mandant": "firma-b", "text": "Immer mit Rezept", "stand": "gilt"},
        ]
        self.gelesen: list[str] = []
        self.gerufen: list[tuple] = []
        self.lesefehler: daten.DatenFehler | None = None

    def lesen(self, mandant: str) -> dict:
        self.gelesen.append(mandant)
        if self.lesefehler is not None:
            raise self.lesefehler
        eigene = [z for z in self.zeilen if z["mandant"] == mandant]
        form = lambda z: {"id": z["id"], "text": z["text"], "erstellt_am": "2026-12-09T10:00:00+00:00"}  # noqa: E731
        return {"gilt": [form(z) for z in eigene if z["stand"] == "gilt"],
                "vorschlaege": [form(z) for z in eigene if z["stand"] == "vorschlag"]}

    def _zeile(self, mandant: str, mid: str | None) -> dict:
        z = next((z for z in self.zeilen if z["id"] == mid and z["mandant"] == mandant), None)
        if z is None:
            raise daten.DatenFehler("abgelehnt", UNBEKANNT)
        return z

    def aendern(self, mandant: str, aktion: str, mid: str | None, text: str | None) -> str | None:
        self.gerufen.append((mandant, aktion, mid, text))
        if aktion in ("anlegen", "aendern"):
            text = (text or "").strip()
            if not 1 <= len(text) <= 300:
                raise daten.DatenFehler("abgelehnt", ZU_LANG)
        if aktion == "anlegen":
            if len([z for z in self.zeilen if z["mandant"] == mandant]) >= 50:
                raise daten.DatenFehler("abgelehnt", VOLL)
            neu = str(uuid.uuid4())
            self.zeilen.append({"id": neu, "mandant": mandant, "text": text, "stand": "gilt"})
            return neu
        z = self._zeile(mandant, mid)
        if aktion in ("annehmen", "verwerfen") and z["stand"] != "vorschlag":
            raise daten.DatenFehler("abgelehnt", KEIN_VORSCHLAG)
        if aktion == "annehmen":
            z["stand"] = "gilt"
        elif aktion == "aendern":
            z["text"] = text
        else:                                      # verwerfen, loeschen
            self.zeilen.remove(z)
        return None

    def texte(self, mandant: str, stand: str) -> list[str]:
        return [z["text"] for z in self.zeilen if z["mandant"] == mandant and z["stand"] == stand]


@pytest.fixture
def z(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    zettel = Zettel()
    monkeypatch.setattr(daten, "merkzettel", zettel.lesen, raising=False)
    monkeypatch.setattr(daten, "merkzettel_aendern", zettel.aendern, raising=False)
    return zettel


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _firma(c, firma: str) -> None:
    c.cookies.set(huelle.COOKIE_FIRMA, firma)


def _post(c, aktion: str, felder: dict, csrf: bool = True, frage: str = ""):
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(f"{SEITE}/{aktion}{frage}", headers=H, data=felder, follow_redirects=False)


def _haupt(text: str) -> str:
    """Der Inhalt ohne die Leiste (die steht rechts daneben)."""
    return text.split('<aside class="chat-leiste"', 1)[0]


def _abschnitt(text: str, name: str) -> str:
    return text.split(f'id="merkzettel-{name}"', 1)[1].split("</section>", 1)[0]


# --- Die sieben Tests aus dem Plan -----------------------------------------------------------------

def test_seite_zeigt_nur_eigene_eintraege(c, z):
    _firma(c, "firma-a")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200, r.text
    haupt = _haupt(r.text)
    assert "Kurze Betreffzeilen" in _abschnitt(haupt, "vorschlaege")
    assert "Du statt Sie" in _abschnitt(haupt, "gilt")
    assert "Nur montags senden" not in r.text and "Immer mit Rezept" not in r.text
    assert B_VORSCHLAG not in r.text and B_GILT not in r.text
    assert z.gelesen == ["firma-a"]
    # die andere Firma sieht nur ihre
    _firma(c, "firma-b")
    haupt = _haupt(c.get(SEITE, headers=H).text)
    assert "Nur montags senden" in haupt and "Immer mit Rezept" in haupt and "Du statt Sie" not in haupt
    assert z.gelesen == ["firma-a", "firma-b"]
    # ein Eintrag der anderen Firma ist fuer firma-a unbekannt (404), und er bleibt, wie er war
    _firma(c, "firma-a")
    for aktion, felder in (("annehmen", {"id": B_VORSCHLAG}), ("verwerfen", {"id": B_VORSCHLAG}),
                           ("aendern", {"id": B_GILT, "text": "Fremd"}), ("loeschen", {"id": B_GILT})):
        r = _post(c, aktion, felder)
        assert r.status_code == 404, (aktion, r.status_code)
        assert "gibt es nicht" in r.text
    assert z.texte("firma-b", "vorschlag") == ["Nur montags senden"]
    assert z.texte("firma-b", "gilt") == ["Immer mit Rezept"]
    assert {g[0] for g in z.gerufen} == {"firma-a"}


def test_annehmen_macht_aus_vorschlag_gilt(c, z):
    _firma(c, "firma-a")
    r = _post(c, "annehmen", {"id": A_VORSCHLAG})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?angenommen=1"
    assert z.gerufen == [("firma-a", "annehmen", A_VORSCHLAG, None)]
    assert sorted(z.texte("firma-a", "gilt")) == ["Du statt Sie", "Kurze Betreffzeilen"]
    assert z.texte("firma-a", "vorschlag") == []
    haupt = _haupt(c.get(r.headers["location"], headers=H).text)
    assert "Kurze Betreffzeilen" in _abschnitt(haupt, "gilt")
    assert "Kurze Betreffzeilen" not in _abschnitt(haupt, "vorschlaege")
    assert '<p class="erfolg">Angenommen. Der Eintrag gilt jetzt.</p>' in haupt
    # noch einmal annehmen: er ist kein Vorschlag mehr (der Satz der DB, ohne 500)
    r = _post(c, "annehmen", {"id": A_VORSCHLAG})
    assert r.status_code == 422 and "Nur ein Vorschlag" in r.text


def test_verwerfen_loescht_nur_vorschlag(c, z):
    _firma(c, "firma-a")
    r = _post(c, "verwerfen", {"id": A_VORSCHLAG})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?verworfen=1"
    assert z.texte("firma-a", "vorschlag") == [] and z.texte("firma-a", "gilt") == ["Du statt Sie"]
    # ein geltender Eintrag laesst sich nicht verwerfen (dafuer gibt es Loeschen)
    r = _post(c, "verwerfen", {"id": A_GILT})
    assert r.status_code == 422 and "Nur ein Vorschlag" in r.text
    assert z.texte("firma-a", "gilt") == ["Du statt Sie"]
    # die andere Firma bleibt unberuehrt
    assert z.texte("firma-b", "vorschlag") == ["Nur montags senden"]


def test_301_zeichen_zeigt_fehler_statt_500(c, z):
    _firma(c, "firma-a")
    for aktion, felder in (("anlegen", {"text": "x" * 301}), ("aendern", {"id": A_GILT, "text": "y" * 301}),
                           ("anlegen", {"text": "   "}), ("aendern", {"id": A_GILT, "text": ""})):
        r = _post(c, aktion, felder)
        assert r.status_code == 422, (aktion, r.status_code)
        assert "1 bis 300 Zeichen" in r.text
        assert f'href="{SEITE}"' in r.text                    # Rueckweg auf den Merkzettel
    assert z.gerufen == []                                      # die Seite prueft vorher, die DB sieht nichts
    assert z.texte("firma-a", "gilt") == ["Du statt Sie"]
    # genau 300 Zeichen gehen, getrimmt
    r = _post(c, "anlegen", {"text": "  " + "z" * 300 + "  "})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?angelegt=1"
    assert z.gerufen == [("firma-a", "anlegen", None, "z" * 300)]
    # lehnt die DB ab (voll), steht ihr Grund da, nie ein 500
    z.zeilen += [{"id": str(uuid.uuid4()), "mandant": "firma-a", "text": f"T{n}", "stand": "gilt"} for n in range(47)]
    r = _post(c, "anlegen", {"text": "Noch einer"})
    assert r.status_code == 422 and "höchstens 50 Einträge" in r.text


def test_ohne_csrf_403(c, z):
    _firma(c, "firma-a")
    for aktion, felder in (("anlegen", {"text": "Neu"}), ("annehmen", {"id": A_VORSCHLAG}),
                           ("verwerfen", {"id": A_VORSCHLAG}), ("aendern", {"id": A_GILT, "text": "Neu"}),
                           ("loeschen", {"id": A_GILT})):
        assert _post(c, aktion, felder, csrf=False).status_code == 403, aktion
        assert _post(c, aktion, {**felder, "csrf": "falsch"}, csrf=False).status_code == 403, aktion
        r = c.post(f"{SEITE}/{aktion}", data={**felder, "csrf": huelle.csrf_marke()},
                   headers={**H, "Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
        assert r.status_code == 403, aktion
    assert z.gerufen == []
    # ohne Schluessel: 401, auch mit CSRF
    r = c.post(f"{SEITE}/anlegen", data={"text": "Neu", "csrf": huelle.csrf_marke()}, follow_redirects=False)
    assert r.status_code == 401 and z.gerufen == []


def test_csp_wie_seiten_mit_leiste(c, z, monkeypatch):
    _firma(c, "firma-a")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    csp = r.headers["Content-Security-Policy"]
    assert csp == huelle.CSP + "; script-src 'self'; connect-src 'self'"
    monkeypatch.setattr(daten, "podcast", lambda m: [])
    andere = c.get("/oberflaeche/podcast", headers=H)
    assert andere.status_code == 200 and andere.headers["Content-Security-Policy"] == csp
    assert " style=" not in r.text and "<style" not in r.text
    skripte = re.findall(r"<script[^>]*>", r.text)
    assert skripte == ['<script src="/oberflaeche/chat/vm-chat.js" defer>',
                       '<script src="/oberflaeche/chat/leiste.js" defer>']           # nur die der Leiste
    assert not re.search(r"<[^>]*\son[a-z]+\s*=", r.text)                           # keine Ereignis-Attribute
    # die Leiste mit dem Bezug der Seite
    assert r.text.count('class="chat-leiste"') == 1
    assert "data-bezug='{&quot;bereich&quot;: &quot;merkzettel&quot;}'" in r.text
    assert 'titel="Hier: Merkzettel"' in r.text
    # jedes Formular: POST auf einen Weg dieser Seite, mit CSRF
    formulare = re.findall(r"<form[^>]*>.*?</form>", _haupt(r.text), flags=re.S)
    eigene = [f for f in formulare if f'action="{SEITE}/' in f]
    assert len(eigene) == 5       # annehmen, verwerfen (ein Vorschlag); aendern, loeschen (ein Eintrag); anlegen
    for f in eigene:
        assert 'method="post"' in f and f'name="csrf" value="{huelle.csrf_marke()}"' in f


def test_englische_seite(c, z):
    _firma(c, "firma-a")
    c.cookies.set("sprache", "en")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and '<html lang="en">' in r.text
    haupt = _haupt(r.text)
    assert "<h1>Notes</h1>" in haupt
    assert "Suggestions from the assistant" in haupt and "In effect" in haupt
    for knopf in ("Accept", "Reject", "Save", "Delete", "Add"):
        assert f">{knopf}</button>" in haupt, knopf
    for deutsch in ("Vorschläge des Assistenten", "Annehmen", "Verwerfen", "Löschen", "Gilt"):
        assert deutsch not in haupt, deutsch
    assert 'titel="Here: Notes"' in r.text
    # Fehler auch auf Englisch
    r = _post(c, "anlegen", {"text": "x" * 301})
    assert r.status_code == 422 and "1 to 300 characters" in r.text
    r = _post(c, "verwerfen", {"id": A_GILT})
    assert r.status_code == 422 and "Only a suggestion" in r.text


# --- Firma nur aus dem Cookie ----------------------------------------------------------------------

def test_einrichtung_oder_feld_aendern_die_firma_nicht(c, z):
    """?einrichtung= macht bei der Leiste eine Einrichtung zur Firma; hier zaehlt nur das Cookie. Ein Feld firma
    oder mandant im Formular wird nicht gelesen."""
    _firma(c, "firma-a")
    r = _post(c, "anlegen", {"text": "Neu", "firma": "firma-b", "mandant": "firma-b"}, frage="?einrichtung=firma-b")
    assert r.status_code == 303
    assert z.gerufen == [("firma-a", "anlegen", None, "Neu")]
    assert z.texte("firma-b", "gilt") == ["Immer mit Rezept"]
    r = _post(c, "loeschen", {"id": B_GILT}, frage="?einrichtung=firma-b&firma=firma-b")
    assert r.status_code == 404 and z.texte("firma-b", "gilt") == ["Immer mit Rezept"]
    r = c.get(f"{SEITE}?einrichtung=firma-b&firma=firma-b", headers=H)
    assert "Immer mit Rezept" not in r.text and z.gelesen == ["firma-a"]


def test_unbekannte_aktion_und_kaputte_kennung_ohne_aufruf(c, z):
    _firma(c, "firma-a")
    assert _post(c, "alles-loeschen", {"id": A_GILT}).status_code == 404
    for aktion in ("annehmen", "verwerfen", "aendern", "loeschen"):
        r = _post(c, aktion, {"id": "kein-uuid", "text": "x"})
        assert r.status_code == 404 and "gibt es nicht" in r.text, aktion
        assert _post(c, aktion, {"text": "x"}).status_code == 404, aktion
    assert z.gerufen == []


def test_aendern_und_loeschen(c, z):
    _firma(c, "firma-a")
    r = _post(c, "aendern", {"id": A_GILT, "text": " Du statt Sie, immer \r\n"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?geaendert=1"
    assert z.texte("firma-a", "gilt") == ["Du statt Sie, immer"]
    # ein Vorschlag laesst sich vor dem Annehmen aendern? Nein: auf der Seite hat nur "Gilt" ein Aendern-Feld
    vorschlaege = _abschnitt(_haupt(c.get(SEITE, headers=H).text), "vorschlaege")
    assert "/aendern" not in vorschlaege and "/loeschen" not in vorschlaege
    r = _post(c, "loeschen", {"id": A_GILT})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?geloescht=1"
    assert z.texte("firma-a", "gilt") == []
    haupt = _haupt(c.get(f"{SEITE}?geloescht=1", headers=H).text)
    assert "Noch nichts" in _abschnitt(haupt, "gilt") and 'name="text"' in _abschnitt(haupt, "gilt")


def test_eintraege_maskiert(c, z):
    z.zeilen[0]["text"] = '<script>alert(1)</script> "zitat"'
    _firma(c, "firma-a")
    text = c.get(SEITE, headers=H).text
    assert "<script>alert(1)" not in text and "&lt;script&gt;alert(1)&lt;/script&gt;" in text


def test_lesefehler_zeigt_satz_ohne_formulare(c, z):
    z.lesefehler = daten.DatenFehler("nicht_erreichbar")
    _firma(c, "firma-a")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    haupt = _haupt(r.text)
    assert "gerade nicht lesbar" in haupt and f'action="{SEITE}/' not in haupt


def test_leiste_verweist_auf_den_merkzettel(c, z, monkeypatch):
    monkeypatch.setattr(daten, "podcast", lambda m: [])
    _firma(c, "firma-a")
    leiste = c.get("/oberflaeche/podcast", headers=H).text.split('<aside class="chat-leiste"', 1)[1]
    leiste = leiste.split("</aside>", 1)[0]
    assert f'<a class="chat-merkzettel" href="{SEITE}">Merkzettel</a>' in leiste
    c.cookies.set("sprache", "en")
    assert f'<a class="chat-merkzettel" href="{SEITE}">Notes</a>' in c.get("/oberflaeche/podcast", headers=H).text
    # auf der Seite selbst als aktuelle Seite markiert
    assert f'<a class="chat-merkzettel" href="{SEITE}" aria-current="page">Notes</a>' in c.get(SEITE, headers=H).text
    # in einer Einrichtung spricht die Leiste mit der neuen Marke: kein Verweis auf den Merkzettel der Firma
    k = huelle.Kontext(request=None, sprache="de", firma="firma-a", chat_einrichtung="neu-1")
    assert 'class="chat-merkzettel"' not in assistent.leiste_fuer(k, "/marke")
    # eingeklappt verschwindet der Verweis mit dem Fenster (Stil)
    assert ".mit-chat.zu .chat-merkzettel { display: none; }" in huelle.STIL


# --- Pult-Wege (X-Pult-Key, FalscheDB) -------------------------------------------------------------

PK = "pult-k-merkzettel"
HP = {"X-Pult-Key": PK}


def _db_fehler(text):
    return RuntimeError(f"ERROR:  {text}")


@pytest.fixture
def umg(monkeypatch):
    from spaces.marketing.sync import _db
    f = FalscheDB()
    monkeypatch.setattr(_db, "query_via_docker", f.query)
    monkeypatch.setattr(_db, "query_one", f.one)
    monkeypatch.setattr(_db, "_run_psql", lambda *a, **k: (_ for _ in ()).throw(AssertionError("kein psql")))
    monkeypatch.setenv("MARKETING_PULT_KEY", PK)
    monkeypatch.setattr(server, "API_KEY", "")
    return f, TestClient(server.app)


def test_pult_wege_ohne_schluessel_401(umg):
    f, c = umg
    for kopf in ({}, {"X-Pult-Key": "falsch"}):
        assert c.get("/api/pult/chat/merkzettel?mandant=firma-a", headers=kopf).status_code == 401
        for aktion in ("anlegen", "annehmen", "verwerfen", "aendern", "loeschen"):
            r = c.post(f"/api/pult/chat/merkzettel/{aktion}", headers=kopf,
                       json={"mandant": "firma-a", "id": A_GILT, "text": "x"})
            assert r.status_code == 401, aktion
    assert f.sql == []


def test_pult_lesen_nur_aktive_firma(umg):
    f, c = umg
    eintrag = {"id": A_GILT, "text": "Du statt Sie", "erstellt_am": "2026-12-09T10:00:00+00:00"}
    f.antworten += [[{"da": 1}], [{"z": {"gilt": [eintrag], "vorschlaege": []}}]]
    r = c.get("/api/pult/chat/merkzettel?mandant=firma-a", headers=HP)
    assert r.status_code == 200, r.text
    assert r.json() == {"gilt": [eintrag], "vorschlaege": []}
    assert f.sql[0] == "SELECT 1 AS da FROM marketing.mandanten WHERE id = 'firma-a' AND aktiv"
    assert f.sql[1] == "SELECT marketing.chat_merkzettel_lesen('firma-a') AS z"
    # unbekannt oder inaktiv: 404, ohne den Merkzettel zu lesen
    f.sql.clear()
    r = c.get("/api/pult/chat/merkzettel?mandant=firma-b", headers=HP)
    assert r.status_code == 404 and len(f.sql) == 1
    # ohne oder mit kaputter Firma: 422 ohne SQL
    assert c.get("/api/pult/chat/merkzettel", headers=HP).status_code == 422
    assert c.get("/api/pult/chat/merkzettel?mandant=GROSS%20X", headers=HP).status_code == 422
    assert len(f.sql) == 1


@pytest.mark.parametrize("aktion,felder,sql", [
    ("anlegen", {"text": "Du statt Sie"},
     "SELECT marketing.pult_merkzettel_anlegen('firma-a', 'Du statt Sie') AS id"),
    ("annehmen", {"id": A_VORSCHLAG},
     f"SELECT marketing.pult_merkzettel_annehmen('firma-a', '{A_VORSCHLAG}'::uuid) IS NULL AS ok"),
    ("verwerfen", {"id": A_VORSCHLAG},
     f"SELECT marketing.pult_merkzettel_verwerfen('firma-a', '{A_VORSCHLAG}'::uuid) IS NULL AS ok"),
    ("aendern", {"id": A_GILT, "text": "Neu"},
     f"SELECT marketing.pult_merkzettel_aendern('firma-a', '{A_GILT}'::uuid, 'Neu') IS NULL AS ok"),
    ("loeschen", {"id": A_GILT},
     f"SELECT marketing.pult_merkzettel_loeschen('firma-a', '{A_GILT}'::uuid) IS NULL AS ok"),
])
def test_pult_aktionen_rufen_die_funktion_aus_110(umg, aktion, felder, sql):
    f, c = umg
    f.antworten.append([{"id": A_GILT} if aktion == "anlegen" else {"ok": "t"}])
    r = c.post(f"/api/pult/chat/merkzettel/{aktion}", headers=HP, json={"mandant": "firma-a", **felder})
    assert r.status_code == 200, r.text
    assert r.json() == ({"id": A_GILT} if aktion == "anlegen" else {"ok": True})
    assert f.sql == [sql]


@pytest.mark.parametrize("satz,status", [(UNBEKANNT, 404), ("Unbekannte oder inaktive Firma", 404),
                                         (KEIN_VORSCHLAG, 422), (ZU_LANG, 422), (VOLL, 422)])
def test_pult_ablehnung_fremd_404_sonst_422(umg, satz, status):
    f, c = umg
    f.fehler.append(_db_fehler(satz))
    r = c.post("/api/pult/chat/merkzettel/annehmen", headers=HP, json={"mandant": "firma-b", "id": A_VORSCHLAG})
    assert r.status_code == status and r.json()["detail"] == satz


@pytest.mark.parametrize("aktion,payload,status", [
    ("weg", {"mandant": "firma-a", "id": A_GILT}, 404),
    ("annehmen", {"mandant": "firma-a", "id": "kein-uuid"}, 404),
    ("annehmen", {"mandant": "firma-a"}, 404),
    ("annehmen", {"id": A_GILT}, 422),
    ("anlegen", {"mandant": "firma-a"}, 422),
    ("anlegen", {"mandant": "firma-a", "text": 7}, 422),
    ("aendern", {"mandant": "firma-a", "id": A_GILT, "text": ["x"]}, 422),
    ("anlegen", {"mandant": "firma-a", "text": "x" * 2001}, 422),
])
def test_pult_falsche_form_ohne_sql(umg, aktion, payload, status):
    f, c = umg
    r = c.post(f"/api/pult/chat/merkzettel/{aktion}", headers=HP, json=payload)
    assert r.status_code == status, (aktion, payload, r.text)
    assert f.sql == []


def test_pult_db_weg_503_ohne_rohtext(umg):
    f, c = umg
    f.fehler.append(RuntimeError("ssh: connect to host 10.0.0.9 refused"))
    r = c.post("/api/pult/chat/merkzettel/loeschen", headers=HP, json={"mandant": "firma-a", "id": A_GILT})
    assert r.status_code == 503 and "10.0.0.9" not in r.text


def test_seite_bis_zum_sql_ueber_den_pult_weg(umg, monkeypatch):
    """Ganzer Weg ohne Attrappe in daten: Formular -> daten.merkzettel_aendern -> Pult-Weg -> SQL aus 110, mit der
    Firma aus dem Cookie."""
    f, _ = umg
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    app = FastAPI()
    app.include_router(oberflaeche.router)
    c = TestClient(app)
    _firma(c, "firma-b")
    f.antworten.append([{"ok": "t"}])
    r = _post(c, "annehmen", {"id": B_VORSCHLAG, "mandant": "firma-a"})
    assert r.status_code == 303, r.text
    assert f.sql == [f"SELECT marketing.pult_merkzettel_annehmen('firma-b', '{B_VORSCHLAG}'::uuid) IS NULL AS ok"]
    f.sql.clear()
    f.fehler.append(_db_fehler(UNBEKANNT))
    r = _post(c, "loeschen", {"id": A_GILT})
    assert r.status_code == 404 and "gibt es nicht" in r.text
    f.sql.clear()
    f.antworten += [[{"da": 1}], [{"z": {"gilt": [{"id": B_GILT, "text": "Immer mit Rezept",
                                                 "erstellt_am": "2026-12-09T10:00:00+00:00"}], "vorschlaege": []}}]]
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and "Immer mit Rezept" in r.text
    assert f.sql == ["SELECT 1 AS da FROM marketing.mandanten WHERE id = 'firma-b' AND aktiv",
                     "SELECT marketing.chat_merkzettel_lesen('firma-b') AS z"]
