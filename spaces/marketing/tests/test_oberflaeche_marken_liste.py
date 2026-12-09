"""Marketing-Oberflaeche, Marke: Reiter "Alle Marken" (09.12.) mit Liste, Oeffnen, Fortsetzen und Abbrechen. Ohne
Datenbank und ohne Modell: daten.* sind Attrappen, alle Marken sind erfunden; es entsteht keine Marke.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Eine Marke, die in der Liste fehlt oder den falschen Status traegt; eine zweite Zaehlregel fuer "x von y"; "Oeffnen"
als eigener Weg statt des Firmenwechsels; Fortsetzen fuer eine aktive oder erfundene Kennung oder ohne CSRF; ein
Lesefehler, der als leere Liste ("keine Marken") erscheint oder die Seite umwirft; Namen oder Kennungen, die
unmaskiert in Text, href oder Formularwerten landen; Abbrechen, das nicht in die Liste fuehrt; eine eigene
Chat-Leiste auf der Liste.
"""
from __future__ import annotations

import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche
from spaces.marketing.api.oberflaeche import assistent, daten, huelle, marke, marke_ansicht, marken_liste, sprache

ECHT_MARKE, ECHT_MARKEN_ALLE = daten.marke, daten.marken_alle        # vor jeder Attrappe gemerkt
KEY = "test-ui-schluessel-marken-liste"
H = {"Authorization": f"Bearer {KEY}"}
SEITE = "/oberflaeche/marke"
LISTE = f"{SEITE}?ansicht=alle"
FIRMEN = [{"id": "alpha", "name": "Beispiel Blumenladen", "aktiv": True},
          {"id": "beta", "name": "Muster Werkstatt", "aktiv": True}]


def _schritte(erledigt: tuple[int, ...]) -> dict:
    return {"schritte": [{"nr": n, "titel": f"Schritt {n}", "erledigt": n in erledigt, "offen": []}
                         for n in range(1, 8)], "naechster": 2, "abschliessbar": False}


def marken() -> list[dict]:
    """alpha: Profil 11 von 21 (Auftritt 4/5, Stimme 2/5, Inhalt 3/8, Recht 2/3); beta ohne Profil 0 von 21;
    gamma laeuft mit Schritt 1 und 3 fertig (Schritt 7 zaehlt nie); delta abgebrochen."""
    return [
        {"id": "alpha", "name": "Beispiel Blumenladen", "aktiv": True, "einrichtung": None, "hat_logo": True,
         "profil": {"werte": {"akzent": "#c2185b", "webseite": "https://beispiel.test", "stimme": "warm"},
                    "abschnitte": {"Kurz gesagt": "A", "Wer wir sind": "B", "Angebote": "C", "Ton": "D",
                                   "Bildstil": "E"}},
         "pflichtteil": {"impressum": "Beispiel Blumenladen, Musterweg 1", "abmelde_hinweis": "Abmelden"},
         "einrichtung_stand": None},
        {"id": "beta", "name": "Muster Werkstatt", "aktiv": True, "einrichtung": None, "hat_logo": False,
         "profil": None, "pflichtteil": {}, "einrichtung_stand": None},
        {"id": "gamma", "name": "Probe Bäckerei", "aktiv": False, "einrichtung": "laeuft", "hat_logo": False,
         "profil": None, "pflichtteil": {}, "einrichtung_stand": _schritte((1, 3, 7))},
        {"id": "delta", "name": "Muster Laden", "aktiv": False, "einrichtung": "abgebrochen", "hat_logo": False,
         "profil": None, "pflichtteil": {}, "einrichtung_stand": None},
    ]


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    gerufen = {"marke": [], "neu": [], "abbr": [], "alle": 0, "marken": marken()}

    def _alle():
        gerufen["alle"] += 1
        return gerufen["marken"]

    monkeypatch.setattr(daten, "marken_alle", _alle)
    monkeypatch.setattr(daten, "marke", lambda m: gerufen["marke"].append(m) or {"name": "Beispiel Blumenladen"})
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "gamma", "name": "Probe Bäckerei"}])
    monkeypatch.setattr(daten, "marke_neu", lambda n, w, v: gerufen["neu"].append((n, w, v)) or "delta")
    monkeypatch.setattr(daten, "einrichtung_abbrechen", lambda m, v: gerufen["abbr"].append(m))
    return gerufen


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, felder, csrf=True):
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(pfad, headers=H, data=felder, follow_redirects=False)


def _zeile(text: str, mid: str) -> str:
    return text.split(f'id="marke-{mid}"', 1)[1].split("</li>", 1)[0]


def _reiter(text: str) -> str:
    return text.split('<nav class="reiter"', 1)[1].split("</nav>", 1)[0]


def test_reiter_auf_beiden_ansichten(c, d):
    diese = c.get(SEITE, headers=H)
    alle = c.get(LISTE, headers=H)
    assert diese.status_code == 200 and alle.status_code == 200
    for r, aktiv in ((diese, SEITE), (alle, "/oberflaeche/marke?ansicht=alle")):
        reiter = _reiter(r.text)
        assert f'<a href="{SEITE}"' in reiter and 'href="/oberflaeche/marke?ansicht=alle"' in reiter
        assert f'<a href="{aktiv}" class="aktiv" aria-current="page">' in reiter
        assert ">Diese Marke</a>" in reiter and ">Alle Marken (4)</a>" in reiter
    # die Einrichtungsseite hat keine Reiter, aber den Rueckweg zur Liste
    r = c.get(f"{SEITE}?einrichtung=gamma", headers=H)
    assert r.status_code == 200 and 'class="reiter"' not in r.text
    assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in r.text
    # die Firma bleibt das Cookie: die Reiter wechseln sie nicht
    assert "firma=" not in _reiter(diese.text)


def test_liste_zeigt_alle_mit_stand(c, d):
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200
    for name in ("Beispiel Blumenladen", "Muster Werkstatt", "Probe Bäckerei", "Muster Laden"):
        assert name in r.text, name
    alpha, beta, gamma, delta = (_zeile(r.text, m) for m in ("alpha", "beta", "gamma", "delta"))
    assert '<span class="chip gut">aktiv</span>' in alpha and '<span class="chip akzent">gewählt</span>' in alpha
    assert '<span class="chip gut">aktiv</span>' in beta and "gewählt" not in beta
    assert '<span class="chip warn">in Einrichtung</span>' in gamma
    assert '<span class="chip schlecht">abgebrochen</span>' in delta
    assert 'class="karte marke-zeile gewaehlt"' in r.text.split('id="marke-alpha"', 1)[0].rsplit("<li", 1)[1]
    # Profil x von y nach dem Modell der Markenseite, bei laufender Einrichtung die Schritte 1 bis 6
    assert "Profil 11 von 21" in alpha and "Profil 0 von 21" in beta and "Profil 0 von 21" in delta
    assert "2 von 6 fertig" in gamma and "Profil" not in gamma
    # dieselbe Zahl wie das Modell selbst (keine zweite Zaehlregel)
    m = marken()[0]
    assert marke_ansicht.zaehlung({"profil": m["profil"], "pflichtteil": m["pflichtteil"]}, hat_logo=True) == (11, 21)
    c.cookies.set(sprache.COOKIE, "en")
    r = c.get(LISTE, headers=H)
    assert "Profile 11 of 21" in _zeile(r.text, "alpha") and "2 of 6 done" in _zeile(r.text, "gamma")
    assert ">active</span>" in r.text and ">in setup</span>" in r.text and ">cancelled</span>" in r.text


LOGO = "data:image/png;base64,iVBORw0KGgo="
SPIEGEL = {"akzent": "#c2185b", "flaeche": "#fce4ec", "schriften": {"anzeige": "playfair", "text": "dm-sans"},
           "logo": LOGO}
ANGENOMMEN = {"abschnitte": {"Ton": "warm", "Kurz gesagt": "Wir binden Sträuße."},
              "webseite": "https://beispiel.test", "logo": LOGO}
PFLICHT = {"impressum": "Beispiel Blumenladen, Musterweg 1"}


def test_liste_zaehlt_wie_der_reiter(c, d, monkeypatch):
    """Farben, Schriften und Logo nur im Spiegel, kein gemeldetes Profil (nur der angenommene Vorschlag): Liste und
    Reiter der Marke laufen durch die echten daten- und API-Funktionen ueber dieselbe gefaelschte Datenbank und
    zeigen dieselbe Zahl."""
    from spaces.marketing.api import marke as api_marke
    monkeypatch.setenv(daten.PULT_ENV, "test-pult-schluessel")
    monkeypatch.setattr(daten, "marke", ECHT_MARKE)
    monkeypatch.setattr(daten, "marken_alle", ECHT_MARKEN_ALLE)
    kopf = {"name": "Beispiel Blumenladen", "einrichtung": None, "einrichtung_stand": None, "pflichtteil": PFLICHT,
            "stand": "2026-12-01", "gespiegelt_am": None, "fehler": None, "hinweise": [], "profil": None,
            "gestalt": SPIEGEL}
    zeile = {"id": "alpha", "name": "Beispiel Blumenladen", "aktiv": True, "einrichtung": None,
             "einrichtung_stand": None, "pflichtteil": PFLICHT, "profil": None, "gestalt": SPIEGEL,
             "angenommen": ANGENOMMEN}

    def _einer(bauen):
        sql = bauen()
        if "FROM marketing.mandanten m" in sql:
            return dict(kopf)
        if "v.vorschlag ? 'abschnitte'" in sql:
            return {"vorschlag": ANGENOMMEN}
        return None

    def _viele(bauen):
        return [dict(zeile)] if "ORDER BY m.aktiv DESC" in bauen() else []
    monkeypatch.setattr(api_marke, "_lesen_einer", _einer)
    monkeypatch.setattr(api_marke, "_lesen", _viele)
    monkeypatch.setattr(api_marke, "_schreiben", lambda bauen: {"ok": True})

    reiter = c.get(SEITE, headers=H)
    assert reiter.status_code == 200 and f'<img src="{LOGO}"' in reiter.text      # das Logo steht im Markenblatt
    zahlen = [tuple(map(int, z)) for z in re.findall(r'<span class="stand">(\d+) von (\d+)</span>', reiter.text)]
    assert len(zahlen) == 4
    fertig, gesamt = sum(z[0] for z in zahlen), sum(z[1] for z in zahlen)
    liste = c.get(LISTE, headers=H)
    assert liste.status_code == 200 and "data:image" not in liste.text
    assert f"Profil {fertig} von {gesamt}" in _zeile(liste.text, "alpha")
    # die Quellen aus dem Spiegel und dem Rueckfall zaehlen wirklich mit (Logo, Farben, Schriften, Webseite, ...)
    assert (fertig, gesamt) == (7, 21)


def test_zeilenaktionen_ohne_hauptknopf(c, d):
    r = c.get(LISTE, headers=H)
    haupt = r.text.split("</header>", 1)[1]
    assert 'class="knopf primaer"' not in haupt and "primaer" not in haupt.split('id="neue-marke"', 1)[1]
    assert '<button type="submit">Einrichtung starten</button>' in haupt     # der eine Hauptknopf der Ansicht
    assert '<button type="submit">Öffnen</button>' in _zeile(r.text, "beta")
    gamma = _zeile(r.text, "gamma")
    assert f'<a class="knopf" href="{SEITE}?einrichtung=gamma">Fortsetzen</a>' in gamma
    assert '<button type="submit" class="leise">Abbrechen</button>' in gamma
    assert '<button type="submit">Fortsetzen</button>' in _zeile(r.text, "delta")
    # im Stil: Knoepfe der Zeilen ohne Akzentflaeche, Abbrechen noch leiser
    assert ".marke-aktionen .anlegen button { background: transparent;" in huelle.STIL
    assert ".marke-aktionen .anlegen button.leise {" in huelle.STIL


def test_ruhende_marke_ohne_aktion_und_ohne_profil(c, d):
    d["marken"] = [{"id": "ruhig", "name": "Probe Laden", "aktiv": False, "einrichtung": None}]  # ohne Profil-Felder
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200
    zeile = _zeile(r.text, "ruhig")
    assert '<span class="chip">ruht</span>' in zeile and "Profil 0 von 21" in zeile
    assert "<form" not in zeile and "<a " not in zeile


def test_oeffnen_ist_firmenwechsel_formular(c, d):
    beta = _zeile(c.get(LISTE, headers=H).text, "beta")
    assert '<form method="post" action="/oberflaeche/firma"' in beta
    assert 'name="firma" value="beta"' in beta and f'name="zurueck" value="{SEITE}"' in beta
    assert f'name="csrf" value="{huelle.csrf_marke()}"' in beta and ">Öffnen</button>" in beta
    for mid in ("gamma", "delta"):
        assert "/oberflaeche/firma" not in _zeile(c.get(LISTE, headers=H).text, mid)
    # der Weg selbst ist der vorhandene Firmenwechsel
    r = _post(c, "/oberflaeche/firma", {"firma": "beta", "zurueck": SEITE})
    assert r.status_code == 303 and r.headers["location"] == SEITE and f"{huelle.COOKIE_FIRMA}=beta" in \
        r.headers["set-cookie"]


def test_laufende_hat_fortsetzen_und_abbrechen(c, d):
    gamma = _zeile(c.get(LISTE, headers=H).text, "gamma")
    assert f'href="{SEITE}?einrichtung=gamma">Fortsetzen</a>' in gamma
    assert f'action="{SEITE}/einrichtung/abbrechen"' in gamma and 'name="einrichtung" value="gamma"' in gamma
    assert ">Abbrechen</button>" in gamma and f"{SEITE}/fortsetzen" not in gamma
    delta = _zeile(c.get(LISTE, headers=H).text, "delta")
    assert f'action="{SEITE}/fortsetzen"' in delta and 'name="id" value="delta"' in delta
    assert "einrichtung/abbrechen" not in delta and "?einrichtung=" not in delta


def test_abgebrochene_fortsetzen_startet_einrichtung(c, d):
    r = _post(c, f"{SEITE}/fortsetzen", {"id": "delta"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?einrichtung=delta"
    assert d["neu"] == [("Muster Laden", "", marke.VON)]


@pytest.mark.parametrize("mid", ["alpha", "gamma", "erfunden", ""])
def test_fortsetzen_nur_abgebrochene(c, d, mid):
    r = _post(c, f"{SEITE}/fortsetzen", {"id": mid})
    assert r.status_code == 422 and "kann nicht fortgesetzt werden" in r.text
    assert d["neu"] == []


def test_fortsetzen_ohne_csrf_403(c, d):
    assert _post(c, f"{SEITE}/fortsetzen", {"id": "delta"}, csrf=False).status_code == 403
    assert c.post(f"{SEITE}/fortsetzen", data={"id": "delta", "csrf": huelle.csrf_marke()},
                  follow_redirects=False).status_code == 401
    assert d["neu"] == []


def test_fortsetzen_lesefehler_zeigt_fehlerseite(c, d, monkeypatch):
    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "marken_alle", _weg)
    assert _post(c, f"{SEITE}/fortsetzen", {"id": "delta"}).status_code == 503 and d["neu"] == []


def test_neue_marke_steht_in_der_liste(c, d):
    r = c.get(LISTE, headers=H)
    assert f'action="{SEITE}/neu"' in r.text and 'name="name"' in r.text
    neu = r.text.split('id="neue-marke"', 1)[1].split("</section>", 1)[0]
    assert f'action="{SEITE}/neu"' in neu
    assert 'details class="aufklapp neu' not in r.text                   # immer sichtbar, nicht aufklappbar
    assert r.text.index('id="neue-marke"') < r.text.index('id="marke-alpha"')
    diese = c.get(SEITE, headers=H)
    assert f'action="{SEITE}/neu"' not in diese.text and 'id="neue-marke"' not in diese.text
    kopf = diese.text.split("</header>")[0]
    assert '<a class="knopf" href="/oberflaeche/marke?ansicht=alle">Neue Marke</a>' in kopf
    assert 'class="knopf primaer"' not in kopf


def test_hinweis_auf_einrichtungen_fuehrt_in_die_liste(c, d):
    r = c.get(SEITE, headers=H)
    assert '<a href="/oberflaeche/marke?ansicht=alle">1 Marke ist in Einrichtung</a>' in r.text
    assert f'href="{SEITE}?einrichtung=gamma"' not in r.text                # keine Einzel-Links mehr
    d["marken"] = marken() + [{**marken()[2], "id": "eps", "name": "Probe Markt"}]
    assert '<a href="/oberflaeche/marke?ansicht=alle">2 Marken sind in Einrichtung</a>' in \
        c.get(SEITE, headers=H).text
    d["marken"] = marken()[:2]
    assert "in Einrichtung" not in c.get(SEITE, headers=H).text


def test_liste_nicht_lesbar_bleibt_seite(c, d, monkeypatch):
    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "marken_alle", _weg)
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200
    assert '<p class="fehler">Die Liste der Marken ist gerade nicht lesbar. Bitte später neu laden.</p>' in r.text
    assert "Noch keine Marken" not in r.text and 'class="marken-liste"' not in r.text
    assert ">Alle Marken</a>" in _reiter(r.text)                              # ohne Zahl
    assert f'action="{SEITE}/neu"' in r.text                                  # anlegen geht trotzdem
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and ">Alle Marken</a>" in _reiter(r.text) and r.text.count('class="gruppe"') == 4
    # eine wirklich leere Liste sagt es
    monkeypatch.setattr(daten, "marken_alle", lambda: [])
    r = c.get(LISTE, headers=H)
    assert "Noch keine Marken." in r.text and 'class="fehler"' not in r.text and ">Alle Marken (0)</a>" in r.text


def test_name_maskiert_in_liste(c, d):
    boese = '"><b>x</b>'
    d["marken"] = [{**marken()[1], "id": f"a{boese}", "name": "<script>y</script>"},
                   {**marken()[2], "id": f"g{boese}", "name": "<i>z</i>"},
                   {**marken()[3], "id": f"d{boese}", "name": "<u>w</u>"}]
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200
    for roh in ("<script>y</script>", "<i>z</i>", "<u>w</u>", "<b>x</b>"):
        assert roh not in r.text.split("<main>", 1)[1], roh
    assert "&lt;script&gt;y&lt;/script&gt;" in r.text
    assert 'value="a&quot;&gt;&lt;b&gt;x&lt;/b&gt;"' in r.text
    assert 'href="/oberflaeche/marke?einrichtung=g%22%3E%3Cb%3Ex%3C%2Fb%3E"' in r.text
    assert " style=" not in r.text


def test_abbrechen_fuehrt_in_die_liste(c, d):
    r = _post(c, f"{SEITE}/einrichtung/abbrechen", {"einrichtung": "gamma"})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?ansicht=alle&abgebrochen=1"
    assert d["abbr"] == ["gamma"]
    seite = c.get(r.headers["location"], headers=H).text
    assert '<p class="erfolg">' in seite and "Fortsetzen" in seite.split('<p class="erfolg">', 1)[1].split("</p>")[0]


def test_liste_baut_keine_eigene_leiste(c, d, monkeypatch):
    zaehler = {"n": 0}
    echt = assistent.leiste

    def _leiste(*werte, **mehr):
        zaehler["n"] += 1
        return echt(*werte, **mehr)
    monkeypatch.setattr(assistent, "leiste", _leiste)
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200 and zaehler["n"] == 0 and r.text.count("<vm-chat") <= 1
    assert c.get(SEITE, headers=H).status_code == 200 and zaehler["n"] == 1        # die Attrappe greift


def test_liste_liest_einmal_je_seite(c, d):
    c.get(LISTE, headers=H)
    assert d["alle"] == 1 and d["marke"] == []                                  # kein Profil fuer die Liste
    d["alle"] = 0
    c.get(SEITE, headers=H)
    assert d["alle"] == 1


def test_daten_marken_alle_nur_mit_kennung(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    monkeypatch.setattr(api_marke, "marken_uebersicht", lambda x_pult_key=None: {"marken": [
        {"id": "alpha", "name": "Beispiel Blumenladen"}, {"id": 7}, "kaputt", {"name": "ohne"}]})
    assert daten.marken_alle() == [{"id": "alpha", "name": "Beispiel Blumenladen"}]
    monkeypatch.setattr(api_marke, "marken_uebersicht", lambda x_pult_key=None: {"x": 1})
    assert daten.marken_alle() == []


def test_texte_beider_sprachen():
    assert set(marken_liste.TEXTE["de"]) == set(marken_liste.TEXTE["en"])
    assert marken_liste in oberflaeche.MODULE_MIT_TEXTEN
