"""Tests fuer einstellungen.py: Fehlt etwas, startet der Dienst nicht, und keine Meldung nennt
einen Wert, einen Inhalt oder einen Pfad."""
from __future__ import annotations

import json

import pytest

from spaces.abrechnung.druck import Aussteller
from spaces.abrechnung.einstellungen import Einstellungen

DSN = "postgresql://abrechnung_dienst:geheimes-wort@127.0.0.1:5432/postgres"
SCHLUESSEL = "dienst-schluessel-0123456789abcdefghij"
AUSSTELLER = {"name": "<Betrieb>", "anschrift": "<Strasse 1>\n<00000 Ort>", "mail": "angebot@example.invalid",
              "hinweis": "<Satz zur Umsatzsteuer>"}
PFLICHT = ["ABRECHNUNG_DSN_FILE", "ABRECHNUNG_AUSSTELLER_FILE", "ABRECHNUNG_SCHLUESSEL_FILE",
           "VIBEMIND_ZUGANG_ORGANISATION"]


@pytest.fixture()
def env(tmp_path) -> dict[str, str]:
    (tmp_path / "dsn").write_text(DSN + "\r\n", encoding="utf-8")
    (tmp_path / "aussteller.json").write_text(json.dumps(AUSSTELLER) + "\r\n", encoding="utf-8")
    (tmp_path / "schluessel").write_text(SCHLUESSEL + "\r\n", encoding="utf-8")
    return {
        "ABRECHNUNG_DSN_FILE": str(tmp_path / "dsn"),
        "ABRECHNUNG_AUSSTELLER_FILE": str(tmp_path / "aussteller.json"),
        "ABRECHNUNG_SCHLUESSEL_FILE": str(tmp_path / "schluessel"),
        "VIBEMIND_ZUGANG_ORGANISATION": "beispiel",
    }


def fehler(env: dict[str, str]) -> str:
    with pytest.raises(ValueError) as info:
        Einstellungen.aus_umgebung(env)
    return str(info.value)


def ohne_geheimes(text: str, tmp_path) -> None:
    for verboten in (str(tmp_path), tmp_path.name, "geheimes-wort", DSN, SCHLUESSEL, "<Betrieb>"):
        assert verboten not in text, verboten


def test_vorgaben_und_werte_ohne_zeilenende(env):
    e = Einstellungen.aus_umgebung(env)
    assert (e.host, e.port, e.organisation) == ("127.0.0.1", 8176, "beispiel")
    assert e.dsn == DSN                                  # ohne Zeilenende, auch bei CRLF
    assert e.schluessel == SCHLUESSEL
    assert e.aussteller == Aussteller(**AUSSTELLER)


def test_eingefroren(env):
    e = Einstellungen.aus_umgebung(env)
    with pytest.raises(AttributeError):
        e.port = 1      # type: ignore[misc]


def test_repr_ohne_geheimnis_und_ohne_pfad(env, tmp_path):
    text = repr(Einstellungen.aus_umgebung(env))
    for verboten in (str(tmp_path), "geheimes-wort", "abrechnung_dienst", SCHLUESSEL):
        assert verboten not in text, verboten


def test_host_und_port(env):
    env.update(ABRECHNUNG_HOST=" 0.0.0.0 ", ABRECHNUNG_PORT=" 9000 ")
    e = Einstellungen.aus_umgebung(env)
    assert (e.host, e.port) == ("0.0.0.0", 9000)


@pytest.mark.parametrize("name", PFLICHT)
@pytest.mark.parametrize("leer", [None, "", "   "])
def test_jede_pflichtangabe_nennt_genau_ihren_namen(env, tmp_path, name, leer):
    if leer is None:
        del env[name]
    else:
        env[name] = leer
    text = fehler(env)
    assert name in text
    assert [n for n in PFLICHT if n != name and n in text] == []
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("name", ["ABRECHNUNG_DSN_FILE", "ABRECHNUNG_AUSSTELLER_FILE", "ABRECHNUNG_SCHLUESSEL_FILE"])
def test_leere_fehlende_oder_unlesbare_datei(env, tmp_path, name):
    (tmp_path / "leer").write_text("  \r\n", encoding="utf-8")
    (tmp_path / "kaputt").write_bytes(b"\xff\xfe\xfa")
    for pfad in (tmp_path / "leer", tmp_path / "gibtsnicht", tmp_path / "kaputt", tmp_path):
        env[name] = str(pfad)
        text = fehler(env)
        assert text.startswith(name)
        ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("name", ["ABRECHNUNG_DSN_FILE", "ABRECHNUNG_AUSSTELLER_FILE", "ABRECHNUNG_SCHLUESSEL_FILE"])
def test_nul_im_pfad_nennt_die_einstellung(env, tmp_path, name):
    """Ein NUL im Pfad laesst schon das Oeffnen scheitern (ValueError aus dem Pfad); die Meldung nennt
    trotzdem nur den Namen der Einstellung, nie den Pfad."""
    env[name] = str(tmp_path / "datei\x00geheim")
    text = fehler(env)
    assert text.startswith(name) and "nicht lesbar" in text
    ohne_geheimes(text, tmp_path)
    assert "geheim" not in text and "null" not in text


@pytest.mark.parametrize("inhalt", ["{kaputt", "[]", '"text"', "null", "{\"name\": \"<Betrieb>\""])
def test_aussteller_kein_json_objekt(env, tmp_path, inhalt):
    (tmp_path / "aussteller.json").write_text(inhalt, encoding="utf-8")
    text = fehler(env)
    assert text.startswith("ABRECHNUNG_AUSSTELLER_FILE")
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("feld", ["name", "anschrift", "mail", "hinweis"])
@pytest.mark.parametrize("wert", [None, 3, ["<Betrieb>"]])
def test_aussteller_feld_fehlt_oder_kein_text(env, tmp_path, feld, wert):
    daten = dict(AUSSTELLER)
    if wert is None:
        del daten[feld]
    else:
        daten[feld] = wert
    (tmp_path / "aussteller.json").write_text(json.dumps(daten), encoding="utf-8")
    text = fehler(env)
    assert text.startswith("ABRECHNUNG_AUSSTELLER_FILE") and feld in text
    ohne_geheimes(text, tmp_path)


def test_aussteller_ohne_namen(env, tmp_path):
    (tmp_path / "aussteller.json").write_text(json.dumps({**AUSSTELLER, "name": "  "}), encoding="utf-8")
    text = fehler(env)
    assert text.startswith("ABRECHNUNG_AUSSTELLER_FILE") and "name" in text


def test_aussteller_mail_darf_leer_sein(env, tmp_path):
    (tmp_path / "aussteller.json").write_text(json.dumps({**AUSSTELLER, "mail": ""}), encoding="utf-8")
    assert Einstellungen.aus_umgebung(env).aussteller.mail == ""


def test_kaputte_dsn_nennt_die_variable_und_nicht_den_inhalt(env, tmp_path):
    (tmp_path / "dsn").write_text("host=127.0.0.1 password='geheimes-wort", encoding="utf-8")
    text = fehler(env)
    assert text.startswith("ABRECHNUNG_DSN_FILE")
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("stufe", [None, "", "aus", "melden", " Melden "])
def test_ohne_schluessel_datei_kein_start_auf_aus_und_melden(env, tmp_path, stufe):
    del env["ABRECHNUNG_SCHLUESSEL_FILE"]
    if stufe is not None:
        env["VIBEMIND_ZUGANG_STUFE_ABRECHNUNG"] = stufe
    text = fehler(env)
    assert "ABRECHNUNG_SCHLUESSEL_FILE" in text
    ohne_geheimes(text, tmp_path)


@pytest.mark.parametrize("stufe", ["scharf", "SCHARF", "unbekannt"])       # Unbekanntes gilt als scharf
def test_scharf_ohne_schluessel_datei_startet(env, stufe):
    del env["ABRECHNUNG_SCHLUESSEL_FILE"]
    env["VIBEMIND_ZUGANG_STUFE_ABRECHNUNG"] = stufe
    assert Einstellungen.aus_umgebung(env).schluessel is None


def test_scharf_mit_schluessel_datei_liest_ihn(env):
    env["VIBEMIND_ZUGANG_STUFE_ABRECHNUNG"] = "scharf"
    assert Einstellungen.aus_umgebung(env).schluessel == SCHLUESSEL


@pytest.mark.parametrize("schluessel", ["a" * 31, "kurz", "ä" * 40, "mit leerzeichen " * 3, "tab\t" * 10,
                                        "a" * 31 + "\x7f"])
def test_schluessel_zu_kurz_oder_nicht_ascii(env, tmp_path, schluessel):
    (tmp_path / "schluessel").write_text(schluessel, encoding="utf-8")
    text = fehler(env)
    assert text.startswith("ABRECHNUNG_SCHLUESSEL_FILE")
    assert schluessel.strip() not in text
    ohne_geheimes(text, tmp_path)


def test_schluessel_mit_genau_32_zeichen(env, tmp_path):
    (tmp_path / "schluessel").write_text("!" + "a" * 30 + "~", encoding="utf-8")
    assert Einstellungen.aus_umgebung(env).schluessel == "!" + "a" * 30 + "~"


@pytest.mark.parametrize("port", ["0", "65536", "70000", "-1", "abc", "", "8176.0", "٨١٧٦"])
def test_port_ausserhalb_1_bis_65535_oder_keine_zahl(env, port):
    env["ABRECHNUNG_PORT"] = port
    if port == "":          # leer heisst Vorgabe
        assert Einstellungen.aus_umgebung(env).port == 8176
        return
    assert "ABRECHNUNG_PORT" in fehler(env)


@pytest.mark.parametrize("port", ["1", "65535"])
def test_port_an_den_grenzen(env, port):
    env["ABRECHNUNG_PORT"] = port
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
