"""Tests fuer verwalten.py: der Befehl, der die erste Geschaeftsfuehrung einer Organisation anlegt.

Meist bekommt `main` einen Speicher im Gedaechtnis statt der Datenbank. Mit PORTFOLIO_TEST_DSN laeuft derselbe
Befehl zusaetzlich gegen eine frische Datenbank aus tests/pg.py; die DSN steht dabei nur in einer Datei."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

from spaces.portfolio import verwalten
from spaces.portfolio.speicher import SpeicherImGedaechtnis
from spaces.portfolio.tests.hilfen import T, pool_fuer
from spaces.portfolio.tests.pg import datenbank, vorlage  # noqa: F401  (Fixtures)
from spaces.portfolio.pg_speicher import PgSpeicher

ORG = "beispiel"
DSN = "postgresql://portfolio_dienst:geheimes-wort@127.0.0.1:5432/postgres"
BEFEHL = ["erste-geschaeftsfuehrung", "--kennung", "member:gf-1", "--name", "Greta", "--abteilung", "Betrieb"]
SCHON_DA = "Diese Organisation hat schon eine Geschäftsführung, weitere Mitglieder ordnet sie im Portfolio ein."


@pytest.fixture()
def umgebung(tmp_path) -> dict[str, str]:
    (tmp_path / "dsn").write_text(DSN + "\r\n", encoding="utf-8")
    return {"PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}


class _Oeffner:
    """Statt der Datenbank: ein Speicher im Gedaechtnis; merkt sich, mit welcher DSN geoeffnet wurde."""

    def __init__(self) -> None:
        self.speicher = SpeicherImGedaechtnis()
        self.dsns: list[str] = []

    @contextmanager
    def __call__(self, dsn: str) -> Iterator[SpeicherImGedaechtnis]:
        self.dsns.append(dsn)
        yield self.speicher


def aufruf(argv, umgebung, oeffnen, capsys) -> tuple[int, str, str]:
    rueckgabe = verwalten.main(argv, umgebung=umgebung, oeffnen=oeffnen, uhr=lambda: T)
    ausgabe = capsys.readouterr()
    return rueckgabe, ausgabe.out, ausgabe.err


def ohne_geheimes(text: str, ordner: Path) -> None:
    for verboten in (DSN, "geheimes-wort", "portfolio_dienst", str(ordner)):
        assert verboten not in text, verboten


def test_legt_die_erste_geschaeftsfuehrung_an(umgebung, capsys, tmp_path):
    oeffnen = _Oeffner()
    rueckgabe, aus, fehler = aufruf(BEFEHL, umgebung, oeffnen, capsys)
    assert (rueckgabe, fehler) == (0, "")
    assert aus == "Erste Geschäftsführung angelegt: Greta, Abteilung Betrieb.\n"
    assert oeffnen.dsns == [DSN]                         # ohne Zeilenende, auch bei CRLF
    [greta] = oeffnen.speicher.mitglieder(ORG)
    assert (greta.name, greta.stufe, greta.zugang_kennung) == ("Greta", "geschaeftsfuehrung", "member:gf-1")
    assert [a.name for a in oeffnen.speicher.abteilungen(ORG)] == ["Betrieb"]
    ohne_geheimes(aus, tmp_path)


def test_ein_zweiter_aufruf_endet_mit_einem_satz(umgebung, capsys, tmp_path):
    oeffnen = _Oeffner()
    assert aufruf(BEFEHL, umgebung, oeffnen, capsys)[0] == 0
    zweiter = ["erste-geschaeftsfuehrung", "--kennung", "member:gf-2", "--name", "Gerd", "--abteilung", "IT"]
    rueckgabe, aus, fehler = aufruf(zweiter, umgebung, oeffnen, capsys)
    assert rueckgabe != 0
    assert (aus, fehler) == ("", SCHON_DA + "\n")
    assert [m.name for m in oeffnen.speicher.mitglieder(ORG)] == ["Greta"]
    assert [a.name for a in oeffnen.speicher.abteilungen(ORG)] == ["Betrieb"]
    ohne_geheimes(fehler, tmp_path)


@pytest.mark.parametrize("name", ["PORTFOLIO_DSN_FILE", "VIBEMIND_ZUGANG_ORGANISATION"])
@pytest.mark.parametrize("wert", [None, "", "  "])
def test_fehlende_einstellung_nennt_ihren_namen(umgebung, capsys, tmp_path, name, wert):
    if wert is None:
        del umgebung[name]
    else:
        umgebung[name] = wert
    oeffnen = _Oeffner()
    rueckgabe, aus, fehler = aufruf(BEFEHL, umgebung, oeffnen, capsys)
    assert rueckgabe == 2 and aus == ""
    assert len(fehler.splitlines()) == 1 and name in fehler
    assert oeffnen.dsns == []
    ohne_geheimes(fehler, tmp_path)


def test_unlesbare_oder_kaputte_dsn_nennt_die_variable(umgebung, capsys, tmp_path):
    for inhalt in ("host=127.0.0.1 password='geheimes-wort", "  "):
        (tmp_path / "dsn").write_text(inhalt, encoding="utf-8")
        rueckgabe, _, fehler = aufruf(BEFEHL, umgebung, _Oeffner(), capsys)
        assert rueckgabe == 2 and fehler.splitlines()[0].count("PORTFOLIO_DSN_FILE") == 1
        ohne_geheimes(fehler, tmp_path)


def test_organisation_in_falscher_form(umgebung, capsys):
    umgebung["VIBEMIND_ZUGANG_ORGANISATION"] = "Kein Kurzname"
    rueckgabe, _, fehler = aufruf(BEFEHL, umgebung, _Oeffner(), capsys)
    assert rueckgabe == 2 and "VIBEMIND_ZUGANG_ORGANISATION" in fehler


def test_verwalten_mit_organisation(umgebung, capsys):
    """`--organisation markeb` legt die erste Geschaeftsfuehrung in markeb an, auch wenn die eingestellte
    Organisation schon eine hat; ohne den Schalter gilt die Einstellung."""
    oeffnen = _Oeffner()
    assert aufruf(BEFEHL, umgebung, oeffnen, capsys)[0] == 0
    rueckgabe, aus, fehler = aufruf([*BEFEHL, "--organisation", "markeb"], umgebung, oeffnen, capsys)
    assert (rueckgabe, aus, fehler) == (0, "Erste Geschäftsführung angelegt: Greta, Abteilung Betrieb.\n", "")
    [greta] = oeffnen.speicher.mitglieder("markeb")
    assert (greta.stufe, greta.zugang_kennung) == ("geschaeftsfuehrung", "member:gf-1")
    assert [a.name for a in oeffnen.speicher.abteilungen("markeb")] == ["Betrieb"]
    assert len(oeffnen.speicher.mitglieder(ORG)) == 1
    # Ein zweiter Aufruf fuer markeb endet wie fuer die eingestellte.
    assert aufruf([*BEFEHL, "--organisation", "markeb"], umgebung, oeffnen, capsys)[1:] == ("", SCHON_DA + "\n")


def test_organisation_braucht_die_einstellung_nicht(umgebung, capsys):
    del umgebung["VIBEMIND_ZUGANG_ORGANISATION"]
    oeffnen = _Oeffner()
    assert aufruf([*BEFEHL, "--organisation", "markeb"], umgebung, oeffnen, capsys)[0] == 0
    assert [m.name for m in oeffnen.speicher.mitglieder("markeb")] == ["Greta"]


@pytest.mark.parametrize("wert", ["", "MarkeB", "m", "x" * 32, "marke-b", "1markeb", "markeb ", "marke_b"])
def test_organisation_in_falscher_form_ist_2(umgebung, capsys, wert):
    """Der Schalter folgt dem Muster einer Marke (`^[a-z][a-z0-9]{1,30}$`); sonst wird nichts geoeffnet."""
    oeffnen = _Oeffner()
    rueckgabe, aus, fehler = aufruf([*BEFEHL, "--organisation", wert], umgebung, oeffnen, capsys)
    assert (rueckgabe, aus) == (2, "")
    assert fehler == "portfolio verwalten: --organisation ist kein Kurzname einer Marke.\n"
    assert oeffnen.dsns == []


@pytest.mark.parametrize("wert", ["ab", "x" * 31, "m2"])
def test_organisation_an_der_grenze(umgebung, capsys, wert):
    oeffnen = _Oeffner()
    assert aufruf([*BEFEHL, "--organisation", wert], umgebung, oeffnen, capsys)[0] == 0
    assert [m.name for m in oeffnen.speicher.mitglieder(wert)] == ["Greta"]


@pytest.mark.parametrize("kennung", ["key:abc", "gf-1", "member:", "Member:gf", " member:gf"])
def test_nur_eine_mitglieds_kennung(umgebung, capsys, kennung):
    oeffnen = _Oeffner()
    argv = ["erste-geschaeftsfuehrung", "--kennung", kennung, "--name", "Greta", "--abteilung", "Betrieb"]
    rueckgabe, aus, fehler = aufruf(argv, umgebung, oeffnen, capsys)
    assert (rueckgabe, aus) == (2, "")
    assert fehler == "Die Kennung muss die Form member:<id> haben.\n"
    assert oeffnen.dsns == []


@pytest.mark.parametrize("feld, wert", [("--name", "x" * 81), ("--name", " "), ("--abteilung", ""),
                                        ("--kennung", "member:gf 1"), ("--name", "Gre\x00ta")])
def test_ungueltige_angabe_ist_ein_satz(umgebung, capsys, feld, wert):
    oeffnen = _Oeffner()
    argv = list(BEFEHL)
    argv[argv.index(feld) + 1] = wert
    rueckgabe, aus, fehler = aufruf(argv, umgebung, oeffnen, capsys)
    assert (rueckgabe, aus) == (2, "")
    assert len(fehler.splitlines()) == 1 and fehler.rstrip().endswith(".")
    assert oeffnen.speicher.mitglieder(ORG) == []


def test_datenbank_nicht_erreichbar_nennt_die_dsn_nie(umgebung, capsys, tmp_path):
    @contextmanager
    def scheitert(dsn: str):
        raise psycopg.OperationalError(f"connection failed: {dsn}")
        yield  # pragma: no cover

    rueckgabe, aus, fehler = aufruf(BEFEHL, umgebung, scheitert, capsys)
    assert (rueckgabe, aus, fehler) == (1, "", "Die Datenbank ist nicht erreichbar oder hat den Auftrag abgelehnt.\n")
    ohne_geheimes(fehler, tmp_path)


def test_unbekannter_befehl_oder_fehlende_angabe(umgebung, capsys):
    for argv in ([], ["loeschen"], ["erste-geschaeftsfuehrung", "--kennung", "member:gf-1", "--name", "Greta"]):
        with pytest.raises(SystemExit) as info:
            verwalten.main(argv, umgebung=umgebung, oeffnen=_Oeffner(), uhr=lambda: T)
        assert info.value.code == 2
    assert DSN not in capsys.readouterr().err


# --- gegen Postgres ---------------------------------------------------------------------------
def test_gegen_postgres_einmal_und_nicht_zweimal(datenbank, tmp_path, capsys):  # noqa: F811
    _, dienst_dsn = datenbank
    (tmp_path / "dsn").write_text(str(dienst_dsn) + "\n", encoding="utf-8")
    umgebung = {"PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"), "VIBEMIND_ZUGANG_ORGANISATION": ORG}
    assert verwalten.main(BEFEHL, umgebung=umgebung) == 0
    zweiter = ["erste-geschaeftsfuehrung", "--kennung", "member:gf-2", "--name", "Gerd", "--abteilung", "IT"]
    assert verwalten.main(zweiter, umgebung=umgebung) != 0
    ausgabe = capsys.readouterr()
    assert ausgabe.err == SCHON_DA + "\n"
    assert str(dienst_dsn) not in ausgabe.out + ausgabe.err
    with pool_fuer(dienst_dsn) as pool:
        s = PgSpeicher(pool)
        [greta] = s.mitglieder(ORG)
        assert (greta.name, greta.stufe, greta.zugang_kennung) == ("Greta", "geschaeftsfuehrung", "member:gf-1")
        assert s.mitglied_zu_kennung(ORG, "member:gf-1") == greta
