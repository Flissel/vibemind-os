"""Die Fachquellen eines Auftrags laden: alle genannten vollstaendig, oder ein Abbruch, der jede untaugliche nennt.

Kein Modell, kein Netz: Ablage und Markenordner liegen in ``tmp_path``.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from spaces.marketing.claw import markenwissen
from spaces.video.regie.skills import ablage as ablage_modul
from spaces.video.regie.skills.fachquelle import ORDNER, lesen
from spaces.video.regie.skills.quellenregister import Eintrag, eintragen
from spaces.video.regie.werkzeuge.fachquellen import ANZAHL_MAX, GESAMT_MAX, laden
from spaces.video.regie.werkzeuge.lauf import LaufFehler

KOPF = ("---\ntitel: Leitfaden Beispiel 2024\nherausgeber: Muster GmbH\njahr: 2024\nkennung: MU-1\nadresse:\n"
        "abgerufen_am: 2026-12-28\numfang: volltext\n---\n")
TEXT = "# Kapitel 1\n\nEine Übergabe dauert höchstens 15 Minuten.\n"
PRUEFER = "Muster Prüfer"
Quellen = Callable[..., None]


@pytest.fixture(autouse=True)
def ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Ablage und Markenordner aus der Umgebung liegen in ``tmp_path``; die echten werden nie beruehrt."""
    ort = tmp_path / "ablage"
    ort.mkdir()
    (tmp_path / "companys" / "firma-a" / "Fachquellen").mkdir(parents=True)
    monkeypatch.setenv(ablage_modul.ABLAGE_VAR, str(ort))
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "companys"))
    return ort


@pytest.fixture
def firma(tmp_path: Path) -> Path:
    return tmp_path / "companys" / "firma-a"


@pytest.fixture
def quellen(firma: Path) -> Quellen:
    """Dateien mit gueltigem Kopf anlegen und eintragen, ausser denen in ``ohne_eintrag``."""
    def anlegen(texte: dict[str, str], ohne_eintrag: tuple[str, ...] = ()) -> None:
        for name, text in texte.items():
            (firma / name).write_bytes((KOPF + text).encode("utf-8"))
            if name not in ohne_eintrag:
                eintragen("firma-a", name, PRUEFER, heute=date(2026, 12, 28),
                          erwartet=lesen("firma-a", name).pruefsumme)

    return anlegen


def _namen(anzahl: int) -> tuple[str, ...]:
    return tuple(f"Fachquellen/teil-{nr:02}.md" for nr in range(1, anzahl + 1))


def _fehler(namen: tuple[str, ...], mandant: str = "firma-a") -> str:
    with pytest.raises(LaufFehler) as fehler:
        laden(mandant, namen)
    return str(fehler.value)


def test_alle_genannten_vollstaendig_in_der_reihenfolge_des_auftrags(quellen: Quellen) -> None:
    quellen({"Fachquellen/b.md": "B " * 9_000, "Fachquellen/a.md": TEXT, "Fachquellen/kontakt-verlauf.md": TEXT})
    namen = ("Fachquellen/b.md", "Fachquellen/kontakt-verlauf.md", "Fachquellen/a.md")
    geladen = laden("firma-a", namen)
    assert tuple(g.quelle.name for g in geladen) == namen
    assert geladen[0].quelle.text.strip() == ("B " * 9_000).strip()
    assert [g.eintrag for g in geladen] == [Eintrag(g.quelle.pruefsumme, PRUEFER, "2026-12-28") for g in geladen]


def test_jede_untaugliche_quelle_wird_genannt_und_keine_faellt_still_weg(quellen: Quellen) -> None:
    quellen({"Fachquellen/gut.md": TEXT, "Fachquellen/ohne.md": TEXT}, ohne_eintrag=("Fachquellen/ohne.md",))
    with pytest.raises(LaufFehler) as fehler:
        laden("firma-a", ("Fachquellen/gut.md", "Fachquellen/ohne.md", "Fachquellen/fehlt.md"))
    assert "Fachquellen/ohne.md" in str(fehler.value) and "Fachquellen/fehlt.md" in str(fehler.value)
    assert "Fachquellen/gut.md" not in str(fehler.value)


def test_jeder_grund_steht_in_einem_eigenen_satz(quellen: Quellen, firma: Path) -> None:
    """Geaendert, zu lang, ohne Kopf und mit ungueltigem Namen: ein Abbruch nennt alle vier."""
    quellen({"Fachquellen/anders.md": TEXT, "Fachquellen/lang.md": TEXT, "Fachquellen/kopf.md": TEXT})
    (firma / "Fachquellen/anders.md").write_bytes((KOPF + TEXT + "\n").encode("utf-8"))
    (firma / "Fachquellen/lang.md").write_bytes((KOPF + "a" * 20_000).encode("utf-8"))
    (firma / "Fachquellen/kopf.md").write_bytes(TEXT.encode("utf-8"))
    text = _fehler(("Fachquellen/anders.md", "Fachquellen/lang.md", "Fachquellen/kopf.md", "Marke.md"))
    for satz in ("Fachquellen/anders.md hat sich seit der Prüfung geändert.", "Fachquellen/lang.md hat 20.",
                 "Fachquellen/kopf.md braucht oben einen Kopf", "'Marke.md' ist kein gültiger Name"):
        assert satz in text, satz


def test_lange_ungueltige_namen_bleiben_unterscheidbar(quellen: Quellen) -> None:
    """Der Satz zeigt nur den Anfang eines ungueltigen Namens; gleich beginnende duerfen nicht zu einem werden."""
    quellen({"Fachquellen/gut.md": TEXT})
    gleich = "Fachquellen/" + "a" * 60
    text = _fehler((f"{gleich}/eins.md", "Fachquellen/gut.md", f"{gleich}/zwei.md"))
    assert text.count("ist kein gültiger Name") == 2
    assert "Nr. 1 im Auftrag: " in text and "Nr. 3 im Auftrag: " in text and "Nr. 2" not in text


def test_zusammen_zu_lang_nennt_jede_mit_ihrer_laenge(quellen: Quellen) -> None:
    namen = _namen(4)
    texte = {name: "a" * (16_000 + nr) for nr, name in enumerate(namen)}
    quellen(texte)
    text = _fehler(namen)
    for nr, name in enumerate(namen):                      # dazu je zwei Anfuehrungszeichen der JSON-Schreibweise
        assert f"{name} mit 16.00{nr + 2}" in text
    assert "64.014" in text and "60.000" in text
    assert len(laden("firma-a", namen[:3])) == 3


def test_die_summe_zaehlt_in_json_schreibweise(quellen: Quellen) -> None:
    namen = _namen(3)
    quellen({name: '"' * 19_000 for name in namen})
    text = _fehler(namen)
    assert all(f"{name} mit 38.002" in text for name in namen) and "114.006" in text
    assert len(laden("firma-a", namen[:1])) == 1


def test_die_grenze_selbst_ist_noch_erlaubt(quellen: Quellen) -> None:
    namen = _namen(4)
    texte = dict.fromkeys(namen, "a" * 14_998)
    quellen(texte)
    assert sum(len(json.dumps(t, ensure_ascii=False)) for t in texte.values()) == GESAMT_MAX == 60_000
    assert len(laden("firma-a", namen)) == 4
    quellen({namen[3]: "a" * 14_999})
    assert "60.001" in _fehler(namen)


def test_hoechstens_zehn(quellen: Quellen) -> None:
    namen = _namen(11)
    quellen(dict.fromkeys(namen, TEXT))
    assert ANZAHL_MAX == 10 and len(laden("firma-a", namen[:10])) == 10
    text = _fehler(namen)
    assert "11 Fachquellen" in text and "höchstens 10" in text


def test_ohne_ablage(quellen: Quellen, monkeypatch: pytest.MonkeyPatch) -> None:
    quellen({"Fachquellen/a.md": TEXT, "Fachquellen/b.md": TEXT})
    monkeypatch.delenv(ablage_modul.ABLAGE_VAR)
    text = _fehler(("Fachquellen/a.md", "Fachquellen/fehlt.md", "Fachquellen/b.md"))
    assert text.count(f"Keine Ablage: {ablage_modul.ABLAGE_VAR} fehlt") == 1      # einmal, nicht je Datei
    assert "Fachquellen/fehlt.md" in text


def test_kaputtes_register_ist_kein_leeres(quellen: Quellen, ablage: Path) -> None:
    quellen({"Fachquellen/a.md": TEXT})
    ablage_modul.fachquellen_datei(ablage).write_text("{", encoding="utf-8")
    text = _fehler(("Fachquellen/a.md",))
    assert "Das Quellenregister ist nicht lesbar: " in text and "steht nicht im" not in text


def test_unbekannter_markenordner(quellen: Quellen) -> None:
    quellen({"Fachquellen/a.md": TEXT})
    text = _fehler(("Fachquellen/a.md",), mandant="firma-b")
    assert "Fachquellen/a.md" in text and "'firma-b' gibt es keinen Markenordner" in text


def test_markenwissen_sperrt_genau_diesen_ordner() -> None:
    assert markenwissen._FACHQUELLEN == ORDNER.casefold()
