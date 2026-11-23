"""Space-Anker (core/space_anker.py) und Messskript mit einer Attrappe statt Embedding-Dienst."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from core import space_anker as sa  # noqa: E402

WOERTER = ["buehne", "sponsor", "fenster", "screenshot", "kurs", "lektion"]


class _Attrappe:
    """Vektor = Wortzählung über WOERTER (plus 1 Rauschen, damit nie Nullvektor)."""

    def __init__(self) -> None:
        self.aufrufe = []

    def encode_batch(self, texte):
        self.aufrufe.append(list(texte))
        return [[t.lower().count(w) for w in WOERTER] + [0.1] for t in texte]


ANKER = {"ideas": ["Notiz zur Buehne", "Sponsor eintragen"],
         "desktop": ["Fenster zeigen", "Screenshot machen"],
         "learning": ["Kurs starten", "Lektion fortsetzen"]}


def test_bester_space_und_abstand():
    k = sa.SpaceAnker(_Attrappe(), ANKER)
    r = k.einordnen(["Mach einen Screenshot vom Fenster"])[0]
    assert r["space"] == "desktop"
    assert r["abstand"] > 0.3
    assert r["zweiter"] in ("ideas", "learning")


def test_unsinn_hat_kleinen_abstand():
    k = sa.SpaceAnker(_Attrappe(), ANKER)
    r = k.einordnen(["Der Stuhl hat Heimweh"])[0]
    assert r["abstand"] < 0.01


def test_praefix_nur_fuer_die_anfrage():
    e = _Attrappe()
    k = sa.SpaceAnker(e, ANKER, praefix="Instruct: x\nQuery: ")
    k.einordnen(["Kurs weiter"])
    assert not any(t.startswith("Instruct") for t in e.aufrufe[0])
    assert e.aufrufe[1] == ["Instruct: x\nQuery: Kurs weiter"]


def test_leere_spaces_fallen_weg():
    k = sa.SpaceAnker(_Attrappe(), {**ANKER, "events": []})
    assert "events" not in k.spaces


def test_zusammenlegen_ohne_doppelte():
    aus = sa.zusammenlegen({"a": ["x", "y"]}, {"a": ["y", "z"], "b": ["w"], "c": []})
    assert aus == {"a": ["x", "y", "z"], "b": ["w"]}


def test_anker_aus_verzeichnis(tmp_path):
    p = tmp_path / "caps.yaml"
    p.write_text(
        "- capability: desktop.screenshot\n  enabled: true\n  anchor_phrases: ['Bildschirm knipsen']\n"
        "- capability: desktop.click\n  enabled: false\n  anchor_phrases: ['Abgeschaltet']\n"
        "- capability: unbekannt.irgendwas\n  anchor_phrases: ['Ohne Space']\n",
        encoding="utf-8")
    anker = sa.anker_aus_verzeichnis(p)
    assert "Bildschirm knipsen" in anker["desktop"]
    assert all("Abgeschaltet" not in v and "Ohne Space" not in v for v in anker.values())


def test_messsaetze_nicht_in_den_vorschlaegen():
    import space_anker_saetze as s

    vorschlaege = {t for v in s.ERGAENZUNG.values() for t in v}
    assert not vorschlaege & {satz for satz, _ in s.RUNDGANG}
    assert not vorschlaege & {t for v in s.PRUEFSAETZE.values() for t in v}
    assert all(len(v) == 30 for v in s.PRUEFSAETZE.values())
    assert len(s.PRUEFSAETZE) == 16 and len(s.RUNDGANG) == 16
    assert {sp for _, sp in s.RUNDGANG} == set(s.PRUEFSAETZE)


def test_messskript_mit_attrappe():
    import space_anker_messen as m

    erg = m.messen(m._Pruefender(_Attrappe()), ANKER)
    assert set(erg) == {"V ohne Präfix", "V mit Präfix", "V+E ohne Präfix", "V+E mit Präfix"}
    text = m.bericht(erg)
    assert "## Übersicht" in text and "Trefferquote je Space" in text


def test_pruefender_bricht_bei_leerem_vektor_ab():
    import space_anker_messen as m

    class _Leer:
        def encode_batch(self, texte):
            return [[0.0, 0.0] for _ in texte]

    with pytest.raises(RuntimeError):
        m._Pruefender(_Leer()).encode_batch(["a"])
