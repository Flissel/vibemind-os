"""Tests fuer einstellungen.py: Fehlt etwas, startet der Dienst nicht, und keine Meldung nennt einen Wert, einen
Inhalt oder einen Pfad. Muster: spaces/abrechnung/tests/test_einstellungen.py."""
from __future__ import annotations

import pytest

from spaces.portfolio.abo import AboAnschluss
from spaces.portfolio.einstellungen import NUR_SCHARF, Einstellungen

DSN = "postgresql://portfolio_dienst:geheimes-wort@127.0.0.1:5432/postgres"
ABO_SCHLUESSEL = "abo-schluessel-geheim-0123456789"
ABO_URL = "http://127.0.0.1:9000/v1"
PFLICHT = ["PORTFOLIO_DSN_FILE", "VIBEMIND_ZUGANG_ORGANISATION", "PORTFOLIO_PORT"]
ALLE = [*PFLICHT, "PORTFOLIO_ABO_URL", "PORTFOLIO_ABO_SCHLUESSEL_FILE"]


@pytest.fixture()
def env(tmp_path) -> dict[str, str]:
    (tmp_path / "dsn").write_text(DSN + "\r\n", encoding="utf-8")
    (tmp_path / "abo").write_text(ABO_SCHLUESSEL + "\r\n", encoding="utf-8")
    return {
        "PORTFOLIO_DSN_FILE": str(tmp_path / "dsn"),
        "VIBEMIND_ZUGANG_ORGANISATION": "beispiel",
        "VIBEMIND_ZUGANG_STUFE_PORTFOLIO": "scharf",
        "PORTFOLIO_PORT": "8000",
    }


@pytest.fixture()
def mit_abo(env, tmp_path) -> dict[str, str]:
    env.update(PORTFOLIO_ABO_URL=ABO_URL, PORTFOLIO_ABO_SCHLUESSEL_FILE=str(tmp_path / "abo"))
    return env


def fehler(env: dict[str, str]) -> str:
    with pytest.raises(ValueError) as info:
        Einstellungen.aus_umgebung(env)
    return str(info.value)


def ohne_geheimes(text: str, tmp_path) -> None:
    for verboten in (str(tmp_path), tmp_path.name, "geheimes-wort", DSN, ABO_SCHLUESSEL, "geheim"):
        assert verboten not in text, verboten


def test_vorgaben_und_werte_ohne_zeilenende(env):
    e = Einstellungen.aus_umgebung(env)
    assert (e.host, e.port, e.organisation) == ("127.0.0.1", 8000, "beispiel")
    assert e.dsn == DSN                                  # ohne Zeilenende, auch bei CRLF
    assert e.abo is None                                 # ohne Abo-Einstellungen keine Laeufe des Agenten


def test_eingefroren(env):
    e = Einstellungen.aus_umgebung(env)
    with pytest.raises(AttributeError):
        e.port = 1      # type: ignore[misc]


def test_repr_ohne_geheimnis_und_ohne_pfad(mit_abo, tmp_path):
    text = repr(Einstellungen.aus_umgebung(mit_abo))
    for verboten in (str(tmp_path), "geheimes-wort", "portfolio_dienst", ABO_SCHLUESSEL):
        assert verboten not in text, verboten


def test_host_und_port(env):
    env.update(PORTFOLIO_HOST=" 0.0.0.0 ", PORTFOLIO_PORT=" 9000 ")
    e = Einstellungen.aus_umgebung(env)
    assert (e.host, e.port) == ("0.0.0.0", 9000)


@pytest.mark.parametrize("name", PFLICHT)
@pytest.mark.parametrize("leer", [None, "", "   "])
def test_jede_pflichtangabe_nennt_genau_ihren_namen(mit_abo, tmp_path, name, leer):
    if leer is None:
        del mit_abo[name]
    else:
        mit_abo[name] = leer
    text = fehler(mit_abo)
    assert name in text
    assert [n for n in ALLE if n != name and n in text] == []
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("name", ["PORTFOLIO_DSN_FILE", "PORTFOLIO_ABO_SCHLUESSEL_FILE"])
def test_leere_fehlende_oder_unlesbare_datei(mit_abo, tmp_path, name):
    (tmp_path / "leer").write_text("  \r\n", encoding="utf-8")
    (tmp_path / "kaputt").write_bytes(b"\xff\xfe\xfa")
    for pfad in (tmp_path / "leer", tmp_path / "gibtsnicht", tmp_path / "kaputt", tmp_path):
        mit_abo[name] = str(pfad)
        text = fehler(mit_abo)
        assert text.startswith(name)
        ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("name", ["PORTFOLIO_DSN_FILE", "PORTFOLIO_ABO_SCHLUESSEL_FILE"])
def test_nul_im_pfad_nennt_die_einstellung(mit_abo, tmp_path, name):
    mit_abo[name] = str(tmp_path / "datei\x00geheim")
    text = fehler(mit_abo)
    assert text.startswith(name) and "nicht lesbar" in text
    ohne_geheimes(text, tmp_path)
    assert "null" not in text


def test_kaputte_dsn_nennt_die_variable_und_nicht_den_inhalt(env, tmp_path):
    (tmp_path / "dsn").write_text("host=127.0.0.1 password='geheimes-wort", encoding="utf-8")
    text = fehler(env)
    assert text.startswith("PORTFOLIO_DSN_FILE")
    ohne_geheimes(text, tmp_path)


# --- Stufe: nur scharf ------------------------------------------------------------------------
@pytest.mark.parametrize("stufe", [None, "", "  ", "aus", "melden", "unbekannt", "scharff", "scharf x", "nicht scharf"])
def test_ohne_stufe_scharf_kein_start(env, tmp_path, stufe):
    """Der Einlass laese eine unbekannte Stufe als `scharf`; der Dienst startet trotzdem nur mit `scharf`."""
    if stufe is None:
        del env["VIBEMIND_ZUGANG_STUFE_PORTFOLIO"]
    else:
        env["VIBEMIND_ZUGANG_STUFE_PORTFOLIO"] = stufe
    assert fehler(env) == "Der Portfolio-Space läuft nur auf der Stufe scharf."
    assert NUR_SCHARF == "Der Portfolio-Space läuft nur auf der Stufe scharf."


@pytest.mark.parametrize("stufe", ["scharf", " SCHARF ", "Scharf\r\n"])
def test_stufe_scharf_wie_der_einlass_sie_liest(env, stufe):
    env["VIBEMIND_ZUGANG_STUFE_PORTFOLIO"] = stufe
    assert Einstellungen.aus_umgebung(env).port == 8000


def test_stufe_gilt_auch_vor_den_anderen_angaben(env):
    del env["PORTFOLIO_DSN_FILE"]
    env["VIBEMIND_ZUGANG_STUFE_PORTFOLIO"] = "melden"
    assert fehler(env) == NUR_SCHARF


# --- Port und Organisation --------------------------------------------------------------------
@pytest.mark.parametrize("port", ["0", "65536", "70000", "-1", "abc", "8000.0", "٨٠٠٠", "+80", "9" * 5000])
def test_port_ausserhalb_1_bis_65535_oder_keine_zahl(env, port):
    env["PORTFOLIO_PORT"] = port
    text = fehler(env)
    assert text.startswith("PORTFOLIO_PORT") and len(text) < 100


@pytest.mark.parametrize("port", ["1", "65535"])
def test_port_an_den_grenzen(env, port):
    env["PORTFOLIO_PORT"] = port
    assert Einstellungen.aus_umgebung(env).port == int(port)


@pytest.mark.parametrize("org", ["Beispiel", "b", "bei spiel", "1beispiel", "a" * 64, "beispiel_x", "beispiel\x00"])
def test_kurzname_in_falscher_form(env, org):
    env["VIBEMIND_ZUGANG_ORGANISATION"] = org
    text = fehler(env)
    assert text.startswith("VIBEMIND_ZUGANG_ORGANISATION")
    assert len(org) < 4 or org not in text


def test_kurzname_mit_rand_gilt(env):
    env["VIBEMIND_ZUGANG_ORGANISATION"] = "  beispiel-2 "
    assert Einstellungen.aus_umgebung(env).organisation == "beispiel-2"


# --- Abo ----------------------------------------------------------------------------------------
def test_abo_aus_adresse_und_schluessel_datei(mit_abo):
    abo = Einstellungen.aus_umgebung(mit_abo).abo
    assert abo == AboAnschluss(url=ABO_URL, schluessel=ABO_SCHLUESSEL)      # ohne Zeilenende, Vorgabe-Modell


def test_abo_mit_modell(mit_abo):
    mit_abo["PORTFOLIO_ABO_MODELL"] = " ein-modell "
    assert Einstellungen.aus_umgebung(mit_abo).abo.modell == "ein-modell"


def test_abo_schluessel_kommt_nur_aus_der_datei(mit_abo):
    mit_abo["PORTFOLIO_ABO_SCHLUESSEL"] = "aus-der-umgebung"
    assert Einstellungen.aus_umgebung(mit_abo).abo.schluessel == ABO_SCHLUESSEL
    del mit_abo["PORTFOLIO_ABO_SCHLUESSEL_FILE"]
    assert "PORTFOLIO_ABO_SCHLUESSEL_FILE" in fehler(mit_abo)


@pytest.mark.parametrize("url", [None, "", "   "])
def test_ohne_abo_adresse_keine_laeufe_auch_mit_schluessel_datei(mit_abo, url):
    if url is None:
        del mit_abo["PORTFOLIO_ABO_URL"]
    else:
        mit_abo["PORTFOLIO_ABO_URL"] = url
    assert Einstellungen.aus_umgebung(mit_abo).abo is None


@pytest.mark.parametrize("name", [None, "", " "])
def test_abo_adresse_ohne_schluessel_datei_verweigert_den_start(mit_abo, tmp_path, name):
    if name is None:
        del mit_abo["PORTFOLIO_ABO_SCHLUESSEL_FILE"]
    else:
        mit_abo["PORTFOLIO_ABO_SCHLUESSEL_FILE"] = name
    text = fehler(mit_abo)
    assert text.startswith("PORTFOLIO_ABO_SCHLUESSEL_FILE")
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("url", ["http://localhost:9000", "https://127.0.0.1:9000", "http://127.0.0.1",
                                 "ftp://127.0.0.1:9000", "http://127.0.0.1:abc", "http://geheim:wort@127.0.0.1:9000",
                                 "127.0.0.1:9000"])
def test_falsche_abo_adresse_verweigert_den_start_statt_still_ohne_agent(mit_abo, tmp_path, url):
    mit_abo["PORTFOLIO_ABO_URL"] = url
    text = fehler(mit_abo)
    assert text == "PORTFOLIO_ABO_URL: nur http://127.0.0.1:<port> ist erlaubt"
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("inhalt", ["mit leerzeichen", "ä-schluessel", "tab\tschluessel", "zeile\neins"])
def test_abo_schluessel_nur_sichtbares_ascii(mit_abo, tmp_path, inhalt):
    (tmp_path / "abo").write_text(inhalt, encoding="utf-8")
    text = fehler(mit_abo)
    assert text.startswith("PORTFOLIO_ABO_SCHLUESSEL_FILE")
    assert inhalt not in text
    ohne_geheimes(text, tmp_path)
