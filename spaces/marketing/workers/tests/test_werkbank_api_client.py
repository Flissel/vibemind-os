"""Client der Werkbank-API: Upload in Teilen und Fehlerform; `_senden` ist der einzige gefakte Punkt."""
import json

import pytest

from spaces.marketing.workers import werkbank_api as wa
from spaces.marketing.workers.bild_worker import ApiFehler

AID_A = "0123abcd-1111-4222-8333-444455556666"


# --- Hochladen --------------------------------------------------------------------------------

class UploadApi(wa.WerkbankApi):
    def __init__(self, skript):
        self.skript, self.log, self.schlafen = list(skript), [], lambda s: None

    def _senden(self, methode, pfad, koerper=None, typ="application/json", zeit=60):
        self.log.append((methode, pfad, koerper if methode != "PUT" else len(koerper)))
        aktion = self.skript.pop(0) if self.skript else None
        if callable(aktion):
            return aktion(methode, pfad, koerper)
        if methode == "POST" and pfad.endswith("/beginnen"):
            return 200, {"ok": True, "laenge": 0}
        if methode == "PUT":
            off = int(pfad.rsplit("=", 1)[1])
            return 200, {"laenge": off + len(koerper)}
        return 200, {"ok": True}


def test_hochladen_in_teilen_mit_sha256(tmp_path, monkeypatch):
    monkeypatch.setattr(wa, "TEIL_BYTES", 10)
    f = tmp_path / "wb-0123abcd-s01-f0.mp4"
    f.write_bytes(bytes(range(25)))
    api = UploadApi([])
    api.hochladen(AID_A, f.name, f)
    puts = [x for x in api.log if x[0] == "PUT"]
    assert [p[1].rsplit("=", 1)[1] for p in puts] == ["0", "10", "20"] and [p[2] for p in puts] == [10, 10, 5]
    import hashlib
    assert json.loads(api.log[-1][2]) == {"sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
    assert json.loads(api.log[0][2]) == {"bytes": 25}


def test_hochladen_setzt_nach_409_an_der_gemeldeten_laenge_fort(tmp_path, monkeypatch):
    monkeypatch.setattr(wa, "TEIL_BYTES", 10)
    f = tmp_path / "x.mp4"
    f.write_bytes(bytes(range(25)))
    api = UploadApi([None, lambda m, p, k: (200, {"laenge": 10}), lambda m, p, k: (409, {"detail": "Offset", "laenge": 20})])
    api.hochladen(AID_A, "x.mp4", f)
    puts = [x[1].rsplit("=", 1)[1] for x in api.log if x[0] == "PUT"]
    assert puts == ["0", "10", "20"]          # nach dem 409 geht es bei 20 weiter, nicht bei 10 noch einmal


def test_hochladen_gibt_nach_drei_wiederholungen_auf(tmp_path, monkeypatch):
    monkeypatch.setattr(wa, "TEIL_BYTES", 10)
    f = tmp_path / "x.mp4"
    f.write_bytes(bytes(range(25)))
    kaputt = lambda m, p, k: (503, {})    # noqa: E731
    api = UploadApi([None] + [kaputt] * 10)
    with pytest.raises(ApiFehler):
        api.hochladen(AID_A, "x.mp4", f)
    assert len([x for x in api.log if x[0] == "PUT"]) == 1 + wa.WIEDERHOLUNGEN


def test_hochladen_netzfehler_wird_wiederholt(tmp_path, monkeypatch):
    f = tmp_path / "x.mp4"
    f.write_bytes(b"abc")

    def weg(m, p, k):
        raise ConnectionResetError()
    api = UploadApi([None, weg, weg])
    api.hochladen(AID_A, "x.mp4", f)
    assert len([x for x in api.log if x[0] == "PUT"]) == 3 and api.log[-1][1].endswith("/abschliessen")


def test_neue_routen_senden_pfad_und_koerper():
    """C1/I1/I3/M10: Aufgeben, gescheitertes Video und Bild mit Quellen/Belegen gehen an die richtigen Routen."""
    api = UploadApi([])
    sid = "9999abcd-1111-4222-8333-444455556666"
    assert api.szene_aufgegeben(sid, "Grund", "W") is True
    assert api.gliederung_aufgegeben(AID_A, "Grund", "") is True
    assert api.video_gescheitert(AID_A, 2, "Grund") is True
    assert api.szene_bild(sid, "slide", {"schritte": []}, ["auftrag"], [{"aussage": "a", "quelle": "auftrag"}])
    assert api.szene_bild(sid, "slide", {"schritte": []})
    pfade = [(m, p, json.loads(k)) for m, p, k in api.log]
    assert pfade[0] == ("POST", f"/szene/{sid}/aufgegeben", {"grund": "Grund", "wunsch": "W"})
    assert pfade[1] == ("POST", f"/{AID_A}/gliederung-aufgegeben", {"grund": "Grund", "wunsch": ""})
    assert pfade[2] == ("POST", f"/{AID_A}/video-gescheitert", {"grund": "Grund", "versuch": 2})
    assert pfade[3][2] == {"bildart": "slide", "bild": {"schritte": []}, "quellen": ["auftrag"],
                           "belege": [{"aussage": "a", "quelle": "auftrag"}]}
    assert pfade[4][2] == {"bildart": "slide", "bild": {"schritte": []}}   # ohne Listen: alte Werte bleiben


def test_api_fehler_traegt_laenge_bei_409():
    class A(wa.WerkbankApi):
        def __init__(self):
            pass

        def _senden(self, *a, **k):
            return 409, {"detail": "falscher Offset", "laenge": 7}
    with pytest.raises(ApiFehler) as e:
        A()._anfrage("PUT", "/x")
    assert e.value.code == 409 and e.value.laenge == 7


def test_hochladen_faengt_abgebrochene_antworten_wie_netzfehler(tmp_path):
    import http.client
    f = tmp_path / "x.mp4"
    f.write_bytes(b"abc")

    def abgebrochen(m, p, k):
        raise http.client.IncompleteRead(b"")
    api = UploadApi([None, abgebrochen])
    api.hochladen(AID_A, "x.mp4", f)
    assert len([x for x in api.log if x[0] == "PUT"]) == 2


# --- Holen -----------------------------------------------------------------------------------

class _Antwort:
    def __init__(self, daten, laenge=None, bruch=False):
        self.daten, self.bruch = daten, bruch
        self.headers = {"Content-Length": str(len(daten) if laenge is None else laenge)}
        self._pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        if self.bruch and self._pos:
            raise ConnectionResetError
        stueck = self.daten[self._pos:self._pos + (n if n and n > 0 else len(self.daten))]
        self._pos += len(stueck)
        return stueck


def _holer(antwort):
    api = wa.WerkbankApi("https://vm", "k")
    api.gerufen = []
    api._oeffnen = lambda pfad, zeit=300: (api.gerufen.append(pfad), antwort)[1]
    return api


def test_holen_streamt_in_datei_und_nennt_bytes(tmp_path):
    api = _holer(_Antwort(b"x" * 3_000_000))
    ziel = tmp_path / "wb-0123abcd-s01-f0.mp4"
    assert api.holen(AID_A, ziel.name, ziel) == 3_000_000
    assert ziel.read_bytes() == b"x" * 3_000_000 and api.gerufen == [f"/{AID_A}/datei/{ziel.name}"]
    assert not list(tmp_path.glob("*.teil"))


def test_holen_unvollstaendig_hinterlaesst_nichts(tmp_path):
    api = _holer(_Antwort(b"abc", laenge=10))
    ziel = tmp_path / "a.mp4"
    with pytest.raises(ApiFehler):
        api.holen(AID_A, "a.mp4", ziel)
    assert list(tmp_path.iterdir()) == []


def test_holen_http_fehler_wird_api_fehler(tmp_path):
    import io
    import urllib.error

    def wirft(pfad, zeit=300):
        raise urllib.error.HTTPError("u", 404, "n", {}, io.BytesIO(b"{}"))
    api = wa.WerkbankApi("https://vm", "k")
    api._oeffnen = wirft
    with pytest.raises(ApiFehler) as e:
        api.holen(AID_A, "a.mp4", tmp_path / "a.mp4")
    assert e.value.code == 404 and list(tmp_path.iterdir()) == []


def test_werkbank_api_selbst():
    """Selbstlauf (112): POST auf /{aid}/selbst ohne Koerper, die Zahl der entschiedenen Vorschlaege kommt zurueck."""
    api = UploadApi([lambda m, p, k: (200, {"entschieden": 3})])
    assert api.selbst(AID_A) == 3
    assert api.log == [("POST", f"/{AID_A}/selbst", None)]
    api = UploadApi([lambda m, p, k: (200, {})])
    assert api.selbst(AID_A) == 0
    api = UploadApi([lambda m, p, k: (404, {"detail": "Unbekannter Auftrag"})])
    with pytest.raises(ApiFehler) as e:
        api.selbst(AID_A)
    assert e.value.code == 404


def test_werkbank_api_stimmen():
    """Stimmwahl (Brief 9): POST /stimmen mit {namen: [...]} (nur Namen); 404 einer alten API kommt als ApiFehler."""
    api = UploadApi([lambda m, p, k: (200, {"ok": True, "namen": 2})])
    assert api.stimmen(["eigene-b", "standard"]) == 2
    assert api.log[0][:2] == ("POST", "/stimmen") and json.loads(api.log[0][2]) == {"namen": ["eigene-b", "standard"]}
    api = UploadApi([lambda m, p, k: (404, {"detail": "Not Found"})])
    with pytest.raises(ApiFehler):
        api.stimmen([])


def test_konto_stimmen_meldet_ueber_video_setup():
    """Stimme je Marke: POST video_setup.PFAD_KONTO_STIMMEN mit {stimmen: [...]} und dem Schluessel des Arbeiters;
    True bei Status 200, False bei einem Fehler (wirft nicht)."""
    import urllib.error

    from spaces.marketing.claw import video_setup

    class Antwort:
        def __init__(self, roh, status):
            self.roh, self.status = roh, status

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self.roh

    def netz(status=200, fehler=None):
        def oeffnen(req, timeout):
            gesehen.append((req.get_method(), req.full_url, req.get_header("X-bild-key"), json.loads(req.data)))
            if fehler is not None:
                raise fehler
            return Antwort(json.dumps({"ok": status == 200, "anzahl": 1}).encode(), status)
        return oeffnen

    stimmen = [{"kennung": "AbCdEfGh12", "name": "Eins", "art": "premade", "sprache": "de", "probe": ""}]
    api, gesehen = wa.WerkbankApi("https://vm/", "k-arbeiter"), []
    assert api.konto_stimmen(stimmen, oeffnen=netz()) is True
    assert gesehen == [("POST", "https://vm" + video_setup.PFAD_KONTO_STIMMEN, "k-arbeiter", {"stimmen": stimmen})]
    assert api.konto_stimmen(stimmen, oeffnen=netz(503)) is False
    assert api.konto_stimmen(stimmen, oeffnen=netz(fehler=urllib.error.HTTPError("u", 404, "n", {}, None))) is False
    assert api.konto_stimmen(stimmen, oeffnen=netz(fehler=OSError("weg"))) is False


def test_ordner_meldet_ueber_video_setup(monkeypatch):
    """Video-Setup-Anschluss, Teil 1: die Namen der Bild- und Code-Ordner gehen ueber video_setup.ordner_melden, mit
    Adresse und Schluessel dieses Zugangs und dem eingespritzten oeffnen; die Antwort kommt unveraendert zurueck."""
    from spaces.marketing.claw import video_setup

    gerufen, oeffnen = [], object()

    def melden(api, schluessel, bild, code, oeffnen=None):
        gerufen.append((api, schluessel, bild, code, oeffnen))
        return True
    monkeypatch.setattr(video_setup, "ordner_melden", melden)
    api = wa.WerkbankApi("https://vm/", "k-arbeiter")
    assert api.ordner(("bilder_a",), ["code_a"], oeffnen=oeffnen) is True
    assert gerufen == [("https://vm", "k-arbeiter", ["bilder_a"], ["code_a"], oeffnen)]
    monkeypatch.setattr(video_setup, "ordner_melden", lambda a, s, b, c, oeffnen=None: False)
    assert api.ordner([], []) is False


def test_api_client_reicht_weiter(monkeypatch):
    """Avatar mit Lippen-Bewegung: figur_bild, figur_clip und personen reichen an video_setup weiter, mit Adresse
    und Schluessel dieses Zugangs und dem eingespritzten oeffnen; die Rueckgabe kommt unveraendert zurueck."""
    from spaces.marketing.claw import video_setup

    gerufen = []
    oeffnen = object()
    personen = frozenset({("a", "f" * 64)})

    def bild(api, schluessel, kennung, teil, oeffnen=None):
        gerufen.append(("bild", api, schluessel, kennung, teil, oeffnen))
        return b"png"

    def clip(api, schluessel, kennung, oeffnen=None):
        gerufen.append(("clip", api, schluessel, kennung, oeffnen))
        return b"mp4"

    def liste(api, schluessel, oeffnen=None):
        gerufen.append(("personen", api, schluessel, oeffnen))
        return personen

    monkeypatch.setattr(video_setup, "figur_bild_holen", bild)
    monkeypatch.setattr(video_setup, "figur_clip_holen", clip)
    monkeypatch.setattr(video_setup, "personen_holen", liste)
    api = wa.WerkbankApi("https://vm/", "k-arbeiter")
    assert api.figur_bild("eule", "halb", oeffnen=oeffnen) == b"png"
    assert api.figur_clip("sprecherin", oeffnen=oeffnen) == b"mp4"
    assert api.personen(oeffnen=oeffnen) is personen
    assert gerufen == [("bild", "https://vm", "k-arbeiter", "eule", "halb", oeffnen),
                       ("clip", "https://vm", "k-arbeiter", "sprecherin", oeffnen),
                       ("personen", "https://vm", "k-arbeiter", oeffnen)]
    # ohne oeffnen geht None weiter (das echte Oeffnen); None (nicht lesbar) kommt unveraendert zurueck
    monkeypatch.setattr(video_setup, "personen_holen", lambda a, s, oeffnen=None: gerufen.append(oeffnen))
    assert api.personen() is None and gerufen[-1] is None


def test_api_client_personen_nicht_lesbar_bleibt_none():
    """Ueber den echten Weg: eine Liste mit falschem Eintrag ist nicht lesbar (None), nie eine gekuerzte Menge."""
    class Antwort:
        status = 200

        def __init__(self, roh):
            self.roh = roh

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self.roh

    def netz(daten):
        return lambda req, timeout: Antwort(json.dumps(daten).encode())

    api = wa.WerkbankApi("https://vm", "k")
    gut = {"kennung": "a", "fassung": "f" * 64}
    assert api.personen(oeffnen=netz({"personen": [gut]})) == frozenset({("a", "f" * 64)})
    assert api.personen(oeffnen=netz({"personen": []})) == frozenset()
    assert api.personen(oeffnen=netz({"personen": [gut, {"kennung": "B", "fassung": "f" * 64}]})) is None


# --- Bildauftraege aus Motiven (Plan 2026-12-23) ----------------------------------------------

SID_A = "9999abcd-1111-4222-8333-444455556666"
MID_A = "0123abcd-8888-8888-8888-888888888888"
MOTIVE = [{"abschnitt": 1, "bild": 0, "motiv": "Ein Feld im Nebel"}, {"abschnitt": 2, "bild": 1, "motiv": "Hände im Teig"}]


class Aufzeichner(wa.WerkbankApi):
    """Ersetzt `_anfrage`: zeichnet (Methode, Pfad, Koerper) auf und gibt die naechste vorbereitete Antwort."""
    def __init__(self, *antworten):
        self.antworten, self.rufe = list(antworten), []

    def _anfrage(self, methode, pfad, daten=None):
        self.rufe.append((methode, pfad, daten))
        return self.antworten.pop(0) if self.antworten else {}


def test_motive_anlegen():
    api = Aufzeichner({"anzahl": 2}, {})
    assert api.motive_anlegen(AID_A, MOTIVE) == 2
    assert api.rufe == [("POST", f"/{AID_A}/motive", {"motive": MOTIVE})]
    assert api.motive_anlegen(AID_A, MOTIVE) == 0


def test_motive_anlegen_409_wird_api_fehler():
    api = UploadApi([lambda m, p, k: (409, {"detail": "Die Bildaufträge passen nicht zu diesem Auftrag"})])
    with pytest.raises(ApiFehler) as e:
        api.motive_anlegen(AID_A, MOTIVE)
    assert e.value.code == 409 and api.log[0][:2] == ("POST", f"/{AID_A}/motive")


def test_motive_lesen():
    stand = {"motive": [{"id": MID_A, "stand": "fertig"}], "frist_abgelaufen": False, "vergeben": True}
    api = Aufzeichner(stand)
    assert api.motive(AID_A) == stand
    assert api.rufe == [("GET", f"/{AID_A}/motive", None)]


def test_motive_erledigt():
    api = Aufzeichner({"anzahl": 1})
    assert api.motive_erledigt(AID_A, (MID_A,)) == 1
    assert api.rufe == [("POST", f"/{AID_A}/motive/erledigt", {"ids": [MID_A]})]


def test_motive_abschliessen():
    api = Aufzeichner({"anzahl": 2}, {"anzahl": None})
    assert api.motive_abschliessen(AID_A) == 2 and api.motive_abschliessen(AID_A) == 0
    assert api.rufe == [("POST", f"/{AID_A}/motive/abschliessen", None)] * 2


def test_motiv_einsetzen():
    b = {"schritte": [{"vorlage": "avatar", "ab_satz": 0}, {"vorlage": "bildszene", "ab_satz": 1,
                                                             "datei": "auftrag/m01-0-f2.jpg"}]}
    api = Aufzeichner({"ok": True}, {"ok": False}, {})
    assert api.motiv_einsetzen(SID_A, b, [MID_A]) is True
    assert api.motiv_einsetzen(SID_A, b, [MID_A]) is False and api.motiv_einsetzen(SID_A, b, []) is False
    assert api.rufe[0] == ("POST", f"/szene/{SID_A}/motiv-bild", {"bild": b, "ids": [MID_A]})
    assert api.rufe[2] == ("POST", f"/szene/{SID_A}/motiv-bild", {"bild": b, "ids": []})


def test_motiv_holen_ueber_teil_datei(tmp_path):
    api = _holer(_Antwort(b"\xff\xd8\xff" + b"x" * 500))
    ziel = tmp_path / "m01-0-1-1.jpg"
    assert api.motiv_holen(AID_A, "m01-0-1-1.jpg", ziel) == 503
    assert ziel.read_bytes() == b"\xff\xd8\xff" + b"x" * 500
    assert api.gerufen == [f"/{AID_A}/motiv/m01-0-1-1.jpg"] and not list(tmp_path.glob("*.teil"))


def test_motiv_holen_fehler_hinterlaesst_nichts(tmp_path):
    import io
    import urllib.error

    def wirft(pfad, zeit=300):
        raise urllib.error.HTTPError("u", 404, "n", {}, io.BytesIO(b"{}"))
    api = wa.WerkbankApi("https://vm", "k")
    api._oeffnen = wirft
    with pytest.raises(ApiFehler) as e:
        api.motiv_holen(AID_A, "m01-0-1-1.jpg", tmp_path / "m01-0-1-1.jpg")
    assert e.value.code == 404 and list(tmp_path.iterdir()) == []
    api = _holer(_Antwort(b"abc" * 10, bruch=True))
    with pytest.raises(ConnectionResetError):
        api.motiv_holen(AID_A, "m01-0-1-1.jpg", tmp_path / "m01-0-1-1.jpg")
    assert list(tmp_path.iterdir()) == []


def test_clip_figur_ueber_video_setup(monkeypatch):
    """Video-Setup-Anschluss, Teil 5: die Figur am Clip geht ueber video_setup.clip_figur_melden."""
    from spaces.marketing.claw import video_setup

    gerufen, oeffnen = [], object()

    def melden(api, schluessel, szene, variante, figur, oeffnen=None):
        gerufen.append((api, schluessel, szene, variante, figur, oeffnen))
        return True
    monkeypatch.setattr(video_setup, "clip_figur_melden", melden)
    api = wa.WerkbankApi("https://vm/", "k-arbeiter")
    assert api.clip_figur("sid-1", 2, "eule", oeffnen=oeffnen) is True
    assert gerufen == [("https://vm", "k-arbeiter", "sid-1", 2, "eule", oeffnen)]
