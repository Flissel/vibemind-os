"""stilprofil: strenge Pruefung der Claude-Antwort, Zusammenfuehren, Ablage und Kurzfassung.

Ohne Modell, ohne Netz. Texte und Firmen sind erfunden.
"""
import ast
import json
import os
import sys
from pathlib import Path

import pytest

from spaces.marketing.claw import stilprofil
from spaces.marketing.claw.stil_bilder import Bild
from spaces.marketing.claw.stilprofil import (ENV, MERKMALE, UNTERLAGE_NAME, ZWECKE, kurzfassung, lesen, normal,
                                              speichern, teil_pruefen, wurzel, zusammenfuehren)

_TEXT = (
    "Die Musterwerk GmbH baut seit 1998 leise Lüfter.\n"
    "Wir liefern in   48 Stunden. Jeder Lüfter hält 10.000 Stunden.\n"
    "„Leise ist unser Standard“, sagt das Team. Wir duzen dich immer gern. "
    "Kurze Wege, klare Preise. Frag uns einfach jederzeit. Wir liefern nach ganz Europa."
)
_SAETZE = ["Wir liefern in 48 Stunden.", "Wir duzen dich immer gern.", "Kurze Wege, klare Preise.",
           "Frag uns einfach jederzeit."]


def _antwort(**ueber):
    roh = {"zwecke": ["ton", "hooks"], "frage": "", "folien": {"grund_art": "hell"},
           "ton": {"beschreibung": "Sachlich und nah.", "saetze": list(_SAETZE)},
           "hooks": ["Frag uns einfach jederzeit."],
           "fakten": [{"aussage": "Lieferung in 48 Stunden", "zitat": "Wir liefern in 48 Stunden."}]}
    roh.update(ueber)
    return roh


def _bild(zeichen: str, endung: str = "png") -> Bild:
    return Bild(kennung=zeichen * 32, endung=endung, roh=b"bild-" + zeichen.encode(), breite=800, hoehe=600,
                herkunft="Folie 1")


def _teil(*bilder: Bild, avatar: Bild | None = None) -> dict:
    return {"folien": {}, "ton": {"beschreibung": "", "saetze": []}, "hooks": [], "fakten": [],
            "bilder": [{"kennung": b.kennung, "datei": f"bilder/{b.kennung}.{b.endung}", "herkunft": b.herkunft,
                        "breite": b.breite, "hoehe": b.hoehe, "beschreibung": "Ein Lüfter"} for b in bilder],
            "avatar": f"bilder/{avatar.kennung}.{avatar.endung}" if avatar else None}


# --- teil_pruefen --------------------------------------------------------------------------------------------------

def test_gueltige_antwort_bleibt_vollstaendig():
    teil, zwecke, frage, hinweise = teil_pruefen(_antwort(), _TEXT, "pdf")
    assert set(teil) == {"folien", "ton", "hooks", "fakten"}
    assert teil["ton"]["saetze"] == _SAETZE
    assert teil["hooks"] == ["Frag uns einfach jederzeit."]
    assert teil["fakten"] == [{"aussage": "Lieferung in 48 Stunden", "zitat": "Wir liefern in 48 Stunden."}]
    assert zwecke == ["ton", "hooks"] and frage == "" and hinweise == []


def test_umformuliertes_zitat_faellt_weg():
    roh = _antwort(fakten=[{"aussage": "Lieferung in 48 Stunden", "zitat": "Wir liefern binnen 48 Stunden."},
                           {"aussage": "Seit 1998 leise Lüfter", "zitat": "seit 1998 leise Lüfter"}],
                   hooks=["Frag uns doch einfach.", "Kurze Wege, klare Preise."])
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert teil["fakten"] == [{"aussage": "Seit 1998 leise Lüfter", "zitat": "seit 1998 leise Lüfter"}]
    assert teil["hooks"] == ["Kurze Wege, klare Preise."]
    assert len(hinweise) == 2
    assert any("1 Zitat" in h for h in hinweise) and any("1 Hook" in h for h in hinweise)


def test_zahl_nicht_im_zitat_faellt_weg():
    roh = _antwort(fakten=[{"aussage": "Lieferung in 24 Stunden", "zitat": "Wir liefern in 48 Stunden."},
                           {"aussage": "hält 10.000 Stunden", "zitat": "Jeder Lüfter hält 10.000 Stunden."},
                           {"aussage": "hält 10 Stunden", "zitat": "Jeder Lüfter hält 10.000 Stunden."}])
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert [f["aussage"] for f in teil["fakten"]] == ["hält 10.000 Stunden"]
    assert len(hinweise) == 1 and "2 Fakten" in hinweise[0]


def test_anfuehrungszeichen_und_leerraum_gelten_gleich():
    assert normal("  „Leise“\n\t ist ‚gut‘ ") == '"Leise" ist "gut"'
    assert normal("Groß") == "Groß"
    roh = _antwort(hooks=['"Leise ist unser Standard",  sagt das Team.', "Wir liefern in 48 Stunden."])
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert len(teil["hooks"]) == 2 and hinweise == []


def test_merkmal_ausserhalb_faellt_weg():
    roh = _antwort(folien={"grund_art": "dunkel", "titel_lage": "unten", "logo_ecke": "keins", "farbe": "rot",
                           "dichte": ["luftig"]})
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pptx")
    assert teil["folien"] == {"grund_art": "dunkel", "logo_ecke": "keins"}
    assert len(hinweise) == 1 and "3 Folien-Merkmale" in hinweise[0]


def test_avatar_nur_bei_bild():
    roh = _antwort(zwecke=["avatar", "bilder", "zauber", "bilder"])
    _, zwecke, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert zwecke == ["bilder"]
    assert len(hinweise) == 1 and "2 Kästchen" in hinweise[0]
    _, zwecke, _, _ = teil_pruefen(roh, _TEXT, "bild")
    assert zwecke == ["bilder", "avatar"]


def test_zu_wenige_saetze_nur_beschreibung():
    roh = _antwort(ton={"beschreibung": "x" * 400, "saetze": ["Wir duzen dich immer gern.", "Erfunden ist das hier.",
                                                             "Kurze Wege, klare Preise."]})
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert teil["ton"] == {"beschreibung": "x" * 300, "saetze": []}
    assert len(hinweise) == 2


def test_grenzen_und_frage():
    hooks = _SAETZE + ["Wir duzen dich immer gern.", "Frag uns einfach jederzeit.", "Die Musterwerk GmbH baut",
                       "Jeder Lüfter hält 10.000 Stunden."]
    fakten = [{"aussage": "Lieferung in 48 Stunden", "zitat": "Wir liefern in 48 Stunden."}] * 25
    roh = _antwort(hooks=hooks, fakten=fakten, frage="  " + "Ist das euer Vorbild? " * 20)
    teil, _, frage, _ = teil_pruefen(roh, _TEXT, "pdf")
    assert len(teil["hooks"]) == 5 and len(set(teil["hooks"])) == 5
    assert len(teil["fakten"]) == 1                      # doppelte zaehlen einmal
    assert len(frage) == 200 and not frage.startswith(" ")


def test_woertlich_braucht_mindestlaenge():
    """Ein Splitter wie "Wir" steht in fast jedem Text: Ton-Satz, Hook und Zitat brauchen mindestens
    WOERTLICH_MIN_ZEICHEN Zeichen UND WOERTLICH_MIN_WOERTER Woerter (nach `normal`)."""
    assert (stilprofil.WOERTLICH_MIN_ZEICHEN, stilprofil.WOERTLICH_MIN_WOERTER) == (20, 4)
    roh = _antwort(hooks=["Wir", "Kurze Wege, klare", "Die Musterwerk GmbH baut", "Jeder Lüfter hält 10.000"],
                   ton={"beschreibung": "Nah.", "saetze": _SAETZE + ["Frag uns", "Wir liefern in"]},
                   fakten=[{"aussage": "Lieferung nach Europa", "zitat": "Europa"},
                           {"aussage": "Wir liefern nach ganz Europa", "zitat": "nach ganz Europa."}])
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    # 19 Zeichen / 3 Woerter fallen weg, 24 Zeichen / 4 Woerter bleiben
    assert teil["hooks"] == ["Die Musterwerk GmbH baut", "Jeder Lüfter hält 10.000"]
    assert teil["ton"]["saetze"] == _SAETZE
    assert teil["fakten"] == []
    assert "2 Hooks zu kurz (unter 20 Zeichen oder 4 Wörtern)." in hinweise
    assert "2 Ton-Sätze zu kurz (unter 20 Zeichen oder 4 Wörtern)." in hinweise
    assert "2 Zitate zu kurz (unter 20 Zeichen oder 4 Wörtern)." in hinweise
    assert not any("wörtlich" in h for h in hinweise)


_ANTEIL_HINWEIS = "Fakt{} mit Wörtern, die nicht im Zitat stehen, weggelassen."


def test_fakt_braucht_genug_woerter_aus_dem_zitat():
    """Die Aussage ist frei formuliert, gibt aber nur wieder, was im Zitat steht: mindestens FAKT_WORTANTEIL der
    verschiedenen Inhaltswoerter (ab 4 Buchstaben, gross/klein egal) stehen im Zitat. Ein einziges gemeinsames
    Wort reicht nicht mehr."""
    assert stilprofil.FAKT_WORTANTEIL == 0.6
    zitat = "Kurze Wege, klare Preise."
    roh = _antwort(fakten=[{"aussage": "Marktführer in ganz Deutschland", "zitat": zitat},
                           {"aussage": "Wir sind gut", "zitat": "Wir duzen dich immer gern."},   # nur kurze Woerter
                           {"aussage": "PREISE sind transparent", "zitat": zitat},               # 1 von 3 Woertern
                           {"aussage": "Kurze WEGE und klare Preise", "zitat": zitat}])
    teil, _, _, hinweise = teil_pruefen(roh, _TEXT, "pdf")
    assert teil["fakten"] == [{"aussage": "Kurze WEGE und klare Preise", "zitat": zitat}]
    assert hinweise == ["3 " + _ANTEIL_HINWEIS.format("en")]


_BAECKEREI = (
    "Unser Sauerteig reift mindestens 24 Stunden, bevor er in den Ofen kommt. "
    "Wir backen jeden Morgen 400 Brötchen aus Mehl von Mühlen aus der Region. "
    "Was übrig bleibt, geht jeden Abend an die Tafel in unserer Stadt. "
    "Unser Café öffnet um 7 Uhr und schließt um 18 Uhr. "
    "Drei Filialen, ein Anspruch: ehrliches Handwerk."
)


def _nur_fakten(*fakten: dict) -> dict:
    return _antwort(ton={"beschreibung": "", "saetze": []}, hooks=[], fakten=list(fakten))


@pytest.mark.parametrize("aussage, zitat", [
    ("Der Sauerteig reift mindestens 24 Stunden.",
     "Unser Sauerteig reift mindestens 24 Stunden, bevor er in den Ofen kommt."),
    ("Die Bäckerei backt jeden Morgen 400 Brötchen mit Mehl von regionalen Mühlen.",
     "Wir backen jeden Morgen 400 Brötchen aus Mehl von Mühlen aus der Region."),
    ("Übriges Brot geht abends an die Tafel der Stadt.",
     "Was übrig bleibt, geht jeden Abend an die Tafel in unserer Stadt."),
    ("Das Café öffnet um 7 Uhr und schließt um 18 Uhr.", "Unser Café öffnet um 7 Uhr und schließt um 18 Uhr."),
])
def test_fakt_aus_dem_probelauf_besteht(aussage, zitat):
    """Gleiche erste 5 Buchstaben zaehlen als dasselbe Wort ("regionalen"/"Region", "abends"/"Abend")."""
    assert stilprofil._lang_genug(normal(zitat))
    teil, _, _, hinweise = teil_pruefen(_nur_fakten({"aussage": aussage, "zitat": zitat}), _BAECKEREI, "pdf")
    assert teil["fakten"] == [{"aussage": aussage, "zitat": zitat}] and hinweise == []


def test_fakt_mit_zusatzbehauptung_faellt():
    """Aus dem Probelauf: zwei von sechs Woertern im Zitat, der Samstag und die Backstube sind erfunden."""
    zitat = "Drei Filialen, ein Anspruch: ehrliches Handwerk."
    assert stilprofil._lang_genug(normal(zitat))                    # faellt nicht schon an der Mindestlaenge
    roh = _nur_fakten({"aussage": "Es gibt drei Filialen, und samstags gibt es Einblick in die Backstube.",
                       "zitat": zitat})
    teil, _, _, hinweise = teil_pruefen(roh, _BAECKEREI, "pdf")
    assert teil["fakten"] == []
    assert hinweise == ["1 " + _ANTEIL_HINWEIS.format("")]


def test_kein_objekt_ergibt_leeren_teil():
    teil, zwecke, frage, hinweise = teil_pruefen(["kaputt"], _TEXT, "pdf")
    assert teil == {"folien": {}, "ton": {"beschreibung": "", "saetze": []}, "hooks": [], "fakten": []}
    assert zwecke == [] and frage == "" and len(hinweise) == 1


def test_leere_saetze_gelten_nicht():
    roh = _antwort(hooks=["", "   ", None], fakten=[{"aussage": "x", "zitat": ""}])
    teil, _, _, _ = teil_pruefen(roh, _TEXT, "pdf")
    assert teil["hooks"] == [] and teil["fakten"] == []


def test_unterlage_name_gleich_marken_arbeiter():
    # Aus dem Quelltext gelesen: der Import von marken_arbeiter zieht den ganzen Arbeiter nach.
    quelle = Path(__file__).parents[2] / "workers" / "marken_arbeiter.py"
    muster = [z.value.args[0].value for z in ast.parse(quelle.read_text("utf-8")).body
              if isinstance(z, ast.Assign) and any(getattr(t, "id", "") == "_UNTERLAGE" for t in z.targets)]
    assert muster == [UNTERLAGE_NAME.pattern]
    assert ZWECKE == ("folien", "design", "bilder", "ton", "hooks", "inhalt", "avatar", "stimme")
    assert MERKMALE["akzent_form"] == ("balken", "linie", "flaeche", "keine")


# --- zusammenfuehren -----------------------------------------------------------------------------------------------

def test_zusammenfuehren_ersetzt_nur_gelesene():
    alt = {"fassung": 1, "erstellt_am": "2026-12-01T10:00:00",
           "teile": {"a.pdf": {"hooks": ["alt a"]}, "b.pptx": {"hooks": ["alt b"]}}}
    profil = zusammenfuehren(alt, {"a.pdf": {"hooks": ["neu a"]}, "c.md": {"hooks": ["neu c"]}},
                             {"a.pdf", "b.pptx", "c.md"}, "2026-12-10T12:00:00")
    assert profil == {"fassung": 1, "erstellt_am": "2026-12-10T12:00:00",
                      "teile": {"a.pdf": {"hooks": ["neu a"]}, "b.pptx": {"hooks": ["alt b"]},
                                "c.md": {"hooks": ["neu c"]}}}
    assert alt["teile"]["a.pdf"] == {"hooks": ["alt a"]}       # alt bleibt unveraendert


def test_zusammenfuehren_entfernte_unterlage_faellt_weg():
    alt = {"teile": {"a.pdf": {}, "weg.pdf": {}}}
    profil = zusammenfuehren(alt, {"auch-weg.md": {}}, {"a.pdf"}, "jetzt")
    assert list(profil["teile"]) == ["a.pdf"]
    assert zusammenfuehren(None, {}, set(), "jetzt")["teile"] == {}
    assert zusammenfuehren({"teile": "kaputt"}, {"a.pdf": {}}, {"a.pdf"}, "jetzt")["teile"] == {"a.pdf": {}}


# --- speichern / lesen ---------------------------------------------------------------------------------------------

def test_speichern_schreibt_profil_und_bilder(tmp_path):
    b1, b2 = _bild("a"), _bild("b", "jpg")
    profil = {"fassung": 1, "erstellt_am": "jetzt", "teile": {"a.pdf": _teil(b1), "f.png": _teil(avatar=b2)}}
    assert speichern(str(tmp_path), "musterwerk", profil, [b1, b2]) == []
    ordner = tmp_path / "musterwerk"
    assert json.loads((ordner / "stilprofil.json").read_text("utf-8")) == profil
    assert (ordner / "bilder" / ("a" * 32 + ".png")).read_bytes() == b1.roh
    assert (ordner / "bilder" / ("b" * 32 + ".jpg")).read_bytes() == b2.roh
    assert sorted(os.listdir(ordner)) == ["bilder", "stilprofil.json"]     # keine temp-Reste
    assert lesen(str(tmp_path), "musterwerk") == profil


def test_speichern_raeumt_verwaiste_bilder(tmp_path):
    b1, b2 = _bild("a"), _bild("b")
    speichern(str(tmp_path), "musterwerk", {"teile": {"a.pdf": _teil(b1, b2)}}, [b1, b2])
    bilder = tmp_path / "musterwerk" / "bilder"
    (bilder / "unterordner").mkdir()
    (tmp_path / "musterwerk" / "notiz.txt").write_text("bleibt", "utf-8")
    assert speichern(str(tmp_path), "musterwerk", {"teile": {"a.pdf": _teil(b1)}}, []) == []
    assert sorted(os.listdir(bilder)) == ["a" * 32 + ".png", "unterordner"]
    assert (tmp_path / "musterwerk" / "notiz.txt").exists()


def test_speichern_unbezogenes_bild_wird_nicht_abgelegt(tmp_path):
    b1, b2 = _bild("a"), _bild("c")
    speichern(str(tmp_path), "musterwerk", {"teile": {"a.pdf": _teil(b1)}}, [b1, b2])
    assert os.listdir(tmp_path / "musterwerk" / "bilder") == ["a" * 32 + ".png"]


def test_speichern_ungueltiger_mandant_schreibt_nichts(tmp_path):
    ziel = tmp_path / "ablage"
    ziel.mkdir()
    for mandant in ("../x", "..", "", "Gross", "a/b", "a\\b", "x" * 65, "-x"):
        hinweise = speichern(str(ziel), mandant, {"teile": {}}, [_bild("a")])
        assert len(hinweise) == 1
    assert os.listdir(ziel) == [] and sorted(os.listdir(tmp_path)) == ["ablage"]
    assert lesen(str(ziel), "../x") is None


def test_speichern_ohne_wurzel_hinweis(tmp_path):
    assert len(speichern("", "musterwerk", {"teile": {}}, [])) == 1


def test_speichern_nie_unter_rowboat_wissen(tmp_path, monkeypatch):
    wissen = tmp_path / "wissen"
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(wissen))
    hinweise = speichern(str(wissen / "stil"), "musterwerk", {"teile": {}}, [])
    assert len(hinweise) == 1 and not wissen.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Junction nur unter Windows")
def test_mandantenordner_als_verknuepfung_wird_nicht_benutzt(tmp_path):
    import _winapi
    fremd, ablage = tmp_path / "fremd", tmp_path / "ablage"
    fremd.mkdir()
    ablage.mkdir()
    (fremd / "stilprofil.json").write_text('{"teile": {}}', "utf-8")
    _winapi.CreateJunction(str(fremd), str(ablage / "musterwerk"))
    assert len(speichern(str(ablage), "musterwerk", {"teile": {}}, [])) == 1
    assert lesen(str(ablage), "musterwerk") is None
    assert os.listdir(fremd) == ["stilprofil.json"]


def test_lesen_kaputte_datei_none(tmp_path):
    ordner = tmp_path / "musterwerk"
    assert lesen(str(tmp_path), "musterwerk") is None                     # fehlt
    ordner.mkdir()
    for inhalt in ("{kaputt", "[1, 2]", '{"teile": 3}', "\xff\xfe"):
        (ordner / "stilprofil.json").write_bytes(inhalt.encode("latin-1"))
        assert lesen(str(tmp_path), "musterwerk") is None
    (ordner / "stilprofil.json").write_text("[" * 100_000, "utf-8")
    assert lesen(str(tmp_path), "musterwerk") is None


# --- kurzfassung ---------------------------------------------------------------------------------------------------

def test_kurzfassung_zaehlt():
    b1 = _bild("a")
    teil = _teil(b1, avatar=b1)
    teil.update(folien={"grund_art": "hell"}, ton={"beschreibung": "Sachlich.", "saetze": ["x"]},
                hooks=["h1", "h2"], fakten=[{"aussage": "a", "zitat": "a"}])
    k = kurzfassung({"erstellt_am": "jetzt", "teile": {"a.pdf": teil}}, [f"h{i}" for i in range(15)])
    assert k == {"erstellt_am": "jetzt",
                 "teile": {"a.pdf": {"folien": {"grund_art": "hell"}, "ton": "Sachlich.", "hooks": 2, "fakten": 1,
                                     "bilder": 1, "avatar": True}},
                 "hinweise": [f"h{i}" for i in range(10)]}


def test_kurzfassung_hoechstens_16kb():
    teile = {f"unt-{i:032x}.pdf": {"ton": {"beschreibung": "ä" * 300}, "hooks": [], "fakten": []}
             for i in range(60)}
    k = kurzfassung({"erstellt_am": "jetzt", "teile": teile}, ["ö" * 500] * 10)
    assert len(json.dumps(k)) <= 16 * 1024
    assert len(json.dumps(k, ensure_ascii=False).encode("utf-8")) <= 16 * 1024
    assert len(k["teile"]) == 60                                         # gekuerzt wird nur der Ton
    viele = {f"unt-{i:032x}.pdf": {} for i in range(400)}
    k = kurzfassung({"erstellt_am": "jetzt", "teile": viele}, [])
    assert len(json.dumps(k)) <= 16 * 1024 and k["hinweise"]


def test_wurzel_leer_ist_none(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert wurzel() is None
    monkeypatch.setenv(ENV, "   ")
    assert wurzel() is None
    monkeypatch.setenv(ENV, str(tmp_path))
    assert wurzel() == str(tmp_path)
    assert stilprofil.ENV == "MARKETING_STIL_ABLAGE"
