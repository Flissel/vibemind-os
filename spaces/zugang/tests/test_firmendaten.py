"""Firmendaten je Organisation: pflegen in der Verwaltung, lesen durch andere Dienste.

Welt: acme mit ada (Admin) und ben; andere mit cas (Admin); opa ist Betreiber.
UeberWelt: dazu plattform (art 'ueber', ben Admin dort) und die Marke markeb mit Mitarbeit.
"""
from __future__ import annotations

import pytest

from spaces.zugang import schluessel as schluessel_form
from spaces.zugang.speicher import Firmendaten
from spaces.zugang.tests.hilfen import UeberWelt, Welt

V = "/v1/verwaltung/acme/firmendaten"
VB = "/v1/verwaltung/markeb/firmendaten"
VOLL = {"firma": "Beispiel GmbH", "anschrift": "Am Hof 2\n00000 Beispielstadt", "mail": "post@example.org",
        "hinweis": "Satz zur Umsatzsteuer", "steuernummer": "00/000"}
VOLL_B = {"firma": "Fremde Firma AG", "anschrift": "Weg 9\n00000 Anderswo", "mail": "fremd@example.org",
          "hinweis": "Fremder Satz", "steuernummer": "99/999"}


@pytest.fixture
def w() -> Welt:
    welt = Welt()
    bereiche_setzen(welt, welt.acme, ["abrechnung", "ideas", "sales"])
    return welt


@pytest.fixture
def ueber() -> UeberWelt:
    """acme und markeb mit dem Bereich der Abrechnung; dee ist direkter Admin von markeb."""
    welt = UeberWelt()
    for org in (welt.acme, welt.plattform, welt.markeb):
        bereiche_setzen(welt, org, ["abrechnung", "ideas"])
    welt.dee = welt.auth.konto("dee@example.invalid", welt.PASSWORT)
    welt.speicher.mitglied_anlegen(welt.markeb.id, welt.dee, "dee@example.invalid", True, True)
    return welt


def bereiche_setzen(w: Welt, org, bereiche: list[str]) -> None:
    w.speicher.regel_setzen(org.id, "organization", org.id, None, bereiche, "")


def schluessel_fuer(w: Welt, org, konto=None, team=None) -> tuple[str, str]:
    klartext, hash_wert = schluessel_form.erzeugen("vmk_")
    zeile = w.speicher.schluessel_anlegen(org.id, "dienst", hash_wert, konto, team)
    return klartext, zeile.id


def hinterlegen(w: Welt, org, werte: dict) -> None:
    w.speicher.firmendaten_setzen(org.id, **werte, konto_kennung=w.opa, jetzt=w.zeit[0])


def lesen(w: Welt, kopf: dict, org: str = "acme"):
    return w.client.get("/v1/firmendaten", params={"organization": org}, headers=kopf)


# --- Verwaltung ----------------------------------------------------------------------------------

def test_admin_schreibt_und_liest(w):
    geschrieben = w.client.put(V, json=VOLL, headers=w.als(w.ada))
    assert geschrieben.status_code == 200
    erwartet = {"firmendaten": {**VOLL, "geaendert_am": int(w.zeit[0])}, "aendern": True}
    assert geschrieben.json() == erwartet
    gelesen = w.client.get(V, headers=w.als(w.ada))
    assert gelesen.status_code == 200 and gelesen.json() == erwartet
    assert gelesen.json()["aendern"] is True


def test_zweites_speichern_ersetzt_alles(w):
    assert w.client.put(V, json=VOLL, headers=w.als(w.ada)).status_code == 200
    w.zeit[0] += 60
    neu = {"firma": "Neu GmbH", "anschrift": "Am Tor 1", "mail": "", "hinweis": "", "steuernummer": ""}
    assert w.client.put(V, json=neu, headers=w.als(w.opa)).status_code == 200
    assert w.client.get(V, headers=w.als(w.ada)).json()["firmendaten"] == {**neu, "geaendert_am": int(w.zeit[0])}


def test_nur_direkter_admin_oder_betreiber_schreibt(ueber):
    w = ueber
    w.eva = w.auth.konto("eva@example.invalid", w.PASSWORT)
    w.speicher.mitglied_anlegen(w.markeb.id, w.eva, "eva@example.invalid", False, True)
    w.fritz = w.auth.konto("fritz@example.invalid", w.PASSWORT)
    w.speicher.mitglied_anlegen(w.markeb.id, w.fritz, "fritz@example.invalid", True, True)
    w.speicher.regel_setzen(w.markeb.id, "member", w.fritz, True, None, "")
    programm, _ = schluessel_fuer(w, w.markeb)
    for kopf, status in ((w.als(w.eva), 403),           # gewoehnliches Mitglied
                         (w.als(w.fritz), 403),         # gesperrter Admin
                         (w.als(w.ada), 403),           # Admin einer anderen Organisation
                         (w.als(w.ben), 403),           # Admin der uebergeordneten
                         (w.mit(programm), 401), ({}, 401)):
        assert w.client.put(VB, json=VOLL, headers=kopf).status_code == status
    assert w.client.put(V, json=VOLL, headers=w.als(w.dee)).status_code == 403     # Admin von markeb in acme
    assert w.speicher.firmendaten(w.markeb.id) is None and w.speicher.firmendaten(w.acme.id) is None
    # Der Admin der uebergeordneten sieht sie, mehr nicht.
    hinterlegen(w, w.markeb, VOLL_B)
    antwort = w.client.get(VB, headers=w.als(w.ben))
    assert antwort.status_code == 200 and antwort.json()["aendern"] is False
    assert antwort.json()["firmendaten"]["firma"] == VOLL_B["firma"]
    for kopf, status in ((w.als(w.eva), 403), (w.als(w.fritz), 403), (w.mit(programm), 401), ({}, 401)):
        assert w.client.get(VB, headers=kopf).status_code == status
    for wer in (w.dee, w.opa):
        antwort = w.client.put(VB, json=VOLL, headers=w.als(wer))
        assert antwort.status_code == 200 and antwort.json()["aendern"] is True


def test_marke_sieht_nie_die_andere(ueber):
    w = ueber
    hinterlegen(w, w.acme, VOLL)
    hinterlegen(w, w.markeb, VOLL_B)
    frei, _ = schluessel_fuer(w, w.acme)
    gebunden, _ = schluessel_fuer(w, w.acme, w.ada)
    antworten = [lesen(w, w.als(w.ada), "markeb"), w.client.get(VB, headers=w.als(w.ada)),
                 lesen(w, w.mit(frei), "markeb"), lesen(w, w.mit(gebunden), "markeb")]
    assert [a.status_code for a in antworten] == [403] * 4
    # Auf dem Weg der Verwaltung ist ein Schluessel nie eine Anmeldung.
    antworten += [w.client.get(VB, headers=w.mit(frei)), w.client.get(VB, headers=w.mit(gebunden))]
    assert [a.status_code for a in antworten[4:]] == [401, 401]
    antworten += [lesen(w, w.als(w.ada)), lesen(w, w.mit(frei)), w.client.get(V, headers=w.als(w.ada))]
    assert [a.status_code for a in antworten[6:]] == [200] * 3
    for antwort in antworten:
        for wert in VOLL_B.values():
            for stueck in wert.split("\n"):
                assert stueck not in antwort.text


def test_ohne_daten_null_statt_fehler(w):
    antwort = w.client.get(V, headers=w.als(w.ada))
    assert antwort.status_code == 200 and antwort.json() == {"firmendaten": None, "aendern": True}
    antwort = lesen(w, w.als(w.ada))
    assert antwort.status_code == 200 and antwort.json() == {"organization": "acme", "firmendaten": None}


# --- Leseweg fuer andere Dienste -----------------------------------------------------------------

def test_leseweg_ohne_steuernummer(w):
    hinterlegen(w, w.acme, VOLL)
    antwort = lesen(w, w.als(w.ada))
    assert antwort.status_code == 200 and antwort.json()["organization"] == "acme"
    daten = antwort.json()["firmendaten"]
    assert set(daten) == {"firma", "anschrift", "mail", "hinweis"}
    assert daten == {k: VOLL[k] for k in daten}
    assert VOLL["steuernummer"] not in antwort.text


def test_leseweg_braucht_den_bereich(w):
    hinterlegen(w, w.acme, VOLL)
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["ideas"], "")
    assert lesen(w, w.als(w.ben)).status_code == 403
    w.speicher.regel_setzen(w.acme.id, "member", w.ben, None, ["abrechnung"], "")
    assert lesen(w, w.als(w.ben)).status_code == 200
    programm, sid = schluessel_fuer(w, w.acme)
    assert lesen(w, w.mit(programm)).status_code == 200
    w.speicher.regel_setzen(w.acme.id, "key", sid, None, ["ideas"], "")
    assert lesen(w, w.mit(programm)).status_code == 403
    w.speicher.team_anlegen(w.acme.id, "laden1", "Laden 1")
    team, _ = schluessel_fuer(w, w.acme, team="laden1")      # ohne eigene Regel haette er alle Bereiche
    assert lesen(w, w.mit(team)).status_code == 403
    assert lesen(w, {}).status_code == 401
    assert lesen(w, w.als(w.ada), "gibtesnicht").status_code == 403
    bereiche_setzen(w, w.acme, ["ideas", "sales"])           # die Organisation selbst hat ihn nicht mehr
    assert lesen(w, w.als(w.ada)).status_code == 403


def test_leseweg_fuer_mitglieder_der_uebergeordneten(ueber):
    # Ueber die Mitarbeit gilt dieselbe Kette wie an der Auskunft; ohne Mitarbeit gibt es nichts.
    hinterlegen(ueber, ueber.markeb, VOLL_B)
    assert lesen(ueber, ueber.als(ueber.ben), "markeb").json()["firmendaten"]["firma"] == VOLL_B["firma"]
    ueber.speicher.ueber_mitarbeit_setzen(ueber.markeb.id, False)
    assert lesen(ueber, ueber.als(ueber.ben), "markeb").status_code == 403


@pytest.mark.parametrize("ebene", ["organization", "member", "key"])
def test_sperre_wirkt_sofort(w, ebene):
    hinterlegen(w, w.acme, VOLL)
    klartext, sid = schluessel_fuer(w, w.acme, w.ben)
    kopf = w.als(w.ben) if ebene == "member" else w.mit(klartext)
    assert lesen(w, kopf).status_code == 200
    betrifft = {"organization": w.acme.id, "member": w.ben, "key": sid}[ebene]
    w.speicher.regel_setzen(w.acme.id, ebene, betrifft, True, ["abrechnung"], "gesperrt")
    antwort = lesen(w, kopf)
    assert antwort.status_code == 403 and antwort.json() == {"detail": "Kein Zugang zu dieser Organisation"}


@pytest.mark.parametrize("stelle", ["marke", "ueber", "admin", "schluessel"])
def test_sperre_auf_dem_weg_der_uebergeordneten(ueber, stelle):
    """Jede Sperre auf dem Weg ueber die Mitarbeit schliesst beide Lesewege, auch fuer den Schluessel des Admins."""
    w = ueber
    hinterlegen(w, w.markeb, VOLL_B)
    klartext, sid = schluessel_fuer(w, w.plattform, w.ben)

    def staende() -> dict[str, int]:
        return {"mensch": lesen(w, w.als(w.ben), "markeb").status_code,
                "verwaltung": w.client.get(VB, headers=w.als(w.ben)).status_code,
                "schluessel": lesen(w, w.mit(klartext), "markeb").status_code,
                "schluessel verwaltung": w.client.get(VB, headers=w.mit(klartext)).status_code,
                "direkter admin": lesen(w, w.als(w.dee), "markeb").status_code}

    offen = {"mensch": 200, "verwaltung": 200, "schluessel": 200, "schluessel verwaltung": 401, "direkter admin": 200}
    assert staende() == offen
    org, ebene, betrifft = {"marke": (w.markeb, "organization", w.markeb.id),
                            "ueber": (w.plattform, "organization", w.plattform.id),
                            "admin": (w.plattform, "member", w.ben), "schluessel": (w.plattform, "key", sid)}[stelle]
    w.speicher.regel_setzen(org.id, ebene, betrifft, True, ["abrechnung", "ideas"], "")
    zu = {"schluessel": 403}
    if stelle != "schluessel":          # die Sperre des Schluessels trifft den Menschen nicht
        zu |= {"mensch": 403, "verwaltung": 403}
    if stelle == "marke":               # was oben gesperrt ist, trifft den Admin der Marke selbst nicht
        zu |= {"direkter admin": 403}
    assert staende() == {**offen, **zu}


# --- Eingaben ------------------------------------------------------------------------------------

def test_zeilen_und_steuerzeichen(w):
    def senden(**anders):
        return w.client.put(V, json={**VOLL, **anders}, headers=w.als(w.ada))

    antwort = senden(anschrift="\r\nAm Hof 2\r\n00000 Ort\r\n", hinweis=" Satz 1\r\n\r\nSatz 2 ", firma="  Beispiel GmbH ")
    assert antwort.status_code == 200
    gespeichert = w.speicher.firmendaten(w.acme.id)
    assert gespeichert.anschrift == "Am Hof 2\n00000 Ort"
    assert gespeichert.hinweis == "Satz 1\n\nSatz 2" and gespeichert.firma == "Beispiel GmbH"
    for feld in VOLL:
        for zeichen in ("\x00", "\t", "\r", "\x7f", "\x80", "\x85", "\x9f", "\u2028", "\u2029"):
            for wert in (f"Am{zeichen}Hof", f"Am Hof{zeichen}", f"{zeichen}Am Hof"):
                assert senden(**{feld: wert}).status_code == 422, (feld, wert)
    for feld in ("firma", "mail", "steuernummer"):
        for wert in ("Am\nHof", "Am Hof\n", "Am\r\nHof"):
            assert senden(**{feld: wert}).status_code == 422, (feld, wert)
    assert w.speicher.firmendaten(w.acme.id) == gespeichert
    # Andere Modelle nehmen weiter keine Zeilen; die strengere Liste gilt nur fuer die Firmendaten.
    for name, status in (("Laden\n1", 422), ("Laden\u20281", 201)):
        assert w.client.post("/v1/verwaltung/acme/teams", json={"kurzname": "laden1", "name": name},
                             headers=w.als(w.ada)).status_code == status


@pytest.mark.parametrize("feld", ["firma", "anschrift"])
@pytest.mark.parametrize("leer", ["", "   ", " \u00a0 ", "\u200b", " \u200b \ufeff\u200d"])
def test_leere_pflichtfelder(w, feld, leer):
    assert w.client.put(V, json={**VOLL, feld: leer}, headers=w.als(w.ada)).status_code == 422
    assert w.speicher.firmendaten(w.acme.id) is None
    # Ein sichtbares Zeichen genuegt.
    assert w.client.put(V, json={**VOLL, feld: leer + "7"}, headers=w.als(w.ada)).status_code == 200


@pytest.mark.parametrize("feld, grenze", [("firma", 200), ("anschrift", 500), ("mail", 200), ("hinweis", 1000),
                                          ("steuernummer", 50)])
def test_grenzen_der_laenge(w, feld, grenze):
    # Gezaehlt wird, was gespeichert wird: Raender zaehlen nicht mit.
    assert w.client.put(V, json={**VOLL, feld: " " + "x" * grenze + " "}, headers=w.als(w.ada)).status_code == 200
    assert w.client.put(V, json={**VOLL, feld: "x" * (grenze + 1)}, headers=w.als(w.ada)).status_code == 422
    assert getattr(w.speicher.firmendaten(w.acme.id), feld) == "x" * grenze


@pytest.mark.parametrize("feld", sorted(VOLL))
def test_jedes_feld_gehoert_in_den_rumpf(w, feld):
    # Speichern ersetzt alles: Ein vergessenes Feld wuerde sonst still geleert.
    rumpf = {k: v for k, v in VOLL.items() if k != feld}
    assert w.client.put(V, json=rumpf, headers=w.als(w.ada)).status_code == 422


@pytest.mark.parametrize("feld", ["organisation", "org_id"])
def test_unbekanntes_feld_422(w, feld):
    assert w.client.put(V, json={**VOLL, feld: w.andere.id}, headers=w.als(w.ada)).status_code == 422
    assert w.speicher.firmendaten(w.acme.id) is None and w.speicher.firmendaten(w.andere.id) is None


# --- Nichts davon in Log, Fehlertext oder repr ---------------------------------------------------

def test_log_ohne_inhalt(w, caplog):
    caplog.set_level("DEBUG")
    assert w.client.put(V, json=VOLL, headers=w.als(w.ada)).status_code == 200
    assert w.client.get(V, headers=w.als(w.ada)).status_code == 200
    assert lesen(w, w.als(w.ada)).status_code == 200
    abgelehnt = [w.client.put(V, json={**VOLL, **anders}, headers=w.als(w.ada)) for anders in (
        {"firma": VOLL["firma"] + "\t"},                      # Steuerzeichen
        {"firma": VOLL["firma"] * 50},                        # zu lang
        {"firma": [VOLL["firma"]]}, {"mail": {"x": VOLL["mail"]}},      # falscher Typ
        {"mehr": VOLL["firma"]},                              # unbekanntes Feld
        {"firma": "\u200b"})]                                 # nichts Sichtbares
    assert [a.status_code for a in abgelehnt] == [422] * 6
    eigene = [e.getMessage() for e in caplog.records if e.name == "zugang"]
    assert len(eigene) == 1 and "acme" in eigene[0] and w.ada in eigene[0]
    for wert in VOLL.values():
        for stueck in wert.split("\n"):
            assert stueck not in caplog.text
            assert not [a.text for a in abgelehnt if stueck in a.text]


def test_repr_ohne_inhalt():
    from spaces.zugang.dienst import FirmendatenEin

    zeile = Firmendaten("org-1", **VOLL, geaendert_am=1.0)
    for text in (repr(zeile), repr(FirmendatenEin(**VOLL)), str(FirmendatenEin(**VOLL))):
        assert not [s for wert in VOLL.values() for s in wert.split("\n") if s in text], text


# --- Speicher ------------------------------------------------------------------------------------

def test_loeschen_der_organisation_nimmt_die_zeile_mit(w):
    hinterlegen(w, w.acme, VOLL)
    hinterlegen(w, w.andere, VOLL_B)
    w.speicher.organisation_loeschen(w.acme.id)
    assert w.speicher.firmendaten(w.acme.id) is None
    assert w.speicher.firmendaten(w.andere.id).firma == VOLL_B["firma"]
