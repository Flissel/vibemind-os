"""Art der Organisation ('ueber' oder 'marke') und die Mitarbeit der uebergeordneten je Marke.

Speicher im Gedaechtnis; das SQL von 002 wird nur als Text geprueft (keine Datenbank).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from spaces.zugang import speicher
from spaces.zugang.speicher import GibtEsSchon, Org
from spaces.zugang.tests.hilfen import SpeicherImGedaechtnis

DIENST = Path(__file__).resolve().parents[1]
SQL_002 = (DIENST / "db" / "002_ueber_marke.sql").read_text(encoding="utf-8")


def test_neue_organisation_ist_marke_mit_mitarbeit():
    s = SpeicherImGedaechtnis()
    org = s.organisation_anlegen("markeb", "Marke B")
    assert org.art == "marke" and org.ueber_mitarbeit is True
    assert s.organisation("markeb") == org


def test_org_ohne_neue_felder_bleibt_gueltig():
    org = Org("1", "markeb", "Marke B")
    assert org.art == "marke" and org.ueber_mitarbeit is True


def test_nur_eine_ueber():
    s = SpeicherImGedaechtnis()
    assert s.ueber_organisation() is None
    erste = s.organisation_anlegen("vibemind", "VibeMind", "ueber")
    assert erste.art == "ueber"
    with pytest.raises(GibtEsSchon):
        s.organisation_anlegen("vibemind-zwei", "Zweite", "ueber")
    assert s.ueber_organisation() == erste
    assert [o.kurzname for o in s.organisationen()] == ["vibemind"]


def test_ueber_organisation_uebersieht_marken():
    s = SpeicherImGedaechtnis()
    s.organisation_anlegen("markeb", "Marke B")
    assert s.ueber_organisation() is None


def test_unbekannte_art_wird_abgelehnt():
    s = SpeicherImGedaechtnis()
    with pytest.raises(ValueError):
        s.organisation_anlegen("markeb", "Marke B", "konzern")
    assert s.organisationen() == []


def test_mitarbeit_abschalten():
    s = SpeicherImGedaechtnis()
    org = s.organisation_anlegen("markeb", "Marke B")
    andere = s.organisation_anlegen("markec", "Marke C")
    s.ueber_mitarbeit_setzen(org.id, False)
    assert s.organisation("markeb").ueber_mitarbeit is False
    assert s.organisation("markec").ueber_mitarbeit is True
    s.ueber_mitarbeit_setzen(org.id, True)
    assert s.organisation("markeb").ueber_mitarbeit is True
    assert andere in s.organisationen()


def test_marke_kurzname_regel():
    passt = speicher.MARKE_KURZNAME.fullmatch
    assert passt("markeb") and passt("m1") and passt("a" * 31)
    for falsch in ("marke-b", "marke_b", "MarkeB", "1marke", "m", "a" * 32, "", "../x"):
        assert not passt(falsch), falsch


def test_pg_speicher_liest_und_schreibt_die_neuen_spalten():
    from spaces.zugang.tests.test_schema import sql_saetze

    saetze = sql_saetze()
    lesend = [s for s in saetze if s.startswith("select") and "from zugang.organisation" in s]
    assert lesend and all("art, " in s and "ueber_mitarbeit" in s for s in lesend), lesend
    assert any(s.startswith("insert into zugang.organisation (kurzname, name, art)") for s in saetze)
    assert "update zugang.organisation set ueber_mitarbeit = %s where id = %s::uuid" in saetze


def test_migration_sql():
    rein = " ".join(SQL_002.split())
    assert "CHECK (art IN ('ueber', 'marke'))" in rein
    assert "art text NOT NULL DEFAULT 'marke'" in rein
    assert "ueber_mitarbeit boolean NOT NULL DEFAULT true" in rein
    assert ("CREATE UNIQUE INDEX organisation_eine_ueber ON zugang.organisation ((art)) WHERE art = 'ueber';"
            in rein)
    assert ("ADD CONSTRAINT organisation_marke_kurzname"
            " CHECK (art = 'ueber' OR kurzname ~ '^[a-z][a-z0-9]{1,30}$')") in rein


def test_speicher_probe_laesst_eine_vorhandene_uebergeordnete_stehen():
    from spaces.zugang.deploy import speicher_probe

    s = SpeicherImGedaechtnis()
    vorhanden = s.organisation_anlegen("vibemind", "VibeMind", "ueber")
    ergebnis = speicher_probe.probe(s)
    assert all(ok for _, ok in ergebnis), [n for n, ok in ergebnis if not ok]
    assert ("nur eine uebergeordnete", True) in ergebnis
    assert s.organisationen() == [vorhanden] and s.ueber_organisation() == vorhanden


def test_speicher_probe_raeumt_eine_zweite_uebergeordnete_wieder_weg(monkeypatch):
    from spaces.zugang.deploy import speicher_probe

    import uuid

    s = SpeicherImGedaechtnis()
    echt = s.organisation_anlegen

    def ohne_teilindex(kurzname, name, art="marke"):         # Teilindex fehlt: eine zweite 'ueber' geht durch
        if art != "ueber":
            return echt(kurzname, name, art)
        org = Org(str(uuid.uuid4()), kurzname, name, art)
        s.orgs[org.id] = org
        return org

    monkeypatch.setattr(s, "organisation_anlegen", ohne_teilindex)
    ergebnis = speicher_probe.probe(s)
    assert ("nur eine uebergeordnete", False) in ergebnis and ergebnis[-1] == ("aufgeraeumt", True)
    assert s.organisationen() == []
