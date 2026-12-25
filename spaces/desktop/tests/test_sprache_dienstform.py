"""Form der Anfrage an den Dienst und seiner Antwort; hier geht nichts ins Netz."""

from __future__ import annotations

import pytest

from spaces.desktop.sprache.dienstform import SCHLUESSEL_KOPF, Antwort, FormFehler, anfrage, antwort
from spaces.desktop.tests.dienst_attrappe import formular, nur_dieser_rechner

PCM = bytes(range(256)) * 4 + b"\r\n--\r\n"         # auch Zeilenenden und Striche müssen heil ankommen


@pytest.fixture(autouse=True)
def waechter(monkeypatch):
    yield from nur_dieser_rechner(monkeypatch)


def test_der_schluessel_steht_in_einem_eigenen_kopf():
    assert SCHLUESSEL_KOPF and SCHLUESSEL_KOPF == SCHLUESSEL_KOPF.lower()


def test_die_anfrage_ist_ein_formular_mit_modell_format_und_ton():
    koepfe, koerper = anfrage(PCM, "modell-a")
    assert list(koepfe) == ["Content-Type"] and koepfe["Content-Type"].startswith("multipart/form-data; boundary=")
    felder = formular(koepfe["Content-Type"], koerper)
    assert felder == {"model_id": b"modell-a", "file_format": b"pcm_s16le_16", "tag_audio_events": b"false",
                      "diarize": b"false", "timestamps_granularity": b"word", "file": PCM}
    assert b"language_code" not in koerper and b"keyterms" not in koerper     # der Dienst rät; nichts, was extra kostet


def test_die_grenze_kommt_im_ton_nicht_vor():
    koepfe, koerper = anfrage(PCM, "modell-a")
    grenze = koepfe["Content-Type"].split("boundary=", 1)[1].encode()
    assert grenze not in PCM and koerper.count(b"--" + grenze) == 7


def test_jede_anfrage_hat_eine_neue_grenze():
    assert anfrage(PCM, "modell-a")[0] != anfrage(PCM, "modell-a")[0]


def wort(text, logprob, art="word"):
    return {"text": text, "type": art, "logprob": logprob, "start": 0.0, "end": 0.5}


def test_antwort_mit_woertern():
    daten = {"text": " Öffne den Rechner. ", "language_code": "deu", "language_probability": 0.97,
             "words": [wort("Öffne", -0.1), wort(" ", 0.0, "spacing"), wort("den", -0.3),
                       wort("(Husten)", -5.0, "audio_event"), wort("Rechner.", -0.2)]}
    a = antwort(daten)
    assert (a.text, a.sprache, a.anteil, a.kein_ton) == ("Öffne den Rechner.", "de", 0.97, 0.0)
    assert a.sicherheit == pytest.approx(-0.2)          # nur die Wörter zählen


def test_ohne_woerter_ist_nichts_gesprochen():
    """Wie beim lokalen Erkenner ohne Abschnitte."""
    a = antwort({"text": "", "language_code": "eng", "language_probability": 0.4, "words": []})
    assert (a.text, a.sprache, a.anteil, a.sicherheit, a.kein_ton) == ("", "en", 0.4, -9.0, 1.0)
    a = antwort({"text": "", "words": [wort(" ", 0.0, "spacing"), wort("(Stille)", -0.1, "audio_event")]})
    assert (a.sicherheit, a.kein_ton) == (-9.0, 1.0)


def test_was_fehlen_darf():
    a = antwort({"text": "Hallo", "words": [wort("Hallo", -0.5)]})
    assert (a.text, a.sprache, a.anteil, a.sicherheit, a.kein_ton) == ("Hallo", "", 0.0, -0.5, 0.0)
    assert antwort({"text": "Hallo", "language_code": None, "language_probability": None}).sprache == ""


@pytest.mark.parametrize("geliefert, sprache", [
    ("deu", "de"), ("ger", "de"), ("eng", "en"), ("fra", "fr"), ("fre", "fr"), ("spa", "es"), ("ita", "it"),
    ("por", "pt"), ("nld", "nl"), ("dut", "nl"), ("pol", "pl"), ("tur", "tr"), ("rus", "ru"), ("ukr", "uk"),
    ("ara", "ar"), ("de", "de"), ("EN", "en"), ("Jpn", "jpn"), ("swe", "swe"), (" eng ", "en"),
])
def test_sprachen_werden_zweistellig_wo_bekannt(geliefert, sprache):
    assert antwort({"text": "", "language_code": geliefert}).sprache == sprache


@pytest.mark.parametrize("geliefert", ["", "e", "geheim-und-lang", "de\nGeheim", "d3", "en-US"])
def test_eine_sprache_ausser_der_form_bleibt_unbekannt(geliefert):
    """Sie steht im Log und im Protokoll: Dort soll nichts stehen, was der Dienst frei wählt."""
    assert antwort({"text": "", "language_code": geliefert}).sprache == ""


@pytest.mark.parametrize("daten", [
    None, [], "text", {"words": []}, {"text": 5}, {"text": None},
    {"text": "a", "language_code": 3}, {"text": "a", "language_probability": "hoch"},
    {"text": "a", "language_probability": 1.5}, {"text": "a", "language_probability": -0.1},
    {"text": "a", "language_probability": True}, {"text": "a", "language_probability": float("nan")},
    {"text": "a", "words": {}}, {"text": "a", "words": ["Geheim"]}, {"text": "a", "words": [{"type": 1}]},
    {"text": "a", "words": [{"type": "word", "text": "a"}]},
    {"text": "a", "words": [{"type": "word", "logprob": "Geheim"}]},
    {"text": "a", "words": [{"type": "word", "logprob": True}]},
    {"text": "a", "words": [{"type": "word", "logprob": float("-inf")}]},
], ids=lambda d: repr(d)[:40])
def test_eine_antwort_in_falscher_gestalt_ist_ein_formfehler_ohne_ihren_inhalt(daten):
    with pytest.raises(FormFehler) as fehler:
        antwort(daten)
    assert "Geheim" not in str(fehler.value)


def test_die_darstellung_zeigt_den_satz_nicht():
    a = antwort({"text": "Geheimer Satz", "words": [wort("Geheimer", -0.1)]})
    assert isinstance(a, Antwort) and a.text == "Geheimer Satz"
    assert "Geheim" not in repr(a) + str(a)
