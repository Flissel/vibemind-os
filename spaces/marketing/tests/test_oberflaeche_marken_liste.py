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
ECHT_LOESCHEN = getattr(daten, "marke_loeschen", None)
ECHT_VORSCHAU = getattr(daten, "marke_loeschen_vorschau", None)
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
    # Loeschen (Task 6): Vorschau je Kennung aus gerufen["marken"], Loeschen nur gemerkt (nie echt)
    gerufen.update({"vorschau": [], "loeschen": [], "zahlen": zahlen(), "sperre": {}, "loesch_fehler": None,
                    "vorschau_fehler": None})

    def _vorschau(mid):
        gerufen["vorschau"].append(mid)
        if gerufen["vorschau_fehler"] is not None:
            raise gerufen["vorschau_fehler"]
        eintrag = next((m for m in gerufen["marken"] if m["id"] == mid), None)
        if eintrag is None:
            raise daten.DatenFehler("abgelehnt", "Unbekannter Mandant")
        return {"mandant": mid, "name": eintrag["name"], "aktiv": eintrag.get("aktiv") is True,
                "zahlen": dict(gerufen["zahlen"]), "verteiler": False, "laeuft": False, **gerufen["sperre"]}

    def _loeschen(mid, von):
        gerufen["loeschen"].append((mid, von))
        if gerufen["loesch_fehler"] is not None:
            raise gerufen["loesch_fehler"]
    monkeypatch.setattr(daten, "marke_loeschen_vorschau", _vorschau)
    monkeypatch.setattr(daten, "marke_loeschen", _loeschen)
    return gerufen


def zahlen(**mehr) -> dict:
    """Zahlen der Loesch-Vorschau: 3 Newsletter, keine Reels und keine langen Videos, keine offenen Auftraege."""
    return {"inhalte": 3, "plan": 2, "kampagnen": 1, "reels": 0, "folgen": 4, "lange_videos": 0, "vorlagen": 5,
            "unterlagen": 0, "auftraege_offen": 0, **mehr}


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
    # seit Task 6 nur "Löschen" (Verweis auf die Bestaetigungsseite), sonst kein Weg
    assert "<form" not in zeile and zeile.count("<a ") == 1 and ">Löschen</a>" in zeile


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


def test_fortsetzen_mit_anderer_kennung_fuehrt_in_die_liste(c, d, monkeypatch):
    """Zwei abgebrochene Einrichtungen gleichen Namens: die API setzt per Name fort und kann eine andere Marke
    nennen als die geklickte. Dann nie still in deren Einrichtung, sondern in die Liste mit einem Satz."""
    d["marken"] = marken() + [{**marken()[3], "id": "eps"}]                 # zweite "Muster Laden", abgebrochen
    monkeypatch.setattr(daten, "marke_neu", lambda n, w, v: d["neu"].append((n, w, v)) or "eps")
    r = _post(c, f"{SEITE}/fortsetzen", {"id": "delta"})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?ansicht=alle&andere=1"
    assert d["neu"] == [("Muster Laden", "", marke.VON)] and "einrichtung=" not in r.headers["location"]
    satz = ("Weitergeführt wurde eine andere Einrichtung mit demselben Namen. Sie steht in der Liste als „in "
            "Einrichtung“.")
    seite = c.get(r.headers["location"], headers=H).text
    assert f'<p class="fehler">{satz}</p>' in seite
    c.cookies.set(sprache.COOKIE, "en")
    assert "Another setup with the same name was continued. It is in the list as “in setup”." in \
        c.get(r.headers["location"], headers=H).text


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
    monkeypatch.setattr(daten, "marken_alle", ECHT_MARKEN_ALLE)          # die echte Funktion statt der conftest-Attrappe
    monkeypatch.setattr(api_marke, "marken_uebersicht", lambda x_pult_key=None: {"marken": [
        {"id": "alpha", "name": "Beispiel Blumenladen"}, {"id": 7}, "kaputt", {"name": "ohne"}]})
    assert daten.marken_alle() == [{"id": "alpha", "name": "Beispiel Blumenladen"}]
    monkeypatch.setattr(api_marke, "marken_uebersicht", lambda x_pult_key=None: {"x": 1})
    assert daten.marken_alle() == []


def test_texte_beider_sprachen():
    assert set(marken_liste.TEXTE["de"]) == set(marken_liste.TEXTE["en"])
    assert marken_liste in oberflaeche.MODULE_MIT_TEXTEN


# --- Task 6: Marke loeschen mit Bestaetigungsseite ------------------------------------------------------------

LOESCHEN = f"{SEITE}/loeschen"
# Dateien ohne Zuordnung sind "Gemeinsam" und fuer jede Marke waehlbar (api/medien_mandant.py); Logos bleiben ueber
# ihren Dateinamen verborgen
PFLICHT_SAETZE = ("Das lässt sich nicht zurückholen.",
                  "Bild- und Videodateien bleiben auf dem Server. Danach kann jede Marke sie auswählen, nur die Logos "
                  "nicht.")
DATEIEN_GESPERRT = ("Bild- und Videodateien blieben auf dem Server. Danach könnte jede Marke sie auswählen, nur die "
                    "Logos nicht.")


def _bestaetigung(mid: str) -> str:
    return f"{LISTE}&loeschen={mid}"


def _main(text: str) -> str:
    return text.split("<main>", 1)[1]


def _verschwindet(text: str) -> str:
    return text.split('<ul class="loeschen-liste">', 1)[1].split("</ul>", 1)[0]


def test_jede_zeile_hat_loeschen_als_letzte_leise_aktion(c, d):
    r = c.get(LISTE, headers=H)
    for mid in ("alpha", "beta", "gamma", "delta"):
        aktionen = _zeile(r.text, mid).split('<div class="marke-aktionen">', 1)[1]
        verweis = f'<a class="knopf leise gefahr" href="/oberflaeche/marke?ansicht=alle&amp;loeschen={mid}">Löschen</a>'
        assert aktionen.endswith(verweis + "</div>"), mid
    assert d["loeschen"] == [] and d["vorschau"] == []                        # die Liste liest keine Vorschau
    # Warnfarbe ruhig: im Marke-Block (dem letzten Block von STIL) mit var(--schlecht)
    block = huelle.STIL.split("/* Marke (08.12.)", 1)[1]
    assert "a.knopf.leise.gefahr {" in block and "var(--schlecht)" in block.split("a.knopf.leise.gefahr {", 1)[1]


def test_loeschseite_zaehlt_auf(c, d):
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 200
    haupt = _main(r.text)
    assert "<h2>Muster Werkstatt löschen</h2>" in haupt
    liste = _verschwindet(haupt)
    assert "<li>Newsletter und Entwürfe: 3</li>" in liste and "<li>Einträge im Kampagnenplan: 2</li>" in liste
    assert "<li>Kampagnen: 1</li>" in liste and "<li>Podcast-Folgen: 4</li>" in liste
    assert "<li>Vorlagen und Layouts: 5</li>" in liste
    assert "Reels" not in liste and "Lange Videos" not in liste and "Aufträge" not in liste       # 0 entfaellt
    assert "<li>Markenprofil und Verlauf mit dem Assistenten</li>" in liste                       # immer
    for satz in PFLICHT_SAETZE:
        assert satz in haupt, satz
    form = haupt.split(f'<form method="post" action="{LOESCHEN}"', 1)[1].split("</form>", 1)[0]
    assert f'name="csrf" value="{huelle.csrf_marke()}"' in form and 'name="id" value="beta"' in form
    assert '<input type="text" name="name"' in form and "Muster Werkstatt" in form             # Aufforderung
    assert '<button type="submit" class="gefahr">Endgültig löschen</button>' in form
    assert 'value="Muster Werkstatt"' not in form                       # der erwartete Name reist nicht mit
    assert '<a class="knopf leise" href="/oberflaeche/marke?ansicht=alle">Doch nicht</a>' in haupt
    # statt der Liste: kein Formular "Neue Marke", keine Zeilen; die Reiter bleiben
    assert 'id="neue-marke"' not in haupt and 'class="marken-liste"' not in haupt
    assert ">Alle Marken (4)</a>" in _reiter(r.text)
    # ein GET loescht nie
    assert d["vorschau"] == ["beta"] and d["loeschen"] == []
    # Reihenfolge: Liste und Saetze vor dem Formular
    assert haupt.index("loeschen-liste") < haupt.index(PFLICHT_SAETZE[0]) < haupt.index(f'action="{LOESCHEN}"')


def test_loeschseite_nennt_offene_auftraege(c, d):
    d["zahlen"] = zahlen(auftraege_offen=2)
    assert "<li>2 offene Aufträge werden geschlossen (nicht gelöscht)</li>" in \
        _verschwindet(c.get(_bestaetigung("beta"), headers=H).text)
    d["zahlen"] = zahlen(auftraege_offen=1)
    assert "<li>1 offener Auftrag wird geschlossen (nicht gelöscht)</li>" in \
        _verschwindet(c.get(_bestaetigung("beta"), headers=H).text)
    d["zahlen"] = zahlen(auftraege_offen=0)
    assert "Auftr" not in _verschwindet(c.get(_bestaetigung("beta"), headers=H).text)
    d["zahlen"] = {n: w for n, w in zahlen().items() if n != "auftraege_offen"}     # fehlt der Schluessel: 0
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 200 and "Auftr" not in _verschwindet(r.text) and f'action="{LOESCHEN}"' in r.text


@pytest.mark.parametrize("feld", ["inhalte", "reels", "vorlagen"])
@pytest.mark.parametrize("wert", [None, "drei", -1, True])
def test_loeschseite_ohne_verlaessliche_zahl_ohne_formular(c, d, feld, wert):
    """Eine fehlende oder unlesbare Zahl wird nie still zu 0: dann gibt es keine Loeschseite (fail closed)."""
    d["zahlen"] = {**zahlen(), feld: wert} if wert is not None else {n: w for n, w in zahlen().items() if n != feld}
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 503 and f'action="{LOESCHEN}"' not in r.text and "Traceback" not in r.text
    assert d["loeschen"] == []


@pytest.mark.parametrize("sperre, satz", [
    ({"verteiler": True}, "Diese Marke hat noch einen Verteiler mit Empfängern."),
    ({"laeuft": True}, "Für diese Marke läuft gerade noch Arbeit"),
])
def test_loeschseite_gesperrt_ohne_formular(c, d, sperre, satz):
    d["sperre"] = sperre
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 200
    haupt = _main(r.text)
    assert satz in haupt
    assert f'action="{LOESCHEN}"' not in haupt and 'name="name"' not in haupt and "Endgültig löschen" not in haupt
    # der Grund steht oben, vor der Aufzaehlung; der Rueckweg fuehrt in die Liste
    assert haupt.index(satz) < haupt.index("loeschen-liste")
    assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in haupt
    assert d["loeschen"] == []
    _gesperrter_wortlaut(haupt)


def _gesperrter_wortlaut(haupt: str) -> None:
    """Gesperrt (V4): "Das würde verschwinden:", kein Satz zur Endgueltigkeit; die Aufzaehlung bleibt."""
    assert "<p>Das würde verschwinden:</p>" in haupt and "Das verschwindet:" not in haupt
    assert PFLICHT_SAETZE[0] not in haupt and 'class="loeschen-liste"' in haupt
    # der Satz zu den Dateien im Konjunktiv wie die Ueberschrift
    assert DATEIEN_GESPERRT in haupt and PFLICHT_SAETZE[1] not in haupt
    assert "keiner Marke mehr" not in haupt


def test_loeschseite_bei_verteiler_ohne_formular(c, d):
    d["sperre"] = {"verteiler": True}
    haupt = _main(c.get(_bestaetigung("alpha"), headers=H).text)
    assert "Verteiler" in haupt and f'action="{LOESCHEN}"' not in haupt
    assert "läuft gerade noch Arbeit" not in haupt
    _gesperrter_wortlaut(haupt)


def test_loeschseite_bei_laufendem_auftrag_ohne_formular(c, d):
    d["sperre"] = {"laeuft": True}
    haupt = _main(c.get(_bestaetigung("gamma"), headers=H).text)
    assert "läuft gerade noch Arbeit" in haupt and f'action="{LOESCHEN}"' not in haupt
    assert "Verteiler" not in haupt
    _gesperrter_wortlaut(haupt)


def test_loeschseite_ungesperrt_unveraenderter_wortlaut(c, d):
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert "<p>Das verschwindet:</p>" in haupt and "würde" not in haupt and PFLICHT_SAETZE[0] in haupt
    assert PFLICHT_SAETZE[1] in haupt and DATEIEN_GESPERRT not in haupt and "keiner Marke mehr" not in haupt


@pytest.mark.parametrize("mid", ["erfunden", "", "a%22%3E%3Cb%3E"])
def test_loeschseite_unbekannte_kennung(c, d, mid):
    r = c.get(_bestaetigung(mid), headers=H)
    assert r.status_code == 200 and "Traceback" not in r.text
    haupt = _main(r.text)
    assert "Diese Marke gibt es nicht (mehr)." in haupt and f'action="{LOESCHEN}"' not in haupt
    assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in haupt
    assert "<b>" not in haupt and d["loeschen"] == []
    assert d["vorschau"] == ([] if mid == "" else [mid.replace("%22%3E%3Cb%3E", '"><b>')])


def test_loeschseite_vorschau_nicht_lesbar(c, d):
    d["vorschau_fehler"] = daten.DatenFehler("nicht_erreichbar")
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 503 and f'action="{LOESCHEN}"' not in r.text and d["loeschen"] == []


def test_loeschseite_maskiert(c, d):
    d["marken"] = [{**marken()[1], "id": "beta", "name": '<script>x</script>"'}]
    r = c.get(_bestaetigung("beta"), headers=H)
    assert "<script>x" not in _main(r.text) and "&lt;script&gt;x&lt;/script&gt;&quot; löschen" in r.text
    assert " style=" not in r.text


def test_loeschseite_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    d["zahlen"] = zahlen(auftraege_offen=2)
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert "<h2>Delete Muster Werkstatt</h2>" in haupt and "Delete for good" in haupt and "Never mind" in haupt
    assert "2 open tasks will be closed (not deleted)" in haupt and "This cannot be undone." in haupt
    assert "Image and video files stay on the server. Afterwards every brand can pick them, except the logos." \
        in haupt
    assert ">Delete</a>" in _zeile(c.get(LISTE, headers=H).text, "beta")
    d["sperre"] = {"verteiler": True}
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert "Image and video files would stay on the server. Afterwards every brand could pick them, except the " \
           "logos." in haupt and "no longer belong" not in haupt


# --- Unterlagen der Marke (108): gezaehlt und mit geloescht --------------------------------------------------------

UNTERLAGEN_WEG = "Die abgelegten Unterlagen der Marke werden dagegen mit gelöscht, auch Bilder darunter."
UNTERLAGEN_WEG_GESPERRT = "Die abgelegten Unterlagen der Marke würden dagegen mit gelöscht, auch Bilder darunter."


def test_loeschseite_zaehlt_die_unterlagen(c, d):
    d["zahlen"] = zahlen(unterlagen=2)
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    liste = _verschwindet(haupt)
    assert "<li>Unterlagen: 2</li>" in liste
    # neben den anderen Zahlen, vor dem Markenprofil
    assert liste.index("<li>Vorlagen und Layouts: 5</li>") < liste.index("<li>Unterlagen: 2</li>") \
        < liste.index("<li>Markenprofil")
    d["zahlen"] = zahlen(unterlagen=0)                                 # 0 entfaellt wie bei den Nachbarn
    assert "Unterlagen:" not in _verschwindet(c.get(_bestaetigung("beta"), headers=H).text)


def test_loeschseite_sagt_dass_die_unterlagen_mit_gehen(c, d):
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    # im selben Absatz wie der Satz zu den Bild- und Videodateien, die bleiben, gleich danach
    satz = PFLICHT_SAETZE[1] + " " + UNTERLAGEN_WEG
    assert f'<p class="meta">{satz}</p>' in haupt and UNTERLAGEN_WEG_GESPERRT not in haupt
    d["sperre"] = {"laeuft": True}
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert f'<p class="meta">{DATEIEN_GESPERRT} {UNTERLAGEN_WEG_GESPERRT}</p>' in haupt
    assert UNTERLAGEN_WEG not in haupt


def test_loeschseite_unterlagen_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    d["zahlen"] = zahlen(unterlagen=3)
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert "<li>Documents: 3</li>" in _verschwindet(haupt)
    assert ("Image and video files stay on the server. Afterwards every brand can pick them, except the logos. "
            "The stored documents of the brand, images among them, are deleted with it.") in haupt
    d["sperre"] = {"verteiler": True}
    haupt = _main(c.get(_bestaetigung("beta"), headers=H).text)
    assert "The stored documents of the brand, images among them, would be deleted with it." in haupt


@pytest.mark.parametrize("wert", [None, "zwei", -1, True])
def test_loeschseite_ohne_lesbare_zahl_der_unterlagen_ohne_formular(c, d, wert):
    d["zahlen"] = ({**zahlen(), "unterlagen": wert} if wert is not None
                   else {n: w for n, w in zahlen().items() if n != "unterlagen"})
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 503 and f'action="{LOESCHEN}"' not in r.text and d["loeschen"] == []


@pytest.mark.parametrize("getippt", ["Muster Werkstatt", "  Muster   Werkstatt ", "Muster\tWerkstatt"])
def test_loeschen_mit_richtigem_namen(c, d, getippt):
    r = _post(c, LOESCHEN, {"id": "beta", "name": getippt})
    assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?ansicht=alle&geloescht=1"
    assert d["loeschen"] == [("beta", marke.VON)]
    seite = c.get(r.headers["location"], headers=H).text
    assert '<p class="erfolg">Die Marke ist gelöscht.</p>' in seite


@pytest.mark.parametrize("getippt", ["muster werkstatt", "MUSTER WERKSTATT", "Muster", "", "   ",
                                     "Beispiel Blumenladen", "beta", "Muster Werkstatt."])
def test_loeschen_falscher_name_loescht_nicht(c, d, getippt):
    r = _post(c, LOESCHEN, {"id": "beta", "name": getippt})
    assert r.status_code == 422 and "Der getippte Name passt nicht zur Marke. Gelöscht wurde nichts." in r.text
    assert d["loeschen"] == []
    _nochmal_bestaetigen(r.text, getippt)


ABSAGE_NAME = '<p class="loeschen-absage">Der getippte Name passt nicht zur Marke. Gelöscht wurde nichts.</p>'


def _nochmal_bestaetigen(text: str, getippt: str) -> None:
    """Falscher oder leerer Name (F4): dieselbe Bestaetigungsseite noch einmal, der Satz ueber dem Formular, das
    Namensfeld leer (nie das Getippte); die Reiter bleiben, kein Weg endet auf der Newsletter-Seite."""
    haupt = _main(text)
    assert "<h2>Muster Werkstatt löschen</h2>" in haupt and ABSAGE_NAME in haupt
    form = haupt.split(f'<form method="post" action="{LOESCHEN}"', 1)[1].split("</form>", 1)[0]
    assert '<input type="text" name="name" autocomplete="off" spellcheck="false" required>' in form
    assert 'name="id" value="beta"' in form and f'name="csrf" value="{huelle.csrf_marke()}"' in form
    # nie vorbefuellt: genau csrf, id und das leere Namensfeld (das Getippte reist nicht als Wert zurueck)
    assert form.count("<input") == 3 and 'name="name" value=' not in haupt
    assert getippt == "beta" or not getippt.strip() or f'value="{huelle.e(getippt)}"' not in haupt
    assert haupt.index(ABSAGE_NAME) < haupt.index(f'action="{LOESCHEN}"')
    assert ">Alle Marken (4)</a>" in _reiter(text) and "/oberflaeche/newsletter" not in haupt
    # Sprach- und Firmenwahl fuehren zurueck auf die Bestaetigungsseite, nicht auf den POST-Weg
    assert 'name="zurueck" value="/oberflaeche/marke?ansicht=alle&amp;loeschen=beta"' in text
    # Warnfarbe im Marke-Block
    block = huelle.STIL.split("/* Marke (08.12.)", 1)[1]
    assert "p.loeschen-absage {" in block and "var(--schlecht)" in block.split("p.loeschen-absage {", 1)[1]


def test_loeschen_ohne_namensfeld_loescht_nicht(c, d):
    r = _post(c, LOESCHEN, {"id": "beta"})
    assert r.status_code == 422 and d["loeschen"] == []
    _nochmal_bestaetigen(r.text, "")


def test_loeschen_falscher_name_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster"})
    assert r.status_code == 422 and d["loeschen"] == []
    assert '<p class="loeschen-absage">The typed name does not match the brand. Nothing was deleted.</p>' in r.text
    assert "<h2>Delete Muster Werkstatt</h2>" in r.text and 'value="Muster"' not in r.text


ZURUECK_LISTE = '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>'


def test_andere_absagen_fuehren_zurueck_in_die_liste(c, d):
    """Unbekannte Marke, letzte aktive und Absage der DB bleiben Fehlerseiten, aber mit Rueckweg in die Liste."""
    r = _post(c, LOESCHEN, {"id": "erfunden", "name": "Muster Werkstatt"})
    assert r.status_code == 422 and ZURUECK_LISTE in r.text
    d["marken"] = [marken()[0], marken()[3]]
    r = _post(c, LOESCHEN, {"id": "alpha", "name": "Beispiel Blumenladen"})
    assert r.status_code == 422 and LETZTE_DE in r.text and ZURUECK_LISTE in r.text
    d["marken"] = marken()
    d["loesch_fehler"] = daten.DatenFehler("abgelehnt", "Marke hat noch einen Verteiler")
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == 422 and "Grund: Marke hat noch einen Verteiler" in r.text and ZURUECK_LISTE in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, LOESCHEN, {"id": "erfunden", "name": "x"})
    assert '<a href="/oberflaeche/marke?ansicht=alle">Back to all brands</a>' in r.text
    # andere Aufrufer behalten den Rueckweg auf die Uebersicht
    assert f'<a href="{huelle.PFAD}/newsletter">' in huelle.abgelehnt("de", "Nein").body.decode()
    assert d["loeschen"] == [("beta", marke.VON)]


@pytest.mark.parametrize("mid", ["erfunden", "", "BETA"])
def test_loeschen_fremde_kennung_loescht_nicht(c, d, mid):
    r = _post(c, LOESCHEN, {"id": mid, "name": "Muster Werkstatt"})
    assert r.status_code == 422 and "Diese Marke gibt es nicht (mehr)." in r.text
    assert d["loeschen"] == []


def test_loeschen_liest_den_namen_frisch(c, d):
    """Zwischen Seite und Klick umbenannt: der alte Name loescht nicht, der neue schon; geloescht: unbekannt."""
    c.get(_bestaetigung("beta"), headers=H)
    d["marken"] = [{**marken()[0]}, {**marken()[1], "name": "Muster Werkstatt Neu"}]
    assert _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"}).status_code == 422
    assert d["loeschen"] == []
    d["marken"] = [marken()[0]]
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == 422 and "gibt es nicht (mehr)" in r.text and d["loeschen"] == []


def test_loeschen_ohne_csrf_403(c, d):
    assert _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"}, csrf=False).status_code == 403
    assert _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt", "csrf": "falsch"}, csrf=False
                 ).status_code == 403
    assert d["loeschen"] == []


def test_loeschen_ohne_schluessel_401(c, d):
    r = c.post(LOESCHEN, data={"id": "beta", "name": "Muster Werkstatt", "csrf": huelle.csrf_marke()},
               follow_redirects=False)
    assert r.status_code == 401 and d["loeschen"] == []
    # auch die Bestaetigungsseite braucht den Schluessel
    assert c.get(_bestaetigung("beta")).status_code == 401 and d["vorschau"] == []


def test_loeschen_nur_per_post(c, d):
    assert c.get(LOESCHEN, headers=H).status_code == 405 and d["loeschen"] == []


def test_ablehnung_der_db_wird_satz(c, d):
    d["loesch_fehler"] = daten.DatenFehler("abgelehnt", "Marke versendet noch an <b>Empfänger</b>")
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == 422
    assert "Grund: Marke versendet noch an &lt;b&gt;Empfänger&lt;/b&gt;" in r.text and "<b>Empf" not in r.text
    assert "gelöscht." not in r.text and "location" not in r.headers
    assert d["loeschen"] == [("beta", marke.VON)]


@pytest.mark.parametrize("art, status", [("nicht_erreichbar", 503), ("nicht_verbunden", 503)])
def test_loeschen_fehler_wird_fehlerseite(c, d, art, status):
    d["loesch_fehler"] = daten.DatenFehler(art)
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == status and "location" not in r.headers and "Traceback" not in r.text


def test_loeschen_liste_nicht_lesbar_loescht_nicht(c, d, monkeypatch):
    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "marken_alle", _weg)
    assert _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"}).status_code == 503
    assert d["loeschen"] == []


@pytest.mark.parametrize("mid, name", [("gamma", "Probe Bäckerei"), ("delta", "Muster Laden")])
def test_marke_in_einrichtung_und_abgebrochene_loeschbar(c, d, mid, name):
    assert f'action="{LOESCHEN}"' in c.get(_bestaetigung(mid), headers=H).text
    assert _post(c, LOESCHEN, {"id": mid, "name": name}).status_code == 303 and d["loeschen"] == [(mid, marke.VON)]


def test_aktive_marke_loeschbar(c, d):
    """Auch test_aktive_marke_loeschbar_wenn_eine_andere_aktiv_bleibt: nur alpha und beta, beide aktiv; beta geht,
    weil alpha aktiv bleibt."""
    d["marken"] = marken()[:2]
    seite = c.get(_bestaetigung("beta"), headers=H).text
    assert f'action="{LOESCHEN}"' in seite and "einzige aktive Marke" not in seite
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == 303 and d["loeschen"] == [("beta", marke.VON)]
    # nicht die gewaehlte Firma: das Cookie bleibt unberuehrt
    assert huelle.COOKIE_FIRMA not in r.headers.get("set-cookie", "")


def test_gewaehlte_marke_geloescht_seite_laedt_weiter(c, d, monkeypatch):
    c.cookies.set(huelle.COOKIE_FIRMA, "alpha")
    r = _post(c, LOESCHEN, {"id": "alpha", "name": "Beispiel Blumenladen"})
    assert r.status_code == 303 and d["loeschen"] == [("alpha", marke.VON)]
    keks = r.headers["set-cookie"]
    assert keks.startswith(f'{huelle.COOKIE_FIRMA}=""') and "Max-Age=0" in keks and "Path=/oberflaeche" in keks
    # die API kennt alpha nicht mehr; auch ein stehengebliebenes Cookie fuehrt auf die naechste aktive Firma
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN[1:])
    d["marken"] = marken()[1:]
    c.cookies.set(huelle.COOKIE_FIRMA, "alpha")
    d["marke"].clear()
    seite = c.get(SEITE, headers=H)
    assert seite.status_code == 200 and d["marke"] == ["beta"]
    liste = c.get(r.headers["location"], headers=H)
    assert liste.status_code == 200 and 'id="marke-alpha"' not in liste.text
    assert '<span class="chip akzent">gewählt</span>' in _zeile(liste.text, "beta")


LETZTE_DE = ("Das ist deine einzige aktive Marke. Ohne aktive Marke lässt sich das Marketing nicht bedienen. Lege "
             "zuerst eine andere Marke an und schließe ihre Einrichtung ab.")
LETZTE_EN = ("This is your only active brand. Without an active brand, marketing cannot be used. First create "
             "another brand and finish its setup.")


def test_letzte_aktive_marke_nicht_loeschbar(c, d):
    d["marken"] = [marken()[0], marken()[2], marken()[3]]           # alpha einzige aktive, dazu gamma und delta
    r = c.get(_bestaetigung("alpha"), headers=H)
    assert r.status_code == 200
    haupt = _main(r.text)
    assert LETZTE_DE in haupt and haupt.index(LETZTE_DE) < haupt.index("loeschen-liste")
    assert f'action="{LOESCHEN}"' not in haupt and 'name="name"' not in haupt and "Endgültig löschen" not in haupt
    _gesperrter_wortlaut(haupt)
    c.cookies.set(sprache.COOKIE, "en")
    haupt = _main(c.get(_bestaetigung("alpha"), headers=H).text)
    assert LETZTE_EN in haupt and "<p>This would be removed:</p>" in haupt and "This cannot be undone." not in haupt
    assert 'name="name"' not in haupt
    c.cookies.set(sprache.COOKIE, "de")
    r = _post(c, LOESCHEN, {"id": "alpha", "name": "Beispiel Blumenladen"})
    assert r.status_code == 422 and LETZTE_DE in r.text and "location" not in r.headers
    assert d["loeschen"] == []


def test_nicht_aktive_marke_loeschbar_neben_einer_aktiven(c, d):
    d["marken"] = [marken()[0], marken()[3]]                        # alpha aktiv, delta abgebrochen
    seite = _main(c.get(_bestaetigung("delta"), headers=H).text)
    assert f'action="{LOESCHEN}"' in seite and LETZTE_DE not in seite
    assert _post(c, LOESCHEN, {"id": "delta", "name": "Muster Laden"}).status_code == 303
    assert d["loeschen"] == [("delta", marke.VON)]


@pytest.mark.parametrize("danach", ["inaktiv", "weg"])
def test_letzte_aktive_marke_wettlauf(c, d, danach):
    """Seite mit zwei aktiven geoeffnet; vor dem Klick wird die andere inaktiv oder verschwindet: der POST liest
    frisch und lehnt ab."""
    d["marken"] = marken()[:2]
    assert f'action="{LOESCHEN}"' in c.get(_bestaetigung("beta"), headers=H).text
    d["marken"] = [{**marken()[0], "aktiv": False}, marken()[1]] if danach == "inaktiv" else [marken()[1]]
    r = _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert r.status_code == 422 and LETZTE_DE in r.text and d["loeschen"] == []


def test_loeschseite_liste_nicht_lesbar_ohne_formular(c, d, monkeypatch):
    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "marken_alle", _weg)
    r = c.get(_bestaetigung("beta"), headers=H)
    assert r.status_code == 503 and f'action="{LOESCHEN}"' not in r.text and d["loeschen"] == []


def test_kein_markenname_im_log(c, d, caplog):
    caplog.set_level("DEBUG")
    c.get(_bestaetigung("beta"), headers=H)
    _post(c, LOESCHEN, {"id": "beta", "name": "Muster"})
    d["loesch_fehler"] = daten.DatenFehler("abgelehnt", "Grund")
    _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    d["loesch_fehler"] = None
    _post(c, LOESCHEN, {"id": "beta", "name": "Muster Werkstatt"})
    assert "Muster Werkstatt" not in caplog.text and "Muster" not in caplog.text


def test_daten_marke_loeschen_bestaetigt_mit_kennung(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    gesehen = []

    def _loeschen(payload, x_pult_key=None):
        gesehen.append(payload)
        return {"ok": True, "geloescht": {}}
    monkeypatch.setattr(api_marke, "marke_loeschen", _loeschen)
    assert ECHT_LOESCHEN("beta", marke.VON) is None
    assert gesehen == [{"mandant": "beta", "bestaetigung": "beta", "von": marke.VON}]
    # eine Antwort ohne ok ist kein Erfolg
    monkeypatch.setattr(api_marke, "marke_loeschen", lambda payload, x_pult_key=None: {"ok": False})
    with pytest.raises(daten.DatenFehler):
        ECHT_LOESCHEN("beta", marke.VON)

    def _abgelehnt(payload, x_pult_key=None):
        from fastapi import HTTPException
        raise HTTPException(422, "Marke hat noch einen Verteiler")
    monkeypatch.setattr(api_marke, "marke_loeschen", _abgelehnt)
    with pytest.raises(daten.DatenFehler) as f:
        ECHT_LOESCHEN("beta", marke.VON)
    assert f.value.art == "abgelehnt" and f.value.grund == "Marke hat noch einen Verteiler"


def test_daten_marke_loeschen_vorschau_reicht_kennung_durch(monkeypatch):
    from spaces.marketing.api import marke as api_marke
    antwort = {"mandant": "beta", "name": "Muster Werkstatt", "zahlen": zahlen(), "verteiler": False,
               "laeuft": False}
    monkeypatch.setattr(api_marke, "marke_loeschen_vorschau",
                        lambda mandant=None, x_pult_key=None: {**antwort, "mandant": mandant})
    assert ECHT_VORSCHAU("beta") == antwort
    monkeypatch.setattr(api_marke, "marke_loeschen_vorschau", lambda mandant=None, x_pult_key=None: "kaputt")
    with pytest.raises(daten.DatenFehler):
        ECHT_VORSCHAU("beta")
