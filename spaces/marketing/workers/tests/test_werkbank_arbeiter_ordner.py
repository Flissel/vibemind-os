"""Werkbank-Arbeiter: Bild- und Code-Ordner melden (Video-Setup-Anschluss, Plan 2026-12-16, Teil 1).

Der Arbeiter meldet die Namen seiner Ordner (video_bild.namen, video_code.namen) ueber api.ordner, nach dem Muster
der Stimmen des Kontos: beim ersten Durchlauf, sofort nach einer Aenderung, sonst hoechstens einmal je Stunde, nach
einem Fehler nach zehn Minuten. Ein Fehler beim Lesen oder Melden haelt die Arbeit nie auf. Gelesen wird nur im
Betrieb (echtes szene_sprechen) oder mit eingespritzter Quelle."""
from __future__ import annotations

import pytest

from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, BILD, SATZ, F,  # noqa: F401
                                                                    FakeApi, Fragen, Uhr, sprechen_fake, werk, zeile)
from spaces.marketing.workers.werkbank_arbeiter import ein_durchlauf

BILD_NAMEN = ["bilder_a", "doku"]
CODE_NAMEN = ["code_a"]


@pytest.fixture(autouse=True)
def umgebung(monkeypatch):
    for name in ("WERKBANK_BILD_WURZELN", "WERKBANK_CODE_WURZELN"):
        monkeypatch.delenv(name, raising=False)


class OrdnerApi(FakeApi):
    """Wie FakeApi, dazu die Meldung der Ordner; `ordner_antwort`: True, False oder eine Ausnahme."""
    ordner_antwort = True

    def ordner(self, bild, code):
        self._("ordner", bild=list(bild), code=list(code))
        if isinstance(self.ordner_antwort, Exception):
            raise self.ordner_antwort
        return self.ordner_antwort


class Quelle:
    """Eingespritzte Ordner-Namen: gibt der Reihe nach `antworten` (die letzte bleibt stehen; eine Ausnahme wird
    geworfen) und zaehlt die Rufe."""

    def __init__(self, *antworten):
        self.antworten, self.rufe = list(antworten), 0

    def __call__(self):
        self.rufe += 1
        a = self.antworten.pop(0) if len(self.antworten) > 1 else self.antworten[0]
        if isinstance(a, Exception):
            raise a
        return a


def _lauf(api, quelle, uhr, F):
    """Ein Durchlauf ohne Werke."""
    return ein_durchlauf(api, fragen=Fragen(), ordner_namen=quelle, jetzt=uhr, **F)


# --- Teil 1: Ordner melden ----------------------------------------------------------------------------------------

def test_ordner_beim_ersten_durchlauf_gemeldet(F):
    api = OrdnerApi()
    assert _lauf(api, Quelle((BILD_NAMEN, CODE_NAMEN)), Uhr(), F) == "leer"
    assert api.rufe("ordner") == [{"bild": BILD_NAMEN, "code": CODE_NAMEN}]


def test_ordner_gleich_hoechstens_einmal_je_stunde(F):
    api, uhr, quelle = OrdnerApi(), Uhr(), Quelle((BILD_NAMEN, CODE_NAMEN))
    _lauf(api, quelle, uhr, F)
    uhr.t += 3599
    _lauf(api, quelle, uhr, F)
    assert quelle.rufe == 2 and len(api.rufe("ordner")) == 1       # gelesen ja, gemeldet nicht
    uhr.t += 1                                                     # 3600 s nach der Meldung
    _lauf(api, quelle, uhr, F)
    assert api.rufe("ordner") == [{"bild": BILD_NAMEN, "code": CODE_NAMEN}] * 2


def test_ordner_geaendert_sofort_gemeldet(F):
    api, uhr = OrdnerApi(), Uhr()
    quelle = Quelle((BILD_NAMEN, CODE_NAMEN), (BILD_NAMEN[:1], []))
    _lauf(api, quelle, uhr, F)
    uhr.t += 30
    _lauf(api, quelle, uhr, F)
    assert api.rufe("ordner") == [{"bild": BILD_NAMEN, "code": CODE_NAMEN}, {"bild": BILD_NAMEN[:1], "code": []}]


def test_ordner_leer_wird_gemeldet(F):
    """Keine Ordner an diesem Rechner ist ein Stand wie jeder andere: die Markenseite soll dann keine anbieten."""
    api = OrdnerApi()
    _lauf(api, Quelle(([], [])), Uhr(), F)
    assert api.rufe("ordner") == [{"bild": [], "code": []}]


@pytest.mark.parametrize("antwort, grund", [(ApiFehler(404, "Not Found"), "ApiFehler"), (False, "abgelehnt")])
def test_ordner_melden_scheitert_kostet_nichts(F, caplog, antwort, grund):
    api, uhr, quelle = OrdnerApi(), Uhr(), Quelle((BILD_NAMEN, CODE_NAMEN))
    api.ordner_antwort = antwort

    def zeilen():
        return [r.getMessage() for r in caplog.records if "Ordner melden" in r.getMessage()]
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        assert _lauf(api, quelle, uhr, F) == "leer"
        uhr.t += 599
        _lauf(api, quelle, uhr, F)
        assert len(api.rufe("ordner")) == 1                          # vor zehn Minuten kein neuer Versuch
        uhr.t += 1
        _lauf(api, quelle, uhr, F)
        assert len(api.rufe("ordner")) == 2 and zeilen() == [f"Ordner melden scheiterte: {grund}"]
        api.ordner_antwort = True
        uhr.t += 600
        _lauf(api, quelle, uhr, F)
        uhr.t += 600
        _lauf(api, quelle, uhr, F)                                   # gemeldet: erst nach einer Stunde wieder
    assert len(api.rufe("ordner")) == 3 and len(zeilen()) == 1


def test_alte_api_ohne_ordner_kostet_nichts(F, caplog):
    """Eine Api ohne die Methode (alte Fassung, Attrappe): eine Logzeile, die Werke laufen."""
    api = FakeApi([werk(stand="text_ok", szenen=[zeile(1, stand="text_ok", sprechtext=SATZ, bild=BILD)])],
                  nehmen={AID_A: zeile(1, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD)})
    with caplog.at_level("WARNING", logger="werkbank_arbeiter"):
        assert ein_durchlauf(api, fragen=Fragen(), ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)), **F) == "clip"
    assert [r.getMessage() for r in caplog.records if "Ordner" in r.getMessage()] == [
        "Ordner melden scheiterte: AttributeError"]


@pytest.mark.parametrize("fehler", [OSError("C:/geheim/pfad"), RuntimeError("x"), "keine_liste"])
def test_ordner_quelle_wirft_kostet_nichts(F, caplog, fehler):
    api = OrdnerApi()
    quelle = Quelle(fehler if not isinstance(fehler, str) else "kaputt")
    with caplog.at_level("DEBUG", logger="werkbank_arbeiter"):
        assert _lauf(api, quelle, Uhr(), F) == "leer"
        _lauf(api, quelle, Uhr(), F)                                 # derselbe Fehler: eine Zeile
    assert not api.rufe("ordner") and "geheim" not in caplog.text
    klasse = "TypeError" if isinstance(fehler, str) else type(fehler).__name__
    assert [r.getMessage() for r in caplog.records if "Ordner" in r.getMessage()] == [
        f"Ordner-Namen nicht lesbar: {klasse}"]


def test_ohne_quelle_nichts_gelesen(F):
    api = OrdnerApi()
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "leer"
    assert not api.rufe("ordner")
    # im Betrieb (echtes szene_sprechen, nichts eingespritzt) sind es die Namen von video_bild und video_code
    betrieb = wa._Lauf(OrdnerApi(), None, None, wa.szene_sprechen, None, None, None, None, None, None, Uhr(), None)
    assert betrieb.ordner_quelle is wa.ordner_namen_lesen
    test = wa._Lauf(OrdnerApi(), None, None, sprechen_fake, None, None, None, None, None, None, Uhr(), None)
    assert test.ordner_quelle is None and test.ordner_lokal is None


def test_ordner_namen_lesen_nimmt_die_namen(monkeypatch, tmp_path):
    for name in ("bilder_a", "Kaputt Name", "code_a"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("WERKBANK_BILD_WURZELN", f"bilder_a={tmp_path / 'bilder_a'};Kaputt Name={tmp_path / 'Kaputt Name'};"
                                                f"weg={tmp_path / 'weg'}")
    monkeypatch.setenv("WERKBANK_CODE_WURZELN", f"code_a={tmp_path / 'code_a'}")
    assert wa.ordner_namen_lesen() == (["bilder_a"], ["code_a"])


def test_ordner_lokal_steht_im_lauf(F):
    """Was gelesen wurde, steht fuer den Durchlauf in c.ordner_lokal (Teil 2 braucht es); nicht lesbar: None."""
    from datetime import date
    c = wa._Lauf(OrdnerApi(), Fragen(), F["kontext"], F["sprechen"], F["rendern"], None, F["warte"], F["marke"],
                 F["ordner"], F["brief"], Uhr(), date.today, ordner_namen=Quelle((BILD_NAMEN, CODE_NAMEN)))
    wa._ordner_feststellen(c)
    assert c.ordner_lokal == (tuple(BILD_NAMEN), tuple(CODE_NAMEN))
    c.ordner_quelle = Quelle(OSError("x"))
    wa._ordner_feststellen(c)
    assert c.ordner_lokal is None
