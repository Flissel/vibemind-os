"""Erkennen über einen Dienst, mit Rückfall auf den PC. Jeder Test spricht nur mit der Attrappe auf 127.0.0.1."""

from __future__ import annotations

import logging
import socket
import time

import numpy as np
import pytest

from spaces.desktop.sprache.dienstform import SCHLUESSEL_KOPF
from spaces.desktop.sprache.erkenner import Erkannt, unsinn
from spaces.desktop.sprache.erkenner_dienst import DienstErkenner, DienstNicht, MitRueckfall
from spaces.desktop.tests.dienst_attrappe import FEHLERTEXT, PFAD, ZIEL, formular, freier_port, gestartet, \
    nur_dieser_rechner

SCHLUESSEL = "test-schluessel-" + "s" * 24
KENNWORT = "Kirschbaum"             # der Satz des PCs; er darf nie im Log stehen
TON = np.array([0.0, 0.25, -0.25, 1.0, -1.0, 2.0, -2.0], dtype=np.float32)
PCM = [0, 8192, -8192, 32767, -32767, 32767, -32767]       # gerundet, und was über 1 hinausgeht, ist abgeschnitten


@pytest.fixture(autouse=True)
def waechter(monkeypatch):
    yield from nur_dieser_rechner(monkeypatch)


@pytest.fixture
def datei(tmp_path):
    pfad = tmp_path / "schluessel"
    pfad.write_text(SCHLUESSEL + "\r\n", encoding="utf-8")
    return pfad


class Lokal:
    """Steht für den Erkenner auf dem PC; kein Modell."""

    def __init__(self) -> None:
        self.gerufen: list[np.ndarray] = []

    def erkenne(self, ton):
        self.gerufen.append(ton)
        return Erkannt(f"Öffne {KENNWORT}", "de", -0.2, 0.0, ort="prozessor")

    def stand(self) -> str:
        return "geladen"


def warnungen(caplog) -> list[str]:
    return [s.getMessage() for s in caplog.records if s.levelno >= logging.WARNING]


# --- der Weg zum Dienst ------------------------------------------------------------------------

def test_der_satz_geht_mit_schluessel_modell_und_format_an_den_dienst(datei):
    with gestartet() as attrappe:
        erkannt = DienstErkenner(attrappe.url, "modell-a", datei, 2.0).erkenne(TON)
    (anfrage,) = attrappe.anfragen
    assert (anfrage.methode, anfrage.pfad, anfrage.koepfe[SCHLUESSEL_KOPF]) == ("POST", PFAD, SCHLUESSEL)
    felder = formular(anfrage.koepfe["content-type"], anfrage.koerper)
    assert (felder["model_id"], felder["file_format"]) == (b"modell-a", b"pcm_s16le_16")
    assert np.frombuffer(felder["file"], dtype="<i2").tolist() == PCM
    assert (erkannt.text, erkannt.sprache, erkannt.geraten, erkannt.anteil, erkannt.kein_ton, erkannt.durchgaenge,
            erkannt.ort) == ("Öffne den Rechner.", "de", "de", 0.98, 0.0, 1, "dienst")
    assert erkannt.sicherheit == pytest.approx(-0.2)


def test_die_dauer_misst_die_eigene_uhr(datei):
    zeiten = iter([100.0, 100.75])
    with gestartet() as attrappe:
        erkannt = DienstErkenner(attrappe.url, "modell-a", datei, 2.0, uhr=lambda: next(zeiten)).erkenne(TON)
    assert erkannt.dauer_s == 0.75


def test_im_log_stehen_messwerte_und_nie_der_satz(datei, caplog):
    caplog.set_level(logging.DEBUG)
    with gestartet() as attrappe:
        DienstErkenner(attrappe.url, "modell-a", datei, 2.0).erkenne(TON)
    (zeile,) = [s.getMessage() for s in caplog.records]
    assert zeile.startswith("Erkannt: ton=0.0s sprache=de sicherheit=-0.20 ") and "ort=dienst dauer=" in zeile
    assert "Rechner" not in caplog.text and "Öffne" not in caplog.text


def test_der_schluessel_wird_je_satz_gelesen(tmp_path):
    """Ein neuer Schlüssel wirkt ohne Neustart; eine Marke vorn und Leerraum am Rand fallen weg."""
    datei = tmp_path / "schluessel"
    with gestartet() as attrappe:
        erkenner = DienstErkenner(attrappe.url, "modell-a", datei, 2.0)
        assert (erkenner.stand(), erkenner.schluessel_da()) == ("kein schluessel", False)
        with pytest.raises(DienstNicht):
            erkenner.erkenne(TON)
        datei.write_bytes(b"\xef\xbb\xbf " + SCHLUESSEL.encode() + b" \r\n")
        assert (erkenner.stand(), erkenner.schluessel_da()) == ("bereit", True)
        erkenner.erkenne(TON)
    assert [a.koepfe[SCHLUESSEL_KOPF] for a in attrappe.anfragen] == [SCHLUESSEL]


@pytest.mark.parametrize("inhalt", [None, b"", b"  \r\n", b"\xef\xbb\xbf", b"test schluessel", b"test\tschluessel",
                                    b"test\x00schluessel", b"\xff\xfe", "schlüssel".encode(), "ordner"],
                         ids=["fehlt", "leer", "leerraum", "nur_marke", "leerzeichen", "tab", "null", "kaputt",
                              "umlaut", "ordner"])
def test_ohne_brauchbaren_schluessel_geht_nichts_hinaus(tmp_path, inhalt):
    datei = tmp_path / "schluessel"
    if inhalt == "ordner":
        datei.mkdir()
    elif inhalt is not None:
        datei.write_bytes(inhalt)
    with gestartet() as attrappe:
        erkenner = DienstErkenner(attrappe.url, "modell-a", datei, 2.0)
        with pytest.raises(DienstNicht) as fehler:
            erkenner.erkenne(TON)
        assert erkenner.stand() == "kein schluessel"
    assert fehler.value.grund == str(fehler.value) == "kein Schlüssel für den Dienst"
    assert attrappe.anfragen == []


def test_ohne_schluesseldatei_in_den_einstellungen_auch_nicht():
    with gestartet() as attrappe:
        with pytest.raises(DienstNicht, match="kein Schlüssel für den Dienst"):
            DienstErkenner(attrappe.url, "modell-a", None, 2.0).erkenne(TON)
    assert attrappe.anfragen == []


# --- Rückfall ------------------------------------------------------------------------------

FAELLE = {
    "kein_schluessel": ("ok", {}, "kein Schlüssel für den Dienst"),
    "netz": ("netz", {}, "der Dienst ist nicht erreichbar (ConnectionRefusedError)"),
    "frist": ("langsam", {}, "keine Antwort in 0.3 s"),
    "status_401": ("status", {"status": 401}, "der Dienst antwortet mit 401"),
    "status_500": ("status", {"status": 500}, "der Dienst antwortet mit 500"),
    "kaputt": ("kaputt", {}, "die Antwort des Dienstes ist nicht lesbar"),
    "falsche_gestalt": ("ok", {"antwort": {"words": []}}, "die Antwort des Dienstes ist nicht lesbar"),
    "zu_gross": ("gross", {}, "die Antwort des Dienstes ist zu lang"),
    "umleitung": ("umleitung", {}, "der Dienst leitet um"),
}


def erkenner_fuer(fall, attrappe, datei) -> DienstErkenner:
    modus, _, _ = FAELLE[fall]
    url = f"http://127.0.0.1:{freier_port()}{PFAD}" if modus == "netz" else attrappe.url
    # Windows meldet einen Port ohne Lauscher erst nach rund 2 s: Nur die Frist soll hier eine kurze Frist sein.
    frist = 0.3 if fall == "frist" else 5.0
    return DienstErkenner(url, "modell-a", None if fall == "kein_schluessel" else datei, frist)


@pytest.mark.parametrize("fall", FAELLE)
def test_rueckfall_erkennt_am_pc_mit_genau_einer_warnung_die_den_grund_nennt(fall, datei, caplog, capfd):
    modus, angaben, grund = FAELLE[fall]
    caplog.set_level(logging.DEBUG)
    lokal = Lokal()
    with gestartet("ok" if modus == "netz" else modus, **angaben) as attrappe:
        erkenner = MitRueckfall(erkenner_fuer(fall, attrappe, datei), lokal)
        beginn = time.monotonic()
        erkannt = erkenner.erkenne(TON)
        dauer = time.monotonic() - beginn
    assert erkannt.text == f"Öffne {KENNWORT}" and erkannt.ort == "prozessor"
    assert len(lokal.gerufen) == 1 and lokal.gerufen[0] is TON
    assert warnungen(caplog) == [f"Der PC erkennt diesen Satz selbst: {grund}."]
    if fall == "frist":
        assert dauer < 1.0                                  # die Frist gilt streng, auch wenn der Dienst schweigt
    aus = capfd.readouterr()
    for geheim in (SCHLUESSEL, KENNWORT, FEHLERTEXT, "Rechner"):
        assert geheim not in caplog.text + aus.out + aus.err


@pytest.mark.parametrize("fall", FAELLE)
def test_der_grund_nennt_weder_schluessel_noch_adresse_noch_fehlertext(fall, datei):
    modus, angaben, grund = FAELLE[fall]
    with gestartet("ok" if modus == "netz" else modus, **angaben) as attrappe:
        with pytest.raises(DienstNicht) as fehler:
            erkenner_fuer(fall, attrappe, datei).erkenne(TON)
    assert fehler.value.grund == str(fehler.value) == grund
    kette = fehler.value.__cause__, None if fehler.value.__suppress_context__ else fehler.value.__context__
    assert kette == (None, None)            # auch nicht in einer Kette angehängter Ausnahmen
    for geheim in (SCHLUESSEL, "127.0.0.1", FEHLERTEXT, str(datei)):
        assert geheim not in repr(fehler.value)


def test_eine_umleitung_wird_nicht_verfolgt(datei):
    """Sie trüge Schlüssel und Ton anderswohin."""
    with gestartet("umleitung") as attrappe:
        with pytest.raises(DienstNicht, match="der Dienst leitet um"):
            DienstErkenner(attrappe.url, "modell-a", datei, 2.0).erkenne(TON)
    assert attrappe.umgeleitet == 0 and [a.pfad for a in attrappe.anfragen] == [PFAD]
    assert ZIEL != PFAD


def test_kein_vermittler_aus_der_umgebung(datei, monkeypatch):
    """Sonst ginge der Schlüssel über einen Rechner, den eine Umgebungsvariable bestimmt."""
    with gestartet() as vermittler, gestartet() as attrappe:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, f"http://127.0.0.1:{vermittler.port}")
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
        DienstErkenner(attrappe.url, "modell-a", datei, 2.0).erkenne(TON)
    assert vermittler.anfragen == [] and len(attrappe.anfragen) == 1


def test_mit_dienst_fragt_der_rueckfall_den_pc_nicht(datei, caplog):
    lokal = Lokal()
    with gestartet() as attrappe:
        erkannt = MitRueckfall(DienstErkenner(attrappe.url, "modell-a", datei, 2.0), lokal).erkenne(TON)
    assert (erkannt.text, erkannt.ort, lokal.gerufen, warnungen(caplog)) == ("Öffne den Rechner.", "dienst", [], [])


def test_je_satz_ein_rueckfall_und_eine_warnung(datei, caplog):
    lokal = Lokal()
    with gestartet("status", status=500) as attrappe:
        erkenner = MitRueckfall(DienstErkenner(attrappe.url, "modell-a", datei, 2.0), lokal)
        for _ in range(3):
            erkenner.erkenne(TON)
    assert len(lokal.gerufen) == len(attrappe.anfragen) == 3
    assert warnungen(caplog) == ["Der PC erkennt diesen Satz selbst: der Dienst antwortet mit 500."] * 3


class Kaputt:
    def erkenne(self, ton):
        raise RuntimeError(f"Geheim {SCHLUESSEL}")

    def stand(self) -> str:
        return "bereit"


def test_auch_ein_unerwarteter_fehler_des_dienstes_faellt_zurueck_und_nennt_nur_seine_art(caplog):
    lokal = Lokal()
    erkannt = MitRueckfall(Kaputt(), lokal).erkenne(TON)
    assert erkannt.ort == "prozessor"
    assert warnungen(caplog) == ["Der PC erkennt diesen Satz selbst: unerwarteter Fehler (RuntimeError)."]
    assert "Geheim" not in caplog.text and SCHLUESSEL not in caplog.text


def test_der_rueckfall_meldet_den_stand_des_pcs_und_kennt_beide():
    dienst, lokal = Kaputt(), Lokal()
    erkenner = MitRueckfall(dienst, lokal)
    assert (erkenner.stand(), erkenner.dienst, erkenner.lokal) == ("geladen", dienst, lokal)


def test_scheitert_auch_der_pc_kommt_sein_fehler(caplog):
    class AuchKaputt(Lokal):
        def erkenne(self, ton):
            raise ValueError("pc")

    with pytest.raises(ValueError, match="pc"):
        MitRueckfall(Kaputt(), AuchKaputt()).erkenne(TON)
    assert len(warnungen(caplog)) == 1


def test_der_schluessel_steht_in_keiner_darstellung(datei, capfd, caplog):
    caplog.set_level(logging.DEBUG)
    with gestartet() as attrappe:
        erkenner = DienstErkenner(attrappe.url, "modell-a", datei, 2.0)
        erkannt = MitRueckfall(erkenner, Lokal()).erkenne(TON)
    aus = capfd.readouterr()
    assert SCHLUESSEL not in repr(erkenner) + repr(erkannt) + caplog.text + aus.out + aus.err


# --- Filter wie beim PC ----------------------------------------------------------------------

@pytest.mark.parametrize("text, logprob, urteil", [
    ("", None, "nichts_verstanden"), ("Vielen Dank.", -0.1, "floskel"), ("Thank you.", -0.1, "floskel"),
    ("Öffne den Rechner.", -0.2, None)])
def test_unsinn_urteilt_ueber_den_dienst_wie_ueber_den_pc(datei, text, logprob, urteil):
    woerter = [] if logprob is None else [{"text": w, "type": "word", "logprob": logprob} for w in text.split()]
    with gestartet(antwort={"text": text, "language_code": "deu", "language_probability": 0.9, "words": woerter}) as a:
        erkannt = DienstErkenner(a.url, "modell-a", datei, 2.0).erkenne(TON)
    assert unsinn(erkannt) == urteil
    lokal = Erkannt(text, "de", -9.0 if logprob is None else logprob, 1.0 if logprob is None else 0.0)
    assert unsinn(lokal) == urteil


# --- der Wächter selbst ----------------------------------------------------------------------

def test_der_waechter_laesst_eine_verbindung_nach_draussen_scheitern():
    with pytest.MonkeyPatch.context() as mp:
        waechter = nur_dieser_rechner(mp)
        next(waechter)
        with socket.socket() as s, pytest.raises(AssertionError):
            s.connect(("192.0.2.1", 9))         # Dokumentationsnetz; käme ohnehin nicht an
        with pytest.raises(AssertionError):
            socket.create_connection(("192.0.2.1", 9), timeout=0.1)
        with pytest.raises(AssertionError, match="2 Verbindung"):
            next(waechter)
