"""Kurzform mit Bildern aus Motiven (Stufe C): der Werkbank-Arbeiter bestellt die Bilder eines Reels, wartet ohne
zu schlafen bis zur Frist der Datenbank, holt die fertigen in den Ordner des Auftrags und baut erst dann das Reel.
Nach der Gliederung: "Bild neu" setzt das neue Bild ein, und die Szene wird aus dem behaltenen Ton neu gerendert."""
import shutil
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from spaces.marketing.workers import kurzform_probe, video_stimme, werkbank_ablage
from spaces.marketing.workers import werkbank_arbeiter as wa
from spaces.marketing.workers.bild_worker import ApiFehler
from spaces.marketing.workers.tests.kurzform_hilfen import KONZEPT, bilder_anlegen
from spaces.marketing.workers.tests.test_werkbank_arbeiter import (AID_A, AID_B, BILD, SATZ, F, FakeApi,  # noqa: F401
                                                                   Fragen, rendern_fake, werk, wirft, zeile)
from spaces.marketing.workers.tests.test_werkbank_arbeiter_kurzform import REEL, KurzApi
from spaces.marketing.workers.video_stimme import Gesprochen, Satz
from spaces.marketing.workers.video_worte import Wort
from spaces.marketing.workers.werkbank_arbeiter import SATZ_BILD_NEU_GESCHEITERT, SATZ_BILDERZEUGUNG, ein_durchlauf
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

    # wie video_motive_abschliessen (120): vor der Gliederung (Werk geplant, oder kein Werk in der Attrappe) alle
    # offenen und vergebenen; danach nur ein neu bestelltes Bild (Fassung ab 2), das offen ist und dessen Frist die
    # Datenbank als um ansieht - hier der Schalter `neu_abgelaufen` (die Datenbank rechnet die 14 Minuten)
    neu_abgelaufen = False

    def motive_abschliessen(self, aid):
        self._("motive_abschliessen", aid=aid)
        self._pruefen("motive_abschliessen")
        geplant = all(w.get("gliederung_stand") == "geplant" for w in self.werke if w.get("auftrag") == aid)
        n = 0
        for z in self.stand["motive"]:
            if geplant and z["stand"] in ("offen", "in_arbeit"):
                z["stand"], z["fehler"], n = "gescheitert", "Die Zeit für die Bilder ist abgelaufen.", n + 1
            elif self.neu_abgelaufen and z["stand"] == "offen" and z["fassung"] >= 2:
                z["stand"], z["fehler"], n = "gescheitert", "Die Zeit für das Bild ist abgelaufen.", n + 1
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
    # Schlusswelle Plan C: ein 5xx beim Schreiben (anlegen, abschliessen) meldet einmal je Auftrag den Hinweis
    # kurzform_motive_datenbank; das Lesen (motive) nicht
    db = ["kurzform_motive_datenbank"] if weg != "motive" else []
    assert api.rufe("gliederung_aufgegeben") == [] and api.rufe("kurzform") == []
    assert [h["key"] for h in api.rufe("hinweis")] == db
    assert lauf(api, F) == "gliederung"
    # der gescheiterte Ruf ist mit aufgezeichnet; beendet wurde erst im zweiten Durchlauf
    assert api.zaehlt("motive_abschliessen") == (2 if weg == "motive_abschliessen" else 1)
    assert api.zaehlt("aufruf") == 0
    assert [h["key"] for h in api.rufe("hinweis")] == db + ["kurzform_bilderzeugung", "kurzform_bilder_fehlen"]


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


# --- Bild neu (nach der Gliederung): neues Bild einsetzen, aus dem behaltenen Ton neu rendern ------------------------

TEXT = "Der Teig ruht. Morgen backt er."
BILD_ALT = {"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "auftrag/m01-0-f1.jpg"},
                         {"vorlage": "bildszene", "ab_satz": 1, "datei": "auftrag/m02-1-f1.jpg"}]}
BILD_NEU = {"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "auftrag/m01-0-f2.jpg"},
                         {"vorlage": "bildszene", "ab_satz": 1, "datei": "auftrag/m02-1-f1.jpg"}]}
ALLE_ERLEDIGT = stand_m(zeile_m(1, 0, "fertig", erledigt=True), zeile_m(2, 1, "fertig", erledigt=True), vergeben=True)


class Stimme:
    """Attrappe fuer szene_sprechen: legt die WAV der Szene und je Satz eine Aufnahme an und gibt ein echtes
    Gesprochen zurueck (im Takt, wenn danach gefragt). Merkt jeden Aufruf und ob vorher schon eine WAV im Ordner lag."""

    def __init__(self):
        self.gerufen, self.vorher_da = [], []

    def __call__(self, text, stimme, ordner, **kw):
        ordner = Path(ordner)
        self.vorher_da.append(any(ordner.glob("*.wav")))
        self.gerufen.append((text, stimme, kw))
        ordner.mkdir(parents=True, exist_ok=True)
        for name in ("stimme.wav", "satz-01.wav", "satz-02.wav"):
            (ordner / name).write_bytes(b"RIFF-" + name.encode())
        saetze = [Satz("Der Teig ruht.", 0.25, 1.0, worte=[Wort("Der", 0.25, 0.5), Wort("Teig", 0.5, 0.8),
                                                            Wort("ruht.", 0.8, 1.25)],
                       aufnahme="satz-01.wav", schnitt=(0.03, 1.03)),
                  Satz("Morgen backt er.", 1.55, 1.1, worte=[Wort("Morgen", 1.55, 1.9), Wort("backt", 1.9, 2.3),
                                                              Wort("er.", 2.3, 2.65)],
                       aufnahme="satz-02.wav", schnitt=(0.02, 1.12))]
        return Gesprochen(saetze=saetze, engine="chatterbox", rueckfall=False, wav=ordner / "stimme.wav", dauer_s=2.9,
                          takt=bool(kw.get("takt")), worte_quelle="erkannt")


class Render:
    """Attrappe fuer szene_rendern: merkt jeden Aufruf (mit allen Argumenten nach `ziel`) und die WAVs im Ordner."""

    def __init__(self):
        self.aufrufe = []

    def __call__(self, szene, gesprochen, marke, ordner, ziel, *rest):
        self.aufrufe.append(SimpleNamespace(szene=szene, gesprochen=gesprochen, ordner=Path(ordner), rest=rest,
                                            wavs=sorted(p.name for p in Path(ordner).glob("*.wav"))))
        Path(ziel).write_bytes(b"mp4")
        return 2.9


class BildNeuApi(MotivKurzApi):
    """MotivKurzApi mit dem Weg zum Einsetzen eines Bildes (Task 3): zeichnet auf; `einsetzen_ok` ist die Antwort."""

    einsetzen_ok = True

    def motiv_einsetzen(self, sid, bild, ids):
        self._("motiv_einsetzen", sid=sid, bild=deepcopy(bild), ids=list(ids))
        self._pruefen("motiv_einsetzen")
        return self.einsetzen_ok


class ZaehlerOk:
    """Tageszaehler: heute nichts gezaehlt, schreibbar (gebucht wird ueber das ersetzte _buchen)."""

    def stand(self):
        return 0, False

    def schreibbar(self):
        pass


def reel_szene(**kw):
    """Szene 1 eines Reels mit Motiven, wie szene_nehmen sie vergibt (Stand wird_erzeugt)."""
    z = zeile(1, stand="wird_erzeugt")
    z.update({"format": "hoch", "sprechtext": TEXT, "variante": 1, "layout_versatz": 0, "ton_aus_variante": None,
              "vorgabe": [{"nr": 1}, {"nr": 2}], "bild": deepcopy(BILD_ALT)})
    z.update(kw)
    return z


def reel_werk(*szenen, **kw):
    return werk(eingabe=REEL_MOTIVE, stand="text_ok", szenen=list(szenen), **kw)


def erzeugt(api, F, z, **kw):
    """Ein Durchlauf, in dem szene_nehmen die Szene `z` vergibt (im Werk steht sie noch in text_ok)."""
    api.werke = [reel_werk({**z, "stand": "text_ok"})]
    api.nehmen[AID_A] = z
    return lauf(api, {**F, **kw})


def ton_meta():
    import json
    return json.loads((werkbank_ablage.ton_ordner(AID_A, 1) / werkbank_ablage.TON_DATEI).read_text("utf-8"))["meta"]


@pytest.fixture
def bild_neu(ohne_schlaf, monkeypatch):
    F = ohne_schlaf
    for name in ("WERKBANK_STIMME_NUR_LOKAL", "WERKBANK_STIMME"):
        monkeypatch.delenv(name, raising=False)
    F["sprechen"], F["rendern"] = Stimme(), Render()
    return F


def test_bild_neu_rendert_ohne_sprechen_und_ohne_buchung(bild_neu, monkeypatch):
    F = bild_neu
    gebucht = []
    monkeypatch.setattr(wa, "_sprech_weg", lambda *a, **k: "direkt")      # bezahlter Weg: Buchung waere faellig
    monkeypatch.setattr(wa, "_buchen", lambda *a: gebucht.append(a[1:]) or True)
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    # Durchlauf 1: Szene 1 variante 1 -> gesprochen, gebucht, gerendert, Ton in ton/s01 behalten
    assert erzeugt(api, F, reel_szene(), tageszaehler=ZaehlerOk()) == "clip"
    assert len(F["sprechen"].gerufen) == 1
    assert gebucht == [("sprechen", "0123abcd", 1, "direkt", "begonnen"), ("ergebnis", "0123abcd", 1, "direkt", "ok")]
    assert ton_meta() == {"variante": 1, "sprechtext": TEXT, "stimme": "anna", "takt": True}
    erster = F["rendern"].aufrufe[0]
    assert erster.rest == (werkbank_ablage.auftrag_ordner(AID_A),)
    # Durchlauf 2: dieselbe Szene nach "Bild neu": variante 2, ton_aus_variante 1, neues Bild
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1, bild=deepcopy(BILD_NEU))
    assert erzeugt(api, F, z2, tageszaehler=ZaehlerOk()) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and len(gebucht) == 2        # weder gesprochen noch gebucht
    zweiter = F["rendern"].aufrufe[1]
    assert zweiter.gesprochen.saetze == erster.gesprochen.saetze and zweiter.gesprochen.takt is True
    assert zweiter.gesprochen.wav == zweiter.ordner / "stimme.wav"
    assert zweiter.wavs == ["satz-01.wav", "satz-02.wav", "stimme.wav"]
    assert zweiter.rest == (werkbank_ablage.auftrag_ordner(AID_A),)
    assert zweiter.szene["bild"] == BILD_NEU and zweiter.szene["variante"] == erster.szene["variante"]   # Layout bleibt
    clip = api.rufe("szene_clip")[-1]
    assert clip["variante"] == 2 and clip["datei"] == "wb-0123abcd-s01-f2.mp4" and clip["engine"] == "chatterbox"
    assert clip["stimme"] == "anna"
    assert ton_meta()["variante"] == 2                  # ein zweites "Bild neu" findet den Ton wieder
    assert not zweiter.ordner.exists() and api.zaehlt("aufruf") == 0


def test_zweites_bild_neu_findet_den_ton_wieder(bild_neu):
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert erzeugt(api, F, reel_szene(variante=3, layout_versatz=-2, ton_aus_variante=2)) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and ton_meta()["variante"] == 3


def test_schalter_an_bild_neu_sendet_nichts(bild_neu, monkeypatch):
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    gesendet = []

    def senden(*a, **k):
        gesendet.append(a)
        raise AssertionError("Sprech-Dienst beruehrt")
    monkeypatch.setattr(video_stimme, "_post", senden)
    monkeypatch.setattr(video_stimme, "_post_elevenlabs", senden)
    F["sprechen"] = lambda *a, **k: senden(*a)
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert gesendet == [] and api.rufe("szene_clip")[-1]["variante"] == 2 and api.rufe("hinweis") == []


@pytest.mark.parametrize("herkunft", [None, 1])
def test_ton_neu_nach_bild_neu_spricht_wieder(bild_neu, herkunft):
    # behaltener Ton von variante 2; die Zeile hat variante 3 und keine (None) oder eine andere Herkunft (1)
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene(variante=2)) == "clip"
    assert erzeugt(api, F, reel_szene(variante=3, ton_aus_variante=herkunft)) == "clip"
    assert len(F["sprechen"].gerufen) == 2 and F["sprechen"].vorher_da == [False, False]
    assert ton_meta()["variante"] == 3


@pytest.mark.parametrize("aenderung", ["text", "stimme"])
def test_anderer_text_oder_stimme_spricht_wieder(bild_neu, aenderung):
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    if aenderung == "text":
        z2["sprechtext"] = "Der Teig ruht. Heute backt er."
        assert erzeugt(api, F, z2) == "clip"
    else:
        api.werke = [reel_werk({**z2, "stand": "text_ok"}, stimme="bert")]
        api.nehmen[AID_A] = z2
        assert lauf(api, F) == "clip"
    assert len(F["sprechen"].gerufen) == 2
    assert F["sprechen"].vorher_da == [False, False]          # vom nicht passenden Ton bleibt nichts im Ordner
    assert ton_meta()["sprechtext"] == z2["sprechtext"] and ton_meta()["variante"] == 2


def test_kaputter_ton_spricht_wieder(bild_neu, monkeypatch):
    F = bild_neu
    gebucht = []
    monkeypatch.setattr(wa, "_sprech_weg", lambda *a, **k: "direkt")
    monkeypatch.setattr(wa, "_buchen", lambda *a: gebucht.append(a[1:]) or True)
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene(), tageszaehler=ZaehlerOk()) == "clip"
    (werkbank_ablage.ton_ordner(AID_A, 1) / werkbank_ablage.TON_DATEI).unlink()       # ton.json fehlt
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    assert erzeugt(api, F, z2, tageszaehler=ZaehlerOk()) == "clip"
    assert len(F["sprechen"].gerufen) == 2                     # neu gesprochen, mit Buchung wie jedes Sprechen
    assert [g[0] for g in gebucht] == ["sprechen", "ergebnis", "sprechen", "ergebnis"]
    assert api.rufe("szene_fehler") == [] and ton_meta()["variante"] == 2


def test_kaputter_ton_mit_schalter_spricht_nur_lokal(bild_neu, monkeypatch):
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    (werkbank_ablage.ton_ordner(AID_A, 1) / "stimme.wav").unlink()                    # eine noetige WAV fehlt
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://127.0.0.1:8138")
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert len(F["sprechen"].gerufen) == 2
    assert F["sprechen"].gerufen[1][2]["senden"] is kurzform_probe.lokal_senden


def test_kaputter_ton_mit_schalter_und_fernem_dienst_wartet(bild_neu, monkeypatch):
    # der Rueckfall aufs Sprechen gehorcht dem Schalter wie jedes Sprechen: der Dienst liegt nicht hier -> warten
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    (werkbank_ablage.ton_ordner(AID_A, 1) / werkbank_ablage.TON_DATEI).unlink()
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "wartet"
    assert len(F["sprechen"].gerufen) == 1 and api.zaehlt("szene_nehmen") == 1


def test_schalter_und_ferner_dienst_hindern_bild_neu_nicht(bild_neu, monkeypatch):
    # aus dem behaltenen Ton gibt es keinen Weg zum Sprechen: der Schalter hat nichts zu sperren
    F = bild_neu
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, F, reel_szene()) == "clip"
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert len(F["sprechen"].gerufen) == 1 and api.rufe("hinweis") == []


def test_lange_form_rendert_mit_fuenf_argumenten_und_ohne_ton_ablage(bild_neu, tmp_path):
    F = bild_neu
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel, *rest):
        gesehen.append(rest)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    F["rendern"] = rendern
    z = zeile(3, stand="wird_erzeugt", sprechtext=SATZ, bild=BILD, variante=2, ton_aus_variante=1)
    api = MotivKurzApi([werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok")], nehmen={AID_A: z})
    assert lauf(api, F) == "clip"
    lang = FakeApi([werk(szenen=[{**z, "stand": "text_ok"}], stand="text_ok")], nehmen={AID_A: z})
    assert lauf(lang, F) == "clip"
    assert gesehen == [(), ()] and len(F["sprechen"].gerufen) == 2      # ton_aus_variante gilt nur im Reel
    assert api.log == lang.log
    assert not (tmp_path / "VibeMind" / "werkbank" / "0123abcd" / "ton").exists()
    for name in (*MOTIV_WEGE, "motiv_einsetzen"):
        assert api.zaehlt(name) == 0, name


def test_reel_ohne_motive_rendert_und_ruft_wie_bisher(bild_neu, tmp_path):
    F = bild_neu
    gesehen = []

    def rendern(szene, gesprochen, marke, ordner, ziel, *rest):
        gesehen.append(rest)
        return rendern_fake(szene, gesprochen, marke, ordner, ziel)
    F["rendern"] = rendern
    z = reel_szene(bild={"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "probe/a.png"}]})
    mit = MotivKurzApi([werk(eingabe=REEL, stand="text_ok", szenen=[{**z, "stand": "text_ok"}])], nehmen={AID_A: z})
    assert lauf(mit, F) == "clip"
    vorher = KurzApi([werk(eingabe=REEL, stand="text_ok", szenen=[{**z, "stand": "text_ok"}])], nehmen={AID_A: z})
    assert lauf(vorher, F) == "clip"
    assert gesehen == [(), ()] and mit.log == vorher.log
    assert not (tmp_path / "VibeMind" / "werkbank" / "0123abcd" / "ton").exists()
    for name in MOTIV_WEGE:
        assert mit.zaehlt(name) == 0, name


# --- Der Schritt _motive: Stand nach der Gliederung -------------------------------------------------------------

def bilder_der_gliederung():
    """Die Bilder der ersten Fassung liegen schon im Ordner des Auftrags (aus der Gliederung)."""
    ordner = werkbank_ablage.auftrag_ordner(AID_A)
    ordner.mkdir(parents=True, exist_ok=True)
    for name in ("m01-0-f1.jpg", "m02-1-f1.jpg"):
        (ordner / name).write_bytes(JPEG)
    return ordner


def fertiges_reel(**kw):
    """Ein Reel nach der Gliederung: beide Szenen fertig; Szene 1 zeigt die Bilder der ersten Fassung."""
    s1 = reel_szene(stand="fertig")
    s2 = zeile(2, stand="fertig")
    s2.update({"format": "hoch", "sprechtext": TEXT, "vorgabe": [{"nr": 5}],
               "bild": {"schritte": [{"vorlage": "bildszene", "ab_satz": 0, "datei": "probe/j.png"}]}})
    return reel_werk(s1, s2, **{"alle_fertig": True, "video_fassung": 1, **kw})


@pytest.fixture
def zusammen(bild_neu):
    gerufen = []
    bild_neu["fertigstellen"] = lambda api, w: gerufen.append(w["auftrag"]) or "video"
    return gerufen


def test_motive_setzt_neues_bild_ein(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_veraltet=True)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True),
                                    frist=True, vergeben=True))
    assert lauf(api, F) == "motiv"
    assert api.rufe("motiv_holen") == [{"aid": AID_A, "name": "m01-0-2-1.jpg", "ziel": "m01-0-f2.jpg"}]
    (e,) = api.rufe("motiv_einsetzen")
    assert e["sid"] == "sid-0123-1" and e["ids"] == [mid(1, 0)]
    dateien = [s.get("datei") for s in e["bild"]["schritte"]]
    assert dateien[0] == "auftrag/m01-0-f2.jpg" and "auftrag/m02-1-f1.jpg" in dateien
    # _erzeugen und _fertig in diesem Durchlauf nicht erreicht (der Stand im Werk ist veraltet)
    assert api.rufe("szene_nehmen") == [] and zusammen == []
    assert api.rufe("motive_erledigt") == [] and api.rufe("hinweis") == [] and api.rufe("motive_abschliessen") == []
    assert api.rufe("motive_anlegen") == [] and api.zaehlt("aufruf") == 0


def test_motive_ohne_reel_oder_vor_der_gliederung_ohne_aufruf(bild_neu):
    c = SimpleNamespace(api=BildNeuApi(), motive_offen=set())
    assert wa._motive(c, werk(stand="text_ok")) is None
    assert wa._motive(c, werk(eingabe=REEL, stand="text_ok")) is None
    assert wa._motive(c, werk(eingabe=REEL_MOTIVE, stand="geplant")) is None
    assert c.api.log == [] and c.motive_offen == set()


def test_bild_neu_gescheitert_hinweis_und_altes_bild_bleibt(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "gescheitert", fassung=2), zeile_m(2, 1, "fertig", erledigt=True),
                                    vergeben=True))
    assert lauf(api, F) == "video"                              # der Auftrag geht weiter
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "motiv_neu_0100beef_f2",
                                    "satz": SATZ_BILD_NEU_GESCHEITERT.format(abschnitt=1)}]
    assert SATZ_BILD_NEU_GESCHEITERT == "Das neue Bild für Abschnitt {abschnitt} ist nicht gelungen. Das bisherige bleibt."
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}]
    namen = [n for n, _ in api.log]
    assert namen.index("hinweis") < namen.index("motive_erledigt")
    assert api.rufe("motiv_einsetzen") == [] and api.rufe("motiv_holen") == [] and zusammen == [AID_A]
    lauf(api, F)                                                # gesehen: kein zweiter Hinweis
    assert api.zaehlt("hinweis") == 1 and api.zaehlt("motive_erledigt") == 1


def test_altes_gescheitertes_motiv_gehoert_der_gliederung(bild_neu, zusammen):
    # erste Fassung, nur nicht als gesehen gemeldet (z. B. 4xx in der Gliederung): kein Satz zu "Bild neu", kein
    # erneutes Melden in jedem Durchlauf, und der Auftrag geht weiter
    F = bild_neu
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "gescheitert"), zeile_m(2, 1, "fertig", erledigt=True)))
    bilder_der_gliederung()
    assert lauf(api, F) == "video"
    assert api.rufe("hinweis") == [] and api.rufe("motive_erledigt") == [] and zusammen == [AID_A]


def test_erstes_bild_nicht_gesehen_wird_nicht_jedes_mal_eingesetzt(bild_neu, zusammen):
    # erste Fassung fertig und schon im Reel, das Melden scheiterte endgueltig (4xx): nie noch einmal einsetzen und
    # nicht in jedem Durchlauf neu melden
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig")))
    for _ in range(3):
        api.motiv_fehler["motive_erledigt"] = ApiFehler(404, "Unbekannter Auftrag")
        lauf(api, F)
    assert api.rufe("motiv_einsetzen") == [] and api.rufe("motiv_holen") == []
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]
    assert zusammen == [AID_A] * 3 and not wa._gedaechtnis(api)["meldungen_offen"]


def test_bild_schon_in_der_szene_wird_nur_als_gesehen_gemeldet(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig", erledigt=True)))
    assert lauf(api, F) == "video"
    assert api.rufe("motiv_einsetzen") == [] and api.rufe("motiv_holen") == []
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}] and zusammen == [AID_A]


@pytest.mark.parametrize("stand", ["offen", "in_arbeit"])
def test_offenes_motiv_haelt_die_weitergabe_an(bild_neu, zusammen, stand):
    # Frist "abgelaufen" (nach "Bild neu" immer): sie wird nicht gelesen. Schlusswelle Plan C: ein offenes neu
    # bestelltes Bild fragt je Durchlauf einmal abschliessen (die Datenbank entscheidet die 14 Minuten; hier noch
    # nicht um, also bleibt es offen); ein vergebenes nicht (dort gilt die Leihe)
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, stand, fassung=2), zeile_m(2, 1, "fertig", erledigt=True),
                                    frist=True, vergeben=True))
    assert lauf(api, F) == "wartet"
    assert zusammen == [] and api.zaehlt("szene_nehmen") == 1    # andere Szenen duerften weiter erzeugt werden
    for name in ("motiv_holen", "motiv_einsetzen", "motive_erledigt", "hinweis"):
        assert api.rufe(name) == [], name
    assert api.zaehlt("motive_abschliessen") == (1 if stand == "offen" else 0)
    lauf(api, F)
    assert zusammen == [] and api.zaehlt("motive_abschliessen") == (2 if stand == "offen" else 0)
    api.stand = stand_m(zeile_m(1, 0, "gescheitert", fassung=2, erledigt=True), zeile_m(2, 1, "fertig", erledigt=True))
    assert lauf(api, F) == "video" and zusammen == [AID_A]


def test_stand_nicht_lesbar_haelt_die_weitergabe_an(bild_neu, zusammen):
    F = bild_neu
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=ALLE_ERLEDIGT)
    api.motiv_fehler["motive"] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "fehler" and zusammen == []
    assert lauf(api, F) == "video" and zusammen == [AID_A]


def test_szene_nimmt_das_bild_gerade_nicht_wartet(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.einsetzen_ok = False
    assert lauf(api, F) == "wartet" and zusammen == []
    lauf(api, F)
    assert api.zaehlt("motiv_einsetzen") == 2 and api.zaehlt("motiv_holen") == 1 and zusammen == []
    api.einsetzen_ok = True
    assert lauf(api, F) == "motiv"


def test_holen_scheitert_wartet(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)),
                     holen_fehler={"m01-0-2-1.jpg"})
    assert lauf(api, F) == "wartet"
    assert api.rufe("motiv_einsetzen") == [] and api.rufe("motive_erledigt") == [] and zusammen == []


def test_einsetzen_4xx_hinweis_und_altes_bild_bleibt(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.motiv_fehler["motiv_einsetzen"] = ApiFehler(422, "Szene 1: Ein Bild der Kurzform braucht 2 bis 16 Schritte")
    assert lauf(api, F) == "video"
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "motiv_neu_0100beef_f2",
                                    "satz": SATZ_BILD_NEU_GESCHEITERT.format(abschnitt=1)}]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}] and zusammen == [AID_A]


def test_einsetzen_5xx_wartet_und_versucht_es_wieder(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.motiv_fehler["motiv_einsetzen"] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "wartet" and zusammen == []
    # Schlusswelle Plan C: einmal je Auftrag der Hinweis, dass die Datenbank die Bilder gerade nicht nimmt
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "kurzform_motive_datenbank",
                                    "satz": wa.SATZ_MOTIVE_DATENBANK}]
    assert lauf(api, F) == "motiv" and api.zaehlt("motiv_einsetzen") == 2


# --- Aufraeumen der Ablage -------------------------------------------------------------------------------------

def test_aufraeumen_einmal_am_tag(monkeypatch):
    gerufen = []
    monkeypatch.setattr(wa.werkbank_ablage, "aufraeumen", lambda jetzt: gerufen.append(jetzt) or 0)
    monkeypatch.setitem(wa._AUFGERAEUMT, "tag", None)
    wa._taeglich_aufraeumen(date(2026, 12, 23), 100.0)
    wa._taeglich_aufraeumen(date(2026, 12, 23), 200.0)
    wa._taeglich_aufraeumen(date(2026, 12, 24), 300.0)
    assert gerufen == [100.0, 300.0]


def test_aufraeumen_fehler_nur_im_log(monkeypatch):
    gerufen = []

    def kaputt(jetzt):
        gerufen.append(jetzt)
        raise OSError("gesperrt")
    monkeypatch.setattr(wa.werkbank_ablage, "aufraeumen", kaputt)
    monkeypatch.setitem(wa._AUFGERAEUMT, "tag", None)
    wa._taeglich_aufraeumen(date(2026, 12, 23), 1.0)
    wa._taeglich_aufraeumen(date(2026, 12, 23), 2.0)              # derselbe Tag: nicht noch einmal
    assert gerufen == [1.0]


def test_main_raeumt_zwischen_den_durchlaeufen_auf(monkeypatch):
    reihe = []

    class Halt(Exception):
        pass

    def schlafen(s):
        reihe.append("schlafen")
        if reihe.count("schlafen") == 2:
            raise Halt
    monkeypatch.setattr(wa, "umgebung_laden", lambda: None)
    monkeypatch.setenv("MARKETING_BILD_URL", "https://werkbank.test")
    monkeypatch.setenv("MARKETING_BILD_KEY", "k")
    monkeypatch.setattr(wa, "WerkbankApi", lambda basis, schluessel: object())
    monkeypatch.setattr(wa, "HTTPServer", lambda *a, **k: SimpleNamespace(serve_forever=lambda: None))
    monkeypatch.setattr(wa, "threading", SimpleNamespace(Thread=lambda **k: SimpleNamespace(start=lambda: None)))
    monkeypatch.setattr(wa, "time", SimpleNamespace(sleep=schlafen, time=lambda: 5.0, strftime=lambda f: "jetzt"))
    monkeypatch.setattr(wa, "_taeglich_aufraeumen", lambda heute, jetzt: reihe.append(("aufraeumen", jetzt)))
    monkeypatch.setattr(wa, "ein_durchlauf", lambda api: reihe.append("durchlauf") or "leer")
    with pytest.raises(Halt):
        wa.main()
    assert reihe == [("aufraeumen", 5.0), "durchlauf", "schlafen", ("aufraeumen", 5.0), "durchlauf", "schlafen"]


# --- Fix-Runde 1: "Bild neu" ohne Pruefungen zum Sprechen; endgueltig fehlende Bilder sperren nichts -----------------

class Aufzeichnen:
    """Eine Pruefung, die jeden Ruf merkt und dann wirft (oder `antwort` gibt)."""

    def __init__(self, antwort=None):
        self.rufe, self.antwort = 0, antwort

    def __call__(self, *a, **k):
        self.rufe += 1
        if self.antwort is None:
            raise AssertionError("Pruefung gerufen")
        return self.antwort


@pytest.fixture
def ton_da(bild_neu):
    """Szene 1 einmal normal erzeugt: ihr Ton (Variante 1) liegt in ton/s01."""
    api = BildNeuApi(motive=ALLE_ERLEDIGT)
    assert erzeugt(api, bild_neu, reel_szene()) == "clip"
    return api


def test_bild_neu_fragt_den_sprech_dienst_nicht(bild_neu, ton_da, monkeypatch):
    # die echte Sprech-Funktion (ohne Einspritzen waere die Bereit-Pruefung an): weder Pruefung noch Senden
    F, api = dict(bild_neu), ton_da
    F.pop("sprechen")
    gesendet = Aufzeichnen()
    monkeypatch.setattr(wa, "dienst_stimme_bereit", gesendet)
    monkeypatch.setattr(video_stimme, "_post", gesendet)
    monkeypatch.setattr(video_stimme, "_post_elevenlabs", gesendet)
    monkeypatch.setenv("WERKBANK_STIMME_NUR_LOKAL", "1")
    monkeypatch.setattr(video_stimme, "DIENST", "http://10.0.0.5:8138")
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert gesendet.rufe == 0 and api.rufe("szene_clip")[-1]["variante"] == 2


def test_bild_neu_ohne_bereit_pruefung_und_ohne_stimmwahl(bild_neu, ton_da, monkeypatch):
    F, api = bild_neu, ton_da
    pruefung = Aufzeichnen()
    namen = SimpleNamespace(namen=frozenset(), standard_ersatz=False)    # "anna" ist hier gerade nicht eingetragen
    monkeypatch.setattr(wa, "_tagesgrenze_frei", Aufzeichnen())
    api.werke = [reel_werk({**reel_szene(variante=2, ton_aus_variante=1), "stand": "text_ok"},
                           stimme_wahl="anna")]
    api.nehmen[AID_A] = reel_szene(variante=2, ton_aus_variante=1, stimme_wahl="anna")
    assert ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), stimme_bereit=pruefung,
                         stimmen=lambda: namen, **F) == "clip"
    assert pruefung.rufe == 0 and len(F["sprechen"].gerufen) == 1 and api.rufe("hinweis") == []


def test_tagesgrenze_erreicht_bild_neu_rendert_trotzdem(bild_neu, ton_da, monkeypatch):
    F, api = bild_neu, ton_da
    grenze = Aufzeichnen(antwort=False)                 # False: die Tagesgrenze ist erreicht
    monkeypatch.setattr(wa, "_tagesgrenze_frei", grenze)
    assert erzeugt(api, F, reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)) == "clip"
    assert grenze.rufe == 0 and len(F["sprechen"].gerufen) == 1
    # ohne behaltenen Ton gilt die Grenze wieder
    shutil.rmtree(werkbank_ablage.ton_ordner(AID_A, 1))
    assert erzeugt(api, F, reel_szene(variante=3, layout_versatz=-2, ton_aus_variante=2)) == "tagesgrenze"
    assert grenze.rufe == 1 and len(F["sprechen"].gerufen) == 1


def test_ton_weg_naechster_durchlauf_spricht_mit_pruefungen(bild_neu, ton_da):
    F, api = bild_neu, ton_da
    shutil.rmtree(werkbank_ablage.ton_ordner(AID_A, 1))
    bereit = Aufzeichnen(antwort=True)
    z2 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    api.werke = [reel_werk({**z2, "stand": "text_ok"})]
    api.nehmen[AID_A] = z2
    assert ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")), stimme_bereit=bereit, **F) == "clip"
    assert bereit.rufe == 1 and len(F["sprechen"].gerufen) == 2 and ton_meta()["variante"] == 2


def test_ton_passt_nach_dem_nehmen_nicht_kein_sprechen_dann_mit_pruefungen(bild_neu, ton_da):
    # vorab passte der Ton (die Szene im Werk), die genommene Zeile hat aber einen anderen Text: diesmal weder
    # sprechen noch scheitern; danach sagt die Vorabpruefung nein, und es wird mit allen Pruefungen gesprochen
    F, api = bild_neu, ton_da
    bereit = Aufzeichnen(antwort=True)
    im_werk = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1)
    genommen = {**im_werk, "sprechtext": "Der Teig ruht. Heute backt er."}
    api.werke = [reel_werk({**im_werk, "stand": "text_ok"})]
    api.nehmen[AID_A] = genommen
    lauf_ = lambda: ein_durchlauf(api, fragen=wirft(AssertionError("Modell beruehrt")),  # noqa: E731
                                  stimme_bereit=bereit, **F)
    assert lauf_() is not None and bereit.rufe == 0
    assert len(F["sprechen"].gerufen) == 1 and api.rufe("szene_fehler") == [] and api.zaehlt("szene_clip") == 1
    assert lauf_() == "clip" and bereit.rufe == 1 and len(F["sprechen"].gerufen) == 2
    assert lauf_() == "clip" and bereit.rufe == 2                          # nie im Kreis


def zwei_fassungen():
    """Bild 1 von Abschnitt 1 in Fassung 2 fertig (noch nicht gesehen), Bild 2 erledigt."""
    return stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True))


def test_holen_4xx_neues_bild_hinweis_und_nichts_gesperrt(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=zwei_fassungen())
    api.motiv_fehler["motiv_holen"] = ApiFehler(404, "Das Bild gibt es nicht.")
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "motiv_neu_0100beef_f2",
                                    "satz": SATZ_BILD_NEU_GESCHEITERT.format(abschnitt=1)}]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}] and api.rufe("motiv_einsetzen") == []
    lauf(api, F)
    assert api.zaehlt("motiv_holen") == 1 and api.zaehlt("hinweis") == 1      # nie wieder gefragt


def test_holen_4xx_erste_fassung_hinweis_fehlendes_bild(bild_neu, zusammen):
    F = bild_neu
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig", erledigt=True)))
    api.motiv_fehler["motiv_holen"] = ApiFehler(410, "weg")
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    assert api.rufe("hinweis") == [{"aid": AID_A, "key": "motiv_fehlt_0100beef_f1", "satz": hinweis_fehlend(1)}]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}]


def test_datei_am_server_leer_ohne_aufruf(bild_neu, zusammen):
    F = bild_neu
    stand = zwei_fassungen()
    stand["motive"][0]["datei"] = None
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=stand)
    bilder_der_gliederung()
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    assert api.rufe("motiv_holen") == [] and api.zaehlt("hinweis") == 1
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0)]}]


def test_datei_am_server_leer_bild_hier_wird_eingesetzt(bild_neu):
    F = bild_neu
    stand = zwei_fassungen()
    stand["motive"][0]["datei"] = ""
    ordner = bilder_der_gliederung()
    (ordner / "m01-0-f2.jpg").write_bytes(JPEG)
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=stand)
    assert lauf(api, F) == "motiv" and api.rufe("motiv_holen") == [] and api.zaehlt("motiv_einsetzen") == 1


def test_holen_5xx_wartet_weiter(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=zwei_fassungen(), holen_fehler={"m01-0-2-1.jpg"})
    for _ in range(3):
        assert lauf(api, F) == "wartet"
    assert zusammen == [] and api.zaehlt("motiv_holen") == 3 and api.rufe("hinweis") == []


def test_aufgeraeumte_bilder_kommen_in_jedem_durchlauf_zurueck(bild_neu, zusammen):
    # alles gesehen; das Aufraeumen hat den Ordner des Auftrags entfernt: das naechste Mal wird nachgeladen
    F = bild_neu
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=ALLE_ERLEDIGT)
    assert lauf(api, F) == "video"
    assert sorted(r["ziel"] for r in api.rufe("motiv_holen")) == ["m01-0-f1.jpg", "m02-1-f1.jpg"]
    lauf(api, F)
    assert api.zaehlt("motiv_holen") == 2                       # nur ein Blick auf die Dateien
    shutil.rmtree(werkbank_ablage.auftrag_ordner(AID_A))
    lauf(api, F)
    assert api.zaehlt("motiv_holen") == 4 and api.rufe("motive_erledigt") == []


def test_erledigtes_bild_am_server_weg_sperrt_nicht_und_meldet_nichts(bild_neu, zusammen):
    F = bild_neu
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=ALLE_ERLEDIGT)
    api.motiv_fehler["motiv_holen"] = ApiFehler(404, "weg")
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    assert api.rufe("hinweis") == [] and api.rufe("motive_erledigt") == []


def test_keine_szene_nennt_den_abschnitt_einmal_gesehen(bild_neu, zusammen, caplog):
    F = bild_neu
    werk_ = fertiges_reel(video_fassung=0)
    werk_["szenen"][0]["vorgabe"] = [{"nr": 1}]                 # Abschnitt 2 steht in keiner Szene
    ordner = bilder_der_gliederung()
    (ordner / "m02-1-f2.jpg").write_bytes(JPEG)
    api = BildNeuApi([werk_], motive=stand_m(zeile_m(1, 0, "fertig", erledigt=True), zeile_m(2, 1, "fertig", fassung=2)))
    with caplog.at_level("WARNING", logger=wa.LOG.name):
        for _ in range(3):
            assert lauf(api, F) == "video"
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(2, 1)]}] and api.rufe("motiv_einsetzen") == []
    assert sum("ohne passende Szene" in r.getMessage() for r in caplog.records) == 1


# --- Fix-Runde 2: der Merker "endgueltig weg" gilt je Fassung ------------------------------------------------------

def test_weg_in_fassung_2_neues_bild_in_fassung_3_kommt_an(bild_neu, ton_da, zusammen):
    F, api = bild_neu, ton_da
    api.werke = [fertiges_reel(video_fassung=0)]
    api.nehmen.pop(AID_A, None)
    api.stand = zwei_fassungen()
    api.motiv_fehler["motiv_holen"] = ApiFehler(404, "Das Bild gibt es nicht.")
    assert lauf(api, F) == "video" and api.zaehlt("hinweis") == 1          # Fassung 2: Hinweis, gesehen, frei
    # der Betreiber bestellt noch einmal neu: dieselbe id, Fassung 3, mit Datei
    api.stand = stand_m(zeile_m(1, 0, "fertig", fassung=3), zeile_m(2, 1, "fertig", erledigt=True))
    assert lauf(api, F) == "motiv"
    assert api.rufe("motiv_holen")[-1] == {"aid": AID_A, "name": "m01-0-3-1.jpg", "ziel": "m01-0-f3.jpg"}
    (e,) = api.rufe("motiv_einsetzen")
    assert e["ids"] == [mid(1, 0)] and e["bild"]["schritte"][0]["datei"] == "auftrag/m01-0-f3.jpg"
    # die Datenbank setzt Szene 1 zurueck (ton_aus_variante 1, Variante 2): gerendert aus dem behaltenen Ton
    api.stand["motive"][0]["erledigt"] = True
    s1 = reel_szene(variante=2, layout_versatz=-1, ton_aus_variante=1, bild=e["bild"])
    w = fertiges_reel(video_veraltet=True, alle_fertig=False)
    w["szenen"][0] = {**s1, "stand": "text_ok"}
    api.werke, api.nehmen[AID_A] = [w], s1
    assert lauf(api, F) == "clip" and len(F["sprechen"].gerufen) == 1
    assert F["rendern"].aufrufe[-1].szene["bild"]["schritte"][0]["datei"] == "auftrag/m01-0-f3.jpg"


def test_weg_und_melden_scheitert_sperrt_spaeter_nicht(bild_neu, zusammen):
    # Holen 4xx -> gemerkt; das Melden scheitert erst mit 5xx, das Nachmelden dann mit 4xx: die Zeile bleibt
    # ungesehen. Der naechste Durchlauf darf trotzdem nicht warten.
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=zwei_fassungen())
    api.motiv_fehler["motiv_holen"] = ApiFehler(404, "Das Bild gibt es nicht.")
    api.motiv_fehler["motive_erledigt"] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    api.motiv_fehler["motive_erledigt"] = ApiFehler(404, "Unbekannter Auftrag")       # trifft das Nachmelden
    assert lauf(api, F) == "video" and zusammen == [AID_A, AID_A]
    # Schlusswelle Plan C: dazu einmal der Hinweis kurzform_motive_datenbank (das Melden scheiterte mit 5xx)
    assert api.zaehlt("motiv_holen") == 1
    assert [h["key"] for h in api.rufe("hinweis")] == ["motiv_neu_0100beef_f2", "kurzform_motive_datenbank"]
    assert api.stand["motive"][0]["erledigt"] is True                     # neu gemeldet, diesmal angenommen
    assert lauf(api, F) == "video" and zusammen == [AID_A] * 3


# --- Schlusswelle Plan C: 5xx im Motiv-Weg, Frist fuer ein neu bestelltes Bild -----------------------------------
# Ein 5xx (die API: MOTIV_DB_FEHLER) aendert sich durch Warten: nichts aufgeben, nichts als gesehen melden, nichts
# bauen, solange Zeilen offen sind; der naechste Durchlauf versucht es; einmal je Auftrag der Hinweis
# kurzform_motive_datenbank.

def _db_hinweise(api):
    return [h for h in api.rufe("hinweis") if h["key"] == "kurzform_motive_datenbank"]


def test_satz_motive_datenbank():
    assert wa.SATZ_MOTIVE_DATENBANK == "Die Datenbank nimmt die Bilder gerade nicht an. Die Werkbank versucht es weiter."


@pytest.mark.parametrize("weg", ["motive_anlegen", "motive_abschliessen"])
def test_gliederung_5xx_dreimal_ein_hinweis_nichts_gebaut(ohne_schlaf, weg):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "fertig"), frist=True, vergeben=True))
    for _ in range(3):
        api.motiv_fehler[weg] = ApiFehler(503, "Die Datenbank hat die Bilder gerade nicht angenommen.")
        assert lauf(api, F) == "fehler"
    assert api.zaehlt(weg) == 3                                    # jeder Durchlauf versucht es neu
    assert _db_hinweise(api) == [{"aid": AID_A, "key": "kurzform_motive_datenbank",
                                  "satz": wa.SATZ_MOTIVE_DATENBANK}]
    for name in ("kurzform", "gliederung_aufgegeben", "motive_erledigt", "motiv_holen"):
        assert api.rufe(name) == [], name
    assert lauf(api, F) == "gliederung" and len(_db_hinweise(api)) == 1


def test_gliederung_erledigt_5xx_nachgemeldet_ein_hinweis(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "fertig"), zeile_m(2, 1, "fertig"), vergeben=True))
    api.motiv_fehler["motive_erledigt"] = ApiFehler(503, "kurz weg")
    assert lauf(api, F) == "gliederung"
    assert len(_db_hinweise(api)) == 1 and ("motive_erledigt", AID_A) in wa._gedaechtnis(api)["meldungen_offen"]
    assert all(not z["erledigt"] for z in api.stand["motive"])     # nichts als gesehen
    api.werke = [werk(eingabe=REEL_MOTIVE, stand="text_ok")]
    api.motiv_fehler["motive_erledigt"] = ApiFehler(503, "kurz weg")
    lauf(api, F)                                                   # das Nachmelden scheitert noch einmal
    lauf(api, F)
    assert api.zaehlt("motive_erledigt") >= 3 and len(_db_hinweise(api)) == 1
    assert all(z["erledigt"] for z in api.stand["motive"])


def test_bild_neu_erledigt_5xx_wird_nachgemeldet_ein_hinweis(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "gescheitert", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.motiv_fehler["motive_erledigt"] = ApiFehler(503, "kurz weg")
    lauf(api, F)
    assert len(_db_hinweise(api)) == 1 and not api.stand["motive"][0]["erledigt"]
    lauf(api, F)
    assert api.stand["motive"][0]["erledigt"] and len(_db_hinweise(api)) == 1


def test_einsetzen_5xx_mehrmals_ein_hinweis_nichts_gesehen(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    for _ in range(3):
        api.motiv_fehler["motiv_einsetzen"] = ApiFehler(502, "kurz weg")
        assert lauf(api, F) == "wartet"
    assert api.zaehlt("motiv_einsetzen") == 3 and len(_db_hinweise(api)) == 1
    assert api.rufe("motive_erledigt") == [] and zusammen == []    # nicht gesehen, nicht weitergegeben
    assert not any(h["key"].startswith("motiv_neu_") for h in api.rufe("hinweis"))


def test_4xx_meldet_den_datenbank_hinweis_nicht(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "fertig", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.motiv_fehler["motiv_einsetzen"] = ApiFehler(422, "passt nicht")
    lauf(api, F)
    assert _db_hinweise(api) == []


def test_db_hinweis_je_auftrag(ohne_schlaf):
    F = ohne_schlaf
    api = MotivKurzApi([werk(eingabe=REEL_MOTIVE), werk(aid=AID_B, eingabe=REEL_MOTIVE)],
                       motive=stand_m(zeile_m(1, 0, "offen"), zeile_m(2, 1, "offen")))
    zaehler = {"n": 0}
    original = api.motive_anlegen

    def immer_503(aid, motive):
        zaehler["n"] += 1
        original(aid, motive)
        raise ApiFehler(503, "kurz weg")
    api.motive_anlegen = immer_503
    for _ in range(2):
        ein_durchlauf(api, fragen=Fragen(), **F)
    assert sorted(h["aid"] for h in _db_hinweise(api)) == [AID_A, AID_B] and zaehler["n"] == 4


# Frist fuer ein neu bestelltes Bild: _motive fragt abschliessen, wenn es ein offenes Motiv ab Fassung 2 sieht,
# hoechstens einmal je Durchlauf und Auftrag. Die Datenbank rechnet die Zeit; der Arbeiter liest nichts neu.

def test_neu_bestelltes_bild_frist_um_dann_wie_gescheitert(bild_neu, zusammen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "offen", fassung=2), zeile_m(2, 1, "offen", fassung=3),
                                    frist=True, vergeben=True))
    api.neu_abgelaufen = True
    assert lauf(api, F) == "wartet" and zusammen == []
    assert api.rufe("motive_abschliessen") == [{"aid": AID_A}]       # einmal, auch bei zwei offenen
    assert api.zaehlt("motive") == 1                                  # kein zweites Lesen in diesem Durchlauf
    assert [z["stand"] for z in api.stand["motive"]] == ["gescheitert", "gescheitert"]
    assert api.stand["motive"][0]["fehler"] == "Die Zeit für das Bild ist abgelaufen."
    assert api.rufe("hinweis") == [] and api.rufe("motive_erledigt") == []
    # naechster Durchlauf: wie ein gescheitertes neues Bild (Hinweis, gesehen, das alte Bild bleibt, weiter)
    assert lauf(api, F) == "video" and zusammen == [AID_A]
    assert [h["key"] for h in api.rufe("hinweis")] == ["motiv_neu_0100beef_f2", "motiv_neu_0210beef_f3"]
    assert api.rufe("motive_erledigt") == [{"aid": AID_A, "ids": [mid(1, 0), mid(2, 1)]}]
    assert api.zaehlt("motive_abschliessen") == 1 and api.rufe("motiv_einsetzen") == []


@pytest.mark.parametrize("zeilen", [
    [zeile_m(1, 0, "in_arbeit", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)],
    [zeile_m(1, 0, "offen"), zeile_m(2, 1, "fertig", erledigt=True)],                    # erste Fassung
    [zeile_m(1, 0, "fertig", fassung=2, erledigt=True), zeile_m(2, 1, "gescheitert", fassung=2, erledigt=True)],
], ids=["in_arbeit", "erste_fassung", "nichts_offen"])
def test_ohne_offenes_neu_bestelltes_bild_kein_abschliessen(bild_neu, zusammen, zeilen):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)], motive=stand_m(*zeilen, frist=True, vergeben=True))
    api.neu_abgelaufen = True
    lauf(api, F)
    lauf(api, F)
    assert api.rufe("motive_abschliessen") == []


@pytest.mark.parametrize("code", [503, 409])
def test_abschliessen_scheitert_wird_im_naechsten_durchlauf_wiederholt(bild_neu, zusammen, code):
    F = bild_neu
    bilder_der_gliederung()
    api = BildNeuApi([fertiges_reel(video_fassung=0)],
                     motive=stand_m(zeile_m(1, 0, "offen", fassung=2), zeile_m(2, 1, "fertig", erledigt=True)))
    api.neu_abgelaufen = True
    api.motiv_fehler["motive_abschliessen"] = ApiFehler(code, "kurz weg")
    assert lauf(api, F) == "wartet" and zusammen == []
    assert api.stand["motive"][0]["stand"] == "offen"
    assert len(_db_hinweise(api)) == (1 if code >= 500 else 0)
    assert api.rufe("gliederung_aufgegeben") == [] and api.rufe("motive_erledigt") == []
    assert lauf(api, F) == "wartet" and api.zaehlt("motive_abschliessen") == 2
    assert api.stand["motive"][0]["stand"] == "gescheitert"
    assert lauf(api, F) == "video" and zusammen == [AID_A] and len(_db_hinweise(api)) == (1 if code >= 500 else 0)
