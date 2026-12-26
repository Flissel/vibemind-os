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
                "People/_vorlage.md", "People/bild.png", "People/Anna Beispiel/Gespräch/Verlauf.md",
                "companys/Beispiel GmbH/Marke.md", "companys/Beispiel GmbH/Notizen/Angebot.md", "companys/acme.md",
                "Doku/Dienste/Qdrant.md"):
        p = w / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return w


def test_personen_jede_notiz_und_jeder_ordner_in_jeder_tiefe(wurzel):
    # Ob ein Mensch als Notiz oder als Ordner abgelegt ist, wird nicht geraten: beides zaehlt, in jeder Tiefe.
    # Das sperrt eher zu viel; der Betreiber sieht die Liste durch und nimmt mit Ausnahmen heraus.
    assert namen_sammeln(wurzel, personen=("People",)) == {
        "Erika Muster", "Team", "Jörg Müller-Lüdenscheidt", "Anna Beispiel", "Gespräch", "Verlauf"}


def test_firmen_nur_die_erste_ebene(wurzel):
    # Was tiefer in einem Firmenordner liegt, sind Themen (Angebot, Marke), keine Namen.
    assert namen_sammeln(wurzel, firmen=("companys/",)) == {"Beispiel GmbH", "acme"}


def test_nie_readme_vorlagen_bilder_oder_versteckte_ordner(wurzel):
    (wurzel / "People" / ".obsidian").mkdir()
    (wurzel / "People" / ".obsidian" / "Geheim.md").write_text("x", encoding="utf-8")
    namen = namen_sammeln(wurzel, personen=("People",), firmen=("companys",))
    assert not namen & {"README", "_vorlage", "bild", ".obsidian", "Geheim"}


def test_namen_mit_einzelteilen(wurzel):
    namen = namen_sammeln(wurzel, personen=("People",), teile_ab=5)
    assert {"Erika Muster", "Erika", "Muster", "Müller", "Lüdenscheidt"} <= namen
    assert "Jörg" not in namen                               # zu kurz fuer ein eigenes Wort


def test_fehlender_ordner_ist_ein_fehler(wurzel):
    with pytest.raises(FileNotFoundError, match="Personen"):
        namen_sammeln(wurzel, personen=("Personen",))        # Schreibfehler duerfen keine leere Liste ergeben


def test_kein_ordner_ausserhalb_des_wissens(wurzel):
    (wurzel.parent / "fremd").mkdir()
    with pytest.raises(ValueError, match="nicht im Wissensordner"):
        namen_sammeln(wurzel, firmen=("../fremd",))


def test_schreiben_nur_fuer_den_besitzer_mit_ausnahmen_und_handteil(tmp_path):
    datei = tmp_path / "geheim" / "sperrliste.txt"
    zahlen = schreiben(datei, {"Erika Muster", "Laura", "acme"}, ausnahmen={"laura"})
    assert zahlen == {"eintraege": 2, "ausnahmen": 1, "von_hand": 0, "entfallen": 0}
    assert sperrliste_laden(datei) == frozenset({"erika muster", "acme"})
    if os.name != "nt":
        assert (datei.stat().st_mode & 0o777) == 0o600
    # Was der Betreiber unter der Marke von Hand ergaenzt, bleibt beim naechsten Erzeugen stehen.
    datei.write_text(datei.read_text(encoding="utf-8") + "kundenname\n", encoding="utf-8")
    zahlen = schreiben(datei, {"Erika Muster"}, ausnahmen=set())
    assert zahlen == {"eintraege": 1, "ausnahmen": 0, "von_hand": 1, "entfallen": 1}     # acme war gesperrt, ist es nicht mehr
    assert datei.read_text(encoding="utf-8").count(HAND_MARKE) == 1
    assert sperrliste_laden(datei) == frozenset({"erika muster", "kundenname"})
    assert "name" in gruende("Mail von Frau Muster, Erika", sperrliste_laden(datei))
    # Die Fassung davor bleibt daneben liegen, ebenfalls nur fuer den Besitzer.
    vorher = datei.with_name(datei.name + ".vorher")
    assert sperrliste_laden(vorher) == frozenset({"erika muster", "acme", "kundenname"})
    if os.name != "nt":
        assert (vorher.stat().st_mode & 0o777) == 0o600


def test_fremde_liste_ohne_marke_wird_nicht_ueberschrieben(tmp_path):
    datei = tmp_path / "sperrliste.txt"
    datei.write_text("von hand geschrieben\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Marke"):
        schreiben(datei, {"Erika Muster"}, ausnahmen=set())
    assert datei.read_text(encoding="utf-8") == "von hand geschrieben\n"


def test_unlesbare_liste_wird_nicht_ueberschrieben(tmp_path):
    datei = tmp_path / "sperrliste.txt"
    datei.write_bytes(b"\xff\xfe kaputt \xff\n" + HAND_MARKE.encode() + b"\nkundenname\n")
    with pytest.raises(UnicodeError):
        schreiben(datei, {"Erika Muster"}, ausnahmen=set())      # sonst gingen die Eintraege von Hand still verloren
    assert b"kundenname" in datei.read_bytes()


def test_von_hand_gibt_nur_zahlen_aus(wurzel, tmp_path, capsys):
    datei = tmp_path / "sperrliste.txt"
    ausnahmen = tmp_path / "ausnahmen.txt"
    ausnahmen.write_text("# Projektnamen\nacme\n", encoding="utf-8")
    code = namensliste.main(["--wissen", str(wurzel), "--personen", "People", "--firmen", "companys", "--nach", str(datei),
                             "--ausnahmen", str(ausnahmen)])
    aus = capsys.readouterr()
    assert code == 0
    assert json.loads(aus.out) == {"geschrieben": True, "eintraege": 7, "ausnahmen": 1, "von_hand": 0, "entfallen": 0,
                                   "je_ordner": {"People": 6, "companys": 2}}
    assert "Erika" not in aus.out + aus.err and "Beispiel" not in aus.out + aus.err


def test_von_hand_braucht_mindestens_einen_ordner(wurzel, tmp_path):
    with pytest.raises(SystemExit):
        namensliste.main(["--wissen", str(wurzel), "--nach", str(tmp_path / "s.txt")])


def test_von_hand_ohne_treffer_schreibt_nichts(wurzel, tmp_path, capsys):
    (wurzel / "Leer").mkdir()
    datei = tmp_path / "sperrliste.txt"
    assert namensliste.main(["--wissen", str(wurzel), "--firmen", "Leer", "--nach", str(datei)]) == 1
    assert not datei.exists()                                # eine leere Liste saehe aus wie "geprueft"


def test_lauf_ohne_namen_laesst_eine_vorhandene_liste_stehen(wurzel, tmp_path, capsys):
    # Leerer oder falsch eingehaengter Ordner: die bisherige Liste muss bleiben, sonst waere danach nichts mehr gesperrt.
    datei = tmp_path / "sperrliste.txt"
    assert namensliste.main(["--wissen", str(wurzel), "--personen", "People", "--nach", str(datei)]) == 0
    vorher = datei.read_bytes()
    (wurzel / "Leer").mkdir()
    capsys.readouterr()
    assert namensliste.main(["--wissen", str(wurzel), "--firmen", "Leer", "--nach", str(datei)]) == 1
    assert datei.read_bytes() == vorher
    assert json.loads(capsys.readouterr().out)["geschrieben"] is False


def test_ein_leerer_ordner_unter_mehreren_schreibt_nichts(wurzel, tmp_path, capsys):
    (wurzel / "Leer").mkdir()
    datei = tmp_path / "sperrliste.txt"
    assert namensliste.main(["--wissen", str(wurzel), "--personen", "People", "--firmen", "Leer", "--nach", str(datei)]) == 1
    assert not datei.exists()
    aus = json.loads(capsys.readouterr().out)
    assert aus["geschrieben"] is False and aus["je_ordner"] == {"People": 6, "Leer": 0}


def test_liste_schrumpft_nicht_still_um_mehr_als_die_haelfte(tmp_path):
    datei = tmp_path / "sperrliste.txt"
    viele = {f"Person Nummer{i}" for i in range(12)}
    schreiben(datei, viele, ausnahmen=set())
    vorher = datei.read_bytes()
    with pytest.raises(ValueError, match="mehr als die Haelfte"):
        schreiben(datei, {"Person Nummer1", "Person Nummer2"}, ausnahmen=set())
    assert datei.read_bytes() == vorher
    zahlen = schreiben(datei, {"Person Nummer1", "Person Nummer2"}, ausnahmen=set(), weniger_erlaubt=True)
    assert zahlen["eintraege"] == 2 and zahlen["entfallen"] == 10


def test_von_hand_meldet_das_schrumpfen_und_schreibt_nichts(wurzel, tmp_path, capsys):
    datei = tmp_path / "sperrliste.txt"
    schreiben(datei, {f"Person Nummer{i}" for i in range(12)}, ausnahmen=set())
    vorher = datei.read_bytes()
    assert namensliste.main(["--wissen", str(wurzel), "--firmen", "companys", "--nach", str(datei)]) == 1
    assert datei.read_bytes() == vorher
    aus = capsys.readouterr()
    assert json.loads(aus.out)["geschrieben"] is False and "Nummer" not in aus.out + aus.err
    assert namensliste.main(["--wissen", str(wurzel), "--firmen", "companys", "--nach", str(datei), "--weniger-erlaubt"]) == 0
