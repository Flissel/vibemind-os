"""Stil-Schritt im Marken-Arbeiter (Plan 2026-12-10 Unterlagen als Stilvorlage, Task 5): Unterlagen holen, Text und
Bilder ohne Claude herausloesen, 1 Lese-Aufruf (+1 Korrektur) und bis zu 3 Bild-Aufrufe, Profil ablegen, Kurzfassung
an die VM. API und Claude gefaelscht, Ablage und Rowboat nur unter tmp_path. Firmen und Texte erfunden."""
import base64
import datetime
import io
import json
import re
import zipfile

import pytest
from PIL import Image

from spaces.marketing.claw import denkspur, einrichtung, marken_prompt, stil_prompt, stilprofil
from spaces.marketing.claw.webseite import Fund
from spaces.marketing.workers import chat_worker as cw
from spaces.marketing.workers import marken_arbeiter as ma
from spaces.marketing.workers import stil_arbeiter as sa
from spaces.marketing.workers.bild_worker import ApiFehler

JETZT = datetime.datetime(2026, 12, 10, 9, 30)
MANDANT = "baeckerei"
UNT_TXT = "unt-" + "1" * 32 + ".txt"
UNT_PPTX = "unt-" + "2" * 32 + ".pptx"
UNT_DOCX = "unt-" + "3" * 32 + ".docx"
UNT_PNG = "unt-" + "4" * 32 + ".png"
UNT_ALT = "unt-" + "5" * 32 + ".pdf"
TITEL = {UNT_TXT: "Leitfaden.txt", UNT_PPTX: "Vortrag.pptx", UNT_DOCX: "Prospekt.docx", UNT_PNG: "Figur.png"}

SAETZE = ["Wir backen jeden Morgen frisch.", "Komm vorbei und probier es!", "Wir freuen uns auf dich."]
HOOK = "Komm vorbei und probier es!"
FAKT = {"aussage": "Das Brot hat 12 Körner.", "zitat": "Unser Brot hat 12 Körner."}
LEITFADEN = " ".join(SAETZE + [FAKT["zitat"], "Seit 1998 in der Altstadt."]).encode()

VORSCHLAG = {"akzent": "#b45309", "zweitfarbe": "#3b2f2f", "grund": "#faf7f2", "text": "#2b2724",
             "schrift_anzeige": "playfair", "schrift_text": "manrope", "logo": None,
             "abschnitte": {"Ton": "Herzlich, per Du."},
             "mustertext": {"betreff": "Frisch", "ueberschrift": "Neu im Laden", "absatz": "Probier es aus."}}
MARKE = json.dumps({"antwort": "Hier mein Vorschlag.", "vorschlag": VORSCHLAG}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def ordner(tmp_path, monkeypatch):
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "companys"))
    monkeypatch.setenv("MARKETING_ARBEITER_ORDNER", str(tmp_path / "arbeit"))
    (tmp_path / "companys").mkdir()
    ablage = tmp_path / "stil"
    monkeypatch.setenv(stilprofil.ENV, str(ablage))
    return ablage


def _png(farbe, groesse=(320, 320)) -> bytes:
    puffer = io.BytesIO()
    Image.new("RGB", groesse, farbe).save(puffer, "PNG")
    return puffer.getvalue()


def _pptx(bilder: list[bytes], text="Komm vorbei und probier es!") -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("ppt/slides/slide1.xml", f"<p:sld><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>")
        for i, roh in enumerate(bilder, 1):
            z.writestr(f"ppt/media/image{i}.png", roh)
    return puffer.getvalue()


def _anhang(name, art="dokument"):
    return {"name": name, "art": art, "titel": TITEL[name]}


def _auftrag(nachricht, *anhaenge):
    return {"id": "a1", "art": "chat", "mandant": MANDANT, "firma": "Beispiel Bäckerei", "nachricht": nachricht,
            "kontext": {"anhaenge": list(anhaenge)}, "verlauf": [], "vorschlag": None}


class Api:
    def __init__(self, auftrag=None, medien=None, namen=None, namen_fehler=None, stil_fehler=None):
        self.auftrag, self.medien, self.log = auftrag, medien or {}, []
        self.namen, self.namen_fehler, self.stil_fehler = namen, namen_fehler, stil_fehler

    def naechster(self, arten=None):
        a, self.auftrag = self.auftrag, None
        return a

    def weiter(self, aid):
        self.log.append(("weiter", aid)); return True

    def medium(self, aid, name):
        self.log.append(("medium", aid, name))
        wert = self.medien.get(name)
        if isinstance(wert, Exception):
            raise wert
        return wert

    def unterlagen_namen(self, mandant):
        self.log.append(("unterlagen_namen", mandant))
        if self.namen_fehler is not None:
            raise self.namen_fehler
        return list(self.namen if self.namen is not None else self.medien)

    def stil(self, mandant, stil, zwecke):
        self.log.append(("stil", mandant, stil, zwecke))
        if self.stil_fehler is not None:
            raise self.stil_fehler
        return {"ok": True, "zwecke": len(zwecke)}

    def vorschlag(self, aid, daten):
        self.log.append(("vorschlag", aid, daten)); return {"vorschlag": "v1"}

    def fertig(self, aid, daten):
        self.log.append(("fertig", aid, daten)); return {}

    def zurueck(self, aid, antwort):
        self.log.append(("zurueck", aid, antwort)); return "fehler"

    def denken(self, aid, denken, schritte):
        self.log.append(("denken", aid, [x["text"] for x in schritte])); return {"ok": True}

    def quellen(self, aid, quellen):
        self.log.append(("quellen", aid, quellen)); return True

    def aufrufe(self, name):
        return [e for e in self.log if e[0] == name]


class Fragen:
    """Vorbereitete Antworten; eine Funktion als Antwort bekommt (system, nachrichten) und liefert den Text."""

    def __init__(self, *antworten):
        self.antworten, self.gesehen = list(antworten), []

    def __call__(self, system, nachrichten, denken=None, **kw):
        self.gesehen.append((system, [dict(n) for n in nachrichten], dict(kw)))
        assert self.antworten, "mehr Aufrufe als vorbereitete Antworten"
        a = self.antworten.pop(0)
        if callable(a):
            a = a(system, nachrichten)
        if isinstance(a, Exception):
            raise a
        return iter([a[: len(a) // 2], a[len(a) // 2:]])

    def systeme(self):
        return [s for s, _, _ in self.gesehen]


def _lesen(*eintraege):
    return json.dumps({"unterlagen": list(eintraege)}, ensure_ascii=False)


def _eintrag(dateiname, zwecke=("ton", "hooks", "inhalt"), frage="", hooks=(HOOK,), fakten=(FAKT,), saetze=SAETZE):
    return {"dateiname": dateiname, "zwecke": list(zwecke), "frage": frage, "folien": {},
            "ton": {"beschreibung": "Herzlich und direkt, duzt.", "saetze": list(saetze)},
            "hooks": list(hooks), "fakten": list(fakten)}


def _bilder_antwort(system, nachrichten):
    """Beschreibt jedes Bild, das der Nutzertext nennt."""
    text = nachrichten[0]["content"][0]["text"]
    return json.dumps({"bilder": [{"kennung": k, "beschreibung": "Ein Foto mit warmen Farben."}
                                  for k in re.findall(r"kennung ([0-9a-f]{32})", text)]})


def _spur(api=None):
    return denkspur.Spur(lambda d, s: True)


def _erstellen(api, fragen, **kw):
    return sa.stil_erstellen(api, "a1", api.auftrag, MANDANT, fragen, 0.05, _spur(), jetzt=lambda: JETZT, **kw)


def _lauf(api, fragen):
    return ma.ein_durchlauf(api, fragen, webseite_lesen=lambda url: Fund(), logo_laden=lambda url: None,
                            jetzt=lambda: JETZT, schlafen=lambda s: None, halten_takt_s=0.05)


# --- Weiche im Marken-Arbeiter ----------------------------------------------------------------------------------

def test_stilprofil_auftrag_nur_profil_kein_vorschlag(ordner):
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen(_lesen(_eintrag(UNT_TXT)))
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN]
    assert "websuche" not in fragen.gesehen[0][2]
    assert api.aufrufe("vorschlag") == []
    (_, aid, daten), = api.aufrufe("fertig")
    assert aid == "a1"
    assert daten["antwort"] == "Stilprofil aus 1 Unterlage erstellt: 1 Hook, 1 Fakt, 0 Bilder."
    (_, mandant, kurz, zwecke), = api.aufrufe("stil")
    assert mandant == MANDANT and list(kurz["teile"]) == [UNT_TXT]
    profil = stilprofil.lesen(str(ordner), MANDANT)
    teil = profil["teile"][UNT_TXT]
    assert teil["hooks"] == [HOOK] and teil["fakten"] == [FAKT] and teil["ton"]["saetze"] == SAETZE
    assert teil["anzeigename"] == "Leitfaden.txt" and teil["art"] == "dokument" and teil["avatar"] is None
    assert teil["gelesen_am"] == "2026-12-10T09:30:00" and profil["erstellt_am"] == "2026-12-10T09:30:00"


def test_stilprofil_auftrag_ohne_ablage_meldet_den_grund(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    assert _lauf(api, Fragen()) == "fertig"
    (_, _, daten), = api.aufrufe("fertig")
    assert daten["antwort"] == sa.STIL_NICHT and daten["hinweise"] == [sa.ABLAGE_FEHLT]
    assert api.aufrufe("vorschlag") == [] and api.aufrufe("stil") == []


def test_unterlagen_auftrag_profil_dann_vorschlag(ordner):
    api = Api(_auftrag(sa.UNTERLAGEN_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    erfunden = _eintrag(UNT_TXT, hooks=(HOOK, "Erfundener Einstieg für alle Kunden."))
    fragen = Fragen(_lesen(erfunden), MARKE)
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN, marken_prompt.SYSTEM]
    namen = [e[0] for e in api.log]
    assert namen.index("stil") < namen.index("vorschlag")
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["vorschlag"]["akzent"] == VORSCHLAG["akzent"]
    # die Hinweise des Stil-Schritts stehen hinter denen des Marken-Laufs
    assert daten["hinweise"][-1] == "Leitfaden.txt: 1 Hook nicht wörtlich gefunden."
    assert stilprofil.lesen(str(ordner), MANDANT)["teile"][UNT_TXT]["hooks"] == [HOOK]
    # der Marken-Lauf hat die Unterlage wie heute gelesen
    assert "Seit 1998 in der Altstadt." in fragen.gesehen[1][1][0]["content"]


def test_stil_hinweise_hinter_den_marken_hinweisen_und_gedeckelt(monkeypatch):
    """Die Grenze der VM (MAX_HINWEISE = 50) schneidet hinten ab: Marken-Hinweise kommen zuerst, vom Stil-Schritt
    hoechstens STIL_HINWEISE_MAX (10), damit sie die Marken-Hinweise nie verdraengen."""
    assert (ma.MAX_HINWEISE, ma.STIL_HINWEISE_MAX) == (50, 10)
    stil = [f"Stil-Hinweis {i}" for i in range(15)]
    monkeypatch.setattr(sa, "stil_erstellen", lambda *a, **kw: sa.StilErgebnis("", list(stil), 0))
    api = Api(_auftrag(sa.UNTERLAGEN_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    assert _lauf(api, Fragen(MARKE)) == "fertig"
    (_, _, daten), = api.aufrufe("vorschlag")
    hinweise = daten["hinweise"]
    assert hinweise[-10:] == stil[:10] and stil[10] not in hinweise
    assert ma._mit_stil([f"m{i}" for i in range(45)], stil) == [f"m{i}" for i in range(45)] + stil[:5]
    assert ma._mit_stil(["m"], stil) == ["m"] + stil[:10]


def test_unterlagen_auftrag_ohne_ablage_marken_lauf_wie_heute(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV)
    api = Api(_auftrag(sa.UNTERLAGEN_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen(MARKE)
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [marken_prompt.SYSTEM]
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["hinweise"][-1] == sa.ABLAGE_FEHLT


def test_andere_nachricht_ohne_stil_schritt():
    api = Api(_auftrag("Mach die Farben wärmer.", _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen(MARKE)
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [marken_prompt.SYSTEM] and api.aufrufe("stil") == []
    assert sa.ABLAGE_FEHLT not in api.aufrufe("vorschlag")[0][2]["hinweise"]


def test_unlesbare_antwort_marken_lauf_geht_weiter():
    api = Api(_auftrag(sa.UNTERLAGEN_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen("Gern, hier ist es.", '{"unterlagen": "keine Liste"}', MARKE)
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN] * 2 + [marken_prompt.SYSTEM]
    korrektur = fragen.gesehen[1][1]
    assert korrektur[1] == {"role": "assistant", "content": "Gern, hier ist es."}
    assert korrektur[2]["content"] == stil_prompt.korrektur_text("Die Antwort enthält kein gültiges JSON-Objekt.")
    (_, _, daten), = api.aufrufe("vorschlag")
    assert daten["hinweise"][0].startswith(sa.LESEN_NICHT)
    assert api.aufrufe("stil") == []
    assert any("Korrekturrunde" in s for e in api.aufrufe("denken") for s in e[2])


def test_korrektur_gelingt_mit_der_zweiten_antwort(ordner):
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen("kein JSON", _lesen(_eintrag(UNT_TXT)))
    assert _lauf(api, fragen) == "fertig"
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN] * 2
    assert list(stilprofil.lesen(str(ordner), MANDANT)["teile"]) == [UNT_TXT]


# --- stil_erstellen ---------------------------------------------------------------------------------------------

def test_hoechstens_ein_lese_und_drei_bild_aufrufe(ordner):
    bilder = [_png((10 * i, 200 - 5 * i, 90), (300 + i, 300 + i)) for i in range(20)]
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_PPTX)), medien={UNT_PPTX: _pptx(bilder)})
    fragen = Fragen(_lesen(_eintrag(UNT_PPTX, fakten=(), saetze=())), _bilder_antwort, _bilder_antwort,
                    _bilder_antwort)
    erg = _erstellen(api, fragen)
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN] + [stil_prompt.SYSTEM_BILDER] * 3
    for _, nachrichten, kw in fragen.gesehen[1:]:
        bildteile = [t for t in nachrichten[0]["content"] if t.get("type") == "image_url"]
        assert 1 <= len(bildteile) <= cw.MAX_BILDER and "websuche" not in kw
    teil = stilprofil.lesen(str(ordner), MANDANT)["teile"][UNT_PPTX]
    assert len(teil["bilder"]) == 18 and all(b["beschreibung"] for b in teil["bilder"])
    assert all((ordner / MANDANT / b["datei"]).is_file() for b in teil["bilder"])
    assert len(list((ordner / MANDANT / "bilder").iterdir())) == 18
    assert "2 Bilder über der Grenze von 18 nicht beschrieben." in erg.hinweise
    assert erg.antwort == "Stilprofil aus 1 Unterlage erstellt: 1 Hook, 0 Fakten, 18 Bilder." and erg.teile == 1
    # der Folienaufbau geht mit in den Lese-Aufruf
    assert "FOLIENAUFBAU:" in fragen.gesehen[0][1][0]["content"]


def test_bild_aufruf_scheitert_andere_bleiben(ordner):
    bilder = [_png((10 * i, 50, 90), (300 + i, 300)) for i in range(8)]
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_PPTX)), medien={UNT_PPTX: _pptx(bilder)})
    fragen = Fragen(_lesen(_eintrag(UNT_PPTX, fakten=(), saetze=())), cw.LlmFehler("Shim weg"), _bilder_antwort)
    erg = _erstellen(api, fragen)
    assert len(fragen.gesehen) == 3
    assert len(stilprofil.lesen(str(ordner), MANDANT)["teile"][UNT_PPTX]["bilder"]) == 2
    assert sa.BILDER_NICHT in erg.hinweise


def test_ohne_ablage_kein_aufruf_und_hinweis(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen()
    assert _erstellen(api, fragen) == sa.StilErgebnis("", ["Die Ablage für Stilprofile ist nicht eingerichtet."], 0)
    assert fragen.gesehen == [] and api.aufrufe("medium") == [] and api.aufrufe("stil") == []


def test_kaputte_unterlage_andere_gehen(ordner):
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_DOCX), _anhang(UNT_TXT), _anhang(UNT_PPTX)),
              medien={UNT_DOCX: b"kein zip", UNT_TXT: LEITFADEN, UNT_PPTX: ApiFehler(500, "kaputt")})
    fragen = Fragen(_lesen(_eintrag(UNT_TXT)))
    erg = _erstellen(api, fragen)
    assert erg.teile == 1 and list(stilprofil.lesen(str(ordner), MANDANT)["teile"]) == [UNT_TXT]
    assert UNT_DOCX not in fragen.gesehen[0][1][0]["content"]
    assert "Prospekt.docx: Bilder nicht lesbar" in erg.hinweise
    assert "Prospekt.docx: kein lesbarer Inhalt, kein Teil im Stilprofil." in erg.hinweise
    assert "Vortrag.pptx konnte nicht geladen werden." in erg.hinweise
    assert not any("unt-" in h for h in erg.hinweise)          # der Plattenname bleibt innen


def test_zwecke_meldung_mit_dateinamen(ordner):
    figur = _png((200, 120, 40), (400, 500))
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT), _anhang(UNT_PNG, "bild")),
              medien={UNT_TXT: LEITFADEN, UNT_PNG: figur})
    fragen = Fragen(_lesen(_eintrag(UNT_TXT, zwecke=("ton", "avatar"), frage="Ist ‚Leitfaden.txt‘ euer Ton?"),
                           _eintrag(UNT_PNG, zwecke=("avatar", "bilder"), hooks=(), fakten=(), saetze=())),
                    _bilder_antwort)
    erg = _erstellen(api, fragen)
    (_, mandant, kurz, zwecke), = api.aufrufe("stil")
    assert mandant == MANDANT
    assert zwecke == [{"dateiname": UNT_TXT, "zwecke": ["ton"], "frage": "Ist ‚Leitfaden.txt‘ euer Ton?"},
                      {"dateiname": UNT_PNG, "zwecke": ["bilder", "avatar"], "frage": ""}]
    assert kurz["teile"][UNT_PNG]["avatar"] is True and kurz["teile"][UNT_PNG]["bilder"] == 1
    assert "Leitfaden.txt: 1 Kästchen-Vorschlag ungültig, weggelassen." in kurz["hinweise"]
    teil = stilprofil.lesen(str(ordner), MANDANT)["teile"][UNT_PNG]
    assert teil["art"] == "bild" and (ordner / MANDANT / teil["avatar"]).is_file()
    assert erg.antwort == "Stilprofil aus 2 Unterlagen erstellt: 1 Hook, 1 Fakt, 1 Bild."


def test_plattenname_erreicht_die_seite_nicht(ordner):
    """Claude sieht die Plattennamen; in frage und Ton-Beschreibung (beide erreichen die Markenseite) wird jeder durch
    den Anzeigenamen seiner Unterlage ersetzt, ein unbekannter durch "diese Unterlage"."""
    fremd = "unt-" + "f" * 32 + ".pdf"
    eintrag = _eintrag(UNT_TXT, frage=f"Ist {UNT_TXT} euer Ton, oder {fremd}?")
    eintrag["ton"]["beschreibung"] = f"Klingt wie {UNT_PPTX}, herzlich; anders als {fremd}."
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT), _anhang(UNT_PPTX)),
              medien={UNT_TXT: LEITFADEN, UNT_PPTX: _pptx([])})
    _erstellen(api, Fragen(_lesen(eintrag, _eintrag(UNT_PPTX))))
    (_, _, kurz, zwecke), = api.aufrufe("stil")
    assert zwecke[0]["frage"] == "Ist Leitfaden.txt euer Ton, oder diese Unterlage?"
    ton = "Klingt wie Vortrag.pptx, herzlich; anders als diese Unterlage."
    assert kurz["teile"][UNT_TXT]["ton"] == ton
    assert stilprofil.lesen(str(ordner), MANDANT)["teile"][UNT_TXT]["ton"]["beschreibung"] == ton
    assert "unt-" not in json.dumps([list(kurz["teile"].values()), [z["frage"] for z in zwecke]])


def test_plattenname_ersetzt_haelt_die_grenzen(ordner):
    lang = "L" * 76 + ".txt"                      # Anzeigename (80 Zeichen) laenger als der Plattenname (40)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, {**_anhang(UNT_TXT), "titel": lang}), medien={UNT_TXT: LEITFADEN})
    eintrag = _eintrag(UNT_TXT, frage=f"{UNT_TXT} " * 4)
    eintrag["ton"]["beschreibung"] = f"{UNT_TXT} " * 7
    _erstellen(api, Fragen(_lesen(eintrag)))
    (_, _, kurz, zwecke), = api.aufrufe("stil")
    assert len(zwecke[0]["frage"]) <= stilprofil.FRAGE_MAX and zwecke[0]["frage"].startswith(lang)
    assert len(kurz["teile"][UNT_TXT]["ton"]) <= stilprofil.BESCHREIBUNG_MAX


def test_vorhandene_unterlagen_bleiben_entfernte_fallen_weg(ordner):
    alt = {"fassung": 1, "erstellt_am": "x", "teile": {UNT_ALT: {"hooks": []}, UNT_DOCX: {"hooks": []}}}
    assert stilprofil.speichern(str(ordner), MANDANT, alt, []) == []
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN},
              namen=[UNT_TXT, UNT_ALT])
    _erstellen(api, Fragen(_lesen(_eintrag(UNT_TXT))))
    assert set(stilprofil.lesen(str(ordner), MANDANT)["teile"]) == {UNT_TXT, UNT_ALT}
    assert api.aufrufe("unterlagen_namen") == [("unterlagen_namen", MANDANT)]


@pytest.mark.parametrize("fehler", [ApiFehler(404, "Not Found"), ApiFehler(500, "kaputt"), OSError("netz")],
                         ids=["route_fehlt", "server", "netz"])
def test_ohne_namensliste_bleiben_die_alten_teile(ordner, fehler):
    """Ohne Namensliste (auch wenn die Route fehlt) wird kein alter Teil auf Verdacht verworfen; ein Hinweis sagt es."""
    alt = {"fassung": 1, "erstellt_am": "x", "teile": {UNT_ALT: {"hooks": []}}}
    assert stilprofil.speichern(str(ordner), MANDANT, alt, []) == []
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN}, namen_fehler=fehler)
    erg = _erstellen(api, Fragen(_lesen(_eintrag(UNT_TXT))))
    assert set(stilprofil.lesen(str(ordner), MANDANT)["teile"]) == {UNT_TXT, UNT_ALT}
    assert sa.NAMEN_FEHLEN in erg.hinweise


def test_meldung_an_die_vm_scheitert_wird_hinweis(ordner):
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN},
              stil_fehler=ApiFehler(422, "Diese Marke gibt es nicht."))
    erg = _erstellen(api, Fragen(_lesen(_eintrag(UNT_TXT))))
    assert erg.teile == 1 and sa.MELDUNG_NICHT in erg.hinweise
    assert stilprofil.lesen(str(ordner), MANDANT) is not None


def test_lese_aufruf_nicht_erreichbar_wird_hinweis():
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen(cw.LlmFehler("Shim weg"))
    erg = _erstellen(api, fragen)
    assert len(fragen.gesehen) == 1 and erg.teile == 0 and erg.antwort == ""
    assert sa.CLAUDE_NICHT in erg.hinweise and api.aufrufe("stil") == []


def test_unerwarteter_fehler_wird_hinweis(monkeypatch):
    def kaputt(*a, **kw):
        raise RuntimeError("unerwartet")
    monkeypatch.setattr(sa.stil_bilder, "bilder_aus", kaputt)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    erg = _erstellen(api, Fragen())
    assert erg == sa.StilErgebnis("", [sa.STIL_FEHLER], 0)


def test_verlorene_vergabe_geht_durch():
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    with pytest.raises(cw._Verloren):
        _erstellen(api, Fragen(cw._Verloren()))


def _bildgroessen(inhalt) -> list[tuple[int, int]]:
    """Groessen der beigefuegten Bildteile eines Nutzerinhalts, in Reihenfolge."""
    groessen = []
    for t in inhalt if isinstance(inhalt, list) else []:
        if t.get("type") == "image_url":
            roh = base64.b64decode(t["image_url"]["url"].split(",", 1)[1])
            with Image.open(io.BytesIO(roh)) as b:
                groessen.append(b.size)
    return groessen


def test_bild_unterlage_haengt_ihr_bild_an_den_lese_aufruf(ordner):
    """Die Kaestchen einer Bild-Unterlage (z. B. avatar) entscheidet Claude am Bild, nicht am Dateinamen: der
    Lese-Aufruf traegt das Bild jeder Bild-Unterlage, und der Text sagt, welches Bild zu welcher Unterlage gehoert."""
    figur = _png((200, 120, 40), (400, 500))
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT), _anhang(UNT_PNG, "bild")),
              medien={UNT_TXT: LEITFADEN, UNT_PNG: figur})
    fragen = Fragen(_lesen(_eintrag(UNT_TXT), _eintrag(UNT_PNG, zwecke=("avatar",), hooks=(), fakten=(), saetze=())),
                    _bilder_antwort)
    erg = _erstellen(api, fragen)
    assert fragen.systeme() == [stil_prompt.SYSTEM_LESEN, stil_prompt.SYSTEM_BILDER]      # kein Aufruf mehr
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert isinstance(inhalt, list) and inhalt[0]["type"] == "text"
    assert _bildgroessen(inhalt) == [(400, 500)]
    text = inhalt[0]["text"]
    png = text.index(f"dateiname: {UNT_PNG}")
    assert "bild: beigefügtes Bild 1" in text[png:] and "beigefügtes Bild" not in text[:png]
    assert erg.teile == 2
    (_, _, _, zwecke), = api.aufrufe("stil")
    assert zwecke[1] == {"dateiname": UNT_PNG, "zwecke": ["avatar"], "frage": ""}


def test_lese_aufruf_hoechstens_max_bilder(ordner, monkeypatch):
    """Hoechstens LESE_BILDER_MAX (5) Bilder und nie mehr als cw.MAX_BILDER; die uebrigen heissen "nicht
    beigefuegt"."""
    assert sa.LESE_BILDER_MAX == 5
    namen = ["unt-" + z * 32 + ".png" for z in "6789"] + ["unt-" + "a" * 32 + ".jpg"]
    for i, n in enumerate(namen, 1):
        monkeypatch.setitem(TITEL, n, f"Bild{i}.png")
    medien = {n: _png((30 * i, 60, 90), (310 + i, 300)) for i, n in enumerate(namen, 1)}
    anhaenge = [_anhang(n, "bild") for n in namen]
    eintraege = [_eintrag(n, zwecke=(), hooks=(), fakten=(), saetze=()) for n in namen]

    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, *anhaenge), medien=medien)
    fragen = Fragen(_lesen(*eintraege), _bilder_antwort)
    _erstellen(api, fragen)
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert _bildgroessen(inhalt) == [(311, 300), (312, 300), (313, 300), (314, 300), (315, 300)]
    assert "nicht beigefügt" not in inhalt[0]["text"] and "BEIGEFÜGTE BILDER: 5" in inhalt[0]["text"]

    monkeypatch.setattr(cw, "MAX_BILDER", 2)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, *anhaenge), medien=medien)
    fragen = Fragen(_lesen(*eintraege), _bilder_antwort, _bilder_antwort, _bilder_antwort)
    _erstellen(api, fragen)
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert _bildgroessen(inhalt) == [(311, 300), (312, 300)]
    assert inhalt[0]["text"].count("bild: nicht beigefügt") == 3


def test_ohne_bild_unterlage_bleibt_der_lese_aufruf_text(ordner):
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_TXT)), medien={UNT_TXT: LEITFADEN})
    fragen = Fragen(_lesen(_eintrag(UNT_TXT)))
    _erstellen(api, fragen)
    inhalt = fragen.gesehen[0][1][0]["content"]
    assert isinstance(inhalt, str) and "beigefügt" not in inhalt


def test_aufbau_je_unterlage_gedeckelt(monkeypatch):
    monkeypatch.setattr(sa.stil_bilder, "folien_aufbau", lambda roh: "Folie 1: " + "x" * 5000)
    api = Api(_auftrag(sa.STILPROFIL_AUFTRAG, _anhang(UNT_PPTX)), medien={UNT_PPTX: _pptx([])})
    fragen = Fragen(_lesen(_eintrag(UNT_PPTX)))
    _erstellen(api, fragen)
    text = fragen.gesehen[0][1][0]["content"]
    aufbau = text.split("FOLIENAUFBAU:\n", 1)[1].split("\n", 1)[0]
    assert len(aufbau) == sa.AUFBAU_MAX == 2000


# --- Konstanten und Routen --------------------------------------------------------------------------------------

def test_konstanten_gleich_api():
    from spaces.marketing.api import marke
    assert sa.UNTERLAGEN_AUFTRAG == marke.UNTERLAGEN_AUFTRAG == einrichtung.UNTERLAGEN_AUFTRAG
    assert sa.STILPROFIL_AUFTRAG == marke.STILPROFIL_AUFTRAG == "Erstelle das Stilprofil aus diesen Unterlagen."
    assert stilprofil.UNTERLAGE_NAME.pattern == ma._UNTERLAGE.pattern


class _Antwort:
    def __init__(self, roh):
        self.roh = roh

    def read(self):
        return self.roh

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_markenapi_stil_und_unterlagen_namen(monkeypatch):
    gesehen = []

    def fake(req, timeout=None, context=None):
        gesehen.append((req.full_url, req.get_method(), req.data))
        return _Antwort(json.dumps({"ok": True, "zwecke": 1, "namen": [UNT_TXT]}).encode())
    monkeypatch.setattr(cw.urllib.request, "urlopen", fake)
    api = ma.MarkenApi("https://vm/", "K")
    zwecke = [{"dateiname": UNT_TXT, "zwecke": ["ton"], "frage": ""}]
    assert api.stil(MANDANT, {"teile": {}}, zwecke)["zwecke"] == 1
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/stil", "POST")
    assert json.loads(gesehen[-1][2]) == {"mandant": MANDANT, "stil": {"teile": {}}, "zwecke": zwecke}
    assert api.unterlagen_namen("b ä") == [UNT_TXT]
    assert gesehen[-1][:2] == ("https://vm/api/marke/arbeiter/unterlagen_namen?mandant=b%20%C3%A4", "GET")


def test_kein_import_des_marken_arbeiters():
    import ast
    import inspect
    baum = ast.parse(inspect.getsource(sa))
    oben = [n for n in baum.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not any("marken_arbeiter" in ast.unparse(n) for n in oben)
