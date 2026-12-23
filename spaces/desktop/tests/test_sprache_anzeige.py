"""Anzeige: Texte, Dauer und Fensterstile. Kein Test öffnet ein Fenster; tkinter wird nicht geladen."""

from __future__ import annotations

import sys
import threading
from types import SimpleNamespace

import pytest

from spaces.desktop.sprache import anzeige
from spaces.desktop.sprache.anzeige import (
    AnzeigeFehler, FensterAnzeige, Meldung, StilleAnzeige, fenstertext, neutraler_text,
)

SATZ = "Öffne den Editor"
WEGE = "Verwerfen: Sprechtaste antippen. Alles anhalten: zweimal Esc"


@pytest.mark.parametrize("art, text, erwartet", [
    ("bereit", "", ""),
    ("bereit", SATZ, ""),
    ("hoert", "", "Ich höre zu …"),
    ("erkennt", "", "Ich erkenne …"),
    ("verstanden", SATZ, f"Verstanden: „Öffne den Editor“\n{WEGE}"),
    ("verstanden", "Tippe {0} und {x}", "Verstanden: „Tippe {0} und {x}“\n" + WEGE),
    ("wartet", "Wartet auf Platz 2: Öffne den Editor", "Wartet auf Platz 2: Öffne den Editor"),
    ("laeuft", SATZ, "Läuft: Öffne den Editor"),
    ("bericht", "Erledigt.\nDauer 4 s", "Erledigt.\nDauer 4 s"),
    ("hinweis", "Zu kurz gehalten.", "Zu kurz gehalten."),
    ("fehler", "Das Mikrofon fehlt.", "Das Mikrofon fehlt."),
])
def test_fenstertext(art, text, erwartet):
    assert fenstertext(Meldung(art, text)) == erwartet


@pytest.mark.parametrize("art", ["verstanden", "wartet", "laeuft", "bericht", "hinweis", "fehler"])
def test_hoechstens_1200_zeichen(art):
    lang = fenstertext(Meldung(art, "a" * 5000))
    assert len(lang) == 1200 and "a…" in lang
    genau = 1200 - len(fenstertext(Meldung(art, "")))
    assert "…" not in fenstertext(Meldung(art, "a" * genau))


def test_beim_kuerzen_bleiben_die_wege_zum_verwerfen_und_anhalten_stehen():
    assert fenstertext(Meldung("verstanden", "a" * 5000)).endswith(f"a…“\n{WEGE}")


@pytest.mark.parametrize("art, ende", [("bericht", "Zeile …"), ("verstanden", f"Zeile …“\n{WEGE}")])
def test_hoechstens_20_zeilen(art, ende):
    lang = fenstertext(Meldung(art, "\n".join(["Zeile"] * 50)))
    assert lang.count("\n") == 19 and lang.endswith(ende)
    genau = 20 - fenstertext(Meldung(art, "")).count("\n")
    assert "…" not in fenstertext(Meldung(art, "\n".join(["Zeile"] * genau)))


@pytest.mark.parametrize("art, erwartet", [
    ("bereit", ""), ("hoert", "Ich höre zu …"), ("erkennt", "Ich erkenne …"),
    ("verstanden", f"Verstanden, starte gleich\n{WEGE}"), ("wartet", "Ein Auftrag wartet"), ("laeuft", "Läuft"),
    ("bericht", "Bericht liegt vor: im PowerShell-Fenster"), ("hinweis", "Hinweis: im PowerShell-Fenster"),
    ("fehler", "Fehler: im PowerShell-Fenster"),
])
def test_der_neutrale_text_verraet_nichts(art, erwartet):
    """Auch Hinweis und Fehler nicht: Stehen mehrere Meldungen zusammen, kann darin ein Bericht stecken."""
    assert neutraler_text(Meldung(art, SATZ)) == erwartet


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


@pytest.mark.parametrize("art", ["hoert", "erkennt", "verstanden", "wartet", "laeuft"])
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


# Das Fenster selbst, mit nachgebautem tkinter und user32

INNEN, AUSSEN, ANDERES = 7, 1 << 40, 5         # AUSSEN: größer als 32 Bit
STILE = 0x08000000 | 0x20 | 0x80 | 0x80000     # NOACTIVATE, TRANSPARENT, TOOLWINDOW, LAYERED
TOPMOST = 0x8


class User32:
    def __init__(self, haelt: bool = True, vorn: int | None = ANDERES) -> None:
        self.haelt, self.vorn = haelt, vorn
        self.stile = {INNEN: 0, AUSSEN: TOPMOST}
        self.aussen_da = True
        self.nach_vorn: list = []
        self.verbirgt = True                    # nimmt Windows das Fenster aus Bildschirmaufnahmen?
        self.verborgen: set = set()

    def GetAncestor(self, hwnd, art):
        assert art == 2
        return (AUSSEN if self.aussen_da else INNEN) if hwnd == INNEN else None

    def GetWindowLongPtrW(self, hwnd, nummer):
        assert nummer == -20
        return self.stile.get(hwnd, 0)

    def SetWindowLongPtrW(self, hwnd, nummer, stil):
        assert nummer == -20
        if self.haelt:
            self.stile[hwnd] = stil

    def SetWindowDisplayAffinity(self, hwnd, art):
        assert art == 0x11                      # WDA_EXCLUDEFROMCAPTURE
        if self.verbirgt:
            self.verborgen.add(hwnd)
        return int(self.verbirgt)

    def GetForegroundWindow(self):
        return self.vorn

    def SetForegroundWindow(self, hwnd):
        self.nach_vorn.append(hwnd)
        self.vorn = hwnd


class Wurzel:
    """Das äußere Fenster entsteht erst beim Abarbeiten von ``update_idletasks`` und holt sich dabei den Fokus."""

    def __init__(self, user32: User32, holt_fokus: bool = True) -> None:
        self.user32, self.holt_fokus = user32, holt_fokus
        user32.aussen_da = False
        self.deckkraft = 1.0
        self.zu_sehen = False
        self.gezeigt = 0
        self.warten: list = []
        self.ende = False

    def overrideredirect(self, an): pass

    def geometry(self, lage): pass

    def winfo_id(self): return INNEN

    def attributes(self, name, wert):
        if name == "-alpha":
            self.deckkraft = wert

    def update_idletasks(self):
        if not self.user32.aussen_da:
            assert self.deckkraft == 0.0        # vorher ohne unsere Stile, also darf es niemand sehen
            self.user32.aussen_da = self.zu_sehen = True
            if self.holt_fokus:
                self.user32.vorn = AUSSEN

    def withdraw(self): self.zu_sehen = False

    def deiconify(self):
        assert self.user32.stile[AUSSEN] & STILE == STILE
        self.zu_sehen = True
        self.gezeigt += 1

    def after(self, ms, funktion): self.warten.append(funktion)

    def quit(self): self.ende = True

    def mainloop(self):
        for _ in range(1000):
            if self.ende:
                return
            self.warten.pop(0)()
        pytest.fail("die Anzeige endet nicht")


class Feld:
    text = ""

    def configure(self, text): self.text = text


def fenster(user32: User32) -> tuple[Wurzel, Feld, anzeige._Fenster]:
    wurzel, feld = anzeige._anlegen(lambda: Wurzel(user32), user32), Feld()
    return wurzel, feld, anzeige._Fenster(wurzel, feld, user32)


def test_die_stile_kommen_ans_aeussere_fenster_und_vorhandene_bleiben():
    user32 = User32()
    assert anzeige._unberuehrbar(user32, INNEN) is True
    assert user32.stile == {INNEN: 0, AUSSEN: STILE | TOPMOST}


def test_halten_die_stile_nicht_wird_es_gemeldet():
    assert anzeige._unberuehrbar(User32(haelt=False), INNEN) is False
    assert anzeige._unberuehrbar(User32(), 8) is False        # Windows kennt das Fenster nicht


def test_ohne_aeusseres_fenster_bleibt_das_innere_unberuehrt():
    user32 = User32()
    user32.aussen_da = False
    assert anzeige._unberuehrbar(user32, INNEN) is False
    assert user32.stile[INNEN] == 0


def test_beim_anlegen_ist_nichts_zu_sehen_die_stile_sitzen_und_der_fokus_geht_zurueck():
    user32 = User32()
    wurzel, _, _ = fenster(user32)
    assert (wurzel.zu_sehen, wurzel.deckkraft) == (False, 0.0)
    assert user32.stile[AUSSEN] & STILE == STILE
    assert user32.nach_vorn == [ANDERES]


@pytest.mark.parametrize("vorn, holt_fokus", [(ANDERES, False), (None, True)])
def test_hat_sich_vorn_nichts_geaendert_oder_war_dort_nichts_wird_nichts_nach_vorn_geholt(vorn, holt_fokus):
    user32 = User32(vorn=vorn)
    anzeige._anlegen(lambda: Wurzel(user32, holt_fokus), user32)
    assert user32.nach_vorn == []


def test_zeigen_wechseln_und_verbergen():
    wurzel, feld, f = fenster(User32())
    f.zeige("eins", "n")
    assert (wurzel.zu_sehen, feld.text) == (True, "eins") and wurzel.deckkraft > 0.9
    f.zeige("eins", "n")
    assert wurzel.gezeigt == 1
    f.zeige("zwei", "n")
    assert (wurzel.zu_sehen, feld.text) == (True, "zwei")
    f.zeige("", "")
    assert not wurzel.zu_sehen


def test_ohne_bestaetigte_stile_bleibt_es_verborgen_und_sagt_es_jedes_mal(caplog):
    wurzel, _, f = fenster(User32(haelt=False))
    for text in ("eins", SATZ, SATZ):       # auch derselbe Text zweimal: Er steht ja nicht da
        with pytest.raises(AnzeigeFehler):
            f.zeige(text, "n")
    f.zeige("", "")                             # nichts zu zeigen geht immer
    assert (wurzel.gezeigt, wurzel.zu_sehen) == (0, False)
    assert SATZ not in caplog.text


def test_gehen_die_stile_verloren_waehrend_es_zu_sehen_ist_verschwindet_es():
    user32 = User32()
    wurzel, _, f = fenster(user32)
    f.zeige("eins", "n")
    user32.stile[AUSSEN], user32.haelt = TOPMOST, False
    with pytest.raises(AnzeigeFehler):
        f.zeige("zwei", "n")
    assert not wurzel.zu_sehen


def test_gehen_die_stile_erst_beim_zeigen_verloren_verschwindet_es_auch(monkeypatch):
    user32 = User32()
    wurzel, _, f = fenster(user32)

    def deiconify():
        wurzel.zu_sehen = True
        user32.stile[AUSSEN], user32.haelt = TOPMOST, False

    monkeypatch.setattr(wurzel, "deiconify", deiconify)
    with pytest.raises(AnzeigeFehler):
        f.zeige("eins", "n")
    assert not wurzel.zu_sehen


# Bildschirmaufnahmen: Der Desktop-Agent liest den ganzen Bildschirm

class Konsole:
    """stderr des Dienstes."""

    def __init__(self, konsole: bool = True) -> None:
        self.konsole, self.text = konsole, ""

    def isatty(self) -> bool:
        return self.konsole

    def write(self, text: str) -> None:
        self.text += text

    def flush(self) -> None:
        pass


def an_der_konsole(monkeypatch, stderr):
    monkeypatch.setattr(anzeige, "sys", SimpleNamespace(stderr=stderr))     # nicht sys.stderr: Das tauscht pytest selbst
    return stderr


@pytest.fixture
def konsole(monkeypatch) -> Konsole:
    return an_der_konsole(monkeypatch, Konsole())


def test_das_aeussere_fenster_fehlt_in_aufnahmen_und_zeigt_den_vollen_text(konsole):
    user32 = User32()
    wurzel, feld, f = fenster(user32)
    f.zeige(SATZ, "neutral")
    assert user32.verborgen == {AUSSEN} and (wurzel.zu_sehen, feld.text) == (True, SATZ)
    assert konsole.text == ""


def test_lehnt_windows_ab_steht_im_fenster_nur_neutrales_und_der_text_auf_der_konsole(konsole, caplog):
    user32 = User32()
    user32.verbirgt = False
    wurzel, feld, f = fenster(user32)
    f.zeige(SATZ, "Läuft")
    f.zeige(SATZ, "Läuft")                  # jeder Takt fragt; gesagt wird es einmal
    assert (wurzel.zu_sehen, feld.text) == (True, "Läuft") and konsole.text.count(SATZ) == 1
    f.zeige("Ich höre zu …", "Ich höre zu …")
    assert "Ich höre zu" not in konsole.text        # steht schon im Fenster
    f.zeige("Erledigt.", "Bericht liegt vor")
    assert feld.text == "Bericht liegt vor" and "Erledigt." in konsole.text
    assert konsole.text.count("Bildschirmaufnahmen") == 1
    assert caplog.text == ""


def test_steuerzeichen_kommen_nicht_auf_die_konsole(konsole):
    user32 = User32()
    user32.verbirgt = False
    fenster(user32)[2].zeige("a\x1b[2Jb\nc", "n")
    assert "\x1b" not in konsole.text and "b\nc\n" in konsole.text


@pytest.mark.parametrize("umgeleitet", [True, False], ids=["in_eine_datei", "gar_keine"])
def test_ohne_konsole_wird_weder_mitlesbar_gezeigt_noch_in_eine_datei_geschrieben(monkeypatch, umgeleitet):
    """Dann sähe niemand, was verstanden wurde: Die Anzeige gilt als ausgefallen."""
    datei = Konsole(konsole=False)
    an_der_konsole(monkeypatch, datei if umgeleitet else None)
    user32 = User32()
    user32.verbirgt = False
    wurzel, feld, f = fenster(user32)
    with pytest.raises(AnzeigeFehler):
        f.zeige(SATZ, "Läuft")
    assert datei.text == "" and SATZ not in feld.text and not wurzel.zu_sehen


def test_wird_es_erst_beim_zeigen_mitlesbar_verschwindet_es_und_kommt_neutral_wieder(monkeypatch, konsole):
    user32 = User32()
    wurzel, feld, f = fenster(user32)
    zeigen = wurzel.deiconify

    def deiconify():
        zeigen()
        user32.verbirgt = False

    monkeypatch.setattr(wurzel, "deiconify", deiconify)
    with pytest.raises(AnzeigeFehler):
        f.zeige(SATZ, "Läuft")
    assert not wurzel.zu_sehen
    f.zeige(SATZ, "Läuft")                  # so versucht es der nächste Takt
    assert (wurzel.zu_sehen, feld.text) == (True, "Läuft") and SATZ in konsole.text


def test_die_schleife_gibt_den_neutralen_text_mit(konsole):
    user32 = User32()
    user32.verbirgt = False
    wurzel, feld, f = fenster(user32)
    a = FensterAnzeige()
    a.zeige(Meldung("verstanden", SATZ))
    nach = wurzel.after
    wurzel.after = lambda ms, funktion: (nach(ms, funktion), ms and a.schliessen())
    a._schleife(wurzel, f)
    assert feld.text == neutraler_text(Meldung("verstanden", SATZ)) and SATZ in konsole.text


def scheitert(wurzel, mal):
    """Lässt die nächsten ``mal`` Versuche zu zeichnen scheitern."""
    rest = [None] * mal
    echt = wurzel.deiconify

    def deiconify():
        if rest:
            rest.pop()
            raise RuntimeError(SATZ)
        echt()

    wurzel.deiconify = deiconify


def test_ein_zeichenfehler_wird_mit_demselben_text_noch_einmal_versucht(caplog):
    wurzel, feld, f = fenster(User32())
    scheitert(wurzel, 1)
    a = FensterAnzeige()
    a.zeige(Meldung("hinweis", "eins"))
    wurzel.warten.append(lambda: None)
    takte = []
    zeige = f.zeige

    def zaehlen(text, neutral):
        takte.append(text)
        if len(takte) == 3:
            a.schliessen()
        zeige(text, neutral)

    f.zeige = zaehlen
    a._schleife(wurzel, f)
    assert takte == ["eins"] * 3 and (wurzel.zu_sehen, feld.text, wurzel.gezeigt) == (True, "eins", 1)
    assert "RuntimeError" in caplog.text and SATZ not in caplog.text


@pytest.mark.parametrize("wie", ["zeichnen", "stile", "text", "takt"])
def test_laesst_sich_nichts_mehr_zeigen_endet_die_anzeige_mit_einem_fehler(monkeypatch, caplog, wie):
    """Still weiterlaufen darf sie nicht: Der Dienst nähme auf, und niemand sähe, was er versteht."""
    user32 = User32()
    wurzel, _, f = fenster(user32)
    a = FensterAnzeige()
    a.zeige(Meldung("verstanden", SATZ))
    if wie == "zeichnen":
        scheitert(wurzel, 2)
    elif wie == "stile":
        user32.stile[AUSSEN], user32.haelt = TOPMOST, False
    elif wie == "text":
        monkeypatch.setattr(anzeige, "fenstertext", lambda m: 1 / 0)
    else:
        nach = wurzel.after
        monkeypatch.setattr(wurzel, "after", lambda ms, funktion: 1 / 0 if ms else nach(ms, funktion))
    with pytest.raises((RuntimeError, ZeroDivisionError)):
        a._schleife(wurzel, f)
    assert SATZ not in caplog.text


# laufen: wann das Fenster als bereit gilt, mit nachgebautem tkinter

@pytest.fixture
def tk(monkeypatch):
    user32 = User32()
    wurzeln = []

    def bauen():
        wurzeln.append(Wurzel(user32))
        return wurzeln[-1]

    class Beschriftung(Feld):
        def __init__(self, wurzel, **angaben): pass

        def pack(self): pass

    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(Tk=bauen, Label=Beschriftung))
    monkeypatch.setattr(anzeige, "_user32", lambda: user32)
    monkeypatch.setattr(Wurzel, "destroy", lambda self: setattr(self, "zerstoert", True), raising=False)
    return user32, wurzeln


def test_bereit_kommt_erst_wenn_das_fenster_steht_und_der_fokus_zurueck_ist(tk):
    user32, wurzeln = tk
    a, gesehen = FensterAnzeige(), []

    def bereit():
        gesehen.append((wurzeln[0].zu_sehen, user32.stile[AUSSEN] & STILE == STILE, user32.vorn))
        a.schliessen()

    a.laufen(bereit)
    assert gesehen == [(False, True, ANDERES)] and wurzeln[0].zerstoert


def test_halten_die_stile_beim_start_nicht_ist_das_ein_fehler_und_nie_bereit(tk):
    user32, wurzeln = tk
    user32.haelt = False
    with pytest.raises(RuntimeError):
        FensterAnzeige().laufen(lambda: pytest.fail("bereit"))
    assert wurzeln[0].zerstoert


@pytest.mark.parametrize("hat_konsole", [True, False])
def test_warum_nur_neutrales_dasteht_sagt_er_beim_start(tk, monkeypatch, hat_konsole):
    user32, _ = tk
    user32.verbirgt = False
    konsole = an_der_konsole(monkeypatch, Konsole(hat_konsole))
    a, bereit = FensterAnzeige(), []

    def steht():
        bereit.append(konsole.text.count("Bildschirmaufnahmen"))
        a.schliessen()

    if hat_konsole:
        a.laufen(steht)
        assert bereit == [1]
    else:
        with pytest.raises(AnzeigeFehler):
            a.laufen(steht)
        assert bereit == [] and konsole.text == ""


def test_user32_kennt_die_breite_aller_angaben(monkeypatch):
    """Ohne argtypes und restype kürzt ctypes Fenster-Kennungen auf 32 Bit. Es wird nichts gerufen."""
    funktionen = {}

    class Bibliothek:
        def __getattr__(self, name):
            return funktionen.setdefault(name, SimpleNamespace())

    import ctypes
    from ctypes import wintypes
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: Bibliothek(), raising=False)
    anzeige._user32()
    assert all(hasattr(f, "argtypes") and hasattr(f, "restype") for f in funktionen.values())
    verbergen = funktionen["SetWindowDisplayAffinity"]
    assert (verbergen.argtypes, verbergen.restype) == ([wintypes.HWND, wintypes.DWORD], wintypes.BOOL)


def test_schliessen_wartet_auf_keine_sperre():
    """Strg+C unterbricht den Hauptfaden irgendwo, auch mitten im Lesen der Reihe: Eine Sperre dort hielte er selbst."""
    a = FensterAnzeige()
    with a._neu.mutex:
        faden = threading.Thread(target=a.schliessen, daemon=True)
        faden.start()
        faden.join(2)
        assert not faden.is_alive()
    assert a._schritt(0.0) is None
