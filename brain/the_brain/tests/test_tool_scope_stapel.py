"""Die Werkzeug-Matrix wird in kleinen Stapeln gebaut und nie in einer Anfrage.

Befund 30.11.2026: Rund 17 s nach jedem Start schickte brain-core ALLE Werkzeugbeschreibungen
in EINER Anfrage zum Einbetten. Das Modell rechnet nacheinander; der Stapel belegte es
minutenlang, die Gesundheitsprobe des Einbettungsdienstes kam nicht mehr durch und der Dienst
wurde beendet. Weil der Bau nach 30 s scheiterte, blieb die Matrix leer, und jede Anfrage mit
einem OpenFang-Schritt haette den Bau erneut ausgeloest.

Erfundene Werkzeugnamen, kein Netz.
"""
from __future__ import annotations

import threading

import numpy as np
import pytest

from core import tool_scope_selector as tss


class _Embedder:
    def __init__(self, fehler_bei=()):
        self.stapel: list[list[str]] = []
        self.einzeln: list[str] = []
        self._fehler_bei = list(fehler_bei)
        self._nr = 0

    def _vektor(self, text: str) -> list[float]:
        v = [0.0] * 8
        v[sum(text.encode("utf-8")) % 8] = 1.0
        return v

    def encode_batch(self, texte):
        self._nr += 1
        if self._nr in self._fehler_bei:
            raise RuntimeError("Dienst haengt")
        self.stapel.append(list(texte))
        return [self._vektor(t) for t in texte]

    def encode(self, text):
        self.einzeln.append(text)
        return self._vektor(text)


def _werkzeuge(anzahl: int):
    return [{"name": f"werkzeug_{i}", "description": f"erfundene Beschreibung {i}"} for i in range(anzahl)]


def _auswahl(embedder, anzahl=20, **mehr):
    auswahl = tss.ToolScopeSelector(embedder=embedder, tools_fn=lambda: _werkzeuge(anzahl), **mehr)
    auswahl._schlaf = lambda _s: None
    return auswahl


def test_der_bau_schickt_kleine_stapel_statt_einer_anfrage(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    embedder = _Embedder()
    auswahl = _auswahl(embedder, anzahl=20)
    werkzeuge, matrix, namen = auswahl._tool_matrix()
    assert [len(s) for s in embedder.stapel] == [8, 8, 4]
    assert len(werkzeuge) == 20 and matrix.shape == (20, 8) and len(namen) == 20
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1.0)


def test_die_vorgabe_fuer_den_stapel_ist_klein():
    assert 1 <= tss._STAPEL <= 16


def test_ein_gestoerter_stapel_wird_nach_einer_wartezeit_wiederholt(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    embedder = _Embedder(fehler_bei=[2])
    auswahl = _auswahl(embedder, anzahl=16)
    gewartet: list[float] = []
    auswahl._schlaf = gewartet.append
    _, matrix, _ = auswahl._tool_matrix()
    assert matrix.shape == (16, 8)
    assert [len(s) for s in embedder.stapel] == [8, 8]
    assert gewartet == [tss._STAPEL_WARTEN_S]


def test_bleibt_der_dienst_gestoert_gibt_der_bau_auf_und_merkt_sich_nichts(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    embedder = _Embedder(fehler_bei=range(1, 50))
    auswahl = _auswahl(embedder, anzahl=16)
    with pytest.raises(RuntimeError):
        auswahl._tool_matrix()
    assert auswahl._cache is None
    assert auswahl.stand()["fehler"] == "RuntimeError"


def test_eine_anfrage_baut_nie_selbst(monkeypatch):
    # Kein Bau im Faden der Anfrage: es gibt sofort nur den Kern, der Bau laeuft daneben.
    embedder = _Embedder()
    auswahl = _auswahl(embedder, anzahl=20)
    gestartet = []
    monkeypatch.setattr(auswahl, "_im_hintergrund_bauen", lambda: gestartet.append(1))
    erlaubt, hinweis = auswahl.select_tools("erfundene Absicht", agent_name="_default")
    assert erlaubt == ["file_read", "memory_recall"] and hinweis == ""
    assert embedder.stapel == [] and embedder.einzeln == []
    assert gestartet == [1]


def test_der_hintergrundbau_fuellt_die_matrix_fuer_die_naechste_anfrage(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    embedder = _Embedder()
    auswahl = _auswahl(embedder, anzahl=20)
    auswahl.select_tools("erfundene Absicht")
    assert auswahl.warten(2.0)
    erlaubt, hinweis = auswahl.select_tools("erfundene Absicht", top_n=3)
    assert len(erlaubt) == 5  # Kern (2) + drei gewaehlte
    assert "werkzeug_" in hinweis
    assert len(embedder.einzeln) == 1


def test_nach_einem_gescheiterten_bau_wird_nicht_bei_jeder_anfrage_neu_gebaut(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    uhr = {"t": 100.0}
    monkeypatch.setattr(tss, "_now", lambda: uhr["t"])
    embedder = _Embedder(fehler_bei=range(1, 50))
    auswahl = _auswahl(embedder, anzahl=16)
    auswahl.select_tools("a")
    assert auswahl.warten(2.0)
    versuche = auswahl.stand()["versuche"]
    assert versuche == 1
    uhr["t"] += 10.0
    auswahl.select_tools("b")
    auswahl.select_tools("c")
    assert auswahl.warten(2.0)
    assert auswahl.stand()["versuche"] == 1
    uhr["t"] += tss._NEUVERSUCH_S
    auswahl.select_tools("d")
    assert auswahl.warten(2.0)
    assert auswahl.stand()["versuche"] == 2


def test_zwei_baue_laufen_nie_gleichzeitig(monkeypatch):
    monkeypatch.setattr(tss, "_STAPEL", 8)
    drin = threading.Event()
    weiter = threading.Event()

    class _Langsam(_Embedder):
        def encode_batch(self, texte):
            drin.set()
            weiter.wait(2.0)
            return super().encode_batch(texte)

    embedder = _Langsam()
    auswahl = _auswahl(embedder, anzahl=8)
    faden = threading.Thread(target=auswahl._tool_matrix)
    faden.start()
    assert drin.wait(2.0)
    werkzeuge, matrix, namen = auswahl._tool_matrix()
    assert werkzeuge == [] and matrix.size == 0 and namen == []
    weiter.set()
    faden.join(2.0)
    assert len(embedder.stapel) == 1


def test_ohne_werkzeugliste_wird_nichts_gemerkt_und_spaeter_neu_versucht(monkeypatch):
    embedder = _Embedder()
    auswahl = tss.ToolScopeSelector(embedder=embedder, tools_fn=lambda: [])
    werkzeuge, matrix, _ = auswahl._tool_matrix()
    assert werkzeuge == [] and matrix.size == 0
    assert auswahl._cache is None
    assert auswahl.stand()["werkzeuge"] == 0
