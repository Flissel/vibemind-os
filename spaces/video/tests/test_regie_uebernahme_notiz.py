"""Stand-Notiz der Vorbild-Uebernahme: je Auswahl eine Zeile, ganz neu geschrieben."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from spaces.video.regie.uebernahme.grenzen import AUSWAHLDATEI, KURZNAME
from spaces.video.regie.uebernahme.notiz import NOTIZ, Zeile, notiz_schreiben

JETZT = datetime(2026, 12, 25, 8, 30)


def test_name_ist_kein_kurzname_und_keine_auswahl() -> None:
    assert NOTIZ == "Uebernahme-Stand.md"
    stamm = NOTIZ.removesuffix(".md")
    assert not KURZNAME.fullmatch(stamm) and not AUSWAHLDATEI.fullmatch(NOTIZ)


def test_zeilen(tmp_path: Path) -> None:
    datei = notiz_schreiben(tmp_path, [
        Zeile("muster Nummer 2", "fertig", bauanleitung="Vorbild-muster-2"),
        Zeile("muster Nummer 3", "gescheitert", "Das Video gibt es nicht mehr, oder es ist privat oder gesperrt."),
        Zeile("muster Nummer 4", "wartet", "Zu wenig freier Speicher."),
        Zeile("muster Nummer 5", "läuft"),
        Zeile("Datei ohne passenden Namen", "liegt", "Der Name passt nicht auf <kurzname>-<nummer>.json."),
    ], JETZT)
    assert datei == tmp_path / NOTIZ
    text = datei.read_text(encoding="utf-8")
    assert text.startswith("# Vorbild-Übernahme: Stand\n")
    assert "- muster Nummer 2: fertig, Bauanleitung `Bauanleitungen/Vorbild-muster-2`" in text
    assert ("- muster Nummer 3: gescheitert. Das Video gibt es nicht mehr, oder es ist privat oder gesperrt. "
            "Neu versuchen: im Chat zurücknehmen und neu auswählen.") in text
    assert "- muster Nummer 4: wartet. Zu wenig freier Speicher." in text
    assert "- muster Nummer 5: läuft." in text
    assert "- Datei ohne passenden Namen: bleibt liegen. Der Name passt nicht" in text
    assert "25.12.2026 08:30" in text
    assert [p.name for p in tmp_path.iterdir()] == [NOTIZ]


def test_leer(tmp_path: Path) -> None:
    text = notiz_schreiben(tmp_path, [], JETZT).read_text(encoding="utf-8")
    assert "Keine Auswahl." in text


def test_gleicher_inhalt_wird_nicht_neu_geschrieben(tmp_path: Path) -> None:
    zeilen = [Zeile("muster Nummer 2", "wartet", "Zu wenig freier Speicher.")]
    datei = notiz_schreiben(tmp_path, zeilen, JETZT)
    vorher = datei.read_text(encoding="utf-8")
    notiz_schreiben(tmp_path, zeilen, datetime(2026, 12, 25, 9, 0))
    assert datei.read_text(encoding="utf-8") == vorher
    notiz_schreiben(tmp_path, [Zeile("muster Nummer 2", "läuft")], datetime(2026, 12, 25, 9, 5))
    assert "09:05" in datei.read_text(encoding="utf-8")


def test_fertig_als_skill_entwurf(tmp_path: Path) -> None:
    """Stufe 2: die zweite Form der Zeile „fertig“ fuer ein Erklaervideo."""
    text = notiz_schreiben(tmp_path, [Zeile("muster Nummer 2", "fertig", skill="vb-muster-2")],
                           JETZT).read_text(encoding="utf-8")
    assert ("- muster Nummer 2: fertig: Skill-Entwurf `vb-muster-2` liegt bereit, Bildprüfung und Freigabe stehen "
            "aus.") in text
    assert "Bauanleitung" not in text


@pytest.mark.parametrize("zeile", [Zeile("a\nb", "wartet"), Zeile("a", "wartet", "x\n# Titel"),
                                   Zeile("a", "unbekannt"), Zeile("a", "fertig", bauanleitung="../x"),
                                   Zeile("a", "fertig", skill="../x"), Zeile("a", "fertig", skill="standard"),
                                   Zeile("a", "fertig", skill="vb-muster-2\n# x"),
                                   Zeile("a", "fertig", bauanleitung="Vorbild-muster-2", skill="vb-muster-2")])
def test_nur_eigene_form(tmp_path: Path, zeile: Zeile) -> None:
    with pytest.raises(ValueError):
        notiz_schreiben(tmp_path, [zeile], JETZT)
