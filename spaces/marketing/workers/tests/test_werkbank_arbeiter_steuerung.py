"""Werkbank-Arbeiter: Schreibvorgabe und Aufbau nach der Video-Steuerung aus Konzept und Marke (27.12.2026).

Die Werte des Konzepts stehen in eingabe.konzept.steuerung, die der Marke im Kopfteil ihrer Marke.md (hier als
eingespritztes Profil). Ohne gesetzten Wert bleibt alles, wie es war (test_steuerung_bestand vergleicht die Bytes)."""
from __future__ import annotations

import json
import logging

import pytest

from spaces.marketing.claw import stil_werkbank, stilprofil, video_anrede, video_kontext, video_texte
from spaces.marketing.claw.markenprofil import Profil
from spaces.marketing.claw.video_steuerung import BUENDEL, GRUNDSATZ
from spaces.marketing.claw.video_vorgabe import AUFBAU_KONZEPT, BAUSTEINE, ZIELGRUPPE_MAX, aufbau, schreibvorgabe
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_B, BILD, GLIEDERUNG, SATZ, F,  # noqa: F401
                                                                    FakeApi, Fragen, _konzept, szene_dict, werk, zeile)
from spaces.marketing.workers.werkbank_arbeiter import Vorgaben, ein_durchlauf

LOCKER = {**GRUNDSATZ, "ton": "locker"}
FORTBILDUNG = BUENDEL["fortbildung"]
ALTER_SATZ = "Dieser Satz steht nur in der alten Vorgabe."


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in ("WERKBANK_ERKLAER", "WERKBANK_ERKLAER_MARKEN", stilprofil.ENV):
        monkeypatch.delenv(name, raising=False)


class Marke:
    """Eingespritzter Profil-Leser: Kopfwerte und Abschnitte je Mandant (casefold); merkt sich jeden Aufruf."""

    def __init__(self, werte=None, zielgruppe="", je=None):
        self.je = je if je is not None else {"vibemind": (werte or {}, zielgruppe)}
        self.rufe = []

    def __call__(self, mandant, name):
        self.rufe.append((mandant, name))
        werte, zielgruppe = self.je.get(mandant.casefold(), ({}, ""))
        return Profil(werte=dict(werte), abschnitte={"Zielgruppe": zielgruppe} if zielgruppe else {})


def kaputt(mandant, name):
    raise OSError("geheimer Pfad")


class Mitschrift(Fragen):
    """Wie Fragen, merkt sich dazu jeden System-Prompt."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.systeme = []

    def __call__(self, system, nachricht):
        self.systeme.append(system)
        return super().__call__(system, nachricht)


def _c(marke=None):
    return wa._Lauf(FakeApi(), fragen=None, kontext=None, sprechen=None, rendern=None, fertigstellen=None, warte=None,
                    marke=None, ordner=None, brief=lambda: ALTER_SATZ, jetzt=lambda: 0.0, heute=None,
                    marken_profil=marke)


def _werk(steuerung=None, *, konzept=None, **eingabe):
    """Ein Werk; mit `steuerung` oder `konzept` traegt es ein Konzept."""
    e = {"thema": "Thema", "beschreibung": "Text", **eingabe}
    if steuerung is not None or konzept is not None:
        e["konzept"] = {**(konzept or {"name": "Reihe 1"}),
                        **({"steuerung": steuerung} if steuerung is not None else {})}
    return werk(eingabe=e)


def _gefragt(F, w, marke):
    """(System-Prompt, Nachricht) der ersten Frage eines Durchlaufs."""
    f = Mitschrift()
    ein_durchlauf(FakeApi([w]), fragen=f, marken_profil=marke, **{**F, "brief": lambda: ALTER_SATZ})
    return f.systeme[0], f.nachrichten[0]


# --- ohne Wert: wie bisher ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("marke", [None, Marke(), Marke({"akzent": "#112233"}, "Praxen"),
                                   Marke({"video_buendel": "bisher"}), Marke({"video_ton": "lustig"}), kaputt])
def test_ohne_wert_bleibt_alles_wie_bisher(F, marke):
    assert wa._vorgaben(_c(marke), _werk()) is None
    assert wa._brief_mit_stil(_c(marke), _werk()) == ALTER_SATZ
    system, nachricht = _gefragt(F, _werk(), marke)
    assert (system, nachricht) == _gefragt(F, _werk(), None)
    assert ALTER_SATZ in system and video_texte.AUFBAU_FEST in nachricht


def test_konzept_ohne_steuerung_bleibt_wie_bisher(F):
    w = {**_werk(konzept=_konzept()), "gliederung_wunsch": "Kürzer", "gliederung": GLIEDERUNG, "gliederung_fassung": 1}
    assert wa._vorgaben(_c(Marke()), w) is None
    assert video_texte.AUFBAU_FEST in _gefragt(F, w, Marke())[1]


# --- Marke und Konzept ----------------------------------------------------------------------------------------------

def test_ein_wert_der_marke_bringt_den_grundsatz_mit(F):
    v = wa._vorgaben(_c(Marke({"video_ton": "locker"})), _werk())
    assert v == Vorgaben(LOCKER, "")
    system, _ = _gefragt(F, _werk(), Marke({"video_ton": "locker"}))
    assert ALTER_SATZ not in system
    for schluessel, wert in LOCKER.items():
        assert BAUSTEINE[schluessel][wert] in system
    assert BAUSTEINE["ton"][GRUNDSATZ["ton"]] not in system


def test_alter_zielgruppen_satz_faellt_mit_steuerung_weg():
    c = _c(Marke({"video_ton": "locker"}))
    c.brief = wa._brief
    alt = "(Entscheider, 34 und älter, keine Technikfans)"
    assert alt in wa._brief() and alt not in wa._brief_mit_stil(c, _werk())


def test_szenen_bekommen_dieselbe_vorgabe(F):
    w = {**_werk(), "gliederung_stand": "text_ok", "gliederung": GLIEDERUNG, "szenen": [zeile(n) for n in range(1, 4)]}
    system, nachricht = _gefragt(F, w, Marke({"video_ton": "locker"}, "Praxen"))
    assert "Schreibe die folgenden Szenen" in nachricht
    assert schreibvorgabe(LOCKER, "Praxen") in system and ALTER_SATZ not in system


def test_konzept_schlaegt_marke():
    v = wa._vorgaben(_c(Marke({"video_ton": "locker", "video_buendel": "jung_locker"})), _werk(dict(FORTBILDUNG)))
    assert v.steuerung == FORTBILDUNG


@pytest.mark.parametrize("roh", [None, {}, "locker", [], {**GRUNDSATZ, "ton": "lustig"},
                                 {k: v for k, v in GRUNDSATZ.items() if k != "belege"}])
def test_ungueltige_steuerung_zaehlt_als_nicht_vorhanden(caplog, roh):
    """Festlegung 12: dann gilt die Marke; genau eine Logzeile, ohne den Inhalt."""
    w = _werk(konzept={"name": "Reihe 1", "steuerung": roh})
    with caplog.at_level(logging.WARNING, logger="werkbank_arbeiter"):
        c = _c(Marke({"video_anrede": "du"}))
        assert wa._vorgaben(c, w).steuerung == {**GRUNDSATZ, "anrede": "du"}
        wa._vorgaben(c, w)
        assert len(caplog.records) == 1 and "lustig" not in caplog.text and "Reihe 1" not in caplog.text
        assert wa._vorgaben(_c(), w) is None


def test_gueltige_oder_fehlende_steuerung_steht_nicht_im_log(caplog):
    with caplog.at_level(logging.WARNING, logger="werkbank_arbeiter"):
        for w in (_werk(), _werk(konzept={"name": "x"}), _werk(dict(GRUNDSATZ))):
            wa._vorgaben(_c(Marke()), w)
    assert not caplog.records


def test_profil_leser_wirft_wie_ohne_marke(caplog):
    with caplog.at_level(logging.WARNING, logger="werkbank_arbeiter"):
        assert wa._vorgaben(_c(kaputt), _werk()) is None
        assert wa._vorgaben(_c(kaputt), _werk(dict(FORTBILDUNG))) == Vorgaben(FORTBILDUNG, "")
    assert "geheim" not in caplog.text


@pytest.mark.parametrize("eingabe", [None, "Text", {}, {"konzept": "x"}, {"konzept": ["x"]}, {"zielgruppe": 5}])
def test_kaputte_eingabe_wirft_nie(eingabe):
    assert wa._vorgaben(_c(Marke()), {**werk(), "eingabe": eingabe}) is None
    assert wa._vorgaben(_c(Marke({"video_ton": "locker"})), {**werk(), "eingabe": eingabe}) == Vorgaben(LOCKER, "")


# --- Zielgruppe -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("konzept,eingabe,marke,soll", [
    ("Aus dem Konzept", "Aus dem Auftrag", "Aus der Marke", "Aus dem Konzept"),
    ("  ", "Aus dem Auftrag", "Aus der Marke", "Aus dem Auftrag"),
    (None, "", "- Praxen\n- Kliniken im\tNorden", "- Praxen - Kliniken im Norden"),
    (None, None, "", "")])
def test_zielgruppe_nach_festlegung_8(konzept, eingabe, marke, soll):
    w = _werk(dict(FORTBILDUNG), konzept={"zielgruppe": konzept}, zielgruppe=eingabe)
    c = _c(Marke({}, marke))
    assert wa._vorgaben(c, w).zielgruppe == soll
    zeilen = [z for z in wa._brief_mit_stil(c, w).splitlines() if z.startswith("Zielgruppe:")]
    assert zeilen == ([f'Zielgruppe: "{soll}"'] if soll else [])


def test_lange_zielgruppe_wird_gekuerzt():
    text = wa._brief_mit_stil(_c(Marke({"video_ton": "locker"}, "wort " * 200)), _werk())
    zeile_ = next(z for z in text.splitlines() if z.startswith("Zielgruppe:"))
    assert len(zeile_) <= len("Zielgruppe: ") + ZIELGRUPPE_MAX + 2          # die Anfuehrungszeichen


# --- wessen Profil --------------------------------------------------------------------------------------------------

def test_eigene_marke_mit_ihrem_namen():
    for name, soll in (("Muster GmbH", "Muster GmbH"), ("  ", "VibeMind"), (None, "VibeMind")):
        marke = Marke()
        wa._vorgaben(_c(marke), {**_werk(), "mandant_name": name})
        assert marke.rufe == [("VibeMind", soll)]


def _erklaer(monkeypatch, zusatz=""):
    """Der Mandant vibemind laeuft im Aussehen von firma-a, mit `zusatz` "+fakten" auch mit deren Fakten."""
    monkeypatch.setenv("WERKBANK_ERKLAER", "1")
    monkeypatch.setenv("WERKBANK_ERKLAER_MARKEN", f"Reihe *=Firma-A|Muster GmbH||vibemind{zusatz}")
    monkeypatch.setattr(stil_werkbank, "hat_profil", lambda m: m == "firma-a")


def _zwei_marken(eigene="Eigene", werte=None):
    return Marke(je={"vibemind": ({"video_ton": "nuechtern"}, eigene),
                     "firma-a": ({"video_ton": "locker"} if werte is None else werte, "Fremde")})


FREMD, EIGEN = ("firma-a", "firma-a"), ("VibeMind", "Eigener Name")


@pytest.mark.parametrize("zusatz,eigene,soll,rufe", [
    ("", "Eigene", "Eigene", [FREMD, EIGEN]), ("", "", "", [FREMD, EIGEN]), ("+fakten", "Eigene", "Fremde", [FREMD])])
def test_fremde_erklaer_marke_gibt_werte_aber_zielgruppe_nur_mit_fakten(monkeypatch, zusatz, eigene, soll, rufe):
    """Freier Text einer fremden Marke kommt nur mit "+fakten" in den Prompt (fakten_mandant), ihre Werte immer."""
    _erklaer(monkeypatch, zusatz)
    c = _c(_zwei_marken(eigene))
    w = {**_werk(konzept={"name": "Reihe 1"}), "mandant_name": "Eigener Name"}
    assert wa._vorgaben(c, w) == Vorgaben(LOCKER, soll) and c.marken_profil.rufe == rufe
    text = wa._brief_mit_stil(c, w)
    assert ("Zielgruppe: " in text) is bool(soll) and ("Fremde" in text) is (soll == "Fremde")


def test_zweites_profil_nur_wenn_noetig(monkeypatch):
    _erklaer(monkeypatch)
    for marke, w in ((_zwei_marken(), _werk(konzept={"name": "Reihe 1", "zielgruppe": "Konzept"})),
                     (_zwei_marken(), _werk(konzept={"name": "Reihe 1"}, zielgruppe="Auftrag")),
                     (_zwei_marken(werte={}), _werk(konzept={"name": "Reihe 1"}))):      # kein Wert gesetzt
        wa._vorgaben(_c(marke), w)
        assert marke.rufe == [FREMD]


# --- Reel, Merken, Betrieb ------------------------------------------------------------------------------------------

def test_reel_hat_keine_vorgaben_und_liest_nichts():
    marke = Marke({"video_ton": "locker"})
    assert wa._vorgaben(_c(marke), _werk(dict(FORTBILDUNG), kurzvideo={})) is None
    assert marke.rufe == []


def test_je_auftrag_einmal_je_durchlauf_gelesen():
    marke = Marke({"video_ton": "locker"})
    c, a, b = _c(marke), _werk(), {**_werk(), "auftrag": AID_B}
    erste = wa._vorgaben(c, a)
    marke.je = {}                                             # eine Aenderung mitten im Durchlauf wirkt noch nicht
    assert wa._vorgaben(c, dict(a)) is erste and len(marke.rufe) == 1
    assert wa._vorgaben(c, b) is None and wa._vorgaben(c, b) is None and len(marke.rufe) == 2
    assert wa._vorgaben(_c(marke), a) is None                 # der naechste Durchlauf liest neu


def test_ein_fehler_wird_auch_gemerkt(monkeypatch):
    rufe = []

    def feststellen(c, w):
        rufe.append(w["auftrag"])
        raise RuntimeError("kaputt")
    monkeypatch.setattr(wa, "_vorgaben_feststellen", feststellen)
    c, w = _c(Marke({"video_ton": "locker"})), _werk()
    assert wa._vorgaben(c, w) is None and wa._vorgaben(c, w) is None and len(rufe) == 1


def test_steuerung_ist_nicht_aenderbar():
    quelle = dict(LOCKER)
    v = Vorgaben(quelle, "")
    with pytest.raises(TypeError):
        v.steuerung["ton"] = "nuechtern"
    quelle["ton"] = "nuechtern"
    assert v.steuerung == LOCKER and list(v.steuerung) == list(LOCKER)


def test_betrieb_liest_marke_md_und_tests_nie_die_echte(tmp_path, monkeypatch):
    ordner = tmp_path / "Muster GmbH"
    ordner.mkdir()
    (ordner / "Marke.md").write_text("---\nakzent: #112233\n---\n## Zielgruppe\nPraxen\n", encoding="utf-8")
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path))
    betrieb = wa._Lauf(FakeApi(), None, None, wa.szene_sprechen, None, None, None, None, None, None,
                       lambda: 0.0, None)
    profil = betrieb.marken_profil("firma-a", "Muster GmbH")
    assert profil.werte["akzent"] == "#112233" and profil.abschnitte["Zielgruppe"] == "Praxen"
    assert _c().marken_profil is None


def test_von_der_echten_marke_md_bis_zum_prompt(F, tmp_path, monkeypatch):
    """Der Leser des Betriebs liest die Datei, und als Material geht sie ohne die Video-Vorgaben ans Modell."""
    ordner = tmp_path / "Muster GmbH"
    ordner.mkdir()
    (ordner / "Marke.md").write_text("---\nakzent: #112233\nvideo_ton: locker\n---\n## Zielgruppe\nPraxen im Norden\n"
                                     "## Angebote\n" + SATZ, encoding="utf-8")     # zu kurz gilt sie als leer
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path))

    def kontext(mandant, frage, konzept_pfad=None, stil_mandant=None):
        return video_kontext.holen(mandant, frage, quellen=lambda: {"ok": False}, dokumente=lambda *a: {})

    w = {**_werk(), "mandant": "Muster GmbH", "mandant_name": "Muster GmbH"}
    for stand in ({}, {"gliederung_stand": "text_ok", "gliederung": GLIEDERUNG, "szenen": [zeile(1)]}):
        system, nachricht = _gefragt({**F, "kontext": kontext}, {**w, **stand}, wa.marken_profil_lesen)
        assert BAUSTEINE["ton"]["locker"] in system and 'Zielgruppe: "Praxen im Norden"' in system
        assert "akzent: #112233" in nachricht                       # die Marke.md steht als Material da
        assert "video_" not in system and "video_" not in nachricht


# --- Aufbau der Gliederung ------------------------------------------------------------------------------------------

def test_gliederung_ohne_konzept_bekommt_den_aufbau_der_steuerung(F):
    _, nachricht = _gefragt(F, _werk(), Marke({"video_buendel": "jung_locker"}))
    assert aufbau(BUENDEL["jung_locker"]) in nachricht
    assert video_texte.AUFBAU_FEST not in nachricht and AUFBAU_KONZEPT not in nachricht


@pytest.mark.parametrize("steuerung,marke", [(dict(FORTBILDUNG), Marke()), (None, Marke({"video_ton": "locker"}))])
def test_gliederung_mit_konzept_und_wunsch_folgt_dem_konzept(F, steuerung, marke):
    w = {**_werk(steuerung, konzept=_konzept()), "gliederung_wunsch": "Kürzer", "gliederung": GLIEDERUNG,
         "gliederung_fassung": 1}
    _, nachricht = _gefragt(F, w, marke)
    assert AUFBAU_KONZEPT in nachricht and video_texte.AUFBAU_FEST not in nachricht
    assert not any(z in nachricht for z in aufbau(FORTBILDUNG).splitlines())


# --- Stilprofil -----------------------------------------------------------------------------------------------------

def test_stilprofil_haengt_hinter_der_vorgabe_und_weicht_ihr(tmp_path, monkeypatch):
    (tmp_path / "vibemind").mkdir()
    (tmp_path / "vibemind" / stilprofil.DATEI).write_text(json.dumps({"fassung": 1, "teile": {"a.pdf": {
        "ton": {"beschreibung": "Nahbar.", "saetze": ["Wir packen das an."]}, "hooks": ["Was wäre, wenn?"]}}}),
        encoding="utf-8")
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))
    w = {**_werk(dict(FORTBILDUNG)), "mandant": "vibemind"}
    text = wa._brief_mit_stil(_c(Marke()), w)
    assert text == schreibvorgabe(FORTBILDUNG) + "\n\n" + stil_werkbank.schreibvorgabe("vibemind", FORTBILDUNG)
    assert "Wir packen das an." in text and "Was wäre, wenn?" not in text
    ohne = wa._brief_mit_stil(_c(Marke()), {**_werk(), "mandant": "vibemind"})
    assert ohne == ALTER_SATZ + "\n\n" + stil_werkbank.schreibvorgabe("vibemind") and "Was wäre, wenn?" in ohne


# --- Anrede als Pruefung der Szene ----------------------------------------------------------------------------------

MIT_DU = SATZ + " Das hilft dir."
MIT_SIE = SATZ + " So sparen Sie Zeit."
SIE, DU = {"video_anrede": "sie"}, {"video_anrede": "du"}


def _szene(F, text, marke, *, danach=None, aendert_text=True, werk_=None, **zeile_kw):
    """(api, fragen) nach einem Durchlauf mit Szene 3: `text` in der ersten Antwort, `danach` in der Nachfrage."""
    def szene(nr, nachricht):
        nachfrage = "Deine letzte Antwort" in nachricht
        return szene_dict(nr, sprechtext=danach if nachfrage and danach else text, aendert_text=aendert_text)
    w = {**(werk_ or _werk()), "gliederung_stand": "text_ok", "gliederung": GLIEDERUNG,
         "szenen": [zeile(3, **zeile_kw)]}
    api, f = FakeApi([w]), Fragen(szene=szene)
    ein_durchlauf(api, fragen=f, marken_profil=Marke(marke), **F)
    return api, f


@pytest.mark.parametrize("text,marke,wort", [(MIT_DU, SIE, "dir"), (MIT_SIE, DU, "Sie")])
def test_falsche_anrede_eine_nachfrage_dann_hinweis_und_aufgabe(F, text, marke, wort):
    api, f = _szene(F, text, marke)
    assert len(f.nachrichten) == 2 and not api.rufe("szene_text")
    nachfrage = f.nachrichten[1].split("# Deine letzte Antwort")[1]
    assert f"Szene 3: {video_anrede.ANFANG}" in nachfrage and f"„{wort}“" in nachfrage
    satz = "Szene 3: Die Anrede passt nicht zur Vorgabe – bitte Wunsch ergänzen."
    assert [(h["key"], h["satz"]) for h in api.rufe("hinweis")] == [("anrede_s3_f0", satz)]
    assert [a["grund"] for a in api.rufe("szene_aufgegeben")] == [satz]


def test_nachfrage_behebt_die_anrede(F):
    api, f = _szene(F, MIT_DU, SIE, danach=MIT_SIE)
    assert len(f.nachrichten) == 2 and not api.rufe("hinweis")
    assert [t["sprechtext"] for t in api.rufe("szene_text")] == [MIT_SIE]


@pytest.mark.parametrize("text,marke", [(MIT_SIE, SIE), (MIT_DU, DU), (MIT_DU, {}), (MIT_SIE, {}),
                                        (MIT_DU, {"video_buendel": "bisher"})])
def test_passende_anrede_oder_keine_steuerung_ohne_nachfrage(F, text, marke):
    api, f = _szene(F, text, marke)
    assert len(f.nachrichten) == 1 and len(api.rufe("szene_text")) == 1


def test_anrede_des_konzepts_schlaegt_die_der_marke(F):
    api, f = _szene(F, MIT_DU, DU, werk_=_werk(dict(FORTBILDUNG)))
    assert len(f.nachrichten) == 2 and api.rufe("hinweis")[0]["key"] == "anrede_s3_f0"


def test_nur_das_bild_neu_prueft_den_alten_text_nicht(F):
    alt = dict(wunsch="anderes Bild", rueckgabe_von="clip", sprechtext=MIT_DU, bild=BILD)
    api, f = _szene(F, "ganz anders", SIE, aendert_text=False, **alt)
    assert len(f.nachrichten) == 1 and len(api.rufe("szene_bild")) == 1 and not api.rufe("szene_text")


def test_neuer_text_einer_zurueckgegebenen_szene_wird_geprueft(F):
    alt = dict(wunsch="anderes Bild", sprechtext=MIT_SIE, bild=BILD)
    api, f = _szene(F, MIT_DU, SIE, rueckgabe_von="clip", **alt)
    assert len(f.nachrichten) == 2 and api.rufe("hinweis")
    api, f = _szene(F, MIT_DU, SIE, aendert_text=False, rueckgabe_von="text", **alt)
    assert len(f.nachrichten) == 2 and api.rufe("hinweis")          # am Text-Tor geht der neue Text immer hinaus


def test_wunsch_zur_anrede_geht_vor(F):
    zurueck = dict(rueckgabe_von="text", sprechtext=MIT_SIE, bild=BILD)
    api, f = _szene(F, MIT_DU, SIE, wunsch="bitte duzen", **zurueck)
    assert len(f.nachrichten) == 1 and len(api.rufe("szene_text")) == 1
    api, f = _szene(F, MIT_DU, SIE, wunsch="mach du das kürzer", **zurueck)
    assert len(f.nachrichten) == 2 and not api.rufe("szene_text")


def _ohne_nachfrage(F, text, marke, **kw):
    """Der erste Text geht hinaus: eine Frage an das Modell, kein Hinweis, die Szene ist angenommen."""
    api, f = _szene(F, text, marke, **kw)
    return (len(f.nachrichten) == 1 and not api.rufe("hinweis")
            and [t["sprechtext"] for t in api.rufe("szene_text")] == [text])


def _beanstandet(F, text, marke, **kw):
    """Nachfrage, dann Hinweis und keine angenommene Szene."""
    api, f = _szene(F, text, marke, **kw)
    return (len(f.nachrichten) == 2 and [h["key"] for h in api.rufe("hinweis")] == ["anrede_s3_f0"]
            and not api.rufe("szene_text"))


@pytest.mark.parametrize("text,marke", [(MIT_DU, SIE), (MIT_SIE, DU)])
@pytest.mark.parametrize("tor", ["text", "clip"])
def test_anrede_der_vorigen_fassung_geht_vor(F, text, marke, tor):
    """Ein frueherer Wunsch hat die Anrede geaendert, der neue sagt nichts dazu ("kürzer")."""
    assert _ohne_nachfrage(F, text, marke, wunsch="kürzer", rueckgabe_von=tor, sprechtext=text, bild=BILD)
    neutral = dict(wunsch="kürzer", rueckgabe_von=tor, sprechtext=SATZ, bild=BILD)
    assert _beanstandet(F, text, marke, **neutral)


@pytest.mark.parametrize("zusatz", [
    {"gliederung_wuensche": [{"text": "Bitte duzen", "zeit": "z", "tor": "gliederung"}, {"text": "Kürzer"}]},
    {"gliederung_wunsch": "Sag Du"}])
def test_anrede_aus_auftrag_oder_gliederungswunsch_geht_vor(F, zusatz):
    assert _ohne_nachfrage(F, MIT_DU, SIE, werk_={**_werk(), **zusatz})
    assert _ohne_nachfrage(F, MIT_DU, SIE, werk_=_werk(beschreibung="Ein Video zur Liste. Bitte duzen."))


def test_auftrag_nur_in_du_form_hebt_die_pruefung_nicht_auf(F):
    text = "Zeig, wie du die Liste füllst. Sag dabei, was sie dir bringt."
    assert _beanstandet(F, MIT_DU, SIE, werk_=_werk(beschreibung=text))


def test_mit_konzept_zaehlt_die_beschreibung_nicht(F):
    """Dann ist die Beschreibung nur Kernaussage und Abschluss des Konzepts, kein Wunsch."""
    w = _werk(dict(FORTBILDUNG), beschreibung="Bitte duzen.")
    assert _beanstandet(F, MIT_DU, SIE, werk_=w)


@pytest.mark.parametrize("feld", ["hook", "abschluss"])
def test_konzept_ohne_steuerung_mit_eigener_anrede_geht_vor(F, feld):
    konzept = {"name": "Reihe 1", feld: "So findest du alles wieder."}
    assert _ohne_nachfrage(F, MIT_DU, SIE, werk_=_werk(konzept=konzept))
    assert _ohne_nachfrage(F, MIT_DU, SIE, werk_=_werk({"anrede": "sie"}, konzept=konzept))    # ungueltig: wie keine
    assert _beanstandet(F, MIT_DU, SIE, werk_=_werk(dict(FORTBILDUNG), konzept=konzept))       # eigene Vorgabe gilt
    assert _beanstandet(F, MIT_DU, SIE, werk_=_werk(konzept={**konzept, feld: "Alles ist wieder da."}))


@pytest.mark.parametrize("w", [None, {}, {"eingabe": 5}, {"eingabe": {"beschreibung": 5}, "gliederung_wuensche": 7},
                               {"gliederung_wuensche": [None, 3, {"text": None}]},
                               {"eingabe": {"konzept": {"hook": 1, "abschluss": [], "steuerung": "x"}}}])
def test_anrede_der_szene_wirft_nie(w):
    v = Vorgaben(FORTBILDUNG, "")
    assert wa._anrede_der_szene(v, w, {"rueckgabe_von": "text", "sprechtext": 5, "wunsch": 7}) == "sie"
    assert wa._anrede_der_szene(None, w, {}) is None


def test_art_des_problems_ist_die_anrede():
    fehler = [video_anrede.ANFANG + " Im Sprechtext steht „dir“."]
    assert wa._problem(fehler)[0] == "anrede"
    assert wa._problem([video_texte.GRENZE_VIELE + " 30", *fehler])[0] == "viele"


@pytest.mark.parametrize("anderer,art", [
    ("Die Quelle „Preise“ wurde nicht geholt.", "quelle"), ("Der Sprechtext hat zu viele Wörter.", "laenge"),
    ("Der Bildplan fehlt.", "bild"), (wa.ABGELEHNT + " Grund", "text"), ("Etwas Unbekanntes.", "anrede")])
def test_anrede_ist_das_letzte_problem(anderer, art):
    """Mehrere Funde: der wichtigere wird gezeigt. Nur vor einem unbekannten Fund steht die Anrede."""
    anrede = video_anrede.anrede_fehler("Damit hilfst du dir selbst.", "sie")
    assert anrede and wa._problem([*anrede, anderer])[0] == wa._problem([anderer, *anrede])[0] == art
