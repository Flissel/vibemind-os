"""Erkennung mit dem echten Modell; läuft nur mit eigenen Proben.

VIBEMIND_SPRACHE_PROBEN zeigt auf einen Ordner mit Aufnahmen (WAV, 16 kHz, mono, 16 Bit). Ohne ihn wird übersprungen.
Das Modell muss schon auf dem Rechner liegen, es wird nichts nachgeladen. Im Ordner können liegen:

* de.wav und en.wav, dazu der jeweils gesprochene Satz in de.txt und en.txt: Stimmen Sprache und Text?
* <programm>-<beliebig>.wav und stille-<beliebig>.wav, etwa word-1.wav und stille-1.wav: Hilft es, dem Modell die Namen
  der sechs Programme zu nennen? <programm> ist ein Schlüssel aus ``app_start.PROGRAMME``, gesprochen wird ein Befehl zum
  Öffnen oder Vorholen. In stille-*.wav spricht niemand. ``-s`` zeigt die Zahlen, nie einen Satz.

Wie eine Windows-Stimme solche Aufnahmen spricht, steht in ``sprache/README.md`` unter „Namenshinweis messen“.
"""

from __future__ import annotations

import os
import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from spaces.desktop.app_start import PROGRAMME
from spaces.desktop.sprache.befehle import Befehl, verstehe
from spaces.desktop.sprache.dienst import HINWEIS
from spaces.desktop.sprache.erkenner import Erkannt, WhisperErkenner, unsinn

STILLE = "stille"


def _aufnahmen(ordner: Path | None) -> list[tuple[str, Path]]:
    """(Programm oder ``stille``, Datei) für den Vergleich; leer, solange nicht beides da ist."""
    dateien = [(datei.stem.partition("-")[0], datei) for datei in sorted(ordner.glob("*-*.wav"))] if ordner else []
    gewertet = [(art, datei) for art, datei in dateien if art in (*PROGRAMME, STILLE)]
    arten = {art for art, _ in gewertet}
    return gewertet if STILLE in arten and len(arten) > 1 else []


_ANGABE = os.environ.get("VIBEMIND_SPRACHE_PROBEN", "").strip()
PROBEN = Path(_ANGABE) if _ANGABE else None
AUFNAHMEN = _aufnahmen(PROBEN)


def _ton(datei: Path) -> np.ndarray:
    with wave.open(str(datei), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2), "16 kHz, mono, 16 Bit"
        roh = w.readframes(w.getnframes())
    return np.frombuffer(roh, dtype="<i2").astype(np.float32) / 32768.0


def _woerter(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.casefold()) if len(w) >= 4}      # „der“ und „the“ belegen nichts


@pytest.fixture(scope="module")
def erkenner() -> WhisperErkenner:
    return WhisperErkenner("small")


@pytest.mark.skipif(PROBEN is None or not all((PROBEN / f"{s}.wav").is_file() for s in ("de", "en")),
                    reason="VIBEMIND_SPRACHE_PROBEN zeigt auf keinen Ordner mit de.wav und en.wav")
@pytest.mark.parametrize("sprache", ["de", "en"])
def test_sprache_und_ein_wort_stimmen(erkenner, sprache):
    erkannt = erkenner.erkenne(_ton(PROBEN / f"{sprache}.wav"))
    assert erkannt.sprache == sprache
    assert _woerter(erkannt.text) & _woerter((PROBEN / f"{sprache}.txt").read_text(encoding="utf-8-sig"))


# --- Namenshinweis --------------------------------------------------------------------------


@dataclass
class Zahlen:
    richtig: int = 0                # das gesprochene Programm
    falsch: int = 0                 # ein anderes der sechs
    namen_bei_stille: int = 0       # ein Programmname, den niemand gesagt hat
    saetze_bei_stille: int = 0      # ein Satz, den der Filter durchließe
    dauer_s: float = 0.0


def _messe(aufnahmen: list[tuple[str, Path]], erkenner) -> Zahlen:
    """Wertet wie der Dienst: erst der Filter, dann die schnelle Spur."""
    zahlen = Zahlen()
    for art, datei in aufnahmen:
        erkannt = erkenner.erkenne(_ton(datei))
        zahlen.dauer_s += erkannt.dauer_s
        brauchbar = unsinn(erkannt) is None
        if art == STILLE:
            zahlen.saetze_bei_stille += brauchbar
            zahlen.namen_bei_stille += any(name.casefold() in erkannt.text.casefold() for name in HINWEIS.split(", "))
            continue
        verstanden = verstehe(erkannt.text) if brauchbar else None
        if isinstance(verstanden, Befehl):
            zahlen.richtig += verstanden.programm == art
            zahlen.falsch += verstanden.programm != art
    return zahlen


@pytest.mark.skipif(not AUFNAHMEN, reason="VIBEMIND_SPRACHE_PROBEN zeigt auf keinen Ordner mit Aufnahmen wie word-1.wav "
                                          "und stille-1.wav")
def test_der_namenshinweis_schadet_nicht(erkenner):
    """Scheitert er, bleibt die schnelle Spur aus oder der Hinweis muss weg."""
    def mit(hinweis: str | None) -> WhisperErkenner:        # wie im Dienst, aber ein Modell für beide
        return WhisperErkenner("small", sprache="de", hinweis=hinweis, fabrik=lambda *_, **__: erkenner._geladen())

    _messe(AUFNAHMEN[:1], mit(None))        # der erste Gebrauch dauert länger, das soll keiner Seite schaden
    ohne_hinweis, mit_hinweis = _messe(AUFNAHMEN, mit(None)), _messe(AUFNAHMEN, mit(HINWEIS))
    print(f"\n{len(AUFNAHMEN)} Aufnahmen\nohne Hinweis: {ohne_hinweis}\nmit Hinweis:  {mit_hinweis}")
    assert mit_hinweis.namen_bei_stille == 0
    assert mit_hinweis.saetze_bei_stille <= ohne_hinweis.saetze_bei_stille
    assert mit_hinweis.falsch <= ohne_hinweis.falsch
    assert mit_hinweis.richtig >= ohne_hinweis.richtig


def _wav(datei: Path) -> None:
    with wave.open(str(datei), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 160)


def test_die_auswertung_zaehlt_richtig(tmp_path):
    """Ohne Modell: Eine Attrappe sagt, was verstanden wurde. Die Reihenfolge ist die der Dateinamen."""
    verstanden = {"excel-1": ("Öffne Word", -0.2), "stille-1": ("", -9.0), "stille-2": ("Word, Excel", -1.5),
                  "stille-3": ("Mach weiter", -0.2), "word-1": ("Öffne Word", -0.2),
                  "word-2": ("Hol Word nach vorn", -0.2), "word-3": ("Öffne Word", -1.5), "word-4": ("Schreib einen Brief", -0.2)}
    for name in (*verstanden, "de", "fremd-1"):
        _wav(tmp_path / f"{name}.wav")

    class Attrappe:
        antworten = iter(verstanden.values())

        def erkenne(self, ton) -> Erkannt:
            text, sicherheit = next(self.antworten)
            return Erkannt(text, "de", sicherheit, 0.0, dauer_s=0.5)

    aufnahmen = _aufnahmen(tmp_path)
    assert [datei.stem for _, datei in aufnahmen] == list(verstanden)
    assert _messe(aufnahmen, Attrappe()) == Zahlen(
        richtig=2, falsch=1, namen_bei_stille=1, saetze_bei_stille=1, dauer_s=4.0)


@pytest.mark.parametrize("namen", [(), ("word-1",), ("stille-1", "stille-2"), ("de", "en")])
def test_ohne_befehle_und_stille_gibt_es_nichts_zu_vergleichen(tmp_path, namen):
    for name in namen:
        _wav(tmp_path / f"{name}.wav")
    assert _aufnahmen(tmp_path) == [] == _aufnahmen(None)
