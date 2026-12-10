"""Marketing-Oberflaeche, Marke (Markenseite Stufe 3, Task 3): "Neue Marke" nimmt Unterlagen und eingefuegten Text
gleich beim Anlegen, und die Einrichtungsseite hat den Abschnitt "Unterlagen" dieser Einrichtung. Ohne Datenbank,
ohne Platte und ohne Modell: daten.* sind Attrappen, alle Marken, Dateien und Inhalte sind erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Formular ohne multipart oder ohne Dateifeld; ein Anlegen mit Unterlagen ohne CSRF, ohne Grenze (Koerper ganz
gelesen, bevor die Groesse geprueft ist), aus einer fremden Seite oder mit mehr als 5 Dateien; ein Text, der nicht als
.txt mitkommt oder vor den Dateien steht; das alte Formular ohne Datei, das sich anders verhaelt als vorher; eine
Ablehnung je Datei, die die Einrichtung verschweigt; ein Dateiname, Titel oder Markenname in der Adresse; ein
Abschnitt auf der Einrichtungsseite, der die gewaehlte Marke statt der Einrichtung liest; Handler, die in eine
abgebrochene oder unbekannte Einrichtung schreiben oder Marke und Einrichtung zugleich annehmen.
"""
from __future__ import annotations

import logging

import pytest
from fastapi import HTTPException

from spaces.marketing.api import marke as api_marke
from spaces.marketing.api import unterlagen_ablage
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_unterlagen, sprache
from spaces.marketing.tests.test_oberflaeche_marke_unterlagen import (  # noqa: F401 - c und d sind Fixtures
    H, PDF, SEITE, U_PDF, U_TXT, WEG, _abschnitt, _mehrteilig, _post, c, d)

NEU = "/oberflaeche/marke/neu"
LISTE = f"{SEITE}?ansicht=alle"
EIN = "neu-blumen-1"
PNG = b"\x89PNG\r\n\x1a\nerfunden"


def _antwort(abgelegt=("u-1", "u-2"), gegeben=None, abgelehnt=(), uebergabe=None) -> dict:
    abgelegt = list(abgelegt)
    return {"auftrag": None if uebergabe else "auftrag-1",
            "einrichtung": {"id": EIN, "name": "Beispiel Blumenladen", "fortgesetzt": False},
            "unterlagen": {"abgelegt": abgelegt, "gegeben": len(abgelegt) if gegeben is None else gegeben,
                           "abgelehnt": list(abgelehnt), "uebergabe": uebergabe}}


@pytest.fixture
def n(monkeypatch, d):
    """Attrappen fuer das Anlegen: neu (alter Weg) und mit (mit Unterlagen); antwort/fehler einstellbar."""
    g = {"neu": [], "mit": [], "antwort": _antwort(), "fehler": None}
    monkeypatch.setattr(daten, "marke_neu", lambda name, web, von: g["neu"].append((name, web, von)) or EIN)

    def _mit(name, web, unterlagen, von):
        g["mit"].append((name, web, list(unterlagen), von))
        if g["fehler"] is not None:
            raise g["fehler"]
        return g["antwort"]
    monkeypatch.setattr(daten, "marke_neu_mit_unterlagen", _mit)
    return g


def _neu(c, felder=None, dateien=(), csrf=True, kopf=None):
    f = {"name": "Beispiel Blumenladen", "webseite": "https://beispiel-blumen.example"} | dict(felder or {})
    if csrf:
        f["csrf"] = huelle.csrf_marke()
    body, ct = _mehrteilig(f, list(dateien))
    return c.post(NEU, headers={**H, "content-type": ct, **(kopf or {})}, content=body, follow_redirects=False)


def _formular(text: str) -> str:
    return text.split('id="neue-marke"', 1)[1].split("</section>", 1)[0]


def _ort(code: str, ein: str = EIN) -> str:
    return f"{SEITE}?einrichtung={ein}&unterlagen={code}#unterlagen"


# --- Formular ---------------------------------------------------------------------------------------------------

def test_formular_mehrteilig_mit_dateien_und_text(c, d, n):
    r = c.get(LISTE, headers=H)
    assert r.status_code == 200
    f = _formular(r.text)
    assert f'action="{NEU}" enctype="multipart/form-data"' in f
    assert f.count("<form") == 1 and f.count('name="csrf"') == 1
    assert '<input type="text" name="name" maxlength="80" required>' in f and 'type="url" name="webseite"' in f
    assert (f'<input type="file" name="datei" multiple accept="{marke_unterlagen.ANNEHMEN}">' in f)
    assert f'<textarea name="text" rows="5" maxlength="{unterlagen_ablage.TEXT_MAX}"></textarea>' in f
    assert f'<input type="text" name="titel" maxlength="{marke_unterlagen.TITEL_MAX}">' in f
    assert "Titel des Textes (freiwillig)" in f and "Text (freiwillig)" in f and "Unterlagen (freiwillig)" in f
    # Grenzen aus den Konstanten, in Worten; dazu: alles geht auch spaeter in der Einrichtung
    assert "bis zu 5 Dateien mit je bis zu 10 MB" in f and "höchstens 200.000 Zeichen" in f
    assert "PDF, Word (.docx), Folien (.pptx), Text und Bilder (PNG, JPG)" in f
    assert "Das alles geht auch später in der Einrichtung." in f
    assert '<button type="submit">Einrichtung starten</button>' in f
    assert "style=" not in f and "<script" not in f


def test_formular_grenzen_kommen_aus_den_konstanten(c, d, n, monkeypatch):
    monkeypatch.setattr(unterlagen_ablage, "GROESSE_MAX", 3 * 1024 * 1024)
    monkeypatch.setattr(unterlagen_ablage, "TEXT_MAX", 1234)
    monkeypatch.setattr(marke_unterlagen, "DATEIEN_MAX", 4)
    f = _formular(c.get(LISTE, headers=H).text)
    assert "bis zu 4 Dateien mit je bis zu 3 MB" in f and "höchstens 1.234 Zeichen" in f
    assert 'maxlength="1234"' in f


def test_formular_englisch(c, d, n):
    c.cookies.set(sprache.COOKIE, "en")
    f = _formular(c.get(LISTE, headers=H).text)
    assert "Documents (optional)" in f and "Title of the text (optional)" in f and "Text (optional)" in f
    assert "up to 5 files of up to 10 MB each" in f and "at most 200,000 characters" in f
    assert "You can also do all of this later in the setup." in f
    for wort in ("Dateien", "Zeichen", "freiwillig", "Einrichtung"):
        assert wort not in f, wort


def test_formular_nur_in_der_liste(c, d, n):
    assert 'id="neue-marke"' not in c.get(SEITE, headers=H).text
    assert 'id="neue-marke"' not in c.get(f"{SEITE}?einrichtung=gamma", headers=H).text


# --- Anlegen mit Unterlagen -------------------------------------------------------------------------------------

def test_zwei_dateien_und_text_ein_aufruf(c, d, n):
    r = _neu(c, {"name": "  Beispiel   Blumenladen ", "titel": "Leitbild",
                 "text": "Wir sind ein erfundener Laden.\r\nZweite Zeile"},
             [("datei", "Leitfaden.pdf", PDF), ("datei", "logo.png", PNG)])
    assert r.status_code == 303 and r.headers["location"] == _ort("abgelegt")
    assert n["mit"] == [("Beispiel Blumenladen", "https://beispiel-blumen.example",
                         [("Leitfaden.pdf", PDF), ("logo.png", PNG),
                          ("Leitbild.txt", "Wir sind ein erfundener Laden.\nZweite Zeile".encode())], marke.VON)]
    assert n["neu"] == [] and d["abgelegt"] == [] and d["lesen"] == []


def test_nur_text_ohne_titel_bekommt_den_standardtitel(c, d, n):
    r = _neu(c, {"text": "Inhalt"}, [("datei", "", b"")])
    assert r.status_code == 303
    (name, inhalt), = n["mit"][0][2]
    assert name == f"Eingefügter Text vom {huelle.tag('de', marke_unterlagen.heute())}.txt" and inhalt == b"Inhalt"


def test_nur_dateien_ohne_text(c, d, n):
    assert _neu(c, {"titel": "Titel ohne Text", "text": "  \r\n "}, [("datei", "a.pdf", PDF)]).status_code == 303
    assert n["mit"][0][2] == [("a.pdf", PDF)]


def test_fuenf_dateien_und_text_gehen(c, d, n):
    n["antwort"] = _antwort(abgelegt=[f"u-{i}" for i in range(6)], gegeben=5)
    r = _neu(c, {"text": "x"}, [("datei", f"teil{i}.pdf", PDF) for i in range(5)])
    assert r.status_code == 303 and r.headers["location"] == _ort("rest")
    assert len(n["mit"][0][2]) == 6 and n["mit"][0][2][-1][1] == b"x"


def test_mehr_als_fuenf_dateien_abgelehnt_nichts_angelegt(c, d, n):
    r = _neu(c, {}, [("datei", f"teil{i}.pdf", PDF) for i in range(6)])
    assert r.status_code == 422 and "Höchstens 5 Dateien auf einmal. Angelegt wurde nichts." in r.text
    assert n["mit"] == [] and n["neu"] == []
    assert f'href="{SEITE}?ansicht=alle"' in r.text


def test_ohne_datei_und_text_wie_heute(c, d, n):
    """Das Formular ist jetzt mehrteilig; ohne Datei und Text geht es den alten Weg (daten.marke_neu)."""
    r = _neu(c, {"titel": "egal", "text": ""}, [("datei", "", b"")])
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?einrichtung={EIN}"
    assert n["neu"] == [("Beispiel Blumenladen", "https://beispiel-blumen.example", marke.VON)] and n["mit"] == []


def test_urlencoded_wie_heute(c, d, n):
    r = _post(c, NEU, {"name": "Beispiel Blumenladen", "webseite": ""}, firma=None)
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?einrichtung={EIN}"
    assert n["neu"] == [("Beispiel Blumenladen", "", marke.VON)] and n["mit"] == []


@pytest.mark.parametrize("felder, satz", [
    ({"name": ""}, "Bitte einen Firmennamen angeben"),
    ({"name": "x" * 81}, "Bitte einen Firmennamen angeben"),
    ({"webseite": "beispiel.example"}, "Bitte eine Webseite mit https://"),
    ({"webseite": "https://anna:erfunden@beispiel-blumen.example/"}, "Bitte eine Webseite mit https://"),
])
def test_name_und_webseite_wie_heute_geprueft(c, d, n, felder, satz):
    r = _neu(c, felder, [("datei", "a.pdf", PDF)])
    assert r.status_code == 422 and satz in r.text and n["mit"] == [] and n["neu"] == []


@pytest.mark.parametrize("webseite", ["https://anna:erfunden@beispiel-blumen.example/",
                                      "HTTP://anna@beispiel-blumen.example", "https://@beispiel-blumen.example"])
def test_webseite_mit_zugangsdaten_auch_ohne_dateien_abgelehnt(c, d, n, webseite):
    """Fix-Runde 1: mehrteilig ohne Dateien und urlencoded lehnen dieselbe Adresse ab wie der Weg mit Dateien."""
    r = _neu(c, {"webseite": webseite}, [("datei", "", b"")])
    assert r.status_code == 422 and "Bitte eine Webseite mit https://" in r.text
    r = _post(c, NEU, {"name": "Beispiel Blumenladen", "webseite": webseite}, firma=None)
    assert r.status_code == 422 and "Bitte eine Webseite mit https://" in r.text
    assert n["neu"] == [] and n["mit"] == []
    # ein @ hinter dem Rechnernamen bleibt erlaubt
    r = _neu(c, {"webseite": "https://beispiel-blumen.example/kontakt?an=a@b"}, [("datei", "", b"")])
    assert r.status_code == 303 and n["neu"][-1][1] == "https://beispiel-blumen.example/kontakt?an=a@b"


def test_text_zu_lang_nichts_angelegt(c, d, n, monkeypatch):
    monkeypatch.setattr(unterlagen_ablage, "TEXT_MAX", 10)
    r = _neu(c, {"text": "x" * 11}, [("datei", "a.pdf", PDF)])
    assert r.status_code == 422 and "höchstens 10 Zeichen" in r.text and "Angelegt wurde nichts." in r.text
    assert n["mit"] == [] and n["neu"] == []


# Fix-Welle M4: die Webseiten-Pruefung gibt es zweimal (Seite: marke._name_und_webseite, API:
# api/marke.marke_neu_mit_unterlagen). Gemeinsame, erfundene Faelle: was die API ablehnt, lehnt schon das Formular ab.
WEBSEITE_GUT = ["https://beispiel-blumen.example", "http://beispiel.example/pfad?x=1#oben", "HTTPS://BEISPIEL.EXAMPLE",
                "https://beispiel-blumen.example/team/@anna", "https://beispiel-blumen.example/kontakt?an=a@b",
                "  https://beispiel-blumen.example  "]
WEBSEITE_SCHLECHT = ["beispiel-blumen.example", "ftp://beispiel.example", "https://bei spiel.example",
                     "https://beispiel.example/a\nb", "https://beispiel.example/a\tb",
                     "https://anna:erfunden@beispiel.example/", "HTTPS://anna@beispiel.example", "http://@beispiel.example/",
                     "https://beispiel.example/a\x00b", "https://beispiel.example/a\x1bb", "https://beispiel.example/a\x7fb",
                     "https://beispiel.example/a\x85b", "https://beispiel.example/a\x9fb", "https://beispiel.example/a\xa0b",
                     "https://beispiel.example/a\u200bb", "https://beispiel.example/a\u2028b",
                     "https://beispiel.example/a\u3000b", "https://beispiel.example/a\ufeffb"]


class _Durch(Exception):
    """Die API hat die Webseite angenommen und wollte die Einrichtung anlegen (hier abgefangen, keine Datenbank)."""


def _api_lehnt_ab(webseite: str, monkeypatch) -> bool:
    monkeypatch.setenv("MARKETING_PULT_KEY", "pult-k")

    def _durch(*a, **k):
        raise _Durch
    monkeypatch.setattr(api_marke, "_einrichten", _durch)
    try:
        api_marke.marke_neu_mit_unterlagen("Beispiel Blumenladen", webseite, [], "Anna", x_pult_key="pult-k")
    except _Durch:
        return False
    except HTTPException as f:
        assert f.status_code == 422 and f.detail == api_marke.WEBSEITE_UNGUELTIG, (webseite, f.detail)
        return True
    raise AssertionError("weder angenommen noch abgelehnt")


def _seite_lehnt_ab(webseite: str) -> bool:
    _, _, fehler = marke._name_und_webseite("de", {"name": "Beispiel Blumenladen", "webseite": webseite})
    return fehler is not None


@pytest.mark.parametrize("webseite", WEBSEITE_GUT + WEBSEITE_SCHLECHT)
def test_webseite_seite_lehnt_ab_was_die_api_ablehnt(monkeypatch, webseite):
    api = _api_lehnt_ab(webseite, monkeypatch)
    assert api == (webseite in WEBSEITE_SCHLECHT)            # die Faelle pruefen, was sie sagen
    if api:
        assert _seite_lehnt_ab(webseite), repr(webseite)
    else:
        assert not _seite_lehnt_ab(webseite), repr(webseite)


def test_webseite_mit_steuerzeichen_absage_im_formular(c, d, n):
    r = _neu(c, {"webseite": "https://beispiel.example/a\u200bb"}, [("datei", "a.pdf", PDF)])
    assert r.status_code == 422 and "Bitte eine Webseite mit https://" in r.text
    assert n["mit"] == [] and n["neu"] == []


# --- Rueckmeldungen ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("antwort, code, satz", [
    (_antwort(), "abgelegt", "Abgelegt. Der Assistent liest die Unterlagen jetzt"),
    (_antwort(abgelegt=[f"u-{i}" for i in range(6)], gegeben=5), "rest",
     "Abgelegt. Der Assistent liest jetzt die ersten 5 Unterlagen. Die übrigen lässt du später mit „Alle ungelesenen "
     "lesen lassen“ lesen."),
    (_antwort(uebergabe="spaeter"), "spaeter", "Abgelegt. Der Assistent konnte das Lesen gerade nicht anfangen"),
], ids=["gegeben", "rest", "spaeter"])
def test_rueckmeldung_als_kennwort_auf_der_einrichtung(c, d, n, monkeypatch, antwort, code, satz):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": EIN, "name": "Beispiel Blumenladen"}])
    n["antwort"] = antwort
    r = _neu(c, {}, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and r.headers["location"] == _ort(code)
    a = _abschnitt(c.get(r.headers["location"].split("#")[0], headers=H).text)
    assert satz in a


# Fix-Runde 1: die Startrunde lief nicht - die Webseite steht nur in ihr, also sagt die Seite, was zu tun ist
# Fix-Welle M2: dazu, dass die Unterlagen noch ungelesen sind und mit dem Knopf gegeben werden
NICHT_GESTARTET = ("Die Unterlagen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht angefangen. Schreib "
                   "ihm in der Einrichtung im Chat, sobald er frei ist, und gib ihm die noch ungelesenen Unterlagen mit "
                   "„Alle ungelesenen lesen lassen“.")
NICHT_GESTARTET_WEB = ("Die Unterlagen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht angefangen. "
                       "Schreib ihm in der Einrichtung im Chat, sobald er frei ist, nenne ihm dort die Webseite und gib "
                       "ihm die noch ungelesenen Unterlagen mit „Alle ungelesenen lesen lassen“.")


@pytest.mark.parametrize("webseite, code, satz", [
    ("https://beispiel-blumen.example", "nicht_gestartet_web", NICHT_GESTARTET_WEB),
    ("", "nicht_gestartet", NICHT_GESTARTET)], ids=["mit_webseite", "ohne_webseite"])
def test_erste_runde_nicht_gestartet_eigenes_kennwort(c, d, n, monkeypatch, webseite, code, satz):
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": EIN, "name": "Beispiel Blumenladen"}])
    n["antwort"] = _antwort(uebergabe="fehler")
    r = _neu(c, {"webseite": webseite}, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and r.headers["location"] == _ort(code)
    assert "beispiel" not in r.headers["location"]
    a = _abschnitt(c.get(r.headers["location"].split("#")[0], headers=H).text)
    assert satz in a and "Starte das Lesen später" not in a and "Übergabe" not in a
    if not webseite:
        assert "Webseite" not in a.split('class="erfolg"', 1)[1].split("</p>", 1)[0]


def test_nicht_gestartet_englisch_und_nur_feste_kennworte(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=nicht_gestartet_web", headers=H).text)
    assert ("The documents are saved. The assistant&#x27;s first round did not start just now. Write to it in the "
            "setup chat once it is free, mention the website there, and hand it the still unread documents with "
            "“Read all unread documents”.") in a
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=nicht_gestartet", headers=H).text)
    assert ("Write to it in the setup chat once it is free, and hand it the still unread documents with “Read all "
            "unread documents”.") in a and "website" not in a.split("erfolg", 1)[1][:300]
    for fremd in ("nicht_gestartet_x", "nicht_gestartet_web ", "<b>x</b>", "m_nicht_gestartet"):
        a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma", params={"unterlagen": fremd}, headers=H).text)
        assert 'class="erfolg"' not in a and "<b>x</b>" not in a, fremd
    assert {"nicht_gestartet", "nicht_gestartet_web"} <= set(marke_unterlagen.MELDUNGEN)


def test_rueckmeldung_rest_englisch(c, d, n):
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=rest", headers=H).text)
    assert "Saved. The assistant is reading the first 5 documents now." in a and "Read all unread documents" in a


def test_ablehnung_je_datei_mit_satz_und_verweis_zur_einrichtung(c, d, n):
    """Fix-Runde 1: jede abgelehnte Datei mit IHREM Grund (Name maskiert), nur im Text der Seite."""
    n["antwort"] = _antwort(abgelegt=["u-1"], abgelehnt=[
        {"name": "<b>x</b>.exe", "grund": api_marke.UNTERLAGE_ABGELEHNT["art"]},
        {"name": "leer.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]},
        {"name": "auch-leer.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {}, [("datei", "gut.pdf", PDF), ("datei", "<b>x</b>.exe", b"MZ"), ("datei", "leer.pdf", b""),
                     ("datei", "auch-leer.pdf", b"")])
    assert r.status_code == 422 and "location" not in r.headers
    assert "3 von 4 Dateien wurden nicht abgelegt:" in r.text
    assert "„&lt;b&gt;x&lt;/b&gt;.exe“ – Diese Art von Datei geht nicht." in r.text and "<b>x</b>" not in r.text
    assert "„leer.pdf“ – Die Datei ist leer." in r.text and "„auch-leer.pdf“ – Die Datei ist leer." in r.text
    assert "Die übrigen sind abgelegt, der Assistent liest sie jetzt." in r.text
    assert "Die neue Marke ist trotzdem angelegt und in Einrichtung." in r.text
    assert f'<a href="{SEITE}?einrichtung={EIN}#unterlagen">Zur Einrichtung</a>' in r.text


def test_ablehnung_je_datei_einzahl(c, d, n):
    n["antwort"] = _antwort(abgelegt=["u-1"], abgelehnt=[
        {"name": "b.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {}, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert "1 von 2 Dateien wurde nicht abgelegt: „b.pdf“ – Die Datei ist leer." in r.text


@pytest.mark.parametrize("webseite, satz", [
    ("https://beispiel-blumen.example",
     "Schreib ihm in der Einrichtung im Chat, sobald er frei ist, und nenne ihm dort die Webseite."),
    ("", "Schreib ihm in der Einrichtung im Chat, sobald er frei ist.")], ids=["mit_webseite", "ohne_webseite"])
def test_alle_abgelehnt_und_erste_runde_gestoert(c, d, n, webseite, satz):
    n["antwort"] = _antwort(abgelegt=[], uebergabe="fehler", abgelehnt=[
        {"name": "a.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]},
        {"name": "b.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {"webseite": webseite}, [("datei", "a.pdf", b""), ("datei", "b.pdf", b"")])
    assert r.status_code == 422
    assert "2 von 2 Dateien wurden nicht abgelegt:" in r.text and r.text.count("Die Datei ist leer.") == 2
    assert "Die erste Runde des Assistenten hat gerade nicht angefangen. " + satz in r.text
    assert "Die übrigen" not in r.text and "Die Unterlagen sind abgelegt" not in r.text
    assert ("nenne ihm dort die Webseite" in r.text) == bool(webseite)
    assert "Die neue Marke ist trotzdem angelegt" in r.text and f"einrichtung={EIN}#unterlagen" in r.text


def test_alle_abgelehnt_assistent_beschaeftigt_kein_satz_zur_startrunde(c, d, n):
    """uebergabe "spaeter" ohne abgelegte Unterlage: fortgesetzte Einrichtung, deren Startrunde es schon gibt."""
    n["antwort"] = _antwort(abgelegt=[], uebergabe="spaeter", abgelehnt=[
        {"name": "a.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {}, [("datei", "a.pdf", b"")])
    assert r.status_code == 422 and "erste Runde" not in r.text and "Die neue Marke ist trotzdem angelegt" in r.text


@pytest.mark.parametrize("webseite, uebergabe, satz, nicht", [
    ("https://beispiel-blumen.example", "spaeter", "Die übrigen sind abgelegt. Der Assistent konnte das Lesen "
                                                   "gerade nicht anfangen, meist weil er gerade arbeitet. Starte das "
                                                   "Lesen später mit dem Knopf über der Liste der Unterlagen.",
     "erste Runde"),
    ("https://beispiel-blumen.example", "fehler", "Die übrigen sind abgelegt. Die erste Runde des Assistenten hat "
                                                  "gerade nicht angefangen. Schreib ihm in der Einrichtung im Chat, "
                                                  "sobald er frei ist, nenne ihm dort die Webseite und gib ihm die "
                                                  "noch ungelesenen Unterlagen mit „Alle ungelesenen lesen lassen“.",
     "Starte das Lesen später"),
    ("", "fehler", "Die übrigen sind abgelegt. Die erste Runde des Assistenten hat gerade nicht angefangen. Schreib "
                   "ihm in der Einrichtung im Chat, sobald er frei ist, und gib ihm die noch ungelesenen Unterlagen "
                   "mit „Alle ungelesenen lesen lassen“.", "Webseite"),
], ids=["spaeter", "fehler_mit_webseite", "fehler_ohne_webseite"])
def test_ablehnung_und_uebergabe_gescheitert(c, d, n, webseite, uebergabe, satz, nicht):
    n["antwort"] = _antwort(abgelegt=["u-1"], uebergabe=uebergabe, abgelehnt=[
        {"name": "b.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {"webseite": webseite}, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert r.status_code == 422 and satz in r.text and nicht not in r.text


def test_ablehnung_je_datei_englisch(c, d, n):
    c.cookies.set(sprache.COOKIE, "en")
    n["antwort"] = _antwort(abgelegt=["u-1"], uebergabe="fehler", abgelehnt=[
        {"name": "b.pdf", "grund": api_marke.UNTERLAGE_ABGELEHNT["leer"]}])
    r = _neu(c, {}, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert r.status_code == 422 and "1 of 2 files was not saved: “b.pdf” – The file is empty." in r.text
    assert ("The others are saved. The assistant&#x27;s first round did not start just now. Write to it in the setup "
            "chat once it is free, mention the website there, and hand it the still unread documents with “Read all "
            "unread documents”.") in r.text
    assert "The new brand has still been created and is in setup." in r.text and ">Go to the setup</a>" in r.text
    assert "Die Datei ist leer." not in r.text


@pytest.mark.parametrize("satz", [api_marke.NEUE_MARKE_ZU_LANG, api_marke.WEBSEITE_UNGUELTIG])
def test_ablehnung_vor_dem_anlegen_zeigt_den_satz(c, d, n, satz):
    n["fehler"] = daten.DatenFehler("abgelehnt", satz)
    r = _neu(c, {}, [("datei", "a.pdf", PDF)])
    assert r.status_code == 422 and satz in r.text and "location" not in r.headers
    c.cookies.set(sprache.COOKIE, "en")
    r = _neu(c, {}, [("datei", "a.pdf", PDF)])
    en = marke_unterlagen.TEXTE["en"][marke_unterlagen._api_saetze()[satz]]
    assert r.status_code == 422 and en in r.text and satz not in r.text


def test_datenbank_weg_beim_anlegen_503(c, d, n):
    n["fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert _neu(c, {}, [("datei", "a.pdf", PDF)]).status_code == 503


# --- Schutz beim Lesen ------------------------------------------------------------------------------------------

def test_csrf_falsch_oder_fehlend_nichts_gerufen(c, d, n):
    assert _neu(c, {}, [("datei", "a.pdf", PDF)], csrf=False).status_code == 403
    assert _neu(c, {"csrf": "falsch"}, [("datei", "a.pdf", PDF)], csrf=False).status_code == 403
    assert n["mit"] == [] and n["neu"] == []


def test_ohne_schluessel_401(c, d, n):
    body, ct = _mehrteilig({"name": "x", "csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    assert c.post(NEU, headers={"content-type": ct}, content=body, follow_redirects=False).status_code == 401
    assert n["mit"] == []


def test_fremde_seite_vor_dem_lesen_abgelehnt(c, d, n, monkeypatch):
    gelesen = []

    async def _nie(self):
        gelesen.append(1)
        yield b""
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    r = _neu(c, {}, [("datei", "a.pdf", PDF)], kopf={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and gelesen == [] and n["mit"] == [] and n["neu"] == []


def test_zu_gross_vor_dem_lesen(c, d, n, monkeypatch):
    gelesen = []

    async def _nie(self):
        gelesen.append(1)
        yield b""
    body, ct = _mehrteilig({"name": "x", "csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    grenze = marke.neu_koerper_max()
    assert grenze >= marke_unterlagen.koerper_max() + 4 * unterlagen_ablage.TEXT_MAX
    r = c.post(NEU, headers={**H, "content-type": ct, "content-length": str(grenze + 1)}, content=body,
               follow_redirects=False)
    assert r.status_code == 413 and gelesen == [] and n["mit"] == [] and n["neu"] == []
    assert "Das ist zu viel auf einmal." in r.text and "Angelegt wurde nichts." in r.text
    for laenge in ("", "zwoelf", "-1"):
        r = c.post(NEU, headers={**H, "content-type": ct, "content-length": laenge}, content=body,
                   follow_redirects=False)
        assert r.status_code in (411, 413, 422) and gelesen == [] and n["mit"] == [], laenge


def test_koerper_laenger_als_angesagt_wird_abgebrochen(c, d, n, monkeypatch):
    monkeypatch.setattr(marke, "neu_koerper_max", lambda: 2000)
    body, ct = _mehrteilig({"name": "x", "csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF + b"x" * 3000)])
    r = c.post(NEU, headers={**H, "content-type": ct, "content-length": "500"}, content=body, follow_redirects=False)
    assert r.status_code == 413 and n["mit"] == []


def test_zerbrochen_nichts_angelegt(c, d, n):
    body, ct = _mehrteilig({"name": "x", "csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    r = c.post(NEU, headers={**H, "content-type": ct}, content=body[:-12], follow_redirects=False)
    assert r.status_code == 422 and "Das Formular kam nicht vollständig an. Angelegt wurde nichts." in r.text
    assert n["mit"] == [] and n["neu"] == []


def test_zerlegt_nicht_in_der_schleife(c, d, n, monkeypatch):
    gerufen = []

    async def _im_pool(f, *a, **k):
        gerufen.append(getattr(f, "__name__", ""))
        return f(*a, **k)
    monkeypatch.setattr(marke_unterlagen, "run_in_threadpool", _im_pool)
    monkeypatch.setattr(marke, "run_in_threadpool", _im_pool)
    assert _neu(c, {}, [("datei", "a.pdf", PDF)]).status_code == 303
    assert "teile" in gerufen and "_mit" in gerufen


def test_ohne_aktive_marke_wie_heute(c, d, n, monkeypatch):
    monkeypatch.setattr(daten, "firmen", lambda: [])
    assert _neu(c, {}, [("datei", "a.pdf", PDF)]).status_code == 422
    assert n["mit"] == []


# --- Adresse und Protokoll --------------------------------------------------------------------------------------

def test_adresse_nennt_nie_namen_titel_oder_marke(c, d, n):
    antworten = []
    for antwort in (_antwort(), _antwort(uebergabe="spaeter"), _antwort(uebergabe="fehler"),
                    _antwort(abgelegt=[f"u-{i}" for i in range(6)], gegeben=5)):
        n["antwort"] = antwort
        antworten.append(_neu(c, {"name": "Geheim Blumen", "titel": "geheim-titel", "text": "geheim-inhalt"},
                              [("datei", "geheim-a.pdf", PDF)]))
    for r in antworten:
        ort = r.headers["location"]
        assert r.status_code == 303 and ort.startswith(f"{SEITE}?einrichtung={EIN}&unterlagen=")
        assert ort.split("unterlagen=", 1)[1].split("#")[0] in marke_unterlagen.MELDUNGEN
        assert "geheim" not in ort.lower() and "Blumen" not in ort


def test_kein_name_im_protokoll(c, d, n, caplog):
    caplog.set_level(logging.DEBUG)
    n["antwort"] = _antwort(abgelegt=["u-1"], abgelehnt=[{"name": "geheim-b.pdf", "grund": "Die Datei ist leer."}])
    _neu(c, {"name": "Geheim Blumen", "titel": "geheim-t", "text": "inhalt-geheim"},
         [("datei", "geheim-a.pdf", PDF), ("datei", "geheim-b.pdf", b"")])
    n["fehler"] = daten.DatenFehler("nicht_erreichbar")
    _neu(c, {"name": "Geheim Blumen"}, [("datei", "geheim-a.pdf", PDF)])
    eigene = [r.getMessage() for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))]
    for zeile in eigene:
        for verboten in ("geheim", "Geheim", "Blumen", EIN):
            assert verboten not in zeile, zeile


# --- Einrichtungsseite: Abschnitt der Einrichtung ---------------------------------------------------------------

def test_einrichtungsseite_zeigt_den_abschnitt_der_einrichtung(c, d):
    r = c.get(f"{SEITE}?einrichtung=gamma", headers=H)
    assert r.status_code == 200 and d["liste"] == ["gamma"]
    a = _abschnitt(r.text)
    assert "<h2>Unterlagen</h2>" in a and "Leitfaden Muster.pdf" in a
    assert "Was hier liegt, liest der Assistent während der Einrichtung." in a
    # seit 10.12. dazu je Unterlage die Kaestchen und der Block "Stilprofil" mit zwei Formularen (7 + 2 + 2)
    assert a.count('<input type="hidden" name="einrichtung" value="gamma">') == a.count("<form") == 11
    assert a.count('name="csrf"') == 11 and 'name="firma"' not in a
    # unter dem Kopf mit Fortschritt und Knoepfen
    assert r.text.index('class="karte einrichtung"') < r.text.index('id="unterlagen"')
    assert r.text.index("einrichtung/abbrechen") < r.text.index('id="unterlagen"')


def test_seite_der_aktiven_marke_unveraendert(c, d):
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "während der Einrichtung" not in a and 'name="einrichtung"' not in a
    assert a.count('<input type="hidden" name="firma" value="alpha">') == 11     # 7 + Kaestchen + Stilprofil (10.12.)


def test_einrichtungsseite_meldung(c, d):
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=spaeter", headers=H).text)
    assert "Abgelegt. Der Assistent konnte das Lesen gerade nicht anfangen" in a


def test_einrichtungsseite_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma", headers=H).text)
    assert "The assistant reads what is stored here during setup." in a


def _ein_post(c, pfad, felder, ein="gamma"):
    return _post(c, pfad, {"einrichtung": ein, **felder}, firma=None)


def _ein_hochladen(c, dateien, ein="gamma", firma=None):
    f = {"einrichtung": ein, "csrf": huelle.csrf_marke()} | ({"firma": firma} if firma is not None else {})
    body, ct = _mehrteilig(f, dateien)
    return c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct}, content=body, follow_redirects=False)


def test_vier_handler_mit_laufender_einrichtung(c, d):
    r = _ein_hochladen(c, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and r.headers["location"] == _ort("abgelegt", "gamma")
    assert d["abgelegt"][-1][0] == "gamma" and d["lesen"][-1] == ("gamma", ["id-1"], marke.VON)
    r = _ein_post(c, f"{WEG}/text", {"titel": "Leitbild", "text": "x"})
    assert r.status_code == 303 and r.headers["location"] == _ort("abgelegt", "gamma")
    assert d["abgelegt"][-1][:2] == ("gamma", "Leitbild.txt") and d["lesen"][-1][0] == "gamma"
    r = _ein_post(c, f"{WEG}/entfernen", {"id": U_TXT})
    assert r.status_code == 303 and r.headers["location"] == _ort("entfernt", "gamma")
    assert d["entfernt"] == [("gamma", U_TXT, marke.VON)]
    r = _ein_post(c, f"{WEG}/lesen", {"id": U_PDF})
    assert r.status_code == 303 and r.headers["location"] == _ort("gelesen", "gamma")
    assert d["lesen"][-1] == ("gamma", [U_PDF], marke.VON)
    assert set(d["liste"]) == {"gamma"}


@pytest.mark.parametrize("ein", ["weg", "", "alpha"], ids=["abgebrochen_oder_unbekannt", "leer", "aktive_marke"])
def test_vier_handler_ohne_laufende_einrichtung_abgelehnt(c, d, ein):
    antworten = [_ein_hochladen(c, [("datei", "a.pdf", PDF)], ein=ein),
                 _ein_post(c, f"{WEG}/text", {"text": "x"}, ein=ein),
                 _ein_post(c, f"{WEG}/entfernen", {"id": U_TXT}, ein=ein),
                 _ein_post(c, f"{WEG}/lesen", {"id": U_PDF}, ein=ein)]
    for r in antworten:
        assert r.status_code == 422 and "Diese Einrichtung läuft nicht mehr." in r.text
    assert d["abgelegt"] == [] and d["lesen"] == [] and d["entfernt"] == [] and d["liste"] == []


def test_vier_handler_mit_marke_und_einrichtung_zugleich_abgelehnt(c, d):
    antworten = [_ein_hochladen(c, [("datei", "a.pdf", PDF)], firma="alpha"),
                 _post(c, f"{WEG}/text", {"einrichtung": "gamma", "text": "x"}),
                 _post(c, f"{WEG}/entfernen", {"einrichtung": "gamma", "id": U_TXT}),
                 _post(c, f"{WEG}/lesen", {"einrichtung": "gamma", "id": U_PDF})]
    for r in antworten:
        assert r.status_code == 422 and "Das Formular passt nicht zu dieser Seite." in r.text
    assert d["abgelegt"] == [] and d["lesen"] == [] and d["entfernt"] == [] and d["liste"] == []


def test_ablehnung_in_der_einrichtung_fuehrt_zurueck_dorthin(c, d):
    r = _ein_post(c, f"{WEG}/entfernen", {"id": "gibt-es-nicht"})
    assert r.status_code == 422 and f'href="{SEITE}?einrichtung=gamma#unterlagen"' in r.text
    d["ablege_fehler"]["b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    r = _ein_hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert r.status_code == 422 and f'href="{SEITE}?einrichtung=gamma#unterlagen"' in r.text
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _ein_hochladen(c, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and r.headers["location"] == _ort("spaeter", "gamma")


def test_einrichtungen_nicht_lesbar_nichts_geschrieben(c, d, monkeypatch):
    def _weg():
        raise daten.DatenFehler("nicht_erreichbar")
    monkeypatch.setattr(daten, "einrichtungen", _weg)
    assert _ein_post(c, f"{WEG}/text", {"text": "x"}).status_code == 503
    assert _ein_hochladen(c, [("datei", "a.pdf", PDF)]).status_code == 503
    assert d["abgelegt"] == []


def test_texte_beider_sprachen_gleich():
    for texte in (marke.TEXTE, marke_unterlagen.TEXTE):
        assert set(texte["de"]) == set(texte["en"])
