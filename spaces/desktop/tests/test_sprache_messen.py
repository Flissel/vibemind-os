"""Messen von Hand: Aufnahmen aus einem Ordner lokal und über den Dienst erkennen und vergleichen.

Der lokale Erkenner ist eine Attrappe mit festem Text, der Dienst der echte ``DienstErkenner`` gegen die Attrappe auf
127.0.0.1. Der erkannte Text und der Schlüssel dürfen nie in der Ausgabe stehen.
"""

from __future__ import annotations

import re
import wave

import numpy as np
import pytest

from spaces.desktop.sprache import messen
from spaces.desktop.sprache.dienstform import SCHLUESSEL_KOPF
from spaces.desktop.sprache.erkenner import Erkannt, ErkennerFehler
from spaces.desktop.tests.dienst_attrappe import FEHLERTEXT, gestartet, nur_dieser_rechner

SCHLUESSEL = "test-schluessel-" + "q" * 24
LOKAL_TEXT = "Öffne den Editor."         # was die Attrappe des PCs immer erkennt
DIENST_TEXT = "Öffne den Rechner."       # was die Attrappe des Dienstes immer liefert (ANTWORT)


@pytest.fixture(autouse=True)
def waechter(monkeypatch):
    yield from nur_dieser_rechner(monkeypatch)


@pytest.fixture(autouse=True)
def kein_modell(monkeypatch):
    class Verboten:
        def __init__(self, *_, **__):
            pytest.fail("im Test wird kein Whisper-Modell gebaut")

    monkeypatch.setattr(messen, "WhisperErkenner", Verboten)


def wav(pfad, sekunden=0.5):
    """16 Bit PCM, mono, 16 kHz, Stille."""
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * sekunden))


@pytest.fixture
def ordner(tmp_path):
    """Drei Aufnahmen: a erwartet den Satz des PCs, b den des Dienstes, c hat keinen erwarteten Satz."""
    ort = tmp_path / "aufnahmen"
    ort.mkdir()
    for name in ("a", "b", "c"):
        wav(ort / f"{name}.wav")
    (ort / "a.txt").write_text("öffne den editor", encoding="utf-8")
    (ort / "b.txt").write_text("Öffne  den Rechner!", encoding="utf-8")
    return ort


@pytest.fixture
def datei(tmp_path):
    pfad = tmp_path / "schluessel.txt"
    pfad.write_text(SCHLUESSEL, encoding="utf-8")
    return pfad


def umgebung(url, datei):
    return {"VIBEMIND_SPRACHE_DIENST_URL": url, "VIBEMIND_SPRACHE_DIENST_MODELL": "modell-a",
            "VIBEMIND_SPRACHE_DIENST_SCHLUESSEL_FILE": str(datei), "VIBEMIND_SPRACHE_DIENST_FRIST": "2"}


class Lokal:
    def __init__(self, ergebnis=None):
        self.ergebnis = Erkannt(LOKAL_TEXT, "de", -0.2, 0.0, ort="prozessor") if ergebnis is None else ergebnis
        self.toene: list = []

    def erkenne(self, ton):
        self.toene.append(ton)
        if isinstance(self.ergebnis, BaseException):
            raise self.ergebnis
        return self.ergebnis

    def stand(self):
        return "geladen"


def zeilen(aus):
    """Die Zeilen je Satz nach (Name, Art)."""
    gefunden = {}
    for zeile in aus.splitlines():
        teile = zeile.split()
        if len(teile) >= 2 and teile[0].endswith(".wav"):
            gefunden[(teile[0], teile[1])] = zeile
    return gefunden


def spalte(zeile, name):
    teile = zeile.split()
    return teile[teile.index(name) + 1]


def nie_in(text, *verboten):
    for wort in verboten:
        assert wort.casefold() not in text.casefold(), wort


# --- je Satz zwei Zeilen ---------------------------------------------------------------------


def test_je_satz_eine_zeile_lokal_und_eine_ueber_den_dienst(ordner, datei, capfd):
    lokal = Lokal()
    with gestartet() as attrappe:
        assert messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=lokal) == 0
    aus, fehler = capfd.readouterr()
    z = zeilen(aus)
    assert set(z) == {(f"{n}.wav", art) for n in "abc" for art in ("lokal", "dienst")}
    assert [k for k in z] == [("a.wav", "lokal"), ("a.wav", "dienst"), ("b.wav", "lokal"), ("b.wav", "dienst"),
                              ("c.wav", "lokal"), ("c.wav", "dienst")]
    for zeile in z.values():
        assert re.search(r"\b\d+\.\d{2} s$", zeile), zeile
    # der echte Weg: drei Sätze an die Attrappe, mit Schlüssel
    assert len(attrappe.anfragen) == 3
    assert {a.koepfe[SCHLUESSEL_KOPF.lower()] for a in attrappe.anfragen} == {SCHLUESSEL}
    assert len(lokal.toene) == 3 and all(len(t) == 8000 for t in lokal.toene)


def test_treffer_und_befehl_vergleichen_nur_woerter_ohne_gross_und_klein(ordner, datei, capfd):
    with gestartet() as attrappe:
        messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=Lokal())
    z = zeilen(capfd.readouterr().out)
    assert spalte(z["a.wav", "lokal"], "treffer") == "ja"
    assert spalte(z["a.wav", "dienst"], "treffer") == "nein"
    assert spalte(z["b.wav", "lokal"], "treffer") == "nein"
    assert spalte(z["b.wav", "dienst"], "treffer") == "ja"
    assert spalte(z["a.wav", "lokal"], "befehl") == "ja"         # beide öffnen den Editor
    assert spalte(z["a.wav", "dienst"], "befehl") == "nein"
    for art in ("lokal", "dienst"):
        assert spalte(z["c.wav", art], "treffer") == "–"
        assert spalte(z["c.wav", art], "befehl") == "–"
        assert spalte(z["a.wav", art], "unsinn") == "–"


def test_am_ende_je_art_treffer_und_mittlere_dauer(ordner, datei, capfd):
    with gestartet() as attrappe:
        messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=Lokal())
    aus = capfd.readouterr().out
    for art in ("lokal", "dienst"):
        (zeile,) = [z for z in aus.splitlines() if z.startswith(f"{art}:")]
        assert "Treffer 1/2" in zeile and re.search(r"mittlere Dauer \d+\.\d{2} s", zeile), zeile


def test_text_schluessel_und_adresse_stehen_nie_in_der_ausgabe(ordner, datei, capfd):
    with gestartet() as attrappe:
        messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=Lokal())
    aus, fehler = capfd.readouterr()
    nie_in(aus + fehler, SCHLUESSEL, "Editor", "Rechner", "127.0.0.1", f":{attrappe.port}", "modell-a")


@pytest.mark.parametrize("erkannt, grund", [
    (Erkannt("", "de", -9.0, 1.0), "nichts_verstanden"),
    (Erkannt("Vielen Dank.", "de", -0.1, 0.0), "floskel"),
])
def test_der_grund_von_unsinn_steht_in_der_zeile(ordner, capfd, erkannt, grund):
    assert messen.main([str(ordner), "--nur-lokal"], umgebung={}, lokal=Lokal(erkannt)) == 0
    assert spalte(zeilen(capfd.readouterr().out)["a.wav", "lokal"], "unsinn") == grund


# --- Fehler ----------------------------------------------------------------------------------


def test_ein_fehler_des_dienstes_ist_eine_fehler_zeile_und_die_lokale_bleibt(ordner, datei, capfd):
    with gestartet("status", status=500) as attrappe:
        assert messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=Lokal()) == 0
    aus, fehler = capfd.readouterr()
    z = zeilen(aus)
    for name in ("a.wav", "b.wav", "c.wav"):
        assert "fehler: der Dienst antwortet mit 500" in z[name, "dienst"]
        assert re.search(r"\d+\.\d{2} s$", z[name, "dienst"])
        assert "treffer" in z[name, "lokal"] and "fehler" not in z[name, "lokal"]
    assert spalte(z["a.wav", "lokal"], "treffer") == "ja"
    nie_in(aus + fehler, FEHLERTEXT, SCHLUESSEL)
    (zeile,) = [z for z in aus.splitlines() if z.startswith("dienst:")]
    assert "Treffer 0/2" in zeile and "3 Fehler" in zeile


def test_ohne_schluesseldatei_faellt_nichts_zurueck_sondern_zeigt_den_grund(ordner, tmp_path, capfd):
    with gestartet() as attrappe:
        messen.main([str(ordner)], umgebung=umgebung(attrappe.url, tmp_path / "fehlt.txt"), lokal=Lokal())
    assert attrappe.anfragen == []
    assert "fehler: kein Schlüssel für den Dienst" in zeilen(capfd.readouterr().out)["a.wav", "dienst"]


def test_ein_fehler_des_lokalen_erkenners_nennt_nur_die_art(ordner, capfd):
    assert messen.main([str(ordner), "--nur-lokal"], umgebung={}, lokal=Lokal(ValueError("Öffne den Editor"))) == 0
    aus, fehler = capfd.readouterr()
    assert "fehler: unerwarteter Fehler (ValueError)" in zeilen(aus)["a.wav", "lokal"]
    nie_in(aus + fehler, "Editor")


def test_fehlt_das_modell_steht_sein_satz_in_der_zeile(ordner, capfd):
    messen.main([str(ordner), "--nur-lokal"], umgebung={}, lokal=Lokal(ErkennerFehler("Das Modell fehlt.")))
    assert "fehler: Das Modell fehlt." in zeilen(capfd.readouterr().out)["b.wav", "lokal"]


# --- was hinausgeht --------------------------------------------------------------------------


def test_nur_lokal_schickt_nichts_an_den_dienst(ordner, datei, capfd):
    with gestartet() as attrappe:
        assert messen.main([str(ordner), "--nur-lokal"], umgebung=umgebung(attrappe.url, datei),
                           lokal=Lokal()) == 0
    assert len(attrappe.anfragen) == 0
    aus = capfd.readouterr().out
    assert {art for _, art in zeilen(aus)} == {"lokal"} and not any(z.startswith("dienst:") for z in aus.splitlines())


def test_ohne_eingestellten_dienst_wird_nur_lokal_gemessen(ordner, capfd):
    assert messen.main([str(ordner)], umgebung={}, lokal=Lokal()) == 0
    aus, fehler = capfd.readouterr()
    assert {art for _, art in zeilen(aus)} == {"lokal"}
    assert "nicht eingestellt" in aus + fehler


def test_mit_dienst_sagt_ein_satz_dass_die_aufnahmen_den_pc_verlassen(ordner, datei, capfd):
    with gestartet() as attrappe:
        messen.main([str(ordner)], umgebung=umgebung(attrappe.url, datei), lokal=Lokal())
    assert "verlässt" in capfd.readouterr().err


def test_ein_eingesetzter_dienst_ersetzt_den_gebauten(ordner, capfd):
    dienst = Lokal(Erkannt(DIENST_TEXT, "de", -0.1, 0.0, ort="dienst"))
    env = {"VIBEMIND_SPRACHE_DIENST_URL": "http://127.0.0.1:9/v1/x", "VIBEMIND_SPRACHE_DIENST_MODELL": "modell-a"}
    assert messen.main([str(ordner)], umgebung=env, lokal=Lokal(), dienst=dienst) == 0
    assert len(dienst.toene) == 3
    assert spalte(zeilen(capfd.readouterr().out)["b.wav", "dienst"], "treffer") == "ja"


# --- falscher Aufruf -------------------------------------------------------------------------


@pytest.mark.parametrize("anlegen", [
    lambda o: o.mkdir(),
    lambda o: (o.mkdir(), (o / "a.txt").write_text("x", encoding="utf-8")),
    lambda o: None,
    lambda o: o.write_text("kein Ordner", encoding="utf-8"),
], ids=["leer", "ohne_wav", "fehlt", "datei"])
def test_ohne_aufnahmen_ein_satz_und_2(tmp_path, capfd, anlegen):
    ort = tmp_path / "geheimer-ordner"
    anlegen(ort)
    assert messen.main([str(ort)], umgebung={}, lokal=Lokal()) == 2
    aus, fehler = capfd.readouterr()
    assert aus == "" and fehler.count("\n") == 1 and "geheimer" not in fehler


def test_eine_falsche_einstellung_ist_ein_satz_und_2(ordner, capfd):
    env = {"VIBEMIND_SPRACHE_DIENST_URL": "http://geheim.example/v1"}
    assert messen.main([str(ordner)], umgebung=env, lokal=Lokal()) == 2
    aus, fehler = capfd.readouterr()
    assert fehler.startswith("VIBEMIND_SPRACHE_DIENST_URL: ") and fehler.count("\n") == 1
    nie_in(aus + fehler, "geheim.example")


def test_eine_unlesbare_aufnahme_ist_eine_zeile_und_der_rest_laeuft(ordner, capfd):
    (ordner / "b.wav").write_bytes(b"kein Ton")
    assert messen.main([str(ordner), "--nur-lokal"], umgebung={}, lokal=Lokal()) == 0
    aus = capfd.readouterr().out
    assert "fehler:" in [z for z in aus.splitlines() if z.startswith("b.wav")][0]
    assert ("a.wav", "lokal") in zeilen(aus) and ("c.wav", "lokal") in zeilen(aus)
