"""Marketing-Oberflaeche, Marke: Abschnitt "Unterlagen" (Markenseite Stufe 2, 09.12.2026) mit Liste, Hochladen,
Text einfuegen, Noch einmal lesen und Entfernen. Ohne Datenbank, ohne Platte und ohne Modell: daten.* sind
Attrappen, alle Marken, Dateien und Inhalte sind erfunden.

WELCHE KAPUTTE FASSUNG FAENGT DAS?
-------------------------------------------------------------------------
Ein Abschnitt auf der Einrichtungsseite oder in "Alle Marken"; ein Lesefehler, der die ganze Markenseite umwirft;
Anzeigenamen unmaskiert im HTML; ein Hochladen ohne CSRF, ohne Grenze (Koerper ganz gelesen, bevor die Groesse
geprueft ist) oder mit mehr als 5 Dateien; ein Zerleger, der Bytes veraendert (\\r\\n--, NUL, 0x85), eine
unvollstaendige Sendung annimmt oder Zeilenenden nur mit LF schluckt; je Datei ein eigener Lauf des Assistenten
statt EINES; eine abgelehnte Datei, die die anderen mitreisst; ein beschaeftigter Assistent, der das Abgelegte
verwirft; Dateinamen in der Adresse oder im Protokoll; Entfernen oder Lesen fremder Kennungen; deutsche Reste auf
der englischen Seite.
"""
from __future__ import annotations

import inspect
import logging
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from spaces.marketing.api import oberflaeche, unterlagen_ablage
from spaces.marketing.api.oberflaeche import daten, huelle, marke, marke_unterlagen, sprache, stil_daten

ECHT = {n: getattr(daten, n, None) for n in ("marke_unterlagen", "unterlage_ablegen", "unterlage_entfernen",
                                              "unterlagen_lesen")}      # vor jeder Attrappe gemerkt
ECHT_STIL = {n: getattr(stil_daten, n) for n in ("stil", "unterlage_zwecke", "stil_aktiv", "stil_neu")}
KEY = "test-ui-schluessel-unterlagen"
H = {"Authorization": f"Bearer {KEY}"}
SEITE = "/oberflaeche/marke"
WEG = f"{SEITE}/unterlagen"
FIRMEN = [{"id": "alpha", "name": "Beispiel Blumenladen", "aktiv": True},
          {"id": "beta", "name": "Muster Werkstatt", "aktiv": True}]
GRENZEN = {"groesse": 10485760, "text": 200000, "je_marke": 50, "je_lauf": 5}
U_PDF = "11111111-1111-4111-8111-111111111111"
U_TXT = "22222222-2222-4222-8222-222222222222"
U_NEU = "33333333-3333-4333-8333-333333333333"


def unterlagen() -> list[dict]:
    return [
        {"id": U_PDF, "anzeigename": "Leitfaden Muster.pdf", "art": "pdf", "groesse": 1536000,
         "angelegt_am": "2026-12-08 10:00:00+00", "angelegt_von": marke.VON, "gegeben_am": None},
        {"id": U_TXT, "anzeigename": "Notizen Probe.txt", "art": "text", "groesse": 2048,
         "angelegt_am": "2026-12-07 09:00:00+00", "angelegt_von": marke.VON,
         "gegeben_am": "2026-12-08 11:00:00+00"},
    ]


@pytest.fixture
def d(monkeypatch):
    monkeypatch.setenv(huelle.SCHLUESSEL_ENV, KEY)
    monkeypatch.setattr(daten, "firmen", lambda: FIRMEN)
    monkeypatch.setattr(daten, "marke", lambda m: {"name": "Beispiel Blumenladen"})
    monkeypatch.setattr(daten, "einrichtungen", lambda: [{"id": "gamma", "name": "Probe Bäckerei"}])
    g = {"unterlagen": unterlagen(), "eingerichtet": True, "liste_fehler": None, "liste": [],
         "abgelegt": [], "ablege_fehler": {}, "lesen": [], "lese_fehler": None,
         "entfernt": [], "entferne_fehler": None}

    def _liste(m):
        g["liste"].append(m)
        if g["liste_fehler"] is not None:
            raise g["liste_fehler"]
        return {"eingerichtet": g["eingerichtet"], "unterlagen": [dict(u) for u in g["unterlagen"]],
                "grenzen": dict(GRENZEN)}

    def _ablegen(m, name, roh, von):
        g["abgelegt"].append((m, name, roh, von))
        if name in g["ablege_fehler"]:
            raise g["ablege_fehler"][name]
        return {"id": f"id-{len(g['abgelegt'])}", "anzeigename": name, "art": "pdf", "neu": True}

    def _lesen(m, ids, von):
        g["lesen"].append((m, list(ids), von))
        if g["lese_fehler"] is not None:
            raise g["lese_fehler"]
        return "auftrag-1"

    def _entfernen(m, uid, von):
        g["entfernt"].append((m, uid, von))
        if g["entferne_fehler"] is not None:
            raise g["entferne_fehler"]

    monkeypatch.setattr(daten, "marke_unterlagen", _liste)
    monkeypatch.setattr(daten, "unterlage_ablegen", _ablegen)
    monkeypatch.setattr(daten, "unterlagen_lesen", _lesen)
    monkeypatch.setattr(daten, "unterlage_entfernen", _entfernen)
    # Kaestchen und Stilprofil (Plan Unterlagen als Stilvorlage, 10.12.)
    g.update({"stil": {"kurz": None, "aktiv": True, "veraltet": []}, "stil_fehler": None, "stil_gelesen": [],
              "zwecke": [], "zwecke_fehler": None, "aktiv": [], "aktiv_fehler": None,
              "neu": [], "neu_fehler": None})

    def _stil(m):
        g["stil_gelesen"].append(m)
        if g["stil_fehler"] is not None:
            raise g["stil_fehler"]
        return g["stil"]

    def _zwecke(m, uid, zwecke, von):
        g["zwecke"].append((m, uid, list(zwecke), von))
        if g["zwecke_fehler"] is not None:
            raise g["zwecke_fehler"]

    def _aktiv(m, aktiv, von):
        g["aktiv"].append((m, aktiv, von))
        if g["aktiv_fehler"] is not None:
            raise g["aktiv_fehler"]

    def _neu(m, von):
        g["neu"].append((m, von))
        if g["neu_fehler"] is not None:
            raise g["neu_fehler"]
        return "auftrag-stil"

    monkeypatch.setattr(stil_daten, "stil", _stil)
    monkeypatch.setattr(stil_daten, "unterlage_zwecke", _zwecke)
    monkeypatch.setattr(stil_daten, "stil_aktiv", _aktiv)
    monkeypatch.setattr(stil_daten, "stil_neu", _neu)
    return g


@pytest.fixture
def c():
    app = FastAPI()
    app.include_router(oberflaeche.router)
    return TestClient(app)


def _post(c, pfad, felder, csrf=True, firma="alpha"):
    """firma: die Marke, fuer die die Seite gezeigt wurde (verstecktes Feld); None laesst das Feld weg."""
    if firma is not None:
        felder = {"firma": firma, **felder}
    if csrf:
        felder = {**felder, "csrf": huelle.csrf_marke()}
    return c.post(pfad, headers=H, data=felder, follow_redirects=False)


GRENZE = "----TestGrenze7MA4YWxkTrZu0gW"


def _mehrteilig(felder: dict, dateien: list[tuple[str, str, bytes]], grenze: str = GRENZE) -> tuple[bytes, str]:
    """Mehrteiliger Koerper wie ein Browser ihn sendet: dateien sind (Feldname, Dateiname, Inhalt); der Dateiname
    geht roh als UTF-8, ein " als %22 (wie Chrome und Firefox)."""
    teile = []
    for n, w in felder.items():
        teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n'.encode() + w.encode()
                     + b"\r\n")
    for feld, name, inhalt in dateien:
        kopf = (f'--{grenze}\r\nContent-Disposition: form-data; name="{feld}"; '
                f'filename="{name.replace(chr(34), "%22")}"\r\nContent-Type: application/octet-stream\r\n\r\n')
        teile.append(kopf.encode("utf-8") + inhalt + b"\r\n")
    teile.append(f"--{grenze}--\r\n".encode())
    return b"".join(teile), f"multipart/form-data; boundary={grenze}"


def _hochladen(c, dateien, csrf=True, felder=None, kopf=None, firma="alpha"):
    f = ({"firma": firma} if firma is not None else {}) | dict(felder or {})
    if csrf:
        f["csrf"] = huelle.csrf_marke()
    body, ct = _mehrteilig(f, dateien)
    return c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct, **(kopf or {})}, content=body,
                  follow_redirects=False)


def _abschnitt(text: str) -> str:
    return text.split('id="unterlagen"', 1)[1].split("</section>", 1)[0]


PDF = b"%PDF-1.4\n%erfunden\n"


# --- Abschnitt auf der Seite ------------------------------------------------------------------------------------

def test_abschnitt_zeigt_liste_und_grenzen(c, d):
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and d["liste"] == ["alpha"]
    a = _abschnitt(r.text)
    assert "<h2>Unterlagen</h2>" in a
    # Grenzen aus der Antwort der API, in Worten
    assert "höchstens 5 Unterlagen" in a and "20.000 Zeichen" in a and "10 MB" in a and "50 Unterlagen" in a
    assert "PDF, Word (.docx), Folien (.pptx), Text und Bilder" in a
    # Liste: Name, Art in Worten, Groesse, wann, gelesen oder nicht
    assert "Leitfaden Muster.pdf" in a and "Notizen Probe.txt" in a
    assert "PDF · 1,5 MB · abgelegt am 08.12.2026 · noch nicht gelesen" in a
    assert "Text · 2,0 KB · abgelegt am 07.12.2026 · dem Assistenten gegeben am 08.12.2026" in a
    # je Zeile leise "Noch einmal lesen" und "Entfernen", oben "Alle ungelesenen lesen lassen"
    assert a.count(f'action="{WEG}/lesen"') == 3 and a.count(f'action="{WEG}/entfernen"') == 2
    assert a.count('<button type="submit" class="leise">Noch einmal lesen</button>') == 2
    assert a.count('<button type="submit" class="leise">Entfernen</button>') == 2
    assert 'name="id" value="ungelesen"' in a and "Alle ungelesenen lesen lassen" in a
    assert a.index("Alle ungelesenen lesen lassen") < a.index("Leitfaden Muster.pdf")
    # Formulare: Hochladen mehrteilig mit mehreren Dateien, Text einfuegen; jedes mit CSRF
    assert (f'action="{WEG}/hochladen" enctype="multipart/form-data"') in a
    assert ('<input type="file" name="datei" multiple accept=".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg"'
            in a)
    assert "Dateien lassen sich auch auf das Feld ziehen." in a
    assert f'action="{WEG}/text"' in a and '<textarea name="text"' in a and 'name="titel"' in a
    assert a.count('name="csrf"') == a.count("<form")
    # jedes Formular nennt die Marke, fuer die die Seite gebaut wurde (Fix-Runde 1); seit 10.12. dazu je Unterlage
    # die Kaestchen und im Block "Stilprofil" Schalter und "Stilprofil neu erstellen" (7 + 2 + 2)
    assert a.count('<input type="hidden" name="firma" value="alpha">') == a.count("<form") == 11


def test_abschnitt_ohne_ungelesene_kein_alle_knopf(c, d):
    d["unterlagen"] = [unterlagen()[1]]
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Alle ungelesenen lesen lassen" not in a and 'value="ungelesen"' not in a


def test_abschnitt_mehr_als_fuenf_ungelesen_sagt_es(c, d):
    d["unterlagen"] = [{**unterlagen()[0], "id": f"{n:08d}-1111-4111-8111-111111111111"} for n in range(7)]
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "7 Unterlagen sind noch ungelesen" in a and "die übrigen folgen mit dem nächsten Klick" in a


def test_abschnitt_escaped_anzeigename(c, d):
    d["unterlagen"][0]["anzeigename"] = "<b>x</b>.pdf"
    d["unterlagen"][0]["id"] = 'a"><b>y</b>'
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert "<b>x</b>" not in a and "&lt;b&gt;x&lt;/b&gt;.pdf" in a
    assert "<b>y</b>" not in a and 'value="a&quot;&gt;&lt;b&gt;y&lt;/b&gt;"' in a


def test_ablage_nicht_eingerichtet_ein_satz(c, d):
    d["eingerichtet"] = False
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert r.status_code == 200 and "<form" not in a
    assert "Die Ablage für Unterlagen ist auf dem Server noch nicht eingerichtet." in a


def test_liste_nicht_lesbar_seite_bleibt(c, d):
    d["liste_fehler"] = daten.DatenFehler("nicht_erreichbar")
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200 and 'class="markenblatt"' in r.text and r.text.count('class="gruppe"') == 4
    a = _abschnitt(r.text)
    assert "Die Unterlagen sind gerade nicht lesbar." in a and "<form" not in a


def test_leere_liste_freundlicher_satz(c, d):
    d["unterlagen"] = []
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Noch keine Unterlagen." in a and f'action="{WEG}/hochladen"' in a


def test_nicht_auf_einrichtung_und_liste(c, d):
    """Seit Stufe 3 (Task 3) auf der Einrichtungsseite mit den Unterlagen der Einrichtung; in der Liste weiter nie."""
    r = c.get(f"{SEITE}?ansicht=alle", headers=H)
    assert r.status_code == 200 and 'id="unterlagen"' not in r.text
    assert d["liste"] == []
    r = c.get(f"{SEITE}?einrichtung=gamma", headers=H)
    assert r.status_code == 200 and 'id="unterlagen"' in r.text
    assert d["liste"] == ["gamma"]


@pytest.mark.parametrize("code, satz", [
    ("abgelegt", "Abgelegt. Der Assistent liest die Unterlagen jetzt"),
    ("spaeter", "Abgelegt. Der Assistent konnte das Lesen gerade nicht anfangen, meist weil er gerade arbeitet. "
                "Starte das Lesen später mit „Alle ungelesenen lesen lassen“."),
    ("uebergabe", "Abgelegt. Die Übergabe an den Assistenten hat gerade nicht geklappt. Starte das Lesen später "
                  "mit „Alle ungelesenen lesen lassen“."),
    ("gelesen", "Der Assistent liest die Unterlagen jetzt."),
    ("entfernt", "Die Unterlage ist entfernt."),
])
def test_meldung_nach_weiterleitung(c, d, code, satz):
    a = _abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
    assert satz in a


def test_unbekannte_meldung_zeigt_nichts(c, d):
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=<b>x</b>", headers=H).text)
    assert "<b>x</b>" not in a and 'class="erfolg"' not in a


# --- Hochladen --------------------------------------------------------------------------------------------------

def test_hochladen_zwei_dateien_ein_lauf(c, d):
    r = _hochladen(c, [("datei", "Leitfaden.pdf", PDF), ("datei", "Notiz.txt", "Hallo Welt".encode())])
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=abgelegt#unterlagen"
    assert [(m, n, roh, v) for m, n, roh, v in d["abgelegt"]] == [
        ("alpha", "Leitfaden.pdf", PDF, marke.VON), ("alpha", "Notiz.txt", b"Hallo Welt", marke.VON)]
    assert d["lesen"] == [("alpha", ["id-1", "id-2"], marke.VON)]


def test_hochladen_leeres_dateifeld_wird_uebersprungen(c, d):
    r = _hochladen(c, [("datei", "", b"")])
    assert r.status_code == 422 and d["abgelegt"] == [] and d["lesen"] == []
    assert "mindestens eine Datei" in r.text
    r = _hochladen(c, [("datei", "", b""), ("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and [x[1] for x in d["abgelegt"]] == ["a.pdf"]


def test_hochladen_ohne_csrf_403_nichts_abgelegt(c, d):
    r = _hochladen(c, [("datei", "Leitfaden.pdf", PDF)], csrf=False)
    assert r.status_code == 403 and d["abgelegt"] == [] and d["lesen"] == []
    r = _hochladen(c, [("datei", "Leitfaden.pdf", PDF)], felder={"csrf": "falsch"}, csrf=False)
    assert r.status_code == 403 and d["abgelegt"] == []
    r = _hochladen(c, [("datei", "Leitfaden.pdf", PDF)], kopf={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and d["abgelegt"] == []


def test_hochladen_ohne_schluessel_401(c, d):
    body, ct = _mehrteilig({"csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    r = c.post(f"{WEG}/hochladen", headers={"content-type": ct}, content=body, follow_redirects=False)
    assert r.status_code == 401 and d["abgelegt"] == []


def test_hochladen_zu_gross_nichts_gelesen(c, d, monkeypatch):
    grenze = 5 * unterlagen_ablage.GROESSE_MAX + 64 * 1024
    assert marke_unterlagen.koerper_max() == grenze
    gelesen = []

    async def _nie(self):          # der Koerper darf gar nicht erst gelesen werden
        gelesen.append(1)
        yield b""
    body, ct = _mehrteilig({"csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct, "content-length": str(grenze + 1)},
               content=body, follow_redirects=False)
    assert r.status_code == 413 and gelesen == [] and d["abgelegt"] == [] and d["lesen"] == []
    # vor dem Zerlegen weiss die Seite nicht, woher die Anfrage kam: neutral zur Liste aller Marken (Fix-Runde 1)
    assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in r.text
    assert "#unterlagen" not in r.text and "Abgelegt wurde nichts." in r.text
    for laenge in ("", "zwoelf", "-1", "1e9", "+12"):
        r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct, "content-length": laenge},
                   content=body, follow_redirects=False)
        assert r.status_code in (411, 413, 422) and gelesen == [] and d["abgelegt"] == [], laenge


def test_hochladen_koerper_laenger_als_angesagt_wird_abgebrochen(c, d, monkeypatch):
    monkeypatch.setattr(marke_unterlagen, "koerper_max", lambda: 2000)
    body, ct = _mehrteilig({"csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF + b"x" * 3000)])
    r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct, "content-length": "500"}, content=body,
               follow_redirects=False)
    assert r.status_code == 413 and d["abgelegt"] == []
    r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct}, content=body, follow_redirects=False)
    assert r.status_code == 413 and d["abgelegt"] == []


def test_hochladen_sechs_dateien_abgelehnt(c, d):
    r = _hochladen(c, [("datei", f"teil{n}.pdf", PDF) for n in range(6)])
    assert r.status_code == 422 and d["abgelegt"] == [] and d["lesen"] == []
    assert "Höchstens 5 Dateien auf einmal" in r.text and 'href="/oberflaeche/marke#unterlagen"' in r.text


def test_hochladen_binaer_bleibt_gleich(c, d):
    roh = PDF + b"\r\n--" + GRENZE[:-1].encode() + b"\r\n--x\x00\x85\r\n\r\n\n\r" + bytes(range(256)) + b"\r\n"
    r = _hochladen(c, [("datei", "a.pdf", roh), ("datei", "b.pdf", PDF + b"\x00\x85")])
    assert r.status_code == 303
    assert [x[2] for x in d["abgelegt"]] == [roh, PDF + b"\x00\x85"]


def test_hochladen_dateiname_mit_pfad_und_umlauten(c, d):
    r = _hochladen(c, [("datei", "C:\\x\\Prüf \"Größe\" ä.pdf", PDF)])
    assert r.status_code == 303
    assert d["abgelegt"][0][1] == 'C:\\x\\Prüf "Größe" ä.pdf'


def test_hochladen_eine_abgelehnt_rest_abgelegt(c, d):
    d["ablege_fehler"]["kaputt.pdf"] = daten.DatenFehler(
        "abgelehnt", "Der Inhalt passt nicht zur Art der Datei, oder die Datei ist beschädigt.")
    r = _hochladen(c, [("datei", "gut.pdf", PDF), ("datei", "kaputt.pdf", b"nein"), ("datei", "auch.pdf", PDF)])
    assert r.status_code == 422
    assert [x[1] for x in d["abgelegt"]] == ["gut.pdf", "kaputt.pdf", "auch.pdf"]
    assert d["lesen"] == [("alpha", ["id-1", "id-3"], marke.VON)]
    assert "1 von 3 Dateien wurde nicht abgelegt" in r.text and "oder die Datei ist beschädigt." in r.text
    assert "Die übrigen sind abgelegt, der Assistent liest sie jetzt." in r.text
    assert "kaputt.pdf" not in r.text and 'href="/oberflaeche/marke#unterlagen"' in r.text


def test_hochladen_alle_abgelehnt_kein_lauf(c, d):
    d["ablege_fehler"]["a.exe"] = daten.DatenFehler("abgelehnt", "Diese Art von Datei geht nicht.")
    r = _hochladen(c, [("datei", "a.exe", b"MZ")])
    assert r.status_code == 422 and d["lesen"] == [] and "Abgelegt wurde nichts." in r.text
    assert "Diese Art von Datei geht nicht." in r.text


def test_hochladen_andere_stoerung_haelt_an(c, d):
    d["ablege_fehler"]["a.pdf"] = daten.DatenFehler("nicht_erreichbar")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", PDF)])
    assert r.status_code == 503 and [x[1] for x in d["abgelegt"]] == ["a.pdf"] and d["lesen"] == []


def test_hochladen_assistent_beschaeftigt_bleibt_abgelegt(c, d):
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _hochladen(c, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=spaeter#unterlagen"
    assert len(d["abgelegt"]) == 1 and len(d["lesen"]) == 1
    d["ablege_fehler"]["b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert r.status_code == 422 and "Die übrigen sind abgelegt" in r.text and "meist weil er gerade arbeitet" in r.text
    assert "Der Assistent arbeitet gerade" not in r.text           # nie der Satz der Datenbank nach dem Ablegen


def test_hochladen_schon_vorhanden_wird_trotzdem_gelesen(c, d, monkeypatch):
    monkeypatch.setattr(daten, "unterlage_ablegen", lambda m, n, roh, v: d["abgelegt"].append(n) or
                        {"id": U_PDF, "anzeigename": n, "art": "pdf", "neu": False})
    r = _hochladen(c, [("datei", "a.pdf", PDF)])
    assert r.status_code == 303 and d["lesen"] == [("alpha", [U_PDF], marke.VON)]


def test_hochladen_zerbrochen_nichts_abgelegt(c, d):
    body, ct = _mehrteilig({"csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    for kaputt, art in ((body[:-12], ct), (body.replace(b"\r\n", b"\n"), ct), (body, "multipart/form-data"),
                        (body, "application/x-www-form-urlencoded")):
        r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": art}, content=kaputt, follow_redirects=False)
        assert r.status_code == 422 and d["abgelegt"] == []           # zerlegt wird vor der CSRF-Pruefung
        assert "Das Hochladen kam nicht vollständig an." in r.text
        assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in r.text


def test_vor_dem_zerlegen_abgelehnt_aus_der_einrichtung_neutral_zurueck(c, d, monkeypatch):
    """Fix-Runde 1: zu gross, zerbrochen oder zu langer Text aus der Einrichtung - der Verweis fuehrt nicht zur
    aktiven Marke, sondern neutral zur Liste aller Marken; das ungelesene Feld einrichtung zaehlt nicht."""
    body, ct = _mehrteilig({"einrichtung": "gamma", "csrf": huelle.csrf_marke()}, [("datei", "a.pdf", PDF)])
    echt = marke_unterlagen.koerper_max
    monkeypatch.setattr(marke_unterlagen, "koerper_max", lambda: 50)
    antworten = [c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct}, content=body, follow_redirects=False)]
    monkeypatch.setattr(marke_unterlagen, "koerper_max", echt)
    antworten.append(c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct}, content=body[:-12],
                            follow_redirects=False))
    antworten.append(c.post(f"{WEG}/text", headers={**H, "content-type": "application/x-www-form-urlencoded",
                                                    "content-length": "zwoelf"},
                            content=b"einrichtung=gamma&text=x", follow_redirects=False))
    assert [r.status_code for r in antworten] == [413, 422, 422]
    for r in antworten:
        assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in r.text
        assert 'href="/oberflaeche/marke#unterlagen"' not in r.text and "gamma" not in r.text
    assert d["abgelegt"] == [] and d["liste"] == []
    c.cookies.set(sprache.COOKIE, "en")
    r = c.post(f"{WEG}/hochladen", headers={**H, "content-type": ct}, content=body[:-12], follow_redirects=False)
    assert '<a href="/oberflaeche/marke?ansicht=alle">Back to all brands</a>' in r.text


def test_hochladen_ohne_firma(c, d, monkeypatch):
    monkeypatch.setattr(daten, "firmen", lambda: [])
    r = _hochladen(c, [("datei", "a.pdf", PDF)])
    assert r.status_code == 422 and d["abgelegt"] == []


# --- Zerleger ---------------------------------------------------------------------------------------------------

def _roh(*teile: bytes, grenze: bytes = b"xyz", schluss: bool = True, vorspann: bytes = b"") -> bytes:
    koerper = vorspann + b"".join(b"--" + grenze + b"\r\n" + t + b"\r\n" for t in teile)
    return koerper + (b"--" + grenze + b"--\r\n" if schluss else b"")


def _feld(name: str, inhalt: bytes) -> bytes:
    return f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + inhalt


def _datei(kopf: bytes, inhalt: bytes) -> bytes:
    return b'Content-Disposition: form-data; name="datei"; ' + kopf + b"\r\nContent-Type: x/y\r\n\r\n" + inhalt


def test_teile_grenze_mit_und_ohne_anfuehrung():
    roh = _roh(_feld("csrf", b"abc"), _datei(b'filename="a b.pdf"', b"%PDF"))
    for ct in ("multipart/form-data; boundary=xyz", 'multipart/form-data; boundary="xyz"',
               "Multipart/Form-Data;boundary=xyz; charset=utf-8"):
        t = marke_unterlagen.teile(ct, roh)
        assert [(x.name, x.dateiname, x.inhalt) for x in t] == [("csrf", None, b"abc"), ("datei", "a b.pdf", b"%PDF")]
    roh = _roh(_feld("f", b"1"), grenze=b"a b'c")
    assert marke_unterlagen.teile('multipart/form-data; boundary="a b\'c"', roh)[0].inhalt == b"1"


def test_teile_vorspann_und_nachspann():
    roh = _roh(_feld("f", b"1"), vorspann=b"Vorspann ohne Bedeutung\r\n") + b"Nachspann\r\n--xyz\r\nmuell"
    assert [x.inhalt for x in marke_unterlagen.teile("multipart/form-data; boundary=xyz", roh)] == [b"1"]


@pytest.mark.parametrize("ct", ["multipart/form-data", "multipart/form-data; boundary=", 'multipart/form-data; boundary=""',
                                "multipart/form-data; boundary=" + "x" * 71, "text/plain; boundary=xyz",
                                "multipart/mixed; boundary=xyz"])
def test_teile_ohne_gueltige_grenze_abgelehnt(ct):
    with pytest.raises(marke_unterlagen.Kaputt):
        marke_unterlagen.teile(ct, _roh(_feld("f", b"1")))


@pytest.mark.parametrize("roh", [
    _roh(_feld("f", b"1")).replace(b"\r\n", b"\n"),                      # nur LF
    _roh(_feld("f", b"1"), schluss=False),                               # ohne schliessende Grenze
    b"",                                                                 # leer
    b"--xyz--\r\n",                                                      # keine Teile ist hier kein Fehler? s. unten
    _roh(b"Content-Disposition: form-data\r\n\r\n1"),                    # ohne Namen
    _roh(b'Content-Type: text/plain\r\n\r\n1'),                          # ohne Content-Disposition
    _roh(b'Content-Disposition: attachment; name="f"\r\n\r\n1'),         # nicht form-data
    _roh(b'Content-Disposition: form-data; name="f"'),                   # Kopf ohne Leerzeile
    _roh(b'Kopfzeile ohne Doppelpunkt\r\n\r\n1'),
    _roh(b'Content-Disposition: form-data; name="f"; name="g"\r\n\r\n1'),  # doppelter Parameter
    _roh(b'Content-Disposition: form-data; name="f\r\n\r\n1'),            # offene Anfuehrung
    _roh(_feld("f", b"1")).replace(b"--xyz\r\n", b"--xyz  \r\n", 1),      # Fuellzeichen nach der Grenze
    _roh(*[_feld("f", b"1")] * 41),                                      # zu viele Teile
    _roh(b"X-Lang: " + b"a" * 9000 + b'\r\nContent-Disposition: form-data; name="f"\r\n\r\n1'),  # Kopf zu gross
    _roh(_datei(b"filename*=latin-1''%E4.pdf", b"1")),                  # nur UTF-8
    _roh(_datei(b"filename*=UTF-8''%FF.pdf", b"1")),                    # kein UTF-8
    _roh(_feld("f", b"a\r\n--xyzz")),                                    # die Grenze steht im Inhalt
])
def test_teile_kaputt_abgelehnt(roh):
    if roh == b"--xyz--\r\n":
        assert marke_unterlagen.teile("multipart/form-data; boundary=xyz", roh) == []
        return
    with pytest.raises(marke_unterlagen.Kaputt):
        marke_unterlagen.teile("multipart/form-data; boundary=xyz", roh)


def test_teile_bytes_unveraendert():
    inhalt = b"A\r\n--xy\r\n--xyZ\x00\x85\r\n\r\n--\r\nX--xyz" + bytes(range(256))   # --xyz ohne CRLF davor
    t = marke_unterlagen.teile("multipart/form-data; boundary=xyz",
                               _roh(_datei(b'filename="a.pdf"', inhalt), _datei(b'filename="leer.pdf"', b"")))
    assert [(x.dateiname, x.inhalt) for x in t] == [("a.pdf", inhalt), ("leer.pdf", b"")]


def test_teile_dateinamen():
    ct = "multipart/form-data; boundary=xyz"
    faelle = [
        (b'filename="Sag %22Hallo%22.pdf"', 'Sag "Hallo".pdf'),
        ('filename="Prüfung Größe.pdf"'.encode("utf-8"), "Prüfung Größe.pdf"),
        (b'filename="C:\\x\\a.pdf"', "C:\\x\\a.pdf"),
        (b"filename*=UTF-8''%C3%84rger%20a.pdf", "Ärger a.pdf"),
        (b'filename="alt.pdf"; filename*=utf-8\'\'neu%C3%A4.pdf', "neuä.pdf"),
        (b'filename="a;b.pdf"', "a;b.pdf"),
        (b'filename=""', ""),
        (b"filename=ohne.pdf", "ohne.pdf"),
    ]
    for kopf, erwartet in faelle:
        t = marke_unterlagen.teile(ct, _roh(_datei(kopf, b"1")))
        assert t[0].dateiname == erwartet, kopf


# --- Text einfuegen ---------------------------------------------------------------------------------------------

def test_text_wird_als_txt_abgelegt(c, d):
    r = _post(c, f"{WEG}/text", {"titel": "Leitbild", "text": "Wir sind ein erfundener Laden.\r\nZweite Zeile"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=abgelegt#unterlagen"
    assert d["abgelegt"] == [("alpha", "Leitbild.txt", "Wir sind ein erfundener Laden.\nZweite Zeile".encode(),
                              marke.VON)]
    assert d["lesen"] == [("alpha", ["id-1"], marke.VON)]
    _post(c, f"{WEG}/text", {"titel": "notizen.MD", "text": "ä"})
    assert d["abgelegt"][-1][1:3] == ("notizen.MD", "ä".encode())
    _post(c, f"{WEG}/text", {"titel": "a/b\\c", "text": "x"})
    assert "/" not in d["abgelegt"][-1][1] and "\\" not in d["abgelegt"][-1][1]


def test_text_ohne_titel_bekommt_datum(c, d, monkeypatch):
    _post(c, f"{WEG}/text", {"titel": "  ", "text": "Inhalt"})
    name = d["abgelegt"][-1][1]
    assert name.startswith("Eingefügter Text vom ") and name.endswith(".txt")
    assert name[len("Eingefügter Text vom "):-4] == huelle.tag("de", marke_unterlagen.heute())
    c.cookies.set(sprache.COOKIE, "en")
    _post(c, f"{WEG}/text", {"text": "Inhalt"})
    assert d["abgelegt"][-1][1].startswith("Pasted text, ")


def test_text_leer_422(c, d):
    for text in ("", "   \r\n\t "):
        r = _post(c, f"{WEG}/text", {"titel": "x", "text": text})
        assert r.status_code == 422 and 'href="/oberflaeche/marke#unterlagen"' in r.text
    assert d["abgelegt"] == [] and d["lesen"] == []


def test_text_zu_lang_422(c, d, monkeypatch):
    monkeypatch.setattr(unterlagen_ablage, "TEXT_MAX", 10)
    r = _post(c, f"{WEG}/text", {"text": "x" * 11})
    assert r.status_code == 422 and "höchstens 10 Zeichen" in r.text and d["abgelegt"] == []


def test_text_ohne_csrf_403(c, d):
    r = _post(c, f"{WEG}/text", {"text": "x"}, csrf=False)
    assert r.status_code == 403 and d["abgelegt"] == []


def test_text_abgelehnt_zeigt_grund(c, d):
    d["ablege_fehler"]["Leitbild.txt"] = daten.DatenFehler("abgelehnt", "Diese Marke hat schon 50 Unterlagen.")
    r = _post(c, f"{WEG}/text", {"titel": "Leitbild", "text": "x"})
    assert r.status_code == 422 and "Diese Marke hat schon 50 Unterlagen." in r.text and d["lesen"] == []


def test_text_assistent_beschaeftigt(c, d):
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _post(c, f"{WEG}/text", {"text": "x"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=spaeter#unterlagen"


# --- Entfernen und Lesen ----------------------------------------------------------------------------------------

def test_entfernen_nur_eigene_id(c, d):
    r = _post(c, f"{WEG}/entfernen", {"id": U_TXT})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=entfernt#unterlagen"
    assert d["entfernt"] == [("alpha", U_TXT, marke.VON)] and d["liste"] == ["alpha"]
    for fremd in (U_NEU, "", "ungelesen", "<b>x</b>"):
        r = _post(c, f"{WEG}/entfernen", {"id": fremd})
        assert r.status_code == 422 and 'href="/oberflaeche/marke#unterlagen"' in r.text
        assert "<b>x</b>" not in r.text
    assert len(d["entfernt"]) == 1


def test_entfernen_ohne_csrf_403(c, d):
    r = _post(c, f"{WEG}/entfernen", {"id": U_TXT}, csrf=False)
    assert r.status_code == 403 and d["entfernt"] == []


def test_entfernen_abgelehnt_und_gestoert(c, d):
    d["entferne_fehler"] = daten.DatenFehler("abgelehnt", "Diese Unterlage gibt es bei dieser Marke nicht (mehr).")
    r = _post(c, f"{WEG}/entfernen", {"id": U_TXT})
    assert r.status_code == 422 and "nicht (mehr)" in r.text
    d["entferne_fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert _post(c, f"{WEG}/entfernen", {"id": U_TXT}).status_code == 503


def test_lesen_nur_eigene_ids(c, d):
    r = _post(c, f"{WEG}/lesen", {"id": U_TXT})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=gelesen#unterlagen"
    assert d["lesen"] == [("alpha", [U_TXT], marke.VON)]
    for fremd in (U_NEU, "", "<b>x</b>"):
        r = _post(c, f"{WEG}/lesen", {"id": fremd})
        assert r.status_code == 422 and "<b>x</b>" not in r.text
    assert len(d["lesen"]) == 1


def test_lesen_alle_ungelesenen_hoechstens_fuenf(c, d):
    viele = [{**unterlagen()[0], "id": f"{n:08d}-1111-4111-8111-111111111111"} for n in range(7)]
    d["unterlagen"] = viele + [unterlagen()[1]]
    r = _post(c, f"{WEG}/lesen", {"id": "ungelesen"})
    assert r.status_code == 303
    assert d["lesen"] == [("alpha", [u["id"] for u in viele[:5]], marke.VON)]
    d["unterlagen"] = [unterlagen()[1]]
    r = _post(c, f"{WEG}/lesen", {"id": "ungelesen"})
    assert r.status_code == 422 and "keine ungelesenen" in r.text and len(d["lesen"]) == 1


def test_lesen_alle_ungelesenen_nach_der_grenze_der_api(c, d, monkeypatch):
    viele = [{**unterlagen()[0], "id": f"{n:08d}-1111-4111-8111-111111111111"} for n in range(7)]
    d["unterlagen"] = viele
    monkeypatch.setitem(GRENZEN, "je_lauf", 3)
    assert _post(c, f"{WEG}/lesen", {"id": "ungelesen"}).status_code == 303
    assert d["lesen"][-1][1] == [u["id"] for u in viele[:3]]
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Der Assistent liest je Lauf 3" in a


def test_lesen_assistent_beschaeftigt_sagt_es(c, d):
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _post(c, f"{WEG}/lesen", {"id": U_PDF})
    assert r.status_code == 422 and "Der Assistent arbeitet gerade" in r.text


def test_lesen_ohne_csrf_403(c, d):
    r = _post(c, f"{WEG}/lesen", {"id": U_PDF}, csrf=False)
    assert r.status_code == 403 and d["lesen"] == []


def test_entfernen_und_lesen_liste_nicht_lesbar(c, d):
    d["liste_fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert _post(c, f"{WEG}/entfernen", {"id": U_TXT}).status_code == 503
    assert _post(c, f"{WEG}/lesen", {"id": U_TXT}).status_code == 503
    assert d["entfernt"] == [] and d["lesen"] == []


def test_entfernen_und_lesen_ohne_ablage(c, d):
    d["eingerichtet"] = False
    for weg in ("entfernen", "lesen"):
        r = _post(c, f"{WEG}/{weg}", {"id": U_TXT})
        assert r.status_code == 422 and "nicht eingerichtet" in r.text
    assert d["entfernt"] == [] and d["lesen"] == []


# --- Sprache, Gestalt, Adresse, Protokoll -----------------------------------------------------------------------

def _statisch(vorlage: str) -> list[str]:
    """Die festen Stuecke einer Vorlage (zwischen Platzhaltern), die lang genug sind, um verraeterisch zu sein."""
    return [s.strip() for s in re.split(r"\{[^}]*\}", vorlage) if len(s.strip()) >= 8]


def test_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    texte = marke_unterlagen.TEXTE
    assert set(texte["de"]) == set(texte["en"]) and marke_unterlagen in oberflaeche.MODULE_MIT_TEXTEN
    seiten = [_abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
              for code in ("abgelegt", "spaeter", "uebergabe", "gelesen", "entfernt")]
    a = seiten[0]
    assert "<h2>Documents</h2>" in a and "PDF · 1.5 MB · added on 8 Dec 2026 · not read yet" in a
    assert "Text · 2.0 KB · added on 7 Dec 2026 · given to the assistant on 8 Dec 2026" in a
    assert "20,000 characters" in a and "Files can also be dragged onto the field." in a
    deutsch = [stueck for k, v in texte["de"].items() if v != texte["en"][k] for stueck in _statisch(v)]
    for teil in seiten:
        for stueck in deutsch:
            assert stueck not in teil, stueck
    d["eingerichtet"] = False
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "The document store is not set up on the server yet." in a
    d["liste_fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert "The documents cannot be read right now." in _abschnitt(c.get(SEITE, headers=H).text)
    d["liste_fehler"], d["eingerichtet"] = None, True
    r = _hochladen(c, [("datei", f"t{n}.pdf", PDF) for n in range(6)])
    assert r.status_code == 422 and "At most 5 files at once" in r.text and "Back to the documents" in r.text


def test_kein_style_attribut(c, d):
    d["unterlagen"][0]["anzeigename"] = 'x" style="color:red'
    r = c.get(f"{SEITE}?unterlagen=abgelegt", headers=H)
    assert re.search(r"<[^>]*\sstyle=", _abschnitt(r.text)) is None
    assert "style=" not in inspect.getsource(marke_unterlagen)


def test_kein_dateiname_in_der_adresse(c, d):
    d["ablege_fehler"]["geheim-b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    # eine abgelehnte Datei neben einer angenommenen: Seite statt Weiterleitung, kein Name darin
    r = _hochladen(c, [("datei", "geheim-a.pdf", PDF), ("datei", "geheim-b.pdf", b"")])
    assert r.status_code == 422 and "location" not in r.headers and "geheim" not in r.text
    assert [x[1] for x in d["abgelegt"]] == ["geheim-a.pdf", "geheim-b.pdf"]
    antworten = [_hochladen(c, [("datei", "geheim-a.pdf", PDF)]),
                 _post(c, f"{WEG}/text", {"titel": "geheim-t", "text": "x"}),
                 _post(c, f"{WEG}/entfernen", {"id": U_TXT}), _post(c, f"{WEG}/lesen", {"id": U_PDF})]
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    antworten.append(_hochladen(c, [("datei", "geheim-c.pdf", PDF)]))
    d["lese_fehler"] = daten.DatenFehler("nicht_erreichbar")
    antworten.append(_post(c, f"{WEG}/text", {"titel": "geheim-u", "text": "x"}))
    for r in antworten:
        ort = r.headers["location"]
        assert r.status_code == 303 and ort.startswith(f"{SEITE}?unterlagen=") and ort.endswith("#unterlagen")
        assert ort.split("=", 1)[1].split("#")[0] in marke_unterlagen.MELDUNGEN
        assert "geheim" not in ort and "alpha" not in ort and U_TXT not in ort and U_PDF not in ort


def test_kein_name_im_protokoll(c, d, caplog):
    caplog.set_level(logging.DEBUG)
    d["ablege_fehler"]["geheim-b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    _hochladen(c, [("datei", "geheim-a.pdf", b"inhalt-geheim"), ("datei", "geheim-b.pdf", b"")])
    _post(c, f"{WEG}/text", {"titel": "geheim-t", "text": "inhalt-geheim"})
    d["ablege_fehler"]["geheim-c.pdf"] = daten.DatenFehler("nicht_erreichbar")
    _hochladen(c, [("datei", "geheim-c.pdf", PDF)])
    _post(c, f"{WEG}/entfernen", {"id": U_TXT})
    _post(c, f"{WEG}/lesen", {"id": U_PDF})
    d["liste_fehler"] = daten.DatenFehler("nicht_erreichbar")
    c.get(SEITE, headers=H)
    eigene = [r.getMessage() for r in caplog.records if not r.name.startswith(("httpx", "httpcore"))]
    for zeile in eigene:
        for verboten in ("geheim", "Leitfaden", "Notizen", "alpha", "Blumenladen", U_TXT, U_PDF):
            assert verboten not in zeile, zeile


# --- Datenzugang und Grenzen ------------------------------------------------------------------------------------

def test_daten_unterlagen_reichen_durch_und_pruefen_die_form(monkeypatch):
    from fastapi import HTTPException

    from spaces.marketing.api import marke as api_marke
    gesehen = []
    antwort = {"eingerichtet": True, "unterlagen": [{"id": U_PDF, "anzeigename": "a.pdf"}, {"x": 1}, "kaputt"],
               "grenzen": dict(GRENZEN)}
    monkeypatch.setattr(api_marke, "marke_unterlagen",
                        lambda mandant=None, x_pult_key=None: gesehen.append(mandant) or antwort)
    assert ECHT["marke_unterlagen"]("alpha") == {"eingerichtet": True, "unterlagen": [antwort["unterlagen"][0]],
                                                  "grenzen": GRENZEN}
    for kaputt in ({"eingerichtet": True}, "x", {**antwort, "grenzen": {"groesse": "10"}},
                   {**antwort, "eingerichtet": "ja"}):
        monkeypatch.setattr(api_marke, "marke_unterlagen", lambda mandant=None, x_pult_key=None, _k=kaputt: _k)
        with pytest.raises(daten.DatenFehler):
            ECHT["marke_unterlagen"]("alpha")

    def _ablegen(mandant, name, roh, von, x_pult_key=None):
        gesehen.append((mandant, name, roh, von))
        return {"id": U_NEU, "anzeigename": name, "art": "pdf", "neu": True}
    monkeypatch.setattr(api_marke, "unterlage_ablegen", _ablegen)
    assert ECHT["unterlage_ablegen"]("alpha", "a.pdf", PDF, marke.VON)["id"] == U_NEU
    assert gesehen[-1] == ("alpha", "a.pdf", PDF, marke.VON)
    monkeypatch.setattr(api_marke, "unterlage_ablegen", lambda *a, **k: {"neu": True})
    with pytest.raises(daten.DatenFehler):
        ECHT["unterlage_ablegen"]("alpha", "a.pdf", PDF, marke.VON)

    def _abgelehnt(*a, **k):
        raise HTTPException(422, "Die Datei ist leer.")
    monkeypatch.setattr(api_marke, "unterlage_ablegen", _abgelehnt)
    with pytest.raises(daten.DatenFehler) as f:
        ECHT["unterlage_ablegen"]("alpha", "a.pdf", b"", marke.VON)
    assert f.value.art == "abgelehnt" and f.value.grund == "Die Datei ist leer."

    monkeypatch.setattr(api_marke, "marke_unterlage_entfernen",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"ok": True})
    assert ECHT["unterlage_entfernen"]("alpha", U_PDF, marke.VON) is None
    assert gesehen[-1] == {"mandant": "alpha", "id": U_PDF, "von": marke.VON}
    monkeypatch.setattr(api_marke, "marke_unterlage_entfernen", lambda payload, x_pult_key=None: {})
    with pytest.raises(daten.DatenFehler):
        ECHT["unterlage_entfernen"]("alpha", U_PDF, marke.VON)

    monkeypatch.setattr(api_marke, "marke_unterlagen_lesen",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"auftrag": "a-1"})
    assert ECHT["unterlagen_lesen"]("alpha", [U_PDF, U_TXT], marke.VON) == "a-1"
    assert gesehen[-1] == {"mandant": "alpha", "ids": [U_PDF, U_TXT], "von": marke.VON}
    monkeypatch.setattr(api_marke, "marke_unterlagen_lesen", lambda payload, x_pult_key=None: {"auftrag": ""})
    with pytest.raises(daten.DatenFehler):
        ECHT["unterlagen_lesen"]("alpha", [U_PDF], marke.VON)


def test_grenzen_wie_api_und_leser():
    from spaces.marketing.api import chat
    from spaces.marketing.claw import unterlagen as claw_unterlagen
    assert marke_unterlagen.DATEIEN_MAX == chat.ANHAENGE_MAX
    assert marke_unterlagen.LESEN_ZEICHEN == claw_unterlagen.MAX_ZEICHEN


def test_wege_sind_eingehaengt():
    wege = {(r.path, m) for r in oberflaeche.router.routes for m in getattr(r, "methods", set()) or ()}
    for weg in ("hochladen", "text", "entfernen", "lesen"):
        assert (f"{WEG}/{weg}", "POST") in wege
        assert (f"{WEG}/{weg}", "GET") not in wege


# --- Fix-Runde 1: sparsam einlesen, Marke der Seite, Textgrenze --------------------------------------------------

def _gezaehlt(monkeypatch) -> list[int]:
    """Zaehlt die Aufrufe des Teil-Zerlegers (jeder ist ein gebauter Teil oder ein Abbruch)."""
    echt, n = marke_unterlagen._teil, []

    def zaehlen(*a, **k):
        n.append(1)
        return echt(*a, **k)
    monkeypatch.setattr(marke_unterlagen, "_teil", zaehlen)
    return n


def _spitze(f, *a):
    """(Ergebnis oder Ausnahme, groesste zusaetzliche Speicherbelegung in Bytes) waehrend f(*a)."""
    import tracemalloc
    tracemalloc.start()
    try:
        try:
            aus = f(*a)
        except Exception as fehler:  # noqa: BLE001
            aus = fehler
        return aus, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_teile_trennerflut_kostet_keinen_speicher(monkeypatch):
    ct = "multipart/form-data; boundary=xyz"
    flut = b"--xyz" + b"\r\n--xyz" * 400_000                         # 2.8 MB nichts als Trenner
    n = _gezaehlt(monkeypatch)
    aus, spitze = _spitze(marke_unterlagen.teile, ct, flut)
    assert isinstance(aus, marke_unterlagen.Kaputt) and len(n) <= marke_unterlagen.TEILE_MAX + 1
    assert spitze < 256 * 1024, spitze                               # keine Kopie, keine Stueckliste
    viele = _roh(*[_feld("f", b"1")] * 100_000)                       # gueltige Teile weit ueber der Grenze
    n.clear()
    aus, spitze = _spitze(marke_unterlagen.teile, ct, viele)
    assert isinstance(aus, marke_unterlagen.Kaputt) and len(n) == marke_unterlagen.TEILE_MAX
    assert spitze < 256 * 1024, spitze


def test_teile_kopiert_den_inhalt_hoechstens_einmal():
    inhalt = bytes(range(256)) * 16_384                               # 4 MB ohne Trenner
    roh = bytearray(_roh(_datei(b'filename="gross.pdf"', inhalt)))
    aus, spitze = _spitze(marke_unterlagen.teile, "multipart/form-data; boundary=xyz", roh)
    assert [t.inhalt for t in aus] == [inhalt]
    assert spitze < len(inhalt) + 256 * 1024, spitze


def test_koerper_zaehlt_mit_und_bricht_ab():
    import asyncio

    class Anfrage:                                                     # sagt wenig an, liefert mehr
        def __init__(self, stuecke):
            self.stuecke, self.gelesen = stuecke, 0

        async def stream(self):
            for s in self.stuecke:
                self.gelesen += 1
                yield s
    a = Anfrage([b"x" * 6, b"x" * 6, b"x" * 6])
    assert asyncio.run(marke_unterlagen._koerper(a, 10)) is None and a.gelesen == 2
    a = Anfrage([b"ab", b"", b"cd"])
    assert bytes(asyncio.run(marke_unterlagen._koerper(a, 10))) == b"abcd"


def test_hochladen_zerlegt_nicht_in_der_schleife(c, d, monkeypatch):
    gerufen = []

    async def _im_pool(f, *a, **k):
        gerufen.append(getattr(f, "__name__", ""))
        return f(*a, **k)
    monkeypatch.setattr(marke_unterlagen, "run_in_threadpool", _im_pool)
    assert _hochladen(c, [("datei", "a.pdf", PDF)]).status_code == 303
    assert "teile" in gerufen


def test_hochladen_fremde_seite_liest_nichts(c, d, monkeypatch):
    gelesen = []

    async def _nie(self):
        gelesen.append(1)
        yield b""
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    r = _hochladen(c, [("datei", "a.pdf", PDF)], kopf={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403 and gelesen == [] and d["abgelegt"] == []
    assert "Fehlende oder falsche Formularmarke" in r.text


@pytest.mark.parametrize("firma", ["beta", "", None])
def test_marke_der_seite_muss_passen(c, d, firma):
    antworten = [_hochladen(c, [("datei", "a.pdf", PDF)], firma=firma),
                 _post(c, f"{WEG}/text", {"text": "x"}, firma=firma),
                 _post(c, f"{WEG}/entfernen", {"id": U_TXT}, firma=firma),
                 _post(c, f"{WEG}/lesen", {"id": U_PDF}, firma=firma)]
    for r in antworten:
        assert r.status_code == 422 and "Die Marke wurde inzwischen gewechselt." in r.text
        assert 'href="/oberflaeche/marke#unterlagen"' in r.text
    assert d["abgelegt"] == [] and d["lesen"] == [] and d["entfernt"] == []


def test_marke_der_seite_englisch(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, f"{WEG}/lesen", {"id": U_PDF}, firma="beta")
    assert r.status_code == 422 and "The brand was switched in the meantime." in r.text


def test_marke_der_seite_folgt_dem_cookie(c, d):
    c.cookies.set(huelle.COOKIE_FIRMA, "beta")
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert '<input type="hidden" name="firma" value="beta">' in a and 'value="alpha"' not in a
    assert d["liste"] == ["beta"]
    assert _post(c, f"{WEG}/text", {"text": "x"}, firma="beta").status_code == 303
    assert d["abgelegt"][-1][0] == "beta"
    assert _post(c, f"{WEG}/text", {"text": "x"}, firma="alpha").status_code == 422
    assert len(d["abgelegt"]) == 1


def test_text_volle_laenge_mehrbyte_angenommen(c, d):
    r = _post(c, f"{WEG}/text", {"titel": "lang", "text": "€" * unterlagen_ablage.TEXT_MAX})
    assert r.status_code == 303 and d["abgelegt"][-1][2] == ("€" * unterlagen_ablage.TEXT_MAX).encode()


def test_text_ein_zeichen_zu_viel_ist_zu_lang_nicht_403(c, d):
    r = _post(c, f"{WEG}/text", {"text": "€" * (unterlagen_ablage.TEXT_MAX + 1)})
    assert r.status_code == 422 and "Der Text ist zu lang." in r.text and d["abgelegt"] == []


def test_text_zu_grosse_ansage_liest_nichts(c, d, monkeypatch):
    gelesen = []

    async def _nie(self):
        gelesen.append(1)
        yield b""
    monkeypatch.setattr("starlette.requests.Request.stream", _nie)
    grenze = 12 * unterlagen_ablage.TEXT_MAX + 4096
    for laenge in (str(grenze + 1), "", "zwoelf"):
        r = c.post(f"{WEG}/text", headers={**H, "content-type": "application/x-www-form-urlencoded",
                                           "content-length": laenge}, content=b"text=x", follow_redirects=False)
        assert r.status_code == 422 and "Der Text ist zu lang." in r.text, laenge
        assert '<a href="/oberflaeche/marke?ansicht=alle">Zurück zu allen Marken</a>' in r.text
    assert gelesen == [] and d["abgelegt"] == []


def test_text_ohne_schluessel_zuerst_401(c, d):
    r = c.post(f"{WEG}/text", headers={"content-length": "999999999"}, content=b"", follow_redirects=False)
    assert r.status_code == 401


def test_abgelehnt_ohne_grund_neutraler_satz(c, d):
    d["ablege_fehler"]["a.pdf"] = daten.DatenFehler("abgelehnt", "")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", PDF)])
    assert r.status_code == 422 and "Diese Datei wurde nicht angenommen." in r.text
    assert "kam nicht vollständig an" not in r.text


def test_teilweise_abgelehnt_einzahl_und_mehrzahl(c, d):
    for n in ("a.pdf", "b.pdf"):
        d["ablege_fehler"][n] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", PDF), ("datei", "c.pdf", PDF)])
    assert "2 von 3 Dateien wurden nicht abgelegt" in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "c.pdf", PDF)])
    assert "1 of 2 files was not saved" in r.text
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", PDF), ("datei", "c.pdf", PDF)])
    assert "2 of 3 files were not saved" in r.text


def _alle_api_saetze() -> list[str]:
    from spaces.marketing.api import marke as api_marke
    return [*api_marke.UNTERLAGE_ABGELEHNT.values(), api_marke.UNTERLAGEN_GRENZE, api_marke.UNTERLAGEN_ABLAGE_FEHLT,
            api_marke.UNTERLAGE_UNBEKANNT, api_marke.UNTERLAGEN_ZAHL,
            # Stufe 3 (Task 3): neue Marke mit Unterlagen, und je Datei moegliche Stoerungen beim Ablegen
            api_marke.NEUE_MARKE_ZU_LANG, api_marke.WEBSEITE_UNGUELTIG, api_marke.UNTERLAGE_NICHT_GESPEICHERT,
            api_marke._NICHT_ERREICHBAR,
            # 10.12.: Kaestchen und Stilprofil (Saetze der API und der Datenbank 113)
            api_marke.STIL_KEINE, api_marke.KAESTCHEN_UNBEKANNT, api_marke.SCHALTER_FEHLT, AVATAR_SATZ]


def test_jeder_satz_der_api_hat_einen_englischen_text():
    """Fix-Welle F3: jede erwartete Ablehnung der API (deutsch) hat einen englischen Text; deutsch bleibt sie, wie
    die API sie sagt. Ein unbekannter Satz (aus der Datenbank) bleibt, wie er ist."""
    saetze = _alle_api_saetze()
    assert len(saetze) == len(set(saetze)) == len(marke_unterlagen._api_saetze())
    for satz in saetze:
        schluessel = marke_unterlagen._api_saetze().get(satz)
        assert schluessel, f"kein Schluessel fuer: {satz}"
        en = marke_unterlagen.TEXTE["en"].get(schluessel)
        assert en and en != satz and not any(w in en for w in ("Datei", "Unterlage", "Marke ")), (satz, en)
        assert marke_unterlagen.grund("en", satz) == en and marke_unterlagen.grund("de", satz) == satz
    for fremd in ("Der Assistent arbeitet gerade", ""):
        assert marke_unterlagen.grund("en", fremd) == fremd == marke_unterlagen.grund("de", fremd)


@pytest.mark.parametrize("weg", ["hochladen", "text", "entfernen", "lesen"])
def test_ablehnung_der_api_englisch_auf_der_englischen_seite(c, d, weg):
    from spaces.marketing.api import marke as api_marke
    satz = {"hochladen": api_marke.UNTERLAGE_ABGELEHNT["leer"], "text": api_marke.UNTERLAGEN_GRENZE,
            "entfernen": api_marke.UNTERLAGEN_ABLAGE_FEHLT, "lesen": api_marke.UNTERLAGE_UNBEKANNT}[weg]
    fehler = daten.DatenFehler("abgelehnt", satz)
    d["ablege_fehler"].update({"a.pdf": fehler, "Leitbild.txt": fehler})
    d["entferne_fehler"] = d["lese_fehler"] = fehler

    def senden():
        if weg == "hochladen":
            return _hochladen(c, [("datei", "a.pdf", PDF)])
        return _post(c, f"{WEG}/{weg}", {"titel": "Leitbild", "text": "x"} if weg == "text" else {"id": U_PDF})
    r = senden()
    assert r.status_code == 422 and satz in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = senden()
    en = marke_unterlagen.TEXTE["en"][marke_unterlagen._api_saetze()[satz]]
    assert r.status_code == 422 and en in r.text and satz not in r.text


def test_nach_dem_ablegen_abgelehnt_zurueck_mit_spaeter(c, d):
    """Nachtrag M2: abgelegt ist abgelegt - lehnt die API nur die Uebergabe ab (meist: der Assistent arbeitet), geht
    es per 303 zurueck mit dem Kennwort "spaeter"; die Adresse traegt nur das Kennwort, kein Satz der API."""
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    for r in (_hochladen(c, [("datei", "a.pdf", PDF)]), _post(c, f"{WEG}/text", {"text": "x"})):
        assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?unterlagen=spaeter#unterlagen"
    assert len(d["abgelegt"]) == 2 and len(d["lesen"]) == 2


@pytest.mark.parametrize("art", ["nicht_erreichbar", "nicht_verbunden", "kaputt"])
def test_nach_dem_ablegen_gestoert_zurueck_mit_uebergabe(c, d, art):
    """Nachtrag M2: jede andere Stoerung der Uebergabe ist das zweite Kennwort "uebergabe"."""
    d["lese_fehler"] = daten.DatenFehler(art, "Der Assistent arbeitet gerade")
    for r in (_hochladen(c, [("datei", "a.pdf", PDF)]), _post(c, f"{WEG}/text", {"text": "x"})):
        assert r.status_code == 303 and r.headers["location"] == "/oberflaeche/marke?unterlagen=uebergabe#unterlagen"
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=uebergabe", headers=H).text)
    assert "Abgelegt. Die Übergabe an den Assistenten hat gerade nicht geklappt." in a
    assert "Der Assistent arbeitet gerade" not in a
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=uebergabe", headers=H).text)
    assert "Saved. Handing the documents to the assistant did not work just now." in a
    assert "“Read all unread documents”" in a
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=spaeter", headers=H).text)
    assert "Saved. The assistant could not start reading just now, usually because it is working" in a


@pytest.mark.parametrize("art, satz", [("abgelehnt", "meist weil er gerade arbeitet"),
                                       ("nicht_erreichbar", "Die Übergabe an den Assistenten hat gerade nicht")])
def test_eine_datei_abgelehnt_und_uebergabe_gescheitert_ein_satz_mehr(c, d, art, satz):
    """Nachtrag M2: mit einer abgelehnten Datei bleibt die Seite mit den Gruenden; scheitert dazu die Uebergabe
    der angenommenen, sagt EIN Satz aus denselben festen Texten, dass sie abgelegt sind."""
    d["ablege_fehler"]["b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    d["lese_fehler"] = daten.DatenFehler(art, "Der Assistent arbeitet gerade")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert r.status_code == 422 and "location" not in r.headers
    assert "1 von 2 Dateien wurde nicht abgelegt. Grund: Die Datei ist leer." in r.text
    assert "Die übrigen sind abgelegt." in r.text and satz in r.text and r.text.count("Die übrigen") == 1
    assert "Der Assistent arbeitet gerade" not in r.text and "mit dem Knopf über der Liste der Unterlagen" in r.text


def test_lesen_knopf_zeigt_weiter_den_satz_der_api(c, d):
    """Nachtrag M2: der Lesen-Knopf (nichts abgelegt in dieser Anfrage) bleibt bei der Seite mit dem Satz."""
    from spaces.marketing.api import marke as api_marke
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", "Der Assistent arbeitet gerade")
    r = _post(c, f"{WEG}/lesen", {"id": U_PDF})
    assert r.status_code == 422 and "Der Assistent arbeitet gerade" in r.text
    c.cookies.set(sprache.COOKIE, "en")
    d["lese_fehler"] = daten.DatenFehler("abgelehnt", api_marke.UNTERLAGE_UNBEKANNT)
    r = _post(c, f"{WEG}/lesen", {"id": U_PDF})
    assert r.status_code == 422 and "does not exist for this brand" in r.text


@pytest.mark.parametrize("kopf", [{"sec-fetch-site": "same-origin"}, {"sec-fetch-site": "none"},
                                  {"sec-fetch-site": "SAME-ORIGIN"}, {}], ids=["same_origin", "none", "gross", "ohne"])
def test_hochladen_eigene_seite_kommt_durch(c, d, kopf):
    """Fix-Welle M5: nur cross-site wird vor dem Lesen abgewiesen; same-origin, none und ohne Kopf legen ab."""
    r = _hochladen(c, [("datei", "a.pdf", PDF)], kopf=kopf)
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=abgelegt#unterlagen"
    assert [x[1] for x in d["abgelegt"]] == ["a.pdf"] and len(d["lesen"]) == 1


def test_englische_worte_klar(c, d):
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Add what already exists about the brand" in a and "Read all unread documents" in a
    assert "Put here" not in a and "unread ones" not in a


# --- Fix-Welle F2/M1/M2 (09.12.): noch einmal lesen lassen, wenn der Assistent sie nie bekam ----------------------

def _gegeben(n: int) -> list[dict]:
    """n Unterlagen, alle schon dem Assistenten gegeben (etwa ein Auftrag, den kein Arbeiter abholte)."""
    return [{**unterlagen()[1], "id": f"{i:08d}-2222-4222-8222-222222222222", "anzeigename": f"Notiz {i}.txt"}
            for i in range(n)]


ALLE_NOCHMAL = '<button type="submit" class="leise">Alle noch einmal lesen lassen</button>'


def test_alle_gegeben_leiser_knopf_alle_noch_einmal(c, d):
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert 'name="id" value="alle"' in a and ALLE_NOCHMAL in a
    assert "Alle ungelesenen lesen lassen" not in a and 'value="ungelesen"' not in a
    assert a.index(ALLE_NOCHMAL) < a.index("Notiz 0.txt")             # ueber der Liste, wie der Hauptknopf
    assert a.count(f'action="{WEG}/lesen"') == 3                         # je Zeile einer, dazu dieser
    assert a.count('name="csrf"') == a.count("<form")
    assert a.count('<input type="hidden" name="firma" value="alpha">') == a.count("<form")


def test_alle_gegeben_mehr_als_je_lauf_nennt_die_zahl(c, d, monkeypatch):
    d["unterlagen"] = _gegeben(7)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert '<button type="submit" class="leise">Die ersten 5 noch einmal lesen lassen</button>' in a
    assert "Alle noch einmal lesen lassen" not in a
    d["unterlagen"] = _gegeben(5)
    assert ALLE_NOCHMAL in _abschnitt(c.get(SEITE, headers=H).text)
    monkeypatch.setitem(GRENZEN, "je_lauf", 3)
    d["unterlagen"] = _gegeben(5)
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "Die ersten 3 noch einmal lesen lassen" in a
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert '<button type="submit" class="leise">Read the first 3 again</button>' in a
    d["unterlagen"] = _gegeben(2)
    assert '<button type="submit" class="leise">Read all again</button>' in _abschnitt(c.get(SEITE, headers=H).text)


def test_mit_ungelesenen_oder_leer_kein_noch_einmal_knopf(c, d):
    a = _abschnitt(c.get(SEITE, headers=H).text)                        # eine ungelesen, eine gegeben
    assert "Alle ungelesenen lesen lassen" in a and 'value="alle"' not in a and "noch einmal lesen lassen" not in a
    d["unterlagen"] = []
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert 'value="alle"' not in a and 'value="ungelesen"' not in a


def test_noch_einmal_knopf_auf_der_einrichtung(c, d):
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma", headers=H).text)
    assert d["liste"] == ["gamma"] and ALLE_NOCHMAL in a and 'name="id" value="alle"' in a
    assert a.count('<input type="hidden" name="einrichtung" value="gamma">') == a.count("<form")
    assert 'name="firma"' not in a


def test_lesen_alle_gibt_die_ersten_je_lauf_unabhaengig_vom_stand(c, d, monkeypatch):
    gemischt = _gegeben(4) + [{**unterlagen()[0], "id": f"{i:08d}-1111-4111-8111-111111111111"} for i in range(3)]
    d["unterlagen"] = gemischt
    r = _post(c, f"{WEG}/lesen", {"id": "alle"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=gelesen#unterlagen"
    assert d["lesen"] == [("alpha", [u["id"] for u in gemischt[:5]], marke.VON)]
    monkeypatch.setitem(GRENZEN, "je_lauf", 3)
    assert _post(c, f"{WEG}/lesen", {"id": "alle"}).status_code == 303
    assert d["lesen"][-1][1] == [u["id"] for u in gemischt[:3]]
    # der bisherige Wert bleibt, wie er war: nur die ungelesenen
    assert _post(c, f"{WEG}/lesen", {"id": "ungelesen"}).status_code == 303
    assert d["lesen"][-1][1] == [u["id"] for u in gemischt[4:7]]


def test_lesen_alle_ohne_unterlagen_abgelehnt(c, d):
    d["unterlagen"] = []
    r = _post(c, f"{WEG}/lesen", {"id": "alle"})
    assert r.status_code == 422 and "Es liegen keine Unterlagen vor." in r.text and d["lesen"] == []
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, f"{WEG}/lesen", {"id": "alle"})
    assert r.status_code == 422 and "There are no documents." in r.text and d["lesen"] == []


@pytest.mark.parametrize("wert", ["Alle", "alle ", "ALLE", "alles", "alle,ungelesen"])
def test_lesen_nur_feste_knopfwerte(c, d, wert):
    d["unterlagen"] = _gegeben(2)
    r = _post(c, f"{WEG}/lesen", {"id": wert})
    assert r.status_code == 422 and d["lesen"] == []


def test_lesen_alle_ohne_csrf_und_fremde_marke(c, d):
    d["unterlagen"] = _gegeben(2)
    assert _post(c, f"{WEG}/lesen", {"id": "alle"}, csrf=False).status_code == 403
    assert _post(c, f"{WEG}/lesen", {"id": "alle"}, firma="beta").status_code == 422
    assert d["lesen"] == []


def test_lesen_alle_in_der_einrichtung(c, d):
    d["unterlagen"] = _gegeben(2)
    r = _post(c, f"{WEG}/lesen", {"einrichtung": "gamma", "id": "alle"}, firma=None)
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?einrichtung=gamma&unterlagen=gelesen#unterlagen"
    assert d["lesen"] == [("gamma", [u["id"] for u in _gegeben(2)], marke.VON)]


RECHNER_AUS = "Kommt nach ein paar Minuten kein Vorschlag, ist der Rechner des Assistenten wohl aus."


def test_abgelegt_sagt_was_tun_wenn_kein_vorschlag_kommt(c, d):
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=abgelegt", headers=H).text)
    assert (f"Abgelegt. Der Assistent liest die Unterlagen jetzt und schlägt vor, was er übernimmt. {RECHNER_AUS} "
            "Dann starte das Lesen noch einmal mit „Alle noch einmal lesen lassen“.") in a
    d["unterlagen"] = _gegeben(7)
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=abgelegt", headers=H).text)
    assert "Dann starte das Lesen noch einmal mit „Die ersten 5 noch einmal lesen lassen“." in a
    c.cookies.set(sprache.COOKIE, "en")
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(f"{SEITE}?unterlagen=abgelegt", headers=H).text)
    assert ("If no suggestion appears within a few minutes, the assistant&#x27;s computer is probably off. Then start "
            "reading again with “Read all again”.") in a


def test_rest_sagt_was_tun_wenn_kein_vorschlag_kommt(c, d):
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=rest", headers=H).text)   # eine noch ungelesen
    assert ("Abgelegt. Der Assistent liest jetzt die ersten 5 Unterlagen. Die übrigen lässt du später mit „Alle "
            f"ungelesenen lesen lassen“ lesen. {RECHNER_AUS} Dann starte das Lesen mit demselben Knopf noch "
            "einmal.") in a
    c.cookies.set(sprache.COOKIE, "en")
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma&unterlagen=rest", headers=H).text)
    assert ("the assistant&#x27;s computer is probably off. Then start reading again with the same button.") in a


@pytest.mark.parametrize("code", ["spaeter", "uebergabe"])
def test_spaeter_und_uebergabe_nennen_den_knopf_der_da_ist(c, d, code):
    """M1: nach einem doppelten Absenden ist schon alles gegeben - der Satz nennt dann den Knopf, den es gibt."""
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
    assert "Starte das Lesen später mit „Alle noch einmal lesen lassen“." in a
    assert "Alle ungelesenen lesen lassen" not in a and "noch nicht bekommen" not in a
    d["unterlagen"] = unterlagen()
    a = _abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
    assert "Starte das Lesen später mit „Alle ungelesenen lesen lassen“." in a
    c.cookies.set(sprache.COOKIE, "en")
    d["unterlagen"] = _gegeben(2)
    a = _abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
    assert "Start reading later with “Read all again”." in a and "Read all unread documents" not in a


def test_spaeter_neutral_auch_auf_der_seite_mit_gruenden(c, d):
    """M1: die Seite mit den Gruenden zeigt keine Liste - der Satz verweist auf den Knopf ueber der Liste."""
    d["ablege_fehler"]["b.pdf"] = daten.DatenFehler("abgelehnt", "Die Datei ist leer.")
    for art in ("abgelehnt", "nicht_erreichbar"):
        d["lese_fehler"] = daten.DatenFehler(art, "Der Assistent arbeitet gerade")
        r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
        assert r.status_code == 422 and "Starte das Lesen später mit dem Knopf über der Liste der Unterlagen." in r.text
        assert "noch nicht bekommen" not in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = _hochladen(c, [("datei", "a.pdf", PDF), ("datei", "b.pdf", b"")])
    assert "Start reading later with the button above the list of documents." in r.text


# --- Kaestchen, Rueckfrage und Stilprofil (Plan Unterlagen als Stilvorlage, Task 7, 10.12.2026) --------------------

AVATAR_SATZ = "Avatar geht nur bei Bildern."          # Satz der Datenbank (113), wie test_migration_113.AVATAR
U_BILD = "44444444-4444-4444-8444-444444444444"
ACHT = ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")


def _mit_kaestchen() -> list[dict]:
    """Die beiden Unterlagen mit Kaestchen und dazu ein Bild (alles erfunden)."""
    pdf, txt = unterlagen()
    pdf.update({"zwecke": ["folien", "bilder"], "zwecke_von": "betreiber", "frage": None})
    txt.update({"zwecke": [], "zwecke_von": "", "frage": None})
    bild = {"id": U_BILD, "anzeigename": "Figur Probe.png", "art": "bild", "groesse": 4096,
            "angelegt_am": "2026-12-06 09:00:00+00", "angelegt_von": marke.VON, "gegeben_am": None,
            "zwecke": ["avatar"], "zwecke_von": "assistent", "frage": None}
    return [pdf, txt, bild]


def _zeile_von(a: str, name: str) -> str:
    """Der Listeneintrag der Unterlage mit diesem Anzeigenamen."""
    return next(li for li in a.split('<li class="unterlage">')[1:] if name in li).split("</li>", 1)[0]


def _kaestchen(li: str) -> dict[str, bool]:
    """Kaestchen eines Eintrags -> angehakt ja/nein, in der Reihenfolge der Seite."""
    return {m.group(1): bool(m.group(2)) for m in
            re.finditer(r'<input type="checkbox" name="z_([a-z]+)" value="an"( checked)?>', li)}


def test_kaestchen_je_unterlage_avatar_nur_bei_bild(c, d):
    d["unterlagen"] = _mit_kaestchen()
    a = _abschnitt(c.get(SEITE, headers=H).text)
    pdf, txt, bild = (_zeile_von(a, n) for n in ("Leitfaden Muster.pdf", "Notizen Probe.txt", "Figur Probe.png"))
    assert _kaestchen(pdf) == {"folien": True, "design": False, "bilder": True, "ton": False, "hooks": False,
                               "inhalt": False, "stimme": False}
    assert list(_kaestchen(txt)) == [z for z in ACHT if z != "avatar"] and not any(_kaestchen(txt).values())
    assert list(_kaestchen(bild)) == list(ACHT) and _kaestchen(bild)["avatar"] is True
    for li in (pdf, txt, bild):
        assert li.count(f'action="{WEG}/zwecke"') == 1 and ">Speichern</button>" in li
    assert "Folien-Set" in pdf and "Design &amp; Look" in pdf and "Stimme" in pdf and "Avatar" not in pdf
    # Speichern: genau die angehakten, in der festen Reihenfolge; Unbekanntes faellt weg
    r = _post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_ton": "an", "z_folien": "an", "z_fantasie": "an", "z_hooks": ""})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=kaestchen#unterlagen"
    assert d["zwecke"] == [("alpha", U_PDF, ["folien", "ton"], marke.VON)]
    assert "Die Kästchen sind gespeichert." in _abschnitt(c.get(f"{SEITE}?unterlagen=kaestchen", headers=H).text)
    # nichts angehakt: leert die Kaestchen
    _post(c, f"{WEG}/zwecke", {"id": U_BILD})
    assert d["zwecke"][-1] == ("alpha", U_BILD, [], marke.VON)
    # fremde Kennung, fehlendes CSRF, andere Marke: nichts geschrieben
    n = len(d["zwecke"])
    assert _post(c, f"{WEG}/zwecke", {"id": "fremd", "z_ton": "an"}).status_code == 422
    assert _post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_ton": "an"}, csrf=False).status_code == 403
    assert _post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_ton": "an"}, firma="beta").status_code == 422
    assert len(d["zwecke"]) == n
    # Satz der Datenbank (Avatar bei einem Nicht-Bild) kommt woertlich, englisch uebersetzt
    d["zwecke_fehler"] = daten.DatenFehler("abgelehnt", AVATAR_SATZ)
    r = _post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_avatar": "an"})
    assert r.status_code == 422 and AVATAR_SATZ in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_avatar": "an"})
    assert r.status_code == 422 and AVATAR_SATZ not in r.text and "Avatar only works for images." in r.text


def test_kaestchen_in_der_einrichtung(c, d):
    d["unterlagen"] = _mit_kaestchen()
    a = _abschnitt(c.get(f"{SEITE}?einrichtung=gamma", headers=H).text)
    assert a.count(f'action="{WEG}/zwecke"') == 3 and d["stil_gelesen"] == ["gamma"]
    assert a.count('<input type="hidden" name="einrichtung" value="gamma">') == a.count("<form")
    r = _post(c, f"{WEG}/zwecke", {"einrichtung": "gamma", "id": U_TXT, "z_inhalt": "an"}, firma=None)
    assert r.status_code == 303
    assert r.headers["location"] == f"{SEITE}?einrichtung=gamma&unterlagen=kaestchen#unterlagen"
    assert d["zwecke"] == [("gamma", U_TXT, ["inhalt"], marke.VON)]


def test_frage_wird_gezeigt_und_escaped(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["unterlagen"][1].update({"frage": 'Sind das <script>alert(1)</script> Notizen für den "Ton"?',
                               "zwecke": ["ton"], "zwecke_von": "assistent"})
    a = _abschnitt(c.get(SEITE, headers=H).text)
    li = _zeile_von(a, "Notizen Probe.txt")
    assert "<script>" not in a
    assert "Der Assistent fragt: Sind das &lt;script&gt;alert(1)&lt;/script&gt; Notizen für den &quot;Ton&quot;?" in li
    assert "Hake an, was stimmt, und speichere." in li
    # die Frage steht ueber den Kaestchen
    assert li.index("Der Assistent fragt:") < li.index('name="z_folien"')
    # ohne Frage kein Hinweis
    assert "Der Assistent fragt" not in _zeile_von(a, "Leitfaden Muster.pdf")
    assert "Hake an, was stimmt" not in _zeile_von(a, "Leitfaden Muster.pdf")


def test_vorgeschlagen_vermerk(c, d):
    d["unterlagen"] = _mit_kaestchen()
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert "vom Assistenten vorgeschlagen" in _zeile_von(a, "Figur Probe.png")
    for name in ("Leitfaden Muster.pdf", "Notizen Probe.txt"):          # betreiber und leer: kein Vermerk
        assert "vom Assistenten vorgeschlagen" not in _zeile_von(a, name)


def _kurz(teile: dict, erstellt_am: str | None = "2026-12-10T08:30:00+00:00") -> dict:
    return {"erstellt_am": erstellt_am, "teile": teile}


def test_kurzfassung_in_worten(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": True, "veraltet": [], "kurz": _kurz({
        U_PDF: {"folien": {"grund_art": "hell", "titel_lage": "oben_links", "logo_ecke": "unten_rechts",
                           "akzent_form": "balken"}, "ton": "", "hooks": 0, "fakten": 0, "bilder": 6, "avatar": False},
        U_TXT: {"folien": {}, "ton": "sachlich, duzt, kurze Sätze", "hooks": 4, "fakten": 18, "bilder": 9,
                "avatar": False},
        U_BILD: {"folien": {}, "ton": "", "hooks": 0, "fakten": 0, "bilder": 0, "avatar": True}})}
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert ("Folien: heller Grund · Titel oben links · Logo unten rechts · Balken · 6 Bilder"
            in _zeile_von(a, "Leitfaden Muster.pdf"))
    assert "Ton: sachlich, duzt, kurze Sätze · 4 Hooks · 18 Fakten · 9 Bilder" in _zeile_von(a, "Notizen Probe.txt")
    assert "Avatar-Bild" in _zeile_von(a, "Figur Probe.png")
    # die Kurzfassung steht unter den Kaestchen
    li = _zeile_von(a, "Leitfaden Muster.pdf")
    assert li.index('name="z_stimme"') < li.index("Folien: heller Grund")
    # alle Merkmale in Worten; Einzahl
    d["stil"]["kurz"]["teile"] = {U_PDF: {"folien": {"grund_art": "dunkel", "titel_lage": "mitte",
                                                     "logo_ecke": "keins", "dichte": "luftig", "akzent_form": "keine"},
                                          "hooks": 1, "fakten": 1, "bilder": 1}}
    li = _zeile_von(_abschnitt(c.get(SEITE, headers=H).text), "Leitfaden Muster.pdf")
    assert ("Folien: dunkler Grund · Titel in der Mitte · ohne Logo · luftig · ohne Akzent · 1 Hook · 1 Fakt · 1 Bild"
            in li)


@pytest.mark.parametrize("teil", [
    {"folien": "hell", "ton": ["laut"], "hooks": "4", "fakten": True, "bilder": -2, "avatar": "ja"},
    {"folien": {"grund_art": ["hell"], "titel_lage": "irgendwo", "erfunden": "hell", 7: "dicht"}, "ton": 12},
    {"folien": None, "ton": None, "hooks": None, "fakten": 2.5, "bilder": None, "avatar": 1},
    "kein Objekt", [], None,
])
def test_kurzfassung_traut_den_typen_nicht(c, d, teil):
    """Die API prueft je Teil nur, dass folien ein Objekt ist: alles andere kann jeden Typ haben. Falsches faellt
    still weg, die Seite bleibt (200)."""
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": True, "veraltet": [], "kurz": _kurz({U_PDF: teil})}
    r = c.get(SEITE, headers=H)
    assert r.status_code == 200
    li = _zeile_von(_abschnitt(r.text), "Leitfaden Muster.pdf")
    assert 'class="meta kurz"' not in li
    for verboten in ("Folien:", "Ton:", "Avatar-Bild", "laut", "irgendwo", "erfunden"):
        assert verboten not in li, verboten


def test_kurzfassung_langer_ton_gekuerzt_und_escaped(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": True, "veraltet": [], "kurz": _kurz({U_TXT: {"ton": "<b>laut</b> " + "x" * 1000}})}
    li = _zeile_von(_abschnitt(c.get(SEITE, headers=H).text), "Notizen Probe.txt")
    assert "<b>laut</b>" not in li and "Ton: &lt;b&gt;laut&lt;/b&gt;" in li and "x" * 400 not in li


def test_stilprofil_block_veraltet(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": True, "veraltet": ["Leitfaden Muster.pdf", "<i>Figur</i>.png"],
                 "kurz": _kurz({U_TXT: {"ton": "sachlich"}})}
    a = _abschnitt(c.get(SEITE, headers=H).text)
    block = a.split('class="stilprofil"', 1)[1]
    assert "<h3>Stilprofil</h3>" in a and "Stilprofil erstellt am 10.12.2026" in block
    assert "Veraltet: Leitfaden Muster.pdf, &lt;i&gt;Figur&lt;/i&gt;.png – neu erstellen" in block
    assert "<i>Figur</i>" not in a
    assert f'action="{WEG}/stil_neu"' in block and ">Stilprofil neu erstellen</button>" in block
    # der Block steht unter der Liste und vor dem Hochladen
    assert a.index('class="unterlagen-liste"') < a.index('class="stilprofil"') < a.index(f'action="{WEG}/hochladen"')
    # nichts veraltet: kein Hinweis
    d["stil"]["veraltet"] = []
    assert "Veraltet" not in _abschnitt(c.get(SEITE, headers=H).text)
    # Profil ohne Datum
    d["stil"]["kurz"]["erstellt_am"] = None
    block = _abschnitt(c.get(SEITE, headers=H).text).split('class="stilprofil"', 1)[1]
    assert "Es gibt ein Stilprofil." in block and "erstellt am" not in block


def test_ohne_profil_noch_kein_stilprofil_ohne_veraltet(c, d):
    """Ruling 4: ohne Kurzfassung waere jede angehakte Unterlage "veraltet" - die Seite sagt nur, dass es noch kein
    Stilprofil gibt."""
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": True, "kurz": None, "veraltet": ["Leitfaden Muster.pdf", "Figur Probe.png"]}
    a = _abschnitt(c.get(SEITE, headers=H).text)
    block = a.split('class="stilprofil"', 1)[1]
    assert "Noch kein Stilprofil." in block and "Veraltet" not in block and "erstellt am" not in block
    assert f'action="{WEG}/stil_neu"' in block and f'action="{WEG}/stil_aktiv"' in block


def test_ohne_unterlagen_kein_stilprofil_block(c, d):
    d["unterlagen"] = []
    a = _abschnitt(c.get(SEITE, headers=H).text)
    assert 'class="stilprofil"' not in a and "stil_neu" not in a


def test_stilprofil_nicht_lesbar_kaestchen_bleiben(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["stil_fehler"] = daten.DatenFehler("nicht_erreichbar")
    r = c.get(SEITE, headers=H)
    a = _abschnitt(r.text)
    assert r.status_code == 200 and "Das Stilprofil ist gerade nicht lesbar." in a
    assert a.count(f'action="{WEG}/zwecke"') == 3
    assert f'action="{WEG}/stil_neu"' not in a and f'action="{WEG}/stil_aktiv"' not in a


def test_schalter_aus_gezeigt(c, d):
    d["unterlagen"] = _mit_kaestchen()
    d["stil"] = {"aktiv": False, "kurz": None, "veraltet": []}
    block = _abschnitt(c.get(SEITE, headers=H).text).split('class="stilprofil"', 1)[1]
    assert f'action="{WEG}/stil_aktiv"' in block
    assert '<input type="checkbox" name="aktiv" value="an">' in block
    assert "Unterlagen als Stilvorlage für Videos" in block
    d["stil"]["aktiv"] = True
    block = _abschnitt(c.get(SEITE, headers=H).text).split('class="stilprofil"', 1)[1]
    assert '<input type="checkbox" name="aktiv" value="an" checked>' in block
    # Speichern: angehakt an, sonst aus
    r = _post(c, f"{WEG}/stil_aktiv", {"aktiv": "an"})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=stil_aktiv#unterlagen"
    _post(c, f"{WEG}/stil_aktiv", {})
    _post(c, f"{WEG}/stil_aktiv", {"aktiv": "ja"})
    assert d["aktiv"] == [("alpha", True, marke.VON), ("alpha", False, marke.VON), ("alpha", False, marke.VON)]
    assert "Der Schalter ist gespeichert." in _abschnitt(c.get(f"{SEITE}?unterlagen=stil_aktiv", headers=H).text)
    # ohne CSRF oder fuer eine andere Marke: nichts geschrieben
    assert _post(c, f"{WEG}/stil_aktiv", {"aktiv": "an"}, csrf=False).status_code == 403
    assert _post(c, f"{WEG}/stil_aktiv", {"aktiv": "an"}, firma="beta").status_code == 422
    assert len(d["aktiv"]) == 3
    d["aktiv_fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert _post(c, f"{WEG}/stil_aktiv", {"aktiv": "an"}).status_code >= 500


def test_stil_neu_422_zeigt_satz(c, d):
    from spaces.marketing.api import marke as api_marke
    r = _post(c, f"{WEG}/stil_neu", {})
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?unterlagen=stil_neu#unterlagen"
    assert d["neu"] == [("alpha", marke.VON)]
    assert "Der Assistent erstellt das Stilprofil jetzt." in _abschnitt(
        c.get(f"{SEITE}?unterlagen=stil_neu", headers=H).text)
    d["neu_fehler"] = daten.DatenFehler("abgelehnt", api_marke.STIL_KEINE)
    r = _post(c, f"{WEG}/stil_neu", {})
    assert r.status_code == 422 and api_marke.STIL_KEINE in r.text and "Zurück zu den Unterlagen" in r.text
    c.cookies.set(sprache.COOKIE, "en")
    r = _post(c, f"{WEG}/stil_neu", {})
    assert r.status_code == 422 and api_marke.STIL_KEINE not in r.text
    assert marke_unterlagen.TEXTE["en"]["g_stil_keine"] in r.text
    # in der Einrichtung, ohne CSRF
    c.cookies.set(sprache.COOKIE, "de")
    d["neu_fehler"] = None
    r = _post(c, f"{WEG}/stil_neu", {"einrichtung": "gamma"}, firma=None)
    assert r.status_code == 303 and r.headers["location"] == f"{SEITE}?einrichtung=gamma&unterlagen=stil_neu#unterlagen"
    assert d["neu"][-1] == ("gamma", marke.VON)
    n = len(d["neu"])
    assert _post(c, f"{WEG}/stil_neu", {}, csrf=False).status_code == 403 and len(d["neu"]) == n


def test_englische_texte_vollstaendig(c, d):
    texte = marke_unterlagen.TEXTE
    assert set(texte["de"]) == set(texte["en"])
    assert all(isinstance(v, str) and v for s in ("de", "en") for v in texte[s].values())
    d["unterlagen"] = _mit_kaestchen()
    d["unterlagen"][1]["frage"] = "Wofür ist das?"
    d["stil"] = {"aktiv": True, "veraltet": ["Figur Probe.png"], "kurz": _kurz({
        U_PDF: {"folien": {"grund_art": "hell", "titel_lage": "oben_mitte", "logo_ecke": "oben_rechts",
                           "dichte": "dicht", "akzent_form": "flaeche"}, "ton": "ruhig", "hooks": 2, "fakten": 3,
                "bilder": 4},
        U_BILD: {"avatar": True}})}
    c.cookies.set(sprache.COOKIE, "en")
    seiten = [_abschnitt(c.get(f"{SEITE}?unterlagen={code}", headers=H).text)
              for code in ("kaestchen", "stil_neu", "stil_aktiv")]
    a = seiten[0]
    assert "Slide set" in a and "Design &amp; look" in a and "suggested by the assistant" in a
    assert "The assistant asks: Wofür ist das?" in a and "Tick what is right and save." in a
    assert ("Slides: light background · title top centre · logo top right · dense · area · Tone: ruhig · 2 hooks · "
            "3 facts · 4 images") in a
    assert "Avatar image" in a and "Style profile created on 10 Dec 2026" in a
    assert "Out of date: Figur Probe.png – create it again" in a
    assert "Use documents as a style template for videos" in a and "Create the style profile again" in a
    deutsch = [stueck for k, v in texte["de"].items() if v != texte["en"][k] for stueck in _statisch(v)]
    # die kurzen Worte (Kaestchen, Merkmale) als ganze Worte: "Ton" steckt in "Tone"
    worte = [wort for k, wort in texte["de"].items() if k.startswith(("z_", "mm_")) and wort != texte["en"][k]]
    for teil in seiten:
        for stueck in deutsch:
            assert stueck not in teil, stueck
        for wort in worte:
            assert re.search(rf"(?<!\w){re.escape(wort)}(?!\w)", teil) is None, wort
    d["stil"] = {"aktiv": False, "veraltet": [], "kurz": None}
    assert "No style profile yet." in _abschnitt(c.get(SEITE, headers=H).text)
    d["stil_fehler"] = daten.DatenFehler("nicht_erreichbar")
    assert "The style profile cannot be read right now." in _abschnitt(c.get(SEITE, headers=H).text)


def test_worte_wie_stilprofil():
    """Die Kaestchen und die Merkmal-Worte der Seite decken genau die Werte von claw/stilprofil.py (die Seite
    importiert es nicht: es zieht die Bild-Werkzeuge nach)."""
    from spaces.marketing.claw import stilprofil
    assert marke_unterlagen.ZWECKE == stilprofil.ZWECKE
    from pathlib import Path
    sql = Path(unterlagen_ablage.__file__).parents[1] / "db" / "113_unterlagen_stil.sql"
    assert f"RAISE EXCEPTION '{marke_unterlagen.AVATAR_NUR_BILD}'" in sql.read_text(encoding="utf-8")
    for s in ("de", "en"):
        texte = marke_unterlagen.TEXTE[s]
        assert {k for k in texte if k.startswith("mm_")} == {
            f"mm_{m}_{w}" for m, werte in stilprofil.MERKMALE.items() for w in werte}
        assert {k for k in texte if k.startswith("z_")} == {f"z_{z}" for z in stilprofil.ZWECKE}
    assert tuple(marke_unterlagen.MERKMAL_REIHE) == tuple(stilprofil.MERKMALE)
    worte = {k: v for k, v in marke_unterlagen.TEXTE["de"].items() if k.startswith("mm_")}
    assert worte == {"mm_grund_art_hell": "heller Grund", "mm_grund_art_dunkel": "dunkler Grund",
                     "mm_titel_lage_oben_links": "Titel oben links", "mm_titel_lage_oben_mitte": "Titel oben mittig",
                     "mm_titel_lage_mitte": "Titel in der Mitte", "mm_logo_ecke_oben_rechts": "Logo oben rechts",
                     "mm_logo_ecke_unten_rechts": "Logo unten rechts", "mm_logo_ecke_unten_links": "Logo unten links",
                     "mm_logo_ecke_keins": "ohne Logo", "mm_dichte_luftig": "luftig", "mm_dichte_dicht": "dicht",
                     "mm_akzent_form_balken": "Balken", "mm_akzent_form_linie": "Linie",
                     "mm_akzent_form_flaeche": "Fläche", "mm_akzent_form_keine": "ohne Akzent"}


def test_stil_wege_sind_eingehaengt():
    wege = {(r.path, m) for r in oberflaeche.router.routes for m in getattr(r, "methods", set()) or ()}
    for weg in ("zwecke", "stil_aktiv", "stil_neu"):
        assert (f"{WEG}/{weg}", "POST") in wege and (f"{WEG}/{weg}", "GET") not in wege
    assert {"kaestchen", "stil_neu", "stil_aktiv"} <= set(marke_unterlagen.MELDUNGEN)


def test_stil_kein_name_in_der_adresse(c, d):
    d["unterlagen"] = _mit_kaestchen()
    for r in (_post(c, f"{WEG}/zwecke", {"id": U_PDF, "z_ton": "an"}), _post(c, f"{WEG}/stil_aktiv", {"aktiv": "an"}),
              _post(c, f"{WEG}/stil_neu", {})):
        ort = r.headers["location"]
        assert r.status_code == 303 and ort.split("=", 1)[1].split("#")[0] in marke_unterlagen.MELDUNGEN
        assert "alpha" not in ort and U_PDF not in ort and "Leitfaden" not in ort


def test_stil_daten_reichen_durch_und_pruefen_die_form(monkeypatch):
    from fastapi import HTTPException

    from spaces.marketing.api import marke as api_marke
    gesehen = []
    stil = {"kurz": {"erstellt_am": "2026-12-10T08:00:00+00:00", "teile": {U_PDF: {"ton": "ruhig"}, U_TXT: "x"},
                     "hinweise": []}, "aktiv": False, "veraltet": ["a.pdf", 3, ""]}
    antwort = {"eingerichtet": True, "unterlagen": [], "grenzen": dict(GRENZEN), "stil": stil}
    monkeypatch.setattr(api_marke, "marke_unterlagen",
                        lambda mandant=None, x_pult_key=None: gesehen.append(mandant) or antwort)
    assert ECHT_STIL["stil"]("alpha") == {"kurz": {"erstellt_am": "2026-12-10T08:00:00+00:00",
                                                   "teile": {U_PDF: {"ton": "ruhig"}}},
                                          "aktiv": False, "veraltet": ["a.pdf"]}
    assert gesehen == ["alpha"]
    antwort["stil"] = {"kurz": None, "aktiv": True, "veraltet": "x"}
    assert ECHT_STIL["stil"]("alpha") == {"kurz": None, "aktiv": True, "veraltet": []}
    for kaputt in ({}, {"kurz": None}, {"kurz": None, "aktiv": "ja"}, {"kurz": [], "aktiv": True}, "x"):
        antwort["stil"] = kaputt
        with pytest.raises(daten.DatenFehler):
            ECHT_STIL["stil"]("alpha")
    del antwort["stil"]
    with pytest.raises(daten.DatenFehler):
        ECHT_STIL["stil"]("alpha")

    monkeypatch.setattr(api_marke, "marke_unterlage_zwecke",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"ok": True})
    assert ECHT_STIL["unterlage_zwecke"]("alpha", U_PDF, ["ton"], marke.VON) is None
    assert gesehen[-1] == {"mandant": "alpha", "id": U_PDF, "zwecke": ["ton"], "von": marke.VON}
    monkeypatch.setattr(api_marke, "marke_stil_aktiv",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"ok": True})
    assert ECHT_STIL["stil_aktiv"]("alpha", False, marke.VON) is None
    assert gesehen[-1] == {"mandant": "alpha", "aktiv": False, "von": marke.VON}
    monkeypatch.setattr(api_marke, "marke_stil_neu",
                        lambda payload, x_pult_key=None: gesehen.append(payload) or {"auftrag": "a-7"})
    assert ECHT_STIL["stil_neu"]("alpha", marke.VON) == "a-7"
    assert gesehen[-1] == {"mandant": "alpha", "von": marke.VON}
    for name, aufruf in (("marke_unterlage_zwecke", lambda: ECHT_STIL["unterlage_zwecke"]("alpha", U_PDF, [], "v")),
                         ("marke_stil_aktiv", lambda: ECHT_STIL["stil_aktiv"]("alpha", True, "v")),
                         ("marke_stil_neu", lambda: ECHT_STIL["stil_neu"]("alpha", "v"))):
        monkeypatch.setattr(api_marke, name, lambda payload, x_pult_key=None: {})
        with pytest.raises(daten.DatenFehler) as f:
            aufruf()
        assert f.value.art == "nicht_erreichbar"

        def _abgelehnt(payload, x_pult_key=None):
            raise HTTPException(422, api_marke.STIL_KEINE)
        monkeypatch.setattr(api_marke, name, _abgelehnt)
        with pytest.raises(daten.DatenFehler) as f:
            aufruf()
        assert f.value.art == "abgelehnt" and f.value.grund == api_marke.STIL_KEINE
