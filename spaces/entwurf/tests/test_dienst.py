"""Start des Dienstes: Einstellungen, der ganze Weg ueber HTTP, belegte Ports, begrenztes Ende."""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from spaces.entwurf import dienst as modul
from spaces.entwurf.ablage import Ablage
from spaces.entwurf.dienst import Dienst, main
from spaces.entwurf.einstellungen import Einstellungen, EinstellungsFehler, lesen
from spaces.entwurf.tests.platzhalter import Platzhalter
from spaces.entwurf.tests.test_aussehen import VOLL, marketing
from spaces.entwurf.tests.test_zaehler import ersatz
from spaces.entwurf.tests.test_zaehler import modul as budget_modul  # noqa: F401 - Fixture

WURZEL = Path(__file__).resolve().parents[3]
SCHLUESSEL = "probe-schluessel-stadtfest"
TOKEN = "probe-token-werkzeug"
AUSSEHEN = "probe-schluessel-aussehen"
GEHEIM = "Losbude mit Riesenrad"
NEUSTART = "Der Entwurfsdienst wurde während des Laufs neu gestartet"
PFLICHT = {"ENTWURF_SCHLUESSEL": SCHLUESSEL, "OD_API_TOKEN": TOKEN, "LOCALAPPDATA": r"C:\Daten"}


# --- lesen ---

def test_vorgaben():
    e = lesen(PFLICHT)
    assert (e.schluessel, e.werkzeug_token) == (SCHLUESSEL, TOKEN)
    assert e.werkzeug_url == "http://127.0.0.1:7456"
    assert e.daten == Path(r"C:\Daten") / "VibeMind" / "entwurf"
    assert (e.port_steuerung, e.port_auslieferung) == (8180, 8181)
    assert (e.marke, e.aussehen_schluessel) == ("", "")
    assert e.marketing_url == "http://127.0.0.1:5510"


def test_alles_gesetzt():
    e = lesen(PFLICHT | {"ENTWURF_WERKZEUG_URL": "http://127.0.0.1:9000", "ENTWURF_DATEN": r"D:\Entwurf",
                         "ENTWURF_PORT": "9001", "ENTWURF_AUSLIEFERUNG_PORT": " 9002 ", "ENTWURF_MARKE": "stadtfest",
                         "MARKETING_API_URL": "http://127.0.0.1:9003", "MARKETING_AUSSEHEN_KEY": f" {AUSSEHEN}\r\n"})
    assert e == Einstellungen(schluessel=SCHLUESSEL, werkzeug_token=TOKEN, werkzeug_url="http://127.0.0.1:9000",
                              daten=Path(r"D:\Entwurf"), port_steuerung=9001, port_auslieferung=9002,
                              marke="stadtfest", marketing_url="http://127.0.0.1:9003", aussehen_schluessel=AUSSEHEN)


@pytest.mark.parametrize("umgebung, marke", [
    ({"MARKETING_MANDANT": "stadtfest"}, "stadtfest"),
    ({"ENTWURF_MARKE": "jahrmarkt", "MARKETING_MANDANT": "stadtfest"}, "jahrmarkt"),
    ({"ENTWURF_MARKE": "", "MARKETING_MANDANT": "stadtfest"}, ""),  # ausdruecklich neutral
])
def test_marke(umgebung, marke):
    assert lesen(PFLICHT | umgebung).marke == marke


@pytest.mark.parametrize("name, wert", [
    ("ENTWURF_SCHLUESSEL", None), ("ENTWURF_SCHLUESSEL", "  "), ("ENTWURF_SCHLUESSEL", "nur-15-zeichen!"),
    ("ENTWURF_SCHLUESSEL", "mit leerzeichen darin"), ("ENTWURF_SCHLUESSEL", "schlüssel-mit-umlaut"),
    ("ENTWURF_SCHLUESSEL", "zwei-zeilen-text\nzwei-zeilen-text"),
    ("OD_API_TOKEN", None), ("OD_API_TOKEN", " "), ("OD_API_TOKEN", "zwei worte"), ("OD_API_TOKEN", "tökchen-xyz"),
    ("ENTWURF_WERKZEUG_URL", "http://example.org:7456"), ("ENTWURF_WERKZEUG_URL", "http://127.0.0.1:7456/"),
    ("ENTWURF_WERKZEUG_URL", "https://127.0.0.1:7456"), ("ENTWURF_WERKZEUG_URL", "http://127.0.0.1:70000"),
    ("ENTWURF_PORT", "abc"), ("ENTWURF_PORT", "70000"), ("ENTWURF_PORT", "0"), ("ENTWURF_PORT", "8_200"),
    ("ENTWURF_PORT", "9" * 5000), ("ENTWURF_AUSLIEFERUNG_PORT", "-1"),
    ("ENTWURF_AUSLIEFERUNG_PORT", "8180"),  # gleich der Vorgabe des anderen
    ("ENTWURF_MARKE", "../fremd"), ("ENTWURF_MARKE", "Stadt Fest"), ("MARKETING_MANDANT", "Stadt Fest"),
])
def test_unbrauchbar_nennt_den_namen_und_nie_den_wert(name, wert):
    umgebung = {feld: inhalt for feld, inhalt in (PFLICHT | {name: wert}).items() if inhalt is not None}
    with pytest.raises(EinstellungsFehler) as fehler:
        lesen(umgebung)
    assert name in str(fehler.value)
    assert not wert or not wert.strip() or wert not in str(fehler.value)
    assert fehler.value.__suppress_context__ or fehler.value.__context__ is None


def test_ohne_datenordner_und_ohne_localappdata():
    with pytest.raises(EinstellungsFehler, match="ENTWURF_DATEN"):
        lesen(PFLICHT | {"LOCALAPPDATA": ""})


@pytest.mark.parametrize("anfang", [b"", b"\xef\xbb\xbf"])
@pytest.mark.parametrize("name, feld", [("ENTWURF_SCHLUESSEL", "schluessel"), ("OD_API_TOKEN", "werkzeug_token")])
def test_aus_datei(tmp_path, name, feld, anfang):
    datei = tmp_path / "geheim.txt"
    datei.write_bytes(anfang + b"  wert-aus-der-datei\r\n")
    assert getattr(lesen(PFLICHT | {f"{name}_FILE": str(datei)}), feld) == "wert-aus-der-datei"
    del (ohne := dict(PFLICHT))[name]
    assert getattr(lesen(ohne | {f"{name}_FILE": str(datei)}), feld) == "wert-aus-der-datei"


@pytest.mark.parametrize("inhalt", [None, b"", b"\r\n", "wert-aus-der-datei".encode("utf-16")])
@pytest.mark.parametrize("name", ["ENTWURF_SCHLUESSEL", "OD_API_TOKEN"])
def test_unbrauchbare_datei_faellt_nicht_auf_den_anderen_wert_zurueck(tmp_path, name, inhalt):
    datei = tmp_path / "geheim.txt"
    if inhalt is not None:
        datei.write_bytes(inhalt)
    with pytest.raises(EinstellungsFehler, match=f"{name}_FILE") as fehler:
        lesen(PFLICHT | {f"{name}_FILE": str(datei)})
    assert "geheim.txt" not in str(fehler.value)


def test_repr_ohne_geheimnisse():
    text = repr(lesen(PFLICHT | {"MARKETING_AUSSEHEN_KEY": AUSSEHEN}))
    assert "8180" in text
    assert not any(geheim in text for geheim in (SCHLUESSEL, TOKEN, AUSSEHEN))


def test_ohne_zaehlmodul_nur_eine_warnung(caplog, tmp_path):
    lesen(PFLICHT)
    lesen(PFLICHT | {"VIBEMIND_BUDGET_MODUL": str(tmp_path / "fehlt.py")})
    assert [r.levelname for r in caplog.records if "VIBEMIND_BUDGET_MODUL" in r.getMessage()] == ["WARNING"] * 2
    caplog.clear()
    datei = tmp_path / "zaehler.py"
    datei.touch()
    lesen(PFLICHT | {"VIBEMIND_BUDGET_MODUL": str(datei)})
    assert caplog.records == []


def test_unzugaengliches_zaehlmodul_haelt_den_start_nicht_auf(caplog, monkeypatch, tmp_path):
    pfad = str(tmp_path / "gesperrt.py")
    echt = os.stat

    def stat(datei, *rest, **mehr):
        if str(datei) == pfad:
            raise PermissionError(13, "Zugriff verweigert", pfad)
        return echt(datei, *rest, **mehr)

    monkeypatch.setattr(os, "stat", stat)
    assert lesen(PFLICHT | {"VIBEMIND_BUDGET_MODUL": pfad}).port_steuerung == 8180
    [zeile] = caplog.records
    assert zeile.levelname == "WARNING" and "VIBEMIND_BUDGET_MODUL" in zeile.getMessage()
    assert "gesperrt.py" not in caplog.text


# --- Dienst ---

@pytest.fixture
def platzhalter():
    with Platzhalter() as p:
        yield p


@pytest.fixture
def e(tmp_path, platzhalter):
    return Einstellungen(schluessel=SCHLUESSEL, werkzeug_token=platzhalter.token, werkzeug_url=platzhalter.url,
                         daten=tmp_path / "daten", port_steuerung=0, port_auslieferung=0, marke="",
                         marketing_url="http://127.0.0.1:9", aussehen_schluessel="")


@pytest.fixture
def bauen(e):
    """Baut Dienste mit einem Zaehler, der alles erlaubt, und beendet sie am Ende."""
    dienste = []

    def neu(einstellungen=e, **optionen) -> Dienst:
        angaben = {"pause_s": 0.01, "pruefen": lambda: (True, "ok"), "buchen": lambda *_: None}
        dienste.append(Dienst(einstellungen, **(angaben | optionen)))
        return dienste[-1]

    yield neu
    for dienst in dienste:
        dienst.beenden()


def mit(e: Einstellungen, **felder) -> Einstellungen:
    return Einstellungen(**(vars(e) | felder))


def anfrage(port, methode, weg, koerper=None):
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    koepfe = {"X-Entwurf-Key": SCHLUESSEL, "Sec-Fetch-Dest": "iframe"}
    if koerper is not None:
        koerper = json.dumps(koerper)
        koepfe["Content-Type"] = "application/json"
    with contextlib.closing(verbindung):
        verbindung.request(methode, weg, koerper, koepfe)
        antwort = verbindung.getresponse()
        return antwort.status, antwort.read()


def bestellen(dienst: Dienst) -> str:
    status, inhalt = anfrage(dienst.ports[0], "POST", "/auftraege", {
        "titel": "Stadtfest", "beschreibung": GEHEIM, "marke": "stadtfest",
        "herkunft": {"art": "ideen", "kennung": "1"}})
    assert status == 201
    return json.loads(inhalt)["auftrag"]


def zeigen(dienst: Dienst, kennung: str) -> dict:
    status, inhalt = anfrage(dienst.ports[0], "GET", f"/auftraege/{kennung}")
    assert status == 200
    return json.loads(inhalt)


def warten(bedingung) -> None:
    ende = time.monotonic() + 15
    while not bedingung():
        assert time.monotonic() < ende, "nicht rechtzeitig eingetreten"
        time.sleep(0.01)


def frei() -> int:
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def lauscht(port: int) -> bool:
    # Binden statt verbinden: Windows braucht zwei Sekunden, bis es eine Verbindung ablehnt.
    try:
        socket.create_server(("127.0.0.1", port)).close()
    except OSError:
        return True
    return False


def bauender_auftrag(daten: Path) -> str:
    ablage = Ablage(daten)
    kennung = ablage.anlegen("Stadtfest", GEHEIM, "", "ideen", "1")[0].kennung
    assert ablage.beginnen(kennung)
    return kennung


def test_ganzer_weg(e, budget_modul, platzhalter, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    rufe = budget_modul(ersatz())
    with marketing(json.dumps(VOLL).encode()) as api:
        dienst = Dienst(mit(e, marketing_url=api.url, aussehen_schluessel=AUSSEHEN), pause_s=0.01)
        try:
            assert all(port > 0 for port in dienst.ports) and len(set(dienst.ports)) == 2
            dienst.starten()
            kennung = bestellen(dienst)
            warten(lambda: zeigen(dienst, kennung)["stand"] not in ("wartet", "baut"))
            stand = zeigen(dienst, kennung)
            assert (stand["stand"], stand["fassung"], stand["ohne_markenaussehen"]) == ("fertig", 1, False)
            assert anfrage(dienst.ports[1], "GET", f"/{kennung}/") == (200, platzhalter.ergebnis["index.html"])
            assert api.anfragen == [("/api/pult/marke/aussehen?mandant=stadtfest", AUSSEHEN)]
            warten(lambda: len(rufe()) == 2)
            assert [ruf[:3] for ruf in rufe()] == [["pruefen", "entwurf"], ["buchen", "entwurf", "ok"]]
        finally:
            dienst.beenden()
    assert "tokens.css" in platzhalter.laeufe["lauf-1"]["text"]
    assert not any(geheim in caplog.text for geheim in (SCHLUESSEL, platzhalter.token, AUSSEHEN, GEHEIM))


def test_vorgabe_der_marke_gilt_fuer_bestellungen_ohne_marke(e, bauen):
    Ablage(e.daten).anlegen("Stadtfest", GEHEIM, "", "ideen", "1")
    with marketing(json.dumps(VOLL).encode()) as api:
        bauen(mit(e, marke="jahrmarkt", marketing_url=api.url, aussehen_schluessel=AUSSEHEN)).starten()
        warten(lambda: api.anfragen)
    assert api.anfragen[0][0].endswith("?mandant=jahrmarkt")


def test_ohne_zaehlmodul_endet_der_auftrag_mit_dem_satz_des_zaehlers(e, platzhalter, monkeypatch):
    monkeypatch.delenv("VIBEMIND_BUDGET_MODUL", raising=False)
    dienst = Dienst(e, pause_s=0.01)
    try:
        dienst.starten()
        kennung = bestellen(dienst)
        warten(lambda: zeigen(dienst, kennung)["stand"] == "fehler")
        assert zeigen(dienst, kennung)["fehler"] == "Der Tageszähler antwortet nicht"
    finally:
        dienst.beenden()
    assert platzhalter.anfragen == []


@pytest.mark.parametrize("belegt", ["port_steuerung", "port_auslieferung"])
def test_belegter_port_aendert_nichts(e, belegt):
    kennung = bauender_auftrag(e.daten)
    anderer = "port_auslieferung" if belegt == "port_steuerung" else "port_steuerung"
    with socket.create_server(("127.0.0.1", 0)) as fremd:
        ports = {belegt: fremd.getsockname()[1], anderer: frei()}
        with pytest.raises(OSError):
            Dienst(mit(e, **ports))
        with pytest.raises(OSError):
            Dienst(mit(e, **ports, daten=e.daten.with_name("neu")))
        assert not e.daten.with_name("neu").exists()
        socket.create_server(("127.0.0.1", ports[anderer])).close()  # wieder frei
    assert Ablage(e.daten).hole(kennung).stand == "baut"


def test_datenordner_entsteht_erst_beim_starten(e, bauen):
    dienst = bauen()
    assert not e.daten.exists()
    dienst.starten()
    assert (e.daten / "auftraege.sqlite").is_file()


def test_starten_raeumt_auf_bevor_jemand_bestellen_kann(e, bauen):
    kennung = bauender_auftrag(e.daten)
    dienst = bauen()
    dienst.starten()
    assert (zeigen(dienst, kennung)["stand"], zeigen(dienst, kennung)["fehler"]) == ("fehler", NEUSTART)


def test_beenden_mitten_im_lauf(e, bauen, platzhalter):
    platzhalter.verlauf = ["running"]
    dienst = bauen()
    dienst.starten()
    kennung = bestellen(dienst)
    warten(lambda: Ablage(e.daten).hole(kennung).lauf_offen)
    beginn = time.monotonic()
    dienst.beenden()
    assert time.monotonic() - beginn < 5
    assert not any(lauscht(port) for port in dienst.ports)
    assert not laeufer_faeden()
    assert Ablage(e.daten).hole(kennung).stand == "baut"  # erst der naechste Start schliesst ihn ab

    neu = bauen()
    neu.starten()
    assert zeigen(neu, kennung)["fehler"] == NEUSTART
    warten(lambda: ("POST", "/api/runs/lauf-1/cancel") in platzhalter.anfragen)


def laeufer_faeden() -> list[threading.Thread]:
    return [faden for faden in threading.enumerate() if faden.name == "entwurf-laeufer"]


@pytest.fixture
def haengt(platzhalter):
    """Ab jetzt bleibt jede Anfrage im Werkzeug haengen, bis der Test vorbei ist; gesetzt, sobald eine kam."""
    da, weiter = threading.Event(), threading.Event()

    def haken(*_):
        da.set()
        weiter.wait(30)

    platzhalter.haken = haken
    yield da
    weiter.set()
    for faden in laeufer_faeden():
        faden.join(10)


def test_haengendes_werkzeug_haelt_start_und_ende_nicht_auf(e, bauen, haengt):
    kennung = bauender_auftrag(e.daten)
    Ablage(e.daten).merken(kennung, lauf_id="lauf-1", lauf_offen=True)
    dienst = bauen()
    beginn = time.monotonic()
    dienst.starten()
    assert anfrage(dienst.ports[0], "GET", "/health")[0] == 200
    assert time.monotonic() - beginn < 2
    assert zeigen(dienst, kennung)["fehler"] == NEUSTART
    assert haengt.wait(15)
    beginn = time.monotonic()
    dienst.beenden()
    assert time.monotonic() - beginn < 5


def test_beenden_wartet_nicht_auf_eine_haengende_anfrage(bauen, haengt):
    dienst = bauen()
    dienst.starten()
    bestellen(dienst)
    assert haengt.wait(15)
    beginn = time.monotonic()
    dienst.beenden()
    assert time.monotonic() - beginn < 5
    assert not any(lauscht(port) for port in dienst.ports)
    [faden] = laeufer_faeden()
    assert faden.daemon  # haelt das Ende des Prozesses nicht auf
    beginn = time.monotonic()
    dienst.beenden()  # auch jetzt ein zweites Mal
    assert time.monotonic() - beginn < 5


def test_steuerung_schliesst_vor_dem_laeufer(bauen, monkeypatch):
    dienst = bauen()
    dienst.starten()
    folge = []
    zu, stopp = dienst._steuerung.server_close, dienst._stopp.set
    monkeypatch.setattr(dienst._steuerung, "server_close", lambda: (folge.append("steuerung"), zu()))
    monkeypatch.setattr(dienst._stopp, "set", lambda: (folge.append("stopp"), stopp()))
    dienst.beenden()
    assert folge == ["steuerung", "stopp"]


def test_beenden_ohne_starten_und_zweimal(e, bauen):
    ohne = bauen()
    ohne.beenden()
    ohne.beenden()
    assert not any(lauscht(port) for port in ohne.ports)
    assert not e.daten.exists()
    dienst = bauen()
    dienst.starten()
    dienst.beenden()
    dienst.beenden()
    assert not any(lauscht(port) for port in dienst.ports)


# --- main ---

@pytest.fixture
def signale():
    namen = [nr for name in ("SIGINT", "SIGTERM", "SIGBREAK") if (nr := getattr(signal, name, None))]
    vorher = {nr: signal.getsignal(nr) for nr in namen}
    yield
    for nr, griff in vorher.items():
        signal.signal(nr, griff)


@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM", "SIGBREAK"])
def test_signal_beendet_mit_0(e, signale, monkeypatch, name):
    if not hasattr(signal, name):
        pytest.skip("gibt es hier nicht")
    gestartet = []

    class MitSignal(Dienst):
        def starten(self):
            super().starten()
            gestartet.append(self)
            assert lauscht(self.ports[0])
            signal.raise_signal(getattr(signal, name))

    monkeypatch.setattr(modul, "Dienst", MitSignal)
    monkeypatch.setattr(modul, "lesen", lambda _: e)
    assert main() == 0
    [dienst] = gestartet
    assert not any(lauscht(port) for port in dienst.ports) and not laeufer_faeden()


def test_unbrauchbarer_datenordner(e, signale, monkeypatch, capsys):
    e.daten.write_text("eine Datei, kein Ordner")
    monkeypatch.setattr(modul, "lesen", lambda _: e)
    assert main() == 2
    zeile = capsys.readouterr().err
    assert "ENTWURF_DATEN" in zeile and "Traceback" not in zeile


def als_prozess(tmp_path, **werte) -> subprocess.CompletedProcess:
    """`python -m spaces.entwurf`. Nur fuer Aufrufe, die vor dem Binden beider Ports enden."""
    umgebung = {name: wert for name, wert in os.environ.items()
                if not name.startswith(("ENTWURF_", "OD_", "MARKETING_", "VIBEMIND_"))}
    umgebung |= {"ENTWURF_DATEN": str(tmp_path / "daten"), "PYTHONIOENCODING": "utf-8", **werte}
    return subprocess.run([sys.executable, "-B", "-m", "spaces.entwurf"], cwd=WURZEL, env=umgebung,
                          capture_output=True, encoding="utf-8", timeout=60)


def test_prozess_ohne_schluessel(tmp_path):
    lauf = als_prozess(tmp_path)
    assert (lauf.returncode, lauf.stdout) == (2, "")
    assert "ENTWURF_SCHLUESSEL" in lauf.stderr and len(lauf.stderr.splitlines()) == 1


def test_prozess_mit_belegtem_port(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as eins, socket.create_server(("127.0.0.1", 0)) as zwei:
        ports = [str(s.getsockname()[1]) for s in (eins, zwei)]
        lauf = als_prozess(tmp_path, ENTWURF_SCHLUESSEL=SCHLUESSEL, OD_API_TOKEN=TOKEN,
                           ENTWURF_PORT=ports[0], ENTWURF_AUSLIEFERUNG_PORT=ports[1])
    assert lauf.returncode == 2
    warnung, satz = lauf.stderr.splitlines()
    assert "WARNING" in warnung and "VIBEMIND_BUDGET_MODUL" in warnung
    assert "ENTWURF_PORT" in satz and "ENTWURF_AUSLIEFERUNG_PORT" in satz
    assert SCHLUESSEL not in lauf.stderr and TOKEN not in lauf.stderr
    assert not (tmp_path / "daten").exists()
