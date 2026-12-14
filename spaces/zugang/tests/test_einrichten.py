"""Tests fuer einrichten.py mit Speicher im Gedaechtnis und nachgestellter Supabase-Anmeldung."""
from __future__ import annotations

import pytest

from spaces.zugang import einrichten, schluessel
from spaces.zugang.speicher import GibtEsSchon, KurznameUngueltig
from spaces.zugang.tests.hilfen import FalscheAuth, Schluesselpaar, SpeicherImGedaechtnis

ADRESSE = "https://zugang.example.invalid"
KENNUNG = "77777777-7777-4777-8777-777777777777"


@pytest.fixture()
def teile():
    return SpeicherImGedaechtnis(), FalscheAuth(Schluesselpaar())


def lauf(teile, *argv) -> tuple[int, list[str]]:
    speicher, auth = teile
    zeilen: list[str] = []
    return einrichten.ausfuehren(list(argv), speicher, auth, ADRESSE, zeilen.append), zeilen


ORG = ("organisation", "--kurzname", "acme", "--name", "Acme", "--bereiche", "ideas, sales", "--admin-mail")


def test_organisation_mit_neuem_admin(teile):
    speicher, auth = teile
    code, zeilen = lauf(teile, *ORG, " Ada@Example.invalid ")
    assert code == 0
    org = speicher.organisation("acme")
    konto = auth.konten["ada@example.invalid"]
    assert speicher.regel(org.id, "organization", org.id).bereiche == {"ideas", "sales"}
    assert speicher.mitglied(org.id, konto).admin is True
    link = zeilen[-1]
    assert link.startswith(ADRESSE + "/einladung#")
    assert speicher.einladung_nach_hash(schluessel.hash_von(link.split("#")[1])).konto_kennung == konto
    assert sum(link.split("#")[1] in z for z in zeilen) == 1


def test_organisation_mit_vorhandenem_konto_ohne_einladung(teile):
    speicher, auth = teile
    code, zeilen = lauf(teile, *ORG, "ada@example.invalid", "--admin-konto", KENNUNG)
    assert code == 0 and zeilen == ["Organisation acme angelegt."]
    assert speicher.mitglied(speicher.organisation("acme").id, KENNUNG).admin is True
    assert auth.rufe == []                       # kein Konto angelegt, kein Passwort angefasst


def test_zweiter_lauf_bricht_ab_und_aendert_nichts(teile):
    speicher, auth = teile
    lauf(teile, *ORG, "ada@example.invalid")
    rufe = list(auth.rufe)
    code, zeilen = lauf(teile, *ORG, "bea@example.invalid")
    assert code == 1 and "nichts geaendert" in zeilen[0]
    assert auth.rufe == rufe and len(speicher.organisationen()) == 1


def test_vorhandene_adresse_ohne_konto_kennung_bricht_ab(teile):
    speicher, auth = teile
    auth.konto("ada@example.invalid", "irgendein-passwort")
    code, zeilen = lauf(teile, *ORG, "ada@example.invalid")
    assert code == 1 and "--admin-konto" in zeilen[0]
    assert speicher.organisationen() == []


@pytest.mark.parametrize("argv", [
    ("organisation", "--kurzname", "Acme GmbH", "--name", "x", "--admin-mail", "a@example.invalid"),
    ("organisation", "--kurzname", "acme", "--name", "x", "--bereiche", "ideas,Sales", "--admin-mail", "a@example.invalid"),
    ("organisation", "--kurzname", "acme", "--name", "x", "--admin-mail", "kein-at"),
    ("organisation", "--kurzname", "acme", "--name", "  ", "--admin-mail", "a@example.invalid"),
    ("organisation", "--kurzname", "acme", "--name", "x", "--admin-mail", "a@example.invalid", "--admin-konto", "x"),
])
def test_ungueltige_eingabe_bricht_vor_jedem_schreiben_ab(teile, argv):
    speicher, auth = teile
    code, _ = lauf(teile, *argv)
    assert code == 1 and speicher.organisationen() == [] and auth.rufe == []


def test_scheitert_das_konto_bleibt_keine_organisation(teile):
    speicher, auth = teile
    auth.weg = True
    with pytest.raises(Exception):
        lauf(teile, *ORG, "ada@example.invalid")
    assert speicher.organisationen() == []


def test_scheitert_das_speichern_wird_aufgeraeumt(teile, monkeypatch):
    speicher, auth = teile

    def kaputt(*a, **k):
        raise RuntimeError("Datenbank weg")

    monkeypatch.setattr(speicher, "einladung_anlegen", kaputt)
    with pytest.raises(RuntimeError):
        lauf(teile, *ORG, "ada@example.invalid")
    assert speicher.organisationen() == [] and auth.konten == {}


def test_mitglied_anhaengen_und_admin_wieder_einsetzen(teile):
    speicher, _ = teile
    lauf(teile, *ORG, "ada@example.invalid")
    org = speicher.organisation("acme")
    an = ("mitglied-anhaengen", "--kurzname", "acme", "--konto-kennung", KENNUNG, "--mail", "bea@example.invalid")
    assert lauf(teile, *an) == (0, ["Konto angehaengt."])
    assert speicher.mitglied(org.id, KENNUNG).admin is False
    assert lauf(teile, *an)[0] == 1                                   # schon Mitglied, ohne --admin nichts zu tun
    speicher.regel_setzen(org.id, "member", KENNUNG, True, ["sales"], "Pause")
    assert lauf(teile, *an, "--admin")[0] == 0
    assert speicher.mitglied(org.id, KENNUNG).admin is True
    regel = speicher.regel(org.id, "member", KENNUNG)
    assert regel.gesperrt is False and regel.bereiche == {"sales"}
    assert lauf(teile, "mitglied-anhaengen", "--kurzname", "gibtsnicht", "--konto-kennung", KENNUNG,
                "--mail", "bea@example.invalid")[0] == 1


def test_aktiviert_nur_bei_vorhandenem_konto(teile):
    speicher, auth = teile
    lauf(teile, *ORG, "ada@example.invalid")
    org = speicher.organisation("acme")
    assert speicher.mitglied(org.id, auth.konten["ada@example.invalid"]).aktiviert is False
    lauf(teile, "mitglied-anhaengen", "--kurzname", "acme", "--konto-kennung", KENNUNG, "--mail", "bea@example.invalid")
    assert speicher.mitglied(org.id, KENNUNG).aktiviert is True
    andere = SpeicherImGedaechtnis(), auth
    lauf(andere, "organisation", "--kurzname", "zwei", "--name", "Zwei", "--admin-mail", "c@example.invalid",
         "--admin-konto", KENNUNG)
    assert andere[0].mitglied(andere[0].organisation("zwei").id, KENNUNG).aktiviert is True


def test_vorhandenes_konto_gilt_ueberall_als_aktiviert(teile):
    """Ein eingeladenes Konto, das der Betreiber spaeter woanders anhaengt, ist ueberall aktiviert.
    Sonst koennte der Admin der ersten Organisation noch einen Link dafuer ausstellen, sobald das
    Konto die zweite wieder verlaesst."""
    speicher, auth = teile
    lauf(teile, *ORG, "ada@example.invalid")
    acme = speicher.organisation("acme")
    ada = auth.konten["ada@example.invalid"]
    dan = "88888888-8888-4888-8888-888888888888"
    speicher.mitglied_anlegen(acme.id, dan, "dan@example.invalid", False, False)      # eingeladen, nie eingeloest
    assert speicher.mitglied(acme.id, ada).aktiviert is False

    assert lauf(teile, "organisation", "--kurzname", "zwei", "--name", "Zwei", "--admin-mail", "ada@example.invalid",
                "--admin-konto", ada)[0] == 0
    assert speicher.mitglied(acme.id, ada).aktiviert is True

    assert lauf(teile, "mitglied-anhaengen", "--kurzname", "zwei", "--konto-kennung", dan,
                "--mail", "dan@example.invalid")[0] == 0
    assert speicher.mitglied(acme.id, dan).aktiviert is True
    speicher.mitglied_loeschen(speicher.organisation("zwei").id, dan)
    assert speicher.mitglied(acme.id, dan).aktiviert is True


def test_als_admin_anhaengen_entwertet_alte_links_des_kontos(teile):
    # Ein offener Link aus acme setzte sonst das Passwort eines Kontos, das in zwei inzwischen Admin ist.
    speicher, auth = teile
    lauf(teile, *ORG, "ada@example.invalid")
    acme = speicher.organisation("acme")
    lauf(teile, "organisation", "--kurzname", "zwei", "--name", "Zwei", "--admin-mail", "c@example.invalid",
         "--admin-konto", KENNUNG)
    dan = "88888888-8888-4888-8888-888888888888"
    speicher.mitglied_anlegen(acme.id, dan, "dan@example.invalid", False, False)
    code, zeilen = lauf(teile, "einladung-neu", "--kurzname", "acme", "--konto-kennung", dan)
    wert = zeilen[1].split("#")[1]
    assert speicher.einladung_nach_hash(schluessel.hash_von(wert)).verbraucht is False
    assert lauf(teile, "mitglied-anhaengen", "--kurzname", "zwei", "--konto-kennung", dan,
                "--mail", "dan@example.invalid", "--admin")[0] == 0
    assert speicher.einladung_nach_hash(schluessel.hash_von(wert)).verbraucht is True


def test_einladung_neu_nur_fuer_mitglieder_und_ohne_weitere_ausgabe(teile):
    speicher, auth = teile
    lauf(teile, *ORG, "ada@example.invalid")
    konto = auth.konten["ada@example.invalid"]
    speicher.mitglied_aktivieren(konto)      # hat sein Passwort schon
    code, zeilen = lauf(teile, "einladung-neu", "--kurzname", "acme", "--konto-kennung", konto)
    assert code == 0 and len(zeilen) == 2 and zeilen[1].startswith(ADRESSE + "/einladung#")
    assert speicher.einladung_nach_hash(schluessel.hash_von(zeilen[1].split("#")[1])).konto_kennung == konto
    assert lauf(teile, "einladung-neu", "--kurzname", "acme", "--konto-kennung", KENNUNG)[0] == 1
    assert lauf(teile, "einladung-neu", "--kurzname", "gibtsnicht", "--konto-kennung", konto)[0] == 1
    assert lauf(teile, "einladung-neu", "--kurzname", "acme", "--konto-kennung", "keine-kennung")[0] == 1


def test_name_mit_steuerzeichen_bricht_ab(teile):
    speicher, auth = teile
    code, _ = lauf(teile, "organisation", "--kurzname", "acme", "--name", "A\x00B", "--admin-mail", "a@example.invalid")
    assert code == 1 and speicher.organisationen() == [] and auth.rufe == []


# --- Uebergeordnete Organisation und Marken -------------------------------------------------------

UEBER = ("organisation", "--kurzname", "plattform", "--name", "Plattform", "--bereiche", "ideas,sales",
         "--admin-mail", "ada@example.invalid", "--art", "ueber")


def test_organisation_ist_ohne_art_eine_marke(teile):
    speicher, _ = teile
    assert lauf(teile, *ORG, "ada@example.invalid")[0] == 0
    assert speicher.organisation("acme").art == "marke"


def test_organisation_als_ueber(teile):
    speicher, _ = teile
    code, zeilen = lauf(teile, *UEBER)
    assert code == 0 and zeilen[0] == "Organisation plattform angelegt."
    assert speicher.ueber_organisation() == speicher.organisation("plattform")
    assert speicher.organisation("plattform").art == "ueber"


def test_zweite_ueber_bricht_ab_und_aendert_nichts(teile):
    speicher, auth = teile
    lauf(teile, *UEBER)
    rufe = list(auth.rufe)
    code, zeilen = lauf(teile, "organisation", "--kurzname", "zweite", "--name", "Zweite", "--admin-mail",
                        "bea@example.invalid", "--art", "ueber")
    assert code == 1 and "nichts geaendert" in zeilen[0] and "uebergeordnete" in zeilen[0]
    assert auth.rufe == rufe and [o.kurzname for o in speicher.organisationen()] == ["plattform"]


def test_ueber_darf_bindestrich_marke_nicht(teile):
    speicher, auth = teile
    assert lauf(teile, "organisation", "--kurzname", "plattform-eins", "--name", "P", "--admin-mail",
                "a@example.invalid", "--art", "ueber")[0] == 0
    code, zeilen = lauf(teile, "organisation", "--kurzname", "neu-gmbh", "--name", "Neu", "--admin-mail",
                        "b@example.invalid")
    assert code == 1 and "Kurzname" in zeilen[0]
    assert speicher.organisation("neu-gmbh") is None
    assert ("konto_anlegen", "b@example.invalid") not in auth.rufe


def test_unbekannte_art_bricht_ab(teile):
    with pytest.raises(SystemExit):
        lauf(teile, *ORG, "ada@example.invalid", "--art", "konzern")


def test_einrichten_marke(teile):
    speicher, auth = teile
    lauf(teile, *UEBER)
    rufe = list(auth.rufe)
    code, zeilen = lauf(teile, "marke", "markeb", "Marke B")
    assert code == 0 and zeilen[0].startswith("Marke markeb angelegt")
    org = speicher.organisation("markeb")
    assert org.art == "marke" and org.name == "Marke B" and org.ueber_mitarbeit is True
    assert speicher.mitglieder(org.id) == []
    assert speicher.regel(org.id, "organization", org.id).bereiche == {"ideas", "sales"}   # die von plattform
    assert auth.rufe == rufe                                                             # kein Konto, keine Mail


@pytest.mark.parametrize("argv", [
    ("marke", "marke-b", "Marke B"),
    ("marke", "Markeb", "Marke B"),
    ("marke", "1marke", "Marke B"),
    ("marke", "a" * 32, "Marke B"),
    ("marke", "markeb", " "),
    ("marke", "markeb", "A\x00B"),
    ("marke", "plattform", "Nochmal"),
])
def test_einrichten_marke_ungueltig(teile, argv):
    speicher, _ = teile
    lauf(teile, *UEBER)
    code, zeilen = lauf(teile, *argv)
    assert code == 1 and "nichts geaendert" in zeilen[0]
    assert [o.kurzname for o in speicher.organisationen()] == ["plattform"]


@pytest.mark.parametrize("fehler", [GibtEsSchon, KurznameUngueltig])
def test_einrichten_marke_fehler_des_speichers_ist_abbruch(teile, monkeypatch, fehler):
    # z. B. zwischen Pruefung und Anlegen vergeben: die normale Meldung, kein Traceback
    speicher, _ = teile
    lauf(teile, *UEBER)

    def scheitert(*a, **k):
        raise fehler()

    monkeypatch.setattr(speicher, "organisation_anlegen", scheitert)
    code, zeilen = lauf(teile, "marke", "markeb", "Marke B")
    assert code == 1 and zeilen[0].startswith("Abgebrochen, nichts geaendert")
    assert [o.kurzname for o in speicher.organisationen()] == ["plattform"]


@pytest.mark.parametrize("argv", [ORG + ("ada@example.invalid",), UEBER])
def test_organisation_wettlauf_im_speicher_ist_abbruch(teile, monkeypatch, argv):
    # Kurzname (oder die uebergeordnete) zwischen Pruefung und Anlegen vergeben: Abbruch, kein Traceback,
    # das neu angelegte Konto wird wieder entfernt.
    speicher, auth = teile

    def vergeben(*a, **k):
        raise GibtEsSchon()

    monkeypatch.setattr(speicher, "organisation_anlegen", vergeben)
    code, zeilen = lauf(teile, *argv)
    assert code == 1 and zeilen[0].startswith("Abgebrochen, nichts geaendert")
    assert speicher.organisationen() == [] and auth.konten == {}


def test_einrichten_marke_ohne_ueber(teile):
    speicher, _ = teile
    code, zeilen = lauf(teile, "marke", "markeb", "Marke B")
    assert code == 1 and "uebergeordnete" in zeilen[0]
    assert speicher.organisationen() == []

@pytest.mark.parametrize("bereiche", [None, []])
def test_einrichten_marke_ohne_bereiche_der_ueber(teile, bereiche):
    # Eine Marke ohne Bereiche waere leer, und Einschraenkungen der uebergeordneten griffen nicht.
    speicher, _ = teile
    lauf(teile, *UEBER)
    ueber = speicher.organisation("plattform")
    speicher.regel_setzen(ueber.id, "organization", ueber.id, None, bereiche, "")
    code, zeilen = lauf(teile, "marke", "markeb", "Marke B")
    assert code == 1 and zeilen[0].startswith("Abgebrochen, nichts geaendert")
    assert "keine Bereiche" in zeilen[0]
    assert [o.kurzname for o in speicher.organisationen()] == ["plattform"]
