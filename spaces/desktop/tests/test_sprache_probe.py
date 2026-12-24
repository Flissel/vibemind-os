"""Die Probe von Hand: WAV lesen, Urteil zeigen und nur mit ``--uebergeben`` etwas übergeben.

Erkenner und Gehirn sind Attrappen, die Töne gerechnet.
"""

from __future__ import annotations

import signal
import wave

import numpy as np
import pytest

from spaces.desktop.sprache import probe
from spaces.desktop.sprache.erkenner import Erkannt, ErkennerFehler
from spaces.desktop.sprache.uebergabe import LeitstelleSagtNein, LeitstelleWeg

SATZ = "Öffne den Editor"


def wav(pfad, ton, rate=16000, kanaele=1, breite=2):
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(kanaele)
        w.setsampwidth(breite)
        w.setframerate(rate)
        w.writeframes(ton if isinstance(ton, bytes) else np.round(ton * 32767).astype("<i2").tobytes())
    return str(pfad)


def sinus(hertz, rate, sekunden=0.5):
    return 0.5 * np.sin(2 * np.pi * hertz * np.arange(int(rate * sekunden)) / rate)


@pytest.fixture(autouse=True)
def umgebung(monkeypatch, tmp_path):
    for name in ("PORT", "BRAIN_URL", "MODELL", "MIKROFON", "TASTE", "BEDENKZEIT", "SCHLUESSEL", "SCHLUESSEL_FILE"):
        monkeypatch.delenv(f"VIBEMIND_SPRACHE_{name}", raising=False)
    monkeypatch.setattr(probe, "ABFRAGE_S", 0.0)
    monkeypatch.setattr(probe, "not_aus_setzen", lambda: pytest.fail("Not-Aus"))

    class Verboten:
        def __init__(self, *_, **__):
            pytest.fail("ohne --uebergeben geht nichts hinaus, ohne --wav wird nichts erkannt")

    monkeypatch.setattr(probe, "Klient", Verboten)
    monkeypatch.setattr(probe, "WhisperErkenner", Verboten)


@pytest.fixture
def erkenner(monkeypatch):
    class Erkenner:
        ergebnis: object = Erkannt(SATZ, "de", -0.21, 0.02)
        toene: list = []

        def __init__(self, modell, *, sprache, geraet):
            assert (modell, sprache, geraet) == ("small", "de", "prozessor")

        def erkenne(self, ton):
            self.toene.append(ton)
            if isinstance(self.ergebnis, Exception):
                raise self.ergebnis
            return self.ergebnis

    Erkenner.toene = []
    monkeypatch.setattr(probe, "WhisperErkenner", Erkenner)
    return Erkenner


class Klient:
    def __init__(self, staende=(), auftrag=None, stopp=None):
        self.staende, self.auftrag_fehler = list(staende), auftrag
        self.antwort = {"ok": True, "text": "Angehalten."} if stopp is None else stopp
        self.verlauf: list = []

    def auftrag(self, text):
        self.verlauf.append(("auftrag", text))
        if self.auftrag_fehler is not None:
            raise self.auftrag_fehler
        return {"ok": True, "id": "da-1", "zustand": "wartet", "platz": 1}

    def stand(self, kennung):
        assert kennung == "da-1"
        naechster = self.staende.pop(0) if len(self.staende) > 1 else self.staende[0]
        if callable(naechster):
            naechster = naechster()
        if isinstance(naechster, Exception):
            raise naechster
        return naechster

    def stopp(self):
        self.verlauf.append("stopp")
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return self.antwort


def stand(zustand, bericht=None):
    return {"id": "da-1", "zustand": zustand, "platz": 1, "text": SATZ, "fertig": zustand not in ("wartet", "laeuft"),
            "bericht": bericht}


FERTIG = stand("fertig", "Trockenlauf, nichts ausgeführt: Öffne den Editor.")


@pytest.fixture
def uebergeben(monkeypatch):
    def los(klient, satz=SATZ):
        monkeypatch.setattr(probe, "Klient", lambda url, schluessel: klient)
        handler = signal.getsignal(signal.SIGINT)
        code = probe.main(["--text", satz, "--uebergeben"])
        assert signal.getsignal(signal.SIGINT) is handler
        return code

    return los


# --- WAV ------------------------------------------------------------------------------------


def test_16_khz_mono_bleibt_wie_es_ist(tmp_path):
    ton = sinus(440, 16000)
    gelesen = probe.wav_lesen(wav(tmp_path / "a.wav", ton))
    assert gelesen.dtype == np.float32 and gelesen.shape == ton.shape
    assert np.abs(gelesen - ton).max() < 1e-3


def test_stereo_wird_gemischt(tmp_path):
    links, rechts = np.full(1600, 0.5), np.full(1600, -0.25)
    gelesen = probe.wav_lesen(wav(tmp_path / "a.wav", np.column_stack([links, rechts]).ravel(), kanaele=2))
    assert gelesen.shape == (1600,) and np.allclose(gelesen, 0.125, atol=1e-3)


@pytest.mark.parametrize("rate", [8000, 22050, 44100, 48000])
def test_andere_raten_werden_16_khz_ohne_dass_sich_die_tonhoehe_aendert(tmp_path, rate):
    gelesen = probe.wav_lesen(wav(tmp_path / "a.wav", sinus(440, rate), rate=rate))
    assert gelesen.dtype == np.float32 and len(gelesen) == 8000
    assert np.argmax(np.abs(np.fft.rfft(gelesen))) == 220       # 440 Hz bei einer halben Sekunde
    assert np.abs(gelesen[800:-800]).max() == pytest.approx(0.5, abs=0.02)


def test_was_ueber_8_khz_liegt_wird_nicht_zu_einem_falschen_ton(tmp_path):
    assert np.abs(probe.wav_lesen(wav(tmp_path / "a.wav", sinus(12000, 48000), rate=48000))).max() < 0.01


def test_eine_abgeschnittene_datei_geht_bis_zum_letzten_ganzen_wert(tmp_path):
    pfad = tmp_path / "a.wav"
    wav(pfad, sinus(440, 16000), kanaele=2)
    pfad.write_bytes(pfad.read_bytes()[:-3])
    assert len(probe.wav_lesen(str(pfad))) == 3999


def kein_wav(pfad):
    pfad.write_bytes(b"das ist kein Ton, nur Text")


def kopf(stelle, roh):
    """Eine gültige Datei mit verdorbenen Bytes im Kopf."""
    def anlegen(pfad):
        wav(pfad, sinus(440, 16000))
        daten = bytearray(pfad.read_bytes())
        daten[stelle:stelle + len(roh)] = roh
        pfad.write_bytes(daten)
    return anlegen


def gleitkomma(pfad):       # Formatkennung 3: Python liest nur PCM
    wav(pfad, sinus(440, 16000))
    roh = bytearray(pfad.read_bytes())
    roh[20] = 3
    pfad.write_bytes(roh)


@pytest.mark.parametrize("anlegen, hinweis", [
    (lambda p: None, "nicht lesen"),
    (lambda p: p.mkdir(), "nicht lesen"),
    (lambda p: p.write_bytes(b""), "WAV"),
    (kein_wav, "WAV"),
    (gleitkomma, "WAV"),
    (kopf(16, b"\xff\xff\xff\x7f"), "WAV"),       # Länge des Formatblocks: ``wave`` wirft RuntimeError
    (kopf(24, b"\x01\x00\x00\x00"), "Abtastrate"),   # 1 Hz: Die Umrechnung bräuchte zigtausendmal so viel Speicher
    (kopf(24, b"\xff\xff\xff\xff"), "Abtastrate"),
    (lambda p: wav(p, b"\x80" * 100, breite=1), "8 Bit"),
    (lambda p: wav(p, b"\x00" * 300, breite=3), "24 Bit"),
    (lambda p: wav(p, b""), "keinen Ton"),
    (lambda p: wav(p, b"\x00\x00", rate=48000), "keinen Ton"),
], ids=["fehlt", "ordner", "leer", "text", "gleitkomma", "blocklaenge", "rate_1", "rate_riesig",
        "8bit", "24bit", "ohne_ton", "ein_wert"])
def test_eine_unbrauchbare_datei_ist_ein_satz_und_2(tmp_path, capsys, anlegen, hinweis):
    pfad = tmp_path / "geheimer-ordner.wav"
    anlegen(pfad)
    assert probe.main(["--wav", str(pfad)]) == 2
    aus, fehler = capsys.readouterr()
    assert aus == "" and hinweis in fehler and fehler.count("\n") == 1


# --- Urteil ---------------------------------------------------------------------------------


def test_wav_zeigt_text_sprache_sicherheit_urteil_und_dauer(tmp_path, erkenner, capsys):
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 48000), rate=48000)]) == 0
    aus = capsys.readouterr().out
    for teil in (SATZ, "de", "-0.21", "0.02", "brauchbar", "0.5 s", "Nichts übergeben"):
        assert teil in aus, teil
    assert len(erkenner.toene[0]) == 8000


@pytest.mark.parametrize("erkannt, code", [
    (Erkannt("", "de", -9.0, 1.0), "nichts_verstanden"),
    (Erkannt("Hm ja", "de", -1.0, 0.9), "kein_ton"),
    (Erkannt("Hm ja", "de", -1.5, 0.1), "unsicher"),
    (Erkannt("a" * 501, "de", -0.1, 0.0), "zu_lang"),
    (Erkannt("Vielen Dank fürs Zuschauen.", "de", -0.1, 0.0), "floskel"),
])
def test_was_der_filter_verwirft_ist_1_und_wird_nie_uebergeben(tmp_path, erkenner, capsys, erkannt, code):
    erkenner.ergebnis = erkannt
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 16000)), "--uebergeben"]) == 1
    assert f"verworfen ({code})" in capsys.readouterr().out


def test_genau_500_zeichen_gehen_noch(capsys):
    assert probe.main(["--text", "a" * 500]) == 0
    assert probe.main(["--text", "a" * 501]) == 1
    assert "höchstens 500 Zeichen" in capsys.readouterr().out


def test_ein_fehler_beim_erkennen_ist_ein_satz(tmp_path, erkenner, capsys):
    erkenner.ergebnis = ValueError(SATZ)
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 16000)), "--uebergeben"]) == 1
    fehler = capsys.readouterr().err
    assert "ValueError" in fehler and fehler.count("\n") == 1 and SATZ not in fehler


def test_fehlt_das_modell_steht_der_satz_da(tmp_path, erkenner, capsys):
    erkenner.ergebnis = ErkennerFehler("Das Modell fehlt.")
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 16000))]) == 1
    assert capsys.readouterr().err == "Das Modell fehlt.\n"


def test_ein_undeutliches_stopp_gilt_wie_im_dienst(tmp_path, erkenner, capsys):
    erkenner.ergebnis = Erkannt("Stopp", "de", -1.5, 0.9)
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 16000))]) == 0
    assert "Zuruf (stopp)" in capsys.readouterr().out


def test_text_braucht_keinen_erkenner_und_kein_gehirn(capsys):
    assert probe.main(["--text", f"  {SATZ} "]) == 0
    aus = capsys.readouterr().out
    assert f"Text:       {SATZ}\n" in aus and "brauchbar" in aus and "Sicherheit" not in aus


@pytest.mark.parametrize("satz, was", [("Stopp!", "stopp"), ("Bericht", "bericht")])
def test_ein_zuruf_ist_kein_auftrag(uebergeben, capsys, satz, was):
    klient = Klient()
    assert probe.main(["--text", satz]) == 0
    assert uebergeben(klient, satz) == 1
    assert klient.verlauf == [] and f"Zuruf ({was})" in capsys.readouterr().out


@pytest.mark.parametrize("angaben", [[], ["--uebergeben"], ["--wav", "a.wav", "--text", "b"], ["--quatsch"]])
def test_falscher_aufruf_ist_2(angaben, capsys):
    with pytest.raises(SystemExit) as ende:
        probe.main(angaben)
    assert ende.value.code == 2


def test_eine_falsche_einstellung_ist_ein_satz_und_2(monkeypatch, capsys):
    monkeypatch.setenv("VIBEMIND_SPRACHE_BRAIN_URL", "http://geheim.example")
    assert probe.main(["--text", SATZ]) == 2
    fehler = capsys.readouterr().err
    assert fehler.startswith("VIBEMIND_SPRACHE_BRAIN_URL: ") and "geheim" not in fehler


# --- Übergabe -------------------------------------------------------------------------------


def test_uebergeben_verfolgt_bis_zum_bericht(uebergeben, capsys):
    klient = Klient([stand("wartet"), stand("laeuft"), stand("laeuft"), FERTIG])
    assert uebergeben(klient) == 0
    aus = capsys.readouterr().out
    assert klient.verlauf == [("auftrag", SATZ)]
    assert FERTIG["bericht"] in aus and "Strg+C" in aus and aus.count("Läuft") == 1


def test_steuerzeichen_aus_dem_gehirn_kommen_nicht_auf_die_konsole(uebergeben, capsys):
    """Titel und Ergebnis im Bericht können vom Bildschirm oder aus einem Modell stammen."""
    assert uebergeben(Klient([stand("fertig", "Erledigt:\x1b[2J\x07 a\r\nZweite Zeile\u202e.")])) == 0
    aus = capsys.readouterr().out
    assert "Zweite Zeile" in aus and "\nZweite" in aus
    assert not set("\x1b\x07\r\u202e") & set(aus)


def test_auch_die_antwort_auf_den_stopp_und_der_eigene_satz_sind_gefiltert(capsys):
    class Angehalten:
        def stopp(self):
            return {"ok": True, "text": "Angehalten.\x1b]0;x\x07"}
    assert probe.halte_an(Angehalten()) == 1
    assert probe.main(["--text", "Öffne\x1b[31m den Editor"]) == 0
    aus = capsys.readouterr().out
    assert "Angehalten." in aus and "den Editor" in aus and not set("\x1b\x07") & set(aus)


@pytest.mark.parametrize("zustand", ["abgelehnt", "fehlgeschlagen", "abgebrochen", "abgelaufen"])
def test_was_nicht_fertig_wurde_ist_1(uebergeben, capsys, zustand):
    assert uebergeben(Klient([stand(zustand, "Nicht geschafft: x.")])) == 1
    assert "Nicht geschafft: x." in capsys.readouterr().out


def test_eine_ablehnung_nennt_den_grund(uebergeben, capsys):
    klient = Klient(auftrag=LeitstelleSagtNein("nicht_belegt"))
    assert uebergeben(klient) == 1
    assert "Schlüssel" in capsys.readouterr().err and "stopp" not in klient.verlauf


def test_ist_das_gehirn_aus_wurde_nichts_gestartet(uebergeben, capsys):
    klient = Klient(auftrag=LeitstelleWeg("URLError", ungewiss=False))
    assert uebergeben(klient) == 1
    assert "Nichts gestartet" in capsys.readouterr().err and "stopp" not in klient.verlauf


def test_ist_ungewiss_ob_etwas_laeuft_wird_angehalten(uebergeben, capsys):
    klient = Klient(auftrag=LeitstelleWeg("TimeoutError"))
    assert uebergeben(klient) == 1
    assert klient.verlauf == [("auftrag", SATZ), "stopp"]
    assert "nicht geantwortet" in capsys.readouterr().err


def test_ein_vergessener_auftrag_ist_1(uebergeben, capsys):
    assert uebergeben(Klient([stand("laeuft"), None])) == 1
    assert "kennt den Auftrag nicht mehr" in capsys.readouterr().err


def test_ein_aussetzer_beim_nachfragen_macht_nichts(uebergeben):
    assert uebergeben(Klient([LeitstelleWeg("x"), stand("laeuft"), LeitstelleSagtNein("http_500"), FERTIG])) == 0


def test_antwortet_das_gehirn_auf_dauer_nicht_wird_angehalten(uebergeben, monkeypatch, capsys):
    monkeypatch.setattr(probe, "GEHIRN_WEG_S", 0.02)
    klient = Klient([stand("laeuft"), LeitstelleWeg("x")])
    assert uebergeben(klient) == 1
    assert klient.verlauf[-1] == "stopp" and "antwortet nicht" in capsys.readouterr().err


def test_strg_c_laesst_die_leitstelle_anhalten(uebergeben, capsys):
    def druecken():
        signal.raise_signal(signal.SIGINT)
        return stand("laeuft")

    klient = Klient([stand("laeuft"), druecken])
    assert uebergeben(klient) == 1
    assert klient.verlauf == [("auftrag", SATZ), "stopp"]
    assert "Angehalten." in capsys.readouterr().out


@pytest.mark.parametrize("antwort", [LeitstelleWeg("x"), {"ok": False, "text": "Hat nicht geklappt."}, {}])
@pytest.mark.parametrize("gesetzt", [True, False])
def test_ohne_bestaetigten_stopp_kommt_der_not_aus(uebergeben, monkeypatch, capsys, antwort, gesetzt):
    gerufen = []
    monkeypatch.setattr(probe, "not_aus_setzen", lambda: gerufen.append(1) or gesetzt)
    assert uebergeben(Klient(auftrag=LeitstelleWeg("x"), stopp=antwort)) == 1
    fehler = capsys.readouterr().err
    assert gerufen == [1] and ("STOP" in fehler if gesetzt else "selbst eingreifen" in fehler)


def test_reagiert_das_fremde_programm_nicht_verspricht_die_probe_keinen_halt(uebergeben, monkeypatch, capsys):
    monkeypatch.setattr(probe, "not_aus_setzen", lambda: True)
    haengt = {"ok": False, "text": "x", "grund": "reagiert_nicht"}
    assert uebergeben(Klient(auftrag=LeitstelleWeg("x"), stopp=haengt)) == 1
    fehler = capsys.readouterr().err
    assert "fremde Programm reagiert nicht. Bitte selbst eingreifen." in fehler and "kein Schritt" not in fehler


def test_strg_c_vor_der_uebergabe_ist_kein_absturz(tmp_path, erkenner, capsys):
    def erkenne(self, ton):
        raise KeyboardInterrupt

    erkenner.erkenne = erkenne
    assert probe.main(["--wav", wav(tmp_path / "a.wav", sinus(440, 16000)), "--uebergeben"]) == 1
    assert "nichts übergeben" in capsys.readouterr().err
