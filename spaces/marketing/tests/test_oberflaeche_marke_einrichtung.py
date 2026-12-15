"""Jede Stelle mit Firma folgt der Marke der Anfrage, Einrichtung fuer eine neue Marke (Welle 1b, Aufgabe 3).

Mit dem Kopf `X-VibeMind-Organisation: markeb` (Auskunft erlaubt markeb) gilt nur `markeb`:
- `?einrichtung=`, Formfeld `einrichtung` und Formfeld `firma` muessen `markeb` nennen, sonst 404;
- "Alle Marken" ist nur die eigene, "Neue Marke" gibt es nicht (sie entsteht in der App);
- ohne Zeile in marketing.mandanten fuehrt jede Seite in die Einrichtung mit `markeb` als Kennung, die nur aus dem
  Einlass kommt (nie aus einem Feld); eine laufende Einrichtung fuehrt dorthin; eine abgeschaltete Marke zeigt einen
  Satz (409) und kein Formular;
- bei fester Marke setzt und loescht nichts das Cookie `mk_firma`.
Ohne Kopf bleibt alles wie bisher.

Ohne Datenbank und ohne Netz: daten.* sind Attrappen, die Auskunft eine Funktion. Alle Marken sind erfunden.
"""
from __future__ import annotations

import pytest

from spaces.marketing.api.oberflaeche import daten, huelle
from spaces.marketing.tests.test_oberflaeche_marke import (  # noqa: F401 - Fixtures
    FIRMEN, H, KEY, _einlass_zuruecksetzen, a, anmeldung, c, kontexte, schluessel, stufe)

P = huelle.PFAD
EINRICHTUNG = f"{P}/marke?einrichtung=markeb"
ALLE = [{**FIRMEN[0], "einrichtung": None}, {**FIRMEN[1], "einrichtung": None},
        {"id": "acme", "name": "Acme", "aktiv": False, "einrichtung": "laeuft"}]
LAEUFT = {"id": "markeb", "name": "Marke B", "aktiv": False, "einrichtung": "laeuft"}


@pytest.fixture
def g(a, monkeypatch):
    """Weitere Attrappen fuer Marke und Einrichtung; merkt sich jeden schreibenden Aufruf."""
    gerufen: dict[str, list] = {"neu": [], "neu_mit": [], "ab": [], "abbr": [], "loeschen": [], "fortsetzen": []}
    offen: list[dict] = []

    def _marke_neu(name, webseite, von, kennung=None):
        gerufen["neu"].append((name, webseite, kennung))
        return kennung or "neuemarke"

    def _marke_neu_mit(name, webseite, unterlagen, von, kennung=None):
        gerufen["neu_mit"].append((name, webseite, [u[0] for u in unterlagen], kennung))
        return {"auftrag": None, "einrichtung": {"id": kennung or "neuemarke", "name": name, "fortgesetzt": False},
                "unterlagen": {"abgelegt": ["u1"], "gegeben": 1, "abgelehnt": [], "uebergabe": None}}

    monkeypatch.setattr(daten, "einrichtungen", lambda: offen)
    monkeypatch.setattr(daten, "marken_alle", lambda: ALLE)
    monkeypatch.setattr(daten, "marke_neu", _marke_neu)
    monkeypatch.setattr(daten, "marke_neu_mit_unterlagen", _marke_neu_mit)
    def _unterlagen(m):
        raise daten.DatenFehler("nicht_erreichbar")          # der Abschnitt sagt es in einem Satz, die Seite bleibt

    monkeypatch.setattr(daten, "marke_unterlagen", _unterlagen)
    monkeypatch.setattr(daten, "einrichtung_abschliessen", lambda m, v: gerufen["ab"].append(m))
    monkeypatch.setattr(daten, "einrichtung_abbrechen", lambda m, v: gerufen["abbr"].append(m))
    monkeypatch.setattr(daten, "marke_loeschen", lambda m, v: gerufen["loeschen"].append(m))
    monkeypatch.setattr(daten, "marke_loeschen_vorschau", lambda m: {"name": m, "zahlen": {}})
    monkeypatch.setattr(daten, "unterlage_ablegen", lambda *w: gerufen.setdefault("ablegen", []).append(w[0]))
    monkeypatch.setattr(daten, "chat_verlauf", lambda m, n: gerufen.setdefault("verlauf", []).append(m) or [])
    gerufen["offen"] = offen
    return gerufen


def post(c, pfad, felder, kopf, **weiter):
    return c.post(pfad, headers=kopf, data={"csrf": huelle.csrf_marke(), **felder}, follow_redirects=False,
                  **weiter)


def kein_cookie(r) -> bool:
    return huelle.COOKIE_FIRMA not in r.headers.get("set-cookie", "")


def test_einrichtung_param_fremd_404(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    assert c.get(f"{P}/marke?einrichtung=acme", headers=kopf).status_code == 404
    assert c.get(f"{P}/newsletter?einrichtung=acme", headers=kopf).status_code == 404
    assert c.get(f"{P}/chat.json?einrichtung=acme", headers=kopf).status_code == 404
    # Formfeld einrichtung in den Unterlagen, urlencodiert und mehrteilig
    r = post(c, f"{P}/marke/unterlagen/text", {"einrichtung": "acme", "text": "Hallo"}, kopf)
    assert r.status_code == 404, r.text
    r = post(c, f"{P}/marke/unterlagen/hochladen", {"einrichtung": "acme"}, kopf,
             files={"datei": ("notiz.txt", b"Hallo", "text/plain")})
    assert r.status_code == 404, r.text
    for pfad in ("/marke/einrichtung/abschliessen", "/marke/einrichtung/abbrechen"):
        assert post(c, P + pfad, {"einrichtung": "acme"}, kopf).status_code == 404
    assert g["ab"] == g["abbr"] == [] and "ablegen" not in g
    # mit der eigenen Marke geht es
    r = c.get(EINRICHTUNG, headers=kopf)
    assert r.status_code == 200, r.text


def test_formfeld_firma_fremd_404(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    r = post(c, f"{P}/marke/loeschen", {"firma": "vibemind", "id": "markeb", "name": "Marke B"}, kopf)
    assert r.status_code == 404, r.text
    assert post(c, f"{P}/reels/aufraeumen", {"firma": "vibemind"}, kopf).status_code == 404
    assert post(c, f"{P}/marke/unterlagen/text", {"firma": "vibemind", "text": "Hallo"}, kopf).status_code == 404
    assert g["loeschen"] == []


def test_alle_marken_nur_aktive(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    r = c.get(f"{P}/marke?ansicht=alle", headers=kopf)
    assert r.status_code == 200, r.text
    assert 'id="marke-markeb"' in r.text
    assert 'id="marke-vibemind"' not in r.text and 'id="marke-acme"' not in r.text
    assert f'action="{P}/marke/neu"' not in r.text and ">Neue Marke<" not in r.text
    assert f'action="{P}/firma"' not in r.text                      # Oeffnen ist ein Verweis, kein Firmenwechsel
    # auch auf der Markenseite kein Knopf "Neue Marke"
    r = c.get(f"{P}/marke", headers=kopf)
    assert r.status_code == 200 and ">Neue Marke<" not in r.text
    # fremde Marke: weder fortsetzen noch loeschen, auch nicht ihre Bestaetigungsseite
    assert c.get(f"{P}/marke?ansicht=alle&loeschen=vibemind", headers=kopf).status_code == 404
    assert post(c, f"{P}/marke/fortsetzen", {"id": "vibemind"}, kopf).status_code == 404
    assert post(c, f"{P}/marke/loeschen", {"id": "vibemind", "name": "VibeMind"}, kopf).status_code == 404
    assert g["loeschen"] == [] and g["neu"] == []


def test_neue_marke_bei_fest_404(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    kopf = anmeldung("markeb")
    assert post(c, f"{P}/marke/neu", {"name": "Acme"}, kopf).status_code == 404
    r = post(c, f"{P}/marke/neu", {"name": "Acme"}, kopf, files={"datei": ("a.txt", b"Hallo", "text/plain")})
    assert r.status_code == 404
    assert g["neu"] == g["neu_mit"] == []


@pytest.mark.parametrize("pfad", ["/newsletter", "/reels", "/werkbank", "/marke", "/marke?ansicht=alle"])
def test_ohne_zeile_jede_seite_fuehrt_in_einrichtung(c, a, g, pfad):
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0]]                                  # daten.firma_zeile("markeb") ist None
    assert daten.firma_zeile("markeb") is None
    r = c.get(P + pfad, headers=anmeldung("markeb"), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == EINRICHTUNG


def test_ohne_zeile_fuehrt_in_einrichtung(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0]]
    kopf = anmeldung("markeb")
    c.cookies.set(huelle.COOKIE_FIRMA, "vibemind")
    r = c.get(EINRICHTUNG, headers=kopf)
    assert r.status_code == 200, r.text
    assert huelle.EINRICHTUNG_FEHLT in r.text
    assert f'action="{P}/marke/einrichten"' in r.text
    for feld in ('name="name"', 'name="webseite"', 'name="datei"'):
        assert feld in r.text
    assert 'name="kennung"' not in r.text and 'name="einrichtung"' not in r.text
    assert 'value="markeb"' not in r.text                    # die Kennung steht in keinem Feld
    # Einrichten: die Kennung kommt aus dem Einlass, ein mitgeschicktes Feld zaehlt nicht
    r = post(c, f"{P}/marke/einrichten", {"name": "Marke B", "webseite": "", "kennung": "acme"}, kopf)
    assert r.status_code == 303 and r.headers["location"] == EINRICHTUNG
    assert g["neu"] == [("Marke B", "", "markeb")]
    r = post(c, f"{P}/marke/einrichten", {"name": "Marke B", "kennung": "acme"}, kopf,
             files={"datei": ("notiz.txt", b"Hallo", "text/plain")})
    assert r.status_code == 303 and r.headers["location"].startswith(EINRICHTUNG)
    assert g["neu_mit"] == [("Marke B", "", ["notiz.txt"], "markeb")]
    assert all(x[-1] == "markeb" for x in g["neu"] + g["neu_mit"])
    # andere Formulare: noch nicht eingerichtet
    r = post(c, f"{P}/plan/anlegen", {"datum": "2026-12-20", "art": "newsletter", "titel": "x"}, kopf)
    assert r.status_code == 409 and huelle.EINRICHTUNG_FEHLT in r.text


def test_einrichten_nur_bei_fest(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    assert post(c, f"{P}/marke/einrichten", {"name": "Marke B"}, schluessel()).status_code == 404
    assert post(c, f"{P}/marke/einrichten", {"name": "Marke B"}, {}).status_code == 401
    assert g["neu"] == []


def test_einrichtung_mit_abgebrochener_zeile_setzt_fort(c, a, g):
    """Eine abgebrochene Einrichtung der eigenen Marke fuehrt wieder in die Einrichtung (Ruling R4): die Datenbank
    setzt sie mit der Kennung fort."""
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], {**LAEUFT, "einrichtung": "abgebrochen"}]
    kopf = anmeldung("markeb")
    r = c.get(f"{P}/newsletter", headers=kopf, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == EINRICHTUNG
    assert huelle.EINRICHTUNG_FEHLT in c.get(EINRICHTUNG, headers=kopf).text
    assert post(c, f"{P}/marke/einrichten", {"name": "Marke B"}, kopf).status_code == 303
    assert g["neu"] == [("Marke B", "", "markeb")]


def test_einrichtung_laeuft_fuehrt_dorthin(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], LAEUFT]
    g["offen"].append(LAEUFT)
    kopf = anmeldung("markeb")
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    for pfad in ("/newsletter", "/reels", "/werkbank", "/marke", "/newsletter?einrichtung=markeb"):
        r = c.get(P + pfad, headers=kopf, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == EINRICHTUNG
    r = c.get(EINRICHTUNG, headers=kopf)
    assert r.status_code == 200, r.text
    assert f'action="{P}/marke/einrichtung/abbrechen"' in r.text
    assert huelle.EINRICHTUNG_FEHLT not in r.text
    # Formulare anderer Seiten: 409
    r = post(c, f"{P}/plan/anlegen", {"datum": "2026-12-20", "art": "newsletter", "titel": "x"}, kopf)
    assert r.status_code == 409
    assert post(c, f"{P}/marke/einrichten", {"name": "Marke B"}, kopf).status_code == 303
    assert g["neu"] == []                                     # laeuft schon: kein neuer Anfang
    # die Wege der Einrichtung gehen; das Cookie bleibt unberuehrt
    r = post(c, f"{P}/marke/einrichtung/abschliessen", {"einrichtung": "markeb"}, kopf)
    assert r.status_code == 303 and kein_cookie(r)
    assert g["ab"] == ["markeb"]
    r = post(c, f"{P}/marke/einrichtung/abbrechen", {"einrichtung": "markeb"}, kopf)
    assert r.status_code == 303 and kein_cookie(r)


def test_einrichtung_laeuft_feld_oeffnet_keine_fremden_formulare(c, a, g, monkeypatch):
    """Das Feld einrichtung=<Marke> kommt vom Client: es oeffnet waehrend einer laufenden Einrichtung nur die Wege der
    Einrichtung, nie die Formulare anderer Seiten (409, nichts geschrieben)."""
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], LAEUFT]
    g["offen"].append(LAEUFT)
    monkeypatch.setattr(daten, "marken_alle", lambda: [{**FIRMEN[0], "einrichtung": None}, LAEUFT])
    geschrieben: list = []
    monkeypatch.setattr(daten, "plan_anlegen", lambda *w: geschrieben.append(w) or "p1")
    kopf = anmeldung("markeb")
    r = post(c, f"{P}/plan/anlegen",
             {"einrichtung": "markeb", "datum": "2026-12-20", "art": "newsletter", "titel": "x"}, kopf)
    assert r.status_code == 409 and huelle.EINRICHTUNG_FEHLT in r.text
    r = post(c, f"{P}/marke/loeschen", {"einrichtung": "markeb", "id": "markeb", "name": "Marke B"}, kopf)
    assert r.status_code == 409 and huelle.EINRICHTUNG_FEHLT in r.text
    assert geschrieben == [] and g["loeschen"] == []
    # die Wege der Einrichtung bleiben offen
    assert post(c, f"{P}/marke/einrichtung/abbrechen", {"einrichtung": "markeb"}, kopf).status_code == 303

def test_abgeschaltet(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], {**LAEUFT, "einrichtung": None}]
    kopf = anmeldung("markeb")
    for pfad in ("/newsletter", "/marke", EINRICHTUNG[len(P):]):
        r = c.get(P + pfad, headers=kopf, follow_redirects=False)
        assert r.status_code == 409, pfad
        assert huelle.ABGESCHALTET in r.text and "<form" not in r.text
    r = post(c, f"{P}/plan/anlegen", {"datum": "2026-12-20", "art": "newsletter", "titel": "x"}, kopf)
    assert r.status_code == 409 and huelle.ABGESCHALTET in r.text
    assert post(c, f"{P}/marke/einrichten", {"name": "Marke B"}, kopf).status_code == 409
    assert g["neu"] == []


def test_fest_setzt_und_loescht_kein_cookie(c, a, g):
    """Abwehr in der Tiefe: bei fester Marke entsteht nie ein set-cookie fuer mk_firma (Abschluss, Loeschen)."""
    stufe("melden", {"vibemind", "markeb"})
    a.firmen = [FIRMEN[0], LAEUFT]
    g["offen"].append(LAEUFT)
    kopf = anmeldung("markeb")
    c.cookies.set(huelle.COOKIE_FIRMA, "markeb")
    r = post(c, f"{P}/marke/einrichtung/abschliessen", {"einrichtung": "markeb"}, kopf)
    assert r.status_code == 303 and kein_cookie(r)
    a.firmen = list(FIRMEN)
    r = post(c, f"{P}/marke/loeschen", {"id": "markeb", "name": "Marke B"}, kopf)
    assert kein_cookie(r)
    assert g["loeschen"] == []                                 # die eigene, einzige Marke der Anfrage bleibt


def test_ohne_kopf_alle_marken_wie_bisher(c, a, g):
    stufe("melden", {"vibemind", "markeb"})
    r = c.get(f"{P}/marke?ansicht=alle", headers=schluessel())
    assert r.status_code == 200, r.text
    for mid in ("vibemind", "markeb", "acme"):
        assert f'id="marke-{mid}"' in r.text
    assert f'action="{P}/marke/neu"' in r.text and ">Neue Marke<" in r.text
    assert c.get(f"{P}/marke?einrichtung=acme", headers=schluessel()).status_code == 200
    # Neue Marke ohne Kopf: wie bisher ohne Kennung
    r = post(c, f"{P}/marke/neu", {"name": "Acme"}, schluessel())
    assert r.status_code == 303 and g["neu"] == [("Acme", "", None)]


def test_daten_reicht_die_kennung_durch(monkeypatch):
    """daten.marke_neu gibt die Kennung als kontext["kennung"] an /marke_neu (Aufgabe 1), marke_neu_mit_unterlagen
    als kennung=; ohne Kennung bleibt der Aufruf wie bisher (kein leerer Wert, kein Schluessel)."""
    from spaces.marketing.api import marke as api_marke
    gesehen: list = []

    def _chat(payload, x_pult_key=None):
        gesehen.append(payload)
        return {"auftrag": None, "einrichtung": {"id": (payload["kontext"].get("kennung") or "neuemarke")}}

    monkeypatch.setattr(api_marke, "marke_chat", _chat)
    assert daten.marke_neu("Marke B", "", "Betreiber", kennung="markeb") == "markeb"
    assert gesehen[-1]["kontext"] == {"kennung": "markeb"} and gesehen[-1]["nachricht"] == "/marke_neu Marke B"
    assert daten.marke_neu("Marke B", "", "Betreiber") == "neuemarke"
    assert gesehen[-1]["kontext"] == {}

    mit: list = []

    def _mit(name, webseite, unterlagen, von, x_pult_key=None, **weiter):
        mit.append(weiter)
        return {"einrichtung": {"id": weiter.get("kennung") or "neuemarke"}}

    monkeypatch.setattr(api_marke, "marke_neu_mit_unterlagen", _mit)
    daten.marke_neu_mit_unterlagen("Marke B", "", [("a.txt", b"x")], "Betreiber", kennung="markeb")
    daten.marke_neu_mit_unterlagen("Marke B", "", [("a.txt", b"x")], "Betreiber")
    assert mit == [{"kennung": "markeb"}, {}]
