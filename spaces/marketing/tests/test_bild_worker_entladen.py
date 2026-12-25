"""Bildmodell nach Ruhezeit entladen (Betreiber-Entscheid 25.12.): bild_worker.nach_dem_takt."""
import pytest

from spaces.marketing.workers import bild_worker as bw

STAND_BEIM_IMPORT = dict(bw.STAND)
ENTLADEN_BEIM_IMPORT = dict(getattr(bw, "ENTLADEN", {}))


class Uhr:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Comfy:
    def __init__(self, ruhig=True, fehler=None, pruef_fehler=None):
        self.ruhig, self.fehler, self.pruef_fehler = ruhig, fehler, pruef_fehler   # ruhig: bool oder Liste je Aufruf
        self.frei, self.geprueft = 0, 0

    def ohne_auftraege(self):
        self.geprueft += 1
        if self.pruef_fehler:
            raise self.pruef_fehler
        return self.ruhig.pop(0) if isinstance(self.ruhig, list) else self.ruhig

    def freigeben(self):
        if self.fehler:
            raise self.fehler
        self.frei += 1


@pytest.fixture(autouse=True)
def _frisch(monkeypatch):
    monkeypatch.setattr(bw, "ZULETZT", {"art": None})
    monkeypatch.setattr(bw, "ENTLADEN", {"auftrag_am": None, "geladen": False})
    monkeypatch.setattr(bw, "STAND", {"letzter_lauf": None, "letztes_ergebnis": None, "entladen_am": None})
    monkeypatch.delenv("MARKETING_BILD_ENTLADEN_NACH_S", raising=False)    # Vorgabe 300 s


def _takte(ergebnisse, comfy, uhr, schritt=20):
    """Wie main(): je Takt Ergebnis melden, dann rueckt die Uhr um TAKT_S weiter."""
    aus = []
    for erg in ergebnisse:
        aus.append(bw.nach_dem_takt(erg, comfy=comfy, uhr=uhr))
        uhr.t += schritt
    return aus


def test_vorgabe_300_s(monkeypatch):
    assert bw.entladen_nach_s() == 300
    monkeypatch.setenv("MARKETING_BILD_ENTLADEN_NACH_S", " 45 ")
    assert bw.entladen_nach_s() == 45
    monkeypatch.setenv("MARKETING_BILD_ENTLADEN_NACH_S", "")
    assert bw.entladen_nach_s() == 300


@pytest.mark.parametrize("wert", ["0", "-5", "abc", "nan", "5 min"])
def test_einstellung_null_negativ_unlesbar_heisst_nie(monkeypatch, wert):
    monkeypatch.setenv("MARKETING_BILD_ENTLADEN_NACH_S", wert)
    assert bw.entladen_nach_s() == 0
    comfy, uhr = Comfy(), Uhr()
    bw.ZULETZT["art"] = "flux2"
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 100_000
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False
    assert comfy.frei == 0 and comfy.geprueft == 0 and bw.ZULETZT["art"] == "flux2"


def test_umgebung_laden_kennt_den_schalter(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("MARKETING_BILD_ENTLADEN_NACH_S=90\n", encoding="utf-8")
    monkeypatch.setattr(bw, "REPO_ROOT", tmp_path)
    for k in ("MARKETING_BILD_URL", "MARKETING_BILD_KEY", "FASTEMBED_CACHE_PATH", "MARKETING_BILDMODELL",
              "MARKETING_BILD_ZEITLIMIT_S"):
        monkeypatch.setenv(k, "gesetzt")
    monkeypatch.setenv("MARKETING_BILD_ENTLADEN_NACH_S", "")    # leer = fehlend; monkeypatch raeumt danach auf
    bw.umgebung_laden()
    assert bw.entladen_nach_s() == 90


def test_entlaedt_nach_ablauf_genau_einmal():
    comfy, uhr = Comfy(), Uhr()
    bw.ZULETZT["art"] = "flux2"
    # Auftrag bei t=1000; leer ab 1020; 300 s erreicht bei t=1300 (Takt 16)
    aus = _takte(["fertig"] + ["leer"] * 30, comfy, uhr)
    assert comfy.frei == 1 and aus.count(True) == 1
    assert aus.index(True) == 15                  # 15 * 20 s = 300 s nach dem Auftrag
    assert bw.ZULETZT["art"] is None              # naechster Auftrag schaetzt den Kaltstart richtig ein


def test_entlaedt_nicht_vor_ablauf():
    comfy, uhr = Comfy(), Uhr()
    bw.ZULETZT["art"] = "flux2"
    aus = _takte(["fertig"] + ["leer"] * 14, comfy, uhr)      # letzter leerer Takt bei 280 s
    assert True not in aus and comfy.frei == 0 and comfy.geprueft == 0
    assert bw.ZULETZT["art"] == "flux2"


def test_entlaedt_nicht_ohne_eigenen_auftrag():
    comfy, uhr = Comfy(), Uhr()
    aus = _takte(["leer"] * 40, comfy, uhr)
    assert True not in aus and comfy.frei == 0 and comfy.geprueft == 0


def test_wartet_zaehlt_nicht_als_auftrag_und_entlaedt_nicht():
    comfy, uhr = Comfy(), Uhr()
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 400
    assert bw.nach_dem_takt("wartet", comfy=comfy, uhr=uhr) is False     # Dienst weg: nichts zu entladen
    assert comfy.geprueft == 0
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True        # Zeit lief trotzdem weiter


@pytest.mark.parametrize("erg", ["zurueck", "verworfen", "fertig", "reel_fehler", "motiv_bild", "frist",
                                 "fehler: OSError: weg"])
def test_auch_fehlgeschlagener_auftrag_zaehlt(erg):
    comfy, uhr = Comfy(), Uhr()
    bw.nach_dem_takt(erg, comfy=comfy, uhr=uhr)
    uhr.t += 300
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True and comfy.frei == 1


def test_warteschlange_nicht_leer_dann_im_naechsten_takt_nachholen():
    comfy, uhr = Comfy(ruhig=[False, False, True]), Uhr()
    bw.ZULETZT["art"] = "flux2"
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    aus = _takte(["leer"] * 5, comfy, uhr)
    assert aus == [False, False, True, False, False]
    assert comfy.geprueft == 3 and comfy.frei == 1
    assert bw.ZULETZT["art"] is None


def test_warteschlange_belegt_laesst_zuletzt_unberuehrt():
    comfy, uhr = Comfy(ruhig=False), Uhr()
    bw.ZULETZT["art"] = "flux2"
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False
    assert comfy.frei == 0 and bw.ZULETZT["art"] == "flux2"


def test_neuer_auftrag_setzt_zeit_zurueck_und_erlaubt_weiteres_entladen():
    comfy, uhr = Comfy(), Uhr()
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 200
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)            # zweiter Auftrag nach 200 s
    uhr.t += 200
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False   # 400 s nach dem ersten, 200 nach dem zweiten
    uhr.t += 100
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True    # 300 s nach dem zweiten
    uhr.t += 1000
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False   # schon entladen
    bw.nach_dem_takt("motiv_bild", comfy=comfy, uhr=uhr)             # neuer Auftrag laedt wieder
    uhr.t += 300
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True
    assert comfy.frei == 2


@pytest.mark.parametrize("fehler", [OSError("weg"), TimeoutError("timed out"), RuntimeError("kaputt")])
def test_fehler_beim_entladen_stoert_den_takt_nicht_und_wird_wiederholt(fehler):
    comfy, uhr = Comfy(fehler=fehler), Uhr()
    bw.ZULETZT["art"] = "flux2"
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False      # wirft nicht
    assert bw.ZULETZT["art"] == "flux2" and bw.STAND["entladen_am"] is None
    comfy.fehler = None
    uhr.t += 20
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True       # naechster Takt holt es nach
    assert comfy.frei == 1


def test_fehler_beim_pruefen_stoert_den_takt_nicht():
    comfy, uhr = Comfy(pruef_fehler=RuntimeError("kaputt")), Uhr()
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is False
    assert comfy.frei == 0
    comfy.pruef_fehler = None
    uhr.t += 20
    assert bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr) is True


def test_ergebnis_des_takts_bleibt_unveraendert():
    """nach_dem_takt schreibt nie letztes_ergebnis/letzter_lauf, auch nicht bei einem Fehler."""
    comfy, uhr = Comfy(fehler=OSError("weg")), Uhr()
    bw.STAND.update(letztes_ergebnis="leer", letzter_lauf="2026-12-25 10:00:00")
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr)
    assert bw.STAND["letztes_ergebnis"] == "leer" and bw.STAND["letzter_lauf"] == "2026-12-25 10:00:00"


def test_stand_und_ausgabe_beim_entladen(capsys):
    comfy, uhr = Comfy(), Uhr()
    assert "entladen_am" in bw.STAND and bw.STAND["entladen_am"] is None
    bw.nach_dem_takt("fertig", comfy=comfy, uhr=uhr)
    uhr.t += 300
    bw.nach_dem_takt("leer", comfy=comfy, uhr=uhr)
    am = bw.STAND["entladen_am"]
    assert isinstance(am, str) and len(am) == len("2026-12-25 10:00:00") and am[4] == "-" and am[13] == ":"
    zeile = capsys.readouterr().out.strip()
    assert zeile.count("\n") == 0 and "entladen" in zeile and am in zeile


def test_stand_vorgabe_im_modul_hat_entladen_am():
    """Der echte Modulzustand (beim Import, vor dem Fixture): der Gesundheits-Stand kennt den Schluessel."""
    assert STAND_BEIM_IMPORT.get("entladen_am", "fehlt") is None
    assert ENTLADEN_BEIM_IMPORT == {"auftrag_am": None, "geladen": False}
