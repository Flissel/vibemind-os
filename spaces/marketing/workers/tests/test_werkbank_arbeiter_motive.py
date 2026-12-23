"""Kurzform mit Bildern aus Motiven (Stufe C): der Werkbank-Arbeiter bestellt die Bilder eines Reels, wartet ohne
zu schlafen bis zur Frist der Datenbank, holt die fertigen in den Ordner des Auftrags und baut erst dann das Reel."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.workers import werkbank_ablage
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, AID_B, F, FakeApi, Fragen,  # noqa: F401
                                                                   werk, wirft)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import REEL, KurzApi
from spaces.marketing.workers.werkbank_arbeiter import SATZ_BILDERZEUGUNG, ein_durchlauf
from spaces.marketing.workers.werkbank_kurzform import hinweis_fehlend

JPEG = b"\xff\xd8\xff\xe0probe"
MOTIVE = {(1, 0): "Ein Feld im Nebel", (2, 1): "Hände im Teig"}
MOTIV_WEGE = ("motive_anlegen", "motive", "motiv_holen", "motive_erledigt", "motive_abschliessen")


def _konzept_motive() -> dict:
    """KONZEPT mit einem Motiv als erstem Bild von Abschnitt 1 und als erstem weiteren Bild von Abschnitt 2."""
    k = deepcopy(KONZEPT)
    a1, a2 = k["abschnitte"][0], k["abschnitte"][1]
    del a1["datei"]
    a1["motiv"] = MOTIVE[(1, 0)]
    del a2["weitere"][0]["datei"]
    a2["weitere"][0]["motiv"] = MOTIVE[(2, 1)]
    return k


KONZEPT_MOTIVE = _konzept_motive()
REEL_MOTIVE = {"thema": "T", "kurzvideo": KONZEPT_MOTIVE}


def mid(abschnitt, bild):
    return f"{abschnitt:02d}{bild}0beef-1111-4222-8333-444455556666"


def zeile_m(abschnitt, bild, stand, fassung=1, erledigt=False):
    """Eine Zeile aus video_motive (120) wie die API sie liefert."""
    return {"id": mid(abschnitt, bild), "abschnitt": abschnitt, "bild": bild, "motiv": MOTIVE[(abschnitt, bild)],
            "stand": stand, "fassung": fassung, "versuche": 0 if stand == "offen" else 1,
            "datei": f"m{abschnitt:02d}-{bild}-{fassung}-1.jpg" if stand == "fertig" else None,
            "fehler": "Das Bild ist nicht gelungen." if stand == "gescheitert" else None, "erledigt": erledigt}


def stand_m(*zeilen, frist=False, vergeben=False):
    return {"motive": list(zeilen), "frist_abgelaufen": frist, "vergeben": vergeben}


class MotivKurzApi(KurzApi):
    """KurzApi mit den Motiv-Wegen des Clients (Task 3), alle aufzeichnend. `stand` ist der Stand der Datenbank;
    `motiv_holen` schreibt die Bytes nach `ziel` (der Ordner muss da sein, wie beim echten Client), `abschliessen`
    und `erledigt` aendern den Stand wie die SQL-Funktionen. `motiv_fehler[name]` wirft beim naechsten Ruf von
    `name` (einmal); Namen in `holen_fehler` scheitern beim Holen jedes Mal."""

    def __init__(self, werke=(), motive=None, holen_fehler=(), **kw):
        super().__init__(werke, **kw)
        self.stand = deepcopy(motive) if motive is not None else stand_m()
        self.holen_fehler = set(holen_fehler)
        self.motiv_fehler: dict[str, Exception] = {}

    def _pruefen(self, name):
        fehler = self.motiv_fehler.pop(name, None)
        if fehler is not None:
            raise fehler

    def motive_anlegen(self, aid, motive):
        self._("motive_anlegen", aid=aid, motive=deepcopy(motive))
        self._pruefen("motive_anlegen")
        return max(len(self.stand["motive"]), len(motive))

    def motive(self, aid):
        self._("motive", aid=aid)
        self._pruefen("motive")
        return deepcopy(self.stand)

    def motiv_holen(self, aid, name, ziel):
        self._("motiv_holen", aid=aid, name=name, ziel=Path(ziel).name)
        self._pruefen("motiv_holen")
        if name in self.holen_fehler:
            raise ApiFehler(503, "Das Bild ließ sich nicht abrufen.")
        Path(ziel).write_bytes(JPEG)
        return len(JPEG)

    def motive_erledigt(self, aid, ids):
        self._("motive_erledigt", aid=aid, ids=list(ids))
        self._pruefen("motive_erledigt")
        n = 0
        for z in self.stand["motive"]:
            if z["id"] in ids and z["stand"] in ("fertig", "gescheitert") and not z["erledigt"]:
                z["erledigt"], n = True, n + 1
        return n

    def motive_abschliessen(self, aid):
        self._("motive_abschliessen", aid=aid)
        self._pruefen("motive_abschliessen")
        n = 0
        for z in self.stand["motive"]:
            if z["stand"] in ("offen", "in_arbeit"):
                z["stand"], z["fehler"], n = "gescheitert", "Die Zeit für die Bilder ist abgelaufen.", n + 1
        return n


def nie_schlafen(s):
    raise AssertionError("geschlafen")


@pytest.fixture
def ohne_schlaf(F, tmp_path, monkeypatch):
    """Arbeitsordner unter tmp_path, Bilder probe/a.png ... freigegeben, jedes Schlafen wirft."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    bilder_anlegen(tmp_path, monkeypatch)
    F["warte"] = nie_schlafen
    monkeypatch.setattr(wa.time, "sleep", nie_schlafen)
    return F


def lauf(api, F):
    return ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), **F)


def schritte(aufruf, szene=0):
    return aufruf["szenen"][szene]["bild"]["schritte"]


# --- Bestellen und warten -------------------------------------------------------------------------------------

def test_bestellt_einmal_und_wartet_ohne_schlafen(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "offen")))
    assert lauf(api, F) == "wartet"            # die Kurzform wartet: kein Ergebnis dieses Werks, kein Fehler
    assert api.rufe("motive_anlegen") == [{"aid": AID_A, "motive": [
        {"abschnitt": 1, "bild": 0, "motiv": "Ein Feld im Nebel"}, {"abschnitt": 2, "bild": 1, "motiv": "Hände im Teig"}]}]
    assert api.rufe("kurzform") == []
    lauf(api, F)                                # zweiter Durchlauf: wieder nur anlegen und lesen
    assert api.zaehlt("motive_anlegen") == 2 and api.zaehlt("motive") == 2 and api.rufe("kurzform") == []
    # kein Versuch, kein Fehler, kein Hinweis, nichts geholt, nichts beendet
    for name in ("aufruf", "gliederung_aufgegeben", "hinweis", "motiv_holen", "motive_abschliessen",
                 "motive_erledigt", "frist", "gliederung"):
        assert api.rufe(name) == [], name
    namen = [n for n, _ in api.log]
    assert namen.index("weiter", namen.index("naechster")) < namen.index("motive_anlegen") < namen.index("motive")


def test_wartendes_reel_haelt_anderes_werk_nicht_auf(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE), werk(aid=AID_B)],
                       motive=stand_m(zeile_m(1, 0, "in_arbeit"), zeile_m(2, 1, "offen"), vergeben=True))
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    assert [g["aid"] for g in api.rufe("gliederung")] == [AID_B]        # die lange Form im selben Durchlauf
    assert api.rufe("kurzform") == [] and [a["aid"] for a in api.rufe("aufruf")] == [AID_B]


# --- Bilder entschieden -----------------------------------------------------------------------------------------

def test_bilder_da_reel_mit_bildern(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.rufe("motiv_holen") == [{"aid": AID_A, "name": "m01-0-1-1.jpg", "ziel": "m01-0-f1.jpg"},
                                       {"aid": AID_A, "name": "m02-1-1-1.jpg", "ziel": "m02-1-f1.jpg"}]
    ordner = werkbank_ablage.auftrag_ordner(AID_A)
    assert (ordner / "m01-0-f1.jpg").read_bytes() == JPEG and (ordner / "m02-1-f1.jpg").read_bytes() == JPEG
    (aufruf,) = api.rufe("kurzform")
    erster = schritte(aufruf)[0]
    assert erster["vorlage"] == "bildszene" and erster["datei"] == "auftrag/m01-0-f1.jpg"
    assert "auftrag/m02-1-f1.jpg" in [s.get("datei") for s in schritte(aufruf)]
    assert api.rufe("hinweis") == [] and api.rufe("motive_abschliessen") == []
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]
    namen = [n for n, _ in api.log]
    assert namen.index("motiv_holen") < namen.index("kurzform") < namen.index("motive_erledigt")
    assert "selbst" in namen[namen.index("kurzform"):] and api.zaehlt("aufruf") == 0


def test_vorhandenes_bild_wird_nicht_neu_geholt(ohne_schlaf):
    F = ohne_schlaf
    ordner = werkbank_ablage.auftrag_ordner(AID_A)
    ordner.mkdir(parents=True)
    (ordner / "m01-0-f1.jpg").write_bytes(b"\xff\xd8schon da")
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert [h["name"] for h in api.rufe("motiv_holen")] == ["m02-1-1-1.jpg"]
    assert (ordner / "m01-0-f1.jpg").read_bytes() == b"\xff\xd8schon da"
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]


def test_neue_fassung_wird_geholt(ohne_schlaf):
    F = ohne_schlaf
    ordner = werkbank_ablage.auftrag_ordner(AID_A)
    ordner.mkdir(parents=True)
    (ordner / "m01-0-f1.jpg").write_bytes(JPEG)
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "gescheitert"),
                                      vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.rufe("motiv_holen") == [{"aid": AID_A, "name": "m01-0-2-1.jpg", "ziel": "m01-0-f2.jpg"}]
    assert schritte(api.rufe("kurzform")[0])[0]["datei"] == "auftrag/m01-0-f2.jpg"


def test_frist_abgelaufen_ersatzbild_und_satz(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "offen"), frist=True))
    assert lauf(api, F) == "gliederung"
    assert api.zaehlt("motive_abschliessen") == 1 and api.rufe("motiv_holen") == []
    assert [(h["key"], h["satz"]) for h in api.rufe("hinweis")] == [
        ("kurzform_bilderzeugung", SATZ_BILDERZEUGUNG), ("kurzform_bilder_fehlen", hinweis_fehlend(2))]
    assert SATZ_BILDERZEUGUNG == ("Die Bilderzeugung lief in der Wartezeit nicht. Fehlende Bilder holst du mit "
                                  "„Bild neu“ nach.")
    (aufruf,) = api.rufe("kurzform")
    assert schritte(aufruf)[0]["vorlage"] == "avatar"
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]   # jetzt gescheitert


def test_frist_abgelaufen_satz_nur_einmal(ohne_schlaf):
    # die API nimmt das Reel gerade nicht (409): der naechste Durchlauf baut neu, beendet aber nichts mehr und
    # meldet den Satz nicht noch einmal
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "in_arbeit"), frist=True))
    api.fehler = ApiFehler(409, "nicht dran")
    assert lauf(api, F) == "wartet"
    assert api.rufe("motive_erledigt") == []                     # erst nach dem Setzen des Reels
    api.fehler = None
    assert lauf(api, F) == "gliederung"
    assert api.zaehlt("motive_abschliessen") == 1 and api.zaehlt("kurzform") == 2
    assert [h["key"] for h in api.rufe("hinweis")] == ["kurzform_bilderzeugung", "kurzform_bilder_fehlen"]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]


def test_frist_abgelaufen_eines_gescheitert_nur_fehlend(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "gescheitert"), frist=True,
                                      vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.rufe("motive_abschliessen") == []                      # nichts mehr offen
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen", "satz": hinweis_fehlend(1)}]
    assert schritte(api.rufe("kurzform")[0])[0]["datei"] == "auftrag/m01-0-f1.jpg"
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]


def test_frist_abgelaufen_vergeben_kein_satz_der_bilderzeugung(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "in_arbeit"), zeile_m(2, 1, "gescheitert"), frist=True,
                                      vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.zaehlt("motive_abschliessen") == 1
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen", "satz": hinweis_fehlend(2)}]


def test_frist_ohne_offene_bilder_wartet_nicht(ohne_schlaf):
    # alles entschieden, Frist noch nicht um: sofort bauen
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "gescheitert"), zeile_m(2, 1, "fertig"), vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen", "satz": hinweis_fehlend(1)}]


# --- Holen scheitert ---------------------------------------------------------------------------------------------

def test_holen_scheitert_vor_der_frist_wartet(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), vergeben=True),
                       holen_fehler={"m01-0-1-1.jpg"})
    assert lauf(api, F) == "wartet"
    ordner = werkbank_ablage.auftrag_ordner(AID_A)
    assert sorted(p.name for p in ordner.iterdir()) == ["m02-1-f1.jpg"]     # nichts Halbes, das andere ist da
    assert api.rufe("kurzform") == [] and api.rufe("motive_erledigt") == [] and api.rufe("hinweis") == []
    api.holen_fehler.clear()
    assert lauf(api, F) == "gliederung"
    assert [h["name"] for h in api.rufe("motiv_holen")] == ["m01-0-1-1.jpg", "m02-1-1-1.jpg", "m01-0-1-1.jpg"]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]
    assert api.rufe("hinweis") == []


def test_holen_scheitert_nach_der_frist_baut_und_laesst_es_offen(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), frist=True, vergeben=True),
                       holen_fehler={"m02-1-1-1.jpg"})
    assert lauf(api, F) == "gliederung"
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen", "satz": hinweis_fehlend(1)}]
    # nur das geholte Bild gilt als gesehen; das andere holt ein spaeterer Schritt
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}]


def test_unpassender_dateiname_wird_nicht_geholt(ohne_schlaf):
    F = ohne_schlaf
    z = {**zeile_m(1, 0, "fertig"), "datei": "../m01-0-1-1.jpg"}
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(z, zeile_m(2, 1, "gescheitert"), frist=True, vergeben=True))
    assert lauf(api, F) == "gliederung"
    assert api.rufe("motiv_holen") == []
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(2, 1)]}]


def test_motive_holen_mit_unpassender_kennung_holt_nichts(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    api = MotivKurzApi()
    assert wa._motive_holen(SimpleNamespace(api=api), "../..", [zeile_m(1, 0, "fertig")]) == []
    assert api.rufe("motiv_holen") == [] and not (tmp_path / "VibeMind").exists()


def test_motive_holen_nur_fertige_mit_datei(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    api = MotivKurzApi()
    zeilen = [zeile_m(1, 0, "offen"), zeile_m(2, 1, "gescheitert"), {**zeile_m(1, 0, "fertig"), "datei": None},
              {**zeile_m(2, 1, "fertig"), "fassung": True}, "keine Zeile"]
    assert wa._motive_holen(SimpleNamespace(api=api), AID_A, zeilen) == []
    assert api.rufe("motiv_holen") == []


# --- Fehler der API ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("weg", ["motive_anlegen", "motive", "motive_abschliessen"])
def test_voruebergehender_fehler_wird_im_naechsten_durchlauf_wiederholt(ohne_schlaf, weg):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "fertig"), frist=True))
    api.motiv_fehler[weg] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "fehler"
    assert api.rufe("gliederung_aufgegeben") == [] and api.rufe("kurzform") == [] and api.rufe("hinweis") == []
    assert lauf(api, F) == "gliederung"
    # der gescheiterte Ruf ist mit aufgezeichnet; beendet wurde erst im zweiten Durchlauf
    assert api.zaehlt("motive_abschliessen") == (2 if weg == "motive_abschliessen" else 1)
    assert api.zaehlt("aufruf") == 0
    assert [h["key"] for h in api.rufe("hinweis")] == ["kurzform_bilderzeugung", "kurzform_bilder_fehlen"]


def test_anlegen_409_wartet_und_meldet_einmal(ohne_schlaf):
    # ohne Zeilen gibt es keine Frist: das Reel wartet, der Betreiber erfaehrt es genau einmal; die lange Form im
    # selben Durchlauf laeuft
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE), werk(aid=AID_B)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig")))
    for _ in range(2):
        api.motiv_fehler["motive_anlegen"] = ApiFehler(409, "Die Bildaufträge passen nicht zu diesem Auftrag")
        ein_durchlauf(api, fragen=Fragen(), **F)
    assert api.zaehlt("motive_anlegen") == 2
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_motive_bestellen",
                                    "satz": wa.SATZ_MOTIVE_BESTELLEN}]
    assert wa.SATZ_MOTIVE_BESTELLEN == ("Die Werkbank konnte die Bilder für dieses Reel nicht bestellen. Gib das "
                                        "Konzept neu an die Werkbank.")
    assert api.rufe("motive") == [] and api.rufe("kurzform") == [] and api.rufe("gliederung_aufgegeben") == []
    assert [g["aid"] for g in api.rufe("gliederung")] == [AID_B, AID_B]     # die lange Form lief in beiden
    assert [a["aid"] for a in api.rufe("aufruf")] == [AID_B, AID_B]
    api.werke = [werk(eingabe=REEL_MOTIVE)]
    assert lauf(api, F) == "gliederung"                 # die Datenbank nimmt die Bestellung wieder an
    assert api.zaehlt("hinweis") == 1


def test_abschliessen_409_baut_mit_dem_was_da_ist(ohne_schlaf):
    # Frist um, beenden abgelehnt (4xx, aendert sich durch Wiederholen nicht): gebaut wird mit dem fertigen Bild;
    # das noch offene fehlt im Reel und bleibt ungesehen
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "in_arbeit"), zeile_m(2, 1, "fertig"), frist=True,
                                      vergeben=True))
    api.motiv_fehler["motive_abschliessen"] = ApiFehler(409, "nicht dran")
    assert lauf(api, F) == "gliederung"
    assert api.zaehlt("motive_abschliessen") == 1 and api.zaehlt("motive") == 2
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_bilder_fehlen", "satz": hinweis_fehlend(1)}]
    assert "auftrag/m02-1-f1.jpg" in [s.get("datei") for s in schritte(api.rufe("kurzform")[0])]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(2, 1)]}]
    assert api.rufe("gliederung_aufgegeben") == []


def test_erledigt_4xx_wird_nicht_nachgemeldet(ohne_schlaf):
    # die Antwort aendert sich nicht: das Reel bleibt gesetzt, nichts wird nachgemeldet, kein Neubau
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "gescheitert"), vergeben=True))
    api.motiv_fehler["motive_erledigt"] = ApiFehler(404, "Unbekannter Auftrag")
    assert lauf(api, F) == "gliederung"
    api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok")]
    lauf(api, F)
    assert api.zaehlt("motive_erledigt") == 1 and api.zaehlt("kurzform") == 1
    assert not wa._gedaechtnis(api)["meldungen_offen"]


def test_anlegen_422_gibt_mit_satz_auf(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)])
    api.motiv_fehler["motive_anlegen"] = ApiFehler(422, "Motiv 1: Abschnitt, Bild oder Text passt nicht")
    assert lauf(api, F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == [
        "Die Werkbank nahm die Bildaufträge nicht an: Motiv 1: Abschnitt, Bild oder Text passt nicht"]
    lauf(api, F)                                       # geparkt: kein zweiter Versuch
    assert api.zaehlt("motive_anlegen") == 1 and api.rufe("kurzform") == []


def test_erledigt_scheitert_wird_nachgemeldet(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), vergeben=True))
    api.motiv_fehler["motive_erledigt"] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "gliederung"                # das Reel ist gesetzt; das Melden kostet es nicht
    api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok")]
    lauf(api, F)
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}] * 2
    lauf(api, F)                                       # gemeldet: nicht noch einmal
    assert api.zaehlt("motive_erledigt") == 2 and api.zaehlt("kurzform") == 1


# --- Ohne Motive wie vorher --------------------------------------------------------------------------------------

def test_konzeptfehler_bestellt_nichts(ohne_schlaf, tmp_path):
    F = ohne_schlaf
    (tmp_path / "probe" / "c.png").unlink()
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)])
    assert lauf(api, F) == "fehler"
    assert [a["grund"] for a in api.rufe("gliederung_aufgegeben")] == ["Abschnitt 2: Das Bild probe/c.png gibt es nicht."]
    for name in MOTIV_WEGE:
        assert api.zaehlt(name) == 0, name


def test_ohne_motive_wie_plan_b(ohne_schlaf):
    F = ohne_schlaf
    mit = MotivKurzApi([werk(eingabe=REEL)])
    assert lauf(mit, F) == "gliederung"
    vorher = KurzApi([werk(eingabe=REEL)])
    assert lauf(vorher, F) == "gliederung"
    assert mit.log == vorher.log
    for name in MOTIV_WEGE:
        assert mit.zaehlt(name) == 0, name


def test_auftrag_ohne_kurzvideo_ruft_keine_motivwege(F):
    api = MotivKurzApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(api, fragen=Fragen(), **F) == "gliederung"
    lang = FakeApi([werk()], naechster={"id": AID_A})
    assert ein_durchlauf(lang, fragen=Fragen(), **F) == "gliederung"
    assert api.log == lang.log
    for name in MOTIV_WEGE:
        assert api.zaehlt(name) == 0, name
