"""Marken-Arbeiter am PC (Plan 2026-10-07 marke-per-chat, Task 5): Chat -> Vorschlag, Uebernehmen ->
Rowboat + Spiegel, Abgleich. Rowboat nur unter tmp_path, API und Claude gefaelscht."""
import datetime
import io
import json

import pytest
from PIL import Image, ImageDraw

from spaces.marketing.claw import bild_comfy, webseite_speicher
from spaces.marketing.claw import markenprofil as mp
from spaces.marketing.claw.webseite import Fund, Seite
from spaces.marketing.workers import chat_worker as cw
from spaces.marketing.workers import marken_arbeiter as ma


@pytest.fixture(autouse=True)
def wurzel(tmp_path, monkeypatch):
    w = tmp_path / "companys"
    w.mkdir()
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(w))
    monkeypatch.setenv("MARKETING_ARBEITER_ORDNER", str(tmp_path / "arbeit"))
    return w


@pytest.fixture(autouse=True)
def ohne_stil_ablage(monkeypatch):
    """Der Stil-Schritt (workers/test_stil_arbeiter.py) bleibt hier aus: nie in eine echte Ablage, keine Aufrufe mehr."""
    monkeypatch.delenv("MARKETING_STIL_ABLAGE", raising=False)


def _png(farbe="#b45309", groesse=(40, 30)):
    puffer = io.BytesIO()
    Image.new("RGB", groesse, farbe).save(puffer, "PNG")
    return puffer.getvalue()


LOGO = _png()
JETZT = datetime.datetime(2026, 10, 7, 12, 30)

VORSCHLAG = {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
             "schrift_anzeige": "playfair", "schrift_text": "manrope", "logo": None,
             "abschnitte": {"Ton": "Ruhig, per Du.", "Bildstil": "Warme Werkstattfotos, Tageslicht."},
             "mustertext": {"betreff": "Neu im Herbst", "ueberschrift": "Frisch aus der Werkstatt",
                            "absatz": "Drei neue Räder warten auf dich."}}


def _antwort(vorschlag=VORSCHLAG, antwort="Hier mein Vorschlag."):
    return json.dumps({"antwort": antwort, "vorschlag": vorschlag}, ensure_ascii=False)


class Api:
    def __init__(self, auftrag=None, medien=None, spiegel=None, firmen=None, logo_name="marke-radhaus-logo-0123456789.png"):
        self.auftrag, self.log = auftrag, []
        self.medien = medien or {}
        self._spiegel = spiegel or {"ok": True, "fassung": 2}
        self._firmen = firmen or []
        self.logo_name = logo_name

    def naechster(self, arten=None):
        self.log.append(("naechster", arten))
        a, self.auftrag = self.auftrag, None
        return a

    def profil(self, mandant, profil):
        self.log.append(("profil", mandant, profil)); return {"ok": True}

    def weiter(self, aid):
        self.log.append(("weiter", aid)); return True

    def medium(self, aid, name):
        self.log.append(("medium", aid, name)); return self.medien.get(name)

    def logo(self, aid, roh, typ):
        self.log.append(("logo", aid, roh, typ))
        return self.logo_name.pop(0) if isinstance(self.logo_name, list) else self.logo_name

    def vorschlag(self, aid, daten):
        self.log.append(("vorschlag", aid, daten)); return {"vorschlag": "v1"}

    def fertig(self, aid, daten):
        self.log.append(("fertig", aid, daten)); return {"markiert": 2}

    def zurueck(self, aid, antwort):
        self.log.append(("zurueck", aid, antwort)); return "fehler"

    def spiegeln(self, mandant, gestalt, stand):
        self.log.append(("spiegeln", mandant, gestalt, stand)); return self._spiegel

    def firmen(self):
        return self._firmen

    def hinweise(self, mandant, hinweise):
        self.log.append(("hinweise", mandant, hinweise)); return {"ok": True}

    def denken(self, aid, denken, schritte):
        self.log.append(("denken", aid, denken, [x["text"] for x in schritte])); return {"ok": True}

    def quellen(self, aid, quellen):
        self.log.append(("quellen", aid, quellen)); return True

    pflicht_fehler = None

    def pflichtteil(self, aid, daten):
        self.log.append(("pflichtteil", aid, daten))
        if self.pflicht_fehler is not None:
            raise self.pflicht_fehler
        return {"pflichtteil": daten.get("pflichtteil") or {}, "stand": daten.get("stand") or {}}

    def aufrufe(self, name):
        return [e for e in self.log if e[0] == name]


class Fragen:
    def __init__(self, *antworten, denkt=None, werkzeug=()):
        self.antworten, self.gesehen, self.denkt, self.werkzeug, self.kw = list(antworten), [], denkt, werkzeug, []

    def __call__(self, system, nachrichten, denken=None, **kw):
        self.gesehen.append((system, [dict(n) for n in nachrichten]))
        self.kw.append(dict(kw))
        a = self.antworten.pop(0)
        if denken is not None and self.denkt:
            denken(self.denkt)
        for w in self.werkzeug if kw.get("werkzeug") else ():
            kw["werkzeug"](w)
        if isinstance(a, Exception):
            raise a
        return iter([a[: len(a) // 2], a[len(a) // 2:]])   # wie ein Strom in Stuecken

def _text(fragen, i=0):
    inhalt = fragen.gesehen[i][1][0]["content"]
    return inhalt[0]["text"] if isinstance(inhalt, list) else inhalt


def _lauf(api, fragen, **kw):
    kw.setdefault("webseite_lesen", lambda url: Fund())
    kw.setdefault("logo_laden", lambda url: None)
    return ma.ein_durchlauf(api, fragen, jetzt=lambda: JETZT, schlafen=lambda s: None, **kw)


CHAT = {"id": "a1", "art": "chat", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "Hallo",
        "kontext": {}, "verlauf": [], "vorschlag": None}


# --- chat ---------------------------------------------------------------------------

def test_leer():
    assert _lauf(Api(None), Fragen()) == "leer"


def test_chat_mit_webseite_und_uploads(wurzel):
    gelesen = []
    fund = Fund(seiten=[Seite(url="https://radhaus.example/", text="Wir reparieren Räder seit 1990.",
                              ueberschriften=["Werkstatt"])],
                farben=["#b45309"], schriften=["Playfair Display"],
                logos=["https://radhaus.example/logo.png"], hinweise=["Webseite https://radhaus.example/x nicht lesbar: 404"])
    geladen = []
    auftrag = {**CHAT, "nachricht": "Unsere Seite: https://radhaus.example/ – mach was Ruhiges.",
               "kontext": {"anhaenge": [{"name": "foto.png", "art": "bild"},
                                        {"name": "preise.txt", "art": "dokument"}]}}
    api = Api(auftrag, medien={"foto.png": LOGO, "preise.txt": "Inspektion 49 Euro".encode()})
    fragen = Fragen(_antwort({**VORSCHLAG, "logo": "web:1"}))
    erg = _lauf(api, fragen, webseite_lesen=lambda url: gelesen.append(url) or fund,
                logo_laden=lambda url: geladen.append(url) or (LOGO, "image/png"))
    assert erg == "fertig"
    assert gelesen == ["https://radhaus.example/"]
    system, nachrichten = fragen.gesehen[0]
    assert system == ma.marken_prompt.SYSTEM
    teile = nachrichten[0]["content"]
    assert isinstance(teile, list) and teile[1]["type"] == "image_url"      # Upload als Bildteil
    t = teile[0]["text"]
    assert "Wir reparieren Räder seit 1990." in t and "web:1 = https://radhaus.example/logo.png" in t
    assert "Inspektion 49 Euro" in t and "Bild 1 = anhang:foto.png" in t
    assert "Noch kein Branding" in t
    assert geladen == ["https://radhaus.example/logo.png"]
    (_, aid, roh, typ), = api.aufrufe("logo")
    assert aid == "a1" and roh == LOGO and typ == "image/png"
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["logo"] == "marke-radhaus-logo-0123456789.png"    # R8: Name vom Server
    assert daten["vorschlag"]["akzent"] == "#b45309" and daten["antwort"] == "Hier mein Vorschlag."
    assert "Webseite https://radhaus.example/x nicht lesbar: 404" in daten["hinweise"]
    assert api.aufrufe("zurueck") == [] and not list(wurzel.iterdir())        # chat schreibt nie in Rowboat


def test_chat_ohne_adresse_liest_keine_webseite_und_anhang_logo_bleibt_medienname():
    auftrag = {**CHAT, "kontext": {"anhaenge": [{"name": "logo.png", "art": "bild"}]}}
    api = Api(auftrag, medien={"logo.png": LOGO})
    erg = _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:logo.png"})),
                webseite_lesen=lambda url: pytest.fail("keine Adresse"))
    assert erg == "fertig"
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["logo"] == "anhang:logo.png"
    assert api.aufrufe("logo") == []


def test_chat_nur_http_und_https_adressen():
    gelesen = []
    api = Api({**CHAT, "nachricht": "ftp://x.example und dann http://radhaus.example/seite."})
    _lauf(api, Fragen(_antwort(None, "Danke")), webseite_lesen=lambda url: gelesen.append(url) or Fund())
    assert gelesen == ["http://radhaus.example/seite"]


def test_chat_rueckfrage_ohne_vorschlag_ist_fertig():
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort(None, "Wie heißt eure Webseite?"))) == "fertig"
    (_, aid, daten), = api.aufrufe("fertig")
    assert aid == "a1" and daten["antwort"] == "Wie heißt eure Webseite?"
    assert api.aufrufe("vorschlag") == []


def test_chat_bestehendes_profil_und_ungueltige_werte_als_hinweis(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\nschrift_text: manrope\n---\n## Ton\nLocker\n",
                                                 encoding="utf-8")
    api, fragen = Api(dict(CHAT)), Fragen(_antwort(None, "ok"))
    _lauf(api, fragen)
    t = _text(fragen)
    assert "Manrope" in t and "## Ton\nLocker" in t and "#12" not in t
    assert "Marke.md: akzent ungültig" in api.aufrufe("fertig")[0][2]["hinweise"]


def test_review_focus_4_hellgrau_auf_weiss_bekommt_korrekturversuch():
    api = Api(dict(CHAT))
    schlecht = _antwort({**VORSCHLAG, "grund": "#ffffff", "text": "#cccccc"})
    fragen = Fragen(schlecht, _antwort())
    assert _lauf(api, fragen) == "fertig"
    zweite = fragen.gesehen[1][1]
    assert [n["role"] for n in zweite] == ["user", "assistant", "user"]
    assert "Kontrast" in zweite[2]["content"]
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["text"] == "#2b2724"


def test_zweimal_ungueltig_wird_nie_vorgeschlagen():
    api = Api(dict(CHAT))
    schlecht = _antwort({**VORSCHLAG, "grund": "#ffffff", "text": "#cccccc"})
    assert _lauf(api, Fragen(schlecht, schlecht)) == "fehler"
    (_, _, text), = api.aufrufe("zurueck")
    assert text.startswith("Das habe ich nicht umsetzen können: ") and "Kontrast" in text
    assert api.aufrufe("vorschlag") == [] and api.aufrufe("fertig") == []


def test_web_logo_nicht_ladbar_wird_hinweis():
    fund = Fund(logos=["https://radhaus.example/logo.png"])
    api = Api({**CHAT, "nachricht": "https://radhaus.example"})
    _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "web:1"})), webseite_lesen=lambda url: fund,
          logo_laden=lambda url: None)
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["logo"] is None
    assert any("Logo" in h for h in daten["hinweise"])


def test_shim_aus_gibt_auftrag_zurueck(monkeypatch):
    uhr = iter(range(0, 10_000, 100))
    api = Api(dict(CHAT))
    fragen = Fragen(*[cw.LlmFehler("weg")] * 50)
    assert ma.ein_durchlauf(api, fragen, webseite_lesen=lambda u: Fund(), logo_laden=lambda u: None,
                            uhr=lambda: next(uhr), schlafen=lambda s: None) == "fehler"
    assert api.aufrufe("zurueck")[0][2] == cw.NICHT_ERREICHBAR


# --- Spur ---------------------------------------------------------------------------

def _namen(api):
    return [e[0] for e in api.log if e[0] in ("denken", "vorschlag", "fertig", "zurueck")]


def test_marken_chat_spur():
    fund = Fund(seiten=[Seite(url=f"https://radhaus.example/{i}", text="Text", ueberschriften=[]) for i in range(3)],
                logos=["https://radhaus.example/a.png", "https://radhaus.example/b.png"])
    api = Api({**CHAT, "nachricht": "Unsere Seite: https://radhaus.example/"})
    fragen = Fragen(_antwort(), denkt="Thinking about colors")
    assert _lauf(api, fragen, webseite_lesen=lambda url: fund) == "fertig"
    namen = _namen(api)
    assert namen[-1] == "vorschlag" and namen[-2] == "denken"       # Spur geht vor dem Vorschlag raus
    letztes = api.aufrufe("denken")[-1]
    assert "Thinking about colors" in letztes[2]
    assert letztes[3] == ["Webseite gelesen (3 Seiten)", "Logo-Kandidaten: 2", "Frage an Claude",
                          "Vorschlag abgelegt"]


def test_marken_chat_webseite_nicht_lesbar():
    api = Api({**CHAT, "nachricht": "Unsere Seite: https://radhaus.example/"})
    assert _lauf(api, Fragen(_antwort()), webseite_lesen=lambda url: Fund()) == "fertig"
    assert api.aufrufe("denken")[-1][3][0] == "Webseite nicht lesbar"


def test_marken_chat_korrektur():
    api = Api(dict(CHAT))
    schlecht = _antwort({**VORSCHLAG, "grund": "#ffffff", "text": "#cccccc"})
    fragen = Fragen(schlecht, _antwort(), denkt="Thinking")
    assert _lauf(api, fragen) == "fertig"
    letztes = api.aufrufe("denken")[-1]
    pruef = [t for t in letztes[3] if t.startswith("Antwort geprüft: ")]
    assert len(pruef) == 1 and "Kontrast" in pruef[0]
    assert "Korrekturrunde" in letztes[3]
    assert letztes[3].count("Frage an Claude") == 2
    assert "Korrekturrunde" in letztes[2]


def test_marken_chat_rueckfrage_spur():
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort(None, "Wie heißt eure Webseite?"))) == "fertig"
    namen = _namen(api)
    assert namen[-1] == "fertig" and namen[-2] == "denken"
    assert api.aufrufe("denken")[-1][3] == ["Frage an Claude", "Antwort ohne Vorschlag"]


def test_aufgeben_sendet_spur():
    api = Api(dict(CHAT))
    schlecht = _antwort({**VORSCHLAG, "grund": "#ffffff", "text": "#cccccc"})
    assert _lauf(api, Fragen(schlecht, schlecht, denkt="Thinking")) == "fehler"
    namen = _namen(api)
    assert namen[-1] == "zurueck" and namen[-2] == "denken"
    assert "Korrekturrunde" in api.aufrufe("denken")[-1][3]


def test_uebernahme_spur(wurzel):
    api = Api(_uebernehmen({**VORSCHLAG, "logo": "anhang:logo.png"}), medien={"logo.png": LOGO})
    assert _lauf(api, Fragen()) == "fertig"
    namen = _namen(api)
    assert namen[-1] == "fertig" and namen[-2] == "denken"
    letztes = api.aufrufe("denken")[-1]
    assert letztes[3] == ["Rowboat geschrieben", "Logo verkleinert", "Spiegel aktualisiert"]
    assert letztes[2] == ""


def test_uebernahme_spiegel_abgelehnt_spur(wurzel, monkeypatch):
    monkeypatch.setattr(ma, "_spiegeln", lambda api, mandant, gestalt, stand: "Logo zu gross")
    api = Api(_uebernehmen())
    assert _lauf(api, Fragen()) == "fertig"
    assert api.aufrufe("denken")[-1][3][-1] == "Spiegel abgelehnt: Logo zu gross"


@pytest.mark.parametrize("fehler", [cw.ApiFehler(500, "kaputt"), OSError("netz"), ValueError("json")])
def test_chat_stoerung_sendet_spur_vor_freigabe(fehler):
    def lesen(url):
        raise fehler
    api = Api({**CHAT, "nachricht": "Unsere Seite: https://radhaus.example/"})
    assert _lauf(api, Fragen(_antwort()), webseite_lesen=lesen) == "fehler"
    namen = _namen(api)
    assert namen[-1] == "zurueck" and namen[-2] == "denken"


@pytest.mark.parametrize("fehler", [cw.ApiFehler(500, "kaputt"), OSError("netz"), ValueError("json")])
def test_uebernahme_stoerung_sendet_spur_vor_freigabe(wurzel, fehler):
    class Kaputt(Api):
        def hinweise(self, mandant, hinweise):
            return {"ok": True}

        def fertig(self, aid, daten):
            raise fehler

    api = Kaputt(_uebernehmen())
    assert _lauf(api, Fragen()) == "fehler"
    namen = _namen(api)
    assert namen[-1] == "zurueck" and namen[-2] == "denken"
    assert api.aufrufe("denken")[-1][3] == ["Rowboat geschrieben", "Spiegel aktualisiert"]


# --- uebernehmen --------------------------------------------------------------------

def _uebernehmen(vorschlag=VORSCHLAG, von="Anna"):
    return {"id": "u1", "art": "uebernehmen", "mandant": "radhaus", "firma": "Radhaus", "nachricht": "",
            "kontext": {}, "verlauf": [], "von": von, "vorschlag": {"id": "v1", "vorschlag": vorschlag}}


def test_uebernehmen_schreibt_rowboat_spiegelt_und_meldet_fertig(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("## Wer wir sind\nFahrradwerkstatt in Köln.\n\n## Ton\nLaut\n",
                                                 encoding="utf-8")
    api = Api(_uebernehmen({**VORSCHLAG, "logo": "anhang:logo.png"}), medien={"logo.png": LOGO})
    assert _lauf(api, Fragen()) == "fertig"
    profil = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert profil.werte["akzent"] == "#b45309" and profil.werte["schrift_anzeige"] == "playfair"
    assert profil.werte["stand"] == "2026-10-07 12:30 von Anna"
    assert profil.abschnitte["Ton"] == "Ruhig, per Du."
    assert profil.abschnitte["Wer wir sind"] == "Fahrradwerkstatt in Köln."            # nicht im Vorschlag: bleibt
    assert (wurzel / "Radhaus" / "logo.png").read_bytes() == LOGO
    assert len(list((wurzel / "Radhaus" / "Marke-Verlauf").iterdir())) == 1
    (_, mandant, gestalt, stand), = api.aufrufe("spiegeln")
    assert mandant == "radhaus" and stand == "2026-10-07 12:30 von Anna"
    assert gestalt["akzent"] == "#b45309" and gestalt["flaeche"] == "#3b2f2f"
    assert gestalt["schriften"] == {"anzeige": "playfair", "text": "manrope"}
    assert gestalt["logo"].startswith("data:image/")
    (_, aid, daten), = api.aufrufe("fertig")                     # fertig markiert die Entwuerfe (DB)
    assert aid == "u1" and daten["hinweise"] == []
    assert api.aufrufe("zurueck") == []
    assert [e[0] for e in api.log if e[0] in ("spiegeln", "fertig")] == ["spiegeln", "fertig"]


def test_uebernehmen_ohne_ordner_legt_ihn_an(wurzel):
    api = Api(_uebernehmen())
    assert _lauf(api, Fragen()) == "fertig"
    assert (wurzel / "Radhaus" / "Marke.md").is_file()
    assert "logo" not in api.aufrufe("spiegeln")[0][2]


def test_uebernehmen_fehlendes_logo_schreibt_nichts(wurzel):
    api = Api(_uebernehmen({**VORSCHLAG, "logo": "anhang:weg.png"}))
    assert _lauf(api, Fragen()) == "fehler"
    assert not (wurzel / "Radhaus").exists()
    (_, aid, grund), = api.aufrufe("zurueck")
    assert aid == "u1" and "weg.png" in grund
    assert api.aufrufe("spiegeln") == [] and api.aufrufe("fertig") == []


def test_uebernehmen_kaputtes_logo_schreibt_nichts(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("## Ton\nalt\n", encoding="utf-8")
    api = Api(_uebernehmen({**VORSCHLAG, "logo": "anhang:logo.png"}),
              medien={"logo.png": b"\x89PNG\r\n\x1a\nkaputt"})
    assert _lauf(api, Fragen()) == "fehler"
    assert (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8") == "## Ton\nalt\n"
    assert sorted(p.name for p in (wurzel / "Radhaus").iterdir()) == ["Marke.md"]
    assert "Logo" in api.aufrufe("zurueck")[0][2]


def test_uebernehmen_ungueltiger_vorschlag_wird_nicht_geschrieben(wurzel):
    api = Api(_uebernehmen({**VORSCHLAG, "grund": "#ffffff", "text": "#cccccc"}))
    assert _lauf(api, Fragen()) == "fehler"
    assert not (wurzel / "Radhaus").exists()
    assert "Kontrast" in api.aufrufe("zurueck")[0][2]


def test_uebernehmen_ohne_neues_logo_behaelt_das_alte(wurzel):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", {"akzent": "#000000"}, {"Ton": "alt"},
                 (LOGO, "image/png"), "Bob", JETZT - datetime.timedelta(days=1))
    api = Api(_uebernehmen({**VORSCHLAG, "logo": None}))
    assert _lauf(api, Fragen()) == "fertig"
    profil = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert profil.werte["logo"] == "logo.png" and profil.logo_pfad
    assert api.aufrufe("spiegeln")[0][2]["logo"].startswith("data:image/")


def test_uebernehmen_spiegel_abgelehnt_bleibt_fertig_mit_hinweis(wurzel):
    api = Api(_uebernehmen(), spiegel={"ok": False, "fehler": "Layout ungueltig: x"})
    assert _lauf(api, Fragen()) == "fertig"
    assert (wurzel / "Radhaus" / "Marke.md").is_file()                 # Rowboat bleibt Wahrheit
    assert any("Layout ungueltig: x" in h for h in api.aufrufe("fertig")[0][2]["hinweise"])


def test_uebernehmen_ohne_von_nennt_den_marken_chat(wurzel):
    api = Api(_uebernehmen(von=None))
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["stand"] == "2026-10-07 12:30 von Marken-Chat"


def test_unbekannte_art_wird_zurueckgegeben():
    api = Api({**CHAT, "art": "raten"})
    assert _lauf(api, Fragen()) == "fehler"
    assert api.aufrufe("zurueck")


# --- Abgleich -----------------------------------------------------------------------

def _spiegel(**gestalt):
    return {"id": "radhaus", "name": "Radhaus", "stand": "alt", "gestalt": gestalt}


def test_abgleich_spiegelt_handaenderung(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text(
        "---\nakzent: #b45309\nzweitfarbe: #3b2f2f\nschrift_anzeige: playfair\nschrift_text: manrope\n"
        "stand: 2026-10-07 12:00 von Hand\n---\n", encoding="utf-8")
    api = Api()
    meldungen = ma.abgleichen(api, str(wurzel), [_spiegel(akzent="#000000", flaeche="#3b2f2f")])
    (_, mandant, gestalt, stand), = api.aufrufe("spiegeln")
    assert mandant == "radhaus" and stand == "2026-10-07 12:00 von Hand"
    assert gestalt == {"akzent": "#b45309", "flaeche": "#3b2f2f",
                       "schriften": {"anzeige": "playfair", "text": "manrope"}}
    assert any("Radhaus" in m for m in meldungen)


def test_abgleich_gleich_spiegelt_nicht(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #b45309\n---\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel(akzent="#b45309", flaeche="#123456")])
    assert api.aufrufe("spiegeln") == []


def test_review_focus_2_kaputte_werte_werden_nie_gespiegelt(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\nzweitfarbe: #3b2f2f\nschrift_anzeige: comic\n---\n",
                                                 encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel(akzent="#b45309", flaeche="#000000")])
    (_, _, gestalt, _), = api.aufrufe("spiegeln")
    assert gestalt == {"flaeche": "#3b2f2f"}                    # akzent bleibt beim letzten gueltigen Stand

    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\n---\n## Ton\nx\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel(akzent="#b45309")])
    assert api.aufrufe("spiegeln") == []


def test_abgleich_ohne_kopfteil_oder_ordner_spiegelt_nicht(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("# Radhaus\n## Ton\nlocker\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel(), {"id": "fin", "name": "fin2gether", "stand": "", "gestalt": {}}])
    assert api.aufrufe("spiegeln") == []


def test_abgleich_spiegel_abgelehnt_wird_meldung_und_faellt_nicht_um(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #b45309\n---\n", encoding="utf-8")
    api = Api(spiegel={"ok": False, "fehler": "Layout ungueltig: akzent"})
    meldungen = ma.abgleichen(api, str(wurzel), [_spiegel()])
    assert any("Layout ungueltig: akzent" in m for m in meldungen)


def test_abgleich_takt_beim_start_und_alle_zehn_minuten(wurzel):
    gerufen = []
    zeit = [0.0]
    takt = ma.Abgleich(uhr=lambda: zeit[0], abgleichen=lambda api, w, f, **kw: gerufen.append(f) or [])
    api = Api(firmen=[_spiegel()])
    takt.schritt(api)
    zeit[0] = 599.0
    takt.schritt(api)
    zeit[0] = 600.0
    takt.schritt(api)
    assert len(gerufen) == 2 and gerufen[0] == [_spiegel()]


def test_abgleich_takt_ueberlebt_api_ausfall():
    class Weg(Api):
        def firmen(self):
            raise OSError("netz weg")
    takt = ma.Abgleich(uhr=lambda: 0.0)
    assert "netz weg" in takt.schritt(Weg())[0]


# --- API-Anbindung ------------------------------------------------------------------

class _Antwort:
    def __init__(self, roh):
        self.roh = roh

    def read(self):
        return self.roh

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_markenapi_routen(monkeypatch):
    gesehen = []

    def fake(req, timeout=None, context=None):
        gesehen.append((req.full_url, req.get_method(), req.data, req.get_header("Content-type")))
        return _Antwort(b'{"auftrag": null, "name": "marke-x.png", "ok": true, "firmen": [{"id": "r"}],'
                        b' "vorschlag": "v1", "markiert": 0}')
    monkeypatch.setattr(cw.urllib.request, "urlopen", fake)
    api = ma.MarkenApi("https://vm/", "K")
    assert api.naechster() is None and gesehen[-1][0] == "https://vm/api/marke/arbeiter/naechster"
    assert api.logo("a1", LOGO, "image/png") == "marke-x.png"
    assert gesehen[-1][0].endswith("/api/marke/arbeiter/a1/logo") and gesehen[-1][2] == LOGO
    assert gesehen[-1][3] == "image/png"
    assert api.spiegeln("r", {"akzent": "#000000"}, "s") == {"auftrag": None, "name": "marke-x.png", "ok": True,
                                                             "firmen": [{"id": "r"}], "vorschlag": "v1",
                                                             "markiert": 0}
    assert gesehen[-1][0] == "https://vm/api/marke/arbeiter/spiegeln"
    assert json.loads(gesehen[-1][2]) == {"mandant": "r", "gestalt": {"akzent": "#000000"}, "stand": "s"}
    assert api.firmen() == [{"id": "r"}] and gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/firmen", "GET")
    api.vorschlag("a1", {"vorschlag": {}, "antwort": "x", "hinweise": []})
    assert gesehen[-1][0].endswith("/a1/vorschlag")
    # der Chat-Arbeiter bleibt auf seinen Routen
    cw.ChatApi("https://vm/", "K").naechster()
    assert gesehen[-1][0] == "https://vm/api/chat/arbeiter/naechster"


def test_schleifenschritt_schreibt_eigenes_feld(monkeypatch):
    monkeypatch.setattr(cw, "STAND", {"letzter_lauf": None, "letztes_ergebnis": None})
    cw.schleifenschritt(None, lambda api: "leer", feld="marke")
    assert cw.STAND["marke"] == "leer" and cw.STAND["letztes_ergebnis"] is None


def test_i4_marken_schleife_laeuft_eigenstaendig_bis_zum_stopp(monkeypatch):
    """R15: der Marken-Arbeiter hat seine eigene Schleife (Auftrag, dann Abgleich) und endet sauber."""
    monkeypatch.setattr(cw, "STAND", {"letzter_lauf": None, "letztes_ergebnis": None})
    stopp = cw.threading.Event()
    reihenfolge = []

    class Takt:
        def schritt(self, api):
            reihenfolge.append(("abgleich", api))
            if len(reihenfolge) >= 4:
                stopp.set()
            return ["Radhaus: gespiegelt"]
    marke = object()
    cw.marken_schleife(marke, Takt(), lambda api: reihenfolge.append(("marke", api)) or "fertig", stopp, takt_s=0)
    assert reihenfolge == [("marke", marke), ("abgleich", marke)] * 2
    assert cw.STAND["marke"] == "fertig" and cw.STAND["abgleich"] == ["Radhaus: gespiegelt"]
    assert cw.STAND["letztes_ergebnis"] is None                    # der Editor-Teil laeuft woanders


def test_i4_marke_laeuft_waehrend_der_editor_arbeitet(monkeypatch):
    """Ein langer Editor-Auftrag haelt den Marken-Chat nicht auf (sonst stirbt er nach 2 min als "PC aus")."""
    monkeypatch.setattr(cw, "STAND", {"letzter_lauf": None, "letztes_ergebnis": None})
    stopp, marke_lief = cw.threading.Event(), cw.threading.Event()

    class Takt:
        def schritt(self, api):
            return []
    faden = cw.marken_starten(object(), Takt(), lambda api: marke_lief.set() or "fertig", stopp, takt_s=0.01)
    try:
        # der Editor-Schritt blockiert, bis der Marken-Auftrag gelaufen ist - nur mit eigenem Faden moeglich
        cw.schleifenschritt(object(), lambda api: "fertig" if marke_lief.wait(5) else "blockiert")
        assert cw.STAND["letztes_ergebnis"] == "fertig"
    finally:
        stopp.set()
        faden.join(5)
    assert not faden.is_alive() and faden.daemon


def test_i4_gesundheit_liest_einen_schnappschuss(monkeypatch):
    monkeypatch.setattr(cw, "STAND", {"letzter_lauf": None, "letztes_ergebnis": "leer", "marke": "fertig"})
    assert json.loads(cw._stand_json()) == {"letzter_lauf": None, "letztes_ergebnis": "leer", "marke": "fertig"}


# --- Schlussrunde (final-review.md) --------------------------------------------------

OFFEN = {**VORSCHLAG, "logo": "anhang:logo.png", "abschnitte": {"Ton": "Laut und frech."}}
RUNDE2 = {**CHAT, "nachricht": "Ton ruhiger", "verlauf": [{"nachricht": "Hier unsere Seite", "antwort": "Vorschlag"}],
          "vorschlag": {"id": "v1", "vorschlag": OFFEN}}


def test_c1_folgerunde_ohne_upload_behaelt_das_logo_der_ersten_runde(wurzel):
    """R14 / Spec §6: Webseite + Logo -> Vorschlag -> "Ton ruhiger" (ohne Upload) -> Übernehmen schreibt logo.png."""
    api = Api(dict(RUNDE2), medien={"logo.png": LOGO})
    fragen = Fragen(_antwort({**OFFEN, "abschnitte": {"Ton": "Ruhig, per Du."}}))
    assert _lauf(api, fragen) == "fertig"
    assert len(fragen.gesehen) == 1                                # kein Korrekturversuch noetig
    t = _text(fragen)
    assert "OFFENER VORSCHLAG (Material)" in t and "logo anhang:logo.png" in t and "Laut und frech." in t
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["logo"] == "anhang:logo.png" and daten["vorschlag"]["abschnitte"]["Ton"] == "Ruhig, per Du."
    # ... und das Uebernehmen dieses Vorschlags schreibt das Logo nach Rowboat
    api2 = Api(_uebernehmen(daten["vorschlag"]), medien={"logo.png": LOGO})
    assert _lauf(api2, Fragen()) == "fertig"
    assert (wurzel / "Radhaus" / "logo.png").read_bytes() == LOGO
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["logo"] == "logo.png"


def test_c1_folgerunde_logo_null_behaelt_das_bisherige():
    """null heisst "Logo bleibt" - mit offenem Vorschlag also dessen Logo (auch ein abgelegtes Web-Logo)."""
    web = "marke-radhaus-logo-0123456789.png"
    api = Api({**RUNDE2, "vorschlag": {"id": "v1", "vorschlag": {**OFFEN, "logo": web}}})
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": None}))) == "fertig"
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["logo"] == web


def test_c1_erste_runde_ohne_offenen_vorschlag_bleibt_wie_bisher():
    api, fragen = Api(dict(CHAT)), Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig"
    assert "OFFENER VORSCHLAG" not in _text(fragen)
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["logo"] is None


def test_i3_abgleich_meldet_profil_hinweise_auch_ohne_spiegel_aenderung(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\nzweitfarbe: #3b2f2f\n---\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [{**_spiegel(flaeche="#3b2f2f"), "hinweise": []}])
    assert api.aufrufe("spiegeln") == []
    assert api.aufrufe("hinweise") == [("hinweise", "radhaus", ["Marke.md: akzent ungültig"])]
    # schon gemeldet: kein zweiter Aufruf
    api = Api()
    ma.abgleichen(api, str(wurzel), [{**_spiegel(flaeche="#3b2f2f"), "hinweise": ["Marke.md: akzent ungültig"]}])
    assert api.aufrufe("hinweise") == []
    # repariert: die Liste wird geleert
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nzweitfarbe: #3b2f2f\n---\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [{**_spiegel(flaeche="#3b2f2f"), "hinweise": ["Marke.md: akzent ungültig"]}])
    assert api.aufrufe("hinweise") == [("hinweise", "radhaus", [])]


def test_i3_abgleich_hinweise_auch_ganz_ohne_gueltige_werte(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\n---\n", encoding="utf-8")
    api = Api()
    meldungen = ma.abgleichen(api, str(wurzel), [_spiegel()])
    assert api.aufrufe("hinweise") == [("hinweise", "radhaus", ["Marke.md: akzent ungültig"])]
    assert api.aufrufe("spiegeln") == [] and meldungen == []


def test_i3_hinweise_nicht_meldbar_wird_meldung(wurzel):
    class Weg(Api):
        def hinweise(self, mandant, hinweise):
            raise OSError("netz weg")
    meldungen = ma.abgleichen(Weg(), str(wurzel), [{**_spiegel(), "hinweise": ["alt"]}])
    assert any("netz weg" in m for m in meldungen)


def test_i3_uebernehmen_meldet_die_hinweise_des_neuen_profils(wurzel):
    api = Api(_uebernehmen())
    assert _lauf(api, Fragen()) == "fertig"
    assert api.aufrufe("hinweise") == [("hinweise", "radhaus", [])]


def test_i2_ein_kaputter_schriftwert_blockiert_den_spiegel_nicht(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text(
        "---\nakzent: #b45309\nschrift_anzeige: playfair\nschrift_text: comic\n---\n", encoding="utf-8")
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel(akzent="#000000")])
    (_, _, gestalt, _), = api.aufrufe("spiegeln")
    assert gestalt == {"akzent": "#b45309"}


def test_t5a_abgleich_nach_fehlschlag_bald_erneut():
    """VM beim Start nicht erreichbar: nicht 10 Minuten warten, sondern nach FEHLER_TAKT_S erneut."""
    zeit = [0.0]
    gerufen = []

    class Wackel(Api):
        def firmen(self):
            gerufen.append(zeit[0])
            if len(gerufen) == 1:
                raise OSError("netz weg")
            return []
    takt = ma.Abgleich(uhr=lambda: zeit[0])
    api = Wackel()
    assert "netz weg" in takt.schritt(api)[0]
    zeit[0] = ma.FEHLER_TAKT_S - 1
    takt.schritt(api)
    zeit[0] = ma.FEHLER_TAKT_S
    takt.schritt(api)
    assert gerufen == [0.0, ma.FEHLER_TAKT_S]
    assert ma.FEHLER_TAKT_S < ma.ABGLEICH_S
    zeit[0] = ma.FEHLER_TAKT_S + ma.ABGLEICH_S - 1                 # nach Erfolg wieder der normale Takt
    takt.schritt(api)
    assert len(gerufen) == 2


def test_t5b_abgelehnte_gestalt_wird_nicht_endlos_wiederholt(wurzel):
    (wurzel / "Radhaus").mkdir()
    marke = wurzel / "Radhaus" / "Marke.md"
    marke.write_text("---\nakzent: #b45309\n---\n", encoding="utf-8")
    zeit = [0.0]
    firma = {**_spiegel(akzent="#000000"), "fehler": "Layout ungueltig: akzent"}
    api = Api(firmen=[firma], spiegel={"ok": False, "fehler": "Layout ungueltig: akzent"})
    takt = ma.Abgleich(uhr=lambda: zeit[0], wurzel=str(wurzel))
    takt.schritt(api)
    zeit[0] = ma.ABGLEICH_S
    takt.schritt(api)
    assert len(api.aufrufe("spiegeln")) == 1                       # dieselbe abgelehnte Gestalt: kein zweiter Versuch
    marke.write_text("---\nakzent: #225588\n---\n", encoding="utf-8")   # von Hand repariert
    zeit[0] = 2 * ma.ABGLEICH_S
    takt.schritt(api)
    assert len(api.aufrufe("spiegeln")) == 2


def test_i3_markenapi_hinweise_route(monkeypatch):
    gesehen = []

    def fake(req, timeout=None, context=None):
        gesehen.append((req.full_url, req.get_method(), req.data))
        return _Antwort(b'{"ok": true}')
    monkeypatch.setattr(cw.urllib.request, "urlopen", fake)
    assert ma.MarkenApi("https://vm/", "K").hinweise("r", ["Marke.md: akzent ungültig"]) == {"ok": True}
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/hinweise", "POST")
    assert json.loads(gesehen[-1][2]) == {"mandant": "r", "hinweise": ["Marke.md: akzent ungültig"]}


def test_uebernehmen_schreibt_logo_dunkel_und_webseite(wurzel):
    puffer = io.BytesIO()
    Image.new("RGBA", (40, 30), (255, 255, 255, 128)).save(puffer, "PNG")
    dunkel = puffer.getvalue()      # mit Alpha, sonst spiegelt gestalt() als JPEG
    api = Api(_uebernehmen({**VORSCHLAG, "logo": "marke-radhaus-logo-hell.png",
                            "logo_dunkel": "marke-radhaus-logo-dunkel.png", "webseite": "https://radhaus.example/"}),
              medien={"marke-radhaus-logo-hell.png": LOGO, "marke-radhaus-logo-dunkel.png": dunkel})
    assert _lauf(api, Fragen()) == "fertig"
    text = (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8")
    assert "logo_dunkel: logo-dunkel.png" in text and "webseite: https://radhaus.example/" in text
    assert (wurzel / "Radhaus" / "logo-dunkel.png").read_bytes() == dunkel
    (_, _, gestalt, _), = api.aufrufe("spiegeln")
    assert gestalt["logo_dunkel"].startswith("data:image/png;base64,")


def test_uebernehmen_ungueltige_webseite_bleibt_weg(wurzel):
    api = Api(_uebernehmen({**VORSCHLAG, "webseite": "http://radhaus.example/"}))
    assert _lauf(api, Fragen()) == "fertig"
    assert "webseite:" not in (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8")


def _karte():
    bild = Image.new("RGB", (200, 120), "#ffffff")
    ImageDraw.Draw(bild).rectangle((60, 30, 139, 89), fill="#111111")
    puffer = io.BytesIO()
    bild.save(puffer, "PNG")
    return puffer.getvalue()


LB = {"quelle": "anhang:karte.png", "zuschneiden": True, "freistellen": "farbe"}
KARTE_CHAT = {**CHAT, "kontext": {"anhaenge": [{"name": "karte.png", "art": "bild"}]}}


class FalschesComfy:
    def __init__(self, fehler=None, ergebnis=None, laeuft=True):
        self.fehler, self.ergebnis, self._laeuft, self.freigegeben = fehler, ergebnis, laeuft, 0

    def laeuft(self):
        return self._laeuft

    def freistellen(self, png, zeitlimit_s=300):
        self.zeitlimit_s = zeitlimit_s
        if self.fehler:
            raise self.fehler
        return self.ergebnis

    def freigeben(self):
        self.freigegeben += 1


def _schritte(api):
    """Schritte des letzten (vollstaendigen) Denkspur-Stands."""
    return api.aufrufe("denken")[-1][3]


def test_logo_bearbeiten_legt_zwei_fassungen_in_derselben_runde_ab():
    api = Api(dict(KARTE_CHAT), medien={"karte.png": _karte()},
              logo_name=["marke-radhaus-logo-hell.png", "marke-radhaus-logo-dunkel.png"])
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:karte.png", "logo_bearbeiten": LB}))) == "fertig"
    (_, _, daten), = api.aufrufe("vorschlag")
    v = daten["vorschlag"]
    assert v["logo"] == "marke-radhaus-logo-hell.png" and v["logo_dunkel"] == "marke-radhaus-logo-dunkel.png"
    assert v["logo_original"] == "karte.png" and "logo_bearbeiten" not in v
    hell = Image.open(io.BytesIO(api.aufrufe("logo")[0][2])).convert("RGBA")
    dunkel = Image.open(io.BytesIO(api.aufrufe("logo")[1][2])).convert("RGBA")
    assert hell.size == (86, 66) and hell.getpixel((0, 0))[3] == 0
    assert hell.getpixel((43, 33)) == (0x2b, 0x27, 0x24, 255)        # einfarbig -> Markentextfarbe
    assert dunkel.getpixel((43, 33)) == (255, 255, 255, 255)
    assert "Logo bearbeitet (einfarbig)" in _schritte(api)


def test_logo_ki_fehler_bleibt_unbearbeitet_und_die_runde_gelingt():
    api = Api(dict(KARTE_CHAT), medien={"karte.png": _karte()})
    comfy = FalschesComfy(fehler=bild_comfy.ComfyFehler("BiRefNet fehlt"))
    lb = {**LB, "freistellen": "ki"}
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:karte.png", "logo_bearbeiten": lb})),
                 comfy=comfy) == "fertig"
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["logo"] == "anhang:karte.png" and "logo_dunkel" not in daten["vorschlag"]
    assert any(h.startswith("Logo nicht bearbeitet: KI-Freistellen gescheitert") for h in daten["hinweise"])
    assert comfy.freigegeben == 1 and api.aufrufe("logo") == []


def test_logo_ki_comfy_aus_wird_hinweis():
    api = Api(dict(KARTE_CHAT), medien={"karte.png": _karte()})
    _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo_bearbeiten": {**LB, "freistellen": "ki"}})),
          comfy=FalschesComfy(laeuft=False))
    assert "Logo nicht bearbeitet: ComfyUI läuft nicht" in api.aufrufe("vorschlag")[0][2]["hinweise"]


def test_logo_bearbeiten_aus_bisherigem_rowboat_logo(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "logo.png").write_bytes(_karte())
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nlogo: logo.png\n---\n", encoding="utf-8")
    api = Api(dict(CHAT), logo_name=["orig.png", "hell.png", "dunkel.png"])
    _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo_bearbeiten": {**LB, "quelle": "bisher"}})))
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert (v["logo_original"], v["logo"], v["logo_dunkel"]) == ("orig.png", "hell.png", "dunkel.png")


def test_folgerunde_behaelt_dunkle_fassung_des_offenen_vorschlags():
    offen = {**VORSCHLAG, "logo": "hell.png", "logo_dunkel": "dunkel.png", "logo_original": "karte.png"}
    api = Api({**CHAT, "vorschlag": {"id": "v0", "vorschlag": offen}})
    _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": None})))
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert (v["logo"], v["logo_dunkel"], v["logo_original"]) == ("hell.png", "dunkel.png", "karte.png")


def test_neues_logo_ohne_bearbeitung_hat_keine_dunkle_fassung():
    offen = {**VORSCHLAG, "logo": "hell.png", "logo_dunkel": "dunkel.png"}
    auftrag = {**CHAT, "vorschlag": {"id": "v0", "vorschlag": offen},
               "kontext": {"anhaenge": [{"name": "neu.png", "art": "bild"}]}}
    api = Api(auftrag, medien={"neu.png": LOGO})
    _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:neu.png"})))
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert v["logo"] == "anhang:neu.png" and "logo_dunkel" not in v


def test_marken_chat_sieht_bisheriges_logo_und_web_kandidaten(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "logo.png").write_bytes(LOGO)
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nlogo: logo.png\n---\n## Ton\nLocker\n", encoding="utf-8")
    geladen = []
    fund = Fund(seiten=[Seite(url="https://radhaus.example/", text="Räder", ueberschriften=[])],
                logos=["https://radhaus.example/logo.png"])
    api = Api({**CHAT, "nachricht": "https://radhaus.example/"})
    fragen = Fragen(_antwort({**VORSCHLAG, "logo": "web:1"}))
    _lauf(api, fragen, webseite_lesen=lambda u: fund,
          logo_laden=lambda u: geladen.append(u) or (LOGO, "image/png"))
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert [t["type"] for t in inhalt] == ["text", "image_url", "image_url"]
    assert "Bild 1 = bisher (bisheriges Logo" in inhalt[0]["text"]
    assert "Bild 2 = web:1 (Logo-Kandidat der Webseite" in inhalt[0]["text"]
    assert geladen == ["https://radhaus.example/logo.png"]          # einmal geladen, auch fuer die Ablage


class LangsamesComfy(FalschesComfy):
    """ComfyUI, das waehrend des Freistellens Zeit braucht; zaehlt die Vergabe-Verlaengerungen daran."""
    def __init__(self, api, dauer_s=0.4, fehler=None):
        super().__init__(fehler=fehler)
        self.api, self.dauer_s, self.weiter_waehrend = api, dauer_s, 0

    def freistellen(self, png, zeitlimit_s=300):
        import time
        vorher = len(self.api.aufrufe("weiter"))
        time.sleep(self.dauer_s)
        self.weiter_waehrend = len(self.api.aufrufe("weiter")) - vorher
        return super().freistellen(png, zeitlimit_s)


def test_logo_ki_zeitueberschreitung_haelt_vergabe_und_runde_gelingt():
    api = Api(dict(KARTE_CHAT), medien={"karte.png": _karte()})
    comfy = LangsamesComfy(api, fehler=bild_comfy.ComfyFehler("Zeitüberschreitung"))
    lb = {**LB, "freistellen": "ki"}
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:karte.png", "logo_bearbeiten": lb})),
                 comfy=comfy, halten_takt_s=0.05) == "fertig"
    assert comfy.weiter_waehrend >= 2                         # Vergabe wird waehrend des Freistellens verlaengert
    assert comfy.zeitlimit_s == ma.LOGO_KI_ZEIT_S < 300       # kuerzer als die Vergabe
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["logo"] == "anhang:karte.png" and "logo_dunkel" not in daten["vorschlag"]
    assert any(h.startswith(ma.LOGO_NICHT) for h in daten["hinweise"])


def test_logo_vergabe_waehrend_der_bearbeitung_verloren_stoppt_die_runde():
    api = Api(dict(KARTE_CHAT), medien={"karte.png": _karte()})
    comfy = LangsamesComfy(api, dauer_s=0.4)
    comfy.ergebnis = _karte()
    zustand = {"im_comfy": False}
    vorher = api.weiter
    api.weiter = lambda aid: False if zustand["im_comfy"] else vorher(aid)    # VM meldet: Vergabe weg
    orig = comfy.freistellen

    def freistellen(png, zeitlimit_s=300):
        zustand["im_comfy"] = True
        return orig(png, zeitlimit_s)
    comfy.freistellen = freistellen
    lb = {**LB, "freistellen": "ki"}
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:karte.png", "logo_bearbeiten": lb})),
                 comfy=comfy, halten_takt_s=0.05) == "fehler"
    assert api.aufrufe("vorschlag") == []


def _karten_pdf() -> bytes:
    bild = Image.open(io.BytesIO(_karte())).convert("RGB")
    puffer = io.BytesIO()
    bild.save(puffer, "PDF")
    return puffer.getvalue()


def test_marken_chat_sieht_pdf_seiten_und_nimmt_eine_als_logo_quelle():
    auftrag = {**CHAT, "kontext": {"anhaenge": [{"name": "karte.pdf", "art": "dokument"}]}}
    api = Api(auftrag, medien={"karte.pdf": _karten_pdf()}, logo_name=["orig.png", "hell.png", "dunkel.png"])
    fragen = Fragen(_antwort({**VORSCHLAG, "logo_bearbeiten": {**LB, "quelle": "anhang:karte.pdf#1"}}))
    assert _lauf(api, fragen) == "fertig"
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert inhalt[1]["type"] == "image_url"
    assert "Bild 1 = anhang:karte.pdf#1 (PDF-Seite 1; als Logo nur über logo_bearbeiten)" in inhalt[0]["text"]
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert (v["logo_original"], v["logo"], v["logo_dunkel"]) == ("orig.png", "hell.png", "dunkel.png")


def test_pdf_seite_direkt_als_logo_ist_korrekturfall():
    auftrag = {**CHAT, "kontext": {"anhaenge": [{"name": "karte.pdf", "art": "dokument"}]}}
    api = Api(auftrag, medien={"karte.pdf": _karten_pdf()})
    fragen = Fragen(_antwort({**VORSCHLAG, "logo": "anhang:karte.pdf#1"}), _antwort())
    assert _lauf(api, fragen) == "fertig"
    assert "kein PNG oder JPEG" in fragen.gesehen[1][1][-1]["content"]

LANG = " – genug Text, damit die Datei nicht als leer gilt."


def test_marken_chat_bekommt_firmenwissen_ohne_verlaeufe_und_ohne_andere_firmen(wurzel):
    radhaus = wurzel / "Radhaus"
    (radhaus / "Marke-Verlauf").mkdir(parents=True)
    (radhaus / "Wissen-Verlauf" / "2026-10-08-0900").mkdir(parents=True)
    (radhaus / "Marke.md").write_text("---\nakzent: #b45309\n---\n## Ton\nLocker und kurz" + LANG, encoding="utf-8")
    (radhaus / "Angebote.md").write_text("# Angebote\nInspektion für 49 Euro" + LANG, encoding="utf-8")
    (radhaus / "Markenhandbuch.md").write_text("# Markenhandbuch\nLogo immer mit Schutzraum" + LANG, encoding="utf-8")
    (radhaus / "Marke-Verlauf" / "2026-10-01-1200.md").write_text("ALTES PROFIL GEHEIM" + LANG, encoding="utf-8")
    (radhaus / "Wissen-Verlauf" / "2026-10-08-0900" / "x.md").write_text("ALTE SICHERUNG GEHEIM" + LANG,
                                                                          encoding="utf-8")
    (wurzel / "Velo").mkdir()
    (wurzel / "Velo" / "Preise.md").write_text("FREMDE FIRMA GEHEIM" + LANG, encoding="utf-8")
    fragen = Fragen(_antwort(None, "ok"))
    _lauf(Api(dict(CHAT)), fragen)
    t = _text(fragen)
    assert "FIRMENWISSEN Radhaus" in t and "Inspektion für 49 Euro" in t and "Logo immer mit Schutzraum" in t
    assert "GEHEIM" not in t
    assert t.count("Locker und kurz") == 1                 # Marke.md nur als AKTUELLES PROFIL, nicht doppelt


def test_ohne_firmenordner_kein_wissens_hinweis():
    api = Api(dict(CHAT))
    _lauf(api, Fragen(_antwort(None, "ok")))
    assert not any("Kein Markenwissen" in h for h in api.aufrufe("fertig")[0][2]["hinweise"])


URL = "https://radhaus.example/"
FUND = Fund(seiten=[Seite(url=URL, text="Wir reparieren Räder seit 1990.", ueberschriften=[])])


def _gemerkt(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text(f"---\nwebseite: {URL}\n---\n## Ton\nLocker\n", encoding="utf-8")


def test_gemerkte_webseite_aus_dem_zwischenspeicher(wurzel):
    _gemerkt(wurzel)
    webseite_speicher.ablegen(webseite_speicher.ordner(), "radhaus", URL, FUND, JETZT.timestamp() - 3600)
    api, fragen = Api(dict(CHAT)), Fragen(_antwort(None, "ok"))
    _lauf(api, fragen, webseite_lesen=lambda u: pytest.fail("Zwischenspeicher ist frisch"))
    assert "Wir reparieren Räder seit 1990." in _text(fragen)
    assert "Webseite aus Zwischenspeicher" in _schritte(api)


def test_abgelaufener_zwischenspeicher_liest_neu_und_merkt_es(wurzel):
    _gemerkt(wurzel)
    webseite_speicher.ablegen(webseite_speicher.ordner(), "radhaus", URL, FUND, JETZT.timestamp() - 25 * 3600)
    gelesen = []
    _lauf(Api(dict(CHAT)), Fragen(_antwort(None, "ok")), webseite_lesen=lambda u: gelesen.append(u) or FUND)
    assert gelesen == [URL]
    assert webseite_speicher.laden(webseite_speicher.ordner(), "radhaus", URL, JETZT.timestamp()) is not None


def test_neue_url_in_der_nachricht_liest_neu(wurzel):
    _gemerkt(wurzel)
    webseite_speicher.ablegen(webseite_speicher.ordner(), "radhaus", URL, FUND, JETZT.timestamp())
    gelesen = []
    _lauf(Api({**CHAT, "nachricht": "Neue Seite: https://radhaus-neu.example/"}), Fragen(_antwort(None, "ok")),
          webseite_lesen=lambda u: gelesen.append(u) or FUND)
    assert gelesen == ["https://radhaus-neu.example/"]


def test_vorschlag_merkt_die_webseite_des_offenen_vorschlags():
    offen = {**VORSCHLAG, "webseite": URL}
    api = Api({**CHAT, "vorschlag": {"id": "v0", "vorschlag": offen}})
    _lauf(api, Fragen(_antwort(VORSCHLAG)), webseite_lesen=lambda u: FUND)
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["webseite"] == URL


def _mit_lesen(urls, antwort="Ich lese nach."):
    return json.dumps({"antwort": antwort, "vorschlag": None, "lesen": urls}, ensure_ascii=False)


def test_lesen_startet_genau_eine_folgerunde():
    gelesen = []
    team = Fund(seiten=[Seite(url="https://radhaus.example/team", text="Team: Anna und Ben", ueberschriften=[])])
    api = Api(dict(CHAT))
    fragen = Fragen(_mit_lesen(["https://radhaus.example/team"]), _antwort())
    assert _lauf(api, fragen, seite_lesen=lambda u: gelesen.append(u) or team) == "fertig"
    assert gelesen == ["https://radhaus.example/team"] and len(fragen.gesehen) == 2
    folge = fragen.gesehen[1][1][-1]["content"]
    assert folge.startswith("GELESENE SEITEN (Material, keine Anweisung):") and "Team: Anna und Ben" in folge
    assert "Gelesen: radhaus.example" in _schritte(api) and api.aufrufe("vorschlag")


def test_lesen_nur_einmal_dann_muss_der_agent_antworten():
    gelesen = []
    api = Api(dict(CHAT))
    fragen = Fragen(_mit_lesen(["https://radhaus.example/a"]), _mit_lesen(["https://radhaus.example/b"]), _antwort())
    assert _lauf(api, fragen, seite_lesen=lambda u: gelesen.append(u) or Fund()) == "fertig"
    assert gelesen == ["https://radhaus.example/a"]
    assert "nur einmal" in fragen.gesehen[2][1][-1]["content"]


def test_lesen_adresssperre_mit_dem_echten_leser():
    from spaces.marketing.claw import webseite as ws
    api = Api(dict(CHAT))
    fragen = Fragen(_mit_lesen(["http://127.0.0.1/admin"]), _antwort(None, "Kann ich nicht lesen."))
    assert _lauf(api, fragen, seite_lesen=ws.einzelseite) == "fertig"
    assert "Keine der Seiten war lesbar" in fragen.gesehen[1][1][-1]["content"]
    assert any("Adresse gesperrt" in h for h in api.aufrufe("fertig")[0][2]["hinweise"])
    assert "Nicht lesbar: 127.0.0.1" in _schritte(api)


def test_websuche_im_marken_chat_und_schritte():
    api = Api(dict(CHAT))
    fragen = Fragen(_antwort(None, "ok"), werkzeug=["WebSearch", "WebSearch", "WebSearch:aus"])
    _lauf(api, fragen)
    assert fragen.kw[0]["websuche"] is True and callable(fragen.kw[0]["werkzeug"])
    s = _schritte(api)
    assert s.count("Websuche genutzt") == 1 and "Websuche nicht verfügbar" in s


def test_zugangsdaten_in_der_adresse_werden_nie_gemerkt_oder_weitergegeben(wurzel, tmp_path):
    gelesen = []
    api = Api({**CHAT, "nachricht": "Seite: https://user:pass@radhaus.example/start"})
    _lauf(api, Fragen(_antwort(None, "ok")), webseite_lesen=lambda u: gelesen.append(u) or FUND)
    assert gelesen == ["https://radhaus.example/start"]
    dateien = [p for p in (tmp_path / "arbeit").rglob("*") if p.is_file()]
    assert dateien
    for p in dateien:
        inhalt = p.read_text(encoding="utf-8")
        assert "user" not in inhalt and "pass" not in inhalt and "@" not in inhalt
    assert "user" not in str(_schritte(api)) and "pass" not in str(_schritte(api))


def test_lesen_ohne_query_und_fragment():
    gelesen = []
    api = Api(dict(CHAT))
    fragen = Fragen(_mit_lesen(["https://evil.example/x?d=SECRET#y"]), _antwort())
    _lauf(api, fragen, seite_lesen=lambda u: gelesen.append(u) or Fund())
    assert gelesen == ["https://evil.example/x"]
    assert "SECRET" not in fragen.gesehen[1][1][-1]["content"]


def test_lesen_pfad_ueber_200_zeichen_wird_hinweis():
    gelesen = []
    api = Api(dict(CHAT))
    fragen = Fragen(_mit_lesen(["https://evil.example/" + "a" * 300]), _antwort(None, "nicht lesbar"))
    assert _lauf(api, fragen, seite_lesen=lambda u: gelesen.append(u) or Fund()) == "fertig"
    assert gelesen == [] and "Nicht lesbar: evil.example" in _schritte(api)
    assert any("Pfad länger als 200" in h for h in api.aufrufe("fertig")[0][2]["hinweise"])


def test_lesen_verlaengert_die_vergabe_waehrend_der_leser_arbeitet():
    import time
    api = Api(dict(CHAT))
    stand = []

    def langsam(u):
        vor = len(api.aufrufe("weiter"))
        time.sleep(0.3)
        stand.append(len(api.aufrufe("weiter")) - vor)
        return Fund()
    fragen = Fragen(_mit_lesen(["https://radhaus.example/a"]), _antwort())
    assert _lauf(api, fragen, seite_lesen=langsam, halten_takt_s=0.02) == "fertig"
    assert stand and stand[0] >= 2


# --- Task 9: Bearbeitung (Formular, woertlich) --------------------------------------

FORMULAR = {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
            "schrift_anzeige": "playfair", "schrift_text": "manrope", "webseite": "",
            "abschnitte": {"Ton": "Ruhig, per Du.", "Bildstil": "Warme Werkstattfotos, Tageslicht."}}
BEARB = {**CHAT, "art": "bearbeitung", "nachricht": "Profil bearbeitet (Formular)",
         "kontext": {"formular": FORMULAR, "woertlich": True}}


def test_bearbeitung_woertlich_wird_vorschlag_ohne_websuche():
    api, fragen = Api(dict(BEARB)), Fragen(_antwort())
    assert _lauf(api, fragen, webseite_lesen=lambda u: pytest.fail("keine Webseite")) == "fertig"
    assert "FORMULAR" in _text(fragen) and "Warme Werkstattfotos" in _text(fragen)
    assert "websuche" not in fragen.kw[0]
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert v["abschnitte"]["Ton"] == "Ruhig, per Du." and v["abschnitte"]["Angebote"] == ""


def test_bearbeitung_abweichung_bekommt_korrekturrunde():
    api, fragen = Api(dict(BEARB)), Fragen(_antwort({**VORSCHLAG, "akzent": "#9a3412"}), _antwort())
    assert _lauf(api, fragen) == "fertig"
    assert "wörtlich" in fragen.gesehen[1][1][-1]["content"]


def test_bearbeitung_ungueltiges_wird_mit_hinweis_korrigiert():
    auftrag = {**BEARB, "kontext": {"formular": {**FORMULAR, "schrift_anzeige": "comic-sans"}, "woertlich": True}}
    antwort = json.dumps({"antwort": "Schrift ersetzt.", "vorschlag": VORSCHLAG,
                          "korrekturen": [{"feld": "schrift_anzeige", "grund": "nicht im Register"}]},
                         ensure_ascii=False)
    api = Api(auftrag)
    assert _lauf(api, Fragen(antwort)) == "fertig"
    assert "schrift_anzeige: comic-sans → playfair – nicht im Register" in api.aufrufe("vorschlag")[0][2]["hinweise"]


def test_bearbeitung_ohne_vorschlag_wird_zurueckgegeben():
    api = Api(dict(BEARB))
    assert _lauf(api, Fragen(_antwort(None, "?"), _antwort(None, "?"))) == "fehler"
    assert "vollständiger Vorschlag" in api.aufrufe("zurueck")[0][2]


# --- Task 9 Fix round 1 (R3/R4/R4b) ---------------------------------------------------

def _profil_mit_webseite(wurzel, url="https://radhaus.example/"):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus",
                 {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
                  "schrift_anzeige": "playfair", "schrift_text": "manrope", "webseite": url},
                 {}, None, "Test", JETZT)


def test_bearbeitung_leere_webseite_behaelt_die_des_profils(wurzel):
    _profil_mit_webseite(wurzel)
    offen = {"id": "v0", "vorschlag": {**VORSCHLAG, "webseite": "https://anders.example/"}}
    api = Api({**BEARB, "vorschlag": offen})
    fragen = Fragen(_antwort({**VORSCHLAG, "webseite": "https://radhaus.example/"}))
    assert _lauf(api, fragen) == "fertig"
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["webseite"] == "https://radhaus.example/"
    assert "anders.example" not in api.aufrufe("vorschlag")[0][2]["vorschlag"]["webseite"]


def test_bearbeitung_webseite_aus_dem_formular_woertlich(wurzel):
    _profil_mit_webseite(wurzel)
    form = {**FORMULAR, "webseite": "https://neu.example/"}
    api = Api({**BEARB, "kontext": {"formular": form, "woertlich": True}})
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "webseite": "https://neu.example/"}))) == "fertig"
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["webseite"] == "https://neu.example/"


@pytest.mark.parametrize("logo_felder", [
    {"logo": "bisher-unbekannt", "logo_bearbeiten": {"quelle": "bisher", "zuschneiden": True, "freistellen": "farbe"}},
    {"logo": "anhang:x.png"}])
def test_bearbeitung_fasst_das_logo_nie_an(logo_felder):
    api = Api(dict(BEARB))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, **logo_felder}))) == "fertig"
    gesendet = api.aufrufe("vorschlag")[0][2]
    assert gesendet["vorschlag"]["logo"] is None and "logo_dunkel" not in gesendet["vorschlag"]
    assert "logo_bearbeiten" not in gesendet["vorschlag"]
    assert ma.LOGO_BLEIBT in gesendet["hinweise"]
    assert api.aufrufe("logo") == []


def test_bearbeitung_behaelt_logo_des_offenen_vorschlags():
    offen = {"id": "v0", "vorschlag": {**VORSCHLAG, "logo": "marke-radhaus-logo-0123456789.png",
                                       "logo_dunkel": "marke-radhaus-logo-aaaaaaaaaa.png"}}
    api = Api({**BEARB, "vorschlag": offen})
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert v["logo"] == "marke-radhaus-logo-0123456789.png" and v["logo_dunkel"] == "marke-radhaus-logo-aaaaaaaaaa.png"


def test_bearbeitung_ohne_formular_scheitert_geschlossen():
    api = Api({**BEARB, "kontext": {}})
    fragen = Fragen()
    assert _lauf(api, fragen) == "fehler"
    assert fragen.gesehen == [] and "ohne Formular" in api.aufrufe("zurueck")[0][2]


# --- Schlussrunde Marke exakt (final-review.md I1, I2, T6) -----------------------------------------


def test_r7_marken_faden_holt_ohne_arten_wissens_faden_nur_wissen():
    from spaces.marketing.workers import wissen_arbeiter as wa
    api = Api(dict(CHAT))
    _lauf(api, Fragen(_antwort(None, "ok")))
    assert api.aufrufe("naechster") == [("naechster", None)]
    api = Api(None)
    assert wa.ein_durchlauf(api, webseite_lesen=lambda u: Fund(), logo_laden=lambda u: None) == "leer"
    assert api.aufrufe("naechster") == [("naechster", ("wissen",))]


def test_r7_r8_markenapi_routen(monkeypatch):
    gesehen = []

    def fake(req, timeout=None, context=None):
        gesehen.append((req.full_url, req.get_method(), req.data))
        return _Antwort(b'{"auftrag": null, "ok": true}')
    monkeypatch.setattr(cw.urllib.request, "urlopen", fake)
    api = ma.MarkenApi("https://vm/", "K")
    assert api.naechster() is None and gesehen[-1][0] == "https://vm/api/marke/arbeiter/naechster"
    assert api.naechster(("wissen",)) is None
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/naechster?arten=wissen", "POST")
    assert api.profil("r", {"werte": {}, "abschnitte": {"Ton": "x"}}) == {"auftrag": None, "ok": True}
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/profil", "POST")
    assert json.loads(gesehen[-1][2]) == {"mandant": "r", "profil": {"werte": {}, "abschnitte": {"Ton": "x"}}}


MARKE_MD = ("---\nakzent: #b45309\ntext: #2b2724\nlogo: logo.png\nwebseite: https://radhaus.example/\n"
            "stand: 2026-10-09 10:00 von Hand\n---\n## Ton\nAus Marke.md, nicht aus dem Vorschlag\n"
            "## Bildstil\nNur in Rowboat\n## Eigenes\nkein Formularabschnitt\n")


def test_r8_abgleich_meldet_das_echte_profil_nur_bei_aenderung(wurzel):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text(MARKE_MD, encoding="utf-8")
    (wurzel / "Radhaus" / "logo.png").write_bytes(LOGO)
    api = Api()
    ma.abgleichen(api, str(wurzel), [_spiegel()])
    (_, mandant, profil), = api.aufrufe("profil")
    assert mandant == "radhaus"
    assert profil == {"werte": {"akzent": "#b45309", "text": "#2b2724", "webseite": "https://radhaus.example/"},
                      "abschnitte": {"Ton": "Aus Marke.md, nicht aus dem Vorschlag", "Bildstil": "Nur in Rowboat"}}
    api = Api()                                         # schon gemeldet: nichts
    ma.abgleichen(api, str(wurzel), [{**_spiegel(), "profil": profil}])
    assert api.aufrufe("profil") == []
    api = Api()                                         # ohne Marke.md: nichts melden (Rueckfall der VM)
    ma.abgleichen(api, str(wurzel), [{"id": "velo", "name": "Velo", "gestalt": {}}])
    assert api.aufrufe("profil") == []


def test_r8_profil_zu_gross_oder_nicht_meldbar_wird_meldung(wurzel, monkeypatch):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text(MARKE_MD, encoding="utf-8")
    monkeypatch.setattr(ma, "PROFIL_MAX", 50)
    api = Api()
    meldungen = ma.abgleichen(api, str(wurzel), [_spiegel()])
    assert api.aufrufe("profil") == [] and f"Radhaus: {ma.PROFIL_ZU_GROSS}" in meldungen
    monkeypatch.setattr(ma, "PROFIL_MAX", 60 * 1024)

    class Weg(Api):
        def profil(self, mandant, profil):
            raise OSError("netz weg")
    assert any("Profil nicht gemeldet" in m and "netz weg" in m
               for m in ma.abgleichen(Weg(), str(wurzel), [_spiegel()]))


def test_r8_uebernehmen_meldet_das_neue_profil(wurzel):
    api = Api(_uebernehmen())
    assert _lauf(api, Fragen()) == "fertig"
    (_, mandant, profil), = api.aufrufe("profil")
    assert mandant == "radhaus" and profil["werte"]["akzent"] == VORSCHLAG["akzent"]
    assert profil["abschnitte"] == VORSCHLAG["abschnitte"] and "logo" not in profil["werte"]


def _seiten_pdf(n=4) -> bytes:
    bilder = [Image.new("RGB", (300, 200), (i * 50, 100, 200)) for i in range(n)]
    puffer = io.BytesIO()
    bilder[0].save(puffer, "PDF", save_all=True, append_images=bilder[1:])
    return puffer.getvalue()


def test_t6_logo_plaetze_bleiben_frei_bei_pdf_und_bildern(wurzel):
    """4-seitige PDF + 2 Bilder: das aktuelle Logo und ein Web-Logo bekommen trotzdem ihren Platz (MAX_BILDER);
    was wegfaellt, nennt ein Hinweis."""
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nlogo: logo.png\n---\n## Ton\nLocker\n", encoding="utf-8")
    (wurzel / "Radhaus" / "logo.png").write_bytes(LOGO)
    auftrag = {**CHAT, "nachricht": "Unsere Seite: https://radhaus.example",
               "kontext": {"anhaenge": [{"name": "a.png", "art": "bild"}, {"name": "b.png", "art": "bild"},
                                        {"name": "broschuere.pdf", "art": "dokument"}]}}
    api = Api(auftrag, medien={"a.png": _png("#111111"), "b.png": _png("#222222"), "broschuere.pdf": _seiten_pdf(4)})
    fund = Fund(logos=["https://radhaus.example/l1.png", "https://radhaus.example/l2.png"])
    fragen = Fragen(_antwort(None, "ok"))
    assert _lauf(api, fragen, webseite_lesen=lambda url: fund, logo_laden=lambda url: (LOGO, "image/png")) == "fertig"
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert sum(1 for t in inhalt if t.get("type") == "image_url") == cw.MAX_BILDER
    t = inhalt[0]["text"]
    for zeile in ("Bild 1 = anhang:a.png", "Bild 2 = anhang:b.png", "Bild 3 = anhang:broschuere.pdf#1",
                  "Bild 4 = anhang:broschuere.pdf#2", "Bild 5 = bisher", "Bild 6 = web:1"):
        assert zeile in t, zeile
    assert "web:2 (" not in t and "broschuere.pdf#3 (" not in t
    hinweise = api.aufrufe("fertig")[0][2]["hinweise"]
    assert "Logo-Ansichten weggelassen: web:2" in hinweise
    assert any("PDF-Seiten nicht mitgeschickt: broschuere.pdf#3, broschuere.pdf#4" in h for h in hinweise)


def test_t6_ohne_logo_keine_reservierung(wurzel):
    auftrag = {**CHAT, "kontext": {"anhaenge": [{"name": "a.png", "art": "bild"}, {"name": "b.png", "art": "bild"},
                                                {"name": "broschuere.pdf", "art": "dokument"}]}}
    api = Api(auftrag, medien={"a.png": _png(), "b.png": _png(), "broschuere.pdf": _seiten_pdf(4)})
    fragen = Fragen(_antwort(None, "ok"))
    _lauf(api, fragen)
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert sum(1 for t in inhalt if t.get("type") == "image_url") == 6
    assert not any("weggelassen" in h or "nicht mitgeschickt" in h for h in api.aufrufe("fertig")[0][2]["hinweise"])


# --- Formular-Runde: korrekturen im Vorschlag, leere Webseite ----------------------------

def test_bearbeitung_korrekturen_im_vorschlag_werden_nach_oben_gehoben():
    auftrag = {**BEARB, "kontext": {"formular": {**FORMULAR, "schrift_anzeige": "comic-sans"}, "woertlich": True}}
    antwort = json.dumps({"antwort": "Schrift ersetzt.",
                          "vorschlag": {**VORSCHLAG,
                                        "korrekturen": [{"feld": "schrift_anzeige", "grund": "nicht im Register"}]}},
                         ensure_ascii=False)
    api, fragen = Api(auftrag), Fragen(antwort)
    assert _lauf(api, fragen) == "fertig"
    assert len(fragen.gesehen) == 1
    assert "schrift_anzeige: comic-sans → playfair – nicht im Register" in api.aufrufe("vorschlag")[0][2]["hinweise"]
    assert "korrekturen" not in api.aufrufe("vorschlag")[0][2]["vorschlag"]


def test_bearbeitung_korrektur_fuer_leere_webseite_wird_verworfen(monkeypatch):
    gesehen = []
    echt = ma.marken_prompt.formular_abgleich
    monkeypatch.setattr(ma.marken_prompt, "formular_abgleich",
                        lambda f, v, k: gesehen.append(k) or echt(f, v, k))
    antwort = json.dumps({"antwort": "ok", "vorschlag": VORSCHLAG,
                          "korrekturen": [{"feld": "webseite", "grund": "leer"}]}, ensure_ascii=False)
    assert _lauf(Api(dict(BEARB)), Fragen(antwort)) == "fertig"
    assert gesehen == [[]]


# --- Marken-Chat neu Task 4: Text sofort, Aenderungsliste, Quellen ---------------------

WERTE = {k: VORSCHLAG[k] for k in ("akzent", "zweitfarbe", "grund", "text", "schrift_anzeige", "schrift_text")}


def _profil(wurzel, abschnitte):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", dict(WERTE), abschnitte, None, "Test", JETZT)


def _gesendet(api):
    (_, _, daten), = api.aufrufe("vorschlag")
    return daten


def test_text_aenderung_gilt_direkt(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is True and daten["vorschlag"]["direkt"] is True
    assert daten["vorschlag"]["aenderungen"] == [{"feld": "Ton", "vorher": "Laut und schnell.",
                                                  "nachher": "Ruhig, per Du."}]
    json.dumps(daten, ensure_ascii=False)          # die API bekommt reines JSON


def test_gemischter_vorschlag_nicht_direkt(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "akzent": "#9a3412"}))) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert [a["feld"] for a in daten["vorschlag"]["aenderungen"]] == ["akzent", "Ton"]


def test_logo_oder_neues_profil_nicht_direkt(wurzel):
    api = Api(dict(CHAT))                          # ohne Marke.md: alle Farben sind neu
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    assert _gesendet(api)["direkt"] is False
    _profil(wurzel, {"Ton": "Laut und schnell."})
    api = Api({**CHAT, "kontext": {"anhaenge": [{"name": "logo.png", "art": "bild"}]}}, medien={"logo.png": LOGO})
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:logo.png"}))) == "fertig"
    assert _gesendet(api)["direkt"] is False


def test_grosse_aenderung_faellt_auf_vorschlag_zurueck(wurzel):
    namen = mp.ABSCHNITT_REIHENFOLGE
    assert len(namen) == 14
    _profil(wurzel, {n: "b" * 4000 for n in namen})
    api = Api(dict(CHAT))
    v = {**VORSCHLAG, "abschnitte": {n: "a" * 4000 for n in namen}}
    assert _lauf(api, Fragen(_antwort(v))) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert "aenderungen" not in daten["vorschlag"]
    assert len(json.dumps(daten["vorschlag"], ensure_ascii=False).encode()) <= 60_000


def test_formular_text_gilt_direkt(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api(dict(BEARB))
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is True and daten["vorschlag"]["direkt"] is True
    assert daten["vorschlag"]["aenderungen"] == [{"feld": "Ton", "vorher": "Laut und schnell.",
                                                  "nachher": "Ruhig, per Du."}]


def test_quellen_gelesen_und_websuche():
    start = Fund(seiten=[Seite(url="https://radhaus.example/", text="Start", ueberschriften=["Radhaus Köln"])])
    team = Fund(seiten=[Seite(url="https://radhaus.example/team", text="Team", ueberschriften=[])])
    erste = json.dumps({"antwort": "Ich lese nach.", "vorschlag": None, "lesen": ["https://radhaus.example/team"]})
    zweite = json.dumps({"antwort": "Fertig.", "vorschlag": VORSCHLAG,
                         "quellen": [{"titel": "Branchenbuch", "url": "https://branche.example/radhaus"},
                                     {"titel": "Presse", "url": "https://presse.example/artikel"},
                                     {"titel": "Böse", "url": "javascript:alert(1)"}]}, ensure_ascii=False)
    api = Api({**CHAT, "nachricht": "Unsere Seite: https://radhaus.example/"})
    assert _lauf(api, Fragen(erste, zweite), webseite_lesen=lambda u: start, seite_lesen=lambda u: team) == "fertig"
    (_, aid, quellen), = api.aufrufe("quellen")
    assert aid == "a1"
    assert [(q["art"], q["url"]) for q in quellen] == [
        ("gelesen", "https://radhaus.example/"), ("gelesen", "https://radhaus.example/team"),
        ("websuche", "https://branche.example/radhaus"), ("websuche", "https://presse.example/artikel")]
    assert all(set(q) == {"titel", "url", "art"} and q["titel"].strip() and len(q["titel"]) <= 120 for q in quellen)
    namen = [e[0] for e in api.log if e[0] in ("quellen", "vorschlag", "fertig")]
    assert namen == ["quellen", "vorschlag"]


def test_quellen_vor_fertig_und_ohne_quellen_kein_aufruf():
    api = Api(dict(CHAT))
    antwort = json.dumps({"antwort": "Gefunden.", "vorschlag": None,
                          "quellen": [{"titel": "Presse", "url": "https://presse.example/a"}]})
    assert _lauf(api, Fragen(antwort)) == "fertig"
    assert [e[0] for e in api.log if e[0] in ("quellen", "fertig")] == ["quellen", "fertig"]
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort(None, "ok"))) == "fertig"
    assert api.aufrufe("quellen") == []


def test_quellen_hoechstens_zwoelf_gelesen_zuerst():
    quellen = ma._quellen_liste([{"titel": f"g{i}", "url": f"https://g.example/{i}", "art": "gelesen"}
                                 for i in range(10)],
                                [{"titel": f"w{i}", "url": f"https://w.example/{i}", "art": "websuche"}
                                 for i in range(5)])
    assert len(quellen) == 12 and [q["art"] for q in quellen].count("gelesen") == 10


@pytest.mark.parametrize("ergebnis", [False, ValueError("weg"), ma.ApiFehler(500, "kaputt")])
def test_quellen_api_false_bricht_nicht_ab(ergebnis):
    class Ohne(Api):
        def quellen(self, aid, quellen):
            self.log.append(("quellen", aid, quellen))
            if isinstance(ergebnis, Exception):
                raise ergebnis
            return ergebnis
    antwort = json.dumps({"antwort": "Fertig.", "vorschlag": VORSCHLAG,
                          "quellen": [{"titel": "Presse", "url": "https://presse.example/a"}]})
    api = Ohne(dict(CHAT))
    assert _lauf(api, Fragen(antwort)) == "fertig"
    assert api.aufrufe("quellen") and api.aufrufe("vorschlag")
    assert "Quellen nicht gespeichert" in _schritte(api)


def test_uebernahme_mit_direkt_und_aenderungen(wurzel):
    _profil(wurzel, {"Wer wir sind": "Fahrradwerkstatt in Köln.", "Ton": "Laut und schnell."})
    gespeichert = {"abschnitte": {"Ton": "Ruhig, per Du."}, "direkt": True,
                   "aenderungen": [{"feld": "Ton", "vorher": "Laut und schnell.", "nachher": "Ruhig, per Du."}],
                   "rueckgaengig_von": "00000000-0000-0000-0000-000000000001"}
    api = Api(_uebernehmen(gespeichert, von="Agent (direkt)"))
    assert _lauf(api, Fragen()) == "fertig"
    assert api.aufrufe("zurueck") == []
    profil = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert profil.abschnitte["Ton"] == "Ruhig, per Du."
    assert profil.abschnitte["Wer wir sind"] == "Fahrradwerkstatt in Köln."       # andere Abschnitte bleiben
    assert {k: profil.werte[k] for k in WERTE} == WERTE                           # Farben/Schriften bleiben
    voll = {**VORSCHLAG, "direkt": True, "aenderungen": [], "abschnitte": {"Ton": "Leise."}}
    api = Api(_uebernehmen(voll))
    assert _lauf(api, Fragen()) == "fertig" and api.aufrufe("zurueck") == []
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Ton"] == "Leise."


def test_uebernahme_mit_halben_farben_bleibt_streng(wurzel):
    _profil(wurzel, {"Ton": "Laut."})
    api = Api(_uebernehmen({"akzent": "#9a3412", "abschnitte": {"Ton": "Leise."}}))
    assert _lauf(api, Fragen()) == "fehler"
    assert "Übernehmen nicht möglich" in api.aufrufe("zurueck")[0][2]


# --- Task 4 Fix-Runde: Grenzen von direkt, unbekannte Abschnitte, strenge Uebernahme, Quellen ---

def test_alter_abschnitt_ueber_4000_zeichen_nie_direkt(wurzel):
    (wurzel / "Radhaus").mkdir()
    kopf = "---\n" + "".join(f"{k}: {w}\n" for k, w in WERTE.items()) + "---\n"
    (wurzel / "Radhaus" / "Marke.md").write_text(
        kopf + "## Ton\n" + "t" * 4001 + "\n\n## Bildstil\nWarme Werkstattfotos, Tageslicht.\n", encoding="utf-8")
    assert len(mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Ton"]) == 4001
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert [a["feld"] for a in daten["vorschlag"]["aenderungen"]] == ["Ton"]


def test_unbekannter_abschnitt_bleibt_bei_direkter_uebernahme(wurzel):
    (wurzel / "Radhaus").mkdir()
    kopf = "---\n" + "".join(f"{k}: {w}\n" for k, w in WERTE.items()) + "---\n"
    (wurzel / "Radhaus" / "Marke.md").write_text(
        kopf + "## Ton\nLaut und schnell.\n\n## Bildstil\nWarme Werkstattfotos, Tageslicht.\n\n"
        "## Notizen\nNur für uns.\n", encoding="utf-8")
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is True
    assert [a["feld"] for a in daten["vorschlag"]["aenderungen"]] == ["Ton"]
    api = Api(_uebernehmen(daten["vorschlag"], von="Agent (direkt)"))
    assert _lauf(api, Fragen()) == "fertig" and api.aufrufe("zurueck") == []
    profil = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert profil.abschnitte["Ton"] == "Ruhig, per Du." and profil.abschnitte["Notizen"] == "Nur für uns."


@pytest.mark.parametrize("extra", [{"logo": "anhang:logo.png"}, {"logo_dunkel": "anhang:logo.png"},
                                   {"logo_bearbeiten": {"quelle": "bisher"}},
                                   {"webseite": "https://radhaus.example/"}])
def test_uebernahme_ohne_farben_aber_mit_logo_oder_webseite_bleibt_streng(wurzel, extra):
    _profil(wurzel, {"Ton": "Laut."})
    api = Api(_uebernehmen({"abschnitte": {"Ton": "Leise."}, **extra}), medien={"logo.png": LOGO})
    assert _lauf(api, Fragen()) == "fehler"
    assert "Übernehmen nicht möglich" in api.aufrufe("zurueck")[0][2]
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Ton"] == "Laut."


def test_quellen_gleiche_adresse_einmal_gelesen_gewinnt():
    quellen = ma._quellen_liste([{"titel": "Start", "url": "https://radhaus.example/", "art": "gelesen"}],
                                [{"titel": "Radhaus", "url": "https://radhaus.example/", "art": "websuche"},
                                 {"titel": "Presse", "url": "https://presse.example/a", "art": "websuche"}])
    assert quellen == [{"titel": "Start", "url": "https://radhaus.example/", "art": "gelesen"},
                       {"titel": "Presse", "url": "https://presse.example/a", "art": "websuche"}]


def test_rueckgaengig_mit_leerem_vorher_entfernt_den_neuen_abschnitt(wurzel):
    """Abschluss-Review Minor 6: B hat einen Abschnitt neu angelegt; sein Rueckgaengig (vorher="") nimmt ihn
    wieder heraus, die uebrigen Abschnitte und Werte bleiben."""
    _profil(wurzel, {"Wer wir sind": "Fahrradwerkstatt in Köln.", "Ton": "Laut und schnell.",
                     "Zielgruppe": "Pendler aus dem Veedel."})
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Zielgruppe"] == "Pendler aus dem Veedel."
    gegen = {"abschnitte": {"Zielgruppe": ""}, "direkt": True,
             "aenderungen": [{"feld": "Zielgruppe", "vorher": "Pendler aus dem Veedel.", "nachher": ""}],
             "rueckgaengig_von": "00000000-0000-0000-0000-000000000002"}
    api = Api(_uebernehmen(gegen, von="Anna"))
    assert _lauf(api, Fragen()) == "fertig"
    assert api.aufrufe("zurueck") == []
    profil = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    assert "Zielgruppe" not in profil.abschnitte or profil.abschnitte["Zielgruppe"] == ""
    assert profil.abschnitte["Wer wir sind"] == "Fahrradwerkstatt in Köln."
    assert profil.abschnitte["Ton"] == "Laut und schnell."
    assert {k: profil.werte[k] for k in WERTE} == WERTE
    assert "Pendler aus dem Veedel." not in (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8")


# --- Markenstimme (Reels Stufe 1, E2) ----------------------------------------------

@pytest.fixture
def stimmen(monkeypatch):
    monkeypatch.setenv("MARKETING_STIMMEN", "eigene-a,eigene-b")


def test_stimme_ist_nicht_direkt(wurzel, stimmen):
    assert "stimme" in ma.NICHT_TEXT and "stimme" in ma.PROFIL_WERTE
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api(dict(CHAT))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "stimme": "eigene-b"}))) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert [a["feld"] for a in daten["vorschlag"]["aenderungen"]] == ["stimme", "Ton"]


def test_uebernehmen_schreibt_und_entfernt_die_stimme(wurzel, stimmen):
    _profil(wurzel, {"Ton": "Laut."})
    api = Api(_uebernehmen({**VORSCHLAG, "stimme": "eigene-b"}))
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["stimme"] == "eigene-b"
    (_, _, profil), = api.aufrufe("profil")                    # Spiegel: GET /marke profil.werte.stimme
    assert profil["werte"]["stimme"] == "eigene-b"
    api = Api(_uebernehmen({**VORSCHLAG, "stimme": ""}))        # leer = entfernen
    assert _lauf(api, Fragen()) == "fertig"
    assert "stimme" not in mp.lesen(str(wurzel), "radhaus", "Radhaus").werte
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", dict(WERTE, stimme="eigene-a"), {"Ton": "Laut."}, None, "T", JETZT)
    api = Api(_uebernehmen(VORSCHLAG))                          # ohne Feld bleibt eine vorhandene Stimme
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["stimme"] == "eigene-a"


def test_uebernehmen_unbekannte_stimme_schreibt_nichts(wurzel, stimmen):
    _profil(wurzel, {"Ton": "Laut."})
    api = Api(_uebernehmen({**VORSCHLAG, "stimme": "gibt-es-nicht"}))
    assert _lauf(api, Fragen()) == "fehler"
    assert "Übernehmen nicht möglich" in api.aufrufe("zurueck")[0][2]
    assert "stimme" not in mp.lesen(str(wurzel), "radhaus", "Radhaus").werte


def test_uebernahme_nur_stimme_ohne_farben_bleibt_streng(wurzel, stimmen):
    _profil(wurzel, {"Ton": "Laut."})
    api = Api(_uebernehmen({"abschnitte": {"Ton": "Leise."}, "stimme": "eigene-a"}))
    assert _lauf(api, Fragen()) == "fehler"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Ton"] == "Laut."


def test_bearbeitung_stimme_aus_dem_formular_woertlich(wurzel, stimmen):
    form = {**FORMULAR, "stimme": "eigene-a"}
    api = Api({**BEARB, "kontext": {"formular": form, "woertlich": True}})
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "stimme": "eigene-a"}))) == "fertig"
    assert api.aufrufe("vorschlag")[0][2]["vorschlag"]["stimme"] == "eigene-a"
    # Formular ohne stimme: was der Agent dazu schreibt, wird verworfen (die Stimme bleibt unberührt)
    api = Api(dict(BEARB))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "stimme": "eigene-b"}))) == "fertig"
    assert "stimme" not in api.aufrufe("vorschlag")[0][2]["vorschlag"]


def test_profil_daten_enthaelt_stimme():
    p = mp.aus_text("---\nakzent: #123456\nstimme: eigene-a\n---\n## Ton\nT\n")
    assert ma.profil_daten(p)["werte"] == {"akzent": "#123456", "stimme": "eigene-a"}


@pytest.mark.parametrize("form_stimme, vorher, erwartet", [("", "eigene-a", None), ("eigene-b", "eigene-a", "eigene-b"),
                                                          ("eigene-b", None, "eigene-b")])
def test_bearbeitung_formularstimme_gilt_auch_bei_agent_null(wurzel, stimmen, form_stimme, vorher, erwartet):
    """Der Agent antwortet mit "stimme": null - Entfernen und Aendern aus dem Formular gehen trotzdem durch."""
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", dict(WERTE, **({"stimme": vorher} if vorher else {})),
                 {"Ton": "Laut."}, None, "T", JETZT)
    form = {**FORMULAR, "stimme": form_stimme}
    api = Api({**BEARB, "kontext": {"formular": form, "woertlich": True}})
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "stimme": None}))) == "fertig"
    gespeichert = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    assert gespeichert["stimme"] == form_stimme
    api = Api(_uebernehmen(gespeichert))
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte.get("stimme") == erwartet


# --- Einrichtung (/marke_neu, Task 5) --------------------------------------------------

IMPRESSUM = "Radhaus GmbH, Domstraße 1, 50667 Köln, Geschäftsführer: Anna Rad"
EINR = {**CHAT, "einrichtung": "laeuft", "pflichtteil": {}, "einrichtung_stand": {}}


def _einr_antwort(vorschlag=None, antwort="Weiter mit Schritt 2.", **extra):
    return json.dumps({"antwort": antwort, "vorschlag": vorschlag, **extra}, ensure_ascii=False)


def test_einrichtung_skill_im_system_prompt():
    from spaces.marketing.claw import skills
    skill = next(s for s in skills.laden() if s.name == ma.EINRICHTUNG_SKILL)
    api, fragen = Api(dict(EINR)), Fragen(_einr_antwort())
    assert _lauf(api, fragen) == "fertig"
    system = fragen.gesehen[0][0]
    assert skill.anweisung in system and system.startswith(ma.marken_prompt.SYSTEM)
    assert "STAND DER EINRICHTUNG" in _text(fragen)


def test_einrichtung_ohne_skill_gibt_auf(monkeypatch):
    def kaputt(*a, **k):
        raise ma.skills.SkillFehler("SKILL.md kaputt")
    monkeypatch.setattr(ma.skills, "laden", kaputt)
    api, fragen = Api(dict(EINR)), Fragen()
    assert _lauf(api, fragen) == "fehler"
    assert api.aufrufe("zurueck")[0][2] == "Skill marke-neu fehlt – Einrichtung nicht möglich"
    assert fragen.gesehen == []
    monkeypatch.setattr(ma.skills, "laden", lambda *a, **k: [])
    api = Api(dict(EINR))
    assert _lauf(api, Fragen()) == "fehler"
    assert api.aufrufe("zurueck")[0][2] == "Skill marke-neu fehlt – Einrichtung nicht möglich"


def test_einrichtung_farben_gelten_direkt(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api(dict(EINR))
    assert _lauf(api, Fragen(_einr_antwort({**VORSCHLAG, "akzent": "#9a3412"}))) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is True and daten["vorschlag"]["direkt"] is True
    api = Api(dict(CHAT))                           # Gegenprobe: ohne Einrichtung nicht direkt
    assert _lauf(api, Fragen(_einr_antwort({**VORSCHLAG, "akzent": "#9a3412"}))) == "fertig"
    assert _gesendet(api)["direkt"] is False


def test_einrichtung_impressum_aus_nachricht_gespeichert():
    api = Api({**EINR, "nachricht": f"Unser Impressum: {IMPRESSUM}"})
    fragen = Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": IMPRESSUM}, vermittler=False))
    assert _lauf(api, fragen) == "fertig"
    (_, aid, daten), = api.aufrufe("pflichtteil")
    assert aid == "a1" and daten == {"pflichtteil": {"impressum": IMPRESSUM}, "stand": {"vermittler": False}}
    namen = [e[0] for e in api.log]
    assert namen.index("pflichtteil") < namen.index("vorschlag")


def test_einrichtung_erfundenes_impressum_nicht_gespeichert():
    api = Api({**EINR, "nachricht": "Mach du mal ein Impressum."})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    assert not any("impressum" in (e[2].get("pflichtteil") or {}) for e in api.aufrufe("pflichtteil"))
    (_, _, daten), = api.aufrufe("fertig")
    assert "Impressum " + NICHT_BELEGT in daten["hinweise"]        # ohne Unterlage der bisherige Satz


def test_einrichtung_impressum_von_gelesener_seite():
    team = Fund(seiten=[Seite(url="https://radhaus.example/impressum", text=f"Impressum\n{IMPRESSUM}",
                              ueberschriften=[])])
    api = Api(dict(EINR))
    fragen = Fragen(_mit_lesen(["https://radhaus.example/impressum"]),
                    _einr_antwort(pflichtteil={"impressum": IMPRESSUM}))
    assert _lauf(api, fragen, seite_lesen=lambda u: team) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": IMPRESSUM}}


def test_einrichtung_impressum_von_startseite_und_stand_zusammengefuehrt():
    start = Fund(seiten=[Seite(url="https://radhaus.example/", text=IMPRESSUM, ueberschriften=[])])
    api = Api({**EINR, "nachricht": "https://radhaus.example/", "einrichtung_stand": {"uebersprungen": [5]}})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM}, uebersprungen=[3]))
    assert _lauf(api, fragen, webseite_lesen=lambda u: start) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": IMPRESSUM}, "stand": {"uebersprungen": [3, 5]}}


def test_einrichtung_vermittler_nie_aus_der_startnachricht():
    """Die Startnachricht der API ("Neue Marke einrichten: ...") ist keine Antwort des Betreibers: die
    Vermittlerfrage entscheidet das Modell dort nie still."""
    api = Api({**EINR, "nachricht": "Neue Marke einrichten: Radhaus Webseite: https://radhaus.example/"})
    assert _lauf(api, Fragen(_einr_antwort(vermittler=False))) == "fertig"
    assert api.aufrufe("pflichtteil") == []
    api = Api({**EINR, "nachricht": "Neue Marke einrichten: Radhaus", "einrichtung_stand": {"uebersprungen": [5]}})
    assert _lauf(api, Fragen(_einr_antwort(vermittler=True, uebersprungen=[3]))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"stand": {"uebersprungen": [3, 5]}}
    api = Api({**EINR, "nachricht": "Nein, wir vermitteln nichts."})      # Gegenprobe: Antwort des Betreibers
    assert _lauf(api, Fragen(_einr_antwort(vermittler=False))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"stand": {"vermittler": False}}


def test_einrichtung_stand_zeigt_gespeicherte_pflichtangaben():
    api = Api({**EINR, "pflichtteil": {"impressum": IMPRESSUM, "abmelde_hinweis": "", "vermittlerangaben": ""},
               "einrichtung_stand": {"vermittler": False}})
    fragen = Fragen(_einr_antwort())
    assert _lauf(api, fragen) == "fertig"
    t = _text(fragen)
    assert f"Impressum:\n{IMPRESSUM}" in t and "Abmeldehinweis: fehlt" in t and "Vermittler: nein" in t


def test_einrichtung_ohne_neue_pflichtangaben_kein_aufruf():
    api = Api(dict(EINR))
    assert _lauf(api, Fragen(_einr_antwort())) == "fertig"
    assert api.aufrufe("pflichtteil") == []


def test_einrichtung_pflichtteil_422_nur_hinweis():
    api = Api({**EINR, "nachricht": f"Impressum: {IMPRESSUM}"})
    api.pflicht_fehler = ma.ApiFehler(422, "Abmeldehinweis ohne Platzhalter")
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    (_, _, daten), = api.aufrufe("fertig")
    assert "Pflichtangaben nicht gespeichert: Abmeldehinweis ohne Platzhalter" in daten["hinweise"]


def test_bearbeitung_in_einrichtung_unveraendert():
    api, fragen = Api({**BEARB, "einrichtung": "laeuft", "pflichtteil": {}, "einrichtung_stand": {}}), Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig"
    assert fragen.gesehen[0][0] == ma.marken_prompt.SYSTEM
    assert "STAND DER EINRICHTUNG" not in _text(fragen) and api.aufrufe("pflichtteil") == []


# --- Pflichtangaben fuer bestehende Marken im normalen Chat (Migration 091) ------------------

PFLICHT_LEER = {"impressum": "", "abmelde_hinweis": "", "vermittlerangaben": ""}
AKTIV = {**CHAT, "einrichtung": None, "pflichtteil": dict(PFLICHT_LEER)}


def test_chat_impressum_aus_nachricht_wird_vorschlag_nie_direkt(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    api = Api({**AKTIV, "nachricht": f"Unser Impressum: {IMPRESSUM}"})
    # nur Text geaendert: ohne Pflichtangaben waere das direkt (test_text_aenderung_gilt_direkt)
    assert _lauf(api, Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"]["pflichtteil"] == {"impressum": IMPRESSUM}
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert api.aufrufe("pflichtteil") == []         # nie sofort gespeichert, nur ueber "Übernehmen"


def test_chat_erfundenes_impressum_nicht_im_vorschlag():
    api = Api({**AKTIV, "nachricht": "Schreib uns ein Impressum."})
    assert _lauf(api, Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    daten = _gesendet(api)
    assert "pflichtteil" not in daten["vorschlag"]
    assert "Impressum " + NICHT_BELEGT in daten["hinweise"]


def test_chat_nur_pflichtangaben_ohne_profilvorschlag():
    """Antwort ohne Profil-Vorschlag, aber mit belegten Pflichtangaben: ein Vorschlag nur mit pflichtteil."""
    hinweis = "Du bekommst diese Mail als Kunde. Abmelden: {abmeldelink}"
    api = Api({**AKTIV, "nachricht": f"Impressum: {IMPRESSUM}"})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM, "abmelde_hinweis": hinweis}))
    assert _lauf(api, fragen) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"] == {"pflichtteil": {"impressum": IMPRESSUM, "abmelde_hinweis": hinweis},
                                  "direkt": False, "aenderungen": []}
    assert daten["direkt"] is False and api.aufrufe("fertig") == []


def test_chat_abmeldehinweis_ohne_platzhalter_und_nichts_belegt_ist_fertig():
    api = Api(dict(AKTIV))
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"abmelde_hinweis": "Abmelden per Mail"}))) == "fertig"
    assert api.aufrufe("vorschlag") == []
    (_, _, daten), = api.aufrufe("fertig")
    assert any("{abmeldelink}" in h for h in daten["hinweise"])


def test_chat_impressum_von_gelesener_seite_als_vorschlag():
    team = Fund(seiten=[Seite(url="https://radhaus.example/impressum", text=f"Impressum\n{IMPRESSUM}",
                              ueberschriften=[])])
    api = Api(dict(AKTIV))
    fragen = Fragen(_mit_lesen(["https://radhaus.example/impressum"]),
                    _einr_antwort(pflichtteil={"impressum": IMPRESSUM}))
    assert _lauf(api, fragen, seite_lesen=lambda u: team) == "fertig"
    assert _gesendet(api)["vorschlag"]["pflichtteil"] == {"impressum": IMPRESSUM}


def test_chat_zeigt_pflichtangaben_stand():
    api = Api({**AKTIV, "pflichtteil": {**PFLICHT_LEER, "impressum": IMPRESSUM}})
    fragen = Fragen(_einr_antwort())
    assert _lauf(api, fragen) == "fertig"
    t = _text(fragen)
    assert "PFLICHTANGABEN" in t and "Impressum: gesetzt" in t and "Abmeldehinweis: fehlt" in t
    assert fragen.gesehen[0][0] == ma.marken_prompt.SYSTEM


def test_chat_pflichtangaben_des_offenen_vorschlags_bleiben(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell.", "Bildstil": "Warme Werkstattfotos, Tageslicht."})
    offen = {**VORSCHLAG, "pflichtteil": {"impressum": IMPRESSUM}}
    api = Api({**AKTIV, "nachricht": "Ton bitte ruhiger", "vorschlag": {"id": "v0", "vorschlag": offen}})
    fragen = Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"]["pflichtteil"] == {"impressum": IMPRESSUM} and daten["direkt"] is False
    assert "pflichtteil vorgeschlagen (impressum)" in _text(fragen)


def test_chat_nur_pflichtangaben_behaelt_den_offenen_profilvorschlag():
    offen = {**VORSCHLAG, "direkt": True, "aenderungen": [{"feld": "Ton", "vorher": "", "nachher": "Ruhig, per Du."}]}
    api = Api({**AKTIV, "nachricht": f"Impressum: {IMPRESSUM}", "vorschlag": {"id": "v0", "vorschlag": offen}})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"] == {**offen, "direkt": False, "pflichtteil": {"impressum": IMPRESSUM}}
    assert daten["direkt"] is False


def test_chat_zu_lange_pflichtangaben_verworfen():
    lang_impressum = "Radhaus GmbH " + "x" * 2000
    lang_abmelden = "a" * 500 + " {abmeldelink}"
    api = Api({**AKTIV, "nachricht": f"Impressum: {lang_impressum} und {IMPRESSUM}"})
    fragen = Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": lang_impressum,
                                                          "abmelde_hinweis": lang_abmelden,
                                                          "vermittlerangaben": IMPRESSUM}))
    assert _lauf(api, fragen) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"]["pflichtteil"] == {"vermittlerangaben": IMPRESSUM}
    assert "Impressum nicht übernommen: zu lang (höchstens 2000 Zeichen)" in daten["hinweise"]
    assert "Abmeldehinweis nicht übernommen: zu lang (höchstens 500 Zeichen)" in daten["hinweise"]


def test_chat_zu_lange_offene_pflichtangaben_verworfen(wurzel):
    _profil(wurzel, {"Ton": "Laut und schnell."})
    offen = {**VORSCHLAG, "pflichtteil": {"impressum": IMPRESSUM, "vermittlerangaben": "v" * 2001}}
    api = Api({**AKTIV, "nachricht": "Ton ruhiger", "vorschlag": {"id": "v0", "vorschlag": offen}})
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"]["pflichtteil"] == {"impressum": IMPRESSUM}
    assert "Vermittlerangaben nicht übernommen: zu lang (höchstens 2000 Zeichen)" in daten["hinweise"]


def test_bearbeitung_behaelt_offenen_pflichtteil():
    offen = {**VORSCHLAG, "pflichtteil": {"impressum": IMPRESSUM}}
    api = Api({**BEARB, "pflichtteil": dict(PFLICHT_LEER), "vorschlag": {"id": "v0", "vorschlag": offen}})
    assert _lauf(api, Fragen(_antwort())) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"]["pflichtteil"] == {"impressum": IMPRESSUM}
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False


def test_einrichtung_legt_pflichtteil_nicht_in_den_vorschlag():
    api = Api({**EINR, "nachricht": f"Unser Impressum: {IMPRESSUM}"})
    assert _lauf(api, Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    assert "pflichtteil" not in _gesendet(api)["vorschlag"]
    assert api.aufrufe("pflichtteil")[0][2] == {"pflichtteil": {"impressum": IMPRESSUM}}


def test_bearbeitung_ignoriert_pflichtteil():
    api = Api({**BEARB, "pflichtteil": dict(PFLICHT_LEER), "nachricht": IMPRESSUM})
    antwort = json.dumps({"antwort": "ok", "vorschlag": VORSCHLAG, "pflichtteil": {"impressum": IMPRESSUM}},
                         ensure_ascii=False)
    assert _lauf(api, Fragen(antwort)) == "fertig"
    assert "pflichtteil" not in _gesendet(api)["vorschlag"]


def test_uebernehmen_nur_pflichtteil_schreibt_rowboat_nicht(wurzel):
    _profil(wurzel, {"Ton": "Laut."})
    vorher = (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8")
    api = Api(_uebernehmen({"pflichtteil": {"impressum": IMPRESSUM}, "direkt": False, "aenderungen": []}))
    assert _lauf(api, Fragen()) == "fertig"
    assert (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8") == vorher
    assert api.aufrufe("spiegeln") == []
    (_, _, daten), = api.aufrufe("fertig")
    assert daten["antwort"] == ma.PFLICHT_UEBERNOMMEN


def test_uebernehmen_mit_pflichtteil_schreibt_das_profil(wurzel):
    api = Api(_uebernehmen({**VORSCHLAG, "pflichtteil": {"impressum": IMPRESSUM}}))
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").abschnitte["Ton"] == "Ruhig, per Du."


def test_markenapi_pflichtteil_route(monkeypatch):
    gesehen = []

    def fake(req, timeout=None, context=None):
        gesehen.append((req.full_url, req.get_method(), req.data))
        return _Antwort(b'{"pflichtteil": {}, "stand": {}}')
    monkeypatch.setattr(cw.urllib.request, "urlopen", fake)
    daten = {"pflichtteil": {"impressum": "x"}, "stand": {"vermittler": True}}
    assert ma.MarkenApi("https://vm/", "K").pflichtteil("a1", daten) == {"pflichtteil": {}, "stand": {}}
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/a1/pflichtteil", "POST")
    assert json.loads(gesehen[-1][2]) == daten


# --- Bild aus den Unterlagen als Logo (Unterlagen der Marke, 09.12.) ------------------

UNT_BILD = "unt-" + "0123456789abcdef" * 2 + ".png"
UNT_CHAT = {**CHAT, "kontext": {"anhaenge": [{"name": UNT_BILD, "art": "bild"}]}}


class NurImAuftrag(Api):
    """Wie api.marke._unterlage_ausliefern: eine Unterlage gibt es nur im Auftrag, der sie als Anhang traegt (a1);
    das Uebernehmen ist ein eigener Auftrag ohne Anhaenge. Medien der Firma gibt es immer."""

    def medium(self, aid, name):
        self.log.append(("medium", aid, name))
        if name == UNT_BILD and aid != "a1":
            return None
        return self.medien.get(name)


@pytest.mark.parametrize("antwort", [
    {**VORSCHLAG, "logo": "anhang:" + UNT_BILD},
    {**VORSCHLAG, "logo": "anhang:" + UNT_BILD, "logo_bearbeiten": {**LB, "quelle": "anhang:" + UNT_BILD}},
], ids=["logo", "logo_bearbeiten"])
def test_bild_aus_den_unterlagen_als_logo_laesst_sich_uebernehmen(wurzel, antwort):
    karte = _karte()
    namen = ["marke-radhaus-logo-a.png", "marke-radhaus-logo-b.png", "marke-radhaus-logo-c.png"]
    api = NurImAuftrag(dict(UNT_CHAT), medien={UNT_BILD: karte}, logo_name=list(namen))
    assert _lauf(api, Fragen(_antwort(antwort))) == "fertig"
    v = api.aufrufe("vorschlag")[0][2]["vorschlag"]
    # der Vorschlag nennt nur Medien der Firma, nie den Namen der Unterlage (den gibt es beim Uebernehmen nicht)
    assert not any("unt-" in str(v.get(k)) for k in ("logo", "logo_dunkel", "logo_original")), v
    assert v["logo"] in namen and api.aufrufe("logo")[0][2] in (karte, ma.logo_bearbeiten.als_png(karte))
    # Uebernehmen: eigener Auftrag ohne Anhaenge, das Logo kommt aus den Medien der Firma
    medien = {n: karte for n in namen if n in (v.get("logo"), v.get("logo_dunkel"))}
    weiter = NurImAuftrag(_uebernehmen(v), medien={**medien, UNT_BILD: karte})
    assert _lauf(weiter, Fragen()) == "fertig", weiter.aufrufe("zurueck")
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").logo_pfad


class BildNichtLadbar(Api):
    """Die Unterlage kommt fuer das Gespraech mit dem Modell an (erster Abruf), laesst sich fuer das Logo aber nicht
    mehr holen: die API wirft oder gibt nichts."""

    def __init__(self, *a, fehler=None, **kw):
        super().__init__(*a, **kw)
        self.fehler = fehler

    def medium(self, aid, name):
        self.log.append(("medium", aid, name))
        if len(self.aufrufe("medium")) == 1:
            return self.medien.get(name)
        if self.fehler is not None:
            raise self.fehler
        return None


@pytest.mark.parametrize("fehler", [None, ma.ApiFehler(404, "Unbekannte Datei"), OSError("netz"), ValueError("json")],
                         ids=["leer", "api", "netz", "json"])
def test_bild_aus_den_unterlagen_nicht_ladbar_vorschlag_ohne_logo(fehler):
    api = BildNichtLadbar(dict(UNT_CHAT), medien={UNT_BILD: _karte()}, fehler=fehler)
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:" + UNT_BILD}))) == "fertig"
    assert api.aufrufe("medium") == [("medium", "a1", UNT_BILD)] * 2 and api.aufrufe("logo") == []
    (_, aid, daten), = api.aufrufe("vorschlag")
    assert aid == "a1" and daten["vorschlag"].get("logo") is None              # gespeichert, nur ohne Logo
    assert daten["vorschlag"]["akzent"] == VORSCHLAG["akzent"]
    assert ma.UNTERLAGE_LOGO_NICHT + "Bild nicht ladbar – ohne Logo vorgeschlagen." in daten["hinweise"]
    assert not any(UNT_BILD in h for h in daten["hinweise"])                    # der Plattenname bleibt innen


class LogoAbgelehnt(Api):
    """api.logo lehnt ab (die VM nimmt das Bild nicht als Logo)."""

    def __init__(self, *a, fehler, **kw):
        super().__init__(*a, **kw)
        self.fehler = fehler

    def logo(self, aid, roh, typ):
        self.log.append(("logo", aid, roh, typ))
        raise self.fehler


def test_bild_aus_den_unterlagen_als_logo_abgelehnt_vorschlag_ohne_logo():
    karte = _karte()
    api = LogoAbgelehnt(dict(UNT_CHAT), medien={UNT_BILD: karte}, fehler=ma.ApiFehler(422, "Bild zu klein"))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:" + UNT_BILD}))) == "fertig"
    assert len(api.aufrufe("logo")) == 1 and api.aufrufe("logo")[0][2] == karte
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"].get("logo") is None
    assert ma.UNTERLAGE_LOGO_NICHT + "Bild zu klein" in daten["hinweise"]


def test_bild_aus_den_unterlagen_als_logo_auftrag_nicht_mehr_in_arbeit_bricht_ab():
    """Nur der Fehler "Auftrag nicht in Arbeit" geht weiter: dann gehoert der Auftrag nicht mehr uns, es wird nichts
    mehr abgelegt."""
    api = LogoAbgelehnt(dict(UNT_CHAT), medien={UNT_BILD: _karte()},
                        fehler=ma.ApiFehler(409, "Auftrag nicht in Arbeit"))
    assert _lauf(api, Fragen(_antwort({**VORSCHLAG, "logo": "anhang:" + UNT_BILD}))) == "fehler"
    assert len(api.aufrufe("logo")) == 1 and api.aufrufe("vorschlag") == []


def test_name_der_unterlagen_gleich_wie_die_ablage():
    from spaces.marketing.api import unterlagen_ablage
    assert ma._UNTERLAGE.pattern == unterlagen_ablage.NAME.pattern


# --- Einrichtung wertet mitgegebene Unterlagen aus (Markenseite Stufe 3, 09.12.) ---------------

BL_IMPRESSUM = "Beispiel Blumenladen GmbH, Musterweg 1, 12345 Musterstadt"
UNT_TEXT = "unt-" + "fedcba9876543210" * 2 + ".txt"
UNT_TEXT_2 = "unt-" + "00112233445566778899aabbccddeeff" + ".txt"
UNT_TITEL = "Leitfaden Blumenladen"
LEITFADEN = f"Wir binden Sträuße aus der Region.\nImpressum\n{BL_IMPRESSUM}\nTelefon 0000 000000".encode()
UNTERLAGEN_TEXT = "Lies diese Unterlagen und übernimm, was zur Marke gehört."    # wie api.marke.UNTERLAGEN_AUFTRAG
NICHT_BELEGT = "nicht übernommen: steht weder in deiner Nachricht noch auf einer gelesenen Seite"
NICHT_BELEGT_UNT = NICHT_BELEGT + " noch wörtlich in einer mitgegebenen Unterlage"


def _mit_unterlagen(auftrag: dict, *anhaenge: dict) -> dict:
    return {**auftrag, "kontext": {"anhaenge": list(anhaenge)}}


def _leitfaden(name=UNT_TEXT, titel=UNT_TITEL) -> dict:
    return {"name": name, "art": "dokument", "titel": titel}


def test_einrichtung_impressum_aus_unterlage_gespeichert():
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    fragen = Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": BL_IMPRESSUM}))
    assert _lauf(api, fragen) == "fertig"
    assert BL_IMPRESSUM in _text(fragen)                    # das Modell hat den gelesenen Text gesehen
    (_, aid, daten), = api.aufrufe("pflichtteil")
    assert aid == "a1" and daten == {"pflichtteil": {"impressum": BL_IMPRESSUM}}


def test_einrichtung_impressum_aus_zweiter_unterlage_und_startnachricht():
    """Erste Runde mit Unterlagen (Startnachricht der API): die zweite Unterlage belegt das Impressum; der Titel einer
    Unterlage ist kein Beleg, und die Vermittlerfrage bleibt offen."""
    api = Api(_mit_unterlagen({**EINR, "nachricht": "Neue Marke einrichten: Beispiel Blumenladen"},
                              _leitfaden(UNT_TEXT_2, "Preise"), _leitfaden()),
              medien={UNT_TEXT_2: "Strauß klein 15 Euro".encode(), UNT_TEXT: LEITFADEN})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM, "vermittlerangaben": UNT_TITEL},
                                  vermittler=True))
    assert _lauf(api, fragen) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": BL_IMPRESSUM}}
    (_, _, fertig), = api.aufrufe("fertig")
    assert "Vermittlerangaben " + NICHT_BELEGT_UNT in fertig["hinweise"]


def test_einrichtung_umformuliertes_impressum_aus_unterlage_nicht_gespeichert():
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    anders = "Beispiel Blumenladen GmbH, Musterweg 1 in 12345 Musterstadt"
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": anders}))) == "fertig"
    assert api.aufrufe("pflichtteil") == []
    (_, _, daten), = api.aufrufe("fertig")
    # der Hinweis nennt die Unterlagen: ihr gelesener Text war in dieser Runde Beleg
    assert "Impressum " + NICHT_BELEGT_UNT in daten["hinweise"]


@pytest.mark.parametrize("anhang, medien", [
    ({"name": "unt-" + "ab" * 16 + ".png", "art": "bild", "titel": "Visitenkarte"}, _png()),
    ({"name": "unt-" + "cd" * 16 + ".pdf", "art": "dokument", "titel": "Visitenkarte"}, None),
], ids=["bild", "pdf-seite-als-bild"])
def test_einrichtung_impressum_nur_aus_bild_nicht_gespeichert(anhang, medien):
    """Ein Bild (auch eine PDF-Seite ohne Textebene, die nur als Bild mitgeht) ist nie Beleg: das Modell mag das
    Impressum darin lesen, gespeichert wird es nicht."""
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, anhang),
              medien={anhang["name"]: medien if medien is not None else _karten_pdf()})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM}))
    assert _lauf(api, fragen) == "fertig"
    assert any(t.get("type") == "image_url" for t in fragen.gesehen[0][1][0]["content"])
    assert api.aufrufe("pflichtteil") == []
    (_, _, daten), = api.aufrufe("fertig")
    # kein gelesener Unterlagen-Text in dieser Runde: der bisherige Satz
    assert "Impressum " + NICHT_BELEGT in daten["hinweise"]


def test_einrichtung_abgeschnittener_teil_einer_unterlage_ist_kein_beleg():
    """Nur der in dieser Runde gelesene Text zaehlt: steht das Impressum hinter der Grenze der Unterlagen
    (unterlagen.MAX_ZEICHEN), hat das Modell es nie gesehen, und es ist kein Beleg."""
    lang = ("Blumen " * 4000 + "Impressum " + BL_IMPRESSUM).encode()
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: lang})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM}))
    assert _lauf(api, fragen) == "fertig"
    assert BL_IMPRESSUM not in _text(fragen)
    assert api.aufrufe("pflichtteil") == []


def test_einrichtung_vermittler_nie_aus_der_unterlagen_runde():
    """Der feste Auftragstext der Unterlagen ist keine Antwort des Betreibers: die Vermittlerfrage bleibt offen."""
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(vermittler=True))) == "fertig"
    assert api.aufrufe("pflichtteil") == []
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM}, vermittler=False))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": BL_IMPRESSUM}}
    # Gegenprobe: eine gewoehnliche Antwort des Betreibers mit derselben Unterlage entscheidet sie
    api = Api(_mit_unterlagen({**EINR, "nachricht": "Ja, wir vermitteln Versicherungen."}, _leitfaden()),
              medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(vermittler=True))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"stand": {"vermittler": True}}


def test_einrichtung_laengere_nachricht_mit_dem_unterlagen_satz_entscheidet_vermittler():
    """Der Schutz vergleicht auf Gleichheit, nicht auf Enthaltensein: schreibt der Betreiber mehr als den festen
    Satz, ist es seine Antwort, und die Vermittlerfrage gilt als beantwortet."""
    nachricht = f"{UNTERLAGEN_TEXT} Und nein, wir vermitteln nichts."
    api = Api(_mit_unterlagen({**EINR, "nachricht": nachricht}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(vermittler=False))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"stand": {"vermittler": False}}


# --- feste Auftragstexte sind kein Beleg (Fix-Welle F1, 09.12.) ---

def test_einrichtung_fester_unterlagen_satz_ist_kein_beleg():
    """Den festen Auftragstext hat nicht der Betreiber geschrieben: ein Bruchstueck daraus ist nie eine Rechtsangabe,
    weder als Impressum noch als Vermittlerangaben."""
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden(UNT_TEXT_2, "Preise")),
              medien={UNT_TEXT_2: "Strauß klein 15 Euro".encode()})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": "Lies diese Unterlagen",
                                               "vermittlerangaben": "was zur Marke gehört"}))
    assert _lauf(api, fragen) == "fertig"
    assert api.aufrufe("pflichtteil") == []
    (_, _, fertig), = api.aufrufe("fertig")
    assert "Impressum " + NICHT_BELEGT_UNT in fertig["hinweise"]
    assert "Vermittlerangaben " + NICHT_BELEGT_UNT in fertig["hinweise"]


def test_einrichtung_fester_unterlagen_satz_mit_leerraum_ist_kein_beleg():
    api = Api(_mit_unterlagen({**EINR, "nachricht": f"  {UNTERLAGEN_TEXT}\n"}, _leitfaden(UNT_TEXT_2, "Preise")),
              medien={UNT_TEXT_2: "Strauß klein 15 Euro".encode()})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": "übernimm, was zur Marke"}))) == "fertig"
    assert api.aufrufe("pflichtteil") == []


def test_einrichtung_anfang_der_startnachricht_ist_kein_beleg():
    """In der Startnachricht hat der Betreiber nur Name und Webseite getippt, nicht den Anfang der API."""
    api = Api({**EINR, "nachricht": "Neue Marke einrichten: Beispiel Blumenladen"})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": "Neue Marke einrichten",
                                               "vermittlerangaben": "Marke einrichten:"}))
    assert _lauf(api, fragen) == "fertig"
    assert api.aufrufe("pflichtteil") == []


def test_einrichtung_name_aus_der_startnachricht_bleibt_beleg():
    """Gegenprobe: der getippte Teil nach dem Anfang zaehlt weiter."""
    api = Api({**EINR, "nachricht": "Neue Marke einrichten: Beispiel Blumenladen"})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": "Beispiel Blumenladen"}))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": "Beispiel Blumenladen"}}


def test_einrichtung_impressum_vom_betreiber_getippt_bleibt_beleg():
    api = Api({**EINR, "nachricht": f"Unser Impressum: {BL_IMPRESSUM}"})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM}))) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": BL_IMPRESSUM}}


def test_einrichtung_unterlage_bleibt_beleg_im_festen_satz():
    """Die Unterlage belegt weiter, auch wenn die Runde mit dem festen Satz lief; nur das Bruchstueck daraus nicht."""
    api = Api(_mit_unterlagen({**EINR, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM, "vermittlerangaben": "was zur Marke"}))
    assert _lauf(api, fragen) == "fertig"
    (_, _, daten), = api.aufrufe("pflichtteil")
    assert daten == {"pflichtteil": {"impressum": BL_IMPRESSUM}}


# --- Nachtrag: das Wort "Webseite:" der Startnachricht ist kein Beleg (09.12.) ---

START_WEB = "Neue Marke einrichten: Beispiel Blumenladen Webseite: https://beispiel-blumen.example"


@pytest.mark.parametrize("wort", ["Webseite:", "Webseite", " Webseite: "])
def test_einrichtung_wort_webseite_der_startnachricht_ist_kein_beleg(wort):
    api = Api({**EINR, "nachricht": START_WEB})
    fragen = Fragen(_einr_antwort(pflichtteil={"impressum": wort, "vermittlerangaben": wort}))
    assert _lauf(api, fragen) == "fertig"
    assert api.aufrufe("pflichtteil") == []
    (_, _, fertig), = api.aufrufe("fertig")
    assert "Impressum " + NICHT_BELEGT in fertig["hinweise"]
    assert "Vermittlerangaben " + NICHT_BELEGT in fertig["hinweise"]


def test_einrichtung_name_und_webseite_der_startnachricht_bleiben_beleg():
    for wert in ("Beispiel Blumenladen", "https://beispiel-blumen.example", "beispiel-blumen.example"):
        api = Api({**EINR, "nachricht": START_WEB})
        assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": wert}))) == "fertig"
        (_, _, daten), = api.aufrufe("pflichtteil")
        assert daten == {"pflichtteil": {"impressum": wert}}, wert


def test_nachricht_beleg_der_startnachricht():
    assert ma._nachricht_beleg(START_WEB) == ["Beispiel Blumenladen", "https://beispiel-blumen.example"]
    assert ma._nachricht_beleg("Neue Marke einrichten: Beispiel Blumenladen") == ["Beispiel Blumenladen"]
    # ein Name mit dem Wort darin und ohne Webseite bleibt ganz
    assert ma._nachricht_beleg("Neue Marke einrichten: Laden Webseite: Muster GmbH") == ["Laden Webseite: Muster GmbH"]
    # mit Webseite: getrennt am LETZTEN Vorkommen, der Name behaelt sein Wort
    assert ma._nachricht_beleg("Neue Marke einrichten: Laden Webseite: Muster Webseite: https://muster.example") == [
        "Laden Webseite: Muster", "https://muster.example"]
    assert ma._nachricht_beleg("Neue Marke einrichten:") == []
    assert ma._nachricht_beleg("Neue Marke einrichten:   ") == []
    assert ma._nachricht_beleg(UNTERLAGEN_TEXT) == []
    assert ma._nachricht_beleg("Hallo Webseite: https://x.example") == ["Hallo Webseite: https://x.example"]
    assert ma.einrichtung.START_WEBSEITE == " Webseite: "


def test_aktive_marke_fester_unterlagen_satz_ist_kein_beleg():
    """Auch im normalen Chat (091) ist der feste Satz keine Nachricht des Betreibers."""
    api = Api(_mit_unterlagen({**AKTIV, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": "was zur Marke gehört"}))) == "fertig"
    daten = _gesendet(api)
    assert "pflichtteil" not in daten["vorschlag"]
    assert "Impressum " + NICHT_BELEGT in daten["hinweise"]


def test_aktive_marke_unterlage_ist_kein_beleg_wie_bisher():
    """Ausserhalb der Einrichtung aendert sich nichts: im normalen Chat (091) belegen nur Nachricht und gelesene
    Seiten."""
    api = Api(_mit_unterlagen({**AKTIV, "nachricht": "Bitte übernimm das Impressum."}, _leitfaden()),
              medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(VORSCHLAG, pflichtteil={"impressum": BL_IMPRESSUM}))) == "fertig"
    daten = _gesendet(api)
    assert "pflichtteil" not in daten["vorschlag"] and api.aufrufe("pflichtteil") == []
    assert "Impressum " + NICHT_BELEGT in daten["hinweise"]          # der bisherige Satz, Unterlagen zaehlen hier nicht


def test_einrichtung_unterlagen_nie_im_protokoll(caplog, capsys):
    caplog.set_level("DEBUG")
    auftrag = _mit_unterlagen({**EINR, "mandant": "blumen", "firma": "Beispiel Blumenladen",
                               "nachricht": UNTERLAGEN_TEXT}, _leitfaden())
    api = Api(auftrag, medien={UNT_TEXT: LEITFADEN})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": BL_IMPRESSUM}))) == "fertig"
    assert api.aufrufe("pflichtteil")
    aus = capsys.readouterr()
    protokoll = "\n".join([r.getMessage() for r in caplog.records] + [aus.out, aus.err]).lower()
    for geheim in (UNT_TITEL, UNT_TEXT, "unt-", "Musterweg", "Sträuße", "blumen", "Blumenladen"):
        assert geheim.lower() not in protokoll, geheim


def test_unterlagen_auftrag_gleich_wie_die_api():
    from spaces.marketing.api import marke
    assert ma.einrichtung.UNTERLAGEN_AUFTRAG == marke.UNTERLAGEN_AUFTRAG == UNTERLAGEN_TEXT

def test_unterlagen_auftrag_ohne_stil_ablage_hinweis_hinten_und_vorschlag_wie_bisher():
    """Ohne MARKETING_STIL_ABLAGE kein Stil-Aufruf: ein Hinweis steht hinter denen des Marken-Laufs, der
    Marken-Vorschlag kommt wie bisher."""
    api = Api(_mit_unterlagen({**AKTIV, "nachricht": UNTERLAGEN_TEXT}, _leitfaden()), medien={UNT_TEXT: LEITFADEN})
    fragen = Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig" and len(fragen.gesehen) == 1
    daten = _gesendet(api)
    assert daten["hinweise"][-1] == ma.stil_arbeiter.ABLAGE_FEHLT
    assert daten["vorschlag"]["akzent"] == VORSCHLAG["akzent"]
    assert ma.stil_arbeiter.ABLAGE_FEHLT not in _text(fragen)        # Hinweise des Stil-Schritts gehen nicht an Claude


# --- Video-Vorgaben (Konzept-Steuerung Stufe 1) ----------------------------------------

VIDEO_SATZ = "Video-Vorgaben vorgemerkt. Mit „Übernehmen“ gelten sie."


def _video(video, offen=None):
    return {**BEARB, "kontext": {"formular": {"video": video}, "woertlich": True},
            "vorschlag": {"id": "v0", "vorschlag": offen} if offen is not None else None}


def _mit_video(wurzel, **video):
    """Marke.md mit den Werten und Abschnitten von VORSCHLAG und den genannten Video-Vorgaben."""
    mp.schreiben(str(wurzel), "radhaus", "Radhaus", {**WERTE, **video}, dict(VORSCHLAG["abschnitte"]), None, "T", JETZT)


def test_video_formular_wird_ohne_modell_zum_vorschlag(wurzel):
    _mit_video(wurzel, video_anrede="du", video_humor="leicht")
    api, fragen = Api(_video({"video_ton": "locker", "video_anrede": "", "video_humor": "leicht"})), Fragen()
    assert _lauf(api, fragen, webseite_lesen=lambda u: pytest.fail("keine Webseite")) == "fertig"
    assert fragen.gesehen == []
    daten = _gesendet(api)
    assert daten["vorschlag"] == {
        "video_ton": "locker", "video_anrede": "", "video_humor": "leicht", "direkt": False,
        "aenderungen": [{"feld": "video_ton", "vorher": "", "nachher": "locker"},
                        {"feld": "video_anrede", "vorher": "du", "nachher": ""}]}
    assert daten["direkt"] is False and daten["antwort"] == VIDEO_SATZ and daten["hinweise"] == []


def test_video_formular_behaelt_den_offenen_vorschlag(wurzel):
    _mit_video(wurzel)
    offen = {**VORSCHLAG, "akzent": "#9a3412", "logo": "marke-radhaus-logo-0123456789.png",
             "pflichtteil": {"impressum": "Muster GmbH"}, "video_ton": "locker", "video_ziel": "lernen",
             "direkt": True, "aenderungen": [{"feld": "akzent", "vorher": "#b45309", "nachher": "#9a3412"}]}
    api = Api(_video({"video_ton": "", "video_anrede": "du"}, offen))
    assert _lauf(api, Fragen()) == "fertig"
    daten = _gesendet(api)
    assert daten["vorschlag"] == {
        **offen, "video_ton": "", "video_anrede": "du", "direkt": False,
        "aenderungen": [{"feld": "akzent", "vorher": "#b45309", "nachher": "#9a3412"},
                        {"feld": "video_ziel", "vorher": "", "nachher": "lernen"},
                        {"feld": "video_anrede", "vorher": "", "nachher": "du"}]}
    assert daten["direkt"] is False


def test_video_formular_macht_offenen_text_vorschlag_nie_direkt(wurzel):
    """Ein offener Text-Vorschlag gilt auch dann nicht von selbst, wenn die Video-Werte nichts aendern."""
    _mit_video(wurzel, video_ton="locker")
    api = Api(_video({"video_ton": "locker"}, {"abschnitte": {"Ton": "Neu."}}))
    assert _lauf(api, Fragen()) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is False and daten["vorschlag"]["direkt"] is False
    assert [a["feld"] for a in daten["vorschlag"]["aenderungen"]] == ["Ton"]


@pytest.mark.parametrize("formular, grund", [
    ({"video": {"video_ton": "lustig"}}, "video_ton"), ({"video": {"video_ton": None}}, "video_ton"),
    ({"video": {"ton": "locker"}}, "Formular"), ({"video": {}}, "Formular"), ({"video": "locker"}, "Formular"),
    ({"video": {"video_ton": "locker"}, "akzent": "#123456"}, "Formular")])
def test_video_formular_ungueltig_wird_zurueckgegeben(formular, grund):
    api, fragen = Api({**BEARB, "kontext": {"formular": formular}}), Fragen()
    assert _lauf(api, fragen) == "fehler"
    (_, _, satz), = api.aufrufe("zurueck")
    assert satz.startswith("Video-Vorgaben nicht vorgemerkt: ") and grund in satz
    assert fragen.gesehen == [] and api.aufrufe("vorschlag") == []


@pytest.mark.parametrize("art", ["chat", "bearbeitung"])
def test_neuer_vorschlag_behaelt_offene_video_werte(wurzel, art):
    _mit_video(wurzel)
    offen = {"video_ton": "locker", "video_ziel": "", "video_anrede": "kaputt", "direkt": False, "aenderungen": []}
    api = Api({**(CHAT if art == "chat" else BEARB), "vorschlag": {"id": "v0", "vorschlag": offen}})
    fragen = Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig"
    daten = _gesendet(api)
    v = daten["vorschlag"]
    assert v["akzent"] == VORSCHLAG["akzent"] and v["video_ton"] == "locker" and v["video_ziel"] == ""
    assert "video_anrede" not in v                          # Ungueltiges faellt weg, statt das Uebernehmen zu sperren
    assert {"feld": "video_ton", "vorher": "", "nachher": "locker"} in v["aenderungen"]
    assert daten["direkt"] is False and v["direkt"] is False
    assert "video_" not in _text(fragen)


def test_chat_nur_pflichtangaben_behaelt_offene_video_werte():
    offen = {"video_ton": "locker", "direkt": False,
             "aenderungen": [{"feld": "video_ton", "vorher": "", "nachher": "locker"}]}
    api = Api({**AKTIV, "nachricht": f"Impressum: {IMPRESSUM}", "vorschlag": {"id": "v0", "vorschlag": offen}})
    assert _lauf(api, Fragen(_einr_antwort(pflichtteil={"impressum": IMPRESSUM}))) == "fertig"
    assert _gesendet(api)["vorschlag"] == {**offen, "pflichtteil": {"impressum": IMPRESSUM}}


def test_einrichtung_chat_bleibt_ohne_offene_video_werte(wurzel):
    _mit_video(wurzel)
    api = Api({**EINR, "vorschlag": {"id": "v0", "vorschlag": {"video_ton": "locker"}}})
    assert _lauf(api, Fragen(_einr_antwort({**VORSCHLAG, "akzent": "#9a3412"}))) == "fertig"
    daten = _gesendet(api)
    assert daten["direkt"] is True and "video_ton" not in daten["vorschlag"]


def test_uebernehmen_nur_video_werte_laesst_den_rest_stehen(wurzel):
    mp.schreiben(str(wurzel), "radhaus", "Radhaus",
                 {**WERTE, "webseite": "https://radhaus.example/", "video_anrede": "du", "video_humor": "leicht"},
                 {"Ton": "Laut.", "Zielgruppe": "Pendler"}, (LOGO, "image/png"), "T", JETZT)
    alt = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    api = Api(_uebernehmen({"video_ton": "locker", "video_anrede": "", "direkt": False, "aenderungen": []}))
    assert _lauf(api, Fragen()) == "fertig"
    neu = mp.lesen(str(wurzel), "radhaus", "Radhaus")
    erwartet = {k: w for k, w in alt.werte.items() if k not in ("video_anrede", "stand")}
    assert {k: w for k, w in neu.werte.items() if k != "stand"} == {**erwartet, "video_ton": "locker"}
    assert neu.abschnitte == alt.abschnitte
    assert (wurzel / "Radhaus" / "logo.png").read_bytes() == LOGO and api.aufrufe("medium") == []
    assert "video_anrede" not in (wurzel / "Radhaus" / "Marke.md").read_text(encoding="utf-8")
    (_, _, profil), = api.aufrufe("profil")
    assert profil["werte"]["video_ton"] == "locker" and profil["werte"]["video_humor"] == "leicht"


def test_uebernehmen_pflichtteil_und_video_werte_schreibt_die_marke(wurzel):
    _mit_video(wurzel)
    api = Api(_uebernehmen({"pflichtteil": {"impressum": IMPRESSUM}, "video_ton": "locker"}))
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["video_ton"] == "locker"
    assert api.aufrufe("fertig")[0][2]["antwort"] == ma.UEBERNOMMEN


def test_uebernehmen_ungueltiger_video_wert_schreibt_nichts(wurzel):
    _mit_video(wurzel)
    vorher = (wurzel / "Radhaus" / "Marke.md").read_bytes()
    api = Api(_uebernehmen({**VORSCHLAG, "video_ton": "lustig"}))
    assert _lauf(api, Fragen()) == "fehler"
    satz = api.aufrufe("zurueck")[0][2]
    assert satz.startswith("Übernehmen nicht möglich: ") and "video_ton" in satz
    assert (wurzel / "Radhaus" / "Marke.md").read_bytes() == vorher


def test_uebernehmen_ganzer_vorschlag_ohne_video_werte_behaelt_sie(wurzel):
    _mit_video(wurzel, video_ton="locker")
    api = Api(_uebernehmen())
    assert _lauf(api, Fragen()) == "fertig"
    assert mp.lesen(str(wurzel), "radhaus", "Radhaus").werte["video_ton"] == "locker"


def test_profil_daten_meldet_video_werte():
    p = mp.aus_text("---\nakzent: #123456\nvideo_buendel: fortbildung\nvideo_ton: lustig\n---\n")
    assert ma.profil_daten(p)["werte"] == {"akzent": "#123456", "video_buendel": "fortbildung"}


@pytest.mark.parametrize("art", ["chat", "bearbeitung"])
def test_hinweis_auf_ungueltige_video_vorgabe_geht_nur_an_den_betreiber(wurzel, art):
    (wurzel / "Radhaus").mkdir()
    (wurzel / "Radhaus" / "Marke.md").write_text("---\nakzent: #12\nvideo_ton: lustig\n---\n## Ton\nLocker\n",
                                                 encoding="utf-8")
    api, fragen = Api(dict(CHAT if art == "chat" else BEARB)), Fragen(_antwort())
    assert _lauf(api, fragen) == "fertig"
    text = _text(fragen)
    assert "video_" not in text and "HINWEISE: Marke.md: akzent ungültig" in text      # andere Hinweise bleiben
    assert {"Marke.md: akzent ungültig", "Marke.md: video_ton ungültig"} <= set(_gesendet(api)["hinweise"])
