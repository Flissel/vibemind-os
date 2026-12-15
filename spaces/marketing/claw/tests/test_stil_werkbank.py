import json

import pytest

from spaces.marketing.claw import stil_werkbank, stilprofil

M = "probe-marke"


def _ablage(tmp_path, monkeypatch, teile=None, roh: bytes | None = None):
    ordner = tmp_path / M
    ordner.mkdir(parents=True, exist_ok=True)
    daten = roh if roh is not None else json.dumps({"fassung": 1, "teile": teile or {}}).encode("utf-8")
    (ordner / stilprofil.DATEI).write_bytes(daten)
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))


def _teil(grund="", beschreibung="", saetze=(), hooks=(), fakten=()):
    return {"folien": {"grund_art": grund} if grund else {},
            "ton": {"beschreibung": beschreibung, "saetze": list(saetze)},
            "hooks": list(hooks), "fakten": list(fakten)}


# --- ohne Profil ----------------------------------------------------------------------------------------------

def test_ohne_ablage_leer(monkeypatch):
    monkeypatch.delenv(stilprofil.ENV, raising=False)
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_ohne_profil_leer(tmp_path, monkeypatch):
    monkeypatch.setenv(stilprofil.ENV, str(tmp_path))
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_kaputtes_json_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, roh=b"{kaputt")
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


def test_leere_teile_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil()})
    assert stil_werkbank.schreibvorgabe(M) == ""


def test_lesefehler_wirft_nicht(monkeypatch):
    monkeypatch.setenv(stilprofil.ENV, "x")
    monkeypatch.setattr(stilprofil, "lesen", lambda *a: (_ for _ in ()).throw(RuntimeError("kaputt")))
    assert stil_werkbank.schreibvorgabe(M) == ""
    assert stil_werkbank.grund_art(M) == ""


# --- Ton und Hooks --------------------------------------------------------------------------------------------

def test_schreibvorgabe_mit_ton_und_hooks(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(
        beschreibung="Nahbar und direkt, duzt die Leser.",
        saetze=["Wir packen das gemeinsam an, Schritt für Schritt.", "Bei uns zählt jeder Handgriff im Alltag."],
        hooks=["Was wäre, wenn dein Montag ganz anders beginnt?"])})
    text = stil_werkbank.schreibvorgabe(M)
    assert text.startswith("## Ton der Firma (aus ihren Unterlagen)")
    assert "Nahbar und direkt" in text
    assert "Wir packen das gemeinsam an" in text
    assert "Was wäre, wenn dein Montag" in text
    assert "keine Belege" in text and "nichts daraus erfinden" in text


def test_schreibvorgabe_begrenzt(tmp_path, monkeypatch):
    saetze = [f"Das ist Beispielsatz Nummer {i} aus der Unterlage." for i in range(10)]
    hooks = [f"Hook Nummer {i}: wusstest du das schon?" for i in range(10)]
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(saetze=saetze[:5], hooks=hooks[:5]),
                                    "unt-b.pdf": _teil(saetze=saetze[5:], hooks=hooks[5:])})
    text = stil_werkbank.schreibvorgabe(M)
    assert sum(f"Beispielsatz Nummer {i} " in text for i in range(10)) == stil_werkbank.BEISPIELE_MAX
    assert sum(f"Hook Nummer {i}:" in text for i in range(10)) == stil_werkbank.HOOKS_MAX
    assert len(text) <= stil_werkbank.ABSCHNITT_MAX


def test_schreibvorgabe_zeichengrenze(tmp_path, monkeypatch):
    lang = "wort " * 60
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(beschreibung="kurz und klar",
                                                       saetze=[lang + str(i) for i in range(6)],
                                                       hooks=[lang + "h" + str(i) for i in range(5)])})
    text = stil_werkbank.schreibvorgabe(M)
    assert 0 < len(text) <= stil_werkbank.ABSCHNITT_MAX
    assert "kurz und klar" in text


# --- Grund ----------------------------------------------------------------------------------------------------

def test_grund_art_letzte_unterlage_mit_angabe(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(grund="dunkel"), "unt-b.pdf": _teil(grund="hell"),
                                    "unt-c.pdf": _teil()})
    assert stil_werkbank.grund_art(M) == "hell"


def test_grund_art_ungueltig_leer(tmp_path, monkeypatch):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": {"folien": {"grund_art": "bunt"}}})
    assert stil_werkbank.grund_art(M) == ""


@pytest.mark.parametrize("mandant", ["", "../weg", "Gross"])
def test_ungueltiger_mandant_leer(tmp_path, monkeypatch, mandant):
    _ablage(tmp_path, monkeypatch, {"unt-a.pdf": _teil(grund="hell", hooks=["Ein Hook mit genug Wörtern drin."])})
    assert stil_werkbank.schreibvorgabe(mandant) == ""
    assert stil_werkbank.grund_art(mandant) == ""
