"""Probe der Video-Steuerung: Trockenlauf ohne Modell, `--echt` nur mit einer Attrappe der Modell-Tuer."""
import json
from types import SimpleNamespace

import pytest

from spaces.marketing.claw import stilprofil, video_texte, video_vorgabe
from spaces.marketing.claw.markenprofil import Profil
from spaces.marketing.claw.video_steuerung import BUENDEL, WERTE
from spaces.marketing.scripts import steuerung_probe as probe
from spaces.marketing.workers import auftrag_arbeiter, konzept_lesen
from spaces.marketing.workers import werkbank_arbeiter as wa

DATEIEN = {"uebersicht.md", *(f"{b}/{d}.md" for b in BUENDEL for d in ("gliederung", "szenen"))}


class Tuer:
    """Attrappe der Modell-Tuer: gibt je Frage die naechste Antwort oder wirft sie; merkt sich jede Frage."""

    def __init__(self, *antworten):
        self.antworten, self.fragen = list(antworten), []

    def __call__(self, system, nachricht):
        self.fragen.append((system, nachricht))
        antwort = self.antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


def _antwort(text, nummern=(1, 2, 3)):
    return json.dumps({"szenen": [{"nr": n, "sprechtext": f"{text} {n} | Ende."} for n in nummern]})


@pytest.fixture(autouse=True)
def keine_echte_tuer(monkeypatch):
    """Kein Test darf eine echte Tuer erreichen: ohne eigene Attrappe wirft jede Frage."""
    def verboten(*_):
        raise AssertionError("Modell-Tuer gerufen")
    monkeypatch.setattr(wa, "shim_fragen", verboten)
    monkeypatch.setattr(auftrag_arbeiter, "shim_fragen", verboten)


@pytest.fixture
def tuer(monkeypatch):
    def setzen(*antworten):
        t = Tuer(*antworten)
        monkeypatch.setattr(wa, "shim_fragen", t)
        return t
    return setzen


def _dateien(ordner):
    return {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file()}


# --- Testkonzept ----------------------------------------------------------------------------------------------------

def test_testkonzept_ist_gueltig_und_neutral():
    test = probe.testkonzept()
    assert konzept_lesen.video_pruefen(test) is None
    assert "steuerung" not in test["video"] and test["video"]["firma"] == "firma-a"
    assert video_texte.gliederung_aus_konzept(probe.eingabe(test, mit_konzept=True)) is not None


def test_jede_zahl_des_konzepts_steht_in_der_unterlage():
    test = probe.testkonzept()
    zahlen = set(video_texte._zahlen(video_texte.konzepttext(probe.eingabe(test, mit_konzept=True))))
    assert zahlen
    assert zahlen <= set(video_texte._zahlen("\n".join(u["text"] for u in test["unterlagen"])))


# --- Trockenlauf ----------------------------------------------------------------------------------------------------

def test_trockenlauf_schreibt_neun_dateien_ohne_frage(tmp_path):
    ziel = tmp_path / "neu" / "probe"
    assert probe.main(["--ziel", str(ziel)]) == 0
    assert _dateien(ziel) == DATEIEN and len(DATEIEN) == 9
    assert not hasattr(probe, "shim_fragen")                      # die Tuer kommt erst in `--echt` ins Skript
    test = probe.testkonzept()
    for buendel in BUENDEL:
        for name, (system, nutzer) in probe.prompts(test, buendel).items():
            inhalt = (ziel / buendel / f"{name}.md").read_text(encoding="utf-8")
            assert system in inhalt and nutzer in inhalt


def test_bisher_ist_der_heutige_prompt():
    test = probe.testkonzept()
    ohne, mit = probe.eingabe(test, mit_konzept=False), probe.eingabe(test, mit_konzept=True)
    ktx, gliederung = probe.kontext(test), video_texte.gliederung_aus_konzept(mit)
    szenen = video_texte.szenen_liste(gliederung)
    assert "konzept" not in ohne
    assert probe.prompts(test, "bisher") == {
        "gliederung": video_texte.gliederung_prompt(ohne, ktx, wa._brief()),
        "szenen": video_texte.szenen_prompt(mit, gliederung, szenen[:3], ktx, wa._brief(),
                                            video_texte.ziel_woerter(mit, len(szenen)),
                                            bild_ordner=frozenset(), code_ordner=frozenset())}


@pytest.mark.parametrize("buendel", BUENDEL)
def test_schreibvorgabe_und_aufbau_wie_im_arbeiter(buendel, tmp_path, monkeypatch):
    """Derselbe Text, den der Arbeiter fuer eine Marke mit diesem Buendel baut (ohne Stilprofil)."""
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))
    for name in ("WERKBANK_ERKLAER", "WERKBANK_ERKLAER_MARKEN"):
        monkeypatch.delenv(name, raising=False)
    test = probe.testkonzept()
    c = SimpleNamespace(brief=wa._brief, vorgaben={},
                        marken_profil=lambda *_: Profil(werte={"video_buendel": buendel}))
    werk = {"auftrag": "a", "mandant": "firma-a", "eingabe": probe.eingabe(test, mit_konzept=False)}
    system, nutzer = probe.prompts(test, buendel)["gliederung"]
    assert system == video_texte._system(wa._brief_mit_stil(c, werk))
    assert (wa._aufbau(c, werk) or video_texte.AUFBAU_FEST) in nutzer


def test_szenen_prompts_unterscheiden_sich_nur_in_der_schreibvorgabe():
    test = probe.testkonzept()
    alle = {b: probe.prompts(test, b)["szenen"] for b in BUENDEL}
    assert len({nutzer for _, nutzer in alle.values()}) == 1
    assert len({system for system, _ in alle.values()}) == 4
    for buendel, (system, _) in alle.items():
        vorgabe = (video_vorgabe.schreibvorgabe(BUENDEL[buendel], test["video"]["zielgruppe"])
                   if BUENDEL[buendel] else wa._brief())
        assert system == video_texte._system(vorgabe)


def test_prompts_haengen_nicht_vom_rechner_ab(tmp_path, monkeypatch):
    test = probe.testkonzept()
    vorher = {b: probe.prompts(test, b) for b in BUENDEL}
    (tmp_path / "start.png").write_bytes(b"\x89PNG")
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"app={tmp_path}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code={tmp_path}")
    assert {b: probe.prompts(test, b) for b in BUENDEL} == vorher


def test_uebersicht_nennt_ordner_und_einstellungen():
    text = probe.uebersicht()
    assert all(f"`{b}`" in text for b in BUENDEL)
    assert all(name in text for name in video_vorgabe.NAMEN.values())
    assert "Die Texte kommen in `probetexte.md`" in text
    assert "ein echter Lauf mit dem Modell (`--echt`)" in " ".join(text.split())
    assert "Fachperson" in text and "fachperson" not in text and "quelle_nennen" not in text
    assert set(probe.WERT_NAMEN) == {w for werte in WERTE.values() for w in werte}


# --- echt, mit Attrappe ---------------------------------------------------------------------------------------------

def test_echt_fragt_genau_viermal(tmp_path, tuer, capsys):
    t = tuer(*(_antwort(b) for b in BUENDEL))
    assert probe.main(["--ziel", str(tmp_path), "--echt"]) == 0
    test = probe.testkonzept()
    assert t.fragen == [probe.prompts(test, b)["szenen"] for b in BUENDEL]
    assert _dateien(tmp_path) == DATEIEN | {"probetexte.md"}
    zeilen = (tmp_path / "probetexte.md").read_text(encoding="utf-8").splitlines()
    for nr in (1, 2, 3):                                          # nebeneinander: je Szene eine Zeile, alle vier Buendel
        zeile = next(z for z in zeilen if f"bisher {nr} " in z)
        assert all(f"{b} {nr} \\| Ende." in zeile for b in BUENDEL)
    assert "vier Anfragen" in capsys.readouterr().out


@pytest.mark.parametrize("fehler, wort", [(wa.BudgetErschoepft(), "Tagesgrenze"), (wa.LlmFehler("HTTP 500"), "HTTP 500"),
                                          ("kein JSON", "nicht lesbar")])
def test_echt_hoert_beim_ersten_fehler_auf(tmp_path, tuer, capsys, fehler, wort):
    t = tuer(_antwort("bisher"), fehler)
    assert probe.main(["--ziel", str(tmp_path), "--echt"]) == 1
    assert len(t.fragen) == 2
    err = capsys.readouterr().err
    assert wort in err and "in einen anderen Ordner" in err       # derselbe Ordner wird wegen probetexte.md abgelehnt
    text = (tmp_path / "probetexte.md").read_text(encoding="utf-8")
    assert "bisher 1 " in text                                    # die bezahlte Antwort bleibt
    assert ("kein JSON" in text) == (fehler == "kein JSON")       # auch eine, die sich nicht lesen laesst


def test_echt_behaelt_die_rohe_antwort_wenn_eine_szene_fehlt(tmp_path, tuer, capsys):
    roh = _antwort("fortbildung", (1, 2))
    t = tuer(_antwort("bisher"), roh)
    assert probe.main(["--ziel", str(tmp_path), "--echt"]) == 1
    assert len(t.fragen) == 2
    aus = capsys.readouterr()
    assert "Fortbildung: fertig" not in aus.out and "wie bisher: fertig" in aus.out
    assert "fehlt Szene 3" in aus.err and "Fertige Bündel: 1 von 4" in aus.err
    tabelle, _, darunter = (tmp_path / "probetexte.md").read_text(encoding="utf-8").partition("\n## ")
    assert "fortbildung 2 " in tabelle and "(fehlt in der Antwort)" in tabelle
    assert roh in darunter


def test_echt_ueberschreibt_keine_probetexte(tmp_path, tuer, capsys):
    (tmp_path / "probetexte.md").write_text("alt", encoding="utf-8")
    t = tuer()
    assert probe.main(["--ziel", str(tmp_path), "--echt"]) == 2
    assert t.fragen == [] and (tmp_path / "probetexte.md").read_text(encoding="utf-8") == "alt"
    assert "anderen Ordner" in capsys.readouterr().err
