"""Weiche mit Zusatzkarten: ein Bereich ``custom.<kennung>`` je freigegebenem Custom Space.

Gegen das Attrappen-Modell aus test_weiche.py (kein echtes Modell, kein Netz).
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import custom_spaces as cs  # noqa: E402
from core import weiche as w  # noqa: E402
from tests.test_weiche import KARTEN, Wortbeutel, _schalter  # noqa: E402,F401  (_schalter: autouse)


class ZaehlendesModell(Wortbeutel):
    """Wortbeutel, das auch die Stapel-Aufrufe zählt (Zusatzkarten werden im Stapel eingebettet)."""

    def __init__(self) -> None:
        super().__init__()
        self.stapel = 0

    def encode_batch(self, texte: list) -> list:
        self.stapel += 1
        return super().encode_batch(texte)


def _weiche(modell=None) -> w.Weiche:
    return w.Weiche(embedder=modell or Wortbeutel(), karten=w.Karten(KARTEN))


def _karte(schluessel: str = "abc", saetze=None, bereich: str = "custom.reisekasse") -> w.Zusatzkarte:
    return w.Zusatzkarte(
        bereich=bereich,
        saetze=tuple(saetze or [
            ("eintragen", "trage ausgabe in reisekasse ein"),
            ("saldo", "zeige kassenstand der reisekasse"),
        ]),
        schluessel=schluessel,
    )


def test_bewerten_mit_ohne_zusatz_gleich_bewerten():
    weiche = _weiche()
    for satz in ("welche bubbles gibt es", "welche termine habe ich heute", "wie wird das wetter morgen"):
        a = weiche.bewerten(satz, reiter=None)
        b = weiche.bewerten_mit(satz, ())
        a.pop("rechen_ms"), b.pop("rechen_ms")
        assert a == b


def test_custom_satz_waehlt_custom_bereich_und_werkzeug():
    weiche = _weiche()
    v = weiche.bewerten_mit("trage ausgabe in reisekasse ein", [_karte()])
    assert v["ergebnis"] == "waehlt"
    assert v["bereich"] == "custom.reisekasse"
    assert v["faehigkeit"] == "eintragen"
    assert v["bonus"] == 0.0 and v["reiter"] is None


def test_satz_eines_eingebauten_bereichs_bleibt_dort():
    weiche = _weiche()
    v = weiche.bewerten_mit("welche termine habe ich heute", [_karte()])
    assert v["ergebnis"] == "waehlt"
    assert v["bereich"] == "sales"
    assert v["faehigkeit"] == "sales.termine_heute"


def test_knapper_abstand_ist_rueckfrage_nicht_custom():
    # Review-Fokus 1: der Custom-Beispielsatz ähnelt dem eingebauten Satz so sehr, dass der
    # Abstand unter der Marge liegt -> Rückfrage, nie der Custom Space.
    weiche = _weiche()
    karte = _karte(saetze=[("anzeigen", "welche termine habe ich heute")])
    v = weiche.bewerten_mit("welche termine habe ich heute", [karte])
    assert v["abstand"] < w.marge()
    assert v["ergebnis"] == "rueckfrage"
    assert v["bereich"] is None and v["faehigkeit"] is None


def test_zusatz_wird_je_schluessel_nur_einmal_eingebettet():
    modell = ZaehlendesModell()
    weiche = _weiche(modell)
    weiche.aufwaermen()
    vorher = modell.stapel
    karte = _karte("k1")
    for _ in range(3):
        weiche.bewerten_mit("trage ausgabe in reisekasse ein", [karte])
    assert modell.stapel == vorher + 1
    # anderer Schlüssel -> neu eingebettet
    weiche.bewerten_mit("trage ausgabe in reisekasse ein", [_karte("k2")])
    assert modell.stapel == vorher + 2
    # einbetten_zusatz wärmt vor, danach kein weiterer Stapel
    weiche.einbetten_zusatz(_karte("k3"))
    stand = modell.stapel
    weiche.bewerten_mit("trage ausgabe in reisekasse ein", [_karte("k3")])
    assert modell.stapel == stand


def test_zusatz_cache_hat_hoechstens_acht_schluessel_aelteste_fliegen():
    modell = ZaehlendesModell()
    weiche = _weiche(modell)
    for i in range(10):
        weiche.einbetten_zusatz(_karte(f"k{i}"))
    assert len(weiche._zusatz_cache) == 8
    assert "k0" not in weiche._zusatz_cache and "k1" not in weiche._zusatz_cache
    assert "k9" in weiche._zusatz_cache


def test_zusatz_parallel_ohne_fehler():
    weiche = _weiche()
    fehler: list = []

    def lauf(i: int) -> None:
        try:
            for _ in range(5):
                v = weiche.bewerten_mit("trage ausgabe in reisekasse ein", [_karte(f"k{i % 12}")])
                assert v["bereich"] == "custom.reisekasse"
        except Exception as e:  # noqa: BLE001
            fehler.append(e)

    faeden = [threading.Thread(target=lauf, args=(i,)) for i in range(12)]
    [f.start() for f in faeden]
    [f.join() for f in faeden]
    assert fehler == []
    assert len(weiche._zusatz_cache) <= 8


def test_schatten_kennt_keine_zusatzkarten():
    assert w.Schatten().weiche is not w.custom_weiche()
    assert w.custom_weiche() is w.custom_weiche()


def test_zusatzkarte_aus_space_nutzt_werkzeugwort_und_fingerabdruck():
    f = cs.Faehigkeit("mcp_custom_reisekasse_eintragen", "reisekasse", "custom.reisekasse",
                      True, "POST", "/eintragen", ())
    wz = cs.Werkzeug("eintragen", "mcp_custom_reisekasse_eintragen", f, "Trägt eine Ausgabe ein")
    agent = cs.AgentTeil("space-reisekasse", (wz,), (("eintragen", "trage ausgabe ein"),), (), ())
    space = cs.CustomSpace("custom.reisekasse", "reisekasse", "mcp_custom_reisekasse_",
                           "http://198.51.100.7", (f,), agent=agent)
    karte = cs.zusatzkarte(space)
    assert karte.bereich == "custom.reisekasse"
    assert karte.saetze == (("eintragen", "trage ausgabe ein"),)
    assert karte.schluessel == cs.fingerabdruck(space)
    ohne = cs.CustomSpace("custom.reisekasse", "reisekasse", "mcp_custom_reisekasse_",
                          "http://198.51.100.7", (f,))
    with pytest.raises(ValueError):
        cs.zusatzkarte(ohne)


# ── Aufwaermen der Weiche fuer Custom Spaces (Befund 2) ─────────────────────────────────────

class _Gesperrt(Wortbeutel):
    """Einbetten mehrerer Saetze wartet, bis ``los`` gesetzt ist; zaehlt die Aufrufe."""

    def __init__(self) -> None:
        super().__init__()
        self.los = threading.Event()
        self.stapel = 0

    def encode_batch(self, texte: list) -> list:
        self.stapel += 1
        self.los.wait(5.0)
        return super().encode_batch(texte)


def _warm_warten() -> None:
    faden = w._CUSTOM_WARM_FADEN
    if faden is not None:
        faden.join(5.0)
        assert not faden.is_alive()


def test_custom_bereit_kalt_startet_das_aufwaermen_einmal(monkeypatch):
    modell = _Gesperrt()
    kalt = w.Weiche(embedder=modell, karten=w.Karten(KARTEN))
    monkeypatch.setattr(w, "_CUSTOM_WEICHE", kalt)
    karte = w.Zusatzkarte(bereich="custom.reisekasse", saetze=(("liste", "zeig die Ausgaben"),), schluessel="f1")
    _warm_warten()
    try:
        assert w.custom_bereit([karte]) is False          # kalt: Aufwaermen startet im Hintergrund
        assert w.custom_bereit([karte]) is False          # laeuft schon: kein zweiter Faden
        assert w._CUSTOM_WARM_FADEN is not None and w._CUSTOM_WARM_FADEN.is_alive()
    finally:
        modell.los.set()
    _warm_warten()
    assert modell.stapel == 2                             # eingebaute Karten einmal, die Zusatzkarte einmal
    assert kalt.ist_warm() and kalt.hat_zusatz(karte)
    assert w.custom_bereit([karte]) is True
    assert modell.stapel == 2


def test_custom_bereit_neue_karte_wird_nachgewaermt(monkeypatch):
    modell = Wortbeutel()
    warm = w.Weiche(embedder=modell, karten=w.Karten(KARTEN))
    warm.aufwaermen()
    monkeypatch.setattr(w, "_CUSTOM_WEICHE", warm)
    _warm_warten()
    alt = w.Zusatzkarte(bereich="custom.reisekasse", saetze=(("liste", "zeig die Ausgaben"),), schluessel="f1")
    neu = w.Zusatzkarte(bereich="custom.reisekasse", saetze=(("liste", "zeig alle Ausgaben"),), schluessel="f2")
    warm.einbetten_zusatz(alt)
    assert w.custom_bereit([alt]) is True
    assert w.custom_bereit([neu]) is False                # neue Fassung: erst einbetten, dann erkennen
    _warm_warten()
    assert w.custom_bereit([neu]) is True


def test_custom_bereit_wirft_nie(monkeypatch):
    class _Kaputt(Wortbeutel):
        def encode_batch(self, texte):
            raise RuntimeError("einbetten gestoert")

    monkeypatch.setattr(w, "_CUSTOM_WEICHE", w.Weiche(embedder=_Kaputt(), karten=w.Karten(KARTEN)))
    _warm_warten()
    assert w.custom_bereit([]) is False
    _warm_warten()
    assert w.custom_bereit([]) is False
    _warm_warten()


def test_bewerten_viele_mit_gleich_wie_einzeln():
    """Befund 6: ein Stapel fuer viele Saetze, je Satz dieselbe Bewertung wie bewerten_mit."""
    modell = ZaehlendesModell()
    weiche = _weiche(modell)
    karten = [_karte(), _karte("k2", [("termine", "zeige alle termine von morgen")], bereich="custom.andere")]
    saetze = ["trage ausgabe in reisekasse ein", "welche termine habe ich heute", "wie wird das wetter",
              "zeige kassenstand der reisekasse", "zeige alle termine von morgen"]
    einzeln = [weiche.bewerten_mit(s, karten) for s in saetze]
    aufrufe, stapel = modell.aufrufe, modell.stapel
    viele = weiche.bewerten_viele_mit(saetze, karten)
    assert modell.aufrufe == aufrufe and modell.stapel == stapel + 1

    def ohne_zeit(d):
        return {k: v for k, v in d.items() if k != "rechen_ms"}

    assert [ohne_zeit(v) for v in viele] == [ohne_zeit(e) for e in einzeln]
    assert weiche.bewerten_viele_mit([], karten) == []
