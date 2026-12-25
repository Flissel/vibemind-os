"""Erkenner des Sprachdienstes gegen eine Modell-Attrappe; kein Test lädt ein echtes Modell."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from spaces.desktop.sprache.erkenner import FAEDEN, Erkannt, ErkennerFehler, WhisperErkenner, unsinn

WURZEL = Path(__file__).resolve().parents[3]
TON = np.zeros(16000, dtype=np.float32)


def abschnitt(text, start=0.0, end=1.0, avg_logprob=-0.2, no_speech_prob=0.1):
    return SimpleNamespace(text=text, start=start, end=end, avg_logprob=avg_logprob, no_speech_prob=no_speech_prob)


class Modell:
    """Steht für faster_whisper.WhisperModel und merkt sich, womit es gerufen wurde."""

    def __init__(self, *abschnitte, sprache="de", anteil=0.99, erzwungen=()):
        """``erzwungen``: was herauskommt, wenn die Sprache vorgegeben ist."""
        self.abschnitte, self.sprache, self.anteil, self.erzwungen = abschnitte, sprache, anteil, erzwungen
        self.gelesen = 0            # so oft wurde wirklich erkannt; vorher steht nur die Sprache fest
        self.geladen: list[tuple] = []
        self.gerufen: list[tuple] = []

    def fabrik(self, *args, **angaben):
        self.geladen.append((args, angaben))
        return self

    def transcribe(self, ton, **angaben):
        self.gerufen.append((ton, angaben))
        if angaben["language"] is not None:
            return self._lies(self.erzwungen), SimpleNamespace(language=angaben["language"], language_probability=1)
        return self._lies(self.abschnitte), SimpleNamespace(language=self.sprache, language_probability=self.anteil)

    def _lies(self, abschnitte):
        self.gelesen += 1
        yield from abschnitte


def test_laedt_erst_beim_ersten_gebrauch_und_nur_vom_eigenen_rechner():
    modell = Modell(abschnitt(" Hallo"))
    erkenner = WhisperErkenner("small", fabrik=modell.fabrik)
    assert modell.geladen == [] and erkenner.stand() == "nicht geladen"
    erkenner.erkenne(TON)
    erkenner.erkenne(TON)
    assert erkenner.stand() == "geladen"
    assert modell.geladen == [(("small",), {"device": "cpu", "compute_type": "int8", "local_files_only": True, "cpu_threads": FAEDEN})]
    assert modell.geladen[0][1]["local_files_only"] is True


def test_ohne_bevorzugte_sprache_wird_keine_vorgegeben():
    modell = Modell(abschnitt(" Hallo"))
    WhisperErkenner("small", fabrik=modell.fabrik).erkenne(TON)
    (ton, angaben), = modell.gerufen
    assert ton is TON
    assert angaben == {"language": None, "vad_filter": True, "condition_on_previous_text": False}


@pytest.mark.parametrize("sprache, teile, satz", [
    ("de", (" Öffne den", " Rechner."), "Öffne den Rechner."),
    ("en", (" Open the", " calculator."), "Open the calculator."),
])
def test_deutsch_und_englisch_kommen_mit_ihrer_sprache_an(sprache, teile, satz):
    modell = Modell(*(abschnitt(t) for t in teile), sprache=sprache)
    erkannt = WhisperErkenner("small", fabrik=modell.fabrik).erkenne(TON)
    assert (erkannt.text, erkannt.sprache) == (satz, sprache)


@pytest.mark.parametrize("sprache, anteil", [("fr", 0.51), ("en", 0.49), ("en", 0.79)])
def test_unklar_geratene_sprache_weicht_der_bevorzugten(sprache, anteil):
    """Gemessen an kurzen Sätzen: Falsch geraten lag der Anteil bei höchstens 0,55, echtes Englisch bei 0,98."""
    modell = Modell(abschnitt(" Offniverd."), sprache=sprache, anteil=anteil, erzwungen=(abschnitt(" Öffne Word."),))
    erkannt = WhisperErkenner("small", sprache="de", fabrik=modell.fabrik).erkenne(TON)
    assert (erkannt.text, erkannt.sprache) == ("Öffne Word.", "de")
    assert [angaben["language"] for _, angaben in modell.gerufen] == [None, "de"]
    assert modell.gerufen[1][1]["vad_filter"] is True
    assert modell.gelesen == 1                      # der falsch geratene Satz wird gar nicht erst erkannt


@pytest.mark.parametrize("sprache, anteil", [("en", 0.8), ("en", 0.99), ("tr", 0.95), ("de", 0.3)])
def test_klar_erkannte_und_die_bevorzugte_sprache_bleiben(sprache, anteil):
    modell = Modell(abschnitt(" Open Word."), sprache=sprache, anteil=anteil)
    erkannt = WhisperErkenner("small", sprache="de", fabrik=modell.fabrik).erkenne(TON)
    assert (erkannt.text, erkannt.sprache, len(modell.gerufen)) == ("Open Word.", sprache, 1)


@pytest.mark.parametrize("anteil, durchgaenge", [(0.99, 1), (0.4, 2)], ids=["klar", "unklar"])
def test_der_hinweis_geht_an_beide_durchgaenge(anteil, durchgaenge):
    modell = Modell(abschnitt(" Open Word."), sprache="en", anteil=anteil, erzwungen=(abschnitt(" Öffne Word."),))
    WhisperErkenner("small", sprache="de", hinweis="Word, Excel", fabrik=modell.fabrik).erkenne(TON)
    assert [angaben["hotwords"] for _, angaben in modell.gerufen] == ["Word, Excel"] * durchgaenge


def test_leer_bleibt_leer_auch_mit_bevorzugter_sprache():
    erkannt = WhisperErkenner("small", sprache="de", fabrik=Modell(sprache="en", anteil=0.3).fabrik).erkenne(TON)
    assert (erkannt.text, erkannt.kein_ton, unsinn(erkannt)) == ("", 1.0, "nichts_verstanden")


def test_im_log_stehen_messwerte_und_nie_der_satz(caplog):
    caplog.set_level(logging.INFO)
    modell = Modell(abschnitt(" Geheimer Satz", avg_logprob=-0.5, no_speech_prob=0.25), sprache="en", anteil=0.4,
                    erzwungen=(abschnitt(" Geheimer Satz", avg_logprob=-0.5, no_speech_prob=0.25),))
    WhisperErkenner("small", sprache="de", fabrik=modell.fabrik).erkenne(TON)
    assert "geraten=en 0.40" in caplog.text and "sprache=de" in caplog.text
    assert "sicherheit=-0.50" in caplog.text and "kein_ton=0.25" in caplog.text and "ton=1.0s" in caplog.text
    assert "Geheim" not in caplog.text


class Uhr:
    """Steht, bis das Modell rechnet."""

    def __init__(self) -> None:
        self.jetzt = 1000.0

    def __call__(self) -> float:
        return self.jetzt


class LangsamesModell(Modell):
    """Laden kostet 100 s, Sprache raten 2 s, Erkennen 3 s."""

    def __init__(self, uhr, *abschnitte, **angaben):
        super().__init__(*abschnitte, **angaben)
        self.uhr = uhr

    def fabrik(self, *args, **angaben):
        self.uhr.jetzt += 100
        return super().fabrik(*args, **angaben)

    def transcribe(self, ton, **angaben):
        self.uhr.jetzt += 2
        return super().transcribe(ton, **angaben)

    def _lies(self, abschnitte):
        self.uhr.jetzt += 3
        yield from super()._lies(abschnitte)


@pytest.mark.parametrize("anteil, durchgaenge, dauer", [(0.99, 1, 5.0), (0.4, 2, 7.0)], ids=["klar", "unklar"])
def test_das_erkannte_nennt_vermutung_durchgaenge_und_dauer_ohne_das_laden(anteil, durchgaenge, dauer):
    uhr = Uhr()
    modell = LangsamesModell(uhr, abschnitt(" Open"), sprache="en", anteil=anteil, erzwungen=(abschnitt(" Offen"),))
    erkenner = WhisperErkenner("small", sprache="de", fabrik=modell.fabrik, uhr=uhr)
    for _ in range(2):                  # beim ersten Mal lädt es das Modell
        erkannt = erkenner.erkenne(TON)
        assert (erkannt.durchgaenge, erkannt.geraten, erkannt.anteil) == (durchgaenge, "en", anteil)
        assert erkannt.dauer_s == dauer


def test_ohne_messung_gelten_die_vorgaben():
    erkannt = Erkannt("Hallo", "de", -0.2, 0.0)
    assert (erkannt.geraten, erkannt.anteil, erkannt.dauer_s, erkannt.durchgaenge, erkannt.ort) == ("", 0.0, 0.0, 1, "")


class KartenModell(Modell):
    """Ein Modell, das auch auf die Karte kann; das Holen und Parken dort zählt hier nicht."""

    def __init__(self, *abschnitte, **angaben):
        super().__init__(*abschnitte, **angaben)
        self.model, self.model_is_loaded = self, True

    def load_model(self):
        self.model_is_loaded = True

    def unload_model(self, *, to_cpu):
        self.model_is_loaded = False


@pytest.mark.parametrize("geraet, frei, ort", [("prozessor", 9000, "prozessor"), ("automatisch", 9000, "karte"),
                                               ("automatisch", 0, "prozessor")])
def test_das_erkannte_nennt_den_ort_an_dem_es_erkannt_wurde(geraet, frei, ort):
    """So zeigt das Protokoll je Satz, ob die Aufnahme den PC verlassen hat."""
    modell = KartenModell(abschnitt(" Hallo"))
    erkannt = WhisperErkenner("small", geraet=geraet, fabrik=modell.fabrik, frei=lambda: frei).erkenne(TON)
    assert (erkannt.text, erkannt.ort) == ("Hallo", ort)


def test_sicherheit_wiegt_nach_dauer_und_kein_ton_ist_das_hoechste():
    modell = Modell(abschnitt(" a", 0.0, 3.0, avg_logprob=-0.2, no_speech_prob=0.7),
                    abschnitt(" b", 3.0, 4.0, avg_logprob=-1.0, no_speech_prob=0.1))
    erkannt = WhisperErkenner("small", fabrik=modell.fabrik).erkenne(TON)
    assert erkannt.sicherheit == pytest.approx(-0.4)
    assert erkannt.kein_ton == 0.7


def test_abschnitte_ohne_dauer_teilen_nicht_durch_null():
    modell = Modell(abschnitt(" a", 1.0, 1.0, avg_logprob=-0.2), abschnitt(" b", 1.0, 1.0, avg_logprob=-0.6))
    assert WhisperErkenner("small", fabrik=modell.fabrik).erkenne(TON).sicherheit == pytest.approx(-0.4)


def test_ohne_abschnitte_ist_nichts_erkannt():
    erkannt = WhisperErkenner("small", fabrik=Modell(sprache="en").fabrik).erkenne(TON)
    assert (erkannt.text, erkannt.sprache, erkannt.sicherheit, erkannt.kein_ton) == ("", "en", -9.0, 1.0)
    assert unsinn(erkannt) == "nichts_verstanden"


def test_zwei_faeden_laden_nur_einmal():
    modell = Modell(abschnitt(" Hallo"))
    start = threading.Barrier(2)

    def langsam(*args, **angaben):
        time.sleep(0.2)               # lange genug, dass der zweite Faden ohne Sperre auch lädt
        return modell.fabrik(*args, **angaben)

    erkenner = WhisperErkenner("small", fabrik=langsam)
    texte = []

    def lauf():
        start.wait(5)
        texte.append(erkenner.erkenne(TON).text)

    faeden = [threading.Thread(target=lauf) for _ in range(2)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(10)
    assert texte == ["Hallo", "Hallo"]
    assert len(modell.geladen) == 1


def test_stand_antwortet_auch_waehrend_des_ladens():
    laedt, weiter = threading.Event(), threading.Event()
    modell = Modell()

    def haengt(*args, **angaben):
        laedt.set()
        weiter.wait(10)
        return modell

    erkenner = WhisperErkenner("small", fabrik=haengt)
    faden = threading.Thread(target=erkenner.erkenne, args=(TON,))
    faden.start()
    assert laedt.wait(5)
    staende = []
    frage = threading.Thread(target=lambda: staende.append(erkenner.stand()), daemon=True)
    frage.start()
    frage.join(2)
    weiter.set()
    faden.join(10)
    assert staende == ["nicht geladen"]


@pytest.mark.parametrize("ursache", [ImportError("faster_whisper"), FileNotFoundError("model.bin"),
                                     RuntimeError("kaputt"), ValueError("unbekannt")])
def test_fehlt_modell_oder_paket_sagt_der_fehler_dass_nichts_nachgeladen_wird(ursache):
    def fehlt(*args, **angaben):
        raise ursache

    erkenner = WhisperErkenner("small", fabrik=fehlt)
    with pytest.raises(ErkennerFehler, match="nichts nachgeladen"):
        erkenner.erkenne(TON)
    assert erkenner.stand() == "fehlt"


def test_der_fehler_nennt_einen_bekannten_namen_aber_keinen_ordner(tmp_path):
    def fehlt(*args, **angaben):
        raise FileNotFoundError("model.bin")

    with pytest.raises(ErkennerFehler, match="„small“"):
        WhisperErkenner("small", fabrik=fehlt).erkenne(TON)
    with pytest.raises(ErkennerFehler, match="Der angegebene Modell-Ordner") as fehler:
        WhisperErkenner(str(tmp_path), fabrik=fehlt).erkenne(TON)
    assert str(tmp_path) not in str(fehler.value) and tmp_path.name not in str(fehler.value)


def test_nach_einem_fehlschlag_geht_ein_neuer_versuch():
    modell = Modell(abschnitt(" Hallo"))
    versuche = []

    def erst_nicht(*args, **angaben):
        versuche.append(1)
        if len(versuche) == 1:
            raise FileNotFoundError("model.bin")
        return modell

    erkenner = WhisperErkenner("small", fabrik=erst_nicht)
    with pytest.raises(ErkennerFehler):
        erkenner.erkenne(TON)
    assert erkenner.erkenne(TON).text == "Hallo"
    assert erkenner.stand() == "geladen"


def test_der_erkannte_satz_steht_in_keinem_log(caplog):
    with caplog.at_level(logging.DEBUG):
        WhisperErkenner("small", fabrik=Modell(abschnitt(" Geheimer Satz")).fabrik).erkenne(TON)
    assert "Geheimer" not in caplog.text


def test_die_darstellung_zeigt_den_satz_nicht():
    """Sonst stünde er in jedem Log und jeder Fehlermeldung, die ein Erkannt ausgibt."""
    erkannt = satz("Geheimer Satz")
    assert erkannt.text == "Geheimer Satz"
    assert "Geheimer" not in repr(erkannt) and "Geheimer" not in str(erkannt)


# --- eigene Fabrik: das Paket ist eine Attrappe in sys.modules ---

@pytest.fixture
def paket(monkeypatch, tmp_path):
    """faster_whisper als Attrappe; `ordner` ist der örtliche Zwischenspeicher des Modells."""
    modell = Modell(abschnitt(" Hallo"))
    gesucht = []

    def download_model(name, **angaben):
        gesucht.append((name, angaben))
        return str(tmp_path)

    attrappe = types.ModuleType("faster_whisper")
    attrappe.WhisperModel = modell.fabrik
    attrappe.download_model = download_model
    monkeypatch.setitem(sys.modules, "faster_whisper", attrappe)
    return SimpleNamespace(modell=modell, gesucht=gesucht, ordner=tmp_path)


def test_eigene_fabrik_laedt_das_paket_nur_oertlich(paket):
    (paket.ordner / "tokenizer.json").write_text("{}", encoding="utf-8")
    assert WhisperErkenner("small").erkenne(TON).text == "Hallo"
    assert paket.gesucht == [("small", {"local_files_only": True})]
    assert paket.modell.geladen == [
        (("small",), {"device": "cpu", "compute_type": "int8", "local_files_only": True, "cpu_threads": FAEDEN})]


@pytest.mark.parametrize("als_ordner", [False, True])
def test_ohne_tokenizer_datei_wird_nicht_geladen(paket, als_ordner):
    """WhisperModel holte eine fehlende tokenizer.json aus dem Netz, trotz local_files_only."""
    erkenner = WhisperErkenner(str(paket.ordner) if als_ordner else "small")
    with pytest.raises(ErkennerFehler, match="nichts nachgeladen"):
        erkenner.erkenne(TON)
    assert paket.modell.geladen == []


def test_ein_modell_ordner_wird_nicht_im_zwischenspeicher_gesucht(paket):
    (paket.ordner / "tokenizer.json").write_text("{}", encoding="utf-8")
    WhisperErkenner(str(paket.ordner)).erkenne(TON)
    assert paket.gesucht == []
    assert paket.modell.geladen[0][0] == (str(paket.ordner),)


def test_fehlt_das_paket_gibt_es_einen_erkenner_fehler(monkeypatch):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)          # Import scheitert
    with pytest.raises(ErkennerFehler, match="nichts nachgeladen"):
        WhisperErkenner("small").erkenne(TON)


def test_der_import_des_moduls_laedt_faster_whisper_nicht():
    pruefung = "import sys; import spaces.desktop.sprache.erkenner; sys.exit('faster_whisper' in sys.modules)"
    assert subprocess.run([sys.executable, "-B", "-c", pruefung], cwd=WURZEL, timeout=60).returncode == 0


# --- Filter ---

def satz(text, sicherheit=-0.2, kein_ton=0.1):
    return Erkannt(text=text, sprache="de", sicherheit=sicherheit, kein_ton=kein_ton)


@pytest.mark.parametrize("text", ["", "   ", "...", "123 456", "a", "5 b!"])
def test_ohne_zwei_buchstaben_ist_nichts_verstanden(text):
    assert unsinn(satz(text)) == "nichts_verstanden"


@pytest.mark.parametrize("sicherheit, kein_ton, urteil", [
    (-0.9, 0.7, "kein_ton"), (-1.5, 0.7, "kein_ton"),
    (-0.8, 0.7, None), (-0.9, 0.6, None),              # beide Grenzen gelten erst darüber hinaus
    (-1.3, 0.1, "unsicher"), (-1.2, 0.1, None),
])
def test_kein_ton_und_unsicher(sicherheit, kein_ton, urteil):
    assert unsinn(satz("Öffne den Rechner", sicherheit, kein_ton)) == urteil


@pytest.mark.parametrize("text", [
    "Untertitel im Auftrag eines Senders", "Untertitel von einem Sender", "UNTERTITELUNG DES SENDERS, 2020",
    "Untertitelung der Gemeinschaft", "Untertitel durch Freiwillige", "Untertitel by the community",
    "Untertitel: ein Sender", " „Untertitelung : ein Sender“", "Subtitles by the community",
    "Copyright 2020", "copyright © ein Sender, 1999.", "Vielen Dank fürs Zuschauen!", "vielen  dank fürs zuschauen", "Thanks for watching.",
    "Bis zum nächsten Mal …", "„Bis zum nächsten Mal“",
    "Thank you.", "Thank you very much.", "Thank you for watching!", "Thanks.", "You", "Bye.", "Bye-bye!",
    "Vielen Dank.", "Danke.", "Danke schön!", "Tschüss.", "XYZ 2020", "ABC, 1999.",
])
def test_bekannte_erfindungen_bei_stille_sind_floskeln(text):
    assert unsinn(satz(text)) == "floskel"


@pytest.mark.parametrize("text", [
    "Schalte die Untertitel aus", "Untertitel ausschalten", "Untertitel", "Untertitelung 2020",
    "Untertitel deaktivieren", "Untertitel derzeit nicht zeigen", "Untertitel im Player ausschalten",
    "Copyright-Hinweis einfügen", "Copyright-Seite auf Port 8182 öffnen", "Setze Copyright 2020 in die Fußzeile",
    "Turn off the subtitles by default", "Füge einen Copyright-Hinweis ein",
    "Schreibe vielen Dank fürs Zuschauen", "Thanks for watching my files, now close them",
    "Verschiebe das bis zum nächsten Mal", "Ok", "Öffne den Rechner",
    "Schreib vielen Dank", "Type thank you", "Danke, öffne jetzt Word", "Word 2019", "Öffne Kalender 2020",
])
def test_auftraege_mit_solchen_woertern_bleiben_gueltig(text):
    assert unsinn(satz(text)) is None
