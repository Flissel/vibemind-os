"""Anzeige: Texte, Dauer und Fensterstile. Kein Test öffnet ein Fenster; tkinter wird nicht geladen."""

from __future__ import annotations

import threading

import pytest

from spaces.desktop.sprache import anzeige
from spaces.desktop.sprache.anzeige import FensterAnzeige, Meldung, StilleAnzeige, fenstertext

SATZ = "Öffne den Editor"


@pytest.mark.parametrize("art, text, erwartet", [
    ("bereit", "", ""),
    ("bereit", SATZ, ""),
    ("hoert", "", "Ich höre zu …"),
    ("erkennt", "", "Ich erkenne …"),
    ("verstanden", SATZ, "Verstanden: „Öffne den Editor“\nAbbrechen: zweimal Esc"),
    ("verstanden", "Tippe {0} und {x}", "Verstanden: „Tippe {0} und {x}“\nAbbrechen: zweimal Esc"),
    ("laeuft", SATZ, "Läuft: Öffne den Editor"),
    ("bericht", "Erledigt.\nDauer 4 s", "Erledigt.\nDauer 4 s"),
    ("hinweis", "Zu kurz gehalten.", "Zu kurz gehalten."),
    ("fehler", "Das Mikrofon fehlt.", "Das Mikrofon fehlt."),
])
def test_fenstertext(art, text, erwartet):
    assert fenstertext(Meldung(art, text)) == erwartet


@pytest.mark.parametrize("art", ["verstanden", "laeuft", "bericht", "hinweis", "fehler"])
def test_hoechstens_1200_zeichen(art):
    lang = fenstertext(Meldung(art, "a" * 5000))
    assert len(lang) == 1200 and "a…" in lang
    genau = 1200 - len(fenstertext(Meldung(art, "")))
    assert "…" not in fenstertext(Meldung(art, "a" * genau))


def test_beim_kuerzen_bleibt_der_weg_zum_abbrechen_stehen():
    assert fenstertext(Meldung("verstanden", "a" * 5000)).endswith("a…“\nAbbrechen: zweimal Esc")


def test_unbekannte_art_wird_abgelehnt():
    with pytest.raises(ValueError, match="fertig"):
        Meldung("fertig", "")


def test_die_darstellung_zeigt_den_satz_nicht():
    assert SATZ not in repr(Meldung("verstanden", SATZ))


def test_stille_anzeige_merkt_sich_die_letzte_meldung():
    a = StilleAnzeige()
    assert a.letzte == Meldung("bereit", "")
    a.zeige(Meldung("hoert", ""))
    a.zeige(Meldung("laeuft", SATZ))
    assert a.letzte == Meldung("laeuft", SATZ)


# FensterAnzeige ohne Fenster: was der Hauptfaden je Takt zeigen soll

def test_ohne_meldung_ist_das_fenster_unsichtbar():
    assert FensterAnzeige()._schritt(0.0) == ""


def test_zeige_aus_einem_anderen_faden_und_die_letzte_gilt():
    a = FensterAnzeige()
    faden = threading.Thread(target=lambda: [a.zeige(Meldung("hoert", "")), a.zeige(Meldung("erkennt", ""))])
    faden.start()
    faden.join()
    assert a._schritt(0.0) == "Ich erkenne …"


@pytest.mark.parametrize("art", ["bericht", "hinweis", "fehler"])
def test_verschwindet_nach_20_sekunden(art):
    a = FensterAnzeige()
    a.zeige(Meldung(art, "Satz."))
    assert a._schritt(5.0) == "Satz."
    assert a._schritt(24.9) == "Satz."
    assert a._schritt(25.0) == ""


@pytest.mark.parametrize("art", ["hoert", "erkennt", "verstanden", "laeuft"])
def test_bleibt_stehen_bis_zur_naechsten_meldung(art):
    a = FensterAnzeige()
    a.zeige(Meldung("hinweis", "Satz."))
    a._schritt(0.0)
    a.zeige(Meldung(art, SATZ))
    assert a._schritt(1.0) == a._schritt(9999.0) == fenstertext(Meldung(art, SATZ))
    a.zeige(Meldung("bereit", ""))
    assert a._schritt(10000.0) == ""


def test_schliessen_beendet_auch_mit_offenen_meldungen():
    a = FensterAnzeige()
    a.zeige(Meldung("laeuft", SATZ))
    a.schliessen()
    assert a._schritt(0.0) is None


# Fensterstile mit nachgebautem user32

class User32:
    """Fenster 7 liegt in Hauptfenster 1 << 40 (größer als 32 Bit)."""

    def __init__(self, haelt: bool = True) -> None:
        self.haelt = haelt
        self.stile = {7: 0, 1 << 40: 0x8}          # 0x8: WS_EX_TOPMOST, von tkinter gesetzt

    def GetAncestor(self, hwnd, art):
        return {(7, 2): 1 << 40, (9, 2): 9}.get((hwnd, art))

    def GetWindowLongPtrW(self, hwnd, nummer):
        assert nummer == -20
        return self.stile.get(hwnd, 0)

    def SetWindowLongPtrW(self, hwnd, nummer, stil):
        assert nummer == -20
        if self.haelt:
            self.stile[hwnd] = stil


def test_die_stile_kommen_ans_hauptfenster_und_vorhandene_bleiben():
    user32 = User32()
    assert anzeige._unberuehrbar(user32, 7) is True
    noactivate, transparent, toolwindow, layered, topmost = 0x08000000, 0x20, 0x80, 0x80000, 0x8
    assert user32.stile == {7: 0, 1 << 40: noactivate | transparent | toolwindow | layered | topmost}


def test_halten_die_stile_nicht_wird_es_gemeldet():
    assert anzeige._unberuehrbar(User32(haelt=False), 7) is False
    assert anzeige._unberuehrbar(User32(), 8) is False        # kein Hauptfenster gefunden


def test_ohne_hauptfenster_bleibt_das_innere_unberuehrt():
    user32 = User32()
    assert anzeige._unberuehrbar(user32, 9) is False
    assert 9 not in user32.stile
