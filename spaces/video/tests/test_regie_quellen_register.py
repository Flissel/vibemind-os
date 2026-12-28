"""Fachquellen lesen, Quellenregister und Befehl des Betreibers.

Kein Modell, kein Netz: Ablage und Markenordner liegen in ``tmp_path``, der Befehl laeuft ueber ``main`` mit
nachgebildetem Terminal.
"""
from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from spaces.marketing.claw.werkbank_grenzen import BELEG_QUELLE_MAX
from spaces.video.regie.skills import ablage as ablage_modul
from spaces.video.regie.skills import quellen_befehl, quellenregister
from spaces.video.regie.skills.fachquelle import (FELDER, NAME_MAX, ZEICHEN_MAX, Fachquelle, FachquelleFehler, lesen,
                                                  name_gueltig)
from spaces.video.regie.skills.quellenregister import (Eintrag, RegisterFehler, eintrag_fuer, eintragen,
                                                       register_lesen, zuruecknehmen)

REGIE = Path(__file__).resolve().parents[1] / "regie"
NAME = "Fachquellen/leitfaden-1.md"
PRUEFER = "Muster Prüfer"
HEUTE = date(2026, 12, 28)
KOPF = {"titel": "Leitfaden Beispiel 2024", "herausgeber": "Muster GmbH", "jahr": "2024", "kennung": "MU-1",
        "adresse": "", "abgerufen_am": "2026-12-28", "umfang": "volltext"}
TEXT = "# Kapitel 1\n\nEine Übergabe dauert höchstens 15 Minuten.\n"


def inhalt(text: str = TEXT, **kopf: str | None) -> str:
    felder = {**KOPF, **kopf}
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in felder.items() if v is not None) + "---\n" + text


@pytest.fixture(autouse=True)
def ablage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Ablage und Markenordner aus der Umgebung liegen in ``tmp_path``; die echten werden nie beruehrt."""
    ort = tmp_path / "ablage"
    ort.mkdir()
    (tmp_path / "companys" / "firma-a").mkdir(parents=True)
    monkeypatch.setenv(ablage_modul.ABLAGE_VAR, str(ort))
    monkeypatch.setenv("ROWBOAT_WISSEN_ORDNER", str(tmp_path / "companys"))
    return ort


@pytest.fixture
def firma(tmp_path: Path) -> Path:
    return tmp_path / "companys" / "firma-a"


@pytest.fixture
def pfad(firma: Path) -> Path:
    return firma / NAME


@pytest.fixture
def datei(firma: Path) -> Callable[..., Fachquelle]:
    def schreiben(name: str = NAME, text: str = TEXT, **kopf: str | None) -> Fachquelle:
        ziel = firma / name
        ziel.parent.mkdir(exist_ok=True)
        ziel.write_bytes(inhalt(text, **kopf).encode("utf-8"))
        return lesen("firma-a", name)

    return schreiben


@pytest.fixture
def eingetragen(datei: Callable[..., Fachquelle]) -> Eintrag:
    return eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=datei(NAME).pruefsumme)


def _register(ablage: Path) -> Path:
    return ablage_modul.fachquellen_datei(ablage)


def _verknuepfen(link: Path, ziel: Path) -> None:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(ziel), str(link))
    else:
        os.symlink(ziel, link, target_is_directory=True)


# --- Fachquelle lesen -------------------------------------------------------------------------


def test_lesen_trennt_kopf_und_text(datei: Callable[..., Fachquelle], pfad: Path) -> None:
    quelle = datei(NAME, adresse="Musterweg: Regal 3")
    assert quelle.name == NAME and quelle.text == TEXT
    assert quelle.kopf == {**KOPF, "adresse": "Musterweg: Regal 3"} and tuple(quelle.kopf) == FELDER
    assert quelle.zeichen == len(inhalt(adresse="Musterweg: Regal 3"))
    assert quelle.pruefsumme == hashlib.sha256(pfad.read_bytes()).hexdigest()
    # unter Windows gespeichert (BOM, CRLF): derselbe Text, aber eine andere Pruefsumme
    pfad.write_bytes(b"\xef\xbb\xbf" + pfad.read_bytes().replace(b"\n", b"\r\n"))
    anders = lesen("firma-a", NAME)
    assert (anders.text, anders.kopf) == (quelle.text, quelle.kopf) and anders.pruefsumme != quelle.pruefsumme


def test_pruefsumme_und_text_stammen_aus_einem_lesen(datei: Callable[..., Fachquelle], pfad: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    datei(NAME)
    echt, geoeffnet = Path.open, []

    def zaehlen(selbst: Path, *args: object, **kwargs: object) -> object:
        if selbst.name == pfad.name:
            geoeffnet.append(selbst)
        return echt(selbst, *args, **kwargs)                               # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", zaehlen)
    lesen("firma-a", NAME)
    assert len(geoeffnet) == 1


@pytest.mark.parametrize("name", ["Fachquellen/../Marke.md", "Marke.md", "Fachquellen/a/b.md", "Fachquellen/x.pdf",
                                  "Fachquellen/a\\b.md", "Fachquellen\\a.md", "Fachquellen/a..b.md", "Fachquellen/.md",
                                  "Fachquellen/", "fachquellen/a.md", "/Fachquellen/a.md", "Fachquellen/a\n.md",
                                  "Fachquellen/a\u202eb.md", "Fachquellen/a\u2028b.md", "Fachquellen/a.md\n", "",
                                  None, 7])
def test_kein_name(name: object) -> None:
    assert name_gueltig(name) is False
    with pytest.raises(FachquelleFehler):
        lesen("firma-a", name)                                             # type: ignore[arg-type]


def test_namen() -> None:
    for name in (NAME, "Fachquellen/notiz-verlauf.md", "Fachquellen/kontakt.txt", "Fachquellen/Übergabe 2.md"):
        assert name_gueltig(name) is True, name
    assert NAME_MAX == BELEG_QUELLE_MAX
    lang = "Fachquellen/" + "a" * (NAME_MAX - len("Fachquellen/.md")) + ".md"
    assert len(lang) == NAME_MAX and name_gueltig(lang) and not name_gueltig("Fachquellen/a" + lang[12:])


def test_datei_nur_in_genau_dieser_schreibweise(datei: Callable[..., Fachquelle], firma: Path) -> None:
    datei(NAME)
    for name in ("Fachquellen/Leitfaden-1.md", "Fachquellen/fehlt.md"):
        with pytest.raises(FachquelleFehler, match=name):
            lesen("firma-a", name)
    # ein zweiter Datenstrom derselben Datei (Windows) ist kein Eintrag im Verzeichnis
    with pytest.raises(FachquelleFehler, match="versteckt"):
        lesen("firma-a", f"{NAME}:versteckt.md")
    (firma / "Fachquellen" / "ordner.md").mkdir()
    with pytest.raises(FachquelleFehler, match="ordner.md"):
        lesen("firma-a", "Fachquellen/ordner.md")
    with pytest.raises(FachquelleFehler, match=NAME):
        lesen("firma-b", NAME)                                             # kein Markenordner


def test_verknuepfter_ordner_gilt_nicht(datei: Callable[..., Fachquelle], firma: Path, tmp_path: Path) -> None:
    datei(NAME)
    fremd = tmp_path / "companys" / "firma-b"
    fremd.mkdir()
    _verknuepfen(fremd / "Fachquellen", firma / "Fachquellen")
    with pytest.raises(FachquelleFehler, match=f"{NAME}.*Verknüpfung"):
        lesen("firma-b", NAME)


def test_verknuepfte_datei_gilt_nicht(datei: Callable[..., Fachquelle], firma: Path, tmp_path: Path) -> None:
    datei(NAME)
    anderswo = tmp_path / "anderswo.md"
    anderswo.write_text(inhalt(), encoding="utf-8")
    try:
        os.symlink(anderswo, firma / "Fachquellen" / "link.md")
    except OSError:
        pytest.skip("Die Plattform erlaubt hier keinen Link auf eine Datei.")
    with pytest.raises(FachquelleFehler, match="link.md.*Verknüpfung"):
        lesen("firma-a", "Fachquellen/link.md")


def test_kopf_allein_genuegt_nicht(datei: Callable[..., Fachquelle]) -> None:
    with pytest.raises(FachquelleFehler, match="geprueft_von"):
        datei(NAME, geprueft_von=PRUEFER)


@pytest.mark.parametrize("feld", FELDER)
def test_fehlendes_kopffeld_wird_genannt(datei: Callable[..., Fachquelle], feld: str) -> None:
    with pytest.raises(FachquelleFehler, match=f"{NAME}.*{feld}"):
        datei(NAME, **{feld: None})


@pytest.mark.parametrize("kopf,wort", [({"umfang": "teilweise"}, "umfang"), ({"jahr": "24"}, "jahr"),
                                       ({"jahr": "٢٠٢٤"}, "jahr"), ({"kennung": "", "adresse": ""}, "kennung"),
                                       ({"titel": ""}, "titel"), ({"herausgeber": " "}, "herausgeber"),
                                       ({"abgerufen_am": "28.12.2026"}, "abgerufen_am"),
                                       ({"abgerufen_am": "2026-02-30"}, "abgerufen_am")])
def test_kopf_mit_falschem_wert(datei: Callable[..., Fachquelle], kopf: dict[str, str], wort: str) -> None:
    with pytest.raises(FachquelleFehler, match=f"{NAME}.*{wort}"):
        datei(NAME, **kopf)


@pytest.mark.parametrize("feld", FELDER)
def test_kopfwert_hat_eine_hoechstlaenge(datei: Callable[..., Fachquelle], feld: str) -> None:
    grenze = 500 if feld in ("titel", "herausgeber", "adresse") else 200
    with pytest.raises(FachquelleFehler, match=f"^{NAME}: {feld} hat {grenze + 1} Zeichen, .* höchstens {grenze}"):
        datei(NAME, **{feld: "a" * (grenze + 1)})
    if feld in ("titel", "herausgeber", "kennung", "adresse"):
        assert datei(NAME, **{feld: "a" * grenze}).kopf[feld] == "a" * grenze


@pytest.mark.parametrize("roh", [TEXT, "\n" + inhalt(), inhalt().replace("---\n# ", "# "),
                                 inhalt().replace("jahr: 2024", "jahr: 2024\njahr: 2023"),
                                 inhalt().replace("jahr: 2024", "jahr: 2024\nohne Doppelpunkt"),
                                 "", "---\n---\n" + TEXT])
def test_kopf_mit_falscher_form(datei: Callable[..., Fachquelle], pfad: Path, roh: str) -> None:
    datei(NAME)
    pfad.write_text(roh, encoding="utf-8")
    with pytest.raises(FachquelleFehler, match=NAME):
        lesen("firma-a", NAME)


def test_grenze_der_zeichen_samt_kopf(datei: Callable[..., Fachquelle]) -> None:
    platz = ZEICHEN_MAX - len(inhalt(""))
    assert datei(NAME, "ä" * platz).zeichen == ZEICHEN_MAX == 20_000
    with pytest.raises(FachquelleFehler, match=r"20\.001.*20\.000"):
        datei(NAME, "ä" * (platz + 1))


def test_riesige_datei_wird_nicht_ganz_gelesen(datei: Callable[..., Fachquelle]) -> None:
    with pytest.raises(FachquelleFehler, match=f"{NAME}.*größer"):
        datei(NAME, "a" * 3_000_000)


def test_leerer_text_und_ungueltiges_utf8(datei: Callable[..., Fachquelle], pfad: Path) -> None:
    assert datei(NAME, "x" * 15).text == "x" * 15
    with pytest.raises(FachquelleFehler, match="leer"):
        datei(NAME, "\n" + "x" * 14 + "\n\n")
    pfad.write_bytes(inhalt().encode("latin-1"))
    with pytest.raises(FachquelleFehler, match=f"{NAME}.*UTF-8"):
        lesen("firma-a", NAME)


# --- Register ---------------------------------------------------------------------------------


def test_eintragen_macht_die_datei_zur_fachquelle(datei: Callable[..., Fachquelle], ablage: Path) -> None:
    quelle = datei(NAME)
    assert register_lesen() == {} and not _register(ablage).exists()
    assert eintrag_fuer("firma-a", quelle) == (None, f"{NAME} steht nicht im Quellenregister.")
    eintrag = eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)
    assert eintrag == Eintrag(quelle.pruefsumme, PRUEFER, "2026-12-28")
    assert eintrag_fuer("firma-a", quelle) == (eintrag, None)
    assert eintrag_fuer("firma-b", quelle)[0] is None
    assert json.loads(_register(ablage).read_text(encoding="utf-8")) == {"version": 1, "quellen": {"firma-a": {
        NAME: {"pruefsumme": quelle.pruefsumme, "geprueft_von": PRUEFER, "datum": "2026-12-28"}}}}
    assert [p.name for p in ablage.iterdir()] == ["fachquellen.json"]             # keine Zwischendatei bleibt


@pytest.mark.parametrize("anhang", [b" ", b"\n", b"\r"])
def test_ein_byte_mehr_und_der_eintrag_gilt_nicht(pfad: Path, eingetragen: Eintrag, anhang: bytes) -> None:
    pfad.write_bytes(pfad.read_bytes() + anhang)
    eintrag, grund = eintrag_fuer("firma-a", lesen("firma-a", NAME))
    assert eintrag is None and grund == f"{NAME} hat sich seit der Prüfung geändert."


def test_eintragen_laesst_die_anderen_stehen(datei: Callable[..., Fachquelle], eingetragen: Eintrag) -> None:
    zweite = "Fachquellen/leitfaden-2.txt"
    neu = eintragen("firma-a", zweite, "  Zweiter Prüfer ", heute=HEUTE, erwartet=datei(zweite).pruefsumme)
    assert neu.geprueft_von == "Zweiter Prüfer"
    assert register_lesen() == {"firma-a": {NAME: eingetragen, zweite: neu}}
    assert zuruecknehmen("firma-a", NAME) is True and register_lesen() == {"firma-a": {zweite: neu}}
    assert zuruecknehmen("firma-a", NAME) is False and zuruecknehmen("firma-b", zweite) is False
    assert zuruecknehmen("firma-a", zweite) is True and register_lesen() == {}


def test_erwartet_muss_passen(datei: Callable[..., Fachquelle], ablage: Path) -> None:
    datei(NAME)
    for erwartet in ("0" * 64, "", None):
        with pytest.raises(RegisterFehler, match="geändert|Prüfsumme"):
            eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=erwartet)    # type: ignore[arg-type]
    assert not _register(ablage).exists()


@pytest.mark.parametrize("pruefer", ["", "x", " x ", "x" * 101, "Muster\nPrüfer", "Muster\x1b[8m", None])
def test_pruefer_ist_eine_kurze_zeile(datei: Callable[..., Fachquelle], ablage: Path, pruefer: object) -> None:
    quelle = datei(NAME)
    with pytest.raises(RegisterFehler, match="geprueft_von"):
        eintragen("firma-a", NAME, pruefer, heute=HEUTE, erwartet=quelle.pruefsumme)   # type: ignore[arg-type]
    assert not _register(ablage).exists()


def test_eintragen_nur_fuer_eine_marke(datei: Callable[..., Fachquelle], ablage: Path, firma: Path) -> None:
    quelle = datei(NAME)
    firma.rename(firma.with_name("allgemein"))
    for marke in ("allgemein", "../firma-a", "", None):
        with pytest.raises(RegisterFehler, match="Marke"):
            eintragen(marke, NAME, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)   # type: ignore[arg-type]
    assert not _register(ablage).exists()


def _form(**eintrag: object) -> str:
    gut = {"pruefsumme": "0" * 64, "geprueft_von": PRUEFER, "datum": "2026-12-28"}
    return json.dumps({"version": 1, "quellen": {"firma-a": {NAME: {**gut, **eintrag}}}})


@pytest.mark.parametrize("roh", [
    "{", "[]", "", '{"version": 2, "quellen": {}}', '{"version": true, "quellen": {}}', '{"version": 1}',
    '{"version": 1, "quellen": []}', '{"version": 1, "quellen": {}, "mehr": 1}',
    '{"version": 1, "quellen": {}, "quellen": {}}', '{"version": 1, "quellen": {"firma-a": 7}}',
    '{"version": 1, "quellen": {"../x": {}}}', _form().replace(NAME, "Marke.md"), _form(mehr=1),
    _form(pruefsumme="0" * 63), _form(pruefsumme="A" * 64), _form(datum="28.12.2026"), _form(geprueft_von="x"),
    _form(geprueft_von="a\nb"),
    pytest.param(_form() + " " * quellenregister.REGISTER_MAX_BYTES, id="zu-gross")])
def test_kaputtes_register_wirft_und_bleibt(datei: Callable[..., Fachquelle], ablage: Path, roh: str) -> None:
    quelle = datei(NAME)
    _register(ablage).write_text(roh, encoding="utf-8")
    vorher = _register(ablage).read_bytes()
    for aufruf in (register_lesen, lambda: eintrag_fuer("firma-a", quelle), lambda: zuruecknehmen("firma-a", NAME),
                   lambda: eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)):
        with pytest.raises(RegisterFehler, match="Das Quellenregister ist nicht lesbar: ") as fehler:
            aufruf()
        assert "Freigaben" not in str(fehler.value)
    assert _register(ablage).read_bytes() == vorher


def test_register_nur_als_echte_datei_in_dieser_schreibweise(ablage: Path, tmp_path: Path) -> None:
    (ablage / "Fachquellen.json").write_text('{"version": 1, "quellen": {}}', encoding="utf-8")
    with pytest.raises(RegisterFehler, match="Schreibweise"):
        register_lesen()
    (ablage / "Fachquellen.json").unlink()
    (tmp_path / "anderswo").mkdir()
    _verknuepfen(_register(ablage), tmp_path / "anderswo")
    with pytest.raises(RegisterFehler, match="Verknüpfung"):
        register_lesen()


def test_ohne_ablage(datei: Callable[..., Fachquelle], monkeypatch: pytest.MonkeyPatch) -> None:
    quelle = datei(NAME)
    monkeypatch.delenv(ablage_modul.ABLAGE_VAR)
    for aufruf in (register_lesen, lambda: eintrag_fuer("firma-a", quelle), lambda: zuruecknehmen("firma-a", NAME),
                   lambda: eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)):
        with pytest.raises(RegisterFehler, match=ablage_modul.ABLAGE_VAR):
            aufruf()


def test_zwei_schreiber_verlieren_keinen_eintrag(datei: Callable[..., Fachquelle], ablage: Path,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """Zwischen Lesen und Ersetzen schreibt ein anderer: sein Eintrag bleibt, der eigene wird abgelehnt."""
    zweite = "Fachquellen/leitfaden-2.md"
    erste_quelle, zweite_quelle = datei(NAME), datei(zweite)
    echt = quellenregister.tempfile.mkstemp

    def dazwischen(*args: object, **kwargs: object) -> object:
        monkeypatch.setattr(quellenregister.tempfile, "mkstemp", echt)
        eintragen("firma-a", zweite, PRUEFER, heute=HEUTE, erwartet=zweite_quelle.pruefsumme)
        return echt(*args, **kwargs)                                       # type: ignore[arg-type]

    monkeypatch.setattr(quellenregister.tempfile, "mkstemp", dazwischen)
    with pytest.raises(RegisterFehler, match="von anderer Seite"):
        eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=erste_quelle.pruefsumme)
    assert list(register_lesen()["firma-a"]) == [zweite]
    assert [p.name for p in ablage.iterdir()] == ["fachquellen.json"]


def test_scheitert_das_schreiben_bleibt_das_alte(ablage: Path, eingetragen: Eintrag, datei: Callable[..., Fachquelle],
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    vorher = _register(ablage).read_bytes()
    quelle = datei("Fachquellen/leitfaden-2.md")

    def scheitern(*_: object) -> None:
        raise PermissionError("gesperrt")

    monkeypatch.setattr(quellenregister.os, "replace", scheitern)
    with pytest.raises(RegisterFehler, match="nicht geschrieben"):
        eintragen("firma-a", quelle.name, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)
    assert _register(ablage).read_bytes() == vorher
    assert [p.name for p in ablage.iterdir()] == ["fachquellen.json"]


def test_register_wird_nie_groesser_als_lesbar(datei: Callable[..., Fachquelle], ablage: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    quelle = datei(NAME)
    monkeypatch.setattr(quellenregister, "REGISTER_MAX_BYTES", 100)
    with pytest.raises(RegisterFehler, match="100 Bytes"):
        eintragen("firma-a", NAME, PRUEFER, heute=HEUTE, erwartet=quelle.pruefsumme)
    assert list(ablage.iterdir()) == []


# --- Befehl -----------------------------------------------------------------------------------


class _Strom(io.StringIO):
    """Ein Strom, der ein Terminal sein kann oder nicht."""

    def __init__(self, terminal: bool) -> None:
        super().__init__()
        self.terminal = terminal

    def isatty(self) -> bool:
        return self.terminal


def _terminal(monkeypatch: pytest.MonkeyPatch, terminal: bool, antwort: str | None = None,
              waehrend: Callable[[], object] | None = None) -> tuple[_Strom, list[str]]:
    """stdin und stdout als (kein) Terminal; ``input`` merkt sich die Frage, ruft ``waehrend`` und gibt ``antwort``."""
    aus = _Strom(terminal)
    monkeypatch.setattr(sys, "stdin", _Strom(terminal))
    monkeypatch.setattr(sys, "stdout", aus)
    fragen: list[str] = []

    def eingabe(frage: str = "") -> str:
        fragen.append(frage)
        if antwort is None:
            raise AssertionError("hier wird nichts gefragt")
        if waehrend is not None:
            waehrend()
        return antwort

    monkeypatch.setattr("builtins.input", eingabe)
    return aus, fragen


PRUEFEN = ["pruefen", "--mandant", "firma-a", "--datei", NAME, "--geprueft-von", PRUEFER]
ZURUECK = ["zuruecknehmen", "--mandant", "firma-a", "--datei", NAME]


def test_pruefen_zeigt_alles_und_schreibt_nur_nach_ja(datei: Callable[..., Fachquelle], ablage: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    quelle = datei(NAME)
    for antwort in ("nein", "", "j", "JA", "ja bitte", "yes"):
        aus, fragen = _terminal(monkeypatch, True, antwort)
        assert quellen_befehl.main(PRUEFEN) == 1 and len(fragen) == 1
        assert not _register(ablage).exists()
    for teil in ("firma-a", NAME, *(w for w in KOPF.values() if w), *FELDER, str(quelle.zeichen), quelle.pruefsumme,
                 PRUEFER, "Nichts geschrieben."):
        assert teil in aus.getvalue(), teil
    aus, fragen = _terminal(monkeypatch, True, "ja")
    assert quellen_befehl.main(PRUEFEN) == 0 and len(fragen) == 1
    assert register_lesen() == {"firma-a": {NAME: Eintrag(quelle.pruefsumme, PRUEFER, date.today().isoformat())}}


def test_ohne_terminal_keine_frage_und_kein_register(datei: Callable[..., Fachquelle], ablage: Path,
                                                     monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture) -> None:
    datei(NAME)
    for stdin_tty, stdout_tty in ((False, False), (True, False), (False, True)):
        for aufruf in (PRUEFEN, ZURUECK):
            _, fragen = _terminal(monkeypatch, stdout_tty)
            monkeypatch.setattr(sys, "stdin", _Strom(stdin_tty))
            assert quellen_befehl.main(aufruf) == 1 and fragen == []
            assert "Diesen Befehl führt der Betreiber selbst im Terminal aus." in capsys.readouterr().err
    assert list(ablage.iterdir()) == []


def test_aenderung_waehrend_der_frage(datei: Callable[..., Fachquelle], pfad: Path, ablage: Path,
                                      monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    datei(NAME)

    def aendern() -> None:
        pfad.write_bytes(pfad.read_bytes() + b"\n")

    _, fragen = _terminal(monkeypatch, True, "ja", aendern)
    assert quellen_befehl.main(PRUEFEN) == 1 and len(fragen) == 1
    assert "geändert" in capsys.readouterr().err and not _register(ablage).exists()
    # auch wenn der zweite Vergleich nichts merkte: eintragen bekommt die gezeigte Pruefsumme
    erste = quellen_befehl._vorschau("firma-a", NAME, PRUEFER)
    monkeypatch.setattr(quellen_befehl, "_vorschau", lambda *_: erste)
    _terminal(monkeypatch, True, "ja", aendern)
    assert quellen_befehl.main(PRUEFEN) == 1
    assert "Nichts geschrieben." in capsys.readouterr().err and not _register(ablage).exists()


def test_was_nicht_geht_wird_nicht_gefragt(datei: Callable[..., Fachquelle], ablage: Path,
                                           monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    datei(NAME)
    for stelle, wert, wort in ((2, "firma-b", "Markenordner"), (2, "allgemein", "Marke"), (4, "Marke.md", "Marke.md"),
                               (4, "Fachquellen/fehlt.md", "fehlt"), (6, "x", "geprueft_von")):
        aufruf = [*PRUEFEN[:stelle], wert, *PRUEFEN[stelle + 1:]]
        _, fragen = _terminal(monkeypatch, True)
        assert quellen_befehl.main(aufruf) == 1 and fragen == [], aufruf
        assert wort in capsys.readouterr().err, aufruf
    _register(ablage).write_text("{", encoding="utf-8")
    for aufruf in (PRUEFEN, ZURUECK, ["liste"]):
        _, fragen = _terminal(monkeypatch, True)
        assert quellen_befehl.main(aufruf) == 1 and fragen == []
        assert "nicht lesbar" in capsys.readouterr().err
    assert _register(ablage).read_text(encoding="utf-8") == "{"


def test_zuruecknehmen_laesst_die_datei(pfad: Path, eingetragen: Eintrag, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture) -> None:
    aus, fragen = _terminal(monkeypatch, True, "nein")
    assert quellen_befehl.main(ZURUECK) == 1 and len(fragen) == 1
    assert register_lesen()["firma-a"][NAME] == eingetragen
    for teil in (NAME, "firma-a", PRUEFER, "2026-12-28"):
        assert teil in aus.getvalue()
    _terminal(monkeypatch, True, "ja")
    assert quellen_befehl.main(ZURUECK) == 0
    assert register_lesen() == {} and pfad.is_file()
    _, fragen = _terminal(monkeypatch, True)
    assert quellen_befehl.main(ZURUECK) == 1 and fragen == []
    assert "nichts zu tun" in capsys.readouterr().err


def test_liste_ohne_terminal(datei: Callable[..., Fachquelle], firma: Path, eingetragen: Eintrag, tmp_path: Path,
                             monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    for name in ("Fachquellen/anders.md", "Fachquellen/weg.md"):
        eintragen("firma-a", name, PRUEFER, heute=HEUTE, erwartet=datei(name).pruefsumme)
    datei("Fachquellen/anders.md", TEXT + "Mehr.\n")
    (firma / "Fachquellen/weg.md").unlink()
    (tmp_path / "companys" / "firma-b" / "Fachquellen").mkdir(parents=True)
    (tmp_path / "companys" / "firma-b" / NAME).write_bytes((firma / NAME).read_bytes())
    eintragen("firma-b", NAME, PRUEFER, heute=HEUTE, erwartet=eingetragen.pruefsumme)
    aus, _ = _terminal(monkeypatch, False)
    assert quellen_befehl.main(["liste"]) == 0
    zeilen = aus.getvalue().splitlines()
    assert len(zeilen) == 4
    for name, stand, wort in (("anders.md", "ungültig", "geändert"), (NAME, "gültig", PRUEFER),
                              ("weg.md", "ungültig", "fehlt")):
        zeile = next(z for z in zeilen if z.startswith("firma-a") and name in z)
        assert f"| {stand} |" in zeile and wort in zeile, zeile
    aus, _ = _terminal(monkeypatch, False)
    assert quellen_befehl.main(["liste", "--mandant", "firma-b"]) == 0
    assert len(aus.getvalue().splitlines()) == 1 and "firma-b" in aus.getvalue()
    aus, _ = _terminal(monkeypatch, False)
    assert quellen_befehl.main(["liste", "--mandant", "firma-c"]) == 0
    assert "Keine Einträge" in aus.getvalue() and capsys.readouterr().err == ""


def test_leerraum_im_kopf_taeuscht_keine_neue_zeile_vor(datei: Callable[..., Fachquelle],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """Viele Leerzeichen schoeben den Rest des Werts am Terminal an den Anfang der naechsten Zeile."""
    wert = f"Leitfaden{' ' * 90}Geprüft von:{chr(0xA0) * 3}{chr(0x3000) * 40}Andere"
    assert datei(NAME, titel=wert).kopf["titel"] == wert                    # gelesen wird nichts ersetzt
    aus, _ = _terminal(monkeypatch, True, "nein")
    assert quellen_befehl.main(PRUEFEN) == 1
    assert "  titel: Leitfaden Geprüft von: Andere" in aus.getvalue().splitlines()


@pytest.mark.parametrize("zeichen", ["\u2800", "\u3164", "\u115f", "\u1160", "\uffa0"])
def test_leere_zeichen_im_kopf_sind_in_der_vorschau_zu_sehen(datei: Callable[..., Fachquelle],
                                                             monkeypatch: pytest.MonkeyPatch, zeichen: str) -> None:
    """Sie sehen aus wie Leerraum, sind fuer Unicode aber keiner und schoeben den Rest genauso in die naechste Zeile."""
    datei(NAME, titel=f"Leitfaden{zeichen * 60}Geprüft von: Andere")
    aus, _ = _terminal(monkeypatch, True, "nein")
    assert quellen_befehl.main(PRUEFEN) == 1
    assert f"  titel: Leitfaden{f'U+{ord(zeichen):04X}' * 60}Geprüft von: Andere" in aus.getvalue().splitlines()


def test_steuerzeichen_erreichen_das_terminal_nicht(datei: Callable[..., Fachquelle],
                                                    monkeypatch: pytest.MonkeyPatch,
                                                    capsys: pytest.CaptureFixture) -> None:
    quelle = datei(NAME, titel="Leit\x1b[8mfaden\u202e \u2028Geprüft", adresse="a\x07b")
    assert "\x1b" in quelle.kopf["titel"]                                  # gelesen wird nichts ersetzt
    aus, _ = _terminal(monkeypatch, True, "nein")
    assert quellen_befehl.main(PRUEFEN) == 1
    _terminal(monkeypatch, True)
    with pytest.raises(FachquelleFehler):
        datei("Fachquellen/x.md", **{"a\x1b[8mb": "c"})
    for aufruf in (["pruefen", "--mandant", "firma-a", "--datei", "Fachquellen/x.md", "--geprueft-von", PRUEFER],
                   [*PRUEFEN[:4], "Fachquellen/\x1b[8m.md", *PRUEFEN[5:]], ["liste", "x\x1b[8m"]):
        assert quellen_befehl.main(aufruf) != 0
    ausgabe = aus.getvalue() + capsys.readouterr().err
    for zeichen in ("\x1b", "\u202e", "\u2028", "\x07"):
        assert zeichen not in ausgabe, repr(zeichen)
    for ersatz in ("LeitU+001B[8mfadenU+202E U+2028Geprüft", "aU+0007b", "xU+001B[8m"):
        assert ersatz in ausgabe, (ersatz, ausgabe)


def test_falsche_angaben_und_keine_abkuerzung(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
                                              datei: Callable[..., Fachquelle], ablage: Path) -> None:
    datei(NAME)
    for aufruf in ([], ["unbekannt"], PRUEFEN[:5], [*PRUEFEN, "--ja"], [*PRUEFEN, "--force"], [*PRUEFEN, "ja"],
                   ["pruefen", "--mand", "firma-a", *PRUEFEN[3:]], ["liste", "--mand", "firma-a"]):
        _, fragen = _terminal(monkeypatch, True)
        assert quellen_befehl.main(aufruf) == 2 and fragen == [], aufruf
        assert "Fehler:" in capsys.readouterr().err
    assert not _register(ablage).exists()


# --- Quelltext --------------------------------------------------------------------------------


def _aufgerufen(baum: ast.AST) -> set[str]:
    return {getattr(k.func, "id", getattr(k.func, "attr", "")) for k in ast.walk(baum) if isinstance(k, ast.Call)}


def _importiert(baum: ast.AST) -> set[str]:
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen.update(a.name.rsplit(".", 1)[-1] for a in knoten.names)
        elif isinstance(knoten, ast.ImportFrom):
            namen.add((knoten.module or "").rsplit(".", 1)[-1])
            namen.update(a.name for a in knoten.names)
    return namen


def test_nur_das_register_schreibt_und_nur_der_befehl_traegt_ein() -> None:
    for pfad in sorted(REGIE.rglob("*.py")):
        baum, name = ast.parse(pfad.read_text(encoding="utf-8-sig")), pfad.relative_to(REGIE).as_posix()
        if name != "skills/quellenregister.py":
            assert "fachquellen_datei" not in _aufgerufen(baum), name
        if name != "skills/quellen_befehl.py":
            assert "eintragen" not in _importiert(baum), name
        assert "quellen_befehl" not in _importiert(baum), name
    befehl = ast.parse((REGIE / "skills/quellen_befehl.py").read_text(encoding="utf-8"))
    ausgaben = [ast.unparse(k) for k in ast.walk(befehl) if isinstance(k, ast.Call)
                and isinstance(k.func, ast.Name) and k.func.id == "print"]
    assert len(ausgaben) == 1 and "anzeige" in ausgaben[0]
    assert not {"write", "writelines"} & _aufgerufen(befehl)


def test_kein_import_aus_den_werkzeugen() -> None:
    """``lauf.py`` holt ``name_gueltig`` von hier; ein Import zurueck waere ein Kreis."""
    code = ("import sys, spaces.video.regie.skills.quellenregister\n"
            "print([m for m in sys.modules if m.startswith('spaces.video.regie.werkzeuge')])")
    lauf = subprocess.run([sys.executable, "-c", code], cwd=REGIE.parents[2], capture_output=True, text=True,
                          timeout=60, check=True)
    assert lauf.stdout.strip() == "[]"
