"""Tests des Speichers fuer Teams, Kanaele und Verknuepfungs-Codes (im Gedaechtnis).

Ob das SQL von PgSpeicher dasselbe tut, zeigt deploy/speicher_probe.py auf der echten Datenbank.
Alle Nummern und Kennungen sind erkennbar erfunden.
"""
from __future__ import annotations

import pytest

from spaces.zugang.regeln import Regel
from spaces.zugang.schluessel import hash_von
from spaces.zugang.speicher import GibtEsSchon, Kanal, KurznameUngueltig, Team
from spaces.zugang.tests.hilfen import Welt

N1, N2 = "+490000000001", "+490000000002"
T1, T2 = "1000000001", "1000000002"


@pytest.fixture
def w() -> Welt:
    return Welt()


def _teams(w: Welt) -> None:
    w.speicher.team_anlegen(w.acme.id, "laden2", "Laden 2")
    w.speicher.team_anlegen(w.acme.id, "laden1", "Laden 1")


def test_team_anlegen_lesen_liste(w):
    _teams(w)
    s = w.speicher
    assert s.team(w.acme.id, "laden1") == Team(w.acme.id, "laden1", "Laden 1")
    assert [t.kurzname for t in s.teams(w.acme.id)] == ["laden1", "laden2"]
    with pytest.raises(GibtEsSchon):
        s.team_anlegen(w.acme.id, "laden1", "Noch einmal")
    assert s.team_anlegen(w.andere.id, "laden1", "Laden 1") == Team(w.andere.id, "laden1", "Laden 1")
    assert s.team(w.andere.id, "laden2") is None and s.teams(w.andere.id) == [Team(w.andere.id, "laden1", "Laden 1")]


def test_team_kurzname_wie_in_der_datenbank(w):
    for falsch in ("Laden1", "l", "laden_1", "-laden", "a" * 32):
        with pytest.raises(KurznameUngueltig):
            w.speicher.team_anlegen(w.acme.id, falsch, "X")
    assert w.speicher.teams(w.acme.id) == []


def test_team_umbenennen(w):
    _teams(w)
    w.speicher.team_umbenennen(w.acme.id, "laden1", "Neu")
    assert w.speicher.team(w.acme.id, "laden1").name == "Neu"
    assert w.speicher.team(w.acme.id, "laden2").name == "Laden 2"


def test_team_mitglied_zweimal_setzen_ist_still(w):
    _teams(w)
    s = w.speicher
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    assert s.team_mitglieder(w.acme.id, "laden1") == [w.ben]
    assert s.team_mitglieder(w.acme.id, "laden2") == []
    s.team_mitglied_entfernen(w.acme.id, "laden1", w.ben)
    assert s.team_mitglieder(w.acme.id, "laden1") == []


def test_team_mitglieder_sortiert(w):
    _teams(w)
    s = w.speicher
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ada)
    assert s.team_mitglieder(w.acme.id, "laden1") == sorted([w.ada, w.ben])


def test_kanal_ersetzt_je_mitglied_und_kanal(w):
    s = w.speicher
    jetzt = w.zeit[0]
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, jetzt - 10)
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N2, jetzt)
    assert s.kanaele(w.acme.id) == [Kanal(w.acme.id, w.ben, "whatsapp", N2, jetzt)]


def test_kanaele_nach_konto_dann_kanal(w):
    s = w.speicher
    jetzt = w.zeit[0]
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N2, jetzt)
    s.kanal_setzen(w.acme.id, w.ben, "telegram", T2, jetzt)
    s.kanal_setzen(w.acme.id, w.ada, "whatsapp", N1, jetzt)
    erwartet = sorted([(w.ben, "whatsapp"), (w.ben, "telegram"), (w.ada, "whatsapp")])
    assert [(k.konto_kennung, k.kanal) for k in s.kanaele(w.acme.id)] == erwartet
    assert s.kanaele(w.andere.id) == []


def test_kennung_nur_einmal_ueber_alle_organisationen(w):
    s = w.speicher
    jetzt = w.zeit[0]
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, jetzt)
    with pytest.raises(GibtEsSchon):
        s.kanal_setzen(w.andere.id, w.cas, "whatsapp", N1, jetzt)
    s.mitglied_anlegen(w.andere.id, w.ada, "ada@example.invalid", False, True)
    with pytest.raises(GibtEsSchon):
        s.kanal_setzen(w.andere.id, w.ada, "whatsapp", N1, jetzt)
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, jetzt + 1)          # dieselbe noch einmal: still
    assert s.kanaele(w.andere.id) == []
    assert s.kanaele(w.acme.id) == [Kanal(w.acme.id, w.ben, "whatsapp", N1, jetzt + 1)]


def test_vergebene_kennung_laesst_die_eigene_zeile_stehen(w):
    # Wie in PgSpeicher: Die eigene Zeile wird zuerst entfernt, scheitert das Einfuegen, rollt das zurueck.
    s = w.speicher
    jetzt = w.zeit[0]
    s.kanal_setzen(w.acme.id, w.ada, "whatsapp", N1, jetzt)
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N2, jetzt)
    with pytest.raises(GibtEsSchon):
        s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, jetzt + 1)
    assert Kanal(w.acme.id, w.ben, "whatsapp", N2, jetzt) in s.kanaele(w.acme.id)


def test_kanal_in_falscher_form_nennt_die_kennung_nicht(w):
    for kanal, kennung in (("whatsapp", "0000000001"), ("telegram", "+490000000001"), ("fax", N1)):
        with pytest.raises(ValueError) as fehler:
            w.speicher.kanal_setzen(w.acme.id, w.ben, kanal, kennung, w.zeit[0])
        assert "0000001" not in str(fehler.value)
    assert w.speicher.kanaele(w.acme.id) == []


def test_kanal_entfernen(w):
    s = w.speicher
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, w.zeit[0])
    s.kanal_setzen(w.acme.id, w.ben, "telegram", T1, w.zeit[0])
    s.kanal_entfernen(w.acme.id, w.ben, "whatsapp")
    assert [k.kanal for k in s.kanaele(w.acme.id)] == ["telegram"]
    s.kanal_setzen(w.acme.id, w.ada, "whatsapp", N1, w.zeit[0])          # wieder frei
    assert len(s.kanaele(w.acme.id)) == 2


def _code(w: Welt, konto: str, wert: str, gilt: float = 900) -> str:
    h = hash_von(wert)
    w.speicher.kanal_code_anlegen(w.acme.id, konto, h, w.zeit[0] + gilt, w.zeit[0])
    return h


def test_neuer_code_entwertet_den_alten(w):
    s = w.speicher
    h1 = _code(w, w.ben, "AAAAAAAAAA")
    erster = s.kanal_code_nach_hash(w.acme.id, h1)
    assert erster is not None and erster.verbraucht is False and erster.konto_kennung == w.ben
    assert erster.gueltig_bis == w.zeit[0] + 900
    h2 = _code(w, w.ben, "BBBBBBBBBB")
    assert s.kanal_code_nach_hash(w.acme.id, h1).verbraucht is True
    assert s.kanal_code_nach_hash(w.acme.id, h2).verbraucht is False
    h3 = _code(w, w.ada, "CCCCCCCCCC")                                  # ein anderes Mitglied: bleibt
    assert s.kanal_code_nach_hash(w.acme.id, h2).verbraucht is False
    assert s.kanal_code_nach_hash(w.acme.id, h3).verbraucht is False


def test_telegram_verknuepfen_einmal(w):
    s = w.speicher
    jetzt = w.zeit[0]
    code = s.kanal_code_nach_hash(w.acme.id, _code(w, w.ben, "AAAAAAAAAA"))
    assert s.telegram_verknuepfen(w.acme.id, code.id, w.ben, T1, jetzt) is True
    assert s.kanaele(w.acme.id) == [Kanal(w.acme.id, w.ben, "telegram", T1, jetzt)]
    assert s.telegram_verknuepfen(w.acme.id, code.id, w.ben, T1, jetzt) is False
    assert s.kanal_code_nach_hash(w.acme.id, hash_von("AAAAAAAAAA")).verbraucht is True

    alt = s.kanal_code_nach_hash(w.acme.id, _code(w, w.ben, "BBBBBBBBBB", gilt=900))
    assert s.telegram_verknuepfen(w.acme.id, alt.id, w.ben, T2, jetzt + 900) is False     # abgelaufen
    assert s.kanaele(w.acme.id)[0].kennung == T1

    fremd = s.kanal_code_nach_hash(w.acme.id, _code(w, w.ben, "CCCCCCCCCC"))
    assert s.telegram_verknuepfen(w.acme.id, fremd.id, w.ada, T2, jetzt) is False       # fremdes Konto
    assert s.kanal_code_nach_hash(w.acme.id, hash_von("CCCCCCCCCC")).verbraucht is False
    assert s.telegram_verknuepfen(w.andere.id, fremd.id, w.ben, T2, jetzt) is False     # andere Organisation
    assert s.kanal_code_nach_hash(w.acme.id, hash_von("CCCCCCCCCC")).verbraucht is False


def test_vergebene_telegram_kennung_laesst_den_code_offen(w):
    s = w.speicher
    s.kanal_setzen(w.acme.id, w.ada, "telegram", T1, w.zeit[0])
    h = _code(w, w.ben, "AAAAAAAAAA")
    code = s.kanal_code_nach_hash(w.acme.id, h)
    with pytest.raises(GibtEsSchon):
        s.telegram_verknuepfen(w.acme.id, code.id, w.ben, T1, w.zeit[0])
    assert s.kanal_code_nach_hash(w.acme.id, h).verbraucht is False
    assert [k.konto_kennung for k in s.kanaele(w.acme.id)] == [w.ada]


def test_code_nur_in_seiner_organisation(w):
    h = _code(w, w.ben, "AAAAAAAAAA")
    assert w.speicher.kanal_code_nach_hash(w.andere.id, h) is None
    assert w.speicher.kanal_code_nach_hash(w.acme.id, hash_von("ZZZZZZZZZZ")) is None


def test_mitglied_loeschen_nimmt_team_kanaele_und_codes_mit(w):
    _teams(w)
    s = w.speicher
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ada)
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, w.zeit[0])
    s.kanal_setzen(w.acme.id, w.ada, "whatsapp", N2, w.zeit[0])
    h = _code(w, w.ben, "AAAAAAAAAA")
    s.mitglied_loeschen(w.acme.id, w.ben)
    assert s.team_mitglieder(w.acme.id, "laden1") == [w.ada]
    assert [k.konto_kennung for k in s.kanaele(w.acme.id)] == [w.ada]
    assert s.kanal_code_nach_hash(w.acme.id, h) is None
    s.mitglied_anlegen(w.andere.id, w.ben, "ben@example.invalid", False, True)
    s.kanal_setzen(w.andere.id, w.ben, "whatsapp", N1, w.zeit[0])         # die Nummer ist wieder frei


def test_organisation_loeschen_nimmt_teams_kanaele_und_codes_mit(w):
    _teams(w)
    s = w.speicher
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    s.kanal_setzen(w.acme.id, w.ben, "whatsapp", N1, w.zeit[0])
    _code(w, w.ben, "AAAAAAAAAA")
    s.organisation_loeschen(w.acme.id)
    assert s.teams(w.acme.id) == [] and s.kanaele(w.acme.id) == []
    assert s._teams == {} and s._team_mitglieder == set() and s._kanaele == {} and s._kanal_codes == {}


def test_team_loeschen_nimmt_zuordnung_und_team_schluessel_mit(w):
    _teams(w)
    s = w.speicher
    s.team_mitglied_setzen(w.acme.id, "laden1", w.ben)
    team_s = s.schluessel_anlegen(w.acme.id, "laden1", hash_von("team"), None, "laden1")
    s.regel_setzen(w.acme.id, "key", team_s.id, None, [], "")
    anderer = s.schluessel_anlegen(w.acme.id, "frei", hash_von("frei"), None)
    s.regel_setzen(w.acme.id, "key", anderer.id, None, ["ideas"], "")
    s.team_loeschen(w.acme.id, "laden1")
    assert s.team(w.acme.id, "laden1") is None and [t.kurzname for t in s.teams(w.acme.id)] == ["laden2"]
    assert s.team_mitglieder(w.acme.id, "laden1") == []
    assert s.schluessel_nach_hash(hash_von("team")) is None
    assert s.regel(w.acme.id, "key", team_s.id) == Regel("key")
    assert s.schluessel_nach_hash(hash_von("frei")) == anderer
    assert s.regel(w.acme.id, "key", anderer.id).bereiche == frozenset({"ideas"})
    s.team_anlegen(w.acme.id, "laden1", "Laden 1")
    assert s.team_mitglieder(w.acme.id, "laden1") == []                  # kein Rest aus dem alten Team


def test_schluessel_traegt_team_auskunft(w):
    _teams(w)
    s = w.speicher
    assert s.schluessel_anlegen(w.acme.id, "laden1", hash_von("a"), None, "laden1").team_auskunft == "laden1"
    assert s.schluessel_anlegen(w.acme.id, "frei", hash_von("b"), None).team_auskunft is None
    assert s.schluessel_nach_hash(hash_von("a")).team_auskunft == "laden1"
    assert {x.team_auskunft for x in s.schluessel_liste(w.acme.id)} == {"laden1", None}
