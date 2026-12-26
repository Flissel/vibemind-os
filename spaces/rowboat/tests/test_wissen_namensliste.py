"""Tests fuer das Erzeugen der Sperrliste aus Ordner- und Dateinamen (Personen, Firmen)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wissen_suche import namensliste  # noqa: E402
from wissen_suche.namensliste import HAND_MARKE, namen_sammeln, schreiben  # noqa: E402
from wissen_suche.pruefung import gruende, sperrliste_laden  # noqa: E402


@pytest.fixture
def wurzel(tmp_path):
    w = tmp_path / "knowledge"
    for rel in ("People/Erika Muster.md", "People/Team/Jörg Müller-Lüdenscheidt.md", "People/README.md",
                "People/_vorlage.md", "People/bild.png", "companys/Beispiel GmbH/Marke.md",
                "companys/Beispiel GmbH/Notizen/Angebot.md", "companys/acme.md", "Doku/Dienste/Qdrant.md"):
        p = w / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return w


def test_namen_aus_notizen_der_personen_und_ordnern_der_firmen(wurzel):
    namen = namen_sammeln(wurzel, ("People", "companys/"))
    # Notizen direkt und in Unterordnern, Ordner der ersten Ebene; nie README, Vorlagen, Bilder
    # oder Dateien tief in einem Firmenordner (das sind Themen, keine Namen).
    assert namen == {"Erika Muster", "Jörg Müller-Lüdenscheidt", "Team", "Beispiel GmbH", "acme"}


def test_namen_mit_einzelteilen(wurzel):
    namen = namen_sammeln(wurzel, ("People",), teile_ab=5)
    assert {"Erika Muster", "Erika", "Muster", "Müller", "Lüdenscheidt"} <= namen
    assert "Jörg" not in namen and "Team" in namen          # zu kurz fuer ein eigenes Wort; "Team" ist ein Ordner


def test_fehlender_ordner_ist_ein_fehler(wurzel):
    with pytest.raises(FileNotFoundError, match="Personen"):
        namen_sammeln(wurzel, ("Personen",))                 # Schreibfehler duerfen keine leere Liste ergeben


def test_kein_ordner_ausserhalb_des_wissens(wurzel):
    (wurzel.parent / "fremd").mkdir()
    with pytest.raises(ValueError, match="nicht im Wissensordner"):
        namen_sammeln(wurzel, ("../fremd",))


def test_schreiben_nur_fuer_den_besitzer_mit_ausnahmen_und_handteil(wurzel, tmp_path):
    datei = tmp_path / "geheim" / "sperrliste.txt"
    zahlen = schreiben(datei, {"Erika Muster", "Laura", "acme"}, ausnahmen={"laura"})
    assert zahlen == {"eintraege": 2, "ausnahmen": 1, "von_hand": 0}
    assert sperrliste_laden(datei) == frozenset({"erika muster", "acme"})
    if os.name != "nt":
        assert (datei.stat().st_mode & 0o777) == 0o600
    # Was der Betreiber unter der Marke von Hand ergaenzt, bleibt beim naechsten Erzeugen stehen.
    datei.write_text(datei.read_text(encoding="utf-8") + "kundenname\n", encoding="utf-8")
    zahlen = schreiben(datei, {"Erika Muster"}, ausnahmen=set())
    assert zahlen == {"eintraege": 1, "ausnahmen": 0, "von_hand": 1}
    text = datei.read_text(encoding="utf-8")
    assert text.count(HAND_MARKE) == 1
    assert sperrliste_laden(datei) == frozenset({"erika muster", "kundenname"})
    assert "name" in gruende("Mail von Frau Muster, Erika", sperrliste_laden(datei))


def test_von_hand_gibt_nur_zahlen_aus(wurzel, tmp_path, capsys):
    datei = tmp_path / "sperrliste.txt"
    ausnahmen = tmp_path / "ausnahmen.txt"
    ausnahmen.write_text("# Projektnamen\nacme\n", encoding="utf-8")
    code = namensliste.main(["--wissen", str(wurzel), "--ordner", "People,companys", "--nach", str(datei),
                             "--ausnahmen", str(ausnahmen)])
    aus = capsys.readouterr()
    assert code == 0
    assert json.loads(aus.out) == {"eintraege": 4, "ausnahmen": 1, "von_hand": 0,
                                   "je_ordner": {"People": 3, "companys": 2}}
    assert "Erika" not in aus.out + aus.err and "Beispiel" not in aus.out + aus.err


def test_von_hand_ohne_treffer_schreibt_nichts(wurzel, tmp_path, capsys):
    (wurzel / "Leer").mkdir()
    datei = tmp_path / "sperrliste.txt"
    assert namensliste.main(["--wissen", str(wurzel), "--ordner", "Leer", "--nach", str(datei)]) == 1
    assert not datei.exists()                                # eine leere Liste saehe aus wie "geprueft"
