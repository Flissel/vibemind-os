"""Modellaufrufe je Lauf, abgelesen aus dem Protokoll des Vermittlers und der Ablage."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from spaces.entwurf.ablage import Ablage
from spaces.entwurf.tests.test_vermittler import ECHT, anfrage, einfach, ziel
from spaces.entwurf.umgebung import aufrufe_zaehlen as az
from spaces.entwurf.umgebung import vermittler

BEGINN = 1_800_000_000.0


def zeile(nach: float, rest: str = "POST /v1/messages 200") -> str:
    return f"vermittler: {datetime.fromtimestamp(BEGINN + nach, timezone.utc):%Y-%m-%dT%H:%M:%SZ} {rest}\n"


class Uhr:
    jetzt = BEGINN

    def __call__(self) -> float:
        return self.jetzt


@pytest.fixture
def ablage(tmp_path):
    uhr = Uhr()
    return Ablage(tmp_path / "daten", uhr), uhr


def lauf(ablage, uhr, von, bis, lauf_id="r"):
    auftrag, _ = ablage.anlegen("Geheimer Titel", "b", "", "ideen", str(von))
    uhr.jetzt = BEGINN + von
    ablage.beginnen(auftrag.kennung)
    ablage.merken(auftrag.kennung, lauf_id=lauf_id)
    if bis is not None:
        uhr.jetzt = BEGINN + bis
        ablage.beenden(auftrag.kennung, "fertig", fassung=1)
    return auftrag.kennung


def zahlen(ablage, text):
    return {l.kennung: z for l, z in az.zaehlen(az.zeilen_lesen(text), az.laeufe_lesen(ablage.daten / "auftraege.sqlite"))}


def test_zaehlt_je_lauf_und_trennt_fehler_nachzuegler_und_vorabfragen(ablage):
    a, b = lauf(*ablage, 10.7, 100), lauf(*ablage, 200, 300)
    text = "".join([
        zeile(0, "gestartet"), zeile(5),  # vor dem ersten Lauf: gehoert zu keinem
        "effective run sink { kind: 'none' }\n",
        zeile(10.9), zeile(50, "POST /v1/messages 529"), zeile(60, "POST /v1/messages/count_tokens 200"),
        zeile(61, "GET /v1/models 403"), zeile(62, "Strom abgebrochen: TimeoutError"), zeile(150),
        zeile(200), zeile(300),
    ])
    assert zahlen(ablage[0], text) == {a: az.Zahl(3, 1, 1, 1, True), b: az.Zahl(2, 0, 0, 0, True)}


def test_laufender_auftrag_und_auftrag_ohne_lauf(ablage):
    lauf(*ablage, 1, 2, lauf_id="")
    offen = lauf(*ablage, 10, None)
    assert zahlen(ablage[0], zeile(0, "gestartet") + zeile(11)) == {offen: az.Zahl(1, 0, 0, 0, True)}


@pytest.mark.parametrize("text", ["", zeile(50), "vermittler: POST /v1/messages 200\n"], ids=["leer", "zu spaet", "ohne Zeit"])
def test_protokoll_ohne_den_beginn_gilt_als_unvollstaendig(ablage, text):
    kennung = lauf(*ablage, 10, 100)
    assert zahlen(ablage[0], text)[kennung].vollstaendig is False


def test_liest_was_der_vermittler_wirklich_schreibt(capfd):
    with ziel(einfach) as (port, _):
        anfrage(port)
        anfrage(port, weg="/v1/messages/count_tokens?beta=true")
        anfrage(port, "GET", "/v1/models")
    zeilen = az.zeilen_lesen(capfd.readouterr().err)
    assert [(z.weg, z.status) for z in zeilen] == [("/v1/messages", 200), ("/v1/messages/count_tokens", 200), ("", 0)]
    assert abs(zeilen[0].zeit - datetime.now().timestamp()) < 60


def test_der_vermittler_schreibt_beim_start_eine_zeile(tmp_path, monkeypatch, capfd):
    """Ohne sie saehe ein Lauf ohne Aufruf aus wie ein fehlendes Protokoll."""
    datei = tmp_path / "schluessel"
    datei.write_text(ECHT, encoding="ascii")
    monkeypatch.setattr("sys.argv", ["vermittler.py", "--schluessel", str(datei)])
    monkeypatch.setattr(vermittler, "bauen", lambda *_: SimpleNamespace(serve_forever=lambda: None))
    assert vermittler.main() == 0
    [zeile_] = az.zeilen_lesen(capfd.readouterr().err)
    assert zeile_.weg == ""


def test_befehl_nennt_zahlen_aber_keinen_titel(ablage, tmp_path, capsys):
    kennung = lauf(*ablage, 10, 100)
    protokoll = tmp_path / "werkzeug.log"
    protokoll.write_bytes(b"\xff\xfe kaputt\n" + zeile(0, "gestartet").encode() + zeile(20).encode())
    daten = ablage[0].daten
    vorher = (daten / "auftraege.sqlite").read_bytes()
    assert az.main([str(protokoll), "--daten", str(daten)]) == 0
    aus = capsys.readouterr().out
    assert kennung in aus and "90 s: 1 Aufrufe, davon 0 ohne Erfolg und 0 nach dem Ende; 0 Vorabfragen" in aus
    assert "Titel" not in aus and "UNVOLLSTAENDIG" not in aus
    assert (daten / "auftraege.sqlite").read_bytes() == vorher


def test_fehlende_dateien_legen_nichts_an(tmp_path, capsys):
    protokoll = tmp_path / "werkzeug.log"
    protokoll.write_text("", encoding="utf-8")
    assert az.main([str(protokoll), "--daten", str(tmp_path / "fehlt")]) == 2
    assert az.main([str(tmp_path / "fehlt.log"), "--daten", str(tmp_path)]) == 2
    assert not (tmp_path / "fehlt").exists() and not (tmp_path / "auftraege.sqlite").exists()
    assert str(tmp_path) not in capsys.readouterr().err
